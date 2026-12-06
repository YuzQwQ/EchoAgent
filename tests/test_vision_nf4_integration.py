"""Explicit optional CUDA kernel check. No model download or desktop input."""

import os
import unittest


@unittest.skipUnless(os.environ.get('ECHO_VISION_NF4_TEST') == '1', 'requires isolated optional NF4 runtime')
class NF4KernelIntegrationTests(unittest.TestCase):
    def test_pinned_nf4_bfloat16_cuda_linear_is_finite_and_quantized(self):
        os.environ['TORCH_HOME'] = 'D:/develop/model/echo-vision/cache/torch'
        os.environ['CUDA_CACHE_PATH'] = 'D:/develop/model/echo-vision/cache/cuda'
        os.environ['HF_HOME'] = 'D:/develop/model/echo-vision/cache/huggingface'
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        import importlib.metadata
        import torch
        from bitsandbytes.nn import Linear4bit

        self.assertEqual(importlib.metadata.version('bitsandbytes'), '0.50.2')
        self.assertTrue(torch.cuda.is_available())
        torch.manual_seed(0)
        layer = Linear4bit(64, 64, bias=False, compute_dtype=torch.bfloat16,
                          compress_statistics=True, quant_type='nf4')
        source_weights = layer.weight.detach().float().clone().cuda()
        layer = layer.cuda().eval()
        inputs = torch.randn(2, 64, device='cuda', dtype=torch.bfloat16)
        with torch.inference_mode():
            output = layer(inputs)
            reference = inputs.float() @ source_weights.t()
        torch.cuda.synchronize()
        self.assertEqual(tuple(output.shape), (2, 64))
        self.assertTrue(torch.isfinite(output).all().item())
        self.assertEqual(layer.weight.dtype, torch.uint8)
        self.assertIsNotNone(layer.weight.quant_state)
        self.assertTrue(layer.weight.quant_state.nested)
        relative_error = ((output.float() - reference).square().mean().sqrt()
                          / reference.square().mean().sqrt()).item()
        self.assertLess(relative_error, 0.25)


if __name__ == '__main__':
    unittest.main()
