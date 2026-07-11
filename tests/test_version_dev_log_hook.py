import importlib.util
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "write_version_dev_log.py"
SPEC = importlib.util.spec_from_file_location("write_version_dev_log", SCRIPT_PATH)
HOOK = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(HOOK)


class VersionDevLogHookTests(unittest.TestCase):
    def test_ignores_stop_without_version_marker(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "dev-log"
            result = HOOK.process_event(
                {"cwd": str(Path(__file__).resolve().parents[1]), "last_assistant_message": "普通开发完成。"},
                log_dir=output_dir,
            )
            self.assertEqual({"continue": True}, result)
            self.assertFalse(output_dir.exists())

    def test_creates_log_and_updates_index(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "dev-log"
            output_dir.mkdir()
            (output_dir / "index.md").write_text(
                "# Echo 开发日志\n\n## 日志入口\n\n当前暂无正式日志。\n",
                encoding="utf-8",
            )
            now = datetime(2026, 7, 11, tzinfo=timezone.utc)
            result = HOOK.process_event(
                {
                    "cwd": str(Path(__file__).resolve().parents[1]),
                    "last_assistant_message": (
                        "## 本次目标\n\n完成 Vault 接入。\n\n"
                        "## 验证结果\n\n测试通过。\n\n"
                        "<!-- ECHO_VERSION_COMPLETE: v0.4.0 -->"
                    ),
                },
                log_dir=output_dir,
                now=now,
            )
            log_path = output_dir / "2026-07-11-Echo-v0.4.0.md"
            self.assertTrue(log_path.exists())
            content = log_path.read_text(encoding="utf-8")
            self.assertIn("# 2026-07-11 Echo v0.4.0", content)
            self.assertIn("完成 Vault 接入", content)
            self.assertNotIn("ECHO_VERSION_COMPLETE", content)
            self.assertIn("development log created", result["systemMessage"])
            index = (output_dir / "index.md").read_text(encoding="utf-8")
            self.assertIn("[[2026-07-11-Echo-v0.4.0|2026-07-11 Echo v0.4.0]]", index)

    def test_redacts_secrets_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "dev-log"
            now = datetime(2026, 7, 11, tzinfo=timezone.utc)
            payload = {
                "cwd": str(Path(__file__).resolve().parents[1]),
                "last_assistant_message": (
                    "API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456\n"
                    "Authorization: Bearer abcdefghijklmnopqrstuvwxyz\n"
                    "<!-- ECHO_VERSION_COMPLETE: v0.4.1 -->"
                ),
            }
            HOOK.process_event(payload, log_dir=output_dir, now=now)
            target = output_dir / "2026-07-11-Echo-v0.4.1.md"
            first_content = target.read_text(encoding="utf-8")
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz123456", first_content)
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz", first_content)
            self.assertIn("[REDACTED]", first_content)

            second = HOOK.process_event(payload, log_dir=output_dir, now=now)
            self.assertIn("already exists", second["systemMessage"])
            self.assertEqual(first_content, target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
