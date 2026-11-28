(() => {
'use strict';
const $=id=>document.getElementById(id), apiCall=(action,data={})=>api('/api/joplin',{action,target:status?.active,...data});
let folderChoices=[],pageItems=[],filter='',tag='',resourceCache=new Map(),resourceOwner='',status=null,folder='',note=null,dirty=false,loading=false,notePage=1,more=false,serial=0,poll=null,saveTimer=null,previewTimer=null,previewRevision=0,autoSave=uiPreference('joplin.autoSave',true)!==false,previewMode=uiPreference('joplin.previewMode','split');
const title=$('jpTitle'),body=$('jpBody'),save=$('jpSave'),msg=$('jpStatus');
function say(s,bad=false){msg.textContent=s;msg.classList.toggle('errorText',bad);}
function editAllowed(n){return !!status?.profiles?.[status.active]?.editing&&!!n&&n.profileTarget===status.active&&!n.encryption_applied&&!n.is_locked&&!n.is_conflict&&!n.deleted_time&&!n.is_shared&&(!n.markup_language||n.markup_language===1);}
function controls(){const p=status?.profiles?.[status.active],ready=!!p?.verified&&!status?.busy;title.readOnly=body.readOnly=!(ready&&editAllowed(note));$('jpConfig').disabled=loading||!!status?.busy;$('jpRefresh').disabled=loading;$('jpTarget').disabled=loading||!!status?.busy;$('jpAutoSave').checked=autoSave;save.disabled=!ready||!editAllowed(note)||!dirty||loading;$('jpNew').disabled=!ready||!p?.editing||!folder||loading;$('jpFolderNew').disabled=!ready||!p?.editing||loading;$('jpSync').disabled=!p?.configured||!!status?.busy||dirty||loading;$('jpEnable').disabled=!ready||dirty||loading;$('jpEnable').textContent=p?.editing?'关闭编辑':'启用编辑';$('jpPrev').disabled=notePage<=1||!ready;$('jpNext').disabled=!more||!ready;const v2=status?.bridgeVersion>=2,editable=ready&&editAllowed(note)&&!loading;$('jpSyncSettings').disabled=!v2||!ready||!p?.editing||loading;$('jpSyncSettings').textContent=p?.interval?'自动同步 · '+p.interval+' 分钟':'自动同步';for(const b of $('jpFormat').querySelectorAll('button'))b.disabled=!editable||(b.dataset.jpInsert?previewMode==='preview':!v2);$('jpAttachments').disabled=!v2||!ready||!note||note.encryption_applied||note.is_locked||loading;const v3=status?.bridgeVersion>=3,plain=!!note&&!note.encryption_applied&&!note.is_locked,canRestore=v3&&ready&&p?.editing&&plain&&note.deleted_time&&!note.is_shared&&!note.is_conflict&&(!note.markup_language||note.markup_language===1)&&!loading;$('jpRestore').hidden=!note?.deleted_time;$('jpRestore').disabled=!canRestore;$('jpDelete').hidden=!!note?.deleted_time;$('jpDuplicate').disabled=!v3||!editable;$('jpDelete').disabled=!v3||!editable;$('jpHistory').disabled=!v3||!ready||!plain||note?.deleted_time||note?.is_shared||note?.is_conflict||loading;$('jpExportMd').disabled=!plain||loading;$('jpCopyLink').disabled=!note||loading;$('jpFolderManage').disabled=!v3||!ready||!p?.editing||!folder||loading;$('jpBackup').disabled=!v3||!p?.configured||loading;$('jpLimits').disabled=!v3||!ready||loading;$('jpTrash').disabled=$('jpConflicts').disabled=$('jpTagFilter').disabled=$('jpSort').disabled=!v3||!ready||loading;$('jpBatch').disabled=!v3||!ready||!p?.editing||!pageItems.length||filter==='conflicts'||loading;$('jpImportMd').disabled=!v3||!ready||!p?.editing||!folder||loading;$('jpFavorites').disabled=!v3||!ready||loading;$('jpFavorites').classList.toggle('active',filter==='favorites');$('jpFavorite').disabled=!v3||!ready||!note||!!note.deleted_time||loading;$('jpFavorite').textContent=p?.favorites?.includes(note?.id)?'取消收藏':'收藏';$('jpSyncLog').disabled=!v3||!p?.configured;$('jpTrash').classList.toggle('active',filter==='trash');$('jpConflicts').classList.toggle('active',filter==='conflicts');$('jpTagFilter').value=tag;}
function clearNote(){clearResourceCache();clearTimeout(saveTimer);note=null;dirty=false;title.value=body.value='';$('jpTags').textContent='';schedulePreview();controls();}
async function discard(){if(loading){say('正在保存，请稍后再切换');return false;}if(!dirty)return true;if(autoSave&&await saveNote())return true;return await uiConfirm('当前笔记存在未保存内容，确定放弃？',{title:'未保存的笔记',confirmText:'放弃',tone:'warning'});}
async function refreshStatus(){
 const s=await apiCall('status');const previous=status?.active;status=s;if(previous&&previous!==s.active){serial++;folder='';filter=tag='';pageItems=[];notePage=1;clearResourceCache();if(!dirty&&!loading)clearNote();}
 $('jpTarget').value=s.active||'webdav';
 const p=s.profiles?.[s.active];
 say(s.installed===false?'组件未安装：在宿主机执行 sudo bash /opt/wgsync/app/joplin/install.sh':s.busy?(s.backupJob?.running?'正在导出 JEX 备份，请勿关闭组件':'Joplin 正在同步，请勿关闭组件'):s.backupJob?.error?'备份失败：'+s.backupJob.error:s.lastError?'同步未完成：'+s.lastError:p?.pending?'存在待同步修改'+(p.interval?' · 自动同步已启用':' · 请手动同步'):p?.lastSync?'最近同步：'+new Date(p.lastSync).toLocaleString():p?.configured?'已配置，等待首次同步':'请先配置 WebDAV 或 Joplin Server',!!s.lastError);
 controls();
 if(s.busy&&!poll)poll=setInterval(async()=>{try{const n=await refreshStatus();if(!n.busy){clearInterval(poll);poll=null;if(!dirty)await refresh();else if(n.profiles?.[n.active]?.editing)scheduleSave();}}catch(e){clearInterval(poll);poll=null;say(e.message,true);}},3000);
 return s;
}
async function folders(){
 const list=$('jpFolders');list.replaceChildren();const all=[];
 for(let page=1;page<=100;page++){const r=await apiCall('folders',{page});all.push(...(r.items||[]));if(!r.has_more)break;}
 folderChoices=all;const parentMap=new Map(all.map(f=>[f.id,f])),depth=f=>{let n=0,seen=new Set([f.id]);while(f.parent_id&&parentMap.has(f.parent_id)&&!seen.has(f.parent_id)&&n<10){f=parentMap.get(f.parent_id);seen.add(f.id);n++;}return n;};
 if(folder&&!parentMap.has(folder))folder='';
 const render=(f,label,indent=0)=>{const b=button(label,async()=>{if(!await discard())return;clearNote();folder=f;filter=tag='';$('jpSearch').value='';notePage=1;await folders();await notes();},'jpFolder');b.classList.toggle('active',!filter&&!tag&&folder===f);b.style.paddingLeft=(8+indent*12)+'px';list.append(b);};
 render('','全部笔记');const ordered=[...all].sort((a,b)=>String(a.title).localeCompare(String(b.title),undefined,{numeric:true,sensitivity:'base'}));
 const shown=new Set();function draw(parent){for(const f of ordered.filter(f=>(f.parent_id||'')===parent)){if(shown.has(f.id))continue;shown.add(f.id);render(f.id,f.title||'未命名',depth(f));draw(f.id);}}draw('');for(const f of ordered)if(!shown.has(f.id)){shown.add(f.id);render(f.id,f.title||'未命名',depth(f));}
}
async function notes(){const n=++serial,query=filter||tag?'':$('jpSearch').value.trim(),[sort,dir]=$('jpSort').value.split(':'),result=await apiCall('notes',{folder,query,filter,tag,sort,dir,page:notePage});if(n!==serial)return;const list=$('jpNotes');list.replaceChildren();more=!!result.has_more;pageItems=result.items||[];
 for(const item of pageItems){const b=button('',()=>openNote(item.id),'jpNote');b.classList.toggle('active',note?.id===item.id);b.append(el('strong',(item.encryption_applied?'🔒 ':item.is_todo?(item.todo_completed?'☑ ':'☐ '):'')+(item.title||'未命名')),el('small',item.updated_time?new Date(item.updated_time).toLocaleString():'','muted'));list.append(b);}
 if(!list.children.length)list.append(el('p','暂无笔记','muted'));$('jpPage').textContent='第 '+notePage+' 页';controls();}
async function openNote(id){if(!await discard())return;const n=++serial,r=await apiCall('note',{id});if(n!==serial)return;if(resourceOwner!==status.active+':'+r.id)clearResourceCache();note={...r,profileTarget:status.active};dirty=false;title.value=r.title||'';body.value=r.encryption_applied?'该笔记尚未解密，请在 Joplin 处理主密钥。':r.body||'';$('jpTags').textContent=(r.tags||[]).map(t=>'#'+t.title).join(' · ');schedulePreview();controls();$('jpEditor').scrollIntoView({block:'nearest'});}
async function refresh(){const s=await refreshStatus();if(s.busy||!s.profiles?.[s.active]?.verified){pageItems=[];$('jpFolders').replaceChildren();$('jpNotes').replaceChildren();if(!dirty)clearNote();return;}await folders();if(status?.bridgeVersion>=3)await loadTags();await notes();if(note&&!dirty&&!loading){const current=note;if(current.profileTarget===s.active){try{await openNote(current.id);}catch(e){clearNote();say('原笔记已无法读取：'+e.message,true);}}else clearNote();}}
function configDialog(){
 const {d,body:content,footer}=editorModal('Joplin 配置','WebDAV 与 Joplin Server 使用独立缓存，不自动切换');
 const target=el('select'),url=el('input'),username=el('input'),password=el('input'),http=el('input');password.type='password';password.autocomplete='new-password';http.type='checkbox';
 for(const [value,label] of [['webdav','WebDAV（主要）'],['server','Joplin Server（备用）']]){const o=el('option',label);o.value=value;target.append(o);}target.value=status?.active||'webdav';
 function field(label,input){const wrap=el('label',undefined,'field');wrap.append(el('span',label),input);return wrap;}
 function fill(){const p=status?.profiles?.[target.value];url.value=p?.url||'';username.value=p?.username||'';password.value='';url.readOnly=username.readOnly=!!p;url.placeholder=target.value==='webdav'?'https://example.com/dav/Joplin':'https://joplin.example.com';}target.onchange=fill;fill();
 content.append(field('同步方式',target),field('完整同步地址（须与现有 Joplin 一致）',url),field('账号',username),field('密码（不会回显）',password),field('允许可信内网 HTTP',http),el('p','首次同步前请在现有 Joplin 导出 JEX。此模块不直接改写 WebDAV 文件；同步由官方 CLI 处理。端到端加密及共享笔记暂不开放编辑。','muted'));
 const btn=button('保存配置',async()=>{btn.disabled=true;try{await apiCall('configure',{target:target.value,url:url.value.trim(),username:username.value,password:password.value,allowHttp:http.checked});password.value='';d.close();folder='';filter=tag='';clearNote();await refresh();}finally{btn.disabled=false;}},'primary');footer.append(button('取消',()=>d.close()),button('检测连接',async()=>{try{const r=await apiCall('test_connection',{target:target.value,url:url.value.trim(),username:username.value,password:password.value,allowHttp:http.checked});await uiConfirm(r.message,{title:'连接检测',confirmText:'确定'});}catch(e){await uiConfirm(e.message,{title:'检测失败',confirmText:'确定'});}}),btn);
}
$('jpConfig').onclick=async()=>{if(await discard())configDialog();};
$('jpRefresh').onclick=async()=>{if(loading)return;if(dirty&&!await discard())return;if(dirty)clearNote();await refresh().catch(e=>say(e.message,true));};
$('jpTarget').onchange=async()=>{const target=$('jpTarget').value;try{if(!await discard())return;if(!status?.profiles?.[target]?.configured)throw Error('此目标尚未配置，请先打开 Joplin 配置');await apiCall('select',{target});folder='';filter=tag='';notePage=1;clearNote();await refresh();}catch(e){say(e.message,true);}finally{$('jpTarget').value=status?.active||'webdav';}};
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
  const template=document.createElement('template');template.innerHTML=r.html;preview.replaceChildren(template.content);decoratePreview(revision);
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
$('jpSearch').addEventListener('change',()=>{filter=tag='';notePage=1;notes().catch(e=>say(e.message,true));});$('jpSearch').placeholder='搜索全部笔记';
$('jpPrev').onclick=()=>{notePage=Math.max(1,notePage-1);notes().catch(e=>say(e.message,true));};
$('jpNext').onclick=()=>{if(more){notePage++;notes().catch(e=>say(e.message,true));}};

function insertMd(before,after='',fallback='文本'){
 if(body.readOnly||body.hidden)return;
 const a=body.selectionStart,b=body.selectionEnd,text=body.value.slice(a,b)||fallback;
 body.setRangeText(before+text+after,a,b,'end');body.focus();body.dispatchEvent(new Event('input',{bubbles:true}));
}
for(const b of $('jpFormat').querySelectorAll('[data-jp-insert]'))b.onclick=()=>{const fence='\x60\x60\x60',templates={bold:['**','**','粗体'],italic:['*','*','斜体'],heading:['\n## ','\n','标题'],check:['\n- [ ] ','\n','待办事项'],code:['\n'+fence+'\n','\n'+fence+'\n','代码'],link:['[','](https://example.com)','链接'],table:['\n| 列1 | 列2 |\n| --- | --- |\n| ',' | 内容 |\n','内容'],quote:['\n> ','\n','引用'],list:['\n- ','\n','项目']};insertMd(...templates[b.dataset.jpInsert]);};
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
 const select=el('select');for(const [v,l] of [['note','普通笔记'],['todo','待办 · 未完成'],['done','待办 · 已完成']]){const o=el('option',l);o.value=v;select.append(o);}select.value=note.is_todo?(note.todo_completed?'done':'todo'):'note';const due=el('input');due.type='datetime-local';if(note.todo_due){const time=new Date(note.todo_due);due.value=new Date(time.getTime()-time.getTimezoneOffset()*60000).toISOString().slice(0,16);}content.append(select,el('p','到期时间（可选）','muted'),due);
 footer.append(button('取消',()=>d.close()),button('保存',async()=>{if(await mutate('todo',{todo:select.value!=='note',completed:select.value==='done',due:due.value?new Date(due.value).getTime():0},selected))d.close();},'primary'));
};
$('jpMove').onclick=()=>{
 if(!note)return;const selected=note,{d,body:content,footer}=editorModal('移动笔记',note.title||'');
 const select=el('select');for(const f of folderChoices.filter(f=>!f.encryption_applied&&!f.is_shared&&!f.deleted_time)){const o=el('option',f.title);o.value=f.id;select.append(o);}select.value=note.parent_id||'';content.append(select);
 footer.append(button('取消',()=>d.close()),button('移动',async()=>{if(select.value&&await mutate('move',{folder:select.value},selected)){d.close();await refresh();}},'primary'));
};
const attachmentMiB=()=>status?.profiles?.[status.active]?.attachmentMiB||5;
function asBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('无法读取附件'));reader.readAsDataURL(file);});}
function decodeFile(r){return Uint8Array.from(atob(r.data),c=>c.charCodeAt(0));}
async function attachFile(file){
 if(!file||!note||!editAllowed(note)||loading)return false;
 if(!file.size||file.size>attachmentMiB()*1024*1024){say('当前单个附件上限 '+attachmentMiB()+' MiB',true);return false;}
 const selected=note;
 try{const data=await asBase64(file);return await mutate('attach',{name:file.name,data},selected);}catch(e){say(e.message,true);return false;}
}
$('jpAttachments').onclick=async()=>{
 if(!note)return;const selected={id:note.id,target:note.profileTarget},same=()=>note?.id===selected.id&&note?.profileTarget===selected.target;
 const {d,body:content,footer}=editorModal('笔记附件',note.title||'');
 const list=el('div',undefined,'jpAttachmentList'),info=el('p','读取附件…','muted'),picker=el('input');picker.type='file';picker.multiple=true;picker.disabled=!editAllowed(note);content.append(info,picker,list);
 async function load(){try{
  const r=await apiCall('resources',selected);if(!d.open)return;list.replaceChildren();info.textContent=(r.items||[]).length+' 个附件 · 单文件上传/下载上限 '+attachmentMiB()+' MiB';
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


async function loadTags(){
 const sel=$('jpTagFilter'),all=[];for(let page=1;page<=100;page++){const r=await apiCall('tag_list',{page});all.push(...(r.items||[]));if(!r.has_more)break;}
 sel.replaceChildren();const empty=el('option','全部标签');empty.value='';sel.append(empty);for(const item of all){const o=el('option',item.title||'未命名');o.value=item.id;sel.append(o);}if(tag&&!all.some(x=>x.id===tag))tag='';sel.value=tag;
}
async function selectFilter(next,nextTag=''){if(!await discard())return;clearNote();folder='';filter=next;tag=nextTag;notePage=1;$('jpSearch').value='';await folders();await notes();}
$('jpTrash').onclick=()=>selectFilter(filter==='trash'?'':'trash').catch(e=>say(e.message,true));
$('jpConflicts').onclick=()=>selectFilter(filter==='conflicts'?'':'conflicts').catch(e=>say(e.message,true));
$('jpFavorites').onclick=()=>selectFilter(filter==='favorites'?'':'favorites').catch(e=>say(e.message,true));
$('jpFavorite').onclick=async()=>{try{if(!note)return;const p=status.profiles[status.active],id=note.id;await apiCall('favorite',{target:note.profileTarget,id,enabled:!p.favorites?.includes(id)});await refreshStatus();if(filter==='favorites')await notes();}catch(e){say(e.message,true);}};
$('jpSyncLog').onclick=()=>{const {d,body:content,footer}=editorModal('同步记录','最近 30 次结果（不包含账号、凭据及笔记正文）');const items=status?.profiles?.[status.active]?.syncHistory||[];for(const x of items)content.append(el('p',new Date(x.time).toLocaleString()+' · '+(x.automatic?'自动':'手动')+' · '+(x.ok?'成功':'失败')));if(!items.length)content.append(el('p','暂无记录','muted'));footer.append(button('关闭',()=>d.close()));};
$('jpTagFilter').onchange=async()=>{const val=$('jpTagFilter').value;try{await selectFilter('',val);}catch(e){say(e.message,true);}finally{$('jpTagFilter').value=tag;}};
$('jpSort').value=uiPreference('joplin.sort','updated_time:DESC');if(!$('jpSort').value)$('jpSort').value='updated_time:DESC';
$('jpSort').onchange=()=>{uiRemember('joplin.sort',$('jpSort').value);notePage=1;notes().catch(e=>say(e.message,true));};
function folderSelect(value='',allowRoot=false){
 const select=el('select');if(allowRoot){const o=el('option','根目录');o.value='';select.append(o);}
 for(const f of folderChoices.filter(f=>!f.encryption_applied&&!f.is_shared&&!f.deleted_time)){const o=el('option',f.title||'未命名');o.value=f.id;select.append(o);}if(value)select.value=value;return select;
}
$('jpFolderManage').onclick=()=>{
 const selected=folderChoices.find(x=>x.id===folder);if(!selected)return;
 const target=status.active,{d,body:content,footer}=editorModal('笔记本管理',selected.title||''),name=el('input'),parent=folderSelect(selected.parent_id||'',true);
 name.value=selected.title||'';content.append(el('p','笔记本名称','muted'),name,el('p','父笔记本（移动）','muted'),parent);
 function request(operation,values){return apiCall('folder_manage',{target,id:selected.id,updated_time:selected.updated_time,operation,...values});}
 footer.append(button('关闭',()=>d.close()),button('重命名',async()=>{await request('rename',{title:name.value});d.close();await refresh();}),button('移动',async()=>{await request('move',{parent:parent.value});d.close();await refresh();}));
};
$('jpDuplicate').onclick=async()=>{
 try{if(!note||!editAllowed(note)||loading)return;if(dirty&&!await saveNote())return;const selected=note,r=await apiCall('duplicate',{target:selected.profileTarget,id:selected.id,updated_time:selected.updated_time});clearNote();await notes();await openNote(r.id);}catch(e){say(e.message,true);}
};
async function trashAction(op){
 if(!note||loading)return;if(dirty&&!await saveNote())return;
 const selected=note,target=selected.profileTarget;
 let destination='';
 if(op==='restore'){
  const {d,body:content,footer}=editorModal('恢复笔记',selected.title||''),select=folderSelect(selected.parent_id||'');content.append(el('p','选择恢复目标笔记本（原笔记本不存在时请选择其他笔记本）','muted'),select);
  footer.append(button('取消',()=>d.close()),button('恢复',async()=>{if(!select.value)return;const r=await apiCall('restore',{target,id:selected.id,updated_time:selected.updated_time,folder:select.value,confirm:true});if(!r.ok)throw Error(r.error);d.close();clearNote();await refresh();},'primary'));return;
 }
 if(!await uiConfirm('将此笔记移入 Joplin 回收站？同步后其他设备也会看到该删除。',{title:'删除笔记',confirmText:'移入回收站',tone:'warning'}))return;
 const r=await apiCall('trash',{target,id:selected.id,updated_time:selected.updated_time,confirm:true});if(!r.ok)throw Error(r.error);clearNote();await refresh();
}
$('jpDelete').onclick=()=>trashAction('trash').catch(e=>say(e.message,true));
$('jpRestore').onclick=()=>trashAction('restore').catch(e=>say(e.message,true));
$('jpBatch').onclick=async()=>{
 if(!await discard())return;const target=status.active,items=pageItems.filter(x=>!x.encryption_applied&&!x.is_locked&&!x.is_shared&&!x.is_conflict&&(!x.markup_language||x.markup_language===1)),trash=filter==='trash';
 const {d,body:content,footer}=editorModal('批量管理',trash?'回收站 · 当前页':'当前页笔记');
 const list=el('div'),checks=[],all=el('input');all.type='checkbox';const allLabel=el('label',undefined,'jpBatchRow');allLabel.append(all,el('span','全选当前可操作笔记'));list.append(allLabel);
 for(const item of items){const label=el('label',undefined,'jpBatchRow'),c=el('input');c.type='checkbox';checks.push([item,c]);label.append(c,el('span',item.title||'未命名'));list.append(label);}all.onchange=()=>{for(const [,c] of checks)c.checked=all.checked;};
 const dest=folderSelect(),op=el('select');for(const [v,l] of (trash?[['restore','恢复到笔记本']]:[['move','移动到笔记本'],['trash','移入回收站']])){const o=el('option',l);o.value=v;op.append(o);}op.onchange=()=>{dest.hidden=op.value==='trash';};
 content.append(list,op,dest);
 footer.append(button('取消',()=>d.close()),button('执行',async()=>{
  const selected=checks.filter(([,c])=>c.checked).map(([x])=>({id:x.id,updated_time:x.updated_time}));if(!selected.length)return;
  if(!await uiConfirm('确认对 '+selected.length+' 篇笔记执行'+op.selectedOptions[0].textContent+'？',{title:'批量操作',confirmText:'确认',tone:'warning'}))return;
  const r=await apiCall('batch',{target,items:selected,operation:op.value,folder:dest.value,confirm:true});d.close();clearNote();await refresh();say(r.ok?'已处理 '+r.done.length+' 篇笔记':'已处理 '+r.done.length+' 篇；'+r.error,!r.ok);
 },'primary'));
};
$('jpHistory').onclick=async()=>{
 if(!note)return;const selected=note,context={id:note.id,target:note.profileTarget};
 const {d,body:content,footer}=editorModal('网页编辑历史','每篇笔记最多保留最近 20 个网页修改前的正文版本，不等同于官方历史');
 const list=el('select'),text=el('pre',undefined,'jpHistoryBody'),items=(await apiCall('history',context)).items||[];
 for(const item of items){const o=el('option',new Date(item.saved_at).toLocaleString()+' · '+item.title);o.value=item.key;list.append(o);}
 async function show(){if(!list.value){text.textContent='暂无网页编辑历史';return;}const v=await apiCall('history_read',{...context,key:list.value});text.textContent=v.title+'\n\n'+v.body;}list.onchange=()=>show().catch(e=>{text.textContent=e.message;});
 content.append(list,text);const restore=button('恢复此版本',async()=>{if(!list.value||!await uiConfirm('恢复所选版本？当前内容也会保存为历史。',{title:'恢复历史',confirmText:'恢复'}))return;if(await mutate('history_restore',{key:list.value},selected))d.close();},'primary');restore.disabled=!items.length||!editAllowed(note);footer.append(button('关闭',()=>d.close()),restore);await show();
};
function downloadBlob(name,blob){const url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
$('jpExportMd').onclick=()=>{if(!note||note.encryption_applied||note.is_locked)return;const name=(title.value||'note').replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').slice(0,120);downloadBlob(name+'.md',new Blob([body.value],{type:'text/plain;charset=utf-8'}));};
$('jpCopyLink').onclick=()=>{if(note)copy('['+(note.title||'笔记').replace(/[\[\]\\]/g,'_')+'](:/'+note.id+')');};
$('jpImportMd').onclick=async()=>{
 if(!folder||!await discard())return;const target=status.active,selectedFolder=folder,{d,body:content,footer}=editorModal('导入 Markdown','导入为新笔记，不覆盖已有内容；不自动导入外部引用附件');
 const picker=el('input');picker.type='file';picker.accept='.md,.markdown,text/markdown';picker.multiple=true;content.append(picker);
 footer.append(button('取消',()=>d.close()),button('导入',async()=>{let count=0;for(const file of picker.files){if(file.size>400000)throw Error('Markdown 文件超过 400KB，已导入 '+count+' 篇');const body=await file.text(),name=file.name.replace(/\.(md|markdown)$/i,'');await apiCall('create',{target,folder:selectedFolder,title:name||'导入笔记',body});count++;}d.close();await refresh();say('已导入 '+count+' 篇笔记');},'primary'));
};
$('jpLimits').onclick=()=>{
 const target=status.active,{d,body:content,footer}=editorModal('附件设置','单个附件上传与下载限制'),select=el('select');
 for(const n of [5,10,20]){const o=el('option',n+' MiB');o.value=n;select.append(o);}select.value=attachmentMiB();content.append(select,el('p','当前使用受限内存传输，最大 20 MiB；手机客户端或同步服务可能另有限制。','muted'));
 footer.append(button('关闭',()=>d.close()),button('保存',async()=>{await apiCall('attachment_settings',{target,mib:Number(select.value)});d.close();await refreshStatus();},'primary'));
};
$('jpBackup').onclick=async()=>{
 const target=status.active,{d,body:content,footer}=editorModal('JEX 备份','由 Joplin 官方 CLI 导出笔记、笔记本、标签和资源；备份可能含明文，请妥善保存');
 const list=el('div'),info=el('p','','muted');content.append(info,list);
 let working=false;
 async function draw(){if(working||!d.open)return;working=true;try{const state=await apiCall('status');if(state.active!==target){info.textContent='目标已切换，请重新打开';return;}info.textContent=state.backupJob?.target===target?(state.backupJob.running?'正在导出备份…':state.backupJob.error||'最近备份已完成'):'最多保留 10 份，不自动删除';start.disabled=!!state.busy||!state.profiles?.[target]?.verified;if(state.busy)return;
 const r=await apiCall('backup_list',{target});if(!d.open)return;list.replaceChildren();for(const item of r.items||[]){const row=el('div',undefined,'jpBackupRow'),a=el('a','下载');a.href='/api/joplin/backup-download?'+new URLSearchParams({target,name:item.name});a.download='joplin-'+target+'-'+item.name;row.append(el('strong',new Date(item.created).toLocaleString()),el('small',Math.ceil(item.size/1024)+' KB','muted'),a,button('删除',async()=>{if(!await uiConfirm('删除服务器上的这份备份文件？',{title:'删除备份',confirmText:'删除'}))return;await apiCall('backup_delete',{target,name:item.name,confirm:true});await draw();}));list.append(row);}if(!list.children.length)list.append(el('p','尚无备份','muted'));
 }catch(e){info.textContent=e.message;}finally{working=false;}}
 const start=button('创建 JEX 备份',async()=>{if(dirty&&!await saveNote())return;if(!await uiConfirm('创建包含笔记内容和附件的 JEX 备份？请保护备份文件。',{title:'创建备份',confirmText:'开始'}))return;await apiCall('backup',{target,confirm:true});await draw();await refreshStatus();},'primary');
 footer.append(button('关闭',()=>d.close()),start);const timer=setInterval(draw,4000);d.addEventListener('close',()=>clearInterval(timer),{once:true});await draw();
};
body.addEventListener('dragover',e=>{if(!body.readOnly&&e.dataTransfer?.types.includes('Files'))e.preventDefault();});
body.addEventListener('drop',async e=>{const files=[...(e.dataTransfer?.files||[])];if(!files.length||body.readOnly)return;e.preventDefault();for(const file of files)if(!await attachFile(file))break;});
function clearResourceCache(){for(const v of resourceCache.values())if(v.url)URL.revokeObjectURL(v.url);resourceCache.clear();resourceOwner='';}
const previewMime=mime=>/^(?:image\/(?:png|jpeg|gif|webp)|audio\/(?:mpeg|ogg|wav|mp4|webm|flac|x-wav)|video\/(?:mp4|webm|ogg)|application\/pdf)$/.test(mime||'');
async function inlineResource(context,item){
 const owner=context.target+':'+context.id;
 if(resourceOwner!==owner){clearResourceCache();resourceOwner=owner;}
 const cached=resourceCache.get(item.id);if(cached)return cached;
 const r=await apiCall('resource_file',{...context,resource:item.id});
 if(resourceOwner!==owner)throw Error('笔记已切换');
 const mime=previewMime(r.mime)?r.mime:'application/octet-stream',url=URL.createObjectURL(new Blob([decodeFile(r)],{type:mime})),value={url,mime,name:r.name};resourceCache.set(item.id,value);return value;
}
function mediaElement(value){
 if(value.mime.startsWith('image/')){const img=el('img');img.src=value.url;img.alt=value.name;img.loading='lazy';return img;}
 if(value.mime.startsWith('audio/')||value.mime.startsWith('video/')){const media=el(value.mime.startsWith('audio/')?'audio':'video');media.controls=true;media.preload='metadata';media.src=value.url;return media;}
 const a=el('a',value.mime==='application/pdf'?'打开 PDF 预览':'下载 '+value.name);a.href=value.url;if(value.mime==='application/pdf'){a.target='_blank';a.rel='noopener noreferrer';}else a.download=value.name;return a;
}
async function decoratePreview(revision){
 for(const pre of preview.querySelectorAll('pre')){const code=pre.querySelector('code');if(code){const b=button('复制代码',()=>copy(code.textContent),'jpCopyCode secondary');pre.append(b);}}
 if(status?.bridgeVersion<3||!note||note.encryption_applied||note.is_locked)return;
 const nodes=[...preview.querySelectorAll('[data-jp-ref]')];if(!nodes.length)return;
 const context={id:note.id,target:note.profileTarget},same=()=>previewRevision===revision&&note?.id===context.id&&note?.profileTarget===context.target;
 try{
  const list=(await apiCall('resources',context)).items||[],map=new Map(list.map(x=>[x.id,x]));
  if(!same())return;
  let images=0;
  for(const node of nodes){
   const id=node.dataset.jpRef,item=map.get(id);
   if(!item){if(node.dataset.jpKind==='link')node.onclick=e=>{e.preventDefault();openNote(id).catch(x=>say(x.message,true));};continue;}
   const activate=async()=>{try{const value=await inlineResource(context,item);if(same()&&node.isConnected){const media=mediaElement(value);if(node.tagName==='A')node.replaceWith(media);else node.replaceChildren(media);}}catch(e){if(same())say('附件：'+e.message,true);}};
   if(node.dataset.jpKind==='image'&&/^image\/(png|jpeg|gif|webp)$/.test(item.mime||'')&&images++<12){await activate();if(!same())return;}
   else{if(node.tagName==='A')node.onclick=e=>{e.preventDefault();activate();};else{node.replaceChildren(button('加载附件',activate,'secondary'));}}
  }
 }catch(e){if(same())say('附件预览：'+e.message,true);}
}
window.ipJoplin={show:()=>refresh().catch(e=>say(e.message,true)),dirty:()=>dirty||loading};
if(!$('joplinView').hidden)window.ipJoplin.show();
})();
