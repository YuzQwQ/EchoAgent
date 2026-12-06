import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pydantic import ValidationError

from vision_benchmark.deployment import DeploymentConfig, load_deployment
from vision_benchmark.inference import quantization_options, quantization_label, runtime_versions, InferenceError


ROOT = Path(__file__).resolve().parents[1]


class QuantizationTests(unittest.TestCase):
    def test_baseline_remains_unquantized_and_does_not_load_optional_dependency(self):
        for name in ('qwen', 'kv', 'uitars'):
            config = load_deployment(ROOT / f'vision_benchmark/deployment.{name}.example.json')
            factory = Mock()
            with patch('vision_benchmark.inference.importlib.metadata.version', side_effect=AssertionError):
                self.assertEqual(quantization_options(config, object(), factory), {})
            factory.assert_not_called()
            self.assertEqual(quantization_label(config), 'none-bfloat16')

    def test_nf4_is_separate_identity_reusing_same_verified_checkpoint(self):
        base = load_deployment(ROOT / 'vision_benchmark/deployment.uitars.example.json')
        nf4 = load_deployment(ROOT / 'vision_benchmark/deployment.uitars-nf4.example.json')
        self.assertEqual((base.checkpoint, base.revision, base.model_directory),
                         (nf4.checkpoint, nf4.revision, nf4.model_directory))
        self.assertNotEqual(base.served_model, nf4.served_model)
        self.assertEqual(nf4.quantization, 'bnb-nf4')

    def test_nf4_options_are_pinned_and_do_not_enable_cpu_offload(self):
        config = load_deployment(ROOT / 'vision_benchmark/deployment.uitars-nf4.example.json')
        factory = Mock(return_value='explicit-quantizer')
        with patch('vision_benchmark.inference.importlib.metadata.version', return_value='0.50.2'):
            result = quantization_options(config, types.SimpleNamespace(bfloat16='bf16-test'), factory)
        self.assertEqual(result, {'quantization_config': 'explicit-quantizer'})
        factory.assert_called_once_with(load_in_4bit=True, bnb_4bit_quant_type='nf4',
                                        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype='bf16-test')

    def test_unpinned_quantizer_version_is_rejected(self):
        config = load_deployment(ROOT / 'vision_benchmark/deployment.uitars-nf4.example.json')
        with patch('vision_benchmark.inference.importlib.metadata.version', return_value='other'):
            with self.assertRaisesRegex(InferenceError, 'quantizer_version_mismatch'):
                quantization_options(config, object(), Mock())

    def test_unknown_quantization_mode_is_rejected_before_loading(self):
        config = load_deployment(ROOT / 'vision_benchmark/deployment.uitars.example.json').model_dump()
        config['quantization'] = 'automatic-fallback'
        with self.assertRaises(ValidationError):
            DeploymentConfig.model_validate(config)

    def test_missing_optional_dependency_does_not_hide_load_failure_evidence(self):
        import importlib.metadata
        config = load_deployment(ROOT / 'vision_benchmark/deployment.uitars-nf4.example.json')

        def version(name):
            if name == 'bitsandbytes':
                raise importlib.metadata.PackageNotFoundError(name)
            return 'test-version'

        with patch('vision_benchmark.inference.importlib.metadata.version', side_effect=version):
            self.assertEqual(runtime_versions(config)['bitsandbytes'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
