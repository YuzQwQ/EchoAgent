"""Explicit connectivity probe; contains no native desktop/control integration."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import time

import httpx
from PIL import Image, ImageDraw

from .config import BenchmarkConfig, canonical_hash


async def probe_endpoint(config: BenchmarkConfig, alias: str) -> dict:
    started = time.perf_counter()
    report = {
        "schema_version": 1, "kind": "synthetic_connectivity_only", "model_alias": alias,
        "config_sha256": canonical_hash(config.model_dump()), "status": "configuration_incomplete",
        "model_quality_evaluated": False, "deployment_verified": False,
        "model_revision_verified": False, "model_calls": 0,
    }
    model = config.models.get(alias)
    if model is None:
        report["status"] = "unknown_model"
        return report
    missing = model.missing_fields()
    if missing:
        report["missing_fields"] = missing
        return report
    image = Image.new("RGB", (64, 64), "white")
    ImageDraw.Draw(image).rectangle((20, 20, 44, 44), fill="red")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    payload = {
        "model": model.served_model, "max_tokens": min(model.max_output_tokens, 32), "stream": False,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Briefly describe the colored shape in this synthetic image."},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]}],
    }
    report["model_calls"] = 1

    async def request() -> None:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                     timeout=config.timeout_seconds) as client:
            async with client.stream("POST", model.endpoint + "/chat/completions", json=payload) as response:
                report["http_status"] = response.status_code
                if response.status_code != 200:
                    report["status"] = "http_error"
                else:
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(body) + len(chunk) > 1024 * 1024:
                            raise ValueError("response_too_large")
                        body.extend(chunk)
                    parsed = json.loads(body)
                    content = parsed["choices"][0]["message"]["content"]
                    if not isinstance(content, str) or not content.strip():
                        raise ValueError("invalid_response")
                    if parsed.get("model") != model.served_model:
                        report["status"] = "model_name_mismatch"
                    else:
                        report["status"] = "connected"
                        report["response_char_count"] = len(content)

    try:
        # Overall deadline, also supported by the project's Python 3.10 baseline.
        await asyncio.wait_for(request(), timeout=config.timeout_seconds)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        report["status"] = "timeout"
    except httpx.HTTPError:
        report["status"] = "transport_error"
    except (ValueError, KeyError, IndexError, TypeError):
        # Never propagate a response/error body or exception message into the report.
        report["status"] = "invalid_response"
    report["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return report
