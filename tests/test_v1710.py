"""System settings fold preference is persisted without changing task identity."""
import tempfile
import unittest
from pathlib import Path
import yaml
import main
import webui

ROOT = Path(__file__).resolve().parents[1]

class SettingsFoldTests(unittest.TestCase):
    def test_saved_and_imported_preferences(self):
        with tempfile.TemporaryDirectory() as d:
            console = webui.Console(ROOT/'config.yaml', d)
            before = console.config()
            cfg = before['config']
            original = main.load_config(console.path())
            original_key = main.task_key(original['tasks'][0], original)
            cfg['ui_settings_collapsed'] = {'webdav': True, 'github': False, 'monitor': True, 'advanced': True}
            after = console.save({'config': cfg, 'revision': before['revision'], 'credentials': {}})
            self.assertEqual(after['config']['ui_settings_collapsed'], cfg['ui_settings_collapsed'])
            loaded = main.load_config(console.path())
            self.assertEqual(main.task_key(loaded['tasks'][0], loaded), original_key)
            imported = console.import_config({'config': cfg})
            self.assertEqual(imported['config']['ui_settings_collapsed'], cfg['ui_settings_collapsed'])

    def test_invalid_preferences_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = yaml.safe_load((ROOT/'config.yaml').read_text())
            path = Path(d)/'config.yaml'
            for value in [True, [], {'github':'false'}]:
                with self.subTest(value=value):
                    cfg['ui_settings_collapsed'] = value
                    path.write_text(yaml.safe_dump(cfg))
                    with self.assertRaisesRegex(main.SyncError, 'ui_settings_collapsed'):
                        main.load_config(path)
