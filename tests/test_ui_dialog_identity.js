'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = fs.readFileSync('app/static/ui.js', 'utf8');
const start = source.indexOf('function uiLayoutHash(');
const end = source.indexOf('function uiValidRect(', start);
assert.ok(start >= 0 && end > start, 'window identity helpers must exist');
const helpers = new Function(source.slice(start, end) + '\nreturn {uiDialogKey, uiPreviousDialogKey};')();
const dialog = (classes, title, dialogKind = '') => ({
  classList: classes,
  dataset: dialogKind ? {dialogKind} : {},
  querySelector: () => ({textContent: title}),
  getAttribute: () => null,
});
const syncA = dialog(['recordDialog', 'taskSettingsDialog', 'modernTaskDialog', 'syncTaskDialog'], '同步任务 A');
const syncB = dialog(['recordDialog', 'taskSettingsDialog', 'modernTaskDialog', 'syncTaskDialog'], '同步任务 B');
const dnsA = dialog(['recordDialog', 'taskSettingsDialog', 'modernTaskDialog', 'dnsTaskDialog'], 'DNS 任务 A');
const dnsB = dialog(['recordDialog', 'taskSettingsDialog', 'modernTaskDialog', 'dnsTaskDialog'], 'DNS 任务 B');
assert.equal(helpers.uiDialogKey(syncA), helpers.uiDialogKey(syncB), 'all sync task editors share one window layout');
assert.equal(helpers.uiDialogKey(dnsA), helpers.uiDialogKey(dnsB), 'all DNS task editors share one window layout');
assert.notEqual(helpers.uiDialogKey(syncA), helpers.uiDialogKey(dnsA), 'sync and DNS editors keep separate layouts');
assert.notEqual(helpers.uiPreviousDialogKey(syncA), helpers.uiPreviousDialogKey(syncB), 'legacy per-task keys remain distinguishable for migration');
const groupA = dialog(['externalEditorDialog', 'groupManagerDialog'], '管理同步分组');
const groupB = dialog(['externalEditorDialog', 'groupManagerDialog'], '管理 DNS 分组');
assert.equal(helpers.uiDialogKey(groupA), helpers.uiDialogKey(groupB), 'shared group-manager component ignores dynamic titles');
const schedule = dialog(['externalEditorDialog', 'taskOptionDialog', 'scheduleOptionDialog'], '定时设置');
const output = dialog(['externalEditorDialog', 'taskOptionDialog', 'outputOptionDialog', 'outputLayoutV122'], '输出组合');
assert.notEqual(helpers.uiDialogKey(schedule), helpers.uiDialogKey(output), 'different modal subtypes do not share geometry');
const mediaVideo = dialog(['externalEditorDialog', 'fmMediaDialog'], '视频预览');
const mediaAudio = dialog(['externalEditorDialog', 'fmMediaDialog'], '音频预览');
assert.notEqual(helpers.uiDialogKey(mediaVideo), helpers.uiDialogKey(mediaAudio), 'media preview subtypes remain distinct');
assert.ok(source.includes("layoutKey='contentFit.v5.'"), 'new shared keys use the current layout schema');
assert.ok(source.includes("legacyLayoutKey='contentFit.v4.'"), 'old individual layouts can be migrated');
const taskEditor = source.slice(source.indexOf('function openTaskEditor'), source.indexOf('function attachTaskBody'));
assert.ok(taskEditor.indexOf("d.classList.add('modernTaskDialog'") < taskEditor.indexOf('showDialog(d)'), 'task subtype classes are set before the dialog is opened');
for (const marker of [
  "false,'groupManagerDialog'", "false,'fmShareDialog'", "false,'fmRemoteUploadDialog'",
  "false,'serverEditDialog'", "false,'instanceManagerDialog'", "false,'terminalCommandDialog'"
]) assert.ok(source.includes(marker) || [filesMarker(marker)].length === 0, 'semantic editor classes are passed before showModal');
function filesMarker(marker) { return marker; }
console.log('UI dialog identity regression tests passed');
