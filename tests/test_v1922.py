from types import SimpleNamespace
import threading
import pytest
import server_storage as ss
import main as core


def test_first_connection_requires_confirmation_before_auth(tmp_path,monkeypatch):
    c=SimpleNamespace(data=tmp_path,lock=threading.RLock())
    monkeypatch.setattr(ss,'dependency',lambda *a:'ready')
    fp='SHA256:'+'a'*43
    monkeypatch.setattr(ss,'probe_host_key',lambda *a:fp)
    events=[]
    class Remote:
        def __init__(self,c,data):assert c['fingerprint']==fp;events.append('connect')
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def list(self,p):return []
    monkeypatch.setattr(ss,'Remote',Remote)
    id=ss.manage(c,{'action':'save','config':dict(label='a',protocol='sftp',host='example.test',username='u',root='/',password='secret')})['id']
    assert ss.manage(c,{'action':'test','id':id})=={'ok':False,'trust_required':True,'fingerprint':fp}
    assert not events and not ss.saved(tmp_path,id)['fingerprint']
    with pytest.raises(core.SyncError):ss.manage(c,{'action':'test','id':id,'trust_fingerprint':'SHA256:'+'b'*43})
    assert not events
    assert ss.manage(c,{'action':'test','id':id,'trust_fingerprint':fp})['ok']
    assert ss.saved(tmp_path,id)['fingerprint']==fp and events==['connect']
    assert ss.manage(c,{'action':'test','id':id})['ok']
    assert ss.public(id,ss.saved(tmp_path,id))['host_trusted']
    assert 'fingerprint' not in ss.public(id,ss.saved(tmp_path,id))
    ss.manage(c,{'action':'save','id':id,'config':{'host':'new.example.test'}})
    assert not ss.saved(tmp_path,id)['fingerprint']


def test_auth_mode_default_and_key_migration():
    base=dict(label='a',protocol='sftp',host='example.test',username='u',root='/')
    assert ss.validate(base,{})['auth_mode']=='password'
    with pytest.raises(core.SyncError):ss.validate(dict(base,auth_mode='key'),{})
    old=ss.validate(dict(base,private_key='test-key',password='backup',fingerprint='SHA256:'+'a'*43),{})
    assert old['auth_mode']=='key'
    new=ss.validate({'auth_mode':'password'},old)
    assert new['private_key']=='test-key' and new['password']=='backup' and new['fingerprint']==old['fingerprint']
    assert ss.validate({'protocol':'ftp'},new)['auth_mode']=='password'
