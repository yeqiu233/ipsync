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
 const root=spacingPages[target].root,device=width<=900?'mobile':'desktop';
 const current=document.querySelector(root);
 for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==current;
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
 layoutPreviewNavigation(document,width,pinned);
 const values=custom?Object.fromEntries(['top','left','right','bottom','cardX','cardY','cardPadding','moduleGap','moduleWidth','cardColumns'].map((f,i)=>['spacing.'+device+'.global.'+f,[7,13,17,9,11,12,15,10,100,0][i]])):{};
 const style=document.createElement('style');style.textContent=spacingCSS(values,device,target);document.head.append(style);
 const snapshot=lpCopyNode(current);
 const frame=document.createElement('iframe');frame.setAttribute('sandbox','allow-same-origin');
 frame.style.cssText='position:fixed;left:0;top:0;box-sizing:content-box;border:0;padding:0;width:'+width+'px;height:'+height+'px;transform-origin:top left;transform:scale(.25);pointer-events:none';
 const loaded=new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('preview load timeout')),10000);frame.onload=()=>{if(frame.contentDocument?.documentElement?.dataset.layoutPreview===target){clearTimeout(timer);resolve();}}});
 frame.srcdoc=layoutPreviewDocument(html,target,device,layoutPreviewAppearance(),{root:snapshot,sidebar:lpSnapshot('appSidebar'),navOpen:lpSnapshot('navOpen'),nodes:{},countries:[],total:0});
 document.body.append(frame);await loaded;
 const d=frame.contentDocument,w=frame.contentWindow;
 d.getElementById('layoutPreviewRules').textContent=spacingCSS(values,device,target);
 layoutPreviewNavigation(d,width,pinned);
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
 if(device==='desktop'&&(document.body.scrollWidth<1280||d.body.scrollWidth<1280))diffs.push({fixedCanvas:[document.body.scrollWidth,d.body.scrollWidth],expectedMinimum:1280});
 if(device==='mobile'&&(document.body.getBoundingClientRect().width>width+1||d.body.getBoundingClientRect().width>width+1))diffs.push({mobileCanvas:[document.body.getBoundingClientRect().width,d.body.getBoundingClientRect().width],expected:width});
 if(target==='overview'){
  const nav=d.querySelector('#overview>.modulePageNav'),metrics=d.querySelector('#overviewMetrics'),panel=d.querySelector('#statusPanel'),sync=d.querySelector('#syncStatusModule'),dns=d.querySelector('#dnsStatusModule'),main=d.querySelector('main');
  const pr=panel.getBoundingClientRect(),sr=sync.getBoundingClientRect(),dr=dns.getBoundingClientRect(),mr=main.getBoundingClientRect(),bottom=parseFloat(w.getComputedStyle(main).paddingBottom);
  const navRect=nav.getBoundingClientRect(),metricsRect=metrics.getBoundingClientRect(),tabs=[...nav.querySelectorAll('.moduleNavButton')].map(n=>n.textContent.trim()),metricCount=metrics.querySelectorAll('.metric').length;
  if(w.getComputedStyle(nav).display==='none'||w.getComputedStyle(metrics).display==='none'||navRect.height<1||metricsRect.height<1||tabs.length!==2||metricCount!==4)diffs.push({overviewChrome:'overview tabs and four live KPI cards must remain visible',nav:w.getComputedStyle(nav).display,metrics:w.getComputedStyle(metrics).display,navHeight:navRect.height,metricsHeight:metricsRect.height,tabs,metricCount});
  if(device==='desktop'&&Math.abs(sr.height-dr.height)>1.1)diffs.push({statusSplit:'sync and DNS modules must be equal height',sync:sr.height,dns:dr.height});
  if(device==='desktop'&&(Math.abs(bottom-3)>0.1||Math.abs(mr.bottom-pr.bottom-3)>1.1))diffs.push({bottomInset:'overview must leave 3px at the bottom',padding:bottom,mainBottom:mr.bottom,panelBottom:pr.bottom});
  if(device==='mobile'&&(pr.bottom>mr.bottom+1.1||sr.bottom>dr.top+1.1))diffs.push({mobileOverview:'status modules must flow without overlapping',syncBottom:sr.bottom,dnsTop:dr.top,panelBottom:pr.bottom,mainBottom:mr.bottom});
 }
 frame.remove();style.remove();
 return diffs;
}
"""

def check_canvas_resize(page):
    # Real pointer drag in the preview editor, without business API calls.
    page.set_viewport_size({"width": 1536, "height": 1050})
    page.goto("http://ipsync.test/")
    for name in ("layout-preview.js", "layout-preferences.js"):
        page.add_script_tag(content=(STATIC/name).read_text(encoding="utf-8"))
    page.evaluate("""() => {
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n;};
      window.notice=()=>{};
      localStorage.removeItem('ipsync.layoutPreview.v1');
      const mount=document.createElement('div');mount.className='spacingStudio spacingCompactStudio';
      mount.style.cssText='position:fixed;top:20px;left:20px;width:1100px;z-index:9998;background:var(--surface)';
      document.body.append(mount);
      window.canvasPreview=createLayoutRealPreview(mount,'overview','desktop');
    }""")
    stage = page.locator(".layoutPreviewStage")
    grip = page.get_by_role("button", name="拖动调节画布大小")
    frame = page.locator(".layoutPreviewScaled iframe")
    frame.wait_for(state="visible")
    def measure():
        return stage.evaluate("""s=>{const h=s.querySelector('.layoutPreviewScaled'),f=h.querySelector('iframe');return {w:s.clientWidth,h:s.clientHeight,displayW:h.offsetWidth,displayH:h.offsetHeight,viewportW:f.contentWindow.innerWidth,viewportH:f.contentWindow.innerHeight};}""")
    before = measure()
    grip.scroll_into_view_if_needed()
    r = grip.bounding_box()
    page.mouse.move(r["x"]+r["width"]/2,r["y"]+r["height"]/2)
    page.mouse.down()
    page.mouse.move(r["x"]+r["width"]/2-240,r["y"]+r["height"]/2-160,steps=10)
    page.mouse.up()
    page.wait_for_function("document.querySelector('.layoutPreviewControls select[aria-label=预览显示缩放]').value==='canvas'")
    after = measure()
    assert after["w"] < before["w"] and after["h"] < before["h"], (before, after)
    assert (after["viewportW"],after["viewportH"]) == (before["viewportW"],before["viewportH"]) == (2048,1152), (before,after)
    assert after["displayW"] <= after["w"]+1 and after["displayH"] <= after["h"]+1, after
    assert abs(after["displayW"]/after["displayH"] - 16/9) < .02, after
    assert page.evaluate("JSON.parse(localStorage.getItem('ipsync.layoutPreview.v1')).desktop.canvas.width") < before["w"]+2
    grip.focus()
    grip.press("ArrowDown")
    assert measure()["h"] > after["h"]
    page.get_by_role("button",name="恢复画布").click()
    assert page.evaluate("JSON.parse(localStorage.getItem('ipsync.layoutPreview.v1')).desktop.canvas") is None
    assert abs(measure()["w"]-before["w"]) <= 1
    page.evaluate("window.canvasPreview.dispose()")
    print("Resizable canvas pointer, keyboard, aspect ratio and viewport regression passed")


def check_manual_layout(page):
    page.set_viewport_size({"width": 1536, "height": 1000})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""() => {
      window.activeView='overview';window.activeSetting='layout';
      window.scheduleQualityRank=()=>{};window.queueDisplayPreferences=()=>{};
      document.body.dataset.spacingPreset='compact';
      localStorage.removeItem(spacingStorage);spacingRefresh();
      const head=document.querySelector('#syncStatusModule .moduleHeading'),table=document.querySelector('#syncStatusGroup .tableHead');
      const read=()=>({padding:parseFloat(getComputedStyle(head).paddingTop),font:parseFloat(getComputedStyle(head.querySelector('h2')).fontSize),gap:parseFloat(getComputedStyle(document.querySelector('#statusPanel')).gap),table:parseFloat(getComputedStyle(table).paddingTop)});
      const baseline=read();
      spacingSave({'spacing.desktop.overviewSync.headingPadY':0,'spacing.desktop.overviewSync.headingTitleSize':19,'spacing.desktop.overviewSync.tableHeadPadY':3.5,'spacing.desktop.overview.moduleGap':13});const after=read();
      const archive=spacingGlobalSnapshot(spacingRead());spacingSave({'spacing.globalPreset.1':{...archive,name:'测试全局布局'}});
      spacingSave({'spacing.desktop.overviewSync.headingPadY':12});const overwritten=read();
      spacingSave(spacingGlobalApply(spacingRead(),spacingRead()['spacing.globalPreset.1']));const restored=read();
      spacingSave({'spacing.desktop.overviewSync.headingPadY':null});spacingEnsureCompactDefault();const inherited=read();
      return {baseline,after,overwritten,restored,inherited,saved:spacingRead()['spacing.globalPreset.1']};
    }""")
    assert result["baseline"]["padding"] == 5, result
    assert result["after"] == {"padding":0,"font":19,"gap":13,"table":3.5}, result
    assert result["overwritten"]["padding"] == 12 and result["restored"] == result["after"], result
    assert result["inherited"]["padding"] == 5 and result["saved"]["name"] == "测试全局布局", result
    print("Actual computed CSS, zero, inheritance and global archive restoration passed")


def check_control_effects(page):
    page.set_viewport_size({"width": 1536, "height": 1000})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""() => {
      window.activeView='tasksView';window.activeSetting='layout';
      window.scheduleQualityRank=()=>{};window.queueDisplayPreferences=()=>{};
      for(const n of document.querySelectorAll('main > .view'))n.hidden=n.id!=='tasksView';
      const list=document.querySelector('#tasks');
      list.innerHTML='<article class="task"><div class="taskHead"><div class="taskIdentity"><strong>测试任务</strong><small>说明</small></div><div class="actions"><button>设置</button></div></div><div class="taskCardDetails"><div class="taskCardInfo"><div class="taskCardPair"><small>标签</small><span>内容</span></div></div><div class="taskCardRun"><span class="tag">运行</span></div><div class="taskCardMetrics"><div class="ipMetric"><small>指标</small><strong>12</strong></div></div></div><div class="taskCardFooter"><button>执行</button></div></article><article class="task" hidden>隐藏任务</article>';
      localStorage.removeItem(spacingStorage);spacingRefresh();
      const css=(selector,property)=>getComputedStyle(document.querySelector(selector))[property];
      const changes={'spacing.desktop.tasksView.cardColumns':0,'spacing.desktop.tasksView.taskHeadPadY':0,'spacing.desktop.tasksView.taskCardBorderWidth':3,'spacing.desktop.tasksView.taskMetricLabelSize':17,'spacing.desktop.tasksView.taskFooterActionHeight':41,'spacing.desktop.tasksView.taskCardMinHeight':350};
      spacingSave(changes);
      const saved=spacingRead();
      spacingRefresh();
      const original={columns:css('#tasks','gridTemplateColumns').split(' ').length,hidden:css('#tasks > .task[hidden]','display'),head:css('#tasks .taskHead','paddingTop'),border:css('#tasks > .task','borderTopWidth'),label:css('#tasks .ipMetric small','fontSize'),button:css('#tasks .taskCardFooter button','height'),minimum:css('#tasks > .task','minHeight'),saved};
      const measure=()=>spacingMeasurements(document,window,spacingRead(),'desktop','tasksView','tasksView');
      const baseline=measure(),card=list.querySelector('.task'),actual=card.getBoundingClientRect().height;
      spacingSave({'spacing.desktop.tasksView.cardHeight':180});const smaller=measure().cardHeight;
      spacingSave({'spacing.desktop.tasksView.cardHeight':600});const larger=measure().cardHeight;
      const profile=spacingGlobalSnapshot(spacingRead());spacingSave({'spacing.desktop.tasksView.cardHeight':0});const restored=measure().cardHeight;
      spacingSave(spacingGlobalApply(spacingRead(),profile));const reapplied=measure().cardHeight;
      return {...original,baseline,actual,smaller,larger,restored,reapplied};
    }""")
    assert result["columns"] == 1 and result["hidden"] == "none", result
    assert (result["head"],result["border"],result["label"],result["button"],result["minimum"]) == ("0px","3px","17px","41px","350px"), result
    assert result["saved"]["spacing.desktop.tasksView.taskHeadPadY"] == 0, result
    assert result["baseline"]["cardHeight"]["max"] == round(result["actual"],1) and result["actual"] >= 350, result
    assert result["smaller"]["max"] == 180 and result["larger"]["max"] == 600, result
    assert result["restored"]["max"] == result["baseline"]["cardHeight"]["max"] and result["reapplied"]["max"] == 600, result
    assert result["baseline"]["taskHeadPadY"]["max"] == 0 and result["baseline"]["taskMetricLabelSize"]["max"] == 17, result
    print("Task card computed styles, measured height, shrinking, growing, auto restoration and saved parameters passed")


def check_fixed_task_rows(page):
    # Exercise the real pager and generated styles with representative sync/DNS cards.
    page.set_viewport_size({"width": 2048, "height": 1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    ui=(STATIC/"ui.js").read_text(encoding="utf-8")
    pager=ui[ui.index("function validPageSize("):ui.index("function normalizeSystemPreferences(")]+ui[ui.index("function bindPageSizeSelect("):ui.index("function selectOverviewPage(")]
    page.add_script_tag(content=pager)
    result=page.evaluate("""() => {
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
      window.uiPageState=()=>({page:1,size:20});window.readSystemPreferences=()=>({rememberPage:false});
      window.activeSetting='layout';window.scheduleQualityRank=()=>{};window.queueDisplayPreferences=()=>{};
      localStorage.removeItem(spacingStorage);
      const result=[];
      for(const [scope,id,pairs,metrics] of [['tasksView','tasks',4,4],['dnsView','dnsTasks',6,5]]){
       window.activeView=scope;for(const n of document.querySelectorAll('main > .view'))n.hidden=n.id!==scope;
       const root=document.getElementById(id);root.innerHTML=Array.from({length:21},(_,i)=>'<article class="task"><div class="taskHead"><div class="taskIdentity"><span class="taskIcon">◎</span><div><strong>测试任务 '+(i+1)+'</strong><small>WebDAV / DNS 同步</small></div><button class="taskDragHandle">⋮</button></div><div class="actions taskCardHeadActions"><label class="check"><input type="checkbox" checked>启用任务</label><button>复制</button><button>删除</button></div></div><div class="taskCardDetails"><div class="taskCardInfo">'+Array.from({length:pairs},()=>'<div class="taskCardPair"><small>数据来源</small><span>示例任务路径与配置</span></div>').join('')+'</div><div class="taskCardRun"><span class="tag">运行正常</span><span class="muted">最近 12:00 · 下次 13:00</span></div><div class="taskCardMetrics">'+Array.from({length:metrics},()=>'<div class="ipMetric"><small class="ipMetricLabel">新增记录</small><strong>123</strong></div>').join('')+'</div></div><div class="taskCardFooter"><button>执行</button><button>预览</button><button>历史记录</button><button>设置</button></div></article>').join('');
       spacingRefresh();paginateRendered(root);
       const rows=()=>[...root.querySelectorAll('.task:not([hidden])')],first=rows(),pager=root.nextElementSibling;
       const firstPage={scope,count:first.length,columns:getComputedStyle(root).gridTemplateColumns.split(' ').length,cardDisplay:getComputedStyle(first[0]).display,pagerBottom:pager.getBoundingClientRect().bottom,heights:first.map(n=>n.getBoundingClientRect().height),positions:first.map(n=>n.getBoundingClientRect().top),pageSize:pager.querySelector('select').value};
       [...pager.querySelectorAll('button')].find(n=>n.textContent==='›').click();
       const second={second:rows().length,firstOnSecond:rows()[0].querySelector('strong').textContent,secondPagerBottom:root.nextElementSibling.getBoundingClientRect().bottom};
       [...root.nextElementSibling.querySelectorAll('button')].find(n=>n.textContent==='›').click();
       result.push({...firstPage,...second,lastCount:rows().length,lastHeight:rows()[0].getBoundingClientRect().height,lastBottom:root.nextElementSibling.getBoundingClientRect().bottom});
      }
      return result;
    }""")
    for item in result:
        assert item["count"] == 8 and item["pageSize"] == "8", item
        assert max(item["heights"])-min(item["heights"]) <= 0.1, item
        assert item["second"] == 8 and item["lastCount"] == 5, item
        assert abs(item["lastHeight"]-item["heights"][0]) <= 0.1 and abs(item["lastBottom"]-1047) <= 0.75,item
        assert item["columns"] == 1 and item["cardDisplay"] == "grid", item
        assert item["firstOnSecond"] == "测试任务 "+str(item["count"]+1), item
        assert abs(item["pagerBottom"]-1047) <= 0.75 and abs(item["secondPagerBottom"]-1047) <= 0.75, item
        assert all(b>a for a,b in zip(item["positions"],item["positions"][1:])), item
    page.set_viewport_size({"width":2048,"height":650})
    page.wait_for_function("""() => parseFloat(document.querySelector('#dnsTasks').style.getPropertyValue('--task-page-row-height')) == 72""")
    resized=page.evaluate("""() => {const root=document.querySelector('#dnsTasks'),p=root.nextElementSibling;return {capacity:Number(p.querySelector('select').value),visible:root.querySelectorAll('.task:not([hidden])').length};}""")
    assert resized["capacity"] == 8 and resized["visible"] == 5,resized
    print("Sync and DNS: fixed eight-task pages, equal row heights, resize and 3px footer", result, resized)


def check_unified_task_rows(page):
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    ui=(STATIC/"ui.js").read_text(encoding="utf-8")
    page.add_script_tag(content=ui[ui.index("function validPageSize("):ui.index("function normalizeSystemPreferences(")]+ui[ui.index("function bindPageSizeSelect("):ui.index("function selectOverviewPage(")])
    result=page.evaluate("""() => {
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
      window.uiPageState=()=>({page:1,size:20});window.readSystemPreferences=()=>({rememberPage:false});
      window.activeSetting='layout';window.scheduleQualityRank=()=>{};window.queueDisplayPreferences=()=>{};
      localStorage.removeItem(spacingStorage);
      for(const n of document.querySelectorAll('main > .view'))n.hidden=n.id!=='unifiedView';
      const root=document.querySelector('#unifiedContent'),panel=root.closest('.unifiedPanel'),results=[];
      for(const mode of ['Archive','Oneway','Twoway']){
       window.activeView='unified'+mode+'View';root.dataset.pageKey='unifiedContent.'+mode;
       root.innerHTML=Array.from({length:30},(_,i)=>'<article class="unifiedCard"><div class="unifiedCardHead"><div class="unifiedCardHeadContent"><div class="unifiedIdentity"><span class="taskIcon">⇄</span><div class="unifiedIdentityText"><strong>任务 '+(i+1)+'</strong><span class="tag">已完成</span></div></div><div class="actions unifiedSwitchRow" data-no-help><label class="check unifiedTaskSwitch"><input type="checkbox" checked><span>已启用</span></label></div></div><div class="unifiedHeadTools" data-no-help><button class="taskDragHandle unifiedDragHandle">⠿</button><div class="unifiedCopyDelete"><button>复制</button><button>删除</button></div></div></div><div class="unifiedCardCore"><div class="unifiedRoute"><div class="unifiedEndpoint"><div class="unifiedEndpointLabel"><small>源端</small><strong>服务器</strong></div><span class="unifiedEndpointPath">/opt/backup</span></div><strong class="unifiedArrow">→</strong><div class="unifiedEndpoint"><div class="unifiedEndpointLabel"><small>目标端</small><strong>WebDAV</strong></div><span class="unifiedEndpointPath">/backup</span></div></div><div class="unifiedCardStatus"><div class="unifiedTiming">最近执行 · 12 个变更</div><p class="unifiedMeta">同步完成</p></div></div><div class="actions unifiedActions" data-no-help><button>立即执行</button><button>编辑</button><button>备份历史</button><button>执行记录</button></div></article>').join('');
       spacingRefresh();paginateRendered(root);
       const visible=()=>[...root.querySelectorAll('.unifiedCard:not([hidden])')],first=visible(),pager=root.nextElementSibling,capacity=Number(pager.querySelector('select').value);
       const before={mode,capacity,count:first.length,columns:getComputedStyle(root).gridTemplateColumns.split(' ').length,display:getComputedStyle(first[0]).display,height:first[0].getBoundingClientRect().height,footerGap:pager.getBoundingClientRect().top-first[first.length-1].getBoundingClientRect().bottom,panelBottom:panel.getBoundingClientRect().bottom,hidden:getComputedStyle(root.querySelector('.unifiedCard[hidden]')).display};
       [...pager.querySelectorAll('button')].find(n=>n.textContent==='›').click();
       results.push({...before,next:visible()[0].querySelector('strong').textContent,secondCount:visible().length});
      }
      return results;
    }""")
    for item in result:
        assert item["capacity"] == 8 and item["count"] == 8, item
        assert item["columns"] == 1 and item["display"] == "grid" and item["hidden"] == "none", item
        assert 95 < item["height"] < 145 and abs(item["footerGap"]-4) <= 0.5, item
        assert item["next"] == "任务 "+str(item["capacity"]+1),item
        assert item["secondCount"] == min(item["capacity"],30-item["capacity"]), item
        assert abs(item["panelBottom"]-1047) <= 0.75,item
    print("Unified archive, one-way and two-way horizontal results and fixed eight-task pages",result)


def check_file_navigation_bars(page):
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""() => {
      for(const n of document.querySelectorAll('main > .view'))n.hidden=n.id!=='filesView';
      document.body.classList.add('navPinned');
      document.body.dataset.spacingActive='filesView';
      const host=document.getElementById('fmStorageHost'),actions=document.getElementById('fmWindowActions'),dock=document.getElementById('fmDock');
      const panel=document.getElementById('fmWindowTemplate').content.querySelector('.fmStoragePanel').cloneNode(true);
      for(const e of panel.querySelectorAll('[id]'))e.dataset.fmId=e.id;
      const connections=panel.querySelector('[data-fm-id="fmConnections"]');
      connections.innerHTML=['WebDAV','GitHub','服务器'].map(group=>'<div class="fmConnectionGroup"><div class="fmGroupTitle">'+group+'</div><button class="fmConnection active"><svg viewBox="0 0 24 24"><rect x="2" y="4" width="20" height="16"/></svg><span>测试连接</span></button></div>').join('');
      host.append(panel);host.hidden=actions.hidden=false;
      const tabs=document.getElementById('fmWindowTabs');
      tabs.innerHTML='<button class="fmWindowTab active"><svg viewBox="0 0 24 24"><rect x="2" y="4" width="20" height="16"/></svg><span>openlist / 根目录</span></button>';
      const style=document.createElement('style');style.textContent=spacingCSS({},'desktop','filesView');document.head.append(style);
      const rect=n=>n.getBoundingClientRect(),tab=tabs.firstElementChild,label=dock.querySelector('.fmDockLabel');
      const result={storage:rect(host).height,actions:rect(actions).height,connection:rect(connections.querySelector('button')).height,action:rect(actions.querySelector('button')).height,dock:rect(dock).height,tab:rect(tab).height,leftInset:rect(label).left-rect(dock).left,topInset:rect(tab).top-rect(dock).top,bottomInset:rect(dock).bottom-rect(tab).bottom,tabClip:tabs.clientHeight<tab.offsetHeight};
      host.hidden=true;
      result.storageHidden=getComputedStyle(host).display;
      return result;
    }""")
    assert abs(result["storage"]-result["actions"]) <= 1, result
    assert result["connection"] == result["action"] == 28, result
    assert result["dock"] >= 44 and result["tab"] >= 34, result
    assert result["leftInset"] >= 8 and min(result["topInset"],result["bottomInset"]) >= 2, result
    assert not result["tabClip"] and result["storageHidden"] == "none", result
    print("File management: matching secondary navigation heights and unclipped window dock",result)


def check_management_spacing(page):
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""() => {
      const style=document.createElement('style');document.head.append(style);
      const show=(scope)=>{const root=document.querySelector(spacingPages[scope].root);for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==root;root.hidden=false;document.body.dataset.spacingActive=scope;style.textContent=spacingCSS({},'desktop',scope);};
      const rect=n=>n.getBoundingClientRect();
      const inset=(bar)=>({top:rect(bar.firstElementChild).top-rect(bar).top,left:rect(bar.firstElementChild).left-rect(bar).left});
      show('logsView');const log=inset(document.querySelector('.logToolbar'));
      show('terminalHosts');const host=document.querySelector('#serverPanel');host.hidden=false;document.querySelector('#termMain').hidden=true;
      const hosts=inset(host.querySelector('.termHostToolbar'));host.hidden=true;
      show('terminalCommands');const aux=document.querySelector('#termAux');aux.hidden=false;aux.classList.add('terminalCommandsPage');aux.innerHTML='<div class="termHostToolbar"><button>创建命令</button><input placeholder="搜索命令"></div>';
      const commands=inset(aux.firstElementChild);
      show('settingWebdav');const globals=document.getElementById('globals');globals.hidden=false;globals.innerHTML='<section class="settingsPanel" data-profile-service="webdav"><div class="settingsBody"><div class="formgrid configCardGrid"><section class="configCard">连接信息</section><section class="configCard webdavAuthCard">身份认证</section><section class="configCard webdavOptionsCard">连接选项</section></div></div></section>';
      const body=globals.querySelector('.settingsBody'),grid=body.firstElementChild,[a,b,c]=grid.children;
      const webdav={body:rect(body).width,grid:rect(grid).width,first:rect(a).width,second:rect(b).width,options:rect(c).width,right:rect(grid).right-rect(b).right,firstTop:rect(a).top,secondTop:rect(b).top};
      const empty=[];
      for(const scope of ['unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']){
       show(scope);const root=document.getElementById('unifiedContent');root.innerHTML='<p class="muted">暂无任务，展开「任务管理」后点击添加任务开始。</p>';const note=root.firstElementChild,cs=getComputedStyle(note);empty.push({left:cs.paddingLeft,top:cs.paddingTop});
      }
      return {log,hosts,commands,webdav,empty};
    }""")
    assert result["hosts"]["top"] >= 5 and result["commands"]["top"] >= 5, result
    assert result["hosts"]["left"] >= 5 and result["commands"]["left"] >= 5, result
    assert abs(result["hosts"]["left"]-result["log"]["left"]) <= 1, result
    w=result["webdav"]
    assert w["body"]>1000 and abs(w["grid"]-w["body"])<=1 and abs(w["options"]-w["grid"])<=1, result
    assert abs(w["first"]-w["second"])<=1 and abs(w["firstTop"]-w["secondTop"])<=1 and abs(w["right"])<=1, result
    assert all(n=={"left":"12px","top":"8px"} for n in result["empty"]), result
    print("Terminal toolbar insets, full-width WebDAV cards and unified empty state passed",result)


def check_overview_five_slots(page):
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    ui=(STATIC/"ui.js").read_text(encoding="utf-8")
    page.add_script_tag(content=ui[ui.index("function validPageSize("):ui.index("function normalizeSystemPreferences(")]+ui[ui.index("function bindPageSizeSelect("):ui.index("function selectOverviewPage(")])
    result=page.evaluate("""() => {
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
      window.uiPageState=()=>({page:1,size:20});window.readSystemPreferences=()=>({rememberPage:false});
      const style=document.createElement('style');document.head.append(style);
      const show=scope=>{const root=document.querySelector(spacingPages[scope].root);for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==root;document.body.dataset.spacingActive=scope;style.textContent=spacingCSS({},'desktop',scope);};
      show('overview');document.body.classList.add('navPinned');document.querySelector('#qualityStatusModule').hidden=true;
      const lists=['statusList','dnsStatusList'].map(id=>document.getElementById(id)),rect=n=>n.getBoundingClientRect();
      for(const [i,list] of lists.entries()){list.innerHTML=Array.from({length:i?6:2},(_,j)=>'<div class="stateRow"><div class="stateName"><span class="taskIcon">▤</span><div><strong>任务 '+(j+1)+'</strong><p class="muted">测试</p></div></div><span class="tag">正常</span><span>最近完成</span>'+Array.from({length:i?5:4},()=>'<div class="ipMetric"><strong>1</strong></div>').join('')+'<div class="actions"><button>执行</button></div></div>').join('');paginateRendered(list);}
      const chrome=()=>[...document.querySelectorAll('#overview > .pageHead,#overviewMetrics,#syncStatusModule .moduleHeading,#dnsStatusModule .moduleHeading,#syncStatusGroup .tableHead,#dnsStatusGroup .tableHead,#statusPanel .statusPager')].map(n=>rect(n).height);
      const before=chrome();overviewStatusResize(document,window);const after=chrome();
      const snapshot=()=>lists.map(list=>({count:list.querySelectorAll('.stateRow:not([hidden])').length,size:list.nextElementSibling.querySelector('select').value,height:rect(list).height,row:rect(list.querySelector('.stateRow:not([hidden])')).height,pagerBottom:rect(list.nextElementSibling).bottom,moduleBottom:rect(list.closest('.statusModule')).bottom}));
      const first=snapshot(),panel=document.getElementById('statusPanel'),modules=['syncStatusModule','dnsStatusModule'].map(id=>document.getElementById(id)),main=document.querySelector('main'),nav=document.querySelector('#overview>.modulePageNav'),metrics=document.getElementById('overviewMetrics');
      const layout={nav:getComputedStyle(nav).display,metrics:getComputedStyle(metrics).display,navHeight:rect(nav).height,metricsHeight:rect(metrics).height,metricCards:metrics.querySelectorAll('.metric').length,tabs:[...nav.querySelectorAll('.moduleNavButton')].map(n=>n.textContent.trim()),paddingBottom:parseFloat(getComputedStyle(main).paddingBottom),footerGap:rect(main).bottom-rect(panel).bottom,moduleHeights:modules.map(n=>rect(n).height),panelGap:parseFloat(getComputedStyle(panel).rowGap),panelBottom:rect(panel).bottom,mainBottom:rect(main).bottom};
      [...lists[1].nextElementSibling.querySelectorAll('button')].find(n=>n.textContent==='›').click();overviewStatusResize(document,window);const second=snapshot();
      const empty=[];for(const [scope,id] of [['tasksView','tasks'],['dnsView','dnsTasks']]){show(scope);const list=document.getElementById(id);list.innerHTML='<p class="empty">暂无任务</p>';const cs=getComputedStyle(list.firstElementChild);empty.push([cs.paddingLeft,cs.paddingTop]);}
      return {before,after,first,second,layout,empty};
    }""")
    assert result["before"] == result["after"],result
    assert [x["count"] for x in result["first"]]==[2,5],result
    assert [x["count"] for x in result["second"]]==[2,1],result
    assert all(x["size"]=="5" for x in result["first"]),result
    assert abs(result["first"][0]["row"]-result["first"][1]["row"])<=0.1,result
    assert abs(result["first"][0]["height"]-result["first"][1]["height"])<=0.5,result
    assert abs(result["first"][1]["row"]-result["second"][1]["row"])<=0.1,result
    assert abs(result["layout"]["moduleHeights"][0]-result["layout"]["moduleHeights"][1])<=0.5,result
    assert result["layout"]["nav"]!="none" and result["layout"]["metrics"]!="none",result
    assert result["layout"]["navHeight"]>0 and result["layout"]["metricsHeight"]>0,result
    assert result["layout"]["metricCards"]==4,result
    assert result["layout"]["tabs"]==["概览","优选统计"],result
    assert result["layout"]["paddingBottom"]==3 and abs(result["layout"]["footerGap"]-3)<=0.5,result
    assert abs(result["layout"]["panelBottom"]-1047)<=1,result
    assert all(x["pagerBottom"]<=x["moduleBottom"]+0.5 for x in result["first"]),result
    assert result["empty"]==[["12px","8px"],["12px","8px"]],result
    print("Overview: top navigation/metrics hidden, sync and DNS split 50/50, 3px bottom and five-row pagination passed",result)


def check_quality_rank_fill(page):
    page.set_viewport_size({"width":2048,"height":1152})
    page.goto("http://ipsync.test/")
    for name in ("layout-preview.js","layout-preferences.js"):
        page.add_script_tag(content=(STATIC/name).read_text(encoding="utf-8"))
    ui=(STATIC/"ui.js").read_text(encoding="utf-8")
    page.add_script_tag(content=ui[ui.index("function rankCapacity("):ui.index("function scheduleQualityRank()")])
    result=page.evaluate("""() => {
      const show=document.getElementById('overview');for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==show;
      for(const id of ['overviewMetrics','syncStatusModule','dnsStatusModule'])document.getElementById(id).hidden=true;
      document.getElementById('qualityStatusModule').hidden=false;document.body.dataset.spacingActive='quality';document.body.classList.add('navPinned');
      const values={},style=document.createElement('style');style.textContent=spacingCSS(values,'desktop','quality');document.head.append(style);
      document.getElementById('qualityResults').innerHTML='<div class="qualityMetrics"><article class="qualityMetric">统计1</article><article class="qualityMetric">统计2</article><article class="qualityMetric">统计3</article></div><div class="qualityListing"><div class="qualityListHead"><h3>国家 / 地区分布</h3></div><div class="qualityRankGrid"></div><div class="listPager qualityAutoPager"><span>统计说明</span><div><select><option value="50">50 项/页</option></select><button>‹</button><strong class="qualityPagerDesktopPage">1 / 1</strong><button>›</button><input type="number" value="1"></div></div></div>';
      const listing=document.querySelector('.qualityListing'),grid=document.querySelector('.qualityRankGrid'),pager=document.querySelector('.qualityAutoPager'),metrics=document.querySelector('.qualityMetrics'),rect=n=>n.getBoundingClientRect();
      const countries=Array.from({length:27},(_,i)=>({name:'地区'+(i+1),count:1}));
      const chrome=()=>[metrics,document.querySelector('.qualityListHead'),pager,document.querySelector('.qualityToolbar')].map(n=>rect(n).height);
      const live={countries,total:27,rankSize:'50',rankPage:1},before=chrome();
      const read=()=>({bottom:rect(listing).bottom,gap:rect(listing).top-rect(metrics).bottom,rows:Number(grid.style.getPropertyValue('--rank-rows')),cols:Number(grid.style.getPropertyValue('--rank-cols')),count:grid.children.length,rowHeight:rect(grid.firstElementChild).height,gridHeight:rect(grid).height});
      layoutPreviewRank(document,window,values,'desktop',window.innerHeight,live);
      layoutPreviewRank(document,window,values,'desktop',window.innerHeight,live);
      const first=read(),after=chrome();live.rankPage=2;layoutPreviewRank(document,window,values,'desktop',window.innerHeight,live);const last=read();
      const manual=layoutQualityGeometry(document,window,listing,grid,pager,{'spacing.desktop.qualityRank.workHeight':610},false,27);
      const root=document.documentElement,header=listing.querySelector('.qualityListHead'),backgrounds=[];
      for(const theme of ['light','dark'])for(const palette of ['classic','purple']){
        root.dataset.theme=theme;root.dataset.palette=palette;
        const cs=getComputedStyle(header);backgrounds.push({color:cs.backgroundColor,image:cs.backgroundImage});
      }
      return {first,last,before,after,manual:manual.gridHeight,backgrounds};
    }""")
    assert result["first"]["count"]==20 and result["last"]["count"]==7,result
    assert result["first"]["rows"]==result["last"]["rows"]==10 and result["first"]["cols"]==2,result
    assert abs(result["first"]["bottom"]-1149)<=1 and abs(result["last"]["bottom"]-1149)<=1,result
    assert abs(result["first"]["gap"]-4)<=0.1,result
    assert abs(result["first"]["rowHeight"]-result["last"]["rowHeight"])<=0.1,result
    assert result["before"]==result["after"] and result["manual"]==610,result
    assert all(b=={"color":"rgba(0, 0, 0, 0)","image":"none"} for b in result["backgrounds"]),result
    print("Quality rank: ten rows, 3px bottom, 4px upper gap, unchanged chrome and sparse last page",result)


def check_quality_toolbar_spacing(page):
    for width in (2048,1536):
        page.set_viewport_size({"width":width,"height":1050})
        page.goto("http://ipsync.test/")
        page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
        result=page.evaluate("""() => {
          const show=document.getElementById('overview');for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==show;
          for(const id of ['overviewMetrics','syncStatusModule','dnsStatusModule'])document.getElementById(id).hidden=true;
          document.getElementById('qualityStatusModule').hidden=false;document.body.dataset.spacingActive='quality';document.body.classList.add('navPinned');
          const style=document.createElement('style');style.textContent=spacingCSS({},'desktop','quality');document.head.append(style);
          const bar=document.querySelector('.qualityToolbar'),source=document.getElementById('qualitySource'),layout=document.getElementById('qualityLayout');
          source.innerHTML='<option>优质IP保留联通表格 · local-tables/优质IP保留联通.xlsx</option>';layout.hidden=false;layout.textContent='表格字段设置';
          const rect=n=>n.getBoundingClientRect(),br=rect(bar),controls=[...bar.querySelectorAll('button,select')].filter(n=>n.getClientRects().length).map(rect),label=rect(bar.querySelector('.qualityToolbarLabel')),cs=getComputedStyle(bar);
          const gaps=controls.slice(1).map((r,i)=>r.left-controls[i].right);
          return {paddingX:cs.paddingLeft,paddingY:cs.paddingTop,left:label.left-br.left,right:br.right-controls.at(-1).right,centers:controls.map(r=>(r.top+r.bottom)/2),heights:controls.map(r=>r.height),gaps,sourceWidth:rect(source).width,hidden:getComputedStyle(document.getElementById('qualityRemoveSource')).display};
        }""")
        assert result["paddingX"]=="8px" and result["paddingY"]=="4px",result
        assert min(result["left"],result["right"])>=8,result
        assert max(result["centers"])-min(result["centers"])<=0.5,result
        assert all(abs(h-34)<=0.1 for h in result["heights"]),result
        assert all(g>=5.9 for g in result["gaps"]) and result["sourceWidth"]>100,result
        assert result["hidden"]=="none",result
    print("Quality source toolbar: inset labels, aligned controls and non-overlapping actions",result)


def check_file_window_title_height(page):
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""() => {
      for(const n of document.querySelectorAll('main > .view'))n.hidden=n.id!=='filesView';
      document.body.classList.add('navPinned');document.body.dataset.spacingActive='filesView';
      const desktop=document.getElementById('fmDesktop'),win=document.createElement('section');
      win.className='fmWindow';win.style.cssText='left:4px;top:4px;width:1200px;height:600px';
      win.innerHTML='<header class="fmTitleBar"><div class="fmTitleText"><span class="fmTitleIcon">▣</span><strong>openlist</strong></div><div class="fmWindowControls"><button class="fmWindowControl">−</button><button class="fmWindowControl">□</button><button class="fmWindowControl fmClose">×</button></div></header>';
      const workspace=document.getElementById('fmWindowTemplate').content.firstElementChild.cloneNode(true);
      workspace.querySelector('.fmStoragePanel').remove();win.append(workspace);desktop.append(win);
      const style=document.createElement('style');document.head.append(style);
      const rect=n=>n.getBoundingClientRect(),read=()=>{const title=rect(win.querySelector('.fmTitleBar')),control=rect(win.querySelector('.fmWindowControl')),icon=rect(win.querySelector('.fmTitleIcon'));return {title:title.height,control:control.height,icon:icon.height,clip:control.top<title.top||control.bottom>title.bottom||icon.top<title.top||icon.bottom>title.bottom,window:rect(win).height,files:rect(win.querySelector('.fmTableWrap')).height,path:rect(win.querySelector('.fmPathBar')).height,toolbar:rect(win.querySelector('.fmToolbar')).height,footer:rect(win.querySelector('.fmFooter')).height};};
      style.textContent=spacingCSS({'spacing.desktop.filesView.headingMinHeight':42,'spacing.desktop.filesView.headingPadY':0,'spacing.desktop.filesView.headingActionHeight':28},'desktop','filesView');const before=read();
      style.textContent=spacingCSS({},'desktop','filesView');const after=read();
      return {before,after};
    }""")
    before,after=result["before"],result["after"]
    assert before["title"]==42 and after["title"]==32,result
    assert after["control"]==26 and not after["clip"],result
    assert abs(after["files"]-before["files"]-10)<=0.1,result
    assert all(before[k]==after[k] for k in ("window","path","toolbar","footer")),result
    print("File window title reduced by 10px; all recovered space goes to file list",result)


def check_advanced_backup_alignment(page):
    for width,device in ((2048,"desktop"),(390,"mobile")):
        page.set_viewport_size({"width":width,"height":1050})
        page.goto("http://ipsync.test/")
        page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
        result=page.evaluate("""device => {
          const settings=document.getElementById('settings');
          for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==settings;
          settings.dataset.settingPage='advanced';document.body.dataset.spacingActive='settingAdvanced';
          const preferences=document.getElementById('systemPreferences'),backup=document.getElementById('advancedPanel');
          const heading=(title,description,cls='')=>'<div class="systemPrefHeading '+cls+'"><div class="systemPrefIntro"><h3>'+title+'</h3><p class="muted">'+description+'</p></div><button class="secondary systemPrefFold">展开</button></div>';
          preferences.hidden=backup.hidden=false;
          preferences.innerHTML='<section class="panel systemPrefCard systemPrefCollapsed" id="help-category-reset">'+heading('恢复默认设置','恢复服务器共享的界面偏好。')+'<div class="systemPrefBody" hidden>设置</div></section>';
          backup.classList.add('systemPrefCollapsed');backup.innerHTML=heading('配置备份与 JSON 编辑','导入、导出和原始配置管理。','systemPrefBackupHeading')+'<div class="systemPrefBackupBody" hidden>备份</div>';
          const style=document.createElement('style');document.head.append(style);
          const read=card=>{const rect=n=>n.getBoundingClientRect(),outer=rect(card),header=card.querySelector('.systemPrefHeading'),title=header.querySelector('h3'),desc=header.querySelector('p'),button=header.querySelector('button'),cs=getComputedStyle(title);return {titleX:rect(title).left-outer.left,titleY:rect(title).top-outer.top,descX:rect(desc).left-outer.left,descY:rect(desc).top-outer.top,buttonRight:outer.right-rect(button).right,buttonY:rect(button).top-outer.top,font:cs.fontSize,height:outer.height};};
          const reset=preferences.firstElementChild,results=[];
          for(const values of [{},{['spacing.'+device+'.settingAdvanced.cardPaddingX']:18,['spacing.'+device+'.settingAdvanced.headingPadY']:7}]){
           style.textContent=spacingCSS(values,device,'settingAdvanced');
           results.push({reset:read(reset),backup:read(backup)});
          }
          return results;
        }""",device)
        for pair in result:
            for key in pair["reset"]:
                if key=="font":
                    assert pair["reset"][key]==pair["backup"][key],pair
                else:
                    assert abs(pair["reset"][key]-pair["backup"][key])<=0.5,(device,key,pair)
    print("Advanced settings: restore defaults and backup headings have matching insets, typography and fold buttons")


def check_integrated_layout_defaults(page):
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""() => {
      const style=document.createElement('style');document.head.append(style);
      const show=(scope,values)=>{const root=document.querySelector(spacingPages[scope].root);for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==root;document.body.dataset.spacingActive=scope;style.textContent=spacingCSS(values,'desktop',scope);};
      show('tasksView',{});const tasks=document.getElementById('tasks');tasks.innerHTML='<p class="empty">暂无任务</p>';
      const read=()=>({count:taskPageFit(tasks,null,window),padding:getComputedStyle(tasks.firstElementChild).paddingLeft,nav:getComputedStyle(document.querySelector('#tasksView .pageHead')).minHeight});
      const before=read();show('tasksView',{'spacing.desktop.tasksView.taskPageCount':9,'spacing.desktop.tasksView.emptyPadX':18,'spacing.desktop.tasksView.navBarHeight':44});const after=read();
      show('overview',{});const dns=document.getElementById('dnsStatusList'),defaultOverview=overviewPageFit(dns,window);
      show('overview',{'spacing.desktop.overviewDns.overviewPageCount':7});const customOverview=overviewPageFit(dns,window);
      return {before,after,defaultOverview,customOverview};
    }""")
    assert result["before"]=={"count":8,"padding":"12px","nav":"38px"},result
    assert result["after"]=={"count":9,"padding":"18px","nav":"44px"},result
    assert result["defaultOverview"]==5 and result["customOverview"]==7,result
    print("Integrated layout defaults and live parameter overrides",result)


def check_error_card_geometry(page):
    """Use the real status renderers to verify long errors cannot resize task rows."""
    page.set_viewport_size({"width":2048,"height":1050})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    ui=(STATIC/"ui.js").read_text(encoding="utf-8")
    def part(a,b):
        start=ui.index(a)
        return ui[start:ui.index(b,start)]
    page.add_script_tag(content=part("function validPageSize(","function normalizeSystemPreferences(")+part("function bindPageSizeSelect(","function selectOverviewPage("))
    page.add_script_tag(content=part("function conciseTaskError(","async function cardHistory(")+part("function renderDnsOverview(","let historyName=")+part("function updateDnsStatus(","const dnsTaskRecordCache="))
    result=page.evaluate("""async () => {
      window.$=id=>document.getElementById(id);
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
      window.ipMetric=(label,value)=>{const n=el('div',undefined,'ipMetric');n.append(el('small',label,'muted ipMetricLabel'),el('strong',String(value??'—')));return n;};
      window.uiPageState=()=>({page:1,size:20});window.readSystemPreferences=()=>({rememberPage:false});
      window.activeSetting='webdav';window.scheduleQualityRank=()=>{};window.minuteValue=v=>v;window.fmt=()=> '12:00';
      window.labels={synced:'处理完成',error:'失败',retrying:'等待重试'};
      Object.assign(window,{refreshBusy:false,lastStatus:undefined,lastDnsOverview:'',syncStatuses:{},dnsStatuses:{}});
      document.body.classList.add('navPinned');
      const show=scope=>{window.activeView=scope;for(const n of document.querySelectorAll('main > .view'))n.hidden=n.id!==scope;spacingRefresh();};
      const longError='NETWORK_FAILURE '+('Connection refused / timeout stack trace '.repeat(400));
      const status={running:false,tasks:{},dns_tasks:{}};
      for(let i=0;i<9;i++){
        status.tasks['同步 '+i]={state:'synced',sync_type:'github',monitor:{interval:5},finished:1,next_run:1,extracted:1,deduplicated:1,new_ips:1,total_ips:1};
        status.dns_tasks['DNS '+i]={state:'synced',poll_interval:5,finished:1,next_run:1,selected_count:1,old_count:1,removed:1,added:1,total:1};
      }
      window.api=async()=>status;
      const setError=failed=>{status.error=failed?longError:'';for(const t of [...Object.values(status.tasks),...Object.values(status.dns_tasks)]){t.state=failed?'error':'synced';t.error=failed?longError:'';}};
      const snapshot=(id,selector)=>{const list=$(id),rows=[...list.querySelectorAll(selector+':not([hidden])')];return {count:rows.length,heights:rows.map(n=>n.getBoundingClientRect().height),widths:rows.map(n=>n.getBoundingClientRect().width),bottom:list.nextElementSibling.getBoundingClientRect().bottom};};
      const results=[];
      show('overview');$('qualityStatusModule').hidden=true;spacingRefresh();
      for(const failed of [false,true]){
        setError(failed);await refresh();for(const id of ['statusList','dnsStatusList'])paginateRendered($(id));overviewStatusResize(document,window);
        results.push(['overview',failed,snapshot('statusList','.stateRow'),snapshot('dnsStatusList','.stateRow')]);
      }
      for(const [scope,id,kind,states] of [['tasksView','tasks','sync',status.tasks],['dnsView','dnsTasks','dns',status.dns_tasks]]){
        show(scope);const list=$(id);list.innerHTML=Object.keys(states).map(name=>'<article class="task"><div class="taskHead"><div class="taskIdentity"><span class="taskIcon">◎</span><div><strong>'+name+'</strong><small '+(kind==='dns'?'data-dns-status="'+name+'"':'')+'>任务</small></div></div><div class="actions taskCardHeadActions"><button>复制</button><button>删除</button></div></div><div class="taskCardDetails"><div class="taskCardInfo">'+Array.from({length:kind==='dns'?6:4},()=>'<div class="taskCardPair"><small>数据来源</small><span>示例任务路径与配置</span></div>').join('')+'</div><div class="taskCardRun"></div><div class="taskCardMetrics"></div></div><div class="taskCardFooter"><button>执行</button><button>预览</button><button>历史记录</button><button>设置</button></div></article>').join('');
        [...list.querySelectorAll('.taskCardDetails')].forEach((box,i)=>{box.dataset.cardKind=kind;box.taskData={name:Object.keys(states)[i],enabled:true};});
        for(const failed of [false,true]){
          setError(failed);await refresh();paginateRendered(list);results.push([scope,failed,snapshot(id,'.task')]);
        }
      }
      return {results,leaked:document.body.textContent.includes('NETWORK_FAILURE'),errorBadge:!!document.querySelector('.taskCardRun .tag.bad')};
    }""")
    assert not result["leaked"] and result["errorBadge"],result
    for normal,failed in zip(result["results"][::2],result["results"][1::2]):
        assert normal[0]==failed[0] and normal[1] is False and failed[1] is True,result
        count=5 if normal[0]=="overview" else 8
        for a,b in zip(normal[2:],failed[2:]):
            assert a["count"]==b["count"]==count,(normal,failed)
            for key in ("heights","widths"):
                assert all(abs(x-y)<=0.5 for x,y in zip(a[key],b[key])),(normal,failed)
            assert abs(a["bottom"]-b["bottom"])<=0.5,(normal,failed)
    print("Long network failures preserve overview and task-card geometry")



def check_output_source_preview_rows(page):
    # Use the production sample renderer with a deterministic cached source response.
    # Three rows and a wide table must fit vertically even in a compact dialog.
    ui = (STATIC / "ui.js").read_text(encoding="utf-8")
    source = ui[ui.index("const taskSamples = new WeakMap();"):ui.index("function githubPanel(")]
    for width,height,scale in [(1920,1080,1),(1280,720,1),(1280,720,1.3),(390,844,1),(390,640,1.3)]:
        page.set_viewport_size({"width":width,"height":height})
        page.goto("http://ipsync.test/")
        page.evaluate("""scale=>{
          document.documentElement.style.setProperty('--system-font-scale',String(scale));
          window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
          window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n;};
          window.profileSettings=()=>({});window.profileEdits=()=>({});
          window.api=async()=>({rows:[]});
        }""",scale)
        page.add_script_tag(content=source)
        result=page.evaluate("""async ({width,height})=>{
          const task={source:'/opt/docker/cfgui/data/exports/result.csv',ip_column:'A'};
          const header=['IP 地址','测速端口','已发送','已接收','丢包率','TCP延迟(ms)','平均速率(MB/s)','最高速率(MB/s)','地区码','国家/地区','追踪延迟(ms)','备注'];
          const samples=Array.from({length:3},(_,i)=>({row:i+2,cells:['192.0.2.'+(i+1),'443','8','8','0','25.5','88.8','95.2','HKG','中国香港','41.5','示例'+i]}));
          taskSamples.set(task,{sig:sourceSignature(task),data:{source:task.source,header,samples,count:23,width:12,data_width:12}});
          const panel=samplePanel(task,true,task);
          const d=el('dialog',undefined,'externalEditorDialog taskOptionDialog outputOptionDialog outputLayoutV122 windowedDialog dialogSized');
          d.style.width=Math.min(1260,width-24)+'px';d.style.height=Math.min(760,height-24)+'px';
          const head=el('header','输出组合','externalEditorHead'),body=el('div',undefined,'externalEditorBody'),foot=el('footer','保存组合','externalEditorFoot');
          const card=el('section',undefined,'taskOptionCard outputSourceCard'),title=el('div',undefined,'outputSourceHead');
          title.append(el('h3','数据来源预览'),panel.test);card.append(title,panel.result);
          const fields=el('section','自定义字段','taskOptionCard outputFieldCard'),preview=el('section',undefined,'taskOptionCard outputPreviewCard');preview.append(panel.preview);
          body.append(card,fields,preview);d.append(head,body,foot);document.body.append(d);d.showModal();
          await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const scroll=card.querySelector('.outputSourceTableScroll'),table=scroll.querySelector('table'),rows=[...table.tBodies[0].rows];
          const box=scroll.getBoundingClientRect(),last=rows.at(-1).getBoundingClientRect();
          return {rows:rows.length,cols:table.tHead.rows[0].cells.length,client:scroll.clientHeight,scroll:scroll.scrollHeight,visible:last.bottom<=box.top+scroll.clientTop+scroll.clientHeight+1,cardBottom:card.getBoundingClientRect().bottom,tableBottom:box.bottom,wide:scroll.scrollWidth>scroll.clientWidth};
        }""",{"width":width,"height":height})
        assert result["rows"]==3 and result["cols"]==13,(width,height,scale,result)
        assert result["scroll"]<=result["client"]+1 and result["visible"],(width,height,scale,result)
        assert result["tableBottom"]<=result["cardBottom"]+1,(width,height,scale,result)
        if width==390:
            assert result["wide"],(width,height,scale,result)
    print("Output composition source preview: all three data rows visible, wide tables scroll horizontally")



def check_adaptive_table_rows(page):
    page.set_viewport_size({"width":1536,"height":1100})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    result=page.evaluate("""async ()=>{
      const view=document.querySelector('#terminalView');
      for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==view;
      document.querySelector('#serverPanel').hidden=false;
      document.querySelector('#termMain').hidden=true;document.querySelector('#termAux').hidden=true;
      document.body.dataset.spacingActive='terminalHosts';
      const style=document.createElement('style');document.head.append(style);
      const wrap=document.createElement('div');wrap.className='termHostTableWrap';wrap.style.cssText='height:840px;flex:none;width:100%;overflow:auto';
      const table=document.createElement('table');table.className='termHostTable';
      table.innerHTML='<thead><tr><th>名称</th><th>操作</th></tr></thead><tbody></tbody>';
      const body=table.tBodies[0],fill=n=>{body.innerHTML=Array.from({length:n},(_,i)=>'<tr><td>服务器 '+i+'</td><td><div class="actions"><button>检测</button><button>编辑</button><button>删除</button></div></td></tr>').join('');};
      const host=document.querySelector('#serverContent');host.replaceChildren(wrap);wrap.append(table);
      const wait=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      style.textContent=spacingCSS({},'desktop','terminalHosts');fill(15);bindTableFit(table,15);await wait();
      const measure=()=>({row:body.rows[0].getBoundingClientRect().height,scroll:wrap.scrollHeight,client:wrap.clientHeight,unused:wrap.clientHeight-table.getBoundingClientRect().height,target:parseFloat(table.style.getPropertyValue('--fit-row-height'))});
      const full=measure();fill(3);bindTableFit(table,15);await wait();const last=measure();
      fill(15);style.textContent=spacingCSS({'spacing.desktop.terminalHosts.tableRowMaxHeight':48},'desktop','terminalHosts');refreshFittedTables();await wait();const capped=measure();
      style.textContent=spacingCSS({},'desktop','terminalHosts');
      fill(15);wrap.style.height='440px';await wait();const small=measure();
      style.textContent=spacingCSS({'spacing.desktop.terminalHosts.tableRowMode':0,'spacing.desktop.terminalHosts.tableRowFixedHeight':44},'desktop','terminalHosts');refreshFittedTables();await wait();const fixed=measure();
      return {full,last,small,fixed,capped};
    }""")
    assert result["full"]["scroll"]<=result["full"]["client"]+1,result
    assert abs(result["full"]["unused"])<=2,result
    assert result["full"]["target"]>48 and result["capped"]["target"]==48,result
    assert result["capped"]["unused"]>20,result
    assert abs(result["full"]["row"]-result["last"]["row"])<=1,result
    assert result["small"]["target"]==32 and result["small"]["scroll"]>result["small"]["client"],result
    assert result["fixed"]["target"]==44 and abs(result["fixed"]["row"]-44)<=1,result
    print("Adaptive table: 15 rows fit, last page stable, small viewport scrolls, fixed mode works")


def check_command_table_fit(page):
    page.set_viewport_size({"width":1536,"height":1100})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content=(STATIC/"layout-preferences.js").read_text(encoding="utf-8"))
    ui=(STATIC/"ui.js").read_text(encoding="utf-8")
    page.add_script_tag(content=ui[ui.index("function validPageSize("):ui.index("function normalizeSystemPreferences(")]+ui[ui.index("function bindPageSizeSelect("):ui.index("function selectOverviewPage(")])
    terminal=(STATIC/"terminal.js").read_text(encoding="utf-8")
    start=terminal.index("function drawCommands(){")
    end=terminal.index("let terminalPageRestored=",start)
    page.add_script_tag(content=terminal[start:end])
    result=page.evaluate("""async ()=>{
      window.$=id=>document.getElementById(id);
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
      window.uiSortHeader=(label)=>el('th',label);window.uiSortedRows=rows=>rows;
      window.readSystemPreferences=()=>({rememberPage:false});window.allCommandGroups=()=>[];window.sharedCommands=()=>{};
      window.commandPage={page:1,size:15};window.commandGroup='';window.commandSearch='';window.commandSelected=new Set();window.commandSort={};
      window.commands=Array.from({length:18},(_,i)=>({name:'命令 '+i,command:('echo long-command-'.repeat(40)+'\\n').repeat(4),group:''}));
      document.body.classList.add('navPinned');
      const view=$('terminalView');for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==view;
      $('serverPanel').hidden=true;$('termMain').hidden=true;const aux=$('termAux');aux.hidden=false;aux.classList.add('terminalCommandsPage');
      document.body.dataset.spacingActive='terminalCommands';
      const style=document.createElement('style');style.textContent=spacingCSS({},'desktop','terminalCommands');document.head.append(style);
      const wait=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      const measure=()=>{const table=aux.querySelector('table'),wrap=table.parentElement,rows=[...table.tBodies[0].rows],cell=rows[0].cells[2],pager=aux.querySelector('.listPager');return {rows:rows.length,heights:rows.map(r=>r.getBoundingClientRect().height),target:parseFloat(table.style.getPropertyValue('--fit-row-height')),unused:wrap.clientHeight-table.getBoundingClientRect().height,scroll:wrap.scrollHeight,client:wrap.clientHeight,fullText:cell.title===commands[0].command,nowrap:getComputedStyle(cell).whiteSpace,ellipsis:getComputedStyle(cell).textOverflow,pagerSize:pager.querySelector('select').value};};
      drawCommands();await wait();const first=measure();
      commandPage.page=2;drawCommands();await wait();const last=measure();
      commandPage.page=1;commandPage.size=20;drawCommands();await wait();const twenty=measure();
      return {first,last,twenty};
    }""")
    first,last,twenty=result["first"],result["last"],result["twenty"]
    assert first["rows"]==15 and first["pagerSize"]=="15",result
    assert first["fullText"] and first["nowrap"]=="nowrap" and first["ellipsis"]=="ellipsis",result
    assert first["scroll"]<=first["client"]+1 and abs(first["unused"])<=2,result
    assert max(first["heights"])-min(first["heights"])<=1,result
    assert last["rows"]==3 and abs(last["heights"][0]-first["heights"][0])<=1,result
    assert twenty["rows"]==18 and twenty["pagerSize"]=="20" and twenty["target"]<=first["target"],result
    print("Quick commands: 15-row fill, long command preview, last page and page-size change passed")

def check_dialog_dismiss_actions(page):
    """Use the real decision and task-editor code with only persistence mocked."""
    source = (STATIC / "ui.js").read_text(encoding="utf-8")
    decision = source[source.index("let activeDecision=null"):source.index("let noticeTimer=0")]
    task_editor = source[source.index("let taskEditorOpening=false"):source.index("function attachTaskBody")]
    outside = (STATIC / "external-editor.js").read_text(encoding="utf-8")
    outside_decision = outside[outside.index("function decision("):outside.index("async function save()")]
    page.goto("http://ipsync.test/")
    page.add_script_tag(content="""
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls='secondary')=>{const b=el('button',text,cls);b.type='button';b.onclick=fn;return b;};
      window.$=id=>document.getElementById(id);
      window.taskEditor=null;window.cfg={tasks:[{name:'Original'}],dns_tasks:[]};window.writes=0;
      window.ensureSaved=async()=>{if(taskEditor)writes++;};
      window.render=window.renderTasks=window.renderDnsTasks=window.recalcDirty=window.saveIndicator=()=>{};
      window.showDialog=d=>{document.body.append(d);d.addEventListener('close',()=>d.remove(),{once:true});d.showModal();};
      window.fail=e=>{throw e;};
    """ + decision + task_editor + outside_decision)
    for width in (1440, 390):
        page.set_viewport_size({"width":width,"height":900})
        page.evaluate("()=>{window.answer=uiConfirm('测试确认');}")
        d=page.locator("dialog.decisionDialog")
        assert d.locator(".decisionActions button").count()==1
        assert d.get_by_role("button", name="取消", exact=True).count()==0
        assert page.evaluate("document.activeElement.classList.contains('decisionClose')")
        d.get_by_role("button",name="关闭确认框").click()
        assert page.evaluate("answer") is False
        page.evaluate("()=>{window.answer=uiConfirm('测试确认');}")
        page.keyboard.press("Escape")
        assert page.evaluate("answer") is False
        page.evaluate("()=>{window.answer=uiConfirm('测试确认');}")
        d.locator(".decisionOK").click()
        assert page.evaluate("answer") is True
        page.evaluate("()=>{window.answer=uiPrompt('名称','原值');}")
        d.get_by_role("button",name="关闭确认框").click()
        assert page.evaluate("answer") is None
        page.evaluate("()=>openTaskEditor('sync',cfg.tasks[0])")
        task=page.locator("dialog.taskSettingsDialog")
        assert task.locator(".taskSettingsFooter button").count()==1
        assert task.get_by_role("button",name="完成",exact=True).count()==1
        page.evaluate("()=>{cfg.tasks[0].name='Changed'}")
        task.get_by_role("button",name="关闭任务设置").click()
        d.get_by_role("button",name="关闭确认框").click()
        assert task.is_visible() and page.evaluate("cfg.tasks[0].name")=="Changed"
        task.get_by_role("button",name="关闭任务设置").click()
        d.get_by_role("button",name="放弃修改",exact=True).click()
        task.wait_for(state="detached")
        assert page.evaluate("cfg.tasks[0].name")=="Original"
        page.evaluate("()=>openTaskEditor('sync',cfg.tasks[0])")
        task.get_by_role("button",name="完成",exact=True).click()
        task.wait_for(state="detached")
        page.evaluate("()=>{window.answer=decision('测试外部编辑器关闭');}")
        external=page.locator("dialog.editorDecision")
        assert external.locator("div button").count()==1
        external.get_by_role("button",name="关闭确认框").click()
        assert page.evaluate("answer") is False
    assert page.evaluate("writes")==2
    print("Dialog footer: safe close, Escape, draft rollback, completion and external editor passed on desktop and mobile")


def check_decision_geometry(page):
    """Resize the real confirmation window, close it, and restore by purpose."""
    source=(STATIC/"ui.js").read_text(encoding="utf-8")
    helpers=source[source.index("function uiLayoutHash("):source.index("function uiPageState(")]
    chrome=source[source.index("const nativeShowModal="):source.index("function prepareDialog(")]
    decision=source[source.index("let activeDecision=null"):source.index("let noticeTimer=0")]
    page.set_viewport_size({"width":1440,"height":1000})
    page.goto("http://ipsync.test/")
    page.add_script_tag(content="""
      window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
      window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n;};
      window.remember=true;window.layoutStore={};
      window.readSystemPreferences=()=>({rememberWindows:window.remember});
      window.uiRemember=(key,value)=>{layoutStore[key]=value;};
      window.uiPreference=(key,fallback)=>layoutStore[key]??fallback;
      window.uiWindowLayoutsLoaded=true;window.uiWindowLayoutsReady=Promise.resolve();
      window.uiTextareaWatch=new Map();
      window.uiScanTextareas=window.updateMobileDialogViewport=()=>{};
    """+helpers+chrome+decision)
    d=page.locator("dialog.decisionDialog")
    def open_dialog(title,message):
        page.evaluate("""({title,message})=>{window.answer=uiConfirm(message,{title,tone:'danger',confirmText:'彻底删除'});}""",{"title":title,"message":message})
        d.wait_for(state="visible")
        return d.bounding_box()
    def close():
        d.locator(".decisionClose").click()
        d.wait_for(state="detached")
        assert page.evaluate("answer") is False
    initial=open_dialog("确认彻底删除","测试文件")
    handle=d.locator(".dialogWindowResize").bounding_box()
    x,y=handle["x"]+handle["width"]/2,handle["y"]+handle["height"]/2
    page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+140,y+120,steps=8);page.mouse.up()
    changed=d.bounding_box()
    assert changed["width"]>initial["width"]+100 and changed["height"]>initial["height"]+80,(initial,changed)
    close()
    restored=open_dialog("确认彻底删除","另一个文件")
    assert all(abs(restored[k]-changed[k])<=2 for k in ("x","y","width","height")),(changed,restored)
    close()
    other=open_dialog("确认移入回收站","测试文件")
    assert abs(other["width"]-initial["width"])<=2 and abs(other["height"]-initial["height"])<=2,(other,initial)
    close()
    page.evaluate("window.remember=false")
    disabled=open_dialog("确认彻底删除","测试文件")
    assert abs(disabled["width"]-initial["width"])<=2 and abs(disabled["height"]-initial["height"])<=2,(disabled,initial)
    close()
    print("Decision window: resize, reopen, independent sizes and memory preference passed")


def check_archive_progress_dialog(page):
    """Use the actual progress dialog and Chrome's progress element on both layouts."""
    source=(STATIC/"ui.js").read_text(encoding="utf-8")
    helpers=source[source.index("function uiLayoutHash("):source.index("function uiPageState(")]
    chrome=source[source.index("const nativeShowModal="):source.index("function prepareDialog(")]
    modal=source[source.index("function editorModal("):source.index("function editorField(")]
    task_ui=source[source.index("let fmClipboard=null;"):source.index("async function fmRecycleCenter()")]
    for width,height in ((1440,900),(390,844)):
        page.set_viewport_size({"width":width,"height":height})
        page.goto("http://ipsync.test/")
        page.add_script_tag(content="""
          window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
          window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n;};
          window.readSystemPreferences=()=>({rememberWindows:false});
          window.uiRemember=()=>{};window.uiPreference=(key,fallback)=>fallback;
          window.uiWindowLayoutsLoaded=true;window.uiWindowLayoutsReady=Promise.resolve();
          window.uiTextareaWatch=new Map();window.uiScanTextareas=window.updateMobileDialogViewport=()=>{};
          window.job={id:'a',kind:'compress',path:'示例文件夹.zip',state:'running',archive_step:2,message:'压缩文件中',done:1024,total:4096,speed:512};
          window.api=async (url,request)=>{if(request.action!=='workspace_task')throw Error('unexpected action');return {...job};};
        """+helpers+chrome+modal+task_ui)
        page.evaluate("()=>fmArchiveProgressDialog(job)")
        d=page.locator("dialog.fmArchiveProgressDialog")
        d.wait_for(state="visible")
        bar=d.locator("progress.fmTaskPhaseBar")
        assert bar.is_visible()
        assert bar.evaluate("e=>e.value/e.max")==.25
        size=bar.bounding_box()
        assert size["width"]>130 and size["height"]>=9,size
        assert d.locator(".fmArchiveStageCurrent").inner_text()=="压缩"
        page.evaluate("()=>Object.assign(job,{archive_step:3,message:'验证归档',done:2048})")
        page.wait_for_function("document.querySelector('dialog.fmArchiveProgressDialog progress').value===2048")
        assert d.locator(".fmArchiveStageCurrent").inner_text()=="校验"
        page.evaluate("()=>Object.assign(job,{state:'success',archive_step:4,done:4096,message:'传输完成并校验'})")
        page.wait_for_function("document.querySelector('dialog.fmArchiveProgressDialog .fmArchiveStageTrack').querySelectorAll('.fmArchiveStageDone').length===4")
        assert bar.evaluate("e=>e.value/e.max")==1
        assert d.get_by_role("button",name="取消任务").count()==0
        d.evaluate("e=>e.close()")
        d.wait_for(state="detached")
    print("Archive progress: live phase/byte progress, completion and mobile/desktop visibility passed")


def check_transfer_center_filters(page):
    """Exercise the actual filter controls and a paged task list at desktop/mobile sizes."""
    source=(STATIC/"ui.js").read_text(encoding="utf-8")
    helpers=source[source.index("function uiLayoutHash("):source.index("function uiPageState(")]
    chrome=source[source.index("const nativeShowModal="):source.index("function prepareDialog(")]
    modal=source[source.index("function editorModal("):source.index("function editorField(")]
    task_ui=source[source.index("let fmClipboard=null;"):source.index("async function fmRecycleCenter()")]
    for width,height in ((1440,900),(390,844)):
        page.set_viewport_size({"width":width,"height":height})
        page.goto("http://ipsync.test/")
        page.add_script_tag(content="""
          window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
          window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n;};
          window.readSystemPreferences=()=>({rememberWindows:false});
          window.uiRemember=()=>{};window.uiPreference=(key,fallback)=>fallback;
          window.uiWindowLayoutsLoaded=true;window.uiWindowLayoutsReady=Promise.resolve();
          window.uiTextareaWatch=new Map();window.uiScanTextareas=window.updateMobileDialogViewport=()=>{};
          window.fmResumePicker=window.notice=()=>{};
          window.uiConfirm=async()=>true;window.fail=e=>{throw e;};
          const ago=n=>{const d=new Date();d.setHours(0,0,0,0);d.setDate(d.getDate()-n);return d;};
          window.oldDay=ago(40);window.taskRequests=[];
          window.mockTasks=[...Array.from({length:65},(_,i)=>({id:'t'+i,kind:'upload',path:'报告'+i+'.txt',created:ago(i%10).getTime()/1000,state:'success',message:'已完成',done:1,total:1})),
            {id:'old',kind:'compress',path:'旧历史/目标.zip',created:oldDay.getTime()/1000,state:'error',message:'错误',done:0,total:1}];
          window.api=async(url,q)=>{
            if(q.action!=='workspace_tasks')throw Error('unexpected action');
            taskRequests.push({...q});
            const tasks=mockTasks.filter(t=>(!q.query||t.path.includes(q.query))&&(!q.state||q.state===t.state)&&
              (q.created_from===undefined||t.created>=q.created_from)&&(q.created_before===undefined||t.created<q.created_before));
            const page=Math.min(q.page,Math.max(1,Math.ceil(tasks.length/q.page_size)));
            const stats={};for(const t of tasks)stats[t.state]=(stats[t.state]||0)+1;
            return {tasks:tasks.slice((page-1)*q.page_size,page*q.page_size),total:tasks.length,page,page_size:q.page_size,stats};
          };
        """+helpers+chrome+modal+task_ui)
        page.evaluate("()=>fmTransferCenter()")
        d=page.locator("dialog.fmTransferCenterDialog")
        d.wait_for(state="visible")
        query=d.get_by_role("searchbox",name="搜索传输任务")
        mode=d.get_by_label("日期筛选")
        state=d.get_by_label("任务状态")
        results=d.locator(".fmTransferResults")
        rows=results.locator(".fmShareRow")
        assert rows.count()==30 and query.is_visible() and mode.is_visible()
        assert rows.locator('.fmTransferTaskStatus').count()==30
        first=rows.first
        bar=first.locator('progress')
        assert bar.count()==1
        card_box=first.bounding_box();bar_box=bar.bounding_box()
        assert bar_box['width']>=card_box['width']-34,(width,card_box,bar_box)
        assert first.evaluate('r=>r.scrollWidth<=r.clientWidth+2')
        if width>900:assert card_box['height']<210,card_box

        assert not d.locator(".fmTransferDateFields").is_visible()
        assert d.locator(".fmTransferFilters").evaluate("e=>e.scrollWidth<=e.clientWidth+2")
        assert results.evaluate("e=>e.scrollHeight>e.clientHeight")
        d.get_by_role("button",name="下一页").click()
        page.wait_for_function("taskRequests.at(-1).page===2")
        mode.select_option("7")
        page.wait_for_function("taskRequests.at(-1).page===1&&taskRequests.at(-1).created_from!==undefined")
        query.fill("目标.zip")
        page.wait_for_function("taskRequests.at(-1).query==='目标.zip'&&document.querySelectorAll('.fmTransferResults .fmShareRow').length===0")
        assert rows.count()==0
        mode.select_option("all")
        page.wait_for_function("taskRequests.at(-1).created_from===undefined&&document.querySelectorAll('.fmTransferResults .fmShareRow').length===1")
        assert "旧历史/目标.zip" in rows.first.inner_text() and "创建：" in rows.first.inner_text()
        mode.select_option("single")
        assert d.get_by_label("日期",exact=True).is_visible()
        old=page.evaluate("()=>fmTransferDayText(oldDay)")
        d.get_by_label("日期",exact=True).fill(old)
        page.wait_for_function("document.querySelectorAll('.fmTransferResults .fmShareRow').length===1")
        state.select_option("success")
        page.wait_for_function("taskRequests.at(-1).state==='success'&&document.querySelectorAll('.fmTransferResults .fmShareRow').length===0")
        state.select_option("error")
        page.wait_for_function("document.querySelectorAll('.fmTransferResults .fmShareRow').length===1")
        mode.select_option("range")
        assert d.get_by_label("开始日期").is_visible() and d.get_by_label("结束日期").is_visible()
        d.get_by_label("开始日期").fill(old)
        d.get_by_label("结束日期").fill(old)
        page.wait_for_function("taskRequests.at(-1).created_from===oldDay.getTime()/1000&&taskRequests.at(-1).created_before===(new Date(oldDay.getFullYear(),oldDay.getMonth(),oldDay.getDate()+1)).getTime()/1000")
        assert rows.count()==1
        assert d.locator(".fmTransferFilters").evaluate("e=>e.scrollWidth<=e.clientWidth+2")
        d.evaluate("e=>e.close()")
        d.wait_for(state="detached")
    print("Transfer center: real search/date/status controls, pagination and responsive filter layout passed")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        def route_handler(route):
            path=route.request.url.split("?",1)[0].removeprefix("http://ipsync.test/")
            if path=="":
                route.fulfill(status=200,content_type="text/html; charset=utf-8",body=SHELL)
            elif path in {"ui.css","help-ui.css","mobile-shell.css","mobile-tasks.css","mobile-files.css","mobile-management.css","mobile-pagination.css"}:
                route.fulfill(status=200,content_type="text/css; charset=utf-8",body=(STATIC/path).read_text(encoding="utf-8"))
            else:
                route.fulfill(status=404,body="")
        page.route("**/*",route_handler)
        total=0
        # Compare desktop fixed geometry and mobile responsive geometry to the real preview.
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
        check_canvas_resize(page)
        check_manual_layout(page)
        check_control_effects(page)
        check_fixed_task_rows(page)
        check_unified_task_rows(page)
        check_file_navigation_bars(page)
        check_management_spacing(page)
        check_overview_five_slots(page)
        check_quality_rank_fill(page)
        check_quality_toolbar_spacing(page)
        check_file_window_title_height(page)
        check_advanced_backup_alignment(page)
        check_integrated_layout_defaults(page)
        check_error_card_geometry(page)
        check_output_source_preview_rows(page)
        check_adaptive_table_rows(page)
        check_command_table_fit(page)
        check_dialog_dismiss_actions(page)
        check_decision_geometry(page)
        check_archive_progress_dialog(page)
        check_transfer_center_filters(page)
        browser.close()

if __name__=="__main__":
    main()
