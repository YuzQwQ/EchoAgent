import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vision_benchmark.__main__ import main
from vision_benchmark.dataset import read_json


class ReplayCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.stream = self.root / "fixture"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["replay-fixtures", "--output", str(self.stream)]), 0)

    def arguments(self, output, modality="vision"):
        return ["replay", "--stream", str(self.stream), "--observer-script", str(self.stream / "observer.json"),
                "--config", str(self.stream / f"config-{modality}.json"), "--output", str(output)]

    def test_complete_cli_pipeline_keeps_simulation_and_real_calls_separate(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["replay-check", "--stream", str(self.stream), "--output", str(self.root / "check.json")]), 0)
            for modality in ("vision", "window"):
                path = self.root / f"report-{modality}.json"
                self.assertEqual(main(self.arguments(path, modality)), 0)
                report = read_json(path)
                self.assertEqual(report["status"], "preparation_only")
                self.assertEqual(report["frame_count"], 720)
                self.assertEqual(report["duration_ms"], 720_000)
                self.assertEqual(report["actual_model_calls"], 0)
                self.assertEqual(report["native_input_dispatches"], 0)
                self.assertFalse(report["model_quality_evaluated"])
                self.assertFalse(report["formal_run_allowed"])
                for run in report["runs"].values():
                    self.assertEqual(run["counters"]["frames_ingested"], 720)
                    self.assertEqual(run["score"]["observation_duration_ms"], 720_000)
                    self.assertGreater(run["simulated_vlm_calls"], 0)
                    self.assertEqual(run["max_in_flight"], 1)
                    if modality == "vision":
                        self.assertIn("window", run["score"]["not_observable_event_ids"])
                    else:
                        self.assertNotIn("window", run["score"]["not_observable_event_ids"])

    def test_report_and_fixture_outputs_are_not_overwritten(self):
        output = self.root / "report.json"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(self.arguments(output)), 0)
            original = output.read_bytes()
            self.assertEqual(main(self.arguments(output)), 2)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(main(["replay-fixtures", "--output", str(self.stream)]), 2)
            observer = read_json(self.stream / "observer.json")
            observer["stream_sha256"] = "f" * 64
            (self.stream / "observer.json").write_text(json.dumps(observer), encoding="utf-8")
            rejected = self.root / "rejected.json"
            self.assertEqual(main(self.arguments(rejected)), 2)
            self.assertFalse(rejected.exists())

    def test_fresh_process_replay_has_no_business_model_ui_imports_or_network(self):
        script = """
import importlib.abc, socket, sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'config', 'dotenv', 'torch', 'transformers', 'core', 'win32gui', 'win32api'}:
            raise AssertionError('forbidden_import:' + fullname)
sys.meta_path.insert(0, Guard())
def no_connect(*args, **kwargs):
    raise AssertionError('unexpected_network')
socket.socket.connect = no_connect
from vision_benchmark.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
        result = subprocess.run([sys.executable, "-c", script, *self.arguments(self.root / "isolated.json")],
                                cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
