"""Lazy public exports: geometry/input imports do not start business services."""
from importlib import import_module

_EXPORTS = {
    **{name: "input" for name in ("CancellationToken", "DesktopInputAdapter", "FakeDesktopInputAdapter", "WindowsDesktopInputAdapter")},
    **{name: "models" for name in ("ActionBurst", "ActionType", "InputAction", "VerificationOutcome", "VisualActionDecision", "WindowIdentity")},
    "VisualWindowControlService": "service",
}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    value = getattr(import_module(f".{_EXPORTS[name]}", __name__), name)
    globals()[name] = value
    return value
