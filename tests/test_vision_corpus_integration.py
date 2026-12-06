"""Explicit, real Win32 integration. No input dispatch or non-owned capture."""

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "nt" and os.environ.get("ECHO_VISION_CORPUS_TEST") == "1",
                     "requires explicit own-window native corpus integration")
class NativeCorpusIntegrationTests(unittest.TestCase):
    def test_real_child_controls_png_measured_bounds_and_cleanup_without_business_config(self):
        script = textwrap.dedent("""
            import importlib.abc, io, os, sys
            class Guard(importlib.abc.MetaPathFinder):
                def find_spec(self, fullname, path=None, target=None):
                    if fullname in {'config', 'dotenv', 'core.tools.base'} or fullname.split('.')[0] in {'torch', 'transformers'}:
                        raise AssertionError('unexpected_business_or_model_import:' + fullname)
            sys.meta_path.insert(0, Guard())
            from PIL import Image, ImageStat
            from vision_benchmark.native_corpus_window import NativeCorpusWindow
            from vision_benchmark.corpus import annotate
            from vision_benchmark.corpus_catalog import build_catalog
            import win32gui
            window = NativeCorpusWindow()
            hwnd = window.hwnd
            try:
                catalog = build_catalog()
                for entry in (catalog[0], catalog[20], catalog[55], catalog[61]):
                    observed = window.present(entry['scene'])
                    assert observed['pid'] == os.getpid()
                    assert observed['client_bounds']['width'] == 900
                    assert observed['client_bounds']['height'] == 620
                    assert observed['dpi'] > 0
                    for item in observed['controls']:
                        assert win32gui.IsChild(hwnd, item['hwnd'])
                        assert item['class_name'].casefold() in {'static', 'button', 'edit'}
                    png = window.capture()
                    image = Image.open(io.BytesIO(png)).convert('RGB')
                    assert image.size == (900, 620)
                    assert max(ImageStat.Stat(image).var) > 20
                    annotation = annotate(entry, observed)
                    if entry['case']['level'] == 'L2_positive':
                        assert annotation['valid_regions']
                    if entry.get('occluders'):
                        assert annotation['valid_regions'] == [[150, 280, 330, 326]]
                        # The actual label covers the button's right portion in the PNG.
                        assert image.getpixel((389, 310)) == image.getpixel((450, 310))
                    if entry['case']['id'] == 'l2-negative-02':
                        assert not next(x for x in observed['controls'] if x['id'] == 'submit')['enabled']
                assert 'config' not in sys.modules and 'dotenv' not in sys.modules
            finally:
                window.close()
            assert window.closed.is_set() and not win32gui.IsWindow(hwnd)
            print('Real native controls, bound capture, occlusion, disabled state and cleanup verified; no input sent.')
        """)
        result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
