import os
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from unittest import mock

from config import config
from core.desktop_control.leases import ControlLeaseStore, new_lease_request
from core.desktop_control.models import ControlValidationError
from core.desktop_control.session import ControlSessionState, VisualControlSession
from core.tools.base import RuntimeMode
from core.tools.policy import CapabilityPolicyDecision
from core.tools.system_tools import CreateTextFileTool, WriteTextFileTool, AppendTextFileTool
from tests import test_tool_confirmation as confirmations
from tests import test_visual_window_control as visual
from tests import test_visual_control_sessions as sessions


class ConfirmationRevalidationTests(unittest.TestCase):
    def test_changed_authority_never_executes_frozen_call(self):
        for change in ('mode', 'policy', 'replacement', 'metadata'):
            with self.subTest(change=change):
                tool = confirmations._CountingProtectedTool()
                agent = confirmations.ToolConfirmationTests()._agent([tool], [
                    confirmations._tool_response(('protected_write', '{"path":"a.txt","content":"x"}')),
                    confirmations._text_response('done'),
                ])
                pending = agent._run_tool_loop([], confirmation_owner='owner')
                replacement = confirmations._CountingProtectedTool()
                if change == 'mode':
                    agent.runtime_mode = RuntimeMode.BACKGROUND
                elif change == 'policy':
                    agent.tool_policy = mock.Mock()
                    agent.tool_policy.evaluate.return_value = CapabilityPolicyDecision(
                        False, True, 'administrative_denial', RuntimeMode.CHAT, True, 'enforce')
                elif change == 'replacement':
                    agent.tools.register(replacement, replace=True)
                else:
                    tool.metadata = replace(tool.metadata, requires_confirmation=False)
                list(agent.resolve_tool_confirmation(pending['pending_confirmation']['confirmation_id'], True, 'owner'))
                self.assertEqual([], tool.calls)
                self.assertEqual([], replacement.calls)


class FileBoundaryTests(unittest.TestCase):
    def test_enforcing_policy_approval_controls_actual_writes_once(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(config, 'WORKSPACE_ROOT', root):
            for cls in (CreateTextFileTool, WriteTextFileTool, AppendTextFileTool):
                tool = cls()
                args = {'path': tool.name, 'content': 'approved'}
                agent = confirmations.ToolConfirmationTests()._agent([tool], [
                    confirmations._tool_response((tool.name, json.dumps(args))),
                    confirmations._text_response('done'),
                ])
                pending = agent._run_tool_loop([], confirmation_owner='owner')
                path = os.path.join(root, tool.name + '.txt')
                self.assertFalse(os.path.exists(path))
                identifier = pending['pending_confirmation']['confirmation_id']
                list(agent.resolve_tool_confirmation(identifier, True, 'owner'))
                with open(path, encoding='utf-8') as stream:
                    self.assertEqual('' if cls is CreateTextFileTool else 'approved', stream.read())
                with self.assertRaises(confirmations.ConfirmationLookupError):
                    list(agent.resolve_tool_confirmation(identifier, True, 'owner'))

    def test_all_writes_declare_confirmation_and_reject_special_paths(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(config, 'WORKSPACE_ROOT', root):
            for cls in (CreateTextFileTool, WriteTextFileTool, AppendTextFileTool):
                tool = cls()
                self.assertTrue(tool.metadata.requires_confirmation)
                for path in ('../escape.txt', 'sub/ads:stream.txt', 'CON.txt', 'sub/NUL.txt', 'a. /b.txt'):
                    with self.subTest(tool=tool.name, path=path):
                        self.assertIn('失败', tool.execute(path=path, content='x'))
                self.assertEqual([], os.listdir(root))

    def test_size_rejection_precedes_directory_creation_and_preserves_existing(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(config, 'WORKSPACE_ROOT', root):
            for cls in (WriteTextFileTool, AppendTextFileTool):
                tool = cls()
                tool.max_write_bytes = 5
                tool.max_file_bytes = 8
                self.assertIn('失败', tool.execute(path='nested/a', content='中中'))
                self.assertFalse(os.path.exists(os.path.join(root, 'nested')))
                path = os.path.join(root, 'existing.txt')
                with open(path, 'w', encoding='utf-8') as stream:
                    stream.write('12345678')
                if cls is AppendTextFileTool:
                    self.assertIn('失败', tool.execute(path='existing', content='x'))
                    with open(path, encoding='utf-8') as stream:
                        self.assertEqual('12345678', stream.read())

    def test_real_link_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            link = os.path.join(root, 'link')
            try:
                os.symlink(outside, link, target_is_directory=True)
            except OSError:
                self.skipTest('Host does not permit directory symlinks')
            with mock.patch.object(config, 'WORKSPACE_ROOT', root):
                self.assertIn('失败', WriteTextFileTool().execute(path='link/a', content='x'))
            self.assertEqual([], os.listdir(outside))

    def test_hardlink_and_resolved_escape_are_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            original = os.path.join(outside, 'original.txt')
            with open(original, 'w', encoding='utf-8') as stream:
                stream.write('unchanged')
            os.link(original, os.path.join(root, 'alias.txt'))
            with mock.patch.object(config, 'WORKSPACE_ROOT', root):
                tool = WriteTextFileTool()
                self.assertIn('失败', tool.execute(path='alias', content='overwrite'))
                realpath = os.path.realpath
                def resolve(path):
                    return outside if str(path).endswith('escape.txt') else realpath(path)
                with mock.patch('core.tools.system_tools.os.path.realpath', side_effect=resolve):
                    self.assertIn('失败', tool.execute(path='escape', content='x'))
            with open(original, encoding='utf-8') as stream:
                self.assertEqual('unchanged', stream.read())


class ControlBoundaryTests(unittest.TestCase):
    def test_missing_scopes_do_not_capture(self):
        fixture = visual.VisualControlServiceTests()
        for scope in ({}, {'allowed_actions': ['click']}, {'allowed_actions': ['key_press']}):
            service, _, _ = fixture._service()
            with fixture._enabled(), self.assertRaises(ControlValidationError):
                service.propose(window_title='Safe Game', objective='Click', execution_context={'owner_id': 'owner'}, **scope)
            self.assertEqual([], service.capture.targets)

    def test_lease_storage_is_bounded_without_evicting_live_authority(self):
        clock = sessions._Clock()
        store = ControlLeaseStore(clock)
        store.MAX_LEASES = 3
        request = new_lease_request(scope=sessions.ControlLeaseTests()._scope(), objective='test', clock=clock)
        live = store.grant(request)
        for _ in range(12):
            terminal = store.grant(request)
            terminal.revoke('test')
        self.assertLessEqual(len(store._leases), 3)
        self.assertIs(live, store.get(live.lease_id))
        clock.value += 400
        store.get('missing')
        self.assertEqual({}, store._leases)

    def test_delivery_failure_revokes_authority_and_is_observable(self):
        clock = sessions._Clock()
        lease = ControlLeaseStore(clock).grant(new_lease_request(
            scope=sessions.ControlLeaseTests()._scope(), objective='test', clock=clock))
        manager = sessions.VisualWindowControlManager(
            resolver=sessions._Resolver(), capture=None, grounding=None,
            input_adapter=sessions.FakeDesktopInputAdapter(), policy=sessions.EnforcingToolPolicy(), clock=clock)
        session = VisualControlSession('test', lease, ControlSessionState.RUNNING, clock(), clock(),
                                       emitter=mock.Mock(side_effect=RuntimeError('sensitive detail')))
        manager._session = session
        manager._emit(session, 'test', 'test')
        self.assertTrue(session.cancellation.cancelled)
        self.assertNotEqual(sessions.LeaseState.ACTIVE, lease.state)
        snapshot = manager._snapshot_locked(session)
        self.assertEqual(1, snapshot['delivery_failures'])
        self.assertNotIn('sensitive detail', str(snapshot))

    def test_old_cleanup_blocks_replacement_and_stale_cycle_cannot_dispatch(self):
        fixture = sessions.VisualControlManagerTests()
        entered, finish = threading.Event(), threading.Event()
        adapter = sessions.FakeDesktopInputAdapter()
        def release():
            entered.set()
            if not finish.wait(2):
                raise RuntimeError('cleanup did not finish')
        adapter.release_all = release
        manager = fixture._manager(frames=[], decisions=[], adapter=adapter)
        with fixture._enabled():
            request = fixture._request(manager)
            lease = manager.leases.grant(request)
            old = VisualControlSession('old', lease, ControlSessionState.COMPLETED, manager.clock(), manager.clock())
            manager._pending.clear()
            manager._session = old
            old.thread = threading.Thread(target=manager._run_session, args=(old,))
            old.thread.start()
            try:
                self.assertTrue(entered.wait(1))
                with self.assertRaises(ControlValidationError) as blocked:
                    fixture._request(manager)
                self.assertEqual('control_session_busy', blocked.exception.error_type)
            finally:
                finish.set()
                old.thread.join(2)
            self.assertFalse(old.thread.is_alive())
            self.assertNotEqual(sessions.LeaseState.ACTIVE, lease.state)
            self.assertIsNotNone(fixture._request(manager))
            manager._session = None
            with self.assertRaises(ControlValidationError):
                manager._run_cycle(old)
            self.assertEqual([], adapter.actions)

    def test_runtime_failure_revokes_and_pending_owner_capacity_are_preserved(self):
        fixture = sessions.VisualControlManagerTests()
        manager = fixture._manager(frames=[], decisions=[])
        manager.MAX_PENDING_REQUESTS = 1
        with fixture._enabled():
            request = fixture._request(manager)
            with self.assertRaises(ControlValidationError):
                manager.start(request.request_id, owner_id='wrong')
            self.assertIn(request.request_id, manager._pending)
            with self.assertRaises(ControlValidationError):
                fixture._request(manager, owner_id='owner-b')
            with mock.patch.object(manager, '_run_cycle', side_effect=RuntimeError('fault')):
                manager.start(request.request_id, owner_id='owner-a')
                session = manager._session
                session.thread.join(2)
            self.assertFalse(session.thread.is_alive())
            self.assertEqual(ControlSessionState.FAILED, session.state)
            self.assertNotEqual(sessions.LeaseState.ACTIVE, session.lease.state)

    def test_live_leases_are_never_evicted_when_capacity_is_full(self):
        store = ControlLeaseStore()
        store.MAX_LEASES = 1
        request = new_lease_request(scope=sessions.ControlLeaseTests()._scope(), objective='test')
        live = store.grant(request)
        with self.assertRaises(ControlValidationError):
            store.grant(request)
        self.assertIs(live, store.get(live.lease_id))

    def test_owner_retry_replaces_pending_request_without_reviving_old_id(self):
        fixture = sessions.VisualControlManagerTests()
        manager = fixture._manager(frames=[], decisions=[])
        with fixture._enabled():
            old = fixture._request(manager)
            current = fixture._request(manager)
            self.assertEqual([current.request_id], list(manager._pending))
            with self.assertRaises(ControlValidationError) as missing:
                manager.start(old.request_id, owner_id='owner-a')
            self.assertEqual('lease_request_not_found', missing.exception.error_type)

    def test_frame_trace_failure_stops_before_grounding_and_input(self):
        fixture = sessions.VisualControlManagerTests()
        manager = fixture._manager(frames=[sessions._png('white')], decisions=[sessions._click_decision()])
        events = []
        def emitter(event):
            events.append(event)
            if event['event'] == 'control_frame_observed':
                raise RuntimeError('broken trace')
        with fixture._enabled():
            request = fixture._request(manager)
            manager.start(request.request_id, owner_id='owner-a', emitter=emitter)
            session = manager._session
            session.thread.join(2)
        self.assertFalse(session.thread.is_alive())
        self.assertEqual(ControlSessionState.FAILED, session.state)
        self.assertEqual([], manager.input_adapter.actions)
        self.assertEqual(1, session.delivery_failures)
        self.assertEqual('control_frame_observed', events[-1]['event'])


if __name__ == '__main__':
    unittest.main()
