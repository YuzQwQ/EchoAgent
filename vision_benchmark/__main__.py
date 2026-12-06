"""Run with the project virtual environment: python -m vision_benchmark --help."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx

from .config import load_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Echo visual benchmark tools; native input only in explicit own-window mode")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "probe", "fixtures", "smoke"):
        command = commands.add_parser(name)
        command.add_argument("--output", type=Path, required=True)
        if name in {"doctor", "probe"}:
            command.add_argument("--config", type=Path, required=True)
        if name == "probe":
            command.add_argument("--model", required=True)
        if name == "smoke":
            command.add_argument("--dataset", type=Path, required=True)
    for name in ("download", "serve", "admit"):
        command = commands.add_parser(name)
        command.add_argument("--deployment", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        if name == "download":
            command.add_argument("--transport", choices=("http", "hf-xet"), default="http")
        if name in {"serve", "admit"}:
            command.add_argument("--port", type=int, default=8397, choices=range(1024, 65536), metavar="PORT")
        if name == "admit":
            command.add_argument("--repeats", type=int, default=3, choices=range(1, 11), metavar="N")
    timing = commands.add_parser("timing")
    timing.add_argument("--deployment", type=Path, action="append", required=True)
    timing.add_argument("--output", type=Path, required=True)
    timing.add_argument("--warm-repeats", type=int, default=3, choices=range(1, 11), metavar="N")
    worker = commands.add_parser("timing-worker")
    worker.add_argument("--deployment", type=Path, required=True)
    desktop = commands.add_parser("desktop")
    desktop.add_argument("--deployment", type=Path, required=True)
    desktop.add_argument("--output", type=Path, required=True, help="new directory for own-window evidence")
    desktop.add_argument("--allow-own-window-clicks", action="store_true")
    desktop.add_argument("--preview-seconds", type=int, default=0, choices=range(0, 121), metavar="N")
    desktop_inventory = commands.add_parser("desktop-inventory")
    desktop_inventory.add_argument("--output", type=Path, required=True)
    corpus_capture = commands.add_parser("corpus-capture", help="capture only an owned native-control application; no input")
    corpus_capture.add_argument("--output", type=Path, required=True)
    corpus_capture.add_argument("--allow-own-window-capture", action="store_true")
    corpus_capture.add_argument("--preview-seconds", type=int, default=0, choices=range(0, 61), metavar="N")
    for name in ("corpus-check", "corpus-review", "corpus-audit", "corpus-workbench"):
        command = commands.add_parser(name)
        command.add_argument("--collection", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        if name == "corpus-review":
            command.add_argument("--review", type=Path, required=True)
    replay_fixture = commands.add_parser("replay-fixtures", help="create a synthetic full-timeline observer test")
    replay_fixture.add_argument("--output", type=Path, required=True)
    for name in ("replay-check", "replay"):
        command = commands.add_parser(name, help="offline logical-clock replay; no model or native input")
        command.add_argument("--stream", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        if name == "replay":
            command.add_argument("--observer-script", type=Path, required=True)
            command.add_argument("--config", type=Path, required=True)
    for name in ("static-template", "static-freeze", "static-check", "static-plan", "static-evaluate"):
        command = commands.add_parser(name, help="offline static preparation; no model or native input")
        command.add_argument("--output", type=Path, required=True)
        if name != "static-template":
            command.add_argument("--dataset", type=Path, required=True)
        if name == "static-freeze":
            command.add_argument("--exclude-development", type=Path, action="append", required=True)
        if name == "static-plan":
            command.add_argument("--deployment", type=Path, required=True)
            command.add_argument("--track", choices=("raw_model", "product_contract"), required=True)
        if name == "static-evaluate":
            command.add_argument("--responses", type=Path, required=True)
            command.add_argument("--plan", type=Path, required=True)
            command.add_argument("--reviews", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command.startswith("corpus-"):
            from .corpus import apply_review, collect_native, load_collection
            from .dataset import write_new_json
            if args.output.exists():
                raise ValueError("corpus_output_exists")
            if args.command == "corpus-capture":
                result = collect_native(args.output, allow_native_capture=args.allow_own_window_capture,
                                        preview_seconds=args.preview_seconds)
            elif args.command == "corpus-review":
                result = apply_review(args.collection, args.review, args.output)
            elif args.command == "corpus-audit":
                from .corpus_audit import audit_collection
                result = audit_collection(args.collection)
                write_new_json(args.output, result)
            elif args.command == "corpus-workbench":
                from .review_workbench import build_workbench
                result = build_workbench(args.collection, args.output)
            else:
                manifest, evidence = load_collection(args.collection)
                result = {"status": "validated_pending_review", "case_count": len(manifest["cases"]),
                          "image_count": len(evidence["assets"]), "collection_sha256": evidence["collection_sha256"],
                          "source": evidence["source"], "model_calls": 0, "native_input_dispatches": 0}
                write_new_json(args.output, result)
            print(json.dumps(result))
            return 1 if result["status"] == "automated_checks_failed" else 0
        if args.command in {"replay-fixtures", "replay-check", "replay"}:
            from .dataset import write_new_json
            from .replay import load_stream, make_replay_fixture, replay
            if args.output.exists():
                raise ValueError("replay_output_exists")
            if args.command == "replay-fixtures":
                result = make_replay_fixture(args.output)
            elif args.command == "replay-check":
                stream = load_stream(args.stream)
                result = {"status": "validated", "kind": stream.kind, "frame_count": len(stream.frames),
                          "duration_ms": stream.duration_ms, "stream_sha256": stream.stream_sha256,
                          "actual_model_calls": 0, "native_input_dispatches": 0, "model_quality_evaluated": False}
                write_new_json(args.output, result)
            else:
                result = replay(args.stream, args.observer_script, args.config)
                write_new_json(args.output, result)
            print(json.dumps({key: value for key, value in result.items()
                              if key in {"status", "kind", "frame_count", "duration_ms", "stream_sha256",
                                         "actual_model_calls", "native_input_dispatches", "model_quality_evaluated"}}))
            return 0
        if args.command.startswith("static-"):
            from .dataset import freeze_dataset, load_dataset, make_template, write_new_json
            if args.output.exists():
                raise ValueError("static_output_exists")
            if args.command == "static-template":
                result = make_template(args.output)
            elif args.command == "static-freeze":
                result = freeze_dataset(args.dataset, args.output, args.exclude_development)
            else:
                if args.command == "static-check":
                    manifest = load_dataset(args.dataset)
                    result = {"status": "validated", "kind": manifest["kind"],
                              "case_count": len(manifest["cases"]), "dataset_sha256": manifest["dataset_sha256"],
                              "model_quality_evaluated": False, "model_calls": 0, "native_input_dispatches": 0}
                elif args.command == "static-plan":
                    from .evaluation import make_plan
                    result = make_plan(args.dataset, args.deployment, args.track)
                else:
                    from .evaluation import evaluate
                    result = evaluate(args.dataset, args.responses, args.plan, args.reviews)
                write_new_json(args.output, result)
            print(json.dumps({key: value for key, value in result.items()
                              if key in {"status", "kind", "case_count", "case_slots", "dataset_sha256",
                                         "model_calls", "native_input_dispatches", "model_quality_evaluated"}}))
            return 0
        if args.command == "desktop":
            from .desktop import run_desktop
            result = run_desktop(args.deployment, args.output, allow_clicks=args.allow_own_window_clicks,
                                 preview_seconds=args.preview_seconds)
            print(json.dumps({"status": result["status"], "coverage": result.get("coverage"),
                              "report": str(args.output / "report.json")}))
            return 0 if result["status"] in {"passed", "preview_only"} else 1
        if args.command == "desktop-inventory":
            from .desktop_window import monitor_inventory
            if args.output.exists():
                raise ValueError("inventory_report_exists")
            result = {"kind": "physical_monitor_inventory", "monitors": monitor_inventory(),
                      "native_input_dispatches": 0, "screenshots_captured": 0}
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result))
            return 0
        if args.command == "timing-worker":
            from .timing import worker_main
            return worker_main(args.deployment)
        if args.command == "timing":
            from .timing import measure_sequence
            result = measure_sequence(args.deployment, args.output, args.warm_repeats)
            print(json.dumps({"status": result["status"], "runs": len(result["runs"])}))
            return 0 if result["status"] == "measured" else 1
        if args.command in {"download", "serve", "admit"}:
            from .deployment import download_model, load_deployment
            deployment = load_deployment(args.deployment)
            if args.command == "serve":
                from .server import serve
                serve(deployment, args.port, args.output)
                return 0
            if args.command == "admit":
                from .admission import run_admission
                result = asyncio.run(run_admission(deployment, args.port, args.repeats))
            else:
                result = download_model(deployment, args.transport)
        elif args.command == "doctor":
            from .doctor import inventory
            result = inventory(load_config(args.config))
        elif args.command == "probe":
            from .probe import probe_endpoint
            result = asyncio.run(probe_endpoint(load_config(args.config), args.model))
        elif args.command == "fixtures":
            from .fixtures import generate_fixtures
            result = generate_fixtures(args.output)
        else:
            from .fixtures import run_smoke
            result = run_smoke(args.dataset)
        if args.command != "fixtures":
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2, allow_nan=False))
        if args.command == "probe":
            return 0 if result["status"] == "connected" else 1
        if args.command == "smoke":
            return 0 if result["passed"] else 1
        if args.command == "admit":
            return 0 if result["status"] == "debug_passed" else 1
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, httpx.HTTPError) as exc:
        # Configuration validation can contain credentials in input values; suppress details.
        print(json.dumps({"status": "error", "error_type": type(exc).__name__,
                          "command": args.command}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
