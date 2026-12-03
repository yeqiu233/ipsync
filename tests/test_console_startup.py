"""Full authenticated browser startup, with real scripts and an isolated backend."""
from pathlib import Path
import tempfile
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
import yaml

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp)
        config=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        config['tasks']=[];config['dns_tasks']=[]
        cfg=data/'config.yaml';cfg.write_text(yaml.safe_dump(config,allow_unicode=True),encoding='utf-8')
        console=Console(cfg,data)
        server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--host-resolver-rules=MAP ipsync.test 127.0.0.1','--no-proxy-server'])
                # Even without JavaScript, the first paint must be compact.
                fallback=browser.new_context(viewport={'width':2048,'height':1152},java_script_enabled=False)
                assert fallback.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                first=fallback.new_page();first.goto(url+'/')
                assert first.locator('main').evaluate("n=>getComputedStyle(n).paddingLeft")=='4px'
                assert first.locator('main').evaluate("n=>getComputedStyle(n).paddingBottom")=='3px'
                assert first.locator('#systemOverviewRefresh').evaluate("n=>getComputedStyle(n).height")=='28px'
                fallback.close()
                for lan,stalled in ((False,False),(False,True),(True,False),(True,True)):
                    origin=url.replace('127.0.0.1','ipsync.test') if lan else url
                    context=browser.new_context(viewport={'width':1320,'height':880})
                    login=context.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'})
                    assert login.ok,login.status
                    if lan:
                        cookies=context.cookies(url)
                        context.add_cookies([{'name':c['name'],'value':c['value'],'url':origin,'httpOnly':c['httpOnly'],'secure':False,'sameSite':c['sameSite']} for c in cookies])
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda exc:errors.append(str(exc)))
                    page.on('console',lambda msg:errors.append(msg.text) if msg.type=='error' and msg.text.startswith('IP Sync:') else None)
                    if stalled:
                        page.route('**/api/ui-preferences',lambda route:route.abort('timedout'))
                    page.goto(origin+'/',wait_until='domcontentloaded')
                    assert page.evaluate('isSecureContext') is (not lan)
                    page.wait_for_function("document.getElementById('customSpacingRules')?.textContent===spacingCSS({},'desktop','overview')")
                    assert page.locator('main').evaluate("n=>getComputedStyle(n).paddingLeft")=='4px'
                    assert page.locator('main').evaluate("n=>getComputedStyle(n).paddingBottom")=='3px'
                    assert page.locator('#systemOverviewRefresh').evaluate("n=>getComputedStyle(n).height")=='28px'
                    page.locator('[data-view="tasksView"]').click(timeout=10000)
                    page.wait_for_function("!document.getElementById('tasksView').hidden")
                    page.wait_for_function("document.getElementById('customSpacingRules').textContent===spacingCSS({},'desktop','tasksView')")
                    assert page.locator('#tasks').evaluate("n=>taskPageFit(n,null,window)")==8
                    page.wait_for_function("document.getElementById('autoSaveStatus').dataset.state==='saved'",timeout=30000)
                    page.wait_for_function("document.getElementById('sideStatus').textContent!=='正在连接'",timeout=30000)
                    page.locator('[data-view="dnsView"]').click(timeout=10000)
                    page.wait_for_function("!document.getElementById('dnsView').hidden")
                    page.wait_for_function("document.getElementById('customSpacingRules').textContent===spacingCSS({},'desktop','dnsView')")
                    assert page.locator('#dnsTasks').evaluate("n=>taskPageFit(n,null,window)")==8
                    assert not errors,errors
                    context.close()
                browser.close()
        finally:
            server.shutdown();server.server_close();thread.join()
    print('Full console boot, navigation, optional preference failure and backend load passed')

if __name__=='__main__':main()
