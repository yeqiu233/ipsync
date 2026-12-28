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
  info.append(el('strong',x.label),el('small',netdiskNames[x.provider]+' · 根目录 '+x.root+' · '+(x.needs_reauth?'旧令牌需重新授权':x.authorization==='openlist'?'OpenList 公共授权':x.has_credential?'已保存网页登录态':'未授权'),'muted'));
  if(x.needs_reauth)actions.append(button('重新授权',()=>netdiskEdit(x),'primary'));
  else actions.append(button('打开文件',()=>openNetdiskFiles(x.id),'primary'),button('测试连接',async()=>{const r=await netdiskCall('test',{id:x.id});notice('连接成功 · 根目录 '+r.count+' 项');}),button('更新授权 / 编辑',()=>netdiskEdit(x)));
  if(x.authorization==='openlist')actions.append(button('刷新令牌',async()=>{await netdiskCall('refresh_token',{id:x.id});notice('百度授权令牌已更新');await loadNetdisks();}));
  actions.append(button('移除连接',async()=>{if(!await uiConfirm('仅移除 IP Sync 中的连接配置，不删除网盘文件。',{title:'移除 '+x.label,confirmText:'移除',tone:'warning'}))return;await netdiskCall('remove_connection',{id:x.id,confirm:true});await loadNetdisks();}));
  row.append(info,actions);box.append(row);
 }
}
function netdiskQR(content){
 // The locally bundled QR encoder receives only the provider's login URI.
 // Render SVG nodes directly rather than injecting provider-controlled markup.
 if(typeof content!=='string'||content.length>4096)throw Error('二维码内容无效');
 const qr=qrcode(0,'M');qr.addData(content);qr.make();
 const count=qr.getModuleCount(),ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('viewBox','0 0 '+(count+8)+' '+(count+8));svg.setAttribute('role','img');svg.setAttribute('aria-label','网盘登录二维码');
 const bg=document.createElementNS(ns,'rect');bg.setAttribute('width',count+8);bg.setAttribute('height',count+8);bg.setAttribute('fill','#fff');svg.append(bg);
 const path=document.createElementNS(ns,'path');let coords='';
 for(let r=0;r<count;r++)for(let c=0;c<count;c++)if(qr.isDark(r,c))coords+='M'+(c+4)+' '+(r+4)+'h1v1h-1z';
 path.setAttribute('d',coords);path.setAttribute('fill','#000');svg.append(path);return svg;
}
function netdiskEdit(existing=null){
 const {d,body,footer}=editorModal(existing?'编辑网盘连接':'添加网盘连接','按网盘选择授权方式，登录态仅保存在当前 IP Sync。',false,'netdiskDialog');
 const fields=el('div',undefined,'netdiskForm');
 function field(label,type,value='',placeholder=''){
  const wrap=el('label',undefined,'field'),input=type==='select'?el('select'):el('input');if(type!=='select'){input.type=type;input.value=value;input.placeholder=placeholder;input.autocomplete='off';}wrap.append(el('span',label),input);fields.append(wrap);return {wrap,input};
 }
 const provider=field('网盘类型','select'),label=field('连接名称','text',existing?.label||''),root=field('根目录 / 文件夹 ID','text',existing?.root||'/'),mode=field('授权方式','select');
 for(const [v,t] of Object.entries(netdiskNames)){const o=el('option',t);o.value=v;provider.input.append(o);}
 for(const [v,t] of [['openlist','OpenList 公共授权（推荐）'],['cookie','网页登录 / Cookie']]){const o=el('option',t);o.value=v;mode.input.append(o);}
 provider.input.value=existing?.provider||'baidu';provider.input.disabled=!!existing;
 mode.input.value=existing&&!existing.needs_reauth?existing.authorization||'cookie':'openlist';
 const online=el('section',undefined,'netdiskOpenlistPanel'),region=el('select');
 for(const [v,t] of [['global','OpenList 全球站'],['china','OpenList 国内站']]){const o=el('option',t);o.value=v;region.append(o);}region.value=existing?.openlist_region||'global';
 const regionLabel=el('label',undefined,'field');regionLabel.append(el('span','授权服务'),region);
 const openLink=el('a','打开 OpenList 授权页');openLink.target='_blank';openLink.rel='noopener noreferrer';openLink.className='netdiskLoginLink';
 const refresh=el('input');refresh.type='password';refresh.autocomplete='new-password';refresh.placeholder=existing?.has_refresh?'已保存，留空保留':'粘贴 OpenList 页面获取的 Refresh Token';
 const refreshLabel=el('label',undefined,'field');refreshLabel.append(el('span','刷新令牌 / Refresh Token'),refresh);
 const onlineTip=el('p','授权页选择「百度网盘 验证登录」，开启「使用 OpenList 提供的参数」，获取 Token，复制刷新令牌回此处保存。无需自己申请开发者。续期时刷新令牌会发送至所选 OpenList 服务；文件操作直接访问百度。','muted');
 online.append(regionLabel,openLink,refreshLabel,onlineTip);
 const auth=el('section',undefined,'netdiskQrPanel'),qrBox=el('div',undefined,'netdiskQrImage'),status=el('p',existing?.has_credential?'已授权，可更新登录态。':'请选择登录方式。','muted');
 status.setAttribute('role','status');
 const tip=el('p','用对应的网盘手机 App 扫码，并在手机上确认登录。','muted');
 let authId='',ready=false,generation=0,timer=null,busy=false,saving=false,pendingCancel=Promise.resolve();
 const start=button('扫码登录',()=>begin(),'primary'),cancel=button('取消登录',()=>reset());
 const passwordMode=button('账号密码登录',()=>{passwordPanel.hidden=!passwordPanel.hidden;});
 const actions=el('div',undefined,'netdiskAuthActions');actions.append(start,passwordMode,cancel);
 const passwordPanel=el('div',undefined,'netdiskPasswordPanel');passwordPanel.hidden=true;
 const username=el('input');username.type='text';username.autocomplete='off';username.placeholder='天翼账号 / 手机号';
 const password=el('input');password.type='password';password.autocomplete='new-password';password.placeholder='天翼网盘密码';
 const usernameLabel=el('label',undefined,'field'),passwordLabel=el('label',undefined,'field');
 usernameLabel.append(el('span','天翼账号'),username);passwordLabel.append(el('span','天翼密码'),password);
 const loginPassword=button('登录并获取登录态',()=>beginPassword(),'primary');
 passwordPanel.append(usernameLabel,passwordLabel,loginPassword,el('p','首次登录可能需要在天翼官网完成验证。密码在浏览器内使用天翼公钥加密，仅加密数据提交至天翼，不保存密码。','muted'));
 const fallback=el('details',undefined,'netdiskManualAuth'),summary=el('summary','备用：手动填写网页 Cookie');
 const cookie=el('input');cookie.type='password';cookie.autocomplete='new-password';cookie.placeholder=existing?.has_credential?'留空保留现有登录态':'从网盘官网复制完整 Cookie';
 const cookieLabel=el('label',undefined,'field');cookieLabel.append(el('span','网页 Cookie'),cookie);
 const webLink=el('a','打开网盘官网');webLink.target='_blank';webLink.rel='noopener noreferrer';
 fallback.append(summary,webLink,cookieLabel);
 auth.append(actions,passwordPanel,qrBox,status,tip);body.append(fields,online,auth,fallback);
 const ok=button('保存连接',async()=>{
  if(saving||ok.disabled)return;saving=true;update();
  try{
   const config={provider:provider.input.value,label:label.input.value||netdiskNames[provider.input.value],root:root.input.value,auth_mode:isOnline()?'openlist':'cookie'};
   if(isOnline()){config.refresh_token=refresh.value.trim();config.openlist_region=region.value;}
   else config.credential=cookie.value;
   await netdiskCall('save',{id:existing?.id,auth_id:(!isOnline()&&ready)?authId:undefined,config});
   authId='';ready=false;refresh.value='';cookie.value='';d.close();await loadNetdisks();notice('网盘连接已保存');
  }finally{saving=false;update();}
 },'primary');
 function isOnline(){return provider.input.value==='baidu'&&mode.input.value==='openlist';}
 function hasCurrent(){return !!existing?.has_credential&&(isOnline()?existing.authorization==='openlist'&&existing.openlist_region===region.value:existing.authorization!=='openlist');}
 function update(){
  const baidu=provider.input.value==='baidu',tianyi=provider.input.value==='tianyi',ol=isOnline();
  mode.wrap.hidden=!baidu;online.hidden=!ol;auth.hidden=ol;fallback.hidden=ol;
  passwordMode.hidden=!tianyi;if(!tianyi||ol)passwordPanel.hidden=true;
  // Preselect the public Baidu driver on OpenList's own token tool.
  const origin=region.value==='china'?'https://api-cn.oplist.org/':'https://api.oplist.org/';
  openLink.href=origin+'#'+btoa(JSON.stringify({driver_txt:'baiduyun_go',server_use:'true'}));
  webLink.href={baidu:'https://pan.baidu.com/',tianyi:'https://cloud.189.cn/',quark:'https://pan.quark.cn/'}[provider.input.value];
  start.disabled=busy||saving;start.textContent=authId||ready?'重新扫码':'扫码登录';
  cancel.disabled=(!authId&&!busy)||saving;
  provider.input.disabled=!!existing||saving;mode.input.disabled=saving;region.disabled=saving;refresh.disabled=saving;
  cookie.disabled=busy||ready||saving;username.disabled=busy||saving;password.disabled=busy||saving;loginPassword.disabled=busy||saving;
  ok.disabled=saving||busy||(ol?(!refresh.value.trim()&&!hasCurrent()):(!ready&&(!!authId||(!cookie.value&&!hasCurrent()))));
 }
 async function discard(id){if(id)try{await netdiskCall('auth_cancel',{auth_id:id});}catch(_){}}
 async function reset(message='已取消扫码。'){
  generation++;clearTimeout(timer);timer=null;const id=authId;authId='';ready=false;busy=false;username.value='';password.value='';qrBox.replaceChildren();
  status.textContent=message;update();
  pendingCancel=Promise.all([pendingCancel,discard(id)]).then(()=>{});
  await pendingCancel;
 }
 function verified(){
  ready=true;busy=false;qrBox.replaceChildren();status.textContent='登录已确认，网盘连接验证成功。请保存连接。';username.value='';password.value='';passwordPanel.hidden=true;update();
 }
 async function poll(g){
  if(!d.open||g!==generation||!authId)return;
  try{
   const r=await netdiskCall('auth_poll',{auth_id:authId});
   if(!d.open||g!==generation)return;
   if(r.status==='ready'){verified();return;}
   status.textContent=(r.status==='scanned'?'已扫码，请在手机上确认登录。':'等待手机扫码…')+' 剩余 '+r.expires_in+' 秒';
   timer=setTimeout(()=>poll(g),1800);
  }catch(e){if(d.open&&g===generation)await reset(e.message);}
 }
 async function begin(){
  if(saving||isOnline())return;
  await reset('正在获取二维码…');if(!d.open||isOnline())return;
  const g=++generation;busy=true;cookie.value='';passwordPanel.hidden=true;update();
  try{
   const r=await netdiskCall('auth_start',{provider:provider.input.value,id:existing?.id});
   if(!d.open||g!==generation){await discard(r.auth_id);return;}
   authId=r.auth_id;
   if(r.image_url&&r.image_url==='/api/netdisk/login-qr/'+authId){
    const img=el('img');img.src=r.image_url;img.alt='网盘登录二维码';img.onerror=()=>{if(g===generation)reset('二维码加载失败，请重新扫码。');};qrBox.append(img);
   }else if(r.qr_content)qrBox.append(netdiskQR(r.qr_content));
   else throw Error('网盘未返回二维码');
   status.textContent='请用 '+netdiskNames[provider.input.value]+' App 扫码，并在手机上确认。';
   busy=false;update();timer=setTimeout(()=>poll(g),1500);
  }catch(e){if(d.open&&g===generation)await reset(e.message);}
 }
 function encryptTianyi(key,value){
  const enc=new JSEncrypt();enc.setPublicKey('-----BEGIN PUBLIC KEY-----\n'+key+'\n-----END PUBLIC KEY-----');
  const encrypted=enc.encrypt(value);
  if(!encrypted)throw Error('天翼登录数据加密失败，请检查输入长度');
  return Array.from(atob(encrypted),c=>c.charCodeAt(0).toString(16).padStart(2,'0')).join('');
 }
 async function beginPassword(){
  if(provider.input.value!=='tianyi'||busy||saving)return;
  if(location.protocol!=='https:'&&!['127.0.0.1','localhost','[::1]'].includes(location.hostname))throw Error('远程账号密码登录请先启用 HTTPS');
  let account=username.value.trim(),pass=password.value;
  if(!account||!pass)throw Error('请输入天翼账号和密码');
  username.value='';password.value='';
  await reset('正在获取天翼登录配置…');if(!d.open||provider.input.value!=='tianyi'){account='';pass='';return;}
  const g=++generation;busy=true;cookie.value='';update();
  try{
   const r=await netdiskCall('auth_password_start',{provider:'tianyi',id:existing?.id});
   if(!d.open||g!==generation){await discard(r.auth_id);return;}
   authId=r.auth_id;
   if(r.status!=='password'||typeof r.public_key!=='string')throw Error('天翼网盘未返回有效登录公钥');
   const username_cipher=encryptTianyi(r.public_key,account),password_cipher=encryptTianyi(r.public_key,pass);
   account='';pass='';
   username.value='';password.value='';status.textContent='正在登录天翼云盘…';
   const result=await netdiskCall('auth_password',{auth_id:authId,username_cipher,password_cipher});
   if(!d.open||g!==generation)return;
   if(result.status!=='ready')throw Error('天翼登录尚未确认');
   verified();
  }catch(e){username.value='';password.value='';if(d.open&&g===generation)await reset(e.message);}
  finally{account='';pass='';}
 }
 provider.input.onchange=()=>{root.input.value=netdiskRoots[provider.input.value];mode.input.value=provider.input.value==='baidu'?'openlist':'cookie';cookie.value='';refresh.value='';username.value='';password.value='';reset('请选择登录方式。');};
 mode.input.onchange=()=>{cookie.value='';refresh.value='';reset('请选择登录方式。');};
 region.onchange=()=>{refresh.value='';update();};
 refresh.addEventListener('input',update);
 cookie.addEventListener('input',()=>{if(cookie.value&&(authId||busy))reset('已切换至手动 Cookie 登录。');update();});
 d.addEventListener('close',()=>{username.value='';password.value='';refresh.value='';cookie.value='';reset();});footer.append(button('取消',()=>d.close()),ok);update();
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
