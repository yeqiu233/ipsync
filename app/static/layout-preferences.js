'use strict';
// Spacing settings are independent of business configuration and window geometry.
const spacingFields={top:['页面顶部边距',0,32,8],left:['页面左侧边距',0,32,8],right:['页面右侧边距',0,32,8],bottom:['页面底部边距',0,32,4],navGap:['导航栏与内容间距',0,32,6],moduleGap:['模块间距',0,32,6],cardX:['卡片横向间距',0,32,6],cardY:['卡片纵向间距',0,32,6],rowGap:['数据行间距',0,24,4],cardPadding:['卡片内部边距',0,32,8],rowPadding:['数据行上下内边距',0,24,5],toolbarGap:['工具栏控件间距',0,32,6],fieldGap:['表单字段间距',0,32,8],menuGap:['菜单项间距',0,24,4],menuHeight:['菜单最小高度',28,64,36],navWidth:['侧边栏宽度',150,300,218]};
const spacingBase=['top','left','right','bottom','navGap','moduleGap','toolbarGap'],spacingCards=['cardX','cardY','cardPadding'],spacingRows=['rowGap','rowPadding'];
const spacingPages={
 global:{label:'全局默认',fields:Object.keys(spacingFields)},
 overview:{label:'系统状态 · 概览',root:'#overview',fields:[...spacingBase,...spacingCards,...spacingRows]},
 overviewMetrics:{label:'　概览 · 指标卡片',parent:'overview',fields:spacingCards},
 overviewSync:{label:'　概览 · 任务管理状态',parent:'overview',fields:[...spacingRows,'cardPadding']},
 overviewDns:{label:'　概览 · DNS 管理状态',parent:'overview',fields:[...spacingRows,'cardPadding']},
 quality:{label:'系统状态 · 优选统计',root:'#overview',fields:[...spacingBase,...spacingCards,'rowGap']},
 qualityMetrics:{label:'　优选统计 · 指标卡片',parent:'quality',fields:spacingCards},
 qualityRank:{label:'　优选统计 · 国家/地区分布',parent:'quality',fields:['cardX','rowGap']},
 qualityToolbar:{label:'　优选统计 · 数据来源工具栏',parent:'quality',fields:['toolbarGap','cardPadding']},
 tasksView:{label:'任务管理',root:'#tasksView',fields:[...spacingBase,...spacingCards,'fieldGap']},
 dnsView:{label:'DNS 管理',root:'#dnsView',fields:[...spacingBase,...spacingCards,'fieldGap']},
 filesView:{label:'文件管理',root:'#filesView',fields:[...spacingBase,'rowPadding']},
 terminalView:{label:'在线终端 · 全部子页',root:'#terminalView',fields:[...spacingBase,...spacingCards,'rowPadding','fieldGap']},
 terminalMain:{label:'　终端 · 会话',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,'cardPadding']},
 terminalHosts:{label:'　终端 · 主机管理',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,'rowPadding']},
 terminalCommands:{label:'　终端 · 快速命令',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,'rowPadding']},
 terminalSettings:{label:'　终端 · 终端配置',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,...spacingCards,'fieldGap']},
 unifiedArchiveView:{label:'万物同源 · 压缩上传',root:'#unifiedView',fields:[...spacingBase,...spacingCards]},
 unifiedOnewayView:{label:'万物同源 · 单向同步',root:'#unifiedView',fields:[...spacingBase,...spacingCards]},
 unifiedTwowayView:{label:'万物同源 · 双向同步',root:'#unifiedView',fields:[...spacingBase,...spacingCards]},
 settings:{label:'高级设置 · 全部子页',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingWebdav:{label:'　高级设置 · WebDAV 配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingGithub:{label:'　高级设置 · GitHub 配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingCloudflare:{label:'　高级设置 · CloudFlare 配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingMonitor:{label:'　高级设置 · 定时监控配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingEditor:{label:'　高级设置 · 编辑器配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingLayout:{label:'　高级设置 · 界面布局',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingHelp:{label:'　高级设置 · 帮助设置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingAdvanced:{label:'　高级设置 · 系统设置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 logsView:{label:'运行日志',root:'#logsView',fields:[...spacingBase,'rowPadding']},
 sidebar:{label:'左侧导航栏',fields:['menuGap','menuHeight','navWidth']},
 preset1:{label:'自定义方案 1',fields:Object.keys(spacingFields)},preset2:{label:'自定义方案 2',fields:Object.keys(spacingFields)},preset3:{label:'自定义方案 3',fields:Object.keys(spacingFields)}
};
const spacingKey=(device,scope,field)=>'spacing.'+device+'.'+scope+'.'+field;
const spacingGlobalProfileKey=slot=>'spacing.globalPreset.'+slot;
const spacingPageProfileKey=(device,scope,slot)=>'spacing.pagePreset.'+device+'.'+scope+'.'+slot;
const spacingObject=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const spacingIsPage=scope=>Object.hasOwn(spacingPages,scope)&&!scope.startsWith('preset');
function spacingScalarValid(key,value,activeOnly=false){
 const m=/^spacing\.(desktop|mobile)\.([A-Za-z0-9]+)\.([A-Za-z0-9]+)$/.exec(key);
 if(!m||!Object.hasOwn(spacingPages,m[2])||activeOnly&&!spacingIsPage(m[2])||!Object.hasOwn(spacingFields,m[3])||!spacingPages[m[2]].fields.includes(m[3]))return false;
 const [,lo,hi]=spacingFields[m[3]];
 return value===null||(Number.isInteger(value)&&value>=lo&&value<=hi);
}
function spacingValid(key,value){
 if(/^spacing\.globalPreset\.[123]$/.test(key))return value===null||(spacingObject(value)&&Object.keys(value).length<=1000&&Object.entries(value).every(([k,v])=>v!==null&&spacingScalarValid(k,v,true)));
 const page=/^spacing\.pagePreset\.(desktop|mobile)\.([A-Za-z0-9]+)\.([123])$/.exec(key);
 if(page){
  const [,device,scope]=page;
  return spacingIsPage(scope)&&(value===null||(spacingObject(value)&&Object.keys(value).length<=spacingPages[scope].fields.length&&Object.entries(value).every(([f,v])=>v!==null&&spacingScalarValid(spacingKey(device,scope,f),v,true))));
 }
 return spacingScalarValid(key,value);
}
function spacingGlobalSnapshot(values){
 return Object.fromEntries(Object.entries(values).filter(([k,v])=>v!==null&&spacingScalarValid(k,v,true)));
}
function spacingGlobalApply(values,snapshot){
 if(!spacingValid(spacingGlobalProfileKey(1),snapshot)||snapshot===null)throw Error('全局布局方案无效');
 // Restore the entire layout (both devices), including removing overrides absent from the snapshot.
 return {...Object.fromEntries(Object.keys(spacingGlobalSnapshot(values)).map(k=>[k,null])),...snapshot};
}
function spacingPageSnapshot(values,device,scope){
 return Object.fromEntries(spacingPages[scope].fields.map(f=>[f,spacingResolved(values,device,scope,f).value]).filter(([,v])=>v!==null));
}
function spacingPageProfile(values,device,scope,slot){
 const saved=values[spacingPageProfileKey(device,scope,slot)];
 if(spacingObject(saved)&&spacingValid(spacingPageProfileKey(device,scope,slot),saved))return {saved,legacy:false};
 // Retain access to the old shared templates without writing to them or overwriting other pages.
 const legacy=Object.fromEntries(spacingPages[scope].fields.map(f=>[f,values[spacingKey(device,'preset'+slot,f)]]).filter(([f,v])=>v!==undefined&&v!==null&&spacingScalarValid(spacingKey(device,scope,f),v,true)));
 return Object.keys(legacy).length?{saved:legacy,legacy:true}:null;
}
function spacingPageApply(device,scope,profile){
 if(!profile||!spacingValid(spacingPageProfileKey(device,scope,1),profile.saved))throw Error('页面布局方案无效');
 const changes=profile.legacy?{}:Object.fromEntries(spacingPages[scope].fields.map(f=>[spacingKey(device,scope,f),null]));
 for(const [f,v] of Object.entries(profile.saved))changes[spacingKey(device,scope,f)]=v;
 return changes;
}
function spacingResolved(values,device,scope,field){
 for(let s=scope;s;s=spacingPages[s]?.parent||(s==='global'?null:'global')){
  const k=spacingKey(device,s,field),v=values[k];
  if(v!==null&&v!==undefined&&spacingValid(k,v))return {value:v,source:s};
 }
 return {value:null,source:null};
}
const spacingStorage='ipsync.spacing.v1';
function spacingRead(){try{return Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem(spacingStorage)||'{}')).filter(([k,v])=>spacingValid(k,v)));}catch(_){return {};}}
function spacingAccept(values){localStorage.setItem(spacingStorage,JSON.stringify(Object.fromEntries(Object.entries(values).filter(([k,v])=>spacingValid(k,v)&&v!==null))));}
const spacingMedia=matchMedia('(max-width:680px)');
let spacingDevice=spacingMedia.matches?'mobile':'desktop',spacingScope='overview',spacingStyle=null,spacingSaveStatus=null;
function spacingActiveScope(){
 if(activeView==='overview')return document.getElementById('qualityStatusModule').hidden?'overview':'quality';
 if(activeView==='settings')return 'setting'+activeSetting[0].toUpperCase()+activeSetting.slice(1);
 if(activeView==='terminalView'){
  for(const [id,scope] of [['termHostsTab','terminalHosts'],['termCommandsTab','terminalCommands'],['termSettingsTab','terminalSettings']])if(document.getElementById(id)?.classList.contains('active'))return scope;
  return 'terminalMain';
 }
 return Object.hasOwn(spacingPages,activeView)?activeView:'overview';
}
function spacingCSS(values,device,scope){
 const root=spacingPages[scope]?.root;if(!root)return '';
 const prefix='body[data-spacing-active]:has('+root+':not([hidden]))',scoped=prefix+' '+root,declarations=[],rules=[];
 function put(sel,prop,field,owner=scope){
  const {value}=spacingResolved(values,device,owner,field);if(value===null)return;
  const variable='--layout-'+owner+'-'+field;
  declarations.push(variable+':'+value+'px');
  let val='var('+variable+')';
  if(prop==='padding-bottom'&&sel==='main'&&device==='mobile')val='max('+val+',env(safe-area-inset-bottom,0px))';
  rules.push((sel==='main'?prefix+' main':sel.startsWith('@')?prefix+' '+sel.slice(1):scoped+sel)+'{'+prop+':'+val+'!important}');
 }
 function cards(sel,owner=scope){put(sel,'column-gap','cardX',owner);put(sel,'row-gap','cardY',owner);}
 for(const [prop,f] of [['padding-top','top'],['padding-left','left'],['padding-right','right'],['padding-bottom','bottom']])put('main',prop,f);
 put(' > .pageHead','margin-bottom','navGap');
 put(' > :is(.modulePageActions,.taskPageActions,.fmWindowActions)','margin-bottom','moduleGap');
 put(' > .pageHead','gap','toolbarGap');
 if(scope==='overview'){
  cards(' > .metrics','overviewMetrics');put(' > .metrics > .metric','padding','cardPadding','overviewMetrics');
  put(' > .metrics','margin-bottom','moduleGap');put(' #statusPanel','gap','moduleGap');
  for(const [id,owner] of [['#statusList','overviewSync'],['#dnsStatusList','overviewDns']]){
   put(' '+id,'row-gap','rowGap',owner);put(' '+id+' > .stateRow','padding-block','rowPadding',owner);put(' '+id,'padding','cardPadding',owner);
  }
 }else if(scope==='quality'){
  put(' #qualityStatusModule .qualityBody','gap','moduleGap');put(' #qualityResults','gap','moduleGap');
  cards(' #qualityStatusModule .qualityMetrics','qualityMetrics');put(' #qualityStatusModule .qualityMetric','padding','cardPadding','qualityMetrics');
  put(' #qualityStatusModule .qualityToolbar','gap','toolbarGap','qualityToolbar');put(' #qualityStatusModule .qualityToolbar','padding','cardPadding','qualityToolbar');
  put(' #qualityStatusModule .qualityRankGrid','column-gap','cardX','qualityRank');put(' #qualityStatusModule .qualityRankGrid','row-gap','rowGap','qualityRank');
 }else if(scope==='tasksView'||scope==='dnsView'){
  const list=scope==='tasksView'?' #tasks':' #dnsTasks';cards(list);
  put(list+' > .task :is(.taskHead,.taskCardDetails,.taskCardFooter)','padding','cardPadding');
  put(list+' > .task .taskCardDetails','gap','fieldGap');put(' > .taskPageActions','gap','toolbarGap');
 }else if(scope==='filesView'){
  put(' > :is(#fmStorageHost,#fmWindowActions)','margin-bottom','moduleGap');put(' > #fmDock','margin-top','moduleGap');
  put(' :is(.fmPageHead,.fmToolbar,.fmDesktopActions,.fmStoragePanel)','gap','toolbarGap');put(' .fmWindow .fmTable td','padding-block','rowPadding');
 }else if(scope.startsWith('terminal')){
  put(' #termMain','gap','moduleGap');put(' :is(#termAux,#serverPanel)','margin-top','moduleGap');
  put(' :is(.termTabBar,.termCommandBar,.termHostToolbar,.terminalSettingsActions)','gap','toolbarGap');
  cards(' .terminalSettingsGrid');put(' .terminalSettingsForm','gap','fieldGap');put(' :is(.terminalSettingsCard,.termScreen)','padding','cardPadding');put(' .termHostTableWrap td','padding-block','rowPadding');
 }else if(scope.startsWith('unified')){
  put(' .unifiedContent','margin-top','moduleGap');cards(' .unifiedContent');put(' .unifiedCard','padding','cardPadding');put(' > .taskPageActions','gap','toolbarGap');
 }else if(scope.startsWith('setting')){
  put(' :is(.settingsBody,#systemPreferences,#helpPreferences,#monitorTool,#layoutPreferences)','gap','moduleGap');
  put(' :is(.settingsPanel>.heading,#advancedPanel)','margin-bottom','moduleGap');
  cards(' :is(.configCardGrid,.monitorManagementGrid,.spacingEditorGrid)');
  put(' :is(.systemPrefCard,.configCard,.monitorSettingsCard,.helpPrefCard,.spacingPanel,.externalEditorCard)','padding','cardPadding');
  put(' :is(.formgrid,.configCardFields,.systemPrefGrid,.spacingFields)','gap','fieldGap');put(' > .modulePageActions','gap','toolbarGap');
 }else if(scope==='logsView'){
  put(' > .logSubNav','margin-bottom','moduleGap');put(' :is(.logToolbar,.logFilters)','gap','toolbarGap');put(' .logDataTable td','padding-block','rowPadding');
 }
 put('@#appSidebar :is(.navlist,.navChildren)','gap','menuGap','sidebar');put('@#appSidebar .nav','min-height','menuHeight','sidebar');
 const width=spacingResolved(values,device,'sidebar','navWidth').value;if(width!==null)declarations.push('--system-nav-width:'+width+'px');
 return declarations.length?prefix+'{'+[...new Set(declarations)].join(';')+'}'+rules.join('\n'):'';
}
function spacingRefresh(draft={}){
 const scope=spacingActiveScope(),device=spacingMedia.matches?'mobile':'desktop';
 if(!spacingStyle){spacingStyle=document.createElement('style');spacingStyle.id='customSpacingRules';document.head.append(spacingStyle);}
 document.body.dataset.spacingActive=scope;
 const css=spacingCSS({...spacingRead(),...draft},device,scope);if(spacingStyle.textContent!==css)spacingStyle.textContent=css;
 scheduleQualityRank();
}
spacingMedia.addEventListener('change',spacingRefresh);
function spacingStatusUpdate(){if(spacingSaveStatus?.isConnected)spacingSaveStatus.textContent=Object.keys(displayPending).some(k=>k.startsWith('spacing.'))?(displayWriting?'正在同步设置…':'等待服务端同步（自动重试）'):'已保存到服务端';}
function spacingSave(changes){
 for(const [k,v] of Object.entries(changes))if(!spacingValid(k,v))throw Error('布局参数无效');
 spacingAccept({...spacingRead(),...changes});spacingRefresh();queueDisplayPreferences(changes);
 spacingStatusUpdate();
}
function spacingPreset(mode,f){
 const [,lo,hi,ref]=spacingFields[f];
 if(f==='navWidth')return mode==='compact'?190:mode==='relaxed'?260:218;
 if(f==='menuHeight')return mode==='compact'?32:mode==='relaxed'?44:36;
 return Math.max(lo,Math.min(hi,mode==='compact'?Math.min(ref,4):mode==='relaxed'?Math.max(ref,12):ref));
}
function renderSpacingPreferences(){
 const mount=$('layoutPreferences');if(!mount||mount.hidden)return;mount.replaceChildren();
 const panel=el('section',undefined,'spacingPanel'),heading=el('div',undefined,'spacingHeading'),intro=el('div');
 intro.append(el('h2','界面布局'),el('p','全局默认 → 页面独立 → 模块独立。未指定的参数保留当前界面样式；修改后自动保存。','muted'));
 spacingSaveStatus=el('span',Object.keys(displayPending).some(k=>k.startsWith('spacing.'))?'等待同步':'服务端保存','muted');heading.append(intro,spacingSaveStatus);panel.append(heading);
 const globalPanel=el('section',undefined,'spacingGlobalProfiles'),globalBar=el('div',undefined,'spacingControlBar'),globalSlots=el('select'),globalHint=el('small',undefined,'muted');
 globalPanel.append(el('h3','全局布局方案'),el('p','每套保存所有页面、模块、侧边栏以及 PC / 移动端设置；应用后整体切换，未保存的当前布局会被替换。','muted'));
 globalSlots.setAttribute('aria-label','全局布局方案');
 for(let i=1;i<=3;i++){const o=el('option','全局方案 '+i+(Object.hasOwn(spacingRead(),spacingGlobalProfileKey(i))?' · 已保存':' · 未保存'));o.value=String(i);globalSlots.append(o);}
 function showGlobal(){const saved=spacingRead()[spacingGlobalProfileKey(globalSlots.value)];globalHint.textContent=spacingObject(saved)?'已保存 '+Object.keys(saved).length+' 项自定义参数（含两种设备）':'尚未保存，可将当前整套布局保存到此方案。';}
 globalSlots.onchange=showGlobal;showGlobal();
 globalBar.append(globalSlots,button('保存整套布局',async()=>{
  const slot=globalSlots.value,k=spacingGlobalProfileKey(slot);
  if(!await uiConfirm('将当前全部页面、模块及 PC / 移动端布局保存到全局方案 '+slot+'？已有同名方案将被覆盖。',{title:'保存全局布局',confirmText:'保存'}))return;
  spacingSave({[k]:spacingGlobalSnapshot(spacingRead())});globalSlots.selectedOptions[0].textContent='全局方案 '+slot+' · 已保存';showGlobal();
 }),button('应用整套布局',async()=>{
  const slot=globalSlots.value,saved=spacingRead()[spacingGlobalProfileKey(slot)];
  if(!spacingObject(saved)){notice('请先保存该全局方案');return;}
  if(!await uiConfirm('应用全局方案 '+slot+'？所有页面及两种设备的当前布局将被替换，其他已保存方案及业务配置不受影响。',{title:'切换全局布局',confirmText:'应用',tone:'warning'}))return;
  spacingSave(spacingGlobalApply(spacingRead(),saved));renderSpacingPreferences();notice('已应用全局方案 '+slot);
 },'primary'));
 globalPanel.append(globalBar,globalHint);panel.append(globalPanel);
 const bar=el('div',undefined,'spacingControlBar'),device=el('select'),scope=el('select');
 function opt(select,v,label){const o=el('option',label);o.value=v;select.append(o);}
 opt(device,'desktop','PC 端（宽度 > 680px）');opt(device,'mobile','移动端（宽度 ≤ 680px）');device.value=spacingDevice;device.setAttribute('aria-label','设备类型');
 for(const [v,p] of Object.entries(spacingPages))if(!v.startsWith('preset'))opt(scope,v,p.label);scope.value=spacingScope;scope.setAttribute('aria-label','设置范围');
 device.onchange=()=>{spacingRefresh();spacingDevice=device.value;renderSpacingPreferences();};scope.onchange=()=>{spacingRefresh();spacingScope=scope.value;renderSpacingPreferences();};bar.append(device,scope);panel.append(bar);
 const toolbar=el('div',undefined,'spacingControlBar'),fields=spacingPages[spacingScope].fields,key=f=>spacingKey(spacingDevice,spacingScope,f);
 const update=changes=>{spacingSave(changes);renderSpacingPreferences();};
 for(const [mode,label] of [['compact','紧凑'],['standard','标准'],['relaxed','宽松']])toolbar.append(button(label,()=>update(Object.fromEntries(fields.map(f=>[key(f),spacingPreset(mode,f)])))));
 toolbar.append(button('恢复当前范围默认',()=>update(Object.fromEntries(fields.map(f=>[key(f),null])))),button('恢复全部布局默认',async()=>{if(await uiConfirm('清除两种设备的全部自定义间距和方案？其他系统设置不受影响。',{title:'恢复默认',confirmText:'恢复',tone:'warning'}))update(Object.fromEntries(Object.keys(spacingRead()).map(k=>[k,null])));},'danger'));panel.append(toolbar);
 const editor=el('div',undefined,'spacingEditorGrid'),list=el('div',undefined,'spacingFields'),preview=el('div',undefined,'spacingPreview'),canvas=el('div',undefined,'spacingCanvas'),aside=el('div',undefined,'spacingCanvasNav'),main=el('div',undefined,'spacingCanvasMain'),head=el('div','页面导航','spacingCanvasHead'),metrics=el('div',undefined,'spacingCanvasMetrics');
 for(const n of ['系统状态','任务管理','DNS 管理','文件管理'])aside.append(el('div',n));
 for(const n of ['监控状态','启用任务','异常任务','最近轮询'])metrics.append(el('div',n));main.append(head,metrics);
 for(const n of ['模块一','模块二']){const block=el('div',undefined,'spacingCanvasBlock'),rows=el('div',undefined,'spacingCanvasRows');rows.append(el('div','数据行 1'),el('div','数据行 2'));block.append(el('strong',n),rows);main.append(block);}canvas.append(aside,main);
 let draft={};
 function drawPreview(){const values={...spacingRead(),...draft};for(const [f,meta] of Object.entries(spacingFields)){const n=spacingResolved(values,spacingDevice,spacingScope,f).value??meta[3];canvas.style.setProperty('--demo-'+f,n*.55+'px');}canvas.classList.toggle('spacingCanvasMobile',spacingDevice==='mobile');}
 preview.append(el('h3','实时预览（示意）'),el('p','示意图用于比较间距，实际页面保留自身结构和最小行高。','muted'),canvas);
 const page=spacingPages[spacingScope],target=page.root?spacingScope:page.parent;
 if(target&&target!=='global')preview.append(button('打开实际页面查看',async()=>{
  if(target==='overview'||target==='quality'){await view('overview');selectOverviewPage(target==='quality'?'quality':'overview');if(target==='quality')await loadQuality();else await refresh();}
  else if(target.startsWith('setting'))await view('settings',target==='settings'?'advanced':target.slice(7,8).toLowerCase()+target.slice(8));
  else if(target.startsWith('terminal')){await view('terminalView');const id={terminalMain:'termMainTab',terminalHosts:'termHostsTab',terminalCommands:'termCommandsTab',terminalSettings:'termSettingsTab'}[target];if(id)$(id).click();}
  else await view(target);
 }));
 for(const f of fields){
  const [name,min,max,ref]=spacingFields[f],row=el('div',undefined,'spacingField'),label=el('span',name),range=el('input'),number=el('input'),hint=el('small',undefined,'muted');
  range.type='range';range.min=min;range.max=max;range.step=1;range.setAttribute('aria-label',name+'滑块');number.type='number';number.min=min;number.max=max;number.step=1;number.setAttribute('aria-label',name+'像素');
  function show(){const values=spacingRead(),own=values[key(f)],r=spacingResolved(values,spacingDevice,spacingScope,f);range.value=number.value=r.value??ref;hint.textContent=own!==null&&own!==undefined?'独立设置 · '+own+' px':r.value!==null?'继承 '+spacingPages[r.source].label.trim()+' · '+r.value+' px':'原样式（滑块为参考值）';}
  function save(n){if(!Number.isInteger(n)||n<min||n>max){show();notice('请输入 '+min+' 至 '+max+' 的整数',true);return;}delete draft[key(f)];spacingSave({[key(f)]:n});show();drawPreview();}
  range.oninput=()=>{draft[key(f)]=Number(range.value);number.value=range.value;hint.textContent='预览 · '+range.value+' px';spacingRefresh(draft);drawPreview();};
  range.onchange=()=>save(Number(range.value));number.onchange=()=>save(number.value===''?NaN:Number(number.value));
  row.append(label,range,number,button('继承',()=>{delete draft[key(f)];spacingSave({[key(f)]:null});show();drawPreview();}),hint);show();list.append(row);
 }
 editor.append(list,preview);panel.append(editor);
 const copies=el('div',undefined,'spacingControlBar'),dest=el('select');dest.setAttribute('aria-label','复制目标页面');
 for(const [v,p] of Object.entries(spacingPages))if(v!==spacingScope&&v!=='global'&&!v.startsWith('preset'))opt(dest,v,p.label);
 copies.append(el('span','复制到'),dest,button('复制',async()=>{const t=dest.value;if(!t||!await uiConfirm('复制到「'+spacingPages[t].label.trim()+'」？仅覆盖共同支持的自定义字段。',{title:'复制布局',confirmText:'复制'}))return;const values=spacingRead(),changes={};for(const f of fields)if(spacingPages[t].fields.includes(f)){const n=spacingResolved(values,spacingDevice,spacingScope,f).value;if(n!==null)changes[spacingKey(spacingDevice,t,f)]=n;}if(Object.keys(changes).length)update(changes);else notice('没有可复制的自定义参数');}));
 const slots=el('select');slots.setAttribute('aria-label','当前范围独立方案');
 const pageSlotLabel=i=>{const p=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,i);return '当前范围方案 '+i+(p?p.legacy?' · 旧版共享模板':' · 已保存':' · 未保存');};
 for(let i=1;i<=3;i++)opt(slots,String(i),pageSlotLabel(i));
 const localBar=el('div',undefined,'spacingControlBar');localBar.append(el('span','当前范围独立方案'),slots,button('保存当前范围',async()=>{
  const slot=slots.value,k=spacingPageProfileKey(spacingDevice,spacingScope,slot);
  if(!await uiConfirm('仅保存当前设备、当前设置范围到方案 '+slot+'？不会覆盖其他页面或全局方案。',{title:'保存独立布局',confirmText:'保存'}))return;
  spacingSave({[k]:spacingPageSnapshot(spacingRead(),spacingDevice,spacingScope)});slots.selectedOptions[0].textContent=pageSlotLabel(slot);
 }),button('应用当前范围',()=>{
  const p=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,slots.value);if(!p){notice('该范围尚未保存方案');return;}update(spacingPageApply(spacingDevice,spacingScope,p));
 }));
 panel.append(localBar);
 panel.append(copies);mount.append(panel);drawPreview();
}
window.addEventListener('ipSharedDisplayLoaded',()=>{spacingRefresh();if(activeView==='settings'&&activeSetting==='layout')renderSpacingPreferences();});
