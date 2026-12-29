"""Authenticated mobile pagers across home, tasks, DNS, sync, logs, cloud accounts.

Uses local fixtures only. Set MOBILE_PAGINATION_VISUAL_DIR for per-footer screenshots.
"""
from pathlib import Path
import copy, json, os, tempfile, threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import Error as PlaywrightError, sync_playwright
from webui import Console, make_handler
from test_mobile_console_browser import navigate, geometry
from test_mobile_content_browser import STATUS as BASE_STATUS, QUALITY
from test_mobile_management_browser import JOBS, LOGS, HOSTS, COMMANDS
import netdisk, yaml

ROOT=Path(__file__).resolve().parents[1]
SAMPLES=((320,568,1.3),(360,740,1),(379,729,1.15),(390,844,1),(430,932,1.15),(844,390,1.2))

def capture(pager,width,height,name):
    target=os.environ.get('MOBILE_PAGINATION_VISUAL_DIR')
    if target:
        root=Path(target);root.mkdir(parents=True,exist_ok=True)
        pager.screenshot(path=str(root/f'{width}x{height}-{name}.png'),animations='disabled')

def check(pager,width,height,name,grouped=True):
    # Background refresh may replace the footer between measuring and
    # screenshotting it. Resolve the locator again and recheck all geometry.
    try:
        check_current(pager,width,height,name,grouped)
    except PlaywrightError as exc:
        if 'Element is not attached to the DOM' not in str(exc):raise
        check_current(pager,width,height,name,grouped)

def check_current(pager,width,height,name,grouped):
    pager.wait_for(state='visible');pager.evaluate("e=>e.scrollIntoView({block:'center',inline:'nearest'})")
    result=pager.evaluate("""(e)=>{
      const q=n=>{const r=n.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height}},
        p=q(e),controls=[...e.querySelectorAll('button,select,input')].filter(n=>n.getClientRects().length),
        c=controls.map(n=>({...q(n),type:n.tagName,name:n.getAttribute('aria-label')||n.textContent})),
        meta=e.querySelector('.pagerMeta'),nav=e.querySelector('.pagerNavigation'),
        parent=nav?.parentElement||e,box=q(parent),style=getComputedStyle(parent),right=parseFloat(style.paddingRight)||0,left=parseFloat(style.paddingLeft)||0,
        over=c.some(n=>n.left<p.left-1||n.right>p.right+1||n.top<p.top-1||n.bottom>p.bottom+1),
        reaches=controls.every(n=>{const r=q(n),hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return n===hit||n.contains(hit)});
      return {p,c,over,reaches,scroll:e.scrollWidth,client:e.clientWidth,meta:meta&&q(meta),nav:nav&&q(nav),row:box,left,right,visibleText:e.innerText};
    }""")
    assert not result['over'] and result['reaches'] and result['scroll']<=result['client']+1,(name,width,result)
    assert result['p']['left']>=-1 and result['p']['right']<=width+1 and result['p']['top']>=-1 and result['p']['bottom']<=height+1,(name,width,result)
    if grouped:
        assert result['meta'] and result['nav'],(name,result)
        assert abs(result['meta']['left']-result['row']['left']-result['left'])<=2,(name,width,result)
        assert abs(result['row']['right']-result['right']-result['nav']['right'])<=2,(name,width,result)
        assert len(result['c'])==4 and all(c['height']>=29 for c in result['c']),(name,result)
        # The right group must stay connected, even where an oversized count wraps.
        ys=[c['top'] for c in result['c'] if c['type']!='SELECT']
        assert max(ys)-min(ys)<=2,(name,result)
    print(width,name,round(result['p']['height']),result['visibleText'].replace('\n',' '),flush=True)
    capture(pager,width,height,name)

def exercise(pager,grouped=True):
    size=pager.locator('select')
    if size.locator('option[value="5"]').count():size.select_option('5')
    prev=pager.get_by_role('button',name='上一页',exact=True)
    nxt=pager.get_by_role('button',name='下一页',exact=True)
    jump=pager.get_by_role('spinbutton',name='跳转页码')
    if int(jump.get_attribute('max'))>1:
        # Normalize remembered state across samples.
        jump.fill('1');jump.press('Tab')
        assert prev.is_disabled() and nxt.is_enabled()
        nxt.click();assert jump.input_value()=='2'
        prev.click();assert jump.input_value()=='1'
        jump.fill(jump.get_attribute('max'));jump.press('Tab')
        assert nxt.is_disabled() and prev.is_enabled()
        jump.fill('1');jump.press('Tab')
    else:assert prev.is_disabled() and nxt.is_disabled()

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        example=cfg['tasks'][0];cfg['tasks']=[];cfg['dns_tasks']=[];cfg['monitor']['process_on_start']=False
        status=copy.deepcopy(BASE_STATUS)
        for i in range(8):
            task=copy.deepcopy(example);task.update(name=f'同步分页测试 {i+1}',enabled=False,source='source.xlsx',target=f'example-{i}.txt');cfg['tasks'].append(task)
            cfg['dns_tasks'].append({'name':f'DNS 分页测试 {i+1}','enabled':False,'zone_id':'0'*32,'record_name':f'test-{i}.example.com','record_type':'A','count':25,'days':2,'source_kind':'local','source':'summary.xlsx','date_column':'A','ip_column':'B','country_column':'J','sheet':0,'start_row':2,'linked_task':task['name']})
        cfg['cloudflare']['zones']=[{'id':'0'*32,'name':'example.com'}]
        path=data/'config.yaml';path.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8');console=Console(path,data)
        ids=[]
        for i in range(13):
            ids.append(netdisk.manage(console,{'action':'save','config':{'provider':'quark','label':f'夸克测试 {i+1}','credential':f'__pus=fixture-{i}'}})['entry']['id'])
        server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'));worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        url=f'http://127.0.0.1:{server.server_port}'
        try:
            with patch.object(netdisk.Client,'quota',return_value={'total_bytes':0,'used_bytes':0,'free_bytes':0}),patch.object(netdisk.Client,'connection_status',return_value={'ok':True}),sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height,scale in SAMPLES:
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    ctx.add_init_script('localStorage.setItem("ipsync.terminalCommands",'+json.dumps(json.dumps(COMMANDS,ensure_ascii=False),ensure_ascii=False)+');')
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.route('**/api/status',lambda r:r.fulfill(json=status))
                    page.route('**/api/logs',lambda r:r.fulfill(json={'text':LOGS}))
                    def quality_route(r):
                        if r.request.method=='POST' and r.request.post_data_json.get('action')=='detail':
                            rows=[{'ip':f'192.0.2.{i+1}','region_code':'TEST','latency':'10','speed':'3'} for i in range(12)]
                            r.fulfill(json={'rows':rows,'region_counts':[{'code':'TEST','count':len(rows)}],'delete_count':len(rows),'updated':'2026-12-29T08:25:06+08:00','region_supported':True,'region_column':True})
                        else:r.fulfill(json=QUALITY)
                    page.route('**/api/quality-summary',quality_route)
                    page.route('**/api/history',lambda r:r.fulfill(json={'page':r.request.post_data_json.get('page',1),'pages':3,'total':30,'retention_days':30,'records':[{'result':'synced','finished':'2026-12-29T08:25:06+08:00','target':'test.xlsx','extracted':24}]}))
                    page.route('**/api/server-connections',lambda r:r.fulfill(json={'entries':HOSTS,'groups':['生产服务器'],'sftp':True}) if r.request.post_data_json.get('action')=='list' else r.continue_())
                    def unified_route(r):
                        a=r.request.post_data_json.get('action')
                        if a=='list':r.fulfill(json={'jobs':JOBS,'groups':{}})
                        elif a=='sync_queue':r.fulfill(json={'counts':{'waiting':0,'running':0,'success':30,'error':0},'rows':[]})
                        elif a=='sync_details':r.fulfill(json={'page':r.request.post_data_json['page'],'pages':3,'total':30,'rows':[{'state':'success','path':'test.txt','operation':'a','time':1766985900}]})
                        else:r.continue_()
                    page.route('**/api/unified-sync',unified_route)
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    page.evaluate("scale=>document.documentElement.style.setProperty('--system-font-scale',String(scale))",scale)
                    for spec,name in (('#syncStatusModule .statusPager','home-sync'),('#dnsStatusModule .statusPager','home-dns')):
                        pager=page.locator(spec);check(pager,width,height,name);exercise(pager)
                    page.locator('#systemQualityTab').click();page.locator('.qualityRankRow').first.wait_for()
                    pager=page.locator('.qualityAutoPager');check(pager,width,height,'quality');exercise(pager)
                    if width in (320,379):
                        page.locator('.qualityRankRow:not([hidden])').first.locator('button[aria-label^=查看]').click()
                        dialog=page.locator('dialog.qualityDialog[open]')
                        dialog.locator('.qualityDetailTable tbody tr').first.wait_for()
                        detail=dialog.locator('.qualityDetailPager');detail.locator('select').select_option('5')
                        check(detail,width,height,'quality-detail',False)
                        detail.get_by_role('button',name='下一页',exact=True).click()
                        assert detail.get_by_role('spinbutton',name='跳转页码').input_value()=='2'
                        dialog.evaluate('d=>d.close()')
                    for key,target in [('tasksView','#tasks'),('dnsView','#dnsTasks')]:
                        navigate(page,f'[data-view="{key}"]',None,'#'+key)
                        pager=page.locator(target+' + .listPager');check(pager,width,height,key);exercise(pager)
                        if width in (320,379):
                            page.locator(target+' > .task:not([hidden])').first.get_by_role('button',name='历史记录',exact=True).click()
                            history=page.locator('dialog[open] #historyPanel .historyPager')
                            history.locator('#historyCount').wait_for();page.wait_for_function("()=>document.getElementById('historyCount').textContent.includes('30')")
                            check(history,width,height,key+'-history',False)
                            history.locator('#historyNext').click();page.wait_for_function("()=>document.getElementById('historyCount').textContent.includes('第 2')")
                            page.locator('dialog[open]').last.evaluate('d=>d.close()')
                    for key in ('unifiedArchiveView','unifiedOnewayView','unifiedTwowayView'):
                        navigate(page,f'[data-view="{key}"]','#unifiedSidebarNav','#unifiedView')
                        pager=page.locator('#unifiedContent + .listPager');check(pager,width,height,key);exercise(pager)
                        if width==320 and key=='unifiedOnewayView':
                            page.locator('.unifiedCard:not([hidden])').first.get_by_role('button',name='传输队列',exact=True).click()
                            page.locator('dialog[open]').last.get_by_role('button',name='文件级同步明细',exact=True).click()
                            modal=page.locator('dialog[open]').last;footer=modal.locator('.externalEditorFoot')
                            row=footer.locator('.dialogPagerRow');row.wait_for();page.wait_for_function("()=>document.querySelector('dialog[open] .dialogPagerInfo')?.textContent.includes('1 / 3')")
                            check(footer,width,height,'unified-detail',False)
                            row.get_by_role('button',name='下一页',exact=True).click()
                            page.wait_for_function("()=>document.querySelector('dialog[open] .dialogPagerInfo')?.textContent.includes('2 / 3')")
                            modal.evaluate('d=>d.close()')
                    navigate(page,'[data-view="logsView"]',None,'#logsView')
                    pager=page.locator('#logPager .listPager');check(pager,width,height,'logs');exercise(pager)
                    # Actual pager factory, with a counter and current/total page longer than
                    # any normal task list, on the authenticated production page.
                    page.evaluate("""()=>{const host=document.querySelector('#logPager'),state={size:1000,page:8765432};const draw=()=>host.replaceChildren(listPager(9876543210,state,draw));draw()}""")
                    check(pager,width,height,'long-count')
                    navigate(page,'[data-setting="netdisk"]','#settingsNav','#settings')
                    pager=page.locator('#netdiskPager');check(pager,width,height,'netdisk',False)
                    assert page.locator('#netdiskPrev').is_disabled();page.locator('#netdiskNext').click()
                    assert page.locator('#netdiskPageNumber').inner_text()=='2 / 2' and page.locator('#netdiskNext').is_disabled()
                    page.locator('#netdiskPrev').click()
                    geometry(page,width,'netdisk pager')
                    navigate(page,'[data-view="terminalView"]',None,'#terminalView')
                    page.locator('#termHostsTab').click()
                    pager=page.locator('#serverContent>.listPager');check(pager,width,height,'terminal-hosts');exercise(pager)
                    page.locator('#termCommandsTab').click()
                    pager=page.locator('.terminalCommandsPage>.listPager');check(pager,width,height,'terminal-commands');exercise(pager)
                    assert not errors,(width,errors)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();worker.join(timeout=3)
    print('Mobile pagination: six phone widths, all shared page controls, long counts and page transitions passed.')

if __name__=='__main__':main()
