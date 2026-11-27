'use strict';
const settingsToolTargets={monitor:'monitorTool',advanced:'advancedPanel',update:'systemUpdatePanel'};
const settingsToolTitles={monitor:'监控策略',advanced:'高级配置',update:'在线更新'};
let settingsToolDialog=null;
async function selectSettingsTool(key){
  if(settingsToolDialog?.open)return;
  if(key==='editor')return editorSettings();
  const panel=$(settingsToolTargets[key]);if(!panel)return;
  const {d,body,footer}=editorModal(settingsToolTitles[key],'');
  d.classList.add('settingsToolDialog');d.dataset.tool=key;settingsToolDialog=d;
  const trigger=$('settingsToolGrid').querySelector('[data-tool="'+key+'"]');
  trigger.setAttribute('aria-expanded','true');trigger.classList.add('active');
  body.append(panel);footer.append(button('完成',()=>d.close(),'primary'));
  d.addEventListener('close',()=>{
    $('settingsToolBody').append(panel);settingsToolDialog=null;trigger.setAttribute('aria-expanded','false');trigger.classList.remove('active');trigger.focus({preventScroll:true});editingConfigField=null;queueAutoSave();
  },{once:true});
  if(key==='update')refreshSystemUpdate();
}
for(const b of $('settingsToolGrid').querySelectorAll('button')){
  b.setAttribute('aria-haspopup','dialog');b.setAttribute('aria-expanded','false');
  b.addEventListener('click',()=>Promise.resolve(selectSettingsTool(b.dataset.tool)).catch(fail));
}
const serverApi=(action,extra={})=>api('/api/server-connections',{action,...extra});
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
function serverEdit(existing,refresh){
  const {d,body,footer}=editorModal(existing?'编辑服务器':'添加服务器','');d.classList.add('serverEditDialog');
  function section(title){const card=el('section',undefined,'externalEditorCard serverFormCard'),grid=el('div',undefined,'serverFields');card.append(el('h3',title),grid);body.append(card);return grid;}
  const form=section('连接信息');
  const name=serverField(form,'连接名称','label','text',existing?.label);name.placeholder='例如：家庭服务器';
  const protocol=serverField(form,'连接协议','protocol','select',existing?.protocol||'sftp',serverProtocols);
  const host=serverField(form,'主机地址','host','text',existing?.host);host.placeholder='IP 地址或域名';
  const port=serverField(form,'端口','port','number',existing?.port||22);port.min='1';port.max='65535';
  const auth=section('身份认证');
  const user=serverField(auth,'用户名','username','text',existing?.username);
  const mode=serverField(auth,'登录方式','auth_mode','select',existing?.auth_mode||'password',[['password','账号密码'],['key','SSH 私钥']]);
  const pwd=serverField(auth,'密码','password','password','');serverSecret(pwd,existing?.has_password?'已保存 · 留空保留':'请输入密码');
  const key=serverField(auth,'SSH 私钥','private_key','textarea','');key.placeholder=existing?.has_key?'已保存 · 留空保留':'粘贴 SSH 私钥内容';
  const pass=serverField(auth,'私钥口令（可选）','passphrase','password','');serverSecret(pass,existing?.has_passphrase?'已保存 · 留空保留':'未设置可留空');
  const options=section('访问范围');
  const rootDir=serverField(options,'根目录','root','text',existing?.root||'/');
  const timeout=serverField(options,'连接超时（秒）','timeout','number',existing?.timeout||30);timeout.min='3';timeout.max='120';
  const publicLink=el('label',undefined,'check serverWide'),publicCheck=el('input');publicCheck.type='checkbox';publicCheck.checked=!!existing?.public_links;publicLink.append(publicCheck,el('span','允许外链分享与外部播放'));options.append(publicLink);
  const hint=el('p','','muted serverFormHint');body.append(hint);const error=el('p','','errorText');error.setAttribute('role','alert');error.hidden=true;body.append(error);
  function sync(reset=false){if(reset)port.value=protocol.value==='sftp'?22:21;const ssh=protocol.value==='sftp';mode.parentElement.hidden=!ssh;if(!ssh)mode.value='password';const useKey=ssh&&mode.value==='key';pwd.closest('.field').hidden=useKey;key.parentElement.hidden=!useKey;pass.closest('.field').hidden=!useKey;hint.textContent=(protocol.value==='ftp'?'FTP 为明文协议，仅用于可信网络。':ssh?'首次检测连接时确认信任服务器。':'FTPS 自动验证 TLS 证书。')+(publicCheck.checked?' 分享仅限根目录已隔离的账号。':'');}
  protocol.addEventListener('change',()=>sync(true));mode.addEventListener('change',()=>sync());publicCheck.addEventListener('change',()=>sync());sync();
  let busy=false;const saveBtn=button('保存',async()=>{if(busy)return;busy=true;saveBtn.disabled=true;error.hidden=true;try{
    const config={label:name.value.trim(),protocol:protocol.value,host:host.value.trim(),port:Number(port.value),username:user.value,root:rootDir.value.trim(),timeout:Number(timeout.value),auth_mode:mode.value,public_links:publicCheck.checked};
    if(!config.label||!config.host||!config.username)throw Error('请填写连接名称、主机地址和用户名');
    if(mode.value==='password'){if(pwd.value||!existing)config.password=pwd.value;}
    else {if(key.value||!existing)config.private_key=key.value;if(pass.value||!existing||key.value)config.passphrase=pass.value;}
    const r=await serverApi('save',{...(existing?{id:existing.id}:{}),config});d.close();await refresh(r.id);notice('服务器配置已保存');
  }catch(e){error.textContent=e.message;error.hidden=false;}finally{busy=false;saveBtn.disabled=false;}},'primary');
  d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});footer.append(button('取消',()=>{if(!busy)d.close();},'secondary'),saveBtn);
}
let serverSelection='',serverEntries=[],serverLoading=false,serverLoaded=false,serverSftp='',serverTestBusy=false;
const serverResults=new Map();
function renderServers(){
  const tabs=$('serverTabs'),content=$('serverContent'),status=$('serverStatus');tabs.replaceChildren();content.replaceChildren();
  if(!serverEntries.some(c=>c.id===serverSelection))serverSelection=serverEntries[0]?.id||'';
  $('serverSummary').textContent=serverEntries.length?serverEntries.length+' 个连接 · FTP / FTPS / SFTP':'FTP / FTPS / SFTP';
  for(const c of serverEntries){const b=button(c.label,()=>{serverSelection=c.id;renderServers();},'profileTab'+(c.id===serverSelection?' active':''));b.setAttribute('aria-pressed',String(c.id===serverSelection));tabs.append(b);}
  const c=serverEntries.find(c=>c.id===serverSelection);
  if(!c){content.append(el('div',serverLoading?'正在读取连接…':serverLoaded?'尚未添加服务器':'展开后读取服务器连接','serverEmpty muted'));status.textContent='未检测';status.className='tag connectionStatus';return;}
  const grid=el('div',undefined,'serverOverview');
  const items=[['连接协议',c.protocol.toUpperCase()],['主机地址',c.host+':'+c.port],['用户名',c.username],['根目录',c.root],['登录方式',c.auth_mode==='key'?'SSH 私钥':'账号密码'],['外链分享',c.public_links?'已启用':'未启用']];
  for(const [label,value] of items){const x=el('div',undefined,'serverOverviewItem');x.append(el('span',label),el('strong',value));grid.append(x);}content.append(grid);
  const actions=el('div',undefined,'serverControls actions');
  const test=button('检测连接',async()=>{
    if(serverTestBusy)return;serverTestBusy=true;serverResults.set(c.id,['检测中','busy']);renderServers();
    try{let r=await serverApi('test',{id:c.id});if(r.trust_required){const ok=await uiConfirm('首次连接 '+c.host+'，请确认服务器身份。主机密钥：'+r.fingerprint+'。确认后将记住此密钥，变化时拒绝连接。',{title:'信任此服务器？',confirmText:'信任并连接',tone:'warning'});if(!ok){serverResults.delete(c.id);return;}r=await serverApi('test',{id:c.id,trust_fingerprint:r.fingerprint});}serverResults.set(c.id,['连接成功 · '+r.count+' 项','good']);}
    catch(e){serverResults.set(c.id,[e.message,'bad']);}finally{serverTestBusy=false;renderServers();}
  },'secondary');test.disabled=serverTestBusy;actions.append(test,button('编辑',()=>serverEdit(c,loadServers),'secondary'),button('删除',async()=>{if(await uiConfirm('删除连接 '+c.label+'？不会删除服务器文件。',{title:'删除服务器',confirmText:'删除',tone:'danger'})){await serverApi('delete',{id:c.id,confirm:true});await loadServers();}},'danger'));
  content.append(actions);
  if(c.protocol==='sftp'&&serverSftp!=='ready'){const dep=el('div',undefined,'serverDep');dep.append(el('span','SFTP 组件 · '+({installing:'准备中',error:'安装失败',missing:'待准备'}[serverSftp]||'待准备'),'muted'),button('重试 / 刷新',async()=>{await serverApi('prepare');await loadServers();},'secondary'));content.append(dep);}
  const [label,tone]=serverResults.get(c.id)||['未检测',''];status.textContent=label;status.className='tag connectionStatus '+tone;
}
async function loadServers(preferred){
  if(serverLoading)return;serverLoading=true;try{const r=await serverApi('list');serverEntries=r.entries||[];serverSftp=r.sftp;serverLoaded=true;if(typeof preferred==='string'){serverSelection=preferred;serverResults.delete(preferred);}}catch(e){$('serverContent').textContent=e.message;return;}finally{serverLoading=false;}renderServers();
}
on('serverManage',()=>serverEdit(null,loadServers));
on('serverToggle',()=>{const body=$('serverBody'),hidden=!body.hidden;body.hidden=hidden;$('serverPanel').classList.toggle('settingsCollapsed',hidden);$('serverToggle').setAttribute('aria-expanded',String(!hidden));$('serverToggle').firstElementChild.textContent=hidden?'展开':'收起';if(!hidden)loadServers();});
for(const b of document.querySelectorAll('[data-view=settings]'))b.addEventListener('click',()=>loadServers());
renderServers();if(activeView==='settings')loadServers();
// A restored settings page may be selected asynchronously by the initial configuration load.
new MutationObserver(()=>{if(!$('settings').hidden&&!serverLoaded&&!serverLoading)loadServers();}).observe($('settings'),{attributes:true,attributeFilter:['hidden']});
async function pickServerSource(choose){
  const {d,body,footer}=editorModal('选择服务器文件','选择 CSV、XLS、XLSX 或 XLSM 表格');
  const select=el('select'),nav=el('div',undefined,'actions'),list=el('div',undefined,'serverList'),msg=el('p','正在读取服务器…','muted');body.append(select,nav,msg,list);
  let folder='',generation=0;
  async function load(p){const id=select.value,seq=++generation;folder=p;nav.replaceChildren(button('根目录',()=>load('')),button('上一级',()=>load(p.includes('/')?p.slice(0,p.lastIndexOf('/')):'')),el('span','/'+p,'muted'));list.replaceChildren();msg.textContent='正在读取…';try{const r=await api('/api/storage/files',{action:'list',service:'server',profile_id:id,path:p});if(seq!==generation||!d.open)return;for(const x of r.entries||[]){if(!x.directory&&!/\.(csv|xls|xlsx|xlsm)$/i.test(x.name))continue;const b=button((x.directory?'▸ ':'')+x.name,()=>x.directory?load(x.path):(choose('server://'+id+'/'+x.path),d.close()),'secondary');list.append(b);}msg.textContent=list.children.length?'':'此目录无可选表格';}catch(e){if(seq===generation)msg.textContent=e.message;}}
  footer.append(button('关闭',()=>d.close()));const r=await serverApi('list');for(const c of r.entries){const o=el('option',c.label+' · '+c.protocol.toUpperCase());o.value=c.id;select.append(o);}if(!r.entries.length){msg.textContent='请先添加服务器';return;}select.addEventListener('change',()=>load(''));await load('');
}
