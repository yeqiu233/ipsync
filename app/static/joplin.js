(() => {
'use strict';
const $=id=>document.getElementById(id), apiCall=(action,data={})=>api('/api/joplin',{action,target:status?.active,...data});
let richRequest=0,richSession=null,noteHistory=[],historyIndex=-1,historyTarget='',lastEditorFocus=null,inlineCM=null,inlineUpdating=false,inlineLoading=false,openTabs=[],treeCollapsed=new Set(),treeTarget='',folderChoices=[],tagChoices=[],pageItems=[],filter='',tag='',resourceCache=new Map(),resourceOwner='',status=null,folder='',note=null,dirty=false,loading=false,notePage=1,more=false,serial=0,poll=null,saveTimer=null,previewTimer=null,previewRevision=0,autoSave=uiPreference('joplin.autoSave',true)!==false,previewMode=uiPreference('joplin.previewMode','split');
const title=$('jpTitle'),body=$('jpBody'),save=$('jpSave'),msg=$('jpStatus');
function say(s,bad=false){msg.textContent=s;msg.classList.toggle('errorText',bad);}
function editAllowed(n){return !!status?.profiles?.[status.active]?.editing&&!!n&&n.profileTarget===status.active&&!n.encryption_applied&&!n.is_locked&&!n.is_conflict&&!n.deleted_time&&!n.is_shared&&!n.share_id&&(!n.markup_language||n.markup_language===1);}
function controls(){const p=status?.profiles?.[status.active],ready=!!p?.verified&&!status?.busy;title.readOnly=body.readOnly=!(ready&&editAllowed(note));$('jpConfig').disabled=loading||!!status?.busy;$('jpRefresh').disabled=loading;$('jpTarget').disabled=loading||!!status?.busy;$('jpAutoSave').checked=autoSave;save.disabled=!ready||!editAllowed(note)||!dirty||loading;$('jpNew').disabled=!ready||!p?.editing||!folder||loading;$('jpFolderNew').disabled=!ready||!p?.editing||loading;$('jpSync').disabled=!p?.configured||!!status?.busy||dirty||loading;$('jpEnable').disabled=!ready||dirty||loading;$('jpEnable').textContent=p?.editing?'关闭编辑':'启用编辑';$('jpPrev').disabled=notePage<=1||!ready;$('jpNext').disabled=!more||!ready;const v2=status?.bridgeVersion>=2,editable=ready&&editAllowed(note)&&!loading;$('jpSyncSettings').disabled=!v2||!ready||!p?.editing||loading;$('jpSyncSettings').textContent=p?.interval?'自动同步 · '+p.interval+' 分钟':'自动同步';for(const b of $('jpFormat').querySelectorAll('button'))b.disabled=!editable||(b.dataset.jpInsert?previewMode==='preview':!v2);$('jpAttachments').disabled=!v2||!ready||!note||note.encryption_applied||note.is_locked||loading;const v3=status?.bridgeVersion>=3,plain=!!note&&!note.encryption_applied&&!note.is_locked,canRestore=v3&&ready&&p?.editing&&plain&&note.deleted_time&&!note.is_shared&&!note.share_id&&!note.is_conflict&&(!note.markup_language||note.markup_language===1)&&!loading;$('jpRestore').hidden=!note?.deleted_time;$('jpRestore').disabled=!canRestore;$('jpDelete').hidden=!!note?.deleted_time;$('jpDuplicate').disabled=!v3||!editable;$('jpDelete').disabled=!v3||!editable;$('jpHistory').disabled=!v3||!ready||!plain||note?.deleted_time||note?.is_shared||note?.share_id||note?.is_conflict||loading;$('jpExportMd').disabled=!plain||loading;$('jpCopyLink').disabled=!note||loading;$('jpFolderManage').disabled=!v3||!ready||!p?.editing||!folder||loading;$('jpBackup').disabled=!v3||!p?.configured||loading;$('jpLimits').disabled=!v3||!ready||loading;$('jpTrash').disabled=$('jpConflicts').disabled=$('jpTagFilter').disabled=$('jpSort').disabled=!v3||!ready||loading;$('jpBatch').disabled=!v3||!ready||!p?.editing||!pageItems.length||filter==='conflicts'||loading;$('jpImportMd').disabled=!v3||!ready||!p?.editing||!folder||loading;$('jpFavorites').disabled=!v3||!ready||loading;$('jpFavorites').classList.toggle('active',filter==='favorites');$('jpFavorite').disabled=!v3||!ready||!note||!!note.deleted_time||loading;$('jpFavorite').textContent=p?.favorites?.includes(note?.id)?'取消收藏':'收藏';$('jpSyncLog').disabled=!v3||!p?.configured;$('jpTrash').classList.toggle('active',filter==='trash');$('jpConflicts').classList.toggle('active',filter==='conflicts');$('jpTagFilter').value=tag;const v4=status?.bridgeVersion>=4;$('jpBackupPolicy').disabled=!v4||!ready||loading;$('jpPins').disabled=!v4||!ready||loading;$('jpPins').classList.toggle('active',filter==='pins');$('jpPin').disabled=!v4||!ready||!plain||!!note.deleted_time||loading;$('jpPin').textContent=p?.pins?.includes(note?.id)?'取消置顶':'置顶';$('jpTagsManage').disabled=!v4||!ready||!p?.editing||loading;$('jpFolderTrash').disabled=!v4||!ready||!p?.editing||loading;$('jpProperties').disabled=!v4||!ready||!plain||loading;$('jpMerge').hidden=!note?.is_conflict;$('jpMerge').disabled=!v4||!ready||!plain||!note.is_conflict||!p?.editing||loading;$('jpTable').disabled=!editable||previewMode==='preview';$('jpRich').disabled=!editable;$('jpOutline').disabled=!plain;$('jpPrint').disabled=!plain||loading;const v5=status?.bridgeVersion>=5;$('jpRecent').disabled=!v5||!ready||loading;$('jpRecent').classList.toggle('active',filter==='recent');$('jpHealth').disabled=!v5||!ready||loading;$('jpTemplates').disabled=!v5||!ready||loading;$('jpAdvancedSearch').disabled=!ready||loading;$('jpFind').disabled=!plain||loading;$('jpStats').disabled=!plain;$('jpFont').disabled=false;$('jpFocus').disabled=false;for(const id of ['jpTagsEdit','jpTodo','jpMove'])$(id).disabled=!editable;syncRichEditor();updateDesktopControls();syncInlineEditor();}
function clearNote(){closeRichEditor();clearResourceCache();clearTimeout(saveTimer);note=null;dirty=false;title.value=body.value='';$('jpTags').textContent='';renderTabs();for(const b of $('jpNotes').querySelectorAll('.jpNote'))b.classList.remove('active');schedulePreview();controls();}
async function discard(){if(loading){say('正在保存，请稍后再切换');return false;}if(!dirty)return true;if(autoSave&&await saveNote())return true;return await uiConfirm('当前笔记存在未保存内容，确定放弃？',{title:'未保存的笔记',confirmText:'放弃',tone:'warning'});}
async function refreshStatus(){
 const s=await apiCall('status');const previous=status?.active;status=s;if(previous&&previous!==s.active){openTabs=[];noteHistory=[];historyIndex=-1;historyTarget=s.active;tagChoices=[];drawTagTree();renderTabs();serial++;folder='';filter=tag='';pageItems=[];notePage=1;clearResourceCache();if(!dirty&&!loading)clearNote();}
 $('jpTarget').value=s.active||'webdav';
 const p=s.profiles?.[s.active];
 say(s.installed===false?'组件未安装：在宿主机执行 sudo bash /opt/wgsync/app/joplin/install.sh':s.busy?(s.backupJob?.running?'正在导出 JEX 备份，请勿关闭组件':'Joplin 正在同步'+progressText(s.syncJob?.progress)):s.backupJob?.error?'备份失败：'+s.backupJob.error:s.lastError?'同步未完成：'+s.lastError:p?.pending?'存在待同步修改'+(p.interval?' · 自动同步已启用':' · 请手动同步'):p?.lastSync?'最近同步：'+new Date(p.lastSync).toLocaleString():p?.configured?'已配置，等待首次同步':'请先配置 WebDAV 或 Joplin Server',!!s.lastError);
 controls();
 if(s.busy&&!poll)poll=setInterval(async()=>{try{const n=await refreshStatus();if(!n.busy){clearInterval(poll);poll=null;if(!dirty)await refresh();else if(n.profiles?.[n.active]?.editing)scheduleSave();}}catch(e){clearInterval(poll);poll=null;say(e.message,true);}},3000);
 return s;
}
async function folders(){
 const list=$('jpFolders'),all=[],target=status?.active;
 for(let page=1;page<=100;page++){const r=await apiCall('folders',{target,page});all.push(...(r.items||[]));if(!r.has_more)break;}
 if(target!==status?.active)return;folderChoices=all;if(folder&&!all.some(f=>f.id===folder))folder='';
 if(treeTarget!==target){treeTarget=target;const saved=uiPreference('joplin.tree.'+target,[]);treeCollapsed=new Set(Array.isArray(saved)?saved:[]);}
 drawFolderTree();
}
async function selectFolder(id){if(!await discard())return false;clearNote();folder=id;filter=tag='';$('jpSearch').value='';notePage=1;drawFolderTree();await notes();return true;}
function drawFolderTree(){
 const list=$('jpFolders'),all=folderChoices,ordered=[...all].sort((a,b)=>(uiPreference('joplin.folderSort','ASC')==='DESC'?-1:1)*String(a.title).localeCompare(String(b.title),undefined,{numeric:true,sensitivity:'base'})),seen=new Set(),byParent=new Map();
 for(const f of ordered){const parent=f.parent_id||'';if(!byParent.has(parent))byParent.set(parent,[]);byParent.get(parent).push(f);}
 list.replaceChildren();
 const draw=(id,label,depth,children)=>{const row=el('div',undefined,'jpFolderRow'),active=!filter&&!tag&&folder===id;row.style.paddingLeft=Math.min(depth,15)*13+'px';row.classList.toggle('active',active);row.setAttribute('role','treeitem');row.setAttribute('aria-selected',String(active));row.setAttribute('aria-level',String(depth+1));
 const toggle=el('button',undefined,'jpTreeToggle');toggle.type='button';toggle.setAttribute('aria-label',treeCollapsed.has(id)?'展开':'折叠');if(children){toggle.innerHTML=jpIcon(treeCollapsed.has(id)?'chevron-right':'chevron-down');row.setAttribute('aria-expanded',String(!treeCollapsed.has(id)));toggle.onclick=()=>{if(treeCollapsed.has(id))treeCollapsed.delete(id);else treeCollapsed.add(id);uiRemember('joplin.tree.'+treeTarget,[...treeCollapsed]);drawFolderTree();};}else{toggle.disabled=true;toggle.style.visibility='hidden';}
 const b=button('',()=>selectFolder(id).catch(e=>say(e.message,true)),'jpFolder');b.innerHTML=jpIcon(id?'folder':'notebooks');b.append(el('span',label));b.title=label;row.append(toggle,b);list.append(row);if(id)bindFolderDrag(row,id);
 row.addEventListener('contextmenu',async e=>{e.preventDefault();const x=e.clientX,y=e.clientY;try{if(folder!==id||filter||tag){if(!await selectFolder(id))return;}showContext(x,y,id?['jpNew','jpFolderNew','jpFolderManage','jpImportMd','jpTemplates']:['jpFolderNew']);}catch(err){say(err.message,true);}});
 };
 draw('','全部笔记',0,false);
 function branch(f,depth,visible){if(seen.has(f.id))return;seen.add(f.id);const children=byParent.get(f.id)||[];if(visible)draw(f.id,f.title||'未命名',depth,children.length>0);for(const c of children)branch(c,depth+1,visible&&!treeCollapsed.has(f.id));}
 for(const f of byParent.get('')||[])branch(f,0,true);
 for(const f of ordered)if(!seen.has(f.id))branch(f,0,true);
 updateListHeading();
}
async function notes(){const n=++serial,query=filter||tag?'':$('jpSearch').value.trim(),[sort,dir]=$('jpSort').value.split(':'),result=await apiCall('notes',{folder,query,filter,tag,sort,dir,page:notePage});if(n!==serial)return;const list=$('jpNotes');list.replaceChildren();more=!!result.has_more;pageItems=result.items||[];
 const pins=new Set(status?.profiles?.[status.active]?.pins||[]);const visible=['trash','conflicts','recent'].includes(filter)?pageItems:[...pageItems].sort((a,b)=>Number(pins.has(b.id))-Number(pins.has(a.id)));for(const item of visible){const b=button('',()=>openNote(item.id),'jpNote');b.dataset.noteId=item.id;bindNoteDrag(b,item);b.classList.toggle('active',note?.id===item.id);b.addEventListener('contextmenu',async e=>{e.preventDefault();const x=e.clientX,y=e.clientY;try{if(note?.id!==item.id){await openNote(item.id);if(note?.id!==item.id)return;}showContext(x,y,['jpDuplicate','jpMove','jpFavorite','jpPin','jpCopyLink','jpProperties','jpHistory','jpExportMd','jpDelete','jpRestore','jpMerge']);}catch(err){say(err.message,true);}});b.append(el('strong',(pins.has(item.id)?'📌 ':'')+(item.encryption_applied?'🔒 ':item.is_todo?(item.todo_completed?'☑ ':'☐ '):'')+(item.title||'未命名')),el('small',item.updated_time?new Date(item.updated_time).toLocaleString():'','muted'));list.append(b);}
 if(!list.children.length)list.append(el('p','暂无笔记','muted'));$('jpPage').textContent='第 '+notePage+' 页';updateListHeading();controls();}
async function openNote(id,visit=true,record=true){if(!await discard())return;const n=++serial,r=await apiCall('note',{id,visit});if(n!==serial)return;if(resourceOwner!==status.active+':'+r.id)clearResourceCache();note={...r,profileTarget:status.active};dirty=false;title.value=r.title||'';body.value=r.encryption_applied?'该笔记尚未解密，请在 Joplin 处理主密钥。':r.body||'';$('jpTags').textContent=(r.tags||[]).map(t=>'#'+t.title).join(' · ');if(visit&&record){if(historyTarget!==status.active){noteHistory=[];historyIndex=-1;historyTarget=status.active;}if(noteHistory[historyIndex]!==id){noteHistory=noteHistory.slice(0,historyIndex+1);noteHistory.push(id);if(noteHistory.length>100)noteHistory.shift();historyIndex=noteHistory.length-1;}}if(visit)rememberTab(r);else if(openTabs.some(t=>t.id===r.id))rememberTab(r);renderTabs();for(const b of $('jpNotes').querySelectorAll('.jpNote'))b.classList.toggle('active',b.dataset.noteId===r.id);schedulePreview();controls();if(window.innerWidth<=900)$('jpEditor').scrollIntoView({block:'nearest'});}
async function refresh(){const s=await refreshStatus();if(s.busy||!s.profiles?.[s.active]?.verified){pageItems=[];$('jpFolders').replaceChildren();$('jpNotes').replaceChildren();if(!dirty)clearNote();return;}await folders();if(status?.bridgeVersion>=3)await loadTags();await notes();if(note&&!dirty&&!loading){const current=note;if(current.profileTarget===s.active){try{await openNote(current.id,false);}catch(e){clearNote();say('原笔记已无法读取：'+e.message,true);}}else clearNote();}}
async function configDialog(){
 const {d,body:content,footer}=editorModal('Joplin 配置','WebDAV 与 Joplin Server 使用独立缓存，不自动切换');
 const target=el('select'),url=el('input'),username=el('input'),password=el('input'),http=el('input');password.type='password';password.autocomplete='new-password';http.type='checkbox';
 for(const [value,label] of [['webdav','WebDAV（主要）'],['server','Joplin Server（备用）']]){const o=el('option',label);o.value=value;target.append(o);}target.value=status?.active||'webdav';
 function field(label,input){const wrap=el('label',undefined,'field');wrap.append(el('span',label),input);return wrap;}
 const group=el('select'),directory=el('input'),groupWrap=el('div');groupWrap.append(field('引用 WebDAV 连接组',group),field('Joplin 专用相对目录',directory));directory.placeholder='Joplin';const manual=el('option','手动配置');manual.value='';group.append(manual);
 function syncGroup(){const use=target.value==='webdav'&&!!group.value;groupWrap.hidden=target.value!=='webdav';url.readOnly=username.readOnly=use||!!status?.profiles?.[target.value];password.disabled=use;directory.disabled=!use;}
 group.onchange=syncGroup;
 function requestData(){return {target:target.value,url:url.value.trim(),username:username.value,password:password.value,allowHttp:http.checked,...(target.value==='webdav'&&group.value?{webdav_profile:group.value,directory:directory.value.trim()}:{})};}
 function fill(){const p=status?.profiles?.[target.value];url.value=p?.url||'';username.value=p?.username||'';password.value='';url.readOnly=username.readOnly=!!p;url.placeholder=target.value==='webdav'?'https://example.com/dav/Joplin':'https://joplin.example.com';syncGroup();}target.onchange=fill;fill();
 content.append(field('同步方式',target),groupWrap,field('完整同步地址（须与现有 Joplin 一致）',url),field('账号',username),field('密码（不会回显）',password),field('允许可信内网 HTTP',http),el('p','首次同步前请在现有 Joplin 导出 JEX。此模块不直接改写 WebDAV 文件；同步由官方 CLI 处理。端到端加密及共享笔记暂不开放编辑。','muted'));
 const btn=button('保存配置',async()=>{btn.disabled=true;try{await apiCall('configure',requestData());password.value='';d.close();folder='';filter=tag='';clearNote();await refresh();}finally{btn.disabled=false;}},'primary');footer.append(button('取消',()=>d.close()),button('检测连接',async()=>{try{const r=await apiCall('test_connection',requestData());await uiConfirm(r.message,{title:'连接检测',confirmText:'确定'});}catch(e){await uiConfirm(e.message,{title:'检测失败',confirmText:'确定'});}}),btn);
 try{const result=await apiCall('webdav_profiles');for(const item of result.items||[]){const opt=el('option',item.label+' · '+item.url);opt.value=item.id;group.append(opt);}}catch(e){say('读取连接组失败，仍可手动配置：'+e.message,true);}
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
  note={...note,...r};if(openTabs.some(t=>t.id===note.id))rememberTab(note);renderTabs();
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
 if(richSession||previewMode==='source'||previewMode==='code'||!note){preview.replaceChildren();return;}
 if(note.encryption_applied){preview.textContent='笔记尚未解密';return;}
 previewTimer=setTimeout(async()=>{try{
  const r=await apiCall('preview',{text:body.value});
  if(revision!==previewRevision||richSession||previewMode==='source'||previewMode==='code')return;
  const template=document.createElement('template');template.innerHTML=r.html;preview.replaceChildren(template.content);bindPreviewTasks(revision,body.value);decoratePreview(revision);
 }catch(e){if(revision===previewRevision)preview.textContent='预览失败：'+e.message;}},250);
}
function applyMode(){closeRichEditor();if(!['source','split','preview','code'].includes(previewMode))previewMode='split';modeSelect.value=previewMode;if(previewMode!=='code')destroyInlineEditor();body.hidden=previewMode==='preview';preview.hidden=previewMode==='source'||previewMode==='code';$('jpEditArea').classList.toggle('jpSplit',previewMode==='split');schedulePreview();controls();if(previewMode==='code'&&!$('joplinView').hidden)ensureInlineEditor();}
modeSelect.onchange=()=>{if(modeSelect.value==='rich'){modeSelect.value=richSession?'rich':previewMode;openRichEditor();return;}previewMode=modeSelect.value;uiRemember('joplin.previewMode',previewMode);applyMode();};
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
 if(inlineCM){const selected=inlineCM.getSelection()||fallback;inlineCM.replaceSelection(before+selected+after,'end');inlineCM.focus();return;}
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
 const select=el('select');for(const f of folderChoices.filter(f=>!f.encryption_applied&&!f.is_shared&&!f.share_id&&!f.deleted_time)){const o=el('option',f.title);o.value=f.id;select.append(o);}select.value=note.parent_id||'';content.append(select);
 footer.append(button('取消',()=>d.close()),button('移动',async()=>{if(select.value&&await mutate('move',{folder:select.value},selected)){d.close();await refresh();}},'primary'));
};
const attachmentMiB=()=>status?.profiles?.[status.active]?.attachmentMiB||5;
function asBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('无法读取附件'));reader.readAsDataURL(file);});}
function decodeFile(r){return Uint8Array.from(atob(r.data),c=>c.charCodeAt(0));}
async function attachFile(file){
 if(!file||!note||!editAllowed(note)||loading)return false;
 if(!file.size||file.size>attachmentMiB()*1024*1024){say('当前单个附件上限 '+attachmentMiB()+' MiB',true);return false;}
 const selected=note;
 if(status?.bridgeVersion<4){try{const data=await asBase64(file);return await mutate('attach',{name:file.name,data},selected);}catch(e){say(e.message,true);return false;}}
 if(dirty&&!await saveNote())return false;if(!note||note.id!==selected.id||note.profileTarget!==selected.profileTarget||loading||!editAllowed(note))return false;
 const current=note;loading=true;controls();title.readOnly=body.readOnly=true;
 try{const q=new URLSearchParams({target:current.profileTarget,id:current.id,updated_time:String(current.updated_time),name:file.name});const value=await uploadWithProgress(q,file);if(note!==current)return false;note={...note,...value};title.value=note.title||'';body.value=note.body||'';dirty=false;clearResourceCache();schedulePreview();say('附件已保存 · 等待同步');notes().catch(()=>{});return true;}catch(e){say(e.message,true);return false;}finally{loading=false;controls();}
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
   const download=button('下载',async()=>{if(status?.bridgeVersion>=4){const a=el('a');a.href=resourceUrl(selected,item.id,true);a.download=item.filename||item.title||'attachment';document.body.append(a);a.click();a.remove();return;}const r=await read(),url=URL.createObjectURL(new Blob([decodeFile(r)],{type:'application/octet-stream'}));const a=el('a');a.href=url;a.download=r.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);});
   row.append(label,el('small',item.size?Math.ceil(item.size/1024)+' KB':'','muted'));
   if(status?.bridgeVersion>=4&&previewMime(item.mime)){row.append(button('预览',()=>{const modal=editorModal('附件预览',item.filename||item.title||''),media=mediaElement({url:resourceUrl(selected,item.id),mime:item.mime,name:item.filename||item.title||'附件'});modal.body.append(media);modal.footer.append(button('关闭',()=>modal.d.close()));}));}else if(/^image\/(png|jpeg|gif|webp)$/.test(item.mime||'')){row.append(button('预览',async()=>{const r=await read();if(!/^image\/(png|jpeg|gif|webp)$/.test(r.mime))throw Error('不支持此图片类型');const url=URL.createObjectURL(new Blob([decodeFile(r)],{type:r.mime})),modal=editorModal('图片预览',r.name),img=el('img',undefined,'jpAttachmentImage');img.src=url;img.alt=r.name;modal.body.append(img);modal.footer.append(button('关闭',()=>modal.d.close()));modal.d.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});}));}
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
 tagChoices=all;sel.replaceChildren();const empty=el('option','全部标签');empty.value='';sel.append(empty);for(const item of all){const o=el('option',item.title||'未命名');o.value=item.id;sel.append(o);}if(tag&&!all.some(x=>x.id===tag))tag='';sel.value=tag;drawTagTree();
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
 for(const f of folderChoices.filter(f=>!f.encryption_applied&&!f.is_shared&&!f.share_id&&!f.deleted_time)){const o=el('option',f.title||'未命名');o.value=f.id;select.append(o);}if(value)select.value=value;return select;
}
$('jpFolderManage').onclick=()=>{
 const selected=folderChoices.find(x=>x.id===folder);if(!selected)return;
 const target=status.active,{d,body:content,footer}=editorModal('笔记本管理',selected.title||''),name=el('input'),parent=folderSelect(selected.parent_id||'',true);
 name.value=selected.title||'';content.append(el('p','笔记本名称','muted'),name,el('p','父笔记本（移动）','muted'),parent);
 function request(operation,values){return apiCall('folder_manage',{target,id:selected.id,updated_time:selected.updated_time,operation,...values});}
 footer.append(button('关闭',()=>d.close()),button('重命名',async()=>{await request('rename',{title:name.value});d.close();await refresh();}),button('移动',async()=>{await request('move',{parent:parent.value});d.close();await refresh();}));if(status?.bridgeVersion>=4)footer.append(button('删除空笔记本',async()=>{if(!await uiConfirm('仅允许删除没有笔记和子笔记本的空笔记本，确认？',{title:'移入回收站',confirmText:'确认',tone:'warning'}))return;await request('trash',{confirm:true});d.close();folder='';clearNote();await refresh();},'danger'));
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
 if(!await discard())return;const target=status.active,items=pageItems.filter(x=>!x.encryption_applied&&!x.is_locked&&!x.is_shared&&!x.share_id&&!x.is_conflict&&(!x.markup_language||x.markup_language===1)),trash=filter==='trash';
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
 for(const n of (status?.bridgeVersion>=4?[5,10,20,50,100]:[5,10,20])){const o=el('option',n+' MiB');o.value=n;select.append(o);}select.value=attachmentMiB();content.append(select,el('p','新版采用分块流式传输，最高 100 MiB；官方 Joplin 引擎、移动端或同步服务仍可能有其他大小限制。','muted'));
 footer.append(button('关闭',()=>d.close()),button('保存',async()=>{await apiCall('attachment_settings',{target,mib:Number(select.value)});d.close();await refreshStatus();},'primary'));
};
$('jpBackup').onclick=async()=>{
 const target=status.active,{d,body:content,footer}=editorModal('JEX 备份','由 Joplin 官方 CLI 导出笔记、笔记本、标签和资源；备份可能含明文，请妥善保存');
 const list=el('div'),info=el('p','','muted');content.append(info,list);
 let working=false;
 async function draw(){if(working||!d.open)return;working=true;try{const state=await apiCall('status');if(state.active!==target){info.textContent='目标已切换，请重新打开';return;}info.textContent=state.backupJob?.target===target?(state.backupJob.running?'正在导出备份…':state.backupJob.error||'最近备份已完成'):'保留上限 '+(state.profiles?.[target]?.backupKeep||10)+' 份；定时备份按设置轮换';start.disabled=!!state.busy||!state.profiles?.[target]?.verified;if(state.busy)return;
 const r=await apiCall('backup_list',{target});if(!d.open)return;list.replaceChildren();for(const item of r.items||[]){const row=el('div',undefined,'jpBackupRow'),a=el('a','下载');a.href='/api/joplin/backup-download?'+new URLSearchParams({target,name:item.name});a.download='joplin-'+target+'-'+item.name;row.append(el('strong',new Date(item.created).toLocaleString()),el('small',Math.ceil(item.size/1024)+' KB','muted'),a,button('删除',async()=>{if(!await uiConfirm('删除服务器上的这份备份文件？',{title:'删除备份',confirmText:'删除'}))return;await apiCall('backup_delete',{target,name:item.name,confirm:true});await draw();}));list.append(row);}if(!list.children.length)list.append(el('p','尚无备份','muted'));
 }catch(e){info.textContent=e.message;}finally{working=false;}}
 const start=button('创建 JEX 备份',async()=>{if(dirty&&!await saveNote())return;if(!await uiConfirm('创建包含笔记内容和附件的 JEX 备份？请保护备份文件。',{title:'创建备份',confirmText:'开始'}))return;await apiCall('backup',{target,confirm:true});await draw();await refreshStatus();},'primary');
 footer.append(button('关闭',()=>d.close()),start);const timer=setInterval(draw,4000);d.addEventListener('close',()=>clearInterval(timer),{once:true});await draw();
};
body.addEventListener('dragover',e=>{if(!body.readOnly&&e.dataTransfer?.types.includes('Files'))e.preventDefault();});
body.addEventListener('drop',async e=>{const files=[...(e.dataTransfer?.files||[])];if(!files.length||body.readOnly)return;e.preventDefault();for(const file of files)if(!await attachFile(file))break;});
function clearResourceCache(){for(const v of resourceCache.values())if(v.url?.startsWith('blob:'))URL.revokeObjectURL(v.url);resourceCache.clear();resourceOwner='';}
const previewMime=mime=>/^(?:image\/(?:png|jpeg|gif|webp)|audio\/(?:mpeg|ogg|wav|mp4|webm|flac|x-wav)|video\/(?:mp4|webm|ogg)|application\/pdf)$/.test(mime||'');
async function inlineResource(context,item){
 const owner=context.target+':'+context.id;
 if(resourceOwner!==owner){clearResourceCache();resourceOwner=owner;}
 const cached=resourceCache.get(item.id);if(cached)return cached;if(status?.bridgeVersion>=4){const value={url:resourceUrl(context,item.id),mime:previewMime(item.mime)?item.mime:'application/octet-stream',name:item.filename||item.title||'附件'};resourceCache.set(item.id,value);return value;}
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

function progressText(p){const labels={createRemote:'上传新增',updateRemote:'上传更新',deleteRemote:'远端删除',createLocal:'下载新增',updateLocal:'下载更新',deleteLocal:'本地删除'},values=Object.entries(labels).filter(([k])=>Number.isFinite(p?.[k])).map(([k,label])=>label+' '+p[k]);if(Number.isFinite(p?.fetchingTotal))values.push('下载 '+p.fetchingProcessed+'/'+p.fetchingTotal);return values.length?' · '+values.join(' · '):'…';}
function resourceUrl(context,id,download=false){return '/api/joplin/resource?'+new URLSearchParams({target:context.target,id:context.id,resource:id,...(download?{download:'1'}:{})});}
function options(values,current){const sel=el('select');for(const [v,l] of values){const o=el('option',l);o.value=v;sel.append(o);}sel.value=current;return sel;}
$('jpBackupPolicy').onclick=()=>{const p=status.profiles[status.active],target=status.active,{d,body:content,footer}=editorModal('定时备份策略','仅对当前同步目标生效，默认关闭'),days=options([0,1,3,7,30].map(n=>[n,n?'每 '+n+' 天':'关闭']),p.backupDays||0),keep=options([3,5,10,20].map(n=>[n,'保留 '+n+' 份']),p.backupKeep||10);content.append(days,keep,el('p','定时任务成功创建新备份后才清理超额旧备份；JEX 可能含明文，请妥善保存。','muted'));footer.append(button('取消',()=>d.close()),button('保存',async()=>{if(Number(days.value)&&!await uiConfirm('允许按保留数量自动删除最旧 JEX 文件，确认？',{title:'定时备份',confirmText:'确认',tone:'warning'}))return;await apiCall('backup_settings',{target,days:Number(days.value),keep:Number(keep.value),confirm:true});d.close();await refreshStatus();},'primary'));};
$('jpPins').onclick=()=>selectFilter(filter==='pins'?'':'pins').catch(e=>say(e.message,true));
$('jpPin').onclick=async()=>{try{if(!note)return;const id=note.id,target=note.profileTarget,p=status.profiles[target];await apiCall('pin',{target,id,enabled:!p.pins?.includes(id)});await refreshStatus();await notes();}catch(e){say(e.message,true);}};
$('jpTagsManage').onclick=()=>{const target=status.active,{d,body:content,footer}=editorModal('全局标签管理','变更将同步到官方客户端；受保护笔记的标签不可修改'),available=tagChoices.filter(x=>!x.encryption_applied),values=available.map(t=>[t.id,t.title||'未命名']),select=options(values,available[0]?.id),dest=options(values,available[1]?.id),name=el('input');function fill(){name.value=available.find(x=>x.id===select.value)?.title||'';}select.onchange=fill;fill();content.append(el('p','选择标签','muted'),select,el('p','重命名','muted'),name,el('p','合并到标签','muted'),dest);async function run(operation,values){const item=available.find(x=>x.id===select.value);if(!item)return;if(!await uiConfirm('确认全局'+({rename:'重命名',merge:'合并',delete:'删除'}[operation])+'标签 '+item.title+'？',{title:'标签管理',confirmText:'确认',tone:'warning'}))return;await apiCall('tag_manage',{target,id:item.id,updated_time:item.updated_time,operation,confirm:true,...values});d.close();await refresh();}footer.append(button('关闭',()=>d.close()),button('重命名',()=>run('rename',{title:name.value})),button('合并',()=>run('merge',{destination:dest.value})),button('删除',()=>run('delete',{}),'danger'));};
$('jpFolderTrash').onclick=async()=>{const target=status.active,{d,body:content,footer}=editorModal('已删除笔记本','仅支持空笔记本恢复；包含子笔记本或笔记时使用官方客户端');let all=[];try{for(let page=1;page<=100;page++){const r=await apiCall('folders_deleted',{target,page});all.push(...(r.items||[]).filter(x=>x.deleted_time&&!x.encryption_applied&&!x.is_shared&&!x.share_id));if(!r.has_more)break;}}catch(e){content.append(el('p',e.message));return;}const select=options(all.map(x=>[x.id,x.title||'未命名']),all[0]?.id),parent=folderSelect('',true);content.append(select,el('p','恢复到','muted'),parent);const restore=button('恢复',async()=>{const item=all.find(x=>x.id===select.value);if(!item)return;if(!await uiConfirm('恢复该空笔记本？',{title:'恢复',confirmText:'确认'}))return;await apiCall('folder_restore',{target,id:item.id,updated_time:item.updated_time,parent:parent.value,confirm:true});d.close();await refresh();},'primary');restore.disabled=!all.length;footer.append(button('关闭',()=>d.close()),restore);};
$('jpProperties').onclick=()=>{if(!note)return;const selected=note,{d,body:content,footer}=editorModal('笔记属性',note.title||''),author=el('input'),url=el('input');author.value=note.author||'';url.value=note.source_url||'';url.type='url';const editable=editAllowed(note);author.readOnly=url.readOnly=!editable;content.append(el('p','笔记 ID：'+note.id),el('p','创建：'+new Date(note.created_time||0).toLocaleString()),el('p','修改：'+new Date(note.updated_time||0).toLocaleString()),el('p','作者','muted'),author,el('p','来源 URL','muted'),url);footer.append(button('关闭',()=>d.close()));if(editable)footer.append(button('保存',async()=>{if(await mutate('note_properties',{author:author.value,source_url:url.value},selected))d.close();},'primary'));};
$('jpMerge').onclick=async()=>{if(!note?.is_conflict||note.encryption_applied||note.is_locked)return;const conflict=note,target=note.profileTarget,{d,body:content,footer}=editorModal('冲突笔记对比合并','原冲突笔记保留，不自动删除'),search=el('input'),select=el('select'),columns=el('div',undefined,'jpCompare'),left=el('textarea'),right=el('textarea'),merged=el('textarea'),mergedTitle=el('input'),info=el('p','','muted');left.readOnly=right.readOnly=true;left.value=conflict.body||'';search.placeholder='搜索目标笔记';columns.append(left,right);let chosen=null;async function pick(){chosen=null;right.value=merged.value=mergedTitle.value='';if(!select.value)return;const n=await apiCall('note',{target,id:select.value});chosen=n;right.value=merged.value=n.body||'';mergedTitle.value=n.title||'';info.textContent='左：冲突版本；右：目标版本。编辑下方合并结果。';}async function find(){const r=await apiCall('notes',{target,query:search.value.trim(),page:1,sort:'updated_time',dir:'DESC'});select.replaceChildren();for(const n of r.items||[]){if(n.id!==conflict.id&&!n.is_conflict&&!n.deleted_time&&!n.is_locked&&!n.encryption_applied&&!n.is_shared&&!n.share_id&&(!n.markup_language||n.markup_language===1)){const o=el('option',n.title);o.value=n.id;select.append(o);}}await pick();}select.onchange=()=>pick().catch(e=>{info.textContent=e.message;});content.append(search,button('搜索',()=>find()),select,info,columns,el('p','合并标题','muted'),mergedTitle,el('p','合并正文','muted'),merged,button('采用冲突版本正文',()=>{merged.value=left.value;}),button('采用目标版本正文',()=>{merged.value=right.value;}));footer.append(button('取消',()=>d.close()),button('保存合并结果',async()=>{if(!chosen||!await uiConfirm('写入目标笔记并保留原冲突笔记，确认？',{title:'合并冲突',confirmText:'保存',tone:'warning'}))return;await apiCall('conflict_merge',{target,id:chosen.id,updated_time:chosen.updated_time,conflict:conflict.id,conflict_time:conflict.updated_time,title:mergedTitle.value,body:merged.value,confirm:true});d.close();await refresh();say('已保存合并结果，冲突笔记保留');},'primary'));search.value=conflict.title?.replace(/^Conflicted\s*:\s*/i,'')||'';await find().catch(e=>{info.textContent=e.message;});};


function editorSnapshot(){return {id:note?.id,target:note?.profileTarget,updated:note?.updated_time,body:body.value,title:title.value};}
function applyEditorText(snapshot,value){
 if(!note||!editAllowed(note)||loading||status?.busy||snapshot.id!==note.id||snapshot.target!==note.profileTarget||snapshot.updated!==note.updated_time||body.value!==snapshot.body||title.value!==snapshot.title)throw Error('笔记已变更，请重新打开编辑器，避免覆盖');
 body.value=value;body.dispatchEvent(new Event('input',{bubbles:true}));
}
async function professionalEditor(){
 if(!note)return;const snapshot=editorSnapshot(),editable=editAllowed(note),{d,body:content,footer}=editorModal('专业 Markdown 编辑器','CodeMirror · 行号、语法高亮、撤销、代码折叠');
 const ta=el('textarea');ta.value=snapshot.body;ta.readOnly=!editable;const host=el('div',undefined,'jpCodeHost');host.append(ta);content.append(host);let cm=null;
 footer.append(button('关闭',()=>d.close()));if(editable)footer.append(button('应用到笔记',()=>{applyEditorText(snapshot,cm?cm.getValue():ta.value);d.close();},'primary'));
 d.addEventListener('close',()=>{if(cm)cm.toTextArea();},{once:true});
 try{await loadFileVendor();if(!d.open)return;cm=CodeMirror.fromTextArea(ta,{mode:'markdown',lineNumbers:true,lineWrapping:true,matchBrackets:true,foldGutter:true,gutters:['CodeMirror-linenumbers','CodeMirror-foldgutter'],readOnly:!editable});cm.refresh();}catch(e){say('专业编辑器加载失败，使用普通文本编辑：'+e.message,true);}
}
function parseTable(text){
 if(!text.trim())return {rows:[['列1','列2'],['','']],align:['---','---']};
 const lines=text.trim().split(/\r?\n/),split=line=>line.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());
 if(lines.length<2||lines.some(l=>!l.trim().startsWith('|')||/\\\||\x60/.test(l)))throw Error('选区不是简单 Markdown 表格，请在源码中编辑');
 const align=split(lines[1]),rows=[split(lines[0]),...lines.slice(2).map(split)];
 if(!align.every(x=>/^:?-{3,}:?$/.test(x))||!rows[0].length||align.length!==rows[0].length||rows.some(x=>x.length!==rows[0].length)||rows.length>50||rows[0].length>12)throw Error('表格结构或大小不支持');
 return {rows,align};
}
function renderTable(rows,align){const line=row=>'| '+row.map(v=>v.replace(/\r?\n/g,' ').replace(/\|/g,'\\|')).join(' | ')+' |';return [line(rows[0]),line(align),...rows.slice(1).map(line)].join('\n');}
$('jpTable').onclick=()=>{
 try{if(!note||!editAllowed(note))return;const snap=editorSnapshot(),a=body.selectionStart,b=body.selectionEnd,{rows,align}=parseTable(body.value.slice(a,b));
 const {d,body:content,footer}=editorModal('可视化表格编辑','选中简单 Markdown 表格后可编辑，或插入新表格；复杂语法请用源码编辑');
 const grid=el('div',undefined,'jpTableGrid');
 function render(){grid.replaceChildren();const table=el('table');rows.forEach((row,i)=>{const tr=el('tr');row.forEach((value,j)=>{const td=el('td'),input=el('input');input.value=value;input.placeholder=i===0?'表头':'内容';input.oninput=()=>{rows[i][j]=input.value;};td.append(input);tr.append(td);});table.append(tr);});grid.append(table);}
 const bar=el('div',undefined,'jpRichTools');bar.append(button('加行',()=>{if(rows.length<50){rows.push(rows[0].map(()=>''));render();}}),button('减行',()=>{if(rows.length>1){rows.pop();render();}}),button('加列',()=>{if(rows[0].length<12){rows.forEach(x=>x.push(''));align.push('---');render();}}),button('减列',()=>{if(rows[0].length>1){rows.forEach(x=>x.pop());align.pop();render();}}));content.append(bar,grid);render();
 footer.append(button('取消',()=>d.close()),button('应用',()=>{applyEditorText(snap,snap.body.slice(0,a)+'\n'+renderTable(rows,align)+'\n'+snap.body.slice(b));d.close();},'primary'));
 }catch(e){say(e.message,true);}
};
function richMarkdown(root){
 function walk(node){
  if(node.nodeType===3)return node.nodeValue.replace(/([\\\x60*_[\]<>#])/g,'\\$1');
  if(node.nodeType!==1)return '';
  const tag=node.tagName,content=[...node.childNodes].map(walk).join('');
  if(tag==='BR')return '\n';
  if(tag==='B'||tag==='STRONG')return '**'+content+'**';
  if(tag==='I'||tag==='EM')return '*'+content+'*';
  if(tag==='S'||tag==='STRIKE'||tag==='DEL')return '~~'+content+'~~';
  if(/^H[1-6]$/.test(tag))return '\n\n'+'#'.repeat(Number(tag[1]))+' '+content.trim()+'\n\n';
  if(tag==='UL'||tag==='OL')return '\n'+[...node.children].map((child,i)=>(tag==='UL'?'- ':String(i+1)+'. ')+[...child.childNodes].map(walk).join('').trim().replace(/\n/g,'\n  ')).join('\n')+'\n';
  if(tag==='BLOCKQUOTE')return '\n'+content.trim().split('\n').map(x=>'> '+x).join('\n')+'\n';
  if(tag==='DIV'||tag==='P')return '\n\n'+content+'\n\n';
  if(tag==='SPAN'||tag==='LI')return content;
  throw Error('包含不支持的富文本元素：'+tag);
 }
 return [...root.childNodes].map(walk).join('').replace(/\n{3,}/g,'\n\n').trim();
}
function closeRichEditor(){
 richRequest++;if(!richSession)return;
 richSession=null;$('jpRichHost').replaceChildren();$('jpRichHost').hidden=true;$('joplinView').classList.remove('jpRichActive');modeSelect.value=previewMode;
}
function syncRichEditor(){
 const r=richSession;if(!r)return;
 if(note?.id!==r.id||note?.profileTarget!==r.target||body.value!==r.source){closeRichEditor();if(previewMode==='code')ensureInlineEditor();return;}
 const editable=editAllowed(note)&&!body.readOnly&&!loading&&!status?.busy;
 r.area.contentEditable=String(editable);for(const b of r.bar.querySelectorAll('button'))b.disabled=!editable;
 $('jpTable').disabled=true;$('jpRich').disabled=false;modeSelect.value='rich';
}
function commitRich(){
 const r=richSession;if(!r)return;
 try{
  if(!editAllowed(note)||body.readOnly||loading||status?.busy||note?.id!==r.id||note?.profileTarget!==r.target||body.value!==r.source)throw Error('当前笔记或同步状态已改变');
  const supported=new Set(['P','DIV','SPAN','BR','STRONG','B','EM','I','S','DEL','STRIKE','H1','H2','H3','H4','H5','H6','UL','OL','LI','BLOCKQUOTE']);
  if([...r.area.querySelectorAll('*')].some(n=>!supported.has(n.tagName)||n.hasAttribute('style')))throw Error('暂不支持该富文本格式，请使用 Markdown');
  const value=richMarkdown(r.area);
  if(new TextEncoder().encode(value).length>400000)throw Error('笔记内容过长');
  r.html=r.area.innerHTML;if(value===r.canonical)return;r.canonical=value;r.source=value;body.value=value;body.dispatchEvent(new Event('input',{bubbles:true}));
 }catch(e){r.area.innerHTML=r.html;say(e.message,true);}
}
function richCommand(command,value=null){
 const r=richSession;if(!r||r.area.contentEditable!=='true')return;
 r.area.focus();document.execCommand('styleWithCSS',false,false);document.execCommand(command,false,value);commitRich();
}
async function openRichEditor(){
 if(richSession)return;
 try{
  if(!note||!editAllowed(note)||loading||status?.busy)return;
  const request=++richRequest,snapshot=editorSnapshot(),res=await apiCall('preview',{text:snapshot.body}),template=document.createElement('template');template.innerHTML=res.html;
  if(request!==richRequest||!note||note.id!==snapshot.id||note.profileTarget!==snapshot.target||note.updated_time!==snapshot.updated||body.value!==snapshot.body||!editAllowed(note)||loading||status?.busy)return;
  const allowed=new Set(['P','DIV','SPAN','BR','STRONG','B','EM','I','S','DEL','STRIKE','H1','H2','H3','H4','H5','H6','UL','OL','LI','BLOCKQUOTE']);
  if([...template.content.querySelectorAll('*')].some(n=>!allowed.has(n.tagName)||n.classList.contains('md-image-placeholder')||n.hasAttribute('data-jp-ref'))||/\x60|\!\[|\[[^\]]+\]\(|^\s*\|/m.test(snapshot.body))throw Error('此笔记含链接、附件、代码或复杂格式，请使用 Markdown 编辑，防止格式丢失');
  const area=el('div',undefined,'jpInlineRichBody');area.append(template.content.cloneNode(true));const canonical=richMarkdown(area),normalize=t=>t.trim().replace(/\r\n/g,'\n').replace(/\n{3,}/g,'\n\n');
  if(normalize(canonical)!==normalize(snapshot.body))throw Error('原始 Markdown 无法无损转换，请使用源码编辑');
  if(previewMode==='code'){previewMode='source';uiRemember('joplin.previewMode','source');applyMode();}
  const bar=el('div',undefined,'jpInlineRichBar'),host=$('jpRichHost');
  richSession={id:snapshot.id,target:snapshot.target,area,bar,source:snapshot.body,canonical,html:area.innerHTML};
  area.contentEditable='true';area.spellcheck=uiPreference('joplin.spellcheck',true)!==false;area.setAttribute('role','textbox');area.setAttribute('aria-label','富文本正文');area.setAttribute('aria-multiline','true');
  for(const [label,command,value] of [['B','bold'],['I','italic'],['S','strikeThrough'],['标题','formatBlock','h2'],['正文','formatBlock','p'],['无序列表','insertUnorderedList'],['有序列表','insertOrderedList'],['引用','formatBlock','blockquote']]){const b=button(label,()=>richCommand(command,value||null));b.title=label;b.onmousedown=e=>e.preventDefault();bar.append(b);}
  area.addEventListener('input',commitRich);area.addEventListener('paste',e=>{e.preventDefault();richCommand('insertText',e.clipboardData?.getData('text/plain')||'');});area.addEventListener('drop',e=>e.preventDefault());
  host.replaceChildren(bar,area);host.hidden=false;$('joplinView').classList.add('jpRichActive');modeSelect.value='rich';schedulePreview();controls();area.focus();
 }catch(e){say(e.message,true);}
}
$('jpRich').onclick=()=>{if(richSession){closeRichEditor();applyMode();}else openRichEditor();};
$('jpOutline').onclick=async()=>{
 try{if(!note)return;const snap=editorSnapshot(),r=await apiCall('preview',{text:snap.body}),template=document.createElement('template');template.innerHTML=r.html;
 const {d,body:content,footer}=editorModal('笔记目录',title.value||''),list=el('div',undefined,'jpOutlineList');const headings=[...template.content.querySelectorAll('h1,h2,h3,h4,h5,h6')];for(const h of headings){const line=Number(h.dataset.mdLine),b=button(h.textContent,()=>{d.close();if(note?.id!==snap.id||note?.profileTarget!==snap.target)return;if(!body.hidden&&Number.isInteger(line)){const pos=body.value.split('\n').slice(0,line).join('\n').length+(line?1:0);body.focus();body.setSelectionRange(pos,pos);}const target=[...preview.querySelectorAll('h1,h2,h3,h4,h5,h6')].find(x=>x.dataset.mdLine===h.dataset.mdLine);target?.scrollIntoView({block:'start'});});b.style.paddingLeft=(8+(Number(h.tagName[1])-1)*12)+'px';list.append(b);}if(!headings.length)list.append(el('p','暂无标题','muted'));content.append(list);footer.append(button('关闭',()=>d.close()));
 }catch(e){say(e.message,true);}
};
$('jpPrint').onclick=async()=>{
 if(!note)return;const snapshot=editorSnapshot(),w=window.open('','_blank');if(!w){say('浏览器拦截了打印窗口，请允许弹出窗口',true);return;}
 w.opener=null;const doc=w.document;doc.title=snapshot.title||'笔记';const h=doc.createElement('h1');h.textContent=snapshot.title||'';doc.body.append(h);
 try{const r=await apiCall('preview',{text:snapshot.body}),template=document.createElement('template');template.innerHTML=r.html;doc.body.append(doc.importNode(template.content,true));const style=doc.createElement('style');style.textContent='body{font:15px/1.65 system-ui,sans-serif;margin:32px;color:#111}pre{white-space:pre-wrap;background:#eee;padding:10px}table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:5px}img{max-width:100%}';doc.head.append(style);
 const b=doc.createElement('button');b.textContent='打印 / 保存为 PDF';b.onclick=()=>{b.hidden=true;w.print();b.hidden=false;};doc.body.prepend(b);}catch(e){doc.body.append(doc.createTextNode('预览失败：'+e.message));}
};
document.addEventListener('keydown',e=>{if($('joplinView').hidden||!note||!(e.ctrlKey||e.metaKey))return;if(e.key.toLowerCase()==='s'&&!document.querySelector('dialog[open]')){e.preventDefault();saveNote();}else if(e.key.toLowerCase()==='b'&&document.activeElement===body&&!body.readOnly){e.preventDefault();insertMd('**','**','粗体');}else if(e.key.toLowerCase()==='i'&&document.activeElement===body&&!body.readOnly){e.preventDefault();insertMd('*','*','斜体');}});


function uploadWithProgress(query,file){
 return new Promise((resolve,reject)=>{const x=new XMLHttpRequest();x.open('POST','/api/joplin/upload?'+query);x.setRequestHeader('X-Sync-Console','1');x.setRequestHeader('Content-Type','application/octet-stream');x.timeout=600000;x.upload.onprogress=e=>{if(e.lengthComputable)say('上传附件 '+Math.floor(e.loaded/e.total*100)+'%'+(e.loaded===e.total?' · 正在写入 Joplin':''));};x.onerror=()=>reject(Error('附件上传连接失败'));x.ontimeout=()=>reject(Error('附件上传超时，请刷新笔记确认结果'));x.onabort=()=>reject(Error('上传已中断'));x.onload=()=>{if(x.status===401){location.replace('/login');reject(Error('登录已失效'));return;}try{const r=JSON.parse(x.responseText);if(x.status<200||x.status>=300)throw Error(r.error||'上传失败');resolve(r);}catch(e){reject(e);}};x.send(file);});
}
function toggleTask(text,line){
 const rows=text.split('\n');if(!Number.isInteger(line)||line<0||line>=rows.length)throw Error('待办位置已改变');
 const pattern=/^((?: {0,3})(?:[-+*]|\d+[.)])[ \t]+\[)([ xX])(\](?:[ \t]|$))/;
 if(!pattern.test(rows[line]))throw Error('待办位置已改变');
 rows[line]=rows[line].replace(pattern,(_,a,mark,b)=>a+(mark===' '?'x':' ')+b);return rows.join('\n');
}
function bindPreviewTasks(revision,source){
 for(const li of preview.querySelectorAll('li[data-jp-task]')){
  const line=Number(li.dataset.jpTask),raw=source.split('\n')[line]||'',checked=/^ {0,3}(?:[-+*]|\d+[.)])[ \t]+\[[xX]\]/.test(raw),original=li.querySelector(':scope > input[type=checkbox], :scope > p > input[type=checkbox]');
  const input=original||el('input');input.type='checkbox';input.checked=checked;input.disabled=!editAllowed(note)||loading||status?.busy;input.classList.add('jpTaskToggle');if(!original)li.prepend(input);
  input.addEventListener('change',()=>{try{if(previewRevision!==revision||body.value!==source||!editAllowed(note)||loading||status?.busy)throw Error('笔记已变更，请重新预览');body.value=toggleTask(body.value,line);body.dispatchEvent(new Event('input',{bubbles:true}));}catch(e){input.checked=checked;say(e.message,true);}});
 }
}
function literalMatches(text,query,caseSensitive){
 if(!query)return [];const escaped=query.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&'),r=new RegExp(escaped,caseSensitive?'g':'gi');return [...text.matchAll(r)].map(m=>({start:m.index,end:m.index+m[0].length}));
}
$('jpFind').onclick=()=>{
 if(!note)return;const snapshot=editorSnapshot(),{d,body:content,footer}=editorModal('查找替换','仅处理当前笔记正文，按字面文本匹配'),find=el('input'),replace=el('input'),check=el('input'),label=el('label'),info=el('p','','jpFindStatus');check.type='checkbox';label.append(check,el('span','区分大小写'));find.placeholder='查找内容';replace.placeholder='替换内容（可留空）';find.value=body.value.slice(body.selectionStart,body.selectionEnd).slice(0,500);
 const source=el('textarea');source.value=snapshot.body;source.className='jpTemplateBody';source.readOnly=true;let index=-1;
 function matches(){return literalMatches(source.value,find.value,check.checked);}
 function next(){const all=matches();if(!all.length){info.textContent='未找到匹配';return;}index=(index+1)%all.length;source.focus();source.setSelectionRange(all[index].start,all[index].end);info.textContent=(index+1)+' / '+all.length;}
 function doReplace(all){if(!editAllowed(note))return;const found=matches();if(!found.length)return;if(!all&&index<0){next();return;}const targets=all?found:[found[Math.min(index,found.length-1)]];const old=source.value,parts=[];let pos=0;for(const m of targets){parts.push(old.slice(pos,m.start),replace.value);pos=m.end;}parts.push(old.slice(pos));source.value=parts.join('');index=-1;info.textContent='已替换 '+targets.length+' 处，应用后写入笔记';}
 find.oninput=()=>{index=-1;info.textContent=matches().length+' 处匹配';};check.onchange=find.oninput;
 content.append(find,replace,label,info,source);footer.append(button('关闭',()=>d.close()),button('查找下一处',next));if(editAllowed(note))footer.append(button('替换当前',()=>doReplace(false)),button('全部替换',()=>doReplace(true)),button('应用',()=>{applyEditorText(snapshot,source.value);d.close();},'primary'));find.oninput();
};
$('jpStats').onclick=()=>{const {d,body:content,footer}=editorModal('笔记统计',title.value||''),value=body.value;content.append(el('p','字符数：'+[...value].length),el('p','非空白字符：'+[...value.replace(/\s/g,'')].length),el('p','行数：'+(value?value.split('\n').length:0)),el('p','UTF-8 字节数：'+new TextEncoder().encode(value).length));footer.append(button('关闭',()=>d.close()));};
function fontApply(){const value=uiPreference('joplin.font','normal');$('jpEditor').classList.toggle('jpFontLarge',value==='large');$('jpEditor').classList.toggle('jpFontSmall',value==='small');}
$('jpFont').onclick=()=>{const {d,body:content,footer}=editorModal('编辑器字号','当前浏览器偏好'),sel=options([['small','小'],['normal','标准'],['large','大']],uiPreference('joplin.font','normal'));content.append(sel);footer.append(button('取消',()=>d.close()),button('应用',()=>{uiRemember('joplin.font',sel.value);fontApply();d.close();},'primary'));};
$('jpFocus').onclick=()=>{const on=$('joplinView').classList.toggle('jpFocusMode');$('jpFocus').textContent=on?'退出全屏编辑':'全屏编辑';};
fontApply();
$('jpRecent').onclick=()=>selectFilter(filter==='recent'?'':'recent').catch(e=>say(e.message,true));
$('jpHealth').onclick=async()=>{try{const r=await apiCall('health'),{d,body:content,footer}=editorModal('Joplin 数据统计','当前服务器缓存统计，不代表远端实时数量');const labels={notes:'正常笔记',folders:'笔记本',trash:'回收站笔记',conflicts:'冲突笔记',encrypted:'尚未解密笔记',resources:'附件资源'};for(const [key,label] of Object.entries(labels))content.append(el('p',label+'：'+(r.counts?.[key]??'未知')));content.append(el('p','最近同步：'+(r.lastSync?new Date(r.lastSync).toLocaleString():'尚未同步')),el('p',r.pending?'有待同步修改':'未标记待同步修改','muted'));footer.append(button('关闭',()=>d.close()));}catch(e){say(e.message,true);}};
$('jpAdvancedSearch').onclick=()=>{const {d,body:content,footer}=editorModal('高级搜索','使用官方 Joplin 搜索语法'),text=el('input'),tags=el('input'),kind=options([['','全部'],['0','普通笔记'],['1','待办事项']],'');text.placeholder='关键词（支持引号短语）';tags.placeholder='标签名称（单个）';content.append(el('p','关键词','muted'),text,el('p','标签','muted'),tags,el('p','类型','muted'),kind,el('p','也可直接输入 Joplin 搜索语法，例如 title:部署、tag:docker、iscompleted:0。','muted'));footer.append(button('取消',()=>d.close()),button('搜索',async()=>{if(!await discard())return;const q=[text.value.trim(),tags.value.trim()?'tag:"'+tags.value.trim().replace(/["\\]/g,'')+'"':'',kind.value!==''?'type:'+(kind.value==='1'?'todo':'note'):''].filter(Boolean).join(' ');clearNote();folder=filter=tag='';notePage=1;$('jpSearch').value=q;d.close();await folders();await notes();},'primary'));};
$('jpTemplates').onclick=async()=>{try{const target=status.active,selectedFolder=folder,{d,body:content,footer}=editorModal('笔记模板','模板保存在 IP Sync 当前目标的独立配置，不同步为官方笔记'),select=el('select'),name=el('input'),text=el('textarea'),info=el('p','','muted');text.className='jpTemplateBody';name.placeholder='模板名称';let items=[];
 const builtin=[{key:'',title:'服务器维护',body:'## 维护目标\n\n## 操作步骤\n\n- [ ] 检查状态\n- [ ] 备份配置\n- [ ] 验证结果\n\n## 维护记录\n'},{key:'',title:'开发记录',body:'## 需求\n\n## 实现方案\n\n## 测试结果\n\n## 待办\n- [ ] \n'},{key:'',title:'日常记录',body:'## 今日事项\n\n## 记录\n\n## 待办\n- [ ] \n'}];
 let key=null;function fill(){const item=items[Number(select.value)];key=item?.key||null;name.value=item?.title||'';text.value=item?.body||'';}
 async function draw(){const r=await apiCall('templates',{target});items=[{key:'',title:'',body:''},...builtin,...(r.items||[])];select.replaceChildren();items.forEach((x,i)=>{const o=el('option',x.title||'新建模板');o.value=i;select.append(o);});fill();}
 select.onchange=fill;content.append(select,name,text,info);
 footer.append(button('关闭',()=>d.close()),button('另存为自定义模板',async()=>{await apiCall('template_save',{target,title:name.value,body:text.value});await draw();info.textContent='模板已保存';}),button('更新模板',async()=>{if(!key){info.textContent='内置模板不能覆盖，请另存';return;}await apiCall('template_save',{target,key,title:name.value,body:text.value});await draw();info.textContent='模板已更新';}),button('删除自定义模板',async()=>{if(!key||!await uiConfirm('删除该自定义模板？',{title:'删除模板',confirmText:'删除'}))return;await apiCall('template_delete',{target,key,confirm:true});await draw();}));
 if(selectedFolder&&status.profiles?.[target]?.editing)footer.append(button('创建笔记',async()=>{if(status.active!==target||!await discard())return;const t=await uiPrompt('新笔记标题',name.value,{title:'从模板创建'});if(t===null||!t.trim())return;const n=await apiCall('create',{target,folder:selectedFolder,title:t,body:text.value});d.close();clearNote();await notes();await openNote(n.id);},'primary'));else info.textContent='选择笔记本并启用编辑后，可从模板创建笔记';await draw();}catch(e){say(e.message,true);}};


function jpIcon(name){
 const paths={'folder':'<path d="M3 6h7l2 3h9v10H3z"/>','notebooks':'<rect x="5" y="3" width="15" height="18" rx="2"/><path d="M9 3v18M3 7h4M3 12h4M3 17h4"/>','chevron-right':'<path d="m9 5 7 7-7 7"/>','chevron-down':'<path d="m5 9 7 7 7-7"/>','new':'<path d="M13 3H5v18h14V9zM13 3v6h6M9 14h6m-3-3v6"/>','folder-plus':'<path d="M3 6h7l2 3h9v11H3zM9 15h6m-3-3v6"/>','tree':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>','list':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M12 9h6m-6 4h6"/>','search':'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>','layout':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>','menu':'<path d="M4 6h16M4 12h16M4 18h16"/>','more':'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>','bold':'<path d="M7 4h6a4 4 0 0 1 0 8H7zm0 8h7a4 4 0 0 1 0 8H7z"/>','italic':'<path d="M10 4h9M5 20h9M14 4 10 20"/>','heading':'<path d="M5 5v14M16 5v14M5 12h11"/>','check':'<rect x="4" y="4" width="16" height="16" rx="2"/><path d="m8 12 3 3 5-6"/>','code':'<path d="m8 6-6 6 6 6m8-12 6 6-6 6M14 4l-4 16"/>','link':'<path d="M10 14 14 10m-5 7-2 2a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0m0 8a4 4 0 0 0 6 0l5-5a4 4 0 0 0-6-6l-2 2"/>','table':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M10 4v16"/>','quote':'<path d="M5 7h5v6H5zm0 6v4m9-10h5v6h-5zm0 6v4"/>','list-md':'<path d="M8 6h12M8 12h12M8 18h12M4 6h.1M4 12h.1M4 18h.1"/>','attach':'<path d="m8 13 7-7a3 3 0 0 1 4 4l-9 9a5 5 0 0 1-7-7l9-9"/>','star':'<path d="m12 3 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z"/>','pin':'<path d="m9 3 6 0-1 7 4 4v2H6v-2l4-4zm3 13v6"/>','history':'<path d="M3 12a9 9 0 1 1 3 7M3 5v7h7M12 7v5l3 2"/>','trash':'<path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>','warning':'<path d="m12 3 10 18H2zM12 9v5m0 3h.01"/>'};
 return '<svg viewBox="0 0 24 24" aria-hidden="true">'+(paths[name]||paths.more)+'</svg>';
}
function iconButton(id,icon,label,keep=false){const b=$(id);if(!b)return;b.title=label;b.setAttribute('aria-label',label);b.innerHTML=jpIcon(icon)+(keep?'<span>'+label+'</span>':'');}
function updateListHeading(){const labels={trash:'回收站',conflicts:'冲突笔记',favorites:'收藏',pins:'置顶',recent:'最近访问'};const heading=labels[filter]||(tag?tagChoices.find(t=>t.id===tag)?.title:folderChoices.find(f=>f.id===folder)?.title)||'全部笔记';$('jpListHeading').textContent=$('jpSearch').value.trim()&&!filter&&!tag?'搜索结果':heading;}
function syncInlineEditor(){
 if(!inlineCM||inlineUpdating)return;
 inlineUpdating=true;
 try{const readOnly=!!body.readOnly;if(inlineCM.getOption('readOnly')!==readOnly)inlineCM.setOption('readOnly',readOnly);if(inlineCM.getValue()!==body.value)inlineCM.setValue(body.value);}finally{inlineUpdating=false;}
}
function destroyInlineEditor(){
 if(!inlineCM)return;const value=body.value;inlineUpdating=true;
 try{inlineCM.toTextArea();body.value=value;}finally{inlineCM=null;inlineUpdating=false;$('jpEditArea').classList.remove('jpCodeMode');}
}
async function ensureInlineEditor(){
 if(inlineCM||inlineLoading||previewMode!=='code')return;inlineLoading=true;
 try{await loadFileVendor();if(previewMode!=='code'||$('joplinView').hidden)return;
  inlineCM=CodeMirror.fromTextArea(body,{mode:'markdown',lineNumbers:uiPreference('joplin.lineNumbers',true)!==false,lineWrapping:uiPreference('joplin.wrap',true)!==false,indentUnit:Number(uiPreference('joplin.tabSize',4))||4,tabSize:Number(uiPreference('joplin.tabSize',4))||4,matchBrackets:true,readOnly:body.readOnly});
  $('jpEditArea').classList.add('jpCodeMode');
  inlineCM.on('change',cm=>{if(inlineUpdating)return;body.value=cm.getValue();body.dispatchEvent(new Event('input',{bubbles:true}));});
  inlineCM.on('cursorActivity',cm=>{const a=cm.indexFromPos(cm.getCursor('from')),b=cm.indexFromPos(cm.getCursor('to'));body.setSelectionRange(a,b);});
  inlineCM.setOption('extraKeys',{'Ctrl-S':()=>saveNote(),'Cmd-S':()=>saveNote()});inlineCM.refresh();
 }catch(e){destroyInlineEditor();previewMode='source';uiRemember('joplin.previewMode',previewMode);applyMode();say('专业编辑器加载失败，已切换源码编辑：'+e.message,true);}finally{inlineLoading=false;}
}
function updateDesktopControls(){
 const map={jpQuickNew:'jpNew',jpQuickFolder:'jpFolderNew',jpQuickSearch:'jpAdvancedSearch',jpQuickManage:'jpFolderManage',jpQuickBatch:'jpBatch'};for(const [a,b] of Object.entries(map))$(a).disabled=$(b).disabled;
 const p=status?.profiles?.[status.active];$('jpQuickTodo').disabled=$('jpNew').disabled;drawTagSelection();updateCommandStates();$('jpEditorState').textContent=note?(loading?'正在保存…':dirty?'未保存':editAllowed(note)?(autoSave?'自动保存已开启':'手动保存'):'只读'):'未选择笔记';
 updateListHeading();
}
function rememberTab(n){const existing=openTabs.find(t=>t.id===n.id);if(existing)existing.title=n.title||'未命名';else{if(openTabs.length>=12)openTabs.shift();openTabs.push({id:n.id,title:n.title||'未命名'});}}
function renderTabs(){const bar=$('jpOpenTabs');bar.replaceChildren();bar.hidden=!openTabs.length;for(const t of openTabs){const tab=el('div',undefined,'jpTab');tab.classList.toggle('active',note?.id===t.id);const b=button(t.title,()=>openNote(t.id).catch(e=>say(e.message,true)));b.title=t.title;const close=button('×',async()=>{if(note?.id===t.id){if(!await discard())return;clearNote();}openTabs=openTabs.filter(x=>x.id!==t.id);renderTabs();});close.title='关闭标签';close.setAttribute('aria-label','关闭 '+t.title);tab.append(b,close);bar.append(tab);}}
let contextMenu=null;
function closeContext(){contextMenu?.remove();contextMenu=null;}
function showContext(x,y,ids){closeContext();const menu=el('div',undefined,'jpContextMenu');menu.setAttribute('role','menu');for(const id of ids){const source=$(id);if(!source||source.hidden)continue;const b=button(source.textContent,()=>{closeContext();if(!source.disabled)source.click();});b.disabled=source.disabled;menu.append(b);}if(!menu.children.length)return;document.body.append(menu);contextMenu=menu;menu.style.left=Math.max(4,Math.min(x,window.innerWidth-menu.offsetWidth-5))+'px';menu.style.top=Math.max(4,Math.min(y,window.innerHeight-menu.offsetHeight-5))+'px';}
function initWorkspace(){
 const view=$('joplinView'),menus=[...view.querySelectorAll('.jpMenu')];
 for(const m of menus){m.addEventListener('toggle',()=>{if(m.open)for(const other of menus)if(other!==m)other.open=false;});m.querySelector('.jpMenuPop').addEventListener('click',e=>{if(e.target.closest('button'))m.open=false;});}
 document.addEventListener('pointerdown',e=>{for(const m of menus)if(!m.contains(e.target))m.open=false;if(contextMenu&&!contextMenu.contains(e.target))closeContext();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'){closeContext();for(const m of menus)m.open=false;}});
 for(const [a,b] of Object.entries({jpQuickNew:'jpNew',jpQuickFolder:'jpFolderNew',jpQuickSearch:'jpAdvancedSearch',jpQuickManage:'jpFolderManage',jpQuickBatch:'jpBatch'}))$(a).onclick=()=>$(b).click();
 for(const [id,icon,label,keep] of [['jpAppNav','menu','IP Sync',true],['jpQuickNew','new','新建笔记',true],['jpQuickFolder','folder-plus','新建笔记本'],['jpToggleTree','tree','显示/隐藏笔记本栏'],['jpToggleList','list','显示/隐藏笔记列表'],['jpQuickSearch','search','高级搜索'],['jpQuickMode','layout','切换编辑布局'],['jpQuickManage','more','笔记本管理'],['jpQuickBatch','more','批量管理'],['jpAttachments','attach','附件'],['jpFavorites','star','收藏',true],['jpPins','pin','置顶',true],['jpRecent','history','最近访问',true],['jpTrash','trash','回收站',true],['jpConflicts','warning','冲突笔记',true]])iconButton(id,icon,label,keep);
 for(const b of $('jpFormat').querySelectorAll('[data-jp-insert]')){const label=b.textContent;b.title=label;b.setAttribute('aria-label',label);b.innerHTML=jpIcon(b.dataset.jpInsert==='list'?'list-md':b.dataset.jpInsert);}
 $('jpAppNav').onclick=()=>{if(innerWidth<=900){document.getElementById('navOpen')?.click();return;}document.body.classList.toggle('jpShowAppNav');};
 $('jpQuickMode').onclick=()=>{if(richSession){closeRichEditor();applyMode();return;}const modes=['source','split','preview','code'];previewMode=modes[(modes.indexOf(previewMode)+1)%modes.length];uiRemember('joplin.previewMode',previewMode);applyMode();};
 for(const [id,cls,key] of [['jpToggleTree','jpTreeHidden','treeHidden'],['jpToggleList','jpListHidden','listHidden']]){const apply=on=>{view.classList.toggle(cls,on);$(id).setAttribute('aria-pressed',String(!on));};apply(uiPreference('joplin.'+key,false)===true);$(id).onclick=()=>{const on=!view.classList.contains(cls);apply(on);uiRemember('joplin.'+key,on);};}
 for(const [id,prop,key,def,min,max] of [['jpTreeSplitter','--jp-tree','treeWidth',224,150,360],['jpListSplitter','--jp-list','listWidth',270,180,450]]){const handle=$(id);let width=Math.min(max,Math.max(min,Number(uiPreference('joplin.'+key,def))||def));const apply=v=>{width=Math.round(Math.min(max,Math.max(min,v)));view.style.setProperty(prop,width+'px');handle.setAttribute('aria-valuenow',String(width));};apply(width);handle.setAttribute('aria-valuemin',String(min));handle.setAttribute('aria-valuemax',String(max));handle.addEventListener('jp-reset',()=>apply(def));handle.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();const start=e.clientX,original=width;handle.setPointerCapture(e.pointerId);const move=x=>apply(original+x.clientX-start),end=()=>{handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',end);handle.removeEventListener('pointercancel',end);uiRemember('joplin.'+key,width);};handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',end);handle.addEventListener('pointercancel',end);});handle.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();apply(width+(e.key==='ArrowRight'?12:-12));uiRemember('joplin.'+key,width);});}
 updateDesktopControls();
}

function drawTagTree(){const tree=$('jpTagTree');tree.replaceChildren();for(const item of tagChoices){const b=button('# '+(item.title||'未命名'),()=>selectFilter('',tag===item.id?'':item.id),'jpTagItem');b.dataset.tagId=item.id;tree.append(b);}drawTagSelection();}
function drawTagSelection(){for(const b of $('jpTagTree').querySelectorAll('button')){b.disabled=$('jpTagFilter').disabled;b.classList.toggle('active',!!tag&&tag===b.dataset.tagId);}}
function changeMode(mode){previewMode=mode;uiRemember('joplin.previewMode',mode);applyMode();}
function changeSort(value){$('jpSort').value=value;$('jpSort').dispatchEvent(new Event('change'));}
function setZoom(value){const v=Math.max(80,Math.min(150,value));$('joplinView').style.setProperty('--jp-zoom',v/100);uiRemember('joplin.zoom',v);}
function resetWorkspace(){const view=$('joplinView');for(const [cls,key,prop,v] of [['jpTreeHidden','treeHidden','--jp-tree',224],['jpListHidden','listHidden','--jp-list',270]]){if(view.classList.contains(cls))$(key==='treeHidden'?'jpToggleTree':'jpToggleList').click();uiRemember('joplin.'+key,false);uiRemember('joplin.'+(key==='treeHidden'?'treeWidth':'listWidth'),v);}view.classList.remove('jpFocusMode');$('jpTreeSplitter').dispatchEvent(new Event('jp-reset'));$('jpListSplitter').dispatchEvent(new Event('jp-reset'));$('jpFocus').textContent='全屏编辑';document.body.classList.remove('jpShowAppNav');setZoom(100);changeMode('split');}
async function historyGo(delta){const index=historyIndex+delta;if(index<0||index>=noteHistory.length)return;const id=noteHistory[index];await openNote(id,true,false);if(note?.id===id){historyIndex=index;updateCommandStates();}}
function editorFocus(){if(richSession){richSession.area.focus();return;}if(previewMode==='preview')changeMode('source');if(inlineCM){inlineCM.focus();return;}body.focus();}
function editorSelection(){if(inlineCM)return [inlineCM.indexFromPos(inlineCM.getCursor('from')),inlineCM.indexFromPos(inlineCM.getCursor('to'))];return [body.selectionStart,body.selectionEnd];}
function replaceEditor(a,b,value){if(body.readOnly||loading||!editAllowed(note)||status?.busy)throw Error('当前笔记不可编辑');if(inlineCM){inlineCM.replaceRange(value,inlineCM.posFromIndex(a),inlineCM.posFromIndex(b));inlineCM.focus();}else{body.setRangeText(value,a,b,'select');body.focus();body.dispatchEvent(new Event('input',{bubbles:true}));}}
function editLines(action){const [a,b]=editorSelection(),text=body.value,start=a===0?0:text.lastIndexOf('\n',a-1)+1,next=text.indexOf('\n',b>a&&text[b-1]==='\n'?b-1:b),end=next<0?text.length:next,chunk=text.slice(start,end);let value=chunk;
 if(action==='deleteLine'){replaceEditor(start,next<0?end:end+1,'');return;}
 if(action==='duplicateLine')value=chunk+'\n'+chunk;
 if(action==='sortLines')value=chunk.split('\n').sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})).join('\n');
 if(action==='indent')value=chunk.split('\n').map(x=>'    '+x).join('\n');
 if(action==='outdent')value=chunk.split('\n').map(x=>x.replace(/^(?: {1,4}|\t)/,'')).join('\n');
 replaceEditor(start,end,value);
}
async function clipboardAction(action){
 if(richSession){const session=richSession;session.area.focus();if(action==='selectAll'){const range=document.createRange();range.selectNodeContents(session.area);const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);return;}if(action==='copy'||action==='cut'){if(action==='cut'&&session.area.contentEditable!=='true')return;if(!document.execCommand(action))throw Error('浏览器限制剪贴板访问，请使用系统快捷键');if(action==='cut')commitRich();return;}if(action==='undo'||action==='redo'){richCommand(action);return;}if(action==='paste'){throw Error('请在富文本编辑区使用 Ctrl+V 粘贴纯文本');}}if(lastEditorFocus===title)title.focus();else editorFocus();
 const isTitle=document.activeElement===title,cm=!isTitle?inlineCM:null,target=isTitle?title:body;
 if(action==='selectAll'){if(cm)cm.execCommand('selectAll');else target.select();return;}
 if(action==='undo'||action==='redo'){if(cm)cm.execCommand(action);else document.execCommand(action);return;}
 const original=note,version=original?.updated_time,initial=target.value,[a,b]=cm?editorSelection():[target.selectionStart,target.selectionEnd],selection=initial.slice(a,b);
 const unchanged=()=>note===original&&note?.updated_time===version&&target.value===initial&&editAllowed(note)&&!target.readOnly&&!loading&&!status?.busy;
 const apply=value=>{if(!unchanged())throw Error('笔记或同步状态已变更，请重新操作');if(cm){if(cm!==inlineCM)throw Error('编辑器已切换');cm.replaceRange(value,cm.posFromIndex(a),cm.posFromIndex(b));}else{target.setRangeText(value,a,b,'end');target.dispatchEvent(new Event('input',{bubbles:true}));}};
 if(action==='copy'||action==='cut'){if(!selection)return;if(!navigator.clipboard?.writeText)throw Error('浏览器未授权剪贴板，请使用系统快捷键');await navigator.clipboard.writeText(selection);if(action==='cut')apply('');return;}
 if(action==='paste'){if(!navigator.clipboard?.readText)throw Error('请使用 Ctrl+V 粘贴');const value=await navigator.clipboard.readText();apply(value);}
}
async function createTodo(){if($('jpNew').disabled||!await discard())return;const target=status.active,dest=folder,t=await uiPrompt('待办事项名称','',{title:'新建待办事项'});if(t===null||!t.trim()||target!==status.active||dest!==folder)return;const n=await apiCall('create',{target,folder:dest,title:t,todo:true});clearNote();await notes();await openNote(n.id);}
async function createRootFolder(){if($('jpFolderNew').disabled||!await discard())return;const target=status.active,t=await uiPrompt('笔记本名称','',{title:'新建根笔记本'});if(t===null||!t.trim()||target!==status.active)return;await apiCall('create_folder',{target,title:t,parent:''});await folders();}
function focusPart(part){const view=$('joplinView');if(part==='focusTree'&&view.classList.contains('jpTreeHidden'))$('jpToggleTree').click();if(part==='focusList'&&view.classList.contains('jpListHidden'))$('jpToggleList').click();if(part==='focusBody'){editorFocus();return;}const selectors={focusTree:'#jpFolders .jpFolder',focusList:'#jpNotes .jpNote',focusTitle:'#jpTitle',focusPreview:'#jpPreview',focusToolbar:'#jpFormat button',focusSearch:'#jpSearch'};const node=view.querySelector(selectors[part]);if(node){if(part==='focusPreview'){if(previewMode==='source'||previewMode==='code')changeMode('preview');node.tabIndex=0;}node.focus();}}
function commandEnabled(cmd){const p=status?.profiles?.[status.active];if(cmd.startsWith('click:')){const n=$(cmd.slice(6));return !!n&&!n.disabled&&!n.hidden;}if(richSession&&['link','code','date','deleteLine','duplicateLine','sortLines','indent','outdent'].includes(cmd))return false;if(cmd==='newTodo')return !$('jpNew').disabled;if(cmd==='rootFolder')return !$('jpFolderNew').disabled;if(cmd==='back')return historyIndex>0&&!loading&&!status?.busy;if(cmd==='forward')return historyIndex>=0&&historyIndex<noteHistory.length-1&&!loading&&!status?.busy;if(cmd==='mode:rich')return !!note&&editAllowed(note)&&!loading&&!status?.busy;if(cmd==='goto')return !!p?.verified&&!status?.busy;if(cmd==='targetWebdav'||cmd==='targetServer')return !$('jpTarget').disabled&&!!status?.profiles?.[cmd==='targetWebdav'?'webdav':'server']?.configured;if(['copy','selectAll'].includes(cmd))return !!note&&!note.encryption_applied&&!note.is_locked;if(['cut','paste','undo','redo','bold','italic','link','code','date','deleteLine','duplicateLine','sortLines','indent','outdent'].includes(cmd))return !!note&&editAllowed(note)&&!body.readOnly&&!loading&&!status?.busy;return true;}
function updateCommandStates(){for(const b of $('joplinView').querySelectorAll('[data-jp-command]')){const cmd=b.dataset.jpCommand;b.disabled=!commandEnabled(cmd);let checked=null;if(cmd.startsWith('mode:'))checked=(richSession?'rich':previewMode)===cmd.slice(5);if(cmd.startsWith('sort:'))checked=$('jpSort').value===cmd.slice(5);if(cmd.startsWith('folderSort:'))checked=uiPreference('joplin.folderSort','ASC')===cmd.slice(11);if(checked!==null)b.classList.toggle('jpChecked',checked);}}
function closeMenus(){for(const m of $('joplinView').querySelectorAll('.jpMenu,.jpSubmenu'))m.open=false;}
async function executeCommand(cmd){if(!commandEnabled(cmd))return;closeMenus();
 if(cmd.startsWith('click:')){$(cmd.slice(6)).click();return;}
 if(cmd.startsWith('mode:')){if(cmd==='mode:rich')return openRichEditor();changeMode(cmd.slice(5));return;}if(cmd.startsWith('sort:')){changeSort(cmd.slice(5));return;}if(cmd.startsWith('folderSort:')){uiRemember('joplin.folderSort',cmd.slice(11));drawFolderTree();return;}if(cmd.startsWith('zoom:')){const delta=Number(cmd.slice(5));setZoom(delta===0?100:Number(uiPreference('joplin.zoom',100))+10*delta);return;}
 if(['copy','cut','paste','selectAll','undo','redo'].includes(cmd)){await clipboardAction(cmd);return;}
 if(['bold','italic','link','code'].includes(cmd)){if(richSession){richCommand(cmd);return;}editorFocus();$('jpFormat').querySelector('[data-jp-insert="'+cmd+'"]').click();return;}
 if(['deleteLine','duplicateLine','sortLines','indent','outdent'].includes(cmd)){editorFocus();editLines(cmd);return;}
 if(cmd==='date'){editorFocus();const [a,b]=editorSelection();replaceEditor(a,b,new Date().toLocaleString());return;}
 if(cmd==='newTodo')return createTodo();if(cmd==='rootFolder')return createRootFolder();if(cmd==='back'||cmd==='forward')return historyGo(cmd==='back'?-1:1);if(cmd.startsWith('focus'))return focusPart(cmd);
 if(cmd==='resetLayout')return resetWorkspace();if(cmd==='options')return showOptions();if(cmd==='palette')return commandPalette();if(cmd==='goto')return gotoNote();
 if(cmd==='targetWebdav'||cmd==='targetServer'){$('jpTarget').value=cmd==='targetWebdav'?'webdav':'server';$('jpTarget').dispatchEvent(new Event('change'));return;}
 if(cmd==='leave'){if(!await discard())return;document.body.classList.add('jpShowAppNav');if(innerWidth<=900)$('navOpen')?.click();return;}
 if(cmd==='docs'||cmd==='forum'){window.open(cmd==='docs'?'https://joplinapp.org/help/':'https://discourse.joplinapp.org/','_blank','noopener,noreferrer');return;}
 if(cmd==='about'){const {d,body:content,footer}=editorModal('关于 IP Sync 笔记','网页版 · V1.10.56');content.append(el('p','同步由独立 Joplin 官方 CLI 组件完成。'),el('p','界面参考 Joplin 3.7.1 桌面版；不等同于官方客户端。'));footer.append(button('关闭',()=>d.close()));}
}
function commandPalette(){const {d,body:content,footer}=editorModal('命令面板','搜索当前可用菜单命令'),q=el('input'),list=el('div',undefined,'jpCommandResults');q.placeholder='输入命令名称';const entries=[...$('joplinView').querySelectorAll('.jpMenus button')].filter(x=>!x.hidden&&x.dataset.jpCommand!=='palette');function draw(){list.replaceChildren();for(const b of entries){const label=b.textContent.trim();if(!label.toLowerCase().includes(q.value.toLowerCase())||b.disabled)continue;list.append(button(label,()=>{d.close();b.click();}));}}q.oninput=draw;content.append(q,list);footer.append(button('取消',()=>d.close()));draw();q.focus();}
function gotoNote(){const target=status?.active,{d,body:content,footer}=editorModal('转到任意笔记','搜索 Joplin 笔记'),q=el('input'),list=el('div',undefined,'jpCommandResults');q.placeholder='输入笔记名称或关键词';let rev=0,timer;async function draw(){const n=++rev;const r=await apiCall('notes',{target,query:q.value.trim(),page:1,sort:'updated_time',dir:'DESC'});if(n!==rev||!d.open||status?.active!==target)return;list.replaceChildren();for(const item of r.items||[])list.append(button(item.title||'未命名',async()=>{if(status?.active!==target)return;d.close();await openNote(item.id);}));}q.oninput=()=>{clearTimeout(timer);rev++;timer=setTimeout(()=>draw().catch(e=>say(e.message,true)),250);};content.append(q,list);footer.append(button('关闭',()=>d.close()));draw().catch(e=>say(e.message,true));q.focus();}
function showOptions(){const {d,body:content,footer}=editorModal('选项','Joplin 笔记工作台设置 · 本地偏好立即应用'),shell=el('div',undefined,'jpOptionShell'),nav=el('div',undefined,'jpOptionNav'),page=el('div',undefined,'jpOptionPage'),search=el('input'),sections={};search.type='search';search.placeholder='搜索设置';search.className='jpOptionSearch';
 const row=(name,control)=>{const r=el('div',undefined,'jpOptionRow');r.append(el('span',name),control);page.append(r);};
 const select=(values,value,apply)=>{const x=options(values,value);x.onchange=()=>apply(x.value);return x;};
 const checkbox=(value,apply)=>{const x=el('input');x.type='checkbox';x.checked=value;x.onchange=()=>apply(x.checked);return x;};
 const action=(id,label)=>{const b=button(label,()=>{d.close();$(id).click();});b.disabled=$(id).disabled;return b;};
 sections['常规']=()=>{row('自动保存',checkbox(autoSave,on=>{$('jpAutoSave').checked=on;$('jpAutoSave').dispatchEvent(new Event('change'));}));row('默认编辑布局',select([['source','Markdown 源码'],['code','专业编辑器'],['split','编辑与预览'],['preview','阅读模式']],previewMode,changeMode));};
 sections['外观']=()=>{row('主题',select([['light','浅色'],['dark','深色']],document.documentElement.dataset.theme==='dark'?'dark':'light',v=>theme(v==='dark')));row('笔记列表样式',select([['normal','标准'],['compact','紧凑']],uiPreference('joplin.listStyle','normal'),v=>{uiRemember('joplin.listStyle',v);applyEditorPreferences();}));row('编辑器字号',select([['small','小'],['normal','标准'],['large','大']],uiPreference('joplin.font','normal'),v=>{uiRemember('joplin.font',v);fontApply();}));row('页面缩放',select([80,90,100,110,120,130,140,150].map(x=>[String(x),x+'%']),String(uiPreference('joplin.zoom',100)),v=>setZoom(Number(v))));row('重置工作台布局',button('重置',resetWorkspace));};
 sections['编辑器']=()=>{row('字体',select([['mono','等宽字体'],['sans','无衬线'],['serif','衬线字体']],uiPreference('joplin.fontFamily','mono'),v=>{uiRemember('joplin.fontFamily',v);applyEditorPreferences();}));row('自动换行',checkbox(uiPreference('joplin.wrap',true)!==false,on=>{uiRemember('joplin.wrap',on);applyEditorPreferences();}));row('专业编辑器行号',checkbox(uiPreference('joplin.lineNumbers',true)!==false,on=>{uiRemember('joplin.lineNumbers',on);applyEditorPreferences();}));row('Tab 缩进宽度',select([['2','2 个空格'],['4','4 个空格'],['8','8 个空格']],String(uiPreference('joplin.tabSize',4)),v=>{uiRemember('joplin.tabSize',Number(v));applyEditorPreferences();}));row('浏览器拼写检查',checkbox(uiPreference('joplin.spellcheck',true)!==false,on=>{uiRemember('joplin.spellcheck',on);applyEditorPreferences();}));};
 sections['同步']=()=>{row('同步目标及连接检查',action('jpConfig','配置'));row('自动同步周期',action('jpSyncSettings','设置'));row('编辑及同步保护',action('jpEnable',$('jpEnable').textContent));row('同步记录',action('jpSyncLog','查看'));};
 sections['加密']=()=>{page.append(el('p','当前版本不提供网页主密钥管理。原有加密笔记及附件保持读取和编辑保护，请使用官方 Joplin 或现有 SSH 解密流程。','muted'));};
 sections['笔记历史']=()=>{page.append(el('p','当前保留 IP Sync 网页编辑历史，尚未接入官方原生修订记录。','muted'));row('当前笔记历史',action('jpHistory','查看'));};
 sections['附件']=()=>{row('附件大小限制',action('jpLimits','设置'));row('当前笔记附件',action('jpAttachments','查看'));};
 sections['备份']=()=>{row('JEX 手动备份',action('jpBackup','管理'));row('定时备份',action('jpBackupPolicy','设置'));};
 sections['键盘快捷键']=()=>{for(const [label,keys] of [['保存笔记','Ctrl+S'],['新建笔记','Ctrl+N（浏览器可能拦截）'],['转到笔记','Ctrl+P'],['命令面板','Ctrl+Shift+P'],['选项','Ctrl+,'],['导航历史','Alt+← / →'],['新建待办','Ctrl+Shift+T（浏览器可能拦截）']])row(label,el('kbd',keys));};
 function show(name){search.value='';for(const b of nav.children)b.classList.toggle('active',b.textContent===name);page.replaceChildren(el('h3',name));sections[name]();}
 search.oninput=()=>{const q=search.value.trim().toLowerCase();if(!q){show('常规');return;}for(const b of nav.children)b.classList.remove('active');page.replaceChildren();let count=0;for(const name of Object.keys(sections)){const h=el('h3',name);page.append(h);sections[name]();let visible=0;for(let n=h.nextElementSibling;n;){const next=n.nextElementSibling;if(name.toLowerCase().includes(q)||n.textContent.toLowerCase().includes(q))visible++;else n.remove();n=next;}if(!visible)h.remove();else count+=visible;}if(!count)page.append(el('p','没有匹配的设置','muted'));};
 for(const name of Object.keys(sections))nav.append(button(name,()=>show(name)));shell.append(nav,page);content.append(search,shell);footer.append(button('关闭',()=>d.close()));show('常规');
}

let dragItem=null;
function dragAllowed(item){return !!status?.profiles?.[status.active]?.editing&&!status?.busy&&!loading&&!item.encryption_applied&&!item.is_shared&&!item.share_id&&!item.is_locked&&!item.deleted_time&&!item.is_conflict;}
function bindNoteDrag(b,item){b.draggable=dragAllowed(item)&&(!item.markup_language||item.markup_language===1);b.addEventListener('dragstart',e=>{if(!b.draggable||!dragAllowed(item)){e.preventDefault();return;}dragItem={type:'note',target:status.active,id:item.id,version:item.updated_time,title:item.title,parent:item.parent_id};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',item.title||'笔记');});b.addEventListener('dragend',()=>{dragItem=null;});}
function bindFolderDrag(row,id){const item=folderChoices.find(x=>x.id===id);if(!item)return;row.draggable=dragAllowed(item);row.addEventListener('dragstart',e=>{if(!row.draggable||!dragAllowed(item)){e.preventDefault();return;}dragItem={type:'folder',target:status.active,id:item.id,version:item.updated_time,title:item.title,parent:item.parent_id};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',item.title||'笔记本');});row.addEventListener('dragend',()=>{dragItem=null;for(const x of document.querySelectorAll('.jpDropTarget'))x.classList.remove('jpDropTarget');});
 const allowed=()=>{if(!dragItem||dragItem.target!==status?.active||!dragAllowed(item)||dragItem.id===id||dragItem.parent===id)return false;if(dragItem.type==='folder'){const seen=new Set([dragItem.id]);let p=id;while(p){if(seen.has(p))return false;seen.add(p);p=folderChoices.find(f=>f.id===p)?.parent_id||'';}}return true;};
 row.addEventListener('dragover',e=>{if(allowed()){e.preventDefault();e.dataTransfer.dropEffect='move';row.classList.add('jpDropTarget');}});row.addEventListener('dragleave',()=>row.classList.remove('jpDropTarget'));
 row.addEventListener('drop',async e=>{row.classList.remove('jpDropTarget');if(!allowed())return;e.preventDefault();const source=dragItem;dragItem=null;
 try{if(dirty&&!await saveNote())throw Error('请先保存当前笔记');if(!await uiConfirm('将 '+(source.title||'未命名')+' 移动到 '+(item.title||'未命名')+'？',{title:'移动'+(source.type==='folder'?'笔记本':'笔记'),confirmText:'移动'}))return;
 if(source.target!==status?.active||status?.busy||loading||!dragAllowed(item))throw Error('同步目标或状态已变化');
 const version=source.type==='note'&&note?.id===source.id?note.updated_time:source.version;
 if(source.type==='note')await apiCall('move',{target:source.target,id:source.id,updated_time:version,folder:id});else await apiCall('folder_manage',{target:source.target,id:source.id,updated_time:version,operation:'move',parent:id});
 await refresh();say('移动已保存，等待同步');
 }catch(err){say(err.message,true);}
 });
}


function applyEditorPreferences(){
 const view=$('joplinView'),fonts={mono:'ui-monospace,Consolas,"Microsoft YaHei",monospace',sans:'system-ui,"Microsoft YaHei",sans-serif',serif:'Georgia,"Songti SC",serif'},family=uiPreference('joplin.fontFamily','mono'),wrap=uiPreference('joplin.wrap',true)!==false,spell=uiPreference('joplin.spellcheck',true)!==false,tab=Number(uiPreference('joplin.tabSize',4))||4;
 view.style.setProperty('--jp-editor-font',fonts[family]||fonts.mono);view.classList.toggle('jpCompactList',uiPreference('joplin.listStyle','normal')==='compact');body.wrap=wrap?'soft':'off';body.spellcheck=spell;body.style.tabSize=String(tab);
 if(richSession)richSession.area.spellcheck=spell;if(inlineCM){inlineCM.setOption('lineWrapping',wrap);inlineCM.setOption('lineNumbers',uiPreference('joplin.lineNumbers',true)!==false);inlineCM.setOption('indentUnit',tab);inlineCM.setOption('tabSize',tab);inlineCM.refresh();}
}
function nativeMenuKeys(e){
 const root=e.target.closest?.('.jpMenu');if(!root?.open)return;
 const key=e.key,sub=e.target.closest('.jpSubmenu'),summary=sub?.querySelector(':scope > summary'),container=sub?.open&&e.target!==summary?sub.querySelector(':scope > .jpSubmenuPop'):root.querySelector(':scope > .jpMenuPop');
 const items=[...container.children].map(n=>n.tagName==='DETAILS'?n.querySelector(':scope > summary'):n).filter(n=>n&&!n.hidden&&!n.disabled&&['BUTTON','SUMMARY'].includes(n.tagName));
 if(['ArrowDown','ArrowUp','Home','End'].includes(key)){e.preventDefault();const index=items.indexOf(e.target),i=key==='Home'?0:key==='End'?items.length-1:key==='ArrowDown'?(index+1)%items.length:(index<=0?items.length-1:index-1);items[i]?.focus();return;}
 if(key==='ArrowRight'&&e.target===summary){e.preventDefault();sub.open=true;sub.querySelector('.jpSubmenuPop button:not(:disabled)')?.focus();return;}
 if(key==='ArrowLeft'&&sub?.open){e.preventDefault();sub.open=false;summary?.focus();return;}
 if(key==='ArrowLeft'||key==='ArrowRight'){e.preventDefault();const menus=[...$('joplinView').querySelectorAll('.jpMenu')],i=menus.indexOf(root),next=menus[(i+(key==='ArrowRight'?1:menus.length-1))%menus.length];closeMenus();next.open=true;next.querySelector(':scope > summary')?.focus();}
}

function initNativeMenus(){const view=$('joplinView');for(const b of view.querySelectorAll('[data-jp-command]'))b.onclick=()=>executeCommand(b.dataset.jpCommand).catch(e=>say(e.message,true));$('jpQuickTodo').onclick=()=>createTodo().catch(e=>say(e.message,true));iconButton('jpQuickTodo','check','新建待办事项');
 for(const n of [title,body])n.addEventListener('focus',()=>{lastEditorFocus=n;});for(const m of view.querySelectorAll('.jpMenu')){m.querySelector('summary').addEventListener('pointerenter',()=>{if([...view.querySelectorAll('.jpMenu')].some(x=>x.open)&&!m.open){closeMenus();m.open=true;}});m.addEventListener('toggle',()=>{if(!m.open)for(const sub of m.querySelectorAll('.jpSubmenu'))sub.open=false;});}
 for(const sub of view.querySelectorAll('.jpSubmenu'))sub.addEventListener('toggle',()=>{if(sub.open){for(const other of sub.parentElement.querySelectorAll(':scope > .jpSubmenu'))if(other!==sub)other.open=false;const pop=sub.querySelector('.jpSubmenuPop');pop.style.left='';pop.style.right='';if(innerWidth>900&&pop.getBoundingClientRect().right>innerWidth){pop.style.left='auto';pop.style.right='100%';}}});
 document.addEventListener('keydown',e=>{if(view.hidden||document.querySelector('dialog[open]'))return;const k=e.key.toLowerCase(),ctrl=e.ctrlKey||e.metaKey;let cmd=null;if(e.altKey&&!ctrl&&['arrowleft','arrowright'].includes(k))cmd=k==='arrowleft'?'back':'forward';else if(e.altKey&&!ctrl){const menu=view.querySelector('.jpMenu[data-jp-key="'+k.replace(/[^a-z]/g,'')+'"]');if(menu){e.preventDefault();closeMenus();menu.open=true;menu.querySelector('summary').focus();return;}}else if(ctrl&&k===',')cmd='options';else if(ctrl&&k==='p')cmd=e.shiftKey?'palette':'goto';else if(ctrl&&k==='n')cmd='click:jpNew';else if(ctrl&&e.shiftKey&&k==='t')cmd='newTodo';if(cmd&&commandEnabled(cmd)){e.preventDefault();executeCommand(cmd).catch(x=>say(x.message,true));}});
 view.addEventListener('keydown',nativeMenuKeys);setZoom(Number(uiPreference('joplin.zoom',100))||100);applyEditorPreferences();updateCommandStates();
}

initWorkspace();
initNativeMenus();

window.ipJoplin={show:()=>{if(previewMode==='code')ensureInlineEditor();return refresh().catch(e=>say(e.message,true));},dirty:()=>dirty||loading};
if(!$('joplinView').hidden)window.ipJoplin.show();
})();
