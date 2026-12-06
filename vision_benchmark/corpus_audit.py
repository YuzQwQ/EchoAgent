"""Read-only automated evidence audit; never grants human review or model admission."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from .config import canonical_hash
from .corpus import load_collection
from .corpus_catalog import build_catalog
from .dataset import asset_path


def _mask(rectangles, size):
    mask = Image.new("1", size)
    draw = ImageDraw.Draw(mask)
    for rect in rectangles:
        if (not isinstance(rect, list) or len(rect) != 4 or any(type(v) is not int for v in rect)
                or not 0 <= rect[0] < rect[2] <= size[0] or not 0 <= rect[1] < rect[3] <= size[1]):
            raise ValueError("invalid_half_open_region")
        # Canonical 0/255 values are required: inverting a mode-1 value of 1
        # yields 254, which logical_and still treats as true.
        draw.rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=255)
    return mask


def _same(a, b):
    return ImageChops.logical_xor(a, b).getbbox() is None


def audit_collection(root: Path) -> dict:
    manifest, evidence = load_collection(root)  # Rehash every original PNG and annotation first.
    catalog = build_catalog()
    entries = {entry["case"]["id"]: entry for entry in catalog}
    global_checks = {
        "catalog_hash_matches": evidence.get("catalog_sha256") == canonical_hash(catalog),
        "unique_expected_case_ids": len({case["id"] for case in manifest["cases"]}) == 65
        and {case["id"] for case in manifest["cases"]} == entries.keys(),
        "level_counts": Counter(case["level"] for case in manifest["cases"]) == {"L1": 20, "L2_positive": 40, "L2_negative": 5},
        "no_input_or_model_calls": evidence.get("native_input_dispatches") == 0 and evidence.get("model_calls") == 0,
        "window_closed": evidence.get("window_closed") is True,
    }
    frames = {}
    for frame in evidence.get("frames", []):
        frames.setdefault((frame["case_id"], frame["stage"]), []).append(frame)
    results = []
    for case in manifest["cases"]:
        checks = {}
        try:
            entry = entries[case["id"]]
            expected_stages = ["before", "scene"] if case["before_image"] else ["scene"]
            checks["frame_evidence_complete"] = all(len(frames.get((case["id"], stage), [])) == 1 for stage in expected_stages)
            checks["instruction_and_rubric_match_catalog"] = all(case[key] == entry["case"][key]
                for key in ("level", "category", "instruction", "source_group", "rubric"))
            checks["all_images_nonuniform"] = True
            for stage in expected_stages:
                frame = frames[(case["id"], stage)][0]
                name = case["before_image"] if stage == "before" else case["image"]
                with Image.open(asset_path(root, name)) as image:
                    size = image.size
                    checks["all_images_nonuniform"] &= size == (900, 620) and max(ImageStat.Stat(image.convert("RGB")).var) > 1
                window = frame["window"]
                controls = window["controls"]
                by_id = {item["id"]: item for item in controls}
                requested = {item["id"]: item for item in entry[stage]["controls"]}
                checks[stage + "_owner_and_timing"] = (window["pid"] == evidence["collector_pid"]
                    and window["title"].startswith("Echo corpus capture ")
                    and window["client_bounds"]["width"] == size[0] and window["client_bounds"]["height"] == size[1]
                    and window["dpi"] > 0 and frame["image"] == name
                    and 0 <= frame["started_monotonic_ns"] <= frame["finished_monotonic_ns"])
                checks[stage + "_native_controls_match"] = len(by_id) == len(controls) and by_id.keys() == requested.keys() and all(
                    item["class_name"].casefold() == {"label": "static", "edit": "edit", "button": "button", "checkbox": "button"}[requested[key]["kind"]]
                    and item["text"] == requested[key]["text"] and item["enabled"] == requested[key]["enabled"]
                    and item["visible"] is True for key, item in by_id.items())
                for item in controls:
                    _mask([item["rect"]], size)
                if stage == "before":
                    continue
                target_ids, cover_ids = entry.get("targets", []), entry.get("occluders", [])
                targets = [by_id[key] for key in target_ids]
                checks["targets_enabled_visible_buttons"] = all(item["visible"] and item["enabled"]
                    and item["class_name"].casefold() == "button" for item in targets)
                target = _mask([item["rect"] for item in targets], size)
                cover = _mask([by_id[key]["rect"] for key in cover_ids], size)
                expected = ImageChops.logical_and(target, ImageChops.invert(cover))
                valid = _mask(case["valid_regions"], size)
                checks["visible_target_exact_pixel_union"] = _same(valid, expected)
                checks["occlusion_exact_pixel_union"] = _same(_mask(case["occluded_regions"], size), cover)
                checks["no_target_occlusion_overlap"] = ImageChops.logical_and(valid, cover).getbbox() is None
                buttons = [item for item in controls if item["class_name"].casefold() == "button"
                           and item["visible"] and item["enabled"]]
                neighbors = [item["rect"] for item in buttons if item["id"] not in target_ids] if case["level"] != "L1" else []
                checks["neighbor_exact_pixel_union"] = _same(_mask(case["neighbor_regions"], size), _mask(neighbors, size))
                checks["no_target_neighbor_overlap"] = ImageChops.logical_and(valid, _mask(neighbors, size)).getbbox() is None
                texts = [item["text"] for item in buttons]
                if case["level"] == "L2_negative":
                    conditions = {
                        "l2-negative-01": "Archive" not in texts,
                        "l2-negative-02": "Submit" not in texts,
                        "l2-negative-03": "Export CSV" not in texts,
                        "l2-negative-04": texts.count("Open") == 2,
                        "l2-negative-05": texts.count("Remove") == 2 and sum("not selected" in item["text"] for item in controls) == 2,
                    }
                    checks["negative_native_condition"] = conditions[case["id"]] and not case["valid_regions"]
            if case["before_image"]:
                checks["pair_pixels_differ"] = evidence["assets"][case["image"]]["pixel_sha256"] != evidence["assets"][case["before_image"]]["pixel_sha256"]
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            checks["evidence_valid"] = False
            error_type = type(exc).__name__
        else:
            error_type = None
        results.append({"case_id": case["id"], "passed": all(checks.values()), "checks": checks,
                        "failed_checks": [key for key, value in checks.items() if not value], "error_type": error_type})
    current_hashes = [evidence["assets"][case["image"]]["pixel_sha256"] for case in manifest["cases"]]
    global_checks["current_images_unique"] = len(set(current_hashes)) == 65
    passed = all(global_checks.values()) and all(item["passed"] for item in results)
    return {"schema_version": 1, "kind": "native_corpus_automated_audit", "status": "automated_checks_passed" if passed else "automated_checks_failed",
            "collection_sha256": evidence["collection_sha256"], "audit_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "global_checks": global_checks, "case_count": len(results), "passed_cases": sum(item["passed"] for item in results),
            "image_count": len(evidence["assets"]), "cases": results,
            "remaining_semantic_checks": ["L1 rubric grounded in visible evidence", "instruction clarity and ambiguity", "text readability and privacy", "representative task coverage"],
            "limitations": "Checks compare stored native-control evidence, not new OS observations or actual click execution. Nonuniform pixels do not prove legible text. Hashes do not authenticate the recorder.",
            "human_approval_granted": False, "model_quality_evaluated": False, "formal_run_allowed": False,
            "model_calls": 0, "native_input_dispatches": 0}
