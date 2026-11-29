'use strict';
/* Server-persisted instance directory; each origin retains its own login and API. */
(()=>{
const KEY='ipsync.instances.v1', RECEIPTS=KEY+'.receipts', PREFIX='#ipsync-instances=', MAX=20;
const current=location.origin;
const node=id=>document.getElementById(id);
const create=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;};
function normalizeOrigin(value){
 if(typeof value!=='string'||value.length>512||/[\x00-\x1f\x7f]/.test(value))throw Error('请输入有效的服务器根地址');
 let u;try{u=new URL(value.trim());}catch{throw Error('请输入完整的 HTTP/HTTPS 地址');}
 if(!['https:','http:'].includes(u.protocol)||u.username||u.password||u.pathname!=='/'||u.search||u.hash||u.origin==='null')throw Error('仅支持 HTTP/HTTPS 根地址，不含账号、密码、路径、参数或片段');
 if(!u.hostname||u.hostname.includes('%'))throw Error('服务器地址无效');
 return u.origin;
}
function normalizeName(value){
 if(typeof value!=='string')throw Error('名称无效');
 const name=value.trim();
 if(!name||name.length>60||/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(name))throw Error('请输入 1–60 个有效字符的实例名称');
 return name;
}
function cleanList(raw){
 if(!Array.isArray(raw)||raw.length>MAX)throw Error('实例列表格式无效或超过 20 个');
 const seen=new Set(),out=[];
 for(const entry of raw){if(!entry||typeof entry!=='object')throw Error('实例列表格式无效');const origin=normalizeOrigin(entry.origin),name=normalizeName(entry.name);if(seen.has(origin))throw Error('实例地址重复');seen.add(origin);out.push({origin,name});}
 return out;
}
function includeCurrent(list){if(list.some(x=>x.origin===current))return list;return [{origin:current,name:new URL(current).host},...list].slice(0,MAX);}
function read(){try{return includeCurrent(cleanList(JSON.parse(localStorage.getItem(KEY)||'[]')));}catch{return includeCurrent([]);}}
let instances=read(),switching=false,registryRevision=null,registryReady=false,registryBusy=false,registryFlight=null;
function cache(list){try{localStorage.setItem(KEY,JSON.stringify(list));}catch{}}
function setRegistry(result){registryRevision=result.revision;instances=includeCurrent(cleanList(result.instances));registryReady=true;cache(instances);render();}
async function loadRegistry(migrate=false){
 if(registryFlight)return registryFlight;
 if(registryBusy)throw Error('实例名单正在保存，请稍后重试');
 registryBusy=true;registryFlight=(async()=>{
  const previous=read(),result=await api('/api/instances');
  if(migrate&&!result.initialized&&(previous.length>1||previous[0]?.name!==new URL(current).host)){
   try{setRegistry(await api('/api/instances',{revision:result.revision,instances:previous}));}catch(e){const latest=await api('/api/instances');if(!latest.initialized)throw e;setRegistry(latest);}
  }else setRegistry(result);
 })();try{await registryFlight;}finally{registryBusy=false;registryFlight=null;}
}
async function persist(next){
 if(registryBusy)throw Error('实例名单正在读取，请稍后重试');
 if(!registryReady)await loadRegistry(false);
 if(!registryReady)throw Error('无法读取后端名单');
 const safe=includeCurrent(cleanList(next));if(encode(safe).length>16000)throw Error('实例列表过长，请缩短名称或地址');
 registryBusy=true;try{setRegistry(await api('/api/instances',{revision:registryRevision,instances:safe}));}
 catch(e){registryBusy=false;await loadRegistry(false).catch(()=>{});throw e;}finally{registryBusy=false;}
}
window.ipInstances={exportList:async()=>{await loadRegistry(false);return instances.map(x=>({...x}));},importList:async(list)=>{await loadRegistry(false);await persist(list);}};
function encode(list,source=current,returning=false){return PREFIX+encodeURIComponent(JSON.stringify({v:1,instances:list,source,returning}));}
// Remember the actual list received from a peer, not the locally reordered list.
function readReceipts(){try{return JSON.parse(localStorage.getItem(RECEIPTS)||'{}')||{};}catch{return {};}}
function rememberReceipt(source,list){if(!source||source===current)return;try{const all=readReceipts();all[source]=list;for(const key of Object.keys(all))if(!instances.some(x=>x.origin===key))delete all[key];localStorage.setItem(RECEIPTS,JSON.stringify(all));}catch{}}
function outbound(target){let known;try{known=cleanList(readReceipts()[target]);}catch{}if(known&&known.some(x=>x.origin===target)&&known.some(x=>x.origin===current)&&same(instances,known)&&same(known,instances))return encode(known,current,true);return encode(instances);}
function decode(hash){
 if(!hash.startsWith(PREFIX)||hash.length>16000)return null;
 const x=JSON.parse(decodeURIComponent(hash.slice(PREFIX.length)));
 if(x.v!==1)throw Error('实例列表版本无效');
 const list=cleanList(x.instances);
 if(!list.some(y=>y.origin===current))throw Error('传入列表不包含当前实例');
 let source=null;
 if(typeof x.source==='string'){source=normalizeOrigin(x.source);if(source===current||!list.some(y=>y.origin===source))throw Error('传入来源无效');}
 else if(list.length===2)source=list.find(y=>y.origin!==current)?.origin||null;
 return {list,source,returning:x.returning===true};
}
function same(a,b){const known=new Set(b.map(x=>x.origin));return a.every(x=>known.has(x.origin));}
function closePopover(){node('instancePopover').hidden=true;node('instanceToggle').setAttribute('aria-expanded','false');}
function render(){
 const selected=instances.find(x=>x.origin===current),list=node('instanceList');
 list.replaceChildren();
 for(const item of instances){
  const active=item.origin===current,row=create('button',undefined,'instanceChoice'+(active?' active':''));
  row.type='button';row.disabled=switching||!registryReady;row.title=item.origin;row.setAttribute('aria-current',active?'true':'false');
  const dot=create('i',undefined,'dot'+(active?' online':'')),label=create('span',item.name),state=create('small',active?'当前':'','muted');
  row.append(dot,label,state);row.addEventListener('click',()=>{closePopover();switchTo(item.origin).catch(fail);});list.append(row);
 }
 node('instanceToggle').disabled=switching;node('instanceManage').disabled=switching;
 node('instanceCurrentName').textContent=selected?.name||new URL(current).host;node('instanceToggle').title=current;
 document.title=(selected?.name||new URL(current).host)+' · IP Sync';
}
function hasBusyFiles(){return (typeof fmWindows!=='undefined'&&[...fmWindows.values()].some(w=>w.controller?.state?.busy))||!!window.ipTerminal?.switchState?.().busy;}
async function switchTo(origin,dialog){
 if(switching||origin===current)return;
 const item=instances.find(x=>x.origin===origin);if(!item)throw Error('找不到目标实例');
 if(dialog?.open)dialog.close();
 // Prevent leaving an active file operation; other editor dialogs should be closed first.
 if(hasBusyFiles())throw Error('有文件操作正在执行，请完成后再切换');
 if(document.querySelector('dialog[open]'))throw Error('请先关闭正在使用的弹窗或编辑器');
 switching=true;render();
 try{
  // The address was already explicitly trusted when added or imported.
  await ensureSaved();
  if(hasBusyFiles())throw Error('有文件操作正在执行，请完成后再切换');
  const fragment=outbound(origin);if(fragment.length>16000)throw Error('实例列表过长，请缩短名称或地址');
  const destination=item.origin+'/'+fragment;
  if(window.ipSyncDesktopNavigation===true&&window.chrome?.webview){window.chrome.webview.postMessage({type:'ipsync-backend-switch',destination});}else location.assign(destination);
 }finally{switching=false;render();}
}
function openManager(){
 const {d,body,footer}=editorModal('多后端管理','名单保存至当前后端，其他设备登录后自动加载；Windows 客户端内直接切换。');d.classList.add('instanceManagerDialog');
 const tip=create('p','名单在服务器持久化；切换到其他可信后端后可接收并保存相同名单。各服务器独立登录、独立运行。','muted');
 const form=create('div',undefined,'instanceManagerForm'),name=editorField('实例名称','text'),addr=editorField('服务器根地址','url');
 name.i.maxLength=60;name.i.placeholder='例如：电信服务器';addr.i.maxLength=512;addr.i.placeholder='https://sync.example.com:8443';
 const trust=create('label',undefined,'instanceTrust'),trusted=create('input');trusted.type='checkbox';trust.append(trusted,create('span','这是我信任的 IP Sync 实例，允许在切换时向它传递实例名称及地址列表（不含凭据）。'));
 const actions=create('div',undefined,'instanceFormActions'),list=create('div',undefined,'instanceManagerList');let editing=null;
 function reset(){editing=null;name.i.value='';addr.i.value='';addr.i.readOnly=false;trusted.checked=false;trust.hidden=false;save.textContent='添加实例';cancel.hidden=true;}
 const save=button('添加实例',async()=>{const nextName=normalizeName(name.i.value),origin=normalizeOrigin(addr.i.value);if(editing!==origin&&!trusted.checked)throw Error('请确认这是可信的自有 IP Sync 实例');if(instances.some(x=>x.origin===origin&&x.origin!==editing))throw Error('该地址已经存在');if(editing===current&&origin!==current)throw Error('不能修改当前实例的地址');if(!editing&&instances.length>=MAX)throw Error('最多管理 20 个实例');const item={origin,name:nextName},next=editing?instances.map(x=>x.origin===editing?item:x):[...instances,item];save.disabled=true;try{await persist(next);reset();draw();notice('实例列表已保存至后端');}finally{save.disabled=false;}},'primary'),cancel=button('取消编辑',reset);cancel.hidden=true;actions.append(cancel,save);form.append(name.w,addr.w,trust,actions);
 function edit(item){editing=item.origin;name.i.value=item.name;addr.i.value=item.origin;addr.i.readOnly=item.origin===current;trusted.checked=false;trust.hidden=item.origin===current;save.textContent='保存修改';cancel.hidden=false;name.i.focus();}
 function draw(){
  list.replaceChildren();
  for(const item of instances){
   const active=item.origin===current,row=create('div',undefined,'instanceManagerRow'+(active?' active':'')),identity=create('div',undefined,'instanceManagerIdentity'),acts=create('div',undefined,'instanceManagerActions');
   identity.append(create('strong',item.name+(active?' · 当前实例':'')),create('small',item.origin,'muted'));
   if(!active)acts.append(button('切换',()=>switchTo(item.origin,d),'primary'));
   acts.append(button('编辑',()=>edit(item)));
   if(!active)acts.append(button('移除',async()=>{if(!await uiConfirm('从管理列表移除「'+item.name+'」？不会删除该服务器的数据。',{title:'移除实例',confirmText:'移除'}))return;await persist(instances.filter(x=>x.origin!==item.origin));if(editing===item.origin)reset();draw();notice('已保存后端名单');}));
   row.append(identity,acts);list.append(row);
  }
 }
 body.append(tip,form,list);footer.append(button('关闭',()=>d.close()));draw();
}
async function reviewIncoming(){
 try{sessionStorage.removeItem('ipsync.instanceLoginChecked');}catch{}
 const hash=location.hash;if(!hash.startsWith(PREFIX))return;
 // Remove the fragment before any further navigation; never trust incoming names/URLs silently.
 history.replaceState(history.state,'',location.pathname+location.search);
 try{
  const transfer=decode(hash);if(!transfer)return;
  const {list:incoming,source,returning}=transfer;
  // A return trip carries no new directory data; never import or confirm it again.
  if(returning&&source&&instances.some(x=>x.origin===source)){if(same(incoming,instances))rememberReceipt(source,incoming);return;}
  if(same(incoming,instances)){rememberReceipt(source,incoming);return;}
  const {d,body,footer}=editorModal('确认接收实例列表','发现尚未接受的新后端地址，首次确认后保存至当前后端');d.classList.add('instanceManagerDialog');
  body.append(create('p','仅首次接收新的后端地址时确认。已知地址不再重复提示；不会导入账号、密码、Token 或任务数据。','muted'));
  const list=create('div',undefined,'instanceImportList');for(const item of incoming){const row=create('div');row.append(create('strong',item.name+(item.origin===current?' · 当前实例':'')),create('small',item.origin,'muted'));list.append(row);}
  body.append(list);footer.append(button('保留当前后端列表',()=>d.close()),button('接受并保存',async()=>{const existing=new Set(instances.map(x=>x.origin)),merged=[...instances,...incoming.filter(x=>!existing.has(x.origin))];if(merged.length>MAX)throw Error('合并后超过20个后端，请先移除不再使用的地址');await persist(merged);rememberReceipt(source,incoming);d.close();notice('已同步新的后端地址');},'primary'));
 }catch{notice('传入的实例列表无效，已忽略',true);}
}
node('instanceToggle').addEventListener('click',()=>{const p=node('instancePopover'),open=p.hidden;p.hidden=!open;node('instanceToggle').setAttribute('aria-expanded',String(open));});
node('instanceManage').addEventListener('click',async()=>{closePopover();try{await loadRegistry(!registryReady);openManager();}catch(e){fail(e);}});
document.addEventListener('pointerdown',e=>{if(!e.target.closest('.instanceBottom'))closePopover();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!node('instancePopover').hidden){closePopover();node('instanceToggle').focus();}});
window.addEventListener('focus',()=>{if(registryReady&&!registryBusy&&!switching&&!document.querySelector('dialog[open]'))loadRegistry(false).catch(()=>{});});
window.chrome?.webview?.addEventListener?.('message',e=>{if(e.data?.type==='ipsync-backend-switch-failed')notice(e.data.message||'切换后端已取消',true);});
render();loadRegistry(true).then(reviewIncoming).catch(e=>{notice('读取后端名单失败：'+e.message,true);});
})();
