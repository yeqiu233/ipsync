'use strict';
const serverApi=(action,extra={})=>api('/api/server-connections',{action,...extra});
async function serverCheck(action,args,hostname){
 let r=await serverApi(action,args);
 if(r.trust_required){
  if(!await uiConfirm('请核对 '+hostname+' 的主机密钥：'+r.fingerprint,{title:'信任此服务器？',confirmText:'信任并连接',tone:'warning'}))return null;
  r=await serverApi(action,{...args,trust_fingerprint:r.fingerprint});
 }
 if(!r.ok)throw Error('连接检测未通过');
 return r;
}
const serverProtocols=[['sftp','SFTP（SSH）'],['ftps','FTPS（TLS）'],['ftp','FTP']];
function serverField(form,label,key,type,value,options=[]){
  const wrap=el('label',undefined,'field');wrap.append(el('span',label));const i=el(type==='textarea'?'textarea':type==='select'?'select':'input');i.name=key;i.autocomplete='off';i.spellcheck=false;
  if(type==='select'){for(const [v,t] of options){const opt=el('option',t);opt.value=v;i.append(opt);}}
  else if(type!=='textarea')i.type=type;
  i.value=value??'';wrap.append(i);form.append(wrap);return i;
}
function serverSecret(field,placeholder){
  field.placeholder=placeholder;const parent=field.parentElement,wrap=el('div',undefined,'secretControl');parent.append(wrap);wrap.append(field);
  const eye=button('',()=>{field.type=field.type==='password'?'text':'password';draw();},'secondary eyeButton');
  function draw(){const visible=field.type==='text';eye.innerHTML='<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z"/>'+(visible?'<path d="M3 3l18 18"/>':'')+'</svg>';eye.setAttribute('aria-label',visible?'隐藏密码':'显示密码');eye.setAttribute('aria-pressed',String(visible));}
  draw();wrap.append(eye);
}
async function serverEdit(existing,refresh){
  const credentials=existing?await serverApi('credentials',{id:existing.id}):{};
  const {d,body,footer}=editorModal(existing?'编辑服务器':'添加服务器','');d.classList.add('serverEditDialog');
  function section(title){const card=el('section',undefined,'externalEditorCard serverFormCard'),grid=el('div',undefined,'serverFields');card.append(el('h3',title),grid);body.append(card);return grid;}
  const form=section('连接信息');
  const name=serverField(form,'连接名称','label','text',existing?.label);name.placeholder='例如：家庭服务器';
  const group=serverField(form,'分组','group','select',existing?.group||'',[['','默认'],...serverGroups.map(g=>[g,g])]);const description=serverField(form,'描述','description','text',existing?.description||'');const protocol=serverField(form,'连接协议','protocol','select',existing?.protocol||'sftp',serverProtocols);
  const host=serverField(form,'主机地址','host','text',existing?.host);host.placeholder='IP 地址或域名';
  const port=serverField(form,'端口','port','number',existing?.port||22);port.min='1';port.max='65535';
  const auth=section('身份认证');
  const user=serverField(auth,'用户名','username','text',existing?.username);
  const mode=serverField(auth,'登录方式','auth_mode','select',existing?.auth_mode||'password',[['password','账号密码'],['key','SSH 私钥']]);
  const pwd=serverField(auth,'密码','password','password',credentials.password||'');serverSecret(pwd,existing?.has_password?'已保存 · 留空保留':'请输入密码');
  const key=serverField(auth,'SSH 私钥','private_key','textarea',credentials.private_key||'');key.placeholder=existing?.has_key?'已保存 · 留空保留':'粘贴 SSH 私钥内容';
  const pass=serverField(auth,'私钥口令（可选）','passphrase','password',credentials.passphrase||'');serverSecret(pass,existing?.has_passphrase?'已保存 · 留空保留':'未设置可留空');
  const keyWrap=el('div',undefined,'secretControl');key.parentElement.append(keyWrap);keyWrap.append(key);key.classList.add('secretMasked');const keyEye=button('',()=>{const visible=!key.classList.toggle('secretMasked');keyEye.setAttribute('aria-pressed',String(visible));keyEye.title=visible?'隐藏私钥':'显示私钥';keyEye.setAttribute('aria-label',keyEye.title);},'secondary eyeButton');keyEye.innerHTML='<svg viewBox="0 0 24 24" fill="none"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';keyEye.title='显示私钥';keyEye.setAttribute('aria-label','显示私钥');keyEye.setAttribute('aria-pressed','false');keyWrap.append(keyEye);
  const options=section('访问范围');
  const rootDir=serverField(options,'根目录','root','text',existing?.root||'/');
  const timeout=serverField(options,'连接超时（秒）','timeout','number',existing?.timeout||30);timeout.min='3';timeout.max='120';
  const publicLink=el('label',undefined,'check serverWide'),publicCheck=el('input');publicCheck.type='checkbox';publicCheck.checked=!!existing?.public_links;publicLink.append(publicCheck,el('span','允许外链分享与外部播放'));options.append(publicLink);
  const hint=el('p','','muted serverFormHint');body.append(hint);const error=el('p','','errorText');error.setAttribute('role','alert');error.hidden=true;body.append(error);
  function sync(reset=false){if(reset)port.value=protocol.value==='sftp'?22:21;const ssh=protocol.value==='sftp';mode.parentElement.hidden=!ssh;if(!ssh)mode.value='password';const useKey=ssh&&mode.value==='key';pwd.closest('.field').hidden=useKey;key.closest('.field').hidden=!useKey;pass.closest('.field').hidden=!useKey;hint.textContent=(protocol.value==='ftp'?'FTP 为明文协议，仅用于可信网络。':ssh?'首次检测连接时确认信任服务器。':'FTPS 自动验证 TLS 证书。')+(publicCheck.checked?' 分享仅限根目录已隔离的账号。':'');}
  protocol.addEventListener('change',()=>sync(true));mode.addEventListener('change',()=>sync());publicCheck.addEventListener('change',()=>sync());sync();
  const testArea=el('div',undefined,'serverTestArea'),testStatus=el('span','可在保存前检测连接','serverTestStatus muted');testStatus.setAttribute('role','status');testStatus.setAttribute('aria-live','polite');
  const fields=[name,group,description,protocol,host,port,user,mode,pwd,key,pass,rootDir,timeout,publicCheck];let busy=false,verified=null;
  function readConfig(testing=false){
    const config={group:group.value.trim(),description:description.value.trim(),label:name.value.trim()||(testing?host.value.trim():''),protocol:protocol.value,host:host.value.trim(),port:Number(port.value),username:user.value,root:rootDir.value.trim(),timeout:Number(timeout.value),auth_mode:mode.value,public_links:publicCheck.checked};
    if(!config.label||!config.host||!config.username)throw Error('请填写连接名称、主机地址和用户名');
    if(mode.value==='password'){if(pwd.value||!existing)config.password=pwd.value;}
    else {if(key.value||!existing)config.private_key=key.value;if(pass.value||!existing||key.value)config.passphrase=pass.value;}
    return config;
  }
  function connectionKey(config){const {label,group,description,public_links,...identity}=config;return JSON.stringify(identity);}
  function status(text,kind=''){testStatus.textContent=text;testStatus.className='serverTestStatus '+(kind?'tag '+kind:'muted');}
  function setBusy(value){busy=value;for(const field of fields)field.disabled=value;saveBtn.disabled=testBtn.disabled=cancelBtn.disabled=value;const close=d.querySelector('.externalEditorHead button');if(close)close.disabled=value;}
  function invalidate(){verified=null;status('配置已修改，可重新检测');error.hidden=true;}
  for(const field of fields)if(![name,group,description,publicCheck].includes(field)){field.addEventListener('input',invalidate);field.addEventListener('change',invalidate);}
  const args=existing?{id:existing.id}:{};
  const testBtn=button('检测连接',async()=>{if(busy)return;verified=null;error.hidden=true;setBusy(true);status('正在检测…');try{
    const config=readConfig(true),r=await serverCheck('test_draft',{...args,config},config.host);
    if(!d.open)return;if(!r){status('已取消检测');return;}
    verified={key:connectionKey(config),fingerprint:r.fingerprint||''};status('连接成功 · '+r.count+' 项','good');
  }catch(e){if(d.open){status('检测失败','bad');error.textContent=e.message;error.hidden=false;}}finally{setBusy(false);}},'secondary serverTestButton');
  const saveBtn=button('保存',async()=>{if(busy)return;setBusy(true);error.hidden=true;try{
    const config=readConfig(),trusted=verified&&verified.key===connectionKey(config)&&verified.fingerprint;
    const r=await serverApi('save',{...args,config,...(trusted?{trust_fingerprint:trusted}:{})});
    d.close();await refresh(r.id);if(verified&&verified.key===connectionKey(config)){serverResults.set(r.id,['连接成功','good']);renderServers();}notice('服务器配置已保存');
  }catch(e){error.textContent=e.message;error.hidden=false;}finally{setBusy(false);}},'primary');
  const cancelBtn=button('取消',()=>{if(!busy)d.close();},'secondary');
  testArea.append(testBtn,testStatus);auth.append(testArea);
  function testLayout(){testArea.classList.toggle('serverWide',mode.value==='key'||protocol.value!=='sftp');}
  mode.addEventListener('change',testLayout);protocol.addEventListener('change',testLayout);testLayout();
  d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});footer.append(cancelBtn,saveBtn);
}
let serverGroups=[],serverSelection='',serverEntries=[],serverLoading=false,serverLoaded=false,serverSftp='',serverTestBusy=false;
const serverResults=new Map(),serverSelected=new Set(),serverPage=uiPageState('server.connections');
const serverSort=uiTableSortState('server.connections',['label','host','username','port','protocol','group','description','root','status']);
let serverTestProgress=null;
function updateServerSelection(){const b=$('serverBatchTest');b.disabled=serverTestBusy||!serverSelected.size;b.textContent=serverTestProgress?.batch?'检测中 '+serverTestProgress.done+'/'+serverTestProgress.total:'批量检测';$('serverRefresh').disabled=serverTestBusy||!serverSelected.size;$('serverManage').disabled=$('serverGroup').disabled=serverTestBusy;}
async function testServerHosts(items,batch=false){
 if(serverTestBusy||!items.length)return;
 const targets=[...new Map(items.map(c=>[c.id,c])).values()];serverTestBusy=true;serverTestProgress={batch,done:0,total:targets.length};let success=0,failed=0,cancelled=0;
 for(const c of targets)serverResults.set(c.id,['等待检测','busy']);renderServers();
 try{
  // Sequential checks reuse the single-host trust confirmation without overlapping dialogs.
  for(const c of targets){serverResults.set(c.id,['检测中','busy']);renderServers();
   try{const r=await serverCheck('test',{id:c.id},c.host);if(r){success++;serverResults.set(c.id,['连接成功','good']);}else{cancelled++;serverResults.set(c.id,['已取消检测','muted']);}}
   catch(e){failed++;serverResults.set(c.id,['连接失败：'+e.message,'bad']);}
   finally{serverTestProgress.done++;renderServers();}
  }
  await loadServers();
 }finally{serverTestBusy=false;serverTestProgress=null;renderServers();}
 if(batch)notice('批量检测完成：成功 '+success+'，失败 '+failed+(cancelled?'，取消 '+cancelled:'')+'，共 '+targets.length+' 台',failed>0);
 return {success,failed,cancelled};
}
function renderServers(){
 const content=$('serverContent');content.replaceChildren();$('serverSummary').textContent=serverEntries.length+' 个主机 · FTP / FTPS / SFTP'+(serverTestProgress?' · 已检测 '+serverTestProgress.done+'/'+serverTestProgress.total:'');const q=$('serverSearch').value.trim().toLowerCase();const gf=$('serverGroupFilter'),old=gf.value;gf.replaceChildren();for(const g of ['',...serverGroups]){const o=el('option',g||'全部分组');o.value=g;gf.append(o);}gf.value=[...gf.options].some(o=>o.value===old)?old:'';const rows=serverEntries.filter(c=>(!gf.value||c.group===gf.value)&&[c.label,c.host,c.username,c.protocol,c.description].some(v=>String(v||'').toLowerCase().includes(q))),visible=pageSlice(uiSortedRows(rows,serverSort,(c,k)=>k==='status'?(serverResults.get(c.id)?.[0]||(c.host_trusted?'已验证':'未检测')):k==='group'?(c.group||'未分组'):k==='port'?Number(c.port):c[k]),serverPage);updateServerSelection();
 const wrap=el('div',undefined,'termHostTableWrap'),table=el('table',undefined,'termHostTable'),head=el('thead'),tr=el('tr');const selectAll=el('input');selectAll.type='checkbox';selectAll.disabled=serverTestBusy||!visible.length;selectAll.checked=!!visible.length&&visible.every(c=>serverSelected.has(c.id));selectAll.indeterminate=!selectAll.checked&&visible.some(c=>serverSelected.has(c.id));selectAll.setAttribute('aria-label','选择当前页全部主机');selectAll.onchange=()=>{for(const c of visible)if(selectAll.checked)serverSelected.add(c.id);else serverSelected.delete(c.id);renderServers();};const checkHead=el('th');checkHead.append(selectAll);tr.append(checkHead);for(const [label,k] of [['名称','label'],['主机地址','host'],['用户名','username'],['端口','port'],['协议','protocol'],['分组','group'],['描述','description'],['根目录','root'],['状态','status']])tr.append(uiSortHeader(label,k,serverSort,renderServers,serverPage));tr.append(el('th','操作'));head.append(tr);table.append(head);const body=el('tbody');if(!visible.length){const row=el('tr'),cell=el('td','暂无数据','managementEmptyCell');cell.colSpan=11;row.append(cell);body.append(row);}for(const c of visible){const row=el('tr'),check=el('input'),td=el('td');check.type='checkbox';check.checked=serverSelected.has(c.id);check.disabled=serverTestBusy;check.setAttribute('aria-label','选择 '+c.label);check.onchange=()=>{if(check.checked)serverSelected.add(c.id);else serverSelected.delete(c.id);selectAll.checked=visible.every(x=>serverSelected.has(x.id));selectAll.indeterminate=!selectAll.checked&&visible.some(x=>serverSelected.has(x.id));updateServerSelection();};td.append(check);row.append(td);for(const v of [c.label,c.host,c.username,c.port,c.protocol.toUpperCase(),c.group||'未分组',c.description||'—',c.root])row.append(el('td',String(v)));const result=serverResults.get(c.id),status=el('td'),statusText=el('span',result?.[0]||(c.host_trusted?'已验证':'未检测'),'serverConnectionStatus '+(result?.[1]||''));statusText.title=statusText.textContent;status.append(statusText);row.append(status);const cell=el('td'),acts=el('div',undefined,'actions');const test=button('检测',()=>testServerHosts([c]),'secondary'),edit=button('编辑',()=>serverEdit(c,loadServers)),remove=button('删除',async()=>{if(await uiConfirm('删除连接 '+c.label+'？不会删除服务器文件。',{title:'删除主机',confirmText:'删除',tone:'danger'})){await serverApi('delete',{id:c.id,confirm:true});await loadServers();}},'danger');test.disabled=edit.disabled=remove.disabled=serverTestBusy;acts.append(test,edit,remove);if(c.protocol==='sftp')acts.append(button('连接',async()=>{await window.ipTerminal.refreshHosts();return window.ipTerminal.connectHost(c.id);}));cell.append(acts);row.append(cell);body.append(row);}table.append(body);wrap.append(table);content.append(wrap,listPager(rows.length,serverPage,renderServers));
}
async function loadServers(preferred){
  if(serverLoading)return;serverLoading=true;try{const r=await serverApi('list');serverEntries=r.entries||[];serverGroups=r.groups||[...new Set(serverEntries.map(c=>c.group).filter(Boolean))];for(const id of serverSelected)if(!serverEntries.some(c=>c.id===id))serverSelected.delete(id);serverSftp=r.sftp;serverLoaded=true;if(typeof preferred==='string'){serverSelection=preferred;serverResults.delete(preferred);}}catch(e){$('serverContent').textContent=e.message;return;}finally{serverLoading=false;}renderServers();
}
on('serverManage',()=>serverEdit(null,loadServers));on('serverBatchTest',()=>testServerHosts(serverEntries.filter(c=>serverSelected.has(c.id)),true));
on('serverRefresh',async()=>{const ids=[...serverSelected];if(!ids.length||!await uiConfirm('删除选中的 '+ids.length+' 个主机配置？不会删除远程文件。',{title:'删除主机',tone:'danger'}))return;for(const id of ids){await serverApi('delete',{id,confirm:true});serverSelected.delete(id);}await loadServers();});on('serverGroup',()=>groupManager('管理主机分组',{groups:()=>serverGroups,count:g=>serverEntries.filter(c=>(c.group||'')===g).length,selected:()=>serverSelected.size,change:async(operation,name,previous)=>{await serverApi('groups',{operation,name,previous,confirm:operation==='delete'});await loadServers();},assign:async group=>{for(const id of serverSelected)await serverApi('save',{id,config:{group}});await loadServers();}}));$('serverGroupFilter').addEventListener('change',()=>{serverPage.page=1;renderServers();});$('serverSearch').addEventListener('input',()=>{serverPage.page=1;renderServers();});renderServers();
async function pickServerSource(choose,current=''){
  const d=el('dialog',undefined,'recordDialog fileManagerDialog serverSourceDialog'),frame=el('div',undefined,'fileManager'),header=el('div',undefined,'fileManagerHeader'),title=el('div'),hostRow=el('div',undefined,'serverSourceHost'),host=el('select'),bar=el('div',undefined,'fileManagerToolbar'),crumb=el('nav',undefined,'fileBreadcrumb'),search=el('input'),list=el('div',undefined,'fileManagerList'),info=el('p','正在读取服务器…','fileManagerInfo muted'),footer=el('div',undefined,'fileManagerFooter'),chosen=el('div','请选择一个表格文件','fileChosen');
  d.setAttribute('aria-label','选择服务器文件');title.append(el('h2','选择服务器文件'),el('p','选择 CSV、XLS、XLSX 或 XLSM 表格','muted'));header.append(title,button('×',()=>d.close(),'secondary dialogClose'));
  host.setAttribute('aria-label','选择服务器');host.disabled=true;hostRow.append(el('span','服务器','muted'),host);search.type='search';search.placeholder='搜索当前目录';search.setAttribute('aria-label','搜索当前目录');crumb.setAttribute('aria-label','目录路径');list.setAttribute('aria-live','polite');
  let folder='',entries=[],selected=null,busy=true,generation=0,truncated=false;
  const allowed=x=>!x.directory&&/\.(csv|xls|xlsx|xlsm)$/i.test(x.name);
  const confirm=button('选择文件',()=>{if(busy||!selected||!allowed(selected)||!host.value)return;const value='server://'+host.value+'/'+selected.path;choose(value);d.close();},'primary');
  const up=button('↑ 上一级',()=>load(folder.includes('/')?folder.slice(0,folder.lastIndexOf('/')):''));
  const reload=button('刷新',()=>load(folder));
  function drawBreadcrumb(){crumb.replaceChildren(button('根目录',()=>load(''),'crumbButton'));let path='';for(const part of folder.split('/').filter(Boolean)){path+=(path?'/':'')+part;const dest=path;crumb.append(el('span','›','muted'),button(part,()=>load(dest),'crumbButton'));}}
  function drawSelected(){confirm.disabled=busy||!selected;chosen.textContent=selected?'已选：'+selected.name:'请选择一个表格文件';chosen.title=selected?.path||'';for(const row of list.querySelectorAll('.fileManagerEntry'))row.classList.toggle('selected',row.dataset.path===selected?.path);}
  function drawList(){list.replaceChildren();const q=search.value.trim().toLowerCase(),visible=entries.filter(x=>x.name.toLowerCase().includes(q));const head=el('div',undefined,'fileManagerColumns');head.append(el('span','名称'),el('span','类型'));list.append(head);for(const item of visible){const row=button('',()=>{if(busy)return;if(item.directory)return load(item.path);selected=item;drawSelected();},'fileManagerEntry');row.dataset.path=item.path;row.title=item.path;const name=el('span',undefined,'fileManagerName');name.append(fileIcon(item.directory),el('span',item.name));row.append(name,el('span',item.directory?'文件夹':item.name.split('.').pop().toUpperCase()+' 文件','fileManagerType'));if(!item.directory)row.addEventListener('dblclick',()=>{if(!busy){selected=item;drawSelected();confirm.click();}});list.append(row);}if(!visible.length)list.append(el('p',q?'没有匹配的文件或文件夹':'此目录没有可选表格','fileManagerEmpty muted'));info.textContent=visible.length+' 项'+(truncated?' · 仅显示部分项目':'');drawSelected();}
  function controls(){up.disabled=busy||!folder;reload.disabled=busy||!host.value;search.disabled=busy||!host.value;drawSelected();}
  async function load(path,selectPath=''){if(!host.value)return;const id=host.value,seq=++generation;folder=path;entries=[];selected=null;busy=true;search.value='';drawBreadcrumb();controls();list.replaceChildren(el('p','正在读取目录…','fileManagerEmpty muted'));info.textContent='正在读取…';try{const r=await api('/api/storage/files',{action:'list',service:'server',profile_id:id,path});if(seq!==generation||!d.open)return;folder=r.path??path;entries=(r.entries||[]).filter(x=>x.directory||allowed(x));truncated=!!r.truncated;selected=entries.find(x=>allowed(x)&&x.path===selectPath)||null;busy=false;drawBreadcrumb();drawList();}catch(e){if(seq===generation&&d.open){busy=false;list.replaceChildren(el('p','读取目录失败：'+e.message,'fileManagerEmpty errorText'));info.textContent='可返回上一级、切换服务器或刷新重试。';}}finally{if(seq===generation&&d.open)controls();}}
  host.addEventListener('change',()=>load(''));search.addEventListener('input',()=>{if(!busy){selected=null;drawList();}});bar.append(up,reload,crumb,search);footer.append(chosen,button('取消',()=>d.close()),confirm);frame.append(header,hostRow,bar,list,info,footer);d.append(frame);drawBreadcrumb();controls();showDialog(d);
  d.addEventListener('close',()=>{generation++;},{once:true});
  try{const r=await serverApi('list');if(!d.open)return;for(const c of r.entries||[]){const o=el('option',c.label+' · '+c.protocol.toUpperCase());o.value=c.id;host.append(o);}if(!host.options.length){busy=false;info.textContent='请先添加服务器';list.replaceChildren(el('p','暂无服务器连接','fileManagerEmpty muted'));controls();return;}host.disabled=false;const old=String(current||'').match(/^server:\/\/([^/]+)\/(.*)$/);if(old&&[...host.options].some(o=>o.value===old[1])){host.value=old[1];const p=old[2];await load(p.includes('/')?p.slice(0,p.lastIndexOf('/')):'',p);}else await load('');}catch(e){if(d.open){busy=false;info.textContent='读取服务器失败：'+e.message;controls();}}
}
