"""Opt-in Windows regression: create only a temporary venv under the model root."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MODEL_ROOT = Path("D:/develop/model/echo-vision")


@unittest.skipUnless(os.name == "nt" and os.getenv("ECHO_VISION_BOOTSTRAP_TEST") == "1",
                     "Opt-in Windows inference bootstrap integration")
class InferenceBootstrapTests(unittest.TestCase):
    def test_base_interpreter_bootstrap_after_low_integrity_redirector_fails(self):
        # Run this test using the base/independent Python, not the Low-labelled
        # repository redirector that is deliberately exercised as the red case.
        with tempfile.TemporaryDirectory(prefix="bootstrap-regression-", dir=MODEL_ROOT) as temp:
            target = Path(temp).resolve()
            # Validate recursive TemporaryDirectory cleanup stays in the named root.
            self.assertTrue(target.is_relative_to(MODEL_ROOT.resolve()))
            runtime = target / "echo-vision/runtime"
            runtime.parent.mkdir(parents=True)
            failed = subprocess.run([str(ROOT / ".venv/Scripts/python.exe"), "-m", "venv", str(runtime)],
                                    cwd=ROOT, capture_output=True, timeout=30)
            if failed.returncode == 0:
                self.skipTest("Repository redirector has no Low integrity restriction on this machine")
            self.assertIn(b"WinError 5", failed.stderr)
            result = subprocess.run([
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                str(ROOT / "scripts/setup-vision-inference.ps1"), "-ModelRoot", str(target), "-BootstrapOnly",
            ], cwd=ROOT, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            python = runtime / "Scripts/python.exe"
            self.assertTrue(python.exists())
            probe = runtime / "write-check.txt"
            check = subprocess.run([str(python), "-c",
                                    "from pathlib import Path; import sys; p=Path(sys.argv[1]); "
                                    "p.write_text('ok'); p.unlink()", str(probe)],
                                   cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(check.returncode, 0, check.stderr.decode(errors="replace"))


if __name__ == "__main__":
    unittest.main()
