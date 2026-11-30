'use strict';
// Read-only preview: static console HTML, shared CSS and synthetic data only.
// The sandbox has no allow-scripts, forms, popups or navigation permissions.
const layoutPreviewSizes={
 desktop:{fhd:[1920,1080,'1080P · 1920 × 1080'],qhd:[2560,1440,'2K · 2560 × 1440'],uhd:[3840,2160,'4K · 3840 × 2160']},
 mobile:{small:[360,800,'小屏 · 360 × 800'],normal:[390,844,'标准屏 · 390 × 844'],large:[430,932,'大屏 · 430 × 932']}
};
// Physical panel size does not change the CSS viewport.
const layoutPreviewDiagonals={desktop:[13.3,14,15.6,16,17.3,21.5,23.8,24,25,27,28,31.5,32,34,38,42,43,49],mobile:[5.4,5.8,6.1,6.3,6.5,6.7,6.9,7.2]};
const layoutPreviewReferenceInches={desktop:32,mobile:7.2};
const layoutPreviewScales=[100,125,150,175,200,225,250,300];
const layoutPreviewDefaults={desktop:{size:'qhd',width:2560,height:1440,systemScale:125,zoom:'auto'},mobile:{size:'normal',width:390,height:844,systemScale:100,zoom:'auto'}};
const layoutPreviewStorage='ipsync.layoutPreview.v1';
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
 return {size,width,height,systemScale,diagonal,diagonalMode,zoom:['auto','physical','25','50','75','100'].includes(v.zoom)?v.zoom:'auto'};
}
function layoutPreviewResolution(device,state){
 const p=layoutPreviewNormalize(device,state);
 return p.size==='custom'?[p.width,p.height]:layoutPreviewSizes[device][p.size].slice(0,2);
}
// Physical monitor pixels are distinct from CSS layout pixels and preview magnification.
function layoutPreviewViewport(device,state){
 const p=layoutPreviewNormalize(device,state),[physicalWidth,physicalHeight]=layoutPreviewResolution(device,p);
 const width=Math.max(1,Math.round(physicalWidth*100/p.systemScale)),height=Math.max(1,Math.round(physicalHeight*100/p.systemScale));
 return {physicalWidth,physicalHeight,width,height,systemScale:p.systemScale,layoutDevice:width<=680?'mobile':'desktop'};
}
function layoutPreviewPhysical(device,state){
 const p=layoutPreviewNormalize(device,state),[w,h]=layoutPreviewResolution(device,p),pixels=Math.hypot(w,h);
 return {diagonal:p.diagonal,widthCm:p.diagonal*2.54*w/pixels,heightCm:p.diagonal*2.54*h/pixels,ppi:device==='desktop'?pixels/p.diagonal:null};
}
function layoutPreviewGeometry(device,state,availableWidth,availableHeight=Infinity){
 const p=layoutPreviewNormalize(device,state),v=layoutPreviewViewport(device,p),physical=layoutPreviewPhysical(device,p);
 // Fit one fixed reference panel (32-inch 16:9 desktop, 7.2-inch mobile).
 // Relative physical dimensions remain comparable across different resolutions and aspect ratios.
 const reference=layoutPreviewReferenceInches[device],[rw,rh]=device==='desktop'?[16,9]:[390,844],rd=Math.hypot(rw,rh);
 const referencePixelsPerInch=Math.min(availableWidth*rd/rw/reference,availableHeight*rd/rh/reference);
 const previewScale=p.zoom==='physical'?referencePixelsPerInch*physical.diagonal/Math.hypot(v.physicalWidth,v.physicalHeight):p.zoom==='auto'?Math.min(1,availableWidth/v.physicalWidth,availableHeight/v.physicalHeight):Number(p.zoom)/100;
 // Keep the displayed monitor size constant when DPI changes, but reflow its contents.
 return {...v,...physical,previewScale,transformX:v.physicalWidth/v.width*previewScale,transformY:v.physicalHeight/v.height*previewScale,displayWidth:Math.ceil(v.physicalWidth*previewScale),displayHeight:Math.ceil(v.physicalHeight*previewScale)};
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
const layoutPreviewPages=['overview','quality','tasksView','dnsView','filesView','terminalMain','terminalHosts','terminalCommands','terminalSettings','unifiedArchiveView','unifiedOnewayView','unifiedTwowayView','settingWebdav','settingGithub','settingCloudflare','settingMonitor','settingEditor','settingLayout','settingHelp','settingAdvanced','logsView'];
let layoutPreviewSource=null,layoutPreviewLastPage='overview',layoutPreviewDispose=null;
function layoutPreviewTemplate(){
 if(!layoutPreviewSource)layoutPreviewSource=fetch('/',{credentials:'same-origin',cache:'no-cache'}).then(r=>{if(!r.ok)throw Error('无法读取页面模板');return r.text();}).then(html=>{
  if(!html.includes('id="overview"')||!html.includes('id="appSidebar"'))throw Error('页面模板不可用，请重新登录');
  return html;
 }).catch(e=>{layoutPreviewSource=null;throw e;});
 return layoutPreviewSource;
}
const lpButtons=(...labels)=>labels.map(n=>'<button class="secondary" type="button">'+n+'</button>').join('');
const lpMetric=(name,value)=>'<div class="ipMetric"><small class="muted ipMetricLabel">'+name+'</small><strong>'+value+'</strong></div>';
const lpFields=(fields)=>fields.map(([name,value])=>'<label class="field"><span>'+name+'</span><input readonly value="'+value+'"></label>').join('');
const lpPager='<div class="listPager"><span class="muted">共 6 项</span><select><option>20 项/页</option></select><button class="secondary">‹</button><strong>1 / 1</strong><button class="secondary">›</button></div>';
function lpTaskCard(i,dns){
 const name=dns?'DNS 优选 '+i:'同步任务 '+i;
 const metrics=(dns?['筛选 IP 数','原有记录','新增记录','最终记录']:['本地提取','去重','新增 IP 数','总 IP 数']).map((n,k)=>lpMetric(n,32+i*15+k*8)).join('');
 return '<article class="task"><div class="taskHead"><div class="taskIdentity"><span class="taskIcon">'+(dns?'◎':'▦')+'</span><div><strong>'+name+'</strong><small>'+(dns?'Cloudflare DNS':'WebDAV 表格汇总')+'</small></div></div><div class="actions taskCardHeadActions"><label class="check"><input type="checkbox" checked>启用任务</label>'+lpButtons('复制','删除')+'</div></div><div class="taskCardDetails"><div class="taskCardInfo"><div class="taskCardPair"><small>来源</small><span>'+(dns?'example.invalid':'示例数据.xlsx')+'</span></div><div class="taskCardPair"><small>执行策略</small><span>每 20 分钟</span></div></div><div class="taskCardRun"><span class="tag good">已完成</span><span class="muted">下次 12:40</span></div><div class="taskCardMetrics">'+metrics+'</div></div><div class="taskCardFooter">'+lpButtons('执行','预览','历史记录','设置')+'</div></article>';
}
function lpStatusRows(dns){
 const labels=dns?['筛选 IP 数','原有记录','删除记录','新增记录','最终记录']:['本地提取','去重','新增 IP 数','总 IP 数'];
 return Array.from({length:dns?5:3},(_,i)=>'<div class="stateRow"><div class="stateName"><span class="taskIcon">'+(dns?'◎':'▦')+'</span><div><strong>'+(dns?'DNS 优选 ':'同步任务 ')+(i+1)+'</strong><p class="muted">'+(dns?'Cloudflare DNS':'WebDAV 表格汇总')+'</p><p class="muted">轮询 20 分钟 · 下次 12:40</p></div></div><span class="tag good">已完成</span><span class="muted stateFinished">12:20:00</span>'+labels.map((n,k)=>lpMetric(n,24+i*19+k*8)).join('')+'<div class="actions">'+lpButtons('执行','预览','历史记录')+'</div></div>').join('');
}
const lpCountries=['美国','德国','新加坡','日本','中国香港','荷兰','英国','加拿大','法国','韩国','澳大利亚','瑞典','瑞士'];
function lpQualityRows(cap){
 const names=lpCountries.slice(0,cap.size),used=Math.max(1,Math.ceil(names.length/cap.columns));
 return names.map((n,i)=>'<div class="qualityRankRow" style="grid-row:'+(i%used+1)+';grid-column:'+(Math.floor(i/used)+1)+'"><span class="qualityRankNumber '+(i<3?'leading':'')+'">'+String(i+1).padStart(2,'0')+'</span><div class="qualityRankDetail"><div class="qualityRankLine"><strong class="qualityRankName">'+n+'</strong><div class="qualityRankStats"><b class="qualityRankCount">'+(480-i*32)+'</b><span class="qualityRankShare">'+(22-i*1.4).toFixed(1)+'%</span></div></div><div class="qualityRankTrack"><div class="qualityRankFill" style="width:'+(22-i*1.4)+'%"></div></div></div><div class="qualityRankActions">'+lpButtons('查看','删除')+'</div></div>').join('');
}
function lpTable(headers,rows,cls=''){
 return '<table class="'+cls+'"><thead><tr>'+headers.map(n=>'<th>'+n+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(n=>'<td>'+n+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
}
function lpConfigCard(title,fields,cls='configCard'){
 return '<section class="panel '+cls+'"><div class="heading"><div><h2>'+title+'</h2><p>示例配置 · 仅供预览</p></div></div><div class="configCardFields formgrid">'+lpFields(fields)+'</div></section>';
}
function lpSettingContent(doc,target){
 const get=id=>doc.getElementById(id),set=(id,html)=>{const n=get(id);if(n)n.innerHTML=html;};
 const key=target.slice(7,8).toLowerCase()+target.slice(8);
 get('settings').dataset.settingPage=key;get('settingsOverviewRefresh').textContent=spacingPages[target].label.trim().split(' · ').at(-1);
 for(const id of ['globals','settingsToolBody','monitorTool','editorTool','systemPreferences','layoutPreferences','helpPreferences','advancedPanel'])if(get(id))get(id).hidden=true;
 const show=id=>{if(get(id))get(id).hidden=false;};
 if(['webdav','github','cloudflare'].includes(key)){
  const fields=key==='webdav'?[['连接名称','示例 WebDAV'],['服务地址','https://example.invalid/dav'],['用户名','demo'],['密码','••••••••']]:key==='github'?[['连接名称','示例 GitHub'],['仓库','demo / example'],['分支','main'],['访问令牌','••••••••']]:[['连接名称','示例 Cloudflare'],['账户 ID','demo-account'],['API 令牌','••••••••'],['托管域名','example.invalid']];
  show('globals');set('globals','<section class="panel settingsPanel" data-profile-service="'+key+'"><div class="heading"><h2>'+get('settingsOverviewRefresh').textContent+'</h2></div><div class="profileTabs">'+lpButtons('默认连接','＋ 添加连接')+'</div><div class="configCardGrid">'+lpConfigCard('连接参数',fields)+lpConfigCard('连接与测试',[['代理','自动'],['连接超时','30 秒']])+'</div></section>');
 }else{
  show('settingsToolBody');
  if(key==='monitor'){
   show('monitorTool');set('monitorTool','<div class="monitorTopGrid">'+lpConfigCard('系统基础策略',[['轮询间隔','20 分钟'],['失败重试','3 次']],'monitorSettingsCard')+lpConfigCard('系统全局策略',[['执行方式','间隔执行'],['时间','30 分钟']],'monitorSettingsCard')+'</div><div class="monitorManagementGrid">'+lpConfigCard('共享规则',[['规则名称','每日同步'],['执行时间','12:00']],'monitorSettingsCard')+lpConfigCard('策略分配',[['分组','默认分组'],['任务数','6']],'monitorSettingsCard')+'</div>');
  }else if(key==='editor'){
   show('editorTool');set('editorTool','<div class="editorSettingsStudio editorPageGrid">'+lpConfigCard('代码编辑器',[['编辑器','Monaco'],['字体大小','14'],['自动换行','开启']],'externalEditorCard')+lpConfigCard('文档编辑器',[['服务地址','https://example.invalid'],['连接状态','示例连接']],'externalEditorCard')+'</div>');
  }else if(key==='advanced'){
   show('systemPreferences');show('advancedPanel');set('systemPreferences',['界面外观','导航与交互','窗口布局'].map((n,i)=>'<section class="panel systemPrefCard"><div class="systemPrefHeading"><div class="systemPrefIntro"><h3>'+n+'</h3></div><button class="secondary systemPrefFold">展开</button></div><div class="systemPrefGrid">'+lpFields([['主题',i===0?'跟随系统':'默认'],['字体大小','100%']])+'</div></section>').join(''));
  }else if(key==='help'){
   show('helpPreferences');set('helpPreferences',lpConfigCard('帮助与提示',[['功能说明','开启'],['页面帮助','展开'],['操作提示','开启']],'helpPrefCard'));
  }else if(key==='layout'){
   show('layoutPreferences');set('layoutPreferences','<section class="spacingPanel spacingStudio"><div class="spacingHeading"><div class="spacingHeadingText"><h2>界面布局</h2><p class="muted">统一管理主页面的间距、尺寸与排列</p></div></div><section class="spacingGlobalProfiles"><h3>全局布局方案</h3><div class="spacingProfileCards">'+['紧凑布局','标准布局','舒适布局'].map(n=>'<button class="spacingProfileCard"><strong>'+n+'</strong><div class="spacingProfileMini"><i></i><i></i><i></i></div></button>').join('')+'</div></section><section class="spacingWorkspace"><div class="spacingEditorGrid"><div class="spacingFields"><h3>页面边距</h3>'+lpFields([['顶部边距','8'],['模块间距','6']])+'</div><aside class="spacingPreview"><h3>实时预览</h3><p class="muted">预览内不再嵌套预览</p></aside></div></section></section>');
  }
 }
}
function layoutPreviewDocument(html,target,device,appearance){
 const doc=new DOMParser().parseFromString(html,'text/html'),get=id=>doc.getElementById(id),set=(id,body)=>{const n=get(id);if(n)n.innerHTML=body;},show=(id,visible=true)=>{const n=get(id);if(n)n.hidden=!visible;},text=(id,value)=>{if(get(id))get(id).textContent=value;};
 const root=spacingPages[target]?.root;if(!root||!doc.querySelector(root))throw Error('预览页面不存在');
 // Only the static stylesheet links are allowed. Scripts and executable/embed elements are removed.
 doc.querySelectorAll('script,iframe,object,embed,dialog,base,meta[http-equiv],link:not([rel="stylesheet"])').forEach(n=>n.remove());
 doc.querySelectorAll('link[rel="stylesheet"]').forEach(n=>{if(!/^\/(?:ui|help-ui)\.css(?:\?v=[\d.]+)?$/.test(n.getAttribute('href')||''))n.remove();});
 const policy=doc.createElement('meta');policy.httpEquiv='Content-Security-Policy';policy.content="default-src 'none'; script-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'none'; form-action 'none'; base-uri 'none'";doc.head.prepend(policy);
 for(const n of doc.querySelectorAll('*'))for(const a of [...n.attributes])if(/^on/i.test(a.name)||['srcdoc','formaction','action','ping'].includes(a.name))n.removeAttribute(a.name);
 doc.documentElement.dataset.layoutPreview=target;
 for(const [k,v] of Object.entries(appearance.attributes))doc.documentElement.setAttribute(k,v);
 for(const [k,v] of Object.entries(appearance.vars))doc.documentElement.style.setProperty(k,v);
 doc.body.className=device==='desktop'?'navPinned':'';
 doc.body.dataset.spacingActive=target;
 doc.querySelectorAll('main > .view').forEach(n=>{n.hidden=n!==doc.querySelector(root);});
 // Preserve real navigation, including the actual active module and child page.
 const navView=target.startsWith('unified')?target:root.slice(1);
 doc.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===navView));
 if(target.startsWith('setting')){
  const key=target.slice(7,8).toLowerCase()+target.slice(8);show('settingsNavChildren');
  doc.querySelectorAll('[data-setting]').forEach(n=>n.classList.toggle('active',n.dataset.setting===key));
 }
 if(target.startsWith('unified'))show('unifiedNavChildren');
 if(target==='overview'||target==='quality'){
  const q=target==='quality';show('overviewMetrics',!q);show('syncStatusModule',!q);show('dnsStatusModule',!q);show('qualityStatusModule',q);
  get('systemOverviewRefresh').classList.toggle('active',!q);get('systemQualityTab').classList.toggle('active',q);
  for(const [id,v] of Object.entries({running:'运行中',runningHint:'监控服务正常',count:'8',errorCount:'0',last:'12:20:00',lastDate:'示例时间',taskBadge:'3 个',dnsTaskBadge:'5 个'}))text(id,v);
  if(!q){set('statusList',lpStatusRows(false));set('dnsStatusList',lpStatusRows(true));for(const id of ['syncStatusGroup','dnsStatusGroup'])get(id).insertAdjacentHTML('beforeend',lpPager);}
  else{set('qualitySource','<option>优质 IP 示例表格.xlsx</option>');set('qualityResults','<div class="qualityMetrics">'+[['IP 总数','2,860'],['国家 / 地区','13'],['最多地区','美国']].map(([n,v])=>'<article class="qualityMetric qualityMetricModern"><span class="qualityMetricIcon">◎</span><div class="qualityMetricValue"><span class="qualityMetricCaption">'+n+'</span><strong>'+v+'</strong></div></article>').join('')+'</div><div class="qualityListing"><div class="qualityListHead"><h3>国家 / 地区分布</h3><span class="muted">7 天 · 2,860 个 IP</span></div><div class="qualityRankGrid"></div><div class="listPager qualityAutoPager"><span class="muted">示例统计数据</span><span class="qualityPagerControls">'+lpButtons('‹','1 / 1','›')+'</span></div></div>');}
 }else if(target==='tasksView'||target==='dnsView'){
  const dns=target==='dnsView';set(dns?'dnsTasks':'tasks',Array.from({length:6},(_,i)=>lpTaskCard(i+1,dns)).join(''));
 }else if(target.startsWith('unified')){
  const label=spacingPages[target].label.split(' · ').at(-1);text('unifiedSummary',label+' · 4 项任务');
  set('unifiedContent',Array.from({length:4},(_,i)=>'<article class="unifiedCard"><div class="unifiedCardHead"><strong>'+label+' '+(i+1)+'</strong><span class="tag good">已完成</span></div><div class="formgrid">'+lpFields([['源路径','/demo/source'],['目标路径','/demo/backup'],['执行计划','每 30 分钟']])+'</div><div class="actions">'+lpButtons('执行','历史记录','设置')+'</div></article>').join(''));
 }else if(target==='filesView'){
  const tpl=get('fmWindowTemplate');if(!tpl)throw Error('文件窗口模板缺失');
  const win=doc.createElement('section');win.className='fmWindow active';win.style.cssText='position:absolute;inset:0;width:100%;height:100%;max-width:100%;max-height:100%;';
  win.innerHTML='<div class="fmWindowBar"><strong>▣ 文件管理 1</strong><div class="actions">'+lpButtons('−','□','×')+'</div></div>';
  win.append(tpl.content.cloneNode(true));get('fmDesktop').replaceChildren(win);
  text('fmConnections','WebDAV · 示例连接');text('fmBreadcrumb','根目录 / demo');text('fmDockCount','1');set('fmWindowTabs','<button class="secondary active">文件管理 1</button>');
  const tb=win.querySelector('.fmTable tbody');if(tb)tb.innerHTML=['备份目录','优选 IP.xlsx','config.yaml','sync.log','readme.md','archive.zip'].map((n,i)=>'<tr><td><input type="checkbox"></td><td>'+n+'</td><td>'+(i?'文件':'目录')+'</td><td>'+(i?i*12+' KB':'—')+'</td><td>2026/11/30 12:20</td></tr>').join('');
 }else if(target.startsWith('terminal')){
  show('termMain',target==='terminalMain');show('serverPanel',target==='terminalHosts');show('termAux',target==='terminalCommands'||target==='terminalSettings');
  const tabs={terminalMain:'termMainTab',terminalHosts:'termHostsTab',terminalCommands:'termCommandsTab',terminalSettings:'termSettingsTab'};
  for(const [k,id] of Object.entries(tabs))get(id).classList.toggle('active',k===target);
  if(target==='terminalMain'){show('termSessionBar');text('termStatus','已连接 · 示例终端（无真实连接）');set('termTabs','<button class="secondary active">Debian · 示例主机</button>');set('termScreens','<div class="termScreen" style="height:100%;padding:16px;font-family:monospace;white-space:pre-wrap;color:#b9e3bc;background:#101820">demo@server:~$ uptime\n 12:20:00 up 3 days, load average: 0.08, 0.12, 0.09\ndemo@server:~$ ls\napp  config  data  logs\ndemo@server:~$ ▌</div>');show('termDivider',false);show('termFiles',false);}
  else if(target==='terminalHosts')set('serverContent','<div class="termHostTableWrap">'+lpTable(['名称','主机地址','端口','状态','操作'],[['示例主机 1','192.0.2.10','22','已连接',lpButtons('检测','编辑')],['示例主机 2','192.0.2.20','22','未连接',lpButtons('检测','编辑')]],'termHostTable')+'</div>'+lpPager);
  else if(target==='terminalCommands')set('termAux','<div class="terminalCommandsPage"><div class="termHostToolbar">'+lpButtons('＋ 创建命令','网络命令库','分组','删除')+'</div><div class="termHostTableWrap">'+lpTable(['命令名称','命令内容','分组','操作'],[['查看磁盘','df -h','系统工具',lpButtons('编辑','删除')],['运行时间','uptime','系统工具',lpButtons('编辑','删除')],['查看内存','free -h','系统工具',lpButtons('编辑','删除')]],'termHostTable')+'</div>'+lpPager+'</div>');
  else set('termAux','<div class="settingsStudio">'+['字体','光标','配色','连接','实时预览'].map(n=>lpConfigCard(n,[['设置项','默认'],['参数值','14']],'terminalSettingsCard')).join('')+'</div>');
 }else if(target.startsWith('setting'))lpSettingContent(doc,target);
 else if(target==='logsView'){
  set('logs',Array.from({length:18},(_,i)=>'<tr><td>'+['同步任务','DNS 任务','系统日志'][i%3]+'</td><td>示例任务 '+(i%5+1)+'</td><td>'+['读取源文件成功','同步完成，新增 32 条记录','轮询任务执行完成'][i%3]+'</td><td><span class="tag good">INFO</span></td><td>12:'+String(i+10).padStart(2,'0')+':00</td></tr>').join(''));text('logCount','18 条');
 }
 // Make the preview inert without changing the visual disabled states of actual controls.
 doc.body.setAttribute('inert','');
 doc.querySelectorAll('template').forEach(n=>n.remove());
 const baseStyle=doc.createElement('style');baseStyle.textContent='html,body{margin:0} body{pointer-events:none} [hidden]{display:none!important}';doc.head.append(baseStyle);
 const customStyle=doc.createElement('style');customStyle.id='layoutPreviewRules';doc.head.append(customStyle);
 return '<!doctype html>'+doc.documentElement.outerHTML;
}
function layoutPreviewAppearance(){
 const attrs={},vars={},root=document.documentElement;
 for(const k of ['data-theme','data-palette','data-density'])if(root.hasAttribute(k))attrs[k]=root.getAttribute(k);
 for(const n of [root,document.body])for(let i=0;i<n.style.length;i++){const k=n.style[i];if(k.startsWith('--')&&!/url\s*\(/i.test(n.style.getPropertyValue(k)))vars[k]=n.style.getPropertyValue(k);}
 return {attributes:attrs,vars};
}
function layoutPreviewRank(doc,win,values,device,height){
 const grid=doc.querySelector('.qualityRankGrid'),listing=doc.querySelector('.qualityListing'),pager=doc.querySelector('.qualityAutoPager');if(!grid||!listing||!listing.clientWidth)return;
 const mobile=device==='mobile',gap=Math.max(0,parseFloat(win.getComputedStyle(grid).rowGap)||0),bottomGap=spacingResolved(values,device,'quality','bottom').value??4;
 const bottom=Math.min(height,doc.querySelector('.workspace').getBoundingClientRect().bottom);
 const h=Math.max(mobile?46:54,Math.floor(bottom-grid.getBoundingClientRect().top-pager.getBoundingClientRect().height-bottomGap));
 const requested=spacingResolved(values,device,'qualityRank','workHeight').value||0,actual=requested?Math.min(h,requested):h;
 const cap=rankCapacity(listing.clientWidth,actual,lpCountries.length,mobile,gap,spacingResolved(values,device,'qualityRank','rankColumns').value||0,spacingResolved(values,device,'qualityRank','rowMinHeight').value||0);
 const {rowHeight,gridHeight}=rankSpacing(actual,cap);
 grid.style.setProperty('--rank-cols',String(cap.columns));grid.style.setProperty('--rank-rows','10');grid.style.setProperty('--rank-row-height',rowHeight+'px');grid.style.height=gridHeight+'px';grid.style.minHeight='0';grid.innerHTML=lpQualityRows(cap);
}
function createLayoutRealPreview(container,scope,device){
 if(layoutPreviewDispose)layoutPreviewDispose();
 let state=layoutPreviewState(device),target=layoutPreviewTarget(scope,layoutPreviewLastPage),values=spacingRead(),loaded=false,revision=0,disposed=false,observer=null,raf=0;
 const box=el('div',undefined,'layoutRealPreview'),bar=el('div',undefined,'layoutPreviewControls'),size=el('select'),diagonalSelect=el('select'),systemScale=el('select'),zoom=el('select'),stage=el('div',undefined,'layoutPreviewStage'),holder=el('div',undefined,'layoutPreviewScaled'),iframe=el('iframe'),status=el('p','正在加载页面模板…','muted layoutPreviewMessage'),dimension=el('small','','muted layoutPreviewDimensions');
 function option(select,v,label){const o=el('option',label);o.value=v;select.append(o);}
 iframe.title='只读真实页面样式预览';iframe.setAttribute('sandbox','allow-same-origin');iframe.setAttribute('referrerpolicy','no-referrer');iframe.setAttribute('tabindex','-1');iframe.setAttribute('aria-hidden','true');
 iframe.hidden=true;holder.append(iframe);stage.append(holder);box.append(bar,dimension,stage,status);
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
 for(const [v,n] of [['auto','自适应'],['physical','按屏幕尺寸对比'],['25','25%'],['50','50%'],['75','75%'],['100','100%']])option(zoom,v,n);zoom.value=state.zoom;zoom.setAttribute('aria-label','预览显示缩放');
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
 function syncCustom(){const w=Number(width.value),h=Number(height.value);if(!Number.isInteger(w)||!Number.isInteger(h)||w<Number(width.min)||w>Number(width.max)||h<480||h>4320){width.value=state.width;height.value=state.height;return;}state={...state,width:w,height:h};remember();resize();}
 width.onchange=height.onchange=syncCustom;
 size.onchange=()=>{state.size=size.value;custom.hidden=state.size!=='custom';remember();resize();};
 systemScale.onchange=()=>{state=layoutPreviewNormalize(device,{...state,systemScale:Number(systemScale.value)});remember();resize();};
 zoom.onchange=()=>{state.zoom=zoom.value;remember();resize();};
 let portal=null;
 function closeFull(){
  if(!portal)return;container.append(box);portal.remove();portal=null;box.classList.remove('layoutPreviewExpanded');full.textContent='全屏';resize();
 }
 const full=button('全屏',()=>{
  if(portal){closeFull();return;}
  // A body-level portal avoids the containing block created by the layout editor's container queries.
  portal=el('div',undefined,'spacingStudio layoutPreviewPortal');portal.setAttribute('role','region');portal.setAttribute('aria-label','全屏布局预览');document.body.append(portal);portal.append(box);box.classList.add('layoutPreviewExpanded');full.textContent='退出全屏';resize();
 },'secondary');
 const esc=e=>{if(e.key==='Escape'&&portal)closeFull();};
 document.addEventListener('keydown',esc);
 function labeled(label,control){const wrap=el('label',undefined,'layoutPreviewControl');wrap.append(el('span',label,'layoutPreviewControlLabel'),control);return wrap;}
 bar.append(labeled('屏幕尺寸',diagonalSelect),labeled(device==='desktop'?'显示器分辨率':'移动端逻辑尺寸',size));if(device==='desktop')bar.append(labeled('系统显示缩放（DPI）',systemScale));bar.append(labeled('预览显示缩放',zoom),full);box.insertBefore(custom,dimension);box.insertBefore(diagonalCustom,dimension);container.append(box);
 function resize(){
  if(disposed)return;
  const g=layoutPreviewGeometry(device,state,stage.clientWidth||320,portal&&stage.clientHeight?stage.clientHeight:Infinity);
  iframe.style.width=g.width+'px';iframe.style.height=g.height+'px';iframe.style.transform='scale('+g.transformX+','+g.transformY+')';
  holder.style.width=g.displayWidth+'px';holder.style.height=g.displayHeight+'px';
  const screenInfo=g.diagonal+' 英寸 · '+g.widthCm.toFixed(1)+' × '+g.heightCm.toFixed(1)+' cm'+(g.ppi===null?'':' · '+g.ppi.toFixed(1)+' PPI');
  const viewInfo=(device==='desktop'?'物理分辨率 '+g.physicalWidth+' × '+g.physicalHeight+' · 系统 '+g.systemScale+'% · ':'')+'逻辑视口 '+g.width+' × '+g.height+' CSS px'+(device!==g.layoutDevice?' · 已进入移动端断点':'');
  dimension.textContent=screenInfo+'\n'+viewInfo+'\n'+(state.zoom==='physical'?'按屏幕尺寸对比 · '+layoutPreviewReferenceInches[device]+' 英寸为适配基准（非实物等大）':'预览显示 '+Math.round(g.previewScale*1000)/10+'%');
  dimension.title='英寸只影响物理尺寸和像素密度，不改变逻辑布局。移动端物理尺寸按逻辑宽高比例估算；未扣除浏览器工具栏和任务栏。';
  if(loaded)apply();
 }
 function apply(){
  if(disposed||!loaded)return;
  const doc=iframe.contentDocument;if(!doc||!doc.getElementById('layoutPreviewRules'))return;
  const viewport=layoutPreviewViewport(device,state);
  // The actual console chooses layout settings by the CSS viewport breakpoint, not monitor pixels.
  doc.body.className=viewport.layoutDevice==='desktop'?'navPinned':'';
  doc.getElementById('layoutPreviewRules').textContent=spacingCSS(values,viewport.layoutDevice,target);
  cancelAnimationFrame(raf);raf=requestAnimationFrame(()=>{if(!disposed&&loaded&&target==='quality')layoutPreviewRank(doc,iframe.contentWindow,values,viewport.layoutDevice,viewport.height);});
 }
 iframe.onload=()=>{
  if(disposed||iframe.contentDocument?.documentElement?.dataset.layoutPreview!==target)return;
  loaded=true;iframe.hidden=false;status.textContent='真实页面结构与样式 · 示例数据 · 只读';resize();
  // Measure again once stylesheets and fonts have settled.
  iframe.contentDocument.fonts?.ready.then(()=>{if(!disposed&&loaded)apply();});
 };
 async function build(){
  const serial=++revision;loaded=false;iframe.hidden=true;status.textContent='正在加载页面模板…';resize();
  try{const html=await layoutPreviewTemplate();if(disposed||serial!==revision||!container.isConnected)return;iframe.srcdoc=layoutPreviewDocument(html,target,layoutPreviewViewport(device,state).layoutDevice,layoutPreviewAppearance());}
  catch(e){if(!disposed&&serial===revision)status.textContent='预览加载失败：'+e.message+'。可使用「查看实际页面」。';}
 }
 if(typeof ResizeObserver==='function'){observer=new ResizeObserver(resize);observer.observe(stage);}
 const dispose=()=>{disposed=true;observer?.disconnect();document.removeEventListener('keydown',esc);cancelAnimationFrame(raf);if(portal){portal.remove();portal=null;}};
 layoutPreviewDispose=dispose;
 build();
 return {update(next){if(!container.isConnected){dispose();return;}values=next;apply();},dispose};
}
