"""Read-only runtime inventory; inventory success is not deployment admission."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import importlib.metadata
import importlib.util
import io
import platform
import shutil
import subprocess
import sys

from .config import BenchmarkConfig, canonical_hash


def _package_versions() -> dict:
    versions = {}
    for name in ("Pillow", "httpx", "pydantic", "torch", "transformers", "vllm"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def inventory(config: BenchmarkConfig) -> dict:
    gpu = {"status": "unavailable", "devices": []}
    binary = shutil.which("nvidia-smi")
    if binary:
        try:
            run = subprocess.run(
                [binary, "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10, check=True,
            )
            devices = []
            for row in csv.reader(io.StringIO(run.stdout)):
                if len(row) != 4:
                    raise ValueError("unexpected_gpu_output")
                name, total, free, driver = [item.strip() for item in row]
                devices.append({"name": name, "total_mib": int(total), "free_mib_snapshot": int(free),
                                "driver_version": driver})
            gpu = {"status": "available", "devices": devices}
        except (OSError, subprocess.SubprocessError, ValueError):
            gpu = {"status": "inventory_failed", "devices": []}
    return {
        "schema_version": 1, "kind": "environment_inventory",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(), "system": platform.system(),
        "python_architecture": platform.machine(), "in_virtualenv": sys.prefix != sys.base_prefix,
        "packages": {name: importlib.util.find_spec(name) is not None
                     for name in ("PIL", "httpx", "torch", "transformers", "vllm")},
        "package_versions": _package_versions(),
        "gpu": gpu, "config_sha256": canonical_hash(config.model_dump()),
        "models": {name: {"checkpoint": model.checkpoint, "missing_fields": model.missing_fields(),
                          "configuration_ready": not model.missing_fields()}
                   for name, model in config.models.items()},
        "deployment_gate": "blocked", "deployment_verified": False,
        "reason": "actual_model_identity_memory_latency_and_device_coordinates_not_verified",
        "model_quality_evaluated": False,
    }
