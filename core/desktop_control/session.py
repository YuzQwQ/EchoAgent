from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Optional

from config import config
from core.desktop_control.grounding import compute_frame_change
from core.desktop_control.input import CancellationToken, validate_action_burst
from core.desktop_control.leases import (
    ControlLease,
    ControlLeaseRequest,
    ControlLeaseScope,
    ControlLeaseStore,
    LeaseState,
    new_lease_request,
)
from core.desktop_control.models import ControlValidationError, WindowIdentity
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    Toolset,
    build_tool_metadata,
)
from core.tools.policy import EnforcingToolPolicy


class ControlSessionState(str, Enum):
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    COMPLETED = "completed"
    FAILED = "failed"


TERMINAL_STATES = frozenset(
    {ControlSessionState.STOPPED, ControlSessionState.COMPLETED, ControlSessionState.FAILED}
)


@dataclass(frozen=True)
class SessionHistoryEntry:
    cycle: int
    scene_summary: str
    action: tuple[dict, ...]
    expected_change: str
    outcome: str
    success: bool
    error_type: Optional[str] = None

    def safe_summary(self) -> dict:
        return {
            "cycle": self.cycle,
            "scene_summary": self.scene_summary[:300],
            "action": list(self.action),
            "expected_change": self.expected_change[:400],
            "outcome": self.outcome[:300],
            "success": self.success,
            "error_type": self.error_type,
        }


@dataclass
class VisualControlSession:
    session_id: str
    lease: ControlLease
    state: ControlSessionState
    created_at: float
    updated_at: float
    cycle_count: int = 0
    action_count: int = 0
    consecutive_failures: int = 0
    pause_reason: Optional[str] = None
    last_scene_summary: Optional[str] = None
    last_outcome: Optional[str] = None
    history: list[SessionHistoryEntry] = field(default_factory=list)
    cancellation: CancellationToken = field(default_factory=CancellationToken, repr=False)
    emitter: Optional[Callable[[dict], None]] = field(default=None, repr=False)
    thread: Optional[threading.Thread] = field(default=None, repr=False)
    delivery_failures: int = 0


class _LeaseProtectedInputBoundary(BaseTool):
    def __init__(self):
        super().__init__(
            "visual_control_session_input",
            "Internal lease-protected visual session input boundary",
            build_tool_metadata(
                Toolset.WINDOWS,
                RiskLevel.HIGH,
                AccessCategory.CONTROL,
                requires_confirmation=True,
            ),
        )

    def execute(self, **kwargs):
        raise RuntimeError("The internal policy boundary is not model executable")


class VisualWindowControlManager:
    MAX_PENDING_REQUESTS = 128

    def __init__(
        self,
        *,
        resolver,
        capture,
        grounding,
        input_adapter,
        policy,
        lease_store: Optional[ControlLeaseStore] = None,
        learning_store_factory=None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        self.resolver = resolver
        self.capture = capture
        self.grounding = grounding
        self.input_adapter = input_adapter
        self.policy = policy
        self.leases = lease_store or ControlLeaseStore(clock)
        self.learning_store_factory = learning_store_factory
        self.clock = clock
        self.sleeper = sleeper
        self._policy_tool = _LeaseProtectedInputBoundary()
        self._pending: dict[str, ControlLeaseRequest] = {}
        self._session: Optional[VisualControlSession] = None
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)

    @classmethod
    def from_single_step_service(cls, service, policy, learning_store_factory=None):
        return cls(
            resolver=service.resolver,
            capture=service.capture,
            grounding=service.grounding,
            input_adapter=service.input_adapter,
            policy=policy,
            learning_store_factory=learning_store_factory,
        )

    def _assert_available(self):
        if config.VISUAL_CONTROL_KILL_SWITCH:
            raise ControlValidationError(
                "visual_control_killed", "Visual control is disabled by the global kill switch"
            )
        if not config.VISUAL_CONTROL_CONTINUOUS_ENABLED:
            raise ControlValidationError(
                "continuous_control_disabled", "Continuous visual control is disabled"
            )
        if (
            not isinstance(self.policy, EnforcingToolPolicy)
            or config.TOOL_POLICY_MODE != "enforce"
        ):
            raise ControlValidationError(
                "lease_policy_disabled",
                "Continuous control requires enforcing capability policy",
            )

    def prepare_start(
        self,
        *,
        owner_id: str,
        window_title: str,
        objective: str,
        allowed_actions=None,
        allowed_keys=None,
        allowed_buttons=None,
        duration_seconds: int = 30,
        max_actions: int = 5,
        max_cycles: int = 5,
        cadence_ms: int = 800,
    ) -> ControlLeaseRequest:
        self._assert_available()
        target = self.resolver.resolve(window_title)
        target = self.resolver.revalidate(
            target, require_foreground=False, require_same_bounds=True
        )
        scope = ControlLeaseScope.build(
            owner_id=owner_id,
            target=target,
            allowed_actions=allowed_actions,
            allowed_keys=allowed_keys,
            allowed_buttons=allowed_buttons,
            duration_seconds=duration_seconds,
            max_actions=max_actions,
            max_cycles=max_cycles,
            cadence_ms=cadence_ms,
        )
        visual_skills = self._select_visual_skills(target.title, objective)
        request = new_lease_request(
            scope=scope,
            objective=objective,
            visual_skills=visual_skills,
            clock=self.clock,
        )
        with self._lock:
            self._prune_pending_locked()
            active = self._session
            if self._session_busy(active):
                raise ControlValidationError(
                    "control_session_busy", "Another visual control session is already active"
                )
            # Retrying after denial creates a new frozen request, never revives the
            # old identifier. Main Agent confirmations are independently single-use.
            self._pending = {key: item for key, item in self._pending.items()
                             if item.scope.owner_id != owner_id}
            if len(self._pending) >= self.MAX_PENDING_REQUESTS:
                raise ControlValidationError("lease_request_capacity", "Pending lease capacity reached")
            self._pending[request.request_id] = request
        return request

    def _select_visual_skills(self, target_title: str, objective: str):
        if (
            not config.GOVERNED_LEARNING_ENABLED
            or not config.VISUAL_SKILL_LEARNING_ENABLED
            or self.learning_store_factory is None
        ):
            return ()
        try:
            return tuple(
                self.learning_store_factory().match_approved_visual_skills(
                    target_title,
                    objective,
                    limit=config.VISUAL_SKILL_MAX_RESULTS,
                    max_chars=config.VISUAL_SKILL_MAX_CONTEXT_CHARS,
                )
            )
        except Exception:
            return ()

    def start(
        self,
        request_id: str,
        *,
        owner_id: str,
        emitter: Optional[Callable[[dict], None]] = None,
    ) -> dict:
        self._assert_available()
        with self._lock:
            self._prune_pending_locked()
            request = self._pending.get(str(request_id or ""))
            if request is None:
                raise ControlValidationError(
                    "lease_request_not_found", "The frozen lease request does not exist"
                )
            if request.scope.owner_id != owner_id:
                raise ControlValidationError(
                    "lease_owner_mismatch", "The lease request belongs to another owner"
                )
            active = self._session
            if self._session_busy(active):
                raise ControlValidationError(
                    "control_session_busy", "Another visual control session is already active"
                )
            current_target = self.resolver.revalidate(
                request.scope.target, require_foreground=False, require_same_bounds=True
            )
            if not _same_window_target(current_target, request.scope.target):
                raise ControlValidationError(
                    "target_identity_changed", "The authorized window identity changed"
                )
            lease = self.leases.grant(request)
            self._pending.pop(request.request_id, None)
            now = self.clock()
            session = VisualControlSession(
                session_id=secrets.token_urlsafe(18),
                lease=lease,
                state=ControlSessionState.RUNNING,
                created_at=now,
                updated_at=now,
                emitter=emitter,
            )
            self._session = session
            thread = threading.Thread(
                target=self._run_session,
                args=(session,),
                name=f"echo-visual-control-{session.session_id[:8]}",
                daemon=True,
            )
            session.thread = thread
            self._emit(session, "control_lease_granted", "Bounded visual control lease granted")
            if config.GOVERNED_LEARNING_ENABLED and config.VISUAL_SKILL_LEARNING_ENABLED:
                self._emit(
                    session,
                    "control_visual_skills_selected",
                    "Approved visual guidance was frozen for this session",
                    visual_skill_count=len(lease.visual_skills),
                    visual_skill_ids=[item.id for item in lease.visual_skills],
                )
            self._emit(session, "control_session_started", "Visual control session started")
            thread.start()
            return self._snapshot_locked(session)

    def status(self, owner_id: str) -> dict:
        with self._lock:
            session = self._require_session_locked(owner_id, allow_terminal=True)
            return self._snapshot_locked(session)

    def pause(self, owner_id: str, reason: str = "paused_by_owner") -> dict:
        with self._condition:
            session = self._require_session_locked(owner_id)
            if session.state != ControlSessionState.RUNNING:
                raise ControlValidationError(
                    "invalid_session_transition", "Only a running session can be paused"
                )
            self._transition_locked(session, ControlSessionState.PAUSED, reason)
            session.cancellation.cancel()
            self.input_adapter.release_all()
            self._emit(session, "control_session_paused", "Visual control session paused", reason=reason)
            return self._snapshot_locked(session)

    def resume(self, owner_id: str) -> dict:
        self._assert_available()
        with self._condition:
            session = self._require_session_locked(owner_id)
            if session.state != ControlSessionState.PAUSED:
                raise ControlValidationError(
                    "invalid_session_transition", "Only a paused session can be resumed"
                )
            if session.lease.refresh_state(self.clock()) != LeaseState.ACTIVE:
                raise ControlValidationError("lease_not_active", "The control lease is no longer active")
            current_target = self.resolver.revalidate(
                session.lease.scope.target,
                require_foreground=False,
                require_same_bounds=True,
            )
            if not _same_window_target(current_target, session.lease.scope.target):
                self.leases.revoke(
                    session.lease.lease_id,
                    owner_id=owner_id,
                    reason="target_identity_changed",
                )
                raise ControlValidationError(
                    "target_identity_changed", "The authorized window identity changed"
                )
            session.cancellation = CancellationToken()
            self._transition_locked(session, ControlSessionState.RUNNING)
            self._condition.notify_all()
            self._emit(session, "control_session_resumed", "Visual control session resumed")
            return self._snapshot_locked(session)

    def stop(self, owner_id: str, reason: str = "stopped_by_owner") -> dict:
        with self._condition:
            session = self._require_session_locked(owner_id, allow_terminal=True)
            if session.state in TERMINAL_STATES:
                return self._snapshot_locked(session)
            self.leases.revoke(session.lease.lease_id, owner_id=owner_id, reason=reason)
            self._transition_locked(session, ControlSessionState.STOPPING, reason)
            session.cancellation.cancel()
            self.input_adapter.release_all()
            self._condition.notify_all()
            self._emit(session, "control_session_stopping", "Visual control session is stopping", reason=reason)
            return self._snapshot_locked(session)

    def stop_owner(self, owner_id: str, reason: str = "owner_disconnected") -> bool:
        with self._lock:
            self._pending = {
                request_id: request
                for request_id, request in self._pending.items()
                if request.scope.owner_id != owner_id
            }
            session = self._session
            if session is None or session.lease.scope.owner_id != owner_id:
                self.leases.revoke_owner(owner_id, reason)
                return False
        self.stop(owner_id, reason)
        return True

    def shutdown(self):
        with self._lock:
            session = self._session
            self._pending.clear()
        if session is not None and session.state not in TERMINAL_STATES:
            self.stop(session.lease.scope.owner_id, "application_shutdown")
        self.leases.revoke_all("application_shutdown")
        self.input_adapter.release_all()

    def _run_session(self, session: VisualControlSession):
        try:
            while True:
                with self._condition:
                    while session.state == ControlSessionState.PAUSED:
                        try:
                            self._assert_available()
                        except ControlValidationError as exc:
                            self._fail_and_revoke(session, exc.error_type, str(exc))
                            break
                        if session.lease.refresh_state(self.clock()) != LeaseState.ACTIVE:
                            self._transition_locked(
                                session, ControlSessionState.FAILED, "lease_not_active"
                            )
                            break
                        self._condition.wait(timeout=0.1)
                    if session.state == ControlSessionState.STOPPING:
                        self._transition_locked(session, ControlSessionState.STOPPED)
                        break
                    if session.state in TERMINAL_STATES:
                        break
                try:
                    should_continue = self._run_cycle(session)
                except ControlValidationError as exc:
                    if exc.error_type in {
                        "visual_control_killed",
                        "continuous_control_disabled",
                        "lease_policy_disabled",
                        "target_closed",
                        "target_identity_changed",
                        "target_bounds_changed",
                        "unsupported_privilege",
                    }:
                        self._fail_and_revoke(session, exc.error_type, str(exc))
                        break
                    self._pause_for_safety(session, exc.error_type, str(exc))
                    continue
                except Exception as exc:
                    with self._lock:
                        self._transition_locked(
                            session, ControlSessionState.FAILED, "session_runtime_error"
                        )
                        session.last_outcome = f"Visual control failed: {str(exc)[:240]}"
                        self._emit(
                            session,
                            "control_session_failed",
                            session.last_outcome,
                            level="error",
                            error_type="session_runtime_error",
                        )
                    break
                if not should_continue:
                    break
                if session.cancellation.wait(session.lease.scope.cadence_ms / 1000.0):
                    continue
        finally:
            session.lease.revoke("session_terminal")
            session.cancellation.cancel()
            try:
                self.input_adapter.release_all()
            except Exception:
                with self._lock:
                    session.state = ControlSessionState.FAILED
                    session.last_outcome = "input_release_failed"
            finally:
                with self._lock:
                    if session.state == ControlSessionState.STOPPING:
                        self._transition_locked(session, ControlSessionState.STOPPED)
                    self._emit(
                        session, "control_session_terminal",
                        f"Visual control session is {session.state.value}", state=session.state.value,
                    )

    def _run_cycle(self, session: VisualControlSession) -> bool:
        with self._lock:
            if self._session is not session or session.cancellation.cancelled:
                raise ControlValidationError("session_not_active", "Session no longer owns input")
        self._assert_available()
        with self._lock:
            cancellation = session.cancellation
            if session.state != ControlSessionState.RUNNING or cancellation.cancelled:
                return True
        lease = session.lease
        if lease.refresh_state(self.clock()) != LeaseState.ACTIVE:
            with self._lock:
                self._transition_locked(session, ControlSessionState.COMPLETED, lease.revoked_reason)
                self._emit(session, "control_session_limit", "Control lease reached its limit", reason=lease.revoked_reason)
            return False
        target = self._activate_target(lease.scope.target, cancellation)
        before = self.capture.capture_png(target, config.VISUAL_CONTROL_MAX_FRAME_EDGE)
        self._emit(session, "control_frame_observed", "Captured a bounded target frame")
        if cancellation.cancelled:
            return False
        recent = [entry.safe_summary() for entry in session.history]
        decision = self.grounding.propose(
            before,
            objective=lease.objective,
            allowed_actions=lease.scope.allowed_actions,
            allowed_keys=lease.scope.allowed_keys,
            allowed_buttons=lease.scope.allowed_buttons,
            recent_context=recent,
            approved_visual_skills=[
                item.grounding_payload() for item in lease.visual_skills
            ],
        )
        # A pause invalidates this frame and decision, even if already resumed.
        if cancellation.cancelled:
            return True
        session.last_scene_summary = decision.scene_summary
        self._emit(
            session,
            "control_action_proposed",
            "Vision produced a bounded session decision",
            scene_summary=decision.scene_summary,
            confidence=decision.confidence,
            actions=(
                [item.safe_summary() for item in decision.action_burst.actions]
                if decision.action_burst
                else []
            ),
        )
        if decision.action_burst is None:
            if cancellation.cancelled:
                return False
            raise ControlValidationError(
                "no_action", decision.pause_reason or "Vision did not select a safe action"
            )
        burst = decision.action_burst
        if cancellation.cancelled:
            return False
        validate_action_burst(
            burst,
            allowed_actions=lease.scope.allowed_actions,
            allowed_keys=lease.scope.allowed_keys,
            allowed_buttons=lease.scope.allowed_buttons,
        )
        match = self.leases.authorize(
            lease.lease_id,
            owner_id=lease.scope.owner_id,
            target=target,
            runtime_mode=RuntimeMode.CHAT,
            burst=burst,
        )
        policy = self.policy.evaluate(
            self._policy_tool,
            runtime_mode=RuntimeMode.CHAT,
            control_lease_match=match,
        )
        if not policy.allowed:
            raise ControlValidationError("lease_policy_denied", policy.reason)
        if cancellation.cancelled:
            return True
        consumed = self.leases.authorize(
            lease.lease_id,
            owner_id=lease.scope.owner_id,
            target=target,
            runtime_mode=RuntimeMode.CHAT,
            burst=burst,
            consume=True,
        )
        if not consumed.allowed:
            raise ControlValidationError("lease_policy_denied", consumed.reason)
        target = self.resolver.revalidate(
            lease.scope.target, require_foreground=True, require_same_bounds=True
        )
        result = self.input_adapter.execute(
            burst,
            target,
            owner_id=lease.scope.owner_id,
            cancellation=cancellation,
        )
        if cancellation.cancelled:
            return True
        if not result.ok:
            raise ControlValidationError(
                result.error_type or "input_failed", result.message
            )
        self._emit(
            session,
            "control_action_executed",
            "Executed one lease-authorized action burst",
            actions_completed=result.actions_completed,
        )
        if cancellation.wait(config.VISUAL_CONTROL_SETTLE_MS / 1000.0):
            return True
        after_target = self.resolver.revalidate(
            lease.scope.target, require_foreground=True, require_same_bounds=True
        )
        after = self.capture.capture_png(after_target, config.VISUAL_CONTROL_MAX_FRAME_EDGE)
        frame_change = compute_frame_change(before, after)
        minimum_change = config.VISUAL_CONTROL_MIN_FRAME_CHANGE_BPS / 10000.0
        if frame_change.changed_ratio < minimum_change:
            return self._record_cycle(
                session,
                decision,
                success=False,
                outcome="Input was dispatched, but no measurable target-window effect was observed",
                error_type="effect_not_observed",
            )
        verification = self.grounding.verify(
            before,
            after,
            expected_change=decision.expected_change,
            frame_change=frame_change,
        )
        return self._record_cycle(
            session,
            decision,
            success=verification.success,
            outcome=verification.summary,
            error_type=None if verification.success else "verification_failed",
        )

    def _record_cycle(self, session, decision, *, success: bool, outcome: str, error_type):
        with self._lock:
            session.cycle_count += 1
            session.action_count += len(decision.action_burst.actions)
            session.updated_at = self.clock()
            session.last_outcome = outcome
            session.consecutive_failures = 0 if success else session.consecutive_failures + 1
            session.history.append(
                SessionHistoryEntry(
                    cycle=session.cycle_count,
                    scene_summary=decision.scene_summary,
                    action=tuple(item.safe_summary() for item in decision.action_burst.actions),
                    expected_change=decision.expected_change,
                    outcome=outcome,
                    success=success,
                    error_type=error_type,
                )
            )
            del session.history[:-config.VISUAL_CONTROL_SESSION_MAX_HISTORY]
            self._emit(
                session,
                "control_action_verified",
                outcome,
                level="info" if success else "warning",
                success=success,
                error_type=error_type,
                cycle=session.cycle_count,
            )
            if session.cancellation.cancelled or session.state in TERMINAL_STATES:
                return False
            if (
                not success
                and session.consecutive_failures
                >= config.VISUAL_CONTROL_SESSION_MAX_CONSECUTIVE_FAILURES
            ):
                self._transition_locked(session, ControlSessionState.PAUSED, error_type)
                self._emit(
                    session,
                    "control_session_paused",
                    "Continuous control paused after repeated failures",
                    level="warning",
                    reason=error_type,
                )
                return True
            if session.lease.refresh_state(self.clock()) != LeaseState.ACTIVE:
                self._transition_locked(
                    session, ControlSessionState.COMPLETED, session.lease.revoked_reason
                )
                self._emit(
                    session,
                    "control_session_completed",
                    "Continuous control reached its approved limit",
                    reason=session.lease.revoked_reason,
                )
                return False
        return True

    def get_cycle_evidence(self, owner_id: str, session_id: str, cycle: int) -> dict:
        if not isinstance(session_id, str) or not session_id.strip():
            raise ControlValidationError("missing_session_id", "A session id is required")
        if isinstance(cycle, bool) or not isinstance(cycle, int) or cycle <= 0:
            raise ControlValidationError(
                "invalid_cycle", "Cycle must be a positive integer"
            )
        with self._lock:
            session = self._require_session_locked(owner_id, allow_terminal=True)
            if session.session_id != session_id.strip():
                raise ControlValidationError(
                    "session_not_found", "The retained visual control session was not found"
                )
            for entry in session.history:
                if entry.cycle == cycle:
                    return {
                        "session_id": session.session_id,
                        "target_scope": session.lease.scope.target.title,
                        **entry.safe_summary(),
                    }
        raise ControlValidationError(
            "cycle_not_found", "The requested visual control cycle is no longer retained"
        )

    def _activate_target(self, frozen: WindowIdentity, cancellation: CancellationToken):
        target = self.resolver.revalidate(
            frozen, require_foreground=False, require_same_bounds=True
        )
        if target.foreground:
            return target
        if not self.resolver.activate(frozen):
            raise ControlValidationError(
                "target_activation_failed", "Windows did not accept target activation"
            )
        deadline = self.clock() + config.VISUAL_CONTROL_ACTIVATION_TIMEOUT_MS / 1000.0
        while self.clock() <= deadline:
            target = self.resolver.revalidate(
                frozen, require_foreground=False, require_same_bounds=True
            )
            if target.foreground:
                return target
            if cancellation.cancelled:
                raise ControlValidationError("cancelled", "Visual control was cancelled")
            self.sleeper(0.05)
        raise ControlValidationError(
            "target_activation_failed", "The authorized target did not become foreground"
        )

    def _pause_for_safety(self, session, reason: str, message: str):
        with self._condition:
            if session.state == ControlSessionState.STOPPING or session.state in TERMINAL_STATES:
                return
            self._transition_locked(session, ControlSessionState.PAUSED, reason)
            session.last_outcome = message[:300]
            self._emit(
                session,
                "control_session_paused",
                message,
                level="warning",
                reason=reason,
            )

    def _fail_and_revoke(self, session, reason: str, message: str):
        with self._condition:
            self.leases.revoke(
                session.lease.lease_id,
                owner_id=session.lease.scope.owner_id,
                reason=reason,
            )
            session.cancellation.cancel()
            self.input_adapter.release_all()
            if session.state not in TERMINAL_STATES:
                self._transition_locked(session, ControlSessionState.FAILED, reason)
            session.last_outcome = message[:300]
            self._emit(
                session,
                "control_session_failed",
                message,
                level="error",
                reason=reason,
            )
            self._condition.notify_all()

    def _transition_locked(self, session, state: ControlSessionState, reason=None):
        allowed = {
            ControlSessionState.RUNNING: {
                ControlSessionState.PAUSED,
                ControlSessionState.STOPPING,
                ControlSessionState.COMPLETED,
                ControlSessionState.FAILED,
            },
            ControlSessionState.PAUSED: {
                ControlSessionState.RUNNING,
                ControlSessionState.STOPPING,
                ControlSessionState.FAILED,
            },
            ControlSessionState.STOPPING: {ControlSessionState.STOPPED},
        }
        if state == session.state:
            return
        if state not in allowed.get(session.state, set()):
            raise ControlValidationError(
                "invalid_session_transition",
                f"Cannot move session from {session.state.value} to {state.value}",
            )
        session.state = state
        session.updated_at = self.clock()
        session.pause_reason = str(reason)[:160] if reason else None

    def _require_session_locked(self, owner_id: str, allow_terminal: bool = False):
        session = self._session
        if session is None:
            raise ControlValidationError("session_not_found", "No visual control session exists")
        if session.lease.scope.owner_id != owner_id:
            raise ControlValidationError("session_owner_mismatch", "The session belongs to another owner")
        if not allow_terminal and session.state in TERMINAL_STATES:
            raise ControlValidationError("session_not_active", "The visual control session is not active")
        return session

    def _snapshot_locked(self, session: VisualControlSession) -> dict:
        return {
            "ok": True,
            "session_id": session.session_id,
            "lease": session.lease.safe_summary(self.clock()),
            "state": session.state.value,
            "target": session.lease.scope.target.title,
            "objective": session.lease.objective,
            "cycle_count": session.cycle_count,
            "action_count": session.action_count,
            "consecutive_failures": session.consecutive_failures,
            "pause_reason": session.pause_reason,
            "last_scene_summary": session.last_scene_summary,
            "last_outcome": session.last_outcome,
            "delivery_failures": session.delivery_failures,
            "history": [item.safe_summary() for item in session.history],
            "visual_skill_count": len(session.lease.visual_skills),
            "visual_skill_ids": [item.id for item in session.lease.visual_skills],
            "visual_learning_enabled": bool(
                config.GOVERNED_LEARNING_ENABLED
                and config.VISUAL_SKILL_LEARNING_ENABLED
            ),
        }

    def _emit(self, session, event: str, message: str, level: str = "info", **fields):
        emitter = session.emitter
        if emitter is None or session.delivery_failures:
            return
        lease = session.lease.safe_summary(self.clock())
        payload = {
            "type": "control_event",
            "event": event,
            "level": level,
            "timestamp": datetime.now(timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "message": str(message)[:500],
            "session_id": session.session_id,
            "lease_id": session.lease.lease_id,
            "state": session.state.value,
            "target": session.lease.scope.target.title,
            "objective": session.lease.objective,
            "cycle_count": session.cycle_count,
            "action_count": session.action_count,
            "remaining_actions": lease["remaining_actions"],
            "remaining_cycles": lease["remaining_cycles"],
            "expires_in_seconds": lease["expires_in_seconds"],
            "allowed_actions": lease["allowed_actions"],
            "allowed_keys": lease["allowed_keys"],
            "allowed_buttons": lease["allowed_buttons"],
            "pause_reason": session.pause_reason,
            "last_scene_summary": session.last_scene_summary,
            "last_outcome": session.last_outcome,
            "visual_skill_count": len(session.lease.visual_skills),
            "visual_skill_ids": [item.id for item in session.lease.visual_skills],
            "visual_learning_enabled": bool(
                config.GOVERNED_LEARNING_ENABLED
                and config.VISUAL_SKILL_LEARNING_ENABLED
            ),
            "history": [item.safe_summary() for item in session.history],
            **fields,
        }
        try:
            emitter(payload)
        except Exception:
            with self._condition:
                session.delivery_failures = min(1000, session.delivery_failures + 1)
                session.last_outcome = "control_event_delivery_failed"
                session.state = ControlSessionState.FAILED
                session.cancellation.cancel()
                session.lease.revoke("control_event_delivery_failed")
                self._condition.notify_all()

    @staticmethod
    def _session_busy(session):
        return session is not None and (
            session.state not in TERMINAL_STATES
            or (session.thread is not None and session.thread.is_alive())
        )

    def _prune_pending_locked(self):
        now = self.clock()
        self._pending = {
            request_id: request
            for request_id, request in self._pending.items()
            if now < request.expires_at
        }


def _same_window_target(left: WindowIdentity, right: WindowIdentity) -> bool:
    return (
        left.hwnd == right.hwnd
        and left.process_id == right.process_id
        and left.title == right.title
        and left.client_bounds == right.client_bounds
        and left.dpi == right.dpi
        and left.dpi_scale == right.dpi_scale
    )
