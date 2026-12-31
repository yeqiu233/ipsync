'use strict';
// Read-only preview: static console HTML, shared CSS and current authorized snapshots.
// The sandbox has no allow-scripts, forms, popups or navigation permissions.
const layoutPreviewSizes={
 desktop:{fhd:[1920,1080,'1080P · 1920 × 1080'],qhd:[2560,1440,'2K · 2560 × 1440'],uhd:[3840,2160,'4K · 3840 × 2160']},
 mobile:{small:[360,800,'小屏 · 360 × 800'],normal:[390,844,'标准屏 · 390 × 844'],large:[430,932,'大屏 · 430 × 932']}
};
// Physical panel size does not change the CSS viewport.
const layoutPreviewDiagonals={desktop:[13.3,14,15.6,16,17.3,21.5,23.8,24,25,27,28,31.5,32,34,38,42,43,49],mobile:[5.4,5.8,6.1,6.3,6.5,6.7,6.9,7.2]};
const layoutPreviewReferenceInches={desktop:32,mobile:7.2};
const layoutPreviewScales=[100,125,150,175,200,225,250,300];
const layoutPreviewBrowserScales=[50,67,75,80,90,100,110,125,150,175,200];
const layoutPreviewDefaults={desktop:{size:'qhd',width:2560,height:1440,systemScale:125,zoom:'physical'},mobile:{size:'normal',width:390,height:844,systemScale:100,zoom:'physical'}};
const layoutPreviewStorage='ipsync.layoutPreview.v1';
// Canvas pixels are presentation dimensions, independent of the simulated device.
function layoutPreviewCanvasSize(width,height,availableWidth=7680,availableHeight=2160){
 const maxWidth=Math.max(1,Math.min(7680,Math.floor(availableWidth)));
 const maxHeight=Math.max(1,Math.min(2160,Math.floor(availableHeight)));
 return {width:Math.round(Math.max(Math.min(240,maxWidth),Math.min(maxWidth,width))),height:Math.round(Math.max(Math.min(180,maxHeight),Math.min(maxHeight,height)))};
}
function layoutPreviewCanvasPreference(value){
 return value&&Number.isFinite(value.width)&&Number.isFinite(value.height)&&value.width>0&&value.height>0?layoutPreviewCanvasSize(value.width,value.height):null;
}
function layoutPreviewNormalize(device,value={}){
 const base=layoutPreviewDefaults[device],v=value&&typeof value==='object'?value:{};
 const size=v.size==='custom'||Object.hasOwn(layoutPreviewSizes[device],v.size)?v.size:base.size;
 const integer=(n,lo,hi,fallback)=>Number.isInteger(n)&&n>=lo&&n<=hi?n:fallback;
 const width=integer(v.width,device==='mobile'?300:681,device==='mobile'?680:7680,base.width);
 const height=integer(v.height,480,4320,base.height);
 const systemScale=device==='mobile'?100:layoutPreviewScales.includes(Number(v.systemScale))?Number(v.systemScale):base.systemScale;
 const defaultDiagonal=device==='desktop'?27:6.1;
 const minDiagonal=device==='desktop'?10:3,maxDiagonal=device==='desktop'?100:12;
 const d=v.diagonal,diagonal=typeof d==='number'&&Number.isFinite(d)&&d>=minDiagonal&&d<=maxDiagonal?Math.round(d*10)/10:defaultDiagonal;
 const diagonalMode=v.diagonalMode==='custom'||!layoutPreviewDiagonals[device].includes(diagonal)?'custom':'preset';
 const browserScale=layoutPreviewBrowserScales.includes(Number(v.browserScale))?Number(v.browserScale):100;
 return {size,width,height,systemScale,browserScale,diagonal,diagonalMode,canvas:layoutPreviewCanvasPreference(v.canvas),zoom:['canvas','auto','physical','25','50','75','100'].includes(v.zoom)?v.zoom:base.zoom};
}
function layoutPreviewResolution(device,state){
 const p=layoutPreviewNormalize(device,state);
 return p.size==='custom'?[p.width,p.height]:layoutPreviewSizes[device][p.size].slice(0,2);
}
// Physical monitor pixels are distinct from CSS layout pixels and preview magnification.
function layoutPreviewViewport(device,state){
 const p=layoutPreviewNormalize(device,state),[physicalWidth,physicalHeight]=layoutPreviewResolution(device,p);
 const factor=p.systemScale*p.browserScale/10000;
 const width=Math.max(1,Math.round(physicalWidth/factor)),height=Math.max(1,Math.round(physicalHeight/factor));
 return {physicalWidth,physicalHeight,width,height,systemScale:p.systemScale,layoutDevice:width<=900?'mobile':'desktop'};
}
function layoutPreviewPhysical(device,state){
 const p=layoutPreviewNormalize(device,state),[w,h]=layoutPreviewResolution(device,p),pixels=Math.hypot(w,h);
 return {diagonal:p.diagonal,widthCm:p.diagonal*2.54*w/pixels,heightCm:p.diagonal*2.54*h/pixels,ppi:device==='desktop'?pixels/p.diagonal:null};
}
function layoutPreviewGeometry(device,state,availableWidth,availableHeight=Infinity,actualViewport=null){
 const p=layoutPreviewNormalize(device,state),v=layoutPreviewViewport(device,p),physical=layoutPreviewPhysical(device,p);
 if(actualViewport&&actualViewport.width>0&&actualViewport.height>0){
  const width=Math.round(actualViewport.width),height=Math.round(actualViewport.height),scale=p.zoom==='canvas'?Math.min(availableWidth/width,availableHeight/height):p.zoom==='auto'||p.zoom==='physical'?Math.min(1,availableWidth/width,availableHeight/height):Number(p.zoom)/100;
  return {...v,...physical,width,height,layoutDevice:width<=900?'mobile':'desktop',previewScale:scale,transformX:scale,transformY:scale,displayWidth:Math.ceil(width*scale),displayHeight:Math.ceil(height*scale)};
 }
 // Fit one fixed reference panel (32-inch 16:9 desktop, 7.2-inch mobile).
 // Relative physical dimensions remain comparable across different resolutions and aspect ratios.
 const reference=layoutPreviewReferenceInches[device],[rw,rh]=device==='desktop'?[16,9]:[390,844],rd=Math.hypot(rw,rh);
 const referencePixelsPerInch=Math.min(availableWidth*rd/rw/reference,availableHeight*rd/rh/reference);
 const previewScale=p.zoom==='canvas'?Math.min(availableWidth/v.physicalWidth,availableHeight/v.physicalHeight):p.zoom==='physical'?referencePixelsPerInch*physical.diagonal/Math.hypot(v.physicalWidth,v.physicalHeight):p.zoom==='auto'?Math.min(1,availableWidth/v.physicalWidth,availableHeight/v.physicalHeight):Number(p.zoom)/100;
 // Keep the displayed monitor size constant when DPI changes, but reflow its contents.
 return {...v,...physical,previewScale,transformX:v.physicalWidth/v.width*previewScale,transformY:v.physicalHeight/v.height*previewScale,displayWidth:Math.ceil(v.physicalWidth*previewScale),displayHeight:Math.ceil(v.physicalHeight*previewScale)};
}
function layoutPreviewChromeViewport(screenInfo,outer,inner){
 const width=Math.round(Number(screenInfo?.availWidth||screenInfo?.width)),height=Math.round(Number(screenInfo?.availHeight||screenInfo?.height));
 const chromeWidth=Math.max(0,Math.round(Number(outer?.width)-Number(inner?.width))),chromeHeight=Math.max(0,Math.round(Number(outer?.height)-Number(inner?.height)));
 if(!Number.isFinite(width)||!Number.isFinite(height)||width<1||height<1)return null;
 return {width:Math.max(1,width-chromeWidth),height:Math.max(1,height-chromeHeight)};
}
function layoutPreviewDetected(device,screenInfo,dpr){
 const w=Math.round(Number(screenInfo?.width)),h=Math.round(Number(screenInfo?.height));
 if(!Number.isFinite(w)||!Number.isFinite(h)||w<1||h<1)return null;
 if(device==='mobile'){if(w<300||w>680||h<480||h>4320)return null;return {size:'custom',width:w,height:h,systemScale:100};}
 if(w<=680||w>7680||h<480||h>4320)return null;
 const raw=Number.isFinite(dpr)&&dpr>0?dpr*100:100;
 const scale=layoutPreviewScales.reduce((a,b)=>Math.abs(b-raw)<Math.abs(a-raw)?b:a,100);
 const pw=Math.round(w*scale/100),ph=Math.round(h*scale/100);
 if(pw>7680||ph>4320)return null;
 return {size:'custom',width:pw,height:ph,systemScale:scale};
}
function layoutPreviewTarget(scope,chosen){
 if(scope==='global'||scope==='sidebar')return layoutPreviewPages.includes(chosen)?chosen:'overview';
 const p=spacingPages[scope];if(!p)return 'overview';
 if(scope==='settings')return layoutPreviewPages.includes(chosen)&&chosen.startsWith('setting')?chosen:'settingWebdav';
 if(scope==='terminalView')return layoutPreviewPages.includes(chosen)&&chosen.startsWith('terminal')?chosen:'terminalMain';
 return p.root?scope:p.parent||'overview';
}
function layoutPreviewState(device){
 try{return layoutPreviewNormalize(device,JSON.parse(localStorage.getItem(layoutPreviewStorage)||'{}')[device]);}
 catch(_){return layoutPreviewNormalize(device);}
}
function layoutPreviewRemember(device,state){
 try{let saved=JSON.parse(localStorage.getItem(layoutPreviewStorage)||'{}');if(!saved||typeof saved!=='object'||Array.isArray(saved))saved={};saved[device]=layoutPreviewNormalize(device,state);localStorage.setItem(layoutPreviewStorage,JSON.stringify(saved));}catch(_){}
}
const layoutPreviewPages=['overview','quality','tasksView','dnsView','filesView','terminalMain','terminalHosts','terminalCommands','terminalSettings','unifiedArchiveView','unifiedOnewayView','unifiedTwowayView','settingWebdav','settingNetdisk','settingGithub','settingCloudflare','settingMonitor','settingEditor','settingLayout','settingHelp','settingAdvanced','logsView','terminalFiles','mediaVideo','mediaAudio','mediaImage','filesTransfer','filesRecycle','filesShare','filesFavorites','filesTools','overviewDiagnostics'];
let layoutPreviewSource=null,layoutPreviewLastPage='overview',layoutPreviewDispose=null;
function layoutPreviewTemplate(){
 if(!layoutPreviewSource)layoutPreviewSource=fetch('/',{credentials:'same-origin',cache:'no-cache'}).then(r=>{if(!r.ok)throw Error('无法读取页面模板');return r.text();}).then(html=>{
  if(!html.includes('id="overview"')||!html.includes('id="appSidebar"'))throw Error('页面模板不可用，请重新登录');
  return html;
 }).catch(e=>{layoutPreviewSource=null;throw e;});
 return layoutPreviewSource;
}
const lpButtons=(...labels)=>labels.map(n=>'<button class="secondary" type="button">'+n+'</button>').join('');
const lpFields=(fields)=>fields.map(([name,value])=>'<label class="field"><span>'+name+'</span><input readonly value="'+value+'"></label>').join('');
function lpTable(headers,rows,cls=''){
 return '<table class="'+cls+'"><thead><tr>'+headers.map(n=>'<th>'+n+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(n=>'<td>'+n+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
}
// Only read existing DOM and authenticated GET snapshots. Never dispatch events, connect
// to SSH, refresh remote files or submit a mutation from a preview.
const lpEscape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const lpEmpty=message=>'<p class="muted empty">'+lpEscape(message)+'</p>';
function lpCopyNode(source){
 if(!source)return null;
 const clone=source.cloneNode(true),old=[source,...source.querySelectorAll('input,textarea,select')],fresh=[clone,...clone.querySelectorAll('input,textarea,select')];
 for(let i=0;i<old.length;i++){
  const n=old[i],c=fresh[i];if(!c)continue;
  if(n.matches('input,textarea')){
   const secret=n.matches('input[type=password],input[type=file]')||/password|token|secret|private.key|passphrase|密码|令牌|密钥/i.test([n.name,n.id,n.placeholder,n.getAttribute('aria-label'),n.closest('label')?.textContent].join(' '));
   if(n.type==='checkbox'||n.type==='radio'){c.toggleAttribute('checked',n.checked);}
   else if(n.tagName==='TEXTAREA')c.textContent=secret?'••••••••':n.value;
   else c.setAttribute('value',secret?'••••••••':n.value);
  }else if(n.matches('select'))for(let k=0;k<n.options.length;k++)c.options[k]?.toggleAttribute('selected',n.options[k].selected);
 }
 clone.querySelectorAll('script,iframe,object,embed,dialog,canvas,video,audio,.layoutRealPreview,.layoutPreviewPortal').forEach(n=>n.remove());
 return clone;
}
// Preserve fully rendered page roots, not only their children. Never activate a
// business page solely for preview or run scripts inside the preview frame.
const layoutPreviewPageCache=new Map();
function layoutPreviewCaptureCurrent(){
 try{
  const target=spacingActiveScope();
  if(!layoutPreviewPages.includes(target))return;
  const source=document.querySelector(spacingPages[target].root);
  if(!source||source.hidden)return;
  if(target.startsWith('setting')&&source.dataset.settingPage!==target.slice(7,8).toLowerCase()+target.slice(8))return;
  const clone=lpCopyNode(source);if(clone)layoutPreviewPageCache.set(target,clone);
 }catch(_){}
}
function layoutPreviewRealRoot(target){
 if(Object.hasOwn(spacingExtraScopes,target))return null;
 const root=spacingPages[target]?.root;if(!root)return null;
 const node=document.querySelector(root);if(!node)return null;
 if(['overview','tasksView','dnsView','filesView','logsView'].includes(target))return lpCopyNode(node);
 try{if(spacingActiveScope()===target&&!node.hidden)return lpCopyNode(node);}catch(_){}
 return layoutPreviewPageCache.get(target)?.cloneNode(true)||null;
}
function layoutPreviewNavigation(doc,width,pinned){
 const fixed=width>=901&&pinned!==false,body=doc.body,get=id=>doc.getElementById(id);
 body.classList.toggle('navPinned',fixed);body.classList.remove('navOverlayOpen');
 const sidebar=get('appSidebar'),open=get('navOpen'),backdrop=get('navBackdrop'),pin=get('navPin');
 if(sidebar){sidebar.setAttribute('aria-hidden',String(!fixed));sidebar.inert=!fixed;}
 if(open){open.hidden=fixed;open.setAttribute('aria-expanded',String(fixed));}
 if(backdrop)backdrop.hidden=true;
 if(pin)pin.setAttribute('aria-pressed',String(fixed));
 const workspace=doc.querySelector('.workspace');if(workspace)workspace.inert=false;
}
function lpSnapshot(id,selector){
 const source=document.getElementById(id),node=selector?source?.querySelector(selector):source;
 return lpCopyNode(node);
}
async function layoutPreviewCollect(target){
 const live={nodes:{},countries:[],total:0,root:layoutPreviewRealRoot(target),sidebar:lpSnapshot('appSidebar'),navOpen:lpSnapshot('navOpen')};
 if(Object.hasOwn(spacingExtraScopes,target))return live;
 const collect=(...ids)=>{for(const id of ids){const n=lpSnapshot(id);if(n)live.nodes[id]=n;}};
 if(target==='overview')collect('overviewMetrics','syncStatusGroup','dnsStatusGroup','running','runningHint','count','errorCount','last','lastDate','taskBadge','dnsTaskBadge');
 else if(target==='tasksView')collect('tasks');
 else if(target==='dnsView')collect('dnsTasks');
 else if(target==='logsView')collect('logs','logCount','logPager');
 else if(target==='filesView'){
  const n=lpSnapshot('fmDesktop');if(n?.querySelector('.fmWindow'))collect('fmDesktop','fmWindowTabs','fmDockCount');
 }else if(target==='terminalMain'){
  collect('termStatus','termTabs','termHost','termSessionBar');
  // Terminal canvases cannot be copied as live sessions; only existing tab metadata is copied.
 }else if(target==='terminalCommands'){
  if(document.getElementById('termCommandsTab')?.classList.contains('active'))collect('termAux');
  try{const x=JSON.parse(localStorage.getItem('ipsync.terminalCommands')||'[]');live.commands=Array.isArray(x)?x.slice(0,100):[];}catch(_){live.commands=[];}
 }else if(target==='terminalSettings'){
  if(document.getElementById('termSettingsTab')?.classList.contains('active'))collect('termAux');
  try{live.terminalPrefs=JSON.parse(localStorage.getItem('ipsync.terminalPrefs')||'{}');}catch(_){live.terminalPrefs={};}
 }else if(target==='quality'){
  try{
   const data=await api('/api/quality-summary'),sources=data.sources||[],source=sources.find(s=>s.id===qualitySource)||sources.find(s=>s.id===data.last_source)||sources[0],snap=source&&data.snapshots?.[source.id];
   live.sources=sources;live.source=source;live.quality=snap;live.rankSize=typeof qualityRankSize==='string'?qualityRankSize:'auto';live.rankPage=typeof qualityRankPage==='number'?qualityRankPage:1;
   if(!live.root?.querySelector('.qualityListing')&&snap)live.root=null;
   if(snap){live.total=Number(snap.total)||0;live.countries=[...(snap.countries||[])].sort((a,b)=>Number(b.count)-Number(a.count));}
  }catch(_){live.error='优选统计读取失败';}
 }else if(target.startsWith('unified')||target==='terminalHosts'){
  try{const result=await api('/api/layout-preview-data?view='+(target==='terminalHosts'?'hosts':'unified'));live.jobs=result.jobs||[];live.hosts=result.hosts||[];}catch(_){live.error='读取失败';}
 }else if(target.startsWith('setting')){
  const key=target.slice(7,8).toLowerCase()+target.slice(8);
  if(['webdav','github','cloudflare'].includes(key)){
   const node=lpSnapshot('globals','[data-profile-service="'+key+'"]');if(node){const root=document.createElement('div');root.append(node);live.nodes.globals=root;}
   live.config=cfg?.[key]||{};
  }else{
   const id={netdisk:'netdiskTool',monitor:'monitorTool',editor:'editorTool',advanced:'systemPreferences',layout:'layoutPreferences',help:'helpPreferences'}[key];
   if(id)collect(id);if(key==='advanced')collect('advancedPanel');
   if(key==='monitor')live.config=cfg?.monitor||{};
  }
 }
 return live;
}
function lpRealRankRows(cap,countries,total,start=0){
 const rows=countries.slice(0,cap.size),used=Math.max(1,Math.ceil(rows.length/cap.columns));
 return rows.map((c,i)=>{
  const count=Math.max(0,Number(c.count)||0),share=total>0?count/total*100:0;
  return '<div class="qualityRankRow" style="grid-row:'+(i%used+1)+';grid-column:'+(Math.floor(i/used)+1)+'"><span class="qualityRankNumber '+(start+i<3&&!c.unknown?'leading':'')+'">'+String(start+i+1).padStart(2,'0')+'</span><div class="qualityRankDetail"><div class="qualityRankLine"><strong class="qualityRankName">'+lpEscape(c.name)+'</strong><div class="qualityRankStats"><b class="qualityRankCount">'+count+'</b><span class="qualityRankShare">'+share.toFixed(1)+'%</span></div></div><div class="qualityRankTrack"><div class="qualityRankFill" style="width:'+Math.min(100,share)+'%"></div></div></div><div class="qualityRankActions">'+lpButtons('查看')+'<button class="danger" type="button">删除</button>'+'</div></div>';
 }).join('');
}
function lpRealSettings(doc,target,live){
 const get=id=>doc.getElementById(id),key=target.slice(7,8).toLowerCase()+target.slice(8);
 get('settings').dataset.settingPage=key;
 const title=get('settingsOverviewRefresh');if(title)title.textContent=spacingPages[target].label.trim().split(' · ').at(-1);
 for(const id of ['globals','settingsToolBody','netdiskTool','monitorTool','editorTool','systemPreferences','layoutPreferences','helpPreferences','advancedPanel'])if(get(id))get(id).hidden=true;
 const show=id=>{if(get(id))get(id).hidden=false;};
 const copy=(id,placeholder)=>{const n=get(id);if(!n)return;const source=live.nodes[id];if(source&&source.children.length)n.replaceChildren(...Array.from(source.childNodes,x=>doc.importNode(x,true)));else n.innerHTML=placeholder;show(id);};
 const plain=values=>lpFields(Object.entries(values).map(([k,v])=>[lpEscape(k),lpEscape(String(v??''))]));
 if(['webdav','github','cloudflare'].includes(key)){
  const safe=Object.fromEntries(Object.entries(live.config||{}).filter(([k,v])=>['url','owner','repo','branch','label','timeout','proxy','proxy_url'].includes(k)&&['string','number','boolean'].includes(typeof v)));
  const card=(label,fields,cls='')=>'<section class="configCard '+cls+'"><h3>'+label+'</h3><div class="configCardFields">'+plain(fields)+'</div></section>';
  const cards=key==='webdav'?card('连接信息',{'组名称':safe.label||'默认','WebDAV 根地址':safe.url||''})+card('身份认证',{'WebDAV 账号':'','WebDAV 密码':''},'webdavAuthCard')+card('连接选项',{'验证 WebDAV TLS 证书':'','WebDAV 请求超时（秒）':safe.timeout??30,'最大下载 GB':live.config?.max_download_gb??5},'webdavOptionsCard'):card('连接配置',safe);
  copy('globals','<section class="panel settingsPanel" data-profile-service="'+key+'"><div class="heading"><h2>'+lpEscape(title?.textContent)+'</h2></div><div class="settingsBody"><div class="formgrid configCardGrid">'+cards+'</div></div></section>');
 }else{
  show('settingsToolBody');
  if(key==='netdisk'){
   if(live.nodes.netdiskTool?.children.length)copy('netdiskTool','');else show('netdiskTool');
   const list=get('netdiskConnections');if(list&&!list.children.length)list.innerHTML=lpEmpty('暂无网盘连接');
   return;
  }
  const id={monitor:'monitorTool',editor:'editorTool',advanced:'systemPreferences',layout:'layoutPreferences',help:'helpPreferences'}[key];
  if(id){
   const sample=(title,fields)=>'<section class="panel systemPrefCard"><div class="systemPrefHeading"><h3>'+title+'</h3></div><div class="systemPrefBody"><div class="systemPrefGrid">'+lpFields(fields)+'</div></div></section>';
   const fallback=key==='monitor'?'<div class="monitorTopGrid"><section class="panel monitorSettingsCard">'+plain(live.config||{})+'</section></div>':key==='advanced'?sample('外观与字体',[['字体大小','14 px'],['明暗模式','浅色']])+sample('文件管理与终端文件',[['文件管理默认查看方式','详细信息'],['记忆文件表格列宽','开启']])+sample('影音播放与图片预览',[['默认视频画质','自动'],['默认播放倍速','1×']])+sample('传输中心与回收站',[['传输中心每页数量','30'],['回收站每页数量','30']]):key==='help'?sample('全局帮助开关',[['启用全局帮助','开启']])+sample('模块帮助设置',[['在线终端 · 文件列表','开启'],['视频播放器','开启'],['全局传输中心','开启']]):lpEmpty('当前页面尚未加载');
   copy(id,fallback);
  }
  if(key==='advanced'&&live.nodes.advancedPanel)copy('advancedPanel','');
 }
}
// No live media, credentials or remote requests are used for these layout samples.
function lpFileWindow(doc,ssh=false){
 const template=doc.getElementById('fmWindowTemplate');if(!template)return null;
 const node=template.content.querySelector('.fmWorkspace')?.cloneNode(true);if(!node)return null;
 node.querySelector('.fmStoragePanel')?.remove();const table=node.querySelector('.fmTable'),heading=table?.tHead?.rows[0];
 if(ssh&&heading){const fav=heading.querySelector('.fmFavoriteCell');for(const key of ['size','type','modified'])heading.insertBefore(heading.querySelector('[data-fm-sort="'+key+'"]').closest('th'),fav);const p=doc.createElement('th');p.className='fmPermissions';p.textContent='权限';heading.insertBefore(p,fav);}
 if(heading)for(const cell of [...heading.cells].slice(0,-1)){const grip=doc.createElement('span');grip.className='fmColumnResize';cell.append(grip);}
 const rows=[['▣ 备份目录','—','文件夹','2026/12/29 18:30','drwxr-xr-x'],['▤ 示例视频文件名很长时保持单行显示.mkv','1.5 GB','MKV','2026/12/29 20:12','-rw-r--r--'],['♫ 音频文件.flac','32.4 MB','FLAC','2026/12/28 14:06','-rw-r--r--']];
 const body=table?.tBodies[0];if(body)body.innerHTML=rows.map(([name,size,type,modified,perms])=>'<tr><td><input type="checkbox"></td><td class="fmName">'+lpEscape(name)+'</td>'+(ssh?'<td>'+size+'</td><td>'+type+'</td><td>'+modified+'</td><td class="fmPermissions">'+perms+'</td>':'<td>'+modified+'</td><td>'+type+'</td><td>'+size+'</td>')+'<td class="fmFavoriteCell">☆</td></tr>').join('');
 const empty=node.querySelector('#fmEmpty');if(empty)empty.hidden=true;const crumb=node.querySelector('#fmBreadcrumb');if(crumb)crumb.textContent='/ 示例目录';const status=node.querySelector('#fmStatus');if(status)status.textContent='布局示例 · 3 项';
 for(const n of node.querySelectorAll('[id]')){n.dataset.fmId=n.id;n.removeAttribute('id');}
 if(ssh){node.classList.add('termFileWorkspace');return node;}
 const frame=doc.createElement('section');frame.className='fmWindow';frame.style.cssText='position:relative;width:100%;height:100%;min-height:200px;inset:auto';frame.innerHTML='<header class="fmTitleBar"><div class="fmTitleText"><strong>文件管理 · 布局示例</strong></div><div class="fmWindowControls">□ ×</div></header>';frame.append(node);return frame;
}
function lpExtraDialog(doc,target){
 const title=spacingPages[target].label.trim(),node=doc.createElement('section');
 const cls={mediaVideo:'fmVisualDialog fmMediaDialog',mediaAudio:'fmAudioQueueDialog fmMediaDialog',mediaImage:'fmVisualDialog fmImageDialog',filesTransfer:'fmTransferCenterDialog',filesRecycle:'fmRecycleCenterDialog',filesShare:'fmShareManagerDialog',filesFavorites:'fmFavoritesDialog',filesTools:'fmAdvancedSearchDialog',overviewDiagnostics:'overviewInspectDialog'}[target];
 if(!cls)return;
 node.className='externalEditorDialog layoutPreviewExtraDialog '+cls;node.style.cssText='position:fixed;z-index:100;left:5%;right:5%;top:8%;bottom:8%;width:auto;max-width:960px;margin:auto;display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:10px;overflow:hidden;box-shadow:0 16px 40px #0005';
 const row=(name,desc,actions='')=>'<div class="fmShareRow"><div><strong>'+name+'</strong><small class="muted">'+desc+'</small></div>'+actions+'</div>';
 let content='';
 if(target==='mediaVideo')content='<strong class="fmImageName">示例视频.mkv</strong><div class="fmMediaStage video fmVideoCustomBar fmVideoControlsVisible fmVideoMenuOpen" style="min-height:210px;flex:1;background:#343434"><div style="margin:auto;color:#ddd">视频画面 · 原画示例</div><div class="fmVideoBar"><input class="fmVideoTimeline" type="range" value="42"><div class="fmVideoBarRow"><div class="fmVideoBarGroup">'+lpButtons('▶','›')+'<span class="fmVideoClock">00:42 / 02:30</span></div><div class="fmVideoBarGroup right"><button class="fmVideoTextButton">原画</button><button class="fmVideoTextButton">倍速</button><button class="fmVideoBarButton">⚙</button><button class="fmVideoBarButton">☰</button><button class="fmVideoBarButton">♪</button><button class="fmVideoBarButton">⛶</button></div></div><div class="fmVideoMenu" data-kind="list"><strong>播放列表 · 3 项</strong>'+['第一集 · 示范视频.mkv','第二集 · 文件名称很长仍保持单行.mkv','第三集 · 示例.mkv'].map(x=>'<button class="fmVideoMenuChoice fmVideoPlaylistItem">'+x+'</button>').join('')+'</div></div></div><p class="fmMediaStatus muted">原画播放 · 智能线路</p>';
 else if(target==='mediaAudio')content='<div class="fmMediaStage audio"><span class="fmMediaArtwork">♫</span><strong class="fmAudioNow">示例音频.flac</strong></div><div class="fmAudioQueueTools">'+lpButtons('顺序播放','清空队列')+'</div><div class="fmAudioQueueList">'+['01 示例音频.flac','02 示例音频.mp3','03 示例音频.wav'].map(x=>'<div class="fmAudioQueueRow"><button class="fmAudioQueuePick">'+x+'</button><button>×</button></div>').join('')+'</div>';
 else if(target==='mediaImage')content='<strong class="fmImageName">示例图片.png</strong><div class="fmImageStage" style="min-height:200px;flex:1;display:grid;place-items:center;background:#343434;color:white">图片预览区域</div><div class="fmMediaStatus muted">原画查看 · 1440 × 1920</div>';
 else if(target==='filesTransfer')content='<div class="fmTransferFilters"><div class="fmTransferFilterRow"><input placeholder="搜索文件名、路径或类型"><select><option>全部任务</option></select><select><option>最近 7 天</option></select></div></div><div class="fmTransferSummary muted">执行中 1 · 成功 2</div><div class="fmTransferResults">'+row('示例压缩任务','执行中 · 38%', '<progress value="38" max="100"></progress>'+lpButtons('暂停','取消'))+row('示例下载任务','成功 · 1.2 GB',lpButtons('详情'))+'</div>';
 else if(target==='filesRecycle')content=row('示例文件.zip','WebDAV · 已移入回收站',lpButtons('恢复原位置','永久删除'))+row('示例目录','服务器 · 已移入回收站',lpButtons('恢复原位置'));
 else if(target==='filesShare')content='<input placeholder="搜索文件名称或路径">'+row('示例分享文件','有效期 2 小时',lpButtons('复制','撤销'));
 else if(target==='filesFavorites')content='<strong class="fmFavoriteHeading">常用目录 · 2 项</strong>'+['备份目录','视频目录'].map(x=>'<div class="fmFavoriteRow"><button class="fmFavoriteOpen">'+x+'</button><button>★</button></div>').join('');
 else if(target==='overviewDiagnostics')content='<div class="oiToolbar"><input placeholder="搜索检查记录">'+lpButtons('刷新')+'</div><div class="oiView">'+lpTable(['指标','当前值','状态'],[['CPU','12%','正常'],['内存','43%','正常'],['存储','56%','正常']])+'</div>';
 else content='<div class="fmToolbar">'+lpButtons('当前及子目录','搜索','停止')+'</div><label class="field"><span>搜索名称</span><input placeholder="文件名"></label><p class="muted">只读布局示例，不执行真实操作。</p>';
 node.innerHTML='<header class="dialogWindowBar"><strong>'+title+'</strong><span style="margin-left:auto">□ ×</span></header><div class="externalEditorBody" style="display:flex;flex-direction:column;gap:8px;padding:10px;min-height:0;flex:1;overflow:auto">'+content+'</div><footer class="externalEditorFoot actions" style="padding:8px">'+lpButtons('刷新','关闭')+'</footer>';
 doc.body.append(node);
}
function layoutPreviewDocument(html,target,device,appearance,live={nodes:{},countries:[],total:0}){
 const doc=new DOMParser().parseFromString(html,'text/html'),get=id=>doc.getElementById(id),set=(id,body)=>{const n=get(id);if(n)n.innerHTML=body;},show=(id,visible=true)=>{const n=get(id);if(n)n.hidden=!visible;},text=(id,value)=>{if(get(id))get(id).textContent=value;};
 const root=spacingPages[target]?.root;if(!root||!doc.querySelector(root))throw Error('预览页面不存在');
 // Only the static stylesheet links are allowed. Scripts and executable/embed elements are removed.
 doc.querySelectorAll('script,iframe,object,embed,dialog,base,meta[http-equiv],link:not([rel="stylesheet"])').forEach(n=>n.remove());
 doc.querySelectorAll('link[rel="stylesheet"]').forEach(n=>{if(!/^\/(?:ui|help-ui|mobile-shell|mobile-tasks|mobile-files|mobile-management|mobile-pagination)\.css(?:\?v=[\d.]+)?$/.test(n.getAttribute('href')||''))n.remove();});
 const policy=doc.createElement('meta');policy.httpEquiv='Content-Security-Policy';policy.content="default-src 'none'; script-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'none'; form-action 'none'; base-uri 'none'";doc.head.prepend(policy);
 for(const n of doc.querySelectorAll('*'))for(const a of [...n.attributes])if(/^on/i.test(a.name)||['srcdoc','formaction','action','ping'].includes(a.name))n.removeAttribute(a.name);
 doc.documentElement.dataset.layoutPreview=target;
 for(const [k,v] of Object.entries(appearance.attributes))doc.documentElement.setAttribute(k,v);
 for(const [k,v] of Object.entries(appearance.vars))doc.documentElement.style.setProperty(k,v);
 doc.body.className=appearance.bodyClass||'';
 doc.body.dataset.spacingActive=target;
 if(live.root){const page=doc.importNode(live.root,true);page.hidden=false;doc.querySelector(root).replaceWith(page);}
 for(const [id,node] of [['appSidebar',live.sidebar],['navOpen',live.navOpen]])if(node&&get(id))get(id).replaceWith(doc.importNode(node,true));
 layoutPreviewNavigation(doc,device==='desktop'?901:680,appearance.navPinned);
 doc.querySelectorAll('main > .view').forEach(n=>{n.hidden=n!==doc.querySelector(root);});
 // Preserve real navigation, including the actual active module and child page.
 const navView=target.startsWith('unified')?target:root.slice(1);
 doc.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===navView));
 if(target.startsWith('setting')){
  const key=target.slice(7,8).toLowerCase()+target.slice(8);show('settingsNavChildren');
  doc.querySelectorAll('[data-setting]').forEach(n=>n.classList.toggle('active',n.dataset.setting===key));
 }
 if(target.startsWith('unified'))show('unifiedNavChildren');
 const copy=(id,empty)=>{const n=get(id),source=live.nodes[id];if(!n)return false;if(source){n.replaceChildren(...Array.from(source.childNodes,x=>doc.importNode(x,true)));return true;}if(empty!==undefined)n.innerHTML=empty;return false;};
 if(target==='filesView'){
  const host=get('fmStorageHost'),template=get('fmWindowTemplate');
  if(host&&!host.querySelector('.fmStoragePanel')&&template){
   const panel=template.content.querySelector('.fmStoragePanel')?.cloneNode(true);
   if(panel){
    for(const node of panel.querySelectorAll('[id]'))node.dataset.fmId=node.id;
    panel.querySelector('.fmConnectionTypes').innerHTML=['WebDAV','GitHub','服务器','本地','网盘'].map((name,i)=>'<button class="fmConnectionType'+(i===0?' active':'')+'"><span>'+name+'</span><small>2</small></button>').join('');
    panel.querySelector('#fmConnectionCurrentName').textContent='WebDAV · 默认连接';
    panel.querySelector('.fmConnectionSections').innerHTML='<div class="fmConnectionSection"><h4 class="fmConnectionSectionTitle">连接列表 · 布局示例</h4>'+['默认连接','备用连接','示例存储空间'].map(name=>'<div class="fmConnectionOption"><button class="fmConnectionPick"><span>'+name+'</span></button><button class="fmConnectionFavorite">☆</button></div>').join('')+'</div>';
    host.append(panel);
   }
  }
  if(host){host.hidden=false;const panel=[...host.querySelectorAll('.fmStoragePanel')].find(n=>!n.hidden)||host.querySelector('.fmStoragePanel');if(panel){panel.hidden=false;const menu=panel.querySelector('.fmConnectionPickerMenu');if(menu){menu.hidden=false;menu.style.cssText='';menu.classList.add('fmPickerLayoutPreview');}}}
 }
 if(live.root){
  if(target==='overview'||target==='quality'){
   const q=target==='quality';show('overviewMetrics',!q);show('syncStatusModule',!q);show('dnsStatusModule',!q);show('qualityStatusModule',q);
   for(const [id,current] of [['systemOverviewRefresh',!q],['systemQualityTab',q]]){const b=get(id);if(b){b.classList.toggle('active',current);b.setAttribute('aria-pressed',String(current));}}
  }
 }else if(target==='overview'||target==='quality'){
  const q=target==='quality';show('overviewMetrics',!q);show('syncStatusModule',!q);show('dnsStatusModule',!q);show('qualityStatusModule',q);
  get('systemOverviewRefresh')?.classList.toggle('active',!q);get('systemQualityTab')?.classList.toggle('active',q);
  if(!q){
   copy('overviewMetrics');copy('syncStatusGroup',lpEmpty('暂无同步状态'));copy('dnsStatusGroup',lpEmpty('暂无 DNS 状态'));
   for(const id of ['running','runningHint','count','errorCount','last','lastDate','taskBadge','dnsTaskBadge'])copy(id);
  }else{
   const sources=live.sources||[],snap=live.quality;
   set('qualitySource',sources.map(x=>'<option'+(x.id===live.source?.id?' selected':'')+'>'+lpEscape(x.target||x.name||x.id)+'</option>').join(''));
   if(!snap)set('qualityResults',lpEmpty(live.error||'暂无已读取的统计数据'));
   else{
    const lead=live.countries.find(c=>!c.unknown);
    set('qualityResults','<div class="qualityMetrics">'+[['优选 IP 总数',snap.total],['国家 / 地区',snap.country_count],['IP 数最多的地区',lead?.name||'—']].map(([n,v])=>'<article class="qualityMetric qualityMetricModern"><div class="qualityMetricInfo"><span class="qualityMetricLabel">'+lpEscape(n)+'</span><div class="qualityMetricValue"><strong>'+lpEscape(v)+'</strong></div></div></article>').join('')+'</div><div class="qualityListing"><div class="qualityListHead"><h3>国家 / 地区分布</h3><span class="muted">'+lpEscape(snap.days)+' 天 · '+lpEscape(snap.total)+' 个 IP</span></div><div class="qualityRankGrid"></div><div class="listPager qualityAutoPager"><div class="statusPagerNote qualityPagerNote"><i class="dot"></i><span>表格可按周期或全部数据统计，TXT 按全量统计。结果仅在手动读取或删除成功后更新。</span></div><div class="qualityPagerControls"><div class="pagerMeta"><span class="muted qualityPagerCount pagerCount">共 '+live.countries.length+' 项</span><select aria-label="每页数量"><option value="auto">自动</option><option value="5">5项/页</option><option value="10">10项/页</option><option value="20">20项/页</option><option value="50">50项/页</option><option value="100">100项/页</option></select></div><div class="pagerNavigation"><button class="secondary pagerPrev" aria-label="上一页">‹</button><strong class="qualityPagerDesktopPage pagerDesktopPage">1 / 1</strong><button class="secondary pagerNext" aria-label="下一页">›</button><span class="muted qualityPagerJumpLabel pagerJumpLabel">前往</span><input type="number" class="pagerPageInput" aria-label="跳转页码" min="1" value="1"><span class="muted qualityPagerJumpLabel pagerJumpLabel">页</span><span class="qualityPagerMobileTotal pagerMobileTotal">/ 1</span></div></div></div></div>');
   }
  }
 }else if(target==='tasksView'||target==='dnsView')copy(target==='tasksView'?'tasks':'dnsTasks',lpEmpty('暂无任务'));
 else if(target.startsWith('unified')){
  const mode={unifiedArchiveView:'archive',unifiedOnewayView:'oneway',unifiedTwowayView:'twoway'}[target],jobs=(live.jobs||[]).filter(j=>j.mode===mode);
  set('unifiedContent',jobs.length?jobs.map(j=>'<article class="unifiedCard"><div class="unifiedCardHead"><div class="unifiedCardHeadContent"><div class="taskIdentity unifiedIdentity"><span class="taskIcon">'+(mode==='archive'?'⇧':mode==='oneway'?'→':'⇄')+'</span><div class="unifiedIdentityText"><strong>'+lpEscape(j.name)+'</strong><span class="tag">'+lpEscape(j.copy_pending?'待配置':j.enabled?j.state:'已暂停')+'</span></div></div><div class="actions taskCardHeadActions unifiedSwitchRow" data-no-help><label class="check unifiedTaskSwitch"><input type="checkbox" '+(j.enabled?'checked':'')+' disabled><span>'+lpEscape(j.enabled?'已启用':'已停用')+'</span></label></div></div><div class="unifiedHeadTools" data-no-help><button class="taskDragHandle unifiedDragHandle">⠿</button><div class="unifiedCopyDelete">'+lpButtons('复制','删除')+'</div></div></div><div class="unifiedCardCore"><div class="unifiedRoute"><div class="unifiedEndpoint"><div class="unifiedEndpointLabel"><small>'+(mode==='twoway'?'端 A':'源端')+'</small><strong>'+lpEscape(j.a?.service||'本地')+'</strong></div><span class="unifiedEndpointPath">'+lpEscape(j.a?.path)+'</span></div><b class="unifiedArrow">'+(mode==='twoway'?'⇄':'→')+'</b><div class="unifiedEndpoint"><div class="unifiedEndpointLabel"><small>'+(mode==='twoway'?'端 B':'目标端')+'</small><strong>'+lpEscape(j.b?.service||'本地')+'</strong></div><span class="unifiedEndpointPath">'+lpEscape(j.b?.path)+'</span></div></div><div class="unifiedCardStatus"><div class="unifiedTiming"><span class="unifiedTimeItem"><small>最近</small><b>—</b></span><span class="unifiedTimeItem"><small>下次</small><b>—</b></span></div><p class="muted unifiedMeta">'+lpEscape(j.message||'')+'</p></div></div><div class="actions unifiedActions">'+lpButtons('立即执行','编辑',mode==='archive'?'备份历史':'传输队列',mode==='archive'?'执行记录':'同步管理')+'</div></article>').join(''):lpEmpty(live.error||'暂无任务'));
 }else if(target==='filesView'){
  copy('fmDesktop',lpEmpty('暂无已打开的文件窗口'));copy('fmWindowTabs');copy('fmDockCount');
 }else if(target.startsWith('terminal')){
  show('termMain',target==='terminalMain'||target==='terminalFiles');show('serverPanel',target==='terminalHosts');show('termAux',target==='terminalCommands'||target==='terminalSettings');
  const tabs={terminalMain:'termMainTab',terminalFiles:'termMainTab',terminalHosts:'termHostsTab',terminalCommands:'termCommandsTab',terminalSettings:'termSettingsTab'};
  for(const [k,id] of Object.entries(tabs))get(id)?.classList.toggle('active',k===target);
  if(target==='terminalMain'||target==='terminalFiles'){
   copy('termStatus');copy('termTabs');copy('termHost');show('termSessionBar',!!live.nodes.termTabs?.children.length);
   set('termScreens','<div class="termScreen" style="height:100%;padding:16px;font-family:monospace;background:#101820;color:#b9e3bc">'+lpEscape(live.nodes.termTabs?.children.length?'已存在终端会话 · 不复制会话输出':'暂无终端会话')+'</div>');show('termDivider',false);show('termFiles',false);if(target==='terminalFiles'){const file=lpFileWindow(doc,true);if(file){get('termFiles').replaceChildren(file);show('termFiles');show('termDivider');get('termFiles').style.cssText='width:52%;flex:1';}}
  }else if(target==='terminalHosts'){
   const rows=(live.hosts||[]).map(h=>[lpEscape(h.label),lpEscape(h.host),lpEscape(h.port),lpEscape(h.protocol),lpButtons('检测','编辑')]);
   set('serverContent',rows.length?'<div class="termHostTableWrap">'+lpTable(['名称','主机地址','端口','协议','操作'],rows,'termHostTable')+'</div>':lpEmpty(live.error||'暂无主机'));
  }else if(target==='terminalCommands'){
   get('termAux')?.classList.add('terminalCommandsPage');
   if(!live.root&&!copy('termAux')){
    let size=20;try{size=uiPageState('terminal.commands').size;}catch(_){}if(!Number.isInteger(size)||size<1||size>1000)size=20;
    const commands=live.commands||[],rows=commands.slice(0,size).map(c=>['<input type="checkbox" disabled>',lpEscape(c.name),lpEscape(c.command),lpEscape(c.group||'未分组'),'<div class="actions">'+lpButtons('编辑')+'</div>']);
    const table=lpTable(['<input type="checkbox" disabled>','名称','命令','分组','操作'],rows,'termHostTable commandManagementTable').replace('<table ','<table data-fit-page-size="'+size+'" ');
    set('termAux','<div class="termHostToolbar">'+lpButtons('＋ 创建命令','网络命令库','分组','删除','导入','导出')+'<div class="managementFilters"><select><option>全部分组</option></select><input placeholder="搜索命令"></div></div><div class="termHostTableWrap">'+table+'</div><div class="listPager"><span class="muted">共 '+commands.length+' 条</span><select><option>'+size+'条/页</option></select>'+lpButtons('‹')+'<strong>1 / '+Math.max(1,Math.ceil(commands.length/size))+'</strong>'+lpButtons('›')+'<span>前往</span><input type="number" value="1"><span>页</span></div>');
   }
  }else if(!copy('termAux')){
   const fields=Object.entries(live.terminalPrefs||{}).filter(([k,v])=>['fontSize','fontFamily','theme','cursorStyle','scrollback','ratio'].includes(k)&&['string','number'].includes(typeof v)).map(([k,v])=>[lpEscape(k),lpEscape(v)]);
   set('termAux','<div class="settingsStudio"><section class="terminalSettingsCard panel"><h3>当前终端配置</h3>'+lpFields(fields)+'</section></div>');
  }
 }else if(target.startsWith('setting'))lpRealSettings(doc,target,live);
 else if(target==='logsView'){copy('logs','<tr><td colspan="5">暂无日志</td></tr>');copy('logCount');copy('logPager');}
 if(target==='filesView'&&!get('fmDesktop')?.querySelector('.fmWindow')){const sample=lpFileWindow(doc);if(sample)get('fmDesktop').replaceChildren(sample);}
 if(Object.hasOwn(spacingExtraTargets,target))lpExtraDialog(doc,target);
 // Scrub copied live markup as well as the original static template.
 doc.querySelectorAll('script,iframe,object,embed,dialog,canvas,video,audio,base,meta[http-equiv]:not([http-equiv="Content-Security-Policy"])').forEach(n=>n.remove());
 doc.querySelectorAll('link').forEach(n=>{if(n.rel!=='stylesheet'||!/^\/(?:ui|help-ui|mobile-shell|mobile-tasks|mobile-files|mobile-management|mobile-pagination)\.css(?:\?v=[\d.]+)?$/.test(n.getAttribute('href')||''))n.remove();});
 for(const n of doc.querySelectorAll('*'))for(const a of [...n.attributes])if(/^on/i.test(a.name)||['srcdoc','formaction','action','ping','href','src','srcset'].includes(a.name)&&!n.matches('link[rel=stylesheet]'))n.removeAttribute(a.name);
 // Make the preview inert without changing the visual disabled states of actual controls.
 doc.body.setAttribute('inert','');
 doc.querySelectorAll('template').forEach(n=>n.remove());
 const baseStyle=doc.createElement('style');baseStyle.textContent='html,body{margin:0} body{pointer-events:none} [hidden]{display:none!important}';doc.head.append(baseStyle);
 const customStyle=doc.createElement('style');customStyle.id='layoutPreviewRules';doc.head.append(customStyle);
 return '<!doctype html>'+doc.documentElement.outerHTML;
}
function layoutPreviewAppearance(){
 const attrs={},vars={},root=document.documentElement;
 for(const k of ['data-theme','data-palette','data-density','data-system-density','data-system-dialog-mode'])if(root.hasAttribute(k))attrs[k]=root.getAttribute(k);
 for(const n of [root,document.body])for(let i=0;i<n.style.length;i++){const k=n.style[i];if(k.startsWith('--')&&!/url\s*\(/i.test(n.style.getPropertyValue(k)))vars[k]=n.style.getPropertyValue(k);}
 let pinned=true;try{pinned=localStorage.getItem('ipsync.navPinned')!=='false';if(typeof navPinned==='boolean')pinned=navPinned;}catch(_){}
 return {attributes:attrs,vars,navPinned:pinned,bodyClass:document.body.className};
}
// Shared geometry calculation for production and preview.
function layoutQualityGeometry(doc,win,listing,grid,pager,values,mobile,total,height=win.innerHeight){
 const device=mobile?'mobile':'desktop',style=win.getComputedStyle(grid),rowGap=Math.max(0,parseFloat(style.rowGap)||0),columnGap=Math.max(0,parseFloat(style.columnGap)||0);
 const requested=spacingResolved(values,device,'qualityRank','workHeight').value||0;
 // Only resize the country grid; measure existing outer content (including the pager and any notes).
 // The previous grid height cancels out so resizing is stable, including when the pager first renders.
 const {scroll}=taskPageViewport(grid,win),main=grid.closest('main'),bottom=Math.max(0,parseFloat(main?win.getComputedStyle(main).paddingBottom:'3')||0);
 const end=grid.closest('#statusPanel')||listing;
 const available=grid.getBoundingClientRect().height+height-bottom-scroll-end.getBoundingClientRect().bottom;
 const actualHeight=requested||(mobile?Math.max(460,height-240):Math.max(0,Math.floor(available*64)/64));
 const availableWidth=Math.max(1,(grid.clientWidth||listing.clientWidth)-(parseFloat(style.paddingLeft)||0)-(parseFloat(style.paddingRight)||0));
 const insets=['paddingTop','paddingBottom','borderTopWidth','borderBottomWidth'].reduce((sum,k)=>sum+(parseFloat(style[k])||0),0);
 const capacity=rankCapacity(availableWidth,Math.max(0,actualHeight-insets),total,mobile,rowGap,spacingResolved(values,device,'qualityRank','rankColumns').value||(mobile?1:2),spacingResolved(values,device,'qualityRank','rowMinHeight').value??(mobile?46:54),columnGap,spacingResolved(values,device,'qualityRank','rankRowCount').value);
 const gridHeight=!mobile&&!requested?Math.max(actualHeight,capacity.rowHeight*capacity.rows+rowGap*(capacity.rows-1)+insets):Math.max(actualHeight,capacity.rowHeight+insets);
 return {capacity,rowGap,actualHeight,rowHeight:capacity.rowHeight,gridHeight};
}
function layoutPreviewRank(doc,win,values,device,height,live){
 const grid=doc.querySelector('.qualityRankGrid'),listing=doc.querySelector('.qualityListing'),pager=doc.querySelector('.qualityAutoPager');if(!grid||!listing||!pager||!listing.clientWidth||!live.countries.length)return;
 const g=layoutQualityGeometry(doc,win,listing,grid,pager,values,device==='mobile',live.countries.length,height);
 const mode=live.rankSize||'auto',size=rankPageSize(mode,g.capacity,device!=='mobile'),pages=Math.max(1,Math.ceil(live.countries.length/size)),page=Math.min(pages,live.rankPage||1),start=(page-1)*size;
 const visible=live.countries.slice(start,start+size),used=Math.max(1,Math.ceil(visible.length/g.capacity.columns)),cap={...g.capacity,size};
 grid.style.setProperty('--rank-cols',String(cap.columns));grid.style.setProperty('--rank-rows',String(Math.max(cap.rows,used)));grid.style.setProperty('--rank-row-height',g.rowHeight+'px');grid.style.height=device==='mobile'?'auto':g.gridHeight+'px';grid.style.minHeight='0';grid.innerHTML=lpRealRankRows(cap,visible,live.total,start);
 const count=pager.querySelector('.qualityPagerDesktopPage');if(count)count.textContent=page+' / '+pages;
 const totalLabel=pager.querySelector('.pagerMobileTotal');if(totalLabel)totalLabel.textContent='/ '+pages;
 pager.querySelector('.pagerNavigation')?.style.setProperty('--pager-page-digits',String(String(pages).length));
 const prev=pager.querySelector('.pagerPrev'),next=pager.querySelector('.pagerNext');if(prev)prev.disabled=page<=1;if(next)next.disabled=page>=pages;
 const jump=pager.querySelector('input[type=number]');if(jump){jump.value=page;jump.max=pages;}
 const select=pager.querySelector('select');if(select&&device!=='mobile'){const option=doc.createElement('option');option.value='auto';option.textContent=cap.columns*cap.rows+' 项/页';select.replaceChildren(option);select.value='auto';select.disabled=true;}else{const auto=pager.querySelector('option[value=auto]');if(auto){auto.textContent='自动·'+cap.columns*cap.rows+'项';auto.title='自动 · '+cap.columns*cap.rows+' 项/页';}if(select){if(![...select.options].some(o=>o.value===String(mode))){const option=doc.createElement('option');option.value=String(mode);option.textContent=mode+'项/页';select.append(option);}select.value=String(mode);}}
}
function layoutPreviewOverviewPagination(doc,win){
 if(win.innerWidth>900)for(const id of ['statusList','dnsStatusList']){
  const list=doc.getElementById(id);if(!list)continue;
  const rows=[...list.children].filter(n=>n.matches('.stateRow')),pager=list.nextElementSibling;
  const mobile=false,size=overviewPageFit(list,win),first=Math.max(0,rows.findIndex(n=>!n.hidden)),page=Math.floor(first/size)+1,pages=Math.max(1,Math.ceil(rows.length/size));
  rows.forEach((n,i)=>n.hidden=i<(page-1)*size||i>=page*size);
  if(!pager?.classList.contains('listPager'))continue;
  const select=pager.querySelector('select');if(select){const options=mobile?[...new Set([5,10,15,20,50,100,size])].sort((a,b)=>a-b):[size];select.replaceChildren();for(const value of options){const option=doc.createElement('option');option.value=String(value);option.textContent=value+'条/页';select.append(option);}if(mobile){const option=doc.createElement('option');option.value='custom';option.textContent='自定义…';select.append(option);}select.value=String(size);select.disabled=!mobile;}
  const count=pager.querySelector('strong');if(count)count.textContent=page+' / '+pages;const total=pager.querySelector('.pagerMobileTotal');if(total)total.textContent='/ '+pages;pager.querySelector('.pagerNavigation')?.style.setProperty('--pager-page-digits',String(String(pages).length));
  const input=pager.querySelector('input[type=number]');if(input){input.value=String(page);input.max=String(pages);}
  const buttons=pager.querySelectorAll('button');if(buttons[0])buttons[0].disabled=page<=1;if(buttons[1])buttons[1].disabled=page>=pages;
 }
 overviewStatusResize(doc,win);
}
function layoutPreviewTaskPagination(doc,win,target){
 const root=doc.getElementById(target.startsWith('unified')?'unifiedContent':target==='tasksView'?'tasks':'dnsTasks');
 if(!root)return;
 const rows=[...root.children].filter(n=>n.matches('.task,.unifiedCard'));
 if(!rows.length)return;
 let pager=root.nextElementSibling;
 if(!pager?.classList.contains('listPager')){
  pager=doc.createElement('div');pager.className='listPager listPagerWithTotal';pager.innerHTML='<div class="pagerMeta"><span class="muted pagerCount">共 '+rows.length+' 条</span><select aria-label="每页数量"></select></div><div class="pagerNavigation"><button class="secondary pagerPrev" aria-label="上一页">‹</button><strong class="pagerDesktopPage">1 / 1</strong><button class="secondary pagerNext" aria-label="下一页">›</button><span class="muted pagerJumpLabel">前往</span><input class="pagerPageInput" type="number" aria-label="跳转页码" min="1" value="1"><span class="muted pagerJumpLabel">页</span><span class="pagerMobileTotal">/ 1</span></div>';root.after(pager);
 }
 const first=Math.max(0,rows.findIndex(n=>!n.hidden)),mobile=win.innerWidth<=900,defaultSize=taskPageFit(root,pager,win);
 const key=target.startsWith('unified')?'unifiedContent.'+({unifiedArchiveView:'archive',unifiedOnewayView:'oneway',unifiedTwowayView:'twoway'}[target]):root.id;
 const size=mobile&&typeof uiPageState==='function'?uiPageState(key,defaultSize).size:defaultSize;
 if(size===null)return;
 const page=Math.floor(first/size)+1,pages=Math.max(1,Math.ceil(rows.length/size));
 rows.forEach((n,i)=>n.hidden=i<(page-1)*size||i>=page*size);
 const select=pager.querySelector('select');if(select){const options=mobile?[...new Set([5,10,15,20,50,100,size])].sort((a,b)=>a-b):[size];select.replaceChildren();for(const value of options){const option=doc.createElement('option');option.value=String(value);option.textContent=value+'条/页';select.append(option);}if(mobile){const option=doc.createElement('option');option.value='custom';option.textContent='自定义…';select.append(option);}select.value=String(size);select.disabled=!mobile;}
 const count=pager.querySelector('strong');if(count)count.textContent=page+' / '+pages;const total=pager.querySelector('.pagerMobileTotal');if(total)total.textContent='/ '+pages;pager.querySelector('.pagerNavigation')?.style.setProperty('--pager-page-digits',String(String(pages).length));
 const input=pager.querySelector('input[type=number]');if(input){input.value=String(page);input.max=String(pages);}
 const buttons=pager.querySelectorAll('button');if(buttons[0])buttons[0].disabled=page<=1;if(buttons[1])buttons[1].disabled=page>=pages;
 taskPageFooter(root,pager,win);
}
function createLayoutRealPreview(container,scope,device,onMeasurements=()=>{}){
 if(layoutPreviewDispose)layoutPreviewDispose();
 let state=layoutPreviewState(device),target=layoutPreviewTarget(scope,layoutPreviewLastPage),values=spacingRead(),live={nodes:{},countries:[],total:0},actualViewport=null,loaded=false,revision=0,disposed=false,observer=null,raf=0;
 const box=el('div',undefined,'layoutRealPreview'),bar=el('div',undefined,'layoutPreviewControls'),size=el('select'),diagonalSelect=el('select'),systemScale=el('select'),browserScale=el('select'),zoom=el('select'),stage=el('div',undefined,'layoutPreviewStage'),holder=el('div',undefined,'layoutPreviewScaled'),iframe=el('iframe'),status=el('p','正在加载页面模板…','muted layoutPreviewMessage'),dimension=el('small','','muted layoutPreviewDimensions');
 function option(select,v,label){const o=el('option',label);o.value=v;select.append(o);}
 iframe.title='只读真实页面样式预览';iframe.setAttribute('sandbox','allow-same-origin');iframe.setAttribute('referrerpolicy','no-referrer');iframe.setAttribute('tabindex','-1');iframe.setAttribute('aria-hidden','true');
 iframe.hidden=true;dimension.hidden=true;holder.append(iframe);stage.append(holder);
 const resizeBar=el('div',undefined,'layoutPreviewResizeBar'),canvasLabel=el('small','','layoutPreviewCanvasSize'),grip=el('button','↘','layoutPreviewResizeGrip');
 grip.type='button';grip.setAttribute('aria-label','拖动调节画布大小');grip.title='拖动右下角调整宽高；也可用方向键，Shift 加速';
 const resetCanvas=button('恢复画布',()=>{setCanvas(null);resize();},'secondary layoutPreviewCanvasReset');
 resizeBar.append(canvasLabel,resetCanvas,grip);box.append(bar,dimension,stage,resizeBar,status);
 const pageSelect=el('select');pageSelect.setAttribute('aria-label','预览页面');
 for(const p of layoutPreviewPages)option(pageSelect,p,spacingPages[p].label.trim());
 pageSelect.value=target;pageSelect.disabled=scope!=='global'&&scope!=='sidebar'&&scope!=='settings'&&scope!=='terminalView';
 if(scope==='settings'||scope==='terminalView')for(const o of pageSelect.options)o.disabled=scope==='settings'?!o.value.startsWith('setting'):!o.value.startsWith('terminal');
 pageSelect.onchange=()=>{target=pageSelect.value;layoutPreviewLastPage=target;build();};
 if(!pageSelect.disabled)bar.append(pageSelect);
 for(const [k,v] of Object.entries(layoutPreviewSizes[device]))option(size,k,v[2]);option(size,'custom','自定义宽高');size.value=state.size;size.setAttribute('aria-label','显示器分辨率');
 for(const inches of layoutPreviewDiagonals[device])option(diagonalSelect,String(inches),inches+' 英寸');
 option(diagonalSelect,'custom','自定义英寸');diagonalSelect.value=state.diagonalMode==='custom'?'custom':String(state.diagonal);diagonalSelect.setAttribute('aria-label','屏幕尺寸');
 for(const value of layoutPreviewScales)option(systemScale,String(value),value+'%'+(value===100?' · 原始大小':value===125?' · 放大 25%':''));systemScale.value=String(state.systemScale);systemScale.setAttribute('aria-label','系统显示缩放');
 for(const n of layoutPreviewBrowserScales)option(browserScale,String(n),n+'%');browserScale.value=String(state.browserScale);browserScale.setAttribute('aria-label','浏览器缩放');
 for(const [v,n] of [['canvas','等比例填充画布'],['auto','自适应'],['physical','按屏幕尺寸对比'],['25','25%'],['50','50%'],['75','75%'],['100','100%']])option(zoom,v,n);zoom.value=state.zoom;zoom.setAttribute('aria-label','预览显示缩放');
 const custom=el('div',undefined,'layoutPreviewCustom'),width=el('input'),height=el('input');
 width.type=height.type='number';width.min=device==='mobile'?300:681;width.max=device==='mobile'?680:7680;height.min=480;height.max=4320;width.value=state.width;height.value=state.height;width.setAttribute('aria-label','自定义宽度');height.setAttribute('aria-label','自定义高度');custom.append(width,el('span','×'),height,el('span','px'));custom.hidden=state.size!=='custom';
 const diagonalCustom=el('div',undefined,'layoutPreviewCustom'),diagonalInput=el('input');
 diagonalInput.type='number';diagonalInput.min=device==='desktop'?10:3;diagonalInput.max=device==='desktop'?100:12;diagonalInput.step='0.1';diagonalInput.value=state.diagonal;diagonalInput.setAttribute('aria-label','自定义屏幕英寸');
 diagonalCustom.append(el('span','屏幕对角线'),diagonalInput,el('span','英寸'));diagonalCustom.hidden=state.diagonalMode!=='custom';
 function remember(){layoutPreviewRemember(device,state);}
 function usePhysicalComparison(){state.zoom='physical';zoom.value='physical';remember();resize();}
 diagonalSelect.onchange=()=>{
  if(diagonalSelect.value==='custom'){state.diagonalMode='custom';diagonalInput.value=state.diagonal;diagonalCustom.hidden=false;usePhysicalComparison();return;}
  state={...state,diagonal:Number(diagonalSelect.value),diagonalMode:'preset'};diagonalCustom.hidden=true;diagonalInput.value=state.diagonal;usePhysicalComparison();
 };
 diagonalInput.onchange=()=>{
  const n=Number(diagonalInput.value);
  if(!Number.isFinite(n)||n<Number(diagonalInput.min)||n>Number(diagonalInput.max)){diagonalInput.value=state.diagonal;return;}
  state={...state,diagonal:Math.round(n*10)/10,diagonalMode:'custom'};diagonalInput.value=state.diagonal;usePhysicalComparison();
 };
 function syncCustom(){leaveActualViewport();const w=Number(width.value),h=Number(height.value);if(!Number.isInteger(w)||!Number.isInteger(h)||w<Number(width.min)||w>Number(width.max)||h<480||h>4320){width.value=state.width;height.value=state.height;return;}state={...state,width:w,height:h};remember();resize();}
 width.onchange=height.onchange=syncCustom;
 size.onchange=()=>{leaveActualViewport();state.size=size.value;custom.hidden=state.size!=='custom';remember();resize();};
 systemScale.onchange=()=>{leaveActualViewport();state=layoutPreviewNormalize(device,{...state,systemScale:Number(systemScale.value)});remember();resize();};
 browserScale.onchange=()=>{leaveActualViewport();state=layoutPreviewNormalize(device,{...state,browserScale:Number(browserScale.value)});remember();resize();};
 zoom.onchange=()=>{state.zoom=zoom.value;remember();resize();};
 let portal=null,fullCanvas=null,drag=null;
 function canvasAvailableWidth(){
  const css=getComputedStyle(box);return Math.max(1,box.clientWidth-(parseFloat(css.paddingLeft)||0)-(parseFloat(css.paddingRight)||0));
 }
 function canvasPreference(){return portal?fullCanvas:state.canvas;}
 function applyCanvasSize(){
  const pref=canvasPreference(),width=pref?'min(100%, '+pref.width+'px)':'100%';
  stage.style.width=resizeBar.style.width=width;
  stage.style.height=pref?pref.height+'px':'';
  box.classList.toggle('layoutPreviewManualCanvas',!!pref);
 }
 function setCanvas(pref){
  if(portal)fullCanvas=pref;else state.canvas=pref;
  applyCanvasSize();if(!drag)remember();
 }
 function useCanvasFit(){state.zoom='canvas';zoom.value='canvas';}
 function adjustCanvas(width,height){
  useCanvasFit();setCanvas(layoutPreviewCanvasSize(width,height,canvasAvailableWidth()));resize();
 }
 function endDrag(e){
  if(!drag||e.pointerId!==drag.id)return;
  drag=null;box.classList.remove('layoutPreviewDragging');remember();
  if(grip.hasPointerCapture(e.pointerId))grip.releasePointerCapture(e.pointerId);
 }
 grip.addEventListener('pointerdown',e=>{
  if(e.button!==0||drag)return;
  e.preventDefault();const rect=stage.getBoundingClientRect();
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,width:rect.width,height:rect.height};
  grip.setPointerCapture(e.pointerId);box.classList.add('layoutPreviewDragging');
 });
 grip.addEventListener('pointermove',e=>{
  if(!drag||e.pointerId!==drag.id)return;
  e.preventDefault();adjustCanvas(drag.width+e.clientX-drag.x,drag.height+e.clientY-drag.y);
 });
 for(const event of ['pointerup','pointercancel','lostpointercapture'])grip.addEventListener(event,endDrag);
 grip.addEventListener('keydown',e=>{
  const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];if(!delta)return;
  e.preventDefault();const rect=stage.getBoundingClientRect(),step=e.shiftKey?80:20;
  adjustCanvas(rect.width+delta[0]*step,rect.height+delta[1]*step);
 });
 function closeFull(){
  if(!portal)return;container.append(box);portal.remove();portal=null;fullCanvas=null;box.classList.remove('layoutPreviewExpanded');full.textContent='全屏';applyCanvasSize();resize();
 }
 const full=button('全屏',()=>{
  if(portal){closeFull();return;}
  // A body-level portal avoids the containing block created by the layout editor's container queries.
  portal=el('div',undefined,'spacingStudio layoutPreviewPortal');portal.setAttribute('role','region');portal.setAttribute('aria-label','全屏布局预览');document.body.append(portal);portal.append(box);box.classList.add('layoutPreviewExpanded');fullCanvas=null;full.textContent='退出全屏';applyCanvasSize();resize();
 },'secondary');
 const esc=e=>{if(e.key==='Escape'&&portal)closeFull();};
 document.addEventListener('keydown',esc);
 function labeled(label,control){const wrap=el('label',undefined,'layoutPreviewControl');wrap.append(el('span',label,'layoutPreviewControlLabel'),control);return wrap;}
 bar.append(labeled('屏幕尺寸',diagonalSelect),labeled(device==='desktop'?'显示器分辨率':'移动端逻辑尺寸',size));if(device==='desktop')bar.append(labeled('系统显示缩放（DPI）',systemScale));const currentViewportButton=button('当前浏览器视口',()=>{
  actualViewport=actualViewport?null:layoutPreviewChromeViewport(window.screen,{width:window.outerWidth,height:window.outerHeight},{width:window.innerWidth,height:window.innerHeight});
  currentViewportButton.setAttribute('aria-pressed',String(!!actualViewport));resize();
 },'secondary');
 currentViewportButton.setAttribute('aria-pressed','false');
 function leaveActualViewport(){actualViewport=null;currentViewportButton.setAttribute('aria-pressed','false');}
 const viewportResize=()=>{if(actualViewport)actualViewport=layoutPreviewChromeViewport(window.screen,{width:window.outerWidth,height:window.outerHeight},{width:window.innerWidth,height:window.innerHeight});if(actualViewport)resize();};window.addEventListener('resize',viewportResize);
 bar.append(labeled('浏览器缩放',browserScale),labeled('预览显示缩放',zoom),currentViewportButton,button('当前设备',()=>{leaveActualViewport();const d=layoutPreviewDetected(device,window.screen,window.devicePixelRatio);if(!d){notice('当前设备尺寸与所选设备类型不匹配');return;}state=layoutPreviewNormalize(device,{...state,...d,browserScale:100});size.value=state.size;systemScale.value=String(state.systemScale);browserScale.value=String(state.browserScale);width.value=state.width;height.value=state.height;custom.hidden=state.size!=='custom';remember();resize();},'secondary'),button('刷新数据',()=>build(),'secondary'),full);box.insertBefore(custom,dimension);box.insertBefore(diagonalCustom,dimension);container.append(box);applyCanvasSize();
 function previewGeometry(){return layoutPreviewGeometry(device,state,Math.max(1,stage.clientWidth||320),stage.clientHeight||Math.max(1,Math.round(window.innerHeight*.56)),actualViewport);}
 function resize(){
  if(disposed||!stage.clientWidth||!stage.clientHeight)return;
  const g=previewGeometry();
  canvasLabel.textContent='画布 '+Math.round(stage.getBoundingClientRect().width)+' × '+Math.round(stage.getBoundingClientRect().height)+' px · 拖动右下角';
  iframe.style.width=g.width+'px';iframe.style.height=g.height+'px';iframe.style.transform='scale('+g.transformX+','+g.transformY+')';
  holder.style.width=g.displayWidth+'px';holder.style.height=g.displayHeight+'px';
  const screenInfo=g.diagonal+' 英寸 · '+g.widthCm.toFixed(1)+' × '+g.heightCm.toFixed(1)+' cm'+(g.ppi===null?'':' · '+g.ppi.toFixed(1)+' PPI');
  const viewInfo=(actualViewport?'当前浏览器视口 · ':device==='desktop'?'物理分辨率 '+g.physicalWidth+' × '+g.physicalHeight+' · 系统 '+g.systemScale+'% · ':'')+'逻辑视口 '+g.width+' × '+g.height+' CSS px · '+(g.layoutDevice==='mobile'?'移动端自适应':'电脑端固定紧凑布局');
  dimension.textContent=screenInfo+'\n'+viewInfo+'\n'+(state.zoom==='physical'?'按屏幕尺寸对比 · '+layoutPreviewReferenceInches[device]+' 英寸为适配基准（非实物等大）':'预览显示 '+Math.round(g.previewScale*1000)/10+'%');
  dimension.title='';size.title=screenInfo+' · '+viewInfo;
  if(loaded)apply();
 }
 function apply(){
  if(disposed||!loaded)return;
  const doc=iframe.contentDocument;if(!doc||!doc.getElementById('layoutPreviewRules'))return;
  const viewport=previewGeometry();
  // Preview uses the same breakpoint and layout profile as the actual console.
  layoutPreviewNavigation(doc,viewport.width,layoutPreviewAppearance().navPinned);
  doc.body.dataset.spacingPreset=spacingDetectedBuiltin(values);doc.getElementById('layoutPreviewRules').textContent=spacingCSS(values,viewport.layoutDevice,target);
  cancelAnimationFrame(raf);raf=requestAnimationFrame(()=>{if(disposed||!loaded)return;if(target==='quality')layoutPreviewRank(doc,iframe.contentWindow,values,viewport.layoutDevice,viewport.height,live);if(target==='overview')layoutPreviewOverviewPagination(doc,iframe.contentWindow);if(target==='tasksView'||target==='dnsView'||target.startsWith('unified'))layoutPreviewTaskPagination(doc,iframe.contentWindow,target);for(const table of doc.querySelectorAll('.termHostTableWrap > .termHostTable,.fmWindow .fmTable,.logDataTable'))if(!table.dataset.fitPageSize)table.dataset.fitPageSize=String(Math.max(1,table.tBodies[0]?.rows.length||15));refreshFittedTables(doc);onMeasurements(spacingMeasurements(doc,iframe.contentWindow,values,viewport.layoutDevice,target,scope));});
 }
 iframe.onload=()=>{
  if(disposed||iframe.contentDocument?.documentElement?.dataset.layoutPreview!==target)return;
  loaded=true;iframe.hidden=false;status.textContent=live.root?'':'尚未打开过此页面，当前为基础预览';resize();
  // Measure again once stylesheets and fonts have settled.
  iframe.contentDocument.fonts?.ready.then(()=>{if(!disposed&&loaded)apply();});
 };
 async function build(){
  const serial=++revision;loaded=false;iframe.hidden=true;onMeasurements({});status.textContent='正在加载页面模板…';resize();
  try{const [html,data]=await Promise.all([layoutPreviewTemplate(),layoutPreviewCollect(target)]);if(disposed||serial!==revision||!container.isConnected)return;live=data;iframe.srcdoc=layoutPreviewDocument(html,target,previewGeometry().layoutDevice,layoutPreviewAppearance(),live);}
  catch(e){if(!disposed&&serial===revision)status.textContent='预览加载失败：'+e.message;}
 }
 if(typeof ResizeObserver==='function'){observer=new ResizeObserver(resize);observer.observe(stage);}
 const dispose=()=>{disposed=true;observer?.disconnect();document.removeEventListener('keydown',esc);window.removeEventListener('resize',viewportResize);cancelAnimationFrame(raf);if(drag){const id=drag.id;drag=null;if(grip.hasPointerCapture(id))grip.releasePointerCapture(id);}if(portal){portal.remove();portal=null;}};
 layoutPreviewDispose=dispose;
 Promise.resolve().then(()=>{if(!disposed&&container.isConnected)build();});
 return {update(next){if(!container.isConnected){dispose();return;}values=next;apply();},dispose};
}
