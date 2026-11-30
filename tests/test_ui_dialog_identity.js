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
assert.ok(ui.includes("layoutKey='contentFit.v6.'"), 'fixed geometry uses a fresh schema instead of restoring old auto-fit geometry');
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
assert.ok(css.includes('dialog.windowedDialog.decisionDialog[open]>.decisionShell>.decisionBody{flex:1 1 0!important;max-height:none;min-height:0;overflow:auto}'), 'long decision messages scroll within the fixed window');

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


const enhanceStart=ui.indexOf('function enhanceDialogWindow(');
const enhanceEnd=ui.indexOf('function prepareDialog(',enhanceStart);
const chromeCode=ui.slice(enhanceStart,enhanceEnd);
assert.ok(chromeCode.includes("const decision=d.classList.contains('decisionDialog')"));
assert.ok(chromeCode.includes("if(!decision){bar.append(caption,fit,maximize);bar.append(closeButton);d.prepend(bar);}"), 'decision dialog keeps its original header and close button');
assert.ok(!chromeCode.includes('function boundsAuto('), 'manual drag and resize must use fixed geometry');
assert.ok(chromeCode.includes("const saved=uiPreference(layoutKey,null)"), 'old adaptive window sizes must not be restored');
assert.ok(chromeCode.includes("function restoreDefault()"), 'reset restores the fixed default size');
assert.ok(ui.includes("p.dialogMode='fixed'"), 'old auto preference is normalized');
assert.ok(!ui.includes("select('默认窗口模式'"), 'obsolete adaptive setting is removed');
assert.ok(css.includes('grid-template-rows:minmax(0,1fr) auto;flex:1 1 0!important;gap:0!important'), 'IP group body and footer use adjacent grid rows');
assert.ok(ui.includes("path.setAttribute('stroke-width','1')"), 'window icons have consistent one-pixel strokes');
assert.ok(ui.includes("dialogWindowIcon(closeButton,'close')")&&ui.includes("dialogWindowIcon(maximize,'restore')"), 'close and maximize use CSP-safe inline SVG');
assert.ok(css.includes('.dialogWindowMax>svg{display:block!important'), 'inline SVG icons are visible');
assert.ok(!css.includes('--window-icon:url("data:'), 'no CSP-blocked icon mask remains');
assert.ok(css.includes('.fmAddress .fmCopyPath{display:grid!important;opacity:1!important'), 'SSH copy is always visible');
assert.ok(ui.includes("grid.append(settings);if(checks)")&&!ui.includes("group('行为与保护',checks)"), 'runtime settings share one grid');
const unified = fs.readFileSync('app/static/unified-sync.js','utf8');
assert.ok(unified.includes("const save=button('完成',async()=>")&&unified.includes("notice('任务已保存');}finally{save.disabled=false;}},'primary');footer.append(save);"), 'unified task editor has only the completion action');
assert.ok(chromeCode.includes("cancel.click()")&&chromeCode.includes("d.append(actions)"), 'read group cancellation and footer remain functional');
console.log('UI dialog sizing, title-bar controls, archive settings, and SSH breadcrumb regression tests passed');
