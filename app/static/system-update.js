'use strict';
// Host update service: authenticated fixed commands, no credentials in browser.
let systemUpdate=null, updatePolling=false, updateRequested=false;
function showUpdateState(s){
  systemUpdate=s;
  $('updateVersions').textContent='当前版本 V'+s.current+(s.latest?' · 最新版本 V'+s.latest:'');
  $('updateMessage').textContent=(s.check_mode!=='manual'&&!['unconfigured','offline'].includes(s.phase)?'宿主机升级服务仍为旧版，请按安装说明更新一次。 ': '')+(s.message||'等待检测');
  const busy=['unconfigured','offline','queued','checking','installing'].includes(s.phase);
  $('updateCheck').disabled=busy;
  $('updateInstall').disabled=s.phase!=='available';
  if(updateRequested&&['success','rolled_back','error','ready'].includes(s.phase)){
    updateRequested=false;
    if(s.phase==='success')location.reload();
  }
}
async function refreshSystemUpdate(){
  if(updatePolling||(!updateRequested&&activeView!=='settings'))return;
  updatePolling=true;
  try{
    // Do not clear the remembered page during a transient backend restart.
    const r=await fetch('/api/system-update',{cache:'no-store'});
    if(r.status===401&&updateRequested){location.reload();return;}
    if(!r.ok)throw Error('更新服务暂不可用');
    showUpdateState(await r.json());
  }catch(e){$('updateMessage').textContent=updateRequested?'升级中，正在等待服务恢复…':e.message;}
  finally{updatePolling=false;}
}
async function sendUpdate(action){
  if(action==='install'){
    if(dirty||saving||saveFlight){notice('请先完成当前配置保存',true);return;}
    if(!systemUpdate||!await uiConfirm('升级到 V'+systemUpdate.latest+'？请先关闭全部文件编辑窗口。服务会短暂重启。',{title:'系统更新',confirmText:'立即升级',tone:'warning'}))return;
  }
  const s=await api('/api/system-update',{action,...(action==='install'?{sha:systemUpdate.sha}:{})});
  updateRequested=action==='install';showUpdateState(s);
}
on('updateCheck',()=>sendUpdate('check'));on('updateInstall',()=>sendUpdate('install'));
setInterval(refreshSystemUpdate,3000);refreshSystemUpdate();
