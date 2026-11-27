import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import threading
import time
from http.server import ThreadingHTTPServer

import pytest
import requests
import update_manager
from webui import Console, make_handler

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('ipsync_agent',ROOT/'updater/agent.py')
agent=importlib.util.module_from_spec(spec);spec.loader.exec_module(agent)


def test_request_checks_and_atomic_queue(tmp_path):
    assert update_manager.state(tmp_path)['phase']=='unconfigured'
    with pytest.raises(ValueError):update_manager.request(tmp_path,{'action':'check'})
    sha='a'*40
    (tmp_path/'update-status.json').write_text(json.dumps({'phase':'available','latest':'1.9.18','sha':sha,'heartbeat':time.time()}))
    with pytest.raises(ValueError):update_manager.request(tmp_path,{'action':'install','sha':'b'*40})
    with pytest.raises(ValueError):update_manager.request(tmp_path,{'action':'shell','command':'anything'})
    assert update_manager.request(tmp_path,{'action':'install','sha':sha})['phase']=='queued'
    with pytest.raises(ValueError):update_manager.request(tmp_path,{'action':'check'})
    assert json.loads((tmp_path/'update-request.json').read_text())['sha']==sha


def test_no_symlink_request_or_status_overwrite(tmp_path,monkeypatch):
    root=tmp_path/'project';data=root/'data';data.mkdir(parents=True)
    state=tmp_path/'state';state.mkdir();monkeypatch.setattr(agent,'STATE',state)
    victim=tmp_path/'victim';victim.write_text('unchanged')
    (data/'update-request.json').symlink_to(victim)
    assert agent.consume(root) is None and victim.read_text()=='unchanged'
    (data/'update-status.json').symlink_to(victim)
    agent.publish(root,{'phase':'ready'})
    assert victim.read_text()=='unchanged' and not (data/'update-status.json').is_symlink()


def git(cwd,*args):return subprocess.check_output(['git','-C',str(cwd),*args],stderr=subprocess.DEVNULL).decode().strip()


@pytest.fixture
def installation(tmp_path,monkeypatch):
    project=tmp_path/'project';(project/'app').mkdir(parents=True);(project/'data').mkdir()
    for name in ('.env','config.yaml','compose.yaml','data/keep.txt','Dockerfile','requirements.txt'):(project/name).write_text('original-'+name)
    (project/'app/webui.py').write_text("server_version = 'SyncConsole/1.9.15'\n")
    (project/'app/stale.py').write_text('old')
    remote=tmp_path/'remote';(remote/'app').mkdir(parents=True)
    for name in agent.RUNTIME:(remote/name).write_bytes((project/name).read_bytes())
    (remote/'app/webui.py').write_text("server_version = 'SyncConsole/1.9.17'\n")
    (remote/'app/new.py').write_text('new')
    (remote/'version.json').write_text(json.dumps({'version':'1.9.17','channel':'stable','updater_protocol':1}))
    git(remote,'init','-b','main');git(remote,'add','.');git(remote,'-c','user.name=Test','-c','user.email=test@example.invalid','commit','-m','test')
    state=tmp_path/'state';state.mkdir();home=tmp_path/'home';home.mkdir();(home/'token').write_text('fake-token')
    monkeypatch.setattr(agent,'STATE',state);monkeypatch.setattr(agent,'HOME',home);monkeypatch.setattr(agent,'REPO',str(remote))
    a=agent.Agent(project); calls=[]
    monkeypatch.setattr(a,'compose',lambda *args,**kw:calls.append(args))
    monkeypatch.setattr(a,'health',lambda target,**kw:True)
    return a,project,state,remote,calls


def test_bootstrap_direct_upgrade_and_data_preservation(installation):
    a,project,state,remote,calls=installation
    a.tick(bootstrap=True)
    assert a.current()=='1.9.17' and (project/'app/new.py').exists() and not (project/'app/stale.py').exists()
    assert (state/'backup-app/stale.py').read_text()=='old'
    assert not (state/'journal.json').exists() and a.status['phase']=='success'
    for name in ('.env','config.yaml','compose.yaml','data/keep.txt','Dockerfile','requirements.txt'):
        assert (project/name).read_text()=='original-'+name
    assert calls==[('stop','webdav-github-sync'),('start','webdav-github-sync')]


def test_failed_health_rolls_back(installation,monkeypatch):
    a,project,state,remote,calls=installation
    monkeypatch.setattr(a,'health',lambda target,**kw:target=='1.9.15')
    with pytest.raises(RuntimeError,match='健康检查失败'):a.tick(bootstrap=True)
    assert a.current()=='1.9.15' and (project/'app/stale.py').exists()
    assert not (state/'journal.json').exists() and a.status['phase']=='rolled_back'


def test_runtime_mismatch_blocks_before_stop(installation):
    a,project,state,remote,calls=installation
    (project/'requirements.txt').write_text('different')
    with pytest.raises(RuntimeError,match='运行环境已变化'):a.tick(bootstrap=True)
    assert a.current()=='1.9.15' and not calls


def test_reject_changed_sha_and_downgrade(installation):
    a,project,state,remote,calls=installation
    agent.publish(project,{'phase':'available','sha':'a'*40,'heartbeat':time.time()})
    update_manager.request(project/'data',{'action':'install','sha':'a'*40})
    a.tick();assert a.status['phase']=='error' and not calls
    a.install('a'*40,'1.9.14');assert a.current()=='1.9.15' and not calls


def test_session_restart_and_logout(tmp_path):
    console=Console(ROOT/'config.yaml',tmp_path)
    session=requests.Session();headers={'X-Sync-Console':'1'}
    def serve(password='test-password-long'):
        s=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin',password));t=threading.Thread(target=s.serve_forever,daemon=True);t.start();return s,t,'http://127.0.0.1:'+str(s.server_port)
    def close(s,t):s.shutdown();s.server_close();t.join()
    s,t,url=serve()
    try:
        assert session.post(url+'/api/login',json={'username':'admin','password':'test-password-long'},headers=headers,timeout=5).status_code==200
        token=session.cookies.get('ipsync_session');assert token not in (tmp_path/'web-sessions.json').read_text()
        assert session.get(url+'/api/system-update',timeout=5).status_code==200
        assert requests.get(url+'/api/system-update',timeout=5).status_code==401
        assert session.post(url+'/api/system-update',json={'action':'check'},timeout=5).status_code==403
    finally:close(s,t)
    s,t,url=serve()
    try:
        assert session.get(url+'/api/system-update',timeout=5).status_code==200
        assert session.post(url+'/api/logout',json={},headers=headers,timeout=5).status_code==200
    finally:close(s,t)
    s,t,url=serve()
    try:assert requests.get(url+'/api/system-update',cookies={'ipsync_session':token},timeout=5).status_code==401
    finally:close(s,t)


def test_manual_idle_does_not_fetch_even_with_old_or_missing_state(installation,monkeypatch):
    a,project,state,remote,calls=installation
    def forbidden():pytest.fail('idle timer must not contact GitHub')
    monkeypatch.setattr(a,'fetch',forbidden)
    for initial in ({},{'phase':'available','last_check':0,'latest':'1.9.17'},{'phase':'ready','check_mode':'manual','last_check':0}):
        a.status=initial.copy()
        a.tick()
        assert a.status['check_mode']=='manual' and a.status['phase']=='ready'
        assert a.status['heartbeat']>0
        assert not calls


def test_manual_check_never_installs_then_confirmed_install(installation):
    a,project,state,remote,calls=installation
    a.tick()
    assert a.status['phase']=='ready'
    update_manager.request(project/'data',{'action':'check'})
    a.tick()
    assert a.status['phase']=='available' and not calls and a.current()=='1.9.15'
    sha=a.status['sha']
    a.status['last_check']=0
    a.tick()
    assert a.status['phase']=='available' and not calls
    update_manager.request(project/'data',{'action':'install','sha':sha})
    a.tick()
    assert a.current()=='1.9.17' and a.status['phase']=='success'
    assert calls==[('stop','webdav-github-sync'),('start','webdav-github-sync')]


def test_update_panel_replaces_security_notice():
    html=(ROOT/'app/static/index.html').read_text()
    assert '认证信息安全管理' not in html
    assert html.count('id="systemUpdatePanel"')==1
    assert html.index('id="advancedPanel"')<html.index('id="systemUpdatePanel"')<html.index('id="logsView"')
    assert 'id="updateCheck"' in html and 'id="updateInstall"' in html
    assert '<details class="updateDetails" id="updateDetails">' in html
    assert '每小时自动检查' not in html
