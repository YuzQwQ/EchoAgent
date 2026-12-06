"""Fresh-process precedence checks with synthetic config files only."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ConfigurationPrecedenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'project'
        self.project.mkdir()
        # Prevent legacy find_dotenv from walking into any parent user config.
        (self.project / '.env').write_text('', encoding='utf-8')
        self.outside = Path(self.temp.name) / 'outside'
        self.outside.mkdir()
        shutil.copyfile(ROOT / 'config.py', self.project / 'config.py')
        self.runtime = self.project / '.echo_runtime_config.json'
        self.runtime.write_text(json.dumps({'workspace_root': str(self.project / 'persisted'),
                                            'future_setting': 42}), encoding='utf-8')
        self.env = {k: v for k, v in os.environ.items()
                    if k.upper() in {'SYSTEMROOT', 'WINDIR', 'PATH', 'TEMP', 'TMP', 'PYTHONPYCACHEPREFIX'}}
        self.env['PYTHONIOENCODING'] = 'utf-8'
        self.env['PYTHONPATH'] = str(self.project)

    def run_config(self, *, env=None, code=None, outside=False):
        process = subprocess.run([sys.executable, '-c', code or (
            'import config,json; print(json.dumps({"model":config.config.PRIMARY_MODEL_NAME,'
            '"workspace":config.config.WORKSPACE_ROOT,"runtime":config.config.RUNTIME_CONFIG_FILE}))')],
            cwd=self.outside if outside else self.project,
            env={**self.env, **(env or {})}, capture_output=True, text=True, timeout=10)
        self.assertEqual(0, process.returncode, process.stderr)
        return json.loads(process.stdout.strip().splitlines()[-1])

    def test_process_environment_wins_over_project_dotenv(self):
        (self.project / '.env').write_text('PRIMARY_MODEL=dotenv-model\nECHO_WORKSPACE_ROOT=dotenv-workspace\n', encoding='utf-8')
        expected = str(self.project / 'process-workspace')
        value = self.run_config(env={'PRIMARY_MODEL': 'process-model', 'ECHO_WORKSPACE_ROOT': expected})
        self.assertEqual('process-model', value['model'])
        self.assertEqual(expected, value['workspace'])

    def test_project_dotenv_is_used_from_external_cwd(self):
        (self.project / '.env').write_text('PRIMARY_MODEL=project-model\n', encoding='utf-8')
        (self.outside / '.env').write_text('PRIMARY_MODEL=outside-model\n', encoding='utf-8')
        self.assertEqual('project-model', self.run_config(outside=True)['model'])

    def test_workspace_process_dotenv_persisted_fallback_and_default(self):
        persisted = str(self.project / 'persisted')
        fallback = str(self.project / 'fallback')
        self.assertEqual(persisted, self.run_config(env={'ECHO_DEFAULT_WORKSPACE_ROOT': fallback})['workspace'])
        self.runtime.write_text('{}', encoding='utf-8')
        self.assertEqual(fallback, self.run_config(env={'ECHO_DEFAULT_WORKSPACE_ROOT': fallback})['workspace'])
        self.assertEqual(str(self.project / '_echo_workspace'), self.run_config()['workspace'])
        selected = str(self.project / 'dotenv-selected')
        (self.project / '.env').write_text(f'ECHO_WORKSPACE_ROOT={selected}\n', encoding='utf-8')
        self.assertEqual(selected, self.run_config()['workspace'])

    def test_import_then_default_save_preserves_unknown_fields_and_reload(self):
        value = self.run_config(code=(
            'import config,json; config.save_runtime_config_values({"workspace_root":"saved"}); '
            'print(json.dumps(config.load_runtime_config_file()))'))
        self.assertEqual({'workspace_root': 'saved', 'future_setting': 42}, value)
        self.assertTrue(self.runtime.exists())
        self.assertFalse(self.runtime.with_suffix('.json.tmp').exists())

    def test_canonical_model_names_still_precede_legacy_aliases(self):
        self.assertEqual('canonical', self.run_config(env={
            'PRIMARY_MODEL': 'canonical', 'LLM_MODEL': 'legacy'})['model'])
        self.assertEqual('legacy', self.run_config(env={'LLM_MODEL': 'legacy'})['model'])
