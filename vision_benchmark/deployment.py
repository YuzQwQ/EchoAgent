"""Explicit, pinned deployment. Loading/inference are always offline."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import canonical_hash


class DeploymentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    checkpoint: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    model_directory: str = Field(min_length=1)
    served_model: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,199}$")
    dtype: Literal["bfloat16"] = "bfloat16"
    attention: Literal["sdpa"] = "sdpa"
    quantization: Literal["none", "bnb-nf4"] = "none"
    context_tokens: int = Field(default=4096, ge=256, le=16384)
    max_new_tokens: int = Field(default=128, ge=1, le=512)
    min_pixels: int = Field(default=65536, ge=1024, le=1048576)
    max_pixels: int = Field(default=1048576, ge=1024, le=4194304)
    seed: int = Field(default=0, ge=0, le=2**32 - 1)

    @model_validator(mode="after")
    def budgets(self):
        if self.min_pixels > self.max_pixels or self.max_new_tokens >= self.context_tokens:
            raise ValueError("invalid_deployment_budget")
        return self


def load_deployment(path: Path) -> DeploymentConfig:
    return DeploymentConfig.model_validate(json.loads(path.read_text(encoding="utf-8-sig")))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_name(name: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+\.(json|txt|safetensors)", name))


def _download_file(client: httpx.Client, url: str, path: Path, size: int,
                   *, range_client_factory=None) -> None:
    partial = path.with_suffix(path.suffix + ".partial")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > size:
        raise ValueError("partial_larger_than_source")
    if offset == size:
        partial.replace(path)
        return
    if size - offset > 64 * 1024 * 1024:
        _download_ranges(client, url, partial, offset, size, client_factory=range_client_factory)
        partial.replace(path)
        return
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    with client.stream("GET", url, headers=headers, follow_redirects=True) as response:
        response.raise_for_status()
        append = offset > 0 and response.status_code == 206
        if append and not response.headers.get("content-range", "").startswith(f"bytes {offset}-"):
            raise ValueError("invalid_resume_range")
        written = offset if append else 0
        with partial.open("ab" if append else "wb") as stream:
            for block in response.iter_bytes(chunk_size=1024 * 1024):
                written += len(block)
                if written > size:
                    raise ValueError("download_exceeds_declared_size")
                stream.write(block)
        if written != size:
            raise ValueError("incomplete_download")
    partial.replace(path)


def _download_ranges(client: httpx.Client, url: str, partial: Path, offset: int, size: int,
                     *, chunk_size: int = 8 * 1024 * 1024, client_factory=None) -> None:
    """Bounded range workers; preserve existing prefix and partial chunks on failure."""
    ranges = [(start, min(size, start + chunk_size) - 1) for start in range(offset, size, chunk_size)]
    # Reuse prefixes from older, larger chunks when changing transfer granularity.
    # Keep them untouched until the final source hash is checked by download_model.
    legacy = []
    for candidate in partial.parent.glob(partial.name + ".range-*"):
        match = re.fullmatch(re.escape(partial.name) + r"\.range-(\d+)-(\d+)", candidate.name)
        if not match or candidate.is_symlink():
            continue
        first, last = map(int, match.groups())
        length = candidate.stat().st_size
        if last - first + 1 > chunk_size and 0 < length <= last - first + 1 and last < size:
            legacy.append((candidate, first, first + length))

    def fetch(bounds):
        start, end = bounds
        piece = partial.with_name(f"{partial.name}.range-{start}-{end}")
        done = piece.stat().st_size if piece.exists() else 0
        if done > end - start + 1 or piece.is_symlink():
            raise ValueError("invalid_range_partial")
        if done == 0:
            for source, first, available_end in legacy:
                if first <= start < available_end:
                    length = min(end + 1, available_end) - start
                    with source.open("rb") as stream, piece.open("wb") as target:
                        stream.seek(start - first)
                        target.write(stream.read(length))
                    done = piece.stat().st_size
                    break
        if done == end - start + 1:
            return piece
        for attempt in range(3):
            done = piece.stat().st_size if piece.exists() else 0
            position = start + done
            try:
                # A long-lived cross-shard pool stalled under concurrent redirects
                # on this Windows/proxy stack. Each production range attempt owns
                # and closes its pool; tests may still supply a fake shared client.
                context = client_factory() if client_factory is not None else nullcontext(client)
                with context as range_client:
                    with range_client.stream("GET", url, headers={"Range": f"bytes={position}-{end}"},
                                             follow_redirects=True) as response:
                        response.raise_for_status()
                        expected = f"bytes {position}-{end}/{size}"
                        if response.status_code != 206 or response.headers.get("content-range") != expected:
                            raise ValueError("server_range_mismatch")
                        with piece.open("ab") as stream:
                            for block in response.iter_bytes(chunk_size=1024 * 1024):
                                done += len(block)
                                if done > end - start + 1:
                                    raise ValueError("range_exceeds_declared_size")
                                stream.write(block)
                if done != end - start + 1:
                    raise httpx.ReadError("incomplete_range")
                print(json.dumps({"event": "range_downloaded", "file": partial.name,
                                  "start": start, "end": end, "bytes": done}), flush=True)
                return piece
            except Exception as exc:
                print(json.dumps({"event": "range_error", "file": partial.name, "start": start, "end": end,
                                  "attempt": attempt + 1, "error_type": type(exc).__name__,
                                  "http_status": exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None}),
                      flush=True)
                if not isinstance(exc, httpx.TransportError) or attempt == 2:
                    raise

    with ThreadPoolExecutor(max_workers=16) as pool:
        pieces = list(pool.map(fetch, ranges))
    with partial.open("ab") as output:
        for piece in pieces:
            with piece.open("rb") as source:
                shutil.copyfileobj(source, output, length=8 * 1024 * 1024)
            piece.unlink()
    if partial.stat().st_size != size:
        raise ValueError("range_merge_size_mismatch")


def download_model(config: DeploymentConfig, transport: str = "http") -> dict:
    """Network is used ONLY by the explicit download command, with no HF credentials."""
    root = Path(config.model_directory).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if transport not in {"http", "hf-xet"}:
        raise ValueError("invalid_download_transport")
    hub_download = None

    def range_client_factory():
        return httpx.Client(timeout=httpx.Timeout(120, connect=30, pool=10),
                            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2))
    if transport == "hf-xet":
        # Explicit opt-in only. No login or implicit cached/environment token use.
        cache = root.parent / "echo-vision/cache/huggingface"
        os.environ["HF_HOME"] = str(cache)
        os.environ["HF_XET_CACHE"] = str(cache / "xet")
        os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["HF_HUB_DISABLE_XET"] = "0"
        os.environ["HF_XET_NUM_CONCURRENT_RANGE_GETS"] = "8"
        os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
        from huggingface_hub import hf_hub_download
        import hf_xet  # Require the explicitly installed optional transport.
        hub_download = hf_hub_download
    metadata_url = f"https://huggingface.co/api/models/{config.checkpoint}/revision/{config.revision}"
    # Public downloads may use the user's configured system proxy. Inference/probe
    # remain offline/loopback with trust_env=False and never load production dotenv.
    with httpx.Client(timeout=httpx.Timeout(120, connect=30)) as client:
        response = client.get(metadata_url, params={"blobs": "true"})
        response.raise_for_status()
        metadata = response.json()
        if metadata["sha"] != config.revision:
            raise ValueError("hub_revision_mismatch")
        def fetch(item):
            name = item["rfilename"]
            size = item["size"]
            lfs_sha = item.get("lfs", {}).get("sha256")
            path = root / name
            if path.is_symlink():
                raise ValueError("model_file_symlink")
            if not path.exists() or path.stat().st_size != size:
                print(json.dumps({"event": "downloading", "file": name, "bytes": size}), flush=True)
                if hub_download is not None:
                    hub_download(repo_id=config.checkpoint, revision=config.revision, filename=name,
                                 local_dir=str(root), token=False)
                else:
                    _download_file(client, f"https://huggingface.co/{config.checkpoint}/resolve/{config.revision}/{name}",
                                   path, size, range_client_factory=range_client_factory)
            sha = file_sha256(path)
            if lfs_sha:
                if sha != lfs_sha:
                    raise ValueError("hub_weight_hash_mismatch")
            else:
                data = path.read_bytes()
                blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
                if blob != item["blobId"]:
                    raise ValueError("hub_metadata_hash_mismatch")
            return {"name": name, "size": size, "sha256": sha,
                    "hub_lfs_sha256": lfs_sha, "hub_blob_id": item["blobId"]}

        # Independent shards can transfer concurrently; no executable repository code.
        selected = [item for item in metadata["siblings"] if _safe_name(item["rfilename"])]
        with ThreadPoolExecutor(max_workers=2) as pool:
            files = list(pool.map(fetch, selected))
    if not any(item["name"].endswith(".safetensors") for item in files):
        raise ValueError("no_safetensors_weights")
    manifest = {"schema_version": 1, "checkpoint": config.checkpoint, "revision": config.revision,
                "files": files, "source": "huggingface-pinned-public-revision"}
    manifest["manifest_sha256"] = canonical_hash(manifest)
    (root / "echo-model-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"kind": "explicit_model_download", "checkpoint": config.checkpoint, "revision": config.revision,
            "transport": transport,
            "manifest_sha256": manifest["manifest_sha256"], "files": len(files),
            "bytes": sum(item["size"] for item in files)}


def verify_model(config: DeploymentConfig) -> dict:
    root = Path(config.model_directory).resolve()
    manifest = json.loads((root / "echo-model-manifest.json").read_text(encoding="utf-8"))
    digest = manifest.pop("manifest_sha256")
    if canonical_hash(manifest) != digest:
        raise ValueError("model_manifest_hash_mismatch")
    if manifest["checkpoint"] != config.checkpoint or manifest["revision"] != config.revision:
        raise ValueError("model_identity_mismatch")
    names = set()
    for item in manifest["files"]:
        name = item["name"]
        if not _safe_name(name) or name in names:
            raise ValueError("invalid_model_file")
        names.add(name)
        path = root / name
        if path.is_symlink() or path.stat().st_size != item["size"] or file_sha256(path) != item["sha256"]:
            raise ValueError("local_model_hash_mismatch")
        if name.endswith(".safetensors") and item["hub_lfs_sha256"] != item["sha256"]:
            raise ValueError("weight_source_hash_missing")
    # The Transformers loader must not be able to select undeclared local weights/configs.
    actual = {p.name for p in root.iterdir() if p.is_file() and _safe_name(p.name)
              and p.name != "echo-model-manifest.json"}
    if actual != names or not any(name.endswith(".safetensors") for name in names):
        raise ValueError("undeclared_or_missing_model_files")
    manifest["manifest_sha256"] = digest
    return manifest
