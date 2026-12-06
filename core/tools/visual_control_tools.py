from __future__ import annotations

import json

from core.desktop_control.models import ControlValidationError
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    Toolset,
    build_tool_metadata,
)


class ProposeWindowActionTool(BaseTool):
    accepts_execution_context = True

    def __init__(self, service):
        self.service = service
        super().__init__(
            "propose_window_action",
            (
                "Capture one explicitly named foreground window and ask the visual model for one "
                "bounded canonical mouse/keyboard action proposal. This tool never emits input. "
                "Supply the smallest explicit allowed_actions; click needs allowed_buttons and keyboard needs allowed_keys. "
                "If status=confirmation_required is returned, immediately call "
                "execute_window_action with its proposal_id; do not ask for confirmation in "
                "assistant text because the system confirmation dialog handles it. "
                "用于视觉窗口单步控制、鼠标点击、键盘操作和慢速游戏测试；本工具已经包含截图与视觉分析，"
                "不要先调用 screenshot_window 或 observe_window。"
            ),
            build_tool_metadata(
                Toolset.WINDOWS,
                RiskLevel.MEDIUM,
                AccessCategory.READ,
                AccessCategory.EXTERNAL,
                allowed_modes=(RuntimeMode.CHAT,),
                discovery_terms=(
                    "visual control",
                    "play game",
                    "window action",
                    "mouse keyboard",
                    "视觉控制",
                    "窗口控制",
                    "鼠标点击",
                    "键盘输入",
                    "玩游戏",
                    "单步操作",
                    "扫雷",
                ),
            ),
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
                            "items": {
                                "type": "string",
                                "enum": ["move", "click", "scroll", "key_press", "key_hold"],
                            },
                            "uniqueItems": True,
                        },
                        "allowed_keys": {
                            "type": "array",
                            "items": {"type": "string"},
                            "uniqueItems": True,
                        },
                        "allowed_buttons": {
                            "type": "array",
                            "items": {"type": "string", "enum": ["left", "right", "middle"]},
                            "uniqueItems": True,
                        },
                    },
                    "required": ["window_title", "objective", "allowed_actions"],
                },
            },
        }

    def execute(self, window_title="", objective="", allowed_actions=None, allowed_keys=None, allowed_buttons=None, _execution_context=None, **kwargs):
        try:
            if kwargs:
                raise ControlValidationError(
                    "invalid_arguments", "Unknown propose_window_action arguments were supplied"
                )
            payload = self.service.propose(
                window_title=window_title,
                objective=objective,
                allowed_actions=allowed_actions,
                allowed_keys=allowed_keys,
                allowed_buttons=allowed_buttons,
                execution_context=_execution_context,
            )
        except ControlValidationError as exc:
            payload = {
                "ok": False,
                "tool": self.name,
                "action": "propose",
                "error_type": exc.error_type,
                "message": str(exc),
            }
        return json.dumps(payload, ensure_ascii=False)


class ExecuteWindowActionTool(BaseTool):
    accepts_execution_context = True

    def __init__(self, service):
        self.service = service
        super().__init__(
            "execute_window_action",
            (
                "Execute exactly one previously frozen visual action proposal after explicit "
                "one-time confirmation. Accepts only the opaque proposal_id returned by "
                "propose_window_action and never accepts editable action parameters. "
                "Calling this tool opens the system confirmation dialog; do not ask for separate "
                "confirmation in assistant text. "
                "用于确认并执行已经冻结的视觉窗口动作，不要重新截图、观察或修改动作参数。"
            ),
            build_tool_metadata(
                Toolset.WINDOWS,
                RiskLevel.HIGH,
                AccessCategory.CONTROL,
                allowed_modes=(RuntimeMode.CHAT,),
                requires_confirmation=True,
                discovery_terms=(
                    "confirm visual action",
                    "execute mouse keyboard",
                    "game input",
                    "执行视觉动作",
                    "确认鼠标点击",
                    "游戏输入",
                ),
            ),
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
                        "proposal_id": {"type": "string", "minLength": 8}
                    },
                    "required": ["proposal_id"],
                },
            },
        }

    def confirmation_preview(self, kwargs, owner_id: str):
        if set(kwargs) != {"proposal_id"}:
            raise ControlValidationError(
                "invalid_arguments", "execute_window_action accepts only proposal_id"
            )
        return self.service.confirmation_preview(kwargs.get("proposal_id", ""), owner_id)

    def execute(self, proposal_id="", _execution_context=None, **kwargs):
        try:
            if kwargs:
                raise ControlValidationError(
                    "invalid_arguments", "execute_window_action accepts only proposal_id"
                )
            payload = self.service.execute(
                proposal_id=proposal_id,
                execution_context=_execution_context,
            )
        except ControlValidationError as exc:
            payload = {
                "ok": False,
                "tool": self.name,
                "action": "execute",
                "proposal_id": str(proposal_id or ""),
                "error_type": exc.error_type,
                "message": str(exc),
            }
        return json.dumps(payload, ensure_ascii=False)
