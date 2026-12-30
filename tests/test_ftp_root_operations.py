"""Real FTP and explicit FTPS; NAS-like handler rejects absolute mutation operands."""
import ssl
import subprocess
import threading
from contextlib import contextmanager
import pytest
import test_webui
from test_nas_protocols import make_config, call
import server_storage as ss

@contextmanager
def relative_server(root,protocol,cert=None,key=None):
    pytest.importorskip('pyftpdlib')
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler, TLS_FTPHandler
    from pyftpdlib.servers import FTPServer
    base=TLS_FTPHandler if protocol=='ftps' else FTPHandler
    class Handler(base):
        def pre_process_command(self,line,cmd,arg):
            if cmd in ('STOR','MKD','DELE','RMD','RNFR','RNTO') and arg.startswith('/'):
                self.respond('550 Use a relative operand inside the current folder.')
                return
            if cmd=='RNTO' and arg.startswith('ipsync-delete-temp-'):
                self.respond('550 Recursive delete must not rename the source.')
                return
            return super().pre_process_command(line,cmd,arg)
    auth=DummyAuthorizer();auth.add_user('fixture','fixture-password',str(root),perm='elradfmwMT')
    Handler.authorizer=auth
    if protocol=='ftps':
        Handler.certfile=str(cert);Handler.keyfile=str(key)
        Handler.tls_control_required=True;Handler.tls_data_required=True
    srv=FTPServer(('127.0.0.1',0),Handler);port=srv.socket.getsockname()[1]
    th=threading.Thread(target=lambda:srv.serve_forever(timeout=.15,blocking=True,handle_exit=False),daemon=True);th.start()
    try:yield port
    finally:srv.close_all();th.join(timeout=2)

@pytest.mark.parametrize('protocol',['ftp','ftps'])
def test_root_and_nested_create_delete(tmp_path,monkeypatch,protocol):
    root=tmp_path/'root';root.mkdir()
    cert=tmp_path/'cert.pem';key=tmp_path/'key.pem'
    if protocol=='ftps':
        pytest.importorskip('OpenSSL')
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
        default_context=ssl.create_default_context
        monkeypatch.setattr(ss.ssl,'create_default_context',lambda:default_context(cafile=str(cert)))
    case=test_webui.WebTests();case.setUp()
    try:
        with relative_server(root,protocol,cert,key) as port:
            try:
                cfg=make_config(protocol,port)
                saved=call(case,'/api/server-connections',{'action':'save','config':cfg})
                assert call(case,'/api/server-connections',{'action':'test','id':saved['id']})['ok']
                ep={'service':'server','profile_id':saved['id']}
                def files(action,path='',**kw):return call(case,'/api/storage/files',{'action':action,**ep,'path':path,**kw})
                for folder in ('','dir/'):
                    if folder:files('mkdir',folder.rstrip('/'),confirm=True)
                    p=folder+'空文件.txt';files('create',p,empty=True,confirm=True)
                    assert (root/p).read_bytes()==b''
                    st=files('stat',p,native_move=True)
                    files('delete',p,version=st['version'],confirm=True)
                    assert not (root/p).exists()
                    p=folder+'nested';files('mkdir',p,confirm=True)
                    files('create',p+'/child.txt',empty=True,confirm=True)
                    st=files('stat',p,directory=True,stream_tree=True)
                    files('delete',p,directory=True,version=st['version'],confirm=True)
                    assert not (root/p).exists()
                # Recover the user's old leftover directory by explicitly deleting it.
                old=root/'ipsync-delete-temp-1234';old.mkdir();(old/'saved.txt').write_text('old')
                st=files('stat',old.name,directory=True,stream_tree=True)
                files('delete',old.name,directory=True,version=st['version'],confirm=True)
                assert not old.exists()
                assert not any(p.name.startswith('ipsync-delete-temp-') for p in root.iterdir())
            finally:ss.clear_manual_pool(case.console,close=True)
    finally:case.doCleanups()
