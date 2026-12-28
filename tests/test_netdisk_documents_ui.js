/* Test the actual file manager's default/open-with editor routing without
   starting a provider or ONLYOFFICE server. */
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/ui.js'),'utf8');
const lines=source.split('\n');
const get=prefix=>{const line=lines.find(s=>s.startsWith(prefix));assert.ok(line,prefix);return line;};
const ctx=vm.createContext({console,encodeURIComponent,JSON});
vm.runInContext(`
const scope={service:'netdisk',profile_id:'cloud'};
const fmState={scope};
const item=ext=>({name:'doc.'+ext,path:'folder/doc.'+ext,id:'native-id'});
let officeEnabled=false,calls=[],tab,cards=[];
const root={isConnected:true};
const fmImageSupported=p=>/\\.png$/.test(p);
const fmVisible=()=>[];
const fmMediaKind=()=>false;
const extText=p=>/\\.(csv|txt)$/.test(p);
const extPlain=extText;
const extPreview=p=>/\\.(pdf|png)$/.test(p);
const extOffice=p=>/\\.(xlsx|docx|pptx)$/.test(p);
const extLegacyOffice=p=>/\\.(xls|xlsm|doc)$/.test(p);
const fmImagePreview=(item,scope)=>calls.push(['image',item,scope]);
const fmDownload=(item,scope)=>calls.push(['download',item,scope]);
const fmReload=()=>{};
const fmCall=(action,scope,obj)=>calls.push([action,scope,obj]);
const fileEditDialog=(path,operate)=>operate({action:'read',path});
const editorsCall=async(action,req)=>{calls.push([action,req]);return {office_enabled:officeEnabled,session:'test-session'}};
const window={open:()=>tab={opener:{},location:{href:''},close(){}}};
const notice=(message)=>{throw Error(message)};
const el=(tag,text)=>({tag,text,children:[],append(...x){this.children.push(...x)}});
const button=(text,run)=>({text,run,children:[],append(...x){this.children.push(...x)}});
const editorModal=(title)=>({d:{open:true,close(){}},body:{append(...x){if(title==='打开方式')cards.push(...x)}},footer:{append(){}}});
`+[get('async function fmLaunch('),get('function fmTableEditor('),get('async function fmOpenEditor('),get('async function fmOpenWith(')].join('\n')+`
globalThis.testApi={item,scope,fmOpenEditor,fmOpenWith,reset(){calls=[];tab=null;cards=[]},setOffice(value){officeEnabled=value},calls:()=>calls,href:()=>tab&&tab.location.href,choice:title=>cards.find(x=>x.children[0]?.children[0]?.text===title)};
`,ctx);
const t=ctx.testApi;
(async()=>{
  t.reset();await t.fmOpenEditor(t.item('csv'),t.scope);assert.equal(t.calls()[0][0],'read');assert.equal(t.calls()[0][2].item_id,'native-id');
  t.reset();await t.fmOpenEditor(t.item('xlsx'),t.scope);assert.equal(t.calls()[1][0],'read');assert.equal(t.calls()[1][2].path,'folder/doc.xlsx');
  t.reset();t.setOffice(true);await t.fmOpenEditor(t.item('xlsx'),t.scope);assert.equal(t.calls()[1][0],'start');assert.equal(t.calls()[1][1].kind,'office');assert.equal(t.calls()[1][1].item_id,'native-id');assert.equal(t.href(),'/editor/office#test-session');
  t.reset();await t.fmOpenEditor(t.item('pdf'),t.scope);assert.equal(JSON.parse(decodeURIComponent(t.href().split('#')[1])).item_id,'native-id');
  t.reset();await t.fmOpenEditor(t.item('png'),t.scope);assert.equal(t.calls()[0][0],'image');
  t.reset();await t.fmOpenWith(t.item('xlsx'));const choice=t.choice('表格编辑器');assert.ok(choice&&!choice.disabled);await choice.run();assert.equal(t.calls()[1][2].item_id,'native-id');
  console.log('native cloud document editor routing passed');
})().catch(e=>{console.error(e);process.exitCode=1});
