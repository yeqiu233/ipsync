import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import netdisk as nd

class Response:
    def __init__(self,value,status=200,cookies=None,headers=None):
        self.raw=value if isinstance(value,bytes) else json.dumps(value).encode()
        self.status_code=status;self.cookies=cookies or {};self.headers=headers or {}
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def iter_content(self,n):
        for a in range(0,len(self.raw),n):yield self.raw[a:a+n]

class NetdiskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.console=SimpleNamespace(data=Path(self.tmp.name),lock=threading.RLock(),file_write_lock=threading.RLock())
    def save(self,provider,root=None,credential=None,**extra):
        cfg={'provider':provider,'root':root or nd.ROOTS[provider],'label':provider,
             'credential':credential or ('access-secret' if provider=='baidu' else '__session=secret; other=value'),**extra}
        return nd.manage(self.console,{'action':'save','config':cfg})['entry']['id']
    def call(self,ident,action,**kw):
        return nd.manage(self.console,dict(id=ident,action=action,**kw))
    def test_connection_secret_redaction_and_edit(self):
        ident=self.save('baidu',root='/apps/test',refresh_token='refresh-secret',client_secret='app-secret',client_id='key')
        public=nd.manage(self.console,{'action':'connections'})
        self.assertNotIn('access-secret',str(public));self.assertNotIn('refresh-secret',str(public));self.assertNotIn('app-secret',str(public))
        self.assertTrue(public['entries'][0]['has_credential'])
        self.call(ident,'save',config={'provider':'baidu','label':'new','credential':'','root':'/apps/test'})
        self.assertEqual(nd.saved(self.console,ident)['credential'],'access-secret')
        with self.assertRaises(nd.core.SyncError):self.call(ident,'save',config={'provider':'quark','credential':'__s=x'})
        with self.assertRaises(nd.core.SyncError):self.call(ident,'remove_connection')
        self.call(ident,'remove_connection',confirm=True)
        self.assertFalse(nd.connections(self.console))
    def test_baidu_root_list_create_rename_move_delete(self):
        ident=self.save('baidu',root='/apps/test')
        calls=[]
        def file(name,fsid,directory,path='/apps/test'):
            return {'server_filename':name,'path':path+'/'+name,'fs_id':fsid,'isdir':int(directory),'size':0 if directory else 3,'server_mtime':1700000000}
        def request(method,url,**kw):
            calls.append((method,url,kw))
            self.assertEqual(kw['params']['access_token'],'access-secret')
            self.assertFalse(kw['allow_redirects'])
            params=kw['params']
            if params['method']=='list':
                return Response({'errno':0,'list':[file('a.txt',123,False),file('dest',456,True)] if params['dir']=='/apps/test' else []})
            return Response({'errno':0,'info':[{'errno':0}]})
        with patch.object(nd.requests.Session,'request',side_effect=request):
            rows=self.call(ident,'list',path='')['entries']
            self.assertEqual({x['name'] for x in rows},{'a.txt','dest'})
            self.call(ident,'mkdir',path='new',confirm=True)
            self.assertEqual(calls[-1][2]['data']['path'],'/apps/test/new')
            self.assertEqual(calls[-1][2]['data']['rtype'],0)
            self.call(ident,'rename',path='a.txt',item_id='123',target='b.txt',confirm=True)
            self.assertEqual(json.loads(calls[-1][2]['data']['filelist']),[{'path':'/apps/test/a.txt','newname':'b.txt'}])
            self.call(ident,'move',path='a.txt',item_id='123',target='dest/a.txt',confirm=True)
            self.assertEqual(json.loads(calls[-1][2]['data']['filelist'])[0]['dest'],'/apps/test/dest')
            self.call(ident,'delete',path='a.txt',item_id='123',confirm=True)
            self.assertEqual(json.loads(calls[-1][2]['data']['filelist']),['/apps/test/a.txt'])
            n=len(calls)
            for changes in ({'confirm':False},{'item_id':'999'},{'path':'../outside'}):
                with self.assertRaises(nd.core.SyncError):self.call(ident,'delete',**({'path':'a.txt','item_id':'123','confirm':True}|changes))
            self.assertTrue(all(x[2]['params']['method']=='list' for x in calls[n:]))
            with self.assertRaisesRegex(nd.core.SyncError,'目标已存在'):self.call(ident,'mkdir',path='DEST',confirm=True)
    def test_tianyi_file_management_uses_native_ids_and_cookie(self):
        ident=self.save('tianyi',root='-11')
        calls=[]
        def request(method,url,**kw):
            calls.append((method,url,kw))
            self.assertIn('__session=secret',kw['headers']['Cookie'])
            if 'listFiles' in url:
                d=kw['params']['folderId']
                folders=[{'id':'456','name':'dest','lastOpTime':'2026-12-01 00:00:00'}] if d=='-11' else []
                files=[{'id':'123','name':'a.txt','size':3,'lastOpTime':'2026-12-01 00:00:00'}] if d=='-11' else []
                return Response({'res_code':0,'fileListAO':{'count':len(folders)+len(files),'folderList':folders,'fileList':files}})
            return Response({'res_code':0})
        with patch.object(nd.requests.Session,'request',side_effect=request):
            self.assertEqual(len(self.call(ident,'list',path='')['entries']),2)
            self.call(ident,'mkdir',path='new',confirm=True);self.assertTrue(calls[-1][1].endswith('createFolder.action'))
            self.assertEqual(calls[-1][2]['data']['parentFolderId'],'-11')
            self.call(ident,'rename',path='dest',item_id='456',target='renamed',confirm=True)
            self.assertTrue(calls[-1][1].endswith('renameFolder.action'))
            self.assertEqual(calls[-1][2]['data']['folderId'],'456')
            self.call(ident,'move',path='a.txt',item_id='123',target='dest/a.txt',confirm=True)
            self.assertEqual(calls[-1][2]['data']['targetFolderId'],'456')
            self.call(ident,'delete',path='a.txt',item_id='123',confirm=True)
            self.assertEqual(calls[-1][2]['data']['type'],'DELETE')
            self.assertEqual(json.loads(calls[-1][2]['data']['taskInfos'])[0]['fileId'],'123')
    def test_quark_cookie_rotation_and_native_actions(self):
        ident=self.save('quark',root='0')
        calls=[]
        def request(method,url,**kw):
            calls.append((method,url,kw))
            self.assertIn('__session=secret',kw['headers']['Cookie'])
            if url.endswith('/file/sort'):
                items=[{'fid':'f1','file_name':'a.txt','file':True,'size':3,'updated_at':1700000000000},{'fid':'f2','file_name':'dest','file':False,'size':0,'updated_at':1700000000000}] if kw['params']['pdir_fid']=='0' else []
                return Response({'status':200,'code':0,'data':{'list':items},'metadata':{'_total':len(items)}},cookies={'__puus':'rotated'})
            return Response({'status':200,'code':0,'data':{}})
        with patch.object(nd.requests.Session,'request',side_effect=request):
            self.assertEqual(len(self.call(ident,'list',path='')['entries']),2)
            self.assertIn('__puus=rotated',nd.saved(self.console,ident)['credential'])
            self.call(ident,'mkdir',path='new',confirm=True);self.assertTrue(calls[-1][1].endswith('/file'))
            self.call(ident,'rename',path='a.txt',item_id='f1',target='b.txt',confirm=True)
            self.assertEqual(calls[-1][2]['json'],{'fid':'f1','file_name':'b.txt'})
            self.call(ident,'move',path='a.txt',item_id='f1',target='dest/a.txt',confirm=True)
            self.assertEqual(calls[-1][2]['json']['to_pdir_fid'],'f2')
            self.call(ident,'delete',path='a.txt',item_id='f1',confirm=True)
            self.assertEqual(calls[-1][2]['json']['filelist'],['f1'])
    def test_provider_error_and_download_redirect_block(self):
        ident=self.save('quark',root='0')
        with patch.object(nd.requests.Session,'request',return_value=Response({'status':401,'code':401,'message':'secret cookie'})):
            with self.assertRaisesRegex(nd.core.SyncError,'401') as e:self.call(ident,'test')
            self.assertNotIn('secret cookie',str(e.exception))
        for url in ('http://drive.quark.cn/x','https://drive.quark.cn.evil.test/x','https://127.0.0.1/x','https://user@drive.quark.cn/x'):
            with self.assertRaises(nd.core.SyncError):nd.check_url(url,('quark.cn',))
        with nd.Client(nd.saved(self.console,ident)) as c:
            row={'id':'f1','name':'a.txt','size':3,'directory':False}
            with patch.object(c,'lookup',return_value=row),patch.object(c,'download_link',return_value='https://drive.quark.cn/download'),patch.object(nd.requests,'get',return_value=Response(b'',302,headers={'Location':'https://evil.test/x'})) as get:
                with self.assertRaises(nd.core.SyncError):c.download('a.txt')
                self.assertEqual(get.call_count,1)
            with patch.object(c,'lookup',return_value=row),patch.object(c,'download_link',return_value='https://bucket.aliyuncs.com/file'),patch.object(nd.requests,'get',return_value=Response(b'abc')) as get:
                result,name=c.download('a.txt')
                try:self.assertEqual(result.file.read(),b'abc');self.assertEqual(name,'a.txt');self.assertNotIn('Cookie',get.call_args.kwargs['headers'])
                finally:result.close()
    def test_refresh_token_does_not_return_secret(self):
        ident=self.save('baidu',refresh_token='refresh',client_id='key',client_secret='secret')
        with patch.object(nd.requests.Session,'request',return_value=Response({'access_token':'new-token','refresh_token':'new-refresh'})):
            result=self.call(ident,'refresh_token')
        self.assertNotIn('new-token',str(result));self.assertEqual(nd.saved(self.console,ident)['credential'],'new-token')


class NetdiskHTTPTests(unittest.TestCase):
    def test_authenticated_config_and_one_use_download(self):
        from http.server import ThreadingHTTPServer
        import requests
        import yaml
        import webui
        import storage_manager as sm
        with tempfile.TemporaryDirectory() as temp:
            data=Path(temp);root=Path(__file__).resolve().parents[1]
            cfg=yaml.safe_load((root/'config.yaml').read_text())
            cfg['tasks']=[];cfg['dns_tasks']=[]
            path=data/'config.yaml';path.write_text(yaml.safe_dump(cfg),encoding='utf-8')
            console=webui.Console(path,data)
            server=ThreadingHTTPServer(('127.0.0.1',0),webui.make_handler(console,'admin','test-password-long'))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(server.server_port)
            def download(client,p,item_id):
                self.assertEqual((p,item_id),('a.txt','101'))
                payload=sm.DownloadPayload();payload.file.write(b'abc')
                return payload.finish(),'a.txt'
            try:
                with requests.Session() as session:
                    session.trust_env=False;session.headers['X-Sync-Console']='1'
                    self.assertEqual(session.post(url+'/api/login',json={'username':'admin','password':'test-password-long'}).status_code,200)
                    saved=session.post(url+'/api/netdisk',json={'action':'save','config':{'provider':'baidu','label':'test','root':'/','credential':'private-token'}})
                    self.assertEqual(saved.status_code,200,saved.text);ident=saved.json()['entry']['id']
                    result=session.post(url+'/api/netdisk',json={'action':'connections'})
                    self.assertNotIn('private-token',result.text)
                    direct=session.post(url+'/api/netdisk',json={'action':'download','id':ident,'path':'a.txt','item_id':'101'})
                    self.assertEqual(direct.status_code,400)
                    ticket=session.post(url+'/api/storage/files',json={'service':'netdisk','profile_id':ident,'action':'download_ticket','kind':'download','path':'a.txt','item_id':'101'})
                    self.assertEqual(ticket.status_code,200,ticket.text)
                    with patch.object(nd.Client,'download',download):
                        res=session.get(url+ticket.json()['url'])
                        self.assertEqual(res.status_code,200,res.text);self.assertEqual(res.content,b'abc')
                        self.assertEqual(session.get(url+ticket.json()['url']).status_code,403)
            finally:
                console.stop.set();server.shutdown();server.server_close()

if __name__=='__main__':unittest.main()
