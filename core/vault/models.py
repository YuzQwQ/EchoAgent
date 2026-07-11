from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class VaultContextDocument:
    path: str
    content: str
    truncated: bool
    total_chars: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VaultSearchResult:
    path: str
    title: str
    heading: str
    heading_level: int
    line_start: int
    match_line: int
    snippet: str
    score: int
    requires_read: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VaultPage:
    path: str
    title: str
    heading: str
    heading_level: int
    line_start: int
    line_end: int
    selection: str
    content: str
    modified_at: str
    truncated: bool
    total_chars: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
