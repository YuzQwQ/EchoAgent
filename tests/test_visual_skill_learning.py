import json
import os
import tempfile
import types
import unittest
from unittest import mock

from config import config
from core.agent import EchoAgent
from core.desktop_control.models import ControlValidationError
from core.learning import LearningStore
from core.tools.base import RuntimeMode, ToolRegistry
from core.tools.policy import CompatibilityToolPolicy
from core.tools.visual_learning_tools import (
    ProposeVisualSkillCandidateTool,
    RecordVisualFeedbackTool,
)


class _EvidenceManager:
    def __init__(self):
        self.calls = []

    def get_cycle_evidence(self, owner_id, session_id, cycle):
        self.calls.append((owner_id, session_id, cycle))
        if owner_id != "owner-a":
            raise ControlValidationError(
                "session_owner_mismatch", "The session belongs to another owner"
            )
        if session_id != "session-a":
            raise ControlValidationError(
                "session_not_found", "The retained visual control session was not found"
            )
        if cycle != 2:
            raise ControlValidationError(
                "cycle_not_found", "The requested visual control cycle is no longer retained"
            )
        return {
            "session_id": "session-a",
            "target_scope": "Minimal Minesweeper",
            "cycle": 2,
            "scene_summary": "A board with revealed and unrevealed cells",
            "action": [
                {
                    "type": "click",
                    "x": 0.55,
                    "y": 0.44,
                    "button": "left",
                    "clicks": 1,
                }
            ],
            "expected_change": "One unrevealed cell opens",
            "outcome": "The click repeated an already revealed cell",
            "success": False,
            "error_type": "effect_not_observed",
        }


class _SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)

    def chat_completion_with_tools(self, messages, **kwargs):
        return self.responses.pop(0)


def _tool_response(name, arguments):
    function = types.SimpleNamespace(name=name, arguments=json.dumps(arguments))
    call = types.SimpleNamespace(id="visual-learning-call", type="function", function=function)
    return types.SimpleNamespace(content=None, tool_calls=[call])


class VisualSkillLearningToolTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = LearningStore(os.path.join(self.temp_dir.name, "learning.json"))
        self.manager = _EvidenceManager()

    def _record(self, **updates):
        values = {
            "session_id": "session-a",
            "cycle": 2,
            "verdict": "incorrect",
            "label": "Revealed cell mistaken for an unopened cell",
            "correction": "Prefer the darker raised cell before clicking.",
            "_execution_context": {"owner_id": "owner-a"},
        }
        values.update(updates)
        tool = RecordVisualFeedbackTool(self.manager, lambda: self.store)
        return json.loads(tool.execute(**values))

    def test_record_feedback_schema_is_strict_and_record_is_inactive(self):
        tool = RecordVisualFeedbackTool(self.manager, lambda: self.store)
        schema = tool.to_dict()["function"]["parameters"]

        result = self._record()

        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            {"session_id", "cycle", "verdict", "label", "correction"},
            set(schema["required"]),
        )
        self.assertTrue(result["ok"])
        self.assertEqual("recorded", result["status"])
        feedback = self.store.get_visual_feedback(result["feedback_id"])
        self.assertEqual("session-a", feedback.session_id)
        self.assertEqual(2, feedback.cycle)
        self.assertEqual([], self.store.list_candidates())

    def test_feedback_rejects_missing_foreign_and_stale_cycle_references(self):
        cases = (
            ({"_execution_context": {}}, "owner_required"),
            ({"_execution_context": {"owner_id": "owner-b"}}, "session_owner_mismatch"),
            ({"session_id": "missing"}, "session_not_found"),
            ({"cycle": 99}, "cycle_not_found"),
        )
        for updates, error_type in cases:
            with self.subTest(error_type=error_type):
                result = self._record(**updates)
                self.assertFalse(result["ok"])
                self.assertEqual(error_type, result["error_type"])
        self.assertEqual([], self.store.list_visual_feedback())

    def test_visual_skill_candidate_is_pending_and_requires_real_evidence(self):
        feedback = self._record()
        tool = ProposeVisualSkillCandidateTool(self.manager, lambda: self.store)
        values = {
            "title": "Distinguish unopened Minesweeper cells",
            "target_scope": "Minimal Minesweeper",
            "task_cues": ["open an unrevealed cell", "Minesweeper board"],
            "rules": ["Prefer darker raised cells over flat revealed cells."],
            "feedback_ids": [feedback["feedback_id"]],
            "reason": "User corrected a repeated click on an opened cell.",
            "_execution_context": {"owner_id": "owner-a"},
        }

        created = json.loads(tool.execute(**values))

        self.assertTrue(created["ok"])
        self.assertEqual("pending", created["status"])
        candidate = self.store.get_candidate(created["candidate_id"])
        self.assertEqual("visual", candidate.skill_type)
        self.assertEqual("pending", candidate.status)
        values["feedback_ids"] = ["vf_missing"]
        missing = json.loads(tool.execute(**values))
        self.assertFalse(missing["ok"])
        self.assertEqual("feedback_not_found", missing["error_type"])

    def test_plain_text_does_not_record_feedback_and_standard_call_trace_is_sanitized(self):
        correction = "The pale flat tile was already open; use the darker raised tile."
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(RecordVisualFeedbackTool(self.manager, lambda: self.store))
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM(
            [types.SimpleNamespace(content=correction, tool_calls=[])]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
            result = agent._run_tool_loop([], confirmation_owner="owner-a")
        self.assertEqual(correction, result["text_response"])
        self.assertEqual([], self.store.list_visual_feedback())

        agent.llm = _SequenceLLM(
            [
                _tool_response(
                    "record_visual_feedback",
                    {
                        "session_id": "session-a",
                        "cycle": 2,
                        "verdict": "incorrect",
                        "label": "Wrong visual state",
                        "correction": correction,
                    },
                ),
                types.SimpleNamespace(content="Feedback recorded for review.", tool_calls=[]),
            ]
        )
        events = []
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
            result = agent._run_tool_loop(
                [], event_sink=events.append, confirmation_owner="owner-a"
            )
        self.assertEqual("Feedback recorded for review.", result["text_response"])
        self.assertEqual(1, len(self.store.list_visual_feedback()))
        serialized = json.dumps(events, ensure_ascii=False)
        self.assertNotIn(correction, serialized)
        self.assertNotIn("Wrong visual state", serialized)
        event = next(item for item in events if item["event"] == "visual_feedback_recorded")
        self.assertEqual("incorrect", event["verdict"])

    def test_registration_requires_both_learning_flags(self):
        def build_agent(visual_enabled):
            agent = EchoAgent.__new__(EchoAgent)
            agent.runtime_mode = RuntimeMode.CHAT
            agent.tools = ToolRegistry()
            agent.learning = self.store
            agent.visual_window_control = None
            agent.visual_control_manager = self.manager
            with (
                mock.patch.object(config, "GOVERNED_LEARNING_ENABLED", True),
                mock.patch.object(config, "VISUAL_SKILL_LEARNING_ENABLED", visual_enabled),
                mock.patch.object(config, "VISUAL_CONTROL_SINGLE_STEP_ENABLED", False),
                mock.patch.object(config, "VISUAL_CONTROL_CONTINUOUS_ENABLED", False),
            ):
                agent._register_core_tools()
            return agent

        disabled = build_agent(False)
        enabled = build_agent(True)

        self.assertIsNone(disabled.tools.get_tool("record_visual_feedback"))
        self.assertIsNone(disabled.tools.get_tool("propose_visual_skill_candidate"))
        self.assertIsNotNone(enabled.tools.get_tool("record_visual_feedback"))
        self.assertIsNotNone(enabled.tools.get_tool("propose_visual_skill_candidate"))


if __name__ == "__main__":
    unittest.main()
