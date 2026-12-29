"""Real mobile overview with populated status cards, shared layout and one natural scroller."""
from pathlib import Path
import os
import copy
import tempfile
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
from test_mobile_content_browser import STATUS, check_rows
from test_mobile_console_browser import navigate
import yaml

ROOT=Path(__file__).resolve().parents[1]
SCREENSHOTS=Path(os.environ.get('MOBILE_VISUAL_DIR','/tmp/ipsync-mobile-overview'))
SCROLL_CHECK="""() => {
 const w=document.querySelector('.workspace'),main=document.querySelector('main'),r=w.getBoundingClientRect(),scroll=document.scrollingElement,errors=[];
 for(const n of document.querySelectorAll('#overview,#statusPanel,#syncStatusModule,#dnsStatusModule,#syncStatusGroup,#dnsStatusGroup,#statusList,#dnsStatusList')){
  if(!n.getClientRects().length)continue;
  const cs=getComputedStyle(n);
  if(cs.overflowY!=='visible'||cs.maxHeight!=='none'||n.scrollHeight>n.clientHeight+2)errors.push([n.id,cs.overflowY,cs.maxHeight,n.scrollHeight,n.clientHeight]);
 }
 const check=(list,n,expected)=>{
  for(const row of document.querySelectorAll('#'+list+'>.stateRow:not([hidden])')){
   if(!row.getClientRects().length)continue;
   const boxes=[...row.querySelectorAll(':scope>.ipMetric')].map(el=>el.getBoundingClientRect());
   const groups=[];
   for(const box of boxes){
    let group=groups.find(g=>Math.abs(g[0].top-box.top)<2);
    if(!group){group=[];groups.push(group);}
    group.push(box);
   }
   if(boxes.length!==n||groups.map(g=>g.length).join(',')!==expected.join(','))errors.push([list,'metric tracks',groups.map(g=>g.length)]);
   for(const group of groups){
    if(group.length>1&&Math.max(...group.map(x=>x.width))-Math.min(...group.map(x=>x.width))>2)errors.push([list,'unbalanced metrics',group.map(x=>x.width)]);
    if(group.length&&group.at(-1).right-group[0].left<row.clientWidth-25)errors.push([list,'incomplete row',row.clientWidth,group.at(-1).right-group[0].left]);
   }
  }
 };
 check('statusList',4,[2,2]);check('dnsStatusList',5,[3,2]);
 return {errors,workspaceWidth:r.width,workspaceHeight:r.height,mainHeight:main.getBoundingClientRect().height,scrollWidth:scroll.scrollWidth,clientWidth:scroll.clientWidth,scrollHeight:scroll.scrollHeight,clientHeight:scroll.clientHeight,workspaceScrollTop:w.scrollTop,overflowY:getComputedStyle(w).overflowY,rootOverflow:getComputedStyle(scroll).overflowY};
}"""

def check_geometry(page,label,width,height):
    result=page.evaluate(SCROLL_CHECK)
    assert not result['errors'],(label,result)
    assert result['overflowY']=='visible' and result['rootOverflow']=='auto' and result['clientHeight']<=height+1 and result['workspaceScrollTop']==0,(label,result)
    assert result['workspaceWidth']<=width+1 and result['scrollWidth']<=result['clientWidth']+1,(label,result)
    return result

def check_last_pager(page,label):
    pager=page.locator('#dnsStatusModule .statusPager')
    pager.scroll_into_view_if_needed()
    result=pager.evaluate("""p=>{const r=p.getBoundingClientRect(),h=innerHeight;return {scroll:document.scrollingElement.scrollTop,top:r.top,bottom:r.bottom,viewportTop:0,viewportBottom:h,controls:[...p.querySelectorAll('select,input,button')].every(n=>{const q=n.getBoundingClientRect();return q.top>=-1&&q.bottom<=h+1})};}""")
    assert result['scroll']>0 and result['top']>=result['viewportTop']-1 and result['bottom']<=result['viewportBottom']+1 and result['controls'],(label,result)

def main():
    SCREENSHOTS.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);cfg=data/'config.yaml'
        config=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'));config['tasks']=[];config['dns_tasks']=[]
        cfg.write_text(yaml.safe_dump(config,allow_unicode=True),encoding='utf-8')
        console=Console(cfg,data);server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height,scale in ((379,729,1.2),(320,568,1.3),(844,390,1.2)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    status=copy.deepcopy(STATUS)
                    page=ctx.new_page();page.route('**/api/status',lambda r:r.fulfill(json=status))
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    page.evaluate("scale=>document.documentElement.style.setProperty('--system-font-scale',String(scale))",scale)
                    page.locator('#statusList .stateRow').first.wait_for()
                    page.locator('#dnsStatusList .stateRow').first.wait_for()
                    page.locator('#dnsStatusModule .statusPager').wait_for()
                    page.wait_for_timeout(150)
                    assert check_geometry(page,'default',width,height)['scrollHeight']>height+100
                    check_rows(page,'#statusList .stateRow',f'{width} sync',2)
                    check_rows(page,'#dnsStatusList .stateRow',f'{width} DNS',5)
                    page.screenshot(path=str(SCREENSHOTS/f'{width}-overview.png'))
                    if width==379:
                        cdp=ctx.new_cdp_session(page)
                        def swipe(distance):
                            before=page.evaluate('()=>scrollY')
                            x,y=190,530
                            cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
                            for step in range(1,9):
                                cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':y-distance*step/8}]})
                                page.wait_for_timeout(18)
                            page.wait_for_timeout(200)
                            cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                            page.wait_for_timeout(150)
                            assert page.evaluate('()=>scrollY')>before
                        swipe(350)
                        page.wait_for_function('()=>window.scrollY>100',timeout=3000)
                        page.evaluate("()=>{window.anchorRow=document.querySelector('#statusList>.stateRow');window.anchorName=anchorRow.querySelector('.stateName');}")
                        def location():
                            return page.evaluate("""()=>({scroll:scrollY,top:document.querySelector('main').getBoundingClientRect().top,
                              height:document.querySelector('.workspace').getBoundingClientRect().height,
                              innerScroll:document.querySelector('.workspace').scrollTop,
                              rowRetained:document.querySelector('#statusList>.stateRow')===anchorRow,
                              nameRetained:anchorRow.querySelector('.stateName')===anchorName,
                              anchorDocumentY:anchorRow.getBoundingClientRect().top+scrollY})""")
                        previous=location()
                        for i,vh in enumerate((800,735,815,728,790,729)):
                            page.set_viewport_size({'width':width,'height':vh})
                            # A changing poll value must not replace the row that Chrome is anchoring.
                            first=next(iter(status['tasks'].values()));first['total_ips']=1085+i
                            page.evaluate("()=>refresh()")
                            page.wait_for_timeout(75)
                            after=location()
                            assert abs(after['scroll']-previous['scroll'])<=2 and after['innerScroll']==0 and after['rowRetained'] and after['nameRetained'],(i,previous,after)
                            assert abs(after['anchorDocumentY']-previous['anchorDocumentY'])<=2 and abs(after['height']-previous['height'])<=2,(i,previous,after)
                            swipe(90)
                            current=location()
                            assert current['scroll']>after['scroll'] and abs((current['top']-after['top'])+(current['scroll']-after['scroll']))<=2,(i,after,current)
                            previous=current
                        before=location()['scroll']
                        open_box=page.locator('#navOpen').bounding_box()
                        page.touchscreen.tap(open_box['x']+open_box['width']/2,open_box['y']+open_box['height']/2)
                        assert page.evaluate("()=>getComputedStyle(document.documentElement).overflowY")== 'hidden'
                        page.locator('#navClose').click()
                        page.wait_for_function("()=>!document.body.classList.contains('navOverlayOpen')")
                        page.wait_for_timeout(150)
                        assert abs(location()['scroll']-before)<=2,('drawer',before,location())
                        navigate(page,'[data-view="tasksView"]',None,'#tasksView')
                        assert page.evaluate("()=>scrollY===0&&document.querySelector('.workspace').scrollTop===0")
                        navigate(page,'[data-view="overview"]',None,'#overview')
                        assert page.evaluate("()=>scrollY===0&&document.querySelector('.workspace').scrollTop===0")
                    check_last_pager(page,'default')
                    page.screenshot(path=str(SCREENSHOTS/f'{width}-bottom.png'))
                    # Bootstrap and explicit custom presets must not resurrect the desktop fit.
                    page.evaluate("()=>{document.getElementById('customSpacingRules').textContent='';document.body.setAttribute('data-spacing-bootstrap','')}")
                    check_geometry(page,'bootstrap',width,height);check_last_pager(page,'bootstrap')
                    page.evaluate("()=>spacingRefresh({'spacing.mobile.overview.bottom':3,'spacing.mobile.overviewSync.moduleMinHeight':210,'spacing.mobile.overviewSync.rowMinHeight':65,'spacing.mobile.overviewDns.rowMinHeight':72})")
                    check_geometry(page,'custom',width,height);check_last_pager(page,'custom')
                    # Keyboard/short visual viewport: content remains reachable using the same scroller.
                    short=300 if height>390 else 230
                    page.evaluate("h=>{document.documentElement.style.setProperty('--dialog-vh',h+'px');document.documentElement.dataset.mobileKeyboard='1'}",short)
                    check_geometry(page,'keyboard CSS variable',width,height);check_last_pager(page,'keyboard CSS variable')
                    page.set_viewport_size({'width':width,'height':short})
                    check_geometry(page,'short viewport',width,short);check_last_pager(page,'short viewport')
                    page.set_viewport_size({'width':width,'height':height})
                    page.evaluate("h=>{document.documentElement.style.setProperty('--dialog-vh',h+'px');delete document.documentElement.dataset.mobileKeyboard}",height)
                    for group in ('syncStatusGroup','dnsStatusGroup'):
                        page.locator('button[aria-controls="'+group+'"]').click()
                        page.locator('#'+group).wait_for(state='hidden')
                        check_geometry(page,'folded '+group,width,height)
                    for group in ('syncStatusGroup','dnsStatusGroup'):
                        page.locator('button[aria-controls="'+group+'"]').click()
                        page.locator('#'+group).wait_for(state='visible')
                    check_geometry(page,'expanded again',width,height);check_last_pager(page,'expanded again')
                    if width==379:
                        preview=page.evaluate("""async () => {
                          const frame=document.createElement('iframe');frame.setAttribute('sandbox','allow-same-origin');
                          frame.style.cssText='position:fixed;left:-400px;top:0;width:360px;height:590px;border:0';
                          const [html,live]=await Promise.all([layoutPreviewTemplate(),layoutPreviewCollect('overview')]);
                          const loaded=new Promise(resolve=>frame.onload=resolve);
                          frame.srcdoc=layoutPreviewDocument(html,'overview','mobile',layoutPreviewAppearance(),live);
                          document.body.append(frame);await loaded;
                          const d=frame.contentDocument,w=frame.contentWindow;
                          d.getElementById('layoutPreviewRules').textContent=spacingCSS({},'mobile','overview');
                          layoutPreviewOverviewPagination(d,w);
                          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                          const workspace=d.querySelector('.workspace'),pager=d.querySelector('#dnsStatusModule .statusPager');
                          d.scrollingElement.scrollTop=d.scrollingElement.scrollHeight;
                          const boxes=[...d.querySelector('#statusList>.stateRow').querySelectorAll(':scope>.ipMetric')].map(e=>e.getBoundingClientRect());
                          const result={height:d.scrollingElement.clientHeight,scroll:d.scrollingElement.scrollTop,lastBottom:pager.getBoundingClientRect().bottom,
                           viewportBottom:w.innerHeight,overflow:w.getComputedStyle(workspace).overflowY,
                           metrics:boxes.length===4&&Math.abs(boxes[0].top-boxes[1].top)<2&&Math.abs(boxes[2].top-boxes[3].top)<2&&boxes[2].top>boxes[0].bottom};
                          frame.remove();return result;
                        }""")
                        assert abs(preview['height']-590)<=1 and preview['scroll']>0 and preview['lastBottom']<=preview['viewportBottom']+1 and preview['overflow']=='visible' and preview['metrics'],preview
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();thread.join(timeout=3)
    print('Mobile overview 2×2 metric cards, DNS 3+2, custom/bootstrap/keyboard/folds and full-page scroll passed.')

if __name__=='__main__':main()
