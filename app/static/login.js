'use strict';
const byId=id=>document.getElementById(id), form=byId('loginForm'), password=byId('password'), error=byId('loginError'), submit=byId('submit');
// Switching instances passes names and origins only, never credentials.
const instanceHash=location.hash.startsWith('#ipsync-instances=')&&location.hash.length<=16000?location.hash:'';
const instanceTarget=byId('instanceLoginTarget');
if(instanceHash){instanceTarget.hidden=false;instanceTarget.textContent='当前登录实例：'+location.origin;
    // A cross-site top-level navigation may omit SameSite=Strict cookies.
    // Check the existing session from the new origin before asking to log in again.
    if(location.pathname==='/')fetch('/api/status',{cache:'no-store',credentials:'same-origin'}).then(r=>{if(r.ok){const key='ipsync.instanceLoginChecked';try{if(sessionStorage.getItem(key)===instanceHash)return;sessionStorage.setItem(key,instanceHash);}catch{}location.reload();}}).catch(()=>{});
}
function theme(){let current;try{current=localStorage.getItem('ipsync-login-theme');}catch{}document.documentElement.classList.toggle('dark',current?current==='dark':matchMedia('(prefers-color-scheme: dark)').matches);}
theme();byId('loginTheme').addEventListener('click',()=>{const dark=document.documentElement.classList.toggle('dark');try{localStorage.setItem('ipsync-login-theme',dark?'dark':'light');}catch{}});
byId('eye').addEventListener('click',()=>{const visible=password.type==='password';password.type=visible?'text':'password';byId('eye').setAttribute('aria-pressed',String(visible));byId('eye').setAttribute('aria-label',visible?'隐藏密码':'显示密码');});
form.addEventListener('submit',async e=>{e.preventDefault();if(submit.disabled)return;submit.disabled=true;submit.textContent='登录中…';error.hidden=true;try{const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json','X-Sync-Console':'1'},body:JSON.stringify({username:byId('username').value,password:password.value})});const data=await r.json();if(!r.ok)throw new Error(data.error||'登录失败');password.value='';for(const key of ['activeView','overviewGroup','activeProfiles','settingsPage','viewEpoch']){try{sessionStorage.removeItem('ipsync.'+key);}catch(_){}try{localStorage.removeItem('ipsync.'+key);}catch(_){}}try{const epoch=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);localStorage.setItem('ipsync.viewEpoch',epoch);sessionStorage.setItem('ipsync.viewEpoch',epoch);}catch(_){}if(location.pathname==='/'&&instanceHash)location.reload();else location.replace('/'+instanceHash);}catch(e){error.textContent=e.message;error.hidden=false;submit.disabled=false;submit.textContent='登 录';}});
