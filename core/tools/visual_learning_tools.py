from __future__ import annotations

import json
from typing import Callable

from config import config
from core.desktop_control.models import ControlValidationError
from core.learning import LearningError, LearningStore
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


class _VisualLearningTool(BaseTool):
    accepts_execution_context = True
    always_exposed = True
    exclude_from_search = True

    def __init__(self, name, description, manager, store_factory):
        self.manager = manager
        self._store_factory = store_factory or LearningStore
        super().__init__(
            name,
            description,
            build_tool_metadata(
                Toolset.LEARNING,
                RiskLevel.LOW,
                AccessCategory.WRITE,
                allowed_modes=(RuntimeMode.CHAT,),
                discovery_terms=("视觉反馈", "纠正视觉判断", "视觉技能", "教学"),
            ),
        )

    def _owner(self, execution_context):
        owner = str((execution_context or {}).get("owner_id") or "").strip()
        if not owner:
            raise LearningError("Visual feedback requires a chat owner", "owner_required")
        return owner

    def _execute_safely(self, callback):
        try:
            return _result(callback())
        except (LearningError, ControlValidationError) as error:
            return _result(
                {
                    "ok": False,
                    "tool": self.name,
                    "action": self.name,
                    "error_type": getattr(error, "error_type", "visual_learning_error"),
                    "message": str(error),
                }
            )
        except Exception as error:
            return _result(
                {
                    "ok": False,
                    "tool": self.name,
                    "action": self.name,
                    "error_type": "visual_learning_unavailable",
                    "message": f"Visual learning is unavailable: {error}",
                }
            )


class RecordVisualFeedbackTool(_VisualLearningTool):
    def __init__(self, manager, store_factory: Callable[[], LearningStore] | None = None):
        super().__init__(
            "record_visual_feedback",
            (
                "Record the user's explicit correction for one retained visual-control session cycle. "
                "This stores inactive evidence only. Use exact session_id and cycle from control activity; "
                "never infer missing references and never claim that a Skill was activated."
            ),
            manager,
            store_factory,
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
                        "session_id": {"type": "string", "minLength": 1, "maxLength": 256},
                        "cycle": {"type": "integer", "minimum": 1},
                        "verdict": {
                            "type": "string",
                            "enum": ["correct", "incorrect", "uncertain"],
                        },
                        "label": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": config.VISUAL_FEEDBACK_MAX_LABEL_CHARS,
                        },
                        "correction": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": config.VISUAL_FEEDBACK_MAX_CORRECTION_CHARS,
                        },
                    },
                    "required": ["session_id", "cycle", "verdict", "label", "correction"],
                },
            },
        }

    def execute(
        self,
        session_id=None,
        cycle=None,
        verdict=None,
        label=None,
        correction=None,
        _execution_context=None,
        **kwargs,
    ):
        def run():
            if kwargs:
                raise LearningError("Unknown feedback arguments were supplied", "invalid_arguments")
            evidence = self.manager.get_cycle_evidence(
                self._owner(_execution_context), session_id, cycle
            )
            feedback = self._store_factory().create_visual_feedback(
                session_id=evidence["session_id"],
                cycle=evidence["cycle"],
                target_scope=evidence["target_scope"],
                verdict=verdict,
                label=label,
                correction=correction,
                scene_summary=evidence["scene_summary"],
                actions=evidence["action"],
                expected_change=evidence["expected_change"],
                outcome=evidence["outcome"],
                success=evidence["success"],
                error_type=evidence["error_type"],
            )
            return {
                "ok": True,
                "tool": self.name,
                "action": "record",
                "feedback_id": feedback.id,
                "session_id": feedback.session_id,
                "cycle": feedback.cycle,
                "verdict": feedback.verdict,
                "status": "recorded",
                "message": "Visual feedback was recorded as inactive evidence.",
            }

        return self._execute_safely(run)


class ProposeVisualSkillCandidateTool(_VisualLearningTool):
    def __init__(self, manager, store_factory: Callable[[], LearningStore] | None = None):
        super().__init__(
            "propose_visual_skill_candidate",
            (
                "Create a pending text-only visual Skill candidate from explicit recorded feedback. "
                "The candidate requires human review and cannot alter control permissions. Reference only "
                "real feedback ids returned by record_visual_feedback."
            ),
            manager,
            store_factory,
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
                        "title": {"type": "string", "minLength": 1, "maxLength": config.LEARNING_MAX_TITLE_CHARS},
                        "target_scope": {"type": "string", "minLength": 1, "maxLength": 300},
                        "task_cues": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": config.VISUAL_SKILL_MAX_TASK_CUES,
                            "uniqueItems": True,
                            "items": {"type": "string", "minLength": 1, "maxLength": config.VISUAL_SKILL_MAX_TASK_CUE_CHARS},
                        },
                        "rules": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": config.VISUAL_SKILL_MAX_RULES,
                            "uniqueItems": True,
                            "items": {"type": "string", "minLength": 1, "maxLength": config.VISUAL_SKILL_MAX_RULE_CHARS},
                        },
                        "feedback_ids": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": config.VISUAL_SKILL_MAX_EVIDENCE,
                            "uniqueItems": True,
                            "items": {"type": "string", "minLength": 1, "maxLength": 80},
                        },
                        "reason": {"type": "string", "minLength": 1, "maxLength": config.LEARNING_MAX_REASON_CHARS},
                        "supersedes": {
                            "anyOf": [
                                {"type": "string", "minLength": 1, "maxLength": 80},
                                {"type": "null"},
                            ]
                        },
                    },
                    "required": ["title", "target_scope", "task_cues", "rules", "feedback_ids", "reason"],
                },
            },
        }

    def execute(
        self,
        title=None,
        target_scope=None,
        task_cues=None,
        rules=None,
        feedback_ids=None,
        reason=None,
        supersedes=None,
        _execution_context=None,
        **kwargs,
    ):
        def run():
            if kwargs:
                raise LearningError("Unknown visual Skill arguments were supplied", "invalid_arguments")
            self._owner(_execution_context)
            candidate, duplicate = self._store_factory().create_visual_skill_candidate(
                title=title,
                target_scope=target_scope,
                task_cues=task_cues,
                rules=rules,
                feedback_ids=feedback_ids,
                reason=reason,
                supersedes=supersedes,
            )
            return {
                "ok": True,
                "tool": self.name,
                "action": "propose",
                "candidate_id": candidate.id,
                "kind": candidate.kind,
                "skill_type": candidate.skill_type,
                "status": candidate.status,
                "evidence_count": len(candidate.metadata.get("feedback_ids", [])),
                "duplicate": duplicate,
                "message": (
                    "An identical visual Skill candidate already exists."
                    if duplicate
                    else "Visual Skill candidate created and awaiting human review."
                ),
            }

        return self._execute_safely(run)
