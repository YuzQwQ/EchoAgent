import json
import os
import tempfile
import types
import unittest
from unittest import mock

from config import config
from core.agent import EchoAgent
from core.context_assembly import ContextAssembler
from core.learning import LearningStore
from core.memory import MemoryManager
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    ToolRegistry,
    Toolset,
    build_tool_metadata,
)
from core.tools.policy import CompatibilityToolPolicy
from core.tools.retrieval_tools import (
    SearchApprovedLearningTool,
    SearchConversationHistoryTool,
    SearchToolsTool,
)


def _tool_response(name, arguments, call_id="call_1"):
    function = types.SimpleNamespace(name=name, arguments=json.dumps(arguments, ensure_ascii=False))
    call = types.SimpleNamespace(id=call_id, type="function", function=function)
    return types.SimpleNamespace(content=None, tool_calls=[call])


class _SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.schemas = []

    def chat_completion_with_tools(self, messages, tools=None, **kwargs):
        self.schemas.append([item["function"]["name"] for item in tools or []])
        return self.responses.pop(0)


class _DemoTool(BaseTool):
    def __init__(self, name="demo_operation", description=None):
        super().__init__(
            name,
            description or f"Perform the deterministic {name} capability for discovery tests.",
            build_tool_metadata(Toolset.CORE, RiskLevel.LOW, AccessCategory.READ),
        )
        self.calls = []

    def to_dict(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                    "required": ["value"],
                    "additionalProperties": False,
                },
            },
        }

    def execute(self, value=None, **kwargs):
        self.calls.append(value)
        return json.dumps(
            {
                "ok": True,
                "tool": self.name,
                "action": "execute",
                "message": "demo complete",
            }
        )


class ToolDiscoveryTests(unittest.TestCase):
    def _agent(self, responses):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        demo = _DemoTool()
        agent.tools.register(demo)
        agent.tools.register(SearchToolsTool(lambda: agent.tools))
        agent.llm = _SequenceLLM(responses)
        agent.tool_policy = CompatibilityToolPolicy()
        return agent, demo

    def test_catalog_search_prefers_exact_name_and_is_bounded(self):
        registry = ToolRegistry()
        registry.register(_DemoTool())
        registry.register(SearchToolsTool(lambda: registry))

        exact = registry.search_catalog("demo_operation", limit=20)
        missing = registry.search_catalog("capability-that-does-not-exist", limit=5)

        self.assertEqual("demo_operation", exact[0]["name"])
        self.assertLessEqual(len(exact), config.TOOL_DISCOVERY_MAX_RESULTS)
        self.assertEqual([], missing)
        self.assertNotIn("search_tools", [item["name"] for item in exact])

    def test_registered_catalog_supports_common_chinese_capability_queries(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent._register_core_tools()

        history = agent.tools.search_catalog("历史对话", limit=5)
        vault = agent.tools.search_catalog("本地知识库", limit=5)
        web = agent.tools.search_catalog("搜索互联网", limit=5)

        self.assertEqual("search_conversation_history", history[0]["name"])
        self.assertEqual("search_vault", vault[0]["name"])
        self.assertEqual("search_web", web[0]["name"])

    def test_search_then_execute_expands_only_later_rounds(self):
        agent, demo = self._agent(
            [
                _tool_response("search_tools", {"query": "demo operation"}, "search"),
                _tool_response("demo_operation", {"value": "ok"}, "execute"),
                types.SimpleNamespace(content="finished naturally", tool_calls=[]),
            ]
        )
        events = []

        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            result = agent._run_tool_loop([], event_sink=events.append, trace_id="discover")

        self.assertEqual("finished naturally", result["text_response"])
        self.assertEqual(["ok"], demo.calls)
        self.assertEqual(["search_tools"], agent.llm.schemas[0])
        self.assertEqual(
            ["demo_operation", "search_tools"],
            agent.llm.schemas[1],
        )
        discovery = next(event for event in events if event["event"] == "tool_discovery")
        self.assertEqual(["demo_operation"], discovery["discovered_tools"])

    def test_discovered_schemas_persist_only_for_the_same_connection(self):
        agent, demo = self._agent(
            [
                _tool_response("search_tools", {"query": "demo operation"}, "search"),
                _tool_response("demo_operation", {"value": "first"}, "execute"),
                types.SimpleNamespace(content="first complete", tool_calls=[]),
            ]
        )

        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            agent._run_tool_loop([], confirmation_owner="owner-a")

            agent.llm = _SequenceLLM(
                [types.SimpleNamespace(content="follow-up", tool_calls=[])]
            )
            agent._run_tool_loop([], confirmation_owner="owner-a")
            self.assertEqual(
                ["demo_operation", "search_tools"],
                agent.llm.schemas[0],
            )

            agent.llm = _SequenceLLM(
                [types.SimpleNamespace(content="separate connection", tool_calls=[])]
            )
            agent._run_tool_loop([], confirmation_owner="owner-b")
            self.assertEqual(["search_tools"], agent.llm.schemas[0])

            self.assertEqual(1, agent.clear_discovered_tools("owner-a"))
            agent.llm = _SequenceLLM(
                [types.SimpleNamespace(content="cache cleared", tool_calls=[])]
            )
            agent._run_tool_loop([], confirmation_owner="owner-a")
            self.assertEqual(["search_tools"], agent.llm.schemas[0])

        self.assertEqual(["first"], demo.calls)

    def test_hidden_tool_is_not_executed_and_full_mode_is_rollback(self):
        agent, demo = self._agent(
            [
                _tool_response("demo_operation", {"value": "blocked"}),
                types.SimpleNamespace(content="I need to search first.", tool_calls=[]),
            ]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            result = agent._run_tool_loop([])
        self.assertEqual([], demo.calls)
        self.assertEqual("tool_not_discovered", result["executed_tools"][0]["payload"]["error_type"])

        full_agent, full_demo = self._agent(
            [
                _tool_response("demo_operation", {"value": "allowed"}),
                types.SimpleNamespace(content="done", tool_calls=[]),
            ]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
            full_agent._run_tool_loop([])
        self.assertEqual(["allowed"], full_demo.calls)
        self.assertEqual(
            ["demo_operation", "search_tools"],
            full_agent.llm.schemas[0],
        )

    def test_plain_text_does_not_search_or_expand_catalog(self):
        agent, demo = self._agent(
            [types.SimpleNamespace(content="ordinary discussion", tool_calls=[])]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            result = agent._run_tool_loop([])
        self.assertEqual("ordinary discussion", result["text_response"])
        self.assertEqual([], demo.calls)
        self.assertEqual([["search_tools"]], agent.llm.schemas)

    def test_multiple_searches_accumulate_schemas_and_respect_round_limit(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(_DemoTool("first_operation"))
        agent.tools.register(_DemoTool("second_operation"))
        agent.tools.register(SearchToolsTool(lambda: agent.tools))
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM(
            [
                _tool_response("search_tools", {"query": "first_operation"}, "first"),
                _tool_response("search_tools", {"query": "second_operation"}, "second"),
                types.SimpleNamespace(content="catalog ready", tool_calls=[]),
            ]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            agent._run_tool_loop([])
        self.assertEqual(
            ["first_operation", "second_operation", "search_tools"],
            agent.llm.schemas[2],
        )

        limited, _ = self._agent(
            [
                _tool_response("search_tools", {"query": "demo_operation"}, f"search-{index}")
                for index in range(5)
            ]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            stopped = limited._run_tool_loop([], max_tool_rounds=5)
        self.assertIn("工具调用次数过多", stopped["text_response"])
        self.assertEqual(5, len(limited.llm.schemas))


class ConversationRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.history_path = os.path.join(self.tempdir.name, "conversation.json")
        self.legacy_path = os.path.join(self.tempdir.name, "missing-legacy.json")
        self.memories = []

    def tearDown(self):
        for memory in self.memories:
            memory.flush()
        self.tempdir.cleanup()

    def _memory(self):
        with mock.patch.object(config, "LEGACY_HISTORY_FILE", self.legacy_path):
            memory = MemoryManager(self.history_path)
        self.memories.append(memory)
        return memory

    def test_old_history_normalizes_archive_and_archived_messages_are_bounded(self):
        with open(self.history_path, "w", encoding="utf-8") as handle:
            json.dump({"summary": "", "messages": []}, handle)
        memory = self._memory()
        self.assertEqual([], memory.load_data()["archived_messages"])

        memory.add_message("user", "first archive marker")
        memory.add_message("assistant", "second archive marker")
        memory.add_message("user", "third active marker")
        with mock.patch.object(config, "HISTORY_ARCHIVE_MAX_MESSAGES", 1):
            removed = memory.pop_oldest_messages(2)
        self.assertEqual(2, len(removed))
        archive = memory.get_archived_messages()
        self.assertEqual(1, len(archive))
        self.assertIn("second archive marker", archive[0]["content"])

    def test_search_ranks_active_archive_and_summary_with_bounded_snippets(self):
        memory = self._memory()
        data = memory.load_data()
        data["summary"] = "Project Aurora summary decision"
        data["messages"] = [
            {"role": "assistant", "content": "Aurora active detail " + "x" * 200},
            {"role": "user", "content": "current Aurora search request"},
        ]
        data["archived_messages"] = [
            {
                "id": "hm_saved",
                "role": "user",
                "content": "Aurora archived exact decision",
                "archived_at": "2026-07-15T00:00:00Z",
            }
        ]
        memory.save_data(data, force=True)

        with mock.patch.object(config, "HISTORY_SEARCH_MAX_SNIPPET_CHARS", 80):
            results = memory.search_conversation("Aurora", limit=20)

        self.assertEqual({"active", "archive", "summary"}, {item["source"] for item in results})
        self.assertNotIn("current Aurora search request", json.dumps(results))
        self.assertTrue(any(item["truncated"] for item in results))
        self.assertLessEqual(len(results), config.HISTORY_SEARCH_MAX_RESULTS)
        self.assertEqual([], memory.search_conversation("no-such-history-marker"))

    def test_rolling_summary_archives_removed_turn_before_updating_summary(self):
        memory = self._memory()
        for role, content in (
            ("user", "old user detail"),
            ("assistant", "old assistant detail"),
            ("user", "recent user"),
            ("assistant", "recent assistant"),
        ):
            memory.add_message(role, content)

        class SummaryLLM:
            def chat_stream(self, messages):
                yield "bounded summary"

        agent = EchoAgent.__new__(EchoAgent)
        agent.memory = memory
        agent.llm = SummaryLLM()
        with mock.patch.object(config, "MAX_HISTORY_ROUNDS", 1):
            agent._summarize_if_needed()

        archived = memory.get_archived_messages()
        self.assertEqual(["old user detail", "old assistant detail"], [
            item["content"] for item in archived
        ])
        self.assertEqual("bounded summary", memory.get_summary())

    def test_history_tool_trace_excludes_query_and_snippets(self):
        marker_query = "private-query-marker"
        marker_snippet = "private-history-snippet"

        class StubMemory:
            def search_conversation(self, query, limit):
                return [
                    {
                        "source": "archive",
                        "source_ref": "archive:hm_1",
                        "role": "user",
                        "snippet": marker_snippet,
                        "truncated": False,
                        "score": 10,
                    }
                ]

        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(SearchConversationHistoryTool(lambda: StubMemory()))
        agent.tools.register(SearchToolsTool(lambda: agent.tools))
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM(
            [
                _tool_response("search_tools", {"query": "conversation history"}, "discover"),
                _tool_response(
                    "search_conversation_history",
                    {"query": marker_query},
                    "history",
                ),
                types.SimpleNamespace(content="found it", tool_calls=[]),
            ]
        )
        events = []
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            agent._run_tool_loop([], event_sink=events.append, trace_id="history")
        serialized = json.dumps(events, ensure_ascii=False)
        self.assertNotIn(marker_query, serialized)
        self.assertNotIn(marker_snippet, serialized)
        retrieval = next(event for event in events if event["event"] == "conversation_retrieval")
        self.assertEqual("archive:hm_1", retrieval["results"][0]["source_ref"])

    def test_separate_history_files_are_isolated(self):
        first = self._memory()
        second_path = os.path.join(self.tempdir.name, "second.json")
        with mock.patch.object(config, "LEGACY_HISTORY_FILE", self.legacy_path):
            second = MemoryManager(second_path)
        self.memories.append(second)
        first.add_message("assistant", "workspace-one-only-marker")
        second.add_message("assistant", "workspace-two-only-marker")

        self.assertEqual([], second.search_conversation("workspace-one-only-marker"))
        self.assertEqual([], first.search_conversation("workspace-two-only-marker"))


class ApprovedLearningRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.store = LearningStore(os.path.join(self.tempdir.name, "candidates.json"))

    def tearDown(self):
        self.tempdir.cleanup()

    def _candidate(self, kind, title, content, status=None):
        candidate, _ = self.store.create_candidate(
            kind=kind,
            title=title,
            content=content,
            reason="test reason",
        )
        if status:
            self.store.review_candidate(candidate.id, status)
        return candidate

    def test_search_returns_only_approved_and_filters_kind(self):
        memory = self._candidate("memory", "Aurora preference", "Use concise Aurora replies", "approve")
        skill = self._candidate("skill", "Aurora workflow", "Step one for Aurora", "approve")
        pending = self._candidate("skill", "Aurora pending", "pending-private-marker")
        rejected = self._candidate("skill", "Aurora rejected", "rejected-private-marker", "reject")

        results = self.store.search_approved("Aurora", kind="skill", limit=20)
        serialized = json.dumps(results, ensure_ascii=False)
        self.assertEqual([skill.id], [item["id"] for item in results])
        self.assertNotIn(memory.id, serialized)
        self.assertNotIn(pending.id, serialized)
        self.assertNotIn(rejected.id, serialized)
        self.assertNotIn("pending-private-marker", serialized)
        self.assertEqual([], self.store.search_approved("missing-learning-marker"))

    def test_skill_search_mode_omits_eager_skill_and_eager_mode_restores_it(self):
        skill = self._candidate("skill", "Reusable workflow", "Do the approved steps", "approve")

        search_context = self.store.build_approved_context(include_skills=False)
        eager_context = self.store.build_approved_context(include_skills=True)

        self.assertEqual([], search_context.skill_messages)
        self.assertNotIn(skill.id, search_context.skill_ids)
        self.assertIn(skill.id, json.dumps(eager_context.skill_messages))

    def test_learning_tool_and_trace_shape_do_not_expose_private_fields(self):
        candidate = self._candidate(
            "skill",
            "Private title marker",
            "private approved learning content marker",
            "approve",
        )
        tool = SearchApprovedLearningTool(lambda: self.store)
        payload = json.loads(tool.execute(query="Private", kind="skill"))
        self.assertEqual(candidate.id, payload["results"][0]["id"])

        agent = EchoAgent.__new__(EchoAgent)
        safe = agent._trace_tool_result_fields(tool.name, payload)
        serialized = json.dumps(safe, ensure_ascii=False)
        self.assertIn(candidate.id, serialized)
        self.assertNotIn("Private title marker", serialized)
        self.assertNotIn("private approved learning content marker", serialized)

    def test_discovery_to_approved_skill_retrieval_returns_natural_reply(self):
        candidate = self._candidate(
            "skill",
            "Deploy workflow",
            "Run tests before packaging.",
            "approve",
        )
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent.tools.register(SearchApprovedLearningTool(lambda: self.store))
        agent.tools.register(SearchToolsTool(lambda: agent.tools))
        agent.tool_policy = CompatibilityToolPolicy()
        agent.llm = _SequenceLLM(
            [
                _tool_response("search_tools", {"query": "approved skill workflow"}, "discover"),
                _tool_response(
                    "search_approved_learning",
                    {"query": "Deploy", "kind": "skill"},
                    "learning",
                ),
                types.SimpleNamespace(content="I found the approved deployment workflow.", tool_calls=[]),
            ]
        )
        events = []
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            result = agent._run_tool_loop([], event_sink=events.append, trace_id="learning")
        self.assertEqual(
            "I found the approved deployment workflow.",
            result["text_response"],
        )
        payload = next(
            item["payload"]
            for item in result["executed_tools"]
            if item["tool"] == "search_approved_learning"
        )
        self.assertEqual(candidate.id, payload["results"][0]["id"])
        serialized_events = json.dumps(events, ensure_ascii=False)
        self.assertNotIn("Run tests before packaging.", serialized_events)


class ContextCompressionTests(unittest.TestCase):
    def test_under_budget_trim_preserves_exact_messages_and_inputs(self):
        session = [
            {"role": "system", "content": "base"},
            {"role": "assistant", "content": "old"},
            {"role": "user", "content": "current"},
        ]
        original = json.loads(json.dumps(session))
        result = ContextAssembler(500).assemble(session, compression_mode="trim")

        self.assertEqual(original, result.messages)
        self.assertEqual(original, session)
        self.assertFalse(result.diagnostics.compressed)
        self.assertEqual(0, result.diagnostics.removed_message_count)

    def test_trim_removes_old_session_turn_and_preserves_protected_messages(self):
        session = [
            {"role": "system", "content": "base-system"},
            {"role": "user", "content": "old-user-" + "a" * 100},
            {"role": "assistant", "content": "old-assistant-" + "b" * 100},
            {"role": "user", "content": "current-user"},
        ]
        policy = [{"role": "system", "content": "required-policy"}]
        result = ContextAssembler(150).assemble(
            session,
            policy_messages=policy,
            compression_mode="trim",
        )
        serialized = json.dumps(result.messages, ensure_ascii=False)
        self.assertNotIn("old-user", serialized)
        self.assertNotIn("old-assistant", serialized)
        self.assertIn("base-system", serialized)
        self.assertIn("current-user", serialized)
        self.assertIn("required-policy", serialized)
        self.assertIn("上下文预算", serialized)
        self.assertTrue(result.diagnostics.compressed)
        self.assertEqual(2, result.diagnostics.removed_by_source["session"])
        self.assertFalse(result.diagnostics.over_budget)

    def test_protected_overflow_is_preserved_and_diagnose_mode_never_trims(self):
        session = [
            {"role": "system", "content": "s" * 100},
            {"role": "user", "content": "u" * 100},
        ]
        policy = [{"role": "system", "content": "p" * 100}]
        trimmed = ContextAssembler(50).assemble(
            session,
            policy_messages=policy,
            compression_mode="trim",
        )
        diagnosed = ContextAssembler(50).assemble(
            session,
            policy_messages=policy,
            compression_mode="diagnose",
        )
        self.assertTrue(trimmed.diagnostics.over_budget)
        self.assertFalse(trimmed.diagnostics.compressed)
        self.assertEqual(3, len(trimmed.messages))
        self.assertFalse(diagnosed.diagnostics.compressed)
        self.assertEqual(3, len(diagnosed.messages))

    def test_optional_sources_are_removed_in_memory_skill_knowledge_order(self):
        result = ContextAssembler(300).assemble(
            [
                {"role": "system", "content": "base"},
                {"role": "user", "content": "current"},
            ],
            memory_messages=[{"role": "system", "content": "memory-" + "m" * 180}],
            skill_messages=[{"role": "system", "content": "skill-" + "s" * 50}],
            knowledge_messages=[{"role": "system", "content": "knowledge-" + "k" * 50}],
            policy_messages=[{"role": "system", "content": "policy"}],
            compression_mode="trim",
        )
        serialized = json.dumps(result.messages)
        self.assertNotIn("memory-", serialized)
        self.assertIn("skill-", serialized)
        self.assertIn("knowledge-", serialized)
        self.assertEqual(1, result.diagnostics.removed_by_source["memory"])
        self.assertEqual(0, result.diagnostics.removed_by_source["skill"])

    def test_agent_emits_sanitized_context_compressed_event(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.context_assembler = ContextAssembler(140)
        events = []
        private_old = "private-old-context-" + "x" * 200

        with mock.patch.object(config, "CONTEXT_ASSEMBLY_MODE", "new"), mock.patch.object(
            config, "CONTEXT_COMPRESSION_MODE", "trim"
        ):
            messages = agent._finalize_context_assembly(
                session_context=[
                    {"role": "system", "content": "base"},
                    {"role": "assistant", "content": private_old},
                    {"role": "user", "content": "current"},
                ],
                legacy_context=[],
                memory_messages=[],
                knowledge_messages=[],
                skill_messages=[],
                policy_messages=[{"role": "system", "content": "policy"}],
                event_sink=events.append,
                trace_id="context",
            )
        self.assertNotIn(private_old, json.dumps(messages))
        event = next(item for item in events if item["event"] == "context_compressed")
        self.assertEqual(1, event["removed_message_count"])
        self.assertNotIn(private_old, json.dumps(events))


if __name__ == "__main__":
    unittest.main()
