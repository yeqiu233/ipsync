"""Exercise the shared settings tab bar, real API and FTP listing."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui
from test_nas_protocols import ftp_server,make_config,call
import server_storage as ss

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        root=case.data/'nas';root.mkdir();(root/'sample.txt').write_text('hello')
        with ftp_server(root) as port:
            ident=call(case,'/api/server-connections',{'action':'save','config':make_config('smb',445)})['id']
            def route(r):
                u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
                response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
                r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
            with sync_playwright() as pw:
                opts=dict(args=['--no-sandbox','--disable-dev-shm-usage'])
                if os.getenv('IPSYNC_CHROMIUM'):opts['executable_path']=os.environ['IPSYNC_CHROMIUM']
                browser=pw.chromium.launch(**opts)
                page=browser.new_page(viewport={'width':1440,'height':900})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                page.locator('[data-view=filesView]').first.click()
                page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='WebDAV').first.click()
                page.locator('[data-fm-id="fmManageConnections"]').first.click()
                panel=page.locator('[data-profile-service="webdav"]')
                panel.locator('[data-webdav-alias]').filter(has_text='NAS SMB').click()
                sel=panel.locator('.webdavProtocolConnections select')
                sel.select_option('ftp')
                form=page.locator('.serverEditDialog[open]')
                assert form.locator('[name=protocol]').input_value()=='ftp'
                assert form.locator('[name=port]').input_value()=='21'
                assert not form.locator('[name=share]').is_visible()
                form.locator('[name=port]').fill(str(port));form.get_by_role('button',name='检测连接',exact=True).click()
                form.get_by_text('连接成功 · 1 项',exact=True).wait_for()
                form.get_by_role('button',name='保存',exact=True).click()
                panel.locator('.webdavProtocolConnections select').wait_for()
                expect(panel.locator('.webdavProtocolConnections select')).to_have_value('ftp')
                assert ss.saved(case.data,ident)['protocol']=='ftp'
                panel.locator('[data-profile-tab="default"]').click()
                panel.locator('.webdavModeField select').select_option('smb')
                form=page.locator('.serverEditDialog[open]')
                assert form.locator('[name=protocol]').input_value()=='smb'
                assert form.locator('[name=port]').input_value()=='445'
                for field,value in [('host','127.0.0.1'),('username','fixture'),('password','fixture-password'),('share','DATA')]:
                    form.locator('[name='+field+']').fill(value)
                form.get_by_role('button',name='保存',exact=True).click()
                panel.locator('.webdavProtocolConnections select').wait_for()
                expect(panel.locator('.webdavProtocolConnections select')).to_have_value('smb')
                assert not panel.locator('[data-profile-tab="default"]').is_visible()
                assert panel.locator('.webdavLegacySettings').count()==0
                assert case.get('/api/config').json()['config']['webdav']['url']
                panel.locator('.webdavProtocolConnections select').select_option('webdav')
                form=page.locator('.serverEditDialog[open]')
                form.locator('[name=url]').fill('http://127.0.0.1:5005')
                form.get_by_role('button',name='保存',exact=True).click()
                panel.locator('[data-profile-tab="default"]:visible').wait_for()
                assert panel.locator('.webdavModeField select').input_value()=='webdav'
                assert not errors,errors
                browser.close()
            ss.clear_manual_pool(case.console,close=True)
    finally:case.doCleanups()
    print('Browser: SMB to real FTP, existing WebDAV to SMB and back passed')
if __name__=='__main__':main()
