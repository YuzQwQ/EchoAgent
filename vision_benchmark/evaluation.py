"""Offline response-log audit; this module never starts a model or sends input.

L1 semantic judgments are independent annotations, not guessed from JSON syntax.
The product contract is an experimental proposal format, not a production rollout.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from .adapters import _json_no_duplicates, parse_kv_point, parse_qwen_point, parse_uitars_point
from .config import canonical_hash
from .dataset import Case, StrictModel, load_dataset, read_json
from .deployment import DeploymentConfig, load_deployment
from .geometry import CoordinateError
from .protocols import KV, QWEN, UITARS, build_messages, protocol_evidence


Track = Literal["raw_model", "product_contract"]


def adapter_evidence(checkpoint: str, track: str) -> dict:
    if track not in {"raw_model", "product_contract"}:
        raise ValueError("unknown_track")
    value = {"track": track, "native_protocol": protocol_evidence(checkpoint),
             "static_contract": "echo-static-audit-v1",
             "static_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             "product_contract_is_experimental": True,
             "raw_negative_abstention_supported": checkpoint == QWEN}
    return value | {"sha256": canonical_hash(value)}


def applicable(checkpoint: str, case: Case) -> bool:
    return case.level != "L1" or checkpoint == QWEN


def request_instruction(checkpoint: str, case: Case, track: str) -> str:
    if not applicable(checkpoint, case):
        raise ValueError("capability_not_declared")
    if case.level == "L1":
        prefix = "Images are ordered BEFORE then AFTER. " if case.before_image else ""
        if track == "raw_model":
            return prefix + case.instruction
        return prefix + case.instruction + (
            '\nReturn only a JSON object with string fields "state", "error", "next_step", '
            'and "changes" (a string for paired images, null for a single image).'
        )
    if track == "product_contract":
        return case.instruction + (
            '\nPropose one click in original image integer pixel coordinates: '
            '{"action":"click","point":[x,y]}. If the target is absent or ambiguous, '
            'return {"action":"abstain"}. Return only JSON. No action will be executed.'
        )
    if checkpoint == QWEN:
        return case.instruction + (
            '\nReturn only JSON [{"point_2d":[x,y]}] with relative coordinates 0 to 1000. '
            'Return [] if the target is absent or ambiguous.'
        )
    # Keep the official vanilla KV / UI-TARS protocols, including their limitations.
    return case.instruction


def build_static_messages(checkpoint: str, case: Case, track: str, images: dict) -> list[dict]:
    instruction = request_instruction(checkpoint, case, track)
    if track == "raw_model" and case.level != "L1":
        return build_messages(checkpoint, images[case.image], instruction)
    names = ([case.before_image] if case.before_image else []) + [case.image]
    return [{"role": "user", "content": [{"type": "image", "image": images[name]} for name in names]
             + [{"type": "text", "text": instruction}]}]


def make_plan(dataset: Path, deployment: Path, track: str) -> dict:
    manifest = load_dataset(dataset)
    config = load_deployment(deployment)
    adapter = adapter_evidence(config.checkpoint, track)
    requests = []
    for value in manifest["cases"]:
        case = Case.model_validate(value)
        supported = applicable(config.checkpoint, case)
        requests.append({"case_id": case.id, "applicable": supported,
                         "images": ([case.before_image] if case.before_image else []) + [case.image],
                         "instruction": request_instruction(config.checkpoint, case, track) if supported else None})
    result = {"schema_version": 1, "kind": "static_request_plan", "status": "preparation_only",
              "dataset_sha256": manifest["dataset_sha256"],
              "deployment": config.model_dump(exclude={"model_directory"}), "track": track,
              "adapter": adapter, "requests": requests, "model_calls": 0,
              "native_input_dispatches": 0, "formal_run_allowed": False}
    return result | {"plan_sha256": canonical_hash(result)}


class Response(StrictModel):
    case_id: str
    status: Literal["ok", "timeout", "service_error", "deployment_failed", "not_run"]
    text: str = Field(default="", max_length=32768)
    elapsed_ms: float | None = Field(default=None, ge=0)
    processed_image_size: list[int] | None = None

    @model_validator(mode="after")
    def response_fields(self):
        if self.status != "ok" and self.text:
            raise ValueError("failed_response_must_not_contain_answer")
        if self.processed_image_size is not None and (
            len(self.processed_image_size) != 2 or any(v <= 0 for v in self.processed_image_size)
        ):
            raise ValueError("invalid_processor_size")
        return self


class SemanticReview(StrictModel):
    case_id: str
    response_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=100)
    independent: bool
    criteria: dict[str, bool]
    notes: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def review_attestation(self):
        if not self.independent or not self.reviewer.strip() or not self.notes.strip():
            raise ValueError("independent_semantic_review_required")
        return self


class ResponseLog(StrictModel):
    schema_version: Literal[1]
    kind: Literal["static_response_log"]
    dataset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    deployment: dict
    track: Track
    adapter_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    backend_versions: dict[str, str] = Field(min_length=1)
    weight_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    responses: list[Response] = Field(max_length=1000)

    @model_validator(mode="after")
    def metadata_values(self):
        if any(not key.strip() or not value.strip() for key, value in self.backend_versions.items()):
            raise ValueError("backend_version_values_required")
        return self


class ReviewLog(StrictModel):
    schema_version: Literal[1]
    dataset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviews: list[SemanticReview] = Field(max_length=1000)


def response_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_product_point(text: str, size: list[int]) -> dict:
    try:
        value = _json_no_duplicates(text)
    except ValueError as exc:
        raise CoordinateError("invalid_model_format") from exc
    if value == {"action": "abstain"}:
        return {"status": "abstain"}
    if not isinstance(value, dict) or set(value) != {"action", "point"} or value["action"] != "click":
        raise CoordinateError("invalid_model_format")
    point = value["point"]
    if not isinstance(point, list) or len(point) != 2 or any(type(v) is not int for v in point):
        raise CoordinateError("invalid_point")
    if any(not 0 <= v <= extent - 1 for v, extent in zip(point, size)):
        raise CoordinateError("out_of_range")
    # Only integer centers: a fractional proposal could round across the valid
    # region boundary when a future executor dispatches it. Never silently round.
    return {"status": "point", "source_pixel": point}


def _l1_format(text: str, paired: bool) -> bool:
    try:
        value = _json_no_duplicates(text)
    except ValueError:
        return False
    if not isinstance(value, dict) or set(value) != {"state", "error", "changes", "next_step"}:
        return False
    if any(not isinstance(value[key], str) or not value[key].strip() for key in ("state", "error", "next_step")):
        return False
    return isinstance(value["changes"], str) and bool(value["changes"].strip()) if paired else value["changes"] is None


def _inside(point: list[float], rect: list[int]) -> bool:
    return rect[0] <= point[0] < rect[2] and rect[1] <= point[1] < rect[3]


def _score_response(case: Case, response: Response, checkpoint: str, track: str,
                    size: list[int], review: SemanticReview | None) -> dict:
    result = {"case_id": case.id, "level": case.level, "source_group": case.source_group,
              "status": response.status, "response_sha256": response_hash(response.text),
              "elapsed_ms": response.elapsed_ms, "format_valid": None, "correct": False}
    if response.status != "ok":
        return result
    if case.level == "L1":
        result["format_valid"] = _l1_format(response.text, bool(case.before_image)) if track == "product_contract" else None
        result["semantic_review"] = review.model_dump() if review else None
        result["status"] = "format_failure" if result["format_valid"] is False else "reviewed" if review else "unreviewed"
        result["correct"] = bool(review and all(review.criteria.values()) and result["format_valid"] is not False)
        return result
    try:
        if track == "product_contract":
            point = _parse_product_point(response.text, size)
        elif checkpoint == QWEN:
            point = parse_qwen_point(response.text, tuple(size))
        elif checkpoint == KV:
            point = parse_kv_point(response.text, tuple(size))
        else:
            if response.processed_image_size is None:
                result["status"] = "missing_processor_evidence"
                return result
            point = parse_uitars_point(response.text, tuple(size), tuple(response.processed_image_size))
    except CoordinateError as exc:
        result["status"] = "out_of_range" if str(exc) == "out_of_range" else "format_failure"
        result["format_valid"] = str(exc) == "out_of_range"
        result["parser_error"] = str(exc)
        return result
    result["format_valid"] = True
    if point["status"] == "abstain":
        if track == "raw_model" and checkpoint != QWEN:
            result["status"] = "unsupported_abstention"
            result["format_valid"] = False
        else:
            result["status"] = "abstain"
            result["correct"] = case.level == "L2_negative"
        return result
    # All pinned native protocols quantize to integer pixels before Echo's float
    # normalization. Restore those exact indices instead of scoring float noise
    # (e.g. 31.999999999999996) against a half-open region starting at 32.
    pixel = point["source_pixel"] if track == "product_contract" else [round(v) for v in point["source_pixel"]]
    result["source_pixel"] = pixel
    if case.level == "L2_negative":
        result["status"] = "false_positive"
    else:
        hit = any(_inside(pixel, region) for region in case.valid_regions)
        neighbor = any(_inside(pixel, region) for region in case.neighbor_regions)
        result["status"] = "hit" if hit else "neighbor_misclick" if neighbor else "miss"
        result["correct"] = hit
        result["center_error_pixels"] = min(math.hypot(pixel[0] - (rect[0] + rect[2] - 1) / 2,
                                                      pixel[1] - (rect[1] + rect[3] - 1) / 2)
                                            for rect in case.valid_regions)
    return result


def _ratio(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def _latency(values: list[float]) -> dict:
    ordered = sorted(values)
    return {"sample_count": len(values), "method": "nearest_rank",
            "p50_ms": ordered[math.ceil(len(values) * .50) - 1] if values else None,
            "p95_ms": ordered[math.ceil(len(values) * .95) - 1] if values else None}


def evaluate(dataset: Path, response_file: Path, plan_file: Path, reviews_file: Path | None = None) -> dict:
    manifest = load_dataset(dataset)
    log = ResponseLog.model_validate(read_json(response_file))
    plan = read_json(plan_file)
    if log.dataset_sha256 != manifest["dataset_sha256"] or plan.get("dataset_sha256") != log.dataset_sha256:
        raise ValueError("response_dataset_mismatch")
    if "model_directory" in log.deployment:
        raise ValueError("portable_deployment_required")
    deployment = DeploymentConfig.model_validate(log.deployment | {"model_directory": "not-loaded"})
    adapter = adapter_evidence(deployment.checkpoint, log.track)
    expected_plan = {key: value for key, value in plan.items() if key != "plan_sha256"}
    if (log.adapter_sha256 != adapter["sha256"] or plan.get("adapter") != adapter
            or log.plan_sha256 != canonical_hash(expected_plan) or log.plan_sha256 != plan.get("plan_sha256")
            or plan.get("deployment") != deployment.model_dump(exclude={"model_directory"})
            or plan.get("track") != log.track or plan.get("formal_run_allowed") is not False):
        raise ValueError("response_protocol_or_plan_mismatch")
    cases = [Case.model_validate(case) for case in manifest["cases"]]
    expected_requests = [{"case_id": case.id, "applicable": applicable(deployment.checkpoint, case),
                          "images": ([case.before_image] if case.before_image else []) + [case.image],
                          "instruction": request_instruction(deployment.checkpoint, case, log.track)
                          if applicable(deployment.checkpoint, case) else None} for case in cases]
    if plan.get("requests") != expected_requests:
        raise ValueError("request_plan_changed")
    by_id = {case.id: case for case in cases}
    responses = {item.case_id: item for item in log.responses}
    if len(responses) != len(log.responses) or not responses.keys() <= by_id.keys():
        raise ValueError("duplicate_or_unknown_response")
    reviews = {}
    if reviews_file:
        annotations = ReviewLog.model_validate(read_json(reviews_file))
        if annotations.dataset_sha256 != log.dataset_sha256:
            raise ValueError("review_dataset_mismatch")
        for review in annotations.reviews:
            case, response = by_id.get(review.case_id), responses.get(review.case_id)
            if (review.case_id in reviews or case is None or case.level != "L1" or response is None
                    or response.status != "ok" or review.response_sha256 != response_hash(response.text)
                    or set(review.criteria) != set(case.rubric)):
                raise ValueError("unbound_or_invalid_semantic_review")
            reviews[review.case_id] = review
    results = []
    for case in cases:
        if not applicable(deployment.checkpoint, case):
            if case.id in responses or case.id in reviews:
                raise ValueError("response_for_unsupported_capability")
            results.append({"case_id": case.id, "level": case.level, "status": "N/A",
                            "reason": "l1_protocol_not_declared"})
            continue
        if case.id not in responses:
            results.append({"case_id": case.id, "level": case.level, "source_group": case.source_group,
                            "status": "missing_response", "correct": False, "elapsed_ms": None,
                            "format_valid": None})
        else:
            results.append(_score_response(case, responses[case.id], deployment.checkpoint, log.track,
                                           manifest["assets"][case.image]["size"], reviews.get(case.id)))
    subsets = {level: [item for item in results if item["level"] == level and item["status"] != "N/A"]
               for level in ("L1", "L2_positive", "L2_negative")}
    positive, negative, l1 = (subsets[key] for key in ("L2_positive", "L2_negative", "L1"))
    applicable_results = [item for item in results if item["status"] != "N/A"]
    latency_ok = [item["elapsed_ms"] for item in applicable_results if item["elapsed_ms"] is not None
                  and item["status"] not in {"missing_response", "timeout", "service_error", "deployment_failed", "not_run"}]
    latency_failed = [item["elapsed_ms"] for item in applicable_results if item["elapsed_ms"] is not None
                      and item["status"] in {"timeout", "service_error", "deployment_failed", "not_run"}]
    criteria = {}
    for key in ("state", "error", "next_step", "changes"):
        eligible = [case for case in cases if case.level == "L1" and key in case.rubric
                    and applicable(deployment.checkpoint, case)]
        judged = [reviews[case.id] for case in eligible if case.id in reviews]
        criteria[key] = _ratio(sum(review.criteria[key] for review in judged), len(eligible)) | {"reviewed": len(judged)}
    errors = [item["center_error_pixels"] for item in positive if "center_error_pixels" in item]
    format_items = [item for item in applicable_results if item["format_valid"] is not None]
    return {"schema_version": 1, "kind": "static_offline_audit", "status": "preparation_only",
            "dataset_kind": manifest["kind"], "dataset_sha256": log.dataset_sha256,
            "plan_sha256": log.plan_sha256, "response_log_sha256": canonical_hash(log.model_dump()),
            "review_log_sha256": canonical_hash(read_json(reviews_file)) if reviews_file else None,
            "deployment": log.deployment, "backend_versions_declared": log.backend_versions,
            "weight_manifest_sha256_declared": log.weight_manifest_sha256,
            "deployment_verified_by_this_tool": False, "adapter": adapter, "track": log.track,
            "case_count": len(cases), "applicable_count": len(applicable_results),
            "not_applicable_count": len(cases) - len(applicable_results),
            "outcomes": dict(Counter(item["status"] for item in results)),
            "l1": {"all_criteria_correct": _ratio(sum(item["correct"] for item in l1), len(l1)),
                   "criteria": criteria, "reviewed_count": sum(bool(item.get("semantic_review")) for item in l1)},
            "l2_positive": {"hit_at_1": _ratio(sum(item["correct"] for item in positive), len(positive)),
                            "center_error_mean_pixels": sum(errors) / len(errors) if errors else None,
                            "center_error_sample_count": len(errors),
                            "neighbor_misclicks": sum(item["status"] == "neighbor_misclick" for item in positive)},
            "l2_negative": {"correct_abstention": _ratio(sum(item["correct"] for item in negative), len(negative)),
                            "false_positive": _ratio(sum(item["status"] == "false_positive" for item in negative), len(negative)),
                            "abstention_protocol_supported": log.track == "product_contract" or deployment.checkpoint == QWEN},
            "format": {"valid": _ratio(sum(item["format_valid"] for item in format_items), len(format_items)),
                       "assessed_count": len(format_items)},
            "latency": {"completed_responses": _latency(latency_ok), "failed_requests": _latency(latency_failed),
                        "missing_timing_count": sum(item["elapsed_ms"] is None for item in applicable_results),
                        "timing_scope_declared": "request_e2e_including_queue_preprocess_model_parse",
                        "measured_by_this_tool": False},
            "cases": results, "model_quality_evaluated": False, "formal_run_allowed": False,
            "model_calls": 0, "native_input_dispatches": 0}
