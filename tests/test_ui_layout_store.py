import tempfile
import unittest
from pathlib import Path

from ui_layout_store import WindowLayoutStore, HelpSettingsStore


class WindowLayoutStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "data" / "ui-window-layouts.json"

    def test_window_geometry_survives_store_recreation(self):
        store = WindowLayoutStore(self.path)
        value = {
            "rect": {"x": 40, "y": 50, "width": 720, "height": 560},
            "maximized": False,
            "restoreAuto": False,
        }
        store.update({"action": "save", "key": "contentFit.v4.dialog.kind.test", "value": value})
        reopened = WindowLayoutStore(self.path)
        self.assertEqual(reopened.read()["windows"]["contentFit.v4.dialog.kind.test"], value)

    def test_shared_dialog_layout_v5_is_supported(self):
        store = WindowLayoutStore(self.path)
        value = {
            "rect": {"x": 32, "y": 48, "width": 820, "height": 620},
            "maximized": False,
            "restoreAuto": False,
        }
        key = "contentFit.v5.dialog.type.shared_task_settings"
        store.update({"action": "save", "key": key, "value": value})
        self.assertEqual(WindowLayoutStore(self.path).read()["windows"][key], value)

    def test_file_manager_window_geometry_is_supported(self):
        store = WindowLayoutStore(self.path)
        value = {"rect": [12, 24, 880, 570], "maximized": True}
        result = store.update({"action": "save", "key": "fm.window.1", "value": value})
        self.assertEqual(result["windows"]["fm.window.1"], value)

    def test_merge_delete_and_clear(self):
        store = WindowLayoutStore(self.path)
        store.update({"action": "merge", "windows": {
            "contentFit.v4.dialog.one": {"rect": {"x": 1, "y": 2, "width": 500, "height": 400}},
            "fm.window.2": {"rect": [0, 0, 600, 450]},
        }})
        store.update({"action": "delete", "key": "fm.window.2"})
        self.assertIn("contentFit.v4.dialog.one", store.read()["windows"])
        self.assertNotIn("fm.window.2", store.read()["windows"])
        self.assertEqual(store.update({"action": "clear"})["windows"], {})

    def test_rejects_invalid_key_and_unsafe_geometry(self):
        store = WindowLayoutStore(self.path)
        with self.assertRaises(ValueError):
            store.update({"action": "save", "key": "../secrets", "value": {"rect": [0, 0, 500, 400]}})
        with self.assertRaises(ValueError):
            store.update({"action": "save", "key": "fm.window.1", "value": {"rect": [0, 0, 20, 400]}})
        self.assertEqual(store.read()["windows"], {})

class HelpSettingsPersistenceTests(unittest.TestCase):
    def test_browser_and_windows_clients_share_same_backend_data(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "data" / "ui-help-settings.json"
            first = HelpSettingsStore(path)
            self.assertIsNone(first.read()["settings"])
            saved = first.update({"action": "save", "changes": {"enabled": False, "modules": {"tasksView": {"topNav": False}}, "folds": {"contextHelpModules": False, "module.tasksView": False}}})["settings"]
            second = HelpSettingsStore(path)
            self.assertEqual(second.read()["settings"], saved)
            self.assertFalse(saved["enabled"])
            self.assertFalse(saved["folds"]["module.tasksView"])
            self.assertEqual(second.update({"action": "initialize", "settings": {"enabled": True}})["settings"], saved)
            second.update({"action": "save", "changes": {"leftNav": False}})
            self.assertFalse(first.read()["settings"]["leftNav"])
            self.assertFalse(first.read()["settings"]["modules"]["tasksView"]["topNav"])
            self.assertTrue(first.update({"action": "reset"})["settings"]["enabled"])
            self.assertEqual(second.read()["settings"]["folds"], {})

    def test_invalid_patch_does_not_replace_persisted_preferences(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "ui-help-settings.json"
            store = HelpSettingsStore(path)
            old = store.update({"action": "save", "changes": {"enabled": False}})
            with self.assertRaises(ValueError):
                store.update({"action": "save", "changes": {"enabled": "true"}})
            self.assertEqual(HelpSettingsStore(path).read(), old)


if __name__ == "__main__":
    unittest.main()
