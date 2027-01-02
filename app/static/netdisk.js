/* Native netdisk connections: secrets never appear in connection listings. */
const netdiskNames={baidu:'百度网盘',tianyi:'天翼云盘',quark:'夸克网盘',uc:'UC 网盘','115':'115 网盘',aliyun:'阿里云盘'};
const netdiskRoots={baidu:'/',tianyi:'-11',quark:'0',uc:'0','115':'0',aliyun:'root'};
const netdiskOrder=['baidu','tianyi','quark','uc','115','aliyun'];
const netdiskCall=(action,extra={})=>api('/api/netdisk',{action,...extra});
function netdiskRequireSecureCredentials(){if(location.protocol!=='https:'&&!['127.0.0.1','localhost','[::1]'].includes(location.hostname))throw Error('远程设置或查看凭据请先启用 HTTPS');}
let netdiskEntries=[],netdiskGeneration=0,netdiskListGeneration=0,netdiskPage=0,netdiskRenewalState=null,netdiskRenewalPolling=false;
// Pagination is account-based (4 × 3 on desktop), not viewport-based.
const netdiskPageSize=12;
// UC, 115 and Aliyun marks are locally bundled PNG conversions of the official site favicons.
// Sources: https://drive.uc.cn/favicon.ico ; https://115.com/favicon.ico ; https://www.alipan.com/ (rel=icon).
const netdiskBrand={
 baidu:{subtitle:'百度网盘 · 个人文件',method:'OpenList 授权',image:'/netdisk-baidu.png'},
 tianyi:{subtitle:'天翼云盘 · 个人云',method:'账号密码登录',image:'/netdisk-tianyi.png'},
 quark:{subtitle:'夸克网盘 · 网页会话',method:'扫码登录',image:'/netdisk-quark.png'},
 uc:{subtitle:'UC 网盘 · 网页会话',method:'网页登录 Cookie',image:'/netdisk-uc.png'},
 '115':{subtitle:'115 网盘 · 官方开放平台',method:'授权令牌',image:'/netdisk-115.png'},
 aliyun:{subtitle:'阿里云盘 · 开放平台',method:'公共 / 自有授权',image:'/netdisk-aliyun.png'}
};
function netdiskMark(provider){
 const mark=el('span',undefined,'netdiskMark');mark.dataset.provider=provider;mark.setAttribute('aria-hidden','true');
 const brand=netdiskBrand[provider];const img=el('img');img.src=brand.image;img.alt='';img.draggable=false;mark.append(img);return mark;
}
function netdiskSize(bytes){
 if(!Number.isSafeInteger(bytes)||bytes<0)return '—';
 const units=['B','KB','MB','GB','TB','PB'];let n=bytes,i=0;while(n>=1024&&i<units.length-1){n/=1024;i++;}
 return (i===0?String(n):n.toLocaleString('zh-CN',{maximumFractionDigits:2}))+' '+units[i];
}
function netdiskAuthLabel(x){return x.needs_reauth?'待重新授权':x.authorization==='openlist'?'OpenList 公共授权':x.authorization==='openapi'?'官方开放平台授权':x.has_credential?(x.has_login?'账号密码登录':'网页登录'):'未授权';}
function netdiskViewCredentials(x,kind=x.authorization!=='cookie'?'token':'cookie'){
 const online=x.authorization!=='cookie',token=kind==='token',optional=x.authorization==='openlist'&&x.provider==='baidu'&&!token;
 let hasCookie=!!(x.has_cookie||(!online&&x.has_credential));
 const {d,body,footer}=editorModal(token?'查看授权令牌':'查看 Cookie',x.label,false,'netdiskCredentialDialog');
 const badge=el('div',undefined,'netdiskCredentialIntro'),identity=el('div');
 identity.append(el('strong',netdiskNames[x.provider]+' · '+x.label),el('small',token?'开放平台授权令牌，与网页登录 Cookie 相互独立。':optional?'OpenList 不签发网页 Cookie，可在百度官网登录同一账号后单独保存。':'以下是此连接保存的网页登录态。','muted'));badge.append(netdiskMark(x.provider),identity);
 const warning=el('p','登录凭据等同于账号访问权限，请仅在自己的可信设备上查看或复制，不要分享给他人。','netdiskCredentialWarning');
 const list=el('div',undefined,'netdiskCredentialFields'),status=el('p','','muted');status.setAttribute('role','status');
 let current=null,loading=false,generation=0;
 const secure=netdiskRequireSecureCredentials;
 const hiddenMessage=()=>!token&&!hasCookie?'尚未保存网页 Cookie。请在官方页面登录同一账号，再粘贴 Cookie。':'凭据已隐藏，点击下方按钮按需读取。';
 const clear=()=>{generation++;current=null;for(const input of list.querySelectorAll('textarea,input'))input.value='';list.replaceChildren();status.textContent=hiddenMessage();reveal.textContent='显示凭据';};
 const reveal=button('显示凭据',async()=>{
  if(loading)return;
  if(current){clear();return;}
  secure();
  const g=++generation;loading=true;updateButtons();status.textContent='正在读取已保存凭据…';
  try{
   const response=await netdiskCall('reveal_credentials',{id:x.id,kind,confirm:true});
   if(!d.open||g!==generation)return;
   if(response.authorization!==x.authorization)throw Error('连接授权方式已变化，请刷新配置页。');
   current=response.fields||{};
   const fields=token?[['access_token','Access Token'],['refresh_token','Refresh Token'],['client_secret','应用密钥']]:[['cookie','网页 Cookie'],['user_agent','浏览器标识 / User-Agent']];
   for(const [key,label] of fields){
    const value=current[key];if(typeof value!=='string'||!value)continue;
    const block=el('section',undefined,'netdiskCredentialField'),head=el('div',undefined,'netdiskCredentialFieldHead'),output=el('textarea');
    output.readOnly=true;output.spellcheck=false;output.autocomplete='off';output.value=value;output.rows=key==='cookie'?5:2;output.setAttribute('aria-label',label);
    head.append(el('strong',label),button('复制 '+label,()=>copy(output.value)));block.append(head,output);list.append(block);
   }
   status.textContent='凭据仅在此窗口显示，关闭或隐藏即清除。';reveal.textContent='隐藏凭据';
  }catch(e){if(d.open&&g===generation)status.textContent=e.message;}
  finally{loading=false;updateButtons();}
 },'primary');
 const input=el('input');input.type='password';input.autocomplete='new-password';input.spellcheck=false;input.placeholder='从百度官网请求中复制完整 Cookie';
 const saveBtn=button('验证并保存 Cookie',()=>saveCookie(false)),removeBtn=button('清除 Cookie',()=>saveCookie(true),'danger');
 function updateButtons(){reveal.disabled=loading||(!token&&!hasCookie);input.disabled=loading;saveBtn.disabled=loading||!input.value.trim();removeBtn.disabled=loading||!hasCookie;}
 async function saveCookie(remove){
  if(loading||!optional||(!remove&&!input.value.trim()))return;secure();
  if(remove&&!await uiConfirm('仅清除单独保存的网页 Cookie，保留 OpenList 授权。',{title:'清除 Cookie',confirmText:'清除',tone:'warning'}))return;
  if(!d.open||loading)return;
  clear();loading=true;updateButtons();status.textContent=remove?'正在清除 Cookie…':'正在向百度官网验证登录态…';
  try{
   const result=await netdiskCall('save_web_cookie',{id:x.id,confirm:true,...(remove?{clear:true}:{cookie:input.value.trim()})});
   hasCookie=!!result.entry?.has_cookie;x.has_cookie=hasCookie;input.value='';
   if(d.open)status.textContent=remove?'已清除网页 Cookie，OpenList 授权不变。':'网页 Cookie 已保存，点击显示凭据即可查看。';
   void loadNetdisks().catch(fail);
  }catch(e){if(d.open)status.textContent=e.message;}
  finally{loading=false;updateButtons();}
 }
 body.append(badge,warning,status,list);
 if(optional){
  const box=el('section',undefined,'netdiskCredentialField'),label=el('label',undefined,'field'),buttons=el('div',undefined,'netdiskCredentialFieldHead'),link=el('a','打开百度网盘官网');
  link.href='https://pan.baidu.com/';link.target='_blank';link.rel='noopener noreferrer';label.append(el('span','补充网页 Cookie'),input);buttons.append(saveBtn,removeBtn);
  const guide=el('ol',undefined,'netdiskCookieGuide');
  for(const t of ['在百度官网登录同一账号，手机扫码或账号密码均由百度页面完成。','按 F12 打开网络（Network），刷新网盘页面并选择 pan.baidu.com 的请求。','复制请求标头中的 Cookie 值（也可连同 Cookie: 前缀复制），回到这里验证并保存。'])guide.append(el('li',t));
  box.append(link,guide,label,buttons,el('small','官方网页不会将 Cookie 自动交给第三方。不会更改 OpenList 令牌，也不会将 Cookie 发送给 OpenList；请仅填写同一账号。','muted'));body.append(box);
  input.addEventListener('input',updateButtons);
 }
 footer.append(button('关闭',()=>d.close()),reveal);status.textContent=hiddenMessage();updateButtons();
 d.addEventListener('close',()=>{input.value='';clear();},{once:true});
}
function netdiskFitGrid(){
 const box=$('netdiskConnections'),pager=$('netdiskPager'),panel=$('netdiskTool');
 if(!box.getClientRects().length||pager.hidden||window.innerWidth<=900){
  box.style.removeProperty('--netdisk-grid-min-height');return;
 }
 const main=box.closest('main'),workspace=box.closest('.workspace'),style=getComputedStyle(panel),footer=getComputedStyle(pager);
 const n=v=>parseFloat(v)||0;
 const top=box.getBoundingClientRect().top+(workspace?.scrollTop||0)+window.scrollY;
 const bottom=main?n(getComputedStyle(main).paddingBottom):3;
 const trailing=n(style.paddingBottom)+n(style.borderBottomWidth)+n(style.marginBottom);
 const available=Math.max(0,Math.floor(window.innerHeight-top-bottom-trailing-pager.getBoundingClientRect().height-n(footer.marginTop)-n(footer.marginBottom)));
 const value=available+'px';
 if(box.style.getPropertyValue('--netdisk-grid-min-height')!==value)box.style.setProperty('--netdisk-grid-min-height',value);
}
function netdiskChangePage(delta){
 const last=Math.max(0,Math.ceil(netdiskEntries.length/netdiskPageSize)-1);
 const next=Math.max(0,Math.min(last,netdiskPage+delta));
 if(next===netdiskPage)return;
 netdiskPage=next;renderNetdiskPage();
 // On mobile the pager is below the cards; return to the start of the new page.
 if(window.innerWidth<=900)$('netdiskTool').scrollIntoView({block:'start',inline:'nearest'});
}
function netdiskRenewalButton(value){
 netdiskRenewalState=value;const b=$('netdiskRenewal');if(!b||!value)return;
 b.querySelector('span').textContent=value.enabled?'自动续期 · '+value.hours+'h':'自动续期 · 已关闭';
 b.classList.toggle('netdiskRenewalOff',!value.enabled);
 const failed=Object.values(value.entries||{}).filter(r=>r.state==='reauth').length;
 b.title=(value.enabled?'网盘自动续期设置 · 每 '+value.hours+' 小时检查':'网盘后台自动续期已关闭')+(failed?' · '+failed+' 个连接需要重新授权':'');
}
function netdiskRenewalTime(value){return Number.isFinite(value)&&value>0?new Date(value*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'—';}
async function netdiskRenewalSettings(){
 const state=await netdiskCall('renewal_status');netdiskRenewalButton(state);
 const {d,body,footer}=editorModal('自动续期设置','后台维护网盘登录状态',false,'netdiskRenewalDialog');
 const enabled=el('input');enabled.type='checkbox';enabled.className='switchControl';enabled.setAttribute('role','switch');enabled.checked=state.enabled;enabled.setAttribute('aria-label','启用后台自动续期');
 const hours=el('input');hours.type='number';hours.min='1';hours.max='168';hours.step='1';hours.value=String(state.hours);hours.setAttribute('aria-label','检查间隔（小时）');
 const top=el('section',undefined,'netdiskRenewalPolicy'),toggle=el('label',undefined,'netdiskRenewalToggle'),text=el('span');text.append(el('strong','自动续期'),el('small','定期检查登录状态，发现异常立即自动恢复。','muted'));toggle.append(text,enabled);
 const cadence=el('label',undefined,'field netdiskRenewalInterval'),unit=el('div',undefined,'netdiskRenewalUnit');unit.append(hours,el('span','小时','muted'));cadence.append(el('span','检查间隔'),unit);top.append(toggle,cadence);
 const dates=el('section',undefined,'netdiskRenewalDates');
 function dateCard(label,value){const n=el('div');n.append(el('small',label,'muted'),el('strong',value));return n;}
 dates.append(dateCard('上次检查',state.running?'检查中…':netdiskRenewalTime(state.last_at)),dateCard('下次检查',state.enabled?netdiskRenewalTime(state.next_at):'已关闭'));
 const count=Object.values(state.entries||{}),needs=count.filter(r=>r.state==='reauth'),overview=el('p',count.length?'登录正常 / 已续期 '+count.filter(r=>['ok','renewed'].includes(r.state)).length+' · 需重新授权 '+needs.length+' · 检查未完成 '+count.filter(r=>['error','busy','recovering'].includes(r.state)).length:'尚未进行后台检查','muted');
 const compact=el('p','天翼使用已保存账号自动重登；百度、115、阿里令牌自动续期；夸克、UC 保存网盘返回的新 Cookie。遇到验证码或凭据彻底失效时需手动授权。','muted');compact.className='netdiskRenewalNote muted';
 body.append(top,dates,overview);
 const problem=Object.entries(state.entries||{}).filter(([,r])=>['reauth','error','busy','recovering'].includes(r.state));if(problem.length){const list=el('div',undefined,'netdiskRenewalProblems');for(const [id,r] of problem){const x=netdiskEntries.find(e=>e.id===id);if(x){const row=el('div');row.append(el('strong',x.label),el('small',r.message,'muted'));list.append(row);}}body.append(list);}
 body.append(compact);
 enabled.onchange=()=>{hours.disabled=!enabled.checked;};enabled.onchange();
 const save=button('保存',async()=>{const input=Number(hours.value),valid=Number.isInteger(input)&&input>=1&&input<=168,h=valid?input:state.hours;if(enabled.checked&&!valid){hours.reportValidity();return;}save.disabled=true;try{const next=await netdiskCall('renewal_save',{enabled:enabled.checked,hours:h});netdiskRenewalButton(next);d.close();notice(next.enabled?'自动续期已设置为每 '+next.hours+' 小时检查':'后台自动续期已关闭');}finally{save.disabled=false;}},'primary');footer.append(save);
}
async function netdiskPollRenewal(){
 if(netdiskRenewalPolling||activeSetting!=='netdisk'||document.hidden||!$('netdiskTool').getClientRects().length)return;
 netdiskRenewalPolling=true;
 try{
  const state=await netdiskCall('renewal_status');netdiskRenewalButton(state);
  for(const card of $('netdiskConnections').querySelectorAll('[data-netdisk-id]'))card.applyRenewal?.(state);
 }catch(_){/* Keep previous observed state if IP Sync is temporarily unreachable. */}
 finally{netdiskRenewalPolling=false;}
}
setInterval(netdiskPollRenewal,5000);
async function loadNetdisks(force=false,selectId=null){
 const gen=++netdiskListGeneration,r=await netdiskCall('connections');if(gen!==netdiskListGeneration)return;
 netdiskEntries=r.entries||[];if(r.renewal)netdiskRenewalButton(r.renewal);window.dispatchEvent(new CustomEvent('ipNetdiskConnectionsChanged',{detail:netdiskEntries}));
 if(selectId){const index=netdiskEntries.findIndex(x=>x.id===selectId);if(index>=0)netdiskPage=Math.floor(index/netdiskPageSize);}
 renderNetdiskPage(force);
}
function renderNetdiskPage(force=false){
 const gen=++netdiskGeneration,box=$('netdiskConnections'),pager=$('netdiskPager');box.replaceChildren();
 $('netdiskCount').textContent=netdiskEntries.length+' 个连接';
 const pageCount=Math.max(1,Math.ceil(netdiskEntries.length/netdiskPageSize));
 netdiskPage=Math.max(0,Math.min(netdiskPage,pageCount-1));
 const start=netdiskPage*netdiskPageSize,entries=netdiskEntries.slice(start,start+netdiskPageSize);
 const refreshAll=$('netdiskRefreshAll'),canRefresh=entries.some(x=>x.has_credential&&!x.needs_reauth);
 refreshAll.disabled=!canRefresh;refreshAll.setAttribute('aria-busy','false');refreshAll.querySelector('span').textContent='刷新容量';
 pager.hidden=!netdiskEntries.length;
 $('netdiskPageInfo').textContent=netdiskEntries.length?'显示 '+(start+1)+'–'+(start+entries.length)+' / '+netdiskEntries.length+' 个连接':'';
 $('netdiskPageNumber').textContent=(netdiskPage+1)+' / '+pageCount;
 $('netdiskPrev').disabled=netdiskPage===0;$('netdiskNext').disabled=netdiskPage>=pageCount-1;
 box.classList.toggle('netdiskPaged',!!netdiskEntries.length);
 if(!netdiskEntries.length){
  const empty=el('section',undefined,'netdiskEmpty'),marks=el('div',undefined,'netdiskEmptyMarks');
  for(const p of netdiskOrder)marks.append(netdiskMark(p));
  empty.append(marks,el('h3','把网盘集中到这里'),el('p','添加百度、天翼、夸克、UC、115 或阿里云盘，授权后查看容量并管理文件。','muted'),button('添加网盘',()=>netdiskEdit(),'primary'));box.append(empty);netdiskFitGrid();return;
 }
 const queue=[];
 for(const x of entries){
  const card=el('article',undefined,'fmShareRow netdiskConnectionCard');card.dataset.provider=x.provider;card.dataset.netdiskId=x.id;
  const head=el('header',undefined,'netdiskCardHead'),identity=el('div',undefined,'netdiskCardIdentity'),status=el('span',x.needs_reauth?'待授权':x.has_credential?'待检测':'未授权','netdiskCardStatus');
  status.dataset.state=x.has_credential&&!x.needs_reauth?'saved':'warning';
  identity.append(el('strong',x.label),el('small',netdiskNames[x.provider]+' · '+netdiskAuthLabel(x),'muted'));head.append(netdiskMark(x.provider),identity,status);
  const root=el('div',undefined,'netdiskCardRoot');root.append(el('span','挂载根目录'),el('code',x.root));root.title=x.root;
  const capacity=el('section',undefined,'netdiskCapacity'),capHead=el('div',undefined,'netdiskCapacityHead'),capTitle=el('span','网盘容量'),refreshBtn=button('刷新',()=>requestQuota(),'secondary netdiskQuotaRefresh');
  capHead.append(capTitle,refreshBtn);
  const metric=el('div',undefined,'netdiskCapacityMetric'),used=el('strong','—'),unit=el('span',' / —','muted');metric.append(el('small','已使用','netdiskCapacityUsedLabel'),used,unit);
  const progress=el('progress');progress.max=100;progress.setAttribute('aria-label','网盘空间使用比例');progress.removeAttribute('value');
  const capMeta=el('div',undefined,'netdiskCapacityMeta'),free=el('span','可用 —'),pct=el('span','—');capMeta.append(free,pct);
  const capStatus=el('p','尚未查询容量，点击刷新读取','netdiskCapacityStatus muted');capacity.append(capHead,metric,progress,capMeta,capStatus);
  const actions=el('div',undefined,'netdiskCardActions'),open=button(x.needs_reauth?'重新授权':'打开文件',()=>x.needs_reauth?netdiskEdit(x):openNetdiskFiles(x.id),'primary netdiskCardPrimary');
  const edit=button('编辑 / 授权',()=>netdiskEdit(x));
  const view=button(x.authorization!=='cookie'?'查看令牌':'查看 Cookie',()=>netdiskViewCredentials(x));
  view.disabled=!x.has_credential||x.needs_reauth;
  actions.append(open,edit,view);
  const more=el('details',undefined,'netdiskCardMore'),moreMenu=el('div',undefined,'netdiskCardMoreMenu');
  more.append(el('summary','更多操作 ▾'),moreMenu);
  if(x.provider==='tianyi'&&x.has_login)moreMenu.append(button('查看账号密码',()=>{more.open=false;netdiskEdit(x);}));
  if(!x.needs_reauth){
   if(x.provider==='baidu')moreMenu.append(button('查看 Cookie',()=>{more.open=false;netdiskViewCredentials(x,'cookie');}));
   moreMenu.append(button('测试连接',async()=>{more.open=false;const r=await netdiskCall('test',{id:x.id});notice('连接成功 · 根目录 '+r.count+' 项');setConnection('ok','连接正常');}));
   if(x.authorization!=='cookie')moreMenu.append(button('刷新令牌',async()=>{more.open=false;await netdiskCall('refresh_token',{id:x.id});notice('网盘授权令牌已更新');await loadNetdisks();}));
  }
  moreMenu.append(button('移除连接',async()=>{more.open=false;if(!await uiConfirm('仅移除 IP Sync 中的连接配置，不删除网盘文件。',{title:'移除 '+x.label,confirmText:'移除',tone:'warning'}))return;await netdiskCall('remove_connection',{id:x.id,confirm:true});await loadNetdisks();},'danger'));
  actions.append(more);card.append(head,root,capacity,actions);box.append(card);
  let busy=false,checking=false;
  const active=()=>gen===netdiskGeneration&&card.isConnected;
  function setConnection(state,text){x.connectionState=state;if(active()){status.textContent=text;status.dataset.state=state;}}
  let renewal=netdiskRenewalState?.entries?.[x.id],renewalStamp=null;
  card.applyRenewal=state=>{
   if(!active()||!state)return;
   const next=state.entries?.[x.id];renewal=next;
   if(!next)return;
   const stamp=[next.state,next.checked_at,next.retry_at,state.enabled].join(':');
   if(stamp===renewalStamp)return;
   renewalStamp=stamp;
   if(next.state==='reauth'){setConnection('warning','待重新授权');status.title=next.message;}
   else if(state.enabled&&next.state==='recovering'){setConnection('saved','自动恢复中');status.title=next.message;}
   else if(state.enabled&&['error','busy'].includes(next.state)&&next.retry_at){setConnection('warning','等待重试');status.title=next.message+' · '+netdiskRenewalTime(next.retry_at);}
   else if(['ok','renewed'].includes(next.state)&&!checking){setConnection('ok','连接正常');status.title=next.message;}
   else if(!state.enabled&&['recovering','error','busy'].includes(next.state)){setConnection('warning','连接异常');status.title='自动恢复已关闭';}
  };
  function showConnection(){
   if(x.connectionState==='ok')setConnection('ok','连接正常');
   else if(x.connectionState==='warning')setConnection('warning','连接异常');
   card.applyRenewal(netdiskRenewalState);
  }
  async function checkConnection(){
   if(checking||busy||!active())return;
   checking=true;status.textContent='检测中';status.dataset.state='saved';
   try{await netdiskCall('connection_status',{id:x.id});if(active()){setConnection('ok','连接正常');status.removeAttribute('title');}}
   catch(e){if(active()){setConnection('warning',renewal?.state==='reauth'?'待重新授权':'连接异常');status.title=e.message;}}
   finally{checking=false;if(active())void netdiskPollRenewal();}
  }
  function renderQuota(q){
   const total=q.total_bytes,taken=q.used_bytes,available=q.free_bytes;
   if(!Number.isSafeInteger(total)||total<=0||!Number.isSafeInteger(taken)||taken<0||!Number.isSafeInteger(available)||available<0)throw Error('容量返回格式异常');
   const percent=taken/total*100;progress.hidden=false;used.textContent=netdiskSize(taken);unit.textContent=' / '+netdiskSize(total);
   progress.value=Math.min(100,percent);progress.classList.toggle('netdiskQuotaHigh',percent>=90);free.textContent='可用 '+netdiskSize(available);pct.textContent=percent.toLocaleString('zh-CN',{maximumFractionDigits:1})+'% 已用';
   capStatus.textContent=(percent>100?'已超过当前容量限额 · ':'')+'更新于 '+new Date(q.checked_at).toLocaleString('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
  }
  async function requestQuota(){
   if(busy||x.needs_reauth||!x.has_credential||gen!==netdiskGeneration)return;
   busy=true;refreshBtn.disabled=true;capStatus.removeAttribute('title');capStatus.textContent='正在读取真实容量…';
   try{const q=await netdiskCall('quota',{id:x.id});x.quota=q;if(!active())return;renderQuota(q);setConnection('ok','连接正常');status.removeAttribute('title');}
   catch(e){if(active()){if(x.quota){renderQuota(x.quota);capStatus.textContent='刷新失败 · '+capStatus.textContent;}else{capStatus.textContent='容量暂不可用';progress.hidden=true;free.textContent='可用 —';pct.textContent='—';}capStatus.title=e.message;}}
   finally{busy=false;refreshBtn.disabled=false;if(active()){if(!x.connectionState)void checkConnection();else void netdiskPollRenewal();}}
  }
  if(x.needs_reauth||!x.has_credential){refreshBtn.disabled=true;progress.hidden=true;capStatus.textContent='授权完成后显示容量';}
  else{
   const cached=x.quota;
   if(cached)renderQuota(cached);
   else progress.hidden=true;
   showConnection();
   if(force)queue.push(requestQuota);
   else if(!['recovering','error','busy','reauth'].includes(renewal?.state)||!netdiskRenewalState?.enabled)queue.push(checkConnection);
  }
 }
 // Don't block rendering or the settings navigation while providers respond.
 async function worker(){while(gen===netdiskGeneration&&queue.length)await queue.shift()();}
 if(force&&queue.length){refreshAll.disabled=true;refreshAll.setAttribute('aria-busy','true');refreshAll.querySelector('span').textContent='刷新中';}
 void Promise.all([worker(),worker()]).finally(()=>{if(gen===netdiskGeneration){refreshAll.disabled=!canRefresh;refreshAll.setAttribute('aria-busy','false');refreshAll.querySelector('span').textContent='刷新容量';}});
 netdiskFitGrid();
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
 const {d,body,footer}=editorModal(existing?'网盘连接设置':'新增网盘连接','按网盘选择授权方式，登录态仅保存在当前 IP Sync。',false,'netdiskDialog netdiskDialogV2');
 const shell=el('div',undefined,'netdiskEditShell'),hero=el('header',undefined,'netdiskEditHero'),heroMark=el('div',undefined,'netdiskHeroMark'),heroInfo=el('div',undefined,'netdiskHeroInfo'),heroName=el('strong'),heroDesc=el('small',undefined,'muted'),heroState=el('span',undefined,'netdiskCardStatus');heroInfo.append(heroName,heroDesc);hero.append(heroMark,heroInfo,heroState);
 const choices=el('div',undefined,'netdiskProviderChoices'),fields=el('div',undefined,'netdiskForm');
 function field(label,type,value='',placeholder=''){
  const wrap=el('label',undefined,'field'),input=type==='select'?el('select'):el('input');if(type!=='select'){input.type=type;input.value=value;input.placeholder=placeholder;input.autocomplete='off';}wrap.append(el('span',label),input);fields.append(wrap);return {wrap,input};
 }
 const provider=field('网盘类型','select'),label=field('连接名称','text',existing?.label||'','例如：我的网盘'),root=field('根目录 / 文件夹 ID','text',existing?.root||'/'),mode=field('授权方式','select');provider.wrap.hidden=true;
 for(const v of netdiskOrder){const t=netdiskNames[v];
  const o=el('option',t);o.value=v;provider.input.append(o);
  const b=button('',()=>{if(existing||provider.input.value===v)return;provider.input.value=v;provider.input.onchange();},'netdiskProviderOption');b.dataset.provider=v;
  const text=el('span',undefined,'netdiskProviderOptionText');text.append(el('strong',t));b.append(netdiskMark(v),text);b.title=t+' · '+netdiskBrand[v].method;b.setAttribute('aria-label',b.title);b.setAttribute('aria-pressed','false');choices.append(b);
 }
 choices.hidden=!!existing;
 for(const [v,t] of [['openlist','OpenList 公共授权'],['openapi','官方开放平台授权'],['cookie','网页登录 / Cookie']]){const o=el('option',t);o.value=v;mode.input.append(o);}
 provider.input.value=existing?.provider||'baidu';provider.input.disabled=!!existing;
 mode.input.value=existing?existing.authorization||'cookie':'openlist';
 const drive=field('阿里云盘空间','select');for(const [v,t] of [['resource','资源库'],['backup','备份盘'],['default','默认空间']]){const o=el('option',t);o.value=v;drive.input.append(o);}drive.input.value=existing?.drive_type||'resource';
 const authorizationFields=el('div',undefined,'netdiskAuthorizationFields');authorizationFields.append(mode.wrap,drive.wrap);fields.append(authorizationFields);
 const online=el('section',undefined,'netdiskOpenlistPanel'),region=el('select');
 for(const [v,t] of [['global','OpenList 全球站'],['china','OpenList 国内站']]){const o=el('option',t);o.value=v;region.append(o);}region.value=existing?.openlist_region||'global';
 const regionLabel=el('label',undefined,'field');regionLabel.append(el('span','授权服务'),region);
 const openLink=el('a','打开 OpenList 授权页');openLink.target='_blank';openLink.rel='noopener noreferrer';openLink.className='netdiskLoginLink';
 const refresh=el('input');refresh.type='password';refresh.autocomplete='new-password';refresh.placeholder=existing?.has_refresh?'已保存，留空保留':'粘贴 OpenList 页面获取的 Refresh Token';
 const refreshLabel=el('label',undefined,'field');refreshLabel.append(el('span','刷新令牌 / Refresh Token'),refresh);
 const onlineTip=el('p','','muted netdiskLoginHelp');
 const clientId=el('input');clientId.type='text';clientId.autocomplete='off';clientId.value=existing?.client_id||'';clientId.placeholder='开放平台应用 ID';
 const clientSecret=el('input');clientSecret.type='password';clientSecret.autocomplete='new-password';clientSecret.placeholder=existing?.has_client_secret?'已保存，留空保留':'开放平台应用密钥';
 const ownApp=el('div',undefined,'netdiskOwnApp'),idLabel=el('label',undefined,'field'),secretLabel=el('label',undefined,'field');idLabel.append(el('span','应用 ID'),clientId);secretLabel.append(el('span','应用密钥'),clientSecret);ownApp.append(idLabel,secretLabel);
 const platformLink=el('a','开放平台');platformLink.target='_blank';platformLink.rel='noopener noreferrer';platformLink.className='netdiskLoginLink';
 const onlineHead=el('div',undefined,'netdiskAuthHead');onlineHead.append(el('strong','OpenList 公共授权'),el('small','使用授权令牌','muted'));
 const onlineStep=el('div',undefined,'netdiskStep');onlineStep.append(el('span','1','netdiskStepNo'),el('strong','选择授权服务并登录'));
 const tokenStep=el('div',undefined,'netdiskStep');tokenStep.append(el('span','2','netdiskStepNo'),el('strong','复制刷新令牌，完成连接'));
 openLink.classList.add('netdiskAuthLink');const optRow=el('div',undefined,'netdiskAuthLinkRow');optRow.append(regionLabel,openLink);
 online.append(onlineHead,onlineStep,optRow,platformLink,ownApp,tokenStep,refreshLabel,onlineTip);
 const auth=el('section',undefined,'netdiskQrPanel'),authHead=el('div',undefined,'netdiskAuthHead'),authTitle=el('strong'),authSubtitle=el('small',undefined,'muted'),qrBox=el('div',undefined,'netdiskQrImage'),status=el('p',existing?.has_credential?'已授权，可更新登录态。':'请选择登录方式。','muted');
 status.setAttribute('role','status');status.classList.add('netdiskLoginStatus');authHead.append(authTitle,authSubtitle);
 const tip=el('p','用对应的网盘手机 App 扫码，并在手机上确认登录。','muted');
 let authId='',ready=false,generation=0,timer=null,busy=false,saving=false,pendingCancel=Promise.resolve(),pendingLogin=null,readingSaved=false;
 const start=button('扫码登录',()=>begin(),'primary'),cancel=button('取消登录',()=>reset());
 const actions=el('div',undefined,'netdiskAuthActions');actions.append(start,cancel);
 const passwordPanel=el('div',undefined,'netdiskPasswordPanel');passwordPanel.hidden=true;
 const username=el('input');username.type='text';username.autocomplete='off';username.placeholder='天翼账号 / 手机号';
 const password=el('input');password.type='password';password.autocomplete='new-password';password.placeholder='天翼网盘密码';
 const usernameLabel=el('label',undefined,'field'),passwordLabel=el('label',undefined,'field');
 usernameLabel.append(el('span','天翼账号'),username);
 const passwordRow=el('div',undefined,'netdiskPasswordInput'),togglePassword=button('显示',()=>setPasswordVisible(password.type==='password'));
 function setPasswordVisible(show){password.type=show?'text':'password';togglePassword.textContent=show?'隐藏':'显示';togglePassword.setAttribute('aria-label',show?'隐藏密码':'显示密码');togglePassword.setAttribute('aria-pressed',String(show));}
 passwordRow.append(password,togglePassword);passwordLabel.append(el('span','天翼密码'),passwordRow);setPasswordVisible(false);
 const rememberLabel=el('label',undefined,'check netdiskRememberLogin'),remember=el('input');remember.type='checkbox';remember.checked=true;rememberLabel.append(remember,el('span','保存本次登录账号密码（用于迁移与重新登录）'));
 const loginPassword=button('登录并获取登录态',()=>beginPassword(),'primary'),loadSavedBtn=button('读取已保存账号密码',()=>loadSavedLogin());
 loadSavedBtn.hidden=!existing?.has_login;
 const passwordActions=el('div',undefined,'netdiskPasswordActions');passwordActions.append(loginPassword,loadSavedBtn);
 passwordPanel.append(usernameLabel,passwordLabel,rememberLabel,passwordActions,el('p','登录验证成功并保存连接后保留账号密码，可随配置认证信息明文备份。遇到验证码请在官网完成验证。','muted'));
 async function loadSavedLogin(){
  if(!existing?.has_login||readingSaved||busy||saving||ready||provider.input.value!=='tianyi')return;
  const g=generation,oldUser=username.value,oldPassword=password.value;
  readingSaved=true;update();
  try{
   netdiskRequireSecureCredentials();
   const r=await netdiskCall('reveal_credentials',{id:existing.id,kind:'account',confirm:true});
   if(!d.open||g!==generation||busy||saving||username.value!==oldUser||password.value!==oldPassword)return;
   if(r.provider!=='tianyi'||r.authorization!=='cookie'||typeof r.fields?.login_username!=='string'||typeof r.fields?.login_password!=='string')throw Error('尚未保存账号密码');
   username.value=r.fields.login_username;password.value=r.fields.login_password;setPasswordVisible(false);
   status.textContent='已读取保存的账号密码，可直接重新登录。';
  }catch(e){if(d.open&&g===generation)status.textContent=e.message;}
  finally{readingSaved=false;update();}
 }
 const fallback=el('details',undefined,'netdiskManualAuth'),summary=el('summary','备用：手动填写网页 Cookie');
 const cookie=el('input');cookie.type='password';cookie.autocomplete='new-password';cookie.placeholder=existing?.has_credential?'留空保留现有登录态':'从网盘官网复制完整 Cookie';
 const cookieLabel=el('label',undefined,'field');cookieLabel.append(el('span','网页 Cookie'),cookie);
 const webLink=el('a','打开网盘官网');webLink.target='_blank';webLink.rel='noopener noreferrer';
 fallback.append(summary,webLink,cookieLabel);
 const cookieHelp=el('small','在官方网盘登录后，从浏览器网络请求中复制完整 Cookie。','muted');
 fallback.append(cookieHelp);
 auth.append(authHead,passwordPanel,qrBox,status,actions,tip);
 const settingSection=el('section',undefined,'netdiskEditSection'),settingHead=el('div',undefined,'netdiskSectionTitle');settingHead.append(el('strong','连接信息'),el('small','自定义识别名称与挂载目录','muted'));settingSection.append(settingHead,choices,fields);
 const authSection=el('section',undefined,'netdiskEditSection'),authSectionHead=el('div',undefined,'netdiskSectionTitle');authSectionHead.append(el('strong','登录授权'),el('small','选择合适的登录方式','muted'));authSection.append(authSectionHead,online,auth,fallback);
 shell.append(hero,settingSection,authSection);body.append(shell);
 const ok=button('保存连接',async()=>{
  if(saving||ok.disabled)return;saving=true;update();
  try{
   const config={provider:provider.input.value,label:label.input.value||netdiskNames[provider.input.value],root:root.input.value,auth_mode:mode.input.value};
   if(isOnline()){config.refresh_token=refresh.value.trim();if(mode.input.value==='openlist')config.openlist_region=region.value;if(config.provider==='aliyun'){config.drive_type=drive.input.value;if(mode.input.value==='openapi'){config.client_id=clientId.value.trim();config.client_secret=clientSecret.value;}}}
   else config.credential=cookie.value;
   if(pendingLogin)netdiskRequireSecureCredentials();
   const result=await netdiskCall('save',{id:existing?.id,auth_id:(!isOnline()&&ready)?authId:undefined,config,...(!isOnline()&&ready&&pendingLogin?{login_credentials:pendingLogin}:{})});
   pendingLogin=null;authId='';ready=false;refresh.value='';cookie.value='';clientSecret.value='';d.close();await loadNetdisks(false,result.entry?.id);notice('网盘连接已保存');
  }finally{saving=false;update();}
 },'primary');
 function isOnline(){return ['openlist','openapi'].includes(mode.input.value);}
 function hasCurrent(){return !!existing?.has_credential&&existing.authorization===mode.input.value&&(mode.input.value!=='openlist'||existing.openlist_region===region.value)&&!(provider.input.value==='aliyun'&&mode.input.value==='openapi'&&existing.client_id!==clientId.value.trim());}
 function update(){
  const baidu=provider.input.value==='baidu',tianyi=provider.input.value==='tianyi',quark=provider.input.value==='quark',uc=provider.input.value==='uc',ali=provider.input.value==='aliyun',pan115=provider.input.value==='115',ol=isOnline(),publicMode=mode.input.value==='openlist';
  for(const option of mode.input.options){const allowed=baidu?['cookie','openlist']:ali?['openlist','openapi']:pan115?['openapi']:['cookie'];option.disabled=!allowed.includes(option.value);option.hidden=option.disabled;}
  mode.wrap.hidden=!(baidu||ali);authorizationFields.hidden=!(baidu||ali);authorizationFields.classList.toggle('twoFields',ali);online.hidden=!ol;auth.hidden=!(tianyi||quark);fallback.hidden=ol;drive.wrap.hidden=!ali;regionLabel.hidden=!publicMode;ownApp.hidden=!(ali&&!publicMode);platformLink.hidden=!(ali&&!publicMode||pan115);
  const selected=provider.input.value;hero.dataset.provider=selected;
  if(heroMark.dataset.provider!==selected){heroMark.replaceChildren(netdiskMark(selected));heroMark.dataset.provider=selected;}
  heroName.textContent=label.input.value.trim()||netdiskNames[selected];
  heroDesc.textContent=heroName.textContent===netdiskNames[selected]?netdiskBrand[selected].subtitle.split(' · ').at(-1):netdiskBrand[selected].subtitle;
  heroState.textContent=ready?'登录已确认':hasCurrent()?'已保存授权':'待登录';heroState.dataset.state=ready?'ok':hasCurrent()?'saved':'warning';
  for(const b of choices.querySelectorAll('button')){b.setAttribute('aria-pressed',String(b.dataset.provider===selected));b.disabled=busy||saving;}
  authTitle.textContent=tianyi?'账号密码登录':'手机扫码登录';
  authSubtitle.textContent=tianyi?'使用天翼云盘账号直接登录':'使用夸克 App 扫码，手机确认后保存连接';
  status.dataset.state=ready?'ok':busy?'working':'info';
  start.hidden=!quark;tip.hidden=!quark;qrBox.hidden=!quark;
  passwordPanel.hidden=!tianyi||ready;
  cancel.hidden=!authId&&!busy;actions.hidden=!quark&&cancel.hidden;
  summary.textContent=baidu||uc?'网页登录 Cookie（直接填写）':tianyi?'手动 Cookie 登录（官网验证后）':'备用：手动填写网页 Cookie';
  // Preselect the public Baidu driver on OpenList's own token tool.
  const origin=region.value==='china'?'https://api-cn.oplist.org/':'https://api.oplist.org/';
  openLink.href=pan115?'https://api.oplist.org/':origin+'#'+btoa(JSON.stringify({driver_txt:ali?'alicloud_qr':'baiduyun_go',server_use:publicMode?'true':'false'}));
  openLink.textContent=pan115?'打开令牌工具（选择 115 验证）':'打开 OpenList 授权页';
  onlineHead.querySelector('strong').textContent=publicMode?'OpenList 公共授权':'官方开放平台授权';
  onlineHead.querySelector('small').textContent=pan115?'使用合法授权的 Refresh Token，直接向 115 官方续期':publicMode?'无需申请个人开放平台应用':'使用自己的开放平台应用';
  onlineStep.querySelector('strong').textContent=pan115?'选择 115 网盘验证，获取令牌':publicMode?'选择授权服务并登录':'使用自己的应用授权';
  platformLink.href=pan115?'https://open.115.com/':'https://www.alipan.com/developer/f';
  onlineTip.textContent=pan115?'可使用自己的应用或 OpenList 令牌工具取得授权，复制 Refresh Token 后由 IP Sync 直接连接 115 官方 API。':ali?(publicMode?'公共授权令牌续期通过所选 OpenList 服务，文件操作直连阿里云盘。':'填写自己的应用 ID、密钥与对应 Refresh Token，续期和文件访问均直连阿里官方接口。'):'授权时选择百度网盘验证登录和 OpenList 公共参数；文件操作直连百度。';
  webLink.href={baidu:'https://pan.baidu.com/',tianyi:'https://cloud.189.cn/',quark:'https://pan.quark.cn/',uc:'https://drive.uc.cn/','115':'https://115.com/',aliyun:'https://www.alipan.com/'}[provider.input.value];
  start.disabled=busy||saving;start.textContent=authId||ready?'重新扫码':'扫码登录';
  cancel.disabled=(!authId&&!busy)||saving;
  provider.input.disabled=!!existing||saving;mode.input.disabled=saving;region.disabled=saving;refresh.disabled=saving;clientId.disabled=saving;clientSecret.disabled=saving;drive.input.disabled=saving;
  cookie.disabled=busy||ready||saving;username.disabled=busy||saving;password.disabled=busy||saving;loginPassword.disabled=busy||saving;togglePassword.disabled=busy||saving;remember.disabled=busy||saving;loadSavedBtn.disabled=busy||saving||readingSaved||ready;
  ok.disabled=saving||busy||(ol?(!refresh.value.trim()&&!hasCurrent()||ali&&!publicMode&&(!clientId.value.trim()||!clientSecret.value&&!existing?.has_client_secret||existing?.client_id!==clientId.value.trim()&&!clientSecret.value)):(!ready&&(!!authId||(!cookie.value&&!hasCurrent()))));
 }
 async function discard(id){if(id)try{await netdiskCall('auth_cancel',{auth_id:id});}catch(_){}}
 async function reset(message='已取消登录。'){
  generation++;clearTimeout(timer);timer=null;const id=authId;authId='';ready=false;busy=false;pendingLogin=null;username.value='';password.value='';setPasswordVisible(false);qrBox.replaceChildren();
  status.textContent=message;update();
  pendingCancel=Promise.all([pendingCancel,discard(id)]).then(()=>{});
  await pendingCancel;
 }
 function verified(){
  ready=true;busy=false;qrBox.replaceChildren();status.textContent='登录已确认，网盘连接验证成功。请保存连接。';username.value='';password.value='';setPasswordVisible(false);passwordPanel.hidden=true;update();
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
  if(saving||provider.input.value!=='quark')return;
  await reset('正在获取二维码…');if(!d.open||provider.input.value!=='quark')return;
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
  netdiskRequireSecureCredentials();
  const rememberLogin=remember.checked;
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
   username.value='';password.value='';status.textContent='正在登录天翼云盘…';
   const result=await netdiskCall('auth_password',{auth_id:authId,username_cipher,password_cipher});
   if(!d.open||g!==generation)return;
   if(result.status!=='ready')throw Error('天翼登录尚未确认');
   pendingLogin=rememberLogin?{login_username:account,login_password:pass}:null;
   verified();
  }catch(e){username.value='';password.value='';if(d.open&&g===generation)await reset(e.message);}
  finally{account='';pass='';}
 }
 provider.input.onchange=()=>{root.input.value=netdiskRoots[provider.input.value];mode.input.value=['baidu','aliyun'].includes(provider.input.value)?'openlist':provider.input.value==='115'?'openapi':'cookie';cookie.value='';refresh.value='';clientId.value='';clientSecret.value='';username.value='';password.value='';fallback.open=['baidu','uc'].includes(provider.input.value)&&!isOnline();reset('请选择登录方式。');};
 mode.input.onchange=()=>{cookie.value='';refresh.value='';clientSecret.value='';fallback.open=['baidu','uc'].includes(provider.input.value)&&!isOnline();reset('请选择登录方式。');};
 region.onchange=()=>{refresh.value='';update();};
 label.input.addEventListener('input',update);
 refresh.addEventListener('input',update);clientId.addEventListener('input',update);clientSecret.addEventListener('input',update);drive.input.addEventListener('change',update);
 cookie.addEventListener('input',()=>{if(cookie.value&&(authId||busy))reset('已切换至手动 Cookie 登录。');update();});
 d.addEventListener('close',()=>{username.value='';password.value='';refresh.value='';cookie.value='';clientSecret.value='';reset();});footer.append(button('取消',()=>d.close()),ok);fallback.open=['baidu','uc'].includes(provider.input.value)&&!isOnline();update();if(existing?.has_login&&provider.input.value==='tianyi')void loadSavedLogin();
}
async function openNetdiskFiles(preferred=null){return fmOpenNetdiskWorkspace(preferred);}
$('netdiskRenewal')?.addEventListener('click',()=>netdiskRenewalSettings().catch(fail));
$('netdiskAdd').addEventListener('click',()=>netdiskEdit());
$('netdiskRefreshAll').addEventListener('click',()=>loadNetdisks(true).catch(fail));
$('netdiskPrev').addEventListener('click',()=>netdiskChangePage(-1));
$('netdiskNext').addEventListener('click',()=>netdiskChangePage(1));
function netdiskResize(){
 // Reflow CSS tracks without changing account membership or triggering new probes.
 netdiskFitGrid();
}
if(typeof ResizeObserver==='function'){const observer=new ResizeObserver(netdiskResize);observer.observe($('netdiskConnections'));}
window.addEventListener('resize',netdiskResize);
$('fmNetdisk').addEventListener('click',()=>openNetdiskFiles().catch(fail));
if(activeSetting==='netdisk')loadNetdisks().catch(fail);
