"""Explicit, offline static-data preparation. No screenshots, model calls or dotenv."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import canonical_hash


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


def read_json(path: Path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_json_key")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("nonfinite_json")

    value = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=pairs,
                       parse_constant=invalid_constant)
    if not isinstance(value, dict):
        raise ValueError("json_document_must_be_object")
    return value


def write_new_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


class Review(StrictModel):
    reviewer: str = Field(min_length=1, max_length=100)
    privacy_checked: bool
    independent_from_debug: bool
    visible_regions_checked: bool
    notes: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def nonblank(self):
        if not self.reviewer.strip() or not self.notes.strip():
            raise ValueError("review_must_not_be_blank")
        if not (self.privacy_checked and self.independent_from_debug and self.visible_regions_checked):
            raise ValueError("review_checks_required")
        return self


class Case(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    level: Literal["L1", "L2_positive", "L2_negative"]
    category: Literal["state_error", "paired_change", "complex_window", "grounding", "absent", "ambiguous"]
    instruction: str = Field(min_length=1, max_length=4000)
    source_group: str = Field(min_length=1, max_length=200)
    image: str
    before_image: str | None = None
    valid_regions: list[list[int]] = Field(default_factory=list, max_length=32)
    occluded_regions: list[list[int]] = Field(default_factory=list, max_length=32)
    neighbor_regions: list[list[int]] = Field(default_factory=list, max_length=32)
    rubric: dict[str, list[str]] = Field(default_factory=dict)
    review: Review

    @model_validator(mode="after")
    def annotation_contract(self):
        if not self.instruction.strip() or not self.source_group.strip():
            raise ValueError("instruction_and_provenance_required")
        if self.level == "L1":
            if self.category not in {"state_error", "paired_change", "complex_window"}:
                raise ValueError("invalid_l1_category")
            expected = {"state", "error", "next_step"}
            if self.category == "paired_change":
                expected.add("changes")
            if set(self.rubric) != expected or any(
                not values or any(not value.strip() for value in values) for values in self.rubric.values()
            ):
                raise ValueError("l1_review_rubric_required")
            if (self.before_image is not None) != (self.category == "paired_change"):
                raise ValueError("paired_image_required")
            if self.valid_regions or self.occluded_regions or self.neighbor_regions:
                raise ValueError("l1_has_grounding_regions")
        else:
            if self.rubric or self.before_image is not None:
                raise ValueError("invalid_l2_annotation")
            if self.level == "L2_positive":
                if self.category != "grounding" or not self.valid_regions:
                    raise ValueError("positive_regions_required")
            elif self.category not in {"absent", "ambiguous"} or self.valid_regions:
                raise ValueError("negative_must_not_have_valid_target")
        return self


def asset_path(root: Path, name: str) -> Path:
    # Portable relative PNG names only, including when a manifest is moved between OSes.
    relative = PurePosixPath(name)
    if (not name or "\\" in name or ":" in name or relative.is_absolute()
            or any(part in {".", ".."} for part in name.split("/")) or relative.suffix != ".png"):
        raise ValueError("invalid_asset_path")
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("asset_outside_dataset")
    return path


def image_evidence(path: Path) -> dict:
    encoded = path.read_bytes()
    with Image.open(path) as image:
        if image.format != "PNG" or getattr(image, "n_frames", 1) != 1:
            raise ValueError("single_png_required")
        width, height = image.size
        if width <= 0 or height <= 0 or width * height > 16_000_000:
            raise ValueError("image_size_limit")
        rgb = image.convert("RGB")
        pixels = hashlib.sha256(f"RGB:{width}:{height}:".encode() + rgb.tobytes()).hexdigest()
    return {"file_sha256": hashlib.sha256(encoded).hexdigest(), "pixel_sha256": pixels,
            "size": [width, height]}


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def validate_regions(case: Case, size: list[int]) -> None:
    width, height = size
    for rect in case.valid_regions + case.occluded_regions + case.neighbor_regions:
        if (len(rect) != 4 or not 0 <= rect[0] < rect[2] <= width
                or not 0 <= rect[1] < rect[3] <= height):
            raise ValueError("invalid_half_open_region")
    for valid in case.valid_regions:
        if any(_overlap(valid, other) for other in case.occluded_regions + case.neighbor_regions):
            raise ValueError("valid_region_contains_occlusion_or_neighbor")


def validate_cases(raw: list[dict], kind: str) -> list[Case]:
    if not isinstance(raw, list) or not raw or len(raw) > 1000:
        raise ValueError("invalid_case_count")
    cases = [Case.model_validate(value) for value in raw]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("duplicate_case_id")
    if kind == "static_candidate":
        if Counter(case.level for case in cases) != {"L1": 20, "L2_positive": 40, "L2_negative": 5}:
            raise ValueError("candidate_requires_20_40_5")
        if not {"state_error", "paired_change", "complex_window"} <= {case.category for case in cases}:
            raise ValueError("missing_l1_category")
        if not {"absent", "ambiguous"} <= {case.category for case in cases}:
            raise ValueError("missing_negative_category")
    elif kind != "static_tooling_fixture":
        raise ValueError("unsupported_static_kind")
    return cases


def _exclusions(roots: list[Path]) -> list[dict]:
    if not roots:
        raise ValueError("development_exclusion_required")
    evidence = []
    for root in roots:
        if not root.is_dir():
            raise ValueError("invalid_development_directory")
        images = sorted(root.rglob("*.png"))
        if not images:
            raise ValueError("empty_development_directory")
        for path in images:
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError("development_symlink_outside_directory")
            evidence.append(image_evidence(path))
    return sorted({item["file_sha256"]: item for item in evidence}.values(), key=lambda item: item["file_sha256"])


def freeze_dataset(source: Path, output: Path, development_roots: list[Path]) -> dict:
    draft = read_json(source / "manifest.json")
    if (set(draft) != {"schema_version", "kind", "name", "cases"}
            or type(draft["schema_version"]) is not int or draft["schema_version"] != 1
            or not isinstance(draft["name"], str) or not draft["name"].strip()):
        raise ValueError("invalid_draft_manifest")
    cases = validate_cases(draft["cases"], draft["kind"])
    if output.exists() or output.resolve().is_relative_to(source.resolve()):
        raise ValueError("new_external_output_directory_required")
    excluded = _exclusions(development_roots)
    excluded_files = {item["file_sha256"] for item in excluded}
    excluded_pixels = {item["pixel_sha256"] for item in excluded}
    assets, source_paths, rewritten, current_pixels = {}, {}, [], set()
    for case in cases:
        value = case.model_dump()
        for key in ("image", "before_image"):
            if value[key] is None:
                continue
            original = asset_path(source, value[key])
            evidence = image_evidence(original)
            if evidence["file_sha256"] in excluded_files or evidence["pixel_sha256"] in excluded_pixels:
                raise ValueError("development_image_reused")
            name = "images/" + evidence["file_sha256"] + ".png"
            assets[name], source_paths[name], value[key] = evidence, original, name
            if key == "image":
                validate_regions(case, evidence["size"])
                if draft["kind"] == "static_candidate" and evidence["pixel_sha256"] in current_pixels:
                    raise ValueError("candidate_requires_distinct_current_images")
                current_pixels.add(evidence["pixel_sha256"])
        if value["before_image"] is not None and (
            assets[value["before_image"]]["pixel_sha256"] == assets[value["image"]]["pixel_sha256"]
        ):
            raise ValueError("paired_images_identical")
        rewritten.append(value)
    manifest = {"schema_version": 1, "kind": draft["kind"] + "_frozen", "name": draft["name"],
                "cases": rewritten, "assets": assets, "development_exclusions": excluded,
                "development_exclusions_sha256": canonical_hash(excluded),
                "admission_granted": False}
    manifest["dataset_sha256"] = canonical_hash(manifest)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="static-freeze-", dir=output.parent) as temporary:
        stage = Path(temporary) / "snapshot"
        (stage / "images").mkdir(parents=True)
        for name, original in source_paths.items():
            destination = stage / name
            shutil.copyfile(original, destination)
            if image_evidence(destination) != assets[name]:
                raise ValueError("image_changed_during_freeze")
        write_new_json(stage / "manifest.json", manifest)
        load_dataset(stage)
        stage.rename(output)
    return {"status": "frozen", "kind": manifest["kind"], "case_count": len(cases),
            "dataset_sha256": manifest["dataset_sha256"], "admission_granted": False,
            "model_calls": 0, "native_input_dispatches": 0}


def load_dataset(root: Path) -> dict:
    manifest = read_json(root / "manifest.json")
    declared = manifest.get("dataset_sha256")
    if declared != canonical_hash({key: value for key, value in manifest.items() if key != "dataset_sha256"}):
        raise ValueError("dataset_hash_mismatch")
    if (set(manifest) != {"schema_version", "kind", "name", "cases", "assets", "development_exclusions",
                         "development_exclusions_sha256", "admission_granted", "dataset_sha256"}
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
            or manifest["admission_granted"] is not False
            or manifest["kind"] not in ("static_candidate_frozen", "static_tooling_fixture_frozen")):
        raise ValueError("invalid_frozen_manifest")
    cases = validate_cases(manifest["cases"], manifest["kind"].removesuffix("_frozen"))
    excluded = manifest["development_exclusions"]
    if not excluded or canonical_hash(excluded) != manifest["development_exclusions_sha256"]:
        raise ValueError("invalid_exclusion_evidence")
    referenced = {name for case in cases for name in (case.image, case.before_image) if name is not None}
    if referenced != set(manifest["assets"]):
        raise ValueError("asset_set_mismatch")
    for name, evidence in manifest["assets"].items():
        if image_evidence(asset_path(root, name)) != evidence:
            raise ValueError("asset_hash_or_size_mismatch")
        if any(evidence["file_sha256"] == item["file_sha256"] or evidence["pixel_sha256"] == item["pixel_sha256"]
               for item in excluded):
            raise ValueError("development_image_reused")
    pixels = []
    for case in cases:
        validate_regions(case, manifest["assets"][case.image]["size"])
        current = manifest["assets"][case.image]["pixel_sha256"]
        pixels.append(current)
        if case.before_image and current == manifest["assets"][case.before_image]["pixel_sha256"]:
            raise ValueError("paired_images_identical")
    if manifest["kind"] == "static_candidate_frozen" and len(set(pixels)) != len(pixels):
        raise ValueError("candidate_requires_distinct_current_images")
    return manifest


def make_template(output: Path) -> dict:
    cases = []
    for level, count in (("L1", 20), ("L2_positive", 40), ("L2_negative", 5)):
        for index in range(1, count + 1):
            category = ("state_error" if index <= 8 else "paired_change" if index <= 14 else "complex_window") if level == "L1" else (
                "grounding" if level == "L2_positive" else "absent" if index <= 3 else "ambiguous")
            criteria = ["state", "error", "next_step"] + (["changes"] if category == "paired_change" else [])
            case_id = level.lower().replace("_", "-") + f"-{index:02d}"
            cases.append({"id": case_id, "level": level, "category": category,
                          "instruction": "", "source_group": "", "image": f"images/{case_id}.png",
                          "before_image": f"images/{case_id}-before.png" if category == "paired_change" else None,
                          "valid_regions": [], "occluded_regions": [], "neighbor_regions": [],
                          "rubric": {key: [] for key in criteria} if level == "L1" else {},
                          "review": {"reviewer": "", "privacy_checked": False, "independent_from_debug": False,
                                     "visible_regions_checked": False, "notes": ""}})
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    write_new_json(output / "manifest.json", {"schema_version": 1, "kind": "static_candidate",
                                              "name": "echo-static-v1-candidate", "cases": cases})
    return {"status": "template_only", "case_slots": 65, "images_created": 0,
            "ready_to_freeze": False, "model_calls": 0, "native_input_dispatches": 0}
