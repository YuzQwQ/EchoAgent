"""A disposable application under test. Never targets an existing user window."""
from __future__ import annotations

import ctypes
import queue
import secrets
import threading
import time

from PIL import ImageWin

from core.desktop_control.native import physical_coordinates


def monitor_inventory():
    import win32api
    with physical_coordinates():
        result = []
        for handle, _, _ in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(handle)
            result.append({"rect": list(info["Monitor"]), "work_rect": list(info["Work"]),
                           "primary": bool(info["Flags"] & 1)})
    return sorted(result, key=lambda item: (not item["primary"], item["rect"]))


class OwnedTestWindow:
    width, height = 640, 480

    def __init__(self):
        self.title = "Echo vision acceptance " + secrets.token_hex(8)
        self.hwnd = None
        self.image = None
        self.messages = []
        self.scene = 0
        self.marker = secrets.randbelow(2**30) + 2**30
        self.cancelled = threading.Event()
        self.ready = threading.Event()
        self.closed = threading.Event()
        self.commands = queue.Queue()
        self.error = None
        self.thread = threading.Thread(target=self._ui_main, name="echo-vision-test-window", daemon=True)
        self.thread.start()
        if not self.ready.wait(10):
            self.cancelled.set()
            raise TimeoutError("own_window_start_timeout")
        if self.error:
            raise RuntimeError("own_window_start_failed") from self.error

    def _ui_main(self):
        import win32api, win32con, win32gui
        from core.desktop_control.windows import PyWin32WindowBackend
        atom = None
        original_foreground = win32gui.GetForegroundWindow()
        original_cursor = win32gui.GetCursorPos()
        instance = win32api.GetModuleHandle(None)
        extra = ctypes.WinDLL("user32").GetMessageExtraInfo
        extra.argtypes, extra.restype = [], ctypes.c_ssize_t

        def paint(dc):
            if self.image is not None:
                ImageWin.Dib(self.image).draw(dc, (0, 0, self.width, self.height))

        def procedure(hwnd, message, wparam, lparam):
            if message == win32con.WM_PAINT:
                dc, ps = win32gui.BeginPaint(hwnd)
                try:
                    paint(dc)
                finally:
                    win32gui.EndPaint(hwnd, ps)
                return 0
            if message in (0x0317, 0x0318):  # WM_PRINT, WM_PRINTCLIENT
                paint(wparam)
                return 1
            if message in (win32con.WM_LBUTTONDOWN, win32con.WM_LBUTTONUP):
                self.messages.append({"message": "down" if message == win32con.WM_LBUTTONDOWN else "up",
                                      "point": [ctypes.c_int16(lparam & 0xffff).value,
                                                ctypes.c_int16((lparam >> 16) & 0xffff).value],
                                      "marker": int(extra()), "scene": self.scene,
                                      "monotonic": time.monotonic()})
                return 0
            if message == win32con.WM_CLOSE or (message == win32con.WM_KEYDOWN and wparam == 0x1b):
                self.cancelled.set()
                return 0
            return win32gui.DefWindowProc(hwnd, message, wparam, lparam)

        try:
            with physical_coordinates():
                cls = win32gui.WNDCLASS()
                cls.hInstance, cls.lpszClassName, cls.lpfnWndProc = instance, self.title, procedure
                cls.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
                atom = win32gui.RegisterClass(cls)
                work = monitor_inventory()[0]["work_rect"]
                self.hwnd = win32gui.CreateWindow(atom, self.title, win32con.WS_POPUP,
                    work[0] + 40, work[1] + 40, self.width, self.height, 0, 0, instance, None)
                win32gui.ShowWindow(self.hwnd, win32con.SW_SHOW)
                self.ready.set()
                while not self.cancelled.is_set():
                    win32gui.PumpWaitingMessages()
                    try:
                        function, done, value = self.commands.get(timeout=.01)
                    except queue.Empty:
                        continue
                    try:
                        value.append(function())
                    except BaseException as exc:
                        value.append(exc)
                    finally:
                        done.set()
        except BaseException as exc:
            self.error = exc
            self.ready.set()
        finally:
            if self.hwnd and win32gui.IsWindow(self.hwnd):
                # Restore only when this disposable window still owns focus.
                if win32gui.GetForegroundWindow() == self.hwnd:
                    win32api.SetCursorPos(original_cursor)
                    if original_foreground and win32gui.IsWindow(original_foreground):
                        PyWin32WindowBackend().activate(original_foreground)
                win32gui.DestroyWindow(self.hwnd)
            if atom:
                win32gui.UnregisterClass(atom, instance)
            self.closed.set()

    def invoke(self, function):
        if self.cancelled.is_set() or self.closed.is_set():
            raise RuntimeError("own_window_cancelled_or_closed")
        done, value = threading.Event(), []
        self.commands.put((function, done, value))
        if not done.wait(5):
            raise TimeoutError("own_window_command_timeout")
        if isinstance(value[0], BaseException):
            raise value[0]
        return value[0]

    def present(self, image, monitor):
        import win32con, win32gui
        from core.desktop_control.windows import PyWin32WindowBackend
        from core.desktop_control.models import ControlValidationError
        if image.size != (self.width, self.height):
            raise ValueError("own_window_image_size_mismatch")
        work = monitor["work_rect"]
        if work[2] - work[0] < self.width + 40 or work[3] - work[1] < self.height + 40:
            raise ValueError("monitor_work_area_too_small")

        def update():
            if self.image is not None and int(win32gui.GetForegroundWindow() or 0) != self.hwnd:
                self.cancelled.set()
                raise ControlValidationError("target_not_foreground", "User focus changed; stop the test")
            self.image = image.copy()
            self.scene += 1
            win32gui.SetWindowPos(self.hwnd, 0, work[0] + 20, work[1] + 20,
                                 self.width, self.height, win32con.SWP_NOZORDER)
            win32gui.InvalidateRect(self.hwnd, None, True)
            win32gui.UpdateWindow(self.hwnd)
            if not PyWin32WindowBackend().activate(self.hwnd):
                raise RuntimeError("own_window_activation_failed")
            return self.scene
        return self.invoke(update)

    def close(self):
        self.cancelled.set()
        self.thread.join(5)
        if self.thread.is_alive() or not self.closed.is_set():
            raise RuntimeError("own_window_cleanup_failed")
