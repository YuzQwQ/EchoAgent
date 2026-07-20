import unittest
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

import api_server
from core.tools.confirmation import ConfirmationLookupError


class _FakeConfirmationAgent:
    def __init__(self):
        self.resolutions = []
        self.cancelled = []

    def resolve_tool_confirmation(self, confirmation_id, approved, owner_id, event_sink=None):
        if confirmation_id == "missing":
            raise ConfirmationLookupError("confirmation_not_found", "确认请求不存在")
        self.resolutions.append((confirmation_id, approved, owner_id))
        if event_sink:
            event_sink(
                {
                    "type": "trace_event",
                    "event": "tool_confirmation_resolved",
                    "level": "info",
                    "message": "resolved",
                }
            )
        yield "已允许" if approved else "已拒绝"

    def cancel_pending_confirmations(self, owner_id):
        self.cancelled.append(owner_id)
        return 0

    def has_pending_confirmation(self, owner_id):
        return False


class ToolConfirmationApiTests(unittest.TestCase):
    def setUp(self):
        self.original_agent = api_server.agent
        self.original_access = api_server._require_websocket_access
        self.agent = _FakeConfirmationAgent()
        api_server.agent = self.agent
        api_server._require_websocket_access = AsyncMock(return_value=True)
        self.client = TestClient(api_server.app)

    def tearDown(self):
        api_server.agent = self.original_agent
        api_server._require_websocket_access = self.original_access

    def test_malformed_and_unknown_confirmation_messages_do_not_resume(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            websocket.send_json(
                {"type": "tool_confirmation", "confirmation_id": "id", "approved": "yes"}
            )
            malformed = websocket.receive_json()
            self.assertEqual("tool_confirmation_error", malformed["type"])
            self.assertEqual("invalid_confirmation_message", malformed["error_type"])

            websocket.send_json(
                {"type": "tool_confirmation", "confirmation_id": "missing", "approved": True}
            )
            missing = websocket.receive_json()
            self.assertEqual("confirmation_not_found", missing["error_type"])

        self.assertEqual([], self.agent.resolutions)

    def test_approved_and_denied_decisions_use_normal_chunk_and_done_protocol(self):
        owners = []
        for approved in (True, False):
            with self.client.websocket_connect("/ws/chat") as websocket:
                websocket.send_json(
                    {
                        "type": "tool_confirmation",
                        "confirmation_id": f"decision-{approved}",
                        "approved": approved,
                    }
                )
                trace = websocket.receive_json()
                chunk = websocket.receive_json()
                done = websocket.receive_json()
                self.assertEqual("trace_event", trace["type"])
                self.assertEqual("chunk", chunk["type"])
                self.assertEqual("已允许" if approved else "已拒绝", chunk["content"])
                self.assertEqual("done", done["type"])
                owners.append(self.agent.resolutions[-1][2])

        self.assertNotEqual(owners[0], owners[1])
        self.assertEqual(owners, self.agent.cancelled[-2:])


if __name__ == "__main__":
    unittest.main()
