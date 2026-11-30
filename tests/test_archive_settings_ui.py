import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "static" / "unified-sync.js").read_text(encoding="utf-8")
STYLE = (ROOT / "app" / "static" / "ui.css").read_text(encoding="utf-8")


class ArchiveSettingsDialogTests(unittest.TestCase):
    def test_four_settings_are_click_to_open_in_requested_order(self):
        expected = [
            "备份与上传策略",
            "压缩与传输优化",
            "多目标上传（选填）",
            "VPS 备份执行命令（高级）",
        ]
        positions = [SOURCE.index("['" + name + "'") for name in expected]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("openArchiveSettingsDialog('备份与上传策略'", SOURCE)
        self.assertIn("openArchiveSettingsDialog('压缩与传输优化'", SOURCE)
        self.assertIn("openArchiveSettingsDialog('多目标上传（选填）'", SOURCE)
        self.assertIn("openArchiveSettingsDialog('VPS 备份执行命令（高级）'", SOURCE)
        self.assertIn("taskSettingButton(title,summary,open,icon)", SOURCE)
        self.assertIn("body.append(archiveSettingsHeading,archiveSettingsTiles)", SOURCE)
        self.assertIn("if(!archiveSettingsTiles?.isConnected)return", SOURCE)


    def test_settings_tiles_are_mounted_before_the_initial_render(self):
        mount = SOURCE.index("body.append(archiveSettingsHeading,archiveSettingsTiles);")
        render = SOURCE.index("drawArchiveSettingsTiles();", mount)
        self.assertLess(mount, render, "the four settings buttons must be rendered only after their container is attached")
        self.assertIn("archiveSettingsSectionHead", SOURCE)
        self.assertIn("备份与上传设置", SOURCE)

    def test_original_options_and_multi_target_data_remain_connected_to_save(self):
        for token in (
            "policy.i.value", "keepCount.i.value", "keepDays.i.value", "retries.i.value",
            "fileMode.i.value", "level.i.value", "resume.i.checked", "excludes.i.value",
            "extras.map(x=>x.read())", "before.i.value", "afterCompress.i.value",
            "after.i.value", "failure.i.value", "hookTimeout.i.value",
        ):
            with self.subTest(token=token):
                self.assertIn(token, SOURCE)
        self.assertIn("extras.length>=4", SOURCE)
        self.assertIn("全部校验成功后才执行源端自动清理", SOURCE)

    def test_compact_tiles_adapt_to_mobile(self):
        self.assertIn(".modernUnifiedDialog .archiveSettingsTiles", STYLE)
        self.assertIn("@media(max-width:650px){.modernUnifiedDialog .archiveSettingsTiles{grid-template-columns:1fr}}", STYLE)


if __name__ == "__main__":
    unittest.main()
