'use strict';
// Only explicit POST requests check GitHub or install. GET polls local status.
let systemUpdate=null, updatePolling=false, updateRequested=false, updateSending=false, updateGeneration=0,updateInterruptedAt=0;
const updateActive=()=>updateRequested||['queued','installing'].includes(systemUpdate?.phase);
function updateDisplay(s){
  const mismatch=s.check_mode!=='manual'&&!['unconfigured','offline'].includes(s.phase);
  const states={unconfigured:['未配置','warn','尚未启用升级服务。'],offline:['服务离线','bad','升级服务未响应。'],queued:['等待处理','busy','正在等待升级服务…'],checking:['检查中','busy','正在检查更新…'],installing:['升级中','busy','正在升级，请勿关闭服务器。'],available:['发现新版本','warn','有新版本可用。'],package_required:['需完整包升级','warn','发现新版本，但 Windows 启动器或运行环境已变更，请使用新版完整安装包。'],ready:s.last_check?['已是最新','good','当前已是最新版本。']:['未检查','neutral','尚未检查更新。'],success:['升级成功','good','已升级至最新版本。'],rolled_back:['已回滚','bad','升级失败，已恢复上一版本。'],error:['操作失败','bad','操作失败，请查看详情。']};
  return mismatch?['服务需修复','warn',s.current===s.latest?'程序已是最新；升级服务仍为旧版。':'宿主机升级服务仍为旧版。']:(states[s.phase]||['状态未知','neutral','暂时无法读取更新状态。']);
}
function showUpdateState(s){
  systemUpdate=s;const newer=['available','package_required'].includes(s.phase)&&s.latest!==s.current;$('sidebarUpdateDot').hidden=!newer;$('sidebarUpdate').title=newer?'发现新版本 V'+s.latest:'系统更新';
  const [label,tone,message]=updateDisplay(s);
  $('updateBadge').textContent=label;$('updateBadge').dataset.tone=tone;
  for(const version of document.querySelectorAll('[data-current-version]'))version.textContent='V'+s.current;
  $('updateLatest').textContent=s.latest?'V'+s.latest:'—';
  $('updateMessage').textContent=message;
  const notes=$('updateReleaseNotes'),list=$('updateReleaseList');list.replaceChildren();const lines=Array.isArray(s.release_notes)?s.release_notes.filter(x=>typeof x==='string'&&x.trim()).slice(0,3):[];for(const line of lines)list.append(el('li',line.slice(0,80)));notes.hidden=!lines.length;
  $('updateLastCheck').textContent=s.last_check?new Date(s.last_check*1000).toLocaleString():'—';
  $('updateService').textContent=s.check_mode==='manual'&&!['offline','unconfigured'].includes(s.phase)?'就绪 · 手动模式':label;
  $('updateDetailMessage').textContent=[s.message,...(Array.isArray(s.steps)?s.steps:[])].filter(Boolean).join(' · ')||'—';if(['rolled_back','error'].includes(s.phase)){$('updateMessage').textContent=s.failure||s.message||message;}
  $('updateRepair').hidden=s.check_mode==='manual'&&!['offline','unconfigured'].includes(s.phase);
  $('updateLatest').classList.toggle('updateSameVersion',!!s.latest&&s.latest===s.current);
  $('updateInstall').hidden=s.phase!=='available';
  $('updatePackageLink').hidden=s.phase!=='package_required';
  const busy=updateSending||['unconfigured','offline','queued','checking','installing'].includes(s.phase)||s.check_mode!=='manual';
  $('updateCheck').disabled=busy;
  $('updateInstall').disabled=busy||s.phase!=='available';
  if(updateRequested&&['success','rolled_back','error','ready'].includes(s.phase)){
    updateRequested=false;
    if(s.phase==='success')location.reload();
  }
}
async function refreshSystemUpdate(){
  if(updatePolling||updateSending)return;
  updatePolling=true;
  const generation=updateGeneration;
  try{
    const r=await fetch('/api/system-update',{cache:'no-store'});
    if(r.status===401&&updateRequested){location.reload();return;}
    if(!r.ok)throw Error('更新服务暂不可用（HTTP '+r.status+'）');
    const type=r.headers.get('content-type')||'';if(!type.toLowerCase().includes('application/json'))throw Error('更新服务返回了非 JSON 响应，请检查反向代理或登录状态');
    let s;try{s=await r.json();}catch(_){throw Error('更新服务状态响应不完整');}
    if(!s||typeof s!=='object'||typeof s.phase!=='string'||typeof s.current!=='string')throw Error('更新服务状态格式无效');
    updateInterruptedAt=0;if(!updateSending&&generation===updateGeneration)showUpdateState(s);
  }catch(e){if(!updateSending&&generation===updateGeneration){if(!updateInterruptedAt)updateInterruptedAt=Date.now();const waiting=updateActive()&&Date.now()-updateInterruptedAt<180000;$('updateBadge').textContent=waiting?'等待恢复':'连接异常';$('updateBadge').dataset.tone=waiting?'busy':'bad';$('updateMessage').textContent=waiting?'后端正在重启，正在等待服务恢复…':'暂时无法读取更新状态，请检查升级服务。';$('updateDetailMessage').textContent=waiting?'服务恢复后自动重新读取更新状态。':e.message;$('updateCheck').disabled=true;$('updateInstall').disabled=true;}}
  finally{updatePolling=false;}
}
async function sendUpdate(action){
  if(updateSending||!systemUpdate)return;
  if(action==='install'&&(systemUpdate.phase!=='available'||$('updateInstall').disabled))return;
  if(action==='check'&&$('updateCheck').disabled)return;
  updateSending=true;updateGeneration++;
  $('updateCheck').disabled=true;$('updateInstall').disabled=true;
  try{
    if(action==='install'){
      if(dirty||saving||saveFlight){notice('请先完成当前配置保存',true);return;}
      if(!await uiConfirm('请先关闭文件编辑窗口，升级期间服务会短暂重启。',{title:'在线更新',confirmText:'立即升级',tone:'warning',update:{current:systemUpdate.current,latest:systemUpdate.latest,notes:systemUpdate.release_notes}}))return;
    }
    const payload={action,...(action==='install'?{sha:systemUpdate.sha}:{})};
    const r=await fetch('/api/system-update',{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify(payload)});
    if(!r.ok){let msg='更新请求失败（HTTP '+r.status+'）';try{const error=await r.json();if(error.error)msg=error.error;}catch(_){}throw Error(msg);}
    updateRequested=action==='install';let s;try{s=await r.json();}catch(_){systemUpdate={...systemUpdate,phase:'queued'};return;}if(s&&typeof s.phase==='string')systemUpdate=s;
  }finally{updateSending=false;showUpdateState(systemUpdate);refreshSystemUpdate();}
}
on('updateCheck',()=>sendUpdate('check'));on('updateInstall',()=>sendUpdate('install'));
window.openUpdateDialog=()=>{const d=$('updateDialog');if(!d.open)d.showModal();refreshSystemUpdate();};on('sidebarUpdate',window.openUpdateDialog);on('updateClose',()=>$('updateDialog').close());
async function autoCheckUpdate(){await refreshSystemUpdate();if(!systemUpdate||updateSending||$('updateCheck').disabled||['available','package_required'].includes(systemUpdate.phase))return;const last=Number(systemUpdate.last_check)||0;if(Date.now()/1000-last>=(systemUpdate.phase==='error'?3600:1800))await sendUpdate('check');}
setInterval(refreshSystemUpdate,3000);setInterval(()=>autoCheckUpdate().catch(()=>{}),60000);autoCheckUpdate().catch(()=>{});
