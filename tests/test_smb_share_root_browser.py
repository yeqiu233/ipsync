"""Use the real connection editor and SMB2 fixture to browse the NAS root."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui
from test_smb_share_root import server
import server_storage as ss

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        root=case.data/'nas';root.mkdir()
        with server(root) as port:
            try:
                (root/'DATA'/'test.txt').write_text('hello')
                def route(r):
                    u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
                    response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
                    r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
                with sync_playwright() as pw:
                    opts=dict(args=['--no-sandbox','--disable-dev-shm-usage'])
                    if os.getenv('IPSYNC_CHROMIUM'):opts['executable_path']=os.environ['IPSYNC_CHROMIUM']
                    browser=pw.chromium.launch(**opts)
                    page=browser.new_page(viewport={'width':1440,'height':900})
                    page.set_default_timeout(12000)
                    page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                    page.locator('[data-view=filesView]').first.click()
                    type_tab=page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='WebDAV').first
                    type_tab.click()
                    page.locator('[data-fm-id="fmManageConnections"]').first.click()
                    page.get_by_role('button',name='＋ 添加连接组',exact=True).first.click()
                    page.locator('.webdavProtocolChooser').get_by_text('SMB',exact=True).click()
                    form=page.locator('.serverEditDialog[open]')
                    for k,v in [('label','NAS 根层'),('host','127.0.0.1'),('port',str(port)),('username','fixture'),('password','fixture-password')]:
                        form.locator('[name='+k+']').fill(v)
                    expect(form.locator('[name=share]')).to_have_value('')
                    form.locator('[name=root]').fill('/bad')
                    form.get_by_role('button',name='检测连接',exact=True).click()
                    expect(form.get_by_text('请完善连接配置',exact=True)).to_be_visible()
                    expect(form.locator('[name=root]')).to_be_focused()
                    form.locator('[name=root]').fill('/')
                    form.get_by_role('button',name='检测连接',exact=True).click()
                    expect(form.get_by_text('连接成功 · 2 个可访问共享',exact=True)).to_be_visible()
                    form.get_by_role('button',name='保存',exact=True).click()
                    page.locator('[data-webdav-alias]').filter(has_text='NAS 根层').wait_for()
                    page.locator('[data-view=filesView]').first.click()
                    type_tab.click()
                    page.locator('[data-fm-id="fmConnectionList"] .fmConnectionPick').filter(has_text='NAS 根层').click()
                    data=page.locator('.fmFileName').filter(has_text='DATA').first
                    expect(data).to_be_visible()
                    expect(page.locator('.fmFileName').filter(has_text='MEDIA').first).to_be_visible()
                    expect(page.locator('.fmFileName').filter(has_text='SECRET$')).to_have_count(0)
                    expect(page.locator('[data-fm-id="fmNewFile"]').first).to_be_disabled()
                    data.click()
                    expect(page.locator('.fmFileName').filter(has_text='test.txt').first).to_be_visible()
                    expect(page.locator('[data-fm-id="fmNewFile"]').first).to_be_enabled()
                    browser.close()
            finally:ss.clear_manual_pool(case.console,close=True)
    finally:case.doCleanups()
    print('Browser: blank SMB share, readable share list and protected NAS root passed')
if __name__=='__main__':main()
