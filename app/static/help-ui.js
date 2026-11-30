'use strict';
/* Contextual help for static pages and dynamic dialogs. No task API calls. */
(()=>{
 if(window.ipHelp?.refresh)return;
 const catalog=window.ipHelpContent||{};
 const normalize=value=>String(value||'').replace(/^[＋+]\s*/,'').replace(/\s*[▾▴›→↑↓]\s*$/,'').replace(/^[↑↓←]\s*/,'').replace(/\s+/g,' ').trim();
 const actionParents='.navlist,.navChildren,.taskPageNav,.taskPageActions,.modulePageNav,.modulePageActions,.actions,.unifiedActions,.fmPageHead,.fmDesktopActions,.fmToolbar,.fileManagerToolbar,.fmExchangeActions,.taskCardHeadActions,.moduleHeadingActions,.unifiedToolbar,.overviewActions,.dnsActions,.dnsRowActions,.dnsReadActions,.dnsCreateActions,.dnsBulkActions,.qualityToolbar,.qualitySourceActions,.qualityDetailToolbar,.qualityRankActions,.qualityRuleButtons,.ipgGroupActions,.linkTableControls,.logToolbar,.topActions,.updateActions,.editorPageActions,.terminalSettingsActions,.instanceManagerActions,.instanceFormActions,.shareRowActions,.groupManagerToolbar,.planInlineActions,.outputFieldActions,.monitorRowActions,.systemPrefActions,.settingsBodyActions,.decisionActions,.termHostToolbar,.termTabBar,.terminalSettingsCard,.externalEditorFoot,.taskSettingTiles,.profileActions,.taskRunActions,.mdTools,.mdViews,#moreMenu,#statusPanel>div';
 const candidate='h1,h2,h3,h4,.field>span:first-child,.field>div:first-child>span:first-child,.terminalSettingRow>span:first-child,.check>span:not(.taskRunSwitchInfo),.taskRunSwitchInfo>strong,.systemPrefField>strong,.systemPrefToggle strong,.taskRunGroupLabel,.metricLabel,button,.taskSettingTile';

 const settingsKey='ipsync.contextHelp.v1';
 const defaultSettings=()=>({enabled:true,leftNav:true,navItems:{},modulesEnabled:true,modules:{},dialogsEnabled:true,itemsEnabled:true,items:{}});
 function boolMap(raw){const out={};if(raw&&typeof raw==='object'&&!Array.isArray(raw))for(const [k,v] of Object.entries(raw))if(typeof v==='boolean')out[k]=v;return out;}
 function normalizeSettings(raw){
  const p=defaultSettings();if(!raw||typeof raw!=='object'||Array.isArray(raw))return p;
  for(const k of ['enabled','leftNav','modulesEnabled','dialogsEnabled','itemsEnabled'])if(typeof raw[k]==='boolean')p[k]=raw[k];
  p.navItems=boolMap(raw.navItems);p.items=boolMap(raw.items);
  if(raw.modules&&typeof raw.modules==='object'&&!Array.isArray(raw.modules))for(const [id,value] of Object.entries(raw.modules)){
   if(!value||typeof value!=='object'||Array.isArray(value))continue;
   p.modules[id]={};for(const k of ['enabled','topNav','page'])if(typeof value[k]==='boolean')p.modules[id][k]=value[k];
  }
  return p;
 }
 function readSettings(){try{return normalizeSettings(JSON.parse(localStorage.getItem(settingsKey)||'{}'));}catch(_){return defaultSettings();}}
 let helpSettings=readSettings();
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
   if(view.id==='settings')return 'settings.'+(view.dataset.settingPage||'webdav');
   return view.id;
  }
  return document.getElementById('workbar')?'externalEditor':'global';
 }
 function classify(anchor){
  if(anchor.closest('#appSidebar')&&anchor.matches('.nav,.navParent')){
   const navKey=anchor.dataset.view||(anchor.dataset.setting?'settings.'+anchor.dataset.setting:(anchor.id||nameOf(anchor)));
   return {kind:'nav',navKey};
  }
  if(anchor.closest('dialog'))return {kind:'dialog'};
  const moduleId=moduleIdFor(anchor);
  const topNav=!!anchor.closest('.pageHead,.modulePageActions,.taskPageActions,#workbar');
  return {kind:'module',moduleId,part:topNav?'topNav':'page'};
 }
 function infoEnabled(info){
  const p=helpSettings;
  if(!p.enabled)return false;
  if(!p.itemsEnabled||p.items[info.itemId]===false)return false;
  if(info.kind==='nav')return p.leftNav&&p.navItems[info.navKey]!==false;
  if(info.kind==='dialog')return p.dialogsEnabled;
  if(info.kind==='module'){
   if(!p.modulesEnabled)return false;
   const module=p.modules[info.moduleId]||{};
   return module.enabled!==false&&module[info.part]!==false;
  }
  return true;
 }
 function applyInfo(info){
  const enabled=infoEnabled(info);
  info.trigger.hidden=!enabled;
  info.trigger.setAttribute('aria-hidden',String(!enabled));
  if(info.moved)info.moved.classList.toggle('ipHelpMoved',enabled&&info.shouldMoveInline);
  if(!enabled&&active===info)hide();
 }
 function applyAll(){for(const info of attached)applyInfo(info);if(active)place();}
 function setSettings(next){
  helpSettings=normalizeSettings(next);
  try{localStorage.setItem(settingsKey,JSON.stringify(helpSettings));}catch(_){}
  applyAll();window.dispatchEvent(new CustomEvent('ipHelpSettingsChanged',{detail:copySettings()}));return copySettings();
 }
 window.addEventListener('storage',e=>{if(e.key===settingsKey){helpSettings=readSettings();applyAll();}});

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
  const prefix=name.split(' · ')[0];
  if(prefix!==name&&Object.hasOwn(catalog,prefix))return catalog[prefix];
  return anchor.matches('button')?null:contextDescription(anchor);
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
  if(!info.trigger.isConnected||!info.trigger.getClientRects().length)return;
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
  if(!anchor.isConnected||panel.contains(anchor)||anchor.closest('.ipHelpTrigger')||anchor.closest('button')!==null&&!anchor.matches('button'))return;
  if(anchor.matches('button')){
   if(anchor.matches('.ipHelpClose,.navFloat,.drawerIcon')||(!anchor.matches('.nav,.taskSettingTile')&&!anchor.parentElement?.matches(actionParents)))return;
  }
  const name=nameOf(anchor);
  if(!name||name.length>130)return;
  const data=lookup(name,anchor),old=anchors.get(anchor);
  if(old&&old.name===name&&old.trigger.isConnected&&!scopeChanged(old))return;
  if(old)unbind(old);
  if(!data)return;
  const helpScope=anchor.closest('.field,.systemPrefField,.systemPrefToggle,.taskRunSwitchInfo,.taskSettingTile');
  if(helpScope&&[...helpScope.querySelectorAll('.ipHelpTrigger')].some(existing=>existing.dataset.ipHelpName===name))return;
  // Use a sibling for controls rather than nesting an interactive element in a button.
  // The span role=button avoids polluting existing native-button collections.
  const q=make('span','ipHelpTrigger');q.dataset.ipHelpName=name;q.tabIndex=0;q.setAttribute('role','button');q.setAttribute('aria-label',name+'：功能说明');q.setAttribute('aria-controls',panel.id);q.setAttribute('aria-expanded','false');
  const extra=contextDescription(anchor)?.summary||'';
  const supplement=extra&&extra!==data.summary&&extra!==data.detail?extra:'';
  const scope=classify(anchor),info={anchor,trigger:q,name,data,itemId:catalogIds.get(data)||name,...scope,wrapper:null,supplement,moved:null,shouldMoveInline:false};
  const description=inlineDescription(anchor);
  if(description&&extra&&!keepInline(description.textContent)){info.moved=description;info.shouldMoveInline=true;}
  anchors.set(anchor,info);byTrigger.set(q,info);attached.add(info);
  if(anchor.matches('button')){
   if(anchor.matches('.nav,.navParent,.taskSettingTile')){
    const wrapper=anchor.parentElement?.matches('.ipHelpPair')?anchor.parentElement:make('span','ipHelpPair '+(anchor.matches('.nav')?'ipHelpNavPair':'ipHelpTilePair'));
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
   if(!info.anchor.isConnected||!info.trigger.isConnected){unbind(info);continue;}
   // Dynamic button labels may change when switching pages.
   if(nameOf(info.anchor)!==info.name||scopeChanged(info))decorate(info.anchor);
  }
  const batch=[...pending];pending.clear();
  for(const node of batch){
   if(!node.isConnected)continue;
   if(node.matches(candidate))decorate(node);
   // Ignore selection-table content and text rows with no actual help anchors.
   for(const child of node.querySelectorAll(candidate))decorate(child);
  }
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
 window.addEventListener('resize',()=>{if(active)place();});
 window.visualViewport?.addEventListener('resize',()=>{if(active)place();});
 window.visualViewport?.addEventListener('scroll',()=>{if(active)place();});
 const observer=new MutationObserver(records=>{
  for(const r of records){
   if(panel.contains(r.target)||r.target===panel||r.target.closest?.('.ipHelpTrigger'))continue;
   if(r.type==='characterData'){queue(r.target.parentElement?.closest(candidate));continue;}
   for(const n of r.addedNodes)queue(n);
   if(r.target.matches?.(candidate))queue(r.target);
   if(r.removedNodes.length&&!scheduled){scheduled=true;requestAnimationFrame(flush);}
  }
 });
 observer.observe(document.body,{childList:true,subtree:true,characterData:true});
 queue(document.body);
 window.ipHelp={refresh:()=>queue(document.body),close:hide,getSettings:copySettings,setSettings,getCatalog:catalogList,resetSettings:()=>setSettings(defaultSettings())};
 window.dispatchEvent(new Event('ipHelpReady'));
})();
