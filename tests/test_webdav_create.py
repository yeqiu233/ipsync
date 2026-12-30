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
    s.client.session.request.side_effect=[response(405),response(200,headers={'DAV':'1','Allow':'OPTIONS, PROPFIND, PUT'})]
    def create(cfg,path,recheck):
        assert path=='empty.txt';recheck();return True
    with patch.object(fm.webdav_read,'alist_create_empty',side_effect=create) as native:
        sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_called_once()
    s.client.session.get.assert_not_called()
    assert s.client.session.request.call_count==2

def test_dav_405_file_already_visible_never_repeat_mutation():
    s=storage()
    s.dav_file_metadata=Mock(side_effect=[None,{'path':'empty.txt','directory':False,'size':0}])
    s.client.session.request.return_value=response(405)
    with patch.object(fm.webdav_read,'alist_create_empty') as native:
        sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_not_called()


def test_nas_lock_existing_race_releases_own_token_no_put():
    s=storage();s.cfg['url']='https://nas.example:5006'
    s.client.session.request.side_effect=[response(200,headers={'DAV':'1,2'}),response(200,headers={'Lock-Token':'<opaquelocktoken:own>'}),response(204)]
    with pytest.raises(core.SyncError,match='已存在'):
        fm.webdav_read.dav_create_empty_with_lock(s.client.session,s.cfg,'empty.txt',Mock(),Mock())
    calls=s.client.session.request.call_args_list
    assert [c.args[0] for c in calls]==['OPTIONS','LOCK','UNLOCK']
    assert calls[-1].kwargs['headers']['Lock-Token']=='<opaquelocktoken:own>'
    assert calls[1].kwargs['headers']['If-None-Match']=='*'

def test_nas_permission_denial_does_not_try_other_method():
    s=storage();s.cfg['url']='https://nas.example:5006'
    s.client.session.request.side_effect=[response(200,headers={'DAV':'1,2'}),response(403)]
    with pytest.raises(core.SyncError,match='LOCK 创建空文件失败 HTTP 403'):
        fm.webdav_read.dav_create_empty_with_lock(s.client.session,s.cfg,'empty.txt',Mock(),Mock())
    assert s.client.session.request.call_count==2

def test_nas_class1_no_write_lock_no_alist_probe():
    s=storage();s.cfg['url']='https://nas.example:5006'
    s.dav_file_metadata=Mock(side_effect=[None,None])
    s.client.session.request.side_effect=[response(405),response(200,headers={'DAV':'1','Allow':'OPTIONS, PROPFIND, PUT'})]
    with patch.object(fm.webdav_read,'alist_create_empty') as native:
        with pytest.raises(core.SyncError,match='NAS 未声明支持'):
            sm.operate(s,{'action':'create','path':'empty.txt','empty':True,'confirm':True})
    native.assert_not_called()

def test_nas_root_url_real_http_lock_then_unlock():
    # Real HTTP requests, not mocked session responses. The NAS rejects
    # raw PUT, but creates a persistent empty object with RFC4918 LOCK.
    from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
    import threading,xml.etree.ElementTree as ET
    class Nas(BaseHTTPRequestHandler):
        files={};active=set();calls=[];owners={}
        def log_message(self,*args):pass
        def answer(self,status,body=b'',extra=None):
            self.send_response(status)
            for k,v in (extra or {}).items():self.send_header(k,v)
            self.send_header('Content-Length',str(len(body)));self.end_headers()
            if body:self.wfile.write(body)
        def read_body(self):
            return self.rfile.read(int(self.headers.get('Content-Length','0')))
        def do_OPTIONS(self):
            self.calls.append(('OPTIONS',self.path))
            self.answer(200,extra={'DAV':'1, 2','Allow':'OPTIONS, PROPFIND, PUT, LOCK, UNLOCK'})
        def do_PROPFIND(self):
            req=self.read_body()
            if b'lockdiscovery' in req:
                self.calls.append(('PROPFIND',self.path))
                assert self.path in self.active
                return self.answer(207,lock_xml(self.owners[self.path],path=self.path),{'Content-Type':'application/xml'})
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
            self.calls.append(('PUT',self.path,self.read_body(),self.headers.get('If')))
            self.answer(405)
        def do_LOCK(self):
            self.calls.append(('LOCK',self.path,self.headers.get('If-None-Match'),self.headers.get('Depth')))
            body=self.read_body()
            if self.path in self.files:return self.answer(412)
            self.owners[self.path]=ET.fromstring(body).findtext('{DAV:}owner/{DAV:}href')
            self.files[self.path]=b'';self.active.add(self.path)
            self.answer(201) # NAS omitted token; recover via Depth:0 PROPFIND

        def do_UNLOCK(self):
            self.calls.append(('UNLOCK',self.path,self.headers.get('Lock-Token')))
            assert self.path in self.active and self.headers.get('Lock-Token')=='<opaquelocktoken:own>'
            self.active.remove(self.path);self.answer(204)
    server=ThreadingHTTPServer(('127.0.0.1',0),Nas)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        s=sm.ManagedStorage('webdav',{'url':f'http://127.0.0.1:{server.server_port}','verify_ssl':True,'timeout':3},None)
        with s:sm.operate(s,{'action':'create','path':'ceshi.txt','empty':True,'confirm':True})
        assert Nas.files=={'/ceshi.txt':b''} and not Nas.active
        assert Nas.calls==[('PUT','/ceshi.txt',b'',None),('OPTIONS','/'),('LOCK','/ceshi.txt','*','0'),('PROPFIND','/ceshi.txt'),('PUT','/ceshi.txt',b'','(<opaquelocktoken:own>)'),('UNLOCK','/ceshi.txt','<opaquelocktoken:own>')]
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)


def lock_xml(owner,token='opaquelocktoken:own',path='/empty.txt'):
    return f'''<D:multistatus xmlns:D="DAV:"><D:response><D:href>{path}</D:href>
<D:propstat><D:prop><D:lockdiscovery><D:activelock><D:lockscope><D:exclusive/></D:lockscope>
<D:depth>0</D:depth><D:owner><D:href>{owner}</D:href></D:owner>
<D:locktoken><D:href>{token}</D:href></D:locktoken><D:lockroot><D:href>{path}</D:href></D:lockroot>
</D:activelock></D:lockdiscovery></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>
</D:response></D:multistatus>'''.encode()

def test_nas_lock_token_normalization_and_xml_fallback():
    url='https://nas.example/empty.txt'
    for value in ('opaquelocktoken:own','"opaquelocktoken:own"','  <opaquelocktoken:own>  '):
        assert fm.webdav_read._empty_lock_token(response(201,headers={'lock-token':value}),'owner',url)=='<opaquelocktoken:own>'
    assert fm.webdav_read._empty_lock_token(response(201,lock_xml('owner'),{'Lock-Token':'invalid token'}),'owner',url)=='<opaquelocktoken:own>'
    assert fm.webdav_read._empty_lock_token(response(201,lock_xml('someone-else')),'owner',url) is None
    assert fm.webdav_read._normal_lock_token('<opaquelocktoken:a> <opaquelocktoken:b>') is None
    assert fm.webdav_read._normal_lock_token('opaquelocktoken:a\r\nInjected:x') is None

def test_nas_missing_lock_token_recovered_by_exact_resource_own_marker():
    import xml.etree.ElementTree as ET
    s=storage();s.cfg['url']='https://nas.example:5006'
    calls=[]
    owner=None
    row={'path':'empty.txt','directory':False,'size':0}
    def request(method,url,**kw):
        nonlocal owner
        calls.append((method,url,kw))
        if method=='OPTIONS':return response(200,headers={'DAV':'1, 2'})
        if method=='LOCK':
            owner=ET.fromstring(kw['data']).findtext('{DAV:}owner/{DAV:}href')
            assert owner.startswith('urn:uuid:')
            return response(201) # missing header AND body
        if method=='PROPFIND':
            assert url=='https://nas.example:5006/empty.txt' and kw['headers']['Depth']=='0'
            return response(207,lock_xml(owner))
        if method=='PUT':
            assert kw['headers']['If']=='(<opaquelocktoken:own>)'
            assert kw['data']==b'';return response(201)
        if method=='UNLOCK':
            assert kw['headers']['Lock-Token']=='<opaquelocktoken:own>'
            return response(204)
        raise AssertionError(method)
    s.client.session.request.side_effect=request
    assert fm.webdav_read.dav_create_empty_with_lock(s.client.session,s.cfg,'empty.txt',Mock(return_value=row),Mock())
    assert [c[0] for c in calls]==['OPTIONS','LOCK','PROPFIND','PUT','UNLOCK']

def test_nas_missing_lock_token_other_owner_never_unlocks():
    s=storage();s.cfg['url']='https://nas.example:5006'
    s.client.session.request.side_effect=[response(200,headers={'DAV':'1,2'}),response(201),response(207,lock_xml('other-owner'))]
    row={'path':'empty.txt','directory':False,'size':0}
    with pytest.raises(core.SyncError,match='未找到本次锁令牌；目录中已出现 0 字节文件'):
        fm.webdav_read.dav_create_empty_with_lock(s.client.session,s.cfg,'empty.txt',Mock(return_value=row),Mock())
    assert [c.args[0] for c in s.client.session.request.call_args_list]==['OPTIONS','LOCK','PROPFIND']

def test_nas_missing_token_but_no_lock_and_verified_empty_is_success():
    body=b'''<D:multistatus xmlns:D="DAV:"><D:response><D:href>/empty.txt</D:href><D:propstat><D:prop>
<D:lockdiscovery/></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>'''
    s=storage();s.cfg['url']='https://nas.example:5006'
    s.client.session.request.side_effect=[response(200,headers={'DAV':'1,2'}),response(201),response(207,body)]
    row={'path':'empty.txt','directory':False,'size':0}
    assert fm.webdav_read.dav_create_empty_with_lock(s.client.session,s.cfg,'empty.txt',Mock(return_value=row),Mock())
    assert s.client.session.request.call_count==3
