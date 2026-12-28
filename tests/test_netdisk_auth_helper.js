'use strict';
const assert=require('node:assert/strict');
const {PROVIDERS,cookieHeader,inspectForm,fillForm,validContext,init}=require('../app/static/netdisk-auth-helper/popup.js');
const fs=require('node:fs');
const manifest=JSON.parse(fs.readFileSync(require('node:path').join(__dirname,'../app/static/netdisk-auth-helper/manifest.json'),'utf8'));
assert.deepEqual(manifest.permissions,['activeTab','scripting','cookies']);
assert.ok(!manifest.background&&!manifest.content_scripts&&!manifest.host_permissions);
assert.deepEqual(manifest.optional_host_permissions,Object.values(PROVIDERS).map(p=>p.origin));
assert.equal(cookieHeader([
 {name:'BDUSS',value:'test-login',path:'/'},
 {name:'STOKEN',value:'test-session',path:'/api'},
 {name:'expired',value:'bad',expirationDate:1},
 {name:'partition',value:'bad',partitionKey:{topLevelSite:'https://example.test'}},
 {name:'invalid',value:'a\r\nb'},
]),'STOKEN=test-session; BDUSS=test-login');
assert.throws(()=>cookieHeader([{name:'empty',value:'bad;injection'}]));
const info={origin:'http://192.168.1.10:8080',provider:'baidu',nonce:'test-nonce',userAgent:'Browser/1'};
const tab={id:7,url:info.origin+'/'};
assert.equal(validContext(info,tab),true);
assert.equal(validContext(info,{...tab,url:'https://example.test/'}),false);
assert.equal(validContext({...info,provider:'__proto__'},tab),false);
const events=[];
const field={dataset:{netdiskCookie:'baidu'},value:'',dispatchEvent:e=>events.push(e.type)};
const agent={value:'',dispatchEvent:e=>events.push(e.type)};
const dialog={dataset:{netdiskNonce:'test-nonce'},querySelector:s=>s.includes('password')?field:agent};
global.document={querySelector:()=>dialog,getElementById:()=>({})};
global.location={origin:info.origin};Object.defineProperty(global,'navigator',{configurable:true,value:{userAgent:'Browser/1'}});
assert.deepEqual(inspectForm(),info);
assert.equal(fillForm({...info,nonce:'stale'},'BDUSS=test-session','Browser/1'),false);
assert.equal(field.value,'');
assert.equal(fillForm({...info,provider:'quark'},'BDUSS=test-session','Browser/1'),false);
assert.equal(fillForm({...info,origin:'https://example.test'},'BDUSS=test-session','Browser/1'),false);
assert.equal(fillForm(info,'BDUSS=test-session','Browser/1'),true);
assert.equal(field.value,'BDUSS=test-session');assert.equal(agent.value,'Browser/1');assert.deepEqual(events,['input','input']);
function makeDoc(){
 const nodes={};return {nodes,getElementById(id){return nodes[id]??=( {textContent:'',disabled:false,checked:false,classList:{toggle(){}}} );}};
}
async function run(allowed,context=info){
 const doc=makeDoc(),calls=[];
 const api={
  tabs:{query:async()=>[tab],create:async input=>calls.push(['login',input.url])},
  scripting:{executeScript:async input=>{
   calls.push(['script',input.func.name,input.target.tabId]);
   if(input.func.name==='inspectForm')return [{result:context}];
   assert.equal(input.func.name,'fillForm');assert.deepEqual(input.args[0],{origin:info.origin,provider:'baidu',nonce:'test-nonce'});
   assert.equal(input.args[1],'BDUSS=own-session; STOKEN=own-token');return [{result:true}];
  }},
  permissions:{request:async input=>{calls.push(['permission',input.origins]);return allowed;}},
  cookies:{
   getAllCookieStores:async()=>[{id:'other',tabIds:[11]},{id:'selected',tabIds:[7]}],
   getAll:async input=>{calls.push(['cookies',input]);assert.equal(input.storeId,'selected');assert.equal(input.url,PROVIDERS.baidu.api);return [{name:'BDUSS',value:'own-session',path:'/'},{name:'STOKEN',value:'own-token',path:'/'}];}
  }
 };
 await init(api,doc);
 assert.deepEqual(calls,[['script','inspectForm',7]]);
 assert.equal(doc.nodes.import.disabled,true);
 if(!context){
  assert.equal(doc.nodes.login.disabled,true);
  assert.equal(doc.nodes.agree.disabled,true);
  assert.match(doc.nodes.status.textContent,/请先打开/);
  return;
 }
 assert.match(doc.nodes.target.textContent,/192\.168\.1\.10/);
 assert.equal(doc.nodes.login.disabled,false,'recognized form must immediately enable login');
 assert.equal(doc.nodes.agree.disabled,false,'recognized form must immediately enable consent');
 await doc.nodes.login.onclick();
 assert.deepEqual(calls.pop(),['login',PROVIDERS.baidu.login]);
 doc.nodes.agree.checked=true;doc.nodes.agree.onchange();assert.equal(doc.nodes.import.disabled,false);
 await doc.nodes.import.onclick();
 assert.deepEqual(calls[1],['permission',['https://pan.baidu.com/*']]);
 if(allowed){assert.equal(calls[2][0],'cookies');assert.deepEqual(calls[3],['script','fillForm',7]);assert.ok(doc.nodes.status.textContent.includes('已填入'));}
 else assert.equal(calls.length,2);
 assert.equal(doc.nodes.agree.checked,false);
}
(async()=>{await run(true);await run(false);await run(false,null);console.log('netdisk authorization helper permission and form scoping passed');})().catch(e=>{console.error(e.message);process.exitCode=1;});
