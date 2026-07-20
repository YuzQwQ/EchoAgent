import os
import tempfile
import threading
import time
import unittest

from config import config
from core.agent import EchoAgent
from core.memory import InMemoryMemoryManager
from core.tasks import TaskError, TaskManager
from core.tools.base import RuntimeMode, ToolRegistry


BACKGROUND_TOOLS = [
    "GetCurrentTime",
    "read_text_file",
    "read_clipboard",
    "list_windows",
    "search_vault",
    "read_vault_page",
    "search_web",
    "scrape_web_page",
    "search_tools",
    "search_approved_learning",
]


def wait_for_status(manager, task_id, statuses, timeout=3):
    expected = set(statuses)
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = manager.get_task(task_id)
        if task["status"] in expected:
            return task
        time.sleep(0.01)
    raise AssertionError(
        f"Task {task_id} did not reach {sorted(expected)}: {manager.get_task(task_id)}"
    )


class FakeTaskAgent:
    def __init__(self, result="done", *, error=None, gate=None, confirmation=False):
        self.result = result
        self.error = error
        self.gate = gate
        self.confirmation = confirmation
        self.started = threading.Event()
        self.chat_calls = 0
        self.resume_calls = []
        self.cancelled_owners = []
        self.pending = {}

    def chat(self, prompt, *, event_sink, confirmation_owner, **kwargs):
        self.chat_calls += 1
        self.started.set()
        if self.gate is not None:
            self.gate.wait(3)
        if self.error is not None:
            raise self.error
        if self.confirmation:
            self.pending[confirmation_owner] = "confirm_1"
            event_sink(
                {
                    "type": "tool_confirmation_required",
                    "confirmation_id": "confirm_1",
                    "tool": "read_clipboard",
                    "action": "read",
                    "risk_level": "medium",
                    "access": ["read"],
                    "target": "system clipboard",
                    "message": "需要读取剪贴板",
                }
            )
            return iter(())
        event_sink(
            {
                "type": "trace_event",
                "event": "chat_end",
                "message": "后台任务生成完成",
            }
        )
        return iter((self.result,))

    def has_pending_confirmation(self, owner):
        return owner in self.pending

    def resolve_tool_confirmation(self, confirmation_id, approved, owner, **kwargs):
        if self.pending.get(owner) != confirmation_id:
            raise AssertionError("unexpected confirmation")
        self.pending.pop(owner)
        self.resume_calls.append((confirmation_id, approved, owner))
        return iter(("已允许读取" if approved else "已拒绝读取",))

    def cancel_pending_confirmations(self, owner):
        self.cancelled_owners.append(owner)
        self.pending.pop(owner, None)


class AgentIsolationTests(unittest.TestCase):
    def test_background_registry_is_exact_and_read_only(self):
        old_enabled = config.GOVERNED_LEARNING_ENABLED
        config.GOVERNED_LEARNING_ENABLED = True
        try:
            agent = EchoAgent.__new__(EchoAgent)
            agent.runtime_mode = RuntimeMode.BACKGROUND
            agent.memory = InMemoryMemoryManager()
            agent.learning = None
            agent.tools = ToolRegistry()
            agent._register_core_tools()
        finally:
            config.GOVERNED_LEARNING_ENABLED = old_enabled

        names = [item["name"] for item in agent.tools.get_catalog()]
        self.assertEqual(BACKGROUND_TOOLS, names)
        for tool in agent.tools.get_all_tools():
            self.assertIn(RuntimeMode.BACKGROUND, tool.metadata.allowed_modes)
            self.assertNotIn("write", {item.value for item in tool.metadata.access})
            self.assertNotIn("control", {item.value for item in tool.metadata.access})

        discovered = agent.tools.search_catalog("write text file", limit=20)
        self.assertNotIn("write_text_file", {item["name"] for item in discovered})

    def test_in_memory_manager_never_creates_conversation_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            before = set(os.listdir(temp_dir))
            memory = InMemoryMemoryManager()
            memory.add_message("user", "task-only message")
            memory.save_data(memory._default_data(), force=True)
            memory.flush()
            memory.clear_history()

            self.assertEqual(before, set(os.listdir(temp_dir)))
            self.assertEqual(":memory:", memory.file_path)


class TaskManagerTests(unittest.TestCase):
    def setUp(self):
        self.managers = []

    def tearDown(self):
        for manager in self.managers:
            manager.shutdown()

    def manager(self, factory, **kwargs):
        manager = TaskManager(
            factory,
            enabled=True,
            max_workers=kwargs.pop("max_workers", 1),
            max_retained=kwargs.pop("max_retained", 10),
            max_title_chars=kwargs.pop("max_title_chars", 30),
            max_prompt_chars=kwargs.pop("max_prompt_chars", 100),
            max_result_chars=kwargs.pop("max_result_chars", 100),
            max_activity_chars=kwargs.pop("max_activity_chars", 80),
            **kwargs,
        )
        self.managers.append(manager)
        return manager

    def test_completion_bounds_result_and_orders_recent_first(self):
        agents = [FakeTaskAgent("first"), FakeTaskAgent("x" * 120)]
        manager = self.manager(lambda: agents.pop(0), max_result_chars=20)

        first = manager.create_task("first prompt")
        wait_for_status(manager, first["id"], {"completed"})
        second = manager.create_task("second prompt", "second")
        completed = wait_for_status(manager, second["id"], {"completed"})

        self.assertEqual("x" * 20, completed["result"])
        self.assertTrue(completed["result_truncated"])
        self.assertEqual([second["id"], first["id"]], [x["id"] for x in manager.list_tasks()])

    def test_agent_initialization_and_execution_failures_become_failed_tasks(self):
        failures = [
            RuntimeError("api_key=secret-value"),
            FakeTaskAgent(error=RuntimeError("Bearer private-token")),
        ]

        def factory():
            value = failures.pop(0)
            if isinstance(value, Exception):
                raise value
            return value

        manager = self.manager(factory)
        init_task = manager.create_task("init failure")
        init_failed = wait_for_status(manager, init_task["id"], {"failed"})
        run_task = manager.create_task("run failure")
        run_failed = wait_for_status(manager, run_task["id"], {"failed"})

        self.assertEqual("task_agent_initialization_failed", init_failed["error_type"])
        self.assertNotIn("secret-value", init_failed["error"])
        self.assertEqual("task_execution_failed", run_failed["error_type"])
        self.assertNotIn("private-token", run_failed["error"])

    def test_queued_and_running_cancellation_discard_worker_output(self):
        gate = threading.Event()
        first_agent = FakeTaskAgent("late", gate=gate)
        queued_agent = FakeTaskAgent("must not run")
        agents = [first_agent, queued_agent]
        manager = self.manager(lambda: agents.pop(0))

        running = manager.create_task("running")
        self.assertTrue(first_agent.started.wait(1))
        queued = manager.create_task("queued")
        cancelled_queued = manager.cancel_task(queued["id"])
        cancelled_running = manager.cancel_task(running["id"])
        gate.set()
        time.sleep(0.05)

        self.assertEqual("cancelled", cancelled_queued["status"])
        self.assertEqual("cancelled", cancelled_running["status"])
        self.assertEqual("", manager.get_task(running["id"])["result"])
        self.assertEqual(0, queued_agent.chat_calls)

    def test_confirmation_wait_resume_mismatch_and_cancel(self):
        first_agent = FakeTaskAgent(confirmation=True)
        second_agent = FakeTaskAgent(confirmation=True)
        agents = [first_agent, second_agent]
        manager = self.manager(lambda: agents.pop(0))

        first = manager.create_task("read clipboard")
        waiting = wait_for_status(manager, first["id"], {"waiting_confirmation"})
        with self.assertRaises(TaskError) as mismatch:
            manager.resolve_confirmation(first["id"], "wrong", True)
        self.assertEqual("task_confirmation_mismatch", mismatch.exception.error_type)

        manager.resolve_confirmation(first["id"], "confirm_1", True)
        completed = wait_for_status(manager, first["id"], {"completed"})
        self.assertEqual("已允许读取", completed["result"])
        self.assertEqual(1, len(first_agent.resume_calls))

        second = manager.create_task("read clipboard again")
        wait_for_status(manager, second["id"], {"waiting_confirmation"})
        manager.cancel_task(second["id"])
        self.assertFalse(second_agent.pending)
        self.assertEqual("cancelled", manager.get_task(second["id"])["status"])

    def test_terminal_retention_and_capacity(self):
        manager = self.manager(lambda: FakeTaskAgent("done"), max_retained=2)
        ids = []
        for index in range(3):
            task = manager.create_task(f"task {index}")
            ids.append(task["id"])
            wait_for_status(manager, task["id"], {"completed"})

        listed = {task["id"] for task in manager.list_tasks()}
        self.assertNotIn(ids[0], listed)
        self.assertEqual(set(ids[1:]), listed)

        gate = threading.Event()
        active = self.manager(lambda: FakeTaskAgent(gate=gate), max_retained=1)
        task = active.create_task("active")
        wait_for_status(active, task["id"], {"running"})
        with self.assertRaises(TaskError) as capacity:
            active.create_task("another")
        self.assertEqual("task_capacity_reached", capacity.exception.error_type)
        active.cancel_task(task["id"])
        gate.set()

    def test_validation_disabled_and_shutdown(self):
        manager = self.manager(lambda: FakeTaskAgent())
        with self.assertRaises(TaskError):
            manager.create_task(" ")
        with self.assertRaises(TaskError):
            manager.create_task("x" * 101)
        with self.assertRaises(TaskError):
            manager.create_task("prompt", "x" * 31)

        manager.shutdown()
        with self.assertRaises(TaskError) as shutdown:
            manager.create_task("after shutdown")
        self.assertEqual("task_manager_shutdown", shutdown.exception.error_type)

        disabled = self.manager(lambda: FakeTaskAgent())
        disabled.enabled = False
        with self.assertRaises(TaskError) as error:
            disabled.list_tasks()
        self.assertEqual("tasks_disabled", error.exception.error_type)


if __name__ == "__main__":
    unittest.main()
