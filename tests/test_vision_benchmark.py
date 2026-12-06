import asyncio
import contextlib
import io
import json
import math
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from core.desktop_control.models import ClientBounds
from vision_benchmark.__main__ import main
from vision_benchmark.config import BenchmarkConfig, ModelConfig, canonical_hash, load_config
from vision_benchmark.doctor import inventory
from vision_benchmark.fixtures import generate_fixtures, run_smoke
from vision_benchmark.geometry import CoordinateError, ImageTransform
from vision_benchmark.probe import probe_endpoint


ROOT = Path(__file__).resolve().parents[1]


def configured_model(endpoint="http://127.0.0.1:12345/v1", **updates):
    values = dict(checkpoint="Qwen/Qwen3-VL-4B-Instruct", revision="a" * 40,
                  endpoint=endpoint, served_model="test-model", quantization="bf16",
                  runtime="windows-native", backend="test-server", backend_version="test-1",
                  context_tokens=2048, max_output_tokens=32, preprocessing="test-only-64x64")
    return ModelConfig(**(values | updates))


class ConfigurationTests(unittest.TestCase):
    def test_sample_is_explicitly_not_ready(self):
        config = load_config(ROOT / "vision_benchmark/config.example.json")
        self.assertEqual(len(config.models), 4)
        self.assertIn("revision", config.models["qwen3-vl-4b"].missing_fields())

    def test_accepts_only_numeric_loopback_endpoints(self):
        for endpoint in ("http://127.0.0.1:123/v1", "http://[::1]:123/v1/"):
            with self.subTest(endpoint=endpoint):
                self.assertFalse(configured_model(endpoint).missing_fields())

    def test_rejects_remote_credentials_queries_and_redirect_style_paths(self):
        for endpoint in ("https://example.com/v1", "http://localhost:123/v1", "http://0.0.0.0:123/v1",
                         "http://192.168.1.1:123/v1", "http://user:secret@127.0.0.1:123/v1",
                         "http://127.0.0.1:123/v1?api_key=secret", "http://127.0.0.1:123/other",
                         "http://127.0.0.1/v1", "http://127.0.0.1:0/v1"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValidationError):
                configured_model(endpoint)

    def test_rejects_mutable_revision_unknown_fields_and_bad_budgets(self):
        for updates in ({"revision": "main"}, {"api_key": "secret"}, {"context_tokens": True},
                        {"max_output_tokens": 2048}, {"runtime": "auto"}):
            with self.subTest(updates=updates), self.assertRaises(ValidationError):
                configured_model(**updates)

    def test_doctor_inventory_is_never_admission(self):
        config = BenchmarkConfig(models={"m": configured_model()})
        with patch("vision_benchmark.doctor.shutil.which", return_value=None):
            report = inventory(config)
        self.assertTrue(report["models"]["m"]["configuration_ready"])
        self.assertEqual(report["deployment_gate"], "blocked")
        self.assertFalse(report["deployment_verified"])
        self.assertNotIn("endpoint", json.dumps(report))

    def test_doctor_gpu_parse_and_failure(self):
        config = BenchmarkConfig(models={"m": configured_model()})
        process = subprocess.CompletedProcess([], 0, "Test GPU, 16303, 13000, 610.88\n", "")
        with patch("vision_benchmark.doctor.shutil.which", return_value="nvidia-smi"), \
                patch("vision_benchmark.doctor.subprocess.run", return_value=process):
            self.assertEqual(inventory(config)["gpu"]["devices"][0]["total_mib"], 16303)
        with patch("vision_benchmark.doctor.shutil.which", return_value="nvidia-smi"), \
                patch("vision_benchmark.doctor.subprocess.run", side_effect=subprocess.TimeoutExpired("gpu", 10)):
            self.assertEqual(inventory(config)["gpu"]["status"], "inventory_failed")

    def test_import_does_not_load_production_config_or_dotenv(self):
        result = subprocess.run([sys.executable, "-c", "import sys; import vision_benchmark.__main__; "
                                 "import vision_benchmark.doctor; import vision_benchmark.probe; "
                                 "assert 'config' not in sys.modules; assert 'dotenv' not in sys.modules; "
                                 "assert 'core.desktop_control.input' not in sys.modules"],
                                cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.identity = ImageTransform((640, 480), (640, 480), (0, 0, 640, 480), (0, 0, 640, 480))

    def test_endpoints_match_existing_echo_physical_mapping(self):
        bounds = ClientBounds(left=-1920, top=-200, width=640, height=480)
        for point in ((0, 0), (1, 1), (0.5, 0.5), (0.1, 0.9)):
            mapped = self.identity.map_point(point, "normalized", (-1920, -200, 640, 480))
            self.assertEqual(mapped["screen"], list(bounds.normalized_to_screen(*point)))

    def test_crop_resize_and_letterbox_are_inverted(self):
        transform = ImageTransform((1000, 800), (500, 500), (100, 50, 900, 750), (50, 25, 450, 475))
        for point, expected in (((50, 25), [100, 50]), ((449, 474), [899, 749]), ((249.5, 249.5), [499.5, 399.5])):
            self.assertEqual(list(transform.to_source(point)), expected)

    def test_grid1000_is_an_explicit_space(self):
        self.assertEqual(self.identity.to_source((1000, 1000), "grid1000"), (639, 479))
        self.assertEqual(self.identity.to_source((500, 500), "grid1000"), (319.5, 239.5))

    def test_rejects_nan_infinite_bool_and_outside_points(self):
        for point in ((math.nan, 0), (0, math.inf), (True, 0), (-1, 5), (640, 1)):
            with self.subTest(point=point), self.assertRaises(CoordinateError):
                self.identity.to_source(point)
        with self.assertRaises(CoordinateError):
            self.identity.to_source((1.1, 0), "normalized")
        with self.assertRaises(CoordinateError):
            self.identity.to_source((1001, 0), "grid1000")

    def test_padding_is_not_clamped(self):
        transform = ImageTransform((640, 480), (640, 640), (0, 0, 640, 480), (0, 80, 640, 560))
        for point in ((320, 79.9), (320, 559.1)):
            with self.assertRaisesRegex(CoordinateError, "prediction_in_padding"):
                transform.to_source(point)

    def test_single_pixel_axes(self):
        transform = ImageTransform((1, 4), (1, 4), (0, 0, 1, 4), (0, 0, 1, 4))
        mapped = transform.map_point((0, 3), "pixels", (-5, 10, 1, 4))
        self.assertEqual(mapped["normalized"], [0, 1])
        self.assertEqual(mapped["screen"], [-5, 13])

    def test_rejects_stale_geometry_and_noninvertible_resize(self):
        with self.assertRaisesRegex(CoordinateError, "client_image_size_mismatch"):
            self.identity.map_point((1, 1), "pixels", (0, 0, 800, 600))
        with self.assertRaisesRegex(CoordinateError, "noninvertible_resize"):
            ImageTransform((640, 480), (1, 1), (0, 0, 640, 480), (0, 0, 1, 1))

    def test_invalid_rectangles_and_spaces(self):
        with self.assertRaises(CoordinateError):
            ImageTransform((640, 480), (640, 480), (0, 0, 641, 480), (0, 0, 640, 480))
        with self.assertRaises(CoordinateError):
            self.identity.to_source((1, 1), "guessed")


class FixtureTests(unittest.TestCase):
    def test_generation_smoke_and_deterministic_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            first, second = Path(temp) / "first", Path(temp) / "second"
            a, b = generate_fixtures(first), generate_fixtures(second)
            self.assertEqual(a["dataset_sha256"], b["dataset_sha256"])
            report = run_smoke(first)
            self.assertTrue(report["passed"])
            self.assertEqual(report["case_count"], 10)
            self.assertEqual(len(report["click_sequences"]), 2)
            self.assertEqual(report["native_input_dispatches"], 0)
            self.assertFalse(report["model_quality_evaluated"])
            self.assertEqual(report["model_calls"], 0)

    def test_never_overwrites_existing_fixture_directory(self):
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(FileExistsError):
            generate_fixtures(Path(temp))

    def test_image_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "dev"
            generate_fixtures(root)
            (root / "first-pixel.png").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "image_hash_mismatch"):
                run_smoke(root)

    def test_manifest_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "dev"
            generate_fixtures(root)
            manifest = json.loads((root / "manifest.json").read_text())
            manifest["cases"][0]["prediction"] = [10, 20]
            (root / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "manifest_hash_mismatch"):
                run_smoke(root)

    def test_path_escape_is_rejected_even_if_manifest_rehashed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "dev"
            generate_fixtures(root)
            manifest = json.loads((root / "manifest.json").read_text())
            manifest.pop("dataset_sha256")
            manifest["cases"][0]["image"] = "../outside.png"
            manifest["dataset_sha256"] = canonical_hash(manifest)
            (root / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "invalid_image_path"):
                run_smoke(root)


class ProbeTests(unittest.TestCase):
    @contextlib.contextmanager
    def server(self, mode="ok"):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                if mode == "timeout":
                    time.sleep(0.25)
                status = {"redirect": 302, "error": 500}.get(mode, 200)
                self.send_response(status)
                if mode == "redirect":
                    self.send_header("Location", "http://example.com/secret")
                self.end_headers()
                body = {"model": "wrong-model" if mode == "mismatch" else "test-model",
                        "choices": [{"message": {"content": "PRIVATE_RESPONSE_TEXT"}}]}
                data = b"PRIVATE_ERROR_BODY" if mode in {"malformed", "error"} else json.dumps(body).encode()
                if mode == "large":
                    data = b"x" * (1024 * 1024 + 1)
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_probe_sends_synthetic_image_and_retains_no_response_text(self):
        with self.server() as (endpoint, requests), \
                patch.dict("os.environ", {"HTTP_PROXY": "http://127.0.0.1:1", "ALL_PROXY": "http://127.0.0.1:1"}):
            config = BenchmarkConfig(models={"m": configured_model(endpoint)})
            report = asyncio.run(probe_endpoint(config, "m"))
        self.assertEqual(report["status"], "connected")
        self.assertEqual(len(requests), 1)
        self.assertTrue(requests[0]["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertNotIn(endpoint, json.dumps(report))
        self.assertFalse(report["model_revision_verified"])
        self.assertFalse(report["model_quality_evaluated"])

    def test_probe_handles_http_errors_redirects_malformed_and_model_mismatch(self):
        for mode, expected in (("redirect", "http_error"), ("error", "http_error"),
                               ("malformed", "invalid_response"), ("mismatch", "model_name_mismatch"),
                               ("large", "invalid_response")):
            with self.subTest(mode=mode), self.server(mode) as (endpoint, requests):
                report = asyncio.run(probe_endpoint(BenchmarkConfig(models={"m": configured_model(endpoint)}), "m"))
                self.assertEqual(report["status"], expected)
                self.assertEqual(len(requests), 1)
                self.assertNotIn("PRIVATE", json.dumps(report))

    def test_overall_timeout(self):
        with self.server("timeout") as (endpoint, _):
            report = asyncio.run(probe_endpoint(BenchmarkConfig(timeout_seconds=0.05,
                                               models={"m": configured_model(endpoint)}), "m"))
        self.assertEqual(report["status"], "timeout")

    def test_incomplete_and_unknown_model_never_contact_network(self):
        config = BenchmarkConfig(models={"m": ModelConfig(checkpoint="Qwen/Qwen3-VL-4B-Instruct")})
        with patch("vision_benchmark.probe.httpx.AsyncClient", side_effect=AssertionError("must not contact")):
            self.assertEqual(asyncio.run(probe_endpoint(config, "m"))["model_calls"], 0)
            self.assertEqual(asyncio.run(probe_endpoint(config, "unknown"))["status"], "unknown_model")


class CliTests(unittest.TestCase):
    def test_documented_commands_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(temp)
            self.assertEqual(main(["doctor", "--config", str(ROOT / "vision_benchmark/config.example.json"),
                                   "--output", str(root / "doctor.json")]), 0)
            self.assertEqual(json.loads((root / "doctor.json").read_text())["deployment_gate"], "blocked")
            self.assertEqual(main(["fixtures", "--output", str(root / "dev")]), 0)
            self.assertEqual(main(["smoke", "--dataset", str(root / "dev"), "--output", str(root / "smoke.json")]), 0)
            self.assertEqual(main(["probe", "--config", str(ROOT / "vision_benchmark/config.example.json"),
                                   "--model", "qwen3-vl-4b", "--output", str(root / "probe.json")]), 1)

    def test_invalid_secret_config_does_not_leak_in_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "config.json"
            config.write_text(json.dumps({"models": {"m": {"checkpoint": "PRIVATE_SECRET"}}}))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["doctor", "--config", str(config), "--output", str(root / "doctor.json")])
            self.assertEqual(code, 2)
            self.assertNotIn("PRIVATE_SECRET", err.getvalue())
            self.assertFalse((root / "doctor.json").exists())


if __name__ == "__main__":
    unittest.main()
