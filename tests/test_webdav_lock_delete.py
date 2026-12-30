"""RFC 2518 lock-null NAS deletion: require scoped explicit unlock consent."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
import xml.etree.ElementTree as ET
from unittest.mock import Mock,patch
from urllib.parse import quote
import pytest
import storage_manager as sm
import webdav_read as rd
import main as core

class LockNullNas(BaseHTTPRequestHandler):
    path_name='/'+quote('测试.txt')
    def log_message(self,*args):pass
    def answer(self,status,body=b'',extra=None):
        self.send_response(status)
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.send_header('Content-Length',str(len(body)));self.end_headers()
        if body:self.wfile.write(body)
    def do_PROPFIND(self):
        req=self.rfile.read(int(self.headers.get('Content-Length',0)))
        assert self.path==self.path_name
        if not self.server.exists:return self.answer(404)
        root=ET.Element('{DAV:}multistatus');r=ET.SubElement(root,'{DAV:}response')
        ET.SubElement(r,'{DAV:}href').text=self.path
        ps=ET.SubElement(r,'{DAV:}propstat');prop=ET.SubElement(ps,'{DAV:}prop')
        ET.SubElement(prop,'{DAV:}resourcetype')
        ET.SubElement(prop,'{DAV:}getcontentlength').text='0'
        if b'lockdiscovery' in req:
            d=ET.SubElement(prop,'{DAV:}lockdiscovery')
            if self.server.locked:
                lock=ET.SubElement(d,'{DAV:}activelock')
                ET.SubElement(ET.SubElement(lock,'{DAV:}lockscope'),'{DAV:}exclusive')
                ET.SubElement(lock,'{DAV:}depth').text='0'
                ET.SubElement(ET.SubElement(lock,'{DAV:}lockroot'),'{DAV:}href').text=self.path
                ET.SubElement(ET.SubElement(lock,'{DAV:}locktoken'),'{DAV:}href').text='opaquelocktoken:fixture'
        ET.SubElement(ps,'{DAV:}status').text='HTTP/1.1 200 OK'
        self.answer(207,ET.tostring(root),{'Content-Type':'application/xml'})
    def do_DELETE(self):
        self.server.writes.append(('DELETE',self.path))
        if self.server.locked:return self.answer(405)
        self.server.exists=False;self.answer(204)
    def do_UNLOCK(self):
        self.server.writes.append(('UNLOCK',self.path))
        assert self.path==self.path_name and self.headers.get('Lock-Token')=='<opaquelocktoken:fixture>'
        self.server.locked=False;self.server.exists=False # lock-null resource disappears
        self.answer(204)

def test_real_http_lock_null_requires_consent_and_disappears_after_unlock():
    server=ThreadingHTTPServer(('127.0.0.1',0),LockNullNas)
    server.exists=server.locked=True;server.writes=[]
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    s=sm.ManagedStorage('webdav',{'url':f'http://127.0.0.1:{server.server_port}','timeout':5,'verify_ssl':True},None)
    stat={'action':'stat','path':'测试.txt','manual_dav':True,'delete_check':True}
    try:
        with s:
            v=sm.operate(s,stat)['version']
            delete={'action':'delete','path':'测试.txt','version':v,'confirm':True}
            with pytest.raises(core.SyncError,match='空文件存在单独写锁'):
                sm.operate(s,delete)
            assert server.exists and server.locked
            assert server.writes==[('DELETE',LockNullNas.path_name)]
            check=sm.operate(s,{**stat,'unlock_delete_check':True})
            assert check['version']==v and 'unlock_version' in check
            with pytest.raises(core.SyncError,match='写锁已变化'):
                sm.operate(s,{**delete,'allow_unlock_delete':True,'unlock_version':'wrong'})
            assert server.locked
            assert sm.operate(s,{**delete,'allow_unlock_delete':True,'unlock_version':check['unlock_version']})=={'ok':True}
            assert not server.exists and not server.locked
            assert server.writes==[('DELETE',LockNullNas.path_name),('UNLOCK',LockNullNas.path_name)]
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)

def test_nonempty_405_reports_method_support_and_never_unlocks():
    s=Mock(kind='webdav',cfg={'url':'https://nas.example','timeout':5,'verify_ssl':True})
    snap={'version':'dav-manual:v','size':10,'etag':None,'last_modified':None}
    resp=Mock(status_code=405);resp.__enter__=Mock(return_value=resp);resp.__exit__=Mock(return_value=False)
    s.client.session.request.return_value=resp
    with patch.object(sm,'dav_manual_snapshot',return_value=snap),patch.object(sm,'dav_delete_entry',return_value={'directory':False,'size':10}),patch.object(rd,'dav_delete_lock_info') as lock,patch.object(rd,'dav_delete_methods',return_value='服务端未声明允许 DELETE'):
        with pytest.raises(core.SyncError,match='未声明允许 DELETE'):
            sm.dav_delete_file(s,'x.txt',{'confirm':True,'version':snap['version']})
    lock.assert_not_called()
    assert s.client.session.request.call_count==1

def test_405_but_already_removed_is_success_no_retry():
    s=Mock(kind='webdav',cfg={'url':'https://nas.example','timeout':5,'verify_ssl':True})
    snap={'version':'dav-manual:v','size':0,'etag':None,'last_modified':None}
    resp=Mock(status_code=405);resp.__enter__=Mock(return_value=resp);resp.__exit__=Mock(return_value=False)
    s.client.session.request.return_value=resp
    with patch.object(sm,'dav_manual_snapshot',return_value=snap),patch.object(sm,'dav_delete_entry',return_value=None),patch.object(rd,'dav_delete_lock_info') as lock:
        assert sm.dav_delete_file(s,'x.txt',{'confirm':True,'version':snap['version']})=={'ok':True}
    lock.assert_not_called()
    assert s.client.session.request.call_count==1


def test_unknown_size_cannot_be_treated_as_empty_for_unlock():
    s=Mock(kind='webdav',cfg={'url':'https://nas.example','timeout':5,'verify_ssl':True})
    snap={'version':'dav-manual:v','size':None,'etag':None,'last_modified':None}
    resp=Mock(status_code=405);resp.__enter__=Mock(return_value=resp);resp.__exit__=Mock(return_value=False)
    s.client.session.request.return_value=resp
    with patch.object(sm,'dav_manual_snapshot',return_value=snap),patch.object(sm,'dav_delete_entry',return_value={'directory':False}),patch.object(rd,'dav_delete_lock_info') as lock,patch.object(rd,'dav_delete_methods',return_value='服务端未声明允许 DELETE'):
        with pytest.raises(core.SyncError,match='未确认可单独解除'):
            sm.dav_delete_file(s,'unknown.txt',{'confirm':True,'version':snap['version']})
        with pytest.raises(core.SyncError,match='仅允许确认后解除'):
            sm.dav_delete_file(s,'unknown.txt',{'confirm':True,'version':snap['version'],'allow_unlock_delete':True})
        with pytest.raises(core.SyncError,match='仅允许单独确认空文件'):
            sm.operate(s,{'action':'stat','path':'unknown.txt','manual_dav':True,'delete_check':True,'unlock_delete_check':True})
    lock.assert_not_called()
