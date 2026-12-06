import unittest
from unittest import mock

from core.agent import EchoAgent
from core.tools.confirmation import ConfirmationLookupError, FrozenToolCall, ToolLoopContinuation
from tests import test_tool_confirmation as fixtures


class RuntimeRetentionTests(unittest.TestCase):
    def setUp(self):
        self.agent = fixtures.ToolConfirmationTests()._agent([fixtures._CountingProtectedTool()], [])

    def pending(self, owner):
        state = ToolLoopContinuation([], 'all', {'protected_write'}, 3, 'chat', '', owner)
        call = FrozenToolCall('call-1', 'protected_write', '{}')
        return self.agent._request_tool_confirmation(state, call, {'path': 'test', 'content': 'data'}, None)

    def test_expired_entries_are_reclaimed_on_access(self):
        with mock.patch('core.agent.time.monotonic', return_value=10):
            request = self.pending('owner')
        with mock.patch('core.agent.time.monotonic', return_value=10**9):
            self.assertFalse(self.agent.has_pending_confirmation('owner'))
            self.assertEqual({}, self.agent._pending_confirmations)
            with self.assertRaises(ConfirmationLookupError):
                self.agent._take_confirmation(request['confirmation_id'], 'owner', True)

    def test_capacity_and_per_owner_bound_do_not_evict_live_requests(self):
        with mock.patch.object(EchoAgent, 'MAX_PENDING_CONFIRMATIONS', 2, create=True):
            first = self.pending('one')
            self.pending('two')
            with self.assertRaisesRegex(ConfirmationLookupError, 'capacity'):
                self.pending('three')
            with self.assertRaises(ConfirmationLookupError):
                self.pending('one')
            self.assertEqual(2, len(self.agent._pending_confirmations))
            self.agent._take_confirmation(first['confirmation_id'], 'one', False)
            self.pending('three')

    def test_wrong_owner_replay_and_wall_clock_changes(self):
        with mock.patch('core.agent.time.monotonic', return_value=100):
            first = self.pending('one')
        with mock.patch('core.agent.time.monotonic', return_value=101), mock.patch('core.agent.time.time', return_value=10**12):
            with self.assertRaises(ConfirmationLookupError):
                self.agent._take_confirmation(first['confirmation_id'], 'other', True)
            _, resolution = self.agent._take_confirmation(first['confirmation_id'], 'one', True)
            self.assertTrue(resolution.approved)
            with self.assertRaises(ConfirmationLookupError):
                self.agent._take_confirmation(first['confirmation_id'], 'one', True)
        with mock.patch('core.agent.time.monotonic', return_value=10):
            second = self.pending('one')
        with mock.patch('core.agent.time.monotonic', return_value=10**9), mock.patch('core.agent.time.time', return_value=0):
            _, resolution = self.agent._take_confirmation(second['confirmation_id'], 'one', True)
            self.assertFalse(resolution.approved)
            self.assertEqual('confirmation_expired', resolution.error_type)

    def test_discovery_has_owner_limit_lru_idle_ttl_and_explicit_clear(self):
        with mock.patch.object(EchoAgent, 'MAX_DISCOVERY_OWNERS', 2, create=True):
            with mock.patch('core.agent.time.monotonic', return_value=10):
                self.agent._remember_discovered_tools('one', ['protected_write'])
            with mock.patch('core.agent.time.monotonic', return_value=20):
                self.agent._remember_discovered_tools('two', ['protected_write'])
            with mock.patch('core.agent.time.monotonic', return_value=25):
                self.agent._get_discovered_tools('one')
            with mock.patch('core.agent.time.monotonic', return_value=30):
                self.agent._remember_discovered_tools('three', ['protected_write'])
            self.assertEqual({'one', 'three'}, set(self.agent._discovered_tools_by_owner))
            self.agent.clear_discovered_tools('one')
            self.assertNotIn('one', self.agent._discovered_tools_by_owner)
            with mock.patch('core.agent.time.monotonic', return_value=2000):
                self.assertEqual(set(), self.agent._get_discovered_tools('three'))
                self.assertEqual({}, self.agent._discovered_tools_by_owner)


if __name__ == '__main__':
    unittest.main()
