import copy
import time
import types
import unittest
from dataclasses import replace

from core.agent import EchoAgent
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    ToolRegistry,
    Toolset,
    build_tool_metadata,
)
from core.tools.confirmation import ConfirmationLookupError
from core.tools.policy import EnforcingToolPolicy


class _CountingProtectedTool(BaseTool):
    def __init__(self, name="protected_write", allowed_modes=(RuntimeMode.CHAT,)):
        super().__init__(
            name,
            "Protected test operation",
            build_tool_metadata(
                Toolset.LOCAL_FILES,
                RiskLevel.MEDIUM,
                AccessCategory.WRITE,
                allowed_modes=allowed_modes,
                requires_confirmation=True,
            ),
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
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["path", "content"],
                },
            },
        }

    def execute(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return "protected operation completed"


class _SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.messages = []

    def chat_completion_with_tools(self, messages, *args, **kwargs):
        self.messages.append(copy.deepcopy(messages))
        return self.responses.pop(0)


def _tool_response(*calls):
    tool_calls = []
    for index, (name, arguments) in enumerate(calls, start=1):
        function = types.SimpleNamespace(name=name, arguments=arguments)
        tool_calls.append(
            types.SimpleNamespace(
                id=f"call_{index}",
                type="function",
                function=function,
            )
        )
    return types.SimpleNamespace(content=None, tool_calls=tool_calls)


def _text_response(content):
    return types.SimpleNamespace(content=content, tool_calls=[])


class ToolConfirmationTests(unittest.TestCase):
    def _agent(self, tools, responses):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        for tool in tools:
            agent.tools.register(tool)
        agent.tool_policy = EnforcingToolPolicy()
        agent.llm = _SequenceLLM(responses)
        return agent

    def _pending_id(self, events):
        request = next(
            event for event in events if event.get("type") == "tool_confirmation_required"
        )
        return request["confirmation_id"]

    def test_approval_executes_frozen_call_once_and_resumes_original_messages(self):
        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [
                _tool_response(
                    ("protected_write", '{"path":"todo.txt","content":"secret"}')
                ),
                _text_response("已完成受保护操作"),
            ],
        )
        events = []

        pending = agent._run_tool_loop(
            [{"role": "user", "content": "do it"}],
            event_sink=events.append,
            trace_id="confirm",
            confirmation_owner="owner-a",
        )

        self.assertIn("pending_confirmation", pending)
        self.assertEqual([], tool.calls)
        request = pending["pending_confirmation"]
        self.assertEqual("todo.txt", request["target"])
        self.assertNotIn("content", request)
        self.assertNotIn("arguments", request)

        response = "".join(
            agent.resolve_tool_confirmation(
                self._pending_id(events), True, "owner-a", event_sink=events.append
            )
        )

        self.assertEqual("已完成受保护操作", response)
        self.assertEqual([{"path": "todo.txt", "content": "secret"}], tool.calls)
        roles = [message["role"] for message in agent.llm.messages[-1]]
        self.assertIn("assistant", roles)
        self.assertIn("tool", roles)
        policy_trace = next(event for event in events if event.get("event") == "capability_policy")
        self.assertFalse(policy_trace["allowed"])
        self.assertEqual("confirmation_required", policy_trace["reason"])

    def test_resumed_chat_stores_only_final_natural_response(self):
        class Memory:
            def __init__(self):
                self.messages = []

            def add_message(self, role, content):
                self.messages.append({"role": role, "content": content})

        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [
                _tool_response(("protected_write", '{"path":"a.txt","content":"x"}')),
                _text_response("自然语言完成说明"),
            ],
        )
        agent.memory = Memory()
        agent._run_async_summary = lambda: None
        events = []
        agent._run_tool_loop(
            [],
            event_sink=events.append,
            confirmation_owner="owner",
            chat_started_at=time.monotonic(),
        )

        response = "".join(
            agent.resolve_tool_confirmation(self._pending_id(events), True, "owner")
        )

        self.assertEqual("自然语言完成说明", response)
        self.assertEqual(
            [{"role": "assistant", "content": "自然语言完成说明"}],
            agent.memory.messages,
        )

    def test_denial_returns_tool_error_without_execution(self):
        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [
                _tool_response(("protected_write", '{"path":"a.txt","content":"x"}')),
                _text_response("好的，没有执行。"),
            ],
        )
        events = []
        agent._run_tool_loop([], event_sink=events.append, confirmation_owner="owner")

        response = "".join(
            agent.resolve_tool_confirmation(
                self._pending_id(events), False, "owner", event_sink=events.append
            )
        )

        self.assertEqual("好的，没有执行。", response)
        self.assertEqual([], tool.calls)
        tool_message = next(
            message for message in agent.llm.messages[-1] if message["role"] == "tool"
        )
        self.assertIn("confirmation_denied", tool_message["content"])

    def test_expired_confirmation_never_executes(self):
        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [
                _tool_response(("protected_write", '{"path":"a.txt","content":"x"}')),
                _text_response("请求已经过期。"),
            ],
        )
        events = []
        agent._run_tool_loop([], event_sink=events.append, confirmation_owner="owner")
        confirmation_id = self._pending_id(events)
        pending = agent._pending_confirmations[confirmation_id]
        agent._pending_confirmations[confirmation_id] = replace(pending, expires_at=0)

        response = "".join(
            agent.resolve_tool_confirmation(confirmation_id, True, "owner")
        )

        self.assertEqual("请求已经过期。", response)
        self.assertEqual([], tool.calls)
        tool_message = next(
            message for message in agent.llm.messages[-1] if message["role"] == "tool"
        )
        self.assertIn("confirmation_expired", tool_message["content"])

    def test_cross_owner_does_not_consume_and_replay_is_rejected(self):
        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [
                _tool_response(("protected_write", '{"path":"a.txt","content":"x"}')),
                _text_response("done"),
            ],
        )
        events = []
        agent._run_tool_loop([], event_sink=events.append, confirmation_owner="owner-a")
        confirmation_id = self._pending_id(events)

        with self.assertRaisesRegex(ConfirmationLookupError, "不属于当前连接"):
            list(agent.resolve_tool_confirmation(confirmation_id, True, "owner-b"))
        self.assertEqual([], tool.calls)

        self.assertEqual(
            "done",
            "".join(agent.resolve_tool_confirmation(confirmation_id, True, "owner-a")),
        )
        self.assertEqual(1, len(tool.calls))
        with self.assertRaisesRegex(ConfirmationLookupError, "不存在"):
            list(agent.resolve_tool_confirmation(confirmation_id, True, "owner-a"))
        self.assertEqual(1, len(tool.calls))

    def test_disconnect_cleanup_removes_owned_pending_calls(self):
        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [_tool_response(("protected_write", '{"path":"a.txt","content":"x"}'))],
        )
        events = []
        agent._run_tool_loop([], event_sink=events.append, confirmation_owner="owner")
        confirmation_id = self._pending_id(events)

        self.assertEqual(1, agent.cancel_pending_confirmations("owner"))
        with self.assertRaises(ConfirmationLookupError):
            list(agent.resolve_tool_confirmation(confirmation_id, True, "owner"))
        self.assertEqual([], tool.calls)

    def test_multiple_protected_calls_are_confirmed_serially(self):
        first = _CountingProtectedTool("first_write")
        second = _CountingProtectedTool("second_write")
        agent = self._agent(
            [first, second],
            [
                _tool_response(
                    ("first_write", '{"path":"a.txt","content":"a"}'),
                    ("second_write", '{"path":"b.txt","content":"b"}'),
                ),
                _text_response("both done"),
            ],
        )
        events = []
        agent._run_tool_loop([], event_sink=events.append, confirmation_owner="owner")
        first_id = self._pending_id(events)

        self.assertEqual(
            "",
            "".join(
                agent.resolve_tool_confirmation(
                    first_id, True, "owner", event_sink=events.append
                )
            ),
        )
        self.assertEqual(1, len(first.calls))
        self.assertEqual([], second.calls)
        requests = [
            event
            for event in events
            if event.get("type") == "tool_confirmation_required"
        ]
        self.assertEqual(2, len(requests))

        response = "".join(
            agent.resolve_tool_confirmation(
                requests[-1]["confirmation_id"], True, "owner"
            )
        )
        self.assertEqual("both done", response)
        self.assertEqual(1, len(second.calls))

    def test_undeclared_runtime_mode_is_denied_without_confirmation(self):
        tool = _CountingProtectedTool()
        agent = self._agent(
            [tool],
            [
                _tool_response(("protected_write", '{"path":"a.txt","content":"x"}')),
                _text_response("not allowed here"),
            ],
        )
        events = []

        result = agent._run_tool_loop(
            [],
            event_sink=events.append,
            runtime_mode=RuntimeMode.OBSERVER,
            confirmation_owner="owner",
        )

        self.assertEqual("not allowed here", result["text_response"])
        self.assertEqual([], tool.calls)
        self.assertFalse(
            any(event.get("type") == "tool_confirmation_required" for event in events)
        )
        self.assertEqual(
            "runtime_mode_denied",
            result["executed_tools"][0]["payload"]["error_type"],
        )


if __name__ == "__main__":
    unittest.main()
