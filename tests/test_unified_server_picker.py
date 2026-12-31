"""Unified server picker must browse Linux roots containing links/special files."""
import contextlib
import errno
import os
from pathlib import Path
import socket
import threading
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
import test_webui
import server_storage as servers
import unified_sync as unified


@contextlib.contextmanager
def sftp_fixture(root,blocked=None,exec_handler=None):
    paramiko = pytest.importorskip('paramiko')
    key = paramiko.RSAKey.generate(2048)
    class Login(paramiko.ServerInterface):
        def check_auth_password(self, user, password):
            return paramiko.AUTH_SUCCESSFUL if (user,password)==('fixture','fixture-password') else paramiko.AUTH_FAILED
        def check_channel_request(self, kind, chanid):
            return paramiko.OPEN_SUCCEEDED if kind=='session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
        def check_channel_exec_request(self,channel,command):
            return exec_handler(channel,command) if exec_handler else False
    class Files(paramiko.SFTPServerInterface):
        def canonicalize(self, path):
            return str(Path(path).resolve())
        def lstat(self, path):
            try:
                return paramiko.SFTPAttributes.from_stat(os.lstat(path))
            except OSError as exc:
                return paramiko.SFTPServer.convert_errno(exc.errno)
        def list_folder(self, path):
            try:
                if blocked and Path(path).resolve()==blocked[0]:
                    blocked[1].set();blocked[2].wait(20)
                if not Path(path).resolve().is_relative_to(root):
                    return paramiko.SFTPServer.convert_errno(errno.EACCES)
                return [paramiko.SFTPAttributes.from_stat(p.lstat(),filename=p.name) for p in Path(path).iterdir()]
            except OSError as exc:
                return paramiko.SFTPServer.convert_errno(exc.errno)
    listener=socket.socket()
    listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(.2)
    stop=threading.Event();sessions=[]
    def serve():
        while not stop.is_set():
            try:sock,_=listener.accept()
            except socket.timeout:continue
            except OSError:break
            transport=paramiko.Transport(sock);sessions.append(transport)
            transport.add_server_key(key)
            transport.set_subsystem_handler('sftp',paramiko.SFTPServer,Files)
            try:transport.start_server(server=Login())
            except Exception:transport.close()
    thread=threading.Thread(target=serve,daemon=True);thread.start()
    try:yield listener.getsockname()[1],servers.host_fingerprint(key)
    finally:
        stop.set();listener.close();thread.join(3)
        for session in sessions:session.close()


@contextlib.contextmanager
def fixture():
    case=test_webui.WebTests();case.setUp()
    try:
        root=(case.data/'server-root').resolve();root.mkdir()
        (root/'folder').mkdir();(root/'folder'/'nested.txt').write_text('nested')
        (root/'config.txt').write_text('ordinary')
        (root/'bin').symlink_to(root/'folder',target_is_directory=True)
        (root/'dangling').symlink_to(root/'missing')
        if hasattr(os,'mkfifo'):os.mkfifo(root/'pipe')
        with sftp_fixture(root) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
            cfg=dict(label='Linux · SFTP',protocol='sftp',category='server',host='127.0.0.1',port=port,
                     username='fixture',password='fixture-password',root=str(root),timeout=5)
            result=case.post('/api/server-connections',{'action':'save','config':cfg,'trust_fingerprint':fingerprint})
            assert result.status_code==200,result.text
            yield case,{'service':'server','profile_id':result.json()['id']}
    finally:case.doCleanups()


def test_real_sftp_browse_keeps_strict_sync_validation():
    with fixture() as (case,ep):
        def browse(path):
            return case.post('/api/unified-sync',{'action':'browse','endpoint':{**ep,'path':path}})
        root=browse('')
        assert root.status_code==200,root.text
        assert {r['name'] for r in root.json()['entries']}=={'config.txt','folder'}
        assert root.json()['path']==''
        nested=browse('/folder/')
        assert nested.status_code==200,nested.text
        assert nested.json()['path']=='folder'
        assert [r['path'] for r in nested.json()['entries']]==['folder/nested.txt']
        assert browse('bin').status_code!=200
        assert browse('../').status_code!=200
        with case.console.unified.open(case.console.unified.endpoint({**ep,'path':''})) as storage:
            with pytest.raises(unified.core.SyncError,match='特殊文件'):
                unified.children(storage,'')


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM to run the browser regression')
def test_browser_unified_server_picker():
    from playwright.sync_api import sync_playwright,expect
    with fixture() as (case,ep),sync_playwright() as pw:
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(10000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
        page.wait_for_function("()=>typeof cfg!=='undefined'&&!!cfg")
        page.locator('#unifiedSidebarNav').click()
        page.locator('[data-view="unifiedOnewayView"]').click()
        page.locator('#unifiedTaskManage').click()
        page.locator('#unifiedAdd').click()
        source=page.locator('dialog.modernUnifiedDialog[open] .unifiedEndpointForm').first
        source.locator('select').nth(0).select_option('server')
        source.locator('select').nth(1).select_option(ep['profile_id'])
        source.get_by_role('button',name='浏览',exact=True).click()
        picker=page.locator('dialog.sharedFilePicker[open]')
        expect(picker.get_by_text('config.txt',exact=True)).to_be_visible()
        expect(picker.get_by_text('bin',exact=True)).to_have_count(0)
        picker.get_by_text('folder',exact=True).dblclick()
        expect(picker.get_by_text('nested.txt',exact=True)).to_be_visible()
        address=picker.get_by_role('textbox',name='目录路径')
        address.fill('/bin');address.press('Enter')
        expect(picker.get_by_role('status')).to_contain_text('读取失败')
        picker.get_by_role('button',name='刷新',exact=True).click()
        expect(picker.get_by_role('status')).not_to_contain_text('读取失败')
        expect(picker.get_by_text('nested.txt',exact=True)).to_be_visible()
        picker.get_by_role('checkbox',name='选择 nested.txt').check()
        picker.get_by_role('button',name='确认选择',exact=True).click()
        expect(source.locator('.unifiedPathRow input')).to_have_value('folder/nested.txt')
        assert not errors,errors
        browser.close()
