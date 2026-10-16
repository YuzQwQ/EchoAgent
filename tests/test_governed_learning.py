import json
import os
import tempfile
import types
import unittest
from unittest import mock

from config import config, refresh_workspace_paths
from core.agent import EchoAgent
from core.learning import CandidateStatus, LearningError, LearningStore
from core.tools.base import ToolRegistry
from core.tools.learning_tools import ProposeLearningCandidateTool


class LearningStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store_path = os.path.join(self.temp_dir.name, ".echo", "learning", "candidates.json")
        self.store = LearningStore(self.store_path)

    def _create(self, **overrides):
        values = {
            "kind": "memory",
            "title": "Preferred response style",
            "content": "Use concise Chinese responses for routine confirmations.",
            "reason": "This is a stable user preference.",
        }
        values.update(overrides)
        return self.store.create_candidate(**values)

    def test_create_candidate_is_pending_and_persists(self):
        candidate, duplicate = self._create()

        self.assertFalse(duplicate)
        self.assertEqual(CandidateStatus.PENDING.value, candidate.status)
        self.assertTrue(candidate.id.startswith("lc_"))
        reloaded = LearningStore(self.store_path).get_candidate(candidate.id)
        self.assertEqual(candidate, reloaded)

        with open(self.store_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(2, payload["version"])
        self.assertEqual([], payload["visual_feedback"])
        self.assertFalse(os.path.exists(f"{self.store_path}.tmp"))

    def test_schema_v1_candidate_loads_with_general_skill_defaults(self):
        os.makedirs(os.path.dirname(self.store_path), exist_ok=True)
        with open(self.store_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "version": 1,
                    "candidates": [
                        {
                            "id": "lc_legacy",
                            "kind": "skill",
                            "title": "Legacy",
                            "content": "Keep the old workflow",
                            "reason": "Migration fixture",
                            "status": "approved",
                            "created_at": "2026-01-01T00:00:00.000Z",
                        }
                    ],
                },
                handle,
            )

        legacy = LearningStore(self.store_path).get_candidate("lc_legacy")

        self.assertEqual("general", legacy.skill_type)
        self.assertEqual({}, legacy.metadata)

    def _feedback(self, **overrides):
        values = {
            "session_id": "session-1",
            "cycle": 1,
            "target_scope": "极简扫雷",
            "verdict": "incorrect",
            "label": "opened_cell",
            "correction": "浅色平坦的格子已经打开，不应再次点击。",
            "scene_summary": "A board cell was visible",
            "actions": [
                {
                    "type": "click",
                    "x": 0.5,
                    "y": 0.5,
                    "button": "left",
                    "clicks": 1,
                }
            ],
            "expected_change": "A new cell opens",
            "outcome": "The selected cell did not change",
            "success": False,
            "error_type": "effect_not_observed",
        }
        values.update(overrides)
        return self.store.create_visual_feedback(**values)

    def _visual_candidate(self, feedback_ids, **overrides):
        values = {
            "title": "扫雷格子状态识别",
            "target_scope": "极简扫雷",
            "task_cues": ["扫雷", "未翻开格子"],
            "rules": [
                "浅色平坦且带数字的格子已经打开，不要重复点击。",
                "优先选择深色且保留凸起边框的未打开格子。",
            ],
            "feedback_ids": feedback_ids,
            "reason": "用户纠正了已打开格与未打开格的区别。",
        }
        values.update(overrides)
        return self.store.create_visual_skill_candidate(**values)

    def test_visual_feedback_and_candidate_are_bounded_and_pending(self):
        feedback = self._feedback()
        candidate, duplicate = self._visual_candidate([feedback.id])

        self.assertFalse(duplicate)
        self.assertEqual("visual", candidate.skill_type)
        self.assertEqual("pending", candidate.status)
        self.assertEqual([feedback.id], candidate.metadata["feedback_ids"])
        self.assertEqual(feedback, self.store.get_visual_feedback(feedback.id))
        self.assertEqual([], self.store.match_approved_visual_skills("极简扫雷", "继续扫雷"))

    def test_visual_candidate_rejects_missing_or_mismatched_evidence(self):
        with self.assertRaises(LearningError) as missing:
            self._visual_candidate(["vf_missing"])
        self.assertEqual("feedback_not_found", missing.exception.error_type)

        feedback = self._feedback(target_scope="另一个游戏")
        with self.assertRaises(LearningError) as mismatch:
            self._visual_candidate([feedback.id])
        self.assertEqual("evidence_scope_mismatch", mismatch.exception.error_type)

    def test_approved_visual_skill_matches_scope_and_task_with_budget(self):
        feedback = self._feedback()
        candidate, _ = self._visual_candidate([feedback.id])
        self.store.review_candidate(candidate.id, "approve")

        matches = self.store.match_approved_visual_skills(
            "极简扫雷 - 游戏", "继续扫雷，选择未翻开的格子"
        )

        self.assertEqual([candidate.id], [item["id"] for item in matches])
        self.assertEqual(2, len(matches[0]["rules"]))
        self.assertEqual(
            [], self.store.match_approved_visual_skills("记事本", "继续扫雷")
        )
        self.assertEqual(
            [], self.store.match_approved_visual_skills("极简扫雷", "编辑文档")
        )
        self.assertEqual(
            [],
            self.store.match_approved_visual_skills(
                "极简扫雷", "继续扫雷", max_chars=20
            ),
        )

    def test_visual_skill_is_excluded_from_general_skill_context_and_search(self):
        feedback = self._feedback()
        candidate, _ = self._visual_candidate([feedback.id])
        self.store.review_candidate(candidate.id, "approve")

        context = self.store.build_approved_context(include_skills=True)

        self.assertNotIn(candidate.id, context.skill_ids)
        self.assertEqual([], self.store.search_approved("扫雷", kind="skill"))

    def test_identical_pending_or_approved_candidate_is_deduplicated(self):
        first, _ = self._create()
        duplicate, was_duplicate = self._create()

        self.assertTrue(was_duplicate)
        self.assertEqual(first.id, duplicate.id)
        self.store.review_candidate(first.id, "approve")
        approved_duplicate, was_duplicate = self._create()
        self.assertTrue(was_duplicate)
        self.assertEqual(first.id, approved_duplicate.id)
        self.assertEqual(1, len(self.store.list_candidates()))

    def test_rejected_candidate_may_be_proposed_again(self):
        first, _ = self._create()
        self.store.review_candidate(first.id, "reject")

        second, duplicate = self._create()

        self.assertFalse(duplicate)
        self.assertNotEqual(first.id, second.id)

    def test_sensitive_content_is_rejected_without_writing_candidate(self):
        for content in (
            "api_key=1234567890abcdef",
            "Authorization: Bearer abcdefghijklmnop",
            "-----BEGIN PRIVATE KEY-----\nsecret",
            "sk-1234567890abcdefghijklmnop",
        ):
            with self.subTest(content=content[:20]):
                with self.assertRaises(LearningError) as raised:
                    self._create(content=content)
                self.assertEqual("sensitive_content", raised.exception.error_type)

        self.assertEqual([], self.store.list_candidates())

    def test_invalid_kind_empty_fields_and_field_limits_are_rejected(self):
        cases = (
            ({"kind": "script"}, "invalid_argument"),
            ({"title": "  "}, "missing_argument"),
            ({"content": ""}, "missing_argument"),
            ({"reason": None}, "missing_argument"),
        )
        for values, error_type in cases:
            with self.subTest(values=values):
                with self.assertRaises(LearningError) as raised:
                    self._create(**values)
                self.assertEqual(error_type, raised.exception.error_type)

        with mock.patch.object(config, "LEARNING_MAX_TITLE_CHARS", 5):
            with self.assertRaises(LearningError) as raised:
                self._create(title="too long")
        self.assertEqual("content_too_long", raised.exception.error_type)

    def test_store_capacity_is_enforced(self):
        with mock.patch.object(config, "LEARNING_MAX_CANDIDATES", 1):
            self._create()
            with self.assertRaises(LearningError) as raised:
                self._create(title="Another", content="Different")
        self.assertEqual("store_limit", raised.exception.error_type)

    def test_review_transitions_are_pending_only_and_idempotent(self):
        candidate, _ = self._create()

        approved, changed = self.store.review_candidate(candidate.id, "approve", "Looks correct")
        self.assertTrue(changed)
        self.assertEqual(CandidateStatus.APPROVED.value, approved.status)
        self.assertIsNotNone(approved.reviewed_at)
        self.assertEqual("Looks correct", approved.review_note)

        same, changed = self.store.review_candidate(candidate.id, "approve", "Ignored")
        self.assertFalse(changed)
        self.assertEqual(approved, same)

        with self.assertRaises(LearningError) as raised:
            self.store.review_candidate(candidate.id, "reject")
        self.assertEqual("review_conflict", raised.exception.error_type)
        self.assertEqual(CandidateStatus.APPROVED.value, self.store.get_candidate(candidate.id).status)

    def test_review_validation_and_not_found_errors(self):
        candidate, _ = self._create()
        with self.assertRaises(LearningError) as raised:
            self.store.review_candidate(candidate.id, "maybe")
        self.assertEqual("invalid_argument", raised.exception.error_type)

        with self.assertRaises(LearningError) as raised:
            self.store.review_candidate("lc_missing", "approve")
        self.assertEqual("not_found", raised.exception.error_type)

        with mock.patch.object(config, "LEARNING_MAX_REVIEW_NOTE_CHARS", 3):
            with self.assertRaises(LearningError) as raised:
                self.store.review_candidate(candidate.id, "approve", "long")
        self.assertEqual("content_too_long", raised.exception.error_type)

    def test_list_filter_and_invalid_filter(self):
        approved, _ = self._create(title="Approved", content="A")
        rejected, _ = self._create(title="Rejected", content="B")
        self._create(title="Pending", content="C")
        self.store.review_candidate(approved.id, "approve")
        self.store.review_candidate(rejected.id, "reject")

        self.assertEqual(1, len(self.store.list_candidates("approved")))
        self.assertEqual(1, len(self.store.list_candidates("rejected")))
        self.assertEqual(1, len(self.store.list_candidates("pending")))
        self.assertEqual(3, len(self.store.list_candidates("all")))
        with self.assertRaises(LearningError) as raised:
            self.store.list_candidates("active")
        self.assertEqual("invalid_argument", raised.exception.error_type)

    def test_only_approved_candidates_enter_typed_bounded_context(self):
        memory, _ = self._create(title="Memory", content="Approved memory")
        skill, _ = self._create(
            kind="skill",
            title="Skill",
            content="Approved procedure",
        )
        rejected, _ = self._create(title="Rejected", content="Must stay out")
        self._create(title="Pending", content="Must also stay out")
        self.store.review_candidate(memory.id, "approve")
        self.store.review_candidate(skill.id, "approve")
        self.store.review_candidate(rejected.id, "reject")

        context = self.store.build_approved_context()

        self.assertEqual([memory.id], context.memory_ids)
        self.assertEqual([skill.id], context.skill_ids)
        self.assertIn("Approved memory", context.memory_messages[0]["content"])
        self.assertIn("Approved procedure", context.skill_messages[0]["content"])
        serialized = json.dumps(
            context.memory_messages + context.skill_messages,
            ensure_ascii=False,
        )
        self.assertNotIn("Must stay out", serialized)
        self.assertNotIn("Must also stay out", serialized)

    def test_context_item_and_character_budgets_are_enforced(self):
        first, _ = self._create(title="First", content="1111")
        second, _ = self._create(title="Second", content="2222")
        self.store.review_candidate(first.id, "approve")
        self.store.review_candidate(second.id, "approve")

        with (
            mock.patch.object(config, "LEARNING_MAX_MEMORY_CONTEXT_ITEMS", 1),
            mock.patch.object(config, "LEARNING_MAX_CONTEXT_CHARS", 60),
        ):
            context = self.store.build_approved_context()

        self.assertLessEqual(len(context.memory_ids), 1)
        self.assertLessEqual(context.char_count, 200)

    def test_workspace_paths_produce_isolated_stores(self):
        original_root = config.WORKSPACE_ROOT
        original_learning_dir = config.LEARNING_DIR
        original_store_file = config.LEARNING_STORE_FILE
        first_root = os.path.join(self.temp_dir.name, "first")
        second_root = os.path.join(self.temp_dir.name, "second")
        try:
            refresh_workspace_paths(first_root)
            first_store = LearningStore()
            first_store.create_candidate(
                kind="memory", title="First", content="One", reason="test"
            )

            refresh_workspace_paths(second_root)
            second_store = LearningStore()

            self.assertEqual([], second_store.list_candidates())
            self.assertNotEqual(first_store.file_path, second_store.file_path)
            self.assertTrue(first_store.file_path.startswith(os.path.abspath(first_root)))
            self.assertTrue(second_store.file_path.startswith(os.path.abspath(second_root)))
        finally:
            config.WORKSPACE_ROOT = original_root
            config.LEARNING_DIR = original_learning_dir
            config.LEARNING_STORE_FILE = original_store_file


class GovernedLearningAgentTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = LearningStore(os.path.join(self.temp_dir.name, "candidates.json"))

    @staticmethod
    def _tool_response(name, arguments):
        function = types.SimpleNamespace(name=name, arguments=json.dumps(arguments))
        call = types.SimpleNamespace(id="learning_call", type="function", function=function)
        return types.SimpleNamespace(content=None, tool_calls=[call])

    class _SequenceLLM:
        def __init__(self, responses):
            self.responses = list(responses)

        def chat_completion_with_tools(self, messages, **kwargs):
            return self.responses.pop(0)

    def _agent(self, responses):
        agent = EchoAgent.__new__(EchoAgent)
        agent.learning = self.store
        agent.tools = ToolRegistry()
        agent.tools.register(ProposeLearningCandidateTool(lambda: self.store))
        agent.llm = self._SequenceLLM(responses)
        return agent

    def test_standard_tool_call_creates_pending_candidate_and_sanitized_trace(self):
        values = {
            "kind": "memory",
            "title": "Stable preference",
            "content": "Use short confirmations.",
            "reason": "Repeated user preference.",
        }
        agent = self._agent(
            [
                self._tool_response("propose_learning_candidate", values),
                types.SimpleNamespace(content="Candidate is pending review.", tool_calls=[]),
            ]
        )
        events = []

        result = agent._run_tool_loop([], event_sink=events.append, trace_id="learning")

        self.assertEqual("Candidate is pending review.", result["text_response"])
        candidates = self.store.list_candidates()
        self.assertEqual(1, len(candidates))
        self.assertEqual("pending", candidates[0].status)
        created = next(event for event in events if event["event"] == "learning_candidate_created")
        self.assertEqual(candidates[0].id, created["candidate_id"])
        self.assertEqual("memory", created["kind"])
        serialized_events = json.dumps(events, ensure_ascii=False)
        self.assertNotIn(values["title"], serialized_events)
        self.assertNotIn(values["content"], serialized_events)
        self.assertNotIn(values["reason"], serialized_events)

    def test_plain_model_text_does_not_create_candidate(self):
        agent = self._agent(
            [types.SimpleNamespace(content="We can discuss memory design.", tool_calls=[])]
        )

        result = agent._run_tool_loop([])

        self.assertEqual("We can discuss memory design.", result["text_response"])
        self.assertEqual([], self.store.list_candidates())

    def test_only_approved_learning_is_exposed_by_agent_context_helper(self):
        pending, _ = self.store.create_candidate(
            kind="memory", title="Pending", content="pending-secret-marker", reason="test"
        )
        approved, _ = self.store.create_candidate(
            kind="skill", title="Approved", content="approved-skill-marker", reason="test"
        )
        self.store.review_candidate(approved.id, "approve")
        agent = EchoAgent.__new__(EchoAgent)
        agent.learning = self.store
        agent._get_learning_store = lambda: self.store
        events = []

        with mock.patch.object(config, "GOVERNED_LEARNING_ENABLED", True), mock.patch.object(
            config, "APPROVED_SKILL_MODE", "search"
        ):
            context = agent._approved_learning_context(events.append, "context")

        serialized = json.dumps(
            context.memory_messages + context.skill_messages,
            ensure_ascii=False,
        )
        self.assertNotIn(pending.id, serialized)
        self.assertNotIn("pending-secret-marker", serialized)
        self.assertNotIn(approved.id, serialized)
        self.assertNotIn("approved-skill-marker", serialized)
        self.assertFalse(any(event["event"] == "approved_learning_context" for event in events))

        eager_events = []
        with mock.patch.object(config, "GOVERNED_LEARNING_ENABLED", True), mock.patch.object(
            config, "APPROVED_SKILL_MODE", "eager"
        ):
            eager = agent._approved_learning_context(eager_events.append, "context")
        eager_serialized = json.dumps(eager.skill_messages, ensure_ascii=False)
        self.assertIn(approved.id, eager_serialized)
        self.assertIn("approved-skill-marker", eager_serialized)
        trace = next(
            event for event in eager_events if event["event"] == "approved_learning_context"
        )
        self.assertEqual(0, trace["memory_count"])
        self.assertEqual(1, trace["skill_count"])
        self.assertNotIn("approved-skill-marker", json.dumps(trace))

    def test_feature_flag_disables_tool_registration_and_context(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.learning = self.store
        with mock.patch.object(config, "GOVERNED_LEARNING_ENABLED", False):
            agent._register_core_tools()
            context = agent._approved_learning_context()

        self.assertIsNone(agent.tools.get_tool("propose_learning_candidate"))
        self.assertIsNone(agent.tools.get_tool("search_approved_learning"))
        self.assertEqual([], context.memory_messages)
        self.assertEqual([], context.skill_messages)

    def test_end_to_end_review_activation_and_rejection_flow(self):
        tool = ProposeLearningCandidateTool(lambda: self.store)
        proposed = json.loads(
            tool.execute(
                kind="memory",
                title="Approved preference",
                content="Use concise confirmations.",
                reason="Stable preference",
            )
        )
        rejected = json.loads(
            tool.execute(
                kind="skill",
                title="Rejected workflow",
                content="Never enter this context.",
                reason="Acceptance test",
            )
        )
        agent = EchoAgent.__new__(EchoAgent)
        agent.learning = self.store
        agent._get_learning_store = lambda: self.store

        with mock.patch.object(config, "GOVERNED_LEARNING_ENABLED", True):
            pending_context = agent._approved_learning_context()
            self.store.review_candidate(proposed["candidate_id"], "approve")
            self.store.review_candidate(rejected["candidate_id"], "reject")
            active_context = agent._approved_learning_context()

        self.assertEqual([], pending_context.memory_messages)
        serialized = json.dumps(
            active_context.memory_messages + active_context.skill_messages,
            ensure_ascii=False,
        )
        self.assertIn("Use concise confirmations.", serialized)
        self.assertNotIn("Never enter this context.", serialized)

        duplicate = json.loads(
            tool.execute(
                kind="memory",
                title="Approved preference",
                content="Use concise confirmations.",
                reason="A repeated proposal",
            )
        )
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(proposed["candidate_id"], duplicate["candidate_id"])

        sensitive = json.loads(
            tool.execute(
                kind="memory",
                title="Credential",
                content="api_key=1234567890abcdef",
                reason="Must be rejected",
            )
        )
        self.assertFalse(sensitive["ok"])
        self.assertEqual("sensitive_content", sensitive["error_type"])

        with mock.patch.object(config, "GOVERNED_LEARNING_ENABLED", False):
            disabled_context = agent._approved_learning_context()
        self.assertEqual([], disabled_context.memory_messages)


if __name__ == "__main__":
    unittest.main()
