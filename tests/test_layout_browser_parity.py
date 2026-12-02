"""Chromium layout parity: real console HTML/CSS, isolated read-only frame.
Uses local static assets only; no credentials, remote services or business requests.
"""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
SHELL = re.sub(r"<script\b[^>]*>.*?</script>", "", HTML, flags=re.S|re.I)
CHECK = r"""
async ({html,target,width,height,pinned,theme,density,custom})=>{
 const root=spacingPages[target].root,device='desktop';
 const current=document.querySelector(root);
 for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==current;
 // Mount representative real DOM nodes so every detailed control is checked against a rendered element.
 if(target==='overview'){
  const row=document.createElement('div');row.className='stateRow';row.innerHTML='<div class="stateName"><div><strong>布局测试</strong><p class="muted">说明</p></div></div><span class="taskIcon">●</span><div class="ipMetric"><strong>12</strong></div><div class="actions"><button>查看</button></div>';
  document.getElementById('statusList').replaceChildren(row);
 }
 if(target==='tasksView'){
  document.getElementById('tasks').innerHTML='<article class="task"><div class="taskHead"><div class="taskIdentity"><strong>布局测试</strong><small>说明</small></div></div><div class="taskBody"><div class="taskCardDetails"><div class="taskCardInfo"><div class="taskCardPair"><small class="muted">标签</small><span>内容</span></div></div><div class="taskCardRun"><span class="tag">运行中</span><span class="muted">最近执行</span></div><div class="taskCardMetrics"><div class="ipMetric"><small class="ipMetricLabel">指标</small><strong>12</strong></div></div></div></div><div class="taskCardFooter"><button>执行</button></div></article>';
 }
 if(target==='quality'){
  const body=document.querySelector('#qualityStatusModule .qualityBody'),grid=document.createElement('div');grid.className='qualityRankGrid';
  grid.innerHTML='<div class="qualityRankRow"><span class="qualityRankNumber">01</span><div class="qualityRankDetail"><div class="qualityRankLine"><strong class="qualityRankName">地区</strong><div class="qualityRankStats"><b class="qualityRankCount">12</b><span class="qualityRankShare">10%</span></div></div></div><div class="qualityRankActions"><button>查看</button></div></div>';
  body.append(grid);
 }
 if(target==='filesView'){
  const host=document.getElementById('fmDesktop'),windowNode=document.createElement('div');windowNode.className='fmWindow';
  windowNode.innerHTML='<table class="fmTable"><thead><tr><th>名称</th></tr></thead><tbody><tr><td>文件</td></tr></tbody></table>';host.replaceChildren(windowNode);
 }
 if(target==='terminalHosts'){
  const wrap=document.createElement('div');wrap.className='termHostTableWrap';
  wrap.innerHTML='<table><thead><tr><th>主机</th></tr></thead><tbody><tr><td><button>检测</button></td></tr></tbody></table>';document.getElementById('serverPanel').append(wrap);
 }
 if(target==='logsView'){
  const body=document.querySelector('.logDataTable tbody');if(body)body.innerHTML='<tr><td>日志</td><td><button>查看</button></td></tr>';
 }
 current.hidden=false;
 if(root==='#overview'){
  const q=target==='quality';
  for(const id of ['overviewMetrics','syncStatusModule','dnsStatusModule'])document.getElementById(id).hidden=q;
  document.getElementById('qualityStatusModule').hidden=!q;
 }
 if(target.startsWith('setting'))current.dataset.settingPage=target.slice(7,8).toLowerCase()+target.slice(8);
 if(target.startsWith('terminal')){
  document.getElementById('termMain').hidden=target!=='terminalMain';
  document.getElementById('serverPanel').hidden=target!=='terminalHosts';
  document.getElementById('termAux').hidden=!['terminalCommands','terminalSettings'].includes(target);
 }
 document.documentElement.dataset.theme=theme;
 document.documentElement.dataset.systemDensity=density;
 document.documentElement.style.setProperty('--system-font-scale','1.15');
 document.body.dataset.spacingActive=target;
 localStorage.setItem('ipsync.navPinned',String(pinned));
 layoutPreviewNavigation(document,901,pinned);
 const values=custom?Object.fromEntries(['top','left','right','bottom','cardX','cardY','cardPadding','moduleGap','moduleWidth','cardColumns'].map((f,i)=>['spacing.'+device+'.global.'+f,[7,13,17,9,11,12,15,10,100,0][i]])):{};
 if(custom&&target==='overview')Object.assign(values,{'spacing.desktop.overviewSync.rowMinHeight':52,'spacing.desktop.overviewSync.rowTitleSize':14.5,'spacing.desktop.overviewSync.rowActionHeight':32,'spacing.desktop.overviewSync.rowIconSize':38,'spacing.desktop.overviewSync.headingPadY':6});
 if(custom&&target==='tasksView')Object.assign(values,{'spacing.desktop.tasksView.headingActionHeight':36,'spacing.desktop.tasksView.taskHeadPadX':15,'spacing.desktop.tasksView.taskInfoGap':6.5,'spacing.desktop.tasksView.taskInfoLabelSize':10.5,'spacing.desktop.tasksView.taskMetricLabelSize':9.5,'spacing.desktop.tasksView.taskMetricValueSize':16.5,'spacing.desktop.tasksView.taskStatusSize':12.5,'spacing.desktop.tasksView.taskFooterActionHeight':34});
 if(custom&&target==='quality')Object.assign(values,{'spacing.desktop.qualityRank.rowTitleSize':15.5,'spacing.desktop.qualityRank.rowMetricSize':17.5,'spacing.desktop.qualityRank.rowActionHeight':32,'spacing.desktop.qualityToolbar.headingActionHeight':38});
 if(custom&&target==='filesView')Object.assign(values,{'spacing.desktop.filesView.tableHeadHeight':42,'spacing.desktop.filesView.tableHeadFontSize':13.5,'spacing.desktop.filesView.rowPadY':8.5});
 if(custom&&target==='terminalHosts')Object.assign(values,{'spacing.desktop.terminalHosts.tableHeadFontSize':13.5,'spacing.desktop.terminalHosts.rowActionHeight':35});
 if(custom&&target==='logsView')Object.assign(values,{'spacing.desktop.logsView.rowPadX':14.5,'spacing.desktop.logsView.rowActionHeight':33});
 const style=document.createElement('style');style.textContent=spacingCSS(values,device,target);document.head.append(style);
 const snapshot=lpCopyNode(current);
 const frame=document.createElement('iframe');frame.setAttribute('sandbox','allow-same-origin');
 frame.style.cssText='position:fixed;left:0;top:0;box-sizing:content-box;border:0;padding:0;width:'+width+'px;height:'+height+'px;transform-origin:top left;transform:scale(.25);pointer-events:none';
 const loaded=new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('preview load timeout')),10000);frame.onload=()=>{if(frame.contentDocument?.documentElement?.dataset.layoutPreview===target){clearTimeout(timer);resolve();}}});
 frame.srcdoc=layoutPreviewDocument(html,target,device,layoutPreviewAppearance(),{root:snapshot,sidebar:lpSnapshot('appSidebar'),navOpen:lpSnapshot('navOpen'),nodes:{},countries:[],total:0});
 document.body.append(frame);await loaded;
 const d=frame.contentDocument,w=frame.contentWindow;
 d.getElementById('layoutPreviewRules').textContent=spacingCSS(values,device,target);
 layoutPreviewNavigation(d,901,pinned);
 await Promise.all([document.fonts.ready,d.fonts.ready]);
 await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
 function measure(doc,win,sel){
  const n=doc.querySelector(sel);if(!n||!n.getClientRects().length)return null;
  const r=n.getBoundingClientRect(),s=win.getComputedStyle(n);
  return {rect:[r.left,r.top,r.width,r.height],style:['display','gridTemplateColumns','columnGap','rowGap','paddingTop','paddingRight','paddingBottom','paddingLeft','marginTop','marginRight','marginBottom','marginLeft','fontSize','lineHeight'].map(k=>s[k])};
 }
 const selectors=['.workspace','main',root,root+' > .pageHead',root+' > .modulePageNav',root+' > .panel',root+' .metric',root+' .metrics',root+' .formgrid',root+' .task',root+' .qualityToolbar'];
 const diffs=[];
 for(const sel of new Set(selectors)){
  const a=measure(document,window,sel),b=measure(d,w,sel);
  if(!a&&!b)continue;
  if(!a||!b||a.rect.some((n,i)=>Math.abs(n-b.rect[i])>1.1)||JSON.stringify(a.style)!==JSON.stringify(b.style))diffs.push({sel,a,b});
 }
 if(w.innerWidth!==width||w.innerHeight!==height)diffs.push({viewport:[w.innerWidth,w.innerHeight],expected:[width,height]});
 if(custom){
  const fieldChecks={
   overview:[['#statusList > .stateRow','minHeight','52px'],['#statusList .stateName strong','fontSize','14.5px'],['#statusList .taskIcon','width','38px'],['#syncStatusModule .moduleHeading','paddingTop','6px'],['#statusList .actions button','height','32px']],
   tasksView:[['#tasks > .task .taskHead','paddingLeft','15px'],['#tasks > .task .taskCardInfo','gap','6.5px'],['#tasks > .task .taskCardPair small','fontSize','10.5px'],['#tasks > .task .taskCardRun > span','fontSize','12.5px'],['#tasks > .task .taskCardMetrics .ipMetricLabel','fontSize','9.5px'],['#tasks > .task .taskCardMetrics .ipMetric > strong','fontSize','16.5px'],['#tasks > .task .taskCardFooter button','height','34px'],['#tasksView > .pageHead > button','height','36px']],
   quality:[['#qualityStatusModule .qualityRankName','fontSize','15.5px'],['#qualityStatusModule .qualityRankCount','fontSize','17.5px'],['#qualityStatusModule .qualityRankActions button','height','32px'],['#qualityStatusModule .qualityToolbar button','height','38px']],
   filesView:[['#fmDesktop .fmWindow .fmTable thead th','height','42px'],['#fmDesktop .fmWindow .fmTable thead th','fontSize','13.5px'],['#fmDesktop .fmWindow .fmTable tbody tr td','paddingTop','8.5px']],
   terminalHosts:[['#serverPanel .termHostTableWrap thead th','fontSize','13.5px'],['#serverPanel .termHostTableWrap tbody tr button','height','35px']],
   logsView:[['.logDataTable tbody tr td','paddingLeft','14.5px'],['.logDataTable tbody tr button','height','33px']]
  }[target]||[];
  for(const [sel,property,expected] of fieldChecks){
   const a=window.getComputedStyle(document.querySelector(sel))[property],b=w.getComputedStyle(d.querySelector(sel))[property];
   if(a!==expected||b!==expected)diffs.push({manualControl:{target,sel,property,expected,source:a,preview:b}});
  }
 }
 if(document.body.scrollWidth<1280||d.body.scrollWidth<1280)diffs.push({fixedCanvas:[document.body.scrollWidth,d.body.scrollWidth],expectedMinimum:1280});
 if(target==='overview'){
  const grid=d.querySelector('#overviewMetrics'),cards=[...grid.querySelectorAll('.metric')],r=grid.getBoundingClientRect(),last=cards.at(-1).getBoundingClientRect();
  if(cards.length!==4||Math.abs(r.right-last.right)>1.1||cards.some(n=>Math.abs(n.getBoundingClientRect().width-cards[0].getBoundingClientRect().width)>1.1))diffs.push({metricGrid:'four equal cards must fill the row',grid:r.width,cardWidths:cards.map(n=>n.getBoundingClientRect().width),unused:r.right-last.right});
 }
 frame.remove();style.remove();
 return diffs;
}
"""

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        def route_handler(route):
            path=route.request.url.split("?",1)[0].removeprefix("http://ipsync.test/")
            if path=="":
                route.fulfill(status=200,content_type="text/html; charset=utf-8",body=SHELL)
            elif path in {"ui.css","help-ui.css"}:
                route.fulfill(status=200,content_type="text/css; charset=utf-8",body=(STATIC/path).read_text(encoding="utf-8"))
            else:
                route.fulfill(status=404,body="")
        page.route("**/*",route_handler)
        total=0
        # Every supported scope uses the same fixed desktop layout at multiple viewport sizes.
        # Narrow windows scroll instead of triggering automatic reflow.
        for width,height,pinned,theme,density,custom in [
            (2048,1152,True,"light","compact",True),
            (390,844,False,"dark","compact",True),
            (1536,864,False,"dark","compact",False),
            (3840,2160,True,"light","compact",True),
        ]:
            page.set_viewport_size({"width":width,"height":height})
            page.goto("http://ipsync.test/")
            for name in ("layout-preview.js","layout-preferences.js"):
                page.add_script_tag(content=(STATIC/name).read_text(encoding="utf-8"))
            pages=page.evaluate("layoutPreviewPages") if width in (2048,390) else ["overview"]
            for target in pages:
                diffs=page.evaluate(CHECK,{"html":HTML,"target":target,"width":width,"height":height,"pinned":pinned,"theme":theme,"density":density,"custom":custom})
                if diffs:
                    raise AssertionError(f"{target} {width}x{height}: {diffs}")
                total+=1
        print(f"Chromium DOM/CSS parity passed: {total} page/viewport cases")
        browser.close()

if __name__=="__main__":
    main()
