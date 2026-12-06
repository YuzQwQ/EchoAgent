"""Native-control collection drafts and hash-bound, explicit review application."""

from __future__ import annotations

import copy
import hashlib
import html
import io
import json
import os
import platform
import shutil
import tempfile
import time
from pathlib import Path

from PIL import Image
from pydantic import Field

from .config import canonical_hash
from .corpus_catalog import build_catalog
from .dataset import (StrictModel, asset_path, image_evidence, read_json, validate_cases,
                      validate_regions, write_new_json)


def subtract_rect(rect: list[int], cover: list[int]) -> list[list[int]]:
    left, top, right, bottom = rect
    x0, y0, x1, y1 = max(left, cover[0]), max(top, cover[1]), min(right, cover[2]), min(bottom, cover[3])
    if x0 >= x1 or y0 >= y1:
        return [rect.copy()]
    pieces = [[left, top, right, y0], [left, y1, right, bottom], [left, y0, x0, y1], [x1, y0, right, y1]]
    return [piece for piece in pieces if piece[0] < piece[2] and piece[1] < piece[3]]


def annotate(entry: dict, observed: dict) -> dict:
    value = copy.deepcopy(entry["case"])
    controls = {item["id"]: item for item in observed["controls"]}
    if len(controls) != len(observed["controls"]):
        raise ValueError("duplicate_observed_control")
    targets, occluders = entry.get("targets", []), entry.get("occluders", [])
    for key in targets + occluders:
        if key not in controls or not controls[key]["visible"]:
            raise ValueError("required_control_not_visible")
    value["occluded_regions"] = [controls[key]["rect"] for key in occluders]
    for key in targets:
        if not controls[key]["enabled"] or controls[key]["class_name"].casefold() != "button":
            raise ValueError("target_is_not_enabled_native_button")
        visible = [controls[key]["rect"]]
        for cover in value["occluded_regions"]:
            visible = [piece for region in visible for piece in subtract_rect(region, cover)]
        if not visible:
            raise ValueError("target_fully_occluded")
        value["valid_regions"].extend(visible)
    if value["level"] != "L1":
        value["neighbor_regions"] = [item["rect"] for item in controls.values()
                                     if item["id"] not in targets and item["visible"] and item["enabled"]
                                     and item["class_name"].casefold() == "button"]
    return value


def _checkpoint(path: Path, value: dict) -> None:
    # Owned progress file only; atomic replacement retains the last complete JSON.
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def collect_native(output: Path, *, allow_native_capture: bool, preview_seconds: int = 0) -> dict:
    if not allow_native_capture:
        raise ValueError("explicit_native_capture_required")
    if output.exists():
        raise ValueError("new_collection_directory_required")
    if type(preview_seconds) is not int or not 0 <= preview_seconds <= 60:
        raise ValueError("invalid_preview_duration")
    from .native_corpus_window import NativeCorpusWindow
    catalog = build_catalog()
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    manifest = {"schema_version": 1, "kind": "static_candidate", "name": "controlled-native-v1", "cases": []}
    evidence = {"schema_version": 1, "kind": "native_control_collection", "status": "collecting",
                "source": "controlled_native_application", "capture_backend": "Win32 PrintWindow; owned borderless client",
                "catalog_sha256": canonical_hash(catalog), "source_code_sha256": {
                    name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                    for name in ("corpus.py", "corpus_catalog.py", "native_corpus_window.py")},
                "platform": platform.platform(), "collector_pid": os.getpid(), "frames": [], "assets": {},
                "captured_case_count": 0, "planned_case_count": 65, "reviewed_case_count": 0,
                "model_calls": 0, "native_input_dispatches": 0, "formal_run_allowed": False,
                "window_closed": False}
    progress_file = output / "capture-progress.json"
    _checkpoint(progress_file, evidence)
    window = None
    try:
        window = NativeCorpusWindow()
        for entry in catalog:
            current = None
            for stage in (("before", "before_image"), ("scene", "image")):
                scene_key, image_key = stage
                if scene_key not in entry:
                    continue
                started = time.monotonic_ns()
                observed = window.present(entry[scene_key])
                if observed["pid"] != os.getpid() or not observed["title"].startswith("Echo corpus capture "):
                    raise ValueError("capture_owner_mismatch")
                png = window.capture()
                with Image.open(io.BytesIO(png)) as image:
                    if image.size != (900, 620) or image.format != "PNG":
                        raise ValueError("native_corpus_png_mismatch")
                name = entry["case"][image_key]
                path = asset_path(output, name)
                path.write_bytes(png)
                evidence["assets"][name] = image_evidence(path)
                evidence["frames"].append({"case_id": entry["case"]["id"], "stage": scene_key, "image": name,
                                           "started_monotonic_ns": started, "finished_monotonic_ns": time.monotonic_ns(),
                                           "window": observed})
                if scene_key == "scene":
                    current = annotate(entry, observed)
            manifest["cases"].append(current)
            evidence["captured_case_count"] = len(manifest["cases"])
            _checkpoint(progress_file, evidence)
            if len(manifest["cases"]) == 1 and preview_seconds:
                # Optional observation pause for independent UI QA. No input.
                end = time.monotonic() + preview_seconds
                while time.monotonic() < end:
                    if window.cancelled.wait(min(.1, max(0, end - time.monotonic()))):
                        raise RuntimeError("native_collection_cancelled_during_preview")
    except BaseException as exc:
        evidence["status"] = "interrupted"
        evidence["error_type"] = type(exc).__name__
        raise
    finally:
        try:
            if window is not None:
                window.close()
            evidence["window_closed"] = True
        except BaseException as exc:
            evidence["status"] = "cleanup_failed"
            evidence["cleanup_error_type"] = type(exc).__name__
            raise
        finally:
            _checkpoint(progress_file, evidence)
    # Images/labels remain pending review. Never forge review=True to validate them.
    evidence["status"] = "captured_pending_review"
    evidence["manifest_sha256"] = canonical_hash(manifest)
    evidence["collection_sha256"] = canonical_hash(evidence)
    write_new_json(output / "manifest.json", manifest)
    write_new_json(output / "collection.json", evidence)
    _checkpoint(progress_file, evidence)
    review = {"schema_version": 1, "kind": "native_collection_review", "collection_sha256": evidence["collection_sha256"],
              "reviewer": "", "cases": [{"case_id": value["id"], "annotation_sha256": canonical_hash(value),
                                           "image_sha256": evidence["assets"][value["image"]]["file_sha256"],
                                           "before_image_sha256": evidence["assets"][value["before_image"]]["file_sha256"]
                                           if value["before_image"] else None,
                                           "approved": False, "notes": ""} for value in manifest["cases"]]}
    write_new_json(output / "review-template.json", review)
    write_review_html(output, manifest, evidence)
    return {"status": evidence["status"], "source": evidence["source"], "captured_case_count": len(manifest["cases"]),
            "image_count": len(evidence["assets"]), "reviewed_case_count": 0, "window_closed": evidence["window_closed"],
            "collection_sha256": evidence["collection_sha256"], "model_calls": 0, "native_input_dispatches": 0}


def load_collection(root: Path) -> tuple[dict, dict]:
    evidence, manifest = read_json(root / "collection.json"), read_json(root / "manifest.json")
    if (evidence.get("collection_sha256") != canonical_hash({key: value for key, value in evidence.items() if key != "collection_sha256"})
            or evidence.get("manifest_sha256") != canonical_hash(manifest)):
        raise ValueError("collection_or_annotation_hash_mismatch")
    if (evidence.get("kind") != "native_control_collection" or evidence.get("status") != "captured_pending_review"
            or evidence.get("source") != "controlled_native_application" or evidence.get("window_closed") is not True
            or evidence.get("captured_case_count") != 65 or len(manifest.get("cases", [])) != 65):
        raise ValueError("incomplete_native_collection")
    referenced = {name for value in manifest["cases"] for name in (value["image"], value["before_image"]) if name}
    if referenced != evidence["assets"].keys():
        raise ValueError("collection_asset_set_mismatch")
    for name, declared in evidence["assets"].items():
        if image_evidence(asset_path(root, name)) != declared:
            raise ValueError("collection_image_changed")
    return manifest, evidence


def write_review_html(root: Path, manifest: dict, evidence: dict) -> None:
    def preview(name, regions=None):
        safe_name = html.escape(name, quote=True)
        overlays = []
        for key, color in (("valid_regions", "#20ce74"), ("occluded_regions", "#ec5050"), ("neighbor_regions", "#3796ff")):
            for rect in (regions or {}).get(key, []):
                x0, y0, x1, y1 = rect
                overlays.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" fill="none" stroke="{color}" stroke-width="3"/>')
        return (f'<div class="picture"><img src="{safe_name}" alt="Captured native controls">'
                f'<svg viewBox="0 0 900 620" aria-hidden="true">{"".join(overlays)}</svg></div>')
    cards = []
    for value in manifest["cases"]:
        before = '<div><p>BEFORE</p>' + preview(value["before_image"]) + '</div>' if value["before_image"] else ''
        rubric = ''.join(f'<li>{html.escape(key)}: {html.escape(" / ".join(texts))}</li>' for key, texts in value["rubric"].items())
        cards.append(f'<article id="{html.escape(value["id"])}"><h2>{html.escape(value["id"])} · {html.escape(value["category"])}</h2>'
                     f'<p>{html.escape(value["instruction"])}</p><div class="pair">{before}<div><p>CURRENT</p>{preview(value["image"], value)}</div></div>'
                     f'<ul>{rubric}</ul><p>Source: {html.escape(value["source_group"])} · Review pending</p></article>')
    document = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                '<title>Echo native corpus review</title><style>body{font:16px system-ui;margin:24px;background:#f3f5f7;color:#17212e}'
                'main{max-width:1600px;margin:auto}article{background:white;padding:20px;margin:24px 0;border:1px solid #ccd3db;border-radius:10px}'
                '.pair{display:flex;gap:20px;flex-wrap:wrap}.pair>div{flex:1;min-width:420px}.picture{position:relative;max-width:900px}'
                'img{display:block;width:100%;height:auto}svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}'
                'code{word-break:break-all}h2{font-size:20px}</style><main><h1>Controlled native application: 65 pending cases</h1>'
                '<p>Green: effective target · Red: occlusion · Blue: neighboring button. All annotations require review.</p>'
                f'<p>Collection: <code>{html.escape(evidence["collection_sha256"])}</code></p>' + ''.join(cards) + '</main></html>')
    with (root / "review.html").open("x", encoding="utf-8") as stream:
        stream.write(document)


class CaseReview(StrictModel):
    case_id: str
    annotation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    before_image_sha256: str | None
    approved: bool
    notes: str = Field(max_length=2000)


class CollectionReview(StrictModel):
    schema_version: int = Field(ge=1, le=1)
    kind: str = Field(pattern=r"^native_collection_review$")
    collection_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=100)
    cases: list[CaseReview] = Field(min_length=65, max_length=65)


def apply_review(source: Path, review_file: Path, output: Path) -> dict:
    manifest, evidence = load_collection(source)
    review = CollectionReview.model_validate(read_json(review_file))
    if not review.reviewer.strip() or review.collection_sha256 != evidence["collection_sha256"]:
        raise ValueError("review_collection_mismatch")
    by_id = {item.case_id: item for item in review.cases}
    if len(by_id) != 65 or set(by_id) != {value["id"] for value in manifest["cases"]}:
        raise ValueError("review_case_set_mismatch")
    reviewed = copy.deepcopy(manifest)
    for original, value in zip(manifest["cases"], reviewed["cases"]):
        item = by_id[value["id"]]
        before = evidence["assets"][value["before_image"]]["file_sha256"] if value["before_image"] else None
        if (not item.approved or not item.notes.strip() or item.annotation_sha256 != canonical_hash(original)
                or item.image_sha256 != evidence["assets"][value["image"]]["file_sha256"] or item.before_image_sha256 != before):
            raise ValueError("case_review_missing_or_stale")
        value["review"] = {"reviewer": review.reviewer, "notes": item.notes, "privacy_checked": True,
                           "independent_from_debug": True, "visible_regions_checked": True}
    cases = validate_cases(reviewed["cases"], reviewed["kind"])
    for value in cases:
        validate_regions(value, evidence["assets"][value.image]["size"])
    if output.exists() or output.resolve().is_relative_to(source.resolve()):
        raise ValueError("new_external_reviewed_directory_required")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="native-reviewed-", dir=output.parent) as temporary:
        stage = Path(temporary) / "snapshot"
        stage.mkdir()
        for name in evidence["assets"]:
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(asset_path(source, name), path)
            if image_evidence(path) != evidence["assets"][name]:
                raise ValueError("collection_image_changed_during_review")
        write_new_json(stage / "manifest.json", reviewed)
        write_new_json(stage / "review-evidence.json", {"collection_sha256": evidence["collection_sha256"],
                                                       "review_sha256": canonical_hash(review.model_dump()),
                                                       "source": evidence["source"], "formal_run_allowed": False})
        stage.rename(output)
    return {"status": "reviewed_candidate", "case_count": 65, "source": evidence["source"],
            "frozen": False, "formal_run_allowed": False, "model_calls": 0, "native_input_dispatches": 0}
