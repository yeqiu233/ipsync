"""Actual authenticated mobile console navigation, viewport and dialog smoke."""
from pathlib import Path
import tempfile
import re
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
import yaml

ROOT=Path(__file__).resolve().parents[1]

def geometry(page,width,label):
    result=page.evaluate("""()=>({
      innerWidth:innerWidth,rootWidth:document.documentElement.clientWidth,
      bodyWidth:document.body.getBoundingClientRect().width,
      documentScroll:document.documentElement.scrollWidth,
      workspaceWidth:document.querySelector('.workspace')?.getBoundingClientRect().width
    })""")
    assert abs(result['innerWidth']-width)<=1,(label,result)
    assert result['bodyWidth']<=width+2 and result['documentScroll']<=width+2,(label,result)
    assert result['workspaceWidth']<=width+2,(label,result)

def navigate(page,selector,parent=None,view=None):
    if page.locator('#navOpen').is_visible():page.locator('#navOpen').click()
    page.wait_for_function("()=>document.getElementById('appSidebar').getAttribute('aria-hidden')==='false'")
    target=page.locator(selector)
    # Drawer transition visibility is not the same as a group's expanded state.
    if parent and page.locator(parent).get_attribute('aria-expanded')!='true':page.locator(parent).click()
    target.wait_for(state='visible')
    target.click()
    if view:page.locator(view).wait_for(state='visible')
    page.wait_for_timeout(100)

def dialog(page,width,height,open_button):
    page.locator(open_button).click()
    d=page.locator('dialog[open]').last
    d.wait_for(state='visible')
    page.wait_for_timeout(100)
    box=d.bounding_box()
    assert box and box['x']>=-1 and box['y']>=-1 and box['x']+box['width']<=width+2 and box['y']+box['height']<=height+2,(open_button,box,width,height)
    # No actual configuration changes; dismiss the unsaved test editor.
    d.evaluate('d=>d.close()')
    d.wait_for(state='hidden')

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);config=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        config['tasks']=[];config['dns_tasks']=[]
        cfg=data/'config.yaml';cfg.write_text(yaml.safe_dump(config,allow_unicode=True),encoding='utf-8')
        console=Console(cfg,data)
        (data/'unified-files').mkdir(exist_ok=True)
        (data/'unified-files'/'移动端测试文档.txt').write_text('fixture',encoding='utf-8')
        server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height in ((320,568),(360,740),(379,729),(390,844),(430,932),(844,390)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=2)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();errors=[]
                    page.on('pageerror',lambda exc:errors.append(str(exc)))
                    page.on('console',lambda msg:errors.append(msg.text) if '界面布局失败' in msg.text or '当前页面没有有效布局规则' in msg.text else None)
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'",timeout=30000)
                    page.locator('#overview').wait_for(state='visible')
                    if width in (320,379):page.evaluate("()=>document.documentElement.style.setProperty('--system-font-scale','1.15')")
                    geometry(page,width,'overview')
                    routes=[('[data-view="tasksView"]','', '#tasksView'),('[data-view="dnsView"]','', '#dnsView'),('[data-view="filesView"]','', '#filesView'),
                            ('[data-view="terminalView"]','', '#terminalView'),('[data-view="logsView"]','', '#logsView'),
                            ('[data-view="unifiedArchiveView"]','#unifiedSidebarNav','#unifiedView'),
                            ('[data-setting="netdisk"]','#settingsNav','#settings')]
                    if width in (320,390):
                        routes.extend((f'[data-setting="{key}"]','#settingsNav','#settings') for key in ('webdav','github','cloudflare','monitor','editor','layout','help','advanced'))
                        routes.extend((f'[data-view="{key}"]','#unifiedSidebarNav','#unifiedView') for key in ('unifiedOnewayView','unifiedTwowayView'))
                    for selector,parent,root in routes:
                        navigate(page,selector,parent or None,root)
                        geometry(page,width,selector)
                        if selector=='[data-view="tasksView"]':
                            if not page.locator('#addTask').is_visible():page.locator('#syncTaskManage').click()
                            dialog(page,width,height,'#addTask')
                        elif selector=='[data-view="dnsView"]':
                            if not page.locator('#addDnsTask').is_visible():page.locator('#dnsTaskManage').click()
                            dialog(page,width,height,'#addDnsTask')
                        elif selector=='[data-view="terminalView"]':
                            for tab in ('termHostsTab','termCommandsTab','termSettingsTab','termMainTab'):
                                page.locator('#'+tab).click()
                                page.wait_for_timeout(100)
                                geometry(page,width,tab)
                        elif selector=='[data-view="filesView"]':
                            page.wait_for_function("()=>window.fmState?.connections")
                            host=page.locator('#fmStorageHost')
                            if not host.is_visible():page.locator('#fmStorageToggle').click()
                            host.get_by_role('tab',name=re.compile('本地')).click()
                            host.get_by_text('本地同步文件',exact=True).click()
                            win=page.locator('.fmWindow.fmFocused')
                            win.get_by_text('移动端测试文档.txt',exact=True).wait_for()
                            assert not host.is_visible()
                            win.get_by_label('选择 移动端测试文档.txt',exact=True).check()
                            win.locator('.fmMobileToolsToggle').click()
                            assert win.locator('[data-fm-id=fmDelete]').is_visible()
                            win.locator('[data-fm-id=fmDelete]').click()
                            d=page.locator('dialog[open].fmDeleteDialog')
                            d.wait_for(state='visible')
                            box=d.bounding_box()
                            assert box and box['width']<=width+1 and box['height']<=height+1
                            d.evaluate('d=>d.close()')
                            d.wait_for(state='hidden')
                            geometry(page,width,'connected file manager')
                        elif selector=='[data-setting="netdisk"]':
                            page.locator('#netdiskTool').wait_for(state='visible')
                            dialog(page,width,height,'#netdiskAdd')
                    assert not errors,(width,height,errors)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();worker.join(timeout=3)
    print('Mobile console actual navigation and dialogs passed: 320, 360, 379, 390, 430 portrait + 844 landscape.')

if __name__=='__main__':main()
