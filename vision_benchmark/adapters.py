"""Native model coordinate protocols, separate from canonical Echo geometry."""

import json
import math
import re

from .geometry import CoordinateError, ImageTransform


QWEN_POINT_PROMPT = (
    'Locate the center of the green TARGET button with a point. '
    'Report only JSON like [{"point_2d": [x, y], "label": "TARGET"}]. '
    'Use relative coordinates from 0 to 1000.'
)

NATIVE_CLICK_INSTRUCTION = "Click the center of the green TARGET button."


def _json_no_duplicates(text: str):
    def object_pairs(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate_key")
            obj[key] = value
        return obj
    return json.loads(text, object_pairs_hook=object_pairs)


def _point_mapping(point, image_size, protocol: str, pixels) -> dict:
    if len(image_size) != 2 or any(type(size) is not int or size <= 0 for size in image_size):
        raise CoordinateError("invalid_image_size")
    width, height = image_size
    identity = ImageTransform(image_size, image_size, (0, 0, width, height), (0, 0, width, height))
    mapping = identity.map_point(tuple(pixels), "pixels", (0, 0, width, height))
    return {"status": "point", "protocol": protocol, "native_point": point,
            "source_pixel": mapping["source"], "normalized": mapping["normalized"]}


def _finite_pair(point):
    if not isinstance(point, list) or len(point) != 2 or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in point
    ):
        raise CoordinateError("invalid_point")


def parse_kv_point(text: str, image_size: tuple[int, int]) -> dict:
    """Official tool-call protocol uses round(size * coordinate / 1000), not floor."""
    protocol = "kv_relative1000_extent_round"
    if not isinstance(text, str) or len(text) > 8192:
        raise CoordinateError("invalid_model_format")
    match = re.fullmatch(r"\s*<tool_call>\s*(.*?)\s*</tool_call>\s*", text, re.DOTALL)
    try:
        obj = _json_no_duplicates(match[1]) if match else None
    except ValueError as exc:
        raise CoordinateError("invalid_model_format") from exc
    if (not isinstance(obj, dict) or set(obj) != {"name", "arguments"}
            or obj["name"] != "computer_use" or not isinstance(obj["arguments"], dict)):
        raise CoordinateError("invalid_model_format")
    args = obj["arguments"]
    # Refusal is recognized for the separately declared official refusal prompt only;
    # this positive-only admission uses the vanilla prompt, which does not request it.
    if args == {"action": "refusal"}:
        return {"status": "abstain", "protocol": protocol}
    if set(args) != {"action", "coordinate"} or args["action"] != "left_click":
        raise CoordinateError("unsupported_action")
    point = args["coordinate"]
    _finite_pair(point)
    if any(not 0 <= v < 1000 for v in point):
        raise CoordinateError("out_of_range")
    if len(image_size) != 2 or any(type(size) is not int or size <= 0 for size in image_size):
        raise CoordinateError("invalid_image_size")
    pixels = [round(size * v / 1000) for size, v in zip(image_size, point)]
    return _point_mapping(point, image_size, protocol, pixels)


def parse_uitars_point(text: str, image_size: tuple[int, int], processed_size: tuple[int, int]) -> dict:
    """UI-TARS 1.5 (Qwen2.5VL) emits absolute pixels on the actual processed image.

    Invert the measured processor grid using the official README's int(x/new_w*w).
    This bounded adapter accepts one click proposal only; it never evaluates code.
    Other actions/multiple actions remain failures in this click admission.
    """
    if not isinstance(text, str) or len(text) > 8192 or text.count("Action:") != 1:
        raise CoordinateError("invalid_model_format")
    prefix, action = text.split("Action:")
    if prefix.strip() and not prefix.lstrip().startswith("Thought:"):
        raise CoordinateError("invalid_model_format")
    number = r"(?:\d+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"\s*click\(start_box=(?P<quote>['\"])(?P<box><\|box_start\|>)?"
        rf"\(\s*(?P<x>{number})\s*,\s*(?P<y>{number})\s*\)"
        rf"(?(box)<\|box_end\|>)(?P=quote)\)\s*", action,
    )
    if not match:
        raise CoordinateError("unsupported_or_invalid_action")
    if len(processed_size) != 2 or any(type(v) is not int or v <= 0 for v in processed_size):
        raise CoordinateError("invalid_processed_image_size")
    if len(image_size) != 2 or any(type(v) is not int or v <= 0 for v in image_size):
        raise CoordinateError("invalid_image_size")
    point = [float(match['x']), float(match['y'])]
    _finite_pair(point)
    if any(not 0 <= v < size for v, size in zip(point, processed_size)):
        raise CoordinateError("out_of_range")
    pixels = [math.floor(v / processed * original)
              for v, processed, original in zip(point, processed_size, image_size)]
    return _point_mapping(point, image_size, "uitars_absolute_processed_extent_floor", pixels) | {
        "processed_image_size": list(processed_size), "action": "click",
    }


def parse_qwen_point(text: str, image_size: tuple[int, int]) -> dict:
    """Follow Qwen's cookbook: floor(x/1000 * width), then Echo W-1 normalization.

    This is deliberately distinct from canonical grid1000 endpoint interpolation.
    A point at 1000 is outside the last pixel center and is rejected, never clamped.
    """
    if not isinstance(text, str) or len(text) > 8192:
        raise CoordinateError("invalid_model_format")
    value = text.strip()
    if value.startswith("```json\n") and value.endswith("\n```"):
        value = value[8:-4].strip()
    try:
        parsed = _json_no_duplicates(value)
    except ValueError as exc:
        raise CoordinateError("invalid_model_format") from exc
    if parsed == []:
        return {"status": "abstain", "protocol": "qwen_relative1000_extent_floor"}
    if isinstance(parsed, list) and len(parsed) == 1:
        parsed = parsed[0]
    if not isinstance(parsed, dict) or not {"point_2d"} <= set(parsed) <= {"point_2d", "label"}:
        raise CoordinateError("invalid_model_format")
    point = parsed["point_2d"]
    if not isinstance(point, list) or len(point) != 2 or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in point
    ):
        raise CoordinateError("invalid_point")
    if any(not 0 <= v < 1000 for v in point):
        raise CoordinateError("out_of_range")
    if len(image_size) != 2 or any(type(size) is not int or size <= 0 for size in image_size):
        raise CoordinateError("invalid_image_size")
    pixels = tuple(math.floor(v / 1000 * size) for v, size in zip(point, image_size))
    width, height = image_size
    identity = ImageTransform(image_size, image_size, (0, 0, width, height), (0, 0, width, height))
    mapping = identity.map_point(pixels, "pixels", (0, 0, width, height))
    return {"status": "point", "protocol": "qwen_relative1000_extent_floor",
            "native_point": point, "source_pixel": mapping["source"], "normalized": mapping["normalized"]}
