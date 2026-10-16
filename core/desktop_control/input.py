from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from typing import Iterable, Optional

from config import config
from core.desktop_control.models import (
    ActionBurst,
    ActionType,
    ControlValidationError,
    DesktopInputResult,
    WindowIdentity,
)


SAFE_KEYS = frozenset(
    list("abcdefghijklmnopqrstuvwxyz0123456789")
    + [
        "space",
        "enter",
        "escape",
        "tab",
        "backspace",
        "up",
        "down",
        "left",
        "right",
        "home",
        "end",
        "page_up",
        "page_down",
    ]
)
DENIED_KEYS = frozenset(
    {
        "alt",
        "ctrl",
        "control",
        "shift",
        "win",
        "windows",
        "command",
        "meta",
        "delete",
        "f4",
    }
)
SAFE_BUTTONS = frozenset({"left", "right", "middle"})
PHASE1_ACTIONS = frozenset(
    {
        ActionType.MOVE,
        ActionType.CLICK,
        ActionType.SCROLL,
        ActionType.KEY_PRESS,
        ActionType.KEY_HOLD,
    }
)

_PROCESS_INPUT_LOCK = threading.Lock()


class CancellationToken:
    def __init__(self):
        self._event = threading.Event()

    def cancel(self):
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout_seconds: float) -> bool:
        return self._event.wait(max(0.0, timeout_seconds))


def canonicalize_action_types(values: Optional[Iterable[str]]) -> frozenset[ActionType]:
    if values is None:
        return PHASE1_ACTIONS
    if isinstance(values, (str, bytes)):
        raise ControlValidationError("invalid_allowlist", "allowed_actions must be an array")
    try:
        result = frozenset(ActionType(str(value)) for value in values)
    except ValueError as exc:
        raise ControlValidationError("unknown_action", f"Unknown action type: {exc}") from exc
    if not result or not result.issubset(PHASE1_ACTIONS):
        raise ControlValidationError(
            "disallowed_action", "Only phase-1 canonical input actions are allowed"
        )
    return result


def canonicalize_keys(values: Optional[Iterable[str]]) -> frozenset[str]:
    if values is None:
        return SAFE_KEYS
    if isinstance(values, (str, bytes)):
        raise ControlValidationError("invalid_allowlist", "allowed_keys must be an array")
    result = frozenset(str(value).strip().lower() for value in values)
    if not result or any(not value for value in result):
        raise ControlValidationError("invalid_key", "Allowed keys must not be empty")
    denied = result.intersection(DENIED_KEYS)
    if denied:
        raise ControlValidationError(
            "dangerous_shortcut", f"Denied system-level keys: {', '.join(sorted(denied))}"
        )
    unsupported = result.difference(SAFE_KEYS)
    if unsupported:
        raise ControlValidationError(
            "invalid_key", f"Unsupported keys: {', '.join(sorted(unsupported))}"
        )
    return result


def canonicalize_buttons(values: Optional[Iterable[str]]) -> frozenset[str]:
    if values is None:
        return SAFE_BUTTONS
    if isinstance(values, (str, bytes)):
        raise ControlValidationError("invalid_allowlist", "allowed_buttons must be an array")
    result = frozenset(str(value).strip().lower() for value in values)
    if not result or not result.issubset(SAFE_BUTTONS):
        raise ControlValidationError("invalid_button", "Unsupported mouse button allowlist")
    return result


def validate_action_burst(
    burst: ActionBurst,
    *,
    allowed_actions: Iterable[ActionType] = PHASE1_ACTIONS,
    allowed_keys: Iterable[str] = SAFE_KEYS,
    allowed_buttons: Iterable[str] = SAFE_BUTTONS,
) -> ActionBurst:
    action_scope = frozenset(allowed_actions)
    key_scope = frozenset(str(key).lower() for key in allowed_keys)
    button_scope = frozenset(str(button).lower() for button in allowed_buttons)
    if len(burst.actions) > config.VISUAL_CONTROL_MAX_ACTIONS_PER_BURST:
        raise ControlValidationError("burst_too_large", "The action burst has too many actions")
    if burst.estimated_duration_ms > config.VISUAL_CONTROL_MAX_BURST_DURATION_MS:
        raise ControlValidationError("burst_too_long", "The action burst duration exceeds the limit")
    for action in burst.actions:
        if action.type not in action_scope or action.type == ActionType.TYPE_TEXT:
            raise ControlValidationError(
                "disallowed_action", f"Action {action.type.value} is outside the approved scope"
            )
        if action.type == ActionType.CLICK:
            if action.button not in button_scope:
                raise ControlValidationError("invalid_button", "Mouse button is outside the scope")
            if not 1 <= int(action.clicks or 0) <= config.VISUAL_CONTROL_MAX_CLICK_COUNT:
                raise ControlValidationError("invalid_click_count", "Click count exceeds the limit")
        if action.type == ActionType.SCROLL:
            if abs(int(action.scroll_delta or 0)) > config.VISUAL_CONTROL_MAX_SCROLL_DISTANCE:
                raise ControlValidationError("scroll_too_far", "Scroll distance exceeds the limit")
        if action.type in {ActionType.KEY_PRESS, ActionType.KEY_HOLD}:
            key = str(action.key or "").lower()
            if key in DENIED_KEYS:
                raise ControlValidationError("dangerous_shortcut", "System modifier keys are denied")
            if key not in key_scope or key not in SAFE_KEYS:
                raise ControlValidationError("invalid_key", f"Key {key!r} is outside the scope")
        if action.type == ActionType.KEY_HOLD:
            if int(action.duration_ms or 0) > config.VISUAL_CONTROL_MAX_KEY_HOLD_MS:
                raise ControlValidationError("hold_too_long", "Key hold duration exceeds the limit")
    return burst


class DesktopInputAdapter(ABC):
    accepts_canonical_actions = True

    def __init__(self):
        self._held_keys: set[str] = set()
        self._held_buttons: set[str] = set()

    def execute(
        self,
        burst: ActionBurst,
        target: WindowIdentity,
        *,
        owner_id: str,
        cancellation: Optional[CancellationToken] = None,
    ) -> DesktopInputResult:
        token = cancellation or CancellationToken()
        started = time.monotonic()
        try:
            validate_action_burst(burst)
            if not target.visible or target.minimized or not target.foreground:
                raise ControlValidationError(
                    "target_not_foreground", "Desktop input requires a visible foreground target"
                )
            if not target.privilege_supported:
                raise ControlValidationError(
                    "unsupported_privilege", "The target privilege level is unsupported"
                )
        except ControlValidationError as exc:
            return DesktopInputResult(
                ok=False,
                owner_id=owner_id,
                target_ref=target.identity_ref,
                actions_attempted=len(burst.actions),
                actions_completed=0,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error_type=exc.error_type,
                message=str(exc),
            )
        if not _PROCESS_INPUT_LOCK.acquire(blocking=False):
            return DesktopInputResult(
                ok=False,
                owner_id=owner_id,
                target_ref=target.identity_ref,
                actions_attempted=len(burst.actions),
                actions_completed=0,
                elapsed_ms=0,
                error_type="input_lock_busy",
                message="Another desktop input operation owns the process input lock",
            )
        completed = 0
        error_type = None
        message = "Desktop input burst completed"
        try:
            for action in burst.actions:
                if token.cancelled:
                    error_type = "cancelled"
                    message = "Desktop input burst was cancelled"
                    break
                self._execute_action(action, target, token)
                completed += 1
        except ControlValidationError as exc:
            error_type = exc.error_type
            message = str(exc)
        except Exception as exc:
            error_type = "input_backend_error"
            message = f"Desktop input backend failed: {exc}"
        finally:
            try:
                self.release_all()
            finally:
                _PROCESS_INPUT_LOCK.release()
        elapsed = int((time.monotonic() - started) * 1000)
        return DesktopInputResult(
            ok=error_type is None,
            owner_id=owner_id,
            target_ref=target.identity_ref,
            actions_attempted=len(burst.actions),
            actions_completed=completed,
            elapsed_ms=elapsed,
            cancelled=error_type == "cancelled",
            error_type=error_type,
            message=message,
        )

    @abstractmethod
    def _execute_action(self, action, target: WindowIdentity, token: CancellationToken):
        raise NotImplementedError

    @abstractmethod
    def release_all(self):
        raise NotImplementedError


class FakeDesktopInputAdapter(DesktopInputAdapter):
    def __init__(self, fail_on_action: Optional[int] = None):
        super().__init__()
        self.fail_on_action = fail_on_action
        self.actions: list[dict] = []
        self.release_count = 0

    def _execute_action(self, action, target: WindowIdentity, token: CancellationToken):
        if self.fail_on_action is not None and len(self.actions) == self.fail_on_action:
            raise RuntimeError("fake input failure")
        if action.type == ActionType.KEY_HOLD:
            self._held_keys.add(str(action.key))
            if token.wait((action.duration_ms or 0) / 1000):
                raise ControlValidationError("cancelled", "Desktop input burst was cancelled")
            self._held_keys.discard(str(action.key))
        self.actions.append(action.safe_summary())

    def release_all(self):
        self._held_keys.clear()
        self._held_buttons.clear()
        self.release_count += 1


class WindowsDesktopInputAdapter(DesktopInputAdapter):
    _VK = {
        "space": 0x20,
        "enter": 0x0D,
        "escape": 0x1B,
        "tab": 0x09,
        "backspace": 0x08,
        "left": 0x25,
        "up": 0x26,
        "right": 0x27,
        "down": 0x28,
        "home": 0x24,
        "end": 0x23,
        "page_up": 0x21,
        "page_down": 0x22,
    }

    def __init__(self):
        super().__init__()
        try:
            import win32api
            import win32con
        except ImportError as exc:
            raise ControlValidationError(
                "input_backend_unavailable", "Windows desktop input requires pywin32"
            ) from exc
        self.win32api = win32api
        self.win32con = win32con

    def _vk(self, key: str) -> int:
        normalized = key.lower()
        if normalized in self._VK:
            return self._VK[normalized]
        if len(normalized) == 1 and normalized in SAFE_KEYS:
            return ord(normalized.upper())
        raise ControlValidationError("invalid_key", f"Unsupported key {key!r}")

    def _point(self, action, target: WindowIdentity) -> tuple[int, int]:
        return target.client_bounds.normalized_to_screen(float(action.x), float(action.y))

    def _execute_action(self, action, target: WindowIdentity, token: CancellationToken):
        if action.type == ActionType.MOVE:
            self.win32api.SetCursorPos(self._point(action, target))
            return
        if action.type == ActionType.CLICK:
            self.win32api.SetCursorPos(self._point(action, target))
            flags = {
                "left": (self.win32con.MOUSEEVENTF_LEFTDOWN, self.win32con.MOUSEEVENTF_LEFTUP),
                "right": (self.win32con.MOUSEEVENTF_RIGHTDOWN, self.win32con.MOUSEEVENTF_RIGHTUP),
                "middle": (self.win32con.MOUSEEVENTF_MIDDLEDOWN, self.win32con.MOUSEEVENTF_MIDDLEUP),
            }[action.button]
            for _ in range(int(action.clicks or 1)):
                self._held_buttons.add(str(action.button))
                self.win32api.mouse_event(flags[0], 0, 0, 0, 0)
                self.win32api.mouse_event(flags[1], 0, 0, 0, 0)
                self._held_buttons.discard(str(action.button))
            return
        if action.type == ActionType.SCROLL:
            if action.x is not None:
                self.win32api.SetCursorPos(self._point(action, target))
            self.win32api.mouse_event(
                self.win32con.MOUSEEVENTF_WHEEL,
                0,
                0,
                int(action.scroll_delta or 0) * self.win32con.WHEEL_DELTA,
                0,
            )
            return
        if action.type in {ActionType.KEY_PRESS, ActionType.KEY_HOLD}:
            key = str(action.key)
            vk = self._vk(key)
            self.win32api.keybd_event(vk, 0, 0, 0)
            self._held_keys.add(key)
            if action.type == ActionType.KEY_HOLD:
                if token.wait((action.duration_ms or 0) / 1000):
                    raise ControlValidationError("cancelled", "Desktop input burst was cancelled")
            self.win32api.keybd_event(vk, 0, self.win32con.KEYEVENTF_KEYUP, 0)
            self._held_keys.discard(key)
            return
        raise ControlValidationError("disallowed_action", "Unsupported desktop input action")

    def release_all(self):
        button_up_flags = {
            "left": self.win32con.MOUSEEVENTF_LEFTUP,
            "right": self.win32con.MOUSEEVENTF_RIGHTUP,
            "middle": self.win32con.MOUSEEVENTF_MIDDLEUP,
        }
        for button in list(self._held_buttons):
            try:
                self.win32api.mouse_event(button_up_flags[button], 0, 0, 0, 0)
            finally:
                self._held_buttons.discard(button)
        for key in list(self._held_keys):
            try:
                self.win32api.keybd_event(
                    self._vk(key), 0, self.win32con.KEYEVENTF_KEYUP, 0
                )
            finally:
                self._held_keys.discard(key)


def process_input_lock_for_tests():
    return _PROCESS_INPUT_LOCK
