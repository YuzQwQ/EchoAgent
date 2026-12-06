"""A bounded loopback-only image endpoint for the optional native backend."""

from __future__ import annotations

import base64
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from .deployment import DeploymentConfig


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str
    messages: list[dict] = Field(min_length=1, max_length=1)
    max_tokens: int = Field(ge=1, le=512)
    stream: Literal[False] = False


def decode_request(payload: dict, config: DeploymentConfig):
    request = ChatRequest.model_validate(payload)
    if request.model != config.served_model or request.max_tokens > config.max_new_tokens:
        raise ValueError("model_or_budget_mismatch")
    message = request.messages[0]
    if set(message) != {"role", "content"} or message["role"] != "user":
        raise ValueError("single_user_message_required")
    parts = message["content"]
    if not isinstance(parts, list) or len(parts) != 2:
        raise ValueError("one_text_one_image_required")
    text, image = None, None
    for part in parts:
        if not isinstance(part, dict):
            raise ValueError("invalid_content_part")
        if part.get("type") == "text" and set(part) == {"type", "text"} and text is None:
            text = part["text"]
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                raise ValueError("invalid_prompt")
        elif part.get("type") == "image_url" and set(part) == {"type", "image_url"} and image is None:
            if not isinstance(part["image_url"], dict) or set(part["image_url"]) != {"url"}:
                raise ValueError("invalid_image_url")
            url = part["image_url"]["url"]
            if not isinstance(url, str) or not url.startswith("data:image/png;base64,"):
                raise ValueError("inline_png_only")
            raw = base64.b64decode(url.split(",", 1)[1], validate=True)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("image_too_large")
            image = Image.open(io.BytesIO(raw))
            if image.format != "PNG" or image.width * image.height > 4194304:
                raise ValueError("image_dimensions_exceeded")
            image.load()
            image = image.convert("RGB")
        else:
            raise ValueError("invalid_content_part")
    if text is None or image is None:
        raise ValueError("missing_text_or_image")
    return request, image, text


def make_server(config: DeploymentConfig, engine, port: int = 8397):
    gate = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # No prompt, image, body or request path logs.

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def reply(self, status: int, body: dict):
            data = json.dumps(body, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionError):
                pass

        def do_GET(self):
            if self.headers.get("Origin"):
                self.reply(403, {"error": "browser_origin_denied"})
            elif self.path == "/health":
                self.reply(200, {"status": "ready", "model": config.served_model, "evidence": engine.evidence})
            elif self.path == "/v1/models":
                self.reply(200, {"data": [{"id": config.served_model}]})
            else:
                self.reply(404, {"error": "not_found"})

        def do_POST(self):
            started = time.perf_counter()
            if self.headers.get("Origin"):
                return self.reply(403, {"error": "browser_origin_denied"})
            if self.path != "/v1/chat/completions":
                return self.reply(404, {"error": "not_found"})
            if not gate.acquire(blocking=False):
                return self.reply(429, {"error": "inference_busy"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 6 * 1024 * 1024 or self.headers.get("Transfer-Encoding"):
                    return self.reply(413, {"error": "invalid_body_length"})
                request, image, prompt = decode_request(json.loads(self.rfile.read(length)), config)
                result = engine.infer(image, prompt, request.max_tokens)
                self.reply(200, {
                    "object": "chat.completion", "model": config.served_model,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": result["text"]}}],
                    "usage": {"prompt_tokens": result["input_tokens"], "completion_tokens": result["output_tokens"]},
                    "echo_benchmark": result["metrics"] | {
                        "server_total_ms": round((time.perf_counter() - started) * 1000, 3)},
                })
            except (ValueError, KeyError, TypeError, OSError):
                self.reply(400, {"error": "invalid_request_or_context_budget"})
            except Exception as exc:
                # Do not expose a backend traceback or memory containing prompts/images.
                self.reply(503, {"error": "inference_failed", "error_type": type(exc).__name__})
            finally:
                gate.release()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(config: DeploymentConfig, port: int, evidence_path: Path) -> None:
    from .inference import NativeEngine, DeploymentLoadError
    try:
        engine = NativeEngine(config)
    except DeploymentLoadError as exc:
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(json.dumps(exc.evidence, indent=2) + "\n", encoding="utf-8")
        raise
    with make_server(config, engine, port) as server:
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(json.dumps(engine.evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"event": "ready", "port": server.server_port, "model": config.served_model}), flush=True)
        server.serve_forever(poll_interval=0.2)
