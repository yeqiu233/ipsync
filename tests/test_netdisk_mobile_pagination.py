"""Real settings entry with 25 accounts; mobile pages match desktop, scroll naturally."""
from pathlib import Path
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import yaml
import webui
import netdisk

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp)
        cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        cfg['tasks']=[];cfg['dns_tasks']=[]
        source=data/'config.yaml';source.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=webui.Console(source,data)
        ids=[]
        for i in range(25):
            provider=('quark','baidu','tianyi')[i%3]
            credential=f'BDUSS=fixture-{i}' if provider=='baidu' else f'__pus=fixture-{i}'
            ids.append(netdisk.manage(console,{'action':'save','config':{'provider':provider,'label':f'{netdisk.PROVIDERS[provider]} {i+1:02d}','credential':credential}})['entry']['id'])
        server=ThreadingHTTPServer(('127.0.0.1',0),webui.make_handler(console,'admin','test-password-long'))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url='http://127.0.0.1:'+str(server.server_port)
        q={'total_bytes':2*1024**4,'used_bytes':512*1024**3,'free_bytes':1536*1024**3,'checked_at':'2026-12-28T11:00:00+00:00'}
        try:
            with patch.object(netdisk.Client,'quota',return_value=q) as quota,patch.object(netdisk.Client,'connection_status',return_value={'ok':True}),sync_playwright() as p:
                for ident in ids:
                    netdisk.manage(console,{'action':'quota','id':ident})
                quota.reset_mock()
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                ctx=browser.new_context(viewport={'width':1920,'height':1080})
                assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(url+'/',wait_until='domcontentloaded')
                if not page.locator('[data-setting="netdisk"]').is_visible():page.locator('#settingsNav').click()
                page.locator('[data-setting="netdisk"]').click()
                cards=page.locator('.netdiskConnectionCard')
                pager=page.locator('#netdiskPager')
                page.wait_for_function("() => document.querySelectorAll('.netdiskConnectionCard').length===12")
                def card_ids():return cards.evaluate_all('a=>a.map(x=>x.dataset.netdiskId)')
                assert card_ids()==ids[:12]
                coords=cards.evaluate_all('a=>a.map(x=>({x:Math.round(x.getBoundingClientRect().x),y:Math.round(x.getBoundingClientRect().y)}))')
                assert len({x['x'] for x in coords})==4 and len({x['y'] for x in coords})==3,coords
                screenshot_dir=os.environ.get('NETDISK_SCREENSHOT_DIR')
                if screenshot_dir:
                    Path(screenshot_dir).mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(Path(screenshot_dir)/'desktop.png'))
                for width,height in [(320,568),(390,845),(430,932),(844,390)]:
                    page.set_viewport_size({'width':width,'height':height})
                    page.locator('#netdiskTool').evaluate("e=>e.scrollIntoView({block:'start'})")
                    page.wait_for_timeout(200)
                    assert cards.count()==12 and card_ids()==ids[:12],(width,card_ids())
                    assert page.locator('#netdiskPageNumber').inner_text()=='1 / 3'
                    assert page.locator('#netdiskPageInfo').inner_text()=='显示 1–12 / 25 个连接'
                    layout=cards.evaluate_all("""a=>a.map(x=>{const r=x.getBoundingClientRect();return {left:r.left,right:r.right,height:r.height,actions:[...x.querySelectorAll('.netdiskCardActions>button,.netdiskCardMore summary')].map(b=>b.getBoundingClientRect().height)}})""")
                    assert all(x['left']>=0 and x['right']<=width+1 and x['height']>100 and all(h>=34 for h in x['actions']) for x in layout),(width,layout)
                    assert min(x['left'] for x in layout)<=12 and max(x['right'] for x in layout)>=width-12,(width,layout)
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                    assert page.locator('#netdiskConnections').evaluate('e=>getComputedStyle(e).minHeight')=='0px'
                    assert cards.first.get_by_text('512 GB',exact=True).count()==1
                    if screenshot_dir:page.screenshot(path=str(Path(screenshot_dir)/f'mobile-{width}-top.png'))
                    # User can reach the last card and the next-page controls via ordinary document/workspace scrolling.
                    cards.last.scroll_into_view_if_needed()
                    assert cards.last.get_by_role('button',name='打开文件').is_visible()
                    pager.scroll_into_view_if_needed()
                    box=pager.bounding_box();assert box['y']>=0 and box['y']+box['height']<=height+1,(width,box)
                    nav=page.locator('#navOpen').bounding_box();nxt=page.locator('#netdiskNext').bounding_box()
                    if nav:
                        assert nxt['x']+nxt['width']<=nav['x']+1 or nxt['y']+nxt['height']<=nav['y']+1,(width,nav,nxt)
                    if screenshot_dir:page.screenshot(path=str(Path(screenshot_dir)/f'mobile-{width}-bottom.png'))
                    page.locator('#netdiskNext').click()
                    assert card_ids()==ids[12:24]
                    assert page.locator('#netdiskPageNumber').inner_text()=='2 / 3'
                    # Page changes return to the top, not to a scrolled-off old position.
                    assert cards.first.bounding_box()['y']<height
                    page.locator('#netdiskNext').click()
                    assert card_ids()==ids[24:]
                    assert page.locator('#netdiskNext').is_disabled()
                    page.locator('#netdiskPrev').click()
                    page.locator('#netdiskPrev').click()
                    assert card_ids()==ids[:12]
                    assert not errors,errors
                quota.assert_not_called()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close()

if __name__=='__main__':main()
