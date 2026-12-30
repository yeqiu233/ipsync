"""Authenticated NAS root listing, with real SMB2 file operations and mount safety."""
import socket
import threading
import time
from contextlib import contextmanager
import pytest
import test_webui
from test_nas_protocols import make_config,call
import server_storage as ss

@contextmanager
def server(root):
    smbserver=pytest.importorskip('impacket.smbserver')
    from impacket.ntlm import compute_lmhash,compute_nthash
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    srv=smbserver.SimpleSMBServer(listenAddress='127.0.0.1',listenPort=port)
    for name in ('DATA','MEDIA','SECRET$'):
        path=root/name;path.mkdir();srv.addShare(name,str(path),name,readOnly='no')
    srv.setSMB2Support(True)
    srv.addCredential('fixture',0,compute_lmhash('fixture-password'),compute_nthash('fixture-password'))
    th=threading.Thread(target=srv.start,daemon=True);th.start();time.sleep(.3)
    try:yield port
    finally:srv.stop()

def test_root_share_list_and_operations(tmp_path):
    case=test_webui.WebTests();case.setUp()
    try:
        with server(tmp_path) as port:
            try:
                (tmp_path/'DATA'/'sample.txt').write_bytes(b'hello')
                conf={**make_config('smb',port),'share':''}
                saved=call(case,'/api/server-connections',{'action':'save','config':conf})
                assert call(case,'/api/server-connections',{'action':'test','id':saved['id']})=={'ok':True,'count':2,'share_list':True,'readable':True,'fingerprint':''}
                ep={'service':'server','profile_id':saved['id']}
                def files(action,path='',**kw):return call(case,'/api/storage/files',{'action':action,**ep,'path':path,**kw})
                root=files('list')['entries']
                assert {e['name'] for e in root}=={'DATA','MEDIA'}
                assert all(e['directory'] and e['share_root'] for e in root)
                assert files('list','DATA')['entries'][0]['name']=='sample.txt'
                assert files('list','MEDIA')['entries']==[]
                for action,kw in [('mkdir',{'path':'new-share','confirm':True}),('list',{'path':'SECRET$'}),('workspace_delete_plan',{'items':[{'path':'DATA','directory':True}],'permanent':True}),('delete',{'path':'DATA','directory':True,'confirm':True,'version':'bad'})]:
                    r=case.post('/api/storage/files',{'action':action,**ep,**kw})
                    assert r.status_code==400,r.text
                assert (tmp_path/'DATA'/'sample.txt').read_bytes()==b'hello'
                files('create','DATA/empty.txt',empty=True,confirm=True)
                assert (tmp_path/'DATA'/'empty.txt').stat().st_size==0
                read=files('read','DATA/empty.txt')
                files('save','DATA/empty.txt',version=read['version'],encoding='utf-8',text='hello NAS',confirm=True)
                st=files('stat','DATA/empty.txt',native_move=True)
                files('move','DATA/empty.txt',target='DATA/测试.txt',version=st['version'],confirm=True)
                assert (tmp_path/'DATA'/'测试.txt').read_bytes()==b'hello NAS'
                st=files('stat','DATA/测试.txt',native_move=True)
                files('delete','DATA/测试.txt',version=st['version'],confirm=True)
                assert not (tmp_path/'DATA'/'测试.txt').exists()
                files('mkdir','MEDIA/folder',confirm=True)
                assert (tmp_path/'MEDIA'/'folder').is_dir()
                # Cross-share move uses a verified relay and recoverable source, not SetInfo on the wrong tree.
                st=files('stat','DATA/sample.txt',native_move=True)
                r=files('move','DATA/sample.txt',target='MEDIA/sample.txt',version=st['version'],confirm=True)
                assert (tmp_path/'MEDIA'/'sample.txt').read_bytes()==b'hello'
                assert not (tmp_path/'DATA'/'sample.txt').exists()
                assert (tmp_path/r['recovery_path']).read_bytes()==b'hello'
            finally:ss.clear_manual_pool(case.console,close=True)
    finally:case.doCleanups()
