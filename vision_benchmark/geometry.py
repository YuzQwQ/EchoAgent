"""Pixel-center transforms. No DPI multiplication, clamping or input dispatch."""

from __future__ import annotations

import math
from dataclasses import dataclass


class CoordinateError(ValueError):
    pass


def _integer(value: object) -> bool:
    return type(value) is int


def _size(value: tuple[int, int]) -> bool:
    return len(value) == 2 and all(_integer(v) and v > 0 for v in value)


@dataclass(frozen=True)
class ImageTransform:
    source_size: tuple[int, int]
    canvas_size: tuple[int, int]
    crop: tuple[int, int, int, int]
    content: tuple[int, int, int, int]

    def __post_init__(self) -> None:
        if not _size(self.source_size) or not _size(self.canvas_size):
            raise CoordinateError("invalid_image_size")
        for rect, size in ((self.crop, self.source_size), (self.content, self.canvas_size)):
            if len(rect) != 4 or not all(_integer(v) for v in rect):
                raise CoordinateError("invalid_rectangle")
            x0, y0, x1, y1 = rect
            if not (0 <= x0 < x1 <= size[0] and 0 <= y0 < y1 <= size[1]):
                raise CoordinateError("invalid_rectangle")
        # Collapsing many source pixels onto a single pixel is non-invertible.
        for axis in (0, 1):
            if self.content[axis + 2] - self.content[axis] == 1:
                if self.crop[axis + 2] - self.crop[axis] != 1:
                    raise CoordinateError("noninvertible_resize")

    @classmethod
    def from_dict(cls, value: dict) -> ImageTransform:
        if set(value) != {"source_size", "canvas_size", "crop", "content"}:
            raise CoordinateError("invalid_transform_fields")
        return cls(**{name: tuple(values) for name, values in value.items()})

    def to_source(self, point: tuple[float, float], space: str = "pixels") -> tuple[float, float]:
        if len(point) != 2 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
            for v in point
        ):
            raise CoordinateError("invalid_point")
        if space not in {"pixels", "normalized", "grid1000"}:
            raise CoordinateError("unknown_coordinate_space")
        divisor = {"normalized": 1, "grid1000": 1000}.get(space)
        canvas = list(point)
        if divisor:
            if any(not 0 <= v <= divisor for v in point):
                raise CoordinateError("out_of_range")
            canvas = [v / divisor * (size - 1) for v, size in zip(point, self.canvas_size)]
        if any(not 0 <= v <= size - 1 for v, size in zip(canvas, self.canvas_size)):
            raise CoordinateError("out_of_range")
        result = []
        for axis, value in enumerate(canvas):
            start, end = self.content[axis], self.content[axis + 2] - 1
            if not start <= value <= end:
                raise CoordinateError("prediction_in_padding")
            src_start, src_end = self.crop[axis], self.crop[axis + 2] - 1
            result.append(src_start if end == start else
                          src_start + (value - start) / (end - start) * (src_end - src_start))
        return tuple(result)

    def map_point(
        self, point: tuple[float, float], space: str, client_bounds: tuple[int, int, int, int],
    ) -> dict:
        if len(client_bounds) != 4 or not all(_integer(v) for v in client_bounds):
            raise CoordinateError("invalid_client_bounds")
        left, top, width, height = client_bounds
        if (width, height) != self.source_size:
            raise CoordinateError("client_image_size_mismatch")
        source = self.to_source(point, space)
        normalized = tuple(v / (size - 1) if size > 1 else 0.0
                           for v, size in zip(source, self.source_size))
        screen = (left + round(normalized[0] * (width - 1)),
                  top + round(normalized[1] * (height - 1)))
        return {"source": list(source), "normalized": list(normalized), "screen": list(screen)}
