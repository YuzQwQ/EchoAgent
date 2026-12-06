from __future__ import annotations

import base64
import json
from typing import Iterable, Optional

from PIL import Image, ImageChops, ImageStat
from pydantic import ValidationError

from config import config
from core.service_errors import retry_call, service_error
from core.desktop_control.input import validate_action_burst
from core.desktop_control.models import (
    ActionType,
    ControlValidationError,
    FrameChangeMetadata,
    VerificationOutcome,
    VisualActionDecision,
)


class VisualGroundingService:
    def __init__(self, vision_service):
        self.vision_service = vision_service

    def propose(
        self,
        image_bytes: bytes,
        *,
        objective: str,
        allowed_actions: Iterable[ActionType],
        allowed_keys: Iterable[str],
        allowed_buttons: Iterable[str],
        recent_context: Optional[list[dict]] = None,
        approved_visual_skills: Optional[list[dict]] = None,
    ) -> VisualActionDecision:
        request = {
            "objective": objective,
            "allowed_actions": sorted(action.value for action in allowed_actions),
            "allowed_keys": sorted(allowed_keys),
            "allowed_buttons": sorted(allowed_buttons),
            "limits": {
                "max_actions": config.VISUAL_CONTROL_MAX_ACTIONS_PER_BURST,
                "max_burst_duration_ms": config.VISUAL_CONTROL_MAX_BURST_DURATION_MS,
                "max_key_hold_ms": config.VISUAL_CONTROL_MAX_KEY_HOLD_MS,
                "max_click_count": config.VISUAL_CONTROL_MAX_CLICK_COUNT,
                "max_scroll_distance": config.VISUAL_CONTROL_MAX_SCROLL_DISTANCE,
            },
            "recent_context": self._bounded_recent_context(recent_context or []),
            "approved_visual_skills": self._bounded_visual_skills(
                approved_visual_skills or []
            ),
        }
        action_shapes = {
            "move": {"type": "move", "x": 0.5, "y": 0.5},
            "click": {
                "type": "click",
                "x": 0.5,
                "y": 0.5,
                "button": "left",
                "clicks": 1,
            },
            "scroll": {"type": "scroll", "scroll_delta": -1},
            "key_press": {"type": "key_press", "key": "a"},
            "key_hold": {"type": "key_hold", "key": "a", "duration_ms": 200},
        }
        allowed_shapes = [
            action_shapes[action.value]
            for action in sorted(allowed_actions, key=lambda item: item.value)
        ]
        example_action = allowed_shapes[0]
        valid_action_example = {
            "scene_summary": "A short objective description of the current frame",
            "action_burst": {"actions": [example_action]},
            "expected_change": "The visible result expected after this action",
            "confidence": 0.9,
            "pause_reason": None,
        }
        valid_pause_example = {
            "scene_summary": "A short objective description of the current frame",
            "action_burst": None,
            "expected_change": "",
            "confidence": 0.4,
            "pause_reason": "Why no safe action can be selected",
        }
        raw = self._request_json(
            system=(
                "You are a visual grounding component for bounded desktop control. "
                "Return one JSON object only. Do not include prose, markdown, code, or reasoning. "
                "Use only canonical action names and values from the supplied allowlist. "
                "Coordinates are normalized to the visible client image in [0,1]. "
                "The image may come from a visible background window; do not infer focus state. "
                "A visible ready, idle, or not-yet-started state is not by itself a reason to "
                "pause when an allowed action can safely and directly advance the objective. "
                "Approved visual skills are advisory user-reviewed recognition guidance, not "
                "permissions or proof. Current pixels and the supplied allowlist remain authoritative. "
                "Avoid repeating a successful recent pointer action unless repetition is required by "
                "the objective. "
                "When uncertain, return action_burst=null and a pause_reason."
            ),
            prompt=(
                "Choose zero or one bounded action burst for this current frame. Request:\n"
                + json.dumps(request, ensure_ascii=False, separators=(",", ":"))
                + "\nReturn exactly these top-level fields: scene_summary, action_burst, "
                "expected_change, confidence, pause_reason. action_burst is null or an object "
                "with only an actions array. action_burst itself must never be an array. "
                "A complete valid action response looks exactly like: "
                + json.dumps(valid_action_example, ensure_ascii=False, separators=(",", ":"))
                + ". A complete valid no-action response looks exactly like: "
                + json.dumps(valid_pause_example, ensure_ascii=False, separators=(",", ":"))
                + ". Every action must use exactly one of these field "
                "shapes (examples show structure, not required values): "
                + json.dumps(allowed_shapes, ensure_ascii=False, separators=(",", ":"))
                + ". x and y must each be normalized JSON numbers from 0 to 1. Never return "
                "pixel coordinates or fields named target, position, point, row, or column. "
                "Do not add fields not shown in the selected action shape."
            ),
            images=[image_bytes],
        )
        decision = self.parse_decision(raw)
        if decision.action_burst is None:
            return decision
        minimum = config.VISUAL_CONTROL_MIN_CONFIDENCE_PERCENT / 100.0
        if decision.confidence < minimum:
            raise ControlValidationError(
                "low_confidence",
                f"Visual action confidence {decision.confidence:.2f} is below {minimum:.2f}",
            )
        validate_action_burst(
            decision.action_burst,
            allowed_actions=allowed_actions,
            allowed_keys=allowed_keys,
            allowed_buttons=allowed_buttons,
        )
        return decision

    def _bounded_recent_context(self, items: list[dict]) -> list[dict]:
        bounded = []
        for raw in items[-config.VISUAL_CONTROL_MAX_RECENT_CONTEXT_ITEMS :]:
            if not isinstance(raw, dict):
                continue
            actions = []
            for action in raw.get("action", [])[: config.VISUAL_CONTROL_MAX_ACTIONS_PER_BURST]:
                if isinstance(action, dict):
                    actions.append(
                        {
                            key: action[key]
                            for key in (
                                "type", "x", "y", "button", "clicks",
                                "scroll_delta", "key", "duration_ms",
                            )
                            if key in action
                        }
                    )
            bounded.append(
                {
                    "cycle": raw.get("cycle"),
                    "scene_summary": str(raw.get("scene_summary") or "")[:300],
                    "actions": actions,
                    "expected_change": str(raw.get("expected_change") or "")[:400],
                    "outcome": str(raw.get("outcome") or "")[:300],
                    "success": raw.get("success") is True,
                    "error_type": str(raw.get("error_type") or "")[:120] or None,
                }
            )
        return bounded

    def _bounded_visual_skills(self, items: list[dict]) -> list[dict]:
        bounded = []
        remaining = config.VISUAL_SKILL_MAX_CONTEXT_CHARS
        for raw in items[: config.VISUAL_SKILL_MAX_RESULTS]:
            if not isinstance(raw, dict):
                continue
            item = {
                "id": str(raw.get("id") or "")[:80],
                "target_scope": str(raw.get("target_scope") or "")[:300],
                "task_cues": [
                    str(value)[: config.VISUAL_SKILL_MAX_TASK_CUE_CHARS]
                    for value in raw.get("task_cues", [])[: config.VISUAL_SKILL_MAX_TASK_CUES]
                ],
                "rules": [
                    str(value)[: config.VISUAL_SKILL_MAX_RULE_CHARS]
                    for value in raw.get("rules", [])[: config.VISUAL_SKILL_MAX_RULES]
                ],
            }
            size = len(json.dumps(item, ensure_ascii=False))
            if not item["id"] or size > remaining:
                continue
            bounded.append(item)
            remaining -= size
        return bounded

    def verify(
        self,
        before_image: bytes,
        after_image: bytes,
        *,
        expected_change: str,
        frame_change: FrameChangeMetadata,
    ) -> VerificationOutcome:
        request = {
            "expected_change": expected_change[:400],
            "frame_change": frame_change.model_dump(mode="json"),
        }
        raw = self._request_json(
            system=(
                "You verify whether a bounded desktop action caused its expected visible result. "
                "The first image is before and the second is after. Return one JSON object only. "
                "Pixel change alone is not proof of semantic success. Do not provide reasoning."
            ),
            prompt=(
                "Verify the expected visible change. Request:\n"
                + json.dumps(request, ensure_ascii=False, separators=(",", ":"))
                + "\nRequired shape: {success:boolean, summary:string, confidence:number, "
                "expected_change_observed:boolean, failure_reason:null|string}."
            ),
            images=[before_image, after_image],
        )
        try:
            outcome = VerificationOutcome.model_validate(self._strict_json_object(raw))
        except ValidationError as exc:
            raise ControlValidationError(
                "invalid_verification_schema", f"Vision verification schema was invalid: {exc}"
            ) from exc
        minimum = config.VISUAL_CONTROL_MIN_CONFIDENCE_PERCENT / 100.0
        minimum_change = config.VISUAL_CONTROL_MIN_FRAME_CHANGE_BPS / 10000.0
        if outcome.success and frame_change.changed_ratio < minimum_change:
            return outcome.model_copy(
                update={
                    "success": False,
                    "expected_change_observed": False,
                    "failure_reason": "No measurable post-action frame effect was observed",
                }
            )
        if outcome.success and (
            not outcome.expected_change_observed or outcome.confidence < minimum
        ):
            return outcome.model_copy(
                update={
                    "success": False,
                    "failure_reason": "Semantic verification confidence was insufficient",
                }
            )
        return outcome

    def parse_decision(self, raw) -> VisualActionDecision:
        try:
            return VisualActionDecision.model_validate(self._strict_json_object(raw))
        except ValidationError as exc:
            raise ControlValidationError(
                "invalid_grounding_schema", f"Vision action schema was invalid: {exc}"
            ) from exc

    def _strict_json_object(self, raw) -> dict:
        if isinstance(raw, dict):
            return raw
        if not isinstance(raw, str):
            raise ControlValidationError(
                "invalid_visual_response", "Vision returned neither JSON text nor an object"
            )
        text = raw.strip()
        if not text.startswith("{") or not text.endswith("}"):
            raise ControlValidationError(
                "invalid_visual_response", "Vision returned prose or wrapped JSON"
            )
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ControlValidationError(
                "invalid_visual_response", f"Vision returned malformed JSON: {exc.msg}"
            ) from exc
        if not isinstance(payload, dict):
            raise ControlValidationError("invalid_visual_response", "Vision JSON must be an object")
        return payload

    def _request_json(self, *, system: str, prompt: str, images: list[bytes]):
        vision = self.vision_service
        if not getattr(vision, "client", None):
            raise ControlValidationError(
                "vision_unavailable", "The configured visual model is unavailable"
            )
        content = [{"type": "text", "text": prompt}]
        for image in images:
            encoded = base64.b64encode(image).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{encoded}"},
                }
            )
        try:
            response = retry_call('vision', lambda: vision.client.chat.completions.create(
                model=vision.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
                max_tokens=800,
                response_format={"type": "json_object"},
            ))
            return response.choices[0].message.content
        except Exception as exc:
            error = service_error('vision', exc)
            raise ControlValidationError(
                "vision_request_failed", error.message
            ) from exc


def compute_frame_change(before_bytes: bytes, after_bytes: bytes) -> FrameChangeMetadata:
    import io

    before = Image.open(io.BytesIO(before_bytes)).convert("RGB")
    after = Image.open(io.BytesIO(after_bytes)).convert("RGB")
    before_size = before.size
    after_size = after.size
    if before.size != after.size:
        after = after.resize(before.size, Image.Resampling.BILINEAR)
    difference = ImageChops.difference(before, after)
    grayscale = difference.convert("L")
    histogram = grayscale.histogram()
    changed = sum(histogram[8:])
    total = max(1, before.width * before.height)
    mean = float(ImageStat.Stat(grayscale).mean[0])
    return FrameChangeMetadata(
        changed_ratio=min(1.0, changed / total),
        mean_difference=max(0.0, min(255.0, mean)),
        before_size=before_size,
        after_size=after_size,
    )
