"""Real form UI on desktop and mobile, preserve WebDAV switch credentials and TLS."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        current=case.get('/api/config').json()
        current['config']['webdav'].update(url='http://192.0.2.1:5005/path',verify_ssl=False,max_download_gb=0)
        saved=case.post('/api/config',{'config':current['config'],'revision':current['revision'],'credentials':{'webdav':{'username':'fixture','password':'test-secret'}}})
        assert saved.status_code==200,saved.text
        conn=dict(label='NAS FTP',category='webdav',protocol='ftp',host='192.0.2.1',port=21,username='fixture',password='test-secret',root='/',timeout=30,webdav_profile='default')
        r=case.post('/api/server-connections',{'action':'save','config':conn})
        assert r.status_code==200,r.text
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            opts=dict(args=['--no-sandbox','--disable-dev-shm-usage'])
            if os.getenv('IPSYNC_CHROMIUM'):opts['executable_path']=os.environ['IPSYNC_CHROMIUM']
            browser=pw.chromium.launch(**opts)
            def open_form(page):
                page.set_default_timeout(10000);page.route('http://ipsync.test/**',route)
                page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                page.evaluate("view('settings','webdav')")
                panel=page.locator('[data-profile-service="webdav"]')
                panel.locator('[data-webdav-alias]').filter(has_text='NAS FTP').click()
                panel.get_by_role('button',name='编辑连接',exact=True).click()
                form=page.locator('.serverConnectionEditor[open]')
                expect(form.locator('[name=protocol]')).to_have_value('ftp')
                return form
            page=browser.new_page(viewport={'width':1440,'height':900})
            d=open_form(page)
            connection=d.locator('.serverConnectionCard--connection')
            auth=d.locator('.serverConnectionCard--auth')
            scope=d.locator('.serverConnectionCard--scope')
            assert abs(connection.bounding_box()['y']-auth.bounding_box()['y'])<3
            assert scope.bounding_box()['y']>=connection.bounding_box()['y']+connection.bounding_box()['height']
            assert d.locator('.serverConnectionEditorFoot').get_by_role('button',name='检测连接').is_visible()
            page.screenshot(path='/tmp/ipsync-editor-ftp.png')
            mobile=browser.new_page(viewport={'width':430,'height':900},has_touch=True,is_mobile=True)
            m=open_form(mobile)
            assert m.locator('.serverConnectionCard--auth').bounding_box()['y']>m.locator('.serverConnectionCard--connection').bounding_box()['y']
            assert m.locator('.externalEditorBody').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            mobile.close()
            d.locator('[name=protocol]').select_option('webdav')
            w=page.locator('.webdavHttpConnectionEditor[open]')
            expect(w.locator('[name=url]')).to_have_value('http://192.0.2.1:5005/path')
            expect(w.locator('[name=username]')).to_have_value('fixture')
            assert w.locator('.serverConnectionCard').count()==3
            assert w.locator('[name=url]').bounding_box()['width']>w.locator('[name=label]').bounding_box()['width']
            tls=w.get_by_role('switch',name='验证 TLS 证书')
            expect(tls).not_to_be_checked()
            tls.click();expect(tls).to_be_checked()
            page.screenshot(path='/tmp/ipsync-editor-webdav.png')
            w.get_by_role('button',name='保存',exact=True).click()
            expect(w).not_to_be_visible()
            config=case.get('/api/config').json()
            assert config['config']['webdav']['verify_ssl'] is True
            assert config['config']['webdav']['url']=='http://192.0.2.1:5005/path'
            credentials=case.post('/api/credentials',{'revision':config['revision']}).json()['credentials']['webdav']
            assert credentials['username']=='fixture' and credentials['password']=='test-secret'
            browser.close()
    finally:case.doCleanups()
    print('Browser: desktop/mobile FTP editor, grouped WebDAV conversion, TLS and saved credentials passed')
if __name__=='__main__':main()
