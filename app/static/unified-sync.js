'use strict';
(()=>{
 const call=(action,args={})=>api('/api/unified-sync',{action,...args});
 const labels={archive:'压缩上传',oneway:'单向同步',twoway:'双向同步'};
 const kinds={local:'本地文件',server:'服务器',github:'GitHub',webdav:'WebDAV',netdisk:'网盘'};
 // Capabilities are based on actual saved connection protocol and transfer direction.
 function syncCapabilities(mode,protocols,directory,mirror,scheduled){
  const group=mode==='twoway'&&protocols.length>2,fanout=mode==='oneway'&&protocols.length>2,source=protocols[0],target=protocols[1],native=p=>p==='local'||p==='sftp',destinations=mode==='oneway'?protocols.slice(1):protocols,watched=mode==='oneway'?[source]:protocols;
  return {group,cloud:protocols.includes('netdisk'),remoteWatch:!scheduled&&watched.includes('sftp'),resume:destinations.includes('sftp'),
   delta:destinations.includes('sftp')||(source==='sftp'&&destinations.includes('local')),
   permissions:mode==='oneway'?native(source)&&destinations.some(native):protocols.filter(native).length>=2,
   workers:!group&&!fanout&&protocols.every(native),moves:!group&&!fanout&&directory&&mirror&&destinations.some(native),
   hooks:!group&&!fanout&&source==='sftp',deleteProtection:mirror,writeRate:destinations.some(p=>p!=='github')};
 }
 const states={waiting:'等待执行',running:'运行中',success:'已完成',conflict:'存在冲突',error:'执行失败',blocked:'删除保护'};
 let tab=unifiedViewRoutes[activeView]||'archive',jobs=[],loading=null,connections=null,groupCatalog={};
 const groupFilters={};let dragMode=null,reordering=false;
 try{const saved=sessionRead('unifiedTab');if(!unifiedViewRoutes[activeView]&&Object.hasOwn(labels,saved))tab=saved;}catch(_){}
 function endpointIdentity(e){const c=connections?.[e.service]?.find(x=>x.id===e.profile_id),category=fmDisplayService(e.service,c),choice=fmSpaceOptions(connections,category).find(x=>x.service===e.service&&x.c.id===e.profile_id);return kinds[category]+' · '+(choice?.label||c?.label||e.profile_id)+(e.service==='github'?' · '+e.owner+'/'+e.repo+' @ '+e.branch:'');}
 function endpointText(e){return endpointIdentity(e)+' / '+e.path;}
 function taskPanel(expanded,remember=false){
  setModuleExpanded('unifiedTaskManage','unifiedActionsBar',expanded);
  if(remember)uiRemember('panel.tasks.unified.'+tab,expanded);
 }
 function taskOrder(mode){return jobs.filter(j=>j.mode===mode).map(j=>j.id);}
 function showTaskOnPage(mode,id,focus=false){
  if(tab!==mode)return;
  const root=$('unifiedContent'),cards=[...root.querySelectorAll('.unifiedCard')],index=cards.findIndex(x=>x.dataset.taskId===id);
  if(index<0)return;const state=getSharedPageState(root.dataset.pageKey);state.page=Math.floor(index/state.size)+1;paginateRendered(root);
  if(focus)cards[index].querySelector('.taskDragHandle')?.focus({preventScroll:true});
 }
 async function moveUnifiedTask(mode,id,target,before,expected,focus=false){
  if(reordering||id===target||!expected.includes(id)||!expected.includes(target))return;
  const order=expected.filter(x=>x!==id),pos=order.indexOf(target);order.splice(pos+(before?0:1),0,id);
  if(order.every((x,i)=>x===expected[i]))return;
  reordering=true;
  try{await call('reorder',{mode,order,expected});if(loading)await loading;connections=connections||await call('connections');const result=await call('list');jobs=result.jobs||[];groupCatalog=result.groups||groupCatalog;}
  catch(e){fail(e);try{const result=await call('list');jobs=result.jobs||[];}catch(_){}}
  finally{reordering=false;render();}
  if(focus)showTaskOnPage(mode,id,true);
 }
 function unifiedDragHandle(root,card,j,rows){
  const handle=el('button',undefined,'taskDragHandle unifiedDragHandle');handle.type='button';handle.title='拖动排序，或按上下方向键移动';handle.setAttribute('aria-label','排序：'+j.name);handle.setAttribute('aria-keyshortcuts','ArrowUp ArrowDown');handle.disabled=rows.length<2;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');for(const x of [9,15])for(const y of [5,12,19]){const dot=document.createElementNS(svg.namespaceURI,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r','1.7');svg.append(dot);}handle.append(svg);
  let drag=null;
  function clear(){for(const row of root.children)row.classList.remove('taskDropBefore','taskDropAfter');card.classList.remove('taskDragging');}
  function mark(x,y){
   if(!drag)return;clear();card.classList.add('taskDragging');
   const others=[...root.querySelectorAll('.unifiedCard:not([hidden])')].filter(row=>row!==card);
   if(!others.length)return;
   let target=document.elementFromPoint(x,y)?.closest('.unifiedCard');if(!others.includes(target)){
    const distance=row=>{const r=row.getBoundingClientRect();return Math.hypot(Math.max(r.left-x,0,x-r.right),Math.max(r.top-y,0,y-r.bottom));};
    target=others.sort((a,b)=>distance(a)-distance(b))[0];
   }
   const r=target.getBoundingClientRect(),columns=getComputedStyle(root).gridTemplateColumns.trim().split(/\s+/).length;
   const before=columns>1&&y>=r.top&&y<=r.bottom?x<r.left+r.width/2:y<r.top+r.height/2;
   drag.target=target.dataset.taskId;drag.before=before;target.classList.add(before?'taskDropBefore':'taskDropAfter');
  }
  function finish(e,apply){if(!drag||e.pointerId!==drag.pointer)return;const d=drag;if(apply&&d.started)mark(e.clientX,e.clientY);drag=null;dragMode=null;clear();handle.removeAttribute('aria-pressed');if(handle.hasPointerCapture(e.pointerId))handle.releasePointerCapture(e.pointerId);if(apply&&d.started&&d.target&&card.isConnected)moveUnifiedTask(j.mode,j.id,d.target,d.before,d.expected);else render();}
  handle.onpointerdown=e=>{if(handle.disabled||reordering||drag||e.button!==0||!e.isPrimary)return;e.preventDefault();drag={pointer:e.pointerId,x:e.clientX,y:e.clientY,expected:taskOrder(j.mode),started:false};dragMode=j.mode;handle.setPointerCapture(e.pointerId);};
  handle.onpointermove=e=>{if(!drag||e.pointerId!==drag.pointer)return;if(!drag.started&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)return;drag.started=true;handle.setAttribute('aria-pressed','true');mark(e.clientX,e.clientY);};
  handle.onpointerup=e=>finish(e,true);handle.onpointercancel=e=>finish(e,false);handle.onlostpointercapture=e=>finish(e,false);
  handle.onkeydown=e=>{if(!['ArrowUp','ArrowDown'].includes(e.key)||reordering)return;e.preventDefault();const visible=rows.map(x=>x.id),idx=visible.indexOf(j.id),target=visible[idx+(e.key==='ArrowUp'?-1:1)];if(target)moveUnifiedTask(j.mode,j.id,target,e.key==='ArrowUp',taskOrder(j.mode),true);};
  return handle;
 }
 async function copyUnifiedTask(j){
  const result=await call('copy',{id:j.id});if(loading)await loading;await refresh();showTaskOnPage(j.mode,result.job.id);
  notice('已复制 '+result.job.name+'；副本保持停用，请编辑路径后启用');
 }
 function render(){
  if(dragMode===tab||reordering)return;
  $('unifiedTaskOverview').title='刷新'+labels[tab]+'任务配置与状态';
  $('unifiedAdd').textContent='＋ 添加'+labels[tab]+'任务';
  taskPanel(uiPreference('panel.tasks.unified.'+tab,false)===true);
  $('unifiedParallel').hidden=false;
  $('unifiedHint').textContent=tab==='archive'?'SFTP/SSH 源端直接压缩 TAR.GZ；FTP 流式 TAR.GZ；其他源端流式 ZIP。压缩后直接中转上传。':tab==='oneway'?'智能监听与按需检查；开启增量同步时保留目标端已删除的源文件。':'根据双端内容基线判断变化方向；同时修改时保留两端并提示冲突。';
  const allJobs=jobs.filter(j=>j.mode===tab),groupFilter=taskGroupFilter('unified',allJobs,render),rows=allJobs.filter(j=>taskGroupMatches(j,groupFilter)),mount=$('unifiedContent');
  groupFilters[tab]=groupFilter;mount.dataset.pageKey='unifiedContent.'+tab;mount.replaceChildren();
  if(!rows.length){mount.append(el('p','暂无任务，展开「任务管理」后点击「添加'+labels[tab]+'任务」开始。','muted'));paginateRendered(mount);return;}
  for(const j of rows){
   const card=el('article',undefined,'unifiedCard'),head=el('div',undefined,'unifiedCardHead'),title=el('strong',j.name),presentation=unifiedTaskPresentation(j,states),running=j.state==='running',pending=!!j.copy_pending;
   card.dataset.taskId=j.id;title.title=j.name;
   const badgeClass='tag taskStatusBadge '+(pending?'warn':({success:'good',error:'bad',conflict:'warn',blocked:'warn',running:'busy'}[j.state]||'')),badge=presentation.failed&&!pending?button(presentation.label,()=>openTaskError(j),badgeClass+' taskErrorBadge'):el('span',pending?'待配置':j.stopping?'停止中':presentation.label,badgeClass);
   if(presentation.failed&&!pending){badge.title='查看最近错误详情';badge.setAttribute('aria-label',presentation.label+'，查看最近错误详情');}
   const headContent=el('div',undefined,'unifiedCardHeadContent'),identity=el('div',undefined,'taskIdentity unifiedIdentity'),caption=el('div',undefined,'unifiedIdentityText'),icon=el('span',tab==='archive'?'⇧':tab==='oneway'?'→':'⇄','taskIcon');
   caption.append(title,badge);identity.append(icon,caption);headContent.append(identity);
   const headTools=el('div',undefined,'unifiedHeadTools'),copyDelete=el('div',undefined,'unifiedCopyDelete');headTools.setAttribute('data-no-help','');headTools.append(unifiedDragHandle(mount,card,j,rows),copyDelete);head.append(headContent,headTools);
   const switchRow=el('div',undefined,'actions taskCardHeadActions unifiedSwitchRow'),toggle=el('label',undefined,'check unifiedTaskSwitch'),enabled=el('input');
   switchRow.setAttribute('data-no-help','');enabled.type='checkbox';enabled.setAttribute('role','switch');enabled.setAttribute('aria-label',j.name+' 启用任务');enabled.checked=j.enabled||running;enabled.disabled=!!j.stopping||pending;toggle.append(enabled,el('span',j.stopping?'停止中':j.enabled?'已启用':running?'临时执行':'已停用'));switchRow.append(toggle);headContent.append(switchRow);
   enabled.onchange=async()=>{enabled.disabled=true;try{await call('toggle',{id:j.id,enabled:enabled.checked});if(loading)await loading;await refresh();}catch(e){enabled.checked=j.enabled||running;enabled.disabled=!!j.stopping||pending;fail(e);}};
   const route=el('div',undefined,'unifiedRoute'),a=el('div',undefined,'unifiedEndpoint'),b=el('div',undefined,'unifiedEndpoint');
   function endpoint(box,label,e,suffix='',full=endpointText(e)+suffix){
    const heading=el('div',undefined,'unifiedEndpointLabel'),caption=el('small',label),name=el('strong',endpointIdentity(e)),path=el('span',e.path+suffix,'unifiedEndpointPath');
    name.title=name.textContent;path.title=full;heading.append(caption,name);box.append(heading,path);
   }
   const extra=[...(j.extra_targets||[]),...(j.extra_peers||[])],targets=[endpointText(j.b),...extra.map(endpointText)];
   endpoint(a,tab==='twoway'?'端 A':'源端',j.a,j.selections?.length>1?' 等 '+j.selections.length+' 项':'');
   endpoint(b,tab==='twoway'?'端 B':'目标端',j.b,extra.length?' 等 '+targets.length+' 端':'',targets.join('\n'));
   route.append(a,el('strong',tab==='twoway'?'⇄':'→','unifiedArrow'),b);
   const timing=el('div',undefined,'unifiedTiming');
   for(const [label,stamp] of [['最近',j.last],['下次',j.next_plan]]){const time=el('span',undefined,'unifiedTimeItem'),value=el('b',stamp?new Date(stamp*1000).toLocaleString():'—');time.append(el('small',label),value);time.title=label+' '+value.textContent;timing.append(time);}
   const summary=[tab==='archive'?(j.archive_mode==='separate'?'分别压缩':'合并压缩'):tab==='oneway'?(j.mirror?'同步删除':'增量同步'):'双向同步'];
   if(pending)summary.push('编辑副本，调整重叠路径后启用');
   else if(j.stopping)summary.push('正在停止');
   else if(j.delete_guard)summary.push('删除保护 '+j.delete_guard.count+' 项待确认');
   else if(j.conflicts?.length)summary.push(j.conflicts.length+' 项冲突');
   else if(running&&j.archive_progress){const p=j.archive_progress;summary.push(p.stage+' '+p.index+'/'+p.count+(p.item?' · '+p.item.split('/').pop():''));if(p.average_bps>0&&p.stage.includes('上传'))summary.push((p.average_bps/1048576).toFixed(2)+' MiB/s');}
   else if(running&&j.sync_progress){const p=j.sync_progress;summary.push(p.stage+(p.total>0?' '+Math.min(100,100*p.done/p.total).toFixed(0)+'%':''));}
   else if(presentation.message)summary.push(presentation.message);
   else if(Number.isInteger(j.changed))summary.push(j.changed+' 个变更');
   if(!running&&j.mode!=='archive'&&j.audit_remaining>0)summary.push('分批校验剩余 '+j.audit_remaining+' 项');
   const meta=el('p',summary.join(' · '),'muted unifiedMeta');meta.title=[j.message, j.conflicts?.length?'冲突：'+j.conflicts.join('、'):'',j.watch_status?Object.entries(j.watch_status).map(([k,v])=>k.toUpperCase()+' 端：'+v).join(' · '):''].filter(Boolean).join('\n')||meta.textContent;
   const core=el('div',undefined,'unifiedCardCore'),status=el('div',undefined,'unifiedCardStatus');status.append(timing,meta);core.append(route,status);
   const actions=el('div',undefined,'actions unifiedActions'),run=running?button(j.stopping?'停止中':'停止',async()=>{await call('toggle',{id:j.id,enabled:false});if(loading)await loading;await refresh();},'danger'):button(j.transfer_paused&&!j.delete_guard?'继续本轮同步':'立即执行',async()=>{await call(j.transfer_paused&&!j.delete_guard?'continue_transfer':j.mode!=='archive'?'run_incremental':'run',{id:j.id});notice('任务已加入队列');await refresh();},'primary'),edit=button('编辑',()=>openEditor(j)),copy=button('复制',()=>copyUnifiedTask(j)),del=button('删除',async()=>{if(await uiConfirm('仅删除任务，不删除两端文件？',{title:'删除任务',confirmText:'删除',tone:'danger'})){await call('delete',{id:j.id,confirm:true});await refresh();}},'danger');
   actions.setAttribute('data-no-help','');run.disabled=pending||!!j.stopping;edit.disabled=del.disabled=running;copyDelete.append(copy,del);actions.append(run,edit);
   if(tab==='archive')actions.append(button('备份历史',()=>openHistory(j)),button('执行记录',()=>openExecutionHistory(j)));
   else{actions.append(j.delete_guard?button('删除计划',()=>openDeletePlan(j)):button('传输队列',()=>openSyncQueue(j)),button('同步管理',()=>openSyncManagement(j)));}
   if(pending)for(const btn of [...actions.children].slice(2))btn.disabled=true;
   card.append(head,core,actions);mount.append(card);
  }
  paginateRendered(mount);
 }
 async function openTaskError(j){
  const {d,body,footer}=editorModal('任务错误详情',j.name+' · '+conciseTaskError(j.message),false,'archiveHistoryDialog');
  body.append(el('pre',j.message||'暂无详细错误信息，请查看运行日志。','taskErrorDetail'));footer.append(button('完成',()=>d.close(),'primary'));
 }
 async function openSyncQueue(j){
  const {d,body,footer}=editorModal('同步传输队列','当前或最近一轮同步的文件传输记录，最多显示200项；程序重启后清空。',false,'archiveHistoryDialog');
  const draw=async()=>{const data=await call('sync_queue',{id:j.id});if(!d.open)return;body.replaceChildren();const n=data.counts,p=data.progress;
   body.append(el('p','等待 '+n.waiting+' · 传输 '+n.running+' · 成功 '+n.success+' · 失败 '+n.error,'muted'));
   if(p)body.append(el('p',p.stage+' · '+p.path+(p.total?' · '+(100*p.done/p.total).toFixed(1)+'%':'')+(p.average_bps?' · '+(p.average_bps/1048576).toFixed(2)+' MiB/s':'')));
   const names={waiting:'等待',running:'传输中',success:'成功',error:'失败'};for(const r of data.rows){const row=el('section',undefined,'taskConfigCard');row.append(el('strong',names[r.state]+' · '+(r.path||'单文件')),el('p',r.error||new Date(r.time*1000).toLocaleString(),'muted'));body.append(row);}
  };
  footer.append(button('刷新',draw),button('文件级同步明细',()=>{d.close();return openFileDetails(j);}),button('完成',()=>d.close(),'primary'));if(j.state==='running')footer.prepend(button('暂停本轮传输',()=>stopTransfer(j,d),'danger'));await draw();
 }

 async function stopTransfer(j,d){
  if(!await uiConfirm('安全结束本轮同步并暂停后续调度？已完成文件保留；点击继续本轮同步时重新检查，SFTP可续传，其他协议可能需重传当前文件。',{title:'暂停本轮传输',confirmText:'确认暂停',tone:'warning'}))return;
  await call('stop_transfer',{id:j.id});d?.close();notice('已请求停止，等待当前网络操作退出');await refresh();
 }
 function syncRow(title,description){const row=el('section',undefined,'taskConfigCard');row.append(el('strong',title),el('p',description,'muted'));return row;}
 function syncPager(footer,draw){
  let page=1,pages=1;const info=el('span','','muted dialogPagerInfo'),prev=button('上一页',()=>draw(page-1)),next=button('下一页',()=>draw(page+1)),navigation=el('div',undefined,'dialogPagerButtons');
  navigation.append(prev,next);const pagerRow=el('div',undefined,'dialogPagerRow');pagerRow.append(info,navigation);footer.append(pagerRow);return data=>{page=data.page;pages=data.pages;info.textContent='共 '+data.total+' 项 · '+page+' / '+pages+' 页';prev.disabled=page<=1;next.disabled=page>=pages;};
 }
 async function openSyncManagement(j){
  const {d,body,footer}=editorModal('同步管理 · '+j.name,'文件级冲突处理、传输历史与连接健康检查。',false,'archiveHistoryDialog');
  const menu=el('div',undefined,'taskSettingTiles');
  const items=[['冲突管理中心',(j.conflicts?.length||0)+' 项待处理',()=>openConflictCenter(j),'↔'],['文件级同步明细','查询持久化记录及失败文件',()=>openFileDetails(j),'≡'],['同步健康检测','只读检查端点及保护空间',()=>openSyncHealth(j),'✓']];
  if(j.mode==='oneway'){if(j.extra_targets?.length)items.splice(0,1);items.unshift(['单向同步运行统计','各目标独立进度、成功率和重试',()=>openOnewayStats(j),'≡']);}
  if(j.mode!=='archive'&&j.state!=='running')items.push(['完整校验','重新读取各端全部文件内容',async()=>{await call('run',{id:j.id});notice('完整校验任务已加入队列');await refresh();},'✓']);
  items.push(['存储哨兵检测',(j.sentinel_sides?.length||0)+' 个已配置端',()=>openSentinels(j),'✓']);
  items.push(['传输队列','当前或最近一轮传输',()=>openSyncQueue(j),'≡'],['保护历史','查看与恢复备份副本',()=>openSyncHistory(j),'≡'],['执行历史','查看任务运行记录',()=>openExecutionHistory(j),'◷']);
  if((j.mode==='oneway'?[j.a]:[j.a,j.b,...(j.extra_peers||[]),...(j.mode==='oneway'?j.extra_targets||[]:[])]).some(x=>x.service==='server'&&connections?.server?.find(c=>c.id===x.profile_id)?.protocol==='sftp'))items.push(['监听诊断','SSH 监听组件及连接状态',()=>openWatchTools(j),'✓']);
  if(j.delete_guard)items.push(['删除计划',j.delete_guard.count+' 项待确认',()=>openDeletePlan(j),'!']);
  if(j.state==='running')items.push(['暂停本轮传输','安全结束并暂停后续调度',()=>stopTransfer(j,null),'■']);
  for(const [title,desc,open,icon] of items)menu.append(taskSettingButton(title,desc,()=>{d.close();return open();},icon));
  body.append(menu);footer.append(button('完成',()=>d.close(),'primary'));
 }
 async function openOnewayStats(j){
  const {d,body,footer}=editorModal('单向同步运行统计 · '+j.name,'累计执行、成功文件及逻辑传输量（不是网络实际流量）；多目标独立退避。',false,'archiveHistoryDialog');
  async function draw(){const r=await call('oneway_stats',{id:j.id});body.replaceChildren();for(const x of r.targets){const s=x.stats||{},row=syncRow(x.side.toUpperCase()+' 端 · '+endpointText(x.endpoint),(states[x.state]||x.state)+' · '+x.message);row.append(el('p','执行 '+(s.rounds||0)+' 次 · 成功 '+(s.successes||0)+' · 冲突 '+(s.conflicts||0)+' · 失败 '+(s.failures||0)+' · 已传输 '+(s.files||0)+' 文件 / '+((s.bytes||0)/1048576).toFixed(2)+' MiB','muted'),el('p','最近耗时 '+(s.elapsed??'—')+' 秒 · 上次成功 '+(s.last_success?new Date(s.last_success*1000).toLocaleString():'—')+(x.retry_at?' · 下次允许重试 '+new Date(x.retry_at*1000).toLocaleString():''),'muted'));
   if(x.conflict_count)row.append(el('p','冲突 '+x.conflict_count+' 项：'+x.conflicts.join('、')+(x.conflict_count>x.conflicts.length?'（仅展示前100项）':''),'errorText'));
   if(j.extra_targets?.length){const retry=button('立即重试此目标',async()=>{await call('fanout_retry',{id:j.id,target:x.key});notice('已加入队列');d.close();await refresh();});retry.disabled=j.state==='running';row.append(retry);
    if(x.conflict_count){const inspect=button('查看目标冲突',()=>openFanoutConflicts(j,x));inspect.disabled=j.state==='running';row.append(inspect);}}
   body.append(row);}}
  footer.append(button('刷新',draw),button('完成',()=>d.close(),'primary'));await draw();
 }
 async function openFanoutConflicts(j,target){
  const {d,body,footer}=editorModal(target.side.toUpperCase()+' 端冲突管理','只会向所选目标写入源端内容，操作前重新核对文件哈希。',false,'archiveHistoryDialog');
  async function draw(page=1){const r=await call('fanout_conflict_list',{id:j.id,target:target.key,page});body.replaceChildren();for(const path of r.items){const row=syncRow(path||'单文件','待处理冲突');row.append(button('查看与处理',()=>openFanoutConflict(j,target,path,()=>draw(page))));body.append(row);}if(!r.total)body.append(el('p','暂无待处理冲突','muted'));update(r);}
  const update=syncPager(footer,draw);footer.append(button('完成',()=>d.close(),'primary'));await draw();
 }
 async function openFanoutConflict(j,target,path,after){
  const detail=await call('fanout_conflict_detail',{id:j.id,target:target.key,path}),{d,body,footer}=editorModal('文件冲突 · '+path,'仅允许采用源端，覆盖前保存保护副本。',false,'archiveHistoryDialog');
  for(const x of detail.versions)body.append(syncRow(x.side.toUpperCase()+' 端 · '+x.path,x.exists?((x.size??0)+' 字节 · SHA256 '+x.digest):'文件不存在'));
  const diff=el('pre','','taskErrorDetail');diff.style.whiteSpace='pre-wrap';diff.style.overflowWrap='anywhere';body.append(button('查看文本差异',async()=>{const r=await call('fanout_conflict_detail',{id:j.id,target:target.key,path,compare:true});diff.textContent=r.token!==detail.token?'内容已变化，请重新查看':r.diff_error||r.diff||'无文本差异';}),diff);
  const resolve=button('采用源端',async()=>{if(!await uiConfirm('确认仅修复此目标的这个文件？覆盖前保存保护副本。',{title:'目标冲突处理',confirmText:'确认处理',tone:'warning'}))return;resolve.disabled=true;try{await call('fanout_conflict_apply',{id:j.id,target:target.key,path,token:detail.token,confirm:true});d.close();await after();await refresh();}finally{resolve.disabled=false;}},'primary');resolve.disabled=j.enabled||j.state==='running'||!detail.conflict||!detail.versions[0].exists;
  footer.append(button('关闭',()=>d.close()),resolve);
 }
 async function openDeletePlan(j){
  const g=j.delete_guard,{d,body,footer}=editorModal('删除计划 · '+j.name,'只允许批准当前完整计划；任意候选内容发生变化都需重新核对。',false,'archiveHistoryDialog');
  async function draw(page=1){const r=await call('delete_plan',{id:j.id,token:g.token,page});body.replaceChildren(el('p',g.reasons.join('、')+' · '+g.count+' 项 · '+(g.bytes/1048576).toFixed(2)+' MiB','errorText'));
   if(!r.total)body.append(el('p','旧版计划未保存文件明细，请重新执行扫描后再批准。','muted'));
   for(const x of r.items)body.append(syncRow(x.side.toUpperCase()+' 端 · '+(x.path||'单文件'),(x.kind==='directory'?'目录':'文件')+' · '+(x.size/1048576).toFixed(3)+' MiB'));
   approve.disabled=j.enabled||j.state==='running'||r.total!==g.count;update(r);
  }
  const update=syncPager(footer,draw),approve=button('核对后允许删除',async()=>{if(!await uiConfirm('确认批准当前 '+g.count+' 项删除？执行结束后任务仍暂停。',{title:'批量删除保护',confirmText:'允许本次删除',tone:'danger'}))return;approve.disabled=true;try{await call('approve_delete',{id:j.id,token:g.token,confirm:true});d.close();await refresh();}finally{approve.disabled=false;}},'danger');
  footer.append(approve,button('完成',()=>d.close(),'primary'));await draw();
 }
 async function openFileDetails(j){
  const {d,body,footer}=editorModal('文件级同步明细 · '+j.name,'记录已执行的文件操作、方向、结果和时间，保留期限跟随万物同源执行历史。',false,'archiveHistoryDialog');
  let failed=false;
  const states={waiting:'等待',running:'执行中',success:'成功',error:'失败'},opText=op=>({a:'A → B',b:'B → A','delete-a':'删除 A 端','delete-b':'删除 B 端','move-a':'A → B 重命名','move-b':'B → A 重命名','keep-both':'保留冲突副本'}[op]||op.toUpperCase());
  async function draw(page=1){const r=await call('sync_details',{id:j.id,page,failed});body.replaceChildren();if(!r.total)body.append(el('p','暂无记录','muted'));
   for(const x of r.rows){const row=syncRow((states[x.state]||x.state)+' · '+(x.path||'单文件'),opText(x.operation)+' · '+new Date(x.time*1000).toLocaleString()+(x.elapsed!=null?' · '+x.elapsed.toFixed(2)+' 秒':'')+(x.error?' · '+x.error:''));
    if(!j.extra_targets?.length&&x.state==='error'&&/^(?:[ab]|[a-f]-[a-f]|copy)$/.test(x.operation)){const retry=button('重试该文件',async()=>{if(!await uiConfirm('仅重新核对并重试此文件？不会自动处理删除或新冲突。',{title:'重试失败文件',confirmText:'确认重试',tone:'warning'}))return;retry.disabled=true;try{const result=await call('retry_file',{id:j.id,record:x.id,confirm:true});notice(result.message);await draw(page);}finally{retry.disabled=j.enabled||j.state==='running';}});retry.disabled=j.enabled||j.state==='running';retry.title='请暂停任务后重试';row.append(retry);}
    body.append(row);
   }update(r);
  }
  const filter=button('仅显示失败',()=>{failed=!failed;filter.textContent=failed?'显示全部':'仅显示失败';return draw(1);}),update=syncPager(footer,draw);footer.prepend(filter);footer.append(button('刷新',()=>draw(1)),button('完成',()=>d.close(),'primary'));await draw();
 }
 async function openConflictCenter(j){
  const {d,body,footer}=editorModal('冲突管理中心 · '+j.name,'逐文件核对各端版本，暂停任务后可以采用某一端或保留不同内容。',false,'archiveHistoryDialog');
  async function draw(page=1){const r=await call('conflict_list',{id:j.id,page});body.replaceChildren();
   if(!r.total)body.append(el('p','暂无待处理冲突','muted'));
   for(const path of r.items){const row=syncRow(path||'单文件','待核对各端内容');const inspect=button('查看与处理',()=>openConflictFile(j,path,()=>draw(page)));inspect.disabled=j.state==='running';row.append(inspect);body.append(row);}update(r);
  }
  const update=syncPager(footer,draw);footer.append(button('刷新',()=>draw(1)),button('完成',()=>d.close(),'primary'));await draw();
 }
 async function openConflictFile(j,path,after){
  const detail=await call('conflict_detail',{id:j.id,path}),{d,body,footer}=editorModal('文件冲突 · '+path,'操作前会重新核对全部版本哈希；不能直接采用缺失文件执行删除。',false,'archiveHistoryDialog');
  for(const x of detail.versions)body.append(syncRow(x.side.toUpperCase()+' 端 · '+x.path,x.exists?((x.size??0)+' 字节 · SHA256 '+x.digest):'文件不存在'));
  if(!detail.conflict)body.append(el('p','当前内容已不构成冲突，请重新执行任务核对。','muted'));
  const available=detail.versions.filter(x=>x.exists&&(j.mode!=='oneway'||x.side==='a'));
  if(available.length){
   const prefer=selectField('保留原文件名的版本',available.map(x=>[x.side,x.side.toUpperCase()+' 端']),available[0].side);
   const choice=selectField('处理方式',detail.keep_both&&j.mode==='twoway'?[['prefer','采用所选端'],['both','保留所有不同版本']]:[['prefer','采用所选端']],'prefer');body.append(prefer.w,choice.w);
   const save=button('确认处理',async()=>{if(!await uiConfirm(choice.i.value==='both'?'先将其他版本复制为冲突文件，校验后再统一原文件。':'覆盖前保存不同内容的保护副本，并统一原文件。',{title:'逐文件冲突处理',confirmText:'确认处理',tone:'warning'}))return;save.disabled=true;try{await call('conflict_apply',{id:j.id,path,token:detail.token,prefer:prefer.i.value,keep_both:choice.i.value==='both',confirm:true});d.close();await after();await refresh();}finally{save.disabled=false;}},'primary');save.disabled=j.enabled||j.state==='running'||!detail.conflict;footer.append(save);
  }
  const options=detail.versions.map(x=>[x.side,x.side.toUpperCase()+' 端']),first=selectField('比较端一',options,options[0][0]),second=selectField('比较端二',options,options[1][0]),diff=el('pre','','taskErrorDetail');
  diff.style.whiteSpace='pre-wrap';diff.style.overflowWrap='anywhere';
  body.append(first.w,second.w,button('查看文本差异',async()=>{const result=await call('conflict_detail',{id:j.id,path,compare:[first.i.value,second.i.value]});if(result.token!==detail.token){diff.textContent='内容已变化，请关闭并重新查看';return;}diff.textContent=result.diff_error||result.diff||'无文本差异';}),diff);
  footer.append(button('关闭',()=>d.close()));
 }
 async function openSentinels(j){
  const {d,body,footer}=editorModal('存储哨兵检测 · '+j.name,'在同步根目录（单文件任务为父目录）创建专属标识文件；不参与同步。',false,'archiveHistoryDialog');
  for(const [i,ep] of [j.a,j.b,...(j.extra_peers||[]),...(j.mode==='oneway'?j.extra_targets||[]:[])].entries()){const side='abcdef'[i];body.append(syncRow(side.toUpperCase()+' 端 · '+ep.path,j.sentinel_sides?.includes(side)?'已登记，运行前核对':'未登记'));}
  body.append(el('p','哨兵缺失或变化时禁止同步。仅在确认当前存储正确且挂载正常时初始化；不会覆盖已有哨兵。','muted'));
  const enroll=button('初始化未配置端',async()=>{if(!await uiConfirm('确认所有同步端均已正确挂载？将在各端创建唯一标识文件，不覆盖既有文件。',{title:'初始化存储哨兵',confirmText:'确认初始化',tone:'warning'}))return;enroll.disabled=true;try{await call('sentinel_enroll',{id:j.id,confirm:true});d.close();await refresh();}finally{enroll.disabled=j.enabled||j.state==='running';}},'primary');enroll.disabled=j.enabled||j.state==='running';footer.append(enroll,button('完成',()=>d.close()));
 }
 async function openSyncHealth(j){
  const {d,body,footer}=editorModal('同步健康检测 · '+j.name,'仅检查连通性、路径读取、挂载标识、监听状态及本地保护容量，不向任何存储写入探测文件。',false,'archiveHistoryDialog');
  const draw=async()=>{body.replaceChildren(el('p','正在检查各端…','muted'));const r=await call('sync_health',{id:j.id});body.replaceChildren(el('strong',r.ok?'只读健康检查通过':'发现需要处理的问题'));
   for(const x of r.endpoints)body.append(syncRow(x.side.toUpperCase()+' 端 · '+x.path,(x.ok?'正常':'异常')+' · '+x.message+' · '+(x.watch||'未监听')+' · '+x.write+(x.free!=null?' · 可用 '+(x.free/1073741824).toFixed(2)+' GiB':'')));
   const h=r.history;body.append(syncRow('保护历史空间',h.message||(h.ok?'正常':'容量不足')+' · 已用 '+(h.used/1048576).toFixed(1)+' MiB / '+(h.limit/1048576).toFixed(1)+' MiB'));
   if(r.last)body.append(el('p','最近执行：'+new Date(r.last*1000).toLocaleString()+' · '+(states[r.state]||r.state),'muted'));
  };
  footer.append(button('重新检测',draw),button('完成',()=>d.close(),'primary'));await draw();
 }
 async function openWatchTools(j){
  const {d,body,footer}=editorModal('远程监听诊断','检查 SSH 监听组件。Debian/Ubuntu 可一键安装；需要 root 或免密 sudo。',false,'archiveHistoryDialog');
  for(const [index,ep] of [j.a,j.b,...(j.extra_peers||[]),...(j.mode==='oneway'?j.extra_targets||[]:[])].entries()){
   const side='abcdef'[index];if(ep.service!=='server'||connections?.server?.find(c=>c.id===ep.profile_id)?.protocol!=='sftp'||(side==='b'&&j.mode==='oneway'))continue;
   const panel=el('section',undefined,'taskConfigCard'),msg=el('p',j.watch_status?.[side]||'尚未检查','muted'),actions=el('div',undefined,'actions');
   const check=button('检查组件',async()=>{check.disabled=true;try{msg.textContent=(await call('watch_check',{id:j.id,side})).message;}finally{check.disabled=false;}});
   const install=button('安装组件',async()=>{if(!await uiConfirm('将在 '+side.toUpperCase()+' 端服务器通过 apt 安装 inotify-tools，是否继续？',{title:'安装远程监听组件',confirmText:'确认安装',tone:'warning'}))return;install.disabled=true;try{msg.textContent=(await call('watch_install',{id:j.id,side,confirm:true})).message;}finally{install.disabled=false;}},'primary');install.disabled=j.enabled||j.state==='running';
   actions.append(check,install);panel.append(el('strong',side.toUpperCase()+' 端 · '+endpointText(ep)),msg,actions);body.append(panel);
  }
  footer.append(button('完成',()=>d.close(),'primary'));
 }
 // Same history shell as DNS: fixed header, scrollable data table, bottom pager.
 function historyShell(kind,title,subtitle,note){
  const d=el('dialog',undefined,'resultDialog historyResultDialog unifiedHistoryResult'),panel=el('section',undefined,'panel'),
   heading=el('div',undefined,'heading'),identity=el('div'),h=el('h2',title),badge=el('span',undefined,'pill'),sub=el('p',subtitle),
   controls=el('div',undefined,'actions'),close=button('关闭',()=>d.close()),scroll=el('div',undefined,'historyScroll unifiedHistoryScroll'),
   footer=el('div',undefined,'historyPager'),count=el('span','','muted'),nav=el('div',undefined,'actions'),hint=el('p',note,'muted historyNote');
  d.dataset.dialogKind='unified.history.'+kind;d.setAttribute('aria-label',title);scroll.setAttribute('aria-live','polite');
  badge.hidden=true;h.append(document.createTextNode(' '),badge);identity.append(h,sub);controls.append(close);heading.append(identity,controls);
  footer.append(count,nav);panel.append(heading,scroll,footer,hint);d.append(panel);
  d.addEventListener('close',()=>d.remove(),{once:true});document.body.append(d);d.showModal();
  return {d,scroll,count,nav,controls,close,badge,sub,hint,setBadge(value){badge.textContent=value;badge.hidden=!value;},addControl(btn){controls.insertBefore(btn,close);return btn;}};
 }
 function historyTable(headers,rows,extra=''){
  const table=el('table',undefined,'historyTable unifiedHistoryTable '+extra),cols=el('colgroup'),head=el('thead'),tr=el('tr'),body=el('tbody');
  for(const [text,cls] of headers.map(x=>Array.isArray(x)?x:[x,''])){cols.append(el('col'));const th=el('th',text,cls);th.scope='col';tr.append(th);}
  head.append(tr);table.append(cols,head,body);for(const row of rows)body.append(row);return table;
 }
 function historyCell(value,cls=''){
  const td=el('td',undefined,cls);td.append(value instanceof Node?value:document.createTextNode(String(value??'—')));return td;
 }
 function historyRow(...cells){const tr=el('tr');tr.append(...cells.map(x=>x instanceof HTMLTableCellElement?x:historyCell(x)));return tr;}
 function historyState(state,label){
  return el('span',label||({unchanged:'无变化',uploaded:'已上传',verified:'已完成',skipped:'已跳过',partial:'未完成'}[state]||states[state]||state||'—'),'tag '+(['success','unchanged','uploaded','verified'].includes(state)?'good':state==='error'?'bad':'warn'));
 }
 function historyNum(value){return historyCell(Number.isInteger(value)?value.toLocaleString('zh-CN'):'—','historyNumber');}
 function historySize(n){if(!Number.isFinite(n)||n<0)return '—';return n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(2)+' MB':n>=1024?(n/1024).toFixed(1)+' KB':n+' B';}
 function historyDate(n){return Number.isFinite(n)?fmt(n*1000):'—';}
 function historyNoteCell(text,error=false){
  const td=historyCell('', 'historyDetail unifiedHistoryDetail');td.append(el('div',text||'—',error?'errorText':'muted'));return td;
 }
 function historyActions(...buttons){const a=el('div',undefined,'actions unifiedHistoryActions');a.setAttribute('data-no-help','');a.append(...buttons);return historyCell(a,'unifiedHistoryActionCell');}
 function historyPager(shell,draw){
  let page=1,pages=1;
  const prev=button('上一页',()=>draw(page-1)),next=button('下一页',()=>draw(page+1));shell.nav.append(prev,next);
  const update=(p=page,n=pages,total=0)=>{page=p;pages=n;shell.count.textContent='共 '+total+' 条 · 第 '+page+' / '+pages+' 页';prev.disabled=page<=1;next.disabled=page>=pages;};
  return {update,disable(){prev.disabled=next.disabled=true;},get page(){return page;}};
 }
 async function openExecutionHistory(j){
  const shell=historyShell('execution','任务历史记录',j.name+' · '+labels[j.mode]+' · 执行记录','仅记录执行结果，普通无变化轮询不计入；清空历史不会删除备份、保护副本或实际文件。');
  const {d,scroll}=shell;let serial=0;
  const pager=historyPager(shell,draw),reload=shell.addControl(button('刷新',()=>draw(pager.page)));
  const clear=shell.addControl(button('清空历史',async()=>{
   if(!await uiConfirm('确定清空「'+j.name+'」的全部执行记录？不会删除任何备份文件或保护副本。',{title:'清空历史记录',confirmText:'清空历史',tone:'danger'}))return;
   clear.disabled=true;try{await call('execution_history_clear',{id:j.id,confirm:true});await draw(1);notice('执行历史已清空');}catch(e){if(d.open)clear.disabled=false;throw e;}
  },'danger'));
  if(j.mode==='archive')shell.addControl(button('备份历史',()=>{d.close();return openHistory(j);}));
  async function draw(p=1){
   const request=++serial;pager.disable();reload.disabled=clear.disabled=true;
   if(!scroll.children.length)scroll.append(el('p','正在读取历史记录…','empty'));
   try{
    const r=await call('execution_history',{id:j.id,page:p});if(!d.open||request!==serial)return;
    shell.setBadge('最近 '+r.retention_days+' 天');shell.sub.textContent=j.name+' · '+labels[j.mode]+' · 自动清理超过 '+r.retention_days+' 天的执行记录';
    const rows=r.records.map(row=>historyRow(historyCell(fmt(row.finished),'unifiedHistoryTime'),row.trigger==='manual'?'手动':'自动',historyState(row.result==='success'&&row.error?.includes('源文件变化警告')?'warning':row.result,row.result==='success'&&row.error?.includes('源文件变化警告')?'完成（有警告）':undefined),historyNum(row.changed),historyNoteCell(row.error||row.target,row.result==='error')));
    scroll.replaceChildren(rows.length?historyTable(['完成时间','执行方式','结果',[j.mode==='archive'?'上传数':'变更数','historyNumber'],'备注 / 执行说明'],rows,'unifiedExecutionTable'):el('p','暂无历史记录，下一次实际执行后自动记录。','empty'));
    pager.update(r.page,r.pages,r.total);clear.disabled=!r.total;
   }catch(e){if(d.open&&request===serial)scroll.replaceChildren(el('p','历史记录读取失败：'+e.message,'errorText empty'));}
   finally{if(d.open&&request===serial)reload.disabled=false;}
  }
  await draw();
 }
 async function openSyncHistory(j){
  const data=await call('sync_history',{id:j.id}),{d,body,footer}=editorModal('同步保护历史','历史版本、回收文件及冲突副本保存在 IP Sync 服务端。恢复前请暂停任务，只能恢复到不存在的文件。',false,'archiveHistoryDialog');
  body.append(el('p','共 '+data.total+' 项 · '+(data.bytes/1048576).toFixed(2)+' MiB · 显示最近 500 项','muted'));
  for(const r of data.history||[]){
   const row=el('section',undefined,'taskConfigCard'),reason={overwrite:'历史版本',delete:'回收文件',conflict:'冲突副本'}[r.reason];
   row.append(el('strong',reason+' · '+r.side.toUpperCase()+' 端 · '+(r.path||r.endpoint.path)),el('p',new Date(r.time*1000).toLocaleString()+' · '+(r.size/1048576).toFixed(2)+' MiB','muted'));
   const restore=button('恢复为新文件',async()=>{
    const x=editorModal('恢复文件','请选择目标端，输入相对同步目录（单文件任务为所在目录）的新路径。不会覆盖已有文件。');
    const side=selectField('恢复端','abcdef'.slice(0,2+(j.extra_peers?.length||0)+(j.mode==='oneway'?(j.extra_targets?.length||0):0)).split('').map(x=>[x,x.toUpperCase()+' 端']),r.side),path=editorField('新文件路径','text',(r.path||r.endpoint.path.split('/').pop())+'.restored');
    const done=button('完成',async()=>{done.disabled=true;try{await call('sync_history_restore',{id:j.id,record:r.id,side:side.i.value,path:path.i.value,confirm:true});x.d.close();notice('文件已恢复，请核对后再启用任务');}finally{done.disabled=false;}},'primary');
    x.body.append(side.w,path.w);x.footer.append(done);
   });restore.disabled=j.enabled||j.state==='running';row.append(restore);body.append(row);
  }
  const clear=button('清空保护历史',async()=>{if(await uiConfirm('永久清空本任务的历史、回收及冲突副本？此操作不可撤销。',{title:'清空保护历史',confirmText:'永久清空',tone:'danger'})){await call('sync_history_clear',{id:j.id,confirm:true});d.close();notice('保护历史已清空');}},'danger');clear.disabled=j.enabled||j.state==='running';footer.append(button('执行历史',()=>{d.close();return openExecutionHistory(j);}),clear,button('完成',()=>d.close(),'primary'));
 }
 function archiveRunCounts(item){
  const slots=Object.values(item.slot_results||{}),files=item.files||[];
  return {slots,files,ok:slots.length?slots.filter(x=>['verified','uploaded'].includes(x.state)).length:(item.uploaded??files.length),
   skipped:slots.length?slots.filter(x=>x.state==='skipped').length:(item.skipped??0),failed:slots.length?slots.filter(x=>x.state==='error').length:(item.failed??0),
   warnings:item.warning_count??(slots.length?slots.filter(x=>!!x.warning).length:files.filter(f=>!!f.warning).length),size:files.reduce((total,f)=>total+(Number(f.size)||0),0)};
 }
 async function openHistory(j){
  const shell=historyShell('archive','备份历史',j.name+' · 压缩上传','最近100次仍有记录的备份，已按保留规则清除的记录不再显示。点击备份明细查看各文件的上传结果。');
  const {d,scroll}=shell;let history=[],page=1,serial=0;const pageSize=10;
  const pager=historyPager(shell,draw),reload=shell.addControl(button('刷新',()=>load(page)));
  let total=0,busy=false;
  const clear=shell.addControl(button('清理历史',()=>openArchiveHistoryClear(j,total,async()=>load(1)),'danger'));clear.disabled=true;
  shell.addControl(button('执行记录',()=>{d.close();return openExecutionHistory(j);}));
  shell.setBadge('最近 100 次');
  function draw(p=1){
   const pages=Math.max(1,Math.ceil(history.length/pageSize));page=Math.max(1,Math.min(p,pages));
   const rows=history.slice((page-1)*pageSize,page*pageSize).map(item=>{
    const c=archiveRunCounts(item);
    return historyRow(historyCell(historyDate(item.time),'unifiedHistoryTime'),historyState(item.complete?(c.warnings?'warning':'success'):c.failed?'error':'partial',item.complete?(c.warnings?'完成（有警告）':'已完成'):c.failed?(c.ok?'部分失败':'执行失败'):'未完成'),
      historyCell(Number.isFinite(item.elapsed_seconds)?item.elapsed_seconds+' 秒':'—','historyNumber'),historyNum(c.ok),historyNum(c.skipped),historyNum(c.failed),historyCell(historySize(c.size),'historyNumber'),
      historyActions(button('备份明细',()=>openArchiveRunDetail(j,item,history,d,()=>load(page)))));
   });
   scroll.replaceChildren(rows.length?historyTable(['备份时间','结果',['耗时','historyNumber'],['完成','historyNumber'],['跳过','historyNumber'],['失败','historyNumber'],['大小','historyNumber'],'操作'],rows,'unifiedArchiveTable'):el('p','暂无备份记录','empty'));
   pager.update(page,pages,history.length);
  }
  async function load(p=1){
   const request=++serial;reload.disabled=clear.disabled=true;pager.disable();
   if(!scroll.children.length)scroll.append(el('p','正在读取备份历史…','empty'));
   try{const data=await call('archive_history',{id:j.id});if(!d.open||request!==serial)return;history=(data.history||[]).slice().reverse();total=data.total??history.length;busy=!!data.busy;
    shell.setBadge('共 '+total+' 次'+(total>100?' · 显示最近100次':''));clear.disabled=busy||!total;clear.title=busy?'任务执行或排队时不可清理':'清理本任务备份历史记录';draw(p);}
   catch(e){if(d.open&&request===serial)scroll.replaceChildren(el('p','备份历史读取失败：'+e.message,'errorText empty'));}
   finally{if(d.open&&request===serial)reload.disabled=false;}
  }
  await load();
 }
 function openArchiveHistoryClear(j,total,onDone){
  const {d,body,footer}=editorModal('清理备份历史','',false,'taskOptionDialog archiveHistoryClearDialog');
  const summary=el('section',undefined,'archiveClearSummary'),identity=el('div',undefined,'archiveClearIdentity'),count=el('div',undefined,'archiveClearCount');
  identity.append(el('small','当前备份任务'),el('strong',j.name));identity.lastChild.title=j.name;
  count.append(el('strong',Number(total).toLocaleString('zh-CN')),el('small','条历史记录'));
  summary.append(identity,count);
  const scope=el('section',undefined,'archiveClearScope'),heading=el('h3','清理范围'),choices=el('div',undefined,'archiveClearChoices');
  choices.setAttribute('role','radiogroup');choices.setAttribute('aria-label','清理范围');
  let days=30;
  for(const [value,label,sub] of [[7,'7 天','以前'],[30,'30 天','以前'],[90,'90 天','以前'],[0,'全部','历史记录']]){
   const tile=el('label',undefined,'archiveClearChoice'),radio=el('input');radio.type='radio';radio.name='archive-clear-days';radio.value=String(value);radio.checked=value===days;
   const text=el('span',undefined,'archiveClearChoiceText');text.append(el('strong',label),el('small',sub));tile.append(radio,text);
   radio.addEventListener('change',()=>{if(radio.checked)days=value;});choices.append(tile);
  }
  scope.append(heading,choices);
  const include=el('input');include.type='checkbox';const check=el('label',undefined,'archiveClearCheck'),checkText=el('span',undefined,'archiveClearCheckText');
  checkText.append(el('strong','同时清理失败及未完成记录'),el('small','默认保留，方便后续重试。'));check.append(checkText,include);
  const protection=el('div',undefined,'archiveClearProtection'),protectionText=el('div');
  protection.append(el('span','✓','archiveClearProtectionIcon'),protectionText);
  protectionText.append(el('strong','仅删除历史记录'),el('p','实际备份和源文件不会删除；待处理的保护记录始终保留。'));
  const caution=el('p','清理不可撤销，已移除记录将无法重试或自动清理对应备份。','archiveClearCaution');
  body.append(summary,scope,check,protection,caution);
  const clear=button('确认清理',async()=>{
   clear.disabled=true;
   try{
    const r=await call('archive_history_clear',{id:j.id,days,include_failed:include.checked,confirm:true});
    d.close();notice('已清理 '+r.cleared+' 条，保留 '+r.remaining+' 条'+(r.protected?'（含 '+r.protected+' 条待处理保护记录）':''));
    await onDone();
   }finally{if(d.open)clear.disabled=false;}
  },'danger');
  footer.append(button('取消',()=>d.close()),clear);
 }
 // A warning should not inflate every backup row. The popover escapes the
 // scrollable history table, and is also available on focus or touch.
 let warningHintSerial=0;
 function archiveWarningHint(label,warning){
  const wrap=el('span',undefined,'archiveWarningWrap'),trigger=el('button',label,'tag warn archiveWarningTrigger'),tip=el('div',String(warning),'archiveWarningPopover');
  trigger.type='button';trigger.setAttribute('data-no-help','');tip.id='archive-warning-'+(++warningHintSerial);tip.setAttribute('role','tooltip');
  trigger.setAttribute('aria-describedby',tip.id);wrap.append(trigger,tip);
  if(typeof tip.showPopover!=='function'){trigger.title=String(warning);tip.hidden=true;return wrap;}
  tip.setAttribute('popover','auto');trigger.setAttribute('aria-expanded','false');let timer;
  function close(){clearTimeout(timer);if(tip.matches(':popover-open'))tip.hidePopover();}
  function later(){clearTimeout(timer);timer=setTimeout(close,160);}
  function open(){
   clearTimeout(timer);if(!trigger.isConnected)return;
   if(!tip.matches(':popover-open'))tip.showPopover();
   const anchor=trigger.getBoundingClientRect(),w=tip.offsetWidth,h=tip.offsetHeight,margin=8;
   const left=Math.max(margin,Math.min(anchor.left,innerWidth-w-margin)),below=anchor.bottom+6;
   const top=below+h<=innerHeight-margin?below:Math.max(margin,anchor.top-h-6);
   tip.style.left=left+'px';tip.style.top=top+'px';
  }
  trigger.addEventListener('pointerenter',e=>{if(e.pointerType==='mouse'||e.pointerType==='pen')open();});
  trigger.addEventListener('pointerleave',later);trigger.addEventListener('focus',open);trigger.addEventListener('blur',later);
  trigger.addEventListener('click',open);
  tip.addEventListener('pointerenter',()=>clearTimeout(timer));tip.addEventListener('pointerleave',later);
  tip.addEventListener('toggle',()=>trigger.setAttribute('aria-expanded',String(tip.matches(':popover-open'))));
  return wrap;
 }
 function openArchiveRunDetail(j,item,history,parent,refreshParent){
  const shell=historyShell('archive-detail','备份明细',j.name+' · '+historyDate(item.time),
   '源文件清理 '+(item.source_removed??0)+' 个 · 保留 '+(item.source_retained??0)+' 个。失败项可单独重新压缩上传。');
  const {d,scroll}=shell;let page=1,working=true,activeSlot=null,timer=null,detailRequest=0,detailLoaded=false;const pager=historyPager(shell,draw),pageSize=12;
  d.addEventListener('close',()=>clearTimeout(timer),{once:true});
  const reload=shell.addControl(button('刷新',()=>reloadDetail()));
  async function reloadDetail(){
   clearTimeout(timer);const request=++detailRequest;reload.disabled=true;
   try{
    const data=await call('archive_history',{id:j.id});if(!d.open||request!==detailRequest)return;
    const latest=(data.history||[]).find(x=>x.stamp===item.stamp);
    if(!latest){notice('备份记录已变化，请刷新历史');d.close();if(refreshParent)await refreshParent();return;}
    const wasWorking=working&&detailLoaded;detailLoaded=true;working=!!data.busy;item=latest;
    const at=history.findIndex(x=>x.stamp===latest.stamp);if(at>=0)history[at]=latest;
    if(!working&&activeSlot!==null){const row=item.slot_results?.[String(activeSlot)];notice(row?.state==='error'?'重试失败：'+row.detail:'重试完成');activeSlot=null;}
    draw(page);
    if(working)timer=setTimeout(()=>reloadDetail().catch(fail),1200);
    else if(wasWorking){if(parent.open&&refreshParent)await refreshParent();await refresh();}
   }finally{if(d.open&&request===detailRequest)reload.disabled=false;}
  }
  async function retrySlot(key){
   if(working)return;
   working=true;activeSlot=key;reload.disabled=true;draw(page);
   try{await call('archive_retry_slot',{id:j.id,stamp:item.stamp,slot:key});notice('已加入重试队列');await reloadDetail();}
   catch(e){working=false;activeSlot=null;reload.disabled=false;draw(page);throw e;}
  }
  function draw(p=1){
   const c=archiveRunCounts(item);shell.setBadge(working?'任务执行中':item.complete?(c.warnings?'完成（有警告）':'已完成'):'未完成');
   shell.hint.textContent='源文件清理 '+(item.source_removed??0)+' 个 · 保留 '+(item.source_retained??0)+' 个。失败项可单独重新压缩上传。';
  const records=new Map(c.files.map(f=>[f.slot,f])),slots=new Map(c.slots.map(f=>[f.slot,f]));
  const keys=[...new Set([...records.keys(),...slots.keys()])].sort((a,b)=>a-b);
  const fileRows=keys.map(key=>{
   const f=records.get(key),slot=slots.get(key),name=slot?.source||f?.path||'—',paths=f?.targets?.length?f.targets:[f?.path||slot?.path||'—'],pathCell=historyCell('', 'unifiedHistoryPath');
   const src=el('strong',name);src.title=name;pathCell.append(src);
   for(const path of paths){const line=el('small',path,'muted');line.title=path;pathCell.append(line);}
   const info=historyCell('', 'historyDetail unifiedHistoryDetail');
   const warning=slot?.warning||f?.warning,uploadLabel=f?.direct?'直接上传':'压缩上传';
   if(warning)info.append(archiveWarningHint(uploadLabel,warning));
   else if(f)info.append(el('div',uploadLabel));
   if(slot?.compression_retry)info.append(el('small','重新压缩后上传成功','muted'));
   if(slot?.retry_count)info.append(el('small','已重试 '+slot.retry_count+' 次','muted'));
   if(slot?.detail&&(!f||!['verified','uploaded'].includes(slot.state)))info.append(el('div',(slot.state==='error'&&slot.stage?slot.stage+'：':'')+slot.detail,slot.state==='error'?'errorText':'muted'));
   const actions=el('div',undefined,'unifiedDetailInlineActions');actions.setAttribute('data-no-help','');
   if(slot?.state==='error'){
    const retry=button(activeSlot===key?'重试中…':'重试',()=>retrySlot(key),'primary');retry.disabled=working;actions.append(retry);
   }
   if(f){
    if(f.cleanup_plan){const plan=f.cleanup_plan,approve=button('清理计划 · '+plan.count+' 项',async()=>{const {d:pd,body:pb,footer:pf}=editorModal('源端清理计划','暂停任务后批准精确路径和内容；重新执行前再次校验。',false,'archiveHistoryDialog');for(const x of plan.items)pb.append(syncRow(x.path,x.digest));const yes=button('批准本次清理',async()=>{if(!await uiConfirm('确认批准 '+plan.count+' 个已备份源文件的删除？',{title:'源文件清理',confirmText:'批准',tone:'danger'}))return;await call('archive_cleanup_approve',{id:j.id,stamp:item.stamp,slot:f.slot,token:plan.token,confirm:true});pd.close();},'danger');yes.disabled=j.enabled||j.state==='running';pf.append(yes,button('关闭',()=>pd.close()));});actions.append(approve);}
   }
   if(actions.childElementCount)info.append(actions);
   if(!info.childElementCount)info.append(el('span','—','muted'));
   const state=slot?.state||(f?'uploaded':'partial'),retrying=activeSlot===key&&working,warningUploaded=!!warning&&['uploaded','verified'].includes(state);
   return historyRow(historyNum(key),pathCell,historyState(retrying?'running':warningUploaded?'warning':state,retrying?'重试中':warningUploaded?'已上传':undefined),historyCell(historySize(f?.size),'historyNumber'),info);
  });
  const targetRows=Object.values(item.target_states||{}).map(x=>historyRow(historyNum(x.target+1),historyCell(x.path,'unifiedHistoryPath'),historyState(x.state),historyNoteCell([x.error,x.retry_at?'下次重试 '+historyDate(x.retry_at):''].filter(Boolean).join(' · '),x.state==='error')));

   const pages=Math.max(1,Math.ceil(fileRows.length/pageSize));page=Math.max(1,Math.min(p,pages));
   scroll.replaceChildren(fileRows.length?historyTable([['序号','historyNumber'],'源对象 / 备份路径','结果',['大小','historyNumber'],'执行说明'],fileRows.slice((page-1)*pageSize,page*pageSize),'unifiedArchiveFiles'):el('p','暂无文件明细','empty'));
   if(targetRows.length){const targets=el('details',undefined,'unifiedHistoryTargets');targets.append(el('summary','多目标传输明细 · '+targetRows.length+' 条'),historyTable([['目标','historyNumber'],'目标路径','结果','备注'],targetRows,'unifiedArchiveTargetTable'));scroll.append(targets);}
   pager.update(page,pages,fileRows.length);
  }
  draw();reloadDetail().catch(fail);
 }
 function refresh(){
  if(loading)return loading;
  loading=(async()=>{try{const [result,current]=await Promise.all([call('list'),connections?Promise.resolve(connections):call('connections')]);connections=current;jobs=result.jobs||[];groupCatalog=result.groups||{};render();}finally{loading=null;}})();
  return loading;
 }
 function selectField(label,options,value){
  const w=el('label',undefined,'field'),i=el('select');w.append(el('span',label),i);
  for(const [v,t] of options){const o=el('option',t);o.value=v;i.append(o);}if(value!=null)i.value=value;return {w,i};
 }
 // The child panels edit the same draft fields as the parent task editor.
 // Sections separate related controls; the parent remains the only save point.
 function unifiedSettingSection(title,description,nodes,extra=''){
  const section=el('section',undefined,'unifiedSettingSection '+extra),head=el('div',undefined,'unifiedSettingSectionHead'),grid=el('div',undefined,'unifiedSettingFields');
  const heading=el('h3',title);if(description){heading.title=description;heading.setAttribute('aria-description',description);}head.append(heading);grid.append(...nodes);section.append(head,grid);return section;
 }
 function unifiedSettingPanel(...sections){const panel=el('div',undefined,'unifiedSettingPanel');panel.append(...sections);return panel;}
 function unifiedSettingTile(title,summary,open,icon){
  const tile=taskSettingButton(title,summary,open,icon),path=tile.querySelector('svg path');
  const icons={backup:'M4 7h16v13H4z M3 4h18v3H3z M9 11h6',transfer:'M4 8h15m-4-4 4 4-4 4 M20 16H5m4-4-4 4 4 4',targets:'M3 5h7v6H3z M14 13h7v6h-7z M10 8h4v8h-4',commands:'M4 5h16v14H4z M7 9l4 3-4 3m6 0h4',rules:'M5 6h14M5 12h14M5 18h14 M8 4v4m8 2v4m-5 2v4',monitor:'M3 4h18v13H3z M8 21h8m-4-4v4 M5 11h4l2-4 3 7 2-3h3',history:'M4 10a8 8 0 1 1 2 8 M4 4v6h6 M12 7v5l3 2',shield:'M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z M8 12l3 3 5-6',exclude:'M5 4h10l4 4v12H5z M14 4v5h5 M8 14h8 M8 17h8'};
  if(path&&icons[icon])path.setAttribute('d',icons[icon]);return tile;
 }
 function openUnifiedSettings(title,subtitle,content,taskName,onClose,wide=false){
  const {d,body:inside,footer:foot}=editorModal(title,'',false,'taskOptionDialog syncOptionDialog unifiedSettingDialog'+(wide?' unifiedSettingWide':''));
  inside.append(content);
  for(const control of content.querySelectorAll('label.check input[type=checkbox]')){control.classList.add('switchControl');control.setAttribute('role','switch');}
  const note=el('small','返回任务编辑后，点击完成保存全部设置。','unifiedSettingDraftNote');
  foot.append(note,button('完成',()=>{for(const i of content.querySelectorAll('input,select,textarea'))if(!i.disabled&&(!i.checkValidity()||(i.type==='number'&&!i.value))){i.scrollIntoView({block:'nearest'});if(i.type==='number'&&!i.value){i.focus();notice('请填写数字参数');}else i.reportValidity();return;}d.close();},'primary'));
  d.addEventListener('close',onClose,{once:true});return d;
 }
 async function openEditor(existing=null){
  const requestedMode=tab;
  connections=await call('connections');const listing=await call('list');groupCatalog=listing.groups||groupCatalog;jobs=listing.jobs||jobs;
  const mode=existing?.mode||requestedMode,{d,body,footer}=editorModal(existing?'编辑'+labels[mode]:'新建'+labels[mode],existing?.copy_pending?'任务副本默认停用，调整与其他任务重叠的路径后即可启用。':'配置数据来源、目标位置与运行方式。',false,mode==='twoway'?'unifiedDialog modernUnifiedDialog unifiedTwoWayDialog':'unifiedDialog modernUnifiedDialog');
  const name=editorField('任务名称','text',existing?.name||''),type=selectField('对象类型',[['file','文件'],['directory','文件夹']],existing?(existing.directory?'directory':'file'):'directory');
  const groupNames=[...new Set([...(Array.isArray(groupCatalog[mode])?groupCatalog[mode]:[]),existing?.group||''].filter(Boolean))].sort((a,b)=>a.localeCompare(b));const group=selectField('任务分组',[['','未分组'],...groupNames.map(x=>[x,x])],existing?.group||'');
  const archiveMode=selectField('压缩方式',[['merge','合并压缩上传'],['separate','分别压缩上传']],existing?(existing.archive_mode||'merge'):'separate');const top=el('div',undefined,'unifiedFormGrid unifiedBasicsGrid');top.append(name.w,type.w,group.w);if(mode==='archive'){top.append(archiveMode.w);top.classList.add('unifiedArchiveBasics');}body.append(taskConfigCard('基础配置',top));
  function endpoint(title,old,side){
   const card=el('section',undefined,'unifiedEndpointForm'),service=selectField('存储类型',fmConnectionOrder.map(k=>[k,kinds[k]]),fmDisplayService(old?.service||'local',connections?.[old?.service]?.find(c=>c.id===old?.profile_id))),profile=selectField('已配置连接',[],old?.profile_id),path=editorField(side==='b'&&mode==='archive'?(archiveMode.i.value==='separate'?'目标目录':'目标压缩包路径'):'文件 / 文件夹路径','text',old?.path||'');
   let selected=side==='a'?(existing?.selections||[]):[];
   const owner=editorField('GitHub 所有者','text',old?.owner||''),repo=editorField('仓库','text',old?.repo||''),branch=editorField('分支','text',old?.branch||'main');
   const gh=el('div',undefined,'unifiedFormGrid unifiedGitHub'),grid=el('div',undefined,'unifiedFormGrid'),hint=el('small','','muted'),pathRow=el('div',undefined,'unifiedPathRow');
   gh.append(owner.w,repo.w,branch.w);grid.append(service.w,profile.w);pathRow.append(path.w,button('浏览',browse));const heading=el('div',undefined,'unifiedEndpointHeading'),icon=el('span',side==='a'?'↗':'↘','unifiedEndpointIcon');heading.append(icon,el('h3',title));card.append(heading,grid,gh,pathRow,hint);
   function choice(){const o=profile.i.selectedOptions[0];return o&&!o.disabled?fmSpaceOptions(connections,service.i.value).find(x=>x.c.id===o.value&&x.service===o.dataset.service):null;}
   function fillProfile(reset){const selected=choice(),c=selected?.c;gh.hidden=service.i.value!=='github';hint.textContent=!c?'请选择可用的存储连接':service.i.value==='netdisk'?'网盘：'+c.label+' · 配置根目录 '+c.root+'；使用已授权连接，至少30秒轮询，无实时监听。':c.root?'根目录：'+c.root:'路径相对于已配置连接的根目录';if(reset&&c&&selected.service==='github'){owner.i.value=c.owner||'';repo.i.value=c.repo||'';branch.i.value=c.branch||'main';}}
   function fill(reset){
    profile.i.replaceChildren();
    for(const x of fmSpaceOptions(connections,service.i.value)){const c=x.c,unavailable=x.service==='netdisk'&&(c.needs_reauth||!c.has_credential),o=el('option',x.label+(unavailable?'（需重新授权）':''));o.value=c.id;o.dataset.service=x.service;o.disabled=unavailable;profile.i.append(o);}
    if(!reset&&old?.profile_id){
     const found=[...profile.i.options].findIndex(o=>o.value===old.profile_id&&o.dataset.service===old.service);
     if(found>=0)profile.i.selectedIndex=found;
     else{const o=el('option','原连接不可用，请重新选择');o.value='';o.disabled=true;profile.i.prepend(o);profile.i.selectedIndex=0;}
    }else if(!profile.i.options.length){const o=el('option','暂无已配置连接');o.value='';o.disabled=true;profile.i.append(o);profile.i.selectedIndex=0;}
    fillProfile(reset||!old);
   }
   service.i.addEventListener('change',()=>{path.i.value='';selected=[];fill(true);});profile.i.addEventListener('change',()=>{selected=[];path.i.value='';fillProfile(true);});path.i.addEventListener('input',()=>{selected=[];});fill(false);
   function read(){const selected=choice(),transport=selected?.service||service.i.value;return {service:transport,profile_id:selected?.c.id||'',path:path.i.value.trim(),...(transport==='github'?{owner:owner.i.value.trim(),repo:repo.i.value.trim(),branch:branch.i.value.trim()}: {})};}
   async function browse(){
    const targetArchive=side==='b'&&mode==='archive',separate=targetArchive&&archiveMode.i.value==='separate',multi=side==='a'&&(!existing||mode==='archive')&&!(mode!=='archive'&&extras.length),directory=type.i.value==='directory'&&!targetArchive;
    const ep=read();if(!choice())throw Error('请先选择可用的存储连接');
    openSharedFilePicker({title:'选择文件及目录',subtitle:title,multi,selected,start:'',noChoose:targetArchive,chooseFolder:(directory||multi)&&!targetArchive,allowed:x=>!targetArchive&&(multi||x.directory===directory),list:p=>call('browse',{endpoint:{...ep,path:p}}),operate:operation=>call('file',{endpoint:ep,operation}),onChoose:values=>{selected=values.map(x=>({path:x.path,directory:x.directory}));path.i.value=values[0].path;if(side==='a'&&values.length===1)type.i.value=values[0].directory?'directory':'file';hint.textContent=values.length>1?'已选择 '+values.length+' 项（'+values.map(x=>x.path).join('、')+'）':values[0].path;},...(side==='b'?{currentLabel:separate?'选择上传目录':targetArchive?'在此目录填写压缩包':'使用当前目录',onCurrent:p=>{path.i.value=separate?p:(p?p+'/':'')+(targetArchive?'新文件'+(a.read().service==='server'?'.tar.gz':'.zip'):'');path.i.focus();}}:{})});
   }
   if(side==='b'&&mode==='archive')archiveMode.i.addEventListener('change',()=>{path.w.querySelector('span').textContent=archiveMode.i.value==='separate'?'目标目录':'目标压缩包路径';path.i.value='';});
   return {card,read,valid:()=>!!choice(),selections:()=>selected,onChange:fn=>{service.i.addEventListener('change',fn);profile.i.addEventListener('change',fn);}};
  }
  const a=endpoint(mode==='twoway'?'同步端 A':'源端',existing?.a,'a'),b=endpoint(mode==='twoway'?'同步端 B':'目标端',existing?.b,'b'),ends=el('div',undefined,'unifiedEndpointGrid');ends.append(a.card,b.card);const route=el('section',undefined,'taskConfigCard unifiedRouteCard');route.append(el('h3','存储连接与路径'),ends);body.append(route);
  const extras=[];
  let extraTargetsPanel=null,extraTargetsList=null,addExtraTargetButton=null,archiveSettingsTiles=null,drawArchiveSettingsTiles=()=>{},refreshSyncOptions=()=>{};
  function addExtraTarget(old){
   if(extras.length>=4){notice(mode==='twoway'?'最多6个同步端':'最多5个上传目标');return;}
   const item=endpoint(mode==='twoway'?'附加同步端':mode==='oneway'?'附加同步目标':'附加上传目标',old,'b'),remove=button('移除此目标',()=>{extras.splice(extras.indexOf(item),1);item.card.remove();if(addExtraTargetButton)addExtraTargetButton.disabled=false;if(mode==='archive')drawArchiveSettingsTiles();else refreshSyncOptions();},'danger');
   item.card.querySelector('.unifiedEndpointHeading').append(remove);extras.push(item);extraTargetsList.append(item.card);if(addExtraTargetButton)addExtraTargetButton.disabled=extras.length>=4;
   if(mode==='archive'){item.onChange(()=>drawArchiveSettingsTiles());drawArchiveSettingsTiles();}else{item.onChange(()=>refreshSyncOptions());refreshSyncOptions();}
  }
  if(mode==='twoway'){
   extraTargetsPanel=el('section',undefined,'unifiedSettingSection unifiedTargetsPanel');extraTargetsList=el('div',undefined,'unifiedEndpointGrid');const head=el('div',undefined,'actions');
   addExtraTargetButton=button('＋ 添加同步端',()=>addExtraTarget());head.append(addExtraTargetButton);
   extraTargetsPanel.append(el('h3','附加同步端'),el('p','最多6端，使用统一基线，仅支持文件夹。','muted'),head,extraTargetsList);
   for(const ep of existing?.extra_peers||[])addExtraTarget(ep);
  }
  if(mode==='oneway'){
   extraTargetsPanel=el('section',undefined,'unifiedSettingSection unifiedTargetsPanel');extraTargetsList=el('div',undefined,'unifiedEndpointGrid');const head=el('div',undefined,'actions');addExtraTargetButton=button('＋ 添加同步目标',()=>addExtraTarget());head.append(addExtraTargetButton);extraTargetsPanel.append(el('h3','附加目标'),el('p','最多5个目标，独立基线、离线重试；多目标仅支持增量同步。','muted'),head,extraTargetsList);for(const ep of existing?.extra_targets||[])addExtraTarget(ep);
  }
  if(mode==='archive'){
   extraTargetsPanel=el('section',undefined,'unifiedSettingSection unifiedTargetsPanel');extraTargetsList=el('div',undefined,'unifiedEndpointGrid');const head=el('div',undefined,'actions');
   addExtraTargetButton=button('＋ 添加上传目标',()=>addExtraTarget());
   head.append(addExtraTargetButton);extraTargetsPanel.append(el('h3','附加上传目标'),el('p','最多5个目标；全部校验成功后才执行源端自动清理。','muted'),head,extraTargetsList);
   for(const ep of existing?.extra_targets||[])addExtraTarget(ep);
  }
  const interval=editorField('远程增量检查间隔（秒）','number',existing?.interval||30);interval.i.min='2';interval.i.max='86400';
  const initial=selectField('首次发现同名不同内容',[['safe','保留双方，提示冲突'],['a','采用 A / 源端'],...(mode==='twoway'?[['b','采用 B 端']]:[])],existing?.initial||'safe');
  const mirror=el('input'),enabled=el('input');mirror.type=enabled.type='checkbox';for(const x of [mirror,enabled]){x.classList.add('switchControl');x.setAttribute('role','switch');}mirror.checked=!!existing?.mirror;enabled.checked=existing?.enabled??true;
  const checks=el('div',undefined,'unifiedFormGrid'),l1=el('label',undefined,'check'),l2=el('label',undefined,'check');if(mode==='oneway'){mirror.checked=existing?!existing.mirror:true;l1.append(mirror,el('span','增量同步（仅新增和修改，不同步删除）'));}else l1.append(mirror,el('span','同步文件删除（慎用）'));l2.append(enabled,el('span','保存后启用后台监控'));checks.append(l1,l2);
  let planValue={plan_source:existing?.plan_source||'legacy',...(existing?.plan?{plan:existing.plan}:{})};const timing=el('div',undefined,'taskSettingTiles');function drawTiming(){const draft={...existing,...planValue,mode,name:name.i.value,interval:Number(interval.i.value),...(mode==='twoway'?{extra_peers:extras.map(x=>x.read())}:{})};const tile=taskSettingButton('定时设置',scheduleSummary(draft,'unified'),()=>scheduleDialog(draft,'unified',async value=>{planValue={plan_source:value.plan_source,...(value.plan?{plan:value.plan}:{})};if(value.interval!=null)interval.i.value=value.interval;drawTiming();refreshSyncOptions();}),'◷');const old=timing.querySelector('.taskSettingTile');if(old)old.replaceWith(tile);else timing.prepend(tile);}drawTiming();
  const behavior=el('div',undefined,'taskRunSwitchGrid');
  const options=existing?.archive_options||{},policy=selectField('同名及命名策略',[['timestamp','每次生成新备份'],['skip','同名跳过'],['overwrite','同名覆盖']],['skip','overwrite'].includes(options.policy)?options.policy:'timestamp'),keepCount=editorField('保留最近份数（0 不限制）','number',options.keep_count??0),keepDays=editorField('保留天数（0 不限制）','number',options.keep_days??0),retries=editorField('每个压缩包上传重试次数','number',options.retries??2);const cleanupSource=el('input');cleanupSource.type='checkbox';cleanupSource.checked=!!options.cleanup_source;
  const fileMode=selectField('文件处理方式',[['compress','强制压缩 · 全部压缩后上传'],['smart','智能压缩 · 已有压缩包直传'],['direct','直接上传 · 普通文件不压缩']],options.file_mode||'compress'),level=selectField('压缩级别',['最快（压缩率较低）','很快','快速（备份推荐）','较快','偏重速度','均衡（默认）','较高压缩','高压缩','最高压缩（耗时较长）'].map((label,i)=>[String(i+1),String(i+1)+' · '+label]),String(options.compression_level??6)),reserve=editorField('中转磁盘最低预留（MiB）','number',options.reserve_mib??256),rate=editorField('上传限速（KiB/s，0不限速）','number',options.upload_kib??0),hookTimeout=editorField('SSH 命令执行时限（秒）','number',options.hook_timeout??300);
  function multiline(label,value){const w=el('label',undefined,'field'),i=el('textarea');i.value=value||'';i.rows=3;w.append(el('span',label),i);return {w,i};}
  const excludes=multiline('排除规则（每行一个，如 *.log 或 cache）',(options.exclude||[]).join('\n')),before=multiline('压缩前 SSH 命令（选填）',options.before_command),afterCompress=multiline('压缩完成、上传前 SSH 命令（选填）',options.after_compress_command),after=multiline('上传完成及清理后 SSH 命令（选填）',options.after_command),failure=multiline('任务失败后 SSH 命令（选填）',options.failure_command);
  function flag(label,value){const w=el('label',undefined,'check'),i=el('input');i.type='checkbox';i.checked=value;w.append(i,el('span',label));return {w,i};}
  const parallelCompress=flag('VPS 多线程压缩（pigz 可用时）',!!options.parallel_compress),smartLevel=flag('智能压缩级别（已压缩媒体优先快速）',!!options.smart_level),cleanupLimit=editorField('源端清理数量阈值（0 不限）','number',options.cleanup_limit??100),cleanupDelay=editorField('源端延迟清理（小时）','number',options.cleanup_delay_hours??0),targetWorkers=editorField('多目标并行上传数（1–5）','number',options.target_workers??1);
  const allowLive=flag('允许压缩期间源文件变化',options.allow_live_changes??true);
  const uploadWorkers=selectField('网盘传输线程',[1,2,4,8,16].map(n=>[String(n),n+' 线程']),String(options.upload_workers??4));
  const reconnect=flag('失败时尝试重新连接',options.reconnect??true),empty=flag('清理本地或 SFTP 目标历史空目录',options.clean_empty_dirs??true);
  for(const [f,min,max] of [[reserve,0,1048576],[rate,0,1048576],[hookTimeout,1,86400]]){f.i.min=String(min);f.i.max=String(max);f.i.step='1';}
  for(const [f,max] of [[keepCount,10000],[keepDays,36500],[retries,5]]){f.i.min='0';f.i.max=String(max);f.i.step='1';}
  if(mode==='archive'){
   const cleanup=el('label',undefined,'check');cleanup.append(cleanupSource,el('span','自动清理 VPS 源文件（慎用）'));
   const modeHint=el('div','','unifiedSettingFieldHint');fileMode.w.append(modeHint);
   const modeDetails={compress:'将选中对象压缩成归档后上传。',smart:'分别上传已有压缩包时直传，其余正常压缩。',direct:'仅分别上传普通文件，保留原文件。'};
   const updateModeHint=()=>modeHint.textContent=modeDetails[fileMode.i.value]||'';
   fileMode.i.addEventListener('change',updateModeHint);updateModeHint();
   level.w.append(el('div','1–3 速度优先，4–6 均衡，7–9 压缩优先。','unifiedSettingFieldHint'));
   for(const [f,max,min] of [[cleanupLimit,100000,0],[cleanupDelay,8760,0],[targetWorkers,5,1]]){f.i.min=String(min);f.i.max=String(max);f.i.step='1';}
   const backupPanel=unifiedSettingPanel(
    unifiedSettingSection('备份命名与保留','0 表示不限制；份数或天数任一超限即清理本任务历史备份。FTP/FTPS 不支持安全覆盖。',[policy.w,keepCount.w,keepDays.w],'unifiedArchiveRetention'),
    unifiedSettingSection('源端清理','仅 VPS 支持，上传成功且校验通过后清理；不要用于运行中的应用或数据库目录。',[cleanup,cleanupLimit.w,cleanupDelay.w],'unifiedSettingDanger unifiedArchiveCleanup'));
   const compressionPanel=unifiedSettingPanel(
    unifiedSettingSection('压缩方式','允许源文件变化时，仅 tar 明确的变化警告可以继续上传并保留旧备份。',[fileMode.w,level.w,parallelCompress.w,smartLevel.w,allowLive.w],'unifiedArchiveCompression'),
    unifiedSettingSection('传输与资源','普通任务直接压缩、中转、上传，不保留断点；网盘大文件可并行上传。',[uploadWorkers.w,targetWorkers.w,rate.w,retries.w,reserve.w,reconnect.w,empty.w],'unifiedArchiveTransfer'),
    unifiedSettingSection('文件排除','每行一条规则，命中的内容不参与压缩。',[excludes.w]));
   const commandPanel=unifiedSettingPanel(
    unifiedSettingSection('执行阶段','命令将以源 VPS 的 SSH 用户权限运行；留空不执行。请勿写入密码或令牌。',[before.w,afterCompress.w,after.w,failure.w],'unifiedSettingCommands'),
    unifiedSettingSection('执行限制','超时后停止等待，任务按失败逻辑处理。',[hookTimeout.w]));
   function openArchiveSettingsDialog(title,subtitle,content){
    drawArchiveSettingsTiles();
    return openUnifiedSettings(title,subtitle,content,name.i.value,drawArchiveSettingsTiles,content===backupPanel||content===compressionPanel||content===extraTargetsPanel||content===commandPanel);
   }
   archiveSettingsTiles=el('div',undefined,'taskSettingTiles archiveSettingsTiles');
   drawArchiveSettingsTiles=()=>{
    if(!archiveSettingsTiles?.isConnected)return;
    const cloud=[a,b,...extras].some(ep=>ep.read().service==='netdisk');
    const nonServerSource=a.read().service!=='server';
    targetWorkers.i.disabled=cloud;if(cloud)targetWorkers.i.value='1';targetWorkers.w.title=cloud?'包含网盘时串行上传，避免同一账号并发操作':'';
    cleanupSource.disabled=nonServerSource;if(nonServerSource)cleanupSource.checked=false;
    for(const f of [cleanupLimit,cleanupDelay])f.i.disabled=!cleanupSource.checked;
    allowLive.i.disabled=cleanupSource.checked||a.read().service!=='server';allowLive.w.title=cleanupSource.checked?'启用源端清理时必须完整压缩':'仅 VPS 原地 TAR.GZ 压缩的文件变化警告适用';
    const disabledText=(field,message)=>{let hint=field.w.querySelector('.syncUnavailableHint');if(field.i.disabled){if(!hint){hint=el('small','','syncUnavailableHint');field.w.append(hint);}hint.textContent=message;}else hint?.remove();};
    disabledText(allowLive,allowLive.w.title);disabledText(targetWorkers,targetWorkers.w.title);disabledText({i:cleanupSource,w:cleanup},'仅 VPS 服务器源端支持');
    const policyName=policy.i.selectedOptions[0]?.textContent||policy.i.value;
    const commandCount=[before,afterCompress,after,failure].filter(x=>x.i.value.trim()).length;
    const summaries=[
     policyName+' · 保留 '+(keepCount.i.value||'0')+' 份 / '+(keepDays.i.value||'0')+' 天',
     (fileMode.i.selectedOptions[0]?.textContent||fileMode.i.value)+' · 压缩级别 '+level.i.value+(cloud?' · '+uploadWorkers.i.value+' 线程':'')+' · '+(cleanupSource.checked?'清理源文件前校验':'直接上传'),
     extras.length+' 个附加上传目标',
     commandCount+' 条已配置命令 · SSH 时限 '+hookTimeout.i.value+' 秒'
    ];
    const entries=[
     ['备份与上传策略',summaries[0],()=>openArchiveSettingsDialog('备份与上传策略','设置备份命名、保留规则、上传重试及 VPS 源文件清理策略。',backupPanel),'backup'],
     ['压缩与传输优化',summaries[1],()=>openArchiveSettingsDialog('压缩与传输优化','按需调整压缩方式、压缩级别、磁盘预留、上传限速和排除规则。',compressionPanel),'transfer'],
     ['多目标上传（选填）',summaries[2],()=>openArchiveSettingsDialog('多目标上传（选填）','可添加最多 4 个附加目标；同一压缩包依次上传，全部校验成功后才执行源端自动清理。',extraTargetsPanel),'targets'],
     ['VPS 备份执行命令（高级）',summaries[3],()=>openArchiveSettingsDialog('VPS 备份执行命令（高级）','配置压缩前、上传前、校验清理后及任务失败后的 SSH 命令。',commandPanel),'commands']
    ];
    archiveSettingsTiles.replaceChildren(...entries.map(([title,summary,open,icon])=>unifiedSettingTile(title,summary,open,icon)));
   };
   body.append(taskConfigCard('备份设置',archiveSettingsTiles));for(const box of [backupPanel,compressionPanel,commandPanel])box.addEventListener('change',drawArchiveSettingsTiles);a.onChange(()=>drawArchiveSettingsTiles());b.onChange(()=>drawArchiveSettingsTiles());drawArchiveSettingsTiles();
  }
  const syncOptions=existing?.sync_options||{},syncStable=editorField('文件最短稳定时间（秒，0关闭）','number',syncOptions.stable_seconds??2),syncExclude=multiline('排除规则（每行一个，如 *.log、cache）',(syncOptions.exclude||[]).join('\n')),smartRecovery=flag('智能异常恢复（仅明确的无写入中断）',syncOptions.smart_recovery??false),groupDirDelete=flag('多端安全目录删除（需开启同步删除）',syncOptions.group_directory_delete??false),offlineCopy=flag('多端离线容错（仅安全新增）',syncOptions.offline_copy??false),directTransfer=flag('SFTP服务器直连（需源端已配置目标SSH公钥认证）',syncOptions.direct_transfer??false),remoteWatch=flag('SSH 远程实时监听（失败自动轮询）',syncOptions.remote_watch??true),syncResume=flag('SFTP 断点续传',syncOptions.resume??true),permissions=flag('传输时保留普通权限和修改时间',syncOptions.permissions??false);
  syncStable.i.min='0';syncStable.i.max='86400';syncStable.i.step='1';
  const targetPolicy=selectField('目标端变化处理',[['protect','保护目标变更，提示冲突'],['missing','自动恢复缺失文件，修改提示冲突'],['repair','自动修复差异（强制保留历史）'],['ignore','兼容旧行为，忽略目标独立变化']],syncOptions.target_policy||'protect');
  const protectHistory=flag('保留覆盖前历史版本',syncOptions.history??true),protectRecycle=flag('同步删除前保留回收副本',syncOptions.recycle??true),protectConflict=flag('自动保存各端冲突副本',syncOptions.conflict_copy??true),conflictPolicy=selectField('后续冲突策略',[['manual','保留各端，手动处理'],['a','A 端优先'],...(mode==='twoway'?[['b','B 端优先']]:[])],syncOptions.conflict_policy||'manual');
  const blockDelta=flag('SFTP 双向块级传输（需远端 Python 3.8+）',syncOptions.block_delta??false),detectMoves=flag('识别文件重命名与移动（同步删除开启时）',syncOptions.detect_moves??true),syncBefore=multiline('同步前 SSH 命令',syncOptions.before_command),syncAfter=multiline('同步成功后 SSH 命令',syncOptions.after_command),syncFailure=multiline('同步失败或冲突时 SSH 命令',syncOptions.failure_command);
  const protectionFields=[['file_retries','单文件重试次数',2,0,5],['file_workers','文件并发数（本地 / SFTP）',1,1,4],['hook_timeout','SSH 命令超时（秒）',300,1,86400],['keep_versions','每端每文件每类保留份数',5,1,100],['keep_days','历史保留天数（0 不限）',30,0,36500],['history_mib','任务历史容量上限（MiB）',5120,1,1048576],['delete_count','单轮删除数量上限（0 关闭）',100,0,100000],['delete_percent','单轮删除比例上限（%，至少10项，0关闭）',20,0,100],['delete_mib','单轮删除容量上限（MiB，0关闭）',5120,0,1048576],['full_seconds','完整校验间隔（秒）',3600,300,86400],['download_kib','文件读取限速（KiB/s，0不限）',0,0,1048576],['upload_kib','文件写入限速（KiB/s，0不限）',0,0,1048576]].map(([key,label,value,min,max])=>{const field=editorField(label,'number',syncOptions[key]??value);field.i.min=String(min);field.i.max=String(max);field.i.step='1';return [key,field];});
  if(mode!=='archive'){
   const fields=Object.fromEntries(protectionFields),pick=(...keys)=>keys.map(k=>fields[k].w);
   const section=(title,description,...nodes)=>unifiedSettingSection(title,description,nodes);
   const strategy=unifiedSettingPanel(
    section('内容冲突','首次遇到同名内容不同的文件，以及之后的冲突处理。',initial.w,conflictPolicy.w,...(mode==='oneway'?[targetPolicy.w]:[])),
    section('同步行为','开启删除传播前，请确认已有备份。',l1,detectMoves.w));
   const history=unifiedSettingPanel(
    section('保护副本','副本保存在 IP Sync 服务端，空间不足时停止覆盖或删除。',protectHistory.w,protectRecycle.w,protectConflict.w),
    section('历史保留','设置版本份数、天数及容量上限。',...pick('keep_versions','keep_days','history_mib')));
   const deletion=unifiedSettingPanel(section('单轮删除阈值','超过任一非零阈值时暂停并等待确认，仅同步删除开启时适用。',...pick('delete_count','delete_percent','delete_mib')));
   const transfer=unifiedSettingPanel(
    section('并发与重试','独立文件可并行传输；冲突和删除串行处理。',...pick('file_workers','file_retries'),syncResume.w,smartRecovery.w),
    section('传输优化','块级传输需要已有目标文件（至少8 MiB）、远端 Python 3.8+。',blockDelta.w,directTransfer.w,permissions.w),
    section('网络限速','0 表示不限速；不包含扫描、校验及 GitHub 单次请求。',...pick('download_kib','upload_kib')));
   const monitoring=unifiedSettingPanel(section('监听与检测','SSH 监听异常自动轮询；网盘仅支持轮询。定时计划和事件监听互斥。',remoteWatch.w,syncStable.w,...pick('full_seconds')));
   const exclusion=unifiedSettingPanel(section('排除文件和目录','每行一条规则，所有同步端生效；匹配项不参与同步或删除。',syncExclude.w));
   const commands=unifiedSettingPanel(unifiedSettingSection('执行阶段','仅双端 SFTP/SSH A 端支持，使用幂等命令；仅手动或定时执行时运行。',[syncBefore.w,syncAfter.w,syncFailure.w,...pick('hook_timeout')],'unifiedSettingCommands'));
   const multiPanel=mode==='twoway'?unifiedSettingPanel(extraTargetsPanel,section('多端协同保护','三端及以上才可配置。',groupDirDelete.w,offlineCopy.w)):extraTargetsPanel;
   const tiles=el('div',undefined,'taskSettingTiles archiveSettingsTiles syncSettingsTiles');
   body.append(taskConfigCard('同步设置',tiles));
   function protocol(ep){return ep.service==='server'?(connections.server?.find(x=>x.id===ep.profile_id)?.protocol||'unknown'):ep.service;}
   function capabilities(){
    const ref=planValue.plan_source||'legacy',scheduled=ref==='custom'||ref.startsWith('rule:')||ref==='global';
    return syncCapabilities(mode,[a.read(),b.read(),...(mode!=='archive'?extras.map(x=>x.read()):[])].map(protocol),type.i.value==='directory',mode==='oneway'?!mirror.checked:mirror.checked,scheduled);
   }
   // Remember values within the unsaved editor when temporarily switching protocols.
   // Disabled controls display their effective value, not a checked but unusable option.
   const suspended=new Map();
   function gate(field,allow,fallback,reason){
    const i=field.i,w=field.w;
    if(!allow){
     if(!suspended.has(i))suspended.set(i,i.type==='checkbox'?i.checked:i.value);
     if(fallback!==undefined){if(i.type==='checkbox')i.checked=fallback;else i.value=String(fallback);}
    }else if(suspended.has(i)){
     const old=suspended.get(i);if(i.type==='checkbox')i.checked=old;else i.value=old;suspended.delete(i);
    }
    i.disabled=!allow;w.classList.toggle('syncOptionUnavailable',!allow);w.title=allow?'':reason;
    let hint=w.querySelector('.syncUnavailableHint');
    if(!allow){if(!hint){hint=el('small','','syncUnavailableHint');w.append(hint);}hint.textContent=reason;}
    else hint?.remove();
   }
   const groupReason='多端同步组固定使用目录合并和手动冲突处理';
   const selectText=x=>x.i.selectedOptions[0]?.textContent||x.i.value;
   const yes=(x,label)=>x.i.checked?label:'';
   const joined=(values,empty='未启用')=>values.filter(Boolean).join(' · ')||empty;
   function openSyncSettings(title,content){
    refreshSyncOptions();
    return openUnifiedSettings(title,'按当前连接方式显示可用设置。',content,name.i.value,refreshSyncOptions,content===multiPanel||content===commands);
   }
   refreshSyncOptions=()=>{
    let cap=capabilities();
    gate(type,!cap.group,'directory',groupReason);
    if(mode==='oneway'){gate({i:mirror,w:l1},!extras.length,true,'多目标只支持增量同步');gate(protectHistory,targetPolicy.i.value!=='repair',true,'自动修复必须保留历史');}
    gate(groupDirDelete,cap.group&&mirror.checked&&!cap.cloud,false,cap.cloud?'网盘原生目录删除会递归处理，不自动传播空目录删除':'仅多端任务开启同步删除后可用');
    gate(offlineCopy,cap.group,false,'仅三端及以上同步组可用');
    if(mode!=='oneway')gate({i:mirror,w:l1},true,false,groupReason);
    gate(initial,!cap.group,'safe',groupReason);
    gate(conflictPolicy,!cap.group,'manual',groupReason);
    gate(protectConflict,!cap.group&&conflictPolicy.i.value==='manual',true,cap.group?groupReason:'自动处理冲突必须保留冲突副本');
    cap=capabilities();
    gate(remoteWatch,cap.remoteWatch,false,planValue.plan_source!=='legacy'?'需实时监听执行方式及支持 SSH 的监听端':'需监听端为 SFTP/SSH');
    gate(syncResume,cap.resume,false,'需写入端支持 SFTP');
    gate(blockDelta,cap.delta,false,'需支持块级传输的 SFTP 源端或目标端');
    gate(permissions,cap.permissions,false,'需本地或 SFTP 之间传输');
    gate(detectMoves,cap.moves,false,'需双端文件夹、开启同步删除且目标支持本地/SFTP 移动');
    gate(fields.file_workers,cap.workers,1,'仅双端本地或 SFTP 支持文件并发');
    gate(fields.upload_kib,cap.writeRate,0,'GitHub 单次写入不支持流式限速');
    gate(protectRecycle,cap.deleteProtection,false,'需开启同步删除');if(cap.group&&cap.deleteProtection){gate(protectRecycle,false,true,'多端文件删除必须保留回收副本');}
    for(const k of ['delete_count','delete_percent','delete_mib'])gate(fields[k],cap.deleteProtection,undefined,'需开启同步删除');
    for(const k of ['keep_versions','keep_days','history_mib'])gate(fields[k],protectHistory.i.checked||protectRecycle.i.checked||protectConflict.i.checked,undefined,'需开启至少一项保护副本');
    for(const f of [syncBefore,syncAfter,syncFailure,fields.hook_timeout])gate(f,cap.hooks,undefined,cap.group?groupReason:'需 A 端为 SFTP/SSH');

    const entries=[
     ['同步规则',joined([mode==='oneway'?(mirror.checked?'仅新增及修改':'同步删除'):(mirror.checked?'同步删除':'不传播删除'),selectText(conflictPolicy),yes(detectMoves,'移动识别')]),strategy],
     ['监听与校验',joined([cap.cloud?'网盘轮询 / 完整校验':cap.group?'多端轮询':cap.remoteWatch&&remoteWatch.i.checked?'SSH 实时监听':'本地监听 / 轮询或计划',fields.full_seconds.i.value+' 秒完整校验']),monitoring],
     ['传输与重试',joined([fields.file_workers.i.value+' 并发',fields.file_retries.i.value+' 次重试',yes(syncResume,'断点续传'),yes(blockDelta,'块级传输')]),transfer],
     ['历史与恢复',joined([yes(protectHistory,'历史版本'),yes(protectRecycle,'回收副本'),yes(protectConflict,'冲突副本')]),history],
     ['批量删除保护',cap.deleteProtection?fields.delete_count.i.value+' 项 / '+fields.delete_percent.i.value+'% / '+fields.delete_mib.i.value+' MiB':'未开启同步删除，不适用',deletion],
     ['文件排除规则',syncExclude.i.value.split(/\r?\n/).filter(x=>x.trim()).length+' 条规则',exclusion]
    ];
    if(mode==='oneway')entries.push(['一源多目标（选填）',1+extras.length+' 个目标 · 独立基线',multiPanel]);
    if(mode==='twoway')entries.push(['多端同步组（选填）',extras.length?2+extras.length+' 个同步端 · 统一基线':'未添加额外同步端',multiPanel]);
    entries.push(['VPS 同步执行命令（高级）',cap.hooks?[syncBefore,syncAfter,syncFailure].filter(x=>x.i.value.trim()).length+' 条命令 · '+fields.hook_timeout.i.value+' 秒':'当前连接方式不适用',commands]);
    const icons=['rules','monitor','transfer','history','shield','exclude','targets','commands'];
    tiles.replaceChildren(...entries.map(([title,summary,content],i)=>unifiedSettingTile(title,summary,()=>openSyncSettings(title,content),icons[i])));
    drawTiming();
   };
   for(const ep of [a,b,...extras])ep.onChange(()=>refreshSyncOptions());
   for(const box of [strategy,history,deletion,transfer,monitoring,exclusion,commands,multiPanel])box.addEventListener('change',refreshSyncOptions);
   type.i.addEventListener('change',refreshSyncOptions);
   refreshSyncOptions();
   behavior.append(taskRunProtectionSwitch(l2,'保存后按执行计划或实时监听运行。'));
  }else{
   behavior.append(taskRunProtectionSwitch(l2,'保存后按定时计划运行，也可手动执行。'));
  }
  body.append(taskRunProtectionCard(timing,{checks:behavior}));
  const save=button('完成',async()=>{save.disabled=true;try{if(![a,b,...extras].every(ep=>ep.valid()))throw Error('请选择每个存储端的有效连接');if(mode!=='archive'){refreshSyncOptions();for(const field of [syncStable,...protectionFields.map(([,f])=>f)])if(!field.i.value||(!field.i.disabled&&!field.i.checkValidity())||!Number.isInteger(Number(field.i.value))||Number(field.i.value)<Number(field.i.min)||Number(field.i.value)>Number(field.i.max))throw Error('请检查同步设置中的数字范围');}const job={...planValue,name:name.i.value,mode,group:group.i.value,archive_mode:archiveMode.i.value,a:a.read(),b:b.read(),directory:type.i.value==='directory',interval:Number(interval.i.value),initial:initial.i.value,mirror:mode==='oneway'?!mirror.checked:mirror.checked,...(mode==='oneway'?{incremental:mirror.checked,extra_targets:extras.map(x=>x.read())}:{}),enabled:enabled.checked,...(mode==='twoway'?{extra_peers:extras.map(x=>x.read())}:{}),...(mode==='archive'?{extra_targets:extras.map(x=>x.read()),archive_options:{policy:policy.i.value,keep_count:Number(keepCount.i.value),keep_days:Number(keepDays.i.value),retries:Number(retries.i.value),cleanup_source:cleanupSource.checked,cleanup_limit:Number(cleanupLimit.i.value),cleanup_delay_hours:Number(cleanupDelay.i.value),parallel_compress:parallelCompress.i.checked,smart_level:smartLevel.i.checked,allow_live_changes:allowLive.i.checked,target_workers:Number(targetWorkers.i.value),upload_workers:Number(uploadWorkers.i.value),file_mode:fileMode.i.value,compression_level:Number(level.i.value),reserve_mib:Number(reserve.i.value),upload_kib:Number(rate.i.value),reconnect:reconnect.i.checked,clean_empty_dirs:empty.i.checked,exclude:excludes.i.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),before_command:before.i.value,after_compress_command:afterCompress.i.value,after_command:after.i.value,failure_command:failure.i.value,hook_timeout:Number(hookTimeout.i.value)}}:{sync_options:{...(mode==='oneway'?{target_policy:targetPolicy.i.value}:{}),block_delta:blockDelta.i.checked,detect_moves:detectMoves.i.checked,before_command:syncBefore.i.disabled?'':syncBefore.i.value,after_command:syncAfter.i.disabled?'':syncAfter.i.value,failure_command:syncFailure.i.disabled?'':syncFailure.i.value,history:protectHistory.i.checked,recycle:protectRecycle.i.checked,conflict_copy:protectConflict.i.checked,conflict_policy:conflictPolicy.i.value,...Object.fromEntries(protectionFields.map(([key,field])=>[key,Number(field.i.value)])),smart_recovery:smartRecovery.i.checked,offline_copy:mode==='twoway'&&extras.length>0&&offlineCopy.i.checked,direct_transfer:directTransfer.i.checked,group_directory_delete:mode==='twoway'&&extras.length>0&&mirror.checked&&groupDirDelete.i.checked,remote_watch:remoteWatch.i.checked,resume:syncResume.i.checked,permissions:permissions.i.checked,stable_seconds:Number(syncStable.i.value),exclude:syncExclude.i.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)}})};if(job.extra_peers?.length){if(!job.directory||job.initial!=='safe'||job.sync_options.conflict_policy!=='manual'||!job.sync_options.conflict_copy)throw Error('多端同步仅支持文件夹、手动处理冲突并保留冲突副本');}
  if(mode!=='archive'){const commands=['before_command','after_command','failure_command'];if(syncBefore.i.disabled&&commands.some(k=>String(syncOptions[k]||'').trim())&&!await uiConfirm('当前连接方式不支持 SSH 命令，保存后将清除原有同步执行命令。确认继续？',{title:'不适用的同步命令',confirmText:'继续保存',tone:'warning'}))return;if(commands.some(k=>job.sync_options[k].trim())&&job.a.service!=='server')throw Error('同步命令仅支持 A 端 SFTP/SSH');if(commands.some(k=>job.sync_options[k].trim()&&job.sync_options[k]!==syncOptions[k])&&!await uiConfirm('命令将以 A 端已配置的 SSH 用户权限运行，可能改变系统或文件。确认保存？',{title:'确认同步 SSH 命令',confirmText:'确认保存',tone:'warning'}))return;}
  if(mode==='oneway'&&job.sync_options.target_policy==='repair'&&syncOptions.target_policy!=='repair'&&!await uiConfirm('源端内容将自动修复已同步目标的差异，覆盖前强制保存历史。确认启用？',{title:'目标端自动修复',confirmText:'确认启用',tone:'warning'}))return;
  if(mode!=='archive'&&job.sync_options.conflict_policy!=='manual'&&job.sync_options.conflict_policy!==(syncOptions.conflict_policy||'manual')&&!await uiConfirm('自动冲突处理会采用指定端内容覆盖另一端，覆盖前必须保存冲突副本。确认启用？',{title:'自动冲突处理',confirmText:'确认启用',tone:'warning'}))return;if(mode==='archive'){const next=job.archive_options,commands=['before_command','after_compress_command','after_command','failure_command'];if(commands.some(k=>next[k].trim())&&job.a.service!=='server')throw Error('执行命令仅支持 VPS 源端');if(commands.some(k=>next[k].trim()&&next[k]!==options[k])&&!await uiConfirm('命令将以已配置的 SSH 用户权限在源 VPS 执行，可能改变系统或数据。请确认命令内容及权限。',{title:'确认 VPS 执行命令',confirmText:'确认保存',tone:'warning'}))return;}if(mode==='archive'&&job.archive_options.cleanup_source){if(job.a.service!=='server')throw Error('上传后自动清理仅支持 VPS 服务器源端');if(!options.cleanup_source&&!await uiConfirm('开启后，压缩包上传且完整性校验成功时，将永久删除 VPS 上对应且内容一致的源文件，保留文件夹。请仅对已生成的备份文件目录启用，不要用于正在运行的应用或数据库。确认开启？',{title:'确认上传后清理源文件',confirmText:'开启自动清理',tone:'danger'}))return;}if(mode==='archive'&&(job.archive_options.policy==='overwrite'||job.archive_options.keep_count||job.archive_options.keep_days)&&JSON.stringify(job.archive_options)!==JSON.stringify(options)&&!await uiConfirm('覆盖会替换目标文件；保留规则会删除超过限制且归本任务所有的历史备份。确认启用？',{title:'确认备份清理与覆盖策略',confirmText:'确认',tone:'warning'}))return;if(mode!=='archive'&&job.mirror&&(!existing||!existing.mirror)&&!await uiConfirm(mode==='oneway'?'关闭增量同步后，源端已同步文件的删除将传递到目标端。目标端独有文件及冲突文件不会直接删除。':'开启同步删除后，任一端已同步文件的删除将传播到其他端。多端删除仅传播文件删除，保留目录和删除标记；与修改同时发生时需要人工处理。',{title:'确认删除同步',confirmText:'确认',tone:'warning'}))return;if(job.plan_source==='global'&&!cfg.task_plan){cfg.task_plan=defaultSystemPlan();changed(true);}await ensureSaved();const choices=a.selections();if(mode==='archive'&&choices.length>1){job.selections=choices;await call('save',{id:existing?.id,job});}else if(!existing&&choices.length>1){if(job.extra_peers?.length||job.extra_targets?.length)throw Error('多端或多目标同步每个端请选择一个文件或目录');const base=job.b.path.replace(/\/+$/,'');const drafts=choices.map(x=>({...job,name:job.name+' · '+x.path.split('/').pop(),a:{...job.a,path:x.path},b:{...job.b,path:(base?base+'/':'')+x.path.split('/').pop()},directory:x.directory}));await call('save_batch',{jobs:drafts});}else{job.selections=[];await call('save',{id:existing?.id,job});}d.close();await refresh();notice('任务已保存');}finally{save.disabled=false;}},'primary');footer.append(save);
 }

 on('unifiedTaskOverview',async()=>{const b=$('unifiedTaskOverview');b.disabled=true;try{await ensureSaved();connections=await call('connections');if(loading)await loading;await refresh();notice('任务概览已刷新。');}finally{b.disabled=false;}});
 on('unifiedTaskManage',()=>taskPanel($('unifiedActionsBar').hidden,true));
 on('unifiedAdd',()=>openEditor());
 on('unifiedParallel',async()=>{
  const current=await call('archive_parallel'),{d,body,footer}=editorModal('万物同源并行设置','',false,'taskOptionDialog unifiedSettingDialog unifiedParallelDialog');
  let limit=Number(current.limit)||2;const options=el('div',undefined,'unifiedParallelChoices');options.setAttribute('role','radiogroup');options.setAttribute('aria-label','最大并行任务数');
  for(const n of [1,2,3,4]){const label=el('label',undefined,'unifiedParallelChoice'),input=el('input');input.type='radio';input.name='unified-parallel-limit';input.value=n;input.checked=limit===n;input.addEventListener('change',()=>{if(input.checked)limit=n;});label.append(input,el('strong',String(n)),el('small',n===1?'串行':n===2?'默认':'并行'));options.append(label);}
  const card=el('section',undefined,'unifiedSettingSection');card.append(el('h3','最大并行任务数'),options,el('p','压缩上传、单向同步和双向同步共用额度。含本地端点、同源 VPS 或路径冲突的任务仍自动串行。','muted'));body.append(card);
  const save=button('保存',async()=>{save.disabled=true;try{await call('archive_parallel',{limit});d.close();notice('并行设置已保存');}finally{if(d.open)save.disabled=false;}},'primary');footer.append(save);
 });

 async function unifiedBatch(action){
   const mode=tab;await refresh();const items=jobs.filter(j=>j.mode===mode&&(action!=='Selective'||!j.copy_pending)).map(j=>({id:j.id,name:j.name,enabled:j.enabled,group:j.group||'',copy_pending:!!j.copy_pending}));
   const apply=async(operation,changes,groups)=>{await call('batch',{mode,operation,changes,groups});await refresh();notice(operation==='run'?'已加入执行队列':'任务设置已保存');};
   if(action==='Group'||action==='Selective')return taskBatchDialog(action==='Group'?'任务分组':'按需启停',items,action==='Group'?'group':'enabled',(changes,groups)=>apply(action==='Group'?'group':'enabled',changes,groups),groupCatalog[mode]||[]);
   if(!items.length){notice('暂无任务');return;}
   const run=action==='RunAll',enable=action==='EnableAll',label=run?'全部执行':enable?'全部启用':'全部停止',targets=run?items.filter(x=>x.enabled):enable?items.filter(x=>!x.copy_pending):items;
   if(!targets.length){notice('没有启用的任务');return;}
   if(await uiConfirm(label+' '+targets.length+' 项任务？'+(!run&&!enable?'正在运行的任务将关闭本任务连接并停止，已完成及可恢复的数据会保留。':''),{title:label,confirmText:label,tone:'warning'}))await apply(run?'run':'enabled',targets.map(x=>({id:x.id,enabled:enable})));
 }
 for(const action of ['Group','Selective','EnableAll','StopAll','RunAll'])on('unified'+action,()=>unifiedBatch(action));
 window.ipUnified={show:async(mode=tab)=>{if(!Object.hasOwn(labels,mode))return;if(tab!==mode){dragMode=null;const filter=$('unifiedGroupFilter');if(filter)groupFilters[tab]=filter.value;tab=mode;if(filter){filter.replaceChildren(new Option('全部分组',''),new Option(groupFilters[tab]||'',groupFilters[tab]||''));filter.value=groupFilters[tab]||'';}}render();try{connections=await call('connections');await refresh();}catch(e){fail(e);}}};
 function scheduleUnifiedRefresh(){setTimeout(()=>{if(Object.hasOwn(unifiedViewRoutes,activeView))refresh().catch(()=>{});scheduleUnifiedRefresh();},readSystemPreferences().unifiedRefreshSeconds*1000);}scheduleUnifiedRefresh();
 render();
})();
