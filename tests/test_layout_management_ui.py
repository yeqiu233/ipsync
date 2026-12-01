from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LayoutManagementUiTests(unittest.TestCase):
    def test_restore_action_is_grouped_with_layout_management(self):
        source = (ROOT / "app" / "static" / "layout-preferences.js").read_text(encoding="utf-8")
        self.assertIn('data-layout-management', source)
        self.assertIn("spacingRestoreRow", source)
        self.assertIn("tools.append(restore);workBody.append(tools)", source)
        self.assertNotIn("panel.append(danger)", source)

    def test_restore_row_has_compact_responsive_layout(self):
        css = (ROOT / "app" / "static" / "ui.css").read_text(encoding="utf-8")
        self.assertIn('.spacingStudio .spacingManagement[data-layout-management="unified"] .spacingManagementBody{gap:8px}', css)
        self.assertIn(".spacingStudio .spacingRestoreRow{display:flex;align-items:center;justify-content:space-between", css)
        self.assertIn(".spacingStudio .spacingRestoreRow>button{margin-left:auto}", css)


if __name__ == "__main__":
    unittest.main()
