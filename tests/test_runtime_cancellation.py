import threading
import time
import types
import unittest

from core.agent import EchoAgent
from core.memory import InMemoryMemoryManager
from core.runtime import agent_execution, ExecutionCancelled
from core.tasks import TaskManager, TaskError
from tests import test_tool_confirmation as fixtures


class RuntimeCancellationTests(unittest.TestCase):
    def test_late_chat_text_never_enters_assistant_history(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.memory = InMemoryMemoryManager()
        agent.rag = None
        agent.l2_max_items = 50
        agent._extract_context_event = lambda _: None
        agent._build_layered_memory_prompt = lambda *args, **kwargs: ''
        agent._run_async_summary = lambda: None
        cancelled = threading.Event()
        def late_result(*args, **kwargs):
            cancelled.set()
            return {'text_response': 'late private result', 'tool_calls': 0}
        agent._run_tool_loop = late_result
        with self.assertRaises(ExecutionCancelled), agent_execution(agent, cancelled):
            list(agent.chat('request'))
        self.assertEqual(['user'], [m['role'] for m in agent.memory.load_history()])

    def test_cancel_after_model_reply_cannot_insert_confirmation(self):
        agent = fixtures.ToolConfirmationTests()._agent([fixtures._CountingProtectedTool()], [])
        cancelled = threading.Event()
        def late_model(*args, **kwargs):
            cancelled.set()
            return fixtures._tool_response(('protected_write', '{"path":"file","content":"test"}'))
        agent.llm.chat_completion_with_tools = late_model
        with self.assertRaises(ExecutionCancelled), agent_execution(agent, cancelled):
            agent._run_tool_loop([], confirmation_owner='owner')
        self.assertFalse(agent.has_pending_confirmation('owner'))
        self.assertEqual([], agent.tools.get_tool('protected_write').calls)

    def test_task_cancel_during_confirmation_resume_prevents_dispatch_and_replay(self):
        tool = fixtures._CountingProtectedTool()
        agent = fixtures.ToolConfirmationTests()._agent(
            [tool], [fixtures._tool_response(('protected_write', '{"path":"file","content":"test"}'))],
        )
        entered, release = threading.Event(), threading.Event()
        def chat(self, prompt, *, event_sink, confirmation_owner, **kwargs):
            def sink(event):
                event_sink(event)
            self._run_tool_loop([], event_sink=sink, confirmation_owner=confirmation_owner)
            return iter(())
        original_resume = agent.resolve_tool_confirmation
        def resume(*args, event_sink=None, **kwargs):
            def sink(event):
                if event.get('event') == 'tool_confirmation_resolved':
                    entered.set()
                    release.wait(3)
                event_sink(event)
            return original_resume(*args, event_sink=sink, **kwargs)
        agent.chat = types.MethodType(chat, agent)
        agent.resolve_tool_confirmation = resume
        manager = TaskManager(lambda: agent, enabled=True, max_workers=2)
        task = manager.create_task('test')
        try:
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                task = manager.get_task(task['id'])
                if task['status'] == 'waiting_confirmation':
                    break
                time.sleep(.01)
            self.assertEqual('waiting_confirmation', task['status'])
            identifier = task['confirmation']['confirmation_id']
            manager.resolve_confirmation(task['id'], identifier, True)
            self.assertTrue(entered.wait(1))
            with self.assertRaises(TaskError):
                manager.resolve_confirmation(task['id'], identifier, True)
            manager.cancel_task(task['id'])
            release.set()
            manager._executions[task['id']].future.result(timeout=2)
            self.assertEqual([], tool.calls)
            self.assertEqual('cancelled', manager.get_task(task['id'])['status'])
        finally:
            release.set()
            manager.shutdown()


if __name__ == '__main__':
    unittest.main()
