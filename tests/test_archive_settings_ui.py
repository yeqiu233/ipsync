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
        self.assertIn("body.append(taskConfigCard('备份设置',archiveSettingsTiles))", SOURCE)
        self.assertIn("if(!archiveSettingsTiles?.isConnected)return", SOURCE)


    def test_settings_tiles_are_mounted_before_the_initial_render(self):
        mount = SOURCE.index("body.append(taskConfigCard('备份设置',archiveSettingsTiles));")
        render = SOURCE.index("drawArchiveSettingsTiles();", mount)
        self.assertLess(mount, render, "the four settings buttons must be rendered only after their container is attached")
        self.assertIn("taskConfigCard('备份设置',archiveSettingsTiles)", SOURCE)
        self.assertNotIn("备份与上传设置", SOURCE)
        self.assertNotIn("点击下方卡片打开独立设置窗口", SOURCE)

    def test_original_options_and_multi_target_data_remain_connected_to_save(self):
        for token in (
            "policy.i.value", "keepCount.i.value", "keepDays.i.value", "retries.i.value",
            "fileMode.i.value", "level.i.value", "excludes.i.value",
            "extras.map(x=>x.read())", "before.i.value", "afterCompress.i.value",
            "after.i.value", "failure.i.value", "hookTimeout.i.value",
        ):
            with self.subTest(token=token):
                self.assertIn(token, SOURCE)
        self.assertIn("extras.length>=4", SOURCE)
        self.assertNotIn("resume.i.checked", SOURCE)
        self.assertNotIn("备份校验方式", SOURCE)
        self.assertIn("全部校验成功后才执行源端自动清理", SOURCE)

    def test_archive_prechecks_removed_without_changing_sync_protection(self):
        for token in ("openArchiveSentinels", "源文件最短稳定时间", "压缩前按文件元数据检测变化", "内容未变化且已有完整备份时跳过上传"):
            self.assertNotIn(token,SOURCE)
        self.assertIn("存储哨兵检测",SOURCE)
        self.assertIn("文件最短稳定时间（秒，0关闭）",SOURCE)

    def test_compact_tiles_reflow_only_on_mobile(self):
        self.assertIn(".modernUnifiedDialog .archiveSettingsTiles", STYLE)
        self.assertRegex(STYLE, r"@media\s*\(max-width:650px\)\s*\{\.modernUnifiedDialog \.archiveSettingsTiles\{grid-template-columns:1fr\}\}")
        self.assertIn("body{min-width:1280px!important;overflow-x:auto!important}", STYLE)
        self.assertIn("body{min-width:0!important;overflow-x:auto}", STYLE)


class SyncSettingsDialogTests(unittest.TestCase):
    def test_all_sync_options_are_classified(self):
        for title in ('同步规则','监听与校验','传输与重试','历史与恢复','批量删除保护','文件排除规则','多端同步组（选填）','VPS 同步执行命令（高级）'):
            self.assertIn("['"+title+"'", SOURCE)
        self.assertIn("inside.append(intro,content)",SOURCE)
        self.assertIn("i.disabled=!allow",SOURCE)
        self.assertIn("gate(remoteWatch,cap.remoteWatch,false",SOURCE)
        self.assertIn("gate(syncResume,cap.resume,false",SOURCE)
        self.assertIn("gate(blockDelta,cap.delta,false",SOURCE)
        self.assertIn("gate(fields.file_workers,cap.workers,1",SOURCE)
        self.assertIn("gate(protectRecycle,cap.deleteProtection,false",SOURCE)
        self.assertIn("ep.onChange(()=>refreshSyncOptions())",SOURCE)
        self.assertIn("body.append(taskConfigCard('同步设置',tiles))",SOURCE)
        self.assertNotIn("syncCapabilitySummary",SOURCE)
        self.assertIn("min-height:48px;height:auto",STYLE)

    def test_sync_management_dialogs(self):
        for label in ("同步管理","冲突管理中心","删除计划","文件级同步明细","同步健康检测","暂停本轮传输","保留所有不同版本","查看文本差异"):
            self.assertIn(label,SOURCE)
        for action in ("conflict_list","conflict_detail","conflict_apply","retry_file","sync_details","sync_health","delete_plan","stop_transfer"):
            self.assertIn("call('"+action+"'",SOURCE)

    def test_oneway_management(self):
        for label in ("一源多目标（选填）","目标端变化处理","单向同步运行统计","查看目标冲突"):
            self.assertIn(label,SOURCE)
        for action in ("oneway_stats","fanout_retry","fanout_conflict_list","fanout_conflict_detail","fanout_conflict_apply"):
            self.assertIn("call('"+action+"'",SOURCE)

    def test_frontend_capability_matrix(self):
        import subprocess
        start=SOURCE.index(' function syncCapabilities(')
        end=SOURCE.index(' const states=',start)
        code=SOURCE[start:end]+"""
const assert=require('node:assert/strict');
let c=syncCapabilities('oneway',['local','sftp'],true,true,false);
assert.equal(c.remoteWatch,false);
assert.equal(c.resume,true);
assert.equal(c.hooks,false);
c=syncCapabilities('oneway',['sftp','local'],true,true,false);
assert.equal(c.remoteWatch,true);
assert.equal(c.resume,false);
assert.equal(c.delta,true);
c=syncCapabilities('twoway',['sftp','local','sftp'],true,false,false);
assert.equal(c.group,true);
assert.equal(c.remoteWatch,true);
assert.equal(c.workers,false);
assert.equal(c.hooks,false);
c=syncCapabilities('twoway',['sftp','sftp'],true,true,true);
assert.equal(c.remoteWatch,false);
assert.equal(c.moves,true);
c=syncCapabilities('oneway',['local','github','sftp'],true,false,false);
assert.equal(c.group,false);
assert.equal(c.resume,true);
assert.equal(c.workers,false);
assert.equal(c.hooks,false);
c=syncCapabilities('oneway',['local','github'],true,false,false);
assert.equal(c.writeRate,false);
assert.equal(c.delta,false);
assert.equal(c.resume,false);
"""
        subprocess.run(['node','-e',code],check=True)


if __name__ == "__main__":
    unittest.main()
