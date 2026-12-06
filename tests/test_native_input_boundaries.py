import ctypes
import unittest
import sys
from unittest import mock

from core.desktop_control.input import WindowsDesktopInputAdapter, CancellationToken
from core.desktop_control.models import ActionBurst, InputAction, ClientBounds, ControlValidationError
from core.desktop_control.native import WindowsSendInput, NativeInput, absolute_point
from core.desktop_control.native import physical_coordinates
from core.desktop_control.windows import PyWin32WindowBackend, WindowFrameCapture
from contextlib import contextmanager
from core.desktop_control.windows import VisibleWindowResolver
from tests import test_visual_window_control as fixtures


class _NativeRecorder:
    mouse = staticmethod(WindowsSendInput.mouse)
    key = staticmethod(WindowsSendInput.key)

    def __init__(self):
        self.calls = []
        self.on_send = None
        self.down = set()

    def virtual_rect(self):
        return (-1920, -1080, 5760, 3240)

    def key_down(self, vk):
        return vk in self.down

    def send(self, events):
        self.calls.append(events)
        if self.on_send:
            self.on_send(events)


class NativeInputBoundaryTests(unittest.TestCase):
    def test_snapshot_normalizes_virtualized_api_matrix_to_physical_pixels(self):
        for dpi in (96, 120, 144, 192):
            for left in (-1800, 100, 2200):
                with self.subTest(dpi=dpi, left=left):
                    aware = [False]
                    @contextmanager
                    def physical():
                        previous = aware[0]
                        aware[0] = True
                        try:
                            yield
                        finally:
                            aware[0] = previous
                    scale = dpi / 96
                    gui = mock.Mock()
                    gui.IsWindow.return_value = True
                    gui.GetWindowText.return_value = 'Safe Game'
                    gui.IsWindowVisible.return_value = True
                    gui.IsIconic.return_value = False
                    gui.GetForegroundWindow.return_value = 101
                    gui.GetClientRect.side_effect = lambda _: (0, 0, round(800 * scale) if aware[0] else 800, round(600 * scale) if aware[0] else 600)
                    gui.ClientToScreen.side_effect = lambda _, point: (
                        (left if aware[0] else round(left / scale)) + point[0],
                        (200 if aware[0] else round(200 / scale)) + point[1])
                    process = mock.Mock()
                    process.GetWindowThreadProcessId.return_value = (1, 202)
                    api = mock.Mock()
                    api.GetDpiForWindow.return_value = dpi
                    backend = PyWin32WindowBackend()
                    with mock.patch.dict(sys.modules, {'win32gui': gui, 'win32process': process}), \
                            mock.patch('core.desktop_control.windows.physical_coordinates', physical), \
                            mock.patch('core.desktop_control.windows.ctypes.WinDLL', return_value=api, create=True), \
                            mock.patch.object(backend, '_privilege_supported', return_value=True):
                        target = backend.snapshot(101)
                    self.assertEqual(ClientBounds(left=left, top=200, width=round(800 * scale), height=round(600 * scale)), target.client_bounds)
                    self.assertFalse(aware[0])

    def test_thread_dpi_context_restores_on_exception_and_fails_closed(self):
        api = mock.Mock()
        api.SetThreadDpiAwarenessContext.return_value = 123
        with mock.patch('core.desktop_control.native.ctypes.WinDLL', return_value=api, create=True):
            with self.assertRaisesRegex(RuntimeError, 'capture failed'):
                with physical_coordinates():
                    raise RuntimeError('capture failed')
            self.assertEqual(123, api.SetThreadDpiAwarenessContext.call_args.args[0])
            api.SetThreadDpiAwarenessContext.return_value = None
            with self.assertRaises(ControlValidationError):
                with physical_coordinates():
                    self.fail('DPI establishment failure must not execute body')

    def test_geometry_and_capture_are_scoped_and_capture_movement_discards_frame(self):
        state = []
        @contextmanager
        def physical():
            state.append('enter')
            try:
                yield
            finally:
                state.append('exit')
        backend = PyWin32WindowBackend()
        target = fixtures._window()
        with mock.patch('core.desktop_control.windows.physical_coordinates', physical):
            with mock.patch.object(backend, '_snapshot_physical', side_effect=lambda _: self.assertEqual(['enter'], state)):
                backend.snapshot(101)
            self.assertEqual(['enter', 'exit'], state)
            capture = WindowFrameCapture()
            with mock.patch.object(capture, '_capture_physical', return_value=b'private frame') as raw, \
                    mock.patch('core.desktop_control.windows.VisibleWindowResolver') as resolver:
                resolver.return_value.revalidate.side_effect = [target, ControlValidationError('target_bounds_changed', 'moved')]
                with self.assertRaises(ControlValidationError):
                    capture.capture_png(target)
                raw.assert_called_once()
                self.assertEqual(2, resolver.return_value.revalidate.call_count)
            self.assertEqual('exit', state[-1])

    def test_transport_rejects_partial_insertion_and_passes_correct_layout(self):
        native = WindowsSendInput.__new__(WindowsSendInput)
        native.user32 = mock.Mock()
        native.user32.SendInput.return_value = 1
        with mock.patch('core.desktop_control.native.physical_coordinates'):
            with self.assertRaises(ControlValidationError) as partial:
                native.send([native.key(65), native.key(65, 2)])
        self.assertEqual('input_partial_send', partial.exception.error_type)
        args = native.user32.SendInput.call_args.args
        self.assertEqual(2, args[0])
        self.assertEqual(ctypes.sizeof(NativeInput), args[2])

    def _adapter(self, target=None):
        target = target or fixtures._window()
        native = _NativeRecorder()
        backend = fixtures._WindowBackend([target])
        adapter = WindowsDesktopInputAdapter(native=native, resolver=VisibleWindowResolver(backend))
        return adapter, native, backend, target

    def test_dpi_negative_monitor_matrix_and_native_layout(self):
        self.assertEqual(40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28, ctypes.sizeof(NativeInput))
        for dpi in (96, 120, 144, 192):
            for left, top in ((100, 200), (-1800, -900), (2200, 200)):
                target = fixtures._window(dpi=dpi, dpi_scale=dpi / 96,
                    client_bounds=ClientBounds(left=left, top=top, width=640, height=480))
                adapter, native, _, target = self._adapter(target)
                for x, y in ((0, 0), (.5, .5), (1, 1)):
                    result = adapter.execute(ActionBurst(actions=(InputAction(type='move', x=x, y=y),)), target, owner_id='test')
                    self.assertTrue(result.ok, result)
                    event = native.calls[-1][0].mi
                    screen = target.client_bounds.normalized_to_screen(x, y)
                    self.assertEqual(absolute_point(*screen, native.virtual_rect()), (event.dx, event.dy))
                    self.assertEqual(0xC001, event.dwFlags)

    def test_focus_bounds_and_dpi_changes_stop_before_native_events(self):
        for update in ({'foreground': False}, {'dpi': 120}, {'client_bounds': ClientBounds(left=50, top=60, width=800, height=600)}):
            adapter, native, backend, target = self._adapter()
            backend.windows[101] = fixtures._window(**update)
            result = adapter.execute(fixtures._decision({'type': 'click', 'x': .5, 'y': .5, 'button': 'left', 'clicks': 1}).action_burst, target, owner_id='test')
            self.assertFalse(result.ok)
            self.assertEqual([], native.calls)

    def test_partial_click_stops_and_releases(self):
        adapter, native, _, target = self._adapter()
        def partial(events):
            if len(native.calls) == 1:
                raise ControlValidationError('input_partial_send', '2/3')
        native.on_send = partial
        result = adapter.execute(ActionBurst(actions=(InputAction(type='click', x=.5, y=.5, button='left', clicks=1),)), target, owner_id='test')
        self.assertEqual('input_partial_send', result.error_type)
        self.assertEqual(2, len(native.calls))
        self.assertEqual(4, native.calls[-1][0].mi.dwFlags)
        self.assertEqual(set(), adapter._held_buttons)

    def test_cancellation_between_repeated_clicks(self):
        adapter, native, _, target = self._adapter()
        token = CancellationToken()
        native.on_send = lambda _: token.cancel()
        result = adapter.execute(ActionBurst(actions=(InputAction(type='click', x=.5, y=.5, button='left', clicks=2),)), target, owner_id='test', cancellation=token)
        self.assertTrue(result.cancelled)
        self.assertEqual(1, len(native.calls))

    def test_modifiers_block_input_and_cancelled_hold_releases(self):
        adapter, native, _, target = self._adapter()
        burst = ActionBurst(actions=(InputAction(type='key_hold', key='a', duration_ms=50),))
        native.down.add(0x11)
        self.assertEqual('input_user_key_held', adapter.execute(burst, target, owner_id='test').error_type)
        self.assertEqual([], native.calls)
        native.down.clear()
        token = CancellationToken()
        native.on_send = lambda _: token.cancel()
        self.assertTrue(adapter.execute(burst, target, owner_id='test', cancellation=token).cancelled)
        self.assertEqual(2, native.calls[-1][0].ki.dwFlags)
        self.assertEqual(set(), adapter._held_keys)

    def test_release_failure_attempts_every_key_and_returns_error(self):
        adapter, native, _, target = self._adapter()
        adapter._held_keys.update(('a', 'b'))
        native.on_send = mock.Mock(side_effect=RuntimeError('release failed'))
        with self.assertRaises(ControlValidationError):
            adapter.release_all()
        self.assertEqual(2, len(native.calls))
        self.assertEqual({'a', 'b'}, adapter._held_keys)
        result = adapter.execute(ActionBurst(actions=(InputAction(type='move', x=.5, y=.5),)), target, owner_id='test')
        self.assertEqual('input_release_failed', result.error_type)
        self.assertTrue(all(event.type == 1 and event.ki.dwFlags & 2 for events in native.calls for event in events))

    def test_scroll_defaults_to_client_center_and_negative_wheel_is_preserved(self):
        adapter, native, _, target = self._adapter()
        result = adapter.execute(ActionBurst(actions=(InputAction(type='scroll', scroll_delta=-1),)), target, owner_id='test')
        self.assertTrue(result.ok)
        events = native.calls[0]
        self.assertEqual(absolute_point(*target.client_bounds.normalized_to_screen(.5, .5), native.virtual_rect()), (events[0].mi.dx, events[0].mi.dy))
        self.assertEqual(0x0800, events[1].mi.dwFlags)
        self.assertEqual(2 ** 32 - 120, events[1].mi.mouseData)


if __name__ == '__main__':
    unittest.main()
