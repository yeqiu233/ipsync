"""Real transfer center UI with a local authenticated test fixture."""
import os,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui
import file_workspace as ws

def main():
    case=test_webui.WebTests();case.setUp()
    manager=ws.instance(case.console)
    now=time.time()
    with manager.lock,manager.db() as db:
        for i,name,elapsed,rapid,state in [(1,'normal.txt',74,False,'success'),(2,'instant.txt',.4,True,'success'),(3,'failed.txt',2,True,'error'),(4,'active.txt',None,False,'running')]:
            job=dict(id=f'{i:032x}',scope={'service':'local','profile_id':'unified-files'},kind='copy',path=name,state=state,created=now-90,started=now-5,done=10,total=10,speed=0,message='test',rapid=rapid,elapsed_seconds=elapsed)
            if state!='running':job['ended']=now
            manager.save(job,db)
    def route(r):
        u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
        obj=r.request.post_data_json if r.request.method=='POST' else None
        response=case.post(path,obj) if obj is not None else case.get(path)
        r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.evaluate("()=>fmTransferCenter()")
            dialog=page.locator('dialog.fmTransferCenterDialog[open]')
            def duration(name):return dialog.locator('article.fmShareRow').filter(has=page.get_by_text(name,exact=True)).locator('.fmTransferDuration')
            expect(duration('normal.txt')).to_have_text('用时 1 分 14 秒')
            expect(duration('instant.txt')).to_have_text('秒传')
            expect(duration('failed.txt')).to_have_text('用时 2 秒')
            initial=duration('active.txt').inner_text()
            page.wait_for_function("initial=>[...document.querySelectorAll('.fmShareRow')].find(x=>x.textContent.includes('active.txt'))?.querySelector('.fmTransferDuration').textContent!==initial",arg=initial)
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):dialog.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.desktop.png')
            page.set_viewport_size({'width':390,'height':844})
            expect(duration('instant.txt')).to_have_text('秒传')
            assert dialog.locator('.fmTransferResults').evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):dialog.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.mobile.png')
            browser.close()
    finally:
        case.console.stop.set();case.doCleanups()
    print('Transfer center duration, verified rapid label and live mobile/desktop display passed')
if __name__=='__main__':main()
