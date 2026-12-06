"""Optional native Transformers backend. Importing the benchmark never imports Torch."""

from __future__ import annotations

import importlib.metadata
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import canonical_hash
from .deployment import DeploymentConfig, verify_model
from .protocols import build_messages, protocol_evidence


class InferenceError(ValueError):
    pass


class DeploymentLoadError(InferenceError):
    def __init__(self, evidence: dict):
        super().__init__("native_model_load_failed")
        self.evidence = evidence


def quantization_options(config: DeploymentConfig, torch, factory=None) -> dict:
    """Explicit separate deployment only; never silently fall back on OOM."""
    if config.quantization == "none":
        return {}
    if importlib.metadata.version("bitsandbytes") != "0.50.2":
        raise InferenceError("quantizer_version_mismatch")
    if factory is None:
        from transformers import BitsAndBytesConfig
        factory = BitsAndBytesConfig
    return {"quantization_config": factory(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                           bnb_4bit_use_double_quant=True,
                                           bnb_4bit_compute_dtype=torch.bfloat16)}


def quantization_label(config: DeploymentConfig) -> str:
    return "none-bfloat16" if config.quantization == "none" else "bitsandbytes-nf4-double-bfloat16"


def runtime_versions(config: DeploymentConfig) -> dict:
    versions = {name: importlib.metadata.version(name) for name in
                ("torch", "torchvision", "transformers", "accelerate", "Pillow", "safetensors")}
    if config.quantization != "none":
        try:
            versions["bitsandbytes"] = importlib.metadata.version("bitsandbytes")
        except importlib.metadata.PackageNotFoundError:
            versions["bitsandbytes"] = "unavailable"
    return versions


class NativeEngine:
    def __init__(self, config: DeploymentConfig):
        started = time.perf_counter()
        protocol = protocol_evidence(config.checkpoint)
        manifest = verify_model(config)
        verified_seconds = time.perf_counter() - started
        cache_root = Path(config.model_directory).resolve().parent / "echo-vision/cache"
        for name, folder in (("HF_HOME", "huggingface"), ("TORCH_HOME", "torch"),
                             ("CUDA_CACHE_PATH", "cuda")):
            path = cache_root / folder
            path.mkdir(parents=True, exist_ok=True)
            os.environ[name] = str(path)
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        if not torch.cuda.is_available():
            raise InferenceError("cuda_unavailable")
        self.torch, self.config = torch, config
        torch.manual_seed(config.seed)
        torch.cuda.manual_seed_all(config.seed)
        torch.cuda.reset_peak_memory_stats()
        free_before, total = torch.cuda.mem_get_info()
        loaded_start = time.perf_counter()
        self.processor = AutoProcessor.from_pretrained(
            config.model_directory, local_files_only=True, trust_remote_code=False, use_fast=True,
        )
        self.processor.image_processor.size = {"shortest_edge": config.min_pixels,
                                              "longest_edge": config.max_pixels}
        try:
            quant_options = quantization_options(config, torch)
            self.model = AutoModelForImageTextToText.from_pretrained(
                config.model_directory, local_files_only=True, trust_remote_code=False,
                use_safetensors=True, dtype=torch.bfloat16, device_map={"": "cuda:0"},
                attn_implementation=config.attention,
                **quant_options,
            ).eval()
            parameter_devices = sorted({str(parameter.device) for parameter in self.model.parameters()})
            if parameter_devices != ["cuda:0"]:
                raise InferenceError("cpu_or_meta_parameters_disallowed")
            four_bit_loaded = bool(getattr(self.model, "is_loaded_in_4bit", False))
            quantized_modules = None
            quantization_observed = None
            if config.quantization == "bnb-nf4":
                from bitsandbytes.nn import Linear4bit
                layers = [module for module in self.model.modules() if isinstance(module, Linear4bit)]
                quantized_modules = len(layers)
                if not four_bit_loaded or quantized_modules == 0:
                    raise InferenceError("declared_quantization_not_loaded")
                if not all(module.weight.dtype == torch.uint8 and module.weight.device.type == "cuda"
                           and module.weight.quant_state is not None and module.weight.quant_state.nested
                           and module.weight.quant_type == "nf4" and module.weight.compress_statistics
                           and module.compute_dtype == torch.bfloat16 for module in layers):
                    raise InferenceError("quantization_parameters_not_effective")
                quantization_observed = {"linear_modules": quantized_modules, "storage_dtype": "torch.uint8",
                                         "quant_type": "nf4", "double_quant": True, "compute_dtype": "torch.bfloat16"}
            elif bool(getattr(self.model, "is_quantized", False)):
                raise InferenceError("undeclared_quantization_loaded")
        except Exception as exc:
            # Startup has no user imagery/prompt. Persist typed evidence, never a guessed OOM.
            raise DeploymentLoadError({
                "kind": "native_model_load_failure", "status": "load_failed",
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
                "failure_stage": "model_load", "error_type": type(exc).__name__,
                "cuda_out_of_memory": isinstance(exc, torch.cuda.OutOfMemoryError),
                "checkpoint": config.checkpoint, "revision": config.revision,
                "manifest_sha256": manifest["manifest_sha256"], "local_file_hashes_verified": True,
                "configuration": config.model_dump(exclude={"model_directory"}),
                "native_protocol": protocol,
                "gpu": torch.cuda.get_device_name(), "cuda_runtime": torch.version.cuda,
                "gpu_free_before_load_mib": round(free_before / 2**20, 2),
                "load_peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 2),
                "load_peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 2),
                "startup_seconds": round(time.perf_counter() - started, 3),
                "cpu_offload": False, "quantization": quantization_label(config),
                "versions": runtime_versions(config),
                "model_quality_evaluated": False, "full_deployment_admission": False,
            }) from exc
        torch.cuda.synchronize()
        self.calls = 0
        self.evidence = {
            "kind": "native_model_loaded", "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            "checkpoint": config.checkpoint, "revision": config.revision,
            "manifest_sha256": manifest["manifest_sha256"], "local_file_hashes_verified": True,
            "config_sha256": canonical_hash(config.model_dump()), "configuration": config.model_dump(exclude={"model_directory"}),
            "versions": runtime_versions(config),
            "cuda_runtime": torch.version.cuda, "gpu": torch.cuda.get_device_name(),
            "compute_capability": list(torch.cuda.get_device_capability()), "dtype": str(self.model.dtype),
            "attention": self.model.config._attn_implementation,
            "processor": type(self.processor.image_processor).__name__,
            "processor_size": self.processor.image_processor.size,
            "context_tokens": config.context_tokens, "batch_size": 1, "do_sample": False,
            "file_verification_seconds": round(verified_seconds, 3),
            "load_seconds_excluding_verification_and_imports": round(time.perf_counter() - loaded_start, 3),
            "startup_seconds_including_verification_and_imports": round(time.perf_counter() - started, 3),
            "gpu_total_mib": round(total / 2**20, 2), "gpu_free_before_load_mib": round(free_before / 2**20, 2),
            "load_peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 2),
            "load_peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 2),
            "cpu_offload": False, "quantization": quantization_label(config), "network_during_load": False,
            "four_bit_loaded": four_bit_loaded, "quantized_linear_modules": quantized_modules,
            "quantization_observed": quantization_observed,
            "parameter_devices": parameter_devices,
            "runtime_cache_root": str(cache_root),
            "model_quality_evaluated": False, "full_deployment_admission": False,
            "native_protocol": protocol,
        }

    def infer(self, image, prompt: str, max_tokens: int) -> dict:
        torch = self.torch
        started = time.perf_counter()
        torch.cuda.reset_peak_memory_stats()
        messages = build_messages(self.config.checkpoint, image, prompt)
        inputs = self.processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
        )
        input_tokens = inputs["input_ids"].shape[1]
        if input_tokens + max_tokens > self.config.context_tokens:
            raise InferenceError("context_budget_exceeded")
        grid = inputs.get("image_grid_thw")
        grid_value = grid.tolist() if grid is not None else None
        patch_size = self.processor.image_processor.patch_size
        processed_size = [grid_value[0][2] * patch_size, grid_value[0][1] * patch_size] if grid_value else None
        inputs = inputs.to("cuda:0")
        torch.cuda.synchronize()
        prepared = time.perf_counter()
        with torch.inference_mode():
            output = self.model.generate(
                **inputs, max_new_tokens=max_tokens, do_sample=False, max_time=60,
            )
        torch.cuda.synchronize()
        generated = time.perf_counter()
        completion = output[:, input_tokens:]
        text = self.processor.batch_decode(completion, skip_special_tokens=True,
                                           clean_up_tokenization_spaces=False)[0]
        self.calls += 1
        free_after, _ = torch.cuda.mem_get_info()
        return {
            "text": text, "input_tokens": input_tokens, "output_tokens": completion.shape[1],
            "metrics": {
                "call_index": self.calls, "first_inference": self.calls == 1,
                "image_size": list(image.size), "image_grid_thw": grid_value,
                "processed_image_size": processed_size,
                "preprocess_ms": round((prepared - started) * 1000, 3),
                "generate_ms": round((generated - prepared) * 1000, 3),
                "inference_total_ms": round((time.perf_counter() - started) * 1000, 3),
                "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 2),
                "peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 2),
                "gpu_free_after_mib": round(free_after / 2**20, 2),
                "timing_scope": "server_preprocess_generate_decode_excludes_http_queue",
                "generation_token_limit_reached": completion.shape[1] >= max_tokens,
            },
        }
