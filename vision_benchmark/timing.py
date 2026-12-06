"""Same-input latency and serial model switching; synthetic imagery, no native input."""

from __future__ import annotations

import json
import hashlib
import os
import queue
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .adapters import NATIVE_CLICK_INSTRUCTION, QWEN_POINT_PROMPT, parse_kv_point, parse_qwen_point, parse_uitars_point
from .admission import inline_png, synthetic_cases
from .config import canonical_hash
from .deployment import load_deployment
from .geometry import CoordinateError
from .protocols import KV, QWEN, UITARS, protocol_evidence


def worker_main(deployment: Path) -> int:
    """Owned subprocess. A fresh CUDA context for every model load, offline only."""
    from .inference import NativeEngine, DeploymentLoadError

    def emit(value):
        print(json.dumps(value, allow_nan=False), flush=True)

    config = load_deployment(deployment)
    try:
        engine = NativeEngine(config)
    except DeploymentLoadError as exc:
        emit({"event": "load_failed", "evidence": exc.evidence})
        return 2
    except Exception as exc:
        emit({"event": "load_failed", "error_type": type(exc).__name__})
        return 2
    case = synthetic_cases()[0]
    prompt = QWEN_POINT_PROMPT if config.checkpoint == QWEN else NATIVE_CLICK_INSTRUCTION
    input_hash = canonical_hash({"image_sha256": inline_png(case["image"])[1], "prompt": prompt,
                                 "max_new_tokens": config.max_new_tokens})
    emit({"event": "ready", "evidence": engine.evidence, "input_sha256": input_hash})
    for line in sys.stdin:
        try:
            command = json.loads(line)
            if command == {"op": "quit"}:
                return 0
            if command != {"op": "infer"}:
                raise ValueError("invalid_worker_command")
            result = engine.infer(case["image"], prompt, config.max_new_tokens)
            trial = {"event": "trial", "status": "format_failed", "input_sha256": input_hash,
                     "synthetic_response_text": result["text"], "metrics": result["metrics"],
                     "input_tokens": result["input_tokens"], "output_tokens": result["output_tokens"]}
            try:
                if config.checkpoint == KV:
                    point = parse_kv_point(result["text"], case["image"].size)
                elif config.checkpoint == UITARS:
                    point = parse_uitars_point(result["text"], case["image"].size,
                                              tuple(result["metrics"]["processed_image_size"]))
                else:
                    point = parse_qwen_point(result["text"], case["image"].size)
                trial["grounding"] = point
                if point["status"] == "point":
                    x, y = point["source_pixel"]
                    x0, y0, x1, y1 = case["region"]
                    trial["status"] = "ok" if x0 <= x <= x1 and y0 <= y <= y1 else "miss"
                else:
                    trial["status"] = "abstain"
            except (CoordinateError, KeyError, TypeError, ValueError):
                pass
            emit(trial)
        except Exception as exc:
            emit({"event": "trial", "status": "inference_failed", "error_type": type(exc).__name__,
                  "input_sha256": input_hash})
    return 0


class WorkerExitedError(ValueError):
    def __init__(self, returncode: int | None):
        super().__init__("owned_worker_exited")
        self.exit_details = {"returncode": returncode,
                             "exit_code_hex": f"0x{returncode & 0xffffffff:08X}" if returncode is not None else None}


class OwnedWorker:
    def __init__(self, deployment: Path, log: Path):
        self.lines = queue.Queue()
        self.stderr = log.open("x", encoding="utf-8")
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "vision_benchmark", "timing-worker", "--deployment", str(deployment)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr,
                text=True, encoding="utf-8", bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except BaseException:
            self.stderr.close()
            raise

        def read_lines():
            try:
                while True:
                    line = self.process.stdout.readline(1024 * 1024 + 1)
                    if not line:
                        break
                    if len(line) > 1024 * 1024:
                        self.lines.put({"event": "worker_protocol_error"})
                        break
                    try:
                        self.lines.put(json.loads(line))
                    except ValueError:
                        self.lines.put({"event": "worker_protocol_error"})
            finally:
                self.lines.put({"event": "worker_exited"})

        self.reader = threading.Thread(target=read_lines, daemon=True)
        self.reader.start()

    def receive(self, timeout: float) -> dict:
        try:
            result = self.lines.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError("owned_worker_timeout") from exc
        if isinstance(result, dict) and result.get("event") == "worker_exited":
            returncode = self.process.poll()
            if returncode is None:
                try:
                    returncode = self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            raise WorkerExitedError(returncode)
        if not isinstance(result, dict) or result.get("event") in {"worker_protocol_error", "worker_exited"}:
            raise ValueError("owned_worker_protocol_or_exit")
        return result

    def infer(self) -> dict:
        self.process.stdin.write('{"op":"infer"}\n')
        self.process.stdin.flush()
        return self.receive(65)

    def close(self):
        try:
            if self.process.poll() is None:
                try:
                    self.process.stdin.write('{"op":"quit"}\n')
                    self.process.stdin.flush()
                    self.process.wait(timeout=15)
                except (OSError, subprocess.TimeoutExpired):
                    if os.name == "nt":
                        subprocess.run(["taskkill.exe", "/PID", str(self.process.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW, check=False)
                    else:
                        self.process.kill()
                    self.process.wait(timeout=15)
        finally:
            for stream in (self.process.stdin, self.process.stdout):
                stream.close()
            self.reader.join(timeout=2)
            self.stderr.close()


class GpuSampler:
    """Observed whole-device usage, including unrelated desktop applications."""
    def __init__(self):
        self.samples = []
        self.started = time.perf_counter()
        self.process = None
        self.reader = None
        try:
            self.process = subprocess.Popen(
                ["nvidia-smi", "--id=0", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "--loop-ms=100"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except OSError:
            return

        def read_samples():
            for line in self.process.stdout:
                try:
                    used = int(line.strip())
                    if used >= 0:
                        self.samples.append([round(time.perf_counter() - self.started, 3), used])
                except ValueError:
                    continue

        self.reader = threading.Thread(target=read_samples, daemon=True)
        self.reader.start()

    def summary(self, start_index: int = 0) -> dict:
        samples = self.samples[start_index:]
        return {"status": "observed" if samples else "unavailable", "sample_count": len(samples),
                "observed_peak_used_mib": max((s[1] for s in samples), default=None),
                "nominal_interval_ms": 100,
                "scope": "whole_device_including_other_apps_sampled_peak_not_guaranteed_continuous_peak"}

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            self.reader.join(timeout=2)
            self.process.stdout.close()


def _write(path: Path, report: dict):
    temporary = path.with_suffix(path.suffix + ".partial")
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def measure_sequence(deployments: list[Path], output: Path, warm_repeats: int = 3,
                     worker_factory=OwnedWorker, sampler_factory=GpuSampler) -> dict:
    if not 1 <= warm_repeats <= 10 or not 1 <= len(deployments) <= 8:
        raise ValueError("invalid_timing_budget")
    if output.exists():
        raise ValueError("timing_report_exists")
    configs = [load_deployment(path) for path in deployments]
    for config in configs:
        protocol_evidence(config.checkpoint)
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1, "kind": "same_input_latency_and_serial_switch",
        "started_at_utc": datetime.now(timezone.utc).isoformat(), "status": "running", "runs": [],
        "warm_repeats": warm_repeats, "native_input_dispatches": 0, "formal_quality_evaluated": False,
        "scope": "owned_process_ipc_preprocess_generate_parse_no_http_or_desktop_execution",
        "cache_note": "new_process_cuda_context_each_load_os_and_disk_caches_not_flushed",
        "switch_scope": "previous_quit_and_process_exit_next_launch_hash_import_load_until_ready",
        "memory_scope": "torch_allocator_peaks_plus_100ms_sampled_whole_device_usage",
        "source_sha256": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                          for name in ("timing.py", "inference.py", "admission.py", "adapters.py", "protocols.py")},
        "debug_case": "center_green_TARGET_640x480",
    }
    sampler = sampler_factory()
    active = None
    finished = False
    try:
        for index, (path, config) in enumerate(zip(deployments, configs)):
            started = time.perf_counter()
            sample_start = len(sampler.samples)
            switched_from = report["runs"][-1]["checkpoint"] if active is not None else None
            if active is not None:
                active.close()
                active = None
            run = {"index": index, "checkpoint": config.checkpoint, "revision": config.revision,
                   "config_sha256": canonical_hash(config.model_dump()), "status": "load_failed", "trials": [],
                   "switched_from": switched_from, "planned_trials": warm_repeats + 1}
            report["runs"].append(run)
            _write(output, report)
            try:
                active = worker_factory(path, output.with_name(output.stem + f"-{index}-worker.stderr.log"))
                ready = active.receive(300)
                if ready.get("event") != "ready":
                    run["load_failure"] = ready
                    active.close()
                    active = None
                    continue
                evidence = ready["evidence"]
                if (evidence["checkpoint"] != config.checkpoint or evidence["revision"] != config.revision
                        or evidence["local_file_hashes_verified"] is not True
                        or evidence["configuration"] != config.model_dump(exclude={"model_directory"})
                        or evidence["native_protocol"] != protocol_evidence(config.checkpoint)):
                    raise ValueError("timing_worker_identity_mismatch")
                run["load_evidence"] = evidence
                run["load_or_switch_to_ready_seconds"] = round(time.perf_counter() - started, 3)
                run["input_sha256"] = ready["input_sha256"]
                run["status"] = "measured"
                for number in range(warm_repeats + 1):
                    request_start = time.perf_counter()
                    try:
                        trial = active.infer()
                        if trial.get("event") != "trial" or trial.get("input_sha256") != run["input_sha256"]:
                            raise ValueError("timing_trial_input_mismatch")
                    except KeyboardInterrupt:
                        run["status"] = "interrupted"
                        run["trials"].append({"status": "interrupted", "index": number,
                                              "phase": "first" if number == 0 else "warm",
                                              "client_ms": round((time.perf_counter() - request_start) * 1000, 3)})
                        raise
                    except (OSError, ValueError, TimeoutError) as exc:
                        trial = {"status": "timeout" if isinstance(exc, TimeoutError) else "worker_error",
                                 "error_type": type(exc).__name__}
                        if isinstance(exc, WorkerExitedError):
                            trial["worker_exit"] = exc.exit_details
                    trial |= {"phase": "first" if number == 0 else "warm", "index": number,
                              "client_ms": round((time.perf_counter() - request_start) * 1000, 3)}
                    run["trials"].append(trial)
                    if number == 0:
                        run["load_or_switch_to_first_trial_seconds"] = round(time.perf_counter() - started, 3)
                    _write(output, report)
                    if trial["status"] in {"timeout", "worker_error"}:
                        run["remaining_trials_not_run"] = warm_repeats - number
                        break  # Do not send another request to an unresponsive worker.
                run["status"] = "measured" if all(t["status"] == "ok" for t in run["trials"]) else "trial_failed"
            except KeyboardInterrupt:
                run["status"] = "interrupted"
                raise
            except (OSError, ValueError, TimeoutError, KeyError, TypeError) as exc:
                run["status"] = "load_or_control_failed"
                run["error_type"] = type(exc).__name__
                if isinstance(exc, WorkerExitedError):
                    run["worker_exit"] = exc.exit_details
                if active is not None:
                    active.close()
                    active = None
            finally:
                # Include load/control failures and interruptions in the planned
                # denominator even when no image request could return a result.
                warm = [trial for trial in run["trials"] if trial["phase"] == "warm"]
                times = [trial["client_ms"] for trial in warm if trial["status"] == "ok"]
                run["warm"] = {"planned_trials": warm_repeats, "attempted_trials": len(warm),
                               "successes": len(times), "failures_or_not_run": warm_repeats - len(times),
                               "median_success_ms": statistics.median(times) if times else None,
                               "max_success_ms": max(times) if times else None, "formal_p95": None}
                run["trials_without_result"] = warm_repeats + 1 - len(run["trials"])
                run["run_observed_seconds"] = round(time.perf_counter() - started, 3)
                run["system_gpu_memory"] = sampler.summary(sample_start)
                _write(output, report)
        finished = True
    finally:
        cleanup_error = None
        try:
            if active is not None:
                final_stop = time.perf_counter()
                active.close()
                report["final_process_exit_seconds"] = round(time.perf_counter() - final_stop, 3)
        except Exception as exc:
            cleanup_error = exc
            report["cleanup_error_type"] = type(exc).__name__
        finally:
            sampler.close()
        report["system_gpu_memory"] = sampler.summary()
        samples_path = output.with_name(output.stem + "-gpu-samples.json")
        _write(samples_path, {"kind": "nvidia_smi_memory_samples", "samples": sampler.samples,
                              "columns": ["elapsed_seconds", "whole_device_used_mib"],
                              "summary": report["system_gpu_memory"]})
        report["gpu_samples_file"] = samples_path.name
        report["status"] = ("measured" if all(run["status"] == "measured" for run in report["runs"])
                            else "failed") if finished else "interrupted"
        if cleanup_error is not None:
            report["status"] = "cleanup_failed"
        report["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
        _write(output, report)
        if cleanup_error is not None:
            raise cleanup_error
    return report
