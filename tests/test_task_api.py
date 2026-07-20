import threading
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import api_server
from core.tasks import TaskManager


class FakeApiTaskAgent:
    def __init__(self, *, result="task complete", gate=None, confirmation=False):
        self.result = result
        self.gate = gate
        self.confirmation = confirmation
        self.pending = {}

    def chat(self, prompt, *, event_sink, confirmation_owner, **kwargs):
        if self.gate is not None:
            self.gate.wait(3)
        if self.confirmation:
            self.pending[confirmation_owner] = "confirm_api"
            event_sink(
                {
                    "type": "tool_confirmation_required",
                    "confirmation_id": "confirm_api",
                    "tool": "read_clipboard",
                    "action": "read",
                    "message": "需要读取剪贴板",
                }
            )
            return iter(())
        return iter((self.result,))

    def has_pending_confirmation(self, owner):
        return owner in self.pending

    def resolve_tool_confirmation(self, confirmation_id, approved, owner, **kwargs):
        self.pending.pop(owner, None)
        return iter(("confirmation accepted" if approved else "confirmation denied",))

    def cancel_pending_confirmations(self, owner):
        self.pending.pop(owner, None)


def wait_for_api_status(client, task_id, status, timeout=3):
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(
            f"/tasks/{task_id}",
            headers={"X-Access-Token": "read-token"},
        )
        if response.status_code == 200 and response.json()["task"]["status"] == status:
            return response.json()["task"]
        time.sleep(0.01)
    raise AssertionError(f"Task {task_id} did not reach {status}")


class TaskApiTests(unittest.TestCase):
    def setUp(self):
        self.original_manager = api_server.task_manager
        self.manager = TaskManager(
            lambda: FakeApiTaskAgent(),
            enabled=True,
            max_workers=1,
            max_retained=10,
            max_title_chars=30,
            max_prompt_chars=100,
            max_result_chars=100,
            max_activity_chars=80,
        )
        api_server.task_manager = self.manager
        self.client = TestClient(api_server.app)
        self.auth = mock.patch.multiple(
            api_server,
            ACCESS_TOKEN="read-token",
            ADMIN_TOKEN="admin-token",
        )
        self.auth.start()

    def tearDown(self):
        self.auth.stop()
        self.manager.shutdown()
        api_server.task_manager = self.original_manager

    def replace_manager(self, factory, *, enabled=True):
        self.manager.shutdown()
        self.manager = TaskManager(
            factory,
            enabled=enabled,
            max_workers=1,
            max_retained=10,
            max_title_chars=30,
            max_prompt_chars=100,
            max_result_chars=100,
            max_activity_chars=80,
        )
        api_server.task_manager = self.manager

    def test_list_and_detail_require_read_access(self):
        forbidden = self.client.get("/tasks")
        created = self.client.post(
            "/tasks",
            headers={"X-Admin-Token": "admin-token"},
            json={"title": "Research", "prompt": "Find the answer"},
        )
        task_id = created.json()["task"]["id"]
        listed = self.client.get(
            "/tasks",
            headers={"X-Access-Token": "read-token"},
        )
        detail = self.client.get(
            f"/tasks/{task_id}",
            headers={"X-Access-Token": "read-token"},
        )

        self.assertEqual(403, forbidden.status_code)
        self.assertEqual(201, created.status_code)
        self.assertEqual(200, listed.status_code)
        self.assertEqual(task_id, listed.json()["tasks"][0]["id"])
        self.assertEqual("Find the answer", detail.json()["task"]["prompt"])

    def test_mutations_require_admin_and_task_completes(self):
        read_only = self.client.post(
            "/tasks",
            headers={"X-Access-Token": "read-token"},
            json={"prompt": "not allowed"},
        )
        created = self.client.post(
            "/tasks",
            headers={"X-Admin-Token": "admin-token"},
            json={"prompt": "allowed"},
        )
        task = wait_for_api_status(
            self.client,
            created.json()["task"]["id"],
            "completed",
        )

        self.assertEqual(403, read_only.status_code)
        self.assertEqual("task complete", task["result"])

    def test_cancel_and_confirmation_endpoints(self):
        gate = threading.Event()
        self.replace_manager(lambda: FakeApiTaskAgent(gate=gate))
        running = self.client.post(
            "/tasks",
            headers={"X-Admin-Token": "admin-token"},
            json={"prompt": "wait"},
        ).json()["task"]
        cancelled = self.client.post(
            f"/tasks/{running['id']}/cancel",
            headers={"X-Admin-Token": "admin-token"},
        )
        gate.set()
        self.assertEqual("cancelled", cancelled.json()["task"]["status"])

        self.replace_manager(lambda: FakeApiTaskAgent(confirmation=True))
        waiting = self.client.post(
            "/tasks",
            headers={"X-Admin-Token": "admin-token"},
            json={"prompt": "clipboard"},
        ).json()["task"]
        wait_for_api_status(self.client, waiting["id"], "waiting_confirmation")
        resumed = self.client.post(
            f"/tasks/{waiting['id']}/confirmation",
            headers={"X-Admin-Token": "admin-token"},
            json={"confirmation_id": "confirm_api", "approved": False},
        )
        completed = wait_for_api_status(self.client, waiting["id"], "completed")

        self.assertEqual(200, resumed.status_code)
        self.assertEqual("confirmation denied", completed["result"])

    def test_structured_validation_missing_conflict_and_disabled_errors(self):
        invalid = self.client.post(
            "/tasks",
            headers={"X-Admin-Token": "admin-token"},
            json={"prompt": " "},
        )
        missing = self.client.get(
            "/tasks/task_missing",
            headers={"X-Access-Token": "read-token"},
        )

        self.replace_manager(lambda: FakeApiTaskAgent(), enabled=False)
        disabled = self.client.get(
            "/tasks",
            headers={"X-Access-Token": "read-token"},
        )

        self.assertEqual(400, invalid.status_code)
        self.assertEqual("invalid_task_prompt", invalid.json()["detail"]["error_type"])
        self.assertEqual(404, missing.status_code)
        self.assertEqual("task_not_found", missing.json()["detail"]["error_type"])
        self.assertEqual(503, disabled.status_code)
        self.assertEqual("tasks_disabled", disabled.json()["detail"]["error_type"])


if __name__ == "__main__":
    unittest.main()
