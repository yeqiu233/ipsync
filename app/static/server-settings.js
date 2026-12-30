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
function serverTestLabel(r){return r.share_list?'连接成功 · '+r.count+' 个可访问共享':r.readable?'连接成功 · 共享可读取':'连接成功 · '+r.count+' 项';}
const serverProtocols=[['sftp','SFTP（SSH）'],['ftps','FTPS（TLS）'],['ftp','FTP']];
const webdavServerProtocols=[['smb','SMB'],['ftp','FTP'],['ftps','FTPS']];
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
function connectionEditorIcon(kind){
 const paths={connection:'M4 5h16v6H4z M4 15h16v5H4z M7 8h.01M7 18h.01M11 8h6M11 18h6',auth:'M7 10V7a5 5 0 0 1 10 0v3 M5 10h14v11H5z M12 14v3',scope:'M4 6h6l2 2h8v12H4z',webdav:'M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18z M3 12h18 M12 3c-4 5-4 13 0 18M12 3c4 5 4 13 0 18',smb:'M3 6h7l2 2h9v12H3z',ftp:'M4 6h16v12H4z M8 10h8m-3-3 3 3-3 3',ftps:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3'};
 const wrap=el('span',undefined,'serverConnectionEditorIcon'),svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');path.setAttribute('d',paths[kind]||paths.connection);svg.append(path);wrap.append(svg);return wrap;
}
function connectionEditorLayout(d,body,kind='server'){
 d.classList.add('serverConnectionEditor');
 if(kind==='webdav')d.classList.add('webdavHttpConnectionEditor');
 const layout=el('div',undefined,'serverConnectionLayout');body.append(layout);
 return function section(title,role){
  const card=el('section',undefined,'externalEditorCard serverFormCard serverConnectionCard serverConnectionCard--'+role);
  const head=el('div',undefined,'serverConnectionSectionHead'),grid=el('div',undefined,'serverFields');
  head.append(connectionEditorIcon(role),el('h3',title));card.append(head,grid);layout.append(card);return grid;
 };
}
function connectionEditorToggle(form,label,key,checked,asSwitch=false){
 const wrap=el('label',undefined,'check serverOptionToggle'),text=el('span',label),input=el('input');
 input.type='checkbox';input.name=key;input.checked=!!checked;
 if(asSwitch){wrap.classList.add('serverOptionSwitch');input.setAttribute('role','switch');}
 wrap.append(text,input);form.append(wrap);return input;
}
function connectionEditorFeedback(body){
 const hint=el('p','','muted serverFormHint serverConnectionHint'),error=el('p','','errorText serverConnectionError');
 hint.hidden=true;error.hidden=true;error.setAttribute('role','alert');body.append(hint,error);
 return {hint,error};
}
async function serverEdit(existing,refresh,opts={}){
  const category=existing?.category||opts.category||'server',webdavGroup=category==='webdav';
  const initial=existing||opts.seed||{},initialProtocol=opts.protocol||existing?.protocol||(webdavGroup?'smb':'sftp');
  const credentials=existing?await serverApi('credentials',{id:existing.id}):(opts.credentials||{});
  const switching=!!existing&&initialProtocol!==existing.protocol;
  const {d,body,footer}=editorModal((existing||opts.webdavProfile)?(webdavGroup?'编辑 WebDAV 连接组':'编辑服务器'):(webdavGroup?'添加 WebDAV 连接组':'添加服务器'),'',false,'serverEditDialog');
  const section=connectionEditorLayout(d,body);
  const form=section('连接信息','connection');
  const name=serverField(form,'连接名称','label','text',initial.label);name.placeholder='例如：家庭服务器';
  const protocol=serverField(form,'连接协议','protocol','select',initialProtocol,webdavGroup?(existing?webdavModes:webdavServerProtocols):serverProtocols);
  const host=serverField(form,'主机地址','host','text',initial.host);host.placeholder='IP 地址或域名';
  const port=serverField(form,'端口','port','number',(!switching&&initial.port)||(initialProtocol==='smb'?445:initialProtocol==='sftp'?22:21));port.min='1';port.max='65535';
  const group=serverField(form,'分组','group','select',initial.group||'',[['','默认'],...[...new Set([...serverGroups,...(initial.group?[initial.group]:[])])].map(g=>[g,g])]);const description=serverField(form,'描述','description','text',initial.description||'');description.placeholder='选填';
  const auth=section('身份认证','auth');
  const user=serverField(auth,'用户名','username','text',initial.username);
  const mode=serverField(auth,'登录方式','auth_mode','select',initial.auth_mode||'password',[['password','账号密码'],['key','SSH 私钥']]);
  const pwd=serverField(auth,'密码','password','password',credentials.password||'');serverSecret(pwd,existing?.has_password?'已保存 · 留空保留':'请输入密码');
  const key=serverField(auth,'SSH 私钥','private_key','textarea',credentials.private_key||'');key.placeholder=existing?.has_key?'已保存 · 留空保留':'粘贴 SSH 私钥内容';
  const pass=serverField(auth,'私钥口令（可选）','passphrase','password',credentials.passphrase||'');serverSecret(pass,existing?.has_passphrase?'已保存 · 留空保留':'未设置可留空');
  const keyWrap=el('div',undefined,'secretControl');key.parentElement.append(keyWrap);keyWrap.append(key);key.classList.add('secretMasked');const keyEye=button('',()=>{const visible=!key.classList.toggle('secretMasked');keyEye.setAttribute('aria-pressed',String(visible));keyEye.title=visible?'隐藏私钥':'显示私钥';keyEye.setAttribute('aria-label',keyEye.title);},'secondary eyeButton');keyEye.innerHTML='<svg viewBox="0 0 24 24" fill="none"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';keyEye.title='显示私钥';keyEye.setAttribute('aria-label','显示私钥');keyEye.setAttribute('aria-pressed','false');keyWrap.append(keyEye);
  const options=section('访问范围','scope');
  const share=serverField(options,'SMB 共享名称（选填）','share','text',initial.share||'');share.placeholder='留空显示全部可访问共享';
  const rootDir=serverField(options,'根目录','root','text',(!switching&&initial.root)||'/');
  const timeout=serverField(options,'连接超时（秒）','timeout','number',initial.timeout||30);timeout.min='3';timeout.max='120';
  const publicCheck=connectionEditorToggle(options,'允许外链分享与外部播放','public_links',initial.public_links);
  const {hint,error}=connectionEditorFeedback(body);
  function sync(reset=false){if(reset)port.value=protocol.value==='sftp'?22:protocol.value==='smb'?445:21;const ssh=protocol.value==='sftp',smb=protocol.value==='smb';d.classList.toggle('serverConnectionSmbMode',smb);share.closest('.field').hidden=!smb;rootDir.placeholder=smb?(share.value.trim()?'共享内目录，/ 表示整个共享':'/ 表示 NAS 共享列表，需进入具体共享后操作'):'服务器绝对根目录';mode.parentElement.hidden=!ssh;if(!ssh)mode.value='password';const useKey=ssh&&mode.value==='key';d.classList.toggle('serverConnectionKeyMode',useKey);pwd.closest('.field').hidden=useKey;key.closest('.field').hidden=!useKey;pass.closest('.field').hidden=!useKey;hint.textContent=(protocol.value==='ftp'?'FTP 明文连接，仅用于可信网络。':ssh?'首次连接需确认服务器密钥。':smb?'共享名称留空时显示 NAS 共享列表。':'')+(publicCheck.checked?' 外链仅限已隔离根目录的账号。':'');hint.hidden=!hint.textContent.trim();}
  protocol.addEventListener('change',()=>{if(protocol.value==='webdav'&&existing){d.close();webdavHttpEdit(existing,refresh).catch(fail);return;}rootDir.value='/';sync(true);});mode.addEventListener('change',()=>sync());share.addEventListener('input',()=>sync());publicCheck.addEventListener('change',()=>sync());sync();
  const testArea=el('div',undefined,'serverTestArea serverConnectionTestArea'),testStatus=el('span','未检测','serverTestStatus muted');testStatus.setAttribute('role','status');testStatus.setAttribute('aria-live','polite');
  const fields=[name,group,description,protocol,host,port,user,mode,pwd,key,pass,rootDir,share,timeout,publicCheck];let busy=false,verified=null;
  function readConfig(testing=false){
    const config={group:group.value.trim(),description:description.value.trim(),label:name.value.trim()||(testing?host.value.trim():''),protocol:protocol.value,host:host.value.trim(),port:Number(port.value),username:user.value,root:rootDir.value.trim(),timeout:Number(timeout.value),auth_mode:mode.value,public_links:publicCheck.checked,category,share:protocol.value==='smb'?share.value.trim():'',...(opts.webdavProfile||existing?.webdav_profile?{webdav_profile:opts.webdavProfile||existing.webdav_profile}:{})};
    if(!config.label||!config.host||!config.username)throw Error('请填写连接名称、主机地址和用户名');if(config.protocol==='smb'&&!config.share&&config.root!=='/'){rootDir.setAttribute('aria-invalid','true');rootDir.focus();throw Error('共享名称留空时，根目录请填写 /');}
    if(mode.value==='password'){if(pwd.value||!existing)config.password=pwd.value;}
    else {if(key.value||!existing)config.private_key=key.value;if(pass.value||!existing||key.value)config.passphrase=pass.value;}
    return config;
  }
  function connectionKey(config){const {label,group,description,public_links,...identity}=config;return JSON.stringify(identity);}
  function status(text,kind=''){testStatus.textContent=text;testStatus.className='serverTestStatus '+(kind?'tag '+kind:'muted');}
  function setBusy(value){busy=value;for(const field of fields)field.disabled=value;saveBtn.disabled=testBtn.disabled=value;const close=d.querySelector('.dialogWindowClose');if(close)close.disabled=value;}
  function invalidate(){verified=null;rootDir.removeAttribute('aria-invalid');status('配置已修改，可重新检测');error.hidden=true;}
  for(const field of fields)if(![name,group,description,publicCheck].includes(field)){field.addEventListener('input',invalidate);field.addEventListener('change',invalidate);}
  const args=existing?{id:existing.id}:{};
  const testBtn=button('检测连接',async()=>{if(busy)return;verified=null;error.hidden=true;let config;try{config=readConfig(true);}catch(e){status('请完善连接配置','warn');error.textContent=e.message;error.hidden=false;return;}setBusy(true);status('正在检测…');try{
    const r=await serverCheck('test_draft',{...args,config},config.host);
    if(!d.open)return;if(!r){status('已取消检测');return;}
    verified={key:connectionKey(config),fingerprint:r.fingerprint||'',sftp_ok:r.sftp_ok};if(r.sftp_ok===false){status('SSH 成功 · SFTP 不可用');error.textContent=r.message||'文件子系统不可用，仍可使用 SSH 终端';error.hidden=false;}else status(serverTestLabel(r),'good');
  }catch(e){if(d.open){status('检测失败','bad');error.textContent=e.message;error.hidden=false;}}finally{setBusy(false);}},'secondary serverTestButton');
  const saveBtn=button('保存',async()=>{if(busy)return;setBusy(true);error.hidden=true;try{
    const config=readConfig(),trusted=verified&&verified.key===connectionKey(config)&&verified.fingerprint;
    const r=await serverApi('save',{...args,config,...(trusted?{trust_fingerprint:trusted}:{})});
    d.close();await refresh(r.id);if(verified&&verified.key===connectionKey(config)){serverResults.set(r.id,verified.sftp_ok===false?['SSH 成功 · SFTP 不可用','muted']:['连接成功','good']);renderServers();}notice(webdavGroup?'WebDAV 连接组已保存':'服务器配置已保存');
  }catch(e){error.textContent=e.message;error.hidden=false;}finally{setBusy(false);}},'primary');
  testArea.append(testBtn,testStatus);
  d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});footer.classList.add('serverConnectionEditorFoot');footer.append(testArea,saveBtn);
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
   try{const r=await serverCheck('test',{id:c.id},c.host);if(r){if(r.sftp_ok===false){failed++;serverResults.set(c.id,['SSH 成功 · SFTP 不可用','muted']);}else{success++;serverResults.set(c.id,['连接成功','good']);}}else{cancelled++;serverResults.set(c.id,['已取消检测','muted']);}}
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
 const wrap=el('div',undefined,'termHostTableWrap'),table=el('table',undefined,'termHostTable'),head=el('thead'),tr=el('tr');const selectAll=el('input');selectAll.type='checkbox';selectAll.disabled=serverTestBusy||!visible.length;selectAll.checked=!!visible.length&&visible.every(c=>serverSelected.has(c.id));selectAll.indeterminate=!selectAll.checked&&visible.some(c=>serverSelected.has(c.id));selectAll.setAttribute('aria-label','选择当前页全部主机');selectAll.onchange=()=>{for(const c of visible)if(selectAll.checked)serverSelected.add(c.id);else serverSelected.delete(c.id);renderServers();};const checkHead=el('th');checkHead.append(selectAll);tr.append(checkHead);for(const [label,k] of [['名称','label'],['主机地址','host'],['用户名','username'],['端口','port'],['协议','protocol'],['分组','group'],['描述','description'],['根目录','root'],['状态','status']])tr.append(uiSortHeader(label,k,serverSort,renderServers,serverPage));tr.append(el('th','操作'));head.append(tr);table.append(head);const body=el('tbody');if(!visible.length){const row=el('tr'),cell=el('td','暂无数据','managementEmptyCell');cell.colSpan=11;row.append(cell);body.append(row);}for(const c of visible){const row=el('tr'),check=el('input'),td=el('td');check.type='checkbox';check.checked=serverSelected.has(c.id);check.disabled=serverTestBusy;check.setAttribute('aria-label','选择 '+c.label);check.onchange=()=>{if(check.checked)serverSelected.add(c.id);else serverSelected.delete(c.id);selectAll.checked=visible.every(x=>serverSelected.has(x.id));selectAll.indeterminate=!selectAll.checked&&visible.some(x=>serverSelected.has(x.id));updateServerSelection();};td.append(check);row.append(td);for(const v of [c.label,c.host,c.username,c.port,c.protocol.toUpperCase(),c.group||'未分组',c.description||'—',c.root])row.append(el('td',String(v)));const result=serverResults.get(c.id),status=el('td'),statusText=el('span',result?.[0]||(c.host_trusted?'已验证':'未检测'),'serverConnectionStatus '+(result?.[1]||''));statusText.title=statusText.textContent;status.append(statusText);row.append(status);const cell=el('td'),acts=el('div',undefined,'actions');const test=button('检测',()=>testServerHosts([c]),'secondary'),edit=button('编辑',()=>serverEdit(c,loadServers)),remove=button('删除',async()=>{if(await uiConfirm('删除连接 '+c.label+'？不会删除服务器文件。',{title:'删除主机',confirmText:'删除',tone:'danger'})){await serverApi('delete',{id:c.id,confirm:true});await loadServers();}},'danger');test.disabled=edit.disabled=remove.disabled=serverTestBusy;acts.append(test,edit,remove);if(c.protocol==='sftp')acts.append(button('连接',async()=>{await window.ipTerminal.refreshHosts();return window.ipTerminal.connectHost(c.id);}));cell.append(acts);row.append(cell);body.append(row);}table.append(body);wrap.append(table);content.append(wrap,listPager(rows.length,serverPage,renderServers));bindTableFit(table,serverPage.size);
}
async function loadServers(preferred){
  if(serverLoading)return;serverLoading=true;try{const r=await serverApi('list');serverEntries=(r.entries||[]).filter(c=>c.category!=='webdav');serverGroups=r.groups||[...new Set(serverEntries.map(c=>c.group).filter(Boolean))];for(const id of serverSelected)if(!serverEntries.some(c=>c.id===id))serverSelected.delete(id);serverSftp=r.sftp;serverLoaded=true;if(typeof preferred==='string'){serverSelection=preferred;serverResults.delete(preferred);}}catch(e){$('serverContent').textContent=e.message;return;}finally{serverLoading=false;}renderServers();
}
on('serverManage',()=>serverEdit(null,loadServers));on('serverBatchTest',()=>testServerHosts(serverEntries.filter(c=>serverSelected.has(c.id)),true));
on('serverRefresh',async()=>{const ids=[...serverSelected];if(!ids.length||!await uiConfirm('删除选中的 '+ids.length+' 个主机配置？不会删除远程文件。',{title:'删除主机',tone:'danger'}))return;for(const id of ids){await serverApi('delete',{id,confirm:true});serverSelected.delete(id);}await loadServers();});on('serverGroup',()=>groupManager('管理主机分组',{groups:()=>serverGroups,count:g=>serverEntries.filter(c=>(c.group||'')===g).length,selected:()=>serverSelected.size,change:async(operation,name,previous)=>{await serverApi('groups',{operation,name,previous,confirm:operation==='delete'});await loadServers();},assign:async group=>{for(const id of serverSelected)await serverApi('save',{id,config:{group}});await loadServers();}}));$('serverGroupFilter').addEventListener('change',()=>{serverPage.page=1;renderServers();});$('serverSearch').addEventListener('input',()=>{serverPage.page=1;renderServers();});renderServers();
async function pickServerSource(choose,current='',opts={}){
 const result=await serverApi('list'),hosts=(result.entries||[]).filter(c=>opts.aliasId?c.category==='webdav'&&c.id===opts.aliasId:c.category!=='webdav');if(!hosts.length)throw Error(opts.aliasId?'WebDAV 连接组不存在，请刷新':'请先添加服务器连接；SMB/FTP WebDAV 组请从 WebDAV 连接组选择');
 const old=String(current||'').match(/^server:\/\/([^/]+)\/(.*)$/),field=el('div',undefined,'pickerConnection'),host=el('select');
 for(const c of hosts){const o=el('option',c.label+' · '+c.protocol.toUpperCase());o.value=c.id;host.append(o);}
 if(old&&hosts.some(x=>x.id===old[1]))host.value=old[1];field.append(el('span',opts.aliasId?'WebDAV 连接组':'服务器','muted'),host);
 const endpoint=()=>({service:'server',profile_id:host.value,path:''});
 const picker=openSharedFilePicker({title:opts.aliasId?'选择 WebDAV 连接组文件':'选择服务器文件',subtitle:'选择 CSV、XLS、XLSX 或 XLSM 表格',extra:field,start:old&&old[1]===host.value?old[2].split('/').slice(0,-1).join('/'):'',allowed:x=>!x.directory&&/\.(csv|xls|xlsx|xlsm)$/i.test(x.name),list:path=>api('/api/storage/files',{action:'list',...endpoint(),path}),operate:operation=>api('/api/unified-sync',{action:'file',endpoint:endpoint(),operation}),onChoose:values=>choose('server://'+host.value+'/'+values[0].path,hosts.find(c=>c.id===host.value))});
 host.onchange=()=>picker.reset().catch(fail);
}

const webdavModes=[['webdav','WebDAV'],...webdavServerProtocols];
function webdavModeField(current,change){
 const wrap=el('label',undefined,'field webdavModeField'),select=el('select');
 wrap.append(el('span','连接方式'),select);select.setAttribute('aria-label','连接方式');
 for(const [v,title] of webdavModes){const o=el('option',title);o.value=v;select.append(o);}
 select.value=current;select.onchange=async()=>{const next=select.value;select.value=current;if(next===current)return;try{await change(next);}catch(e){fail(e);}};
 return wrap;
}
function webdavProtocolChooser(addHttp,refresh){
 const {d,body,footer}=editorModal('添加连接组','选择存储连接协议',false,'serverEditDialog'),list=el('div',undefined,'webdavProtocolChooser');
 const modes=webdavModes;
 for(const [protocol,label] of modes){const b=button('',async()=>{d.close();if(protocol==='webdav')return addHttp();await serverEdit(null,refresh,{category:'webdav',protocol});},'secondary');b.append(connectionEditorIcon(protocol),el('strong',label));list.append(b);}
 body.append(list);footer.append(button('关闭',()=>d.close()));
}
async function webdavFromHttp(id,protocol,refresh){
 await ensureSaved();
 const settings=profileSettings('webdav',id),key=profileKey('webdav',id),credentials=credentialValues[key]||{};
 let host='';try{host=new URL(settings.url||'').hostname;}catch(_){}
 await serverEdit(null,refresh,{category:'webdav',protocol,webdavProfile:id,seed:{label:settings.label||(id==='default'?'默认':id),host,username:credentials.username||'',timeout:Math.min(120,Number(settings.timeout)||30),root:'/'},credentials:{password:credentials.password||''}});
}
async function webdavHttpEdit(existing,refresh){
 await ensureSaved();
 const linked=existing.webdav_profile,settings=linked?profileSettings('webdav',linked):{},credentials=linked?credentialValues[profileKey('webdav',linked)]||{}:await serverApi('credentials',{id:existing.id});
 const {d,body,footer}=editorModal('编辑 WebDAV 连接组','',false,'serverEditDialog');
 const section=connectionEditorLayout(d,body,'webdav'),form=section('连接信息','connection');
 const label=serverField(form,'组名称','label','text',existing.label);
 const protocol=serverField(form,'连接协议','protocol','select','webdav',webdavModes);
 protocol.addEventListener('change',()=>{if(protocol.value!=='webdav'){d.close();serverEdit(existing,refresh,{protocol:protocol.value}).catch(fail);}});
 const url=serverField(form,'WebDAV 根地址','url','text',settings.url||'http://'+existing.host);
 url.placeholder='http://NAS:端口/';url.setAttribute('inputmode','url');
 const auth=section('身份认证','auth');
 const user=serverField(auth,'WebDAV 账号','username','text',credentials.username??existing.username),pwd=serverField(auth,'WebDAV 密码','password','password',credentials.password||'');
 serverSecret(pwd,'请输入密码');
 const options=section('连接选项','scope');
 const timeout=serverField(options,'请求超时（秒）','timeout','number',settings.timeout||existing.timeout||30),limit=serverField(options,'最大下载 GB','max_download_gb','number',settings.max_download_gb??5),verify=connectionEditorToggle(options,'验证 TLS 证书','verify_ssl',settings.verify_ssl!==false,true);
 timeout.min='1';timeout.max='300';limit.min='0';
 const {error}=connectionEditorFeedback(body);
 const testArea=el('div',undefined,'serverTestArea serverConnectionTestArea'),status=el('span','未检测','serverTestStatus muted');
 status.setAttribute('role','status');status.setAttribute('aria-live','polite');
 function show(text,kind=''){status.textContent=text;status.className='serverTestStatus '+(kind?'tag '+kind:'muted');}
 function config(){return {label:label.value.trim(),url:url.value.trim(),username:user.value,password:pwd.value,timeout:Number(timeout.value),verify_ssl:verify.checked,max_download_gb:Number(limit.value)};}
 let busy=false;const fields=[label,protocol,url,user,pwd,timeout,limit,verify];
 function working(value){busy=value;fields.forEach(x=>x.disabled=value);save.disabled=test.disabled=value;const close=d.querySelector('.dialogWindowClose');if(close)close.disabled=value;}
 for(const field of fields){field.addEventListener('input',()=>{show('配置已修改，可重新检测');error.hidden=true;});field.addEventListener('change',()=>{show('配置已修改，可重新检测');error.hidden=true;});}
 const test=button('检测连接',async()=>{if(busy)return;working(true);error.hidden=true;show('检测中…');try{const c=config(),r=await api('/api/test-connection',{service:'webdav',profile_id:linked||'default',config:{webdav:c,tasks:[]},credentials:{webdav:{username:c.username,password:c.password}}});if(r.ok)show('连接成功','good');else{show('检测失败','bad');error.textContent=(r.checks||[]).map(x=>x.detail).join('；')||'连接检测未通过';error.hidden=false;}}catch(e){show('检测失败','bad');error.textContent=e.message;error.hidden=false;}finally{working(false);}},'secondary serverTestButton');
 const save=button('保存',async()=>{if(busy)return;working(true);error.hidden=true;try{await ensureSaved();const r=await serverApi('to_webdav',{id:existing.id,revision,config:config()});d.close();activeProfiles.webdav=r.profile_id;sessionWrite('activeProfiles',JSON.stringify(activeProfiles));await load(true);notice('连接方式已切换为 WebDAV');}catch(e){error.textContent=e.message;error.hidden=false;}finally{working(false);}},'primary');
 d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});testArea.append(test,status);footer.classList.add('serverConnectionEditorFoot');footer.append(testArea,save);
}
function webdavProtocolPanel(panel,preferred,id,settings,switchTo){
 const tabs=panel.querySelector('.profileTabList'),grid=panel.querySelector('.formgrid');
 const section=el('section',undefined,'configCard webdavProtocolConnections'),list=el('div',undefined,'configCardFields');section.append(list);section.hidden=true;panel.append(section);
 const reload=async(next)=>{
  if(next){const fresh=await serverApi('list');const entry=(fresh.entries||[]).find(c=>c.id===next);activeProfiles.webdav=entry?.webdav_profile||'server:'+next;sessionWrite('activeProfiles',JSON.stringify(activeProfiles));}
  if(panel.isConnected)panel.replaceWith(connectionGroupPanel('webdav'));
  else {const current=document.querySelector('[data-profile-service="webdav"]');if(current)current.replaceWith(connectionGroupPanel('webdav'));}
 };
 const refresh=async(next)=>{
  if(next)return reload(next);
  if(!section.isConnected)return;
  try{
   const r=await serverApi('list'),entries=r.entries||[];if(!section.isConnected)return;
   const aliases=entries.filter(c=>c.category==='webdav');
   window.dispatchEvent(new CustomEvent('ipServerConnectionsChanged',{detail:entries}));
   for(const old of tabs.querySelectorAll('[data-webdav-alias]'))old.remove();
   for(const tab of tabs.querySelectorAll('[data-profile-tab]'))tab.hidden=false;
   let selected=aliases.find(c=>'server:'+c.id===preferred)||aliases.find(c=>c.webdav_profile===id&&(id===preferred||preferred?.startsWith('server:')));
   for(const c of aliases){
    const linked=c.webdav_profile,original=linked?[...tabs.children].find(t=>t.dataset.profileTab===linked):null;
    if(original)original.hidden=true;
    const tab=button(c.label,()=>switchTo(linked||'server:'+c.id),'profileTab'+(selected?.id===c.id?' active':''));tab.dataset.webdavAlias=c.id;tab.setAttribute('aria-pressed',String(selected?.id===c.id));tab.title=c.label+' · '+c.protocol.toUpperCase();if(original)original.after(tab);else tabs.append(tab);
   }
   if(!selected){section.hidden=true;if(!grid.isConnected)section.before(grid);grid.hidden=false;return;}
   activeProfiles.webdav=selected.webdav_profile||'server:'+selected.id;sessionWrite('activeProfiles',JSON.stringify(activeProfiles));
   for(const tab of tabs.querySelectorAll('[data-profile-tab]')){tab.classList.remove('active');tab.setAttribute('aria-pressed','false');}
   const c=selected,overview=el('div',undefined,'webdavConnectionOverview');
   function glyph(name,cls=''){
    const paths={server:'M4 4h16v6H4z M4 14h16v6H4z M7 7h.01M7 17h.01M11 7h6M11 17h6',shield:'M12 3l8 3v6c0 5-3.5 8-8 10-4.5-2-8-5-8-10V6z M9 12l2 2 4-4',folder:'M3 6h7l2 2h9v11H3z',monitor:'M4 5h16v11H4z M8 20h8 M12 16v4'};
    const wrap=el('span',undefined,cls),svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');path.setAttribute('d',paths[name]);svg.append(path);wrap.append(svg);return wrap;
   }
   const hero=el('article',undefined,'webdavConnectionDetail webdavConnectionHero'),identity=el('div',undefined,'webdavConnectionIdentity'),heading=el('div',undefined,'webdavConnectionName'),title=el('h3',c.label);
   title.title=c.label;heading.append(el('small','连接组','muted'),title);identity.append(glyph('server','webdavConnectionIcon'),heading);
   const endpoint=el('div',undefined,'webdavConnectionEndpoint'),address=el('div',undefined,'webdavConnectionAddress');
   const host=el('strong',c.host);host.title=c.host;const port=el('span',':'+c.port,'webdavConnectionPort');port.title='端口 '+c.port;
   address.append(host,port);endpoint.append(el('span','连接地址','webdavConnectionEyebrow'),address);
   const timeout=el('div',undefined,'webdavConnectionTimeout');timeout.append(el('span','连接超时'),el('strong',(c.timeout||30)+' 秒'));
   hero.append(identity,endpoint,timeout);
   const main=el('div',undefined,'webdavConnectionMain'),head=el('div',undefined,'webdavConnectionHeader'),status=el('span','未检测','webdavConnectionStatus');
   status.dataset.state='idle';status.setAttribute('role','status');status.setAttribute('aria-live','polite');
   const mode=webdavModeField(c.protocol,next=>next==='webdav'?webdavHttpEdit(c,reload):serverEdit(c,reload,{protocol:next}));
   const actions=el('div',undefined,'actions webdavConnectionActions');
   function setStatus(state,label){status.dataset.state=state;status.textContent=label;}
   const check=button('检测连接',async()=>{
    check.disabled=true;setStatus('pending','检测中');
    try{const result=await serverCheck('test',{id:c.id},c.host);if(result){setStatus('good','连接正常');notice(serverTestLabel(result));}else setStatus('idle','未检测');}
    catch(e){setStatus('bad','检测失败');throw e;}
    finally{check.disabled=false;}
   });
   actions.append(check,button('编辑连接',()=>serverEdit(c,reload),'primary'));
   if(!c.webdav_profile)actions.append(button('删除此组',async()=>{
    if(await uiConfirm('删除连接组「'+c.label+'」？不会删除 NAS 文件。',{title:'删除连接组',confirmText:'删除',tone:'danger'})){await serverApi('delete',{id:c.id,confirm:true});switchTo('default');}
   },'danger'));
   head.append(status,mode,actions);
   const details=el('div',undefined,'webdavConnectionDetails');
   function statePill(value,enabled){const badge=el('span',value,'webdavConnectionValuePill');badge.dataset.active=String(enabled);return badge;}
   function card(title,icon,items){
    const article=el('article',undefined,'webdavConnectionDetail webdavConnectionInfo'),top=el('div',undefined,'webdavConnectionDetailHead'),dl=el('dl');
    top.append(glyph(icon,'webdavConnectionDetailIcon'),el('h3',title));article.append(top,dl);
    for(const [label,value,style] of items){const row=el('div',undefined,'webdavConnectionDetailRow'),v=el('dd');if(value instanceof Node)v.append(value);else v.textContent=String(value??'—');if(style)v.classList.add(style);v.title=v.textContent;row.append(el('dt',label),v);dl.append(row);}
    return article;
   }
   details.append(
    card('身份认证','shield',[['账号',c.username],['密码',statePill(c.has_password?'已保存':'未设置',c.has_password)]]),
    card('访问范围','folder',[...(c.protocol==='smb'?[['共享名称',c.share||'全部可访问共享']]:[]),['根目录',c.root||'/','webdavConnectionPath'],['外链分享',statePill(c.public_links?'已启用':'未启用',c.public_links)]])
   );
   main.append(head,details);overview.append(hero,main);list.replaceChildren(overview);section.hidden=false;
   // Keep the original HTTP settings and credentials stored for switching back
   // or existing table tasks; do not show duplicate settings underneath NAS.
   grid.remove();
  }catch(e){if(section.isConnected){section.hidden=false;list.replaceChildren(el('small',e.message,'errorText'));}}
 };
 requestAnimationFrame(()=>refresh());return refresh;
}
