"""Run with IPSYNC_CHROMIUM and Playwright: file labels remain WebDAV for NAS protocols."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
import test_webui
from test_nas_protocols import smb_server,ftp_server,make_config,call
import server_storage as ss
from contextlib import ExitStack

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        root=case.data/'nas';root.mkdir();(root/'sample.txt').write_bytes(b'file')
        with ExitStack() as stack:
            smb_port=stack.enter_context(smb_server(root))
            ftp_port=stack.enter_context(ftp_server(root))
            stack.callback(ss.clear_manual_pool,case.console,close=True)
            for protocol,port in [('smb',smb_port),('ftp',ftp_port)]:
                call(case,'/api/server-connections',{'action':'save','config':make_config(protocol,port)})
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
                menu=page.locator('[data-fm-id="fmConnectionList"]')
                menu.locator('.fmConnectionPick').filter(has_text='NAS SMB').wait_for()
                menu.locator('.fmConnectionPick').filter(has_text='NAS FTP').wait_for()
                menu.locator('.fmConnectionPick').filter(has_text='NAS SMB').click()
                page.locator('.fmFileName').filter(has_text='sample.txt').first.wait_for()
                assert 'WebDAV' in page.locator('[data-fm-id="fmConnectionCurrentName"]').first.text_content()
                page.locator('[data-fm-id="fmNewFile"]').first.click()
                d=page.locator('.decisionDialog[open]');d.get_by_label('文件名称').fill('browser-empty.txt');d.get_by_role('button',name='创建',exact=True).click()
                page.locator('.fmFileName').filter(has_text='browser-empty.txt').first.wait_for()
                assert (root/'browser-empty.txt').read_bytes()==b''
                page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='服务器').first.click()
                assert menu.locator('.fmConnectionPick').filter(has_text='NAS SMB').count()==0
                assert menu.locator('.fmConnectionPick').filter(has_text='NAS FTP').count()==0
                page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='WebDAV').first.click()
                page.locator('[data-fm-id="fmManageConnections"]').first.click()
                page.locator('.webdavProtocolConnections').get_by_text('NAS SMB',exact=True).wait_for()
                page.locator('.webdavProtocolConnections').get_by_text('NAS FTP',exact=True).wait_for()
                page.get_by_role('button',name='＋ 添加连接组',exact=True).first.click()
                chooser=page.locator('.webdavProtocolChooser')
                chooser.get_by_text('SMB',exact=True).click()
                form=page.locator('.serverEditDialog[open]')
                form.locator('[name=protocol]').wait_for()
                assert form.locator('[name=protocol]').input_value()=='smb'
                assert form.locator('[name=port]').input_value()=='445'
                assert form.locator('[name=share]').is_visible()
                for field,value in [('label','NAS UI SMB'),('host','127.0.0.1'),('port',str(smb_port)),('username','fixture'),('password','fixture-password'),('share','DATA')]:
                    form.locator('[name='+field+']').fill(value)
                form.get_by_role('button',name='保存',exact=True).click()
                page.locator('.webdavProtocolConnections').get_by_text('NAS UI SMB',exact=True).wait_for()
                assert not errors,errors
                browser.close()
    finally:case.doCleanups()
    print('Browser: SMB/FTP WebDAV tags and real SMB empty file confirmed',flush=True)
if __name__=='__main__':main()
