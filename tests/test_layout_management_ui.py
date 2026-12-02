from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LayoutManagementUiTests(unittest.TestCase):
    def test_independent_and_manual_global_layouts_are_separate_cards(self):
        source = (ROOT / "app" / "static" / "layout-preferences.js").read_text(encoding="utf-8")
        self.assertIn('data-layout-management', source)
        self.assertIn('data-layout-card', source)
        self.assertIn("managementBody.append(local,globalCard,copy,restore);tools.append(managementBody)", source)
        self.assertIn("spacingGlobalSnapshot(spacingRead())", source)
        self.assertIn("spacingGlobalApply(spacingRead(),profile)", source)
        self.assertIn("spacingPageProfileKey(spacingDevice,spacingScope,slot)", source)
        self.assertNotIn("panel.append(danger)", source)

    def test_management_cards_fit_and_preview_uses_available_space(self):
        css = (ROOT / "app" / "static" / "ui.css").read_text(encoding="utf-8")
        self.assertIn('.spacingStudio .spacingManagement[data-layout-management="unified"] .spacingManagementBody{grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}', css)
        self.assertIn('.spacingStudio.spacingCompactStudio .spacingWorkspace>.spacingFoldBody{gap:3px}', css)
        self.assertIn('.spacingStudio.spacingCompactStudio .spacingEditorGrid{padding-bottom:0}', css)
        self.assertIn('.spacingStudio .spacingManagement[data-layout-management="unified"]{padding:0 12px 3px}', css)
        self.assertIn('.spacingManagementCard[data-layout-card="restore"]{grid-column:1/-1}', css)
        self.assertIn('.spacingRestoreActions>button{min-height:31px', css)
        self.assertIn('.spacingCompactStudio .layoutPreviewStage{width:100%;height:min(82dvh,1100px);min-height:420px;', css)


if __name__ == "__main__":
    unittest.main()
