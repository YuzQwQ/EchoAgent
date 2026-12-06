from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from core.desktop_control.settings import control_settings
from core.desktop_control.input import (
    canonicalize_action_types,
    canonicalize_buttons,
    canonicalize_keys,
    validate_action_burst,
)
from core.desktop_control.models import (
    ActionBurst,
    ActionType,
    ControlValidationError,
    WindowIdentity,
)
from core.runtime_mode import RuntimeMode


class LeaseState(str, Enum):
    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"
    EXHAUSTED = "exhausted"


@dataclass(frozen=True)
class ControlLeaseScope:
    owner_id: str
    target: WindowIdentity
    runtime_mode: RuntimeMode
    allowed_actions: frozenset[ActionType]
    allowed_keys: frozenset[str]
    allowed_buttons: frozenset[str]
    duration_seconds: int
    max_actions: int
    max_cycles: int
    cadence_ms: int

    @classmethod
    def build(
        cls,
        *,
        owner_id: str,
        target: WindowIdentity,
        runtime_mode: RuntimeMode | str = RuntimeMode.CHAT,
        allowed_actions=None,
        allowed_keys=None,
        allowed_buttons=None,
        duration_seconds: int,
        max_actions: int,
        max_cycles: int,
        cadence_ms: int,
        settings=None,
    ) -> "ControlLeaseScope":
        config = control_settings(settings)
        owner = str(owner_id or "").strip()
        if not owner:
            raise ControlValidationError("owner_required", "A control lease requires an owner")
        mode = runtime_mode if isinstance(runtime_mode, RuntimeMode) else RuntimeMode(runtime_mode)
        if mode != RuntimeMode.CHAT:
            raise ControlValidationError(
                "runtime_mode_denied", "Visual control leases are available only in chat mode"
            )
        if allowed_actions is None:
            raise ControlValidationError(
                "missing_action_scope", "A control lease requires an explicit action allowlist"
            )
        duration = _bounded_positive(
            "duration_seconds",
            duration_seconds,
            config.VISUAL_CONTROL_LEASE_MAX_DURATION_SECONDS,
        )
        actions = _bounded_positive(
            "max_actions", max_actions, config.VISUAL_CONTROL_LEASE_MAX_ACTIONS
        )
        cycles = _bounded_positive(
            "max_cycles", max_cycles, config.VISUAL_CONTROL_LEASE_MAX_CYCLES
        )
        cadence = _bounded_range(
            "cadence_ms",
            cadence_ms,
            config.VISUAL_CONTROL_SESSION_MIN_CADENCE_MS,
            config.VISUAL_CONTROL_SESSION_MAX_CADENCE_MS,
        )
        action_scope = canonicalize_action_types(allowed_actions)
        keyboard_actions = {ActionType.KEY_PRESS, ActionType.KEY_HOLD}
        if action_scope.intersection(keyboard_actions):
            if allowed_keys is None:
                raise ControlValidationError(
                    "missing_key_scope",
                    "Keyboard actions require an explicit key allowlist",
                )
            key_scope = canonicalize_keys(allowed_keys)
            if len(key_scope) > config.VISUAL_CONTROL_LEASE_MAX_KEYS:
                raise ControlValidationError(
                    "lease_key_scope_too_large",
                    "The key allowlist exceeds the displayable lease maximum",
                )
        else:
            key_scope = frozenset()
        if ActionType.CLICK in action_scope:
            if allowed_buttons is None:
                raise ControlValidationError(
                    "missing_button_scope",
                    "Click actions require an explicit mouse-button allowlist",
                )
            button_scope = canonicalize_buttons(allowed_buttons)
        else:
            button_scope = frozenset()
        return cls(
            owner_id=owner,
            target=target,
            runtime_mode=mode,
            allowed_actions=action_scope,
            allowed_keys=key_scope,
            allowed_buttons=button_scope,
            duration_seconds=duration,
            max_actions=actions,
            max_cycles=cycles,
            cadence_ms=cadence,
        )

    def safe_summary(self) -> dict:
        return {
            "owner_bound": True,
            "target": self.target.title,
            "target_ref": self.target.identity_ref,
            "runtime_mode": self.runtime_mode.value,
            "allowed_actions": sorted(item.value for item in self.allowed_actions),
            "allowed_keys": sorted(self.allowed_keys),
            "allowed_buttons": sorted(self.allowed_buttons),
            "duration_seconds": self.duration_seconds,
            "max_actions": self.max_actions,
            "max_cycles": self.max_cycles,
            "cadence_ms": self.cadence_ms,
        }


@dataclass(frozen=True)
class ControlLeaseRequest:
    request_id: str
    scope: ControlLeaseScope
    objective: str
    visual_skills: tuple["FrozenVisualSkill", ...]
    created_at: float
    expires_at: float

    @property
    def expired(self) -> bool:
        return time.monotonic() >= self.expires_at


@dataclass
class ControlLease:
    lease_id: str
    scope: ControlLeaseScope
    objective: str
    visual_skills: tuple["FrozenVisualSkill", ...]
    granted_at: float
    expires_at: float
    remaining_actions: int
    remaining_cycles: int
    state: LeaseState = LeaseState.ACTIVE
    revoked_reason: Optional[str] = None
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def refresh_state(self, now: float) -> LeaseState:
        with self._lock:
            if self.state != LeaseState.ACTIVE:
                return self.state
            if now >= self.expires_at:
                self.state = LeaseState.EXPIRED
                self.revoked_reason = "lease_expired"
            elif self.remaining_actions <= 0 or self.remaining_cycles <= 0:
                self.state = LeaseState.EXHAUSTED
                self.revoked_reason = "lease_exhausted"
            return self.state

    def revoke(self, reason: str) -> bool:
        with self._lock:
            if self.state != LeaseState.ACTIVE:
                return False
            self.state = LeaseState.REVOKED
            self.revoked_reason = str(reason or "revoked")[:120]
            return True

    def safe_summary(self, now: float) -> dict:
        state = self.refresh_state(now)
        return {
            "lease_id": self.lease_id,
            **self.scope.safe_summary(),
            "state": state.value,
            "remaining_actions": self.remaining_actions,
            "remaining_cycles": self.remaining_cycles,
            "expires_in_seconds": max(0, round(self.expires_at - now, 3)),
            "revoked_reason": self.revoked_reason,
            "visual_skill_count": len(self.visual_skills),
            "visual_skill_ids": [item.id for item in self.visual_skills],
        }


@dataclass(frozen=True)
class FrozenVisualSkill:
    id: str
    title: str
    target_scope: str
    task_cues: tuple[str, ...]
    rules: tuple[str, ...]
    evidence_count: int
    supersedes: Optional[str] = None

    @classmethod
    def from_mapping(cls, value) -> "FrozenVisualSkill":
        return cls(
            id=str(value.get("id") or "")[:80],
            title=str(value.get("title") or "")[:200],
            target_scope=str(value.get("target_scope") or "")[:300],
            task_cues=tuple(str(item) for item in value.get("task_cues", ())),
            rules=tuple(str(item) for item in value.get("rules", ())),
            evidence_count=max(0, int(value.get("evidence_count") or 0)),
            supersedes=(str(value.get("supersedes"))[:80] if value.get("supersedes") else None),
        )

    def grounding_payload(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "target_scope": self.target_scope,
            "task_cues": list(self.task_cues),
            "rules": list(self.rules),
            "evidence_count": self.evidence_count,
            "supersedes": self.supersedes,
        }


@dataclass(frozen=True)
class ControlLeaseMatch:
    allowed: bool
    reason: str
    lease_id: Optional[str]
    owner_id: str
    target_ref: str
    runtime_mode: RuntimeMode
    action_count: int


class ControlLeaseStore:
    MAX_LEASES = 128
    TERMINAL_TTL_SECONDS = 300

    def __init__(self, clock: Callable[[], float] = time.monotonic, *, settings=None):
        self.settings = settings
        self.clock = clock
        self._leases: dict[str, ControlLease] = {}
        self._lock = threading.RLock()

    def _prune_locked(self, now, *, reserve=False):
        terminal = []
        for lease_id, lease in list(self._leases.items()):
            if lease.refresh_state(now) != LeaseState.ACTIVE:
                # Expiry is an upper bound even for early revocations; no new authority
                # can be created by retaining a terminal record for diagnostics.
                if now >= lease.expires_at + self.TERMINAL_TTL_SECONDS:
                    del self._leases[lease_id]
                else:
                    terminal.append(lease_id)
        while terminal and len(self._leases) >= self.MAX_LEASES + (0 if reserve else 1):
            del self._leases[terminal.pop(0)]

    def grant(self, request: ControlLeaseRequest) -> ControlLease:
        now = self.clock()
        if now >= request.expires_at:
            raise ControlValidationError("lease_request_expired", "The lease request expired")
        lease = ControlLease(
            lease_id=secrets.token_urlsafe(18),
            scope=request.scope,
            objective=request.objective,
            visual_skills=request.visual_skills,
            granted_at=now,
            expires_at=now + request.scope.duration_seconds,
            remaining_actions=request.scope.max_actions,
            remaining_cycles=request.scope.max_cycles,
        )
        with self._lock:
            self._prune_locked(now, reserve=True)
            if len(self._leases) >= self.MAX_LEASES:
                raise ControlValidationError("lease_capacity", "Live lease capacity reached")
            self._leases[lease.lease_id] = lease
        return lease

    def get(self, lease_id: str) -> Optional[ControlLease]:
        with self._lock:
            self._prune_locked(self.clock())
            lease = self._leases.get(str(lease_id or ""))
        if lease is not None:
            lease.refresh_state(self.clock())
        return lease

    def authorize(
        self,
        lease_id: str,
        *,
        owner_id: str,
        target: WindowIdentity,
        runtime_mode: RuntimeMode | str,
        burst: ActionBurst,
        consume: bool = False,
    ) -> ControlLeaseMatch:
        mode = runtime_mode if isinstance(runtime_mode, RuntimeMode) else RuntimeMode(runtime_mode)
        lease = self.get(lease_id)
        target_ref = target.identity_ref
        action_count = len(burst.actions)
        if lease is None:
            return ControlLeaseMatch(False, "lease_not_found", None, owner_id, target_ref, mode, action_count)
        state = lease.refresh_state(self.clock())
        if state != LeaseState.ACTIVE:
            return ControlLeaseMatch(False, f"lease_{state.value}", lease.lease_id, owner_id, target_ref, mode, action_count)
        scope = lease.scope
        reason = _scope_mismatch(scope, owner_id, target, mode, burst, settings=self.settings)
        if reason is None and action_count > lease.remaining_actions:
            reason = "lease_action_limit"
        if reason is None and lease.remaining_cycles <= 0:
            reason = "lease_cycle_limit"
        if reason is not None:
            return ControlLeaseMatch(False, reason, lease.lease_id, owner_id, target_ref, mode, action_count)
        if consume:
            with lease._lock:
                if lease.refresh_state(self.clock()) != LeaseState.ACTIVE:
                    return ControlLeaseMatch(False, "lease_not_active", lease.lease_id, owner_id, target_ref, mode, action_count)
                if action_count > lease.remaining_actions:
                    return ControlLeaseMatch(False, "lease_action_limit", lease.lease_id, owner_id, target_ref, mode, action_count)
                if lease.remaining_cycles <= 0:
                    return ControlLeaseMatch(False, "lease_cycle_limit", lease.lease_id, owner_id, target_ref, mode, action_count)
                lease.remaining_actions -= action_count
                lease.remaining_cycles -= 1
        return ControlLeaseMatch(True, "control_lease_match", lease.lease_id, owner_id, target_ref, mode, action_count)

    def revoke(self, lease_id: str, *, owner_id: Optional[str], reason: str) -> bool:
        lease = self.get(lease_id)
        if lease is None:
            return False
        if owner_id is not None and lease.scope.owner_id != owner_id:
            raise ControlValidationError("lease_owner_mismatch", "The lease belongs to another owner")
        return lease.revoke(reason)

    def revoke_owner(self, owner_id: str, reason: str) -> int:
        with self._lock:
            leases = list(self._leases.values())
        return sum(
            1
            for lease in leases
            if lease.scope.owner_id == owner_id and lease.revoke(reason)
        )

    def revoke_all(self, reason: str) -> int:
        with self._lock:
            leases = list(self._leases.values())
        return sum(1 for lease in leases if lease.revoke(reason))


def new_lease_request(
    *,
    scope: ControlLeaseScope,
    objective: str,
    visual_skills=(),
    clock: Callable[[], float] = time.monotonic,
    settings=None,
) -> ControlLeaseRequest:
    config = control_settings(settings)
    cleaned_objective = str(objective or "").strip()
    if not cleaned_objective:
        raise ControlValidationError("missing_objective", "A control lease requires an objective")
    if len(cleaned_objective) > config.VISUAL_CONTROL_MAX_OBJECTIVE_CHARS:
        raise ControlValidationError("objective_too_long", "The objective exceeds the configured limit")
    now = clock()
    frozen_skills = tuple(
        item if isinstance(item, FrozenVisualSkill) else FrozenVisualSkill.from_mapping(item)
        for item in (visual_skills or ())
    )
    return ControlLeaseRequest(
        request_id=secrets.token_urlsafe(18),
        scope=scope,
        objective=cleaned_objective,
        visual_skills=frozen_skills,
        created_at=now,
        expires_at=now + config.VISUAL_CONTROL_LEASE_REQUEST_TTL_SECONDS,
    )


def _bounded_positive(name: str, value, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ControlValidationError("invalid_lease_limit", f"{name} must be a positive integer")
    if value > maximum:
        raise ControlValidationError("lease_limit_exceeded", f"{name} exceeds the server maximum")
    return value


def _bounded_range(name: str, value, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ControlValidationError("invalid_lease_limit", f"{name} must be an integer")
    if value < minimum or value > maximum:
        raise ControlValidationError(
            "lease_limit_exceeded",
            f"{name} must be between {minimum} and {maximum}",
        )
    return value


def _same_target(left: WindowIdentity, right: WindowIdentity) -> bool:
    return (
        left.hwnd == right.hwnd
        and left.process_id == right.process_id
        and left.title == right.title
        and left.client_bounds == right.client_bounds
        and left.dpi == right.dpi
        and left.dpi_scale == right.dpi_scale
    )


def _scope_mismatch(
    scope: ControlLeaseScope,
    owner_id: str,
    target: WindowIdentity,
    runtime_mode: RuntimeMode,
    burst: ActionBurst,
    *, settings=None,
) -> Optional[str]:
    if scope.owner_id != str(owner_id or ""):
        return "lease_owner_mismatch"
    if scope.runtime_mode != runtime_mode or runtime_mode != RuntimeMode.CHAT:
        return "lease_runtime_mismatch"
    if not _same_target(scope.target, target):
        return "lease_target_mismatch"
    try:
        validate_action_burst(
            burst,
            allowed_actions=scope.allowed_actions,
            allowed_keys=scope.allowed_keys,
            allowed_buttons=scope.allowed_buttons,
            settings=settings,
        )
    except ControlValidationError as exc:
        return f"lease_scope_{exc.error_type}"
    return None
