import base64, hashlib, io, json, tarfile, threading
from types import SimpleNamespace
from unittest.mock import patch
import pytest
import editor_assets as ea
import editor_bridge as eb
import storage_manager as sm
from test_v192 import Store
from main import SyncError

@pytest.fixture
def bridge(tmp_path):
    console=SimpleNamespace(data=tmp_path,file_write_lock=threading.RLock())
    b=eb.Bridge(console); store=Store();store.files.update({'a.yaml':b'foo: [1, 2]\r\n','a.json':b'{"x":1}','README.md':b'# hello','Dockerfile':b'FROM scratch'})
    with patch.object(eb.sm,'saved',return_value={'max_download_mb':20}),patch.object(eb.sm,'ManagedStorage',return_value=store):yield b,store

def start(b,path,kind='code'):
    return b.handle({'action':'start','service':'webdav','path':path,'kind':kind})['session']

def test_text_and_code_without_assets(bridge):
    b,store=bridge
    assert not b.public()['monaco_ready']
    t=start(b,'a.txt','text');assert b.handle({'action':'text','session':t})['text']=='old'
    b.handle({'action':'save_text','session':t,'text':'new'});assert store.files['a.txt']==b'new'
    t=start(b,'Dockerfile');assert b.handle({'action':'text','session':t})['text']=='FROM scratch'

def test_validation_conflict(bridge):
    b,s=bridge;t=start(b,'a.yaml');b.handle({'action':'text','session':t})
    assert b.handle({'action':'validate','session':t,'text':'foo: [1, 2]'})['ok']
    assert not b.handle({'action':'validate','session':t,'text':'foo: [1,'})['ok']
    s.files['a.yaml']=b'other'
    with pytest.raises(SyncError,match='变化'):b.handle({'action':'save_text','session':t,'text':'foo: 3'})
    t=start(b,'a.json');assert not b.handle({'action':'validate','session':t,'text':'{"a": NaN}'})['ok']

def test_asset_package(tmp_path):
    name,ver,required,_=ea.PACKAGES['markdown']; bio=io.BytesIO()
    with tarfile.open(fileobj=bio,mode='w:gz') as tar:
        for path in required:
            raw=b'test resource';info=tarfile.TarInfo('package/'+path);info.size=len(raw);tar.addfile(info,io.BytesIO(raw))
    raw=bio.getvalue();meta={'name':name,'version':ver,'dist':{'tarball':f'https://registry.npmjs.org/{name}/-/{name}-{ver}.tgz','integrity':'sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode()}}
    with patch.object(ea.mi,'download',side_effect=[json.dumps(meta).encode(),raw]):ea.install(tmp_path,'markdown')
    assert ea.ready(tmp_path,'markdown')
    with patch.object(ea.mi,'download') as d:ea.install(tmp_path,'markdown');d.assert_not_called()

def test_asset_failure_does_not_block_or_repeat(tmp_path):
    a=ea.Assets(tmp_path)
    with patch.object(ea,'install',side_effect=OSError('offline')) as ins:
        a.ensure();import time
        for _ in range(100):
            if all(v=='failed' for v in a.status().values()):break
            time.sleep(.01)
        assert all(v=='failed' for v in a.status().values());count=ins.call_count;a.ensure();assert ins.call_count==count

def test_office_readonly_preview():
    b=io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(),mode='w:'):pass
    import zipfile
    with zipfile.ZipFile(b,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:document>')
    store=Store();store.files['a.docx']=b.getvalue();store.max_bytes=float('inf')
    r=sm.operate(store,{'action':'office_preview','path':'a.docx'});assert r['text']=='Hello' and r['editable'] is False and store.writes==0
