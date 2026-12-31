import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from http.server import ThreadingHTTPServer

import requests
import netdisk as nd
import netdisk_auth as auth

PNG=b'\x89PNG\r\n\x1a\nmock-image'


class Resp:
    def __init__(self,url,body=b'',status=200,headers=None):
        self.url=url;self.raw=body if isinstance(body,bytes) else json.dumps(body).encode()
        self.status_code=status;self.headers=headers or {}
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def iter_content(self,n):yield self.raw


class ProviderTests(unittest.TestCase):
    def test_quark(self):
        provider='quark';f=auth.Flow(provider,'owner',None);self.addCleanup(f.close)
        calls=[];count=0
        def service(method,url,**kw):
            nonlocal count
            calls.append((method,url,kw))
            self.assertIn(auth.urlsplit(url).hostname,auth.HOSTS[provider])
            self.assertFalse(kw['allow_redirects'])
            if url.endswith('/getTokenForQrcodeLogin'):return Resp(url,{'status':2000000,'data':{'members':{'token':'challenge'}}})
            if url.endswith('/getServiceTicketByQrcodeToken'):
                count+=1
                return Resp(url,{'status':50004001} if count==1 else {'status':2000000,'data':{'members':{'service_ticket':'approved-ticket'}}})
            if url.endswith('/account/info'):
                self.assertEqual(kw['params']['st'],'approved-ticket')
                f.s.cookies.set('__pus','secret-session',domain='.quark.cn',path='/',secure=True)
                return Resp(url,status=302,headers={'Location':'https://pan.quark.cn/'})
            return Resp(url,b'<html>login</html>')
        def verify_request(client,method,action,**kw):
            self.assertEqual(method,'GET');self.assertIn('secret-session',client.cfg['credential'])
            return {'data':{'list':[]}}
        with patch.object(f.s,'request',side_effect=service),patch.object(nd.Client,provider,verify_request):
            f.start();self.assertEqual(f.state,'waiting')
            self.assertIn('qr_content',f.public(True));self.assertNotIn('secret-session',str(f.public(True)))
            f.poll();self.assertEqual(f.state,'waiting');f.poll();self.assertEqual(f.state,'ready')
            self.assertIn('secret-session',f.credential);self.assertNotIn('secret-session',str(f.public(True)))
            self.assertNotIn('qr_content',f.public(True))
        self.assertTrue(all('access_token' not in (one[2].get('params') or {}) for one in calls))

    def test_tianyi_password_flow_ciphertext_only(self):
        f=auth.Flow('tianyi','owner',None);self.addCleanup(f.close);calls=[]
        def service(method,url,**kw):
            calls.append((method,url,kw))
            if url.endswith('/loginUrl.action'):
                return Resp(url,status=302,headers={'Location':'https://open.e.189.cn/api/logbox/separate/web/index.html?appId=cloud&lt=L&reqId=R'})
            if url.endswith('/appConf.do'):return Resp(url,{'result':0,'data':{'appKey':'cloud','reqId':'R','returnUrl':'https://cloud.189.cn/main.action','paramId':'P','clientType':1,'isOauth2':False}})
            if url.endswith('/encryptConf.do'):return Resp(url,{'result':0,'data':{'pubKey':'M'*216,'pre':'{RSA}'}})
            if url.endswith('/loginSubmit.do'):
                self.assertEqual(kw['data']['userName'],'{RSA}'+'ab'*128)
                self.assertEqual(kw['data']['epd'],'{RSA}'+'cd'*128)
                self.assertEqual(kw['data']['isOauth2'],'false')
                self.assertEqual(kw['data']['returnUrl'],'https://cloud.189.cn/main.action')
                f.s.cookies.set('SSON','secret-session',domain='cloud.189.cn',path='/',secure=True)
                return Resp(url,{'result':0})
            return Resp(url,b'html')
        with patch.object(f.s,'request',side_effect=service),patch.object(nd.Client,'tianyi',return_value={'fileListAO':{}}):
            f.start_password();self.assertEqual(f.public(True)['status'],'password')
            self.assertEqual(f.public(True)['public_key'],'M'*216)
            with self.assertRaises(nd.core.SyncError):f.submit_password({'username_cipher':'plain','password_cipher':'text'})
            f.submit_password({'username_cipher':'ab'*128,'password_cipher':'cd'*128})
            self.assertEqual(f.state,'ready');self.assertNotIn('secret-session',str(f.public(True)))
            self.assertNotIn('public_key',f.public(True))
            self.assertIn('secret-session',f.credential)

    def test_redirect_and_invalid_content_fail_closed(self):
        f=auth.Flow('quark','owner',None);self.addCleanup(f.close)
        for target in ('http://pan.quark.cn/','https://pan.quark.cn.evil.test/','https://127.0.0.1/','https://user@pan.quark.cn/','https://pan.quark.cn:444/'):
            with patch.object(f.s,'request',return_value=Resp('https://pan.quark.cn/',status=302,headers={'Location':target})) as request:
                with self.assertRaisesRegex(nd.core.SyncError,'不受信任'):f.fetch('GET','https://pan.quark.cn/',follow=True)
                self.assertEqual(request.call_count,1)
        with self.assertRaises(nd.core.SyncError):auth.image_type(b'<svg>side effect</svg>')
        with self.assertRaises(nd.core.SyncError):auth.json_response(b'alert("bad")')
        self.assertEqual(auth.json_response(b'callback({"errno":0});'),{'errno':0})


def fake_start(f):
    f.state='waiting';f.image=('image/png',PNG)
def fake_poll(f):
    f.state='ready';f.credential='__pus=secret-session';f.image=None


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.console=SimpleNamespace(data=Path(self.tmp.name),lock=threading.RLock(),file_write_lock=threading.RLock(),stop=threading.Event())
        self.addCleanup(self.console.stop.set);self.login=auth.Logins(self.console)
    def test_removed_qr_methods_make_no_provider_requests(self):
        with patch.object(auth.Flow,'start') as start,patch.object(auth.requests.Session,'request') as request:
            for provider in ('baidu','tianyi'):
                with self.assertRaisesRegex(nd.core.SyncError,'不支持扫码登录'):
                    self.login.handle('owner1',{'action':'auth_start','provider':provider})
            start.assert_not_called();request.assert_not_called()
        self.assertEqual(self.login.flows,{})

    def test_tianyi_remember_after_verified_save_and_migrate(self):
        def start(f):f.state='password'
        def submit(f,request):
            self.assertNotIn('login_credentials',request)
            f.state='ready';f.credential='SSON=verified-session'
        pair={'login_username':'test-account','login_password':' sample password '}
        with patch.object(auth.Flow,'start_password',start),patch.object(auth.Flow,'submit_password',submit):
            info=self.login.handle('owner1',{'action':'auth_password_start','provider':'tianyi'})
            sid=info['auth_id'];save={'action':'save','auth_id':sid,'config':{'provider':'tianyi','label':'天翼','root':'-11'},'login_credentials':pair}
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner1',save)
            self.login.handle('owner1',{'action':'auth_password','auth_id':sid,'username_cipher':'ab'*128,'password_cipher':'cd'*128})
            self.assertEqual(nd.records(self.console),{})
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner2',save)
            result=self.login.handle('owner1',save)
            ident=result['entry']['id']
            self.assertTrue(result['entry']['has_login'])
            self.assertNotIn(pair['login_password'],str(result))
            self.assertNotIn(pair['login_username'],str(nd.connections(self.console)))
            self.assertEqual(nd.manage(self.console,{'action':'reveal_credentials','id':ident,'kind':'account','confirm':True})['fields'],pair)
            with self.assertRaises(nd.core.SyncError):nd.manage(self.console,{'action':'reveal_credentials','id':ident,'kind':'account'})
            full=nd.migration_export(self.console,True);redacted=nd.migration_export(self.console,False)
            self.assertEqual(full['entries'][ident]['login_password'],pair['login_password'])
            self.assertNotIn('login_password',redacted['entries'][ident]);self.assertNotIn('login_username',redacted['entries'][ident])
            with tempfile.TemporaryDirectory() as d:
                target=SimpleNamespace(data=Path(d),lock=threading.RLock(),file_write_lock=threading.RLock())
                restored,missing=nd.migration_prepare(target,full,True)
                self.assertEqual(missing,0);self.assertEqual(restored[ident]['login_username'],pair['login_username'])
                self.assertEqual(restored[ident]['login_password'],pair['login_password'])
                stripped,_=nd.migration_prepare(target,full,False);self.assertNotIn('login_password',stripped[ident])
                nd.persist(target,restored)
                nd.manage(target,{'action':'save','id':ident,'config':{'label':'renamed'}})
                self.assertEqual(nd.saved(target,ident)['login_password'],pair['login_password'])
                nd.manage(target,{'action':'save','id':ident,'config':{'credential':'SSON=other-account',**pair}})
                self.assertNotIn('login_password',nd.saved(target,ident))

    def test_ownership_expiration_cancellation_and_consumption(self):
        with patch.object(auth.Flow,'start',fake_start),patch.object(auth.Flow,'poll',fake_poll):
            started=self.login.handle('owner1',{'action':'auth_start','provider':'quark'})
            sid=started['auth_id'];self.assertEqual(self.login.image('owner1',sid),('image/png',PNG))
            for owner in ('','owner2'):
                with self.assertRaises(nd.core.SyncError):self.login.image(owner,sid)
                with self.assertRaises(nd.core.SyncError):self.login.handle(owner,{'action':'auth_poll','auth_id':sid})
            cfg={'provider':'quark','label':'夸克','root':'0'}
            save={'action':'save','auth_id':sid,'config':cfg}
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner1',save)
            confirmed=self.login.handle('owner1',{'action':'auth_poll','auth_id':sid})
            self.assertEqual(confirmed['status'],'ready');self.assertNotIn('secret',str(confirmed))
            self.assertFalse(nd.records(self.console))
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner1',{**save,'config':{**cfg,'provider':'tianyi'}})
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner2',save)
            result=self.login.handle('owner1',save)
            self.assertTrue(result['entry']['has_credential']);self.assertNotIn('secret-session',str(result))
            self.assertEqual(nd.saved(self.console,result['entry']['id'])['credential'],'__pus=secret-session')
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner1',save)
            s=self.login.handle('owner1',{'action':'auth_start','provider':'quark'})['auth_id']
            self.login.handle('owner1',{'action':'auth_cancel','auth_id':s})
            with self.assertRaises(nd.core.SyncError):self.login.image('owner1',s)
            s=self.login.handle('owner1',{'action':'auth_start','provider':'quark'})['auth_id']
            self.login.flows[s].expires=time.monotonic()-1
            with self.assertRaises(nd.core.SyncError):self.login.handle('owner1',{'action':'auth_poll','auth_id':s})
            self.assertNotIn(s,self.login.flows)
            s=self.login.handle('owner1',{'action':'auth_start','provider':'quark'})['auth_id']
            self.login.revoke('owner1')
            self.assertNotIn(s,self.login.flows)


class HTTPTests(unittest.TestCase):
    def test_real_session_and_login_api(self):
        import webui,yaml
        with tempfile.TemporaryDirectory() as d:
            data=Path(d);config=yaml.safe_load((Path(__file__).resolve().parents[1]/'config.yaml').read_text())
            config['tasks']=[];config['dns_tasks']=[]
            src=data/'config.yaml';src.write_text(yaml.safe_dump(config))
            console=webui.Console(src,data)
            server=ThreadingHTTPServer(('127.0.0.1',0),webui.make_handler(console,'admin','test-password-long'))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            base='http://127.0.0.1:'+str(server.server_port)
            def login(s):
                s.trust_env=False;s.headers['X-Sync-Console']='1'
                self.assertEqual(s.post(base+'/api/login',json={'username':'admin','password':'test-password-long'}).status_code,200)
            try:
                with requests.Session() as s,requests.Session() as other,patch.object(auth.Flow,'start',fake_start),patch.object(auth.Flow,'poll',fake_poll):
                    login(s);login(other)
                    start=s.post(base+'/api/netdisk',json={'action':'auth_start','provider':'quark'})
                    self.assertEqual(start.status_code,200,start.text)
                    info=start.json();qr=base+info['image_url']
                    self.assertEqual(s.get(qr).content,PNG)
                    self.assertEqual(s.get(qr,headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
                    self.assertEqual(other.get(qr).status_code,404)
                    poll={'action':'auth_poll','auth_id':info['auth_id']}
                    self.assertEqual(other.post(base+'/api/netdisk',json=poll).status_code,400)
                    r=s.post(base+'/api/netdisk',json=poll);self.assertEqual(r.json()['status'],'ready');self.assertNotIn('secret-session',r.text)
                    save=s.post(base+'/api/netdisk',json={'action':'save','auth_id':info['auth_id'],'config':{'provider':'quark','label':'Q','root':'0'}})
                    self.assertEqual(save.status_code,200,save.text);self.assertNotIn('secret-session',save.text)
                    self.assertEqual(nd.saved(console,save.json()['entry']['id'])['credential'],'__pus=secret-session')
                    self.assertEqual(s.get(qr).status_code,404)
            finally:console.stop.set();server.shutdown();server.server_close()


if __name__=='__main__':unittest.main()
