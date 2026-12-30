import tempfile
import unittest
from pathlib import Path

from ui_layout_store import WindowLayoutStore, HelpSettingsStore, DisplayPreferencesStore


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


class DisplayPreferencesPersistenceTests(unittest.TestCase):
    def test_new_media_and_file_settings_sync_and_reset(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"prefs.json";store=DisplayPreferencesStore(path)
            video={"mirror":False,"loop":"list","autoNext":True,"ratio":"auto","buffer":True}
            changes={"fm.video.settings":video,"mediaPlaybackMode":"relay","fm.files.1.columnWidths":[36,220,120,90,84,40],"ssh.files.columnWidths":[36,200,80,90,140,80,40],"fm.files.1.view":"details","videoDefaultRate":"1.25","transferPageSize":50,"visualWidth":1100,"spacing.desktop.mediaVideo.playerMenuWidth":330,"spacing.mobile.terminalFiles.terminalFileRowHeight":30}
            store.update({"action":"save","changes":changes})
            self.assertEqual(DisplayPreferencesStore(path).read()["settings"],changes)
            store.update({"action":"initialize_media","changes":{"mediaPlaybackMode":"direct"}})
            self.assertEqual(store.read()["settings"]["mediaPlaybackMode"],"relay")
            store.update({"action":"clear_file_columns"})
            self.assertNotIn("ssh.files.columnWidths",store.read()["settings"])
            self.assertEqual(store.read()["settings"]["fm.video.settings"],video)
            store.update({"action":"clear_file_views"})
            self.assertNotIn("fm.files.1.view",store.read()["settings"])
            for bad in ({"fm.files.1.columnWidths":[30]}, {"videoDefaultRate":"100"}, {"spacing.desktop.mediaVideo.playerMenuWidth":9999}):
                with self.assertRaises(ValueError):store.update({"action":"save","changes":bad})


    def test_two_origins_share_preferences_without_overwriting(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "ui-display-preferences.json"
            domain, ip = DisplayPreferencesStore(path), DisplayPreferencesStore(path)
            self.assertIsNone(ip.update({"action": "initialize", "settings": {}})["settings"])
            settings = {"fontSize": 16, "largeWidth": 980, "theme": "dark", "navPinned": False,
                        "pageSize.tasks": 50, "textarea.abc": {"height": 200}}
            domain.update({"action": "initialize", "settings": settings})
            self.assertEqual(ip.read()["settings"], settings)
            self.assertEqual(ip.update({"action": "initialize", "settings": {"fontSize": 12}})["settings"], settings)
            ip.update({"action": "save", "changes": {"palette": "mint"}})
            domain.update({"action": "save", "changes": {"largeHeight": 700}})
            self.assertEqual(ip.read()["settings"]["palette"], "mint")
            ip.update({"action": "save", "changes": {"palette": "deep-space"}})
            self.assertEqual(ip.read()["settings"]["palette"], "deep-space")
            self.assertEqual(ip.read()["settings"]["largeHeight"], 700)
            ip.update({"action": "clear_pages"})
            self.assertNotIn("pageSize.tasks", domain.read()["settings"])
            self.assertEqual(domain.read()["settings"]["fontSize"], 16)
            domain.update({"action": "reset"})
            self.assertEqual(ip.update({"action": "initialize", "settings": settings})["settings"], {})

    def test_spacing_overrides_and_inheritance_are_persisted(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            a = "spacing.desktop.global.moduleGap"
            b = "spacing.desktop.overviewSync.rowGap"
            c = "spacing.mobile.overviewSync.rowGap"
            decimal = "spacing.desktop.global.left"
            store.update({"action": "save", "changes": {a: 4, b: 0, c: 8, decimal: 8.5}})
            self.assertEqual(store.read()["settings"], {a: 4, b: 0, c: 8, decimal: 8.5})
            store.update({"action": "save", "changes": {b: None}})
            self.assertEqual(store.read()["settings"], {a: 4, c: 8, decimal: 8.5})
            for invalid in ({a: True}, {b: 25}, {decimal: 8.55}, {"spacing.desktop.global.moduleWidth": 80.5},
                            {"spacing.mobile.unknown.rowGap": 4}, {"spacing.desktop.overviewSync.navWidth": 200}, {c: "4px"}):
                with self.assertRaises(ValueError):
                    store.update({"action": "save", "changes": invalid})
            self.assertEqual(store.read()["settings"], {a: 4, c: 8, decimal: 8.5})
            store.update({"action": "reset"})
            self.assertEqual(store.read()["settings"], {})

    def test_mobile_quality_summary_migration_version_is_persisted(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "prefs.json"
            store = DisplayPreferencesStore(path)
            old = {"spacing.schemaVersion": 4, "spacing.mobile.qualityMetrics.cardColumns": 2}
            store.update({"action": "save", "changes": old})
            migrated = {"spacing.schemaVersion": 5, "spacing.mobile.qualityMetrics.cardColumns": 3,
                        "spacing.mobile.qualityMetrics.cardPaddingX": 6, "spacing.mobile.qualityMetrics.cardPaddingY": 6}
            store.update({"action": "save", "changes": migrated})
            self.assertEqual(DisplayPreferencesStore(path).read()["settings"], migrated)

    def test_netdisk_layout_scope_is_persisted(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "prefs.json"
            values = {"spacing.desktop.settingNetdisk.moduleWidth": 78,
                      "spacing.mobile.settingNetdisk.navBarHeight": 48,
                      "spacing.pagePreset.desktop.settingNetdisk.1": {"cardPaddingX": 12}}
            DisplayPreferencesStore(path).update({"action": "save", "changes": values})
            self.assertEqual(DisplayPreferencesStore(path).read()["settings"], values)

    def test_global_and_page_spacing_profiles_are_independent(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            a = "spacing.desktop.global.moduleGap"
            b = "spacing.mobile.qualityRank.rowGap"
            g1, g2 = "spacing.globalPreset.1", "spacing.globalPreset.2"
            p1 = "spacing.pagePreset.desktop.overviewSync.1"
            p2 = "spacing.pagePreset.desktop.overviewDns.1"
            data = {a: 4, b: 0, g1: {a: 4, b: 0}, g2: {}, p1: {"rowGap": 3}, p2: {"rowGap": 9}}
            store.update({"action": "save", "changes": data})
            store.update({"action": "save", "changes": {a: 12, p1: {"rowGap": 2}}})
            self.assertEqual(store.read()["settings"][g1], {a: 4, b: 0})
            self.assertEqual(store.read()["settings"][g2], {})
            self.assertEqual(store.read()["settings"][p2], {"rowGap": 9})
            for invalid in ({g1: {g2: {}}}, {g1: {b: 25}}, {g1: {"spacing.desktop.preset1.rowGap": 4}},
                            {p1: {"navWidth": 250}}, {p1: {"rowGap": True}}, {"spacing.globalPreset.4": {}}):
                with self.assertRaises(ValueError):
                    store.update({"action": "save", "changes": invalid})
            store.update({"action": "save", "changes": {g1: None}})
            self.assertNotIn(g1, store.read()["settings"])
            self.assertEqual(store.read()["settings"][p2], {"rowGap": 9})

    def test_named_layout_profiles_are_persisted_and_validated(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            global_key = "spacing.globalPreset.1"
            page_key = "spacing.pagePreset.desktop.overview.1"
            global_profile = {"spacing.desktop.global.moduleGap": 8.5, "name": "全局舒适布局"}
            page_profile = {"rowGap": 6.5, "name": "概览紧凑布局"}
            store.update({"action": "save", "changes": {global_key: global_profile, page_key: page_profile}})
            self.assertEqual(store.read()["settings"][global_key], global_profile)
            self.assertEqual(store.read()["settings"][page_key], page_profile)
            for invalid in (
                {global_key: {"name": ""}}, {global_key: {"name": " 名称 "}},
                {global_key: {"name": "x" * 25}}, {global_key: {"name": "两行\n名称"}},
                {page_key: {"rowGap": 6, "name": ""}}, {page_key: {"rowGap": 6, "name": "x" * 25}},
                {page_key: {"rowGap": 6, "name": "标题\n名称"}},
            ):
                with self.assertRaises(ValueError):
                    store.update({"action": "save", "changes": invalid})
            self.assertEqual(store.read()["settings"][global_key], global_profile)
            self.assertEqual(store.read()["settings"][page_key], page_profile)

    def test_module_geometry_is_validated_and_saved_with_layout_profiles(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            a = "spacing.desktop.global.moduleWidth"
            b = "spacing.desktop.tasksView.cardColumns"
            c = "spacing.mobile.qualityRank.workHeight"
            g = "spacing.globalPreset.1"
            p = "spacing.pagePreset.desktop.tasksView.1"
            snapshot = {a: 90, b: 3, c: 450}
            store.update({"action": "save", "changes": {**snapshot, g: snapshot, p: {"cardColumns": 3, "cardMinHeight": 120}}})
            store.update({"action": "save", "changes": {a: 100, b: None}})
            self.assertEqual(store.read()["settings"][g], snapshot)
            self.assertEqual(store.read()["settings"][p]["cardColumns"], 3)
            for invalid in ({a: 101}, {b: 7}, {c: -1}, {p: {"cardColumns": True}},
                            {"spacing.desktop.sidebar.moduleWidth": 80}, {g: {b: 8}}):
                with self.assertRaises(ValueError):
                    store.update({"action": "save", "changes": invalid})
            self.assertEqual(store.read()["settings"][g], snapshot)

    def test_detailed_module_frame_heading_rows_and_task_cards_are_persisted(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            values = {
                "spacing.desktop.overviewSync.headingPadY": 5.5,
                "spacing.desktop.overviewSync.headingTitleSize": 16,
                "spacing.desktop.overviewSync.rowIconSize": 38.5,
                "spacing.desktop.overviewDns.tableHeadHeight": 30,
                "spacing.desktop.tasksView.taskCardRadius": 14,
                "spacing.desktop.tasksView.taskHeadTitleSize": 16,
                "spacing.desktop.tasksView.taskBodyPadX": 18,
                "spacing.desktop.global.moduleBorderWidth": 2,
                "spacing.desktop.tasksView.taskInfoGap": 6.5,
                "spacing.desktop.tasksView.taskInfoLabelSize": 10.5,
                "spacing.desktop.tasksView.taskMetricValueSize": 14.5,
                "spacing.desktop.tasksView.taskFooterActionHeight": 32,
                "spacing.desktop.tasksView.taskFooterActionPadX": 9.5,
                "spacing.desktop.tasksView.taskFooterActionFontSize": 11,
            }
            store.update({"action": "save", "changes": values})
            self.assertEqual(store.read()["settings"], values)
            for invalid in (
                {"spacing.desktop.overviewSync.taskCardRadius": 12},
                {"spacing.desktop.tasksView.rowIconSize": 34},
                {"spacing.desktop.overviewSync.headingPadY": 5.55},
                {"spacing.desktop.tasksView.taskHeadTitleSize": 40},
                {"spacing.desktop.global.moduleBorderWidth": 6.5},
                {"spacing.desktop.tasksView.taskInfoGap": 24.5},
                {"spacing.desktop.tasksView.taskFooterActionFontSize": 25},
            ):
                with self.assertRaises(ValueError):
                    store.update({"action": "save", "changes": invalid})
            self.assertEqual(store.read()["settings"], values)

    def test_invalid_values_do_not_overwrite_saved_preferences(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            store.update({"action": "save", "changes": {"fontSize": 16}})
            for bad in ({"fontSize": True}, {"largeWidth": 10000}, {"token": "secret"}):
                with self.assertRaises(ValueError):
                    store.update({"action": "save", "changes": bad})
            self.assertEqual(store.read()["settings"], {"fontSize": 16})


class UiMigrationValidationTests(unittest.TestCase):
    def test_bundle_validates_geometry_help_and_display(self):
        from ui_layout_store import validate_ui_bundle, validate_terminal_preferences
        bundle = {"display": {"theme": "dark", "largeWidth": 980},
                  "windows": {"fm.window.1": {"rect": [20, 30, 700, 500]}},
                  "help": {"enabled": False}}
        clean = validate_ui_bundle(bundle)
        self.assertEqual(clean["display"], bundle["display"])
        self.assertFalse(clean["help"]["enabled"])
        self.assertEqual(clean["windows"]["fm.window.1"]["rect"], [20, 30, 700, 500])
        self.assertEqual(validate_terminal_preferences("terminalPrefs", {"fontSize": 16}), {"fontSize": 16})
        with self.assertRaises(ValueError):
            validate_ui_bundle({"windows": {"../bad": {"rect": [0, 0, 700, 500]}}})
        with self.assertRaises(ValueError):
            validate_terminal_preferences("terminalPrefs", {"autoConnect": True})

    def test_terminal_legacy_fill_does_not_overwrite_imported_values(self):
        with tempfile.TemporaryDirectory() as root:
            store = DisplayPreferencesStore(Path(root) / "prefs.json")
            store.update({"action": "save", "changes": {"theme": "dark", "terminalPrefs": {"fontSize": 18}}})
            values = store.update({"action": "initialize_terminal", "changes": {"terminalPrefs": {"fontSize": 12}, "terminalFunctions": {"ratio": 60}}})["settings"]
            self.assertEqual(values["terminalPrefs"]["fontSize"], 18)
            self.assertEqual(values["terminalFunctions"]["ratio"], 60)
            self.assertEqual(values["theme"], "dark")


class ActualCardHeightTests(unittest.TestCase):
    def test_card_height_and_archives(self):
        from ui_layout_store import validate_display_preferences
        key = "spacing.desktop.tasksView.cardHeight"
        for height in (0, 180.5, 2400):
            values = {key: height, "spacing.globalPreset.1": {key: height, "name": "实际高度"}, "spacing.pagePreset.desktop.tasksView.1": {"cardHeight": height}}
            self.assertEqual(validate_display_preferences(values), values)
        for height in (-1, 2400.1, 180.55):
            with self.assertRaises(ValueError):
                validate_display_preferences({key: height})


class IntegratedCompactLayoutTests(unittest.TestCase):
    def test_integrated_values_and_profiles(self):
        from ui_layout_store import validate_display_preferences
        for scope, field, value in (("tasksView", "taskPageCount", 8), ("overviewDns", "overviewPageCount", 5), ("qualityRank", "rankRowCount", 10), ("filesView", "dockHeight", 44), ("qualityToolbar", "toolbarControlHeight", 34), ("dnsView", "emptyPadX", 12)):
            key = f"spacing.desktop.{scope}.{field}"
            values = {key: value, "spacing.globalPreset.1": {key: value}, f"spacing.pagePreset.desktop.{scope}.1": {field: value}}
            self.assertEqual(validate_display_preferences(values), values)
        for value in (0, 8.5, 31):
            with self.assertRaises(ValueError):
                validate_display_preferences({"spacing.desktop.tasksView.taskPageCount": value})


class ManualGlobalLayoutTests(unittest.TestCase):
    def test_large_manual_layout_and_zero_values(self):
        from ui_layout_store import _SPACING_SCOPES, _SPACING_BOUNDS, validate_display_preferences
        snapshot = {f"spacing.{device}.{scope}.{field}": _SPACING_BOUNDS[field][0]
                    for device in ("desktop", "mobile") for scope, fields in _SPACING_SCOPES.items()
                    if not scope.startswith("preset") for field in fields}
        self.assertGreater(len(snapshot), 1000)
        profiles = {f"spacing.globalPreset.{i}": {**snapshot, "name": f"方案 {i}"} for i in range(1, 4)}
        values = {**snapshot, **profiles, 'spacing.schemaVersion': 2}
        self.assertEqual(validate_display_preferences(values), values)
        self.assertEqual(validate_display_preferences({"spacing.desktop.overviewSync.headingPadY": 0, "spacing.desktop.overviewSync.rowMinHeight": 0.5, "spacing.desktop.qualityRank.rankColumns": 4})["spacing.desktop.overviewSync.rowMinHeight"], 0.5)


if __name__ == "__main__":
    unittest.main()
