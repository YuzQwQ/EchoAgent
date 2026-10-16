import unittest
from unittest.mock import AsyncMock
import threading

from fastapi.testclient import TestClient

import api_server
from core.tools.confirmation import ConfirmationLookupError


class _FakeConfirmationAgent:
    def __init__(self):
        self.resolutions = []
        self.cancelled = []
        self.visual_control_manager = _FakeControlManager()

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
            if confirmation_id == "background-event":
                thread = threading.Thread(
                    target=lambda: event_sink(
                        {
                            "type": "control_event",
                            "event": "control_cycle",
                            "level": "info",
                            "message": "background event",
                        }
                    )
                )
                thread.start()
                thread.join()
        yield "已允许" if approved else "已拒绝"

    def cancel_pending_confirmations(self, owner_id):
        self.cancelled.append(owner_id)
        return 0

    def has_pending_confirmation(self, owner_id):
        return False


class _FakeControlManager:
    def __init__(self):
        self.stop_owner_calls = []
        self.commands = []
        self.state = "running"

    def _snapshot(self, owner_id):
        return {
            "session_id": "session-1",
            "state": self.state,
            "target": "Safe Game",
            "objective": "Make bounded progress",
            "cycle_count": 1,
            "action_count": 1,
            "pause_reason": None,
            "last_scene_summary": "A game board is visible",
            "last_outcome": "One action was verified",
            "lease": {
                "lease_id": "lease-1",
                "remaining_actions": 4,
                "remaining_cycles": 4,
                "expires_in_seconds": 20,
                "allowed_actions": ["click"],
                "allowed_keys": [],
                "allowed_buttons": ["left"],
            },
        }

    def status(self, owner_id):
        self.commands.append(("status", owner_id))
        return self._snapshot(owner_id)

    def pause(self, owner_id):
        self.commands.append(("pause", owner_id))
        self.state = "paused"
        return self._snapshot(owner_id)

    def resume(self, owner_id):
        self.commands.append(("resume", owner_id))
        self.state = "running"
        return self._snapshot(owner_id)

    def stop(self, owner_id):
        self.commands.append(("stop", owner_id))
        self.state = "stopping"
        return self._snapshot(owner_id)

    def stop_owner(self, owner_id, reason):
        self.stop_owner_calls.append((owner_id, reason))
        self.state = "stopping"
        return True

    def shutdown(self):
        return None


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

    def test_control_lease_confirmation_uses_the_same_frozen_resolution_boundary(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            websocket.send_json(
                {
                    "type": "control_lease_confirmation",
                    "confirmation_id": "lease-decision",
                    "approved": True,
                }
            )
            self.assertEqual("trace_event", websocket.receive_json()["type"])
            self.assertEqual("已允许", websocket.receive_json()["content"])
            self.assertEqual("done", websocket.receive_json()["type"])

        self.assertEqual("lease-decision", self.agent.resolutions[-1][0])

    def test_emergency_stop_bypasses_model_and_confirmation(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            websocket.send_json({"type": "visual_control_emergency_stop"})
            event = websocket.receive_json()

        self.assertEqual("control_event", event["type"])
        self.assertEqual("control_emergency_stop", event["event"])
        self.assertTrue(event["stopped"])
        reasons = [
            reason for _, reason in self.agent.visual_control_manager.stop_owner_calls
        ]
        self.assertIn("emergency_stop", reasons)
        self.assertEqual("owner_disconnected", reasons[-1])

    def test_direct_control_commands_use_the_connection_owned_manager(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            expected = {
                "visual_control_status": "running",
                "visual_control_pause": "paused",
                "visual_control_resume": "running",
                "visual_control_stop": "stopping",
            }
            for message_type, state in expected.items():
                websocket.send_json({"type": message_type})
                event = websocket.receive_json()
                self.assertEqual("control_event", event["type"])
                self.assertEqual("control_command_result", event["event"])
                self.assertEqual(state, event["state"])
                self.assertEqual("session-1", event["session_id"])
                self.assertEqual(["click"], event["allowed_actions"])

        commands = [command for command, _ in self.agent.visual_control_manager.commands]
        self.assertEqual(["status", "pause", "resume", "stop"], commands)

    def test_background_control_event_uses_the_existing_serialized_socket(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            websocket.send_json(
                {
                    "type": "tool_confirmation",
                    "confirmation_id": "background-event",
                    "approved": True,
                }
            )
            received = [websocket.receive_json() for _ in range(4)]

        self.assertIn("control_event", [item["type"] for item in received])
        control = next(item for item in received if item["type"] == "control_event")
        self.assertEqual("control_cycle", control["event"])


if __name__ == "__main__":
    unittest.main()
