'use strict';
// Four compact settings entrances; bodies retain their existing controls and IDs.
const settingsToolTargets={monitor:'monitorTool',editor:'editorTool',advanced:'advancedPanel',update:'systemUpdatePanel'};
let activeSettingsTool='';
function selectSettingsTool(key){
  activeSettingsTool=activeSettingsTool===key?'':key;
  for(const [name,id] of Object.entries(settingsToolTargets)) $(id).hidden=name!==activeSettingsTool;
  for(const b of $('settingsToolGrid').querySelectorAll('button')){
    const active=b.dataset.tool===activeSettingsTool;
    b.classList.toggle('active',active);b.setAttribute('aria-expanded',String(active));
  }
}
for(const b of $('settingsToolGrid').querySelectorAll('button')){
  b.setAttribute('aria-controls',settingsToolTargets[b.dataset.tool]);
  b.addEventListener('click',()=>selectSettingsTool(b.dataset.tool));
}
selectSettingsTool('');
const serverApi=(action,extra={})=>api('/api/server-connections',{action,...extra});
function serverField(form,label,key,type,value){
  const wrap=el('label',undefined,'field');wrap.append(el('span',label));const i=el(type==='textarea'?'textarea':type==='select'?'select':'input');i.name=key;
  if(type==='select'){for(const [v,t] of [['sftp','SFTP（SSH）'],['ftps','FTPS（显式 TLS）'],['ftp','FTP（明文）']]){const opt=el('option',t);opt.value=v;i.append(opt);}}
  else if(type!=='textarea')i.type=type;
  i.value=value??'';wrap.append(i);form.append(wrap);return i;
}
function serverEdit(existing,refresh){
  const {d,body,footer}=editorModal(existing?'编辑服务器':'添加服务器','保存后可在文件管理中选择此连接');
  const form=el('div',undefined,'serverFields');body.append(form);
  const name=serverField(form,'名称','label','text',existing?.label);
  const protocol=serverField(form,'协议','protocol','select',existing?.protocol||'sftp');
  const host=serverField(form,'主机 / IP','host','text',existing?.host);
  const port=serverField(form,'端口','port','number',existing?.port||22);
  const user=serverField(form,'用户名','username','text',existing?.username);
  const pwd=serverField(form,existing?.has_password?'密码（留空保留）':'密码','password','password','');
  const rootDir=serverField(form,'授权根目录','root','text',existing?.root||'/');
  const timeout=serverField(form,'超时（秒）','timeout','number',existing?.timeout||30);
  const fingerprint=serverField(form,'SSH 主机 SHA256 指纹','fingerprint','text',existing?.fingerprint);fingerprint.placeholder='SHA256:…';
  const key=serverField(form,existing?.has_key?'SSH 私钥（留空保留）':'SSH 私钥（可选）','private_key','textarea','');
  const pass=serverField(form,existing?.has_passphrase?'私钥口令（留空保留）':'私钥口令（可选）','passphrase','password','');
  const hint=el('p','','muted');body.append(hint);
  const publicLink=el('label',undefined,'check'),publicCheck=el('input');publicCheck.type='checkbox';publicCheck.checked=!!existing?.public_links;publicLink.append(publicCheck,el('span','允许外链分享与外部播放（仅限已隔离根目录的专用账号）'));body.append(publicLink);
  const clear=el('label',undefined,'check');const clearCheck=el('input');clearCheck.type='checkbox';clear.append(clearCheck,el('span','清除原密码及私钥（仅保留新填写值）'));if(existing)body.append(clear);
  function sync(reset=false){if(reset)port.value=protocol.value==='sftp'?22:21;for(const i of [fingerprint,key,pass])i.parentElement.hidden=protocol.value!=='sftp';hint.textContent=protocol.value==='sftp'?'核对服务器 SSH 主机指纹后填写；依赖自动准备。':protocol.value==='ftp'?'FTP 不加密，请仅用于可信内网。建议使用根目录受限的独立账号。':'FTPS 验证 TLS 证书。请使用根目录受限的独立账号。';}
  protocol.addEventListener('change',()=>sync(true));sync();
  const saveBtn=button('保存',async()=>{saveBtn.disabled=true;try{
    const config={label:name.value.trim(),protocol:protocol.value,host:host.value.trim(),port:Number(port.value),username:user.value,root:rootDir.value.trim(),timeout:Number(timeout.value),fingerprint:fingerprint.value.trim(),public_links:publicCheck.checked};
    for(const i of [pwd,key,pass])if(i.value||!existing||clearCheck.checked)config[i.name]=i.value;
    await serverApi('save',{...(existing?{id:existing.id}:{}),config});d.close();await refresh();notice('服务器配置已保存');
  }catch(e){hint.textContent=e.message;hint.classList.add('errorText');}finally{saveBtn.disabled=false;}},'primary');footer.append(saveBtn);
}
async function openServerSettings(){
  const {d,body,footer}=editorModal('服务器管理','FTP / FTPS / SFTP');
  const status=el('p','正在读取…','muted'),list=el('div',undefined,'serverList');body.append(status,list);
  async function refresh(){
    try{const r=await serverApi('list');status.textContent='SFTP 组件：'+({ready:'已就绪',missing:'未安装（按需自动安装）',installing:'正在安装',error:'安装失败，可重试'}[r.sftp]||'未知');list.replaceChildren();
      if(!r.entries.length)list.append(el('p','尚未添加服务器','muted'));
      for(const c of r.entries){const row=el('div',undefined,'serverRow'),info=el('div'),actions=el('div',undefined,'actions');info.append(el('strong',c.label),el('small',c.protocol.toUpperCase()+' · '+c.host+':'+c.port+' · '+c.root,'muted'));row.append(info,actions);
        const test=button('测试',async()=>{test.disabled=true;status.textContent='正在测试 '+c.label+'…';try{const q=await serverApi('test',{id:c.id});status.textContent='连接成功 · '+q.count+' 项';}catch(e){status.textContent=e.message;}finally{test.disabled=false;}},'secondary');actions.append(test,button('编辑',()=>serverEdit(c,refresh)),button('删除',async()=>{if(await uiConfirm('删除连接 '+c.label+'？不会删除服务器文件。',{title:'删除服务器',confirmText:'删除',tone:'danger'})){await serverApi('delete',{id:c.id,confirm:true});await refresh();}},'danger'));list.append(row);
      }
    }catch(e){status.textContent=e.message;}
  }
  footer.append(button('刷新状态',refresh),button('准备 SFTP',async()=>{await serverApi('prepare');await refresh();}),button('添加服务器',()=>serverEdit(null,refresh),'primary'));await refresh();
}
on('serverManage',openServerSettings);
async function pickServerSource(choose){
  const {d,body,footer}=editorModal('选择服务器文件','选择 CSV、XLS、XLSX 或 XLSM 表格');
  const select=el('select'),nav=el('div',undefined,'actions'),list=el('div',undefined,'serverList'),msg=el('p','正在读取服务器…','muted');body.append(select,nav,msg,list);
  let folder='',generation=0;
  async function load(p){const id=select.value,seq=++generation;folder=p;nav.replaceChildren(button('根目录',()=>load('')),button('上一级',()=>load(p.includes('/')?p.slice(0,p.lastIndexOf('/')):'')),el('span','/'+p,'muted'));list.replaceChildren();msg.textContent='正在读取…';try{const r=await api('/api/storage/files',{action:'list',service:'server',profile_id:id,path:p});if(seq!==generation||!d.open)return;for(const x of r.entries||[]){if(!x.directory&&!/\.(csv|xls|xlsx|xlsm)$/i.test(x.name))continue;const b=button((x.directory?'▸ ':'')+x.name,()=>x.directory?load(x.path):(choose('server://'+id+'/'+x.path),d.close()),'secondary');list.append(b);}msg.textContent=list.children.length?'':'此目录无可选表格';}catch(e){if(seq===generation)msg.textContent=e.message;}}
  footer.append(button('关闭',()=>d.close()));const r=await serverApi('list');for(const c of r.entries){const o=el('option',c.label+' · '+c.protocol.toUpperCase());o.value=c.id;select.append(o);}if(!r.entries.length){msg.textContent='请先添加服务器';return;}select.addEventListener('change',()=>load(''));await load('');
}
