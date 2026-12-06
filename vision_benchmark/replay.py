"""Deterministic, offline observation replay. No model, desktop or business imports.

The scripted observer is deliberately a test double. Its replies are fixed before
running either policy; event truth is read only by the post-run scorer.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw
from pydantic import Field, model_validator

from .config import canonical_hash
from .dataset import StrictModel, asset_path, image_evidence, read_json, write_new_json


class Frame(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    t_ms: int = Field(ge=0)
    image: str


class Signal(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    t_ms: int = Field(ge=0)
    kind: Literal["window_changed", "uia_changed"]
    authorized: bool


class Event(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    event_type: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    deadline_ms: int = Field(gt=0)
    # 'both' means visible through either modality, not joint evidence required.
    modality: Literal["vision", "window", "both"]

    @model_validator(mode="after")
    def time_window(self):
        if not self.start_ms < self.end_ms <= self.deadline_ms:
            raise ValueError("invalid_event_window")
        return self


class StreamReview(StrictModel):
    origin: Literal["synthetic", "recorded_test_window", "recorded_opt_in_application"]
    reviewer: str = Field(min_length=1, max_length=100)
    privacy_checked: bool
    capture_complete: bool
    notes: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def reviewed(self):
        if not self.reviewer.strip() or not self.notes.strip() or not self.privacy_checked or not self.capture_complete:
            raise ValueError("stream_review_required")
        return self


class Stream(StrictModel):
    schema_version: int = Field(ge=1, le=1)
    kind: Literal["observation_tooling_stream", "observation_candidate_stream"]
    duration_ms: int = Field(ge=1, le=3_600_000)
    capture_interval_ms: int = Field(ge=1, le=5000)
    frames: list[Frame] = Field(min_length=1, max_length=100_000)
    assets: dict[str, dict] = Field(min_length=1)
    signals: list[Signal] = Field(max_length=100_000)
    events: list[Event] = Field(max_length=10_000)
    review: StreamReview
    stream_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def complete_timeline(self):
        expected_count = math.ceil(self.duration_ms / self.capture_interval_ms)
        if len(self.frames) != expected_count or any(
            frame.t_ms != index * self.capture_interval_ms for index, frame in enumerate(self.frames)
        ):
            raise ValueError("incomplete_capture_timeline")
        for items in (self.frames, self.signals, self.events):
            if len({item.id for item in items}) != len(items):
                raise ValueError("duplicate_stream_id")
        if any(signal.t_ms >= self.duration_ms for signal in self.signals):
            raise ValueError("signal_outside_stream")
        if any(event.deadline_ms > self.duration_ms for event in self.events):
            raise ValueError("event_outside_stream")
        if self.kind == "observation_candidate_stream" and (
            not 600_000 <= self.duration_ms <= 900_000 or self.review.origin == "synthetic"
        ):
            raise ValueError("candidate_requires_reviewed_10_15_minute_recording")
        return self


def load_stream(root: Path) -> Stream:
    raw = read_json(root / "stream.json")
    if raw.get("stream_sha256") != canonical_hash({key: value for key, value in raw.items() if key != "stream_sha256"}):
        raise ValueError("stream_hash_mismatch")
    stream = Stream.model_validate(raw)
    if {frame.image for frame in stream.frames} != stream.assets.keys():
        raise ValueError("stream_asset_set_mismatch")
    for name, evidence in stream.assets.items():
        if image_evidence(asset_path(root, name)) != evidence:
            raise ValueError("stream_image_hash_mismatch")
    sizes = {tuple(evidence["size"]) for evidence in stream.assets.values()}
    if len(sizes) != 1:
        raise ValueError("fixed_capture_size_required")
    return stream


class Alert(StrictModel):
    event_type: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    modality: Literal["vision", "window"] = "vision"
    required_signal: Literal["window_changed", "uia_changed"] | None = None

    @model_validator(mode="after")
    def signal_contract(self):
        if (self.modality == "window") != (self.required_signal is not None):
            raise ValueError("window_alert_requires_input_signal_kind")
        return self


class Reply(StrictModel):
    latency_ms: int = Field(ge=0, le=3_600_000)
    status: Literal["ok", "timeout", "service_error", "format_failure", "missing_response"] = "ok"
    alerts: list[Alert] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def error_has_no_alerts(self):
        if self.status != "ok" and self.alerts:
            raise ValueError("failed_reply_contains_alerts")
        return self


class Script(StrictModel):
    schema_version: int = Field(ge=1, le=1)
    kind: Literal["scripted_observer_test_double"]
    stream_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    default: Reply
    by_frame: dict[str, Reply] = Field(default_factory=dict)


class ReplayConfig(StrictModel):
    periodic_interval_ms: int = Field(default=5000, ge=1, le=60_000)
    min_trigger_interval_ms: int = Field(default=1000, ge=0, le=60_000)
    max_frame_age_ms: int = Field(default=2000, ge=0, le=60_000)
    max_result_age_ms: int = Field(default=5000, ge=0, le=60_000)
    max_signal_age_ms: int = Field(default=5000, ge=0, le=60_000)
    request_timeout_ms: int = Field(default=30_000, ge=1, le=60_000)
    modality: Literal["vision", "vision_window"] = "vision"


def load_script(path: Path, stream: Stream) -> Script:
    script = Script.model_validate(read_json(path))
    if script.stream_sha256 != stream.stream_sha256:
        raise ValueError("script_stream_mismatch")
    if not script.by_frame.keys() <= {frame.id for frame in stream.frames}:
        raise ValueError("script_unknown_frame")
    return script


def _distribution(values: list[int]) -> dict:
    ordered = sorted(values)
    return {"sample_count": len(values), "method": "nearest_rank",
            "p50_ms": ordered[math.ceil(len(values) * .50) - 1] if values else None,
            "p95_ms": ordered[math.ceil(len(values) * .95) - 1] if values else None}


def _ratio(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def _score(stream: Stream, alerts: list[dict], modality: str) -> dict:
    eligible = sorted([event for event in stream.events if modality == "vision_window" or event.modality != "window"],
                      key=lambda event: (event.deadline_ms, event.start_ms, event.id))
    unavailable = [event.id for event in stream.events if event not in eligible]
    matches, emitted, matched = [], [], set()
    for alert in alerts:  # Emission order (completion, request order, alert index).
        candidates = [event for event in eligible if event.event_type == alert["event_type"]
                      and (event.modality == "both" or event.modality == alert["modality"])
                      and event.start_ms <= alert["evidence_ms"] < event.end_ms]
        valid = [event for event in candidates if event.id not in matched and alert["emitted_ms"] <= event.deadline_ms]
        if valid:
            event = valid[0]
            matched.add(event.id)
            matches.append({"event_id": event.id, "alert_id": alert["id"],
                            "delay_ms": alert["emitted_ms"] - event.start_ms})
            emitted.append(alert | {"match": event.id, "classification": "matched"})
        else:
            reason = "duplicate" if any(event.id in matched for event in candidates) else (
                "late" if candidates else "unmatched")
            emitted.append(alert | {"match": None, "classification": reason})
    false = [alert for alert in emitted if alert["match"] is None]
    return {"event_recall": _ratio(len(matches), len(eligible)),
            "not_observable_event_ids": unavailable,
            "missed_event_ids": [event.id for event in eligible if event.id not in matched],
            "detection_delay": _distribution([match["delay_ms"] for match in matches]),
            "false_alerts": len(false), "false_alerts_per_hour": len(false) * 3_600_000 / stream.duration_ms,
            "observation_duration_ms": stream.duration_ms,
            "false_alert_classes": dict(Counter(alert["classification"] for alert in false)),
            "matching_rule": "one_to_one_earliest_deadline_start_id; evidence_in_half_open_visibility; emitted_at_or_before_deadline",
            "matches": matches, "alerts": emitted}


def run_policy(stream: Stream, script: Script, config: ReplayConfig, policy: str) -> dict:
    """Run a logical-clock scheduler. No event truth is used before _score()."""
    if policy not in {"periodic", "event"}:
        raise ValueError("unknown_replay_policy")
    if script.stream_sha256 != stream.stream_sha256 or not script.by_frame.keys() <= {frame.id for frame in stream.frames}:
        raise ValueError("script_stream_mismatch")
    if math.ceil(stream.duration_ms / config.periodic_interval_ms) > 100_000:
        raise ValueError("replay_tick_budget_exceeded")
    frame_times = {frame.t_ms: frame for frame in stream.frames}
    signals_at = {}
    for signal in stream.signals:
        signals_at.setdefault(signal.t_ms, []).append(signal)
    ticks = set(range(0, stream.duration_ms, config.periodic_interval_ms)) if policy == "periodic" else set()
    timeline = sorted(set(frame_times) | set(signals_at) | ticks | {stream.duration_ms})
    position, active, pending, latest, previous_pixel = 0, None, None, None, None
    last_offer, last_start = -math.inf, -1
    available_signals, calls, emitted, queue_events, suppressed = [], [], [], [], []
    counters = Counter(frames_ingested=0, signals_ingested=0, unauthorized_signals_ignored=0,
                       trigger_offers=0, cooldown_suppressed=0, pending_replaced=0,
                       stale_frames_dropped=0, stale_results_dropped=0, pending_at_end_dropped=0,
                       script_alert_conditions_not_met=0)
    while position < len(timeline) or active:
        next_input = timeline[position] if position < len(timeline) else math.inf
        now = min(next_input, active["finish_ms"] if active else math.inf)
        if now > stream.duration_ms:
            now = stream.duration_ms
        # Completion happens before ingress, but pending dispatch happens after it.
        if active and active["finish_ms"] <= now:
            call = active["call"]
            call["finished_ms"] = now
            call["elapsed_ms"] = now - call["started_ms"]
            call["status"] = active["status"]
            if call["status"] == "ok":
                if now - call["frame_t_ms"] > config.max_result_age_ms:
                    call["status"] = "stale_result"
                    counters["stale_results_dropped"] += 1
                    suppressed.extend(alert | {"call_id": call["id"], "reason": "stale_result"} for alert in active["alerts"])
                else:
                    for index, alert in enumerate(active["alerts"]):
                        emitted.append(alert | {"id": f"{call['id']}-alert-{index}", "call_id": call["id"], "emitted_ms": now})
            active = None
        if now == stream.duration_ms:
            if active:
                call = active["call"]
                call.update(status="cutoff", finished_ms=None, elapsed_ms=now - call["started_ms"])
                active = None
            if pending:
                counters["pending_at_end_dropped"] += 1
                queue_events.append({"t_ms": now, "frame_id": pending["frame"].id, "reason": "stream_ended"})
                pending = None
            break
        reasons = []
        if next_input == now:
            position += 1
            if now in frame_times:
                latest = frame_times[now]
                counters["frames_ingested"] += 1
                pixel = stream.assets[latest.image]["pixel_sha256"]
                if policy == "event" and pixel != previous_pixel:
                    reasons.append("initial_frame" if previous_pixel is None else "pixel_change")
                previous_pixel = pixel
            for signal in signals_at.get(now, []):
                counters["signals_ingested"] += 1
                if not signal.authorized:
                    counters["unauthorized_signals_ignored"] += 1
                    continue
                available_signals.append(signal)
                if config.modality == "vision_window" and policy == "event":
                    reasons.append(signal.kind)
            if now in ticks:
                reasons.append("periodic_tick")
        if reasons and latest is not None:
            if policy == "event" and now - last_offer < config.min_trigger_interval_ms:
                counters["cooldown_suppressed"] += 1
            else:
                last_offer = now
                counters["trigger_offers"] += 1
                if pending:
                    counters["pending_replaced"] += 1
                    queue_events.append({"t_ms": now, "frame_id": pending["frame"].id, "reason": "replaced_by_newer_trigger"})
                pending = {"frame": latest, "offered_ms": now, "reasons": sorted(set(reasons))}
        if active is None and pending:
            frame = pending["frame"]
            if now - frame.t_ms > config.max_frame_age_ms:
                counters["stale_frames_dropped"] += 1
                queue_events.append({"t_ms": now, "frame_id": frame.id, "reason": "frame_expired_before_start"})
                pending = None
                continue
            inputs = [signal for signal in available_signals if signal.t_ms > last_start
                      and now - signal.t_ms <= config.max_signal_age_ms] if config.modality == "vision_window" else []
            reply = script.by_frame.get(frame.id, script.default)
            call = {"id": f"call-{len(calls):06d}", "frame_id": frame.id, "frame_t_ms": frame.t_ms,
                    "offered_ms": pending["offered_ms"], "started_ms": now,
                    "queue_delay_ms": now - pending["offered_ms"], "input_age_ms": now - frame.t_ms,
                    "signal_ids": [signal.id for signal in inputs], "reasons": pending["reasons"],
                    "status": "in_flight", "finished_ms": None, "elapsed_ms": None}
            alerts = []
            for alert in reply.alerts:
                if alert.modality == "window":
                    evidence = [signal.t_ms for signal in inputs if signal.kind == alert.required_signal]
                    if not evidence:
                        counters["script_alert_conditions_not_met"] += 1
                        continue  # Test double's explicit input-signal condition was not met.
                    evidence_ms = max(evidence)
                else:
                    evidence_ms = frame.t_ms
                alerts.append({"event_type": alert.event_type, "modality": alert.modality, "evidence_ms": evidence_ms})
            calls.append(call)
            service_ms = config.request_timeout_ms if reply.status in {"timeout", "missing_response"} else min(
                reply.latency_ms, config.request_timeout_ms)
            status = reply.status if reply.status in {"timeout", "missing_response"} else (
                "timeout" if reply.latency_ms > config.request_timeout_ms else reply.status)
            active = {"call": call, "finish_ms": now + service_ms,
                      "status": status,
                      "alerts": alerts}
            last_start = now
            pending = None
    return {"policy": policy, "simulated_vlm_calls": len(calls), "actual_model_calls": 0,
            "max_in_flight": 1 if calls else 0, "pending_capacity": 1,
            "counters": dict(counters), "call_outcomes": dict(Counter(call["status"] for call in calls)),
            "queue_delay": _distribution([call["queue_delay_ms"] for call in calls]),
            "logical_request_latency": _distribution([call["elapsed_ms"] for call in calls if call["finished_ms"] is not None]) | {
                "scope": "dispatch_to_completion; excludes queue; includes failures; excludes cutoff"},
            "logical_end_to_end_latency": _distribution([call["finished_ms"] - call["offered_ms"]
                                                         for call in calls if call["finished_ms"] is not None]),
            "calls": calls, "queue_events": queue_events, "suppressed_alerts": suppressed,
            "score": _score(stream, emitted, config.modality)}


def replay(stream_root: Path, script_path: Path, config_path: Path) -> dict:
    stream = load_stream(stream_root)
    script = load_script(script_path, stream)
    config = ReplayConfig.model_validate(read_json(config_path))
    runs = {policy: run_policy(stream, script, config, policy) for policy in ("periodic", "event")}
    periodic, event = (runs[policy]["simulated_vlm_calls"] for policy in ("periodic", "event"))
    return {"schema_version": 1, "kind": "observation_replay_tooling", "status": "preparation_only",
            "stream_kind": stream.kind, "stream_sha256": stream.stream_sha256,
            "script_sha256": canonical_hash(script.model_dump()), "configuration": config.model_dump(),
            "config_sha256": canonical_hash(config.model_dump()),
            "code_sha256": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                            for name in ("replay.py", "dataset.py", "config.py")},
            "clock": "logical_ms; injected service durations; no wall-clock performance measurement",
            "frame_count": len(stream.frames), "duration_ms": stream.duration_ms,
            "capture_interval_ms": stream.capture_interval_ms,
            "all_frame_slots_verified": True, "runs": runs,
            "simulated_call_reduction_vs_periodic": (periodic - event) / periodic if periodic else None,
            "actual_model_calls": 0, "native_input_dispatches": 0, "screenshots_captured": 0,
            "model_quality_evaluated": False, "formal_run_allowed": False}


def make_replay_fixture(root: Path) -> dict:
    """720 complete one-second slots; six compact synthetic PNGs may be reused."""
    root.mkdir(parents=True, exist_ok=False)
    (root / "images").mkdir()
    assets = {}
    for index, color in enumerate(("#1d2534", "#23664d", "#704924", "#503872", "#234d70", "#703030")):
        image = Image.new("RGB", (160, 90), color)
        ImageDraw.Draw(image).text((8, 8), f"Replay tooling state {index}", fill="white")
        name = f"images/state-{index}.png"
        image.save(root / name)
        assets[name] = image_evidence(root / name)
    frames = []
    for index in range(720):
        state = 1 if 10 <= index < 14 else (2 + index % 4 if 100 <= index <= 110 else (
            5 if index == 200 else 3 if 400 <= index < 404 else 2 if index == 500 else
            4 if index == 600 else 1 if index == 650 else 4 if index >= 719 else 0))
        frames.append({"id": f"frame-{index:04d}", "t_ms": index * 1000, "image": f"images/state-{state}.png"})
    stream = {"schema_version": 1, "kind": "observation_tooling_stream", "duration_ms": 720_000,
              "capture_interval_ms": 1000, "frames": frames, "assets": assets,
              "signals": [{"id": "authorized-window", "t_ms": 300_000, "kind": "window_changed", "authorized": True},
                          {"id": "unauthorized-uia", "t_ms": 350_000, "kind": "uia_changed", "authorized": False}],
              "events": [{"id": "toast", "event_type": "toast", "start_ms": 10_000, "end_ms": 14_000, "deadline_ms": 20_000, "modality": "vision"},
                         {"id": "busy", "event_type": "busy", "start_ms": 100_000, "end_ms": 111_000, "deadline_ms": 120_000, "modality": "vision"},
                         {"id": "window", "event_type": "window", "start_ms": 300_000, "end_ms": 301_000, "deadline_ms": 310_000, "modality": "window"},
                         {"id": "error", "event_type": "error", "start_ms": 400_000, "end_ms": 404_000, "deadline_ms": 410_000, "modality": "vision"},
                         {"id": "tail", "event_type": "tail", "start_ms": 719_000, "end_ms": 720_000, "deadline_ms": 720_000, "modality": "vision"}],
              "review": {"origin": "synthetic", "reviewer": "fixture-generator", "privacy_checked": True,
                         "capture_complete": True, "notes": "Synthetic scheduler test only; no real recording or model inference."}}
    # All generated PNGs must be referenced; state 5 appears during the burst.
    stream["stream_sha256"] = canonical_hash(stream)
    write_new_json(root / "stream.json", stream)
    entries = {"frame-0010": {"latency_ms": 800, "alerts": [{"event_type": "toast"}, {"event_type": "toast"}]},
               "frame-0300": {"latency_ms": 800, "alerts": [{"event_type": "window", "modality": "window", "required_signal": "window_changed"}]},
               "frame-0200": {"latency_ms": 8000, "alerts": [{"event_type": "discarded-phantom"}]},
               "frame-0400": {"latency_ms": 40_000},
               "frame-0500": {"latency_ms": 500, "status": "service_error"},
               "frame-0600": {"latency_ms": 500, "status": "format_failure"},
               "frame-0650": {"latency_ms": 0, "status": "missing_response"},
               "frame-0719": {"latency_ms": 5000, "alerts": [{"event_type": "tail"}]}}
    for index in range(100, 111):
        entries[f"frame-{index:04d}"] = {"latency_ms": 4000, "alerts": [{"event_type": "busy"}]}
    script = {"schema_version": 1, "kind": "scripted_observer_test_double", "stream_sha256": stream["stream_sha256"],
              "default": {"latency_ms": 800, "alerts": []}, "by_frame": entries}
    write_new_json(root / "observer.json", script)
    write_new_json(root / "config-vision.json", ReplayConfig().model_dump())
    write_new_json(root / "config-window.json", ReplayConfig(modality="vision_window").model_dump())
    load_script(root / "observer.json", load_stream(root))
    return {"status": "fixture_generated", "kind": "observation_tooling_stream", "frame_count": 720,
            "duration_ms": 720_000, "stream_sha256": stream["stream_sha256"],
            "actual_model_calls": 0, "native_input_dispatches": 0, "model_quality_evaluated": False}
