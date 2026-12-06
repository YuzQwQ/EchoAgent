"""Opt-in native acceptance; touches only a window created by this process.

ECHO_NATIVE_INPUT_TEST=1 python -m unittest tests.test_native_input_integration -v
"""
import io
import json
import os
import threading
import time
import unittest
import uuid

from PIL import Image
from core.desktop_control.input import CancellationToken, WindowsDesktopInputAdapter
from core.desktop_control.models import ActionBurst, InputAction
from core.desktop_control.native import physical_coordinates
from core.desktop_control.windows import PyWin32WindowBackend, WindowFrameCapture


@unittest.skipUnless(os.name == 'nt' and os.getenv('ECHO_NATIVE_INPUT_TEST') == '1', 'Opt-in own-window native input test')
class NativeInputIntegrationTests(unittest.TestCase):
    def test_own_window_physical_capture_and_input(self):
        import win32api
        import win32con
        import win32gui
        import win32process

        title = 'Echo native acceptance ' + uuid.uuid4().hex
        messages = []
        errors = []
        done = threading.Event()
        backend = PyWin32WindowBackend()
        adapter = WindowsDesktopInputAdapter()
        original_cursor = win32gui.GetCursorPos()
        original_foreground = win32gui.GetForegroundWindow()
        hwnd = None

        def procedure(handle, message, wparam, lparam):
            if message in (win32con.WM_LBUTTONDOWN, win32con.WM_LBUTTONUP,
                           win32con.WM_KEYDOWN, win32con.WM_KEYUP, win32con.WM_MOUSEWHEEL):
                messages.append((message, wparam, lparam))
            return win32gui.DefWindowProc(handle, message, wparam, lparam)

        def wait_for(predicate):
            deadline = time.monotonic() + 2
            while not predicate() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(predicate(), 'Expected native window messages were not delivered')

        def worker():
            try:
                target = backend.snapshot(hwnd)
                self.assertEqual(os.getpid(), target.process_id)
                self.assertEqual(title, target.title)
                self.assertTrue(target.foreground, 'Test window must own foreground')
                png = WindowFrameCapture().capture_png(target, max_edge=1600)
                image = Image.open(io.BytesIO(png)).convert('RGB')
                self.assertEqual((target.client_bounds.width, target.client_bounds.height), image.size)
                self.assertEqual((255, 255, 255), image.getpixel((image.width // 2, image.height // 2)))
                # Move and click only in our own small client area, never other applications.
                for point in ((.1, .1), (.5, .5), (.9, .9)):
                    old_clicks = sum(m[0] == win32con.WM_LBUTTONDOWN for m in messages)
                    for action in (InputAction(type='move', x=point[0], y=point[1]),
                                   InputAction(type='click', x=point[0], y=point[1], button='left', clicks=1)):
                        result = adapter.execute(ActionBurst(actions=(action,)), target, owner_id='native-test')
                        self.assertTrue(result.ok, result.model_dump())
                    wait_for(lambda: sum(m[0] == win32con.WM_LBUTTONDOWN for m in messages) > old_clicks)
                    click = [m for m in messages if m[0] == win32con.WM_LBUTTONDOWN][-1]
                    actual = (click[2] & 0xFFFF, (click[2] >> 16) & 0xFFFF)
                    expected = (round(point[0] * (image.width - 1)), round(point[1] * (image.height - 1)))
                    self.assertLessEqual(max(abs(a-b) for a,b in zip(actual, expected)), 1)
                for action in (InputAction(type='scroll', scroll_delta=-1),
                               InputAction(type='key_press', key='a'),
                               InputAction(type='key_hold', key='b', duration_ms=50)):
                    result = adapter.execute(ActionBurst(actions=(action,)), target, owner_id='native-test')
                    self.assertTrue(result.ok, result.model_dump())
                wait_for(lambda: any(m[0] == win32con.WM_KEYUP and m[1] == ord('B') for m in messages))
                self.assertTrue(any(m[0] == win32con.WM_MOUSEWHEEL for m in messages))
                self.assertTrue(any(m[0] == win32con.WM_KEYUP and m[1] == ord('A') for m in messages))
                token = CancellationToken()
                cancel_timer = threading.Timer(.05, token.cancel)
                cancel_timer.start()
                try:
                    result = adapter.execute(ActionBurst(actions=(InputAction(type='key_hold', key='c', duration_ms=500),)),
                                             target, owner_id='native-test', cancellation=token)
                finally:
                    cancel_timer.cancel()
                self.assertTrue(result.cancelled, result.model_dump())
                wait_for(lambda: any(m[0] == win32con.WM_KEYUP and m[1] == ord('C') for m in messages))
                self.assertFalse(adapter.native.key_down(ord('C')))
                win32gui.SetWindowPos(hwnd, 0, target.client_bounds.left + 40, target.client_bounds.top + 40,
                                      0, 0, win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
                result = adapter.execute(ActionBurst(actions=(InputAction(type='click', x=.5, y=.5, button='left', clicks=1),)),
                                         target, owner_id='native-test')
                self.assertEqual('target_bounds_changed', result.error_type)
                monitors = [win32api.GetMonitorInfo(item[0])['Monitor'] for item in win32api.EnumDisplayMonitors()]
                print('NATIVE_ACCEPTANCE ' + json.dumps({'dpi': target.dpi, 'client_size': image.size,
                    'monitor_rects': monitors, 'virtual_rect': adapter.native.virtual_rect(),
                    'actions': ['move', 'click', 'scroll', 'key_press', 'key_hold', 'cancel_release', 'moved_target_rejected'],
                    'screenshot_saved': False}))
            except BaseException as exc:
                errors.append(exc)
            finally:
                try:
                    adapter.release_all()
                finally:
                    done.set()

        with physical_coordinates():
            window_class = win32gui.WNDCLASS()
            window_class.hInstance = win32api.GetModuleHandle(None)
            window_class.lpszClassName = title
            window_class.lpfnWndProc = procedure
            window_class.hbrBackground = win32gui.GetStockObject(win32con.WHITE_BRUSH)
            atom = win32gui.RegisterClass(window_class)
            try:
                hwnd = win32gui.CreateWindow(atom, title, win32con.WS_OVERLAPPEDWINDOW,
                    160, 160, 420, 320, 0, 0, window_class.hInstance, None)
                self.assertEqual(os.getpid(), win32process.GetWindowThreadProcessId(hwnd)[1])
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                win32gui.UpdateWindow(hwnd)
                self.assertTrue(backend.activate(hwnd), 'Cannot safely activate own test window')
                thread = threading.Thread(target=worker, daemon=True)
                thread.start()
                deadline = time.monotonic() + 15
                while not done.is_set() and time.monotonic() < deadline:
                    win32gui.PumpWaitingMessages()
                    done.wait(.01)
                self.assertTrue(done.is_set(), 'Native acceptance timed out')
                thread.join(1)
                if errors:
                    raise errors[0]
            finally:
                adapter.release_all()
                # Do not steal focus back if the user switched windows during this test.
                if hwnd and win32gui.GetForegroundWindow() == hwnd:
                    win32api.SetCursorPos(original_cursor)
                    if original_foreground and win32gui.IsWindow(original_foreground):
                        backend.activate(original_foreground)
                if hwnd and win32gui.IsWindow(hwnd):
                    win32gui.DestroyWindow(hwnd)
                win32gui.UnregisterClass(atom, window_class.hInstance)


if __name__ == '__main__':
    unittest.main()
