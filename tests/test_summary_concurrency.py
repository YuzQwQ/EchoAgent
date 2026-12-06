import threading
import unittest
from unittest import mock

from config import config
from core.agent import EchoAgent
from core.memory import InMemoryMemoryManager
from core.llm_service import LLMService


class SummaryConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.agent = EchoAgent.__new__(EchoAgent)
        self.agent.memory = InMemoryMemoryManager()
        for index in range(4):
            self.agent.memory.add_message('user' if index % 2 == 0 else 'assistant', str(index))
        self.limit = mock.patch.object(config, 'MAX_HISTORY_ROUNDS', 1)
        self.limit.start()
        self.addCleanup(self.limit.stop)

    def test_failed_or_empty_summary_keeps_active_history(self):
        original = self.agent.memory.load_data()
        for side_effect in (RuntimeError('provider unavailable'), iter(())):
            self.agent.llm = mock.Mock()
            self.agent.llm.chat_stream.side_effect = side_effect if isinstance(side_effect, Exception) else None
            self.agent.llm.chat_stream.return_value = side_effect if not isinstance(side_effect, Exception) else None
            self.agent._summarize_if_needed()
            self.assertEqual(original, self.agent.memory.load_data())

    def test_concurrent_summary_coalesces_and_preserves_append(self):
        entered, release = threading.Event(), threading.Event()
        calls = []
        def stream(_):
            calls.append(1)
            entered.set()
            release.wait(3)
            yield 'summary'
        self.agent.llm = mock.Mock(chat_stream=stream)
        self.agent._run_async_summary()
        self.assertTrue(entered.wait(1))
        try:
            for _ in range(10):
                self.agent._run_async_summary()
            self.assertEqual(1, len(calls))
            self.agent.memory.add_message('user', 'late')
        finally:
            release.set()
            self.agent.shutdown(timeout=2)
        data = self.agent.memory.load_data()
        self.assertEqual(['2', '3', 'late'], [m['content'] for m in data['messages']])
        self.assertEqual(['0', '1'], [m['content'] for m in data['archived_messages']])
        self.assertEqual('summary', data['summary'])

    def test_clear_invalidates_old_result(self):
        def stream(_):
            self.agent.memory.clear_history()
            yield 'obsolete'
        self.agent.llm = mock.Mock(chat_stream=stream)
        self.agent._summarize_if_needed()
        self.assertEqual('', self.agent.memory.get_summary())
        self.assertEqual([], self.agent.memory.load_history())

    def test_shutdown_timeout_discards_late_summary(self):
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        def stream(_):
            entered.set()
            release.wait(3)
            try:
                yield 'too late'
            finally:
                finished.set()
        self.agent.llm = mock.Mock(chat_stream=stream)
        original = self.agent.memory.load_history()
        self.agent._run_async_summary()
        self.assertTrue(entered.wait(1))
        try:
            self.agent.shutdown(timeout=0.01)
        finally:
            release.set()
        self.assertTrue(finished.wait(1))
        self.assertEqual('', self.agent.memory.get_summary())
        self.assertEqual(original, self.agent.memory.load_history())

    def test_snapshot_conflict_is_atomic_and_single_use(self):
        memory = self.agent.memory
        snapshot = memory.summary_snapshot(2, max_messages=2)
        memory.add_message('user', 'late')
        self.assertTrue(memory.commit_summary(snapshot, 'first'))
        self.assertFalse(memory.commit_summary(snapshot, 'obsolete'))
        self.assertEqual('first', memory.get_summary())
        self.assertEqual(['2', '3', 'late'], [m['content'] for m in memory.load_history()])

    def test_real_service_provider_failure_cannot_commit_fallback_text(self):
        llm = LLMService.__new__(LLMService)
        llm.model = 'fixture'
        llm.client = mock.Mock()
        self.agent.llm = llm
        original = self.agent.memory.load_data()
        def broken_stream():
            yield mock.Mock(choices=[mock.Mock(delta=mock.Mock(content='partial summary'))])
            raise RuntimeError('provider unavailable mid-stream')
        for failure in ('before', 'during', 'unconfigured'):
            with self.subTest(failure=failure):
                llm.client.chat.completions.create.side_effect = (
                    RuntimeError('provider unavailable') if failure == 'before' else None
                )
                llm.client.chat.completions.create.return_value = broken_stream()
                with mock.patch.object(config, 'LLM_API_KEY', '' if failure == 'unconfigured' else 'fixture'):
                    self.agent._summarize_if_needed()
                self.assertEqual(original, self.agent.memory.load_data())


if __name__ == '__main__':
    unittest.main()
