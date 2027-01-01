'use strict';

// Shared file selector: one compact workspace for task paths and unified sync.
function openSharedFilePicker(opts){
 const {d,body,footer}=editorModal(opts.title||'选择文件及目录',opts.subtitle||'',false,'sharedFilePicker');
 const toolbar=el('div',undefined,'pickerNavigation'),actions=el('div',undefined,'pickerActions'),address=el('input'),search=el('input'),crumb=el('nav',undefined,'pickerCrumbs'),wrap=el('div',undefined,'pickerTableWrap'),table=el('table',undefined,'fmTable'),head=el('thead'),rows=el('tbody'),status=el('span','','muted'),summary=el('span','','pickerSummary');
 const chosen=new Map((opts.selected||[]).map(x=>[x.path,x]));let folder='',entries=[],history=[],position=-1,busy=false,focused=null,serial=0,truncated=false,loaded=false,loadError='',attempted='';
 const canChoose=x=>opts.allowed?opts.allowed(x):true;
 const parent=p=>p.split('/').slice(0,-1).join('/');
 const all=el('input');all.type='checkbox';all.setAttribute('aria-label','全选');
 const hr=el('tr'),hc=el('th');hc.append(all);hr.append(hc);for(const label of ['名称','类型','大小','修改时间'])hr.append(el('th',label));head.append(hr);table.append(head,rows);wrap.append(table);
 address.placeholder='输入目录路径，回车打开';address.setAttribute('aria-label','目录路径');search.type='search';search.placeholder='搜索当前目录';search.setAttribute('aria-label','搜索当前目录');
 const back=button('←',()=>travel(-1)),forward=button('→',()=>travel(1)),up=button('↑',()=>load(parent(folder))),home=button('根目录',()=>load('')),reload=button('刷新',()=>load(loaded?folder:attempted,!loaded));
 back.title='后退';forward.title='前进';up.title='上一级';toolbar.append(back,forward,up,home,address,reload);
 function visible(){const q=search.value.trim().toLowerCase();return entries.filter(x=>x.name.toLowerCase().includes(q));}
 function toggle(x,on){if(on){if(!opts.multi)chosen.clear();chosen.set(x.path,x);}else chosen.delete(x.path);focused=x;update();}
 function selection(){return focused&&entries.some(x=>x.path===focused.path)?focused:null;}
 function update(){const x=selection(),shown=visible(),usable=shown.filter(canChoose);for(const [i,tr] of Array.from(rows.children).entries()){const item=shown[i],check=tr.querySelector('input');if(!item||!check)continue;check.checked=chosen.has(item.path);check.disabled=busy||!canChoose(item);tr.classList.toggle('pickerSelected',check.checked);tr.classList.toggle('pickerFocused',focused?.path===item.path);}back.disabled=busy||position<=0;forward.disabled=busy||position>=history.length-1;up.disabled=busy||!folder;home.disabled=busy||!folder;reload.disabled=busy;address.disabled=search.disabled=busy;all.disabled=busy||!opts.multi||!usable.length;all.checked=!!usable.length&&usable.every(x=>chosen.has(x.path));all.indeterminate=!all.checked&&usable.some(x=>chosen.has(x.path));viewBtn.disabled=busy||!x||(!x.directory&&!/\.(txt|md|csv|xls|xlsx|xlsm|sh|json|jsom|yaml|yml|py|js|ts|html|css|xml|log|ini|conf)$/i.test(x.name));createBtn.disabled=mkdirBtn.disabled=busy||!loaded||!opts.operate;deleteBtn.disabled=busy||!x||!opts.operate;confirm.disabled=busy||!loaded||!chosen.size;currentBtn.disabled=busy||!loaded||(!folder&&!opts.allowRoot);summary.textContent='已选择 '+chosen.size+' 项';status.classList.toggle('errorText',!!loadError&&!busy);status.textContent=busy?'正在读取…':loadError?'读取失败：'+loadError:visible().length+' 项'+(truncated?' · 部分结果':'')+(x?' · '+x.name:'');}
 function draw(){rows.replaceChildren();const items=visible();for(const x of items){const tr=el('tr'),td=el('td'),check=el('input');check.type='checkbox';check.checked=chosen.has(x.path);check.disabled=busy||!canChoose(x);check.setAttribute('aria-label','选择 '+x.name);td.append(check);const name=el('td'),label=el('span',undefined,'pickerFileName');label.append(typeof fmColoredIcon==='function'?fmColoredIcon(x):fileIcon(x.directory),el('span',x.name));name.append(label);const n=x.size,sz=Number.isFinite(n)?(n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'):'—';let date=x.modified;if(typeof date==='number')date=new Date(date*1000).toLocaleString();else if(date&&!Number.isNaN(Date.parse(date)))date=new Date(date).toLocaleString();tr.append(td,name,el('td',x.directory?'文件夹':(x.name.includes('.')?x.name.split('.').pop().toUpperCase():'文件')),el('td',x.directory?'—':sz),el('td',date||'—'));tr.classList.toggle('pickerSelected',check.checked);tr.classList.toggle('pickerFocused',focused?.path===x.path);check.onchange=()=>toggle(x,check.checked);tr.onclick=e=>{if(e.target===check||busy)return;focused=x;if(!opts.multi&&canChoose(x)){chosen.clear();chosen.set(x.path,x);}update();};tr.ondblclick=()=>{if(busy)return;if(x.directory)load(x.path).catch(fail);else if(canChoose(x)&&!opts.multi){chosen.clear();chosen.set(x.path,x);apply();}else if(!x.directory)view(x).catch(fail);};rows.append(tr);}
 if(!items.length){const tr=el('tr'),td=el('td',busy?'正在读取…':loadError?'读取失败，请刷新或输入其他目录路径':search.value?'没有匹配项目':'当前目录为空','pickerEmpty');td.colSpan=5;tr.append(td);rows.append(tr);}update();}
 function breadcrumbs(){crumb.replaceChildren(button('根目录',()=>load(''),'fmCrumb'));let p='';for(const part of folder.split('/').filter(Boolean)){p+=(p?'/':'')+part;const dest=p;crumb.append(el('span','›','muted'),button(part,()=>load(dest),'fmCrumb'));}}
 async function load(p,record=true){if(busy)return;const seq=++serial;busy=true;attempted=p;loadError='';update();try{const r=await opts.list(p);if(seq!==serial||!d.open)return;loaded=true;folder=r.path??p;entries=(r.entries||[]).slice().sort((a,b)=>Number(b.directory)-Number(a.directory)||a.name.localeCompare(b.name));truncated=!!r.truncated;focused=null;search.value='';address.value='/'+folder;if(!opts.multi)chosen.clear();if(record&&history[position]!==folder){history.splice(position+1);history.push(folder);position=history.length-1;}breadcrumbs();}catch(e){if(seq===serial){loadError=e.message||String(e);if(loaded)address.value='/'+folder;}throw e;}finally{if(seq===serial){busy=false;draw();}}}
 async function travel(delta){const n=position+delta;if(n<0||n>=history.length)return;await load(history[n],false);position=n;update();}
 function apply(){if(busy||!loaded||!chosen.size)return;const values=[...chosen.values()];if(values.length>50)throw Error('最多选择50项');opts.onChoose(values);d.close();}
 async function view(x){if(!x)return;if(x.directory)return load(x.path);if(!opts.operate)throw Error('此位置不支持查看');return fileEditDialog(x.path,opts.operate,()=>load(folder,false));}
 const viewBtn=button('查看 / 编辑',()=>view(selection())),createBtn=button('＋ 新建文件',()=>{fileCreateDialog(folder,opts.operate,()=>load(folder,false));}),mkdirBtn=button('＋ 新建文件夹',()=>{const m=editorModal('新建文件夹','保存位置：/'+folder),field=editorField('文件夹名称','text');m.body.append(field.w);m.footer.append(button('创建',async()=>{const n=field.i.value.trim();if(!n||n==='.'||n==='..'||/[\\\/\x00-\x1f]/.test(n))throw Error('文件夹名称无效');await opts.operate({action:'mkdir',path:(folder?folder+'/':'')+n,confirm:true});m.d.close();await load(folder,false);},'primary'));}),deleteBtn=button('删除',async()=>{const x=selection();if(!x)return;if(!await uiConfirm('永久删除 '+x.path+'？选择器仅支持删除空文件夹，文件删除不可恢复。',{title:'确认删除',confirmText:'删除',tone:'danger'}))return;const stat=x.directory?{}:await opts.operate({action:'stat',path:x.path});await opts.operate({action:'delete',path:x.path,directory:x.directory,version:stat.version,confirm:true});chosen.delete(x.path);await load(folder,false);},'danger');
 actions.append(viewBtn,createBtn,mkdirBtn,deleteBtn,search);
 const confirm=button('确认选择',apply,'primary'),currentBtn=button(opts.currentLabel||'选择当前目录',()=>{if(opts.onCurrent){opts.onCurrent(folder);d.close();}else{const x={path:folder,name:folder.split('/').pop(),directory:true};if(!opts.multi)chosen.clear();chosen.set(folder,x);apply();}},'secondary');
 all.onchange=()=>{for(const x of visible().filter(canChoose)){if(all.checked)chosen.set(x.path,x);else chosen.delete(x.path);}draw();};search.oninput=draw;address.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();load(address.value.replace(/^\/+|\/+$/g,'')).catch(fail);}};
 body.append(toolbar,crumb,actions,wrap,status);footer.append(summary);if(!opts.noChoose)footer.append(confirm);if(opts.onCurrent||opts.chooseFolder)footer.append(currentBtn);
 if(opts.extra)body.prepend(opts.extra);
 status.setAttribute('role','status');draw();load(opts.start||'').catch(fail);
 return {d,load,reset(){++serial;busy=false;loaded=false;folder='';entries=[];chosen.clear();focused=null;history=[];position=-1;address.value='';search.value='';breadcrumbs();draw();return load('');}};
}

const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const x = document.createElement(tag); if (text !== undefined) x.textContent = text; if (cls) x.className = cls; return x; };
let cfg, revision, dirty = false, managed = false, paused = false, activeView = 'overview', logText = '', refreshBusy = false, logBusy = false, lastStatus;
let logGeneration = 0, clearingLogs = false;
let logRecords=[],logCategory='all',logUnifiedMode='all',logUnifiedExpanded=false,logLevel='all',logQuery='';
const titles = {overview:'系统状态', tasksView:'任务管理', dnsView:'DNS 管理', filesView:'文件管理', terminalView:'在线终端', unifiedArchiveView:'压缩上传', unifiedOnewayView:'单向同步', unifiedTwowayView:'双向同步', settings:'高级设置', logsView:'运行日志'};
const labels = {waiting:'等待',running:'运行中',retrying:'等待重试',unchanged:'无变化',empty:'空表跳过',no_records:'无记录',baseline:'已建立基线',synced:'处理完成',recovered:'重试恢复',error:'失败'};
let credentialEdits = {}, credentialStatus = {}, credentialValues = {}, savedConfig = null, saving = false;
let saveFlight=null, saveError='', viewRequest=0, taskEditor=null, syncStatuses={};
// Only completed configuration operations are submitted. Do not redraw live forms on save.
let editingConfigField=null, configInputEvent=null, autoSaveTimer=null, autoSaveRequested=false, loadingConfig=false;
const consoleViewKeys=['activeView','overviewGroup','activeProfiles','settingsPage','unifiedTab'];
const unifiedViewRoutes={unifiedArchiveView:'archive',unifiedOnewayView:'oneway',unifiedTwowayView:'twoway'};
function normalizeView(name){if(name==='unifiedView'){const mode=sessionRead('unifiedTab');return Object.keys(unifiedViewRoutes).find(key=>unifiedViewRoutes[key]===mode)||'unifiedArchiveView';}return name;}
// Keep tab-specific navigation, with a last-used fallback for reopening a tab
// during the same authenticated browser session. Login creates a fresh epoch.
function syncViewEpoch(){try{const epoch=localStorage.getItem('ipsync.viewEpoch');if(epoch&&sessionStorage.getItem('ipsync.viewEpoch')!==epoch){for(const key of consoleViewKeys)sessionStorage.removeItem('ipsync.'+key);sessionStorage.setItem('ipsync.viewEpoch',epoch);}}catch(_){}}
function sessionRead(key){syncViewEpoch();try{const value=sessionStorage.getItem('ipsync.'+key);if(value!==null)return value;}catch(_){}try{return localStorage.getItem('ipsync.'+key);}catch(_){return null;}}
function sessionWrite(key,value){syncViewEpoch();try{sessionStorage.setItem('ipsync.'+key,value);}catch(_){}try{localStorage.setItem('ipsync.'+key,value);}catch(_){}}
function clearConsoleView(){for(const key of [...consoleViewKeys,'viewEpoch']){try{sessionStorage.removeItem('ipsync.'+key);}catch(_){}try{localStorage.removeItem('ipsync.'+key);}catch(_){}}}
function isTextConfigField(node){return node instanceof HTMLTextAreaElement||node instanceof HTMLInputElement&&!['checkbox','radio','button','submit','reset','file','range','color','hidden'].includes(node.type);}
function autoSaveBlocked(){return !!taskEditor||!!document.querySelector('dialog[open]');}
function queueAutoSave(){
  if(!cfg||!dirty)return;
  autoSaveRequested=true;
  if(autoSaveBlocked()||autoSaveTimer!==null)return;
  autoSaveTimer=setTimeout(async()=>{
    autoSaveTimer=null;
    if(!autoSaveRequested||loadingConfig||autoSaveBlocked())return;
    if(editingConfigField?.isConnected&&document.activeElement===editingConfigField)return;
    editingConfigField=null;
    if(saving)return; // The current writer will schedule the next completed edit.
    autoSaveRequested=false;
    if(!dirty)return;
    try{await save();}catch(e){fail(e);}
  },0);
}
function resumeAutoSave(){if(autoSaveRequested&&dirty)queueAutoSave();}
// A confirmed modal may publish its draft as it closes. Never write while editing it.
document.addEventListener('close',()=>queueMicrotask(resumeAutoSave),true);
window.addEventListener('beforeunload',e=>{if(dirty||saving){e.preventDefault();e.returnValue='';}});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&dirty&&!loadingConfig){editingConfigField=null;queueAutoSave();}});
function noteConfigChange(){
  if(autoSaveBlocked()){editingConfigField=null;queueAutoSave();return;}
  const event=window.event||configInputEvent;const target=['input','change'].includes(event?.type)?event.target:null;
  if(isTextConfigField(target)&&document.activeElement===target){
    editingConfigField=target;
    // Some input handlers replace their own element; removal does not always emit focusout.
    queueMicrotask(()=>{if(editingConfigField===target&&(!target.isConnected||document.activeElement!==target)){editingConfigField=null;queueAutoSave();}});
  }else{editingConfigField=null;queueAutoSave();}
}
for(const eventName of ['input','change'])document.addEventListener(eventName,e=>{
  configInputEvent=e;setTimeout(()=>{if(configInputEvent===e)configInputEvent=null;},0);
},true);
document.addEventListener('focusout',e=>{if(e.target===editingConfigField){editingConfigField=null;queueAutoSave();}},true);
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&e.target===editingConfigField&&e.target instanceof HTMLInputElement){e.preventDefault();e.target.blur();}},true);
const secretKeys = {webdav:['username','password'],github:['token'],cloudflare:['account_id','token']};
const sourceLabels = {web:'已设置',env:'已设置',unset:'尚未设置',empty:'尚未设置'};
function stripSecrets(value){for(const [sec,keys] of Object.entries(secretKeys))for(const key of keys){if(value[sec]&&typeof value[sec]==='object')delete value[sec][key];for(const group of Object.values(value.profiles?.[sec]||{}))delete group[key];}return value;}
function hasCredentialEdits(){return Object.values(credentialEdits).some(x=>Object.keys(x).length>0);}
function recalcDirty(){dirty=JSON.stringify(cfg)!==savedConfig||hasCredentialEdits();saveIndicator();}
function secretField(label,service,key,type='password',after){
  const wrap=el('div',undefined,'field secretField'),input=el('input'),caption=el('label',label);input.id='credential-'+service+'-'+key;caption.htmlFor=input.id;input.type=type;input.autocomplete='off';input.spellcheck=false;
  const pending=credentialEdits[service]?.[key];const status=credentialStatus[service]?.[key]||'unset';
  const hint=el('small',pending!==undefined?'待保存':sourceLabels[status],'muted');
  input.placeholder='请输入'+label;input.value=pending??credentialValues[service]?.[key]??'';
  function updateHint(){hint.textContent=credentialEdits[service]?.[key]!==undefined?'待保存':sourceLabels[credentialStatus[service]?.[key]||'unset'];}
  input.addEventListener('input',()=>{credentialEdits[service]??={};if(input.value===(credentialValues[service]?.[key]??'')||input.value==='')delete credentialEdits[service][key];else credentialEdits[service][key]=input.value;updateHint();changed();if(after)after(input.value);});
  input.addEventListener('blur',()=>{if(!input.value&&credentialValues[service]?.[key]){input.value=credentialValues[service][key];updateHint();}});
  const control=el('div',undefined,'secretControl');control.append(input);
  if(type==='password'){
    const eye=button('',()=>{const visible=input.type==='password';input.type=visible?'text':'password';drawEye(visible);},'secondary eyeButton');
    function drawEye(visible){eye.replaceChildren();const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('aria-hidden','true');for(const d of ['M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z','M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',...(visible?['M3 3l18 18']:[])]){const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',d);svg.append(path);}eye.append(svg);eye.title=visible?'隐藏'+label:'显示'+label;eye.setAttribute('aria-label',eye.title);eye.setAttribute('aria-pressed',String(visible));}
    drawEye(false);control.append(eye);
  }
  wrap.append(caption,control,hint);wrap.input=input;wrap.updateHint=updateHint;wrap.syncSaved=()=>{if(document.activeElement!==input&&credentialEdits[service]?.[key]===undefined)input.value=credentialValues[service]?.[key]??'';updateHint();};return wrap;
}
function connectionPanel(service,panel,profileId='default',inlineActions=null){
  const footer=el('div',undefined,'connectionFooter'),actions=el('div',undefined,'actions'),pageResults=el('div',undefined,'connectionResults');pageResults.hidden=true;pageResults.setAttribute('aria-live','polite');
  const pageStatus=el('span','未检测','tag connectionStatus'),test=button('检测连接',async()=>{
    let status=pageStatus,results=pageResults;
    if(inlineActions){
      const {d,body,footer:dialogFooter}=editorModal(service==='webdav'?'WebDAV 连接检测':'GitHub 连接检测',service==='webdav'?'使用当前填写的地址及账号密码检测连接。':'使用当前配置执行只读检测，不修改仓库。',false,'connectionTestDialog');
      status=el('span','未检测','tag connectionStatus');status.setAttribute('role','status');
      results=el('div',undefined,'connectionDialogResults');results.setAttribute('aria-live','polite');
      body.append(status,results);dialogFooter.append(button('关闭',()=>d.close(),'primary'));
    }
    test.disabled=true;status.className='tag connectionStatus busy';status.textContent='检测中';results.hidden=false;results.replaceChildren(el('p','正在使用当前填写的信息检查连接…','muted'));
    try{
      const snapshot=JSON.stringify([cfg,credentialEdits]);const r=await api('/api/test-connection',{service,profile_id:profileId,config:{[service]:profileSettings(service,profileId),tasks:cfg.tasks},credentials:{[service]:profileEdits(service,profileId)}});
      if(snapshot!==JSON.stringify([cfg,credentialEdits])){status.className='tag connectionStatus warn';status.textContent='配置已改变，请重新检测';results.replaceChildren();return;}
      const warning=r.checks.some(x=>x.state==='warn');status.className='tag connectionStatus '+(r.ok?(warning?'warn':'good'):'bad');status.textContent=r.ok?(warning?'连通 · 有提示':'检测通过'):'检测失败';results.replaceChildren();
      for(const item of r.checks){const row=el('div',undefined,'connectionRow'),txt=el('div');txt.append(el('strong',item.label),el('p',item.detail,'muted'));row.append(el('span',item.state==='ok'?'通过':item.state==='warn'?'提示':'失败','tag '+({ok:'good',warn:'warn',error:'bad'}[item.state]||'')),txt);results.append(row);}
    }catch(e){status.className='tag connectionStatus bad';status.textContent='检测失败';results.replaceChildren(el('p',e.message,'errorText'));}finally{test.disabled=false;}
  },'primary');
  if(inlineActions){inlineActions.append(test);return panel;}
  actions.append(test);
  footer.append(pageStatus,actions);panel.append(footer,pageResults);return panel;
}
// Application-owned, asynchronous confirmation and input dialogs. A second request
// is cancelled rather than sharing the first decision with an unrelated operation.
let activeDecision=null, decisionSerial=0;
function uiDecision(message,options={},inputSpec=null){
  if(activeDecision)return Promise.resolve(inputSpec?null:false);
  const {title='确认操作',confirmText='确认',tone='info'}=options;
  const trigger=document.activeElement, id='decision-'+(++decisionSerial);
  const d=el('dialog',undefined,'decisionDialog');if(options.fileOperation||/^(?:新建文件夹?|重命名|批量重命名|确认.*(?:删除|移动|复制|重命名|上传|移入回收站)|删除确认|批量删除保护|解压文件|选择解压目录|压缩为 (?:ZIP|TAR\.GZ)|重试任务|清理暂存|回收站恢复|永久删除|直接删除|确认清空回收站)$/.test(title)||trigger?.closest?.('.fmWindow,.fmTransferCenterDialog,.fmDeleteDialog,.fmExchangeDialog,.fmLocalMoveDialog,.fmRemoteUploadDialog')){d.classList.add('fmDecisionDialog');const lines=String(message||'').split('\n').reduce((n,line)=>n+Math.max(1,Math.ceil(line.length/44)),0);d.style.setProperty('--fm-decision-height',(inputSpec?248:Math.min(480,Math.max(234,190+lines*22)))+'px');}if(options.update)d.classList.add('updateConfirmDialog');d.dataset.tone=tone;if(inputSpec)d.dataset.decisionPrompt='true';d.setAttribute('aria-labelledby',id+'-title');
  const shell=el('form',undefined,'decisionShell'),head=el('div',undefined,'decisionHead'),icon=el('span',undefined,'decisionIcon');
  icon.setAttribute('aria-hidden','true');icon.innerHTML=tone==='danger'?'<svg viewBox="0 0 24 24" fill="none"><path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/></svg>':tone==='warning'?'<svg viewBox="0 0 24 24" fill="none"><path d="M12 3 2.8 19a1 1 0 0 0 .9 1.5h16.6a1 1 0 0 0 .9-1.5L12 3Z M12 9v4m0 3v.1"/></svg>':inputSpec?'<svg viewBox="0 0 24 24" fill="none"><path d="m14 5 5 5M4 20l5-1 11-11-5-5L4 14v6Z"/></svg>':'<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg>';
  const heading=el('div',undefined,'decisionHeading'),h=el('h2',title);h.id=id+'-title';heading.append(el('small',inputSpec?'编辑信息':tone==='danger'?'危险操作':tone==='warning'?'请核对操作':'操作确认'),h);
  const x=el('button','×','decisionClose');x.type='button';x.setAttribute('aria-label','关闭确认框');head.append(icon,heading,x);
  const body=el('div',undefined,'decisionBody');let input,validation;
  if(message){const text=el('p',String(message),'decisionMessage');text.id=id+'-message';body.append(text);d.setAttribute('aria-describedby',text.id);}
  if(options.update){
    const {current,latest,notes}=options.update,versions=el('div',undefined,'updateConfirmVersions');
    const versionBox=(label,value)=>{const box=el('div');box.append(el('small',label),el('strong','V'+value));return box;};
    versions.append(versionBox('当前版本',current),el('span','→','updateConfirmArrow'),versionBox('最新版本',latest));
    body.prepend(versions);
    const changes=el('section',undefined,'updateConfirmNotes');changes.append(el('strong','本次更新'));
    const lines=Array.isArray(notes)?notes.filter(x=>typeof x==='string'&&x.trim()).slice(0,3):[];
    if(lines.length){const list=el('ul');for(const line of lines)list.append(el('li',line.slice(0,80)));changes.append(list);}
    else changes.append(el('p','暂无更新简述。','muted'));
    body.insertBefore(changes,body.querySelector('.decisionMessage'));
  }
  if(inputSpec){const label=el('label',inputSpec.label,'decisionLabel');input=el('input');input.type='text';input.id=id+'-input';input.value=inputSpec.value??'';input.maxLength=options.maxLength??200;input.autocomplete='off';label.htmlFor=input.id;validation=el('p','','decisionValidation');validation.setAttribute('role','alert');validation.hidden=true;input.addEventListener('input',()=>{validation.hidden=true;input.removeAttribute('aria-invalid');});body.append(label,input,validation);}
  const actions=el('div',undefined,'decisionActions'),ok=el('button',confirmText,'decisionOK');ok.type='submit';actions.append(ok);shell.append(head,body,actions);d.append(shell);
  return new Promise((resolve,reject)=>{
    let value=inputSpec?null:false,settled=false;
    function finish(v){if(!d.open)return;value=v;d.close();}
    function abort(){finish(inputSpec?null:false);}
    x.addEventListener('click',abort);d.addEventListener('cancel',e=>{e.preventDefault();abort();});
    shell.addEventListener('submit',e=>{e.preventDefault();if(input){const name=input.value.trim();if(!name){validation.textContent='请输入有效内容。';validation.hidden=false;input.setAttribute('aria-invalid','true');input.focus();return;}finish(name);}else finish(true);});
    d.addEventListener('close',()=>{if(settled)return;settled=true;activeDecision=null;d.remove();if(trigger?.isConnected&&!trigger.disabled)trigger.focus({preventScroll:true});resolve(value);},{once:true});
    activeDecision=d;document.body.append(d);try{d.showModal();if(input){input.focus();input.select();}else x.focus();}catch(e){activeDecision=null;d.remove();reject(e);}
  });
}
function uiConfirm(message,options){return uiDecision(message,options);}
function uiPrompt(label,value,options){return uiDecision('',options,{label,value});}

let noticeTimer=0,noticeNode=null;
function hideNotice(){clearTimeout(noticeTimer);const n=noticeNode||$('notice');if(!n)return;if(typeof n.hidePopover==='function'&&n.matches(':popover-open'))n.hidePopover();n.hidden=true;if(n.parentElement!==document.body)document.body.append(n);}
function notice(msg,error=false){
 const n=noticeNode||(noticeNode=$('notice'));clearTimeout(noticeTimer);
 if(typeof n.hidePopover==='function'&&n.matches(':popover-open'))n.hidePopover();
 const modal=[...document.querySelectorAll('dialog:modal')].at(-1),parent=modal||document.fullscreenElement||document.body;
 if(n.parentElement!==parent){parent.append(n);if(modal)modal.addEventListener('close',()=>{if(n.parentElement===modal)hideNotice();},{once:true});}
 n.querySelector('#noticeText').textContent=String(msg);n.querySelector('.noticeIcon').textContent=error?'!':'✓';n.classList.toggle('error',!!error);n.setAttribute('role',error?'alert':'status');n.setAttribute('aria-live',error?'assertive':'polite');n.hidden=false;
 if(typeof n.showPopover==='function'){n.setAttribute('popover','manual');try{n.showPopover();}catch(_){n.removeAttribute('popover');}}
 noticeTimer=setTimeout(hideNotice,error?5500:3000);
}
function fail(e){notice(e.message || String(e),true);}
function on(id,fn){$(id).addEventListener('click',()=>Promise.resolve().then(fn).catch(fail));}
function button(text,fn,cls='secondary'){const b=el('button',text,cls);b.type='button';b.addEventListener('click',()=>Promise.resolve().then(fn).catch(fail));return b;}
const settingTitles={webdav:'WebDAV 配置',netdisk:'网盘配置',github:'GitHub 配置',cloudflare:'CloudFlare 配置',monitor:'定时监控配置',editor:'编辑器配置',layout:'界面布局',help:'帮助设置',advanced:'系统设置'};
let activeSetting='webdav';
const navMedia=matchMedia('(min-width:901px)');
let navPinned=true,navDrawerOpen=false,overviewDrawerScroll=null;
try{navPinned=localStorage.getItem('ipsync.navPinned')!=='false';}catch(_){}
function drawerIconPath(id,path){$(id).querySelector('path').setAttribute('d',path);}
function drawNavigation(){
  const pinned=navMedia.matches&&navPinned,open=pinned||navDrawerOpen;
  const overlay=open&&!pinned,mobileOverview=!navMedia.matches&&activeView==='overview';
  if(mobileOverview&&overlay&&!document.body.classList.contains('navOverlayOpen')){overviewDrawerScroll=window.scrollY;document.documentElement.dataset.overviewDrawerScroll='1';}
  const restoreOverview=mobileOverview&&!overlay?overviewDrawerScroll:null;
  if(!overlay||!mobileOverview)overviewDrawerScroll=null;
  if(!mobileOverview)delete document.documentElement.dataset.overviewDrawerScroll;
  document.body.classList.toggle('navPinned',pinned);document.body.classList.toggle('navOverlayOpen',open&&!pinned);
  $('appSidebar').inert=!open;$('appSidebar').setAttribute('aria-hidden',String(!open));
  $('navOpen').hidden=open;$('navOpen').setAttribute('aria-expanded',String(open));$('navBackdrop').hidden=!open||pinned;
  document.querySelector('.workspace').inert=open&&!pinned;
  $('navPin').setAttribute('aria-pressed',String(pinned));$('navPin').title=pinned?'取消固定':'固定功能栏';$('navPin').setAttribute('aria-label',$('navPin').title);
  $('settingsNav').classList.toggle('active',activeView==='settings');
  $('unifiedSidebarNav').classList.toggle('active',Object.hasOwn(unifiedViewRoutes,activeView));
  if(restoreOverview!==null){
   const request=viewRequest;
   window.scrollTo(0,restoreOverview);
   requestAnimationFrame(()=>requestAnimationFrame(()=>{if(request===viewRequest&&activeView==='overview'&&!navDrawerOpen){window.scrollTo(0,restoreOverview);delete document.documentElement.dataset.overviewDrawerScroll;}}));
  }
}
function setNavPinned(value){navPinned=value;try{localStorage.setItem('ipsync.navPinned',String(value));}catch(_){}queueDisplayPreferences({navPinned:value});}
function closeNavigation(){if(navMedia.matches)setNavPinned(false);navDrawerOpen=false;drawNavigation();$('navOpen').focus({preventScroll:true});}
function dismissOverlay(){if(navMedia.matches&&navPinned)return;const wasOpen=navDrawerOpen;navDrawerOpen=false;drawNavigation();if(wasOpen)$('navOpen').focus({preventScroll:true});}
function toggleUnifiedNav(expand){$('unifiedNavChildren').hidden=!expand;$('unifiedSidebarNav').setAttribute('aria-expanded',String(expand));}
function toggleSettingsNav(expand){$('settingsNavChildren').hidden=!expand;$('settingsNav').setAttribute('aria-expanded',String(expand));}
function initFloatingNav(){const b=$('navOpen');let position=null,drag=null,suppress=false;try{const saved=JSON.parse(localStorage.getItem('ipsync.navFloatPosition')||'null');if(saved&&Number.isFinite(saved.x)&&Number.isFinite(saved.y))position=saved;}catch(_){}function bounds(x,y){return {x:Math.max(6,Math.min(innerWidth-b.offsetWidth-6,x)),y:Math.max(6,Math.min(innerHeight-b.offsetHeight-6,y))};}function place(){document.body.classList.toggle('navFloatCustomPosition',!!position);if(!position||b.hidden)return;const p=bounds(position.x,position.y);b.style.left=p.x+'px';b.style.top=p.y+'px';b.style.right='auto';b.style.bottom='auto';}function finish(e){if(!drag||e.pointerId!==drag.id)return;if(drag.moved){suppress=true;try{localStorage.setItem('ipsync.navFloatPosition',JSON.stringify(position));}catch(_){}queueDisplayPreferences({navFloatPosition:position});setTimeout(()=>suppress=false,350);}drag=null;}b.addEventListener('pointerdown',e=>{if(e.button!==0)return;const q=b.getBoundingClientRect();drag={id:e.pointerId,x:e.clientX,y:e.clientY,left:q.left,top:q.top,moved:false};b.setPointerCapture(e.pointerId);});b.addEventListener('pointermove',e=>{if(!drag||drag.id!==e.pointerId)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(!drag.moved&&Math.hypot(dx,dy)<6)return;drag.moved=true;position=bounds(drag.left+dx,drag.top+dy);place();});b.addEventListener('pointerup',finish);b.addEventListener('pointercancel',finish);b.addEventListener('lostpointercapture',finish);b.addEventListener('click',e=>{if(suppress){e.preventDefault();e.stopImmediatePropagation();suppress=false;}},true);window.addEventListener('resize',place);window.addEventListener('ipSharedDisplayLoaded',()=>{try{position=JSON.parse(localStorage.getItem('ipsync.navFloatPosition')||'null');}catch(_){position=null;}if(!position){for(const k of ['left','top','right','bottom'])b.style.removeProperty(k);}place();});new MutationObserver(place).observe(b,{attributes:true,attributeFilter:['hidden']});place();}
function initNavigation(){initFloatingNav();
  $('navOpen').addEventListener('click',()=>{navDrawerOpen=true;drawNavigation();$('navClose').focus({preventScroll:true});});
  $('navClose').addEventListener('click',closeNavigation);$('navBackdrop').addEventListener('click',dismissOverlay);
  $('navPin').addEventListener('click',()=>{if(!navMedia.matches)return;setNavPinned(!navPinned);navDrawerOpen=true;drawNavigation();});
  $('settingsNav').addEventListener('click',()=>toggleSettingsNav($('settingsNavChildren').hidden));
  $('unifiedSidebarNav').addEventListener('click',()=>toggleUnifiedNav($('unifiedNavChildren').hidden));
  document.querySelectorAll('[data-setting]').forEach(b=>b.addEventListener('click',()=>view('settings',b.dataset.setting)));
  navMedia.addEventListener('change',()=>{navDrawerOpen=false;drawNavigation();});
  document.addEventListener('keydown',e=>{if(!document.body.classList.contains('navOverlayOpen')||document.querySelector('dialog[open]'))return;if(e.key==='Escape'){e.preventDefault();dismissOverlay();}else if(e.key==='Tab'){const list=[...$('appSidebar').querySelectorAll('button:not(:disabled)')].filter(b=>b.getClientRects().length);const first=list[0],last=list.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}});
  drawNavigation();
}
function setModuleExpanded(buttonId,panelId,expanded){const b=$(buttonId),p=$(panelId);p.hidden=!expanded;b.setAttribute('aria-expanded',String(expanded));b.querySelector('span').textContent=expanded?'▴':'▾';b.classList.toggle('active',expanded);if(['syncTaskActions','dnsTaskActions','unifiedActionsBar'].includes(panelId))scheduleTaskPagination();}
const settingModuleActions={webdav:['添加连接组',''],netdisk:['添加网盘',''],github:['添加连接组',''],cloudflare:['添加连接组',''],server:['添加服务器',''],monitor:['',''],editor:['',''],advanced:['全部展开','全部收起'],help:['全部展开','全部收起'],update:['检查更新','立即升级']};
function settingActionTarget(key,index){if(['webdav','github','cloudflare'].includes(key))return document.querySelector('#globals>[data-profile-service="'+key+'"] .profileAdd');if(key==='netdisk')return $('netdiskAdd');if(key==='server')return $('serverManage');if(key==='advanced')return $(index===0?'importConfig':'exportConfig');if(key==='update')return $(index===0?'updateCheck':'updateInstall');return null;}
function drawSettingModule(){ $('settingsOverviewRefresh').textContent=settingTitles[activeSetting];const labels=settingModuleActions[activeSetting]||[];for(const [i,id] of ['settingsPrimaryAction','settingsSecondaryAction'].entries()){const b=$(id);b.hidden=!labels[i];b.textContent=labels[i]||'';} $('settingsSaveAction').hidden=['editor','server','netdisk','update','advanced','layout','help'].includes(activeSetting);$('settingsActionsToggle').hidden=activeSetting==='layout';const toggle=$('settingsActionsToggle');toggle.firstChild.textContent=['advanced','help'].includes(activeSetting)?'模块管理 ':'配置管理 ';}
function selectSettingPage(key){
  layoutPreviewCaptureCurrent();
  activeSetting=Object.hasOwn(settingTitles,key)?key:'webdav';$('settings').dataset.settingPage=activeSetting;sessionWrite('settingsPage',activeSetting);drawSettingModule();setModuleExpanded('settingsActionsToggle','settingsPageActions',uiPreference('panel.settings.'+activeSetting,false)===true);$('systemPreferences').hidden=activeSetting!=='advanced';$('helpPreferences').hidden=activeSetting!=='help';$('layoutPreferences').hidden=activeSetting!=='layout';if(activeSetting==='layout')renderSpacingPreferences();if(activeSetting==='advanced')renderSystemPreferences();if(activeSetting==='help')renderHelpPreferences();
  for(const b of document.querySelectorAll('[data-setting]')){const current=b.dataset.setting===activeSetting&&activeView==='settings';b.classList.toggle('active',current);if(current)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}
  $('editorTool').hidden=activeSetting!=='editor';$('netdiskTool').hidden=activeSetting!=='netdisk';
  if(activeSetting==='netdisk'&&typeof loadNetdisks==='function')loadNetdisks().catch(fail);
  if(activeSetting==='editor')editorSettings().catch(fail);
  if(activeSetting==='server'&&typeof loadServers==='function')loadServers().catch(fail);
  if(activeSetting==='update'&&typeof refreshSystemUpdate==='function')refreshSystemUpdate();
}
async function view(name,setting){
  name=normalizeView(name);
  if(!Object.hasOwn(titles,name))return;
  if(name==='settings'&&['server','update'].includes(setting||sessionRead('settingsPage'))){const legacy=setting||sessionRead('settingsPage');sessionWrite('settingsPage','webdav');if(legacy==='server'){await view('terminalView');window.ipTerminal?.hosts();}else window.openUpdateDialog?.();return;}
  const nextSetting=name==='settings'?(setting||sessionRead('settingsPage')||'webdav'):activeSetting;
  const request=++viewRequest;
  if((name!==activeView||nextSetting!==activeSetting)&&cfg&&(dirty||saving)){try{await ensureSaved();}catch(e){fail(e);return;}if(request!==viewRequest)return;}
  if(activeView==='settings'&&activeSetting==='layout'&&(name!=='settings'||nextSetting!=='layout'))spacingDiscardDrafts();
  layoutPreviewCaptureCurrent();overviewDrawerScroll=null;delete document.documentElement.dataset.overviewDrawerScroll;activeView=name;sessionWrite('activeView',name);
  const unifiedMode=unifiedViewRoutes[name];
  for(const key of Object.keys(titles)){if(!Object.hasOwn(unifiedViewRoutes,key))$(key).hidden=key!==name;}
  $('unifiedView').hidden=!unifiedMode;
  if(unifiedMode){toggleUnifiedNav(true);sessionWrite('unifiedTab',unifiedMode);}
  document.querySelectorAll('.nav[data-view]').forEach(b=>{const current=b.dataset.view===name;b.classList.toggle('active',current);if(current)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
  if(name==='settings'){toggleSettingsNav(true);selectSettingPage(nextSetting);}else for(const b of document.querySelectorAll('[data-setting]')){b.classList.remove('active');b.removeAttribute('aria-current');}
  drawNavigation();consoleBootStep('界面布局',()=>spacingRefresh());dismissOverlay();window.scrollTo(0,0);if(innerWidth<=900){const workspace=document.querySelector('.workspace');if(workspace)workspace.scrollTop=0;}
  if(name==='settings'&&activeSetting==='monitor'&&cfg)loadMonitorAssignments().catch(fail);if(name==='overview')scheduleQualityRank();if(name==='tasksView'&&cfg)renderTasks();if(name==='dnsView'&&cfg)renderDnsTasks();if(name==='logsView'&&!paused)logs().catch(fail);if(name==='filesView')openStorageManager().catch(fail);if(name==='terminalView')window.ipTerminal?.show();if(unifiedMode)window.ipUnified?.show(unifiedMode);window.ipHelp?.refresh();
}
async function api(path,data,signal){
 const opt=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify(data)};
 // Bound bootstrap/read requests only; do not abort long-running file or task operations.
 const shortRequest=(data===undefined&&['/api/ui-preferences','/api/ui-layout','/api/config','/api/status','/api/logs'].includes(path))||path==='/api/credentials'||(path==='/api/ui-preferences'&&String(data?.action||'').startsWith('initialize'));
 const controller=!signal&&shortRequest?new AbortController():null;
 const timer=controller?setTimeout(()=>controller.abort(),15000):null;
 if(signal||controller)opt.signal=signal||controller.signal;
 if((path==='/api/ui-preferences'&&data?.action==='save'&&new TextEncoder().encode(opt.body).length<=48*1024)||(path==='/api/storage/compatible'&&data?.action==='cancel'))opt.keepalive=true;
 try{
  const r=await fetch(path,opt);if(r.status===401){clearConsoleView();location.replace('/login');throw new Error('登录已失效');}
  const j=await r.json();if(!r.ok)throw new Error(j.error||`HTTP ${r.status}`);return j;
 }catch(e){if(controller?.signal.aborted)throw new Error('本地服务请求超时，请重试');throw e;}
 finally{if(timer!==null)clearTimeout(timer);}
}
function saveIndicator(){for(const id of ['save','saveTasks','saveDns'])$(id).disabled=!cfg||!dirty||saving||!!taskEditor;const badge=$('autoSaveStatus');if(badge){badge.dataset.state=saving?'saving':saveError?'error':dirty?'pending':cfg?'saved':'loading';badge.textContent=saving?'保存中…':saveError?'保存失败 · 重试':dirty?(taskEditor?'弹窗待确认':'待保存 · 完成后应用'):cfg?'配置已保存':'加载中…';badge.disabled=!cfg||saving||!dirty||!!taskEditor;badge.title=saveError||(taskEditor?'请在任务弹窗点击完成':'页面输入完成后自动保存；弹窗需确认');}if(taskEditor){taskEditor.indicator.textContent=saving?'保存中…':saveError?'保存失败：'+saveError:dirty?'修改待确认 · 点击完成保存':'未修改';taskEditor.indicator.classList.toggle('errorText',!!saveError);}$('configSource').textContent=dirty?'存在未保存的修改':managed?'当前使用 data/web-config.yaml（网页托管配置）':'当前使用 config.yaml（初始配置）';$('saveStatus').textContent=dirty?'● 配置尚未保存':'配置已加载';$('saveStatus').classList.toggle('dirty',dirty);}
function changed(uiOnly=false){saveError='';refreshDnsTitles();recalcDirty();$('advanced').value=JSON.stringify(cfg,null,2);noteConfigChange();if(uiOnly)return;document.querySelectorAll('.connectionStatus').forEach(x=>{x.className='tag connectionStatus';x.textContent='配置已修改 · 待检测';});document.querySelectorAll('.connectionResults').forEach(x=>x.hidden=true);for(const fn of sampleInvalidators)fn();}
function field(label,obj,key,type='text',fallback='',opts=[],after){const wrap=el('label',undefined,'field');wrap.append(el('span',label));let input;if(type==='select'){input=el('select');for(const [v,t] of opts){const o=el('option',t);o.value=v;input.append(o);}}else{input=el('input');input.type=type==='optionalNumber'?'number':type;if(type==='number'||type==='optionalNumber')input.step='1';}input.value=obj[key]??fallback;input.addEventListener('input',()=>{if(type==='optionalNumber'&&input.value==='')delete obj[key];else if(type==='number'||type==='optionalNumber')obj[key]=input.value===''?null:Number(input.value);else if(key==='sheet'||key==='target_sheet')obj[key]=/^\d+$/.test(input.value)?Number(input.value):input.value;else obj[key]=input.value;changed();if(after)Promise.resolve(after()).catch(fail);});wrap.append(input);return wrap;}
// The persisted scheduler contract remains integer seconds for older installations.
function minuteValue(seconds){return Number((Number(seconds)/60).toFixed(8));}
function minuteSeconds(value){return Math.round(Number(value)*60);}
function minuteField(label,obj,key,fallback,min=0,max=null){
  const wrap=el('label',undefined,'field'),input=el('input');input.type='number';input.setAttribute('aria-label',label);input.step='any';input.min=String(minuteValue(min));if(max!==null)input.max=String(minuteValue(max));input.value=minuteValue(obj[key]??fallback);
  input.addEventListener('input',()=>{obj[key]=input.value===''?null:minuteSeconds(input.value);changed();});
  wrap.append(el('span',label),input,el('small','支持小数，按秒精度执行。','muted'));return wrap;
}
function check(label,obj,key,def,after){const l=el('label',undefined,'check');const x=el('input');x.type='checkbox';x.classList.add('switchControl');x.setAttribute('role','switch');x.checked=obj[key]??def;x.addEventListener('change',()=>{obj[key]=x.checked;changed();if(after)after();});l.append(x,el('span',label));return l;}
function fieldsFor(task){if(!Array.isArray(task.output_fields))task.output_fields=[{column:task.region_column||'H'},{column:task.speed_column||'F',decimals:task.speed_decimals??2,suffix:task.speed_unit??'MB/S'}];return task.output_fields;}
function group(title,desc,...items){const p=el('section',undefined,'panel');const h=el('div',undefined,'heading'),text=el('div');text.append(el('h2',title),el('p',desc));h.append(text);const grid=el('div',undefined,'formgrid');grid.append(...items);p.append(h,grid);return p;}
// Samples stay in browser memory, scoped to each task and source configuration.
const taskSamples = new WeakMap();
let sampleInvalidators = [];
function sourceSignature(task){return JSON.stringify([profileSettings('webdav',task.webdav_profile),profileEdits('webdav',task.webdav_profile),task.source,task.sheet??0,task.start_row??2,task.csv_encoding??'utf-8-sig',task.csv_delimiter??',',task.ip_column??'A']);}
function colLetter(n){let s='';for(n++;n>0;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;}
// Letter selectors remain backward compatible; name selectors are resolved anew for each source.
function columnHeaderKey(value){return String(value??'').normalize('NFKC').replace(/\s+/gu,'').toLowerCase();}
function columnSelectorNames(value){const s=String(value??'').trim();return s.startsWith('表头:')?s.slice(3).split('|').map(x=>x.trim()):null;}
function normalizeColumnSelector(value){
 const s=String(value??'').trim(),names=columnSelectorNames(s);
 if(names){if(names.length>20||names.some(n=>!n||n.length>200||/[\r\n\0]/.test(n))||new Set(names.map(columnHeaderKey)).size!==names.length)throw Error('请输入表头:名称，多个别名用 | 分隔');return '表头:'+names.join('|');}
 const v=s.toUpperCase();if(!/^[A-Z]{1,3}$/.test(v)||[...v].reduce((n,ch)=>n*26+ch.charCodeAt(0)-64,0)>16384)throw Error('请输入 A 至 XFD 列号，或表头:名称');return v;
}
function resolveColumnSelector(value,headers){
 const selector=normalizeColumnSelector(value),names=columnSelectorNames(selector);
 if(!names)return [...selector].reduce((n,ch)=>n*26+ch.charCodeAt(0)-64,0)-1;
 const keys=new Set(names.map(columnHeaderKey)),hits=headers.flatMap((h,i)=>keys.has(columnHeaderKey(h))?[i]:[]);
 if(!hits.length)throw Error('列名缺失：'+names.join(' | '));
 if(hits.length!==1)throw Error('列名重复：'+names.join(' | '));
 return hits[0];
}
function selectorFromHeader(value,headers){
 const selector=normalizeColumnSelector(value);if(columnSelectorNames(selector)){resolveColumnSelector(selector,headers);return selector;}
 const i=resolveColumnSelector(selector,headers),h=String(headers[i]??'').trim();
 if(!h||h.includes('|'))throw Error('列 '+selector+' 没有可安全匹配的表头，请手动填写或保留固定列号');
 const result=normalizeColumnSelector('表头:'+h);resolveColumnSelector(result,headers);return result;
}
function selectorChoices(headers){
 const counts=new Map();for(const h of headers){const key=columnHeaderKey(h);counts.set(key,(counts.get(key)||0)+1);}
 return headers.flatMap((h,i)=>{const label=colLetter(i),name=String(h??'').trim(),opts=[];
  if(name&&!name.includes('|')&&name.length<=200&&counts.get(columnHeaderKey(name))===1)opts.push(['表头:'+name,name+' · '+label+'（智能匹配）']);
  opts.push([label,label+' · '+(name||'无表头')+'（固定列号）']);return opts;
 });
}
function selectorCaption(value,headers){
 try{const index=resolveColumnSelector(value,headers||[]);return (columnSelectorNames(value)?'表头匹配 · ':'固定列号 · ')+colLetter(index)+(headers?.[index]?' · '+headers[index]:'');}catch(e){return columnSelectorNames(value)&&!headers?'尚未读取表头':e.message;}
}
const samplePanels=new WeakMap();
function samplePanel(task,ephemeral=false,cacheTask=null){
  if(!ephemeral&&samplePanels.has(task))return samplePanels.get(task);
  const result=el('div',undefined,'fileTestResult outputSourceResult');result.hidden=!ephemeral;result.setAttribute('aria-live','polite');
  function emptySource(){result.hidden=false;const empty=el('div',undefined,'outputEmptyState');empty.append(el('span','▤','outputEmptyIcon'),el('strong','暂无数据'),el('small','请点击「读取数据」获取源文件内容','muted'));result.replaceChildren(empty);}
  if(ephemeral)emptySource();
  const preview=el('div',undefined,'example realExample outputActualPreview'),label=el('b',ephemeral?'输出结果预览（真实数据 · 最多 10 行）':'输出结果预览（真实数据）'),code=el('div','暂无数据，请先读取源文件。','sampleLines');
  preview.append(label,code);
  let requestId=0,testId=0,timer,dataListener=()=>{};
  const test=button(ephemeral?'读取数据':'测试文件',async()=>{
    const sig=sourceSignature(task),id=++testId;requestId++;taskSamples.delete(task);clearTimeout(timer);test.disabled=true;test.textContent='读取中…';
    result.hidden=false;result.replaceChildren(el('p','正在读取文件并解析表格…','muted'));code.textContent='正在生成真实输出预览…';
    try{
      const r=await api('/api/task/test-file',{webdav:profileSettings('webdav',task.webdav_profile),profile_id:task.webdav_profile||'default',credentials:profileEdits('webdav',task.webdav_profile),task});
      if(!result.isConnected||id!==testId||sig!==sourceSignature(task))return;
      const sample={sig,data:r};taskSamples.set(task,sample);
      if(cacheTask&&sourceSignature(cacheTask)===sig)taskSamples.set(cacheTask,{sig,data:r});
      draw();
    }catch(e){if(result.isConnected&&id===testId){result.replaceChildren(el('p','读取失败：'+e.message,'errorText'));code.textContent='读取失败，请修正数据来源后重新测试。';dataListener(null);}}
    finally{if(result.isConnected&&id===testId){test.disabled=false;test.textContent=ephemeral?'重新读取':'重新测试';}}
  },'primary testFileButton');
  function getSample(){const v=taskSamples.get(task);return v&&v.sig===sourceSignature(task)?v.data:null;}
  function draw(){
    const data=getSample();if(!data)return;
    result.hidden=false;result.replaceChildren();
    const head=el('div',undefined,'fileTestHead');head.append(el('span','读取成功','tag good'),el('strong',data.source));result.append(head);
    if(data.header_error)result.append(el('p',data.header_error+'，请重新选择 IP 列。','errorText'));
    const rows=(data.samples||[]).slice(0,3),width=Math.min(data.width||0,12);
    result.append(el('small','标题行 + '+rows.length+' 行真实数据 · 共 '+data.count+' 条记录 · '+data.width+' 列','muted outputSourceMeta'));
    if(!rows.length){result.append(el('p','读取成功，但起始行之后没有可预览的记录。','muted'));dataListener(data);update();return;}
    const scroll=el('div',undefined,'sampleTableScroll outputSourceTableScroll'),table=el('table',undefined,'sampleTable outputSourceTable'),thead=el('thead'),tr=el('tr');tr.append(el('th','标题行'));
    for(let i=0;i<width;i++){const th=el('th'),letter=el('strong',colLetter(i)),title=el('small',data.header?.[i]||'—','muted');th.append(letter,title);tr.append(th);}thead.append(tr);table.append(thead);
    const tbody=el('tbody');for(const item of rows){const row=el('tr');row.append(el('td',String(item.row)));for(let i=0;i<width;i++)row.append(el('td',item.cells[i]||'—'));tbody.append(row);}table.append(tbody);scroll.append(table);result.append(scroll);
    if((data.width||0)>width)result.append(el('small','预览显示前 '+width+' 列；其他列仍可在自定义字段中填写。','muted'));
    dataListener(data);update();
  }
  function update(){
    clearTimeout(timer);const data=getSample();const id=++requestId;
    if(!data){if(ephemeral&&!test.disabled){emptySource();test.textContent='读取数据';}code.textContent='暂无数据，请先读取源文件。';return;}
    if(!String(task.ip_column??'A').trim()){code.textContent='请先指定 IP 列或表头。';return;}
    if(!data.samples?.length){code.textContent='没有可预览的数据。';return;}
    code.textContent='正在更新输出预览…';
    timer=setTimeout(async()=>{
      try{
        const r=await api('/api/task/format-sample',{task,samples:data.samples.slice(0,ephemeral?10:3),header:data.header,width:data.data_width??data.width});
        if(!preview.isConnected||id!==requestId||data!==getSample())return;
        code.replaceChildren();
        for(const line of (r.rows||[]).slice(0,ephemeral?10:3)){
          const row=el('div',undefined,'sampleLine');row.append(el('small','第 '+line.row+' 行','muted'));
          if(!ephemeral&&Array.isArray(line.cells)&&!line.error){const cells=el('div',undefined,'tablePreviewCells');for(const value of line.cells)cells.append(el('code',value===''?'—':String(value),'tablePreviewCell'));row.append(cells);}
          else {const value=line.error||line.text||'—',item=el('code',value,line.error?'errorText outputLineText':'outputLineText');item.title=value;row.append(item);}code.append(row);
        }
        if((r.rows||[]).some(x=>x.error))code.append(el('p','格式设置存在错误；请修正后再保存。','errorText'));
      }catch(e){if(preview.isConnected&&id===requestId)code.textContent='预览失败：'+e.message;}
    },140);
  }
  if(!ephemeral){
    let lastSignature=sourceSignature(task);
    sampleInvalidators.push(()=>{const sig=sourceSignature(task);if(sig===lastSignature)return;lastSignature=sig;requestId++;testId++;clearTimeout(timer);taskSamples.delete(task);test.disabled=false;test.textContent='测试文件';result.hidden=false;result.replaceChildren(el('p','数据来源配置已修改，请重新测试。','muted'));code.textContent='请重新测试文件后查看输出预览。';dataListener(null);});
  }
  const panel={test,result,preview,update,getSample,reset(){requestId++;testId++;clearTimeout(timer);taskSamples.delete(task);test.disabled=false;test.textContent='读取数据';emptySource();code.textContent='暂无数据，请重新读取源文件。';dataListener(null);},onData(fn){dataListener=typeof fn==='function'?fn:()=>{};const data=getSample();if(data)dataListener(data);}};
  if(!ephemeral){samplePanels.set(task,panel);if(getSample())draw();}
  else if(getSample()){draw();test.textContent='重新读取';}
  return panel;
}
function githubPanel(profileId='default'){
  const gh=profileSettings('github',profileId),key=profileKey('github',profileId);
  let repos=[], branches=[], serial=0, branchSerial=0;
  const status=el('p','保存 Token 后，手动点击「读取仓库」。','muted githubHint');
  const ownerInfo=el('p',gh.owner?'仓库所属账号：'+gh.owner:'选择仓库后自动识别所属账号','muted githubHint');
  const repoSelect=el('select'),branchSelect=el('select');
  function labeled(label,input){const l=el('label',undefined,'field');l.append(el('span',label),input);return l;}
  function option(value,text){const o=el('option',text);o.value=value;return o;}
  const full=()=>gh.owner&&gh.repo&&gh.owner!=='YOUR_GITHUB_USERNAME'&&gh.repo!=='YOUR_REPO'?gh.owner+'/'+gh.repo:'';
  function drawRepos(){
    const current=full();repoSelect.replaceChildren(option('','请选择仓库'));
    if(current&&!repos.some(r=>r.owner+'/'+r.name===current))repoSelect.append(option(current,current+'（当前配置）'));
    for(const r of repos){const v=r.owner+'/'+r.name;repoSelect.append(option(v,v+(r.private?' · 私有':'')+(r.archived?' · 已归档':'')));}
    repoSelect.value=current;
    ownerInfo.textContent=full()?'仓库所属账号：'+gh.owner:'选择仓库后自动识别所属账号';
  }
  function drawBranches(){
    const current=full()?(gh.branch??'main'):'';branchSelect.replaceChildren(option('','请选择分支'));
    if(current&&!branches.some(b=>b.name===current))branchSelect.append(option(current,current+'（当前配置）'));
    for(const b of branches)branchSelect.append(option(b.name,b.name+(b.protected?' · 受保护':'')));
    branchSelect.value=current;
  }
  const credentials=()=>credentialEdits[key]?{github:{...credentialEdits[key]}}:{};
  const valid=()=>panel.isConnected&&profileSettings('github',profileId)===gh;
  function show(text,error=false){status.textContent=text;status.classList.toggle('errorText',error);}
  async function readBranches(preferred){
    const id=++branchSerial,version=serial, target=full();branches=[];drawBranches();
    if(!target)return;
    branchSelect.disabled=true;
    try{
      const r=await api('/api/github/discover',{profile_id:profileId,mode:'branches',owner:gh.owner,repo:gh.repo,github:gh,credentials:credentials()});
      if(!valid()||id!==branchSerial||version!==serial||target!==full())return;
      branches=r.branches;
      if(preferred!==undefined&&branches.some(b=>b.name===preferred)){gh.branch=preferred;changed();}
      drawBranches();show(status.textContent.replace(/ · 分支.*$/,'')+' · 分支 '+branches.length+' 个');
      if(!branches.length)show('仓库没有可选分支，请检查是否为空仓库。',true);
    }catch(e){if(valid()&&id===branchSerial&&version===serial)show('读取分支失败：'+e.message,true);}
    finally{if(valid()&&id===branchSerial&&version===serial)branchSelect.disabled=false;}
  }
  async function readRepos(){
    if(saveFlight)try{await saveFlight;}catch(_){}
    if(credentialEdits[key]?.token!==undefined&&!saving)try{await ensureSaved();}catch(_){}
    if(saving){show('配置正在保存，请完成后重试。',true);return;}
    if(credentialEdits[key]?.token!==undefined){show('Token 尚未保存，请先点击「保存 Token」。',true);return;}
    if(!credentialValues[key]?.token){show('读取仓库失败：未配置 Token，请先填写并保存。',true);return;}
    const id=++serial;++branchSerial;repos=[];branches=[];drawRepos();drawBranches();
    loadButton.disabled=true;repoSelect.disabled=true;branchSelect.disabled=true;show('正在读取 GitHub 账号与仓库…');
    try{
      const r=await api('/api/github/discover',{profile_id:profileId,mode:'repos',github:gh,credentials:credentials()});
      if(!valid()||id!==serial)return;
      repos=r.repositories;drawRepos();show('已识别 '+r.login+' · '+repos.length+' 个仓库'+(repos.length?'':'，请检查 Token 授权范围'));
      if(repos.some(x=>x.owner+'/'+x.name===full()))await readBranches();
    }catch(e){if(valid()&&id===serial)show('读取仓库失败：'+e.message,true);}
    finally{if(valid()&&id===serial){loadButton.disabled=false;repoSelect.disabled=false;branchSelect.disabled=false;}}
  }
  const token=secretField('GitHub Token',key,'token','password',()=>{
    ++serial;++branchSerial;repos=[];branches=[];drawRepos();drawBranches();
    loadButton.disabled=false;repoSelect.disabled=false;branchSelect.disabled=false;
    show(credentialEdits[key]?.token!==undefined?'Token 已修改，离开输入框后自动保存；也可单独保存 Token。':'点击「读取仓库」使用已保存 Token。');
  });
  const syncTokenHint=token.syncSaved;token.syncSaved=()=>{syncTokenHint();if(credentialEdits[key]?.token===undefined&&status.textContent.startsWith('Token 已修改'))show('Token 已保存，点击「读取仓库」。');};
  const saveTokenButton=button('保存 Token',async()=>{
    if(saveFlight)try{await saveFlight;}catch(_){}
    if(saving)return;
    const value=token.input.value.trim();
    if(!value){show('未配置 Token，请先填写 GitHub Token。',true);return;}
    if(credentialValues[key]?.token===value&&credentialEdits[key]?.token===undefined){show('Token 已保存，请点击「读取仓库」。');return;}
    saving=true;saveIndicator();saveTokenButton.disabled=true;loadButton.disabled=true;
    try{
      const r=await api('/api/github/token',{token:value,revision,profile_id:profileId,label:gh.label||''});
      revision=r.revision;managed=r.managed;credentialStatus=r.credential_status||{};savedConfig=JSON.stringify(stripSecrets(r.config));
      credentialValues[key]??={};credentialValues[key].token=value;
      if((credentialEdits[key]?.token??value).trim()===value){if(credentialEdits[key])delete credentialEdits[key].token;token.input.value=value;}
      token.updateHint();recalcDirty();show('Token 已保存，请点击「读取仓库」。');notice('GitHub Token 已单独保存。');
    }catch(e){show('保存 Token 失败：'+e.message,true);}
    finally{saving=false;saveTokenButton.disabled=false;loadButton.disabled=false;saveIndicator();resumeAutoSave();}
  },'secondary');
  const help=el('div',undefined,'githubHelp');
  const link=el('a','创建 GitHub Token ↗');link.href='https://github.com/settings/personal-access-tokens/new';link.target='_blank';link.rel='noopener noreferrer';
  const docs=el('a','授权教程 ↗');docs.href='https://docs.github.com/zh/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens';docs.target='_blank';docs.rel='noopener noreferrer';
  help.append(link,docs,el('small','选择目标仓库，Contents 权限设为 Read and write（读写）。','muted'));
  token.append(help);
  const loadButton=button('读取仓库',readRepos,'primary');
  const controls=el('div',undefined,'githubControls');const controlActions=el('div',undefined,'actions');controlActions.append(saveTokenButton,loadButton);controls.append(controlActions,status);
  const repoWrap=labeled('GitHub 仓库（所属账号 / 仓库）',repoSelect);repoWrap.append(ownerInfo);
  const branchWrap=labeled('GitHub 分支',branchSelect);
  repoSelect.addEventListener('change',()=>{
    const chosen=repos.find(r=>r.owner+'/'+r.name===repoSelect.value);
    if(!chosen){drawRepos();return;}
    gh.owner=chosen.owner;gh.repo=chosen.name;gh.branch=chosen.default_branch;changed();drawRepos();readBranches(chosen.default_branch);
  });
  branchSelect.addEventListener('change',()=>{if(!branchSelect.value){drawBranches();return;}gh.branch=branchSelect.value;changed();});
  const proxyMode=field('GitHub 代理模式',gh,'proxy_mode','select','off',[['off','直连（默认）'],['relay','URL 中转代理'],['forward','HTTP(S) 正向代理']],async ()=>{if(gh.proxy_mode==='relay'&&!(await uiConfirm('URL 中转代理可以读取 GitHub Token 和仓库数据。仅在信任该服务时启用。确定启用？',{"title":"启用 URL 中转代理","confirmText":"启用代理","tone":"warning"}))){gh.proxy_mode='off';proxyMode.querySelector('select').value='off';changed();}proxyHint.textContent=proxyText();});
  const proxyURL=field('GitHub 代理地址',gh,'proxy_url','text','https://gh-proxy.com');
  function proxyText(){return gh.proxy_mode==='relay'?'中转代理将接收 GitHub Token，且可能不支持 PUT 写入。仅使用可信代理。':gh.proxy_mode==='forward'?'填写容器可访问的 HTTP(S) 代理地址，例如 http://192.168.1.10:7890。':'当前直连。默认中转地址已预填，需手动开启。';}
  const proxyHint=el('small',proxyText(),'muted');proxyURL.append(proxyHint);
  const panel=group('GitHub 仓库','保存 Token 后手动读取仓库，再选择分支。连接检测仅执行只读请求。',token,controls,repoWrap,branchWrap,proxyMode,proxyURL,field('GitHub 请求超时（秒）',gh,'timeout','number',30));
  panel.classList.add('githubPanel');
  drawRepos();drawBranches();
  return connectionPanel('github',panel,profileId,controlActions);
}
// System settings use the same saved-config folding convention as tasks.
function settingsPanel(panel,key){
  const id='settings-body-'+key;
  let body=panel.querySelector('.settingsBody'),toggle=panel.querySelector('.settingsToggle');
  const title=panel.querySelector('.heading h2').textContent;
  if(!body){
    const kind=panel.dataset.profileService||key;
    const icons={webdav:'M3 7V5h7l2 2h9v13H3Z M8 12h8m-8 4h5',github:'M8 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm0 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM20 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM6 8v8m2 2h3a7 7 0 0 0 7-7V8',cloudflare:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c-4 4-4 14 0 18m0-18c4 4 4 14 0 18',monitor:'M3 12h4l3-7 4 14 3-7h4',advanced:'M9 5H7a2 2 0 0 0-2 2v3l-2 2 2 2v3a2 2 0 0 0 2 2h2m6-14h2a2 2 0 0 1 2 2v3l2 2-2 2v3a2 2 0 0 1-2 2h-2'};
    panel.dataset.settingsKind=kind;
    const intro=panel.querySelector('.heading>div:first-child'),mark=el('span',undefined,'settingsIcon');
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('aria-hidden','true');path.setAttribute('d',icons[kind]||icons.advanced);svg.append(path);mark.append(svg);intro.classList.add('settingsIntro');intro.prepend(mark);

    const heading=panel.querySelector('.heading');
    body=el('div',undefined,'settingsBody');body.id=id;
    // Advanced import/export belongs to the collapsible body, not the title.
    for(const child of [...heading.children])if(child.classList.contains('actions')){child.classList.add('settingsBodyActions');body.append(child);}
    for(const child of [...panel.children])if(child!==heading)body.append(child);
    panel.append(body);panel.classList.add('settingsPanel');
    toggle=button('',()=>{
      if(!cfg)return;
      if(!cfg.ui_settings_collapsed||typeof cfg.ui_settings_collapsed!=='object'||Array.isArray(cfg.ui_settings_collapsed))cfg.ui_settings_collapsed={};
      cfg.ui_settings_collapsed[key]=!body.hidden;
      update();changed(true);
    },'secondary settingsToggle');
    toggle.setAttribute('aria-controls',id);toggle.setAttribute('aria-label','展开或收起'+title);heading.append(toggle);if(panel.dataset.profileService)toggle.hidden=true;
  }
  function update(){
    body.hidden=panel.dataset.profileService?false:cfg.ui_settings_collapsed?.[key]===true;
    toggle.replaceChildren(el('span',body.hidden?'展开':'收起'),el('span','', 'settingsChevron'));
    toggle.setAttribute('aria-expanded',String(!body.hidden));
    panel.classList.toggle('settingsCollapsed',body.hidden);
  }
  update();return panel;
}
function render(){cfg.monitor??={};cfg.webdav??={};cfg.github??={};cfg.tasks??=[];cfg.cloudflare??={};cfg.dns_tasks??=[];
  $('globals').replaceChildren(
    ...['webdav','github','cloudflare'].map(connectionGroupPanel));
  renderMonitorSettings();
  renderTasks();renderDnsTasks();$('advanced').value=JSON.stringify(cfg,null,2);if(activeView==='settings'&&activeSetting==='advanced')renderSystemPreferences();saveIndicator();
}
function scheduleSummary(task,kind){
 const ref=task.plan_source||'legacy';
 if(ref==='global')return '系统全局策略 · '+planSummary(cfg?.task_plan||defaultSystemPlan());
 if(ref==='custom')return '手动设置时间 · '+planSummary(task.plan);
 if(ref.startsWith('rule:'))return '系统共享规则 · '+ref.slice(5)+' · '+planSummary(cfg?.task_plans?.[ref.slice(5)]);
 if(kind==='sync')return '系统基础策略 · 轮询 '+minuteValue(task.monitor?.interval??cfg?.monitor?.interval??60)+' 分钟';
 if(kind==='dns')return '系统基础策略 · '+(task.linked_task?'跟随 '+task.linked_task:'仅手动');
 return '系统基础策略 · '+(task.mode==='archive'?'仅手动':task.extra_peers?.length?'多端轮询 · '+(task.interval||30)+' 秒':'实时监听 / 轮询 · '+(task.interval||30)+' 秒');
}
function taskRunIcon(kind){
 const paths={clock:'M12 7v5l3 2 M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18',output:'M4 6h16M4 12h16M4 18h16 M8 4v4m8 2v4m-6 2v4',conflict:'M7 4v5a3 3 0 0 0 3 3h4a3 3 0 0 1 3 3v5 M17 4v5a3 3 0 0 1-3 3 M7 20v-5a3 3 0 0 1 3-3 M5 6l2-2 2 2m6 12 2 2 2-2'};
 const node=el('span',undefined,'taskSettingIcon'),svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(svg.namespaceURI,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('aria-hidden','true');p.setAttribute('d',paths[kind]||paths.output);svg.append(p);node.append(svg);return node;
}
function taskSettingButton(title,summary,action,icon){
 const b=button('',action,'taskSettingTile'),i=taskRunIcon(icon==='◷'?'clock':'output'),info=el('span',undefined,'taskSettingInfo'),arrow=el('span','›','taskSettingArrow');arrow.setAttribute('aria-hidden','true');info.append(el('strong',title),el('small',summary));b.append(i,info,arrow);return b;
}
function scheduleDialog(task,kind,commit){
 const draft=JSON.parse(JSON.stringify(task)),{d,body,footer}=editorModal('定时设置',task.name||'任务监控与执行策略',false,'taskOptionDialog scheduleOptionDialog'+(kind==='unified'?' unifiedSettingDialog unifiedScheduleDialog':''));
 const source=planSourceEditor(draft),policy={...(draft.monitor||{})},global=cfg?.monitor||{},grid=el('div',undefined,'taskOptionGrid'),inputs=[];
 const card=(title,desc,node)=>{const x=el('section',undefined,'taskOptionCard');x.append(el('h3',title),el('p',desc,'muted'),node);return x;};
 body.append(card('执行方式','选择系统基础策略、系统全局策略、系统共享规则或手动设置时间。',source.wrap));
 if(kind==='sync'){
  for(const [key,label,def,min] of [['interval','轮询间隔（分钟）',60,5],['retry_count','失败重试次数（含首次）',3,1],['retry_interval','重试间隔（分钟）',10,1]]){
   const minutes=key!=='retry_count',display=v=>minutes?minuteValue(v):v,x=editorField(label,'number',policy[key]==null?'':display(policy[key]));x.i.min=String(display(min));x.i.step=minutes?'any':'1';x.i.placeholder='继承 '+display(global[key]??def);x.w.append(el('small','全局：'+display(global[key]??def),'muted'));grid.append(x.w);inputs.push({key,input:x.i,minutes});
  }
  const first=el('label',undefined,'field'),select=el('select');for(const [v,t] of [['inherit','继承全局'],['true','首次立即同步'],['false','首次仅建立基线']]){const o=el('option',t);o.value=v;select.append(o);}select.value=typeof policy.process_on_start==='boolean'?String(policy.process_on_start):'inherit';first.append(el('span','首次运行行为'),select);grid.append(first);
  const box=card('监控与重试','留空继承系统设置；使用计划时仍保留重试设置。',grid);const reset=button('恢复全局默认',()=>{for(const x of inputs)x.input.value='';select.value='inherit';});box.append(reset);body.append(box);
  draft.readMonitor=()=>{const result={};for(const x of inputs){if(x.input.value==='')continue;if(!x.input.checkValidity())throw Error('监控参数无效');result[x.key]=x.minutes?minuteSeconds(x.input.value):Number(x.input.value);}if(select.value!=='inherit')result.process_on_start=select.value==='true';return result;};
 }else if(kind==='unified'&&draft.mode!=='archive'){
  const x=editorField(draft.extra_peers?.length?'多端增量检查间隔（秒）':'增量检查间隔（秒）','number',draft.interval||30);x.i.min='2';x.i.max='86400';grid.append(x.w);body.append(card('实时监控','远程连接仍遵守最小检查间隔及异常退避保护。',grid));draft.readInterval=()=>{if(!x.i.checkValidity()||!x.i.value)throw Error('检查间隔无效');return Number(x.i.value);};
 }else if(kind==='dns')body.append(card('关联执行','使用系统基础策略时，继续按关联任务及延迟设置执行。',el('span',draft.linked_task||'未关联任务','muted')));
 const save=button(kind==='unified'?'完成':'保存设置',async()=>{save.disabled=true;try{const value=source.read();if(draft.readMonitor)value.monitor=draft.readMonitor();if(draft.readInterval)value.interval=draft.readInterval();if(kind!=='unified'&&value.plan_source==='global'&&!cfg.task_plan){cfg.task_plan=defaultSystemPlan();changed(true);}await commit(value);d.close();}finally{save.disabled=false;}},'primary');footer.append(save);
}
async function saveTaskOption(){if(!taskEditor)await ensureSaved();}
function taskMonitorPanel(task,kind='sync'){
 return taskSettingButton('定时设置',scheduleSummary(task,kind),()=>scheduleDialog(task,kind,async value=>{Object.assign(task,value);if(!value.plan)delete task.plan;if(value.monitor&&!Object.keys(value.monitor).length)delete task.monitor;changed(true);await saveTaskOption();(kind==='dns'?renderDnsTasks:renderTasks)();}),'◷');
}
function taskPlanPanel(task){return taskMonitorPanel(task,'dns');}
function outputDialog(task){
 const draft=JSON.parse(JSON.stringify(task)),table=['webdav_table','local_table'].includes(draft.sync_type),fields=fieldsFor(draft),{d,body,footer}=editorModal('输出组合',task.name||'测试来源数据并设置输出字段',false,'taskOptionDialog outputOptionDialog outputLayoutV122');
 const source=taskSamples.get(task);if(source&&source.sig===sourceSignature(task))taskSamples.set(draft,source);
 const sample=samplePanel(draft,true,task),mode=el('select'),rows=el('div',undefined,'outputRows'),structure=el('div',undefined,'outputPreview'),columnList=el('datalist');
 columnList.id='outputColumns'+Date.now().toString(36)+Math.random().toString(36).slice(2,6);
 function title(text,icon){const h=el('h3',undefined,'outputSectionTitle');h.append(el('span',icon,'outputSectionIcon'),el('span',text));return h;}
 const sourceCard=el('section',undefined,'taskOptionCard outputSourceCard'),sourceHead=el('div',undefined,'outputSourceHead');
 sourceHead.append(title('数据来源预览','▤'),sample.test);sourceCard.append(sourceHead,sample.result);
 const fieldCard=el('section',undefined,'taskOptionCard outputFieldCard'),fieldHead=el('div',undefined,'planSectionHead'),add=button('＋ 添加字段',()=>{fields.push({column:''});draw();sample.update();rows.lastElementChild?.querySelector('input')?.focus();},'primary');
 const convert=button('按表头匹配',()=>{const data=sample.getSample();if(!data)throw Error('请先读取数据来源');const next=selectorFromHeader(ip.i.value,data.header||[]),all=table&&mode.value==='all',cols=all?[]:fields.map(f=>selectorFromHeader(f.column,data.header||[]));draft.ip_column=next;ip.i.value=next;for(let i=0;i<cols.length;i++)fields[i].column=cols[i];taskSamples.set(draft,{sig:sourceSignature(draft),data});draw();sample.update();notice('已转换为表头匹配，请核对预览后保存组合。');});
 convert.disabled=!sample.getSample();
 const fieldActions=el('div',undefined,'actions outputHeaderActions');fieldActions.append(convert,add);
 fieldHead.append(title('自定义字段','▱'),fieldActions);fieldCard.append(fieldHead);
 const previewCard=el('section',undefined,'taskOptionCard outputPreviewCard');previewCard.append(title('输出顺序预览','☷'),structure,sample.preview);
 sample.onData(data=>{convert.disabled=!data;if(!data)return;columnList.replaceChildren();const headers=Array.from({length:Math.min(data.width||0,16384)},(_,i)=>data.header?.[i]||'');for(const [value,label] of selectorChoices(headers)){const option=el('option');option.value=value;option.label=label;columnList.append(option);}for(const input of fieldCard.querySelectorAll('input[list]'))input.title=selectorCaption(input.value,headers);});
 const config=el('div',undefined,'outputFieldConfig'),modeBox=el('div',undefined,'outputModeBox'),ipBox=el('div',undefined,'outputIpBox');
 function option(v,label){const o=el('option',label);o.value=v;mode.append(o);}
 if(table)option('all','复制全部数据（整行）');option('custom','自定义输出组合');mode.value=table?(draft.table_mode||'all'):'custom';
 mode.onchange=()=>{if(table)draft.table_mode=mode.value;draw();sample.update();};
 const modeLabel=el('label',undefined,'field');modeLabel.append(title('输出方式','⌘'),mode);modeBox.append(modeLabel);
 const ip=editorField('IP 列匹配','text',draft.ip_column??'A');ip.w.firstElementChild.replaceWith(title('IP 列匹配','◎'));ip.i.placeholder='表头:IP 地址 或 A';ip.i.setAttribute('list',columnList.id);
 ip.w.append(el('small','GitHub 文本同步、本地表格汇总和 WebDAV 表格汇总均支持智能匹配；多个别名用 | 分隔。','muted'));ipBox.append(ip.w);
 ip.i.oninput=()=>{const v=ip.i.value.trim();if(v===(draft.ip_column??'A'))return;draft.ip_column=v;sample.reset();drawPreview();};
 config.append(modeBox,ipBox);fieldCard.append(config);
 const fieldGrid=el('div',undefined,'outputFieldGrid'),header=el('div',undefined,'outputFieldHeader');for(const s of ['#','列号 / 表头','前缀','后缀','小数位','操作'])header.append(el('span',s));fieldGrid.append(header,rows);fieldCard.append(fieldGrid,columnList);
 function drawPreview(){
  structure.replaceChildren();if(table)structure.append(el('span','日期','outputChip fixed'));
  structure.append(el('span',ip.i.value.trim()?'IP ['+ip.i.value.trim()+']':'IP（未指定）','outputChip fixed'));
  if(table&&mode.value==='all')structure.append(el('span','源表其他列（原顺序）','outputChip'));
  else for(const f of fields)structure.append(el('span',(f.prefix||'')+'['+(String(f.column||'')||'?')+']'+(f.suffix||''),'outputChip'));
 }
 function draw(){
  const all=table&&mode.value==='all';rows.replaceChildren();fieldGrid.hidden=all;add.hidden=all;
  if(!all){
   fields.forEach((f,j)=>{
    const row=el('div',undefined,'outputFieldRow');row.append(el('span',String(j+1).padStart(2,'0'),'outputOrdinal'));
    for(const [k,label,type] of [['column','列名','text'],['prefix','前缀','text'],['suffix','后缀','text'],['decimals','小数位','number']]){
     const x=editorField(label,type,f[k]??'');if(k==='decimals'){x.i.min='0';x.i.max='10';}
     if(k==='column'){x.i.setAttribute('list',columnList.id);x.i.placeholder='表头:名称 或 A';x.i.title=selectorCaption(x.i.value,sample.getSample()?.header);}
     x.i.oninput=()=>{if(k==='decimals'){if(x.i.value==='')delete f[k];else f[k]=Number(x.i.value);}else f[k]=x.i.value;if(k==='column')x.i.title=selectorCaption(x.i.value,sample.getSample()?.header);drawPreview();sample.update();};row.append(x.w);
    }
    const actions=el('div',undefined,'outputFieldActions'),up=button('↑',()=>{[fields[j-1],fields[j]]=[fields[j],fields[j-1]];draw();sample.update();}),down=button('↓',()=>{[fields[j+1],fields[j]]=[fields[j],fields[j+1]];draw();sample.update();}),del=button('×',()=>{fields.splice(j,1);draw();sample.update();},'danger');
    up.disabled=j===0;down.disabled=j===fields.length-1;up.title='上移';down.title='下移';del.title='删除字段';del.setAttribute('aria-label','删除字段');actions.append(up,down,del);row.append(actions);rows.append(row);
   });
  }
  drawPreview();
 }
 body.append(sourceCard,fieldCard,previewCard);draw();
 const save=button('保存组合',async()=>{
  save.disabled=true;try{
   const ipColumn=normalizeColumnSelector(ip.i.value),dataHeader=sample.getSample()?.header,ipIndex=dataHeader?resolveColumnSelector(ipColumn,dataHeader):null;
   const all=table&&mode.value==='all';
   if(!all)for(const f of fields){const col=normalizeColumnSelector(f.column);const index=dataHeader?resolveColumnSelector(col,dataHeader):null;if(table&&(col===ipColumn||(dataHeader&&index===ipIndex)))throw Error('指定的 IP 列会自动输出，无需重复添加');if(f.decimals!=null&&(!Number.isInteger(f.decimals)||f.decimals<0||f.decimals>10))throw Error('小数位必须为 0 到 10 的整数');f.column=col;}
   task.ip_column=ipColumn;task.output_fields=fields;if(table)task.table_mode=mode.value;else task.field_separator=draft.field_separator??' ';
   const data=sample.getSample();if(data&&sourceSignature(draft)===sourceSignature(task))taskSamples.set(task,{sig:sourceSignature(task),data});
   changed();await saveTaskOption();renderTasks();d.close();
  }finally{save.disabled=false;}
 },'primary');
 footer.append(save);
}
function taskConfigCard(title,content){const card=el('section',undefined,'taskConfigCard');card.append(el('h3',title),content);return card;}
function taskRunProtectionSwitch(label,description,{warning=false}={}){
  const input=label.querySelector('input'),caption=label.querySelector('span'),info=el('span',undefined,'taskRunSwitchInfo'),title=el('strong',caption.textContent),detail=el('small',description);
  label.classList.add('taskRunSwitch');if(warning)label.classList.add('taskRunSwitchWarning');
  info.append(title,detail);label.replaceChildren(info,input);return label;
}
function taskRunProtectionSelect(field,description){
  const tile=el('div',undefined,'taskRunSelectTile'),info=el('div',undefined,'taskRunSelectInfo');
  info.append(field,el('small',description,'muted'));tile.append(taskRunIcon('conflict'),info);return tile;
}
function taskRunProtectionCard(settings,{checks=null,actions=null}={}){
  const content=el('div',undefined,'taskRunProtectionContent'),grid=el('div',undefined,'taskRunUnifiedGrid');
  grid.append(settings);if(checks){checks.classList.add('taskRunSwitchGrid');grid.append(checks);}content.append(grid);
  if(actions){actions.classList.add('taskRunActions');content.append(actions);}
  const card=taskConfigCard('运行与保护',content);card.classList.add('taskRunProtectionCard');return card;
}
// V1.8.12 — shared file manager for every source and target field.
// Shared desktop dialog window chrome. Native modal semantics and existing close/cancel logic are unchanged.

const mobileDialogs=matchMedia('(max-width:900px)');
function updateMobileDialogViewport(){
 const v=window.visualViewport,root=document.documentElement,mobile=mobileDialogs.matches;
 for(const [name,value] of [['--dialog-vh',mobile&&v?v.height:innerHeight],['--dialog-vtop',mobile&&v?v.offsetTop:0],['--dialog-vw',mobile&&v?v.width:innerWidth],['--dialog-vleft',mobile&&v?v.offsetLeft:0]]){const pixels=value+'px';if(root.style.getPropertyValue(name)!==pixels)root.style.setProperty(name,pixels);}
 const keyboard=mobile&&v&&Math.abs(v.scale-1)<.01&&innerHeight-v.height-v.offsetTop>100;
 root.toggleAttribute('data-mobile-keyboard',!!keyboard);
}
updateMobileDialogViewport();window.addEventListener('resize',updateMobileDialogViewport);window.visualViewport?.addEventListener('resize',updateMobileDialogViewport);window.visualViewport?.addEventListener('scroll',updateMobileDialogViewport);

// UI preferences are persisted separately from credentials and business configuration.
// Store only validated display settings, never form contents or command drafts.
const uiPrefsKey='ipsync.uiLayout.v1';
const systemPrefsKey='ipsync.systemPreferences.v1';
let uiWindowLayoutsLoaded=false,uiWindowLayoutsReady=Promise.resolve(),uiWindowLayoutFlushBusy=false,uiWindowLayoutFlushPromise=Promise.resolve();
const uiWindowLayoutPending=new Map();
const uiIsWindowLayoutKey=key=>/^(?:contentFit\.v\d+\.|viewportFit\.v\d+\.|dialog\.|fm\.window\.)/.test(String(key));
const systemFonts={default:'Inter,-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei","Noto Sans CJK SC",sans-serif',yahei:'"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif',system:'system-ui,-apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif',heiti:'"SimHei","Heiti SC","Noto Sans CJK SC",sans-serif',serif:'"Songti SC","SimSun","Noto Serif CJK SC",serif'};
const systemDefaults={font:'default',fontSize:14,editorFontSize:12,editorFontDefaultsRevision:1,gap:'default',radius:0,navWidth:0,pageSize:20,refreshSeconds:5,unifiedRefreshSeconds:3,rememberWindows:true,dialogMode:'fixed',largeWidth:1060,largeHeight:800,outputWidth:1060,outputHeight:760,workspaceWidth:960,workspaceHeight:680,mediumWidth:880,mediumHeight:650,normalWidth:680,normalHeight:520,fileWidth:960,fileHeight:660,windowDefaultsRevision:2,rememberTextarea:true,rememberPage:true,rememberView:true,startView:'overview',editorWrap:false,editorLineNumbers:true,fmDefaultView:'details',fmDefaultPane:'none',sshDefaultView:'details',sshDefaultPane:'none',rememberFileViews:true,rememberFileColumns:true,videoDefaultQuality:'auto',videoDefaultRate:'1',videoAutoAudioRepair:true,transferPageSize:30,recyclePageSize:30,transferDateRange:'all',visualWidth:940,visualHeight:720,audioWidth:760,audioHeight:620,transferWidth:960,transferHeight:650,diagnosticWidth:1100,diagnosticHeight:740};
const systemDialogGroups=[['large','大型任务','任务设置、万物同源、历史详情等'],['output','输出组合','同步任务输出字段及数据预览'],['workspace','工作区与选择器','文件选择、计划管理、任务分组'],['medium','中型工具','DNS 数据、服务器编辑、文件分享管理等'],['normal','普通设置','确认框、普通表单、定时设置等'],['file','文件编辑窗口','文本及表格编辑器的默认尺寸'],['visual','视频与图片预览','影音播放器和图片查看窗口'],['audio','音乐播放器','播放队列与音频控制窗口'],['transfer','文件传输与回收','传输中心、回收站及分享管理'],['diagnostic','系统诊断','当前主机检查和资源监控']];
// Previously saved preference objects include every default; migrate only values equal to the old built-in defaults.
const previousWindowDefaults={largeWidth:1360,largeHeight:960,outputWidth:1360,outputHeight:1100,workspaceWidth:1200,workspaceHeight:850,mediumWidth:1060,mediumHeight:800,normalWidth:900,normalHeight:720,fileWidth:1800,fileHeight:2400};
function validPageSize(n){return Number.isInteger(n)&&n>=1&&n<=1000;}
function pageSizeOptions(value){const choices=[5,10,15,20,50,100];if(validPageSize(value)&&!choices.includes(value))choices.push(value);return choices.sort((a,b)=>a-b);}
function normalizeSystemPreferences(raw){
 const p={...systemDefaults};if(!raw||typeof raw!=='object'||Array.isArray(raw))return p;
 if(Object.hasOwn(systemFonts,raw.font))p.font=raw.font;
 if(Number.isInteger(raw.fontSize)&&raw.fontSize>=12&&raw.fontSize<=20)p.fontSize=raw.fontSize;
 if(['default','compact','relaxed'].includes(raw.gap))p.gap=raw.gap;
 if(Number.isInteger(raw.editorFontSize)&&raw.editorFontSize>=11&&raw.editorFontSize<=22)p.editorFontSize=raw.editorFontDefaultsRevision!==1&&raw.editorFontSize===14?12:raw.editorFontSize;
 if([0,6,10,14,18].includes(raw.radius))p.radius=raw.radius;
 if([0,218,240,260,280,300].includes(raw.navWidth))p.navWidth=raw.navWidth;
 if([3,5,10,15,30,60].includes(raw.unifiedRefreshSeconds))p.unifiedRefreshSeconds=raw.unifiedRefreshSeconds;
 if(validPageSize(raw.pageSize))p.pageSize=raw.pageSize;
 if([3,5,10,15,30,60].includes(raw.refreshSeconds))p.refreshSeconds=raw.refreshSeconds;
 for(const k of ['rememberWindows','rememberTextarea','rememberPage','rememberView','editorWrap','editorLineNumbers','rememberFileViews','rememberFileColumns','videoAutoAudioRepair'])if(typeof raw[k]==='boolean')p[k]=raw[k];
 for(const k of ['fmDefaultView','sshDefaultView'])if(['xl','large','medium','small','list','details','tiles','content'].includes(raw[k]))p[k]=raw[k];
 for(const k of ['fmDefaultPane','sshDefaultPane'])if(['none','details','preview'].includes(raw[k]))p[k]=raw[k];
 if(['auto','original'].includes(raw.videoDefaultQuality))p.videoDefaultQuality=raw.videoDefaultQuality;
 if(['0.5','0.75','1','1.25','1.5','2'].includes(raw.videoDefaultRate))p.videoDefaultRate=raw.videoDefaultRate;
 for(const k of ['transferPageSize','recyclePageSize'])if([10,20,30,50,100].includes(raw[k]))p[k]=raw[k];
 if(['all','1','7','15','30'].includes(raw.transferDateRange))p.transferDateRange=raw.transferDateRange;
 if(Object.hasOwn(titles,normalizeView(raw.startView)))p.startView=normalizeView(raw.startView);
 p.dialogMode='fixed'; // Old automatic sizing preferences no longer apply.
 for(const [k] of systemDialogGroups)for(const axis of ['Width','Height']){const key=k+axis,n=raw[key];if(Number.isInteger(n)&&n>=320&&n<=2400&&(raw.windowDefaultsRevision===2||n!==previousWindowDefaults[key]))p[key]=n;}
 return p;
}
function readSystemPreferences(){try{return normalizeSystemPreferences(JSON.parse(localStorage.getItem(systemPrefsKey)||'{}'));}catch(_){return {...systemDefaults};}}
function applySystemPreferences(){
 const p=readSystemPreferences(),root=document.documentElement;
 root.style.setProperty('--system-font-family',systemFonts[p.font]);root.style.setProperty('--system-font-scale',String(p.fontSize/14));
 root.dataset.systemDensity=p.gap;root.dataset.systemDialogMode=p.dialogMode;if(typeof scheduleTaskPagination==='function')scheduleTaskPagination();
 for(const [key,value] of [['--system-card-radius',p.radius],['--card-radius',p.radius],['--system-nav-width',p.navWidth]]){if(value)root.style.setProperty(key,value+'px');else root.style.removeProperty(key);}
 for(const [k] of systemDialogGroups)for(const axis of ['Width','Height']){const n=p[k+axis],key='--system-dialog-'+k+'-'+axis.toLowerCase();root.style.setProperty(key,n+'px');const custom=key+'-custom';if(n!==systemDefaults[k+axis])root.style.setProperty(custom,n+'px');else root.style.removeProperty(custom);}
}
// The authenticated server owns display preferences. Browser storage is a cache and legacy migration source only.
const displayPendingKey='ipsync.displayPending.v1';
const fmViewModes={xl:'超大图标',large:'大图标',medium:'中图标',small:'小图标',list:'列表',details:'详细信息',tiles:'平铺',content:'内容'};
const displayMediaKeys=['fm.video.settings','mediaPlaybackMode','imagePlaybackMode'];
const displayColumnKey=key=>/^(?:fm\.files\.\d+|ssh\.files)\.columnWidths$/.test(key);
function videoPreferences(raw={}){return {mirror:raw?.mirror===true,loop:['none','single','list'].includes(raw?.loop)?raw.loop:'none',autoNext:raw?.loop==='list'||raw?.autoNext===true,ratio:['auto','4:3','16:9'].includes(raw?.ratio)?raw.ratio:'auto',buffer:raw?.buffer!==false};}
const displayLayoutKey=key=>displayMediaKeys.includes(key)||displayColumnKey(key)||/^(?:fm\.files\.\d+|ssh\.files)\.(?:view|pane)$/.test(key)||/^(?:pageSize|page|textarea|systemPrefs\.fold|panel\.tasks|panel\.settings)\.[A-Za-z0-9._-]{1,180}$/.test(key)||/^[A-Za-z0-9._-]{1,180}\.sort$/.test(key)||/^fm\.[A-Za-z0-9._-]{1,180}\.expanded$/.test(key)||['terminal.page','terminal.actions','terminal.moreKeys','terminal.filesHidden.mobile','terminal.filesHidden.desktop','fm.actions','quality.detailPageSize','audioQueue.mode'].includes(key);
function validDisplayLayout(k,v){
 if(!displayLayoutKey(k))return false;
 if(k==='fm.video.settings')return !!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===5&&Object.keys(videoPreferences(v)).every(key=>Object.hasOwn(v,key)&&v[key]===videoPreferences(v)[key]);
 if(['mediaPlaybackMode','imagePlaybackMode'].includes(k))return ['auto','direct','openlist','relay'].includes(v);
 if(displayColumnKey(k))return v===null||Array.isArray(v)&&v.length===(k.startsWith('ssh.')?7:6)&&v.every(n=>Number.isInteger(n)&&n>=20&&n<=2400);
 if(k.startsWith('pageSize.')||k==='quality.detailPageSize')return validPageSize(v);
 if(k.startsWith('page.'))return Number.isInteger(v)&&v>0&&v<=1000000;
 if(k.startsWith('textarea.'))return !!v&&Number.isFinite(v.height)&&v.height>=40&&v.height<=16000;
 if(k.endsWith('.view'))return Object.hasOwn(fmViewModes,v);
 if(k.endsWith('.pane'))return ['none','details','preview'].includes(v);
 if(k.endsWith('.sort'))return !!v&&typeof v.sort==='string'&&v.sort.length<=100&&typeof v.asc==='boolean';
 if(k==='terminal.page')return ['main','hosts','commands','settings'].includes(v);
 if(k==='audioQueue.mode')return ['sequence','shuffle'].includes(v);
 return typeof v==='boolean';
}
const displaySystemKey=key=>Object.hasOwn(systemDefaults,key)&&!['dialogMode','windowDefaultsRevision','editorFontDefaultsRevision'].includes(key);
const displaySpecialKeys={theme:'ip-sync-theme',palette:'ipsync.themePalette',navPinned:'ipsync.navPinned',navFloatPosition:'ipsync.navFloatPosition',qualityRankSize:'ipsync.qualityRankSize',collapseSync:'ipsync.collapse.syncStatusGroup',collapseDns:'ipsync.collapse.dnsStatusGroup'};
let displayLoaded=false,displayWriting=false,displayRetry=0,displayFlight=Promise.resolve(),displayPending={},displaySaveError='';
try{const saved=JSON.parse(localStorage.getItem(displayPendingKey)||'{}');if(saved&&typeof saved==='object'&&!Array.isArray(saved))displayPending=saved;}catch(_){}
function cacheDisplayPending(){try{localStorage.setItem(displayPendingKey,JSON.stringify(displayPending));}catch(_){}}
function queueDisplayPreferences(changes){Object.assign(displayPending,changes);cacheDisplayPending();if(displayLoaded)flushDisplayPreferences();}
function flushDisplayPreferences(){
 if(!displayLoaded||displayWriting||!Object.keys(displayPending).length)return displayFlight;
 clearTimeout(displayRetry);displayWriting=true;let failed=false;
 displayFlight=(async()=>{while(Object.keys(displayPending).length){
   const batch={...displayPending};
   try{await api('/api/ui-preferences',{action:'save',changes:batch});displaySaveError='';}
   catch(e){displaySaveError=e.message||'保存失败';failed=true;displayRetry=setTimeout(flushDisplayPreferences,5000);break;}
   for(const [k,v] of Object.entries(batch))if(JSON.stringify(displayPending[k])===JSON.stringify(v))delete displayPending[k];
   cacheDisplayPending();
 }})().finally(()=>{displayWriting=false;spacingStatusUpdate();if(!failed&&Object.keys(displayPending).length)flushDisplayPreferences();});
 return displayFlight;
}
function legacyDisplayPreferences(source=null){
 const get=k=>source?source[k]??null:localStorage.getItem(k),result={};
 let raw={};try{raw=JSON.parse(get(systemPrefsKey)||'{}');}catch(_){}
 const p=normalizeSystemPreferences(raw);
 for(const k of Object.keys(p))if(displaySystemKey(k)&&(source?Object.hasOwn(raw,k):p[k]!==systemDefaults[k]))result[k]=p[k];
 try{
  const theme=get(displaySpecialKeys.theme),palette=get(displaySpecialKeys.palette),pinned=get(displaySpecialKeys.navPinned);
  if(theme==='dark'||source&&theme==='light')result.theme=theme;
  if(['lavender','mint','peach','classic'].includes(palette)||source&&palette==='aurora')result.palette=palette;
  if(pinned==='false'||source&&pinned==='true')result.navPinned=pinned==='true';
  const pos=JSON.parse(get(displaySpecialKeys.navFloatPosition)||'null');
  if(pos&&Number.isFinite(pos.x)&&Number.isFinite(pos.y)&&Math.abs(pos.x)<=16000&&Math.abs(pos.y)<=16000)result.navFloatPosition={x:pos.x,y:pos.y};
  const rank=get(displaySpecialKeys.qualityRankSize);if(['auto','5','10','20','50','100'].includes(rank))result.qualityRankSize=rank;
  for(const k of ['collapseSync','collapseDns']){const value=get(displaySpecialKeys[k]);if(['true','false'].includes(value))result[k]=value==='true';}
 }catch(_){}
 let layout={};try{layout=JSON.parse(get(uiPrefsKey)||'{}')||{};}catch(_){}
 if(layout['fm.video.settings'])layout['fm.video.settings']=videoPreferences(layout['fm.video.settings']);
 for(const [legacy,key] of [['ipsync.mediaPlaybackMode','mediaPlaybackMode'],['ipsync.imagePlaybackMode','imagePlaybackMode']]){const v=get(legacy);if(['auto','direct','openlist','relay'].includes(v)&&!Object.hasOwn(layout,key))layout[key]=v;}
 for(const [k,v] of Object.entries(layout))if(validDisplayLayout(k,v))result[k]=k.startsWith('textarea.')?{height:v.height}:k.endsWith('.sort')?{sort:v.sort,asc:v.asc}:v;
 for(const k of (source?Object.keys(source):Object.keys(localStorage)))if(k.startsWith('ipsync.pageSize.')){const n=Number(get(k)),key='pageSize.'+k.slice('ipsync.pageSize.'.length);if(validPageSize(n)&&!Object.hasOwn(result,key))result[key]=n;}
 return result;
}
function terminalPreferenceParts(raw){
 const settings={},functions={},bounds={fontSize:[10,24],scrollback:[100,50000],ratio:[30,80],lineHeight:[1,2],letterSpacing:[-1,5],scrollSensitivity:[1,20]};
 if(!raw||typeof raw!=='object'||Array.isArray(raw))return {};
 for(const [k,v] of Object.entries(raw)){
  let valid=false;
  if(Object.hasOwn(bounds,k)){const [min,max]=bounds[k];valid=Number.isFinite(v)&&v>=min&&v<=max&&(!['fontSize','scrollback'].includes(k)||Number.isInteger(v));}
  else if(k==='cursorStyle')valid=['block','underline','bar'].includes(v);
  else if(k==='theme')valid=['black','white','tango','solarized','dracula','nord','monokai','custom'].includes(v);
  else if(['light','cursorBlink','autoConnect','shortcut'].includes(k))valid=typeof v==='boolean';
  else if(['background','foreground','cursorColor'].includes(k))valid=typeof v==='string'&&/^#[0-9a-f]{6}$/i.test(v);
  else if(k==='fontFamily'||k==='defaultHost')valid=typeof v==='string'&&v.length<=(k==='fontFamily'?160:128);
  if(valid)(['ratio','defaultHost','autoConnect','shortcut'].includes(k)?functions:settings)[k]=v;
 }
 return {...(Object.keys(settings).length?{terminalPrefs:settings}:{}),...(Object.keys(functions).length?{terminalFunctions:functions}:{})};
}
function legacyTerminalPreferences(){try{return terminalPreferenceParts(JSON.parse(localStorage.getItem('ipsync.terminalPrefs')||'{}'));}catch(_){return {};}}
function applySharedDisplayPreferences(values){
 spacingAccept(values);
 const p={...systemDefaults},layout=readSystemLayout();
 for(const k of Object.keys(layout))if(displayLayoutKey(k))delete layout[k];
 for(const [k,v] of Object.entries(values)){if(displaySystemKey(k))p[k]=v;else if(displayLayoutKey(k))layout[k]=v;}
 localStorage.setItem(systemPrefsKey,JSON.stringify(normalizeSystemPreferences(p)));
 localStorage.setItem(uiPrefsKey,JSON.stringify(layout));for(const k of ['ipsync.mediaPlaybackMode','ipsync.imagePlaybackMode'])localStorage.removeItem(k);
 for(const k of Object.keys(localStorage))if(k.startsWith('ipsync.pageSize.'))localStorage.removeItem(k);
 for(const [k,storage] of Object.entries(displaySpecialKeys)){if(Object.hasOwn(values,k))localStorage.setItem(storage,k==='navFloatPosition'?JSON.stringify(values[k]):String(values[k]));else localStorage.removeItem(storage);}
 if(Object.hasOwn(values,'terminalPrefs')||Object.hasOwn(values,'terminalFunctions'))localStorage.setItem('ipsync.terminalPrefs',JSON.stringify({...values.terminalPrefs,...values.terminalFunctions}));
 theme(values.theme==='dark',false);applyPalette(values.palette||'aurora',false);navPinned=values.navPinned!==false;applySystemPreferences();drawNavigation();
 qualityRankSize=values.qualityRankSize||'auto';scheduleQualityRank();
 window.dispatchEvent(new Event('ipSharedDisplayLoaded'));
 if(activeView==='settings'&&activeSetting==='advanced')renderSystemPreferences();
}
async function loadDisplayPreferences(){
 try{
  let migrateEditorFont=false;try{const old=JSON.parse(localStorage.getItem(systemPrefsKey)||'{}');migrateEditorFont=old.editorFontSize===14&&old.editorFontDefaultsRevision!==1;}catch(_){}
  const legacy=legacyDisplayPreferences();let response=await api('/api/ui-preferences');
  if(response.settings===null&&Object.keys(legacy).length)response=await api('/api/ui-preferences',{action:'initialize',settings:legacy});
  if(!response.settings?.extrasInitialized){const extras=Object.fromEntries(Object.entries(legacy).filter(([k])=>['qualityRankSize','collapseSync','collapseDns','quality.detailPageSize','audioQueue.mode','fm.actions'].includes(k)||k.startsWith('panel.')||k.startsWith('terminal.')||k.endsWith('.sort')||k.endsWith('.expanded')||/^(?:fm\.files\.\d+|ssh\.files)\.(?:view|pane)$/.test(k)));if(Object.keys(extras).length)response=await api('/api/ui-preferences',{action:'initialize_extras',changes:extras});}
  const terminal=legacyTerminalPreferences(),missing=Object.fromEntries(Object.entries(terminal).filter(([k])=>!Object.hasOwn(response.settings||{},k)));
  if(Object.keys(missing).length)response=await api('/api/ui-preferences',{action:'initialize_terminal',changes:missing});
  const media=Object.fromEntries(Object.entries(legacy).filter(([k,v])=>(displayMediaKeys.includes(k)||displayColumnKey(k))&&v!==null&&!Object.hasOwn(response.settings||{},k)));if(Object.keys(media).length)response=await api('/api/ui-preferences',{action:'initialize_media',changes:media});
  if(migrateEditorFont&&response.settings?.editorFontSize===14&&!Object.hasOwn(displayPending,'editorFontSize')){await api('/api/ui-preferences',{action:'save',changes:{editorFontSize:12}});response.settings={...response.settings,editorFontSize:12};}
  if(response.settings!==null&&response.settings&&typeof response.settings==='object')applySharedDisplayPreferences({...response.settings,...displayPending});else {spacingAccept({...spacingRead(),...displayPending});spacingRefresh();}
 }catch(e){notice('界面偏好暂未同步：'+e.message,true);}
 finally{displayLoaded=true;flushDisplayPreferences();}
}
async function resetSharedDisplay(action){
 await displayPreferencesReady;await flushDisplayPreferences();
 if(Object.keys(displayPending).length)throw Error('界面偏好尚未保存，请检查网络后重试');
 await api('/api/ui-preferences',{action});
}
function saveSystemPreference(key,value){const p=normalizeSystemPreferences({...readSystemPreferences(),[key]:value});localStorage.setItem(systemPrefsKey,JSON.stringify(p));applySystemPreferences();queueDisplayPreferences({[key]:p[key]});}
function readSystemLayout(){try{const old=JSON.parse(localStorage.getItem(uiPrefsKey)||'{}');return old&&typeof old==='object'&&!Array.isArray(old)?old:{};}catch(_){return {};}}
async function clearSystemLayout(onlyWindows=false){
 try{if(!uiWindowLayoutsLoaded)await uiWindowLayoutsReady;await uiWindowLayoutFlushPromise;}catch(_){}
 uiWindowLayoutPending.clear();
 const old=readSystemLayout();
 if(onlyWindows){for(const k of Object.keys(old))if(uiIsWindowLayoutKey(k))delete old[k];localStorage.setItem(uiPrefsKey,JSON.stringify(old));}
 else localStorage.removeItem(uiPrefsKey);
 try{await api('/api/ui-layout',{action:'clear'});}catch(_){}
}
function syncSystemPreferenceControls(){const root=$('systemPreferences');if(!root||root.hidden)return;const themeControl=root.querySelector('[data-system-pref="theme"]'),paletteControl=root.querySelector('[data-system-pref="palette"]');if(themeControl)themeControl.value=document.documentElement.dataset.theme||'light';if(paletteControl)paletteControl.value=document.documentElement.dataset.palette||'aurora';}
let systemPreferenceSections=[];
window.addEventListener('ipHelpReady',()=>{if(activeView==='settings'&&activeSetting==='advanced'&&!$('systemPreferences').hidden)renderSystemPreferences();if(activeView==='settings'&&activeSetting==='help'&&!$('helpPreferences').hidden)renderHelpPreferences();});
function renderSystemPreferences(){
 const mount=$('systemPreferences'),p=readSystemPreferences();mount.replaceChildren();const sections=[];systemPreferenceSections=sections;
 function fold(panel,heading,body,key){const id='system-pref-'+key;body.id=id;const b=button('',()=>set(body.hidden),'secondary systemPrefFold'),label=el('span','','systemPrefFoldLabel'),arrow=el('span','','systemPrefFoldArrow');b.type='button';arrow.setAttribute('aria-hidden','true');b.append(label,arrow);b.setAttribute('aria-controls',id);heading.append(b);function set(expanded,remember=true){body.hidden=!expanded;panel.classList.toggle('systemPrefCollapsed',!expanded);label.textContent=expanded?'收起':'展开';b.setAttribute('aria-expanded',String(expanded));if(remember)uiRemember('systemPrefs.fold.'+key,expanded);}set(uiPreference('systemPrefs.fold.'+key,true)!==false,false);sections.push(set);}
 function card(title,desc,key){const panel=el('section',undefined,'panel systemPrefCard'),heading=el('div',undefined,'systemPrefHeading'),intro=el('div',undefined,'systemPrefIntro'),body=el('div',undefined,'systemPrefBody'),grid=el('div',undefined,'systemPrefGrid');intro.append(el('h3',title),el('p',desc,'muted'));heading.append(intro);body.append(grid);panel.append(heading,body);panel.id='help-category-'+key;mount.append(panel);fold(panel,heading,body,key);
  return {card:body,grid};}
 const backup=$('advancedPanel');backup.querySelector('.systemPrefBackupHeading')?.remove();const backupBody=backup.querySelector('.systemPrefBackupBody')||el('div',undefined,'systemPrefBackupBody');if(!backupBody.isConnected){backupBody.append(...backup.children);backup.append(backupBody);}const backupHead=el('div',undefined,'systemPrefHeading systemPrefBackupHeading'),backupIntro=el('div',undefined,'systemPrefIntro');backupIntro.append(el('h3','配置备份与 JSON 编辑'),el('p','导入、导出和原始配置管理。','muted'));backupHead.append(backupIntro);backup.prepend(backupHead);fold(backup,backupHead,backupBody,'backup');
 function select(label,desc,options,value,change){const w=el('label',undefined,'systemPrefField'),s=el('select');for(const [v,t] of options){const o=el('option',t);o.value=String(v);s.append(o);}s.value=String(value);if(label==='明暗模式')s.dataset.systemPref='theme';if(label==='主题配色')s.dataset.systemPref='palette';s.addEventListener('change',()=>{try{change(s.value);}catch(e){fail(e);renderSystemPreferences();}});w.append(el('strong',label),s,el('small',desc,'muted'));return w;}
 function toggle(label,desc,value,change){const w=el('label',undefined,'systemPrefToggle'),info=el('div'),x=el('input');x.type='checkbox';x.className='switchControl';x.setAttribute('role','switch');x.checked=value;info.append(el('strong',label),el('small',desc,'muted'));w.append(info,x);x.addEventListener('change',()=>{try{change(x.checked);}catch(e){fail(e);renderSystemPreferences();}});return w;}
 const appearance=card('外观与字体','调整系统页面的文字与配色，设置即时生效。','appearance');
 appearance.grid.append(select('系统字体','字体使用设备已有字体，不会额外下载。',[['default','默认字体'],['yahei','微软雅黑 / 苹方'],['system','系统原生字体'],['heiti','黑体'],['serif','宋体']],p.font,v=>saveSystemPreference('font',v)),select('字体大小','基准字号，其他文字按比例缩放。',Array.from({length:9},(_,i)=>[i+12,(i+12)+' px'+(i===2?'（默认）':'')]),p.fontSize,v=>saveSystemPreference('fontSize',Number(v))),select('明暗模式','与侧栏主题按钮同步。',[['light','浅色'],['dark','深色']],document.documentElement.dataset.theme,v=>theme(v==='dark')),select('主题配色','与全局主题按钮同步。',themePalettes.map(x=>[x.id,x.name]),document.documentElement.dataset.palette,v=>{if(v==='deep-space')theme(true);applyPalette(v);}),select('界面间距','调整卡片与模块之间的间距。',[['default','默认'],['compact','紧凑'],['relaxed','宽松']],p.gap,v=>saveSystemPreference('gap',v)));
 appearance.grid.append(select('卡片圆角','统一页面模块与卡片的边角风格。',[[0,'跟随主题'],[6,'小圆角 · 6 px'],[10,'标准 · 10 px'],[14,'柔和 · 14 px'],[18,'大圆角 · 18 px']],p.radius,v=>saveSystemPreference('radius',Number(v))),select('文件编辑器字号','文本文件编辑器的初始字号，独立于系统文字；仍可在编辑器内缩放。',Array.from({length:12},(_,i)=>[i+11,(i+11)+' px'+(i===1?'（默认）':'')]),p.editorFontSize,v=>saveSystemPreference('editorFontSize',Number(v))));
 const windows=card('弹窗与窗口','以下为各类弹窗默认尺寸（像素），受屏幕空间与专用弹窗限制；可手动缩放并记忆尺寸。','windows');
 windows.grid.append(toggle('记忆手动窗口尺寸','关闭后，下次打开弹窗使用默认尺寸。',p.rememberWindows,v=>saveSystemPreference('rememberWindows',v)),toggle('记忆文本输入框尺寸','记忆可手动调整的多行文本框高度。',p.rememberTextarea,v=>saveSystemPreference('rememberTextarea',v)));
 const sizeGrid=el('div',undefined,'systemPrefSizes');
 for(const [key,title,desc] of systemDialogGroups){const row=el('div',undefined,'systemPrefSizeRow'),info=el('div');info.append(el('strong',title),el('small',desc,'muted'));row.append(info);for(const [axis,label] of [['Width','宽度'],['Height','高度']]){const w=el('label',undefined,'systemPrefField'),n=el('input');n.type='number';n.min='320';n.max='2400';n.step='1';n.value=String(p[key+axis]);n.title='程序默认：'+systemDefaults[key+axis]+' px';n.addEventListener('change',()=>{const v=Number(n.value);if(!Number.isInteger(v)||v<320||v>2400){notice('尺寸请输入 320–2400 像素。',true);n.value=String(readSystemPreferences()[key+axis]);return;}try{saveSystemPreference(key+axis,v);}catch(e){fail(e);}});w.append(el('span',label+' (px)'),n);row.append(w);}sizeGrid.append(row);}
 windows.card.append(sizeGrid);
 const wa=el('div',undefined,'actions systemPrefActions');wa.append(button('清除已记忆的窗口尺寸',async()=>{if(await uiConfirm('清除手动调整过的弹窗尺寸和位置？不影响其他设置。',{title:'恢复窗口尺寸',confirmText:'清除'})){await clearSystemLayout(true);notice('窗口尺寸缓存已清除，下次打开时生效。');}}));wa.append(button('恢复默认窗口尺寸',()=>{const values=readSystemPreferences();for(const [k] of systemDialogGroups)for(const a of ['Width','Height'])values[k+a]=systemDefaults[k+a];localStorage.setItem(systemPrefsKey,JSON.stringify(values));applySystemPreferences();queueDisplayPreferences(Object.fromEntries(systemDialogGroups.flatMap(([k])=>['Width','Height'].map(a=>[k+a,values[k+a]]))));renderSystemPreferences();notice('已恢复默认窗口尺寸。');}));windows.card.append(wa);
 const layout=card('导航与分页','集中管理常用界面布局和列表显示。','navigation');
 layout.grid.append(toggle('固定左侧导航栏','电脑端固定显示导航，移动端仍为抽屉模式。',navPinned,v=>{setNavPinned(v);navDrawerOpen=false;drawNavigation();}),(()=>{const w=el('label',undefined,'systemPrefField'),s=el('select');w.append(el('strong','默认每页数量'),bindPageSizeSelect(s,p.pageSize,v=>saveSystemPreference('pageSize',v),' 条 / 页'),el('small','适用于可手动分页的列表；独立分页及界面布局中的自动分页优先。','muted'));return w;})());
 layout.grid.append(select('电脑端导航栏宽度','固定或浮动导航均适用；移动端不变。',[[0,'默认宽度'],...([218,240,260,280,300].map(v=>[v,v+' px']))],p.navWidth,v=>saveSystemPreference('navWidth',Number(v))));
 layout.grid.append(toggle('记忆上次访问页面','重新打开时优先返回上次页面；关闭时使用默认启动页面。',p.rememberView,v=>saveSystemPreference('rememberView',v)),select('默认启动页面','未记忆页面时使用。',Object.entries(titles),p.startView,v=>saveSystemPreference('startView',v)),toggle('记忆列表页码','关闭后重新打开时从第 1 页开始，独立每页数量不受影响。',p.rememberPage,v=>saveSystemPreference('rememberPage',v)));
 const la=el('div',undefined,'actions systemPrefActions');la.append(button('统一应用默认分页',async()=>{if(!await uiConfirm('将所有已记忆的列表分页设置恢复为当前默认每页数量？',{title:'恢复分页',confirmText:'应用'}))return;await ensureSaved();await resetSharedDisplay('clear_pages');const old=readSystemLayout();for(const k of Object.keys(old))if(/^(pageSize|page)\./.test(k))delete old[k];localStorage.setItem(uiPrefsKey,JSON.stringify(old));for(const k of Object.keys(localStorage))if(k.startsWith('ipsync.pageSize.'))localStorage.removeItem(k);location.reload();}));layout.card.append(la);
 const files=card('文件管理与终端文件','分别设置文件管理和在线终端文件的初始视图，手动调整的列宽仅在电脑端使用。','files');
 const modes=Object.entries(fmViewModes),panes=[['none','不显示'],['details','详细信息'],['preview','文件预览']],updateFiles=(key,value)=>{saveSystemPreference(key,value);window.dispatchEvent(new Event('ipSharedDisplayLoaded'));};
 files.grid.append(select('文件管理默认查看方式','新窗口未保存个人视图时使用。',modes,p.fmDefaultView,v=>updateFiles('fmDefaultView',v)),select('文件管理默认窗格','选择默认显示内容。',panes,p.fmDefaultPane,v=>updateFiles('fmDefaultPane',v)),select('在线终端默认查看方式','独立于文件管理的 SSH 文件列表。',modes,p.sshDefaultView,v=>updateFiles('sshDefaultView',v)),select('在线终端默认窗格','终端文件列表的侧栏预览或详情。',panes,p.sshDefaultPane,v=>updateFiles('sshDefaultPane',v)),toggle('记忆各文件窗口查看方式','关闭后新窗口使用上面设置的默认查看方式与窗格。',p.rememberFileViews,v=>updateFiles('rememberFileViews',v)),toggle('记忆文件表格列宽','保留电脑端拖动的列宽；手机端仍自动适配。',p.rememberFileColumns,v=>updateFiles('rememberFileColumns',v)));
 const fileActions=el('div',undefined,'actions systemPrefActions');
 async function resetFileLayout(columns){if(!await uiConfirm(columns?'清除文件管理及在线终端保存的列宽？':'清除文件窗口独立的查看方式与窗格？',{title:'恢复文件列表布局',confirmText:'恢复默认'}))return;await resetSharedDisplay(columns?'clear_file_columns':'clear_file_views');const old=readSystemLayout();for(const k of Object.keys(old))if(columns?displayColumnKey(k):/^(?:fm\.files\.\d+|ssh\.files)\.(?:view|pane)$/.test(k))delete old[k];localStorage.setItem(uiPrefsKey,JSON.stringify(old));window.dispatchEvent(new Event('ipSharedDisplayLoaded'));notice('文件列表布局已恢复默认。');}
 fileActions.append(button('恢复所有文件列宽',()=>resetFileLayout(true)),button('恢复文件查看方式',()=>resetFileLayout(false)));files.card.append(fileActions);
 const media=card('影音播放与图片预览','原画优先，兼容音轨和流式封装按实际媒体能力处理。以下设置与播放器内的选项同步。','media');
 const video=videoPreferences(uiPreference('fm.video.settings',{})),saveVideo=(key,value)=>{video[key]=value;if(key==='loop'&&value==='list')video.autoNext=true;if(key==='autoNext'&&!value&&video.loop==='list')video.loop='none';uiRemember('fm.video.settings',videoPreferences(video));renderSystemPreferences();};
 const routes=[['auto','智能线路'],['direct','网盘直连'],['openlist','OpenList 中转'],['relay','IP Sync 中转']];
 media.grid.append(select('默认影音播放线路','实际线路不可用时视频可退回 IP Sync 中转。',routes,fmPlaybackMode(),v=>uiRemember('mediaPlaybackMode',v)),select('默认图片查看线路','存储类型不支持时使用智能线路。',routes,fmPlaybackMode('ipsync.imagePlaybackMode'),v=>uiRemember('imagePlaybackMode',v)),select('默认视频画质','自动优先原画，仅不兼容时处理；原画不自动转码。',[['auto','自动'],['original','原画']],p.videoDefaultQuality,v=>saveSystemPreference('videoDefaultQuality',v)),select('默认播放倍速','新打开的视频使用此倍速。',['0.5','0.75','1','1.25','1.5','2'].map(v=>[v,v+'×']),p.videoDefaultRate,v=>saveSystemPreference('videoDefaultRate',v)),select('视频循环方式','与视频播放设置中的单集或列表循环同步。',[['none','不循环'],['single','单集循环'],['list','列表循环']],video.loop,v=>saveVideo('loop',v)),toggle('播完自动切集','列表循环开启时自动切集。',video.autoNext,v=>saveVideo('autoNext',v)),select('视频画面比例','选择原始比例或强制显示比例。',[['auto','自动'],['4:3','4:3'],['16:9','16:9']],video.ratio,v=>saveVideo('ratio',v)),toggle('镜像画面','默认水平翻转画面，不修改原视频。',video.mirror,v=>saveVideo('mirror',v)),toggle('显示缓冲进度','控制进度条中的缓存标记，不关闭预缓存。',video.buffer,v=>saveVideo('buffer',v)),toggle('自动识别并兼容音轨','自动检测原画无声情况；可关闭并在播放器手动启用声音兼容。',p.videoAutoAudioRepair,v=>saveSystemPreference('videoAutoAudioRepair',v)),select('音乐默认播放顺序','与音乐播放队列同步。',[['sequence','顺序播放'],['shuffle','随机播放']],uiPreference('audioQueue.mode','sequence'),v=>uiRemember('audioQueue.mode',v)));
 media.card.append(el('p','原画中转目标预缓存约 2 分钟，流式兼容前后各约 3 分钟，实际受浏览器内存、网速和文件索引限制。','muted'));
 const transfer=card('传输中心与回收站','设置统一列表分页与传输历史默认筛选。只改变显示，不修改后台任务及回收数据。','transfer');
 const counts=[10,20,30,50,100].map(n=>[n,n+' 条 / 页']);
 transfer.grid.append(select('传输中心每页数量','下次打开传输中心生效。',counts,p.transferPageSize,v=>saveSystemPreference('transferPageSize',Number(v))),select('回收站每页数量','下次打开回收站生效。',counts,p.recyclePageSize,v=>saveSystemPreference('recyclePageSize',Number(v))),select('传输中心默认日期','按任务创建时间筛选。',[['all','全部日期'],...['1','7','15','30'].map(n=>[n,'最近 '+n+' 天'])],p.transferDateRange,v=>saveSystemPreference('transferDateRange',v)));
 const editor=card('文件编辑体验','应用于内置文本编辑器；不改变 Office 或在线终端配置。','editor');editor.grid.append(toggle('长行自动换行','新打开的文本文件中启用自动换行。',p.editorWrap,v=>saveSystemPreference('editorWrap',v)),toggle('显示代码行号','新打开的专业代码编辑器显示行号。',p.editorLineNumbers,v=>saveSystemPreference('editorLineNumbers',v)));
 const runtime=card('状态与日志刷新','仅控制网页状态刷新，不影响后台任务的监控间隔和执行计划。','refresh');
 runtime.grid.append(select('界面刷新间隔','状态面板及当前运行日志自动刷新。',[3,5,10,15,30,60].map(x=>[x,x+' 秒']),p.refreshSeconds,v=>saveSystemPreference('refreshSeconds',Number(v))));
 runtime.grid.append(select('万物同源刷新间隔','仅刷新任务运行状态，不改变实时同步的远程检测间隔。',[3,5,10,15,30,60].map(x=>[x,x+' 秒']),p.unifiedRefreshSeconds,v=>saveSystemPreference('unifiedRefreshSeconds',Number(v))));
 
 const account=card('登录账号管理','管理当前连接后端的登录信息，修改后需重新登录。','account');account.grid.append(button('查看账号密码',manageCurrentAccount));
 const history=card('历史记录保留','仅管理执行记录，不清理实际汇总文件、备份、回收副本或冲突副本。超过保留期限的记录由后台自动清理。','history');
 for(const [key,title,desc] of [
  ['sync_days','同步任务历史','GitHub 文本同步、本地及 WebDAV 表格汇总。'],
  ['dns_days','DNS 任务历史','包含执行结果、无变化记录和 IP 变更明细。'],
  ['unified_days','万物同源执行历史','压缩上传、单向和双向同步的执行结果；备份及保护副本仍按任务独立管理。']
 ]){
  const w=el('label',undefined,'systemPrefField'),input=el('input');
  input.type='number';input.min='1';input.max='3650';input.step='1';input.disabled=!cfg;
  const read=()=>cfg?.history?.[key]??30;input.value=String(read());input.setAttribute('aria-label',title+'保留天数');
  input.addEventListener('change',async()=>{
   const before=read(),days=Number(input.value);
   if(!Number.isInteger(days)||days<1||days>3650){input.value=String(before);notice('保留天数请输入 1 至 3650 的整数。',true);return;}
   if(days===before)return;
   input.disabled=true;
   try{
    if(days<before&&!await uiConfirm('将'+title+'保留期限缩短至 '+days+' 天？超期执行记录将自动清理，无法恢复；实际文件不受影响。',{title:'缩短历史保留期限',confirmText:'确认修改',tone:'warning'})){input.value=String(before);return;}
    cfg.history={...(cfg.history||{}),[key]:days};changed(true);
   }catch(e){input.value=String(read());fail(e);}finally{input.disabled=false;}
  });
  w.append(el('strong',title+'（天）'),input,el('small',desc+' 默认30天，范围1–3650天。','muted'));history.grid.append(w);
 }
  const reset=card('恢复默认设置','恢复服务器共享的界面偏好、播放器偏好、文件列宽、窗口尺寸、列表分页及折叠状态，不删除任务、连接、认证信息或其他业务配置。','reset');
 const ra=el('div',undefined,'actions systemPrefActions');ra.append(button('一键恢复默认设置',async()=>{if(!await uiConfirm('恢复所有系统界面偏好并刷新页面？任务、账号、Token、文件、终端命令及业务配置不会被删除。',{title:'恢复默认设置',confirmText:'恢复默认',tone:'warning'}))return;await ensureSaved();await resetSharedDisplay('reset');await window.ipHelp?.resetSettings();await clearSystemLayout();for(const key of [systemPrefsKey,'ipsync.contextHelp.v1','ip-sync-theme','ipsync.themePalette','ipsync.navFloatPosition','ipsync.navPinned','ipsync.qualityRankSize','ipsync.collapse.syncStatusGroup','ipsync.collapse.dnsStatusGroup','ipsync.mediaPlaybackMode','ipsync.imagePlaybackMode'])localStorage.removeItem(key);for(const key of Object.keys(localStorage))if(key.startsWith('ipsync.pageSize.'))localStorage.removeItem(key);location.reload();},'danger'));reset.card.append(ra);
}


let helpFoldAll=()=>{},helpFoldToolbar=()=>{};
window.addEventListener('ipHelpSettingsChanged',()=>{const mount=$('helpPreferences');if(activeView==='settings'&&activeSetting==='help'&&mount&&!mount.hidden&&!mount.inert)renderHelpPreferences(mount.querySelector('.systemPrefHelpSearch')?.value||'',mount.querySelector('.systemPrefHelpItemList')?.scrollTop||0);});
function renderHelpPreferences(searchValue='',itemScroll=0){
 const mount=$('helpPreferences');if(!mount)return;
 const oldScrolls=['.systemPrefHelpNavList','.systemPrefHelpModuleList'].map(sel=>mount.querySelector(sel)?.scrollTop||0);
 mount.replaceChildren();helpFoldAll=()=>{};helpFoldToolbar=()=>{};
 const helpApi=window.ipHelp;
 if(!helpApi){mount.append(el('p','帮助组件正在加载，请稍后刷新。','muted'));return;}
 const status=helpApi.getStatus();
 if(status.error){const error=el('div',undefined,'helpPrefStatus');error.append(el('span','服务器帮助设置读取或保存失败：'+status.error),button('重新读取',()=>helpApi.reloadSettings()));mount.append(error);}
 if(!status.loaded){if(!status.error)mount.append(el('p','正在读取服务器帮助设置…','muted'));return;}
 let hp=helpApi.getSettings();const foldKeys=[];
 if(activeView==='settings'&&activeSetting==='help')setModuleExpanded('settingsActionsToggle','settingsPageActions',hp.folds.toolbar===true);
 function fold(panel,heading,body,key){
  foldKeys.push(key);const expanded=hp.folds[key]!==false;
  body.hidden=!expanded;panel.classList.toggle('systemPrefCollapsed',!expanded);
  const b=button(expanded?'收起':'展开',()=>updateHelp(p=>{p.folds[key]=!expanded;}),'secondary systemPrefFold');
  b.setAttribute('aria-expanded',String(expanded));body.id='help-fold-'+key.replace(/[^a-zA-Z0-9._-]/g,'-');b.setAttribute('aria-controls',body.id);heading.append(b);
 }
 function card(title,desc,key){
  const panel=el('section',undefined,'panel systemPrefCard helpPrefCard'),heading=el('div',undefined,'systemPrefHeading'),intro=el('div',undefined,'systemPrefIntro'),body=el('div',undefined,'systemPrefBody'),grid=el('div',undefined,'systemPrefGrid');
  intro.append(el('h3',title),el('p',desc,'muted'));heading.append(intro);body.append(grid);panel.append(heading,body);mount.append(panel);fold(panel,heading,body,key);return {card:body,grid};
 }
 function helpToggle(label,desc,value,change,disabled=false){
  const wrap=el('label',undefined,'systemPrefToggle helpPrefToggle'),info=el('div'),input=el('input');
  input.type='checkbox';input.className='switchControl';input.setAttribute('role','switch');input.checked=!!value;input.disabled=!!disabled;
  info.append(el('strong',label),el('small',desc,'muted'));wrap.append(info,input);
  input.addEventListener('change',()=>updateHelp(change));return wrap;
 }
 function compactHelpSwitch(label,value,change,disabled=false){
  const wrap=el('label',undefined,'systemPrefHelpCheck'),name=el('span',label),input=el('input');
  input.type='checkbox';input.className='switchControl';input.setAttribute('role','switch');input.checked=!!value;input.disabled=!!disabled;
  wrap.append(name,input);input.addEventListener('change',()=>updateHelp(change));return wrap;
 }
 async function updateHelp(change,reset=false){
  if(mount.inert)return;
  const search=mount.querySelector('.systemPrefHelpSearch')?.value??searchValue;
  const scroll=mount.querySelector('.systemPrefHelpItemList')?.scrollTop??itemScroll;
  mount.inert=true;
  try{const next=helpApi.getSettings();if(reset)hp=await helpApi.resetSettings();else{change(next);hp=await helpApi.setSettings(next);}if(reset)notice('帮助设置已恢复默认，全部帮助重新开启。');}
  catch(e){notice('帮助设置未保存：'+e.message,true);}
  finally{mount.inert=false;renderHelpPreferences(search,scroll);}
 }
 helpFoldAll=expanded=>updateHelp(p=>{for(const key of foldKeys)p.folds[key]=expanded;});
 helpFoldToolbar=expanded=>updateHelp(p=>{p.folds.toolbar=expanded;});
 const all=hp.enabled;
 const globalHelp=card('全局帮助开关','统一控制所有页面、模块导航、弹窗和独立编辑窗口的功能说明。关闭后所有子开关显示为关闭且暂不可单独启用；原有子项设置会保留，重新开启后恢复。','contextHelp');
 globalHelp.grid.append(helpToggle('启用全局帮助','关闭后整个程序不再显示自动生成的帮助问号；设置保存至当前后端数据目录。',hp.enabled,p=>p.enabled=!p.enabled));
 const resetHelp=el('div',undefined,'actions systemPrefActions');
 resetHelp.append(button('恢复全部帮助默认设置',async()=>{
  if(!await uiConfirm('将所有帮助开关恢复为开启状态，并清除导航、模块及单项说明的自定义关闭设置？',{title:'恢复帮助默认设置',confirmText:'恢复默认'}))return;
  await updateHelp(()=>{},true);
 }));
 globalHelp.card.append(resetHelp);
 const navHelp=card('左侧功能导航栏','单独控制左侧主导航及展开子项的帮助问号，不影响对应模块内部的顶部导航和页面说明。','contextHelpNav');
 navHelp.grid.append(helpToggle('左侧导航帮助总开关','关闭后左侧所有导航项的帮助问号隐藏。',all&&hp.leftNav,p=>p.leftNav=!p.leftNav,!all));
 const helpNavItems=[['overview','系统状态'],['tasksView','任务管理'],['dnsView','DNS 管理'],['filesView','文件管理'],['terminalView','在线终端'],['unifiedSidebarNav','万物同源（分组入口）'],['unifiedArchiveView','压缩上传'],['unifiedOnewayView','单向同步'],['unifiedTwowayView','双向同步'],['settingsNav','高级设置（分组入口）'],['settings.webdav','WebDAV 配置'],['settings.netdisk','网盘配置'],['settings.github','GitHub 配置'],['settings.cloudflare','Cloudflare 配置'],['settings.monitor','定时监控配置'],['settings.editor','编辑器配置'],['settings.advanced','系统设置'],['settings.layout','界面布局'],['settings.help','帮助设置'],['logsView','运行日志']];
 const navList=el('div',undefined,'systemPrefHelpNavList');
 for(const [key,label] of helpNavItems){
  const row=el('div',undefined,'systemPrefHelpNavRow'),enabled=all&&hp.leftNav&&hp.navItems[key]!==false;
  row.append(el('span',label),compactHelpSwitch('显示帮助',enabled,p=>{p.navItems[key]=!enabled;},!all||!hp.leftNav));
  navList.append(row);
 }
 navHelp.card.append(navList);
 const moduleHelp=card('模块帮助设置','每个模块可以独立控制模块总开关、顶部导航栏帮助和页面内容帮助（包括文件工具及播放器弹窗）。上级总开关关闭时，下级开关显示为关闭并暂不可操作。','contextHelpModules');
 moduleHelp.grid.append(helpToggle('所有模块帮助总开关','关闭后所有模块的顶部导航及页面内容帮助隐藏。',all&&hp.modulesEnabled,p=>p.modulesEnabled=!p.modulesEnabled,!all));
 const helpModules=[['overview','系统状态 · 概览及总控'],['quality','优选统计'],['tasksView','任务管理'],['dnsView','DNS 管理'],['filesView','文件管理'],['terminalView','在线终端'],['unifiedArchiveView','压缩上传'],['unifiedOnewayView','单向同步'],['unifiedTwowayView','双向同步'],['settings.webdav','WebDAV 配置'],['settings.netdisk','网盘配置'],['settings.github','GitHub 配置'],['settings.cloudflare','Cloudflare 配置'],['settings.monitor','定时监控配置'],['settings.editor','编辑器配置'],['settings.advanced','系统设置'],['settings.layout','界面布局'],['settings.help','帮助设置'],['logsView','运行日志'],['terminal.main','在线终端 · 会话'],['terminal.hosts','在线终端 · 主机管理'],['terminal.commands','在线终端 · 快速命令'],['terminal.settings','在线终端 · 终端配置'],['terminal.files','在线终端 · 文件列表'],['files.transfer','全局传输中心'],['files.recycle','文件回收站'],['files.share','分享管理'],['files.favorites','我的收藏'],['files.tools','高级搜索、万物互传与文件工具'],['media.video','视频播放器'],['media.audio','音乐播放器'],['media.image','图片预览'],['overview.diagnostics','主机检查与资源监控'],['externalEditor','独立文件编辑窗口']];
 const moduleList=el('div',undefined,'systemPrefHelpModuleList');
 for(const [key,label] of helpModules){
  const row=el('div',undefined,'systemPrefHelpModuleRow helpPrefModuleRow'),heading=el('div',undefined,'helpPrefModuleHeading'),head=el('strong',label),controls=el('div',undefined,'systemPrefHelpModuleControls'),state=hp.modules[key]||{},parentOn=all&&hp.modulesEnabled,enabled=parentOn&&state.enabled!==false;
  controls.append(
   compactHelpSwitch('模块',enabled,p=>{p.modules[key]={...(p.modules[key]||{}),enabled:!enabled};},!parentOn),
   compactHelpSwitch('顶部导航',enabled&&state.topNav!==false,p=>{p.modules[key]={...(p.modules[key]||{}),topNav:!(state.topNav!==false)};},!parentOn||!enabled),
   compactHelpSwitch('页面显示',enabled&&state.page!==false,p=>{p.modules[key]={...(p.modules[key]||{}),page:!(state.page!==false)};},!parentOn||!enabled)
  );
  heading.append(head);row.append(heading,controls);fold(row,heading,controls,'module.'+key);moduleList.append(row);
 }
 moduleHelp.card.append(moduleList);
 const dialogHelp=card('弹窗帮助','独立控制新增、编辑、确认、文件选择、记录组及其他弹窗中的功能说明。','contextHelpDialogs');
 dialogHelp.grid.append(helpToggle('启用弹窗帮助','关闭后所有弹窗内部的帮助问号隐藏。',all&&hp.dialogsEnabled,p=>p.dialogsEnabled=!p.dialogsEnabled,!all));
 const itemHelp=card('单项功能说明','针对某个功能说明单独关闭或重新开启。相同说明的别名会作为一项统一控制。','contextHelpItems');
 itemHelp.grid.append(helpToggle('启用单项功能说明','关闭后所有单项问号隐藏；单项设置保留。',all&&hp.itemsEnabled,p=>p.itemsEnabled=!p.itemsEnabled,!all));
 const itemTools=el('div',undefined,'systemPrefHelpItemTools'),itemSearch=el('input'),itemBulk=el('div',undefined,'actions systemPrefActions');
 itemSearch.type='search';itemSearch.placeholder='搜索功能名称或说明…';itemSearch.setAttribute('aria-label','搜索单项功能说明');itemSearch.className='systemPrefHelpSearch';itemSearch.value=searchValue;
 const catalogItems=helpApi.getCatalog();
 itemBulk.append(
  button('全部开启',()=>{if(all)return updateHelp(p=>{p.itemsEnabled=true;p.items={};});}),
  button('全部关闭',()=>{if(all)return updateHelp(p=>{p.itemsEnabled=false;});})
 );
 for(const b of itemBulk.querySelectorAll('button'))b.disabled=!all;
 itemTools.append(itemSearch,itemBulk);itemHelp.card.append(itemTools);
 const itemList=el('div',undefined,'systemPrefHelpItemList');
 for(const item of catalogItems){
  const row=el('label',undefined,'systemPrefHelpItemRow'),textBox=el('span',undefined,'systemPrefHelpItemText'),name=el('strong',item.name),summary=el('small',item.summary||''),aliases=el('small',item.labels.length>1?'其他名称：'+item.labels.filter(x=>x!==item.name).join('、'):'','muted'),input=el('input');
  input.type='checkbox';input.className='switchControl';input.setAttribute('role','switch');input.checked=all&&hp.itemsEnabled&&hp.items[item.id]!==false;input.disabled=!all||!hp.itemsEnabled;
  input.addEventListener('change',()=>updateHelp(p=>{p.items[item.id]=input.checked;}));
  textBox.append(name,summary);if(item.labels.length>1)textBox.append(aliases);row.append(textBox,input);
  row.dataset.search=(item.name+' '+item.labels.join(' ')+' '+(item.summary||'')).toLocaleLowerCase();itemList.append(row);
 }
 itemSearch.addEventListener('input',()=>{const q=itemSearch.value.trim().toLocaleLowerCase();for(const row of itemList.children)row.hidden=!!q&&!row.dataset.search.includes(q);});
 itemHelp.card.append(itemList);const q=itemSearch.value.trim().toLocaleLowerCase();for(const row of itemList.children)row.hidden=!!q&&!row.dataset.search.includes(q);itemList.scrollTop=itemScroll;
 for(const [i,sel] of ['.systemPrefHelpNavList','.systemPrefHelpModuleList'].entries()){const list=mount.querySelector(sel);if(list)list.scrollTop=oldScrolls[i];}
}

function uiPreference(key,fallback=null){try{const data=JSON.parse(localStorage.getItem(uiPrefsKey)||'{}');return Object.hasOwn(data,key)?data[key]:fallback;}catch(_){return fallback;}}
function uiQueueWindowLayout(key,value){
 if(!uiIsWindowLayoutKey(key))return;
 uiWindowLayoutPending.set(key,value);
 if(uiWindowLayoutsLoaded)uiFlushWindowLayouts();
}
function uiFlushWindowLayouts(){
 if(!uiWindowLayoutsLoaded||uiWindowLayoutFlushBusy||!uiWindowLayoutPending.size)return uiWindowLayoutFlushPromise;
 uiWindowLayoutFlushBusy=true;let failed=false;
 uiWindowLayoutFlushPromise=(async()=>{
  while(uiWindowLayoutPending.size){
   const [key,value]=uiWindowLayoutPending.entries().next().value;
   uiWindowLayoutPending.delete(key);
   try{await api('/api/ui-layout',value===null?{action:'delete',key}:{action:'save',key,value});}
   catch(_){if(!uiWindowLayoutPending.has(key))uiWindowLayoutPending.set(key,value);failed=true;setTimeout(uiFlushWindowLayouts,5000);break;}
  }
 })().finally(()=>{uiWindowLayoutFlushBusy=false;if(!failed&&uiWindowLayoutPending.size&&uiWindowLayoutsLoaded)setTimeout(uiFlushWindowLayouts,100);});
 return uiWindowLayoutFlushPromise;
}
async function uiLoadWindowLayouts(){
 try{
  const response=await api('/api/ui-layout'),remote=response&&response.windows&&typeof response.windows==='object'?response.windows:{};
  const local=readSystemLayout(),migrated=response.authoritative===true||localStorage.getItem('ipsync.windowServerCache.v1')==='true';
  for(const [key,value] of Object.entries(local))if(uiIsWindowLayoutKey(key)){
   if(!migrated&&value&&typeof value==='object'&&!Object.hasOwn(remote,key)&&!uiWindowLayoutPending.has(key))uiWindowLayoutPending.set(key,value);
   delete local[key];
  }
  Object.assign(local,remote);
  for(const [key,value] of uiWindowLayoutPending){if(value===null)delete local[key];else local[key]=value;}
  localStorage.setItem(uiPrefsKey,JSON.stringify(local));
  localStorage.setItem('ipsync.windowServerCache.v1','true');
 }catch(_){}
 uiWindowLayoutsLoaded=true;uiFlushWindowLayouts();
 for(const dialog of document.querySelectorAll('dialog[open]'))if(dialog.dataset.uiLayoutTouched!=='true')dialog.uiRestoreLayout?.();
}
function uiRemember(key,value){
 try{const data=JSON.parse(localStorage.getItem(uiPrefsKey)||'{}');const next=data&&typeof data==='object'&&!Array.isArray(data)?data:{};if(JSON.stringify(next[key])===JSON.stringify(value)){if(uiIsWindowLayoutKey(key))uiQueueWindowLayout(key,value);return;}delete next[key];next[key]=value;for(const k of Object.keys(next).slice(0,Math.max(0,Object.keys(next).length-500)))delete next[k];localStorage.setItem(uiPrefsKey,JSON.stringify(next));}catch(_){}
 uiQueueWindowLayout(key,value);if(validDisplayLayout(key,value)&&(displayLoaded||/^(pageSize|page|textarea|systemPrefs\.fold)\./.test(key)))queueDisplayPreferences({[key]:key.startsWith('textarea.')?{height:value.height}:value});
}
uiWindowLayoutsReady=uiLoadWindowLayouts();
function uiLayoutHash(value){let h=2166136261;for(const c of String(value)){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return (h>>>0).toString(36);}
function uiLegacyDialogKey(d){const title=d.querySelector('h2,h3')?.textContent||d.getAttribute('aria-label')||'';const classes=[...d.classList].filter(c=>!['windowedDialog','dialogSized','dialogMoving'].includes(c)).sort().join('.');return 'dialog.'+uiLayoutHash(classes+'|'+title);}
const uiDialogIgnoredClasses=new Set(['windowedDialog','dialogSized','dialogMoving','dialogAutoRestored','recordDialog','externalEditorDialog']);
function uiDialogTypeClasses(d){return [...d.classList].filter(c=>!uiDialogIgnoredClasses.has(c)).sort();}
function uiPreviousDialogKey(d){return d.dataset.dialogKind?'dialog.kind.'+d.dataset.dialogKind:'dialog.v2.'+uiLegacyDialogKey(d).slice(7);}
function uiDialogKey(d){const classes=uiDialogTypeClasses(d);if(classes.includes('decisionDialog')){const title=d.querySelector('h2,h3')?.textContent||'',kind=d.dataset.decisionPrompt==='true'?'prompt':'confirm';return 'dialog.kind.decision.'+uiLayoutHash([classes.join('.'),kind,d.dataset.tone||'info',title].join('|'));}if(classes.length){const titleVariant=classes.includes('fmMediaDialog')?'|'+(d.querySelector('h2,h3')?.textContent||''):'';return 'dialog.type.'+uiLayoutHash(classes.join('.')+titleVariant);}return d.dataset.dialogKind?'dialog.kind.'+d.dataset.dialogKind:'dialog.v2.'+uiLegacyDialogKey(d).slice(7);}
function uiValidRect(r){return r&&['x','y','width','height'].every(k=>Number.isFinite(r[k]))&&r.width>=100&&r.height>=80&&r.width<=16000&&r.height<=16000;}
function uiPageState(key,defaultSize=readSystemPreferences().pageSize){const storageKey='ipsync.pageSize.'+key;let size=defaultSize;try{const saved=Number(localStorage.getItem(storageKey));if(validPageSize(saved))size=saved;}catch(_){}const preferred=uiPreference('pageSize.'+key,size);if(validPageSize(preferred))size=preferred;const page=readSystemPreferences().rememberPage?uiPreference('page.'+key,1):1;return {page:Number.isInteger(page)&&page>0?page:1,size,storageKey,preferenceKey:key};}

/* Shared display-only table sorting; use the file manager's natural order and arrows. */
function uiTableSortState(key,columns,defaultKey=columns[0],defaultAsc=true){
  const saved=uiPreference(key+'.sort');
  return {key,sort:saved&&columns.includes(saved.sort)?saved.sort:defaultKey,asc:saved&&columns.includes(saved.sort)?saved.asc!==false:defaultAsc};
}
function uiSortLabel(label,active,asc){return label+(active?(asc?' ↑':' ↓'):' ↕');}
function uiSortCompare(a,b){return typeof a==='number'&&typeof b==='number'?a-b:String(a??'').localeCompare(String(b??''),undefined,{numeric:true,sensitivity:'base'});}
function uiSortedRows(rows,state,value){return [...rows].sort((a,b)=>(state.asc?1:-1)*uiSortCompare(value(a,state.sort),value(b,state.sort)));}
function uiSortHeader(label,key,state,redraw,pageState,reset){
  const th=el('th'),active=state.sort===key,b=el('button',uiSortLabel(label,active,state.asc),'uiTableSortButton');
  b.type='button';th.scope='col';th.setAttribute('aria-sort',active?(state.asc?'ascending':'descending'):'none');
  b.title=label+' · '+(active?(state.asc?'点击降序':'点击升序'):'点击升序');
  b.addEventListener('click',()=>{state.asc=state.sort===key?!state.asc:true;state.sort=key;uiRemember(state.key+'.sort',{sort:key,asc:state.asc});if(pageState)pageState.page=1;if(reset)reset();redraw();});
  th.append(b);return th;
}

const uiTextareaWatch=new Map();
function uiTextareaKey(t){if(t.dataset.uiLayoutKey)return 'textarea.'+t.dataset.uiLayoutKey;const d=t.closest('dialog');if(d){if(t.closest('.quickBatchItem'))return null;const fields=[...d.querySelectorAll('textarea')];const label=t.getAttribute('aria-label')||t.name||t.id||fields.indexOf(t);return 'textarea.'+uiLayoutHash((d.dataset.uiLayoutKey||uiDialogKey(d))+'|'+label);}return t.id?'textarea.'+uiLayoutHash(t.id):null;}
function uiWatchTextarea(t){if(uiTextareaWatch.has(t)||!t.isConnected)return;const key=uiTextareaKey(t);if(!key)return;
 // A native textarea resize changes inline dimensions. Merely resizing a browser,
 // changing theme, or rerendering content must not overwrite a saved preference.
 const desktop=()=>innerWidth>900;
 const old=uiPreference(key);if(readSystemPreferences().rememberTextarea&&desktop()&&old&&Number.isFinite(old.height)&&old.height>=40&&old.height<=16000)t.style.height=Math.min(old.height,Math.max(120,innerHeight-100))+'px';
 let last=t.style.height,timer=0;
 const flush=()=>{clearTimeout(timer);timer=0;const value=t.style.height;if(value===last)return;last=value;if(!readSystemPreferences().rememberTextarea||!desktop()||!/^\d+(?:\.\d+)?px$/.test(value))return;const height=parseFloat(value);if(height>=40&&height<=16000)uiRemember(key,{height:Math.round(height)});};
 const watch=new MutationObserver(()=>{clearTimeout(timer);timer=setTimeout(flush,160);});watch.observe(t,{attributes:true,attributeFilter:['style']});uiTextareaWatch.set(t,{watch,flush});
}
function uiScanTextareas(node){if(node.nodeType!==1&&node.nodeType!==9)return;if(node.matches?.('textarea'))uiWatchTextarea(node);for(const t of node.querySelectorAll?.('textarea')||[])uiWatchTextarea(t);}
function uiInitTextareaPersistence(){uiScanTextareas(document);new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)uiScanTextareas(n);for(const [t,state] of uiTextareaWatch)if(!t.isConnected){state.flush();state.watch.disconnect();uiTextareaWatch.delete(t);}}).observe(document.body,{childList:true,subtree:true});const flush=()=>{for(const state of uiTextareaWatch.values())state.flush();};window.addEventListener('pagehide',flush);document.addEventListener('pointerup',flush,true);document.addEventListener('pointercancel',flush,true);document.addEventListener('visibilitychange',()=>{if(document.hidden)flush();});}

uiInitTextareaPersistence();
const nativeShowModal=HTMLDialogElement.prototype.showModal,nativeDialogClose=HTMLDialogElement.prototype.close;
HTMLDialogElement.prototype.close=function(...args){if(!this.open&&this.dataset.windowMinimized==='true'&&this.uiDockClose)return this.uiDockClose();this.uiFlushLayout?.();for(const t of this.querySelectorAll('textarea'))uiTextareaWatch.get(t)?.flush();return nativeDialogClose.apply(this,args);};
HTMLDialogElement.prototype.showModal=function(){
  enhanceDialogWindow(this);updateMobileDialogViewport();const result=nativeShowModal.call(this);this.uiBindLayout?.();this.uiNormalizeButtons?.();this.uiRestoreLayout?.();uiScanTextareas(this);return result;
};
// Inline SVG uses the same CSP-safe approach as the main navigation icons.
function dialogWindowIcon(control,kind){
  const paths={reset:'M3 8h10',maximize:'M3.5 3.5h9v9h-9z',restore:'M6 3.5h6.5V10M3.5 6h6.5v6.5H3.5z',close:'M3.5 3.5l9 9m0-9-9 9',minimize:'M3 8h10'};
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
  svg.setAttribute('viewBox','0 0 16 16');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
  path.setAttribute('d',paths[kind]);path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1');path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');
  svg.append(path);control.replaceChildren(svg);control.dataset.windowIcon=kind;
}
function enhanceDialogWindow(d){
  if(d.dataset.windowChrome)return;d.dataset.windowChrome='true';
  const decision=d.classList.contains('decisionDialog');
  const bar=el('div',undefined,'dialogWindowBar'),caption=el('div',undefined,'dialogWindowCaption'),fit=el('button','↺','dialogWindowMax dialogWindowFit'),maximize=el('button','□','dialogWindowMax'),resize=el('div',undefined,'dialogWindowResize');
  maximize.type='button';maximize.title='最大化 / 还原弹窗';maximize.setAttribute('aria-label','最大化或还原弹窗');resize.setAttribute('aria-hidden','true');fit.type='button';fit.title='恢复默认窗口尺寸';fit.setAttribute('aria-label','恢复默认窗口尺寸');maximize.setAttribute('aria-pressed','false');dialogWindowIcon(fit,'reset');dialogWindowIcon(maximize,'maximize');
  let originalHead=d.querySelector('.taskSettingsHeader,.qualityDialogHead,.linkModalHeader,.fileManagerHeader,.fileWorkspaceHeader,.dnsAuditHeader,.externalEditorHead,.recordGroupHeader,.decisionHead,.ipgHeader,.fmTransferHead,.updateDialog>.heading');
  if(!originalHead)originalHead=d.querySelector(':scope > header,:scope > * > header');
  const closeControl=originalHead&&[...originalHead.querySelectorAll('button')].find(b=>{const text=String(b.textContent||'').trim().toLowerCase(),label=String(b.getAttribute('aria-label')||b.title||'').trim();return ['×','✕','✖','x'].includes(text)||['dialogClose','linkModalClose','ipgRecordClose'].some(c=>b.classList.contains(c))||/^(?:关闭(?:窗口|弹窗)?\s*[×✕✖x]?|close(?:\s+window)?)$/i.test(text)||/^(关闭|关闭窗口|关闭弹窗|close|close window)$/i.test(label);});
  if(closeControl&&!decision){closeControl.type='button';closeControl.classList.remove('secondary','dialogClose','linkModalClose','ipgRecordClose');closeControl.classList.add('dialogWindowMax','dialogWindowClose');closeControl.title='关闭窗口';closeControl.setAttribute('aria-label','关闭窗口');}
  const baseLayoutKey=uiDialogKey(d);
  const heading=originalHead?.querySelector('h1,h2,h3')||d.querySelector('h1,h2,h3');
  if(heading&&!d.hasAttribute('aria-label')&&!d.hasAttribute('aria-labelledby'))d.setAttribute('aria-label',heading.textContent);
  // Only remove presentation-only headers; keep functional toolbars and decision messages intact.
  if(originalHead?.matches('.taskSettingsHeader,.externalEditorHead,.qualityDialogHead,.linkModalHeader,.dnsAuditHeader,.ipgHeader,.fmTransferHead,.updateDialog>.heading')){
    const title=originalHead.querySelector('h1,h2,h3');
    const block=title?.parentElement;
    if(block&&block!==originalHead&&block.children.length<=5&&!block.querySelector('button,input,select,textarea,a'))block.hidden=true;
    else if(title)title.hidden=true;
    originalHead.classList.add('dialogChromeSource');
  }
  const closeButton=closeControl||button('×',()=>{d.dispatchEvent(new Event('cancel',{cancelable:true}))&&d.close();},'dialogWindowMax dialogWindowClose');
  if(!decision){dialogWindowIcon(closeButton,'close');closeButton.title='关闭窗口';closeButton.setAttribute('aria-label','关闭窗口');}
  if(d.classList.contains('dnsReadGroupDialog')){
    const form=d.querySelector('.recordForm'),actions=form?.querySelector(':scope > .actions:last-child');
    if(actions){actions.classList.add('dnsReadGroupFooter');d.append(actions);}
  }
  const windowTitle=heading?.textContent?.trim()||document.getElementById(d.getAttribute('aria-labelledby')||'')?.textContent?.trim()||d.getAttribute('aria-label')||d.title||'窗口';
  caption.textContent=windowTitle;caption.title=windowTitle;caption.dataset.mobileTitle=windowTitle;caption.setAttribute('aria-hidden','true');
  if(!decision){bar.append(caption,fit,maximize);bar.append(closeButton);d.prepend(bar);}d.append(resize);d.classList.add('windowedDialog');
  // Normalize only generic confirmation labels, leaving destructive and specific actions explicit.
  const normalize=()=>{for(const b of d.querySelectorAll('button'))if(/^(确定|确认)$/.test(b.textContent.trim()))b.textContent='完成';};
  normalize();const labelObserver=new MutationObserver(normalize);d.addEventListener('close',()=>labelObserver.disconnect());d.uiNormalizeButtons=()=>{normalize();labelObserver.observe(d,{childList:true,subtree:true,characterData:true});};d.uiNormalizeButtons();
  const layoutKey='contentFit.v6.'+baseLayoutKey;d.dataset.uiLayoutKey=layoutKey;let restore=null,drag=null,applied=null,changedLayout=false,saveTimer=0;
  const desktop=()=>window.innerWidth>900;
  const clamp=(v,min,max)=>Math.max(min,Math.min(v,Math.max(min,max)));
  function bounds(x,y,w,h){const vw=window.innerWidth,vh=window.innerHeight;w=clamp(w,Math.min(330,vw-16),vw-16);h=clamp(h,Math.min(d.classList.contains('sharedFilePicker')?Math.min(560,Math.floor(vh*.78)):180,vh-16),vh-16);x=clamp(x,8,vw-w-8);y=clamp(y,8,vh-h-8);applied={x,y,width:w,height:h};for(const [k,v] of Object.entries({position:'fixed',inset:'auto',margin:'0',left:x+'px',top:y+'px',width:w+'px',height:h+'px','max-width':'none','max-height':'none','min-width':'0','min-height':'0',transform:'none','box-sizing':'border-box'}))d.style.setProperty(k,v,'important');d.classList.add('dialogSized');fit.hidden=false;}
  function reset(){for(const k of ['position','inset','margin','left','top','width','height','max-width','max-height','min-width','min-height','transform','box-sizing'])d.style.removeProperty(k);d.classList.remove('dialogSized','dialogAutoRestored');restore=null;applied=null;dialogWindowIcon(maximize,'maximize');maximize.setAttribute('aria-pressed','false');}
  function rect(){const r=d.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};}
  function persist(){clearTimeout(saveTimer);saveTimer=0;if(!changedLayout)return;if(!readSystemPreferences().rememberWindows){changedLayout=false;return;}const r=restore||applied;if(uiValidRect(r)){uiRemember(layoutKey,{rect:{x:r.x,y:r.y,width:r.width,height:r.height},maximized:!!restore,restoreAuto:false});changedLayout=false;}}
  function schedulePersist(){changedLayout=true;clearTimeout(saveTimer);saveTimer=setTimeout(persist,120);}
  d.uiRestoreLayout=()=>{if(d.dataset.windowMinimized==='true'){if(!desktop())reset();else if(restore)bounds(8,8,innerWidth-16,innerHeight-16);else if(applied)bounds(applied.x,applied.y,applied.width,applied.height);return;}if(!desktop())return;if(!uiWindowLayoutsLoaded){uiWindowLayoutsReady.then(()=>{if(d.open&&d.dataset.uiLayoutTouched!=='true')d.uiRestoreLayout();});return;}if(!readSystemPreferences().rememberWindows)return;const saved=uiPreference(layoutKey,null);if(!uiValidRect(saved?.rect))return;const r=saved.rect;restore=null;dialogWindowIcon(maximize,'maximize');maximize.setAttribute('aria-pressed','false');bounds(r.x,r.y,r.width,r.height);if(saved.maximized){restore={...applied};bounds(8,8,innerWidth-16,innerHeight-16);dialogWindowIcon(maximize,'restore');maximize.setAttribute('aria-pressed','true');}};
  function restoreDefault(){d.dataset.uiLayoutTouched='true';clearTimeout(saveTimer);saveTimer=0;changedLayout=false;reset();uiRemember(layoutKey,null);}
  fit.addEventListener('click',restoreDefault);
  function toggle(){if(!desktop())return;d.dataset.uiLayoutTouched='true';if(restore){const old=restore;restore=null;dialogWindowIcon(maximize,'maximize');maximize.setAttribute('aria-pressed','false');bounds(old.x,old.y,old.width,old.height);}else{restore=rect();bounds(8,8,innerWidth-16,innerHeight-16);dialogWindowIcon(maximize,'restore');maximize.setAttribute('aria-pressed','true');}changedLayout=true;persist();}
  maximize.addEventListener('click',toggle);bar.addEventListener('dblclick',e=>{if(!e.target.closest('button')&&!e.target.closest('.dialogWindowResize'))toggle();});
  function begin(e,mode){if(!desktop()||e.isPrimary===false||e.button!==0||e.target.closest('button,input,select,textarea,a,[contenteditable]'))return;d.dataset.uiLayoutTouched='true';if(mode==='move'&&e.target.closest('.dialogWindowResize'))return;e.preventDefault();e.stopPropagation();const r=d.getBoundingClientRect();drag={mode,id:e.pointerId,x:e.clientX,y:e.clientY,r};e.currentTarget.setPointerCapture(e.pointerId);d.classList.add('dialogMoving');}
  function move(e){if(!drag||drag.id!==e.pointerId)return;const {mode,x,y,r}=drag,dx=e.clientX-x,dy=e.clientY-y;if(!drag.moved&&Math.abs(dx)+Math.abs(dy)<1)return;if(!drag.moved){restore=null;dialogWindowIcon(maximize,'maximize');maximize.setAttribute('aria-pressed','false');}drag.moved=true;if(mode==='move')bounds(r.x+dx,r.y+dy,r.width,r.height);else bounds(r.x,r.y,Math.min(r.width+dx,innerWidth-r.x-8),Math.min(r.height+dy,innerHeight-r.y-8));schedulePersist();}
  function finish(e){if(drag?.id!==e.pointerId)return;const moved=drag.moved;drag=null;d.classList.remove('dialogMoving');if(moved){changedLayout=true;persist();}}
  if(originalHead)originalHead.classList.add('dialogDragHeader');
  for(const [node,mode] of [[bar,'move'],[resize,'resize'],...(originalHead?[[originalHead,'move']]:[])]){node.addEventListener('pointerdown',e=>begin(e,mode));node.addEventListener('pointermove',move);for(const type of ['pointerup','pointercancel','lostpointercapture'])node.addEventListener(type,finish);}
  const onResize=()=>{if(!d.open||d.dataset.mediaMinimized==='true')return;persist();if(!desktop()){reset();return;}if(restore)bounds(8,8,innerWidth-16,innerHeight-16);else if(applied){bounds(applied.x,applied.y,applied.width,applied.height);}else d.uiRestoreLayout();};
  const finishOutside=e=>{if(drag&&drag.id===e.pointerId)finish(e);};
  d.uiFlushLayout=persist;d.uiBindLayout=()=>{delete d.dataset.uiLayoutTouched;window.addEventListener('resize',onResize);window.addEventListener('pointerup',finishOutside,true);window.addEventListener('pointercancel',finishOutside,true);window.addEventListener('pagehide',persist);};
  d.addEventListener('close',()=>{persist();window.removeEventListener('resize',onResize);window.removeEventListener('pointerup',finishOutside,true);window.removeEventListener('pointercancel',finishOutside,true);window.removeEventListener('pagehide',persist);drag=null;d.classList.remove('dialogMoving');if(d.dataset.mediaMinimized!=='true'&&d.dataset.windowMinimized!=='true')reset();});
}
function prepareDialog(dialog){const title=dialog.querySelector('h2,h3');if(title&&!dialog.hasAttribute('aria-label')&&!dialog.hasAttribute('aria-labelledby'))dialog.setAttribute('aria-label',title.textContent);}
function showDialog(dialog){prepareDialog(dialog);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();}
function fileIcon(directory){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('aria-hidden','true');const p=document.createElementNS(svg.namespaceURI,'path');p.setAttribute('d',directory?'M3 7V5a2 2 0 0 1 2-2h4l3 3h7a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z':'M6 3h8l5 5v13H5V3h1Zm8 0v6h5M8 13h8M8 17h8');svg.append(p);return svg;}
function pathField(label,task,key,browseKind=null,browseRole=null,onChange=changed){
  const wrap=el('div',undefined,'field pathField'),caption=el('span',label),control=el('div',undefined,'pathControl'),input=el('input');
  input.type='text';input.value=task[key]??'';input.setAttribute('aria-label',label);
  input.addEventListener('input',()=>{task[key]=input.value;onChange();});
  const autoRead=()=>{if(task.source_kind&&key==='source'&&task[key]&&dnsColumnCache.get(task)?.sig!==dnsSourceSignature(task))loadDnsColumns(task).catch(fail);};input.addEventListener('change',autoRead);
  const browse=button('浏览',async()=>{
    const kind=browseKind??task.sync_type??'github',role=browseRole??(key==='source'?'source':'target');
    const legacy=key==='source'&&task.source_kind!=='local'?String(task[key]||'').match(/^server:\/\/([a-f0-9]{20})\/(.+)$/):null;
    const legacyAlias=legacy&&taskWebdavAliases.find(c=>c.id===legacy[1]);
    const selectedAlias=taskWebdavAlias(task.webdav_profile);
    // Old picker values are transport references, never WebDAV paths.
    // Keep an explicitly chosen independent source for table-output jobs.
    if(key==='source'&&(task.source_kind==='server'||legacy&&(!legacyAlias||legacyAlias.id!==selectedAlias?.id))){
      return pickServerSource((value,c)=>{
        if(!wrap.isConnected)return;
        if(c?.category==='webdav'&&(task.source_kind||kind!=='webdav_table')){
          task.webdav_profile=taskAliasId(c);if(task.source_kind)task.source_kind='webdav';
          task[key]='/'+value.replace(/^server:\/\/[^/]+\//,'');
        }else task[key]=value;
        input.value=task[key];onChange();autoRead();
        if(c?.category==='webdav'&&!task.source_kind)renderTasks();
      },task[key],legacyAlias?{aliasId:legacyAlias.id}:{});
    }
    const local=role==='target'&&kind==='local_table',service=role==='target'&&kind==='github'?'github':'webdav',id=task[service+'_profile']||'default';
    const sig=()=>JSON.stringify([task.webdav_profile,task.github_profile,task.source_kind,task.sync_type,profileSettings(service,id),profileEdits(service,id),service==='webdav'?taskWebdavAlias(id):null]),initial=sig();
    const settings=profileSettings(service,id),sourceName=local?'本地表格':service==='github'?'GitHub · '+(settings.owner||'')+'/'+(settings.repo||'')+' · '+(settings.branch||'main'):'WebDAV · '+(taskProfileOptions('webdav').find(x=>x[0]===id)?.[1]||id);
    if(local){
      const result=await api('/api/unified-sync',{action:'connections'}),roots=result.local||[];
      const extra=el('div',undefined,'pickerConnection'),disk=el('select');
      for(const c of roots){const o=el('option',c.label+' · '+c.root);o.value=c.id;disk.append(o);}
      const old=String(task[key]||'').replace(/\\/g,'/'),drive=old.match(/^([A-Za-z]):\//);
      const wanted=drive?'drive-'+drive[1].toUpperCase():old.startsWith('/')?'filesystem':'local-tables';
      if(roots.some(x=>x.id===wanted))disk.value=wanted;
      extra.append(el('span','本地存储','muted'),disk);
      const ep=()=>({service:'local',profile_id:disk.value,path:''});
      const relative=drive?old.slice(3):old.replace(/^\/+/,'');
      const picker=openSharedFilePicker({title:'选择本地 XLSX 文件',subtitle:'可浏览后端系统磁盘及挂载目录',extra,start:relative.split('/').slice(0,-1).join('/'),allowed:x=>!x.directory&&/\.xlsx$/i.test(x.name),list:path=>api('/api/unified-sync',{action:'browse',endpoint:{...ep(),path}}),operate:operation=>api('/api/unified-sync',{action:'file',endpoint:ep(),operation}),onChoose:values=>{guard();const root=roots.find(x=>x.id===disk.value);if(!root)throw Error('请选择本地存储');task[key]=disk.value==='local-tables'?values[0].path:root.root.replace(/\\/g,'/').replace(/\/+$/,'')+'/'+values[0].path;input.value=task[key];onChange();autoRead();}});
      disk.onchange=()=>picker.reset().catch(fail);
      return;
    }
    const fileRequest=()=>({role,kind,profile_id:id,webdav:profileSettings('webdav',task.webdav_profile),github:profileSettings('github',task.github_profile),credentials:{[service]:profileEdits(service,id)}});
    const guard=()=>{if(initial!==sig()||!wrap.isConnected)throw Error('配置已变化，请重新打开文件浏览器');};
    const old=(legacy&&legacyAlias?.id===selectedAlias?.id?legacy[2]:String(task[key]||'')).replace(/^\/+|\/+$/g,'');
    openSharedFilePicker({title:'选择文件',subtitle:sourceName,start:old.includes('/')?old.slice(0,old.lastIndexOf('/')):'',allowed:x=>!x.directory&&(role==='source'?/\.(csv|xls|xlsx|xlsm)$/i.test(x.name):kind==='github'?true:/\.xlsx$/i.test(x.name)),list:path=>{guard();return api('/api/files/browse',{...fileRequest(),path,manage:true});},operate:values=>{guard();return api('/api/files/manage',{...fileRequest(),...values});},onChoose:values=>{guard();task[key]=(role==='source'||kind==='webdav_table'?'/':'')+values[0].path;input.value=task[key];onChange();autoRead();}});
  });control.append(input,browse);if(key==='source'&&!task.source_kind)control.append(button('服务器',()=>pickServerSource(value=>{if(!wrap.isConnected)return;task[key]=value;input.value=value;onChange();autoRead();},task[key])));wrap.append(caption,control);return wrap;
}
// Present one-based sheet positions without changing stored indices or task hashes.
function sheetField(label,task,key){
  const wrap=el('div',undefined,'field'),input=el('input'),hint=el('small','1 = 第一张，也可填写工作表名称','muted');
  const display=()=>typeof(task[key]??0)==='number'?String((task[key]??0)+1):String(task[key]);
  input.value=display();input.setAttribute('aria-label',label);input.placeholder='1';
  input.addEventListener('input',()=>{const v=input.value.trim();if(!v||/^[+-]?\d+$/.test(v)&&(!/^\d+$/.test(v)||Number(v)<1||!Number.isSafeInteger(Number(v)))){input.setAttribute('aria-invalid','true');hint.textContent='请输入从 1 开始的整数或工作表名称';return;}input.removeAttribute('aria-invalid');hint.textContent='1 = 第一张，也可填写工作表名称';task[key]=/^\d+$/.test(v)?Number(v)-1:v;changed();});
  input.addEventListener('blur',()=>{if(input.getAttribute('aria-invalid')){input.value=display();input.removeAttribute('aria-invalid');hint.textContent='1 = 第一张，也可填写工作表名称';notice('无效工作表编号，已恢复上一次有效设置。',true);}});wrap.append(el('span',label),input,hint);return wrap;
}
function separatorField(label,task,key,after){
  const csv=key==='csv_delimiter',wrap=el('div',undefined,'field separatorField'),row=el('div',undefined,'fieldCaption'),input=el('input');input.type='text';input.value=csv?(task[key]==='\t'?'\\t':task[key]??','):task[key]??' ';input.setAttribute('aria-label',label);
  const set=v=>{task[key]=v;input.value=csv&&v==='\t'?'\\t':v;changed();if(after)after();};
  input.addEventListener('input',()=>{task[key]=csv&&input.value==='\\t'?'\t':input.value;changed();if(after)after();});
  const help=button('用法 / 示例',()=>{const dialog=el('dialog',undefined,'recordDialog separatorDialog'),body=el('div',undefined,'recordForm'),items=csv?[[',','逗号','IP,速度,地区'],[';','分号','IP;速度;地区'],['\t','Tab 制表符','IP    速度    地区'],['|','竖线','IP|速度|地区']]:[[' ','空格','48.36.136.55 HKG 18.36MB/S'],[' | ','竖线（带空格）','48.36.136.55 HKG | 18.36MB/S'],['-','短横线','48.36.136.55 HKG-18.36MB/S'],['','无分隔符','48.36.136.55 HKG18.36MB/S']];body.append(el('h2',label+'使用说明'),el('p',csv?'CSV 分隔符用于读取源 CSV 文件，必须与文件实际分隔符一致，只能是单个字符；XLSX / XLS 不使用此设置。Tab 可输入 \\t。':'字段分隔符用于 GitHub TXT 输出中各自定义字段之间的连接。IP 与第一项之间保留一个空格，不再自动添加 #；如需 # 请将其写入首个输出字段的前缀。可以使用多个字符或留空。','muted'));for(const [value,name,example] of items){const b=button('',()=>{set(value);dialog.close();},'separatorChoice');b.append(el('strong',name),el('code',example));body.append(b);}const actions=el('div',undefined,'actions');actions.append(button('关闭',()=>dialog.close()));body.append(actions);dialog.append(body);showDialog(dialog);},'helpLink');row.append(el('span',label),help);wrap.append(row,input);return wrap;
}
// V1.8.5: reorder the existing task objects, preserving their identity and cached samples.
function moveTask(list, task, index){
  const from=list.indexOf(task);if(from<0||!Number.isInteger(index)||index<0||index>=list.length||from===index)return false;
  list.splice(from,1);list.splice(index,0,task);return true;
}
function taskDragHandle(root,list,task,card,renderList){
  const handle=el('button',undefined,'taskDragHandle');handle.type='button';handle.title='拖动排序，也可聚焦后按上下方向键移动';handle.setAttribute('aria-label','排序：'+(task.name||'未命名任务'));handle.setAttribute('aria-keyshortcuts','ArrowUp ArrowDown');
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');for(const x of [9,15])for(const y of [5,12,19]){const dot=document.createElementNS(svg.namespaceURI,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r','1.7');svg.append(dot);}handle.append(svg);
  handle.disabled=list.length<2||!!(root.id==='tasks'?$('syncGroupFilter')?.value:root.id==='dnsTasks'?$('dnsGroupFilter')?.value:'');
  function commit(index,focus=false){if(!moveTask(list,task,index))return;renderList();changed(true);if(focus){const next=root.children[index]?.querySelector('.taskDragHandle');next?.focus({preventScroll:true});next?.scrollIntoView({block:'nearest'});}}
  handle.addEventListener('keydown',e=>{if(!['ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();commit(list.indexOf(task)+(e.key==='ArrowUp'?-1:1),true);});
  let drag=null, frame=0;
  function clearMarks(){for(const item of root.children)item.classList.remove('taskDropBefore','taskDropAfter');}
  function update(){if(!drag)return;clearMarks();const others=[...root.children].filter(x=>x!==card);let pos=others.findIndex(x=>{const r=x.getBoundingClientRect();return drag.y<r.top|| (drag.y<=r.bottom&&drag.x<r.left+r.width/2);});if(pos<0)pos=others.length;drag.index=pos;if(others.length){const target=others[pos]||others[others.length-1];target.classList.add(pos<others.length?'taskDropBefore':'taskDropAfter');}}
  function scrollFrame(){if(!drag)return;if(drag.started){const edge=72, bottom=window.innerHeight-(window.matchMedia('(max-width:680px)').matches?70:0);const delta=drag.y<edge?-Math.min(20,(edge-drag.y)/3):drag.y>bottom-edge?Math.min(20,(drag.y-bottom+edge)/3):0;if(delta){window.scrollBy(0,delta);update();}}frame=requestAnimationFrame(scrollFrame);}
  function finish(e,apply){if(!drag||e.pointerId!==drag.id)return;const d=drag;if(apply&&d.started){d.y=e.clientY;drag.x=e.clientX;update();}drag=null;cancelAnimationFrame(frame);clearMarks();card.classList.remove('taskDragging');handle.removeAttribute('aria-pressed');if(handle.hasPointerCapture(e.pointerId))handle.releasePointerCapture(e.pointerId);if(apply&&d.started&&card.isConnected)commit(d.index);}
  handle.addEventListener('pointerdown',e=>{if(handle.disabled||!e.isPrimary||e.button!==0||drag)return;e.preventDefault();drag={id:e.pointerId,y:e.clientY,x:e.clientX,start:e.clientY,startX:e.clientX,index:list.indexOf(task),started:false};handle.setPointerCapture(e.pointerId);frame=requestAnimationFrame(scrollFrame);});
  handle.addEventListener('pointermove',e=>{if(!drag||e.pointerId!==drag.id)return;drag.y=e.clientY;drag.x=e.clientX;if(!drag.started&&Math.hypot(drag.y-drag.start,drag.x-drag.startX)<5)return;drag.started=true;card.classList.add('taskDragging');handle.setAttribute('aria-pressed','true');update();});
  handle.addEventListener('pointerup',e=>finish(e,true));handle.addEventListener('pointercancel',e=>finish(e,false));handle.addEventListener('lostpointercapture',e=>finish(e,false));
  return handle;
}
function dnsTitleCountry(t){
  const countries=[...new Map(String(t.countries||'').split(/[,，、;；\n]+/).map(x=>x.trim()).filter(Boolean).map(x=>[x.toLowerCase(),x])).values()];
  if(t.filter_mode==='blacklist'||t.all_countries||countries.length>1)return '随机';
  if(!countries.length)return t.filter_mode==='whitelist'?'未设置':'随机';
  return countries[0];
}
function refreshDnsTitles(){for(const node of document.querySelectorAll('.dnsTaskSummary')){const t=node.taskData;if(!t)continue;node.querySelector('.dnsSummaryName').textContent=t.name||'未命名任务';node.querySelector('.dnsSummaryDomain').textContent=t.record_name||'未设置域名';const badge=node.querySelector('.dnsSummaryCountry');badge.textContent=dnsTitleCountry(t);badge.title=(t.filter_mode==='blacklist'?'排除：'+(t.countries||'无'):(t.all_countries?'全部国家':'白名单：'+(t.countries||'未指定国家')));}}
function dnsTaskTitle(t){const node=el('div',undefined,'dnsTaskSummary');node.taskData=t;const name=el('strong',t.name||'未命名任务','dnsSummaryName'),domain=el('span',t.record_name||'未设置域名','dnsSummaryDomain'),country=el('span',dnsTitleCountry(t),'dnsSummaryCountry');country.title=t.filter_mode==='blacklist'?'排除：'+(t.countries||'无'):(t.all_countries?'全部国家':'白名单：'+(t.countries||'未指定国家'));const dot=()=>{const d=el('span','·','dnsSummaryDivider');d.setAttribute('aria-hidden','true');return d;};node.append(name,dot(),domain,dot(),country);return node;}

let taskEditorOpening=false;
async function openTaskEditor(kind,task,isNew=false){
  if(taskEditor||taskEditorOpening)return;
  taskEditorOpening=true;try{await ensureSaved();}finally{taskEditorOpening=false;}
  const before=JSON.stringify(cfg),list=kind==='dns'?cfg.dns_tasks:cfg.tasks;
  if(isNew)list.push(task);else if(!list.includes(task))throw Error('任务已变化，请重新打开设置');
  const d=el('dialog',undefined,'recordDialog taskSettingsDialog'),shell=el('div',undefined,'taskSettingsShell'),head=el('header',undefined,'taskSettingsHeader'),heading=el('div'),title=el('h2',task.name||'任务设置'),subtitle=el('p',kind==='dns'?'DNS 任务设置 · 筛选及上传策略':'同步任务设置 · 来源、目标及监控策略','muted'),content=el('div',undefined,'taskSettingsContent'),foot=el('footer',undefined,'taskSettingsFooter'),indicator=el('span','','muted');
  heading.append(title,subtitle);const close=button('×',cancel,'secondary dialogClose');close.setAttribute('aria-label','关闭任务设置');head.append(heading,close);
  const done=button('完成',finish,'primary');foot.append(indicator,done);shell.append(head,content,foot);d.append(shell);
  d.classList.add('modernTaskDialog',kind==='dns'?'dnsTaskDialog':'syncTaskDialog');taskEditor={kind,task,d,content,title,indicator,closing:false};
  async function finish(){const ed=taskEditor;if(!ed||ed.d!==d||ed.closing)return;ed.closing=true;done.disabled=close.disabled=true;try{await ensureSaved();taskEditor=null;d.close();kind==='dns'?renderDnsTasks():renderTasks();saveIndicator();}catch(e){indicator.textContent='保存失败：'+(e.message||e);indicator.classList.add('errorText');}finally{ed.closing=false;done.disabled=close.disabled=false;}}
  function rollback(){if(taskEditor?.d!==d)return;taskEditor=null;cfg=JSON.parse(before);saveError='';editingConfigField=null;autoSaveRequested=false;render();$('advanced').value=JSON.stringify(cfg,null,2);recalcDirty();}
  async function cancel(){if(taskEditor?.closing)return;if(JSON.stringify(cfg)!==before&&!await uiConfirm('放弃本次未确认的任务修改？',{title:'放弃修改',confirmText:'放弃修改',tone:'warning'}))return;rollback();d.close();}
  d.addEventListener('cancel',e=>{e.preventDefault();cancel().catch(fail);});
  d.addEventListener('close',rollback);
  (kind==='dns'?renderDnsTasks:renderTasks)();showDialog(d);recalcDirty();
}
function attachTaskBody(kind,task,body){
  const ed=taskEditor;if(ed?.kind!==kind||ed.task!==task)return;
  const y=ed.content.scrollTop;ed.title.textContent=task.name||'任务设置';body.hidden=false;ed.content.replaceChildren(body);ed.content.scrollTop=y;
}
function taskCardHead(head,identity,handle,toggle,copy,remove){
  const main=el('div',undefined,'taskHeadContent'),switchRow=el('div',undefined,'actions taskCardHeadActions taskHeadSwitch'),tools=el('div',undefined,'taskHeadTools'),buttons=el('div',undefined,'actions taskHeadCopyDelete');
  switchRow.setAttribute('data-no-help','');tools.setAttribute('data-no-help','');
  const input=toggle.querySelector('input'),label=toggle.querySelector('span');
  input.setAttribute('aria-label','启用任务');
  const paint=()=>{label.textContent=input.checked?'已启用':'已停用';};
  paint();input.addEventListener('change',paint);
  switchRow.append(toggle);main.append(identity,switchRow);buttons.append(copy,remove);tools.append(handle,buttons);head.append(main,tools);
}
function taskCardDetails(kind,task,typeName){
  const box=el('div',undefined,'taskCardDetails');box.dataset.cardKind=kind;box.taskData=task;
  const details=el('div',undefined,'taskCardInfo');
  function pair(k,v){const item=el('div',undefined,'taskCardPair');item.append(el('small',k,'muted'),el('span',String(v??'—')));item.title=String(v??'—');details.append(item);}
  if(kind==='dns'){
    pair('目标记录',task.record_name||'未设置');pair('国家 / 地区',dnsTitleCountry(task));pair('记录类型',(task.record_type||'A')+' · '+(task.upload_mode==='full'?'全量上传':'保守上传'));pair('时间周期',(task.window_days??((task.days??2)+1))+' 天');pair('保留数量',(task.count??5)+' 个');pair('关联任务',task.linked_task||'未关联');
  }else{
    pair('源连接',taskProfileOptions('webdav').find(([id])=>id===(task.webdav_profile||'default'))?.[1]||'默认');pair('定时设置',scheduleSummary(task,'sync'));pair('源文件',task.source||'未设置');pair('目标文件',task.target||'未设置');
  }
  const state=el('div',undefined,'taskCardRun'),metrics=el('div',undefined,'taskCardMetrics');box.append(details,state,metrics);return box;
}
// Presentation only: never put remote error strings into compact task rows.
function conciseTaskError(error){
  const s=typeof error==='string'?error:'';
  if(s.includes('列名缺失'))return '列名缺失';
  if(s.includes('列名重复'))return '列名重复';
  const http=s.match(/\bHTTP(?:\/[\d.]+)?\s*[:：]?\s*(\d{3})\b/i)||s.match(/\b(?:status(?:[ _-]?code)?|response code)\s*[:=]?\s*(\d{3})\b/i);
  const code=http?Number(http[1]):0;
  if(code===401||/\b(?:AuthenticationException|BadAuthenticationType|Unauthorized|InvalidCredentials|Login incorrect)\b|认证失败|身份验证失败|登录失败|密码错误|凭据无效|Token 无效/i.test(s))return '认证失败';
  if(code===403||/\b(?:PermissionError|AccessDenied|Forbidden)\b|permission denied|access denied|权限不足|无访问权限|拒绝访问/i.test(s))return '权限不足';
  if(code===404||/\b(?:FileNotFoundError|NoSuchFile)\b|no such file|(?:文件|目录|路径|资源)(?:或目录)?(?:已)?不存在/i.test(s))return '文件不存在';
  if(code===429||/rate.?limit|too many requests|请求受限|频率限制|限流/i.test(s))return '请求受限';
  if(code===423||/\bTargetLocked\b|文件(?:被)?占用|目标(?:文件)?(?:被)?锁定|file (?:is )?locked/i.test(s))return '文件占用';
  if(code===507||/no space left|disk full|磁盘空间不足|存储空间不足|空间不足/i.test(s))return '空间不足';
  if(code===408||code===504||/timeout|timed out|连接超时|响应超时|请求超时|读取超时/i.test(s))return '连接超时';
  if(/\b(?:SSLError|SSLCertVerificationError|BadHostKeyException)\b|certificate verify failed|证书|主机验证失败/i.test(s))return '证书异常';
  if(/NameResolutionError|getaddrinfo|name or service not known|temporary failure in name resolution|DNS 解析失败|域名解析失败/i.test(s))return '解析失败';
  if(/内存不足|MemoryError|out of memory/i.test(s))return '内存不足';
  if(/格式(?:无效|错误|不正确|不支持)|格式不支持|不支持(?:此|该)?(?:压缩|文件|表格)?格式|BadZipFile|InvalidFileException|UnicodeDecodeError/i.test(s))return '格式错误';
  if(/校验失败|校验不一致|checksum mismatch/i.test(s))return '校验失败';
  if(code>=500&&code<=599||/服务异常|服务不可用|service unavailable|bad gateway/i.test(s))return '服务异常';
  if(/ConnectionError|ConnectionRefusedError|ConnectionResetError|ProxyError|NoValidConnectionsError|connection refused|connection reset|network is unreachable|连接(?:失败|中断|拒绝|不可达)|无法连接|不可达/i.test(s))return '连接失败';
  if(/配置(?:无效|错误|缺失)|环境变量.*未设置|未配置|配置格式无效/i.test(s))return '配置异常';
  return '执行失败';
}
function taskStatusText(t,fallback='等待执行'){
  return t.state==='error'?conciseTaskError(t.error):labels[t.state]||t.state||fallback;
}
function unifiedTaskPresentation(j,states){
  const paused=!j.enabled&&j.state!=='running'&&j.state!=='blocked',failed=j.state==='error';
  const short=failed?conciseTaskError(j.message):'';
  return {failed,label:paused?'已暂停':failed?short:states[j.state]||j.state,message:failed?(paused?short:''):(j.message||'')};
}
function refreshTaskCards(){for(const box of document.querySelectorAll('.taskCardDetails')){const kind=box.dataset.cardKind,task=box.taskData,t=(kind==='dns'?dnsStatuses:syncStatuses)[task.name]||{};const state=box.querySelector('.taskCardRun'),metrics=box.querySelector('.taskCardMetrics');const cls=t.state==='error'?'bad':['running','retrying'].includes(t.state)?'busy':['synced','unchanged','baseline','recovered'].includes(t.state)?'good':['empty','no_records'].includes(t.state)?'warn':'';state.replaceChildren(el('span',task.enabled===false?'已停用':taskStatusText(t),'tag taskStatusBadge '+cls),el('span','最近 '+(t.finished?fmt(t.finished,'time'):'—')+' · 下次 '+(t.next_run?fmt(t.next_run,'time'):'—'),'muted taskCardTimes'));if(t.error||t.state==='error')state.title='详细信息请查看历史记录';else state.removeAttribute('title');const execute=box.parentElement?.querySelector('.taskCardExecute');if(execute){execute.disabled=task.enabled===false;execute.title=execute.disabled?'请先启用任务':'';}metrics.replaceChildren(...(kind==='dns'?[ipMetric('筛选 IP 数',t.selected_count),ipMetric('原有记录',t.old_count),ipMetric('删除记录',t.removed),ipMetric('新增记录',t.added),ipMetric('最终记录',t.total)]:[ipMetric('本地提取',t.extracted),ipMetric('去重',t.deduplicated),ipMetric('新增 IP 数',t.new_ips),ipMetric('总 IP 数',t.total_ips)]));}scheduleTaskPagination();}
async function cardHistory(kind,task){await ensureSaved();await showHistory(task.name,1,false,kind);}
async function cardDnsRun(task){await ensureSaved();if(!(await uiConfirm('立即更新「'+task.record_name+'」的 DNS 记录？', {title:'立即执行 DNS',confirmText:'立即执行',tone:'warning'})))return;await api('/api/dns/run',{name:task.name,confirm:true});notice('DNS 执行请求已加入队列。');await refresh();}
function taskCardFooter(kind,task){const a=el('div',undefined,'taskCardFooter');a.setAttribute('data-no-help','');a.append(button(kind==='dns'?'立即执行':'立即同步',()=>kind==='dns'?cardDnsRun(task):run(task.name),'primary taskCardExecute'),button('预览',async()=>{await ensureSaved();return kind==='dns'?previewDnsOverview(task.name):previewSync(task.name);}),button('历史记录',()=>cardHistory(kind,task)),button('设置',()=>openTaskEditor(kind,task),'secondary'));return a;}
// All manually selectable pagers use the same presets and custom-size validation.
function bindPageSizeSelect(select,initial,onChange,unit='条/页',fixed=false){
 let current=validPageSize(initial)?initial:20;
 const paint=()=>{select.replaceChildren();for(const v of fixed?[current]:pageSizeOptions(current)){const o=el('option',v+unit);o.value=String(v);select.append(o);}if(!fixed){const o=el('option','自定义…');o.value='custom';select.append(o);}select.value=String(current);select.disabled=fixed;};
 paint();select.setAttribute('aria-label','每页数量');
 select.addEventListener('change',async()=>{
  let raw=select.value;
  if(raw==='custom'){
   select.value=String(current);
   try{raw=await uiPrompt('每页数量（1–1000 条）',String(current),{title:'自定义分页',confirmText:'应用',maxLength:4});}catch(e){fail(e);return;}
   if(raw===null)return;
   if(!/^\d+$/.test(raw)||!validPageSize(Number(raw))){notice('请输入 1 至 1000 的整数。',true);return;}
  }
  const value=Number(raw);if(!validPageSize(value)){paint();return;}
  current=value;paint();try{await onChange(value);}catch(e){fail(e);}
 });
 return select;
}
function listPager(total,state,redraw,showTotal=true){
 const n=el('div',undefined,'listPager'),size=el('select'),page=el('input');
 state.size=state.fixedSize||(validPageSize(state.size)?state.size:20);
 const pages=Math.max(1,Math.ceil(total/state.size));state.page=Math.max(1,Math.min(pages,state.page||1));
 bindPageSizeSelect(size,state.size,value=>{state.size=value;state.page=1;if(state.storageKey){try{localStorage.setItem(state.storageKey,String(state.size));}catch(_){}}if(state.preferenceKey){uiRemember('pageSize.'+state.preferenceKey,state.size);uiRemember('page.'+state.preferenceKey,1);}redraw();},'条/页',!!state.fixedSize);
 const persistPage=()=>{if(state.preferenceKey&&readSystemPreferences().rememberPage)uiRemember('page.'+state.preferenceKey,state.page);};
 const prev=button('‹',()=>{state.page--;persistPage();redraw();}),next=button('›',()=>{state.page++;persistPage();redraw();});
 prev.disabled=state.page<=1;next.disabled=state.page>=pages;prev.setAttribute('aria-label','上一页');next.setAttribute('aria-label','下一页');
 page.type='number';page.min=1;page.max=pages;page.value=state.page;page.setAttribute('aria-label','跳转页码');page.addEventListener('change',()=>{state.page=Math.max(1,Math.min(pages,Math.trunc(Number(page.value)||1)));persistPage();redraw();});
 const current=el('strong',state.page+' / '+pages),jumpLabel=el('span','前往','muted'),jumpUnit=el('span','页','muted');
 // Keep the file-manager footer's existing compact structure intact.
 if(!showTotal){n.append(size,prev,current,next,jumpLabel,page,jumpUnit);return n;}
 n.classList.add('listPagerWithTotal');
 const count=el('span','共 '+total+' 条','muted pagerCount');
 current.classList.add('pagerDesktopPage');jumpLabel.classList.add('pagerJumpLabel');jumpUnit.classList.add('pagerJumpLabel');
 prev.classList.add('pagerPrev');next.classList.add('pagerNext');page.classList.add('pagerPageInput');
 const mobileTotal=el('span','/ '+pages,'pagerMobileTotal');
 mobileTotal.setAttribute('aria-label','共 '+pages+' 页');
 const meta=el('div',undefined,'pagerMeta'),navigation=el('div',undefined,'pagerNavigation');
 meta.append(count,size);navigation.append(prev,current,next,jumpLabel,page,jumpUnit,mobileTotal);
 navigation.style.setProperty('--pager-page-digits',String(String(pages).length));
 n.append(meta,navigation);return n;
}
function pageSlice(items,state){state.size=state.fixedSize||(validPageSize(state.size)?state.size:20);state.page=Math.max(1,Math.min(Math.max(1,Math.ceil(items.length/state.size)),state.page||1));return items.slice((state.page-1)*state.size,state.page*state.size);}
const sharedPageState={};
function syncTaskPageSize(id,state,root,pager,win){
 const size=taskPageFit(root,pager,win),mobile=win.innerWidth<=900;
 const previous=state.size,wasFixed=!!state.fixedSize;
 if(mobile){delete state.fixedSize;state.size=uiPageState(id,size).size;}
 else state.fixedSize=state.size=size;
 if(previous!==state.size)state.page=Math.floor(((state.page||1)-1)*previous/state.size)+1;
 return previous!==state.size||wasFixed!==!!state.fixedSize;
}
function getSharedPageState(id){const taskList=id==='tasks'||id==='dnsTasks'||id.startsWith('unifiedContent.'),root=taskList?document.getElementById(id.split('.')[0]):null;
 const state=sharedPageState[id]??=uiPageState(id,taskList?taskPageFit(root,null,window):undefined);
 if(taskList)syncTaskPageSize(id,state,root,null,window);
 if(id==='statusList'||id==='dnsStatusList'){if(window.innerWidth>900){state.fixedSize=state.size=overviewPageFit(document.getElementById(id),window);}else if(state.fixedSize){delete state.fixedSize;state.size=uiPageState(id).size;}}return state;
}
var taskPaginationFrame=0;
function scheduleTaskPagination(){cancelAnimationFrame(taskPaginationFrame);taskPaginationFrame=requestAnimationFrame(()=>{for(const id of ['tasks','dnsTasks','unifiedContent']){const root=document.getElementById(id);if(root?.getClientRects().length)root.taskPaginationRefresh?.();}for(const id of ['statusList','dnsStatusList']){const root=document.getElementById(id),state=sharedPageState[id];if(root?.getClientRects().length&&state&&(window.innerWidth<=900?!!state.fixedSize:state.fixedSize!==overviewPageFit(root,window)))paginateRendered(root);}overviewStatusResize(document,window);});}
window.addEventListener('resize',scheduleTaskPagination);
function paginateRendered(root){
 if(!root)return;
 const state=getSharedPageState(root.dataset.pageKey||root.id),note=root.dataset.pagerNote,taskList=['tasks','dnsTasks','unifiedContent'].includes(root.id);
 let p=root.nextElementSibling;if(!p?.classList.contains('listPager'))p=null;
 const rows=[...root.children].filter(x=>x.matches('.task,.stateRow,.unifiedCard'));
 if(!rows.length&&!note){p?.remove();if(taskList)delete root.taskPaginationRefresh;return;}
 const draw=()=>{
  const shown=new Set(pageSlice(rows,state));for(const row of rows)row.hidden=!shown.has(row);
  const next=listPager(rows.length,state,()=>{draw();if(taskList&&window.innerWidth<=900){const workspace=document.querySelector?.('.workspace');if(workspace)workspace.scrollTop=0;}});
  if(note){
   next.classList.add('statusPager');
   const controls=el('div',undefined,'statusPagerControls');controls.append(...next.childNodes);
   const description=el('div',undefined,'statusPagerNote');description.append(el('i',undefined,'dot'),el('span',note));
   next.append(description,controls);
  }
  if(p)p.replaceWith(next);else root.after(next);p=next;
  if(taskList)taskPageFooter(root,p,window);
  if(note&&typeof scheduleTaskPagination==='function')scheduleTaskPagination();
 };
 draw();
 if(taskList){
  root.taskPaginationRefresh=()=>{
   if(syncTaskPageSize(root.dataset.pageKey||root.id,state,root,p,window))draw();else taskPageFooter(root,p,window);
  };
  root.taskPaginationRefresh();
 }
}
function selectOverviewPage(name,persist=true){
  const quality=name==='quality',module=$('qualityStatusModule'),changed=module.hidden===quality;
  if(changed)layoutPreviewCaptureCurrent();
  $('overviewMetrics').hidden=quality;$('syncStatusModule').hidden=quality;$('dnsStatusModule').hidden=quality;module.hidden=!quality;
  for(const [id,current] of [['systemOverviewRefresh',!quality],['systemQualityTab',quality]]){const b=$(id);b.classList.toggle('active',current);b.setAttribute('aria-pressed',String(current));}
  if(persist)sessionWrite('overviewGroup',quality?'quality':'overview');
  if(changed||document.body.hasAttribute('data-spacing-bootstrap')||document.body.dataset.spacingActive!==spacingActiveScope())spacingRefresh();
  else if(quality)scheduleQualityRank();
}
function setupOverviewCollapse(){for(const id of ['syncStatusGroup','dnsStatusGroup']){const group=$(id),head=group.previousElementSibling,actions=el('div',undefined,'moduleHeadingActions');let hidden=false;try{hidden=localStorage.getItem('ipsync.collapse.'+id)==='true';}catch(_){}const b=button('',()=>{group.hidden=!group.hidden;draw();scheduleTaskPagination();try{localStorage.setItem('ipsync.collapse.'+id,String(group.hidden));}catch(_){}queueDisplayPreferences({[id==='syncStatusGroup'?'collapseSync':'collapseDns']:group.hidden});});function draw(){b.textContent=group.hidden?'展开 ▾':'收起 ▴';b.setAttribute('aria-expanded',String(!group.hidden));}group.hidden=hidden;b.setAttribute('aria-controls',id);for(const child of [...head.children])if(child.matches('button'))actions.append(child);actions.append(b);head.append(actions);draw();window.addEventListener('ipSharedDisplayLoaded',()=>{group.hidden=localStorage.getItem('ipsync.collapse.'+id)==='true';draw();scheduleTaskPagination();});}}
function renderTasks(){
  sampleInvalidators=[];const root=$('tasks');root.replaceChildren();const groupFilter=taskGroupFilter('sync',cfg.tasks,renderTasks);
  if(!cfg.tasks.length){const p=el('section',undefined,'panel');p.append(el('p','尚未添加任务。点击右上角「添加任务」开始配置。','empty'));root.append(p);return;}
  cfg.tasks.forEach((task,i)=>{if(!taskGroupMatches(task,groupFilter)&&taskEditor?.task!==task)return;
    const table=['webdav_table','local_table'].includes(task.sync_type), all=table&&(task.table_mode??'all')==='all';
    const typeName=task.sync_type==='local_table'?'本地表格汇总':table?'WebDAV 表格汇总':'GitHub 文本同步';
    const card=el('article',undefined,'task'),head=el('div',undefined,'taskHead'),identity=el('div',undefined,'taskIdentity'),title=el('div'),name=el('strong',task.name||'未命名任务');
    const subText=()=>typeName;
    const subtitle=el('small',subText());name.title=task.name||'未命名任务';title.append(name,subtitle);identity.append(el('span',table?'▦':'▤','taskIcon'),title);
    const body=el('div',undefined,'taskBody');
    taskCardHead(head,identity,taskDragHandle(root,cfg.tasks,task,card,renderTasks),check('启用任务',task,'enabled',true,()=>{subtitle.textContent=subText();refreshTaskCards();}),button('复制',()=>{let n=1;while(cfg.tasks.some(x=>x.name===task.name+' 副本 '+n))n++;cfg.tasks.splice(i+1,0,{...JSON.parse(JSON.stringify(task)),name:task.name+' 副本 '+n,enabled:false});renderTasks();changed();}),button('删除',async ()=>{if((await uiConfirm('删除该任务配置？不会删除远程目标文件。',{"title":"删除同步任务","confirmText":"删除任务","tone":"danger"}))){cfg.tasks.splice(i,1);renderTasks();changed();}},'danger'));
    samplePanel(task);
    const nameField=field('任务名称',task,'name','text','',[],()=>name.textContent=task.name||'未命名任务');
    const typeField=field('同步类型',task,'sync_type','select','github',[['github','同步到 GitHub TXT'],['webdav_table','同步到 WebDAV 表格'],['local_table','同步到本地表格']],()=>{if(['webdav_table','local_table'].includes(task.sync_type)){task.table_mode??='all';task.target_sheet??=0;task.keep='last';}renderTasks();changed();});
    const webdavField=field('WebDAV 连接组',task,'webdav_profile','select','default',taskProfileOptions('webdav'),()=>{const old=String(task.source||'').match(/^server:\/\/([a-f0-9]{20})\//);if(old&&taskWebdavAliases.some(c=>c.id===old[1])&&taskWebdavAlias(task.webdav_profile)?.id!==old[1]&&task.sync_type!=='webdav_table')task.source='';renderTasks();changed();});
    const githubField=!table?field('GitHub 仓库组',task,'github_profile','select','default',profileOptions('github'),()=>renderTasks()):null;
    const sourcePath=pathField('源文件路径',task,'source');
    const targetPath=pathField(task.sync_type==='local_table'?'本地汇总路径（.xlsx，支持系统绝对路径）':table?'WebDAV 汇总表格路径（.xlsx）':'GitHub 目标路径',task,'target');
    const identityGrid=el('div',undefined,'formgrid syncIdentityGrid');identityGrid.append(nameField,typeField,webdavField);if(githubField)identityGrid.append(githubField);
    const pathsGrid=el('div',undefined,'formgrid syncPathGrid');pathsGrid.append(sourcePath,targetPath);
    const dataGrid=el('div',undefined,'formgrid syncDataGrid');dataGrid.append(sheetField('源工作表',task,'sheet'),field('起始行',task,'start_row','number',2));
    if(table){dataGrid.append(sheetField('目标工作表',task,'target_sheet'));const fixed=el('label',undefined,'field');const input=el('input');input.value='保留最后一条';input.readOnly=true;fixed.append(el('span','IP 去重规则'),input);dataGrid.append(fixed);}
    else dataGrid.append(field('去重规则',task,'keep','select','last',[['last','保留最后一条'],['first','保留第一条']]));
    dataGrid.append(field('CSV 编码',task,'csv_encoding','text','utf-8-sig'),separatorField('CSV 分隔符',task,'csv_delimiter'));
    if(!table)dataGrid.append(separatorField('字段分隔符',task,'field_separator'));
    const configGrid=el('div',undefined,'syncEditorGrid');
    configGrid.append(taskConfigCard('任务与连接',identityGrid),taskConfigCard('数据来源与目标',pathsGrid),taskConfigCard('表格与数据处理',dataGrid));
    const checks=el('div',undefined,'taskRunSwitchGrid');checks.append(taskRunProtectionSwitch(check('允许创建目标文件',task,'create_if_missing',false),'目标文件不存在时允许自动创建。'),taskRunProtectionSwitch(check('删除空行',task,'remove_empty_lines',true),'处理数据时移除空白行。'));if(task.sync_type==='webdav_table'){const unsafe=taskRunProtectionSwitch(check('WebDAV 兼容上传（仅单写入者）',task,'allow_unsafe_put',false),'仅单写入者环境启用；无法保证并发修改不被覆盖。',{warning:true});unsafe.title='无强 ETag 或 HTTP 412 且目标内容未变化时使用；仅本程序写入，无法保证并发修改不被覆盖';checks.append(unsafe);}
    const settings=el('div',undefined,'taskSettingTiles');settings.append(taskMonitorPanel(task),taskSettingButton('输出组合',all?'复制全部数据':fieldsFor(task).length+' 个自定义字段',()=>outputDialog(task),'≡'));
    body.append(configGrid,taskRunProtectionCard(settings,{checks}));
    card.append(head,taskCardDetails('sync',task,typeName),taskCardFooter('sync',task));root.append(card);attachTaskBody('sync',task,body);
  });refreshTaskCards();
}
async function load(force=false){
  if(loadingConfig)return;
  if(!force){
    if(saveFlight)try{await saveFlight;}catch(_){}
    if(saving)throw new Error('配置正在保存，请稍后重新加载');
    if(dirty){try{await ensureSaved();}catch(e){if(!(await uiConfirm('保存失败：'+e.message+'。是否放弃尚未保存的修改并重新读取服务器配置？',{title:'放弃未保存配置',confirmText:'放弃修改',tone:'warning'})))return;}}
  }
  loadingConfig=true;const before=JSON.stringify([cfg,credentialEdits]),currentView=activeView,scrollY=window.scrollY;
  try{
    const x=await api('/api/config');const c=await api('/api/credentials',{revision:x.revision});
    if(!force&&before!==JSON.stringify([cfg,credentialEdits]))throw new Error('加载期间配置已修改，请完成当前操作后重试');
    cfg=stripSecrets(x.config);taskWebdavAliases=x.webdav_aliases||[];credentialStatus=x.credential_status||{};credentialValues=c.credentials||{};credentialEdits={};revision=x.revision;managed=x.managed;dirty=false;saveError='';editingConfigField=null;autoSaveRequested=false;render();savedConfig=JSON.stringify(cfg);recalcDirty();if(!force&&activeView===currentView)window.scrollTo(0,scrollY);
  }finally{loadingConfig=false;resumeAutoSave();}
}
async function ensureSaved(){
  if(!cfg)return;
  if(taskEditor&&!taskEditor.closing&&dirty)throw Error('请先点击任务设置中的「完成」保存修改');
  for(let tries=0;tries<4;tries++){
    if(saveFlight){await saveFlight;continue;}
    if(saving)throw new Error('另一项配置正在保存，请稍后重试');
    if(!dirty)return;
    await save();
  }
  if(dirty||saving)throw new Error('仍有未保存的修改，请重试');
}
function save(){
  if(taskEditor&&!taskEditor.closing&&dirty)return Promise.reject(Error('请先点击任务设置中的「完成」保存修改'));
  if(saveFlight)return saveFlight;
  if(!cfg||!dirty)return Promise.resolve();
  if(loadingConfig)return Promise.reject(new Error('配置正在重新加载，请稍后重试'));
  if(saving)return Promise.reject(new Error('另一项配置正在保存，请稍后重试'));
  const submitted=JSON.parse(JSON.stringify({config:cfg,credentials:credentialEdits})),rev=revision,previousError=saveError;
  saving=true;saveError='';autoSaveRequested=false;saveIndicator();
  saveFlight=(async()=>{
    try{
      const r=await api('/api/config',{...submitted,revision:rev});
      revision=r.revision;managed=true;credentialStatus=r.credential_status||{};
      for(const [service,edits] of Object.entries(submitted.credentials))for(const [key,value] of Object.entries(edits)){
        credentialValues[service]??={};
        const current=credentialEdits[service]?.[key]??credentialValues[service][key]??'';
        const persisted=service.split(':')[0]==='github'&&key==='token'?value.trim():value;
        credentialValues[service][key]=persisted;
        if(current===value||current===persisted){if(credentialEdits[service])delete credentialEdits[service][key];}
        else{credentialEdits[service]??={};credentialEdits[service][key]=current;}
      }
      // The server persists the submitted public draft; keep the live object graph and
      // DOM intact (focus, cursor, samples, connection selectors and modal scroll).
      savedConfig=JSON.stringify(submitted.config);
      for(const wrap of document.querySelectorAll('.secretField'))wrap.syncSaved?.();
      recalcDirty();if(previousError&&noticeNode?.querySelector('#noticeText').textContent===previousError)hideNotice();
    }catch(e){saveError=e.message||String(e);throw e;}
    finally{saving=false;saveFlight=null;saveIndicator();resumeAutoSave();}
    if(activeView==='settings'&&activeSetting==='monitor')monitorWorkspace?.draw();refresh().catch(fail);
  })();return saveFlight;
}
const taskBatchBusy={sync:false,dns:false};
function enabledTaskNames(kind){return (kind==='dns'?cfg?.dns_tasks:cfg?.tasks||[])?.filter(t=>t.enabled===true).map(t=>t.name)||[];}
async function runAllTasks(kind){if(taskBatchBusy[kind])return;const b=$(kind+'RunAll');taskBatchBusy[kind]=true;b.disabled=true;try{if(!cfg)throw Error('请先加载配置');await ensureSaved();const names=enabledTaskNames(kind);if(!names.length){notice('没有启用的'+(kind==='dns'?' DNS ':'')+'任务。');return;}if(!(await uiConfirm('立即执行全部 '+names.length+' 个已启用的'+(kind==='dns'?' DNS ':'同步')+'任务？'+(kind==='dns'?'这可能更新远程 DNS 记录。':'这可能更新远程目标文件。'),{title:'全部执行',confirmText:'确认执行',tone:'warning'})))return;await ensureSaved();if(JSON.stringify(names)!==JSON.stringify(enabledTaskNames(kind)))throw Error('启用任务已变化，请重新确认');const r=kind==='dns'?await api('/api/dns/run',{all:true,confirm:true}):await api('/api/run',{name:null});notice((kind==='dns'?'DNS':'同步')+'执行请求已加入队列'+(Number.isInteger(r.queued)?'（'+r.queued+' 个）':'')+'，由后台串行处理。');await refresh();}finally{taskBatchBusy[kind]=false;b.disabled=false;}}
for(const kind of ['sync','dns']){on(kind+'TaskOverview',async()=>{const b=$(kind+'TaskOverview');b.disabled=true;try{await ensureSaved();await load();await refresh();notice('任务概览已刷新。');}finally{b.disabled=false;}});const taskPanel=(expanded)=>{setModuleExpanded(kind+'TaskManage',kind+'TaskActions',expanded);uiRemember('panel.tasks.'+kind,expanded);};taskPanel(uiPreference('panel.tasks.'+kind,false)===true);on(kind+'TaskManage',()=>taskPanel($(kind+'TaskActions').hidden));on(kind+'RunAll',()=>runAllTasks(kind));for(const action of ['Group','Selective','EnableAll','StopAll'])on(kind+action,()=>configTaskBatch(kind,action));}
async function run(name){await ensureSaved();if(!(await uiConfirm('立即强制同步'+(name||'全部启用任务')+'？这可能更新远程目标文件。',{"title":"立即同步任务","confirmText":"立即同步","tone":"warning"})))return;await api('/api/run',{name});notice('同步请求已加入队列，任务串行执行。');await refresh();}
async function downloadTable(name){
  const r=await fetch('/api/local-table/download',{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify({name})});
  if(!r.ok){const j=await r.json();throw new Error(j.error||'下载失败');}
  const match=(r.headers.get('Content-Disposition')||'').match(/filename\*=UTF-8''(.+)$/i);
  const href=URL.createObjectURL(await r.blob()),a=el('a');a.href=href;a.download=match?decodeURIComponent(match[1]):'汇总.xlsx';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),1000);
}
function fmt(value,kind='full'){if(!value)return '—';const d=new Date(value);if(Number.isNaN(d.getTime()))return String(value);if(kind==='time')return d.toLocaleTimeString('zh-CN',{hour12:false});if(kind==='date')return d.toLocaleDateString('zh-CN');return d.toLocaleString('zh-CN',{hour12:false});}
function ipMetric(label,value){const box=el('div',undefined,'ipMetric');box.append(el('small',label,'muted ipMetricLabel'),el('strong',Number.isInteger(value)?value.toLocaleString('zh-CN'):'—'));box.title=({'筛选 IP 数':'最近一次成功筛选后实际选中的唯一 IP 数（已限制保留个数）','原有记录':'最近一次成功核验前的 DNS 记录数','删除记录':'最近一次成功执行实际删除的 DNS 记录数（全量上传为旧记录数）','新增记录':'最近一次成功执行实际创建的 DNS 记录数（全量上传为重建数）','最终记录':'最近一次成功核验的 DNS 记录总数','本地提取':'最近一次成功同步提取的指定 IP 列非空记录数（含重复）','去重':'最近一次成功同步合并时删除的重复合法 IP 行数','新增 IP 数':'最近一次成功同步新加入的唯一 IP 数量','总 IP 数':'最近一次核对的目标文件去重后有效 IP 总数'})[label];return box;}
let lastDnsOverview='';
let qualityData=null, qualitySource='', qualityBusy=false, qualityLoadSerial=0, qualityLoadPromise=null, qualityLoaded=false;
let qualityRankPage=1,qualityRankKey='',qualityRankLayout=null,qualityRankFrame=0,qualityRankObserver=null;
const qualityPageSizes=['auto','5','10','20','50','100'];let qualityRankSize='auto';try{const saved=localStorage.getItem('ipsync.qualityRankSize');if(qualityPageSizes.includes(saved))qualityRankSize=saved;}catch(_){}
let qualityPeriodSource='',qualityPeriodValue='7';
const qualityMobile=matchMedia('(max-width:900px)');
function qualityDate(value){return String(value||'').replaceAll('-','/');}

function qualityMetricIcon(kind){
  const ns='http://www.w3.org/2000/svg',wrap=el('span',undefined,'qualityMetricIcon '+kind),svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('aria-hidden','true');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
  const paths={ip:['M4 5h16v6H4zM4 13h16v6H4z','M7 8h.01M7 16h.01M11 8h6M11 16h6'],regions:['M3 12h18','M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z','M12 3c-5 5-5 13 0 18m0-18c5 5 5 13 0 18'],leader:['M5 19V12h3v7m2 0V5h4v14m2 0v-9h3v9M3 19h18']};
  for(const d of paths[kind]){const p=document.createElementNS(ns,'path');p.setAttribute('d',d);svg.append(p);}wrap.append(svg);return wrap;
}

function closeQualitySourceMenu(){const menu=$('qualitySourceActions'),toggle=$('qualitySourceMenu');menu.classList.remove('mobileOpen');toggle.setAttribute('aria-expanded','false');}
function drawQualitySourceLabels(){const select=$('qualitySource');for(const o of select.options){if(o.dataset.full)o.textContent=qualityMobile.matches?o.dataset.short:o.dataset.full;}select.title=select.selectedOptions[0]?.dataset.full||'';}
function qualityPagerNote(){
  const note=el('div',undefined,'statusPagerNote qualityPagerNote');
  note.append(el('i',undefined,'dot'),el('span','表格可按周期或全部数据统计，TXT 按全量统计。结果仅在手动读取或删除成功后更新。'));
  return note;
}
function qualityNoteOnly(){
  const pager=el('div',undefined,'listPager qualityAutoPager');
  pager.append(qualityPagerNote());return pager;
}
function renderQuality(){
  const select=$('qualitySource'),results=$('qualityResults'),sources=qualityData?.sources||[];
  if(!sources.some(s=>s.id===qualitySource))qualitySource=sources.find(s=>s.id===qualityData?.last_source)?.id||sources.find(s=>s.target.split('/').at(-1)==='优质IP保留电信.xlsx')?.id||sources[0]?.id||'';
  select.replaceChildren();if(!sources.length){select.append(el('option','暂无汇总来源'));}else for(const source of sources){const full=source.name===source.target?source.name:source.name+' · '+source.target,short=source.name===source.target?source.target.split('/').at(-1):source.name;const o=el('option',full);o.dataset.full=full;o.dataset.short=sources.filter(s=>s.name===source.name).length>1?full:short;o.title=full;o.value=source.id;select.append(o);}select.value=qualitySource;select.disabled=qualityBusy||!sources.length;drawQualitySourceLabels();closeQualitySourceMenu();$('qualitySourceMenu').disabled=qualityBusy;
  const snap=qualityData?.snapshots?.[qualitySource],source=sources.find(s=>s.id===qualitySource),isText=source?.kind==='github';
  $('qualityLayout').hidden=!source;$('qualityLayout').textContent=isText?'TXT 字段设置':'表格字段设置';$('qualityLayout').title=!isText?(source?.table_layout?'已自定义字段':'当前自动识别字段'):'';$('qualityRemoveSource').hidden=!source?.manual;$('qualityAddSource').disabled=qualityBusy;$('qualityLayout').disabled=qualityBusy;$('qualityRemoveSource').disabled=qualityBusy;
  const period=$('qualityDays'),read=$('qualityRead');
  const allowed=isText?['all']:['1','3','7','15','30','all'];
  const snapshotPeriod=!snap?'7':snap.days==null?'all':String(snap.days);
   if(qualityPeriodSource!==qualitySource||!allowed.includes(qualityPeriodValue)){qualityPeriodSource=qualitySource;qualityPeriodValue=isText?'all':allowed.includes(snapshotPeriod)?snapshotPeriod:'7';}
  period.replaceChildren();for(const value of allowed){const option=el('option',value==='all'?'全部数据':'最近 '+value+' 天');option.value=value;period.append(option);}
  period.value=qualityPeriodValue;period.disabled=qualityBusy||!qualitySource;read.disabled=qualityBusy||!qualitySource;read.textContent=qualityBusy?'读取中…':'读取统计';
  $('qualityMeta').hidden=!qualityBusy;$('qualityMeta').textContent='正在读取汇总文件…'+(snap?' 下方保留上次统计。':'');
  qualityRankObserver?.disconnect();qualityRankObserver=null;qualityRankLayout=null;results.replaceChildren();if(!snap){results.append(el('p',sources.length?'选择统计周期，查看各国家/地区的 IP 汇总数量。':'请选择已有任务，或点击手动指定添加数据来源。','qualityEmpty'));return;}
  const metrics=el('div',undefined,'qualityMetrics');const top=snap.countries.find(c=>!c.unknown);
  for(const [kind,title,value,desc] of [['ip','优选 IP 总数',String(snap.total),'全局 IP 去重'],['regions','覆盖国家 / 地区',String(snap.country_count),'不含未填写国家'],['leader','IP 数最多的地区',top?.name||'—',top?top.count+' 个 IP':'暂无有效地区']]){
    const card=el('article',undefined,'qualityMetric qualityMetricModern '+kind),info=el('div',undefined,'qualityMetricInfo'),label=el('span',title,'qualityMetricLabel'),valueLine=el('div',undefined,'qualityMetricValue');
    label.replaceChildren(el('span',title,'qualityMetricFullLabel'),el('span',({ip:'优选 IP',regions:'国家地区',leader:'最多地区'})[kind],'qualityMetricShortLabel'));label.title=title;
    valueLine.append(el('strong',value),el('small',desc,'qualityMetricCaption'));info.append(label,valueLine);card.append(qualityMetricIcon(kind),info);metrics.append(card);
  }results.append(metrics);
  const listing=el('div',undefined,'qualityListing'),head=el('div',undefined,'qualityListHead'),periodLabel=snap.days==null?'全部数据':'最近 '+snap.days+' 天';head.append(el('h3','国家 / 地区分布'),el('span',periodLabel+' · '+snap.total+' 个 IP','muted'));listing.append(head);
  if(!snap.countries.length)listing.append(el('p','该统计范围内没有符合条件的 IP。','qualityEmpty'),qualityNoteOnly());
  else {
    const key=qualitySource+'|'+(isText?'all':snap.days);
    if(key!==qualityRankKey){qualityRankKey=key;qualityRankPage=1;}
    const countries=[...snap.countries].sort((a,b)=>b.count-a.count),rows=el('div',undefined,'qualityRankGrid'),pager=el('div',undefined,'listPager qualityAutoPager');
    listing.append(rows,pager);qualityRankLayout={listing,rows,pager,countries,total:snap.total,source:qualitySource,signature:''};
  }results.append(listing);if(qualityRankLayout){qualityRankObserver=new ResizeObserver(scheduleQualityRank);qualityRankObserver.observe(listing);qualityRankObserver.observe(qualityRankLayout.pager);scheduleQualityRank();}
  if(snap.needs_country_refresh)results.append(el('p','旧统计含国家连接符，请重新读取统计后再查看、删除。','qualityHint'));
  if(snap.unparsed)results.append(el('p',`有 ${snap.unparsed} 行无法按 TXT 字段规则识别，已跳过并保护这些行不被删除。`,'muted qualityNotes'));
  if(snap.bad_dates||snap.bad_ips||snap.unknown)results.append(el('p',`统计说明：日期无效 ${snap.bad_dates} 行；无效 IP ${snap.bad_ips} 行（${snap.days==null?'全文件':'日期范围内'}）；未填写国家 ${snap.unknown} 个 IP。${snap.days==null?'全部数据模式会纳入日期无效的有效 IP。':''}`,'muted qualityNotes'));
}

function rankCapacity(width,height,total,mobile=false,gap=0,requestedColumns=0,requestedRowHeight=null,columnGap=gap,requestedRows=10){
  const desired=Math.max(1,Math.min(4,Number(requestedColumns)||(mobile?1:2))),columns=mobile?Math.min(desired,Math.max(1,Math.floor((width+columnGap)/(250+columnGap)))):desired,rows=Math.max(1,Math.min(30,Number(requestedRows)||10)),minRowHeight=requestedRowHeight==null?(mobile?46:54):Math.max(0,requestedRowHeight);
  const rowHeight=Math.max(minRowHeight,(height-(rows-1)*gap)/rows);
  return {columns,rows,size:columns*rows,rowHeight,gap};
}
function rankPageSize(mode,capacity,fixed=false){return fixed||mode==='auto'?capacity.size:Number(mode);}
function rankSpacing(height,capacity){
  const rowHeight=capacity.rowHeight,available=Math.max(rowHeight,Math.floor(height));
  // 固定保留10个等分位置；未使用的位置留空，不拉伸已有数据行。
  return {rowHeight,gridHeight:available};
}
function scheduleQualityRank(){cancelAnimationFrame(qualityRankFrame);qualityRankFrame=requestAnimationFrame(drawQualityRank);}
function drawQualityRank(){
  const x=qualityRankLayout;if(!x||!x.listing.isConnected||!x.listing.clientWidth||$('overview').hidden||$('qualityStatusModule').hidden)return;
  const mobile=qualityMobile.matches,layout=spacingRead(),g=layoutQualityGeometry(document,window,x.listing,x.rows,x.pager,layout,mobile,x.countries.length),{capacity,rowGap,rowHeight,gridHeight}=g,{columns,rows}=capacity,size=rankPageSize(qualityRankSize,capacity,!mobile);
  const pages=Math.max(1,Math.ceil(x.countries.length/size));qualityRankPage=Math.min(pages,Math.max(1,qualityRankPage));
  const start=(qualityRankPage-1)*size,visible=x.countries.slice(start,start+size),usedRows=Math.max(1,Math.ceil(visible.length/columns));
  const signature=[columns,rows,usedRows,mobile?'natural':rowHeight,mobile?'natural':gridHeight,rowGap,size,qualityRankSize,qualityRankPage].join('/');if(x.signature===signature)return;x.signature=signature;
  const preservedScrollTop=x.lastRenderedPage===qualityRankPage?x.rows.scrollTop:0;
  x.rows.style.setProperty('--rank-cols',String(columns));
  x.rows.style.setProperty('--rank-rows',String(Math.max(rows,usedRows)));x.rows.style.setProperty('--rank-row-height',rowHeight+'px');x.rows.style.height=mobile?'auto':gridHeight+'px';x.rows.style.minHeight='0';x.rows.replaceChildren();
  visible.forEach((item,index)=>{
    const rank=start+index+1,pct=x.total?item.count/x.total*100:0,country=item.unknown?'':item.name;
    const row=el('div',undefined,'qualityRankRow'),badge=el('span',String(rank).padStart(2,'0'),'qualityRankNumber'),detail=el('div',undefined,'qualityRankDetail'),line=el('div',undefined,'qualityRankLine'),name=el('strong',item.name,'qualityRankName'),stats=el('div',undefined,'qualityRankStats'),track=el('div',undefined,'qualityRankTrack'),fill=el('div',undefined,'qualityRankFill'),actions=el('div',undefined,'qualityRankActions');
    if(rank<=3&&!item.unknown)badge.classList.add('leading');if(item.unknown)row.classList.add('unknown');name.title=item.name;
    stats.append(el('b',String(item.count),'qualityRankCount'),el('span',pct.toFixed(1)+'%','qualityRankShare'));line.append(name,stats);
    fill.style.width=Math.max(0,Math.min(100,pct))+'%';track.setAttribute('aria-hidden','true');track.append(fill);detail.append(line,track);
    const view=button('查看',()=>qualityCountryDialog(x.source,country,item.name)),remove=button('删除',()=>qualityCountryDialog(x.source,country,item.name,true),'danger');
    view.setAttribute('aria-label','查看 '+item.name);remove.setAttribute('aria-label','删除 '+item.name);actions.append(view,remove);row.append(badge,detail,actions);row.style.gridRow=String(index%usedRows+1);row.style.gridColumn=String(Math.floor(index/usedRows)+1);x.rows.append(row);
  });
  x.rows.scrollTop=preservedScrollTop;x.lastRenderedPage=qualityRankPage;
  const go=n=>{qualityRankPage=Math.max(1,Math.min(pages,Math.trunc(n)||1));drawQualityRank();},prev=button('‹',()=>go(qualityRankPage-1)),next=button('›',()=>go(qualityRankPage+1)),jump=el('input');
  prev.disabled=qualityRankPage<=1;next.disabled=qualityRankPage>=pages;prev.setAttribute('aria-label','上一页');next.setAttribute('aria-label','下一页');
  jump.type='number';jump.min=1;jump.max=pages;jump.value=qualityRankPage;jump.setAttribute('aria-label','跳转页码');jump.onchange=()=>go(Number(jump.value));
  const sizeSelect=el('select');sizeSelect.setAttribute('aria-label','每页数量');
  for(const value of mobile?qualityPageSizes:['auto']){const option=el('option',value==='auto'?(mobile?'自动·'+capacity.size+'项':capacity.size+' 项/页'):value+'项/页');if(value==='auto'&&mobile)option.title='自动 · '+capacity.size+' 项/页';option.value=value;sizeSelect.append(option);}
  sizeSelect.value=mobile?qualityRankSize:'auto';sizeSelect.disabled=!mobile;sizeSelect.onchange=()=>{qualityRankSize=sizeSelect.value;qualityRankPage=1;try{localStorage.setItem('ipsync.qualityRankSize',qualityRankSize);}catch(_){}queueDisplayPreferences({qualityRankSize});drawQualityRank();};
  const count=el('span','共 '+x.countries.length+' 项','muted qualityPagerCount'),desktopPage=el('strong',qualityRankPage+' / '+pages,'qualityPagerDesktopPage'),jumpLabel=el('span','前往','muted qualityPagerJumpLabel'),jumpUnit=el('span','页','muted qualityPagerJumpLabel'),mobileTotal=el('span','/ '+pages,'qualityPagerMobileTotal');
  count.classList.add('pagerCount');desktopPage.classList.add('pagerDesktopPage');jumpLabel.classList.add('pagerJumpLabel');jumpUnit.classList.add('pagerJumpLabel');mobileTotal.classList.add('pagerMobileTotal');
  mobileTotal.setAttribute('aria-label','共 '+pages+' 页');prev.classList.add('pagerPrev');next.classList.add('pagerNext');jump.classList.add('pagerPageInput');
  const controls=el('div',undefined,'qualityPagerControls'),meta=el('div',undefined,'pagerMeta'),navigation=el('div',undefined,'pagerNavigation');
  meta.append(count,sizeSelect);navigation.append(prev,desktopPage,next,jumpLabel,jump,jumpUnit,mobileTotal);
  navigation.style.setProperty('--pager-page-digits',String(String(pages).length));controls.append(meta,navigation);
  x.pager.replaceChildren(qualityPagerNote(),controls);
}
window.addEventListener('resize',scheduleQualityRank);qualityMobile.addEventListener('change',()=>{closeQualitySourceMenu();drawQualitySourceLabels();scheduleQualityRank();});

async function loadQuality(){
  if(qualityLoaded||qualityBusy)return qualityData;
  if(qualityLoadPromise)return qualityLoadPromise;
  const serial=++qualityLoadSerial;
  const request=Promise.resolve().then(()=>api('/api/quality-summary')).then(data=>{
    if(serial!==qualityLoadSerial||qualityBusy)return qualityData;
    qualityData=data;qualityLoaded=true;renderQuality();return data;
  }).catch(e=>{
    if(serial===qualityLoadSerial){$('qualityError').textContent='加载汇总状态失败：'+e.message;$('qualityError').hidden=false;}
    return null;
  });
  qualityLoadPromise=request;
  try{return await request;}finally{if(qualityLoadPromise===request)qualityLoadPromise=null;}
}
async function refreshQuality(days){if(qualityBusy||!qualitySource)return;const source=qualityData?.sources?.find(s=>s.id===qualitySource);if(source?.kind==='github'&&!source.layout){qualityLayoutDialog();return;}qualityBusy=true;++qualityLoadSerial;$('qualityError').hidden=true;renderQuality();try{qualityData=await api('/api/quality-summary',{source:qualitySource,days});qualityLoaded=true;}catch(e){$('qualityError').textContent='读取失败：'+e.message+'。已保留上次成功结果。';$('qualityError').hidden=false;}finally{qualityBusy=false;renderQuality();}}
// Quality tools use separate persisted settings, never modify the running task form.
async function qualityAction(payload){++qualityLoadSerial;const r=await api('/api/quality-summary',payload);qualityData=r;qualityLoaded=true;if(payload.action==='add_source')qualitySource=r.last_source;renderQuality();return r;}
function qualityDialog(title,subtitle){const d=el('dialog',undefined,'recordDialog qualityDialog'),shell=el('div',undefined,'qualityDialogShell'),head=el('header',undefined,'qualityDialogHead'),heading=el('div'),body=el('div',undefined,'qualityDialogBody'),foot=el('footer',undefined,'qualityDialogFoot'),error=el('p',undefined,'errorText qualityDialogError');error.hidden=true;heading.append(el('h2',title),el('p',subtitle,'muted'));head.append(heading,button('×',()=>d.close(),'secondary dialogClose'));d.setAttribute('aria-label',title);shell.append(head,body,error,foot);d.append(shell);return {d,body,foot,error};}
function qualityInput(label,value,type='text',options=[]){const w=el('label',undefined,'field'),i=el(type==='select'?'select':'input');if(type==='select'){for(const [v,text] of options){const o=el('option',text);o.value=v;i.append(o);}}else i.type=type;i.value=value??'';i.setAttribute('aria-label',label);w.append(el('span',label),i);return {w,i};}
// The picker is read-only and does not update the persisted quality summary.
async function openLinkTablePicker(destination){
  const {d,body,foot,error}=qualityDialog('读取表格并筛选 IP','从已有汇总任务或本地 / WebDAV XLSX 文件读取数据，筛选后导入当前 IP 列表。');d.classList.add('linkTableDialog');
  const source=qualityInput('表格来源','','select',[]),controls=el('div',undefined,'linkTableControls'),directBox=el('div',undefined,'linkTableControls'),filters=el('div',undefined,'linkTableControls'),status=el('p','请选择表格并读取。','muted'),list=el('div',undefined,'qualityDetailList linkTableList'),pager=el('div',undefined,'qualityDetailPager');
  let entries=[],data=null,serial=0,page=1,filtered=[],selected=[],loading=false;
  const task={sync_type:'local_table',target:'',webdav_profile:'default'},kind=qualityInput('文件来源','local_table','select',[['local_table','本地 XLSX'],['webdav_table','WebDAV XLSX']]),sheet=qualityInput('工作表（1 = 第一张）','1');
  const country=qualityInput('国家 / 地区','','select',[['','全部国家']]),days=qualityInput('日期范围','all','select',[['all','全部日期'],...['1','3','7','15','30'].map(x=>[x,'最近 '+x+' 天'])]),search=qualityInput('IP 搜索','', 'search'),latency=qualityInput('最大延迟（ms）','','number'),speed=qualityInput('最低平均速度（MB/s）','','number'),sort=qualityInput('排序','original','select',[['original','表格原始顺序'],['date','日期从新到旧'],['speed','平均速度从高到低'],['latency','延迟从低到高']]),limit=qualityInput('最多导入 IP','1000','number');
  for(const x of [latency,speed]){x.i.min='0';x.i.step='any';}limit.i.min='1';limit.i.max='1000';limit.i.step='1';search.i.placeholder='输入 IP 关键词';latency.i.placeholder='不限';speed.i.placeholder='不限';
  const append=el('input');append.type='checkbox';const appendLabel=el('label',undefined,'check');appendLabel.append(append,el('span','追加到已有列表（默认替换）'));
  const read=button('读取表格',load,'primary'),apply=button('导入筛选 IP',()=>{try{if(!data||!selected.length)throw Error('没有可导入的 IP');const text=selected.map(r=>r.ip).join('\n');const value=append.checked&&destination.value.trim()?destination.value.trim()+'\n'+text:text;const parsed=parsePastedLinkIps(value);if(parsed.invalid.length)throw Error('已有列表含无效 IP，请先修正或取消追加');destination.value=parsed.valid.join('\n');destination.dispatchEvent(new Event('input',{bubbles:true}));d.close();}catch(e){showError(e.message);}},'primary');
  const prev=button('上一页',()=>{page--;drawRows();}),next=button('下一页',()=>{page++;drawRows();}),pageLabel=el('span','','muted dialogPagerInfo'),navigation=el('div',undefined,'dialogPagerButtons');navigation.append(prev,next);pager.append(pageLabel,navigation);
  function showError(message){error.textContent=message;error.hidden=!message;}
  function clear(){++serial;data=null;loading=false;read.disabled=!source.i.value;page=1;filtered=[];selected=[];list.replaceChildren();status.textContent='请选择表格并读取。';apply.disabled=true;filters.hidden=true;pager.hidden=true;showError('');}
  function drawDirect(){directBox.replaceChildren();directBox.hidden=source.i.value!=='direct';if(directBox.hidden)return;task.sync_type=kind.i.value;directBox.append(kind.w);if(task.sync_type==='webdav_table'){const profile=qualityInput('WebDAV 连接组',task.webdav_profile,'select',taskProfileOptions('webdav'));profile.i.addEventListener('change',()=>{task.webdav_profile=profile.i.value;task.target='';clear();drawDirect();});directBox.append(profile.w);}directBox.append(sheet.w,pathField('表格路径',task,'target',null,'target',clear));}
  source.i.addEventListener('change',()=>{clear();drawDirect();});kind.i.addEventListener('change',()=>{task.target='';clear();drawDirect();});sheet.i.addEventListener('input',clear);
  for(const f of [country,days,search,latency,speed,sort,limit])f.i.addEventListener('input',()=>{page=1;draw();});
  controls.append(source.w,read);filters.append(country.w,days.w,search.w,latency.w,speed.w,sort.w,limit.w);body.append(controls,directBox,el('p','已有来源沿用优选汇总的表格字段设置；手动指定使用第一行表头自动识别。日期或测速列缺失时，对应筛选不可用。','muted'),filters,status,list,pager,appendLabel);foot.append(apply);clear();showDialog(d);
  try{const result=await api('/api/quality-summary');if(!d.open)return;entries=(result.sources||[]).filter(x=>x.kind==='local_table'||x.kind==='webdav_table');source.i.replaceChildren();for(const e of entries){const o=el('option',e.name+' · '+e.target);o.value=e.id;source.i.append(o);}const option=el('option','手动指定本地 / WebDAV 文件');option.value='direct';source.i.append(option);source.i.value=entries.find(x=>x.id===result.last_source)?.id||entries[0]?.id||'direct';clear();drawDirect();}catch(e){showError(e.message);const option=el('option','手动指定本地 / WebDAV 文件');option.value='direct';source.i.append(option);source.i.value='direct';read.disabled=false;drawDirect();}
  async function load(){if(loading)return;clear();const id=++serial;loading=true;read.disabled=true;status.textContent='正在读取实际表格…';try{const payload={action:'link_table',source:source.i.value};if(source.i.value==='direct'){const sh=sheet.i.value.trim()||'1';if(/^\d+$/.test(sh)&&Number(sh)<1)throw Error('工作表编号从 1 开始');if(!task.target.trim())throw Error('请选择表格文件');payload.direct={kind:task.sync_type,target:task.target,sheet:/^\d+$/.test(sh)?Number(sh)-1:sh,profile:task.webdav_profile};}const result=await api('/api/quality-summary',payload);if(id!==serial||!d.open)return;data=result;country.i.replaceChildren();const all=el('option','全部国家');all.value='';country.i.append(all);for(const name of [...new Set(data.rows.map(x=>x.country))].sort((a,b)=>a.localeCompare(b,'zh-CN'))){const o=el('option',name||'未填写国家');o.value=name?'country:'+name:'unknown';country.i.append(o);}country.i.disabled=!data.columns.country;days.i.disabled=!data.columns.date;days.i.value='all';latency.i.disabled=!data.columns.latency;latency.i.value='';speed.i.disabled=!data.columns.speed;speed.i.value='';sort.i.value='original';search.i.value='';filters.hidden=false;draw();}catch(e){if(id===serial){status.textContent='读取失败';showError(e.message);}}finally{if(id===serial){loading=false;read.disabled=false;}}}
  function draw(){if(!data)return;showError('');const limitN=Number(limit.i.value);if(!Number.isInteger(limitN)||limitN<1||limitN>1000||[latency,speed].some(x=>x.i.value!==''&&(!Number.isFinite(Number(x.i.value))||Number(x.i.value)<0))){selected=[];apply.disabled=true;status.textContent='请输入有效的非负筛选数值，导入数量须为 1～1000。';list.replaceChildren();pager.hidden=true;return;}
    let first='';if(!days.i.disabled&&days.i.value!=='all'){const from=new Date(data.today+'T00:00:00Z');from.setUTCDate(from.getUTCDate()-Number(days.i.value)+1);first=from.toISOString().slice(0,10);}
    filtered=data.rows.filter(r=>(!country.i.value||country.i.value===(r.country?'country:'+r.country:'unknown'))&&(!first||(r.date>=first&&r.date<=data.today))&&(!search.i.value.trim()||r.ip.toLowerCase().includes(search.i.value.trim().toLowerCase()))&&(latency.i.disabled||latency.i.value===''||(r.latency_ms!=null&&r.latency_ms<=Number(latency.i.value)))&&(speed.i.disabled||speed.i.value===''||(r.speed_mbs!=null&&r.speed_mbs>=Number(speed.i.value))));
    if(sort.i.value==='date')filtered.sort((a,b)=>b.date.localeCompare(a.date));if(sort.i.value==='speed')filtered.sort((a,b)=>(b.speed_mbs??-Infinity)-(a.speed_mbs??-Infinity));if(sort.i.value==='latency')filtered.sort((a,b)=>(a.latency_ms??Infinity)-(b.latency_ms??Infinity));
    const seen=new Set();filtered=filtered.filter(r=>{if(seen.has(r.ip))return false;seen.add(r.ip);return true;});selected=filtered.slice(0,limitN);status.textContent=`${data.sheet} · 读取 ${data.rows.length} 行 · 筛选去重 ${filtered.length} 个 IP · 将导入前 ${selected.length} 个`+(data.invalid?' · 跳过无效 IP '+data.invalid+' 行':'');apply.disabled=!selected.length;apply.textContent='导入 '+selected.length+' 个 IP';drawRows();}
  function drawRows(){list.replaceChildren();const table=el('table',undefined,'qualityDetailTable'),head=el('thead'),tr=el('tr');for(const h of ['IP 地址','国家 / 地区','日期','延迟','平均速度'])tr.append(el('th',h));head.append(tr);const tb=el('tbody');for(const r of selected.slice((page-1)*100,page*100)){const row=el('tr');for(const v of [r.ip,r.country,r.date,r.latency,r.speed])row.append(el('td',v||'—'));tb.append(row);}table.append(head,tb);list.append(table);if(!selected.length)list.append(el('p','没有符合条件的 IP。','qualityEmpty'));const pages=Math.max(1,Math.ceil(selected.length/100));pageLabel.textContent=`第 ${page} / ${pages} 页`;prev.disabled=page<=1;next.disabled=page>=pages;pager.hidden=!selected.length;}
}
function qualitySourceDialog(){
  if(!cfg||dirty){notice('请先保存系统及任务配置。');return;}
  const {d,body,foot,error}=qualityDialog('手动指定汇总来源','从现有连接组选择文件，独立保存，不会新增同步任务。');
  const kind=qualityInput('文件来源','local_table','select',[['local_table','本地 XLSX'],['webdav_table','WebDAV XLSX'],['github','GitHub TXT']]),name=qualityInput('来源名称（可选）',''),task={sync_type:'local_table',target:'',webdav_profile:'default',github_profile:'default'},grid=el('div',undefined,'qualityFormGrid'),dynamic=el('div',undefined,'qualityFormGrid');grid.append(kind.w,name.w);body.append(grid,dynamic);let sheet;
  function draw(){dynamic.replaceChildren();task.sync_type=kind.i.value;const service=task.sync_type==='github'?'github':'webdav';if(task.sync_type!=='local_table'){const profile=qualityInput('连接组',task[service+'_profile'],'select',taskProfileOptions(service));profile.i.addEventListener('change',()=>{task[service+'_profile']=profile.i.value;task.target='';draw();});dynamic.append(profile.w);}if(task.sync_type!=='github'){sheet=qualityInput('工作表（1 = 第一张）','1');dynamic.append(sheet.w);}dynamic.append(pathField('文件路径',task,'target',null,'target',()=>{}));}
  kind.i.addEventListener('change',()=>{task.target='';draw();});draw();const submit=button('添加来源',async()=>{submit.disabled=true;error.hidden=true;try{const sh=sheet?.i.value.trim()||'1';if(task.sync_type!=='github'&&/^\d+$/.test(sh)&&Number(sh)<1)throw Error('工作表编号从 1 开始');const selector=task.sync_type==='github'?0:/^\d+$/.test(sh)?Number(sh)-1:sh;await qualityAction({action:'add_source',kind:task.sync_type,target:task.target,name:name.i.value,sheet:selector,profile:task.sync_type==='github'?task.github_profile:task.webdav_profile});d.close();}catch(e){error.textContent=e.message;error.hidden=false;}finally{submit.disabled=false;}},'primary');foot.append(submit);showDialog(d);
}
function qualityLayoutDialog(){
  const source=qualityData?.sources?.find(s=>s.id===qualitySource);if(!source)return;if(source.kind!=='github'){qualityTableLayoutDialog(source);return;}
  const {d,body,foot,error}=qualityDialog('TXT 字段设置',source.name+' · '+source.target);d.classList.add('qualityMappingDialog');
  const saved=source.layout||source.suggested_layout||{};const current=saved.mode==='template'?{separator:' ',count:4,country:3,latency:2,speed:4}:({...{separator:' ',count:4,country:3,latency:2,speed:4},...saved});
  const roles=[['','忽略'],['country','国家 / 地区'],['latency','延迟'],['speed','平均速度']];const roleNames=Object.fromEntries(roles);
  const note=el('div','读取真实样本后，选择字段用途或手动编写提取模板。拖动字段可调整预览顺序，原始位置不变；IP 始终固定在首位。','qualityHint');
  const presets=[[' ','空格 / 连续空白'],['|','竖线 |'],[' | ','空格 + 竖线 + 空格'],['\t','Tab 制表符'],[',','逗号 ,'],[';','分号 ;'],['custom','自定义']];
  const separator=qualityInput('字段分隔方式',presets.some(([v])=>v===current.separator)?current.separator:'custom','select',presets),custom=qualityInput('自定义分隔符',current.separator),controls=el('div',undefined,'qualityMappingControls'),read=button('读取样本',()=>load(),'primary');
  const sampleChoice=qualityInput('用于设置的样本行','','select',[]),sample=el('pre','正在读取实际文件…','qualitySample'),mapping=el('div',undefined,'qualityMappingFields'),preview=el('div',undefined,'qualityMappingPreview'),status=el('p','','muted'),split=el('div',undefined,'qualityMappingSplit'),left=el('section',undefined,'qualityMappingPane'),right=el('section',undefined,'qualityMappingPane');
  let data=null,chosen=0,assigned={},count=0,loadedSep=null,request=0,fieldOrder=[],manualOrder=saved.mode==='template'?[...saved.order]:['country','latency','speed'],manualRows=[],checkedRule=null,ruleRequest=0,ruleTimer=0;
  const mode=qualityInput('提取方式',saved.mode==='template'?'template':'split','select',[['split','字段拆分 · 可视化'],['template','手动编辑规则 · 模板']]);
  const manual=el('section',undefined,'qualityManualRule'),rule=el('textarea');rule.setAttribute('aria-label','手动提取模板');rule.rows=3;rule.spellcheck=false;rule.value=saved.rule||'{ip} #{country}| 延迟{latency}| {ignore} 速度{speed}';
  const ruleStatus=el('p','','muted'),manualFields=el('div',undefined,'qualityMappingFields'),ruleButtons=el('div',undefined,'qualityRuleButtons');
  const tokens=[['ip','IP'],['country','国家 / 地区'],['latency','延迟'],['speed','平均速度'],['ignore','忽略内容']];
  const isManual=()=>mode.i.value==='template';
  function insertToken(key){const start=rule.selectionStart,end=rule.selectionEnd;rule.setRangeText('{'+key+'}',start,end,'end');rule.focus();queueRule();}
  for(const [key,label] of tokens)ruleButtons.append(button('+ '+label,()=>insertToken(key),'secondary'));
  manual.append(el('div','将样本中的实际值选中，再点击下方占位符替换。分隔符、前后缀保留原样；{ignore} 可重复使用。空白匹配一个或多个空白字符。','qualityHint'),el('span','提取模板','muted'),rule,ruleButtons);
  const ruleTools=el('div',undefined,'qualityRuleButtons');ruleTools.append(button('复制当前样本到模板',()=>{if(!data?.lines?.length)return;rule.value=data.lines[chosen];queueRule();rule.focus();}),button('套用示例',()=>{rule.value='{ip} #{country}| 延迟{latency}| {ignore} 速度{speed}';queueRule();}),button('验证规则',()=>checkRule(),'primary'));manual.append(ruleTools,ruleStatus,manualFields);
  rule.addEventListener('input',queueRule);
  function queueRule(){++ruleRequest;checkedRule=null;manualRows=[];clearTimeout(ruleTimer);ruleStatus.textContent='等待验证规则…';updatePreview();ruleTimer=setTimeout(checkRule,250);}
  async function checkRule(){clearTimeout(ruleTimer);if(!isManual()||!data?.lines?.length||!d.open)return;const id=++ruleRequest,text=rule.value;checkedRule=null;updatePreview();ruleStatus.textContent='正在验证…';try{const r=await api('/api/quality-summary',{source:source.id,action:'rule_preview',lines:data.lines,rule:text});if(id!==ruleRequest||!d.open||!isManual())return;manualRows=r.rows||[];checkedRule=text;ruleStatus.textContent=`已识别 ${manualRows.filter(Boolean).length} / ${data.lines.length} 条样本，未匹配的行不会参与统计或删除。`;drawManual();updatePreview();}catch(e){if(id===ruleRequest&&d.open){manualRows=[];checkedRule=null;ruleStatus.textContent=e.message;drawManual();updatePreview();}}}
  function sortHandle(tb,row,items,item,redraw,label){const h=el('button','⠿','qualitySortHandle');h.type='button';h.title='拖动排序，也可用上下方向键';h.setAttribute('aria-label','排序 '+label);h.setAttribute('aria-keyshortcuts','ArrowUp ArrowDown');const move=to=>{if(moveTask(items,item,to))redraw();};h.addEventListener('keydown',e=>{if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();move(items.indexOf(item)+(e.key==='ArrowUp'?-1:1));}});let drag=null;function clear(){for(const r of tb.children)r.classList.remove('qualityDropBefore','qualityDropAfter');}
    function locate(y){clear();const others=[...tb.children].filter(r=>r!==row&&r.dataset.sortable==='1');let i=others.findIndex(r=>{const b=r.getBoundingClientRect();return y<b.top+b.height/2;});if(i<0)i=others.length;if(others.length)(others[i]||others.at(-1)).classList.add(i<others.length?'qualityDropBefore':'qualityDropAfter');return i;}
    h.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();drag={id:e.pointerId,y:e.clientY,moved:false};h.setPointerCapture(e.pointerId);});h.addEventListener('pointermove',e=>{if(!drag||drag.id!==e.pointerId)return;if(Math.abs(e.clientY-drag.y)>4)drag.moved=true;if(drag.moved)locate(e.clientY);});h.addEventListener('pointerup',e=>{if(!drag||drag.id!==e.pointerId)return;const moved=drag.moved,to=locate(e.clientY);drag=null;clear();if(moved)move(to);});for(const type of ['pointercancel','lostpointercapture'])h.addEventListener(type,()=>{drag=null;clear();});return h;
  }
  function drawManual(){manualFields.replaceChildren();const t=el('table',undefined,'qualityDetailTable qualityFieldTable'),tb=el('tbody');const head=el('thead'),hr=el('tr');for(const v of ['排序','字段用途','识别结果'])hr.append(el('th',v));head.append(hr);t.append(head);for(const k of manualOrder){const row=el('tr');row.dataset.sortable='1';row.append(el('td'),el('td',roleNames[k]),el('td',manualRows[chosen]?.[k]||'—','qualityRawValue'));row.firstChild.append(sortHandle(tb,row,manualOrder,k,()=>{drawManual();updatePreview();},roleNames[k]));tb.append(row);}t.append(tb);manualFields.append(t);}

  function sep(){return separator.i.value==='custom'?custom.i.value:separator.i.value;}
  custom.w.hidden=separator.i.value!=='custom';controls.append(mode.w,separator.w,custom.w,read);
  left.append(el('h3','原始样本与字段识别'),sampleChoice.w,sample,mapping,manual);right.append(el('h3','清理后的输出预览'),status,preview);split.append(left,right);body.append(note,controls,split);
  const save=button('保存字段设置',async()=>{save.disabled=true;error.hidden=true;try{if(isManual()?checkedRule!==rule.value||!manualRows.some(Boolean):loadedSep!==sep()||!complete())throw Error('请先读取样本并完成有效的规则设置');const layout=isManual()?{mode:'template',rule:rule.value,order:manualOrder}:{separator:loadedSep,count,country:assigned.country,latency:assigned.latency,speed:assigned.speed,...(fieldOrder.some((x,i)=>x!==i+2)?{field_order:fieldOrder}:{})};await qualityAction({source:source.id,action:'layout',layout});d.close();}catch(e){error.textContent=e.message;error.hidden=false;updatePreview();}},'primary');save.disabled=true;foot.append(el('span','设置只用于统计，不会改变原文件。','muted qualityMappingFootNote'),save);
  function complete(){return count>=4&&count<=100&&['country','latency','speed'].every(k=>Number.isInteger(assigned[k])&&assigned[k]>=2&&assigned[k]<=count)&&new Set(Object.values(assigned)).size===3;}
  function infer(fields,values){
    assigned={};const validCountry=(v)=>v&&/[^\d\s.,|#;:+\-]/u.test(v)&&!/^\d/.test(v);
    if(saved.mode!=='template'&&(source.layout||source.suggested_layout)&&current.separator===sep()&&current.count===fields.length&&['country','latency','speed'].every(k=>Number.isInteger(current[k])&&current[k]>=2&&current[k]<=fields.length)&&new Set([current.country,current.latency,current.speed]).size===3){assigned={country:current.country,latency:current.latency,speed:current.speed};return;}
    const options=fields.slice(1).map((raw,i)=>({raw,pos:i+2,v:values[i+1]||{}}));
    for(const [key,pattern] of [['latency',/(?:延迟|时延|latency|delay|ping|\d\s*(?:ms|毫秒|μs|us)\b)/i],['speed',/(?:速率|速度|网速|speed|rate|\d\s*[KMGT]?(?:i?B\/s|bps))/i]]){
      const matches=options.filter(x=>x.v[key]&&pattern.test(x.raw));if(matches.length===1)assigned[key]=matches[0].pos;
    }
    const countries=options.filter(x=>!Object.values(assigned).includes(x.pos)&&validCountry(x.v.country)&&!x.v.latency&&!x.v.speed&&!/\d/.test(x.v.country));if(countries.length===1)assigned.country=countries[0].pos;
  }
  function updatePreview(){
    const order=isManual()?manualOrder:fieldOrder.map(pos=>Object.keys(assigned).find(k=>assigned[k]===pos)).filter(Boolean);const shown=order.length===3?order:['country','latency','speed'];
    preview.replaceChildren();const table=el('table',undefined,'qualityDetailTable'),head=el('thead'),tr=el('tr');for(const name of ['IP 地址',...shown.map(k=>roleNames[k])])tr.append(el('th',name));head.append(tr);table.append(head);const tb=el('tbody');let matched=0;
    if(isManual()){for(const item of manualRows){if(!item)continue;const row=el('tr');for(const v of [item.ip,...shown.map(k=>item[k])])row.append(el('td',v));tb.append(row);matched++;}}else if(data&&complete())for(let i=0;i<data.fields.length;i++){const fields=data.fields[i],values=data.values?.[i];if(!fields||fields.length!==count||fields.some(x=>!x))continue;const country=values?.[assigned.country-1]?.country??fields[assigned.country-1],lat=values?.[assigned.latency-1]?.latency??fields[assigned.latency-1],speed=values?.[assigned.speed-1]?.speed??fields[assigned.speed-1];if(!country||!lat||!speed)continue;const row=el('tr');for(const v of [fields[0],...shown.map(k=>({country,latency:lat,speed})[k])])row.append(el('td',v));tb.append(row);matched++;}
    table.append(tb);preview.append(table);if(!matched)preview.append(el('p',isManual()?'验证手动模板后显示识别结果。':complete()?'没有完整的可预览样本，请核对字段选择。':'选择国家、延迟、平均速度三个字段后显示预览。','qualityEmpty'));
    if(isManual()){status.textContent=`${matched} 条匹配样本 · 按拖拽顺序预览`;save.disabled=checkedRule!==rule.value||!matched;return;}status.textContent=data?(complete()?`${matched} / ${data.lines.length} 条样本具有完整的清理结果；实际统计按所选字段位置处理。`:'请为三个字段各选择一个不同的位置。'):'请先读取样本。';save.disabled=loadedSep!==sep()||!complete()||!matched;
  }
  function drawFields(){
    mapping.replaceChildren();const fields=data?.fields?.[chosen];if(!fields){count=0;mapping.append(el('p','该行没有可识别的 IP，请选择其他样本或调整分隔符。','qualityEmpty'));updatePreview();return;}
    const table=el('table',undefined,'qualityDetailTable qualityFieldTable'),head=el('thead'),tr=el('tr');for(const name of ['排序 / 原位置','实际内容','字段用途'])tr.append(el('th',name));head.append(tr);table.append(head);const tb=el('tbody');
    if(fieldOrder.length!==fields.length-1||fieldOrder.some(p=>p>fields.length)){fieldOrder=Array.from({length:fields.length-1},(_,i)=>i+2);} [1,...fieldOrder].forEach((pos)=>{const i=pos-1,raw=fields[i],row=el('tr'),value=el('td',raw||'（空）','qualityRawValue'),cell=el('td'),sort=el('td',undefined,'qualitySortCell');if(i!==0){row.dataset.sortable='1';sort.append(sortHandle(tb,row,fieldOrder,pos,drawFields,'原第 '+pos+' 项'));}sort.append(el('span',String(pos),'muted'));row.append(sort,value);if(i===0)cell.append(el('span','IP 地址 · 固定','tag good'));else{const selection=el('select');selection.setAttribute('aria-label','第 '+pos+' 项用途');for(const [k,label] of roles){const opt=el('option',label);opt.value=k;selection.append(opt);}selection.value=Object.keys(assigned).find(k=>assigned[k]===pos)||'';selection.addEventListener('change',()=>{for(const k of Object.keys(assigned))if(assigned[k]===pos)delete assigned[k];if(selection.value)assigned[selection.value]=pos;drawFields();updatePreview();});cell.append(selection);}row.append(cell);tb.append(row);});table.append(tb);mapping.append(table);updatePreview();
  }
  function choose(index,reset=false){chosen=index;sampleChoice.i.value=String(index);sample.textContent=data.lines[index]||'文件为空';const fields=data.fields[index];if(reset||count!==fields?.length){count=fields?.length||0;fieldOrder=(current.separator===sep()&&current.field_order?.length===count-1)?[...current.field_order]:Array.from({length:Math.max(0,count-1)},(_,i)=>i+2);if(fields)infer(fields,data.values?.[index]||[]);else assigned={};}if(isManual()){drawManual();queueRule();}else drawFields();}
  sampleChoice.i.addEventListener('change',()=>choose(Number(sampleChoice.i.value)));
  function invalidate(){++request;++ruleRequest;checkedRule=null;manualRows=[];fieldOrder=[];loadedSep=null;data=null;count=0;assigned={};read.disabled=false;sampleChoice.i.replaceChildren();sample.textContent='分隔方式已更改，请重新读取样本。';mapping.replaceChildren();updatePreview();}
  function showMode(){const m=isManual();separator.w.hidden=m;custom.w.hidden=m||separator.i.value!=='custom';mapping.hidden=m;manual.hidden=!m;if(m){drawManual();queueRule();}else{++ruleRequest;clearTimeout(ruleTimer);drawFields();}}mode.i.addEventListener('change',()=>{showMode();if(!data)load();});
  separator.i.addEventListener('change',()=>{custom.w.hidden=separator.i.value!=='custom';invalidate();});custom.i.addEventListener('input',invalidate);
  async function load(){const id=++request,chosenSep=sep();++ruleRequest;clearTimeout(ruleTimer);checkedRule=null;manualRows=[];data=null;loadedSep=null;read.disabled=true;save.disabled=true;error.hidden=true;try{const r=await api('/api/quality-summary',{source:source.id,action:'sample',separator:chosenSep});if(id!==request||!d.open)return;data=r;loadedSep=chosenSep;sampleChoice.i.replaceChildren();for(let i=0;i<r.lines.length;i++){const opt=el('option',`样本 ${i+1} · ${r.fields[i]?.length??0} 项 · ${r.fields[i]?.[0]||'无法识别 IP'}`);opt.value=String(i);sampleChoice.i.append(opt);}const first=r.fields.findIndex(f=>f&&f.length>=4);if(!r.lines.length){checkedRule=null;manualRows=[];count=0;assigned={};sample.textContent='文件为空，暂无可用于识别的样本。';mapping.replaceChildren();updatePreview();}else choose(Math.max(first,0),true);}catch(e){if(id===request){error.textContent=e.message;error.hidden=false;loadedSep=null;updatePreview();}}finally{if(id===request)read.disabled=false;}}
  showDialog(d);showMode();load();d.addEventListener('close',()=>{clearTimeout(ruleTimer);++ruleRequest;++request;});
}
function qualityTableLayoutDialog(source){
  const {d,body,foot,error}=qualityDialog('表格字段设置',source.name+' · '+source.target);d.classList.add('qualityMappingDialog','qualityTableDialog');
  const saved=source.table_layout||null,initialSheet=saved?.sheet??source.sheet??0;
  const sheet=qualityInput('工作表',JSON.stringify(initialSheet),'select',[[JSON.stringify(initialSheet),typeof initialSheet==='number'?'第 '+(initialSheet+1)+' 张':initialSheet]]),header=qualityInput('表头行',saved?.header_row??1,'number'),start=qualityInput('数据起始行',saved?.start_row??2,'number');
  for(const input of [header.i,start.i]){input.min=1;input.max=1048576;input.step=1;}
  const roles=[['date','日期'],['ip','IP 地址'],['country','国家 / 地区'],['region','地区码'],['latency','延迟'],['speed','平均速度']];
  let sample=null,selection={},aliases={},request=0,loadedKey='',saving=false;
  const controls=el('div',undefined,'qualityTableControls'),split=el('div',undefined,'qualityMappingSplit'),left=el('section',undefined,'qualityMappingPane'),right=el('section',undefined,'qualityMappingPane'),fields=el('div',undefined,'qualityMappingFields'),preview=el('div',undefined,'qualityMappingPreview'),status=el('p','正在读取表格…','muted'),warning=el('p','','qualityTableWarning'),sampleBox=el('div',undefined,'qualityTableSamples');warning.hidden=true;
  const read=button('读取样本',()=>load(),'primary'),infer=button('按表头自动匹配',()=>{if(!sample)return;selection={...sample.suggested};aliases={};draw();}),restore=button('恢复自动识别',async()=>{if(!(await uiConfirm('恢复原有表头自动识别方式？自定义字段及旧统计缓存将被清除，不修改源文件。',{"title":"恢复自动识别","confirmText":"恢复默认","tone":"warning"})))return;try{await qualityAction({source:source.id,action:'table_layout',layout:null});d.close();}catch(e){error.textContent=e.message;error.hidden=false;}});
  const save=button('保存字段设置',async()=>{if(!ready()||saving)return;saving=true;save.disabled=true;read.disabled=true;restore.disabled=true;error.hidden=true;try{const layout={sheet:sample.sheet,header_row:Number(header.i.value),start_row:Number(start.i.value),headers:{}};for(const [key] of roles){layout[key]=selection[key]||null;if(layout[key])layout.headers[key]=aliases[key]?.trim()?normalizeColumnSelector('表头:'+aliases[key]):sample.columns.find(c=>c.column===layout[key]).header;}await qualityAction({source:source.id,action:'table_layout',layout});d.close();notice('表格字段已保存，请点击统计周期重新读取。');}catch(e){error.textContent=e.message;error.hidden=false;}finally{saving=false;read.disabled=false;restore.disabled=!saved;save.disabled=!ready();}},'primary');
  controls.append(sheet.w,header.w,start.w,read);const tools=el('div',undefined,'qualityTableFieldTools');tools.append(el('h3','字段对应关系'),infer);left.append(tools,fields);right.append(el('h3','实际数据预览'),status,preview);split.append(left,right);
  const samplePane=el('section',undefined,'qualityMappingPane');samplePane.append(el('h3','原始表格样本'),el('p','以下仅为读取样本，不会修改表格；横向滚动可查看其他列。','muted'),sampleBox);
  body.append(el('div','可自由指定列，不要求日期在 A 列、IP 在 B 列。日期、IP、国家必须设置；地区码、延迟和速度可留空。保存后按表头动态定位；可填多个别名（用 | 分隔）。缺失或重复匹配时停止处理。','qualityHint'),controls,warning,split,samplePane);
  const footNote=el('span','设置仅作用于当前优选汇总来源，不改变同步任务或 DNS 任务。','muted qualityMappingFootNote');foot.append(footNote,restore,save);restore.disabled=!saved;save.disabled=true;infer.disabled=true;
  const key=()=>JSON.stringify([sheet.i.value,header.i.value,start.i.value]);
  function ready(){const cols=roles.map(([k])=>selection[k]).filter(Boolean);return !!sample&&loadedKey===key()&&['date','ip','country'].every(k=>selection[k])&&new Set(cols).size===cols.length&&cols.every(c=>sample.columns.some(v=>v.column===c));}
  function makeTable(titles,rows){const t=el('table',undefined,'qualityDetailTable'),head=el('thead'),hr=el('tr'),tb=el('tbody');for(const title of titles)hr.append(el('th',title));head.append(hr);for(const values of rows){const tr=el('tr');for(const value of values)tr.append(el('td',String(value??'—')||'—'));tb.append(tr);}t.append(head,tb);return t;}
  function draw(){fields.replaceChildren();preview.replaceChildren();sampleBox.replaceChildren();infer.disabled=!sample;save.disabled=!ready()||saving;
    if(!sample){fields.append(el('p','请读取工作表样本。','qualityEmpty'));preview.append(el('p','暂无预览','qualityEmpty'));status.textContent='请先读取表格';return;}
    const t=el('table',undefined,'qualityDetailTable qualityTableMap'),head=el('thead'),hr=el('tr'),tb=el('tbody');for(const text of ['字段用途','对应表格列'])hr.append(el('th',text));head.append(hr);t.append(head);
    for(const [role,label] of roles){const row=el('tr'),cell=el('td'),sel=el('select');sel.setAttribute('aria-label',label+'列');const blank=el('option',['region','latency','speed'].includes(role)?'不提取':'请选择');blank.value='';sel.append(blank);for(const c of sample.columns){const opt=el('option',c.column+' · '+(c.header||'（无表头）'));opt.value=c.column;sel.append(opt);}sel.value=selection[role]||'';sel.addEventListener('change',()=>{selection[role]=sel.value||null;delete aliases[role];draw();});const names=el('input');names.placeholder='表头别名（可选，| 分隔）';names.value=aliases[role]||'';names.disabled=!selection[role];names.onchange=()=>{try{if(!names.value.trim()){delete aliases[role];return;}const selector=normalizeColumnSelector('表头:'+names.value);const index=resolveColumnSelector(selector,sample.columns.map(c=>c.header));if(sample.columns[index]?.column!==selection[role])throw Error('别名必须匹配当前所选列');aliases[role]=names.value.trim();}catch(e){names.value=aliases[role]||'';fail(e);}};cell.append(sel,names);row.append(el('td',label),cell);tb.append(row);}t.append(tb);fields.append(t);
    if(ready()){let valid=0;const rows=sample.rows.map(r=>{const value=k=>{const i=sample.columns.findIndex(c=>c.column===selection[k]);return r.clean[i]?.[k]||'—';};if(value('date')!=='—'&&value('ip')!=='—')valid++;return [value('date').replaceAll('-','/'),value('ip'),value('country'),value('region'),value('latency'),value('speed')];});preview.append(makeTable(['日期','IP 地址','国家 / 地区','地区码','延迟','平均速度'],rows));status.textContent=`${valid} / ${rows.length} 条样本具有有效日期和 IP；实际统计再按周期筛选及去重。`;}
    else{preview.append(el('p','请选择三个必填字段，并确保各列不重复。','qualityEmpty'));status.textContent='待完成字段设置';}
    sampleBox.append(makeTable(['行号',...sample.columns.map(c=>c.column+' · '+(c.header||'无表头'))],sample.rows.map(r=>[r.row,...r.values])));if(!sample.rows.length)sampleBox.append(el('p','当前工作表暂无数据样本。','qualityEmpty'));
  }
  function invalidate(){++request;sample=null;loadedKey='';warning.hidden=true;error.hidden=true;read.disabled=false;draw();}
  for(const input of [sheet.i,header.i,start.i])input.addEventListener('change',invalidate);
  async function load(){const id=++request,requested=key();read.disabled=true;save.disabled=true;error.hidden=true;warning.hidden=true;sample=null;draw();status.textContent='正在读取工作表…';try{const result=await api('/api/quality-summary',{source:source.id,action:'table_sample',sheet:JSON.parse(sheet.i.value),header_row:Number(header.i.value),start_row:Number(start.i.value)});if(id!==request||!d.open||requested!==key())return;
    sheet.i.replaceChildren();for(const name of result.sheets){const o=el('option',name);o.value=JSON.stringify(name);sheet.i.append(o);}if(result.missing_sheet){sheet.i.value=JSON.stringify(result.sheets[0]);warning.textContent='原工作表不存在，请重新选择工作表后读取样本。';warning.hidden=false;return;}
    sheet.i.value=JSON.stringify(result.sheet);sample=result;loadedKey=key();selection={...result.suggested};aliases={};const changed=[];if(saved&&saved.sheet===result.sheet&&saved.header_row===Number(header.i.value)){for(const [role,label] of roles){const col=saved[role];if(!col){selection[role]=null;continue;}try{const expected=saved.headers[role];if(expected){const names=columnSelectorNames(expected)||[expected],keys=new Set(names.map(columnHeaderKey)),hits=result.columns.filter(c=>keys.has(columnHeaderKey(c.header)));if(hits.length!==1)throw Error('表头匹配异常');selection[role]=hits[0].column;if(expected.startsWith('表头:'))aliases[role]=expected.slice(3);}else if(result.columns.find(c=>c.column===col)?.header==='')selection[role]=col;else throw Error('无表头');}catch(_){selection[role]=null;changed.push(label);}}}
    if(changed.length||result.truncated){warning.textContent=(changed.length?'表头发生变化，请重新选择：'+changed.join('、')+'。':'')+(result.truncated?'样本最多展示前 256 列。':'');warning.hidden=false;}draw();
    }catch(e){if(id===request&&d.open){error.textContent=e.message;error.hidden=false;status.textContent='读取失败，请检查文件或行号。';}}finally{if(id===request)read.disabled=false;}}
  showDialog(d);load();d.addEventListener('close',()=>{++request;});
}
async function qualityCountryDialog(source,country,label,deleteFocus=false){
  const {d,body,foot,error}=qualityDialog(label+' · 优选 IP 明细','最近一次统计快照 · 可按地区码筛选、分组复制 IP');
  const status=el('p','正在加载…','muted'),toolbar=el('div',undefined,'qualityDetailToolbar'),
    search=el('input'),regionSummary=el('div',undefined,'qualityRegionSummary'),
    list=el('div',undefined,'qualityDetailList'),pager=el('div',undefined,'qualityDetailPager'),
    regionSelect=el('select');
  search.type='search';search.placeholder='搜索 IP 或地区码';search.setAttribute('aria-label','搜索 IP 或地区码');
  regionSelect.setAttribute('aria-label','按地区码筛选');
  body.append(status,toolbar,regionSummary,list,pager);
  let detail,rows=[],page=1,pageSize=uiPreference('quality.detailPageSize',100),pages=1,selectedRegion='';
  if(!validPageSize(pageSize))pageSize=100;
  const prev=button('上一页',()=>{page--;draw();}),next=button('下一页',()=>{page++;draw();}),
    pageLabel=el('span','','muted qualityPageLabel'),controls=el('div',undefined,'qualityPageControls'),
    size=el('select'),jump=el('input');
  bindPageSizeSelect(size,pageSize,value=>{pageSize=value;uiRemember('quality.detailPageSize',value);page=1;draw();},' IP/页');
  size.setAttribute('aria-label','每页 IP 数量');jump.type='number';jump.min=1;jump.step=1;jump.value=1;jump.setAttribute('aria-label','跳转页码');
  function go(){const n=Number(jump.value);page=Number.isFinite(n)?Math.max(1,Math.min(pages,Math.trunc(n))):page;draw();}
  jump.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();go();}});
  const first=button('首页',()=>{page=1;draw();}),last=button('末页',()=>{page=pages;draw();}),goBtn=button('跳转',go);
  const navigation=el('div',undefined,'qualityDetailNav'),jumping=el('div',undefined,'qualityDetailJump');
  for(const [b,label,icon] of [[first,'首页','«'],[prev,'上一页','‹'],[next,'下一页','›'],[last,'末页','»']]){b.dataset.pagerIcon=icon;b.setAttribute('aria-label',label);b.title=label;}
  navigation.append(first,prev,next,last);jumping.append(el('label','前往','muted qualityDetailJumpLabel'),jump,goBtn);
  controls.append(size,navigation,jumping);pager.append(pageLabel,controls);
  const close=button('关闭',()=>d.close()),
    copyAll=button('复制全部 IP',()=>copy(rows.map(x=>x.ip).join('\n'))),
    copyRegion=button('复制所选地区 IP',()=>{const selected=rowsForRegion(selectedRegion);copy(selected.map(row=>row.ip).join('\n'));notice('已复制 '+selected.length+' 个 IP。');}),
    copyDetail=button('复制全部明细',()=>copy(['IP\t地区码\t延迟\t平均速度',...rows.map(x=>[x.ip,x.region_code||'—',x.latency||'—',x.speed||'—'].join('\t'))].join('\n'))),
    copyGrouped=button('按地区码分组复制',()=>{const groups=new Map();for(const row of rows){const code=row.region_code||'未填写地区码';if(!groups.has(code))groups.set(code,[]);groups.get(code).push(row.ip);}const ordered=[...groups.entries()].sort((a,b)=>a[0]==='未填写地区码'?1:b[0]==='未填写地区码'?-1:b[1].length-a[1].length||a[0].localeCompare(b[0]));copy(ordered.flatMap(([code,ips])=>[code+'（'+ips.length+'）',...ips,'']).join('\n'));}),
    del=button('删除该国家数据',async()=>{if(!detail)return;const msg=`永久删除源文件中「${label}」的 ${detail.delete_count} 行数据？范围为该文件全部日期（不是仅当前周期），其他国家保留。此操作不直接修改 Cloudflare DNS，自动同步以后可能重新加入这些 IP。`;if(!(await uiConfirm(msg,{"title":"删除国家数据","confirmText":"永久删除","tone":"danger"})))return;del.disabled=true;error.hidden=true;try{const r=await qualityAction({source,action:'delete',country,version:detail.version,updated:detail.updated,confirm:true});d.close();notice('已删除 '+r.removed+' 行，统计已更新。');}catch(e){error.textContent=e.message;error.hidden=false;}finally{del.disabled=false;}},'danger');
  copyAll.disabled=copyRegion.disabled=copyDetail.disabled=copyGrouped.disabled=del.disabled=true;
  toolbar.append(search,regionSelect,copyAll,copyRegion,copyDetail,copyGrouped);foot.append(del,close);showDialog(d);
  function rowsForRegion(code){return rows.filter(row=>code==='__unassigned__'?!row.region_code:row.region_code===code);}
  function drawRegionSummary(){
    regionSummary.replaceChildren();
    const groups=detail?.region_counts||[],unassigned=detail?.unassigned_region_count||0;
    if(!groups.length&&!unassigned){
      const hint=detail?.region_supported===false?'当前 TXT 来源没有可映射的地区码列。':detail?.region_column?'已指定地区码列，但该国家没有地区码数据。':'尚未配置地区码列；如源表包含地区码，请在「表格字段设置」中指定。';
      regionSummary.append(el('span',hint,'muted'));
      return;
    }
    regionSummary.append(el('strong','地区码统计'));
    for(const item of groups){
      const chip=button(item.code+' · '+item.count+' 个',()=>{selectedRegion=item.code;regionSelect.value=selectedRegion;page=1;draw();const ips=rowsForRegion(item.code).map(row=>row.ip);copy(ips.join('\n'));notice('已复制 '+item.code+' 的 '+ips.length+' 个 IP。');},'secondary qualityRegionChip');
      chip.title='筛选并复制 '+item.code+' 的 '+item.count+' 个 IP';regionSummary.append(chip);
    }
    if(unassigned){
      const chip=button('未填写 · '+unassigned+' 个',()=>{selectedRegion='__unassigned__';regionSelect.value=selectedRegion;page=1;draw();const ips=rowsForRegion(selectedRegion).map(row=>row.ip);copy(ips.join('\n'));notice('已复制 '+ips.length+' 个未填写地区码的 IP。');},'secondary qualityRegionChip');
      chip.title='筛选并复制未填写地区码的 IP';regionSummary.append(chip);
    }
    if(detail?.region_supported===false)regionSummary.append(el('span','当前 TXT 来源没有可映射的地区码列。','muted'));
    else if(!detail?.region_column)regionSummary.append(el('span','地区码列尚未配置；请在「表格字段设置」中指定。','muted'));
  }
  function draw(){
    const term=search.value.trim().toLowerCase();
    const filtered=rows.filter(row=>{
      const code=(row.region_code||'').toLowerCase();
      const matchesText=!term||row.ip.toLowerCase().includes(term)||code.includes(term);
      const matchesRegion=!selectedRegion||(selectedRegion==='__unassigned__'?!row.region_code:row.region_code===selectedRegion);
      return matchesText&&matchesRegion;
    });
    pages=Math.max(1,Math.ceil(filtered.length/pageSize));page=Math.max(1,Math.min(page,pages));list.replaceChildren();
    const table=el('table',undefined,'qualityDetailTable'),thead=el('thead'),head=el('tr');
    for(const title of ['IP 地址','地区码','延迟','平均速度','操作'])head.append(el('th',title));
    thead.append(head);const tb=el('tbody');
    for(const row of filtered.slice((page-1)*pageSize,page*pageSize)){
      const tr=el('tr');
      tr.append(el('td',row.ip,'qualityIp'),el('td',row.region_code||'—'),el('td',row.latency||'—'),el('td',row.speed||'—'));
      const td=el('td');td.append(button('复制 IP',()=>copy(row.ip)),button('复制整行',()=>copy([row.ip,row.region_code||'—',row.latency||'—',row.speed||'—'].join('\t'))));
      td.classList.add('qualityCopyCell');tr.append(td);tb.append(tr);
    }
    table.append(thead,tb);list.append(table);if(!filtered.length)list.append(el('p','没有匹配的 IP','qualityEmpty'));
    bindTableFit(table,pageSize);pageLabel.textContent=`${filtered.length} 个 IP · 第 ${page}/${pages} 页`;
    first.disabled=prev.disabled=page<=1;last.disabled=next.disabled=page>=pages;jump.max=pages;jump.value=page;goBtn.disabled=jump.disabled=pages<=1;list.scrollTop=0;
    copyRegion.disabled=!selectedRegion;
  }
  regionSelect.addEventListener('change',()=>{selectedRegion=regionSelect.value;page=1;draw();});
  search.addEventListener('input',()=>{page=1;draw();});
  try{
    detail=await api('/api/quality-summary',{source,action:'detail',country});if(!d.open)return;
    rows=detail.rows||[];
    const groups=detail.region_counts||[];
    status.textContent=`当前统计 ${rows.length} 个唯一 IP · 地区码 ${groups.length} 种 · 全文件可删除 ${detail.delete_count} 行 · ${fmt(detail.updated)}`;
    regionSelect.replaceChildren();const all=el('option','全部地区码');all.value='';regionSelect.append(all);
    for(const item of groups){const option=el('option',item.code+' · '+item.count+' 个');option.value=item.code;regionSelect.append(option);}
    if((detail.unassigned_region_count||0)>0){const option=el('option','未填写地区码 · '+detail.unassigned_region_count+' 个');option.value='__unassigned__';regionSelect.append(option);}
    regionSelect.disabled=groups.length===0&&!(detail.unassigned_region_count||0);
    copyAll.disabled=copyDetail.disabled=copyGrouped.disabled=!rows.length;del.disabled=!detail.delete_count;
    drawRegionSummary();draw();
    if(deleteFocus){const warning=el('p','删除针对整个源文件中该国家的有效 IP 行，不限统计周期。请核对后点击底部删除。','qualityHint');body.prepend(warning);del.focus();}
  }catch(e){status.textContent='无法读取明细';error.textContent=e.message;error.hidden=false;}
}
let dnsOverviewPreviewRequest=0;
// Result dialogs are attached to body, independent of the current navigation page.
let syncPreviewRequest=0;
function closeResultDialog(id){const panel=$(id),dialog=panel.closest('dialog.resultDialog');if(dialog?.open)dialog.close();else panel.hidden=true;}
function openResultDialog(id,title){const panel=$(id);if(panel.closest('dialog.resultDialog')?.open)return;const d=el('dialog',undefined,'resultDialog '+(id==='historyPanel'?'historyResultDialog':'previewResultDialog'));d.setAttribute('aria-label',title);panel.hidden=false;d.append(panel);document.body.append(d);d.addEventListener('close',()=>{if(id==='historyPanel')++historyRequest;else if(id==='dnsStatusPreview')++dnsOverviewPreviewRequest;else ++syncPreviewRequest;panel.hidden=true;document.body.append(panel);d.remove();},{once:true});d.showModal();}
async function previewSync(name){const request=++syncPreviewRequest;$('previewTitle').textContent=name+' · 最新提取批次（非远程目标合并后的全量内容）';$('preview').textContent='正在读取转换结果…';openResultDialog('previewPanel','本地转换结果');try{const p=await api('/api/preview',{name});if(request!==syncPreviewRequest)return;$('previewTitle').textContent=name+' · 最新提取批次（非远程目标合并后的全量内容）'+(p.truncated?' · 已截断':'');$('preview').textContent=p.exists?p.text:'尚无转换结果';}catch(e){if(request===syncPreviewRequest)$('preview').textContent=e.message;}}
async function previewDnsOverview(name){
  if(dirty)throw new Error('请先保存配置，再进行 DNS 预览');
  const request=++dnsOverviewPreviewRequest;$('dnsStatusPreviewTitle').textContent=name;$('dnsStatusPreviewText').textContent='正在读取表格和 Cloudflare 记录…';openResultDialog('dnsStatusPreview','DNS 筛选与变更预览');
  try{const r=await api('/api/dns/preview',{name});if(request!==dnsOverviewPreviewRequest)return;$('dnsStatusPreviewText').textContent=`日期 ${r.from.replaceAll('-','/')} ~ ${r.to.replaceAll('-','/')}\n筛选 IP ${r.ips.length} · 原有记录 ${r.old_count} · 预计新增 ${r.added} · 删除 ${r.removed} · 修改 ${r.patched}\n\n${r.detail?r.detail+'\n最终记录 '+r.total+' 条':dnsSelectionText(r)}`;}catch(e){if(request===dnsOverviewPreviewRequest)$('dnsStatusPreviewText').textContent=e.message;}
}
function renderDnsOverview(status){
  const entries=Object.entries(status||{});setOverviewText('dnsTaskBadge',entries.length+' 个');const signature=JSON.stringify(entries);if(signature===lastDnsOverview)return;lastDnsOverview=signature;
  const root=$('dnsStatusList'),rows=[];if(!entries.length){reconcileOverviewRows(root,[el('p','当前没有启用的 DNS 任务','empty')]);return;}
  for(const [name,t] of entries){const row=el('div',undefined,'stateRow'),desc=el('div',undefined,'stateName'),txt=el('div');row.dataset.historyName=name;txt.append(el('strong',name),el('p','Cloudflare DNS','muted'));const timing=t.poll_interval!=null?'轮询 '+minuteValue(t.poll_interval)+' 分钟':t.schedule_kind==='unavailable'?'等待关联任务启用':'手动执行';const next=t.next_run?' · 下次 '+fmt(t.next_run,'time')+(t.schedule_kind==='estimated'?'（预计）':''):t.schedule_kind==='linked_running'?' · 等待关联任务完成':t.schedule_kind==='running'?' · 正在执行':'';txt.append(el('p',timing+next,'muted'));desc.append(el('span','◎','taskIcon'),txt);const cls=t.state==='error'?'bad':['running','retrying'].includes(t.state)?'busy':['synced','unchanged','baseline'].includes(t.state)?'good':['empty','no_records'].includes(t.state)?'warn':'';
    const acts=el('div',undefined,'actions');acts.append(button('执行',async()=>{await ensureSaved();if(!(await uiConfirm('立即执行 DNS 任务「'+name+'」？新 IP 优先，不足时保留可用旧记录补足；数量充足时会替换不需要的旧记录。',{"title":"执行 DNS 任务","confirmText":"立即执行","tone":"warning"})))return;await api('/api/dns/run',{name,confirm:true});notice('DNS 执行请求已加入队列。');await refresh();}),button('预览',()=>previewDnsOverview(name)),button('历史记录',()=>showHistory(name,1,true,'dns')));
    row.append(desc,el('span',taskStatusText(t,'等待'),'tag taskStatusBadge '+cls),el('span',t.finished?fmt(t.finished):'尚未完成','muted stateFinished'),ipMetric('筛选 IP 数',t.selected_count??t.total),ipMetric('原有记录',t.old_count),ipMetric('删除记录',t.removed),ipMetric('新增记录',t.added),ipMetric('最终记录',t.total),acts);rows.push(row);
  }
  reconcileOverviewRows(root,rows);
}
// Retain the browser's scroll anchor and action controls across mobile status polls.
// Only structural task-list changes trigger the root MutationObserver/paginator.
function setOverviewText(id,value){const node=$(id),next=String(value??'');if(node.textContent!==next)node.textContent=next;}
function reconcileOverviewRows(root,rows){
 if(typeof window==='undefined'||window.innerWidth>900||rows.some(n=>!n.dataset.historyName)){root.replaceChildren(...rows);return;}
 const wanted=new Set(rows.map(n=>n.dataset.historyName));
 for(const row of [...root.children])if(!wanted.has(row.dataset.historyName))row.remove();
 const existing=new Map([...root.children].map(n=>[n.dataset.historyName,n]));
 function actionsEqual(a,b){
  const labels=n=>[...n.querySelectorAll(':scope > button:not(.ipHelpAfterAction)')].map(button=>button.textContent);
  return JSON.stringify(labels(a))===JSON.stringify(labels(b));
 }
 for(const [index,fresh] of rows.entries()){
  const current=existing.get(fresh.dataset.historyName);
  const row=current||fresh;
  if(current){
   // Preserve each unchanged element (including the name used as the native
   // scroll anchor); the help system may have appended inline action icons.
   const children=[...fresh.children];
   for(const [i,child] of children.entries()){
    const old=current.children[i];
    if(!old)current.append(child);
    else if(!(old.matches('.actions')&&child.matches('.actions')&&actionsEqual(old,child))&&!old.isEqualNode(child))old.replaceWith(child);
   }
   while(current.children.length>children.length&&current.lastElementChild)current.lastElementChild.remove();
  }
  if(root.children[index]!==row)root.insertBefore(row,root.children[index]||null);
 }
}
async function refresh(){if(refreshBusy)return;refreshBusy=true;try{const s=await api('/api/status');syncStatuses=s.tasks||{};updateDnsStatus(s.dns_tasks||{});refreshTaskCards();renderDnsOverview(s.dns_tasks||{});const tasks=Object.entries(s.tasks||{});setOverviewText('running',s.error?'异常':s.running?'运行中':'等待轮询');setOverviewText('runningHint',s.error?'请查看运行日志':s.running?'正在处理到期任务':'后台监控服务已响应');setOverviewText('sideStatus',s.error?'监控异常':'服务已连接');$('sideDot').className='dot '+(s.error?'offline':'online');setOverviewText('count',tasks.length);setOverviewText('errorCount',tasks.filter(([,t])=>t.state==='error').length);setOverviewText('taskBadge',tasks.length+' 个');setOverviewText('last',fmt(s.last_cycle,'time'));setOverviewText('lastDate',s.last_cycle?fmt(s.last_cycle,'date'):'尚未执行');
  const signature=JSON.stringify([s.error,tasks]);if(signature===lastStatus)return;lastStatus=signature;const root=$('statusList'),rows=[];if(!tasks.length)rows.push(el('p','当前没有启用的任务','empty'));for(const [name,t] of tasks){const row=el('div',undefined,'stateRow'),desc=el('div',undefined,'stateName'),txt=el('div');row.dataset.historyName=name;txt.append(el('strong',name),el('p',t.sync_type==='local_table'?'本地表格汇总':t.sync_type==='webdav_table'?'WebDAV 表格汇总':'GitHub 文本同步','muted'));if(t.monitor)txt.append(el('p','轮询 '+minuteValue(t.monitor.interval)+' 分钟'+(t.next_run?' · 下次 '+fmt(t.next_run,'time'):''),'muted'));desc.append(el('span','▤','taskIcon'),txt);const cls=t.state==='error'?'bad':['running','retrying'].includes(t.state)?'busy':['synced','unchanged','baseline'].includes(t.state)?'good':t.state==='empty'?'warn':'';const acts=el('div',undefined,'actions');acts.append(button('同步',()=>run(name)),button('预览',()=>previewSync(name)),button('历史记录',()=>showHistory(name,1,true,'sync')));if(t.sync_type==='local_table')acts.append(button('下载表格',()=>downloadTable(name)));row.append(desc,el('span',taskStatusText(t,'等待'),'tag taskStatusBadge '+cls),el('span',t.finished?fmt(t.finished):'尚未完成','muted stateFinished'),ipMetric('本地提取',t.extracted),ipMetric('去重',t.deduplicated),ipMetric('新增 IP 数',t.new_ips),ipMetric('总 IP 数',t.total_ips),acts);rows.push(row);}reconcileOverviewRows(root,rows);}
  catch(e){setOverviewText('sideStatus','连接异常');$('sideDot').className='dot offline';setOverviewText('running','连接异常');setOverviewText('runningHint','无法获取最新状态');throw e;}finally{refreshBusy=false;}}
let historyName=null, historyPage=1, historyRequest=0, historyKind='sync';
async function showHistory(name,page=1,scroll=false,kind=historyKind){
  if(!name)return;
  const request=++historyRequest;historyName=name;historyPage=page;historyKind=kind;const isDns=kind==='dns';
  const panel=$('historyPanel'),root=$('historyRows');
  $('historyHeading').textContent=isDns?'DNS 任务历史记录':'任务历史记录';
  function retentionLabel(days){
    $('historyRetention').textContent='最近 '+days+' 天';
    $('historyTitle').textContent=name+' · 执行记录（自动清理超过 '+days+' 天的记录）';
    $('historyNote').textContent=isDns?'保留最近 '+days+' 天全部执行记录（含无变化）。点击 IP 明细核对原有、筛选、删除、新增和最终记录；未读取的数量显示 —。':'仅保存实际处理、空表、基线和最终失败记录；普通无变化轮询不计入；重试后恢复仍记录异常。失败记录中未完成的统计显示 —。';
  }
  retentionLabel(cfg?.history?.[isDns?'dns_days':'sync_days']??30);
  openResultDialog('historyPanel',isDns?'DNS 任务历史记录':'任务历史记录');root.replaceChildren(el('p','正在读取历史记录…','empty'));
  $('historyCount').textContent='';$('historyPrev').disabled=true;$('historyNext').disabled=true;
  try{
    const r=await api('/api/history',{name,page,kind});if(request!==historyRequest)return;
    retentionLabel(r.retention_days);historyPage=r.page;root.replaceChildren();
    if(!r.records.length)root.append(el('p','暂无历史记录，下一次实际处理后自动记录。','empty'));
    else{
      const table=el('table',undefined,'historyTable'),head=el('thead'),tr=el('tr');
      for(const title of ['完成时间','执行方式','结果',...(isDns?['筛选 IP 数','原有记录','删除记录','新增记录','最终记录']:['本地提取','去重','新增 IP 数','总 IP 数']),'目标 / 备注',...(isDns?['操作']:[])]){const th=el('th',title);th.scope='col';tr.append(th);}
      head.append(tr);table.append(head);const body=el('tbody');
      for(const item of r.records){
        const row=el('tr'),state=el('td'),cls=item.result==='error'?'bad':['synced','recovered','unchanged'].includes(item.result)?'good':'warn';
        state.append(el('span',labels[item.result]||item.result,'tag '+cls));
        row.append(el('td',fmt(item.finished)),el('td',item.trigger==='manual'?'手动':'自动'),state);
        for(const key of (isDns?['selected_count','old_count','removed','added','total']:['extracted','deduplicated','new_ips','total_ips']))row.append(el('td',Number.isInteger(item[key])?item[key].toLocaleString('zh-CN'):'—','historyNumber'));
        const detail=el('td',undefined,'historyDetail');detail.append(el('span',item.target));if(item.error){detail.append(el('small',item.result==='no_records'?'无记录详情':item.result==='error'?'失败详情 / 重试记录':isDns?'执行说明':'重试异常（已恢复）','muted'),el('p',item.error,(item.result==='no_records'||(isDns&&item.result!=='error')?'muted':'errorText')+' historyErrors'));}row.append(detail);if(isDns){const action=el('td');action.append(button('IP 明细',()=>dnsHistoryDetail(item,name)));row.append(action);}body.append(row);
      }table.append(body);root.append(table);
    }
    $('historyCount').textContent='共 '+r.total+' 条 · 第 '+r.page+' / '+r.pages+' 页';$('historyPrev').disabled=r.page<=1;$('historyNext').disabled=r.page>=r.pages;
  }catch(e){if(request===historyRequest)root.replaceChildren(el('p','历史记录读取失败：'+e.message,'errorText empty'));}
}
// Historical snapshots are read from SQLite, never live Cloudflare data.
function dnsHistoryDetail(item,name){
  const d=el('dialog',undefined,'recordDialog dnsAuditDialog'),shell=el('div',undefined,'dnsAuditShell'),head=el('header',undefined,'dnsAuditHeader'),title=el('div'),body=el('div',undefined,'dnsAuditBody'),foot=el('footer',undefined,'dnsAuditFooter');
  d.setAttribute('aria-label','DNS IP 变更明细');title.append(el('h2','DNS IP 变更明细'),el('p',name+' · '+fmt(item.finished),'muted'),el('p',item.target+' · '+(item.trigger==='manual'?'手动':'自动')+' · '+(labels[item.result]||item.result),'muted'));const close=button('×',()=>d.close());close.setAttribute('aria-label','关闭');head.append(title,close);
  const a=item.ip_details;
  if(!a){body.append(el('p','此记录来自旧版，未保存 IP 明细；原有数量统计仍可查看。','dnsAuditMessage'));}
  else{
    const modes={full:'全量上传',conservative:'保守上传'}, stages={read_source:'读取源表格',read_dns:'读取原有 DNS',plan:'计算变更',submit:'提交 Cloudflare',verify:'读取并核验结果',complete:'执行完成'};
    const writes={not_started:'未提交',not_needed:'无需写入',unknown:'提交结果未知',acknowledged:'Cloudflare 已确认提交'};
    body.append(el('p',(modes[a.upload_mode]||'DNS 同步')+' · '+(stages[a.stage]||'未知阶段')+' · '+(writes[a.write_state]||'未知')+(a.verified?' · 已核验':' · 未完成核验'),'dnsAuditMessage'));
    if(a.date_from&&a.date_to)body.append(el('p','筛选日期：'+a.date_from.replaceAll('-','/')+' ～ '+a.date_to.replaceAll('-','/'),'muted'));
    if(item.error)body.append(el('p',item.error,'historyErrors '+(item.result==='error'?'errorText':'muted')));
    const grid=el('div',undefined,'dnsAuditGrid');const copyLines=[];
    function block(label,values,kind,extra){const panel=el('section',undefined,'dnsAuditCard '+kind),bar=el('div',undefined,'dnsAuditCardHead');bar.append(el('strong',label),el('span',Array.isArray(values)?values.length+' 条':'—','dnsAuditCount'));panel.append(bar);const list=el('div',undefined,'dnsAuditValues');if(!Array.isArray(values))list.append(el('p','未读取 / 未确认','muted'));else if(!values.length)list.append(el('p','无记录','muted'));else{for(const [i,ip] of values.entries()){const r=el('div',undefined,'dnsAuditIp');r.append(el('small',String(i+1).padStart(2,'0'),'muted'),el('code',ip));const detail=extra?.find(x=>x.ip===ip);if(detail)r.append(el('small',detail.date+' · '+(detail.speed==null?'网速未知':detail.speed+' MB/s'),'muted'));list.append(r);}}panel.append(list);if(Array.isArray(values)&&values.length)panel.append(button('复制 IP',()=>copy(values.join('\n')),'secondary dnsAuditCopy'));grid.append(panel);copyLines.push(label+'：'+(Array.isArray(values)?values.length+' 条':'未确认'),...(Array.isArray(values)?values:[]),'');}
    block('原有 IP',a.old_ips,'old');block('筛选 IP',a.selected_ips,'selected',a.selection_details);block('删除 IP',a.removed_ips,'removed');block('新增 IP',a.added_ips,'added');block('最终 IP',a.final_ips,'final');block('旧 IP 补足',a.fallback_ips,'fallback');
    if(!a.verified&&a.write_state==='unknown'){block('计划删除（未确认）',a.planned_removed_ips,'removed');block('计划新增（未确认）',a.planned_added_ips,'added');}
    if(!a.verified&&Array.isArray(a.desired_ips))block('预期最终 IP（未核验）',a.desired_ips,'old');
    body.append(grid);foot.append(button('复制全部明细',()=>copy([name,item.target,fmt(item.finished),...copyLines].join('\n'))));
  }
  foot.append(button('关闭',()=>d.close(),'primary'));shell.append(head,body,foot);d.append(shell);showDialog(d);
}


function localizedLogMessage(message){
 const states={...labels,success:'成功',failed:'失败',skipped:'已跳过',pending:'等待',completed:'已完成',proxy_on:'开启代理',proxy_off:'关闭代理',delete_groups:'删除记录组',delete_record:'删除记录',edit_ip:'修改 IP',edit_comment:'修改注释',record_proxy:'切换代理',add_record:'新增记录',create_group:'创建记录组',edit_group:'编辑记录组'};
 return message.replace(/^(\s*)([a-z_]+)(?=\s|$|[：:，。；])/i,(all,space,key)=>states[key.toLowerCase()]?space+states[key.toLowerCase()]:all).replace(/^(DNS 手动管理 \S+ )([a-z_]+)(?=[:：\s])/,(all,prefix,key)=>prefix+(states[key]||key));
}

function parseLogRecords(raw){
  const records=[],unifiedModes={'压缩上传':'archive','单向同步':'oneway','双向同步':'twoway'};
  for(const line of raw.split(/\r?\n/)){
    if(!line.trim())continue;
    const match=/^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:[,.]\d+)?\s+(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\s+(.*)$/.exec(line);
    if(!match){if(records.length)records.at(-1).message+='\n'+line;else records.push({time:'',level:'UNKNOWN',category:'system',source:'系统',message:line});continue;}
    const [,time,rawLevel,msg]=match,level=rawLevel==='WARN'?'WARNING':rawLevel,bracket=/^\[([^\]]+)\]\s*(.*)$/.exec(msg);
    let category='system',source='系统',message=msg,unifiedMode=null;
    const unified=/^\[万物同源\]\[(压缩上传|单向同步|双向同步)\]\s*(.*)$/.exec(msg);
    if(unified){category='unified';unifiedMode=unifiedModes[unified[1]];source=unified[1];message=unified[2];}
    else if(bracket&&/^DNS(?:\s|$)/i.test(bracket[1])){category='dns';source=bracket[1].replace(/^DNS\s*/i,'')||'DNS';message=bracket[2];}
    else if(bracket){category='sync';source=bracket[1].replace(/^同步\s*/,'')||'同步任务';message=bracket[2];}
    else if(/^DNS(?:\s|状态)/i.test(msg)){category='dns';source='DNS';}
    records.push({time,level,category,source,message:localizedLogMessage(message),...(unifiedMode?{unifiedMode}:{})});
  }
  return records.reverse();
}
function currentVisibleLogs(){
 return logRecords.filter(r=>(logCategory==='all'||r.category===logCategory)&&(logCategory!=='unified'||logUnifiedMode==='all'||r.unifiedMode===logUnifiedMode)&&(logLevel==='all'||(logLevel==='ERROR'?['ERROR','CRITICAL'].includes(r.level):r.level===logLevel))&&(!logQuery||[r.time,r.level,r.source,r.message,r.category].join(' ').toLowerCase().includes(logQuery)));
}
const logTableSort=uiTableSortState('runtimeLogs',['category','source','message','level','time'],'time',false);
function drawLogs(){
  const state=getSharedPageState('runtimeLogs'),tbody=$('logs'),categories={sync:'同步任务',dns:'DNS 任务',unified:'万物同源',system:'系统'},levels={DEBUG:'调试',INFO:'信息',WARNING:'警告',ERROR:'错误',CRITICAL:'严重',UNKNOWN:'未知'};
  const filtered=currentVisibleLogs();
  const columns=[['分类','category'],['任务 / 来源','source'],['日志内容','message'],['级别','level'],['时间','time']];
  const hr=tbody.closest('table').querySelector('thead tr');hr.replaceChildren(...columns.map(([label,key])=>uiSortHeader(label,key,logTableSort,drawLogs,state)));
  const ordered=uiSortedRows(filtered,logTableSort,(r,key)=>key==='category'?categories[r.category]:key==='level'?({DEBUG:0,INFO:1,WARNING:2,ERROR:3,CRITICAL:4,UNKNOWN:5}[r.level]??5):r[key]);
  tbody.replaceChildren();const visible=pageSlice(ordered,state);
  if(!visible.length){const tr=el('tr'),td=el('td','暂无数据','logEmpty');td.colSpan=5;tr.append(td);tbody.append(tr);}
  for(const r of visible){
    const tr=el('tr'),status=el('td'),cls=r.level==='ERROR'||r.level==='CRITICAL'?'bad':r.level==='WARNING'?'warn':r.level==='INFO'?'good':'';
    status.append(el('span',levels[r.level]||r.level,'tag '+cls));
    const msg=el('td',r.message,'logMessageCell');tr.append(el('td',categories[r.category]),el('td',r.source),msg,status,el('td',r.time||'—','logTimeCell'));tbody.append(tr);
  }
  $('logCount').textContent=filtered.length+' 条';
  $('logPager').replaceChildren(listPager(filtered.length,state,drawLogs));bindTableFit(tbody.closest('table'),state.size);
  for(const tab of document.querySelectorAll('[data-log-category]')){const active=tab.dataset.logCategory===logCategory;tab.classList.toggle('active',active);tab.setAttribute('aria-pressed',String(active));}
  const subnav=$('unifiedLogModes'),unifiedTab=document.querySelector('[data-log-category="unified"]'),expanded=logCategory==='unified'&&logUnifiedExpanded;
  subnav.hidden=!expanded;
  unifiedTab.setAttribute('aria-expanded',String(expanded));
  unifiedTab.querySelector('span').textContent=expanded?'▴':'▾';
  unifiedTab.title=logCategory==='unified'?'当前日志：'+({all:'全部',archive:'压缩上传',oneway:'单向同步',twoway:'双向同步'}[logUnifiedMode])+' · 点击'+(expanded?'收起':'展开')+'分类':'查看万物同源日志';
  for(const tab of document.querySelectorAll('[data-log-unified-mode]')){const active=logCategory==='unified'&&tab.dataset.logUnifiedMode===logUnifiedMode;tab.classList.toggle('active',active);tab.setAttribute('aria-pressed',String(active));}
}
async function logs(){if(logBusy||clearingLogs)return;logBusy=true;const generation=logGeneration;try{const p=await api('/api/logs');if(generation!==logGeneration)return;const next=p.text||'';if(next===logText&&$('logs').dataset.ready)return;logText=next;logRecords=parseLogRecords(next);$('logs').dataset.ready='1';drawLogs();}finally{logBusy=false;}}

async function clearLogs(){
  if(clearingLogs||!(await uiConfirm('确定清空运行日志及历史轮转日志？此操作不可恢复，不影响监控任务、配置和同步状态。',{"title":"清空运行日志","confirmText":"清空日志","tone":"danger"})))return;
  clearingLogs=true;++logGeneration;$('clearLogs').disabled=true;
  try{const result=await api('/api/logs/clear',{confirm:true});logText='';logRecords=[];$('logs').dataset.ready='1';getSharedPageState('runtimeLogs').page=1;drawLogs();notice('运行日志已清空，删除历史日志 '+result.removed_backups+' 份。');}
  finally{clearingLogs=false;$('clearLogs').disabled=false;}
  if(!paused)await logs();
}
async function copy(text){let copied=false;if(navigator.clipboard&&window.isSecureContext){try{await navigator.clipboard.writeText(text);copied=true;}catch(_){}}if(!copied){const t=el('textarea'),previous=document.activeElement;t.value=text;t.style.position='fixed';t.style.left='0';t.style.top='0';t.style.opacity='0';t.setAttribute('readonly','');(Array.from(document.querySelectorAll('dialog:modal')).at(-1)||document.fullscreenElement||document.body).append(t);try{t.focus({preventScroll:true});t.select();t.setSelectionRange(0,t.value.length);copied=document.execCommand('copy');}finally{t.remove();previous?.focus({preventScroll:true});}if(!copied)throw new Error('浏览器不支持自动复制，请使用系统复制快捷键。');}notice('已复制到剪贴板。');}

const themePalettes=[{"id":"aurora","name":"极光蓝","desc":"蓝紫 · 冰川青"},{"id":"lavender","name":"暮光紫","desc":"薰衣草 · 淡粉"},{"id":"mint","name":"薄荷青","desc":"薄荷绿 · 海盐蓝"},{"id":"peach","name":"暖霞橙","desc":"蜜桃橙 · 玫瑰粉"},{"id":"deep-space","name":"深空霓虹","desc":"深空蓝 · 星云紫 · 电光青"},{"id":"classic","name":"经典简约","desc":"关闭渐变 · 原版纯色"}];
const themePaletteKey='ipsync.themePalette';
function normalizePalette(value){return themePalettes.some(p=>p.id===value)?value:'aurora';}
function applyPalette(value,persist=true){
 const id=normalizePalette(value),root=document.documentElement;
 root.dataset.palette=id;
 const current=themePalettes.find(p=>p.id===id),toggle=$('themePalette');
 toggle.title='外观主题 · '+current.name;toggle.setAttribute('aria-label','选择外观主题，当前 '+current.name);
 if(persist){try{localStorage.setItem(themePaletteKey,id);}catch(_){}queueDisplayPreferences({palette:id});}syncSystemPreferenceControls();
}
function themePaletteDialog(){
 const {d,body,footer}=editorModal('外观主题','选择全局配色，明暗模式可独立切换。',false,'themePaletteDialog');
 const grid=el('div',undefined,'themeChoiceGrid'),buttons=[],before=document.documentElement.dataset.palette,beforeDark=document.documentElement.dataset.theme==='dark';let confirmed=false;
 d.addEventListener('close',()=>{if(!confirmed){theme(beforeDark,false);applyPalette(before,false);}});
 function update(){for(const [id,b] of buttons){const active=id===document.documentElement.dataset.palette;b.classList.toggle('selected',active);b.setAttribute('aria-pressed',String(active));}}
 for(const p of themePalettes){
  const b=button('',()=>{theme(p.id==='deep-space'||beforeDark,false);applyPalette(p.id,false);update();},'themeChoice');b.dataset.previewPalette=p.id;
  const preview=el('div',undefined,'themeChoicePreview'),bar=el('div',undefined,'themePreviewBar'),card=el('div',undefined,'themePreviewCard');
  bar.append(el('i'),el('i'),el('i'));card.append(el('div',undefined,'themePreviewLine'),el('div',undefined,'themePreviewButton'),el('div',undefined,'themePreviewLine short'));preview.append(bar,card);preview.setAttribute('aria-hidden','true');
  const info=el('div',undefined,'themeChoiceInfo'),label=el('div');label.append(el('strong',p.name),el('small',p.desc,'muted'));info.append(label,el('span','✓','themeChoiceCheck'));b.append(preview,info);grid.append(b);buttons.push([p.id,b]);
 }
 body.append(grid);footer.append(button('完成',()=>{theme(document.documentElement.dataset.theme==='dark');applyPalette(document.documentElement.dataset.palette);confirmed=true;d.close();},'primary'));update();
}

function theme(dark,persist=true){drawerIconPath('theme',dark?'M20.5 14.3A8.5 8.5 0 0 1 9.7 3.5 8.5 8.5 0 1 0 20.5 14.3Z':'M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z');document.documentElement.dataset.theme=dark?'dark':'light';$('theme').setAttribute('aria-pressed',String(dark));if(persist){try{localStorage.setItem('ip-sync-theme',dark?'dark':'light');}catch(_){}queueDisplayPreferences({theme:dark?'dark':'light'});}syncSystemPreferenceControls();}
// Navigation is bound before optional layout setup and before waiting for any API.
function consoleBootStep(label,fn){try{return fn();}catch(e){console.error('IP Sync: '+label,e);try{notice(label+'失败，请重新加载界面或检查日志。',true);}catch(_){}}}
document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>view(b.dataset.view).catch(fail)));document.querySelectorAll('[data-go]').forEach(b=>b.addEventListener('click',()=>view(b.dataset.go).catch(fail)));
consoleBootStep('主题',()=>{let initialTheme='light';try{initialTheme=localStorage.getItem('ip-sync-theme')||'light';}catch(_){}theme(initialTheme==='dark',false);let initialPalette='aurora';try{initialPalette=localStorage.getItem(themePaletteKey)||'aurora';}catch(_){}applyPalette(initialPalette,false);applySystemPreferences();});
consoleBootStep('侧边栏',initNavigation);
const displayPreferencesReady=loadDisplayPreferences();
consoleBootStep('概览折叠状态',setupOverviewCollapse);
consoleBootStep('概览布局',()=>selectOverviewPage(sessionRead('overviewGroup'),false));
for(const id of ['tasks','dnsTasks','statusList','dnsStatusList']){const node=$(id);new MutationObserver(()=>consoleBootStep('任务分页',()=>paginateRendered(node))).observe(node,{childList:true});}
on('clearHistory',async()=>{const name=historyName,kind=historyKind;if(!name||!(await uiConfirm('确定清空「'+name+'」的全部历史记录？不会删除同步文件、任务状态或日志。',{"title":"清空历史记录","confirmText":"清空历史","tone":"danger"})))return;const b=$('clearHistory');b.disabled=true;try{++historyRequest;const r=await api('/api/history/clear',{name,kind,confirm:true});notice('已清空 '+r.removed+' 条历史记录。');if(historyName===name&&historyKind===kind&&!$('historyPanel').hidden)await showHistory(name,1,false,kind);}finally{b.disabled=false;}});
on('systemOverviewRefresh',async()=>{selectOverviewPage('overview');await refresh();});on('systemQualityTab',async()=>{selectOverviewPage('quality');await loadQuality();});on('settingsOverviewRefresh',async()=>{const key=activeSetting;await ensureSaved();if(key==='netdisk'){await loadNetdisks();return;}if(key==='advanced'){renderSystemPreferences();return;}if(key==='layout'){renderSpacingPreferences();return;}if(key==='help'){await window.ipHelp?.reloadSettings();renderHelpPreferences();return;}if(key==='editor'){if(!editorPageReady)await editorSettings();else {notice('编辑器配置已加载；为保留未保存的 Office 表单，不自动覆盖。');}}else if(key==='server'){if(typeof loadServers==='function')await loadServers();}else if(key==='update'){if(typeof refreshSystemUpdate==='function')await refreshSystemUpdate();}else {await load();} });on('settingsActionsToggle',()=>{const expanded=$('settingsPageActions').hidden;if(activeSetting==='help')return helpFoldToolbar(expanded);setModuleExpanded('settingsActionsToggle','settingsPageActions',expanded);uiRemember('panel.settings.'+activeSetting,expanded);});on('settingsSaveAction',ensureSaved);for(const [i,id] of ['settingsPrimaryAction','settingsSecondaryAction'].entries())on(id,()=>{if(activeSetting==='advanced'){systemPreferenceSections.forEach(fn=>fn(i===0));return;}if(activeSetting==='help'){return helpFoldAll(i===0);}const target=settingActionTarget(activeSetting,i);if(!target||target.disabled){notice('当前操作不可用。');return;}target.click();});for(const tab of document.querySelectorAll('[data-log-category]'))tab.addEventListener('click',()=>{
  const next=tab.dataset.logCategory;
  if(next==='unified'&&logCategory==='unified'){logUnifiedExpanded=!logUnifiedExpanded;drawLogs();return;}
  logCategory=next;logUnifiedExpanded=next==='unified';
  if(next==='unified')logUnifiedMode='all';
  getSharedPageState('runtimeLogs').page=1;drawLogs();
});for(const tab of document.querySelectorAll('[data-log-unified-mode]'))tab.addEventListener('click',()=>{logCategory='unified';logUnifiedMode=tab.dataset.logUnifiedMode;getSharedPageState('runtimeLogs').page=1;drawLogs();});$('logLevel').addEventListener('change',()=>{logLevel=$('logLevel').value;getSharedPageState('runtimeLogs').page=1;drawLogs();});$('logSearch').addEventListener('input',()=>{logQuery=$('logSearch').value.trim().toLowerCase();getSharedPageState('runtimeLogs').page=1;drawLogs();});
on('theme',()=>theme(document.documentElement.dataset.theme!=='dark'));on('themePalette',themePaletteDialog);on('dismissNotice',hideNotice);on('refreshLogs',logs);on('save',save);on('saveTasks',save);on('closePreview',()=>closeResultDialog('previewPanel'));on('closeHistory',()=>closeResultDialog('historyPanel'));on('refreshHistory',()=>showHistory(historyName,historyPage));on('historyPrev',()=>showHistory(historyName,Math.max(1,historyPage-1)));on('historyNext',()=>showHistory(historyName,historyPage+1));on('copyPreview',()=>copy($('preview').textContent));on('copyLogs',()=>copy([...currentVisibleLogs()].reverse().map(r=>[r.time,({DEBUG:'调试',INFO:'信息',WARNING:'警告',ERROR:'错误',CRITICAL:'严重',UNKNOWN:'未知'})[r.level],r.category==='system'?'': '['+(r.category==='dns'?'DNS ':r.category==='unified'?'万物同源 ':'')+r.source+']',r.message].filter(Boolean).join(' ')).join('\n')));on('clearLogs',clearLogs);on('pauseLogs',()=>{paused=!paused;$('pauseLogs').textContent=paused?'恢复刷新':'暂停刷新';$('pauseLogs').setAttribute('aria-pressed',String(paused));$('logMode').textContent=paused?'已暂停':'自动刷新';if(!paused)return logs();});
on('saveDns',save);on('autoSaveStatus',ensureSaved);on('addDnsTask',addDnsTask);
on('addTask',()=>{if(!cfg)throw new Error('请先加载配置');let n=cfg.tasks.length+1;while(cfg.tasks.some(t=>t.name==='新任务 '+n))n++;return openTaskEditor('sync',{name:'新任务 '+n,enabled:false,sync_type:'github',source:'',target:'',sheet:0,start_row:2,ip_column:'',field_separator:' ',output_fields:[{column:'H'},{column:'F',suffix:'MB/S',decimals:2}],keep:'last'},true);});

const migrationGroups=[
 ['在线终端',[['hosts','主机管理与分组'],['terminalPrefs','终端配置（字体、主题、光标等）'],['terminalFunctions','终端功能（默认主机、布局、快捷入口）'],['terminalCommands','快速命令与分组']]],
 ['任务与 DNS',[['sync','同步任务'],['dns','DNS 任务'],['taskPlans','全局及共享任务计划'],['taskGroups','同步与 DNS 任务分组'],['dns_filters','DNS 读取分组'],['ip_groups','IP 批量管理分组'],['link_rules','批量链接映射与命名']]],
 ['万物同源',[['unified','压缩上传、单向 / 双向同步任务及分组、并行设置']]],
 ['系统设置',[['netdisk','网盘连接（全部原生网盘及授权）'],['webdav','WebDAV 连接组'],['github','GitHub 连接组'],['cloudflare','Cloudflare 连接组'],['monitor','监控与日志策略'],['history','历史记录保留期限'],['office','Office 编辑器'],['instances','多后端列表']]],
 ['优选统计与界面',[['quality','优选来源及字段设置'],['uiPrefs','通用界面、文件列表列宽、影音播放、窗口尺寸、分页及帮助设置'],['uiLayout','界面布局（间距、模块尺寸、独立方案、手动全局布局）'],['layoutDevice','预览设备参数及布局模块折叠状态'],['configFolds','配置页面折叠状态']]]
];
const migrationLocal={layoutDevice:['ipsync.layoutPreview.v1','ipsync.layoutFolds.v1'],instances:['ipsync.instances.v1'],terminalPrefs:['ipsync.terminalPrefs'],terminalFunctions:['ipsync.terminalPrefs'],terminalCommands:['ipsync.terminalCommands','ipsync.commandGroups'],uiPrefs:['ip-sync-theme','ipsync.themePalette','ipsync.uiLayout.v1',systemPrefsKey,'ipsync.navFloatPosition','ipsync.navPinned','ipsync.qualityRankSize','ipsync.collapse.syncStatusGroup','ipsync.collapse.dnsStatusGroup','ipsync.mediaPlaybackMode','ipsync.imagePlaybackMode',...['tasks','dnsTasks','statusList','dnsStatusList','runtimeLogs'].map(k=>'ipsync.pageSize.'+k)]};
const migrationServerUI=new Set(['uiPrefs','uiLayout','terminalPrefs','terminalFunctions']);
function migrationServerUIData(k,value){
 if(k==='uiLayout')return value;
 if(k==='uiPrefs'){
  if(value&&typeof value==='object'&&['display','windows','help'].some(n=>Object.hasOwn(value,n)))return value;
  migrationValidateLocal(k,value);
  const result={display:legacyDisplayPreferences(value)};
  if(Object.hasOwn(value,uiPrefsKey)){
   const layout=JSON.parse(value[uiPrefsKey]),windows={};
   for(const [key,v] of Object.entries(layout))if(uiIsWindowLayoutKey(key)&&v&&typeof v==='object'){
    const rect=v.rect;if(key.startsWith('fm.window.')?Array.isArray(rect)&&rect.length===4&&rect.every(Number.isFinite):uiValidRect(rect))windows[key]=v;
   }
   result.windows=windows;
  }
  return result;
 }
 if(value&&typeof value==='object'&&Object.hasOwn(value,'ipsync.terminalPrefs')){
  migrationValidateLocal(k,value);return terminalPreferenceParts(JSON.parse(value['ipsync.terminalPrefs']))[k]||{};
 }
 return value;
}
async function flushMigrationPreferences(){
 await Promise.all([displayPreferencesReady,uiWindowLayoutsReady]);await flushDisplayPreferences();await uiFlushWindowLayouts();
 if(Object.keys(displayPending).length||uiWindowLayoutPending.size)throw Error('界面设置尚未保存，请检查网络后重试');
}
const terminalFunctionKeys=['ratio','defaultHost','autoConnect','shortcut'];
function migrationTerminalPart(k,p){return Object.fromEntries(Object.entries(p).filter(([n])=>terminalFunctionKeys.includes(n)===(k==='terminalFunctions')));}
function migrationReadLocal(k){const out={};for(const n of migrationLocal[k]){const v=localStorage.getItem(n);if(v!==null)out[n]=n==='ipsync.terminalPrefs'?JSON.stringify(migrationTerminalPart(k,JSON.parse(v))):v;}return out;}
function migrationWriteLocal(k,n,v){if(n==='ipsync.terminalPrefs'){const old=JSON.parse(localStorage.getItem(n)||'{}');localStorage.setItem(n,JSON.stringify({...old,...migrationTerminalPart(k,JSON.parse(v))}));}else localStorage.setItem(n,v);}
function migrationValidateLayoutDevice(key,raw){
 const data=JSON.parse(raw);
 if(!data||typeof data!=='object'||Array.isArray(data))throw Error('预览设备或折叠状态无效');
 if(key==='ipsync.layoutFolds.v1'){
  const allowed=new Set(['global','custom','workspace','preview','local','copy','reset','group.top','group.navGap','group.rowGap','group.menuGap','group.moduleWidth','group.moduleColumns','group.cardMinHeight','group.other','group.headingMinHeight','group.headingActionHeight','group.cardColumns','group.tableHeadHeight','group.rowMinHeight','group.rowActionHeight','group.taskCardMinHeight','group.taskHeadMinHeight','group.taskBodyPadX','group.taskFooterPadX']);
  if(Object.entries(data).some(([k,v])=>!allowed.has(k)||typeof v!=='boolean'))throw Error('布局折叠状态无效');
 }else{
  if(Object.keys(data).some(k=>!['desktop','mobile'].includes(k)))throw Error('预览设备类型无效');
  const fields=new Set(['size','width','height','systemScale','browserScale','diagonal','diagonalMode','zoom','canvas']);
  for(const [device,value] of Object.entries(data)){
   if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!fields.has(k)))throw Error('预览参数无效');
   const normalized=layoutPreviewNormalize(device,value);
   for(const [k,v] of Object.entries(value))if(k==='canvas'?JSON.stringify(normalized[k])!==JSON.stringify(v):normalized[k]!==v)throw Error('预览参数范围无效');
  }
 }
}
function migrationValidateLocal(k,v){
 if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).some(n=>!migrationLocal[k].includes(n))||Object.values(v).some(x=>typeof x!=='string'||x.length>2*1024*1024))throw Error('浏览器配置格式无效');
 for(const [n,s] of Object.entries(v)){if(k==='layoutDevice')migrationValidateLayoutDevice(n,s);if(n==='ipsync.uiLayout.v1'){const p=JSON.parse(s);if(!p||typeof p!=='object'||Array.isArray(p)||Object.keys(p).length>500)throw Error('界面布局配置无效');}if(n===systemPrefsKey){const p=JSON.parse(s);if(!p||typeof p!=='object'||Array.isArray(p))throw Error('系统界面设置无效');}if(n==='ipsync.terminalPrefs'){const p=JSON.parse(s);if(!p||typeof p!=='object'||Array.isArray(p))throw Error('终端配置无效');}if(n==='ipsync.terminalCommands'){const p=JSON.parse(s);if(!Array.isArray(p)||p.length>5000||p.some(x=>!x||typeof x.name!=='string'||typeof x.command!=='string'||(x.group!=null&&typeof x.group!=='string')))throw Error('快速命令无效');}if(n==='ipsync.commandGroups'){const p=JSON.parse(s);if(!Array.isArray(p)||p.length>200||p.some(x=>typeof x!=='string'))throw Error('命令分组无效');}}
}
function migrationDownload(data){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'})),a=el('a');a.href=url;a.download='ipsync-settings-'+new Date().toISOString().slice(0,10)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function migrationDialog(bundle=null){
 const importing=!!bundle,available=new Set(importing?Object.keys(bundle.sections):migrationGroups.flatMap(([,items])=>items.map(([k])=>k))),{d,body,footer}=editorModal(importing?'选择导入模块':'选择导出模块',importing?'选择要恢复的模块，未选择的模块不直接修改。':'默认全选完整配置，也可取消不需要的模块。',false,'migrationDialog');
 const top=el('div',undefined,'migrationSelectTools'),grid=el('div',undefined,'migrationGroupGrid'),checks=new Map(),parents=[],count=el('span','','muted'),secret=el('input'),secretLabel=el('label',undefined,'check migrationSecret');secret.type='checkbox';secret.checked=!importing||bundle.includes_secrets===true;secretLabel.append(secret,el('span',importing?'同时应用包内认证信息':'同时导出认证信息（明文密码（含网盘账号密码）、网盘 Cookie / Token、SSH 私钥、JWT）'));secretLabel.hidden=importing&&!bundle.includes_secrets;
 const action=button(importing?'导入所选':'导出所选',run,'primary');
 function update(){for(const [p,children] of parents){p.checked=children.every(x=>x.checked);p.indeterminate=!p.checked&&children.some(x=>x.checked);}const n=[...checks.values()].filter(x=>x.checked).length;count.textContent='已选择 '+n+' 项';action.disabled=!n;}
 top.append(button('全选',()=>{for(const x of checks.values())x.checked=true;update();}),button('取消全选',()=>{for(const x of checks.values())x.checked=false;update();}),count);
 for(const [title,items] of migrationGroups){const valid=items.filter(([k])=>available.has(k));if(!valid.length)continue;const group=el('section',undefined,'migrationGroup'),header=el('label',undefined,'check migrationGroupHead'),parent=el('input'),children=[];parent.type='checkbox';header.append(parent,el('strong',title));group.append(header);for(const [k,name] of valid){const row=el('label',undefined,'check migrationItem'),input=el('input');input.type='checkbox';input.checked=true;row.append(input,el('span',name));group.append(row);checks.set(k,input);children.push(input);input.onchange=update;}parent.onchange=()=>{for(const x of children)x.checked=parent.checked;update();};parents.push([parent,children]);grid.append(group);}
 body.append(top,grid,secretLabel,el('p',importing?'同步 / DNS 任务列表替换；连接、主机按 ID 合并；新导入或变更的万物同源任务保持暂停。界面布局单独替换，不影响通用界面。':'默认包含全部配置及认证信息（可取消勾选）；网盘授权过期后仍需重新登录，任务配置或命令本身可能含敏感内容。包含所选布局与方案，不含运行日志、文件内容、同步基线及实时会话。新 SSH 主机需重新验证指纹。','muted migrationTip'));footer.append(action);update();
 async function run(){
  const selected=[...checks].filter(([,x])=>x.checked).map(([k])=>k);if(!selected.length)return;
  if(importing&&!await uiConfirm('确认导入所选 '+selected.length+' 项？同步 / DNS 任务列表会替换，连接与主机按 ID 合并；新导入或变更的万物同源任务将保持暂停。',{title:'确认配置迁移',confirmText:'导入',tone:'warning'}))return;
  if(secret.checked&&!await uiConfirm(importing?'确认应用包内认证信息？':'认证信息将以明文保存，请妥善保管。确认继续？',{title:'敏感认证信息',confirmText:'确认',tone:'warning'}))return;
  action.disabled=true;try{await ensureSaved();const server=selected.filter(k=>!migrationLocal[k]||migrationServerUI.has(k)),local=selected.filter(k=>migrationLocal[k]&&!migrationServerUI.has(k));
   if(selected.some(k=>migrationServerUI.has(k)))await flushMigrationPreferences();
   if(!importing){const data=server.length?(await api('/api/config/migrate',{action:'export',sections:server,include_secrets:secret.checked})).sections:{};for(const k of local)data[k]=k==='instances'?{'ipsync.instances.v1':JSON.stringify(await window.ipInstances.exportList())}:migrationReadLocal(k);migrationDownload({format:'ipsync-settings',version:1,includes_secrets:secret.checked,sections:data});d.close();notice('已导出所选配置');return;}
   for(const k of local)migrationValidateLocal(k,bundle.sections[k]);
   const backup={};for(const k of local)for(const n of migrationLocal[k])backup[n]=localStorage.getItem(n);
   let result={messages:[]};
   try{for(const k of local)if(k!=='instances')for(const [n,v] of Object.entries(bundle.sections[k]))migrationWriteLocal(k,n,v);if(server.length)result=await api('/api/config/migrate',{action:'import',sections:server,data:Object.fromEntries(server.map(k=>[k,migrationServerUI.has(k)?migrationServerUIData(k,bundle.sections[k]):bundle.sections[k]])),include_secrets:secret.checked&&bundle.includes_secrets===true,revision,confirm:true});}
   catch(e){for(const [n,v] of Object.entries(backup)){if(v===null)localStorage.removeItem(n);else localStorage.setItem(n,v);}throw e;}
   if(local.includes('instances')&&bundle.sections.instances['ipsync.instances.v1']!==undefined)await window.ipInstances.importList(JSON.parse(bundle.sections.instances['ipsync.instances.v1']));
   d.close();if(local.length||selected.some(k=>migrationServerUI.has(k))){alert('配置迁移完成，页面将刷新。'+(result.messages||[]).join('；'));location.reload();}else{await load(true);if(selected.includes('netdisk'))await loadNetdisks();editorPageReady=false;window.ipTerminal?.refreshHosts();notice('配置迁移完成。'+(result.messages||[]).join('；'));loadQuality().catch(()=>{});}
  }finally{action.disabled=false;}
 }
}

on('applyAdvanced',()=>{const v=JSON.parse($('advanced').value);if(!v||typeof v!=='object'||!Array.isArray(v.tasks))throw new Error('JSON 必须包含 tasks 数组');cfg=stripSecrets(v);render();changed();notice('JSON 已应用至表单，正在自动保存。');});on('exportConfig',()=>{if(!cfg)throw Error('请先加载配置');migrationDialog();});
on('importConfig',()=>{if(saving)return;$('configFile').value='';$('configFile').click();});
$('configFile').addEventListener('change',async()=>{const f=$('configFile').files[0];if(!f)return;try{if(saveFlight)try{await saveFlight;}catch(_){}if(saving)throw new Error('配置正在保存，请稍后导入');if(f.size>16*1024*1024)throw new Error('配置文件超过 16 MiB');let imported;try{imported=JSON.parse(await f.text());}catch(_){throw new Error('配置文件不是有效 JSON，请选择通过「下载配置」导出的文件。');}if(imported?.format==='ipsync-settings'){if(imported.version!==1||!imported.sections||typeof imported.sections!=='object'||Array.isArray(imported.sections))throw Error('迁移包格式或版本无效');migrationDialog(imported);return;}if(f.size>480*1024)throw Error('旧版配置文件超过 480 KB');const result=await api('/api/config/import',{config:imported});if(!(await uiConfirm('将导入的配置应用到表单？会替换现有任务和系统设置，保留当前账号、密码及 Token；确认后将自动保存并生效。',{"title":"导入配置","confirmText":"导入到表单","tone":"warning"})))return;cfg=stripSecrets(result.config);render();changed();notice('配置已导入表单，正在自动保存。');}catch(e){fail(e);}finally{$('configFile').value='';}});
let cfGroups=[],cfGroupSignature='',dnsStatuses={},cfKeyword='';
function cfSignature(id='default'){return JSON.stringify([profileSettings('cloudflare',id)?.zones||[],profileEdits('cloudflare',id),credentialValues[profileKey('cloudflare',id)]||{}]);}
const cfCache=new Map();
// Preserve legacy conditions as one editable group; never broaden selected reads.
function dnsProxyStatus(record){
  if(record.proxied && record.proxy_count!=null && record.proxy_count<record.count)return '部分代理';
  if(record.proxied)return '已代理';
  return '仅 DNS';
}
function dnsCloud(record){const text=dnsProxyStatus(record),wrap=el('span',undefined,'dnsCloud '+(text==='已代理'?'on':text==='部分代理'?'mixed':'off')),svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');path.setAttribute('d','M6 19a5 5 0 0 1-.6-9.96A7 7 0 0 1 18.9 10a4.5 4.5 0 0 1 .6 9H6Z');svg.append(path);wrap.append(svg,el('span',text));return wrap;}
function dnsProxySwitch(record,disabled,onChange){const wrap=el('label',undefined,'dnsProxySwitch'),input=el('input');input.type='checkbox';input.setAttribute('role','switch');input.setAttribute('aria-label','代理状态');input.checked=!!record.proxied;input.disabled=disabled;const track=el('span',undefined,'dnsSwitchTrack'),status=el('span');function refresh(){status.replaceChildren(dnsCloud(record));input.checked=!!record.proxied;input.disabled=typeof disabled==='function'?disabled():!!disabled;}input.addEventListener('change',()=>{record.proxied=input.checked;onChange?.(record.proxied);refresh();});wrap.append(input,track,status);wrap.input=input;wrap.refresh=refresh;refresh();return wrap;}
function dnsComments(r){return (r.comments||[]).map(v=>v||'').join(' / ');}
function dnsTTL(r){const v=r.ttl_values||[];return v.length>1?'混合':v.length===1?(v[0]===1?'自动':String(v[0])+' 秒'):'—';}
// Display-only sorting: never change API snapshots, configuration or record ordering within a group.
const dnsSortCollator=new Intl.Collator('en',{numeric:true,sensitivity:'base'});
function dnsSortValue(r,key){
  switch(key){case 'value':return String(r.values?.[0]??'');case 'count':return Number(r.count)||0;case 'proxy':return ({'仅 DNS':0,'部分代理':1,'已代理':2})[dnsProxyStatus(r)]??-1;case 'comment':return dnsComments(r);case 'ttl':return r.ttl_values?.length===1?Number(r.ttl_values[0]):r.ttl_values?.length>1?Infinity:-1;default:return String(r[key]??'');}
}
function dnsSortRows(rows,sort){const compare=(a,b)=>typeof a==='number'&&typeof b==='number'?(a===b?0:a<b?-1:1):dnsSortCollator.compare(String(a),String(b));const wildcard=r=>Number(String(r.name||'').trim().split('.')[0]==='*');return [...rows].sort((a,b)=>{if(sort.key==='name'){const w=wildcard(a)-wildcard(b);if(w)return w;}const v=compare(dnsSortValue(a,sort.key),dnsSortValue(b,sort.key));return (sort.desc?-v:v)||compare(a.name,b.name)||compare(a.zone,b.zone)||compare(a.type,b.type)||compare(a.zone_id,b.zone_id);});}
function dnsGroupName(value){return String(value??'').trim().toLowerCase().replace(/\.+$/,'');}
function dnsGroupKeyword(value){return String(value??'').trim().toLowerCase();}
function dnsGroupUnique(values,normalize){return [...new Set((values||[]).map(normalize).filter(Boolean))];}
function dnsReadGroups(value){const f=value||{mode:'all'},groups=Array.isArray(f.groups)?f.groups:((f.keywords?.length||f.names?.length)?[{label:'默认分组',enabled:true,keywords:f.keywords,names:f.names}]:[]);return {mode:f.mode||'all',groups:groups.map(g=>({...g,enabled:g.enabled!==false,keywords:dnsGroupUnique(g.keywords,dnsGroupKeyword),names:dnsGroupUnique(g.names,dnsGroupName)}))};}
// Resolve only from a successful, complete inventory. Never drop an unmatched
// keyword or partially resolve an over-limit keyword.
function dnsResolveGroupKeywords(draft,catalog){
  const names=dnsGroupUnique(catalog.map(r=>r.name),dnsGroupName).sort();let resolved=0,added=0,limited=0;
  function enabledCount(){const keys=new Set(),domains=new Set();for(const g of draft.groups.filter(g=>g.enabled!==false)){g.keywords.forEach(k=>keys.add(k));g.names.forEach(n=>domains.add(n));}return keys.size+domains.size;}
  for(const g of draft.groups){for(const keyword of [...g.keywords]){const matches=names.filter(n=>n.includes(keyword));if(!matches.length)continue;const merged=dnsGroupUnique([...g.names,...matches],dnsGroupName);if(merged.length>50){limited++;continue;}const previousNames=g.names,previousKeywords=g.keywords;g.names=merged;g.keywords=g.keywords.filter(k=>k!==keyword);if(enabledCount()>200){g.names=previousNames;g.keywords=previousKeywords;limited++;continue;}added+=merged.length-previousNames.length;resolved++;}}
  return {resolved,added,limited};
}
function cloudflarePanel(id='default'){
  const settings=profileSettings('cloudflare',id);settings.zones??=[];const service=profileKey('cloudflare',id);const cache=cfCache.get(id)||{groups:[],signature:'',filterKey:'',catalog:[],catalogSignature:''};cfCache.set(id,cache);let cfGroups=cache.groups,cfGroupSignature=cache.signature,cfFilterKey=cache.filterKey;
  const dnsSettingsRequest=()=>({profile_id:id,settings,credentials:profileEdits('cloudflare',id)});const signature=()=>cfSignature(id);
  const collapseKey='cloudflare_zones_'+id; if(id==='default'&&cfg.ui_settings_collapsed?.cloudflare_zones!==undefined&&cfg.ui_settings_collapsed[collapseKey]===undefined)cfg.ui_settings_collapsed[collapseKey]=cfg.ui_settings_collapsed.cloudflare_zones;
  const provider=el('label',undefined,'field'),providerValue=el('input');providerValue.value='Cloudflare';providerValue.readOnly=true;provider.append(el('span','DNS 托管服务商'),providerValue);
  const account=secretField('Cloudflare 账户 ID',service,'account_id'),token=secretField('Cloudflare API 令牌',service,'token');
  const help=el('div',undefined,'githubHelp');const link=el('a','创建 Cloudflare API 令牌 ↗');link.href='https://dash.cloudflare.com/profile/api-tokens';link.target='_blank';link.rel='noopener noreferrer';help.append(link,el('small','权限：Zone / Zone / Read，Zone / DNS / Edit；资源范围选择需要管理的域名。','muted'));token.append(help);
  const panel=group(id==='default'?'DNS 托管配置 · 默认':'DNS 托管配置 · '+(settings.label||id),'选择账户中的一个或多个域名，按记录名称与类型汇总展示。',provider,account,token,field('请求超时（秒）',settings,'timeout','number',30));
  const box=el('div',undefined,'columns dnsManagementCard'),h=el('div',undefined,'heading'),txt=el('div'),actions=el('div',undefined,'actions'),zoneList=el('div',undefined,'dnsZoneList'),result=el('div',undefined,'dnsResults'),msg=el('p','请先读取域名，然后选择需要管理的域名。','muted'),body=el('div',undefined,'dnsManagedBody');
  txt.append(el('h3','托管域名'),el('p','支持多选；保存后 DNS 任务可使用所选域名。'));h.append(txt,actions);box.append(h,body);panel.append(box);
  const fold=button('',()=>{cfg.ui_settings_collapsed??={};cfg.ui_settings_collapsed[collapseKey]=!body.hidden;drawFold();changed(true);});
  function drawFold(){body.hidden=cfg.ui_settings_collapsed?.[collapseKey]===true;fold.textContent=body.hidden?'展开 ▾':'收起 ▴';fold.setAttribute('aria-expanded',String(!body.hidden));}drawFold();actions.append(fold);
  const filterBar=el('div',undefined,'dnsFilterBar'),modeLabel=el('label',undefined,'field'),mode=el('select'),summary=el('p',undefined,'muted dnsReadSummary');
  for(const [v,l] of [['all','读取全部'],['selected','按设置读取']]){const o=el('option',l);o.value=v;mode.append(o);}
  const selection=()=>dnsReadGroups(settings.record_filter);
  const activeGroups=()=>selection().groups.filter(g=>g.enabled);
  const hasConditions=()=>activeGroups().some(g=>g.keywords.length||g.names.length);
  mode.value=selection().mode||'all';modeLabel.append(el('span','DNS 记录读取方式'),mode);filterBar.append(modeLabel);body.append(filterBar,summary,msg,zoneList,result);
  let available=[...(settings.zones||[])],selected=new Set(),busy=false,updateBulk=()=>{};
  const groupKey=r=>JSON.stringify([r.zone_id,r.name,r.type]);
  const filterKey=()=>JSON.stringify(selection());
  const request=()=>({...dnsSettingsRequest(),record_filter:selection()});
  const validView=()=>cfGroupSignature===signature()&&cfFilterKey===filterKey();
  function invalidate(){selected.clear();cfGroups=[];cfGroupSignature='';cache.groups=[];cache.signature='';result.replaceChildren();updateBulk=()=>{};}
  function drawSelection(){const f=selection(),active=activeGroups();configure.hidden=f.mode!=='selected';summary.hidden=f.mode!=='selected';summary.textContent=active.length?'已勾选 '+active.length+' / '+f.groups.length+' 组 · '+active.map(g=>g.label).join('、')+(hasConditions()?'':' · 尚无读取条件'):'尚未勾选读取分组，请点击「设置分组」。';}
  function applySelection(f){settings.record_filter=f;mode.value=f.mode;invalidate();drawSelection();changed(true);msg.textContent='读取分组已修改，请重新读取 DNS 记录；完成修改后自动保存并长期保留。';}
  const configure=button('设置分组',()=>{
    const draft=JSON.parse(JSON.stringify(selection())),dialog=el('dialog',undefined,'recordDialog dnsReadGroupDialog'),form=el('div',undefined,'recordForm'),groupList=el('div',undefined,'dnsReadGroupList'),editor=el('section',undefined,'dnsReadGroupEditor'),info=el('p','','muted'),sig=signature();
    let current=draft.groups.findIndex(g=>g.enabled);if(current<0)current=draft.groups.length?0:-1;
    let catalog=cache.catalogSignature===sig?(cache.catalog||[]):(cfGroupSignature===sig?cfGroups:[]),searchText='',working=false,created=false,catalogComplete=false;
    const valid=()=>dialog.isConnected&&panel.isConnected&&sig===signature();
    function guard(){if(!valid())throw new Error('连接配置已变化，请重新设置分组');}
    function drawGroups(){groupList.replaceChildren();draft.groups.forEach((g,i)=>{const row=el('div',undefined,'dnsReadGroupRow'+(current===i?' active':'')),check=el('input');check.type='checkbox';check.checked=g.enabled;check.setAttribute('aria-label','按设置读取 '+g.label);check.addEventListener('change',()=>{g.enabled=check.checked;});const name=button('',()=>{current=i;draw();},'dnsReadGroupName');name.append(el('strong',g.label||'未命名分组'),el('small',g.keywords.length+' 关键词 · '+g.names.length+' 指定域名','muted'));const del=button('删除',async ()=>{if(!(await uiConfirm('删除分组「'+g.label+'」？只删除读取设置，不删除 DNS 记录。',{"title":"删除读取分组","confirmText":"删除分组","tone":"danger"})))return;draft.groups.splice(i,1);if(current>=i)current=Math.max(0,current-1);if(!draft.groups.length)current=-1;draw();},'danger');row.append(check,name,del);groupList.append(row);});if(!draft.groups.length)groupList.append(el('p','暂无分组，点击添加分组开始设置。','muted'));}
    const addGroup=button('＋ 添加分组',()=>{if(draft.groups.length>=20)throw new Error('最多20个读取分组');let n=1;while(draft.groups.some(g=>g.label==='分组 '+n))n++;draft.groups.push({label:'分组 '+n,enabled:true,keywords:[],names:[]});current=draft.groups.length-1;draw();editor.querySelector('input')?.focus();},'primary');
    function lockEditor(value){working=value;for(const n of layout.querySelectorAll('button,input'))n.disabled=value;}
    async function readCatalog(){guard();if(working)return;if(!settings.zones.length)throw new Error('请先选择托管域名');lockEditor(true);catalogComplete=false;info.textContent='正在读取全部 DNS 记录…';try{const r=await api('/api/dns/records',{...dnsSettingsRequest(),record_filter:{mode:'all',keywords:[],names:[]}});if(!valid())return;catalog=r.records||[];cache.catalog=catalog;cache.catalogSignature=sig;const errors=r.errors||[];catalogComplete=errors.length===0;let message='已读取 '+catalog.length+' 个记录组';if(catalogComplete){const x=dnsResolveGroupKeywords(draft,catalog);if(x.resolved)message+='；已将 '+x.resolved+' 个关键词转为指定域名，新增 '+x.added+' 个域名';if(x.limited)message+='；'+x.limited+' 个关键词匹配后超过分组或全局读取条件上限，暂保留关键词';}else message+='；部分读取失败，保留原有关键词和域名：'+errors.map(e=>e.zone+'：'+e.error).join('；');info.textContent=message+'。';}catch(e){if(valid())info.textContent='读取失败：'+e.message+'；已保存的域名和关键词均保留。';}finally{lockEditor(false);if(valid()){drawGroups();drawEditor();}}}
    function drawEditor(){editor.replaceChildren();const g=draft.groups[current];if(!g){editor.append(el('p','选择左侧分组查看或编辑内容。','muted'));return;}
      const title=el('label',undefined,'field'),name=el('input');name.value=g.label;name.maxLength=80;name.addEventListener('input',()=>{g.label=name.value;drawGroups();});title.append(el('span','分组名称'),name);
      const chips=el('div',undefined,'dnsSelectionChips'),entry=el('div',undefined,'dnsSelectionEntry'),input=el('input');input.placeholder='输入关键词或完整域名';input.maxLength=253;input.setAttribute('aria-label','新关键词或完整域名');
      function drawChips(){chips.replaceChildren();for(const [key,label] of [['keywords','关键词'],['names','指定域名']])for(const value of g[key]){const chip=el('span',undefined,'dnsSelectionChip');chip.append(el('span',label+' · '+value),button('×',()=>{g[key]=g[key].filter(v=>v!==value);drawChips();drawCatalog();drawGroups();},'secondary'));chips.append(chip);}if(!chips.children.length)chips.append(el('small','尚未设置读取条件','muted'));}
      function addValue(key,value){value=(key==='names'?dnsGroupName:dnsGroupKeyword)(value);if(!value||value.length>253||/\s/.test(value)){info.textContent='请输入有效的关键词或域名';return false;}if(!g[key].includes(value)){if(g[key].length>=50){info.textContent='每组每类最多50项';return false;}g[key].push(value);}return true;}
      async function add(key){if(addValue(key,input.value)){input.value='';drawChips();drawCatalog();drawGroups();if(key==='keywords'&&settings.zones.length)await readCatalog();}}
      entry.append(input,button('添加关键词',()=>add('keywords')),button('添加域名',()=>add('names')));input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();add('keywords').catch(fail);}});
      const search=el('input');search.type='search';search.value=searchText;search.placeholder='搜索已读取的 DNS 记录';search.setAttribute('aria-label','搜索已读取的 DNS 记录');const list=el('div',undefined,'dnsSelectionList');
      function drawCatalog(){list.replaceChildren();const known=new Set(dnsGroupUnique(catalog.map(r=>r.name),dnsGroupName)),chosen=new Set(g.names),names=[...new Set([...chosen,...known])].filter(n=>n.includes(searchText.trim().toLowerCase())).sort((a,b)=>Number(chosen.has(b))-Number(chosen.has(a))||a.localeCompare(b));const count=el('p','已选 '+chosen.size+' 个域名 · '+[...chosen].filter(n=>known.has(n)).length+' 个在读取列表中','muted dnsGroupCatalogCount');list.append(count);for(const value of names){const lab=el('label',undefined,'check dnsSelectionOption'),check=el('input');check.type='checkbox';check.checked=chosen.has(value);check.setAttribute('aria-label',value);check.addEventListener('change',()=>{if(check.checked){if(!addValue('names',value))check.checked=false;}else g.names=g.names.filter(n=>n!==value);drawChips();drawGroups();drawCatalog();});lab.append(check,el('span',value));if(!known.has(value))lab.append(el('small',catalogComplete?'已设置 · 本次未返回':'已设置 · 待读取','muted dnsGroupMissing'));list.append(lab);}if(!names.length)list.append(el('p','暂无匹配记录，请读取 DNS 记录或新增记录组。','muted'));}
      search.addEventListener('input',()=>{searchText=search.value;drawCatalog();});
      const tools=el('div',undefined,'actions dnsReadGroupTools'),readAll=button('读取 DNS 记录',readCatalog),create=button('＋ 新增记录组',()=>{guard();if(working)return;recordDialog(settings,null,async(group,values)=>{guard();if(g.names.length>=50&&!g.names.includes(group.name.trim().toLowerCase().replace(/\.$/,'')))throw new Error('当前分组已达到50个指定域名');if(!(await uiConfirm('确认在 Cloudflare 创建 '+group.name+' · '+group.type+'？此操作立即生效，与分组配置的确定/取消无关。',{"title":"创建 DNS 记录","confirmText":"确认创建","tone":"info"})))return;lockEditor(true);try{const r=await api('/api/dns/change',{...dnsSettingsRequest(),action:'create_group',groups:[group],confirm:true,...values});if(!r.results?.length||r.results.some(x=>!x.ok))throw new Error((r.results||[]).map(x=>x.error||'').filter(Boolean).join('；')||'新增记录组失败');if(!valid())return;created=true;addValue('names',group.name);invalidate();lockEditor(false);await readCatalog();if(valid())info.textContent='DNS 记录组已新增并加入「'+g.label+'」；'+info.textContent;}catch(e){if(valid())info.textContent='新增记录组失败：'+e.message;}finally{lockEditor(false);if(valid()){drawGroups();drawEditor();}}});},'primary');readAll.disabled=create.disabled=working;tools.append(readAll,create);
      editor.append(title,el('h3','当前分组内容'),chips,entry,el('h3','从 DNS 记录中选择'),tools,search,list);drawChips();drawCatalog();
    }
    function draw(){drawGroups();drawEditor();}
    const acts=el('div',undefined,'actions');acts.append(button('确定',()=>{guard();if(working)return;const names=new Set();for(const g of draft.groups){g.label=g.label.trim();if(!g.label||names.has(g.label.toLowerCase())){info.textContent='请填写不重复的分组名称';return;}names.add(g.label.toLowerCase());}const keys=new Set(),domains=new Set();for(const g of draft.groups.filter(g=>g.enabled)){g.keywords.forEach(k=>keys.add(k));g.names.forEach(n=>domains.add(n));}if(keys.size+domains.size>200){info.textContent='已勾选分组去重后最多200项条件';return;}applySelection({...draft,mode:'selected'});dialog.close();},'primary'));
    const layout=el('div',undefined,'dnsReadGroupLayout'),left=el('section',undefined,'dnsReadGroupSidebar');left.append(el('h3','读取分组'),el('small','勾选需要读取的分组；点击名称编辑。','muted'),groupList,addGroup);layout.append(left,editor);form.append(el('h2','设置读取分组','dialogReadTitle'),el('p','仅读取勾选分组中的关键词与指定域名。完整读取后，匹配到的关键词会转为指定域名；未匹配的关键词继续保留。新增 DNS 记录会立即提交至 Cloudflare。','muted'),layout,info,acts);dialog.append(form);prepareDialog(dialog);document.body.append(dialog);dialog.addEventListener('cancel',e=>{e.preventDefault();if(working)return;Promise.resolve().then(async()=>{if(!created||await uiConfirm('已创建的 DNS 记录会保留；确定放弃分组设置？',{title:'放弃分组设置',confirmText:'放弃设置',tone:'warning'}))dialog.close();}).catch(fail);});dialog.addEventListener('close',()=>dialog.remove(),{once:true});draw();dialog.showModal();if(settings.zones.length)readCatalog().catch(fail);
  });
  mode.addEventListener('change',()=>applySelection({...selection(),mode:mode.value}));drawSelection();
  function renderZones(){zoneList.replaceChildren();for(const z of [...available].sort((a,b)=>dnsSortCollator.compare(a.name,b.name))){const row=el('label',undefined,'check dnsZone'),input=el('input');input.type='checkbox';input.checked=settings.zones.some(x=>x.id===z.id);input.disabled=busy;input.addEventListener('change',()=>{if(input.checked)settings.zones.push({id:z.id,name:z.name});else settings.zones=settings.zones.filter(x=>x.id!==z.id);invalidate();changed();renderDnsTasks();});row.append(input,el('span',z.name),el('small',z.status||'已保存','muted'));zoneList.append(row);}}
  async function mutate(action,groups,extra={}){
    if(busy) return;if(action!=='create_group'&&!validView())throw new Error('配置或关键字已变化，请重新读取 DNS 记录');
    const verb={delete_groups:'删除所选记录组内的全部记录',delete_record:'删除该条记录',edit_ip:'修改该条 IP',edit_comment:'修改该条注释',proxy_on:'开启所选记录的代理',proxy_off:'关闭所选记录的代理',record_proxy:'切换该条记录代理',add_record:'新增记录值',create_group:'创建记录组'}[action];
    if(!(await uiConfirm('确认'+verb+'？\n'+groups.map(r=>r.name+' · '+r.type+(action==='delete_groups'?' · '+r.count+' 条':'' )).join('\n')+'\n启用的 DNS 自动任务可能在下次执行时重新更新这些记录。',{title:verb,confirmText:action.startsWith("delete")?"确认删除":"确认变更",tone:action.startsWith("delete")?"danger":"warning"})))return;
    busy=true;setBusy(true);let summary='';
    try{const r=await api('/api/dns/change',{...request(),action,groups,confirm:true,...extra});summary=r.results.map(x=>x.zone+'：'+(x.ok?'成功 '+x.count+' 条':x.error)).join('；');}
    catch(e){summary='操作失败：'+e.message;}
    finally{busy=false;setBusy(false);}
    await loadRecords();msg.textContent=summary+'；'+msg.textContent;
  }
  const filters={zone:'',name:'',type:'',count:'',proxy:'',comment:'',ttl:''};let filtersOpen=false;const sort=cache.sort??(cache.sort={key:'name',desc:false});
  function renderRecords(allRows){
    const proxyText=dnsProxyStatus, filterValue=(r,k)=>k==='proxy'?proxyText(r):k==='comment'?dnsComments(r):k==='ttl'?dnsTTL(r):String(r[k]??'');
    let rows=dnsSortRows(allRows.filter(r=>!filtersOpen||Object.entries(filters).every(([k,v])=>!v||(['name','comment'].includes(k)?filterValue(r,k).toLowerCase().includes(v.toLowerCase()):filterValue(r,k)===v))),sort);
    const visible=new Set(rows.map(groupKey));for(const key of selected)if(!visible.has(key))selected.delete(key);
    result.replaceChildren();
    const bar=el('div',undefined,'dnsBulkBar'),count=el('span','已选择 0 组','dnsSelectedCount'),all=el('input');all.type='checkbox';all.setAttribute('aria-label','全选当前结果');
    const bulk=el('div',undefined,'actions dnsBulkActions'),buttons=[button('批量开启代理',()=>mutate('proxy_on',rows.filter(r=>selected.has(groupKey(r))))),button('批量关闭代理',()=>mutate('proxy_off',rows.filter(r=>selected.has(groupKey(r))))),button('批量删除',()=>mutate('delete_groups',rows.filter(r=>selected.has(groupKey(r)))),'danger')];const filterButton=button(filtersOpen?'关闭筛选':'打开筛选',()=>{filtersOpen=!filtersOpen;selected.clear();renderRecords(allRows);},'secondary dnsFilterToggle');filterButton.classList.toggle('active',filtersOpen);filterButton.setAttribute('aria-pressed',String(filtersOpen));bulk.append(filterButton,...buttons);const info=el('div',undefined,'dnsListInfo');info.append(el('strong',rows.length+' 个记录组'),el('span',rows.reduce((n,r)=>n+r.count,0)+' 条 DNS 记录','dnsRecordTotal'),count);bar.append(info,bulk);result.append(bar);
    const scroll=el('div',undefined,'sampleTableScroll dnsRecordScroll'),table=el('table',undefined,'sampleTable dnsRecordTable'),head=el('thead'),hr=el('tr'),first=el('th');first.append(all);hr.append(first);const sortButtons=new Map(),rowNodes=new Map();
    function refreshSort(){for(const [key,{th,b,icon}] of sortButtons){const active=key===sort.key;b.classList.toggle('active',active);icon.textContent=active?(sort.desc?'▾':'▴'):'↕';b.setAttribute('aria-label',b.dataset.label+'，'+(active?(sort.desc?'降序，点击升序':'升序，点击降序'):'点击升序'));if(active)th.setAttribute('aria-sort',sort.desc?'descending':'ascending');else if(![...sortButtons].some(([k,v])=>v.th===th&&k===sort.key))th.removeAttribute('aria-sort');}}
    function addSort(th,key,label){const b=button('',()=>{if(busy)return;sort.desc=sort.key===key?!sort.desc:false;sort.key=key;rows=dnsSortRows(rows,sort);const fragment=document.createDocumentFragment();for(const r of rows)fragment.append(...rowNodes.get(groupKey(r)));tbody.append(fragment);refreshSort();},'dnsSortButton'),icon=el('span','','dnsSortIcon');b.dataset.label=label;b.dataset.sortKey=key;b.title=({value:'按首个记录值自然排序',count:'按记录数量排序',name:'按名称排序，通配记录始终置底',ttl:'按 TTL 秒数排序，自动为 1，混合排在最后'})[key]||'点击按'+label+'排序';icon.setAttribute('aria-hidden','true');b.append(el('span',label),icon);th.append(b);sortButtons.set(key,{th,b,icon});}
    for(const [key,label] of [['zone','托管域名'],['name','记录名称'],['type','类型'],['value','记录值'],['proxy','代理状态'],['comment','注释'],['ttl','TTL']]){const th=el('th');th.scope='col';addSort(th,key,label);if(key==='value'){th.classList.add('dnsSortValueHead');addSort(th,'count','数量');}hr.append(th);}hr.append(el('th','操作','dnsActionHead'));refreshSort();head.append(hr);if(filtersOpen){const fr=el('tr',undefined,'dnsFilterRow');fr.append(el('th'));for(const k of ['zone','name','type','count','proxy','comment','ttl']){const th=el('th');let input;if(['name','comment'].includes(k)){input=el('input');input.placeholder=k==='name'?'筛选名称':'筛选注释';input.value=filters[k];input.addEventListener('change',()=>{filters[k]=input.value;selected.clear();renderRecords(allRows);});input.addEventListener('keydown',e=>{if(e.key==='Enter')input.blur();});}else{input=el('select');const options=[['','全部'],...Array.from(new Set(allRows.map(r=>filterValue(r,k)))).sort().map(v=>[v,v])];for(const [v,l] of options){const o=el('option',l);o.value=v;input.append(o);}input.value=filters[k];input.addEventListener('change',()=>{filters[k]=input.value;selected.clear();renderRecords(allRows);});}input.setAttribute('aria-label','筛选 '+k);th.append(input);fr.append(th);}const clear=el('th');clear.append(button('重置筛选',()=>{for(const k of Object.keys(filters))filters[k]='';selected.clear();renderRecords(allRows);}));fr.append(clear);head.append(fr);}table.append(head);const tbody=el('tbody'),checks=[];
    function update(){count.textContent='已选择 '+selected.size+' 组';count.classList.toggle('hasSelection',selected.size>0);all.disabled=busy||!rows.length;all.checked=rows.length>0&&selected.size===rows.length;all.indeterminate=selected.size>0&&selected.size<rows.length;for(const [r,c] of checks)c.checked=selected.has(groupKey(r));for(const [i,b] of buttons.entries())b.disabled=busy||!selected.size||(i<2&&rows.some(r=>selected.has(groupKey(r))&&(!['A','AAAA','CNAME'].includes(r.type)||r.proxiable===false)));}
    all.addEventListener('change',()=>{selected.clear();if(all.checked)for(const r of rows)selected.add(groupKey(r));update();});
    for(const r of rows){
      const tr=el('tr'),td=el('td'),check=el('input');check.type='checkbox';check.setAttribute('aria-label','选择 '+r.name+' '+r.type);checks.push([r,check]);check.addEventListener('change',()=>{if(check.checked)selected.add(groupKey(r));else selected.delete(groupKey(r));update();});td.append(check);tr.append(td);
      tr.classList.add('dnsDataRow');const domain=el('td',r.zone,'dnsDomainCell'),name=el('td',r.name,'dnsNameCell');name.title=r.name;const kind=el('td');kind.append(el('span',r.type,'dnsTypeBadge'));const values=el('td',undefined,'dnsValuesCell');values.append(el('span',r.values?.[0]||'—','dnsValuePreview'));if(r.count>1)values.append(el('small',r.count+' 条记录','dnsCountBadge'));values.title=(r.values||[]).join('\n');const proxy=el('td');proxy.append(dnsCloud(r));const comment=el('td',undefined,'dnsCommentCell'),notes=r.comments||[];if(notes.length>1){comment.append(el('span',notes.filter(Boolean)[0]||'—','dnsCommentText'),el('small','多种注释 · '+notes.length+' 类','dnsCommentMixed'));}else comment.append(el('span',notes[0]||'—','dnsCommentText'));comment.title=notes.map(n=>n||'（无注释）').join('\n');tr.append(domain,name,kind,values,proxy,comment,el('td',dnsTTL(r),'dnsTTLCell'));
      const op=el('td',undefined,'dnsActionCell'),opbar=el('div',undefined,'actions dnsRowActions'),detailRow=el('tr',undefined,'dnsDetailRow'),detailCell=el('td'),details=el('div',undefined,'dnsDetails');detailCell.colSpan=9;detailCell.append(details);detailRow.append(detailCell);detailRow.hidden=true;
      const toggle=button('查看 ▾',async()=>{if(!detailRow.hidden){detailRow.hidden=true;toggle.textContent='查看 ▾';toggle.setAttribute('aria-expanded','false');return;}if(!validView())throw new Error('请重新读取 DNS 记录');detailRow.hidden=false;toggle.textContent='收起 ▴';toggle.setAttribute('aria-expanded','true');details.replaceChildren(el('p','读取记录中…','muted'));toggle.disabled=true;
        try{const res=await api('/api/dns/details',{...request(),group:r});if(!validView()||!detailRow.isConnected)return;if(res.snapshot!==r.snapshot){details.replaceChildren(el('p','记录已变化，请重新读取 DNS 记录。','errorText'));return;}details.replaceChildren(el('p',r.name+' · '+r.type+' · '+res.records.length+' 条记录','muted'));
          for(const rec of res.records){const line=el('div',undefined,'dnsDetailItem'),val=el('input');val.value=rec.content??'';val.readOnly=!['A','AAAA'].includes(r.type);val.setAttribute('aria-label','记录值 '+rec.content);const meta=el('small','TTL '+(rec.ttl===1?'自动':rec.ttl??'—'),'muted'),comment=el('input');comment.value=rec.comment??'';comment.maxLength=500;comment.placeholder='注释（可选）';comment.setAttribute('aria-label','记录注释 '+rec.content);line.append(val,meta,dnsCloud({...rec,type:r.type}),comment,button('保存注释',()=>mutate('edit_comment',[r],{record_id:rec.id,comment:comment.value})));if(!val.readOnly)line.append(button('保存 IP',()=>mutate('edit_ip',[r],{record_id:rec.id,content:val.value})));if(['A','AAAA','CNAME'].includes(r.type)&&rec.proxiable!==false)line.append(button(rec.proxied?'切换仅 DNS':'切换已代理',()=>mutate('record_proxy',[r],{record_id:rec.id,proxied:!rec.proxied})));line.append(button('删除',()=>mutate('delete_record',[r],{record_id:rec.id}),'danger'));details.append(line);}
          if(['A','AAAA','CNAME','TXT'].includes(r.type))details.append(button('＋ 新增记录值',()=>recordDialog(settings,r,(group,values)=>mutate('add_record',[group],values))));
        }catch(e){details.replaceChildren(el('p',e.message,'errorText'));}finally{toggle.disabled=false;}});toggle.setAttribute('aria-expanded','false');toggle.title='查看记录明细';toggle.setAttribute('aria-label','查看或收起 '+r.name+' 的记录');opbar.append(toggle);
      if(['A','AAAA','CNAME','TXT'].includes(r.type))opbar.append(button('编辑',async()=>{
        if(busy||!validView())throw new Error('请重新读取 DNS 记录');
        const sig=signature(),key=filterKey();
        const res=await api('/api/dns/details',{...request(),group:r});
        if(!panel.isConnected||sig!==signature()||key!==filterKey()||!validView())throw new Error('连接配置已变化，请重新读取 DNS 记录');
        if(!res.records.length)throw new Error('记录组已不存在，请重新读取 DNS 记录');
        const current={...r,snapshot:res.snapshot};
        editRecordGroupDialog(settings,current,res.records,async draft=>{
          if(busy||!panel.isConnected||sig!==signature()||key!==filterKey()||!validView())throw new Error('连接配置已变化，请重新读取 DNS 记录');
          busy=true;setBusy(true);
          try{const response=await api('/api/dns/change',{...request(),action:'edit_group',groups:[current],draft,confirm:true});
            if(!response.results?.length||response.results.some(x=>!x.ok))throw new Error((response.results||[]).map(x=>x.error||'').filter(Boolean).join('；')||'保存失败，请重新读取记录');
            return response.results.reduce((n,x)=>n+x.count,0);
          }finally{busy=false;setBusy(false);}
        },async count=>{await loadRecords();msg.textContent=(count?'记录组已保存，'+count+' 项变更。':'记录组无变化。')+' '+msg.textContent;});
      },'secondary dnsEditGroup'));
      const remove=button('删除',()=>mutate('delete_groups',[r]),'danger');remove.title='删除整个记录组';remove.setAttribute('aria-label','删除记录组 '+r.name);opbar.append(remove);const edit=opbar.querySelector('.dnsEditGroup');if(edit){edit.title='编辑记录组';edit.setAttribute('aria-label','编辑记录组 '+r.name);}op.append(opbar);tr.append(op);tbody.append(tr,detailRow);rowNodes.set(groupKey(r),[tr,detailRow]);
    }
    if(!rows.length){const empty=el('tr'),cell=el('td',filtersOpen?'没有符合筛选条件的记录组':'暂无 DNS 记录','dnsEmptyCell');cell.colSpan=9;empty.append(cell);tbody.append(empty);}table.append(tbody);scroll.append(table);result.append(scroll);updateBulk=update;update();
  }
  function setBusy(value){read.disabled=value;records.disabled=value;mode.disabled=value;configure.disabled=value;for(const n of zoneList.querySelectorAll('input'))n.disabled=value;for(const n of result.querySelectorAll('button,input'))n.disabled=value;updateBulk();}
  const read=button('读取域名',async()=>{if(busy)return;busy=true;setBusy(true);msg.textContent='正在读取账户域名…';try{const before=JSON.stringify(dnsSettingsRequest());const r=await api('/api/dns/discover',dnsSettingsRequest());if(before!==JSON.stringify(dnsSettingsRequest())||!panel.isConnected)return;available=r.zones;const valid=new Set(available.map(z=>z.id));const filtered=settings.zones.filter(z=>valid.has(z.id));if(filtered.length!==settings.zones.length){settings.zones=filtered;changed();invalidate();}renderZones();msg.textContent='读取成功，共 '+available.length+' 个域名。';}catch(e){msg.textContent='读取域名失败：'+e.message;}finally{busy=false;setBusy(false);}},'secondary');
  async function loadRecords(){if(busy)return;if(!settings.zones.length){msg.textContent='请至少选择一个托管域名';return;}if(selection().mode==='selected'&&!hasConditions()){msg.textContent='请先勾选包含读取条件的分组。';return;}busy=true;invalidate();setBusy(true);msg.textContent='正在读取 DNS 记录…';try{const sig=signature(),key=filterKey();const r=await api('/api/dns/records',request());if(sig!==signature()||key!==filterKey()||!panel.isConnected)return;cfGroups=r.records;cfGroupSignature=sig;cfFilterKey=key;Object.assign(cache,{groups:cfGroups,signature:sig,filterKey:key});if(selection().mode==='all'){cache.catalog=cfGroups;cache.catalogSignature=sig;}else if(cache.catalogSignature!==sig){cache.catalog=cfGroups;cache.catalogSignature=sig;}else{const merged=new Map(cache.catalog.map(r=>[groupKey(r),r]));for(const r of cfGroups)merged.set(groupKey(r),r);cache.catalog=[...merged.values()];}renderRecords(cfGroups);renderDnsTasks();const errors=r.errors||[];msg.textContent='读取完成，共 '+r.records.length+' 个记录组'+(errors.length?'，'+errors.length+' 个域名读取失败。':'。');for(const err of errors)result.append(el('p',err.zone+'：'+err.error,'errorText'));}catch(e){msg.textContent='读取 DNS 记录失败：'+e.message;}finally{busy=false;setBusy(false);updateBulk();}}
  const records=button('读取 DNS 记录',loadRecords,'primary'),readActions=el('div',undefined,'actions dnsReadActions'),createActions=el('div',undefined,'actions dnsCreateActions');readActions.append(configure,read,records,button('IP 批量管理',()=>dnsIpGroupsDialog(()=>{const reload=validView();for(const c of cfCache.values()){c.signature='';c.catalogSignature='';c.catalog=[];c.groups=[];}dnsTaskRecordCache.clear();invalidate();if(reload)loadRecords().catch(fail);}), 'secondary'));createActions.append(button('＋ 新增记录组',()=>recordDialog(settings,null,(group,values)=>mutate('create_group',[group],values)),'secondary'));filterBar.append(readActions,createActions);renderZones();if(cfGroupSignature&&validView())renderRecords(cfGroups);panel.append(linkGeneratorPanel(id,()=>({...dnsSettingsRequest(),record_filter:{...selection(),mode:'selected'}}),hasConditions));return panel;
}
function updateDnsStatus(status){dnsStatuses=status;for(const node of document.querySelectorAll('[data-dns-status]')){const t=status[node.dataset.dnsStatus]||{};const identity=!!node.closest('.taskIdentity');node.textContent=identity?'DNS 自动同步':taskStatusText(t)+(t.finished?' · '+fmt(t.finished):'')+(Number.isInteger(t.total)?' · DNS '+t.total+' 条':'')+(t.next_run?' · 计划 '+fmt(t.next_run):'');node.classList.toggle('errorText',!identity&&t.state==='error');}}
const dnsTaskRecordCache=new Map();
function dnsDefaults(){return {name:'',enabled:false,zone_id:'',record_name:'',record_type:'A',filter_mode:'blacklist',countries:'',count:5,linked_task:'',upload_mode:'conservative',proxy_mode:'inherit',source_kind:'local',source:'',all_countries:true,delay_seconds:0,window_days:3,ip_column:'B',country_column:'J',date_column:'A',speed_column:'G',sheet:0,start_row:2};}
function addDnsTask(){if(!cfg)throw new Error('请先加载配置');let n=1;while(cfg.dns_tasks.some(t=>t.name==='DNS 任务 '+n))n++;return openTaskEditor('dns',{...dnsDefaults(),name:'DNS 任务 '+n,zone_id:cfg.cloudflare.zones?.[0]?.id||''},true);}
function dnsDataDialog(task){
 const t=JSON.parse(JSON.stringify(task)),cached=dnsColumnCache.get(task);if(cached)dnsColumnCache.set(t,cached);
 const {d,body,footer}=editorModal('输出组合',t.name||'数据来源与字段',false,'taskOptionDialog dnsDataOptionDialog');d.dnsTask=t;d.addEventListener('close',()=>renderDnsTasks());
 function draw(){
 const strategy=el('section',undefined,'taskOptionCard dnsDataCard'),g=el('div',undefined,'formgrid'),sb=el('div',undefined,'dnsDataBody');strategy.append(el('h3','数据来源与字段'),sb);
     g.append(field('表格文件来源',t,'source_kind','select','local',[['local','本地汇总表格'],['webdav','WebDAV 表格'],['server','服务器表格']],()=>draw()),...(t.source_kind==='webdav'?[field('WebDAV 连接组',t,'webdav_profile','select','default',taskProfileOptions('webdav'),()=>draw())]:[]),pathField('表格文件路径',t,'source',(t.source_kind||'local')==='local'?'local_table':'webdav_table',(t.source_kind||'local')==='local'?'target':'source'),field('时间周期（天，包含今天）',t,'window_days','number',(t.days??2)+1,[],()=>{delete t.days;changed();}),dnsColumn(t,'国家列','country_column','J'),dnsColumn(t,'IP 列','ip_column','B'),dnsColumn(t,'日期列','date_column','A'),dnsColumn(t,'网速列（留空按原行序）','speed_column',''),sheetField('工作表',t,'sheet'),field('起始行',t,'start_row','number',2));if(t.source_kind==='webdav')g.append(field('CSV 编码',t,'csv_encoding','text','utf-8-sig'),separatorField('CSV 分隔符',t,'csv_delimiter'));sb.append(g,button('读取表格列及国家',()=>loadDnsColumns(t),'primary'),el('p','例如 3 天 = 今天、昨天、前天。日期从新到旧，同一天网速从高到低（空值或无效网速排最后）；去重后截取保留个数。数量不足时用原有 DNS 补足（已知被排除的国家不补入）；零条时保留原记录。网速列留空则按原行序。','muted dnsHint'));
 body.replaceChildren(strategy);
 }
 const refresh=()=>{if(d.open)draw();};d.addEventListener('dns-columns-updated',refresh);
 draw();footer.append(button('完成',async()=>{for(const key of Object.keys(task))if(!Object.hasOwn(t,key))delete task[key];Object.assign(task,t);const cache=dnsColumnCache.get(t);if(cache)dnsColumnCache.set(task,cache);changed();await saveTaskOption();d.close();},'primary'));
}
function renderDnsTasks(){const root=$('dnsTasks');if(!root||!cfg)return;root.replaceChildren();const groupFilter=taskGroupFilter('dns',cfg.dns_tasks||[],renderDnsTasks);if(!cfg.dns_tasks?.length){root.append(el('p','暂无 DNS 任务。请先在高级设置中配置 Cloudflare 托管域名，再添加任务。','empty panel'));return;}
  for(const [i,t] of cfg.dns_tasks.entries()){if(!taskGroupMatches(t,groupFilter)&&taskEditor?.task!==t)continue;
    const card=el('article',undefined,'task'),head=el('div',undefined,'taskHead'),identity=el('div',undefined,'taskIdentity'),title=el('div'),summary=dnsTaskTitle(t),name=summary.querySelector('.dnsSummaryName'),status=el('small','等待执行');status.dataset.dnsStatus=t.name;title.append(summary,status);summary.classList.add('dnsCardTitle');name.title=t.name||'未命名任务';identity.append(el('span','◎','taskIcon'),title);const body=el('div',undefined,'taskBody');
    taskCardHead(head,identity,taskDragHandle(root,cfg.dns_tasks,t,card,renderDnsTasks),check('启用任务',t,'enabled',false,refreshTaskCards),button('复制',()=>{let n=1;while(cfg.dns_tasks.some(x=>x.name===t.name+' 副本 '+n))n++;cfg.dns_tasks.splice(i+1,0,{...JSON.parse(JSON.stringify(t)),name:t.name+' 副本 '+n,enabled:false});changed();renderDnsTasks();}),button('删除',async ()=>{if((await uiConfirm('删除 DNS 任务配置？不会删除 Cloudflare 记录。',{"title":"删除 DNS 任务","confirmText":"删除任务","tone":"danger"}))){cfg.dns_tasks.splice(i,1);renderDnsTasks();changed();}},'danger'));card.append(head);
    const base=el('div',undefined,'formgrid'),zones=[['','请选择域名'],...(profileSettings('cloudflare',t.cloudflare_profile).zones||[]).map(z=>[z.id,z.name])];if(t.zone_id&&!zones.some(z=>z[0]===t.zone_id))zones.push([t.zone_id,'未选择的旧域名（请重新选择）']);
    const profileId=t.cloudflare_profile||'default', sig=cfSignature(profileId), direct=dnsTaskRecordCache.get(profileId), settingsCache=cfCache.get(profileId);
    const cache=direct?.signature===sig?direct:settingsCache?.signature===sig?settingsCache:null;
    const groupOptions=(cache?.groups||[]).filter(r=>(!t.zone_id||r.zone_id===t.zone_id)&&['A','AAAA'].includes(r.type));const pick=el('div',undefined,'field'),select=el('select'),pickRow=el('div',undefined,'dnsPickRow'),hint=el('small',groupOptions.length?'请选择已有记录，或手动填写完整名称。':'点击读取 DNS 记录，或手动填写完整名称。','muted');const empty=el('option','从已读取 DNS 记录中选择');empty.value='';select.append(empty);for(const [n,r] of groupOptions.entries()){const opt=el('option',r.name+' · '+r.type+' · '+r.count+' 条');opt.value=String(n);select.append(opt);if(r.name===t.record_name&&r.type===t.record_type&&r.zone_id===t.zone_id)select.value=String(n);}select.setAttribute('aria-label','已有 DNS 记录组');select.addEventListener('change',()=>{if(select.value==='')return;const r=groupOptions[Number(select.value)];t.zone_id=r.zone_id;t.record_name=r.name;t.record_type=r.type;changed();renderDnsTasks();});
    const read=button('读取',async()=>{const id=t.cloudflare_profile||'default',settings=profileSettings('cloudflare',id),signature=cfSignature(id);if(!settings.zones?.length)throw new Error('请先在高级设置保存或选择此账户的托管域名');read.disabled=true;hint.textContent='正在读取 DNS 记录…';try{const r=await api('/api/dns/records',{profile_id:id,settings,credentials:profileEdits('cloudflare',id),keyword:''});if(signature!==cfSignature(id)||id!==(t.cloudflare_profile||'default')||!cfg.dns_tasks.includes(t))return;dnsTaskRecordCache.set(id,{groups:r.records||[],signature});renderDnsTasks();const errors=r.errors||[];notice('已读取 '+(r.records||[]).length+' 个记录组'+(errors.length?'；'+errors.map(e=>e.zone+'：'+e.error).join('；'):'。'),!!errors.length);}catch(e){hint.textContent='读取失败：'+e.message;fail(e);}finally{read.disabled=false;}},'secondary');pickRow.append(select,read);pick.append(el('span','已有 DNS 记录组'),pickRow,hint);
    const linked=[['','不关联（仅手动执行）'],...cfg.tasks.filter(x=>x.name).map(x=>[x.name,x.name+(x.enabled===false?'（已停用）':'')])];if(t.linked_task&&!linked.some(x=>x[0]===t.linked_task))linked.push([t.linked_task,t.linked_task+'（已删除）']);
    base.append(field('任务名称',t,'name','text','',[],()=>{name.textContent=t.name;status.dataset.dnsStatus=t.name;}),field('DNS 托管账户',t,'cloudflare_profile','select','default',profileOptions('cloudflare'),()=>{t.zone_id='';renderDnsTasks();}),field('托管域名',t,'zone_id','select','',zones,()=>{renderDnsTasks();}),pick,field('目标 DNS 记录名称（完整域名）',t,'record_name'),field('记录类型',t,'record_type','select','A',[['A','A · IPv4'],['AAAA','AAAA · IPv6']]),field('国家筛选模式',t,'filter_mode','select','blacklist',[['whitelist','白名单 · 只保留指定国家'],['blacklist','黑名单 · 排除指定国家']],()=>renderDnsTasks()),countryField(t),field('保留个数',t,'count','number',5),field('关联任务',t,'linked_task','select','',linked),minuteField('关联任务完成后延迟（分钟，0 = 立即）',t,'delay_seconds',0,0,604800),field('上传方式',t,'upload_mode','select','conservative',[['conservative','保守上传 · 仅更新差异'],['full','全量上传 · 重建全部记录']]),field('代理状态',t,'proxy_mode','select','inherit',[['inherit','继承原记录（新建默认未开启）'],['on','开启小黄云'],['off','未开启']]));const parts=[...base.children];const identityGrid=el('div',undefined,'formgrid dnsIdentityGrid'),recordGrid=el('div',undefined,'formgrid dnsRecordGrid'),strategyGrid=el('div',undefined,'formgrid dnsStrategyGrid');identityGrid.append(...parts.slice(0,3));recordGrid.append(...parts.slice(3,6),parts[12]);strategyGrid.append(...parts.slice(6,9),parts[11],...parts.slice(9,11));const dnsTop=el('div',undefined,'dnsEditorGrid');dnsTop.append(taskConfigCard('任务与账户',identityGrid),taskConfigCard('目标 DNS 记录',recordGrid),taskConfigCard('筛选、上传与关联',strategyGrid));body.append(dnsTop);
    const settings=el('div',undefined,'taskSettingTiles');settings.append(taskPlanPanel(t),taskSettingButton('输出组合',(t.source||'未设置数据文件')+' · '+(t.window_days??((t.days??2)+1))+' 天',()=>dnsDataDialog(t),'≡'));
    const controls=el('div',undefined,'actions taskRunActions');const test=button('预览筛选与变更',async()=>{await ensureSaved();await previewDnsOverview(t.name);});
    const execute=button('立即执行 DNS',async()=>{await ensureSaved();if(!(await uiConfirm('立即更新「'+t.record_name+'」的 '+t.record_type+' 记录？新 IP 优先，不足时保留可用旧记录补足；数量充足时会替换不需要的旧记录。',{title:'立即更新 DNS',confirmText:'立即更新',tone:'warning'})))return;await api('/api/dns/run',{name:t.name,confirm:true});notice('DNS 执行请求已加入队列。');await refresh();},'primary');controls.append(test,execute);
    body.append(taskRunProtectionCard(settings,{actions:controls}));card.append(taskCardDetails('dns',t),taskCardFooter('dns',t));root.append(card);attachTaskBody('dns',t,body);
  }updateDnsStatus(dnsStatuses);refreshTaskCards();
}
function profileKey(service,id='default'){return !id||id==='default'?service:service+':'+id;}
function profileSettings(service,id='default'){return !id||id==='default'?(cfg[service]||{}):(cfg.profiles?.[service]?.[id]||{});}
function profileEdits(service,id='default'){return credentialEdits[profileKey(service,id)]||{};}
function profileOptions(service){return [['default',profileSettings(service).label||'默认'],...Object.entries(cfg.profiles?.[service]||{}).map(([id,x])=>[id,x.label||id])];}
let taskWebdavAliases=[];
function taskAliasId(c){return c.webdav_profile||'p'+c.id;}
function taskWebdavAlias(id){return taskWebdavAliases.find(c=>taskAliasId(c)===(id||'default'));}
function taskProfileOptions(service){
 const options=profileOptions(service);
 if(service!=='webdav')return options;
 const list=options.map(([id,label])=>{const c=taskWebdavAlias(id);return [id,c?c.label+' · '+c.protocol.toUpperCase():label+' · WebDAV'];});
 for(const c of taskWebdavAliases)if(!list.some(([id])=>id===taskAliasId(c)))list.push([taskAliasId(c),c.label+' · '+c.protocol.toUpperCase()]);
 return list;
}
window.addEventListener('ipServerConnectionsChanged',e=>{
 if(!Array.isArray(e.detail))return;
 const next=e.detail.filter(c=>c.category==='webdav');
 if(JSON.stringify(next)===JSON.stringify(taskWebdavAliases))return;
 taskWebdavAliases=next;
 if(cfg&&!taskEditor){renderTasks();renderDnsTasks();}
});
// The selected tab is UI-only. Names are saved in the existing profile objects;
// immutable IDs continue to identify credentials, task references and histories.
const activeProfiles={webdav:'default',github:'default',cloudflare:'default'};try{const last=JSON.parse(sessionRead('activeProfiles')||'{}');for(const key of Object.keys(activeProfiles))if(typeof last?.[key]==='string')activeProfiles[key]=last[key];}catch(_){}
const profileTitles={webdav:'WebDAV 配置',github:'GitHub 配置',cloudflare:'CloudFlare 配置'};
function connectionGroupPanel(service){
  const preferred=activeProfiles[service],options=profileOptions(service), id=options.some(([v])=>v===preferred)?preferred:'default';
  if(service!=='webdav'||!preferred?.startsWith('server:'))activeProfiles[service]=id;
  const settings=profileSettings(service,id), key=profileKey(service,id);let panel;
  if(service==='cloudflare')panel=cloudflarePanel(id);
  else if(service==='github')panel=githubPanel(id);
  else {
    const password=secretField('WebDAV 密码',key,'password'),control=password.querySelector('.secretControl'),row=el('div',undefined,'webdavPasswordRow');
    password.classList.add('webdavPasswordField');control.replaceWith(row);row.append(control);
    panel=connectionPanel(service,group(profileTitles[service],'管理 WebDAV、SMB、FTP、FTPS 存储连接。',field('WebDAV 根地址',settings,'url'),secretField('WebDAV 账号',key,'username','text'),password,check('验证 WebDAV TLS 证书',settings,'verify_ssl',true),field('WebDAV 请求超时（秒）',settings,'timeout','number',30)),id,row);
    row.lastElementChild.classList.add('webdavConnectionTest');
  }
  const title=panel.querySelector('.heading h2');title.textContent=profileTitles[service];
  panel.dataset.profileService=service;panel.dataset.profileId=id;
  const tabs=el('div',undefined,'profileTabs'),tabList=el('div',undefined,'profileTabList');tabList.setAttribute('role','group');tabList.setAttribute('aria-label',profileTitles[service]+'连接组');tabs.append(tabList);
  function switchTo(next){activeProfiles[service]=next;sessionWrite('activeProfiles',JSON.stringify(activeProfiles));panel.replaceWith(connectionGroupPanel(service));}
  let currentTab;
  for(const [v,label] of options){const tab=button(label,()=>switchTo(v),'profileTab'+(v===id?' active':''));tab.dataset.profileTab=v;tab.setAttribute('aria-pressed',String(v===id));tab.title=label;tabList.append(tab);if(v===id)currentTab=tab;}
  let refreshProtocolGroups=()=>Promise.resolve();
  const addHttp=async()=>{
    if(saveFlight)try{await saveFlight;}catch(_){}
    if(saving)throw new Error('配置正在保存，请稍后添加');
    cfg.profiles??={};cfg.profiles[service]??={};const groups=cfg.profiles[service];
    if(Object.keys(groups).length>=50)throw new Error('每类最多50个附加连接组');
    const next='p'+Date.now().toString(36)+Math.random().toString(36).slice(2,7);
    let n=2;const names=new Set(profileOptions(service).map(x=>x[1]));while(names.has('组 '+n))n++;
    groups[next]={label:'组 '+n,timeout:30,...(service==='webdav'?{url:'',verify_ssl:true,max_download_gb:5}:service==='github'?{owner:'',repo:'',branch:'main',proxy_mode:'off',proxy_url:'https://gh-proxy.com'}:{zones:[]})};
    switchTo(next);changed();renderTasks();renderDnsTasks();
  };
  const add=button('＋ 添加连接组',()=>service==='webdav'&&typeof webdavProtocolChooser==='function'?webdavProtocolChooser(addHttp,()=>refreshProtocolGroups()):addHttp(),'profileTab profileAdd');tabs.append(add);
  const header=panel.querySelector('.heading>div:first-child');header.append(tabs);requestAnimationFrame(()=>{if(currentTab?.isConnected){const r=currentTab.getBoundingClientRect(),p=tabList.getBoundingClientRect();if(r.left<p.left)tabList.scrollLeft-=p.left-r.left;else if(r.right>p.right)tabList.scrollLeft+=r.right-p.right;}});
  const name=field('组名称',settings,'label','text',id==='default'?'默认':id,[],()=>{currentTab.textContent=settings.label|| (id==='default'?'默认':id);currentTab.title=currentTab.textContent;});
  name.querySelector('input').maxLength=80;
  const tools=el('div',undefined,'profileTools');tools.append(name);
  if(id!=='default')tools.append(button('删除此组',async ()=>{
    if(saveFlight)try{await saveFlight;}catch(_){}
    if(saving)throw new Error('配置正在保存，请稍后删除');
    if(cfg.tasks.some(t=>t[service+'_profile']===id)||cfg.dns_tasks.some(t=>t[service+'_profile']===id))throw new Error('仍有任务关联此连接组，请先修改任务');
    if(!(await uiConfirm('删除连接组「'+(settings.label||id)+'」？',{"title":"删除连接组","confirmText":"删除连接组","tone":"danger"})))return;
    delete cfg.profiles[service][id];delete credentialEdits[key];delete credentialValues[key];delete credentialStatus[key];
    if(service==='cloudflare'){cfCache.delete(id);dnsTaskRecordCache.delete(id);}
    switchTo('default');changed();renderTasks();renderDnsTasks();
  },'danger'));
  panel.insertBefore(tools,panel.querySelector('.formgrid'));
  if(service==='webdav'){
    const wrap=el('label',undefined,'field'),input=el('input'),hint=el('small','默认 5 GB，0 表示不限制；仅支持非负整数。','muted');wrap.append(el('span','最大下载 GB'),input,hint);input.type='text';input.inputMode='numeric';input.value=String(settings.max_download_gb??5);input.setAttribute('aria-label','最大下载 GB');
    function valid(){return /^\d+$/.test(input.value)&&Number.isSafeInteger(Number(input.value));}
    function update(){const ok=valid();input.setAttribute('aria-invalid',String(!ok));hint.textContent=ok?'默认 5 GB，0 表示不限制；仅支持非负整数。':'请输入非负整数，不允许小数、负数或其他字符。';hint.classList.toggle('errorText',!ok);return ok;}
    function commit(){if(!update()){input.value=String(settings.max_download_gb??5);update();notice('最大下载仅允许非负整数，已恢复有效值。',true);return;}const value=Number(input.value);input.value=String(value);if(settings.max_download_gb!==value){settings.max_download_gb=value;delete settings.max_download_mb;changed();}}
    input.addEventListener('input',update);input.addEventListener('blur',commit);input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();input.blur();}});panel.querySelector('.formgrid').append(wrap);
  }
  if(service==='cloudflare'){
    const grid=panel.querySelector('.formgrid'),accountBox=el('section',undefined,'columns dnsAccountBox'),heading=el('div',undefined,'heading'),text=el('div'),body=el('div',undefined,'dnsAccountBody'),foldKey='cloudflare_account_'+id;
    text.append(el('h3','托管账号'),el('p','管理当前组名称、Cloudflare 账户及 API 令牌。'));const fold=button('',()=>{cfg.ui_settings_collapsed??={};cfg.ui_settings_collapsed[foldKey]=!body.hidden;draw();changed(true);});
    function draw(){body.hidden=cfg.ui_settings_collapsed?.[foldKey]===true;fold.textContent=body.hidden?'展开 ▾':'收起 ▴';fold.setAttribute('aria-expanded',String(!body.hidden));}
    heading.append(text,fold);panel.insertBefore(accountBox,tools);body.append(tools,grid);accountBox.append(heading,body);draw();
  }
  // Separate configuration by purpose, retaining the original input nodes and handlers.
  if(service==='webdav'||service==='github'){
    const grid=panel.querySelector('.formgrid'), fields=[...grid.children];
    const card=(title,items)=>{const section=el('section',undefined,'configCard'),body=el('div',undefined,'configCardFields');section.append(el('h3',title),body);body.append(...items);return section;};
    grid.classList.add('configCardGrid');
    if(service==='webdav'){
      const auth=card('身份认证',fields.slice(1,3)),optionsCard=card('连接选项',fields.slice(3));auth.classList.add('webdavAuthCard');optionsCard.classList.add('webdavOptionsCard');grid.append(card('连接信息',[tools,webdavModeField('webdav',next=>webdavFromHttp(id,next,refreshProtocolGroups)),fields[0]]),auth,optionsCard);
    }else{
      grid.append(card('连接组',[tools]),card('身份认证',fields.slice(0,2)),card('仓库与分支',fields.slice(2,4)),card('代理与超时',fields.slice(4)));
    }
  }
  if(service==='webdav'&&typeof webdavProtocolPanel==='function')refreshProtocolGroups=webdavProtocolPanel(panel,preferred,id,settings,switchTo);
  return settingsPanel(panel,id==='default'?service:service+'_'+id);
}
function recordDialog(settings,existing,submit){
  const dialog=el('dialog',undefined,'recordDialog dnsCreateDialog'),form=el('div',undefined,'recordForm'),data={zone_id:existing?.zone_id||settings.zones?.[0]?.id||'',name:existing?.name||'',type:existing?.type||'A',content:'',ttl:1,proxied:false,comment:''};
  if(!data.zone_id)throw new Error('请先选择托管域名');
  const rawField=(label,key,opts=null,type='text')=>{const w=el('label',undefined,'field'),input=el(opts?'select':'input');if(opts){for(const [v,l] of opts){const o=el('option',l);o.value=v;input.append(o);}}else input.type=type;if(key==='comment'){input.maxLength=500;input.placeholder='可选，例如：韩国节点';input.title='免费套餐最多100字符，付费套餐最多500字符';}input.value=data[key];input.disabled=!!existing&&['zone_id','name','type'].includes(key);input.addEventListener('input',()=>{data[key]=type==='number'?Number(input.value):input.value;if(key==='type'){if(data.type==='TXT')data.proxied=false;proxy.refresh();ttlField.querySelector('input').disabled=data.proxied;}});w.append(el('span',label),input);return w;};
  const ttlField=rawField('TTL（1 = 自动）','ttl',null,'number'),proxy=dnsProxySwitch(data,()=>data.type==='TXT',enabled=>{const input=ttlField.querySelector('input');if(enabled){data.ttl=1;input.value=1;}input.disabled=enabled;}),pl=el('div',undefined,'field');pl.append(el('span','代理状态'),proxy);
  form.append(el('h2',existing?'新增记录值':'新增 DNS 记录组'),rawField('托管域名','zone_id',(settings.zones||[]).map(z=>[z.id,z.name])),rawField('记录名称（完整域名）','name'),rawField('记录类型','type',['A','AAAA','CNAME','TXT'].map(x=>[x,x])),rawField('记录值（IP / 域名 / TXT）','content'),ttlField,pl,rawField('注释（可选）','comment'));
  const actions=el('div',undefined,'actions');actions.append(button('提交',async()=>{if(!data.name.trim()||!data.content.trim())throw new Error('请填写记录名称和记录值');const group=existing||{zone_id:data.zone_id,name:data.name.trim(),type:data.type};dialog.close();await submit(group,{content:data.content,ttl:data.ttl,proxied:data.proxied,comment:data.comment});},'primary'));form.append(actions);dialog.append(form);prepareDialog(dialog);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
}
// Staged editor: no individual mutation is sent before the final save.
function editRecordGroupDialog(settings,group,records,submit,refreshAfter){
  const dialog=el('dialog',undefined,'recordDialog recordGroupDialog'),form=el('div',undefined,'recordForm'),data={zone_id:group.zone_id,name:group.name,type:group.type,records:records.map(r=>({id:r.id,content:r.content??'',ttl:r.ttl??1,proxied:!!r.proxied,comment:r.comment??'',proxiable:r.proxiable}))};
  const types=['A','AAAA','CNAME','TXT'];let working=false;
  const fieldWrap=(label,input)=>{const w=el('label',undefined,'field');w.append(el('span',label),input);return w;};
  const zone=el('select'),zoneOption=el('option',(settings.zones||[]).find(z=>z.id===group.zone_id)?.name||group.zone||'当前托管域名');zoneOption.value=group.zone_id;zone.append(zoneOption);zone.disabled=true;
  const name=el('input');name.value=data.name;name.maxLength=253;name.addEventListener('input',()=>data.name=name.value);
  const type=el('select');for(const v of types){const o=el('option',v);o.value=v;type.append(o);}type.value=data.type;
  const error=el('p','','errorText');error.hidden=true;error.setAttribute('role','alert');
  const summary=el('small','','muted'),list=el('div',undefined,'recordGroupRows'),bar=el('div',undefined,'recordGroupBar'),sectionTitle=el('div');sectionTitle.append(el('h3','子记录'),summary);
  const append=button('＋ 新增记录值',()=>{if(data.records.length>=200)throw new Error('最多200条记录');data.records.push({id:null,content:'',ttl:1,proxied:false,comment:''});draw();list.lastElementChild?.querySelector('input')?.focus();},'secondary');bar.append(sectionTitle,append);
  const bulk=el('div',undefined,'recordGroupBulk'),ttl=el('input');ttl.type='number';ttl.value='1';ttl.min='1';ttl.setAttribute('aria-label','统一 TTL');
  const bulkTTL=button('统一 TTL',()=>{const n=Number(ttl.value);if(!Number.isInteger(n)||(n!==1&&(n<60||n>86400))){showError('TTL 须为1（自动）或60~86400秒');return;}data.records.forEach(r=>r.ttl=r.proxied?1:n);draw();});
  const proxyAll=button('全部设为已代理',()=>{data.records.forEach(r=>{if(data.type===group.type&&r.proxiable===false)return;r.proxied=true;r.ttl=1;});draw();}),proxyNone=button('全部设为仅 DNS',()=>{data.records.forEach(r=>r.proxied=false);draw();});bulk.append(ttl,bulkTTL,proxyAll,proxyNone);
  function showError(text){error.textContent=text;error.hidden=!text;}
  function draw(){summary.textContent=data.records.length+' 条 · 保存前不会提交';list.replaceChildren();append.disabled=data.records.length>=200||(data.type==='CNAME'&&data.records.length>=1);proxyAll.disabled=data.type==='TXT'||(data.type===group.type&&data.records.every(r=>r.proxiable===false));proxyNone.disabled=data.type==='TXT';
    for(const [i,r] of data.records.entries()){
      const row=el('div',undefined,'recordGroupRow'),badge=el('span',String(i+1).padStart(2,'0'),'recordGroupIndex');
      const val=el('input');val.value=r.content;val.placeholder=data.type==='A'?'IPv4 地址':data.type==='AAAA'?'IPv6 地址':data.type==='CNAME'?'目标域名':'TXT 内容';val.setAttribute('aria-label','第 '+(i+1)+' 条记录值');val.addEventListener('input',()=>r.content=val.value);
      const time=el('input');time.type='number';time.min='1';time.value=r.ttl;time.disabled=r.proxied;time.addEventListener('input',()=>r.ttl=time.value===''?null:Number(time.value));
      const proxyLabel=el('div',undefined,'field recordGroupProxy'),proxy=dnsProxySwitch(r,()=>data.type==='TXT'||(data.type===group.type&&r.proxiable===false),enabled=>{if(enabled){r.ttl=1;time.value=1;}time.disabled=enabled;});proxyLabel.append(el('span','代理状态'),proxy);const comment=el('input');comment.value=r.comment;comment.placeholder='可选';comment.title='免费套餐最多100字符，付费套餐最多500字符';comment.maxLength=500;comment.setAttribute('aria-label','第 '+(i+1)+' 条注释');comment.addEventListener('input',()=>r.comment=comment.value);
      row.append(badge,fieldWrap('记录值',val),fieldWrap('TTL（1 = 自动）',time),proxyLabel,fieldWrap('注释',comment),button('删除',()=>{data.records.splice(i,1);draw();},'danger'));list.append(row);
    }
  }
  type.addEventListener('change',()=>{data.type=type.value;if(data.type==='TXT')data.records.forEach(r=>r.proxied=false);draw();});
  const save=button('保存记录组',async()=>{
    if(working)return;showError('');data.name=name.value.trim();
    if(!data.name||!data.records.length||data.records.some(r=>!r.content.trim())){showError('请填写记录名称和所有记录值；至少保留一条记录。');return;}
    if(data.type==='CNAME'&&data.records.length!==1){showError('CNAME 记录组仅允许一个记录值。');return;}
    if(!(await uiConfirm('确认保存记录组？\n'+group.name+' · '+group.type+' → '+data.name+' · '+data.type+'\n记录数 '+records.length+' → '+data.records.length+'。\n启用的 DNS 自动任务可能重新更新原记录名称，请核对关联任务。',{"title":"保存 DNS 记录组","confirmText":"保存记录组","tone":"warning"})))return;
    working=true;const controls=[...form.querySelectorAll('button,input,select')].map(n=>[n,n.disabled]);controls.forEach(([n])=>n.disabled=true);save.textContent='保存中…';
    try{const count=await submit({...data,records:data.records.map(({proxiable,...r})=>r)});dialog.close();await refreshAfter(count);}catch(e){showError(e.message||String(e));}finally{working=false;controls.forEach(([n,disabled])=>n.disabled=disabled);save.textContent='保存记录组';}
  },'primary');
  const acts=el('div',undefined,'actions recordGroupFooter');acts.append(save);const header=el('div',undefined,'recordGroupHeader');header.append(el('h2','编辑 DNS 记录组'),el('p','修改记录组名称、类型及子记录。托管域名固定；修改类型时相关记录会重新创建。','muted'));
  const grid=el('div',undefined,'recordGroupGrid');grid.append(fieldWrap('托管域名',zone),fieldWrap('记录名称（完整域名）',name),fieldWrap('记录类型',type));
  form.append(header,grid,bar,bulk,list,el('small','可单独编辑或删除子记录；如需删除整个记录组，请使用列表中的删除记录组。开启代理时 TTL 自动设为 1。','muted'),error,acts);dialog.append(form);prepareDialog(dialog);document.body.append(dialog);dialog.addEventListener('cancel',e=>{if(working)e.preventDefault();});dialog.addEventListener('close',()=>dialog.remove(),{once:true});draw();dialog.showModal();
}
const dnsColumnCache=new WeakMap();
function dnsSourceSignature(t){return JSON.stringify([t.source_kind,t.source,t.webdav_profile,t.sheet,t.start_row,t.csv_encoding,t.csv_delimiter,profileSettings('webdav',t.webdav_profile),profileEdits('webdav',t.webdav_profile)]);}
function dnsColumn(t,label,key,def){
 const cache=dnsColumnCache.get(t),headers=cache?.sig===dnsSourceSignature(t)?cache.headers:null;
 const wrap=el('label',undefined,'field'),input=el('input'),list=el('datalist'),hint=el('small','','muted');
 list.id='dnsColumn'+key+Math.random().toString(36).slice(2);input.setAttribute('list',list.id);input.value=t[key]??def;input.placeholder='表头:名称 或 A';
 for(const [value,title] of selectorChoices(headers||[])){const o=el('option');o.value=value;o.label=title;list.append(o);}
 const update=()=>{hint.textContent=!input.value&&key==='speed_column'?'不按网速排序':selectorCaption(input.value,headers);};
 input.onchange=()=>{try{t[key]=!input.value.trim()&&key==='speed_column'?'':normalizeColumnSelector(input.value);input.value=t[key];update();changed();if(key==='country_column')loadDnsColumns(t).catch(fail);}catch(e){fail(e);input.value=t[key]??def;update();}};
 wrap.append(el('span',label),input,list,hint);
 if(headers)wrap.append(button('按表头匹配',()=>{if(!input.value&&key==='speed_column')return;input.value=selectorFromHeader(input.value,headers);input.onchange();}));
 update();return wrap;
}
async function loadDnsColumns(t){const sig=dnsSourceSignature(t),country=t.country_column,req={task:t,profile_id:t.webdav_profile||'default',webdav:profileSettings('webdav',t.webdav_profile),credentials:profileEdits('webdav',t.webdav_profile)};notice('正在读取表格列及国家…');const r=await api('/api/dns/columns',req);if(sig!==dnsSourceSignature(t)||country!==t.country_column)return;dnsColumnCache.set(t,{...r,sig,country});renderDnsTasks();for(const d of document.querySelectorAll('dialog.dnsDataOptionDialog[open]'))if(d.dnsTask===t)d.dispatchEvent(new Event('dns-columns-updated'));notice(r.header_error||('已读取 '+r.headers.length+' 列，'+r.countries.length+' 个国家/地区。'),!!r.header_error);}
function countryParts(value){return [...new Map(String(value||'').split(/[,，、;；\n]+/).map(x=>x.trim()).filter(Boolean).map(x=>[x.toLowerCase(),x])).values()];}
function countryField(t){
  const wrap=el('div',undefined,'field countryField'),mode=el('select'),row=el('div',undefined,'dnsPickRow');
  const all=el('option','全部国家'),specified=el('option');all.value='all';specified.value='specified';mode.append(all,specified);mode.setAttribute('aria-label','国家名称选择范围');
  const configure=button('设置',()=>countryDialog(t,()=>{draw();changed();}));
  function draw(){const parts=countryParts(t.countries),label=parts.slice(0,5).join('、')+(parts.length>5?'等':'');const black=t.filter_mode==='blacklist';all.textContent=black?'全部国家（'+(label?'排除 '+label:'无排除')+'）':'全部国家';specified.textContent=(black?'排除国家':'指定国家')+(label?'（'+label+'）':'');specified.title=parts.join('、');mode.value=t.all_countries?'all':'specified';configure.hidden=!black&&!!t.all_countries;}
  mode.addEventListener('change',()=>{t.all_countries=mode.value==='all';draw();changed();});row.append(mode,configure);wrap.append(el('span','国家名称'),row);draw();return wrap;
}
function countryDialog(t,apply){
  const dialog=el('dialog',undefined,'recordDialog countrySettingDialog'),body=el('div',undefined,'recordForm'),rows=el('div',undefined,'countryManualRows'),options=el('div',undefined,'countryChoices'),search=el('input'),info=el('p',undefined,'muted'),error=el('p',undefined,'errorText'),sig=dnsSourceSignature(t),column=t.country_column;
  dialog.setAttribute('aria-label','设置国家名称');let draft=countryParts(t.countries),available=[],busy=false;const cache=dnsColumnCache.get(t);if(cache?.sig===sig&&cache.country===column)available=cache.countries||[];
  function selected(){return new Set(draft.map(x=>x.trim().toLowerCase()).filter(Boolean));}
  function drawOptions(){options.replaceChildren();const match=available.filter(x=>x.toLowerCase().includes(search.value.trim().toLowerCase())),chosen=selected();for(const v of match){const lab=el('label',undefined,'check countryChoice'),input=el('input');input.type='checkbox';input.checked=chosen.has(v.toLowerCase());input.addEventListener('change',()=>{if(input.checked){const empty=draft.findIndex(x=>!x.trim());if(empty>=0)draft[empty]=v;else draft.push(v);}else draft=draft.filter(x=>x.trim().toLowerCase()!==v.toLowerCase());drawRows();drawOptions();});lab.append(input,el('span',v));options.append(lab);}if(!match.length)options.append(el('p',available.length?'没有匹配的国家/地区':'请点击「读取表格国家」获取可选项。','muted'));}
  function drawRows(focus=false){rows.replaceChildren();if(!draft.length)draft.push('');draft.forEach((v,i)=>{const row=el('div',undefined,'countryManualRow'),input=el('input');input.value=v;input.placeholder='例如 新加坡';input.setAttribute('aria-label','国家 '+(i+1));input.addEventListener('input',()=>{draft[i]=input.value;drawOptions();});row.append(input,button('删除',()=>{draft.splice(i,1);drawRows();drawOptions();},'danger'));rows.append(row);});if(focus)rows.lastElementChild?.querySelector('input').focus();}
  search.type='search';search.placeholder='搜索国家/地区';search.setAttribute('aria-label','搜索国家/地区');search.addEventListener('input',drawOptions);
  const read=button('读取表格国家',async()=>{if(busy)return;if(!t.source){error.textContent='请先在执行策略中设置表格文件路径。';return;}busy=true;read.disabled=true;error.textContent='';info.textContent='正在读取表格…';try{const r=await api('/api/dns/columns',{task:t,profile_id:t.webdav_profile||'default',webdav:profileSettings('webdav',t.webdav_profile),credentials:profileEdits('webdav',t.webdav_profile)});if(!dialog.open)return;if(sig!==dnsSourceSignature(t)||column!==t.country_column)throw new Error('表格配置已变化，请重新打开设置');if(r.header_error)throw Error(r.header_error);available=r.countries||[];dnsColumnCache.set(t,{...r,sig,country:column});info.textContent='已读取 '+available.length+' 个国家/地区';drawOptions();}catch(e){if(dialog.open){error.textContent='读取失败：'+e.message;info.textContent='';}}finally{busy=false;read.disabled=false;}},'primary');
  const manual=el('div',undefined,'heading');manual.append(el('h3','当前已设置 / 手动添加'),button('＋ 添加国家',()=>{draft.push('');drawRows(true);}));const table=el('div',undefined,'heading');table.append(el('h3','从表格选择'),read);
  const acts=el('div',undefined,'actions');acts.append(button('确定',()=>{if(!cfg.dns_tasks.includes(t)||sig!==dnsSourceSignature(t)||column!==t.country_column){error.textContent='任务配置已变化，请重新打开设置';return;}if(draft.some(x=>/[,，、;；\r\n]/.test(x))){error.textContent='每个输入框只能填写一个国家名称，请使用添加按钮。';return;}const values=countryParts(draft.join(','));if(!values.length&&t.filter_mode!=='blacklist'){error.textContent='请至少设置一个国家，或选择全部国家。';return;}const serialized=values.join(',');if(serialized.length>8000){error.textContent='国家设置过长，请减少项目。';return;}t.countries=serialized;if(t.filter_mode!=='blacklist')t.all_countries=false;dialog.close();apply();},'primary'));
  body.append(el('h2',t.filter_mode==='blacklist'?'设置排除国家':'设置国家名称'),el('p',t.filter_mode==='blacklist'?'黑名单始终生效，留空表示不排除任何国家。每个输入框填写一个国家。':'每个输入框填写一个国家；从表格勾选的国家将自动加入上方列表。','muted'),manual,rows,table,info,search,options,error,acts);dialog.append(body);drawRows();drawOptions();showDialog(dialog);
}

on('closeDnsStatusPreview',()=>closeResultDialog('dnsStatusPreview'));
$('qualitySource').addEventListener('change',()=>{qualitySource=$('qualitySource').value;$('qualityError').hidden=true;renderQuality();});
$('qualitySourceMenu').addEventListener('click',()=>{const open=$('qualitySourceActions').classList.toggle('mobileOpen');$('qualitySourceMenu').setAttribute('aria-expanded',String(open));});
$('qualitySourceActions').addEventListener('click',e=>{if(e.target.closest('button'))closeQualitySourceMenu();});document.addEventListener('click',e=>{if(!e.target.closest('#qualitySourceMenu,#qualitySourceActions'))closeQualitySourceMenu();});document.addEventListener('keydown',e=>{if(e.key==='Escape')closeQualitySourceMenu();});
$('qualityDays').addEventListener('change',()=>{qualityPeriodValue=$('qualityDays').value;});on('qualityRead',()=>refreshQuality(qualityPeriodValue==='all'?null:Number(qualityPeriodValue)));
on('qualityAddSource',qualitySourceDialog);on('qualityLayout',qualityLayoutDialog);on('qualityRemoveSource',async()=>{if(!(await uiConfirm('移除手动来源及其统计缓存？不会删除实际文件。',{"title":"移除统计来源","confirmText":"移除来源","tone":"danger"})))return;await qualityAction({action:'remove_source',source:qualitySource,confirm:true});});
loadQuality().catch(fail);
window.addEventListener('beforeunload',e=>{if(dirty||saving){e.preventDefault();e.returnValue='';}});
let consoleConfigReady=false,consoleBootLoading=false,consoleStartupReady=false;
async function loadConsoleConfig(){
 if(consoleConfigReady||consoleBootLoading||dirty||saving||loadingConfig)return;
 consoleBootLoading=true;
 try{await load(true);consoleConfigReady=!!cfg;if(!consoleConfigReady)throw Error('配置未返回');consoleBootStep('配置加载后布局',()=>spacingRefresh());}
 catch(e){const badge=$('autoSaveStatus');if(badge){badge.textContent='加载失败 · 自动重试';badge.dataset.state='error';badge.title=e.message;}fail(e);}
 finally{consoleBootLoading=false;}
}
async function startConsole(){
 const navigationAtStart=viewRequest;
 // Preserve preferred initial layout if quick, but never wait indefinitely for optional preferences.
 await Promise.allSettled([displayPreferencesReady,uiWindowLayoutsReady]);
 consoleStartupReady=true;
 await loadConsoleConfig();
 if(viewRequest===navigationAtStart){
  const pref=readSystemPreferences();let initial=pref.startView;const saved=normalizeView(sessionRead('activeView'));if(pref.rememberView&&Object.hasOwn(titles,saved))initial=saved;
  await view(initial).catch(fail);
 }
}
startConsole().catch(fail);displayPreferencesReady.then(()=>{refresh().catch(fail);logs().catch(fail);});
function scheduleInterfaceRefresh(){setTimeout(()=>{if(consoleStartupReady&&!consoleConfigReady)loadConsoleConfig().catch(fail);refresh().catch(fail);if(!paused&&activeView==='logsView')logs().catch(fail);scheduleInterfaceRefresh();},readSystemPreferences().refreshSeconds*1000);}scheduleInterfaceRefresh();

function dnsSelectionText(r){const lines=r.speed_column&&Array.isArray(r.selection_details)?r.selection_details.map(x=>`${x.date.replaceAll('-','/')}  ${x.ip}  ${x.speed===null?'无有效网速':x.speed+' MB/S'}`):r.ips.slice();if(r.bad_speeds)lines.push('',`提示：${r.bad_speeds} 行网速为空或无效，已按同日末位处理。`);if(r.fallback_ips?.length)lines.push('',`旧 DNS 补足 ${r.fallback_ips.length} 条（不代表重新通过筛选）：`,...r.fallback_ips);if(Number.isInteger(r.total))lines.push('',`预计最终记录 ${r.total} 条`);return lines.join('\n');}

// File manager operations are scoped to the directory and profile of the picker.
function fileCreateDialog(folder,operate,done){
  const d=el('dialog',undefined,'recordDialog'),body=el('div',undefined,'recordForm'),name=el('input'),text=el('textarea'),msg=el('p','','errorText'),buttons=el('div',undefined,'actions');
  name.placeholder='例如 notes.txt 或 汇总.xlsx';name.setAttribute('aria-label','新文件名称');text.rows=8;text.placeholder='初始文本内容（Excel 新建为空白工作簿）';text.setAttribute('aria-label','初始内容');
  const create=button('创建文件',async()=>{const value=name.value.trim();if(!value||/[\\/]/.test(value)||! /\.(txt|md|csv|sh|json|jsom|yaml|yml|xlsx)$/i.test(value)){msg.textContent='请输入支持的文件名，不包含目录；新建 Excel 使用 XLSX。';return;}create.disabled=true;try{await operate({action:'create',path:(folder?folder+'/':'')+value,text:text.value,confirm:true});d.close();await done();}catch(e){msg.textContent=e.message;}finally{create.disabled=false;}},'primary');
  buttons.append(create);body.append(el('h2','新建文件'),el('p','保存位置：/'+folder,'muted'),name,text,msg,buttons);d.append(body);showDialog(d);name.focus();
}
// File editor 2.0: offline CodeMirror and bounded spreadsheet workspace.
function parseFileTsv(raw){
  const rows=[];let row=[],field='',quoted=false,closed=false;const push=()=>{row.push(field);field='';closed=false;};
  for(let i=0;i<raw.length;i++){const c=raw[i];if(quoted){if(c==='"'){if(raw[i+1]==='"'){field+='"';i++;}else{quoted=false;closed=true;}}else if(c==='\r'||c==='\n'||c==='\t'){return null;}else field+=c;continue;}
    if(c==='\t'){push();continue;}if(c==='\r'||c==='\n'){push();rows.push(row);row=[];if(c==='\r'&&raw[i+1]==='\n')i++;continue;}if(closed)return null;if(c==='"'&&!field){quoted=true;continue;}field+=c;
  }if(quoted)return null;if(field||row.length||closed||!rows.length){push();rows.push(row);}return rows;
}
let fileVendorPromise;
function loadFileVendor(){
  if(!fileVendorPromise){fileVendorPromise=new Promise((resolve,reject)=>{
    const css=el('link'),script=el('script');css.rel='stylesheet';css.href='/editor-vendor.css?v=1.9.16';script.src='/editor-vendor.js?v=1.9.16';
    Promise.all([new Promise((yes,no)=>{css.onload=yes;css.onerror=no;}),new Promise((yes,no)=>{script.onload=yes;script.onerror=no;})]).then(resolve,()=>{css.remove();script.remove();fileVendorPromise=null;reject(new Error('编辑器资源加载失败'));});document.head.append(css,script);
  });}return fileVendorPromise;
}
// CSV records keep exact source offsets so grid edits never rewrite untouched fields.
function parseEditorCsv(text,delimiter=','){
  const rows=[];let row=[],i=0,count=0;
  while(i<text.length){const start=i;let value='',quoted=false;
    if(text[i]==='"'){quoted=true;i++;let closed=false;while(i<text.length){if(text[i]==='"'){if(text[i+1]==='"'){value+='"';i+=2;continue;}i++;closed=true;break;}value+=text[i++];}if(!closed||i<text.length&&![delimiter,'\r','\n'].includes(text[i]))throw new Error('CSV 引号格式不完整');}
    else{while(i<text.length&&![delimiter,'\r','\n'].includes(text[i])){if(text[i]==='"')throw new Error('CSV 未转义引号');value+=text[i++];}}
    row.push({value,start,end:i,quoted});if(++count>120000)throw new Error('CSV 单元格过多，请使用原始文本模式');
    if(text[i]===delimiter){i++;if(i===text.length){row.push({value:'',start:i,end:i,quoted:false});rows.push(row);}continue;}
    rows.push(row);row=[];if(text[i]==='\r')i++;if(text[i]==='\n')i++;
  }
  if(!rows.length)rows.push([{value:'',start:0,end:0,quoted:false}]);return {text,rows,delimiter,width:rows.reduce((m,r)=>Math.max(m,r.length),0)};
}
function serializeEditorCsv(doc,changes){const patches=[];for(const e of changes){const c=doc.rows[e.row-1]?.[e.col-1];if(!c)throw new Error('CSV 修改超出原始单元格');if(c.value===e.value)continue;const v=e.value,encoded=c.quoted||v.includes(doc.delimiter)||/["\r\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v;patches.push({start:c.start,end:c.end,encoded});}let cursor=0;const out=[];for(const p of patches.sort((a,b)=>a.start-b.start)){out.push(doc.text.slice(cursor,p.start),p.encoded);cursor=p.end;}out.push(doc.text.slice(cursor));return out.join('');}
// Shared literal-search model for the native code/text and spreadsheet editors.
function fileFindMatches(items,needle,options={},limit=10000){
 const matches=[];if(!needle)return {matches,partial:false};
 const escaped=needle.replace(/[\\^$.*+?()[\]{}|]/g,ch=>'\\'+ch),flags=options.caseSensitive?'gu':'giu';
 const pattern=new RegExp(options.whole&&!options.cells?'(?<![\\p{L}\\p{N}_])'+escaped+'(?![\\p{L}\\p{N}_])':escaped,flags);
 for(const item of items){const value=String(item.text??'');pattern.lastIndex=0;let m;
  while((m=pattern.exec(value))!==null){
   if(options.whole&&options.cells&&(m.index!==0||m[0].length!==value.length))continue;
   if(matches.length>=limit)return {matches,partial:true};
   matches.push({item,start:m.index,end:m.index+m[0].length});
  }
 }
 return {matches,partial:false};
}
function fileFindDialog(adapter,initial='find',seed=''){
 const {d,body,footer}=editorModal('查找和替换','',false,'fileSearchDialog');
 const caption=d.querySelector('.dialogWindowCaption');if(caption){caption.textContent='查找和替换';caption.removeAttribute('aria-hidden');}
 const modes=el('nav',undefined,'fileSearchTabs');modes.setAttribute('role','tablist');
 const fields=el('div',undefined,'fileSearchFields'),findRow=el('label',undefined,'fileSearchRow'),replaceRow=el('label',undefined,'fileSearchRow'),query=el('textarea'),replacement=el('textarea');
 for(const input of [query,replacement]){input.rows=1;input.spellcheck=false;input.autocomplete='off';}
 query.value=seed;query.setAttribute('aria-label','查找内容');replacement.setAttribute('aria-label','替换为');
 findRow.append(el('span','查找内容'),query);replaceRow.append(el('span','替换为'),replacement);
 const extras=el('div',undefined,'fileSearchExtras'),special=el('details',undefined,'fileSearchSpecial'),specialBody=el('div',undefined,'fileSearchSpecialBody'),opts=el('details',undefined,'fileSearchOptions'),optBody=el('div',undefined,'fileSearchOptionBody'),caseSensitive=el('input'),whole=el('input');
 special.append(el('summary','特殊内容'),specialBody);for(const [value,label] of [['newline','换行符'],['tab','制表符']])specialBody.append(button(label,()=>insertSpecial(value),'fileSearchSpecialChoice'));
 caseSensitive.type=whole.type='checkbox';const caseLabel=el('label',undefined,'check'),wholeLabel=el('label',undefined,'check');caseLabel.append(caseSensitive,el('span','区分大小写'));wholeLabel.append(whole,el('span',adapter.cells?'匹配整个单元格':'整词匹配'));optBody.append(caseLabel,wholeLabel);opts.append(el('summary','选项'),optBody);extras.append(special,opts,el('small',adapter.cells?'当前工作表显示区域':'当前文件全文','muted fileSearchScope'));
 fields.append(findRow,replaceRow,extras);
 const locate=el('div',undefined,'fileSearchFields fileSearchLocate'),line=el('input'),column=el('input'),lineLabel=el('label',undefined,'fileSearchRow'),colLabel=el('label',undefined,'fileSearchRow');
 for(const node of [line,column]){node.type='number';node.min='1';node.step='1';node.value='1';}
 line.setAttribute('aria-label','行号');column.setAttribute('aria-label','列号');lineLabel.append(el('span','行号'),line);colLabel.append(el('span','列号'),column);locate.append(lineLabel,colLabel);
 const result=el('div',undefined,'fileSearchResults'),status=el('p','','muted fileSearchStatus');status.setAttribute('role','status');result.hidden=true;body.append(modes,fields,locate,status,result);
 let mode=initial,active=-1,last=null,allRows=[],focused=query,working=false;
 const get=()=>fileFindMatches(adapter.items(),query.value,{caseSensitive:caseSensitive.checked,whole:whole.checked,cells:adapter.cells});
 function same(a,b){return a&&b&&a.item.id===b.item.id&&a.start===b.start&&a.end===b.end&&a.item.text===b.item.text;}
 function reset(){active=-1;last=null;allRows=[];result.hidden=true;result.replaceChildren();status.textContent='';}
 function select(match,index,total){active=index;last=match;adapter.select(match);status.textContent='第 '+(index+1)+' / '+total+' 项'+(adapter.cells?' · '+match.item.label:'');for(const [i,b] of allRows.entries())b.classList.toggle('active',i===index);}
 function navigate(dir){if(!query.value){status.textContent='请输入查找内容';query.focus();return;}const {matches,partial}=get();if(!matches.length){status.textContent='未找到匹配内容';last=null;active=-1;return;}const current=matches.findIndex(x=>same(x,last));const i=current<0?(dir<0?matches.length-1:0):(current+dir+matches.length)%matches.length;select(matches[i],i,matches.length+(partial?'+':''));}
 function showAll(){if(!query.value){status.textContent='请输入查找内容';query.focus();return;}const {matches,partial}=get();result.replaceChildren();allRows=[];result.hidden=!matches.length;status.textContent=matches.length?'找到 '+matches.length+(partial?'+':'')+' 项'+(matches.length>120?'（显示前 120 项）':''):'未找到匹配内容';matches.slice(0,120).forEach((m,i)=>{const text=m.item.text,preview=text.slice(Math.max(0,m.start-18),Math.min(text.length,m.end+35)).replace(/[\r\n\t]/g,' '),label=adapter.cells?m.item.label:'第 '+(text.slice(0,m.start).split('\n').length)+' 行';const b=button('',()=>select(m,i,matches.length),'fileSearchResult');b.append(el('strong',label),el('span',preview));allRows.push(b);result.append(b);});}
 async function replaceMany(all){if(working||!adapter.editable())return;if(!query.value){status.textContent='请输入查找内容';return;}const {matches,partial}=get();if(!matches.length){status.textContent='未找到匹配内容';return;}if(all&&partial){status.textContent='匹配超过 10000 项，请缩小范围，未修改文件。';return;}const found=matches.findIndex(x=>same(x,last)),i=found<0?0:found,chosen=all?matches:[matches[i]];working=true;try{const count=adapter.replace(chosen,replacement.value);reset();status.textContent='已替换 '+count+' 项，修改尚未保存。';if(!all){const remaining=get().matches;if(remaining.length){const next=remaining.findIndex(m=>m.item.id===chosen[0].item.id&&m.start>=chosen[0].start+replacement.value.length);const nextIndex=next<0?Math.min(i,remaining.length-1):next;select(remaining[nextIndex],nextIndex,remaining.length);status.textContent='已替换 '+count+' 项 · '+status.textContent;}}}catch(e){status.textContent=e.message;}finally{working=false;}}
 async function go(){const row=Number(line.value),col=Number(column.value);if(!Number.isInteger(row)||row<1||!Number.isInteger(col)||col<1){status.textContent='请输入有效行号和列号';return;}try{await adapter.locate(row,col);status.textContent='已定位到第 '+row+' 行，第 '+col+' 列';}catch(e){status.textContent=e.message;}}
 const replaceAll=button('全部替换',()=>replaceMany(true)),replaceOne=button('替换',()=>replaceMany(false)),findAll=button('查找全部',showAll),prev=button('上一个',()=>navigate(-1)),next=button('下一个',()=>navigate(1),'primary'),goBtn=button('定位',go,'primary'),close=button('关闭',()=>d.close());
 footer.append(replaceAll,replaceOne,findAll,prev,next,goBtn,close);
 const modeButtons=new Map();for(const [k,label] of [['find','查找'],['replace','替换'],['locate','定位']]){const b=button(label,()=>setMode(k),'fileSearchTab');b.setAttribute('role','tab');modeButtons.set(k,b);modes.append(b);}
 function setMode(value){mode=value;special.open=opts.open=false;for(const [k,b] of modeButtons){b.classList.toggle('active',k===mode);b.setAttribute('aria-selected',String(k===mode));}fields.hidden=mode==='locate';locate.hidden=mode!=='locate';replaceRow.hidden=mode!=='replace';replaceAll.hidden=replaceOne.hidden=mode!=='replace';replaceAll.disabled=replaceOne.disabled=!adapter.editable();for(const b of [findAll,prev,next])b.hidden=mode==='locate';goBtn.hidden=mode!=='locate';if(caption)caption.textContent=modeButtons.get(mode).textContent;reset();if(mode==='locate'){const pos=adapter.position();line.value=pos.row;column.value=pos.col;line.focus();line.select();}else{query.focus();query.select();}}
 for(const input of [query,replacement])input.addEventListener('focus',()=>focused=input);
 query.addEventListener('input',reset);caseSensitive.addEventListener('change',reset);whole.addEventListener('change',reset);
 function insertSpecial(value){const input=mode==='find'?query:focused;input.setRangeText(value==='tab'?'\t':'\n',input.selectionStart,input.selectionEnd,'end');if(input===query)reset();special.open=false;input.focus();}
 special.addEventListener('toggle',()=>{if(special.open)opts.open=false;});
 opts.addEventListener('toggle',()=>{if(opts.open)special.open=false;});
 d.addEventListener('pointerdown',e=>{if(!extras.contains(e.target)){special.open=false;opts.open=false;}});

 for(const input of [query,replacement,line,column])input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();mode==='locate'?go():navigate(e.shiftKey?-1:1);}});
 d.addEventListener('close',()=>adapter.focus?.(),{once:true});setMode(initial);return d;
}
async function fileEditDialog(path,operate,done,host=null,codeMode=false){
  const d=el(host?'section':'dialog',undefined,'recordDialog fileEditorDialog fileWorkspace'),shell=el('div',undefined,'fileWorkspaceShell'),header=el('header',undefined,'fileWorkspaceHeader'),title=el('div'),tools=el('div',undefined,'fileWorkspaceTools'),main=el('div',undefined,'fileWorkspaceMain'),tabs=el('div',undefined,'fileWorkspaceTabs'),footer=el('div',undefined,'fileWorkspaceFooter'),msg=el('p','','muted'),badge=el('span','读取中','fileWorkspaceBadge'),actions=el('div',undefined,'actions');
  d.setAttribute('aria-label','文件查看与编辑');title.append(el('h2',path.split('/').pop()),el('p',path,'muted'));const maximize=button('最大化',()=>{const shared=d.querySelector('.dialogWindowMax:not(.dialogWindowFit):not(.dialogWindowClose)');if(innerWidth>680&&shared){shared.click();maximize.textContent=shared.getAttribute('aria-pressed')==='true'?'还原':'最大化';}else{d.classList.toggle('workspaceMax');maximize.textContent=d.classList.contains('workspaceMax')?'还原':'最大化';}if(cm)requestAnimationFrame(()=>cm?.refresh());});header.append(title,badge,maximize,button('关闭 ×',close));footer.append(msg,actions);shell.append(header,tools,main,tabs,footer);d.append(shell);
  let model=null,version=null,busy=false,cm=null,text=null,original='',lineEnding='\n',mixed=false,edits=new Map(),undo=[],redo=[],grid=null,rangeSize=500,csvSource=null,csvDoc=null,csvOriginal=null,csvRawBase=null,csvRawDisplay=null,csvDelimiter=',',showBlank=false,fontSize=readSystemPreferences().editorFontSize,activeCell=null,selectedRange=null,pickSheetCell=null,findWindow=null;main.style.setProperty('--editor-font',fontSize+'px');
  const getText=()=>cm?cm.getValue(lineEnding):(text?text.value.replace(/\n/g,lineEnding):'');
  const csvTextValue=()=>csvRawBase!==null&&getText()===csvRawDisplay?csvRawBase:getText();
  const csvGrid=()=>!!model?.csv;const csvCurrent=()=>serializeEditorCsv(csvDoc,edits.values());
  const dirty=()=>csvGrid()?edits.size>0||csvDoc.text!==csvOriginal:model?.kind==='text'?(csvSource?csvTextValue()!==csvOriginal:getText()!==original&&getText()!==original.replace(/\r\n|\r|\n/g,lineEnding)):edits.size>0;
  function fitWorkspace(width,height){d.style.setProperty('--editor-width',Math.ceil(width)+'px');d.style.setProperty('--editor-content-height',Math.ceil(height)+'px');requestAnimationFrame(()=>cm?.refresh());}
  function releaseText(){if(cm){cm.toTextArea();cm=null;}text=null;}
  function fitText(value){const lines=value.split(/\r\n|\r|\n/);const longest=lines.reduce((m,l)=>Math.max(m,Array.from(l).reduce((n,c)=>n+(/[^\x00-\xff]/.test(c)?2:c==='\t'?4:1),0)),0);fitWorkspace(Math.max(620,Math.min(1800,longest*fontSize*.61+100)),Math.max(210,Math.min(2400,lines.length*fontSize*1.65+24)));}
  const beforeUnload=e=>{if(dirty()){e.preventDefault();e.returnValue='';}};
  async function close(){if(!busy&&(!dirty()||(await uiConfirm('放弃未保存的文件修改？',{"title":"放弃文件修改","confirmText":"放弃修改","tone":"warning"}))))d.close();}
  d.addEventListener('cancel',e=>{e.preventDefault();close().catch(fail);});
  d.addEventListener('keydown',e=>{if(e.key==='Escape'&&!e.target.closest?.('.CodeMirror-dialog')){e.preventDefault();e.stopPropagation();close().catch(fail);}},true);
  d.addEventListener('close',()=>{window.removeEventListener('beforeunload',beforeUnload);if(cm)cm.toTextArea();});window.addEventListener('beforeunload',beforeUnload);
  const save=button('保存文件',async()=>{if(busy||!model?.editable||!dirty())return;
    if(model.kind==='sheet'&&!csvGrid()&&!(await uiConfirm('保存工作簿？复杂图表、宏或其他 Excel 特性可能无法完整保留，建议先备份。',{"title":"保存 Excel 工作簿","confirmText":"继续保存","tone":"warning"})))return;
    if(model.kind==='text'&&mixed&&(!csvSource||getText()!==csvRawDisplay)&&!(await uiConfirm('原文件使用混合换行符，保存后将统一换行格式。继续？',{"title":"统一文件换行符","confirmText":"继续保存","tone":"warning"})))return;
    if(model.kind==='text'&&/\.jso[nm]$/i.test(path)){try{JSON.parse(getText());}catch(e){if(!(await uiConfirm('JSON 格式检查失败：'+e.message+'。仍要保存原始内容？',{"title":"JSON 格式有误","confirmText":"仍然保存","tone":"warning"})))return;}}
    if(edits.size>4000){msg.textContent='一次最多保存 4000 个修改单元格，请撤销部分修改。';return;}
    busy=true;update();msg.textContent='正在保存…';try{await operate({action:'save',path,version,confirm:true,...(csvGrid()?{text:csvCurrent(),encoding:csvSource.encoding}:model.kind==='text'?{text:csvSource?csvTextValue():getText(),encoding:model.encoding}:{sheet:model.sheet,changes:[...edits.values()].map(({sheet,row,col,value})=>({sheet,row,col,value}))})});if(csvGrid()){csvOriginal=csvCurrent();csvDoc=parseEditorCsv(csvOriginal,csvDelimiter);}edits.clear();if(model.kind==='text'){if(csvSource)csvOriginal=csvTextValue();original=getText();}d.close();await done();}catch(e){msg.textContent='保存失败：'+e.message;}finally{busy=false;update();}},'primary');
  actions.append(save);if(host){host.panel.append(d);d.classList.add('fileTabNativeEditor');d.open=true;d.setAttribute('open','');d.close=()=>{if(!d.open)return;d.open=false;d.removeAttribute('open');d.dispatchEvent(new Event('close'));};host.entry.state=()=>({dirty:dirty(),saving:busy});host.entry.dispose=async()=>{d.close();return true;};d.addEventListener('close',()=>{d.remove();host.remove();},{once:true});header.hidden=true;actions.prepend(badge);}else showDialog(d);const chromeObserver=new ResizeObserver(()=>{if(!d.open)return;const h=[header,tools,tabs,footer].reduce((n,e)=>n+e.offsetHeight,0);d.style.setProperty('--editor-chrome',h+'px');});for(const e of [header,tools,tabs,footer])chromeObserver.observe(e);d.addEventListener('close',()=>chromeObserver.disconnect(),{once:true});
  function update(){save.disabled=busy||!model?.editable||!dirty();badge.textContent=busy?'处理中':dirty()?(model?.kind==='sheet'?edits.size?`未保存 · ${edits.size} 格`:'未保存':'未保存'):model?.editable===false?'只读':model?'已读取':'读取中';badge.classList.toggle('unsaved',dirty());tools.inert=busy;main.inert=busy;tabs.inert=busy;}
  d.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();save.click();}});
  function tool(label,fn){const b=button(label,fn);tools.append(b);return b;}
  function openFind(mode='find'){
    if(!model||busy)return;if(findWindow?.open)return;
    const cells=model.kind==='sheet',plain=()=>cm?cm.getValue('\n'):(text?.value||'');
    const gridItems=()=>[...(grid?.querySelectorAll('input[data-cell]')||[])].map(input=>({id:input.dataset.cell,text:edits.get(input.dataset.cell)?.value??input.dataset.original,label:input.getAttribute('aria-label'),row:model.start+Number(input.dataset.row),col:Number(input.dataset.col)+1,input,base:input.dataset.original}));
    const textPos=offset=>{const prefix=plain().slice(0,offset).split('\n');return {line:prefix.length-1,ch:prefix.at(-1).length};};
    const selectText=(a,b)=>{if(cm){const from=textPos(a),to=textPos(b);cm.setSelection(from,to);cm.scrollIntoView({from,to},40);}else if(text){text.setSelectionRange(a,b);}};
    const adapter={cells,editable:()=>!!model?.editable&&!busy,
      items:()=>cells?gridItems():[{id:'text',text:plain(),label:'文件内容'}],
      select:m=>{if(cells){pickSheetCell?.(m.item.input);m.item.input.scrollIntoView({block:'nearest',inline:'nearest'});}else selectText(m.start,m.end);},
      replace:(matches,value)=>{if(!model?.editable||busy)throw Error('当前文件不可编辑');
        if(!cells){const inserted=value.replace(/\r\n|\r/g,'\n'),ordered=[...matches].reverse();if(cm){const positions=ordered.map(m=>({from:textPos(m.start),to:textPos(m.end)})),encoded=inserted.replace(/\n/g,lineEnding);cm.operation(()=>{for(const p of positions)cm.replaceRange(encoded,p.from,p.to,'+input');});}else for(const m of ordered)text.setRangeText(inserted,m.start,m.end,'preserve');update();return matches.length;}
        const grouped=new Map();for(const m of matches){let entry=grouped.get(m.item.id);if(!entry){entry={item:m.item,matches:[]};grouped.set(m.item.id,entry);}entry.matches.push(m);}
        if(grouped.size>4000)throw Error('一次最多修改 4000 个单元格，请缩小范围。');
        const changes=[];for(const {item,matches:ms} of grouped.values()){if(model.csv&&!csvDoc.rows[item.row-1]?.[item.col-1])continue;let result=item.text;for(const m of [...ms].reverse())result=result.slice(0,m.start)+value+result.slice(m.end);changes.push({sheet:model.sheet,row:item.row,col:item.col,value:result,base:item.base});}applyChanges(changes);return matches.length;},
      position:()=>{if(cells)return {row:model.start+Number(activeCell?.dataset.row||0),col:Number(activeCell?.dataset.col||0)+1};const pos=cm?.getCursor();if(pos)return {row:pos.line+1,col:pos.ch+1};const prefix=plain().slice(0,text?.selectionStart||0).split('\n');return {row:prefix.length,col:prefix.at(-1).length+1};},
      locate:async(row,col)=>{if(cells){if(col>40||row>Math.max(1,model.total_rows))throw Error('超出工作表当前行列范围');if(row<model.start||row>=model.start+model.rows.length)await load(model.sheet,row);const input=grid?.querySelector('input[data-row="'+(row-model.start)+'"][data-col="'+(col-1)+'"]');if(!input)throw Error('该单元格不在可显示范围内');pickSheetCell?.(input);input.scrollIntoView({block:'nearest',inline:'nearest'});}else{const lines=plain().split('\n');if(row>lines.length||col>lines[row-1].length+1)throw Error('超出文件内容范围');const offset=lines.slice(0,row-1).reduce((sum,line)=>sum+line.length+1,0)+col-1;selectText(offset,offset);}},
      focus:()=>{if(!d.open)return;if(cells)activeCell?.focus();else if(cm)cm.focus();else text?.focus();}
    };
    const seed=cells?(activeCell?.value||''):(cm?cm.getSelection():text.value.slice(text.selectionStart,text.selectionEnd));findWindow=fileFindDialog(adapter,mode,seed);findWindow.addEventListener('close',()=>{findWindow=null;},{once:true});
  }
  d.addEventListener('keydown',e=>{if(!(e.ctrlKey||e.metaKey)||e.altKey)return;const key=e.key.toLowerCase();if(['f','h','g'].includes(key)){e.preventDefault();e.stopImmediatePropagation();openFind(key==='h'?'replace':key==='g'?'locate':'find');}},true);
  d.addEventListener('close',()=>{if(findWindow?.open)findWindow.close();},{once:true});
  function textTools(){tools.replaceChildren();if(csvSource)tool('表格视图',()=>switchToCsv());const modeLabel=el('span',path.split('.').pop().toUpperCase()+' · 文本','fileEditorMode');tools.append(modeLabel);tool('撤销',()=>cm?cm.undo():document.execCommand('undo'));tool('重做',()=>cm?cm.redo():document.execCommand('redo'));tool('查找',()=>openFind('find'));tool('替换',()=>openFind('replace'));if(cm){const wrap=tool('自动换行',()=>{cm.setOption('lineWrapping',!cm.getOption('lineWrapping'));wrap.setAttribute('aria-pressed',String(cm.getOption('lineWrapping')));});wrap.setAttribute('aria-pressed','false');tool('字号 −',()=>zoomText(-1));tool('字号 +',()=>zoomText(1));tool('适应内容',()=>fitText(getText()));const cursor=el('span',undefined,'fileCodeCursor');tools.append(cursor);const syncCursor=()=>{const pos=cm.getCursor();cursor.textContent=`行 ${pos.line+1} · 列 ${pos.ch+1} / ${cm.lineCount()} 行`;};cm.on('cursorActivity',syncCursor);cm.on('change',syncCursor);syncCursor();}if(/\.jso[nm]$/i.test(path)){tool('检查 JSON',()=>{try{JSON.parse(getText());msg.textContent='JSON 格式正确。';}catch(e){msg.textContent='JSON 格式错误：'+e.message;}});tool('格式化 JSON',async ()=>{try{const formatted=JSON.stringify(JSON.parse(getText()),null,2);if(!(await uiConfirm('格式化会重新序列化 JSON，可能改变数字精度、重复键及键顺序。继续？',{"title":"格式化 JSON","confirmText":"格式化","tone":"warning"})))return;if(cm){cm.operation(()=>cm.replaceRange(formatted.replace(/\n/g,lineEnding),{line:0,ch:0},{line:cm.lastLine(),ch:cm.getLine(cm.lastLine()).length}));}else{text.value=formatted;}update();}catch(e){msg.textContent='格式化失败：'+e.message;}});}}
  function zoomText(delta){fontSize=Math.min(22,Math.max(11,fontSize+delta));main.style.setProperty('--editor-font',fontSize+'px');fitText(getText());cm?.refresh();}
  async function renderText(r){releaseText();grid=null;d.classList.remove('workspaceSheet');d.classList.add('workspaceCode');original=csvSource?csvOriginal:r.text;fitText(r.text);const endings=r.text.match(/\r\n|\r|\n/g)||[];lineEnding=endings[0]||'\n';mixed=new Set(endings).size>1;text=el('textarea',undefined,'fileTextEditor');text.value=r.text;text.spellcheck=false;text.wrap=readSystemPreferences().editorWrap?'soft':'off';text.style.whiteSpace=readSystemPreferences().editorWrap?'pre-wrap':'pre';text.setAttribute('aria-label','文件内容');main.replaceChildren(text);text.addEventListener('input',update);tabs.hidden=true;
    try{await loadFileVendor();if(!d.open)return;const filename=path.split('/').pop().toLowerCase(),ext=filename.split('.').pop(),mode=({json:{name:'javascript',json:true},jsom:{name:'javascript',json:true},yaml:'yaml',yml:'yaml',sh:'shell',md:'markdown',js:'javascript',jsx:'javascript',ts:'javascript',tsx:'javascript',py:'python',html:'htmlmixed',htm:'htmlmixed',xml:'xml',css:'css',sql:'sql',ini:'properties',conf:'properties',env:'properties',properties:'properties',toml:'properties',cfg:'properties',dockerfile:'dockerfile',makefile:'makefile',java:'text/x-java',cs:'text/x-csharp',cpp:'text/x-c++src',c:'text/x-csrc',go:'go',rs:'rust',ps1:'powershell'})[ext]||null;cm=CodeMirror.fromTextArea(text,{mode,lineNumbers:readSystemPreferences().editorLineNumbers,indentUnit:2,tabSize:2,matchBrackets:true,foldGutter:true,gutters:readSystemPreferences().editorLineNumbers?['CodeMirror-linenumbers','CodeMirror-foldgutter']:['CodeMirror-foldgutter'],lineWrapping:readSystemPreferences().editorWrap,viewportMargin:10,lineSeparator:lineEnding,extraKeys:{'Tab':'indentMore','Shift-Tab':'indentLess'}});cm.setValue(r.text.replace(/\r\n|\r|\n/g,lineEnding));cm.clearHistory();let activeLine=null;const highlightLine=()=>{if(activeLine)cm.removeLineClass(activeLine,'background','fileCodeActiveLine');activeLine=cm.getLineHandle(cm.getCursor().line);if(activeLine)cm.addLineClass(activeLine,'background','fileCodeActiveLine');};cm.on('cursorActivity',highlightLine);highlightLine();cm.on('change',update);cm.getInputField().setAttribute('aria-label','代码编辑区');cm.refresh();}catch(e){msg.textContent='专业编辑器加载失败，已切换为基础文本编辑。';}
    if(csvSource){csvRawBase=r.text;csvRawDisplay=getText();}textTools();msg.textContent=(cm?'代码编辑器':'基础编辑器')+' · '+r.encoding+' · '+(mixed?'混合换行（修改后统一）':lineEnding==='\r\n'?'CRLF':lineEnding==='\r'?'CR':'LF')+' · Ctrl+S 保存 · 不执行文件内容';}
  const key=(sheet,row,col)=>`${sheet}:${row}:${col}`;
  function applyChanges(items,record=true){if(!model?.editable||busy||!items.length)return;const transaction=[];for(const item of items){const k=key(item.sheet,item.row,item.col),before=edits.get(k),base=before?.base??item.base;if(item.value===(before?.value??base))continue;const after=item.value===base?null:{...item,base};transaction.push({k,before,after});if(after)edits.set(k,after);else edits.delete(k);}
    if(transaction.length&&record){undo.push(transaction);redo=[];}refreshGrid();update();}
  function history(from,to,reverse){if(!from.length||busy)return;const tr=from.pop();for(const {k,before,after} of tr){const v=reverse?before:after;if(v)edits.set(k,v);else edits.delete(k);}to.push(tr);refreshGrid();update();}
  function refreshGrid(){if(!grid)return;for(const input of grid.querySelectorAll('input[data-cell]')){const draft=edits.get(input.dataset.cell);const v=draft?.value??input.dataset.original;input.value=v.replace(/\r\n|\r|\n/g,' ↵ ');input.title=v;input.readOnly=!model.editable||model.csv&&!csvDoc.rows[model.start+Number(input.dataset.row)-1]?.[Number(input.dataset.col)]||/[\r\n]/.test(v);input.classList.toggle('cellChanged',!!draft);if(input===activeCell){const f=main.querySelector('.fileFormulaBar textarea');if(f&&document.activeElement!==f)f.value=v;}}}
  function renderSheet(r){releaseText();d.classList.remove('workspaceCode');d.classList.add('workspaceSheet');activeCell=null;selectedRange=null;tabs.hidden=false;tabs.replaceChildren();tools.replaceChildren();main.replaceChildren();
    for(const [i,name] of r.sheets.entries()){const tab=button(name,()=>load(i,1),i===r.sheet?'primary':'secondary');tab.setAttribute('aria-pressed',String(i===r.sheet));tabs.append(tab);}
    tools.append(el('span',r.csv?'CSV 表格':'工作簿','fileEditorMode'));if(r.csv)tool('原始文本',()=>switchToText());else if(r.editable&&r.total_cols<16)tool(showBlank?'隐藏空白列':'显示空白列',()=>{showBlank=!showBlank;renderSheet(r);});
    tool('撤销',()=>history(undo,redo,true));tool('重做',()=>history(redo,undo,false));tool('查找',()=>openFind('find'));tool('替换',()=>openFind('replace'));
    if(r.start>1)tool('上一区域',()=>load(r.sheet,Math.max(1,r.start-rangeSize)));if(r.start+rangeSize<=r.total_rows||!r.csv&&r.editable&&r.rows.length===rangeSize&&r.start+rangeSize<=1048576)tool('下一区域',()=>load(r.sheet,r.start+rangeSize));const jump=el('input');jump.type='number';jump.min=1;jump.max=r.editable&&!r.csv?1048576:Math.max(1,r.total_rows);jump.value=r.start;jump.setAttribute('aria-label','起始行');jump.className='fileRowJump';tools.append(jump);tool('跳转行',()=>{const n=Number(jump.value);if(Number.isInteger(n)&&n>=1&&n<=Number(jump.max))load(r.sheet,n);});
    grid=el('div',undefined,'fileWorkspaceGrid');const table=el('table',undefined,'fileWorkspaceTable'),head=el('thead'),hr=el('tr');hr.append(el('th','行'));const width=Math.min(r.rows[0]?.length||0,r.csv||!showBlank?Math.max(1,r.total_cols):40);const widths=[];const colgroup=el('colgroup');const rowCol=el('col');rowCol.style.width='48px';colgroup.append(rowCol);for(let j=0;j<width;j++){const col=el('col'),th=el('th',colLetter(j)),handle=el('span',undefined,'fileColumnResize');const sample=r.rows.slice(0,80).map(row=>String(row[j]??'').split(/\r?\n/)[0]);const w=Math.min(310,Math.max(78,...sample.map(v=>Array.from(v).reduce((n,c)=>n+(/[^\x00-\xff]/.test(c)?2:1),0)*7.4+24)));widths.push(w);col.style.width=w+'px';colgroup.append(col);th.append(handle);handle.addEventListener('pointerdown',e=>{e.preventDefault();handle.setPointerCapture(e.pointerId);const start=e.clientX,initial=widths[j];const move=ev=>{widths[j]=Math.max(56,Math.min(700,initial+ev.clientX-start));col.style.width=widths[j]+'px';table.style.width=(48+widths.reduce((a,b)=>a+b,0))+'px';};const end=()=>{fitWorkspace(Math.max(580,48+widths.reduce((a,b)=>a+b,0)+18),Math.max(180,Math.min(2400,32*(r.rows.length+1)+42)));handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',end);handle.removeEventListener('pointercancel',end);};handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',end);handle.addEventListener('pointercancel',end);});hr.append(th);}head.append(hr);const tb=el('tbody');
    r.rows.forEach((row,i)=>{const tr=el('tr');tr.append(el('th',String(r.start+i)));row.slice(0,width).forEach((v,j)=>{const td=el('td'),input=el('input');input.value=v;input.dataset.original=v;input.dataset.cell=key(r.sheet,r.start+i,j+1);input.setAttribute('aria-label',colLetter(j)+(r.start+i));input.readOnly=!r.editable||r.csv&&!csvDoc.rows[r.start+i-1]?.[j]||/[\r\n]/.test(v);input.dataset.row=String(i);input.dataset.col=String(j);input.title=v;input.spellcheck=false;const item=()=>({sheet:r.sheet,row:r.start+i,col:j+1,value:input.value,base:v});let anchor=null;input.addEventListener('pointerdown',e=>{anchor=e.shiftKey?selectedRange:null;});input.addEventListener('focus',()=>selectCell(input));input.addEventListener('click',e=>{if(e.shiftKey&&anchor){selectedRange=anchor;selectCell(input,true);}else selectCell(input);anchor=null;});input.addEventListener('change',()=>{if(!input.readOnly)applyChanges([item()]);});input.addEventListener('input',()=>{const k=input.dataset.cell,before=edits.get(k);const value=input.value,base=v;const after=value===base?null:{...item(),base};if(after)edits.set(k,after);else edits.delete(k);undo.push([{k,before,after}]);redo=[];input.classList.toggle('cellChanged',!!after);if(activeCell===input)formula.value=value;input.title=value;update();});input.addEventListener('keydown',e=>{let next;if(e.key==='Enter'){next=tb.rows[i+(e.shiftKey?-1:1)]?.cells[j+1]?.firstChild;}else if(e.key==='ArrowDown'&&!e.altKey){next=tb.rows[i+1]?.cells[j+1]?.firstChild;}else if(e.key==='ArrowUp'&&!e.altKey){next=tb.rows[i-1]?.cells[j+1]?.firstChild;}else if((e.ctrlKey||e.metaKey)&&['z','y'].includes(e.key.toLowerCase())){e.preventDefault();if(e.key.toLowerCase()==='y'||e.shiftKey)history(redo,undo,false);else history(undo,redo,true);return;}if(next){e.preventDefault();next.focus();next.select();}});input.addEventListener('paste',e=>{if(input.readOnly)return;const raw=e.clipboardData?.getData('text/plain')||'';if(!/[\t\r\n]/.test(raw))return;e.preventDefault();const rows=parseFileTsv(raw);if(!rows){msg.textContent='剪贴板含无法安全显示的跨行单元格或不完整引号，请使用 Excel 修改此区域。';return;}if(rows.some((cells,offset)=>!r.rows[i+offset]||j+cells.length>width||r.csv&&j+cells.length>csvDoc.rows[r.start+i+offset-1].length)||rows.reduce((n,x)=>n+x.length,0)>4000){msg.textContent='粘贴区域超出当前显示范围或 4000 格上限，未修改。';return;}const items=[];rows.forEach((cells,di)=>cells.forEach((value,dj)=>items.push({sheet:r.sheet,row:r.start+i+di,col:j+dj+1,value,base:r.rows[i+di][j+dj]})));applyChanges(items);});td.append(input);tr.append(td);});tb.append(tr);});table.append(colgroup,head,tb);table.style.width=(48+widths.reduce((a,b)=>a+b,0))+'px';grid.append(table);
    const formulaBar=el('div',undefined,'fileFormulaBar'),address=el('span','A1','fileCellAddress'),fx=el('span','fx','fileFormulaSymbol'),formula=el('textarea');formula.rows=1;formula.spellcheck=false;formula.setAttribute('aria-label','单元格内容');formulaBar.append(address,fx,formula);main.append(formulaBar,grid);
    function selectCell(input,extend=false){if(!input)return;const prev=selectedRange;activeCell=input;const row=Number(input.dataset.row),col=Number(input.dataset.col);selectedRange=extend&&prev?{r1:prev.r1,c1:prev.c1,r2:row,c2:col}:{r1:row,c1:col,r2:row,c2:col};address.textContent=input.getAttribute('aria-label');const draft=edits.get(input.dataset.cell);formula.value=draft?.value??input.dataset.original;formula.readOnly=!r.editable||r.csv&&!csvDoc.rows[r.start+row-1]?.[col];for(const c of grid.querySelectorAll('.cellSelected'))c.classList.remove('cellSelected');for(let y=Math.min(selectedRange.r1,row);y<=Math.max(selectedRange.r1,row);y++)for(let z=Math.min(selectedRange.c1,col);z<=Math.max(selectedRange.c1,col);z++)tb.rows[y]?.cells[z+1]?.firstChild?.classList.add('cellSelected');}
    pickSheetCell=selectCell;
    formula.addEventListener('input',()=>{if(!activeCell||formula.readOnly)return;const i=Number(activeCell.dataset.row),j=Number(activeCell.dataset.col);applyChanges([{sheet:r.sheet,row:r.start+i,col:j+1,value:formula.value,base:r.rows[i][j]}]);});formula.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();activeCell?.focus();}});
    grid.addEventListener('copy',e=>{if(!selectedRange||selectedRange.r1===selectedRange.r2&&selectedRange.c1===selectedRange.c2)return;const rr=selectedRange,out=[];for(let y=Math.min(rr.r1,rr.r2);y<=Math.max(rr.r1,rr.r2);y++){const cells=[];for(let z=Math.min(rr.c1,rr.c2);z<=Math.max(rr.c1,rr.c2);z++){const inp=tb.rows[y]?.cells[z+1]?.firstChild;const value=inp?(edits.get(inp.dataset.cell)?.value??inp.dataset.original):'';cells.push(/["\t\r\n]/.test(value)?'"'+value.replace(/"/g,'""')+'"':value);}out.push(cells.join('\t'));}e.preventDefault();e.clipboardData.setData('text/plain',out.join('\r\n'));});
    refreshGrid();selectCell(tb.rows[0]?.cells[1]?.firstChild);fitWorkspace(Math.max(580,48+widths.reduce((a,b)=>a+b,0)+18),Math.max(180,Math.min(2400,32*(r.rows.length+1)+42)));msg.textContent=`第 ${r.start}–${r.start+Math.max(0,r.rows.length-1)} 行 / 共 ${r.total_rows} 行 · ${r.total_cols} 列（最多显示前 40 列） · ${r.csv?'CSV · 原始字段格式保留':r.editable?'可直接编辑、批量粘贴 TSV · 跨工作表保留草稿':'旧 XLS 仅查看'}`;
  }
  function csvRegion(start=1){const width=Math.min(40,csvDoc.width),rows=csvDoc.rows.slice(start-1,start-1+rangeSize).map(row=>Array.from({length:width},(_,i)=>row[i]?.value??''));model={kind:'sheet',csv:true,editable:true,sheet:0,sheets:['CSV'],start,total_rows:csvDoc.rows.length,total_cols:csvDoc.width,rows};renderSheet(model);update();}
  async function switchToText(){const value=csvCurrent();busy=true;update();try{edits.clear();undo=[];redo=[];model={...csvSource,text:value};await renderText(model);}finally{busy=false;update();}}
  async function switchToCsv(){let value=getText();if(csvRawBase!==null&&value===csvRawDisplay)value=csvRawBase;else if(mixed&&!(await uiConfirm('混合换行的文本已修改，转换表格会统一换行。继续？',{"title":"转换为 CSV 表格","confirmText":"继续转换","tone":"warning"})))return;try{const doc=parseEditorCsv(value,csvDelimiter);csvDoc=doc;edits.clear();undo=[];redo=[];csvRegion();}catch(e){msg.textContent='无法切换表格：'+e.message+'；请在文本模式修正。';}}
  async function load(sheet=0,start=1){if(busy)return;if(csvGrid()){csvRegion(start);return;}busy=true;update();msg.textContent='正在读取文件…';try{const r=await operate({action:'read',path,sheet,start,limit:rangeSize});if(!d.open)return;if(version!==null&&version!==r.version)throw new Error('文件已被其他任务修改，请关闭后重新打开；当前草稿未丢失。');version=r.version;model=r;if(r.kind==='text'&&/\.csv$/i.test(path)){csvSource=r;csvOriginal=r.text;try{csvDoc=parseEditorCsv(r.text);csvRegion();}catch(e){await renderText(r);msg.textContent='CSV 表格解析失败：'+e.message+'；已使用原始文本。';}}else if(r.kind==='text')await renderText(r);else renderSheet(r);}catch(e){msg.textContent='读取失败：'+e.message;}finally{busy=false;update();if(cm)requestAnimationFrame(()=>{if(d.open)cm.refresh();});}}
  await load();
}

// Link expansion changes only the URI authority and fragment, not query parameters.
// V1.8.29: pasted addresses are validated independently of DNS names.
function normalizeLinkIp(value){
  let ip=String(value??'').trim();if(ip.startsWith('[')&&ip.endsWith(']')){ip=ip.slice(1,-1);if(!ip.includes(':'))return '';}
  if(/^\d{1,3}(?:\.\d{1,3}){3}$/.test(ip)){const parts=ip.split('.');return parts.every(x=>String(Number(x))===x&&Number(x)<=255)?parts.join('.'):'';}
  if(!ip.includes(':')||!/^[0-9a-f:.]+$/i.test(ip))return '';
  try{const host=new URL('http://['+ip+']/').hostname;return host.startsWith('[')&&host.endsWith(']')?host.slice(1,-1).toLowerCase():'';}catch{return '';}
}
function parsePastedLinkIps(text){
  const raw=String(text??'');if(raw.length>100000)throw new Error('IP 列表过长，请分批处理（最多1000个 IP）');
  const tokens=raw.trim().split(/[\s,;，；、]+/).filter(Boolean),valid=[],invalid=[];let duplicates=0;const seen=new Set();
  if(tokens.length>1000)throw new Error('每次最多输入1000个 IP，请分批处理');
  for(const token of tokens){const ip=normalizeLinkIp(token);if(!ip){invalid.push(token);continue;}if(seen.has(ip)){duplicates++;continue;}seen.add(ip);valid.push(ip);}
  return {valid,invalid,duplicates};
}
function expandDnsLinks(template,names,pattern,ipMode=false){
  const match=template.trim().match(/^(vless:\/\/[^@\s]+@)(\[[^\]]+\]|[^:/?#\s]+)(:\d+)([^#\r\n]*)(?:#(.*))?$/i);
  if(!match)throw new Error('请输入完整的 VLESS 链接（含域名及端口）');
  let original=match[5]||'';try{original=decodeURIComponent(original);}catch{throw new Error('原链接名称 URL 编码无效');}
  const unique=[...new Set(names.map(n=>ipMode?normalizeLinkIp(n):n.toLowerCase().replace(/\.$/,'')))];
  if(!unique.length)throw new Error(ipMode?'没有可用 IP':'没有符合分组设置的 DNS 记录');
  if(typeof pattern!=='function'&&!pattern.trim())throw new Error('请填写命名规则');
  return unique.map((domain,i)=>{if(ipMode?!domain:!/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(domain))throw new Error(ipMode?'存在无效 IP':'存在不适用的域名（例如通配符），请调整分组');const values={domain,subdomain:ipMode?domain:domain.split('.')[0],index:String(i+1),original};const label=typeof pattern==='function'?pattern(domain,i,original):pattern.replace(/\{(domain|subdomain|index|original)\}/g,(_,k)=>values[k]);const authority=ipMode&&domain.includes(':')?'['+domain+']':domain;return match[1]+authority+match[3]+match[4]+'#'+encodeURIComponent(label);}).join('\n');
}
// V1.8.17: editable, per-account label mappings and ordered naming components.
const dnsLinkTypes=[['text','自定义内容'],['label','域名（映射标签）'],['number','数字序号'],['upper','大写字母序号'],['lower','小写字母序号'],['domain','完整域名'],['subdomain','子域名'],['original','原链接名称']];
function defaultDnsLinkNaming(){return {mappings:[['hk','香港'],['jp','日本'],['kr','韩国'],['sg','新加坡'],['us','美国'],['sj','随机']].map(([keyword,label])=>({keyword,label})),parts:[{type:'text',text:'电信优选'},{type:'number',start:1,direction:1},{type:'text',text:'|美国|TCP|'},{type:'label'},{type:'text',text:'|8443'}]};}
function normalizeDnsLinkNaming(value){
  const n=JSON.parse(JSON.stringify(value??defaultDnsLinkNaming()));
  if(!Array.isArray(n.groups)){
    const carrier=/^(?:zdx|zlt|zyd|dx|lt|yd|ct|cu|cm)$/i;
    n.groups=[{id:'carrier',name:'运营商',mappings:n.mappings.filter(r=>carrier.test(String(r.keyword).trim()))},{id:'region',name:'地区',mappings:n.mappings.filter(r=>!carrier.test(String(r.keyword).trim()))}];
  }
  return n;
}
function dnsLinkGroupLabel(naming,domain,id){const g=naming.groups.find(g=>g.id===id);if(!g)throw new Error('引用的映射分组不存在');return dnsLinkLabel(domain,g.mappings,'');}
function dnsLinkLabel(domain,mappings,fallback){const name=dnsGroupName(domain),sub=name.split('.')[0];let best=null;for(const row of mappings){const k=dnsGroupKeyword(row.keyword),v=String(row.label??'').trim();if(!k||!v)continue;if((k.includes('.')?name===dnsGroupName(k):sub.includes(k))&&(!best||k.length>best.length))best={length:k.length,label:v};}return best?.label||(fallback??name);}
function dnsLinkSequence(part,index){const start=Number(part.start),direction=Number(part.direction),n=start+index*direction;if(!Number.isSafeInteger(start)||start<1||start>1000000||![-1,1].includes(direction)||!Number.isSafeInteger(n)||n<1)throw new Error('序号超出范围：请调整起始值或递减方向');if(part.type==='number')return String(n);let value=n,out='';while(value>0){value--;out=String.fromCharCode(65+value%26)+out;value=Math.floor(value/26);}return part.type==='lower'?out.toLowerCase():out;}
function dnsLinkName(naming,domain,index,original=''){const label=dnsLinkLabel(domain,naming.mappings);const values={label,domain,subdomain:domain.split('.')[0],original};const result=naming.parts.map(p=>p.type==='group'?dnsLinkGroupLabel(naming,domain,p.group_id):p.type==='text'?String(p.text??'').replace(/域名/g,()=>label):['number','upper','lower'].includes(p.type)?dnsLinkSequence(p,index):values[p.type]??'').join('');if(!result.trim())throw new Error('请添加命名内容');if(result.length>1000)throw new Error('生成名称过长');return result;}
// V1.8.21: naming groups select a specific mapping label; numbering resets per group.
function dnsLinkRuleRows(naming,domains){
  const unique=dnsGroupUnique(domains,dnsGroupName);
  if(!naming.rule_groups?.length)return unique.map((domain,index)=>({domain,index,parts:naming.parts,group:''}));
  const buckets=naming.rule_groups.map(()=>[]),unmatched=[];
  for(const domain of unique){const i=naming.rule_groups.findIndex(r=>r.label&&dnsLinkGroupLabel(naming,domain,r.group_id)===r.label);if(i<0)unmatched.push({domain,index:0,parts:null,group:'未匹配'});else buckets[i].push(domain);}
  return naming.rule_groups.flatMap((r,i)=>buckets[i].map((domain,index)=>({domain,index,parts:r.parts,group:r.name}))).concat(unmatched);
}
function dnsLinkIpRows(naming,ips,ruleId,labels={}){
  const rule=ruleId?(naming.rule_groups||[]).find(r=>r.id===ruleId):null;
  if(ruleId&&!rule)return ips.map((domain,index)=>({domain,index,parts:null,group:'所选命名分组已不存在',ipLabels:{}}));
  const chosen={};for(const g of naming.groups){const value=labels[g.id];if(dnsLinkLabels(g).includes(value))chosen[g.id]=value;}
  if(rule)chosen[rule.group_id]=rule.label;
  return ips.map((domain,index)=>({domain,index,parts:rule?.parts||naming.parts,group:rule?.name||'单一规则',ipLabels:chosen}));
}
function dnsLinkRowName(naming,row,original){
  if(!row.parts)return row.ipLabels?'请重新选择命名分组':'未匹配命名分组';
  if(!row.ipLabels)return dnsLinkName({...naming,parts:row.parts},row.domain,row.index,original);
  const label=row.domain,values={label,domain:row.domain,subdomain:row.domain,original};
  const result=row.parts.map(p=>p.type==='group'?row.ipLabels[p.group_id]||'':p.type==='text'?String(p.text??'').replace(/域名/g,()=>label):['number','upper','lower'].includes(p.type)?dnsLinkSequence(p,row.index):values[p.type]??'').join('');
  if(!result.trim())throw new Error('请添加命名内容');if(result.length>1000)throw new Error('生成名称过长');return result;
}
function dnsLinkIpOutput(template,naming,ips,ruleId,labels){const rows=dnsLinkIpRows(naming,ips,ruleId,labels);if(rows.some(r=>!r.parts))throw new Error('所选命名分组已不存在，请重新选择');return expandDnsLinks(template,rows.map(r=>r.domain),(ip,i,original)=>dnsLinkRowName(naming,rows[i],original),true);}
function dnsLinkGroupedOutput(template,naming,domains){const rows=dnsLinkRuleRows(naming,domains);const missing=rows.filter(r=>!r.parts);if(missing.length)throw new Error('有 '+missing.length+' 个域名未匹配命名分组，请补充规则：'+missing.slice(0,3).map(r=>r.domain).join('、'));return expandDnsLinks(template,rows.map(r=>r.domain),(domain,i,original)=>dnsLinkRowName(naming,rows[i],original));}
function dnsLinkAllParts(naming){return [...naming.parts,...(naming.rule_groups||[]).flatMap(r=>r.parts)];}
function dnsLinkLabels(group){return [...new Set((group?.mappings||[]).map(r=>String(r.label).trim()).filter(Boolean))];}
function dnsLinkRuleId(){return 'rule_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2,10);}
function dnsLinkRequestSignature(params){const {settings,...rest}=params;const {link_naming,...relevant}=settings||{};return JSON.stringify({...rest,settings:relevant});}
function linkGeneratorPanel(id,request,hasConditions){
  const panel=el('section',undefined,'columns dnsLinkPanel'),head=el('div',undefined,'heading'),title=el('div'),body=el('div',undefined,'dnsLinkBody'),key='cloudflare_links_'+id;title.append(el('h3','批量链接生成'),el('p','可读取 DNS 分组或粘贴 IP 列表，按命名规则为每个地址生成一条 VLESS 链接。'));const fold=button('',()=>{cfg.ui_settings_collapsed??={};cfg.ui_settings_collapsed[key]=!body.hidden;draw();changed(true);});head.append(title,fold);panel.append(head,body);function draw(){body.hidden=cfg.ui_settings_collapsed?.[key]!==false;fold.textContent=body.hidden?'展开 ▾':'收起 ▴';fold.setAttribute('aria-expanded',String(!body.hidden));}draw();
  const settings=profileSettings('cloudflare',id);let naming=normalizeDnsLinkNaming(settings.link_naming);
  const template=el('textarea'),output=el('textarea'),status=el('p','请先读取分组中的记录名称。','muted'),preview=el('div',undefined,'linkNamePreview');template.rows=3;template.spellcheck=false;template.placeholder='vless://…@example.com:8443?...#名称';output.rows=6;output.readOnly=true;output.spellcheck=false;let names=[],stamp='',busy=false,sourceMode='dns',ipRuleId='',ipLabels={},ipDraft='';
  const label=(name,control)=>{const l=el('label',undefined,'field');l.append(el('span',name),control);return l;};
  const section=(name,desc)=>{const x=el('section',undefined,'linkEditorSection');x.append(el('h3',name),el('p',desc,'muted'));return x;};
  function commit(){settings.link_naming=JSON.parse(JSON.stringify(naming));changed(true);updatePreview();}
  function getOriginal(){try{return decodeURIComponent(template.value.trim().split('#').slice(1).join('#'));}catch{return '';}}
  function fresh(){return sourceMode==='ip'?names.length>0:!!stamp&&stamp===dnsLinkRequestSignature(request());}
  function rowsFor(n,addresses){return sourceMode==='ip'&&fresh()?dnsLinkIpRows(n,addresses,ipRuleId,ipLabels):dnsLinkRuleRows(n,addresses);}
  function updatePreview(){output.value='';preview.replaceChildren();const original=getOriginal();if(!names.length){preview.append(el('p','读取分组或粘贴 IP 后显示地址、标签和生成名称。','muted'));return;}if(!fresh()){preview.append(el('p','读取分组已变更，请重新读取。','errorText'));return;}const table=el('table',undefined,'linkPreviewTable'),thead=el('thead'),hr=el('tr');for(const t of ['组内序号',sourceMode==='ip'?'IP 地址':'DNS 记录名称','映射标签','生成名称'])hr.append(el('th',t));thead.append(hr);table.append(thead);const tbody=el('tbody');for(const row of rowsFor(naming,names)){const {domain:name,index:i}=row;const tr=el('tr'),tagCell=el('td');for(const g of naming.groups){const v=row.ipLabels?row.ipLabels[g.id]:dnsLinkGroupLabel(naming,name,g.id);if(v)tagCell.append(el('span',g.name+'：'+v,'tag good'));}if(!tagCell.childElementCount){const v=row.ipLabels?'未指定':dnsLinkLabel(name,naming.mappings);tagCell.append(el('span',v,'tag '+(!row.ipLabels&&v!==name?'good':'')));}let text;try{text=dnsLinkRowName(naming,row,original);}catch(e){text=e.message;}const seq=el('td',row.parts?String(i+1):'—');if(row.group)seq.append(el('small',row.group,'linkRowGroup muted'));tr.append(seq,el('td',name),tagCell,el('td',text));tbody.append(tr);}table.append(tbody);preview.append(table);}
  template.addEventListener('input',updatePreview);
  // V1.8.18: compact entry cards; each modal uses an isolated draft.
  const tools=el('div',undefined,'linkConfigTools'),mappingSummary=el('p',undefined,'muted'),namingSummary=el('p',undefined,'muted');
  function refreshSummaries(){mappingSummary.textContent=naming.groups.length+' 个分组 · '+naming.groups.map(g=>g.name+' '+g.mappings.length+' 项').join('、');namingSummary.textContent=naming.rule_groups?.length?naming.rule_groups.length+' 个命名分组 · 独立编号':naming.parts.length+' 个组合项 · 单一规则';}
  function openEditor(kind){
    const isMapping=kind==='mapping',caption=isMapping?'域名关键词映射':'命名规则',naming=normalizeDnsLinkNaming(settings.link_naming);
    const dialog=el('dialog',undefined,'recordDialog linkConfigDialog'),shell=el('div',undefined,'linkModalShell'),header=el('header',undefined,'linkModalHeader'),title=el('div'),scroll=el('div',undefined,'linkModalScroll'),layout=el('div',undefined,'linkModalLayout'),side=el('aside',undefined,'linkModalAside'),live=el('div',undefined,'linkModalLive'),foot=el('div',undefined,'linkModalFooter'),err=el('p','','errorText');
    dialog.setAttribute('aria-label',caption);err.setAttribute('role','alert');
    title.append(el('small','批量链接生成','muted'),el('h2',caption),el('p',isMapping?'各分组独立匹配，同一个域名可以同时获得运营商和地区标签。':'自由组合文字、标签与序号，按顺序生成链接名称。','muted'));
    const close=button('×',()=>dialog.close(),'secondary linkModalClose');close.setAttribute('aria-label','关闭');header.append(title,close);
    function showError(text){err.textContent=text;}
    function commit(){showError('');drawLive();}
    function drawLive(){live.replaceChildren();const actual=names.length&&fresh()&&(!isMapping||sourceMode==='dns');const domains=actual?names:['zdxsg.example.com','zdxjp.example.com','zdxkr.example.com'];live.append(el('small',actual?'当前'+(sourceMode==='ip'?'粘贴的 IP':'读取的域名')+' · 共 '+domains.length+' 个':'示例数据 · 读取分组后显示真实域名','muted'));for(const entry of (isMapping?domains.map((domain,index)=>({domain,index})):actual?rowsFor(naming,domains):dnsLinkRuleRows(naming,domains))){const {domain,index:i}=entry;const row=el('div',undefined,'linkModalPreviewRow');row.append(el('small',String(i+1).padStart(2,'0')+'  '+domain,'muted'));if(isMapping){const tags=el('div',undefined,'linkGroupedTags');for(const g of naming.groups){const mapped=dnsLinkGroupLabel(naming,domain,g.id);tags.append(el('span',g.name+'：'+(mapped||'未匹配'),'tag '+(mapped?'good':'')));}row.append(tags);}else{try{if(entry.group)row.append(el('small',entry.group,'muted'));row.append(el('strong',dnsLinkRowName(naming,entry,getOriginal()||'原名称'),'linkModalName'));}catch(e){row.append(el('p',e.message,'errorText'));}}live.append(row);}}
    function validate(){
      if(isMapping){const names=new Set();let count=0;for(const g of naming.groups){const name=g.name.trim();if(!name||name.length>50||names.has(name))throw new Error('请填写不重复的分组名称（最多50字）');names.add(name);for(const [i,r] of g.mappings.entries()){if(!r.keyword.trim()||!r.label.trim())throw new Error(g.name+' 第 '+(i+1)+' 条映射请完整填写关键词及标签');count++;}}if(!naming.groups.length||naming.groups.length>20||count>100)throw new Error('支持1至20组、合计最多100条映射');}
      else{for(const list of [naming.parts,...(naming.rule_groups||[]).map(r=>r.parts)]){if(!list.length||list.length>40)throw new Error('请设置1至40个组合项');for(const p of list){if(['number','upper','lower'].includes(p.type)&&(!Number.isSafeInteger(p.start)||p.start<1||p.start>1000000||![-1,1].includes(p.direction)))throw new Error('序号起始值须为1至1000000的整数');if(p.type==='group'&&!naming.groups.some(g=>g.id===p.group_id))throw new Error('请选择有效映射分组');}}}
      const ids=new Set(),selectors=new Set(),titles=new Set();for(const r of naming.rule_groups||[]){const key=JSON.stringify([r.group_id,r.label]);if(!r.name.trim()||r.name.length>50||titles.has(r.name.trim())||ids.has(r.id)||selectors.has(key))throw new Error('命名分组名称或映射标签重复，请调整');if(!dnsLinkLabels(naming.groups.find(g=>g.id===r.group_id)).includes(r.label))throw new Error('命名分组 '+r.name+' 的映射标签不存在，请重新选择');ids.add(r.id);titles.add(r.name.trim());selectors.add(key);}
      if(!isMapping){const demo=names.length&&fresh()?names:['zdxsg.example.com'];for(const row of rowsFor(naming,demo))if(row.parts)dnsLinkRowName(naming,row,getOriginal()||'原名称');}

    }
    function mappingEditor(){
      const mapping=section('映射分组','同组内最长关键词优先；不同组互不影响。完整域名精确匹配。'),tabs=el('div',undefined,'linkGroupTabs'),content=el('div',undefined,'linkGroupContent');let active=(naming.groups.find(g=>g.mappings.length)||naming.groups[0])?.id;
      function drawTabs(){tabs.replaceChildren();for(const g of naming.groups){const b=button(g.name+' · '+g.mappings.length,()=>{active=g.id;render();},'secondary linkGroupTab');b.setAttribute('aria-pressed',String(active===g.id));tabs.append(b);}tabs.append(button('＋ 添加分组',()=>{if(naming.groups.length>=20)return showError('最多20个分组');let i=1;while(naming.groups.some(g=>g.name==='分组 '+i))i++;const id='group_'+Date.now().toString(36)+'_'+i;naming.groups.push({id,name:'分组 '+i,mappings:[]});active=id;render();commit();}));}
      function render(){drawTabs();content.replaceChildren();const g=naming.groups.find(g=>g.id===active);if(!g)return;
        const groupHead=el('div',undefined,'linkGroupHead'),name=el('input');name.value=g.name;name.maxLength=50;name.setAttribute('aria-label','分组名称');name.addEventListener('input',()=>{g.name=name.value;drawTabs();commit();});
        const remove=button('删除分组',async ()=>{if(dnsLinkAllParts(naming).some(p=>p.type==='group'&&p.group_id===g.id)||(naming.rule_groups||[]).some(r=>r.group_id===g.id))return showError('该分组正在被命名规则引用，请先移除引用');if(naming.groups.length===1)return showError('至少保留一个分组');if(!(await uiConfirm('删除该映射分组？',{"title":"删除映射分组","confirmText":"删除分组","tone":"danger"})))return;naming.groups=naming.groups.filter(x=>x.id!==g.id);active=naming.groups[0].id;render();commit();},'danger');groupHead.append(label('分组名称',name),remove);content.append(groupHead);
        const rows=el('div',undefined,'linkMappingRows'),header=el('div',undefined,'linkMappingRow linkCompactTableHead');header.append(el('span','关键词'),el('span',''),el('span','显示标签'),el('span','操作'));rows.append(header);
        for(const [i,r] of g.mappings.entries()){const row=el('div',undefined,'linkMappingRow'),k=el('input'),v=el('input');k.value=r.keyword;v.value=r.label;k.maxLength=253;v.maxLength=100;k.placeholder='例如 zdx';v.placeholder='例如 电信';k.setAttribute('aria-label','关键词 '+(i+1));v.setAttribute('aria-label','映射标签 '+(i+1));k.addEventListener('input',()=>{r.keyword=k.value;commit();});v.addEventListener('input',()=>{r.label=v.value;commit();});row.append(k,el('span','→','muted'),v,button('删除',()=>{g.mappings.splice(i,1);render();commit();},'danger'));rows.append(row);}
        if(!g.mappings.length)rows.append(el('p','此组暂无映射，可添加关键词。','muted'));content.append(rows);
        const actions=el('div',undefined,'actions');actions.append(button('＋ 添加映射',()=>{if(naming.groups.reduce((n,x)=>n+x.mappings.length,0)>=100)return showError('合计最多100条映射');g.mappings.push({keyword:'',label:''});render();commit();content.querySelector('.linkMappingRows .linkMappingRow:last-child input')?.focus();}),button('恢复默认映射',async ()=>{if(dnsLinkAllParts(naming).some(p=>p.type==='group'&&!['carrier','region'].includes(p.group_id))||(naming.rule_groups||[]).length)return showError('请先移除自定义分组引用');if((await uiConfirm('恢复默认映射？将替换当前分组。',{"title":"恢复默认映射","confirmText":"恢复默认","tone":"warning"}))){naming.groups=normalizeDnsLinkNaming(defaultDnsLinkNaming()).groups;active=naming.groups[0].id;render();commit();}}));content.append(actions);
      }
      mapping.append(tabs,content);render();return mapping;
    }
    function ruleEditor(){
  const rule=section('命名规则 · 自由组合','按照从上到下的顺序拼接。不自动加分隔符，文字和 |、/、- 等都可自行填写。数字或字母序号可设置起始位置和增减方向。'),parts=el('div',undefined,'linkRuleRows'),addActions=el('div',undefined,'actions'),groupBox=el('div',undefined,'linkNamingGroups');let active=naming.rule_groups?.[0]?.id;const current=()=>naming.rule_groups?.find(r=>r.id===active);const items=()=>current()?.parts||naming.parts;
  function makePart(type){return type.startsWith('group:')?{type:'group',group_id:type.slice(6)}:type==='text'?{type,text:''}:['number','upper','lower'].includes(type)?{type,start:1,direction:1}:{type};}
  function renderParts(){parts.replaceChildren();items().forEach((p,i)=>{const row=el('div',undefined,'linkRuleRow'),type=el('select'),edit=el('div',undefined,'linkPartEdit'),moves=el('div',undefined,'linkPartMoves');for(const [v,t] of [...dnsLinkTypes.map(([v,t])=>[v,v==='label'?'域名标签（旧版全局）':t]),...naming.groups.map(g=>['group:'+g.id,'映射组 · '+g.name])]){const o=el('option',t);o.value=v;type.append(o);}type.value=p.type==='group'?'group:'+p.group_id:p.type;type.setAttribute('aria-label','第 '+(i+1)+' 项类型');type.addEventListener('change',()=>{items()[i]=makePart(type.value);renderParts();commit();});if(p.type==='text'){const input=el('input');input.value=p.text??'';input.maxLength=500;input.placeholder='输入文字或连接符';input.setAttribute('aria-label','第 '+(i+1)+' 项自定义内容');input.addEventListener('input',()=>{p.text=input.value;commit();});edit.append(input);}else if(['number','upper','lower'].includes(p.type)){const start=el('input'),direction=el('select');start.type='number';start.min='1';start.max='1000000';start.step='1';start.value=p.start??1;start.setAttribute('aria-label','第 '+(i+1)+' 项起始值');for(const [v,t] of [['1','递增 ↑'],['-1','递减 ↓']]){const o=el('option',t);o.value=v;direction.append(o);}direction.value=String(p.direction??1);direction.setAttribute('aria-label','第 '+(i+1)+' 项序号方向');start.addEventListener('input',()=>{p.start=start.value===''?null:Number(start.value);commit();});direction.addEventListener('change',()=>{p.direction=Number(direction.value);commit();});edit.append(label(p.type==='number'?'起始数字':'起始位置（1 = A）',start),label('方向',direction));}else edit.append(el('span',p.type==='group'?'独立引用 · '+(naming.groups.find(g=>g.id===p.group_id)?.name||'未设置'):({label:'自动引用域名映射标签',domain:'实际 DNS 完整域名',subdomain:'域名第一段',original:'模板 # 后解码名称'})[p.type]||'','muted'));
    function move(delta){const j=i+delta;if(j<0||j>=items().length)return;[items()[i],items()[j]]=[items()[j],items()[i]];renderParts();commit();}const up=button('↑',()=>move(-1)),down=button('↓',()=>move(1));up.disabled=i===0;down.disabled=i===items().length-1;up.setAttribute('aria-label','上移第 '+(i+1)+' 项');down.setAttribute('aria-label','下移第 '+(i+1)+' 项');const del=button('删除',()=>{items().splice(i,1);renderParts();commit();},'danger');del.setAttribute('aria-label','删除第 '+(i+1)+' 项');moves.append(up,down,del);row.append(el('span',String(i+1),'linkPartIndex'),type,edit,moves);parts.append(row);});}
  function addPart(type){if(items().length>=40)return showError('命名规则最多40项');items().push(makePart(type));renderParts();commit();}
  for(const [type,text] of [['text','＋ 自定义文字'],['group:'+naming.groups[0].id,'＋ 引用映射组'],['number','＋ 数字序号'],['upper','＋ 字母序号']])addActions.append(button(text,()=>addPart(type)));addActions.append(button('套用示例',()=>{const example=defaultDnsLinkNaming().parts.map(p=>p.type==='label'?{type:'group',group_id:(naming.groups.find(g=>g.id==='region')||naming.groups[0]).id}:p);if(current()){example[0]={type:'group',group_id:current().group_id};current().parts=example;}else naming.parts=example;renderParts();commit();}));
  const clone=x=>JSON.parse(JSON.stringify(x));
  function uniqueName(base){let name=base.slice(0,44),i=2;while((naming.rule_groups||[]).some(r=>r.name===name))name=base.slice(0,44)+' '+i++;return name;}
  function nextLabel(gid){return dnsLinkLabels(naming.groups.find(g=>g.id===gid)).find(v=>!(naming.rule_groups||[]).some(r=>r.group_id===gid&&r.label===v))||'';}
  function groupParts(gid,base){const region=naming.groups.find(g=>g.id==='region'&&g.id!==gid);const p=clone(base).map(x=>x.type==='label'&&region?{type:'group',group_id:region.id}:x);if(p[0]?.type==='text'||p[0]?.type==='group')p[0]={type:'group',group_id:gid};else p.unshift({type:'group',group_id:gid});return p;}
  function drawGroup(){groupBox.replaceChildren();const rules=naming.rule_groups;
    if(!rules?.length){const choice=el('select');choice.setAttribute('aria-label','拆分依据映射组');for(const g of naming.groups){const o=el('option',g.name);o.value=g.id;choice.append(o);}choice.value=naming.groups.find(g=>g.id==='carrier')?.id||naming.groups[0].id;const line=el('div',undefined,'linkNamingControls');line.append(label('按映射组拆分',choice),button('创建命名分组',()=>{const g=naming.groups.find(g=>g.id===choice.value),labels=dnsLinkLabels(g);if(!labels.length)return showError('该映射组没有标签，请先设置映射');naming.rule_groups=labels.map(v=>({id:dnsLinkRuleId(),name:v,group_id:g.id,label:v,parts:groupParts(g.id,naming.parts)}));active=naming.rule_groups[0].id;drawGroup();renderParts();commit();},'primary'));groupBox.append(el('p','当前为单一规则。创建分组会复制现有组合，并将首项文字或映射改为所选映射组引用；旧版域名标签改为地区组（如存在）。各组独立编号。','muted'),line);return;}
    const tabs=el('div',undefined,'linkGroupTabs');for(const r of rules){const b=button(r.name,()=>{active=r.id;drawGroup();renderParts();commit();},'secondary linkGroupTab');b.setAttribute('aria-pressed',String(active===r.id));tabs.append(b);}tabs.append(button('＋ 添加分组',()=>{if(rules.length>=100)return showError('最多100个命名分组');const gid=current()?.group_id||naming.groups[0].id,v=nextLabel(gid),r={id:dnsLinkRuleId(),name:uniqueName(v||'新分组'),group_id:gid,label:v,parts:groupParts(gid,naming.parts)};rules.push(r);active=r.id;drawGroup();renderParts();commit();}));groupBox.append(tabs);
    const r=current();if(!r)return;const controls=el('div',undefined,'linkNamingFields'),name=el('input'),gid=el('select'),target=el('select');name.value=r.name;name.maxLength=50;name.setAttribute('aria-label','命名分组名称');name.addEventListener('input',()=>{r.name=name.value;tabs.querySelector('[aria-pressed=true]').textContent=r.name;commit();});for(const g of naming.groups){const o=el('option',g.name);o.value=g.id;gid.append(o);}gid.value=r.group_id;gid.setAttribute('aria-label','命名分组映射组');gid.addEventListener('change',()=>{r.group_id=gid.value;r.label=nextLabel(gid.value);drawGroup();commit();});const empty=el('option','请选择标签');empty.value='';target.append(empty);for(const v of dnsLinkLabels(naming.groups.find(g=>g.id===r.group_id))){const o=el('option',v);o.value=v;target.append(o);}target.value=r.label;target.setAttribute('aria-label','命名分组映射标签');target.addEventListener('change',()=>{r.label=target.value;commit();});controls.append(label('分组名称',name),label('映射组',gid),label('匹配标签',target));groupBox.append(controls);
    const actions=el('div',undefined,'actions');const move=d=>{const i=rules.indexOf(r),j=i+d;if(j<0||j>=rules.length)return;[rules[i],rules[j]]=[rules[j],rules[i]];drawGroup();commit();};const up=button('↑ 上移分组',()=>move(-1)),down=button('↓ 下移分组',()=>move(1));up.disabled=rules[0]===r;down.disabled=rules.at(-1)===r;actions.append(button('复制分组',()=>{if(rules.length>=100)return showError('最多100个命名分组');const copy=clone(r);copy.id=dnsLinkRuleId();copy.label=nextLabel(r.group_id);copy.name=uniqueName(copy.label||r.name+' 副本');rules.splice(rules.indexOf(r)+1,0,copy);active=copy.id;drawGroup();renderParts();commit();}),up,down,button('删除分组',async ()=>{if(rules.length===1)return showError('至少保留一个分组，或切换为单一规则');if(!(await uiConfirm('删除当前命名分组？',{"title":"删除命名分组","confirmText":"删除分组","tone":"danger"})))return;rules.splice(rules.indexOf(r),1);active=rules[0].id;drawGroup();renderParts();commit();},'danger'),button('使用单一规则',async ()=>{if(!(await uiConfirm('取消所有命名分组，恢复原单一规则？',{"title":"恢复单一命名规则","confirmText":"恢复规则","tone":"warning"})))return;delete naming.rule_groups;active=undefined;drawGroup();renderParts();commit();}));groupBox.append(actions,el('p','按分组顺序输出，每组独立编号。多组同时匹配时采用第一组；未匹配域名会提示，避免漏生成。','muted'));
  }
  rule.append(groupBox,parts,addActions);drawGroup();renderParts();return rule;
    }
    side.append(el('h3',isMapping?'标签预览':'名称实时预览'),live,el('div',isMapping?'每组独立匹配。未匹配的分组标签为空；旧版全局标签仍使用完整域名兜底。':'组合项从上到下拼接。需要分隔符时，将符号写入自定义内容。','linkModalTip muted'));
    layout.append(isMapping?mappingEditor():ruleEditor(),side);scroll.append(layout);drawLive();
    const apply=button('确定',()=>{try{validate();if(!panel.isConnected||profileSettings('cloudflare',id)!==settings)throw new Error('连接配置已变化，请重新打开设置');const current=normalizeDnsLinkNaming(settings.link_naming);if(isMapping){current.groups=naming.groups;const remaining=naming.groups.flatMap(g=>g.mappings);const ordered=[];for(const old of current.mappings){const i=remaining.findIndex(r=>r.keyword===old.keyword);if(i>=0)ordered.push(...remaining.splice(i,1));}current.mappings=ordered.concat(remaining);}else{current.parts=naming.parts;if(naming.rule_groups)current.rule_groups=naming.rule_groups;else delete current.rule_groups;}applyNaming(current);dialog.close();}catch(e){showError(e.message);}},'primary');
    const footerButtons=el('div',undefined,'actions');footerButtons.append(apply);foot.append(err,el('small','点击完成后才保存到当前账号；关闭不保存。','muted'),footerButtons);shell.append(header,scroll,foot);dialog.append(shell);showDialog(dialog);
  }
  function applyNaming(value){const hadOutput=!!output.value;naming=value;commit();refreshSummaries();if(hadOutput)status.textContent='命名配置已更新，请重新生成链接。';}
  function toolCard(title,summary,kind){const card=button('',()=>openEditor(kind),'secondary linkConfigCard'),text=el('span',undefined,'linkConfigText');text.append(el('strong',title),summary);card.setAttribute('aria-label','设置'+title);card.append(text,el('span','设置 ›','linkConfigAction'));return card;}
  tools.append(toolCard('域名关键词映射',mappingSummary,'mapping'),toolCard('命名规则',namingSummary,'rule'));refreshSummaries();
  const read=button('读取分组记录',async()=>{if(!hasConditions())throw new Error('请先勾选包含读取条件的 DNS 分组');if(busy)return;busy=true;read.disabled=true;sourceMode='dns';names=[];stamp='';output.value='';status.textContent='正在读取…';updatePreview();try{const params=request(),sig=dnsLinkRequestSignature(params);const r=await api('/api/dns/records',params);if(sig!==dnsLinkRequestSignature(request())||!panel.isConnected)throw new Error('分组设置已变化，请重新读取');if(r.errors?.length)throw new Error('部分域名读取失败，请重新读取');names=dnsGroupUnique((r.records||[]).map(x=>x.name),dnsGroupName);stamp=sig;status.textContent='已读取 '+names.length+' 个不同记录名称。';updatePreview();}catch(e){status.textContent=e.message;}finally{busy=false;read.disabled=false;}},'primary');
  function generateCurrent(){output.value='';if(!fresh())throw new Error('请先读取分组记录或粘贴 IP');output.value=sourceMode==='ip'?dnsLinkIpOutput(template.value,naming,names,ipRuleId,ipLabels):dnsLinkGroupedOutput(template.value,naming,names);status.textContent=(sourceMode==='ip'?'按 IP 拆分':'按 DNS 分组拆分')+' · 已生成 '+output.value.split('\n').length+' 条链接。';}
  const generate=button('生成链接',generateCurrent,'primary');
  const paste=button('按照 IP 拆分',()=>{
    if(busy)throw new Error('正在读取 DNS 记录，请稍后操作');
    const d=el('dialog',undefined,'recordDialog linkConfigDialog linkIpDialog'),shell=el('div',undefined,'linkModalShell'),header=el('header',undefined,'linkModalHeader'),heading=el('div'),scroll=el('div',undefined,'linkModalScroll'),layout=el('div',undefined,'linkModalLayout'),edit=section('粘贴 IP 列表','每行一个 IP，也支持空格、逗号、分号分隔。IPv4 / IPv6 自动校验并去重，保留首次出现顺序。'),aside=el('aside',undefined,'linkModalAside'),foot=el('div',undefined,'linkModalFooter'),err=el('p','','errorText'),input=el('textarea'),select=el('select'),labelsBox=el('div',undefined,'linkIpLabels'),counts=el('div',undefined,'linkIpCounts'),list=el('div',undefined,'linkModalLive');
    d.setAttribute('aria-label','按照 IP 拆分');heading.append(el('small','批量链接生成','muted'),el('h2','按照 IP 拆分'),el('p','直接输入地址，不需要读取 Cloudflare DNS 记录。','muted'));const x=button('×',()=>d.close(),'secondary linkModalClose');x.setAttribute('aria-label','关闭');header.append(heading,x);
    input.value=ipDraft;input.rows=8;input.spellcheck=false;input.placeholder='192.0.2.10\n198.51.100.20\n2001:db8::1';input.setAttribute('aria-label','IP 列表');
    for(const r of [...(naming.rule_groups||[]),{id:'',name:'单一规则'}]){const o=el('option',r.name);o.value=r.id;select.append(o);}select.value=sourceMode==='ip'&&[...select.options].some(o=>o.value===ipRuleId)?ipRuleId:naming.rule_groups?.[0]?.id||'';
    let selectedLabels={...ipLabels};function drawLabels(){labelsBox.replaceChildren();const r=(naming.rule_groups||[]).find(x=>x.id===select.value);for(const g of naming.groups){const options=dnsLinkLabels(g);if(!options.length)continue;const sel=el('select');sel.setAttribute('aria-label',g.name);const none=el('option','不指定');none.value='';sel.append(none);for(const v of options){const o=el('option',v);o.value=v;sel.append(o);}sel.value=r?.group_id===g.id?r.label:options.includes(selectedLabels[g.id])?selectedLabels[g.id]:'';sel.disabled=r?.group_id===g.id;sel.addEventListener('change',()=>{selectedLabels[g.id]=sel.value;drawPreview();});labelsBox.append(label(g.name,sel));}}
    function drawPreview(){counts.replaceChildren();list.replaceChildren();err.textContent='';let parsed;try{parsed=parsePastedLinkIps(input.value);}catch(e){err.textContent=e.message;apply.disabled=true;return;}for(const [t,n] of [['有效',parsed.valid.length],['重复',parsed.duplicates],['无效',parsed.invalid.length]]){const card=el('div',undefined,'linkIpCount');card.append(el('small',t,'muted'),el('strong',String(n)));counts.append(card);}if(parsed.invalid.length)err.textContent='请修正无效 IP：'+parsed.invalid.slice(0,5).join('、')+(parsed.invalid.length>5?' 等':'');apply.disabled=!parsed.valid.length||!!parsed.invalid.length;const rows=dnsLinkIpRows(naming,parsed.valid,select.value,selectedLabels);for(const row of rows.slice(0,30)){const item=el('div',undefined,'linkModalPreviewRow');item.append(el('small',String(row.index+1).padStart(2,'0')+'  '+row.domain,'muted'));try{item.append(el('strong',dnsLinkRowName(naming,row,getOriginal()||'原名称'),'linkModalName'));}catch(e){item.append(el('p',e.message,'errorText'));}list.append(item);}if(rows.length>30)list.append(el('small','仅预览前30条，确认后处理全部 '+rows.length+' 条。','muted'));}
    const apply=button('确认拆分',()=>{try{const parsed=parsePastedLinkIps(input.value);if(!parsed.valid.length||parsed.invalid.length)throw new Error('请填写有效 IP 并修正无效项');if(!panel.isConnected||profileSettings('cloudflare',id)!==settings)throw new Error('连接配置已变化，请重新打开');names=parsed.valid;sourceMode='ip';stamp='';ipRuleId=select.value;ipLabels={...selectedLabels};ipDraft=input.value;status.textContent='按 IP 拆分 · 已导入 '+names.length+' 个地址'+(parsed.duplicates?'（去重 '+parsed.duplicates+' 个）':'')+'。';updatePreview();d.close();if(template.value.trim()){try{generateCurrent();}catch(e){status.textContent=e.message+'；已保留 IP 列表，可修改后重新生成。';}}else status.textContent+=' 请填写原始链接模板后点击生成链接。';}catch(e){err.textContent=e.message;}},'primary');
    input.addEventListener('input',drawPreview);select.addEventListener('change',()=>{drawLabels();drawPreview();});edit.append(button('读取表格并筛选 IP',()=>openLinkTablePicker(input),'secondary'),input,label('命名分组',select),el('p','纯 IP 不含域名关键词；可为本批次指定映射标签，未指定的映射组留空。旧版域名标签、完整域名引用使用 IP 地址。','muted'),labelsBox);aside.append(el('h3','拆分预览'),counts,list);layout.append(edit,aside);scroll.append(layout);const bs=el('div',undefined,'actions');bs.append(apply);err.setAttribute('role','alert');foot.append(err,el('small','IP、原链接和输出仅在当前网页处理，不写入配置。','muted'),bs);shell.append(header,scroll,foot);d.append(shell);drawLabels();drawPreview();showDialog(d);
  });
  const copy=button('复制全部',async()=>{if(!fresh()||!output.value)throw new Error('请先生成链接');try{await navigator.clipboard.writeText(output.value);status.textContent='已复制';}catch{output.focus();output.select();status.textContent='请手动复制选中的内容';}});
  const download=button('下载 TXT',()=>{if(!fresh()||!output.value)throw new Error('请先生成链接');const url=URL.createObjectURL(new Blob([output.value+'\n'],{type:'text/plain;charset=utf-8'}));const a=el('a');a.href=url;a.download='dns-links.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
  const actions=el('div',undefined,'actions dnsLinkActionBar');actions.append(read,paste,generate,copy,download);body.append(label('原始链接模板',template),tools,actions,status,preview,label('生成结果（一行一条）',output),el('p','仅替换 @ 后地址（域名或 IP）和 # 后 URL 编码名称。SNI、Host、端口及其他参数不变。映射与规则点击确定后保存，IP 列表、链接模板和结果不会保存。','muted'));updatePreview();return panel;
}
$('logout')?.addEventListener('click',async()=>{try{await ensureSaved();await api('/api/logout',{});clearConsoleView();location.replace('/login');}catch(e){fail(e);}});

// V1.8.40: cross-account VPS IP groups (saved connections only).
function dnsIpGroupsDialog(onChanged){
  if(document.querySelector('dialog.ipGroupDialog[open]'))return;
  const dialog=el('dialog',undefined,'recordDialog ipGroupDialog'), shell=el('div',undefined,'ipgShell');
  const header=el('header',undefined,'ipgHeader'),title=el('div');title.append(el('h2','IP 批量管理'),el('p','跨账户、跨主域名绑定 VPS 的 DNS 记录，集中维护 IP、注释和代理状态。','muted'));
  const close=button('关闭 ×',()=>dialog.close(),'secondary');header.append(title,close);
  const layout=el('div',undefined,'ipgLayout'), sidebar=el('aside',undefined,'ipgSidebar'),main=el('section',undefined,'ipgMain');layout.append(sidebar,main);
  const status=el('div',undefined,'ipgStatus'), footer=el('footer',undefined,'ipgFooter');footer.append(status,el('small','管理 A / AAAA 记录 · 不删除 DNS · 使用已保存的账户','muted'));shell.append(header,layout,footer);dialog.append(shell);document.body.append(dialog);prepareDialog(dialog);
  let groups=[],accounts=[],group=null,rows=[],selected=new Set(),chosenAccounts=new Set(),busy=false,mode='new',searchIP='',searchedIP='';
  const call=(action,data={})=>api('/api/dns/ip-groups',{action,...data});
  const key=r=>[r.account,r.zone_id,r.id].join(':');
  const accountName=id=>accounts.find(a=>a.id===id)?.label||id;
  function message(text,error=false){status.textContent=text;status.classList.toggle('errorText',error);}
  function lock(value){busy=value;for(const n of dialog.querySelectorAll('button,input,select,textarea')){if(value){n.dataset.ipgWasDisabled=String(n.disabled);n.disabled=true;}else if(n.dataset.ipgWasDisabled!==undefined){n.disabled=n.dataset.ipgWasDisabled==='true';delete n.dataset.ipgWasDisabled;}}}
  async function work(fn){if(busy)return;lock(true);message('正在处理，请勿关闭窗口…');try{await fn();}catch(e){message(e.message,true);}finally{lock(false);}}
  function req(){return {group_id:group.id,revision:group.revision};}
  function setRows(data,keepSelection=false){group=data.group;rows=data.rows||[];selected=new Set(rows.filter(r=>!r.error&&(!keepSelection||selected.has(key(r)))).map(key));const i=groups.findIndex(g=>g.id===group.id);if(i>=0)groups[i]=group;else groups.push(group);mode='group';render();}
  function openGroup(g){return work(async()=>{const data=await call('refresh',{group_id:g.id});setRows(data);message('已读取 '+rows.length+' 条绑定记录'+(rows.some(r=>r.error)?'，部分记录无法读取。':'。'),rows.some(r=>r.error));});}
  function resetSearch(next='new'){mode=next;if(next==='new')group=null;rows=[];selected=new Set();chosenAccounts=new Set(accounts.map(a=>a.id));searchIP=next==='append'?(group?.source_ip||''):'';searchedIP='';render();message('选择账户，输入 IP，自动查询账户下所有主域名。');}
  function input(label,value='',placeholder=''){const w=el('label',undefined,'field'),i=el('input');i.value=value;i.placeholder=placeholder;w.append(el('span',label),i);return {w,i};}
  // Dedicated single-record editor and cross-account create-and-bind form.
  function recordEditor(r=null){
    if(busy)return;
    const creating=!r, originalGroup=group.id, d=el('dialog',undefined,'recordDialog ipgRecordDialog'), form=el('form',undefined,'ipgRecordForm');
    const head=el('header',undefined,'ipgRecordHead'), heading=el('div');heading.append(el('h2',creating?'添加新记录':'单独编辑 DNS 记录'),el('p',creating?'在任意已保存的 Cloudflare 账户下创建 A / AAAA 记录，并直接绑定到当前分组。':'仅修改当前这一条记录，不影响同组其他记录。','muted'));const closeBtn=button('×',()=>{if(!working)d.close();},'ipgRecordClose');closeBtn.setAttribute('aria-label','关闭');head.append(heading,closeBtn);
    const body=el('div',undefined,'ipgRecordBody'),grid=el('div',undefined,'ipgRecordGrid'),context=el('div',undefined,'ipgRecordContext');context.append(el('strong',group.name),el('small',creating?'当前分组 IP：'+group.source_ip:r.name+' · '+accountName(r.profile_id)+' · '+r.type,'muted'));body.append(context,grid);
    const error=el('p','','errorText ipgRecordError');error.hidden=true;error.setAttribute('role','alert');body.append(error);
    function showError(e){error.textContent=e.message||String(e);error.hidden=false;}
    function selectField(title,opts){const w=el('label',undefined,'field'),i=el('select');i.setAttribute('aria-label',title);for(const [v,t] of opts){const o=el('option',t);o.value=v;i.append(o);}w.append(el('span',title),i);return {w,i};}
    const ipField=input('记录值（IP）',r?.content||group.source_ip,'IPv4 或 IPv6'),comment=input('注释',r?.comment||'','可选，留空将清空注释');comment.i.maxLength=500;ipField.i.required=true;ipField.i.spellcheck=false;
    const kind=selectField('记录类型',[['A','A · IPv4'],['AAAA','AAAA · IPv6']]);kind.i.value=r?.type||(group.source_ip.includes(':')?'AAAA':'A');
    const proxyState={proxied:!!r?.proxied};const ttl=input('TTL（1 = 自动）','1');ttl.i.type='number';ttl.i.min='1';ttl.i.max='86400';ttl.i.required=true;
    const proxy=dnsProxySwitch(proxyState,()=>r?.proxiable===false,enabled=>{if(creating){if(enabled)ttl.i.value='1';ttl.i.disabled=enabled;}}),proxyWrap=el('div',undefined,'field');proxyWrap.append(el('span','代理状态'),proxy);
    let account,zone,name,zoneGeneration=0,loading=false,working=false,uncertain=false;
    const footer=el('footer',undefined,'ipgRecordFooter'),submit=el('button',creating?'创建并绑定':'保存修改','primary');submit.type='submit';footer.append(submit);
    function syncSubmit(){submit.disabled=working||uncertain||loading||(creating&&!zone.i.value);}
    async function loadZones(){const generation=++zoneGeneration;loading=true;error.hidden=true;zone.i.replaceChildren(el('option','正在读取主域名…'));zone.i.options[0].value='';zone.i.disabled=true;syncSubmit();try{const res=await call('zones',{profile_id:account.i.value});if(generation!==zoneGeneration||!d.open)return;zone.i.replaceChildren();const blank=el('option','请选择主域名');blank.value='';zone.i.append(blank);for(const z of (res.zones||[]).sort((a,b)=>nameCollator.compare(a.name,b.name))){const o=el('option',z.name);o.value=z.id;o.dataset.zone=z.name;zone.i.append(o);}if(zone.i.options.length===1)showError(new Error('此账户没有可访问的主域名'));zone.i.disabled=false;}catch(e){if(generation===zoneGeneration&&d.open){zone.i.replaceChildren();showError(e);}}finally{if(generation===zoneGeneration){loading=false;syncSubmit();}}}
    if(creating){account=selectField('Cloudflare 账户',accounts.map(a=>[a.id,a.label]));zone=selectField('主域名',[['','请选择主域名']]);name=input('记录名称','','例如 www、@、*.app 或完整域名');name.i.setAttribute('aria-label','记录名称');name.i.required=true;name.i.maxLength=253;name.i.spellcheck=false;name.w.classList.add('ipgRecordWide');const nameHint=el('small','支持 @ 根域名、通配记录和相对子域名。','muted');name.w.append(nameHint);grid.append(account.w,zone.w,name.w,kind.w,ttl.w);account.i.addEventListener('change',loadZones);zone.i.addEventListener('change',syncSubmit);}
    ipField.w.classList.add('ipgRecordWide');comment.w.classList.add('ipgRecordWide');grid.append(ipField.w,proxyWrap,comment.w);
    form.append(head,body,footer);d.append(form);prepareDialog(d);document.body.append(d);d.addEventListener('close',()=>d.remove(),{once:true});d.addEventListener('cancel',e=>{if(working)e.preventDefault();});
    function disable(value){working=value;closeBtn.disabled=value;for(const n of form.querySelectorAll('button,input,select')){if(value){n.dataset.ipgEditorDisabled=String(n.disabled);n.disabled=true;}else if(n.dataset.ipgEditorDisabled!==undefined){n.disabled=n.dataset.ipgEditorDisabled==='true';delete n.dataset.ipgEditorDisabled;}}syncSubmit();}
    form.addEventListener('submit',async e=>{e.preventDefault();if(working||loading||uncertain||group.id!==originalGroup)return;error.hidden=true;const value=ipField.i.value.trim();if(!value){showError(new Error('请输入记录值'));return;}let payload,details;
      if(creating){const domain=zone.i.selectedOptions[0]?.dataset.zone;const absolute=name.i.value.trim().endsWith('.');let fqdn=name.i.value.trim().replace(/\.$/,'');if(!domain||!fqdn){showError(new Error('请选择主域名并填写记录名称'));return;}if(fqdn==='@')fqdn=domain;else if(fqdn.toLowerCase()!==domain.toLowerCase()&&!fqdn.toLowerCase().endsWith('.'+domain.toLowerCase())){if(absolute){showError(new Error('完整域名不属于所选主域名'));return;}fqdn+='.'+domain;}payload={...req(),profile_id:account.i.value,zone_id:zone.i.value,zone:domain,name:fqdn,type:kind.i.value,content:value,ttl:proxyState.proxied?1:Number(ttl.i.value),proxied:proxyState.proxied,comment:comment.i.value,confirm:true};details=accountName(payload.profile_id)+' / '+fqdn+'\n'+payload.type+' · '+value+'\n代理状态：'+(payload.proxied?'已代理':'仅 DNS')+'\n注释：'+(payload.comment||'—');}
      else{payload={...req(),rows:[r],confirm:true};details=r.name+'\n记录值：'+r.content+' → '+value;if(value!==r.content)payload.new_ip=value;if(comment.i.value!==r.comment)payload.comment=comment.i.value;if(proxyState.proxied!==r.proxied)payload.proxied=proxyState.proxied;if(!('new_ip'in payload||'comment'in payload||'proxied'in payload)){showError(new Error('没有需要保存的修改'));return;}if('comment'in payload)details+='\n注释：'+(payload.comment||'（清空）');if('proxied'in payload)details+='\n代理状态：'+(payload.proxied?'已代理':'仅 DNS');}
      disable(true);try{if(!(await uiConfirm(details,{title:creating?'确认新增并绑定 DNS':'确认修改单条 DNS 记录',confirmText:creating?'创建并绑定':'保存修改',tone:'warning'})))return;const data=await call(creating?'add_record':'change',payload);if(!creating&&!data.results?.every(x=>x.ok)){setRows(data,true);onChanged?.();uncertain=true;showError(new Error('未能确认修改成功，请关闭窗口并刷新记录：'+(data.results||[]).filter(x=>!x.ok).map(x=>x.error).join('；')));return;}if(creating)selected.add(key(data.created));setRows(data,true);d.close();message(creating?'已创建 DNS 记录并绑定到当前分组。':'已保存并核实单条 DNS 记录。');onChanged?.();}catch(e){showError(e);if(creating&&/未确认|无法核实|保存失败/.test(e.message)){uncertain=true;onChanged?.();}}finally{disable(false);}});
    d.showModal();if(creating)loadZones();else ipField.i.focus();
  }
  const ipgTableSort=uiTableSortState('dns.ipg.records',['name','content','proxy','comment']);
  function table(){const wrap=el('div',undefined,'ipgTableWrap'),t=el('table',undefined,'ipgTable'),head=el('thead'),tr=el('tr'),all=el('input');all.type='checkbox';all.setAttribute('aria-label','选择全部记录');const th=el('th');th.append(all);tr.append(th);const columns=[['记录名称 / 账户','name'],['IP 地址','content'],['代理状态','proxy'],['注释','comment']];for(const [label,k] of columns)tr.append(uiSortHeader(label,k,ipgTableSort,redrawSorted));tr.append(el('th','操作'));head.append(tr);t.append(head);const body=el('tbody');t.append(body);wrap.append(t);const boxes=[];const count=el('span',undefined,'muted');const orderedRows=()=>uiSortedRows(rows,ipgTableSort,(r,k)=>k==='proxy'?(r.error?-1:Number(!!r.proxied)):k==='comment'?(r.error||r.comment):r[k]);function redrawSorted(){const nodes=new Map(boxes.map(([item,,node])=>[item,node]));for(const r of orderedRows()){const node=nodes.get(r);if(node)body.append(node);}for(const [i,[label,k]] of columns.entries())tr.children[i+1].replaceWith(uiSortHeader(label,k,ipgTableSort,redrawSorted));}
    function sync(){const available=rows.filter(r=>!r.error);all.checked=available.length>0&&available.every(r=>selected.has(key(r)));all.indeterminate=!all.checked&&available.some(r=>selected.has(key(r)));count.textContent=`已选 ${selected.size} / ${rows.length} 条`;for(const [r,b,row] of boxes){b.checked=selected.has(key(r));row.classList.toggle('selected',b.checked);}}
    all.addEventListener('change',()=>{selected=new Set(all.checked?rows.filter(r=>!r.error).map(key):[]);sync();});
    for(const r of orderedRows()){const row=el('tr'),cell=el('td'),b=el('input');b.type='checkbox';b.disabled=!!r.error;b.setAttribute('aria-label','选择 '+r.name);b.addEventListener('change',()=>{if(b.checked)selected.add(key(r));else selected.delete(key(r));sync();});cell.append(b);row.append(cell);boxes.push([r,b,row]);const name=el('td');name.append(el('strong',r.name),el('small',accountName(r.profile_id)+' · '+r.zone+' · '+r.type,'muted'));row.append(name,el('td',r.content||'—','ipgMono'));const proxy=el('td');if(!r.error)proxy.append(dnsCloud(r));else proxy.textContent='—';row.append(proxy,el('td',r.error||r.comment||'—',r.error?'errorText':'ipgComment'));const acts=el('td');if(mode==='group'){if(!r.error)acts.append(button('单独编辑',()=>recordEditor(r),'ipgLink'));acts.append(button('解绑',()=>work(async()=>{if(!(await uiConfirm('仅解除 '+r.name+' 的分组绑定，不删除 DNS，继续？',{"title":"解除 DNS 绑定","confirmText":"确认解绑","tone":"warning"}))){message('已取消');return;}const res=await call('unbind',{...req(),rows:[r]});setRows({group:res.group,rows:rows.filter(x=>key(x)!==key(r))});message('已解除绑定，DNS 未修改。');}),'ipgLink'));}else acts.textContent=r.type;row.append(acts);body.append(row);}sync();return {wrap,count};
  }
  let draggedId=null,groupFilter='';
  const nameCollator=new Intl.Collator('zh-CN',{numeric:true,sensitivity:'base'});
  async function reorder(order){if(busy||order.every((id,i)=>id===groups[i]?.id))return;return work(async()=>{const data=await call('reorder',{previous:groups.map(g=>g.id),order});groups=data.groups||[];renderSidebar();message('已保存分组顺序。');});}
  function moveGroup(id,to){if(groupFilter.trim())return;const order=groups.map(g=>g.id),from=order.indexOf(id);if(from<0||to<0||to>=order.length)return;order.splice(from,1);order.splice(to,0,id);reorder(order);}
  function renderSidebar(){
    const previousList=sidebar.querySelector('.ipgList'), previousScroll=previousList?.scrollTop||0;
    sidebar.replaceChildren();
    const controls=el('div',undefined,'ipgSideControls'),sideTitle=el('div',undefined,'ipgSideTitle'),badge=el('span',String(groups.length),'pill');sideTitle.append(el('b','我的 IP 分组'),badge);
    const add=button('＋ 新建 IP 分组',()=>resetSearch(),'secondary ipgNew');controls.append(sideTitle,add);
    const search=el('div',undefined,'ipgGroupSearch'),searchIcon=el('span','⌕','ipgSearchIcon'),filter=el('input');searchIcon.setAttribute('aria-hidden','true');filter.type='search';filter.placeholder='搜索分组名称 / IP';filter.setAttribute('aria-label','搜索 IP 分组');filter.autocomplete='off';filter.value=groupFilter;
    const clear=button('×',()=>{filter.value='';groupFilter='';renderList();filter.focus();},'ipgSearchClear');clear.setAttribute('aria-label','清除分组搜索');clear.title='清除搜索';search.append(searchIcon,filter,clear);controls.append(search);
    const sort=el('div',undefined,'ipgSort'),asc=button('名称 ↑',()=>reorder([...groups].sort((a,b)=>nameCollator.compare(a.name,b.name)).map(g=>g.id)),'ipgLink'),desc=button('名称 ↓',()=>reorder([...groups].sort((a,b)=>nameCollator.compare(b.name,a.name)).map(g=>g.id)),'ipgLink'),hint=el('small',undefined,'muted ipgSortHint');sort.append(asc,desc);controls.append(sort,hint);
    const list=el('div',undefined,'ipgList');sidebar.append(controls,list);
    function normalize(value){return String(value??'').normalize('NFKC').toLowerCase();}
    function renderList(){
      const words=normalize(groupFilter).trim().split(/\s+/).filter(Boolean),filtering=words.length>0;
      const visible=groups.filter(g=>words.every(w=>normalize(g.name+' '+g.source_ip).includes(w)));
      badge.textContent=filtering?`${visible.length}/${groups.length}`:String(groups.length);badge.title=`显示 ${visible.length} 个 / 共 ${groups.length} 个分组`;
      clear.hidden=!groupFilter;asc.disabled=desc.disabled=filtering||groups.length<2;hint.textContent=filtering?'清除搜索后可调整排序':'拖动排序 · 自动保存';
      list.replaceChildren();
      for(const g of visible){const index=groups.findIndex(x=>x.id===g.id),row=el('div',undefined,'ipgGroupRow'+(group?.id===g.id?' active':'')),handle=el('span','⠿','ipgDrag'),item=button('',()=>openGroup(g),'ipgGroup');handle.draggable=!filtering;handle.title=filtering?'清除搜索后可拖动排序':'拖动排序';handle.setAttribute('aria-label','拖动 '+g.name);handle.classList.toggle('inactive',filtering);item.title=g.name+' · '+g.source_ip+' · '+g.count+' 条记录';item.setAttribute('aria-current',group?.id===g.id?'true':'false');item.append(el('strong',g.name),el('small',g.source_ip+' · '+g.count+' 条记录','muted'));row.append(handle,item);
        const arrows=el('div',undefined,'ipgArrows'),up=button('↑',()=>moveGroup(g.id,index-1),'ipgLink'),down=button('↓',()=>moveGroup(g.id,index+1),'ipgLink');up.disabled=filtering||index===0;down.disabled=filtering||index===groups.length-1;up.setAttribute('aria-label','上移 '+g.name);down.setAttribute('aria-label','下移 '+g.name);arrows.append(up,down);row.append(arrows);
        handle.addEventListener('dragstart',e=>{if(busy||filtering){e.preventDefault();return;}draggedId=g.id;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',g.id);row.classList.add('dragging');});handle.addEventListener('dragend',()=>{draggedId=null;row.classList.remove('dragging');list.querySelectorAll('.dropTarget').forEach(x=>x.classList.remove('dropTarget'));});row.addEventListener('dragover',e=>{if(!busy&&!filtering&&draggedId&&draggedId!==g.id){e.preventDefault();e.dataTransfer.dropEffect='move';row.classList.add('dropTarget');}});row.addEventListener('dragleave',e=>{if(!row.contains(e.relatedTarget))row.classList.remove('dropTarget');});row.addEventListener('drop',e=>{e.preventDefault();row.classList.remove('dropTarget');if(!filtering&&draggedId)moveGroup(draggedId,index);draggedId=null;});list.append(row);
      }
      if(!visible.length)list.append(el('p',groups.length?'未找到匹配分组，请尝试其他名称或 IP。':'还没有分组。查询并绑定后即可统一管理。','muted ipgEmpty'));
    }
    filter.addEventListener('input',()=>{groupFilter=filter.value;renderList();list.scrollTop=0;});filter.addEventListener('keydown',e=>{if(e.key==='Escape'&&filter.value){e.preventDefault();e.stopPropagation();filter.value='';groupFilter='';renderList();}});
    renderList();list.scrollTop=previousScroll;
  }
  function render(){renderSidebar();main.replaceChildren();
    if(mode!=='group'){const heading=el('div',undefined,'ipgSectionHead');heading.append(el('div',mode==='append'?'添加绑定记录':'新建 IP 分组','ipgTitle'));if(mode==='append')heading.append(button('返回分组',()=>openGroup(group),'secondary'));main.append(heading,el('p','① 输入 IP 并选择账户　② 自动查询全部主域名　③ 确认绑定并保存','muted'));
      const search=input('当前 VPS IP',searchIP,'例如 192.0.2.10');search.i.addEventListener('input',()=>{searchIP=search.i.value;searchedIP='';});const scopeBox=el('div',undefined,'ipgScopeBox'),accHead=el('div',undefined,'ipgAccountHead'),accList=el('div',undefined,'ipgAccounts');const count=el('small',undefined,'muted');const all=el('input');all.type='checkbox';all.setAttribute('aria-label','全选 Cloudflare 账户');const allLabel=el('label',undefined,'ipgAccountAll');allLabel.append(all,el('span','全选'));accHead.append(el('b','Cloudflare 账户'),count,allLabel);const boxes=[];
      function syncAccounts(){count.textContent=`已选 ${chosenAccounts.size} / ${accounts.length}`;all.checked=accounts.length>0&&chosenAccounts.size===accounts.length;all.indeterminate=chosenAccounts.size>0&&!all.checked;for(const [id,b,l] of boxes){b.checked=chosenAccounts.has(id);l.classList.toggle('active',b.checked);}}
      for(const acc of accounts){const l=el('label',undefined,'ipgAccount'),b=el('input');b.type='checkbox';b.setAttribute('aria-label','账户 '+acc.label);b.addEventListener('change',()=>{if(b.checked)chosenAccounts.add(acc.id);else chosenAccounts.delete(acc.id);searchedIP='';syncAccounts();});l.append(b,el('span',acc.label));accList.append(l);boxes.push([acc.id,b,l]);}all.addEventListener('change',()=>{chosenAccounts=new Set(all.checked?accounts.map(a=>a.id):[]);searchedIP='';syncAccounts();});syncAccounts();scopeBox.append(search.w,accHead,accList,el('small','无需选择主域名，将扫描已选账户下令牌可访问的全部域名。','muted'));main.append(scopeBox);
      const query=button('查询绑定此 IP 的记录',()=>work(async()=>{if(!chosenAccounts.size)throw new Error('请选择至少一个 Cloudflare 账户');searchedIP='';const data=await call('search',{ip:searchIP,profile_ids:[...chosenAccounts]});rows=data.rows||[];selected=new Set(rows.map(key));searchedIP=data.errors?.length?'':searchIP.trim();render();const errors=data.errors||[];message('已查询 '+data.zone_count+' 个主域名 · 可绑定 '+rows.length+' 条'+(data.skipped?' · 已绑定 '+data.skipped+' 条（已跳过）':'')+(errors.length?'；部分读取失败，暂不可绑定：'+errors.map(x=>accountName(x.profile_id)+' / '+x.zone+' '+x.error).join('；'):'。'),!!errors.length);}), 'primary');main.append(query);
      if(rows.length){const t=table(),bar=el('div',undefined,'ipgResultHead');bar.append(el('b','查询结果'),t.count);const bind=el('div',undefined,'ipgBind'),name=input('分组名称','','例如 韩国 VPS · 主节点');if(mode==='new')bind.append(name.w);bind.append(button(mode==='new'?'绑定并创建分组':'追加到当前分组',()=>work(async()=>{if(!searchedIP||searchedIP!==searchIP.trim())throw new Error('查询条件已改变或读取不完整，请重新查询');const payload={ip:searchedIP,rows:rows.filter(r=>selected.has(key(r)))};const data=await call(mode==='new'?'create':'append',mode==='new'?{...payload,name:name.i.value}:{...payload,...req()});setRows(data);message('已保存分组绑定，DNS 未修改。');}),'primary'));main.append(bind,bar,t.wrap);}return;}
    const h=el('div',undefined,'ipgSectionHead'),name=el('div');name.append(el('div',group.name,'ipgTitle'),el('p','绑定 '+group.count+' 条 · 初始或最近统一 IP：'+group.source_ip,'muted'));const actions=el('div',undefined,'actions ipgGroupActions');actions.append(button('刷新记录',()=>openGroup(group),'secondary'),button('＋ 添加绑定',()=>resetSearch('append'),'secondary'),button('＋ 添加新记录',()=>recordEditor(),'primary'),button('重命名',()=>work(async()=>{const n=(await uiPrompt('分组名称',group.name, {title:"重命名 IP 分组",confirmText:"保存名称",maxLength:100}));if(n===null){message('已取消');return;}const res=await call('rename',{...req(),name:n});setRows({group:res.group,rows});message('分组名称已更新。');}),'secondary'),button('删除分组',()=>work(async()=>{if(!(await uiConfirm('删除「'+group.name+'」？仅清除本地绑定，不删除真实 DNS 记录。',{"title":"删除 IP 分组","confirmText":"删除分组","tone":"danger"}))){message('已取消');return;}await call('delete',req());groups=groups.filter(g=>g.id!==group.id);resetSearch();message('已删除分组，DNS 未修改。');}),'danger'));h.append(name,actions);main.append(h);
    const actual=[...new Set(rows.filter(r=>!r.error).map(r=>r.content))];const badges=el('div',undefined,'ipgBadges');badges.append(el('span',actual.length===1?'当前 IP：'+actual[0]:actual.length?'当前存在 '+actual.length+' 个不同 IP':'当前无可读记录','pill'),el('span',new Set(rows.map(r=>r.profile_id)).size+' 个账户 · '+new Set(rows.map(r=>r.zone_id)).size+' 个主域名','muted'));main.append(badges);
    const box=el('div',undefined,'ipgChangeBox'),ipField=input('目标 IP','','留空不修改'),commentField=input('目标注释','','留空不修改'),proxy=el('select'),proxyField=el('label',undefined,'field');ipField.i.dataset.ipgNewIp='1';commentField.i.dataset.ipgComment='1';proxy.dataset.ipgProxy='1';proxy.setAttribute('aria-label','目标代理状态');for(const [v,t] of [['','不修改'],['true','已代理'],['false','仅 DNS']]){const o=el('option',t);o.value=v;proxy.append(o);}proxyField.append(el('span','代理状态'),proxy);const clear=button('清空注释',()=>{const enabled=clear.getAttribute('aria-pressed')!=='true';clear.setAttribute('aria-pressed',String(enabled));commentField.i.disabled=enabled;if(enabled)commentField.i.value='';commentField.i.placeholder=enabled?'将清空所选记录注释':'留空不修改';},'ipgLink ipgClear');clear.dataset.ipgClear='1';clear.setAttribute('aria-pressed','false');const commentWrap=el('div',undefined,'ipgCommentField');commentWrap.append(commentField.w,clear);const apply=button('应用选中记录',()=>work(async()=>{const target=rows.filter(r=>selected.has(key(r))&&!r.error);if(!target.length)throw new Error('请选择需要修改的记录');const payload={...req(),rows:target,confirm:true};const details=[];if(ipField.i.value.trim()){payload.new_ip=ipField.i.value.trim();details.push('新 IP：'+payload.new_ip);}if(clear.getAttribute('aria-pressed')==='true'||commentField.i.value.trim()){payload.comment=clear.getAttribute('aria-pressed')==='true'?'':commentField.i.value;details.push('新注释：'+(payload.comment||'（清空）'));}if(proxy.value!==''){payload.proxied=proxy.value==='true';details.push('代理状态：'+(payload.proxied?'已代理（TTL 自动）':'仅 DNS'));}if(!details.length)throw new Error('请输入目标 IP、注释或选择代理状态');if(!(await uiConfirm(`确认修改 ${target.length} 条 DNS 记录？\n${details.join('\n')}\n未填写字段保持不变。`,{"title":"批量修改 DNS 记录","confirmText":"应用修改","tone":"warning"}))){message('已取消');return;}const data=await call('change',payload);setRows(data,true);const failures=data.results.filter(r=>!r.ok);message('已核实成功 '+(data.results.length-failures.length)+' / '+data.results.length+' 条'+(failures.length?'；未确认或失败：'+failures.map(r=>r.name+'（'+r.zone+'）：'+r.error).join('；'):'。'),!!failures.length);onChanged?.();}),'primary');box.append(ipField.w,commentWrap,proxyField,apply);main.append(box);const t=table(),bar=el('div',undefined,'ipgResultHead');bar.append(el('b','已绑定 DNS 记录'),t.count);main.append(bar,t.wrap);if(!rows.length)main.append(el('p','当前分组暂无记录，点击添加绑定。','muted'));
  }
  dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();work(async()=>{const data=await call('list');groups=data.groups||[];accounts=data.profiles||[];chosenAccounts=new Set(accounts.map(a=>a.id));if(groups.length){const d=await call('refresh',{group_id:groups[0].id});setRows(d);}else render();message('已加载 IP 分组。');});
}

// External editors: independent opt-in settings and per-file scoped sessions.
const extOfficeEditable=p=>/\.(docx|xlsx|pptx|odt|ods|odp|pdf|csv)$/i.test(p);
const extLegacyOffice=p=>/\.(doc|docm|dot|dotx|dotm|ott|rtf|fodt|sxw|stw|wps|wpt|xls|xlsm|xlsb|xlt|xltx|xltm|ots|fods|sxc|tsv|et|ett|ppt|pptm|pot|potx|potm|pps|ppsx|ppsm|otp|fodp|sxi|dps|dpt)$/i.test(p);
const extOffice=p=>extOfficeEditable(p)||extLegacyOffice(p);
const extOfficeBasic=p=>/\.(docx|pptx|xlsx|xls|xlsm)$/i.test(p);
const extText=p=>/\.(txt|md|csv|json|jsom|ya?ml|sh|js|ts|jsx|tsx|py|html?|css|sql|xml|ini|toml|conf|log|java|cs|cpp|c|h|go|rs|kt|ps1|bat|env|dockerfile|properties|cfg|hxx|hpp|vue|svelte)$/i.test(p)||/^(dockerfile|makefile|\.env|\.gitignore|\.dockerignore)$/i.test(p.split('/').pop());
const extPlain=p=>/\.(txt|log|csv)$/i.test(p);
const extPreview=p=>/\.(pdf|png|jpe?g|gif|webp|bmp|ico|avif)$/i.test(p);
const editorsCall=(action,extra={},signal)=>api('/api/editors',{action,...extra},signal);

function nativeWpsAvailable(){return window.ipSyncNativeWps===true&&typeof window.chrome?.webview?.postMessage==='function';}
async function fmOpenNativeWps(item,scope){
 const webview=window.chrome.webview,requestId=Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
 let token=null,posted=false;
 try{
  const r=await editorsCall('start',{kind:'wps',...scope,path:item.path,...(scope.service==='netdisk'?{item_id:item.id}:{})});token=r.session;
  const reply=await new Promise((resolve,reject)=>{
   function done(){clearTimeout(timer);webview.removeEventListener('message',receive);}
   function receive(e){if(e.data?.type!=='ipsync-wps-open-result'||e.data.requestId!==requestId)return;done();resolve(e.data);}
   const timer=setTimeout(()=>{done();reject(Error('未收到 WPS 启动结果，请检查系统托盘中的本地 WPS 文档。'));},210000);
   webview.addEventListener('message',receive);
   try{webview.postMessage({type:'ipsync-wps-open',requestId,session:token});posted=true;}catch(e){done();reject(e);}
  });
  if(!reply.ok){token=null;throw Error(reply.message||'本地 WPS 无法打开');}
  notice(reply.message||'已用本地 WPS 打开');
 }catch(e){if(token&&!posted)try{await editorsCall('close',{session:token});}catch(_){}throw e;}
}


// Non-modal, multi-document workspace shared by file manager and SSH terminal.
let fmDocumentWorkspace=null;
function fmDocumentKey(item,scope,kind){return JSON.stringify([scope.service,scope.profile_id,scope.owner,scope.repo,scope.branch,item.path,item.id||'',kind]);}
function fmDocumentShell(){
 if(fmDocumentWorkspace?.d.open)return fmDocumentWorkspace;
 const d=el('dialog',undefined,'externalEditorDialog fileTabWorkspace'),header=el('header',undefined,'fileTabWindowHeader'),title=el('h2','文件工作区','fileTabWindowTitle'),pathLabel=el('span','','fileTabWindowPath'),tabs=el('div',undefined,'fileTabStrip'),area=el('div',undefined,'fileTabArea'),dock=button('文件工作区',()=>reveal(),'fileTabDock'),entries=new Map();
 d.setAttribute('aria-label','文件工作区');tabs.setAttribute('role','tablist');dock.hidden=true;let active=null,closing=false;
 const minimize=button('',()=>{d.hidden=true;dock.hidden=false;},'dialogWindowMax fileTabMinimize'),close=button('关闭窗口',()=>void closeAll(),'dialogClose');minimize.title='最小化';minimize.setAttribute('aria-label','最小化');dialogWindowIcon(minimize,'minimize');pathLabel.setAttribute('aria-live','polite');header.append(title,close);d.append(header,tabs,area);document.body.append(d,dock);
 function reveal(){d.hidden=false;dock.hidden=true;if(active)activate(active);}
 function activate(entry){if(!entries.has(entry.key))return;active=entry;for(const x of entries.values()){const selected=x===entry;x.panel.hidden=!selected;x.tab.classList.toggle('active',selected);x.select.setAttribute('aria-selected',String(selected));x.select.tabIndex=selected?0:-1;}dock.textContent='文件工作区 · '+entries.size;pathLabel.textContent=entry.item.path||entry.item.name;pathLabel.title=pathLabel.textContent;requestAnimationFrame(()=>{try{entry.frame?.contentWindow?.dispatchEvent(new Event('resize'));}catch(_){} });}
 function remove(entry){if(!entries.delete(entry.key))return;entry.tab.remove();entry.panel.remove();if(active===entry)active=null;if(entries.size){activate(active||[...entries.values()].at(-1));}else{d.close();}}
 function state(entry){try{return entry.state?.()||entry.frame?.contentWindow?.ipSyncEmbeddedFile?.state()||{};}catch(_){return {};}}
 async function dispose(entry){if(entry.dispose)return entry.dispose();let embedded=null;try{embedded=entry.frame?.contentWindow?.ipSyncEmbeddedFile;}catch(_){}if(embedded)return embedded.dispose();if(entry.session){await editorsCall('close',{session:entry.session});entry.session=null;}return true;}
 async function closeEntry(entry,confirmed=false){if(entry.closing||!entries.has(entry.key))return false;const s=state(entry);if(s.saving){notice('文件正在保存，请稍后关闭。',true);return false;}entry.closing=true;try{if(s.dirty&&!confirmed&&!await uiConfirm('放弃「'+entry.item.name+'」未保存的修改？',{title:'关闭文件',confirmText:'放弃修改',tone:'warning'}))return false;if(!await dispose(entry))return false;remove(entry);return true;}catch(e){notice('关闭文件失败：'+e.message,true);return false;}finally{entry.closing=false;}}
 async function closeAll(){if(closing)return;closing=true;try{const all=[...entries.values()];if(all.some(x=>state(x).saving)){notice('仍有文件正在保存，请稍后关闭。',true);return;}if(all.some(x=>state(x).dirty)&&!await uiConfirm('关闭工作区并放弃所有未保存的文件修改？',{title:'关闭文件工作区',confirmText:'放弃修改',tone:'warning'}))return;for(const x of all)if(!await closeEntry(x,true))break;}finally{closing=false;}}
 function receive(e){if(e.origin!==location.origin||e.data?.type!=='ipsync-file-tab-close')return;const entry=[...entries.values()].find(x=>x.frame?.contentWindow===e.source);if(entry)void closeEntry(entry);}
 const before=e=>{if([...entries.values()].some(x=>{const s=state(x);return s.dirty||s.saving;})){e.preventDefault();e.returnValue='';}};
 d.addEventListener('cancel',e=>{e.preventDefault();void closeAll();});d.addEventListener('close',()=>{window.removeEventListener('beforeunload',before);window.removeEventListener('message',receive);dock.remove();d.remove();if(fmDocumentWorkspace?.d===d)fmDocumentWorkspace=null;},{once:true});
 window.addEventListener('beforeunload',before);window.addEventListener('message',receive);
 enhanceDialogWindow(d);
 const chrome=d.querySelector(':scope > .dialogWindowBar'),caption=chrome.querySelector('.dialogWindowCaption');
 caption.removeAttribute('aria-hidden');caption.replaceChildren(title,pathLabel);
 chrome.querySelector('.dialogWindowFit').replaceWith(minimize);header.remove();
 d.show();d.uiBindLayout?.();d.uiNormalizeButtons?.();d.uiRestoreLayout?.();
 fmDocumentWorkspace={d,entries,area,tabs,reveal,activate,remove,closeEntry};
 return fmDocumentWorkspace;
}
function fmDocumentTab(item,scope,kind){
 const work=fmDocumentShell(),key=fmDocumentKey(item,scope,kind);const existing=work.entries.get(key);if(existing){work.reveal();work.activate(existing);return null;}
 if(work.entries.size>=12){notice('最多同时打开 12 个文件，请关闭不需要的标签。',true);return null;}
 const panel=el('section',undefined,'fileTabPane'),tab=el('div',undefined,'fileTab'),select=button('',()=>work.activate(entry),'fileTabSelect'),name=el('span',item.name),x=button('×',()=>void work.closeEntry(entry),'fileTabClose'),entry={key,item,kind,panel,tab,select};
 select.append(fileIcon(false),name);select.title=item.path;select.setAttribute('role','tab');x.title='关闭 '+item.name;x.setAttribute('aria-label',x.title);tab.append(select,x);work.tabs.append(tab);work.area.append(panel);work.entries.set(key,entry);work.reveal();work.activate(entry);
 return {entry,panel,work,remove:()=>work.remove(entry),close:()=>work.closeEntry(entry),alive:()=>work.entries.has(key)};
}
async function fmEmbeddedDocument(item,scope,kind,fallback=null){
 const tab=fmDocumentTab(item,scope,kind);if(!tab)return;
 const {entry,panel}=tab;const request={...scope,path:item.path,...(scope.service==='netdisk'?{item_id:item.id}:{})};
 const pending=el('div','正在打开文件…','fileTabPlaceholder');panel.append(pending);
 try{let hash;if(kind==='preview')hash=encodeURIComponent(JSON.stringify(request));else{const r=await editorsCall('start',{kind,...request});entry.session=r.session;if(!tab.alive()){await editorsCall('close',{session:r.session});return;}hash=r.session;}
  if(!tab.alive())return;const frame=el('iframe',undefined,'fileTabFrame');frame.title=item.name;frame.setAttribute('sandbox','allow-scripts allow-same-origin allow-downloads');frame.src='/editor/'+kind+'?embedded=1#'+hash;entry.frame=frame;panel.replaceChildren(frame);
  if(fallback){setTimeout(async()=>{if(!tab.alive())return;let ready=false;try{ready=!!frame.contentWindow.ipSyncEmbeddedFile;}catch(_){}if(!ready){if(await tab.close())await fallback();}},3500);}
 }catch(e){if(tab.alive()){if(fallback){if(await tab.close())await fallback();}else{pending.textContent='打开失败：'+e.message;pending.classList.add('errorText');}}}
}

// Shared group manager. Creating a group is independent of selection.
function groupManager(title,model){const {d,body,footer}=editorModal(title,'',false,'groupManagerDialog');let busy=false,editing=null;const toolbar=el('div',undefined,'groupManagerToolbar'),table=el('div',undefined,'groupManagerList'),form=el('div',undefined,'groupManagerForm'),name=el('input'),label=el('label',undefined,'field'),message=el('p','','errorText');name.placeholder='请输入分组名称';name.maxLength=64;label.append(el('span','分组名称'),name);const formActions=el('div',undefined,'actions'),save=button('保存',submit,'primary'),cancel=button('取消',()=>{form.hidden=true;});formActions.append(cancel,save);form.append(label,formActions,message);form.hidden=true;body.append(toolbar,form,table);const create=button('＋ 创建分组',()=>openForm(null),'primary');toolbar.append(create);if(model.assign&&model.selected?.()){const move=button('移动已选项目',async()=>{const {d:pick,body:pb,footer:pf}=editorModal('移动到分组','');const sel=el('select');for(const g of ['',...model.groups()]){const o=el('option',g||'默认');o.value=g;sel.append(o);}pb.append(sel);pf.append(button('确定',async()=>{await model.assign(sel.value);pick.close();render();},'primary'));},'secondary');toolbar.append(move);}footer.append(button('关闭',()=>d.close()));function openForm(group){editing=group;name.value=group||'';message.textContent='';form.hidden=false;name.focus();}async function submit(){if(busy)return;const value=name.value.trim();if(!value||value.length>64||/^[Dd]efault$/.test(value)||value==='默认'){message.textContent='请输入有效的分组名称（默认分组保留）';return;}if(value!==editing&&model.groups().includes(value)){message.textContent='分组已存在';return;}busy=true;save.disabled=true;try{await model.change(editing===null?'create':'rename',value,editing);form.hidden=true;render();}catch(e){message.textContent=e.message;}finally{busy=false;save.disabled=false;}}name.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();submit();}});function render(){table.replaceChildren();const header=el('div',undefined,'groupManagerRow groupManagerHead');header.append(el('span','名称'),el('span','数量'),el('span','操作'));table.append(header);for(const g of ['',...model.groups()]){const row=el('div',undefined,'groupManagerRow'),title=el('div',undefined,'groupManagerName');title.append(el('strong',g||'默认'));if(!g)title.append(el('span','默认','groupDefaultBadge'));const acts=el('div',undefined,'actions');const edit=button('编辑',()=>openForm(g)),del=button('删除',async()=>{if(busy)return;if(!await uiConfirm('删除分组「'+g+'」？其中项目将移至默认分组，不会删除项目。',{title:'删除分组',confirmText:'删除',tone:'danger'}))return;busy=true;try{await model.change('delete',g,null);render();}finally{busy=false;}},'danger');edit.disabled=del.disabled=!g;acts.append(edit,del);row.append(title,el('span',String(model.count(g)),'muted'),acts);table.append(row);}}render();return d;}
function editorModal(title,subtitle,keepOnMinimize=false,extraClass=''){const d=el('dialog',undefined,'externalEditorDialog');const classes=String(extraClass||'').trim().split(/\s+/).filter(Boolean);if(classes.length)d.classList.add(...classes);d.dataset.dialogKind=extraClass.includes('unifiedTwoWayDialog')?'unifiedTwoWay.v2.'+uiLayoutHash(title):extraClass.includes('outputLayoutV122')?'outputComposition.v2':extraClass==='sharedFilePicker'?'sharedFilePicker.v2':extraClass==='fmLocalMoveDialog'?'fileMovePicker.v2':'editor.'+uiLayoutHash(title);const head=el('header',undefined,'externalEditorHead'),h=el('div');h.append(el('h2',title),el('p',subtitle,'muted'));head.append(h,button('×',()=>d.close(),'secondary'));const body=el('div',undefined,'externalEditorBody'),footer=el('footer',undefined,'externalEditorFoot');d.append(head,body,footer);d.addEventListener('close',()=>{if(!keepOnMinimize||(d.dataset.mediaMinimized!=='true'&&d.dataset.windowMinimized!=='true'))d.remove();});document.body.append(d);d.showModal();if(activeView==='filesView')fmRegisterDockDialog(d,title,extraClass,subtitle);return {d,body,footer};}
function editorField(label,type,value=''){const w=el('label',undefined,'field'),i=el('input');i.type=type;i.value=value;i.autocomplete='off';w.append(el('span',label),i);if(type==='password')serverSecret(i,'请输入'+label);return {w,i};}
let accountDialogOpen=false;
async function manageCurrentAccount(){
 if(accountDialogOpen)return;
 accountDialogOpen=true;
 try{
  const account=await api('/api/account');
  await ensureSaved();
  const {d,body,footer}=editorModal('查看账号密码','管理当前连接后端的登录账号及密码',false,'accountManageDialog');
  d.dataset.noHelp='true';
  const make=(name,type,value='')=>{const w=el('label',undefined,'field'),i=el('input');i.type=type;i.value=value;i.autocomplete=type==='password'?'new-password':'off';w.append(el('span',name),i);return {w,i};};
  const info=el('section',undefined,'accountBackendCard');info.append(el('small','当前后端','muted'),el('strong',location.origin),el('p','当前登录账号：'+account.username,'muted'));
  const current=make('当前密码','password'),user=make('新登录账号','text',account.username),pwd=make('新登录密码','password'),confirm=make('确认新密码','password');
  current.i.autocomplete='current-password';user.i.maxLength=128;pwd.i.maxLength=confirm.i.maxLength=512;pwd.i.placeholder='至少12个字符';
  const verify=button('验证并显示',async()=>{if(!current.i.value)throw Error('请输入当前密码');const captured=current.i.value;verify.disabled=true;try{await api('/api/account',{action:'verify',current_password:captured});if(d.open&&current.i.value===captured){current.i.type='text';verified=true;copyPassword.disabled=false;verify.textContent='隐藏密码';status.textContent='当前密码验证成功。';}}finally{verify.disabled=false;}},'secondary');
  let verified=false;verify.addEventListener('click',e=>{if(verified){e.stopImmediatePropagation();current.i.type='password';verified=false;copyPassword.disabled=true;verify.textContent='验证并显示';}},true);
  current.i.oninput=()=>{current.i.type='password';verified=false;copyPassword.disabled=true;verify.textContent='验证并显示';};
  const copyPassword=button('复制密码',()=>{if(verified)return copy(current.i.value);},'secondary');copyPassword.disabled=true;
  const currentRow=el('div',undefined,'accountVerifyRow'),verifyActions=el('div',undefined,'actions');verifyActions.append(verify,copyPassword);currentRow.append(current.w,verifyActions);
  const status=el('p','密码不会从服务器以明文返回。输入当前密码验证后可显示；修改后需要重新登录。','muted accountStatus');status.setAttribute('role','status');
  const update=el('section',undefined,'accountChangeCard');update.append(el('h3','修改账号密码'),user.w,pwd.w,confirm.w,el('small','仅修改账号时，新密码及确认密码均可留空；修改密码时至少12个字符。','muted'));
  body.append(info,currentRow,status,update);
  if(location.protocol!=='https:'&&!['127.0.0.1','localhost','[::1]'].includes(location.hostname))body.prepend(el('p','当前后端未使用 HTTPS。请确认连接处于可信网络，建议使用 HTTPS 后再管理密码。','accountWarning'));
  const save=button('保存账号密码',async()=>{
   if(!current.i.value||!user.i.value.trim()||(pwd.i.value!==''&&pwd.i.value.length<12)||pwd.i.value!==confirm.i.value){status.textContent='请填写当前密码及有效账号；如修改密码，请输入两次一致的新密码。';return;}
   if(!await uiConfirm('修改后当前后端所有登录会话将失效，需要使用新账号密码重新登录。',{title:'确认修改账号密码',confirmText:'保存并重新登录',tone:'warning'})||!d.open)return;
   save.disabled=true;verify.disabled=true;
   try{await api('/api/account',{action:'change',current_password:current.i.value,username:user.i.value.trim(),password:pwd.i.value,confirmation:confirm.i.value});current.i.value=pwd.i.value=confirm.i.value='';d.close();clearConsoleView();location.replace('/login');}
   catch(e){status.textContent=e.message;save.disabled=false;verify.disabled=false;}
  },'primary');
  footer.append(button('关闭',()=>d.close()),save);
  d.addEventListener('close',()=>{current.i.value=pwd.i.value=confirm.i.value='';accountDialogOpen=false;},{once:true});
  current.i.focus();
 }catch(e){accountDialogOpen=false;throw e;}
}
window.ipSyncManageAccount=()=>{manageCurrentAccount().catch(fail);return true;};
let editorPageLoading=false,editorPageReady=false;
async function editorSettings(){
    if(editorPageReady||editorPageLoading)return;
    editorPageLoading=true;
    let s;try{s=await editorsCall('settings');}finally{editorPageLoading=false;}
    if(editorPageReady)return;
    const mount=$('editorTool'),body=el('div',undefined,'editorPageGrid editorSettingsStudio');
    mount.replaceChildren(body);editorPageReady=true;
    function card(title,subtitle,kind){const node=el('section',undefined,'externalEditorCard editorStudioCard '+kind),head=el('header',undefined,'editorStudioHead'),heading=el('div',undefined,'editorStudioHeading');heading.append(el('h3',title),el('span',subtitle,'muted'));head.append(heading);node.append(head);return {node,head};}
    const officeCard=card(nativeWpsAvailable()?'网页端 ONLYOFFICE Docs':'ONLYOFFICE Docs',nativeWpsAvailable()?'Windows 文档默认调用本地 WPS；这里只配置网页端服务。':'Word、Excel、PPT、ODF、PDF 与 CSV · 编辑或查看','editorOfficeCard'),office=officeCard.node;
    const officeBadge=el('span',s.office_enabled?'已配置':'未配置','tag '+(s.office_enabled?'good':'warn'));officeCard.head.append(officeBadge);
    const officeFields=el('div',undefined,'editorOfficeFields'),officeActions=el('div',undefined,'editorStudioActions');
    const a=editorField('文档服务器根地址','url',s.office_url),b=editorField('IP Sync 回调根地址','url',s.sync_url||location.origin),c=editorField('JWT 密钥','password',s.secret||'');
    c.i.placeholder=s.jwt_set?'已设置，留空保留':'至少16字符';a.i.placeholder='https://office.example.com';
    const msg=el('p',s.office_enabled?'接口已保存':'接口尚未配置','officeTestStatus');msg.setAttribute('role','status');msg.setAttribute('aria-live','polite');
    function status(text,state='idle'){msg.textContent=text;msg.dataset.state=state;}
    let controller=null,busy=false;
    const test=button('测试当前服务',async()=>{
        if(busy)return;
        const url=a.i.value.trim();if(!url){status('请先填写文档服务器根地址','error');a.i.focus();return;}
        busy=true;test.disabled=true;save.disabled=true;for(const field of [a,b,c])field.i.disabled=true;test.textContent='正在检测…';
        status('正在从 IP Sync 容器检测 /healthcheck，请稍候…','pending');
        controller=new AbortController();const timeout=setTimeout(()=>controller?.abort(),20000);
        try{
            const r=await editorsCall('test_office',{office_url:url},controller.signal);
            const elapsed=Number.isFinite(r.elapsed_ms)?'（'+r.elapsed_ms+' ms）':'';
            status((r.ok?'✓ ':'✕ ')+(r.message||(r.ok?'健康检查通过':'健康检查失败'))+elapsed+'\n'+(r.endpoint||'')+'\n本次仅检测服务地址，不保存表单，也不验证 JWT 或回调。',r.ok?'good':'error');
        }catch(e){status(e.name==='AbortError'?'检测超时（20 秒），请检查容器网络或反向代理后重试。':'检测失败：'+(e.message||String(e)),'error');}
        finally{clearTimeout(timeout);controller=null;busy=false;test.disabled=false;save.disabled=false;for(const field of [a,b,c])field.i.disabled=false;test.textContent='测试当前服务';}
    },'secondary');
    officeFields.append(a.w,b.w,c.w);office.append(officeFields,msg,officeActions);officeActions.append(test);
    for(const field of [a,b,c])field.i.addEventListener('input',()=>{if(!busy)status('有未保存的修改');});
    const localCard=card('本地编辑器','组件与运行状态','editorLocalCard'),local=localCard.node,rows=el('div',undefined,'editorComponentList'),localMsg=el('p','','editorStudioMessage'),localActions=el('div',undefined,'editorStudioActions');
    localMsg.setAttribute('role','status');localMsg.setAttribute('aria-live','polite');const localBadge=el('span','','tag');localCard.head.append(localBadge);
    function draw(r){
        const items=[['CodeMirror','普通文本 / 备用代码','builtin'],['Markdown','渲染 / 安全过滤','builtin'],['Monaco','专业代码编辑器',r.assets?.monaco||'pending'],['PDF.js','PDF 预览',r.assets?.pdf||'pending'],['YAML','格式化',r.assets?.yaml_format||'pending']],labels={builtin:'已内置',ready:'已就绪',installing:'准备中',pending:'等待安装',failed:'下载失败'};
        const ready=items.filter(([, ,v])=>v==='ready'||v==='builtin').length;localBadge.textContent=ready+' / '+items.length+' 可用';localBadge.className='tag '+(ready===items.length?'good':'warn');
        rows.replaceChildren();for(const [name,kind,v] of items){const row=el('div',undefined,'editorComponentRow'),label=el('div',undefined,'editorComponentName');label.append(el('strong',name),el('span',kind,'muted'));row.append(label,el('span',labels[v]||'等待安装','tag '+(v==='ready'||v==='builtin'?'good':v==='failed'?'bad':'warn')));rows.append(row);}
    }
    draw(s);let retrying=false;const retry=button('重试安装',async()=>{if(retrying)return;retrying=true;retry.disabled=true;localMsg.textContent='正在请求准备资源…';localMsg.classList.remove('errorText');try{draw(await editorsCall('ensure_assets'));localMsg.textContent='已请求重新准备资源';}catch(e){localMsg.textContent=e.message;localMsg.classList.add('errorText');}finally{retrying=false;retry.disabled=false;}},'secondary');localActions.append(localMsg,retry);local.append(rows,localActions);body.append(office,local);
    let polling=false;setInterval(async()=>{if(polling||activeView!=='settings'||activeSetting!=='editor')return;polling=true;try{draw(await editorsCall('settings'));}catch(e){}finally{polling=false;}},2500);
    const save=button('保存 Office 接口',async()=>{
        if(busy)return;
        try{if(!(await uiConfirm('保存 Office 接口将使现有编辑授权失效，继续？',{title:'保存编辑器配置',confirmText:'保存',tone:'warning'})))return;
            busy=true;save.disabled=true;test.disabled=true;
            s=await editorsCall('configure',{office_url:a.i.value.trim(),sync_url:b.i.value.trim(),secret:c.i.value});
            a.i.value=s.office_url;b.i.value=s.sync_url;c.i.value=s.secret||'';c.i.placeholder=s.jwt_set?'已设置，留空保留':'至少16字符';officeBadge.textContent=s.office_enabled?'已配置':'未配置';officeBadge.className='tag '+(s.office_enabled?'good':'warn');status('Office 接口已保存','good');notice('编辑器配置已保存');
        }catch(e){status('保存失败：'+e.message,'error');}finally{busy=false;save.disabled=false;test.disabled=false;}
    },'primary');
    officeActions.append(save);
}
// V1.9.3: one independent controller per file window. No shared mutable storage scope.
const fmWindows=new Map(),fmDockDialogs=new Map();let fmActive=null,fmSerial=0,fmLayer=0,fmArrangement=false,fmDockSerial=0,fmExchangeOpening=false;
// Independent file-manager windows may be parked; confirmation dialogs
// deliberately remain modal and must be answered or cancelled.
const fmDockDialogSpecs={
 fmExchangeDialog:{key:'exchange',icon:'⇄',tabClass:'fmExchangeWindowTab'},
 fmTransferCenterDialog:{key:'transfer',icon:'⇅'},
 fmRecycleCenterDialog:{key:'recycle',icon:'↺'},
 fmShareManagerDialog:{key:'shares',icon:'↗'},
 fmFavoritesDialog:{icon:'★'},fmUploadDialog:{icon:'↑'},fmRemoteUploadDialog:{icon:'↑'},
 fmArchiveProgressDialog:{icon:'▤'},fmArchiveCatalogDialog:{icon:'▤'},
 fmHashDialog:{icon:'#',detail:true},fmPropertyDialog:{icon:'ⓘ',detail:true},
 fmAdvancedSearchDialog:{icon:'⌕'},fmOpenWithDialog:{icon:'▣',detail:true},
 fmShareDialog:{icon:'↗',detail:true},fmImageDialog:{icon:'▧',detail:true}
};
const fmDesktop=$('fmDesktop'),fmTabs=$('fmWindowTabs'),fmStorageHost=$('fmStorageHost'),fmStorageToggle=$('fmStorageToggle');
function fmSyncStoragePanel(){const active=fmWindows.get(fmActive),expanded=!!active&&!active.minimized&&!active.root.classList.contains('fmSideCollapsed');for(const w of fmWindows.values())w.storagePanel.hidden=!expanded||w!==active;fmStorageHost.hidden=!expanded;fmStorageToggle.setAttribute('aria-expanded',String(expanded));fmStorageToggle.querySelector('span').textContent=expanded?'▴':'▾';fmStorageToggle.classList.toggle('active',expanded);}

const fmMobile=()=>matchMedia('(max-width:900px)').matches;
function fmNavIcon(b,kind,label){const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');path.setAttribute('d',({back:'m15 6-6 6 6 6',forward:'m9 6 6 6-6 6',home:'M3 10.5 12 3l9 7.5M5 9v12h5v-6h4v6h5V9',refresh:'M20 8a8 8 0 1 0 .4 7M20 3v5h-5',upload:'M12 16V3m-5 5 5-5 5 5M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5',download:'M12 3v13m-5-5 5 5 5-5M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5'})[kind]);svg.append(path);b.replaceChildren(svg);b.title=label;b.setAttribute('aria-label',label);b.classList.add('fmNavIcon');return b;}
const mediaKinds={mp4:'video',m4v:'video',webm:'video',ogv:'video',mov:'video',mkv:'video',avi:'video',mpeg:'video',mpg:'video',ts:'video',flv:'video',wmv:'video',m2ts:'video',mts:'video','3gp':'video','3g2':'video',asf:'video',vob:'video',rm:'video',rmvb:'video',f4v:'video',mpe:'video',mp3:'audio',m4a:'audio',aac:'audio',wav:'audio',ogg:'audio',opus:'audio',flac:'audio',wma:'audio',aif:'audio',aiff:'audio',ape:'audio',alac:'audio',m4b:'audio',mka:'audio',ac3:'audio',dts:'audio',amr:'audio'};
function fmMediaKind(name){const ext=String(name).split('.').pop().toLowerCase();return Object.hasOwn(mediaKinds,ext)?mediaKinds[ext]:'';}

/* One audio queue shared by all file workspaces; URLs are resolved from each track's own scope. */
let fmAudioQueue=null;
function fmAudioTrack(item,scope){
 const params=new URLSearchParams();
 for(const k of ['service','profile_id','owner','repo','branch'])if(scope[k]!=null)params.set(k,scope[k]);
 params.set('path',item.path);if(scope.service==='netdisk'&&item.id!=null)params.set('item_id',String(item.id));
 return {key:params.toString(),name:item.name,params,url:'/api/storage/media?'+params.toString()};
}
function fmAudioNext(tracks,current,mode,played,random=Math.random){
 if(mode==='shuffle'){
  const remaining=tracks.filter(t=>t.key!==current&&!played.has(t.key));
  return remaining.length?remaining[Math.floor(random()*remaining.length)]:null;
 }
 const index=tracks.findIndex(t=>t.key===current);
 return tracks[index+1]||null;
}
function fmQueueAudio(items,scope,playNow=false){
 const incoming=items.filter(i=>!i.directory&&fmMediaKind(i.name)==='audio').map(i=>fmAudioTrack(i,scope));
 if(!incoming.length)return;
 const existed=!!fmAudioQueue;
 if(!existed)fmAudioQueue=fmCreateAudioQueue();
 const q=fmAudioQueue,added=q.add(incoming);
 if(playNow)q.play(incoming[0].key);
 else if(!q.current())q.play(incoming[0].key);
 if(existed&&!playNow)notice(added?'已添加 '+added+' 首音频到播放队列':'所选音频已在播放队列中');
}
// One Space gesture for both audio and video: toggle on release, boost only while held.
function fmMediaSpaceKeys(player,{toggle,onBoost=()=>{}}){
 const HOLD_MS=450;let press=null,timer=0,captured=false;
 const space=e=>e.code==='Space'||e.key===' '||e.key==='Spacebar';
 const consume=e=>{e.preventDefault();e.stopImmediatePropagation();};
 function cancel(){
  clearTimeout(timer);timer=0;const p=press;press=null;
  if(p?.boost){try{player.playbackRate=p.rate;}catch(_){}if(p.wasPaused&&!player.paused)player.pause();onBoost(false);}
 }
 function down(e){
  if(!space(e))return false;consume(e);captured=true;if(e.repeat||press)return true;
  const p={held:false,boost:false,rate:1,wasPaused:false};press=p;
  timer=setTimeout(()=>{
   if(press!==p)return;p.held=true;if(player.readyState<2)return;
   p.rate=player.playbackRate;p.wasPaused=player.paused;
   try{player.playbackRate=2;p.boost=true;onBoost(true);if(p.wasPaused)player.play().catch(()=>{if(press===p)cancel();});}catch(_){cancel();}
  },HOLD_MS);return true;
 }
 function up(e){
  if(!space(e)||!captured)return false;consume(e);captured=false;if(!press)return true;const tap=!press.held;cancel();if(tap)toggle();return true;
 }
 return {down,up,cancel};
}
// A live player renews its own preview lease even when paused or minimized.
// Keep page shutdown cancellation separate from any media element/network GET.
const fmCompatJobs=new Set();
let fmCompatHeartbeat=0;
function fmCompatForget(id){
 fmCompatJobs.delete(id);
 if(!fmCompatJobs.size&&fmCompatHeartbeat){clearInterval(fmCompatHeartbeat);fmCompatHeartbeat=0;}
}
function fmCompatCancel(id){
 if(!id)return Promise.resolve();
 fmCompatForget(id);
 return api('/api/storage/compatible',{action:'cancel',id}).catch(()=>{});
}
window.addEventListener('pagehide',e=>{if(!e.persisted)for(const id of [...fmCompatJobs])fmCompatCancel(id);});
function fmCompatRequest(){
 const lease=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
 // Serialize prepares for this player, including rapid changes of format.
 let pending=Promise.resolve();
 return (action,extra={},valid=()=>true)=>{
  if(action==='cancel')return fmCompatCancel(extra.id);
  if(action!=='prepare')return api('/api/storage/compatible',{action,...extra});
  const prepare=()=>!valid()?{}:api('/api/storage/compatible',{action,...extra,lease}).then(r=>{
   if(r.id){
    fmCompatJobs.add(r.id);
    if(!fmCompatHeartbeat)fmCompatHeartbeat=setInterval(()=>{
     for(const id of fmCompatJobs)api('/api/storage/compatible',{action:'status',id}).then(r=>{if(r.state==='error')fmCompatForget(id);}).catch(e=>{if(e.message==='兼容播放地址已过期')fmCompatForget(id);});
    },20000);
   }
   return r;
  });
  const result=pending.then(prepare);pending=result.catch(()=>{});return result;
 };
}
function fmCreateAudioQueue(){
 const {d,body,footer}=editorModal('音乐播放器','播放队列',true,'fmMediaDialog fmAudioQueueDialog');
 /* shared dialog type supplied at construction */
 const player=el('audio');player.controls=true;player.preload='metadata';player.className='fmMediaPlayer';
 const stage=el('div',undefined,'fmMediaStage audio'),art=el('span','♫','fmMediaArtwork'),now=el('strong','未选择音频','fmAudioNow'),status=el('p','请选择音频','fmMediaStatus muted'),tools=el('div',undefined,'fmAudioQueueTools'),list=el('div',undefined,'fmAudioQueueList'),summary=el('span','','muted'),modeSelect=el('select');
 stage.append(art,now,player);modeSelect.setAttribute('aria-label','播放模式');
 for(const [v,label] of [['sequence','顺序播放'],['shuffle','随机播放']]){const o=el('option',label);o.value=v;modeSelect.append(o);}
 let audioGeneration=0,audioTimer=0,audioRoute='',audioKey='',audioAbort=null,audioRestore=null,audioCompat='',audioCompatTimer=0,audioCompatActive=false,audioAttempted=false;let tracks=[],current='',played=new Set(),history=[],mode=uiPreference('audioQueue.mode','sequence')==='shuffle'?'shuffle':'sequence',closed=false;
 modeSelect.value=mode;
 const active=()=>tracks.find(t=>t.key===current),compatRequest=fmCompatRequest();
 const routeSelect=fmPlaybackSelect(false,()=>{audioSpace.cancel();const t=active();if(t)loadAudio(t,{time:player.currentTime,resume:!player.paused,rate:player.playbackRate});});
 const compatButton=button('兼容播放',()=>{audioSpace.cancel();const t=active();if(!t)return;if(audioCompatActive)return loadAudio(t,{time:player.currentTime,resume:!player.paused,rate:player.playbackRate});return prepareAudio(t,{resume:!player.paused||!!player.error,time:player.currentTime,rate:player.playbackRate});});
 function releaseAudioCompat(){clearTimeout(audioCompatTimer);const old=audioCompat;audioCompat='';audioCompatActive=false;compatButton.textContent='兼容播放';return old?compatRequest('cancel',{id:old}):Promise.resolve();}
 async function prepareAudio(t,{resume=true,time=0,rate=1}={}){
  if(closed||t.params.get('service')!=='netdisk'||audioCompatActive)return;
  audioSpace.cancel();const seq=++audioGeneration;clearTimeout(audioTimer);audioAbort?.abort();const canceled=releaseAudioCompat();audioAttempted=true;audioCompatActive=true;audioKey='';audioRestore=null;compatButton.textContent='返回原声';
  player.pause();player.removeAttribute('src');player.load();status.classList.remove('errorText');status.textContent='正在准备兼容音频…';
  try{
   await canceled;if(closed||seq!==audioGeneration)return;
   const result=await compatRequest('prepare',Object.fromEntries(t.params),()=>!closed&&seq===audioGeneration);
   if(closed||seq!==audioGeneration){if(result.id)compatRequest('cancel',{id:result.id});return;}
   audioCompat=result.id;
   async function poll(r){
    if(closed||seq!==audioGeneration)return;
    status.textContent=r.message||'正在解码音频…';status.classList.toggle('errorText',r.state==='error');
    if(r.state==='ready'){audioRoute=r.streaming?'流式兼容 · 暂不支持拖动':'兼容播放 · Opus';audioKey='compat';audioRestore={time,resume,rate};player.src=r.path;player.load();if(resume)start();return;}
    if(r.state==='error'){releaseAudioCompat();return;}
    audioCompatTimer=setTimeout(async()=>{try{await poll(await compatRequest('status',{id:audioCompat}));}catch(e){if(!closed&&seq===audioGeneration){releaseAudioCompat();status.textContent=e.message;status.classList.add('errorText');}}},1000);
   }
   await poll(result);
  }catch(e){if(!closed&&seq===audioGeneration){releaseAudioCompat();status.textContent=e.message||'兼容播放失败';status.classList.add('errorText');}}
 }
 async function loadAudio(t,{after='',time=0,resume=true,rate=1}={}){
  audioSpace.cancel();const seq=++audioGeneration;clearTimeout(audioTimer);audioAbort?.abort();releaseAudioCompat();if(!after)audioAttempted=false;audioAbort=new AbortController();audioKey='';audioRestore=null;player.pause();player.removeAttribute('src');player.load();status.classList.remove('errorText');status.textContent='正在获取媒体地址…';
  const chosen=routeSelect.value;let reason='';const found=await fmResolvePlayback(Object.fromEntries(t.params),t.params.get('path'),t.url,chosen,after,audioAbort.signal,msg=>{reason=msg;});
  if(closed||seq!==audioGeneration)return;
  if(!found){status.textContent=reason||fmPlaybackUnavailable(chosen);status.classList.add('errorText');return;}
  audioKey=found.key;audioRoute=fmPlaybackLabels[audioKey];audioRestore={time:Number.isFinite(time)?time:0,resume,rate};player.src=found.url;player.load();if(resume)start();
  if(audioKey!=='relay')audioTimer=setTimeout(()=>{if(seq===audioGeneration&&player.readyState<1)audioFallback();},15000);
 }
 async function play(key,record=true,autoplay=true){
  if(closed)return;
  const t=tracks.find(x=>x.key===key);if(!t)return;
  if(current===key&&player.getAttribute('src')){if(autoplay){if(player.ended)player.currentTime=0;start();}return;}
  if(record&&current&&current!==key)history.push(current);
  current=key;played.add(key);fmPlaybackSetService(routeSelect,t.params.get('service'));draw();await loadAudio(t,{resume:autoplay});
 }
 function audioFallback(){audioSpace.cancel();const t=active();if(!t||!audioKey||audioKey==='relay')return;
  if(routeSelect.value!=='auto'){status.textContent=fmPlaybackUnavailable(audioKey)+' 可手动切换线路。';status.classList.add('errorText');return;}
  loadAudio(t,{after:audioKey,time:audioRestore?.time??player.currentTime,resume:audioRestore?.resume??!player.paused,rate:audioRestore?.rate??player.playbackRate});
 }
 function start(){const key=current;player.play().catch(()=>{if(!closed&&key===current&&player.paused&&!player.error)status.textContent='请点击播放按钮开始播放。';});}
 function next(auto=false){
  const t=fmAudioNext(tracks,current,mode,played);
  if(t){play(t.key);return;}
  if(auto){status.textContent='播放队列已结束';draw();return;}
  notice('已到播放队列末尾');
 }
 function previous(){
  while(history.length){const key=history.pop();if(tracks.some(t=>t.key===key)&&key!==current){play(key,false);return;}}
  const index=tracks.findIndex(t=>t.key===current);if(index>0)play(tracks[index-1].key,false);else if(active()){player.currentTime=0;start();}
 }
 function reset(){audioSpace.cancel();++audioGeneration;audioKey='';audioAbort?.abort();audioRestore=null;clearTimeout(audioTimer);player.pause();player.removeAttribute('src');player.load();current='';history=[];played.clear();status.classList.remove('errorText');status.textContent='播放队列为空';draw();}
 function remove(key){
  const index=tracks.findIndex(t=>t.key===key);if(index<0)return;
  const wasCurrent=key===current,wasPlaying=!player.paused;
  tracks.splice(index,1);played.delete(key);history=history.filter(k=>k!==key);
  if(wasCurrent){const t=mode==='shuffle'?fmAudioNext(tracks,current,mode,played):tracks[index]||tracks[index-1];if(t){current='';play(t.key,false,wasPlaying);}else{reset();}}
  else draw();
 }
 const prev=button('上一首',previous),nextBtn=button('下一首',()=>next()),restart=button('重新播放队列',()=>{if(!tracks.length)return;played.clear();history=[];current='';const t=mode==='shuffle'?fmAudioNext(tracks,'',mode,played):tracks[0];if(t)play(t.key,false);}),clear=button('清空队列',()=>{tracks=[];reset();}),minimize=button('最小化',()=>fmMinimizeMedia(d,player,()=>active()?.name||'播放队列','audio')),external=button('外部播放器',()=>{const t=active();if(t)return fmExternalMedia(t.params,t.name);}),download=button('下载原文件',()=>{const t=active();if(!t)return;const a=el('a');a.href=t.url+'&download=1';a.download=t.name;document.body.append(a);a.click();a.remove();});
 modeSelect.addEventListener('change',()=>{mode=modeSelect.value;uiRemember('audioQueue.mode',mode);played=new Set(current?[current]:[]);history=[];draw();});
 function draw(){
  const t=active();now.textContent=t?.name||'未选择音频';now.title=t?.name||'';summary.textContent=tracks.length+' 首 · '+(t?(tracks.indexOf(t)+1)+' / '+tracks.length:'未播放');list.replaceChildren();
  for(const [index,item] of tracks.entries()){
   const row=el('div',undefined,'fmAudioQueueRow'),pick=button((index+1)+'. '+item.name,()=>play(item.key),'fmAudioQueuePick'),del=button('×',()=>remove(item.key));pick.title=item.name;del.setAttribute('aria-label','移除 '+item.name);
   row.classList.toggle('active',item.key===current);if(item.key===current)pick.setAttribute('aria-current','true');
   row.append(pick,del);list.append(row);
  }
  if(!tracks.length)list.append(el('p','在文件管理中勾选多个音频，点击「加入播放队列」；也可直接点击音频文件。','muted'));
  prev.disabled=!t;nextBtn.disabled=!t||!fmAudioNext(tracks,current,mode,played,()=>0);restart.disabled=clear.disabled=!tracks.length;external.disabled=download.disabled=!t;compatButton.disabled=!t||t.params.get('service')!=='netdisk';
  player.dispatchEvent(new Event('fmtrackchange'));
 }
 function seekAudio(delta){
  if(!active()||!player.readyState||!Number.isFinite(player.duration)){status.textContent='音频尚未就绪';return;}
  const target=Math.max(0,Math.min(player.duration,player.currentTime+delta)),ranges=player.seekable;
  for(let i=0;i<ranges.length;i++){
   if(target>=ranges.start(i)-.05&&target<=ranges.end(i)+.05){
    try{player.currentTime=target;status.textContent='播放位置 · '+fmFormatMediaDuration(target);return;}catch(_){break;}
   }
  }
  status.textContent='当前音频源不支持该位置跳转';
 }
 const audioSpace=fmMediaSpaceKeys(player,{toggle:()=>{if(active()){if(player.paused)start();else player.pause();}},onBoost:boosting=>{status.textContent=boosting?'2× 倍速播放':(player.paused?'已暂停':'播放位置 · '+fmFormatMediaDuration(player.currentTime));}});
 function cancelAudioSpace(){audioSpace.cancel();}
 function audioKeyDown(e){
  if(e.defaultPrevented||e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;
  if(!d.open||d.dataset.mediaMinimized==='true'||document.fullscreenElement||d!==Array.from(document.querySelectorAll('dialog[open]')).at(-1))return;
  if(e.target.isContentEditable||e.target.closest?.('input,select,textarea'))return;
  if(audioSpace.down(e))return;
  if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();e.stopImmediatePropagation();seekAudio(e.key==='ArrowLeft'?-15:15);}
 }
 function audioKeyUp(e){audioSpace.up(e);}
 window.addEventListener('keydown',audioKeyDown,true);window.addEventListener('keyup',audioKeyUp,true);
 window.addEventListener('blur',cancelAudioSpace);document.addEventListener('visibilitychange',cancelAudioSpace);player.addEventListener('pause',cancelAudioSpace);player.addEventListener('emptied',cancelAudioSpace);
 tools.append(routeSelect,modeSelect,prev,nextBtn,button('快退 15 秒',()=>seekAudio(-15)),button('快进 15 秒',()=>seekAudio(15)),restart,clear,summary);body.append(stage,status,tools,list);footer.append(minimize,compatButton,external,download,button('关闭',()=>d.close(),'primary'));
 const chrome=d.querySelector('.dialogWindowBar');if(chrome){const b=button('−',()=>fmMinimizeMedia(d,player,()=>active()?.name||'播放队列','audio'),'dialogWindowMax');b.title='最小化并继续播放';b.setAttribute('aria-label',b.title);dialogWindowIcon(b,'minimize');chrome.insertBefore(b,chrome.querySelector('.dialogWindowMax'));}
 player.addEventListener('waiting',()=>{if(active())status.textContent='正在缓冲媒体…';});
 player.addEventListener('loadedmetadata',()=>{if(active()){status.classList.remove('errorText');clearTimeout(audioTimer);const pending=audioRestore;audioRestore=null;if(pending){try{if(Number.isFinite(player.duration))player.currentTime=Math.min(pending.time,player.duration);player.playbackRate=pending.rate;}catch(_){}if(pending.resume)start();}status.textContent='可播放 · '+audioRoute+' · '+fmFormatMediaDuration(player.duration);}});
 player.addEventListener('playing',()=>{status.classList.remove('errorText');status.textContent='正在播放 · '+audioRoute+' · '+fmFormatMediaDuration(player.duration);});
 player.addEventListener('ended',()=>{audioSpace.cancel();next(true);});
 player.addEventListener('error',async()=>{const t=active();if(!t||!player.getAttribute('src'))return;if(audioKey&&audioKey!=='relay'&&audioKey!=='compat'){audioFallback();return;}
  const seq=audioGeneration,code=player.error?.code;
  if(audioKey!=='compat'&&t.params.get('service')==='netdisk'){
   const detail=await fmMediaFailure(t.url,audioAbort?.signal);
   if(closed||seq!==audioGeneration)return;
   if(detail){status.textContent=detail;status.classList.add('errorText');return;}
   if(!audioAttempted&&routeSelect.value==='auto'&&code!==2){audioSpace.cancel();prepareAudio(t,{resume:true,time:player.currentTime,rate:player.playbackRate});return;}
  }
  if(audioKey==='compat'){audioKey='';releaseAudioCompat();player.removeAttribute('src');player.load();}
  status.textContent='无法播放当前音频：文件读取失败或浏览器不支持该编码。可尝试兼容播放、外部播放器或切换下一首。';status.classList.add('errorText');
 });
 d.addEventListener('close',()=>{audioSpace.cancel();if(d.dataset.mediaMinimized==='true'||closed)return;closed=true;window.removeEventListener('keydown',audioKeyDown,true);window.removeEventListener('keyup',audioKeyUp,true);window.removeEventListener('blur',cancelAudioSpace);document.removeEventListener('visibilitychange',cancelAudioSpace);player.removeEventListener('pause',cancelAudioSpace);player.removeEventListener('emptied',cancelAudioSpace);++audioGeneration;audioAbort?.abort();clearTimeout(audioTimer);releaseAudioCompat();player.pause();player.removeAttribute('src');player.load();fmAudioQueue=null;});
 draw();
 return {current:()=>active(),play,add(incoming){const keys=new Set(tracks.map(t=>t.key));let count=0;for(const t of incoming){if(keys.has(t.key))continue;keys.add(t.key);tracks.push(t);count++;}draw();return count;}};
}

const fmPlaybackLabels={auto:'智能播放',direct:'网盘直连',openlist:'OpenList 中转',relay:'IP Sync 中转'};
function fmPlaybackMode(storageKey='ipsync.mediaPlaybackMode'){try{const key=storageKey.endsWith('imagePlaybackMode')?'imagePlaybackMode':'mediaPlaybackMode',v=uiPreference(key,localStorage.getItem(storageKey));return Object.hasOwn(fmPlaybackLabels,v)?v:'auto';}catch(_){return 'auto';}}
function fmPlaybackSetService(select,service){
 const webdav=service===true||service==='webdav',direct=webdav||service==='netdisk';
 for(const o of select.options)o.disabled=o.value==='direct'?!direct:o.value==='openlist'?!webdav:false;
 const selected=fmPlaybackMode(select.dataset.playbackKey||'ipsync.mediaPlaybackMode');
 select.value=(selected==='direct'&&!direct||selected==='openlist'&&!webdav)?'auto':selected;
}
function fmPlaybackSelect(service,onChange,kind='media'){
 const photo=kind==='image',storageKey=photo?'ipsync.imagePlaybackMode':'ipsync.mediaPlaybackMode';
 const select=el('select');select.dataset.playbackKey=storageKey;select.setAttribute('aria-label',photo?'查看线路':'播放线路');select.title=(photo?'查看':'播放')+'线路（智能模式自动回退，手动模式不自动切换）';
 for(const [key,label] of Object.entries(fmPlaybackLabels)){const o=el('option',photo&&key==='auto'?'智能查看':label);o.value=key;select.append(o);}
 fmPlaybackSetService(select,service);
 select.addEventListener('change',()=>{uiRemember(storageKey.endsWith('imagePlaybackMode')?'imagePlaybackMode':'mediaPlaybackMode',select.value);onChange(select.value);});return select;
}
function fmPlaybackOrder(mode,after=''){
 const order=mode==='auto'?['direct','openlist','relay']:[mode];
 return after?(order.includes(after)?order.slice(order.indexOf(after)+1):[]):order;
}
async function fmResolvePlayback(scope,path,relay,mode,after='',signal,report=()=>{}){
 for(const key of fmPlaybackOrder(mode,after)){
  if(signal?.aborted)return null;
  if(key==='relay')return {key,url:relay};
  const url=await fmDirectMedia(scope,path,signal,key,report);
  if(signal?.aborted)return null;if(url)return {key,url};
 }return null;
}
function fmPlaybackUnavailable(key){return key==='openlist'?'OpenList 中转不可用：请确认 HTTPS /dav 地址、账号可登录 OpenList、site_url 正确；旧版本可能需要开启网页代理。':key==='direct'?'当前网盘未提供无需授权凭据、可由浏览器读取的直链，请切换 IP Sync 中转。':'当前播放线路不可用，请选择其他线路。';}
async function fmDirectMedia(scope,path,signal,mode='direct',report=()=>{}){
 if(scope.service!=='webdav'&&!(scope.service==='netdisk'&&mode==='direct'))return null;
 try{const r=await fetch('/api/storage/files',{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify({...scope,action:'media_direct',path,mode}),signal});const data=await r.json();if(!r.ok||typeof data.url!=='string'){if(scope.service==='netdisk'&&typeof (data.reason||data.error)==='string')report(data.reason||data.error);return null;}const u=new URL(data.url);return u.protocol==='https:'&&!u.username&&!u.password?u.href:null;}catch(_){return null;}
}
// A native media element reports only a generic error code. Probe one byte
// through the authenticated relay, so the account/host/range error can be shown.
async function fmMediaFailure(url,signal){
 const controller=new AbortController(),abort=()=>controller.abort(),timer=setTimeout(abort,10000);
 signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)abort();
 try{const r=await fetch(url,{headers:{Range:'bytes=0-0'},cache:'no-store',signal:controller.signal});if(r.ok){try{await r.body?.cancel();}catch(_){}return '';}
  let message='媒体读取失败 HTTP '+r.status;try{const data=await r.json();if(typeof data.error==='string')message=data.error;}catch(_){}return message;
 }catch(e){return controller.signal.aborted?'':'媒体连接失败，请核对网络与网盘授权。';}
 finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
}
const fmImageSupported=name=>/\.(jpe?g|png|gif|webp|bmp|ico|avif)$/i.test(String(name));
function fmImagePreview(item,scope,items=[item]){
 const gallery=items.filter(x=>!x.directory&&fmImageSupported(x.name)),unique=new Map(gallery.map(x=>[x.path,x]));unique.set(item.path,item);const photos=[...unique.values()];
 let index=photos.findIndex(x=>x.path===item.path),controller=null,url=null,generation=0,angle=0,scale=1,fit=true,image=null,closed=false,route='';
 const {d,body,footer}=editorModal('图片预览',item.name,false,'fmImageDialog');
 d.classList.add('fmVisualDialog');body.classList.add('fmVisualBody');footer.classList.add('fmVisualFooter');
 const name=el('strong',item.name,'fmImageName'),status=el('p','正在加载图片…','fmMediaStatus muted'),stage=el('div',undefined,'fmImageStage'),surface=el('div',undefined,'fmImageSurface');
 Object.assign(stage.style,{overflow:'auto',background:'#202329',borderRadius:'8px',display:'flex',alignItems:'flex-start',justifyContent:'flex-start'});
 Object.assign(surface.style,{position:'relative',flex:'0 0 auto',margin:'auto',minWidth:'1px',minHeight:'1px'});
 stage.append(surface);body.append(name,stage,status);
 const fsBar=el('div',undefined,'fmImageFullscreenBar');stage.append(fsBar);
 const fsPrev=button('‹',()=>move(-1)),fsNext=button('›',()=>move(1)),fsExit=button('退出全屏',exitFull),fsLabel=el('span','','fmImageFullscreenLabel');
 fsPrev.setAttribute('aria-label','全屏上一张');fsNext.setAttribute('aria-label','全屏下一张');fsBar.append(fsPrev,fsLabel,fsNext,fsExit);
 let pseudoFull=false,fullClosed=false;
 function fullActive(){return document.fullscreenElement===stage||pseudoFull;}
 function syncFull(){const active=fullActive();stage.classList.toggle('fmImageFull',active);d.classList.toggle('fmImagePseudoFull',pseudoFull);fullscreen.textContent=active?'退出全屏':'全屏观看';fullscreen.setAttribute('aria-pressed',String(active));if(fit)redraw();}
 function exitFull(){pseudoFull=false;if(document.fullscreenElement===stage)document.exitFullscreen().catch(()=>{});syncFull();}
 async function toggleFull(){if(fullActive()){exitFull();return;}if(stage.requestFullscreen){try{await stage.requestFullscreen();if(fullClosed){if(document.fullscreenElement===stage)document.exitFullscreen().catch(()=>{});return;}syncFull();return;}catch(_){}}if(fullClosed)return;pseudoFull=true;syncFull();}
 const fullscreen=button('全屏观看',toggleFull);fullscreen.setAttribute('aria-pressed','false');
 document.addEventListener('fullscreenchange',syncFull);
 stage.addEventListener('dblclick',e=>{if(!e.target.closest('button'))toggleFull();});
 function fullKey(e){if(e.key==='Escape'&&pseudoFull){e.preventDefault();e.stopPropagation();exitFull();}}
 d.addEventListener('keydown',fullKey,true);d.addEventListener('cancel',e=>{if(pseudoFull){e.preventDefault();exitFull();}});

 function cleanup(){if(controller)controller.abort();controller=null;if(url)URL.revokeObjectURL(url);url=null;image=null;surface.replaceChildren();}
 function redraw(){
  if(!image||!image.naturalWidth)return;
  const w=image.naturalWidth,h=image.naturalHeight,side=angle%180!==0;
  if(fit)scale=Math.max(.01,Math.min(1,(stage.clientWidth-12)/Math.max(1,side?h:w),(stage.clientHeight-12)/Math.max(1,side?w:h)));
  surface.style.width=Math.ceil((side?h:w)*scale)+'px';surface.style.height=Math.ceil((side?w:h)*scale)+'px';
  Object.assign(image.style,{position:'absolute',left:'50%',top:'50%',width:Math.max(1,w*scale)+'px',height:Math.max(1,h*scale)+'px',maxWidth:'none',maxHeight:'none',transform:'translate(-50%, -50%) rotate('+angle+'deg)'});
  status.classList.remove('errorText');status.textContent=w+' × '+h+' 像素 · '+Math.round(scale*100)+'% · '+(index+1)+' / '+photos.length+(route?' · '+route:'');
 }
 const prev=button('上一张',()=>move(-1)),next=button('下一张',()=>move(1)),less=button('−',()=>zoom(1/1.25)),more=button('＋',()=>zoom(1.25)),reset=button('适应窗口',()=>{fit=true;redraw();}),actual=button('原始尺寸',()=>{fit=false;scale=1;redraw();}),rotate=button('旋转',()=>{angle=(angle+90)%360;redraw();}),retry=button('重新加载',()=>load(index)),download=button('下载原图',()=>fmNativeDownload(scope,{kind:'download',path:photos[index].path,directory:false,...(scope.service==='netdisk'&&photos[index].id!=null?{item_id:String(photos[index].id)}:{})},photos[index].name));
 const routeSelect=fmPlaybackSelect(scope.service,()=>load(index),'image');routeSelect.classList.add('fmVisualRoute');
 const controls=[less,more,reset,actual,rotate];function zoom(factor){if(!image?.naturalWidth)return;fit=false;scale=Math.max(.01,Math.min(5,scale*factor));redraw();}
 function move(delta){if(index+delta>=0&&index+delta<photos.length)load(index+delta);}
 async function load(i){
  const current=++generation;cleanup();index=i;angle=0;scale=1;fit=true;name.textContent=photos[i].name;name.title=photos[i].path;fsLabel.textContent=photos[i].name+' · '+(i+1)+' / '+photos.length;fsPrev.disabled=i===0;fsNext.disabled=i===photos.length-1;status.classList.remove('errorText');status.textContent='正在加载图片… · '+(i+1)+' / '+photos.length;prev.disabled=i===0;next.disabled=i===photos.length-1;retry.disabled=true;controls.forEach(b=>b.disabled=true);surface.style.width=surface.style.height='1px';
  const abort=new AbortController();controller=abort;route='';
  try{
   const chosen=routeSelect.value;
   let useRelay=false,reason='';
   for(const key of fmPlaybackOrder(chosen)){
    if(closed||current!==generation)return;
    if(key==='relay'){useRelay=true;break;}
    const direct=await fmDirectMedia({...scope,...(scope.service==='netdisk'&&photos[i].id!=null?{item_id:String(photos[i].id)}:{})},photos[i].path,abort.signal,key,msg=>{reason=msg;});
    if(closed||current!==generation)return;
    if(!direct)continue;
    const img=el('img');img.alt=photos[i].name;img.draggable=false;img.referrerPolicy='no-referrer';image=img;surface.append(img);
    const ok=await new Promise(resolve=>{let timer;const finish=v=>{clearTimeout(timer);abort.signal.removeEventListener('abort',cancel);img.onload=img.onerror=null;resolve(v);};const cancel=()=>{img.removeAttribute('src');finish(false);};abort.signal.addEventListener('abort',cancel,{once:true});img.onload=()=>finish(!!img.naturalWidth);img.onerror=()=>finish(false);timer=setTimeout(cancel,15000);img.src=direct;});
    if(closed||current!==generation)return;
    if(ok){route=fmPlaybackLabels[key];controls.forEach(b=>b.disabled=false);retry.disabled=false;redraw();return;}
    img.remove();image=null;if(chosen==='auto')status.textContent='当前线路不可用，尝试下一条线路…';
   }
   if(!useRelay)throw Error((reason||fmPlaybackUnavailable(chosen))+' 可手动切换线路。');
   route=fmPlaybackLabels.relay;
   const r=await fetch('/api/storage/files',{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify({...scope,action:'image_preview',path:photos[i].path,...(scope.service==='netdisk'&&photos[i].id!=null?{item_id:String(photos[i].id)}:{})}),signal:abort.signal});
   if(!r.ok){let detail='HTTP '+r.status;try{detail=(await r.json()).error||detail;}catch(_){}throw Error(detail);}
   if(!/^image\/(jpeg|png|gif|webp|bmp|x-icon|avif)(?:;|$)/i.test(r.headers.get('Content-Type')||''))throw Error('服务器未返回有效图片');
   const blob=await r.blob();if(closed||current!==generation)return;
   url=URL.createObjectURL(blob);const img=el('img');img.alt=photos[i].name;img.draggable=false;image=img;
   img.onload=()=>{if(closed||current!==generation)return;controls.forEach(b=>b.disabled=false);retry.disabled=false;redraw();};
   img.onerror=()=>{if(closed||current!==generation)return;retry.disabled=false;status.classList.add('errorText');status.textContent='浏览器无法解码此图片，可下载原图。';};
   surface.append(img);img.src=url;
  }catch(e){if(closed||current!==generation||abort.signal.aborted)return;status.classList.add('errorText');status.textContent='图片加载失败：'+e.message+'；可重试或下载原图。';retry.disabled=false;}
 }
 less.setAttribute('aria-label','缩小');more.setAttribute('aria-label','放大');
 footer.append(routeSelect,prev,next,less,more,reset,actual,rotate,fullscreen,retry,download,button('关闭',()=>d.close(),'primary'));
 d.addEventListener('keydown',e=>{if(e.target.closest('select,input,textarea,button'))return;if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();move(e.key==='ArrowLeft'?-1:1);}});
 const observer=new ResizeObserver(()=>{if(fit)redraw();});observer.observe(stage);
 d.addEventListener('close',()=>{closed=true;fullClosed=true;++generation;exitFull();document.removeEventListener('fullscreenchange',syncFull);observer.disconnect();cleanup();},{once:true});load(index);
}
function fmVideoGestures(panel,player,onSeekUnavailable=()=>{},onLockChange=()=>{},options=null){
 // The same custom controls are used in normal and stage fullscreen playback.
 const touch=el('div',undefined,'fmVideoGestureSurface'),hint=el('span','','fmVideoGestureHint');
 const bottomFull=button('⛶',toggleFull,'fmVideoBottomFull'),lock=button('',toggleLock,'fmVideoLock left');lock.type='button';
 const nav=typeof navigator==='object'?navigator:{},mobile=nav.userAgentData?.mobile===true||/Android|iPhone|iPad|iPod|Mobile/i.test(nav.userAgent||'')||nav.platform==='MacIntel'&&nav.maxTouchPoints>1||typeof matchMedia==='function'&&matchMedia('(pointer:coarse)').matches&&(nav.maxTouchPoints||0)>0;
 lock.hidden=!mobile;
 const bar=el('div',undefined,'fmVideoBar'),timeline=el('input',undefined,'fmVideoTimeline'),row=el('div',undefined,'fmVideoBarRow'),left=el('div',undefined,'fmVideoBarGroup'),right=el('div',undefined,'fmVideoBarGroup right'),clock=el('span','00:00 / 00:00','fmVideoClock'),resolution=el('span','','fmVideoResolution'),speed=button('倍速',()=>showMenu('speed'),'fmVideoTextButton fmVideoSpeed'),captions=el('select',undefined,'fmVideoCaptions'),volume=el('input',undefined,'fmVideoVolume');
 const barPlay=button('',togglePlay,'fmVideoBarButton'),mute=button('',()=>{if(!mobile&&activeMenu==='volume')toggleMute();else showMenu('volume');},'fmVideoBarButton fmVideoVolumeButton'),volumeValue=button('100',toggleMute,'fmVideoVolumeValue'),pip=button('',async()=>{try{if(document.pictureInPictureElement===player)await document.exitPictureInPicture();else await player.requestPictureInPicture();}catch(_){feedback('当前视频不支持画中画');}},'fmVideoBarButton fmVideoPip');
 for(const b of [barPlay,mute,pip,bottomFull])b.type='button';
 bottomFull.classList.add('fmVideoBarButton');bottomFull.setAttribute('aria-label','播放器全屏');bottomFull.title='全屏';bottomFull.setAttribute('aria-pressed','false');
 pip.setAttribute('aria-label','画中画');pip.title='画中画';pip.hidden=!document.pictureInPictureEnabled||typeof player.requestPictureInPicture!=='function';
 timeline.type='range';timeline.min='0';timeline.max='1';timeline.step='0.1';timeline.value='0';timeline.setAttribute('aria-label','播放进度');
 volume.type='range';volume.min='0';volume.max='1';volume.step='0.01';volume.value=String(player.volume);volume.setAttribute('aria-label','音量');volume.setAttribute('orient','vertical');volumeValue.type='button';mute.setAttribute('aria-expanded','false');
 speed.type='button';speed.setAttribute('aria-label','播放倍速');speed.setAttribute('aria-expanded','false');speed.title='播放倍速';
 captions.setAttribute('aria-label','字幕');captions.title='字幕';captions.hidden=true;resolution.hidden=true;
 const menu=el('div',undefined,'fmVideoMenu'),qualityButton=button('自动',()=>showMenu('quality'),'fmVideoTextButton fmVideoQuality'),settingButton=button('',()=>showMenu('settings'),'fmVideoBarButton fmVideoSettingsButton'),listButton=button('',()=>showMenu('list'),'fmVideoBarButton fmVideoListButton'),nextButton=button('',()=>{if(options)options.next();},'fmVideoBarButton fmVideoNextButton');
 menu.hidden=true;menu.setAttribute('role','dialog');menu.setAttribute('aria-label','播放设置');
 for(const [b,label] of [[qualityButton,'清晰度'],[settingButton,'播放设置'],[listButton,'播放列表']]){b.type='button';b.setAttribute('aria-label',label);b.setAttribute('aria-expanded','false');b.title=label;b.hidden=!options;}
 nextButton.type='button';nextButton.hidden=!options;nextButton.setAttribute('aria-label','下一个视频');
 left.append(barPlay,nextButton,clock);right.append(resolution,qualityButton,speed,captions,settingButton,listButton,pip,mute,bottomFull);row.append(left,right);bar.append(timeline,row,menu);panel.append(touch,hint,bar,lock);if(options)resolution.hidden=true;
 // Native controls are replaced, not covered by a second fake control strip.
 // Native-only fullscreen on older mobile Safari can restore them temporarily.
 player.controls=false;panel.classList.add('fmVideoCustomBar');
 let timer=0,holdTimer=0,press=null,lastTap=null,seekChain=null,boost=false,originalRate=1,disposed=false,accumulated=0,feedbackAt=0,feedbackTimer=0,locked=false,priorControls=false,priorTabIndex=null,scrubbing=false,activeMenu='',playlistPage=0,volumeHoverTimer=0,volumeDragging=false,hoverOpened=false;
 const iconPaths={play:'M8 5l12 7-12 7z',pause:'M8 5v14M16 5v14',volume:'M3 9h4l5-4v14l-5-4H3z M16 9a4 4 0 0 1 0 6 M18 6a8 8 0 0 1 0 12',muted:'M3 9h4l5-4v14l-5-4H3z M16 9l5 6m0-6-5 6',full:'M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6',exit:'M3 9h6V3m6 0v6h6M9 21v-6H3m18 0h-6v6',pip:'M3 4h18v16H3z M12 12h7v6h-7z',settings:'M12 3l2 2h3l1 3 3 2v4l-3 2-1 3h-3l-2 2-2-2H7l-1-3-3-2v-4l3-2 1-3h3z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',list:'M4 5h16M4 11h16M4 17h10m3-2 4 3-4 3z',next:'M5 5l10 7-10 7z M18 5v14'};
 function icon(b,key,label){
  if(b.dataset.icon!==key){const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('fill',key==='play'?'currentColor':'none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width',key==='pause'?'3':'1.9');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');p.setAttribute('d',iconPaths[key]);svg.append(p);b.replaceChildren(svg);b.dataset.icon=key;}
  if(label){b.setAttribute('aria-label',label);b.title=label;}
 }
 icon(pip,'pip','画中画');icon(settingButton,'settings','播放设置');icon(listButton,'list','播放列表');icon(nextButton,'next','下一个视频');
 const qualityLabels={original:'原画',auto:'自动',1440:'2K 超高清',1080:'1080P 高清',720:'720P 准高清',480:'480P 标清',360:'360P 流畅'};
 function closeMenu(){clearTimeout(volumeHoverTimer);volumeDragging=false;hoverOpened=false;activeMenu='';menu.hidden=true;panel.classList.remove('fmVideoMenuOpen');for(const b of [qualityButton,speed,settingButton,listButton,mute])b.setAttribute('aria-expanded','false');}
 function rateLabel(rate){return (Number.isInteger(rate)?rate.toFixed(1):String(rate))+'x';}
 function placeMenu(){if(!activeMenu||menu.hidden)return;const trigger=activeMenu==='quality'?qualityButton:activeMenu==='speed'?speed:activeMenu==='volume'?mute:activeMenu==='list'?listButton:settingButton,base=bar.getBoundingClientRect(),anchor=trigger.getBoundingClientRect(),width=menu.getBoundingClientRect().width;
  menu.style.left=Math.max(4,Math.min(Math.max(4,base.width-width-4),anchor.left-base.left+(anchor.width-width)/2))+'px';menu.style.right='auto';
 }
 function showMenu(type,fromHover=false){if((!options&&!['speed','volume'].includes(type))||locked||disposed)return;clearTimeout(volumeHoverTimer);if(activeMenu===type){if(fromHover||hoverOpened)return;closeMenu();return;}hoverOpened=fromHover||(!mobile&&hoverOpened&&type==='more');activeMenu=type;if(type==='list')playlistPage=Math.floor(options.get().index/80);panel.classList.add('fmVideoMenuOpen');menu.hidden=false;menu.dataset.kind=type;menu.setAttribute('aria-label',({quality:'清晰度',speed:'播放倍速',volume:'音量',list:'播放列表',settings:'播放设置',more:'更多播放设置'})[type]||'播放设置');for(const [b,k] of [[qualityButton,'quality'],[speed,'speed'],[mute,'volume'],[settingButton,'settings'],[listButton,'list']])b.setAttribute('aria-expanded',String(type===k||k==='settings'&&type==='more'));renderMenu();reveal();}
 function renderMenu(){
  if(!activeMenu)return;const v=options?.get()||{};menu.replaceChildren();menu.style.maxHeight=Math.max(72,panel.clientHeight-bar.offsetHeight-14)+'px';
  const choose=(label,on,run,disabled=false)=>{const b=button(label,run,'fmVideoMenuChoice'+(on?' active':''));b.type='button';b.disabled=disabled;b.setAttribute('aria-pressed',String(on));return b;};
  const setting=(key,value)=>{options.change(key,value);if(activeMenu)renderMenu();syncBar();};
  function toggle(label,key,on,value){const b=button('',()=>setting(key,value),'fmVideoMenuToggle');b.type='button';b.setAttribute('role','switch');b.setAttribute('aria-label',label);b.setAttribute('aria-checked',String(on));b.append(el('span',label),el('i',undefined,'fmVideoSwitch'));menu.append(b);}
  function group(title,key,choices,current){const section=el('section',undefined,'fmVideoMenuSection');section.append(el('strong',title));const chips=el('div',undefined,'fmVideoMenuChips');for(const [value,label,disabled] of choices)chips.append(choose(label,value===current,()=>setting(key,value),!!disabled));section.append(chips);menu.append(section);}
  if(activeMenu==='quality'){
   for(const q of ['original','1440','1080','720','480','360','auto'])menu.append(choose(qualityLabels[q],v.quality===q,()=>{closeMenu();options.change('quality',q);syncBar();}));
  }else if(activeMenu==='speed'){
   for(const rate of [2,1.5,1.25,1,.75,.5])menu.append(choose(rateLabel(rate),Math.abs(player.playbackRate-rate)<.001,()=>{cancelAllBoost();try{player.playbackRate=rate;}catch(_){}closeMenu();syncBar();reveal();}));
  }else if(activeMenu==='volume'){
   menu.append(volumeValue,volume);syncVolume();
  }else if(activeMenu==='settings'){
   toggle('镜像画面','mirror',v.mirror,!v.mirror);toggle('单集循环','loop',v.loop==='single',v.loop==='single'?'none':'single');toggle('列表循环','loop',v.loop==='list',v.loop==='list'?'none':'list');
   const more=button('更多播放设置 ›',()=>showMenu('more'),'fmVideoMenuChoice');more.type='button';menu.append(more);
  }else if(activeMenu==='more'){
   const head=button('‹ 播放设置',()=>showMenu('settings'),'fmVideoMenuBack');head.type='button';menu.append(head);
   group('播放方式','autoNext',[[true,'自动切集'],[false,'播完暂停']],v.autoNext);
   group('视频比例','ratio',[['auto','自动'],['4:3','4:3'],['16:9','16:9']],v.ratio);
   group('播放策略','codec',[['default','默认'],['av1','AV1',!options.codecSupported('av1')],['hevc','HEVC',!options.codecSupported('hevc')],['avc','AVC',!options.codecSupported('avc')]],v.codec);
   group('音量均衡','normalize',[['standard','标准'],['dynamic','高动态'],['off','关闭']],v.normalize);
   toggle('显示缓冲进度','buffer',v.buffer,!v.buffer);
   if(Array.isArray(v.audioTracks)&&v.audioTracks.length>1)group('音轨','audioTrack',v.audioTracks.map(t=>[String(t.index),'音轨 '+(t.index+1)+' '+String(t.codec||'').toUpperCase()]),v.audioTrack);
   if(options.inspectAudio){const inspect=button('检测音轨',()=>options.inspectAudio(),'fmVideoMenuChoice');inspect.type='button';menu.append(inspect);}
   if(options.audioRepair){const repair=button('声音兼容 / 快速修复',()=>{closeMenu();options.audioRepair();},'fmVideoMenuChoice');repair.type='button';menu.append(repair);}
  }else if(activeMenu==='list'){
   menu.append(el('strong','播放列表 · '+v.queue.length+' 项'));
   const pages=Math.max(1,Math.ceil(v.queue.length/80));playlistPage=Math.max(0,Math.min(pages-1,playlistPage));const offset=playlistPage*80;
   v.queue.slice(offset,offset+80).forEach((item,j)=>{const i=offset+j,b=choose((i+1)+'. '+item.name,i===v.index,()=>{closeMenu();options.select(i);syncBar();});b.title=item.name;b.classList.add('fmVideoPlaylistItem');menu.append(b);});
   if(pages>1){const nav=el('div',undefined,'fmVideoMenuChips');nav.append(choose('上一页',false,()=>{playlistPage--;renderMenu();},playlistPage===0),el('small',(playlistPage+1)+' / '+pages),choose('下一页',false,()=>{playlistPage++;renderMenu();},playlistPage>=pages-1));menu.append(nav);}
  }
  placeMenu();
 }
 function stamp(n){if(!Number.isFinite(n)||n<0)n=0;n=Math.floor(n);return (n>=3600?Math.floor(n/3600)+':':'')+String(Math.floor(n/60)%60).padStart(2,'0')+':'+String(n%60).padStart(2,'0');}
 function seekWindow(){const v=options?.get()||{};return fmVideoSeekWindow(player,!!v.bufferedStream,v.streamDuration,v.streamOffset||0);}
 function logicalTime(){const v=options?.get()||{};return Number.isFinite(v.pendingStreamTime)?v.pendingStreamTime:(Number(player.currentTime)||0)+(v.streamOffset||0);}
 function duration(){return seekWindow().end;}
 function validDuration(){return duration()>0;}
 function syncProgress(){
  const win=seekWindow(),ready=win.end>win.start,span=win.end-win.start,time=Math.max(win.start,Math.min(win.end,scrubbing?Number(timeline.value):logicalTime()));
  timeline.disabled=!ready;timeline.min=String(win.start);timeline.max=String(ready?win.end:win.start+1);if(!scrubbing)timeline.value=String(time);
  const cached=fmVideoBufferedEnd(player)+(options?.get().streamOffset||0);
  timeline.style.setProperty('--fm-played',(ready?(time-win.start)/span*100:0)+'%');timeline.style.setProperty('--fm-buffered',(ready&&(!options||options.get().buffer)?Math.max(0,Math.min(100,(cached-win.start)/span*100)):0)+'%');
  const ending=ready?stamp(win.end):'--:--';clock.textContent=stamp(logicalTime())+' / '+ending;timeline.setAttribute('aria-valuetext',stamp(logicalTime())+' / '+(win.live&&!win.total?'缓存至 '+ending:ending));timeline.title=win.live?'已缓存区间直接跳转，其他位置重新读取':'当前前方已缓冲 '+Math.floor(Math.max(0,cached-logicalTime()))+' 秒';
 }
 function textTracks(){return Array.from(player.textTracks||[]).filter(t=>['captions','subtitles'].includes(t.kind));}
 function syncCaptions(){
  const tracks=textTracks(),names=tracks.map(t=>t.label||t.language||'字幕'),key=JSON.stringify(names);
  if(captions.dataset.trackKey!==key){captions.dataset.trackKey=key;captions.replaceChildren();const off=el('option','字幕关闭');off.value='off';captions.append(off);names.forEach((name,i)=>{const o=el('option',name);o.value=String(i);captions.append(o);});}
  captions.hidden=!tracks.length;const selected=tracks.findIndex(t=>t.mode==='showing');captions.value=selected<0?'off':String(selected);
 }
 function syncBar(){
  syncProgress();icon(barPlay,player.paused?'play':'pause',player.paused?'播放视频':'暂停视频');panel.classList.toggle('fmVideoPaused',player.paused);
  syncVolume();
  const rate=Number(player.playbackRate)||1;speed.textContent=rate===1?'倍速':rateLabel(rate);speed.title='播放倍速 '+rateLabel(rate);
  const height=player.videoHeight;resolution.hidden=!!options||!height;resolution.textContent=height?height+'P':'';
  if(options){const v=options.get();qualityButton.textContent=height?height+'P':(['auto','original'].includes(v.quality)?qualityLabels[v.quality]:v.quality+'P');qualityButton.title='清晰度：'+qualityLabels[v.quality];nextButton.hidden=v.queue.length<2;nextButton.disabled=v.index>=v.queue.length-1&&v.loop!=='list';}
  syncCaptions();icon(bottomFull,isFull()?'exit':'full',isFull()?'退出播放器全屏':'播放器全屏');
 }
 timeline.addEventListener('pointerdown',()=>{cancelAllBoost();scrubbing=true;reveal();});
 timeline.addEventListener('input',()=>{scrubbing=true;syncProgress();reveal();});
 timeline.addEventListener('change',()=>{const target=Number(timeline.value);scrubbing=false;seekTo(target);syncProgress();});
 for(const type of ['pointercancel','blur'])timeline.addEventListener(type,()=>{scrubbing=false;syncProgress();});
 function syncVolume(){
  const audible=options?.audioElement?.()||player,silent=audible.muted||audible.volume===0,percent=Math.round((audible.muted?0:audible.volume)*100);
  icon(mute,silent?'muted':'volume','音量控制');mute.title='音量 '+percent+'%';volume.value=String(percent/100);volume.style.setProperty('--fm-played',percent+'%');
  volumeValue.textContent=String(percent);volumeValue.setAttribute('aria-label',silent?'取消静音':'静音');volumeValue.title=silent?'点击取消静音':'点击静音';
 }
 function toggleMute(){const audible=options?.audioElement?.()||player;try{audible.muted=!audible.muted;if(!audible.muted&&audible.volume===0)audible.volume=.5;}catch(_){}syncVolume();reveal();}
 function delayHoverClose(){clearTimeout(volumeHoverTimer);if(activeMenu&&hoverOpened&&!volumeDragging)volumeHoverTimer=setTimeout(()=>{if(activeMenu&&hoverOpened&&!volumeDragging)closeMenu();},350);}
 for(const [anchor,type] of [[qualityButton,'quality'],[speed,'speed'],[settingButton,'settings'],[listButton,'list'],[mute,'volume']]){
  anchor.addEventListener('pointerenter',e=>{if(!mobile&&e.pointerType==='mouse'&&!locked){clearTimeout(volumeHoverTimer);showMenu(type,true);}});
  anchor.addEventListener('pointerleave',e=>{if(!mobile&&e.pointerType==='mouse')delayHoverClose();});
 }
 menu.addEventListener('pointerenter',()=>clearTimeout(volumeHoverTimer));menu.addEventListener('pointerleave',e=>{if(!mobile&&e.pointerType==='mouse')delayHoverClose();});
 volume.addEventListener('pointerdown',()=>{volumeDragging=true;clearTimeout(volumeHoverTimer);});for(const event of ['pointerup','pointercancel','blur'])volume.addEventListener(event,()=>{volumeDragging=false;});
 volume.addEventListener('input',()=>{const audible=options?.audioElement?.()||player;try{audible.volume=Number(volume.value);audible.muted=audible.volume===0;}catch(_){feedback('当前设备请使用系统音量键');}syncVolume();reveal();});
 captions.addEventListener('change',()=>{textTracks().forEach((t,i)=>{t.mode=String(i)===captions.value?'showing':'disabled';});syncCaptions();reveal();});
 function syncLocks(){const control=lock,label=locked?'解锁视频':'锁定视频';control.setAttribute('aria-label',label);control.setAttribute('aria-pressed',String(locked));control.title=label;const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.8');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');path.setAttribute('d','M5 11h14a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1z M12 15v2 '+(locked?'M7 11V7a5 5 0 0 1 10 0v4':'M7 11V7a5 5 0 0 1 9.5-2'));svg.append(path);control.replaceChildren(svg);}
 function toggleLock(){if(disposed||!mobile)return;setLocked(!locked);}
 function setLocked(value){if(locked===value)return;cancelAllBoost();closeMenu();locked=value;hideControls();panel.classList.toggle('fmVideoLocked',locked);if(locked){priorControls=player.controls;priorTabIndex=player.getAttribute('tabindex');player.controls=false;player.setAttribute('tabindex','-1');touch.setAttribute('tabindex','0');bar.inert=true;touch.setAttribute('aria-label','视频已锁定，轻点画面显示解锁按钮');}else{player.controls=priorControls;if(priorTabIndex===null)player.removeAttribute('tabindex');else player.setAttribute('tabindex',priorTabIndex);touch.setAttribute('tabindex','0');bar.inert=false;touch.setAttribute('aria-label','视频画面，点击显示控制，双击左侧快退15秒，双击右侧快进15秒，播放时长按2倍速');}syncLocks();onLockChange(locked);if(!disposed){reveal();feedback(locked?'已锁定 · 轻点画面显示解锁按钮':'已解锁');}}
 function hideControls(){clearTimeout(timer);timer=0;panel.classList.remove('fmVideoControlsVisible');}
 function reveal(){if(disposed||boost||keyboardBoost)return;panel.classList.add('fmVideoControlsVisible');clearTimeout(timer);timer=setTimeout(hideControls,3500);}
 function feedback(message){hint.textContent=message;hint.classList.add('visible');clearTimeout(feedbackTimer);feedbackTimer=setTimeout(()=>{if(!boost&&!keyboardBoost)hint.classList.remove('visible');},1000);}
 function seekTo(target){
  if(locked||disposed)return null;reveal();if(!validDuration()||player.readyState<1||!Number.isFinite(target)){feedback('视频尚未就绪');return null;}
  const window=seekWindow(),offset=options?.get().streamOffset||0;if(window.live){target=Math.max(0,window.total?Math.min(Math.max(0,window.end-.1),target):target);}else target=Math.max(window.start,Math.min(window.end,target));const ranges=window.live&&!options?.get().streamNative?player.buffered:player.seekable;
  if(!ranges.length||!Array.from({length:ranges.length},(_,i)=>[ranges.start(i),ranges.end(i)]).some(([a,b])=>target-offset>=a-.05&&target-offset<=b+.05)){
   feedback(window.live?'正在定位播放位置…':'当前源不支持该位置跳转');return onSeekUnavailable(target)===true?target:null;
  }
  try{player.currentTime=Math.max(0,target-offset);return target;}catch(_){feedback('当前源无法跳转');onSeekUnavailable(target);return null;}
 }
 function seek(delta){
  if(seekTo(logicalTime()+delta)===null)return false;
  const now=Date.now();accumulated=now-feedbackAt<1000&&Math.sign(accumulated)===Math.sign(delta)?accumulated+delta:delta;feedbackAt=now;feedback((accumulated>0?'+':'')+accumulated+' 秒');syncProgress();return true;
 }
 function togglePlay(){if(locked||disposed)return;reveal();if(player.paused)player.play().catch(()=>{});else player.pause();}
 function fullElement(){return document.fullscreenElement||document.webkitFullscreenElement;}
 function isFull(){return fullElement()===panel||fullElement()===player||!!player.webkitDisplayingFullscreen;}
 async function toggleFull(){
  if(locked||disposed)return;cancelAllBoost();
  try{if(isFull()){
    if(fullElement())await (document.exitFullscreen||document.webkitExitFullscreen).call(document);
    else if(player.webkitExitFullscreen)player.webkitExitFullscreen();
   }else if(panel.requestFullscreen)await panel.requestFullscreen();
   else if(panel.webkitRequestFullscreen)await panel.webkitRequestFullscreen();
   else if(player.webkitEnterFullscreen){player.controls=true;player.webkitEnterFullscreen();}
   else feedback('当前浏览器不支持全屏');
  }catch(_){if(!isFull()&&player.webkitEnterFullscreen){try{player.controls=true;player.webkitEnterFullscreen();return;}catch(_){player.controls=false;}}feedback('当前浏览器不支持全屏');}
 }
 let keyboardBoost=false;
 const spaceKeys=fmMediaSpaceKeys(player,{toggle:togglePlay,onBoost:active=>{
  keyboardBoost=active;
  if(active){hideControls();feedback('2× 倍速播放');clearTimeout(feedbackTimer);}
  else{clearTimeout(feedbackTimer);hint.classList.remove('visible');}
 }});
 function cancelAllBoost(){lastTap=seekChain=null;stopBoost();spaceKeys.cancel();}

 const HOLD_MS=450,MOVE_LIMIT=14,DOUBLE_MS=450,CHAIN_MS=1000;
 function stopBoost(){
  clearTimeout(holdTimer);holdTimer=0;const active=press;press=null;
  if(boost){boost=false;try{player.playbackRate=originalRate;}catch(_){}clearTimeout(feedbackTimer);hint.classList.remove('visible');}
  if(active){try{if(touch.hasPointerCapture(active.id))touch.releasePointerCapture(active.id);}catch(_){}}
 }
 function suppress(e){if(e.cancelable)e.preventDefault();}
 function down(e){
  if(disposed||e.button!==0)return;
  if(activeMenu){lastTap=seekChain=null;closeMenu();suppress(e);return;}
  spaceKeys.cancel();suppress(e);
  if(!e.isPrimary||press){lastTap=seekChain=null;stopBoost();return;}
  touch.focus({preventScroll:true});press={id:e.pointerId,x:e.clientX,y:e.clientY,started:performance.now(),held:false};
  try{touch.setPointerCapture(e.pointerId);}catch(_){}
  const active=press;
  holdTimer=setTimeout(()=>{
   if(press!==active||disposed)return;
   active.held=true;lastTap=seekChain=null;
   if(locked||player.paused||player.readyState<2)return;
   hideControls();originalRate=player.playbackRate;
   try{player.playbackRate=2;boost=true;feedback('2× 倍速播放');clearTimeout(feedbackTimer);}catch(_){}
  },HOLD_MS);
 }
 function moved(e){return Math.hypot(e.clientX-press.x,e.clientY-press.y)>MOVE_LIMIT;}
 function move(e){if(press&&press.id===e.pointerId&&moved(e)){lastTap=seekChain=null;suppress(e);stopBoost();}}
 function up(e){
  if(!press||press.id!==e.pointerId)return;
  suppress(e);
  const now=performance.now(),tap=!press.held&&!moved(e)&&now-press.started<HOLD_MS;
  stopBoost();if(!tap){lastTap=seekChain=null;return;}
  reveal();if(locked){lastTap=seekChain=null;return;}
  const rect=touch.getBoundingClientRect();if(!rect.width){lastTap=seekChain=null;return;}
  const side=e.clientX<rect.left+rect.width/2?-1:1,type=e.pointerType||'';
  const prior=lastTap,near=prior&&Math.hypot(e.clientX-prior.x,e.clientY-prior.y)<=(type==='touch'?72:40);
  const chained=seekChain&&now-seekChain.at<=CHAIN_MS&&seekChain.side===side&&seekChain.type===type;
  if(chained||prior&&now-prior.at<=DOUBLE_MS&&prior.side===side&&prior.type===type&&near){lastTap=null;seekChain=seek(side*15)?{at:now,side,type}:null;}
  else{seekChain=null;lastTap={at:now,x:e.clientX,y:e.clientY,side,type};}
 }
 function cancel(e){if(e?.type==='lostpointercapture'&&!press)return;if(e?.pointerId!==undefined&&press&&e.pointerId!==press.id)return;lastTap=seekChain=null;if(e?.pointerId!==undefined)stopBoost();else cancelAllBoost();}
 function fullChange(){cancelAllBoost();const active=isFull(),native=fullElement()===player||!!player.webkitDisplayingFullscreen;player.controls=!!native&&!locked;bottomFull.setAttribute('aria-pressed',String(active));syncBar();if(fullElement()===panel){touch.focus({preventScroll:true});reveal();}else if(native){player.focus({preventScroll:true});}else reveal();}
 function swallowClick(e){suppress(e);e.stopPropagation();}
 function key(e){
  const dialog=panel.closest('dialog'),full=fullElement();
  if(disposed||e.defaultPrevented||e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;
  if(dialog&&(!dialog.open||dialog.dataset.mediaMinimized==='true'))return;
  if(full?!panel.contains(full)&&!full.contains(panel):player.webkitDisplayingFullscreen?false:dialog?dialog!==Array.from(document.querySelectorAll('dialog[open]')).at(-1):!panel.contains(e.target))return;
  if(e.key==='Escape'&&activeMenu){e.preventDefault();e.stopPropagation();closeMenu();touch.focus({preventScroll:true});return;}
  if(e.target.isContentEditable||e.target.closest?.('input,select,textarea,.fmVideoMenu'))return;
  if(e.target.closest?.('.fmVideoLock')&&!['ArrowLeft','ArrowRight'].includes(e.key))return;
  if(e.target===touch&&e.key==='Enter'){e.preventDefault();reveal();return;}
  if(locked){if(e.target===touch&&e.key===' '){e.preventDefault();reveal();return;}if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown',' ','Enter','Home','End','k','j','l','f','m'].includes(e.key)){e.preventDefault();e.stopPropagation();}return;}
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){lastTap=seekChain=null;e.preventDefault();e.stopImmediatePropagation();seek(e.key==='ArrowLeft'?-15:15);}
  else if(e.code==='Space'||e.key===' '||e.key==='Spacebar'){lastTap=seekChain=null;stopBoost();spaceKeys.down(e);}
 }
 const keyUp=e=>spaceKeys.up(e);
 const onState=()=>{if(player.paused)cancelAllBoost();syncBar();};
 const hoverMove=e=>{if(isFull()&&e.pointerType==='mouse'&&!press&&!locked&&!boost&&!keyboardBoost)reveal();};
 touch.setAttribute('tabindex','0');touch.setAttribute('aria-label','视频画面，点击显示控制，双击左侧快退15秒，双击右侧快进15秒，播放时长按2倍速');
 touch.setAttribute('role','button');
 touch.addEventListener('pointerdown',down);touch.addEventListener('pointermove',move);touch.addEventListener('pointerup',up);touch.addEventListener('pointercancel',cancel);touch.addEventListener('lostpointercapture',cancel);
 // Pointer-up is the only pointer tap path. Never treat the synthetic click after a hold as a tap.
 touch.addEventListener('click',swallowClick);touch.addEventListener('dblclick',swallowClick);
 for(const type of ['contextmenu','selectstart','dragstart'])panel.addEventListener(type,suppress);
 for(const type of ['touchstart','touchmove'])touch.addEventListener(type,suppress,{passive:false});
 window.addEventListener('keydown',key,true);window.addEventListener('keyup',keyUp,true);syncLocks();window.addEventListener('pointerup',up,true);window.addEventListener('pointercancel',cancel,true);window.addEventListener('blur',cancel);document.addEventListener('visibilitychange',cancel);document.addEventListener('fullscreenchange',fullChange);document.addEventListener('webkitfullscreenchange',fullChange);player.addEventListener('webkitbeginfullscreen',fullChange);player.addEventListener('webkitendfullscreen',fullChange);
 player.addEventListener('pause',onState);player.addEventListener('play',onState);player.addEventListener('emptied',cancel);
 const barEvents=['timeupdate','durationchange','loadedmetadata','progress','volumechange','ratechange','ended','emptied','seeked'];for(const event of barEvents)player.addEventListener(event,syncBar);for(const event of ['addtrack','removetrack','change'])player.textTracks?.addEventListener?.(event,syncCaptions);panel.addEventListener('pointermove',hoverMove);window.addEventListener('resize',placeMenu);syncBar();
 return {seek,reveal,refresh(){syncBar();if(activeMenu)renderMenu();},cancelBoost:cancelAllBoost,dispose(){disposed=true;closeMenu();setLocked(false);cancelAllBoost();hideControls();clearTimeout(feedbackTimer);hint.classList.remove('visible');window.removeEventListener('keydown',key,true);window.removeEventListener('keyup',keyUp,true);window.removeEventListener('pointerup',up,true);window.removeEventListener('pointercancel',cancel,true);window.removeEventListener('blur',cancel);document.removeEventListener('visibilitychange',cancel);document.removeEventListener('fullscreenchange',fullChange);document.removeEventListener('webkitfullscreenchange',fullChange);player.removeEventListener('webkitbeginfullscreen',fullChange);player.removeEventListener('webkitendfullscreen',fullChange);for(const type of ['contextmenu','selectstart','dragstart'])panel.removeEventListener(type,suppress);for(const type of ['touchstart','touchmove'])touch.removeEventListener(type,suppress);player.removeEventListener('pause',onState);player.removeEventListener('play',onState);player.removeEventListener('emptied',cancel);for(const event of barEvents)player.removeEventListener(event,syncBar);for(const event of ['addtrack','removetrack','change'])player.textTracks?.removeEventListener?.(event,syncCaptions);panel.removeEventListener('pointermove',hoverMove);window.removeEventListener('resize',placeMenu);}};
}
// Native media remains native (no forced demuxing). For fragmented compatibility
// streams, Media Source Extensions let us bound the buffered timeline and seek
// decoded fragments rather than relying on an unseekable HTTP response.
function fmVideoBufferedEnd(player){
 const t=Number(player.currentTime)||0;let end=t;
 try{for(let i=0;i<player.buffered.length;i++){if((player.buffered.start(i)<=t+.25||t===0&&i===0)&&player.buffered.end(i)>=t-.25){end=player.buffered.end(i);break;}}}catch(_){}
 return end;
}
function fmVideoSeekWindow(player,live=false,total=0,offset=0){
 if(!live){const end=Number.isFinite(player.duration)&&player.duration>0?player.duration:0;return {start:0,end,live:false};}
 if(Number.isFinite(total)&&total>0)return {start:0,end:total,live:true,total:true};
 try{
  const r=player.buffered,t=Number(player.currentTime)||0;
  for(let i=0;i<r.length;i++)if(r.start(i)<=t+.25&&r.end(i)>=t-.25)return {start:r.start(i)+offset,end:r.end(i)+offset,live:true};
  if(r.length)return {start:r.start(0)+offset,end:r.end(0)+offset,live:true};
 }catch(_){}
 return {start:0,end:0,live:true};
}
function fmVideoMp4Mime(bytes){
 // Inspect the complete initialization moov; never scan arbitrary mdat data.
 const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
 const tag=i=>String.fromCharCode(...bytes.subarray(i,i+4));
 for(let p=0;p+8<=bytes.length;){
  let n=v.getUint32(p),h=8;if(n===1){if(p+16>bytes.length)return null;n=v.getUint32(p+8)*4294967296+v.getUint32(p+12);h=16;}
  if(n<h||p+n>bytes.length)return null;
  if(tag(p+4)==='moov'){
   let video='',audio=false,hevc='hvc1';
   for(let i=p+h+4;i+8<=p+n;i++){
    const t=tag(i);if(t==='hev1')hevc='hev1';
    if(t==='mp4a')audio=true;
    const size=v.getUint32(i-4);if(size<8||i-4+size>p+n)continue;
    if(t==='avcC'&&size>=12&&bytes[i+4]===1)video='avc1.'+Array.from(bytes.subarray(i+5,i+8),x=>x.toString(16).padStart(2,'0')).join('');
    if(t==='hvcC'&&size>=21&&bytes[i+4]===1){
     const profile=bytes[i+5],spaces=['','A','B','C'],compat=v.getUint32(i+6);let reversed=0;
     for(let k=0;k<32;k++)reversed=(reversed*2+((compat>>>k)&1))>>>0;
     const constraints=Array.from(bytes.subarray(i+10,i+16));while(constraints.length&&constraints.at(-1)===0)constraints.pop();
     video=hevc+'.'+spaces[profile>>>6]+(profile&31)+'.'+reversed.toString(16)+'.'+(profile&32?'H':'L')+bytes[i+16]+constraints.map(x=>'.'+x.toString(16).padStart(2,'0')).join('');
    }
   }
   if(!video)throw Error('unsupported MP4 video sample entry');
   return 'video/mp4; codecs="'+video+(audio?', mp4a.40.2':'')+'"';
  }
  p+=n;
 }
 return null;
}
function fmVideoStreamBuffer(player,path,codec,onFailure,offset=0,total=0,onReady=()=>{},onEncoder=()=>{}){
 const ms=new MediaSource(),url=URL.createObjectURL(ms);
 let disposed=false,sb=null,mimeType='',active=null,serial=Promise.resolve(),lastProgress=0;
 const FORWARD=180,BACKWARD=180;
 function setDuration(value){if(Number.isFinite(value)&&value>0)total=value;if(total>0&&sb&&!sb.updating&&ms.readyState==='open'&&(!Number.isFinite(ms.duration)||ms.duration<total))try{ms.duration=total;}catch(_){}}
 function cancel(job){if(!job)return;job.controller.abort();job.reader?.cancel().catch(()=>{});}
 function fail(){const job=active;if(!disposed&&job&&!job.failed){job.failed=true;job.onFailure();}}
 function dispose(){if(disposed)return;disposed=true;cancel(active);URL.revokeObjectURL(url);}
 function delay(){return new Promise(resolve=>setTimeout(resolve,100));}
 function current(job){return !disposed&&active===job&&!job.controller.signal.aborted;}
 function update(job,run){
  const signal=job.controller.signal;
  if(!current(job)||!sb||ms.readyState!=='open')return Promise.reject(Error('media closed'));
  return new Promise((resolve,reject)=>{
   const cleanup=()=>{sb.removeEventListener('updateend',done);sb.removeEventListener('error',error);sb.removeEventListener('abort',error);signal.removeEventListener('abort',error);};
   const done=()=>{cleanup();resolve();},error=()=>{cleanup();reject(Error('media buffer failed'));};
   sb.addEventListener('updateend',done,{once:true});sb.addEventListener('error',error,{once:true});sb.addEventListener('abort',error,{once:true});signal.addEventListener('abort',error,{once:true});
   try{run();}catch(e){cleanup();reject(e);}
  });
 }
 function at(time){
  if(!sb)return null;
  for(let i=0;i<sb.buffered.length;i++){const a=sb.buffered.start(i),b=sb.buffered.end(i);if(a<=time+.25&&b>=time-.05)return {start:a,end:b};}
  return null;
 }
 function center(job){return job.positioned?player.currentTime:job.offset;}
 async function prune(job,pressure=false,retarget=false){
  const t=center(job),old=t-(pressure?45:BACKWARD);
  if(old>0&&sb.buffered.length&&old-sb.buffered.start(0)>(pressure?.5:5))await update(job,()=>sb.remove(0,old));
  if(retarget&&sb.buffered.length){const end=sb.buffered.end(sb.buffered.length-1),limit=t+FORWARD;if(end>limit+1)await update(job,()=>sb.remove(limit,end));}
 }
 async function capacity(job){
  while(current(job)){
   await prune(job);if(!job.positioned||(at(center(job))?.end||center(job))-center(job)<FORWARD-1)return;await delay();
  }
 }
 async function append(job,bytes){
  while(current(job)){
   await capacity(job);if(!current(job))return;
   try{
    await update(job,()=>sb.appendBuffer(bytes));setDuration(total);
    if(!job.positioned){let near=at(job.offset);if(!near){for(let i=0;i<sb.buffered.length;i++){const a=sb.buffered.start(i),b=sb.buffered.end(i);if(a>=job.offset&&(!job.retarget||a<=job.offset+3)){near={start:a,end:b};break;}}}if(near&&near.end>Math.max(job.offset,near.start)+.05){
      job.positioned=true;if(job.offset>0||job.retarget)try{player.currentTime=Math.max(job.offset,near.start);}catch(_){}
      job.onReady();
    }}
    if(Date.now()-lastProgress>350){lastProgress=Date.now();player.dispatchEvent(new Event('progress'));}return;
   }catch(e){if(e.name!=='QuotaExceededError')throw e;await prune(job,true);await delay();}
  }
 }
 async function run(job){
  try{
   if(!current(job))return;
   // Reset only the partial parser state of the previous request, not the
   // SourceBuffer itself. Complete cached frames survive a new input seek.
   if(sb&&job.retarget){
    if(sb.updating)sb.abort();else try{sb.abort();}catch(_){}
    await prune(job,false,true);
   }
   const res=await fetch(job.path,{signal:job.controller.signal,cache:'no-store'});if(!res.ok||!res.body)throw Error('stream unavailable');
   if(current(job))onEncoder(res.headers.get('X-IPSync-Video-Encoder')||'');
   job.reader=res.body.getReader();
   let mime,first=null;
   if(codec==='default'||codec==='av1')mime='video/webm; codecs="'+(codec==='av1'?'av01.0.05M.08':'vp8')+', opus"';
   else{
    first=new Uint8Array(0);
    while(!mime&&current(job)){
     const {done,value}=await job.reader.read();if(done)throw Error('missing MP4 initialization');
     const joined=new Uint8Array(first.length+value.length);joined.set(first);joined.set(value,first.length);first=joined;
     mime=fmVideoMp4Mime(first);if(!mime&&first.length>4*1024*1024)throw Error('oversized MP4 initialization');
    }
   }
   if(!current(job))return;if(!MediaSource.isTypeSupported(mime))throw Error('unsupported stream codec');
   if(!sb){sb=ms.addSourceBuffer(mime);mimeType=mime;}
   else if(mimeType!==mime)throw Error('stream codec changed');
   sb.timestampOffset=job.offset;setDuration(total);
   if(first)await append(job,first);
   while(current(job)){
    await capacity(job);if(!current(job))return;
    const {done,value}=await job.reader.read();if(done)break;
    for(let off=0;off<value.length&&current(job);off+=64*1024)await append(job,value.subarray(off,off+64*1024));
   }
   if(current(job)&&!job.positioned)throw Error('stream did not return playable frames');
   if(current(job)&&ms.readyState==='open')ms.endOfStream();
  }catch(_){if(current(job))fail();}
 }
 function begin(path,offset,onReady,onFailure,retarget=false){
  cancel(active);
  const job={path,offset,onReady,onFailure,retarget,positioned:false,failed:false,controller:new AbortController(),reader:null};
  active=job;serial=serial.catch(()=>{}).then(()=>run(job));
 }
 function retarget(path,offset,duration,onReady,onFailure){
  if(disposed||!sb||ms.readyState!=='open')return false;
  setDuration(duration);begin(path,offset,onReady,onFailure,true);return true;
 }
 ms.addEventListener('sourceopen',()=>{if(!disposed&&!active)begin(path,offset,onReady,onFailure);},{once:true});
 return {url,dispose,fail,setDuration,retarget};
}
function fmMediaPreview(item,scope,items=[]){
 const kind=fmMediaKind(item.name);if(!kind||item.directory)return;if(kind==='audio')return fmQueueAudio([item],scope,true);
 const queue=[],seen=new Set(),parent=String(item.path).split('/').slice(0,-1).join('/');
 for(const entry of Array.isArray(items)?items:[]){if(!entry.directory&&fmMediaKind(entry.name)==='video'&&entry.path.split('/').slice(0,-1).join('/')===parent&&!seen.has(entry.path)){seen.add(entry.path);queue.push({...entry});}}
 if(!seen.has(item.path))queue.unshift({...item});
 let index=queue.findIndex(e=>e.path===item.path);item=queue[index];
 const defaults=readSystemPreferences(),prefs=videoPreferences(uiPreference('fm.video.settings',{}));
 if(prefs.loop==='list')prefs.autoNext=true;
 let quality=defaults.videoDefaultQuality,codec='default',normalize='off',audioTrack='0',audioTracks=[],inspectPromise=null,audioTried=false,audioBaseline=null,compatMethod='normal',outputCodec='default',fallbackNote='',actualContainer='',formatChecked=false,actualEncoder='',preserveTsOriginal=false;
 const windowsDesktop=window.ipSyncDesktopNavigation===true;
 const {d,body,footer}=editorModal('视频预览',item.name,true,'fmMediaDialog fmVisualDialog'),player=el('video');
 body.classList.add('fmVisualBody');footer.classList.add('fmVisualFooter');
 player.controls=true;player.preload='auto';player.playsInline=true;player.className='fmMediaPlayer';
 const panel=el('div',undefined,'fmMediaStage video'),status=el('p','正在读取媒体信息…','fmMediaStatus muted'),stageStatus=el('span','','fmVideoStageStatus');stageStatus.hidden=true;stageStatus.setAttribute('role','status');panel.append(player,stageStatus);
 const name=el('strong',item.name,'fmImageName');name.title=item.path;body.append(name,panel,status);
 let params,url;function source(){params=new URLSearchParams();for(const k of ['service','profile_id','owner','repo','branch'])if(scope[k]!=null)params.set(k,scope[k]);params.set('path',item.path);if(scope.service==='netdisk'&&item.id!=null)params.set('item_id',String(item.id));url='/api/storage/media?'+params.toString();}
 source();
 let id='',mode='native',closed=false,busy=false,attempted=false,generation=0,timer=0,directTimer=0,seekTimer=0,restoreTarget=null,route='',routeKey='',routeAbort=null,liveCompat=false,streamBuffer=null,relayBuffer='',lastBufferReport=0,streamPath='',streamDuration=0,streamOffset=0,streamEpoch=0,durationTimer=0,restartTimer=0,audioOnly=null,audioId='',audioEpoch=0,audioResume=false,audioOffset=0,audioRestartTimer=0;
 const routeSelect=fmPlaybackSelect(scope.service,()=>{const state=snapshot();if(quality!=='original')quality='auto';codec='default';normalize='off';attempted=quality==='original';audioTried=false;audioBaseline=null;inspectPromise=null;gestures.refresh();loadNative(state);});routeSelect.classList.add('fmVisualRoute');
 const request=fmCompatRequest();
 function release(){clearTimeout(timer);clearTimeout(durationTimer);clearTimeout(restartTimer);streamEpoch++;streamPath='';streamDuration=streamOffset=0;actualEncoder='';const audioCanceled=releaseAudio();if(streamBuffer){streamBuffer.dispose();streamBuffer=null;}relayBuffer='';const old=id;id='';return Promise.all([audioCanceled,old?request('cancel',{id:old}).catch(()=>{}):Promise.resolve()]);}
 function setStatus(message,error=false){status.textContent=message;status.classList.toggle('errorText',error);stageStatus.textContent=message;stageStatus.hidden=!(mode==='preparing'||error);stageStatus.classList.toggle('error',error);}
 function snapshot(){gestures.cancelBoost();const pending=restoreTarget?.seq===generation?restoreTarget:null;return {time:pending?.time??(Number.isFinite(player.currentTime)?player.currentTime+streamOffset:0),resume:pending?.resume??(!player.paused||audioResume),rate:pending?.rate??player.playbackRate,duration:streamDuration||(Number.isFinite(player.duration)?player.duration:0)};}
 function visual(){
  player.style.transform=prefs.mirror?'scaleX(-1)':'';
  if(prefs.ratio==='auto'){player.style.removeProperty('width');player.style.removeProperty('height');player.style.removeProperty('object-fit');return;}
  const ratio=prefs.ratio==='4:3'?4/3:16/9,w=panel.clientWidth,h=panel.clientHeight;
  if(w&&h){player.style.width=Math.min(w,h*ratio)+'px';player.style.height=Math.min(h,w/ratio)+'px';player.style.objectFit='fill';}
 }
 const visualObserver=typeof ResizeObserver==='function'?new ResizeObserver(visual):null;visualObserver?.observe(panel);visual();
 function codecSupported(v){
  if(v==='default')return true;
  const mime={avc:'video/mp4; codecs="avc1.4d401f"',hevc:'video/mp4; codecs="hvc1.1.6.L93.B0"',av1:'video/webm; codecs="av01.0.05M.08"'}[v];
  try{return !!mime&&!!player.canPlayType(mime);}catch(_){return false;}
 }
 function needsProfile(){return !['auto','original'].includes(quality)||codec!=='default'||normalize!=='off';}
 function hasTSSuffix(){return /\.(?:ts|m2ts|mts)$/i.test(item.name);}
 function isTS(){return actualContainer?actualContainer==='mpegts':hasTSSuffix()&&!/\.(?:mkv|webm|mp4|mov)\.(?:ts|m2ts|mts)$/i.test(item.name);}
 function mediaArgs(){return {...Object.fromEntries(params),...(actualContainer?{container:actualContainer}:{})};}
 async function recognize(seq){if(formatChecked||!hasTSSuffix())return;const controller=new AbortController(),limit=setTimeout(()=>controller.abort(),8000);try{const r=await api('/api/storage/compatible',{action:'format',...Object.fromEntries(params)},controller.signal);if(!closed&&seq===generation&&['matroska','webm','mov','mpegts'].includes(r.container))actualContainer=r.container;}catch(_){}finally{clearTimeout(limit);}if(!actualContainer&&!closed&&seq===generation){const suffix=item.name.match(/\.(mkv|webm|mp4|mov)\.(?:ts|m2ts|mts)$/i)?.[1]?.toLowerCase();actualContainer=({mkv:'matroska',webm:'webm',mp4:'mov',mov:'mov'})[suffix]||'';}if(!closed&&seq===generation)formatChecked=true;}
 function profileMethod(){return isTS()&&['netdisk','server','webdav'].includes(scope.service)?'stream':'normal';}
 function canConvert(method='normal'){return scope.service==='netdisk'||!(Number(item.size)>2*1024**3)||['server','webdav'].includes(scope.service)&&method!=='normal';}
 function quickMethod(){return codecSupported('avc')||windowsDesktop&&codecSupported('hevc')?'fast':'stream';}
 function retryFast(state){if(preserveTsOriginal){busy=false;mode='preparing';liveCompat=false;player.pause();player.removeAttribute('src');player.load();release();setStatus('当前 TS 视频编码不能原画转封装；请选择自动或其他清晰度进行兼容播放。',true);return;}prepare(state,'stream');}
 function releaseAudio(){
  clearTimeout(audioRestartTimer);audioEpoch++;const old=audioId;audioId='';audioResume=false;
  if(audioOnly){const audio=audioOnly;audioOnly=null;const muted=audio.muted,volume=audio.volume;audio.pause();audio.removeAttribute('src');audio.load();try{player.muted=muted;player.volume=volume;}catch(_){}}
  return old?request('cancel',{id:old}).catch(()=>{}):Promise.resolve();
 }
 function restartAudio(target,resume=!player.paused||audioResume){
  if(!audioOnly||!audioId)return;
  const audio=audioOnly;audioOffset=Math.max(0,Number(target)||0);audioResume=resume;
  audio.pause();if(!player.paused)player.pause();
  audio.src='/api/storage/compatible/'+audioId+'?start='+audioOffset.toFixed(3);audio.load();setStatus('正在定位独立音轨…');
 }
 function syncAudio(){
  if(!audioOnly||!audioId||audioOnly.readyState<2||closed||player.seeking||player.paused)return;
  const difference=player.currentTime-audioOffset-audioOnly.currentTime;
  if(Math.abs(difference)>1.2){
   const t=player.currentTime-audioOffset,r=audioOnly.buffered;
   if(t>=0&&Array.from({length:r.length},(_,i)=>[r.start(i),r.end(i)]).some(([a,b])=>t>=a&&t<b-.05)){try{audioOnly.currentTime=t;}catch(_){}}
   else{restartAudio(player.currentTime,true);return;}
  }
  try{audioOnly.playbackRate=Math.max(.25,Math.min(4,player.playbackRate+(Math.abs(difference)>.18?Math.sign(difference)*.04:0)));}catch(_){}
 }
 async function startAudioRepair(){
  if(closed||mode!=='native')return;
  const wasPlaying=!player.paused||audioResume,canceled=releaseAudio();const epoch=audioEpoch,seq=generation;
  setStatus('正在准备独立声音兼容，视频保持原画…');
  try{
   await canceled;if(closed||epoch!==audioEpoch||seq!==generation)return;
   let result=await request('prepare',{...mediaArgs(),method:'audio',audio_track:audioTrack},()=>!closed&&epoch===audioEpoch&&seq===generation);
   if(closed||epoch!==audioEpoch||seq!==generation){if(result.id)request('cancel',{id:result.id}).catch(()=>{});return;}
   audioId=result.id;
   while(result.state==='preparing'){await new Promise(r=>setTimeout(r,1000));if(closed||epoch!==audioEpoch||seq!==generation)return;result=await request('status',{id:audioId});}
   if(result.state!=='ready')throw Error(result.message||'声音兼容不可用');
   if(!result.streaming)throw Error('当前存储不支持独立音轨流式读取');
   const audio=el('audio');audio.preload='auto';audio.volume=player.volume;audio.muted=player.muted;audio.playbackRate=player.playbackRate;audioOnly=audio;player.muted=true;
   audio.addEventListener('volumechange',()=>{if(audioOnly===audio)gestures.refresh();});
   audio.addEventListener('canplay',()=>{if(audioOnly!==audio||closed||!audioResume)return;audioResume=false;Promise.all([player.play(),audio.play()]).catch(()=>setStatus('独立音轨已准备，请点击播放按钮恢复声音。'));});
   audio.addEventListener('error',()=>{if(audioOnly!==audio||closed)return;const resume=audioResume||!player.paused;releaseAudio();if(resume)player.play().catch(()=>{});setStatus('独立音轨解码失败，可以手动选择兼容播放。',true);});
   restartAudio(player.currentTime,!player.paused);gestures.refresh();
  }catch(e){if(!closed&&epoch===audioEpoch&&seq===generation){releaseAudio();if(wasPlaying&&player.paused)player.play().catch(()=>{});setStatus(e.message||'独立声音兼容失败，可手动尝试兼容播放。',true);}}
 }
 function pollStreamDuration(seq,job){
  clearTimeout(durationTimer);durationTimer=setTimeout(async()=>{try{
   const r=await request('status',{id:job});if(closed||seq!==generation||job!==id||!liveCompat)return;
   if(r.duration>0){streamDuration=r.duration;streamBuffer?.setDuration(streamDuration);gestures.refresh();}
   if(r.duration_pending)pollStreamDuration(seq,job);
  }catch(_){}},1500);
 }
 function openStream(target,state){
  if(!liveCompat||!streamPath||closed)return;
  const seq=generation,epoch=++streamEpoch;target=Math.max(0,Math.min(streamDuration>0?Math.max(0,streamDuration-.1):604800,Number(target)||0));
  const path=streamPath+'?start='+target.toFixed(3),existing=streamBuffer;let reused=false;streamOffset=0;
  restoreTarget={time:target,resume:state.resume,rate:state.rate||1,seq};player.pause();
  const ready=()=>{if(closed||seq!==generation||epoch!==streamEpoch)return;const pending=restoreTarget;restoreTarget=null;if(pending){try{player.playbackRate=pending.rate||state.rate||1;}catch(_){}if(pending.resume)player.play().catch(()=>{});}gestures.refresh();};
  const fallback=()=>{if(closed||seq!==generation||epoch!==streamEpoch)return;streamBuffer?.dispose();streamBuffer=null;streamOffset=target;restoreTarget={time:target,resume:state.resume,rate:state.rate||1,seq};setStatus('正在重新定位流式播放…');player.src=path;player.load();};
  const failed=()=>{if(closed||seq!==generation||epoch!==streamEpoch)return;
    if(reused){streamBuffer?.dispose();streamBuffer=null;openStream(target,state);return;}
    if(compatMethod==='fast'){retryFast({...state,time:target,duration:streamDuration});return;}fallback();};
  // A distant seek refreshes only the upstream fetch and parser. Keep the
  // existing media source and its backward/forward cached frames.
  if(existing?.retarget(path,target,streamDuration,ready,failed)){reused=true;gestures.refresh();return;}
  existing?.dispose();streamBuffer=null;player.removeAttribute('src');player.load();
  if(typeof MediaSource==='function'&&typeof ReadableStream==='function'){
   streamBuffer=fmVideoStreamBuffer(player,path,outputCodec,failed,target,streamDuration,ready,encoder=>{if(!closed&&seq===generation){actualEncoder=encoder;}});player.src=streamBuffer.url;
  }else fallback();
  gestures.refresh();
 }
 function restartStream(target){
  if(!liveCompat||!streamPath||closed)return;
  clearTimeout(restartTimer);const state=snapshot();restoreTarget={...state,time:target,seq:generation};setStatus('正在定位 '+fmFormatMediaDuration(target)+'…');
  restartTimer=setTimeout(()=>{
   if(closed||!liveCompat)return;
   if(streamBuffer&&Array.from({length:player.buffered.length},(_,i)=>[player.buffered.start(i),player.buffered.end(i)]).some(([a,b])=>a<=target&&target<b-.05)){
    restoreTarget=null;try{player.currentTime=target;}catch(_){openStream(target,state);return;}if(state.resume)player.play().catch(()=>{});gestures.refresh();return;
   }
   openStream(target,state);
  },80);
 }
 function inspectAudio(manual=false){
  if(closed)return Promise.resolve(null);if(inspectPromise)return inspectPromise;const seq=generation;
  const pending=request('inspect',mediaArgs()).then(r=>{if(closed||seq!==generation)return null;audioTracks=Array.isArray(r.audio_tracks)?r.audio_tracks.filter(t=>Number.isInteger(t.index)&&t.index>=0&&t.index<16):[];gestures.refresh();if(manual)setStatus(r.known?(audioTracks.length?'检测到 '+audioTracks.length+' 条音轨，可在更多播放设置中切换或启用声音兼容。':'未检测到音轨'):'暂无法检测音轨，可直接尝试声音兼容。');return r;}).catch(()=>{if(manual&&!closed&&seq===generation)setStatus('音轨检测不可用，可直接尝试声音兼容。');return null;}).finally(()=>{if(inspectPromise===pending)inspectPromise=null;});inspectPromise=pending;return pending;
 }
 function repairAudio(){if(closed)return;audioTried=true;if(mode==='native'&&!needsProfile()){startAudioRepair();return;}const state=snapshot();if(quality==='original')quality='auto';gestures.refresh();prepare(state,needsProfile()?profileMethod():quickMethod());}
 function watchAudio(){
  if(closed||mode!=='native'||!readSystemPreferences().videoAutoAudioRepair||audioOnly||quality!=='auto'||player.paused||player.muted||player.volume===0||audioTried)return;
  const bytes=player.webkitAudioDecodedByteCount;if(!Number.isFinite(bytes))return;
  if(!audioBaseline){audioBaseline={bytes,time:player.currentTime};return;}
  if(player.currentTime<audioBaseline.time||bytes>audioBaseline.bytes){audioBaseline={bytes,time:player.currentTime};return;}
  if(player.currentTime-audioBaseline.time<3)return;
  audioTried=true;const seq=generation;inspectAudio().then(r=>{if(closed||seq!==generation||mode!=='native'||quality!=='auto'||player.muted||player.volume===0)return;if((r?.known&&audioTracks.length||player.audioTracks?.length>0)&&player.webkitAudioDecodedByteCount===bytes){repairAudio();}});
 }
 function change(key,value){
  if(closed)return;
  if(['mirror','loop','autoNext','ratio','buffer'].includes(key)){
   prefs[key]=value;
   if(key==='loop'&&value==='list')prefs.autoNext=true;
   if(key==='autoNext'&&!value&&prefs.loop==='list')prefs.loop='none';
   uiRemember('fm.video.settings',{...prefs});visual();return;
  }
  if(key==='quality'&&!['original','auto','360','480','720','1080','1440'].includes(value)||key==='codec'&&!codecSupported(value)||key==='normalize'&&!['off','standard','dynamic'].includes(value))return;
  if(key==='audioTrack'){if(audioTracks.some(t=>String(t.index)===value)){audioTrack=value;repairAudio();}return;}
  if(!['quality','codec','normalize'].includes(key))return;
  const previous={quality,codec,normalize};
  if(previous[key]===value&&!(mode==='preparing'&&!busy)&&!player.error)return;
  const state=snapshot();if(key==='quality'){quality=value;if(value==='original'){codec='default';normalize='off';}}else if(key==='codec'){codec=value;if(quality==='original'&&value!=='default')quality='auto';}else{normalize=value;if(quality==='original'&&value!=='off')quality='auto';}
  if(needsProfile()&&!canConvert(profileMethod())){({quality,codec,normalize}=previous);setStatus('此连接的文件超过 2 GiB，暂不支持服务端预览转码。请使用原画或外部播放器。',true);return;}
  if(needsProfile())prepare(state,profileMethod());else{attempted=quality==='original';loadNative(state);}
 }
 function next(){if(index+1<queue.length){selectTrack(index+1);return;}if(prefs.loop==='list'){if(queue.length===1)repeatTrack();else selectTrack(0);}}
 function repeatTrack(){if(liveCompat){if(streamBuffer&&player.buffered.length&&player.buffered.start(0)<.1){try{player.currentTime=0;player.play().catch(()=>{});}catch(_){}}else if(streamPath)openStream(0,{resume:true,rate:player.playbackRate});else prepare({time:0,resume:true,rate:player.playbackRate},compatMethod,preserveTsOriginal);}else{try{player.currentTime=0;}catch(_){}player.play().catch(()=>{});}}
 function selectTrack(i){
  if(closed||!Number.isInteger(i)||i<0||i>=queue.length||i===index)return;
  const rate=snapshot().rate;index=i;item=queue[index];audioTrack='0';audioTracks=[];audioTried=false;audioBaseline=null;inspectPromise=null;actualContainer='';formatChecked=false;source();name.textContent=item.name;name.title=item.path;
  const subtitle=d.querySelector('.externalEditorHead p');if(subtitle)subtitle.textContent=item.name;
  player.dispatchEvent(new Event('fmtrackchange'));attempted=quality==='original';gestures.refresh();
  if(needsProfile()&&canConvert(profileMethod()))prepare({time:0,resume:true,rate},profileMethod());
  else{if(needsProfile()&&!canConvert(profileMethod())){quality='auto';codec='default';normalize='off';gestures.refresh();}loadNative({time:0,resume:true,rate});}
 }
 const gestures=fmVideoGestures(panel,player,target=>{
  if(liveCompat&&streamPath){restartStream(target);return true;}
  if(routeKey&&routeKey!=='relay')fallbackRoute(target);
  else if(restoreTarget&&restoreTarget.seq===generation)restoreTarget.time=target;
  else setStatus(streamBuffer?'该位置尚未缓存，请等待缓冲后再跳转。':'当前媒体源不支持该位置跳转，可尝试兼容播放。');
 },locked=>{footer.inert=locked;d.classList.toggle('fmVideoDialogLocked',locked);},{get:()=>({...prefs,quality,codec,normalize,queue,index,audioTracks,audioTrack,bufferedStream:liveCompat,streamNative:liveCompat&&!streamBuffer,streamDuration,streamOffset,pendingStreamTime:liveCompat&&restoreTarget?.seq===generation?restoreTarget.time:undefined}),audioElement:()=>audioOnly,change,codecSupported,next,select:selectTrack,inspectAudio:()=>inspectAudio(true),audioRepair:repairAudio});
 const compatible=button('兼容播放',()=>{if(preserveTsOriginal&&mode!=='native'){quality='auto';gestures.refresh();prepare(snapshot(),'stream');}else if(mode==='native')prepare(snapshot(),needsProfile()?profileMethod():quickMethod());else original(snapshot());},'secondary');
 async function loadNative({after='',time=0,resume=false,rate=Number(defaults.videoDefaultRate)}={}){
  const canceled=release();mode='native';busy=false;liveCompat=false;preserveTsOriginal=false;audioBaseline=null;fallbackNote=after?'已自动切换可用线路':'';const seq=++generation;clearTimeout(directTimer);clearTimeout(seekTimer);routeAbort?.abort();routeAbort=new AbortController();
  gestures.cancelBoost();routeKey='';route='';restoreTarget={time,resume,rate,seq};compatible.textContent='兼容播放';player.pause();player.removeAttribute('src');player.load();
  setStatus(after?'当前线路不可用，正在尝试下一条线路…':'正在获取播放地址…');await canceled;if(closed||seq!==generation)return;
  if(hasTSSuffix()&&!formatChecked){setStatus('正在识别真实视频格式…');await recognize(seq);if(closed||seq!==generation)return;}
  // WebView2 usually cannot demux TS natively. Remux at the original
  // resolution into fMP4, then let the Windows Edge media pipeline decode it.
  // Original mode must never silently switch to a lossy video encode.
  if(!after&&windowsDesktop&&quality==='original'&&!needsProfile()&&isTS()&&!player.canPlayType('video/mp2t')&&canConvert('fast')){prepare({time,resume,rate},'fast',true);return;}
  if(!after&&quality==='auto'&&!needsProfile()&&!attempted&&isTS()&&!player.canPlayType('video/mp2t')&&canConvert(quickMethod())){prepare({time,resume,rate},quickMethod());return;}
  const chosen=routeSelect.value;let reason='';const selected={...scope,...(scope.service==='netdisk'&&item.id!=null?{item_id:String(item.id)}:{})};
  let found=await fmResolvePlayback(selected,item.path,url,chosen,chosen==='relay'?'':after,routeAbort.signal,msg=>{reason=msg;});
  if(closed||seq!==generation||mode!=='native')return;
  if(!found&&chosen!=='relay'){found={key:'relay',url};fallbackNote='直连或代理不可用，已回退 IP Sync 中转';routeSelect.value='relay';}
  if(!found){setStatus(reason||fmPlaybackUnavailable(chosen),true);return;}
  routeKey=found.key;route=fmPlaybackLabels[routeKey];
  if(routeKey==='relay'){relayBuffer=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');lastBufferReport=0;player.src=found.url+'&buffer_id='+relayBuffer+(actualContainer?'&container='+actualContainer:'');}else player.src=found.url;
  player.load();
  if(routeKey!=='relay')directTimer=setTimeout(()=>{if(seq===generation&&player.readyState<1)fallbackRoute();},15000);
 }
 function fallbackRoute(target=player.currentTime){
  if(routeKey==='relay'||!routeKey)return false;
  const old=routeKey,pending=snapshot();if(routeSelect.value!=='auto')routeSelect.value='relay';loadNative({after:old,time:target===0?pending.time:target,resume:pending.resume,rate:pending.rate});return true;
 }
 function original(state=snapshot()){quality='original';codec='default';normalize='off';attempted=true;audioTried=true;gestures.refresh();loadNative(state);}
 async function prepare(state=snapshot(),method=profileMethod(),keepOriginal=false){
  if(closed)return;if(!canConvert(method)){setStatus('当前存储的文件超过 2 GiB，建议用外部播放器播放原画。',true);return;}
  const canceled=release();attempted=true;audioTried=true;busy=true;mode='preparing';compatMethod=method;preserveTsOriginal=keepOriginal;outputCodec=method==='fast'?'avc':(method==='stream'||windowsDesktop)&&codec==='default'&&codecSupported('avc')?'avc':codec;routeKey='';routeAbort?.abort();clearTimeout(directTimer);clearTimeout(seekTimer);const seq=++generation;
  restoreTarget={...state,seq};compatible.textContent=keepOriginal?'切换兼容播放':'返回原画';player.pause();player.removeAttribute('src');player.load();
  if(quality==='original'&&!keepOriginal){quality='auto';gestures.refresh();}const profile={quality:['auto','original'].includes(quality)?'720':quality,codec:outputCodec,normalize,method,audio_track:audioTrack};setStatus(method==='fast'?'正在准备快速转封装 / AAC 声音兼容…':'正在准备 '+profile.quality+'P 转码，首次可能自动安装解码组件…');
  try{
   await canceled;if(closed||seq!==generation)return;
   if(hasTSSuffix()&&!formatChecked){await recognize(seq);if(closed||seq!==generation)return;}
   const r=await request('prepare',{...mediaArgs(),...profile},()=>!closed&&seq===generation);
   if(closed||seq!==generation){if(r.id)request('cancel',{id:r.id}).catch(()=>{});return;}
   id=r.id;
   async function poll(result){
    if(closed||seq!==generation)return;
    setStatus(result.message||'正在准备转码视频…',result.state==='error');
    if(result.state==='ready'){
     busy=false;mode='compatible';liveCompat=!!result.streaming;actualEncoder=result.encoder||'';
     if(liveCompat){
      streamPath=result.path;streamDuration=result.duration||state.duration||0;
      setStatus(method==='fast'?'正在启动流式转封装 · 支持定位跳转':'正在启动流式转码 · 支持定位跳转');
      openStream(state.time||0,state);if(result.duration_pending)pollStreamDuration(seq,id);return;
     }
     player.src=result.path;player.load();return;
    }
    if(result.state==='error'){busy=false;if(method==='fast'){retryFast(state);return;}release();return;}
    timer=setTimeout(async()=>{try{await poll(await request('status',{id}));}catch(e){if(!closed&&seq===generation){busy=false;release();setStatus(e.message||'转码状态读取失败',true);}}},1500);
   }
   await poll(r);
  }catch(e){if(!closed&&seq===generation){busy=false;release();setStatus(e.message||'转码准备失败，可返回原画播放。',true);}}
 }
 const download=button('下载原文件',()=>{const a=el('a');a.href=url+'&download=1';a.download=item.name;document.body.append(a);a.click();a.remove();},'secondary');
 footer.append(routeSelect,button('最小化',()=>fmMinimizeMedia(d,player,()=>item.name,'video'),'secondary'),compatible,button('外部播放器',()=>fmExternalMedia(params,item.name),'secondary'),download,button('关闭',()=>d.close(),'primary'));
 const chrome=d.querySelector('.dialogWindowBar');if(chrome){const min=button('−',()=>fmMinimizeMedia(d,player,()=>item.name,'video'),'dialogWindowMax');min.title='最小化并继续播放';min.setAttribute('aria-label',min.title);dialogWindowIcon(min,'minimize');chrome.insertBefore(min,chrome.querySelector('.dialogWindowMax'));}
 const encoderLabel=()=>actualEncoder.endsWith('_nvenc')?' · NVIDIA 硬件编码':actualEncoder.endsWith('_qsv')?' · Intel 硬件编码':actualEncoder.endsWith('_amf')?' · AMD 硬件编码':actualEncoder.endsWith('_mf')?' · Windows 硬件编码':actualEncoder==='software'?' · 软件编码':'';
 const modeLabel=()=>mode==='compatible'?(compatMethod==='fast'?'快速转封装 · 原画 / AAC':('服务端转码 · '+(quality==='auto'?'最高 720P':quality+'P')+' · '+({default:'VP8',avc:'AVC',hevc:'HEVC',av1:'AV1'}[outputCodec])))+(liveCompat?(streamBuffer?' · 流式预缓存 / 可定位跳转':' · 流式定位播放'):'')+encoderLabel()+(windowsDesktop?' · 本机解码':''):'原画播放 · '+route+(audioOnly?' · 独立音轨兼容':'')+(fallbackNote?' · '+fallbackNote:'');
 player.addEventListener('waiting',()=>{if(mode!=='preparing')setStatus('正在缓冲媒体…');});
 player.addEventListener('playing',()=>setStatus(modeLabel()+' · '+fmFormatMediaDuration(streamDuration||player.duration)));
 function reportBuffer(){
  if(closed||!relayBuffer||mode!=='native'||routeKey!=='relay'||!Number.isFinite(player.duration)||player.duration<=0||Date.now()-lastBufferReport<4000)return;
  lastBufferReport=Date.now();requestBuffer();
 }
 function requestBuffer(){api('/api/storage/media-buffer',{id:relayBuffer,duration:player.duration,ahead:Math.max(0,Math.min(120,fmVideoBufferedEnd(player)-player.currentTime))}).catch(()=>{});}
 player.addEventListener('play',()=>{if(!audioOnly)return;if(audioOnly.readyState<2){audioResume=true;player.pause();return;}audioOnly.play().catch(()=>setStatus('请点击播放恢复独立音轨。'));});
 player.addEventListener('pause',()=>audioOnly?.pause());
 player.addEventListener('waiting',()=>audioOnly?.pause());
 player.addEventListener('playing',()=>{if(audioOnly&&!player.paused&&audioOnly.readyState>=2)audioOnly.play().catch(()=>{});});
 player.addEventListener('seeking',()=>{if(audioOnly)audioOnly.pause();});
 player.addEventListener('seeked',()=>{if(audioOnly){clearTimeout(audioRestartTimer);audioRestartTimer=setTimeout(()=>restartAudio(player.currentTime),120);}});
 player.addEventListener('ratechange',()=>{if(audioOnly)try{audioOnly.playbackRate=player.playbackRate;}catch(_){}});
 player.addEventListener('timeupdate',syncAudio);
 player.addEventListener('timeupdate',watchAudio);
 for(const event of ['timeupdate','progress','loadedmetadata','seeking'])player.addEventListener(event,reportBuffer);
 player.addEventListener('loadedmetadata',()=>{
  if(mode==='native'&&readSystemPreferences().videoAutoAudioRepair&&quality==='auto'&&actualContainer&&actualContainer!=='mpegts'&&!audioTried&&!Number.isFinite(player.webkitAudioDecodedByteCount)){
   const seq=generation;inspectAudio().then(r=>{if(closed||seq!==generation||mode!=='native'||audioTried)return;const c=r?.audio_tracks?.[0]?.codec;const mime={ac3:'audio/mp4; codecs="ac-3"',eac3:'audio/mp4; codecs="ec-3"',dts:'audio/mp4; codecs="dtsc"',truehd:'audio/mp4; codecs="mlpa"'}[c];if(mime&&!player.canPlayType(mime))repairAudio();});
  }
  clearTimeout(directTimer);setStatus(modeLabel()+' · '+fmFormatMediaDuration(streamDuration||player.duration));visual();
  const pending=restoreTarget;restoreTarget=null;
  if(pending&&pending.seq===generation){
   try{if(!liveCompat&&Number.isFinite(player.duration))player.currentTime=Math.max(0,Math.min(pending.time,player.duration));else if(streamBuffer&&pending.time>0)player.currentTime=pending.time;player.playbackRate=pending.rate;}catch(_){}
   if(pending.resume)player.play().catch(()=>{});
  }
 });
 player.addEventListener('seeking',()=>{clearTimeout(seekTimer);if(routeKey&&routeKey!=='relay'){const target=player.currentTime;seekTimer=setTimeout(()=>{if(!closed&&routeKey&&routeKey!=='relay'&&player.seeking)fallbackRoute(target);},8000);}});
 player.addEventListener('seeked',()=>clearTimeout(seekTimer));
 player.addEventListener('ended',()=>{if(closed)return;if(prefs.loop==='single')repeatTrack();else if(prefs.autoNext||prefs.loop==='list')next();});
 player.addEventListener('error',async()=>{if(closed||mode==='preparing'||!player.getAttribute('src'))return;if(streamBuffer){streamBuffer.fail();return;}if(mode==='compatible'&&compatMethod==='fast'){retryFast(snapshot());return;}if(mode==='native'&&routeKey&&routeKey!=='relay'){fallbackRoute();return;}
  const seq=generation,code=player.error?.code;
  if(mode==='native'&&scope.service==='netdisk'){const detail=await fmMediaFailure(url,routeAbort?.signal);if(closed||seq!==generation)return;if(detail){setStatus(detail,true);return;}}
  if(mode==='native'&&quality!=='original'&&!attempted&&code!==2){prepare(snapshot(),needsProfile()?profileMethod():quickMethod());return;}if(mode==='compatible'){mode='preparing';busy=false;liveCompat=false;player.removeAttribute('src');player.load();release();}setStatus(code===2?'媒体读取或字节范围请求失败，请检查连接授权、限速或尝试外部播放器。':'无法播放（媒体错误 '+(code||'未知')+'），可返回原画、切换编码或使用外部播放器。',true);
 });
 d.addEventListener('close',()=>{gestures.cancelBoost();if(d.dataset.mediaMinimized==='true')return;closed=true;generation++;routeAbort?.abort();gestures.dispose();visualObserver?.disconnect();clearTimeout(directTimer);clearTimeout(seekTimer);restoreTarget=null;player.pause();player.removeAttribute('src');player.load();release();});
 loadNative();
}

function fmMinimizeMedia(d,player,name,kind){
 if(!d.open||d.dataset.mediaMinimized==='true')return;
 d.dataset.mediaMinimized='true';
 d.addEventListener('close',()=>{
  let dock=$('fmMediaDock');if(!dock){dock=el('div',undefined,'fmMediaDock');dock.id='fmMediaDock';dock.setAttribute('aria-label','后台媒体窗口');document.body.append(dock);}
  const title=()=>typeof name==='function'?name():name;const row=el('div',undefined,'fmMediaDockItem'),restore=button((kind==='video'?'▶ ':'♫ ')+title(),()=>{row.remove();if(!dock.childElementCount)dock.remove();delete d.dataset.mediaMinimized;d.showModal();},'fmMediaDockRestore'),toggle=button(player.paused?'▶':'Ⅱ',()=>{if(player.paused)return player.play();player.pause();},'secondary'),close=button('×',()=>{player.pause();player.removeAttribute('src');player.load();delete d.dataset.mediaMinimized;d.dispatchEvent(new Event('close'));row.remove();if(!dock.childElementCount)dock.remove();},'secondary');
  restore.title='恢复 '+title();toggle.setAttribute('aria-label','播放或暂停');close.setAttribute('aria-label','关闭媒体');const sync=()=>{toggle.textContent=player.paused?'▶':'Ⅱ';restore.textContent=(kind==='video'?'▶ ':'♫ ')+title();restore.title='恢复 '+title();};player.addEventListener('play',sync);player.addEventListener('pause',sync);player.addEventListener('fmtrackchange',sync);row.append(restore,toggle,close);dock.append(row);
  restore.addEventListener('click',()=>{player.removeEventListener('play',sync);player.removeEventListener('pause',sync);player.removeEventListener('fmtrackchange',sync);},{once:true});close.addEventListener('click',()=>{player.removeEventListener('play',sync);player.removeEventListener('pause',sync);player.removeEventListener('fmtrackchange',sync);},{once:true});
 },{once:true});
 d.close();
}
async function fmExternalMedia(params,name){
  const {d,body,footer}=editorModal('使用外部播放器',name);d.setAttribute('aria-label','使用外部播放器');const note=el('p','创建一个仅允许读取此媒体文件、可自定义有效期的地址。任何拿到地址的人都可以在有效期内播放，请勿分享。播放器需能访问当前 IP Sync 地址；建议使用 HTTPS。','muted'),input=el('input'),msg=el('p','','muted');const expiry=fmExpiryField();input.readOnly=true;input.setAttribute('aria-label','限时播放地址');input.hidden=true;let token='';const copyBtn=button('复制播放地址',()=>copy(input.value));copyBtn.disabled=true;const revoke=button('撤销地址',async()=>{if(!token)return;await api('/api/storage/media-link',{action:'revoke',token});token='';input.value='';input.hidden=true;copyBtn.disabled=true;revoke.disabled=true;issue.disabled=false;msg.textContent='播放地址已撤销。';});revoke.disabled=true;const issue=button('创建限时播放地址',async()=>{issue.disabled=true;try{const r=await api('/api/storage/media-link',{action:'create',...Object.fromEntries(params),minutes:expiry.minutes()});if(!d.open){await api('/api/storage/media-link',{action:'revoke',token:r.token});return;}token=r.token;input.value=new URL(r.path,location.origin).href;input.hidden=false;copyBtn.disabled=false;revoke.disabled=false;msg.textContent='在播放器中选择打开网络串流，粘贴此地址即可。关闭此窗口不撤销地址。';}catch(e){msg.textContent=e.message;issue.disabled=false;}},'primary');body.append(note,expiry.node,input,msg);footer.append(issue,copyBtn,revoke,button('关闭',()=>d.close()));
}
function fmExpiryField(){
  const node=el('label',undefined,'field'),label=el('span','有效期'),row=el('div',undefined,'fmExpiryRow'),num=el('input'),unit=el('select');num.type='number';num.min='1';num.step='1';num.value='2';num.setAttribute('aria-label','有效期数值');unit.setAttribute('aria-label','有效期单位');for(const [v,t] of [[1,'分钟'],[60,'小时'],[1440,'天']]){const o=el('option',t);o.value=v;unit.append(o);}unit.value='60';row.append(num,unit);node.append(label,row);return {node,minutes(){const n=Number(num.value),m=n*Number(unit.value);if(!Number.isInteger(n)||n<1||!Number.isInteger(m)||m>43200)throw Error('有效期须为 1 分钟至 30 天');return m;}};
}
const fmSharePermissionLabels={view:'查看',download:'下载',read:'在线读取'};
function fmShareExpiryLabel(e){return e.expires==null?'永久有效':'有效至 '+new Date(e.expires*1000).toLocaleString();}
async function fmShareFile(item,scope){
 if(!item)return;
 const {d,body,footer}=editorModal('分享'+(item.directory?'文件夹':'文件'),item.name,false,'fmShareDialog');
 const summary=el('div',undefined,'shareSummary'),info=el('div');info.append(el('strong',item.name),el('small',item.path,'muted'));summary.append(fmColoredIcon(item),info);
 const expiry=el('section',undefined,'shareConfigCard'),row=el('div',undefined,'fmExpiryRow'),num=el('input'),unit=el('select'),limit=el('p','','muted');num.type='number';num.min=1;num.step=1;num.value=2;num.setAttribute('aria-label','有效期数值');unit.setAttribute('aria-label','有效期单位');
 for(const [v,n] of [['1','分钟'],['60','小时'],['1440','天'],['permanent','永久']]){const o=el('option',n);o.value=v;unit.append(o);}unit.value='60';row.append(num,unit);expiry.append(el('h3','有效期'),row,limit);const maxDownloads=el('input');maxDownloads.type='number';maxDownloads.min='0';maxDownloads.max='1000000';maxDownloads.value='0';const maxLabel=el('label',undefined,'field');maxLabel.append(el('span','下载次数限制（0不限）'),maxDownloads);expiry.append(maxLabel);
 const security=el('section',undefined,'shareConfigCard'),password=el('input');password.type='password';password.autocomplete='new-password';password.maxLength=128;password.placeholder='留空则无需密码';password.setAttribute('aria-label','分享密码');const passwordRow=el('div',undefined,'sharePasswordRow'),randomPassword=button('随机设置',()=>{const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_',bytes=new Uint8Array(16);crypto.getRandomValues(bytes);password.value=Array.from(bytes,b=>alphabet[b&63]).join('');password.type='text';showPassword.textContent='隐藏';password.focus();},'secondary'),showPassword=button('显示',()=>{password.type=password.type==='password'?'text':'password';showPassword.textContent=password.type==='password'?'显示':'隐藏';},'secondary');passwordRow.append(password,randomPassword,showPassword);security.append(el('h3','访问密码'),passwordRow,el('p','设置后，访问者必须验证密码；不会将密码附加到链接。随机密码为 16 位。','muted'));
 const permCard=el('section',undefined,'shareConfigCard'),permGrid=el('div',undefined,'sharePermGrid'),checks=new Map();
 for(const [key,label,description] of [['view','查看','查看文件信息或浏览目录'],['download','下载','下载原文件或文件夹 ZIP'],['read','在线读取','直接预览支持的文本、图片及 XLSX/XLSM 表格']]){const w=el('label',undefined,'sharePerm'),c=el('input'),t=el('div');c.type='checkbox';c.checked=key!=='read';if(key==='view'&&item.directory)c.disabled=true;t.append(el('strong',label),el('small',description,'muted'));w.append(c,t);permGrid.append(w);checks.set(key,c);}
 permCard.append(el('h3','访问权限'),permGrid,el('p',item.directory?'文件夹必须保留查看权限，以便访问者浏览目录。':'至少选择一种访问权限。','muted'));
 const result=el('section',undefined,'shareConfigCard shareResult'),input=el('input'),msg=el('p','','muted'),error=el('p','','errorText');result.hidden=true;input.readOnly=true;input.setAttribute('aria-label','分享地址');result.append(el('h3','分享链接'),input,msg);error.hidden=true;
 let token='',busy=false,createdPassword='';
 const selectedPerms=()=>[...checks].filter(([,v])=>v.checked).map(([k])=>k);
 function validate(){const permanent=unit.value==='permanent',max=permanent?0:Math.floor(365*1440/Number(unit.value)),n=Number(num.value);num.hidden=permanent;row.classList.toggle('permanent',permanent);num.max=permanent?'':String(max);const valid=permanent||Number.isInteger(n)&&n>=1&&n<=max;limit.textContent=permanent?'永久有效，直到手动撤销；服务重启后仍保留。':valid?'最长 365 天（含等值小时或分钟）。':'请输入 1 至 '+max+' 的整数，最长不得超过 365 天。';limit.classList.toggle('errorText',!valid);num.setAttribute('aria-invalid',String(!valid));issue.disabled=busy||!!token||!valid||!selectedPerms().length;return valid;}
 function lockFields(){for(const field of [num,unit,password,maxDownloads,randomPassword,showPassword])field.disabled=busy||!!token;copyPassword.hidden=!token||!createdPassword;copyPassword.disabled=busy;for(const [key,c] of checks)c.disabled=busy||!!token||key==='view'&&item.directory;copyBtn.disabled=!token||busy;revoke.disabled=!token||busy;validate();}
 const copyBtn=button('复制链接',()=>copy(input.value));copyBtn.disabled=true;const copyPassword=button('复制密码',()=>copy(createdPassword));copyPassword.hidden=true;result.append(copyPassword);
 const revoke=button('撤销分享',async()=>{if(!token||busy)return;if(!await uiConfirm('撤销后，访问者将无法继续使用此链接。',{title:'撤销分享',confirmText:'撤销',tone:'danger'}))return;busy=true;lockFields();try{await api('/api/storage/share',{action:'revoke',token});token='';createdPassword='';result.hidden=true;input.value='';notice('分享已撤销');}catch(e){error.textContent=e.message;error.hidden=false;}finally{busy=false;lockFields();}},'danger');revoke.disabled=true;
 const issue=button('创建分享',async()=>{if(!validate()||busy||token||!selectedPerms().length)return;busy=true;error.hidden=true;lockFields();try{const permanent=unit.value==='permanent',payload={action:'create',...scope,path:item.path,directory:!!item.directory,permanent,password:password.value,permissions:selectedPerms(),max_downloads:Number(maxDownloads.value)};if(!permanent)payload.minutes=Number(num.value)*Number(unit.value);const r=await api('/api/storage/share',payload);if(!fmDialogAlive(d)){await api('/api/storage/share',{action:'revoke',token:r.token});return;}token=r.token;input.value=new URL(r.url,location.origin).href;result.hidden=false;msg.textContent=fmShareExpiryLabel(r)+' · '+(r.password_required?'需要密码':'无需密码')+' · '+r.permissions.map(k=>fmSharePermissionLabels[k]).join(' / ');createdPassword=payload.password;password.value='';password.type='password';showPassword.textContent='显示';notice('分享已创建');}catch(e){error.textContent=e.message;error.hidden=false;}finally{busy=false;lockFields();}},'primary');
 for(const field of [num,unit,password,...checks.values()])for(const event of ['input','change'])field.addEventListener(event,validate);
 body.append(summary,expiry,security,permCard,error,result);footer.append(button('关闭',()=>d.close()),revoke,copyBtn,issue);d.addEventListener('close',()=>{createdPassword='';password.value='';},{once:true});validate();
}
async function fmShareManager(){
 if(fmRestoreDockExisting('shares'))return;
 const {d,body,footer}=editorModal('分享管理','查看、复制或撤销当前有效的分享',false,'fmShareManagerDialog');const rows=el('div',undefined,'fmShareList'),search=el('input'),status=el('p','正在读取…','muted');search.type='search';search.placeholder='搜索文件名称或路径';search.setAttribute('aria-label','搜索分享');body.append(search,status,rows);let entries=[];
 function draw(){const q=search.value.trim().toLowerCase(),visible=entries.filter(e=>[e.name,e.path].some(v=>String(v||'').toLowerCase().includes(q)));rows.replaceChildren();status.textContent=visible.length+' / '+entries.length+' 个有效分享';if(!visible.length)rows.append(el('p','暂无匹配的有效分享','muted'));for(const e of visible){const row=el('div',undefined,'fmShareRow'),name=el('div'),badges=el('div',undefined,'shareBadges'),actions=el('div',undefined,'shareRowActions');name.append(el('strong',(e.directory?'文件夹 · ':'文件 · ')+e.name),el('small',e.path||e.name,'muted'),el('small',fmShareExpiryLabel(e),'muted'),el('small','访问 '+(e.visits||0)+' 次 · 下载 '+(e.downloads||0)+(e.max_downloads?'/'+e.max_downloads:'')+' 次','muted'));for(const k of e.permissions||['view','download'])badges.append(el('span',fmSharePermissionLabels[k]||k,'tag'));if(e.password_required)badges.append(el('span','密码保护','tag'));name.append(badges);const link=new URL(e.url,location.origin).href;actions.append(button('复制链接',()=>copy(link)),button('撤销',async()=>{if(await uiConfirm('撤销此分享？',{title:'撤销分享',confirmText:'撤销',tone:'danger'})){await api('/api/storage/share',{action:'revoke',token:e.token});await refresh();}},'danger'));row.append(name,actions);rows.append(row);}}
 async function refresh(){const r=await api('/api/storage/share',{action:'list'});if(!fmDialogAlive(d))return;entries=r.entries||[];draw();}d.uiDockResume=refresh;search.addEventListener('input',draw);footer.append(button('刷新',refresh),button('关闭',()=>d.close(),'primary'));await refresh();
}
function fmFormatMediaDuration(n){if(!Number.isFinite(n))return '时长未知';const sec=Math.floor(n);return [Math.floor(sec/3600),Math.floor(sec/60)%60,sec%60].map(x=>String(x).padStart(2,'0')).join(':');}
function fmColoredIcon(item){const icon=el('span',undefined,'fmDocIcon');icon.setAttribute('aria-hidden','true');if(item.directory){icon.classList.add('folder');icon.append(fileIcon(true));return icon;}const ext=item.name.split('.').pop().toLowerCase();const media=fmMediaKind(item.name);const kind=media?['media',media==='video'?'▶':'♫']:/^(xls[xm]?|csv)$/.test(ext)?['sheet','X']:/^(docx?|md)$/.test(ext)?['word','W']:(/^(svg)$/.test(ext)||fmImageSupported(item.name))?['picture','▧']:/^(js|json|sh|yaml|yml|py|ts|html|css)$/.test(ext)?['code','<>']:['text','T'];icon.classList.add(kind[0]);icon.textContent=kind[1];return icon;}
function fmDockCaption(name,scope,folder,fallback){
 if(!scope)return fallback;
 return String(folder||'').split('/').filter(Boolean).pop()||'根目录';
}
function fmDockLocation(name,scope,folder,fallback){
 if(!scope)return fallback;
 return name+(scope.service==='github'&&scope.repo?' / '+scope.repo:'')+' / '+(folder||'根目录');
}
function fmDialogAlive(d){return d.isConnected&&(d.open||d.dataset.windowMinimized==='true');}
function fmRestoreDockDialog(w){
 if(!w||!w.parked||w.d.open||!w.d.isConnected)return;
 const d=w.d;d.showModal();delete d.dataset.windowMinimized;d.dataset.uiLayoutTouched='true';w.parked=false;fmDrawTabs();
 Promise.resolve().then(()=>d.uiDockResume?.()).catch(fail);
}
function fmRestoreDockExisting(key){
 const w=fmDockDialogs.get(key);
 if(!w)return false;
 fmRestoreDockDialog(w);return true;
}
function fmRegisterDockDialog(d,title,classes,subtitle=''){
 const spec=String(classes||'').split(/\s+/).map(c=>fmDockDialogSpecs[c]).find(Boolean);
 if(!spec||d.uiDockMin)return d.uiDockMin;
 const fit=d.querySelector(':scope > .dialogWindowBar > .dialogWindowFit');
 if(!fit)return null;
 const key=spec.key||'tool-'+(++fmDockSerial),w={d,key,title:spec.detail&&subtitle?title+' · '+subtitle:title,icon:spec.icon,tabClass:spec.tabClass||'',parked:false,pending:false,closeAfterPark:false};
 const min=button('',()=>{
  if(!d.open||w.pending)return;
  w.pending=true;d.dataset.windowMinimized='true';d.close();
 },'dialogWindowMax fmDockMinimize');
 min.title='最小化到窗口栏';min.setAttribute('aria-label',min.title);dialogWindowIcon(min,'minimize');fit.replaceWith(min);d.uiDockMin=min;
 fmDockDialogs.set(key,w);
 // Release the browser's modal backdrop, but don't run disposal, timer
 // cleanup, revocation or cancellation for a temporary park.
 d.addEventListener('close',e=>{
  if(w.pending){
   w.pending=false;w.parked=true;e.stopImmediatePropagation();
   if(w.closeAfterPark){d.uiDockClose();return;}
   fmDrawTabs();fmTabs.querySelector('[data-dock-key="'+key+'"]')?.focus({preventScroll:true});return;
  }
  if(fmDockDialogs.get(key)===w)fmDockDialogs.delete(key);
  fmDrawTabs();
 },true);
 d.uiDockClose=()=>{
  if(w.pending){w.closeAfterPark=true;return;}
  if(!w.parked)return;
  w.parked=false;delete d.dataset.windowMinimized;
  d.dispatchEvent(new Event('close'));
 };
 fmDrawTabs();return min;
}
function fmDrawTabs(){
 fmTabs.replaceChildren();
 for(const w of fmWindows.values()){
  const tab=button('',()=>{if(w.minimized||fmActive!==w.id)fmActivate(w);else fmMinimize(w);},'fmWindowTab'+(fmActive===w.id&&!w.minimized?' active':'')+(w.minimized?' minimized':''));
  tab.append(fileIcon(true),el('span',w.dockCaption||w.caption));tab.title=w.dockTitle||w.caption;tab.setAttribute('aria-label','切换窗口 '+(w.dockTitle||w.caption));tab.setAttribute('aria-pressed',String(fmActive===w.id&&!w.minimized));fmTabs.append(tab);
 }
 for(const w of fmDockDialogs.values()){
  const parked=w.parked,tab=button('',()=>fmRestoreDockDialog(w),'fmWindowTab fmDockToolTab '+w.tabClass+(parked?' minimized':' active'));
  const icon=el('span',w.icon,'fmDockToolIcon');icon.setAttribute('aria-hidden','true');
  tab.append(icon,el('span',w.title));tab.title=(parked?'恢复':'')+w.title;tab.dataset.dockKey=w.key;tab.setAttribute('aria-label',parked?'恢复'+w.title:w.title+'窗口');tab.setAttribute('aria-pressed',String(!parked));fmTabs.append(tab);
 }
 $('fmDockCount').textContent=String(fmWindows.size+fmDockDialogs.size);fmDesktop.classList.toggle('hasWindows',[...fmWindows.values()].some(w=>!w.minimized));
}
function fmVisibility(){for(const w of fmWindows.values()){w.node.hidden=w.minimized||(fmMobile()&&fmActive!==w.id);w.node.classList.toggle('fmFocused',fmActive===w.id&&!w.minimized);}fmSyncStoragePanel();fmDrawTabs();}
function fmActivate(w){if(!fmWindows.has(w.id))return;const focused=document.activeElement;if(focused?.closest('.fmWindow')&&!w.node.contains(focused))focused.blur();const restored=w.minimized;w.minimized=false;fmActive=w.id;w.node.style.zIndex=String(++fmLayer);if(restored&&fmArrangement)fmReflowWindows();fmVisibility();}
function fmNextActive(){const candidates=[...fmWindows.values()].filter(w=>!w.minimized).sort((a,b)=>Number(b.node.style.zIndex)-Number(a.node.style.zIndex));fmActive=candidates[0]?.id??null;fmVisibility();}
function fmMinimize(w){w.minimized=true;if(fmArrangement)fmReflowWindows();if(fmActive===w.id)fmNextActive();else fmVisibility();}
function fmBounds(w,x,y,width,height){const W=fmDesktop.clientWidth||1100,H=fmDesktop.clientHeight||680;const minW=Math.min(w.tiled?1:580,W),minH=Math.min(w.tiled?1:350,H);width=Math.min(W,Math.max(minW,width));height=Math.min(H,Math.max(minH,height));x=Math.max(0,Math.min(x,W-width));y=Math.max(0,Math.min(y,H-height));Object.assign(w.node.style,{left:x+'px',top:y+'px',width:width+'px',height:height+'px'});}
function fmGeometry(w){return [w.node.offsetLeft,w.node.offsetTop,w.node.offsetWidth,w.node.offsetHeight];}
function fmRememberWindow(w){if(w.tiled||fmMobile()||!fmDesktop.clientWidth)return;const r=w.maximized?w.restore:fmGeometry(w);if(Array.isArray(r)&&r.length===4&&r.every(Number.isFinite)&&r[2]>0&&r[3]>0)uiRemember('fm.window.'+w.layoutSlot,{rect:r,maximized:w.maximized});}
function fmClamp(w){if(fmMobile()||w.minimized||w.maximized||!fmDesktop.clientWidth)return;fmBounds(w,...['left','top','width','height'].map(k=>parseFloat(w.node.style[k])||0));}
function fmMaximize(w){if(fmMobile())return;fmArrangement=false;if(w.maximized){w.maximized=false;w.node.classList.remove('fmMaximized');fmBounds(w,...(w.restore||[12,12,880,570]));}else{w.restore=fmGeometry(w);w.maximized=true;w.node.classList.add('fmMaximized');}w.maxButton.textContent=w.maximized?'❐':'□';w.maxButton.title=w.maximized?'还原窗口':'最大化窗口';w.maxButton.setAttribute('aria-label',w.maxButton.title);fmActivate(w);fmRememberWindow(w);}
function fmPointer(w,handle,resize=false){handle.addEventListener('pointerdown',e=>{if(e.button!==0||e.target.closest('button')||fmMobile()||w.maximized)return;e.preventDefault();fmActivate(w);w.root.focus({preventScroll:true});const start=fmGeometry(w),sx=e.clientX,sy=e.clientY;handle.setPointerCapture(e.pointerId);w.node.classList.add('fmDragging');const move=ev=>{const dx=ev.clientX-sx,dy=ev.clientY-sy;if(Math.abs(dx)+Math.abs(dy)>2){fmArrangement=false;w.tiled=false;w.node.classList.remove('fmTiled');}if(resize)fmBounds(w,start[0],start[1],start[2]+dx,start[3]+dy);else fmBounds(w,start[0]+dx,start[1]+dy,start[2],start[3]);};const stop=()=>{if(!w.node.classList.contains('fmDragging'))return;fmRememberWindow(w);w.node.classList.remove('fmDragging');handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',stop);handle.removeEventListener('pointercancel',stop);handle.removeEventListener('lostpointercapture',stop);};handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',stop);handle.addEventListener('pointercancel',stop);handle.addEventListener('lostpointercapture',stop);});}
function fmCreateWindow(){if(fmWindows.size>=16){notice('最多同时打开 16 个文件窗口，请关闭不需要的窗口。',true);return null;}const id=++fmSerial,node=el('section',undefined,'fmWindow'),bar=el('header',undefined,'fmTitleBar'),title=el('div',undefined,'fmTitleText'),caption=el('strong','文件管理'),controls=el('div',undefined,'fmWindowControls'),root=$('fmWindowTemplate').content.firstElementChild.cloneNode(true);title.append(el('span','▣','fmTitleIcon'),caption);const usedSlots=new Set([...fmWindows.values()].map(x=>x.layoutSlot));const layoutSlot=Array.from({length:16},(_,i)=>i+1).find(n=>!usedSlots.has(n));const w={id,node,layoutSlot,caption:'文件管理 '+id,minimized:false,maximized:false,root,storagePanel:root.querySelector('.fmStoragePanel')};root.dataset.uiLayoutSlot=String(layoutSlot);node.setAttribute('aria-label','文件管理窗口 '+id);node.dataset.windowId=id;for(const e of root.querySelectorAll('[id]')){e.dataset.fmId=e.id;if(id!==1)e.id='fmw'+id+'-'+e.id;}const min=button('−',()=>fmMinimize(w),'fmWindowControl'),max=button('□',()=>fmMaximize(w),'fmWindowControl'),close=button('×',()=>{if(w.controller.state.busy){notice('该窗口正在执行文件操作，请等待当前操作结束。',true);return;}w.controller.dispose?.();fmWindows.delete(id);w.storagePanel.remove();node.remove();if(fmArrangement)fmReflowWindows();if(fmActive===id)fmNextActive();else fmVisibility();},'fmWindowControl fmClose');for(const [b,t] of [[min,'最小化窗口'],[max,'最大化窗口'],[close,'关闭窗口']]){b.title=t;b.setAttribute('aria-label',t);}w.maxButton=max;controls.append(min,max,close);bar.append(title,controls);const grip=el('div',undefined,'fmResizeGrip');grip.title='拖动调整窗口大小';node.append(bar,root,grip);fmDesktop.append(node);fmWindows.set(id,w);w.controller=createFileController(root,()=>{const s=w.controller?.state;if(!s)return;const name=w.storagePanel.querySelector('[data-fm-id="fmSourceTitle"]').textContent;const next=(s.scope?name+(s.scope.repo?' / '+s.scope.repo:'')+(s.folder?' / '+s.folder.split('/').pop():''):'文件管理 '+id);const short=fmDockCaption(name,s.scope,s.folder,'文件管理 '+id),location=fmDockLocation(name,s.scope,s.folder,'文件管理 '+id);if(w.caption!==next||w.dockCaption!==short||w.dockTitle!==location){w.caption=next;w.dockCaption=short;w.dockTitle=location;caption.textContent=next;caption.title=location;fmDrawTabs();}});w.storagePanel.hidden=true;fmStorageHost.append(w.storagePanel);const n=(fmWindows.size-1)%5;fmBounds(w,12+n*38,12+n*34,Math.min(1060,fmDesktop.clientWidth*.84),Math.min(640,fmDesktop.clientHeight-28));fmPointer(w,bar);fmPointer(w,grip,true);bar.addEventListener('dblclick',e=>{if(!e.target.closest('button'))fmMaximize(w);});node.addEventListener('pointerdown',e=>{if(fmActive!==id)fmActivate(w);if(bar.contains(e.target)&&!e.target.closest('button'))w.root.focus({preventScroll:true});},true);node.addEventListener('focusin',()=>{if(fmActive!==id)fmActivate(w);});fmActivate(w);if(fmArrangement)fmReflowWindows();else if(!fmMobile()){const restoreWindow=()=>{if(!w.node.isConnected||fmMobile()||fmArrangement)return;const saved=uiPreference('fm.window.'+layoutSlot);if(Array.isArray(saved?.rect)&&saved.rect.length===4&&saved.rect.every(Number.isFinite)&&saved.rect[2]>0&&saved.rect[3]>0){fmBounds(w,...saved.rect);if(saved.maximized)fmMaximize(w);}else fmMaximize(w);};if(uiWindowLayoutsLoaded)restoreWindow();else uiWindowLayoutsReady.then(restoreWindow);}w.loading=w.controller.open().catch(fail);return w;}
async function openStorageManager(){if(!fmWindows.size)fmCreateWindow();else {if(fmActive===null)fmActivate([...fmWindows.values()][0]);for(const w of fmWindows.values())fmClamp(w);}}
async function fmOpenNetdiskWorkspace(preferred=null){
 if(activeView!=='filesView')await view('filesView');
 let w=fmWindows.get(fmActive)||fmCreateWindow();if(!w)return;
 await w.loading;
 if(w.controller.state.busy){w=fmCreateWindow();if(!w)return;await w.loading;}
 if(!w.node.isConnected)return;
 fmActivate(w);await w.controller.openNetdisk(preferred);
}
// Compatibility reference for existing diagnostic scripts; actions never use it.
Object.defineProperty(window,'fmState',{get:()=>fmWindows.get(fmActive)?.controller.state});
on('fmStorageToggle',()=>{let w=fmWindows.get(fmActive);if(!w){w=[...fmWindows.values()][0];if(!w){fmCreateWindow();return;}fmActivate(w);w.controller.setStorageExpanded(true);return;}w.controller.setStorageExpanded(w.root.classList.contains('fmSideCollapsed'));});function fmSetWindowActions(expanded){uiRemember('fm.actions',expanded);const panel=$('fmWindowActions'),toggle=$('fmWindowToggle');panel.hidden=!expanded;toggle.setAttribute('aria-expanded',String(expanded));toggle.querySelector('span').textContent=expanded?'▴':'▾';toggle.classList.toggle('active',expanded);}
fmSetWindowActions(uiPreference('fm.actions',false)===true);on('fmWindowToggle',()=>fmSetWindowActions($('fmWindowActions').hidden));on('fmExchange',fmExchangeDialog);on('fmNewWindow',fmCreateWindow);on('fmManageShares',fmShareManager);on('fmTransferCenter',fmTransferCenter);on('fmRecycleCenter',fmRecycleCenter);on('fmEmptyNewWindow',fmCreateWindow);on('fmArrangeWindows',()=>{const all=[...fmWindows.values()];if(!all.length)return;fmArrangement=true;for(const w of all)w.minimized=false;fmReflowWindows();fmActivate(all[all.length-1]);});
function fmReflowWindows(){
 if(fmMobile()||!fmDesktop.clientWidth||!fmDesktop.clientHeight)return;
 const all=[...fmWindows.values()].filter(w=>!w.minimized),n=all.length,W=fmDesktop.clientWidth,H=fmDesktop.clientHeight;if(!n)return;
 const cols=n<=2?n:Math.ceil(n/2),rows=n<=2?1:2,gap=4;
 for(const [i,w] of all.entries()){
  w.maximized=false;w.node.classList.remove('fmMaximized');w.maxButton.textContent='□';w.maxButton.title='最大化窗口';w.maxButton.setAttribute('aria-label',w.maxButton.title);
  w.tiled=n<=8;w.node.classList.toggle('fmTiled',w.tiled);
  if(w.tiled){const c=i%cols,r=Math.floor(i/cols),x=Math.floor(c*W/cols),y=Math.floor(r*H/rows),right=Math.floor((c+1)*W/cols),bottom=Math.floor((r+1)*H/rows);fmBounds(w,x+(c?gap:0),y+(r?gap:0),right-x-(c?gap:0),bottom-y-(r?gap:0));}
  else{const offset=i%9;fmBounds(w,12+offset*28,12+offset*24,Math.min(1060,W*.84),Math.min(640,H-28));}
 }
}
function fmResizeDesktop(){if(fmArrangement)fmReflowWindows();else for(const w of fmWindows.values())fmClamp(w);}
window.addEventListener('resize',()=>{fmResizeDesktop();fmVisibility();fmWindows.get(fmActive)?.controller.fitConnectionMenu();});
new ResizeObserver(fmResizeDesktop).observe(fmDesktop);

/* File clipboard and two-way transfer workspace. All operations use saved scopes. */
let fmClipboard=null,fmWindowDrag=null;
// The clipboard belongs to the workspace, not the browser's text clipboard.
// Route shortcuts to the selected window even after navigating/rebuilding rows.
document.addEventListener('keydown',e=>{
 if(activeView!=='filesView'||document.querySelector('dialog[open]'))return;
 const target=e.target;
 if(target!==document.body&&target!==document.documentElement&&!target.closest?.('#filesView'))return;
 const w=fmWindows.get(fmActive);
 if(w&&!w.minimized&&!w.node.hidden)w.controller.clipboardShortcut(e);
});
const fmStorageCall=(action,scope={},extra={})=>api('/api/storage/files',{action,...scope,...extra});

// Shared by global transfer/hash dialogs and individual file controllers.
const fmFormatSize=n=>{if(!Number.isFinite(n))return '—';const units=['B','KB','MB','GB','TB','PB','EB'];let unit=0;while(unit<units.length-1&&n>=1024**(unit+1))unit++;return (unit?(n/1024**unit).toFixed(1):String(n))+' '+units[unit];};
const fmTaskStates={receiving:'接收中',queued:'排队',running:'执行中',success:'成功',paused:'暂停',error:'失败',interrupted:'异常中断',cancelled:'已取消',pausing:'正在暂停',cancelling:'正在取消'};
const fmTaskKinds={copy:'复制',move:'移动',upload:'上传',compress:'压缩',extract:'解压',hash:'文件哈希'};
const fmArchiveTask=x=>x.kind==='compress'||x.kind==='extract';
function fmArchiveStages(x){
 if(!fmArchiveTask(x))return null;
 const labels=x.kind==='compress'?['准备','压缩','校验','保存']:['准备','读取压缩包','解析校验','解压保存'];
 const finished=x.state==='success',step=finished?4:Number.isInteger(x.archive_step)?Math.max(0,Math.min(4,x.archive_step)):x.state==='queued'?0:null;
 // Older persisted tasks may not have stage metadata. Do not invent a percentage.
 if(step===null)return null;
 const track=el('div',undefined,'fmArchiveStages'),status=el('small',finished?'全部阶段已完成':step?'阶段 '+step+' / 4 · '+labels[step-1]:'等待执行 · 0 / 4','muted'),segments=el('div',undefined,'fmArchiveStageTrack');
 track.append(status,segments);
 labels.forEach((label,i)=>{const complete=finished||i+1<step,current=!finished&&i+1===step;const cell=el('span',label,complete?'fmArchiveStageDone':current?'fmArchiveStageCurrent':'');if(current)cell.setAttribute('aria-current','step');segments.append(cell);});
 return track;
}
function fmTaskProgress(x,compact=false){
 const wrap=el('div',undefined,'fmTaskProgress'),done=x.state==='receiving'?x.received:x.done,total=x.total,active=['receiving','running','pausing','cancelling'].includes(x.state),known=Number.isFinite(total)&&total>0,archive=fmArchiveTask(x);
 if(compact&&!archive)wrap.classList.add('fmTransferCompactProgress');
 if(x.inline){wrap.append(el('small',active?'原窗口执行中':x.state==='success'?'已完成':'请核对源与目标','muted'));return wrap;}
 const stages=fmArchiveStages(x);if(stages)wrap.append(stages);
 if(archive&&x.archive_members&&Number.isFinite(x.archive_members.total))wrap.append(el('small','已解压并校验 '+x.archive_members.done+' / '+x.archive_members.total+' 个文件','muted'));
 const parts=compact&&!archive?[]:[fmTaskKinds[x.kind]||x.kind];if(known){const pct=Math.min(100,Math.max(0,100*(done||0)/total));parts.push(fmFormatSize(done||0)+' / '+fmFormatSize(total)+' · '+(pct>0&&pct<10?pct.toFixed(1):String(Math.floor(pct)))+'%');}else if(done>0)parts.push(fmFormatSize(done)+(archive&&active?' 已处理（总量未确定）':''));else if(active)parts.push('等待统计进度');else if(archive&&x.state==='success')parts.push('100%');
 if(x.speed>0&&active)parts.push(fmFormatSize(x.speed)+'/s');
 wrap.append(el('small',parts.join(' · ')||'—','muted'));
 if(active||archive||known){const bar=el('progress',undefined,'fmTaskPhaseBar');bar.max=known?total:1;if(archive&&x.state==='success')bar.value=bar.max;else if(known)bar.value=Math.min(total,Math.max(0,done||0));else if(!active)bar.value=0;bar.style.width='100%';bar.setAttribute('aria-label','当前处理阶段进度');wrap.append(bar);}
 return wrap;
}
async function fmArchiveProgressDialog(job){
 const {d,body,footer}=editorModal(job.kind==='extract'?'解压任务进度':'压缩任务进度','',false,'fmArchiveProgressDialog');
 const status=el('strong','等待执行','fmTransferTaskStatus'),message=el('p','','muted'),target=el('p','目标：'+job.path,'fmArchiveTarget'),detail=el('div'),hint=el('small','','muted'),cancel=button('取消任务',cancelTask,'danger');
 body.append(status,target,message,detail,el('small','关闭窗口不影响任务，可在传输中心继续查看进度。','muted'),hint);footer.append(cancel);
 let polling=false,acting=false,terminal=false,generation=0,current=job,timer;
 function render(x){
  current=x;status.textContent=fmTaskStates[x.state]||x.state;status.setAttribute('data-task-state',x.state);message.textContent=x.message||'';detail.replaceChildren(fmTaskProgress(x));hint.textContent='';
  terminal=['success','cancelled','paused','error','interrupted'].includes(x.state);
  cancel.hidden=!['queued','running'].includes(x.state);cancel.disabled=acting;footer.hidden=cancel.hidden;
  if(terminal&&timer!==undefined){clearInterval(timer);timer=undefined;}
 }
 async function cancelTask(){
  if(acting||!d.open||!['queued','running'].includes(current.state))return;
  acting=true;generation++;cancel.disabled=true;
  try{const x=await fmStorageCall('workspace_cancel',{}, {id:job.id});if(d.open)render(x);}
  catch(e){if(d.open)hint.textContent='取消任务失败：'+e.message;}
  finally{acting=false;cancel.disabled=false;}
 }
 async function poll(){
  if(!d.open||polling||acting||terminal)return;
  polling=true;const version=generation;
  try{const x=await fmStorageCall('workspace_task',{}, {id:job.id});if(d.open&&version===generation)render(x);}
  catch(e){if(d.open&&version===generation)hint.textContent='读取任务状态失败，正在重试：'+e.message;}
  finally{polling=false;}
 }
 d.uiDockResume=poll;render(job);
 if(!terminal){timer=setInterval(poll,750);d.addEventListener('close',()=>{if(timer!==undefined)clearInterval(timer);},{once:true});await poll();}
}
function fmHashResult(body,hashes){
 for(const k of ['md5','sha1','sha256']){if(!hashes?.[k])continue;const row=el('div',undefined,'fmShareRow'),info=el('div'),value=el('small',hashes[k]);value.style.overflowWrap='anywhere';info.append(el('strong',k.toUpperCase()),value);row.append(info,button('复制',()=>copy(hashes[k])));body.append(row);}
}
async function fmHashDialog(job){
 const {d,body,footer}=editorModal('文件哈希',job.path,false,'fmHashDialog');footer.hidden=true;
 let busy=false,terminal=false;
 const status=el('p','等待计算…','muted'),detail=el('div'),results=el('div'),cancel=button('取消计算',async()=>{cancel.disabled=true;try{const x=await fmStorageCall('workspace_cancel',{}, {id:job.id});render(x);}catch(e){cancel.disabled=false;throw e;}});
 body.append(status,detail,results,cancel);
 function render(x){
  status.textContent=(fmTaskStates[x.state]||x.state)+' · '+(x.message||'');
  detail.replaceChildren(fmTaskProgress(x));results.replaceChildren();
  if(x.state==='success')fmHashResult(results,x.hashes);
  cancel.hidden=!['queued','running'].includes(x.state);
  cancel.disabled=false;terminal=['success','cancelled','paused','error','interrupted'].includes(x.state);
 }
 async function poll(){if(!d.open||busy||terminal)return;busy=true;try{const x=await fmStorageCall('workspace_task',{}, {id:job.id});if(d.open)render(x);}catch(e){if(d.open)status.textContent='读取任务状态失败，正在重试：'+e.message;}finally{busy=false;}}
 d.uiDockResume=poll;render(job);const timer=setInterval(poll,750);d.addEventListener('close',()=>clearInterval(timer),{once:true});await poll();
}
function fmTransferDayText(d){return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');}
function fmTransferParseDay(value){
 const match=/^(\d{4})-(\d{2})-(\d{2})$/.exec(value||'');if(!match)return null;
 const [,y,m,day]=match.map(Number);if(y<1970||y>9999)return null;
 const date=new Date(y,m-1,day);return date.getFullYear()===y&&date.getMonth()===m-1&&date.getDate()===day?date:null;
}
function fmTransferDateBounds(mode,from='',to='',now=new Date()){
 if(mode==='all')return {};
 let start,last;
 if(['1','7','15','30'].includes(mode)){last=new Date(now);last.setHours(0,0,0,0);start=new Date(last);start.setDate(start.getDate()-Number(mode)+1);}
 else if(mode==='single'||mode==='range'){start=fmTransferParseDay(from);last=mode==='single'&&start?new Date(start):fmTransferParseDay(to);}
 if(!start||!last)throw Error('请选择有效日期');
 if(start>last)throw Error('开始日期不能晚于结束日期');
 const before=new Date(last);before.setDate(before.getDate()+1);
 return {created_from:start.getTime()/1000,created_before:before.getTime()/1000};
}
function fmTransferDuration(x){
 if(x.state==='success'&&x.rapid===true)return '秒传';
 if(!Number.isFinite(x.elapsed_seconds)||x.elapsed_seconds<0)return '用时 —';
 const t=x.elapsed_seconds;
 if(t<1)return '用时 '+(t===0?'0 秒':'<1 秒');
 let n=Math.floor(t),parts=[];for(const [unit,size] of [['天',86400],['小时',3600],['分',60],['秒',1]]){const count=Math.floor(n/size);n%=size;if(count||unit==='秒'&&!parts.length)parts.push(count+' '+unit);}
 return '用时 '+parts.join(' ');
}
async function fmTransferCenter(){
 if(fmRestoreDockExisting('transfer'))return;
 const {d,body,footer}=editorModal('全局传输中心','服务端独立执行；关闭窗口不影响已入队任务。中断或目标已存在时须人工核对。',false,'archiveHistoryDialog fmTransferCenterDialog');
 let busy=false,clearing=false,savingWorkers=false,historyCount=0,page=1,revision=0,pending=false,searchTimer;
 const filter=el('select'),category=el('select'),dateMode=el('select'),search=el('input'),from=el('input'),to=el('input'),labels={receiving:'接收中',queued:'排队',running:'执行中',success:'成功',paused:'暂停',error:'失败',interrupted:'异常中断',cancelled:'已取消',pausing:'正在暂停',cancelling:'正在取消'};
 function options(select,values,initial){for(const [v,n] of values){const o=el('option',n);o.value=v;select.append(o);}select.value=initial;}
 options(category,[['','全部类型'],...Object.entries(fmTaskKinds)],'');category.setAttribute('aria-label','任务类型');
 options(filter,[['','全部状态'],...Object.entries(labels)],'');filter.setAttribute('aria-label','任务状态');
 options(dateMode,[['all','全部日期'],...['1','7','15','30'].map(n=>[n,'最近 '+n+' 天']),['single','指定日期'],['range','自定义范围']],readSystemPreferences().transferDateRange);dateMode.setAttribute('aria-label','日期筛选');dateMode.title='按创建时间筛选，最近天数包含今天';
 search.type='search';search.value='';search.maxLength=512;search.placeholder='搜索文件名、路径或类型';search.setAttribute('aria-label','搜索传输任务');
 const today=fmTransferDayText(new Date());for(const input of [from,to]){input.type='date';input.min='1970-01-01';input.value=today;}
 from.setAttribute('aria-label','开始日期');to.setAttribute('aria-label','结束日期');
 const controls=el('div',undefined,'fmTransferFilters'),main=el('div',undefined,'fmTransferFilterRow'),dates=el('div',undefined,'fmTransferDateFields'),fromLabel=el('label',undefined,'fmTransferDateField'),toLabel=el('label',undefined,'fmTransferDateField'),fromText=el('span','开始日期');
 fromLabel.append(fromText,from);toLabel.append(el('span','结束日期'),to);dates.append(fromLabel,toLabel);main.append(search,category,filter,dateMode);controls.append(main,dates);
 const feedback=el('small','','errorText'),summary=el('div','','muted fmTransferSummary'),results=el('div',undefined,'fmTransferResults');feedback.hidden=true;feedback.setAttribute('role','alert');controls.append(feedback);body.append(controls,summary,results);
 const count=el('span','第 1 页 / 共 0 条','muted'),prev=button('上一页',()=>movePage(-1)),next=button('下一页',()=>movePage(1));prev.disabled=next.disabled=true;
 const workerSelect=el('select',undefined,'fmTransferWorkers');
 options(workerSelect,[1,2,4,8,16].map(n=>[String(n),'并发 '+n+' 线程']),'4');
 workerSelect.setAttribute('aria-label','传输并发线程');workerSelect.title='单个网盘文件的最大下载及上传并发数，默认4；网盘限流、文件大小或内存不足时自动降低，新开始任务生效';
 workerSelect.disabled=true;
 workerSelect.onchange=async()=>{
  if(savingWorkers)return;savingWorkers=true;workerSelect.disabled=true;revision++;pending=false;
  try{
   const r=await fmStorageCall('workspace_transfer_workers',{}, {workers:Number(workerSelect.value)});
   workerSelect.value=String(r.workers);notice('并发已设置为 '+r.workers+' 线程，对新开始的传输生效');
  }finally{savingWorkers=false;workerSelect.disabled=false;if(d.open)await draw(true);}
 };
 const clearHistory=button('清空记录',async()=>{
  if(clearing||!historyCount)return;
  clearing=true;clearHistory.disabled=true;
  try{
   if(!await uiConfirm('清空所有分类、所有分页的已结束传输记录？\n已结束记录默认保留 30 天。正在执行、排队、暂停以及可重试的失败任务将保留。此操作仅清除记录，不删除传输文件或暂存文件。',{title:'清空传输记录',confirmText:'清空记录',tone:'warning'}))return;
   if(!d.open)return;
   revision++;pending=false;clearSearchTimer();
   const r=await fmStorageCall('workspace_clear_history',{}, {confirm:true});
   notice('已清空 '+r.cleared+' 条历史记录'+(r.remaining?'，保留 '+r.remaining+' 条待处理任务':''));
   page=1;results.scrollTop=0;historyCount=0;
  }finally{clearing=false;clearHistory.disabled=!historyCount;if(d.open)await draw(true);}
 },'danger');
 clearHistory.disabled=true;clearHistory.title='已结束记录最多保留 30 天；手动清空不删除文件或待处理任务';
 function updateDates(){dates.hidden=!['single','range'].includes(dateMode.value);toLabel.hidden=dateMode.value!=='range';fromText.textContent=dateMode.value==='single'?'日期':'开始日期';from.setAttribute('aria-label',fromText.textContent);}
 function clearSearchTimer(){if(searchTimer!==undefined){clearTimeout(searchTimer);searchTimer=undefined;}}
 function changed(delay=false){page=1;revision++;results.scrollTop=0;prev.disabled=next.disabled=true;clearSearchTimer();if(delay){pending=false;searchTimer=setTimeout(()=>{searchTimer=undefined;draw(true).catch(fail);},250);return;}return draw(true);}
 function movePage(delta){if(delta<0?prev.disabled:next.disabled)return;page+=delta;revision++;results.scrollTop=0;return draw(true);}
 category.onchange=filter.onchange=()=>changed();dateMode.onchange=()=>{updateDates();return changed();};from.onchange=to.onchange=()=>changed();search.oninput=()=>changed(true);search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();return changed();}};updateDates();
 function showError(message){feedback.textContent=message;feedback.hidden=!message;}
 async function draw(force=false){
  if(!d.open||clearing||savingWorkers||!force&&searchTimer!==undefined)return;
  if(busy){if(force)pending=true;return;}
  let criteria;try{criteria={page,page_size:readSystemPreferences().transferPageSize,kind:category.value,state:filter.value,query:search.value.trim(),...fmTransferDateBounds(dateMode.value,from.value,to.value)};}catch(e){showError(e.message);results.replaceChildren();summary.textContent='';count.textContent='第 1 页 / 共 0 条';prev.disabled=next.disabled=true;return;}
  busy=true;const requestRevision=revision;
  try{
   const r=await fmStorageCall('workspace_tasks',{},criteria);if(!d.open||requestRevision!==revision)return;
   showError('');workerSelect.value=String(r.transfer_workers||4);workerSelect.disabled=false;historyCount=r.history_count||0;clearHistory.disabled=clearing||!historyCount;page=r.page;count.textContent='第 '+page+' 页 / 共 '+r.total+' 条';prev.disabled=page<=1;next.disabled=page*r.page_size>=r.total;
   const chips=Object.entries(r.stats||{}).filter(([,v])=>v>0).map(([k,v])=>{const chip=el('span',(labels[k]||k)+' '+v,'fmTransferStateChip');chip.setAttribute('data-task-state',k);return chip;});
   summary.replaceChildren(...(chips.length?chips:[el('small','暂无匹配任务','muted')]));const scrollTop=results.scrollTop||0;results.replaceChildren();
 if(!r.tasks.length){const empty=el('div',undefined,'fmTransferEmpty');empty.append(el('strong','暂无匹配任务'),el('small','可调整任务类型、搜索、状态或日期筛选。','muted'));results.append(empty);}
 for(const x of r.tasks){
 const row=el('article',undefined,'fmShareRow'),head=el('div',undefined,'fmTransferTaskHead'),title=el('div',undefined,'fmTransferTaskTitle'),kind=el('span',fmTaskKinds[x.kind]||x.kind,'fmTransferTaskKind'),status=el('span',labels[x.state]||x.state,'fmTransferTaskStatus'),meta=el('div',undefined,'fmTransferTaskMeta'),actions=el('div',undefined,'fmRowActions fmTransferTaskActions');
 row.setAttribute('data-task-state',x.state);row.dataset.taskKind=x.kind;status.setAttribute('data-task-state',x.state);
 const name=el('strong',x.path||'未命名任务');name.title=name.textContent;
 const duration=el('small',fmTransferDuration(x),'fmTransferDuration'+(x.state==='success'&&x.rapid===true?' rapid':' muted'));duration.title=x.state==='success'&&x.rapid===true?'网盘已确认秒传命中':'实际执行用时，不含排队及暂停时间';
 const right=el('div',undefined,'fmTransferTaskRight');right.append(duration,status);
 title.append(kind,name);head.append(title,right);row.append(head);
 const services={webdav:'WebDAV',github:'GitHub',server:'服务器',local:'本地',netdisk:'网盘'};
 const targetLabel=x.target_label||services[x.scope?.service]||'未知空间',sourceLabel=x.source_label||(x.source?services[x.source.service]:x.source_path?targetLabel:x.kind==='upload'?'本机上传':'');
 function endpoint(caption,label,p=''){
  const box=el('div',undefined,'fmTransferEndpoint'),tag=el('span',caption+'：','muted'),value=el('strong',label);value.title=label;box.title=label+(p?' / '+p:'');box.setAttribute('aria-label',caption+'：'+box.title);box.append(tag,value);
  if(p){const path=el('span',' / '+p,'fmTransferEndpointPath');path.title=p;box.append(path);}return box;
 }
 meta.classList.add('fmTransferEndpointRow');
 if(sourceLabel)meta.append(endpoint('来源',sourceLabel,x.source_path||''));
 meta.append(endpoint('目标',targetLabel));row.append(meta);
 // The status chip already conveys ordinary completion; retain all errors and specific messages.
 if(x.message&&!(x.state==='success'&&['传输完成并校验','哈希计算完成'].includes(x.message))){
  const msg=el('p',x.message,'fmTransferTaskMessage');msg.title=x.message;row.append(msg);
 }
 const bottom=el('div',undefined,'fmTransferTaskBottom');bottom.append(fmTaskProgress(x,true));
 if(Number.isFinite(x.created)){const created=new Date(x.created*1000),full=created.toLocaleString('zh-CN',{hour12:false}),short=String(created.getMonth()+1).padStart(2,'0')+'-'+String(created.getDate()).padStart(2,'0')+' '+String(created.getHours()).padStart(2,'0')+':'+String(created.getMinutes()).padStart(2,'0')+':'+String(created.getSeconds()).padStart(2,'0');const time=el('small','创建 '+short,'muted fmTransferCreated');time.title='创建：'+full;bottom.append(time);}
 row.append(bottom);
 const act=(label,action)=>button(label,async()=>{if(action==='workspace_retry'&&x.kind!=='hash'&&!await uiConfirm('请先确认目标路径不存在。重新执行不会覆盖既有文件。',{title:'重试任务',confirmText:'重试'}))return;await fmStorageCall(action,{}, {id:x.id,confirm:true});await draw(true);});
 if(!x.inline&&['running','queued'].includes(x.state))actions.append(act('暂停','workspace_pause'));
 if(!x.inline&&['paused','error','interrupted'].includes(x.state)){actions.append(act('继续/重试','workspace_retry'));if(x.kind!=='hash')actions.append(button('核对结果',async()=>{if(!await uiConfirm('仅验证现有目标内容，不覆盖文件。确认核对？'))return;await fmStorageCall('workspace_reconcile',{}, {id:x.id,confirm:true});await draw(true);}));}
 if(x.kind==='hash')actions.append(button(x.state==='success'?'查看哈希':'查看详情',()=>fmHashDialog(x)));
 if(fmArchiveTask(x))actions.append(button('查看进度',()=>fmArchiveProgressDialog(x)));
 if(x.state==='receiving')actions.append(button('选择原文件续传',()=>fmResumePicker(x,()=>draw(true))));
 if(!x.inline&&['queued','running','paused','error','interrupted','receiving'].includes(x.state))actions.append(act('取消','workspace_cancel'));
 if(actions.children.length)row.append(actions);results.append(row);}
   results.scrollTop=scrollTop;
  }catch(e){if(d.open&&requestRevision===revision)showError('读取任务失败：'+e.message);}
  finally{busy=false;if(pending&&d.open){pending=false;await draw(true);}}
 }
 d.uiDockResume=()=>draw(true);const timer=setInterval(()=>draw(),1500);d.addEventListener('close',()=>{clearInterval(timer);clearSearchTimer();},{once:true});
 const pager=el('div',undefined,'fmTransferPager'),tools=el('div',undefined,'fmTransferFooterTools');pager.append(prev,count,next);tools.append(workerSelect,clearHistory,button('清理暂存',async()=>{if(!await uiConfirm('清理已完成、已取消及超过24小时的孤立上传暂存，并清理已取消任务的已知 SFTP 断点文件；保留可续传任务。',{title:'清理暂存',confirmText:'清理'}))return;const r=await fmStorageCall('workspace_cleanup',{}, {confirm:true});notice('已清理 '+(r.removed+(r.remote_removed||0))+' 个暂存文件 · '+fmFormatSize(r.bytes+(r.remote_bytes||0))+(r.errors?.length?'；部分远程清理失败：'+r.errors.join('；'):''),!!r.errors?.length);await draw(true);}),button('刷新',()=>{clearSearchTimer();return draw(true);}),button('关闭',()=>d.close(),'primary'));footer.append(pager,tools);await draw();
}
async function fmRecycleCenter(){
 if(fmRestoreDockExisting('recycle'))return;
 const {d,body,footer}=editorModal('文件回收站','同存储隔离保留，不自动永久删除；恢复时禁止覆盖原路径。',false,'archiveHistoryDialog fmRecycleCenterDialog');
 let page=1,busy=false,total=0;const count=el('span','','muted'),prev=button('上一页',()=>{if(!busy){page--;return draw();}}),next=button('下一页',()=>{if(!busy){page++;return draw();}}),refresh=button('刷新',()=>{if(!busy)return draw();}),clear=button('一键清空',clearAll,'danger');
 clear.disabled=true;clear.title='永久删除所有分页、所有存储中可安全清理的回收记录';
 function setBusy(value){busy=value;clear.disabled=value||!total;refresh.disabled=value;for(const b of body.querySelectorAll('button'))b.disabled=value;if(value)prev.disabled=next.disabled=true;}
 async function draw(){const r=await fmStorageCall('workspace_recycle_list',{}, {page,page_size:readSystemPreferences().recyclePageSize});if(!d.open)return;page=r.page;total=r.total;count.textContent='第 '+page+' 页 / 共 '+total+' 条';prev.disabled=busy||page<=1;next.disabled=busy||page*r.page_size>=total;clear.disabled=busy||!total;body.replaceChildren();for(const x of r.items){const row=el('div',undefined,'fmShareRow'),info=el('div');info.append(el('strong',x.path),el('small',x.scope.service+' · '+({moving:'移动结果待核对',recycled:'已移入回收站',purging:'正在清理'}[x.state]||x.state)+' · '+new Date(x.time*1000).toLocaleString(),'muted'));row.append(info);if(['recycled','moving'].includes(x.state)){row.append(button('恢复原位置',async()=>{if(busy||!await uiConfirm('恢复 '+x.path+'？原位置必须不存在。',{title:'回收站恢复',confirmText:'恢复'}))return;await fmStorageCall('workspace_restore',x.scope,{id:x.id,confirm:true});await draw();}));}if(['recycled','purging'].includes(x.state)){const cloud=x.scope.service==='netdisk',actionLabel=cloud?'直接删除':'永久删除',recursive=x.native_recursive&&x.directory;
       row.append(button(x.state==='purging'?'继续清理':actionLabel,async()=>{const description=cloud?'跳过 IP Sync 回收站，最终恢复规则由网盘决定。':'此操作不可恢复，仅清理已回收对象。';if(busy||!await uiConfirm(actionLabel+' '+x.path+' 及其内容？'+description+(recursive?'\n文件夹按网盘原生操作处理其当前全部内容，不逐个统计数量和容量。':''),{title:actionLabel,confirmText:actionLabel,tone:'warning'}))return;await fmStorageCall('workspace_purge',x.scope,{id:x.id,confirm:true,...(recursive?{native_recursive_confirm:true}:{})});await draw();}));}body.append(row);}if(!r.items.length)body.append(el('p','回收站为空','muted'));if(busy)for(const b of body.querySelectorAll('button'))b.disabled=true;}
 async function clearAll(){
  if(busy||!total)return;setBusy(true);
  try{
   const plan=await fmStorageCall('workspace_recycle_clear_plan');
   if(!d.open)return;
   if(!plan.count){notice('没有可安全清理的回收记录'+(plan.skipped?'；'+plan.skipped+' 条异常记录需人工核对':''));return;}
   if(!await uiConfirm('彻底清空所有存储、所有分页中的 '+plan.count+' 条回收记录？\n'+(plan.netdisk_count?'其中 '+plan.netdisk_count+' 条网盘记录将直接删除，最终恢复规则由网盘决定；其他记录清理后无法恢复。':'清理后无法恢复。')+'不会删除原位置的文件。'+(plan.native_recursive?'\n网盘文件夹按原生操作处理其当前全部内容，不逐个统计数量和容量。':'')+(plan.skipped?'\n另有 '+plan.skipped+' 条异常状态记录将保留。':''),{title:'确认清空回收站',confirmText:'清空回收站',tone:'danger'}))return;
   count.textContent='正在清空回收站…';
   const r=await fmStorageCall('workspace_recycle_clear',{}, {token:plan.token,confirm:true,...(plan.native_recursive?{native_recursive_confirm:true}:{})});
   const summary='已清理 '+r.cleared+' 条；失败 '+r.failed+' 条；剩余 '+r.remaining+' 条'+(r.skipped?'（含 '+r.skipped+' 条异常状态）':'');
   notice(summary,!!(r.failed||r.remaining));page=1;
   if(d.open&&r.errors?.length){const message=r.errors.map(x=>x.path+'：'+x.error).join('\n');await uiConfirm(summary+'\n'+message,{title:'部分回收记录未清理',confirmText:'完成',tone:'warning'});}
  }finally{setBusy(false);if(d.open)await draw();}
 }
 footer.append(prev,count,next,clear,refresh,button('关闭',()=>d.close(),'primary'));d.uiDockResume=()=>{if(!busy)return draw();};await draw();
}
const fmUploading=new Set();
function fmResumePicker(job,refresh){
 const input=el('input');input.type='file';input.onchange=async()=>{const file=input.files?.[0];if(!file)return;try{await fmResumeUpload(job,file);notice('剩余文件内容已接收，等待传输');}catch(e){notice(e.message,true);}finally{await refresh();}};input.click();
}
async function fmResumeUpload(job,file){
 if(file.size!==job.total)throw Error('请选择与原任务大小一致的文件');
 if(fmUploading.has(job.id))throw Error('该文件正在接收');
 fmUploading.add(job.id);
 try{
  let offset=0,received=null;
  do{
   const r=await fmStorageCall('workspace_upload_resume',{}, {id:job.id,size:file.size,offset});
   if(received!==null&&r.received!==received)throw Error('接收状态已变化，请重新选择文件');
   received=r.received;
   for(const h of r.hashes){
    const bytes=await file.slice(h.offset,h.offset+h.length).arrayBuffer();
    if(globalThis.crypto?.subtle){const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');if(digest!==h.sha256)throw Error('已接收内容与所选文件不匹配');}
    else{let binary='';const a=new Uint8Array(bytes);for(let i=0;i<a.length;i+=16384)binary+=String.fromCharCode(...a.subarray(i,i+16384));await fmStorageCall('workspace_upload_chunk',{}, {id:job.id,offset:h.offset,content:btoa(binary)});}
   }
   offset=r.next;
  }while(offset<received);
  await fmSendUpload(job.id,file,received,()=>{});
 }finally{fmUploading.delete(job.id);}
}
async function fmChunkUpload(scope,path,file,progress){
 const job=await fmStorageCall('workspace_enqueue',scope,{kind:'upload',path,size:file.size,confirm:true});
 fmUploading.add(job.id);
 try{return await fmSendUpload(job.id,file,0,progress);}catch(e){throw Error(e.message+'；暂存任务 '+job.id+' 可在传输中心选择原文件续传或取消');}finally{fmUploading.delete(job.id);}
}
async function fmSendUpload(id,file,offset,progress){
 for(;offset<file.size;){const bytes=new Uint8Array(await file.slice(offset,offset+1048576).arrayBuffer());let binary='';for(let pos=0;pos<bytes.length;pos+=16384)binary+=String.fromCharCode(...bytes.subarray(pos,pos+16384));const r=await fmStorageCall('workspace_upload_chunk',{}, {id,offset,content:btoa(binary)});offset=r.received;progress(offset,file.size);}await fmStorageCall('workspace_upload_finish',{}, {id});return id;
}

const fmSameScope=(a,b)=>!!a&&!!b&&a.service===b.service&&a.profile_id===b.profile_id&&(a.service!=='github'||a.owner===b.owner&&a.repo===b.repo&&a.branch===b.branch);
const fmParent=p=>p.includes('/')?p.slice(0,p.lastIndexOf('/')):'';
const fmJoin=(folder,name)=>(folder?folder+'/':'')+name;
function fmTopItems(items){return items.filter(e=>!items.some(p=>p.directory&&p.path!==e.path&&e.path.startsWith(p.path+'/')));}
function fmClipboardSet(scope,items){fmClipboard={scope:{...scope},items:fmTopItems(items).map(e=>({...e}))};for(const b of document.querySelectorAll('[data-fm-id="fmPaste"]'))b.disabled=b.dataset.pasteReady!=='1';notice('已复制 '+fmClipboard.items.length+' 项，打开目标目录后粘贴');}
function fmUniqueCopyName(item,folder,entries,source,dest){
 const occupied=new Set(entries.map(e=>e.name));let name=item.name;
 if(!occupied.has(name))return name;
 if(!fmSameScope(source,dest)||fmJoin(folder,name)!==item.path)return name;
 const dot=item.directory?-1:name.lastIndexOf('.'),stem=dot>0?name.slice(0,dot):name,ext=dot>0?name.slice(dot):'';
 for(let i=1;i<=1000;i++){const candidate=stem+' - 副本'+(i===1?'':' ('+i+')')+ext;if(!occupied.has(candidate))return candidate;}
 throw Error('副本名称过多，请先清理或选择其他目录');
}
// Window transfers and 万物互传 use independent confirmation interfaces.
function fmWindowConflictDialog({action,conflict=null,index=0,count=0,planCount=0,destLabel='',folder=''}){
 const verb=action==='move'?'移动':'复制',item=conflict?.item,id='fm-conflict-'+(++decisionSerial);
 // A compact decision, not a floating editor window. Close/Escape cancels
 // the entire pending batch; no file is submitted before conflict decisions.
 const d=el('dialog',undefined,'fmDropConflictDialog');
 d.dataset.windowChrome='true';d.setAttribute('aria-labelledby',id);d.setAttribute('aria-describedby',id+'-message');
 const head=el('header',undefined,'fmConflictHead'),title=el('h2','同名文件处理');title.id=id;
 const close=button('×',()=>d.close(),'fmConflictClose');close.title='取消本次'+verb;close.setAttribute('aria-label','取消本次'+verb);head.append(title,close);
 const body=el('div',undefined,'fmConflictBody'),message=el('div',undefined,'fmConflictMessage');message.id=id+'-message';
 const summary=el('div',undefined,'fmConflictSummary'),info=el('div',undefined,'fmConflictInfo'),meta=el('small',conflict?'目标存在同名'+(item.directory?'文件夹':'文件'):verb+'目标','fmConflictMeta');
 const name=el('strong',conflict?item.name:destLabel),detail=el('small',conflict?'/'+conflict.target:'/'+folder,'fmConflictPath');
 name.title=name.textContent;detail.title=detail.textContent;info.append(meta,name,detail);
 const badge=el('span',conflict?(count>1?index+' / '+count:'同名'):planCount+' 项','fmConflictCount'+(conflict?' warning':''));
 summary.append(fmColoredIcon(conflict?item:{directory:true,name:folder||destLabel}),info,badge);
 const guidance=el('p',conflict?'选择同名处理方式，其他项目正常'+verb+'。':'当前未发现同名文件，选择操作后开始'+verb+'。','fmConflictGuide');
 message.append(summary,guidance);
 const label=el('label',undefined,'fmWindowConflictApply'),check=el('input');check.type='checkbox';label.append(check,el('span','对本次所有重复文件执行此操作'));
 body.append(message,label);
 if(conflict?.reason)body.append(el('small',conflict.reason+'；可选择跳过或保留两者。','muted fmWindowConflictReason'));
 const footer=el('footer',undefined,'fmConflictActions');let result={choice:'cancel',all:false};
 function finish(choice){result={choice,all:check.checked};d.close();}
 const skip=button('跳过同名',()=>finish('skip')),keep=button('保留两者',()=>finish('keep')),overwrite=button(verb+'并覆盖',()=>finish('overwrite'),'primary');
 keep.disabled=!!conflict&&!conflict.keepTarget;overwrite.disabled=!!conflict&&!conflict.replace;footer.append(skip,keep,overwrite);d.append(head,body,footer);
 return new Promise(resolve=>{d.addEventListener('close',()=>{d.remove();resolve(result);},{once:true});document.body.append(d);d.showModal();close.focus();});
}
function fmWindowCopyConfirm({action,plans,destLabel,folder,notes}){
 const verb=action==='move'?'移动':'复制',{d,body,footer}=editorModal('确认'+verb,'',false,'fmWindowTransferDialog');
 d.style.setProperty('--fwt-height','220px');
 body.append(el('p','将 '+plans.length+' 项'+verb+'到以下位置？','fmWindowTransferDescription'));
 const card=el('div',undefined,'fmWindowConflictFile'),info=el('div'),name=el('strong',destLabel),detail=el('small','/'+folder,'muted');name.title=destLabel;detail.title=folder;info.append(name,detail);card.append(info);body.append(card);if(notes.length)body.append(el('small','另有 '+notes.length+' 项无法处理，将跳过。','muted'));
 let confirmed=false;const cancel=button('取消',()=>d.close());footer.append(cancel,button(verb,()=>{confirmed=true;d.close();},'primary'));cancel.focus();
 return new Promise(resolve=>d.addEventListener('close',()=>resolve(confirmed),{once:true}));
}
function fmTransferConfirmDialog({action,plans,conflicts=[],sourceLabel,destLabel,folder,notes=[]}){
 const moving=action==='move',verb=moving?'移动':'复制',all=[...plans,...conflicts],count=all.length,sourceDirs=[...new Set(all.map(x=>fmParent(x.item.path)))],sourcePath=sourceDirs.length===1?'/'+sourceDirs[0]:'多个目录',title='确认'+verb;
 const {d,body,footer}=editorModal(title,'',false,'fmTransferConfirmDialog');
 d.style.setProperty('--ftc-height',Math.min(650,475+Math.min(4,Math.max(0,count-1))*48)+'px');
 const header=el('div',undefined,'fmTransferConfirmSummary'),intro=el('div'),badge=el('span',moving?'移动':'复制','fmTransferConfirmBadge'+(moving?' move':'')),total=all.reduce((n,x)=>n+(Number.isFinite(x.item.size)&&!x.item.directory?x.item.size:0),0);
 intro.append(el('h3',verb+' '+count+' 项'),el('small',(total?fmFormatSize(total)+' · ':'')+(moving?'核对后执行移动':'保留源文件'),'muted'));header.append(badge,intro);
 const route=el('div',undefined,'fmTransferConfirmRoute');
 function endpoint(tag,label,path){const card=el('section',undefined,'fmTransferConfirmEndpoint'),caption=el('small',tag,'muted'),name=el('strong',label),where=el('span',path||'/','fmTransferConfirmPath');name.title=label;where.title=path;card.append(caption,name,where);return card;}
 const direction=el('span','→','fmTransferConfirmArrow');direction.setAttribute('aria-hidden','true');route.append(endpoint('来源',sourceLabel,sourcePath),direction,endpoint('目标',destLabel,'/'+folder));
 const list=el('div',undefined,'fmTransferConfirmItems'),head=el('div',undefined,'fmTransferConfirmListHead');head.append(el('strong','传输项目'),el('small',count+' 项','muted'));
 for(const x of all){const row=el('div',undefined,'fmTransferConfirmItem'),info=el('div',undefined,'fmTransferConfirmFile'),name=el('strong',x.item.name),detail=el('small','/'+x.item.path,'muted');name.title=x.item.name;detail.title=x.item.path;const renamed=x.target!==fmJoin(folder,x.item.name);if(renamed)detail.textContent='目标名称：'+x.target.split('/').pop();else if(x.keepTarget)detail.title='来源：/'+x.item.path+'；保留两者时：/'+x.keepTarget;info.append(name,detail);row.append(fmColoredIcon(x.item),info);
  if(conflicts.includes(x)){const state=el('span',x.replace?'同名 · 可覆盖':x.keepTarget?'同名':'仅跳过','fmTransferConfirmConflict');state.title=x.reason||x.target;row.append(state);}else row.append(el('small',x.item.directory?'文件夹':fmFormatSize(x.item.size),'muted fmTransferConfirmSize'));
  list.append(row);
 }
 const section=el('section',undefined,'fmTransferConfirmCard');section.append(head,list);
 const hint=el('div',undefined,'fmTransferConfirmHint'+(moving||conflicts.length?' warning':''));
 hint.textContent=(conflicts.length?'已发现 '+conflicts.length+' 项同名。':'未发现同名项目。')+' 文件夹或类型冲突不直接覆盖；无法安全覆盖的项目会跳过。'+(notes.length?' 另有 '+notes.length+' 项无法传输，将跳过。':'')+(moving?' 移动先核对目标，再处理源文件。':'');
 const policy=el('section',undefined,'fmTransferPolicy'),policyHead=el('strong','同名文件处理'),options=el('div',undefined,'fmTransferPolicyOptions');let selected='skip';
 for(const [key,title,detail] of [['skip','跳过','继续其他项目'],['keep','保留两者','新文件使用副本名'],['overwrite','覆盖','替换已核对的文件']]){
  const label=el('label',undefined,'fmTransferPolicyOption'),radio=el('input'),copy=el('span');radio.type='radio';radio.name='fmExchangeConflictPolicy';radio.value=key;radio.checked=key==='skip';radio.addEventListener('change',()=>{if(radio.checked)selected=key;});copy.append(el('strong',title),el('small',detail,'muted'));label.append(radio,copy);options.append(label);
 }
 policy.append(policyHead,options);body.append(header,route,section,policy,hint);
 let result='cancel';const finish=value=>{result=value;d.close();};
 const cancel=button('取消',()=>finish('cancel'));footer.append(cancel,button('确认'+verb,()=>finish(selected),'primary'));
 cancel.focus();
 return new Promise(resolve=>d.addEventListener('close',()=>resolve(result),{once:true}));
}
function fmConflictCopyName(item,folder,occupied){
 const dot=item.directory?-1:item.name.lastIndexOf('.'),stem=dot>0?item.name.slice(0,dot):item.name,ext=dot>0?item.name.slice(dot):'';
 for(let i=1;i<=1000;i++){const suffix=' - 副本'+(i===1?'':' ('+i+')')+ext;let base=stem;while(base&&new TextEncoder().encode(base+suffix).length>255)base=Array.from(base).slice(0,-1).join('');if(!base)return null;const name=base+suffix,key=name.toLocaleLowerCase();if(!occupied.has(key)){occupied.add(key);return fmJoin(folder,name);}}
 return null;
}
async function fmRunTransfer(action,source,items,dest,folder,{duplicate=false,paste=false,drop=false,exchange=false,progress=()=>{},onConfirmed=()=>{},sourceLabel='',destLabel=''}={}){
 const targets=fmTopItems(items);if(!targets.length)return {done:0,errors:[],notes:[]};
 const listing=await fmStorageCall('list',dest,{path:folder}),entries=[...(listing.entries||[])],plans=[],conflicts=[],notes=[],reserved=new Set();
 // Reserve source names before generating alternate targets, so a batch can
 // never choose the same destination for two items.
 const occupied=new Set([...entries.map(e=>e.name),...targets.map(e=>e.name)].map(n=>n.toLocaleLowerCase()));
 for(const item of targets){
  const name=duplicate&&action==='copy'?fmUniqueCopyName(item,folder,entries,source,dest):item.name,target=fmJoin(folder,name);
  if(fmSameScope(source,dest)&&(target===item.path||item.directory&&target.startsWith(item.path+'/'))){notes.push(item.name+'：源与目标重叠，已跳过');continue;}
  const key=name.toLocaleLowerCase(),existing=entries.find(e=>e.name.toLocaleLowerCase()===key);
  if(reserved.has(key)){notes.push(item.name+'：与本批其他目标同名，已跳过');continue;}reserved.add(key);occupied.add(key);
  if(existing){
   const conflict={item,target,reason:item.directory||existing.directory?'文件夹或类型冲突':existing.name!==name?'名称大小写冲突':''};
   {
    conflict.keepTarget=fmConflictCopyName(item,folder,occupied);
    if(!conflict.reason){try{progress('核对同名目标：'+name);conflict.replace=await fmStorageCall('workspace_copy_conflict',dest,{path:target});}catch(e){conflict.reason='无法安全覆盖：'+e.message;}}
   }
   conflicts.push(conflict);continue;
  }
  plans.push({item,target});entries.push({name});
 }
 const scopeText=x=>x.service+' · '+x.profile_id+(x.service==='github'?' · '+x.owner+'/'+x.repo+' @ '+x.branch:'');
 // Resolve every conflict before writing anything. The apply-all choice
 // lives only in this invocation and never changes a future transfer.
 const labels={sourceLabel:sourceLabel||scopeText(source),destLabel:destLabel||scopeText(dest)};
 const cancelled=()=>({done:0,errors:[],notes:[],cancelled:true});
 function resolveConflict(conflict,choice){
  if(choice==='overwrite'&&conflict.replace)plans.push(conflict);
  else if(choice==='keep'&&conflict.keepTarget)plans.push({item:conflict.item,target:conflict.keepTarget,renamed:true});
  else notes.push(conflict.item.name+(choice==='overwrite'?'：不支持安全覆盖，已跳过':'：同名目标已跳过'));
 }
 if(plans.length||conflicts.length){
  if(exchange){
   const choice=await fmTransferConfirmDialog({action,plans,conflicts,...labels,folder,notes});
   if(choice==='cancel')return cancelled();
   for(const conflict of conflicts)resolveConflict(conflict,choice);
  }else if(conflicts.length){
   let apply=null;
   for(const [index,conflict] of conflicts.entries()){
    if(apply){resolveConflict(conflict,apply);continue;}
    const answer=await fmWindowConflictDialog({action,conflict,index:index+1,count:conflicts.length});
    if(answer.choice==='cancel')return cancelled();
    if(answer.all)apply=answer.choice;
    resolveConflict(conflict,answer.choice);
   }
  }else if(drop){
   // Every cross-window drop must get the same explicit decision, even when
   // there are no same-name targets. The three choices then all copy the
   // non-conflicting plans; close/Escape submits nothing.
   const answer=await fmWindowConflictDialog({action,planCount:plans.length,destLabel:labels.destLabel,folder});
   if(answer.choice==='cancel')return cancelled();
  }else if(!paste&&!await fmWindowCopyConfirm({action,plans,...labels,folder,notes}))return cancelled();
 }
 onConfirmed();
 let done=0;const errors=[],jobs=[];
 for(const {item,target,replace,renamed} of plans){progress('正在'+(action==='copy'?'复制':'移动')+' '+(done+errors.length+1)+'/'+plans.length+'：'+item.name);try{
   const native=action==='move'&&source.service==='server'&&dest.service==='server'&&source.profile_id===dest.profile_id;
   const relay=action==='move'&&(!!replace||source.service==='local'||dest.service==='local'||source.service==='netdisk'&&fmSameScope(source,dest)&&renamed);
   if(action==='move'&&source.service==='netdisk'&&fmSameScope(source,dest)){const r=await fmStorageCall('workspace_netdisk_move',source,{path:item.path,item_id:item.id,target,directory:!!item.directory,confirm:true,...(replace?{replace}:{})});done++;notes.push(item.name+'：已完成网盘内移动');continue;}
   if(action==='copy'&&(!item.directory||['local','server','netdisk'].includes(dest.service))){const job=await fmStorageCall('workspace_enqueue',dest,{kind:'copy',path:target,source:{...source,path:item.path,...(source.service==='netdisk'&&item.id?{item_id:item.id}:{})},directory:!!item.directory,confirm:true,...(replace?{replace}:{})});if(job.id)jobs.push(job.id);done++;notes.push(item.name+(replace?'：已加入覆盖任务':'：已加入传输中心'));continue;}
   const st=await fmStorageCall('stat',source,{path:item.path,netdisk_transfer:relay||source.service==='netdisk'||dest.service==='netdisk',...(source.service==='netdisk'&&item.id?{item_id:item.id}:{}),directory:!!item.directory,native_move:native,stream_tree:!native&&source.service==='server'&&dest.service==='server',move_check:action==='move',manual_dav:action==='move'&&source.service==='webdav',cross_move:action==='move'&&source.service==='webdav'&&!fmSameScope(source,dest)});
   const r=await fmStorageCall(action,source,{path:item.path,...(source.service==='netdisk'&&item.id?{item_id:item.id}:{}),target,version:st.version,directory:!!item.directory,confirm:true,destination:dest,...(relay?{verified_move:true}:{}),...(replace?{replace}:{}),allow_native_delete:st.webdav_native_delete_candidate===true});done++;if(r.recovery_path)notes.push(item.name+'：源端恢复备份 /'+r.recovery_path);
 }catch(e){errors.push(item.name+'：'+e.message);}}
 return {done,errors,notes,jobs};
}
function fmTransferReport(r){return '已受理或完成 '+r.done+' 项'+(r.errors.length?'，失败 '+r.errors.length+' 项：'+r.errors.join('；'):'')+(r.notes.length?'；'+r.notes.join('；'):'');}
// Remember only a successfully resolved destination, with no authorization
// data. It is independent from the file manager's current/left space.
const fmExchangeRightKey='fm.exchange.right';
function fmReadExchangeRight(){
 const saved=uiPreference(fmExchangeRightKey),scope=saved?.scope;
 if(!scope||!['webdav','server','github','local','netdisk'].includes(scope.service)||typeof scope.profile_id!=='string'||typeof saved.folder!=='string')return null;
 const clean={service:scope.service,profile_id:scope.profile_id};
 if(scope.service==='github')for(const k of ['owner','repo','branch']){
  if(typeof scope[k]!=='string'||!scope[k])return null;clean[k]=scope[k];
 }
 return {scope:clean,folder:saved.folder};
}
function fmRememberExchangeRight(scope,folder){
 const saved={scope:{service:scope.service,profile_id:scope.profile_id},folder};
 if(scope.service==='github')for(const k of ['owner','repo','branch'])saved.scope[k]=scope[k];
 uiRemember(fmExchangeRightKey,saved);
}
function fmTransferPane(connections,label,initial,options={}){
 const pane=el('section',undefined,'fmExchangePane'),heading=el('h3',label),type=el('select'),select=el('select'),repo=el('select'),branch=el('select'),nav=el('div',undefined,'fmExchangeNav'),crumb=el('nav',undefined,'fmTransferCrumbs'),pathInput=el('input'),list=el('div',undefined,'fmExchangeList'),status=el('p','','muted'),fields=el('div',undefined,'fmExchangeFields');
 let scope=null,folder='',entries=[],selected=new Set(),ready=false,busy=false,locked=false,seq=0,history=[],historyIndex=-1;
 const choices=fmConnectionOrder.flatMap(category=>fmSpaceOptions(connections,category)).filter(x=>x.service!=='netdisk'||!x.c.needs_reauth);
 for(const service of fmConnectionOrder){const o=el('option',fmServiceLabels[service]);o.value=service;type.append(o);}
 function fillSpaces(preferred=-1){
  select.replaceChildren();
  for(const [i,x] of choices.entries())if(x.category===type.value){const o=el('option',x.label);o.value=String(i);select.append(o);}
  if(!select.options.length){const o=el('option','暂无可用空间');o.value='';o.disabled=true;select.append(o);select.selectedIndex=0;}
  else if([...select.options].some(o=>o.value===String(preferred)))select.value=String(preferred);
 }
 type.setAttribute('aria-label',label+'存储类型');type.title='存储类型';select.setAttribute('aria-label',label+'存储空间');select.title='存储空间';repo.setAttribute('aria-label',label+'仓库');repo.title='仓库';branch.setAttribute('aria-label',label+'分支');branch.title='分支';
 pathInput.type='search';pathInput.placeholder='搜索当前目录 / 输入路径后打开';pathInput.setAttribute('aria-label',label+'目录路径或搜索');pathInput.title='输入名称筛选当前目录；输入目录路径后点击打开。留空点击打开返回根目录。';
 const back=fmNavIcon(button('',()=>load(history[historyIndex-1],historyIndex-1)),'back','后退'),forward=fmNavIcon(button('',()=>load(history[historyIndex+1],historyIndex+1)),'forward','前进'),home=fmNavIcon(button('',()=>load('')),'home','返回根目录'),refresh=fmNavIcon(button('',()=>load(folder)),'refresh','刷新目录'),go=button('打开',()=>load(pathInput.value.trim()));
 const buttons=el('div',undefined,'fmNav fmExchangeNavIcons'),pathRow=el('div',undefined,'fmExchangePath');crumb.setAttribute('aria-label',label+'目录导航');
 fields.append(heading,type,select,repo,branch);repo.hidden=branch.hidden=true;status.classList.add('fmExchangeCount');
 if(options.fixed||options.foldersOnly){buttons.append(back,forward,home,refresh);nav.append(buttons,crumb);pathRow.append(pathInput,go);pane.append(fields,nav,pathRow,list,status);}
 else{buttons.append(home,refresh);pathRow.append(buttons,pathInput,go);crumb.classList.add('fmExchangeCrumbTrail');pane.append(fields,pathRow,crumb,list,status);}
 function chosen(){return entries.filter(e=>selected.has(e.path));}
 function update(){const blocked=busy||locked;type.disabled=blocked||!!options.fixed;select.disabled=blocked||!!options.fixed||!select.value;repo.disabled=branch.disabled=blocked||!!options.fixed;
 back.disabled=blocked||!scope||historyIndex<=0;forward.disabled=blocked||!scope||historyIndex<0||historyIndex>=history.length-1;home.disabled=blocked||!scope||(!folder&&ready);refresh.disabled=go.disabled=pathInput.disabled=blocked||!scope;for(const n of crumb.querySelectorAll('button'))n.disabled=busy||locked;for(const n of list.querySelectorAll('button,input'))n.disabled=busy||locked;options.change?.();}
 function drawCrumbs(){crumb.replaceChildren(button('根目录',()=>load(''),'fmCrumb'));let p='';for(const part of folder.split('/').filter(Boolean)){p=fmJoin(p,part);const dest=p;crumb.append(el('span','›','muted'),button(part,()=>load(dest),'fmCrumb'));}crumb.lastElementChild?.setAttribute('aria-current','location');crumb.scrollLeft=crumb.scrollWidth;}
 function draw(){list.replaceChildren();const term=pathInput.value.trim().toLowerCase(),visible=entries.filter(e=>(!options.foldersOnly||e.directory)&&e.name.toLowerCase().includes(term));
 for(const item of visible){const row=el('div',undefined,'fmExchangeRow'),check=el('input'),name=button('',()=>{if(item.directory)return load(item.path);if(!options.foldersOnly){selected=new Set([item.path]);draw();}},'fmFileName');row.dataset.path=item.path;if(item.directory)row.dataset.exchangeFolder=item.path;check.type='checkbox';check.checked=selected.has(item.path);check.setAttribute('aria-label','选择 '+item.name);check.addEventListener('change',()=>{if(check.checked)selected.add(item.path);else selected.delete(item.path);row.classList.toggle('fmTransferSelected',check.checked);status.textContent=visible.length+' 项 · 已选 '+selected.size+' 项';options.change?.();});name.append(fmColoredIcon(item),el('span',item.name));row.append(check,name,el('small',item.directory?'文件夹':Number.isFinite(item.size)?fmFormatSize(item.size):'文件','muted'));row.classList.toggle('fmTransferSelected',check.checked);if(options.foldersOnly)check.hidden=true;else if(options.drag){row.draggable=true;row.addEventListener('dragstart',e=>{if(busy||locked||!ready){e.preventDefault();return;}options.drag(e,selected.has(item.path)?chosen():[item]);});row.addEventListener('dragend',()=>options.dragEnd?.());}list.append(row);}
 if(!visible.length)list.append(el('p',options.foldersOnly&&!term?'当前目录没有子文件夹，可移动到此处':'此目录没有匹配项目','muted'));status.textContent=options.foldersOnly?visible.length+' 个子目录':visible.length+' 项 · 已选 '+selected.size+' 项';update();}
 async function work(fn){if(busy||locked)return;busy=true;ready=false;update();status.textContent='正在读取…';const id=++seq;try{await fn();if(id!==seq)return;ready=true;draw();}catch(e){entries=[];selected.clear();list.replaceChildren(el('p',e.message,'errorText'));status.textContent='读取失败，请刷新或切换连接';}finally{busy=false;update();}}
 function resetNavigation(){folder='';entries=[];selected.clear();history=[];historyIndex=-1;pathInput.value='';crumb.replaceChildren();list.replaceChildren();}
 async function listing(p,index=null){const r=await fmStorageCall('list',scope,{path:String(p||'').trim().replace(/^\/+|\/+$/g,'')});const next=r.path||'';
  if(Number.isInteger(index)&&index>=0&&index<history.length&&history[index]===next)historyIndex=index;
  else if(historyIndex<0||history[historyIndex]!==next){history=history.slice(0,historyIndex+1);history.push(next);if(history.length>100)history.shift();historyIndex=history.length-1;}
  folder=next;entries=r.entries||[];selected.clear();pathInput.value='';drawCrumbs();options.remember?.({...scope},folder);
 }
 function load(p,index=null){if(!scope||p===undefined)return;return work(()=>listing(p,index));}
 async function openPreferred(at,restoring=false){
  try{await listing(at);}
  catch(e){
   if(restoring&&at){
    // A deleted folder can fall back to the same connection's root. For
    // transient authorization/network errors retain the path for manual retry.
    if(/不存在|未找到|路径无效|not found|HTTP 404/i.test(e.message)){
     await listing('');notice('右侧上次目录已不存在，已返回根目录');
     return;
    }
    pathInput.value=at;
   }
   throw e;
  }
 }
 async function branches(preferred,at='',restoring=false){
  resetNavigation();const [owner,...parts]=repo.value.split('/');scope={service:'github',profile_id:scope.profile_id,owner,repo:parts.join('/')};branch.replaceChildren();
  const r=await fmStorageCall('branches',scope);for(const b of r.branches||[]){const o=el('option',b.name);o.value=b.name;branch.append(o);}
  if(!branch.options.length)throw Error('仓库没有可访问分支');
  if([...branch.options].some(o=>o.value===preferred))branch.value=preferred;
  else if(restoring){const preferredDefault=repo.selectedOptions[0]?.dataset.branch;if([...branch.options].some(o=>o.value===preferredDefault))branch.value=preferredDefault;at='';notice('右侧上次分支不可用，已打开可用分支根目录');}
  scope.branch=branch.value;await openPreferred(at,restoring);
 }
 function connect(preferred=null,at='',restoring=false){return work(async()=>{
  resetNavigation();const choice=select.value!==''?choices[Number(select.value)]:null;if(!choice||options.fixed&&!preferred){scope=null;repo.hidden=branch.hidden=true;throw Error('当前类型暂无可用的存储连接');}
  const {service,c}=choice;scope={service,profile_id:c.id};repo.hidden=branch.hidden=service!=='github';
  if(service!=='github'){await openPreferred(at,restoring);return;}
  repo.replaceChildren();const r=await fmStorageCall('repos',scope);for(const x of r.repositories||[]){const o=el('option',x.owner+'/'+x.name);o.value=x.owner+'/'+x.name;o.dataset.branch=x.default_branch||'main';repo.append(o);}
  if(!repo.options.length)throw Error('未发现可访问仓库');
  const wanted=preferred?.owner&&preferred?.repo?preferred.owner+'/'+preferred.repo:c.owner+'/'+c.repo,matched=[...repo.options].some(o=>o.value===wanted);
  if(matched)repo.value=wanted;else if(options.fixed)throw Error('原仓库不可访问');
  else if(restoring){at='';notice('右侧上次仓库不可用，已打开可用仓库根目录');}
  const wantedBranch=(matched?preferred?.branch||c.branch:null)||repo.selectedOptions[0]?.dataset.branch;
  await branches(wantedBranch,at,restoring&&matched);
  if(options.fixed&&!fmSameScope(scope,preferred))throw Error('原存储空间不可访问');
 });}
 type.addEventListener('change',()=>{fillSpaces();connect();});select.addEventListener('change',()=>connect());repo.addEventListener('change',()=>work(()=>branches(repo.selectedOptions[0]?.dataset.branch)));branch.addEventListener('change',()=>work(async()=>{resetNavigation();scope={...scope,branch:branch.value};await listing('');}));pathInput.addEventListener('input',()=>{if(ready&&!busy&&!locked)draw();});pathInput.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();if(ready&&!busy&&!locked)draw();}});
 const initIndex=choices.findIndex(x=>x.service===initial?.scope?.service&&x.c.id===initial?.scope?.profile_id),defaultIndex=initIndex>=0?initIndex:choices.length?Math.min(options.index??0,choices.length-1):-1;type.value=choices[defaultIndex]?.category||fmConnectionOrder[0];fillSpaces(defaultIndex);
 return {pane,init:()=>{if(options.restorePath&&initial&&initIndex<0)notice('右侧上次存储空间不可用，已选择可用空间');return connect(initIndex>=0?initial.scope:null,initIndex>=0?initial.folder:'',!!options.restorePath&&initIndex>=0);},load,chosen,get scope(){return scope},get label(){return fmServiceLabels[type.value]+' · '+(select.selectedOptions[0]?.textContent||'')+(scope?.service==='github'?' · '+scope.owner+'/'+scope.repo+' @ '+scope.branch:'')},get folder(){return folder},get ready(){return ready&&!busy},lock(v){locked=v;update();}};
}
async function fmExchangeDialog(){
 if(fmRestoreDockExisting('exchange')||fmExchangeOpening)return;
 fmExchangeOpening=true;
 let connections;
 try{connections=await fmStorageCall('connections');}finally{fmExchangeOpening=false;}
 const active=fmWindows.get(fmActive)?.controller.state,initial=active?.ready?{scope:{...active.scope},folder:active.folder}:null,{d,body,footer}=editorModal('万物互传','双栏存储空间 · 双向拖拽文件与文件夹',true,'fmExchangeDialog');
 const caption=d.querySelector('.dialogWindowCaption');if(caption)caption.textContent='万物互传';
 const min=d.uiDockMin||fmRegisterDockDialog(d,'万物互传','fmExchangeDialog');
 const grid=el('div',undefined,'fmExchangeGrid'),bar=el('div',undefined,'fmExchangeActions'),mode=el('select'),status=el('p','','muted fmExchangeStatus');for(const [v,n] of [['copy','复制传输（保留原文件）'],['move','移动传输（移除原文件）']]){const o=el('option',n);o.value=v;mode.append(o);}mode.value='copy';let left,right,drag=null,busy=false,confirmed=false;
 function update(){if(!left||!right)return;toRight.disabled=busy||!left.ready||!right.ready||!left.chosen().length;toLeft.disabled=busy||!left.ready||!right.ready||!right.chosen().length;mode.disabled=busy;close.disabled=busy;min.disabled=busy&&!confirmed;min.title=min.disabled?'等待传输确认':'最小化到窗口栏';}
 function clearDrag(){drag=null;left.pane.classList.remove('fmDropActive');right.pane.classList.remove('fmDropActive');}
 function options(side,index){return {index,change:update,drag:(e,items)=>{const p=side==='left'?left:right;drag={side,scope:{...p.scope},items:items.map(x=>({...x}))};e.dataTransfer.effectAllowed='copyMove';e.dataTransfer.setData('application/x-ipsync-transfer','1');},dragEnd:clearDrag};}
 left=fmTransferPane(connections,'左侧空间',initial,options('left',0));right=fmTransferPane(connections,'右侧空间',fmReadExchangeRight(),{...options('right',1),restorePath:true,remember:(scope,folder)=>{if(fmDialogAlive(d))fmRememberExchangeRight(scope,folder);}});
 const close=button('关闭',()=>{if(!busy)d.close();}),toRight=button('向右传输 →',()=>run(left,right,left.chosen(),right.folder),'primary'),toLeft=button('← 向左传输',()=>run(right,left,right.chosen(),left.folder),'primary');
 async function run(from,to,items,folder,source=from.scope){if(busy||!from.ready||!to.ready||!items.length)return;busy=true;confirmed=false;left.lock(true);right.lock(true);update();try{const r=await fmRunTransfer(mode.value,{...source},items,{...to.scope},folder,{exchange:true,progress:m=>status.textContent=m,onConfirmed:()=>{confirmed=true;update();},sourceLabel:from.label,destLabel:to.label});if(!r.cancelled){status.textContent=fmTransferReport(r);status.classList.toggle('errorText',!!r.errors.length);notice(status.textContent,!!r.errors.length);}}catch(e){status.textContent=e.message;status.classList.add('errorText');notice(e.message,true);}finally{left.lock(false);right.lock(false);await Promise.all([left.load(left.folder),right.load(right.folder)]);busy=false;update();for(const w of fmWindows.values())if(w.controller.state.ready&&!w.controller.state.busy&&(fmSameScope(w.controller.state.scope,source)||fmSameScope(w.controller.state.scope,to.scope)))w.controller.reload?.().catch(fail);}}
 for(const [side,p] of [['left',left],['right',right]]){p.pane.addEventListener('dragover',e=>{if(drag&&drag.side!==side&&p.ready&&!busy){e.preventDefault();e.dataTransfer.dropEffect=mode.value==='move'?'move':'copy';p.pane.classList.add('fmDropActive');}});p.pane.addEventListener('dragleave',e=>{if(!p.pane.contains(e.relatedTarget))p.pane.classList.remove('fmDropActive');});p.pane.addEventListener('drop',e=>{if(!drag||drag.side===side||busy||!p.ready)return;e.preventDefault();const x=drag,folder=e.target.closest('[data-exchange-folder]')?.dataset.exchangeFolder??p.folder;clearDrag();run(x.side==='left'?left:right,p,x.items,folder,x.scope);});}
 d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});d.querySelector('.dialogWindowClose').addEventListener('click',e=>{if(busy){e.stopImmediatePropagation();e.preventDefault();}},true);
 bar.append(mode,toLeft,toRight);grid.append(left.pane,right.pane);body.append(bar,grid);status.setAttribute('role','status');footer.append(status,close);update();await Promise.all([left.init(),right.init()]);
}
async function fmLocalMovePicker(connections,scope,folder,items){
 const {d,body,footer}=editorModal('移动','',false,'fmLocalMoveDialog');let pane;const ok=button('移动到此处',()=>{if(pane.ready&&pane.scope){result={scope:{...pane.scope},folder:pane.folder,label:pane.label};d.close();}},'primary');let result=null;
 const summary=el('div',undefined,'fmMovePickerSummary'),icon=fmColoredIcon({directory:true,name:'目标目录'}),info=el('div'),caption=el('small','选择移动目标目录','muted'),target=el('strong','正在读取…'),badge=el('span',items.length+' 项','tag');info.append(caption,target);summary.append(icon,info,badge);
 pane=fmTransferPane(connections,'目标目录',{scope,folder},{foldersOnly:true,change:()=>{if(pane){ok.disabled=!pane.ready||!pane.scope;const location=pane.label+' /'+pane.folder;target.textContent=location;target.title=location;}}});
 body.append(summary,pane.pane);footer.append(button('取消',()=>d.close()),ok);ok.disabled=true;return new Promise(resolve=>{d.addEventListener('close',()=>resolve(result),{once:true});pane.init();});
}

/* Touch long-press opens the existing context menu, never starts a file move.
   Capture the gesture at the table, so rerendering selected rows cannot lose pointerup. */
function fmBindContextGestures(wrap,resolveItem,openMenu,ready){
 let gesture=null,lastTouch=0;
 function cancelHold(g){if(g){clearTimeout(g.timer);g.cancelled=true;}}
 function end(e){const g=gesture;if(!g||g.id!==e.pointerId)return;cancelHold(g);if(g.fired)g.releaseTap?.();gesture=null;lastTouch=Date.now();document.removeEventListener('pointermove',move,true);document.removeEventListener('pointerup',end,true);document.removeEventListener('pointercancel',end,true);}
 function move(e){const g=gesture;if(g&&g.id===e.pointerId&&Math.hypot(e.clientX-g.x,e.clientY-g.y)>10)cancelHold(g);}
 function suppressTap(){
  // Ignore the synthetic click from lifting the same finger, but never the
  // next deliberate tap (including a tap on an action inside the menu).
  let timer;const cleanup=()=>{clearTimeout(timer);document.removeEventListener('click',block,true);document.removeEventListener('pointerdown',cleanup,true);};
  const block=e=>{e.preventDefault();e.stopImmediatePropagation();cleanup();};
  document.addEventListener('click',block,true);document.addEventListener('pointerdown',cleanup,true);return ()=>{clearTimeout(timer);timer=setTimeout(cleanup,1000);};
 }
 function fire(g){
  if(g!==gesture||g.cancelled||g.fired||!wrap.isConnected||!ready()||(g.row&&!g.row.isConnected))return;
  g.fired=true;clearTimeout(g.timer);g.releaseTap=suppressTap();openMenu(g.x,g.y,g.item);
 }
 wrap.addEventListener('pointerdown',e=>{
  const row=e.target.closest('[data-ssh-path]');
  if(row){row.draggable=e.pointerType==='mouse'&&ready();row.dataset.fmDragPointer=e.pointerType;}
  if(e.pointerType==='mouse'){lastTouch=0;return;}
  lastTouch=Date.now();
  if(gesture){cancelHold(gesture);return;}
  if(e.isPrimary===false||!ready()||e.target.closest('input,select,textarea,thead'))return;
  const item=row?resolveItem(row.dataset.sshPath):null;if(row&&!item)return;
  const g={id:e.pointerId,x:e.clientX,y:e.clientY,row,item,cancelled:false,fired:false,timer:null};gesture=g;
  g.timer=setTimeout(()=>fire(g),550);
  document.addEventListener('pointermove',move,true);document.addEventListener('pointerup',end,true);document.addEventListener('pointercancel',end,true);
 },true);
 wrap.addEventListener('contextmenu',e=>{
  e.preventDefault();e.stopPropagation();
  if(!ready())return;
  if(e.pointerType==='touch'||e.pointerType==='pen'||gesture||(!e.pointerType&&Date.now()-lastTouch<1500)){
   if(gesture)fire(gesture);return;
  }
  const row=e.target.closest('[data-ssh-path]'),item=row?resolveItem(row.dataset.sshPath):null;
  if(!row||item)openMenu(e.clientX,e.clientY,item);
 });
}

const fmConnectionOrder=['webdav','github','server','local','netdisk'];
function fmDisplayService(service,c){return service==='server'&&c?.category==='webdav'?'webdav':service;}
function fmGroupConnections(connections,service){
 const list=connections?.[service]||[];
 if(service==='webdav')return [...list,...(connections?.server||[]).filter(c=>c.category==='webdav')];
 if(service==='server')return list.filter(c=>c.category!=='webdav');
 return list;
}
// Display categories are independent of the physical storage transport.
function fmSpaceOptions(connections,category){
 return fmGroupConnections(connections,category).map(c=>{
  const service=c.category==='webdav'?'server':category,protocol=service==='server'?String(c.protocol||'').toUpperCase():category==='webdav'?'WebDAV':'';
  return {service,c,category,label:fmConnectionLabel(c)+(protocol?' · '+protocol:'')};
 });
}
function fmStoredConnection(connections,saved){
 if(!saved||!Object.hasOwn(fmServiceLabels,saved.service)||saved.profile_id==null)return null;
 const connection=(connections?.[saved.service]||[]).find(c=>String(c.id)===String(saved.profile_id));
 return connection?{service:fmDisplayService(saved.service,connection),connection,preferred:saved}:null;
}
const fmServiceLabels={webdav:'WebDAV',github:'GitHub',server:'服务器',local:'本地',netdisk:'网盘'};
function fmConnectionLabel(connection){return String(connection?.label||connection?.name||'默认连接');}
const fmConnectionPrefsKey='ipsync.fmConnectionPicker.v1';
function fmReadConnectionPrefs(){
 try{
  const value=JSON.parse(localStorage.getItem(fmConnectionPrefsKey)||'{}');
  const valid=x=>x&&Object.hasOwn(fmServiceLabels,x.service)&&typeof x.id==='string'&&x.id.length<=64;
  return {favorites:Array.isArray(value.favorites)?value.favorites.filter(valid).slice(0,150):[],recent:Array.isArray(value.recent)?value.recent.filter(valid).slice(0,12):[]};
 }catch(_){return {favorites:[],recent:[]};}
}
function fmWriteConnectionPrefs(value){try{localStorage.setItem(fmConnectionPrefsKey,JSON.stringify({favorites:value.favorites.slice(0,150),recent:value.recent.slice(0,12)}));}catch(_){}}
function fmRememberConnection(service,connection){
 const prefs=fmReadConnectionPrefs(),item={service,id:String(connection.id)};
 prefs.recent=[item,...prefs.recent.filter(x=>x.service!==service||x.id!==item.id)].slice(0,12);
 fmWriteConnectionPrefs(prefs);
}
// Widths belong to each desktop workspace, not the responsive mobile grid.
function fmAdjustedColumnWidths(start,minimum,maximum,index,delta){
 const next=start.slice(),clamp=(value,i)=>Math.round(Math.max(minimum[i],Math.min(maximum[i],value)));
 next[index]=clamp(start[index]+delta,index);
 // Keep the adjacent edge stable where possible; allow horizontal scrolling
 // once the neighbouring column reaches its minimum width.
 next[index+1]=clamp(start[index+1]-(next[index]-start[index]),index+1);
 return next;
}
function fmBindColumnResize(table,layoutKey){
 const header=[...table.tHead.rows[0].cells],desktop=matchMedia('(min-width:901px)');
 const labels={name:'名称',size:'大小',type:'类型',modified:'修改时间',permissions:'权限',favorite:'收藏',select:'选择'};
 const limits={select:[30,96],name:[86,2400],size:[58,800],type:[50,800],modified:[92,1000],permissions:[72,800],favorite:[36,200]};
 const keys=header.map((th,i)=>th.querySelector('[data-fm-sort]')?.dataset.fmSort||(th.classList.contains('fmPermissions')?'permissions':th.classList.contains('fmFavoriteCell')?'favorite':i===0?'select':'name'));
 const minimum=keys.map(k=>limits[k][0]),maximum=keys.map(k=>limits[k][1]);
 const storageKey=layoutKey+'.columnWidths',group=el('colgroup'),cols=header.map(()=>el('col'));
 group.className='fmResizeColumns';group.append(...cols);table.prepend(group);table.classList.add('fmResizableColumns');
 let widths=null,drag=null;
 const handles=[];
 function apply(values){
  widths=values?values.map((v,i)=>Math.round(Math.max(minimum[i],Math.min(maximum[i],v)))):null;
  if(widths){
   table.dataset.fmCustomColumns='true';table.style.setProperty('--fm-columns-width',widths.reduce((sum,v)=>sum+v,0)+'px');
   cols.forEach((col,i)=>col.style.setProperty('--fm-column-width',widths[i]+'px'));
  }else{
   delete table.dataset.fmCustomColumns;table.style.removeProperty('--fm-columns-width');
   cols.forEach(col=>col.style.removeProperty('--fm-column-width'));
  }
  handles.forEach((handle,i)=>handle.setAttribute('aria-valuenow',String(widths?.[i]??Math.round(header[i].getBoundingClientRect().width||minimum[i]))));
 }
 function measure(){return header.map((th,i)=>Math.round(Math.max(minimum[i],Math.min(maximum[i],th.getBoundingClientRect().width||widths?.[i]||minimum[i]))));}
 function persist(){if(readSystemPreferences().rememberFileColumns)uiRemember(storageKey,widths);}
 function reset(){apply(null);persist();}
 header.slice(0,-1).forEach((th,index)=>{
  const handle=el('span',undefined,'fmColumnResize');handle.tabIndex=0;handle.setAttribute('role','separator');
  handle.setAttribute('aria-orientation','vertical');handle.setAttribute('aria-label','调整'+labels[keys[index]]+'列宽');
  handle.setAttribute('aria-valuemin',String(minimum[index]));handle.setAttribute('aria-valuemax',String(maximum[index]));
  handle.title='拖动调整列宽，双击恢复默认列宽';handles.push(handle);th.append(handle);
  handle.addEventListener('focus',()=>handle.setAttribute('aria-valuenow',String(measure()[index])));
  handle.addEventListener('pointerdown',e=>{
   if(!desktop.matches||e.button!==0||drag)return;
   e.preventDefault();e.stopPropagation();
   drag={id:e.pointerId,index,x:e.clientX,start:measure(),handle,changed:false};
   handle.setPointerCapture(e.pointerId);table.classList.add('fmColumnsDragging');
  });
  handle.addEventListener('pointermove',e=>{
   if(!drag||drag.id!==e.pointerId||drag.handle!==handle)return;
   const delta=e.clientX-drag.x;if(!drag.changed&&Math.abs(delta)<1)return;
   e.preventDefault();e.stopPropagation();drag.changed=true;
   apply(fmAdjustedColumnWidths(drag.start,minimum,maximum,index,delta));
  });
  const stop=e=>{
   if(!drag||drag.id!==e.pointerId||drag.handle!==handle)return;
   const changed=drag.changed;drag=null;table.classList.remove('fmColumnsDragging');
   if(changed)persist();
  };
  handle.addEventListener('pointerup',stop);handle.addEventListener('pointercancel',stop);handle.addEventListener('lostpointercapture',stop);
  handle.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();});
  handle.addEventListener('dblclick',e=>{e.preventDefault();e.stopPropagation();if(desktop.matches)reset();});
  handle.addEventListener('keydown',e=>{
   if(!desktop.matches||!['ArrowLeft','ArrowRight','Home'].includes(e.key))return;
   e.preventDefault();e.stopPropagation();
   if(e.key==='Home'){reset();return;}
   apply(fmAdjustedColumnWidths(measure(),minimum,maximum,index,(e.key==='ArrowRight'?1:-1)*(e.shiftKey?32:12)));persist();
  });
 });
 function restore(){if(!table.isConnected&&table.parentElement===null)return;const saved=readSystemPreferences().rememberFileColumns?uiPreference(storageKey):null;
  if(Array.isArray(saved)&&saved.length===header.length&&saved.every(v=>typeof v==='number'&&Number.isFinite(v)&&v>0))apply(saved);else apply(null);}
 restore();window.addEventListener('ipSharedDisplayLoaded',()=>{if(table.isConnected&&!drag)restore();});
}
function createFileController(root,updateCaption,ssh=null){
  root.tabIndex=-1;
  const storagePanel=root.querySelector('.fmStoragePanel');
  const toolbar=root.querySelector('.fmToolbar'),mobileActions=button('更多操作 ▾',()=>{
    const open=toolbar.classList.toggle('fmMobileToolsOpen');mobileActions.setAttribute('aria-expanded',String(open));mobileActions.textContent=open?'收起操作 ▴':'更多操作 ▾';
  },'secondary fmMobileToolsToggle');
  mobileActions.setAttribute('aria-expanded','false');toolbar.querySelector('.fmToolGroup').append(mobileActions);
  const navPanel=root.querySelector('.fmPathBar'),navToggle=button('',()=>{
    const open=root.classList.toggle('fmMobileNavOpen');navToggle.setAttribute('aria-expanded',String(open));navLabel.textContent=open?'收起导航 / 搜索':'展开导航 / 搜索';navArrow.textContent=open?'▴':'▾';
  },'secondary fmMobileNavToggle'),navLabel=el('span','展开导航 / 搜索'),navLocation=el('small','','fmMobileNavLocation'),navArrow=el('span','▾','fmMobileNavArrow');
  navArrow.setAttribute('aria-hidden','true');navToggle.setAttribute('aria-expanded','false');navToggle.append(navLabel,navLocation,navArrow);navPanel.before(navToggle);


  const $=id=>root.querySelector('[data-fm-id="'+id+'"]')||storagePanel.querySelector('[data-fm-id="'+id+'"]');
  const on=(id,fn)=>$(id).addEventListener('click',()=>Promise.resolve().then(fn).catch(fail));
  for(const [id,k,label] of [['fmBack','back','后退'],['fmForward','forward','前进'],['fmUp','home','返回根目录'],['fmReload','refresh','刷新目录']])fmNavIcon($(id),k,label);
// V1.9.0 standalone remote file workspace. Never sends unsaved credentials or connection URLs.
const fmState={connections:null,scope:null,connectionService:'webdav',folder:'',entries:[],selected:new Set(),busy:false,ready:false,sort:'name',asc:true,history:[''],index:0,cap:0,warning:'',last:'',searchResults:null,searchTerm:'',searchWarning:'',readNotice:''};
const fmCall=(action,scope,extra={},signal)=>api('/api/storage/files',{action,...scope,...extra},signal);
let fmPendingRead=null,fmBackground=null;
const fmBrowseCache=new Map();
const fmBrowseKey=(scope,path)=>JSON.stringify([scope.service,scope.profile_id,path]);
const fmProgressive=scope=>['netdisk','server','webdav'].includes(scope?.service);
const fmStreamScope=scope=>['server','webdav'].includes(scope?.service);
const fmReadId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
const fmEditSupported=p=>fmImageSupported(p)||extText(p)||extOffice(p)||extLegacyOffice(p)||extPreview(p);
const fmType=e=>e.share_root?'SMB 共享':e.directory?'文件夹':(e.name.includes('.')?e.name.split('.').pop().toUpperCase()+' 文件':'文件');
function fmMessage(msg,error=false){$('fmStatus').textContent=msg;$('fmStatus').classList.toggle('errorText',error);}
function fmVisible(){const term=fmState.searchResults!==null?'':$('fmSearchScope').value==='current'?$('fmSearch').value.trim().toLowerCase():'',key=fmState.sort,sign=fmState.asc?1:-1;return (fmState.searchResults??fmState.entries).filter(e=>e.name.toLowerCase().includes(term)).sort((a,b)=>{if(a.directory!==b.directory)return a.directory?-1:1;const cmp=key==='size'?(a.size??-1)-(b.size??-1):key==='modified'?(fmModifiedTime(a.modified)||0)-(fmModifiedTime(b.modified)||0):String(key==='type'?fmType(a):a.name).localeCompare(String(key==='type'?fmType(b):b.name),undefined,{numeric:true,sensitivity:'base'});return sign*cmp||a.name.localeCompare(b.name);});}
function fmChosen(){return (fmState.searchResults??fmState.entries).filter(e=>fmState.selected.has(e.path));}
function fmAddSelectedAudio(){const chosen=fmChosen(),ordered=fmVisible().filter(e=>fmState.selected.has(e.path)),seen=new Set(ordered.map(e=>e.path));return fmQueueAudio([...ordered,...chosen.filter(e=>!seen.has(e.path))],{...fmState.scope});}
function fmDeleteTargets(selected){return selected.filter(e=>!e.share_root&&!selected.some(p=>p.directory&&p.path!==e.path&&e.path.startsWith(p.path+'/')));}
function fmSupportsRecycle(scope=fmState.scope){return scope?.service==='netdisk'||scope?.service==='webdav'||scope?.service==='local'||scope?.service==='server'&&fmState.connections?.server?.find(c=>c.id===scope.profile_id)?.protocol==='sftp'||scope?.service==='server'&&fmState.connections?.server?.find(c=>c.id===scope.profile_id)?.protocol==='smb';}
const favoritesButton=button('我的收藏',fmShowFavorites);favoritesButton.dataset.fmId='fmFavorites';$('fmDelete').before(favoritesButton);
function fmAtSmbRoot(){const s=fmState,c=s.scope?.service==='server'&&s.connections?.server?.find(x=>x.id===s.scope.profile_id);return !!(c&&c.protocol==='smb'&&!c.share&&!s.folder);}
function fmButtons(){updateCaption();const s=fmState,disabled=s.busy||!s.ready,searching=s.searchResults!==null,chosen=fmChosen(),one=chosen.length===1,file=one&&!chosen[0].directory,virtualRoot=fmAtSmbRoot(),mount=chosen.some(e=>e.share_root);for(const id of ['fmUpload','fmNewFile','fmNewFolder']){const b=$(id);b.dataset.normalTitle??=b.title;b.disabled=disabled||searching||virtualRoot;b.title=virtualRoot?'NAS 共享列表不是实际文件目录，请先打开一个共享':b.dataset.normalTitle;}for(const id of ['fmShare','fmRename'])$(id).disabled=disabled||!one||mount;$('fmDownload').disabled=disabled||!chosen.length;for(const id of ['fmCopy','fmMove'])$(id).disabled=disabled||!chosen.length||(id==='fmMove'&&mount);const paste=$('fmPaste');paste.dataset.pasteReady=disabled||searching||virtualRoot?'0':'1';paste.disabled=disabled||searching||virtualRoot||!fmClipboard;if(s.scope?.service==='local')$('fmShare').disabled=true;$('fmEdit').disabled=disabled||!file||!fmEditSupported(chosen[0].name);$('fmOpenWith').disabled=disabled||!file;$('fmQueueAudio').disabled=disabled||s.scope?.service==='local'||!chosen.some(e=>!e.directory&&fmMediaKind(e.name)==='audio');$('fmDelete').disabled=disabled||mount||!fmDeleteTargets(chosen).length;$('fmDelete').textContent='删除';$('fmDelete').title='删除所选项目';favoritesButton.disabled=disabled;$('fmReload').disabled=s.busy||!s.scope||!s.scope.service||s.scope.service==='github'&&!s.scope.branch;$('fmUp').disabled=s.busy||!s.scope||!s.folder;$('fmBack').disabled=s.busy||s.index<=0;$('fmForward').disabled=s.busy||s.index>=s.history.length-1;$('fmRepo').disabled=s.busy;$('fmBranch').disabled=s.busy;$('fmSearch').disabled=disabled;$('fmSearchScope').disabled=disabled;$('fmSearchRun').disabled=disabled;const stop=$('fmSearchClear'),reading=fmPendingRead||(!s.busy&&fmBackground);stop.hidden=s.busy?!fmPendingRead:!reading&&!searching&&!$('fmSearch').value;stop.disabled=!!reading?.controller?.signal.aborted;stop.textContent=reading?'停止':'×';stop.title=reading?'取消当前'+(reading.action==='workspace_search'?'搜索':'目录读取'):'清除搜索';stop.setAttribute('aria-label',stop.title);$('fmSelectAll').disabled=disabled||(!searching&&s.browsePartial)||!fmVisible().length;for(const b of $('fmConnections').querySelectorAll('button'))b.disabled=s.busy;$('fmConnectionSearch').disabled=s.busy;for(const b of $('fmBreadcrumb').querySelectorAll('button'))b.disabled=disabled;

}
function fmDragWindow(node){return [...fmWindows.values()].find(w=>w.root===node&&!w.minimized&&w.node.isConnected);}
function fmDropAction(drag,targetFolder){
 if(!drag||!drag.root.isConnected||!fmState.ready||fmState.busy||!fmState.scope)return '';
 if(drag.root===root)return typeof targetFolder==='string'&&fmSameScope(drag.scope,fmState.scope)?'move':'';
 const from=fmDragWindow(drag.root),to=fmDragWindow(root);
 if(!from||!to||from===to||!from.controller.state.ready||from.controller.state.busy||!fmSameScope(drag.scope,from.controller.state.scope))return '';
 if(typeof targetFolder!=='string'||(fmAtSmbRoot()&&!targetFolder))return '';
 return 'copy';
}
function fmClearWindowDrag(){fmWindowDrag=null;for(const n of document.querySelectorAll('.fmWindow.fmDropActive,.fmWindow .fmDropActive,.termFileWorkspace .fmDropActive'))n.classList.remove('fmDropActive');}
function fmBindMoveTarget(node,folder,{crossOnly=false}={}){
 const target=()=>typeof folder==='function'?folder():folder,action=()=>{const a=fmDropAction(fmWindowDrag,target());return crossOnly&&a!=='copy'?'':a;};
 node.addEventListener('dragover',e=>{const a=action();if(a){e.preventDefault();e.stopPropagation();e.dataTransfer.dropEffect=a;node.classList.add('fmDropActive');}});
 node.addEventListener('dragleave',e=>{if(!node.contains(e.relatedTarget))node.classList.remove('fmDropActive');});
 node.addEventListener('drop',e=>{node.classList.remove('fmDropActive');const a=action();if(!a)return;e.preventDefault();e.stopPropagation();const drag=fmWindowDrag,at=target();fmClearWindowDrag();if(a==='move'){void fmMoveItems(drag.items,at);return;}
  const dest={...fmState.scope};
  void fmWorking(async()=>{const r=await fmRunTransfer('copy',drag.scope,drag.items,dest,at,{drop:true,progress:fmMessage,sourceLabel:drag.label,destLabel:fmScopeLabel(dest)});if(!r.cancelled){await fmFinishQueuedCopy(r,dest,at);}});
 });
}
// A netdisk native copy may briefly create an owned staging folder. Do
// not eagerly refresh a queued destination while the provider is publishing.
async function fmFinishQueuedCopy(r,scope,folder){
 const ids=r.jobs||[];
 if(scope.service!=='netdisk'||!ids.length||r.done>ids.length)await fmLoad(fmState.folder);
 notice(fmTransferReport(r),!!r.errors.length);fmWatchDroppedCopies(scope,folder,ids);
}
// Queue publication is asynchronous. Refresh the same visible destination only;
// never navigate a window that the user has since moved to another path.
function fmWatchDroppedCopies(scope,folder,ids){
 if(!ids.length)return;const pending=new Set(ids),until=Date.now()+30*60*1000;
 let refresh=false,failed=false;
 async function check(){
  if(!root.isConnected||!fmSameScope(scope,fmState.scope)||fmState.folder!==folder||Date.now()>until)return;
  try{
   const r=await fmStorageCall('workspace_tasks',{}, {page:1,page_size:200});
   for(const job of r.tasks||[])if(pending.has(job.id)&&['success','error','interrupted','cancelled','paused'].includes(job.state)){pending.delete(job.id);refresh=true;failed||=job.state!=='success';}
   if(!pending.size&&!fmState.busy&&refresh){
    refresh=false;await fmReload();
    if(failed)notice('有复制任务未完成，请在传输中心查看',true);
   }
  }catch(_){}
  if((pending.size||refresh)&&root.isConnected)setTimeout(check,3000);
 }
 setTimeout(check,1500);
}
const fmLayoutKey=ssh?'ssh.files':'fm.files.'+(root.dataset.uiLayoutSlot||'1');const fmPagerState=uiPageState(fmLayoutKey);const storedSort=uiPreference(fmLayoutKey+'.sort');if(storedSort&&['name','modified','type','size'].includes(storedSort.sort)){fmState.sort=storedSort.sort;fmState.asc=storedSort.asc!==false;}let fmPagerNode=null;
function fmModifiedTime(value){
 const raw=String(value??'').trim();
 const ftp=/^(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)(?:\.\d+)?$/.exec(raw);
 if(ftp)return Date.UTC(+ftp[1],+ftp[2]-1,+ftp[3],+ftp[4],+ftp[5],+ftp[6]);
 if(/^-?\d+(?:\.\d+)?$/.test(raw))return Number(raw)*(Math.abs(Number(raw))<1e11?1000:1);
 return Date.parse(raw);
}
function fmModifiedLabel(value){
 const date=new Date(fmModifiedTime(value));
 return Number.isFinite(date.getTime())?date.toLocaleString('zh-CN',{hour12:false}):'—';
}
const viewButton=$('fmView'),viewWrap=root.querySelector('.fmTableWrap'),viewArea=el('div',undefined,'fmViewArea'),viewPane=el('aside',undefined,'fmViewPane');
viewWrap.before(viewArea);viewArea.append(viewWrap,viewPane);viewPane.hidden=true;
const detailsTable=viewWrap.querySelector('.fmTable'),cardTools=el('div',undefined,'fmCardTools'),cards=el('div',undefined,'fmCards'),cardAll=el('input');if(ssh){const heading=detailsTable.querySelector('thead tr'),favorite=heading.querySelector('.fmFavoriteCell');for(const key of ['size','type','modified'])heading.insertBefore(heading.querySelector('[data-fm-sort="'+key+'"]').closest('th'),favorite);heading.insertBefore(el('th','权限','fmPermissions'),favorite);}fmBindColumnResize(detailsTable,fmLayoutKey);cardAll.type='checkbox';cardAll.setAttribute('aria-label','全选当前页');
const cardAllLabel=el('label');cardAllLabel.append(cardAll,el('span','全选'));cardTools.append(cardAllLabel);
for(const [key,label] of [['name','名称'],['modified','修改时间'],['type','类型'],['size','大小']]){const b=button(label,()=>{if(fmState.sort===key)fmState.asc=!fmState.asc;else{fmState.sort=key;fmState.asc=true;}uiRemember(fmLayoutKey+'.sort',{sort:fmState.sort,asc:fmState.asc});fmRenderRows();});b.dataset.cardSort=key;cardTools.append(b);}
viewWrap.insertBefore(cardTools,$('fmEmpty'));viewWrap.insertBefore(cards,$('fmEmpty'));
cardAll.onchange=()=>{const entries=pageSlice(fmVisible(),fmPagerState);for(const item of entries){if(cardAll.checked)fmState.selected.add(item.path);else fmState.selected.delete(item.path);}fmRenderRows();};
function defaultFileView(){const p=readSystemPreferences();return {mode:ssh?p.sshDefaultView:p.fmDefaultView,pane:ssh?p.sshDefaultPane:p.fmDefaultPane};}
function savedFileView(){const p=readSystemPreferences(),d=defaultFileView();return {mode:p.rememberFileViews?uiPreference(fmLayoutKey+'.view',d.mode):d.mode,pane:p.rememberFileViews?uiPreference(fmLayoutKey+'.pane',d.pane):d.pane};}
let {mode:viewMode,pane:paneMode}=savedFileView();
if(!Object.hasOwn(fmViewModes,viewMode))viewMode='details';
if(!['none','details','preview'].includes(paneMode))paneMode='none';
let thumbsAbort=null,thumbsObserver=null,thumbQueue=[],thumbActive=0,thumbGeneration=0;
function stopThumbnails(){thumbGeneration++;thumbsObserver?.disconnect();thumbsObserver=null;thumbsAbort?.abort();thumbsAbort=null;thumbQueue=[];}
function loadThumbs(){
 const gen=thumbGeneration,signal=thumbsAbort?.signal;
 while(thumbActive<3&&thumbQueue.length&&signal&&!signal.aborted){const {node,item,scope}=thumbQueue.shift();if(!node.isConnected||!root.isConnected)continue;thumbActive++;
  (async()=>{let url=null;try{
   const direct=await fmDirectMedia({...scope,...(scope.service==='netdisk'&&item.id!=null?{item_id:String(item.id)}:{})},item.path,signal);
   if(gen!==thumbGeneration||signal.aborted||!node.isConnected)return;
   if(direct){
    const preview=el('img');preview.alt='';preview.draggable=false;preview.referrerPolicy='no-referrer';
    const ok=await new Promise(resolve=>{let timer;const done=v=>{clearTimeout(timer);signal.removeEventListener('abort',cancel);preview.onload=preview.onerror=null;resolve(v);};const cancel=()=>{preview.removeAttribute('src');done(false);};signal.addEventListener('abort',cancel,{once:true});preview.onload=()=>done(!!preview.naturalWidth);preview.onerror=()=>done(false);timer=setTimeout(cancel,12000);preview.src=direct;});
    if(gen!==thumbGeneration||signal.aborted||!node.isConnected)return;
    if(ok){node.replaceChildren(preview);node.classList.add('fmThumbnail');return;}
   }
   const r=await fetch('/api/storage/files',{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify({...scope,action:'image_preview',path:item.path,thumbnail:true,...(scope.service==='netdisk'&&item.id!=null?{item_id:String(item.id)}:{})}),signal});
   if(!r.ok||!/^image\//i.test(r.headers.get('Content-Type')||''))return;
   const blob=await r.blob();if(gen!==thumbGeneration||signal.aborted||!node.isConnected)return;
   url=URL.createObjectURL(blob);const img=el('img');img.alt='';img.draggable=false;
   await new Promise(resolve=>{img.onload=img.onerror=resolve;img.src=url;});if(img.naturalWidth&&gen===thumbGeneration&&node.isConnected&&!signal.aborted){node.replaceChildren(img);node.classList.add('fmThumbnail');}
  }catch(_){}finally{if(url)URL.revokeObjectURL(url);thumbActive--;loadThumbs();}})();
 }
}
function requestThumb(node,item,immediate=false){
 if(!fmState.scope||!item||item.directory||!fmImageSupported(item.name)||Number.isFinite(item.size)&&item.size>8*1024*1024)return;
 const job={node,item,scope:{...fmState.scope}};
 if(immediate){thumbQueue.unshift(job);loadThumbs();return;}
 if(!thumbsObserver){const jobs=new Map();thumbsObserver=new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting){const j=jobs.get(entry.target);thumbsObserver?.unobserve(entry.target);jobs.delete(entry.target);if(j){thumbQueue.push(j);loadThumbs();}}}},{root:viewWrap,rootMargin:'64px'});thumbsObserver.jobs=jobs;}
 thumbsObserver.jobs.set(node,job);thumbsObserver.observe(node);
}
function drawViewPane(){
 viewPane.hidden=paneMode==='none';viewPane.dataset.mode=paneMode;viewPane.replaceChildren();if(viewPane.hidden)return;
 const title=el('strong',paneMode==='details'?'详细信息':'预览'),close=button('×',()=>setView(null,'none'),'secondary');close.title='关闭窗格';const head=el('div',undefined,'fmViewPaneHead');head.append(title,close);viewPane.append(head);
 const chosen=fmChosen();if(chosen.length!==1){viewPane.append(el('p',chosen.length?'已选择 '+chosen.length+' 项':'选择一个文件或文件夹','muted'));return;}
 const item=chosen[0],icon=fmColoredIcon(item);icon.classList.add('fmPaneIcon');viewPane.append(icon,el('strong',item.name),el('small',item.path,'muted'));
 if(paneMode==='preview'&&!item.directory&&fmImageSupported(item.name)){requestThumb(icon,item,true);viewPane.append(button('打开完整图片',()=>fmImagePreview(item,{...fmState.scope},fmVisible())));}
 else if(paneMode==='preview'&&!item.directory){viewPane.append(button(fmMediaKind(item.name)&&fmState.scope?.service!=='local'?'在线播放':'打开文件',()=>fmMediaKind(item.name)&&fmState.scope?.service!=='local'?fmMediaPreview(item,{...fmState.scope},fmVisible()):fmOpenEditor(item)));}
 if(paneMode==='details'||!item.directory){viewPane.append(el('small','类型：'+fmType(item),'muted'),el('small','大小：'+(item.directory?'—':fmFormatSize(item.size)),'muted'),el('small','修改时间：'+fmModifiedLabel(item.modified),'muted'));if(ssh)viewPane.append(el('small','权限：'+(item.permissions||'—'),'muted'));}
}
function setView(mode,pane){if(mode&&Object.hasOwn(fmViewModes,mode)){viewMode=mode;if(readSystemPreferences().rememberFileViews)uiRemember(fmLayoutKey+'.view',viewMode);}if(pane&&['none','details','preview'].includes(pane)){paneMode=pane;if(readSystemPreferences().rememberFileViews)uiRemember(fmLayoutKey+'.pane',paneMode);}fmRenderRows();}
function showViewMenu(x,y){
 document.querySelector('.fmViewMenu')?.dispatchEvent(new Event('dismiss'));
 const menu=el('div',undefined,'sshContextMenu fmContextMenu fmViewMenu');menu.setAttribute('role','menu');menu.setAttribute('aria-label','查看方式');
 function dismiss(){menu.remove();viewButton.setAttribute('aria-expanded','false');document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',key,true);window.removeEventListener('resize',dismiss);}
 const outside=e=>{if(!menu.contains(e.target)&&!viewButton.contains(e.target))dismiss();},key=e=>{if(e.key==='Escape')dismiss();};menu.addEventListener('dismiss',dismiss,{once:true});
 function choice(label,selected,action,glyph){const b=button('',()=>{dismiss();action();},'sshContextItem fmViewChoice');b.setAttribute('role','menuitemradio');b.setAttribute('aria-checked',String(selected));b.append(el('span',selected?'●':'','fmViewMark'),el('span',glyph,'fmViewGlyph'),el('span',label));menu.append(b);}
 const glyphs={xl:'▣',large:'▣',medium:'▦',small:'▦',list:'≡',details:'☰',tiles:'▤',content:'▥'};
 for(const [mode,label] of Object.entries(fmViewModes))choice(label,viewMode===mode,()=>setView(mode,null),glyphs[mode]);
 menu.append(el('div',undefined,'fmContextDivider'));
 choice('详细信息窗格',paneMode==='details',()=>setView(null,paneMode==='details'?'none':'details'),'◧');choice('预览窗格',paneMode==='preview',()=>setView(null,paneMode==='preview'?'none':'preview'),'◫');
 (document.fullscreenElement||document.body).append(menu);const rect=viewButton.getBoundingClientRect();menu.style.left=Math.max(4,Math.min(x??rect.left,innerWidth-menu.offsetWidth-4))+'px';menu.style.top=Math.max(4,Math.min(y??rect.bottom+4,innerHeight-menu.offsetHeight-4))+'px';
 viewButton.setAttribute('aria-expanded','true');document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',key,true);window.addEventListener('resize',dismiss);
}
window.addEventListener('ipSharedDisplayLoaded',()=>{if(!root.isConnected)return;const {mode,pane}=savedFileView();if(Object.hasOwn(fmViewModes,mode)&&['none','details','preview'].includes(pane)&&(mode!==viewMode||pane!==paneMode)){viewMode=mode;paneMode=pane;fmRenderRows();}});
viewButton.addEventListener('click',()=>{const existing=document.querySelector('.fmViewMenu');if(existing&&viewButton.getAttribute('aria-expanded')==='true'){existing.dispatchEvent(new Event('dismiss'));return;}showViewMenu();});
function fmSavedFavorites(){
 const entries=uiPreference('fm.folderFavorites',[]);
 return Array.isArray(entries)?entries.filter(x=>x?.scope&&typeof x.path==='string'):[];
}
function fmFavoriteStar(item,afterChange,saved=fmSavedFavorites()){
 const scope={...fmState.scope},matches=x=>fmSameScope(scope,x.scope)&&x.path===item.path;
 const star=button('★',()=>{
  if(fmState.busy||!fmSameScope(scope,fmState.scope))return;
  const saved=fmSavedFavorites(),active=saved.some(matches),next=saved.filter(x=>!matches(x));
  if(!active)next.unshift({scope,path:item.path,directory:!!item.directory});
  uiRemember('fm.folderFavorites',next);
  if(fmSavedFavorites().some(matches)===active)throw Error('收藏保存失败，请检查浏览器存储空间');
  for(const other of document.querySelectorAll('.fmFavoriteStar'))other.refreshFavorite?.(next);
  afterChange?.();
 },'fmFavoriteStar');
 star.refreshFavorite=(list=fmSavedFavorites())=>{
  const active=list.some(matches);
  star.title=active?'取消收藏':'收藏';
  star.setAttribute('aria-label',star.title+' '+(item.name||'根目录'));
  star.setAttribute('aria-pressed',String(active));
 };
 star.refreshFavorite(saved);star.disabled=fmState.busy;return star;
}
function fmShowFavorites(){
 if(fmState.busy||!fmState.ready)return;
 const scope={...fmState.scope},{d,body,footer}=editorModal('我的收藏','当前存储空间',false,'fmFavoritesDialog');
 footer.hidden=true;
 function draw(){
  body.replaceChildren();
  const entries=fmSavedFavorites().filter(x=>fmSameScope(scope,x.scope));
  if(!entries.length){body.append(el('p','暂无收藏，点击文件或文件夹旁的星星即可添加。','muted fmFavoriteEmpty'));return;}
  for(const directory of [true,false]){
   const list=entries.filter(x=>(x.directory!==false)===directory);
   if(!list.length)continue;
   body.append(el('strong',(directory?'常用目录':'收藏文件')+' · '+list.length,'fmFavoriteHeading'));
   for(const x of list){
    const item={path:x.path,name:x.path.split('/').pop()||'根目录',directory},row=el('div',undefined,'fmFavoriteRow');
    const open=button('',async()=>{
     if(!root.isConnected||!fmSameScope(scope,fmState.scope)||fmState.busy){notice('请返回原存储窗口后打开收藏',true);return;}
     d.close();await fmNavigate(directory?x.path:x.path.slice(0,Math.max(0,x.path.lastIndexOf('/'))));
     if(directory||!fmState.ready||!fmSameScope(scope,fmState.scope))return;
     const index=fmVisible().findIndex(e=>e.path===x.path&&!e.directory);
     if(index<0){notice('文件已移动或不存在，可在收藏中移除。',true);return;}
     fmPagerState.page=Math.floor(index/(fmPagerState.fixedSize||fmPagerState.size||20))+1;
     fmState.selected=new Set([x.path]);fmRenderRows();
     root.querySelector('.fmSelected')?.scrollIntoView({block:'nearest'});
    },'fmFavoriteOpen');
    const info=el('span');info.append(el('strong',item.name),el('small','/'+x.path,'muted'));
    open.title=(directory?'打开目录':'定位文件')+' /'+x.path;open.append(fmColoredIcon(item),info);
    row.append(open,fmFavoriteStar(item,draw,entries));body.append(row);
   }
  }
 }
 draw();
}
// Selection changes must not destroy the first-click DOM node. Updating the
// row state in place lets a real double-click reach the same item and keeps
// drag selection, file thumbnails and paging stable.
let fmLastClick=null,fmLastOpen=null;
function fmRefreshSelection(){
 const s=fmState,all=fmVisible(),visible=pageSlice(all,fmPagerState),checked=visible.filter(x=>s.selected.has(x.path)).length;
 for(const row of [...$('fmRows').querySelectorAll('[data-ssh-path]'),...cards.querySelectorAll('[data-ssh-path]')]){
  const selected=s.selected.has(row.dataset.sshPath);row.classList.toggle('fmSelected',selected);
  const check=row.querySelector('input[type=checkbox]');if(check)check.checked=selected;
 }
 for(const allCheck of [$('fmSelectAll'),cardAll]){
  allCheck.checked=!!visible.length&&checked===visible.length;allCheck.indeterminate=checked>0&&checked<visible.length;
  allCheck.disabled=s.busy||s.searchResults===null&&s.browsePartial||!visible.length;
 }
 drawViewPane();fmButtons();
 if(!s.busy&&s.ready&&!s.readNotice)fmMessage(s.searchResults!==null?`搜索结果 ${all.length} 项 · 已选择 ${s.selected.size} 项${s.searchWarning?' · '+s.searchWarning:''}`:`${all.length} 项${s.entries.length!==all.length?' / '+s.entries.length+' 项':''} · 已选择 ${s.selected.size} 项${fmAtSmbRoot()?' · NAS 共享列表，进入共享后可新建和删除文件':s.warning?' · '+s.warning:''}`);
}
function fmActivateFileItem(item){
 const s=fmState;if(s.busy||!s.ready)return;
 if(item.directory)return fmNavigate(item.path);
 if(fmMediaKind(item.name)&&s.scope?.service!=='local')return fmMediaPreview(item,{...s.scope},fmVisible());
 if(fmEditSupported(item.name))return fmOpenEditor(item);
 return fmDownload(item);
}
function fmFileClickKey(item){return JSON.stringify([fmState.scope,fmState.folder,item.path,item.id||'']);}
function fmOpenFileOnce(item){
 const key=fmFileClickKey(item),now=performance.now();
 if(fmLastOpen?.key===key&&now-fmLastOpen.time<600)return;
 fmLastClick=null;fmLastOpen={key,time:now};
 return Promise.resolve().then(()=>fmActivateFileItem(item)).catch(fail);
}
function fmRenderRows(){const s=fmState,all=fmVisible(),visible=pageSlice(all,fmPagerState),body=$('fmRows');const next=listPager(all.length,fmPagerState,fmRenderRows,false);if(fmPagerNode)fmPagerNode.replaceWith(next);else root.querySelector('.fmFooter').append(next);fmPagerNode=next;stopThumbnails();thumbsAbort=new AbortController();viewWrap.dataset.view=viewMode;viewButton.title='查看：'+fmViewModes[viewMode];viewButton.setAttribute('aria-label','查看：'+fmViewModes[viewMode]);body.replaceChildren();cards.replaceChildren();const detail=viewMode==='details';detailsTable.hidden=!detail;cardTools.hidden=cards.hidden=detail;cards.dataset.mode=viewMode;const checked=visible.filter(e=>s.selected.has(e.path)).length;for(const allCheck of [$('fmSelectAll'),cardAll]){allCheck.checked=!!visible.length&&checked===visible.length;allCheck.indeterminate=checked>0&&checked<visible.length;allCheck.disabled=s.busy||s.searchResults===null&&s.browsePartial||!visible.length;}
 for(const b of cardTools.querySelectorAll('[data-card-sort]'))b.textContent=uiSortLabel({name:'名称',modified:'修改时间',type:'类型',size:'大小'}[b.dataset.cardSort],s.sort===b.dataset.cardSort,s.asc);
  const savedStars=fmSavedFavorites();for(const item of visible){const tr=el(detail?'tr':'div',undefined,detail?'':'fmCard');tr.classList.toggle('fmSelected',s.selected.has(item.path));const check=el('input');check.type='checkbox';check.checked=s.selected.has(item.path);check.disabled=s.busy;check.setAttribute('aria-label','选择 '+item.name);const td=el(detail?'td':'label',undefined,detail?'':'fmCardCheck');td.append(check);const nameTd=el(detail?'td':'div',undefined,detail?'':'fmCardMain'),name=el('button',undefined,'fmFileName');name.type='button';name.title=item.path+' · 单击选择，双击打开';name.setAttribute('aria-label',item.name);name.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();e.stopPropagation();fmOpenFileOnce(item);}});const fileLabel=el('span',undefined,'fmNameLabel'),fileText=el('span',item.name,'fmNameText');fileText.title=item.name;fileLabel.append(fileText);if(s.searchResults!==null){const pathLabel=el('small',item.path.split('/').slice(0,-1).join('/')||'根目录','fmSearchPath');fileLabel.append(pathLabel);}const icon=fmColoredIcon(item);name.append(icon,fileLabel);name.disabled=s.busy;nameTd.append(name);const modified=fmModifiedLabel(item.modified),type=fmType(item),size=item.directory?'—':fmFormatSize(item.size);
 if(detail){const favorite=el('td',undefined,'fmFavoriteCell'),star=fmFavoriteStar(item,null,savedStars);favorite.append(star);
    td.addEventListener('click',e=>{if(matchMedia('(max-width:900px)').matches&&e.target===td&&!check.disabled){e.stopPropagation();check.click();}});
    favorite.addEventListener('click',e=>{if(matchMedia('(max-width:900px)').matches&&e.target===favorite&&!star.disabled){e.stopPropagation();star.click();}});
    const dateCell=el('td',modified,'muted'),typeCell=el('td',type,'muted'),sizeCell=el('td',size,'fmSize'+(size==='—'?' fmSizeMissing':''));
    dateCell.title=modified;typeCell.title=type;
    if(ssh&&modified!=='—'){
      const compact=modified.replace(/:\d{2}$/,'');
      dateCell.replaceChildren(el('span',modified,'fmDesktopAttribute'),el('span',compact,'fmMobileAttribute'));
    }
    if(!item.directory&&type.endsWith(' 文件')&&type!=='文件'){
      typeCell.replaceChildren(el('span',type,'fmDesktopAttribute'),el('span',type.slice(0,-3),'fmMobileAttribute'));typeCell.setAttribute('aria-label',type);
    }
    if(!item.directory&&Number.isFinite(item.size)&&item.size>=1024**3){
      sizeCell.replaceChildren(el('span',size,'fmDesktopAttribute'),el('span',size,'fmMobileAttribute'));
    }
    if(!item.directory&&Number.isFinite(item.size)){sizeCell.title=item.size.toLocaleString('zh-CN')+' B';sizeCell.setAttribute('aria-label',sizeCell.title);}
    if(ssh)tr.append(td,nameTd,sizeCell,typeCell,dateCell,el('td',item.permissions||'—','fmPermissions'),favorite);else tr.append(td,nameTd,dateCell,typeCell,sizeCell,favorite);}
 else{tr.append(td,nameTd,fmFavoriteStar(item,null,savedStars));if(viewMode==='tiles'||viewMode==='content'){const meta=el('small',undefined,'fmCardMeta');meta.append(el('span',type),el('span',item.directory?'':size));if(ssh)meta.append(el('span',item.permissions||'—','fmPermissions'));fileLabel.append(meta);if(viewMode==='content')tr.append(el('span',modified,'fmCardDate muted'));}}
    {tr.dataset.sshPath=item.path;tr.draggable=!s.busy&&!item.share_root&&matchMedia('(any-pointer: fine)').matches;tr.addEventListener('dragstart',e=>{if(s.busy||(s.selected.has(item.path)&&fmChosen().some(e=>e.share_root))||tr.dataset.fmDragPointer==='touch'||tr.dataset.fmDragPointer==='pen'||!tr.draggable){e.preventDefault();return;}fmWindowDrag={root,scope:{...s.scope},label:fmScopeLabel(s.scope),items:fmTopItems(s.selected.has(item.path)?fmChosen():[item]).map(x=>({...x}))};e.dataTransfer.effectAllowed='copyMove';e.dataTransfer.setData('application/x-ipsync-window-drag','1');});tr.addEventListener('dragend',()=>fmClearWindowDrag());if(item.directory)fmBindMoveTarget(tr,item.path);}check.addEventListener('change',()=>{fmLastClick=null;if(check.checked)s.selected.add(item.path);else s.selected.delete(item.path);fmRefreshSelection();});
    function itemSurface(e){return name.contains(e.target)||!e.target.closest('button,input,label');}
    tr.addEventListener('click',e=>{
     if(s.busy||!itemSurface(e))return;
     if(e.ctrlKey||e.metaKey){fmLastClick=null;if(s.selected.has(item.path))s.selected.delete(item.path);else s.selected.add(item.path);fmRefreshSelection();return;}
     const now=performance.now(),key=fmFileClickKey(item),last=fmLastClick,second=e.detail>0&&(e.detail===2||last?.key===key&&now-last.time<=450&&Math.hypot(e.clientX-last.x,e.clientY-last.y)<=18);
     s.selected=new Set([item.path]);fmRefreshSelection();
     if(second){fmOpenFileOnce(item);return;}
     fmLastClick=e.detail>0?{key,time:now,x:e.clientX,y:e.clientY}:null;
    });
    tr.addEventListener('dblclick',e=>{if(!s.busy&&!e.ctrlKey&&!e.metaKey&&itemSurface(e)){e.preventDefault();fmOpenFileOnce(item);}});(detail?body:cards).append(tr);if(['xl','large','medium','tiles','content'].includes(viewMode))requestThumb(icon,item);}
  drawViewPane();
  $('fmEmpty').hidden=visible.length>0;$('fmEmpty').textContent=s.busy?'正在处理…':s.ready?(s.searchResults!==null?'没有匹配的文件':s.browsePartial?'目录尚未加载完毕':s.entries.length?'没有匹配的文件':'此目录为空'):(s.readNotice||s.last||'选择左侧连接以浏览文件。');
  root.querySelectorAll('[data-fm-sort]').forEach(b=>{const label={name:'名称',type:'类型',size:'大小',modified:'修改时间'}[b.dataset.fmSort];b.textContent=uiSortLabel(label,s.sort===b.dataset.fmSort,s.asc);b.closest('th').setAttribute('aria-sort',s.sort===b.dataset.fmSort?(s.asc?'ascending':'descending'):'none');});
  if(!s.busy&&s.readNotice)fmMessage(s.readNotice);else if(!s.busy&&s.ready&&s.searchResults!==null)fmMessage(`搜索结果 ${all.length} 项 · 已选择 ${s.selected.size} 项${s.searchWarning?' · '+s.searchWarning:''}`);else if(!s.busy&&s.ready)fmMessage(`${all.length} 项${s.entries.length!==all.length?' / '+s.entries.length+' 项':''} · 已选择 ${s.selected.size} 项${fmAtSmbRoot()?' · NAS 共享列表，进入共享后可新建和删除文件':s.warning?' · '+s.warning:''}`);if(!ssh&&detail)bindTableFit(detailsTable,fmPagerState.size);fmButtons();}

async function fmProperties(item){
    const scope={...fmState.scope},read=calculate=>ssh?ssh.properties(item,calculate):fmCall('properties',scope,{path:item.path,item_id:item.id,calculate});
    const info=await read(false),{d,body,footer}=editorModal('属性',item.name,false,'fmPropertyDialog'),grid=el('div',undefined,'filePropertyGrid');
    const pair=(label,value)=>{const cell=el('div',undefined,'filePropertyValue');if(value instanceof Node)cell.append(value);else cell.textContent=String(value??'—');grid.append(el('div',label,'filePropertyLabel'),cell);};
    pair('文件名',item.name);pair('路径',info.path);pair('类型',item.directory?'文件夹':fmType(item));
    const size=el('div');if(item.directory){const calc=button('计算大小',async()=>{calc.disabled=true;try{const r=await read(true);size.replaceChildren(el('span',fmFormatSize(r.size)+' · '+r.files+' 个文件 / '+r.folders+' 个文件夹'+(r.skipped?' · 跳过 '+r.skipped+' 项':'')));}catch(e){calc.disabled=false;throw e;}});size.append(calc);}else size.textContent=fmFormatSize(info.size);pair('大小',size);
    if(ssh){pair('权限',info.mode.toString(8).padStart(4,'0'));pair('用户 UID',info.uid);pair('用户组 GID',info.gid);}
    else{pair('存储类型',info.category==='webdav'?'WebDAV · '+String(info.protocol).toUpperCase():(({github:'GitHub',webdav:'WebDAV',server:'服务器',netdisk:'网盘'})[info.service]||info.service));if(info.repository){pair('仓库',info.repository);pair('分支',info.branch);}}
    const date=info.modified==null?null:new Date(ssh?info.modified*1000:info.modified);pair('更新时间',date&&Number.isFinite(+date)?date.toLocaleString('zh-CN',{hour12:false}):'—');body.append(grid);footer.append(button('关闭',()=>d.close(),'primary'));
}
async function fmBrowseArchive(item){
 const scope={...fmState.scope},{d,body,footer}=editorModal('压缩包内容',item.path,false,'archiveHistoryDialog fmArchiveCatalogDialog'),r=await fmCall('workspace_catalog',scope,{path:item.path}),selected=new Set();
 body.append(el('p','共 '+r.total+' 项，最多显示前1000项。','muted'));const restore=button('解压选中对象',async()=>{const target=await uiPrompt('解压到同目录的新文件夹',item.name.replace(/(\.zip|\.tar\.gz|\.tgz|\.tar\.bz2|\.tbz2|\.tar\.xz|\.txz|\.tar)$/i,'')+'-restore',{title:'选择解压目录',confirmText:'继续'});if(!target)return;if(/[\\/]/.test(target))throw Error('请输入目录名称');const job=await fmCall('workspace_enqueue',scope,{kind:'extract',path:fmJoin(fmParent(item.path),target),source_path:item.path,selection:[...selected],confirm:true});d.close();notice('已加入传输中心');await fmArchiveProgressDialog(job);},'primary');restore.disabled=true;
 for(const x of r.items){const label=el('label',undefined,'check'),c=el('input');c.type='checkbox';c.onchange=()=>{if(c.checked)selected.add(x.name);else selected.delete(x.name);restore.disabled=!selected.size;};label.append(c,el('span',x.name+' · '+x.type+' · '+fmFormatSize(x.size)));body.append(label);}footer.append(restore,button('关闭',()=>d.close()));
}
async function fmArchive(item,extract){
    const suffix=/(\.tar\.gz|\.tar\.bz2|\.tar\.xz|\.tgz|\.tbz2|\.txz|\.tar|\.zip)$/i;
    const name=await uiPrompt(extract?'解压到新文件夹':'压缩文件名称',extract?item.name.replace(suffix,''):item.name+(fmState.scope.service==='server'?'.tar.gz':'.zip'),{title:extract?'解压文件':(fmState.scope.service==='server'?'压缩为 TAR.GZ':'压缩为 ZIP'),confirmText:extract?'解压':'压缩'});
    if(name===null)return;const n=name.trim();if(!n||n==='.'||n==='..'||/[\\/\x00-\x1f\x7f]/.test(n))throw Error('请输入有效名称');
    const parent=item.path.split('/').slice(0,-1).join('/'),target=(parent?parent+'/':'')+n,scope={...fmState.scope};
    const job=await fmCall('workspace_enqueue',scope,{kind:extract?'extract':'compress',path:target,source_path:item.path,directory:!!item.directory,confirm:true});
    notice((extract?'解压':'压缩')+'任务已加入传输中心');await fmArchiveProgressDialog(job);

}
async function fmPermissions(items){
 if(!ssh?.batchPermissions||!Array.isArray(items)||!items.length||items.length>200)throw Error('请选择1至200个文件或目录');
 const targets=items.map(x=>({path:x.path,directory:!!x.directory,name:x.name})),single=targets.length===1,canRecursive=single&&targets[0].directory;
 const {d,body,footer}=editorModal('文件权限',single?targets[0].name:'已选 '+targets.length+' 项',false,'sshPermissionsDialog');
 const windowCaption=d.querySelector('.dialogWindowCaption');if(windowCaption)windowCaption.textContent='权限设置';
 const summary=el('section',undefined,'sshPermSelection'),identity=el('div',undefined,'sshPermIdentity'),name=el('strong',single?targets[0].name:'已选择 '+targets.length+' 个项目'),caption=el('small',single?(targets[0].path===targets[0].name?(canRecursive?'文件夹':'文件'):targets[0].path):'批量修改所选文件及目录','muted');
 name.title=single?targets[0].path:'';caption.title=caption.textContent;identity.append(name,caption);
 const current=el('span','读取中…','sshPermCurrent'),mark=el('span',undefined,'sshPermMark');mark.append(fileIcon(canRecursive));summary.append(mark,identity,current);
 const selection=el('details',undefined,'sshPermDetails'),selectedList=el('div',undefined,'sshPermSelectedList');selection.append(el('summary','查看所选项目的当前权限'),selectedList);selection.hidden=single;
 const form=el('div',undefined,'sshPermForm'),permissions=el('section',undefined,'sshPermCard'),ownership=el('section',undefined,'sshPermCard'),checks=[],oct=el('input'),uid=el('input'),gid=el('input');
 const changeMode=el('input'),changeOwner=el('input'),recursive=el('input');
 for(const c of [changeMode,changeOwner,recursive]){c.type='checkbox';c.className='switchControl';c.setAttribute('role','switch');}
 changeMode.setAttribute('aria-label','修改权限');changeOwner.setAttribute('aria-label','修改属主属组');recursive.setAttribute('aria-label','递归修改子项权限');
 function heading(title,c){const label=el('label',undefined,'sshPermCardHead');label.append(el('strong',title),c);return label;}
 permissions.append(heading('文件权限',changeMode));ownership.append(heading('属主 / 属组',changeOwner));
 const octRow=el('div',undefined,'sshPermOctRow'),octField=el('label',undefined,'field'),presets=el('div',undefined,'sshPermPresets');
 oct.type='text';oct.inputMode='numeric';oct.maxLength=4;oct.placeholder='如 0755';oct.setAttribute('aria-label','八进制权限');octField.append(el('span','八进制权限'),oct);octRow.append(octField,presets);permissions.append(octRow);
 const presetButtons=[];for(const n of ['0644','0755']){const b=button(n,()=>{oct.value=n;fromOct();refresh();},'secondary');b.title='设置统一权限 '+n;presetButtons.push(b);presets.append(b);}
 const matrix=el('div',undefined,'sshPermMatrix');matrix.append(el('span','身份','sshPermMatrixHead'),...['读取','写入','执行'].map(x=>el('span',x,'sshPermMatrixHead')));
 function checkbox(label,bit,container){const wrap=el('label',undefined,'sshPermCell'),c=el('input');c.type='checkbox';c.setAttribute('aria-label',label);c.title=label;checks.push([c,bit]);c.onchange=fromChecks;wrap.append(c);container.append(wrap);return wrap;}
 for(const [label,shift] of [['所有者',6],['用户组',3],['其他用户',0]]){matrix.append(el('strong',label,'sshPermRole'));for(const [n,bit] of [['读取',4],['写入',2],['执行',1]])checkbox(label+' '+n,bit<<shift,matrix);}
 permissions.append(matrix);
 const special=el('div',undefined,'sshPermSpecial');special.append(el('small','特殊权限','muted'));for(const [label,bit] of [['SUID',0o4000],['SGID',0o2000],['Sticky',0o1000]]){const group=el('div',undefined,'sshPermSpecialItem');checkbox(label,bit,group).append(el('small',label));special.append(group);}permissions.append(special);
 const modeNote=el('small','','muted sshPermNote');permissions.append(modeNote);
 for(const [field,label] of [[uid,'属主 UID'],[gid,'属组 GID']]){field.type='text';field.inputMode='numeric';field.maxLength=10;field.setAttribute('aria-label',label);const wrap=el('label',undefined,'field');wrap.append(el('span',label),field);ownership.append(wrap);field.oninput=refresh;}
 ownership.append(el('small','填写数字 ID，关闭开关则保留原属主和属组。','muted sshPermNote'));
 const recurseRow=el('label',undefined,'sshPermRecursive'),recurseText=el('span');recurseText.append(el('strong','同时修改子文件及子文件夹权限'),el('small','仅递归权限；属主属组只修改所选目录。跳过链接及特殊文件，最多 2000 项。','muted'));recurseRow.append(recurseText,recursive);recurseRow.hidden=!canRecursive;
 const status=el('p','正在读取所选项目的权限…','muted sshPermStatus');status.setAttribute('role','status');form.append(permissions,ownership);body.append(summary,selection,form,recurseRow,status);
 let values=[],ready=false,busy=false,reading=false,mixedMode=false;
 const validOct=()=>/^[0-7]{3,4}$/.test(oct.value.trim()),formatMode=value=>value.toString(8).padStart(4,'0');
 function fromOct(){if(validOct()){const m=parseInt(oct.value,8);for(const [c,b] of checks){c.indeterminate=false;c.checked=!!(m&b);}}else if(mixedMode){for(const [c,b] of checks){const n=values.filter(x=>x.previous[0]&b).length;c.checked=n===values.length;c.indeterminate=n>0&&n<values.length;}}}
 function fromChecks(){let m=0;for(const [c,b] of checks)if(c.checked)m|=b;oct.value=formatMode(m);fromOct();refresh();}
 function validId(input){return /^\d{1,10}$/.test(input.value.trim())&&Number(input.value)<=2147483647;}
 function changes(){
  if(!ready)return null;
  if(changeMode.checked&&!validOct()||changeOwner.checked&&(!validId(uid)||!validId(gid)))return null;
  const r=canRecursive&&changeMode.checked&&recursive.checked,m=changeMode.checked?parseInt(oct.value,8):null,a=changeOwner.checked?Number(uid.value):null,b=changeOwner.checked?Number(gid.value):null;
  return {mode:m!==null&&(r||values.some(x=>x.previous[0]!==m))?m:null,uid:a!==null&&values.some(x=>x.previous[1]!==a||x.previous[2]!==b)?a:null,gid:a!==null&&values.some(x=>x.previous[1]!==a||x.previous[2]!==b)?b:null,recursive:r};
 }
 function refresh(){
  changeMode.disabled=changeOwner.disabled=!ready||busy||reading;
  oct.disabled=!ready||busy||!changeMode.checked;for(const b of presetButtons)b.disabled=oct.disabled;
  for(const [c] of checks)c.disabled=oct.disabled||!validOct();
  uid.disabled=gid.disabled=!ready||busy||!changeOwner.checked;
  if(!changeMode.checked)recursive.checked=false;recursive.disabled=oct.disabled||!validOct()||!canRecursive;
  modeNote.textContent=mixedMode&&!validOct()?'所选权限不同。先输入八进制权限或选择预设，再勾选权限。':'勾选与八进制数值同步；关闭开关则保留原权限。';
  const next=changes();save.disabled=busy||reading||!next||next.mode===null&&next.uid===null;
  reread.disabled=busy||reading;status.hidden=ready&&single;
 }
 oct.oninput=()=>{fromOct();refresh();};changeMode.onchange=changeOwner.onchange=recursive.onchange=refresh;
 const reread=button('重新读取',()=>read(),'secondary'),save=button('应用修改',apply,'primary');footer.append(reread,save);
 async function read(){
  if(reading||busy||!d.open)return;reading=true;ready=false;status.textContent='正在读取所选项目的当前权限…';status.classList.remove('errorText');current.textContent='读取中…';refresh();
  try{
   const rows=ssh.inspectPermissions?(await ssh.inspectPermissions(targets.map(({path,directory})=>({path,directory})))).items:await Promise.all(targets.map(async x=>({...x,...await ssh.permissions(x)})));
   if(!d.open)return;
   if(!Array.isArray(rows)||rows.length!==targets.length||rows.some((r,i)=>r.path!==targets[i].path||r.directory!==targets[i].directory||!Number.isInteger(r.mode)||r.mode<0||r.mode>0o7777||r.uid!==null&&!Number.isInteger(r.uid)||r.gid!==null&&!Number.isInteger(r.gid)))throw Error('权限信息不完整，请刷新目录');
   values=rows.map(r=>({path:r.path,directory:r.directory,previous:[r.mode,r.uid,r.gid]}));
   const first=values[0].previous,modes=values.every(x=>x.previous[0]===first[0]),uids=values.every(x=>x.previous[1]===first[1]),gids=values.every(x=>x.previous[2]===first[2]);
   mixedMode=!modes;changeMode.checked=modes;changeOwner.checked=recursive.checked=false;
   oct.value=modes?formatMode(first[0]):'';uid.value=uids&&first[1]!==null?String(first[1]):'';gid.value=gids&&first[2]!==null?String(first[2]):'';uid.placeholder=uids?'数字 UID':'不一致';gid.placeholder=gids?'数字 GID':'不一致';
   current.textContent=modes?formatMode(first[0]):'权限不一致';selectedList.replaceChildren();
   for(const [i,x] of values.entries()){const row=el('div',undefined,'sshPermSelectedRow'),n=el('span',targets[i].name||x.path);n.title=x.path;row.append(n,el('code',formatMode(x.previous[0])),el('small',(x.previous[1]??'—')+'/'+(x.previous[2]??'—'),'muted'));selectedList.append(row);}
   fromOct();ready=true;status.textContent=single?'当前 UID '+(first[1]??'—')+' · GID '+(first[2]??'—'):'批量仅修改所选项目，不递归。';
  }catch(e){if(d.open){status.textContent=e.message||'读取权限失败';status.classList.add('errorText');current.textContent='读取失败';}}
  finally{reading=false;if(d.open)refresh();}
 }
 async function apply(){
  const next=changes();if(busy||!next||next.mode===null&&next.uid===null)return;
  busy=true;refresh();
  try{
   if((!single||next.recursive||next.uid!==null)&&!await uiConfirm('确认修改 '+targets.length+' 项？\n权限：'+(next.mode===null?'保持不变':formatMode(next.mode))+' · UID/GID：'+(next.uid===null?'保持不变':next.uid+'/'+next.gid)+(next.recursive?'\n同时修改目录内所有普通文件和目录权限，属主属组仅修改所选目录。':'')+'\n操作可能影响服务；部分完成时不会自动回滚。',{title:'确认修改文件权限',confirmText:'修改',tone:'warning'}))return;
   if(!d.open)return;
   const r=await ssh.batchPermissions(values,next.mode,next.uid,next.gid,next.recursive);d.close();notice('权限设置已应用 · '+r.changed+' 项'+(r.skipped?'，跳过 '+r.skipped+' 项':''));await fmReload();
  }catch(e){if(d.open){ready=false;status.textContent=(e.message||'修改未完成')+'；请重新读取后核对结果。';status.classList.add('errorText');}}
  finally{busy=false;if(d.open)refresh();}
 }
 d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});d.querySelector('.dialogWindowClose')?.addEventListener('click',e=>{if(busy){e.stopImmediatePropagation();e.preventDefault();}},true);
 refresh();await read();
}

function sshMenu(x,y,item){
 if(fmState.busy||!fmState.ready)return;
 document.querySelector('.sshContextMenu')?.dispatchEvent(new Event('dismiss'));
 if(item&&!fmState.selected.has(item.path)){fmState.selected=new Set([item.path]);fmRenderRows();}
 const chosen=item?fmChosen():[],one=chosen.length===1,mount=chosen.some(e=>e.share_root),virtualRoot=fmAtSmbRoot(),menu=el('div',undefined,'sshContextMenu fmContextMenu');
 menu.setAttribute('role','menu');menu.setAttribute('aria-label',item?'文件操作':'目录操作');
 const dismiss=()=>{menu.remove();document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',key,true);};
 const outside=e=>{if(!menu.contains(e.target))dismiss();},key=e=>{if(e.key==='Escape')dismiss();};
 menu.addEventListener('dismiss',dismiss,{once:true});
 function add(label,fn,danger=false,disabled=false){const b=button(label,()=>{dismiss();return fn();},'sshContextItem'+(danger?' fmContextDanger':''));b.setAttribute('role','menuitem');b.disabled=disabled;menu.append(b);}
 function divider(){if(menu.lastElementChild&&!menu.lastElementChild.classList.contains('fmContextDivider')){const line=el('div',undefined,'fmContextDivider');line.setAttribute('role','separator');menu.append(line);}}
 // Right-click keeps every original item action; multi-delete still uses the selection.
 function onItem(fn){return ()=>{if(!one){fmState.selected=new Set([item.path]);fmRenderRows();}return fn();};}
 if(item){
  add('打开',onItem(()=>item.directory?fmNavigate(item.path):fmState.scope.service!=='local'&&fmMediaKind(item.name)?fmMediaPreview(item,{...fmState.scope},fmVisible()):fmOpenEditor(item)));
  if(!item.directory&&fmImageSupported(item.name))add('图片预览',onItem(()=>fmImagePreview(item,{...fmState.scope},fmVisible())));
  if(!item.directory)add('打开方式',onItem(()=>fmOpenWith(item)));
  if(!item.directory)add('计算文件哈希',onItem(async()=>{const task=await fmCall('workspace_enqueue',{...fmState.scope},{kind:'hash',path:item.path,confirm:true});await fmHashDialog(task);}));
  if(fmState.scope.service!=='local'&&chosen.some(e=>!e.directory&&fmMediaKind(e.name)==='audio'))add('加入播放队列',fmAddSelectedAudio);
  if(ssh&&item.directory)add('在终端打开目录',onItem(()=>ssh.cd(item.path)));
  add('下载',onItem(()=>fmDownload(item)));
  if(chosen.length>1)add('批量打包下载',fmBatchDownload);
  if(!ssh&&fmState.scope.service!=='local'&&!item.share_root)add('分享',onItem(()=>fmShareFile(item,{...fmState.scope})));
  divider();
  add('复制',fmCopySelection);
  add('粘贴',()=>fmPasteSelection(item.directory?item.path:fmState.folder),false,!fmClipboard||!item.directory&&fmState.searchResults!==null);
  add('移动',fmLocalMove,false,mount);
  add('复制路径',onItem(()=>copy(ssh?ssh.absolute(item.path):fmCopyablePath().replace(/\/+$/,'')+'/'+item.name)));
  add('重命名',onItem(()=>fmTransfer('rename')),false,mount);
  divider();
  add('压缩',onItem(()=>fmArchive(item,false)),false,!!item.share_root);
  if(!item.directory&&/\.(zip|tar|tar\.gz|tgz|tar\.bz2|tbz2|tar\.xz|txz)$/i.test(item.name))add('浏览归档内容',onItem(()=>fmBrowseArchive(item)));
  if(chosen.length===2&&chosen.every(x=>x.directory))add('比较两个目录',async()=>{const r=await fmCall('workspace_compare',fmState.scope,{path:chosen[0].path,other:{...fmState.scope,path:chosen[1].path},directory:true}),{d,body,footer}=editorModal('目录内容对比',r.equal?'目录一致':'差异 '+r.total+' 项（最多展示1000项）');for(const x of r.items)body.append(el('p',x.path+' · '+({'left-only':'仅左侧','right-only':'仅右侧','different':'不同'}[x.state])));footer.append(button('关闭',()=>d.close()));});
  if(chosen.length===2&&chosen.every(x=>!x.directory))add('比较所选文件哈希',async()=>{const r=await fmCall('workspace_compare',fmState.scope,{path:chosen[0].path,other:{...fmState.scope,path:chosen[1].path}});notice(r.equal?'两个文件内容一致':'文件内容不同');});
  if(chosen.length>1&&!mount&&(fmSupportsRecycle()||fmState.scope?.service==='netdisk'))add('批量重命名（添加前缀）',async()=>{const prefix=await uiPrompt('为所选项目添加前缀','',{title:'批量重命名',confirmText:'下一步'});if(!prefix)return;const items=chosen.map(x=>({path:x.path,target:fmJoin(fmParent(x.path),prefix+x.name)}));if(!await uiConfirm(items.map(x=>x.path+' → '+x.target).join('\n'),{title:'确认批量重命名',confirmText:'重命名'}))return;await fmWorking(async()=>{await fmCall('workspace_rename_batch',fmState.scope,{items,confirm:true});await fmLoad(fmState.folder);});});
  if(!item.directory&&/\.(zip|tar|tar\.gz|tgz|tar\.bz2|tbz2|tar\.xz|txz)$/i.test(item.name))add('解压',onItem(()=>fmArchive(item,true)));
  if(ssh)add('文件权限',()=>fmPermissions(chosen),false,mount||chosen.length>200);
  divider();
 }
 if(!item){add('查看 ▸',()=>showViewMenu(x,y));divider();add('粘贴',()=>fmPasteSelection(fmState.folder),false,!fmClipboard||fmState.searchResults!==null||virtualRoot);divider();}
 add('上传',()=>fmUploadDialog(),false,virtualRoot);
 add('新建文件',()=>fmNew('create'),false,virtualRoot);
 add('新建文件夹',()=>fmNew('mkdir'),false,virtualRoot);
 divider();
 add('刷新',fmReload);
 add('高级搜索',fmAdvancedSearch);
 add('我的收藏',fmShowFavorites);
 if(item){
  divider();
  add(chosen.length>1?'删除（'+chosen.length+' 项）':'删除',()=>fmDelete(),true,mount);
  divider();
  add('属性',onItem(()=>fmProperties(item)));
 }
 (document.fullscreenElement||document.body).append(menu);
 menu.style.left=Math.max(4,Math.min(x,innerWidth-menu.offsetWidth-4))+'px';menu.style.top=Math.max(4,Math.min(y,innerHeight-menu.offsetHeight-4))+'px';
 document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',key,true);
}
function sshHistoryKey(){return 'ipsync.sshPaths.'+(fmState.scope?.profile_id||'');}
function sshHistory(){try{const x=JSON.parse(localStorage.getItem(sshHistoryKey())||'[]');return Array.isArray(x)?x.filter(p=>typeof p==='string').slice(0,80):[];}catch(_){return [];}}
function saveSshHistory(paths){try{localStorage.setItem(sshHistoryKey(),JSON.stringify(paths.slice(0,80)));}catch(_){}}
function rememberSshPath(path){if(ssh&&fmState.scope)saveSshHistory([path,...sshHistory().filter(p=>p!==path)]);}
function showSshHistory(){const {d,body,footer}=editorModal('路径历史','当前服务器 · 最近访问',false,'sshHistoryDialog');function render(){body.replaceChildren();for(const path of sshHistory()){const row=el('div',undefined,'sshHistoryRow');row.append(button(path,()=>{d.close();$('fmAddressInput').value=path;$('fmAddressInput').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));},'sshHistoryPath'),button('复制',()=>copy(path)),button('×',()=>{saveSshHistory(sshHistory().filter(p=>p!==path));render();}));body.append(row);}if(!body.children.length)body.append(el('p','暂无历史记录','muted'));}render();footer.append(button('清空列表',()=>{saveSshHistory([]);render();}),button('关闭',()=>d.close()));}
let sshTree=null,sshTreeGeneration=0;const sshExpanded=new Set(['']),sshTreeCache=new Map(),sshTreeReads=new Map();
function sshCacheSet(path,entries){sshTreeCache.delete(path);sshTreeCache.set(path,{at:Date.now(),entries:entries.filter(e=>e.directory)});while(sshTreeCache.size>64)sshTreeCache.delete(sshTreeCache.keys().next().value);}
function sshCacheGet(path){const v=sshTreeCache.get(path);if(!v||Date.now()-v.at>30000){sshTreeCache.delete(path);return null;}return v.entries;}
function sshReadTree(path){const scope=fmState.scope;if(sshTreeReads.has(path))return sshTreeReads.get(path);const pending=fmCall('list',scope,{path}).then(r=>{if(fmState.scope===scope)sshCacheSet(path,r.entries||[]);return r.entries||[];}).finally(()=>{if(sshTreeReads.get(path)===pending)sshTreeReads.delete(path);});sshTreeReads.set(path,pending);return pending;}
function sshTreeDraw(){if(!sshTree||sshTree.hidden||!fmState.scope)return;const generation=++sshTreeGeneration;sshTree.replaceChildren();const current=fmState.folder||'';let parent='';for(const part of current.split('/').filter(Boolean)){sshExpanded.add(parent);parent+=(parent?'/':'')+part;}function branch(path,label,depth){const item=el('div',undefined,'sshTreeBranch'),row=el('div',undefined,'sshTreeRow');row.style.paddingLeft=(depth*10)+'px';const arrow=button(sshExpanded.has(path)?'▾':'▸',()=>{if(sshExpanded.has(path))sshExpanded.delete(path);else sshExpanded.add(path);sshTreeDraw();},'sshTreeArrow');const name=button(label,()=>{if(!fmState.busy)fmNavigate(path);},'sshTreeName');name.classList.toggle('active',path===current);name.title=path||'/';row.append(arrow,name);fmBindMoveTarget(row,path);item.append(row);if(sshExpanded.has(path)&&depth<30){const children=el('div');item.append(children);const fill=entries=>{if(generation!==sshTreeGeneration)return;children.replaceChildren();for(const e of entries.filter(e=>e.directory&&e.path!==path))children.append(branch(e.path,e.name,depth+1));};const cached=sshCacheGet(path);if(cached)fill(cached);else{children.textContent='读取中…';sshReadTree(path).then(entries=>{if(generation===sshTreeGeneration)fill(entries);}).catch(()=>{if(generation===sshTreeGeneration)children.textContent='读取失败';});}}return item;}sshTree.append(branch('','/',0));}
function sshTreeDivider(split){
 const bar=el('div',undefined,'sshTreeDivider'),key='ssh.treeWidth.'+(matchMedia('(max-width:900px)').matches?'mobile':'desktop');
 bar.tabIndex=0;bar.title='拖动调整目录宽度，双击恢复默认';
 bar.setAttribute('role','separator');bar.setAttribute('aria-label','目录树宽度');bar.setAttribute('aria-orientation','vertical');
 bar.setAttribute('aria-valuemin','15');bar.setAttribute('aria-valuemax','70');
 let width=32,drag=null;
 function resize(percent,save=false){
  width=Math.min(70,Math.max(15,Number(percent)||32));
  sshTree.style.flexBasis=width+'%';bar.setAttribute('aria-valuenow',String(Math.round(width)));
  if(save)uiRemember(key,width);
 }
 resize(uiPreference(key,32));
 bar.onpointerdown=e=>{
  if(e.button!==0||drag)return;
  e.preventDefault();bar.setPointerCapture(e.pointerId);
  drag={id:e.pointerId,x:e.clientX,start:sshTree.getBoundingClientRect().width,total:split.clientWidth};
 };
 bar.onpointermove=e=>{if(drag?.id===e.pointerId&&drag.total)resize((drag.start+e.clientX-drag.x)*100/drag.total);};
 bar.onpointerup=bar.onpointercancel=bar.onlostpointercapture=e=>{if(drag?.id===e.pointerId){drag=null;resize(width,true);}};
 bar.ondblclick=()=>resize(32,true);
 bar.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();e.stopPropagation();resize(width+(e.key==='ArrowLeft'?-3:3),true);}};
 return bar;
}
function sshToggleColumns(){if(!ssh)return false;if(!sshTree){sshTree=el('div',undefined,'sshDirectoryTree');const wrap=root.querySelector('.fmTableWrap'),split=el('div',undefined,'sshFileSplit');wrap.before(split);split.append(sshTree,sshTreeDivider(split),wrap);sshTree.hidden=true;}sshTree.hidden=!sshTree.hidden;sshTree.parentElement.classList.toggle('sshColumns',!sshTree.hidden);if(!sshTree.hidden){if(fmState.ready)sshCacheSet(fmState.folder,fmState.entries);sshTreeDraw();}return !sshTree.hidden;}
function fmCopyablePath(){const s=fmState;if(!s.scope)return '';const c=(s.connections?.[s.scope.service]||[]).find(x=>x.id===s.scope.profile_id);const base=s.scope.service==='server'?(c?.root||'/'):'/';return (base.replace(/\/+$/,'')+'/'+s.folder.replace(/^\/+/,''))||'/';}
function fmCrumbs(){const nav=$('fmBreadcrumb');$('fmAddressInput').value=fmCopyablePath();$('fmAddressInput').hidden=true;nav.parentElement.classList.remove('fmAddressEditing');nav.hidden=false;$('fmEditPath').disabled=!fmState.scope;$('fmCopyPath').disabled=!fmState.scope;nav.parentElement.title=fmCopyablePath();navLocation.textContent=fmCopyablePath()||'根目录';navLocation.title=navLocation.textContent;const home=button(ssh?'根目录':fmState.scope?$('fmSourceTitle').textContent:'根目录',()=>fmNavigate(''),'fmCrumb');fmBindMoveTarget(home,'');nav.replaceChildren(home);let path='';for(const part of fmState.folder.split('/').filter(Boolean)){path+=(path?'/':'')+part;const p=path;const crumb=button(part,()=>fmNavigate(p),'fmCrumb');fmBindMoveTarget(crumb,p);nav.append(el('span','›','muted'),crumb);}}
function fmConnectionKey(service,id){return service+':'+String(id);}
const fmPickerSizeKey=()=> 'ipsync.fmConnectionPicker.size.'+(innerWidth<=680?'mobile':'desktop');
function fmReadPickerSize(){
 try{const size=JSON.parse(localStorage.getItem(fmPickerSizeKey())||'null');if(size&&Number.isFinite(size.width)&&Number.isFinite(size.height)&&size.width>0&&size.height>0)return size;}catch(_){}
 return null;
}
function fmSavePickerSize(size){try{if(size)localStorage.setItem(fmPickerSizeKey(),JSON.stringify(size));else localStorage.removeItem(fmPickerSizeKey());}catch(_){}}
function fmFitConnectionMenu(size=fmReadPickerSize()){
 const menu=$('fmConnectionPickerMenu'),toggle=$('fmConnectionPickerToggle');
 if(menu.hidden||!toggle.getClientRects().length)return;
 const box=toggle.getBoundingClientRect(),parent=menu.parentElement.getBoundingClientRect();
 const area=menu.closest('#filesView')?.getBoundingClientRect();
 const leftEdge=Math.max(12,(area?.left??0)+4),rightEdge=Math.min(document.documentElement.clientWidth||innerWidth,(area?.right??innerWidth))-12;
 const css=getComputedStyle(menu),defaultWidth=parseFloat(css.getPropertyValue('--fm-picker-default-width'))||360,defaultHeight=parseFloat(css.getPropertyValue('--fm-picker-default-height'))||440;
 const maxWidth=Math.max(1,rightEdge-leftEdge),width=Math.min(maxWidth,Math.max(260,size?.width??defaultWidth));
 const left=Math.max(leftEdge,Math.min(box.left,rightEdge-width));
 const topEdge=Math.max(8,(area?.top??0)+4),bottomEdge=Math.min(innerHeight,(area?.bottom??innerHeight))-10;
 const below=box.bottom+7,spaceBelow=bottomEdge-below,spaceAbove=box.top-7-topEdge;
 const above=spaceBelow<200&&spaceAbove>spaceBelow;
 const maxHeight=Math.max(1,above?spaceAbove:spaceBelow),height=Math.min(maxHeight,Math.max(180,size?.height??defaultHeight));
 menu.style.width=width+'px';menu.style.maxHeight=height+'px';menu.style.height=size?height+'px':'auto';
 menu.style.left=(left-parent.left)+'px';menu.style.top=(above?box.top-7-parent.top-menu.offsetHeight:below-parent.top)+'px';
 const sizeLabel=menu.querySelector('.fmConnectionSizeLabel');if(sizeLabel)sizeLabel.textContent=menu.offsetWidth+' × '+menu.offsetHeight;
}
function fmSetConnectionMenu(open,focus=false){
 const menu=$('fmConnectionPickerMenu'),toggle=$('fmConnectionPickerToggle');
 menu.hidden=!open;toggle.setAttribute('aria-expanded',String(open));
 if(open){fmRenderConnectionMenu();fmFitConnectionMenu();if(focus)requestAnimationFrame(()=>{if(!menu.hidden)$('fmConnectionSearch').focus({preventScroll:true});});}
}
function fmBindPickerResize(){
 const menu=$('fmConnectionPickerMenu'),grip=$('fmConnectionResizeGrip');
 let drag=null;
 const actualSize=()=>({width:menu.offsetWidth,height:menu.offsetHeight});
 function resize(width,height){fmFitConnectionMenu({width,height});return actualSize();}
 grip.addEventListener('pointerdown',e=>{
  if(e.button!==0||menu.hidden)return;e.preventDefault();grip.setPointerCapture(e.pointerId);
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,...actualSize(),moved:false};menu.classList.add('fmPickerResizing');
 });
 grip.addEventListener('pointermove',e=>{
  if(!drag||drag.id!==e.pointerId)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)<3)return;
  drag.moved=true;resize(drag.width+dx,drag.height+dy);
 });
 function finish(e){if(!drag||drag.id!==e.pointerId)return;if(drag.moved)fmSavePickerSize(actualSize());drag=null;menu.classList.remove('fmPickerResizing');}
 for(const type of ['pointerup','pointercancel','lostpointercapture'])grip.addEventListener(type,finish);
 grip.addEventListener('keydown',e=>{
  const delta={ArrowLeft:[-20,0],ArrowRight:[20,0],ArrowUp:[0,-20],ArrowDown:[0,20]}[e.key];if(!delta)return;
  e.preventDefault();const size=actualSize();fmSavePickerSize(resize(size.width+delta[0],size.height+delta[1]));
 });
 $('fmConnectionResizeReset').addEventListener('click',()=>{fmSavePickerSize(null);fmFitConnectionMenu(null);});
}
fmBindPickerResize();
function fmRenderConnectionMenu(){
 const protocolLabel=c=>String(c.protocol||'webdav').toUpperCase()==='WEBDAV'?'WebDAV':String(c.protocol||'').toUpperCase();
 const service=fmState.connectionService||'webdav',all=fmGroupConnections(fmState.connections,service),prefs=fmReadConnectionPrefs(),byId=new Map(all.map(c=>[String(c.id),c])),query=$('fmConnectionSearch').value.trim().toLocaleLowerCase();
 const favorites=prefs.favorites.filter(x=>x.service===service).map(x=>byId.get(x.id)).filter(Boolean);
 const recent=prefs.recent.filter(x=>x.service===service).map(x=>byId.get(x.id)).filter(Boolean);
 const used=new Set(),favoritesBox=$('fmConnectionFavorites'),recentBox=$('fmConnectionRecent'),allBox=$('fmConnectionList');
 favoritesBox.replaceChildren();recentBox.replaceChildren();allBox.replaceChildren();
 const section=(box,title,items)=>{
  if(!items.length)return;
  const wrap=el('section',undefined,'fmConnectionSection');wrap.append(el('h4',title,'fmConnectionSectionTitle'));
  for(const c of items){
   const id=String(c.id),key=fmConnectionKey(service,id),favorite=prefs.favorites.some(x=>x.service===service&&x.id===id),current=fmState.scope?.service===(c.category==='webdav'?'server':service)&&String(fmState.scope?.profile_id)===id;
   const row=el('div',undefined,'fmConnectionOption'),pick=button('',()=>{fmSetConnectionMenu(false);return fmSelectConnection(service,c);},'fmConnectionPick');
   pick.append(fileIcon(true),el('span',fmConnectionLabel(c)));if(service==='webdav')pick.append(el('small',protocolLabel(c),'fmConnectionSelectedBadge fmConnectionProtocolBadge'));
   if(service==='netdisk'&&c.needs_reauth)pick.append(el('small','待重新授权','fmConnectionSelectedBadge'));
   if(current&&service!=='webdav')pick.append(el('small','当前','fmConnectionSelectedBadge'));
   pick.title=fmConnectionLabel(c);pick.setAttribute('aria-pressed',String(current));
   const star=button(favorite?'★':'☆',()=>{},'fmConnectionFavorite');
   star.textContent=favorite?'★':'☆';star.title=favorite?'取消收藏':'收藏连接';star.setAttribute('aria-label',(favorite?'取消收藏 ':'收藏 ')+fmConnectionLabel(c));star.setAttribute('aria-pressed',String(favorite));
   star.addEventListener('click',e=>{
    e.preventDefault();e.stopPropagation();
    const next=fmReadConnectionPrefs(),exists=next.favorites.some(x=>x.service===service&&x.id===id);
    next.favorites=exists?next.favorites.filter(x=>x.service!==service||x.id!==id):[{service,id},...next.favorites].slice(0,150);
    fmWriteConnectionPrefs(next);fmRenderConnectionMenu();
   });
   row.append(pick,star);wrap.append(row);used.add(key);
  }
  box.append(wrap);
 };
 if(query){
  const matches=all.filter(c=>(fmConnectionLabel(c)+' '+(service==='webdav'?protocolLabel(c):(c.protocol||''))).toLocaleLowerCase().includes(query));
  section(allBox,'搜索结果',matches);
  if(!matches.length)allBox.append(el('p','没有找到匹配的连接','fmConnectionEmpty'));
 }else{
  section(favoritesBox,'收藏',favorites);
  section(recentBox,'最近使用',recent.filter(c=>!used.has(fmConnectionKey(service,c.id))));
  section(allBox,'全部连接',all.filter(c=>!used.has(fmConnectionKey(service,c.id))));
  if(!all.length)allBox.append(el('p','此类型尚未配置连接，请点击“管理连接”添加。','fmConnectionEmpty'));
 }
}
function fmSyncNetdisks(entries){
 if(ssh||!root.isConnected||!fmState.connections||!Array.isArray(entries))return;
 fmState.connections.netdisk=entries;
 if(fmState.scope?.service==='netdisk'&&!entries.some(c=>String(c.id)===String(fmState.scope.profile_id))){
  if(!fmState.busy){fmState.scope=null;fmReset();$('fmSourceTitle').textContent='选择连接';$('fmSourceType').textContent='远程存储';}
 }
 fmDrawConnections();
}
window.addEventListener('ipNetdiskConnectionsChanged',e=>fmSyncNetdisks(e.detail));
window.addEventListener('ipServerConnectionsChanged',async e=>{if(ssh||!root.isConnected||!fmState.connections||!Array.isArray(e.detail))return;
 const scope=fmState.scope,old=(fmState.connections?.[scope?.service]||[]).find(c=>c.id===scope?.profile_id);
 try{const current=await api('/api/storage/files',{action:'connections'});if(!root.isConnected)return;fmState.connections.webdav=current.webdav||[];fmState.connections.server=current.server||e.detail;}catch(_){fmState.connections.server=e.detail;}
 if(scope===fmState.scope&&['webdav','server'].includes(scope?.service)&&!fmState.busy){
  const next=(fmState.connections[scope.service]||[]).find(c=>c.id===scope.profile_id);
  if(!next||(old?.protocol&&(old.protocol!==next.protocol||old.share!==next.share||old.root!==next.root))){fmState.scope=null;fmReset();$('fmSourceTitle').textContent='选择连接';$('fmSourceType').textContent='远程存储';}
 }
 fmDrawConnections();
});
function fmDrawConnections(){
 const types=$('fmConnectionTypes'),controls=$('fmGithubControls');
 storagePanel.append(controls);controls.hidden=fmState.scope?.service!=='github';
 types.replaceChildren();
 for(const service of fmConnectionOrder.filter(v=>!ssh||v!=='netdisk')){
  const count=fmGroupConnections(fmState.connections,service).length,b=button('',()=>{
   fmState.connectionService=service;fmDrawConnections();fmSetConnectionMenu(true,true);
  },'fmConnectionType'+(fmState.connectionService===service?' active':''));
  b.append(el('span',fmServiceLabels[service]),el('small',String(count)));
  b.setAttribute('role','tab');b.setAttribute('aria-selected',String(fmState.connectionService===service));b.title=fmServiceLabels[service]+'连接 · '+count+' 个';
  types.append(b);
 }
 const currentService=fmState.scope?.service,current=fmState.scope&&(fmState.connections?.[currentService]||[]).find(c=>String(c.id)===String(fmState.scope.profile_id));
 $('fmConnectionCurrentName').textContent=current?fmServiceLabels[fmDisplayService(currentService,current)]+' · '+fmConnectionLabel(current):'尚未连接';
 $('fmConnectionCurrentName').title=current?fmServiceLabels[fmDisplayService(currentService,current)]+' · '+fmConnectionLabel(current):'尚未连接';
 fmRenderConnectionMenu();fmButtons();
}
$('fmConnectionPickerToggle').addEventListener('click',()=>fmSetConnectionMenu($('fmConnectionPickerMenu').hidden,true));
$('fmConnectionSearch').addEventListener('input',fmRenderConnectionMenu);
$('fmConnectionSearch').addEventListener('keydown',e=>{if(e.key==='Escape'){fmSetConnectionMenu(false);$('fmConnectionPickerToggle').focus({preventScroll:true});}});
$('fmManageConnections').addEventListener('click',()=>{const service=fmState.connectionService||'webdav';fmSetConnectionMenu(false);if(service==='local'){notice('本地工作目录由系统授权配置管理');return;}view('settings',service).catch(fail);});
document.addEventListener('pointerdown',e=>{if(!storagePanel.contains(e.target))fmSetConnectionMenu(false);},true);
function fmSetSide(expanded,persist=true){root.classList.toggle('fmSideCollapsed',!expanded);if(persist&&!ssh)uiRemember(fmLayoutKey+'.expanded',expanded);fmSyncStoragePanel();}
function fmClearSearch(){const s=fmState;s.searchResults=null;s.searchTerm='';s.searchWarning='';s.readNotice='';s.selected.clear();$('fmSearch').value='';}
function fmReset(){fmLastClick=null;fmLastOpen=null;fmCancelBackground();fmBrowseCache.clear();fmState.browsePartial=false;sshTreeGeneration++;sshTreeCache.clear();sshTreeReads.clear();sshTree?.replaceChildren();sshExpanded.clear();sshExpanded.add('');fmClearSearch();const s=fmState;s.ready=false;s.entries=[];s.selected.clear();s.folder='';s.history=[''];s.index=0;s.cap=0;s.warning='';s.last='';$('fmSearch').value='';$('fmLimit').textContent='';fmCrumbs();fmRenderRows();}
function fmRememberStorage(){if(!ssh&&fmState.scope)uiRemember('fm.lastStorage',{...fmState.scope});}
function fmCancelRead(reason){
 const read=fmPendingRead;if(!read||read.controller.signal.aborted)return false;
 read.reason=reason||(read.action==='list'?'已取消目录读取，可点击刷新重试。':'已取消搜索，已恢复当前目录。');
 read.controller.abort();fmButtons();
 fmCall('workspace_cancel_read',{}, {read_id:read.id}).catch(()=>{});
 return true;
}
async function fmReadCall(action,scope,extra){
 const controller=new AbortController(),id=fmReadId();
 const read={action,id,controller,reason:''};fmPendingRead=read;fmButtons();
 const timer=action==='list'?setTimeout(()=>{if(fmPendingRead===read)fmCancelRead('读取目录超时，已停止，可点击刷新重试。');},60000):0;
 try{
  const result=await fmCall(action,scope,{...extra,read_id:id},controller.signal);
  if(controller.signal.aborted)throw new DOMException(read.reason,'AbortError');
  return result;
 }catch(e){if(controller.signal.aborted)throw new DOMException(read.reason,'AbortError');throw e;}
 finally{clearTimeout(timer);if(fmPendingRead===read){fmPendingRead=null;fmButtons();}}
}
async function fmWorking(fn,keepBrowseCache=false){const s=fmState;if(s.busy)return;if(!keepBrowseCache)fmBrowseCache.clear();s.busy=true;s.readNotice='';fmButtons();try{await fn();}catch(e){if(e.name==='AbortError'){s.last='';s.readNotice=e.message||'已取消操作';}else{s.last=e.message;fmMessage(e.message,true);fail(e);}}finally{s.busy=false;fmRenderRows();if(s.last)fmMessage(s.last,true);}}
async function openStorageManager(force=false){
 if(fmState.busy||(fmState.connections&&!force))return;
 let preferred=null;
 await fmWorking(async()=>{
  fmMessage('正在读取已保存连接…');fmState.connections=await fmCall('connections',{});fmState.scope=null;
  preferred=ssh?null:fmStoredConnection(fmState.connections,uiPreference('fm.lastStorage'));
  fmState.connectionService=preferred?.service||(ssh?'server':fmConnectionOrder.find(service=>fmGroupConnections(fmState.connections,service).length)||'webdav');
  fmSetSide(ssh||uiPreference(fmLayoutKey+'.expanded',true)!==false,false);$('fmGithubControls').hidden=true;$('fmSourceTitle').textContent='选择连接';$('fmSourceType').textContent='远程存储';fmReset();fmDrawConnections();
  const available=Object.values(fmState.connections||{}).some(items=>Array.isArray(items)&&items.length);
  fmMessage(preferred?'正在打开上次使用的存储空间…':ssh?'请选择顶部存储连接':available?'请选择要打开的存储空间。':'暂无已配置的存储空间，请先在系统设置中添加连接。');
 });
 if(preferred&&!fmState.scope)await fmSelectConnection(preferred.service,preferred.connection,preferred.preferred);
}
async function fmSelectConnection(service,c,preferredScope=null){if(service==='netdisk'&&c.needs_reauth){notice('此网盘需要在高级设置 → 网盘配置中重新授权',true);return;}await fmWorking(async()=>{const s=fmState;s.connectionService=service;fmSetConnectionMenu(false);s.scope={service:c.category==='webdav'?'server':service,profile_id:c.id};fmReset();fmDrawConnections();$('fmSourceTitle').textContent=fmConnectionLabel(c);$('fmSourceType').textContent=c.category==='webdav'?'WebDAV 文件空间 · '+String(c.protocol).toUpperCase():service==='github'?'GitHub 仓库':service==='server'?'服务器文件空间':service==='local'?'本地授权目录':service==='netdisk'?'网盘文件空间':'WebDAV 文件空间';$('fmGithubControls').hidden=service!=='github';if(service!=='github'){await fmLoad('');fmRememberStorage();fmRememberConnection(service,c);if(!ssh&&fmMobile()&&s.ready)fmSetSide(false,false);return;}
  $('fmRepo').replaceChildren();$('fmBranch').replaceChildren();fmMessage('正在读取 GitHub 仓库…');const r=await fmCall('repos',s.scope);const repos=r.repositories||[];for(const repo of repos){const option=el('option',repo.owner+'/'+repo.name+(repo.archived?' · 已归档':'')+(repo.private?' · 私有':''));option.value=repo.owner+'/'+repo.name;option.dataset.branch=repo.default_branch||'main';$('fmRepo').append(option);}if(!repos.length)throw new Error('未发现可访问的仓库，请检查 Token 权限');const preferredRepo=preferredScope?.owner&&preferredScope?.repo?preferredScope.owner+'/'+preferredScope.repo:(c.owner&&c.repo?c.owner+'/'+c.repo:'');if(preferredRepo&&repos.some(r=>r.owner+'/'+r.name===preferredRepo))$('fmRepo').value=preferredRepo;const preferredBranch=preferredScope?.branch||(c.branch||null);await fmLoadBranches($('fmRepo').value,preferredBranch);fmRememberConnection(service,c);});}
async function fmOpenNetdisk(preferred=null){
 if(ssh||fmState.busy)return notice('当前窗口正在执行文件操作，请稍后重试',true);
 if(!fmState.connections)await openStorageManager();
 if(!fmState.connections)return;
 const r=await api('/api/netdisk',{action:'connections'});fmSyncNetdisks(r.entries||[]);
 fmSetSide(true);fmState.connectionService='netdisk';fmDrawConnections();
 const connection=(fmState.connections.netdisk||[]).find(c=>String(c.id)===String(preferred));
 if(connection)await fmSelectConnection('netdisk',connection);else fmSetConnectionMenu(true,true);
}
async function fmLoadBranches(repo,preferred){const s=fmState,[owner,name]=repo.split('/');s.scope={service:'github',profile_id:s.scope.profile_id,owner,repo:name};fmReset();$('fmBranch').replaceChildren();fmMessage('正在读取分支…');const result=await fmCall('branches',s.scope);for(const b of result.branches||[]){const o=el('option',b.name+(b.protected?' · 受保护':''));o.value=b.name;$('fmBranch').append(o);}if(!$('fmBranch').options.length)throw new Error('仓库没有可访问的分支（空仓库需先初始化）');const def=preferred||$('fmRepo').selectedOptions[0]?.dataset.branch;if([...$('fmBranch').options].some(o=>o.value===def))$('fmBranch').value=def;s.scope.branch=$('fmBranch').value;await fmLoad('');fmRememberStorage();}
// A bounded, per-window memory cache paints known folders immediately.
function fmCachedBrowse(scope,path){
 const key=fmBrowseKey(scope,path),cached=fmBrowseCache.get(key);
 if(!cached||Date.now()-cached.at>30000){fmBrowseCache.delete(key);return null;}
 fmBrowseCache.delete(key);fmBrowseCache.set(key,cached);return cached.entries;
}
function fmRememberBrowse(scope,path,entries){
 if(entries.length>5000)return;
 const key=fmBrowseKey(scope,path);fmBrowseCache.delete(key);
 fmBrowseCache.set(key,{at:Date.now(),entries:entries.slice()});
 let total=0;for(const x of fmBrowseCache.values())total+=x.entries.length;
 while(fmBrowseCache.size>16||total>20000){
  const oldest=fmBrowseCache.keys().next().value;total-=fmBrowseCache.get(oldest).entries.length;fmBrowseCache.delete(oldest);
 }
}
function fmCancelBackground(reason='剩余文件尚未加载，请刷新目录'){
 const job=fmBackground;if(!job)return false;
 fmBackground=null;job.controller?.abort();
 if(job.id)fmCall('workspace_cancel_read',{}, {read_id:job.id}).catch(()=>{});
 if(job.cursor&&fmStreamScope(job.scope))fmCall('browse_cancel',job.scope,{browse_cursor:job.cursor}).catch(()=>{});
 if(fmState.folder===job.path&&fmState.scope?.service===job.scope.service&&fmState.scope?.profile_id===job.scope.profile_id){
  fmState.browsePartial=true;fmState.warning=reason;
 }
 return true;
}
async function fmBackgroundBrowse(job){
 const s=fmState,current=()=>fmBackground===job&&root.isConnected&&s.scope?.service===job.scope.service&&s.scope.profile_id===job.scope.profile_id&&s.folder===job.path;
 let lastPaint=0;
 try{
  while(job.cursor&&current()){
   const controller=new AbortController(),id=fmReadId();job.controller=controller;job.id=id;
   const timer=setTimeout(()=>{controller.abort();fmCall('workspace_cancel_read',{}, {read_id:id}).catch(()=>{});},60000);
   let result;
   try{result=await fmCall('list',job.scope,{path:job.path,browse:true,browse_cursor:job.cursor,read_id:id},controller.signal);}
   finally{clearTimeout(timer);if(job.id===id){job.id=null;job.controller=null;}}
   if(!current())return;
   if(result.path!==job.path)throw Error('目录已变化，请刷新');
   const rows=result.entries||[],seen=new Set(s.entries.map(e=>e.path));
   if(rows.some(e=>seen.has(e.path)))throw Error('目录已变化，请刷新');
   s.entries=s.entries.concat(rows);job.cursor=result.next_cursor||null;
   s.browsePartial=!!job.cursor;s.warning=job.cursor?'正在后台加载剩余文件…':'';
   if(!job.cursor){
    fmRememberBrowse(job.scope,job.path,s.entries);
    break;
   }
   if(Date.now()-lastPaint>250){lastPaint=Date.now();fmRememberBrowse(job.scope,job.path,s.entries);if(sshTree&&!sshTree.hidden){sshCacheSet(job.path,s.entries);sshTreeDraw();}if(!s.busy)fmRenderRows();}
  }
 }catch(e){
  if(current()){s.browsePartial=true;s.warning='剩余文件读取未完成，请刷新目录（'+(e.name==='AbortError'?'读取超时':e.message)+'）';}
  if(job.cursor&&fmStreamScope(job.scope))fmCall('browse_cancel',job.scope,{browse_cursor:job.cursor}).catch(()=>{});
 }finally{
  if(fmBackground===job){fmBackground=null;if(root.isConnected){if(sshTree&&!sshTree.hidden){sshCacheSet(job.path,s.entries);sshTreeDraw();}if(!s.busy)fmRenderRows();}}
 }
}
async function fmLoad(path,allowCache=false){
 const s=fmState;fmCancelBackground();
 const previous={ready:s.ready,folder:s.folder,entries:s.entries,cap:s.cap,warning:s.warning,browsePartial:s.browsePartial,page:fmPagerState.page};
 const scope={...s.scope},progressive=fmProgressive(scope);
 const cached=progressive&&allowCache?fmCachedBrowse(scope,path):null;
 fmPagerState.page=1;fmClearSearch();
 const keepRows=s.ready&&s.folder===path;s.ready=false;
 if(cached)s.entries=cached.slice();else if(!keepRows)s.entries=[];
 s.browsePartial=false;s.warning='';s.selected.clear();s.folder=path;s.last='';$('fmSearch').value='';
 fmCrumbs();fmRenderRows();fmMessage(cached?'已显示缓存，正在刷新目录…':'正在读取目录…');
 let r;
 try{r=await fmReadCall('list',scope,{path,...(progressive?{browse:true,browse_refresh:!allowCache}:{})});}
 catch(e){
  if(e.name==='AbortError'){Object.assign(s,{ready:previous.ready,folder:previous.folder,entries:previous.entries,cap:previous.cap,warning:previous.warning,browsePartial:previous.browsePartial});fmPagerState.page=previous.page;fmCrumbs();}
  else s.entries=[];
  throw e;
 }
 s.folder=r.path;s.entries=r.entries||[];s.cap=r.max_bytes;s.browsePartial=progressive&&!!r.next_cursor;
 s.warning=s.browsePartial?'正在后台加载剩余文件…':r.truncated||r.github_limit?'目录可能仅显示部分项目':'';
 s.ready=true;$('fmLimit').textContent='';fmCrumbs();rememberSshPath(fmCopyablePath());
 if(sshTree&&!sshTree.hidden){sshCacheSet(s.folder,s.entries);sshTreeDraw();}
 if(progressive){
  fmRememberBrowse(scope,s.folder,s.entries);
  if(s.browsePartial){const job={scope,path:s.folder,cursor:r.next_cursor,action:'list',controller:null,id:null};fmBackground=job;setTimeout(()=>fmBackgroundBrowse(job),0);}
 }
}
async function fmNavigate(path,mode='push'){
 if(fmState.busy||!fmState.scope)return;
 await fmWorking(async()=>{const s=fmState;const oldIndex=s.index;try{await fmLoad(path,true);if(mode==='push'&&s.history[s.index]!==path){s.history=s.history.slice(0,s.index+1);s.history.push(path);s.index=s.history.length-1;}else if(mode==='back')s.index=oldIndex-1;else if(mode==='forward')s.index=oldIndex+1;}finally{fmRenderRows();}},true);fmRenderRows();
}
async function fmReload(){if(fmState.busy||!fmState.scope)return;if(fmState.searchResults!==null)return fmRunSearch();await fmWorking(()=>fmLoad(fmState.folder));fmRenderRows();}
async function fmScanNames(list,start,term,stop,progress){const queue=[start],seen=new Set(),found=new Map();let failures=0,partial=false,scanned=0,items=0;while(queue.length&&!stop()&&scanned<250&&items<20000&&found.size<1000){const path=queue.shift();if(seen.has(path))continue;seen.add(path);scanned++;try{const r=await list(path);if(r.truncated||r.github_limit)partial=true;for(const e of r.entries||[]){if(items++>=20000||found.size>=1000){partial=true;break;}if(typeof e.path!=='string'||typeof e.name!=='string'||!e.path||e.path===path)continue;if(e.name.toLowerCase().includes(term))found.set(e.path,e);if(e.directory&&!seen.has(e.path))queue.push(e.path);}}catch(e){failures++;}progress(scanned,found.size);}return {entries:[...found.values()],warning:[stop()?'已停止':queue.length||partial?'结果可能不完整（达到扫描上限或目录列表受限）':'',failures?'读取失败目录 '+failures+' 个':''].filter(Boolean).join(' · ')};}
async function fmAdvancedSearch(){
 const target={scope:{...fmState.scope},folder:fmState.folder};
 const {d,body,footer}=editorModal('高级搜索','从当前目录开始扫描，最多20000项；文本内容仅检查1MiB以内UTF-8文件。',false,'fmAdvancedSearchDialog'),mode=el('select'),term=el('input'),min=el('input');for(const [k,v] of [['name','名称'],['content','文本内容'],['large','大文件'],['empty','空文件夹'],['regex','基础正则'],['duplicates','重复文件（SHA256）']]){const o=el('option',v);o.value=k;mode.append(o);}term.placeholder='搜索关键词';min.type='number';min.min='0';min.value='100';const cached=el('input');cached.type='checkbox';const cacheLabel=el('label',undefined,'check');cacheLabel.append(cached,el('span','名称搜索使用上次索引（可能过期）'));body.append(mode,term,el('p','大文件最小容量（MiB）','muted'),min,cacheLabel);footer.append(button('搜索',async()=>{const query={mode:mode.value,term:term.value,cached:cached.checked,minimum:Math.max(0,Math.floor(Number(min.value)*1048576))};if(!root.isConnected||!fmSameScope(target.scope,fmState.scope)||target.folder!==fmState.folder){notice('请返回原存储目录后搜索，或重新打开高级搜索',true);return;}d.close();await fmSearchRequest({...query,path:target.folder});},'primary'));
}
async function fmSearchRequest(query){
 const s=fmState;if(s.busy||!s.ready)return;fmCancelBackground();const scope={...s.scope},previousPage=fmPagerState.page;
 await fmWorking(async()=>{
  s.searchResults=[];s.searchTerm=query.term||'';s.searchWarning='';s.selected.clear();s.last='';fmPagerState.page=1;fmRenderRows();fmMessage('正在搜索…');
  try{const result=await fmReadCall('workspace_search',scope,query);s.searchResults=result.entries||[];s.searchWarning=result.partial?'达到扫描或结果上限，结果可能不完整':'';}
  catch(e){if(e.name==='AbortError'){fmClearSearch();fmPagerState.page=previousPage;}throw e;}
 });
}
async function fmRunSearch(){const s=fmState,term=$('fmSearch').value.trim().toLowerCase(),mode=$('fmSearchScope').value;if(s.busy||!s.ready)return;if(!term){fmClearSearch();fmRenderRows();return;}if(mode==='current'){s.searchResults=null;s.searchWarning='';s.readNotice='';s.selected.clear();fmRenderRows();return;}await fmSearchRequest({path:mode==='storage'?'':s.folder,term,mode:'name'});}
function fmNamePath(name){const n=name.trim();if(!n||n==='.'||n==='..'||/[\\/\x00-\x1f]/.test(n))throw new Error('请输入有效名称，不包含路径分隔符');return (fmState.folder?fmState.folder+'/':'')+n;}
async function fmNew(action){
 if(!fmState.ready||fmState.busy)return;
 const scope={...fmState.scope},folder=fmState.folder;
 const name=await uiPrompt(action==='mkdir'?'文件夹名称':'文件名称','',{title:action==='mkdir'?'新建文件夹':'新建文件',confirmText:'创建',tone:'info'});
 if(name===null)return;
 if(!fmState.ready||fmState.busy||!fmSameScope(scope,fmState.scope)||fmState.folder!==folder){notice('存储或目录已切换，请重新创建',true);return;}
 const path=fmNamePath(name);
 await fmWorking(async()=>{fmMessage(action==='create'?'正在创建 0 字节文件…':'正在创建文件夹…');await fmCall(action,scope,{path,confirm:true,...(action==='create'?{empty:true}:{})});await fmLoad(folder);notice('创建成功');});
}
async function fmLaunch(item,scope,kind,fallbackKind=null){
 if(kind==='wps'){try{return await fmOpenNativeWps(item,scope);}catch(e){notice(e.message,true);if(fallbackKind==='preview')return fmLaunch(item,scope,'preview');if(fallbackKind==='chooser')return fmOpenWith(item);return;}}
 // Ordinary text/CSV/code use the actual native document model. The optional
 // Monaco page is embedded only when explicitly selected, with native fallback.
 if(kind==='text'||kind==='code')return fmNativeFileEditor(item,scope,kind==='code');
 if(kind==='preview')return fmEmbeddedDocument(item,scope,'preview');
 if(kind==='monaco')return fmEmbeddedDocument(item,scope,kind,()=>fmNativeFileEditor(item,scope,true));
 if(kind!=='office')return fmNativeFileEditor(item,scope,false);
 const tab=window.open('about:blank','_blank');if(tab)tab.opener=null;
 try{const request={...scope,path:item.path,...(scope.service==='netdisk'?{item_id:item.id}:{})},r=await editorsCall('start',{kind,...request}),href='/editor/office#'+r.session;
  if(tab)tab.location.href=href;else{const {d,body,footer}=editorModal('打开 ONLYOFFICE',item.name),a=el('a','点击打开');a.href=href;a.target='_blank';a.rel='noopener noreferrer';body.append(a);footer.append(button('关闭',()=>d.close()));}
 }catch(e){if(tab)tab.close();if(fallbackKind){notice('ONLYOFFICE 打开失败，已切换内置预览：'+e.message,true);return fmLaunch(item,scope,fallbackKind);}notice(e.message,true);}
}
function fmNativeFileEditor(item,scope,codeMode=false){
 const operator=obj=>fmCall(obj.action,scope,{...obj,...(scope.service==='netdisk'?{item_id:item.id}:{})});
 const done=()=>root.isConnected?fmReload():Promise.resolve();
 let tab;try{tab=fmDocumentTab(item,scope,'native');}catch(e){return fileEditDialog(item.path,operator,done,null,codeMode);}
 if(tab)return fileEditDialog(item.path,operator,done,tab,codeMode).catch(e=>{tab.remove();notice('多标签编辑器打开失败，已切换到内置弹窗：'+e.message,true);return fileEditDialog(item.path,operator,done,null,codeMode);});
}
function fmTableEditor(item,scope){return fmNativeFileEditor(item,scope);}
async function fmOpenEditor(item,scope={...fmState.scope}){
 if(!item||item.directory)return;
 if(fmImageSupported(item.name))return fmImagePreview(item,scope,fmVisible());
 if(scope.service!=='local'&&fmMediaKind(item.name))return fmMediaPreview(item,scope,fmVisible());
 if(/\.pdf$/i.test(item.name)){
  if(nativeWpsAvailable())return fmLaunch(item,scope,'wps','preview');
  const s=await editorsCall('settings').catch(()=>({office_enabled:false}));
  return s.office_enabled?fmLaunch(item,scope,'office','preview'):fmLaunch(item,scope,'preview');
 }
 if(extPreview(item.name))return fmLaunch(item,scope,'preview');
 if(/\.csv$/i.test(item.name))return fmTableEditor(item,scope);
 if(extText(item.name))return fmLaunch(item,scope,extPlain(item.name)?'text':'code');
 if(extOffice(item.name)){if(nativeWpsAvailable())return fmLaunch(item,scope,'wps','chooser');const s=await editorsCall('settings').catch(()=>({office_enabled:false}));if(s.office_enabled)return fmLaunch(item,scope,'office');if(/\.xlsx$/i.test(item.name))return fmTableEditor(item,scope);if(extOfficeBasic(item.name))return fmOfficePreview(item,scope);return fmOpenWith(item);}
 return fmDownload(item,scope);
}
async function fmNativeDownload(scope,extra,name){
 const r=await fmStorageCall('download_ticket',scope,extra);
 if(!/^\/api\/storage\/download\/[A-Za-z0-9_-]+$/.test(r.url))throw Error('下载授权无效');
 const a=el('a');a.href=r.url;a.download=name;document.body.append(a);a.click();a.remove();
 notice('下载请求已交给浏览器，请在浏览器下载列表查看进度');
}
async function fmBatchDownload(){
 const items=fmTopItems(fmChosen()).map(x=>({path:x.path,directory:!!x.directory}));if(!items.length)return;const scope={...fmState.scope};
 await fmWorking(()=>fmNativeDownload(scope,{kind:'workspace_batch_download',path:fmState.searchResults!==null?'':fmState.folder,items},'selected-files.zip'));
}
async function fmDownload(item,scope={...fmState.scope}){if(!item)return;await fmWorking(()=>fmNativeDownload(scope,{kind:'download',path:item.path,directory:!!item.directory,...(scope.service==='netdisk'&&item.id?{item_id:item.id}:{})},item.name+(item.directory?'.zip':'')));fmRenderRows();}
// Upload dialog supports native file picker and folder traversal, preserving relative paths.
function fmRemoteUpload(target=null){if(!root.isConnected||!fmState.ready||fmState.busy)return;const dest=target?.scope||{...fmState.scope},base=target?.folder??fmState.folder,{d,body,footer}=editorModal('从远程存储上传','目标：'+fmScopeLabel(dest)+' / '+base,false,'fmRemoteUploadDialog');const select=el('select'),repo=el('select'),branch=el('select'),pathLabel=el('div',undefined,'fmRemoteUploadPath'),list=el('div',undefined,'fmTransferList'),status=el('p','','muted'),choices=new Map(),queued=new Map();let source=null,folder='',generation=0,busy=false,ready=false;const opt=(name,value)=>{const o=el('option',name);o.value=value;return o;};for(const service of ['server','github','webdav','local','netdisk'])for(const c of fmState.connections?.[service]||[]){if(service==='netdisk'&&c.needs_reauth)continue;const key=service+':'+c.id;choices.set(key,{service,profile_id:c.id,profile:c});select.append(opt((service==='server'?(c.category==='webdav'?'WebDAV · ':'')+(c.protocol||'服务器').toUpperCase():({github:'GitHub',webdav:'WebDAV',local:'本地',netdisk:'网盘'})[service])+' · '+c.label,key));}const fields=el('div',undefined,'fmRemoteUploadFields'),nav=el('div',undefined,'fmNav'),up=button('上一级',()=>browse(folder.split('/').slice(0,-1).join('/'))),home=button('根目录',()=>browse(''));nav.append(home,up);fields.append(select,repo,branch);body.append(fields,nav,pathLabel,list,status);const ok=button('开始上传',submit,'primary');footer.append(button('清空选择',()=>{queued.clear();renderStatus();list.querySelectorAll('input').forEach(c=>c.checked=false);}),ok);function renderStatus(){status.textContent='已选择 '+queued.size+' 项 · 保留文件夹结构，同名不覆盖';ok.disabled=busy||!queued.size;}function lock(v){busy=v;for(const x of [select,repo,branch,up,home])x.disabled=v;renderStatus();}function key(e){return JSON.stringify([source,e.path]);}async function browse(p){if(!source||busy)return;const gen=++generation;lock(true);ready=false;list.replaceChildren(el('p','正在读取…','muted'));try{const r=await fmCall('list',source,{path:p});if(gen!==generation||!fmDialogAlive(d))return;folder=r.path||'';pathLabel.textContent='/'+folder;list.replaceChildren();for(const e of r.entries||[]){const row=el('div',undefined,'fmRemoteUploadRow'),c=el('input');c.type='checkbox';const k=key(e);c.checked=queued.has(k);c.addEventListener('change',()=>{if(c.checked)queued.set(k,{scope:{...source},item:e});else queued.delete(k);renderStatus();});const name=button((e.directory?'📁 ':'')+e.name,()=>e.directory?browse(e.path):(c.checked=!c.checked,c.dispatchEvent(new Event('change'))),'secondary');row.append(c,name,el('small',e.directory?'文件夹':fmFormatSize(e.size),'muted'));list.append(row);}ready=true;if(!list.children.length)list.append(el('p','空目录','muted'));}catch(e){list.replaceChildren(el('p',e.message,'errorText'));}finally{if(gen===generation)lock(false);}}async function selectSource(){if(busy)return;const c=choices.get(select.value);if(!c)return;source={service:c.service,profile_id:c.profile_id};repo.hidden=branch.hidden=c.service!=='github';if(c.service!=='github')return browse('');lock(true);try{const r=await fmCall('repos',source);repo.replaceChildren();for(const x of r.repositories||[]){const o=opt(x.owner+'/'+x.name,x.owner+'/'+x.name);o.dataset.branch=x.default_branch||'main';repo.append(o);}const preferred=c.profile.owner+'/'+c.profile.repo;if([...repo.options].some(o=>o.value===preferred))repo.value=preferred;}finally{lock(false);}await selectRepo();}async function selectRepo(){if(busy||!repo.value)return;const [owner,name]=repo.value.split('/');source={service:'github',profile_id:choices.get(select.value).profile_id,owner,repo:name};lock(true);try{const r=await fmCall('branches',source);branch.replaceChildren();for(const b of r.branches||[])branch.append(opt(b.name,b.name));const preferred=repo.selectedOptions[0]?.dataset.branch;if([...branch.options].some(o=>o.value===preferred))branch.value=preferred;}finally{lock(false);}await selectBranch();}async function selectBranch(){if(!branch.value)return;source={...source,branch:branch.value};await browse('');}select.addEventListener('change',()=>selectSource().catch(fail));repo.addEventListener('change',()=>selectRepo().catch(fail));branch.addEventListener('change',()=>selectBranch().catch(fail));async function submit(){if(busy||!queued.size||fmState.busy)return;if(!root.isConnected){notice('原文件窗口已关闭，请重新打开上传窗口',true);return;}const items=[...queued.values()];if(new Set(items.map(x=>x.item.name)).size!==items.length){notice('存在同名目标，请分批上传',true);return;}if(!await uiConfirm('从远程存储复制 '+items.length+' 项到 '+fmScopeLabel(dest)+' / '+base+'？同名目标不覆盖，源文件不会删除。',{title:'确认远程上传',confirmText:'上传'}))return;if(fmState.busy)return;d.close();await fmWorking(async()=>{let done=0;const errors=[];for(const {scope,item} of items){try{const target=(base?base+'/':'')+item.name;if(!item.directory||['local','server','netdisk'].includes(dest.service)){await fmCall('workspace_enqueue',dest,{kind:'copy',path:target,source:{...scope,path:item.path},directory:!!item.directory,confirm:true});done++;continue;}const st=await fmCall('stat',scope,{path:item.path,directory:!!item.directory,netdisk_transfer:scope.service==='netdisk'||dest.service==='netdisk'});await fmCall('copy',scope,{path:item.path,target,version:st.version,directory:!!item.directory,confirm:true,destination:dest,allow_native_delete:st.webdav_native_delete_candidate===true});done++;}catch(e){errors.push(item.name+'：'+e.message);}}if(JSON.stringify(fmState.scope)===JSON.stringify(dest)&&fmState.folder===base)await fmLoad(base);notice('远程上传已受理或完成 '+done+'/'+items.length+(errors.length?'；'+errors.join('；'):''),!!errors.length);});}renderStatus();selectSource().catch(fail);}
function fmUploadDialog(initial=[],dropped=[]){if(fmState.searchResults!==null)return;
  if(!fmState.ready||fmState.busy)return;
  const target={scope:{...fmState.scope},folder:fmState.folder};
  const d=el('dialog',undefined,'fmTransferDialog fmUploadDialog'),head=el('div',undefined,'fmTransferHead'),body=el('div',undefined,'fmTransferBody'),foot=el('div',undefined,'fmTransferFoot'),zone=el('div',undefined,'fmUploadZone'),list=el('div',undefined,'fmTransferList'),hint=el('p','','muted');
  d.setAttribute('aria-label','上传文件和文件夹');head.append(el('h2','上传文件和文件夹'),button('×',()=>d.close(),'secondary'));const file=el('input'),folder=el('input');file.type=folder.type='file';file.multiple=folder.multiple=true;folder.setAttribute('webkitdirectory','');file.hidden=folder.hidden=true;
  const entries=new Map(),dirs=new Set();let scanning=false;const choose=button('选择本地文件',()=>file.click(),'secondary'),chooseFolder=button('浏览本地文件夹',()=>folder.click(),'secondary'),clear=button('清空',()=>{entries.clear();dirs.clear();draw();},'secondary'),ok=button('开始上传',submit,'primary');
  zone.append(el('div','⇧','fmUploadGlyph'),el('strong','拖拽文件或文件夹到这里'),el('small','也可以选择本机文件，保留文件夹结构。','muted'),choose,chooseFolder,button('从远程存储上传',()=>{if(scanning)return;if(!root.isConnected||fmState.busy)return;d.close();fmRemoteUpload(target);}));const grip=el('div',undefined,'fmUploadZoneGrip');grip.title='拖动调整上传区域高度';grip.setAttribute('role','separator');grip.setAttribute('aria-label',grip.title);grip.setAttribute('aria-orientation','horizontal');grip.tabIndex=0;let resize=null;const resizeZone=h=>{const height=Math.round(Math.max(116,Math.min(h,Math.max(116,innerHeight*.65))));zone.style.minHeight=height+'px';grip.setAttribute('aria-valuenow',String(height));};grip.addEventListener('pointerdown',e=>{if(e.button!==0||e.isPrimary===false)return;e.preventDefault();resize={id:e.pointerId,y:e.clientY,h:zone.getBoundingClientRect().height};grip.setPointerCapture(e.pointerId);});grip.addEventListener('pointermove',e=>{if(resize?.id===e.pointerId)resizeZone(resize.h+e.clientY-resize.y);});for(const event of ['pointerup','pointercancel','lostpointercapture'])grip.addEventListener(event,()=>resize=null);grip.addEventListener('keydown',e=>{if(!['ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();resizeZone(zone.getBoundingClientRect().height+(e.key==='ArrowDown'?20:-20));});body.append(el('p','目标：'+fmScopeLabel(fmState.scope)+' / '+fmState.folder,'fmUploadTarget'),zone,grip,file,folder,hint,list);foot.append(clear,ok);d.append(head,body,foot);
  function valid(p){if(!p||p.split('/').some(x=>!x||x==='.'||x==='..'||/[\\\x00-\x1f]/.test(x)))throw new Error('文件路径无效');return p;}
  function add(f,p){p=valid(p);if(entries.has(p))throw new Error('列表内存在同名路径：'+p);entries.set(p,f);const parts=p.split('/');parts.pop();while(parts.length){dirs.add(parts.join('/'));parts.pop();}}
  function draw(){list.replaceChildren();let bytes=0;for(const [p,f] of entries){bytes+=f.size;const row=el('div',undefined,'fmTransferEntry');row.append(el('span',p),el('small',fmFormatSize(f.size),'muted'));list.append(row);}for(const p of dirs)if(![...entries.keys()].some(x=>x.startsWith(p+'/')))list.append(el('div',p+' /','fmTransferEntry'));if(!list.children.length)list.append(el('p','尚未选择文件','muted'));hint.textContent=`${entries.size} 个文件 · ${dirs.size} 个目录 · ${fmFormatSize(bytes)}`;ok.disabled=scanning||(!entries.size&&!dirs.size);choose.disabled=chooseFolder.disabled=clear.disabled=scanning;}
  async function collect(fn){if(scanning)return;scanning=true;const before=new Map(entries),beforeDirs=new Set(dirs);draw();try{await fn();}catch(e){entries.clear();dirs.clear();for(const [p,f] of before)entries.set(p,f);for(const p of beforeDirs)dirs.add(p);notice(e.message,true);}finally{scanning=false;draw();}}
  async function walk(entry,prefix=''){const p=valid(prefix+entry.name);if(entry.isFile){const f=await new Promise((resolve,reject)=>entry.file(resolve,reject));add(f,p);}else if(entry.isDirectory){dirs.add(p);const reader=entry.createReader();while(true){const batch=await new Promise((resolve,reject)=>reader.readEntries(resolve,reject));if(!batch.length)break;for(const child of batch)await walk(child,p+'/');}}}
  function picked(input){collect(async()=>{for(const f of input.files)add(f,f.webkitRelativePath||f.name);input.value='';});}
  file.onchange=()=>picked(file);folder.onchange=()=>picked(folder);zone.ondragover=e=>{e.preventDefault();e.stopPropagation();zone.classList.add('fmDropActive');};zone.ondragleave=()=>zone.classList.remove('fmDropActive');zone.ondrop=e=>{e.preventDefault();e.stopPropagation();zone.classList.remove('fmDropActive');const items=[...e.dataTransfer.items].filter(i=>i.kind==='file').map(i=>({entry:i.webkitGetAsEntry?.(),file:i.getAsFile()})),fallback=[...e.dataTransfer.files];collect(async()=>{if(items.length){for(const x of items){if(x.entry)await walk(x.entry);else if(x.file)add(x.file,x.file.name);}}else for(const f of fallback)add(f,f.name);});};
  async function submit(){if(scanning||ok.disabled)return;if(!root.isConnected||fmState.busy||!fmState.ready){notice('原文件窗口不可用，请重新打开上传窗口',true);return;}const files=[...entries],folders=[...dirs];d.close();await fmUpload(files,folders,target);}
  d.addEventListener('close',()=>d.remove(),{once:true});document.body.append(d);d.showModal();if(activeView==='filesView')fmRegisterDockDialog(d,'上传文件和文件夹','fmUploadDialog');draw();if(dropped.length)collect(async()=>{for(const x of dropped){if(x.entry)await walk(x.entry);else if(x.file)add(x.file,x.file.name);}});else if(initial.length)collect(async()=>{for(const f of initial)add(f,f.webkitRelativePath||f.name);});
}
async function fmUpload(files,dirs=[],target=null){if((!files.length&&!dirs.length)||!root.isConnected||!fmState.ready||fmState.busy||(!target&&fmState.searchResults!==null))return;const scope=target?.scope||{...fmState.scope},base=target?.folder??fmState.folder,join=p=>(base?base+'/':'')+p;
 await fmWorking(async()=>{let ok=0,errors=[];const failed=[];for(const p of dirs.sort((a,b)=>a.split('/').length-b.split('/').length)){if(failed.some(x=>p.startsWith(x+'/')))continue;try{if(scope.service==='github'&&(files.some(([f])=>f.startsWith(p+'/'))||dirs.some(x=>x.startsWith(p+'/'))))continue;await fmCall('ensure_dir',scope,{path:join(p),confirm:true});}catch(e){failed.push(p);errors.push(p+'：'+e.message);}}
 for(const [p,f] of files){if(failed.some(x=>p.startsWith(x+'/')))continue;try{fmMessage(`正在上传 ${ok+1}/${files.length}：${p}`);await fmChunkUpload(scope,join(p),f,(done,total)=>fmMessage('接收 '+p+' · '+fmFormatSize(done)+' / '+fmFormatSize(total)));ok++;}catch(e){errors.push(p+'：'+e.message);}}if(fmSameScope(scope,fmState.scope)&&base===fmState.folder)await fmLoad(base);notice(`已接收并加入传输中心 ${ok}/${files.length} 个文件`+(errors.length?'；'+errors.join('；'):''),!!errors.length);});}
// Destination browsing is independent of the source workspace and never mutates its selection.

function fmNativeDirectoryMove(action,item,source,dest){return action==='move'&&source.service==='server'&&dest.service==='server'&&source.profile_id===dest.profile_id;}
function fmMoveStat(action,item,source,dest){const native=fmNativeDirectoryMove(action,item,source,dest);return fmCall('stat',source,{path:item.path,directory:!!item.directory,native_move:native,stream_tree:!native&&source.service==='server'&&dest.service==='server',move_check:action==='move',manual_dav:action==='move'&&source.service==='webdav',cross_move:action==='move'&&source.service==='webdav'&&!fmSameScope(source,dest)});}
function fmMoveDescription(action,item,source,dest){if(action==='move'&&source.service==='webdav'&&fmSameScope(source,dest))return '\n在当前存储直接移动，不重新上传。';if(fmNativeDirectoryMove(action,item,source,dest))return '\n服务器直接移动，不重新上传。';if(action==='move'&&source.service==='server'&&(item.directory||dest.service==='server'))return '\n跨存储移动：复制校验后保留源端恢复备份。';return item.directory?'\n整个目录递归传输。':'';}
function fmMoveMessage(result,label){return result?.recovery_path?label+'；源端恢复备份：/'+result.recovery_path+'（核对后可自行清理）':label;}

function fmScopeLabel(scope){const c=(fmState.connections?.[scope.service]||[]).find(x=>x.id===scope.profile_id);return (scope.service==='github'?'GitHub':scope.service==='server'?(c?.category==='webdav'?'WebDAV':'服务器'):scope.service==='local'?'本地':scope.service==='netdisk'?'网盘':'WebDAV')+' · '+(c?.label||scope.profile_id)+(scope.service==='github'?' · '+scope.owner+'/'+scope.repo+' @ '+scope.branch:'');}

function fmCopySelection(){if(!fmState.ready||fmState.busy)return;const items=fmChosen();if(items.length)fmClipboardSet(fmState.scope,items);fmButtons();}
 function fmClipboardShortcut(e){
  if(e.defaultPrevented||e.isComposing||!(e.ctrlKey||e.metaKey)||e.altKey||e.shiftKey||fmState.busy||!fmState.ready||document.querySelector('dialog[open]'))return;
  const target=e.target,key=e.key.toLowerCase();
  if(target.isContentEditable||target.closest?.('textarea,select,input:not([type=checkbox]):not([type=radio]),[role=textbox],.xterm,.CodeMirror,.monaco-editor'))return;
  if(key==='c'&&!$('fmCopy').disabled){
   if(window.getSelection()?.toString())return;
   e.preventDefault();if(!e.repeat)fmCopySelection();
  }else if(key==='v'&&!$('fmPaste').disabled){
   e.preventDefault();if(!e.repeat)void fmPasteSelection();
  }
 }
 // For online terminal, only the file pane owns these shortcuts. The actual
 // terminal retains Ctrl+C (interrupt), native paste and its own clipboard.
 if(ssh){
  root.addEventListener('click',e=>{if(!e.target.closest('button,input,textarea,select,[contenteditable]')&&!root.contains(document.activeElement))root.focus({preventScroll:true});});
  root.addEventListener('keydown',fmClipboardShortcut);
 }
 $('fmCopy').title='复制 (Ctrl+C)';$('fmCopy').setAttribute('aria-keyshortcuts','Control+C Meta+C');
 $('fmPaste').title='粘贴 (Ctrl+V)';$('fmPaste').setAttribute('aria-keyshortcuts','Control+V Meta+V');
async function fmPasteSelection(folder=fmState.folder){
  if(!fmClipboard||fmState.busy||!fmState.ready||folder===fmState.folder&&(fmAtSmbRoot()||fmState.searchResults!==null))return;
  const clip={scope:{...fmClipboard.scope},items:fmClipboard.items.map(x=>({...x}))},dest={...fmState.scope};
  await fmWorking(async()=>{const r=await fmRunTransfer('copy',clip.scope,clip.items,dest,folder,{paste:true,duplicate:true,progress:fmMessage,sourceLabel:fmScopeLabel(clip.scope),destLabel:fmScopeLabel(dest)});
   if(!r.cancelled){await fmFinishQueuedCopy(r,dest,folder);}
  });
 }
async function fmMoveItems(items,folder){if(!items.length||fmState.busy||!fmState.ready)return;const scope={...fmState.scope};await fmWorking(async()=>{const r=await fmRunTransfer('move',scope,items,scope,folder,{progress:fmMessage,sourceLabel:fmScopeLabel(scope),destLabel:fmScopeLabel(scope)});if(!r.cancelled){await fmLoad(fmState.folder);notice(fmTransferReport(r),!!r.errors.length);}});}
async function fmLocalMove(){const items=fmTopItems(fmChosen());if(!items.length||fmState.busy||!fmState.ready)return;const scope={...fmState.scope};await fmWorking(async()=>{const destination=await fmLocalMovePicker(fmState.connections,scope,fmState.folder,items);if(destination===null)return;const r=await fmRunTransfer('move',scope,items,destination.scope,destination.folder,{progress:fmMessage,sourceLabel:fmScopeLabel(scope),destLabel:destination.label});if(!r.cancelled){await fmLoad(fmState.folder);for(const w of fmWindows.values())if(w.controller.state.ready&&!w.controller.state.busy&&fmSameScope(w.controller.state.scope,destination.scope))w.controller.reload?.().catch(fail);notice(fmTransferReport(r),!!r.errors.length);}});}
async function fmTransfer(action){const item=fmChosen()[0];if(!item||fmState.busy||action!=='rename')return;const source={...fmState.scope};await fmWorking(async()=>{const name=await uiPrompt('新名称（同目录）',item.name,{title:'重命名',confirmText:'继续',tone:'info'});if(name===null)return;const valid=fmNamePath(name).split('/').pop(),target=fmJoin(fmParent(item.path),valid);if(target===item.path)return;if(source.service==='netdisk'){if(!await uiConfirm(item.path+' → '+target+'\n同名目标不会覆盖。',{title:'确认网盘重命名',confirmText:'重命名',tone:'warning'}))return;await fmCall('rename',source,{path:item.path,item_id:item.id,target,confirm:true});await fmLoad(fmState.folder);notice('网盘已提交重命名');return;}if(source.service==='local'){if(!await uiConfirm(item.path+' → '+target,{title:'确认重命名',confirmText:'重命名'}))return;await fmCall('workspace_rename_batch',source,{items:[{path:item.path,target}],confirm:true});await fmLoad(fmState.folder);return;}const stat=await fmMoveStat('move',item,source,source);if(!await uiConfirm(fmScopeLabel(source)+' / '+item.path+'\n→ '+target+'\n同名目标不会覆盖。'+fmMoveDescription('move',item,source,source),{title:'确认重命名',confirmText:'重命名',tone:'warning'}))return;const result=await fmCall('move',source,{path:item.path,target,version:stat.version,directory:!!item.directory,confirm:true});await fmLoad(fmState.folder);notice(fmMoveMessage(result,'操作成功'));});}
async function fmDelete(){
 const selected=fmChosen();if(!selected.length||fmState.busy||!fmState.ready)return;if(selected.some(e=>e.share_root)){notice('共享入口不可删除，请进入具体共享目录操作',true);return;}
 const scope={...fmState.scope},items=fmDeleteTargets(selected),canRecycle=fmSupportsRecycle(scope);
 const terminalRmrf=scope.service==='server'&&ssh?.rmrfProfile===scope.profile_id&&typeof ssh.rmrfPlan==='function'&&typeof ssh.rmrfDelete==='function';
 const savedRmrf=scope.service==='server'&&fmState.connections?.server?.some(c=>c.id===scope.profile_id&&c.protocol==='sftp');
 const canRmrf=terminalRmrf||savedRmrf;
 const rmrfPlan=values=>terminalRmrf?ssh.rmrfPlan(scope,values):fmCall('workspace_rmrf_plan',scope,{items:values});
 const rmrfDelete=token=>terminalRmrf?ssh.rmrfDelete(scope,token):fmCall('workspace_rmrf_delete',scope,{token,confirm:true,permanent_confirm:true});
 const values=items.map(e=>({path:e.path,directory:!!e.directory,...(scope.service==='netdisk'?{item_id:e.id}:{})})),paths=items.map(e=>e.path+(e.directory?'/':'')).join('\n');
 async function prepare(destroy){
  if(destroy==='rmrf'){
   if(!canRmrf)throw Error('当前存储不支持 SSH 命令式删除');
   const plan=await rmrfPlan(values);
   return {plan,hint:'核验 '+plan.count+' 个目标。通过当前 SSH 主机执行 rm -rf，跳过回收站、无法恢复；目录包括其隐藏子项，不跨子挂载点。\n'+plan.items.map(e=>e.path+(e.directory?'/':'')).join('\n')};
  }
  if(canRecycle&&(!destroy||scope.service!=='webdav')){
   const plan=await fmCall('workspace_delete_plan',scope,{items:values,permanent:destroy});
   const amount=plan.bytes_known===false?'':(' · '+fmFormatSize(plan.bytes));
   const hint=plan.native_recursive&&plan.contains_directories?'已选 '+plan.count+' 项；文件夹按网盘原生操作处理其当前全部内容，不逐个统计数量和容量。':'已选 '+plan.count+' 项'+amount;
   return {plan,hint:hint+(scope.service==='webdav'?' · 需要服务器支持移动，失败不会改为彻底删除。':scope.service==='netdisk'&&destroy?' · 跳过 IP Sync 回收站，最终恢复规则由网盘决定。':'')};
  }
  const stats=[];for(const [i,e] of items.entries()){fmMessage('正在检查 '+(i+1)+'/'+items.length+' · '+e.name+'…');stats.push(await fmCall('stat',scope,{path:e.path,directory:!!e.directory,native_move:scope.service==='server'&&!e.directory,stream_tree:scope.service==='server'&&!!e.directory,manual_dav:scope.service==='webdav',delete_check:scope.service==='webdav',fast_delete_check:scope.service==='webdav'&&!e.directory}));}
  const folders=items.filter(e=>e.directory).length,files=items.length-folders,compat=stats.some(x=>x.webdav_compat_delete===true),fastCompat=stats.some(x=>x.webdav_fast_compat_delete===true),nativeFallback=stats.some(x=>x.webdav_native_delete_candidate===true);
  const selection=[files?files+' 个文件':'',folders?folders+' 个文件夹':''].filter(Boolean).join('、');
  const warning=(scope.service==='webdav'?'\n删除前仅核对文件属性，请避免同时修改。':'')+(fastCompat?'\n部分文件仅核对文件属性，无法确认内容是否被替换。':'')+(nativeFallback?'\n服务端异常时可能使用同一账户的网页删除接口。':'');
  return {stats,hint:'彻底删除 '+selection+'？'+(folders?'包括文件夹内所有子项。':'')+'此操作不可撤销。'+warning};
 }
 async function choose(){
  if(!canRecycle){
   const result=await prepare(true);
   return await uiConfirm('当前存储不支持回收站。\n'+paths+'\n'+result.hint,{title:'确认彻底删除',confirmText:'彻底删除',tone:'danger'})?{...result,destroy:true}:null;
  }
  const {d,body,footer}=editorModal('删除','已选 '+items.length+' 项',false,'fmDeleteDialog');
  const hint=el('small','','muted fmDeleteHint'),ok=button('移入回收站',()=>{if(ok.disabled)return;if(ready){answer=ready;d.close();}else if(deferred)select(chosenMode,false);},'primary');
  const defaultMode=canRmrf?'rmrf':false;let revision=0,ready=null,answer=null,chosenMode=defaultMode,deferred=false;
  async function select(destroy,defer=canRmrf&&destroy!=='rmrf'){
   const current=++revision;chosenMode=destroy;deferred=false;ready=null;ok.disabled=true;ok.textContent=destroy==='rmrf'?'rm -rf 删除':destroy?(scope.service==='netdisk'?'直接删除':'彻底删除'):'移入回收站';ok.className=destroy?'danger':'primary';
   hint.classList.remove('errorText');
   // In an SSH file pane, waiting for the default recursive plan would hold
   // the storage lock before a user could choose the fast command mode.
   if(defer){deferred=true;hint.textContent='点击“检查所选项目”后核对数量及容量，再确认'+(destroy?'彻底删除。':'移入回收站。');hint.setAttribute('data-state','ready');ok.textContent='检查所选项目';ok.disabled=false;return;}
   hint.textContent='正在检查所选项目…';hint.setAttribute('data-state','pending');
   try{
    const result=await prepare(destroy);
    if(!d.open||current!==revision)return;
    ready={...result,destroy};hint.textContent=result.hint;hint.setAttribute('data-state',destroy?'danger':'ready');ok.disabled=false;
   }catch(e){if(d.open&&current===revision){hint.setAttribute('data-state','error');hint.classList.add('errorText');hint.textContent=e.message;}}
  }
  const selection=el('section',undefined,'fmDeleteSelection'),choices=el('div',undefined,'fmDeleteChoices');selection.append(el('strong','所选项目 · '+items.length+' 项'),el('div',paths,'fmDeletePaths'));body.append(selection,el('p','删除方式','fmDeleteSectionLabel'),choices);choices.setAttribute('role','radiogroup');choices.setAttribute('aria-label','删除方式');
  const modes=[[false,'移入回收站','可从回收站恢复到原位置'],[true,scope.service==='netdisk'?'直接删除':'彻底删除',scope.service==='netdisk'?'跳过 IP Sync 回收站，网盘服务商决定能否恢复':'跳过回收站，无法恢复']];
  if(canRmrf)modes.push(['rmrf','rm -rf 删除（SSH 命令）','远程命令递归删除，不进入回收站，无法恢复']);
  for(const [destroy,title,description] of modes){
   const label=el('label',undefined,'fmDeleteChoice'),radio=el('input'),info=el('span');label.setAttribute('data-delete-mode',destroy?'permanent':'recycle');if(destroy==='rmrf'){label.dataset.rmrf='true';label.style.gridColumn='1/-1';}
   radio.type='radio';radio.name='fmDeleteMode';radio.checked=destroy===defaultMode;radio.onchange=()=>{if(radio.checked)select(destroy);};
   info.append(el('strong',title),el('small',description,'muted'));label.append(radio,info);choices.append(label);
  }
  hint.setAttribute('aria-live','polite');body.append(hint);footer.append(ok);
  return new Promise(resolve=>{d.addEventListener('close',()=>resolve(answer),{once:true});select(defaultMode);});
 }
 await fmWorking(async()=>{
  const choice=await choose();if(!choice)return;
  const {destroy,plan,stats}=choice;
  if(destroy==='rmrf'){
   if(!canRmrf||!plan)return;
   const targets=plan.items.map(e=>e.path+(e.directory?'/':'')).join('\n');
   if(!await uiConfirm('在当前 SSH 主机执行 rm -rf，永久删除以下目标？\n'+targets+'\n目录包含其隐藏子项；不跨子挂载点；删除无法恢复。',{title:'确认 rm -rf 删除',confirmText:'执行 rm -rf',tone:'danger',fileOperation:true}))return;
   fmMessage('正在远程执行 rm -rf，请勿重复删除…');
   try{const result=await rmrfDelete(plan.token);await fmLoad(fmState.folder);notice('命令式删除成功 '+result.count+' 项');}
   catch(e){try{await fmLoad(fmState.folder);}catch(_){}throw e;}
   return;
  }
  if(plan){
   const label=destroy?(scope.service==='netdisk'?'直接删除':'彻底删除'):'移入回收站';
   if(plan.large&&!await uiConfirm((plan.native_recursive&&plan.contains_directories?'网盘将按原生操作处理所选文件夹的当前全部内容，不逐个统计数量和容量。\n再次确认':'本次超过批量保护阈值，再次确认')+label+' '+plan.count+' 项？',{title:'批量删除保护',confirmText:label,tone:'danger'}))return;
   try{await fmCall(destroy?'workspace_delete_permanent':'workspace_recycle',scope,{items:values,token:plan.token,confirm:true,large_confirm:plan.large,...(plan.native_recursive&&plan.contains_directories?{native_recursive_confirm:true}:{}),...(destroy?{permanent_confirm:true}:{})});}
   catch(e){try{await fmLoad(fmState.folder);}catch(_){}throw e;}
   await fmLoad(fmState.folder);notice('已'+label);return;
  }
  let ok=0,errors=[];for(let i=0;i<items.length;i++){
   const e=items[i],payload={path:e.path,directory:!!e.directory,version:stats[i].version,confirm:true,allow_unlocked_delete:false,allow_compat_delete:stats[i].webdav_compat_delete===true,allow_fast_compat_delete:stats[i].webdav_fast_compat_delete===true,allow_native_delete:stats[i].webdav_native_delete_candidate===true};
   try{
    fmMessage('正在删除 '+(i+1)+'/'+items.length+' · '+e.name+'…');
    try{await fmCall('delete',scope,payload);}
    catch(err){
     if(scope.service!=='webdav'||e.directory||!String(err.message).includes('空文件存在单独写锁，请确认解除该文件写锁后删除'))throw err;
     const locked=await fmCall('stat',scope,{path:e.path,directory:false,manual_dav:true,delete_check:true,unlock_delete_check:true});
     if(locked.version!==payload.version||!locked.unlock_version)throw Error('文件或写锁已变化，请刷新后重新确认');
     if(!await uiConfirm('以下空文件存在单独写锁，可能是此前新建留下的临时锁占位。\n'+e.path+'\n确认没有其他客户端正在编辑这个文件后，解除该文件的写锁并彻底删除？不会解除其他文件或目录的锁。',{title:'确认解锁并删除',confirmText:'解锁并删除',tone:'danger',fileOperation:true}))throw err;
     await fmCall('delete',scope,{...payload,allow_unlock_delete:true,unlock_version:locked.unlock_version});
    }
    ok++;
   }catch(err){errors.push(e.name+'：'+err.message);}
  }
  fmMessage('正在刷新文件列表…');await fmLoad(fmState.folder);notice('删除成功 '+ok+'/'+items.length+(errors.length?'；'+errors.join('；'):''),!!errors.length);
 });fmRenderRows();
}
on('fmReload',fmReload);on('fmBack',()=>fmNavigate(fmState.history[fmState.index-1],'back'));on('fmForward',()=>fmNavigate(fmState.history[fmState.index+1],'forward'));on('fmUp',()=>fmNavigate(''));on('fmNewFile',()=>fmNew('create'));on('fmNewFolder',()=>fmNew('mkdir'));on('fmUpload',()=>fmUploadDialog());on('fmDownload',()=>fmChosen().length>1?fmBatchDownload():fmDownload(fmChosen()[0]));on('fmShare',()=>fmShareFile(fmChosen()[0],{...fmState.scope}));on('fmEdit',()=>fmOpenEditor(fmChosen()[0]));on('fmRename',()=>fmTransfer('rename'));on('fmCopy',fmCopySelection);on('fmPaste',()=>fmPasteSelection());on('fmMove',fmLocalMove);on('fmDelete',()=>fmDelete());
$('fmUploadInput').addEventListener('change',async e=>{const files=[...e.target.files];e.target.value='';try{fmUploadDialog(files);}catch(err){fail(err);}});$('fmSearch').addEventListener('input',()=>{fmState.readNotice='';if(fmState.searchResults!==null){fmState.searchResults=null;fmState.searchWarning='';}fmState.selected.clear();fmRenderRows();});$('fmSearchScope').addEventListener('change',()=>{fmState.readNotice='';fmState.searchResults=null;fmState.searchWarning='';fmState.selected.clear();fmRenderRows();});$('fmSearch').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();fmRunSearch().catch(fail);}});on('fmSearchRun',fmRunSearch);on('fmSearchClear',()=>{if(fmState.busy){fmCancelRead();return;}if(fmCancelBackground()){fmRenderRows();return;}fmClearSearch();fmRenderRows();});$('fmSelectAll').addEventListener('change',e=>{fmState.selected=new Set(e.target.checked?fmVisible().map(x=>x.path):[]);fmRenderRows();});root.querySelectorAll('[data-fm-sort]').forEach(b=>b.addEventListener('click',()=>{if(fmState.sort===b.dataset.fmSort)fmState.asc=!fmState.asc;else{fmState.sort=b.dataset.fmSort;fmState.asc=true;}uiRemember(fmLayoutKey+'.sort',{sort:fmState.sort,asc:fmState.asc});fmRenderRows();}));$('fmRepo').addEventListener('change',async()=>{await fmWorking(()=>fmLoadBranches($('fmRepo').value));fmRenderRows();});$('fmBranch').addEventListener('change',async()=>{await fmWorking(async()=>{fmState.scope.branch=$('fmBranch').value;fmReset();await fmLoad('');fmRememberStorage();});fmRenderRows();});
root.addEventListener('dragover',e=>{if(e.dataTransfer?.types.includes('Files'))e.preventDefault();});root.addEventListener('drop',e=>{if(e.dataTransfer?.files.length){e.preventDefault();if(fmState.searchResults!==null)return;fmUploadDialog([...e.dataTransfer.files],[...e.dataTransfer.items].filter(i=>i.kind==='file').map(i=>({entry:i.webkitGetAsEntry?.(),file:i.getAsFile()})));}});

async function fmOfficePreview(item,scope){const tab=fmDocumentTab(item,scope,'office-preview');if(!tab)return;const body=el('div',undefined,'fileTabOfficePreview'),footer=el('footer',undefined,'fileTabOfficeFooter');tab.panel.append(body,footer);const msg=el('p','正在读取…','muted'),content=el('div');body.append(msg,content);async function read(sheet=0){try{const r=await fmCall('office_preview',scope,{path:item.path,sheet,...(scope.service==='netdisk'?{item_id:item.id}:{})});if(!tab.alive())return;content.replaceChildren();msg.textContent='只读摘要，不保留完整 Office 排版。配置 ONLYOFFICE 后可使用完整编辑功能。';if(r.kind==='text'){const pre=el('pre',r.text||'没有可提取文本');pre.style.whiteSpace='pre-wrap';content.append(pre);}else{const sel=el('select');for(const [i,n] of r.sheets.entries()){const o=el('option',n);o.value=i;sel.append(o);}sel.value=sheet;sel.onchange=()=>read(Number(sel.value));const table=el('table',undefined,'qualityDetailTable'),head=el('thead'),hr=el('tr'),tb=el('tbody');for(const [i] of (r.rows[0]||[]).entries())hr.append(el('th',String(i+1)));head.append(hr);for(const row of r.rows||[]){const tr=el('tr');for(const value of row)tr.append(el('td',String(value??'')));tb.append(tr);}table.append(head,tb);content.append(sel,table);msg.textContent+=' 最多显示前100行、40列。';}}catch(e){msg.textContent=e.message+'；可下载原文件。';}}footer.append(button('下载原文件',()=>fmDownload(item,scope)));read();}
async function fmOpenWith(item){
 if(!item||item.directory)return;
 const scope={...fmState.scope},candidates=fmVisible(),s=await editorsCall('settings').catch(()=>({office_enabled:false,monaco_ready:false}));if(!root.isConnected)return;
 const {d,body,footer}=editorModal('打开方式',item.name,false,'fmOpenWithDialog fmOpenWithV2');
 const hero=el('div',undefined,'fmOpenWithHero'),identity=el('div'),ext=item.name.includes('.')?item.name.split('.').at(-1).toUpperCase():'文件',icon=el('span',undefined,'fmOpenWithFileIcon');
 icon.append(fileIcon(false));const name=el('strong',item.name),detail=el('small',ext+(Number.isFinite(item.size)?' · '+fmFormatSize(item.size):''),'muted');name.title=item.path;identity.append(name,detail);hero.append(icon,identity);body.append(hero,el('div','选择打开方式','fmOpenWithSectionTitle'));
 const choices=el('div',undefined,'fmOpenWithChoices');choices.setAttribute('role','radiogroup');choices.setAttribute('aria-label','打开方式');body.append(choices);
 let selected=null;const open=button('打开',async()=>{if(!selected?.enabled)return;d.close();await selected.run();},'primary');open.disabled=true;
 function card(title,description,mark,enabled,run,recommended=false){const b=button('',()=>choose(choice),'fmOpenWithChoice'),text=el('span',undefined,'fmOpenWithChoiceText'),line=el('span',undefined,'fmOpenWithChoiceTitle'),markNode=el('span',mark,'fmOpenWithChoiceIcon'),radio=el('span',undefined,'fmOpenWithRadio'),choice={b,enabled,run};b.disabled=!enabled;b.setAttribute('role','radio');b.setAttribute('aria-checked','false');line.append(el('strong',title));if(recommended&&enabled)line.append(el('small','推荐','fmOpenWithBadge'));if(!enabled)line.append(el('small','未启用','fmOpenWithDisabled'));text.append(line,el('small',description,'muted'));b.append(markNode,text,radio);choices.append(b);b.ondblclick=()=>{if(enabled){choose(choice);open.click();}};if(enabled&&(!selected||recommended))choose(choice);}
 function choose(choice){if(!choice.enabled)return;selected=choice;for(const b of choices.querySelectorAll('button')){b.setAttribute('aria-checked',String(b===choice.b));b.classList.toggle('active',b===choice.b);}open.disabled=false;}
 const image=fmImageSupported(item.name),media=fmMediaKind(item.name),csv=/\.csv$/i.test(item.name),office=extOffice(item.name),native=nativeWpsAvailable();
 if(image)card('图片查看器','原图预览、缩放和切换','图',true,()=>fmImagePreview(item,scope,candidates),true);
 if(media&&scope.service!=='local')card('影音播放器','原画优先，支持播放控制','▶',true,()=>fmMediaPreview(item,scope,candidates),true);
 if(!image&&extPreview(item.name))card('文件预览','本地 PDF.js · 应用内预览','PDF',true,()=>fmLaunch(item,scope,'preview'),!native&&!s.office_enabled);
 if(csv||/\.xlsx$/i.test(item.name))card('内置表格编辑器','单元格编辑、分页及批量粘贴','表',true,()=>fmTableEditor(item,scope),csv||(!native&&!s.office_enabled));
 if(extText(item.name)&&!csv){card('普通文本编辑器','CodeMirror · 应用内编辑','TXT',true,()=>fmLaunch(item,scope,'text'),extPlain(item.name));card('代码编辑器','内置语法高亮、行号、查找和格式化','</>',true,()=>fmLaunch(item,scope,'code'),!extPlain(item.name));if(s.monaco_ready&&/\.[a-z0-9]+$/i.test(item.name))card('Monaco 专业编辑器','可选高级编辑器，加载失败自动回退','M',true,()=>fmLaunch(item,scope,'monaco'));}
 if(office||csv){if(extOfficeBasic(item.name))card('基础只读预览','提取文档文字或表格数据','阅',true,()=>fmOfficePreview(item,scope),!native&&!s.office_enabled&&!/\.xlsx$/i.test(item.name));if(native)card('本地 WPS Office','Windows 桌面版 · 保存后自动回传','W',true,()=>fmLaunch(item,scope,'wps'),office&&!csv);else card('ONLYOFFICE Docs',s.office_enabled?(extOfficeEditable(item.name)?(/\.(pdf|csv)$/i.test(item.name)?'ONLYOFFICE 编辑 · 仅同格式安全回传':'完整 Office 编辑和保存'):'只读查看，保留原始格式'):'请在高级设置中配置文档服务','O',s.office_enabled,()=>fmLaunch(item,scope,'office'),office&&s.office_enabled&&!csv);}
 card('下载原文件','保存原始格式到本地','↓',true,()=>fmDownload(item,scope));
 footer.append(button('取消',()=>d.close()),open);
}
on('fmOpenWith',()=>fmOpenWith(fmChosen()[0]));on('fmQueueAudio',fmAddSelectedAudio);


  function editAddress(){if(!fmState.scope||fmState.busy)return;const input=$('fmAddressInput');if(!input.hidden){input.focus();return;}input.value=fmCopyablePath();$('fmBreadcrumb').hidden=true;input.hidden=false;input.parentElement.classList.add('fmAddressEditing');input.focus();input.select();}
  function finishAddress(){const input=$('fmAddressInput');input.hidden=true;input.parentElement.classList.remove('fmAddressEditing');$('fmBreadcrumb').hidden=false;input.value=fmCopyablePath();}
  on('fmEditPath',editAddress);$('fmAddressInput').parentElement.addEventListener('click',e=>{if(!e.target.closest('button,input'))editAddress();});$('fmAddressInput').addEventListener('blur',finishAddress);$('fmAddressInput').addEventListener('keydown',async e=>{if(e.key==='Escape'){finishAddress();return;}if(e.key!=='Enter')return;e.preventDefault();const raw=e.target.value.trim();finishAddress();try{const s=fmState;if(!s.scope||s.busy)return;const c=(s.connections?.[s.scope.service]||[]).find(x=>x.id===s.scope.profile_id),base=s.scope.service==='server'?(c?.root||'/').replace(/\/+$/,''):'';let path=raw;if(raw.startsWith('/')){if(base&&raw!==base&&!raw.startsWith(base+'/'))throw Error('路径超出已配置的根目录');path=raw.slice(base.length);}path=path.replace(/^\/+|\/+$/g,'');if(path.split('/').some(x=>x==='..'||x==='.')||/[\\\x00-\x1f]/.test(path))throw Error('路径无效');const parent=path.split('/').slice(0,-1).join('/');if(path){const listing=await fmCall('list',s.scope,{path:parent});const item=(listing.entries||[]).find(x=>x.path===path);if(item&&!item.directory){await fmNavigate(parent);if(s.ready)await fmOpenEditor(item);return;}}await fmNavigate(path);}catch(err){fail(err);}});
  on('fmCopyPath',()=>{if(fmState.scope)return copy(fmCopyablePath());});if(ssh){const address=$('fmAddressInput').parentElement;const history=button('历史 ▾',showSshHistory,'secondary sshHistoryToggle');address.insertBefore(history,$('fmCopyPath'));const nav=$('fmBack').parentElement;for(const [id,label,icon,run] of [['fmBack','上传','upload',()=>fmUploadDialog()],['fmForward','下载','download',()=>{const item=fmChosen()[0];if(item)return fmDownload(item);notice('请先选择文件或目录');}]]){const old=$(id);old.hidden=true;const b=fmNavIcon(button('',run,'secondary'),icon,label);b.classList.add('sshTransferIcon');nav.insertBefore(b,old);}}fmBindMoveTarget(root.querySelector('.fmTableWrap'),()=>fmState.searchResults===null?fmState.folder:null,{crossOnly:true});if(!ssh&&root.closest('.fmWindow'))fmBindMoveTarget(root.closest('.fmWindow'),()=>fmState.searchResults===null?fmState.folder:null,{crossOnly:true});fmBindContextGestures(root.querySelector('.fmTableWrap'),path=>(fmState.searchResults??fmState.entries).find(item=>item.path===path),sshMenu,()=>fmState.ready&&!fmState.busy);fmRenderRows();return {state:fmState,clipboardShortcut:fmClipboardShortcut,dispose:()=>{fmCancelBackground();fmBrowseCache.clear();},open:openStorageManager,openNetdisk:fmOpenNetdisk,reload:fmReload,fitConnectionMenu:fmFitConnectionMenu,setStorageExpanded:fmSetSide,selectServer:async c=>{if(!fmState.connections)await openStorageManager();const saved=fmState.connections?.server?.find(x=>x.id===c.id);if(saved)Object.assign(saved,{root:c.root||saved.root||'/'});await fmSelectConnection('server',c);},currentFolder:()=>fmState.folder,toggleColumns:sshToggleColumns,columnsEnabled:()=>!!sshTree&&!sshTree.hidden,followPath:async absolute=>{const c=fmState.connections?.server?.find(x=>x.id===fmState.scope?.profile_id),base=(c?.root||'/').replace(/\/+$/,'');if(!fmState.ready||fmState.busy||typeof absolute!=='string'||!absolute.startsWith('/')||(base&&absolute!==base&&!absolute.startsWith(base+'/')))return false;const path=absolute.slice(base.length).replace(/^\/+|\/+$/g,'');if(path.split('/').some(x=>x==='.'||x==='..'))return false;if(path!==fmState.folder)await fmNavigate(path);return fmState.ready&&fmState.folder===path;}};
}


// V1.9.8: contextual help, without occupying a toolbar slot.
const pageHelpContent={
 overview:['运行总览',[['任务状态','查看普通同步、DNS 任务的最近执行结果、下次执行时间与统计；可手动执行、预览或查看历史。'],['优选统计','切换顶部「优选统计」页面，选择数据来源和周期后读取统计；可查看国家明细、复制或删除记录。'],['自动同步流程','从 WebDAV 表格提取数据，自定义组合并去重，写入 GitHub 文本、WebDAV 或本地汇总表格。']]],
 tasksView:['任务管理',[['输出规则','读取手动指定的 IP 列，按指定顺序拼接其他列，空字段自动跳过。'],['任务操作','拖动卡片排序；设置中可配置源文件、目标路径、监控策略与输出列。页面开关及排序自动保存；任务弹窗修改后点击完成保存，关闭则放弃。']]],
 dnsView:['DNS 管理',[['先预览，再启用自动同步','DNS 任务仅管理选定域名、记录名称及类型。按日期优先、同日网速降序筛选。'],['上传策略','保守上传保留相同 IP，全量上传重建记录组。无符合条件的 IP 时保留原记录，数量不足时用符合保护规则的旧 IP 补足。'],['任务设置','拖动卡片排序；页面开关及排序自动保存；任务弹窗修改后点击完成保存，关闭则放弃。历史记录可查看变更前后 IP。']]],
 filesView:['文件管理',[['存储连接','支持 WebDAV、GitHub、服务器、本地授权目录及原生网盘；可搜索连接、收藏并查看最近使用。'],['多窗口工作区','支持多窗口浏览、文件与文件夹上传、下载、复制及移动。'],['打开与预览','支持文本、代码、PDF 及内置表格的应用内多标签工作区；Office 文档优先使用已配置的 ONLYOFFICE。图片、音乐、视频仍使用内置播放器。'],['列表与传输','文件名单行显示，电脑端拖动表头列宽。支持停止搜索、压缩解压、哈希计算、传输中心与回收站。'],['复制粘贴','选中文件后 Ctrl+C，打开目标目录后 Ctrl+V。普通粘贴直接执行，同名冲突才询问处理方式；窗口拖拽始终确认。跨存储移动先复制并校验，再安全删除源文件。']]],
 settings:['高级设置',[['连接与运行','管理 WebDAV、原生网盘、GitHub、Cloudflare 连接组、定时监控和编辑器服务。'],['界面与播放','在界面布局中按电脑或移动端分别调整页面、终端文件、媒体及传输窗口；系统设置管理文件视图、列宽、播放偏好和分页。'],['保存与备份','完成当前输入或选择后自动保存配置；可在系统设置底部导入或导出配置。导出文件可能包含认证信息，请妥善保管。']]],
 logsView:['运行日志',[['日志查看','按同步任务、DNS 任务、系统分类查看最近运行日志，支持级别筛选、搜索、分页、暂停刷新和复制。'],['日志清理','清空日志仅影响运行日志，不会删除任务配置或远程文件。任务详细历史请在对应任务中查看。']]]
};
for(const b of document.querySelectorAll('[data-page-help]'))b.addEventListener('click',()=>{const help=pageHelpContent[b.dataset.pageHelp];if(!help)return;const {d,body,footer}=editorModal(help[0]+' · 使用说明','功能与操作指南',false,'pageGuideDialog');for(const [title,text] of help[1]){const section=el('section',undefined,'pageGuideItem');section.append(el('h3',title),el('p',text,'muted'));body.append(section);}footer.append(button('知道了',()=>d.close(),'primary'));});

function taskBatchDialog(title,items,mode,commit,catalog=[]){
 const grouping=mode==='group',{d,body,footer}=editorModal(title,grouping?'创建分组，搜索并勾选任务后批量分配。':'按分组或单个任务启停，保存后统一生效。',false,'taskBatchDialog taskGroupsDialog');
 const groups=new Set([...catalog,...items.map(x=>x.group)].filter(Boolean)),draft=items.map(x=>({...x,group:x.group||''})),selected=new Set();
 const layout=el('div',undefined,'taskGroupsLayout'),side=el('aside',undefined,'taskGroupsSide'),main=el('div',undefined,'taskGroupsMain'),nav=el('div',undefined,'taskGroupsNav'),tools=el('div',undefined,'taskBatchTools'),list=el('div',undefined,'taskBatchList'),search=el('input'),count=el('span','','muted'),dest=el('select');
 let filter=null;
 search.type='search';search.placeholder='搜索任务名称';search.setAttribute('aria-label','搜索任务名称');dest.setAttribute('aria-label','分配到分组');
 const visible=()=>draft.filter(x=>(filter===null||x.group===filter)&&x.name.toLowerCase().includes(search.value.trim().toLowerCase()));
 function modifyGroup(old,remove=false){
  const m=editorModal(remove?'删除分组':old?'重命名分组':'创建分组',remove?'组内任务将移至未分组，不会删除任务。':'请输入分组名称',false,'taskBatchGroupEditDialog');const field=editorField('分组名称','text',old||'');if(!remove)m.body.append(field.w);
  m.footer.append(button(remove?'删除':'确定',()=>{const name=field.i.value.trim();if(!remove&&(!name||name.length>60||/[\x00-\x1f]/.test(name)))throw Error('分组名称无效');if(!remove&&name!==old&&groups.has(name))throw Error('分组已存在');if(old){groups.delete(old);for(const x of draft)if(x.group===old)x.group=remove?'':name;if(filter===old)filter=remove?'':name;}if(!remove){groups.add(name);filter=old?filter:null;}m.d.close();draw();},remove?'danger':'primary'));
 }
 function draw(){
  nav.replaceChildren();const names=[...groups].sort((a,b)=>a.localeCompare(b));for(const g of [null,'',...names]){
   const members=draft.filter(x=>g===null||x.group===g),row=el('div',undefined,'taskGroupNavRow'),label=g===null?'全部任务':g||'未分组',pick=button(label+' ('+members.length+')',()=>{filter=g;draw();},'secondary taskGroupNavButton');pick.classList.toggle('active',filter===g);row.append(pick);
   if(!grouping){const cb=el('input');cb.type='checkbox';cb.checked=!!members.length&&members.every(x=>x.enabled);cb.indeterminate=!cb.checked&&members.some(x=>x.enabled);cb.disabled=!members.length;cb.setAttribute('aria-label',label+' 启停');cb.onchange=()=>{for(const x of members)x.enabled=cb.checked;draw();};row.prepend(cb);}
   else if(g){const rename=button('✎',()=>modifyGroup(g)),del=button('×',()=>modifyGroup(g,true));rename.title='重命名分组';del.title='删除分组';row.append(rename,del);}
   nav.append(row);
  }
  const previous=dest.value;dest.replaceChildren();for(const g of ['',...names]){const o=el('option',g||'未分组');o.value=g;dest.append(o);}if([...dest.options].some(o=>o.value===previous))dest.value=previous;
  list.replaceChildren();for(const x of visible()){
   const row=el('label',undefined,'taskBatchRow'),cb=el('input');cb.type='checkbox';cb.checked=grouping?selected.has(x.id):!!x.enabled;cb.setAttribute('aria-label',x.name);cb.onchange=()=>{if(grouping){if(cb.checked)selected.add(x.id);else selected.delete(x.id);}else x.enabled=cb.checked;draw();};row.append(cb,el('span',x.name),el('small',x.group||'未分组','muted'));list.append(row);
  }
  if(!visible().length)list.append(el('p','暂无匹配任务','empty'));
  count.textContent=grouping?'已选择 '+selected.size+' 项 · 共 '+draft.length+' 项任务':draft.filter(x=>x.enabled).length+' / '+draft.length+' 项已启用';
 }
 for(const [label,fn] of [['全选',()=>true],['全不选',()=>false],['反选',v=>!v]])tools.append(button(label,()=>{for(const x of visible()){if(grouping){if(fn(selected.has(x.id)))selected.add(x.id);else selected.delete(x.id);}else x.enabled=fn(!!x.enabled);}draw();}));
 tools.append(search);search.oninput=draw;
 side.append(el('strong','任务分组'),nav);if(grouping)side.append(button('＋ 创建分组',()=>modifyGroup(null),'primary'));
 main.append(tools);if(grouping){const assign=el('div',undefined,'taskBatchTools');assign.append(dest,button('分配所选任务',()=>{if(!selected.size)throw Error('请先勾选需要分配的任务');for(const x of draft)if(selected.has(x.id))x.group=dest.value;selected.clear();draw();},'primary'));main.append(assign);}main.append(list,count);layout.append(side,main);body.append(layout);
 const save=button('保存设置',async()=>{save.disabled=true;try{if(grouping&&selected.size)throw Error('还有已勾选但未分配的任务，请先点击分配所选任务或取消勾选');await commit(draft.map(x=>({id:x.id,...(grouping?{group:x.group}:{enabled:!!x.enabled})})),[...groups]);d.close();}finally{save.disabled=false;}},'primary');footer.append(save);draw();
}
function taskGroupFilter(kind,items,render){
 const id=kind+'GroupFilter',bar=$(kind==='unified'?'unifiedActionsBar':kind+'TaskActions');if(!bar)return '';
 let s=$(id);const old=s?.value||'',names=[...new Set(items.map(x=>x.group||x.ui_group||'').filter(Boolean))].sort((a,b)=>a.localeCompare(b));
 if(!s){s=el('select',undefined,'taskGroupFilter');s.id=id;s.setAttribute('aria-label','按分组筛选任务');s.onchange=render;bar.append(s);}
 s.replaceChildren();for(const [v,n] of [['','全部分组'],['__ungrouped__','未分组'],...names.map(n=>['g:'+n,n])]){const o=el('option',n);o.value=v;s.append(o);}s.value=[...s.options].some(o=>o.value===old)?old:'';s.hidden=!names.length;return s.value;
}
function taskGroupMatches(t,f){const g=t.group||t.ui_group||'';return !f||(f==='__ungrouped__'?!g:f==='g:'+g);}
async function configTaskBatch(kind,action){
 if(!cfg)throw Error('请先加载配置');await ensureSaved();const list=kind==='dns'?cfg.dns_tasks:cfg.tasks,render=kind==='dns'?renderDnsTasks:renderTasks,items=list.map((t,i)=>({id:i,name:t.name||'未命名任务',enabled:t.enabled??(kind==='sync'),group:t.ui_group||''}));
 const signature=()=>JSON.stringify((kind==='dns'?cfg.dns_tasks:cfg.tasks).map(t=>[t.name,t.enabled,t.ui_group])),before=signature();
 async function apply(changes,groups){if(before!==signature())throw Error('任务已变化，请重新打开设置');const backup=list.map(t=>({enabled:t.enabled,ui_group:t.ui_group})),oldGroups=cfg.ui_task_groups; if(groups){cfg.ui_task_groups={...(cfg.ui_task_groups||{}),[kind]:groups};}for(const x of changes){const t=list[x.id];if('enabled'in x)t.enabled=x.enabled;if('group'in x)t.ui_group=x.group;}changed(true);try{await ensureSaved();render();notice('任务设置已保存');}catch(e){if(oldGroups===undefined)delete cfg.ui_task_groups;else cfg.ui_task_groups=oldGroups;for(let i=0;i<list.length;i++)for(const k of ['enabled','ui_group']){if(backup[i][k]===undefined)delete list[i][k];else list[i][k]=backup[i][k];}changed(true);render();throw e;}}
 if(action==='Group'||action==='Selective')return taskBatchDialog(action==='Group'?'任务分组':'按需启停',items,action==='Group'?'group':'enabled',apply,cfg.ui_task_groups?.[kind]||[]);
 if(!items.length){notice('暂无任务');return;}const enable=action==='EnableAll';if(await uiConfirm((enable?'启用':'停止')+'全部 '+items.length+' 项任务？'+(!enable?'正在执行的操作不会强制中断。':''),{title:enable?'全部启用':'全部停止',confirmText:enable?'启用':'停止',tone:'warning'}))await apply(items.map(x=>({id:x.id,enabled:enable})));
}

function planEditor(initial={},onChange=()=>{}){
 const wrap=el('div',undefined,'planEditor'),mode=el('select'),period=el('div',undefined,'planPeriod'),times=el('div',undefined,'planTimes'),slots=(initial.times||[]).slice(),n=initial.interval||1800;
 for(const [v,t] of [['interval','循环间隔'],['daily','每日定时'],['both','间隔 + 定时'],['manual','仅手动']]){const o=el('option',t);o.value=v;mode.append(o);}mode.value=initial.mode||'interval';
 const fields=[['天',Math.floor(n/86400),365],['时',Math.floor(n%86400/3600),23],['分',Math.floor(n%3600/60),59]].map(([label,val,max])=>{const x=editorField(label,'number',val);x.i.min='0';x.i.max=String(max);x.i.step='1';period.append(x.w);x.i.onchange=notify;return x.i;});
 function read(){const interval=fields.reduce((a,x,i)=>a+Number(x.value)*[86400,3600,60][i],0);if(fields.some(x=>!x.checkValidity()||x.value==='')||interval<60||interval>31536000)throw Error('间隔必须为1分钟至365天');if(['daily','both'].includes(mode.value)&&!slots.length)throw Error('请添加执行时间');return {mode:mode.value,interval,times:[...new Set(slots)].sort()};}
 function notify(){try{onChange(read());}catch(e){/* unfinished field is not saved */}}
 function draw(){period.hidden=!['interval','both'].includes(mode.value);times.hidden=!['daily','both'].includes(mode.value);times.replaceChildren();slots.forEach((v,i)=>{const row=el('div',undefined,'planTimeRow'),x=el('input');x.type='time';x.value=v;x.onchange=()=>{if(x.value){slots[i]=x.value;notify();}};row.append(x,button('删除',()=>{slots.splice(i,1);draw();notify();}));times.append(row);});times.append(button('＋ 添加定时',()=>{if(slots.length>=48)throw Error('最多48个定时');slots.push('08:00');draw();notify();}));}
 mode.onchange=()=>{draw();notify();};wrap.append(el('label','执行方式','muted'),mode,period,times,el('small','按后端服务器本地时间执行；0天0时30分 = 每30分钟。','muted'));draw();return {wrap,read};
}
function defaultSystemPlan(){return {mode:'interval',interval:1800,times:[]};}
function systemPlanRef(task){return task?.plan_source||'legacy';}
function systemPlanName(ref){if(ref==='legacy')return '系统基础策略';if(ref==='global')return '系统全局策略';if(ref==='custom')return '手动设置时间';if(typeof ref==='string'&&ref.startsWith('rule:'))return '系统共享规则 · '+ref.slice(5);return '未知策略';}
function systemPlanGroups(items,rules){
 const groups=new Map([['legacy',[]],['global',[]],...Object.keys(rules).map(k=>['rule:'+k,[]])]);
 for(const item of items){const ref=systemPlanRef(item.t);if(groups.has(ref))groups.get(ref).push(item);}
 return groups;
}
function planSourceEditor(task,onChange=()=>{}){
 const wrap=el('div',undefined,'planSourceEditor'),s=el('select'),label=el('label',undefined,'field'),sharedLabel=el('label',undefined,'field'),shared=el('select'),hint=el('small','','muted');
 label.append(el('span','计划来源'),s);sharedLabel.append(el('span','共享规则'),shared);
 const rules=cfg?.task_plans||{},ref=systemPlanRef(task);
 for(const [v,t] of [['legacy','系统基础策略'],['global','系统全局策略'],['shared','系统共享规则'],['custom','手动设置时间']]){const o=el('option',t);o.value=v;s.append(o);}
 for(const k of Object.keys(rules)){const o=el('option',k);o.value=k;shared.append(o);}
 s.value=ref.startsWith('rule:')?'shared':ref;if(!s.value)s.value='legacy';
 if(ref.startsWith('rule:')&&Object.hasOwn(rules,ref.slice(5)))shared.value=ref.slice(5);
 const ed=planEditor(task.plan||defaultSystemPlan(),()=>notify());
 function read(){if(s.value==='shared'){if(!Object.hasOwn(rules,shared.value))throw Error('请先在定时监控配置中创建共享规则');return {plan_source:'rule:'+shared.value};}return {plan_source:s.value,...(s.value==='custom'?{plan:ed.read()}: {})};}
 function notify(){try{onChange(read());}catch(e){}}
 function draw(){ed.wrap.hidden=s.value!=='custom';sharedLabel.hidden=s.value!=='shared';hint.textContent=s.value==='legacy'?'使用基础监控；DNS 保留关联执行，万物同源保留原有监听方式。':s.value==='global'?'使用全局执行计划：'+planSummary(cfg?.task_plan||defaultSystemPlan()):s.value==='shared'?(Object.hasOwn(rules,shared.value)?'使用共享规则：'+planSummary(rules[shared.value]):'暂无共享规则，请先在定时监控配置中创建。'):'独立设置执行时间，不计入系统策略任务分配。';}
 s.onchange=()=>{draw();notify();};shared.onchange=()=>{draw();notify();};wrap.append(label,sharedLabel,hint,ed.wrap);draw();return {wrap,read};
}

function planSummary(p){
 if(!p)return '系统基础策略';
 const n=p.interval||1800,parts=[[Math.floor(n/86400),'天'],[Math.floor(n%86400/3600),'小时'],[Math.floor(n%3600/60),'分钟']].filter(x=>x[0]).map(x=>x.join(''));
 return p.mode==='manual'?'仅手动':(p.mode==='daily'?'': '每 '+(parts.join(' ')||'1分钟'))+(p.mode==='both'?' · ':'')+(['daily','both'].includes(p.mode)?'每日 '+(p.times||[]).join('、'):'');
}
let monitorWorkspace=null,monitorLoadGeneration=0;
function renderMonitorSettings(){
 const root=$('monitorTool');if(!root)return;
 const monitoring=group('基础监控','默认轮询与失败重试。',minuteField('监控间隔（分钟）',cfg.monitor,'interval',60,5),field('失败重试次数',cfg.monitor,'retry_count','number',3),minuteField('重试间隔（分钟）',cfg.monitor,'retry_interval',10,1),check('首次运行立即同步',cfg.monitor,'process_on_start',true));monitoring.classList.add('monitorSettingsCard');
 const globalPlan=planEditor(cfg.task_plan||{mode:'interval',interval:1800,times:[]},p=>{cfg.task_plan=p;changed(true);monitorWorkspace?.draw();}),planCard=group('全局执行计划','选择系统全局策略的任务自动使用此设置。');planCard.classList.add('monitorSettingsCard','monitorPlanCard');planCard.querySelector('.formgrid').replaceWith(globalPlan.wrap);
 const overview=el('div',undefined,'monitorDashboardHead'),intro=el('div');intro.append(el('h2','定时监控配置'),el('p','统一管理任务执行规则。','muted'));const metrics=el('div',undefined,'monitorMetrics');overview.append(intro,metrics);
 const top=el('div',undefined,'monitorTopGrid');top.append(monitoring,planCard);
 const shell=el('div',undefined,'monitorManagementGrid'),rulesCard=el('section',undefined,'monitorSettingsCard panel monitorRulesCard'),assignCard=el('section',undefined,'monitorSettingsCard panel monitorAssignmentsCard');
 let jobs=[],loading=true,loadFailed=false;const rules=()=>cfg.task_plans||{};
 const tasks=()=>[...(cfg.tasks||[]).map((t,i)=>({t,key:'sync:'+i,kind:'普通同步'})),...(cfg.dns_tasks||[]).map((t,i)=>({t,key:'dns:'+i,kind:'DNS同步'})),...jobs.map(t=>({t,key:'unified:'+t.id,kind:({archive:'压缩上传',oneway:'单向同步',twoway:'双向同步'})[t.mode]||'万物同源',unified:true}))];
 const ruleName=systemPlanName;
 function metric(label,value){const x=el('div',undefined,'monitorMetric');x.append(el('small',label),el('strong',String(value)));return x;}
 function tableView(card,headers,searchLabel,createLabel,create){
  const head=el('div',undefined,'planSectionHead'),title=el('h3',card===rulesCard?'共享规则':'任务分配'),createBtn=button(createLabel,create,'primary');head.append(title,createBtn);
  const search=el('input');search.type='search';search.placeholder=searchLabel;const tools=el('div',undefined,'monitorListTools');tools.append(search);
  const wrap=el('div',undefined,'monitorTableWrap'),table=el('table',undefined,'monitorCompactTable'),thead=el('thead'),tr=el('tr'),tbody=el('tbody');for(const h of headers)tr.append(el('th',h));thead.append(tr);table.append(thead,tbody);wrap.append(table);
  const foot=el('div',undefined,'monitorPager'),label=el('span','','muted'),prev=button('‹',()=>{page--;render();}),next=button('›',()=>{page++;render();}),size=el('select');const pagerKey='pageSize.monitor.'+(card===rulesCard?'rules':'assignments');let perPage=uiPreference(pagerKey,5);if(!validPageSize(perPage))perPage=5;bindPageSizeSelect(size,perPage,value=>{perPage=value;uiRemember(pagerKey,value);page=1;render();},' 条/页');foot.append(label,size,prev,next);card.append(head,tools,wrap,foot);
  let page=1,data=[],makeRow;function render(){const filtered=data.filter(x=>x.search.toLowerCase().includes(search.value.trim().toLowerCase())),n=perPage,pages=Math.max(1,Math.ceil(filtered.length/n));page=Math.min(pages,Math.max(1,page));tbody.replaceChildren();for(const x of filtered.slice((page-1)*n,page*n))tbody.append(makeRow(x));if(!filtered.length){const row=el('tr'),td=el('td',data.length?'没有匹配结果':'暂无记录','monitorTableEmpty');td.colSpan=headers.length;row.append(td);tbody.append(row);}label.textContent=filtered.length+' 条 · '+page+'/'+pages+' 页';prev.disabled=page<=1;next.disabled=page>=pages;}
  search.oninput=()=>{page=1;render();};return {set(dataValue,rowFn){data=dataValue;makeRow=rowFn;render();},tools,createBtn};
 }
 function row(cells){const tr=el('tr');for(const value of cells){const td=el('td');td.append(typeof value==='string'?document.createTextNode(value):value);tr.append(td);}return tr;}
 function actions(...buttons){const a=el('div',undefined,'monitorRowActions');a.append(...buttons);return a;}
 function editRule(key=null){
  const {d,body,footer}=editorModal(key?'编辑共享规则':'新建共享规则','配置可供多个任务使用的执行计划。',false,'taskOptionDialog monitorRuleDialog'),name=editorField('规则名称','text',key||''),ed=planEditor(key?rules()[key]:{mode:'interval',interval:1800,times:[]});name.i.readOnly=!!key;
  const card=el('section',undefined,'taskOptionCard');card.append(name.w,ed.wrap);body.append(card);
  const save=button('保存规则',async()=>{const k=name.i.value.trim();if(!k||k.length>80)throw Error('请输入有效规则名称');if(!key&&Object.hasOwn(rules(),k))throw Error('规则已存在');save.disabled=true;try{cfg.task_plans={...rules(),[k]:ed.read()};changed(true);await ensureSaved();d.close();draw();notice('规则已保存');}finally{save.disabled=false;}},'primary');footer.append(save);
 }
 async function deleteRule(key){if(loading||loadFailed)throw Error('请先完整读取任务列表');if(tasks().some(r=>r.t.plan_source==='rule:'+key))throw Error('该规则仍有任务引用，请先解除或重新分配');if(!await uiConfirm('删除规则「'+key+'」？',{title:'删除规则',confirmText:'删除',tone:'danger'}))return;const next={...rules()};delete next[key];cfg.task_plans=next;changed(true);await ensureSaved();draw();}
 async function applyChanges(changes){
  const local=changes.filter(x=>!x.item.unified),remote=changes.filter(x=>x.item.unified);
  if(changes.some(x=>x.ref==='global')&&!cfg.task_plan)cfg.task_plan=globalPlan.read();
  for(const x of local){x.item.t.plan_source=x.ref;delete x.item.t.plan;}changed(true);await ensureSaved();
  for(let i=0;i<remote.length;i+=50)await api('/api/unified-sync',{action:'plan_batch',changes:remote.slice(i,i+50).map(x=>({id:x.item.t.id,plan_source:x.ref}))});
 }
 async function assignmentDialog(existing=null){
  await ensureSaved();await loadMonitorAssignments();if(loadFailed)throw Error('任务列表读取失败');
  const items=tasks(),{d,body,footer}=editorModal(existing?'编辑应用':'新建应用','选择规则及需要应用的任务。',false,'taskOptionDialog monitorApplyDialog');
  const pick=el('select'),search=el('input'),kind=el('select'),groupFilter=el('select'),list=el('div',undefined,'planAssignmentList'),count=el('span','','muted'),summary=el('small','','planSummary'),selected=new Set(),original=new Set(),rows=[];
  for(const [v,t] of [['legacy','系统基础策略'],['global','系统全局策略'],...Object.keys(rules()).map(k=>['rule:'+k,'系统共享规则 · '+k])]){const o=el('option',t);o.value=v;pick.append(o);}pick.value=existing||'global';if(!pick.value)pick.value='global';if(existing&&existing!=='legacy')pick.disabled=true;
  if(existing)for(const x of items)if(systemPlanRef(x.t)===existing){selected.add(x.key);original.add(x.key);}
  search.type='search';search.placeholder='搜索任务名称';for(const k of ['全部类型','普通同步','DNS同步','压缩上传','单向同步','双向同步']){const o=el('option',k);o.value=k;kind.append(o);}groupFilter.setAttribute('aria-label','按任务分组筛选');const groupName=item=>item.unified?(item.t.group||''):(item.t.ui_group||item.t.group||'');const groupNames=[...new Set(items.map(groupName).filter(Boolean))].sort((a,b)=>a.localeCompare(b));for(const [v,label] of [['','全部分组'],['__ungrouped__','未分组'],...groupNames.map(x=>['g:'+x,x])]){const o=el('option',label);o.value=v;groupFilter.append(o);}
  function update(){count.textContent='已选择 '+selected.size+' / '+items.length+' 项任务';summary.textContent=pick.value==='legacy'?'使用系统基础策略':planSummary(pick.value==='global'?(cfg.task_plan||{mode:'interval',interval:1800,times:[]}):rules()[pick.value.slice(5)]);}
  function filter(){for(const r of rows){const g=groupName(r.item),groupOk=!groupFilter.value||(groupFilter.value==='__ungrouped__'?!g:groupFilter.value==='g:'+g);r.row.hidden=!(kind.value==='全部类型'||r.item.kind===kind.value)||!groupOk||!r.item.t.name.toLowerCase().includes(search.value.trim().toLowerCase());}update();}
  for(const item of items){const r=el('label',undefined,'planAssignmentRow'),cb=el('input'),info=el('div');cb.type='checkbox';cb.checked=selected.has(item.key);cb.onchange=()=>{if(cb.checked)selected.add(item.key);else selected.delete(item.key);update();};info.append(el('strong',item.t.name),el('small',item.kind+' · '+ruleName(item.t.plan_source||'legacy')+' · '+(groupName(item)||'未分组'),'muted'));r.append(cb,info);list.append(r);rows.push({row:r,cb,item});}
  const target=el('section',undefined,'taskOptionCard'),label=el('label',undefined,'field');label.append(el('span','应用规则'),pick);target.append(label,summary);pick.onchange=update;
  const tools=el('div',undefined,'planAssignmentTools');tools.append(search,kind,groupFilter,button('全选',()=>{for(const r of rows)if(!r.row.hidden){selected.add(r.item.key);r.cb.checked=true;}update();}),button('全不选',()=>{selected.clear();for(const r of rows)r.cb.checked=false;update();}));search.oninput=filter;kind.onchange=filter;groupFilter.onchange=filter;body.append(target,tools,list);
  if(existing)body.append(el('small',existing==='legacy'?'基础策略是默认分组；如需迁出，请为任务应用全局策略、共享规则或手动设置时间。':'取消原有任务的勾选，将恢复系统基础策略。','muted'));
  const save=button('保存应用',async()=>{const changes=items.filter(x=>selected.has(x.key)||(existing!=='legacy'&&original.has(x.key))).map(item=>({item,ref:selected.has(item.key)?pick.value:'legacy'})).filter(x=>systemPlanRef(x.item.t)!==x.ref);if(!changes.length){d.close();return;}save.disabled=true;try{await applyChanges(changes);d.close();await loadMonitorAssignments();notice('应用已保存');}catch(e){await loadMonitorAssignments().catch(()=>{});throw e;}finally{save.disabled=false;}},'primary');footer.append(count,save);filter();
 }
 async function removeApplication(ref){await ensureSaved();await loadMonitorAssignments();const members=tasks().filter(x=>systemPlanRef(x.t)===ref);if(!members.length)return;if(!await uiConfirm('解除「'+ruleName(ref)+'」的 '+members.length+' 项任务应用？任务恢复系统基础策略，不删除任务。',{title:'解除应用',confirmText:'解除',tone:'warning'}))return;await applyChanges(members.map(item=>({item,ref:'legacy'})));await loadMonitorAssignments();notice('已解除应用');}
 const ruleTable=tableView(rulesCard,['规则名称','规则数','操作'],'筛选规则名称','＋ 新建规则',()=>editRule());
 const assignTable=tableView(assignCard,['策略分组','任务数','操作'],'筛选策略分组','＋ 分配任务',()=>assignmentDialog());
 assignCard.querySelector('.planSectionHead').after(el('p','自动识别所有任务已采用的系统策略；手动设置时间的任务不计入分组或统计。','muted monitorAssignmentHint'));
 assignTable.tools.append(button('刷新',()=>loadMonitorAssignments()));
 function draw(){
  const items=tasks(),entries=Object.entries(rules()),groups=systemPlanGroups(items,rules()),assigned=[...groups.values()].reduce((n,members)=>n+members.length,0);
  metrics.replaceChildren(metric('共享规则',entries.length),metric('系统策略任务',loading||loadFailed?'…':assigned),metric('已分配任务',loading||loadFailed?'…':assigned));
  ruleTable.set(entries.map(([k,v])=>({k,v,search:k+' '+planSummary(v)})),x=>{const n=(['interval','both'].includes(x.v.mode)?1:0)+(['daily','both'].includes(x.v.mode)?(x.v.times||[]).length:0);const title=el('span',x.k,'monitorTableName');title.title=planSummary(x.v);return row([title,String(n),actions(button('编辑',()=>editRule(x.k)),button('删除',()=>deleteRule(x.k),'danger'))]);});
  assignTable.set([...groups].map(([ref,members])=>({ref,members,search:ruleName(ref)+(ref==='legacy'?' 默认分组':'')})),x=>{const name=el('span',ruleName(x.ref)+(x.ref==='legacy'?'（默认分组）':''),'monitorTableName'),edit=button('编辑',()=>assignmentDialog(x.ref)),remove=button('解除',()=>removeApplication(x.ref),'danger');edit.disabled=loading||loadFailed;remove.disabled=loading||loadFailed||!x.members.length;return row([name,loading||loadFailed?'…':String(x.members.length),x.ref==='legacy'?actions(edit):actions(edit,remove)]);});
  assignTable.createBtn.disabled=loading||loadFailed;assignTable.createBtn.title=loadFailed?'读取失败，请刷新':'';
 }
 shell.append(rulesCard,assignCard);root.replaceChildren(overview,top,shell);
 monitorWorkspace={draw,setJobs(value,error=false){jobs=value;loading=false;loadFailed=error;draw();},setLoading(){loading=true;loadFailed=false;draw();}};draw();
 if(activeView==='settings'&&activeSetting==='monitor')loadMonitorAssignments().catch(fail);
}
async function loadMonitorAssignments(){
 const workspace=monitorWorkspace;if(!workspace)return;const generation=++monitorLoadGeneration;workspace.setLoading();try{const r=await api('/api/unified-sync',{action:'list'});if(generation===monitorLoadGeneration&&workspace===monitorWorkspace)workspace.setJobs(r.jobs||[]);}catch(e){if(generation===monitorLoadGeneration&&workspace===monitorWorkspace)workspace.setJobs([],true);throw e;}
}
