'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/layout-preferences.js'),'utf8');
const f=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {spacingFields,spacingPages,spacingValid,spacingResolved,spacingCSS,spacingBuiltinSnapshot,spacingBuiltinGlobalMatches,spacingDetectedBuiltin};')(()=>({matches:false}));
const values={'spacing.desktop.global.moduleGap':4,'spacing.desktop.overview.rowGap':6,'spacing.desktop.overviewSync.rowGap':0,'spacing.mobile.overviewSync.rowGap':8};
assert.ok(f.spacingCSS({},'desktop','overview').includes('min-height:38px!important'),'compact navigation is the default even before persisted overrides load');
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
assert.deepEqual(profileFns.spacingGlobalApply(all,first),{[a]:4,[d]:null,[b]:0,[c]:8});
assert.deepEqual(profileFns.spacingGlobalApply(all,{}),{[a]:null,[d]:null});
assert.ok(profileFns.spacingValid(g1,first));
const namedGlobal={...first,name:'全局舒适布局'};
assert.ok(profileFns.spacingValid(g1,namedGlobal));
assert.deepEqual(profileFns.spacingGlobalApply(all,namedGlobal),{[a]:4,[d]:null,[b]:0,[c]:8});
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
assert.deepEqual(geometryFns.spacingGlobalSnapshot(geom),geom);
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
 removeAttribute(k){delete this.attrs[k];}
 get isConnected(){return true;}
 get selectedOptions(){return studioWalk(this).filter(n=>n.tag==='option'&&n.value===this.value).slice(0,1);}
}
const studioWalk=n=>[n,...n.children.flatMap(studioWalk)],studioMount=new StudioNode('section');
const studioDocument={createElementNS:(ns,tag)=>new StudioNode(tag),createElement:tag=>new StudioNode(tag),body:new StudioNode('body'),head:new StudioNode('head'),getElementById:()=>({hidden:true}),querySelectorAll:()=>[]};
const studioStorage={},studioQueued=[];let studioPromptResult='概览宽松布局';
const studioEnv={document:studioDocument,window:{addEventListener(){}},matchMedia:()=>({matches:false,addEventListener(){}}),localStorage:{getItem:k=>studioStorage[k]??null,setItem:(k,v)=>studioStorage[k]=v},$:()=>studioMount,el:(...args)=>new StudioNode(...args),button:(txt,fn,cls='secondary')=>{const b=new StudioNode('button',txt,cls);b.click=fn;return b;},displayPending:{},displayWriting:false,activeView:'settings',activeSetting:'layout',scheduleQualityRank(){},createLayoutRealPreview(){return {update(){}}},queueDisplayPreferences:c=>studioQueued.push(c),uiConfirm:async()=>true,uiPrompt:async()=>studioPromptResult,notice(){}};
const studio=new Function(...Object.keys(studioEnv),source+'\nreturn {renderSpacingPreferences,spacingPages,moduleFields,spacingEditableFields,spacingRead,spacingDraftFor,spacingDiscardDrafts,setScope:(s,d,m)=>{spacingScope=s;spacingDevice=d;spacingEditMode=m;}};')(...Object.values(studioEnv));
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
assert.equal(sidebarMigration.spacingMigrateCompactSidebar(),0);
assert.deepEqual(sidebarChanges,[],'manual sidebar width is not silently rewritten');
const preserveChanges=[],preserveSidebar=migrationFns({'spacing.desktop.global.navWidth':230},preserveChanges);
assert.equal(preserveSidebar.spacingMigrateCompactSidebar(),0);
const compactDefaultChanges=[],compactDefault=migrationFns({},compactDefaultChanges);
assert.equal(compactDefault.spacingEnsureCompactDefault(),1,'defaults are inherited at runtime');assert.deepEqual(compactDefaultChanges,[{'spacing.schemaVersion':5}]);
assert.equal(f.spacingResolved({},'desktop','overviewSync','headingPadY').value,5);
assert.equal(f.spacingResolved({},'desktop','overview','moduleGap').value,4);
assert.equal(f.spacingResolved({},'desktop','overviewMetrics','cardColumns').value,4);
assert.equal(f.spacingResolved({},'mobile','tasksView','cardColumns').value,1);
assert.equal(f.spacingResolved({},'desktop','tasksView','cardColumns').value,1);
assert.equal(f.spacingResolved({},'desktop','dnsView','cardColumns').value,1);
const seeded={...compactBuiltin,'spacing.desktop.overviewSync.headingPadY':8,'spacing.globalPreset.1':{name:'保留方案','spacing.desktop.global.top':9}};
const migrationChanges=[],migration=migrationFns(seeded,migrationChanges);
assert.ok(migration.spacingEnsureCompactDefault()>70);
assert.equal(migrationChanges[0]['spacing.desktop.global.top'],null);
assert.equal(migrationChanges[0]['spacing.desktop.overviewMetrics.cardColumns'],null);
assert.equal(migrationChanges[0]['spacing.desktop.overviewSync.headingPadY'],undefined);
assert.equal(migrationChanges[0]['spacing.globalPreset.1'],undefined);
assert.equal(migrationFns({...seeded,'spacing.schemaVersion':5},[]).spacingEnsureCompactDefault(),0);
const customChanges=[],preserveCustom=migrationFns({'spacing.desktop.global.top':5,'spacing.globalPreset.1':{name:'旧全局方案'},'spacing.mobile.global.top':6},customChanges);
preserveCustom.spacingEnsureCompactDefault();
assert.deepEqual(customChanges,[{'spacing.schemaVersion':5}],'manual global archives and custom settings survive reload');
const oldQuality={...compactBuiltin,'spacing.schemaVersion':4,'spacing.mobile.qualityMetrics.cardColumns':2};
delete oldQuality['spacing.mobile.qualityMetrics.cardPaddingX'];delete oldQuality['spacing.mobile.qualityMetrics.cardPaddingY'];
const legacyQualityChanges=[];migrationFns(oldQuality,legacyQualityChanges).spacingEnsureCompactDefault();
assert.deepEqual(legacyQualityChanges,[{'spacing.schemaVersion':5,'spacing.mobile.qualityMetrics.cardColumns':3,'spacing.mobile.qualityMetrics.cardPaddingX':6,'spacing.mobile.qualityMetrics.cardPaddingY':6}]);
const customizedQualityChanges=[];migrationFns({...oldQuality,'spacing.mobile.qualityMetrics.cardPaddingX':9},customizedQualityChanges).spacingEnsureCompactDefault();
assert.deepEqual(customizedQualityChanges,[{'spacing.schemaVersion':5}]);
const manualTwoColumns=[];migrationFns({'spacing.schemaVersion':4,'spacing.mobile.qualityMetrics.cardColumns':2},manualTwoColumns).spacingEnsureCompactDefault();
assert.deepEqual(manualTwoColumns,[{'spacing.schemaVersion':5}]);
assert.equal(f.spacingResolved({},'mobile','qualityMetrics','cardColumns').value,3);

assert.ok(source.includes("ipSharedDisplayLoaded',()=>{spacingMigrateCompactSidebar();spacingEnsureCompactDefault();spacingRefresh();"));
assert.equal(builtinFns.spacingBuiltinSnapshot('standard')['spacing.desktop.global.top'],8);
assert.equal(builtinFns.spacingBuiltinSnapshot('relaxed')['spacing.desktop.global.top'],16);
async function studioRegression(){
 let renders=0;
 for(const [scope,p] of Object.entries(studio.spacingPages)){if(scope.startsWith('preset'))continue;for(const device of ['desktop','mobile'])for(const mode of ['spacing','module']){
  studio.setScope(scope,device,mode);studio.renderSpacingPreferences();const nodes=studioWalk(studioMount);
  const editable=studio.spacingEditableFields(scope,device).filter(k=>Object.hasOwn(studio.moduleFields,k)===(mode==='module'));
  assert.equal(nodes.filter(n=>n.tag==='input'&&n.type==='range').length,editable.filter(k=>k!=='tableRowMode').length,scope+' '+device+' '+mode);
  assert.equal(nodes.filter(n=>n.tag==='select'&&n.attrs['aria-label']==='表格行高模式').length,editable.includes('tableRowMode')?1:0,scope+' '+device+' '+mode+' mode selector');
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
 assert.equal(managementBody.children.filter(n=>n.className==='spacingManagementCard').length,4,'independent and manual global archives, copy and restore share one management area');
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
 assert.equal(groupBody.children.length,studio.spacingEditableFields('overview','desktop').filter(k=>['top','left','right','bottom','navGap','moduleGap','cardX','cardY','rowGap','rowPadding','toolbarGap','fieldGap'].includes(k)).length);assert.ok(groupBody.children.every(n=>n.className==='spacingField'));
 const groupFold=studioWalk(studioMount).find(n=>n.attrs['aria-controls']==='spacing-fold-group.top');groupFold.click();assert.equal(groupBody.hidden,true);groupFold.click();assert.equal(groupBody.hidden,false);
 const style=fs.readFileSync(path.join(__dirname,'../app/static/ui.css'),'utf8');
 assert.ok(!style.includes('V1.13.25：所有模块卡片统一采用容器宽度驱动的四边自适应留白。'),'global override must not change the 1.13.24 baseline');
 assert.ok(style.includes('.spacingStudio .spacingManagement{gap:0;padding:0;border:0;background:transparent}'));
 assert.ok(style.includes('.spacingCompactStudio .spacingFields{grid-template-columns:minmax(0,1fr)'));
 assert.ok(style.includes('.spacingCompactStudio .spacingFieldGroupBody{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))'));
 assert.ok(!style.includes('.spacingCompactStudio .spacingFields{grid-template-columns:repeat(2'));
assert.ok(style.includes('body{min-width:1280px!important;overflow-x:auto!important}'));
assert.ok(style.includes('@media(max-width:900px)'),'mobile breakpoint is restored');
assert.ok(style.includes('body{min-width:0!important;overflow-x:auto}'),'mobile canvas fits the viewport');
assert.ok(style.includes('@media(min-width:901px)'),'desktop fixed canvas is scoped');
assert.ok(source.includes("matchMedia('(max-width:900px)')"),'runtime selects a mobile layout at narrow widths');

 const range=studioWalk(studioMount).find(n=>n.tag==='input'&&n.attrs['aria-label']==='页面顶部边距滑块');
 const number=studioWalk(studioMount).find(n=>n.tag==='input'&&n.attrs['aria-label']==='页面顶部边距 px');
 assert.equal(range.step,0.1);assert.equal(number.step,0.1);
 const queuedBefore=studioQueued.length,storedBefore=studioStorage['ipsync.spacing.v1'];
 number.value='8.5';number.onchange();assert.equal(studio.spacingDraftFor()['spacing.desktop.overview.top'],8.5);
 range.value='12';range.oninput();range.onchange();assert.equal(studio.spacingDraftFor()['spacing.desktop.overview.top'],12);
 assert.equal(studioStorage['ipsync.spacing.v1'],storedBefore,'preview does not change persistent browser storage');
 assert.equal(studioQueued.length,queuedBefore,'preview does not queue a server save');
 assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],undefined);
 assert.equal(studioWalk(studioMount).find(n=>n.className==='spacingSaveText').textContent,'预览中 · 未保存');
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='保存并应用').click();
 assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],12);
 assert.equal(studioQueued.length,queuedBefore+1);
 assert.equal(Object.keys(studio.spacingDraftFor()).length,0);
 assert.ok(!studioWalk(studioMount).some(n=>n.textContent==='全局布局方案'),'global layout plans are removed');
 assert.ok(studioWalk(studioMount).some(n=>n.textContent==='保存整套布局'),'manual global archive is available');
 assert.ok(studioWalk(studioMount).some(n=>n.className==='spacingDeviceControl'),'desktop/mobile layout editing is independent');
 range.value='20';range.onchange();assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],12);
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
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='保存整套布局').click();
 assert.equal(studio.spacingRead()['spacing.globalPreset.1']['spacing.desktop.overview.top'],20);
 range.value='0';range.onchange();assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],12);assert.equal(studio.spacingDraftFor()['spacing.desktop.overview.top'],0);
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='应用整套布局').click();
 assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],20);
 assert.equal(studio.spacingRead()['spacing.pagePreset.desktop.overview.1'].top,20);
 // Scope/device switching must not persist or submit another scope's preview.
 studio.setScope('overview','desktop','spacing');studio.renderSpacingPreferences();
 const previewRange=studioWalk(studioMount).find(n=>n.tag==='input'&&n.attrs['aria-label']==='页面顶部边距滑块');
 previewRange.value='6';previewRange.onchange();
 studio.setScope('overview','mobile','spacing');studio.renderSpacingPreferences();
 const mobileRange=studioWalk(studioMount).find(n=>n.tag==='input'&&n.attrs['aria-label']==='页面顶部边距滑块');
 mobileRange.value='9';mobileRange.onchange();
 await studioWalk(studioMount).find(n=>n.tag==='button'&&n.textContent==='保存并应用').click();
 assert.equal(studio.spacingRead()['spacing.mobile.overview.top'],9);
 assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],20);
 assert.equal(studio.spacingDraftFor('desktop','overview')['spacing.desktop.overview.top'],6);
 studio.spacingDiscardDrafts();
 assert.equal(Object.keys(studio.spacingDraftFor('desktop','overview')).length,0);
 assert.equal(studio.spacingRead()['spacing.desktop.overview.top'],20);
 console.log('layout studio render and interactions passed: '+renders+' combinations');
}
studioRegression().catch(e=>{console.error(e);process.exitCode=1;});


// The iframe gets real CSS pixel dimensions; visual zoom never changes them.
const previewSource=fs.readFileSync(path.join(__dirname,'../app/static/layout-preview.js'),'utf8');
const previewFns=new Function('spacingPages',previewSource+'\nreturn {layoutPreviewCanvasSize,layoutPreviewNormalize,layoutPreviewResolution,layoutPreviewViewport,layoutPreviewGeometry,layoutPreviewPhysical,layoutPreviewTarget,layoutPreviewPages,layoutPreviewDetected,layoutPreviewChromeViewport,lpRealRankRows,lpEscape};')(f.spacingPages);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{}),[2560,1440]);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{size:'fhd',zoom:'25'}),[1920,1080]);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{size:'uhd',zoom:'100'}),[3840,2160]);
assert.deepEqual(previewFns.layoutPreviewResolution('mobile',{}),[390,844]);
assert.deepEqual(previewFns.layoutPreviewResolution('mobile',{size:'large'}),[430,932]);
assert.deepEqual(previewFns.layoutPreviewResolution('desktop',{size:'custom',width:1680,height:1050}),[1680,1050]);
assert.deepEqual(previewFns.layoutPreviewResolution('mobile',{size:'custom',width:999,height:800}),[390,800]);
assert.equal(previewFns.layoutPreviewNormalize('desktop',{zoom:'wrong'}).zoom,'physical');
assert.equal(previewFns.layoutPreviewNormalize('desktop',{}).zoom,'physical');
assert.equal(previewFns.layoutPreviewNormalize('desktop',{}).browserScale,100);
assert.deepEqual(previewFns.layoutPreviewChromeViewport({availWidth:1920,availHeight:1040},{width:1920,height:1080},{width:1920,height:969}),{width:1920,height:929});
assert.deepEqual(previewFns.layoutPreviewChromeViewport({width:2560,height:1440},{width:1600,height:900},{width:1584,height:789}),{width:2544,height:1329});
assert.equal(previewFns.layoutPreviewChromeViewport({}, {}, {}),null);
assert.equal(previewFns.layoutPreviewTarget('overviewSync'),'overview');
assert.equal(previewFns.layoutPreviewTarget('qualityRank'),'quality');
assert.equal(previewFns.layoutPreviewTarget('global','dnsView'),'dnsView');
assert.equal(previewFns.layoutPreviewTarget('sidebar','settingEditor'),'settingEditor');
assert.equal(previewFns.layoutPreviewTarget('terminalView'),'terminalMain');
assert.equal(previewFns.layoutPreviewTarget('settings'),'settingWebdav');
assert.equal(previewFns.layoutPreviewPages.length,22);
assert.ok(previewFns.layoutPreviewPages.includes('settingNetdisk'));
assert.equal(previewFns.layoutPreviewTarget('settings','settingNetdisk'),'settingNetdisk');
for(const device of ['desktop','mobile']){
 const key='spacing.'+device+'.settingNetdisk.moduleWidth';
 assert.ok(f.spacingValid(key,78));
 const css=f.spacingCSS({[key]:78},device,'settingNetdisk');
 assert.ok(css.includes('#netdiskTool{width:78%!important'));
 assert.ok(css.includes('#netdiskConnections'));
 assert.equal(f.spacingResolved({['spacing.'+device+'.settings.top']:12},device,'settingNetdisk','top').value,12);
}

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
assert.equal(vp('desktop',{size:'fhd',systemScale:300}).layoutDevice,'mobile','narrow CSS viewports use the mobile layout');
assert.equal(vp('mobile',{size:'normal'}).width,390);assert.equal(vp('mobile',{size:'normal'}).layoutDevice,'mobile');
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
const physicalFit=geo('desktop',{size:'qhd',systemScale:125,diagonal:27,zoom:'physical'},512,288);
assert.ok(physicalFit.displayWidth<=512&&physicalFit.displayHeight<=288,'physical comparison must fit both axes without a scroll bar');
assert.equal(physicalFit.width,2048);assert.equal(physicalFit.height,1152);
assert.equal(geo('desktop',{size:'qhd',systemScale:125,zoom:'100'},320).width,2048);
// Canvas fitting may magnify a small simulated device, but may never change its logical viewport.
const resizeFitSmall=geo('desktop',{size:'qhd',systemScale:125,zoom:'canvas'},640,480);
const resizeFitLarge=geo('desktop',{size:'qhd',systemScale:125,zoom:'canvas'},1280,900);
assert.deepEqual([resizeFitSmall.width,resizeFitSmall.height],[2048,1152]);
assert.deepEqual([resizeFitLarge.width,resizeFitLarge.height],[2048,1152]);
assert.deepEqual([resizeFitSmall.displayWidth,resizeFitSmall.displayHeight],[640,360]);
assert.deepEqual([resizeFitLarge.displayWidth,resizeFitLarge.displayHeight],[1280,720]);
const phoneFit=geo('mobile',{size:'normal',zoom:'canvas'},900,1688);
assert.equal(phoneFit.displayHeight,1688);assert.equal(phoneFit.displayWidth,780);assert.equal(phoneFit.width,390);assert.equal(phoneFit.layoutDevice,'mobile');
const actualFit=geo('desktop',{zoom:'canvas'},800,450,{width:1600,height:900});
assert.deepEqual([actualFit.displayWidth,actualFit.displayHeight],[800,450]);
assert.deepEqual(previewFns.layoutPreviewCanvasSize(1000,400,700),{width:700,height:400});
assert.deepEqual(previewFns.layoutPreviewCanvasSize(10,10,200),{width:200,height:180});
assert.deepEqual(previewFns.layoutPreviewNormalize('desktop',{canvas:{width:650,height:500},zoom:'canvas'}).canvas,{width:650,height:500});
assert.equal(previewFns.layoutPreviewNormalize('desktop',{canvas:{width:-1,height:500}}).canvas,null);
console.log('system DPI, independent preview zoom and canvas resize regression passed');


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
assert.ok(geometryFns.spacingCSS({'spacing.mobile.overviewMetrics.cardColumns':0},'mobile','overview').includes('repeat(auto-fit,minmax(min(100%,max(145px,calc((100% - 4px) / 2))),1fr))'));
assert.equal(vp('desktop',{size:'qhd',systemScale:125,browserScale:125}).width,1638);
assert.equal(vp('desktop',{size:'qhd',systemScale:125,browserScale:80}).width,2560);
const current=geo('desktop',{size:'qhd',systemScale:125,zoom:'auto'},500,Infinity,{width:1536,height:804});
assert.equal(current.width,1536);assert.equal(current.height,804);assert.equal(current.transformX,current.transformY);
assert.ok(previewSource.includes("'data-system-density'"));
assert.ok(previewSource.includes("live.root"));
assert.ok(previewSource.includes("layoutPreviewNavigation(doc,viewport.width"));
assert.ok(previewSource.includes("layoutDevice:width<=900?'mobile':'desktop'"));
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

const compactNav=f.spacingCSS(compactBuiltin,'desktop','tasksView');
const compactNavHeight='min-height:38px!important;padding:4px 8px!important;gap:5px!important';
const compactButtonHeight='height:28px!important;min-height:28px!important;padding:3px 9px!important';
const compactSubnav='padding:5px 8px!important;gap:5px!important;min-height:0!important';
assert.ok(compactNav.includes(compactNavHeight), 'compact module navigation uses the unified compact height');
assert.ok(compactNav.includes(compactButtonHeight), 'compact first-level navigation buttons share a compact height');
assert.ok(compactNav.includes(compactSubnav), 'compact second-level action bars use compact padding and gaps');
assert.ok(compactNav.includes('min-width:76px!important'), 'compact second-level action buttons use a reasonable minimum width');
assert.ok(compactNav.includes('#termActions'), 'compact terminal action navigation is included');
assert.ok(compactNav.includes('margin-block-end:4px!important'), 'compact top-level module spacing is exactly 4px');
const compactFiles=f.spacingCSS(compactBuiltin,'desktop','filesView');
assert.ok(compactFiles.includes('min-height:38px!important;padding:4px 8px!important;gap:5px!important'), 'file management primary navigation uses compact dimensions');
assert.ok(compactFiles.includes('#fmWindowActions .fmDesktopActions'), 'file management secondary navigation is explicitly covered');
assert.ok(compactFiles.includes('gap:4px!important'), 'file management module spacing uses a 4px flex gap');
assert.ok(compactFiles.includes('gap:5px!important;padding:0!important;margin:0!important'), 'file management secondary controls use the compact 5px gap');
for(const mode of ['standard','relaxed']){
 const navCss=f.spacingCSS(f.spacingBuiltinSnapshot(mode),'desktop','tasksView');
 assert.ok(navCss.includes(compactNavHeight), mode+' legacy density still uses the fixed compact navigation baseline');
}
assert.ok(f.spacingCSS({...compactBuiltin,'spacing.desktop.global.moduleGap':5},'desktop','tasksView').includes(compactNavHeight),'custom values keep the compact baseline');
console.log('compact module navigation regression passed');

const allControls=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {spacingCSS,spacingEditableFields,spacingPages,spacingFields,spacingFieldChanges,spacingValid};')(()=>({matches:false}));
let checkedControls=0;
for(const device of ['desktop','mobile'])for(const [scope,definition] of Object.entries(allControls.spacingPages)){
 if(scope.startsWith('preset'))continue;
 const targets=Object.entries(allControls.spacingPages).filter(([k,p])=>p.root&&!['settings','terminalView'].includes(k)).map(([k])=>k).filter(k=>{
  if(scope==='global'||scope==='sidebar'||scope===k)return true;
  for(let a=k;a;a=allControls.spacingPages[a]?.parent)if(a===scope)return true;
  return scope.startsWith('overview')&&k==='overview'||scope.startsWith('quality')&&k==='quality';
 });
 for(const field of allControls.spacingEditableFields(scope,device)){
  const [,lo,hi]=allControls.spacingFields[field],low=allControls.spacingFieldChanges({},device,scope,field,lo),high=allControls.spacingFieldChanges({},device,scope,field,hi);
  assert.ok(Object.entries({...low,...high}).every(([k,v])=>allControls.spacingValid(k,v)),device+'/'+scope+'/'+field+' validation');
  assert.ok(targets.some(target=>allControls.spacingCSS(low,device,target)!==allControls.spacingCSS(high,device,target)),device+'/'+scope+'/'+field+' does not change generated rules');
  checkedControls++;
 }
}
console.log('Per-control rule mutation audit passed: '+checkedControls+' device/scope/field combinations');

assert.ok(allControls.spacingEditableFields('tasksView','desktop').includes('cardHeight'));
assert.ok(!allControls.spacingEditableFields('tasksView','desktop').includes('cardMinHeight'));
assert.ok(allControls.spacingCSS({'spacing.desktop.tasksView.cardHeight':180},'desktop','tasksView').includes('height:180px!important;min-height:0!important;max-height:180px!important'));

const taskMigrationChanges=[];migrationFns({'spacing.schemaVersion':2,'spacing.desktop.tasksView.cardColumns':3,'spacing.desktop.dnsView.cardColumns':2,'spacing.desktop.tasksView.cardHeight':200},taskMigrationChanges).spacingEnsureCompactDefault();
assert.deepEqual(taskMigrationChanges,[{'spacing.schemaVersion':5,'spacing.desktop.tasksView.cardColumns':1,'spacing.desktop.dnsView.cardColumns':1}]);
assert.ok(allControls.spacingCSS({},'desktop','tasksView').includes('grid-template-columns:minmax(215px,1fr) minmax(0,3.2fr) 172px!important'));
assert.ok(!allControls.spacingCSS({},'mobile','tasksView').includes('grid-template-columns:minmax(215px,1fr) minmax(0,3.2fr) 172px!important'));

assert.equal(f.spacingResolved({},'desktop','tasksView','bottom').value,3);
assert.equal(f.spacingResolved({},'desktop','dnsView','bottom').value,3);

for(const scope of ['unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']){assert.equal(f.spacingResolved({},'desktop',scope,'cardColumns').value,1);assert.equal(f.spacingResolved({},'desktop',scope,'bottom').value,3);assert.ok(f.spacingCSS({},'desktop',scope).includes('grid-template-columns:minmax(150px,1fr) minmax(0,2.4fr)'));}
const unifiedMigrationChanges=[];migrationFns({'spacing.schemaVersion':3,'spacing.desktop.tasksView.cardColumns':2,'spacing.desktop.unifiedArchiveView.cardColumns':3,'spacing.desktop.unifiedOnewayView.cardColumns':2},unifiedMigrationChanges).spacingEnsureCompactDefault();
assert.deepEqual(unifiedMigrationChanges,[{'spacing.schemaVersion':5,'spacing.desktop.unifiedArchiveView.cardColumns':1,'spacing.desktop.unifiedOnewayView.cardColumns':1}]);

for(const scope of ['tasksView','dnsView','unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']){
 assert.equal(f.spacingResolved({},'desktop',scope,'bottom').value,3);
 assert.equal(f.spacingResolved({},'desktop',scope,'cardY').value,4);
 assert.equal(f.spacingResolved({},'mobile',scope,'bottom').value,3);
 assert.equal(f.spacingResolved({['spacing.desktop.'+scope+'.bottom']:9},'desktop',scope,'bottom').value,9);
 assert.ok(f.spacingCSS({},'desktop',scope).includes('--layout-'+scope+'-bottom:3px'));
}
assert.equal(f.spacingResolved({},'desktop','overview','bottom').value,3);

const fixedTaskPaging=new Function(source.slice(source.indexOf('function taskPageFit('),source.indexOf('function taskPageResizeRows('))+'return {taskPageFit,taskPageRowHeight};')();
for(const [width,height] of [[2048,1050],[2560,1440],[1536,650],[3840,2160]])assert.equal(fixedTaskPaging.taskPageFit(null,null,{innerWidth:width,innerHeight:height}),8);
assert.equal(fixedTaskPaging.taskPageFit(null,null,{innerWidth:390}),6);
assert.equal(fixedTaskPaging.taskPageRowHeight(936,4),113.5);
assert.equal(fixedTaskPaging.taskPageRowHeight(536,4),72);
assert.equal(fixedTaskPaging.taskPageRowHeight(516,4,2),126);
for(const scope of ['tasksView','dnsView','unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']){
 assert.ok(f.spacingCSS({},'desktop',scope).includes('height:var(--task-page-row-height,auto)!important'));
 assert.ok(!f.spacingCSS({},'mobile',scope).includes('height:var(--task-page-row-height,auto)!important'));
}
assert.ok(!f.spacingCSS({'spacing.desktop.tasksView.cardHeight':180},'desktop','tasksView').includes('height:var(--task-page-row-height,auto)!important'));

const compactFileBars=f.spacingCSS({},'desktop','filesView');
assert.ok(compactFileBars.includes('#fmStorageHost .fmStoragePanel{padding:5px 8px!important}'));
assert.ok(compactFileBars.includes('#fmStorageHost .fmConnection{height:28px!important;min-height:28px!important'));
assert.ok(compactFileBars.includes('#fmDock{padding-inline:8px!important}'));
assert.ok(compactFileBars.includes('#fmDock{padding-block:3px!important}'));
assert.ok(compactFileBars.includes('#fmDock{min-height:44px!important'));
assert.ok(compactFileBars.includes('#fmDock .fmWindowTabs{min-height:38px!important;padding:2px 1px!important'));
assert.ok(!f.spacingCSS({'spacing.desktop.filesView.modulePadY':7},'desktop','filesView').includes('#fmDock{padding-block:3px!important}'));
assert.ok(!f.spacingCSS({'spacing.desktop.filesView.cardPadding':9},'desktop','filesView').includes('#fmStorageHost .fmStoragePanel{padding:5px 8px!important}'));
assert.ok(!f.spacingCSS({},'mobile','filesView').includes('#fmDock{min-height:44px!important'));

for(const scope of ['terminalHosts','terminalCommands']){
 const css=f.spacingCSS({},'desktop',scope);
 assert.ok(css.includes('.termHostToolbar{padding-block:var(--layout-'+scope+'-cardPadding)!important'));
 assert.ok(f.spacingCSS({['spacing.desktop.'+scope+'.cardPadding']:10},'desktop',scope).includes('--layout-'+scope+'-cardPadding:10px'));
}
const webdavLayout=f.spacingCSS({},'desktop','settingWebdav');
assert.ok(webdavLayout.includes('.settingsBody{grid-template-columns:minmax(0,1fr)!important}'));
assert.ok(webdavLayout.includes('.webdavOptionsCard{grid-column:1/-1}'));
assert.ok(!compactCss.includes('[data-profile-service=webdav] .configCardGrid{display:contents}'));
for(const scope of ['unifiedArchiveView','unifiedOnewayView','unifiedTwowayView'])assert.ok(f.spacingCSS({},'desktop',scope).includes('.unifiedContent > p.muted{grid-column:1/-1;margin:0!important;padding:8px 12px!important'));

const statusSizing=new Function(source.slice(source.indexOf('function overviewStatusRowHeight('),source.indexOf('function overviewStatusResize('))+'return overviewStatusRowHeight;')();
assert.equal(statusSizing(336,4),64);
assert.equal(statusSizing(416,4),80);
assert.ok(f.spacingCSS({},'desktop','overview').includes('height:var(--overview-task-row-height,auto)!important'));
assert.ok(!f.spacingCSS({},'mobile','overview').includes('height:var(--overview-task-row-height,auto)!important'));
for(const scope of ['tasksView','dnsView'])assert.ok(f.spacingCSS({},'desktop',scope).includes('.empty{padding:8px 12px!important'));

assert.equal(f.spacingResolved({},'desktop','quality','bottom').value,3);
assert.equal(f.spacingResolved({},'mobile','quality','bottom').value,4);
assert.equal(f.spacingResolved({},'desktop','quality','moduleGap').value,4);
assert.ok(f.spacingCSS({},'desktop','quality').includes('#qualityResults{display:grid;min-width:0;align-content:start}'));
assert.ok(f.spacingCSS({},'desktop','quality').includes('#qualityResults > :is(.qualityMetrics,.qualityListing,.qualityHint,.qualityNotes){margin-block:0!important}'));

assert.ok(compactCss.includes('#qualityStatusModule .qualityListHead{background:transparent;'));
assert.ok(!compactCss.includes('#qualityStatusModule .qualityListHead{background:var(--surface)'));

const qualityToolbarCSS=f.spacingCSS({},'desktop','quality');
assert.equal(f.spacingResolved({},'desktop','qualityToolbar','modulePadX').value,8);
assert.equal(f.spacingResolved({},'desktop','qualityToolbar','modulePadY').value,4);
assert.equal(f.spacingResolved({},'desktop','qualityToolbar','toolbarGap').value,6);
assert.ok(qualityToolbarCSS.includes('.qualityToolbar{padding-inline:8px!important}'));
assert.ok(qualityToolbarCSS.includes('.qualityToolbar{padding-block:4px!important}'));
assert.ok(qualityToolbarCSS.includes('.qualityToolbar{display:flex!important;flex-wrap:nowrap!important;align-items:center!important'));
assert.ok(qualityToolbarCSS.includes('.qualityToolbar :is(.qualitySourceField,.qualityPeriod){gap:var(--layout-qualityToolbar-toolbarGap)!important}'));
assert.ok(f.spacingCSS({'spacing.desktop.qualityToolbar.modulePadX':11,'spacing.desktop.qualityToolbar.modulePadY':7},'desktop','quality').includes('.qualityToolbar{padding-inline:11px!important}'));
assert.ok(f.spacingCSS({'spacing.desktop.qualityToolbar.cardPadding':9},'desktop','quality').includes('.qualityToolbar{padding-block:9px!important}'));
assert.ok(!f.spacingCSS({},'mobile','quality').includes('.qualityToolbar{display:flex!important;flex-wrap:nowrap!important'));

assert.equal(f.spacingResolved({},'desktop','filesView','headingMinHeight').value,32);
assert.equal(f.spacingResolved({},'desktop','filesView','headingPadY').value,2);
assert.equal(f.spacingResolved({},'desktop','filesView','headingActionHeight').value,26);
assert.ok(compactFileBars.includes('.fmWindow .fmTitleBar{min-height:32px!important}'));
assert.ok(compactFileBars.includes('.fmWindow .fmTitleBar{padding-block:2px!important}'));
assert.ok(compactFileBars.includes('.fmTitleBar .fmWindowControl{height:26px!important}'));
assert.ok(f.spacingCSS({'spacing.desktop.filesView.headingMinHeight':38},'desktop','filesView').includes('.fmTitleBar{min-height:38px!important}'));
assert.ok(!f.spacingCSS({},'mobile','filesView').includes('.fmTitleBar{min-height:32px!important}'));

const advancedSpacing=f.spacingCSS({},'desktop','settingAdvanced');
for(const [property,value] of [['padding-inline',12],['padding-block',10],['border-radius',9],['border-width',1]]){
 assert.ok(advancedSpacing.includes('#systemPreferences .systemPrefCard{'+property+':'+value+'px!important}'));
 assert.ok(advancedSpacing.includes('#advancedPanel{'+property+':'+value+'px!important}'));
}
for(const [property,value] of [['padding-inline',10],['padding-block',5]]){
 assert.ok(advancedSpacing.includes('#systemPreferences .systemPrefHeading{'+property+':'+value+'px!important}'));
 assert.ok(advancedSpacing.includes('#advancedPanel > .systemPrefBackupHeading{'+property+':'+value+'px!important}'));
}
const customAdvancedSpacing=f.spacingCSS({'spacing.desktop.settingAdvanced.cardPaddingX':18,'spacing.desktop.settingAdvanced.headingPadY':7},'desktop','settingAdvanced');
assert.ok(customAdvancedSpacing.includes('#advancedPanel{padding-inline:18px!important}'));
assert.ok(customAdvancedSpacing.includes('#advancedPanel > .systemPrefBackupHeading{padding-block:7px!important}'));

const integrationCases=[['tasksView','taskPageCount',8,9,'tasksView','--layout-taskPageCount:9'],['overviewDns','overviewPageCount',5,7,'overview','--layout-overviewPageCount:7'],['qualityRank','rankRowCount',10,12,'quality','--layout-rankRowCount:12'],['filesView','dockHeight',44,48,'filesView','min-height:48px!important'],['filesView','storagePadX',8,13,'filesView','padding:5px 13px!important'],['qualityToolbar','toolbarControlHeight',34,38,'quality','height:38px;min-height:38px'],['dnsView','emptyPadX',12,18,'dnsView','padding:8px 18px!important'],['tasksView','navBarHeight',38,44,'tasksView','min-height:44px!important']];
for(const [scope,field,baseline,value,target,css] of integrationCases){
 const key='spacing.desktop.'+scope+'.'+field;
 assert.equal(f.spacingResolved({},'desktop',scope,field).value,baseline);
 assert.ok(f.spacingValid(key,value));assert.ok(f.spacingCSS({[key]:value},'desktop',target).includes(css),key);
 assert.ok(profileFns.spacingValid('spacing.pagePreset.desktop.'+scope+'.1',{[field]:value}));
 assert.ok(profileFns.spacingValid('spacing.globalPreset.1',{[key]:value}));
}
assert.equal(fixedTaskPaging.taskPageRowHeight(936,4,1,10),90);
assert.equal(fixedTaskPaging.taskPageFit({},null,{innerWidth:2048,getComputedStyle:()=>({getPropertyValue:()=> '12'})}),12);
assert.ok(!f.spacingValid('spacing.desktop.tasksView.taskPageCount',0));
assert.ok(!f.spacingValid('spacing.desktop.tasksView.taskPageCount',8.5));

// Desktop baseline remains immutable; V1.14.52 intentionally changes three mobile scopes (FNV-1a).
const compact64Fingerprints={
  "desktop:overview": "643a4f82",
  "desktop:quality": "986ea080",
  "desktop:tasksView": "86c18cad",
  "desktop:dnsView": "bf4ae331",
  "desktop:filesView": "0f0902b2",
  "desktop:terminalMain": "c1e53710",
  "desktop:terminalHosts": "fa32e378",
  "desktop:terminalCommands": "48bd8bc0",
  "desktop:terminalSettings": "cd68bf8a",
  "desktop:unifiedArchiveView": "ddfd444f",
  "desktop:unifiedOnewayView": "81d4067c",
  "desktop:unifiedTwowayView": "51c92256",
  "desktop:settingWebdav": "b6a067f2",
  "desktop:settingGithub": "5586d88c",
  "desktop:settingCloudflare": "7fa3ec00",
  "desktop:settingMonitor": "a780f370",
  "desktop:settingEditor": "617add46",
  "desktop:settingLayout": "425c2908",
  "desktop:settingHelp": "375f047a",
  "desktop:settingAdvanced": "519a578b",
  "desktop:logsView": "1c7c1cc8",
  "mobile:overview": "0e72aaac",
  "mobile:quality": "1d4b4cce", // V1.14.56: three compact mobile summary cards on one row.
  "mobile:tasksView": "f2b31430",
  "mobile:dnsView": "fb107486",
  "mobile:filesView": "31f2b676",
  "mobile:terminalMain": "eba1156e",
  "mobile:terminalHosts": "cf4a40cc",
  "mobile:terminalCommands": "da2ba7cd",
  "mobile:terminalSettings": "042aa337",
  "mobile:unifiedArchiveView": "e016fdc9",
  "mobile:unifiedOnewayView": "9637304a",
  "mobile:unifiedTwowayView": "d40cd008",
  "mobile:settingWebdav": "e3431d8f",
  "mobile:settingGithub": "cfdef241",
  "mobile:settingCloudflare": "507cc72d",
  "mobile:settingMonitor": "234ee135",
  "mobile:settingEditor": "db4db145",
  "mobile:settingLayout": "cf52a0d7",
  "mobile:settingHelp": "49a6eea1",
  "mobile:settingAdvanced": "b8bf9e6f",
  "mobile:logsView": "b6624977"
};
function compactFingerprint(s){let h=2166136261;for(let i=0;i<s.length;i++)h=Math.imul(h^s.charCodeAt(i),16777619)>>>0;return h.toString(16).padStart(8,'0');}
for(const [key,expected] of Object.entries(compact64Fingerprints)){const [device,scope]=key.split(':');assert.equal(compactFingerprint(f.spacingCSS({},device,scope)),expected,'Default layout changed unexpectedly: '+key);}
const startup=fs.readFileSync(path.join(__dirname,'../app/static/compact-startup.css'),'utf8');
for(const device of ['desktop','mobile'])assert.ok(startup.includes(f.spacingCSS({},device,'overview').replaceAll('body[data-spacing-active]','body[data-spacing-bootstrap][data-spacing-active="overview"]')),'startup CSS differs from the compact baseline');
console.log('V1.13.64 default layout baseline: '+Object.keys(compact64Fingerprints).length+' exact fingerprints passed');

// Latest storage-picker defaults participate in the same validation and layout snapshot.
for(const device of ['desktop','mobile']){
 for(const field of ["storagePickerWidth","storagePickerHeight","storagePickerRadius","storagePickerRowHeight","storagePickerSearchHeight","storagePickerFooterHeight"])assert.ok(allControls.spacingEditableFields('filesView',device).includes(field));
 const rules=allControls.spacingCSS({},device,'filesView');assert.ok(rules.includes('--fm-picker-default-width:360px'));assert.ok(rules.includes('--fm-picker-default-height:440px'));
 assert.ok(allControls.spacingCSS({['spacing.'+device+'.filesView.storagePickerWidth']:520},device,'filesView').includes('--fm-picker-default-width:520px'));
}

const adaptiveFns=new Function('matchMedia',source.slice(0,source.indexOf('function spacingRefresh('))+'return {fittedRowHeight,spacingCSS,spacingEditableFields};')(()=>({matches:false}));
for(const [args,expected] of [[[600,15,1,36,32,48],40],[[1000,15,1,36,32,48],48],[[300,15,1,36,32,48],32],[[300,15,0,42,32,48],42],[[600,15,1,36,50,32],50],[[900,15,1,36,32,0],60],[[901,15,1,36,32,0],60.0625],[[300,15,1,36,32,0],32]])assert.equal(adaptiveFns.fittedRowHeight(...args),expected);
for(const device of ['desktop','mobile'])for(const scope of ["filesView","terminalHosts","terminalCommands","logsView","quality"]){for(const field of ["tableRowMode","tableRowFixedHeight","tableRowMaxHeight","tableRowFontSize"])assert.ok(adaptiveFns.spacingEditableFields(scope,device).includes(field));assert.ok(adaptiveFns.spacingCSS({['spacing.'+device+'.'+scope+'.tableRowMode']:0},device,scope).includes('--fit-row-mode:0'));}
