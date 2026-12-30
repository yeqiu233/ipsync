import threading
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
import pytest
import editor_bridge as eb
import main as core

class Store:
    def __init__(self):self.files={'a.txt':b'old','b.xlsx':b'office'};self.etag='"v"';self.writes=0
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def read(self,p):return self.files[p],self.etag
    def apply(self,p,raw,v):
        assert v==self.etag
        self.files[p]=raw;self.writes+=1;self.etag='"v'+str(self.writes)+'"'

@pytest.fixture
def env(tmp_path):
    console=SimpleNamespace(data=tmp_path,file_write_lock=threading.RLock())
    bridge=eb.Bridge(console);store=Store();cfg={'url':'https://dav.example','max_download_mb':20}
    with patch.object(eb.sm,'saved',return_value=cfg),patch.object(eb.sm,'ManagedStorage',return_value=store):
        bridge.configure({'local_enabled':True,'office_url':'https://docs.example','sync_url':'https://sync.example','secret':'a-long-test-secret'})
        yield bridge,store

def start(b,kind=None,path='a.txt'):
    if kind is None:
        kind='monaco';p=b.monaco_root();(p/'editor').mkdir(parents=True,exist_ok=True);(p/'loader.js').touch();(p/'editor'/'editor.main.js').touch()
    return b.start({'kind':kind,'path':path,'service':'webdav','profile_id':'default'})['session']

def test_monaco_bytes_roundtrip(env):
    b,s=env;t=start(b);state=b.get(t,'monaco');assert b.read(state)==b'old';b.save(state,b'new');assert b.read(state)==b'new';assert s.writes==1
    b.save(state,b'new');assert s.writes==1

def test_conflict_preserves_remote(env):
    b,s=env;t=start(b);s.files['a.txt']=b'changed'
    with pytest.raises(core.SyncError,match='变化'):b.save(b.get(t),b'edit')
    assert s.files['a.txt']==b'changed' and s.writes==0

def test_scope_config_change(env):
    b,s=env;t=start(b)
    with patch.object(eb.sm,'saved',return_value={'url':'https://other.example'}),pytest.raises(core.SyncError,match='配置已变化'):b.save(b.get(t),b'new')

def test_strong_etag(env):
    b,s=env;s.etag='W/"v"'
    with pytest.raises(core.SyncError,match='ETag'):start(b)

def test_type_expiry_revoke(env):
    b,s=env;t=start(b)
    with pytest.raises(core.SyncError):b.get(t,'office')
    b.get(t)['expires']=0
    with pytest.raises(core.SyncError):b.get(t)
    t=start(b);b.handle({'action':'close','session':t})
    with pytest.raises(core.SyncError):b.get(t)

def test_configuration_secret_not_public(env):
    b,s=env;assert 'a-long-test-secret' not in str(b.public());t=start(b)
    b.configure({'local_enabled':False,'office_url':'','sync_url':''})
    with pytest.raises(core.SyncError):b.get(t)
    with pytest.raises(core.SyncError):start(b,'local')

@pytest.mark.parametrize('url',['https://a.example/x','https://user:pass@a.example','https://a.example/?q=1','https://a.example\n','file:///tmp/a','https://a.example;evil','https://a.example:99999'])
def test_origin(url):
    with pytest.raises(core.SyncError):eb.origin(url)

def test_office_config_and_callback(env):
    b,s=env;t=start(b,'office','b.xlsx');state=b.get(t);r=b.office_config(state,t);config=r['config'];assert config['documentType']=='cell';assert eb.verify(config['token'],'a-long-test-secret')['document']['key']==state['key']
    obj={'key':state['key'],'status':2,'url':'https://docs.example/cache/result.xlsx'};auth='Bearer '+eb.sign({'payload':obj},'a-long-test-secret')
    with patch.object(eb.requests,'get') as get:
        resp=get.return_value.__enter__.return_value;resp.status_code=200;resp.iter_content.return_value=[b'new office']
        assert b.callback(t,obj,auth)=={'error':0};assert s.files['b.xlsx']==b'new office';assert get.call_args.kwargs['allow_redirects'] is False

def test_office_callback_wrong_signature_or_origin(env):
    b,s=env;t=start(b,'office','b.xlsx');state=b.get(t);obj={'key':state['key'],'status':2,'url':'https://other.example/secret'}
    with patch.object(eb.requests,'get') as get:
        assert b.callback(t,obj,'Bearer '+eb.sign({'payload':obj},'incorrect'))=={'error':1}
        assert b.callback(t,obj,'Bearer '+eb.sign({'payload':obj},'a-long-test-secret'))=={'error':1}
        get.assert_not_called();assert s.writes==0

def test_monaco_requires_assets_and_preserves_bom(env):
    b,s=env
    with pytest.raises(core.SyncError):start(b,'monaco')
    p=b.monaco_root();(p/'editor').mkdir(parents=True);(p/'loader.js').touch();(p/'editor'/'editor.main.js').touch();s.files['a.txt']=b'\xef\xbb\xbfold'
    t=start(b,'monaco');assert b.handle({'action':'text','session':t})['text']=='old';b.handle({'action':'save_text','session':t,'text':'new'});assert s.files['a.txt']==b'\xef\xbb\xbfnew'

def test_size_limit(env):
    b,s=env;t=start(b);state=b.get(t);state['cap']=3
    with pytest.raises(core.SyncError):b.save(state,b'long')
    assert s.writes==0

def test_http_local_removed_and_monaco_auth(tmp_path):
    import requests
    from http.server import ThreadingHTTPServer
    from pathlib import Path
    from webui import Console,make_handler
    console=Console(Path(__file__).resolve().parents[1]/'config.yaml',tmp_path)
    store=Store();cfg={'url':'https://dav.example','max_download_mb':20}
    server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(server.server_port)
    def post(obj):return requests.post(url+'/api/editors',json=obj,auth=('admin','test-password-long'),headers={'X-Sync-Console':'1'},timeout=5)
    try:
        with patch.object(eb.sm,'saved',return_value=cfg),patch.object(eb.sm,'ManagedStorage',return_value=store):
            assert post({'action':'configure','local_enabled':True}).json()['local_enabled'] is False
            assert not post({'action':'start','kind':'local','service':'webdav','path':'a.txt'}).ok
            assert requests.get(url+'/editor-helper.ps1',auth=('admin','test-password-long'),timeout=5).status_code==404
            assert requests.get(url+'/api/editor-local/file',timeout=5).status_code==401
            assert requests.post(url+'/api/editor-local/save',timeout=5).status_code==401
            assert requests.post(url+'/api/editors',json={'action':'install_monaco'},timeout=5).status_code==401
            with patch.object(eb.monaco_install,'install') as install:
                assert post({'action':'install_monaco'}).ok;install.assert_called_once()
    finally:server.shutdown();server.server_close();thread.join()


def test_pdf_csv_office_associations_and_safe_roundtrip(env):
    b,s=env
    s.files['sample.pdf']=b'%PDF-1.7\nold'
    s.files['sample.csv']='编号,内容\r\n1,旧'.encode('gb18030')
    pdf=start(b,'office','sample.pdf')
    csv=start(b,'office','sample.csv')
    for token,ext,typ in ((pdf,'pdf','pdf'),(csv,'csv','cell')):
        state=b.get(token)
        config=b.office_config(state,token)['config']
        assert config['documentType']==typ
        assert config['document']['fileType']==ext
        assert config['document']['permissions']['edit']
    def callback(token,ext,data):
        state=b.get(token)
        obj={'key':state['key'],'status':6,'url':'https://docs.example/cache/result.'+ext,'filetype':ext}
        auth='Bearer '+eb.sign({'payload':obj},'a-long-test-secret')
        with patch.object(eb.requests,'get') as get:
            resp=get.return_value.__enter__.return_value;resp.status_code=200;resp.iter_content.return_value=[data]
            return b.callback(token,obj,auth)
    assert callback(csv,'xlsx',b'not csv')=={'error':1}
    assert s.files['sample.csv']=='编号,内容\r\n1,旧'.encode('gb18030')
    assert callback(pdf,'pdf',b'not a PDF')=={'error':1}
    assert s.files['sample.pdf']==b'%PDF-1.7\nold'
    assert callback(csv,'csv','编号,内容\r\n1,新'.encode('utf-8'))=={'error':0}
    assert s.files['sample.csv']=='编号,内容\r\n1,新'.encode('gb18030')
    pdf=start(b,'office','sample.pdf')  # mock storage uses one shared ETag counter
    assert callback(pdf,'pdf',b'%PDF-1.7\nnew')=={'error':0}
    assert s.files['sample.pdf']==b'%PDF-1.7\nnew'

def test_weak_etag_pdf_csv_remain_viewable(env):
    b,s=env
    s.files['sample.pdf']=b'%PDF-1.7\nold';s.files['sample.csv']=b'a,b'
    s.etag='W/"view"'
    for path in ('sample.pdf','sample.csv'):
        t=start(b,'office',path); cfg=b.office_config(b.get(t),t)['config']
        assert cfg['editorConfig']['mode']=='view'
        assert not cfg['document']['permissions']['edit']


def test_native_wps_scoped_roundtrip_and_conflict(env):
    b,s=env
    s.files['native.csv']=b'a,b\r\n1,2'
    token=b.start({'kind':'wps','service':'webdav','profile_id':'default','path':'native.csv'})['session']
    state=b.get(token,'wps')
    assert b.wps_metadata(state)=={'name':'native.csv','component':'cell','editable':True,'max_bytes':eb.WPS_CAP}
    assert b.read(state)==b'a,b\r\n1,2'
    b.wps_save(state,b'a,b\r\n1,3')
    assert s.files['native.csv']==b'a,b\r\n1,3'
    s.files['native.csv']=b'a,b\r\n1,4'
    with pytest.raises(core.SyncError,match='变化'):b.wps_save(state,b'a,b\r\n1,5')
    assert s.files['native.csv']==b'a,b\r\n1,4'

def test_native_wps_format_and_readonly(env):
    b,s=env
    s.files['native.pdf']=b'%PDF-1.7\nold'
    token=b.start({'kind':'wps','service':'webdav','profile_id':'default','path':'native.pdf'})['session']
    state=b.get(token,'wps')
    assert b.wps_metadata(state)['component']=='pdf'
    with pytest.raises(core.SyncError,match='PDF'):b.wps_save(state,b'not pdf')
    assert s.writes==0
    b.wps_save(state,b'%PDF-1.7\nnew')
    assert s.files['native.pdf']==b'%PDF-1.7\nnew'
    s.etag='W/"view"'
    ro=b.start({'kind':'wps','service':'webdav','profile_id':'default','path':'native.pdf'})['session']
    view=b.get(ro,'wps')
    assert not b.wps_metadata(view)['editable']
    with pytest.raises(core.SyncError,match='查看'):b.wps_save(view,b'%PDF-1.7\nother')

def test_native_wps_http_capability():
    from test_webui import WebTests
    import requests
    case=WebTests()
    case.setUp()
    try:
        folder=case.data/'local-tables';folder.mkdir(exist_ok=True)
        p=folder/'native.csv';p.write_bytes(b'a,b\n1,2')
        response=case.post('/api/editors',{'action':'start','kind':'wps','service':'local','profile_id':'local-tables','path':p.name})
        assert response.ok,response.text
        token=response.json()['session']
        headers={'X-IPSync-WPS-Session':token}
        assert requests.get(case.url+'/api/editor-wps/meta',timeout=5).status_code==400
        assert requests.get(case.url+'/api/editor-wps/meta',headers=headers,timeout=5).json()['component']=='cell'
        assert requests.get(case.url+'/api/editor-wps/file',headers=headers,timeout=5).content==b'a,b\n1,2'
        saved=requests.post(case.url+'/api/editor-wps/file',headers={**headers,'Content-Type':'application/octet-stream'},data=b'a,b\n1,3',timeout=5)
        assert saved.ok,saved.text
        assert p.read_bytes()==b'a,b\n1,3'
        assert requests.post(case.url+'/api/editor-wps/close',headers=headers,timeout=5).ok
        assert requests.get(case.url+'/api/editor-wps/file',headers=headers,timeout=5).status_code==400
    finally:
        case.doCleanups()
