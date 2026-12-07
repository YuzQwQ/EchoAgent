import types
import unittest
from dataclasses import FrozenInstanceError
from unittest import mock

from config import config
from core.agent import EchoAgent
from core.context_assembly import ContextAssembler, ContextSource
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    ToolRegistry,
    Toolset,
    build_tool_metadata,
)
from core.tools.policy import CompatibilityToolPolicy, EnforcingToolPolicy, build_tool_policy
from core.tools.system_tools import GetCurrentTimeTool, WriteTextFileTool


EXPECTED_TOOL_SCHEMAS = [
    ("VisionModule", [], []),
    ("TTSModule", [], []),
    ("MemorySystem", [], []),
    ("SystemSelfAwareness", [], []),
    ("ProjectHistory", [], []),
    ("GetCurrentTime", [], []),
    ("create_text_file", ["path"], ["path"]),
    ("write_text_file", ["path", "content"], ["path", "content"]),
    ("append_text_file", ["path", "content"], ["path", "content"]),
    ("read_text_file", ["path"], ["path"]),
    ("copy_to_clipboard", ["content"], ["content"]),
    ("read_clipboard", [], []),
    ("list_windows", ["filter"], []),
    ("screenshot_window", ["window_title"], ["window_title"]),
    ("observe_window", ["window_title", "mode", "context"], ["window_title"]),
    ("search_vault", ["query", "scopes", "limit"], ["query"]),
    ("read_vault_page", ["path", "heading", "line_start"], ["path"]),
    ("search_web", ["query", "limit"], ["query"]),
    ("scrape_web_page", ["url"], ["url"]),
    (
        "propose_learning_candidate",
        ["kind", "title", "content", "reason"],
        ["kind", "title", "content", "reason"],
    ),
    ("search_tools", ["query", "limit"], ["query"]),
    ("search_conversation_history", ["query", "limit"], ["query"]),
    ("search_approved_learning", ["query", "kind", "limit"], ["query"]),
]

EXPECTED_TOOL_METADATA = {
    "VisionModule": ("core", "low", ["external", "read"], ["chat", "observer"], False),
    "TTSModule": ("core", "low", ["control"], ["chat", "observer"], False),
    "MemorySystem": ("core", "low", ["read"], ["chat"], False),
    "SystemSelfAwareness": ("core", "low", ["read"], ["chat"], False),
    "ProjectHistory": ("core", "low", ["read"], ["chat"], False),
    "GetCurrentTime": ("core", "low", ["read"], ["background", "chat"], False),
    "create_text_file": ("local-files", "medium", ["write"], ["chat"], True),
    "write_text_file": ("local-files", "medium", ["write"], ["chat"], True),
    "append_text_file": ("local-files", "medium", ["write"], ["chat"], True),
    "read_text_file": ("local-files", "low", ["read"], ["background", "chat"], False),
    "copy_to_clipboard": (
        "clipboard",
        "medium",
        ["control", "write"],
        ["chat"],
        False,
    ),
    "read_clipboard": ("clipboard", "medium", ["read"], ["background", "chat"], True),
    "list_windows": (
        "windows",
        "low",
        ["read"],
        ["background", "chat", "observer"],
        False,
    ),
    "screenshot_window": (
        "windows",
        "medium",
        ["read"],
        ["chat", "observer"],
        True,
    ),
    "observe_window": (
        "observer",
        "medium",
        ["external", "read"],
        ["chat", "observer"],
        True,
    ),
    "search_vault": ("vault", "low", ["read"], ["background", "chat"], False),
    "read_vault_page": ("vault", "low", ["read"], ["background", "chat"], False),
    "search_web": (
        "web",
        "medium",
        ["external", "read"],
        ["background", "chat"],
        False,
    ),
    "scrape_web_page": (
        "web",
        "medium",
        ["external", "read"],
        ["background", "chat"],
        False,
    ),
    "propose_learning_candidate": ("learning", "low", ["write"], ["chat"], False),
    "search_tools": ("core", "low", ["read"], ["background", "chat"], False),
    "search_conversation_history": ("core", "low", ["read"], ["chat"], False),
    "search_approved_learning": (
        "learning",
        "low",
        ["read"],
        ["background", "chat"],
        False,
    ),
}


class _ContextMemory:
    def __init__(self, messages=None):
        self.messages = list(
            messages
            if messages is not None
            else [{"role": "assistant", "content": "OLDER_ASSISTANT"}]
        )

    def add_message(self, role, content):
        self.messages.append({"role": role, "content": content})

    def increment_turn(self):
        return 1

    def add_l2_event(self, *args, **kwargs):
        raise AssertionError("No context event should be written in this test")

    def get_context(self):
        return [{"role": "system", "content": "BASE_SYSTEM"}, *self.messages]


class _KnowledgeRag:
    def search(self, query, top_k=1):
        return [query]

    def format_results(self, results):
        return "KNOWLEDGE_CONTEXT"


class _SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)

    def chat_completion_with_tools(self, messages, *args, **kwargs):
        return self.responses.pop(0)


def _tool_response(name, arguments, call_id="call_1"):
    function = types.SimpleNamespace(name=name, arguments=arguments)
    tool_call = types.SimpleNamespace(id=call_id, type="function", function=function)
    return types.SimpleNamespace(content=None, tool_calls=[tool_call])


class AgentRuntimeCharacterizationTests(unittest.TestCase):
    def _registered_agent(self, legacy_desktop_tools=True):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        with mock.patch.object(config, 'LEGACY_DESKTOP_READ_TOOLS_ENABLED', legacy_desktop_tools):
            agent._register_core_tools()
        return agent

    def test_scoped_observation_default_keeps_legacy_window_tools_unavailable(self):
        agent = self._registered_agent(legacy_desktop_tools=False)
        names = {item['name'] for item in agent.tools.get_catalog()}
        self.assertTrue(names.isdisjoint({'list_windows', 'screenshot_window', 'observe_window'}))
        self.assertIn('GetCurrentTime', names)

    def _capture_chat_context(
        self,
        mode,
        *,
        user_input="terraria status",
        memory_prompt="MEMORY_CONTEXT",
        rag=True,
        prior_messages=None,
    ):
        old_mode = config.CONTEXT_ASSEMBLY_MODE
        config.CONTEXT_ASSEMBLY_MODE = mode
        try:
            agent = EchoAgent.__new__(EchoAgent)
            agent.memory = _ContextMemory(prior_messages)
            agent.rag = _KnowledgeRag() if rag else None
            agent.l2_max_items = 50
            agent.context_assembler = ContextAssembler(120_000)
            agent._extract_context_event = lambda value: None
            agent._build_layered_memory_prompt = lambda *args, **kwargs: memory_prompt
            agent._run_async_summary = lambda: None
            captured = {}

            def run_tool_loop(context, **kwargs):
                captured["context"] = list(context)
                return {"tool_calls": 0, "executed_tools": [], "text_response": "ok"}

            agent._run_tool_loop = run_tool_loop
            events = []
            response = "".join(agent.chat(user_input, event_sink=events.append))
            return response, captured["context"], events
        finally:
            config.CONTEXT_ASSEMBLY_MODE = old_mode

    def test_canonical_tool_order_and_schema_signatures(self):
        agent = self._registered_agent()

        actual = []
        for tool in agent.tools.get_all_tools():
            function = tool.to_dict()["function"]
            parameters = function["parameters"]
            actual.append(
                (
                    function["name"],
                    list(parameters.get("properties", {})),
                    list(parameters.get("required", [])),
                )
            )

        self.assertEqual(EXPECTED_TOOL_SCHEMAS, actual)

    def test_registered_tools_have_explicit_metadata(self):
        agent = self._registered_agent()
        catalog = agent.tools.get_catalog()
        actual = {
            item["name"]: (
                item["toolset"],
                item["risk_level"],
                item["access"],
                item["allowed_modes"],
                item["requires_confirmation"],
            )
            for item in catalog
        }

        self.assertEqual(EXPECTED_TOOL_METADATA, actual)
        self.assertEqual(
            [name for name, _, _ in EXPECTED_TOOL_SCHEMAS],
            [item["name"] for item in catalog],
        )

    def test_tool_metadata_is_immutable_and_typed(self):
        agent = self._registered_agent()
        metadata = agent.tools.get_metadata("write_text_file")

        self.assertEqual(Toolset.LOCAL_FILES, metadata.toolset)
        self.assertEqual(RiskLevel.MEDIUM, metadata.risk_level)
        self.assertEqual(frozenset({AccessCategory.WRITE}), metadata.access)
        self.assertEqual(frozenset({RuntimeMode.CHAT}), metadata.allowed_modes)
        self.assertTrue(metadata.requires_confirmation)
        with self.assertRaises(FrozenInstanceError):
            metadata.requires_confirmation = False

    def test_tool_without_metadata_is_rejected(self):
        class IncompleteTool(BaseTool):
            def __init__(self):
                super().__init__("incomplete", "missing metadata", None)

            def execute(self, **kwargs):
                return "unused"

        with self.assertRaisesRegex(TypeError, "requires complete ToolMetadata"):
            IncompleteTool()

    def test_compatibility_policy_is_audit_only(self):
        tool = WriteTextFileTool()

        decision = CompatibilityToolPolicy().evaluate(tool, RuntimeMode.CHAT)

        self.assertTrue(decision.allowed)
        self.assertTrue(decision.requires_confirmation)
        self.assertTrue(decision.mode_declared)
        self.assertEqual("compatibility_mode", decision.reason)
        self.assertEqual("compatibility", decision.policy_mode)

    def test_enforcing_policy_requires_confirmation_and_denies_unknown_mode(self):
        tool = WriteTextFileTool()
        policy = EnforcingToolPolicy()

        confirmation = policy.evaluate(tool, RuntimeMode.CHAT)
        denied = policy.evaluate(tool, RuntimeMode.OBSERVER)

        self.assertFalse(confirmation.allowed)
        self.assertTrue(confirmation.requires_confirmation)
        self.assertEqual("confirmation_required", confirmation.reason)
        self.assertFalse(denied.allowed)
        self.assertFalse(denied.requires_confirmation)
        self.assertEqual("runtime_mode_denied", denied.reason)

    def test_policy_factory_keeps_explicit_compatibility_rollback(self):
        self.assertIsInstance(build_tool_policy("enforce"), EnforcingToolPolicy)
        self.assertIsInstance(build_tool_policy("compatibility"), CompatibilityToolPolicy)

    def test_policy_trace_is_sanitized_and_does_not_change_execution(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(GetCurrentTimeTool())
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM([
            _tool_response("GetCurrentTime", '{}'),
            types.SimpleNamespace(content="done", tool_calls=[]),
        ])
        events = []

        result = agent._run_tool_loop([], event_sink=events.append, trace_id="policy-test")

        self.assertEqual(1, result["tool_calls"])
        self.assertEqual("done", result["text_response"])
        policy_event = next(event for event in events if event["event"] == "capability_policy")
        self.assertTrue(policy_event["allowed"])
        self.assertEqual("core", policy_event["toolset"])
        self.assertEqual("low", policy_event["risk_level"])
        self.assertNotIn("arguments", policy_event)
        self.assertNotIn("content", policy_event)
        self.assertNotIn("path", policy_event)

    def test_policy_does_not_repair_invalid_arguments_or_unknown_tools(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(GetCurrentTimeTool())
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM([
            _tool_response("GetCurrentTime", '{'),
            _tool_response("made_up_tool", '{}', call_id="call_2"),
            types.SimpleNamespace(content="stopped", tool_calls=[]),
        ])
        events = []

        result = agent._run_tool_loop([], event_sink=events.append)

        self.assertEqual("invalid_arguments", result["executed_tools"][0]["payload"]["error_type"])
        self.assertEqual("unknown_tool", result["executed_tools"][1]["payload"]["error_type"])
        policy_events = [event for event in events if event["event"] == "capability_policy"]
        self.assertEqual(["GetCurrentTime"], [event["tool"] for event in policy_events])

    def test_policy_preserves_executor_exception_result(self):
        class ExplodingTool(BaseTool):
            def __init__(self):
                super().__init__(
                    "explode",
                    "raises for testing",
                    build_tool_metadata(Toolset.CORE, RiskLevel.LOW, AccessCategory.READ),
                )

            def execute(self, **kwargs):
                raise RuntimeError("boom")

            def to_dict(self):
                return {"type": "function", "function": {
                    "name": self.name, "parameters": {"type": "object", "properties": {}}}}

        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(ExplodingTool())
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM([
            _tool_response("explode", '{}'),
            types.SimpleNamespace(content="failed naturally", tool_calls=[]),
        ])

        result = agent._run_tool_loop([])

        self.assertEqual(
            "execution_exception",
            result["executed_tools"][0]["payload"]["error_type"],
        )
        self.assertEqual("failed naturally", result["text_response"])

    def test_legacy_chat_context_ordering(self):
        response, context, _ = self._capture_chat_context("legacy")

        self.assertEqual("ok", response)
        self.assertEqual(
            ["system", "assistant", "system", "system", "system", "user"],
            [message["role"] for message in context],
        )
        self.assertEqual("BASE_SYSTEM", context[0]["content"])
        self.assertEqual("OLDER_ASSISTANT", context[1]["content"])
        self.assertEqual("MEMORY_CONTEXT", context[2]["content"])
        self.assertTrue(context[3]["content"].startswith("KNOWLEDGE_CONTEXT"))
        self.assertIn("【守则】", context[4]["content"])
        self.assertEqual("terraria status", context[5]["content"])

    def test_new_context_assembly_matches_legacy_path(self):
        _, legacy_context, _ = self._capture_chat_context("legacy")
        _, new_context, events = self._capture_chat_context("new")

        self.assertEqual(legacy_context, new_context)
        context_event = next(event for event in events if event["event"] == "context_assembled")
        self.assertEqual("new", context_event["assembly_mode"])
        self.assertFalse(context_event["over_budget"])
        self.assertEqual(0, context_event["sources"]["skill"]["message_count"])
        serialized = str(context_event)
        self.assertNotIn("MEMORY_CONTEXT", serialized)
        self.assertNotIn("KNOWLEDGE_CONTEXT", serialized)
        self.assertNotIn("terraria status", serialized)

    def test_context_assembler_orders_sources_without_mutating_inputs(self):
        session = [
            {"role": "system", "content": "base"},
            {"role": "assistant", "content": "old"},
            {"role": "user", "content": "current"},
        ]
        original = [dict(message) for message in session]

        result = ContextAssembler(1_000).assemble(
            session,
            memory_messages=[{"role": "system", "content": "memory"}],
            knowledge_messages=[{"role": "system", "content": "knowledge"}],
            skill_messages=[],
            policy_messages=[{"role": "system", "content": "policy"}],
        )

        self.assertEqual(original, session)
        self.assertEqual(
            ["base", "old", "memory", "knowledge", "policy", "current"],
            [message["content"] for message in result.messages],
        )
        self.assertEqual(
            {source.value for source in ContextSource},
            set(result.diagnostics.sources),
        )

    def test_context_budget_is_diagnostic_only(self):
        content = "sensitive-value-" * 20
        result = ContextAssembler(10).assemble(
            [{"role": "user", "content": content}],
            skill_messages=[],
        )

        self.assertTrue(result.diagnostics.over_budget)
        self.assertEqual(content, result.messages[-1]["content"])
        self.assertNotIn(content, str(result.diagnostics.to_trace_fields()))

    def test_new_assembler_handles_empty_memory_observer_and_long_history(self):
        scenarios = [
            (
                [{"role": "system", "content": "base"}, {"role": "user", "content": "hello"}],
                [],
            ),
            (
                [
                    {"role": "system", "content": "base"},
                    {"role": "user", "content": "visual observer input"},
                ],
                [{"role": "system", "content": "observer policy"}],
            ),
            (
                [
                    {"role": "assistant" if index % 2 else "user", "content": f"turn-{index}"}
                    for index in range(40)
                ],
                [{"role": "system", "content": "long-session policy"}],
            ),
        ]

        assembler = ContextAssembler(100_000)
        for session, policy in scenarios:
            with self.subTest(message_count=len(session), policy=bool(policy)):
                result = assembler.assemble(session, policy_messages=policy, skill_messages=[])
                self.assertEqual(len(session) + len(policy), len(result.messages))
                self.assertEqual(0, result.diagnostics.sources["skill"].message_count)
                self.assertEqual(len(session), result.diagnostics.sources["session"].message_count)


if __name__ == "__main__":
    unittest.main()
