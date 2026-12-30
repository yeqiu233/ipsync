from pathlib import Path
from types import SimpleNamespace
import threading
import posixpath
import pytest
import server_storage as ss
import storage_manager as sm
import main as core

class FTP:
    def __init__(self,**kwargs):pass
    dirs={'/root','/root/folder'}
    files={'/root/a.txt':b'old','/root/folder/b.txt':b'b'}
    def connect(self,*args):pass
    def login(self,*args):pass
    def cwd(self,path):assert path in self.dirs;self.current=path
    def full(self,path):return posixpath.normpath(posixpath.join(self.current,path))
    def mlsd(self,path=''):
        path=self.full(path)
        for p in self.dirs:
            if p.rpartition('/')[0]==path:yield p.rsplit('/',1)[-1],{'type':'dir'}
        for p,data in self.files.items():
            if p.rpartition('/')[0]==path:yield p.rsplit('/',1)[-1],{'type':'file','size':str(len(data))}
        yield 'link',{'type':'OS.unix=slink'}
    def retrbinary(self,cmd,fn,**kw):fn(self.files[self.full(cmd[5:])])
    def storbinary(self,cmd,f,**kw):self.files[self.full(cmd[5:])]=f.read()
    def rename(self,src,dst):self.files[self.full(dst)]=self.files.pop(self.full(src))
    def delete(self,path):del self.files[self.full(path)]
    def mkd(self,path):self.dirs.add(self.full(path))
    def rmd(self,path):self.dirs.remove(self.full(path))
    def close(self):pass

@pytest.fixture
def saved(tmp_path,monkeypatch):
    monkeypatch.setattr(ss.ftplib,'FTP',FTP)
    monkeypatch.setattr(FTP,'dirs',{'/root','/root/folder'});monkeypatch.setattr(FTP,'files',{'/root/a.txt':b'old','/root/folder/b.txt':b'b'})
    cfg=tmp_path/'config.yaml';cfg.write_text('{}')
    c=SimpleNamespace(data=tmp_path,lock=threading.RLock(),file_write_lock=threading.RLock(),path=lambda:cfg)
    r=ss.manage(c,{'action':'save','config':{'protocol':'ftp','host':'example.test','label':'test','username':'u','password':'secret','root':'/root'}})
    return c,{'service':'server','profile_id':r['id']}

def test_saved_secret_and_listing(saved):
    c,scope=saved
    result=ss.manage(c,{'action':'list'});assert result['entries'][0]['has_password'] and 'secret' not in str(result)
    assert (c.data/'server-connections.json').stat().st_mode&0o777==0o600
    assert ss.manage(c,{'action':'test','id':scope['profile_id']})['count']==2
    assert sm.handle(c,{'action':'connections'})['server'][0]['id']==scope['profile_id']
    rows=sm.handle(c,dict(scope,action='list',path=''))['entries'];assert {r['name'] for r in rows}=={'a.txt','folder'}
    with pytest.raises(core.SyncError):sm.handle(c,dict(scope,action='list',path='../'))
    with pytest.raises(core.SyncError):sm.handle(c,dict(scope,action='download',path='link'))

def test_read_write_copy_delete(saved):
    c,scope=saved
    def call(action,**kw):return sm.handle(c,dict(scope,action=action,**kw))
    assert call('download',path='a.txt')[0]==b'old'
    call('mkdir',path='new',confirm=True)
    call('upload',path='new/x.txt',content='aGVsbG8=',confirm=True)
    assert call('download',path='new/x.txt')[0]==b'hello'
    version=call('stat',path='a.txt')['version']
    call('copy',path='a.txt',target='new/y.txt',version=version,confirm=True)
    assert call('download',path='new/y.txt')[0]==b'old'
    call('delete',path='a.txt',version=version,confirm=True)
    with pytest.raises(core.SyncError):call('download',path='a.txt')
    snap=call('stat',path='folder',directory=True)
    call('copy',path='folder',target='new/copied',directory=True,version=snap['version'],confirm=True)
    assert call('download',path='new/copied/b.txt')[0]==b'b'
    with pytest.raises(core.SyncError):call('move',path='folder',target='new/moved',directory=True,version=snap['version'],confirm=True)

def test_sftp_saved_without_manual_fingerprint_and_no_traversal():
    base=dict(label='a',host='example.com',username='u',root='/root',protocol='sftp')
    assert ss.validate(base,{})['fingerprint']==''
    assert ss.validate(base,{})['auth_mode']=='password'
    with pytest.raises(core.SyncError):ss.validate(dict(base,root='/a/../b',fingerprint='SHA256:'+'a'*43),{})
    assert ss.validate(dict(base,fingerprint='SHA256:'+'a'*43),{})['port']==22

def test_layout():
    html=(Path(__file__).resolve().parents[1]/'app/static/index.html').read_text()
    assert html.index('id="globals"')<html.index('id="serverPanel"')<html.index('id="settingsToolBody"')
    for key in ('webdav','github','cloudflare','server','monitor','editor','advanced','update'):assert html.count('data-setting="'+key+'"')==1
    assert 'id="settingsToolGrid"' not in html


def test_source_reference(saved):
    c,scope=saved
    ref='server://'+scope['profile_id']+'/folder/b.txt'
    assert ss.parse_reference(ref)==(scope['profile_id'],'folder/b.txt')
    assert core.read_task_source({'source':ref},None,c.data)==b'b'
    import dns_sync
    assert dns_sync.read_source({'source_kind':'server','source':ref},{},c.data)==b'b'
    with pytest.raises(core.SyncError):ss.parse_reference('server://'+scope['profile_id']+'/../a.txt')
