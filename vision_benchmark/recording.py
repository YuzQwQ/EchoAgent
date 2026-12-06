"""Real-clock, owned native observation recording; not a logical replay stream."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import time
from pathlib import Path

from .config import canonical_hash
from .corpus import _checkpoint
from .corpus_catalog import control, scene
from .dataset import asset_path, image_evidence, read_json, write_new_json


class WallClock:
    def now_ns(self):
        return time.monotonic_ns()

    def wait_until(self, target_ns, cancelled):
        while self.now_ns() < target_ns:
            if cancelled.wait(min(.05, (target_ns - self.now_ns()) / 1_000_000_000)):
                raise RuntimeError("owned_recording_cancelled")


def observation_schedule(duration_ms: int) -> list[dict]:
    states = [
        ("idle", "Workspace idle", "No error.", "No task is running.", "Start preview"),
        ("running", "Task running", "No error.", "Progress: 25 percent.", "Pause"),
        ("completed", "Task completed", "No error.", "Progress: 100 percent. Output is ready.", "View result"),
        ("validation-error", "Validation failed", "Required field: project name.", "Correct the missing field before retrying.", "Review form"),
        ("retrying", "Retry in progress", "Previous validation issue has been corrected.", "Progress: 10 percent.", "Pause"),
        ("progress", "Task running", "No error.", "Progress increased to 60 percent.", "Pause"),
        ("paused", "Task paused", "Paused by operator. No error.", "Processing will continue after resuming.", "Resume"),
    ]
    sequence = [0, 1, 2, 0, 3, 4, 5, 2, 0, 6, 1, 2, 0, 3, 4, 2, 0, 6, 1, 2]
    schedule = []
    for index, offset in enumerate(range(0, duration_ms, 30_000)):
        key, state, error, detail, action = states[sequence[index % len(sequence)]]
        schedule.append({"phase": index, "planned_ms": offset, "event_type": key,
                         "scene": scene("Continuous observation", index + 1001, [
                             control("state", state, [40, 120, 810, 40]),
                             control("error", error, [40, 192, 810, 50]),
                             control("detail", "Local test workspace: Orchard\r\n" + detail, [40, 285, 810, 150], "edit"),
                             control("action", action, [620, 490, 230, 42], "button")])})
    return schedule


def record_owned(output: Path, *, allow_own_window_recording: bool, duration_seconds: int = 600,
                 interval_ms: int = 1000) -> dict:
    if not allow_own_window_recording:
        raise ValueError("explicit_owned_recording_required")
    if type(duration_seconds) is not int or not 600 <= duration_seconds <= 900:
        raise ValueError("recording_requires_10_15_minutes")
    if type(interval_ms) is not int or not 250 <= interval_ms <= 5000:
        raise ValueError("invalid_recording_interval")
    from .native_corpus_window import NativeCorpusWindow
    return _record(output, duration_seconds * 1000, interval_ms,
                   lambda: NativeCorpusWindow(background_capture=True), WallClock(), test_only=False)


def _record(output: Path, duration_ms: int, interval_ms: int, window_factory, clock, *, test_only: bool) -> dict:
    """The injectable runner is for unit tests; the CLI always uses the real clock/window."""
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    planned = math.ceil(duration_ms / interval_ms)
    schedule = observation_schedule(duration_ms)
    record = {"schema_version": 1, "kind": "owned_native_observation_recording",
              "status": "recording", "test_only": test_only, "origin": "controlled_native_application",
              "clock": "monotonic_ns", "planned_duration_ms": duration_ms, "capture_interval_ms": interval_ms,
              "planned_slots": planned, "started_ns": None, "ended_ns": None,
              "platform": platform.platform(), "collector_pid": os.getpid(),
              "schedule_sha256": canonical_hash(schedule), "phases": [], "slots": [], "assets": {},
              "source_code_sha256": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                     for name in ("recording.py", "native_corpus_window.py", "corpus_catalog.py")},
              "window_closed": False, "model_calls": 0, "native_input_dispatches": 0,
              "signals": [], "review": {"reviewer": "", "approved": False, "notes": ""},
              "formal_run_allowed": False}
    progress = output / "progress.json"
    window, failure = None, None
    try:
        window = window_factory()
        observed = window.present(schedule[0]["scene"])
        if observed["pid"] != os.getpid() or observed.get("background_capture") is not True:
            raise ValueError("recording_requires_owned_background_window")
        record["started_ns"] = clock.now_ns()
        record["phases"].append({"phase": 0, "planned_ms": 0, "event_type": schedule[0]["event_type"],
                                  "present_started_ns": record["started_ns"], "presented_ns": record["started_ns"]})
        current_phase = 0
        with (output / "slots.jsonl").open("x", encoding="utf-8") as ledger:
            for slot in range(planned):
                scheduled = record["started_ns"] + slot * interval_ms * 1_000_000
                clock.wait_until(scheduled, window.cancelled)
                now = clock.now_ns()
                row = {"slot": slot, "scheduled_ns": scheduled, "status": "missed",
                       "capture_started_ns": None, "capture_finished_ns": None, "available_ns": None,
                       "lateness_ns": now - scheduled, "image": None}
                if now < scheduled + interval_ms * 1_000_000:
                    phase_index = min((now - record["started_ns"]) // 30_000_000_000, len(schedule) - 1)
                    if phase_index != current_phase:
                        before = clock.now_ns()
                        observed = window.present(schedule[phase_index]["scene"])
                        record["phases"].append({"phase": phase_index, "planned_ms": schedule[phase_index]["planned_ms"],
                                                 "event_type": schedule[phase_index]["event_type"],
                                                 "present_started_ns": before, "presented_ns": clock.now_ns()})
                        current_phase = phase_index
                    row.update(status="capture_failed", phase=current_phase, window=observed,
                               capture_started_ns=clock.now_ns())
                    try:
                        png = window.capture()
                        row["capture_finished_ns"] = clock.now_ns()
                        name = f"images/frame-{slot:05d}.png"
                        path = asset_path(output, name)
                        path.write_bytes(png)
                        image = image_evidence(path)
                        if image["size"] != [900, 620]:
                            raise ValueError("recording_image_size_changed")
                        record["assets"][name] = image
                        row.update(status="captured", image=name, available_ns=clock.now_ns())
                    except BaseException as exc:
                        row["capture_finished_ns"] = clock.now_ns()
                        row["error_type"] = type(exc).__name__
                        record["slots"].append(row)
                        ledger.write(json.dumps(row) + "\n")
                        ledger.flush()
                        raise  # Window identity failures must stop, not switch targets.
                record["slots"].append(row)
                ledger.write(json.dumps(row) + "\n")
                ledger.flush()
                _checkpoint(progress, {"status": "recording", "planned_slots": planned,
                                       "attempted_slots": len(record["slots"]),
                                       "captured_slots": sum(item["status"] == "captured" for item in record["slots"]),
                                       "elapsed_ms": (clock.now_ns() - record["started_ns"]) // 1_000_000,
                                       "latest_slot": row, "model_calls": 0, "native_input_dispatches": 0})
        # Recording covers the complete wall-clock horizon, not just the last start.
        clock.wait_until(record["started_ns"] + duration_ms * 1_000_000, window.cancelled)
        record["status"] = "recorded_pending_review"
    except BaseException as exc:
        failure = exc
        record.update(status="interrupted", error_type=type(exc).__name__)
    finally:
        record["ended_ns"] = clock.now_ns()
        try:
            if window is not None:
                window.close()
            record["window_closed"] = True
        except BaseException as exc:
            failure = exc
            record.update(status="cleanup_failed", cleanup_error_type=type(exc).__name__)
        record["summary"] = summarize(record)
        if record["status"] == "recorded_pending_review" and record["summary"]["missing_slots"]:
            record["status"] = "recorded_with_gaps_pending_review"
        record["recording_sha256"] = canonical_hash(record)
        write_new_json(output / "recording.json", record)
        _checkpoint(progress, {"status": record["status"], "summary": record["summary"],
                               "recording_sha256": record["recording_sha256"], "window_closed": record["window_closed"]})
    if failure:
        raise failure
    return {"status": record["status"], "recording_sha256": record["recording_sha256"],
            "summary": record["summary"], "window_closed": record["window_closed"],
            "model_calls": 0, "native_input_dispatches": 0, "formal_run_allowed": False}


def summarize(record: dict) -> dict:
    captured = [row for row in record["slots"] if row["status"] == "captured"]
    start, end = record["started_ns"], record["ended_ns"]
    return {"planned_slots": record["planned_slots"], "attempted_slots": len(record["slots"]),
            "captured_slots": len(captured), "missing_slots": record["planned_slots"] - len(captured),
            "missed_slots": sum(row["status"] == "missed" for row in record["slots"]),
            "failed_slots": sum(row["status"] == "capture_failed" for row in record["slots"]),
            "not_attempted_slots": record["planned_slots"] - len(record["slots"]),
            "actual_duration_ms": (end - start) / 1_000_000 if start is not None else None,
            "max_start_lateness_ms": max(((row["capture_started_ns"] - row["scheduled_ns"]) / 1_000_000
                                           for row in captured), default=None),
            "max_capture_ms": max(((row["capture_finished_ns"] - row["capture_started_ns"]) / 1_000_000
                                    for row in captured), default=None),
            "unique_pixel_frames": len({record["assets"][row["image"]]["pixel_sha256"] for row in captured}),
            "actual_scene_transitions": max(0, len(record["phases"]) - 1)}


def check_recording(root: Path) -> dict:
    record = read_json(root / "recording.json")
    declared = record.get("recording_sha256")
    if declared != canonical_hash({key: value for key, value in record.items() if key != "recording_sha256"}):
        raise ValueError("recording_hash_mismatch")
    if (record["kind"] != "owned_native_observation_recording" or record["clock"] != "monotonic_ns"
            or type(record["planned_duration_ms"]) is not int or record["planned_duration_ms"] <= 0
            or type(record["capture_interval_ms"]) is not int or record["capture_interval_ms"] <= 0
            or record["planned_slots"] != math.ceil(record["planned_duration_ms"] / record["capture_interval_ms"])
            or record["formal_run_allowed"] is not False or record["model_calls"] != 0 or record["native_input_dispatches"] != 0):
        raise ValueError("invalid_recording_contract")
    names, previous_available = set(), -1
    for index, row in enumerate(record["slots"]):
        if row["slot"] != index or index >= record["planned_slots"] or row["scheduled_ns"] != record["started_ns"] + index * record["capture_interval_ms"] * 1_000_000:
            raise ValueError("recording_slot_schedule_changed")
        if row["status"] == "captured":
            if not row["scheduled_ns"] <= row["capture_started_ns"] <= row["capture_finished_ns"] <= row["available_ns"] <= record["ended_ns"]:
                raise ValueError("invalid_measured_capture_times")
            if row["available_ns"] <= previous_available or row["window"]["pid"] != record["collector_pid"] or row["window"].get("background_capture") is not True:
                raise ValueError("recorded_frame_identity_or_order_changed")
            previous_available = row["available_ns"]
            if row["image"] in names:
                raise ValueError("recording_reused_image_for_slot")
            names.add(row["image"])
        elif row["status"] not in {"missed", "capture_failed"} or row["image"] is not None:
            raise ValueError("invalid_missing_slot")
    if names != record["assets"].keys() or summarize(record) != record["summary"]:
        raise ValueError("recording_assets_or_summary_changed")
    for name, expected in record["assets"].items():
        if image_evidence(asset_path(root, name)) != expected:
            raise ValueError("recording_image_changed")
    return {"status": "validated_pending_review", "recording_status": record["status"],
            "recording_sha256": declared, "test_only": record["test_only"], "summary": record["summary"],
            "human_reviewed": record["review"]["approved"], "formal_run_allowed": False,
            "model_calls": 0, "native_input_dispatches": 0}
