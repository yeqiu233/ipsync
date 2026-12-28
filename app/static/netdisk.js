/* Native netdisk connections: secrets never appear in connection listings. */
const netdiskNames={baidu:'百度网盘',tianyi:'天翼云盘',quark:'夸克网盘'};
const netdiskRoots={baidu:'/',tianyi:'-11',quark:'0'};
const netdiskCall=(action,extra={})=>api('/api/netdisk',{action,...extra});
let netdiskEntries=[];
async function loadNetdisks(){
 const r=await netdiskCall('connections');netdiskEntries=r.entries||[];
 const box=$('netdiskConnections');box.replaceChildren();
 if(!netdiskEntries.length){box.append(el('p','暂无网盘连接。添加一个已授权账号后，即可直接打开文件。','muted'));return;}
 for(const x of netdiskEntries){
  const row=el('div',undefined,'fmShareRow'),info=el('div'),actions=el('div',undefined,'actions');
  info.append(el('strong',x.label),el('small',netdiskNames[x.provider]+' · 根目录 '+x.root+' · '+(x.has_credential?'已保存授权':'未授权'),'muted'));
  actions.append(button('打开文件',()=>openNetdiskFiles(x.id),'primary'),button('测试连接',async()=>{const r=await netdiskCall('test',{id:x.id});notice('连接成功 · 根目录 '+r.count+' 项');}),button('编辑',()=>netdiskEdit(x)));
  if(x.provider==='baidu'&&x.has_refresh&&x.has_client_secret)actions.append(button('刷新令牌',async()=>{await netdiskCall('refresh_token',{id:x.id});notice('Access Token 已更新');await loadNetdisks();}));
  actions.append(button('移除连接',async()=>{if(!await uiConfirm('仅移除 IP Sync 中的连接配置，不删除网盘文件。',{title:'移除 '+x.label,confirmText:'移除',tone:'warning'}))return;await netdiskCall('remove_connection',{id:x.id,confirm:true});await loadNetdisks();}));
  row.append(info,actions);box.append(row);
 }
}
function netdiskEdit(existing=null){
 const {d,body,footer}=editorModal(existing?'编辑网盘连接':'添加网盘连接','凭据保存在当前 IP Sync 服务端，请勿在聊天中发送。',false,'netdiskDialog');
 const fields=el('div',undefined,'netdiskForm');
 function field(label,type,value='',placeholder=''){
  const wrap=el('label',undefined,'field'),input=type==='select'?el('select'):el('input');if(type!=='select'){input.type=type;input.value=value;input.placeholder=placeholder;input.autocomplete='off';}wrap.append(el('span',label),input);fields.append(wrap);return {wrap,input};
 }
 const provider=field('网盘类型','select'),label=field('连接名称','text',existing?.label||''),root=field('根目录 / 文件夹 ID','text',existing?.root||'/');
 for(const [v,t] of Object.entries(netdiskNames)){const o=el('option',t);o.value=v;provider.input.append(o);}
 provider.input.value=existing?.provider||'baidu';provider.input.disabled=!!existing;
 const credential=field('登录凭据','password','',existing?.has_credential?'已保存，留空不变':'');
 const refresh=field('Refresh Token（可选）','password','',existing?.has_refresh?'已保存，留空不变':'');
 const key=field('App Key / Client ID（可选）','text',existing?.client_id||''),secret=field('Secret Key（可选）','password','',existing?.has_client_secret?'已保存，留空不变':'');
 const tip=el('p','','muted'),link=el('a','打开授权或登录页面');link.target='_blank';link.rel='noopener noreferrer';
 function update(reset=false){
  const v=provider.input.value,baidu=v==='baidu';if(reset)root.input.value=netdiskRoots[v];
  credential.wrap.firstChild.textContent=baidu?'Access Token':'网页 Cookie';
  for(const x of [refresh,key,secret])x.wrap.hidden=!baidu;
  tip.textContent=baidu?'在百度网盘开放平台取得 Access Token；如果有应用专属授权目录，请填写该目录。可选填 Refresh Token 与应用密钥以手动续期。':'先在网盘官网登录（如有验证请自行完成），从该站点文件列表请求的 Cookie 请求头复制完整值。网页接口可能随平台调整，失效时需重新登录更新 Cookie。';
  link.href=baidu?'https://pan.baidu.com/union/':v==='tianyi'?'https://cloud.189.cn/':'https://pan.quark.cn/';
 }
 provider.input.onchange=()=>update(true);update();
 body.append(fields,tip,link);
 const ok=button('保存连接',async()=>{if(ok.disabled)return;ok.disabled=true;try{await netdiskCall('save',{id:existing?.id,config:{provider:provider.input.value,label:label.input.value||netdiskNames[provider.input.value],root:root.input.value,credential:credential.input.value,refresh_token:refresh.input.value,client_id:key.input.value,client_secret:secret.input.value}});d.close();await loadNetdisks();notice('网盘连接已保存，请测试连接');}finally{ok.disabled=false;}},'primary');
 footer.append(button('取消',()=>d.close()),ok);
}
async function openNetdiskFiles(preferred=null){
 const r=await netdiskCall('connections'),connections=r.entries||[];
 if(!connections.length){await view('settings','netdisk');notice('请先添加网盘连接');return;}
 const {d,body,footer}=editorModal('网盘文件','直接调用网盘文件接口，不经过 WebDAV。',false,'netdiskFilesDialog');
 const select=el('select'),pathInfo=el('div',undefined,'netdiskPath'),rows=el('div',undefined,'netdiskRows'),hint=el('p','','muted'),tools=el('div',undefined,'actions');
 let path='',id='',busy=false,ready=false;
 for(const x of connections){const o=el('option',x.label+' · '+netdiskNames[x.provider]);o.value=x.id;select.append(o);}
 if(connections.some(x=>x.id===preferred))select.value=preferred;
 const load=async(next=path)=>{if(busy)return;busy=true;ready=false;update();hint.textContent='正在读取网盘…';try{const result=await netdiskCall('list',{id,path:next});if(!d.open)return;path=result.path;draw(result.entries||[]);ready=true;hint.textContent=(result.entries||[]).length+' 项';}catch(e){rows.replaceChildren(el('p',e.message,'errorText'));hint.textContent='读取失败，请检查授权或更新凭据';}finally{busy=false;update();}};
 const refresh=button('刷新',()=>load()),up=button('上一级',()=>load(path.split('/').slice(0,-1).join('/'))),create=button('新建文件夹',async()=>{if(busy||!ready)return;const name=await uiPrompt('文件夹名称','',{title:'新建网盘文件夹',confirmText:'创建'});if(name===null)return;if(!name.trim()||/[\\/]/.test(name))throw Error('名称不能包含路径分隔符');await mutate('mkdir',{path:join(path,name.trim())});},'primary');
 const join=(p,n)=>p?p+'/'+n:n;
 function update(){select.disabled=busy;refresh.disabled=busy;up.disabled=busy||!path;create.disabled=busy||!ready;for(const b of rows.querySelectorAll('button'))b.disabled=busy;}
 function draw(entries){
  pathInfo.replaceChildren(button('根目录',()=>load('')));let p='';for(const part of path.split('/').filter(Boolean)){p=join(p,part);const target=p;pathInfo.append(el('span','/','muted'),button(part,()=>load(target)));}
  rows.replaceChildren();if(!entries.length){rows.append(el('p','空目录','muted'));return;}
  for(const x of entries){
   const row=el('div',undefined,'fmShareRow'),info=el('div',undefined,'netdiskName'),actions=el('div',undefined,'actions');
   if(x.directory)info.append(button('📁 '+x.name,()=>load(x.path)));else info.append(el('strong',x.name));
   info.append(el('small',x.directory?'文件夹':fmFormatSize(x.size)+(x.modified?' · '+new Date(x.modified).toLocaleString('zh-CN'):''),'muted'));
   if(!x.directory)actions.append(button('下载',async()=>{const t=await api('/api/storage/files',{action:'download_ticket',kind:'download',service:'netdisk',profile_id:id,path:x.path,item_id:x.id,directory:false});if(!/^\/api\/storage\/download\/[A-Za-z0-9_-]+$/.test(t.url))throw Error('下载授权无效');const a=el('a');a.href=t.url;a.download=x.name;document.body.append(a);a.click();a.remove();}));
   actions.append(button('重命名',async()=>{const name=await uiPrompt('新名称',x.name,{title:'重命名',confirmText:'保存'});if(name===null||name===x.name)return;if(!name.trim()||/[\\/]/.test(name))throw Error('名称不能包含路径分隔符');await mutate('rename',{path:x.path,item_id:x.id,target:join(path,name.trim())});}));
   actions.append(button('移动',async()=>{const dest=await uiPrompt('目标网盘目录（相对根目录，/ 表示根目录）','/',{title:'移动 '+x.name,confirmText:'移动'});if(dest===null)return;const target=join(dest.replace(/^\/+|\/+$/g,''),x.name);if(target===x.path)return;await mutate('move',{path:x.path,item_id:x.id,target});}));
   actions.append(button('删除',async()=>{if(!await uiConfirm('删除 '+x.path+'？'+(x.directory?'包括目录内全部文件。':'')+'回收及恢复行为由网盘服务商决定。',{title:'确认删除网盘项目',confirmText:'删除',tone:'danger'}))return;await mutate('delete',{path:x.path,item_id:x.id});},'danger'));
   row.append(info,actions);rows.append(row);
  }
 }
 async function mutate(action,extra){if(busy||!ready)return;busy=true;update();hint.textContent='正在提交网盘操作…';try{await netdiskCall(action,{id,...extra,confirm:true});notice('已提交网盘操作，正在刷新核对结果');}finally{busy=false;update();}await load();}
 select.onchange=()=>{id=select.value;path='';load('');};
 tools.append(select,up,refresh,create);body.append(tools,pathInfo,hint,rows);
 footer.append(button('网盘配置',async()=>{d.close();await view('settings','netdisk');}),button('关闭',()=>d.close(),'primary'));
 id=select.value;await load('');
}
$('netdiskAdd').addEventListener('click',()=>netdiskEdit());
$('fmNetdisk').addEventListener('click',()=>openNetdiskFiles().catch(fail));
if(activeSetting==='netdisk')loadNetdisks().catch(fail);
