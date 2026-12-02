'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/layout-preferences.js'),'utf8');
const f=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {spacingFields,spacingPages,spacingValid,spacingResolved,spacingCSS,spacingBuiltinSnapshot,spacingBuiltinGlobalMatches,spacingDetectedBuiltin};')(()=>({matches:false}));
const values={'spacing.desktop.global.moduleGap':4,'spacing.desktop.overview.rowGap':6,'spacing.desktop.overviewSync.rowGap':0,'spacing.mobile.overviewSync.rowGap':8};
const compactDefaultCss=f.spacingCSS({},'desktop','overview');
assert.ok(compactDefaultCss.includes('display:flex!important'),'compact navigation keeps its structural flow before persisted overrides load');
assert.ok(!compactDefaultCss.includes('height:28px!important')&&!compactDefaultCss.includes('min-height:38px!important'),'default compact navigation does not hard-code dimensions over manual controls');
assert.equal(f.spacingResolved(values,'desktop','overviewSync','rowGap').value,0);
assert.equal(f.spacingResolved({...values,'spacing.desktop.overviewSync.rowGap':null},'desktop','overviewSync','rowGap').value,6);
assert.equal(f.spacingResolved(values,'mobile','overviewSync','rowGap').value,8);
assert.ok(!f.spacingValid('spacing.desktop.overviewSync.navWidth',200));
assert.ok(!f.spacingValid('spacing.desktop.overviewSync.rowGap',true));
assert.ok(f.spacingValid('spacing.desktop.global.top',8.5));
assert.ok(!f.spacingValid('spacing.desktop.global.top',8.55));
assert.ok(!f.spacingValid('spacing.desktop.global.moduleWidth',80.5));
assert.ok(f.spacingValid('spacing.desktop.overviewSync.headingPadY',4.5));
assert.ok(!f.spacingValid('spacing.desktop.overviewSync.headingPadY',4.55));
assert.ok(f.spacingCSS(values,'desktop','overview').includes('--layout-overviewSync-rowGap:0px'));
assert.ok(!f.spacingCSS(values,'desktop','tasksView').includes('overviewSync'));
const fixed=f.spacingCSS({'spacing.desktop.overviewDns.cardPadding':8,'spacing.desktop.overviewDns.rowPadding':5,'spacing.desktop.overviewDns.rowGap':3},'desktop','overview');
assert.ok(fixed.includes('padding-block:var(--layout-overviewDns-cardPadding)!important'));
assert.ok(fixed.includes('padding-block:var(--layout-overviewDns-rowPadding)!important'));
assert.ok(!fixed.includes('clamp('));
assert.ok(fixed.includes('stateName > div'));
assert.ok(!f.spacingCSS({},'desktop','overview').includes('clamp('));
const taskManual=f.spacingCSS({
 'spacing.desktop.tasksView.modulePadX':18,'spacing.desktop.tasksView.headingActionHeight':36,'spacing.desktop.tasksView.taskHeadPadX':15,
 'spacing.desktop.tasksView.taskInfoLabelSize':10.5,'spacing.desktop.tasksView.taskMetricLabelSize':9.5,
 'spacing.desktop.tasksView.taskMetricValueSize':16.5,'spacing.desktop.tasksView.taskFooterActionHeight':34,
 'spacing.desktop.tasksView.taskFooterActionPadX':11.5,'spacing.desktop.tasksView.taskStatusSize':12.5
},'desktop','tasksView');
for(const token of ['.taskHead{padding-inline:15px!important}','font-size:10.5px!important','font-size:9.5px!important','font-size:16.5px!important',
 'font-size:12.5px!important','height:34px!important','padding-inline:11.5px!important'])assert.ok(taskManual.includes(token),'task layout control must generate an effective selector: '+token);
const qualityManual=f.spacingCSS({
 'spacing.desktop.qualityRank.rowTitleSize':15.5,'spacing.desktop.qualityRank.rowMetricSize':17.5,
 'spacing.desktop.qualityRank.rowActionHeight':32,'spacing.desktop.qualityToolbar.headingActionHeight':38,
 'spacing.desktop.qualityToolbar.modulePadX':17
},'desktop','quality');
for(const token of ['.qualityRankName{font-size:15.5px!important}','.qualityRankCount{font-size:17.5px!important}',
 '.qualityRankActions button{height:32px!important}','.qualityToolbar :is(button,select){height:38px!important}'])assert.ok(qualityManual.includes(token),'quality layout control must generate an effective selector: '+token);
const fileManual=f.spacingCSS({'spacing.desktop.filesView.tableHeadHeight':42,'spacing.desktop.filesView.rowPadY':8.5},'desktop','filesView');
assert.ok(fileManual.includes('.fmWindow .fmTable thead th{height:42px!important}'));
assert.ok(fileManual.includes('.fmWindow .fmTable tbody tr td{padding-block:8.5px!important}'));
const terminalManual=f.spacingCSS({'spacing.desktop.terminalHosts.tableHeadFontSize':13.5,'spacing.desktop.terminalHosts.rowActionHeight':35},'desktop','terminalHosts');
assert.ok(terminalManual.includes('.termHostTableWrap thead th{font-size:13.5px!important}'));
assert.ok(terminalManual.includes('.termHostTableWrap tbody tr button{height:35px!important}'));
const logManual=f.spacingCSS({'spacing.desktop.logsView.rowPadX':14.5,'spacing.desktop.logsView.headingActionHeight':34},'desktop','logsView');
assert.ok(logManual.includes('.logDataTable tbody tr td{padding-inline:14.5px!important}'));
assert.ok(logManual.includes('.pageHead > button{height:34px!important}'));
const settingsManual=f.spacingCSS({
 'spacing.desktop.settingMonitor.modulePadX':20,'spacing.desktop.settingMonitor.headingTitleSize':18,
 'spacing.desktop.settingMonitor.cardY':17,'spacing.desktop.settingMonitor.cardPaddingX':22,
 'spacing.desktop.settingMonitor.cardPaddingY':13,'spacing.desktop.settingMonitor.cardRadius':14,
 'spacing.desktop.settingMonitor.cardBorderWidth':2
},'desktop','settingMonitor');
assert.ok(settingsManual.includes('#monitorTool{padding-inline:20px!important}'),'settings module frame padding must apply');
assert.ok(settingsManual.includes('.monitorTopGrid{')&&settingsManual.includes('row-gap:17px!important'),'setting grid vertical gap must apply');
assert.ok(settingsManual.includes(':is(.systemPrefCard,.configCard,.monitorSettingsCard')&&settingsManual.includes('padding-inline:22px!important'),'all settings card families must receive manual horizontal padding');
assert.ok(settingsManual.includes('border-radius:14px!important')&&settingsManual.includes('border-width:2px!important'),'settings card radius and border controls must apply');
assert.ok(settingsManual.includes(':is(h2,h3){font-size:18px!important}'),'settings heading controls must include h3 headings');
assert.ok(settingsManual.includes('body[data-spacing-active]:has(#settings:not([hidden]))'),'settings child scopes must inherit the settings root');
console.log('spacing preferences regression passed');

const compactBuiltin=f.spacingBuiltinSnapshot('compact'),standardBuiltin=f.spacingBuiltinSnapshot('standard'),relaxedBuiltin=f.spacingBuiltinSnapshot('relaxed');
assert.equal(f.spacingDetectedBuiltin(compactBuiltin),'compact');
assert.equal(f.spacingDetectedBuiltin(standardBuiltin),'compact');
assert.equal(f.spacingDetectedBuiltin(relaxedBuiltin),'compact');
assert.equal(f.spacingDetectedBuiltin({...compactBuiltin,'spacing.desktop.overviewSync.rowGap':2}),'compact','page-specific overrides must not disable compact refinements');
assert.equal(f.spacingDetectedBuiltin({...compactBuiltin,'spacing.desktop.global.moduleGap':5}),'compact','custom values keep the compact baseline');


const profileFns=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {spacingValid,spacingGlobalSnapshot,spacingGlobalApply,spacingPageSnapshot,spacingPageProfile,spacingPageApply,spacingGlobalProfileKey,spacingPageProfileKey,spacingProfileNameValid};')(()=>({matches:false}));
const a='spacing.desktop.global.moduleGap',b='spacing.desktop.overviewSync.rowGap',c='spacing.mobile.qualityRank.rowGap',d='spacing.desktop.filesView.top';
const first={[a]:4,[b]:0,[c]:8},second={[a]:12,[d]:6};
const g1=profileFns.spacingGlobalProfileKey(1),g2=profileFns.spacingGlobalProfileKey(2),p1=profileFns.spacingPageProfileKey('desktop','overviewSync',1),p2=profileFns.spacingPageProfileKey('desktop','overviewDns',1);
const all={...second,[g1]:first,[g2]:second,[p1]:{rowGap:3},[p2]:{rowGap:9},'spacing.desktop.preset1.rowGap':5};
assert.deepEqual(profileFns.spacingGlobalSnapshot(all),second);
assert.deepEqual(profileFns.spacingGlobalApply(all,first),{[a]:4,[d]:null,[b]:0});
assert.deepEqual(profileFns.spacingGlobalApply(all,{}),{[a]:null,[d]:null});
assert.ok(profileFns.spacingValid(g1,first));
const namedGlobal={...first,name:'全局舒适布局'};
assert.ok(profileFns.spacingValid(g1,namedGlobal));
assert.deepEqual(profileFns.spacingGlobalApply(all,namedGlobal),{[a]:4,[d]:null,[b]:0});
assert.ok(!profileFns.spacingValid(g1,{...first,name:'  '}));
assert.ok(!profileFns.spacingValid(g1,{...first,name:'x'.repeat(25)}));
assert.ok(!profileFns.spacingValid(g1,{...first,name:'布局\n名称'}));
assert.ok(!profileFns.spacingValid(g1,{[g2]:second}));
assert.ok(!profileFns.spacingValid(g1,{[b]:25}));
assert.ok(!profileFns.spacingValid(g1,{'spacing.desktop.preset1.rowGap':4}));
assert.deepEqual(profileFns.spacingPageProfile(all,'desktop','overviewSync',1),{saved:{rowGap:3},legacy:false});
assert.deepEqual(profileFns.spacingPageProfile(all,'desktop','overviewDns',1),{saved:{rowGap:9},legacy:false});
assert.deepEqual(profileFns.spacingPageProfile(all,'desktop','qualityRank',1),{saved:{rowGap:5},legacy:true});
assert.equal(profileFns.spacingPageProfile(all,'mobile','qualityRank',1),null);
const resetPage=profileFns.spacingPageApply('desktop','overviewSync',{saved:{rowGap:3},legacy:false});
assert.equal(resetPage[b],3);assert.equal(resetPage['spacing.desktop.overviewSync.rowPadding'],null);assert.ok(Object.hasOwn(resetPage,'spacing.desktop.overviewSync.headingPadX'));
const resetNamed=profileFns.spacingPageApply('desktop','overviewSync',{saved:{rowGap:3,name:'宽松概览'},legacy:false});assert.equal(resetNamed[b],3);assert.equal(resetNamed['spacing.desktop.overviewSync.headingPadX'],null);
assert.ok(!profileFns.spacingValid(p1,{navWidth:250}));
assert.ok(!profileFns.spacingValid(p1,{rowGap:true}));
assert.ok(profileFns.spacingValid(p1,{rowGap:8,name:'概览宽松'}));
assert.ok(!profileFns.spacingValid(p1,{rowGap:8,name:'  '}));
assert.ok(!profileFns.spacingValid(p1,{rowGap:8,name:'x'.repeat(25)}));
assert.ok(!profileFns.spacingValid(p1,{rowGap:8,name:'布局\n名称'}));
assert.ok(!profileFns.spacingValid(p1,{rowGap:8,unknown:3}));
assert.ok(profileFns.spacingProfileNameValid('概览宽松'));
assert.ok(!profileFns.spacingProfileNameValid('  '));
console.log('global and page layout profiles regression passed');

const geometryFns=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {spacingFields,spacingPages,spacingValid,spacingResolved,spacingCSS,spacingGridTemplate,spacingGlobalSnapshot,spacingGlobalApply,spacingPageSnapshot};')(()=>({matches:false}));
const geom={'spacing.desktop.global.moduleWidth':90,'spacing.desktop.tasksView.cardColumns':3,'spacing.desktop.tasksView.cardMinWidth':320,'spacing.desktop.tasksView.cardMinHeight':200,'spacing.mobile.tasksView.cardColumns':1,'spacing.desktop.overviewSync.moduleMinHeight':150};
assert.ok(geometryFns.spacingValid('spacing.desktop.global.moduleWidth',90));
assert.ok(!geometryFns.spacingValid('spacing.desktop.global.moduleWidth',101));
assert.ok(!geometryFns.spacingValid('spacing.desktop.sidebar.cardColumns',2));
assert.equal(geometryFns.spacingGridTemplate(3,320,300,8),'repeat(3,minmax(0,1fr))');
assert.equal(geometryFns.spacingGridTemplate(1,320,300,8),'repeat(1,minmax(0,1fr))');
assert.equal(geometryFns.spacingGridTemplate(null,null,300,8),null);
assert.ok(geometryFns.spacingCSS(geom,'desktop','tasksView').includes('grid-template-columns:repeat(3,minmax(0,1fr))!important'));
assert.ok(geometryFns.spacingCSS(geom,'desktop','tasksView').includes('min-width:320px!important'));
assert.ok(geometryFns.spacingCSS(geom,'desktop','tasksView').includes('90%'));
assert.ok(geometryFns.spacingCSS(geom,'desktop','tasksView').includes('min-height:200px!important'));
assert.ok(geometryFns.spacingCSS(geom,'mobile','tasksView').includes('grid-template-columns:repeat(1,minmax(0,1fr))!important'));
assert.ok(!geometryFns.spacingCSS(geom,'desktop','dnsView').includes('min-height:200px'));
assert.ok(geometryFns.spacingCSS(geom,'desktop','overview').includes('min-height:150px!important'));
assert.deepEqual(geometryFns.spacingGlobalSnapshot(geom),Object.fromEntries(Object.entries(geom).filter(([key])=>key.startsWith('spacing.desktop.'))));
assert.equal(geometryFns.spacingGlobalApply(geom,{})['spacing.desktop.tasksView.cardColumns'],null);
assert.equal(geometryFns.spacingPageSnapshot(geom,'desktop','tasksView').moduleWidth,90);
console.log('module geometry regression passed');
const detailedValues={...compactBuiltin,
 'spacing.desktop.overviewSync.headingPadY':4,'spacing.desktop.overviewSync.headingActionHeight':34,'spacing.desktop.overviewSync.headingActionGap':7,'spacing.desktop.overviewSync.rowIconSize':40,
 'spacing.desktop.tasksView.taskCardRadius':14,'spacing.desktop.tasksView.taskHeadTitleSize':16,'spacing.desktop.tasksView.taskInfoGap':6.5,
 'spacing.desktop.tasksView.taskInfoLabelSize':10.5,'spacing.desktop.tasksView.taskMetricValueSize':14.5,'spacing.desktop.tasksView.taskFooterActionHeight':32,'spacing.desktop.tasksView.taskFooterActionPadX':9.5};
const overviewDetailed=f.spacingCSS(detailedValues,'desktop','overview');
assert.ok(overviewDetailed.includes('padding-block:4px!important'));
assert.ok(overviewDetailed.includes('width:40px!important'));
assert.ok(overviewDetailed.includes('.moduleHeadingActions{gap:7px!important}'));
assert.ok(overviewDetailed.includes('.moduleHeadingActions :is(button,a){height:34px!important}'));
const taskDetailed=f.spacingCSS(detailedValues,'desktop','tasksView');
assert.ok(taskDetailed.includes('border-radius:14px!important'));
assert.ok(taskDetailed.includes('font-size:16px!important'));
assert.ok(taskDetailed.includes('.taskCardInfo{gap:6.5px!important}'));
assert.ok(taskDetailed.includes('.taskCardPair small{font-size:10.5px!important}'));
assert.ok(taskDetailed.includes('.taskCardMetrics .ipMetric > strong{font-size:14.5px!important}'));
assert.ok(taskDetailed.includes('.taskCardFooter button{height:32px!important}'));
assert.ok(taskDetailed.includes('.taskCardFooter button{padding-inline:9.5px!important}'));
assert.ok(f.spacingPages.overviewSync.fields.includes('headingPadX')&&f.spacingPages.overviewSync.fields.includes('rowIconSize'));
assert.ok(f.spacingPages.tasksView.fields.includes('taskCardRadius')&&f.spacingPages.tasksView.fields.includes('taskHeadTitleSize'));
assert.ok(f.spacingPages.tasksView.fields.includes('taskInfoGap')&&f.spacingPages.tasksView.fields.includes('taskFooterActionHeight'));



// Render every scope/device/tab and exercise the visual editor without a browser dependency.
class StudioNode{
 constructor(tag,text,cls){this.tag=tag;this.textContent=text??'';this.className=cls||'';this.attrs={};this.children=[];this.dataset={};this.hidden=false;this.disabled=false;this.style={setProperty:(k,v)=>{this.style[k]=v;}};this.classList={add:n=>this.className+=' '+n,toggle:(n,b)=>{this.className=this.className.split(' ').filter(x=>x!==n).join(' ');if(b)this.classList.add(n);}};}
 append(...nodes){for(const n of nodes){this.children.push(n);n.parentElement=this;}}
 prepend(n){this.children.unshift(n);n.parentElement=this;}
 replaceChildren(...nodes){this.children=[];this.append(...nodes);}
 setAttribute(k,v){this.attrs[k]=String(v);}
 get isConnected(){return true;}
 get selectedOptions(){return studioWalk(this).filter(n=>n.tag==='option'&&n.value===this.value).slice(0,1);}
}
const studioWalk=n=>[n,...n.children.flatMap(studioWalk)],studioMount=new StudioNode('section');
const studioDocument={createElementNS:(ns,tag)=>new StudioNode(tag),createElement:tag=>new StudioNode(tag),body:new StudioNode('body'),head:new StudioNode('head'),getElementById:()=>({hidden:true})};
const studioStorage={},studioQueued=[];let studioPromptResult='概览宽松布局';
const studioEnv={document:studioDocument,window:{addEventListener(){}},matchMedia:()=>({matches:false,addEventListener(){}}),localStorage:{getItem:k=>studioStorage[k]??null,setItem:(k,v)=>studioStorage[k]=v},$:()=>studioMount,el:(...args)=>new StudioNode(...args),button:(txt,fn,cls='secondary')=>{const b=new StudioNode('button',txt,cls);b.click=fn;return b;},displayPending:{},displayWriting:false,activeView:'settings',activeSetting:'layout',scheduleQualityRank(){},createLayoutRealPreview(){return {update(){}}},queueDisplayPreferences:c=>studioQueued.push(c),uiConfirm:async()=>true,uiPrompt:async()=>studioPromptResult,notice(){}};
const studio=new Function(...Object.keys(studioEnv),source+'\nreturn {renderSpacingPreferences,spacingPages,moduleFields,spacingRead,setScope:(s,d,m)=>{spacingScope=s;spacingDevice=d;spacingEditMode=m;}};')(...Object.values(studioEnv));
const builtinFns=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {spacingBuiltinSnapshot,spacingBuiltinMatches,spacingBuiltinGlobalMatches,spacingValid,spacingGlobalApply,spacingBuiltins};')(()=>({matches:false}));
for(const mode of ['compact','standard','relaxed']){
 const snapshot=builtinFns.spacingBuiltinSnapshot(mode);
 assert.ok(builtinFns.spacingValid('spacing.globalPreset.1',snapshot));
 assert.ok(builtinFns.spacingBuiltinMatches(snapshot,mode));
 assert.ok(!builtinFns.spacingBuiltinMatches(snapshot,mode==='compact'?'standard':'compact'));
 assert.ok(Object.keys(snapshot).some(k=>k.startsWith('spacing.mobile.')));
 assert.ok(!Object.hasOwn(builtinFns.spacingGlobalApply({'spacing.globalPreset.1':snapshot},snapshot),'spacing.globalPreset.1'));
}
assert.equal(builtinFns.spacingBuiltinSnapshot('compact')['spacing.desktop.global.top'],4);
assert.equal(builtinFns.spacingBuiltinSnapshot('compact')['spacing.desktop.global.navWidth'],218);
assert.equal(builtinFns.spacingBuiltinSnapshot('compact')['spacing.mobile.global.navWidth'],218);
assert.equal(builtinFns.spacingBuiltinSnapshot('compact')['spacing.desktop.global.navWidth'],builtinFns.spacingBuiltinSnapshot('standard')['spacing.desktop.global.navWidth']);
const migrationSource=source.slice(source.indexOf('function spacingMigrateCompactSidebar('),source.indexOf('function spacingPreset('));
function migrationFns(values,changes){
 return new Function('spacingRead','spacingSave','spacingKey','spacingBuiltinSnapshot','spacingBuiltinGlobalMatches',migrationSource+';return {spacingMigrateCompactSidebar,spacingEnsureCompactDefault};')(
  ()=>values,c=>changes.push(c),(device,scope,field)=>'spacing.'+device+'.'+scope+'.'+field,builtinFns.spacingBuiltinSnapshot,builtinFns.spacingBuiltinGlobalMatches
 );
}
const sidebarChanges=[],sidebarMigration=migrationFns({'spacing.desktop.global.navWidth':190,'spacing.mobile.global.navWidth':190},sidebarChanges);
assert.equal(sidebarMigration.spacingMigrateCompactSidebar(),1);
assert.deepEqual(sidebarChanges,[{'spacing.desktop.global.navWidth':218}]);
const preserveChanges=[],preserveSidebar=migrationFns({'spacing.desktop.global.navWidth':230},preserveChanges);
assert.equal(preserveSidebar.spacingMigrateCompactSidebar(),0);
const compactDefaultChanges=[],compactDefault=migrationFns({},compactDefaultChanges);
assert.ok(compactDefault.spacingEnsureCompactDefault()>70);
assert.equal(compactDefaultChanges[0]['spacing.desktop.global.top'],4);
assert.equal(compactDefaultChanges[0]['spacing.desktop.global.headingPadX'],10);
assert.equal(compactDefaultChanges[0]['spacing.desktop.overviewMetrics.cardColumns'],undefined,'page defaults inherit the single global base instead of receiving generated overrides');
assert.ok(!Object.keys(compactDefaultChanges[0]).some(k=>k.startsWith('spacing.mobile.')),'runtime default uses one fixed desktop profile');
const standardSnapshot=builtinFns.spacingBuiltinSnapshot('standard');
const legacyGlobalFields=['top','left','right','bottom','navGap','moduleGap','cardX','cardY','cardPadding','rowGap','rowPadding','toolbarGap','fieldGap','menuGap','menuHeight','navWidth','rowMinHeight'];
const standardGlobal=Object.fromEntries(Object.entries(standardSnapshot).filter(([k])=>k.startsWith('spacing.desktop.global.')&&legacyGlobalFields.includes(k.slice(k.lastIndexOf('.')+1))));
const standardChanges=[],migrateStandard=migrationFns(standardGlobal,standardChanges);
migrateStandard.spacingEnsureCompactDefault();
assert.equal(standardChanges[0]['spacing.desktop.global.top'],4,'legacy standard global layout migrates to compact');
assert.equal(standardChanges[0]['spacing.desktop.global.navWidth'],218);
const customPageChanges=[],migrateLegacyWithPageCustom=migrationFns({...standardGlobal,'spacing.desktop.overviewMetrics.cardColumns':2},customPageChanges);
migrateLegacyWithPageCustom.spacingEnsureCompactDefault();
assert.equal(customPageChanges[0]['spacing.desktop.global.top'],4);
assert.equal(customPageChanges[0]['spacing.desktop.overviewMetrics.cardColumns'],undefined,'manual page overrides survive the default compact migration');
const customChanges=[],preserveCustom=migrationFns({'spacing.desktop.global.top':5,'spacing.globalPreset.1':{name:'旧全局方案'},'spacing.mobile.global.top':6},customChanges);
preserveCustom.spacingEnsureCompactDefault();
assert.equal(customChanges[0]['spacing.desktop.global.top'],undefined,'custom global dimensions are preserved');
assert.equal(customChanges[0]['spacing.desktop.global.headingPadX'],10,'new detailed defaults are backfilled');
assert.equal(customChanges[0]['spacing.globalPreset.1'],undefined,'saved full-layout profiles are preserved instead of being cleared during every load');
assert.equal(customChanges[0]['spacing.mobile.global.top'],null,'old mobile-specific layout overrides are removed');
assert.ok(source.includes("ipSharedDisplayLoaded',()=>{spacingMigrateCompactSidebar();spacingEnsureCompactDefault();spacingRefresh();"));
assert.equal(builtinFns.spacingBuiltinSnapshot('standard')['spacing.desktop.global.top'],8);
assert.equal(builtinFns.spacingBuiltinSnapshot('relaxed')['spacing.desktop.global.top'],16);
async function studioRegression(){
 let renders=0;
 for(const [scope,p] of Object.entries(studio.spacingPages)){if(scope.startsWith('preset'))continue;for(const device of ['desktop','mobile'])for(const mode of ['spacing','module']){
  studio.setScope(scope,device,mode);studio.renderSpacingPreferences();const nodes=studioWalk(studioMount);
  assert.equal(nodes.filter(n=>n.tag==='input'&&n.type==='range').length,p.fields.filter(k=>Object.hasOwn(studio.moduleFields,k)===(mode==='module')).length,scope+' '+device+' '+mode);
  assert.equal(nodes.filter(n=>n.className==='spacingProfileCard').length,0,'global layout profile cards are removed');renders++;
 }}
 studio.setScope('overview','desktop','spacing');studio.renderSpacingPreferences();
 assert.ok(!studioWalk(studioMount).some(n=>n.textContent==='统一管理主页面的间距、尺寸与排列。'));
 const fold=studioWalk(studioMount).find(n=>n.className==='secondary systemPrefFold');
 assert.equal(fold.attrs['aria-expanded'],'true');assert.equal(fold.textContent,'收起');
 assert.equal(fold.attrs['aria-controls'],'spacing-fold-workspace');fold.click();assert.equal(fold.attrs['aria-expanded'],'false');assert.equal(fold.textContent,'展开');
 assert.ok(fold.parentElement.parentElement.className.includes('systemPrefCollapsed'));
 const foldBody=studioWalk(studioMount).find(n=>n.id==='spacing-fold-workspace');assert.equal(foldBody.hidden,true);
 const badge=studioWalk(studioMount).find(n=>n.className==='spacingSaveBadge');assert.equal(badge.tag,'span');assert.equal(badge.children[1].textContent,'已保存');
 const workspaceBody=studioWalk(studioMount).find(n=>n.id==='spacing-fold-workspace');
 const management=studioWalk(workspaceBody).find(n=>n.className==='spacingManagement');assert.ok(management,'scheme actions must remain inside the page and module settings panel');
 assert.ok(!studioWalk(management).some(n=>n.tag==='h3'&&n.textContent==='方案管理与复用'),'redundant wrapper title must be removed');
 const managementBody=studioWalk(management).find(n=>n.className==='spacingManagementBody');
 assert.equal(managementBody.children.filter(n=>n.className==='spacingManagementCard').length,4,'independent profiles, manual global layout, copy and restore must share one row');
 assert.equal(managementBody.children[3].attrs['data-layout-card'],'restore');
 for(const title of ['当前范围独立方案','手动全局布局','复制布局','恢复全部布局默认']){
  const heading=studioWalk(studioMount).find(n=>n.tag==='h3'&&n.textContent===title);assert.ok(heading,'missing section '+title);
  const header=heading.parentElement.parentElement;
  assert.ok(!header.children.some(n=>n.className.includes('systemPrefFold')),title+' must not have a collapse button');
  const section=header.parentElement,body=section.children.find(n=>n.className.includes('spacingFoldBody'));
  assert.ok(body&&!body.hidden,title+' content must stay visible');
 }
 assert.ok(!studioWalk(management).some(n=>n.attrs['aria-controls']==='spacing-fold-management'),'redundant wrapper collapse control must be removed');
 studio.renderSpacingPreferences();
 const foldAgain=studioWalk(studioMount).find(n=>n.className==='secondary systemPrefFold');assert.equal(foldAgain.attrs['aria-expanded'],'false');foldAgain.click();assert.equal(foldAgain.textContent,'收起');assert.ok(!foldAgain.parentElement.parentElement.className.includes('systemPrefCollapsed'));
 const groupBody=studioWalk(studioMount).find(n=>n.id==='spacing-fold-group.top');
 assert.equal(groupBody.children.length,11);assert.ok(groupBody.children.every(n=>n.className==='spacingField'));
 const groupFold=studioWalk(studioMount).find(n=>n.attrs['aria-controls']==='spacing-fold-group.top');groupFold.click();assert.equal(groupBody.hidden,true);groupFold.click();assert.equal(groupBody.hidden,false);
 const style=fs.readFileSync(path.join(__dirname,'../app/static/ui.css'),'utf8');
 assert.ok(!style.includes('V1.13.25：所有模块卡片统一采用容器宽度驱动的四边自适应留白。'),'global override must not change the 1.13.24 baseline');
 assert.ok(style.includes('.spacingStudio .spacingManagement{gap:0;padding:0;border:0;background:transparent}'));
 assert.ok(style.includes('.spacingCompactStudio .spacingFields{grid-template-columns:minmax(0,1fr)'));
 assert.ok(style.includes('.spacingCompactStudio .spacingFieldGroupBody{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))'));
 assert.ok(!style.includes('.spacingCompactStudio .spacingFields{grid-template-columns:repeat(2'));
assert.ok(style.includes('body{min-width:1280px!important;overflow-x:auto!important}'));
assert.equal([...style.matchAll(/@media([^{}]*)\\{/g)].filter(m=>/max-width\\s*:/.test(m[1])&&!/not all/.test(m[1])).length,0,'main UI must not use viewport-width responsive breakpoints');
assert.ok(style.includes('@media not all'),'mobile reflow rules are disabled rather than deleted');
assert.ok(!/auto-fit|auto-fill|clamp\(/.test(style),'main UI grids and component dimensions must use fixed values');
assert.ok(!source.includes("matchMedia('(max-width:680px)')"),'layout editor does not automatically switch device profiles');

 const range=studioWalk(studioMount).find(n=>n.tag==='input'&&n.attrs['aria-label']==='页面顶部边距滑块');
 const number=studioWalk(studioMount).find(n=>n.tag==='input'&&n.attrs['aria-label']==='页面顶部边距 px');
 assert.equal(range.step,0.1);assert.equal(number.step,0.1);
 number.value='8.5';number.onchange();assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],8.5);
 range.value='12';range.oninput();range.onchange();assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],12);
 assert.ok(!studioWalk(studioMount).some(n=>n.textContent==='全局布局方案'),'global layout plans are removed');
 assert.ok(studioWalk(studioMount).some(n=>n.textContent==='保存整套布局'),'manual global layout save action is available');
 assert.ok(!studioWalk(studioMount).some(n=>n.className==='spacingDeviceControl'),'device auto-switch control is removed');
 range.value='20';range.onchange();
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='保存').click();assert.equal(studio.spacingRead()['spacing.pagePreset.desktop.overview.1'].top,20);
 const localSelect=studioWalk(studioMount).find(n=>n.tag==='select'&&n.attrs['aria-label']==='当前范围独立方案');
 studioPromptResult='概览宽松布局';const rename=studioWalk(studioMount).find(n=>n.tag==='button'&&n.className==='secondary'&&n.textContent==='重命名');assert.equal(rename.disabled,false);await rename.click();
 assert.equal(studio.spacingRead()['spacing.pagePreset.desktop.overview.1'].name,'概览宽松布局');
 assert.equal(studioWalk(localSelect).find(n=>n.tag==='option'&&n.value==='1').textContent,'概览宽松布局 · 已保存');
 const allSettings=JSON.parse(studioStorage['ipsync.spacing.v1']);allSettings['spacing.pagePreset.desktop.overview.2']={top:4,name:'另一个方案'};studioStorage['ipsync.spacing.v1']=JSON.stringify(allSettings);localSelect.value='2';studioPromptResult='概览宽松布局';await rename.click();
 assert.equal(studio.spacingRead()['spacing.pagePreset.desktop.overview.2'].name,'另一个方案','duplicate names must be rejected');localSelect.value='1';
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='保存').click();assert.equal(studio.spacingRead()['spacing.pagePreset.desktop.overview.1'].name,'概览宽松布局','saving must preserve the custom name');
 assert.ok(!studioWalk(studioMount).some(n=>n.textContent==='应用内置布局'),'built-in global layout application is removed');
 assert.equal(studio.spacingRead()['spacing.pagePreset.desktop.overview.1'].top,20);
 const beforeGlobal=JSON.parse(studioStorage['ipsync.spacing.v1']);
 beforeGlobal['spacing.desktop.global.top']=6.5;beforeGlobal['spacing.desktop.tasksView.cardColumns']=2;
 beforeGlobal['spacing.pagePreset.desktop.tasksView.1']={cardColumns:3,name:'任务独立方案'};
 studioStorage['ipsync.spacing.v1']=JSON.stringify(beforeGlobal);studio.renderSpacingPreferences();
 const globalSelect=studioWalk(studioMount).find(n=>n.tag==='select'&&n.attrs['aria-label']==='手动全局布局');globalSelect.value='1';
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='保存整套布局').click();
 const savedGlobal=studio.spacingRead()['spacing.globalPreset.1'];
 assert.equal(savedGlobal['spacing.desktop.global.top'],6.5);
 assert.equal(savedGlobal['spacing.desktop.tasksView.cardColumns'],2);
 assert.ok(!Object.hasOwn(savedGlobal,'spacing.pagePreset.desktop.tasksView.1'),'manual global snapshot must not absorb the independent profile library');
 const changedGlobal=JSON.parse(studioStorage['ipsync.spacing.v1']);changedGlobal['spacing.desktop.global.top']=20;changedGlobal['spacing.desktop.tasksView.cardColumns']=1;
 studioStorage['ipsync.spacing.v1']=JSON.stringify(changedGlobal);studio.renderSpacingPreferences();
 const applySelect=studioWalk(studioMount).find(n=>n.tag==='select'&&n.attrs['aria-label']==='手动全局布局');applySelect.value='1';
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='应用整套布局').click();
 assert.equal(studio.spacingRead()['spacing.desktop.global.top'],6.5,'one-click global apply restores base values');
 assert.equal(studio.spacingRead()['spacing.desktop.tasksView.cardColumns'],2,'one-click global apply restores page overrides');
 assert.deepEqual(studio.spacingRead()['spacing.pagePreset.desktop.tasksView.1'],{cardColumns:3,name:'任务独立方案'},'global apply must preserve saved independent page profiles');
 console.log('layout studio render and interactions passed: '+renders+' combinations');
}
studioRegression().catch(e=>{console.error(e);process.exitCode=1;});


// The iframe gets real CSS pixel dimensions; visual zoom never changes them.
const previewSource=fs.readFileSync(path.join(__dirname,'../app/static/layout-preview.js'),'utf8');
const previewStorage={};
const previewLocalStorage={getItem:key=>previewStorage[key]??null,setItem:(key,value)=>previewStorage[key]=value};
const previewFns=new Function('spacingPages','localStorage',previewSource+'\nreturn {layoutPreviewNormalize,layoutPreviewState,layoutPreviewResolution,layoutPreviewViewport,layoutPreviewGeometry,layoutPreviewPhysical,layoutPreviewTarget,layoutPreviewPages,layoutPreviewDetected,layoutPreviewChromeViewport,lpRealRankRows,lpEscape};')(f.spacingPages,previewLocalStorage);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{}),[2560,1440]);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{size:'fhd',zoom:'25'}),[1920,1080]);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{size:'uhd',zoom:'100'}),[3840,2160]);
assert.deepEqual(previewFns.layoutPreviewResolution('mobile',{}),[390,844]);
assert.deepEqual(previewFns.layoutPreviewResolution('mobile',{size:'large'}),[430,932]);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{size:'custom',width:1680,height:1050}),[1680,1050]);
assert.deepEqual(previewFns.layoutPreviewResolution('mobile',{size:'custom',width:999,height:800}),[390,800]);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{zoom:'wrong'}).zoom,'auto');
assert.equal(previewFns.layoutPreviewNormalize('desktop',{}).zoom,'auto');
assert.equal(previewFns.layoutPreviewNormalize('desktop',{}).browserScale,100);
previewStorage['ipsync.layoutPreview.v1']=JSON.stringify({desktop:{size:'qhd',zoom:'physical'},mobile:{size:'normal',zoom:'physical'}});
assert.equal(previewFns.layoutPreviewState('desktop').zoom,'auto','legacy physical default migrates to proportional fit');
assert.equal(JSON.parse(previewStorage['ipsync.layoutPreview.v1']).mobile.zoom,'auto','both saved preview profiles migrate together');
assert.equal(previewStorage['ipsync.layoutPreview.fit.v2'],'2');
assert.deepEqual(previewFns.layoutPreviewChromeViewport({availWidth:1920,availHeight:1040},{width:1920,height:1080},{width:1920,height:969}),{width:1920,height:929});
assert.deepEqual(previewFns.layoutPreviewChromeViewport({width:2560,height:1440},{width:1600,height:900},{width:1584,height:789}),{width:2544,height:1329});
assert.equal(previewFns.layoutPreviewChromeViewport({}, {}, {}),null);
assert.equal(previewFns.layoutPreviewTarget('overviewSync'),'overview');
assert.equal(previewFns.layoutPreviewTarget('qualityRank'),'quality');
assert.equal(previewFns.layoutPreviewTarget('settingMonitor'),'settingMonitor');
assert.equal(previewFns.layoutPreviewTarget('settingLayout'),'settingLayout');
assert.equal(previewFns.layoutPreviewTarget('global','dnsView'),'dnsView');
assert.equal(previewFns.layoutPreviewTarget('sidebar','settingEditor'),'settingEditor');
assert.equal(previewFns.layoutPreviewTarget('terminalView'),'terminalMain');
assert.equal(previewFns.layoutPreviewTarget('settings'),'settingWebdav');
assert.equal(previewFns.layoutPreviewPages.length,21);
for(const page of previewFns.layoutPreviewPages)assert.ok(f.spacingPages[page].root);
const actualCountries=Array.from({length:13},(_,i)=>({name:'地区 '+i,count:100-i}));
assert.equal((previewFns.lpRealRankRows({size:20,columns:2},actualCountries,1300).match(/class="qualityRankRow"/g)||[]).length,13);
assert.equal((previewFns.lpRealRankRows({size:10,columns:1},actualCountries,1300).match(/class="qualityRankRow"/g)||[]).length,10);
assert.ok(previewFns.lpRealRankRows({size:10,columns:1},[{name:'<script>',count:10}],100).includes('&lt;script&gt;'));
assert.equal(previewFns.lpEscape('"&<'), '&quot;&amp;&lt;');
assert.deepEqual(previewFns.layoutPreviewDetected('desktop',{width:2048,height:1152},1.25),{size:'custom',width:2560,height:1440,systemScale:125});
assert.deepEqual(previewFns.layoutPreviewDetected('mobile',{width:390,height:844},3),{size:'custom',width:390,height:844,systemScale:100});
assert.equal(previewFns.layoutPreviewDetected('desktop',{width:390,height:844},3),null);
assert.ok(!previewSource.includes('示例任务'));
assert.ok(previewSource.includes("api('/api/quality-summary')"));
assert.ok(previewSource.includes("api('/api/layout-preview-data?view='"));
assert.ok(previewSource.includes("setAttribute('sandbox','allow-same-origin')"));
assert.ok(previewSource.includes("script-src 'none'"));
assert.ok(previewSource.includes("connect-src 'none'"));
assert.ok(!previewSource.includes("fetch('/api/"));
console.log('real page preview resolution and isolation regression passed');


// DPI scaling must change the iframe's logical viewport, not merely magnify it.
const vp=previewFns.layoutPreviewViewport,geo=previewFns.layoutPreviewGeometry;
assert.equal(previewFns.layoutPreviewNormalize('desktop',{}).systemScale,125);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{size:'qhd',zoom:'25'}).systemScale,125);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{systemScale:25}).systemScale,125);
assert.equal(previewFns.layoutPreviewNormalize('mobile',{systemScale:150}).systemScale,100);
assert.deepEqual(vp('desktop',{size:'qhd',systemScale:125}),{physicalWidth:2560,physicalHeight:1440,width:2048,height:1152,systemScale:125,layoutDevice:'desktop'});
assert.deepEqual([vp('desktop',{size:'qhd',systemScale:150}).width,vp('desktop',{size:'qhd',systemScale:150}).height],[1707,960]);
assert.deepEqual([vp('desktop',{size:'qhd',systemScale:175}).width,vp('desktop',{size:'qhd',systemScale:175}).height],[1463,823]);
assert.deepEqual([vp('desktop',{size:'qhd',systemScale:200}).width,vp('desktop',{size:'qhd',systemScale:200}).height],[1280,720]);
assert.deepEqual([vp('desktop',{size:'fhd',systemScale:125}).width,vp('desktop',{size:'fhd',systemScale:125}).height],[1536,864]);
assert.deepEqual([vp('desktop',{size:'uhd',systemScale:150}).width,vp('desktop',{size:'uhd',systemScale:150}).height],[2560,1440]);
assert.equal(vp('desktop',{size:'fhd',systemScale:300}).layoutDevice,'desktop','narrow CSS viewports keep the fixed desktop layout');
assert.equal(vp('mobile',{size:'normal'}).width,390);
const one=geo('desktop',{size:'qhd',systemScale:100,zoom:'25'},320),two=geo('desktop',{size:'qhd',systemScale:125,zoom:'25'},320);
assert.equal(one.displayWidth,two.displayWidth);
assert.equal(two.displayWidth,640);
assert.equal(two.displayHeight,360);
assert.equal(two.width,2048);
assert.equal(two.transformX,.3125);
const fit=geo('desktop',{size:'qhd',systemScale:125,zoom:'auto'},512,144);
assert.equal(fit.width,2048);
assert.equal(fit.displayWidth,256);
assert.equal(fit.displayHeight,144);
assert.equal(fit.previewScale,.1);
const fill=geo('desktop',{size:'fhd',systemScale:100,zoom:'auto'},2560,1440);
assert.equal(fill.previewScale,4/3,'automatic preview should use spare space to enlarge the real page');
assert.equal(fill.displayWidth,2560);assert.equal(fill.displayHeight,1440);
const actualFill=geo('desktop',{zoom:'auto'},2000,1000,{width:1000,height:500});
assert.equal(actualFill.previewScale,2,'current browser viewport should scale to fill the preview stage');
assert.equal(actualFill.displayWidth,2000);assert.equal(actualFill.displayHeight,1000);
assert.ok(previewSource.includes("layoutPreviewFitMigration='ipsync.layoutPreview.fit.v2'"));
assert.ok(previewSource.includes("localStorage.getItem(layoutPreviewFitMigration)!=='2'"));
const physicalFit=geo('desktop',{size:'qhd',systemScale:125,diagonal:27,zoom:'physical'},512,288);
assert.ok(physicalFit.displayWidth<=512&&physicalFit.displayHeight<=288,'physical comparison must fit both axes without a scroll bar');
assert.equal(physicalFit.width,2048);assert.equal(physicalFit.height,1152);
assert.equal(geo('desktop',{size:'qhd',systemScale:125,zoom:'100'},320).width,2048);
console.log('system DPI and independent preview zoom regression passed');


// Inches and PPI describe the panel, not the CSS viewport.
const physical=previewFns.layoutPreviewPhysical;
assert.equal(previewFns.layoutPreviewNormalize('desktop',{}).diagonal,27);
assert.equal(previewFns.layoutPreviewNormalize('mobile',{}).diagonal,6.1);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{diagonal:23.8}).diagonalMode,'preset');
assert.equal(previewFns.layoutPreviewNormalize('desktop',{diagonal:26.5}).diagonalMode,'custom');
assert.equal(previewFns.layoutPreviewNormalize('desktop',{diagonal:0}).diagonal,27);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{diagonal:27,diagonalMode:'custom'}).diagonalMode,'custom');
assert.equal(previewFns.layoutPreviewNormalize('mobile',{diagonal:22}).diagonal,6.1);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{zoom:'physical'}).zoom,'physical');
assert.deepEqual(vp('desktop',{size:'qhd',diagonal:24}),vp('desktop',{size:'qhd',diagonal:32}));
assert.equal(Math.round(physical('desktop',{size:'qhd',diagonal:27}).ppi),109);
assert.equal(Math.round(physical('desktop',{size:'qhd',diagonal:24}).ppi),122);
assert.equal(Math.round(physical('desktop',{size:'uhd',diagonal:27}).ppi),163);
assert.equal(physical('mobile',{size:'normal'}).ppi,null);
assert.ok(Math.abs(Math.hypot(physical('desktop',{diagonal:27}).widthCm,physical('desktop',{diagonal:27}).heightCm)-27*2.54)<1e-9);
const monitor24=geo('desktop',{size:'qhd',diagonal:24,zoom:'physical'},640);
const monitor32=geo('desktop',{size:'qhd',diagonal:32,zoom:'physical'},640);
assert.ok(Math.abs(monitor24.displayWidth-480)<=1);
assert.ok(Math.abs(monitor32.displayWidth-640)<=1);
assert.equal(monitor24.width,monitor32.width);
assert.equal(geo('desktop',{size:'qhd',diagonal:24,zoom:'auto'},640).displayWidth,640);
assert.equal(geo('desktop',{size:'qhd',diagonal:32,zoom:'auto'},640).displayWidth,640);
const sameInchesFhd=geo('desktop',{size:'fhd',diagonal:24,zoom:'physical'},640);
assert.ok(Math.abs(sameInchesFhd.displayWidth-monitor24.displayWidth)<=1);
assert.ok(Math.abs(sameInchesFhd.displayHeight-monitor24.displayHeight)<=1);
assert.ok(sameInchesFhd.transformX>monitor24.transformX);
assert.equal(geo('desktop',{size:'qhd',diagonal:24,systemScale:150,zoom:'physical'},640).displayWidth,monitor24.displayWidth);
assert.ok(Math.abs(geo('desktop',{size:'qhd',diagonal:32,zoom:'physical'},640,180).displayHeight-180)<=1);
console.log('physical screen dimensions and relative inch preview regression passed');


// Browser zoom affects logical layout, but outer preview zoom does not.
assert.ok(geometryFns.spacingCSS({'spacing.desktop.overviewMetrics.cardColumns':0},'desktop','overview').includes('grid-template-columns:repeat(4,minmax(0,1fr))!important'));
assert.ok(geometryFns.spacingCSS({'spacing.mobile.overviewMetrics.cardColumns':0},'mobile','overview').includes('grid-template-columns:repeat(2,minmax(0,1fr))!important'));
assert.equal(vp('desktop',{size:'qhd',systemScale:125,browserScale:125}).width,1638);
assert.equal(vp('desktop',{size:'qhd',systemScale:125,browserScale:80}).width,2560);
const current=geo('desktop',{size:'qhd',systemScale:125,zoom:'auto'},500,Infinity,{width:1536,height:804});
assert.equal(current.width,1536);assert.equal(current.height,804);assert.equal(current.transformX,current.transformY);
assert.ok(previewSource.includes("'data-system-density'"));
assert.ok(previewSource.includes("live.root"));
assert.ok(previewSource.includes("layoutPreviewNavigation(doc,1280"));
assert.ok(previewSource.includes("layoutDevice:'desktop'"));
assert.ok(previewSource.includes('固定紧凑布局'));
assert.ok(previewSource.includes("layoutPreviewChromeViewport(window.screen"));
console.log('viewport, density and real-root parity regression passed');

const compactCss=fs.readFileSync(path.join(__dirname,'../app/static/ui.css'),'utf8');
assert.match(compactCss,/body\[data-spacing-preset="compact"\]\[data-spacing-active="overview"\] #statusPanel :is\(#syncStatusModule,#dnsStatusModule\) \.moduleHeading\{\s*padding:5px 10px!important;gap:6px!important;min-height:0!important;align-items:center\s*\}/);
assert.ok(compactCss.includes('padding:4px 8px!important;gap:5px!important'), 'mobile compact overview headers reduce padding by a further 2px');
assert.ok(compactCss.includes('font-size:calc(15px * var(--system-font-scale,1))!important;line-height:1.2!important'));
assert.ok(compactCss.includes('height:30px!important;min-height:30px!important;padding:3px 9px!important'));
assert.match(compactCss,/body\[data-spacing-preset="compact"\]\[data-spacing-active="overview"\] #statusPanel :is\(#syncStatusGroup,#dnsStatusGroup\) \.tableHead\{\s*min-height:28px!important;padding-block:5px!important;line-height:1.25!important;font-size:calc\(11px \* var\(--system-font-scale,1\)\)!important;align-items:center\s*\}/);
assert.ok(compactCss.includes('min-height:48px!important;padding-block:4px!important;align-items:center'));
assert.ok(compactCss.includes('main{padding-bottom:4px!important}'));

const compactNav=f.spacingCSS({
 ...compactBuiltin,
 'spacing.desktop.tasksView.headingMinHeight':42,
 'spacing.desktop.tasksView.headingPadX':14,
 'spacing.desktop.tasksView.headingPadY':7,
 'spacing.desktop.tasksView.headingActionHeight':36,
 'spacing.desktop.tasksView.headingActionPadX':12,
 'spacing.desktop.tasksView.headingActionFontSize':13,
 'spacing.desktop.tasksView.toolbarGap':9,
 'spacing.desktop.tasksView.navGap':11,
 'spacing.desktop.tasksView.moduleGap':8
},'desktop','tasksView');
assert.ok(!compactNav.includes('height:28px!important')&&!compactNav.includes('min-height:38px!important'),
 'compact layout must not hard-code navigation dimensions over manual settings');
for(const token of ['min-height:42px!important','padding-inline:14px!important','padding-block:7px!important',
 'height:36px!important','min-height:36px!important','padding-inline:12px!important','font-size:13px!important',
 'gap:9px!important','--layout-tasksView-navGap:11px','--layout-tasksView-moduleGap:8px','margin-bottom:var(--layout-tasksView-navGap)!important','margin-bottom:var(--layout-tasksView-moduleGap)!important']){
 assert.ok(compactNav.includes(token),'manual page heading and toolbar settings must generate CSS: '+token);
}
const compactFiles=f.spacingCSS({
 ...compactBuiltin,
 'spacing.desktop.filesView.headingActionHeight':38,
 'spacing.desktop.filesView.headingActionPadX':13,
 'spacing.desktop.filesView.headingActionFontSize':12.5,
 'spacing.desktop.filesView.toolbarGap':7
},'desktop','filesView');
assert.ok(!compactFiles.includes('height:28px!important')&&!compactFiles.includes('min-height:38px!important'),
 'file management compact layout must not override manually selected action dimensions');
assert.ok(compactFiles.includes('height:38px!important')&&compactFiles.includes('padding-inline:13px!important')&&compactFiles.includes('font-size:12.5px!important'),
 'file management action controls must honor manual dimensions');
const compactTerminal=f.spacingCSS({
 ...compactBuiltin,
 'spacing.desktop.terminalHosts.headingActionHeight':40,
 'spacing.desktop.terminalHosts.toolbarGap':10
},'desktop','terminalHosts');
assert.ok(compactTerminal.includes('height:40px!important')&&compactTerminal.includes('gap:10px!important'),
 'terminal navigation must honor manual dimensions');
console.log('compact module navigation regression passed');
