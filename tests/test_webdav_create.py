"""Cloud-backed WebDAV file creation: authorization and redirect regression."""
from contextlib import contextmanager
from unittest.mock import Mock,patch
import pytest
import file_manage as fm
import storage_manager as sm
import main as core

def response(status,body=b'',headers=None):
    r=Mock(status_code=status,headers=headers or {})
    r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False)
    r.iter_content.return_value=iter([body])
    return r

def storage():
    s=sm.ManagedStorage('webdav',{'url':'https://dav.example/dav','timeout':10,'verify_ssl':True},None)
    s.client.session=Mock()
    return s

def test_zero_byte_create_checks_metadata_not_download():
    s=storage()
    s.dav_file_metadata=Mock(side_effect=[None,None,{'path':'empty.txt','directory':False,'size':0}])
    s.client.session.request.return_value=response(201)
    sm.operate(s,{'action':'create','path':'empty.txt','confirm':True})
    assert s.client.session.request.call_args.kwargs['data']==b''
    assert s.client.session.request.call_args.kwargs['headers']['If-None-Match']=='*'
    assert s.client.session.request.call_args.kwargs['headers']['Content-Length']=='0'
    s.client.session.get.assert_not_called()

def test_nonempty_create_verifies_safe_redirect_and_no_overwrite():
    s=storage();s.dav_file_metadata=Mock(return_value=None)
    s.client.session.request.return_value=response(201)
    s.client.session.get.return_value=response(302,headers={'Location':'https://cdn.example/file'})
    @contextmanager
    def safe_get(*args,**kwargs):yield response(200,b'hello')
    with patch.object(fm.webdav_read,'open_read',side_effect=safe_get) as redirect:
        sm.operate(s,{'action':'create','path':'notes.txt','text':'hello','confirm':True})
    assert redirect.call_count==1
    assert s.client.session.request.call_args.kwargs['data']==b'hello'
    s.dav_file_metadata.return_value={'path':'notes.txt','directory':False,'size':5}
    with pytest.raises(core.SyncError,match='已存在'):
        sm.operate(s,{'action':'create','path':'notes.txt','text':'overwrite','confirm':True})
    assert s.client.session.request.call_count==1

def test_zero_byte_rejection_no_substitute():
    s=storage();s.dav_file_metadata=Mock(return_value=None)
    s.client.session.request.return_value=response(403)
    with pytest.raises(core.SyncError,match='0 字节文件被服务端拒绝 HTTP 403'):
        sm.operate(s,{'action':'create','path':'notes.txt','confirm':True})
    assert s.client.session.request.call_count==1
    assert s.client.session.request.call_args.kwargs['data']==b''


def test_dav_405_native_form_fallback_only_if_target_absent():
    s=storage()
    s.dav_file_metadata=Mock(side_effect=[None,None,None,{'path':'empty.txt','directory':False,'size':0}])
    s.client.session.request.return_value=response(405)
    def create(cfg,path,recheck):
        assert path=='empty.txt';recheck();return True
    with patch.object(fm.webdav_read,'alist_create_empty',side_effect=create) as native:
        sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_called_once()
    s.client.session.get.assert_not_called()
    assert s.client.session.request.call_count==1

def test_dav_405_file_already_visible_never_repeat_mutation():
    s=storage()
    s.dav_file_metadata=Mock(side_effect=[None,{'path':'empty.txt','directory':False,'size':0}])
    s.client.session.request.return_value=response(405)
    with patch.object(fm.webdav_read,'alist_create_empty') as native:
        sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_not_called()
