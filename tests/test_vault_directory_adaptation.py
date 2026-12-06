import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.vault import (
    VaultAccessDeniedError,
    VaultAdapter,
    VaultConfig,
    VaultRootError,
    describe_vault_config,
    discover_vault_layout,
    load_vault_config,
    relative_root_value,
    resolve_vault_root,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str, filename: str):
    path = PROJECT_ROOT / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


ADAPT = _load_script("_echo_adapt_vault_test", "adapt_vault.py")
DEV_LOG = _load_script("_echo_dev_log_test", "write_version_dev_log.py")


class VaultDirectoryAdaptationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.workspace = self.temp_dir / "workspace"
        self.project_root = self.workspace / "EchoAgent"
        self.config_dir = self.project_root / "config"
        self.config_dir.mkdir(parents=True)
        self.config_path = self.config_dir / "vault.json"
        self.vault_root = self.workspace / "EchoWarehouse"
        self.vault_root.mkdir()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, relative: str, content: str = "# 标题\n\n内容") -> Path:
        target = self.vault_root / Path(*relative.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def _config(self, data: dict, *, path: Path | None = None) -> Path:
        target = path or self.config_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    def _load(self, path: Path | None = None, *, project_root: Path | None = None):
        return load_vault_config(path or self.config_path, project_root=project_root or self.project_root)

    def test_relative_root_moves_with_the_workspace(self):
        self._config({"root": "../EchoWarehouse"})
        first = self._load()
        self.assertEqual(self.vault_root.resolve(), first.root)
        self.assertIn("../EchoWarehouse", first.root_source)

        other_machine = self.temp_dir / "other-machine"
        other_vault = other_machine / "EchoWarehouse"
        (other_vault / ".obsidian").mkdir(parents=True)
        other_config = self._config(
            {"root": "../EchoWarehouse"},
            path=other_machine / "EchoAgent" / "config" / "vault.json",
        )
        second = load_vault_config(other_config, project_root=other_machine / "EchoAgent")
        self.assertEqual(other_vault.resolve(), second.root)
        self.assertEqual("../EchoWarehouse", relative_root_value(second.root, other_machine / "EchoAgent"))

    def test_auto_root_detects_obsidian_sibling(self):
        (self.vault_root / ".obsidian").mkdir()
        self._config({"root": "auto"})
        config = self._load()
        self.assertEqual(self.vault_root.resolve(), config.root)
        self.assertEqual("auto-detect", config.root_source)
        self.assertTrue(describe_vault_config(config)["obsidian_vault"])

    def test_environment_variable_and_placeholder_resolution(self):
        self._config({"root": "../EchoWarehouse"})
        other_vault = self.temp_dir / "external-vault"
        other_vault.mkdir()
        with mock.patch.dict(os.environ, {"ECHO_VAULT_ROOT": str(other_vault)}):
            self.assertEqual(other_vault.resolve(), self._load().root)
        with mock.patch.dict(os.environ, {"ECHO_TEST_VAULT_ROOT": str(other_vault)}):
            root, _ = resolve_vault_root(
                "${ECHO_TEST_VAULT_ROOT}",
                config_path=self.config_path,
                project_root=self.project_root,
            )
        self.assertEqual(other_vault.resolve(), root)

    def test_same_name_fallback_only_relocates_to_matching_folder(self):
        shutil.rmtree(self.vault_root)
        moved_vault = self.temp_dir / "EchoWarehouse"
        (moved_vault / ".obsidian").mkdir(parents=True)
        self._config({"root": "../EchoWarehouse"})
        config = self._load()
        self.assertEqual(moved_vault.resolve(), config.root)
        self.assertTrue(config.root_source.startswith("auto-fallback"))

    def test_missing_root_reports_clear_error(self):
        self._config({"root": "../DefinitelyMissingVault"})
        with self.assertRaises(VaultRootError) as raised:
            self._load()
        self.assertIn("does not exist", str(raised.exception))

    def _build_layout(self):
        self._write("index.md", "# 索引\n\nEcho 知识库首页。")
        self._write("欢迎.md", "# 欢迎\n\n新库的欢迎页。")
        self._write("notes/a.md", "# 笔记\n\nTCP 三次握手。")
        self._write("notes/sub/b.md", "# 子笔记\n\n子目录内容。")
        self._write("plans/p.md", "# 计划\n\n待办。")
        self._write(".obsidian/app.json", "{}")
        self._write(".raw/secret.md", "机密")
        self._write("diary/private.md", "日记")
        (self.vault_root / "empty").mkdir()

    def test_layout_discovery_respects_denied_and_hidden_directories(self):
        self._build_layout()
        layout = discover_vault_layout(self.vault_root)
        self.assertEqual(("notes", "plans"), layout.readable_dirs)
        self.assertEqual(("index.md", "欢迎.md"), layout.readable_files)
        self.assertEqual(("index.md", "欢迎.md"), layout.context_files)
        self.assertIn(".obsidian", layout.skipped_dirs)
        self.assertIn(".raw", layout.skipped_dirs)
        self.assertIn("diary", layout.skipped_dirs)
        self.assertIn("empty", layout.skipped_dirs)
        self.assertTrue(layout.is_obsidian)
        self.assertGreaterEqual(layout.page_count, 5)

    def test_symlinked_top_level_directory_is_not_adopted(self):
        self._build_layout()
        outside = self.temp_dir / "outside"
        outside.mkdir()
        (outside / "outside.md").write_text("外部内容", encoding="utf-8")
        link = self.vault_root / "linked"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"symlink creation is unavailable: {error}")
        layout = discover_vault_layout(self.vault_root)
        self.assertNotIn("linked", layout.readable_dirs)
        self.assertIn("linked", layout.skipped_dirs)

    def test_auto_discover_rebuilds_boundary_and_reads_new_vault(self):
        self._build_layout()
        self._config(
            {
                "root": "../EchoWarehouse",
                "auto_discover": True,
                "context_files": ["wiki/hot.md", "index.md"],
            }
        )
        config = self._load()
        self.assertTrue(config.auto_discover)
        self.assertEqual(("notes", "plans"), config.readable_dirs)
        self.assertEqual(("index.md", "欢迎.md"), config.readable_files)
        self.assertEqual(("index.md",), config.context_files)

        adapter = VaultAdapter(config)
        self.assertIn("index.md", [item["path"] for item in adapter.search("Echo 知识库")][0:1])
        page = adapter.read_page("欢迎.md")
        self.assertIn("欢迎页", page["content"])
        self.assertEqual(["index.md"], [item["path"] for item in adapter.get_context()["documents"]])
        self.assertTrue(adapter.status()["obsidian_vault"])
        with self.assertRaises(VaultAccessDeniedError):
            adapter.read_page("diary/private.md")
        with self.assertRaises(VaultAccessDeniedError):
            adapter.read_page(".raw/secret.md")

    def test_manual_mode_keeps_explicit_boundary(self):
        self._build_layout()
        self._config(
            {
                "root": "../EchoWarehouse",
                "readable_dirs": ["notes"],
                "readable_files": [],
                "context_files": [],
            }
        )
        config = self._load()
        self.assertFalse(config.auto_discover)
        self.assertEqual(("notes",), config.readable_dirs)
        self.assertEqual((), config.readable_files)

    def test_missing_context_files_are_reported_without_breaking_context(self):
        self._write("index.md", "# 索引\n\n存在。")
        config = VaultConfig(
            root=self.vault_root,
            context_files=("index.md", "missing.md"),
            readable_dirs=(),
            readable_files=("index.md", "missing.md"),
        )
        result = VaultAdapter(config).get_context()
        self.assertEqual(["index.md"], [item["path"] for item in result["documents"]])
        self.assertEqual("missing.md", result["missing"][0]["path"])
        self.assertEqual("not_found", result["missing"][0]["reason"])

    def test_adapt_script_writes_portable_config_and_is_idempotent(self):
        self._build_layout()
        config_path = self._config({"root": "../EchoWarehouse"})
        with mock.patch.object(ADAPT, "PROJECT_ROOT", self.project_root):
            first = ADAPT.adapt_config(config_path)
            self.assertTrue(first["written"])
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual("../EchoWarehouse", saved["root"])
            self.assertTrue(saved["auto_discover"] is False)
            self.assertEqual(["notes", "plans"], saved["readable_dirs"])
            self.assertEqual(["index.md", "欢迎.md"], saved["context_files"])
            second = ADAPT.adapt_config(config_path)
        self.assertFalse(second["changed"])
        self.assertFalse(second["written"])

    def test_adapt_script_check_does_not_write_and_root_override_works(self):
        self._build_layout()
        config_path = self._config({"root": "../EchoWarehouse"})
        before = config_path.read_text(encoding="utf-8")
        with mock.patch.object(ADAPT, "PROJECT_ROOT", self.project_root):
            checked = ADAPT.adapt_config(config_path, write=False, auto_override=True)
            self.assertFalse(checked["written"])
            self.assertTrue(checked["auto_discover"])
            self.assertEqual(before, config_path.read_text(encoding="utf-8"))

            other_vault = self.temp_dir / "second-vault"
            (other_vault / "notes").mkdir(parents=True)
            (other_vault / "notes" / "other.md").write_text("# 另一个库\n\n内容", encoding="utf-8")
            changed = ADAPT.adapt_config(config_path, root_override=str(other_vault))
        self.assertTrue(changed["written"])
        self.assertEqual(other_vault.resolve(), Path(changed["root"]))
        self.assertEqual(["notes"], changed["readable_dirs"])

    def test_dev_log_directory_follows_vault_root(self):
        with mock.patch.dict(os.environ, {"ECHO_VAULT_ROOT": str(self.vault_root)}, clear=False):
            with mock.patch.dict(os.environ, {"ECHO_DEV_LOG_DIR": ""}):
                expected = self.vault_root / "wiki" / "projects" / "Echo" / "dev-log"
                self.assertEqual(expected, DEV_LOG._default_log_dir())
        other = self.temp_dir / "custom-logs"
        with mock.patch.dict(os.environ, {"ECHO_DEV_LOG_DIR": str(other)}):
            self.assertEqual(other, DEV_LOG._default_log_dir())


if __name__ == "__main__":
    unittest.main()
