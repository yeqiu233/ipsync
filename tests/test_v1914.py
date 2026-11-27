"""Office opening diagnostics; exercise the real HTTP capability route with mock storage."""
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import requests
import editor_bridge as eb
from webui import Console, make_handler
from test_v192 import Store


def test_office_diagnostics_http(tmp_path):
    console=Console(Path(__file__).resolve().parents[1]/'config.yaml',tmp_path)
    store=Store();cfg={'url':'https://dav.example','max_download_mb':20}
    server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(server.server_port)
    def post(obj):
        r=requests.post(url+'/api/editors',json=obj,auth=('admin','test-password-long'),headers={'X-Sync-Console':'1'},timeout=5);r.raise_for_status();return r.json()
    try:
        with patch.object(eb.sm,'saved',return_value=cfg),patch.object(eb.sm,'ManagedStorage',return_value=store):
            secret='long-test-secret-1234'
            post({'action':'configure','office_url':'https://docs.example','sync_url':'https://sync.example','secret':secret})
            t=post({'action':'start','kind':'office','service':'webdav','path':'b.xlsx'})['session']
            def diag(): return post({'action':'status','session':t})['office_diagnostics']
            assert diag()=={}
            config=post({'action':'office_config','session':t})['config']
            r=requests.get(url+'/api/editor-office/file/'+t,timeout=5);assert r.status_code==200 and r.content==b'office'
            assert diag()['file_requests']==1 and '读取成功' in diag()['file_result']
            obj={'key':config['document']['key'],'status':1}
            r=requests.post(url+'/api/editor-office/callback/'+t,json=obj,headers={'Authorization':'Bearer '+eb.sign({'payload':obj},secret)},timeout=5)
            assert r.json()=={'error':0} and diag()['callback_requests']==1 and '签名通过' in diag()['callback_result']
            r=requests.post(url+'/api/editor-office/callback/'+t,json=obj,headers={'Authorization':'Bearer invalid'},timeout=5)
            assert r.json()=={'error':1} and '签名校验失败' in diag()['callback_result']
            store.files['b.xlsx']=b'changed'
            r=requests.get(url+'/api/editor-office/file/'+t,timeout=5);assert r.status_code==400
            assert diag()['file_requests']==2 and '读取失败' in diag()['file_result']
            assert secret not in str(diag()) and t not in str(diag()) and store.writes==0
    finally:
        server.shutdown();server.server_close();thread.join()
