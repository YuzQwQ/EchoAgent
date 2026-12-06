from __future__ import annotations

import ctypes
import io
import os
from ctypes import wintypes
from typing import Optional, Protocol

from PIL import Image

from core.desktop_control.models import ClientBounds, ControlValidationError, WindowIdentity
from core.desktop_control.native import physical_coordinates


class WindowBackend(Protocol):
    def list_visible(self) -> list[int]: ...
    def title(self, hwnd: int) -> str: ...
    def snapshot(self, hwnd: int) -> WindowIdentity: ...
    def activate(self, hwnd: int) -> bool: ...


class PyWin32WindowBackend:
    def list_visible(self) -> list[int]:
        try:
            import win32gui
        except ImportError as exc:
            raise ControlValidationError(
                "backend_unavailable", "Window control requires Windows and pywin32"
            ) from exc
        handles: list[int] = []

        def callback(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd).strip():
                handles.append(int(hwnd))
            return True

        win32gui.EnumWindows(callback, None)
        return handles

    def title(self, hwnd: int) -> str:
        try:
            import win32gui
        except ImportError as exc:
            raise ControlValidationError(
                "backend_unavailable", "Window control requires Windows and pywin32"
            ) from exc
        return win32gui.GetWindowText(hwnd).strip()

    def activate(self, hwnd: int) -> bool:
        try:
            import win32con
            import win32gui
            import win32process
        except ImportError as exc:
            raise ControlValidationError(
                "backend_unavailable", "Window control requires Windows and pywin32"
            ) from exc
        if not win32gui.IsWindow(hwnd):
            return False

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.AttachThreadInput.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.BOOL,
        ]
        user32.AttachThreadInput.restype = wintypes.BOOL
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD

        current_thread = int(kernel32.GetCurrentThreadId())
        foreground = int(win32gui.GetForegroundWindow() or 0)
        foreground_thread = (
            int(win32process.GetWindowThreadProcessId(foreground)[0])
            if foreground
            else 0
        )
        target_thread = int(win32process.GetWindowThreadProcessId(hwnd)[0])
        attached_threads: list[int] = []
        try:
            # A long-lived backend normally cannot take foreground ownership after the
            # user approves in Electron. Temporarily sharing input queues makes the
            # activation an explicit continuation of that approved interaction.
            for thread_id in {foreground_thread, target_thread}:
                if (
                    thread_id
                    and thread_id != current_thread
                    and user32.AttachThreadInput(current_thread, thread_id, True)
                ):
                    attached_threads.append(thread_id)
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            return False
        finally:
            for thread_id in reversed(attached_threads):
                user32.AttachThreadInput(current_thread, thread_id, False)
        return int(win32gui.GetForegroundWindow() or 0) == int(hwnd)

    def snapshot(self, hwnd: int) -> WindowIdentity:
        with physical_coordinates():
            return self._snapshot_physical(hwnd)

    def _snapshot_physical(self, hwnd: int) -> WindowIdentity:
        try:
            import win32gui
            import win32process
        except ImportError as exc:
            raise ControlValidationError(
                "backend_unavailable", "Window control requires Windows and pywin32"
            ) from exc
        if not win32gui.IsWindow(hwnd):
            raise ControlValidationError("target_closed", "The authorized window no longer exists")
        title = win32gui.GetWindowText(hwnd).strip()
        _, process_id = win32process.GetWindowThreadProcessId(hwnd)
        visible = bool(win32gui.IsWindowVisible(hwnd))
        minimized = bool(win32gui.IsIconic(hwnd))
        foreground = int(win32gui.GetForegroundWindow() or 0) == int(hwnd)
        client = win32gui.GetClientRect(hwnd)
        origin = win32gui.ClientToScreen(hwnd, (client[0], client[1]))
        endpoint = win32gui.ClientToScreen(hwnd, (client[2], client[3]))
        width = int(endpoint[0] - origin[0])
        height = int(endpoint[1] - origin[1])
        try:
            dpi_reader = ctypes.WinDLL('user32', use_last_error=True).GetDpiForWindow
            dpi_reader.argtypes = [wintypes.HWND]
            dpi_reader.restype = wintypes.UINT
            dpi = int(dpi_reader(hwnd) or 96)
        except (AttributeError, OSError):
            dpi = 96
        return WindowIdentity(
            hwnd=int(hwnd),
            process_id=int(process_id),
            title=title,
            client_bounds=ClientBounds(
                left=int(origin[0]), top=int(origin[1]), width=width, height=height
            ),
            visible=visible,
            minimized=minimized,
            foreground=foreground,
            dpi=dpi,
            dpi_scale=dpi / 96.0,
            privilege_supported=self._privilege_supported(int(process_id)),
        )

    def _privilege_supported(self, process_id: int) -> bool:
        if os.name != "nt":
            return False
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        advapi32 = ctypes.windll.advapi32

        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.GetTokenInformation.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, process_id
        )
        if not handle:
            return False
        try:
            target_elevated = self._is_process_elevated(handle, advapi32, kernel32)
            current = kernel32.GetCurrentProcess()
            current_elevated = self._is_process_elevated(current, advapi32, kernel32)
            return not target_elevated or current_elevated
        except OSError:
            return False
        finally:
            kernel32.CloseHandle(handle)

    def _is_process_elevated(self, process_handle, advapi32, kernel32) -> bool:
        TOKEN_QUERY = 0x0008
        TOKEN_ELEVATION = 20

        class TokenElevation(ctypes.Structure):
            _fields_ = [("TokenIsElevated", wintypes.DWORD)]

        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(process_handle, TOKEN_QUERY, ctypes.byref(token)):
            raise OSError("Unable to inspect target process token")
        try:
            elevation = TokenElevation()
            returned = wintypes.DWORD()
            if not advapi32.GetTokenInformation(
                token,
                TOKEN_ELEVATION,
                ctypes.byref(elevation),
                ctypes.sizeof(elevation),
                ctypes.byref(returned),
            ):
                raise OSError("Unable to inspect target process elevation")
            return bool(elevation.TokenIsElevated)
        finally:
            kernel32.CloseHandle(token)


class VisibleWindowResolver:
    def __init__(self, backend: Optional[WindowBackend] = None):
        self.backend = backend or PyWin32WindowBackend()

    def resolve(self, title_query: str) -> WindowIdentity:
        query = str(title_query or "").strip()
        if not query:
            raise ControlValidationError("missing_window_title", "window_title is required")
        exact: list[WindowIdentity] = []
        partial: list[WindowIdentity] = []
        for hwnd in self.backend.list_visible():
            title_reader = getattr(self.backend, "title", None)
            raw_title = title_reader(hwnd) if callable(title_reader) else ""
            if raw_title:
                exact_match = raw_title.casefold() == query.casefold()
                partial_match = query.casefold() in raw_title.casefold()
                if not exact_match and not partial_match:
                    continue
            snapshot = self.backend.snapshot(hwnd)
            if snapshot.title.casefold() == query.casefold():
                exact.append(snapshot)
            elif query.casefold() in snapshot.title.casefold():
                partial.append(snapshot)
        matches = exact or partial
        if not matches:
            raise ControlValidationError(
                "target_not_found", f"No visible window title matches {query!r}"
            )
        target = matches[0]
        self._assert_usable(target, require_foreground=False)
        return target

    def revalidate(
        self,
        frozen: WindowIdentity,
        *,
        require_foreground: bool = True,
        require_same_bounds: bool = True,
    ) -> WindowIdentity:
        current = self.backend.snapshot(frozen.hwnd)
        if current.process_id != frozen.process_id or current.title != frozen.title:
            raise ControlValidationError(
                "target_identity_changed", "The authorized window identity changed"
            )
        if require_same_bounds and (
            current.client_bounds != frozen.client_bounds
            or current.dpi != frozen.dpi
            or current.dpi_scale != frozen.dpi_scale
        ):
            raise ControlValidationError(
                "target_bounds_changed", "The authorized window bounds or DPI changed"
            )
        self._assert_usable(current, require_foreground=require_foreground)
        return current

    def activate(self, frozen: WindowIdentity) -> bool:
        self.revalidate(frozen, require_foreground=False, require_same_bounds=True)
        activator = getattr(self.backend, "activate", None)
        if not callable(activator):
            return False
        return bool(activator(frozen.hwnd))

    def _assert_usable(self, target: WindowIdentity, *, require_foreground: bool):
        if not target.visible:
            raise ControlValidationError("target_hidden", "The target window is not visible")
        if target.minimized:
            raise ControlValidationError("target_minimized", "The target window is minimized")
        if not target.privilege_supported:
            raise ControlValidationError(
                "unsupported_privilege", "The target cannot be safely controlled at this privilege level"
            )
        if require_foreground and not target.foreground:
            raise ControlValidationError(
                "target_not_foreground", "Focus the authorized window before approving input"
            )


class WindowFrameCapture:
    def capture_png(self, target: WindowIdentity, max_edge: int = 1600) -> bytes:
        with physical_coordinates():
            resolver = VisibleWindowResolver()
            resolver.revalidate(target, require_foreground=False, require_same_bounds=True)
            result = self._capture_physical(target, max_edge)
            resolver.revalidate(target, require_foreground=False, require_same_bounds=True)
            return result

    def _capture_physical(self, target: WindowIdentity, max_edge: int) -> bytes:
        try:
            import win32con
            import win32gui
            import win32ui
        except ImportError as exc:
            raise ControlValidationError(
                "capture_backend_unavailable", "Window capture requires pywin32 and Pillow"
            ) from exc

        hwnd = target.hwnd
        window_rect = win32gui.GetWindowRect(hwnd)
        width = window_rect[2] - window_rect[0]
        height = window_rect[3] - window_rect[1]
        if width <= 0 or height <= 0:
            raise ControlValidationError("capture_failed", "The target window has invalid bounds")
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bitmap)
        try:
            printer = ctypes.WinDLL('user32', use_last_error=True).PrintWindow
            printer.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
            printer.restype = wintypes.BOOL
            result = printer(hwnd, save_dc.GetSafeHdc(), 3)
            if result != 1:
                result = printer(hwnd, save_dc.GetSafeHdc(), 0)
            if result != 1:
                raise ControlValidationError("capture_failed", "Windows did not capture the target")
            info = bitmap.GetInfo()
            raw = bitmap.GetBitmapBits(True)
            image = Image.frombuffer(
                "RGB", (info["bmWidth"], info["bmHeight"]), raw, "raw", "BGRX", 0, 1
            )
            offset_x = target.client_bounds.left - window_rect[0]
            offset_y = target.client_bounds.top - window_rect[1]
            if (offset_x < 0 or offset_y < 0
                    or offset_x + target.client_bounds.width > width
                    or offset_y + target.client_bounds.height > height):
                raise ControlValidationError("target_bounds_changed", "Client bounds no longer match capture")
            image = image.crop(
                (
                    offset_x,
                    offset_y,
                    offset_x + target.client_bounds.width,
                    offset_y + target.client_bounds.height,
                )
            )
            if max(image.size) > max_edge:
                image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()
        finally:
            win32gui.DeleteObject(bitmap.GetHandle())
            save_dc.DeleteDC()
            mfc_dc.DeleteDC()
            win32gui.ReleaseDC(hwnd, hwnd_dc)
