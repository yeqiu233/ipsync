"""Transfer ceilings removed only from standalone file workspace."""
import base64
import hashlib
import io
import zipfile
from unittest.mock import MagicMock, patch
import pytest
import storage_manager as sm
import main as core
from test_v196 import TreeStore
import test_webui


def test_workspace_not_bound_by_sync_configuration():
    assert sm.limit_for('webdav', {'max_download_mb': 1}) == float('inf')
    assert sm.limit_for('github', {'max_file_bytes': 1000000}) == float('inf')


def test_large_webdav_read():
    data = b'x' * (12*1024*1024)
    s = sm.ManagedStorage.__new__(sm.ManagedStorage)
    s.kind='webdav';s.max_bytes=float('inf');s.cfg={'url':'https://example.invalid/dav','timeout':1,'verify_ssl':True};s.client=MagicMock()
    r=s.client.session.get.return_value.__enter__.return_value
    r.status_code=200;r.headers={'ETag':'"valid"'};r.iter_content.return_value=(data[i:i+65536] for i in range(0,len(data),65536))
    assert s.read('big.bin')==(data,'"valid"')


def test_github_large_blob_verifies_sha():
    data=b'x'*(2*1024*1024);sha=hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
    s=sm.ManagedStorage.__new__(sm.ManagedStorage);s.kind='github';s.max_bytes=float('inf');s.cfg={'branch':'main','timeout':1};s.client=MagicMock();s.client.base='https://api.github.com/repos/u/r';s.client.endpoint.return_value=s.client.base+'/contents/big.bin'
    meta=MagicMock(status_code=200);meta.json.return_value={'type':'file','size':len(data),'encoding':'none','sha':sha}
    blob=MagicMock();r=blob.__enter__.return_value;r.status_code=200;r.iter_content.return_value=[data]
    s.client.get.side_effect=[meta,blob]
    assert s.read('big.bin')==(data,sha)
    assert s.client.get.call_args.args[0].endswith('/git/blobs/'+sha)
    r.iter_content.return_value=[b'bad'];s.client.get.side_effect=[meta,blob]
    with pytest.raises(core.SyncError,match='校验失败'):s.read('big.bin')


def test_recursive_copy_and_zip_above_previous_limits():
    raw=b'Z'*(11*1024*1024)
    a=TreeStore('webdav','a',{f'folder/f{i}.bin':raw for i in range(7)}|{f'folder/t{i}.txt':b'x' for i in range(310)});b=TreeStore('github','b')
    a.max_bytes=b.max_bytes=float('inf')
    with patch.object(sm,'children',lambda s,p:s.listing(p)):
        snapshot=sm.tree(a,'folder');assert len(snapshot[1])==317
        result=sm.transfer_tree(a,b,{'path':'folder','target':'new','action':'copy','version':sm.manifest(snapshot),'confirm':True})
        assert result['files']==317 and b.files['new/f6.bin']==raw
        data,name=sm.directory_download(a,'folder')
        with zipfile.ZipFile(io.BytesIO(data)) as z:assert z.read('folder/f6.bin')==raw and len(z.namelist())==318


def test_http_upload_exceeds_old_15mb_body_limit():
    case=test_webui.WebTests();case.setUp()
    try:
        raw=b'x'*(12*1024*1024)
        store=TreeStore('webdav','a');store.max_bytes=float('inf')
        with patch.object(sm,'handle',lambda c,obj:sm.operate(store,obj)):
            r=case.post('/api/storage/files',{'action':'upload','service':'webdav','path':'large.bin','content':base64.b64encode(raw).decode(),'confirm':True})
            assert r.ok,r.text
            assert store.files['large.bin']==raw
            r=case.post('/api/storage/files',{'action':'download','service':'webdav','path':'large.bin'})
            assert r.ok and r.content==raw
    finally:case.doCleanups()
