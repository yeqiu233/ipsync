"""Protocol fixture tests: no real accounts, remote files, or network writes."""
import base64
import hashlib
import hmac
import io
import json
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,quote

import netdisk as nd
import netdisk_upload as upload


class FixtureClient:
    def __init__(self,provider,online=False):
        self.provider=provider
        self.online=online
        self.cfg={'credential':'secret-access-token' if online else 'cookie=secret','root':'/root','user_agent':'fixture'}
        self.cache={'old':1}
        self.check_target=Mock(return_value=('folder','example.txt','/root/folder' if provider=='baidu' else 'folder-ID'))
        self.baidu=Mock()
        self.quark=Mock()
    def absolute(self,path):return '/root/'+path


class UploadTests(unittest.TestCase):
    path='folder/example.txt'
    data=b'abcd'

    def test_baidu_modes_multipart_and_fail_closed(self):
        for online in (False,True):
            with self.subTest(online=online):
                client=FixtureClient('baidu',online)
                client.baidu.side_effect=[{'return_type':1,'uploadid':'session-123','block_list':[0]},{}]
                events=[]
                with patch.object(upload,'_transport',return_value={'md5':hashlib.md5(self.data).hexdigest()}) as tx:
                    out=upload.upload(client,self.path,io.BytesIO(self.data),len(self.data),progress=events.append)
                self.assertEqual(out,{'submitted':True})
                self.assertEqual(events[-1],len(self.data))
                self.assertEqual(client.cache,{})
                self.assertEqual(client.baidu.call_count,2)
                pre=client.baidu.call_args_list[0]
                commit=client.baidu.call_args_list[-1]
                self.assertEqual(pre.args,('POST','precreate'))
                self.assertEqual(commit.args,('POST','create'))
                for call in (pre,commit):
                    form=call.kwargs['data']
                    self.assertEqual(form['rtype'],0)
                    self.assertEqual(form['path'],'/root/folder/example.txt')
                    self.assertEqual(json.loads(form['block_list']),[hashlib.md5(self.data).hexdigest()])
                self.assertEqual(pre.kwargs['data']['autoinit'],1)
                self.assertEqual(commit.kwargs['data']['uploadid'],'session-123')
                self.assertEqual(tx.call_args.args,('POST',upload.PCS))
                self.assertEqual(tx.call_args.kwargs['files']['file'],('example.txt',self.data,'application/octet-stream'))
                self.assertEqual(tx.call_args.kwargs['params']['partseq'],0)
                if online:
                    self.assertEqual(tx.call_args.kwargs['params']['access_token'],'secret-access-token')
                    self.assertNotIn('Cookie',tx.call_args.kwargs['headers'])
                    self.assertEqual(pre.kwargs['data']['content-md5'],hashlib.md5(self.data).hexdigest())
                else:
                    self.assertEqual(tx.call_args.kwargs['headers']['Cookie'],'cookie=secret')
                    self.assertNotIn('access_token',tx.call_args.kwargs['params'])
                    self.assertEqual(pre.kwargs['data']['target_path'],'/root/folder/')
                self.assertGreaterEqual(client.check_target.call_count,3)
        client=FixtureClient('baidu',True)
        client.baidu.return_value={'return_type':1,'uploadid':'session-123','block_list':[0]}
        with patch.object(upload,'_transport',return_value={'md5':'incorrect'}):
            with self.assertRaisesRegex(nd.core.SyncError,'分片上传校验失败'):
                upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
        self.assertEqual(client.baidu.call_count,1)

    def test_parallel_baidu_parts_and_explicit_throttle_retry(self):
        import threading,time
        client=FixtureClient('baidu',True);client._transfer_workers=4
        part=4*upload.MIB;data=b''.join(bytes([i])*part for i in range(4))
        client.baidu.side_effect=[{'return_type':1,'uploadid':'session','block_list':[0,1,2,3]},{}]
        lock=threading.Lock();barrier=threading.Barrier(4);calls={};peak=0;active=0;events=[]
        def transport(method,url,**kw):
            nonlocal peak,active
            i=kw['params']['partseq'];payload=kw['files']['file'][1]
            self.assertEqual(payload,data[i*part:(i+1)*part])
            with lock:
                calls[i]=calls.get(i,0)+1;attempt=calls[i];active+=1;peak=max(peak,active)
            try:
                if attempt==1:
                    barrier.wait(3)
                    if i==1:raise upload.UploadHTTPError(429)
                    time.sleep((3-i)*.01)
                return {'md5':hashlib.md5(payload).hexdigest()}
            finally:
                with lock:active-=1
        with patch.object(nd,'transfer_buffer_budget',return_value=128*upload.MIB),patch.object(upload,'_transport',side_effect=transport),patch.object(nd,'transfer_backoff') as backoff:
            upload.upload(client,self.path,io.BytesIO(data),len(data),progress=events.append)
        self.assertEqual(peak,4);self.assertEqual(calls,{0:1,1:2,2:1,3:1})
        self.assertEqual(events,sorted(events));self.assertEqual(events[-1],len(data));backoff.assert_called_once()
        self.assertEqual(client.baidu.call_args.args,('POST','create'))

    def test_parallel_quark_uc_commit_uses_numbered_etag_order(self):
        import threading,time
        for provider in ('quark','uc'):
            client=FixtureClient(provider);client._transfer_workers=4;data=b'abcdefgh'
            pre={'task_id':'task','obj_key':'folder/key','upload_url':'https://oss-cn-test.aliyuncs.com','bucket':'my-bucket','upload_id':'upload123','auth_info':'auth','callback':{'callbackUrl':'https://drive.quark.cn/callback','callbackBody':'fixture'}}
            def api(method,path,**kw):
                if path=='file/upload/pre':return {'data':pre,'metadata':{'part_size':2}}
                if path=='file/update/hash':return {'data':{'finish':False}}
                if path=='file/upload/auth':return {'data':{'auth_key':'signed'}}
                if path=='file/upload/finish':return {}
                raise AssertionError(path)
            client.quark.side_effect=api
            barrier=threading.Barrier(4);finished=[];commits=[];completion={i:threading.Event() for i in range(1,5)}
            def transport(method,url,**kw):
                if method=='PUT':
                    i=kw['params']['partNumber'];payload=kw['data']
                    self.assertEqual(payload,data[(i-1)*2:i*2]);barrier.wait(3)
                    if i<4:self.assertTrue(completion[i+1].wait(3))
                    finished.append(i);completion[i].set();return {'ETag':'"'+hashlib.md5(payload).hexdigest()+'"'}
                commits.append(kw['data']);return {}
            with patch.object(nd,'transfer_buffer_budget',return_value=128*upload.MIB),patch.object(upload,'_transport',side_effect=transport):
                upload.upload(client,self.path,io.BytesIO(data),len(data))
            self.assertEqual(finished,[4,3,2,1])
            self.assertEqual(len(commits),1)
            import xml.etree.ElementTree as ET
            parts=ET.fromstring(commits[0]).findall('Part')
            self.assertEqual([int(p.findtext('PartNumber')) for p in parts],[1,2,3,4])
            self.assertEqual([p.findtext('ETag').strip('"') for p in parts],[hashlib.md5(data[i:i+2]).hexdigest() for i in range(0,8,2)])

    def test_baidu_empty_rapid_cancel_duplicate_and_size_mismatch(self):
        client=FixtureClient('baidu',True)
        with self.assertRaisesRegex(nd.core.SyncError,'0 字节文件'):
            upload.upload(client,self.path,io.BytesIO(),0)
        with self.assertRaisesRegex(nd.core.SyncError,'大小不匹配'):
            upload.upload(client,self.path,io.BytesIO(self.data),5)
        with self.assertRaisesRegex(nd.core.SyncError,'取消'):
            upload.upload(client,self.path,io.BytesIO(self.data),4,stop=lambda:True)
        self.assertEqual(client.baidu.call_count,0)
        client.check_target.side_effect=nd.core.SyncError('目标已存在，不允许覆盖')
        with self.assertRaisesRegex(nd.core.SyncError,'不允许覆盖'):
            upload.upload(client,self.path,io.BytesIO(self.data),4)
        self.assertEqual(client.baidu.call_count,0)
        client.check_target.side_effect=None
        client.baidu.return_value={'return_type':2}
        with patch.object(upload,'_transport') as tx:
            self.assertEqual(upload.upload(client,self.path,io.BytesIO(self.data),4),{'submitted':True})
            tx.assert_not_called()

    def test_baidu_cookie_empty_upload_negotiation(self):
        client=FixtureClient('baidu',False)
        digest=hashlib.md5(b'').hexdigest()
        client.baidu.side_effect=[{'return_type':1,'uploadid':'session','block_list':[0]},{}]
        with patch.object(upload,'_transport',return_value={'md5':digest}) as tx:
            upload.upload(client,self.path,io.BytesIO(),0)
        self.assertEqual(tx.call_args.kwargs['files']['file'][1],b'')
        self.assertEqual(client.baidu.call_args.kwargs['data']['size'],0)
        self.assertEqual(json.loads(client.baidu.call_args.kwargs['data']['block_list']),[digest])

    def test_tianyi_metadata_rapid_before_read_and_fallback(self):
        md5=hashlib.md5(self.data).hexdigest();client=FixtureClient('tianyi')
        class Lazy(io.BytesIO):
            rapid_hashes={'md5':md5}
            rapid_used=False
            reads=0
            def read(self,n=-1):
                self.reads+=1
                return super().read(n)
        for hit in (True,False):
            body=Lazy(self.data);calls=[]
            def tx(method,url,**kw):
                calls.append((method,url))
                if url.endswith('getUserBriefInfo.action'):return {'sessionKey':'session'}
                if url.endswith('generateRsaKey.action'):return {'pubKey':'pub','pkId':'pk'}
                if url.endswith('initMultiUpload'):
                    self.assertEqual(body.reads,0)
                    return {'code':'SUCCESS','data':{'uploadFileId':'id','fileDataExists':int(hit)}}
                if url.endswith('getMultiUploadUrls'):
                    return {'code':'SUCCESS','uploadUrls':{'partNumber_1':{'requestURL':'https://cloudcube.wuxi.cn/obj','requestHeader':'Content-MD5=abcd=='}}}
                if method=='PUT':self.assertEqual(kw['data'],self.data);return {}
                return {'code':'SUCCESS'}
            with patch.object(upload,'_tianyi_sign',return_value=('params',{})),patch.object(upload,'_transport',side_effect=tx):
                upload.upload(client,self.path,body,len(self.data))
            self.assertEqual(body.rapid_used,hit)
            self.assertEqual(any(m=='PUT' for m,_ in calls),not hit)
            self.assertEqual(sum(url.endswith('initMultiUpload') for _,url in calls),1)
            if hit:self.assertEqual(body.reads,0)
            else:self.assertGreater(body.reads,0)

    def test_aliyun_rapid_uses_actual_source_proof(self):
        client=FixtureClient('aliyun')
        client.cfg['credential']='fixture-token'
        client.ensure_access=Mock();client.aliyun_drive=Mock(return_value='drive')
        client.aliyun=Mock(return_value={'file_id':'new','rapid_upload':True})
        class Lazy(io.BytesIO):
            rapid_hashes={'sha1':hashlib.sha1(b'abcd').hexdigest()}
            rapid_used=False
            def read(self,n=-1):raise AssertionError('rapid hit must not read whole source')
            def read_proof(self,start,length):return b'abcd'[start:start+length]
        body=Lazy(self.data)
        with patch.object(upload,'_transport',side_effect=AssertionError('rapid upload sent a part')):
            upload.upload(client,self.path,body,len(self.data))
        args=client.aliyun.call_args.kwargs;offset=int(hashlib.md5(b'fixture-token').hexdigest()[:16],16)%4
        self.assertEqual(args['content_hash'],hashlib.sha1(self.data).hexdigest())
        self.assertEqual(args['proof_code'],base64.b64encode(self.data[offset:]).decode())
        self.assertTrue(body.rapid_used)

    def test_native_copy_request_shapes(self):
        for provider in ('tianyi','baidu','aliyun','115'):
            with self.subTest(provider=provider):
                client=nd.Client({'provider':provider,'credential':'BDUSS=fixture' if provider=='baidu' else 'fixture','root':'0' if provider!='baidu' else '/root',**({'auth_mode':'cookie'} if provider=='baidu' else {})})
                client.lookup=Mock(return_value={'id':'123','path':'a.txt','name':'a.txt','directory':False})
                client.check_target=Mock(return_value=('folder','a.txt','456'))
                client.tianyi=Mock();client.manager=Mock();client.aliyun=Mock();client.aliyun_drive=Mock(return_value='789');client.p115=Mock()
                client.mutate('copy','a.txt','123','folder/a.txt')
                if provider=='tianyi':
                    form=client.tianyi.call_args.kwargs['data'];self.assertEqual(form['type'],'COPY');self.assertEqual(form['targetFolderId'],'456');self.assertEqual(json.loads(form['taskInfos'])[0]['fileId'],'123')
                elif provider=='baidu':self.assertEqual(client.manager.call_args.args[0],'copy')
                elif provider=='aliyun':self.assertEqual(client.aliyun.call_args.args[0],'openFile/copy');self.assertFalse(client.aliyun.call_args.kwargs['auto_rename'])
                else:self.assertEqual(client.p115.call_args.kwargs['data'],{'pid':'456','file_id':'123','no_dupli':'1'})

    def test_tianyi_signatures_actual_multipart_data(self):
        from cryptography.hazmat.primitives import serialization,padding
        from cryptography.hazmat.primitives.asymmetric import rsa,padding as rsa_padding
        from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        public=base64.b64encode(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        client=FixtureClient('tianyi')
        client.check_target.return_value=('folder','你好.txt','folder-ID')
        calls=[]
        def transport(method,url,**kw):
            calls.append((method,url,kw))
            if url.endswith('getUserBriefInfo.action'):
                self.assertEqual(kw['headers']['Cookie'],'cookie=secret')
                return {'sessionKey':'session-secret'}
            if url.endswith('generateRsaKey.action'):
                return {'pubKey':public,'pkId':'pk-ID'}
            if method=='PUT':
                self.assertEqual(url,'https://cloudcube.wuxi.cn/obj?Signature=part-signature')
                self.assertIn('cloudcube.wuxi.cn',kw['exact'])
                self.assertNotIn('Cookie',kw['headers'])
                self.assertEqual(kw['headers'],{'Content-MD5':'abcd==','Date':'Mon, 01 Jan 2024 00:00:00 GMT'})
                self.assertEqual(kw['data'],self.data)
                return {}
            headers=kw['headers'];params=kw['params']['params']
            self.assertNotIn('Cookie',headers)
            self.assertEqual(headers['SessionKey'],'session-secret')
            self.assertEqual(headers['PkId'],'pk-ID')
            secret=key.decrypt(base64.b64decode(headers['EncryptionText']),rsa_padding.PKCS1v15())
            decrypt=Cipher(algorithms.AES(secret[:16]),modes.ECB()).decryptor()
            padded=decrypt.update(bytes.fromhex(params))+decrypt.finalize()
            unpad=padding.PKCS7(128).unpadder()
            query=unpad.update(padded)+unpad.finalize()
            raw={k:v for k,v in (item.split('=',1) for item in query.decode().split('&'))}
            uri='/person/'+url.rsplit('/',1)[-1]
            expect=hmac.new(secret,f'SessionKey=session-secret&Operate=GET&RequestURI={uri}&Date={headers["X-Request-Date"]}&params={params}'.encode(),hashlib.sha1).hexdigest()
            self.assertEqual(headers['Signature'],expect)
            digest=hashlib.md5(self.data).hexdigest()
            if uri.endswith('initMultiUpload'):
                self.assertEqual(raw,{'parentFolderId':'folder-ID','fileName':quote('你好.txt'),'fileSize':'4','sliceSize':str(10*upload.MIB),'fileMd5':digest,'sliceMd5':digest})
                return {'code':'SUCCESS','data':{'uploadFileId':'upload-ID','fileDataExists':0}}
            if uri.endswith('getMultiUploadUrls'):
                self.assertEqual(raw,{'partInfo':'1-'+base64.b64encode(bytes.fromhex(digest)).decode(),'uploadFileId':'upload-ID'})
                return {'code':'SUCCESS','uploadUrls':{'partNumber_1':{'requestURL':'https://cloudcube.wuxi.cn/obj?Signature=part-signature','requestHeader':quote('Content-MD5=abcd==&Date=Mon, 01 Jan 2024 00:00:00 GMT')}}}
            self.assertEqual(raw,{'uploadFileId':'upload-ID','fileMd5':digest,'sliceMd5':digest,'lazyCheck':'1','opertype':'1','isLog':'0'})
            self.assertTrue(uri.endswith('commitMultiUploadFile'))
            return {'code':'SUCCESS'}
        with patch.object(upload,'_transport',side_effect=transport):
            self.assertEqual(upload.upload(client,'folder/你好.txt',io.BytesIO(self.data),4),{'submitted':True})
        self.assertEqual(len(calls),6)
        self.assertEqual([x[0] for x in calls],['GET','GET','GET','GET','PUT','GET'])
        for bad in ('Cookie=private','Host=evil.example','X-Cloud189-Date=valid%0d%0aevil'):
            with self.assertRaises(nd.core.SyncError):upload._tianyi_upload_headers(bad)

    def test_tianyi_403_commit_renews_session_and_reuses_uploaded_parts(self):
        client=FixtureClient('tianyi');client.directory=Mock(return_value='folder-ID');client.list=Mock(return_value=[])
        calls=[];commits=[];keys=[];sessions=[]
        def tx(method,url,**kw):
            calls.append((method,url))
            if url.endswith('getUserBriefInfo.action'):
                sessions.append(1);return {'sessionKey':'session-'+str(len(sessions))}
            if url.endswith('generateRsaKey.action'):
                keys.append(1);return {'pubKey':'pub','pkId':'pk-'+str(len(keys))}
            if method=='PUT':
                self.assertNotIn('Cookie',kw['headers']);return {}
            if url.endswith('initMultiUpload'):return {'code':'SUCCESS','data':{'uploadFileId':'upload-id','fileDataExists':0}}
            if url.endswith('getMultiUploadUrls'):
                return {'code':'SUCCESS','uploadUrls':{'partNumber_1':{'requestURL':'https://cloudcube.wuxi.cn/obj','requestHeader':'Content-MD5=abcd=='}}}
            self.assertTrue(url.endswith('commitMultiUploadFile'))
            form=kw['params']['params'];commits.append(form)
            self.assertEqual(form['opertype'],1);self.assertEqual(form['isLog'],0);self.assertEqual(form['uploadFileId'],'upload-id')
            if len(commits)==1:raise upload.UploadHTTPError(403,stage='提交文件')
            if len(commits)==2:
                self.assertEqual(kw['headers']['SessionKey'],'session-2')
                self.assertEqual(kw['headers']['PkId'],'pk-2')
                self.assertEqual(kw['headers']['Cookie'],'cookie=secret')
                raise upload.UploadHTTPError(403,stage='提交文件')
            self.assertEqual(set(form),{'uploadFileId','opertype','isLog'})
            return {'code':'SUCCESS'}
        def sign(uri,form,session,key,pk):return form,{'SessionKey':session,'PkId':pk}
        with patch.object(upload,'_tianyi_sign',side_effect=sign),patch.object(upload,'_transport',side_effect=tx),patch.object(nd,'transfer_backoff'):
            upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
        self.assertEqual(len(commits),3)
        self.assertEqual(sum(m=='PUT' for m,_ in calls),1)
        self.assertEqual(sum(url.endswith('initMultiUpload') for _,url in calls),1)

    def test_tianyi_commit_403_small_file_uses_single_upload_and_next_file_bypasses_parts(self):
        client=FixtureClient('tianyi');client.directory=Mock(return_value='folder-ID');client.list=Mock(return_value=[])
        calls=[];digest=hashlib.md5(self.data).hexdigest()
        def tx(method,url,**kw):
            calls.append((method,url))
            if url.endswith('getUserBriefInfo.action'):return {'sessionKey':'session'}
            if url.endswith('generateRsaKey.action'):return {'pubKey':'pub','pkId':'pk'}
            if url.endswith('initMultiUpload'):return {'code':'SUCCESS','data':{'uploadFileId':'upload-id','fileDataExists':0}}
            if url.endswith('getMultiUploadUrls'):
                return {'code':'SUCCESS','uploadUrls':{'partNumber_1':{'requestURL':'https://cloudcube.wuxi.cn/obj','requestHeader':'Content-MD5=abcd=='}}}
            if method=='PUT':return {}
            if url.endswith('commitMultiUploadFile'):raise upload.UploadHTTPError(403,stage='提交文件')
            self.assertEqual(url,'https://hb02.upload.cloud.189.cn/v1/DCIWebUploadAction')
            self.assertEqual(kw['files']['Filedata'][1],self.data)
            self.assertEqual(kw['data']['opertype'],'1')
            return {'MD5':digest}
        with patch.object(upload,'_tianyi_sign',side_effect=lambda uri,form,*_: (form,{})),patch.object(upload,'_transport',side_effect=tx),patch.object(nd,'transfer_backoff'):
            upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
            self.assertTrue(client._tianyi_small_direct)
            calls.clear()
            upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
            self.assertEqual([x[0] for x in calls],['POST'])

    def test_tianyi_rejected_commit_never_retries_visible_object(self):
        for matches in (True,False):
            client=FixtureClient('tianyi');client.directory=Mock(return_value='folder-ID')
            client.list=Mock(return_value=[{'name':'example.txt','directory':False,'size':len(self.data),'md5':hashlib.md5(self.data if matches else b'other').hexdigest()}])
            calls=[]
            def tx(method,url,**kw):
                calls.append(url)
                if url.endswith('getUserBriefInfo.action'):return {'sessionKey':'session'}
                if url.endswith('generateRsaKey.action'):return {'pubKey':'pub','pkId':'pk'}
                if url.endswith('initMultiUpload'):return {'code':'SUCCESS','data':{'uploadFileId':'id','fileDataExists':1}}
                raise upload.UploadHTTPError(403,stage='提交文件')
            with patch.object(upload,'_tianyi_sign',return_value=('params',{})),patch.object(upload,'_transport',side_effect=tx):
                if matches:upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
                else:
                    with self.assertRaisesRegex(nd.core.SyncError,'同名项目'):upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
            self.assertEqual(sum(u.endswith('commitMultiUploadFile') for u in calls),1)

    def test_tianyi_expired_rsa_renewed_before_signing_commit(self):
        client=FixtureClient('tianyi');calls=[]
        def tx(method,url,**kw):
            if url.endswith('getUserBriefInfo.action'):return {'sessionKey':'session'}
            if url.endswith('generateRsaKey.action'):
                calls.append(1);return {'pubKey':'pub','pkId':str(len(calls)),'expire':1}
            if url.endswith('initMultiUpload'):return {'code':'SUCCESS','data':{'uploadFileId':'id','fileDataExists':1}}
            self.assertEqual(kw['headers']['PkId'],'2')
            return {'code':'SUCCESS'}
        with patch.object(upload,'_tianyi_sign',side_effect=lambda uri,form,session,key,pk:(form,{'PkId':pk})),patch.object(upload,'_transport',side_effect=tx):
            upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
        self.assertEqual(len(calls),2)

    def test_tianyi_parallel_signed_parts_commit_after_all(self):
        import threading,time
        client=FixtureClient('tianyi');client._transfer_workers=4
        part=10*upload.MIB;raw=b''.join(bytes([i])*part for i in range(4));barrier=threading.Barrier(4)
        finished=set();commits=[]
        def transport(method,url,**kw):
            if method=='PUT':
                i=int(url.rsplit('=',1)[-1]);body=kw['data']
                self.assertEqual(body,raw[(i-1)*part:i*part]);barrier.wait(3)
                finished.add(i);return {}
            action=url.rsplit('/',1)[-1]
            form=kw['params']['params']
            if action=='initMultiUpload':return {'code':'SUCCESS','data':{'uploadFileId':'session','fileDataExists':0}}
            if action=='getMultiUploadUrls':
                i=int(form['partInfo'].split('-')[0]);digest=hashlib.md5(raw[(i-1)*part:i*part]).digest()
                self.assertEqual(form['partInfo'],str(i)+'-'+base64.b64encode(digest).decode())
                return {'code':'SUCCESS','uploadUrls':{f'partNumber_{i}':{'requestURL':f'https://cloudcube.wuxi.cn/obj?part={i}','requestHeader':quote('Content-MD5=abcd==&Date=Mon, 01 Jan 2024 00:00:00 GMT')}}}
            self.assertEqual(action,'commitMultiUploadFile');self.assertEqual(finished,{1,2,3,4});commits.append(form)
            return {'code':'SUCCESS'}
        with patch.object(upload,'_tianyi_portal',side_effect=[{'sessionKey':'session'},{'pubKey':'pub','pkId':'pk'}]),patch.object(upload,'_tianyi_sign',side_effect=lambda uri,form,*_: (form,{})),patch.object(upload,'_transport',side_effect=transport),patch.object(nd,'transfer_buffer_budget',return_value=128*upload.MIB):
            upload.upload(client,self.path,io.BytesIO(raw),len(raw))
        self.assertEqual(len(commits),1)

    def test_aliyun_and_115_parallel_parts_finish_once(self):
        import threading,re
        part=20*upload.MIB;raw=b'a'*part+b'b'*part
        client=FixtureClient('aliyun');client._transfer_workers=4;client.aliyun_drive=Mock(return_value='drive')
        parts=[{'part_number':i,'upload_url':f'https://example.aliyundrive.net/upload?p={i}'} for i in (1,2)]
        commits=[];finished=set();barrier=threading.Barrier(2)
        def ali(action,**kw):
            if action=='openFile/create':return {'file_id':'file1','upload_id':'upload1','part_info_list':parts}
            self.assertEqual(action,'openFile/complete');self.assertEqual(finished,{1,2});commits.append(action);return {}
        def ali_put(method,url,**kw):
            i=int(url.rsplit('=',1)[-1]);self.assertEqual(kw['data'],raw[(i-1)*part:i*part]);barrier.wait(3);finished.add(i);return {}
        client.aliyun=ali
        with patch.object(upload,'_transport',side_effect=ali_put),patch.object(nd,'transfer_buffer_budget',return_value=128*upload.MIB):
            upload.upload(client,self.path,io.BytesIO(raw),len(raw))
        self.assertEqual(commits,['openFile/complete'])
        client=FixtureClient('115');client._transfer_workers=4;finished=set();commits=[];barrier=threading.Barrier(2)
        def api(method,action,**kw):
            if action=='upload/init':return {'data':{'status':1,'bucket':'example-bucket','object':'sample','callback':{'callback':'{}','callback_var':'{}'}}}
            return {'data':{'endpoint':'https://oss-cn-beijing.aliyuncs.com','AccessKeyId':'example-id','AccessKeySecret':'example-secret','SecurityToken':'example-token'}}
        client.p115=api
        response=Mock();response.status_code=200;response.iter_content.return_value=[b'<InitiateMultipartUploadResult><UploadId>session</UploadId></InitiateMultipartUploadResult>'];response.__enter__=Mock(return_value=response);response.__exit__=Mock()
        def oss(method,url,**kw):
            if method=='PUT':
                i=int(re.search(r'partNumber=(\d+)',url).group(1));data=kw['data']
                self.assertEqual(data,raw[(i-1)*part:i*part]);barrier.wait(3);finished.add(i);return {'ETag':'"'+hashlib.md5(data).hexdigest()+'"'}
            self.assertEqual(finished,{1,2});commits.append(kw['data']);return {}
        with patch.object(upload.requests.Session,'request',return_value=response),patch.object(upload,'_transport',side_effect=oss),patch.object(nd,'transfer_buffer_budget',return_value=128*upload.MIB):
            upload.upload(client,self.path,io.BytesIO(raw),len(raw))
        self.assertEqual(len(commits),1)
        self.assertLess(commits[0].index(b'<PartNumber>1'),commits[0].index(b'<PartNumber>2'))

    def test_tianyi_initialization_511_renews_once_never_retries_commit(self):
        client=FixtureClient('tianyi')
        rejected=upload.UploadHTTPError(511,stage='初始化上传')
        portal=Mock(side_effect=[{'sessionKey':'first'},{'sessionKey':'second'}])
        with patch.object(upload,'_tianyi_portal',portal),patch.object(upload,'_tianyi_multipart',side_effect=[rejected,None]) as multipart:
            upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
            self.assertEqual([c.args[5] for c in multipart.call_args_list],['first','second'])
            self.assertEqual(portal.call_count,2)
        with patch.object(upload,'_tianyi_portal',return_value={'sessionKey':'session'}),patch.object(upload,'_tianyi_multipart',side_effect=upload.UploadHTTPError(511,stage='提交文件')) as multipart:
            with self.assertRaisesRegex(nd.core.SyncError,'上传会话授权被拒绝'):upload.upload(client,self.path,io.BytesIO(self.data),len(self.data))
            multipart.assert_called_once()

    def test_tianyi_empty_fast_upload_and_601_fallback(self):
        client=FixtureClient('tianyi')
        client.directory=Mock(return_value='folder-ID')
        client.list=Mock(return_value=[])
        digest=hashlib.md5(b'').hexdigest()
        actual_forms=[]
        def sign(uri,form,*args):
            actual_forms.append((uri,dict(form)))
            return 'params',{'SessionKey':'session'}
        def transport(method,url,**kw):
            if url.endswith('getUserBriefInfo.action'):return {'sessionKey':'session'}
            if url.endswith('generateRsaKey.action'):return {'pubKey':'pub','pkId':'pk'}
            if url.endswith('initMultiUpload'):
                return {'code':'SUCCESS','data':{'uploadFileId':'id','fileDataExists':0}}
            if url.endswith('getMultiUploadUrls'):
                return {'code':'SUCCESS','uploadUrls':{'partNumber_1':{'requestURL':'https://hb.upload.cloud.189.cn/object','requestHeader':'Content-MD5='+base64.b64encode(bytes.fromhex(digest)).decode()}}}
            if method=='PUT':
                self.assertEqual(kw['data'],b'');return {}
            if url.endswith('commitMultiUploadFile'):raise upload.UploadHTTPError(601,stage='提交文件')
            self.assertEqual(url,'https://hb02.upload.cloud.189.cn/v1/DCIWebUploadAction')
            self.assertEqual(kw['files']['Filedata'][1],b'')
            self.assertEqual(kw['data']['opertype'],'1')
            self.assertEqual(kw['data']['sessionKey'],'session')
            return {'MD5':digest.upper()}
        with patch.object(upload,'_tianyi_sign',side_effect=sign),patch.object(upload,'_transport',side_effect=transport) as tx:
            upload.upload(client,self.path,io.BytesIO(),0)
        self.assertEqual(actual_forms[0][1]['fileSize'],0)
        self.assertNotIn('lazyCheck',actual_forms[0][1])
        self.assertEqual(actual_forms[1][1]['partInfo'],'1-'+base64.b64encode(bytes.fromhex(digest)).decode())
        self.assertEqual(actual_forms[2][1]['fileMd5'],digest)
        self.assertEqual(actual_forms[2][1]['isLog'],0)
        self.assertEqual(tx.call_args.args[0],'POST')
        client.list.assert_called_once_with('folder')

    def test_tianyi_commit_601_already_visible_does_not_repeat(self):
        client=FixtureClient('tianyi')
        client.directory=Mock(return_value='folder-ID')
        client.list=Mock(return_value=[{'name':'example.txt','directory':False,'size':0}])
        with patch.object(upload,'_tianyi_portal',return_value={'sessionKey':'session'}),patch.object(upload,'_tianyi_multipart',side_effect=upload.UploadHTTPError(601)),patch.object(upload,'_tianyi_empty_direct') as direct:
            upload.upload(client,self.path,io.BytesIO(),0)
        direct.assert_not_called()

    def test_quark_signatures_two_parts_and_finish(self):
        client=FixtureClient('quark')
        pre={'task_id':'task','obj_key':'folder/key','upload_url':'http://oss-cn-test.aliyuncs.com',
             'bucket':'my-bucket','upload_id':'upload123','auth_info':'auth',
             'callback':{'callbackUrl':'https://drive.quark.cn/callback','callbackBody':'fixture'}}
        client.quark.side_effect=[{'data':pre,'metadata':{'part_size':2}}, {'data':{'finish':False}},
                                  {'data':{'auth_key':'auth1'}},{'data':{'auth_key':'auth2'}},{'data':{'auth_key':'auth3'}},{}]
        etags=[hashlib.md5(self.data[:2]).hexdigest(),hashlib.md5(self.data[2:]).hexdigest()]
        with patch.object(upload,'_transport',side_effect=[{'ETag':'"'+etags[0]+'"'},{'ETag':'"'+etags[1]+'"'},{}]) as tx:
            self.assertEqual(upload.upload(client,self.path,io.BytesIO(self.data),4),{'submitted':True})
        steps=[x.args[1] for x in client.quark.call_args_list]
        self.assertEqual(steps,['file/upload/pre','file/update/hash','file/upload/auth','file/upload/auth','file/upload/auth','file/upload/finish'])
        self.assertFalse(client.quark.call_args_list[0].kwargs['json_data']['same_path_reuse'])
        self.assertEqual(client.quark.call_args_list[1].kwargs['json_data'],{'md5':hashlib.md5(self.data).hexdigest(),'sha1':hashlib.sha1(self.data).hexdigest(),'task_id':'task'})
        for i,call in enumerate(tx.call_args_list[:2],1):
            self.assertEqual(call.args,('PUT','https://my-bucket.oss-cn-test.aliyuncs.com/folder/key'))
            self.assertEqual(call.kwargs['data'],self.data[(i-1)*2:i*2])
            self.assertEqual(call.kwargs['params'],{'partNumber':i,'uploadId':'upload123'})
            self.assertNotIn('Cookie',call.kwargs['headers'])
            meta=client.quark.call_args_list[i+1].kwargs['json_data']['auth_meta']
            self.assertTrue(meta.endswith(f'/my-bucket/folder/key?partNumber={i}&uploadId=upload123'))
        commit=tx.call_args_list[-1]
        self.assertEqual(commit.args[0],'POST')
        body=commit.kwargs['data']
        for etag in etags:self.assertIn(etag.encode(),body)
        self.assertEqual(commit.kwargs['headers']['Content-MD5'],base64.b64encode(hashlib.md5(body).digest()).decode())
        cb=json.loads(base64.b64decode(commit.kwargs['headers']['x-oss-callback']))
        self.assertEqual(cb,pre['callback'])
        self.assertEqual(client.quark.call_args_list[-1].kwargs['json_data'],{'obj_key':'folder/key','task_id':'task'})
        for bad in ('http://127.0.0.1','https://evil.example','https://aliyuncs.com.evil.example','https://foo.aliyuncs.com:1234','https://foo.aliyuncs.com/x'):
            with self.assertRaises(nd.core.SyncError):upload._quark_oss({**pre,'upload_url':bad})

    def test_quark_zero_byte_and_refresh_rejected_part(self):
        for provider in ('quark','uc'):
            client=FixtureClient(provider)
            pre={'task_id':'task','obj_key':'folder/key','upload_url':'https://oss-cn-test.aliyuncs.com',
                 'bucket':'my-bucket','upload_id':'upload123','auth_info':'auth',
                 'callback':{'callbackUrl':'https://drive.quark.cn/callback','callbackBody':'fixture'}}
            client.quark.side_effect=[{'data':pre,'metadata':{'part_size':2}}, {'data':{'finish':False}},
                                      {'data':{'auth_key':'old'}},{'data':{'auth_key':'fresh'}},{'data':{'auth_key':'commit'}},{}]
            with patch.object(upload,'_transport',side_effect=[upload.UploadHTTPError(403,'ExpiredToken'),
                    {'ETag':'"'+hashlib.md5(b'').hexdigest()+'"'},{}]) as tx:
                upload.upload(client,self.path,io.BytesIO(),0)
            self.assertEqual(tx.call_count,3)
            self.assertEqual([c.kwargs['data'] for c in tx.call_args_list[:2]],[b'',b''])
            self.assertEqual([c.kwargs['headers']['Authorization'] for c in tx.call_args_list[:2]],['old','fresh'])
    def test_aliyun_empty_object_without_upload_session(self):
        client=FixtureClient('aliyun')
        client.aliyun_drive=Mock(return_value='drive')
        client.aliyun=Mock(return_value={'file_id':'id','size':0})
        with patch.object(upload,'_transport') as tx:
            upload.upload(client,self.path,io.BytesIO(),0)
        tx.assert_not_called()
        self.assertEqual(client.aliyun.call_count,1)
        self.assertEqual(client.aliyun.call_args.kwargs['size'],0)

    def test_tianyi_pooled_requests_never_share_headers_or_cookies_between_hosts(self):
        sessions=[]
        def new():
            session=Mock();sessions.append(session)
            response=Mock(status_code=200,headers={'ETag':'fixture'})
            response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
            response.iter_content.return_value=[]
            session.request.return_value=response
            return session
        pool=upload.UploadSessions()
        with patch.object(upload.requests,'Session',side_effect=new):
            for _ in range(2):
                upload._transport('PUT','https://cloudcube.wuxi.cn/part',domains=('189.cn',),exact=nd.DOWNLOAD_EXACT['tianyi'],data=self.data,pool=pool)
            upload._transport('GET','https://upload.cloud.189.cn/person/commitMultiUploadFile',domains=('upload.cloud.189.cn',),headers={'Cookie':'fixture'},pool=pool)
            upload._transport('PUT','https://cloudcube.telecomjs.com/part',domains=('189.cn',),exact=nd.DOWNLOAD_EXACT['tianyi'],data=self.data,pool=pool)
        self.assertEqual(len(sessions),3)
        self.assertEqual(sessions[0].request.call_count,2)
        self.assertTrue(all('Cookie' not in c.kwargs['headers'] for c in sessions[0].request.call_args_list))
        self.assertGreaterEqual(sessions[0].cookies.clear.call_count,4)
        pool.close()
        for session in sessions:session.close.assert_called_once()

    def test_tianyi_signed_content_length_must_match_exact_payload(self):
        self.assertEqual(upload._tianyi_upload_headers('Content-Length=4&Content-MD5=abc==',4)['Content-Length'],'4')
        with self.assertRaises(nd.core.SyncError):upload._tianyi_upload_headers('Content-Length=5',4)
        with self.assertRaises(nd.core.SyncError):upload._tianyi_upload_headers('Host=evil.example',4)

    def test_tianyi_inline_archive_part_hashes_avoid_second_read(self):
        import archive_backup as backup
        import tempfile
        size=10*upload.MIB+123
        raw=b'x'*size
        with tempfile.TemporaryFile() as file:
            writer=backup.DirectSpool(file,0,None,True,True)
            writer.write(raw[:765]);writer.write(raw[765:])
            file.rapid_hashes=writer.fingerprints()
            file.multipart_hashes=writer.multipart_fingerprints(size)
            self.assertEqual(upload._known_parts(file,size,10*upload.MIB),
                             [hashlib.md5(raw[:10*upload.MIB]).hexdigest(),hashlib.md5(raw[10*upload.MIB:]).hexdigest()])
            client=FixtureClient('tianyi');puts=[]
            def tx(method,url,**kw):
                if url.endswith('getUserBriefInfo.action'):return {'sessionKey':'session'}
                if url.endswith('generateRsaKey.action'):return {'pubKey':'pub','pkId':'pk'}
                if url.endswith('initMultiUpload'):return {'code':'SUCCESS','data':{'uploadFileId':'id','fileDataExists':0}}
                if url.endswith('getMultiUploadUrls'):
                    i=int(kw['params']['params']['partInfo'].split('-')[0])
                    return {'code':'SUCCESS','uploadUrls':{'partNumber_'+str(i):{'requestURL':'https://cloudcube.wuxi.cn/'+str(i),'requestHeader':'Content-MD5=fixture'}}}
                if method=='PUT':puts.append(len(kw['data']));return {}
                return {'code':'SUCCESS'}
            with patch.object(upload,'_tianyi_sign',side_effect=lambda uri,form,*_: (form,{})),patch.object(upload,'_transport',side_effect=tx),patch.object(upload,'_hashes',side_effect=AssertionError('extra hash pass')):
                upload.upload(client,self.path,file,size)
            self.assertEqual(puts,[10*upload.MIB,123])

    def test_signed_part_does_not_retry_other_errors(self):
        send=Mock(side_effect=upload.UploadHTTPError(500))
        with self.assertRaises(upload.UploadHTTPError):upload._signed_part(send,lambda:False)
        send.assert_called_once_with(0)

    def test_tianyi_signed_cloudcube_upload_exact_only(self):
        session=Mock();response=Mock(status_code=200,headers={'ETag':'fixture'})
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False)
        session.request.return_value=response
        domains=('189.cn','ctyun.cn','ctyuncdn.cn')
        with patch.object(upload.requests,'Session',return_value=session):
            for host in nd.DOWNLOAD_EXACT['tianyi']:
                url='https://'+host+'/signed?Signature=part-signature'
                upload._transport('PUT',url,domains=domains,exact=nd.DOWNLOAD_EXACT['tianyi'],headers={'Content-MD5':'fixture'},data=self.data)
                self.assertEqual(session.request.call_args.args,('PUT',url))
                self.assertFalse(session.request.call_args.kwargs['allow_redirects'])
                self.assertNotIn('Cookie',session.request.call_args.kwargs['headers'])
            for url in ('https://other.wuxi.cn/key','https://sub.cloudcube.wuxi.cn/key','https://cloudcube.wuxi.cn.evil.example/key','http://cloudcube.wuxi.cn/key'):
                with self.assertRaisesRegex(nd.core.SyncError,'上传地址'):
                    upload._transport('PUT',url,domains=domains,exact=nd.DOWNLOAD_EXACT['tianyi'],data=self.data)
            with self.assertRaisesRegex(nd.core.SyncError,'上传地址'):
                upload._transport('PUT','https://cloudcube.wuxi.cn/key',domains=('aliyuncs.com',),data=self.data)
            self.assertEqual(session.request.call_count,2)

    def test_transport_no_redirect_or_untrusted_host(self):
        session=Mock();response=Mock(status_code=302)
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False)
        session.request.return_value=response
        with patch.object(upload.requests,'Session',return_value=session):
            with self.assertRaisesRegex(nd.core.SyncError,'HTTP 302'):
                upload._transport('PUT','https://trusted.aliyuncs.com/key',domains=('aliyuncs.com',),data=b'file')
            self.assertFalse(session.request.call_args.kwargs['allow_redirects'])
            self.assertFalse(session.trust_env)
            with self.assertRaises(nd.core.SyncError):
                upload._transport('PUT','https://evil.example/key',domains=('aliyuncs.com',),data=b'file')
            self.assertEqual(session.request.call_count,1)

if __name__=='__main__':unittest.main()
