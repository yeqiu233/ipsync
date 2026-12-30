'use strict';
/* Contextual help for static pages and dynamic dialogs. No task API calls. */
(()=>{
 if(window.ipHelp?.refresh)return;
 const catalog=window.ipHelpContent||{};
 const normalize=value=>String(value||'').replace(/^[＋+]\s*/,'').replace(/\s*[▾▴›→↑↓]\s*$/,'').replace(/^[↑↓←]\s*/,'').replace(/\s+/g,' ').trim();
 const actionParents='.navlist,.navChildren,.taskPageNav,.taskPageActions,.modulePageNav,.modulePageActions,.actions,.unifiedActions,.fmPageHead,.fmDesktopActions,.fmConnectionChooser,.fmToolbar,.fileManagerToolbar,.fmExchangeActions,.taskCardHeadActions,.moduleHeadingActions,.unifiedToolbar,.overviewActions,.dnsActions,.dnsRowActions,.dnsReadActions,.dnsCreateActions,.dnsBulkActions,.qualityToolbar,.qualitySourceActions,.qualityDetailToolbar,.qualityRankActions,.qualityRuleButtons,.ipgGroupActions,.linkTableControls,.logToolbar,.topActions,.updateActions,.editorPageActions,.terminalSettingsActions,.instanceManagerActions,.instanceFormActions,.shareRowActions,.groupManagerToolbar,.planInlineActions,.outputFieldActions,.monitorRowActions,.systemPrefActions,.settingsBodyActions,.decisionActions,.termHostToolbar,.termTabBar,.terminalSettingsCard,.externalEditorFoot,.taskSettingTiles,.profileActions,.taskRunActions,.mdTools,.mdViews,#moreMenu,#statusPanel>div';
 const candidate='h1,h2,h3,h4,.fmConnectionCurrentLabel,.fmConnectionSearchRow>span,.spacingFieldName,.field>span:first-child,.field>div:first-child>span:first-child,.terminalSettingRow>span:first-child,.check>span:not(.taskRunSwitchInfo),.taskRunSwitchInfo>strong,.systemPrefField>strong,.systemPrefToggle strong,.taskRunGroupLabel,.metricLabel,button,.taskSettingTile';

 const settingsKey='ipsync.contextHelp.v1';
 const defaultSettings=()=>({enabled:true,leftNav:true,navItems:{},modulesEnabled:true,modules:{},dialogsEnabled:true,itemsEnabled:true,items:{},folds:{}});
 function safeKey(k){return k.length>0&&k.length<=200&&!['__proto__','constructor','prototype'].includes(k)&&!/[\x00-\x1f]/.test(k);}
 function boolMap(raw){const out={};if(raw&&typeof raw==='object'&&!Array.isArray(raw))for(const [k,v] of Object.entries(raw))if(safeKey(k)&&typeof v==='boolean')out[k]=v;return out;}
 function normalizeSettings(raw){
  const p=defaultSettings();if(!raw||typeof raw!=='object'||Array.isArray(raw))return p;
  for(const k of ['enabled','leftNav','modulesEnabled','dialogsEnabled','itemsEnabled'])if(typeof raw[k]==='boolean')p[k]=raw[k];
  p.navItems=boolMap(raw.navItems);p.items=boolMap(raw.items);p.folds=boolMap(raw.folds);
  if(raw.modules&&typeof raw.modules==='object'&&!Array.isArray(raw.modules))for(const [id,value] of Object.entries(raw.modules)){
   if(!safeKey(id)||!value||typeof value!=='object'||Array.isArray(value))continue;
   p.modules[id]={};for(const k of ['enabled','topNav','page'])if(typeof value[k]==='boolean')p.modules[id][k]=value[k];
  }
  return p;
 }
 function readSettings(){try{const raw=localStorage.getItem(settingsKey);return raw===null?null:normalizeSettings(JSON.parse(raw));}catch(_){return null;}}
 let helpSettings=readSettings()||defaultSettings(),helpLoaded=false,helpStored=false,helpError='',helpFlight=Promise.resolve(),lastRead=0,remoteRefreshPending=false;
 function copySettings(){return JSON.parse(JSON.stringify(helpSettings));}
 const catalogIds=new Map();for(const [key,value] of Object.entries(catalog))if(!catalogIds.has(value))catalogIds.set(value,typeof value.id==='string'&&value.id?value.id:key);
 function catalogList(){
  const grouped=new Map();
  for(const [label,data] of Object.entries(catalog)){
   const id=typeof data.id==='string'&&data.id?data.id:label;
   let item=grouped.get(id);if(!item){item={id,name:id,labels:[],summary:data.summary||''};grouped.set(id,item);}
   item.labels.push(label);
  }
  return [...grouped.values()].sort((a,b)=>a.name.localeCompare(b.name,'zh-CN'));
 }
 function moduleIdFor(anchor){
  const view=anchor.closest('.view');
  if(view){
   if(view.id==='unifiedView'){
    const active=document.querySelector('#unifiedNavChildren .navChild.active')?.dataset.view;
    let stored='archive';try{stored=sessionStorage.getItem('ipsync.unifiedTab')||localStorage.getItem('ipsync.unifiedTab')||'archive';}catch(_){}
    const tab=active||({archive:'unifiedArchiveView',oneway:'unifiedOnewayView',twoway:'unifiedTwowayView'}[stored]);
    return ['unifiedArchiveView','unifiedOnewayView','unifiedTwowayView'].includes(tab)?tab:'unifiedArchiveView';
   }
   if(view.id==='terminalView'){if(anchor.closest('.termFileWorkspace,#termFiles'))return 'terminal.files';const tab=view.querySelector('.moduleNavButton.active')?.id;return ({termMainTab:'terminal.main',termHostsTab:'terminal.hosts',termCommandsTab:'terminal.commands',termSettingsTab:'terminal.settings'})[tab]||'terminal.main';}
   if(view.id==='settings')return 'settings.'+(view.dataset.settingPage||'webdav');
   if(view.id==='overview'&&anchor.closest('#qualityStatusModule'))return 'quality';
   return view.id;
  }
  return document.getElementById('workbar')?'externalEditor':'global';
 }
 function classify(anchor){
  if(anchor.closest('#appSidebar')&&anchor.matches('.nav,.navParent')){
   const navKey=anchor.dataset.view||(anchor.dataset.setting?'settings.'+anchor.dataset.setting:(anchor.id||nameOf(anchor)));
   return {kind:'nav',navKey};
  }
  const dialog=anchor.closest('dialog');
  if(dialog){
   const map=[['.fmVisualDialog.fmMediaDialog','media.video'],['.fmAudioQueueDialog','media.audio'],['.fmImageDialog','media.image'],['.fmTransferCenterDialog','files.transfer'],['.fmRecycleCenterDialog','files.recycle'],['.fmShareManagerDialog,.fmShareDialog','files.share'],['.fmFavoritesDialog','files.favorites'],['.fmAdvancedSearchDialog,.fmExchangeDialog,.fmArchiveProgressDialog,.fmHashDialog,.fmPropertyDialog,.fmOpenWithDialog','files.tools'],['.overviewInspectDialog,.resourceMonitorDialog','overview.diagnostics']];
   const item=map.find(([selector])=>dialog.matches(selector));
   return {kind:'dialog',...(item?{moduleId:item[1],part:anchor.closest('.externalEditorHead,.dialogWindowBar')?'topNav':'page'}:{})};
  }
  const moduleId=moduleIdFor(anchor);
  const topNav=!!anchor.closest('.pageHead,.modulePageActions,.taskPageActions,#fmStorageHost,#fmWindowActions,#workbar');
  return {kind:'module',moduleId,part:topNav?'topNav':'page'};
 }
 function infoEnabled(info){
  const p=helpSettings;
  if(!helpLoaded||!p.enabled)return false;
  if(!p.itemsEnabled||p.items[info.itemId]===false)return false;
  if(info.kind==='nav')return p.leftNav&&p.navItems[info.navKey]!==false;
  if(info.kind==='dialog'){if(!p.dialogsEnabled)return false;if(!info.moduleId)return true;const m=p.modules[info.moduleId]||{};return p.modulesEnabled&&m.enabled!==false&&m[info.part]!==false;}
  if(info.kind==='module'){
   if(!p.modulesEnabled)return false;
   const module=p.modules[info.moduleId]||{};
   if(info.moduleId.startsWith('terminal.')&&(p.modules.terminalView?.enabled===false||p.modules.terminalView?.[info.part]===false))return false;
   if(info.moduleId==='quality'&&(p.modules.overview?.enabled===false||p.modules.overview?.[info.part]===false))return false;
   return module.enabled!==false&&module[info.part]!==false;
  }
  return true;
 }
 function anchorVisible(anchor){
  if(!anchor.isConnected||anchor.closest('[hidden],[aria-hidden="true"],[inert]')||!anchor.getClientRects().length)return false;
  const style=getComputedStyle(anchor);
  return style.display!=='none'&&style.visibility!=='hidden'&&style.visibility!=='collapse';
 }
 function linked(info){
  if(!info.anchor.isConnected||!info.trigger.isConnected)return false;
  return info.wrapper?info.anchor.parentElement===info.wrapper&&info.trigger.parentElement===info.wrapper:
   info.anchor.matches('button')?info.anchor.nextElementSibling===info.trigger:info.trigger.parentElement===info.anchor;
 }
 function applyInfo(info){
  const enabled=linked(info)&&infoEnabled(info)&&anchorVisible(info.anchor);
  if(info.trigger.hidden===enabled)info.trigger.hidden=!enabled;
  if(info.trigger.getAttribute('aria-hidden')!==String(!enabled))info.trigger.setAttribute('aria-hidden',String(!enabled));
  if(info.moved)info.moved.classList.toggle('ipHelpMoved',enabled&&info.shouldMoveInline);
  if(!enabled&&active===info)hide();
 }
 function applyAll(){for(const info of attached)applyInfo(info);if(active)place();}
 function publishSettings(raw,stored=raw!==null){
  const next=normalizeSettings(raw),changed=!helpLoaded||helpStored!==stored||!!helpError||JSON.stringify(next)!==JSON.stringify(helpSettings);
  helpSettings=next;helpLoaded=true;helpStored=stored;helpError='';lastRead=Date.now();
  // The server is authoritative; do not keep a stale browser copy for future migration.
  try{localStorage.removeItem(settingsKey);}catch(_){}
  applyAll();
  if(changed)window.dispatchEvent(new CustomEvent('ipHelpSettingsChanged',{detail:copySettings()}));
  return copySettings();
 }
 async function helpRequest(payload){
  const opt=payload===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify(payload),cache:'no-store'};
  const response=await fetch('/api/ui-help',{...opt,credentials:'same-origin',headers:{...opt.headers,'Cache-Control':'no-cache'}});
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'帮助设置请求失败（HTTP '+response.status+'）');
  if(!result||!Object.hasOwn(result,'settings')||(result.settings!==null&&typeof result.settings!=='object'))throw Error('帮助设置响应格式无效');
  return result.settings;
 }
 function serialHelp(work){const p=helpFlight.then(work);helpFlight=p.catch(()=>{});return p;}
 function diffHelp(before,after){
  const out={};
  for(const key of new Set([...Object.keys(before),...Object.keys(after)])){
   if(!Object.hasOwn(after,key)){out[key]=null;continue;}
   const a=before[key],b=after[key];
   if(b&&typeof b==='object'){const delta=diffHelp(a&&typeof a==='object'?a:{},b);if(Object.keys(delta).length)out[key]=delta;}
   else if(a!==b)out[key]=b;
  }
  return out;
 }
 function patchMatches(actual,patch){
  return Object.entries(patch).every(([key,value])=>value===null?!Object.hasOwn(actual,key):
   value&&typeof value==='object'?!!actual[key]&&typeof actual[key]==='object'&&patchMatches(actual[key],value):actual[key]===value);
 }
 async function readRemote(){
  let raw=await helpRequest();
  if(raw===null){
   const old=readSettings();
   if(old){await helpRequest({action:'initialize',settings:old});raw=await helpRequest();if(raw===null)throw Error('旧帮助设置未写入服务器，请重试');}
  }
  return publishSettings(raw);
 }
 async function saveVerified(payload,check){
  await helpRequest(payload);
  const persisted=await helpRequest();
  if(persisted===null||!check(normalizeSettings(persisted)))throw Error('服务器保存回读校验失败，请重新读取后重试');
  return publishSettings(persisted);
 }
 function reloadSettings(){
  return serialHelp(async()=>{try{return await readRemote();}catch(e){helpError=e.message||'无法读取服务器帮助设置';window.dispatchEvent(new CustomEvent('ipHelpSettingsChanged',{detail:copySettings()}));throw e;}});
 }
 function setSettings(next){
  const changes=diffHelp(helpSettings,normalizeSettings(next));
  return serialHelp(async()=>{
   if(!helpLoaded)await readRemote();
   if(!Object.keys(changes).length)return copySettings();
   try{return await saveVerified({action:'save',changes},value=>patchMatches(value,changes));}
   catch(e){helpError=e.message||'帮助设置保存失败';throw e;}
  });
 }
 function resetSettings(){return serialHelp(async()=>{try{return await saveVerified({action:'reset'},value=>!Object.keys(diffHelp(defaultSettings(),value)).length);}catch(e){helpError=e.message||'帮助设置恢复失败';throw e;}});}
 function refreshRemote(){
  if(document.hidden||remoteRefreshPending||Date.now()-lastRead<3000)return;
  remoteRefreshPending=true;reloadSettings().catch(()=>{}).finally(()=>{remoteRefreshPending=false;});
 }
 window.addEventListener('focus',refreshRemote);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshRemote();});
 setInterval(refreshRemote,15000);

 const anchors=new WeakMap(),byTrigger=new WeakMap(),attached=new Set();
 const make=(tag,cls,text)=>{const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node;};
 let active=null,pinned=false,closeTimer=0,showTimer=0,scheduled=false;
 const panel=make('section','ipHelpPanel');panel.id='ipContextHelp';panel.hidden=true;panel.setAttribute('role','region');panel.setAttribute('aria-label','功能说明');
 const top=make('div','ipHelpHead'),title=make('strong','ipHelpTitle'),close=make('button','ipHelpClose','×');close.type='button';close.setAttribute('aria-label','关闭功能说明');top.append(title,close);
 const body=make('div','ipHelpBody');panel.append(top,body);document.body.append(panel);
 const native=typeof panel.showPopover==='function';if(native)panel.setAttribute('popover','manual');
 function contextDescription(anchor){
  const field=anchor.closest('.field,.systemPrefField,.systemPrefToggle,.taskRunSwitchInfo');
  if(field){
   const detail=field.querySelector('small:not(.ipHelpTrigger)')?.textContent.trim();
   if(detail&&detail.length>5&&!/^全局[:：]|^继承|^已保存/.test(detail))return {summary:detail,detail:'',example:'',flow:[]};
  }
  if(anchor.matches('h2,h3,h4')){
   const next=anchor.nextElementSibling;
   if(next?.matches('p.muted')&&next.textContent.trim().length>5&&next.textContent.length<600)return {summary:next.textContent.trim(),detail:'',example:'',flow:[]};
  }
  return null;
 }
 function inlineDescription(anchor){
  const field=anchor.closest('.field,.systemPrefField,.systemPrefToggle,.taskRunSwitchInfo');
  if(field)return field.querySelector('small:not(.ipHelpTrigger)');
  if(anchor.matches('h2,h3,h4')){
   const next=anchor.nextElementSibling;
   if(next?.matches('p.muted'))return next;
  }
  return null;
 }
 function keepInline(text){
  return /慎用|警告|风险|危险|不可恢复|确认|禁止|仅限|删除|覆盖|停止|失败|保护|密钥|凭据|Token|不会自动|不支持|不应|校验|原记录|保留原|清理|回滚/i.test(text||'');
 }
 function nameOf(anchor){
  if(anchor.matches('.taskSettingTile'))return normalize(anchor.querySelector('.taskSettingInfo strong')?.textContent);
  if(anchor.matches('.nav,.navParent'))return normalize(anchor.querySelector('span')?.textContent);
  return normalize(anchor.textContent);
 }
 function scopeChanged(info){const scope=classify(info.anchor);return info.kind!==scope.kind||info.navKey!==scope.navKey||info.moduleId!==scope.moduleId||info.part!==scope.part;}
 function lookup(name,anchor){
  const exact=Object.hasOwn(catalog,name)?catalog[name]:null;
  if(exact)return exact;
  const aria=normalize(anchor.getAttribute('aria-label')||anchor.title);if(aria&&Object.hasOwn(catalog,aria)&&!anchor.closest('.fmVideoBar,.fmVideoMenu'))return catalog[aria];
  const prefix=name.split(' · ')[0];
  if(prefix!==name&&Object.hasOwn(catalog,prefix))return catalog[prefix];
  return anchor.matches('button,h1,h2,h3,h4')?null:contextDescription(anchor);
 }
 function clearTimers(){clearTimeout(closeTimer);clearTimeout(showTimer);closeTimer=showTimer=0;}
 function hide(){
  clearTimers();
  if(active){active.trigger.setAttribute('aria-expanded','false');active.trigger.removeAttribute('aria-describedby');}
  active=null;pinned=false;
  if(native)try{panel.hidePopover();}catch(_){}
  panel.hidden=true;panel.classList.remove('ipHelpPinned');
 }
 function place(){
  if(!active||!active.trigger.isConnected){hide();return;}
  const rect=active.trigger.getBoundingClientRect();
  if(!rect.width||!rect.height||rect.bottom<0||rect.top>innerHeight){hide();return;}
  const vv=window.visualViewport;
  const width=vv?.width||innerWidth,height=vv?.height||innerHeight,left=vv?.offsetLeft||0,top=vv?.offsetTop||0;
  const mobile=width<=680,gap=8;
  panel.style.maxWidth=Math.max(120,Math.min(440,width-20))+'px';
  panel.style.maxHeight=Math.max(100,height-24)+'px';
  const w=panel.offsetWidth,h=panel.offsetHeight;
  let x=mobile?left+(width-w)/2:rect.right-w;
  x=Math.max(left+gap,Math.min(x,left+width-w-gap));
  let y=rect.bottom+gap;
  if(y+h>top+height-gap)y=rect.top-h-gap;
  y=Math.max(top+gap,Math.min(y,top+height-h-gap));
  panel.style.left=x+'px';panel.style.top=y+'px';
 }
 function renderContent(info){
  title.textContent=info.name;
  body.replaceChildren(make('p','ipHelpSummary',info.data.summary));
  if(info.data.detail)body.append(make('p','ipHelpDetail',info.data.detail));
  if(info.supplement)body.append(make('p','ipHelpSupplement',info.supplement));
  if(info.data.example){const box=make('div','ipHelpExample');box.append(make('strong','','示例'),make('pre','',info.data.example));body.append(box);}
  if(info.data.flow?.length){
   const flow=make('ol','ipHelpFlow');flow.setAttribute('aria-label','配置流程图');
   info.data.flow.forEach((step,i)=>{const item=make('li','ipHelpStep');item.append(make('span','ipHelpStepNumber',String(i+1)),make('span','ipHelpStepText',step));flow.append(item);});
   body.append(make('strong','ipHelpFlowTitle','配置 / 执行流程'),flow);
  }
 }
 function show(info,lock=false){
  if(!linked(info)||!infoEnabled(info)||!anchorVisible(info.anchor)||!info.trigger.getClientRects().length)return;
  if(pinned&&!lock&&active!==info)return;
  clearTimers();
  if(active!==info){hide();active=info;renderContent(info);}
  pinned=lock||pinned;panel.classList.toggle('ipHelpPinned',pinned);
  // An open native modal makes the rest of the document inert. Mount inside it.
  const dialog=info.trigger.closest('dialog[open]');
  const parent=dialog||document.body;
  if(panel.parentElement!==parent){
   if(native)try{panel.hidePopover();}catch(_){}
   parent.append(panel);
  }
  panel.hidden=false;
  info.trigger.setAttribute('aria-expanded','true');info.trigger.setAttribute('aria-describedby',panel.id);
  if(native)try{if(!panel.matches(':popover-open'))panel.showPopover();}catch(_){}
  place();
 }
 function hover(info){clearTimers();if(pinned)return;showTimer=setTimeout(()=>show(info),120);}
 function later(){clearTimers();if(!pinned)closeTimer=setTimeout(hide,220);}
 function toggle(info){if(active===info&&pinned){hide();return;}show(info,true);}
 function connect(info){
  const q=info.trigger;
  q.addEventListener('pointerenter',e=>{if(e.pointerType==='mouse')hover(info);});
  q.addEventListener('pointerleave',e=>{if(e.pointerType==='mouse')later();});
  q.addEventListener('focus',()=>{if(!pinned)show(info);});
  q.addEventListener('blur',()=>{if(!pinned)later();});
  q.addEventListener('pointerdown',e=>{e.stopPropagation();});
  q.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();toggle(info);});
  q.addEventListener('keydown',e=>{
   if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();toggle(info);}
  });
 }
 function unbind(info){
  if(active===info)hide();
  info.trigger.remove();
  if(info.moved)info.moved.classList.remove('ipHelpMoved');
  if(info.wrapper){
   const w=info.wrapper;
   if(info.anchor.parentElement===w&&w.parentNode)w.replaceWith(info.anchor);
   else if(w.isConnected&&!w.querySelector('button'))w.remove();
  }
  attached.delete(info);anchors.delete(info.anchor);
 }
 function decorate(anchor){
  const old=anchors.get(anchor);
  if(!anchor.isConnected||panel.contains(anchor)||anchor.closest('#helpPreferences,.ipHelpTrigger,[data-no-help]')||anchor.closest('button')!==null&&!anchor.matches('button')){
   if(old)unbind(old);return;
  }
  // Do not decorate update actions, simple confirmation controls, or existing usage selectors.
  if(anchor.closest('.updateActions,.separatorField')||anchor.closest('.fmConnectionPickerMenu,.fmConnectionTypes')&&anchor.matches('button')||anchor.matches('.helpLink,#updateCheck,#updateInstall,#sidebarUpdate')){
   if(old)unbind(old);return;
  }
  if(anchor.matches('button')){
   if(anchor.matches('.ipHelpClose,.navFloat,.drawerIcon')||(!anchor.matches('.nav,.navParent,.taskSettingTile')&&!anchor.parentElement?.matches(actionParents+',.ipHelpPair'))){
    if(old)unbind(old);return;
   }
  }
  const name=nameOf(anchor);
  if(!name||name.length>130||(!anchor.matches('.nav,.navParent')&&/^(?:关闭|取消|知道了|确定|保存|完成|返回|刷新|检查更新|立即升级|上一页|下一页|首页|末页|全部|展开|收起|全部展开|全部收起)$/.test(name))){if(old)unbind(old);return;}
  const data=lookup(name,anchor);
  if(old&&old.name===name&&linked(old)&&!scopeChanged(old)){applyInfo(old);return;}
  if(old)unbind(old);
  if(!data)return;
  const helpScope=anchor.closest('.field,.systemPrefField,.systemPrefToggle,.taskRunSwitchInfo,.taskSettingTile');
  if(helpScope&&[...helpScope.querySelectorAll('.ipHelpTrigger')].some(existing=>existing.dataset.ipHelpName===name||existing.dataset.ipHelpId===(catalogIds.get(data)||name)))return;
  // Use a sibling for controls rather than nesting an interactive element in a button.
  // The span role=button avoids polluting existing native-button collections.
  const q=make('span','ipHelpTrigger');q.dataset.ipHelpName=name;q.dataset.ipHelpId=catalogIds.get(data)||name;q.tabIndex=0;q.setAttribute('role','button');q.setAttribute('aria-label',name+'：功能说明');q.setAttribute('aria-controls',panel.id);q.setAttribute('aria-expanded','false');
  const extra=contextDescription(anchor)?.summary||'';
  const supplement=extra&&extra!==data.summary&&extra!==data.detail?extra:'';
  const scope=classify(anchor),info={anchor,trigger:q,name,data,itemId:catalogIds.get(data)||name,...scope,wrapper:null,supplement,moved:null,shouldMoveInline:false};
  const description=inlineDescription(anchor);
  if(description&&extra&&!keepInline(description.textContent)){info.moved=description;info.shouldMoveInline=true;}
  anchors.set(anchor,info);byTrigger.set(q,info);attached.add(info);
  if(anchor.matches('button')){
   if(anchor.matches('.nav,.navParent,.taskSettingTile')){
    const wrapper=anchor.parentElement?.matches('.ipHelpPair')?anchor.parentElement:make('span','ipHelpPair '+(anchor.matches('.nav,.navParent')?'ipHelpNavPair':anchor.matches('.taskSettingTile')?'ipHelpTilePair':'ipHelpUpdatePair'));
    if(anchor.parentElement!==wrapper){anchor.before(wrapper);wrapper.append(anchor);}
    wrapper.append(q);info.wrapper=wrapper;
   }else{q.classList.add('ipHelpAfterAction');anchor.after(q);}
  }else anchor.append(q);
  connect(info);applyInfo(info);
 }
 const pending=new Set();
 function queue(node){
  if(node?.nodeType===3)node=node.parentElement;
  if(node?.nodeType!==1||panel.contains(node)||node.closest('.ipHelpTrigger,.ipHelpPanel'))return;
  pending.add(node);
  if(!scheduled){scheduled=true;requestAnimationFrame(flush);}
 }
 function flush(){
  scheduled=false;
  for(const info of [...attached]){
   if(!linked(info)){const anchor=info.anchor;unbind(info);if(anchor.isConnected)decorate(anchor);continue;}
   // Dynamic button labels may change when switching pages.
   if(nameOf(info.anchor)!==info.name||scopeChanged(info))decorate(info.anchor);else applyInfo(info);
  }
  const batch=[...pending];pending.clear();
  for(const node of batch){
   if(!node.isConnected)continue;
   if(node.matches(candidate))decorate(node);
   // Ignore selection-table content and text rows with no actual help anchors.
   for(const child of node.querySelectorAll(candidate))decorate(child);
  }
  // A component may move or replace its button without moving the old sibling.
  // Only triggers owned by this live instance may remain in the document.
  for(const q of document.querySelectorAll('.ipHelpTrigger'))if(!byTrigger.has(q))q.remove();
  if(active)place();
 }
 close.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();hide();});
 panel.addEventListener('pointerenter',()=>clearTimers());
 panel.addEventListener('focusin',()=>clearTimers());
 panel.addEventListener('focusout',later);
 panel.addEventListener('pointerleave',later);
 panel.addEventListener('click',e=>e.stopPropagation());
 document.addEventListener('pointerdown',e=>{
  if(active&&!panel.contains(e.target)&&!active.trigger.contains(e.target))hide();
 },true);
 document.addEventListener('keydown',e=>{
  if(active&&e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();hide();}
 },true);
 document.addEventListener('scroll',()=>{if(active)place();},true);
 document.addEventListener('close',e=>{if(active&&active.trigger.closest('dialog')===e.target)hide();},true);
 window.addEventListener('resize',()=>applyAll());
 window.visualViewport?.addEventListener('resize',()=>{if(active)place();});
 window.visualViewport?.addEventListener('scroll',()=>{if(active)place();});
 const observer=new MutationObserver(records=>{
  for(const r of records){
   if(panel.contains(r.target)||r.target===panel||r.target.closest?.('.ipHelpTrigger'))continue;
   if(r.type==='attributes'){
    if(r.target.classList?.contains('ipHelpMoved')||r.target.closest?.('#ipContextHelp'))continue;
    if(!anchors.has(r.target)&&!r.target.querySelector?.('.ipHelpTrigger')&&!r.target.matches?.(candidate))continue;
    if(r.target.matches?.(candidate))queue(r.target);
    if(!scheduled){scheduled=true;requestAnimationFrame(flush);}continue;
   }
   if(r.type==='characterData'){queue(r.target.parentElement?.closest(candidate));continue;}
   for(const n of r.addedNodes)queue(n);
   if(r.target.matches?.(candidate))queue(r.target);
   if(r.removedNodes.length&&!scheduled){scheduled=true;requestAnimationFrame(flush);}
  }
 });
 observer.observe(document.body,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['hidden','class','style','open','inert','aria-hidden','data-setting-page']});
 queue(document.body);
 window.ipHelp={refresh:()=>{queue(document.body);refreshRemote();},close:hide,getSettings:copySettings,setSettings,getCatalog:catalogList,resetSettings,reloadSettings,getStatus:()=>({loaded:helpLoaded,stored:helpStored,error:helpError})};
 window.dispatchEvent(new Event('ipHelpReady'));
 reloadSettings().catch(()=>{});
})();
