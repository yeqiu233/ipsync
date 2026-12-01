from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LayoutManagementUiTests(unittest.TestCase):
    def test_restore_action_is_grouped_with_layout_management(self):
        source = (ROOT / "app" / "static" / "layout-preferences.js").read_text(encoding="utf-8")
        self.assertIn('data-layout-management', source)
        self.assertIn("data-layout-card", source)
        self.assertIn("managementBody.append(local,copy,restore);tools.append(managementBody)", source)
        self.assertNotIn("panel.append(danger)", source)

    def test_restore_row_has_compact_responsive_layout(self):
        css = (ROOT / "app" / "static" / "ui.css").read_text(encoding="utf-8")
        self.assertIn('.spacingStudio .spacingManagement[data-layout-management="unified"] .spacingManagementBody{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}', css)
        self.assertIn('padding:4px 12px 9px', css)
        self.assertIn('.spacingStudio.spacingCompactStudio .spacingWorkspace>.spacingFoldBody{gap:3px}', css)
        self.assertIn('.spacingStudio.spacingCompactStudio .spacingEditorGrid{padding-bottom:0}', css)
        self.assertIn('.spacingStudio .spacingManagement[data-layout-management="unified"]{padding:0 12px 3px}', css)
        self.assertIn('@container spacing-editor (max-width:1050px)', css)
        self.assertIn('.spacingManagementCard[data-layout-card="restore"]{grid-column:1/-1}', css)
        self.assertIn('.spacingRestoreActions>button{min-height:31px', css)


if __name__ == "__main__":
    unittest.main()
