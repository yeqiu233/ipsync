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


const enhanceStart = ui.indexOf('function enhanceDialogWindow(');
const restoreStart = ui.indexOf('d.uiRestoreLayout=()=>', enhanceStart);
const restoreEnd = ui.indexOf('function autoFit()', restoreStart);
const restoreLogic = ui.slice(restoreStart, restoreEnd);
const boundsAutoStart = ui.indexOf('function boundsAuto(');
const boundsAutoEnd = ui.indexOf('function reset()', boundsAutoStart);
const boundsAutoCode = ui.slice(boundsAutoStart, boundsAutoEnd);
assert.ok(boundsAutoCode.includes('const actualHeight=Math.min(d.getBoundingClientRect().height,maxH)'), 'content-fit dialogs must measure their rendered height before clamping vertical position');
assert.ok(boundsAutoCode.includes('vh-actualHeight-8'), 'content-fit dialogs must remain vertically draggable when max-height spans the viewport');
assert.ok(boundsAutoCode.includes('maxHeight:maxH'), 'content-fit dialogs must retain their max-height separately from rendered height');
assert.ok(restoreLogic.includes("if(d.classList.contains('decisionDialog'))"), 'confirmation dialogs must ignore stale fixed-height window layouts');
assert.ok(restoreLogic.includes('boundsAuto(saved.maximized?natural.x:r.x'), 'confirmation dialogs must restore using content-driven height even after an old maximized layout');
const toggleStart = ui.indexOf('function toggle(){', restoreEnd);
const toggleEnd = ui.indexOf('maximize.addEventListener', toggleStart);
assert.ok(ui.slice(toggleStart, toggleEnd).includes("boundsAuto(old.x,old.y,old.width,innerHeight-16)"), 'restoring a maximized confirmation must return to content-fit height');
const moveStart = ui.indexOf('function move(e)', toggleEnd);
const moveEnd = ui.indexOf('function finish(e,apply)', moveStart);
assert.ok(ui.slice(moveStart, moveEnd).includes("d.classList.contains('decisionDialog'))boundsAuto"), 'resizing a confirmation may change width but must keep height content-driven');
assert.ok(ui.slice(moveStart, moveEnd).includes('applied?.maxHeight||r.height'), 'dragging an auto-fit dialog must reuse its maximum height, not its viewport-sized clamp height');
const resizeStart = ui.indexOf('const onResize=()=>', enhanceStart);
const resizeEnd = ui.indexOf('const finishOutside=', resizeStart);
assert.ok(ui.slice(resizeStart, resizeEnd).includes('applied.maxHeight||applied.height'), 'auto-fit dialogs must preserve their max-height after viewport resize');


const chromeStart = ui.indexOf('function enhanceDialogWindow(');
const chromeEnd = ui.indexOf('const baseLayoutKey=uiDialogKey(d)', chromeStart);
const chromeCode = ui.slice(chromeStart, chromeEnd);
assert.ok(chromeCode.includes("const bar=el('div',undefined,'dialogWindowBar'),caption=el('div',undefined,'dialogWindowCaption')"), 'dialog title bar omits visible drag text and grip icon');
assert.ok(!chromeCode.includes('dialogWindowDrag')&&!chromeCode.includes('拖动窗口'), 'drag affordance is communicated by the title-bar cursor rather than extra text or an icon');
assert.ok(chromeCode.includes("const heading=originalHead?.querySelector('h1,h2,h3')||d.querySelector('h1,h2,h3')"), 'every dialog discovers its title from the existing header or first content heading');
assert.ok(chromeCode.includes("titleBlock.classList.add('dialogWindowTaskCaption')")&&chromeCode.includes('caption.append(titleBlock)'), 'all dialog titles and subtitles move into the shared title bar');
assert.ok(chromeCode.includes("d.querySelector('.taskSettingsHeader,.qualityDialogHead,.linkModalHeader,.fileManagerHeader,.fileWorkspaceHeader,.dnsAuditHeader,.externalEditorHead,.recordGroupHeader,.decisionHead,.ipgHeader,.fmTransferHead,.updateDialog>.heading')"), 'unified-sync and feature dialogs use the same title-bar extraction');
assert.ok(chromeCode.includes("if(!caption.childNodes.length&&d.getAttribute('aria-label'))"), 'dialogs without a visible heading use their accessible title');
assert.ok(chromeCode.includes('bar.append(caption,fit,maximize)'), 'title remains on the left and window controls remain on the right');
assert.ok(chromeCode.includes("classList.add('dialogWindowMax','dialogWindowClose')"), 'existing header close buttons move into the shared window controls');
assert.ok(chromeCode.includes('bar.append(closeControl)'), 'close button is placed beside maximize and content-fit controls');
assert.ok(chromeCode.includes("关闭(?:窗口|弹窗)?")&&chromeCode.includes(String.raw`close(?:\s+window)`), 'Chinese and English close-button labels are promoted into the shared title bar');
assert.ok(chromeCode.includes("parent.children.length<=4&&!parent.querySelector('button,input,select,textarea,a,[contenteditable]')"), 'simple heading wrappers are moved intact so title and subtitle stay together');
assert.ok(chromeCode.includes('originalHead.remove()'), 'empty original header rows are removed after their title is moved');
assert.ok(css.includes('.dialogWindowTaskCaption h1,.dialogWindowTaskCaption h2,.dialogWindowTaskCaption h3') && css.includes('.dialogWindowTaskCaption p'), 'all dialog titles and subtitles have compact title-bar typography');
assert.ok(css.includes('.dialogWindowMax{display:grid;place-items:center;width:34px'), 'window controls use larger, aligned hit areas');
assert.ok(css.includes('dialog.windowedDialog>.dialogWindowBar{display:flex;min-height:32px'), 'mobile dialogs keep the close control visible in the title bar');

console.log('UI dialog sizing, title-bar controls, archive settings, and SSH breadcrumb regression tests passed');
