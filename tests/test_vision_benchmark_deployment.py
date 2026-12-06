import base64
import asyncio
import contextlib
import hashlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image

from vision_benchmark.adapters import parse_qwen_point
from vision_benchmark.admission import run_admission
from vision_benchmark.config import canonical_hash
from vision_benchmark.deployment import (
    DeploymentConfig, _download_file, _download_ranges, load_deployment, verify_model,
)
from vision_benchmark.geometry import CoordinateError
from vision_benchmark.server import decode_request, make_server
from vision_benchmark.protocols import protocol_evidence


ROOT = Path(__file__).resolve().parents[1]


def config(root="unused"):
    return DeploymentConfig(checkpoint="Qwen/Qwen3-VL-4B-Instruct", revision="a" * 40,
                            model_directory=str(root), served_model="test-model")


def payload():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), "red").save(buffer, format="PNG")
    url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    return {"model": "test-model", "max_tokens": 32, "messages": [{"role": "user", "content": [
        {"type": "text", "text": "describe"}, {"type": "image_url", "image_url": {"url": url}}]}]}


class DownloadTests(unittest.TestCase):
    def test_range_requests_use_independent_clients_and_close_them(self):
        data = b'0123456789abcdefghij'
        created = []
        with tempfile.TemporaryDirectory() as temp:
            partial = Path(temp) / 'weights.partial'
            partial.write_bytes(data[:4])

            def handler(request):
                bounds = request.headers['Range'].removeprefix('bytes=')
                start, end = map(int, bounds.split('-'))
                return httpx.Response(206, headers={'content-range': f'bytes {start}-{end}/20'},
                                      content=data[start:end + 1])

            def factory():
                client = httpx.Client(transport=httpx.MockTransport(handler))
                created.append(client)
                return client

            def shared_pool_must_not_be_used(_):
                raise AssertionError('range request reused the shared metadata pool')

            with httpx.Client(transport=httpx.MockTransport(shared_pool_must_not_be_used)) as shared:
                _download_ranges(shared, 'https://test/model', partial, 4, 20,
                                 chunk_size=8, client_factory=factory)
            self.assertEqual(partial.read_bytes(), data)
            self.assertEqual(len(created), 2)
            self.assertTrue(all(client.is_closed for client in created))

    def test_smaller_ranges_reuse_existing_large_piece_prefix(self):
        data = b'0123456789abcdefghij'
        with tempfile.TemporaryDirectory() as temp:
            partial = Path(temp) / 'weights.partial'
            partial.write_bytes(data[:4])
            legacy = partial.with_name('weights.partial.range-4-19')
            legacy.write_bytes(data[4:15])
            calls = []

            def handler(request):
                calls.append(request.headers['Range'])
                return httpx.Response(206, headers={'content-range': 'bytes 15-19/20'}, content=data[15:])

            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                _download_ranges(client, 'https://test/model', partial, 4, 20, chunk_size=8)
            self.assertEqual(calls, ['bytes=15-19'])
            self.assertEqual(partial.read_bytes(), data)
            self.assertEqual(legacy.read_bytes(), data[4:15])

    def test_resume_prefix_and_reject_bad_range(self):
        data = b"abcdefghij"
        for bad in (False, True):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / "model.safetensors"
                target.with_suffix(".safetensors.partial").write_bytes(data[:4])

                def handler(request):
                    self.assertEqual(request.headers["Range"], "bytes=4-")
                    return httpx.Response(206, headers={"content-range": "bytes 0-9/10" if bad else "bytes 4-9/10"},
                                          content=data[4:])

                with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                    if bad:
                        with self.assertRaisesRegex(ValueError, "invalid_resume_range"):
                            _download_file(client, "https://test/model", target, len(data))
                    else:
                        _download_file(client, "https://test/model", target, len(data))
                        self.assertEqual(target.read_bytes(), data)

    def test_range_workers_preserve_prefix_and_resume_piece(self):
        data = b"0123456789abcdefghij"
        with tempfile.TemporaryDirectory() as temp:
            partial = Path(temp) / "weights.partial"
            partial.write_bytes(data[:4])
            partial.with_name("weights.partial.range-4-19").write_bytes(data[4:7])

            def handler(request):
                self.assertEqual(request.headers["Range"], "bytes=7-19")
                return httpx.Response(206, headers={"content-range": "bytes 7-19/20"}, content=data[7:])

            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                _download_ranges(client, "https://test/model", partial, 4, len(data))
            self.assertEqual(partial.read_bytes(), data)

    def test_range_workers_reject_ignored_range(self):
        with tempfile.TemporaryDirectory() as temp:
            partial = Path(temp) / "weights.partial"
            partial.write_bytes(b"ab")
            with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"abcdef"))) as client:
                with self.assertRaisesRegex(ValueError, "server_range_mismatch"):
                    _download_ranges(client, "https://test/model", partial, 2, 6)
            self.assertEqual(partial.read_bytes(), b"ab")

    def test_download_example_uses_user_model_directory(self):
        deployment = load_deployment(ROOT / "vision_benchmark/deployment.qwen.example.json")
        self.assertEqual(deployment.model_directory, "D:/develop/model/Qwen3-VL-4B-Instruct")


class ManifestTests(unittest.TestCase):
    def create_model(self, root):
        file = root / "model.safetensors"
        file.write_bytes(b"synthetic-weights")
        sha = hashlib.sha256(file.read_bytes()).hexdigest()
        manifest = {"schema_version": 1, "checkpoint": config().checkpoint, "revision": "a" * 40,
                    "files": [{"name": file.name, "size": file.stat().st_size,
                               "sha256": sha, "hub_lfs_sha256": sha, "hub_blob_id": "unused"}]}
        manifest["manifest_sha256"] = canonical_hash(manifest)
        (root / "echo-model-manifest.json").write_text(json.dumps(manifest))

    def test_identity_hash_and_extra_file_are_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_model(root)
            self.assertEqual(verify_model(config(root))["revision"], "a" * 40)
            with self.assertRaisesRegex(ValueError, "model_identity_mismatch"):
                verify_model(config(root).model_copy(update={"revision": "b" * 40}))
            (root / "config.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "undeclared_or_missing_model_files"):
                verify_model(config(root))

    def test_modified_weight_is_rejected_before_loader(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_model(root)
            (root / "model.safetensors").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "local_model_hash_mismatch"):
                verify_model(config(root))


class QwenAdapterTests(unittest.TestCase):
    def test_official_extent_protocol_is_not_endpoint_interpolation(self):
        result = parse_qwen_point('[{"point_2d":[500,500],"label":"TARGET"}]', (640, 480))
        self.assertEqual(result["source_pixel"], [320, 240])
        self.assertAlmostEqual(result["normalized"][0], 320 / 639)

    def test_fenced_json_and_abstention(self):
        self.assertEqual(parse_qwen_point('```json\n{"point_2d":[0,0]}\n```', (640, 480))["source_pixel"], [0, 0])
        self.assertEqual(parse_qwen_point("[]", (640, 480))["status"], "abstain")

    def test_ambiguous_nonfinite_and_edge_outside_are_rejected(self):
        for text in ('{"point_2d":[1000,500]}', '{"point_2d":[NaN,500]}', '{"point_2d":[true,500]}',
                     '{"point_2d":[-1,500]}', '[{"point_2d":[1,2]},{"point_2d":[2,3]}]', 'not json'):
            with self.subTest(text=text), self.assertRaises(CoordinateError):
                parse_qwen_point(text, (640, 480))


class ServerTests(unittest.TestCase):
    def test_decode_rejects_remote_images_extra_fields_and_token_budget(self):
        request = payload()
        _, image, prompt = decode_request(request, config())
        self.assertEqual(image.size, (64, 64))
        self.assertEqual(prompt, "describe")
        request["messages"][0]["content"][1]["image_url"]["url"] = "https://example.com/real.png"
        with self.assertRaisesRegex(ValueError, "inline_png_only"):
            decode_request(request, config())
        with self.assertRaises(ValueError):
            decode_request(payload() | {"max_tokens": 200}, config())
        with self.assertRaises(ValueError):
            decode_request(payload() | {"api_key": "secret"}, config())

    def test_loopback_server_roundtrip_and_origin_denial(self):
        class Engine:
            evidence = {"kind": "fake-test-only"}

            def infer(self, image, prompt, max_tokens):
                return {"text": "red rectangle", "input_tokens": 1, "output_tokens": 2, "metrics": {}}

        server = make_server(config(), Engine(), port=0)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
                self.assertEqual(client.get("/health").json()["status"], "ready")
                response = client.post("/v1/chat/completions", json=payload())
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["choices"][0]["message"]["content"], "red rectangle")
                self.assertEqual(client.post("/v1/chat/completions", json=payload(),
                                             headers={"Origin": "https://example.com"}).status_code, 403)
                self.assertEqual(client.post("/v1/chat/completions", json=payload() | {"max_tokens": 200}).status_code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


class AdmissionTests(unittest.TestCase):
    def run_fake(self, mode="ok"):
        deployment = config()
        calls = []
        client_class = httpx.AsyncClient

        async def handler(request):
            calls.append(request.url.path)
            if request.url.path == "/health":
                evidence = {"checkpoint": deployment.checkpoint,
                            "revision": "b" * 40 if mode == "identity" else deployment.revision,
                            "configuration": deployment.model_dump(exclude={"model_directory"}),
                            "native_protocol": protocol_evidence(deployment.checkpoint),
                            "local_file_hashes_verified": True}
                return httpx.Response(200, json={"status": "ready", "model": deployment.served_model, "evidence": evidence})
            if mode == "timeout":
                raise httpx.ReadTimeout("private transport message")
            body = json.loads(request.content)
            parts = body["messages"][0]["content"]
            raw = base64.b64decode(parts[1]["image_url"]["url"].split(",", 1)[1])
            image = Image.open(io.BytesIO(raw)).convert("RGB")
            if image.size == (256, 256):
                text = "A red square."
            elif mode == "format":
                text = "No coordinate JSON"
            else:
                green = Image.new("1", image.size)
                green.putdata([pixel == (0, 204, 102) for pixel in image.get_flattened_data()])
                x0, y0, x1, y1 = green.getbbox()
                text = json.dumps([{"point_2d": [(x0 + x1) / 2 / 640 * 1000, (y0 + y1) / 2 / 480 * 1000]}])
            return httpx.Response(200, json={"model": deployment.served_model,
                                            "choices": [{"message": {"content": text}}],
                                            "echo_benchmark": {"first_inference": False}})

        def factory(**kwargs):
            return client_class(transport=httpx.MockTransport(handler), **kwargs)

        with patch("vision_benchmark.admission.httpx.AsyncClient", side_effect=factory):
            report = asyncio.run(run_admission(deployment, 8397, repeats=1))
        return report, calls

    def test_admission_scores_only_synthetic_debug_cases(self):
        report, calls = self.run_fake()
        self.assertEqual(report["status"], "debug_passed")
        self.assertEqual(report["debug_grounding_hits"], 3)
        self.assertEqual(len(calls), 5)
        self.assertEqual(report["warm_success_timing"]["sample_count"], 3)
        self.assertFalse(report["formal_model_quality_evaluated"])
        self.assertFalse(report["full_deployment_admission"])
        self.assertEqual(report["native_input_dispatches"], 0)

    def test_identity_mismatch_stops_before_image_request(self):
        report, calls = self.run_fake("identity")
        self.assertEqual(report["status"], "identity_or_health_failed")
        self.assertEqual(calls, ["/health"])
        self.assertEqual(report["trials"], [])

    def test_timeouts_and_format_failures_remain_in_denominator(self):
        report, _ = self.run_fake("timeout")
        self.assertEqual(report["status"], "debug_failed")
        self.assertEqual(report["failure_count"], 4)
        self.assertEqual(report["debug_grounding_trials"], 3)
        self.assertNotIn("private transport message", json.dumps(report))
        report, _ = self.run_fake("format")
        self.assertEqual(report["failure_count"], 3)
        self.assertEqual(report["debug_grounding_hits"], 0)
        self.assertEqual(report["warm_success_timing"]["sample_count"], 0)

    def test_model_and_repetition_limits_are_explicit(self):
        with self.assertRaises(ValueError):
            asyncio.run(run_admission(config(), 8397, repeats=0))
        with self.assertRaisesRegex(ValueError, "native_adapter_required"):
            asyncio.run(run_admission(config().model_copy(update={"checkpoint": "Other/Model"}), 8397))


if __name__ == "__main__":
    unittest.main()
