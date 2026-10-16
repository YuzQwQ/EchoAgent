from __future__ import annotations

import math
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ControlValidationError(ValueError):
    def __init__(self, error_type: str, message: str):
        super().__init__(message)
        self.error_type = error_type


class ActionType(str, Enum):
    MOVE = "move"
    CLICK = "click"
    SCROLL = "scroll"
    KEY_PRESS = "key_press"
    KEY_HOLD = "key_hold"
    TYPE_TEXT = "type_text"


class ClientBounds(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    left: int
    top: int
    width: int = Field(gt=0)
    height: int = Field(gt=0)

    def normalized_to_screen(self, x: float, y: float) -> tuple[int, int]:
        if not math.isfinite(x) or not math.isfinite(y) or not (0 <= x <= 1) or not (0 <= y <= 1):
            raise ControlValidationError(
                "invalid_coordinates", "Pointer coordinates must be finite values in [0, 1]"
            )
        return (
            self.left + round(x * max(0, self.width - 1)),
            self.top + round(y * max(0, self.height - 1)),
        )


class WindowIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    hwnd: int = Field(gt=0)
    process_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=300)
    client_bounds: ClientBounds
    visible: bool
    minimized: bool
    foreground: bool
    dpi: int = Field(ge=48, le=960)
    dpi_scale: float = Field(gt=0, le=10)
    privilege_supported: bool = True

    @property
    def identity_ref(self) -> str:
        return f"hwnd:{self.hwnd}:pid:{self.process_id}"


class InputAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: ActionType
    x: Optional[float] = None
    y: Optional[float] = None
    button: Optional[Literal["left", "right", "middle"]] = None
    clicks: Optional[int] = None
    scroll_delta: Optional[int] = None
    key: Optional[str] = None
    duration_ms: Optional[int] = None
    text: Optional[str] = None

    @model_validator(mode="after")
    def validate_shape(self):
        pointer = self.type in {ActionType.MOVE, ActionType.CLICK}
        if pointer and (self.x is None or self.y is None):
            raise ValueError(f"{self.type.value} requires x and y")
        if (self.x is None) != (self.y is None):
            raise ValueError("x and y must be supplied together")
        if self.x is not None:
            if not math.isfinite(self.x) or not math.isfinite(self.y):
                raise ValueError("coordinates must be finite")
            if not (0 <= self.x <= 1 and 0 <= self.y <= 1):
                raise ValueError("coordinates must be in [0, 1]")
        if self.type == ActionType.CLICK:
            if self.button is None or self.clicks is None:
                raise ValueError("click requires button and clicks")
        elif self.button is not None or self.clicks is not None:
            raise ValueError("button and clicks are valid only for click")
        if self.type == ActionType.SCROLL:
            if self.scroll_delta is None or self.scroll_delta == 0:
                raise ValueError("scroll requires a non-zero scroll_delta")
        elif self.scroll_delta is not None:
            raise ValueError("scroll_delta is valid only for scroll")
        if self.type in {ActionType.KEY_PRESS, ActionType.KEY_HOLD}:
            if not self.key or not self.key.strip():
                raise ValueError(f"{self.type.value} requires key")
        elif self.key is not None:
            raise ValueError("key is valid only for keyboard actions")
        if self.type == ActionType.KEY_HOLD:
            if self.duration_ms is None or self.duration_ms <= 0:
                raise ValueError("key_hold requires positive duration_ms")
        elif self.duration_ms is not None:
            raise ValueError("duration_ms is valid only for key_hold")
        if self.type == ActionType.TYPE_TEXT:
            if self.text is None or not self.text:
                raise ValueError("type_text requires text")
        elif self.text is not None:
            raise ValueError("text is valid only for type_text")
        return self

    @model_validator(mode="before")
    @classmethod
    def reject_coerced_parameters(cls, value):
        if not isinstance(value, dict):
            return value
        for name in ("x", "y"):
            item = value.get(name)
            if item is not None and (isinstance(item, bool) or not isinstance(item, (int, float))):
                raise ValueError(f"{name} must be a JSON number")
        for name in ("clicks", "scroll_delta", "duration_ms"):
            item = value.get(name)
            if item is not None and (isinstance(item, bool) or not isinstance(item, int)):
                raise ValueError(f"{name} must be a JSON integer")
        for name in ("type", "button", "key", "text"):
            item = value.get(name)
            if item is not None and not isinstance(item, str):
                raise ValueError(f"{name} must be a JSON string")
        return value

    def safe_summary(self) -> dict:
        result = {"type": self.type.value}
        for name in ("x", "y", "button", "clicks", "scroll_delta", "key", "duration_ms"):
            value = getattr(self, name)
            if value is not None:
                result[name] = value
        if self.text is not None:
            result["text_length"] = len(self.text)
        return result


class ActionBurst(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    actions: tuple[InputAction, ...] = Field(min_length=1)

    @property
    def estimated_duration_ms(self) -> int:
        total = 0
        for action in self.actions:
            if action.type == ActionType.KEY_HOLD:
                total += int(action.duration_ms or 0)
            elif action.type == ActionType.CLICK:
                total += 80 * int(action.clicks or 1)
            else:
                total += 40
        return total


class VisualActionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scene_summary: str = Field(min_length=1, max_length=500)
    action_burst: Optional[ActionBurst] = None
    expected_change: str = Field(default="", max_length=400)
    confidence: float = Field(ge=0, le=1)
    pause_reason: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_decision(self):
        if self.action_burst is None and not self.pause_reason:
            raise ValueError("a no-action decision requires pause_reason")
        if self.action_burst is not None and not self.expected_change.strip():
            raise ValueError("an action decision requires expected_change")
        return self

    @model_validator(mode="before")
    @classmethod
    def reject_coerced_decision(cls, value):
        if not isinstance(value, dict):
            return value
        for name in ("scene_summary", "expected_change", "pause_reason"):
            item = value.get(name)
            if item is not None and not isinstance(item, str):
                raise ValueError(f"{name} must be a JSON string")
        confidence = value.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise ValueError("confidence must be a JSON number")
        return value


class VerificationOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    success: bool
    summary: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0, le=1)
    expected_change_observed: bool
    failure_reason: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="before")
    @classmethod
    def reject_coerced_outcome(cls, value):
        if not isinstance(value, dict):
            return value
        for name in ("success", "expected_change_observed"):
            if not isinstance(value.get(name), bool):
                raise ValueError(f"{name} must be a JSON boolean")
        confidence = value.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise ValueError("confidence must be a JSON number")
        for name in ("summary", "failure_reason"):
            item = value.get(name)
            if item is not None and not isinstance(item, str):
                raise ValueError(f"{name} must be a JSON string")
        return value


class FrameChangeMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    changed_ratio: float = Field(ge=0, le=1)
    mean_difference: float = Field(ge=0, le=255)
    before_size: tuple[int, int]
    after_size: tuple[int, int]


class DesktopInputResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ok: bool
    owner_id: str
    target_ref: str
    actions_attempted: int = Field(ge=0)
    actions_completed: int = Field(ge=0)
    elapsed_ms: int = Field(ge=0)
    cancelled: bool = False
    error_type: Optional[str] = None
    message: str
