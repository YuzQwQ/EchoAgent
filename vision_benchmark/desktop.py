"""Explicit native admission. Generated own-window content only; never a user app."""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path
from dataclasses import asdict

from PIL import Image, ImageDraw

from .adapters import NATIVE_CLICK_INSTRUCTION, QWEN_POINT_PROMPT, parse_kv_point, parse_qwen_point, parse_uitars_point
from .deployment import load_deployment
from .geometry import ImageTransform, CoordinateError
from .protocols import QWEN, KV, UITARS


def model_cases():
    regions = [(272, 212, 368, 268), (0, 0, 96, 56), (544, 0, 640, 56),
               (0, 424, 96, 480), (544, 424, 640, 480), (308, 228, 332, 252),
               (0, 212, 96, 268), (544, 212, 640, 268), (272, 0, 368, 56), (272, 424, 368, 480)]
    result = []
    for index, box in enumerate(regions):
        image = Image.new("RGB", (640, 480), "#f2f4f8")
        draw = ImageDraw.Draw(image)
        draw.text((125, 90), f"Echo dedicated window / debug case {index + 1}", fill="#222222")
        draw.text((125, 110), "Only this test window receives input. Esc stops.", fill="#222222")
        x0, y0, x1, y1 = box
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill="#00cc66")
        if x1 - x0 >= 64:
            draw.text((x0 + 24, y0 + 20), "TARGET", fill="black")
        result.append({"id": f"native-target-{index + 1:02}", "image": image, "region": box})
    return result


def parse_prediction(config, result, source_size):
    if config.checkpoint == QWEN:
        return parse_qwen_point(result["text"], source_size)
    if config.checkpoint == KV:
        return parse_kv_point(result["text"], source_size)
    if config.checkpoint == UITARS:
        return parse_uitars_point(result["text"], source_size, tuple(result["metrics"]["processed_image_size"]))
    raise ValueError("native_adapter_required")


def interpret_model_result(config, result, source_size):
    # Preserve the synthetic response even when parsing rejects it. Invalid
    # suggestions are evidence, not grounds to erase the returned model output.
    evidence = {"model_metrics": result["metrics"], "model_response": result["text"],
                "input_tokens": result["input_tokens"], "output_tokens": result["output_tokens"]}
    try:
        evidence["grounding"] = parse_prediction(config, result, source_size)
    except (CoordinateError, ValueError, KeyError, TypeError) as exc:
        evidence |= {"status": "blocked", "error_code": str(exc) if isinstance(exc, CoordinateError)
                     else "invalid_prediction_metadata"}
    return evidence


def coverage(placements):
    origins = {tuple(p["monitor_rect"]) for p in placements}
    dpis = {p["dpi"] for p in placements}
    return {"tested_monitor_count": len(origins), "observed_window_dpis": sorted(dpis),
            "cross_monitor": "tested" if len(origins) >= 2 else "unavailable",
            "mixed_dpi": "tested" if len(origins) >= 2 and len(dpis) >= 2 else "unavailable",
            "negative_origin": "tested" if any(r[0] < 0 or r[1] < 0 for r in origins) else "unavailable"}


def run_desktop(deployment, root, *, allow_clicks=False, preview_seconds=0):
    if not allow_clicks and not preview_seconds:
        raise ValueError("explicit_own_window_click_authorization_required")
    if os.name != "nt":
        raise ValueError("native_desktop_requires_windows")
    # Refuse overwrites, and do not import business config or infer/download remotely.
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    from .desktop_window import OwnedTestWindow, monitor_inventory
    from .desktop_control import OwnWindowController, SETTINGS
    from .fixtures import generate_fixtures, load_fixtures
    from core.desktop_control.input import WindowsDesktopInputAdapter
    from core.desktop_control.native import WindowsSendInput
    from core.desktop_control.windows import VisibleWindowResolver, WindowFrameCapture
    from core.desktop_control.models import ControlValidationError

    config = load_deployment(Path(deployment))
    monitors = monitor_inventory()
    report = {"kind": "owned_window_native_admission", "status": "running", "checkpoint": config.checkpoint,
              "configuration": config.model_dump(exclude={"model_directory"}), "monitors": monitors,
              "authorization": "explicit_cli_own_window_clicks" if allow_clicks else "preview_no_input",
              "production_dotenv_loaded": False, "formal_quality_evaluated": False,
              "geometry_trials": [], "geometry_sequences": [], "model_trials": [], "sequences": [], "placements": [],
              "planned_geometry_trials": 10 * len(monitors), "planned_model_trials": 10 * len(monitors),
              "planned_sequences": 2, "planned_steps_per_sequence": 2,
              "debug_checks_passed": False, "complete_native_admission": False,
              "native_send_attempts": 0, "native_event_success_count": 0,
              "control_settings": asdict(SETTINGS),
              "core_source_sha256": {name: hashlib.sha256((Path(__file__).resolve().parents[1] / "core/desktop_control" / name).read_bytes()).hexdigest()
                                     for name in ("input.py", "leases.py", "models.py", "native.py", "windows.py", "settings.py")},
              "source_sha256": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                for name in ("desktop.py", "desktop_window.py", "desktop_control.py")}}

    def save():
        temporary = root / "report.json.partial"
        temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        temporary.replace(root / "report.json")

    save()
    window, controller, adapter = None, None, None
    finished = False
    try:
        engine = None
        if not preview_seconds:
            from .inference import NativeEngine
            engine = NativeEngine(config)
            report["load_evidence"] = engine.evidence
            save()
        if "config" in sys.modules or "dotenv" in sys.modules:
            raise RuntimeError("production_config_import_disallowed_in_isolated_benchmark")
        window = OwnedTestWindow()
        resolver, capture = VisibleWindowResolver(), WindowFrameCapture()
        frame_in_flight = [None]

        class ScopedNative(WindowsSendInput):
            def send(self, events):
                import win32gui
                release_only = bool(events) and all(event.type == 0 and event.mi.dwFlags == 0x0004 for event in events)
                frame = frame_in_flight[0]
                if not release_only:
                    if frame is None:
                        raise ControlValidationError("missing_frame_authority", "Native dispatch has no bound frame")
                    controller.validate(frame)
                    # Validate the destination under the final guard, including occlusion.
                    point = frame_in_flight[1]
                    if int(win32gui.WindowFromPoint(point)) != window.hwnd:
                        raise ControlValidationError("own_window_occluded", "The click point is occluded")
                for event in events:
                    if event.type != 0:
                        raise ControlValidationError("non_click_native_event", "Only mouse input is allowed")
                    event.mi.dwExtraInfo = window.marker
                report["native_send_attempts"] += 1
                super().send(events)
                report["native_event_success_count"] += len(events)

        adapter = WindowsDesktopInputAdapter(native=ScopedNative(), resolver=resolver, settings=SETTINGS)
        controller = OwnWindowController(window, resolver, capture, adapter)
        cases = model_cases()
        if preview_seconds:
            window.present(cases[0]["image"], monitors[0])
            print(json.dumps({"event": "own_window_preview", "title": window.title}), flush=True)
            window.cancelled.wait(min(preview_seconds, 120))
            report["status"] = "preview_only"
            finished = True
            return report

        def present(image, monitor):
            if controller.token.cancelled or window.cancelled.is_set():
                raise ControlValidationError("cancelled", "The native test was cancelled")
            window.present(image, monitor)
            frame = controller.freeze()
            actual = Image.open(io.BytesIO(frame.png)).convert("RGB")
            if actual.size != image.size or actual.tobytes() != image.tobytes():
                raise ValueError("owned_window_capture_does_not_match_rendered_scene")
            placement = {"monitor_rect": monitor["rect"], "dpi": frame.target.dpi,
                         "bounds": frame.target.client_bounds.model_dump()}
            if placement not in report["placements"]:
                report["placements"].append(placement)
            return frame

        def evidence(frame, label):
            path = root / (label + "-before.png")
            path.write_bytes(frame.png)
            return {"frame_ref": frame.frame_ref, "window_ref": frame.target.identity_ref,
                    "window": frame.target.model_dump(mode="json"), "lease_id": frame.lease_id,
                    "lease_scope": controller.store.get(frame.lease_id).scope.safe_summary(),
                    "before_png": path.name, "before_sha256": frame.sha256}

        def dispatch(frame, point, label):
            bound_evidence = evidence(frame, label)
            before_count = len(window.messages)
            frame_in_flight[:] = [frame, frame.target.client_bounds.normalized_to_screen(*point["normalized"])]
            try:
                result = controller.execute(frame, point["normalized"])
            finally:
                frame_in_flight[:] = [None]
            deadline = time.monotonic() + 2
            while result.ok and time.monotonic() < deadline:
                matched = [m for m in window.messages[before_count:] if m["marker"] == window.marker]
                if len(matched) >= 2:
                    break
                if window.cancelled.wait(.01):
                    break
            received = [m for m in window.messages[before_count:] if m["marker"] == window.marker]
            expected = [round(v) for v in point["source_pixel"]]
            messages_ok = (len(received) == 2 and [m["message"] for m in received] == ["down", "up"]
                           and all(max(abs(a-b) for a,b in zip(m["point"], expected)) <= 1 for m in received))
            after_evidence = {}
            try:
                after = capture.capture_png(resolver.revalidate(frame.target, require_foreground=True,
                                                                 require_same_bounds=True), 1600)
                (root / (label + "-after.png")).write_bytes(after)
                after_evidence = {"after_sha256": hashlib.sha256(after).hexdigest(), "after_png": label + "-after.png"}
            except ControlValidationError as exc:
                messages_ok = False
                after_evidence = {"post_frame_error": exc.error_type}
            if not result.ok or "post_frame_error" in after_evidence:
                controller.token.cancel()
            return {"input_result": result.model_dump(mode="json"), "window_messages": received,
                    "native_delivery_verified": result.ok and messages_ok,
                    "requested_action": {"type": "click", "button": "left", "clicks": 1,
                                         "x": point["normalized"][0], "y": point["normalized"][1]},
                    "physical_screen_point": list(frame.target.client_bounds.normalized_to_screen(*point["normalized"])),
                    **bound_evidence, **after_evidence}

        generate_fixtures(root / "geometry-fixtures")
        fixtures = load_fixtures(root / "geometry-fixtures")
        for mi, monitor in enumerate(monitors):
            for case in fixtures["cases"]:
                label = f"geometry-m{mi}-{case['id']}"
                image = Image.open(root / "geometry-fixtures" / case["image"]).convert("RGB")
                frame = present(image, monitor)
                trial = {"id": label, "prediction_source": "fixed_geometry_fixture", "status": "failed",
                         **evidence(frame, label)}
                try:
                    if case["prediction"] is None:
                        trial["status"] = "expected_abstention_no_dispatch"
                    else:
                        bounds = frame.target.client_bounds
                        mapping = ImageTransform.from_dict(case["transform"]).map_point(tuple(case["prediction"]),
                            case["space"], (bounds.left, bounds.top, bounds.width, bounds.height))
                        point = {"normalized": mapping["normalized"], "source_pixel": mapping["source"]}
                        trial |= dispatch(frame, point, label)
                        trial["status"] = "passed" if trial["native_delivery_verified"] else "delivery_failed"
                except CoordinateError as exc:
                    trial["status"] = "expected_rejection_no_dispatch" if str(exc) == case["expected_error"] else "unexpected_rejection"
                    trial["error_code"] = str(exc)
                except ControlValidationError as exc:
                    trial |= {"status": "blocked", "error_code": exc.error_type}
                    report["geometry_trials"].append(trial)
                    save()
                    raise
                report["geometry_trials"].append(trial)
                save()

        by_id = {case["id"]: case for case in fixtures["cases"]}
        for si, plan in enumerate(fixtures["click_sequences"]):
            sequence = {"id": plan["id"], "prediction_source": "fixed_geometry_fixture", "steps": [], "status": "running"}
            report["geometry_sequences"].append(sequence)
            for step, case_id in enumerate(plan["steps"]):
                case = by_id[case_id]
                monitor = monitors[step % len(monitors)] if si else monitors[0]
                frame = present(Image.open(root / "geometry-fixtures" / case["image"]).convert("RGB"), monitor)
                bounds = frame.target.client_bounds
                mapped = ImageTransform.from_dict(case["transform"]).map_point(tuple(case["prediction"]), case["space"],
                    (bounds.left, bounds.top, bounds.width, bounds.height))
                result = dispatch(frame, {"normalized": mapped["normalized"], "source_pixel": mapped["source"]},
                                  f"geometry-sequence-{si}-step-{step}")
                sequence["steps"].append({"case": case_id, **result})
                save()
                if not result["native_delivery_verified"]:
                    break
            sequence["status"] = "passed" if len(sequence["steps"]) == len(plan["steps"]) and all(t["native_delivery_verified"] for t in sequence["steps"]) else "failed"
            save()

        def model_trial(case, monitor, label):
            frame = present(case["image"], monitor)
            trial = {"id": label, "prediction_source": "real_model", "status": "failed",
                     "image_sha256": frame.sha256, "region_half_open": list(case["region"]), **evidence(frame, label)}
            try:
                prompt = QWEN_POINT_PROMPT if config.checkpoint == QWEN else NATIVE_CLICK_INSTRUCTION
                result = engine.infer(Image.open(io.BytesIO(frame.png)).convert("RGB"), prompt, config.max_new_tokens)
                trial |= interpret_model_result(config, result, case["image"].size)
                if "grounding" not in trial:
                    return trial
                point = trial["grounding"]
                if point["status"] != "point":
                    trial["status"] = "abstain"
                else:
                    trial |= dispatch(frame, point, label)
                    x, y = point["source_pixel"]
                    x0, y0, x1, y1 = case["region"]
                    hit = x0 <= x < x1 and y0 <= y < y1
                    # The actual received click, not just the model point, must hit.
                    received_hit = all(x0 <= m["point"][0] < x1 and y0 <= m["point"][1] < y1
                                       for m in trial["window_messages"])
                    trial["status"] = "passed" if hit and received_hit and trial["native_delivery_verified"] else "miss_or_delivery_failed"
            except ControlValidationError as exc:
                trial |= {"status": "blocked", "error_code": exc.error_type}
                report["interrupted_trial"] = trial
                controller.token.cancel()
                save()
                raise
            except CoordinateError as exc:
                trial["status"] = "blocked"
                trial["error_code"] = str(exc)
            return trial

        for mi, monitor in enumerate(monitors):
            for case in cases:
                report["model_trials"].append(model_trial(case, monitor, f"model-m{mi}-{case['id']}"))
                save()
        for index, plan in enumerate(((1, 4), (0, 3))):
            sequence = {"id": f"click-only-{index + 1}", "steps": [], "status": "running"}
            report["sequences"].append(sequence)
            for step, case_index in enumerate(plan):
                monitor = monitors[step % len(monitors)] if index else monitors[0]
                trial = model_trial(cases[case_index], monitor, f"sequence-{index}-step-{step}")
                sequence["steps"].append(trial)
                save()
                if trial["status"] != "passed":
                    break
            sequence["status"] = "passed" if len(sequence["steps"]) == 2 and all(t["status"] == "passed" for t in sequence["steps"]) else "failed"
            save()
        report["coverage"] = coverage(report["placements"])
        geometry_ok = all(t["status"] in {"passed", "expected_abstention_no_dispatch", "expected_rejection_no_dispatch"} for t in report["geometry_trials"])
        geometry_ok = geometry_ok and all(s["status"] == "passed" for s in report["geometry_sequences"])
        model_ok = all(t["status"] == "passed" for t in report["model_trials"])
        seq_ok = all(s["status"] == "passed" for s in report["sequences"])
        report["debug_checks_passed"] = geometry_ok and model_ok and seq_ok
        report["complete_native_admission"] = report["debug_checks_passed"] and all(report["coverage"][k] == "tested" for k in ("cross_monitor", "mixed_dpi"))
        report["status"] = "passed" if report["complete_native_admission"] else "coverage_incomplete" if report["debug_checks_passed"] else "debug_failed"
        finished = True
        return report
    except BaseException as exc:
        report["error_type"] = type(exc).__name__
        report["error_code"] = getattr(exc, "error_type", None)
        raise
    finally:
        cleanup_error = None
        report["window_cancel_requested_before_cleanup"] = bool(window and window.cancelled.is_set())
        try:
            if controller:
                controller.close()
        except Exception as exc:
            cleanup_error = exc
        finally:
            try:
                if window:
                    window.close()
            except Exception as exc:
                cleanup_error = exc
        if not finished:
            report["status"] = "interrupted_or_failed"
        if cleanup_error is not None:
            report["status"] = "cleanup_failed"
            report["complete_native_admission"] = False
            report["cleanup_error_type"] = type(cleanup_error).__name__
        report["owned_window_closed"] = bool(window and window.closed.is_set())
        report["production_config_imported"] = "config" in sys.modules
        report["production_dotenv_loaded"] = "dotenv" in sys.modules
        save()
        if cleanup_error is not None:
            raise RuntimeError("own_window_cleanup_failed") from cleanup_error
