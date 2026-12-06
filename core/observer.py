from __future__ import annotations

from dataclasses import dataclass, field
import json
import random
import time
import inspect
import threading
from pathlib import Path
from typing import Any, Optional
from dataclasses import replace
from core.runtime import ExecutionCancelled, check_cancelled
from core.service_errors import ServiceError, service_error

CHANGE_POLICY = json.loads((Path(__file__).resolve().parents[1] / 'shared' / 'observer-policy.json').read_text(encoding='utf-8'))


VALID_CATEGORIES = {"IGNORE", "NOTICE", "SOFTSPEAK", "SPEAK"}


@dataclass
class ObservationRequest:
    image_bytes: bytes
    mime_type: str = "image/jpeg"
    mode: str = "observer"
    game_context: dict[str, Any] = field(default_factory=lambda: {"name": "General"})
    source_type: str = "screen"
    source_title: str = ""
    previous_context: Optional[str] = None
    source_id: str = ""


@dataclass
class ObservationResult:
    ok: bool
    source_type: str = "screen"
    source_title: str = ""
    description: str = ""
    category: str = "IGNORE"
    decision: str = "ignore"
    message: str = ""
    raw: str = ""
    error_type: Optional[str] = None
    retryable: bool = False
    skipped: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = {
            "ok": self.ok,
            "source_type": self.source_type,
            "source_title": self.source_title,
            "description": self.description,
            "category": self.category,
            "decision": self.decision,
            "message": self.message,
            "skipped": self.skipped,
        }
        if self.error_type:
            data["error_type"] = self.error_type
            data["retryable"] = self.retryable
        return data


@dataclass
class ObservationDecision:
    action: str
    message: str = ""


class ObserverState:
    """Runtime state for passive observation speech budget and context."""

    def __init__(self):
        self._lock = threading.RLock()
        self.generation = 0
        self.previous_context = None
        self.context_source = None
        self.last_speak_time = 0
        self.last_soft_speak_time = 0
        self.speak_history = []
        self.BUDGET_WINDOW = 300
        self.MAX_SPEAK_IN_WINDOW = 2
        self.soft_context = {
            "current_activity": "",
            "since": 0,
            "last_update": 0,
            "observation_count": 0,
        }

    def update_soft_context(self, description: str, current_time: float):
        if current_time - self.soft_context["last_update"] > 600:
            self.soft_context["current_activity"] = ""
            self.soft_context["since"] = current_time
            self.soft_context["observation_count"] = 0

        self.soft_context["last_update"] = current_time
        self.soft_context["observation_count"] += 1

        if not self.soft_context["current_activity"]:
            self.soft_context["current_activity"] = description
            self.soft_context["since"] = current_time

    def check_speech_budget(self, current_time: float) -> bool:
        self.speak_history = [
            item for item in self.speak_history
            if current_time - item < self.BUDGET_WINDOW
        ]
        if len(self.speak_history) >= self.MAX_SPEAK_IN_WINDOW:
            print(
                f"[Observer] Budget exhausted: "
                f"{len(self.speak_history)}/{self.MAX_SPEAK_IN_WINDOW} "
                f"in {self.BUDGET_WINDOW}s"
            )
            return False
        return True

    def reset_cooldown(self):
        self.last_speak_time = 0
        self.last_soft_speak_time = 0
        self.speak_history = []

    def reset_context(self):
        with self._lock:
            self.generation += 1
            self.previous_context = None
            self.context_source = None
            self.soft_context = dict(current_activity='', since=0, last_update=0, observation_count=0)

    def should_speak(self, category: str, current_time: float) -> bool:
        category = (category or "IGNORE").upper()
        if category == "IGNORE":
            return False

        if category in ("NOTICE", "SOFTSPEAK"):
            if not self.check_speech_budget(current_time):
                return False
            if category == "SOFTSPEAK":
                return random.random() < 0.10
            return False

        if category == "SPEAK":
            return self.check_speech_budget(current_time)

        return False

    def record_speak(self, category: str, current_time: float):
        self.speak_history.append(current_time)
        category = (category or "").upper()
        if category == "SPEAK":
            self.last_speak_time = current_time
        elif category == "SOFTSPEAK":
            self.last_soft_speak_time = current_time


class ObserverChangeDetector:
    def __init__(self):
        self.prev_gray = None
        self.stable_count = 0
        self.last_trigger_time = 0
        self.last_trigger_level = ""
        self.sustained_start = 0
        for key in ('analysis_width', 'analysis_height', 'pixel_diff_threshold',
                    'change_light', 'change_medium', 'change_strong', 'stable_frames'):
            setattr(self, key, CHANGE_POLICY[key])
        for key in ('min_interval', 'strong_min_interval', 'debounce', 'max_wait'):
            setattr(self, key, CHANGE_POLICY[key + '_ms'] / 1000)

    def _decode_gray(self, image_bytes: bytes):
        import cv2
        import numpy as np

        arr = np.frombuffer(image_bytes, np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return None
        resized = cv2.resize(
            frame,
            (self.analysis_width, self.analysis_height),
            interpolation=cv2.INTER_AREA,
        )
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(gray, (5, 5), 0)

    def _level(self, change_ratio: float) -> str:
        if change_ratio >= self.change_strong:
            return "strong"
        if change_ratio >= self.change_medium:
            return "medium"
        if change_ratio >= self.change_light:
            return "light"
        return "idle"

    def should_trigger(self, image_bytes: bytes, now_ts: float) -> bool:
        try:
            import cv2
            import numpy as np
            gray = self._decode_gray(image_bytes)
        except ImportError:
            raise ServiceError('observer', 'decoder_unavailable') from None
        except Exception:
            raise ServiceError('observer', 'invalid_image') from None
        if gray is None:
            raise ServiceError('observer', 'invalid_image')
        if self.prev_gray is None:
            self.prev_gray = gray
            return False

        diff = cv2.absdiff(gray, self.prev_gray)
        self.prev_gray = gray
        changed = np.count_nonzero(diff > self.pixel_diff_threshold)
        change_ratio = changed / diff.size
        level = self._level(change_ratio)

        if level == "idle":
            self.stable_count = 0
            self.sustained_start = 0
            return False

        if not self.sustained_start:
            self.sustained_start = now_ts

        if level in ("medium", "strong"):
            self.stable_count += 1
        else:
            self.stable_count = 0

        debounced = (
            self.last_trigger_level == level
            and (now_ts - self.last_trigger_time) < self.debounce
        )

        if (
            level == "strong"
            and (now_ts - self.last_trigger_time) >= self.strong_min_interval
            and not debounced
        ):
            self.last_trigger_level = level
            self.last_trigger_time = now_ts
            self.stable_count = 0
            return True

        if (
            self.stable_count >= self.stable_frames
            and (now_ts - self.last_trigger_time) >= self.min_interval
            and not debounced
        ):
            self.last_trigger_level = level
            self.last_trigger_time = now_ts
            self.stable_count = 0
            return True

        if (
            self.sustained_start
            and (now_ts - self.sustained_start) >= self.max_wait
            and (now_ts - self.last_trigger_time) >= self.min_interval
        ):
            self.last_trigger_level = level
            self.last_trigger_time = now_ts
            self.stable_count = 0
            self.sustained_start = now_ts
            return True

        return False


class ObserverPolicy:
    def decide(
        self,
        result: ObservationResult,
        observer_state: Optional[ObserverState],
        now_ts: Optional[float] = None,
        record_speak: bool = True,
    ) -> ObservationDecision:
        if result.skipped:
            return ObservationDecision("skip", "Observation skipped by change detector")
        if not result.ok:
            return ObservationDecision("error", result.message)
        if not observer_state:
            return ObservationDecision("return", "Observation ready")

        current_time = now_ts if now_ts is not None else time.monotonic()
        category = (result.category or "IGNORE").upper()
        observer_state.update_soft_context(result.description, current_time)

        if category == "IGNORE":
            return ObservationDecision("ignore", "Observation ignored")

        if observer_state.should_speak(category, current_time):
            if record_speak:
                observer_state.record_speak(category, current_time)
            return ObservationDecision("speak", f"Observer triggered {category}")

        return ObservationDecision("record", f"Observer recorded {category}")


class ObserverPipeline:
    def __init__(
        self,
        vision_service,
        change_detector: Optional[ObserverChangeDetector] = None,
        policy: Optional[ObserverPolicy] = None,
    ):
        self.vision_service = vision_service
        self.change_detector = change_detector
        self.policy = policy or ObserverPolicy()

    def observe(
        self,
        request: ObservationRequest,
        observer_state: Optional[ObserverState] = None,
        now_ts: Optional[float] = None,
        apply_change_filter: bool = True,
        use_policy: bool = True,
    ) -> tuple[ObservationResult, ObservationDecision]:
        current_time = now_ts if now_ts is not None else time.monotonic()
        check_cancelled()
        source = (request.source_type, request.source_title[:300], request.source_id[:300],
                  str((request.game_context or {}).get('name', 'General'))[:100], id(self.vision_service))
        generation = None
        if observer_state is not None:
            with observer_state._lock:
                if observer_state.context_source != source:
                    observer_state.reset_context()
                    observer_state.context_source = source
                    if self.change_detector is not None:
                        self.change_detector.prev_gray = None
                generation = observer_state.generation
                request = replace(request, previous_context=observer_state.previous_context)

        if apply_change_filter and self.change_detector:
            try:
                trigger = self.change_detector.should_trigger(request.image_bytes, current_time)
            except Exception as exc:
                error = service_error('observer', exc)
                result = ObservationResult(ok=False, source_type=request.source_type,
                    source_title=request.source_title, message=error.message,
                    error_type=error.error_type, retryable=error.retryable, decision='error')
                return result, ObservationDecision('error', result.message)
            if not trigger:
                result = ObservationResult(
                    ok=True,
                    source_type=request.source_type,
                    source_title=request.source_title,
                    skipped=True,
                    decision="skip",
                    message="No significant visual change",
                )
                return result, ObservationDecision("skip", result.message)

        result = self.analyze(request)
        check_cancelled()
        if observer_state is not None:
            with observer_state._lock:
                if observer_state.generation != generation or observer_state.context_source != source:
                    result = ObservationResult(ok=True, skipped=True, decision='skip', message='Obsolete observation discarded')
                    return result, ObservationDecision('skip', result.message)
                if result.ok:
                    observer_state.previous_context = result.description[:1000]
                if use_policy:
                    decision = self.policy.decide(result, observer_state, current_time)
                    result.decision = decision.action
                    return result, decision
        if not use_policy:
            result.decision = "return" if result.ok else "error"
            return result, ObservationDecision(result.decision, result.message)

        decision = self.policy.decide(result, observer_state, current_time)
        result.decision = decision.action
        return result, decision

    def analyze(self, request: ObservationRequest) -> ObservationResult:
        try:
            if self.vision_service is None:
                raise ServiceError('vision', 'not_configured')
            method = self.vision_service.analyze_image
            kwargs = dict(mode=request.mode, game_context=request.game_context if request.mode == 'observer' else None)
            parameters = inspect.signature(method).parameters
            if 'previous_context' in parameters or any(p.kind == p.VAR_KEYWORD for p in parameters.values()):
                kwargs['previous_context'] = request.previous_context
            raw = method(request.image_bytes, request.mime_type, **kwargs)
        except ExecutionCancelled:
            raise
        except Exception as exc:
            error = service_error('vision', exc)
            return ObservationResult(
                ok=False,
                source_type=request.source_type,
                source_title=request.source_title,
                message=error.message,
                error_type=error.error_type,
                retryable=error.retryable,
            )

        if not raw:
            return ObservationResult(
                ok=False,
                source_type=request.source_type,
                source_title=request.source_title,
                message="Vision model returned an empty result",
                error_type="empty_result",
            )

        raw_text = str(raw)

        if request.mode != "observer":
            return ObservationResult(
                ok=True,
                source_type=request.source_type,
                source_title=request.source_title,
                description=raw_text,
                category="NOTICE",
                raw=raw_text,
                message="Image analysis completed",
            )

        try:
            data = json.loads(self._clean_json(raw_text))
            if not isinstance(data, dict):
                raise json.JSONDecodeError('Expected an object', raw_text, 0)
        except json.JSONDecodeError:
            return ObservationResult(
                ok=False,
                source_type=request.source_type,
                source_title=request.source_title,
                raw=raw_text,
                message="Vision model returned invalid observer JSON",
                error_type="invalid_json",
            )

        description = str(data.get("description") or "").strip()
        category = str(data.get("category") or "IGNORE").strip().upper()
        if category not in VALID_CATEGORIES:
            category = "NOTICE"
        if not description:
            description = str(data.get("diff_analysis") or "").strip()
        if not description:
            return ObservationResult(
                ok=False,
                source_type=request.source_type,
                source_title=request.source_title,
                raw=raw_text,
                message="Observer JSON did not include a description",
                error_type="missing_description",
            )

        return ObservationResult(
            ok=True,
            source_type=request.source_type,
            source_title=request.source_title,
            description=description,
            category=category,
            raw=raw_text,
            message=f"Observer classified frame as {category}",
        )

    def _clean_json(self, text: str) -> str:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.replace("```json", "", 1)
            cleaned = cleaned.replace("```JSON", "", 1)
            cleaned = cleaned.replace("```", "")
        return cleaned.strip()
