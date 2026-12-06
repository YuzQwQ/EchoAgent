"""Offline stream/scheduler regression tests; all images and replies are test doubles."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from PIL import Image

from vision_benchmark.config import canonical_hash
from vision_benchmark.dataset import image_evidence
from vision_benchmark.replay import (
    Alert,
    ReplayConfig,
    Reply,
    Script,
    make_replay_fixture,
    load_script,
    load_stream,
    replay,
    run_policy,
)


class ReplayTestCase(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write_stream(self, *, states=None, duration=3000, interval=1000, signals=None, events=None):
        """Create every capture slot explicitly, with tiny PNGs unrelated to GUI fixtures."""
        count = (duration + interval - 1) // interval
        states = states if states is not None else [0] * count
        assets = {}
        for state in sorted(set(states)):
            name = f"images/state-{state}.png"
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            Image.new("RGB", (4, 3), (state * 31 % 256, state * 67 % 256, state * 97 % 256)).save(path)
            assets[name] = image_evidence(path)
        raw = {
            "schema_version": 1,
            "kind": "observation_tooling_stream",
            "duration_ms": duration,
            "capture_interval_ms": interval,
            "frames": [{"id": f"frame-{index}", "t_ms": index * interval,
                        "image": f"images/state-{state}.png"} for index, state in enumerate(states)],
            "assets": assets,
            "signals": signals or [],
            "events": events or [],
            "review": {"origin": "synthetic", "reviewer": "unittest", "privacy_checked": True,
                       "capture_complete": True, "notes": "Tiny explicit offline scheduler test double."},
        }
        self.save_stream(raw)
        return raw

    def save_stream(self, raw):
        raw["stream_sha256"] = canonical_hash({key: value for key, value in raw.items()
                                                if key != "stream_sha256"})
        (self.root / "stream.json").write_text(json.dumps(raw), encoding="utf-8")

    def script(self, stream, *, latency=0, status="ok", alerts=None, by_frame=None):
        return Script.model_validate({
            "schema_version": 1,
            "kind": "scripted_observer_test_double",
            "stream_sha256": stream.stream_sha256,
            "default": {"latency_ms": latency, "status": status, "alerts": alerts or []},
            "by_frame": by_frame or {},
        })

    def config(self, **values):
        options = {"periodic_interval_ms": 1000, "min_trigger_interval_ms": 0,
                   "max_frame_age_ms": 60_000, "max_result_age_ms": 60_000}
        options.update(values)
        return ReplayConfig(**options)

    @staticmethod
    def signal(signal_id, t_ms, *, authorized=True, kind="window_changed"):
        return {"id": signal_id, "t_ms": t_ms, "kind": kind, "authorized": authorized}

    @staticmethod
    def event(event_id="notice", *, event_type="notice", start=0, end=1000, deadline=2000,
              modality="vision"):
        return {"id": event_id, "event_type": event_type, "start_ms": start,
                "end_ms": end, "deadline_ms": deadline, "modality": modality}

    def test_capture_timeline_includes_all_slots_and_final_partial_interval(self):
        self.write_stream(states=[0, 1, 1], duration=2501)
        stream = load_stream(self.root)
        self.assertEqual([frame.t_ms for frame in stream.frames], [0, 1000, 2000])
        self.assertEqual(stream.duration_ms, 2501)

    def test_missing_reordered_shifted_and_duplicate_frames_are_rejected(self):
        original = self.write_stream(states=[0, 1, 2])
        for mutation in ("missing", "reordered", "shifted", "duplicate"):
            with self.subTest(mutation=mutation):
                raw = deepcopy(original)
                if mutation == "missing":
                    raw["frames"].pop(1)
                elif mutation == "reordered":
                    raw["frames"][1], raw["frames"][2] = raw["frames"][2], raw["frames"][1]
                elif mutation == "shifted":
                    raw["frames"][1]["t_ms"] = 1001
                else:
                    raw["frames"][1]["id"] = raw["frames"][0]["id"]
                self.save_stream(raw)
                with self.assertRaises(ValueError):
                    load_stream(self.root)

    def test_manifest_hash_and_png_file_hash_are_verified_independently(self):
        raw = self.write_stream()
        raw["duration_ms"] = 3001
        (self.root / "stream.json").write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stream_hash_mismatch"):
            load_stream(self.root)
        raw["duration_ms"] = 3000
        self.save_stream(raw)
        Image.new("RGB", (4, 3), "red").save(self.root / "images/state-0.png")
        with self.assertRaisesRegex(ValueError, "stream_image_hash_mismatch"):
            load_stream(self.root)

    def test_asset_reference_set_and_fixed_image_size_are_required(self):
        raw = self.write_stream(states=[0, 1, 1])
        original = deepcopy(raw)
        raw["frames"][0]["image"] = "images/missing.png"
        self.save_stream(raw)
        with self.assertRaisesRegex(ValueError, "stream_asset_set_mismatch"):
            load_stream(self.root)
        raw = deepcopy(original)
        Image.new("RGB", (5, 3), "red").save(self.root / "images/state-1.png")
        raw["assets"]["images/state-1.png"] = image_evidence(self.root / "images/state-1.png")
        self.save_stream(raw)
        with self.assertRaisesRegex(ValueError, "fixed_capture_size_required"):
            load_stream(self.root)

    def test_asset_paths_cannot_escape_stream_root(self):
        raw = self.write_stream()
        evidence = raw["assets"].pop("images/state-0.png")
        raw["assets"]["../outside.png"] = evidence
        for frame in raw["frames"]:
            frame["image"] = "../outside.png"
        self.save_stream(raw)
        with self.assertRaisesRegex(ValueError, "invalid_asset_path"):
            load_stream(self.root)

    def test_candidate_stream_requires_recorded_review_and_ten_to_fifteen_minutes(self):
        raw = self.write_stream(duration=600_000, interval=5000)
        raw["kind"] = "observation_candidate_stream"
        self.save_stream(raw)
        with self.assertRaisesRegex(ValueError, "candidate_requires_reviewed"):
            load_stream(self.root)
        raw["review"]["origin"] = "recorded_test_window"
        self.save_stream(raw)
        self.assertEqual(load_stream(self.root).duration_ms, 600_000)
        raw["review"]["capture_complete"] = False
        self.save_stream(raw)
        with self.assertRaisesRegex(ValueError, "stream_review_required"):
            load_stream(self.root)
        raw["review"]["capture_complete"] = True
        raw["duration_ms"] = 599_999
        self.save_stream(raw)
        with self.assertRaisesRegex(ValueError, "candidate_requires_reviewed"):
            load_stream(self.root)

    def test_signal_and_truth_timestamps_must_fit_stream(self):
        original = self.write_stream()
        for field, values in (
            ("signals", [self.signal("outside", 3000)]),
            ("signals", [self.signal("same", 0), self.signal("same", 1000)]),
            ("events", [self.event(end=2000, deadline=3001)]),
            ("events", [self.event(start=1000, end=1000)]),
        ):
            with self.subTest(field=field, values=values):
                raw = deepcopy(original)
                raw[field] = values
                self.save_stream(raw)
                with self.assertRaises(ValueError):
                    load_stream(self.root)

    def test_script_is_bound_to_exact_stream_and_known_frame_ids(self):
        self.write_stream()
        stream = load_stream(self.root)
        script = self.script(stream)
        script_path = self.root / "observer.json"
        script_path.write_text(script.model_dump_json(), encoding="utf-8")
        self.assertEqual(load_script(script_path, stream), script)
        invalid = script.model_copy(update={"stream_sha256": "f" * 64})
        script_path.write_text(invalid.model_dump_json(), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "script_stream_mismatch"):
            load_script(script_path, stream)
        invalid = self.script(stream, by_frame={"unknown-frame": {"latency_ms": 0}})
        script_path.write_text(invalid.model_dump_json(), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "script_unknown_frame"):
            load_script(script_path, stream)
        with self.assertRaisesRegex(ValueError, "script_stream_mismatch"):
            run_policy(stream, invalid, self.config(), "periodic")

    def test_failed_replies_cannot_smuggle_alerts_and_window_alert_needs_signal_kind(self):
        for status in ("timeout", "service_error", "format_failure", "missing_response"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "failed_reply_contains_alerts"):
                Reply(latency_ms=0, status=status, alerts=[Alert(event_type="notice")])
        for value in ({"event_type": "notice", "modality": "window"},
                      {"event_type": "notice", "modality": "vision", "required_signal": "uia_changed"}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "window_alert_requires_input_signal_kind"):
                Alert.model_validate(value)

    def test_periodic_policy_uses_latest_available_frame_never_a_future_frame(self):
        self.write_stream(states=[0, 1, 2], duration=2500)
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream), self.config(periodic_interval_ms=750), "periodic")
        self.assertEqual([call["started_ms"] for call in result["calls"]], [0, 750, 1500, 2250])
        self.assertEqual([call["frame_id"] for call in result["calls"]],
                         ["frame-0", "frame-0", "frame-1", "frame-2"])
        self.assertTrue(all(call["frame_t_ms"] <= call["offered_ms"] <= call["started_ms"]
                            for call in result["calls"]))

    def test_event_policy_uses_pixel_changes_instead_of_ground_truth(self):
        self.write_stream(states=[0, 0, 1, 1], duration=4000,
                          events=[self.event(start=1000, end=2000)])
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream), self.config(), "event")
        self.assertEqual([call["frame_id"] for call in result["calls"]], ["frame-0", "frame-2"])
        self.assertEqual([call["reasons"] for call in result["calls"]], [["initial_frame"], ["pixel_change"]])
        self.assertEqual(result["counters"]["frames_ingested"], 4)

    def test_latest_wins_backpressure_keeps_one_active_and_one_pending(self):
        self.write_stream(states=[0, 1, 2, 3, 4], duration=5000)
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, latency=2500), self.config(), "event")
        self.assertEqual([call["frame_id"] for call in result["calls"]], ["frame-0", "frame-2"])
        self.assertEqual([call["started_ms"] for call in result["calls"]], [0, 2500])
        self.assertEqual([call["queue_delay_ms"] for call in result["calls"]], [0, 500])
        self.assertEqual(result["counters"]["pending_replaced"], 2)
        self.assertEqual(result["counters"]["pending_at_end_dropped"], 1)
        self.assertEqual(result["max_in_flight"], 1)
        self.assertEqual(result["pending_capacity"], 1)
        self.assertEqual([entry["frame_id"] for entry in result["queue_events"]],
                         ["frame-1", "frame-3", "frame-4"])

    def test_completion_and_new_frame_at_same_time_dispatch_the_newest_frame(self):
        self.write_stream(states=[0, 1, 2, 3], duration=4000)
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, latency=2000), self.config(), "event")
        self.assertEqual([call["frame_id"] for call in result["calls"]], ["frame-0", "frame-2"])
        self.assertEqual([call["started_ms"] for call in result["calls"]], [0, 2000])
        self.assertEqual([call["finished_ms"] for call in result["calls"]], [2000, 4000])
        self.assertEqual(result["call_outcomes"], {"ok": 2})

    def test_stale_pending_frame_is_dropped_before_dispatch(self):
        self.write_stream(states=[0, 1, 1, 1, 1, 1], duration=6000)
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, latency=3500),
                            self.config(max_frame_age_ms=1000), "event")
        self.assertEqual(result["simulated_vlm_calls"], 1)
        self.assertEqual(result["call_outcomes"], {"ok": 1})
        self.assertEqual(result["counters"]["stale_frames_dropped"], 1)
        self.assertEqual(result["counters"]["stale_results_dropped"], 0)
        self.assertEqual(result["queue_events"], [{"t_ms": 3500, "frame_id": "frame-1",
                                                  "reason": "frame_expired_before_start"}])

    def test_stale_result_suppresses_alert_without_becoming_false_alert(self):
        self.write_stream(events=[self.event()])
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, latency=1001, alerts=[{"event_type": "notice"}]),
                            self.config(max_frame_age_ms=0, max_result_age_ms=1000), "event")
        self.assertEqual(result["call_outcomes"], {"stale_result": 1})
        self.assertEqual(result["counters"]["stale_frames_dropped"], 0)
        self.assertEqual(result["counters"]["stale_results_dropped"], 1)
        self.assertEqual(result["suppressed_alerts"][0]["reason"], "stale_result")
        self.assertEqual(result["score"]["false_alerts"], 0)
        self.assertEqual(result["score"]["event_recall"]["value"], 0)

    def test_timeout_and_missing_response_occupy_request_until_deadline(self):
        self.write_stream()
        stream = load_stream(self.root)
        for status in ("timeout", "missing_response"):
            with self.subTest(status=status):
                result = run_policy(stream, self.script(stream, status=status),
                                    self.config(request_timeout_ms=5000), "periodic")
                self.assertEqual(result["simulated_vlm_calls"], 1)
                self.assertEqual(result["call_outcomes"], {"cutoff": 1})
                self.assertIsNone(result["calls"][0]["finished_ms"])
                self.assertEqual(result["calls"][0]["elapsed_ms"], 3000)

    def test_timeout_overrun_and_explicit_missing_response_finish_at_deadline(self):
        self.write_stream(duration=4000)
        stream = load_stream(self.root)
        for status, latency, expected in (("ok", 2500, "timeout"), ("timeout", 0, "timeout"),
                                          ("missing_response", 9000, "missing_response")):
            with self.subTest(status=status, latency=latency):
                result = run_policy(stream, self.script(stream, latency=latency, status=status),
                                    self.config(request_timeout_ms=2000), "event")
                self.assertEqual(result["call_outcomes"], {expected: 1})
                self.assertEqual(result["calls"][0]["finished_ms"], 2000)
                self.assertEqual(result["logical_request_latency"]["p95_ms"], 2000)

    def test_cutoff_keeps_call_and_missed_truth_but_excludes_incomplete_latency(self):
        self.write_stream(events=[self.event(deadline=3000)])
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, latency=4000, alerts=[{"event_type": "notice"}]),
                            self.config(), "event")
        self.assertEqual(result["call_outcomes"], {"cutoff": 1})
        self.assertEqual(result["logical_request_latency"]["sample_count"], 0)
        self.assertIsNone(result["logical_request_latency"]["p95_ms"])
        self.assertEqual(result["score"]["missed_event_ids"], ["notice"])
        self.assertEqual(result["score"]["event_recall"], {"numerator": 0, "denominator": 1, "value": 0})
        self.assertEqual(result["score"]["alerts"], [])

    def test_zero_latency_completes_once_per_trigger_without_clock_spin(self):
        self.write_stream(states=[0, 1, 2])
        stream = load_stream(self.root)
        for policy in ("periodic", "event"):
            with self.subTest(policy=policy):
                result = run_policy(stream, self.script(stream), self.config(), policy)
                self.assertEqual(result["simulated_vlm_calls"], 3)
                self.assertEqual([call["started_ms"] for call in result["calls"]], [0, 1000, 2000])
                self.assertTrue(all(call["started_ms"] == call["finished_ms"] for call in result["calls"]))
                self.assertEqual(result["logical_request_latency"]["p95_ms"], 0)

    def test_service_and_format_failures_remain_in_call_and_event_denominators(self):
        self.write_stream(events=[self.event()])
        stream = load_stream(self.root)
        script = self.script(stream, by_frame={
            "frame-0": {"latency_ms": 100, "status": "service_error"},
            "frame-1": {"latency_ms": 200, "status": "format_failure"},
        })
        result = run_policy(stream, script, self.config(), "periodic")
        self.assertEqual(result["call_outcomes"], {"service_error": 1, "format_failure": 1, "ok": 1})
        self.assertEqual(result["logical_request_latency"]["sample_count"], 3)
        self.assertEqual(result["score"]["event_recall"]["denominator"], 1)
        self.assertEqual(result["score"]["missed_event_ids"], ["notice"])

    def test_latency_reports_separate_queue_from_service_and_include_failure_samples(self):
        self.write_stream(states=[0, 1, 1, 1, 1], duration=5000)
        stream = load_stream(self.root)
        script = self.script(stream, by_frame={
            "frame-0": {"latency_ms": 2000},
            "frame-1": {"latency_ms": 100, "status": "format_failure"},
        })
        result = run_policy(stream, script, self.config(), "event")
        self.assertEqual(result["queue_delay"]["p95_ms"], 1000)
        self.assertEqual(result["logical_request_latency"]["sample_count"], 2)
        self.assertEqual(result["logical_request_latency"]["p50_ms"], 100)
        self.assertEqual(result["logical_request_latency"]["p95_ms"], 2000)
        self.assertEqual(result["logical_end_to_end_latency"]["p50_ms"], 1100)
        self.assertEqual(result["logical_end_to_end_latency"]["p95_ms"], 2000)

    def test_event_cooldown_counts_suppressed_changes_without_delayed_replay(self):
        self.write_stream(states=[0, 1, 2, 3, 4], duration=5000)
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream), self.config(min_trigger_interval_ms=1500), "event")
        self.assertEqual([call["started_ms"] for call in result["calls"]], [0, 2000, 4000])
        self.assertEqual(result["counters"]["cooldown_suppressed"], 2)
        self.assertEqual(result["counters"]["trigger_offers"], 3)

    def test_vision_only_has_no_window_signal_triggers_and_window_truth_is_na(self):
        self.write_stream(signals=[self.signal("window", 500)], events=[
            self.event("visible", event_type="visible"),
            self.event("either", event_type="either", modality="both"),
            self.event("hidden", event_type="hidden", start=500, end=1000, modality="window"),
        ])
        stream = load_stream(self.root)
        script = self.script(stream, alerts=[{"event_type": "visible"}, {"event_type": "either"},
                                            {"event_type": "hidden", "modality": "window",
                                             "required_signal": "window_changed"}])
        result = run_policy(stream, script, self.config(), "event")
        self.assertEqual(result["simulated_vlm_calls"], 1)
        self.assertEqual(result["calls"][0]["signal_ids"], [])
        self.assertEqual(result["score"]["not_observable_event_ids"], ["hidden"])
        self.assertEqual(result["score"]["event_recall"], {"numerator": 2, "denominator": 2, "value": 1})
        self.assertEqual(result["counters"]["script_alert_conditions_not_met"], 1)

    def test_authorized_matching_signal_kind_is_required_for_window_alert_evidence(self):
        self.write_stream(duration=4000, signals=[
            self.signal("window-first", 500),
            self.signal("unauthorized", 750, authorized=False),
            self.signal("other-kind", 1000, kind="uia_changed"),
            self.signal("window-last", 1500),
        ], events=[self.event("first", event_type="window", start=500, end=1000, deadline=1000, modality="window"),
                   self.event("last", event_type="window", start=1500, end=2000, deadline=2000, modality="window")])
        stream = load_stream(self.root)
        script = self.script(stream, alerts=[{"event_type": "window", "modality": "window",
                                            "required_signal": "window_changed"}])
        result = run_policy(stream, script, self.config(modality="vision_window"), "event")
        self.assertEqual([call["started_ms"] for call in result["calls"]], [0, 500, 1000, 1500])
        self.assertEqual(result["counters"]["unauthorized_signals_ignored"], 1)
        self.assertEqual(result["counters"]["script_alert_conditions_not_met"], 2)
        self.assertEqual([alert["evidence_ms"] for alert in result["score"]["alerts"]], [500, 1500])
        self.assertEqual(result["score"]["event_recall"]["value"], 1)

    def test_signal_is_not_reused_by_later_periodic_call(self):
        self.write_stream(signals=[self.signal("once", 0)],
                          events=[self.event(modality="window")])
        stream = load_stream(self.root)
        script = self.script(stream, alerts=[{"event_type": "notice", "modality": "window",
                                            "required_signal": "window_changed"}])
        result = run_policy(stream, script, self.config(modality="vision_window"), "periodic")
        self.assertEqual([call["signal_ids"] for call in result["calls"]], [["once"], [], []])
        self.assertEqual(len(result["score"]["alerts"]), 1)
        self.assertEqual(result["counters"]["script_alert_conditions_not_met"], 2)

    def test_signal_age_is_checked_when_request_starts_with_inclusive_limit(self):
        self.write_stream(duration=4000, signals=[self.signal("waited", 500)])
        stream = load_stream(self.root)
        script = self.script(stream, alerts=[{"event_type": "notice", "modality": "window",
                                            "required_signal": "window_changed"}],
                             by_frame={"frame-0": {"latency_ms": 2000}})
        for max_age, expected in ((1499, []), (1500, ["waited"])):
            with self.subTest(max_age=max_age):
                result = run_policy(stream, script, self.config(modality="vision_window",
                                    max_signal_age_ms=max_age), "event")
                self.assertEqual(result["calls"][1]["started_ms"], 2000)
                self.assertEqual(result["calls"][1]["signal_ids"], expected)

    def test_duplicate_late_and_unmatched_alerts_use_whole_stream_false_alert_rate(self):
        self.write_stream(states=[0, 1, 2, 3, 4], duration=5000, events=[
            self.event(deadline=3000),
            self.event("late", event_type="late", start=1000, end=2000, deadline=2000),
        ])
        stream = load_stream(self.root)
        script = self.script(stream, by_frame={
            "frame-0": {"latency_ms": 500, "alerts": [{"event_type": "notice"},
                                                       {"event_type": "notice"}, {"event_type": "unknown"}]},
            "frame-1": {"latency_ms": 2500, "alerts": [{"event_type": "late"}]},
        })
        result = run_policy(stream, script, self.config(), "event")
        score = result["score"]
        self.assertEqual(score["event_recall"], {"numerator": 1, "denominator": 2, "value": 0.5})
        self.assertEqual(score["detection_delay"]["p95_ms"], 500)
        self.assertEqual(score["false_alert_classes"], {"duplicate": 1, "unmatched": 1, "late": 1})
        self.assertEqual(score["false_alerts"], 3)
        self.assertEqual(score["observation_duration_ms"], 5000)
        self.assertEqual(score["false_alerts_per_hour"], 2160)

    def test_matching_is_one_to_one_with_earliest_deadline_first(self):
        self.write_stream(events=[self.event("later", deadline=3000), self.event("earlier", deadline=2000)])
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, alerts=[{"event_type": "notice"}] * 2),
                            self.config(), "event")
        self.assertEqual([match["event_id"] for match in result["score"]["matches"]], ["earlier", "later"])
        self.assertEqual(result["score"]["false_alerts"], 0)

    def test_event_visibility_is_half_open_and_deadline_is_inclusive(self):
        self.write_stream(duration=4000, events=[self.event(start=1000, end=2000, deadline=3000)])
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream, alerts=[{"event_type": "notice"}]),
                            self.config(), "periodic")
        self.assertEqual([alert["classification"] for alert in result["score"]["alerts"]],
                         ["unmatched", "matched", "unmatched", "unmatched"])
        script = self.script(stream, by_frame={
            "frame-1": {"latency_ms": 2000, "alerts": [{"event_type": "notice"}]},
        })
        result = run_policy(stream, script, self.config(), "periodic")
        self.assertEqual(result["score"]["matches"][0]["delay_ms"], 2000)
        self.assertEqual(result["score"]["alerts"][0]["emitted_ms"], 3000)

    def test_no_eligible_events_has_na_recall_and_empty_delay_distribution(self):
        self.write_stream(events=[self.event(modality="window")])
        stream = load_stream(self.root)
        result = run_policy(stream, self.script(stream), self.config(), "event")
        self.assertEqual(result["score"]["event_recall"], {"numerator": 0, "denominator": 0, "value": None})
        self.assertEqual(result["score"]["detection_delay"]["sample_count"], 0)
        self.assertIsNone(result["score"]["detection_delay"]["p95_ms"])

    def test_changing_truth_does_not_change_dispatch_queue_or_call_trajectory(self):
        raw = self.write_stream(states=[0, 1, 1, 2, 3], duration=5000,
                                signals=[self.signal("changed", 1500)], events=[self.event()])
        before = load_stream(self.root)
        before_script = self.script(before, latency=1700, alerts=[{"event_type": "notice"}])
        raw["events"] = [self.event("different", event_type="unseen", start=2000, end=3000, deadline=4000)]
        self.save_stream(raw)
        after = load_stream(self.root)
        after_script = self.script(after, latency=1700, alerts=[{"event_type": "notice"}])
        for policy in ("periodic", "event"):
            with self.subTest(policy=policy):
                first = run_policy(before, before_script, self.config(modality="vision_window"), policy)
                second = run_policy(after, after_script, self.config(modality="vision_window"), policy)
                self.assertNotEqual(first.pop("score"), second.pop("score"))
                self.assertEqual(first, second)

    def test_generated_fixture_replays_complete_timeline_and_remains_tooling_only(self):
        root = self.root / "demo"
        generated = make_replay_fixture(root)
        report = replay(root, root / "observer.json", root / "config-vision.json")
        self.assertEqual(generated["stream_sha256"], report["stream_sha256"])
        self.assertEqual(report["frame_count"], 720)
        self.assertEqual(report["duration_ms"], 720_000)
        self.assertTrue(report["all_frame_slots_verified"])
        for name in ("actual_model_calls", "native_input_dispatches", "screenshots_captured"):
            self.assertEqual(report[name], 0)
        self.assertFalse(report["model_quality_evaluated"])
        self.assertFalse(report["formal_run_allowed"])
        self.assertEqual(report["status"], "preparation_only")
        self.assertEqual(set(report["code_sha256"]), {"replay.py", "dataset.py", "config.py"})
        self.assertTrue(all(len(value) == 64 for value in report["code_sha256"].values()))
        for result in report["runs"].values():
            self.assertEqual(result["counters"]["frames_ingested"], 720)
            self.assertEqual(result["score"]["observation_duration_ms"], 720_000)
            self.assertEqual(result["simulated_vlm_calls"], sum(result["call_outcomes"].values()))
        with self.assertRaises(FileExistsError):
            make_replay_fixture(root)


if __name__ == "__main__":
    unittest.main()
