import tempfile
import unittest
from pathlib import Path

from ui_layout_store import WindowLayoutStore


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


if __name__ == "__main__":
    unittest.main()
