from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class CandidateKind(str, Enum):
    MEMORY = "memory"
    SKILL = "skill"


class CandidateStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class SkillType(str, Enum):
    GENERAL = "general"
    VISUAL = "visual"


class VisualFeedbackVerdict(str, Enum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    UNCERTAIN = "uncertain"


class LearningError(ValueError):
    def __init__(self, message: str, error_type: str = "learning_error"):
        super().__init__(message)
        self.error_type = error_type


@dataclass(frozen=True)
class LearningCandidate:
    id: str
    kind: str
    title: str
    content: str
    reason: str
    status: str
    created_at: str
    reviewed_at: Optional[str] = None
    review_note: str = ""
    skill_type: str = SkillType.GENERAL.value
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "LearningCandidate":
        return cls(
            id=str(value.get("id", "")),
            kind=str(value.get("kind", "")),
            title=str(value.get("title", "")),
            content=str(value.get("content", "")),
            reason=str(value.get("reason", "")),
            status=str(value.get("status", "")),
            created_at=str(value.get("created_at", "")),
            reviewed_at=value.get("reviewed_at") or None,
            review_note=str(value.get("review_note", "")),
            skill_type=str(value.get("skill_type") or SkillType.GENERAL.value),
            metadata=dict(value.get("metadata") or {}),
        )


@dataclass(frozen=True)
class VisualFeedback:
    id: str
    session_id: str
    cycle: int
    target_scope: str
    verdict: str
    label: str
    correction: str
    scene_summary: str
    actions: List[Dict[str, Any]]
    expected_change: str
    outcome: str
    success: bool
    error_type: Optional[str]
    created_at: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "VisualFeedback":
        return cls(
            id=str(value.get("id", "")),
            session_id=str(value.get("session_id", "")),
            cycle=int(value.get("cycle", 0)),
            target_scope=str(value.get("target_scope", "")),
            verdict=str(value.get("verdict", "")),
            label=str(value.get("label", "")),
            correction=str(value.get("correction", "")),
            scene_summary=str(value.get("scene_summary", "")),
            actions=[dict(item) for item in value.get("actions", []) if isinstance(item, dict)],
            expected_change=str(value.get("expected_change", "")),
            outcome=str(value.get("outcome", "")),
            success=value.get("success") is True,
            error_type=str(value["error_type"]) if value.get("error_type") else None,
            created_at=str(value.get("created_at", "")),
        )


@dataclass(frozen=True)
class ApprovedLearningContext:
    memory_messages: List[Dict[str, str]]
    skill_messages: List[Dict[str, str]]
    memory_ids: List[str]
    skill_ids: List[str]
    char_count: int
