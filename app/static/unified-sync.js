'use strict';
(()=>{
 const call=(action,args={})=>api('/api/unified-sync',{action,...args});
 const labels={archive:'压缩上传',oneway:'单向同步',twoway:'双向同步'};
 const kinds={local:'本地文件',server:'服务器',github:'GitHub',webdav:'WebDAV'};
 const states={waiting:'等待执行',running:'运行中',success:'已完成',conflict:'存在冲突',error:'执行失败'};
 let tab='archive',jobs=[],loading=false,connections=null,expanded=true;
 try{const saved=sessionStorage.getItem('ipsync.unifiedTab');if(Object.hasOwn(labels,saved))tab=saved;}catch(_){}
 function endpointText(e){const c=connections?.[e.service]?.find(x=>x.id===e.profile_id);return kinds[e.service]+' · '+(c?.label||e.profile_id)+(e.service==='github'?' · '+e.owner+'/'+e.repo+' @ '+e.branch:'')+' / '+e.path;}
 function render(){
  for(const b of document.querySelectorAll('[data-unified]')){b.classList.toggle('active',b.dataset.unified===tab);b.setAttribute('aria-expanded',String(b.dataset.unified===tab&&expanded));b.querySelector('span').textContent=b.dataset.unified===tab&&expanded?'▴':'▾';}
  $('unifiedActionsBar').hidden=!expanded;
  $('unifiedHint').textContent=tab==='archive'?'选择源文件或文件夹和目标压缩包，服务器使用 TAR.GZ，其余使用 ZIP；执行时不覆盖已有压缩包。':tab==='oneway'?'后台轮询源端变化并同步到目标端，默认不传递删除。':'根据双端内容基线判断变化方向；同时修改时保留两端并提示冲突。';
  const rows=jobs.filter(j=>j.mode===tab),mount=$('unifiedContent');mount.replaceChildren();$('unifiedSummary').textContent=rows.length+' 项任务';
  if(!rows.length){mount.append(el('p','暂无任务，点击「添加同步任务」开始。','muted'));return;}
  for(const j of rows){
   const card=el('article',undefined,'unifiedCard'),head=el('div',undefined,'unifiedCardHead'),title=el('strong',j.name),badge=el('span',j.mode!=='archive'&&!j.enabled&&j.state!=='running'?'已暂停':states[j.state]||j.state,'tag '+({success:'good',error:'bad',conflict:'warn',running:'busy'}[j.state]||''));head.append(title,badge);
   const route=el('div',undefined,'unifiedRoute'),a=el('div',undefined,'unifiedEndpoint'),b=el('div',undefined,'unifiedEndpoint');
   a.append(el('small',tab==='twoway'?'端 A':'源端','muted'),el('span',endpointText(j.a)+(j.selections?.length>1?' 等 '+j.selections.length+' 项':'')));b.append(el('small',tab==='twoway'?'端 B':'目标端','muted'),el('span',endpointText(j.b)));route.append(a,el('strong',tab==='twoway'?'⇄':'→','unifiedArrow'),b);
   const meta=el('p',(j.last?new Date(j.last*1000).toLocaleString()+' · ':'')+(tab==='archive'?'手动执行':j.interval+' 秒轮询')+' · '+(j.message||'')+(Number.isInteger(j.changed)?' · '+j.changed+' 个变更':''),'muted');
   const actions=el('div',undefined,'actions unifiedActions'),run=button('立即执行',async()=>{await call('run',{id:j.id});notice('任务已加入队列');await refresh();},'primary'),edit=button('编辑',()=>openEditor(j)),del=button('删除',async()=>{if(await uiConfirm('仅删除任务，不删除两端文件？',{title:'删除任务',confirmText:'删除',tone:'danger'})){await call('delete',{id:j.id,confirm:true});await refresh();}},'danger');
   for(const x of [run,edit,del])x.disabled=j.state==='running';actions.append(run,edit);
   if(tab!=='archive')actions.append(button(j.enabled?'暂停':'启用',async()=>{await call('toggle',{id:j.id,enabled:!j.enabled});await refresh();}));
   if(j.conflicts?.length){
    const conflict=el('p','冲突：'+j.conflicts.slice(0,8).join('、')+(j.conflicts.length>8?' 等 '+j.conflicts.length+' 项':''),'errorText');card.append(head,route,meta,conflict);
    for(const prefer of tab==='twoway'?['a','b']:['a']){
     const action=button('冲突采用 '+prefer.toUpperCase()+' 端',async()=>{if(await uiConfirm('将冲突文件按所选端内容覆盖对端。确认继续？',{title:'解决冲突',confirmText:'覆盖冲突文件',tone:'warning'})){await call('resolve',{id:j.id,prefer,confirm:true});await refresh();}});action.disabled=j.state==='running';actions.append(action);
    }
   }else card.append(head,route,meta);
   actions.append(del);card.append(actions);mount.append(card);
  }
 }
 async function refresh(){
  if(loading)return;loading=true;
  try{const result=await call('list');jobs=result.jobs||[];render();}finally{loading=false;}
 }
 function selectField(label,options,value){
  const w=el('label',undefined,'field'),i=el('select');w.append(el('span',label),i);
  for(const [v,t] of options){const o=el('option',t);o.value=v;i.append(o);}if(value!=null)i.value=value;return {w,i};
 }
 async function openEditor(existing=null){
  connections=await call('connections');
  const mode=existing?.mode||tab,{d,body,footer}=editorModal(existing?'编辑'+labels[mode]:'新建'+labels[mode],'使用已保存的连接，无需重复填写认证信息。');d.classList.add('unifiedDialog');
  const name=editorField('任务名称','text',existing?.name||''),type=selectField('对象类型',[['file','文件'],['directory','文件夹']],existing?.directory?'directory':'file');
  const top=el('div',undefined,'unifiedFormGrid');top.append(name.w,type.w);body.append(top);
  function endpoint(title,old,side){
   const card=el('section',undefined,'unifiedEndpointForm'),service=selectField('存储类型',Object.entries(kinds),old?.service||'local'),profile=selectField('已配置连接',[],old?.profile_id),path=editorField(side==='b'&&mode==='archive'?'目标压缩包路径':'文件 / 文件夹路径','text',old?.path||'');
   let selected=side==='a'?(existing?.selections||[]):[];
   const owner=editorField('GitHub 所有者','text',old?.owner||''),repo=editorField('仓库','text',old?.repo||''),branch=editorField('分支','text',old?.branch||'main');
   const gh=el('div',undefined,'unifiedFormGrid unifiedGitHub'),grid=el('div',undefined,'unifiedFormGrid'),hint=el('small','','muted'),pathRow=el('div',undefined,'unifiedPathRow');
   gh.append(owner.w,repo.w,branch.w);grid.append(service.w,profile.w);pathRow.append(path.w,button('浏览',browse));card.append(el('h3',title),grid,gh,pathRow,hint);
   function fillProfile(reset){const c=connections[service.i.value]?.find(x=>x.id===profile.i.value);gh.hidden=service.i.value!=='github';hint.textContent=c?.root?'根目录：'+c.root:'路径相对于已配置连接的根目录';if(reset&&c&&service.i.value==='github'){owner.i.value=c.owner||'';repo.i.value=c.repo||'';branch.i.value=c.branch||'main';}}
   function fill(reset){profile.i.replaceChildren();for(const c of connections[service.i.value]||[]){const o=el('option',c.label);o.value=c.id;profile.i.append(o);}if(!reset&&old?.profile_id)profile.i.value=old.profile_id;fillProfile(reset||!old);}
   service.i.addEventListener('change',()=>{path.i.value='';selected=[];fill(true);});profile.i.addEventListener('change',()=>{selected=[];path.i.value='';fillProfile(true);});path.i.addEventListener('input',()=>{selected=[];});fill(false);
   function read(){return {service:service.i.value,profile_id:profile.i.value,path:path.i.value.trim(),...(service.i.value==='github'?{owner:owner.i.value.trim(),repo:repo.i.value.trim(),branch:branch.i.value.trim()}: {})};}
   async function browse(){
    const {d:pd,body:pb,footer:pf}=editorModal('选择文件及目录',title);pd.classList.add('unifiedPicker');
    const toolbar=el('div',undefined,'unifiedPickerToolbar'),address=el('input'),wrap=el('div',undefined,'fmTableWrap'),table=el('table',undefined,'fmTable'),head=el('thead'),rows=el('tbody'),summary=el('span','','muted');
    const chosen=new Map(),history=[''];let pos=0,folder='',serial=0,entries=[];
    const targetArchive=side==='b'&&mode==='archive',multi=side==='a'&&!existing,directory=type.i.value==='directory'&&!targetArchive;
    for(const x of selected)chosen.set(x.path,x);
    address.placeholder='输入相对路径，回车打开';address.setAttribute('aria-label','当前路径');
    const all=el('input');all.type='checkbox';all.setAttribute('aria-label','全选当前目录');
    const tr=el('tr'),th=el('th');th.append(all);tr.append(th);for(const t of ['文件名称','大小','修改时间'])tr.append(el('th',t));head.append(tr);table.append(head,rows);wrap.append(table);
    function allowed(x){return !targetArchive&&(multi||x.directory===directory);}
    function size(n){return Number.isFinite(n)?(n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'):'—';}
    function draw(){rows.replaceChildren();for(const x of entries){const row=el('tr'),cell=el('td'),c=el('input');c.type='checkbox';c.disabled=!allowed(x);c.checked=chosen.has(x.path);cell.append(c);const label=el('td',(x.directory?'📁 ':'📄 ')+x.name,'unifiedPickerName');row.append(cell,label,el('td',x.directory?'—':size(x.size)),el('td',x.modified?(typeof x.modified==='number'?new Date(x.modified*1000).toLocaleString():String(x.modified)):'—'));row.classList.toggle('selected',c.checked);c.onchange=()=>{if(c.checked){if(!multi)chosen.clear();chosen.set(x.path,{path:x.path,directory:x.directory});}else chosen.delete(x.path);draw();};row.onclick=e=>{if(e.target!==c&&!c.disabled){c.checked=!c.checked;c.onchange();}};row.ondblclick=()=>{if(x.directory)navigate(x.path).catch(fail);else if(allowed(x)&&!multi){chosen.clear();chosen.set(x.path,{path:x.path,directory:false});apply();}};rows.append(row);}const visible=entries.filter(allowed);all.disabled=!multi||!visible.length;all.checked=visible.length>0&&visible.every(x=>chosen.has(x.path));all.indeterminate=!all.checked&&visible.some(x=>chosen.has(x.path));summary.textContent='已选择 '+chosen.size+' 项';}
    all.onchange=()=>{for(const x of entries.filter(allowed)){if(all.checked)chosen.set(x.path,{path:x.path,directory:x.directory});else chosen.delete(x.path);}draw();};
    async function navigate(p,record=true){const seq=++serial;const r=await call('browse',{endpoint:{...read(),path:p}});if(seq!==serial||!pd.open)return;folder=p;address.value='/'+p;entries=(r.entries||[]).sort((a,b)=>Number(b.directory)-Number(a.directory)||a.name.localeCompare(b.name));if(record&&history[pos]!==p){history.splice(pos+1);history.push(p);pos=history.length-1;}back.disabled=pos===0;forward.disabled=pos===history.length-1;up.disabled=!folder;draw();}
    const back=button('←',async()=>{if(pos>0){await navigate(history[pos-1],false);pos--;back.disabled=pos===0;forward.disabled=false;}}),forward=button('→',async()=>{if(pos<history.length-1){await navigate(history[pos+1],false);pos++;forward.disabled=pos===history.length-1;back.disabled=false;}}),up=button('↑',()=>navigate(folder.split('/').slice(0,-1).join('/')));
    toolbar.append(back,forward,up,address,button('刷新',()=>navigate(folder,false)));address.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();navigate(address.value.replace(/^\/+|\/+$/g,'')).catch(fail);}});
    function apply(){if(!chosen.size){notice('请先选择文件或文件夹',true);return;}const values=[...chosen.values()];if(values.length>50){notice('最多选择50项',true);return;}selected=values;path.i.value=values[0].path;if(side==='a'&&values.length===1)type.i.value=values[0].directory?'directory':'file';hint.textContent=values.length>1?'已选择 '+values.length+' 项（'+values.map(x=>x.path).join('、')+'）':values[0].path;pd.close();}
    pb.append(toolbar,wrap);pf.append(summary,button('取消',()=>pd.close()));
    if(!targetArchive)pf.append(button('确认选择',apply,'primary'));
    if((directory||multi)&&!targetArchive)pf.append(button('选择当前目录',()=>{if(!folder){notice('请选择具体目录',true);return;}if(!multi)chosen.clear();chosen.set(folder,{path:folder,directory:true});apply();}));
    if(side==='b')pf.append(button('在此目录填写目标'+(targetArchive?'压缩包':'路径'),()=>{const suffix=targetArchive?(a.read().service==='server'?'.tar.gz':'.zip'):'';path.i.value=(folder?folder+'/':'')+(targetArchive?'新文件'+suffix:'');pd.close();path.i.focus();},'primary'));
    try{await navigate('');}catch(e){pd.close();throw e;}
   }
   return {card,read,selections:()=>selected};
  }
  const a=endpoint(mode==='twoway'?'同步端 A':'源端',existing?.a,'a'),b=endpoint(mode==='twoway'?'同步端 B':'目标端',existing?.b,'b'),ends=el('div',undefined,'unifiedEndpointGrid');ends.append(a.card,b.card);body.append(ends);
  const interval=editorField('扫描间隔（秒）','number',existing?.interval||5);interval.i.min='2';interval.i.max='86400';
  const initial=selectField('首次发现同名不同内容',[['safe','保留双方，提示冲突'],['a','采用 A / 源端'],...(mode==='twoway'?[['b','采用 B 端']]:[])],existing?.initial||'safe');
  const mirror=el('input'),enabled=el('input');mirror.type=enabled.type='checkbox';mirror.checked=!!existing?.mirror;enabled.checked=existing?.enabled??true;
  const checks=el('div',undefined,'unifiedFormGrid'),l1=el('label',undefined,'check'),l2=el('label',undefined,'check');l1.append(mirror,el('span','同步文件删除（慎用）'));l2.append(enabled,el('span','保存后启用后台监控'));checks.append(l1,l2);
  if(mode!=='archive'){const opts=el('div',undefined,'unifiedFormGrid');opts.append(interval.w,initial.w);body.append(opts,checks,el('p','GitHub 最短60秒，其余最短2秒；默认不删除文件。双向同时修改时不会自动覆盖。','muted'));}else body.append(el('p','压缩包使用新文件名；已存在的目标不会被覆盖。','muted'));
  const save=button('保存任务',async()=>{save.disabled=true;try{const job={name:name.i.value,mode,a:a.read(),b:b.read(),directory:type.i.value==='directory',interval:Number(interval.i.value),initial:initial.i.value,mirror:mirror.checked,enabled:enabled.checked};await ensureSaved();const choices=a.selections();if(mode==='archive'&&choices.length>1){job.selections=choices;await call('save',{id:existing?.id,job});}else if(!existing&&choices.length>1){const base=job.b.path.replace(/\/+$/,'');const drafts=choices.map(x=>({...job,name:job.name+' · '+x.path.split('/').pop(),a:{...job.a,path:x.path},b:{...job.b,path:(base?base+'/':'')+x.path.split('/').pop()},directory:x.directory}));await call('save_batch',{jobs:drafts});}else{job.selections=[];await call('save',{id:existing?.id,job});}d.close();await refresh();notice('任务已保存');}finally{save.disabled=false;}},'primary');footer.append(button('取消',()=>d.close()),save);
 }
 for(const b of document.querySelectorAll('[data-unified]'))b.addEventListener('click',()=>{expanded=tab!==b.dataset.unified||!expanded;tab=b.dataset.unified;try{sessionStorage.setItem('ipsync.unifiedTab',tab);}catch(_){}render();refresh().catch(fail);});
 on('unifiedAdd',()=>openEditor());
 window.ipUnified={show:async()=>{try{connections=await call('connections');await refresh();}catch(e){fail(e);}}};
 setInterval(()=>{if(activeView==='unifiedView')refresh().catch(()=>{});},3000);
 render();
})();
