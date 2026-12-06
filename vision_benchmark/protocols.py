"""Pinned native prompt/message protocols. These only describe proposals, never execute them.

KV: vocaela/kv-ground@04cf5309cadb311882edf52d2c7a1fa75611583f/utils.py (MIT).
UI-TARS: bytedance/UI-TARS@582f3a7ea5d285ee8ed9e2e84048d1ab01453c49/
data/test_messages_single_image.json, README_coordinates.md (Apache-2.0).
Prompt text is retained in prompts/ with the official message ordering.
"""

import hashlib
from pathlib import Path

from .config import canonical_hash


QWEN = "Qwen/Qwen3-VL-4B-Instruct"
KV = "vocaela/KV-Ground-4B-BaseQw3vl"
UITARS = "ByteDance-Seed/UI-TARS-1.5-7B"
ROOT = Path(__file__).resolve().parent


def protocol_evidence(checkpoint: str) -> dict:
    if checkpoint not in {QWEN, KV, UITARS}:
        raise ValueError("native_adapter_required")
    prompt_file = {KV: "kv-ground-system.txt", UITARS: "uitars-user.txt"}.get(checkpoint)
    prompt = (ROOT / "prompts" / prompt_file).read_text(encoding="utf-8") if prompt_file else ""
    result = {
        "id": {QWEN: "qwen-point-json-v1", KV: "kv-tool-call-round-v1",
               UITARS: "uitars15-absolute-resized-click-v1"}[checkpoint],
        "description_probe_applicable": checkpoint == QWEN,
        "prompt_text": prompt,
        "source_revision": {QWEN: None, KV: "04cf5309cadb311882edf52d2c7a1fa75611583f",
                            UITARS: "582f3a7ea5d285ee8ed9e2e84048d1ab01453c49"}[checkpoint],
        "parser_code_sha256": hashlib.sha256((ROOT / "adapters.py").read_bytes()).hexdigest(),
        "message_builder_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "action_dispatch_enabled": False,
    }
    return result | {"sha256": canonical_hash(result)}


def build_messages(checkpoint: str, image, instruction: str) -> list[dict]:
    protocol = protocol_evidence(checkpoint)
    image_part = {"type": "image", "image": image}
    text_part = {"type": "text", "text": instruction}
    if checkpoint == UITARS:
        # The 1.5 deployment example uses two consecutive user messages, text then image.
        # Processor 4.57 traverses every content item for visuals; a plain string
        # crashes that traversal. A text content item renders identical template bytes.
        return [{"role": "user", "content": [{"type": "text", "text":
                  protocol["prompt_text"].replace("{instruction}", instruction)}]},
                {"role": "user", "content": [image_part]}]
    user = {"role": "user", "content": [image_part, text_part]}
    if checkpoint == KV:
        return [{"role": "system", "content": [{"type": "text", "text": protocol["prompt_text"]}]}, user]
    return [user]
