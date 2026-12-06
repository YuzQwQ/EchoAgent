"""Real-model admission using only built-in synthetic images; no desktop input."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import statistics
import time

import httpx
from PIL import Image, ImageDraw, ImageFont

from .adapters import (QWEN_POINT_PROMPT, NATIVE_CLICK_INSTRUCTION,
                       parse_qwen_point, parse_kv_point, parse_uitars_point)
from .config import canonical_hash
from .deployment import DeploymentConfig
from .geometry import CoordinateError
from .protocols import QWEN, KV, UITARS, protocol_evidence


class AdmissionHTTPError(ValueError):
    def __init__(self, status: int, inference_oom: bool = False):
        super().__init__("local_service_error")
        self.status = status
        self.inference_oom = inference_oom


def synthetic_cases() -> list[dict]:
    """Development data only, distinct from the frozen L1/L2 dataset."""
    cases = []
    for name, region in (("center", [240, 180, 400, 300]), ("upper-left", [40, 40, 200, 140]),
                         ("lower-right", [420, 320, 600, 440])):
        image = Image.new("RGB", (640, 480), "#18212f")
        draw = ImageDraw.Draw(image)
        draw.rectangle(region, fill="#00cc66")
        font = ImageFont.load_default(size=24)
        draw.text(((region[0] + region[2]) / 2, (region[1] + region[3]) / 2),
                  "TARGET", fill="black", font=font, anchor="mm")
        cases.append({"id": name, "image": image, "region": region, "prompt": QWEN_POINT_PROMPT})
    return cases


def inline_png(image) -> tuple[str, str]:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    raw = buffer.getvalue()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii"), hashlib.sha256(raw).hexdigest()


async def _json_request(client, method: str, url: str, payload=None) -> dict:
    async with client.stream(method, url, json=payload) as response:
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=65536):
            if len(body) + len(chunk) > 1024 * 1024:
                raise ValueError("response_too_large")
            body.extend(chunk)
        if response.status_code != 200:
            try:
                error = json.loads(body)
            except ValueError:
                error = None
            oom = (response.status_code == 503 and isinstance(error, dict)
                   and error.get("error") == "inference_failed"
                   and error.get("error_type") in {"OutOfMemoryError", "CUDAOutOfMemoryError"})
            raise AdmissionHTTPError(response.status_code, oom)
        parsed = json.loads(body)
        if not isinstance(parsed, dict):
            raise ValueError("invalid_response")
        return parsed


async def run_admission(config: DeploymentConfig, port: int, repeats: int = 3) -> dict:
    if not 1024 <= port <= 65535 or not 1 <= repeats <= 10:
        raise ValueError("invalid_admission_budget")
    protocol = protocol_evidence(config.checkpoint)
    report = {
        "schema_version": 1, "kind": "real_model_synthetic_admission", "status": "identity_unverified",
        "checkpoint": config.checkpoint, "revision": config.revision,
        "config_sha256": canonical_hash(config.model_dump()), "trials": [],
        "native_input_dispatches": 0, "formal_model_quality_evaluated": False,
        "full_deployment_admission": False,
        "native_protocol": protocol,
        "description_probe": "applicable" if protocol["description_probe_applicable"] else "not_applicable_grounding_or_agent_protocol",
    }
    endpoint = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=60) as client:
        try:
            health = await asyncio.wait_for(_json_request(client, "GET", endpoint + "/health"), timeout=10)
            evidence = health["evidence"]
            if (health["status"] != "ready" or health["model"] != config.served_model
                    or evidence["checkpoint"] != config.checkpoint or evidence["revision"] != config.revision
                    or evidence["local_file_hashes_verified"] is not True
                    or evidence.get("native_protocol") != protocol
                    or evidence["configuration"] != config.model_dump(exclude={"model_directory"})):
                raise ValueError("identity_mismatch")
            report["load_evidence"] = evidence
        except (httpx.HTTPError, asyncio.TimeoutError, ValueError, KeyError, TypeError):
            report["status"] = "identity_or_health_failed"
            return report
        cases = synthetic_cases()
        if config.checkpoint != QWEN:
            for case in cases:
                case["prompt"] = NATIVE_CLICK_INSTRUCTION
        description = {"id": "description-first-call", "image": Image.new("RGB", (256, 256), "white"),
                       "prompt": "Describe the color and shape in this synthetic image in one short sentence.",
                       "region": None}
        ImageDraw.Draw(description["image"]).rectangle((70, 70, 186, 186), fill="red")
        planned = ([(description, 0)] if protocol["description_probe_applicable"] else [])
        planned += [(case, repeat) for repeat in range(repeats) for case in cases]
        for call_index, (case, repeat) in enumerate(planned):
            data_url, image_sha = inline_png(case["image"])
            trial = {"case": case["id"], "repeat": repeat, "image_sha256": image_sha, "status": "failed",
                     "cold_first_request": call_index == 0,
                     "prompt_sha256": hashlib.sha256(case["prompt"].encode()).hexdigest()}
            payload = {
                "model": config.served_model, "max_tokens": config.max_new_tokens, "stream": False,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": case["prompt"]},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ]}],
            }
            started = time.perf_counter()
            try:
                result = await asyncio.wait_for(
                    _json_request(client, "POST", endpoint + "/v1/chat/completions", payload), timeout=60,
                )
                if result.get("model") != config.served_model:
                    raise ValueError("response_model_mismatch")
                text = result["choices"][0]["message"]["content"]
                if not isinstance(text, str) or not text.strip():
                    raise ValueError("empty_response")
                trial["image_response_received"] = True
                # Only generated test imagery enters this runner; never a user image/prompt.
                trial["synthetic_response_text"] = text[:8192]
                trial["server_metrics"] = result.get("echo_benchmark", {})
                trial["usage"] = result.get("usage", {})
                if case["region"] is not None:
                    if config.checkpoint == KV:
                        parsed = parse_kv_point(text, case["image"].size)
                    elif config.checkpoint == UITARS:
                        processed = result.get("echo_benchmark", {}).get("processed_image_size")
                        if not isinstance(processed, list):
                            raise CoordinateError("processed_image_size_required")
                        parsed = parse_uitars_point(text, case["image"].size, tuple(processed))
                    else:
                        parsed = parse_qwen_point(text, case["image"].size)
                    trial["grounding"] = parsed
                    if parsed["status"] == "point":
                        x, y = parsed["source_pixel"]
                        x0, y0, x1, y1 = case["region"]
                        trial["hit_valid_region"] = x0 <= x <= x1 and y0 <= y <= y1
                        trial["status"] = "ok" if trial["hit_valid_region"] else "miss"
                    else:
                        trial["status"] = "abstain"
                else:
                    trial["status"] = "ok"  # Connectivity only; description accuracy is not scored.
            except (httpx.TimeoutException, asyncio.TimeoutError):
                trial["status"] = "timeout"
            except AdmissionHTTPError as exc:
                trial["status"] = "inference_oom" if exc.inference_oom else "service_error"
                trial["http_status"] = exc.status
            except CoordinateError as exc:
                trial["status"] = "invalid_grounding"
                trial["error_code"] = str(exc)
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                trial["status"] = "request_or_format_error"
            trial["client_total_ms"] = round((time.perf_counter() - started) * 1000, 3)
            report["trials"].append(trial)
    grounding = [trial for trial in report["trials"] if trial["case"] != "description-first-call"]
    report["image_request_succeeded"] = any(trial.get("image_response_received") is True for trial in report["trials"])
    report["debug_grounding_hits"] = sum(trial["status"] == "ok" for trial in grounding)
    report["debug_grounding_trials"] = len(grounding)
    report["failure_count"] = sum(trial["status"] != "ok" for trial in report["trials"])
    report["status"] = "debug_passed" if report["failure_count"] == 0 else "debug_failed"
    warm_grounding = [trial for trial in grounding if not trial["cold_first_request"]]
    timings = [trial["client_total_ms"] for trial in warm_grounding if trial["status"] == "ok"]
    report["warm_success_timing"] = {
        "sample_count": len(timings), "median_ms": statistics.median(timings) if timings else None,
        "trial_count": len(warm_grounding),
        "failure_count": sum(trial["status"] != "ok" for trial in warm_grounding),
        "first_request_excluded": True,
        "max_ms": max(timings) if timings else None,
        "scope": "client_encode_excluded_http_server_preprocess_generate_decode_included",
        "note": "small_development_sample_not_formal_p95_or_model_ranking",
    }
    report["dataset_sha256"] = canonical_hash([
        {"id": case["id"], "image_sha256": inline_png(case["image"])[1], "prompt": case["prompt"], "region": case["region"]}
        for case in ([description] if protocol["description_probe_applicable"] else []) + cases
    ])
    return report
