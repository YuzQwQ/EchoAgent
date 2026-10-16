import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import api_server


class LauncherDevelopmentTests(unittest.TestCase):
    def test_development_origin_is_added_without_losing_explicit_origins(self):
        with patch.dict(os.environ, {
            "ECHO_CORS_ORIGINS": "https://existing.example,null",
            "ECHO_DEV_RENDERER_URL": "http://127.0.0.1:19173",
        }):
            self.assertEqual(api_server._get_allowed_origins(), [
                "https://existing.example", "null", "http://127.0.0.1:19173",
            ])

    def test_external_and_credential_bearing_development_origins_are_not_allowed(self):
        for url in ("http://external.example:5173", "https://localhost:5173", "http://key:secret@localhost:5173"):
            with self.subTest(url=url), patch.dict(os.environ, {
                "ECHO_CORS_ORIGINS": "null", "ECHO_DEV_RENDERER_URL": url,
            }):
                self.assertEqual(api_server._get_allowed_origins(), ["null"])

    def test_application_reload_watches_root_and_core_but_not_dependencies(self):
        root = Path(__file__).resolve().parent.parent
        spec = importlib.util.spec_from_file_location("launcher_backend", root / "scripts/run_backend.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        files = list(module.ApplicationReload.iter_py_files(None))
        self.assertIn(root / "api_server.py", files)
        self.assertIn(root / "config.py", files)
        self.assertIn(root / "core/agent.py", files)
        self.assertFalse(any(".venv" in file.parts or "node_modules" in file.parts for file in files))


if __name__ == "__main__":
    unittest.main()
