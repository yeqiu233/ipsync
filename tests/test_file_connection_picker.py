import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FileConnectionPickerTests(unittest.TestCase):
    def test_template_has_type_tabs_searchable_picker_and_management_entry(self):
        html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
        for token in (
            'id="fmConnectionTypes"',
            'role="tablist"',
            'id="fmConnectionCurrentName"',
            'id="fmConnectionPickerToggle"',
            'id="fmConnectionPickerMenu"',
            'id="fmConnectionSearch"',
            'id="fmConnectionFavorites"',
            'id="fmConnectionRecent"',
            'id="fmConnectionList"',
            'id="fmManageConnections"',
            'id="fmConnectionResizeGrip"',
            'id="fmConnectionResizeReset"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, html)

    def test_picker_filters_by_service_and_supports_favorites_and_recent(self):
        js = (ROOT / "app" / "static" / "ui.js").read_text(encoding="utf-8")
        for token in (
            "function fmRenderConnectionMenu()",
            "function fmConnectionLabel(connection)",
            "fmState.connectionService",
            "fmReadConnectionPrefs()",
            "fmRememberConnection(service,c)",
            "fmConnectionPrefsKey='ipsync.fmConnectionPicker.v1'",
            "next.favorites=exists?",
            "prefs.recent=[item,...prefs.recent",
            "view('settings',service)",
            "fmServiceLabels={webdav:'WebDAV',github:'GitHub',server:'服务器',local:'本地',netdisk:'网盘'}",
        ):
            with self.subTest(token=token):
                self.assertIn(token, js)

    def test_picker_is_responsive_and_dropdown_stays_in_viewport(self):
        css = (ROOT / "app" / "static" / "ui.css").read_text(encoding="utf-8")
        self.assertIn("#fmStorageHost .fmConnectionPickerMenu{position:absolute", css)
        self.assertIn("@media(max-width:680px){\n #fmStorageHost .fmStoragePanel", css)
        self.assertIn("grid-template-columns:repeat(3,minmax(0,1fr))", css)
        self.assertIn("width:min(360px,calc(100vw - 24px))", css)
        self.assertIn("touch-action:none", css)
        self.assertIn(".fmConnectionSections{flex:1 1 auto", css)


if __name__ == "__main__":
    unittest.main()
