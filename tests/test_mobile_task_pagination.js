/* Regression for the actual pagination entry, including resizing between PC and mobile. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../app/static/ui.js'),'utf8');
const layout=fs.readFileSync(path.join(__dirname,'../app/static/layout-preferences.js'),'utf8');
const get=(source,start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
const entries=()=>Array.from({length:35},()=>({hidden:false,matches:()=>true}));
const win={innerWidth:390,getComputedStyle:()=>({getPropertyValue:()=>String(defaultCount)})};
let defaultCount=6,draws=0;
const prefs={},nodes={},workspace={scrollTop:0};
for(const id of ['tasks','dnsTasks','unifiedContent']){
 const root={id,dataset:id==='unifiedContent'?{pageKey:'unifiedContent.archive'}:{},children:entries(),nextElementSibling:null,after(p){this.nextElementSibling=p;}};
 nodes[id]=root;
}
const refs=new Function('document','window','uiPageState','listPager','taskPageFooter',
 get(layout,'function taskPageFit(','function overviewPageFit(')+
 get(src,'function pageSlice(','const sharedPageState=')+
 'const validPageSize=n=>Number.isInteger(n)&&n>=1&&n<=1000;'+
 get(src,'const sharedPageState=','var taskPaginationFrame=')+
 get(src,'function paginateRendered(','function selectOverviewPage(')+
 'return {paginateRendered,getSharedPageState};'
)({getElementById:id=>nodes[id],querySelector:s=>s==='.workspace'?workspace:null},win,(id,size=20)=>({page:1,size:prefs[id]??size,preferenceKey:id}), (total,state,draw)=>{
 draws++;
 const p={classList:{contains:v=>v==='listPager'},fixed:!!state.fixedSize,size:state.size,page:state.page,replaceWith(n){nodes[state.preferenceKey.split('.')[0]].nextElementSibling=n;},choose(size){assert.ok(!state.fixedSize);prefs[state.preferenceKey]=size;state.size=size;state.page=1;draw();},next(){state.page++;draw();}};
 return p;
},()=>{});
for(const [id,root] of Object.entries(nodes)){
 const key=root.dataset.pageKey||id;
 const count=()=>root.children.filter(n=>!n.hidden).length;
 refs.paginateRendered(root);
 assert.equal(count(),6);
 assert.equal(root.nextElementSibling.fixed,false);
 root.nextElementSibling.choose(20);assert.equal(count(),20);
 workspace.scrollTop=500;root.nextElementSibling.next();assert.equal(count(),15);assert.equal(workspace.scrollTop,0);
 root.taskPaginationRefresh();assert.equal(count(),15);
 win.innerWidth=1280;defaultCount=8;
 root.taskPaginationRefresh();assert.equal(root.nextElementSibling.fixed,true);assert.equal(count(),8);
 win.innerWidth=390;defaultCount=6;
 root.taskPaginationRefresh();assert.equal(root.nextElementSibling.fixed,false);assert.equal(root.nextElementSibling.size,20);
 assert.equal(refs.getSharedPageState(key).size,20);
}
nodes.unifiedContent.dataset.pageKey='unifiedContent.twoway';
defaultCount=13;
refs.paginateRendered(nodes.unifiedContent);
assert.equal(nodes.unifiedContent.children.filter(n=>!n.hidden).length,13);
assert.equal(nodes.unifiedContent.nextElementSibling.fixed,false);
assert.ok(draws>=15);
console.log('Mobile selectable pagination / desktop fixed page size / resize / remembered selection: passed');
