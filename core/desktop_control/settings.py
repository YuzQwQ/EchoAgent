"""Explicit limits for isolated callers; application defaults remain live config."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ControlSettings:
    VISUAL_CONTROL_KILL_SWITCH: bool = True
    VISUAL_CONTROL_MAX_ACTIONS_PER_BURST: int = 1
    VISUAL_CONTROL_MAX_BURST_DURATION_MS: int = 100
    VISUAL_CONTROL_MAX_KEY_HOLD_MS: int = 50
    VISUAL_CONTROL_MAX_CLICK_COUNT: int = 1
    VISUAL_CONTROL_MAX_SCROLL_DISTANCE: int = 1
    VISUAL_CONTROL_LEASE_MAX_DURATION_SECONDS: int = 120
    VISUAL_CONTROL_LEASE_MAX_ACTIONS: int = 20
    VISUAL_CONTROL_LEASE_MAX_CYCLES: int = 20
    VISUAL_CONTROL_SESSION_MIN_CADENCE_MS: int = 500
    VISUAL_CONTROL_SESSION_MAX_CADENCE_MS: int = 3000
    VISUAL_CONTROL_LEASE_MAX_KEYS: int = 0
    VISUAL_CONTROL_MAX_OBJECTIVE_CHARS: int = 500
    VISUAL_CONTROL_LEASE_REQUEST_TTL_SECONDS: int = 30


def control_settings(explicit=None):
    if explicit is not None:
        return explicit
    from config import config
    return config
