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
             'credential':credential or ('BDUSS=access-secret; STOKEN=opaque' if provider=='baidu' else '__session=secret; other=value'),**extra}
        return nd.manage(self.console,{'action':'save','config':cfg})['entry']['id']
    def call(self,ident,action,**kw):
        return nd.manage(self.console,dict(id=ident,action=action,**kw))
    def test_migration_full_and_redacted_roundtrip(self):
        from netdisk_storage import revision
        configs={}
        for provider in ('baidu','tianyi','quark','uc'):
            ident=self.save(provider)
            configs[ident]=nd.saved(self.console,ident)
        open_id='f'*20
        configs[open_id]={
            'provider':'baidu','label':'OpenList','root':'/','auth_mode':'openlist',
            'openlist_region':'china','credential':'access-token-test','refresh_token':'refresh-token-test',
            'expires_at':2000000000,'web_cookie':'BDUSS=example; STOKEN=example',
            'workspace_revision':'a'*32,
            'quota_snapshot':{'total_bytes':10,'used_bytes':1,'free_bytes':9,'checked_at':'2026-01-01T00:00:00+00:00'}}
        nd.persist(self.console,configs)
        with tempfile.TemporaryDirectory() as directory:
            target=SimpleNamespace(data=Path(directory),lock=threading.RLock())
            full=nd.migration_export(self.console,True)
            redacted=nd.migration_export(self.console,False)
            self.assertNotIn('refresh-token-test',json.dumps(redacted))
            self.assertNotIn('access-token-test',json.dumps(redacted))
            self.assertNotIn('quota_snapshot',json.dumps(full))
            with patch.object(nd.Client,'__init__',side_effect=AssertionError('no network during restore')):
                restored,missing=nd.migration_prepare(target,full,True)
                self.assertEqual(missing,0)
                self.assertEqual(set(restored),set(configs))
                for ident,cfg in configs.items():
                    self.assertEqual(revision(restored[ident]),revision(cfg))
                    self.assertEqual(restored[ident]['credential'],cfg['credential'])
                self.assertEqual(restored[open_id]['refresh_token'],configs[open_id]['refresh_token'])
                self.assertEqual(restored[open_id]['web_cookie'],configs[open_id]['web_cookie'])
                empty,missing=nd.migration_prepare(target,full,False)
                self.assertEqual(missing,len(configs))
                self.assertTrue(all(nd.public(i,c)['needs_reauth'] for i,c in empty.items()))
                nd.persist(target,restored)
                retained,missing=nd.migration_prepare(target,redacted,False)
                self.assertEqual(missing,0)
                self.assertEqual(retained[open_id]['web_cookie'],configs[open_id]['web_cookie'])
                self.assertEqual(retained[open_id]['credential'],configs[open_id]['credential'])
                full['entries'][open_id]['workspace_revision']='b'*32
                with self.assertRaises(nd.core.SyncError):nd.migration_prepare(target,full,True)
                self.assertEqual(nd.records(target),restored)

    def test_new_netdisk_token_migration(self):
        from netdisk_storage import revision
        rows={}
        for provider,extra in [('115',{'auth_mode':'openapi'}),('aliyun',{'auth_mode':'openlist','drive_type':'backup'}),('aliyun',{'auth_mode':'openapi','drive_type':'resource','client_id':'client-id','client_secret':'app-secret'})]:
            ident=('%020d' % (len(rows)+1))
            cfg=nd.validate({'provider':provider,'label':provider,'refresh_token':'refresh-token-test',**extra},{})
            cfg.update(credential='access-token-test',workspace_revision='a'*32,expires_at=2000000000)
            rows[ident]=cfg
        nd.persist(self.console,rows)
        full=nd.migration_export(self.console,True);redacted=nd.migration_export(self.console,False)
        self.assertNotIn('app-secret',json.dumps(redacted))
        self.assertNotIn('refresh-token-test',json.dumps(redacted))
        with tempfile.TemporaryDirectory() as d:
            target=SimpleNamespace(data=Path(d),lock=threading.RLock())
            restored,missing=nd.migration_prepare(target,full,True)
            self.assertEqual(missing,0)
            self.assertEqual(restored,rows)
            stripped,missing=nd.migration_prepare(target,full,False)
            self.assertEqual(missing,3)
            self.assertTrue(all(nd.public(i,c)['needs_reauth'] for i,c in stripped.items()))
            self.assertEqual(revision(restored['0'*19+'1']), 'a'*32)

    def test_new_providers_list_quota_download_and_refresh(self):
        uc=self.save('uc')
        with nd.Client(nd.saved(self.console,uc)) as client:
            data={'code':0,'status':200,'data':{'list':[{'fid':'u1','file':True,'file_name':'x.txt','size':3,'updated_at':1000}]},'metadata':{'_total':1}}
            with patch.object(client.session,'request',return_value=Response(data)) as request:
                rows,end=client._list_page('','0',1)
                self.assertTrue(end);self.assertEqual(rows[0]['id'],'u1')
                self.assertIn('pc-api.uc.cn',request.call_args.args[1]);self.assertEqual(request.call_args.kwargs['params']['pr'],'UCBrowser')
                self.assertEqual(request.call_args.kwargs['headers']['Referer'],'https://drive.uc.cn/')
        cfg=nd.validate({'provider':'115','refresh_token':'refresh-token-test'},{})
        cfg.update(credential='access-token-test')
        with nd.Client(cfg) as client:
            data={'state':True,'code':0,'data':[{'fid':'11','pid':'0','fc':'1','fn':'x.txt','fs':3,'upt':1000,'pc':'pickcode'}],'count':1}
            with patch.object(nd,'check_url',side_effect=lambda u,d:u),patch.object(client.session,'request',return_value=Response(data)) as request:
                rows,end=client._list_page('','0',1)
                self.assertTrue(end);self.assertEqual(rows[0]['pick_code'],'pickcode')
                self.assertEqual(request.call_args.kwargs['headers']['Authorization'],'Bearer access-token-test')
                self.assertNotIn('Cookie',request.call_args.kwargs['headers'])
            with patch.object(client,'p115',return_value={'data':{'11':{'url':{'url':'https://example.115cdn.net/file'}}}}):
                self.assertEqual(client.download_link(rows[0]),'https://example.115cdn.net/file')
            with patch.object(client,'p115',return_value={'data':{'rt_space_info':{'all_total':{'size':100},'all_use':{'size':20}}}}):
                self.assertEqual(client.quota()['free_bytes'],80)
            with patch.object(client,'request',return_value={'code':0,'data':{'access_token':'next-access-token','refresh_token':'next-refresh-token','expires_in':3600}}) as request:
                client.refresh_access();self.assertEqual(client.cfg['refresh_token'],'next-refresh-token')
                self.assertEqual(request.call_args.args[1],nd.PAN115_REFRESH)
        cfg=nd.validate({'provider':'aliyun','refresh_token':'refresh-token-test','drive_type':'backup'},{})
        cfg.update(credential='access-token-test')
        with nd.Client(cfg) as client:
            with patch.object(client,'aliyun',side_effect=[{'backup_drive_id':'101'},
                {'items':[{'file_id':'f1','drive_id':'101','parent_file_id':'root','type':'folder','name':'one'}],'next_marker':'marker-2'},
                {'items':[{'file_id':'f2','drive_id':'101','parent_file_id':'root','type':'file','name':'two','size':5}],'next_marker':''}]) as api:
                rows=client.list('')
                self.assertEqual([r['id'] for r in rows],['f1','f2'])
                self.assertEqual(api.call_args.kwargs['marker'],'marker-2')
            with patch.object(client,'aliyun',return_value={'personal_space_info':{'total_size':400,'used_size':100}}):
                self.assertEqual(client.quota()['free_bytes'],300)
            with patch.object(client,'aliyun',return_value={'url':'https://cn-beijing-data.aliyundrive.net/example'}):
                self.assertEqual(client.download_link(rows[1]),'https://cn-beijing-data.aliyundrive.net/example')

    def test_aliyun_browse_cursor_survives_new_client(self):
        cfg=nd.validate({'provider':'aliyun','refresh_token':'refresh-token-test'},{})
        cfg.update(credential='access-token-test',workspace_revision='a'*32)
        ident='e'*20;nd.persist(self.console,{ident:cfg})
        def api(client,action,**kw):
            if action=='user/getDriveInfo':return {'resource_drive_id':'123'}
            page=kw['marker']
            return {'items':[{'file_id':'first' if not page else 'second','drive_id':'123','parent_file_id':'root','type':'file','name':'first' if not page else 'second','size':1}], 'next_marker':'next' if not page else ''}
        with patch.object(nd.Client,'aliyun',api):
            first=nd.manage(self.console,{'action':'list','id':ident,'browse':True,'path':''})
            self.assertIsNotNone(first['next_cursor'])
            second=nd.manage(self.console,{'action':'list','id':ident,'browse':True,'path':'','browse_cursor':first['next_cursor']})
            self.assertEqual(second['entries'][0]['name'],'second')
            self.assertIsNone(second['next_cursor'])
            self.assertEqual(nd.saved(self.console,ident)['drive_id'],'123')

    def test_new_netdisk_upload_routes(self):
        import io
        import netdisk_upload as upload
        target=('','sample.txt','root')
        client=SimpleNamespace(provider='aliyun',cache={},cfg={},check_target=lambda p:target,aliyun_drive=lambda:'1')
        with patch.object(nd,'check_url',side_effect=lambda u,d:u),patch.object(upload,'_transport') as transport:
            client.aliyun=lambda action,**kw: {'file_id':'file1','upload_id':'upload1','part_info_list':[{'part_number':1,'upload_url':'https://example.aliyundrive.net/upload'}]} if action=='openFile/create' else {}
            upload.upload(client,'sample.txt',io.BytesIO(b'abc'),3)
            self.assertEqual(transport.call_args.args[0],'PUT')
            self.assertEqual(transport.call_args.kwargs['data'],b'abc')
        target=('','sample.txt','0')
        client=SimpleNamespace(provider='115',cache={},cfg={},check_target=lambda p:target)
        def api(method,action,**kw):
            if action=='upload/init':return {'data':{'status':1,'bucket':'example-bucket','object':'sample','callback':{'callback':'{}','callback_var':'{}'}}}
            return {'data':{'endpoint':'https://oss-cn-beijing.aliyuncs.com','AccessKeyId':'example-id','AccessKeySecret':'example-secret','SecurityToken':'example-token'}}
        client.p115=api
        with patch.object(upload,'_transport') as transport:
            upload.upload(client,'sample.txt',io.BytesIO(b'abc'),3)
            self.assertEqual(transport.call_args.args[0],'PUT')
            self.assertTrue(transport.call_args.kwargs['headers']['Authorization'].startswith('OSS example-id:'))
            self.assertNotIn('Cookie',transport.call_args.kwargs['headers'])

    def test_connection_secret_redaction_and_edit(self):
        ident=self.save('baidu',root='/apps/test',refresh_token='refresh-secret',client_secret='app-secret',client_id='key')
        public=nd.manage(self.console,{'action':'connections'})
        self.assertNotIn('access-secret',str(public));self.assertNotIn('refresh-secret',str(public));self.assertNotIn('app-secret',str(public))
        self.assertTrue(public['entries'][0]['has_credential'])
        self.call(ident,'save',config={'provider':'baidu','label':'new','credential':'','root':'/apps/test'})
        self.assertEqual(nd.saved(self.console,ident)['credential'],'BDUSS=access-secret; STOKEN=opaque')
        with self.assertRaises(nd.core.SyncError):self.call(ident,'save',config={'provider':'quark','credential':'__s=x'})
        with self.assertRaises(nd.core.SyncError):self.call(ident,'remove_connection')
        self.call(ident,'remove_connection',confirm=True)
        self.assertFalse(nd.connections(self.console))
    def test_capacity_snapshot_persisted_and_connection_check_is_separate(self):
        cases=[
            ('baidu',{'errno':0,'total':2048,'used':512},{'errno':0,'list':[]},'num'),
            ('tianyi',{'res_code':0,'cloudCapacityInfo':{'totalSize':2048,'usedSize':512}},{'res_code':0,'fileListAO':{}},'pageSize'),
            ('quark',{'status':200,'code':0,'data':{'total_capacity':2048,'use_capacity':512}},{'status':200,'code':0,'data':{'list':[]}},'_size'),
        ]
        for provider,quota_response,check_response,page_size in cases:
            with self.subTest(provider=provider):
                ident=self.save(provider)
                with patch.object(nd.requests.Session,'request',return_value=Response(quota_response)):
                    first=self.call(ident,'quota')
                # New console instance simulates reopening the server with the persisted data.
                reopened=SimpleNamespace(data=self.console.data,lock=threading.RLock(),file_write_lock=threading.RLock())
                with patch.object(nd.requests.Session,'request') as request:
                    retrieved=next(x for x in nd.manage(reopened,{'action':'connections'})['entries'] if x['id']==ident)
                    self.assertEqual(retrieved['quota'],first)
                    request.assert_not_called()
                with patch.object(nd.requests.Session,'request',return_value=Response(check_response)) as request,patch.object(nd.Client,'quota',side_effect=AssertionError('must not fetch quota')):
                    self.assertTrue(nd.manage(reopened,{'action':'connection_status','id':ident})['ok'])
                    request.assert_called_once()
                    self.assertEqual(request.call_args.kwargs['params'][page_size],1)
                with patch.object(nd.requests.Session,'request',return_value=Response({},status=401)):
                    for action in ('quota','connection_status'):
                        with self.assertRaises(nd.core.SyncError):self.call(ident,action)
                self.assertEqual(nd.public(ident,nd.saved(self.console,ident))['quota'],first)
                self.call(ident,'save',config={'label':'rename'})
                self.assertEqual(nd.public(ident,nd.saved(self.console,ident))['quota'],first)
                replacement='BDUSS=another-session' if provider=='baidu' else '__session=another'
                self.call(ident,'save',config={'credential':replacement})
                self.assertIsNone(nd.public(ident,nd.saved(self.console,ident))['quota'])
                self.call(ident,'remove_connection',confirm=True)
                self.assertNotIn(ident,nd.records(self.console))

    def test_provider_capacity_and_explicit_credentials(self):
        cases=[
            ('baidu','https://pan.baidu.com/api/quota',{'errno':0,'total':2048,'used':512}),
            ('tianyi','https://cloud.189.cn/api/portal/getUserSizeInfo.action',{'res_code':0,'cloudCapacityInfo':{'totalSize':'2048','usedSize':'512'}}),
            ('quark','https://drive.quark.cn/1/clouddrive/member',{'status':200,'code':0,'data':{'total_capacity':2048,'use_capacity':512}}),
        ]
        for provider,url,payload in cases:
            with self.subTest(provider=provider):
                ident=self.save(provider,user_agent='Browser/1')
                with patch.object(nd.requests.Session,'request',return_value=Response(payload)) as request:
                    quota=self.call(ident,'quota')
                    self.assertEqual((quota['total_bytes'],quota['used_bytes'],quota['free_bytes']),(2048,512,1536))
                    self.assertTrue(quota['checked_at'])
                    args,kw=request.call_args
                    self.assertEqual(args,('GET',url));self.assertFalse(kw['allow_redirects'])
                    self.assertEqual(kw['timeout'],(5,12))
                    self.assertIn('Cookie',kw['headers'])
                with patch.object(nd.requests.Session,'request') as request:
                    with self.assertRaises(nd.core.SyncError):self.call(ident,'reveal_credentials')
                    result=self.call(ident,'reveal_credentials',confirm=True)
                    self.assertEqual(result['authorization'],'cookie')
                    self.assertEqual(result['fields']['cookie'],nd.saved(self.console,ident)['credential'])
                    self.assertEqual(result['fields']['user_agent'],'Browser/1')
                    request.assert_not_called()
        ident=self.save('baidu')
        for value in (None,'1.5',-1,True,0,9007199254740992):
            with patch.object(nd.requests.Session,'request',return_value=Response({'errno':0,'total':value,'used':512})):
                with self.assertRaises(nd.core.SyncError):self.call(ident,'quota')
        with patch.object(nd.requests.Session,'request',return_value=Response({'errno':0,'total':500,'used':512})):
            self.assertEqual(self.call(ident,'quota')['free_bytes'],0)
        with patch.object(nd.requests.Session,'request',return_value=Response({'access_token':'access-example','refresh_token':'refresh-example'})):
            result=nd.manage(self.console,{'action':'save','config':{'provider':'baidu','root':'/','label':'public','auth_mode':'openlist','refresh_token':'initial-refresh'}})
            ident=result['entry']['id']
        with patch.object(nd.requests.Session,'request',return_value=Response({'errno':0,'total':2048,'used':512})) as request:
            self.assertEqual(self.call(ident,'quota')['total_bytes'],2048)
            self.assertEqual(request.call_args.kwargs['params']['access_token'],'access-example')
            self.assertNotIn('Cookie',request.call_args.kwargs['headers'])
        result=self.call(ident,'reveal_credentials',confirm=True)
        self.assertEqual(result['authorization'],'openlist')
        self.assertEqual(result['fields'],{'access_token':'access-example','refresh_token':'refresh-example'})
        self.assertNotIn('access-example',str(nd.connections(self.console)))

    def test_openlist_independent_web_cookie(self):
        initial={'provider':'baidu','root':'/','auth_mode':'openlist','refresh_token':'initial-refresh'}
        with patch.object(nd.requests.Session,'request',return_value=Response({'access_token':'access-example','refresh_token':'refresh-example'})):
            ident=nd.manage(self.console,{'action':'save','config':initial})['entry']['id']
        self.assertFalse(nd.public(ident,nd.saved(self.console,ident))['has_cookie'])
        with self.assertRaises(nd.core.SyncError):self.call(ident,'reveal_credentials',kind='cookie',confirm=True)
        with self.assertRaises(nd.core.SyncError):self.call(ident,'save_web_cookie',cookie='BDUSS=web-secret')
        with self.assertRaises(nd.core.SyncError):self.call(ident,'save_web_cookie',cookie='access-example',confirm=True)
        with patch.object(nd.Client,'quota',return_value={'total_bytes':2048,'used_bytes':512,'free_bytes':1536}) as verify,patch.object(nd.requests.Session,'request') as request:
            result=self.call(ident,'save_web_cookie',cookie='Cookie: BDUSS=web-secret; STOKEN=web-value',confirm=True)
            verify.assert_called_once()
            self.assertTrue(result['entry']['has_cookie'])
            self.assertNotIn('web-secret',str(result));self.assertNotIn('web-secret',str(nd.connections(self.console)))
            self.assertEqual(self.call(ident,'reveal_credentials',kind='token',confirm=True)['fields'],{'access_token':'access-example','refresh_token':'refresh-example'})
            self.assertEqual(self.call(ident,'reveal_credentials',kind='cookie',confirm=True)['fields'],{'cookie':'BDUSS=web-secret; STOKEN=web-value'})
            self.call(ident,'save',config={'label':'重命名'})
            self.assertTrue(nd.public(ident,nd.saved(self.console,ident))['has_cookie'])
            request.assert_not_called()
        with patch.object(nd.requests.Session,'request',return_value=Response({'errno':0,'total':2048,'used':512})) as request:
            self.call(ident,'quota');self.assertNotIn('Cookie',request.call_args.kwargs['headers'])
        with patch.object(nd.requests.Session,'request',return_value=Response({'access_token':'new-access','refresh_token':'new-refresh'})) as request:
            self.call(ident,'refresh_token');self.assertNotIn('web-secret',str(request.call_args))
        self.assertTrue(nd.public(ident,nd.saved(self.console,ident))['has_cookie'])
        self.call(ident,'save_web_cookie',clear=True,confirm=True)
        self.assertFalse(nd.public(ident,nd.saved(self.console,ident))['has_cookie'])
        self.assertEqual(nd.saved(self.console,ident)['credential'],'new-access')
        with patch.object(nd.Client,'quota',return_value={'total_bytes':2048,'used_bytes':512,'free_bytes':1536}):
            self.call(ident,'save_web_cookie',cookie='BDUSS=second-secret',confirm=True)
        with patch.object(nd.requests.Session,'request',return_value=Response({'access_token':'other-access','refresh_token':'other-refresh'})):
            self.call(ident,'save',config={'refresh_token':'different-account-refresh'})
        self.assertFalse(nd.public(ident,nd.saved(self.console,ident))['has_cookie'])
    def test_baidu_nested_listing_uses_one_scoped_request(self):
        ident=self.save('baidu',root='/apps/test')
        with patch.object(nd.requests.Session,'request',return_value=Response({'errno':0,'list':[]})) as request:
            self.assertEqual(self.call(ident,'list',path='a/b/c')['entries'],[])
            self.assertEqual(request.call_args.kwargs['params']['dir'],'/apps/test/a/b/c')
            with self.assertRaises(nd.core.SyncError):self.call(ident,'list',path='a/../secret')
            self.assertEqual(request.call_count,1)

    def test_baidu_root_list_create_rename_move_delete(self):
        ident=self.save('baidu',root='/apps/test')
        calls=[]
        def file(name,fsid,directory,path='/apps/test'):
            return {'server_filename':name,'path':path+'/'+name,'fs_id':fsid,'isdir':int(directory),'size':0 if directory else 3,'server_mtime':1700000000}
        def request(method,url,**kw):
            calls.append((method,url,kw))
            self.assertIn('BDUSS=access-secret',kw['headers']['Cookie'])
            self.assertNotIn('access_token',kw['params'])
            self.assertIn('/api/',url)
            self.assertFalse(kw['allow_redirects'])
            params=kw['params']
            if url.endswith('/api/gettemplatevariable'):
                return Response({'errno':0,'result':{'bdstoken':'session-csrf-token'}})
            if url.endswith('/api/list'):
                self.assertEqual(params['page'],1)
                return Response({'errno':0,'list':[file('a.txt',123,False),file('dest',456,True)] if params['dir']=='/apps/test' else []})
            self.assertEqual(params['bdstoken'],'session-csrf-token')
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
            self.assertTrue(all(x[1].endswith('/api/list') for x in calls[n:]))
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
            with patch.object(c,'lookup',return_value=row),patch.object(c,'download_link',return_value='https://drive.quark.cn/download'),patch.object(nd.ndl.Transport,'get',return_value=Response(b'',302,headers={'Location':'https://127.0.0.1/x'})) as get:
                with self.assertRaises(nd.core.SyncError):c.download('a.txt')
                self.assertEqual(get.call_count,1)
            with patch.object(c,'lookup',return_value=row),patch.object(c,'download_link',return_value='https://bucket.aliyuncs.com/file'),patch.object(nd.ndl.Transport,'get',return_value=Response(b'abc')) as get:
                result,name=c.download('a.txt')
                try:self.assertEqual(result.file.read(),b'abc');self.assertEqual(name,'a.txt');self.assertNotIn('Cookie',get.call_args.kwargs['headers'])
                finally:result.close()
    def test_legacy_baidu_requires_cookie_and_drops_oauth_secrets(self):
        ident='a'*20
        with self.console.lock:
            nd.persist(self.console,{ident:{'provider':'baidu','root':'/','label':'old','credential':'legacy-token',
                                           'refresh_token':'old-refresh','client_id':'old-key','client_secret':'old-secret'}})
        result=nd.connections(self.console)[0]
        self.assertTrue(result['needs_reauth']);self.assertFalse(result['has_credential'])
        self.assertNotIn('legacy-token',str(result));self.assertNotIn('old-secret',str(result))
        with patch.object(nd.requests.Session,'request') as request:
            with self.assertRaisesRegex(nd.core.SyncError,'重新授权'):self.call(ident,'list',path='')
            with self.assertRaisesRegex(nd.core.SyncError,'重新授权'):self.call(ident,'refresh_token')
            request.assert_not_called()
        with self.assertRaises(nd.core.SyncError):self.call(ident,'save',config={'provider':'baidu','root':'/','label':'old','credential':''})
        self.call(ident,'save',config={'provider':'baidu','root':'/','label':'old','credential':'BDUSS=web-session; STOKEN=web-token','user_agent':'Browser/1'})
        cfg=nd.saved(self.console,ident)
        self.assertEqual(cfg['auth_mode'],'cookie');self.assertEqual(cfg['credential'],'BDUSS=web-session; STOKEN=web-token')
        self.assertEqual(cfg['user_agent'],'Browser/1')
        self.assertFalse(any(k in cfg for k in ('refresh_token','client_id','client_secret')))
        self.assertFalse(nd.connections(self.console)[0]['needs_reauth'])

    def test_openlist_public_authorization_refresh_and_file_operations(self):
        calls=[];refresh_count=0;expire_once=False
        def request(method,url,**kw):
            nonlocal refresh_count,expire_once
            calls.append((method,url,kw))
            assert kw['allow_redirects'] is False
            params=kw['params']
            if url==nd.OPENLIST_ENDPOINTS['global']:
                refresh_count+=1
                self.assertEqual(params,{'refresh_ui':'initial-refresh' if refresh_count==1 else 'renewed-refresh-'+str(refresh_count-1),'server_use':'true','driver_txt':'baiduyun_go'})
                self.assertNotIn('Cookie',kw['headers'])
                return Response({'access_token':'public-access-'+str(refresh_count),'refresh_token':'renewed-refresh-'+str(refresh_count)})
            self.assertTrue(url.startswith('https://pan.baidu.com/rest/2.0/'))
            self.assertEqual(params['access_token'],'public-access-'+str(refresh_count))
            self.assertNotIn('Cookie',kw['headers']);self.assertNotIn('refresh_ui',params)
            if expire_once:
                expire_once=False;return Response({'errno':111})
            if params['method']=='list':
                self.assertIn('start',params);self.assertIn('limit',params)
                return Response({'errno':0,'list':[{'server_filename':'a.txt','path':'/a.txt','fs_id':123,'isdir':0,'size':3}]})
            if params['method']=='filemetas':
                return Response({'errno':0,'list':[{'path':'/a.txt','fs_id':123,'dlink':'https://d.pcs.baidu.com/f?sign=signed'}]})
            return Response({'errno':0,'info':[{'errno':0}]})
        with patch.object(nd.requests.Session,'request',side_effect=request):
            result=nd.manage(self.console,{'action':'save','config':{'provider':'baidu','root':'/','label':'public','auth_mode':'openlist','openlist_region':'global','refresh_token':'initial-refresh'}})
            ident=result['entry']['id'];self.assertEqual(result['entry']['authorization'],'openlist')
            self.assertNotIn('public-access',str(result));self.assertNotIn('renewed-refresh',str(result))
            self.assertEqual(nd.saved(self.console,ident)['refresh_token'],'renewed-refresh-1')
            expire_once=True
            rows=self.call(ident,'list',path='')['entries']
            self.assertEqual(rows[0]['id'],'123');self.assertEqual(refresh_count,2)
            self.assertEqual(nd.saved(self.console,ident)['refresh_token'],'renewed-refresh-2')
            self.call(ident,'mkdir',path='folder',confirm=True)
            self.assertEqual(calls[-1][2]['params']['method'],'create')
            self.call(ident,'rename',path='a.txt',item_id='123',target='b.txt',confirm=True)
            self.assertEqual(calls[-1][2]['params']['method'],'filemanager')
            self.assertEqual(calls[-1][2]['data']['async'],0)
            with nd.Client(nd.saved(self.console,ident)) as c:
                url=c.download_link(rows[0]);self.assertIn('access_token=public-access-2',url)
                # A rejected write renews credentials, but is never retried.
                expire_once=True
                with self.assertRaisesRegex(nd.core.SyncError,'未自动重试'):
                    c.manager('delete',['/a.txt'])
                self.assertEqual(refresh_count,3)
                self.assertEqual([i[2]['params'].get('method') for i in calls[-2:]],['filemanager',None])
            self.assertNotIn('public-access',str(nd.connections(self.console)))

    def test_openlist_mode_requires_explicit_new_refresh_and_preserves_old(self):
        ident=self.save('baidu')
        before=nd.saved(self.console,ident)
        with patch.object(nd.requests.Session,'request') as request:
            with self.assertRaises(nd.core.SyncError):
                self.call(ident,'save',config={'provider':'baidu','label':'new','auth_mode':'openlist','refresh_token':''})
            with self.assertRaises(nd.core.SyncError):
                self.call(ident,'save',config={'provider':'baidu','label':'new','auth_mode':'openlist','refresh_token':'BDUSS=bad-cookie'})
            request.assert_not_called()
        self.assertEqual(nd.saved(self.console,ident),before)
        with patch.object(nd.requests.Session,'request',return_value=Response({'text':'secret error'})):
            with self.assertRaisesRegex(nd.core.SyncError,'未返回有效令牌'):
                self.call(ident,'save',config={'provider':'baidu','label':'new','auth_mode':'openlist','refresh_token':'new-refresh'})
        self.assertEqual(nd.saved(self.console,ident),before)
        with patch.object(nd.requests.Session,'request',return_value=Response({'access_token':'new-access','refresh_token':'rotated-refresh'})):
            self.call(ident,'save',config={'provider':'baidu','label':'new','auth_mode':'openlist','refresh_token':'new-refresh'})
        updated=nd.saved(self.console,ident);self.assertEqual(updated['auth_mode'],'openlist')
        with patch.object(nd.requests.Session,'request') as request:
            self.call(ident,'save',config={'provider':'baidu','label':'renamed','auth_mode':'openlist','refresh_token':''})
            request.assert_not_called()
        self.assertEqual(nd.saved(self.console,ident)['refresh_token'],'rotated-refresh')

    def test_baidu_download_uses_normal_web_metadata_and_does_not_append_token(self):
        ident=self.save('baidu')
        with nd.Client(nd.saved(self.console,ident)) as c:
            row={'id':'123','path':'a.txt','name':'a.txt','size':3,'directory':False}
            with patch.object(nd.requests.Session,'request',return_value=Response({'errno':0,'info':[{'fs_id':123,'path':'/a.txt','dlink':'https://d.pcs.baidu.com/file/signed?key=1'}]})) as call:
                result=c.download_link(row)
                self.assertEqual(result,'https://d.pcs.baidu.com/file/signed?key=1')
                self.assertTrue(call.call_args.args[1].endswith('/api/filemetas'))
                self.assertNotIn('access_token',call.call_args.kwargs['params'])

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
            def stream_download(client,row,write,limit=float('inf'),*,stop=lambda:False):
                self.assertEqual((row['path'],row['id']),('a.txt','101'))
                self.assertGreaterEqual(limit,3);self.assertFalse(stop())
                write(b'abc');return 3
            try:
                with requests.Session() as session:
                    session.trust_env=False;session.headers['X-Sync-Console']='1'
                    self.assertEqual(session.post(url+'/api/login',json={'username':'admin','password':'test-password-long'}).status_code,200)
                    saved=session.post(url+'/api/netdisk',json={'action':'save','config':{'provider':'baidu','label':'test','root':'/','credential':'BDUSS=private-token; STOKEN=opaque'}})
                    self.assertEqual(saved.status_code,200,saved.text);ident=saved.json()['entry']['id']
                    result=session.post(url+'/api/netdisk',json={'action':'connections'})
                    self.assertNotIn('private-token',result.text)
                    reveal={'action':'reveal_credentials','id':ident,'confirm':True}
                    r=session.post(url+'/api/netdisk',json={**reveal,'confirm':False})
                    self.assertEqual(r.status_code,400)
                    r=session.post(url+'/api/netdisk',json=reveal)
                    self.assertEqual(r.status_code,200,r.text)
                    self.assertIn('no-store',r.headers['Cache-Control'])
                    self.assertEqual(r.json()['fields']['cookie'],'BDUSS=private-token; STOKEN=opaque')
                    r=session.post(url+'/api/netdisk',json=reveal,headers={'Sec-Fetch-Site':'cross-site'})
                    self.assertEqual(r.status_code,403)
                    with requests.Session() as other:
                        other.trust_env=False;other.headers['X-Sync-Console']='1'
                        r=other.post(url+'/api/netdisk',json=reveal,auth=('admin','test-password-long'))
                        self.assertEqual(r.status_code,403)
                    storage_url=url+'/api/storage/files'
                    listed=session.post(storage_url,json={'action':'connections'})
                    self.assertEqual(listed.status_code,200,listed.text)
                    self.assertEqual(listed.json()['netdisk'][0]['id'],ident)
                    self.assertNotIn('private-token',listed.text)
                    scope={'service':'netdisk','profile_id':ident}
                    row={'path':'a.txt','name':'a.txt','id':'101','directory':False,'size':3,'modified':None}
                    with patch.object(nd.Client,'list',return_value=[row]),patch.object(nd.Client,'mkdir') as mkdir,patch.object(nd.Client,'mutate',return_value={'submitted':True}) as mutate,patch.object(nd.Client,'download',download),patch.object(nd.Client,'stream_download',stream_download):
                        r=session.post(storage_url,json={**scope,'action':'list','path':''})
                        self.assertEqual(r.json()['entries'],[row])
                        r=session.post(storage_url,json={**scope,'action':'mkdir','path':'folder','confirm':True})
                        self.assertEqual(r.status_code,200,r.text);mkdir.assert_called_once_with('folder')
                        for action in ('rename','move','delete'):
                            r=session.post(storage_url,json={**scope,'action':action,'path':'a.txt','item_id':'101','target':'next','confirm':True})
                            self.assertEqual(r.status_code,200,r.text)
                            mutate.assert_called_with(action,'a.txt','101','next')
                        r=session.post(storage_url,json={**scope,'action':'properties','path':'a.txt','item_id':'101'})
                        self.assertEqual(r.json()['service'],'netdisk')
                        for invalid in ('create','upload','copy','workspace_enqueue','save','reveal_credentials','save_web_cookie'):
                            r=session.post(storage_url,json={**scope,'action':invalid,'path':'a.txt'})
                            self.assertEqual(r.status_code,400,r.text)
                        r=session.post(storage_url,json={**scope,'action':'read','path':'a.txt'})
                        self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['text'],'abc')
                        r=session.post(storage_url,json={**scope,'action':'stat','path':'a.txt','item_id':'101'})
                        self.assertEqual(r.status_code,200,r.text)
                        self.assertTrue(r.json()['version'].startswith('native-workspace:'))
                        r=session.post(storage_url,json={**scope,'action':'move','path':'a.txt','item_id':'101','target':'dest/a.txt','destination':{'service':'local'},'confirm':True})
                        self.assertEqual(r.status_code,400)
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
