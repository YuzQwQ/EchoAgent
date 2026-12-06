"""Opt-in offline processor integration; no weights, CUDA or native input required.

Run with D:/develop/model/echo-vision/runtime/Scripts/python.exe and
ECHO_VISION_PROCESSOR_TEST=1 after explicitly downloading the pinned metadata.
"""

import os
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get('ECHO_VISION_PROCESSOR_TEST') == '1', 'requires isolated local model metadata')
class ProcessorIntegrationTests(unittest.TestCase):
    def test_native_messages_tokenize_and_ui_text_wrapper_preserves_template(self):
        # Set cache/offline variables before importing the optional inference stack.
        root = Path('D:/develop/model/echo-vision/cache')
        os.environ['HF_HOME'] = str(root / 'huggingface')
        os.environ['TORCH_HOME'] = str(root / 'torch')
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        from transformers import AutoProcessor
        from vision_benchmark.admission import synthetic_cases
        from vision_benchmark.deployment import load_deployment
        from vision_benchmark.protocols import build_messages

        project = Path(__file__).resolve().parents[1]
        for name, expected_size in [('kv', [640, 480]), ('uitars', [644, 476])]:
            with self.subTest(model=name):
                config = load_deployment(project / f'vision_benchmark/deployment.{name}.example.json')
                processor = AutoProcessor.from_pretrained(config.model_directory, local_files_only=True,
                                                         trust_remote_code=False, use_fast=True)
                processor.image_processor.size = {'shortest_edge': config.min_pixels, 'longest_edge': config.max_pixels}
                messages = build_messages(config.checkpoint, synthetic_cases()[0]['image'], 'Click TARGET.')
                if name == 'uitars':
                    original = [{'role': 'user', 'content': messages[0]['content'][0]['text']}, messages[1]]
                    rendered_original = processor.tokenizer.apply_chat_template(
                        original, tokenize=False, add_generation_prompt=True, chat_template=processor.chat_template,
                    )
                    rendered_wrapped = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
                    self.assertEqual(rendered_wrapped, rendered_original)
                inputs = processor.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                                       return_dict=True, return_tensors='pt')
                grid = inputs['image_grid_thw'].tolist()[0]
                patch = processor.image_processor.patch_size
                self.assertEqual([grid[2] * patch, grid[1] * patch], expected_size)
                self.assertLess(inputs['input_ids'].shape[1] + config.max_new_tokens, config.context_tokens)


if __name__ == '__main__':
    unittest.main()
