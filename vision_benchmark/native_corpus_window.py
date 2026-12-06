"""An owned Win32 control gallery for reviewable benchmark captures.

The scene describes standard Windows child controls; their pixels come from
Windows, not a raster renderer.  This module never sends mouse or keyboard
input, opens another application's window, or imports business configuration.
"""
from __future__ import annotations

import ctypes
import io
import os
import queue
import secrets
import threading
from ctypes import wintypes


class NativeCorpusWindow:
    """A disposable owned window with a 900 x 620 client area.

    Call ``present`` before ``capture``.  By default a focus change after the
    first presentation permanently cancels this instance; it will never take
    focus back to continue collecting.  ``background_capture=True`` instead
    keeps the window inactive and captures its own controls with PrintWindow,
    without requiring foreground focus.  It grants no input permission.
    ``close`` must be called even on failure.
    """

    width, height = 900, 620

    def __init__(self, *, background_capture: bool = False):
        if not isinstance(background_capture, bool):
            raise ValueError("native_corpus_background_capture_must_be_bool")
        if os.name != "nt":
            raise RuntimeError("native_corpus_requires_windows")
        self._background_capture = background_capture
        self._nonce_title = "Echo corpus capture " + secrets.token_hex(12)
        self.title = self._nonce_title
        self.hwnd = None
        self.pid = os.getpid()
        self.cancelled = threading.Event()
        self.ready = threading.Event()
        self.closed = threading.Event()
        self.error = None
        self._commands = queue.Queue()
        self._children = []
        self._has_presented = False
        self._snapshot = None
        self._metadata = None
        self._font = None
        self._thread = threading.Thread(
            target=self._ui_main, name="echo-native-corpus-window", daemon=True
        )
        self._thread.start()
        if not self.ready.wait(10):
            self.cancelled.set()
            self._thread.join(5)
            raise TimeoutError("native_corpus_start_timeout")
        if self.error is not None:
            self._thread.join(5)
            raise RuntimeError("native_corpus_start_failed") from self.error

    @property
    def background_capture(self) -> bool:
        return self._background_capture

    @staticmethod
    def _validate_scene(scene):
        if not isinstance(scene, dict):
            raise ValueError("native_corpus_scene_must_be_object")
        title, controls = scene.get("title"), scene.get("controls")
        if not isinstance(title, str) or not title.strip() or len(title) > 180 or "\0" in title:
            raise ValueError("native_corpus_invalid_scene_title")
        if not isinstance(controls, list) or not 1 <= len(controls) <= 100:
            raise ValueError("native_corpus_invalid_controls")
        result, identifiers = [], set()
        for control in controls:
            if not isinstance(control, dict):
                raise ValueError("native_corpus_control_must_be_object")
            identifier = control.get("id")
            kind, text, rect = control.get("kind"), control.get("text"), control.get("rect")
            enabled = control.get("enabled", True)
            if (not isinstance(identifier, str) or not identifier or "\0" in identifier
                    or len(identifier) > 100 or identifier in identifiers):
                raise ValueError("native_corpus_invalid_control_id")
            if kind not in ("label", "button", "edit", "checkbox"):
                raise ValueError("native_corpus_invalid_control_kind")
            if not isinstance(text, str) or "\0" in text or len(text) > 10000:
                raise ValueError("native_corpus_invalid_control_text")
            if not isinstance(enabled, bool):
                raise ValueError("native_corpus_invalid_control_enabled")
            if (not isinstance(rect, (list, tuple)) or len(rect) != 4
                    or any(isinstance(value, bool) or not isinstance(value, int) for value in rect)):
                raise ValueError("native_corpus_invalid_control_rect")
            x, y, width, height = rect
            if (min(x, y) < 0 or min(width, height) <= 0
                    or x + width > NativeCorpusWindow.width
                    or y + height > NativeCorpusWindow.height):
                raise ValueError("native_corpus_control_outside_client")
            identifiers.add(identifier)
            result.append({"id": identifier, "kind": kind, "text": text,
                           "rect": tuple(rect), "enabled": enabled})
        return {"title": title, "controls": result}

    def _raise_if_unusable(self):
        if self.error is not None:
            raise RuntimeError("native_corpus_ui_failed") from self.error
        if self.cancelled.is_set() or self.closed.is_set():
            raise RuntimeError("native_corpus_cancelled_or_closed")

    def _invoke(self, function):
        self._raise_if_unusable()
        done, values = threading.Event(), []
        self._commands.put((function, done, values))
        if not done.wait(10):
            self.cancelled.set()
            raise TimeoutError("native_corpus_command_timeout") from self.error
        if isinstance(values[0], BaseException):
            raise values[0]
        self._raise_if_unusable()
        return values[0]

    def _ui_main(self):
        # Include optional backend imports in the error boundary.  A missing
        # pywin32 dependency must reach the caller rather than print in a thread.
        try:
            self._run_ui()
        except BaseException as exc:
            self.error = exc
            self.cancelled.set()
            self.ready.set()
            self.closed.set()

    def _run_ui(self):
        import win32api
        import win32con
        import win32gui

        from core.desktop_control.native import physical_coordinates
        from core.desktop_control.windows import PyWin32WindowBackend

        atom, instance, original_foreground = None, None, None

        def procedure(hwnd, message, wparam, lparam):
            try:
                if message == win32con.WM_CLOSE:
                    self.cancelled.set()
                    return 0
                if message == win32con.WM_ACTIVATE:
                    if (not self._background_capture and self._has_presented
                            and (wparam & 0xffff) == win32con.WA_INACTIVE):
                        self.cancelled.set()
                if message == win32con.WM_KEYDOWN and wparam == win32con.VK_ESCAPE:
                    self.cancelled.set()
                    return 0
                if message == win32con.WM_DESTROY:
                    self.cancelled.set()
                return win32gui.DefWindowProc(hwnd, message, wparam, lparam)
            except BaseException as exc:
                # PyWin32 otherwise only prints callback errors and keeps running.
                self.error = exc
                self.cancelled.set()
                return 0

        try:
            with physical_coordinates():
                if not self._background_capture:
                    original_foreground = win32gui.GetForegroundWindow()
                instance = win32api.GetModuleHandle(None)
                cls = win32gui.WNDCLASS()
                cls.hInstance = instance
                cls.lpszClassName = self._nonce_title
                cls.lpfnWndProc = procedure
                cls.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
                cls.hbrBackground = win32con.COLOR_BTNFACE + 1
                atom = win32gui.RegisterClass(cls)
                # WindowFrameCapture's PrintWindow flags include CLIENTONLY.
                # A borderless owned window makes client and outer origins
                # identical, avoiding a non-client offset in that shared path.
                style = win32con.WS_POPUP
                monitor = win32api.MonitorFromPoint((0, 0), win32con.MONITOR_DEFAULTTOPRIMARY)
                work = win32api.GetMonitorInfo(monitor)["Work"]
                outer_width, outer_height = self.width, self.height
                if work[2] - work[0] < outer_width + 20 or work[3] - work[1] < outer_height + 20:
                    raise ValueError("native_corpus_monitor_work_area_too_small")
                self.hwnd = win32gui.CreateWindowEx(
                    0, atom, self.title, style, work[0] + 10, work[1] + 10,
                    outer_width, outer_height, 0, 0, instance, None,
                )
                logfont = win32gui.LOGFONT()
                logfont.lfFaceName = "Segoe UI"
                logfont.lfHeight = -16
                logfont.lfWeight = 400
                logfont.lfCharSet = win32con.DEFAULT_CHARSET
                self._font = win32gui.CreateFontIndirect(logfont)
                win32gui.ShowWindow(
                    self.hwnd,
                    win32con.SW_SHOWNA if self._background_capture else win32con.SW_SHOWNOACTIVATE,
                )
                win32gui.UpdateWindow(self.hwnd)
                self._backend = PyWin32WindowBackend()
                self.ready.set()

                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PeekMessageW.argtypes = [
                    ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                    wintypes.UINT, wintypes.UINT, wintypes.UINT,
                ]
                user32.PeekMessageW.restype = wintypes.BOOL
                user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
                user32.TranslateMessage.restype = wintypes.BOOL
                user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
                user32.DispatchMessageW.restype = ctypes.c_ssize_t
                message = wintypes.MSG()
                while not self.cancelled.is_set():
                    for _ in range(256):
                        if not user32.PeekMessageW(ctypes.byref(message), None, 0, 0, win32con.PM_REMOVE):
                            break
                        if message.message == win32con.WM_QUIT:
                            self.cancelled.set()
                            break
                        # Escape must also stop while a standard child control owns focus.
                        if message.message == win32con.WM_KEYDOWN and message.wParam == win32con.VK_ESCAPE:
                            self.cancelled.set()
                            break
                        user32.TranslateMessage(ctypes.byref(message))
                        user32.DispatchMessageW(ctypes.byref(message))
                    if self.cancelled.is_set():
                        break
                    try:
                        function, done, values = self._commands.get(timeout=.01)
                    except queue.Empty:
                        continue
                    try:
                        self._raise_if_unusable()
                        values.append(function())
                    except BaseException as exc:
                        self.cancelled.set()
                        values.append(exc)
                    finally:
                        done.set()
        except BaseException as exc:
            self.error = exc
            self.cancelled.set()
            self.ready.set()
        finally:
            try:
                if self.hwnd and win32gui.IsWindow(self.hwnd):
                    # A closed/reused handle must never identify another application.
                    self._assert_owned_handle()
                    if not self._background_capture and win32gui.GetForegroundWindow() == self.hwnd:
                        if original_foreground and win32gui.IsWindow(original_foreground):
                            PyWin32WindowBackend().activate(original_foreground)
                    win32gui.DestroyWindow(self.hwnd)
                if self._font:
                    win32gui.DeleteObject(self._font)
                if atom:
                    win32gui.UnregisterClass(atom, instance)
            except BaseException as exc:
                if self.error is None:
                    self.error = exc
            finally:
                # Unblock a caller if the UI failed before executing its request.
                while not self._commands.empty():
                    try:
                        _, done, values = self._commands.get_nowait()
                    except queue.Empty:
                        break
                    values.append(RuntimeError("native_corpus_ui_stopped"))
                    done.set()
                self.closed.set()

    def _assert_owned_handle(self):
        import win32gui
        import win32process

        if (not self.hwnd or not win32gui.IsWindow(self.hwnd)
                or win32process.GetWindowThreadProcessId(self.hwnd)[1] != self.pid
                or win32gui.GetClassName(self.hwnd) != self._nonce_title
                or win32gui.GetWindowText(self.hwnd) != self.title):
            raise RuntimeError("native_corpus_window_identity_changed")

    def _assert_current(self, *, require_presented=True):
        self._raise_if_unusable()
        self._assert_owned_handle()
        current = self._backend.snapshot(self.hwnd)
        if (not current.visible or current.minimized
                or current.client_bounds.width != self.width
                or current.client_bounds.height != self.height):
            raise RuntimeError("native_corpus_window_unusable")
        if require_presented:
            if not self._has_presented or self._snapshot is None:
                raise RuntimeError("native_corpus_no_presented_scene")
            if not self._background_capture and not current.foreground:
                self.cancelled.set()
                raise RuntimeError("native_corpus_focus_changed")
            if (current.client_bounds != self._snapshot.client_bounds
                    or current.dpi != self._snapshot.dpi):
                raise RuntimeError("native_corpus_window_geometry_changed")
        return current

    def _control_metadata(self):
        import win32gui
        import win32process

        result = []
        for identifier, child in self._children:
            if (not win32gui.IsWindow(child) or win32gui.GetParent(child) != self.hwnd
                    or win32process.GetWindowThreadProcessId(child)[1] != self.pid):
                raise RuntimeError("native_corpus_control_identity_changed")
            rect = win32gui.GetWindowRect(child)
            left, top = win32gui.ScreenToClient(self.hwnd, rect[:2])
            right, bottom = win32gui.ScreenToClient(self.hwnd, rect[2:])
            result.append({
                "id": identifier, "hwnd": int(child),
                "class_name": win32gui.GetClassName(child),
                "text": win32gui.GetWindowText(child),
                "enabled": bool(win32gui.IsWindowEnabled(child)),
                "visible": bool(win32gui.IsWindowVisible(child)),
                "rect": [int(left), int(top), int(right), int(bottom)],
            })
        return result

    def present(self, scene: dict) -> dict:
        """Replace own controls and return measured client-relative geometry."""
        scene = self._validate_scene(scene)

        def update():
            import win32api
            import win32con
            import win32gui

            self._assert_current(require_presented=self._has_presented)
            for _, child in self._children:
                win32gui.DestroyWindow(child)
            self._children.clear()
            self.title = self._nonce_title + " — " + scene["title"]
            win32gui.SetWindowText(self.hwnd, self.title)
            instance = win32api.GetModuleHandle(None)
            for index, control in enumerate(scene["controls"], 1):
                kind = control["kind"]
                class_name = {"label": "STATIC", "button": "BUTTON", "checkbox": "BUTTON", "edit": "EDIT"}[kind]
                style = win32con.WS_CHILD | win32con.WS_VISIBLE
                if kind == "label":
                    style |= win32con.SS_LEFT | win32con.SS_NOPREFIX
                elif kind == "button":
                    style |= win32con.BS_PUSHBUTTON
                elif kind == "checkbox":
                    style |= win32con.BS_CHECKBOX | win32con.BS_NOTIFY
                else:
                    style |= win32con.ES_READONLY | win32con.ES_MULTILINE | win32con.ES_AUTOVSCROLL
                if not control["enabled"]:
                    style |= win32con.WS_DISABLED
                child = win32gui.CreateWindowEx(
                    win32con.WS_EX_CLIENTEDGE if kind == "edit" else 0,
                    class_name, control["text"], style, *control["rect"],
                    self.hwnd, index, instance, None,
                )
                self._children.append((control["id"], child))
                win32gui.SendMessage(child, win32con.WM_SETFONT, self._font, True)
            win32gui.RedrawWindow(self.hwnd, None, 0,
                win32con.RDW_INVALIDATE | win32con.RDW_UPDATENOW | win32con.RDW_ALLCHILDREN)
            if not self._background_capture and not self._has_presented:
                if not self._backend.activate(self.hwnd):
                    raise RuntimeError("native_corpus_initial_activation_failed")
            current = self._backend.snapshot(self.hwnd)
            if not self._background_capture and not current.foreground:
                self.cancelled.set()
                raise RuntimeError("native_corpus_focus_changed")
            self._has_presented = True
            self._snapshot = current
            self._metadata = self._control_metadata()
            self._assert_current()
            return {"hwnd": int(self.hwnd), "pid": self.pid, "title": self.title,
                    "background_capture": self._background_capture, "foreground": bool(current.foreground),
                    "dpi": current.dpi, "client_bounds": current.client_bounds.model_dump(),
                    "controls": [dict(item, rect=list(item["rect"])) for item in self._metadata]}

        return self._invoke(update)

    def capture(self) -> bytes:
        """Capture only the presented own client area, with identity checks."""
        def capture_owned():
            from PIL import Image
            from core.desktop_control.windows import WindowFrameCapture

            target = self._assert_current()
            before = self._control_metadata()
            if before != self._metadata:
                raise RuntimeError("native_corpus_controls_changed")
            png = WindowFrameCapture().capture_png(target, max_edge=max(self.width, self.height))
            self._assert_current()
            if self._control_metadata() != before:
                raise RuntimeError("native_corpus_controls_changed")
            with Image.open(io.BytesIO(png)) as image:
                if image.format != "PNG" or image.size != (self.width, self.height):
                    raise RuntimeError("native_corpus_capture_size_mismatch")
            return png

        return self._invoke(capture_owned)

    def close(self):
        """Destroy own resources, retaining cleanup failures for the caller."""
        self.cancelled.set()
        self._thread.join(10)
        if self._thread.is_alive() or not self.closed.is_set():
            raise RuntimeError("native_corpus_cleanup_timeout")
        if self.error is not None:
            raise RuntimeError("native_corpus_ui_failed") from self.error

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False
