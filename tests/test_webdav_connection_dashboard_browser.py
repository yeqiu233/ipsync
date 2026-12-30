"""Check all four WebDAV-group protocol badges and the compact NAS dashboard."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        for protocol,port in [('smb',445),('ftp',21),('ftps',21)]:
            c=dict(label='NAS '+protocol.upper(),category='webdav',protocol=protocol,host='192.0.2.1',port=port,username='fixture',password='test-secret',root='/',timeout=30,share='DATA' if protocol=='smb' else '')
            if protocol=='smb':c['webdav_profile']='default'
            r=case.post('/api/server-connections',{'action':'save','config':c})
            assert r.status_code==200,r.text
        # Another HTTP group to ensure the actual WebDAV badge stays visible.
        cfg=case.get('/api/config').json();draft=cfg['config'];draft.setdefault('profiles',{}).setdefault('webdav',{})['httpfixture']={'label':'HTTP WebDAV','url':'http://192.0.2.2:5005','timeout':30,'verify_ssl':True}
        r=case.post('/api/config',{'config':draft,'revision':cfg['revision'],'credentials':{}})
        assert r.status_code==200,r.text
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            opts=dict(args=['--no-sandbox','--disable-dev-shm-usage'])
            if os.getenv('IPSYNC_CHROMIUM'):opts['executable_path']=os.environ['IPSYNC_CHROMIUM']
            browser=pw.chromium.launch(**opts)
            page=browser.new_page(viewport={'width':1680,'height':900})
            page.set_default_timeout(10000)
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.locator('[data-view=filesView]').first.click()
            page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='WebDAV').first.click()
            menu=page.locator('[data-fm-id="fmConnectionPickerMenu"]')
            for label,protocol in [('NAS SMB','SMB'),('NAS FTP','FTP'),('NAS FTPS','FTPS'),('HTTP WebDAV','WebDAV')]:
                row=menu.locator('.fmConnectionPick').filter(has=page.get_by_text(label,exact=True))
                expect(row.locator('.fmConnectionProtocolBadge')).to_have_text(protocol)
            reset=menu.locator('[data-fm-id="fmConnectionResizeReset"]');grip=menu.locator('[data-fm-id="fmConnectionResizeGrip"]')
            expect(grip).to_be_visible()
            assert grip.bounding_box()['x']-reset.bounding_box()['x']-reset.bounding_box()['width']<=3
            page.locator('[data-fm-id="fmManageConnections"]').first.click()
            panel=page.locator('[data-profile-service="webdav"]')
            panel.locator('[data-webdav-alias]').filter(has_text='NAS SMB').click()
            section=panel.locator('.webdavProtocolConnections')
            expect(section.locator('.webdavConnectionDetail')).to_have_count(3)
            assert section.locator('select option').all_text_contents()==['WebDAV','SMB','FTP','FTPS']
            expect(section.locator('.webdavConnectionName h3')).to_have_text('NAS SMB')
            expect(section.locator('.webdavConnectionAddress')).to_have_text('192.0.2.1:445')
            expect(section.locator('.webdavConnectionStatus')).to_have_text('未检测')
            assert not panel.locator('.webdavLegacySettings').count()
            assert not panel.locator('.configCardGrid').count()
            assert case.get('/api/config').json()['config']['webdav']['url']
            expect(section.get_by_text('共享名称',exact=True)).to_be_visible()
            expect(section.get_by_text('DATA',exact=True)).to_be_visible()
            assert section.bounding_box()['height']<315
            page.screenshot(path='/tmp/ipsync-webdav-dashboard.png')
            panel.locator('[data-webdav-alias]').filter(has=page.get_by_text('NAS FTP',exact=True)).click()
            expect(section.locator('select')).to_have_value('ftp')
            expect(section.get_by_text('共享名称',exact=True)).to_have_count(0)
            panel.locator('[data-webdav-alias]').filter(has=page.get_by_text('NAS FTPS',exact=True)).click()
            expect(section.locator('select')).to_have_value('ftps')
            mobile=browser.new_page(viewport={'width':430,'height':900},is_mobile=True,has_touch=True)
            mobile.set_default_timeout(8000);mobile.route('http://ipsync.test/**',route)
            mobile.goto('http://ipsync.test/',wait_until='domcontentloaded')
            mobile.evaluate("view('settings','webdav')")
            mp=mobile.locator('[data-profile-service="webdav"]')
            mp.locator('[data-webdav-alias]').filter(has_text='NAS SMB').click()
            ms=mp.locator('.webdavProtocolConnections')
            expect(ms.locator('.webdavConnectionName h3')).to_have_text('NAS SMB')
            assert ms.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            assert ms.locator('.webdavConnectionHero').bounding_box()['y']<ms.locator('.webdavConnectionMain').bounding_box()['y']
            add=mp.locator('.profileAdd').bounding_box();assert add['x']+add['width']<=430,add
            mobile.screenshot(path='/tmp/ipsync-webdav-dashboard-mobile.png')
            browser.close()
    finally:case.doCleanups()
    print('Browser: NAS cards, all four picker badges, compact reset and preserved HTTP configuration passed')
if __name__=='__main__':main()
