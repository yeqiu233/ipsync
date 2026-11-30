'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ui = fs.readFileSync('app/static/ui.js', 'utf8');
const terminal = fs.readFileSync('app/static/terminal.js', 'utf8');
const server = fs.readFileSync('app/static/server-settings.js', 'utf8');
const instances = fs.readFileSync('app/static/instances.js', 'utf8');
const css = fs.readFileSync('app/static/ui.css', 'utf8');
const start = ui.indexOf('function uiLayoutHash(');
const end = ui.indexOf('function uiValidRect(', start);
assert.ok(start >= 0 && end > start, 'window identity helpers must exist');
const helpers = new Function(ui.slice(start, end) + '\nreturn {uiDialogKey, uiPreviousDialogKey};')();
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
assert.ok(ui.includes("layoutKey='contentFit.v5.'"), 'new shared keys use the current layout schema');
assert.ok(ui.includes("legacyLayoutKey='contentFit.v4.'"), 'old individual layouts can be migrated');
const taskEditor = ui.slice(ui.indexOf('function openTaskEditor'), ui.indexOf('function attachTaskBody'));
assert.ok(taskEditor.indexOf("d.classList.add('modernTaskDialog'") < taskEditor.indexOf('showDialog(d)'), 'task subtype classes are set before the dialog is opened');
const editorModal = ui.slice(ui.indexOf('function editorModal('), ui.indexOf('function editorField(', ui.indexOf('function editorModal(')));
assert.ok(editorModal.indexOf('d.classList.add(...classes)') < editorModal.indexOf('d.showModal()'), 'editor modal semantic classes are applied before opening');
assert.ok(ui.includes("false,'groupManagerDialog'"), 'group manager uses a shared semantic type');
assert.ok(ui.includes("false,'connectionTestDialog'"), 'WebDAV and GitHub connection tests share one semantic type');
assert.ok(ui.includes("false,'fmShareDialog'"), 'file sharing uses a shared semantic type');
assert.ok(ui.includes("false,'fmRemoteUploadDialog'"), 'remote upload uses a shared semantic type');
assert.ok(server.includes("false,'serverEditDialog'"), 'server editor uses a shared semantic type');
assert.ok(instances.includes("false,'instanceManagerDialog'"), 'instance manager uses a shared semantic type');
assert.ok(terminal.includes("false,'terminalCommandDialog'"), 'terminal command editor uses a shared semantic type');
const decisionFit = css.slice(css.lastIndexOf('/* V1.12.66 · confirmation dialogs must size to their content'));
assert.ok(decisionFit.includes('>.decisionShell{') && decisionFit.includes('flex:0 0 auto;'), 'confirmation shell must not stretch to the dialog max height');
assert.ok(decisionFit.includes('>.decisionShell>.decisionBody{') && decisionFit.includes('flex:0 1 auto;'), 'confirmation body must size to its content and only scroll when necessary');
assert.ok(decisionFit.includes('max-height:calc(var(--dialog-vh,100dvh) - 190px)'), 'long confirmation messages remain scrollable within the viewport');

const crumbStart = ui.indexOf('function fmCrumbs()');
const crumbEnd = ui.indexOf('function fmDrawConnections()', crumbStart);
const crumbCode = ui.slice(crumbStart, crumbEnd);
assert.ok(crumbCode.includes("$('fmAddressInput').hidden=true;nav.hidden=false;"), 'SSH file manager must show clickable breadcrumb navigation');
assert.ok(crumbCode.includes("button(part,()=>fmNavigate(p),'fmCrumb')"), 'each path segment must navigate to its folder');
const addressStart = ui.indexOf('function editAddress()');
const addressEnd = ui.indexOf('fmBindContextGestures', addressStart);
const addressCode = ui.slice(addressStart, addressEnd);
assert.ok(addressCode.includes("function finishAddress(){ $('fmAddressInput').hidden=true;$('fmBreadcrumb').hidden=false;"), 'editing a path must return to breadcrumb mode on blur or Enter');
assert.ok(addressCode.includes("address.insertBefore(history,$('fmCopyPath'))"), 'SSH path history stays before the copy control at the far right');
const sshAddressCss = css.slice(css.lastIndexOf('/* V1.12.67 · SSH file manager restores clickable breadcrumbs'));
assert.ok(sshAddressCss.includes('.fmCopyPath{display:grid!important;opacity:0;'), 'SSH copy button is available but hidden until hover');
assert.ok(sshAddressCss.includes('.fmAddress:hover .fmCopyPath'), 'hovering the address reveals the copy button');
assert.ok(sshAddressCss.includes('@media(hover:none)'), 'touch devices keep the copy button visible');

console.log('UI dialog, intrinsic sizing, and SSH breadcrumb regression tests passed');
