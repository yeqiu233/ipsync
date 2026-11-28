'use strict';
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const crypto=require('node:crypto');
const {spawn}=require('node:child_process');
const root='/joplin', socket=path.join(root,'bridge.sock'), stateFile=path.join(root,'bridge-state.json');
const port=41184, base='http://127.0.0.1:'+port, MAX_ATTACHMENT=20*1024*1024;
process.umask(0o077);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const id=v=>typeof v==='string'&&/^[a-f0-9]{32}$/i.test(v);
function check(ok,message){if(!ok)throw new Error(message);}
function loadState(){try{return JSON.parse(fs.readFileSync(stateFile,'utf8'));}catch(e){if(e.code!=='ENOENT')throw e;return {profiles:{},active:'webdav'};}}
let state=loadState(), child=null, childTarget='', busy=false, lastError='', stopping=false, tail=Promise.resolve(), queued=0,backupJob=null;
function persist(){const tmp=stateFile+'.'+crypto.randomBytes(8).toString('hex');fs.writeFileSync(tmp,JSON.stringify(state),{mode:0o600});fs.renameSync(tmp,stateFile);}
function serial(fn){queued++;const next=tail.then(fn).finally(()=>{queued--;});tail=next.catch(()=>{});return next;}
const mode=v=>v==='webdav'||v==='server';
function profile(t){check(mode(t),'无效同步目标');return path.join(root,'profiles',t);}
function configured(t){return state.profiles[t];}
function activeProfile(){const p=configured(state.active);check(p,'请先配置同步目标');return p;}
function interval(p){return [1,5,10,30,60].includes(p?.interval)?p.interval:0;}
function recordSync(p,ok,automatic){p.syncHistory=[{time:new Date().toISOString(),ok,automatic},...(p.syncHistory||[])].slice(0,30);persist();}
function changed(p){p.pending=true;if(interval(p))p.nextSync=Date.now()+30000;persist();}
function attachmentLimit(p){return [5,10,20].includes(p?.attachmentMiB)?p.attachmentMiB:5;}
function publicState(){return {ok:true,bridgeVersion:3,backupJob,active:state.active,busy,lastError,profiles:Object.fromEntries(Object.entries(state.profiles).map(([k,p])=>[k,{url:p.url,username:p.username,lastSync:p.lastSync||null,configured:!!p.configured,verified:!!p.verified,editing:!!p.editing,interval:interval(p),pending:!!p.pending,nextSync:p.nextSync||null,attachmentMiB:attachmentLimit(p),favorites:Array.isArray(p.favorites)?p.favorites:[],syncHistory:Array.isArray(p.syncHistory)?p.syncHistory:[]}]))};}
function launch(t,args,stdio=['ignore','pipe','pipe']){return spawn('joplin',['--profile',profile(t),...args],{stdio,env:{...process.env,HOME:profile(t),XDG_CONFIG_HOME:profile(t),LANG:'C.UTF-8',LC_ALL:'C.UTF-8',TERM:'dumb'},shell:false});}
async function cli(t,args,{input,timeout=120000}={}){
 const proc=launch(t,args,[input===undefined?'ignore':'pipe','pipe','pipe']);
 let output='',error='',timed=false;
 const append=(old,b)=>(old+b.toString()).slice(-200000);
 proc.stdout.on('data',b=>{output=append(output,b);});proc.stderr.on('data',b=>{error=append(error,b);});
 if(input!==undefined){proc.stdin.on('error',()=>{});proc.stdin.end(input);}
 const timer=setTimeout(()=>{timed=true;proc.kill('SIGTERM');setTimeout(()=>{if(proc.exitCode===null&&proc.signalCode===null)proc.kill('SIGKILL');},10000).unref();},timeout);
 try{const code=await new Promise((resolve,reject)=>{proc.once('error',reject);proc.once('close',resolve);});check(!timed,'Joplin 命令超时');check(code===0,'Joplin 命令失败；请查看本地 Joplin 日志');return {output,error};}finally{clearTimeout(timer);}
}
async function ping(){try{return (await (await fetch(base+'/ping',{signal:AbortSignal.timeout(1000)})).text()).trim()==='JoplinClipperServer';}catch{return false;}}
async function stopApi(){
 const p=child;if(p){child=null;childTarget='';
  if(p.exitCode===null&&p.signalCode===null){const done=new Promise(r=>p.once('close',r));p.kill('SIGTERM');const timer=setTimeout(()=>p.kill('SIGKILL'),10000);await done;clearTimeout(timer);}
 }
 // Do not run a second CLI against a profile if a server is still listening.
 check(!(await ping()),'Joplin API 未正常停止，请重启组件');
}
async function ensureApi(t){
 if(child&&childTarget===t&&await ping())return;
 await stopApi();const p=launch(t,['server','start']);child=p;childTarget=t;
 p.stdout.resume();p.stderr.resume();p.on('error',()=>{});p.on('close',()=>{if(child===p){child=null;childTarget='';}});
 for(let i=0;i<60;i++){if(child!==p)break;if(await ping())return;await sleep(500);}
 await stopApi();throw new Error('Joplin Data API 启动失败，请检查组件日志');
}
async function japi(t,method,route,params={},body){
 await ensureApi(t);
 const q=new URLSearchParams({...params,token:configured(t).token});
 const response=await fetch(base+route+'?'+q,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(30000)});
 check(response.ok,'Joplin Data API 请求失败（HTTP '+response.status+'）');
 const text=await response.text();return text?JSON.parse(text):{};
}
const fields='id,parent_id,title,created_time,updated_time,is_todo,todo_completed,todo_due,encryption_applied,is_conflict,deleted_time,markup_language,is_shared,is_locked';
const fullFields=fields+',body';
const page=v=>Math.max(1,Math.min(10000,Number.isInteger(v)?v:1));
function cleanTitle(v){check(typeof v==='string'&&v.trim()&&v.length<=1000,'笔记标题无效');return v.trim();}
function cleanBody(v){check(typeof v==='string'&&Buffer.byteLength(v)<=400000,'笔记内容过长（当前上限 400KB）');return v;}
function assertEditable(p,n){check(p.verified&&p.editing,'请先完成同步并确认启用编辑');if(n)check(!n.encryption_applied&&!n.is_locked&&!n.is_conflict&&!n.deleted_time&&!n.is_shared&&(!n.markup_language||n.markup_language===1),'加密、冲突、共享、已删除或非 Markdown 笔记暂不允许修改');}
async function configure(o){
 check(mode(o.target),'无效同步目标');check(typeof o.url==='string'&&o.url.length<=2048,'请输入同步地址');let url;
 try{url=new URL(o.url);}catch{throw new Error('同步地址无效');}
 check(['https:','http:'].includes(url.protocol)&&!url.username&&!url.password&&!url.search&&!url.hash,'同步地址须为 HTTP(S)，不能包含账号、密码或查询参数');
 check(url.protocol==='https:'||o.allowHttp===true,'HTTP 不加密，请确认仅在可信内网使用');
 check(typeof o.username==='string'&&o.username.trim()&&o.username.length<=500,'请输入账号');
 check(typeof o.password==='string'&&o.password.length>0&&o.password.length<=4096,'请输入密码');
 const t=o.target,old=configured(t),normalized=url.href.replace(/\/$/,'');
 if(old)check(old.url===normalized&&old.username===o.username,'已有配置禁止更换地址或账号，防止同步误删除；请使用独立配置或先备份');
 await stopApi();fs.mkdirSync(profile(t),{recursive:true,mode:0o700});
 // Reserve identity before touching the profile, so a failed configure cannot retarget it.
 const p=old||{url:normalized,username:o.username,token:crypto.randomBytes(32).toString('hex'),verified:false,editing:false};
 state.profiles[t]=p;p.configured=false;p.verified=false;p.editing=false;persist();
 const target=t==='webdav'?6:9;
 const settings={'locale':'en_US','sync.target':target,'sync.interval':0,'sync.wipeOutFailSafe':true,'net.ignoreTlsErrors':false,'api.port':port,'api.token':p.token};
 settings['sync.'+target+'.path']=normalized;settings['sync.'+target+'.username']=o.username;settings['sync.'+target+'.password']=o.password;
 await cli(t,['config','--import'],{input:JSON.stringify(settings)});
 p.configured=true;p.interval=0;p.nextSync=null;state.active=t;lastError='';persist();return publicState();
}
async function sync(t){
 const p=configured(t);check(p&&p.configured,'请先保存完整配置');
 await stopApi();
 const r=await cli(t,['sync'],{timeout:1800000});
 const out=r.output+'\n'+r.error;
 validateSyncOutput(out);
 p.lastSync=new Date().toISOString();p.verified=true;p.pending=false;p.nextSync=interval(p)?Date.now()+interval(p)*60000:null;persist();
}
function validateSyncOutput(out){
 if(/last error\s*:|there (?:was|were) some errors|(?:^|\n|\r)\s*(?:error|fatal|not authenticated|sync target must be upgraded)|fail-safe|password is needed|master password|encryption has been disabled|already in progress|lock file is already|\/!\\/i.test(out))throw new Error('Joplin 同步存在错误或需处理的警告；请查看本地日志');
 check(/completed\s*:|synchronisation finished|synchronization finished/i.test(out),'CLI 未确认同步完成；请查看本地日志');
}
function startSync(o,automatic=false){
 check(automatic||o.confirm===true,'首次或手动同步需要确认');check(!busy&&!stopping,'正在同步或停止组件');check(queued===0,'正在读取或保存笔记，请稍后同步');
 const t=state.active;check(o.target===t,'同步目标已切换，请刷新页面');check(configured(t)?.configured,'请先保存配置');
 busy=true;lastError='';
 serial(async()=>{try{await sync(t);recordSync(configured(t),true,automatic);}catch(e){lastError=e.message;recordSync(configured(t),false,automatic);const p=configured(t);if(p){p.verified=false;p.editing=false;p.interval=0;p.nextSync=null;persist();}}finally{busy=false;}});
 return publicState();
}
function autoTick(now=Date.now()){
 const p=configured(state.active);
 if(stopping||busy||queued||!p?.configured||!p.verified||!p.editing||!interval(p))return false;
 if(!p.nextSync){p.nextSync=now+interval(p)*60000;persist();return false;}
 if(now<p.nextSync)return false;
 startSync({target:state.active},true);return true;
}
const ticker=setInterval(()=>{try{autoTick();}catch(e){lastError='自动同步调度失败';}},5000);ticker.unref();
async function checkedNote(t,p,o){
 check(id(o.id),'笔记 ID 无效');
 const n=await japi(t,'GET','/notes/'+o.id,{fields:fullFields});assertEditable(p,n);
 check(Number.isSafeInteger(o.updated_time)&&n.updated_time===o.updated_time,'笔记已更新，请重新读取，避免覆盖其他修改');return n;
}
async function listAll(t,route,fields){
 const all=[];for(let page=1;page<=100;page++){const r=await japi(t,'GET',route,{fields,limit:100,page});all.push(...(r.items||[]).filter(Boolean));if(!r.has_more)return all;}
 throw new Error('项目数量过多');
}
const noteTags=(t,n)=>listAll(t,'/notes/'+n+'/tags','id,title');
const resources=(t,n)=>listAll(t,'/notes/'+n+'/resources','id,title,filename,mime,size,encryption_applied');
function fileName(name){check(typeof name==='string'&&name.length>0&&name.length<=200&&!/[\x00-\x1f\x7f/\\]/.test(name),'附件名称无效');return name;}
function fileData(data,limit=MAX_ATTACHMENT){check(typeof data==='string'&&data.length<=Math.ceil(MAX_ATTACHMENT/3)*4&&data.length%4===0&&/^[A-Za-z0-9+/]*={0,2}$/.test(data),'附件编码无效或过大');const b=Buffer.from(data,'base64');check(b.length>0&&b.length<=limit,'附件超过当前配置的大小上限');return b;}
async function addResource(t,name,bytes){
 await ensureApi(t);const form=new FormData();form.append('data',new Blob([bytes]),name);form.append('props',JSON.stringify({title:name}));
 const res=await fetch(base+'/resources?'+new URLSearchParams({token:configured(t).token}),{method:'POST',body:form,signal:AbortSignal.timeout(60000)});
 check(res.ok,'创建附件失败（HTTP '+res.status+'）');const r=await res.json();check(id(r.id),'附件 ID 无效');return r;
}
async function readResource(t,r,limit=MAX_ATTACHMENT){
 check(!r.encryption_applied,'附件尚未解密');check(!r.size||Number(r.size)<=limit,'附件超过当前配置的大小上限');await ensureApi(t);
 const res=await fetch(base+'/resources/'+r.id+'/file?'+new URLSearchParams({token:configured(t).token}),{signal:AbortSignal.timeout(30000)});
 check(res.ok,'附件读取失败或未同步完成');const reader=res.body.getReader();let size=0,chunks=[];
 try{while(true){const {value,done}=await reader.read();if(done)break;size+=value.byteLength;check(size<=limit,'附件超过当前配置的大小上限');chunks.push(Buffer.from(value));}}finally{await reader.cancel().catch(()=>{});}
 return {name:String(r.filename||r.title||r.id).replace(/[\x00-\x1f\x7f/\\]/g,'_').slice(0,200),mime:String(r.mime||'application/octet-stream'),data:Buffer.concat(chunks).toString('base64')};
}
const folderFields='id,parent_id,title,updated_time,encryption_applied,is_shared,deleted_time';
const orderFields=['title','created_time','updated_time'];
function noteQuery(o){return {fields,limit:50,page:page(o.page),order_by:orderFields.includes(o.sort)?o.sort:'updated_time',order_dir:o.dir==='ASC'?'ASC':'DESC'};}
function plainNote(n){check(n&&!n.encryption_applied&&!n.is_locked&&!n.is_shared&&!n.is_conflict&&(!n.markup_language||n.markup_language===1),'此笔记加密、锁定、共享、冲突或非 Markdown，不能执行此操作');}
async function destination(t,folder){check(id(folder),'请选择有效笔记本');const f=await japi(t,'GET','/folders/'+folder,{fields:folderFields});check(!f.encryption_applied&&!f.is_shared&&!f.deleted_time,'目标笔记本不可编辑');return f;}
function historyDir(t,n){check(id(n),'笔记 ID 无效');return path.join(profile(t),'.ipsync-history',n);}
function snapshot(t,n){
 plainNote(n);if(Buffer.byteLength(n.body||'')>400000)throw Error('笔记过大，无法安全保存历史');
 const dir=historyDir(t,n.id);fs.mkdirSync(dir,{recursive:true,mode:0o700});
 const names=fs.readdirSync(dir).filter(x=>/^\d{13}-[a-f0-9]{12}\.json$/.test(x)).sort();
 const previous=names.at(-1);if(previous){const old=JSON.parse(fs.readFileSync(path.join(dir,previous),'utf8'));if(old.title===n.title&&old.body===n.body)return;}
 const name=Date.now()+'-'+crypto.randomBytes(6).toString('hex')+'.json';fs.writeFileSync(path.join(dir,name),JSON.stringify({title:n.title,body:n.body||'',updated_time:n.updated_time,saved_at:Date.now()}),{mode:0o600,flag:'wx'});
 for(const old of names.slice(0,Math.max(0,names.length-19)))fs.unlinkSync(path.join(dir,old));
}
function historyList(t,n){const dir=historyDir(t,n);if(!fs.existsSync(dir))return [];return fs.readdirSync(dir).filter(x=>/^\d{13}-[a-f0-9]{12}\.json$/.test(x)).sort().reverse().map(key=>{const v=JSON.parse(fs.readFileSync(path.join(dir,key),'utf8'));return {key,title:v.title,saved_at:v.saved_at,updated_time:v.updated_time};});}
function historyRead(t,n,key){check(typeof key==='string'&&/^\d{13}-[a-f0-9]{12}\.json$/.test(key),'历史版本 ID 无效');return JSON.parse(fs.readFileSync(path.join(historyDir(t,n),key),'utf8'));}
function backupDir(t){check(mode(t),'无效同步目标');return path.join(root,'backups',t);}
function backups(t){const dir=backupDir(t);if(!fs.existsSync(dir))return [];return fs.readdirSync(dir).filter(x=>/^\d{13}-[a-f0-9]{12}\.jex$/.test(x)).sort().reverse().flatMap(name=>{const st=fs.lstatSync(path.join(dir,name));return st.isFile()?[{name,size:st.size,created:Number(name.slice(0,13))}]:[];});}
function startBackup(o){
 check(o.confirm===true&&o.target===state.active,'请确认备份及当前目标');check(!busy&&!stopping&&!queued,'组件正在操作，请稍后重试');
 const t=state.active,p=configured(t);check(p?.configured&&p.verified,'请先完成同步');check(backups(t).length<10,'已保留 10 份备份，请先下载并删除旧备份');
 busy=true;backupJob={target:t,running:true,error:'',name:null};
 serial(async()=>{let tmp;
  try{await stopApi();const dir=backupDir(t);fs.mkdirSync(dir,{recursive:true,mode:0o700});const name=Date.now()+'-'+crypto.randomBytes(6).toString('hex')+'.jex';tmp=path.join(dir,'.'+name+'.tmp.jex');
   await cli(t,['export',tmp,'--format','jex'],{timeout:1800000});check(fs.statSync(tmp).size>0,'备份为空');fs.renameSync(tmp,path.join(dir,name));backupJob={target:t,running:false,error:'',name};
  }catch(e){if(tmp)try{fs.unlinkSync(tmp);}catch{}backupJob={target:t,running:false,error:'备份失败，请检查组件日志',name:null};}finally{busy=false;}
 });return publicState();
}
async function handle(o){
 const a=o.action;
 if(a==='status')return publicState();
 if(a==='sync')return startSync(o);
 if(a==='backup')return startBackup(o);
 check(!busy,'正在同步，请稍后刷新');
 if(a==='test_connection'){
  check(mode(o.target)&&typeof o.url==='string'&&o.url.length<=2048,'同步地址无效');let url;try{url=new URL(o.url);}catch{throw Error('同步地址无效');}
  check(['https:','http:'].includes(url.protocol)&&!url.username&&!url.password&&!url.search&&!url.hash,'同步地址须为 HTTP(S)，不可含凭据或查询参数');check(url.protocol==='https:'||o.allowHttp===true,'请确认可信内网 HTTP');
  if(o.target==='webdav'){check(typeof o.username==='string'&&o.username.length<=500&&typeof o.password==='string'&&o.password.length<=4096,'账号或密码无效');const res=await fetch(url,{method:'PROPFIND',headers:{Depth:'0',Authorization:'Basic '+Buffer.from(o.username+':'+o.password).toString('base64')},redirect:'manual',signal:AbortSignal.timeout(15000)});await res.body?.cancel();check(res.status===207,'WebDAV PROPFIND 未成功（HTTP '+res.status+'），请核对完整目录及凭据');return {ok:true,message:'WebDAV 目录访问正常（未执行写入测试）'};}
  url=new URL(url.href.replace(/\/$/,'')+'/api/ping');const res=await fetch(url,{redirect:'manual',signal:AbortSignal.timeout(15000)});await res.body?.cancel();check(res.ok,'Joplin Server 无法访问（HTTP '+res.status+'）');return {ok:true,message:'Joplin Server 地址可访问（账号及密码仍需实际同步验证）'};
 }
 if(a==='configure')return configure(o);
 if(a==='select'){check(mode(o.target)&&configured(o.target)?.configured,'此目标尚未配置');await stopApi();state.active=o.target;lastError='';persist();return publicState();}
 const t=state.active;check(o.target===t,'同步目标已切换，请刷新页面');const p=activeProfile();
 if(a==='backup_list'){check(p.configured,'请先配置');return {items:backups(t)};}
 if(a==='backup_delete'){check(o.confirm===true&&typeof o.name==='string'&&/^\d{13}-[a-f0-9]{12}\.jex$/.test(o.name),'备份名称无效或未确认');fs.unlinkSync(path.join(backupDir(t),o.name));return {ok:true};}
 check(p.configured&&p.verified,'请先完成首次同步');
 if(a==='enable_edit'){check(o.confirm===true,'请先核对笔记并确认');p.editing=true;persist();return publicState();}
 if(a==='disable_edit'){p.editing=false;p.interval=0;p.nextSync=null;persist();return publicState();}
 if(a==='sync_settings'){check(p.editing&&o.confirm===true,'请先启用编辑并确认');check([0,1,5,10,30,60].includes(o.interval),'同步周期无效');p.interval=o.interval;p.nextSync=o.interval?Date.now()+(p.pending?30000:o.interval*60000):null;persist();return publicState();}
 if(a==='attachment_settings'){check([5,10,20].includes(o.mib),'附件限制无效');p.attachmentMiB=o.mib;persist();return publicState();}
 if(a==='favorite'){
  check(id(o.id),'笔记 ID 无效');const n=await japi(t,'GET','/notes/'+o.id,{fields,include_deleted:'1',include_conflicts:'1'});check(!n.deleted_time,'回收站笔记不能收藏');
  const set=new Set(p.favorites||[]);if(o.enabled===true){check(set.has(o.id)||set.size<100,'最多收藏 100 篇笔记');set.add(o.id);}else set.delete(o.id);p.favorites=[...set];persist();return publicState();
 }
 if(a==='folders')return japi(t,'GET','/folders',{fields:folderFields,limit:100,page:page(o.page)});
 if(a==='tag_list')return japi(t,'GET','/tags',{fields:'id,title',limit:100,page:page(o.page),order_by:'title',order_dir:'ASC'});
 if(a==='notes'){
  const q=noteQuery(o);
  if(o.filter==='favorites'){const ids=(p.favorites||[]).slice().reverse(),slice=ids.slice((q.page-1)*50,q.page*50),items=[];for(const x of slice){if(!id(x))continue;try{const n=await japi(t,'GET','/notes/'+x,{fields,include_deleted:'1',include_conflicts:'1'});if(n&&!n.deleted_time)items.push(n);}catch{}}return {items,has_more:ids.length>q.page*50};}
  if(o.filter==='trash'||o.filter==='conflicts'){
   const trash=o.filter==='trash',r=await japi(t,'GET','/notes',{...q,include_deleted:trash?'1':'0',include_conflicts:'1',order_by:trash?'deleted_time':'is_conflict',order_dir:'DESC'});
   const items=(r.items||[]).filter(n=>trash?!!n.deleted_time:!!n.is_conflict&&!n.deleted_time);return {items,has_more:!!r.has_more&&items.length===(r.items||[]).length&&items.length>0};
  }
  if(o.tag){check(id(o.tag),'标签 ID 无效');const r=await japi(t,'GET','/tags/'+o.tag+'/notes',q);return {...r,items:(r.items||[]).filter(n=>!n.deleted_time&&!n.is_conflict)};}
  if(o.query){check(typeof o.query==='string'&&o.query.length<=300,'搜索词过长');return japi(t,'GET','/search',{...q,query:o.query,type:'note'});}
  if(o.folder){check(id(o.folder),'笔记本 ID 无效');return japi(t,'GET','/folders/'+o.folder+'/notes',q);}
  return japi(t,'GET','/notes',q);
 }
 if(a==='note'){
  check(id(o.id),'笔记 ID 无效');const note=await japi(t,'GET','/notes/'+o.id,{fields:fullFields,include_deleted:'1',include_conflicts:'1'});
  return {...note,tags:await noteTags(t,o.id)};
 }
 if(a==='save'){
  const n=await checkedNote(t,p,o);const values={title:cleanTitle(o.title),body:cleanBody(o.body)};if(n.title!==values.title||n.body!==values.body)snapshot(t,n);const result=await japi(t,'PUT','/notes/'+o.id,{fields:fullFields},values);changed(p);return result;
 }
 if(a==='history'||a==='history_read'||a==='history_restore'){
  check(id(o.id),'笔记 ID 无效');const n=await japi(t,'GET','/notes/'+o.id,{fields:fullFields});plainNote(n);check(!n.deleted_time,'请先恢复笔记');
  if(a==='history')return {items:historyList(t,o.id)};
  const v=historyRead(t,o.id,o.key);if(a==='history_read')return v;
  await checkedNote(t,p,o);snapshot(t,n);const result=await japi(t,'PUT','/notes/'+o.id,{}, {title:cleanTitle(v.title),body:cleanBody(v.body)});changed(p);return result;
 }
 if(a==='duplicate'){
  const n=await checkedNote(t,p,o);await destination(t,n.parent_id);const tags=await noteTags(t,n.id);
  const result=await japi(t,'POST','/notes',{}, {title:cleanTitle((n.title||'').slice(0,990)+'（副本）'),body:cleanBody(n.body||''),parent_id:n.parent_id,is_todo:n.is_todo||0,todo_due:n.todo_due||0,todo_completed:n.todo_completed||0});changed(p);
  for(const tag of tags){check(id(tag.id),'无效标签');await japi(t,'POST','/tags/'+tag.id+'/notes',{}, {id:result.id});}
  return result;
 }
 if(a==='trash'||a==='restore'||a==='batch'){
  assertEditable(p);check(o.confirm===true,'请确认操作');
  const entries=a==='batch'?o.items:[{id:o.id,updated_time:o.updated_time}];
  check(Array.isArray(entries)&&entries.length>0&&entries.length<=50&&new Set(entries.map(x=>x.id)).size===entries.length,'批量项目无效');
  const op=a==='batch'?o.operation:a;check(['trash','restore','move'].includes(op),'操作无效');
  const loaded=[];for(const entry of entries){check(id(entry.id),'笔记 ID 无效');const n=await japi(t,'GET','/notes/'+entry.id,{fields:fullFields,include_deleted:'1',include_conflicts:'1'});plainNote(n);check(n.updated_time===entry.updated_time,'笔记已修改，请刷新');check(op==='restore'?!!n.deleted_time:!n.deleted_time,'笔记状态已变更');loaded.push(n);}
  let dest=null;if(op==='move'||op==='restore'&&o.folder)dest=await destination(t,o.folder);
  const plans=[];for(const n of loaded){let folder=dest?.id;if(op==='restore'&&!folder){const original=await destination(t,n.parent_id);folder=original.id;}plans.push({n,folder});}
  const done=[];for(const {n,folder} of plans){try{if(op==='trash'){snapshot(t,n);await japi(t,'DELETE','/notes/'+n.id,{permanent:'0'});}else await japi(t,'PUT','/notes/'+n.id,{},op==='restore'?{deleted_time:0,parent_id:folder}:{parent_id:folder});changed(p);done.push(n.id);}catch(e){return {ok:false,done,error:'操作部分完成：'+e.message};}}
  return {ok:true,done};
 }
 if(a==='folder_manage'){
  assertEditable(p);check(id(o.id),'笔记本 ID 无效');const f=await destination(t,o.id);check(f.updated_time===o.updated_time,'笔记本已更新，请刷新');
  let values;
  if(o.operation==='rename')values={title:cleanTitle(o.title)};
  else if(o.operation==='move'){let parent=o.parent||'';check(!parent||id(parent),'目标笔记本无效');const seen=new Set([f.id]);while(parent){check(!seen.has(parent),'不能移动到自身或子笔记本');seen.add(parent);const x=await destination(t,parent);parent=x.parent_id||'';check(seen.size<=1000,'笔记本层级过深');}values={parent_id:o.parent||''};}
  else throw Error('仅支持重命名和移动笔记本');
  const result=await japi(t,'PUT','/folders/'+f.id,{},values);changed(p);return result;
 }
 if(a==='resources'||a==='resource_file'){
  check(id(o.id),'笔记 ID 无效');const list=await resources(t,o.id);if(a==='resources')return {items:list};
  check(id(o.resource),'附件 ID 无效');const item=list.find(x=>x.id===o.resource);check(item,'附件不属于当前笔记');return readResource(t,item,attachmentLimit(p)*1024*1024);
 }
 if(a==='attach'){
  const n=await checkedNote(t,p,o),name=fileName(o.name),data=fileData(o.data,attachmentLimit(p)*1024*1024),label=name.replace(/[\[\]\\]/g,'_');
  check(Buffer.byteLength(n.body||'')+Buffer.byteLength(label)+70<=400000,'笔记内容过长');
  snapshot(t,n);const res=await addResource(t,name,data);changed(p);
  const prefix=/^image\/(png|jpeg|gif|webp)$/.test(res.mime||'')?'!':'';
  const result=await japi(t,'PUT','/notes/'+o.id,{fields:fullFields},{body:(n.body||'')+'\n\n'+prefix+'['+label+'](:/'+res.id+')\n'});changed(p);return result;
 }
 if(a==='tags'||a==='todo'||a==='move'){
  await checkedNote(t,p,o);let values;
  if(a==='tags'){check(Array.isArray(o.tags)&&o.tags.length<=100&&o.tags.every(x=>typeof x==='string'&&x.trim()&&x.length<=100&&!x.includes(',')),'标签格式无效');values={tags:o.tags.map(x=>x.trim()).join(',')};}
  if(a==='todo'){check(typeof o.todo==='boolean'&&typeof o.completed==='boolean','待办状态无效');values={is_todo:o.todo?1:0,todo_completed:o.todo&&o.completed?Date.now():0,...(Number.isSafeInteger(o.due)&&o.due>=0?{todo_due:o.todo?o.due:0}:{})};}
  if(a==='move'){check(id(o.folder),'目标笔记本无效');const dest=await japi(t,'GET','/folders/'+o.folder,{fields:'id,encryption_applied,is_shared,deleted_time'});check(!dest.encryption_applied&&!dest.is_shared&&!dest.deleted_time,'目标笔记本不可编辑');values={parent_id:o.folder};}
  const result=await japi(t,'PUT','/notes/'+o.id,{fields:fullFields},values);changed(p);return a==='tags'?{...result,tags:await noteTags(t,o.id)}:result;
 }
 if(a==='create'){
  assertEditable(p);check(id(o.folder),'请选择笔记本');const folder=await japi(t,'GET','/folders/'+o.folder,{fields:'id,encryption_applied,is_shared,deleted_time'});check(!folder.encryption_applied&&!folder.is_shared&&!folder.deleted_time,'加密、共享或已删除笔记本暂不支持编辑');
  const result=await japi(t,'POST','/notes',{fields:fullFields},{parent_id:o.folder,title:cleanTitle(o.title),body:o.body===undefined?'':cleanBody(o.body),is_todo:o.todo===true?1:0});changed(p);return result;
 }
 if(a==='create_folder'){
  assertEditable(p);const body={title:cleanTitle(o.title)};if(o.parent){check(id(o.parent),'父笔记本无效');const parent=await japi(t,'GET','/folders/'+o.parent,{fields:'id,encryption_applied,is_shared,deleted_time'});check(!parent.encryption_applied&&!parent.is_shared&&!parent.deleted_time,'加密、共享或已删除笔记本暂不支持编辑');body.parent_id=o.parent;}
  const result=await japi(t,'POST','/folders',{},body);changed(p);return result;
 }
 throw new Error('不支持的操作');
}
const server=http.createServer(async(req,res)=>{
 res.setHeader('Content-Type','application/json; charset=utf-8');
 try{
  check(req.method==='POST'&&req.url==='/api','不支持的请求');
  let bytes=0,chunks=[];for await(const part of req){bytes+=part.length;check(bytes<=30*1024*1024,'请求过大');chunks.push(part);}
  const o=JSON.parse(Buffer.concat(chunks).toString('utf8'));check(o&&typeof o==='object'&&!Array.isArray(o),'请求格式无效');
  // Status must stay responsive during long sync. Queue writes and reads together.
  let result;if(o.action==='status'||o.action==='sync'||o.action==='backup')result=await handle(o);else{check(!busy,'正在同步，请稍后刷新');result=await serial(()=>handle(o));}
  res.end(JSON.stringify(result));
 }catch(e){res.statusCode=400;res.end(JSON.stringify({error:e.message||'Joplin 操作失败'}));}
});
if(fs.existsSync(socket)){check(fs.lstatSync(socket).isSocket(),'桥接路径不是 Unix socket');fs.unlinkSync(socket);}
server.listen(socket,()=>{fs.chmodSync(socket,0o600);console.log('IP Sync Joplin bridge ready');});
function shutdown(){if(stopping)return;stopping=true;clearInterval(ticker);server.close();if(child)child.kill('SIGTERM');process.exitCode=0;setTimeout(()=>process.exit(0),2000).unref();}
process.on('SIGTERM',shutdown);process.on('SIGINT',shutdown);
