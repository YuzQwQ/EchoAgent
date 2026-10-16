from __future__ import annotations

import json

from config import config
from core.desktop_control.models import ControlValidationError
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    Toolset,
    build_tool_metadata,
)


def _result(payload):
    return json.dumps(payload, ensure_ascii=False)


class _SessionTool(BaseTool):
    accepts_execution_context = True
    always_exposed = True
    exclude_from_search = True

    def __init__(self, name, description, manager, risk=RiskLevel.MEDIUM, confirmation=False):
        self.manager = manager
        super().__init__(
            name,
            description,
            build_tool_metadata(
                Toolset.WINDOWS,
                risk,
                AccessCategory.CONTROL,
                allowed_modes=(RuntimeMode.CHAT,),
                requires_confirmation=confirmation,
            ),
        )

    def _context(self, execution_context):
        context = execution_context or {}
        owner_id = str(context.get("owner_id") or "").strip()
        if not owner_id:
            raise ControlValidationError("owner_required", "Visual control requires a chat owner")
        return owner_id, context.get("emit_control_event")

    def _execute_safely(self, callback):
        try:
            return _result(callback())
        except ControlValidationError as exc:
            return _result(
                {
                    "ok": False,
                    "tool": self.name,
                    "action": self.name,
                    "error_type": exc.error_type,
                    "message": str(exc),
                }
            )


class StartVisualControlSessionTool(_SessionTool):
    confirmation_event_type = "control_lease_confirmation_required"

    def __init__(self, manager):
        super().__init__(
            "start_visual_control_session",
            "Request an explicit bounded lease and start one slow sequential visual-control session for an exact visible window. This is never available to background or observer runtimes.",
            manager,
            risk=RiskLevel.HIGH,
            confirmation=True,
        )

    def to_dict(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "window_title": {"type": "string", "minLength": 1},
                        "objective": {"type": "string", "minLength": 1},
                        "allowed_actions": {
                            "type": "array",
                            "items": {"type": "string", "enum": ["move", "click", "scroll", "key_press", "key_hold"]},
                            "uniqueItems": True,
                        },
                        "allowed_keys": {
                            "type": "array",
                            "items": {"type": "string"},
                            "uniqueItems": True,
                            "maxItems": config.VISUAL_CONTROL_LEASE_MAX_KEYS,
                        },
                        "allowed_buttons": {
                            "type": "array",
                            "items": {"type": "string", "enum": ["left", "right", "middle"]},
                            "uniqueItems": True,
                        },
                        "duration_seconds": {"type": "integer", "minimum": 1},
                        "max_actions": {"type": "integer", "minimum": 1},
                        "max_cycles": {"type": "integer", "minimum": 1},
                        "cadence_ms": {"type": "integer", "minimum": 1},
                    },
                    "required": [
                        "window_title",
                        "objective",
                        "allowed_actions",
                        "allowed_keys",
                        "allowed_buttons",
                    ],
                },
            },
        }

    def prepare_confirmation(self, kwargs, owner_id):
        request = self.manager.prepare_start(owner_id=owner_id, **kwargs)
        summary = request.scope.safe_summary()
        return {
            "frozen_kwargs": {"request_id": request.request_id},
            "preview": {
                "target": request.scope.target.title,
                "lease_request_id": request.request_id,
                "message": "Echo requests a bounded continuous visual-control lease",
                "runtime_mode": request.scope.runtime_mode.value,
                "allowed_actions": summary["allowed_actions"],
                "allowed_keys": summary["allowed_keys"],
                "allowed_buttons": summary["allowed_buttons"],
                "duration_seconds": request.scope.duration_seconds,
                "max_actions": request.scope.max_actions,
                "max_cycles": request.scope.max_cycles,
                "cadence_ms": request.scope.cadence_ms,
                "visual_skill_count": len(request.visual_skills),
                "visual_skill_ids": [item.id for item in request.visual_skills],
                "visual_learning_enabled": bool(
                    config.GOVERNED_LEARNING_ENABLED
                    and config.VISUAL_SKILL_LEARNING_ENABLED
                ),
                "emergency_stop": "Stop revokes the lease before cancelling pending input",
            },
        }

    def execute(self, request_id="", _execution_context=None, **kwargs):
        def run():
            if kwargs:
                raise ControlValidationError("invalid_arguments", "Only request_id is accepted after confirmation")
            owner_id, emitter = self._context(_execution_context)
            payload = self.manager.start(request_id, owner_id=owner_id, emitter=emitter)
            return {"tool": self.name, "action": "start", "message": "Continuous visual control started", **payload}

        return self._execute_safely(run)


class VisualControlStatusTool(_SessionTool):
    def __init__(self, manager):
        super().__init__("visual_control_status", "Read the current owner's bounded visual-control session status.", manager, RiskLevel.LOW)

    def to_dict(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}}

    def execute(self, _execution_context=None, **kwargs):
        def run():
            if kwargs:
                raise ControlValidationError(
                    "invalid_arguments", "visual_control_status accepts no arguments"
                )
            return {
                "tool": self.name,
                "action": "status",
                "message": "Visual control status read",
                **self.manager.status(self._context(_execution_context)[0]),
            }

        return self._execute_safely(run)


class _SessionMutationTool(_SessionTool):
    operation = ""

    def to_dict(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}}

    def execute(self, _execution_context=None, **kwargs):
        def run():
            if kwargs:
                raise ControlValidationError("invalid_arguments", f"{self.name} accepts no arguments")
            owner_id, _ = self._context(_execution_context)
            payload = getattr(self.manager, self.operation)(owner_id)
            return {"tool": self.name, "action": self.operation, "message": f"Visual control {self.operation} requested", **payload}

        return self._execute_safely(run)


class PauseVisualControlTool(_SessionMutationTool):
    operation = "pause"

    def __init__(self, manager):
        super().__init__("pause_visual_control", "Pause the current owner's running visual-control session before the next cycle.", manager)


class ResumeVisualControlTool(_SessionMutationTool):
    operation = "resume"

    def __init__(self, manager):
        super().__init__("resume_visual_control", "Resume the current owner's paused session only while its exact lease and target remain valid.", manager)


class StopVisualControlTool(_SessionMutationTool):
    operation = "stop"

    def __init__(self, manager):
        super().__init__("stop_visual_control", "Immediately revoke and stop the current owner's visual-control session. This command never requires model-side confirmation.", manager, RiskLevel.HIGH)
