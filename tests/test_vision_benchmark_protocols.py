import asyncio
import base64
import io
import json
import hashlib
import contextlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image

from vision_benchmark.adapters import parse_kv_point, parse_uitars_point, parse_qwen_point
from vision_benchmark.admission import run_admission
from vision_benchmark.deployment import DeploymentConfig
from vision_benchmark.deployment import download_model, verify_model
from vision_benchmark.__main__ import main
from vision_benchmark.inference import DeploymentLoadError
from vision_benchmark.server import serve
from vision_benchmark.geometry import CoordinateError
from vision_benchmark.protocols import QWEN, KV, UITARS, build_messages, protocol_evidence


def kv_text(point):
    return '<tool_call>\n' + json.dumps({"name": "computer_use", "arguments": {
        "action": "left_click", "coordinate": point}}) + '\n</tool_call>'


class NativeProtocolTests(unittest.TestCase):
    def test_kv_rounding_differs_from_qwen_floor_and_endpoint_mapping(self):
        result = parse_kv_point(kv_text([501, 501]), (640, 480))
        self.assertEqual(result["source_pixel"], [321, 240])
        self.assertAlmostEqual(result["normalized"][0], 321 / 639)
        self.assertEqual(parse_qwen_point('{"point_2d":[501,501]}', (640, 480))["source_pixel"], [320, 240])
        # Python round() has ties-to-even, matching the pinned official parser.
        self.assertEqual(parse_kv_point(kv_text([125, 375]), (4, 4))["source_pixel"], [0, 2])

    def test_kv_rejects_wrong_tool_actions_ambiguity_nonfinite_and_rounded_edge(self):
        for text in (kv_text([999.9, 500]), kv_text([float('nan'), 1]), kv_text([True, 1]),
                     kv_text([-1, 1]), kv_text([1000, 1]), kv_text([1, 1]) * 2,
                     kv_text([1, 1]).replace('left_click', 'type'),
                     kv_text([1, 1]).replace('computer_use', 'execute'), 'not json'):
            with self.subTest(text=text), self.assertRaises(CoordinateError):
                parse_kv_point(text, (640, 480))
        duplicate = '<tool_call>{"name":"computer_use","arguments":{"action":"type","action":"left_click","coordinate":[1,1]}}</tool_call>'
        with self.assertRaises(CoordinateError):
            parse_kv_point(duplicate, (640, 480))

    def test_kv_refusal_is_not_a_point(self):
        text = '<tool_call>{"name":"computer_use","arguments":{"action":"refusal"}}</tool_call>'
        self.assertEqual(parse_kv_point(text, (640, 480))["status"], "abstain")

    def test_uitars_uses_measured_processed_size_instead_of_grid1000(self):
        text = "Thought: Click TARGET.\nAction: click(start_box='(322,238)')"
        result = parse_uitars_point(text, (640, 480), (644, 476))
        self.assertEqual(result["source_pixel"], [320, 240])
        self.assertAlmostEqual(result["normalized"][1], 240 / 479)
        boxed = text.replace('(322,238)', '<|box_start|>(322,238)<|box_end|>')
        self.assertEqual(parse_uitars_point(boxed, (640, 480), (644, 476))["source_pixel"], [320, 240])

    def test_uitars_rejects_executable_multiple_unsupported_and_invalid_coordinates(self):
        for action in ("click(start_box='(644,238)')", "click(start_box='(-1,238)')",
                       "click(start_box='(NaN,238)')", "click(start_box='(1e999,238)')",
                       "click(start_box='(1,2)'); type(content='x')", "type(content='x')",
                       "click(start_box='<|box_start|>(1,2)')", "click(start_box='(1,2)<|box_end|>')",
                       "__import__('os').system('anything')", "click(start_box=(1,2))",
                       "click(start_box='(1,2)')\nAction: click(start_box='(2,3)')"):
            with self.subTest(action=action), self.assertRaises(CoordinateError):
                parse_uitars_point('Thought: plan\nAction: ' + action, (640, 480), (644, 476))
        with self.assertRaises(CoordinateError):
            parse_uitars_point("Action: click(start_box='(1,2)')", (640, 480), (0, 476))

    def test_official_message_order_and_protocol_fingerprint(self):
        image = object()
        kv = build_messages(KV, image, 'Click TARGET.')
        self.assertEqual([m['role'] for m in kv], ['system', 'user'])
        self.assertEqual(kv[1]['content'][0]['image'], image)
        self.assertIn('<tool_call>', kv[0]['content'][0]['text'])
        ui = build_messages(UITARS, image, 'Click TARGET.')
        self.assertEqual([m['role'] for m in ui], ['user', 'user'])
        self.assertTrue(ui[0]['content'][0]['text'].endswith('Click TARGET.'))
        self.assertIn('start_box=', ui[0]['content'][0]['text'])
        self.assertEqual(ui[1]['content'], [{'type': 'image', 'image': image}])
        for checkpoint in (KV, UITARS, QWEN):
            evidence = protocol_evidence(checkpoint)
            self.assertEqual(len(evidence['sha256']), 64)
            self.assertFalse(evidence['action_dispatch_enabled'])


class NativeAdmissionTests(unittest.TestCase):
    def run_fake(self, checkpoint, mode='ok'):
        config = DeploymentConfig(checkpoint=checkpoint, revision='a' * 40,
                                  model_directory='unused', served_model='test')
        client_class = httpx.AsyncClient
        image_requests = []

        async def handler(request):
            if request.url.path == '/health':
                evidence = {'checkpoint': checkpoint, 'revision': config.revision,
                            'configuration': config.model_dump(exclude={'model_directory'}),
                            'native_protocol': protocol_evidence(checkpoint), 'local_file_hashes_verified': True}
                if mode == 'protocol_mismatch':
                    evidence['native_protocol'] = protocol_evidence(QWEN)
                return httpx.Response(200, json={'status': 'ready', 'model': 'test', 'evidence': evidence})
            body = json.loads(request.content)
            image_requests.append(body)
            if mode == 'inference_oom':
                return httpx.Response(503, json={'error': 'inference_failed', 'error_type': 'OutOfMemoryError',
                                                 'private_message': 'do not persist this'})
            parts = body['messages'][0]['content']
            self.assertEqual(parts[0]['text'], 'Click the center of the green TARGET button.')
            raw = base64.b64decode(parts[1]['image_url']['url'].split(',', 1)[1])
            image = Image.open(io.BytesIO(raw)).convert('RGB')
            green = Image.new('1', image.size)
            green.putdata([pixel == (0, 204, 102) for pixel in image.get_flattened_data()])
            x0, y0, x1, y1 = green.getbbox()
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if checkpoint == KV:
                text = kv_text([cx / 640 * 1000, cy / 480 * 1000])
            else:
                text = f"Thought: Click TARGET.\nAction: click(start_box='({round(cx / 640 * 644)},{round(cy / 480 * 476)})')"
            metrics = {} if mode == 'missing_size' else {'processed_image_size': [644, 476]}
            return httpx.Response(200, json={'model': 'test', 'choices': [{'message': {'content': text}}],
                                            'echo_benchmark': metrics})

        def factory(**kwargs):
            return client_class(transport=httpx.MockTransport(handler), **kwargs)

        with patch('vision_benchmark.admission.httpx.AsyncClient', side_effect=factory):
            report = asyncio.run(run_admission(config, 8397, repeats=1))
        return report, image_requests

    def test_grounding_only_skips_description_and_excludes_first_request_from_warm(self):
        for checkpoint in (KV, UITARS):
            with self.subTest(checkpoint=checkpoint):
                report, requests = self.run_fake(checkpoint)
                self.assertEqual(len(requests), 3)
                self.assertEqual(report['debug_grounding_hits'], 3)
                self.assertEqual(report['debug_grounding_trials'], 3)
                self.assertEqual(report['warm_success_timing']['sample_count'], 2)
                self.assertEqual(report['status'], 'debug_passed')
                self.assertEqual(report['native_input_dispatches'], 0)
                self.assertFalse(report['formal_model_quality_evaluated'])

    def test_ui_missing_measured_size_is_failure_not_guessed(self):
        report, _ = self.run_fake(UITARS, 'missing_size')
        self.assertEqual(report['failure_count'], 3)
        self.assertEqual(report['debug_grounding_trials'], 3)
        self.assertEqual(report['debug_grounding_hits'], 0)

    def test_protocol_mismatch_stops_before_image(self):
        report, requests = self.run_fake(KV, 'protocol_mismatch')
        self.assertEqual(report['status'], 'identity_or_health_failed')
        self.assertEqual(requests, [])

    def test_inference_oom_is_separate_from_format_failure_and_kept_in_denominator(self):
        report, requests = self.run_fake(UITARS, 'inference_oom')
        self.assertEqual(len(requests), 3)
        self.assertEqual(report['failure_count'], 3)
        self.assertEqual(report['debug_grounding_trials'], 3)
        self.assertTrue(all(t['status'] == 'inference_oom' for t in report['trials']))
        self.assertFalse(report['image_request_succeeded'])
        self.assertEqual(report['warm_success_timing']['failure_count'], 2)
        self.assertNotIn('private_message', json.dumps(report))

    def test_image_response_is_successful_connectivity_even_when_coordinate_parse_fails(self):
        report, _ = self.run_fake(UITARS, 'missing_size')
        self.assertTrue(report['image_request_succeeded'])
        self.assertEqual(report['debug_grounding_hits'], 0)
        self.assertEqual(report['status'], 'debug_failed')


class DeploymentEvidenceTests(unittest.TestCase):
    def test_xet_still_pins_revision_disables_tokens_and_checks_source_hash(self):
        data = b'synthetic-safe-weights'
        sha = hashlib.sha256(data).hexdigest()
        for tampered in (False, True):
            with self.subTest(tampered=tampered), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / 'model'
                config = DeploymentConfig(checkpoint=KV, revision='a' * 40,
                                          model_directory=str(root), served_model='test')
                metadata = {'sha': config.revision, 'siblings': [
                    {'rfilename': 'model.safetensors', 'size': len(data), 'blobId': 'unused',
                     'lfs': {'sha256': sha}},
                    {'rfilename': 'untrusted.py', 'size': 10},
                ]}
                calls = []

                def fake_download(**kwargs):
                    calls.append(kwargs)
                    root.joinpath('model.safetensors').write_bytes(b'X' * len(data) if tampered else data)

                hub = types.ModuleType('huggingface_hub')
                hub.hf_hub_download = fake_download
                client_class = httpx.Client

                def client_factory(**kwargs):
                    return client_class(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=metadata)), **kwargs)

                # Optional SDKs are not required in Echo's production test environment.
                with patch.dict(sys.modules, {'huggingface_hub': hub, 'hf_xet': types.ModuleType('hf_xet')}), \
                        patch.dict('os.environ'), patch('vision_benchmark.deployment.httpx.Client', side_effect=client_factory):
                    if tampered:
                        with self.assertRaisesRegex(ValueError, 'hub_weight_hash_mismatch'):
                            download_model(config, 'hf-xet')
                        self.assertFalse((root / 'echo-model-manifest.json').exists())
                    else:
                        report = download_model(config, 'hf-xet')
                        self.assertEqual(report['transport'], 'hf-xet')
                        self.assertEqual(verify_model(config)['revision'], config.revision)
                self.assertEqual(calls, [{'repo_id': KV, 'revision': 'a' * 40, 'filename': 'model.safetensors',
                                         'local_dir': str(root.resolve()), 'token': False}])

    def test_cli_download_transport_is_explicit(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'download.json'
            with patch('vision_benchmark.deployment.download_model', return_value={'kind': 'fake-test'}) as download, \
                    contextlib.redirect_stdout(io.StringIO()):
                code = main(['download', '--deployment', str(Path(__file__).resolve().parents[1] /
                              'vision_benchmark/deployment.kv.example.json'), '--transport', 'hf-xet', '--output', str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(download.call_args.args[1], 'hf-xet')

    def test_typed_load_failure_is_persisted_before_server_binding(self):
        config = DeploymentConfig(checkpoint=UITARS, revision='a' * 40,
                                  model_directory='unused', served_model='test')
        evidence = {'kind': 'native_model_load_failure', 'status': 'load_failed',
                    'cuda_out_of_memory': True, 'error_type': 'OutOfMemoryError'}
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'failure.json'
            with patch('vision_benchmark.inference.NativeEngine', side_effect=DeploymentLoadError(evidence)), \
                    patch('vision_benchmark.server.make_server') as bind:
                with self.assertRaises(DeploymentLoadError):
                    serve(config, 8397, output)
            self.assertEqual(json.loads(output.read_text()), evidence)
            bind.assert_not_called()


if __name__ == '__main__':
    unittest.main()
