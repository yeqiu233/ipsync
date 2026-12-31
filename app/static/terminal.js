'use strict';
(function(){
const sessions=new Map();let serial=0,active=null,assets=null,hosts=[],page='main',commands=[],prefs={fontSize:14,scrollback:10000,cursorStyle:'block',light:false,ratio:65,lineHeight:1.2,letterSpacing:0,fontFamily:'Consolas, Menlo, Monaco, monospace',cursorBlink:true,scrollSensitivity:6,defaultHost:'',autoConnect:false,shortcut:false};const defaultTerminalPrefs={...prefs};
function readTerminalPrefs(){prefs={...defaultTerminalPrefs};try{const parts=legacyTerminalPreferences();Object.assign(prefs,parts.terminalPrefs,parts.terminalFunctions);}catch(_){}}
readTerminalPrefs();
// Local interaction preferences are deliberately separate from shared host credentials.
function termLocal(key,fallback){try{return JSON.parse(localStorage.getItem('ipsync.term.'+key)||'null')??fallback;}catch(_){return fallback;}}
function termSave(key,value){try{localStorage.setItem('ipsync.term.'+key,JSON.stringify(value));}catch(_){}}
const ansiNames=['black','red','green','yellow','blue','magenta','cyan','white','brightBlack','brightRed','brightGreen','brightYellow','brightBlue','brightMagenta','brightCyan','brightWhite'];
const ansiDefaults=['#2e3436','#cc0000','#4e9a06','#c4a000','#3465a4','#75507b','#06989a','#d3d7cf','#555753','#ef2929','#8ae234','#fce94f','#729fcf','#ad7fa8','#34e2e2','#eeeeec'];
let ansiColors=termLocal('ansi',{}),splitLayout=termLocal('split','single'),splitX=Math.max(20,Math.min(80,Number(termLocal('splitX',50))||50)),splitY=Math.max(20,Math.min(80,Number(termLocal('splitY',50))||50)),paneKeys=[],tabDrag=null;
if(!['single','columns','rows','quad'].includes(splitLayout))splitLayout='single';
const keyValues={Esc:'\x1b',Tab:'\t','Ctrl+C':'\x03','Ctrl+D':'\x04','Ctrl+Z':'\x1a',Enter:'\r',Backspace:'\x7f','←':'\x1b[D','→':'\x1b[C','↑':'\x1b[A','↓':'\x1b[B',Home:'\x1b[H',End:'\x1b[F',PgUp:'\x1b[5~',PgDn:'\x1b[6~','/':'/','-':'-','|':'|','~':'~'};
const defaultKeys=['Ctrl+C','Esc','Tab','Ctrl','Alt','←','↑','↓','→','Home','End','PgUp','PgDn','Backspace','/','-','|','~'];
let customKeys=termLocal('keys',defaultKeys);if(!Array.isArray(customKeys))customKeys=defaultKeys;customKeys=[...new Set(customKeys.filter(k=>k==='Ctrl'||k==='Alt'||Object.hasOwn(keyValues,k)))];
let keyMode=termLocal('keyMode','compact');if(!['compact','expanded','hidden'].includes(keyMode))keyMode='compact';
let historyEnabled=termLocal('historyEnabled',false)===true,commandHistory=termLocal('history',[]);if(!Array.isArray(commandHistory))commandHistory=[];
function rememberCommand(s,value){if(!historyEnabled||!s||typeof value!=='string'||!value.trim()||value.length>2000||/[\r\n\x00-\x1f\x7f]/.test(value)||/password|passwd|secret|token|api[_-]?key|authorization|private.?key|sshpass|BEGIN .*KEY|bearer|:\/\/[^/\s]+:[^@\s]+@/i.test(value)||/^\s/.test(value))return;commandHistory=[{command:value,host:s.host.id,label:s.host.label,time:Date.now()},...commandHistory.filter(x=>x.command!==value||x.host!==s.host.id)].slice(0,300);termSave('history',commandHistory);}
function commandSuggestions(s,value){if(!s||!value.trim())return [];const q=value.toLowerCase();return [...new Set([...commandHistory.filter(x=>x.host===s.host.id).map(x=>x.command),...commands.filter(c=>applicableCommand(c,s)).map(c=>c.command)].filter(x=>typeof x==='string'&&x!==value&&!/[\r\n\x00-\x1f\x7f]/.test(x)&&!x.includes('{{')&&x.toLowerCase().startsWith(q)))].slice(0,8);}
try{const c=JSON.parse(localStorage.getItem('ipsync.terminalCommands')||'[]');if(Array.isArray(c))commands=c.filter(x=>typeof x.name==='string'&&typeof x.command==='string').slice(0,5000);}catch(_){}
const call=(action,extra={},signal)=>api('/api/terminal',{action,...extra},signal);
async function boundedCall(action,extra={},ms=8000){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),ms);try{return await call(action,extra,controller.signal);}finally{clearTimeout(timer);}}
const status=t=>{$('termStatus').textContent=t;$('termStatus').hidden=!t;};
function script(src){return new Promise((resolve,reject)=>{const s=document.createElement('script');s.src=src;s.onload=resolve;s.onerror=()=>{s.remove();reject(Error('终端组件加载失败'));};document.head.append(s);});}
async function prepare(){if(window.Terminal&&window.FitAddon)return;if(!assets)assets=(async()=>{const s=await call('assets');if(s.xterm!=='ready'||s.xterm_fit!=='ready')throw Error('终端组件正在自动安装，请稍后重新连接');if(!document.querySelector('link[data-xterm]')){const css=el('link');css.rel='stylesheet';css.href='/editor-assets/xterm/css/xterm.css';css.dataset.xterm='1';await new Promise((resolve,reject)=>{css.onload=resolve;css.onerror=()=>{css.remove();reject(Error('终端样式加载失败'));};document.head.append(css);});}if(!window.Terminal)await script('/editor-assets/xterm/lib/xterm.js');if(!window.FitAddon)await script('/editor-assets/xterm_fit/lib/addon-fit.js');})().finally(()=>assets=null);return assets;}
const terminalThemes={black:['#000000','#ffffff'],white:['#ffffff','#202124'],tango:['#2e3436','#eeeeec'],solarized:['#002b36','#93a1a1'],dracula:['#282a36','#f8f8f2'],nord:['#2e3440','#eceff4'],monokai:['#272822','#f8f8f2']};function terminalPalette(){const pair=prefs.theme==='custom'?[prefs.background||'#000000',prefs.foreground||'#ffffff']:(terminalThemes[prefs.theme]||terminalThemes[prefs.light?'white':'black']);return {background:pair[0],foreground:pair[1],cursor:prefs.cursorColor||pair[1],cursorAccent:pair[0],...Object.fromEntries(ansiNames.filter(k=>/^#[0-9a-f]{6}$/i.test(ansiColors?.[k]||'')).map(k=>[k,ansiColors[k]]))};}function savePrefs(){try{localStorage.setItem('ipsync.terminalPrefs',JSON.stringify(prefs));}catch(_){}queueDisplayPreferences(terminalPreferenceParts(prefs));}
function applyPrefs(){$('termScreens').style.background=terminalPalette().background;for(const s of sessions.values()){s.screen.style.setProperty('--ssh-fg',terminalPalette().foreground);s.screen.style.setProperty('--ssh-bg',terminalPalette().background);Object.assign(s.term.options,{fontSize:prefs.fontSize,scrollback:prefs.scrollback,cursorStyle:prefs.cursorStyle,lineHeight:prefs.lineHeight,letterSpacing:prefs.letterSpacing,fontFamily:prefs.fontFamily+', monospace',scrollSensitivity:prefs.scrollSensitivity,cursorBlink:prefs.cursorBlink,cursorInactiveStyle:prefs.cursorStyle,theme:terminalPalette()});} $('termSplit').style.setProperty('--term-ratio',prefs.ratio+'%');fit();}
// The host is padding-free; the FitAddon therefore measures only the drawable viewport.
function fitSession(s){if(!s||s.screen.hidden||!s.screen.clientWidth||!s.screen.clientHeight||$('terminalView').hidden||page!=='main')return;try{s.fit.fit();}catch(_){}}
let fitFrame=0;function fit(){cancelAnimationFrame(fitFrame);fitFrame=requestAnimationFrame(()=>{for(const s of sessions.values())if(!s.screen.hidden)fitSession(s);});}
const fitObserver=new ResizeObserver(fit);fitObserver.observe($('termScreens'));
window.addEventListener('resize',fit);document.addEventListener('fullscreenchange',fit);
document.fonts?.ready.then(fit);document.fonts?.addEventListener('loadingdone',fit);
async function loadHosts(){const r=await serverApi('list');hosts=(r.entries||[]).filter(h=>h.protocol==='sftp');const select=$('termHost'),old=select.value;select.replaceChildren();for(const h of hosts){const o=el('option',h.label+(h.host_trusted?'':' · 未验证'));o.value=h.id;select.append(o);}if(hosts.some(h=>h.id===old))select.value=old;select.disabled=!hosts.length;$('termConnect').disabled=!hosts.length;if(!hosts.length)status('请在主机管理添加 SFTP 连接并验证主机指纹。');}
function terminalName(s){return s.name||s.host.label;}
function splitCount(){return splitLayout==='single'?1:splitLayout==='quad'?4:2;}
function choosePanes(){
 const limit=splitCount(),keys=[...sessions.keys()];
 paneKeys=paneKeys.filter(k=>sessions.has(k)).slice(0,limit);
 if(active!==null&&sessions.has(active)&&!paneKeys.includes(active)){if(paneKeys.length>=limit)paneKeys.pop();paneKeys.push(active);}
 for(const key of keys)if(paneKeys.length<limit&&!paneKeys.includes(key))paneKeys.push(key);
 if(limit===1)paneKeys=active===null?[]:[active];
 return paneKeys;
}
function drawPanes(){
 const container=$('termScreens'),visible=choosePanes();container.dataset.split=visible.length<=1?'single':splitLayout;
 container.style.setProperty('--term-pane-x',splitX+'%');container.style.setProperty('--term-pane-y',splitY+'%');
 for(const s of sessions.values()){s.screen.hidden=!visible.includes(s.key);s.files.hidden=s.key!==active;s.screen.classList.toggle('termPaneActive',s.key===active);s.screen.style.order=String(visible.indexOf(s.key));}
 container.classList.toggle('termMulti',visible.length>1);paneDividerX.hidden=visible.length<2||!['columns','quad'].includes(splitLayout);paneDividerY.hidden=visible.length<2||!['rows','quad'].includes(splitLayout);fit();
}
function setSplit(value){if(!['single','columns','rows','quad'].includes(value))return;splitLayout=value;paneKeys=[];termSave('split',value);draw();rememberSessions();}
function terminalLayoutDialog(){const {d,body,footer}=tuDialog('终端分屏','点击任意终端切换当前会话，文件与命令栏随之切换。','split');const grid=el('div',undefined,'tuTwoCols tuSplitGrid');body.append(grid);for(const [v,label] of [['single','单窗口'],['columns','左右分屏'],['rows','上下分屏'],['quad','四窗口分屏']]){const b=button('',()=>{setSplit(v);d.close();},'tuSplitChoice'),mini=el('span',undefined,'tuSplitMini');mini.dataset.split=v;for(let i=0;i<(v==='quad'?4:v==='single'?1:2);i++)mini.append(el('i'));b.append(mini,el('strong',label));b.classList.toggle('active',splitLayout===v);b.setAttribute('aria-pressed',String(splitLayout===v));grid.append(b);}footer.append(button('关闭',()=>d.close()));}
function reorderTab(from,to){if(from===to||!sessions.has(from)||!sessions.has(to))return;const all=[...sessions.entries()],entry=all.splice(all.findIndex(x=>x[0]===from),1)[0];const old=[...sessions.keys()],at=all.findIndex(x=>x[0]===to);all.splice(at+(old.indexOf(from)<old.indexOf(to)?1:0),0,entry);sessions.clear();for(const [k,v] of all)sessions.set(k,v);rememberSessions();draw();}
async function renameTab(s){const name=await uiPrompt('自定义会话名称',terminalName(s),{title:'标签页重命名',confirmText:'保存',maxLength:60});if(name===null)return;s.name=name.trim().slice(0,60);rememberSessions();draw();}
function colorTab(s){const {d,body,footer}=editorModal('标签页颜色',terminalName(s));for(const [value,label] of [['','默认'],['#e05252','红色'],['#d88b35','橙色'],['#c4a000','黄色'],['#39a96b','绿色'],['#4389e9','蓝色'],['#a16ae8','紫色']]){const b=button(label,()=>{s.color=value;rememberSessions();draw();d.close();});if(value)b.style.borderLeft='5px solid '+value;body.append(b);}}
async function reconnectTab(s){if(s.connecting)return;if(s.controller?.state.busy)throw Error('文件操作尚未完成');if(!await uiConfirm(s.tmux?'重新连接远程 Tmux 会话？旧输入不会重放。':'建立新的 SSH Shell？旧进程状态不会恢复，旧命令不会重发。',{title:'重新连接',confirmText:'重连',tone:'warning'}))return;const meta={name:s.name,color:s.color,tmux:s.tmux,profile_id:s.host.id};await close(s.key,true);await connect(null,meta);}
async function closeOtherTabs(s,side='all'){const keys=[...sessions.keys()],at=keys.indexOf(s.key),targets=keys.filter((k,i)=>k!==s.key&&(side==='all'||side==='left'&&i<at||side==='right'&&i>at));if(!targets.length)return;if(targets.some(k=>sessions.get(k)?.controller?.state.busy))throw Error('存在正在进行的文件操作');if(!await uiConfirm('关闭 '+targets.length+' 个其他 SSH 会话？',{title:'关闭会话',tone:'warning',confirmText:'关闭'}))return;for(const k of targets)await close(k);activate(s.key);}
function tabMenu(s,x,y){document.querySelector('.sshContextMenu')?.dispatchEvent(new Event('dismiss'));const menu=el('div',undefined,'sshContextMenu');menu.setAttribute('role','menu');const dismiss=()=>{menu.remove();document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',key,true);},outside=e=>{if(!menu.contains(e.target))dismiss();},key=e=>{if(e.key==='Escape')dismiss();};menu.addEventListener('dismiss',dismiss,{once:true});
 const add=(label,fn,disabled=false)=>{const b=button(label,()=>{dismiss();return fn();},'sshContextItem');b.disabled=disabled;menu.append(b);};
 const keys=[...sessions.keys()],i=keys.indexOf(s.key);
 add('重命名',()=>renameTab(s));add('标签颜色',()=>colorTab(s));add('向左移动',()=>reorderTab(s.key,keys[i-1]),i===0);add('向右移动',()=>reorderTab(s.key,keys[i+1]),i===keys.length-1);add('复制会话（新 Shell）',()=>connect(null,{profile_id:s.host.id,name:s.name,color:s.color}));add('重新连接',()=>reconnectTab(s),s.connecting);add('关闭当前',()=>close(s.key));add('关闭其他',()=>closeOtherTabs(s));add('关闭左侧',()=>closeOtherTabs(s,'left'),i===0);add('关闭右侧',()=>closeOtherTabs(s,'right'),i===keys.length-1);
 (document.fullscreenElement||document.body).append(menu);menu.style.left=Math.max(4,Math.min(x,innerWidth-menu.offsetWidth-4))+'px';menu.style.top=Math.max(4,Math.min(y,innerHeight-menu.offsetHeight-4))+'px';document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',key,true);}
function draw(){
 updateFollowButton();$('termSessionBar').hidden=!sessions.size;const tabs=$('termTabs');tabs.replaceChildren();
 for(const s of sessions.values()){
  const wrap=el('div',undefined,'termTab'+(s.key===active?' active':''));wrap.dataset.key=String(s.key);if(/^#[0-9a-f]{6}$/i.test(s.color||''))wrap.style.setProperty('--tab-marker',s.color);
  wrap.draggable=true;wrap.addEventListener('dragstart',e=>{tabDrag=s.key;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',String(s.key));});wrap.addEventListener('dragover',e=>{if(tabDrag!==null)e.preventDefault();});wrap.addEventListener('drop',e=>{if(tabDrag===null)return;e.preventDefault();const from=tabDrag;tabDrag=null;reorderTab(from,s.key);});wrap.addEventListener('dragend',()=>{tabDrag=null;});
  wrap.addEventListener('contextmenu',e=>{e.preventDefault();tabMenu(s,e.clientX,e.clientY);});
  const select=button('',()=>activate(s.key),'termSessionSelect'),state=s.recovering?'恢复通信中':s.connecting?'连接中':s.connected?'已连接':'已断开';
  const dot=el('i',undefined,'termSessionDot '+(s.recovering||s.connecting?'pending':s.connected?'online':'offline')),label=el('span',terminalName(s),'termSessionName'),latency=el('small',state+(s.connected&&!s.recovering&&Number.isFinite(s.tcpRtt)?' · '+s.tcpRtt+' ms':''),'termSessionLatency');
  latency.title=state+' · '+(s.wire?.readyState===1?'WebSocket':'HTTP 轮询')+(s.tmux?' · Tmux '+s.tmux:'');select.append(dot,label,latency);select.title=state+' '+s.host.label+(s.tmux?' · Tmux '+s.tmux:'');if(s.tmux)select.append(el('small','Tmux','termTmuxBadge'));
  wrap.append(select);if(!s.connected&&!s.connecting)wrap.append(button('重连',()=>reconnectTab(s),'termSessionClose'));const more=button('⋯',()=>{const r=wrap.getBoundingClientRect();tabMenu(s,r.left,r.bottom);},'termSessionClose');more.setAttribute('aria-label','会话菜单 '+terminalName(s));const closeBtn=button('×',()=>close(s.key),'termSessionClose');closeBtn.setAttribute('aria-label','关闭 '+terminalName(s));wrap.append(more,closeBtn);s.latencyNode=latency;tabs.append(wrap);
 }
 drawPanes();renderModifierKeys();refreshHistorySuggestions();
}
function updateFollowButton(){const s=sessions.get(active),b=$('termSyncCwd');b.disabled=!s?.connected;b.textContent=s?.followEnabled===false?'目录跟随':'取消跟随';b.setAttribute('aria-pressed',String(!!s?.followEnabled));}
function activate(key){if(!sessions.has(key))return;active=key;draw();rememberSessions();quickOptions();updateFollowButton();$('termColumns').setAttribute('aria-pressed',String(!!sessions.get(key)?.controller?.columnsEnabled()));sessions.get(key)?.term.focus();}
function send(s,data){if(!s?.connected||s.recovering||!s.id)return Promise.resolve();const epoch=s.inputEpoch||0,id=s.id;s.pendingInput=(s.pendingInput||0)+data.length;if(s.pendingInput>65536){s.pendingInput-=data.length;status('输入队列已满，请稍后输入');return Promise.resolve();}s.chain=s.chain.catch(()=>{}).then(async()=>{if(!s.connected||s.recovering||id!==s.id||epoch!==(s.inputEpoch||0))return;for(const chunk of data.match(/[\s\S]/gu)?.reduce((a,c)=>{if(!a.length||a.at(-1).length>=2048)a.push('');a[a.length-1]+=c;return a;},[])||[]){if(!s.connected||s.recovering||epoch!==(s.inputEpoch||0))break;await terminalAction(s,'input',{data:chunk});}}).catch(e=>{s.inputEpoch=(s.inputEpoch||0)+1;status('输入状态不明，未自动重发：'+e.message);}).finally(()=>{s.pendingInput-=data.length;});return s.chain;}

function promptDirectory(line,home){
  const match=/^(?:\([^()\r\n]+\)\s*)?(?:\[[^\]\r\n]*?@[^ \]\r\n]+[ :])?[^ \r\n:@\[\]]+@[^ \r\n:\[\]]+:(.+?)[#$%]\s*$/.exec(line);
  const bracket=/^(?:\([^()\r\n]+\)\s*)?\[[^ \r\n@\]]+@[^ \r\n\]]+ (.+?)\][#$%]\s*$/.exec(line);
  let p=(match||bracket)?.[1];if(!p)return null;
  if(p==='~'||p.startsWith('~/')){if(!home||!home.startsWith('/'))return null;p=home.replace(/\/+$/,'')+p.slice(1)||'/';}
  if(!p.startsWith('/')||/[\x00-\x1f\x7f]/.test(p))return null;
  return p.replace(/\/+$/,'')||'/';
}
function readPromptDirectory(s){
  const b=s.term.buffer.active;if(b.type!=='normal')return;
  const line=b.getLine(b.baseY+b.cursorY);if(!line||line.isWrapped)return;
  const p=promptDirectory(line.translateToString(false,0,b.cursorX),s.home);
  if(p&&p!==s.cwd){s.cwd=p;s.nextFollow=0;}
}
function followDirectory(s){
  if(!s.followEnabled||!s.cwd||s.following||!s.controller?.state.ready||s.controller.state.busy||s.cwd===s.lastFollow||Date.now()<(s.nextFollow||0))return;
  const cwd=s.cwd,base=(s.root||'/').replace(/\/+$/,'');
  if(base&&cwd!==base&&!cwd.startsWith(base+'/')){s.lastFollow=cwd;return;}
  s.following=true;
  Promise.resolve(s.controller.followPath(cwd)).then(ok=>{if(ok)s.lastFollow=cwd;else s.nextFollow=Date.now()+3000;},()=>{s.nextFollow=Date.now()+3000;}).finally(()=>{s.following=false;});
}

function terminalBufferText(term){
  const b=term.buffer.active,lines=[];
  for(let i=0;i<b.length;i++){const line=b.getLine(i);if(!line)continue;const value=line.translateToString(!b.getLine(i+1)?.isWrapped);if(line.isWrapped&&lines.length)lines[lines.length-1]+=value;else lines.push(value);}
  while(lines.length&&!lines.at(-1).trim())lines.pop();return lines.join('\n');
}
function terminalSelection(s){
  const value=s.term.getSelection();if(value)return value;
  const sel=window.getSelection();return sel&&!sel.isCollapsed&&s.screen.contains(sel.anchorNode)&&s.screen.contains(sel.focusNode)?sel.toString():'';
}
function copyTerminalText(value){
  if(!value)return false;
  const previous=document.activeElement,t=el('textarea');t.value=value;t.readOnly=true;t.className='terminalCopyProxy';
  (Array.from(document.querySelectorAll('dialog[open]')).at(-1)||document.fullscreenElement||document.body).append(t);
  let ok=false;try{t.focus({preventScroll:true});t.select();t.setSelectionRange(0,value.length);ok=document.execCommand('copy');}catch(_){}finally{t.remove();previous?.focus({preventScroll:true});}
  return ok;
}
function terminalTextDialog(s,value,selectAll=false){
  const {d,body,footer}=editorModal('复制终端内容', '可长按或拖动选择文字，再使用系统复制。',false,'terminalTextDialog');
  const input=el('textarea');input.readOnly=true;input.spellcheck=false;input.value=value||terminalBufferText(s.term);input.setAttribute('aria-label','终端文本');body.append(input);
  const select=()=>{input.focus();input.select();input.setSelectionRange(0,input.value.length);};
  const b=button('复制全部',async()=>{if(copyTerminalText(input.value)){notice('已复制到剪贴板。');return;}try{if(!navigator.clipboard?.writeText)throw Error();await navigator.clipboard.writeText(input.value);notice('已复制到剪贴板。');}catch(_){select();notice('已选中文字，请使用系统复制。');}},'primary');
  footer.append(button('关闭',()=>d.close()),button('全选',select),b);
  if(selectAll)select();else{input.setSelectionRange(0,0);input.scrollTop=0;input.scrollLeft=0;}
}
async function terminalCopy(s,selected){
  if(!s)return;const value=selected||terminalSelection(s);
  if(!value){terminalTextDialog(s);return;}
  // Try synchronously during the trusted click/key event, before awaiting clipboard permissions.
  if(copyTerminalText(value)){notice('已复制到剪贴板。');return;}
  try{if(!navigator.clipboard?.writeText)throw Error();await navigator.clipboard.writeText(value);notice('已复制到剪贴板。');}
  catch(_){terminalTextDialog(s,value);}
}
function networkCommandSearch(d,{onResults,onLoading=()=>{},onError=()=>{}}){
 const panel=el('div',undefined,'terminalNetworkSearch'),row=el('div',undefined,'quickLibrarySearch'),query=el('input'),related=el('div',undefined,'quickLibraryRelated'),source=el('p','','muted');let generation=0,loading=false;
 query.type='search';query.placeholder='例如 docker 或 docker compose';query.maxLength=100;query.setAttribute('aria-label','网络命令名称');source.setAttribute('aria-live','polite');
 const search=button('搜索',()=>load(),'primary');
 async function load(){const q=query.value.trim();if(!q||loading||!d.open)return;const seq=++generation;loading=true;search.disabled=true;onError('');onLoading(true);related.replaceChildren();source.textContent='正在从网络读取命令示例…';onResults([]);try{const r=await api('/api/terminal/command-library',{query:q});if(!d.open||seq!==generation)return;const examples=(r.examples||[]).filter(x=>typeof x.command==='string'&&typeof x.name==='string');onResults(examples);source.replaceChildren(el('span','来源：TLDR Pages · '+(r.language==='zh'?'中文':r.language==='en'?'英文':'无匹配')+' · CC BY 4.0 '));const link=el('a','查看原始页面');link.href=r.source;link.target='_blank';link.rel='noopener noreferrer';source.append(link);if(!examples.length)source.append(el('span',' · 没有找到示例，请尝试其他命令名称。'));for(const name of r.related||[]){related.append(button(name.replaceAll('-',' '),()=>{query.value=name;return load();}));}}catch(e){if(d.open&&seq===generation){onError(e.message);source.textContent='网络命令库查询失败，请重试。';}}finally{if(d.open&&seq===generation){loading=false;search.disabled=false;onLoading(false);}}}
 query.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();load().catch(fail);}});d.addEventListener('close',()=>{generation++;},{once:true});row.append(query,search);panel.append(row,related,source);return {panel,query};
}
function commandEditor(s,quick=false){
  const network=quick==='network';
  if(!s?.connected){notice('请先连接服务器。',true);return;}
  const {d,body,footer}=editorModal(network?'网络命令':quick?'使用快速命令':'输入命令','当前会话：'+s.host.label,false,'terminalCommandDialog'+(network?' terminalNetworkDialog':''));
  const editor=el('textarea');editor.dataset.uiLayoutKey='terminal.command.'+(network?'network':quick?'quick':'manual');editor.spellcheck=false;editor.autocomplete='off';editor.placeholder='每行输入一条命令，也可编辑多行脚本';editor.setAttribute('aria-label','待执行的命令');
  if(network){
    
    const list=el('div',undefined,'terminalQuickList'),error=el('p','','errorText');error.hidden=true;
    const appendCommand=cmd=>{editor.value+=(editor.value&&!editor.value.endsWith('\n')?'\n':'')+cmd.command;editor.dispatchEvent(new Event('input'));editor.focus();};
    const library=networkCommandSearch(d,{onResults:items=>{list.replaceChildren();for(const cmd of items){const b=button('',()=>appendCommand(cmd),'terminalQuickChoice');b.append(el('strong',cmd.name),el('code',cmd.command),el('small','加入待执行命令','muted'));b.title=cmd.command;list.append(b);}if(!items.length)list.append(el('p','暂无命令示例','muted'));},onLoading:busy=>{if(busy)list.replaceChildren(el('p','正在查询…','muted'));},onError:msg=>{error.textContent=msg;error.hidden=!msg;}});
    list.append(el('p','搜索命令名称，点击示例加入下方编辑框。','muted'));body.append(library.panel,error,list);library.query.focus();
  }else if(quick){
    const search=el('input'),group=el('select'),list=el('div',undefined,'terminalQuickList'),tools=el('div',undefined,'terminalQuickFilters');search.type='search';search.placeholder='搜索快速命令';search.setAttribute('aria-label','搜索快速命令');
    for(const g of ['',...allCommandGroups()]){const o=el('option',g||'全部分组');o.value=g;group.append(o);}group.setAttribute('aria-label','命令分组');
    function draw(){const q=search.value.trim().toLowerCase();list.replaceChildren();for(const cmd of commands.filter(x=>applicableCommand(x,s)&&(!group.value||x.group===group.value)&&[x.name,x.command,x.group||'',x.tags||'',x.notes||''].join(' ').toLowerCase().includes(q))){const b=button('',()=>{editor.value+=(editor.value&&!editor.value.endsWith('\n')?'\n':'')+cmd.command;editor.focus();},'terminalQuickChoice');b.append(el('strong',cmd.name),el('code',cmd.command));list.append(b);}if(!list.childElementCount)list.append(el('p','暂无匹配的快速命令','muted'));}
    group.onchange=draw;search.oninput=draw;tools.append(group,search);body.append(tools,list);draw();
  }
  body.append(editor,el('p',network?'请核对示例参数及命令作用。单行可填入终端，多行请核对后使用执行命令；搜索及选择不会自动执行。':'命令不会自动执行。确认后按原始顺序发送至当前会话，请确保 Shell 已准备接收命令。','muted'));
  const paste=button('填入终端',()=>{if(!s.connected||!sessions.has(s.key))throw Error('会话已断开');if(!editor.value.trim())return;const value=editor.value;if(network&&/[\x00-\x1f\x7f]/.test(value)){notice('请使用单行命令填入终端；多行命令请核对后执行。',true);return;}d.close();terminalPaste(s,value);});
  const run=button('执行命令',async()=>{const value=editor.value.replace(/\r\n?/g,'\n').replace(/\n+$/,'');if(!value.trim())return;if(/\{\{[a-zA-Z_][a-zA-Z0-9_]*\}\}/.test(value))throw Error('请先填写模板参数');if(network&&/[\x00-\x08\x0b-\x1f\x7f]/.test(value)){notice('命令含不支持的控制字符，请检查内容。',true);return;}if(!s.connected||!sessions.has(s.key))throw Error('会话已断开');if(!await uiConfirm('向 '+s.host.label+' 发送 '+value.split('\n').length+' 行命令？请确认内容及当前 Shell 状态。',{title:'执行命令',confirmText:'执行',tone:'warning'}))return;if(!s.connected||!sessions.has(s.key))throw Error('会话已断开');d.close();rememberCommand(s,value);await send(s,value.replace(/\n/g,'\r')+'\r');s.term.focus();},'primary');
  footer.append(paste,run);if(network){const update=()=>{paste.disabled=!editor.value.trim()||/[\x00-\x1f\x7f]/.test(editor.value);run.disabled=!editor.value.trim();};editor.addEventListener('input',update);update();}else if(!quick)editor.focus();
}
async function terminalPaste(s,value){if(!s?.connected||s.recovering||typeof value!=='string'||!value)return;if(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value)){notice('粘贴内容含控制字符，已拦截');return;}if(/[\r\n]/.test(value)){const {d,body,footer}=editorModal('多行粘贴预览','当前会话：'+terminalName(s)+'。原样粘贴可能立即执行；编辑区不会自动发送。');const input=el('textarea');input.value=value;input.rows=8;body.append(input);footer.append(button('填入命令栏',()=>{if(/[\r\n]/.test(input.value)){notice('多行命令请使用原样粘贴或命令编辑器',true);return;}activate(s.key);$('termCommand').value=input.value;d.close();}),button('确认原样粘贴',async()=>{const text=input.value;if(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(text))throw Error('含控制字符');if(!await uiConfirm('确认原样发送 '+text.split(/\r\n|\r|\n/).length+' 行文本？可能立即执行。',{title:'粘贴确认',confirmText:'发送',tone:'warning'}))return;if(!s.connected||s.recovering||!sessions.has(s.key))return;d.close();s.term.focus();s.term.paste(text);},'primary'));return;}if(!s.connected||s.recovering||!sessions.has(s.key))return;s.term.focus();s.term.paste(value);}
async function pasteFromClipboard(s){
  if(!s?.connected)return;
  if(window.isSecureContext&&navigator.clipboard?.readText){try{const value=await navigator.clipboard.readText();terminalPaste(s,value);return;}catch(_){}}
  const {d,body,footer}=editorModal('粘贴到终端','请在下方按 Ctrl+V / ⌘V 粘贴，再确认发送至当前终端。');
  const input=el('textarea');input.rows=5;input.placeholder='在此粘贴命令或文本';body.append(input);
  footer.append(button('粘贴',()=>{const value=input.value;d.close();terminalPaste(s,value);},'primary'));input.focus();
}

function showTerminalMenu(s,x,y,selectionBeforeClick=''){
  document.querySelector('.sshContextMenu')?.dispatchEvent(new Event('dismiss'));
  const selected=selectionBeforeClick||terminalSelection(s),menu=el('div',undefined,'sshContextMenu terminalClipboardMenu');menu.setAttribute('role','menu');
  const dismiss=()=>{menu.remove();document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',key,true);};
  const outside=e=>{if(!menu.contains(e.target))dismiss();},key=e=>{if(e.key==='Escape')dismiss();};
  menu.addEventListener('dismiss',dismiss,{once:true});
  const add=(label,fn,disabled=false)=>{const item=el('button',label,'sshContextItem');item.type='button';item.disabled=disabled;item.setAttribute('role','menuitem');item.addEventListener('click',()=>{dismiss();try{Promise.resolve(fn()).catch(fail);}catch(e){fail(e);}});menu.append(item);};
  add('复制',()=>terminalCopy(s,selected));add('粘贴',()=>pasteFromClipboard(s),!s.connected);
  add('选择全部文本',()=>terminalTextDialog(s,terminalBufferText(s.term),true));add('返回最新输出',()=>s.term.scrollToBottom());add('清屏（本地）',()=>s.term.write('\x1b[2J\x1b[H'));add('重新连接',()=>reconnectTab(s),s.connecting);add('命令历史',()=>historyDialog(s));
  menu.append(el('div',undefined,'terminalMenuDivider'));add('搜索、日志与显示',()=>terminalTools(s));add('使用快速命令',()=>commandEditor(s,true),!s.connected);add('网络命令',()=>commandEditor(s,'network'),!s.connected);add('输入命令',()=>commandEditor(s),!s.connected);
  menu.addEventListener('pointerdown',e=>{if(e.pointerType==='mouse')e.preventDefault();});
  (document.fullscreenElement||document.body).append(menu);menu.style.left=Math.max(4,Math.min(x,innerWidth-menu.offsetWidth-4))+'px';menu.style.top=Math.max(4,Math.min(y,innerHeight-menu.offsetHeight-4))+'px';
  document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',key,true);
}
function setupClipboard(s){
  const {term,screen}=s;
  term.attachCustomKeyEventHandler(e=>{
    if(e.isComposing||e.keyCode===229)return true;if(e.type!=='keydown'||e.altKey||!(e.ctrlKey||e.metaKey))return true;
    const key=e.key.toLowerCase();
    if(key==='f'&&e.shiftKey){e.preventDefault();terminalTools(s);return false;}
    if(key==='c'&&(terminalSelection(s)||e.shiftKey||e.metaKey)){e.preventDefault();terminalCopy(s).catch(fail);return false;}
    if(key==='v')return false;
    return true;
  });
  screen.addEventListener('copy',e=>{const value=terminalSelection(s);if(!value||!e.clipboardData)return;e.clipboardData.setData('text/plain',value);e.preventDefault();e.stopImmediatePropagation();},true);
  screen.addEventListener('paste',e=>{if(!e.clipboardData)return;const value=e.clipboardData.getData('text/plain');e.preventDefault();e.stopImmediatePropagation();terminalPaste(s,value);},true);
  screen.addEventListener('dragstart',e=>e.preventDefault());let rightSelection='';screen.addEventListener('pointerdown',e=>{rightSelection=e.button===2?terminalSelection(s):'';},true);let hold=null,lastHold=0;
  function cancelHold(){if(hold){clearTimeout(hold.timer);hold=null;}}
  screen.addEventListener('pointerdown',e=>{if(e.pointerType!=='touch')return;if(!e.isPrimary){cancelHold();return;}cancelHold();const x=e.clientX,y=e.clientY;hold={id:e.pointerId,x,y,timer:setTimeout(()=>{hold=null;lastHold=Date.now();showTerminalMenu(s,x,y);},550)};});
  screen.addEventListener('pointermove',e=>{if(hold&&hold.id===e.pointerId&&Math.hypot(e.clientX-hold.x,e.clientY-hold.y)>10)cancelHold();});
  for(const type of ['pointerup','pointercancel','pointerleave','lostpointercapture'])screen.addEventListener(type,cancelHold);screen.addEventListener('touchmove',cancelHold,{passive:true});
  screen.addEventListener('contextmenu',e=>{e.preventDefault();cancelHold();if(Date.now()-lastHold<750)return;showTerminalMenu(s,e.clientX,e.clientY,rightSelection);rightSelection='';});
}
function terminalSettings(){let v={idle:600,transport:'auto',limit:8};try{Object.assign(v,JSON.parse(localStorage.getItem('ipsync.terminalConnection')||'{}'));}catch(_){}v.limit=Math.max(1,Math.min(12,Math.floor(Number(v.limit)||8)));return v;}
function terminalDownload(name,value){const url=URL.createObjectURL(new Blob([value],{type:'text/plain;charset=utf-8'})),a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
/* Shared compact tool surfaces: clear actions, scroll locally, and retain dialog resizing. */
function tuDialog(title,subtitle,kind,badge=''){
 const result=editorModal(title,subtitle,false,'terminalToolDialog tu-'+kind),{d,body}=result;
 const caption=d.querySelector('.dialogWindowCaption');if(caption)caption.textContent=title;
 const header=el('section',undefined,'tuHero'),copy=el('div',undefined,'tuHeroCopy');
 copy.append(el('h3',title),el('small',subtitle,'muted'));header.append(copy);
 const meta=el('span',badge,'tuBadge');meta.hidden=!badge;header.append(meta);body.append(header);
 return {...result,meta,header};
}
function tuCard(title,note=''){const card=el('section',undefined,'tuCard'),head=el('div',undefined,'tuCardHead');head.append(el('h4',title));if(note)head.append(el('small',note,'muted'));card.append(head);return card;}
function tuField(label,control){const w=el('label',undefined,'field tuField');w.append(el('span',label),control);control.setAttribute('aria-label',label);return w;}
function tuSelect(options,value){const s=el('select');for(const [v,n] of options){const o=el('option',n);o.value=v;s.append(o);}if(value!=null)s.value=value;return s;}
function tuSwitch(label,note,checked){const w=el('label',undefined,'tuSwitch'),text=el('span'),i=el('input');i.type='checkbox';i.className='switchControl';i.setAttribute('role','switch');i.setAttribute('aria-label',label);i.checked=!!checked;text.append(el('strong',label));if(note)text.append(el('small',note,'muted'));w.append(text,i);return {w,i};}
function tuEmpty(title,note='',action=null){const box=el('div',undefined,'tuEmpty');box.append(el('span','—','tuEmptyMark'),el('strong',title));if(note)box.append(el('small',note,'muted'));if(action)box.append(action);return box;}
function tuTabs(items,initial,onChange=()=>{}){
 const nav=el('div',undefined,'tuTabs');nav.setAttribute('role','tablist');const tabs=new Map();
 for(const [key,title,panel] of items){const b=button(title,()=>select(key),'tuTab');b.setAttribute('role','tab');panel.setAttribute('role','tabpanel');tabs.set(key,{b,panel});nav.append(b);}
 function select(key){if(!tabs.has(key))return;for(const [id,{b,panel}] of tabs){b.setAttribute('aria-selected',String(id===key));b.classList.toggle('active',id===key);panel.hidden=id!==key;}onChange(key);}
 select(initial);return {nav,select};
}
function tuActions(...nodes){const row=el('div',undefined,'tuActions');row.append(...nodes);return row;}
function tuActionRow(title,note,action){const row=el('div',undefined,'tuActionRow'),info=el('div',undefined,'tuRowInfo');info.append(el('strong',title));if(note)info.append(el('small',note,'muted'));row.append(info,action);return row;}
function tuDate(value){const n=new Date(value);return Number.isFinite(n.getTime())?n.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'—';}
function terminalTools(s){
 if(!s){notice('请先打开一个 SSH 终端会话',true);return;}
 const {d,body,footer,meta}=tuDialog('搜索与日志',s.host.label+' · 当前终端输出缓冲区','search',s.connected?'已连接':'历史输出');
 const searchPanel=el('section',undefined,'tuTabPanel'),logsPanel=el('section',undefined,'tuTabPanel'),tabs=tuTabs([['search','输出搜索',searchPanel],['logs','日志与输出',logsPanel]],'search');
 body.append(tabs.nav,searchPanel,logsPanel);
 const search=el('input');search.type='search';search.placeholder='输入要查找的文本';search.setAttribute('aria-label','搜索终端输出');search.maxLength=100;
 const re=tuSwitch('正则搜索','仅支持简单量词、字符类和锚点。',false),results=el('div',undefined,'tuList tuSearchResults'),count=el('span','未搜索','muted'),query=el('div',undefined,'tuSearchQuery');
 let matches=[],matchAt=-1;
 const prev=button('↑ 上一个',()=>jump(-1)),next=button('↓ 下一个',()=>jump(1)),locate=button('定位并返回终端',()=>{if(matchAt>=0&&jump(0)){d.close();s.term.focus();}},'primary');
 function update(){prev.disabled=next.disabled=!matches.length;locate.disabled=matchAt<0;count.textContent=matches.length?(matchAt>=0?(matchAt+1)+' / ':'')+matches.length+' 条匹配行（最多 200 条）':'没有匹配结果';}
 function jump(step){if(!matches.length)return false;const at=matchAt<0?(step<0?matches.length-1:0):(matchAt+step+matches.length)%matches.length,m=matches[at];
  if(s.term.buffer.active.getLine(m.row)?.translateToString(true)!==m.text){count.textContent='终端输出已变化，请重新搜索';matches=[];matchAt=-1;prev.disabled=next.disabled=locate.disabled=true;return false;}
  matchAt=at;s.term.scrollToLine(m.row);s.term.select(m.col,m.row,m.len);for(const [i,n] of [...results.querySelectorAll('[data-match]')].entries())n.classList.toggle('active',i===matchAt);results.querySelector('[data-match="'+matchAt+'"]')?.scrollIntoView({block:'nearest'});update();return true;
 }
 function find(){
  results.replaceChildren();matches=[];matchAt=-1;update();const q=search.value;if(!q){results.append(tuEmpty('输入关键词开始搜索','仅搜索当前缓冲区最近 10000 行。'));count.textContent='未搜索';return;}
  let regex=null;if(re.i.checked){if(/[(){}|\\]/.test(q)||(q.match(/[*+?]/g)||[]).length>1){results.append(tuEmpty('正则过于复杂','请使用字符类、锚点或简单量词。'));return;}try{regex=new RegExp(q,'i');}catch(e){results.append(tuEmpty('正则表达式无效',e.message));return;}}
  for(let row=Math.max(0,s.term.buffer.active.length-10000);row<s.term.buffer.active.length;row++){
   const cellLine=s.term.buffer.active.getLine(row),line=cellLine?.translateToString(true)||'',match=regex?regex.exec(line.slice(0,2000)):null,index=regex?(match?.index??-1):line.toLowerCase().indexOf(q.toLowerCase());if(index<0)continue;
   const length=regex?match[0].length:q.length;let col=0,chars=0,endCol=0;
   for(let i=0;i<cellLine.length;i++){const cell=cellLine.getCell(i);if(!cell||cell.getWidth()===0)continue;const n=(cell.getChars()||' ').length;if(chars<=index&&index<chars+n)col=i;if(chars<index+length)endCol=i+Math.max(1,cell.getWidth());chars+=n;}
   const at=matches.length;matches.push({row,col,len:Math.max(1,endCol-col),text:line});const result=button('',()=>{matchAt=at;jump(0);},'tuSearchResult');result.dataset.match=String(at);
   const text=el('code');text.append(document.createTextNode(line.slice(0,index)),el('mark',line.slice(index,index+length)),document.createTextNode(line.slice(index+length)));result.append(el('small','行 '+(row+1),'muted'),text);results.append(result);if(matches.length>=200)break;
  }
  if(!matches.length)results.append(tuEmpty('没有匹配结果','尝试其他关键词或关闭正则搜索。'));else jump(1);update();
 }
 query.append(search,button('搜索',find,'primary'));search.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();find();}};
 const searchBar=el('div',undefined,'tuSearchBar');searchBar.append(re.w,button('错误关键词',()=>{search.value='ERROR';re.i.checked=false;find();}));const nav=el('div',undefined,'tuResultNav');nav.append(count,tuActions(prev,next,locate));
 searchPanel.append(query,searchBar,nav,results);results.append(tuEmpty('输入关键词开始搜索','可定位匹配行并回到终端查看上下文。'));prev.disabled=next.disabled=locate.disabled=true;
 const record=tuCard('输出录制与导出'),recordState=el('div',undefined,'tuRecordState'),recordProgress=el('progress'),recordButton=button('开始录制',()=>{if(s.recording){terminalDownload('terminal-recording-'+Date.now()+'.log',new TextDecoder().decode(concatBytes(s.recording.chunks)));s.recording=null;}else{s.recording={chunks:[],bytes:0};notice('开始录制输出，可能包含敏感信息');}drawStatus();},'primary');
 recordProgress.max=4194304;recordProgress.value=0;recordProgress.setAttribute('aria-label','录制容量');
 const recordingBox=el('div',undefined,'tuRecordingBox');recordingBox.append(recordState,recordProgress,recordButton);
 const exportOutput=button('导出当前输出',()=>terminalDownload('terminal-'+Date.now()+'.txt',terminalBufferText(s.term)));
 record.append(recordingBox,tuActionRow('当前缓冲区','保存已有输出为文本',exportOutput));
 const output=tuCard('输出查看'),pause=button('暂停显示',()=>{pauseDisplay(s);drawStatus();}),latest=button('返回最新输出',()=>{s.term.scrollToBottom();d.close();});
 const displayState=el('small','','muted');
 const pauseRow=tuActionRow('实时显示','',pause);pauseRow.firstChild.append(displayState);
 output.append(pauseRow,tuActionRow('最新位置','回到终端底部',latest));
 const cleanup=tuCard('本地显示清理','只影响本地显示，不执行远程命令。'),cleanupGrid=el('div',undefined,'tuTwoCols tuCleanupGrid');
 cleanupGrid.append(tuActionRow('滚动缓冲','清除历史显示内容',button('清除滚动缓冲',async()=>{if(await uiConfirm('清除当前终端的本地滚动缓冲？',{title:'清理缓冲',confirmText:'清除',tone:'warning'})){s.term.clear();matches=[];matchAt=-1;results.replaceChildren(tuEmpty('缓冲区已清除'));update();}} ,'danger')),tuActionRow('当前屏幕','清空屏幕显示',button('清屏（本地）',()=>{s.term.write('\x1b[2J\x1b[H');matches=[];matchAt=-1;results.replaceChildren(tuEmpty('显示已清空'));update();})));
 cleanup.append(cleanupGrid);const logLayout=el('div',undefined,'tuTwoCols tuLogLayout');logLayout.append(record,output);logsPanel.append(logLayout,cleanup);
 function drawStatus(){const badge=el('span',s.recording?'录制中':'未录制','tuBadge');badge.dataset.state=s.recording?'active':'muted';recordState.replaceChildren(badge,el('small',fmFormatSize(s.recording?.bytes||0)+' / 4 MiB','muted'));recordProgress.value=s.recording?.bytes||0;displayState.textContent=s.paused?'已暂停，仍保留后台输出':s.connected?'正在接收终端输出':'当前为历史输出';recordButton.textContent=s.recording?'停止录制并导出':'开始录制';recordButton.disabled=!s.connected&&!s.recording;pause.textContent=s.paused?'继续显示':'暂停显示';pause.disabled=!s.connected;meta.textContent=s.connected?(s.paused?'已暂停显示':'已连接'):'历史输出';}
 drawStatus();const timer=setInterval(drawStatus,1000);d.addEventListener('close',()=>clearInterval(timer),{once:true});footer.append(button('关闭',()=>d.close(),'primary'));search.focus();
}
function concatBytes(chunks){const out=new Uint8Array(chunks.reduce((n,x)=>n+x.length,0));let p=0;for(const x of chunks){out.set(x,p);p+=x.length;}return out;}
async function receiveOutput(s,r){
 if(!sessions.has(s.key))return;
 s.tcpRtt=r.tcp_rtt;if(s.latencyNode&&Number.isFinite(s.tcpRtt)){s.latencyNode.textContent=(s.recovering?'恢复通信中':'已连接')+' · '+s.tcpRtt+' ms';s.latencyNode.title='SSH 对端 TCP 平滑往返时间（Linux TCP_INFO）';}
 if(r.gap)s.term.writeln('\r\n[后台输出超过保留上限，部分历史已丢失]');
 if(r.data){
  const bytes=Uint8Array.from(atob(r.data),c=>c.charCodeAt(0));
  if(s.recording){const left=4194304-s.recording.bytes;if(left>0){s.recording.chunks.push(bytes.slice(0,left));s.recording.bytes+=Math.min(left,bytes.length);}}
  const osc=s.oscReports||0;await new Promise(resolve=>s.term.write(bytes,resolve));
  if(!sessions.has(s.key))return;if((s.oscReports||0)===osc)readPromptDirectory(s);followDirectory(s);
 }
 s.offset=r.offset;
 if(r.closed){s.connected=false;s.endReason=r.reason;s.term.writeln('\r\n[SSH 会话已结束；可重新建立连接，命令不会重放]');draw();}
}
function terminalAction(s,action,extra={}){
 const ws=s.wire;
 if(!ws||ws.readyState!==1)return boundedCall(action,{id:s.id,...extra});
 const seq=++s.wireSeq;
 return new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>{s.wirePending.delete(seq);ws.close();reject(Error('实时命令应答超时，未重发'));},8000);
  s.wirePending.set(seq,{resolve,reject,timer});
  try{ws.send(JSON.stringify({action,seq,...extra}));}catch(e){clearTimeout(timer);s.wirePending.delete(seq);reject(e);}
 });
}
function wireBackoff(s){s.wireFailures=Math.min(6,(s.wireFailures||0)+1);s.nextWireTry=Date.now()+Math.min(60000,1000*2**s.wireFailures);}
function mayRetryWire(s){return terminalSettings().transport!=='http'&&typeof WebSocket!=='undefined'&&!s.paused&&!s.recovering&&!s.wire&&!s.wireStarting&&!s.pendingInput&&Date.now()>=(s.nextWireTry||0);}
window.addEventListener('online',()=>{for(const s of sessions.values())s.nextWireTry=0;});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)for(const s of sessions.values())s.nextWireTry=0;});
async function startWire(s){
 if(terminalSettings().transport==='http'||typeof WebSocket==='undefined'||s.paused){poll(s);return;}
 if(s.wireStarting||s.wire||!s.connected||!sessions.has(s.key))return;
 s.wireStarting=true;
 let ws;
 try{
  const r=await boundedCall('ws_ticket',{id:s.id});if(!sessions.has(s.key)||!s.connected)return;
  const url=new URL('/api/terminal/ws',location.href);url.protocol=location.protocol==='https:'?'wss:':'ws:';
  ws=new WebSocket(url,'ipsync.'+r.ticket);
 }catch(_){wireBackoff(s);s.wireStarting=false;poll(s);return;}
 finally{s.wireStarting=false;}
 s.wire=ws;s.wireSeq=0;s.wirePending=new Map();let chain=Promise.resolve();
 const timer=setTimeout(()=>ws.close(),4000);let openedAt=0;
 ws.onopen=()=>{openedAt=Date.now();clearTimeout(timer);if(!sessions.has(s.key)||!s.connected){ws.close();return;}s.recovering=false;s.latency=undefined;draw();if(!s.paused)ws.send(JSON.stringify({action:'subscribe',offset:s.offset||0}));};
 ws.onmessage=e=>{
  let r;try{r=JSON.parse(e.data);}catch(_){ws.close();return;}
  if(r.type==='result'){const p=s.wirePending.get(r.seq);if(p){clearTimeout(p.timer);s.wirePending.delete(r.seq);r.ok?p.resolve(r):p.reject(Error(r.error));}return;}
  if(r.type!=='output'){ws.close();return;}
  chain=chain.then(async()=>{
   if(s.wire!==ws||!sessions.has(s.key))return;
   if(!s.paused){await receiveOutput(s,r);if(ws.readyState===WebSocket.OPEN&&s.wire===ws)ws.send(JSON.stringify({action:'ack',offset:r.offset}));}
   if(!s.connected)ws.close();
  }).catch(()=>ws.close());
 };
 ws.onerror=()=>ws.close();
 ws.onclose=()=>{
  clearTimeout(timer);for(const p of s.wirePending.values()){clearTimeout(p.timer);p.reject(Error('实时连接已断开，未重发输入'));}s.wirePending.clear();
  chain.finally(()=>{if(s.wire!==ws)return;s.wire=null;if(openedAt&&Date.now()-openedAt>=30000)s.wireFailures=0;wireBackoff(s);s.inputEpoch=(s.inputEpoch||0)+1;if(s.connected&&sessions.has(s.key)){status('实时连接不可用，已切换兼容轮询；不重发输入');poll(s);}});
 };
}
function pauseDisplay(s){
 s.paused=!s.paused;
 // Fall back to HTTP while paused. Resume from the last fully rendered offset.
 if(s.wire)s.wire.close();
}

async function poll(s){
 if(!s.connected||!sessions.has(s.key)||s.wire||s.wireStarting)return;
 if(s.paused){try{const r=await boundedCall('touch',{id:s.id});if(r.closed){s.connected=false;draw();return;}}catch(_){}s.timer=setTimeout(()=>poll(s),3000);return;}
 let delay=180;
 try{
  const started=performance.now(),r=await boundedCall('poll',{id:s.id,offset:s.offset||0});if(!sessions.has(s.key))return;
  const now=performance.now();s.latency=Math.round(now-started);if(s.latencyNode&&!Number.isFinite(s.tcpRtt))s.latencyNode.textContent=(s.recovering?'恢复通信中':'已连接')+' · '+s.latency+' ms';
  if(s.recovering){s.recovering=false;s.failures=0;draw();status('已恢复原 SSH 会话，未重发输入');}
  await receiveOutput(s,r);if(!s.connected)return;
  if(!r.more&&mayRetryWire(s)){startWire(s);return;}
  if(r.data){s.emptyPolls=0;delay=r.more?0:80;}else{s.emptyPolls=(s.emptyPolls||0)+1;delay=Math.min(1800,180+s.emptyPolls*100);}
 }catch(e){
  if(!sessions.has(s.key))return;
  s.inputEpoch=(s.inputEpoch||0)+1;s.recovering=true;s.failures=(s.failures||0)+1;
  if(/会话不存在|会话已关闭|登录已失效|重新登录|主机连接配置已变化/.test(e.message)){s.connected=false;s.recovering=false;draw();status(e.message);return;}
  delay=Math.min(10000,500*2**Math.min(5,s.failures));status('通信中断，尝试恢复原会话；输入已暂停');draw();
 }
 s.timer=setTimeout(()=>poll(s),delay);
}
function rememberSessions(){try{const live=[...sessions.values()].filter(s=>s.connected&&s.id);sessionStorage.setItem('ipsync.terminalSessionIds',JSON.stringify(live.map(s=>s.id)));sessionStorage.setItem('ipsync.terminalLayout',JSON.stringify({tabs:live.map(s=>({id:s.id,name:s.name||'',color:s.color||''})),active:sessions.get(active)?.id,panes:paneKeys.map(k=>sessions.get(k)?.id).filter(Boolean)}));}catch(_){}}

async function restoreSessions(){
 let ids=[];try{ids=JSON.parse(sessionStorage.getItem('ipsync.terminalSessionIds')||'[]');}catch(_){}
 if(!Array.isArray(ids)||!ids.length)return;
 const r=await call('list'),available=new Map(r.sessions.filter(x=>!x.ended).map(x=>[x.id,x]));
 let layout={};try{layout=JSON.parse(sessionStorage.getItem('ipsync.terminalLayout')||'{}');}catch(_){}
 for(const id of ids.slice(0,terminalSettings().limit)){const x=available.get(id),meta=(layout.tabs||[]).find(t=>t.id===id)||{};if(x&&hosts.some(h=>h.id===x.profile_id&&h.host_trusted)&&![...sessions.values()].some(s=>s.id===id))await connect(x,meta);}
 const byId=new Map([...sessions.values()].map(s=>[s.id,s.key]));paneKeys=(layout.panes||[]).map(id=>byId.get(id)).filter(k=>k!==undefined);if(byId.has(layout.active))activate(byId.get(layout.active));else draw();
 rememberSessions();
}
async function close(key,strict=false){const s=sessions.get(key);if(!s)return;if(s.controller?.state.busy){if(strict)throw Error('文件操作尚未完成');status('文件操作正在进行，请完成后关闭。');return;}if(strict&&s.id){s.inputEpoch=(s.inputEpoch||0)+1;s.recovering=true;try{await call('close',{id:s.id});}catch(e){s.recovering=false;if(!/会话不存在|会话已过期|会话已关闭/.test(e.message))throw e;}}s.controller?.dispose?.();sessions.delete(key);s.connected=false;clearTimeout(s.timer);clearTimeout(s.resizeTimer);if(s.wire)s.wire.close();if(s.id&&!strict)call('close',{id:s.id}).catch(()=>{});s.term.dispose();fitObserver.unobserve(s.screen);s.screen.remove();s.files.remove();if(active===key)active=[...sessions.keys()].at(-1)||null;draw();rememberSessions();}
async function connect(resume=null,meta={}){const host=hosts.find(h=>h.id===(resume?.profile_id||meta.profile_id||$('termHost').value));if(!host||!host.host_trusted)throw Error('请先测试连接并确认 SSH 指纹');const limit=terminalSettings().limit;if(sessions.size>=limit)throw Error('最多同时打开 '+limit+' 个会话');await prepare();if(sessions.size>=limit)throw Error('会话已达上限');const key=++serial,screen=el('div',undefined,'termScreen'),files=$('fmWindowTemplate').content.firstElementChild.cloneNode(true);files.classList.add('termFileWorkspace');for(const e of files.querySelectorAll('[id]')){e.dataset.fmId=e.id;e.id='term'+key+'-'+e.id;}files.querySelector('.fmStoragePanel').hidden=true;
screen.style.setProperty('--ssh-fg',terminalPalette().foreground);screen.style.setProperty('--ssh-bg',terminalPalette().background);$('termScreens').append(screen);$('termFiles').append(files);const term=new window.Terminal({fontSize:prefs.fontSize,scrollback:prefs.scrollback,cursorStyle:prefs.cursorStyle,fontFamily:prefs.fontFamily+', monospace',lineHeight:prefs.lineHeight,letterSpacing:prefs.letterSpacing,scrollSensitivity:prefs.scrollSensitivity,cursorBlink:prefs.cursorBlink,cursorInactiveStyle:prefs.cursorStyle,theme:terminalPalette()}),addon=new window.FitAddon.FitAddon();term.loadAddon(addon);term.open(screen);term.write('\x1b[?25h');const s={key,host,term,fit:addon,screen,files,connected:false,connecting:true,followEnabled:true,id:null,chain:Promise.resolve(),name:typeof meta.name==='string'?meta.name.slice(0,60):'',color:meta.color||'',tmux:resume?.tmux||meta.tmux||'',modifiers:{Ctrl:0,Alt:0}};setupClipboard(s);setupTerminalPane(s);sessions.set(key,s);fitObserver.observe(screen);s.controller=createFileController(files,()=>{},{rmrfProfile:host.id,rmrfPlan:(scope,items)=>call('rmrf_plan',{id:s.id,profile_id:scope.profile_id,items}),rmrfDelete:(scope,token)=>call('rmrf_delete',{id:s.id,profile_id:scope.profile_id,token,confirm:true,permanent_confirm:true}),permissions:item=>call('permissions',{id:s.id,path:item.path,directory:item.directory}),properties:(item,calculate)=>call('properties',{id:s.id,path:item.path,directory:item.directory,calculate}),chmod:(item,mode,previous,recursive=false)=>call('chmod',{id:s.id,path:item.path,directory:item.directory,mode,previous,recursive,confirm:true}),inspectPermissions:items=>call('permissions_inspect',{id:s.id,items}),batchPermissions:(items,mode,uid,gid,recursive=false)=>call('permissions_batch',{id:s.id,items,mode,uid,gid,recursive,confirm:true}),absolute:path=>(s.root||'/').replace(/\/+$/,'')+'/'+path,cd:path=>{const absolute=(s.root||'/').replace(/\/+$/,'')+'/'+path;return send(s,'cd -- '+ "'"+absolute.replace(/'/g,"'\"'\"'")+"'"+'\r');}});term.parser.registerOscHandler(7,data=>{try{const url=new URL(data);if(url.protocol!=='file:')return false;const cwd=decodeURIComponent(url.pathname);if(!cwd.startsWith('/')||/[\x00-\x1f\x7f]/.test(cwd))return false;s.oscReports=(s.oscReports||0)+1;if(cwd!==s.cwd){s.cwd=cwd;s.nextFollow=0;}return true;}catch(_){return false;}});activate(key);fitSession(s);fit();term.onData(data=>send(s,modifiedInput(s,data)));term.onResize(({cols,rows})=>{clearTimeout(s.resizeTimer);s.resizeTimer=setTimeout(()=>{if(s.connected&&!s.recovering)terminalAction(s,'resize',{cols:Math.max(2,Math.min(500,cols)),rows:Math.max(2,Math.min(300,rows))}).catch(()=>{});},100);});try{const r=resume?await call('attach',{id:resume.id}):await call('open',{profile_id:host.id,cols:term.cols,rows:term.rows,idle:terminalSettings().idle,limit,tmux:s.tmux});if(!sessions.has(key)){call('close',{id:r.id}).catch(()=>{});return;}s.id=r.id;s.tmux=r.tmux||s.tmux;if(s.tmux){const recent=termLocal('tmuxRecent',[]);termSave('tmuxRecent',[{profile_id:s.host.id,name:s.tmux},...(Array.isArray(recent)?recent.filter(x=>x.profile_id!==s.host.id||x.name!==s.tmux):[])].slice(0,30));}s.offset=r.offset||0;s.root=r.root;s.home=r.home;s.connecting=false;s.connected=true;rememberSessions();draw();call('resize',{id:s.id,cols:Math.max(2,Math.min(500,term.cols)),rows:Math.max(2,Math.min(300,term.rows))}).catch(()=>{});startWire(s);s.controller.selectServer(host).then(()=>followDirectory(s)).catch(fail);status('');if(active===key&&page==='main'&&!$('terminalView').hidden)term.focus();}catch(e){if(!sessions.has(key))return;s.connecting=false;term.writeln('\r\n[连接失败]');status(e.message);draw();}}
function applicableCommand(c,s){return (!c.host||c.host===s?.host.id)&&(!c.host_group||c.host_group===s?.host.group);}
function quickOptions(){const sel=$('termQuick');sel.replaceChildren();const o=el('option','快速命令');o.value='';sel.append(o);commands.map((c,i)=>({c,i})).filter(({c})=>applicableCommand(c,sessions.get(active))).sort((a,b)=>Number(!!b.c.favorite)-Number(!!a.c.favorite)||(b.c.last_used||0)-(a.c.last_used||0)).forEach(({c,i})=>{const opt=el('option',(c.favorite?'★ ':'')+c.name);opt.value=String(i);sel.append(opt);});}
let commandSync={enabled:false,revision:'',dirty:false},commandSyncTimer=0,commandSyncBusy=false;
try{Object.assign(commandSync,JSON.parse(localStorage.getItem('ipsync.commandSync')||'{}'));}catch(_){}
function saveCommandSync(){try{localStorage.setItem('ipsync.commandSync',JSON.stringify(commandSync));}catch(_){}}
function cacheCommands(){try{localStorage.setItem('ipsync.terminalCommands',JSON.stringify(commands));}catch(_){}quickOptions();}
function storeCommands(){cacheCommands();if(commandSync.enabled){commandSync.dirty=true;saveCommandSync();clearTimeout(commandSyncTimer);commandSyncTimer=setTimeout(()=>refreshCommandSync().catch(()=>{}),800);}}
async function refreshCommandSync(){
 if(!commandSync.enabled||commandSyncBusy)return;
 commandSyncBusy=true;
 try{
  const r=await call('commands_get');if(!commandSync.enabled)return;
  if(commandSync.dirty){
   if(r.revision!==commandSync.revision){commandSync.enabled=false;saveCommandSync();notice('命令库发生版本冲突，本地修改已保留，请打开服务端命令库核对',true);return;}
   const snapshot=JSON.stringify(commands);
   const saved=await call('commands_save',{commands:JSON.parse(snapshot),revision:r.revision,confirm:true});
   commandSync.revision=saved.revision;commandSync.dirty=JSON.stringify(commands)!==snapshot;saveCommandSync();
  }else if(r.revision!==commandSync.revision){commands=r.commands;commandSelected.clear();commandSync.revision=r.revision;cacheCommands();saveCommandSync();if(page==='commands')drawCommands();}
 }finally{commandSyncBusy=false;}
}
window.addEventListener('focus',()=>refreshCommandSync().catch(()=>{}));
window.addEventListener('online',()=>refreshCommandSync().catch(()=>{}));
setInterval(()=>{if(!document.hidden&&!$('terminalView').hidden)refreshCommandSync().catch(()=>{});},15000);
let commandGroups=[];try{const saved=JSON.parse(localStorage.getItem('ipsync.commandGroups')||'[]');if(Array.isArray(saved))commandGroups=saved.filter(g=>typeof g==='string'&&g).slice(0,200);}catch(_){}function allCommandGroups(){return [...new Set([...commandGroups,...commands.map(c=>c.group).filter(Boolean)])].sort();}function saveCommandGroups(){try{localStorage.setItem('ipsync.commandGroups',JSON.stringify(commandGroups));}catch(_){}storeCommands();}const commandPage=uiPageState('terminal.commands'),commandSelected=new Set();let commandGroup='',commandSearch='';const commandSort=uiTableSortState('terminal.commands',['name','command','group']);

// Split only independent, complete physical lines. Preserve shell operators within a line.
// Refuse ambiguous multiline scripts rather than silently changing their behavior.
function splitQuickCommands(source){
 const lines=String(source).replace(/\r\n?/g,'\n').split('\n').map(v=>v.trim()).filter(v=>v&&!v.startsWith('#'));
 if(lines.length<2)throw Error('至少输入两行独立命令，每行一条');
 if(lines.length>100)throw Error('一次最多拆分 100 条命令');
 for(const line of lines){
  let quote='',escape=false,plain='';
  for(let i=0;i<line.length;i++){const ch=line[i];if(escape){escape=false;continue;}if(ch==='\\'&&quote!=="'"){escape=true;continue;}if(quote){if(ch===quote)quote='';continue;}if(ch==='"'||ch==="'"){quote=ch;continue;}if(ch==='#'&&(i===0||/\s/.test(line[i-1])))break;plain+=ch;}
  if(quote||escape||/[|&]\s*$/.test(plain)||/<<|[(){}]|`/.test(plain)||/(^|[;\s])(if|then|elif|else|fi|for|while|until|do|done|case|esac|function|select)(?=\s|;|$)/.test(plain)){
   throw Error('发现可能相互依赖的多行 Shell 结构，请保留为整段脚本，或手动整理成每行一条独立命令。');
  }
 }
 return lines.map(command=>({name:command.slice(0,200),command}));
}
function quickBatchDialog(entries,groupDefault='',onSaved=()=>{},network=false){
 const {d,body,footer}=editorModal(network?'网络命令库':'批量添加命令',network?'搜索 TLDR 开源命令示例，确认后添加到快速命令':'检查识别结果，修改名称或内容后一次保存',false,'quickBatchDialog');
 const group=el('select'),newGroup=el('input'),newRow=el('label',undefined,'field'),groupField=el('label',undefined,'field'),list=el('div',undefined,'quickBatchList'),status=el('p','','muted'),error=el('p','','errorText'),toolbar=el('div',undefined,'quickBatchTools');
 for(const g of ['',...allCommandGroups()]){const o=el('option',g||'未分组');o.value=g;group.append(o);}const addGroup=el('option','＋ 新建分组');addGroup.value='__new_group__';group.append(addGroup);group.value=groupDefault?(allCommandGroups().includes(groupDefault)?groupDefault:'__new_group__'):'';if(group.value==='__new_group__')newGroup.value=groupDefault;newGroup.maxLength=100;newGroup.placeholder='输入新分组名称';newRow.append(el('span','新分组名称'),newGroup);groupField.append(el('span','添加至分组'),group);error.hidden=true;
 let records=[],loading=false;
 const selected=()=>records.filter(r=>r.checked);
 const targetGroup=()=>group.value==='__new_group__'?newGroup.value.trim():group.value;
 function update(){newRow.hidden=group.value!=='__new_group__';const chosen=selected();status.textContent='已选 '+chosen.length+' / '+records.length+' 条命令';save.disabled=loading||!chosen.length||chosen.some(r=>!r.name.trim()||!r.command.trim())||(!newRow.hidden&&!targetGroup());}
 function setEntries(items,checked){records=items.map(v=>({name:String(v.name||'').slice(0,200),command:String(v.command||''),checked}));draw();}
 function draw(){list.replaceChildren();for(const r of records){const card=el('div',undefined,'quickBatchItem'),check=el('input'),name=el('input'),cmd=el('textarea'),label=el('label',undefined,'quickBatchName');check.type='checkbox';check.checked=r.checked;check.setAttribute('aria-label','选择命令');name.value=r.name;name.maxLength=200;name.placeholder='命令名称';name.setAttribute('aria-label','命令名称');cmd.value=r.command;cmd.rows=2;cmd.spellcheck=false;cmd.setAttribute('aria-label','命令内容');check.addEventListener('change',()=>{r.checked=check.checked;update();});name.addEventListener('input',()=>{r.name=name.value;update();});cmd.addEventListener('input',()=>{r.command=cmd.value;update();});label.append(check,name);card.append(label,cmd);list.append(card);}if(!records.length)list.append(el('p',network?'输入命令名称，例如 docker、git、systemctl。':'暂无可添加命令','muted quickBatchEmpty'));update();}
 const save=button('添加所选命令',()=>{if(save.disabled)return;const g=targetGroup();if(g&&!allCommandGroups().includes(g)&&allCommandGroups().length>=200){error.textContent='最多200个分组';error.hidden=false;return;}let count=0,duplicates=0;const keys=new Set(commands.map(c=>JSON.stringify([c.group||'',c.command.trim()])));for(const r of selected()){const key=JSON.stringify([g,r.command.trim()]);if(keys.has(key)){duplicates++;continue;}keys.add(key);commands.push({name:r.name.trim(),command:r.command,group:g});count++;}if(count&&g&&!commandGroups.includes(g))commandGroups.push(g);if(count)saveCommandGroups();d.close();onSaved();drawCommands();notice('已添加 '+count+' 条命令'+(duplicates?'，跳过 '+duplicates+' 条重复命令':''));},'primary');
 toolbar.append(button('全选',()=>{for(const r of records)r.checked=true;draw();}),button('取消全选',()=>{for(const r of records)r.checked=false;draw();}),status);
 group.addEventListener('change',update);newGroup.addEventListener('input',update);
 if(network){
  const library=networkCommandSearch(d,{onResults:items=>setEntries(items,false),onLoading:busy=>{loading=busy;update();},onError:msg=>{error.textContent=msg;error.hidden=!msg;}});
  body.append(library.panel,el('p','网络示例仅供参考；请核对参数、替换示例值，确认命令作用后再执行。添加不会执行命令。','muted'));library.query.focus();
 }
 body.append(groupField,newRow,toolbar,list,error);footer.append(save);setEntries(entries,!network);
}

function drawCommands(){const m=$('termAux');m.replaceChildren();const bar=el('div',undefined,'termHostToolbar'),groups=el('select'),search=el('input');search.type='search';search.placeholder='搜索命令';search.value=commandSearch;function groupOptions(){groups.replaceChildren();for(const g of ['',...allCommandGroups()]){const o=el('option',g||'全部分组');o.value=g;groups.append(o);}if(commandGroup&&!allCommandGroups().includes(commandGroup))commandGroup='';groups.value=commandGroup;}groupOptions();groups.addEventListener('change',()=>{commandGroup=groups.value;commandPage.page=1;drawCommands();});search.addEventListener('change',()=>{commandSearch=search.value;commandPage.page=1;drawCommands();});function edit(c){
 const {d,body,footer}=editorModal(c?'编辑快速命令':'创建快速命令','一次填写名称、命令和分组',false,'quickCommandEditDialog');
 const name=el('input'),command=el('textarea'),group=el('select'),newGroup=el('input'),error=el('p','','errorText');name.value=c?.name||'';name.placeholder='例如：查看服务状态';name.maxLength=200;command.value=c?.command||'';command.rows=7;command.placeholder='输入命令，支持多行脚本';command.spellcheck=false;newGroup.placeholder='输入新分组名称';newGroup.maxLength=100;
 function field(label,input){const w=el('label',undefined,'field');w.append(el('span',label),input);return w;}
 for(const g of ['',...allCommandGroups()]){const o=el('option',g||'未分组');o.value=g;group.append(o);}const create=el('option','＋ 新建分组');create.value='__new_group__';group.append(create);group.value=c?.group||commandGroup||'';if(![...group.options].some(o=>o.value===group.value))group.value='';
 const newRow=field('新分组名称',newGroup);newRow.hidden=true;error.hidden=true;
 function check(){newRow.hidden=group.value!=='__new_group__';const valid=!!name.value.trim()&&!!command.value.trim()&&(newRow.hidden||!!newGroup.value.trim());save.disabled=!valid;return valid;}
 const save=button('保存',()=>{if(!check())return;const g=group.value==='__new_group__'?newGroup.value.trim():group.value;if(g&&!allCommandGroups().includes(g)&&allCommandGroups().length>=200){error.textContent='最多200个分组';error.hidden=false;return;}const data={name:name.value.trim(),command:command.value,group:g,notes:notes.value.trim(),tags:tags.value.trim(),host:hostScope.value,host_group:hostGroup.value,favorite:favorite.checked};if(c)Object.assign(c,data);else commands.push(data);if(g&&!commandGroups.includes(g))commandGroups.push(g);saveCommandGroups();d.close();drawCommands();notice(c?'命令已更新':'命令已创建');},'primary');
 for(const input of [name,command,group,newGroup])input.addEventListener('input',check);group.addEventListener('change',check);
 const commandField=field('命令内容',command),notes=el('input'),tags=el('input'),hostScope=el('select'),hostGroup=el('select'),favorite=el('input');notes.value=c?.notes||'';notes.maxLength=1000;tags.value=c?.tags||'';tags.maxLength=500;favorite.type='checkbox';favorite.checked=!!c?.favorite;for(const [v,n] of [['','全部主机'],...hosts.map(x=>[x.id,x.label])]){const o=el('option',n);o.value=v;hostScope.append(o);}hostScope.value=c?.host||'';for(const g of ['',...new Set(hosts.map(x=>x.group).filter(Boolean))]){const o=el('option',g||'全部主机分组');o.value=g;hostGroup.append(o);}hostGroup.value=c?.host_group||'';
 if(!c){const tools=el('div',undefined,'quickCommandTools'),getGroup=()=>group.value==='__new_group__'?newGroup.value.trim():group.value;tools.append(button('一键拆分',()=>{try{const entries=splitQuickCommands(command.value);error.hidden=true;quickBatchDialog(entries,getGroup(),()=>d.close());}catch(e){error.textContent=e.message;error.hidden=false;}}),button('网络命令库',()=>quickBatchDialog([],getGroup(),()=>d.close(),true)));commandField.append(tools,el('small','多条独立命令每行一条，可一键拆分；多行脚本也可按原样保存。','muted'));}
 body.append(field('名称',name),commandField,field('分组',group),newRow,field('备注',notes),field('标签',tags),field('专属主机',hostScope),field('主机分组限制',hostGroup),field('收藏',favorite),el('p','使用 {{参数名}}（英文标识符）创建参数化模板；通过快速命令下拉框填写。','muted'),error);footer.append(save);check();name.focus();
}const deleteSelected=button('删除',async()=>{if(!commandSelected.size)return;if(await uiConfirm('删除选中的 '+commandSelected.size+' 条命令？')){commands=commands.filter(c=>!commandSelected.has(c));commandSelected.clear();storeCommands();drawCommands();}},'danger');deleteSelected.disabled=!commandSelected.size;bar.append(button('＋ 创建命令',()=>edit(null),'primary'),button('服务端命令库',sharedCommands),button('网络命令库',()=>quickBatchDialog([],commandGroup,()=>{},true)),button('分组',()=>groupManager('管理命令分组',{groups:allCommandGroups,count:g=>commands.filter(c=>(c.group||'')===g).length,selected:()=>commandSelected.size,change:async(action,name,previous)=>{const current=new Set(allCommandGroups());if(action==='create')current.add(name);else if(action==='rename'){current.delete(previous);current.add(name);for(const c of commands)if(c.group===previous)c.group=name;}else if(action==='delete'){current.delete(name);for(const c of commands)if(c.group===name)c.group='';}if(current.size>200)throw Error('最多200个分组');commandGroups=[...current];saveCommandGroups();drawCommands();},assign:async group=>{for(const c of commandSelected)c.group=group;saveCommandGroups();drawCommands();}})),deleteSelected,button('导入',()=>{const input=el('input');input.type='file';input.accept='.json,application/json';input.onchange=async()=>{try{const file=input.files[0];if(!file)return;if(file.size>2*1024*1024)throw Error('导入文件过大');const data=JSON.parse(await file.text());if(!Array.isArray(data)||data.length>5000||data.some(c=>typeof c.name!=='string'||typeof c.command!=='string'))throw Error('命令格式无效');commands.push(...data.map(c=>({name:c.name,command:c.command,group:typeof c.group==='string'?c.group:''})));storeCommands();drawCommands();}catch(e){fail(e);}};input.click();}),button('导出',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(commands,null,2)],{type:'application/json'})),a=el('a');a.href=url;a.download='ipsync-commands.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}));const filters=el('div',undefined,'managementFilters');filters.append(groups,search);bar.append(filters);m.append(bar);const rows=commands.filter(c=>(!commandGroup||c.group===commandGroup)&&[c.name,c.command,c.group,c.tags,c.notes].some(v=>String(v||'').toLowerCase().includes(commandSearch.toLowerCase()))),visible=pageSlice(uiSortedRows(rows,commandSort,(c,k)=>k==='group'?(c.group||'未分组'):c[k]),commandPage),wrap=el('div',undefined,'termHostTableWrap'),table=el('table',undefined,'termHostTable commandManagementTable'),thead=el('thead'),head=el('tr'),body=el('tbody'),all=el('input');all.type='checkbox';all.disabled=!visible.length;all.checked=!!visible.length&&visible.every(c=>commandSelected.has(c));all.indeterminate=visible.some(c=>commandSelected.has(c))&&!all.checked;all.onchange=()=>{for(const c of visible)if(all.checked)commandSelected.add(c);else commandSelected.delete(c);drawCommands();};const th=el('th');th.append(all);head.append(th);for(const [label,k] of [['名称','name'],['命令','command'],['分组','group']])head.append(uiSortHeader(label,k,commandSort,drawCommands,commandPage));head.append(el('th','操作'));thead.append(head);const columns=el('colgroup');for(const cls of ['commandSelectCol','commandNameCol','commandTextCol','commandGroupCol','commandActionCol'])columns.append(el('col',undefined,cls));table.append(columns,thead);if(!visible.length){const empty=el('tr'),cell=el('td','暂无数据','commandEmptyCell');cell.colSpan=5;empty.append(cell);body.append(empty);}for(const c of visible){const row=el('tr'),td=el('td'),check=el('input');check.type='checkbox';check.checked=commandSelected.has(c);check.onchange=()=>{if(check.checked)commandSelected.add(c);else commandSelected.delete(c);deleteSelected.disabled=!commandSelected.size;all.checked=!!visible.length&&visible.every(item=>commandSelected.has(item));all.indeterminate=visible.some(item=>commandSelected.has(item))&&!all.checked;};td.append(check);row.append(td);for(const value of [(c.favorite?'★ ':'')+c.name,c.command,c.group||'未分组']){const cell=el('td',value);cell.title=String(value??'');row.append(cell);}const act=el('td'),acts=el('div',undefined,'actions');acts.append(button('编辑',()=>edit(c)),button(c.favorite?'取消收藏':'收藏',()=>{c.favorite=!c.favorite;storeCommands();drawCommands();}));act.append(acts);row.append(act);body.append(row);}table.append(body);wrap.append(table);m.append(wrap,listPager(rows.length,commandPage,drawCommands));bindTableFit(table,commandPage.size);}
function drawSettings(){const m=$('termAux');m.replaceChildren();const original={...prefs},draft={...prefs},form=el('div',undefined,'terminalSettingsForm'),preview=el('div',undefined,'terminalSettingsPreview'),line1=el('div','Last login: Sat Nov 28 16:22:31 2026'),line2=el('div','root@server:~# ls '),cursor=el('span',undefined,'terminalPreviewCursor');line2.append(cursor);preview.append(line1,el('div','root@server:~# pwd'),el('div','/root'),line2);const controls=new Map(),rows=new Map();function commit(report=false){if(draft.autoConnect&&!draft.defaultHost){if(report)notice('请选择默认连接主机',true);return false;}if(Object.keys(draft).some(k=>draft[k]!==prefs[k])){Object.assign(prefs,draft);savePrefs();applyPrefs();updateShortcut();}if(report)notice('终端配置已保存');return true;}function row(label,input){const r=el('label',undefined,'terminalSettingRow');r.append(el('span',label),input);form.append(r);rows.set(label,r);if(input.type==='checkbox')r.classList.add('terminalSwitchRow');}function update(){const pair=draft.theme==='custom'?[draft.background,draft.foreground]:(terminalThemes[draft.theme]||terminalThemes[draft.light?'white':'black']);Object.assign(preview.style,{background:pair[0],color:pair[1],fontSize:draft.fontSize+'px',fontFamily:draft.fontFamily+', monospace',lineHeight:String(draft.lineHeight),letterSpacing:draft.letterSpacing+'px'});cursor.style.background=draft.cursorColor||pair[1];cursor.dataset.shape=draft.cursorStyle;cursor.classList.toggle('steady',!draft.cursorBlink);}function number(key,label,min,max,step=1){const input=el('input');input.type='number';input.min=min;input.max=max;input.step=step;input.value=Number(Number(draft[key]).toFixed(2));input.oninput=()=>{const v=Number(input.value);if(input.value&&Number.isFinite(v)&&v>=min&&v<=max){draft[key]=v;update();}};input.onchange=()=>{if(!input.value||!Number.isFinite(Number(input.value))||Number(input.value)<min||Number(input.value)>max){input.value=draft[key];return;}commit();};input.addEventListener('blur',()=>{if(input.value&&Number.isFinite(Number(input.value))&&Number(input.value)>=min&&Number(input.value)<=max)commit();});controls.set(key,input);row(label,input);const stepper=el('div',undefined,'terminalStepper');const stepBy=direction=>{const v=Math.max(min,Math.min(max,Number((Number(draft[key])+direction*step).toFixed(2))));input.value=v;input.dispatchEvent(new Event('input'));commit();};input.before(stepper);stepper.append(button('−',()=>stepBy(-1)),input,button('＋',()=>stepBy(1)));}function select(key,label,items){const input=el('select');for(const [v,n] of items){const o=el('option',n);o.value=v;input.append(o);}input.value=draft[key];input.onchange=()=>{draft[key]=input.value;update();commit();};controls.set(key,input);row(label,input);return input;}function toggle(key,label){const input=el('input');input.type='checkbox';input.checked=!!draft[key];input.onchange=()=>{draft[key]=input.checked;update();commit(key==='autoConnect'&&input.checked);};controls.set(key,input);row(label,input);}number('lineHeight','字体行高',1,2,.1);number('letterSpacing','字体间距',-1,5,.1);number('fontSize','字体大小',10,24);const fontChoices=[["Consolas, Menlo, Monaco, monospace","默认（系统等宽字体）"],["Consolas","Consolas"],["Menlo","Menlo"],["Monaco","Monaco"],["Cascadia Mono","Cascadia Mono"],["JetBrains Mono","JetBrains Mono"],["Fira Code","Fira Code"],["Courier New","Courier New"],["Liberation Mono","Liberation Mono"],["DejaVu Sans Mono","DejaVu Sans Mono"],["monospace","monospace"]];if(!fontChoices.some(([v])=>v===draft.fontFamily))draft.fontFamily=fontChoices[0][0];select('fontFamily','字体集',fontChoices);draft.theme=draft.theme||(draft.light?'white':'black');const palette=select('theme','配色方案',[['black','经典黑色'],['white','经典白色'],['tango','Tango'],['solarized','Solarized Dark'],['dracula','Dracula'],['nord','Nord'],['monokai','Monokai'],['custom','自定义']]);const pair=terminalThemes[draft.theme]||[draft.background||'#000000',draft.foreground||'#ffffff'];draft.background=pair[0];draft.foreground=pair[1];draft.cursorColor=draft.cursorColor||pair[1];for(const [key,label] of [['background','背景色'],['foreground','前景色']]){const input=el('input');input.type='color';input.value=draft[key];input.oninput=()=>{draft[key]=input.value;draft.theme='custom';palette.value='custom';update();};input.onchange=()=>commit();input.addEventListener('blur',()=>commit());controls.set(key,input);row(label,input);}const cursorColor=el('input');cursorColor.type='color';cursorColor.value=draft.cursorColor;cursorColor.oninput=()=>{draft.cursorColor=cursorColor.value;update();};cursorColor.onchange=()=>commit();cursorColor.addEventListener('blur',()=>commit());controls.set('cursorColor',cursorColor);row('光标颜色',cursorColor);palette.onchange=()=>{draft.theme=palette.value;const p=terminalThemes[draft.theme];if(p){draft.background=p[0];draft.foreground=p[1];controls.get('background').value=p[0];controls.get('foreground').value=p[1];draft.cursorColor=p[1];cursorColor.value=p[1];}update();commit();};form.append(preview);toggle('cursorBlink','光标闪烁');select('cursorStyle','光标样式',[['block','块状'],['underline','下划线'],['bar','条形']]);number('scrollback','滚动行数',100,50000,100);number('scrollSensitivity','滚动速度',1,20);number('ratio','终端宽度 %',30,80);toggle('autoConnect','默认连接');const hostSelect=select('defaultHost','连接信息',[['','请选择已验证 SSH 主机'],...hosts.filter(h=>h.host_trusted).map(h=>[h.id,h.label+' · '+h.host+':'+h.port])]);toggle('shortcut','终端快捷入口');function refreshControls(){for(const [key,input] of controls){if(input.type==='checkbox')input.checked=!!draft[key];else input.value=input.type==='number'?Number(Number(draft[key]).toFixed(2)):draft[key]??'';if(key==='fontFamily'&&!input.value){draft[key]=fontChoices[0][0];input.value=draft[key];}}update();}const actions=el('div',undefined,'actions terminalSettingsActions');actions.append(button('恢复默认',()=>{Object.assign(draft,{fontSize:14,lineHeight:1.2,letterSpacing:0,fontFamily:'Consolas, Menlo, Monaco, monospace',theme:'black',background:'#000000',foreground:'#ffffff',cursorColor:'#ffffff',cursorBlink:true,cursorStyle:'block',scrollback:10000,scrollSensitivity:6,ratio:65,autoConnect:false,defaultHost:'',shortcut:false});refreshControls();commit();}),button('重置',()=>{Object.assign(draft,original);draft.theme=original.theme||(original.light?'white':'black');const p=terminalThemes[draft.theme]||[original.background||'#000000',original.foreground||'#ffffff'];draft.background=p[0];draft.foreground=p[1];draft.cursorColor=original.cursorColor||p[1];refreshControls();commit();}),button('保存',()=>commit(true),'primary'));const layout=el('div',undefined,'terminalSettingsLayout settingsStudio'),appearance=el('div',undefined,'terminalSettingsStack studioAppearance'),interaction=el('div',undefined,'terminalSettingsStack studioInteraction');function card(title,labels,stack,extra=''){const section=el('section',undefined,'terminalSettingsCard '+extra),head=el('header'),grid=el('div',undefined,'terminalSettingsGrid');head.append(el('h3',title));section.append(head,grid);for(const label of labels)grid.append(rows.get(label));stack.append(section);return section;}const previewCard=card('实时预览',[],layout,'studioPreview');const previewShell=el('div',undefined,'terminalPreviewShell'),previewBar=el('div',undefined,'terminalPreviewBar');previewBar.append(el('span','● ● ●'),el('span','SSH'));previewShell.append(previewBar,preview);previewCard.append(previewShell);card('字体与排版',['字体集','字体大小','字体行高','字体间距'],appearance,'studioFont');card('主题与配色',['配色方案','背景色','前景色','光标颜色'],appearance,'studioColor');card('光标与滚动',['光标样式','光标闪烁','滚动行数','滚动速度'],interaction,'studioCursor');const connection=card('连接与布局',['默认连接','连接信息','终端宽度 %','终端快捷入口'],interaction,'studioConnection');layout.append(appearance,interaction);m.append(layout,actions);appearance.append(button('自定义 ANSI 16 色',ansiDialog));interaction.append(button('自定义快捷键栏',keyConfigDialog),button('命令历史设置',()=>historyDialog(sessions.get(active))));update();connection.append(button('配置 Bash 目录报告',async()=>{const s=sessions.get(active);if(!s?.connected){notice('请先连接服务器');return;}const ok=await uiConfirm('请确认当前 Bash 处于空闲命令提示符。此操作仅为当前会话启用目录报告。',{title:'目录报告',confirmText:'启用'});if(ok){s.followEnabled=true;updateFollowButton();tab('main');await send(s,"if [ -n \"$BASH_VERSION\" ]; then __ipsync_cwd(){ printf '\\033]7;file://localhost%s\\007' \"$PWD\"; }; case \";${PROMPT_COMMAND[*]};\" in *\";__ipsync_cwd;\"*) ;; *) PROMPT_COMMAND+=(__ipsync_cwd);; esac; fi\r");}})); }
async function drawHosts(){await loadServers();await loadHosts();}
let terminalPageRestored=false;function tab(name){layoutPreviewCaptureCurrent();terminalPageRestored=true;if(!['main','hosts','commands','settings'].includes(name))name='main';page=name;uiRemember('terminal.page',name);$('termAux').classList.toggle('terminalCommandsPage',name==='commands');for(const [k,id] of [['main','termMainTab'],['hosts','termHostsTab'],['commands','termCommandsTab'],['settings','termSettingsTab']])$(id).classList.toggle('active',name===k);$('termMain').hidden=name!=='main';$('termAux').hidden=name==='main'||name==='hosts';$('serverPanel').hidden=name!=='hosts';spacingRefresh();if(name==='hosts')drawHosts().catch(fail);if(name==='commands')drawCommands();if(name==='settings')drawSettings();if(name==='main')requestAnimationFrame(fit);}
for(const [id,k] of [['termMainTab','main'],['termHostsTab','hosts'],['termCommandsTab','commands'],['termSettingsTab','settings']])on(id,()=>tab(k));
on('termSyncCwd',()=>{const s=sessions.get(active);if(!s?.connected)return;s.followEnabled=!s.followEnabled;s.lastFollow=null;s.nextFollow=0;updateFollowButton();if(s.followEnabled){readPromptDirectory(s);followDirectory(s);}});on('termRecover',async()=>{await loadHosts();const {d,body,footer}=editorModal('后台会话管理','仅显示当前登录的 SSH 会话；关闭普通 SSH 会话可能终止远端进程，Tmux 会话仍可在远端保留。');async function refresh(){const r=await call('list');body.replaceChildren();for(const x of r.sessions){const host=hosts.find(h=>h.id===x.profile_id),live=[...sessions.values()].find(s=>s.id===x.id);const row=el('div',undefined,'fmShareRow'),info=el('div');info.append(el('strong',live?terminalName(live):host?.label||x.profile_id),el('small',(x.ended?'已结束':live?'当前窗口':'后台运行')+(x.tmux?' · Tmux '+x.tmux:'')+' · 已运行 '+Math.floor(x.age||0)+' 秒 · 最后活动 '+Math.floor(x.inactive||0)+' 秒前','muted'));row.append(info);if(!x.ended&&!live&&host?.host_trusted)row.append(button('恢复',async()=>{d.close();await connect(x);}));row.append(button('关闭',async()=>{if(!await uiConfirm('关闭此 SSH 会话？',{title:'关闭会话',confirmText:'关闭',tone:'warning'}))return;if(live)await close(live.key);else await call('close',{id:x.id});await refresh();}));body.append(row);}if(!body.children.length)body.append(el('p','暂无会话','muted'));}footer.append(button('刷新',refresh),button('关闭',()=>d.close()));await refresh();});on('termSessionTools',()=>terminalTools(sessions.get(active)));on('termConnectionOptions',connectionOptionsDialog);on('termConnect',async()=>{await loadHosts();const {d,body,footer}=editorModal('连接服务器','选择已验证的 SSH 主机',false,'termConnectDialog');for(const h of hosts){const b=button(h.label+' · '+h.host+':'+h.port,()=>{d.close();$('termHost').value=h.id;return connect();});b.disabled=!h.host_trusted;body.append(b);}if(!hosts.length)body.append(el('p','请先在主机管理添加服务器','muted'));footer.append(button('Tmux 持久会话',()=>{d.close();return tmuxDialog();}));});on('termActionsToggle',()=>{const panel=$('termActions'),b=$('termActionsToggle');if(page!=='main')tab('main');panel.hidden=!panel.hidden;uiRemember('terminal.actions',!panel.hidden);b.setAttribute('aria-expanded',String(!panel.hidden));b.classList.toggle('active',!panel.hidden);b.textContent='终端功能 '+(panel.hidden?'▾':'▴');fit();});on('termColumns',()=>{const s=sessions.get(active);if(!s)return;const enabled=s.controller.toggleColumns();$('termColumns').setAttribute('aria-pressed',String(enabled));if(enabled){$('termSplit').classList.toggle('termFilesHidden',false);uiRemember('terminal.filesHidden.'+(false?'mobile':'desktop'),false);}fit();});on('termFilesToggle',()=>{const hidden=$('termSplit').classList.toggle('termFilesHidden');uiRemember('terminal.filesHidden.'+(false?'mobile':'desktop'),hidden);requestAnimationFrame(fit);});on('termFull',()=>document.fullscreenElement?document.exitFullscreen():$('terminalView').requestFullscreen());
function connectionOptionsDialog(){
 const previous=terminalSettings(),{d,body,footer,meta}=tuDialog('连接设置','管理会话数量、后台保留时间及新连接的通信方式。','connection',sessions.size+' 个当前窗口');
 const session=tuCard('会话管理'),grid=el('div',undefined,'tuTwoCols'),limit=el('input'),idle=el('input');limit.type=idle.type='number';
 Object.assign(limit,{min:'1',max:'12',step:'1',value:String(previous.limit)});Object.assign(idle,{min:'90',max:'3600',step:'1',value:String(previous.idle)});
 const l=tuField('同时连接上限',limit),i=tuField('后台保留时间（秒）',idle),hint=el('small','','muted');l.append(el('small','每个登录 1–12；服务端总上限 16。','muted'));i.append(hint);grid.append(l,i);session.append(grid);
 const presets=tuActions(...[90,300,600,900,1800,3600].map(n=>button(n===90?'90 秒':(n/60)+' 分钟',()=>{idle.value=String(n);update();})));presets.classList.add('tuPresets');session.append(presets);
 const transport=tuCard('通信方式','设置在新建连接或重新连接时使用。'),routes=el('div',undefined,'tuRouteChoices');let value=previous.transport==='http'?'http':'auto';
 for(const [id,title,desc] of [['auto','智能连接（推荐）','优先 WebSocket；不可用时自动切换 HTTP 轮询。'],['http','HTTP 兼容模式','使用智能轮询，适合不支持 WebSocket 的代理环境。']]){const row=el('label',undefined,'tuRoute'),r=el('input'),text=el('span');r.type='radio';r.name='tuTransport';r.value=id;r.checked=id===value;r.onchange=()=>{value=id;update();};text.append(el('strong',title),el('small',desc,'muted'));row.append(r,text);routes.append(row);}transport.append(routes);body.append(session,transport);
 const note=el('small','不会关闭现有终端或重新发送命令。','muted tuNote');body.append(note);
 function update(){const n=Number(idle.value);hint.textContent=Number.isFinite(n)&&n>=90&&n<=3600?'约 '+Math.floor(n/60)+' 分 '+(n%60)+' 秒':'允许 90–3600 秒';for(const row of routes.children)row.classList.toggle('active',row.querySelector('input').checked);}
 idle.oninput=update;const restore=button('恢复默认',()=>{limit.value='8';idle.value='600';value='auto';routes.querySelector('input[value="auto"]').checked=true;update();});
 footer.append(restore,button('保存',()=>{const n=Number(idle.value),max=Number(limit.value);if(!Number.isInteger(n)||n<90||n>3600){idle.reportValidity();return;}if(!Number.isInteger(max)||max<1||max>12){limit.reportValidity();return;}localStorage.setItem('ipsync.terminalConnection',JSON.stringify({idle:n,transport:value,limit:max}));d.close();notice('连接设置已保存');},'primary'));update();
}
function fillTemplate(c){
 const value=c.command,names=[...new Set([...value.matchAll(/\{\{([a-zA-Z_][a-zA-Z0-9_]{0,39})\}\}/g)].map(x=>x[1]))];
 function fill(text){$('termCommand').value=text;c.uses=(c.uses||0)+1;c.last_used=Date.now();storeCommands();}
 if(!names.length){fill(value);return;}
 const {d,body,footer}=editorModal('命令模板参数','参数作为 POSIX Shell 单词引用。仅用于独立、未加引号的占位符；填入后请核对，不会自动执行。'),inputs=new Map();
 if(names.length>20)throw Error('参数过多');
 for(const name of names){const input=el('input');input.placeholder=name;inputs.set(name,input);body.append(el('p',name),input);}
 footer.append(button('填入终端',()=>{
  const values=Object.fromEntries([...inputs].map(([name,input])=>[name,input.value]));if(Object.values(values).some(x=>/[\x00-\x1f\x7f]/.test(x)||x.length>4096))throw Error('参数包含控制字符或过长');
  // Deliberately do not attempt to validate arbitrary shell grammar. Require
  // a whitespace-delimited placeholder and leave final review to the user.
  for(const m of value.matchAll(/\{\{([a-zA-Z_][a-zA-Z0-9_]{0,39})\}\}/g)){if((m.index&& !/\s/.test(value[m.index-1]))||(m.index+m[0].length<value.length&&!/\s/.test(value[m.index+m[0].length])))throw Error('占位符须为独立 Shell 单词');}
  const quote=x=>"'"+x.replace(/'/g,"'\"'\"'")+"'";
  fill(value.replace(/\{\{([a-zA-Z_][a-zA-Z0-9_]{0,39})\}\}/g,(_,name)=>quote(values[name])));d.close();
 },'primary'));
}
$('termQuick').addEventListener('change',()=>{const v=$('termQuick').value;if(v!==''&&commands[Number(v)])fillTemplate(commands[Number(v)]);});
async function execute(){const command=$('termCommand').value;if(!command.trim())return;if(/\{\{[a-zA-Z_][a-zA-Z0-9_]*\}\}/.test(command))throw Error('请先填写命令模板参数');const targets=$('termBatch').checked?[...sessions.values()].filter(s=>s.connected):[sessions.get(active)].filter(s=>s?.connected);if(!targets.length)return;if(targets.length>1&&!(await uiConfirm('向 '+targets.length+' 个终端发送命令？',{title:'批量输入',confirmText:'发送',tone:'warning'})))return;for(const s of targets)if(s.connected&&!s.recovering)rememberCommand(s,command);await Promise.all(targets.map(s=>send(s,command+'\r')));refreshHistorySuggestions();}
async function batchDialog(initialKind=null,initialHost=null){
 await loadHosts();
 const {d,body,footer,meta}=tuDialog('批量运维','先选主机，再设置任务；所有执行均需核对目标及命令。','batch','已选 0 台');
 const selected=new Set(initialHost&&hosts.some(x=>x.id===initialHost&&x.host_trusted)?[initialHost]:[]),form=el('section',undefined,'tuTabPanel'),history=el('section',undefined,'tuTabPanel'),layout=el('div',undefined,'tuBatchLayout');
 let view='create',busy=false,loading=false,running=false,timer=0,jobs=[];
 const hostCard=tuCard('01  选择主机','最多 16 台已验证主机'),group=tuSelect([['','全部分组'],...[...new Set(hosts.map(x=>x.group||'').filter(Boolean))].map(x=>[x,x])],'');
 group.setAttribute('aria-label','主机分组筛选');const search=el('input');search.type='search';search.placeholder='搜索主机名称 / 地址';search.setAttribute('aria-label','搜索批量主机');
 const list=el('div',undefined,'tuHostList'),hostCount=el('small','','muted'),selectGroup=button('选择筛选结果',()=>{for(const x of filtered().filter(x=>x.host_trusted)){if(selected.size>=16)break;selected.add(x.id);}drawHosts();}),clearHosts=button('取消全部',()=>{selected.clear();drawHosts();});
 hostCard.append(el('div',undefined,'tuHostFilters'),tuActions(selectGroup,clearHosts),hostCount,list);hostCard.querySelector('.tuHostFilters').append(group,search);
 function filtered(){const q=search.value.trim().toLowerCase();return hosts.filter(x=>(!group.value||x.group===group.value)&&[x.label,x.host,x.group].some(v=>String(v||'').toLowerCase().includes(q)));}
 function drawHosts(){
  list.replaceChildren();for(const x of filtered()){
   const row=el('label',undefined,'tuHostRow'),c=el('input'),text=el('span',undefined,'tuRowInfo');c.type='checkbox';c.checked=selected.has(x.id);c.disabled=!x.host_trusted||(!c.checked&&selected.size>=16);c.setAttribute('aria-label','选择主机 '+x.label);
   c.onchange=()=>{if(c.checked&&selected.size<16)selected.add(x.id);else selected.delete(x.id);drawHosts();};
   text.append(el('strong',x.label),el('small',(x.host||'')+(x.port?':'+x.port:'')+(x.group?' · '+x.group:'')+(!x.host_trusted?' · 未验证指纹':''),'muted'));row.classList.toggle('active',c.checked);row.append(c,text);list.append(row);
  }
  if(!list.children.length)list.append(tuEmpty('没有匹配主机',hosts.length?'调整分组或搜索词。':'请在主机管理添加 SSH 连接并验证指纹。'));
  hostCount.textContent='已选 '+selected.size+' / 16 台'+(selected.size>=16?' · 已达上限':'');meta.textContent='已选 '+selected.size+' 台';clearHosts.disabled=!selected.size;selectGroup.disabled=selected.size>=16||!filtered().some(x=>x.host_trusted&&!selected.has(x.id));updateSubmit();
 }
 group.onchange=search.oninput=drawHosts;
 const task=tuCard('02  配置任务'),kind=tuSelect([['command','命令 / 脚本'],['inspect','只读巡检']],initialKind?'inspect':'command'),command=el('textarea'),inspect=tuSelect([['system','系统资源快照'],['processes','进程'],['services','系统服务'],['docker','Docker 容器'],['ports','监听端口'],['logs','系统日志'],['network','网络连接']],initialKind||'system');
 command.placeholder='输入完整命令或脚本';command.rows=5;command.spellcheck=false;const commandField=tuField('执行命令',command),inspectField=tuField('巡检项目',inspect);
 const workers=tuSelect([['1','串行 · 1 台'],['2','并行 · 2 台'],['3','并行 · 3 台'],['4','并行 · 4 台']],'1'),timeout=el('input');timeout.type='number';timeout.min='5';timeout.max='600';timeout.step='1';timeout.value='60';const params=el('div',undefined,'tuTwoCols');params.append(tuField('并行度',workers),tuField('超时（秒）',timeout));
 const inspectNote=el('p','只读巡检固定串行，单台超时 30 秒。','muted tuNote');
 task.append(tuField('任务类型',kind),commandField,inspectField,params,inspectNote);
 const plan=tuCard('03  执行时机'),timeMode=tuSelect([['now','立即执行'],['later','计划执行']],'now'),schedule=el('input');schedule.type='datetime-local';
 function localDate(t){const date=new Date(t-dateOffset(t));return date.toISOString().slice(0,16);}function dateOffset(t){return new Date(t).getTimezoneOffset()*60000;}
 schedule.min=localDate(Date.now());schedule.max=localDate(Date.now()+86400000);
 const scheduleField=tuField('执行时间（未来 24 小时内）',schedule),persistent=tuSwitch('允许后台持久任务','退出登录或服务重启后可执行尚未启动的任务；不会重放已经启动的命令。',false);
 plan.append(tuField('执行方式',timeMode),scheduleField,persistent.w);
 const right=el('div',undefined,'tuCard tuBatchRight');task.classList.add('tuBatchTask');plan.classList.add('tuBatchPlan');hostCard.classList.add('tuBatchHosts');right.append(task,plan);layout.append(hostCard,right);const formStatus=el('p','','tuStatus muted');formStatus.setAttribute('role','status');form.append(layout,formStatus);
 const recordHeader=el('div',undefined,'tuResultNav'),recordCount=el('small','尚未读取记录','muted'),stateFilter=tuSelect([['','全部状态'],['active','进行中'],['success','全部成功'],['other','其他结果']],'');stateFilter.setAttribute('aria-label','执行状态筛选');recordHeader.append(recordCount,stateFilter);
 const records=el('div',undefined,'tuList tuJobList');history.append(recordHeader,records);
 const submitBtn=button('提交执行',submit,'primary'),refreshBtn=button('刷新记录',()=>refresh(), 'secondary'),closeBtn=button('关闭',()=>d.close());
 footer.append(refreshBtn,closeBtn,submitBtn);
 function updateSubmit(){
  const readonly=kind.value==='inspect',planned=timeMode.value==='later';commandField.hidden=readonly;inspectField.hidden=!readonly;params.hidden=readonly;inspectNote.hidden=!readonly;scheduleField.hidden=!planned;
  submitBtn.textContent=planned?'提交计划':readonly?'开始巡检':'提交执行';
  submitBtn.disabled=busy||!selected.size||(!readonly&&!command.value.trim())||(planned&&!schedule.value);
 }
 function changeView(key){
  view=key;submitBtn.hidden=key!=='create';refreshBtn.hidden=key!=='history';if(key==='history')void refresh();
 }
 const tabs=tuTabs([['create','新建任务',form],['history','执行记录',history]],'create',changeView);body.append(tabs.nav,form,history);
 kind.onchange=timeMode.onchange=command.oninput=schedule.oninput=updateSubmit;
 const stateLabel={queued:'等待执行',running:'执行中',success:'全部成功',finished:'执行结束',interrupted:'已中断',cancelled:'已取消',error:'失败',failed:'失败',timeout:'超时',unknown:'结果未知'};
 function badge(state){const n=el('span',stateLabel[state]||state||'未知','tuBadge');n.dataset.state=state==='success'?'ok':['queued','running'].includes(state)?'active':['finished','muted'].includes(state)?'muted':'warning';return n;}
 function counts(job){return [job.targets.filter(t=>t.state==='success').length,job.targets.filter(t=>['running','queued'].includes(t.state)).length,job.targets.length];}
 async function submit(){
  if(busy)return;const ids=[...selected],readonly=kind.value==='inspect',cmd=command.value,description=readonly?inspect.selectedOptions[0]?.textContent:cmd,planned=timeMode.value==='later',runAt=planned?new Date(schedule.value).getTime()/1000:null,seconds=Number(timeout.value);
  if(!ids.length||ids.length>16||!description?.trim())return;
  if(!readonly&&(!Number.isInteger(seconds)||seconds<5||seconds>600)){timeout.reportValidity();return;}
  if(planned&&(!Number.isFinite(runAt)||runAt<Date.now()/1000||runAt>Date.now()/1000+86400)){formStatus.textContent='请选择未来 24 小时内的时间。';formStatus.classList.add('errorText');return;}
  const keep=persistent.i.checked,payload={hosts:ids,workers:readonly?1:Number(workers.value),timeout:readonly?30:seconds,...(planned?{run_at:runAt}:{}),persistent:keep,persistent_confirm:keep,confirm:true,...(readonly?{kind:inspect.value}:{command:cmd})};
  busy=true;updateSubmit();formStatus.textContent='';formStatus.classList.remove('errorText');
  try{
   if(!await uiConfirm('向以下主机执行：'+hosts.filter(x=>ids.includes(x.id)).map(x=>x.label).join('、')+'\n'+description.slice(0,2000)+(planned?'\n计划执行时间：'+schedule.value:'')+(keep?'\n退出登录或重启后仍允许未启动任务执行；已启动任务不会自动重放。':''),{title:readonly?'确认只读巡检':'确认批量执行',confirmText:'执行',tone:'warning'}))return;
   if(!d.open)return;
   await call(readonly?'inspect_create':'batch_create',payload);notice('任务已提交');tabs.select('history');
  }catch(e){formStatus.textContent=e.message||'提交失败，未自动重试';formStatus.classList.add('errorText');}
  finally{busy=false;updateSubmit();}
 }
 function renderJobs(){
  records.replaceChildren();const filter=stateFilter.value,n=jobs.filter(x=>!filter||filter==='active'&&['queued','running'].includes(x.state)||filter==='success'&&x.state==='success'||filter==='other'&&!['queued','running','success'].includes(x.state));
  recordCount.textContent='显示 '+n.length+' / '+jobs.length+' 条';
  for(const j of n){const row=el('article',undefined,'tuJobRow'),head=el('div',undefined,'tuJobHead'),title=el('div',undefined,'tuRowInfo'),code=el('code',j.command.slice(0,150),'tuCode'),[success,pending,total]=counts(j);
   title.append(code,el('small',tuDate((j.run_at||j.created||0)*1000)+(j.persistent?' · 持久任务':''),'muted'));head.append(title,badge(j.state));row.append(head);
   const bar=el('progress');bar.max=Math.max(1,total);bar.value=total-pending;bar.setAttribute('aria-label','已处理主机数量');row.append(bar);
   const details=el('div',undefined,'tuJobMeta');details.append(el('span','成功 '+success+'/'+total+' 台'),el('span','待处理 '+pending+' 台'));
   const actions=tuActions(button('详情',()=>openResult(j)));if(['queued','running'].includes(j.state))actions.append(button('取消',async()=>{if(!await uiConfirm('取消此任务？已启动的远程进程不保证立即停止。',{title:'取消批量任务',confirmText:'取消任务',tone:'warning'}))return;await call('batch_cancel',{id:j.id});await refresh();},'danger'));details.append(actions);row.append(details);records.append(row);
  }
  if(!n.length)records.append(tuEmpty(jobs.length?'没有匹配记录':'暂无执行记录',jobs.length?'切换状态筛选。':'提交批量任务或只读巡检后，在这里查看进度及结果。',jobs.length?null:button('新建任务',()=>tabs.select('create'),'primary')));
 }
 stateFilter.onchange=renderJobs;
 async function refresh(){if(loading||!d.open)return;loading=true;refreshBtn.disabled=true;try{const r=await call('batch_list');if(!d.open)return;jobs=r.jobs||[];running=jobs.some(j=>['queued','running'].includes(j.state));renderJobs();}catch(e){if(d.open){if(jobs.length){recordCount.textContent='刷新失败 · 保留上次记录';}else records.replaceChildren(tuEmpty('读取记录失败',e.message,button('重试',refresh)));}}finally{loading=false;refreshBtn.disabled=false;}}
 async function openResult(j){
  const data=await call('batch_detail',{id:j.id}),{d:dd,body:bb,footer:ff}=tuDialog('执行结果',j.command.slice(0,120),'result',stateLabel[data.state]||data.state);
  for(const t of data.targets){const card=tuCard(t.label),head=el('div',undefined,'tuResultNav');head.append(badge(t.state),el('small','退出码 '+(t.exit_code??'未知'),'muted'));card.append(head);
   for(const [label,value] of [['标准输出',t.stdout],['错误输出',t.stderr]])if(value){const section=el('details',undefined,'tuOutput');section.open=label==='标准输出'||t.state!=='success';section.append(el('summary',label),el('pre',value));card.append(section);}
   if(t.message)card.append(el('small',t.message,'muted'));if(['finished','interrupted'].includes(data.state)&&t.state!=='success')card.append(button('单独重试',async()=>{if(!await uiConfirm('上次命令可能已经执行，确认重新执行 '+t.label+'？',{title:'重试',confirmText:'执行',tone:'warning'}))return;await call('batch_retry',{id:j.id,host:t.profile_id,confirm:true});dd.close();await refresh();}));bb.append(card);
  }ff.append(button('关闭',()=>dd.close(),'primary'));
 }
 drawHosts();timer=setInterval(()=>{if(view==='history'&&running&&!document.hidden)void refresh();},3000);d.addEventListener('close',()=>clearInterval(timer),{once:true});
}
async function sharedCommands(){
 let [remote,versionData]=await Promise.all([call('commands_get'),call('commands_versions')]);
 const {d,body,footer,meta}=tuDialog('共享命令库','管理本地与服务器命令；按方向同步，不会自动执行命令。','shared',commandSync.enabled?'自动同步已开启':'自动同步已关闭');
 const syncPanel=el('section',undefined,'tuTabPanel'),builtinPanel=el('section',undefined,'tuTabPanel'),versionPanel=el('section',undefined,'tuTabPanel'),tabs=tuTabs([['sync','同步管理',syncPanel],['builtin','内置命令',builtinPanel],['versions','版本历史',versionPanel]],'sync');body.append(tabs.nav,syncPanel,builtinPanel,versionPanel);
 let busy=false;const localCount=el('strong','0'),serverCount=el('strong','0'),relation=el('p','','tuStatus muted'),summary=el('div',undefined,'tuSyncSummary');
 function metric(title,value,description){const card=el('section',undefined,'tuMetric');card.append(el('small',title,'muted'),value,el('small',description,'muted'));return card;}
 summary.append(metric('本地命令',localCount,'当前浏览器'),el('span','⇄','tuSyncArrow'),metric('服务端命令',serverCount,'跨客户端共享'));
 const auto=tuSwitch('自动同步','命令库一致时才能开启；遇到版本冲突保留本地修改。',commandSync.enabled),autoCard=tuCard('同步状态');autoCard.append(auto.w,relation);
 const operations=el('div',undefined,'tuTwoCols tuSyncOperations'),pullCard=tuCard('从服务器获取','替换本地命令库，不影响服务器。'),pushCard=tuCard('上传到服务器','使用当前本地命令生成服务器新版本。');
 const pull=button('服务器 → 本地',()=>replaceLocal(),'secondary'),push=button('本地 → 服务器',()=>upload(),'primary');
 pullCard.append(pull);pushCard.append(push);operations.append(pullCard,pushCard);
 const compare=el('details',undefined,'tuCompare'),compareSearch=el('input'),compareGrid=el('div',undefined,'tuTwoCols');compareSearch.type='search';compareSearch.placeholder='搜索两端命令';compareSearch.setAttribute('aria-label','核对两端命令');
 compare.append(el('summary','核对两端命令内容'),compareSearch,compareGrid);syncPanel.append(summary,compare,autoCard,operations,el('p','不要将密码、私钥或令牌保存在命令库中。','muted tuNote'));
 function drawCompare(){
  compareGrid.replaceChildren();const q=compareSearch.value.trim().toLowerCase(),key=c=>[c.name,c.command,c.group||''].join('\0');
  for(const [title,items,other] of [['本地',commands,remote.commands],['服务端',remote.commands,commands]]){
   const all=new Set(other.map(key)),rows=items.filter(c=>[c.name,c.command,c.group].some(v=>String(v||'').toLowerCase().includes(q))),col=tuCard(title+' · '+rows.length+' 条'),list=el('div',undefined,'tuCompareList');
   for(const c of rows.slice(0,60)){const row=el('div',undefined,'tuCompareRow'),head=el('div',undefined,'tuResultNav');head.append(el('strong',c.name),el('small',all.has(key(c))?'两端均有':'此端独有','muted'));row.append(head,el('code',c.command,'tuCode'));list.append(row);}
   if(!rows.length)list.append(el('small','暂无匹配命令','muted'));if(rows.length>60)list.append(el('small','另有 '+(rows.length-60)+' 条，请搜索定位','muted'));col.append(list);compareGrid.append(col);
  }
 }
 compareSearch.oninput=drawCompare;compare.addEventListener('toggle',()=>{if(compare.open)drawCompare();});
 const builtinSearch=el('input');builtinSearch.type='search';builtinSearch.placeholder='搜索名称、分组或命令';builtinSearch.setAttribute('aria-label','搜索内置命令');
 const builtList=el('div',undefined,'tuList tuBuiltinList'),chosen=new Set(),builtCount=el('small','','muted'),addBuilt=button('加入所选命令',addBuiltins,'primary'),selectBuilt=button('选择全部可添加',()=>{for(const [i,c] of builtinRows())if(!exists(c))chosen.add(i);drawBuiltins();}),clearBuilt=button('取消选择',()=>{chosen.clear();drawBuiltins();});
 builtinPanel.append(builtinSearch,tuActions(builtCount,selectBuilt,clearBuilt,addBuilt),builtList);
 const versionList=el('div',undefined,'tuList tuVersionList');versionPanel.append(el('p','服务器每次保存会保留上一版本，最多 20 份。载入历史只替换本地，自动同步会暂停。','muted tuNote'),versionList);
 const refreshBtn=button('刷新',refresh);footer.append(refreshBtn,button('关闭',()=>d.close(),'primary'));
 function same(){return JSON.stringify(commands)===JSON.stringify(remote.commands);}
 function exists(c){return commands.some(x=>x.name===c.name&&x.command===c.command);}
 function builtinRows(){const query=builtinSearch.value.trim().toLowerCase();return (remote.builtins||[]).map((c,i)=>[i,c]).filter(([,c])=>[c.name,c.group,c.command].some(v=>String(v||'').toLowerCase().includes(query)));}
 function update(){
  localCount.textContent=commands.length;serverCount.textContent=(remote.commands||[]).length;auto.i.checked=!!commandSync.enabled;auto.i.disabled=busy;
  meta.textContent=commandSync.enabled?'自动同步已开启':'自动同步已关闭';meta.dataset.state=commandSync.enabled?'ok':'muted';
  relation.textContent=same()?'两端命令库一致。':commandSync.dirty?'本地存在修改，请先核对同步方向。':'两端命令库不同，请选择正确的同步方向。';
  relation.classList.toggle('tuWarning',!same());pull.disabled=push.disabled=refreshBtn.disabled=busy;if(compare.open)drawCompare();
 }
 function drawBuiltins(){
  builtList.replaceChildren();for(const [i,c] of builtinRows()){const added=exists(c),row=el('label',undefined,'tuListRow tuBuiltinRow'),check=el('input'),info=el('div',undefined,'tuRowInfo');check.type='checkbox';check.checked=!added&&chosen.has(i);check.disabled=added||busy;check.onchange=()=>{if(check.checked)chosen.add(i);else chosen.delete(i);drawBuiltins();};info.append(el('strong',c.name),el('code',c.command,'tuCode'),el('small',c.group||'未分组','muted'));row.append(check,info,el('span',added?'已添加':'可添加','tuBadge'));builtList.append(row);}
  if(!builtList.children.length)builtList.append(tuEmpty('暂无匹配的内置命令'));const n=[...chosen].filter(i=>remote.builtins[i]&&!exists(remote.builtins[i])).length;builtCount.textContent='已选 '+n+' 条';addBuilt.disabled=busy||!n;clearBuilt.disabled=busy||!chosen.size;selectBuilt.disabled=busy||!builtinRows().some(([i,c])=>!chosen.has(i)&&!exists(c));
 }
 builtinSearch.oninput=drawBuiltins;
 function drawVersions(){
  versionList.replaceChildren();for(const [i,x] of (versionData.versions||[]).entries()){const row=el('article',undefined,'tuListRow'),info=el('div',undefined,'tuRowInfo');info.append(el('strong',tuDate(x.time*1000)),el('small',i===0?'最近一次历史版本':'历史版本 '+(i+1),'muted'));const load=button('载入本地',()=>restore(x));load.disabled=busy;row.append(info,load);versionList.append(row);}if(!versionList.children.length)versionList.append(tuEmpty('暂无版本历史','第一次上传之后，后续保存会保留之前的版本。'));
 }
 async function refresh(){if(busy)return;busy=true;update();try{[remote,versionData]=await Promise.all([call('commands_get'),call('commands_versions')]);if(d.open){chosen.clear();drawBuiltins();drawVersions();}}finally{busy=false;update();if(d.open){drawBuiltins();drawVersions();}}}
 async function lock(fn){
  if(busy||commandSyncBusy){notice('命令同步正在进行，请稍后再试',true);return;}
  busy=true;commandSyncBusy=true;update();drawBuiltins();drawVersions();
  try{await fn();}finally{commandSyncBusy=false;busy=false;if(d.open){update();drawBuiltins();drawVersions();}}
 }
 function adopt(items,revision,{pause=false}={}){
  commands=items;commandSelected.clear();if(pause){commandSync.enabled=false;clearTimeout(commandSyncTimer);}
  commandSync.revision=revision;commandSync.dirty=pause;saveCommandSync();cacheCommands();if(page==='commands')drawCommands();
 }
 async function replaceLocal(){
  const expected=remote.revision;
  if(!await uiConfirm('将服务器的 '+remote.commands.length+' 条命令替换本地 '+commands.length+' 条命令？本地独有命令将被移除。',{title:'从服务器获取',confirmText:'替换本地',tone:'warning'}))return;
  await lock(async()=>{const latest=await call('commands_get');if(latest.revision!==expected){remote=latest;throw Error('服务器命令库已变化，请重新核对后再执行');}remote=latest;adopt(latest.commands,latest.revision);notice('已更新本地命令库');});
 }
 async function upload(){
  const expected=remote.revision,snapshot=JSON.stringify(commands);
  if(!await uiConfirm('将本地 '+commands.length+' 条命令保存为服务器新版本？原服务器版本进入历史记录。',{title:'上传本地命令',confirmText:'上传',tone:'warning'}))return;
  await lock(async()=>{if(JSON.stringify(commands)!==snapshot)throw Error('本地命令已变化，请重新确认');const saved=await call('commands_save',{commands:JSON.parse(snapshot),revision:expected,confirm:true});remote={...remote,...saved};adopt(saved.commands,saved.revision);notice('服务端命令已保存');try{versionData=await call('commands_versions');}catch(_){notice('命令已保存，历史列表暂未刷新',true);}});
 }
 async function restore(x){
  if(!await uiConfirm('将此历史版本载入本地并替换当前命令库？自动同步将暂停，不会覆盖服务器。',{title:'载入历史版本',confirmText:'载入本地',tone:'warning'}))return;
  await lock(async()=>{const data=await call('commands_version',{revision:x.revision});adopt(data.commands,remote.revision,{pause:true});notice('历史版本已载入本地，自动同步已暂停');});
 }
 async function addBuiltins(){
  const additions=[...chosen].map(i=>remote.builtins[i]).filter(c=>c&&!exists(c));if(!additions.length)return;if(commands.length+additions.length>5000)throw Error('本地命令库最多 5000 条');
  for(const c of additions)commands.push({...c});chosen.clear();storeCommands();if(page==='commands')drawCommands();update();drawBuiltins();notice('已加入 '+additions.length+' 条命令');
 }
 auto.i.onchange=async()=>{
  const enable=auto.i.checked;auto.i.checked=!!commandSync.enabled;
  if(!enable){commandSync.enabled=false;clearTimeout(commandSyncTimer);saveCommandSync();update();notice('自动同步已关闭');return;}
  try{await lock(async()=>{const latest=await call('commands_get');remote=latest;if(!same()){notice('请先核对并选择同步方向，确保两端一致。',true);return;}
   if(!await uiConfirm('启用自动同步后，本地命令修改将保存到服务器，其他浏览器可同步；请勿保存敏感信息。',{title:'启用自动同步',confirmText:'启用'}))return;
   commandSync={enabled:true,revision:latest.revision,dirty:false};saveCommandSync();notice('自动同步已开启');});}catch(e){fail(e);update();}
 };
 update();drawBuiltins();drawVersions();
}
// Direct, read-only inspection of the dashboard's captured SSH session.
async function overviewInspect(s,kind,label){
 if(!s?.connected)throw Error('SSH 已断开，请重新连接');
 const {d,body,footer}=editorModal(label,s.host.label+' · 只读巡检',false,'terminalTextDialog overviewInspectDialog');
 d.setAttribute('aria-label',label+' · '+s.host.label);d.dataset.inspectKind=kind;
 const header=el('div',undefined,'oiHeader'),identity=el('div',undefined,'oiIdentity'),title=el('h3',label),state=el('span','正在读取…','rmStatus');
 identity.append(title,el('small',s.host.label+' · 只读巡检','muted'));state.setAttribute('role','status');
 const search=el('input');search.type='search';search.placeholder='搜索当前结果…';search.setAttribute('aria-label','搜索巡检结果');search.autocomplete='off';
 const toolbar=el('div',undefined,'oiToolbar'),count=el('span','等待数据','muted oiCount'),view=el('section',undefined,'oiView'),content=el('div',undefined,'oiContent');
 const output=el('pre',undefined,'overviewInspectOutput'),error=el('pre',undefined,'overviewInspectError');
 const empty=el('div','正在读取服务器数据…','oiEmpty');output.hidden=true;error.hidden=true;
 let controller=null,last=null,raw=false,model=null;
 const rawButton=button('原始输出',()=>{raw=!raw;rawButton.textContent=raw?'表格视图':'原始输出';draw();},'secondary');
 const refreshButton=button('刷新',refresh,'secondary');rawButton.disabled=true;search.disabled=true;
 header.append(identity,state,refreshButton);toolbar.append(search,count,rawButton);
 view.append(content,output);body.append(header,toolbar,error,view);content.append(empty);
 function draw(){
  if(!last)return;
  const q=search.value.trim().toLocaleLowerCase(),filter=x=>x.toLocaleLowerCase().includes(q);
  content.replaceChildren();output.hidden=!raw&&!!model;content.hidden=raw||!model;
  output.textContent=(raw?last.stdout:!model?last.stdout.split(/\r?\n/).filter(filter).join('\n'):'')||(last.exit_code===0?'没有返回记录':'没有标准输出');
  if(raw){count.textContent='原始输出'+(last.truncated?' · 已截断':'');return;}
  if(!model){count.textContent='文本视图';return;}
  let visible=0,total=0;
  for(const section of model){
   total+=section.rows.length;
   const rows=section.rows.filter(row=>filter(row.join(' ')));visible+=rows.length;
   const panel=el('section',undefined,'oiSection');
   if(section.title)panel.append(el('h4',section.title,'oiSectionTitle'));
   if(!rows.length){panel.append(el('div',q?'没有匹配记录':'没有返回记录','oiEmpty'));content.append(panel);continue;}
   const table=el('table',undefined,'oiTable'),thead=el('thead'),tr=el('tr'),tbody=el('tbody');
   for(const name of section.columns){const th=el('th',name);th.scope='col';tr.append(th);}thead.append(tr);
   for(const row of rows){const r=el('tr');row.forEach((value,index)=>{const td=el('td');td.title=value;const tone=section.status===index?overviewTone(kind,value):'';if(tone){const badge=el('span',value,'oiBadge');badge.dataset.tone=tone;td.append(badge);}else td.textContent=value||'—';r.append(td);});tbody.append(r);}
   table.append(thead,tbody);panel.append(table);content.append(panel);
  }
  count.textContent=(q?visible+' / ':'')+total+' 条记录'+(last.truncated?' · 已截断':'');
 }
 search.addEventListener('input',draw);
 async function refresh(){
  if(controller||!d.open)return;
  if(!s.connected){state.dataset.state='error';state.textContent='SSH 已断开'+(last?' · 保留上次结果':'');return;}
  controller=new AbortController();const current=controller,timer=setTimeout(()=>current.abort(),25000);
  refreshButton.disabled=true;state.dataset.state='';state.textContent='正在读取…';
  try{
   const r=await call('overview_inspect',{id:s.id,kind},current.signal);
   if(!d.open||controller!==current)return;
   if(r.kind!==kind||!Number.isInteger(r.exit_code)||typeof r.stdout!=='string')throw Error('巡检响应无效，请检查后端版本');
   const ok=r.exit_code===0;
   state.dataset.state=ok?'live':'error';state.textContent=(ok?'读取成功':'读取失败 · 退出码 '+(r.exit_code<0?'未知':r.exit_code))+' · '+new Date().toLocaleTimeString()+(r.truncated?' · 已截断':'');
   last=r;model=ok?overviewRows(kind,r.stdout):null;raw=false;rawButton.textContent='原始输出';rawButton.disabled=!model;search.disabled=false;
   error.textContent=r.stderr||(!ok?'请检查服务器命令是否可用及当前账号权限。':'');error.hidden=!error.textContent;
   draw();
  }catch(e){if(d.open){state.dataset.state='error';state.textContent='读取失败 · '+(e.name==='AbortError'?'请求超时':e.message)+(last?' · 保留上次结果':'');if(!last){content.replaceChildren(el('div','未获得服务器数据，请刷新重试。','oiEmpty'));}}}
  finally{clearTimeout(timer);if(controller===current){controller=null;refreshButton.disabled=false;}}
 }
 footer.append(el('span','当前主机 · 只读结果','muted'),button('关闭',()=>d.close(),'primary'));
 d.addEventListener('close',()=>controller?.abort(),{once:true});await refresh();
}
function overviewTone(kind,value){
 const v=value.toLowerCase();
 if(kind==='docker'){if(/^up\b/.test(v))return 'good';if(/^(exited|dead)\b/.test(v))return 'bad';if(/^(restarting|paused|created)\b/.test(v))return 'warn';}
 if(kind==='services'){if(v==='active'||v==='+')return 'good';if(v==='failed')return 'bad';if(v==='inactive'||v==='-'||v==='activating'||v==='deactivating'||v==='?')return 'warn';}
 if(kind==='ports'&&/^(listen|unconn)$/.test(v))return 'good';
 if(kind==='network'&&/^(estab|established|up)$/.test(v))return 'good';
 return '';
}
// Preserve the original output on unknown formats. Never infer a row from
// incomplete columns; a raw view remains available for every parsed result.
function overviewRows(kind,raw){
 const lines=raw.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 const section=(columns,rows,status=-1,title='')=>({columns,rows,status,title});
 if(!lines.length)return [section(['记录'],[])];
 if(kind==='docker'){
  try{const rows=lines.map(line=>{const x=JSON.parse(line);if(!x||typeof x.ID!=='string'||typeof x.Names!=='string'||typeof x.Status!=='string'||typeof x.Image!=='string')throw Error('unknown docker format');return [x.Names,x.Image,x.Status,String(x.Ports||''),x.ID,String(x.CreatedAt||'')];});return [section(['容器名称','镜像','运行状态','端口映射','容器 ID','创建时间'],rows,2)];}catch(_){return null;}
 }
 if(kind==='processes'){
  if(!/^PID\s+PPID\s+USER\s+%CPU\s+%MEM\s+STAT\s+COMMAND$/i.test(lines[0]))return null;
  const rows=[];for(const line of lines.slice(1)){const m=line.match(/^(\d+)\s+(\d+)\s+(\S+)\s+([\d.]+)\s+([\d.]+)\s+(\S+)\s+(.+)$/);if(!m)return null;rows.push([m[7],m[1],m[2],m[3],m[4],m[5],m[6]]);}return [section(['进程','PID','父 PID','用户','CPU %','内存 %','状态'],rows)];
 }
 if(kind==='services'){
  if(lines.every(line=>/^\[\s*[+?\-]\s*\]\s+.+$/.test(line))){return [section(['服务','状态'],lines.map(line=>{const m=line.match(/^\[\s*([+?\-])\s*\]\s+(.+)$/);return [m[2],m[1]];}),1)];}
  if(!/^UNIT\s+LOAD\s+ACTIVE\s+SUB\s+DESCRIPTION$/i.test(lines[0]))return null;
  const rows=[];for(const line of lines.slice(1)){const m=line.match(/^(\S+\.service)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(.*))?$/);if(m){rows.push(m.slice(1).map(x=>x||''));continue;}if(/^\d+ loaded units listed\.$/.test(line)||/^(LOAD|ACTIVE|SUB)\s*=/.test(line)||/^To show all installed unit files/.test(line))continue;return null;}
  return [section(['服务名称','加载','运行状态','子状态','描述'],rows,2)];
 }
 if(kind==='ports'){
  if(/^Netid\s+State\s+Recv-Q\s+Send-Q\s+Local Address:Port\s+Peer Address:Port/i.test(lines[0])){
   const rows=[];for(const line of lines.slice(1)){const m=line.match(/^(\S+)\s+(\S+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(\S+)(?:\s+(.*))?$/);if(!m)return null;rows.push([m[1],m[2],m[5],m[6],m[7]||'',m[3],m[4]]);}return [section(['协议','状态','本地地址','远端地址','进程','接收队列','发送队列'],rows,1)];
  }
  const h=lines.findIndex(line=>/^Proto\s+Recv-Q\s+Send-Q\s+Local Address\s+Foreign Address/.test(line));if(h<0)return null;
  const rows=[];for(const line of lines.slice(h+1)){const m=line.match(/^(\S+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s*(.*)$/);if(!m)return null;const rest=m[6].trim().split(/\s+/);rows.push([m[1],rest.length>1?rest.shift():'',m[4],m[5],rest.join(' '),m[2],m[3]]);}return [section(['协议','状态','本地地址','远端地址','进程','接收队列','发送队列'],rows,1)];
 }
 if(kind==='logs')return [section(['序号','日志内容'],lines.map((line,index)=>[String(index+1),line]))];
 if(kind==='network'){
  const groups=[],labels={'@@ADDRESS':'网络接口','@@ROUTE':'路由表','@@SOCKET':'网络连接'};let group=null;
  for(const line of lines){if(labels[line]){group=section(['记录'],[],-1,labels[line]);groups.push(group);}else if(group)group.rows.push([line]);else return null;}
  return groups.length===3?groups:null;
 }
 return null;
}
// Resource dashboard uses measured samples only; gaps never become synthetic zeroes.
function resourceSample(x,previous){
 const finite=Number.isFinite,percent=(a,b)=>finite(a)&&finite(b)&&b>0&&a>=0&&a<=b?100*a/b:null;
 let cpu=null,rx=null,tx=null;
 if(previous&&finite(x.time)&&x.time>previous.time&&x.time-previous.time<=20){
  const dt=x.time-previous.time,total=x.cpu_total-previous.cpu_total,idle=x.cpu_idle-previous.cpu_idle;
  if(finite(total)&&finite(idle)&&total>0&&idle>=0&&idle<=total)cpu=100*(1-idle/total);
  let down=0,up=0,matched=0;
  for(const [name,v] of Object.entries(x.network||{})){
   if(name==='lo'||!previous.network?.[name])continue;
   const a=v[0]-previous.network[name][0],b=v[1]-previous.network[name][1];
   if(finite(a)&&finite(b)&&a>=0&&b>=0){down+=a;up+=b;matched++;}
  }
  if(matched){rx=down/dt;tx=up/dt;}
 }
 return {time:x.time,cpu,rx,tx,mem:percent(x.memory_total-x.memory_available,x.memory_total)===null||!finite(x.memory_available)?null:percent(x.memory_total-x.memory_available,x.memory_total),swap:finite(x.swap_free)?percent(x.swap_total-x.swap_free,x.swap_total):null};
}
async function resourceMonitor(){
 const s=sessions.get(active);if(!s?.connected)throw Error('请先连接 SSH 主机');
 const {d,body,footer}=editorModal('资源监控','实时性能仪表盘 · 独立只读 SSH 通道',false,'resourceMonitorDialog');
 let previous=null,busy=false,timer,paused=false,history=[],serial=0,latest=null,generation=0;
 const finite=Number.isFinite,fmt=(n,digits=1)=>finite(n)?n.toFixed(digits):'—',pct=n=>finite(n)?fmt(n)+'%':'—';
 const size=n=>{if(!finite(n)||n<0)return '—';const units=['B','KiB','MiB','GiB','TiB'];let k=0;while(n>=1024&&k<4){n/=1024;k++;}return n.toFixed(k?1:0)+' '+units[k];};
 const rate=n=>finite(n)?size(n)+'/s':'—';
 const uptime=n=>finite(n)?Math.floor(n/86400)+'天 '+Math.floor(n%86400/3600)+'小时 '+Math.floor(n%3600/60)+'分':'—';
 const svg=(tag,attrs={})=>{const x=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,String(v));return x;};
 const glyphs={cpu:'M8 4v4m8-4v4M8 16v4m8-4v4M4 8h4m-4 8h4m8-8h4m-4 8h4M8 8h8v8H8z',memory:'M3 7h18v10H3zM7 10v4m4-4v4m4-4v4m4-4v4',disk:'M4 5h16l2 10H2zM2 15v4h20v-4M17 17h1',network:'M4 9l4-4 4 4M8 5v14M12 15l4 4 4-4M16 19V5',load:'M3 17l5-7 4 4 5-9 4 4',uptime:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18m0 4v5l3 2'};
 function icon(kind){const x=svg('svg',{viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.65,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'});x.append(svg('path',{d:glyphs[kind]}));return x;}
 const dash=el('div',undefined,'rmDashboard'),top=el('div',undefined,'rmTop'),identity=el('div'),status=el('span','正在连接采集…','rmStatus');
 status.setAttribute('role','status');identity.append(el('strong',s.host.label,'rmHost'));top.append(identity);
 const kpis=el('div',undefined,'rmKpis'),cards={};
 for(const [kind,name,ring] of [['cpu','CPU 使用率',true],['memory','内存使用率',true],['disk','磁盘容量',true],['network','网络实时速度',false],['load','系统负载',false],['uptime','运行时间',false]]){
  const card=el('section',undefined,'rmCard rmKpi');card.dataset.kind=kind;const copy=el('div'),title=el('div',undefined,'rmKpiName'),value=el('strong','—','rmKpiValue'),detail=el('div','等待采样','rmKpiDetail');title.append(icon(kind),el('span',name));copy.append(title,value,detail);card.append(copy);let arc;
  if(ring){const g=svg('svg',{viewBox:'0 0 60 60',class:'rmRing','aria-hidden':'true'});g.append(svg('circle',{cx:30,cy:30,r:24,class:'rmRingTrack'}));arc=svg('circle',{cx:30,cy:30,r:24,class:'rmRingValue','stroke-dasharray':'0 151'});g.append(arc);card.append(g);}
  cards[kind]={value,detail,arc};kpis.append(card);
 }
 function cardValue(key,value,detail,percent){const x=cards[key];x.value.textContent=value;x.detail.textContent=detail;if(x.arc)x.arc.setAttribute('stroke-dasharray',(finite(percent)?Math.max(0,Math.min(100,percent))*1.508:0)+' 151');}
 function section(title,subtitle){const card=el('section',undefined,'rmCard'),head=el('div',undefined,'rmCardHead'),label=el('div');label.append(el('h3',title),el('small',subtitle));head.append(label);card.append(head);return {card,head};}
 function chart(title,series,network=false){
  const {card,head}=section(title,'最近 5 分钟 · 实时采样'),legend=el('div',undefined,'rmLegend');
  for(const item of series){const l=el('span'),dot=el('i');dot.style.setProperty('--rm-series',item.color);l.append(dot,el('span',item.name));legend.append(l);}head.append(legend);
  const graph=svg('svg',{viewBox:'0 0 320 190',class:'rmChart',role:'img','aria-label':title});card.append(graph);
  const id='rm-'+Date.now()+'-'+(++serial);
  function draw(){
   graph.replaceChildren();const x0=57,x1=310,y0=12,y1=160;
   const values=history.flatMap(p=>series.map(a=>p[a.key]).filter(finite));
   const peak=values.length?Math.max(...values):0;
   const max=network?Math.max(1024,2**Math.ceil(Math.log2(Math.max(1,peak)))):100;
   for(let tick=0;tick<=4;tick++){
    const y=y1-(y1-y0)*tick/4,val=max*tick/4;graph.append(svg('line',{x1:x0,y1:y,x2:x1,y2:y,class:'rmGridLine'}));const txt=svg('text',{x:x0-8,y:y+3,'text-anchor':'end'});txt.textContent=network?size(val)+'/s':Math.round(val)+'%';graph.append(txt);
   }
   for(let k=0;k<=5;k++){const tx=x0+(x1-x0)*k/5,txt=svg('text',{x:tx,y:180,'text-anchor':k===0?'start':k===5?'end':'middle'});txt.textContent=k===5?'现在':(k-5)+' 分';graph.append(txt);}
   const last=history.at(-1)?.time;
   if(!values.length){const text=svg('text',{x:(x0+x1)/2,y:85,'text-anchor':'middle'});text.textContent='等待有效采样';graph.append(text);return;}
   const defs=svg('defs');graph.append(defs);
   for(const [index,item] of series.entries()){
    const gid=id+'-'+index,gradient=svg('linearGradient',{id:gid,x1:0,y1:0,x2:0,y2:1});gradient.append(svg('stop',{offset:'0%','stop-color':item.color,'stop-opacity':.24}),svg('stop',{offset:'100%','stop-color':item.color,'stop-opacity':.015}));defs.append(gradient);
    let segment=[],groups=[];
    for(const point of history){const value=point[item.key];if(!finite(value)||!finite(point.time)){if(segment.length)groups.push(segment);segment=[];continue;}if(segment.length&&point.time-segment.at(-1).time>20){groups.push(segment);segment=[];}
     segment.push({x:x0+(x1-x0)*Math.max(0,Math.min(1,1-(last-point.time)/300)),y:y1-(y1-y0)*Math.max(0,Math.min(1,value/max)),time:point.time});}
    if(segment.length)groups.push(segment);
    for(const points of groups){const line=points.map((p,i)=>(i?'L':'M')+p.x.toFixed(2)+' '+p.y.toFixed(2)).join(' ');if(points.length>1)graph.append(svg('path',{d:line+' L'+points.at(-1).x+' '+y1+' L'+points[0].x+' '+y1+' Z',fill:'url(#'+gid+')'}),svg('path',{d:line,fill:'none',stroke:item.color,'stroke-width':2.1,'stroke-linejoin':'round','stroke-linecap':'round','vector-effect':'non-scaling-stroke'}));const p=points.at(-1);graph.append(svg('circle',{cx:p.x,cy:p.y,r:3,fill:item.color}));}
   }
  }
  draw();return {card,draw};
 }
 const cpuChart=chart('CPU 使用率趋势',[{key:'cpu',name:'CPU',color:'var(--rm-cpu)'}]);
 const memChart=chart('内存与交换空间',[{key:'mem',name:'内存',color:'var(--rm-memory)'},{key:'swap',name:'Swap',color:'var(--rm-swap)'}]);
 const networkChart=chart('网络实时流量',[{key:'rx',name:'下载',color:'var(--rm-rx)'},{key:'tx',name:'上传',color:'var(--rm-tx)'}],true);
 const disks=section('磁盘使用情况','按挂载点展示'),diskList=el('div',undefined,'rmDiskList');diskList.append(el('p','等待采样','rmNotice'));disks.card.append(diskList);
 const system=section('系统信息','当前 SSH 主机'),sys=el('dl',undefined,'rmSystem'),sysValues={};
 for(const [key,label] of [['host','主机'],['system','操作系统'],['cpu','CPU 型号'],['uptime','运行时长'],['load','1 / 5 / 15 分钟负载'],['swap','交换空间']]){const row=el('div'),value=el('dd','—');row.append(el('dt',label),value);sys.append(row);sysValues[key]=value;}sysValues.host.textContent=s.host.label;system.card.append(sys);
 const process=section('活跃进程','CPU 使用率排序 · 最近一次快照'),tableWrap=el('div',undefined,'rmTableWrap'),table=el('table',undefined,'rmTable'),thead=el('thead'),tr=el('tr'),tbody=el('tbody');
 for(const title of ['进程','PID','CPU %','内存 %'])tr.append(el('th',title));thead.append(tr);table.append(thead,tbody);tableWrap.append(table);process.card.append(tableWrap);
 const quick=section('运维概览','当前主机 · 只读巡检'),tools=el('div',undefined,'rmQuick');
 for(const [label,kind,desc] of [['Docker 容器','docker','容器运行状态'],['监听端口','ports','TCP / UDP 监听'],['系统日志','logs','查看近期日志'],['系统服务','services','服务运行状态'],['进程查询','processes','完整进程列表'],['网络连接','network','连接状态']]){
  const b=button('',()=>overviewInspect(s,kind,label),'secondary rmQuickTile'),copy=el('span',undefined,'rmQuickCopy');copy.append(el('strong',label),el('small',desc));b.append(copy,el('span','›','rmQuickArrow'));tools.append(b);
 }
 quick.card.append(tools);
 const main=el('div',undefined,'rmMain');
 for(const [area,item] of [['cpu',cpuChart],['memory',memChart],['network',networkChart],['system',system],['disk',disks],['process',process],['quick',quick]]){item.card.dataset.area=area;main.append(item.card);}
 dash.append(top,kpis,main,el('p','图表仅记录本窗口打开后的真实采样，关闭后不保留历史。网络为非 lo 接口合计，桥接与虚拟接口可能重复统计。CPU 与网速至少需要两次采样。','rmNotice'));body.append(dash);
 function state(kind,message){status.dataset.state=kind;status.textContent=message;}
 function render(x,sample){
  cardValue('cpu',pct(sample.cpu),sample.cpu===null?'等待有效差值':'实时利用率',sample.cpu);
  cardValue('memory',pct(sample.mem),sample.mem===null?'内存数据不可用':size(x.memory_total-x.memory_available)+' / '+size(x.memory_total),sample.mem);
  const disk=(x.disks||[]).find(y=>y.mount==='/'),diskPct=disk&&finite(disk.total)&&finite(disk.used)&&disk.total>0&&disk.used>=0?100*disk.used/disk.total:null;
  cardValue('disk',pct(diskPct),disk?size(disk.used)+' / '+size(disk.total)+' · /':'根分区数据不可用',diskPct);
  cardValue('network','↓ '+rate(sample.rx),'↑ '+rate(sample.tx),null);
  cardValue('load',finite(x.load?.[0])?fmt(x.load[0],2):'—','5m '+fmt(x.load?.[1],2)+' · 15m '+fmt(x.load?.[2],2),null);
  cardValue('uptime',finite(x.uptime)?Math.floor(x.uptime/86400)+'天 '+Math.floor(x.uptime%86400/3600)+'时':'—',uptime(x.uptime),null);
  diskList.replaceChildren();for(const y of x.disks||[]){
   const p=finite(y.total)&&y.total>0&&finite(y.used)&&y.used>=0?100*y.used/y.total:null,block=el('div'),head=el('div',undefined,'rmDiskHead'),track=el('div',undefined,'rmTrack'),bar=el('div',undefined,'rmFill'),detail=el('div',undefined,'rmDiskDetail');
   head.append(el('strong',y.mount),el('span',pct(p),'rmDiskPercent'));bar.style.width=(finite(p)?Math.max(0,Math.min(100,p)):0)+'%';bar.dataset.level=p>=90?'bad':p>=75?'warn':'normal';track.append(bar);
   detail.append(el('span',size(y.used)+' / '+size(y.total)),el('span','可用 '+size(y.available)));block.title=y.filesystem||'';block.append(head,track,detail);diskList.append(block);
  }if(!diskList.children.length)diskList.append(el('p','未获得磁盘信息','rmNotice'));
  sysValues.system.textContent=x.system||'不可用';sysValues.cpu.textContent=x.cpu_model||'不可用';sysValues.uptime.textContent=uptime(x.uptime);sysValues.load.textContent=(x.load||[]).map(z=>fmt(z,2)).join(' / ')||'—';sysValues.swap.textContent=x.swap_total===0?'未配置 Swap':finite(x.swap_free)?size(x.swap_total-x.swap_free)+' / '+size(x.swap_total):'—';
  tbody.replaceChildren();for(const p of x.processes||[]){const row=el('tr');for(const value of [p.name,p.pid,fmt(p.cpu),fmt(p.memory)])row.append(el('td',String(value)));tbody.append(row);}if(!tbody.children.length){const row=el('tr'),td=el('td','未获得进程快照');td.colSpan=4;row.append(td);tbody.append(row);}
  for(const item of [cpuChart,memChart,networkChart])item.draw();
 }
 async function draw(force=false){
  if(busy||!d.open||paused&&!force)return;
  if(!s.connected){state('error','SSH 已断开 · 最后采样保留');return;}
  busy=true;const current=generation;try{
   const x=await call('metrics',{id:s.id});if(!d.open||current!==generation)return;
   if(!finite(x.time))throw Error('采样时间不可用');
   const sample=resourceSample(x,previous);previous=x;latest=new Date();
   history.push(sample);history=history.filter(p=>p.time>=x.time-300&&p.time<=x.time).slice(-61);
   render(x,sample);state(paused?'paused':'live',(paused?'已暂停 · ':'实时监控 · ')+latest.toLocaleTimeString());
  }catch(e){if(current===generation){previous=null;if(d.open)state('error','采集失败 · '+e.message+(latest?' · 保留 '+latest.toLocaleTimeString()+' 数据':''));}}finally{busy=false;}
 }
 const pause=button('暂停刷新',()=>{paused=!paused;generation++;pause.textContent=paused?'继续刷新':'暂停刷新';pause.setAttribute('aria-pressed',String(paused));previous=null;if(paused)state('paused','已暂停'+(latest?' · '+latest.toLocaleTimeString():''));else draw(true);},'secondary');pause.setAttribute('aria-pressed','false');
 const expand=button('最大化',()=>{const expanded=d.classList.toggle('rmExpanded');expand.textContent=expanded?'还原窗口':'最大化';},'secondary');
 const actions=el('div',undefined,'rmActions');actions.append(status,pause,button('刷新',()=>draw(true)),expand);top.append(actions);footer.append(el('span','5 秒刷新 · 5 分钟趋势','muted'),button('关闭',()=>d.close(),'primary'));
 timer=setInterval(()=>draw(),5000);d.addEventListener('close',()=>clearInterval(timer),{once:true});await draw();
}
on('termResourceMonitor',resourceMonitor);on('termBatchJobs',batchDialog);on('termSharedCommands',sharedCommands);on('termTransferCenter',fmTransferCenter);on('termRecycleCenter',fmRecycleCenter);
on('termSend',execute);$('termCommand').addEventListener('keydown',e=>{if(e.isComposing||e.keyCode===229)return;if(e.key==='Enter'){e.preventDefault();execute().catch(fail);}});
for(const [id,key] of [['termCtrlC','\x03'],['termEsc','\x1b'],['termTabKey','\t']])on(id,()=>send(sessions.get(active),key));
const divider=$('termDivider');divider.addEventListener('pointerdown',e=>{divider.setPointerCapture(e.pointerId);});divider.addEventListener('pointermove',e=>{if(!divider.hasPointerCapture(e.pointerId))return;const rect=$('termSplit').getBoundingClientRect();prefs.ratio=Math.max(30,Math.min(80,100*(e.clientX-rect.left)/rect.width));$('termSplit').style.setProperty('--term-ratio',prefs.ratio+'%');});for(const event of ['pointerup','pointercancel','lostpointercapture'])divider.addEventListener(event,savePrefs);
let autoAttempted=false;function updateShortcut(){let b=document.getElementById('terminalShortcut');if(!b){b=button('终端',()=>view('terminalView'),'terminalShortcut secondary');b.id='terminalShortcut';document.body.append(b);}b.hidden=!prefs.shortcut;}window.ipTerminal={switchState:()=>({sessions:sessions.size,busy:[...sessions.values()].some(s=>s.controller?.state?.busy)}),refreshHosts:loadHosts,hosts(){tab('hosts');},connectHost(id){tab('main');$('termHost').value=id;return connect();},show(){loadHosts().then(async()=>{if(!terminalPageRestored){tab(uiPreference('terminal.page','main'));}if(!autoAttempted){autoAttempted=true;await restoreSessions();if(prefs.autoConnect&&!sessions.size&&hosts.some(h=>h.id===prefs.defaultHost&&h.host_trusted)){$('termHost').value=prefs.defaultHost;await connect();}}await refreshCommandSync();}).catch(fail);requestAnimationFrame(()=>{fit();keyboardFit();});}};
const termMobile=matchMedia('(max-width:900px)');function commandInputHint(){const input=$('termCommand');input.placeholder=termMobile.matches?'输入命令':'输入命令（不会自动执行）';input.title='输入命令（不会自动执行）';input.setAttribute('aria-label','输入命令（不会自动执行）');}commandInputHint();termMobile.addEventListener('change',commandInputHint);function restoreTerminalLayout(){const mobile=termMobile.matches;$('termSplit').classList.toggle('termFilesHidden',uiPreference('terminal.filesHidden.'+(mobile?'mobile':'desktop'),mobile)===true);}restoreTerminalLayout();termMobile.addEventListener('change',restoreTerminalLayout);const restoredActions=uiPreference('terminal.actions',false)===true;$('termActions').hidden=!restoredActions;$('termActionsToggle').setAttribute('aria-expanded',String(restoredActions));$('termActionsToggle').classList.toggle('active',restoredActions);$('termActionsToggle').textContent='终端功能 '+(restoredActions?'▴':'▾');
const keyBar=$('termKeyBar'),moreKeys=$('termMoreKeys'),keyButtons=new Map();
function modifier(s,key){if(!s)return;const m=s.modifiers||(s.modifiers={Ctrl:0,Alt:0});m[key]=(m[key]+1)%3;renderModifierKeys();}
function modifiedInput(s,data){const m=s.modifiers;if(!m||!data)return data;let result=data;if(data.length!==1&&!/^\x1b\[[0-9;]*[A-Za-z~]$/.test(data))return data;if(data.length===1&&data.charCodeAt(0)>127)return data;if(m.Ctrl&&/^[a-zA-Z@\[\\\]\^_ ?]$/.test(data)){result=data==='?'?'\x7f':data===' '?'\x00':String.fromCharCode(data.toUpperCase().charCodeAt(0)&31);}if(m.Alt)result='\x1b'+result;for(const k of ['Ctrl','Alt'])if(m[k]===1)m[k]=0;renderModifierKeys();return result;}
function renderModifierKeys(){const s=sessions.get(active);for(const k of ['Ctrl','Alt']){const b=keyButtons.get(k);if(!b)continue;const v=s?.modifiers?.[k]||0;b.textContent=k+(v===2?' 🔒':v===1?' •':'');b.setAttribute('aria-pressed',String(!!v));b.title='单击临时开启，再次点击锁定，第三次关闭';}}
function sendKey(k){const s=sessions.get(active);if(k==='Ctrl'||k==='Alt'){modifier(s,k);return;}if(s)send(s,modifiedInput(s,keyValues[k]));}
function buildKeys(){for(const b of keyBar.querySelectorAll('button'))b.hidden=true;for(const b of keyButtons.values())b.remove();keyButtons.clear();for(const k of customKeys){const b=button(k,()=>sendKey(k),'secondary termCustomKey');b.type='button';b.classList.toggle('termWideKey',k==='Backspace');b.addEventListener('pointerdown',e=>e.preventDefault());keyButtons.set(k,b);keyBar.append(b);}renderModifierKeys();layoutKeys();}
function compactKeysOverflow(){return keyMode==='compact'&&keyBar.clientWidth>0&&keyBar.scrollWidth>keyBar.clientWidth+1;}
function updateKeyToggle(){
 const overflow=compactKeysOverflow(),hidden=keyMode==='hidden';
 const narrow=matchMedia('(max-width:340px)').matches;
 moreKeys.dataset.keyAction=hidden?'show':overflow?'expand':'hide';
 moreKeys.textContent=hidden?(narrow?'按键':'显示按键'):overflow?(narrow?'展开':'展开 ▾'):(narrow?'隐藏':'隐藏 ▴');
 moreKeys.title=hidden?'显示快捷键栏':overflow?'展开全部快捷键':'隐藏快捷键栏';
 moreKeys.setAttribute('aria-label',moreKeys.title);
 moreKeys.setAttribute('aria-expanded',String(!hidden&&!overflow));
 keyBar.tabIndex=overflow?0:-1;
}
function layoutKeys(){
 keyBar.classList.toggle('keysCollapsed',keyMode==='compact');
 keyBar.classList.toggle('termKeysHidden',keyMode==='hidden');
 keyBar.hidden=keyMode==='hidden';
 if(keyMode!=='compact')keyBar.scrollLeft=0;
 moreKeys.hidden=false;updateKeyToggle();
}
moreKeys.addEventListener('click',()=>{keyMode=keyMode==='hidden'?'compact':compactKeysOverflow()?'expanded':'hidden';termSave('keyMode',keyMode);layoutKeys();fit();});
if(typeof ResizeObserver==='function'){const keyObserver=new ResizeObserver(()=>{updateKeyToggle();fit();});keyObserver.observe(keyBar.parentElement);keyObserver.observe(keyBar);}
window.addEventListener('resize',updateKeyToggle);
function keyConfigDialog(){
 const {d,body,footer,meta}=tuDialog('快捷键设置','配置终端按键栏；拖动已选按键排序，也可用箭头精确调整。','keys');
 let draft=[...customKeys],draftMode=keyMode,drag=null;
 const current=tuCard('已选按键','按显示顺序排列'),selected=el('div',undefined,'tuSelectedKeys'),available=tuCard('可选按键','点击添加或移除'),library=el('div',undefined,'tuKeyLibrary');
 const mode=tuSelect([['compact','紧凑显示'],['expanded','展开全部'],['hidden','隐藏按键栏']],draftMode);mode.onchange=()=>draftMode=mode.value;
 const display=el('div',undefined,'tuKeyMode');display.append(tuField('按键栏显示',mode),el('small','Ctrl / Alt 可单次启用或锁定。','muted'));display.classList.add('tuPolicy');current.append(selected);available.append(library);const layout=el('div',undefined,'tuKeysLayout');layout.append(current,available);body.append(display,layout);
 const groups=[['常用控制',['Ctrl+C','Ctrl+D','Ctrl+Z','Esc','Tab','Ctrl','Alt','Enter','Backspace']],['导航按键',['←','↑','↓','→','Home','End','PgUp','PgDn']],['输入符号',['/','-','|','~']]];
 const move=(k,to)=>{const i=draft.indexOf(k);if(i<0||to<0||to>=draft.length||i===to)return;draft.splice(i,1);draft.splice(to,0,k);draw();};
 function draw(){
  meta.hidden=false;meta.textContent='已选 '+draft.length+' 个';selected.replaceChildren();library.replaceChildren();
  for(const [i,k] of draft.entries()){
   const row=el('div',undefined,'tuKeyRow');row.draggable=true;row.dataset.key=k;
   const order=el('span',String(i+1).padStart(2,'0'),'tuKeyIndex'),key=el('kbd',k),up=button('↑',()=>move(k,i-1)),down=button('↓',()=>move(k,i+1)),remove=button('×',()=>{draft=draft.filter(x=>x!==k);draw();});
   up.disabled=i===0;down.disabled=i===draft.length-1;for(const [b,n] of [[up,'上移 '+k],[down,'下移 '+k],[remove,'移除 '+k]]){b.title=n;b.setAttribute('aria-label',n);}
   row.append(el('span','⠿','tuKeyDrag'),order,key,tuActions(up,down,remove));
   row.addEventListener('dragstart',e=>{drag=k;e.dataTransfer.setData('text/plain',k);e.dataTransfer.effectAllowed='move';row.classList.add('dragging');});row.addEventListener('dragover',e=>{if(drag&&drag!==k){e.preventDefault();row.classList.add('dragTarget');}});row.addEventListener('dragleave',()=>row.classList.remove('dragTarget'));row.addEventListener('drop',e=>{if(!drag)return;e.preventDefault();const from=drag;drag=null;move(from,i);});row.addEventListener('dragend',()=>{drag=null;for(const n of selected.children)n.classList.remove('dragging','dragTarget');});
   selected.append(row);
  }
  if(!draft.length)selected.append(tuEmpty('尚未添加按键','从下方选择需要显示的按键。'));
  for(const [title,keys] of groups){const g=el('section',undefined,'tuKeyGroup'),row=el('div',undefined,'tuKeyChoices');g.append(el('small',title,'muted'),row);for(const k of keys){const on=draft.includes(k),b=button(k,()=>{draft=on?draft.filter(x=>x!==k):[...draft,k];draw();},'tuKeyChoice');b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on));row.append(b);}library.append(g);}
 }
 footer.append(button('恢复默认',()=>{draft=[...defaultKeys];draftMode='compact';mode.value=draftMode;draw();}),button('保存',()=>{customKeys=[...new Set(draft)];keyMode=draftMode;termSave('keys',customKeys);termSave('keyMode',keyMode);buildKeys();layoutKeys();fit();d.close();},'primary'));draw();
}
function ansiDialog(){const {d,body,footer}=tuDialog('ANSI 终端配色','16 种基础颜色；未自定义时使用 xterm 默认配色。','ansi');const inputs=new Map(),grid=el('div',undefined,'tuTwoCols tuAnsiGrid'),normal=tuCard('标准颜色'),bright=tuCard('高亮颜色');grid.append(normal,bright);body.append(grid);for(const [i,name] of ansiNames.entries()){const label=el('label',undefined,'terminalSettingRow'),input=el('input');input.type='color';input.value=/^#[0-9a-f]{6}$/i.test(ansiColors?.[name]||'')?ansiColors[name]:ansiDefaults[i];label.append(el('span',name),input);(i<8?normal:bright).append(label);inputs.set(name,input);}footer.append(button('恢复默认',()=>{ansiColors={};termSave('ansi',ansiColors);applyPrefs();d.close();}),button('保存',()=>{ansiColors=Object.fromEntries([...inputs].map(([k,v])=>[k,v.value]));termSave('ansi',ansiColors);applyPrefs();d.close();},'primary'));}
function historyDialog(s){
 const {d,body,footer,meta}=tuDialog('命令历史','仅记录显式提交的单行命令；填入命令栏后仍需手动发送。','history','本机浏览器');
 const recording=tuSwitch('记录命令历史','默认关闭；不记录原始按键及已识别的敏感命令。',historyEnabled),policy=el('div',undefined,'tuPolicy');policy.append(recording.w);body.append(policy);
 const search=el('input');search.type='search';search.placeholder='搜索命令、主机';search.setAttribute('aria-label','搜索命令历史');
 const names=new Map(commandHistory.filter(x=>typeof x.host==='string').map(x=>[x.host,x.label||x.host]));
 const host=tuSelect([['','全部主机'],...names],s&&names.has(s.host.id)?s.host.id:'');host.setAttribute('aria-label','按主机筛选');
 const period=tuSelect([['0','全部时间'],['1','最近24小时'],['7','最近7天'],['30','最近30天']],'0');period.setAttribute('aria-label','按时间筛选');
 const filter=el('div',undefined,'tuFilter tuHistoryFilter'),list=el('div',undefined,'tuList tuHistoryList'),count=el('small','','muted');filter.append(search,host,period);body.append(filter,count,list);
 const clear=button('清空历史',async()=>{if(!commandHistory.length||!await uiConfirm('清空本浏览器全部命令历史？',{title:'清空历史',confirmText:'清空',tone:'warning'}))return;commandHistory=[];termSave('history',[]);render();refreshHistorySuggestions();},'danger');
 function changeRecording(value){historyEnabled=!!value;recording.i.checked=historyEnabled;termSave('historyEnabled',historyEnabled);render();}
 function render(){
  list.replaceChildren();const q=search.value.trim().toLowerCase(),days=Number(period.value),since=days?Date.now()-days*86400000:0;
  const filtered=commandHistory.filter(x=>typeof x.command==='string'&&(!host.value||x.host===host.value)&&(!since||x.time>=since)&&(x.command+' '+x.label).toLowerCase().includes(q));
  count.textContent='显示 '+Math.min(200,filtered.length)+' / '+filtered.length+' 条 · 共 '+commandHistory.length+' 条';clear.disabled=!commandHistory.length;meta.textContent=historyEnabled?'记录已开启':'记录已关闭';meta.dataset.state=historyEnabled?'ok':'muted';
  let lastDay='';
  for(const x of filtered.slice(0,200)){
   const day=new Date(x.time).toLocaleDateString('zh-CN');if(day!==lastDay){list.append(el('h4',day,'tuDay'));lastDay=day;}
   const row=el('article',undefined,'tuListRow tuHistoryRow'),info=el('div',undefined,'tuRowInfo'),code=el('code',x.command,'tuCode'),detail=el('small',(x.label||'未知主机')+' · '+tuDate(x.time),'muted');
   code.title=x.command;info.append(code,detail);
   const fill=button('填入',()=>{if(s&&sessions.has(s.key))activate(s.key);$('termCommand').value=x.command;refreshHistorySuggestions();d.close();},'primary');
   const remove=button('×',()=>{commandHistory=commandHistory.filter(y=>y!==x);termSave('history',commandHistory);render();refreshHistorySuggestions();});remove.title='删除此条历史';remove.setAttribute('aria-label','删除此条历史');
   row.append(info,tuActions(button('复制',()=>copy(x.command)),fill,remove));list.append(row);
  }
  if(!filtered.length)list.append(tuEmpty(commandHistory.length?'没有匹配的命令':historyEnabled?'暂无命令历史':'命令历史未开启',commandHistory.length?'调整主机、时间或关键词后重试。':historyEnabled?'在命令栏发送命令后，此处会显示提交记录。':'开启后，新提交的符合条件的命令将显示在这里。',!historyEnabled&&!commandHistory.length?button('开启记录',()=>changeRecording(true),'primary'):null));
 }
 recording.i.onchange=()=>changeRecording(recording.i.checked);search.oninput=host.onchange=period.onchange=render;
 footer.append(clear,button('关闭',()=>d.close(),'primary'));render();
}
const historyList=el('div',undefined,'termHistorySuggestions');historyList.hidden=true;$('termCommand').after(historyList);
function refreshHistorySuggestions(){if(!historyList)return;const input=$('termCommand'),items=commandSuggestions(sessions.get(active),input.value);historyList.replaceChildren();historyList.hidden=document.activeElement!==input||!items.length;for(const cmd of items){const b=button(cmd,()=>{input.value=cmd;historyList.hidden=true;input.focus();},'secondary');b.addEventListener('pointerdown',e=>e.preventDefault());historyList.append(b);}}
$('termCommand').addEventListener('input',e=>{if(!e.isComposing)refreshHistorySuggestions();});$('termCommand').addEventListener('compositionend',refreshHistorySuggestions);$('termCommand').addEventListener('focus',refreshHistorySuggestions);$('termCommand').addEventListener('blur',()=>{setTimeout(()=>historyList.hidden=true,150);});$('termCommand').addEventListener('keydown',e=>{if(e.isComposing||e.keyCode===229)return;if(e.key==='Escape')historyList.hidden=true;if(e.key==='ArrowDown'&&!historyList.hidden){e.preventDefault();historyList.querySelector('button')?.focus();}});
function tmuxDialog(){const {d,body,footer}=editorModal('Tmux 持久化会话','需要远端已安装 tmux。创建或恢复同名远程会话；关闭 IPsync SSH 不会主动终止 tmux。');const host=el('select'),name=el('input');for(const h of hosts.filter(h=>h.host_trusted)){const o=el('option',h.label);o.value=h.id;host.append(o);}host.value=sessions.get(active)?.host.id||$('termHost').value;name.value='main';name.maxLength=32;const recent=el('select');function drawRecent(){recent.replaceChildren(el('option','最近使用的 Tmux 名称'));recent.firstChild.value='';for(const x of termLocal('tmuxRecent',[]).filter(x=>x.profile_id===host.value)){const o=el('option',x.name);o.value=x.name;recent.append(o);}}host.onchange=drawRecent;recent.onchange=()=>{if(recent.value)name.value=recent.value;};drawRecent();body.append(el('p','主机'),host,el('p','会话名称（字母、数字、下划线、短横线）'),name,recent);footer.append(button('连接',async()=>{const n=name.value.trim();if(!/^[a-zA-Z0-9_-]{1,32}$/.test(n)||!host.value)throw Error('请填写有效会话名称和主机');d.close();await connect(null,{profile_id:host.value,tmux:n});},'primary'));}
const paneDividerX=el('div',undefined,'termPaneDivider x'),paneDividerY=el('div',undefined,'termPaneDivider y');paneDividerX.hidden=paneDividerY.hidden=true;$('termScreens').append(paneDividerX,paneDividerY);
for(const [node,axis] of [[paneDividerX,'x'],[paneDividerY,'y']]){node.addEventListener('pointerdown',e=>{e.preventDefault();node.setPointerCapture(e.pointerId);});node.addEventListener('pointermove',e=>{if(!node.hasPointerCapture(e.pointerId))return;const r=$('termScreens').getBoundingClientRect(),v=Math.max(20,Math.min(80,100*(axis==='x'?e.clientX-r.left:e.clientY-r.top)/(axis==='x'?r.width:r.height)));if(axis==='x')splitX=v;else splitY=v;$('termScreens').style.setProperty('--term-pane-'+axis,v+'%');fit();});for(const t of ['pointerup','pointercancel','lostpointercapture'])node.addEventListener(t,()=>{termSave('splitX',splitX);termSave('splitY',splitY);});}
function setupTerminalPane(s){const b=button('↓ 最新输出',()=>s.term.scrollToBottom(),'secondary termLatest');b.hidden=true;s.screen.append(b);const updateScroll=()=>{const buf=s.term.buffer.active;b.hidden=buf.viewportY>=buf.baseY;};s.term.onScroll(updateScroll);s.term.onWriteParsed?.(updateScroll);s.screen.addEventListener('pointerdown',e=>{if(active!==s.key){active=s.key;draw();quickOptions();rememberSessions();}},true);s.screen.addEventListener('wheel',e=>{if(!e.ctrlKey)return;e.preventDefault();prefs.fontSize=Math.max(10,Math.min(24,prefs.fontSize+(e.deltaY<0?1:-1)));savePrefs();applyPrefs();},{passive:false});}
function keyboardFit(){const v=window.visualViewport,view=$('terminalView');if(!v||!termMobile.matches||view.hidden||page!=='main'){document.body.style.removeProperty('--term-keyboard-height');return;}const occluded=window.innerHeight-v.height-v.offsetTop;if(occluded>100&&Math.abs(v.scale-1)<.01)document.body.style.setProperty('--term-keyboard-height',Math.round(v.height)+'px');else document.body.style.removeProperty('--term-keyboard-height');fit();}
window.visualViewport?.addEventListener('resize',keyboardFit);window.visualViewport?.addEventListener('scroll',keyboardFit);window.addEventListener('resize',keyboardFit);
on('termSplitMode',terminalLayoutDialog);on('termHistory',()=>historyDialog(sessions.get(active)));on('termKeyConfig',keyConfigDialog);buildKeys();
window.addEventListener('ipSharedDisplayLoaded',()=>{readTerminalPrefs();applyPrefs();updateShortcut();restoreTerminalLayout();const expanded=uiPreference('terminal.actions',false)===true;$('termActions').hidden=!expanded;$('termActionsToggle').setAttribute('aria-expanded',String(expanded));$('termActionsToggle').classList.toggle('active',expanded);$('termActionsToggle').textContent='终端功能 '+(expanded?'▴':'▾');layoutKeys();});quickOptions();applyPrefs();updateShortcut();layoutKeys();if(activeView==='terminalView')window.ipTerminal.show();
})();
