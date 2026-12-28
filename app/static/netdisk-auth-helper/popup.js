'use strict';
class UserError extends Error {}
const PROVIDERS=Object.freeze({
 baidu:Object.freeze({name:'百度网盘',origin:'https://pan.baidu.com/*',api:'https://pan.baidu.com/api/list',login:'https://pan.baidu.com/'}),
 tianyi:Object.freeze({name:'天翼云盘',origin:'https://cloud.189.cn/*',api:'https://cloud.189.cn/api/open/file/listFiles.action',login:'https://cloud.189.cn/'}),
 quark:Object.freeze({name:'夸克网盘',origin:'https://drive.quark.cn/*',api:'https://drive.quark.cn/1/clouddrive/file/sort',login:'https://pan.quark.cn/'})
});
// Executed only on the active tab after the user opens this extension.
function inspectForm(){
 const dialog=document.querySelector('dialog[open].netdiskDialog[data-ipsync-auth-helper="1"]');
 const field=dialog?.querySelector('input[type="password"][data-netdisk-cookie]');
 if(!document.getElementById('netdiskTool')||!field)return null;
 return {origin:location.origin,provider:field.dataset.netdiskCookie,nonce:dialog.dataset.netdiskNonce,userAgent:navigator.userAgent};
}
function fillForm(expected,cookie,ua){
 if(location.origin!==expected.origin)return false;
 const dialog=document.querySelector('dialog[open].netdiskDialog[data-ipsync-auth-helper="1"]');
 const field=dialog?.querySelector('input[type="password"][data-netdisk-cookie]');
 const agent=dialog?.querySelector('input[data-netdisk-user-agent]');
 if(!dialog||dialog.dataset.netdiskNonce!==expected.nonce||!field||field.dataset.netdiskCookie!==expected.provider||!agent)return false;
 field.value=cookie;agent.value=ua;
 field.dispatchEvent(new Event('input',{bubbles:true}));agent.dispatchEvent(new Event('input',{bubbles:true}));
 return true;
}
function cookieHeader(cookies){
 // URL-scoped cookies from the selected browser store only. Do not import
 // partitioned cookies, expired values, or characters unsafe in a header.
 const now=Date.now()/1000;
 const tokens=cookies.filter(c=>!c.partitionKey&&(!c.expirationDate||c.expirationDate>now)&&/^[!#$%&'*+.^_`|~0-9A-Za-z-]+$/.test(c.name)&&typeof c.value==='string'&&!/[;\r\n\x00-\x1f\x7f]/.test(c.value))
  .sort((a,b)=>(b.path?.length||0)-(a.path?.length||0))
  .map(c=>c.name+'='+c.value);
 const header=tokens.join('; ');
 if(!header||header.length>32768)throw new UserError('未找到可用的网页登录态，请先在官网登录');
 return header;
}
function validContext(info,tab){
 if(!info||!tab||!Object.hasOwn(PROVIDERS,info.provider)||typeof info.nonce!=='string'||!info.nonce||info.nonce.length>128||typeof info.userAgent!=='string'||info.userAgent.length>512)return false;
 try{const url=new URL(tab.url);return ['http:','https:'].includes(url.protocol)&&url.origin===info.origin;}catch(_){return false;}
}
async function init(api,doc){
 const target=doc.getElementById('target'),status=doc.getElementById('status'),login=doc.getElementById('login'),agree=doc.getElementById('agree'),importBtn=doc.getElementById('import');
 let tab,info,provider,busy=false;
 function message(text,error=false){status.textContent=text;status.classList.toggle('error',error);}
 function update(){login.disabled=busy||!provider;agree.disabled=busy||!provider;importBtn.disabled=busy||!provider||!agree.checked;}
 update();
 try{
  [tab]=await api.tabs.query({active:true,currentWindow:true});
  if(!Number.isInteger(tab?.id))throw new UserError('请打开 IP Sync 的添加或编辑网盘连接弹窗');
  const result=await api.scripting.executeScript({target:{tabId:tab.id},func:inspectForm});
  info=result[0]?.result;
  if(!validContext(info,tab))throw new UserError('请先打开 IP Sync 的添加或编辑网盘连接弹窗');
  provider=PROVIDERS[info.provider];
  target.textContent=provider.name+' → '+info.origin;
  if(info.origin.startsWith('http:'))message('当前 IP Sync 使用 HTTP，仅在可信局域网内操作，公网建议先启用 HTTPS。');
 }catch(e){message(e instanceof UserError?e.message:'无法识别当前 IP Sync 配置，请重新打开授权助手',true);target.textContent='请返回 IP Sync 网盘配置';}
 agree.onchange=update;
 login.onclick=async()=>{if(!provider)return;try{await api.tabs.create({url:provider.login});}catch(_){message('无法打开官网，请手动访问网盘官网',true);}};
 importBtn.onclick=async()=>{
  if(busy||!provider||!agree.checked)return;
  busy=true;update();message('正在请求所选网盘站点权限…');
  try{
   // Request only this provider's exact host, only on explicit user gesture.
   // activeTab is sufficient for the selected IP Sync page, even on LAN.
   if(!await api.permissions.request({origins:[provider.origin]}))throw new UserError('未授权读取该网盘登录态');
   const stores=await api.cookies.getAllCookieStores();
   const store=stores.find(s=>s.tabIds.includes(tab.id));
   if(!store)throw new UserError('无法确认当前浏览器的 Cookie 存储');
   const cookies=await api.cookies.getAll({url:provider.api,storeId:store.id});
   const header=cookieHeader(cookies);
   if(info.provider==='baidu'&&!/(?:^|;\s*)(?:BDUSS(?:_BFESS)?|STOKEN(?:_BFESS)?)=[^;]+/.test(header))
     throw new UserError('未找到百度网盘的登录会话，请先完成官网登录');
   // No fetch, clipboard, persistent storage, or external messaging. The
   // credential is inserted only in the exact form/origin the user approved.
   const filled=await api.scripting.executeScript({target:{tabId:tab.id},func:fillForm,args:[{origin:info.origin,provider:info.provider,nonce:info.nonce},header,info.userAgent]});
   if(!filled[0]?.result)throw new UserError('网盘配置已关闭或更换，请重新打开授权助手');
   message('已填入当前配置，回到 IP Sync 点击保存，然后测试连接。');
  }catch(e){message(e instanceof UserError?e.message:'浏览器读取或填入登录态失败，请检查权限或重新打开助手',true);}
  finally{busy=false;agree.checked=false;update();}
 };
 // The initial render happens before asynchronous form detection. Reconcile
 // the real DOM only after the provider and event handlers are available.
 update();
}
if(typeof module!=='undefined'&&module.exports)module.exports={PROVIDERS,cookieHeader,inspectForm,fillForm,validContext,init};
else init(chrome,document);
