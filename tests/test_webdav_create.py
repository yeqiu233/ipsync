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
        with pytest.raises(core.SyncError,match='创建结果未确认'):
            sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_not_called()


def test_nas_405_never_attempts_lock_or_native_api():
    s=storage();s.cfg['url']='https://nas.example:5006'
    s.dav_file_metadata=Mock(return_value=None)
    s.client.session.request.return_value=response(405)
    with patch.object(fm.webdav_read,'alist_create_empty') as native:
        with pytest.raises(core.SyncError,match='HTTP 405.*未发起 LOCK'):
            sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_not_called()
    assert [c.args[0] for c in s.client.session.request.call_args_list]==['PUT']


def test_dav_405_unavailable_native_upload_no_lock_or_substitute():
    s=storage();s.dav_file_metadata=Mock(return_value=None)
    s.client.session.request.return_value=response(405)
    with patch.object(fm.webdav_read,'alist_create_empty',return_value=fm.webdav_read.NativeDeleteUnavailable('未识别服务')):
        with pytest.raises(core.SyncError,match='未识别服务.*未发起 LOCK'):
            sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    assert [c.args[0] for c in s.client.session.request.call_args_list]==['PUT']


def test_nas_real_http_no_lock_placeholder_after_rejected_put():
    # Emulate a NAS whose LOCK on a missing URL would persist a ghost file,
    # but whose root rejects PUT. No LOCK or alternate write may be sent.
    from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
    import threading,xml.etree.ElementTree as ET
    class Nas(BaseHTTPRequestHandler):
        files={};calls=[]
        def log_message(self,*args):pass
        def answer(self,status,body=b'',extra=None):
            self.send_response(status)
            for k,v in (extra or {}).items():self.send_header(k,v)
            self.send_header('Content-Length',str(len(body)));self.end_headers()
            if body:self.wfile.write(body)
        def do_OPTIONS(self):
            self.calls.append(('OPTIONS',self.path))
            self.answer(200,extra={'DAV':'1, 2','Allow':'OPTIONS, PROPFIND, PUT, LOCK, UNLOCK'})
        def do_PROPFIND(self):
            self.rfile.read(int(self.headers.get('Content-Length','0')))
            root=ET.Element('{DAV:}multistatus')
            for path,raw in [('/',None),*self.files.items()]:
                r=ET.SubElement(root,'{DAV:}response');ET.SubElement(r,'{DAV:}href').text=path
                ps=ET.SubElement(r,'{DAV:}propstat');prop=ET.SubElement(ps,'{DAV:}prop')
                typ=ET.SubElement(prop,'{DAV:}resourcetype')
                if raw is None:ET.SubElement(typ,'{DAV:}collection')
                else:ET.SubElement(prop,'{DAV:}getcontentlength').text=str(len(raw))
                ET.SubElement(ps,'{DAV:}status').text='HTTP/1.1 200 OK'
            self.answer(207,ET.tostring(root),{'Content-Type':'application/xml'})
        def do_PUT(self):
            self.calls.append(('PUT',self.path,self.rfile.read(int(self.headers.get('Content-Length','0')))))
            self.answer(405)
        def do_LOCK(self):
            self.calls.append(('LOCK',self.path))
            self.files[self.path]=b'' # the exact unwanted server side effect
            self.answer(201)
    server=ThreadingHTTPServer(('127.0.0.1',0),Nas)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        s=sm.ManagedStorage('webdav',{'url':f'http://127.0.0.1:{server.server_port}','verify_ssl':True,'timeout':3},None)
        with s,pytest.raises(core.SyncError,match='HTTP 405.*未发起 LOCK'):
            sm.operate(s,{'action':'create','path':'ceshi.txt','empty':True,'confirm':True})
        assert Nas.files=={}
        assert Nas.calls==[('PUT','/ceshi.txt',b'')]
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)


@pytest.mark.parametrize('status',[403,405])
def test_denied_get_with_zero_size_is_not_readable(status):
    s=storage()
    s.dav_file_metadata=Mock(return_value={'path':'ghost.txt','directory':False,'size':0})
    s.client.session.get.return_value=response(status)
    for missing in (False,True):
        with pytest.raises(core.SyncError,match=f'文件读取失败 HTTP {status}'):
            s.read('ghost.txt',missing)
    s.client.session.request.assert_not_called()


def test_native_error_that_leaves_zero_size_is_not_success():
    s=storage()
    s.dav_file_metadata=Mock(side_effect=[None,None,{'path':'empty.txt','directory':False,'size':0}])
    s.client.session.request.return_value=response(405)
    with patch.object(fm.webdav_read,'alist_create_empty',side_effect=core.SyncError('native rejected')):
        with pytest.raises(core.SyncError,match='创建结果未确认'):
            sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    assert [c.args[0] for c in s.client.session.request.call_args_list]==['PUT']
