from dataclasses import dataclass
from typing import Any, Dict, Optional

from core.desktop_control.leases import ControlLeaseMatch
from core.tools.base import BaseTool, RuntimeMode


@dataclass(frozen=True)
class CapabilityPolicyDecision:
    allowed: bool
    requires_confirmation: bool
    reason: str
    runtime_mode: RuntimeMode
    mode_declared: bool
    policy_mode: str
    lease_id: Optional[str] = None

    def to_trace_fields(self, tool: BaseTool) -> Dict[str, Any]:
        metadata = tool.metadata
        return {
            "tool": tool.name,
            "allowed": self.allowed,
            "requires_confirmation": self.requires_confirmation,
            "reason": self.reason,
            "runtime_mode": self.runtime_mode.value,
            "mode_declared": self.mode_declared,
            "policy_mode": self.policy_mode,
            "toolset": metadata.toolset.value,
            "risk_level": metadata.risk_level.value,
            "access": sorted(item.value for item in metadata.access),
            "allowed_modes": sorted(item.value for item in metadata.allowed_modes),
            "lease_id": self.lease_id,
        }


class CompatibilityToolPolicy:
    """Phase-one audit policy: classify registered calls without blocking them."""

    def evaluate(
        self,
        tool: BaseTool,
        runtime_mode: RuntimeMode | str = RuntimeMode.CHAT,
        control_lease_match: Optional[ControlLeaseMatch] = None,
    ) -> CapabilityPolicyDecision:
        mode = runtime_mode if isinstance(runtime_mode, RuntimeMode) else RuntimeMode(runtime_mode)
        mode_declared = mode in tool.metadata.allowed_modes
        protected_desktop_input = (
            tool.name == "execute_window_action"
            or (
                tool.metadata.risk_level.value == "high"
                and any(item.value == "control" for item in tool.metadata.access)
            )
        )
        if protected_desktop_input:
            return CapabilityPolicyDecision(
                allowed=False,
                requires_confirmation=mode_declared and tool.metadata.requires_confirmation,
                reason=(
                    "confirmation_required"
                    if mode_declared and tool.metadata.requires_confirmation
                    else "runtime_mode_denied"
                ),
                runtime_mode=mode,
                mode_declared=mode_declared,
                policy_mode="compatibility",
            )
        reason = "compatibility_mode" if mode_declared else "compatibility_mode_undeclared_runtime"
        return CapabilityPolicyDecision(
            allowed=True,
            requires_confirmation=tool.metadata.requires_confirmation,
            reason=reason,
            runtime_mode=mode,
            mode_declared=mode_declared,
            policy_mode="compatibility",
        )


class EnforcingToolPolicy:
    """Enforce declared runtime modes and explicit confirmation intent."""

    def evaluate(
        self,
        tool: BaseTool,
        runtime_mode: RuntimeMode | str = RuntimeMode.CHAT,
        control_lease_match: Optional[ControlLeaseMatch] = None,
    ) -> CapabilityPolicyDecision:
        mode = runtime_mode if isinstance(runtime_mode, RuntimeMode) else RuntimeMode(runtime_mode)
        mode_declared = mode in tool.metadata.allowed_modes
        if not mode_declared:
            return CapabilityPolicyDecision(
                allowed=False,
                requires_confirmation=False,
                reason="runtime_mode_denied",
                runtime_mode=mode,
                mode_declared=False,
                policy_mode="enforce",
            )
        if tool.metadata.requires_confirmation:
            if (
                control_lease_match is not None
                and control_lease_match.allowed
                and control_lease_match.runtime_mode == mode
                and tool.metadata.risk_level.value == "high"
                and any(item.value == "control" for item in tool.metadata.access)
            ):
                return CapabilityPolicyDecision(
                    allowed=True,
                    requires_confirmation=False,
                    reason="control_lease_match",
                    runtime_mode=mode,
                    mode_declared=True,
                    policy_mode="enforce",
                    lease_id=control_lease_match.lease_id,
                )
            return CapabilityPolicyDecision(
                allowed=False,
                requires_confirmation=True,
                reason="confirmation_required",
                runtime_mode=mode,
                mode_declared=True,
                policy_mode="enforce",
            )
        return CapabilityPolicyDecision(
            allowed=True,
            requires_confirmation=False,
            reason="allowed",
            runtime_mode=mode,
            mode_declared=True,
            policy_mode="enforce",
        )


def build_tool_policy(mode: str):
    if str(mode).strip().lower() == "compatibility":
        return CompatibilityToolPolicy()
    return EnforcingToolPolicy()
