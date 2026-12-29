"""Populated mobile regression: actual console, layout preferences and data renderers.

Synthetic values emulate the reported screenshots; no external service or real data is used.
"""
from pathlib import Path
import os
import tempfile
import threading
import re
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
from test_mobile_console_browser import navigate, geometry
import yaml

ROOT=Path(__file__).resolve().parents[1]
STATUS={
    'running':False,'last_cycle':'2026-12-29T08:25:06+08:00',
    'tasks':{name:{'state':'synced','sync_type':kind,'monitor':{'interval':10800},'next_run':'2026-12-29T11:25:06+08:00','finished':'2026-12-29T08:25:06+08:00','extracted':1426,'deduplicated':342,'new_ips':15,'total_ips':1084}
             for name,kind in [('联通优选IP文本合并','github_text'),('优质IP保留联通表格','local_table')]},
    'dns_tasks':{'联通'+name+'优选':{'state':'synced','poll_interval':10800,'next_run':'2026-12-29T11:25:06+08:00','finished':'2026-12-29T08:25:06+08:00','selected_count':25,'old_count':25,'added':2,'removed':2,'total':25}
                 for name in ['随机','日本','新加坡','美国','德国','中国香港']}
}
COUNTRIES=[{'name':name,'count':count} for name,count in [('美国',346),('德国',226),('N/A',110),('中国香港',85),('荷兰',62),('英国',42),('芬兰',39),('瑞典',31),('一个很长的国家或地区名称用于换行验证',22),('新加坡',12),('日本',8),('加拿大',5)]]
QUALITY={'sources':[{'id':'sample','name':'优质IP保留联通表格','target':'sample.xlsx','kind':'local'}],'last_source':'sample','snapshots':{'sample':{'total':1084,'country_count':len(COUNTRIES),'days':None,'countries':COUNTRIES}}}
FILES=['百度灰灰','百度网盘','飞牛NAS老家','飞牛NAS郑州','夸克网盘','夸克网盘副','天翼家庭','天翼云盘','天翼云盘副']

def check_rows(page,selector,label,minimum=1):
    # Check actual row contents, not just the page width. This catches the
    # desktop fit-height override that caused adjacent name/date rows to overlap.
    result=page.locator(selector).evaluate_all("""rows=>{
      const rect=e=>e.getBoundingClientRect(),errors=[];
      const visible=rows.filter(n=>!n.hidden&&n.getClientRects().length);
      for(const [i,row] of visible.entries()){
        const r=rect(row);
        if(r.height<1)errors.push(['empty',i,r.height]);
        if(i&&r.top<rect(visible[i-1]).bottom-1&&r.left<rect(visible[i-1]).right-1)errors.push(['rows overlap',i,r.top,rect(visible[i-1]).bottom]);
        for(const ch of row.children){
          if(ch.hidden||!ch.getClientRects().length)continue;
          const c=rect(ch);
          if(c.top<r.top-1||c.bottom>r.bottom+1||c.left<r.left-1||c.right>r.right+1)
            errors.push(['child escapes row',i,ch.className||ch.tagName,[c.top,c.bottom,c.left,c.right],[r.top,r.bottom,r.left,r.right]]);
        }
        for(const el of row.querySelectorAll('.fmFileName>span:last-child,.stateName strong,.stateName p,.qualityRankName')){
          if(el.scrollHeight>el.clientHeight+2)errors.push(['text clipped',i,el.textContent,el.scrollHeight,el.clientHeight]);
        }
        const badge=row.querySelector('.qualityRankNumber'),detail=row.querySelector('.qualityRankDetail');
        if(badge&&detail&&rect(badge).right>rect(detail).left+1)errors.push(['badge overlaps name',i,rect(badge).right,rect(detail).left]);
      }
      return {count:visible.length,heights:visible.map(n=>Math.round(rect(n).height)),errors};
    }""")
    assert result['count']>=minimum and not result['errors'],(label,result)
    print(label,result)

def screenshot(page,name,width):
    if width!=390:return
    folder=Path(os.environ.get('MOBILE_VISUAL_DIR','/tmp/ipsync-mobile-visuals'))
    folder.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=str(folder/(name+'.png')),animations='disabled')

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);config=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        config['tasks']=[];config['dns_tasks']=[]
        cfg=data/'config.yaml';cfg.write_text(yaml.safe_dump(config,allow_unicode=True),encoding='utf-8')
        console=Console(cfg,data)
        storage=data/'unified-files';storage.mkdir(exist_ok=True)
        for name in FILES:(storage/name).mkdir()
        (storage/'特别长的测试文件名用于验证手机端连续文字和文件时间不会盖住下方文件名称.txt').write_text('fixture')
        server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height,scale in ((390,844,1.15),(320,568,1.2),(360,740,1),(379,729,1.1),(430,750,1.3),(844,390,1)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=2)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page()
                    page.route('**/api/status',lambda r:r.fulfill(json=STATUS))
                    page.route('**/api/quality-summary',lambda r:r.fulfill(json=QUALITY))
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    page.evaluate("scale=>document.documentElement.style.setProperty('--system-font-scale',String(scale))",scale)
                    page.locator('#statusList .stateRow').first.wait_for()
                    page.locator('#dnsStatusList .stateRow').first.wait_for()
                    page.wait_for_timeout(150)
                    geometry(page,width,'populated overview')
                    check_rows(page,'#statusList .stateRow',f'{width} sync',2)
                    check_rows(page,'#dnsStatusList .stateRow',f'{width} DNS',5)
                    assert page.evaluate('()=>document.scrollingElement.scrollHeight>document.scrollingElement.clientHeight+100'),width
                    screenshot(page,'01-overview',width)
                    page.locator('#dnsStatusModule .statusPager').scroll_into_view_if_needed()
                    assert page.evaluate('()=>document.scrollingElement.scrollTop>0')
                    screenshot(page,'02-overview-bottom',width)
                    fold=page.locator('button[aria-controls="dnsStatusGroup"]')
                    fold.click()
                    page.locator('#dnsStatusGroup').wait_for(state='hidden',timeout=3000)
                    fold.click()
                    page.locator('#systemQualityTab').scroll_into_view_if_needed()
                    page.locator('#systemQualityTab').click()
                    page.locator('.qualityRankRow').first.wait_for()
                    page.wait_for_timeout(200)
                    geometry(page,width,'quality rank')
                    check_rows(page,'.qualityRankRow',f'{width} quality',5)
                    assert page.locator('.qualityMetric.leader').evaluate("e=>getComputedStyle(e).backgroundColor!=='rgba(0, 0, 0, 0)'")
                    screenshot(page,'03-quality',width)
                    page.locator('.qualityAutoPager').scroll_into_view_if_needed()
                    screenshot(page,'04-quality-bottom',width)
                    navigate(page,'[data-view="filesView"]',None,'#filesView')
                    page.wait_for_function("()=>window.fmState?.connections")
                    host=page.locator('#fmStorageHost')
                    if not host.is_visible():page.locator('#fmStorageToggle').click()
                    host.get_by_role('tab',name=re.compile('本地')).click()
                    host.get_by_text('本地同步文件',exact=True).click()
                    win=page.locator('.fmWindow.fmFocused')
                    win.get_by_text(FILES[0],exact=True).wait_for()
                    page.wait_for_timeout(150)
                    # Explicitly exercise a stored desktop-style fixed row option
                    # in the mobile profile; it must not clip two-line rows.
                    page.evaluate("()=>spacingRefresh({'spacing.mobile.filesView.tableRowMode':0,'spacing.mobile.filesView.tableRowFixedHeight':36})")
                    page.wait_for_timeout(100)
                    geometry(page,width,'file manager populated')
                    check_rows(page,'.fmWindow.fmFocused .fmTable tbody tr',f'{width} files',10)
                    screenshot(page,'05-files',width)
                    help_positions=page.locator('#filesView .fmPageHead').evaluate("""e=>[...e.querySelectorAll('.ipHelpAfterAction')].filter(q=>q.getClientRects().length).map(q=>{const a=q.previousElementSibling.getBoundingClientRect(),b=q.getBoundingClientRect();return {name:q.dataset.ipHelpName,delta:Math.abs((a.top+a.bottom)/2-(b.top+b.bottom)/2)}})""")
                    assert all(x['delta']<3 for x in help_positions),(width,help_positions)
                    win.locator('.fmTable tbody tr').last.scroll_into_view_if_needed()
                    screenshot(page,'06-files-bottom',width)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();worker.join(timeout=3)
    print('Populated mobile content containment, natural scrolling, fold and rank badges passed.')

if __name__=='__main__':main()
