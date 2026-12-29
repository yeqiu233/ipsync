'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ui = fs.readFileSync('app/static/ui.js', 'utf8');
const terminal = fs.readFileSync('app/static/terminal.js', 'utf8');
const server = fs.readFileSync('app/static/server-settings.js', 'utf8');
const instances = fs.readFileSync('app/static/instances.js', 'utf8');
const css = fs.readFileSync('app/static/ui.css', 'utf8');
const layoutPreview = fs.readFileSync('app/static/layout-preview.js', 'utf8');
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
const deleteConfirm = dialog(['decisionDialog'], '确认彻底删除');
deleteConfirm.dataset.tone='danger';
const deleteAgain = dialog(['decisionDialog','windowedDialog','dialogSized'], '确认彻底删除');
deleteAgain.dataset.tone='danger';
const otherConfirm = dialog(['decisionDialog'], '确认移入回收站');
otherConfirm.dataset.tone='danger';
const renamePrompt = dialog(['decisionDialog'], '确认彻底删除');
renamePrompt.dataset={tone:'danger',decisionPrompt:'true'};
assert.equal(helpers.uiDialogKey(deleteConfirm), helpers.uiDialogKey(deleteAgain), 'delete confirmation remembers independent geometry across openings');
assert.notEqual(helpers.uiDialogKey(deleteConfirm), helpers.uiDialogKey(otherConfirm), 'different confirmation actions have separate geometry');
assert.notEqual(helpers.uiDialogKey(deleteConfirm), helpers.uiDialogKey(renamePrompt), 'prompt and confirm layouts do not collide');
assert.notEqual(helpers.uiDialogKey(deleteConfirm), helpers.uiDialogKey(dialog(['decisionDialog'], '确认彻底删除')), 'danger and info confirmation layouts are distinct');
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
assert.ok(!chromeCode.includes('if(decision||!readSystemPreferences().rememberWindows)')&&!chromeCode.includes('if(!desktop()||decision)return'), 'confirmation dialogs participate in normal layout persistence and restoration');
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
assert.ok(chromeCode.includes("d.dispatchEvent(new Event('cancel'")&&chromeCode.includes("d.append(actions)")&&ui.includes("已创建的 DNS 记录会保留；确定放弃分组设置？"), 'read group title-bar close goes through the existing cancel guard');
assert.ok(!css.includes('.taskRunSwitchGrid>:only-child{grid-column:1/-1}'), 'single switch must not span both columns');
assert.ok(css.includes('>:is(.taskSettingTiles,.taskRunSwitchGrid)>*{grid-column:auto!important'), 'each runtime setting occupies exactly one grid cell');
assert.ok(css.includes(':is(#help-category-appearance,#help-category-navigation) .systemPrefGrid{align-items:stretch;grid-auto-rows:1fr}'), 'appearance and navigation rows share equal heights');
assert.ok(css.includes('#help-category-windows .systemPrefSizes{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))'), 'desktop window size cards are arranged in three columns');
assert.ok(crumbCode.includes("const home=button(ssh?'根目录'")&&crumbCode.includes("()=>fmNavigate(''),'fmCrumb'"), 'SSH root label is independent of server name and remains clickable');
// Verify real preference normalization, including upgrading older stored defaults without discarding customized sizes.
const prefStart=ui.indexOf('const systemDefaults=');
const prefEnd=ui.indexOf('function readSystemPreferences()',prefStart);
const normalize=new Function('const systemFonts={default:"default"};const titles={overview:""};const normalizeView=()=> "overview";'+ui.slice(prefStart,prefEnd)+';return normalizeSystemPreferences;')();
const oldDefaults={largeWidth:1360,largeHeight:960,outputWidth:1360,outputHeight:1100,workspaceWidth:1200,workspaceHeight:850,mediumWidth:1060,mediumHeight:800,normalWidth:900,normalHeight:720,fileWidth:1800,fileHeight:2400};
const compactDefaults={largeWidth:1060,largeHeight:800,outputWidth:1060,outputHeight:760,workspaceWidth:960,workspaceHeight:680,mediumWidth:880,mediumHeight:650,normalWidth:680,normalHeight:520,fileWidth:960,fileHeight:660};
for(const [key,value] of Object.entries(compactDefaults)){
  assert.equal(normalize({})[key],value,'new installs use compact dimensions');
  assert.equal(normalize(oldDefaults)[key],value,'legacy built-in dimensions migrate');
}
assert.equal(normalize({...oldDefaults,largeWidth:1180}).largeWidth,1180,'custom sizes survive upgrade');
assert.equal(normalize({windowDefaultsRevision:2,largeWidth:1360}).largeWidth,1360,'explicitly selected old size remains valid after migration');
assert.equal(normalize(oldDefaults).windowDefaultsRevision,2);
for(const value of [15,37,1000])assert.equal(normalize({pageSize:value}).pageSize,value);
for(const value of [0,1001,1.5,true,'15'])assert.equal(normalize({pageSize:value}).pageSize,20);
assert.ok(css.includes('var(--system-dialog-large-width,1060px)'));
assert.ok(css.includes('var(--system-dialog-file-width,960px)'));
const updateJS=fs.readFileSync('app/static/system-update.js','utf8');
const updateHTML=fs.readFileSync('app/static/index.html','utf8');
assert.ok(ui.includes("if(options.update)d.classList.add('updateConfirmDialog')"), 'upgrade confirmation has separate compact layout');
assert.ok(css.includes('dialog.windowedDialog.updateConfirmDialog[open]:not(.dialogSized){width:min(480px'), 'compact upgrade geometry is explicit');
assert.ok(updateJS.includes('notes:systemUpdate.release_notes'), 'confirmation receives latest release notes');
assert.ok(updateHTML.includes('id="updateReleaseList"'), 'update panel includes release notes');
assert.ok(ui.includes("api('/api/ui-preferences',{action:'save',changes:batch})"), 'display changes persist on the authenticated server');
assert.ok(ui.includes("response.settings===null&&Object.keys(legacy).length"), 'empty browser does not overwrite migrated preferences');
assert.ok(ui.includes("applySharedDisplayPreferences({...response.settings,...displayPending})"), 'server preferences win over stale local caches');
assert.ok(ui.includes("await Promise.allSettled([displayPreferencesReady,uiWindowLayoutsReady]);"), 'layout preferences settle before initial configuration');
assert.ok(ui.includes("controller.abort(),15000"), 'initial reads are bounded');
assert.ok(ui.includes("displayPreferencesReady.then(()=>{refresh().catch(fail);logs().catch(fail);});"), 'status starts after shared preferences, independently of configuration');
assert.ok(ui.includes("if(viewRequest===navigationAtStart)"), 'do not override user navigation during startup');
assert.ok(ui.includes("await resetSharedDisplay('reset')")&&ui.includes("await resetSharedDisplay('clear_pages')"), 'reset actions update the server');
assert.ok(ui.includes("migrationServerUI=new Set(['uiPrefs','uiLayout','terminalPrefs','terminalFunctions'])"));
assert.ok(ui.includes("await flushMigrationPreferences()"));
assert.ok(ui.includes("migrationServerUIData(k,bundle.sections[k])"));
for(const section of ['uiLayout','layoutDevice','taskPlans','taskGroups','configFolds','unified'])assert.ok(ui.includes("['"+section+"',"),'migration UI includes '+section);
assert.ok(ui.includes("response.authoritative===true"));
assert.ok(terminal.includes("queueDisplayPreferences(terminalPreferenceParts(prefs))"));

const pagerStart=ui.indexOf('function paginateRendered(root)'),pagerEnd=ui.indexOf('function selectOverviewPage(',pagerStart);
assert.ok(pagerStart>=0&&pagerEnd>pagerStart);
const simulatePager=new Function('note','count',`
const make=(className='',text='')=>({className,textContent:text,childNodes:[],classList:{contains:k=>className.split(' ').includes(k),add:k=>className+=' '+k},append(...items){for(const i of items){if(i.parent)i.parent.childNodes.splice(i.parent.childNodes.indexOf(i),1);i.parent=this;this.childNodes.push(i);}},matches:()=>true});
const root={id:'statusList',dataset:{pagerNote:note},children:Array.from({length:count},()=>make('stateRow')),nextElementSibling:null,after(p){this.nextElementSibling=p;p.replaceWith=n=>this.after(n);p.remove=()=>this.nextElementSibling=null;}};
const state={page:1,size:5};
const getSharedPageState=()=>state,pageSlice=(rows,s)=>rows.slice((s.page-1)*s.size,s.page*s.size),el=(tag,text,cls)=>make(cls,text),listPager=(total,s,redraw)=>{const p=make('listPager');p.append(make('control','共 '+total+' 条'));p.redraw=redraw;return p;};
`+ui.slice(pagerStart,pagerEnd)+'return {root,state,draw:()=>paginateRendered(root)};');
for(const [id,note] of [['statusList','手动同步强制读取源表格，仍执行全局去重。'],['dnsStatusList','筛选 IP 数为本次选中数量；无记录时保护原 DNS，具体原因见历史记录。']]){
 assert.ok(updateHTML.includes('id="'+id+'" aria-live="polite" data-pager-note="'+note+'"'));
 const m=simulatePager(note,6);m.draw();
 assert.equal(m.root.nextElementSibling.childNodes[0].childNodes[1].textContent,note);
 assert.equal(m.root.nextElementSibling.childNodes[1].childNodes[0].textContent,'共 6 条');
 m.state.page=2;m.root.nextElementSibling.redraw();assert.equal(m.root.children.filter(r=>!r.hidden).length,1);
 m.draw();assert.equal(m.root.nextElementSibling.childNodes.length,2);
 const empty=simulatePager(note,0);empty.draw();assert.equal(empty.root.nextElementSibling.childNodes[1].childNodes[0].textContent,'共 0 条');
}
const plain=simulatePager(undefined,0);plain.draw();assert.equal(plain.root.nextElementSibling,null);
assert.ok(css.includes('>.stateRow{min-height:48px;padding-block:5px}'), 'default overview row size remains the V1.13.9 baseline');

const storageStart=ui.indexOf('function fmStoredConnection('),storageEnd=ui.indexOf('function createFileController(',storageStart);
const openStart=ui.indexOf('async function openStorageManager(force=false)'),openEnd=ui.indexOf('async function fmSelectConnection(',openStart);
assert.ok(storageStart>=0&&storageEnd>storageStart&&openStart>=0&&openEnd>openStart);
const storageCode=ui.slice(storageStart,storageEnd),openCode=ui.slice(openStart,openEnd);
const storedConnection=new Function(storageCode+'return fmStoredConnection;')();
const aSpace={id:'first'},bSpace={id:'second'},gitSpace={id:'git'},serverSpace={id:'server'};
const netdiskSpace={id:'quark1'};
const allSpaces={webdav:[aSpace,bSpace],github:[gitSpace],server:[serverSpace],netdisk:[netdiskSpace]};
const savedGit={service:'github',profile_id:'git',owner:'owner',repo:'repo',branch:'main'};
assert.equal(storedConnection(allSpaces,savedGit).connection,gitSpace);
assert.equal(storedConnection(allSpaces,savedGit).preferred,savedGit);
assert.equal(storedConnection(allSpaces,{service:'netdisk',profile_id:'quark1'}).connection,netdiskSpace);
assert.equal(storedConnection(allSpaces,{service:'webdav',profile_id:'missing'}),null);
assert.equal(storedConnection(allSpaces,null),null);
const simulateOpen=new Function('connections','ssh','state','savedPreference',storageCode+`
const fmState=state,selected=[],messages=[],nodes={},fmLayoutKey='test',fmConnectionOrder=['webdav','github','server'];
const $=id=>nodes[id]||(nodes[id]={});
const fmMessage=value=>messages.push(value),fmSetSide=()=>{},uiPreference=()=>savedPreference,fmReset=()=>{},fmDrawConnections=()=>{};
const fmCall=async()=>connections;
const fmWorking=async fn=>{if(fmState.busy)return;fmState.busy=true;try{await fn();}finally{fmState.busy=false;}};
const fmSelectConnection=async(service,connection,preferred)=>{if(fmState.busy)throw Error('nested busy guard');selected.push([service,connection.id,preferred]);fmState.scope={service,profile_id:connection.id};};
`+openCode+`return {open:openStorageManager,selected,messages};`);
(async()=>{
 const firstUse=simulateOpen({webdav:[aSpace,bSpace]},false,{connections:null,scope:null,busy:false},null);
 await firstUse.open();assert.equal(firstUse.selected.length,0);assert.ok(firstUse.messages.some(x=>x.includes('请选择要打开的存储空间')));
 const remembered=simulateOpen(allSpaces,false,{connections:null,scope:null,busy:false},savedGit);
 await remembered.open();assert.equal(remembered.selected.length,1);assert.equal(remembered.selected[0][0],'github');assert.equal(remembered.selected[0][1],'git');assert.equal(remembered.selected[0][2],savedGit);
 const stale=simulateOpen(allSpaces,false,{connections:null,scope:null,busy:false},{service:'webdav',profile_id:'deleted'});
 await stale.open();assert.equal(stale.selected.length,0);
 const sshWindow=simulateOpen(allSpaces,true,{connections:null,scope:null,busy:false},savedGit);
 await sshWindow.open();assert.equal(sshWindow.selected.length,0);
 console.log('File storage selection and last-used-space regression tests passed');
})().catch(err=>{console.error(err);process.exitCode=1;});

assert.ok(css.includes('#dnsTasks{row-gap:max(3.5px,calc(var(--card-gap,8px)*.65 - .5px))}'));
assert.ok(css.includes('#dnsTasks>.task .taskCardInfo{padding-block:5.5px;row-gap:4.5px}'));
assert.ok(css.includes('#dnsTasks>.task .taskCardDetails{padding-block:6.5px;row-gap:5.5px}'));
assert.ok(css.includes('#dnsTasks>.task .taskCardMetrics>.ipMetric{padding-block:4.5px;gap:2.5px}'));
assert.ok(css.includes('#dnsTasks>.task .taskCardFooter{padding-block:7.5px;row-gap:4.5px}'));


const rankStart=ui.indexOf('function rankCapacity('),rankEnd=ui.indexOf('function scheduleQualityRank()',rankStart);
assert.ok(rankStart>=0&&rankEnd>rankStart);
const rankFns=new Function(ui.slice(rankStart,rankEnd)+'return {rankCapacity,rankSpacing,rankPageSize};')();
const cap=rankFns.rankCapacity(1600,650,20,false);
assert.equal(cap.columns,2);
assert.equal(cap.size,20);
assert.equal(rankFns.rankPageSize('20',cap),20);
const filled=rankFns.rankSpacing(650,cap);
const sparse=rankFns.rankSpacing(650,cap,2,false);
assert.equal(filled.rowHeight,65);
assert.equal(filled.gridHeight,650);
assert.deepEqual(sparse,filled);
const taller=rankFns.rankCapacity(1600,900,20,false);
assert.equal(rankFns.rankSpacing(900,taller).rowHeight,90);
assert.equal(rankFns.rankSpacing(900,taller).gridHeight,900);
assert.equal(rankFns.rankCapacity(1600,535,20,false).size,20);
const mobileCap=rankFns.rankCapacity(390,500,20,true);
assert.equal(mobileCap.size,10);
assert.equal(rankFns.rankSpacing(500,mobileCap).rowHeight,50);
assert.equal(rankFns.rankSpacing(500,mobileCap).gridHeight,500);
assert.equal(rankFns.rankCapacity(1600,650,9,false,10).rowHeight,56);
assert.equal(rankFns.rankCapacity(1600,650,9,false,10,1,72).size,10);
assert.equal(rankFns.rankCapacity(1600,650,9,false,10,1,72).rowHeight,72);
assert.equal(rankFns.rankCapacity(390,500,20,true,0,2).columns,1);
assert.equal(rankFns.rankCapacity(510,500,20,true,0,2,0,20).columns,1);
assert.equal(rankFns.rankCapacity(510,500,20,true,0,2,0,0).columns,2);
assert.equal(rankFns.rankCapacity(1600,300,20,false,0,2,0).rowHeight,30);
assert.ok(ui.includes("String(Math.max(rows,usedRows))"));
assert.ok(ui.includes("row.style.gridRow=String(index%usedRows+1)"));
assert.ok(ui.includes("x.rows.style.height=mobile?'auto':gridHeight+'px'"),"mobile rankings use intrinsic content height; desktop keeps measured height");
assert.ok(ui.includes('layoutQualityGeometry(document,window,x.listing,x.rows,x.pager,layout,mobile,x.countries.length)'));
assert.ok(layoutPreview.includes("const actualHeight=requested||(mobile?Math.max(460,height-240):Math.max(0,Math.floor(available*64)/64));"),'quality rank shares viewport sizing and respects explicit height');
assert.ok(layoutPreview.includes("spacingResolved(values,device,'qualityRank','rankColumns').value||(mobile?1:2)"),'quality rank preview uses the configured fixed column count');
assert.ok(css.includes('height:var(--rank-row-height,54px);min-height:var(--rank-row-height,54px)'));
assert.ok(css.includes('grid-auto-flow:column;align-content:start'));
assert.ok(css.includes('main{padding-bottom:4px!important}'));


const qualityNoteStart=ui.indexOf('function qualityPagerNote()'),qualityNoteEnd=ui.indexOf('function renderQuality()',qualityNoteStart);
const qualityNoteFns=new Function('el',ui.slice(qualityNoteStart,qualityNoteEnd)+'return {qualityPagerNote,qualityNoteOnly};')((tag,text,cls)=>({tag,text,cls,children:[],append(...nodes){this.children.push(...nodes);}}));
const qualityNoteText='表格可按周期或全部数据统计，TXT 按全量统计。结果仅在手动读取或删除成功后更新。';
assert.equal(qualityNoteFns.qualityPagerNote().children[1].text,qualityNoteText);
assert.equal(qualityNoteFns.qualityNoteOnly().children[0].children[1].text,qualityNoteText);
assert.ok(!updateHTML.includes(qualityNoteText));
assert.ok(ui.includes('x.pager.replaceChildren(qualityPagerNote(),controls)'));
assert.ok(ui.includes('qualityRankObserver.observe(qualityRankLayout.pager)'));
assert.ok(ui.includes('layoutQualityGeometry(document,window,x.listing,x.rows,x.pager,layout,mobile,x.countries.length)'));
assert.ok(layoutPreview.includes('grid.getBoundingClientRect().height+height-bottom-scroll-end.getBoundingClientRect().bottom'),'desktop rank geometry uses remaining viewport space');
assert.equal(rankFns.rankPageSize('50',cap,true),20);
assert.equal(rankFns.rankPageSize('5',cap,true),20);
assert.equal(rankFns.rankPageSize('5',cap,false),5);
assert.ok(!layoutPreview.includes('pager.getBoundingClientRect().height'),'pager height no longer changes the module height automatically');
assert.ok(css.includes('#qualityStatusModule .qualityAutoPager>.qualityPagerNote{flex-basis:100%}'));

assert.ok(css.includes('.moduleHeading{padding:5px 14px;gap:4px}'), 'overview status headings use compact vertical spacing');
assert.ok(css.includes('.tableHead{padding-block:6px}'), 'overview status table headers are compact');
assert.ok(css.includes('{gap:4px;padding:3px 6px}'), 'overview status cards use 4px outer spacing');
assert.ok(css.includes('>.stateRow{min-height:48px;padding-block:5px}'), 'overview status cards use reduced vertical padding');

assert.ok(css.includes('padding-bottom:max(4px,env(safe-area-inset-bottom,0px))!important'));
assert.ok(css.includes('#terminalView #serverContent>.termHostTableWrap'));
assert.ok(css.includes('#terminalView .terminalCommandsPage>.termHostTableWrap{flex:1 1 0;min-height:0;overflow:auto}'));
assert.ok(css.includes('#logsView .logTableWrap{overflow:auto}'));
assert.ok(ui.includes("uiRemember('fm.lastStorage',{...fmState.scope})"));

assert.ok(ui.includes("fmState.scope.branch=$('fmBranch').value;fmReset();await fmLoad('');fmRememberStorage();"));

// Fine-grained page spacing inherits without changing unconfigured pages.
const spacingSource=fs.readFileSync('app/static/layout-preferences.js','utf8');
const spacingFns=new Function('matchMedia',spacingSource.slice(0,spacingSource.indexOf('function spacingRefresh('))+'return {spacingFields,spacingPages,spacingValid,spacingResolved,spacingCSS};')(()=>({matches:false}));
const spacingTestValues={'spacing.desktop.global.moduleGap':4,'spacing.desktop.overview.rowGap':6,'spacing.desktop.overviewSync.rowGap':0,'spacing.mobile.overviewSync.rowGap':8};
assert.ok(spacingFns.spacingCSS({},'desktop','overview').includes('min-height:38px!important'),'compact navigation is the default even before persisted overrides load');
assert.equal(spacingFns.spacingResolved(spacingTestValues,'desktop','overviewSync','rowGap').value,0);
assert.equal(spacingFns.spacingResolved({...spacingTestValues,'spacing.desktop.overviewSync.rowGap':null},'desktop','overviewSync','rowGap').value,6);
assert.equal(spacingFns.spacingResolved(spacingTestValues,'mobile','overviewSync','rowGap').value,8);
assert.ok(!spacingFns.spacingValid('spacing.desktop.overviewSync.navWidth',200));
assert.ok(spacingFns.spacingCSS(spacingTestValues,'desktop','overview').includes('--layout-overviewSync-rowGap:0px'));
assert.ok(!spacingFns.spacingCSS(spacingTestValues,'desktop','tasksView').includes('overviewSync'));

require('./test_spacing_preferences.js');

// Include full layout editor regression in the existing CI entrypoint.
require('./test_spacing_preferences.js');

assert.equal(rankFns.rankCapacity(1600,650,25,false,4,2,54,4,12).size,24);

assert.ok(css.includes('#terminalView .termScreen{position:absolute;inset:6px 4px 4px 6px;width:auto;height:auto;padding:0;border:0;overflow:hidden}'));
assert.ok(css.includes('#terminalView .termScreen{inset:4px;padding:0}'));
assert.ok(terminal.includes('activate(key);fitSession(s);fit();term.onData'));

async function compactFailureRegression(){
 const extract=(start,end)=>{const i=ui.indexOf(start),j=ui.indexOf(end,i);assert.ok(i>=0&&j>i);return ui.slice(i,j);};
 const source=extract('function conciseTaskError(','async function cardHistory(')+extract('function renderDnsOverview(','let historyName=')+extract('function updateDnsStatus(','const dnsTaskRecordCache=');
 class Node{
  constructor(tag,text='',cls=''){this.tag=tag;this.textContent=text;this.className=cls;this.children=[];this.dataset={};this.classList={toggle:(name,on)=>{this.className=this.className.split(' ').filter(c=>c&&c!==name).concat(on?[name]:[]).join(' ');}};}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  removeAttribute(name){delete this[name];}
  querySelector(selector){return this.children.find(n=>n.className===selector.slice(1));}
  closest(selector){return this.identity&&selector==='.taskIdentity'?this:null;}
 }
 const nodes={};const $=id=>nodes[id]??=(new Node('div'));const el=(...args)=>new Node(...args);
 const identity=el('small');identity.identity=true;identity.dataset.dnsStatus='DNS 测试';
 const cards=['sync','dns'].map(kind=>{const n=el('div');n.dataset.cardKind=kind;n.taskData={name:kind==='dns'?'DNS 测试':'同步测试',enabled:true};n.append(el('div','','taskCardRun'),el('div','','taskCardMetrics'));return n;});
 const document={querySelectorAll:sel=>sel==='.taskCardDetails'?cards:sel==='[data-dns-status]'?[identity]:[]};
 const flatten=n=>[n.textContent,n.title||'',...n.children.flatMap(flatten)];
 const err='LONG_NETWORK_FAILURE '+('timeout stack trace '.repeat(300));
 const status={error:err,running:false,tasks:{'同步测试':{state:'error',error:err,monitor:{interval:5},sync_type:'local_table'}},dns_tasks:{'DNS 测试':{state:'error',error:err,poll_interval:5}}};
 const run=new Function('document','$','el','api','button','ipMetric','minuteValue','fmt','scheduleTaskPagination',`let refreshBusy=false,lastStatus,lastDnsOverview='',syncStatuses={},dnsStatuses={};const labels={error:'失败',synced:'处理完成',retrying:'等待重试'};\n`+source+'\nreturn {refresh};')(document,$,el,async()=>status,(text)=>el('button',text),(label,value)=>el('div',String(value??'—')),v=>v,v=>v||'—',()=>{});
 await run.refresh();
 const all=[...cards,identity,$('statusList'),$('dnsStatusList'),$('runningHint')].flatMap(flatten).join(' ');
 assert.ok(!all.includes('LONG_NETWORK_FAILURE'),'long errors never enter task cards or overview DOM');
 assert.equal(identity.textContent,'DNS 自动同步');assert.ok(!identity.className.includes('errorText'));
 assert.equal($('statusList').children.length,1);assert.equal($('dnsStatusList').children.length,1);
 assert.ok(all.includes('连接超时')&&all.includes('历史记录'));
 const classify=new Function(extract('function conciseTaskError(','function refreshTaskCards(){')+'\nreturn {conciseTaskError,unifiedTaskPresentation};')();
 const cases=[['WebDAV GET 返回 HTTP 401','认证失败'],['WebDAV GET 返回 HTTP 403','权限不足'],['WebDAV GET 返回 HTTP 404','文件不存在'],['Cloudflare HTTP 429','请求受限'],['网络请求异常: ReadTimeout','连接超时'],['网络请求异常: SSLError','证书异常'],['NameResolutionError','解析失败'],['连接中断或不可达','连接失败'],['服务器连接失败：AuthenticationException','认证失败'],['HTTP 503','服务异常'],['TargetLocked','文件占用'],['no space left','空间不足'],['文件格式无效','格式错误'],['unexpected long error '.repeat(100),'执行失败']];
 for(const [error,label] of cases){assert.equal(classify.conciseTaskError(error),label);assert.ok(label.length<=5);}
 assert.deepEqual(classify.unifiedTaskPresentation({enabled:true,state:'error',message:err},{}),{failed:true,label:'连接超时',message:''});
 assert.deepEqual(classify.unifiedTaskPresentation({enabled:false,state:'error',message:err},{}),{failed:true,label:'已暂停',message:'连接超时'});
 assert.deepEqual(classify.unifiedTaskPresentation({enabled:false,state:'blocked',message:'保护说明'},{blocked:'删除保护'}),{failed:false,label:'删除保护',message:'保护说明'});
 const unified=fs.readFileSync('app/static/unified-sync.js','utf8');assert.ok(unified.includes('unifiedTaskPresentation(j,states)')&&unified.includes('()=>openTaskError(j)')&&unified.includes("el('pre',j.message"));
 assert.equal($('runningHint').textContent,'请查看运行日志');
 assert.ok(ui.includes("el('p',item.error"),'history still renders full errors');
 status.error='';for(const t of [...Object.values(status.tasks),...Object.values(status.dns_tasks)]){t.state='synced';delete t.error;}
 await run.refresh();assert.equal(identity.textContent,'DNS 自动同步');
 assert.ok(cards.every(c=>!c.querySelector('.taskCardRun').title),'stale error hints are cleared');
 console.log('Compact failure summaries and complete history detail passed');
}
compactFailureRegression().catch(e=>{console.error(e);process.exitCode=1;});

 
// A pending editor/confirmation must never trigger a background config write.
async function autoSaveScopeRegression(){
 const start=ui.indexOf('function autoSaveBlocked('),end=ui.indexOf('function noteConfigChange(',start);
 assert.ok(start>=0&&end>start);
 let modal=false,editor=null,writes=0,closed;
 const doc={querySelector:()=>modal?{}:null,addEventListener:(event,fn)=>{if(event==='close')closed=fn;},activeElement:null};
 const win={addEventListener(){}};
 const make=new Function('document','window','save','setTimeout','queueMicrotask',
  "let cfg={},dirty=true,autoSaveRequested=false,autoSaveTimer=null,loadingConfig=false,saving=false,editingConfigField=null,taskEditor=null;"+ui.slice(start,end)+
  "\nreturn {queueAutoSave,setEditor:v=>{taskEditor=v;}};");
 const callbacks=[];
 const state=make(doc,win,async()=>{writes++;},fn=>{callbacks.push(fn);return callbacks.length;},fn=>fn());
 const run=async()=>{while(callbacks.length)await callbacks.shift()();};
 state.queueAutoSave();await run();assert.equal(writes,1,'page edits save normally');
 modal=true;state.queueAutoSave();await run();assert.equal(writes,1,'modal edits do not save');
 modal=false;closed();await run();assert.equal(writes,2,'confirmed modal publication may save after close');
 state.setEditor({closing:false});state.queueAutoSave();await run();assert.equal(writes,2,'task editor draft is blocked');
 state.setEditor(null);closed();await run();assert.equal(writes,3);
 assert.ok(ui.includes("if(taskEditor&&!taskEditor.closing&&dirty)"));
 assert.ok(ui.includes('async function saveTaskOption(){if(!taskEditor)await ensureSaved();}'));
 assert.ok(ui.includes('cfg=JSON.parse(before)'),'cancel restores the task draft');
 assert.ok(ui.includes("button('×',cancel")&&ui.includes("button('完成',finish")&&ui.includes("foot.append(indicator,done)"));
 console.log('Page auto-save and modal deferral regression passed');
}
autoSaveScopeRegression().catch(e=>{console.error(e);process.exitCode=1;});

// Duplicate dialog dismiss buttons are removed; real operation cancellation stays available.
assert.ok(!/button\('取消',\(\)=>[\w.]+\.close\(\)/.test(ui+terminal+unified));
assert.ok(!ui.includes("decisionCancel") && ui.includes("else x.focus()"), "the safe default focus is the title-bar close");
assert.ok(ui.includes("act('取消','workspace_cancel')") && terminal.includes("button('取消',async()=>{await call('batch_cancel'"), "retain actual transfer and batch operation cancellation");
assert.ok(ui.includes("button('取消',()=>{form.hidden=true;})"), "retain cancel of an inline form");
assert.ok(server.includes("if(close)close.disabled=value") && !server.includes("cancelBtn"), "server close remains locked during saves and tests");
const outsideEditor=fs.readFileSync('app/static/external-editor.js','utf8');
assert.ok(outsideEditor.includes("head.append(h,close)") && outsideEditor.includes("actions.append(ok)") && outsideEditor.includes("close.focus()"));


// Exercise global transfer dialogs without ever creating a file controller.
// This catches helpers accidentally declared inside createFileController.
async function transferCenterRegression(){
 const start=ui.indexOf('let fmClipboard=null;'),end=ui.indexOf('async function fmRecycleCenter()',start);
 assert.ok(start>=0&&end>start);
 class Node{
  constructor(tag,text='',cls=''){this.tagName=tag;this.textContent=String(text??'');this.className=cls;this.children=[];this.style={};this.listeners={};}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  setAttribute(key,value){this[key]=value;}
  addEventListener(event,fn){this.listeners[event]=fn;}
  close(){this.open=false;this.listeners.close?.();}
 }
 const el=(...args)=>new Node(...args);
 const button=(text,fn,cls)=>{const b=el('button',text,cls);b.click=fn;return b;};
 const flatten=n=>[n,...n.children.flatMap(flatten)];
 const content=n=>flatten(n).map(x=>x.textContent).join(' ');
 const dialogs=[],notices=[],calls=[],timers=new Set();
 const editorModal=title=>{const d=el('dialog'),body=el('main'),footer=el('footer');d.open=true;d.append(body,footer);dialogs.push({title,d,body,footer});return {d,body,footer};};
 const tasks=[
  {id:'c',kind:'compress',state:'running',path:'archive.zip',message:'压缩中',archive_step:2,total:4096,done:2048,speed:1024},
  {id:'e',kind:'extract',state:'queued',path:'extract.zip',message:'排队',archive_step:0,total:0,done:0,speed:0},
  {id:'u',kind:'upload',state:'receiving',path:'upload.zip',message:'接收中',total:8192,received:4096,done:0,speed:2048},
  {id:'h',kind:'hash',state:'success',path:'hash.zip',message:'已完成',total:3072,done:3072,hashes:{sha256:'sample-hash'}},
  {id:'p',kind:'copy',state:'cancelling',path:'copy.zip',message:'请求取消',total:null,done:0,speed:0}
 ];
 const api=async(path,request)=>{assert.equal(path,'/api/storage/files');calls.push(request);
  if(request.action==='workspace_tasks')return {page:1,page_size:30,total:tasks.length,stats:{running:1,queued:1,receiving:1,success:1,cancelling:1},tasks};
  if(request.action==='workspace_cleanup')return {removed:1,remote_removed:1,bytes:1024,remote_bytes:2048,errors:[]};
  if(request.action==='workspace_task')return {...tasks.find(t=>t.id===request.id)};
  if(request.action==='workspace_cancel'){const t=tasks.find(x=>x.id===request.id);t.state=t.state==='queued'?'cancelled':'cancelling';return {...t};}
  throw Error('Unexpected API request: '+request.action);
 };
 const noop=()=>{};
 const run=new Function('el','button','editorModal','api','uiConfirm','notice','fail','fmResumePicker','copy','setInterval','clearInterval',
   ui.slice(start,end)+'\nreturn {fmTransferCenter,fmHashDialog,fmTaskProgress,fmArchiveProgressDialog,fmTransferDateBounds};')(
   el,button,editorModal,api,async()=>true,(message)=>notices.push(message),e=>{throw e;},noop,noop,
   fn=>{timers.add(fn);return fn;},fn=>timers.delete(fn));
 await run.fmTransferCenter();
 const center=dialogs[0],rows=flatten(center.body).filter(n=>n.className==='fmShareRow');
 assert.equal(rows.length,tasks.length,'all task kinds render in the global transfer center');
 assert.ok(content(rows[0]).includes('2.0 KB / 4.0 KB · 50%')&&content(rows[0]).includes('1.0 KB/s'));
 assert.ok(content(rows[1]).includes('解压'));
 assert.ok(content(rows[2]).includes('4.0 KB / 8.0 KB · 50%'),'upload receiving uses received bytes');
 assert.ok(content(rows[3]).includes('3.0 KB / 3.0 KB · 100%'));
 assert.ok(content(rows[4]).includes('等待统计进度'));
 assert.equal(flatten(rows[0]).find(n=>n.tagName==='progress').value,2048);
 assert.ok(content(rows[0]).includes('阶段 2 / 4 · 压缩'),'real archive phase is shown in the center');
 assert.ok(content(rows[1]).includes('等待执行 · 0 / 4'));
 assert.equal(flatten(rows[1]).find(n=>n.tagName==='progress').value,0,'queued tasks have no fictitious progress');
 const action=(root,text)=>flatten(root).find(n=>n.tagName==='button'&&n.textContent===text);
 assert.equal(action(center.footer,'存储哨兵'),undefined,'manual file workspace no longer exposes storage sentinels');
 await action(center.footer,'刷新').click();
 assert.equal(flatten(center.body).filter(n=>n.className==='fmShareRow').length,tasks.length);
 await action(center.footer,'清理暂存').click();
 assert.ok(notices.some(n=>n.includes('已清理 2 个暂存文件 · 3.0 KB')),'cleanup can format combined bytes');
 // Reopen the archive detail from the global center and observe its live poll.
 await action(center.body,'查看进度').click();
 const archive=dialogs.at(-1),poll=[...timers].at(-1);
 assert.equal(archive.title,'压缩任务进度');
 assert.ok(content(archive.body).includes('阶段 2 / 4 · 压缩')&&content(archive.body).includes('50%'));
 tasks[0].archive_step=3;tasks[0].message='校验归档内容';tasks[0].done=1024;
 await poll();
 assert.ok(content(archive.body).includes('阶段 3 / 4 · 校验')&&content(archive.body).includes('25%'));
 await action(archive.footer,'取消任务').click();assert.ok(content(archive.body).includes('正在取消'));
 tasks[0].state='cancelled';await poll();
 assert.ok(content(archive.body).includes('已取消'));assert.ok(!timers.has(poll));
 archive.d.close();
 tasks[1].state='running';tasks[1].archive_step=4;tasks[1].archive_members={done:1,total:3};tasks[1].done=4096;tasks[1].total=8192;
 await run.fmArchiveProgressDialog(tasks[1]);
 const extraction=dialogs.at(-1),extractPoll=[...timers].at(-1);
 assert.equal(extraction.title,'解压任务进度');assert.ok(content(extraction.body).includes('阶段 4 / 4 · 解压保存')&&content(extraction.body).includes('已解压并校验 1 / 3 个文件'));
 extraction.d.close();assert.ok(!timers.has(extractPoll));assert.equal(tasks[1].state,'running','closing never cancels a background task');
 tasks[1].state='success';tasks[1].archive_members.done=3;tasks[1].done=8192;
 await run.fmArchiveProgressDialog(tasks[1]);const complete=dialogs.at(-1);
 assert.ok(content(complete.body).includes('全部阶段已完成'));assert.equal(flatten(complete.body).find(n=>n.tagName==='progress').value,8192);complete.d.close();
 await action(center.body,'查看哈希').click();
 const hash=dialogs.at(-1);
 assert.ok(content(hash.body).includes('3.0 KB / 3.0 KB · 100%')&&content(hash.body).includes('sample-hash'));
 hash.d.close();
 await run.fmHashDialog({...tasks[3],state:'running',done:1024,speed:512,hashes:{}});
 const activeHash=dialogs.at(-1);assert.ok(content(activeHash.body).includes('文件哈希'));
 activeHash.d.close();
 // Date boundaries use local calendar days, not UTC string parsing or a rolling 24h window.
 const date=new Date(2026,11,27,23,45),midnight=new Date(2026,11,28).getTime()/1000;
 for(const n of [1,7,15,30]){
   const bounds=run.fmTransferDateBounds(String(n),'','',date);
   assert.equal(bounds.created_from,new Date(2026,11,27-n+1).getTime()/1000);
   assert.equal(bounds.created_before,midnight);
 }
 assert.deepEqual(run.fmTransferDateBounds('all','','',date),{});
 assert.deepEqual(run.fmTransferDateBounds('single','2026-12-27'),{created_from:new Date(2026,11,27).getTime()/1000,created_before:midnight});
 assert.deepEqual(run.fmTransferDateBounds('range','2026-12-20','2026-12-27'),{created_from:new Date(2026,11,20).getTime()/1000,created_before:midnight});
 assert.throws(()=>run.fmTransferDateBounds('range','2026-12-28','2026-12-27'),/开始日期/);
 assert.throws(()=>run.fmTransferDateBounds('single','2026-02-30'),/有效日期/);
 const control=label=>flatten(center.body).find(n=>n['aria-label']===label);
 const mode=control('日期筛选'),state=control('任务状态'),search=control('搜索传输任务');
 assert.deepEqual(mode.children.map(n=>n.value),['all','1','7','15','30','single','range']);
 assert.equal(mode.value,'all');assert.equal(calls.find(x=>x.action==='workspace_tasks').created_from,undefined);
 mode.value='range';await mode.onchange();
 control('开始日期').value='2026-12-20';control('结束日期').value='2026-12-27';await control('结束日期').onchange();
 state.value='success';await state.onchange();
 search.value='  hash.zip  ';await search.onkeydown({key:'Enter',preventDefault(){}});
 let last=calls.filter(x=>x.action==='workspace_tasks').at(-1);
 assert.equal(last.query,'hash.zip');assert.equal(last.state,'success');assert.equal(last.page,1);
 assert.equal(last.created_from,new Date(2026,11,20).getTime()/1000);assert.equal(last.created_before,midnight);
 await action(center.footer,'刷新').click();assert.deepEqual(calls.filter(x=>x.action==='workspace_tasks').at(-1),last,'refresh keeps criteria');
 const beforeInvalid=calls.length;control('开始日期').value='2026-12-28';await control('开始日期').onchange();
 assert.equal(calls.length,beforeInvalid,'invalid ranges are not sent');
 assert.ok(content(center.body).includes('开始日期不能晚于结束日期'));
 mode.value='all';await mode.onchange();last=calls.filter(x=>x.action==='workspace_tasks').at(-1);
 assert.equal(last.created_from,undefined);assert.equal(last.created_before,undefined);assert.equal(last.query,'hash.zip');
 center.d.close();
 assert.equal(timers.size,0,'closing dialogs stops their polling');
 assert.ok(calls.some(x=>x.action==='workspace_cleanup'));
 assert.ok(ui.includes('await fmArchiveProgressDialog(job);')&&ui.split('await fmArchiveProgressDialog(job);').length===3,'both archive creation entry points open the task progress dialog');
 console.log('Global transfer center, archive stages, live progress, cancellation, cleanup and file hash passed');
}
transferCenterRegression().catch(e=>{console.error(e);process.exitCode=1;});

async function fastDeleteRegression(){
 const start=ui.indexOf('async function fmDelete()'),end=ui.indexOf("on('fmReload',fmReload)",start);
 const selected=[{name:'大文件.zip',path:'百度/大文件.zip',directory:false},{name:'旧文件.zip',path:'百度/旧文件.zip',directory:false},{name:'强版本.zip',path:'百度/强版本.zip',directory:false}];
 const calls=[],messages=[],prompts=[],notices=[];
 let confirm=false;
 const fmCall=async(action,scope,request)=>{
  calls.push({action,...request});
  if(action==='stat')return request.path===selected[0].path
   ?{version:'dav-delete-meta:one',webdav_compat_delete:true,webdav_fast_compat_delete:true,webdav_native_delete_candidate:true}
   :request.path===selected[1].path?{version:'dav-delete:two',webdav_compat_delete:true,webdav_fast_compat_delete:false}
   :{version:'dav-delete-meta:three',webdav_compat_delete:false,webdav_fast_compat_delete:false,webdav_native_delete_candidate:true};
  if(action==='delete')return {ok:true};
  throw Error('Unexpected action');
 };
 const fmDelete=new Function('fmState','fmChosen','fmDeleteTargets','fmSupportsRecycle','fmWorking','fmCall','fmMessage','uiConfirm','fmLoad','notice','fmRenderRows',ui.slice(start,end)+'\nreturn fmDelete;')(
  {scope:{service:'webdav'},folder:'百度',ready:true,busy:false},()=>selected,x=>x,()=>false,fn=>fn(),fmCall,msg=>messages.push(msg),
  async(msg,options)=>{prompts.push({msg,options});return confirm;},async()=>{},msg=>notices.push(msg),()=>{});
 await fmDelete();
 assert.equal(calls.filter(x=>x.action==='delete').length,0);
 assert.ok(calls.every(x=>x.manual_dav===true&&x.delete_check===true));
 assert.equal(prompts[0].options.confirmText,'彻底删除');
 assert.ok(prompts[0].msg.includes('彻底删除 3 个文件？')&&prompts[0].msg.includes('无法确认内容是否被替换'));
 assert.ok(!prompts[0].msg.includes('ETag')&&!prompts[0].msg.includes('AList')&&!prompts[0].msg.includes('0 个文件夹'));
 confirm=true;await fmDelete();
 assert.equal(prompts.length,2,'one ordinary confirmation for each deletion attempt');
 const deletes=calls.filter(x=>x.action==='delete');
 assert.equal(deletes.length,3);
 assert.equal(deletes[0].allow_fast_compat_delete,true);
 assert.equal(deletes[1].allow_fast_compat_delete,false);
 assert.ok(deletes.slice(0,2).every(x=>x.allow_compat_delete===true&&x.allow_unlocked_delete===false));
 assert.equal(deletes[2].allow_compat_delete,false);assert.equal(deletes[2].allow_native_delete,true);assert.equal(deletes[1].allow_native_delete,false);
 assert.ok(prompts[0].msg.includes('网页删除接口')&&prompts[0].msg.includes('请避免同时修改'));
 assert.ok(messages.includes('正在删除 1/3 · 大文件.zip…')&&messages.includes('正在删除 3/3 · 强版本.zip…'));
 assert.ok(notices.includes('删除成功 3/3'));
 console.log('WebDAV fast deletion confirmation, strict fallback and progress passed');
}
fastDeleteRegression().catch(e=>{console.error(e);process.exitCode=1;});
