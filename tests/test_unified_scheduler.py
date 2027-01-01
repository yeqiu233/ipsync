"""Real scheduler/StorageLocks regression and cancellation of task-owned I/O."""
import contextlib
import os
import shlex
import subprocess
import tarfile
from pathlib import Path
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlsplit
import zipfile

import pytest
import requests
import test_webui
from test_unified_server_picker import sftp_fixture
import server_storage as servers
from unified_cancel import RunControl


def wait_for(fn,timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if fn():return
        time.sleep(.03)
    assert fn(),'condition timed out'


@contextlib.contextmanager
def console():
    case=test_webui.WebTests();case.setUp()
    worker=threading.Thread(target=case.console.unified.loop,daemon=True)
    worker.start()
    try:yield case,worker
    finally:
        case.console.stop.set();case.console.unified.wake.set()
        worker.join(8)
        case.doCleanups()
        assert not worker.is_alive()


def call(case,action,**kw):
    r=case.post('/api/unified-sync',dict(action=action,**kw))
    assert r.status_code==200,r.text
    return r.json()


def archive(case,a,b,name='fixture',**opts):
    return call(case,'save',job=dict(name=name,mode='archive',a=a,b=b,directory=True,
             enabled=False,interval=30,archive_mode='merge',
             archive_options={'policy':'overwrite','retries':0,**opts}))['job']['id']


def local(profile,path):
    return {'service':'local','profile_id':profile,'path':path}


def job(case,ident):
    return case.console.unified.jobs[ident]


def test_scheduler_runs_empty_archive_and_releases_actual_writer_gate():
    with console() as (case,worker):
        src=case.data/'local-tables';src.mkdir(exist_ok=True);(src/'empty').mkdir()
        dest=case.data/'unified-files';dest.mkdir(exist_ok=True)
        ident=archive(case,local('local-tables','empty'),local('unified-files','backup.zip'))
        call(case,'run',id=ident)
        wait_for(lambda:job(case,ident)['state'] in ('success','error'))
        assert worker.is_alive()
        assert job(case,ident)['state']=='success',job(case,ident)['message']
        with zipfile.ZipFile(dest/'backup.zip') as z:
            assert z.namelist()==['empty/']
        wait_for(lambda:case.console.file_write_lock.exclusive is None)
        # Hold a different storage operation while the scheduler acquires its gate.
        with case.console.file_write_lock.scoped(['local']):
            call(case,'run',id=ident)
            wait_for(lambda:job(case,ident)['state']=='running')
            assert '等待存储' in job(case,ident)['message']
            call(case,'toggle',id=ident,enabled=False)
            wait_for(lambda:job(case,ident)['state']=='waiting')
            assert ident not in case.console.unified.busy
            assert not job(case,ident)['enabled']
        call(case,'run',id=ident)
        wait_for(lambda:job(case,ident)['state'] in ('success','error'))
        assert job(case,ident)['state']=='success'


def test_stop_interrupts_actual_sftp_read_and_scheduler_stays_alive():
    with console() as (case,worker):
        root=(case.data/'server').resolve();root.mkdir();(root/'folder').mkdir();(root/'folder'/'a.txt').write_text('a')
        entered=threading.Event();release=threading.Event()
        try:
            def stalled_tar(channel,command):
                if not command.startswith((b'tar ',b'LC_ALL=C tar ')):return False
                entered.set()
                def finish():
                    release.wait(10)
                    channel.close()
                threading.Thread(target=finish,daemon=True).start()
                return True
            with sftp_fixture(root,exec_handler=stalled_tar) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
                cfg=dict(label='SFTP',protocol='sftp',category='server',host='127.0.0.1',port=port,username='fixture',password='fixture-password',root=str(root),timeout=20)
                r=case.post('/api/server-connections',{'action':'save','config':cfg,'trust_fingerprint':fingerprint})
                assert r.status_code==200,r.text
                a=dict(service='server',profile_id=r.json()['id'],path='folder')
                ident=archive(case,a,local('unified-files','backup.tar.gz'),fast_check=True)
                call(case,'run',id=ident)
                assert entered.wait(8),job(case,ident)
                call(case,'toggle',id=ident,enabled=False)
                wait_for(lambda:job(case,ident)['state']=='waiting',3)
                assert '已停止' in job(case,ident)['message']
                assert worker.is_alive() and not job(case,ident)['enabled']
                assert not (case.data/'unified-files'/'backup.tar.gz').exists()
                assert (root/'folder'/'a.txt').read_text()=='a'
                release.set()
        finally:release.set()


def test_archive_direct_ssh_tar_ignores_legacy_prechecks_and_sentinels():
    import archive_backup as backup
    with console() as (case,worker):
        root=(case.data/'server').resolve();root.mkdir();folder=root/'folder';folder.mkdir()
        (folder/'a.txt').write_text('a');(folder/'empty').mkdir()
        (folder/'.ipsync-archive-guard-old').write_text('legacy marker')
        commands=[]
        def native_tar(channel,command):
            args=shlex.split(command.decode())
            if args[:1]==['LC_ALL=C']:args=args[1:]
            # Only the fixture's exact read-only tar command may execute.
            if args[:3]!=['tar','-cf','-'] or args[-3:]!=['-C',str(root),'./folder']:return False
            commands.append(args)
            def send():
                try:
                    result=subprocess.run(args,capture_output=True,timeout=10)
                    channel.sendall(result.stdout)
                    if result.stderr:channel.sendall_stderr(result.stderr)
                    channel.send_exit_status(result.returncode)
                finally:channel.close()
            threading.Thread(target=send,daemon=True).start();return True
        with sftp_fixture(root,exec_handler=native_tar) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
            cfg=dict(label='SFTP',protocol='sftp',category='server',host='127.0.0.1',port=port,username='fixture',password='fixture-password',root=str(root),timeout=5)
            response=case.post('/api/server-connections',{'action':'save','config':cfg,'trust_fingerprint':fingerprint})
            assert response.status_code==200,response.text
            ident=archive(case,dict(service='server',profile_id=response.json()['id'],path='folder'),local('unified-files','backup.tar.gz'))
            row=job(case,ident)
            row['archive_options'].update(fast_check=True,stable_seconds=86400,skip_unchanged=True)
            row['archive_sentinels']={'source:0':'nonexistent','target:0':'nonexistent'}
            # Native server tar must not walk every source file in IP Sync.
            with patch.object(backup,'walk',side_effect=AssertionError('unexpected source pre-scan')):
                call(case,'run',id=ident)
                wait_for(lambda:job(case,ident)['state'] in ('success','error'))
            assert row['state']=='success',row['message']
            assert len(commands)==1 and worker.is_alive()
            with tarfile.open(case.data/'unified-files'/'backup.tar.gz','r:gz') as z:
                assert z.extractfile('./folder/a.txt').read()==b'a'
                assert not any('.ipsync-archive-guard-' in n for n in z.getnames())
            assert (folder/'.ipsync-archive-guard-old').exists()
            assert call(case,'archive_sentinels',id=ident)=={'sides':[]}
            response=case.post('/api/unified-sync',{'action':'archive_sentinels','id':ident,'enroll':True,'confirm':True})
            assert response.status_code!=200


def test_active_http_socket_is_aborted_without_closing_unrelated_session():
    entered=threading.Event();release=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=='/blocked':
                entered.set();release.wait(10)
            self.send_response(200);self.send_header('Content-Length','0');self.end_headers()
        def log_message(self,*_):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    url='http://127.0.0.1:'+str(server.server_port)
    control=RunControl();errors=[]
    def read():
        with requests.Session() as session:
            session.trust_env=False;control.install_session(session)
            try:session.get(url+'/blocked',timeout=10)
            except Exception as exc:errors.append(exc)
    request=threading.Thread(target=read,daemon=True);request.start()
    try:
        assert entered.wait(2)
        control.set();request.join(2)
        assert not request.is_alive() and errors
        assert requests.get(url+'/other',timeout=2).status_code==200
    finally:release.set();server.shutdown();server.server_close();thread.join(2)


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM for UI regression')
def test_unified_card_layout_and_stop_switch():
    from playwright.sync_api import sync_playwright,expect
    # No scheduler is needed for the UI fixture; simulate the in-flight state
    # and exercise the actual stop API and the three-column responsive card.
    case=test_webui.WebTests();case.setUp()
    try:
        ident=archive(case,local('local-tables','source'),local('unified-files','backup.zip'))
        row=job(case,ident);row.update(enabled=True,state='running',message='正在准备压缩')
        manager=case.console.unified
        manager.busy.add(ident);control=RunControl();manager.cancel_sync[ident]=control
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['IPSYNC_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(10000)
            errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&!!cfg")
            page.locator('#unifiedSidebarNav').click()
            page.locator('[data-view="unifiedArchiveView"]').click()
            card=page.locator('#unifiedContent>.unifiedCard')
            expect(card).to_be_visible()
            expect(page.locator('#unifiedSummary')).to_have_count(0)
            rect=card.evaluate("""e=>{const a=e.querySelector('.unifiedCardHead').getBoundingClientRect(),b=e.querySelector('.unifiedCardCore').getBoundingClientRect(),c=e.querySelector('.unifiedActions').getBoundingClientRect();return [a.right,b.left,b.right,c.left]}""")
            assert rect[0]<=rect[1]+1 and rect[2]<=rect[3]+1,rect
            switch=card.get_by_role('switch',name='fixture 启用任务')
            expect(switch).to_be_checked();switch.uncheck()
            expect(card.get_by_text('停止中',exact=True).first).to_be_visible()
            assert control.is_set()
            page.set_viewport_size({'width':390,'height':820})
            expect(card).to_be_visible()
            assert card.evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            assert not errors,errors
            browser.close()
    finally:case.console.stop.set();case.doCleanups()


@pytest.mark.parametrize("mode",["oneway","twoway"])
def test_manual_incremental_vs_explicit_full(mode):
    import unified_stream as stream
    with console() as (case,worker):
        left=case.data/'local-tables';right=case.data/'unified-files'
        left.mkdir(exist_ok=True);right.mkdir(exist_ok=True)
        (left/'a').mkdir();(right/'b').mkdir()
        (left/'a'/'x').write_text('abc')
        ident=call(case,'save',job=dict(name='incremental',mode=mode,a=local('local-tables','a'),b=local('unified-files','b'),directory=True,enabled=False,interval=30,sync_options={'stable_seconds':0}))['job']['id']
        m=case.console.unified
        calls=[]
        original=m.execute
        def execute(draft,resolution):
            calls.append((draft.get('_manual'),draft.get('_force_full')))
            return original(draft,resolution)
        with patch.object(m,'execute',side_effect=execute):
            call(case,'run_incremental',id=ident)
            wait_for(lambda:len(calls)==1 and ident not in m.busy)
            assert job(case,ident)['state']=='success',job(case,ident)['message']
            assert (right/'b'/'x').read_text()=='abc'
            call(case,'run',id=ident)
            wait_for(lambda:len(calls)==2 and ident not in m.busy)
            assert job(case,ident)['state']=='success'
            generation=job(case,ident)['index_generation']
            call(case,'run_incremental',id=ident)
            wait_for(lambda:len(calls)==3 and ident not in m.busy)
            assert job(case,ident)['index_generation']==generation
        assert calls==[(True,False),(True,True),(True,False)]
