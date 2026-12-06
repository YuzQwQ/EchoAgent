import json
import os
import re
import tempfile
import types
import unittest
from pathlib import Path
from urllib.parse import urljoin
from unittest import mock

from fastapi.testclient import TestClient

import api_server
from config import config


class RuntimeConfigContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runtime = self.root / 'runtime.json'
        self.runtime.write_text('{"future":42}', encoding='utf-8')
        self.dotenv = self.root / '.env'
        self.dotenv.write_text('PRIMARY_MODEL=startup\n', encoding='utf-8')
        self.fake_agent = types.SimpleNamespace(llm=mock.Mock(), vision=mock.Mock(),
            _capability_errors={}, refresh_runtime_resources=mock.Mock())
        self.enterContext(mock.patch.dict(os.environ, {}))
        fields = ('PRIMARY_API_KEY', 'PRIMARY_BASE_URL', 'PRIMARY_MODEL_NAME',
                  'VISION_MODEL_API_KEY', 'VISION_MODEL_BASE_URL', 'VISION_MODEL',
                  'LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL', 'RUNTIME_CONFIG_FILE',
                  'WORKSPACE_ROOT', 'HISTORY_DIR', 'HISTORY_FILE', 'LEARNING_DIR', 'LEARNING_STORE_FILE')
        values = {name: getattr(config, name) for name in fields}
        values['RUNTIME_CONFIG_FILE'] = str(self.runtime)
        self.enterContext(mock.patch.multiple(config, **values))
        self.enterContext(mock.patch.multiple(api_server, agent=self.fake_agent, vision_service=mock.Mock(),
                            ACCESS_TOKEN='synthetic-read', ADMIN_TOKEN='synthetic-admin', PUBLIC_UI=True))
        self.enterContext(mock.patch('api_server.LLMService', return_value=mock.Mock()))
        self.enterContext(mock.patch('api_server.VisionService', return_value=mock.Mock()))
        self.client = TestClient(api_server.app)
        self.addCleanup(self.client.close)

    def test_model_update_is_current_process_only_and_unauthorized_update_is_rejected(self):
        payload = {'primary_model_name': 'runtime-synthetic', 'primary_api_key': 'synthetic-model-key'}
        rejected = self.client.post('/runtime-config', json=payload)
        self.assertEqual(403, rejected.status_code)
        response = self.client.post('/runtime-config', json=payload,
                                    headers={'X-Admin-Token': 'synthetic-admin'})
        self.assertEqual(200, response.status_code)
        self.assertEqual('runtime-synthetic', config.PRIMARY_MODEL_NAME)
        self.assertEqual('runtime-synthetic', os.environ['PRIMARY_MODEL'])
        self.assertEqual(config.PRIMARY_API_KEY, config.LLM_API_KEY)
        self.assertEqual({'future': 42}, json.loads(self.runtime.read_text(encoding='utf-8')))
        self.assertEqual('PRIMARY_MODEL=startup\n', self.dotenv.read_text(encoding='utf-8'))
        self.assertNotIn('synthetic-model-key', response.text)

    def test_workspace_persists_without_losing_unknown_settings(self):
        workspace = str(self.root / 'selected-workspace')
        response = self.client.post('/runtime-config', json={'workspace_root': workspace},
                                    headers={'X-Admin-Token': 'synthetic-admin'})
        self.assertEqual(200, response.status_code)
        stored = json.loads(self.runtime.read_text(encoding='utf-8'))
        self.assertEqual(workspace, stored['workspace_root'])
        self.assertEqual(42, stored['future'])
        self.assertEqual(workspace, config.WORKSPACE_ROOT)
        self.fake_agent.refresh_runtime_resources.assert_called_once()

    def test_built_browser_entry_redirects_and_resolves_all_local_scripts(self):
        if not (Path(config.PROJECT_ROOT) / 'frontend/renderer/index.html').exists():
            self.skipTest('Build renderer before the browser artifact integration check')
        root = self.client.get('/', follow_redirects=False)
        self.assertEqual('/ui/renderer/index.html', root.headers['location'])
        entry = self.client.get(root.headers['location'])
        self.assertEqual(200, entry.status_code)
        self.assertNotIn('/src/main.ts', entry.text)
        scripts = re.findall(r'<script[^>]+src="([^"]+)"', entry.text)
        self.assertTrue(scripts)
        for source in scripts:
            with self.subTest(source=source):
                response = self.client.get(urljoin(root.headers['location'], source))
                self.assertEqual(200, response.status_code)
                self.assertIn('javascript', response.headers['content-type'])
