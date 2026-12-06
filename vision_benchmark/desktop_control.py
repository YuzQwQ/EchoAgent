"""Own-window admission via Echo's lease store and native executor, no dotenv."""
from __future__ import annotations

import hashlib
import os
import secrets
import time
from dataclasses import dataclass

from core.desktop_control.input import CancellationToken
from core.desktop_control.leases import ControlLeaseScope, ControlLeaseStore, new_lease_request
from core.desktop_control.models import ActionBurst, ControlValidationError, InputAction
from core.desktop_control.settings import ControlSettings


SETTINGS = ControlSettings(VISUAL_CONTROL_KILL_SWITCH=False)


@dataclass(frozen=True)
class BoundFrame:
    target: object
    png: bytes
    sha256: str
    frame_ref: str
    lease_id: str
    captured_at: float


class OwnWindowController:
    def __init__(self, window, resolver, capture, adapter, *, clock=time.monotonic):
        self.window, self.resolver, self.capture, self.adapter = window, resolver, capture, adapter
        self.clock = clock
        self.owner = "vision-own-window-" + secrets.token_hex(8)
        self.store = ControlLeaseStore(clock=clock, settings=SETTINGS)
        self.token = CancellationToken()

    def _own(self, target):
        if (target.hwnd != self.window.hwnd or target.process_id != os.getpid()
                or target.title != self.window.title or self.window.cancelled.is_set()):
            raise ControlValidationError("not_owned_test_window", "Only the live owned test window is allowed")
        return target

    def freeze(self):
        target = self._own(self.resolver.backend.snapshot(self.window.hwnd))
        target = self.resolver.revalidate(target, require_foreground=True, require_same_bounds=True)
        png = self.capture.capture_png(target, 1600)
        # Bind the capture to geometry both before and after capture.
        self.resolver.revalidate(target, require_foreground=True, require_same_bounds=True)
        scope = ControlLeaseScope.build(owner_id=self.owner, target=target, allowed_actions=["click"],
            allowed_buttons=["left"], duration_seconds=30, max_actions=1, max_cycles=1, cadence_ms=500,
            settings=SETTINGS)
        request = new_lease_request(scope=scope, objective="Click only the disposable vision test window",
                                    clock=self.clock, settings=SETTINGS)
        lease = self.store.grant(request)
        digest = hashlib.sha256(png).hexdigest()
        return BoundFrame(target, png, digest, "own-window:" + secrets.token_hex(12), lease.lease_id, self.clock())

    def validate(self, frame):
        self._own(frame.target)
        if self.token.cancelled or self.clock() - frame.captured_at > 30:
            raise ControlValidationError("frame_expired_or_cancelled", "The frame is no longer authorized")
        current = self.resolver.revalidate(frame.target, require_foreground=True, require_same_bounds=True)
        self._own(current)
        if hashlib.sha256(self.capture.capture_png(current, 1600)).hexdigest() != frame.sha256:
            raise ControlValidationError("frame_changed", "The test window frame changed")
        return current

    def execute(self, frame, normalized):
        current = self.validate(frame)
        action = InputAction(type="click", x=normalized[0], y=normalized[1], button="left", clicks=1)
        burst = ActionBurst(actions=(action,))
        match = self.store.authorize(frame.lease_id, owner_id=self.owner, target=current,
                                     runtime_mode="chat", burst=burst, consume=True)
        if not match.allowed:
            raise ControlValidationError(match.reason, "Own-window click lease denied")
        return self.adapter.execute(burst, current, owner_id=self.owner, cancellation=self.token)

    def close(self):
        self.token.cancel()
        self.store.revoke_all("benchmark_finished")
        self.adapter.release_all()
