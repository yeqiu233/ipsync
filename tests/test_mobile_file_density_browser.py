"""Full authenticated file manager and actual shared terminal file controller."""
from pathlib import Path
import os
import re
import tempfile
import threading
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright
from webui import Console,make_handler
from test_mobile_console_browser import navigate,geometry
from test_mobile_content_browser import check_rows
import yaml

ROOT=Path(__file__).resolve().parents[1]
FILES=[f'目录 {i:02d}' for i in range(30)]
LONG='一个很长的无空格文件名称用于检验移动端完整换行及后续文件不重叠' * 2+'.txt'
SHOTS=Path(os.environ.get('MOBILE_FILE_DENSITY_SHOTS',str(Path(tempfile.gettempdir())/'ipsync-mobile-file-density')))

def screenshot(page,name,width):
    if width==390:
        SHOTS.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(SHOTS/(name+'.png')),animations='disabled')

def check_panel(page,win,width,terminal=False):
    label='terminal' if terminal else 'file-manager'
    geo=win.locator('.fmTable tbody tr').evaluate_all("""rows=>{
      const boxes=rows.map(e=>e.getBoundingClientRect()),short=boxes.slice(0,-1).map(b=>Math.round(b.height));
      return {short,tableWidth:rows[0]?.closest('table').getBoundingClientRect().width,last:boxes.at(-1)?.height};
    }""")
    assert len(geo['short'])>=9 and min(geo['short'])>=44 and max(geo['short'])<=54,(width,label,geo)
    check_rows(page,('#terminalView .termFileWorkspace' if terminal else '#filesView .fmWindow.fmFocused')+' .fmTable tbody tr',f'{width} {label}',10)
    assert win.locator('.fmTable thead tr').bounding_box()['height']<=40
    nav=win.locator('.fmMobileNavToggle')
    assert nav.get_attribute('aria-expanded')=='false'
    assert not win.locator('.fmPathBar').is_visible()
    assert win.locator('.fmToolbar').is_visible()
    folded=win.locator('.fmViewArea').bounding_box()['height']
    screenshot(page,label+'-folded',width)
    nav.click()
    assert nav.get_attribute('aria-expanded')=='true'
    assert win.locator('.fmPathBar').is_visible()
    assert win.locator('[data-fm-id="fmSearch"]').is_visible()
    screenshot(page,label+'-expanded',width)
    nav.click()
    assert not win.locator('.fmPathBar').is_visible()
    assert win.locator('.fmViewArea').bounding_box()['height']>=folded-2
    more=win.locator('.fmMobileToolsToggle')
    more.click();assert win.locator('[data-fm-id="fmDelete"]').is_visible()
    more.click();assert not win.locator('[data-fm-id="fmDelete"]').is_visible()
    first=win.locator('.fmTable tbody tr').first
    first.locator('input').check()
    assert first.locator('input').is_checked()
    first.locator('input').uncheck()
    pager=win.locator('.fmFooter>.listPager')
    assert pager.is_visible()
    assert pager.evaluate('e=>e.scrollWidth<=e.clientWidth+2'),(width,label)
    pager.locator('select').select_option('20')
    pager.get_by_role('button',name='›').click()
    assert win.locator('.fmTable tbody tr').count()==11
    long=win.get_by_text(LONG,exact=True)
    long.scroll_into_view_if_needed()
    assert long.evaluate('e=>e.scrollHeight<=e.clientHeight+2'),width
    screenshot(page,label+'-long-name',width)

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'));cfg['tasks']=[];cfg['dns_tasks']=[]
        source=data/'config.yaml';source.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=Console(source,data);storage=data/'unified-files';storage.mkdir(exist_ok=True)
        for name in FILES:(storage/name).mkdir()
        (storage/LONG).write_text('fixture')
        server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height in ((320,740),(360,780),(390,844),(430,932),(844,390)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    navigate(page,'[data-view="filesView"]',None,'#filesView')
                    page.wait_for_function("()=>window.fmState?.connections")
                    host=page.locator('#fmStorageHost')
                    if not host.is_visible():page.locator('#fmStorageToggle').click()
                    host.get_by_role('tab',name=re.compile('本地')).click()
                    host.get_by_text('本地同步文件',exact=True).click()
                    win=page.locator('.fmWindow.fmFocused')
                    win.get_by_text(FILES[0],exact=True).wait_for()
                    page.evaluate("()=>spacingRefresh({'spacing.mobile.filesView.tableRowMode':0,'spacing.mobile.filesView.tableRowFixedHeight':36,'spacing.mobile.filesView.rowMinHeight':84})")
                    win.locator('.fmFooter>.listPager select').select_option('20')
                    geometry(page,width,'dense files')
                    check_panel(page,win,width)
                    title=win.locator('.fmTitleBar')
                    assert title.bounding_box()['height']<=36,width
                    assert page.locator('#fmDock').bounding_box()['height']<=40,width
                    # Default floating navigation may overlap the reserved dock
                    # corner but must not obscure the dock count or pager input.
                    menu=page.locator('#navOpen');count=page.locator('#fmDockCount');jump=win.locator('.fmFooter>.listPager input')
                    def intersects(a,b):
                        x,y=max(a['x'],b['x']),max(a['y'],b['y'])
                        return min(a['x']+a['width'],b['x']+b['width'])-x>1 and min(a['y']+a['height'],b['y']+b['height'])-y>1
                    assert not intersects(menu.bounding_box(),count.bounding_box()),(width,menu.bounding_box(),count.bounding_box())
                    assert not intersects(menu.bounding_box(),jump.bounding_box()),(width,menu.bounding_box(),jump.bounding_box())

                    # Use the actual terminal-file template and controller, with
                    # fake list responses rather than creating a real SSH session.
                    navigate(page,'[data-view="terminalView"]',None,'#terminalView')
                    entries=[{'name':name,'path':name,'directory':True,'size':None,'modified':'2026-12-28T12:00:00+08:00'} for name in FILES]
                    entries.append({'name':LONG,'path':LONG,'directory':False,'size':100,'modified':'2026-12-28T12:00:00+08:00'})
                    fake={'id':'test-ssh','label':'测试服务器','root':'/home/fixture','protocol':'sftp'}
                    def route(r):
                        data=r.request.post_data_json
                        if data.get('action')=='connections':r.fulfill(json={'server':[fake],'webdav':[],'github':[],'local':[],'netdisk':[]})
                        elif data.get('action')=='list' and data.get('service')=='server':r.fulfill(json={'path':data.get('path',''),'entries':entries,'max_bytes':None})
                        else:r.continue_()
                    page.route('**/api/storage/files',route)
                    page.evaluate("""async host=>{
                      const files=document.getElementById('fmWindowTemplate').content.firstElementChild.cloneNode(true);
                      files.classList.add('termFileWorkspace');
                      for(const e of files.querySelectorAll('[id]')){e.dataset.fmId=e.id;e.id='fixture-'+e.id;}
                      files.querySelector('.fmStoragePanel').hidden=true;
                      const pane=document.getElementById('termFiles');pane.append(files);
                      document.getElementById('termSplit').classList.remove('termFilesHidden');
                      pane.hidden=false;files.hidden=false;
                      const controller=createFileController(files,()=>{},{rmrfProfile:host.id,absolute:p=>host.root+'/'+p,cd:()=>{}});
                      await controller.selectServer(host);
                    }""",fake)
                    term=page.locator('#termFiles .termFileWorkspace')
                    term.get_by_text(FILES[0],exact=True).wait_for()
                    term.locator('.fmFooter>.listPager select').select_option('20')
                    geometry(page,width,'dense terminal files')
                    check_panel(page,term,width,terminal=True)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();thread.join(timeout=3)
    print('Mobile file manager and terminal 320/360/390/430/844 compact content and controls passed')

if __name__=='__main__':main()
