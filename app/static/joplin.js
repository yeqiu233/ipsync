(() => {
'use strict';
const $=id=>document.getElementById(id), apiCall=(action,data={})=>api('/api/joplin',{action,target:status?.active,...data});
let folderChoices=[],status=null,folder='',note=null,dirty=false,loading=false,notePage=1,more=false,serial=0,poll=null,saveTimer=null,previewTimer=null,previewRevision=0,autoSave=uiPreference('joplin.autoSave',true)!==false,previewMode=uiPreference('joplin.previewMode','split');
const title=$('jpTitle'),body=$('jpBody'),save=$('jpSave'),msg=$('jpStatus');
function say(s,bad=false){msg.textContent=s;msg.classList.toggle('errorText',bad);}
function editAllowed(n){return !!status?.profiles?.[status.active]?.editing&&!!n&&n.profileTarget===status.active&&!n.encryption_applied&&!n.is_conflict&&!n.deleted_time&&!n.is_shared&&(!n.markup_language||n.markup_language===1);}
function controls(){const p=status?.profiles?.[status.active],ready=!!p?.verified&&!status?.busy;title.readOnly=body.readOnly=!(ready&&editAllowed(note));$('jpConfig').disabled=loading||!!status?.busy;$('jpRefresh').disabled=loading;$('jpTarget').disabled=loading||!!status?.busy;$('jpAutoSave').checked=autoSave;save.disabled=!ready||!editAllowed(note)||!dirty||loading;$('jpNew').disabled=!ready||!p?.editing||!folder||loading;$('jpFolderNew').disabled=!ready||!p?.editing||loading;$('jpSync').disabled=!p?.configured||!!status?.busy||dirty||loading;$('jpEnable').disabled=!ready||dirty||loading;$('jpEnable').textContent=p?.editing?'关闭编辑':'启用编辑';$('jpPrev').disabled=notePage<=1||!ready;$('jpNext').disabled=!more||!ready;const v2=status?.bridgeVersion>=2,editable=ready&&editAllowed(note)&&!loading;$('jpSyncSettings').disabled=!v2||!ready||!p?.editing||loading;$('jpSyncSettings').textContent=p?.interval?'自动同步 · '+p.interval+' 分钟':'自动同步';for(const b of $('jpFormat').querySelectorAll('button'))b.disabled=!editable||(b.dataset.jpInsert?previewMode==='preview':!v2);$('jpAttachments').disabled=!v2||!ready||!note||note.encryption_applied||loading;}
function clearNote(){clearTimeout(saveTimer);note=null;dirty=false;title.value=body.value='';$('jpTags').textContent='';schedulePreview();controls();}
async function discard(){if(loading){say('正在保存，请稍后再切换');return false;}if(!dirty)return true;if(autoSave&&await saveNote())return true;return await uiConfirm('当前笔记存在未保存内容，确定放弃？',{title:'未保存的笔记',confirmText:'放弃',tone:'warning'});}
async function refreshStatus(){
 const s=await apiCall('status');const previous=status?.active;status=s;if(previous&&previous!==s.active){serial++;folder='';notePage=1;if(!dirty&&!loading)clearNote();}
 $('jpTarget').value=s.active||'webdav';
 const p=s.profiles?.[s.active];
 say(s.installed===false?'组件未安装：在宿主机执行 sudo bash /opt/wgsync/app/joplin/install.sh':s.busy?'Joplin 正在同步，请勿关闭组件':s.lastError?'同步未完成：'+s.lastError:p?.pending?'存在待同步修改'+(p.interval?' · 自动同步已启用':' · 请手动同步'):p?.lastSync?'最近同步：'+new Date(p.lastSync).toLocaleString():p?.configured?'已配置，等待首次同步':'请先配置 WebDAV 或 Joplin Server',!!s.lastError);
 controls();
 if(s.busy&&!poll)poll=setInterval(async()=>{try{const n=await refreshStatus();if(!n.busy){clearInterval(poll);poll=null;if(!dirty)await refresh();else if(n.profiles?.[n.active]?.editing)scheduleSave();}}catch(e){clearInterval(poll);poll=null;say(e.message,true);}},3000);
 return s;
}
async function folders(){
 const list=$('jpFolders');list.replaceChildren();const all=[];
 for(let page=1;page<=100;page++){const r=await apiCall('folders',{page});all.push(...(r.items||[]));if(!r.has_more)break;}
 folderChoices=all;const parentMap=new Map(all.map(f=>[f.id,f])),depth=f=>{let n=0,seen=new Set([f.id]);while(f.parent_id&&parentMap.has(f.parent_id)&&!seen.has(f.parent_id)&&n<10){f=parentMap.get(f.parent_id);seen.add(f.id);n++;}return n;};
 if(folder&&!parentMap.has(folder))folder='';
 const render=(f,label,indent=0)=>{const b=button(label,async()=>{if(!await discard())return;clearNote();folder=f;notePage=1;await folders();await notes();},'jpFolder');b.classList.toggle('active',folder===f);b.style.paddingLeft=(8+indent*12)+'px';list.append(b);};
 render('','全部笔记');const ordered=[...all].sort((a,b)=>String(a.title).localeCompare(String(b.title),undefined,{numeric:true,sensitivity:'base'}));
 const shown=new Set();function draw(parent){for(const f of ordered.filter(f=>(f.parent_id||'')===parent)){if(shown.has(f.id))continue;shown.add(f.id);render(f.id,f.title||'未命名',depth(f));draw(f.id);}}draw('');for(const f of ordered)if(!shown.has(f.id)){shown.add(f.id);render(f.id,f.title||'未命名',depth(f));}
}
async function notes(){const n=++serial,query=$('jpSearch').value.trim(),result=await apiCall('notes',{folder,query,page:notePage});if(n!==serial)return;const list=$('jpNotes');list.replaceChildren();more=!!result.has_more;
 for(const item of result.items||[]){const b=button('',()=>openNote(item.id),'jpNote');b.classList.toggle('active',note?.id===item.id);b.append(el('strong',(item.encryption_applied?'🔒 ':item.is_todo?(item.todo_completed?'☑ ':'☐ '):'')+(item.title||'未命名')),el('small',item.updated_time?new Date(item.updated_time).toLocaleString():'','muted'));list.append(b);}
 if(!list.children.length)list.append(el('p','暂无笔记','muted'));$('jpPage').textContent='第 '+notePage+' 页';controls();}
async function openNote(id){if(!await discard())return;const n=++serial,r=await apiCall('note',{id});if(n!==serial)return;note={...r,profileTarget:status.active};dirty=false;title.value=r.title||'';body.value=r.encryption_applied?'该笔记尚未解密，请在 Joplin 处理主密钥。':r.body||'';$('jpTags').textContent=(r.tags||[]).map(t=>'#'+t.title).join(' · ');schedulePreview();controls();$('jpEditor').scrollIntoView({block:'nearest'});}
async function refresh(){const s=await refreshStatus();if(s.busy||!s.profiles?.[s.active]?.verified){$('jpFolders').replaceChildren();$('jpNotes').replaceChildren();if(!dirty)clearNote();return;}await folders();await notes();if(note&&!dirty&&!loading){const current=note;if(current.profileTarget===s.active){try{await openNote(current.id);}catch(e){clearNote();say('原笔记已无法读取：'+e.message,true);}}else clearNote();}}
function configDialog(){
 const {d,body:content,footer}=editorModal('Joplin 配置','WebDAV 与 Joplin Server 使用独立缓存，不自动切换');
 const target=el('select'),url=el('input'),username=el('input'),password=el('input'),http=el('input');password.type='password';password.autocomplete='new-password';http.type='checkbox';
 for(const [value,label] of [['webdav','WebDAV（主要）'],['server','Joplin Server（备用）']]){const o=el('option',label);o.value=value;target.append(o);}target.value=status?.active||'webdav';
 function field(label,input){const wrap=el('label',undefined,'field');wrap.append(el('span',label),input);return wrap;}
 function fill(){const p=status?.profiles?.[target.value];url.value=p?.url||'';username.value=p?.username||'';password.value='';url.readOnly=username.readOnly=!!p;url.placeholder=target.value==='webdav'?'https://example.com/dav/Joplin':'https://joplin.example.com';}target.onchange=fill;fill();
 content.append(field('同步方式',target),field('完整同步地址（须与现有 Joplin 一致）',url),field('账号',username),field('密码（不会回显）',password),field('允许可信内网 HTTP',http),el('p','首次同步前请在现有 Joplin 导出 JEX。此模块不直接改写 WebDAV 文件；同步由官方 CLI 处理。端到端加密及共享笔记暂不开放编辑。','muted'));
 const btn=button('保存配置',async()=>{btn.disabled=true;try{await apiCall('configure',{target:target.value,url:url.value.trim(),username:username.value,password:password.value,allowHttp:http.checked});password.value='';d.close();folder='';clearNote();await refresh();}finally{btn.disabled=false;}},'primary');footer.append(button('取消',()=>d.close()),btn);
}
$('jpConfig').onclick=async()=>{if(await discard())configDialog();};
$('jpRefresh').onclick=async()=>{if(loading)return;if(dirty&&!await discard())return;if(dirty)clearNote();await refresh().catch(e=>say(e.message,true));};
$('jpTarget').onchange=async()=>{const target=$('jpTarget').value;try{if(!await discard())return;if(!status?.profiles?.[target]?.configured)throw Error('此目标尚未配置，请先打开 Joplin 配置');await apiCall('select',{target});folder='';notePage=1;clearNote();await refresh();}catch(e){say(e.message,true);}finally{$('jpTarget').value=status?.active||'webdav';}};
$('jpSync').onclick=async()=>{try{if(!await uiConfirm('请确认现有 Joplin 已备份，且同步地址、账号正确。同步将通过官方引擎双向执行。',{title:'同步 Joplin',confirmText:'开始同步',tone:'warning'}))return;await apiCall('sync',{confirm:true});await refreshStatus();}catch(e){say(e.message,true);}};
$('jpEnable').onclick=async()=>{try{const p=status?.profiles?.[status.active];if(!p)return;if(!p.editing&&!await uiConfirm('请核对首次同步后的笔记内容和数量，确认备份完整。启用后保存的修改将在手动同步时上传。',{title:'启用笔记编辑',confirmText:'启用'}))return;await apiCall(p.editing?'disable_edit':'enable_edit',{confirm:true});await refreshStatus();}catch(e){say(e.message,true);}};
function scheduleSave(){clearTimeout(saveTimer);if(autoSave&&dirty&&editAllowed(note)&&!status?.busy)saveTimer=setTimeout(()=>saveNote(),1200);}
async function saveNote(){
 clearTimeout(saveTimer);
 if(!dirty)return true;
 if(!note||loading||!editAllowed(note)||status?.busy)return false;
 const original=note,request={target:note.profileTarget,id:note.id,updated_time:note.updated_time,title:title.value,body:body.value};
 loading=true;controls();let saved=false;
 try{
  const r=await apiCall('save',request);
  if(note!==original)return false;
  note={...note,...r};
  dirty=title.value!==request.title||body.value!==request.body;
  say(dirty?'已保存上一版，仍有新修改':status?.profiles?.[status.active]?.interval?'已保存 · 等待自动同步':'已保存 · 请手动同步到远端');
  saved=true;
  // List refresh is not part of the save transaction.
  notes().catch(()=>{});
  return !dirty;
 }catch(e){say('保存失败：'+e.message,true);return false;}
 finally{loading=false;controls();if(saved&&dirty)scheduleSave();}
}
const preview=$('jpPreview'),modeSelect=$('jpPreviewMode');
function schedulePreview(){
 const revision=++previewRevision;clearTimeout(previewTimer);
 if(previewMode==='source'||!note){preview.replaceChildren();return;}
 if(note.encryption_applied){preview.textContent='笔记尚未解密';return;}
 previewTimer=setTimeout(async()=>{try{
  const r=await apiCall('preview',{text:body.value});
  if(revision!==previewRevision||previewMode==='source')return;
  const template=document.createElement('template');template.innerHTML=r.html;preview.replaceChildren(template.content);
 }catch(e){if(revision===previewRevision)preview.textContent='预览失败：'+e.message;}},250);
}
function applyMode(){if(!['source','split','preview'].includes(previewMode))previewMode='split';modeSelect.value=previewMode;body.hidden=previewMode==='preview';preview.hidden=previewMode==='source';$('jpEditArea').classList.toggle('jpSplit',previewMode==='split');schedulePreview();controls();}
modeSelect.onchange=()=>{previewMode=modeSelect.value;uiRemember('joplin.previewMode',previewMode);applyMode();};
$('jpAutoSave').onchange=()=>{autoSave=$('jpAutoSave').checked;uiRemember('joplin.autoSave',autoSave);if(autoSave)scheduleSave();else clearTimeout(saveTimer);};
for(const input of [title,body])input.addEventListener('input',()=>{dirty=true;controls();scheduleSave();schedulePreview();});
save.onclick=()=>saveNote();
window.addEventListener('beforeunload',e=>{if(dirty||loading){e.preventDefault();e.returnValue='';}});
applyMode();
$('jpNew').onclick=async()=>{try{if(!await discard())return;const t=await uiPrompt('笔记名称','',{title:'新建笔记'});if(t===null||!t.trim())return;const n=await apiCall('create',{folder,title:t});clearNote();await notes();await openNote(n.id);}catch(e){say(e.message,true);}};
$('jpFolderNew').onclick=async()=>{try{if(!await discard())return;const t=await uiPrompt('笔记本名称','',{title:'新建笔记本'});if(t===null||!t.trim())return;await apiCall('create_folder',{title:t,parent:folder});await folders();}catch(e){say(e.message,true);}};
$('jpSearch').addEventListener('change',()=>{notePage=1;notes().catch(e=>say(e.message,true));});$('jpSearch').placeholder='搜索全部笔记';
$('jpPrev').onclick=()=>{notePage=Math.max(1,notePage-1);notes().catch(e=>say(e.message,true));};
$('jpNext').onclick=()=>{if(more){notePage++;notes().catch(e=>say(e.message,true));}};

function insertMd(before,after='',fallback='文本'){
 if(body.readOnly||body.hidden)return;
 const a=body.selectionStart,b=body.selectionEnd,text=body.value.slice(a,b)||fallback;
 body.setRangeText(before+text+after,a,b,'end');body.focus();body.dispatchEvent(new Event('input',{bubbles:true}));
}
for(const b of $('jpFormat').querySelectorAll('[data-jp-insert]'))b.onclick=()=>{const fence='\x60\x60\x60',templates={bold:['**','**','粗体'],italic:['*','*','斜体'],heading:['\n## ','\n','标题'],check:['\n- [ ] ','\n','待办事项'],code:['\n'+fence+'\n','\n'+fence+'\n','代码'],link:['[','](https://example.com)','链接']};insertMd(...templates[b.dataset.jpInsert]);};
$('jpSyncSettings').onclick=()=>{
 const p=status?.profiles?.[status.active];if(!p?.editing)return;
 const target=status.active,{d,body:content,footer}=editorModal('自动同步','只同步当前目标，不自动切换 WebDAV 与 Joplin Server');
 const select=el('select');for(const n of [0,1,5,10,30,60]){const o=el('option',n?n+' 分钟':'关闭（手动同步）');o.value=n;select.append(o);}select.value=p.interval||0;
 content.append(select,el('p','开启后由服务器定时同步，保存后约 30 秒尝试同步。首次同步必须手动完成；遇到同步错误将停止自动同步并锁定编辑。请先验证测试目录并备份。','muted'));
 footer.append(button('取消',()=>d.close()),button('保存',async()=>{await apiCall('sync_settings',{target,interval:Number(select.value),confirm:true});d.close();await refreshStatus();},'primary'));
};
async function mutate(action,data={},expected=note){
 if(!note||note!==expected||!editAllowed(note)||loading||status?.busy)return false;
 const noteId=note.id,target=note.profileTarget;
 if(dirty&&!await saveNote())return false;
 if(!note||note.id!==noteId||note.profileTarget!==target||!editAllowed(note)||loading||status?.busy)return false;
 const original=note;loading=true;controls();title.readOnly=body.readOnly=true;
 try{
  const r=await apiCall(action,{target,id:original.id,updated_time:original.updated_time,...data});
  if(note!==original)return false;
  note={...note,...r};title.value=note.title||'';body.value=note.body||'';dirty=false;
  $('jpTags').textContent=(note.tags||[]).map(t=>'#'+t.title).join(' · ');
  schedulePreview();say('已保存 · 等待同步');notes().catch(()=>{});return true;
 }catch(e){say(e.message,true);return false;}finally{loading=false;controls();}
}
$('jpTagsEdit').onclick=async()=>{if(!note)return;const selected=note,value=await uiPrompt('标签（逗号分隔，留空移除全部）',(note.tags||[]).map(t=>t.title).join(', '),{title:'编辑标签'});if(value!==null)await mutate('tags',{tags:[...new Set(value.split(/[,，]/).map(x=>x.trim()).filter(Boolean))]},selected);};
$('jpTodo').onclick=()=>{
 if(!note)return;const selected=note,{d,body:content,footer}=editorModal('待办状态',note.title||'');
 const select=el('select');for(const [v,l] of [['note','普通笔记'],['todo','待办 · 未完成'],['done','待办 · 已完成']]){const o=el('option',l);o.value=v;select.append(o);}select.value=note.is_todo?(note.todo_completed?'done':'todo'):'note';content.append(select);
 footer.append(button('取消',()=>d.close()),button('保存',async()=>{if(await mutate('todo',{todo:select.value!=='note',completed:select.value==='done'},selected))d.close();},'primary'));
};
$('jpMove').onclick=()=>{
 if(!note)return;const selected=note,{d,body:content,footer}=editorModal('移动笔记',note.title||'');
 const select=el('select');for(const f of folderChoices.filter(f=>!f.encryption_applied&&!f.is_shared&&!f.deleted_time)){const o=el('option',f.title);o.value=f.id;select.append(o);}select.value=note.parent_id||'';content.append(select);
 footer.append(button('取消',()=>d.close()),button('移动',async()=>{if(select.value&&await mutate('move',{folder:select.value},selected)){d.close();await refresh();}},'primary'));
};
const MAX_ATTACHMENT=5*1024*1024;
function asBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('无法读取附件'));reader.readAsDataURL(file);});}
function decodeFile(r){return Uint8Array.from(atob(r.data),c=>c.charCodeAt(0));}
async function attachFile(file){
 if(!file||!note||!editAllowed(note)||loading)return false;
 if(!file.size||file.size>MAX_ATTACHMENT){say('当前单个附件上限 5 MiB',true);return false;}
 const selected=note;
 try{const data=await asBase64(file);return await mutate('attach',{name:file.name,data},selected);}catch(e){say(e.message,true);return false;}
}
$('jpAttachments').onclick=async()=>{
 if(!note)return;const selected={id:note.id,target:note.profileTarget},same=()=>note?.id===selected.id&&note?.profileTarget===selected.target;
 const {d,body:content,footer}=editorModal('笔记附件',note.title||'');
 const list=el('div',undefined,'jpAttachmentList'),info=el('p','读取附件…','muted'),picker=el('input');picker.type='file';picker.multiple=true;picker.disabled=!editAllowed(note);content.append(info,picker,list);
 async function load(){try{
  const r=await apiCall('resources',selected);if(!d.open)return;list.replaceChildren();info.textContent=(r.items||[]).length+' 个附件 · 单文件上传/下载上限 5 MiB';
  for(const item of r.items||[]){
   const row=el('div',undefined,'jpAttachmentRow'),label=el('strong',item.filename||item.title||item.id);
   async function read(){return apiCall('resource_file',{...selected,resource:item.id});}
   const download=button('下载',async()=>{const r=await read(),url=URL.createObjectURL(new Blob([decodeFile(r)],{type:'application/octet-stream'}));const a=el('a');a.href=url;a.download=r.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);});
   row.append(label,el('small',item.size?Math.ceil(item.size/1024)+' KB':'','muted'));
   if(/^image\/(png|jpeg|gif|webp)$/.test(item.mime||'')){row.append(button('预览',async()=>{const r=await read();if(!/^image\/(png|jpeg|gif|webp)$/.test(r.mime))throw Error('不支持此图片类型');const url=URL.createObjectURL(new Blob([decodeFile(r)],{type:r.mime})),modal=editorModal('图片预览',r.name),img=el('img',undefined,'jpAttachmentImage');img.src=url;img.alt=r.name;modal.body.append(img);modal.footer.append(button('关闭',()=>modal.d.close()));modal.d.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});}));}
   row.append(download);list.append(row);
  }
 }catch(e){info.textContent=e.message;} }
 picker.onchange=async()=>{const files=[...picker.files];picker.disabled=true;try{for(const file of files){if(!same()||!await attachFile(file))break;}await load();}finally{picker.value='';picker.disabled=!same()||!editAllowed(note);}};
 footer.append(button('关闭',()=>d.close()));await load();
};
body.addEventListener('paste',async e=>{const file=[...(e.clipboardData?.files||[])].find(f=>/^image\/(png|jpeg|gif|webp)$/.test(f.type));if(!file||body.readOnly||!note||status?.bridgeVersion<2)return;e.preventDefault();await attachFile(file);});
// Check status even when a server-side sync was not started from this browser.
let monitorBusy=false;
setInterval(async()=>{if(monitorBusy||$('joplinView').hidden||loading||poll||!status?.profiles?.[status.active]?.configured)return;monitorBusy=true;
 try{const previous=status,p=previous.profiles[previous.active],r=await refreshStatus(),next=r.profiles?.[r.active];if(!r.busy&&next?.verified&&!dirty&&!loading&&(previous.active!==r.active||previous.busy||p.lastSync!==next.lastSync))await refresh();if(previous.busy&&!r.busy&&dirty&&next?.editing)scheduleSave();}catch(e){say(e.message,true);}finally{monitorBusy=false;}
},5000);

window.ipJoplin={show:()=>refresh().catch(e=>say(e.message,true)),dirty:()=>dirty||loading};
if(!$('joplinView').hidden)window.ipJoplin.show();
})();
