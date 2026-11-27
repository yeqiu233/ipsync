import base64
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest
import yaml
import main as core
import storage_manager as sm
import webui

ROOT=Path(__file__).resolve().parents[1]

class MemoryStorage:
    kind='webdav'
    max_bytes=1024
    def __init__(self): self.files={'a.txt':b'old'}; self.fail_delete=False; self.etag='"v"'
    def bounded(self,raw):
        if len(raw)>self.max_bytes: raise core.SyncError('too big')
        return raw
    def read(self,p,missing=False):
        if p not in self.files:
            if missing:return None,None
            raise core.SyncError('missing')
        return self.bounded(self.files[p]),self.etag
    def apply(self,p,raw,version,delete=False,create=False):
        if delete:
            if self.fail_delete:raise core.SyncError('delete failed')
            del self.files[p]
        else:
            self.files[p]=self.bounded(raw)

@pytest.fixture
def st(): return MemoryStorage()
def act(st,action,p='a.txt',**kw): return sm.operate(st,dict(action=action,path=p,confirm=True,**kw))

def test_binary_upload_download_and_no_overwrite(st):
    raw=b'\x00\xff\x89abc'
    act(st,'upload','image.png',content=base64.b64encode(raw).decode())
    assert act(st,'download','image.png')==(raw,'image.png')
    with pytest.raises(core.SyncError):act(st,'upload','image.png',content='')
    assert st.files['image.png']==raw

def test_copy_move_and_delete(st):
    ver=act(st,'stat')['version']
    act(st,'copy',target='copy.txt',version=ver)
    assert st.files['copy.txt']==st.files['a.txt']
    act(st,'move',target='new.txt',version=ver)
    assert 'a.txt' not in st.files and st.files['new.txt']==b'old'
    act(st,'delete','new.txt',version=ver)
    assert 'new.txt' not in st.files

def test_stale_source_and_no_etag(st):
    with pytest.raises(core.SyncError):act(st,'move',target='new.txt',version='stale')
    st.etag=None
    with pytest.raises(core.SyncError):act(st,'move',target='new.txt',version=core.digest(b'old'))
    assert 'new.txt' not in st.files

def test_partial_move_keeps_copy(st):
    st.fail_delete=True
    with pytest.raises(core.SyncError,match='目标已复制'):act(st,'move',target='new.txt',version=core.digest(b'old'))
    assert st.files['new.txt']==st.files['a.txt']

def test_invalid_paths_and_confirmation(st):
    for name in ('','../x','a/../x','a\\x','a\0x'):
        with pytest.raises(core.SyncError):act(st,'create',name)
    with pytest.raises(core.SyncError):sm.operate(st,{'action':'delete','path':'a.txt','version':core.digest(b'old')})
    assert st.files['a.txt']==b'old'

def test_editor_preserves_limits(st):
    r=act(st,'read'); assert r['text']=='old'
    act(st,'save',version=r['version'],text='new',encoding='utf-8')
    assert st.files['a.txt']==b'new'

def test_saved_scope():
    with tempfile.TemporaryDirectory() as d:
        cfg=yaml.safe_load((ROOT/'config.yaml').read_text());cfg['webdav']['url']='https://saved.invalid/dav';cfg['profiles']={'github':{'other':{'label':'Other','token':'other-token','owner':'own','repo':'repo','branch':'main'}}}
        seed=Path(d)/'seed.yaml';seed.write_text(yaml.safe_dump(cfg));console=webui.Console(seed,d)
        res=sm.connections(console);assert res['github'][1]['label']=='Other' and 'token' not in str(res)
        out=sm.saved(console,{'profile_id':'default','webdav':{'url':'https://injected.invalid'}},'webdav');assert out['url']=='https://saved.invalid/dav'
        out=sm.saved(console,{'profile_id':'other','owner':'next','repo':'project','branch':'dev','credentials':{'github':{'token':'injected'}}},'github');assert out['token']=='other-token' and out['owner']=='next' and out['branch']=='dev'
        with pytest.raises(core.SyncError):sm.saved(console,{'profile_id':'missing'},'github')

def test_mkdir_dav(st):
    st.cfg={'url':'https://saved.invalid/dav','timeout':1,'verify_ssl':True};st.client=MagicMock();r=st.client.session.request.return_value.__enter__.return_value;r.status_code=201
    act(st,'mkdir','folder'); assert st.client.session.request.call_args.args==('MKCOL','https://saved.invalid/dav/folder')

def test_mkdir_github_marker(st):
    st.kind='github';st.cfg={}
    with patch('file_browser.github',return_value=[]):act(st,'mkdir','folder')
    assert st.files['folder/.gitkeep']==b''


def test_webdav_listing_metadata():
    xml=b'''<D:multistatus xmlns:D="DAV:"><D:response><D:href>/dav/sample.bin</D:href><D:propstat><D:prop><D:resourcetype/><D:getcontentlength>123</D:getcontentlength><D:getlastmodified>Fri, 27 Nov 2026 03:00:00 GMT</D:getlastmodified></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response><D:response><D:href>/dav/folder/</D:href><D:propstat><D:prop><D:resourcetype><D:collection/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>'''
    with patch('main.WebDAV') as C:
        r=C.return_value.session.request.return_value.__enter__.return_value;r.status_code=207;r.iter_content.return_value=[xml]
        rows=sm.browse.webdav({'url':'https://example.invalid/dav','timeout':1,'verify_ssl':True},'',metadata=True)
        assert rows[0]['size']==123 and rows[0]['modified'].endswith('GMT') and rows[1]['directory']
        assert b'getcontentlength' in C.return_value.session.request.call_args.kwargs['data']


def test_github_listing_metadata():
    with patch('main.GitHub') as C:
        client=C.return_value;client.base='https://api.github.com/repos/owner/repo';r=client.get.return_value.__enter__.return_value;r.status_code=200;r.json.return_value=[{'path':'picture.png','type':'file','size':456},{'path':'folder','type':'dir'},{'path':'linked','type':'symlink'}]
        rows=sm.browse.github({'branch':'dev','timeout':1},'',metadata=True)
        assert rows[0]['size']==456 and rows[1]['directory'] and len(rows)==2
        assert client.get.call_args.kwargs['params']=={'ref':'dev'}
