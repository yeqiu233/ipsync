"""WebDAV-category NAS profiles route to real SMB/FTP storage adapters."""
from pathlib import Path
import socket,threading,time
from contextlib import contextmanager,ExitStack
import pytest
import server_storage as ss
import smb_storage as smb
import test_webui

def port_number():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));return s.getsockname()[1]

@contextmanager
def smb_server(root):
    srv=pytest.importorskip('impacket.smbserver')
    from impacket.ntlm import compute_lmhash,compute_nthash
    port=port_number()
    server=srv.SimpleSMBServer(listenAddress='127.0.0.1',listenPort=port)
    server.addShare('DATA',str(root),'IP Sync SMB fixture',readOnly='no')
    server.setSMB2Support(True)
    server.addCredential('fixture',0,compute_lmhash('fixture-password'),compute_nthash('fixture-password'))
    th=threading.Thread(target=server.start,daemon=True);th.start();time.sleep(.25)
    try:yield port
    finally:server.stop()

@contextmanager
def ftp_server(root):
    pytest.importorskip('pyftpdlib')
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import FTPServer
    class Handler(FTPHandler):pass
    auth=DummyAuthorizer();auth.add_user('fixture','fixture-password',str(root),perm='elradfmwMT')
    Handler.authorizer=auth
    server=FTPServer(('127.0.0.1',0),Handler);port=server.socket.getsockname()[1]
    th=threading.Thread(target=lambda:server.serve_forever(timeout=.15,blocking=True,handle_exit=False),daemon=True);th.start()
    try:yield port
    finally:server.close_all();th.join(timeout=2)

def make_config(protocol,port):
    return dict(label='NAS '+protocol.upper(),protocol=protocol,category='webdav',host='127.0.0.1',port=port,
                username='fixture',password='fixture-password',root='/',timeout=5,share='DATA' if protocol=='smb' else '')

def call(case,endpoint,obj):
    r=case.post(endpoint,obj)
    assert r.status_code==200,r.text
    return r.json()

@pytest.mark.parametrize('protocol',['smb','ftp'])
def test_real_protocol_files_and_category(tmp_path,protocol):
    root=tmp_path/'share';root.mkdir();(root/'sample.txt').write_bytes(b'hello')
    case=test_webui.WebTests();case.setUp()
    try:
        with ExitStack() as stack:
            port=stack.enter_context((smb_server if protocol=='smb' else ftp_server)(root))
            stack.callback(ss.clear_manual_pool,case.console,close=True)
            cfg=make_config(protocol,port)
            saved=call(case,'/api/server-connections',{'action':'save','config':cfg})
            result=call(case,'/api/server-connections',{'action':'test','id':saved['id']})
            assert (result['readable'] and result['count'] is None) if protocol=='smb' else result['count']==1
            scope={'service':'server','profile_id':saved['id']}
            def files(action,path='',**kw):return call(case,'/api/storage/files',{'action':action,**scope,'path':path,**kw})
            # Classification is metadata only, real storage remains safe server scope.
            connections=call(case,'/api/storage/files',{'action':'connections'})
            entry=next(c for c in connections['server'] if c['id']==saved['id'])
            assert entry['category']=='webdav' and entry['protocol']==protocol
            assert 'password' not in entry
            assert files('list')['entries'][0]['name']=='sample.txt'
            if protocol=='smb':
                import media_preview
                with media_preview.open_media(case.console,scope,'sample.txt','bytes=1-3') as (status,length,_,chunks,seekable):
                    assert (status,length,b''.join(chunks),seekable)==(206,3,b'ell',True)
            files('create','empty.txt',empty=True,confirm=True)
            assert (root/'empty.txt').read_bytes()==b''
            read=files('read','empty.txt')
            files('save','empty.txt',version=read['version'],encoding='utf-8',text='hello NAS',confirm=True)
            assert (root/'empty.txt').read_bytes()==b'hello NAS'
            st=files('stat','empty.txt',native_move=True)
            files('move','empty.txt',target='测试.txt',version=st['version'],confirm=True)
            assert (root/'测试.txt').read_bytes()==b'hello NAS'
            st=files('stat','测试.txt',native_move=True)
            files('delete','测试.txt',version=st['version'],confirm=True)
            assert not (root/'测试.txt').exists()
            files('mkdir','folder',confirm=True)
            assert (root/'folder').is_dir()
    finally:case.doCleanups()

def test_validation_and_path_safety():
    c=ss.validate(make_config('smb',445),{})
    assert c['share']=='DATA' and c['category']=='webdav'
    for key,bad in [('share','../other'),('root','/../other'),('root','/file:ads'),('share','IPC$')]:
        with pytest.raises(ss.core.SyncError):ss.validate({**c,key:bad},{})
    for name in ('..','test:ads','CON.txt','trailing.','a\\b'):
        assert not smb.component(name)
    with pytest.raises(ss.core.SyncError):ss.validate({**c,'category':'server'},{})
