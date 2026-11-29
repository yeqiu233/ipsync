'use strict';
/* Independent origins: never send credentials or API writes through another instance. */
(()=>{
const KEY='ipsync.instances.v1', PREFIX='#ipsync-instances=', MAX=20;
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
let instances=read(),switching=false;
function persist(next){
 const safe=includeCurrent(cleanList(next));if(encode(safe).length>16000)throw Error('实例列表过长，请缩短名称或地址');
 try{localStorage.setItem(KEY,JSON.stringify(safe));}catch{throw Error('浏览器无法保存实例列表，请检查本地存储权限');}
 instances=safe;render();
}
function encode(list){return PREFIX+encodeURIComponent(JSON.stringify({v:1,instances:list}));}
function decode(hash){
 if(!hash.startsWith(PREFIX)||hash.length>16000)return null;
 const x=JSON.parse(decodeURIComponent(hash.slice(PREFIX.length)));
 if(x.v!==1)throw Error('实例列表版本无效');
 const list=cleanList(x.instances);
 if(!list.some(y=>y.origin===current))throw Error('传入列表不包含当前实例');
 return list;
}
function same(a,b){return JSON.stringify(a)===JSON.stringify(b);}
function render(){
 const selected=instances.find(x=>x.origin===current);
 const sel=node('instanceSelect');sel.replaceChildren();
 for(const item of instances){const opt=create('option',item.name+(item.origin===current?'（当前）':'')+' · '+new URL(item.origin).host);opt.value=item.origin;sel.append(opt);}
 sel.value=current;sel.disabled=switching;node('instanceManage').disabled=switching;node('instanceQuickManage').disabled=switching;
 for(const id of ['instanceAddress','instanceCurrentAddress']){node(id).textContent=current;node(id).title=current;}
 node('instanceCurrentName').textContent=selected?.name||new URL(current).host;node('instanceCurrentName').title=selected?.name||current;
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
  if(!await uiConfirm('切换到「'+item.name+'」\n'+item.origin+'\n当前页面将重新加载；请先关闭或保存文件编辑、终端等工作。各实例后台任务继续独立运行。将传递当前实例名称与地址列表，不传递凭据。'+(item.origin.startsWith('http:')?'\n注意：HTTP 登录未加密，仅在可信网络使用。':''),{title:'切换后端',confirmText:'切换',tone:'warning'}))return;
  await ensureSaved();
  if(hasBusyFiles())throw Error('有文件操作正在执行，请完成后再切换');
  const fragment=encode(instances);if(fragment.length>16000)throw Error('实例列表过长，请缩短名称或地址');
  const destination=item.origin+'/'+fragment;
  location.assign(destination);
 }finally{switching=false;render();}
}
function openManager(){
 const {d,body,footer}=editorModal('多后端管理','在当前标签页切换不同的 IP Sync 实例');d.classList.add('instanceManagerDialog');
 const tip=create('p','添加其他已部署 IP Sync 的站点根地址。登录会话、配置、数据和执行任务彼此独立；请仅添加自己信任的实例。','muted');
 const form=create('div',undefined,'instanceManagerForm'),name=editorField('实例名称','text'),addr=editorField('服务器根地址','url');
 name.i.maxLength=60;name.i.placeholder='例如：电信服务器';addr.i.maxLength=512;addr.i.placeholder='https://sync.example.com:8443';
 const trust=create('label',undefined,'instanceTrust'),trusted=create('input');trusted.type='checkbox';trust.append(trusted,create('span','这是我信任的 IP Sync 实例，允许在切换时向它传递实例名称及地址列表（不含凭据）。'));
 const actions=create('div',undefined,'instanceFormActions'),list=create('div',undefined,'instanceManagerList');let editing=null;
 function reset(){editing=null;name.i.value='';addr.i.value='';addr.i.readOnly=false;trusted.checked=false;trust.hidden=false;save.textContent='添加实例';cancel.hidden=true;}
 const save=button('添加实例',()=>{const nextName=normalizeName(name.i.value),origin=normalizeOrigin(addr.i.value);if(editing!==origin&&!trusted.checked)throw Error('请确认这是可信的自有 IP Sync 实例');if(instances.some(x=>x.origin===origin&&x.origin!==editing))throw Error('该地址已经存在');if(editing===current&&origin!==current)throw Error('不能修改当前实例的地址');if(!editing&&instances.length>=MAX)throw Error('最多管理 20 个实例');const item={origin,name:nextName},next=editing?instances.map(x=>x.origin===editing?item:x):[...instances,item];persist(next);reset();draw();notice('实例列表已保存');},'primary'),cancel=button('取消编辑',reset);cancel.hidden=true;actions.append(cancel,save);form.append(name.w,addr.w,trust,actions);
 function edit(item){editing=item.origin;name.i.value=item.name;addr.i.value=item.origin;addr.i.readOnly=item.origin===current;trusted.checked=false;trust.hidden=item.origin===current;save.textContent='保存修改';cancel.hidden=false;name.i.focus();}
 function draw(){
  list.replaceChildren();
  for(const item of instances){
   const active=item.origin===current,row=create('div',undefined,'instanceManagerRow'+(active?' active':'')),identity=create('div',undefined,'instanceManagerIdentity'),acts=create('div',undefined,'instanceManagerActions');
   identity.append(create('strong',item.name+(active?' · 当前实例':'')),create('small',item.origin,'muted'));
   if(!active)acts.append(button('切换',()=>switchTo(item.origin,d),'primary'));
   acts.append(button('编辑',()=>edit(item)));
   if(!active)acts.append(button('移除',async()=>{if(!await uiConfirm('从管理列表移除「'+item.name+'」？不会删除该服务器的数据。',{title:'移除实例',confirmText:'移除'}))return;persist(instances.filter(x=>x.origin!==item.origin));if(editing===item.origin)reset();draw();}));
   row.append(identity,acts);list.append(row);
  }
 }
 body.append(tip,form,list);footer.append(button('关闭',()=>d.close()));draw();
}
function reviewIncoming(){
 try{sessionStorage.removeItem('ipsync.instanceLoginChecked');}catch{}
 const hash=location.hash;if(!hash.startsWith(PREFIX))return;
 // Remove the fragment before any further navigation; never trust incoming names/URLs silently.
 history.replaceState(history.state,'',location.pathname+location.search);
 try{
  const incoming=decode(hash);if(!incoming||same(incoming,instances))return;
  const {d,body,footer}=editorModal('确认接收实例列表','来自切换链接，确认后替换本浏览器当前实例的管理列表');d.classList.add('instanceManagerDialog');
  body.append(create('p','请检查下方所有实际地址。仅接受自己管理的可信服务器；不会导入任何账号、密码、Token 或任务数据。','muted'));
  const list=create('div',undefined,'instanceImportList');for(const item of incoming){const row=create('div');row.append(create('strong',item.name+(item.origin===current?' · 当前实例':'')),create('small',item.origin,'muted'));list.append(row);}
  body.append(list);footer.append(button('保留本地列表',()=>d.close()),button('接受列表',()=>{persist(incoming);d.close();notice('已接收实例列表');},'primary'));
 }catch{notice('传入的实例列表无效，已忽略',true);}
}
node('instanceSelect').addEventListener('change',()=>{const target=node('instanceSelect').value;node('instanceSelect').value=current;switchTo(target).catch(fail);});
for(const id of ['instanceManage','instanceQuickManage'])node(id).addEventListener('click',()=>{try{openManager();}catch(e){fail(e);}});
window.addEventListener('storage',e=>{if(e.key===KEY){instances=read();render();}});
render();reviewIncoming();
})();
