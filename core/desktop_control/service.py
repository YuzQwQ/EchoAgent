from __future__ import annotations

import copy
import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from config import config
from core.desktop_control.grounding import VisualGroundingService, compute_frame_change
from core.desktop_control.input import (
    CancellationToken,
    DesktopInputAdapter,
    WindowsDesktopInputAdapter,
    canonicalize_action_types,
    canonicalize_buttons,
    canonicalize_keys,
    validate_action_burst,
)
from core.desktop_control.models import (
    ActionBurst,
    ActionType,
    ControlValidationError,
    VisualActionDecision,
    WindowIdentity,
)
from core.desktop_control.windows import VisibleWindowResolver, WindowFrameCapture


@dataclass(frozen=True)
class FrozenVisualProposal:
    proposal_id: str
    owner_id: str
    target: WindowIdentity
    objective: str
    decision: VisualActionDecision
    allowed_actions: frozenset[ActionType]
    allowed_keys: frozenset[str]
    allowed_buttons: frozenset[str]
    before_frame: bytes
    before_frame_hash: str
    created_at: float
    expires_at: float


class ProposalStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._items: dict[str, FrozenVisualProposal] = {}
        self._consumed: set[str] = set()
        self._lock = threading.RLock()

    def add(self, proposal: FrozenVisualProposal):
        with self._lock:
            now = self.clock()
            expired = [
                proposal_id
                for proposal_id, item in self._items.items()
                if now >= item.expires_at
            ]
            for proposal_id in expired:
                self._items.pop(proposal_id, None)
            while len(self._items) >= config.VISUAL_CONTROL_MAX_PENDING_PROPOSALS:
                oldest_id = min(
                    self._items,
                    key=lambda proposal_id: self._items[proposal_id].created_at,
                )
                self._items.pop(oldest_id, None)
            self._items[proposal.proposal_id] = proposal

    def get(self, proposal_id: str, owner_id: str) -> FrozenVisualProposal:
        with self._lock:
            if proposal_id in self._consumed:
                raise ControlValidationError("proposal_replayed", "This proposal was already used")
            proposal = self._items.get(proposal_id)
            if proposal is None:
                raise ControlValidationError("proposal_not_found", "The visual proposal does not exist")
            if proposal.owner_id != owner_id:
                raise ControlValidationError(
                    "proposal_owner_mismatch", "The visual proposal belongs to another connection"
                )
            if self.clock() >= proposal.expires_at:
                self._items.pop(proposal_id, None)
                raise ControlValidationError("proposal_expired", "The visual proposal expired")
            return proposal

    def consume(self, proposal_id: str, owner_id: str) -> FrozenVisualProposal:
        with self._lock:
            proposal = self.get(proposal_id, owner_id)
            self._items.pop(proposal_id, None)
            self._consumed.add(proposal_id)
            if len(self._consumed) > 1000:
                self._consumed.clear()
                self._consumed.add(proposal_id)
            return proposal

    def clear(self):
        with self._lock:
            self._items.clear()
            self._consumed.clear()


class VisualWindowControlService:
    def __init__(
        self,
        *,
        resolver: VisibleWindowResolver,
        capture,
        grounding,
        input_adapter: DesktopInputAdapter,
        proposal_store: Optional[ProposalStore] = None,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.resolver = resolver
        self.capture = capture
        self.grounding = grounding
        self.input_adapter = input_adapter
        self.proposals = proposal_store or ProposalStore()
        self.sleeper = sleeper
        self.clock = clock
        self.cancellation = CancellationToken()

    @classmethod
    def create_default(cls, vision_service):
        return cls(
            resolver=VisibleWindowResolver(),
            capture=WindowFrameCapture(),
            grounding=VisualGroundingService(vision_service),
            input_adapter=WindowsDesktopInputAdapter(),
        )

    def shutdown(self):
        self.cancellation.cancel()
        self.input_adapter.release_all()
        self.proposals.clear()

    def _assert_enabled(self):
        if config.VISUAL_CONTROL_KILL_SWITCH:
            raise ControlValidationError(
                "visual_control_killed", "Visual window control is disabled by the global kill switch"
            )
        if not config.VISUAL_CONTROL_SINGLE_STEP_ENABLED:
            raise ControlValidationError(
                "visual_control_disabled", "Single-step visual window control is disabled"
            )

    def _context(self, execution_context: Optional[dict]) -> tuple[str, Optional[Callable]]:
        context = execution_context or {}
        owner_id = str(context.get("owner_id") or "").strip()
        if not owner_id:
            raise ControlValidationError(
                "owner_required", "Visual window control requires a foreground chat owner"
            )
        return owner_id, context.get("emit_trace")

    def _trace(self, emit_trace, event: str, message: str, level: str = "info", **fields):
        if emit_trace:
            emit_trace(event, level=level, message=message, **fields)

    def propose(
        self,
        *,
        window_title: str,
        objective: str,
        allowed_actions=None,
        allowed_keys=None,
        allowed_buttons=None,
        execution_context: Optional[dict] = None,
    ) -> dict:
        started = time.monotonic()
        self._assert_enabled()
        owner_id, emit = self._context(execution_context)
        objective = str(objective or "").strip()
        if not objective:
            raise ControlValidationError("missing_objective", "objective is required")
        if len(objective) > config.VISUAL_CONTROL_MAX_OBJECTIVE_CHARS:
            raise ControlValidationError("objective_too_long", "objective exceeds the configured limit")
        if allowed_actions is None:
            raise ControlValidationError("missing_action_scope", "An explicit action allowlist is required")
        action_scope = canonicalize_action_types(allowed_actions)
        keyboard = action_scope.intersection({ActionType.KEY_PRESS, ActionType.KEY_HOLD})
        if keyboard and allowed_keys is None:
            raise ControlValidationError("missing_key_scope", "Keyboard actions require an explicit key allowlist")
        if ActionType.CLICK in action_scope and allowed_buttons is None:
            raise ControlValidationError("missing_button_scope", "Click actions require an explicit mouse-button allowlist")
        key_scope = canonicalize_keys(allowed_keys) if keyboard else frozenset()
        if len(key_scope) > config.VISUAL_CONTROL_LEASE_MAX_KEYS:
            raise ControlValidationError("key_scope_too_large", "The key allowlist exceeds the displayable maximum")
        button_scope = canonicalize_buttons(allowed_buttons) if ActionType.CLICK in action_scope else frozenset()
        target = self.resolver.resolve(window_title)
        target = self.resolver.revalidate(target, require_foreground=False)
        self._trace(
            emit,
            "visual_control_capture",
            "Capturing authorized visible window for one action proposal",
            target=target.title,
            target_ref=target.identity_ref,
        )
        before = self.capture.capture_png(target, config.VISUAL_CONTROL_MAX_FRAME_EDGE)
        decision = self.grounding.propose(
            before,
            objective=objective,
            allowed_actions=action_scope,
            allowed_keys=key_scope,
            allowed_buttons=button_scope,
            recent_context=[],
        )
        if decision.action_burst is None:
            self._trace(
                emit,
                "visual_action_rejected",
                decision.pause_reason or "Vision chose not to act",
                level="warning",
                target=target.title,
                confidence=decision.confidence,
                scene_summary=decision.scene_summary,
                error_type="no_action",
            )
            return {
                "ok": True,
                "tool": "propose_window_action",
                "action": "propose",
                "status": "no_action",
                "target": target.title,
                "scene_summary": decision.scene_summary,
                "confidence": decision.confidence,
                "message": decision.pause_reason or "Vision chose not to act",
            }
        proposal_id = secrets.token_urlsafe(18)
        now = self.proposals.clock()
        proposal = FrozenVisualProposal(
            proposal_id=proposal_id,
            owner_id=owner_id,
            target=target,
            objective=objective,
            decision=decision,
            allowed_actions=action_scope,
            allowed_keys=key_scope,
            allowed_buttons=button_scope,
            before_frame=bytes(before),
            before_frame_hash=hashlib.sha256(before).hexdigest()[:16],
            created_at=now,
            expires_at=now + config.VISUAL_CONTROL_PROPOSAL_TTL_SECONDS,
        )
        self.proposals.add(proposal)
        elapsed = int((time.monotonic() - started) * 1000)
        self._trace(
            emit,
            "visual_action_proposed",
            "A frozen single-step action is ready for confirmation",
            target=target.title,
            target_ref=target.identity_ref,
            proposal_id=proposal_id,
            actions=[item.safe_summary() for item in decision.action_burst.actions],
            confidence=decision.confidence,
            scene_summary=decision.scene_summary,
            expected_change=decision.expected_change,
            elapsed_ms=elapsed,
        )
        return {
            "ok": True,
            "tool": "propose_window_action",
            "action": "propose",
            "status": "confirmation_required",
            "proposal_id": proposal_id,
            "next_tool": "execute_window_action",
            "target": target.title,
            "scene_summary": decision.scene_summary,
            "action_preview": [item.safe_summary() for item in decision.action_burst.actions],
            "expected_change": decision.expected_change,
            "confidence": decision.confidence,
            "expires_in_seconds": config.VISUAL_CONTROL_PROPOSAL_TTL_SECONDS,
            "message": (
                "Call execute_window_action now with this proposal_id. Do not ask the user "
                "for confirmation in assistant text; the system confirmation dialog handles it."
            ),
        }

    def confirmation_preview(self, proposal_id: str, owner_id: str) -> dict:
        self._assert_enabled()
        proposal = self.proposals.get(str(proposal_id or ""), str(owner_id or ""))
        burst = proposal.decision.action_burst
        if burst is None:
            raise ControlValidationError("proposal_has_no_action", "The proposal contains no action")
        return {
            "target": proposal.target.title,
            "message": (
                "Echo requests permission to execute this frozen visual action once. "
                "After approval, Echo will activate the frozen target window automatically."
            ),
            "proposal_id": proposal.proposal_id,
            "action_preview": [item.safe_summary() for item in burst.actions],
            "expected_change": proposal.decision.expected_change,
            "confidence": proposal.decision.confidence,
        }

    def _activate_foreground(self, proposal: FrozenVisualProposal, emit) -> WindowIdentity:
        target = self.resolver.revalidate(
            proposal.target, require_foreground=False, require_same_bounds=True
        )
        if target.foreground:
            return target
        self._trace(
            emit,
            "visual_control_activating_target",
            "Activating the confirmed frozen target window",
            target=target.title,
            target_ref=target.identity_ref,
        )
        if not self.resolver.activate(proposal.target):
            raise ControlValidationError(
                "target_activation_failed", "Windows did not accept target activation"
            )
        deadline = self.clock() + config.VISUAL_CONTROL_ACTIVATION_TIMEOUT_MS / 1000.0
        while self.clock() <= deadline:
            target = self.resolver.revalidate(
                proposal.target, require_foreground=False, require_same_bounds=True
            )
            if target.foreground:
                return target
            if self.cancellation.cancelled:
                raise ControlValidationError("cancelled", "Visual action was cancelled")
            remaining = max(0.0, deadline - self.clock())
            if remaining == 0:
                break
            self.sleeper(min(0.05, remaining))
        raise ControlValidationError(
            "target_activation_failed",
            "The frozen target did not become foreground after approval",
        )

    def execute(self, *, proposal_id: str, execution_context: Optional[dict] = None) -> dict:
        started = time.monotonic()
        self._assert_enabled()
        owner_id, emit = self._context(execution_context)
        proposal = self.proposals.get(str(proposal_id or ""), owner_id)
        burst = proposal.decision.action_burst
        if burst is None:
            raise ControlValidationError("proposal_has_no_action", "The proposal contains no action")
        target = self._activate_foreground(proposal, emit)
        validate_action_burst(
            burst,
            allowed_actions=proposal.allowed_actions,
            allowed_keys=proposal.allowed_keys,
            allowed_buttons=proposal.allowed_buttons,
        )
        self._assert_enabled()
        proposal = self.proposals.consume(proposal.proposal_id, owner_id)
        target = self.resolver.revalidate(
            proposal.target, require_foreground=True, require_same_bounds=True
        )
        execution_before = self.capture.capture_png(
            target, config.VISUAL_CONTROL_MAX_FRAME_EDGE
        )
        self._trace(
            emit,
            "visual_action_execution",
            "Executing the confirmed frozen action once",
            target=target.title,
            target_ref=target.identity_ref,
            proposal_id=proposal.proposal_id,
            actions=[item.safe_summary() for item in burst.actions],
        )
        input_result = self.input_adapter.execute(
            burst,
            target,
            owner_id=owner_id,
            cancellation=self.cancellation,
        )
        if not input_result.ok:
            self._trace(
                emit,
                "visual_action_error",
                input_result.message,
                level="error",
                proposal_id=proposal.proposal_id,
                target=target.title,
                error_type=input_result.error_type,
                actions_completed=input_result.actions_completed,
                elapsed_ms=input_result.elapsed_ms,
            )
            return {
                "ok": False,
                "tool": "execute_window_action",
                "action": "execute",
                "proposal_id": proposal.proposal_id,
                "target": target.title,
                "error_type": input_result.error_type,
                "message": input_result.message,
                "actions_completed": input_result.actions_completed,
            }
        try:
            self.sleeper(config.VISUAL_CONTROL_SETTLE_MS / 1000.0)
            post_target = self.resolver.revalidate(
                proposal.target, require_foreground=True, require_same_bounds=True
            )
            after = self.capture.capture_png(post_target, config.VISUAL_CONTROL_MAX_FRAME_EDGE)
            frame_change = compute_frame_change(execution_before, after)
            minimum_change = config.VISUAL_CONTROL_MIN_FRAME_CHANGE_BPS / 10000.0
            if frame_change.changed_ratio < minimum_change:
                self._trace(
                    emit,
                    "visual_action_effect_not_observed",
                    "Input was dispatched, but no measurable window effect was observed",
                    level="warning",
                    proposal_id=proposal.proposal_id,
                    target=target.title,
                    input_dispatched=True,
                    actions_completed=input_result.actions_completed,
                    changed_ratio=round(frame_change.changed_ratio, 5),
                    minimum_changed_ratio=minimum_change,
                    error_type="effect_not_observed",
                )
                return {
                    "ok": False,
                    "tool": "execute_window_action",
                    "action": "execute",
                    "status": "effect_not_observed",
                    "proposal_id": proposal.proposal_id,
                    "target": target.title,
                    "actions_completed": input_result.actions_completed,
                    "input_dispatched": True,
                    "frame_change": frame_change.model_dump(mode="json"),
                    "error_type": "effect_not_observed",
                    "message": (
                        "Input was dispatched, but no observable window change met the "
                        "verification threshold. Do not claim the application action succeeded."
                    ),
                }
            outcome = self.grounding.verify(
                execution_before,
                after,
                expected_change=proposal.decision.expected_change,
                frame_change=frame_change,
            )
        except ControlValidationError as exc:
            self._trace(
                emit,
                "visual_action_error",
                str(exc),
                level="error",
                proposal_id=proposal.proposal_id,
                target=target.title,
                input_executed=True,
                error_type=exc.error_type,
            )
            return {
                "ok": False,
                "tool": "execute_window_action",
                "action": "execute",
                "proposal_id": proposal.proposal_id,
                "target": target.title,
                "actions_completed": input_result.actions_completed,
                "input_dispatched": bool(input_result.actions_completed),
                "error_type": exc.error_type,
                "message": f"Input was dispatched, but post-action verification failed: {exc}",
            }
        elapsed = int((time.monotonic() - started) * 1000)
        level = "info" if outcome.success else "warning"
        self._trace(
            emit,
            "visual_action_verified",
            outcome.summary,
            level=level,
            proposal_id=proposal.proposal_id,
            target=target.title,
            success=outcome.success,
            confidence=outcome.confidence,
            expected_change_observed=outcome.expected_change_observed,
            changed_ratio=round(frame_change.changed_ratio, 5),
            mean_difference=round(frame_change.mean_difference, 3),
            elapsed_ms=elapsed,
            failure_reason=outcome.failure_reason,
        )
        return {
            "ok": outcome.success,
            "tool": "execute_window_action",
            "action": "execute",
            "status": "verified" if outcome.success else "verification_failed",
            "proposal_id": proposal.proposal_id,
            "target": target.title,
            "actions_completed": input_result.actions_completed,
            "input_dispatched": bool(input_result.actions_completed),
            "verification": outcome.model_dump(mode="json"),
            "frame_change": frame_change.model_dump(mode="json"),
            "error_type": None if outcome.success else "verification_failed",
            "message": outcome.summary,
        }
