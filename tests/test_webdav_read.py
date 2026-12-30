import unittest
import json
from unittest.mock import Mock,patch
from contextlib import contextmanager
import socket
import webdav_read as rd
import main as core
import storage_manager as sm

class Response:
    def __init__(self,status,headers=None,data=b''):
        self.status_code=status;self.headers=headers or {};self.data=data;self.closed=False
    def __enter__(self):return self
    def __exit__(self,*args):self.closed=True
    def iter_content(self,n):yield self.data

class RedirectTests(unittest.TestCase):
    def test_relative_redirect_retains_session_and_range(self):
        session=Mock();a=Response(302,{'Location':'/files/photo.jpg'});b=Response(206,{},b'abc')
        session.get.side_effect=[a,b]
        with rd.open_read(session,'https://dav.test/a',{'Range':'bytes=0-2'},5,True) as r:self.assertEqual(r.data,b'abc')
        self.assertTrue(a.closed and b.closed)
        self.assertEqual(session.get.call_args.args[0],'https://dav.test/files/photo.jpg')
        self.assertEqual(session.get.call_args.kwargs['headers']['Range'],'bytes=0-2')
    def test_signed_external_redirect_uses_isolated_transport(self):
        session=Mock();session.get.return_value=Response(302,{'Location':'https://cdn.test/file?signature=secret'})
        @contextmanager
        def public(url,headers,timeout):
            self.assertEqual(url,'https://cdn.test/file?signature=secret')
            self.assertEqual(headers,{'Range':'bytes=2-4'})
            yield Response(206,{},b'abc')
        with patch.object(rd,'public_get',side_effect=public):
            with rd.open_read(session,'https://dav.test/a',{'Range':'bytes=2-4','Authorization':'bad','Cookie':'bad'},5,False) as r:self.assertEqual(r.status_code,206)
        self.assertEqual(session.get.call_count,1)
    def test_private_and_downgrade_blocked(self):
        session=Mock()
        session.get.return_value=Response(302,{'Location':'http://dav.test/a'})
        with self.assertRaises(core.SyncError):
            with rd.open_read(session,'https://dav.test/a',{},5,True):pass
        for ip in ('127.0.0.1','192.168.1.1','169.254.169.254','::1','224.0.0.1'):
            with patch.object(rd.socket,'getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,443))]):
                with self.assertRaises(core.SyncError):rd.public_addresses('cdn.test',443)
    def test_public_ip_pinned_and_tls_hostname(self):
        raw=Mock(status=200,headers={});pool=Mock();pool.urlopen.return_value=raw
        with patch.object(rd,'public_addresses',return_value=['8.8.8.8']),patch.object(rd.urllib3,'HTTPSConnectionPool',return_value=pool) as factory:
            with rd.public_get('https://cdn.test/file?q=1',{'Range':'bytes=0-5'},5) as r:self.assertEqual(r.status_code,200)
        self.assertEqual(factory.call_args.args,('8.8.8.8',))
        self.assertEqual(factory.call_args.kwargs['server_hostname'],'cdn.test')
        self.assertEqual(factory.call_args.kwargs['assert_hostname'],'cdn.test')
        self.assertEqual(pool.urlopen.call_args.args,('GET','/file?q=1'))
        self.assertEqual(pool.urlopen.call_args.kwargs['headers']['Host'],'cdn.test')
        raw.close.assert_called_once();pool.close.assert_called_once()
    def test_storage_stream_302(self):
        session=Mock();session.get.side_effect=[Response(302,{'Location':'/new'}),Response(200,{},b'photo')]
        from types import SimpleNamespace
        storage=SimpleNamespace(kind='webdav',cfg={'url':'https://dav.test','timeout':5,'verify_ssl':True},client=SimpleNamespace(session=session))
        out=bytearray();self.assertEqual(sm.stream_file(storage,'photo.jpg',out.extend),5);self.assertEqual(out,b'photo')
    def test_loop_and_missing_location(self):
        session=Mock();session.get.return_value=Response(302,{'Location':'/a'})
        with self.assertRaises(core.SyncError):
            with rd.open_read(session,'https://dav.test/a',{},5,True):pass
        session.get.return_value=Response(302)
        with self.assertRaises(core.SyncError):
            with rd.open_read(session,'https://dav.test/a',{},5,True):pass

    def test_discover_direct_does_not_read_or_fetch_external_body(self):
        session=Mock();first=Response(302,{'Location':'/new'});second=Response(302,{'Location':'https://cdn.test/file?sig=abc#ignored'})
        session.get.side_effect=[first,second]
        with patch.object(rd,'public_addresses',return_value=['8.8.8.8']),patch.object(rd,'public_get',side_effect=AssertionError('must not proxy')):
            self.assertEqual(rd.discover_direct(session,'https://dav.test/file',5,True),'https://cdn.test/file?sig=abc')
        self.assertEqual(session.get.call_count,2);self.assertTrue(first.closed and second.closed)
    def test_discover_direct_falls_back_on_proxy_or_unsafe_address(self):
        session=Mock();session.get.return_value=Response(200)
        self.assertIsNone(rd.discover_direct(session,'https://dav.test/file',5,True))
        session.get.return_value=Response(302,{'Location':'http://cdn.test/file'})
        self.assertIsNone(rd.discover_direct(session,'https://dav.test/file',5,True))
        session.get.return_value=Response(302,{'Location':'https://127.0.0.1/file'})
        with patch.object(rd,'public_addresses',side_effect=core.SyncError('private')):
            with self.assertRaises(core.SyncError):rd.discover_direct(session,'https://dav.test/file',5,True)


    def test_openlist_proxy_uses_api_and_anonymous_range(self):
        import json
        cfg={'url':'https://dav.test/openlist/dav/folder','verify_ssl':True,'timeout':5,'username':'user','password':'secret'}
        auth=Mock();anon=Mock();auth.__enter__=Mock(return_value=auth);auth.__exit__=Mock(return_value=False)
        anon.__enter__=Mock(return_value=anon);anon.__exit__=Mock(return_value=False)
        link='https://dav.test/openlist/p/root/folder/video.mp4?sign=file-only'
        auth.post.side_effect=[Response(200,data=json.dumps({'code':200,'data':{'token':'jwt-secret'}}).encode()),Response(200,data=json.dumps({'code':200,'data':{'name':'video.mp4','is_dir':False,'raw_url':link}}).encode())]
        anon.get.return_value=Response(206,{'Content-Type':'video/mp4'})
        with patch.object(rd.requests,'Session',side_effect=[auth,anon]):
            self.assertEqual(rd.openlist_proxy_url(cfg,'video.mp4'),link)
        self.assertEqual(auth.post.call_args.args[0],'https://dav.test/openlist/api/fs/get')
        self.assertEqual(auth.post.call_args.kwargs['json']['path'],'/folder/video.mp4')
        self.assertEqual(auth.post.call_args.kwargs['headers'],{'Authorization':'jwt-secret'})
        self.assertEqual(anon.get.call_args.kwargs['headers'],{'Range':'bytes=0-0','Accept-Encoding':'identity'})
        self.assertFalse(anon.get.call_args.kwargs['allow_redirects'])
    def test_openlist_does_not_accept_external_or_non_proxy_link(self):
        import json
        cfg={'url':'https://dav.test/dav','verify_ssl':True,'timeout':5,'username':'','password':''}
        for link in ('https://cdn.test/video.mp4','https://dav.test/d/video.mp4','https://dav.test/p/video.mp4?token=jwt','https://dav.test/p/other.mp4'):
            s=Mock();s.__enter__=Mock(return_value=s);s.__exit__=Mock(return_value=False)
            s.post.return_value=Response(200,data=json.dumps({'code':200,'data':{'name':'video.mp4','is_dir':False,'raw_url':link}}).encode())
            with patch.object(rd.requests,'Session',return_value=s):
                self.assertIsNone(rd.openlist_proxy_url(cfg,'video.mp4'))
            s.get.assert_not_called()


    def test_openlist_force_uses_verified_account_root_when_web_proxy_off(self):
        cfg={'url':'https://dav.test/dav','verify_ssl':True,'timeout':5,'username':'','password':''}
        def result(data):return Response(200,data=json.dumps({'code':200,'data':data}).encode())
        import json
        api=Mock();anon=Mock()
        for session in (api,anon):
            session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False)
        api.post.return_value=result({'name':'视频.mp4','is_dir':False,'raw_url':'https://cdn.test/video','sign':'file-sign'})
        api.get.return_value=result({'base_path':'/private'})
        anon.get.return_value=Response(206,{'Content-Type':'video/mp4'})
        with patch.object(rd.requests,'Session',side_effect=[api,anon]):
            link=rd.openlist_proxy_url(cfg,'视频.mp4')
        self.assertEqual(link,'https://dav.test/p/private/%E8%A7%86%E9%A2%91.mp4?force=1&d=1&sign=file-sign')
        self.assertEqual(api.get.call_args.args[0],'https://dav.test/api/me')
        self.assertEqual(anon.get.call_args.args[0],link)


class ManualWebDAVDeleteTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        self.session=Mock()
        self.storage=SimpleNamespace(kind='webdav',cfg={'url':'https://dav.test/dav','timeout':5,'verify_ssl':True,'username':'test'},client=SimpleNamespace(session=self.session))
        self.path='百度/穿越时空的思念1.mp3.zip'
        self.date='Sun, 27 Dec 2026 10:00:00 GMT'
        self.entry={'path':self.path,'directory':False,'size':3,'modified':self.date}
        self.listing=patch.object(sm,'find_entry',return_value=self.entry)
        self.lookup=self.listing.start();self.addCleanup(self.listing.stop)
        self.session.get.return_value=Response(200,{'Last-Modified':self.date},b'abc')
        self.session.request.return_value=Response(204)

    def stat(self):
        return sm.operate(self.storage,{'action':'stat','path':self.path,'delete_check':True})

    def delete(self,stat,compat=False,confirm=True):
        return sm.operate(self.storage,{'action':'delete','path':self.path,'version':stat['version'],'allow_compat_delete':compat,'confirm':confirm})

    def test_missing_etag_requires_confirmation_and_compatibility(self):
        stat=self.stat()
        self.assertTrue(stat['webdav_compat_delete']);self.assertEqual(stat['size'],3)
        self.assertTrue(stat['version'].startswith('dav-delete:'))
        with self.assertRaises(core.SyncError):self.delete(stat)
        with self.assertRaises(core.SyncError):self.delete(stat,True,False)
        self.session.request.assert_not_called()
        self.lookup.side_effect=[self.entry,self.entry,None]
        self.assertEqual(self.delete(stat,True),{'ok':True})
        args,kwargs=self.session.request.call_args
        self.assertEqual(args,('DELETE',core.source_url(self.storage.cfg['url'],self.path)))
        self.assertEqual(kwargs['headers'],{'If-Unmodified-Since':self.date})
        self.assertFalse(kwargs['allow_redirects'])

    def test_weak_etag_and_no_timestamp(self):
        self.entry.pop('modified')
        self.session.get.return_value=Response(200,{'ETag':'W/"weak"'},b'abc')
        stat=self.stat();self.assertTrue(stat['webdav_compat_delete'])
        self.lookup.side_effect=[self.entry,self.entry,None]
        self.assertEqual(self.delete(stat,True),{'ok':True})
        self.assertEqual(self.session.request.call_args.kwargs['headers'],{})

    def test_strong_etag_preserves_if_match(self):
        self.session.get.return_value=Response(200,{'ETag':'"strong"'},b'abc')
        stat=self.stat();self.assertFalse(stat['webdav_compat_delete'])
        self.lookup.side_effect=[self.entry,self.entry,None]
        self.assertEqual(self.delete(stat),{'ok':True})
        self.assertEqual(self.session.request.call_args.kwargs['headers'],{'If-Match':'"strong"'})

    def test_rejects_content_change_same_size(self):
        stat=self.stat()
        self.session.get.return_value=Response(200,{'Last-Modified':self.date},b'xyz')
        with self.assertRaisesRegex(core.SyncError,'文件已变化'):self.delete(stat,True)
        self.session.request.assert_not_called()

    def test_rejects_file_replaced_by_directory_or_metadata_change(self):
        stat=self.stat()
        self.lookup.return_value=dict(self.entry,directory=True)
        with self.assertRaises(core.SyncError):self.delete(stat,True)
        self.lookup.side_effect=[self.entry,dict(self.entry,modified='later')]
        with self.assertRaises(core.SyncError):self.delete(stat,True)
        self.session.request.assert_not_called()

    def test_no_fallback_on_server_rejections_or_unconfirmed_deletion(self):
        stat=self.stat()
        for code in (403,405,412,423):
            with self.subTest(code=code):
                self.session.request.reset_mock()
                self.session.request.return_value=Response(code)
                with self.assertRaisesRegex(core.SyncError,str(code)):self.delete(stat,True)
                self.session.request.assert_called_once()
        self.session.request.return_value=Response(204)
        with self.assertRaisesRegex(core.SyncError,'仍存在'):self.delete(stat,True)

    def test_500_after_committed_delete_is_success_without_retry(self):
        stat=self.stat()
        self.session.request.return_value=Response(500)
        self.lookup.side_effect=[self.entry,self.entry,None]
        with patch.object(rd,'alist_delete_file') as native:
            self.assertEqual(self.delete(stat,True),{'ok':True})
            native.assert_not_called()
        self.session.request.assert_called_once()

    def test_500_unsupported_date_header_rechecks_and_retries_once(self):
        stat=self.stat()
        self.session.request.side_effect=[Response(500),Response(204)]
        self.lookup.side_effect=[self.entry,self.entry,self.entry,self.entry,self.entry,None]
        with patch.object(rd,'alist_delete_file',return_value=False):
            self.assertEqual(self.delete(stat,True),{'ok':True})
        self.assertEqual([c.kwargs['headers'] for c in self.session.request.call_args_list],[{'If-Unmodified-Since':self.date},{}])

    def test_changed_file_and_explicit_denial_never_retry(self):
        stat=self.stat()
        self.session.request.return_value=Response(500)
        self.session.get.side_effect=[Response(200,{'Last-Modified':self.date},b'abc'),Response(200,{'Last-Modified':self.date},b'xyz')]
        with patch.object(rd,'alist_delete_file',return_value=False):
            with self.assertRaisesRegex(core.SyncError,'文件已变化'):self.delete(stat,True)
        self.session.request.assert_called_once()
        self.session.get.side_effect=None
        self.session.request.reset_mock()
        self.session.request.return_value=Response(500,data=b'permission denied: secret https://example.test?token=private')
        with patch.object(rd,'alist_delete_file') as native:
            with self.assertRaisesRegex(core.SyncError,'拒绝删除权限') as exc:self.delete(stat,True)
            self.assertNotIn('secret',str(exc.exception));native.assert_not_called()
        self.session.request.assert_called_once()

    def test_strong_etag_500_never_relaxes_condition(self):
        self.session.get.return_value=Response(200,{'ETag':'"strong"'},b'abc')
        stat=self.stat()
        self.session.request.return_value=Response(500)
        with patch.object(rd,'alist_delete_file') as native:
            with self.assertRaisesRegex(core.SyncError,'HTTP 500'):self.delete(stat,True)
            native.assert_not_called()
        self.session.request.assert_called_once()
        self.assertEqual(self.session.request.call_args.kwargs['headers'],{'If-Match':'"strong"'})

    def test_plain_500_does_not_repeat_identical_delete(self):
        self.entry.pop('modified')
        self.session.get.return_value=Response(200,{},b'abc')
        stat=self.stat()
        self.session.request.return_value=Response(500)
        with patch.object(rd,'alist_delete_file',return_value=False):
            with self.assertRaisesRegex(core.SyncError,'HTTP 500'):self.delete(stat,True)
        self.session.request.assert_called_once()

    def test_native_fallback_checks_confirmed_version_and_final_absence(self):
        stat=self.stat()
        self.session.request.return_value=Response(500)
        def native(cfg,path,size,recheck):
            self.assertEqual(path,self.path);self.assertEqual(size,3)
            recheck()
            return True
        self.lookup.side_effect=[self.entry,self.entry,self.entry,self.entry,self.entry,None]
        with patch.object(rd,'alist_delete_file',side_effect=native):
            self.assertEqual(self.delete(stat,True),{'ok':True})
        self.session.request.assert_called_once()

    def test_redirected_download_does_not_use_cdn_etag_for_delete(self):
        self.session.get.return_value=Response(302,{'Location':'https://cdn.test/file'})
        @contextmanager
        def read(*args,**kwargs):yield Response(200,{'ETag':'"cdn"'},b'abc')
        with patch.object(rd,'open_read',side_effect=read):
            stat=self.stat();self.assertTrue(stat['webdav_compat_delete'])
            self.lookup.side_effect=[self.entry,self.entry,None]
            self.assertEqual(self.delete(stat,True),{'ok':True})
            self.assertNotIn('If-Match',self.session.request.call_args.kwargs['headers'])

    def test_generic_storage_apply_remains_strict_for_missing_etag(self):
        import file_manage as fm
        with self.assertRaisesRegex(core.SyncError,'强 ETag'):
            fm.Storage.apply(self.storage,self.path,None,None,delete=True)
        self.session.request.assert_not_called()


class FastManualWebDAVDeleteTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        self.session=Mock()
        self.storage=SimpleNamespace(kind='webdav',cfg={'url':'https://dav.test/dav','timeout':5,'verify_ssl':True,'username':'test'},client=SimpleNamespace(session=self.session))
        self.path='百度/大文件 1.zip';self.date='Sun, 27 Dec 2026 10:00:00 GMT'
        self.session.get.side_effect=AssertionError('fast deletion must not download file contents')

    def prop(self,etag=None,size=10*1024**3,modified=None,directory=False,href=None):
        from xml.sax.saxutils import escape
        url=core.source_url(self.storage.cfg['url'],self.path)
        fields='<D:resourcetype>'+('<D:collection/>' if directory else '')+'</D:resourcetype>'
        if size is not None:fields+='<D:getcontentlength>'+str(size)+'</D:getcontentlength>'
        if modified is not None:fields+='<D:getlastmodified>'+escape(modified)+'</D:getlastmodified>'
        if etag is not None:fields+='<D:getetag>'+escape(etag)+'</D:getetag>'
        return Response(207,data=('<D:multistatus xmlns:D="DAV:"><D:response><D:href>'+escape(href or url)+'</D:href><D:propstat><D:prop>'+fields+'</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>').encode())

    def stat(self):
        return sm.operate(self.storage,{'action':'stat','path':self.path,'delete_check':True,'fast_delete_check':True})

    def delete(self,stat,compat=False,fast=False,native=False):
        return sm.operate(self.storage,{'action':'delete','path':self.path,'version':stat['version'],'allow_compat_delete':compat,'allow_fast_compat_delete':fast,'allow_native_delete':native,'confirm':True})

    def test_manual_delete_ignores_changing_tags_without_downloading(self):
        for tag in ('"v1"',None,'W/"weak"'):
            self.session.request.side_effect=[self.prop(etag=tag,modified=self.date),self.prop(etag='"v2"',modified=self.date),Response(204),Response(404)]
            st=sm.operate(self.storage,dict(action='stat',path=self.path,manual_dav=True,delete_check=True))
            self.assertTrue(self.delete(st)['ok'])
            self.assertEqual(self.session.request.call_args_list[-2].kwargs['headers'],{})
        self.session.get.assert_not_called()

    def test_manual_native_move_no_etag_no_overwrite_no_download(self):
        from unittest.mock import patch
        import file_workspace as ws
        for directory in (False,True):
            for target in ('百度/新名.zip','其他/原名.zip'):
                self.session.request.reset_mock()
                self.session.request.side_effect=[self.prop(directory=directory),Response(404),self.prop(directory=directory,etag='"new"'),Response(201),Response(404),self.prop(directory=directory,href=core.source_url(self.storage.cfg['url'],target))]
                st=sm.operate(self.storage,dict(action='stat',path=self.path,manual_dav=True,directory=directory))
                with patch.object(ws,'dav_manual_rows',return_value=[]):
                    result=sm.operate(self.storage,dict(action='move',path=self.path,target=target,version=st['version'],directory=directory,confirm=True))
                self.assertTrue(result['native'])
                move=self.session.request.call_args_list[3]
                self.assertEqual(move.args[0],'MOVE')
                self.assertEqual(move.kwargs['headers'],{'Destination':core.source_url(self.storage.cfg['url'],target),'Overwrite':'F'})
                self.assertFalse(move.kwargs['allow_redirects'])
        self.session.get.assert_not_called()

    def test_manual_move_collisions_and_changed_size_never_mutate(self):
        target='百度/新名.zip'
        for lookup in ([self.prop(href=core.source_url(self.storage.cfg['url'],target))],[Response(404),self.prop(size=10)]):
            self.session.request.reset_mock()
            self.session.request.side_effect=[self.prop(),*lookup]
            st=sm.operate(self.storage,dict(action='stat',path=self.path,manual_dav=True))
            with self.assertRaises(core.SyncError):
                sm.operate(self.storage,dict(action='move',path=self.path,target=target,version=st['version'],confirm=True))
            self.assertTrue(all(c.args[0]=='PROPFIND' for c in self.session.request.call_args_list))

    def test_cross_move_no_tag_still_requires_verified_copy(self):
        from types import SimpleNamespace
        self.session.request.side_effect=[self.prop(size=3),self.prop(size=3),self.prop(size=3),Response(204),Response(404)]
        st=sm.operate(self.storage,dict(action='stat',path=self.path,manual_dav=True))
        self.storage.read=Mock(side_effect=[(b'abc',None),(b'abc','"new"')])
        dest=SimpleNamespace(kind='github',read=Mock(side_effect=[(None,None),(b'abc','sha')]),apply=Mock(),bounded=Mock())
        self.assertTrue(sm.transfer(self.storage,dest,dict(action='move',path=self.path,target='other',confirm=True,version=st['version']))['ok'])
        self.assertEqual(self.session.request.call_args_list[-2].args[0],'DELETE')

    def test_10gb_file_is_never_downloaded_and_uses_origin_if_match(self):
        self.session.request.side_effect=[self.prop(etag='"v1"'),self.prop(etag='"v1"'),Response(204),Response(404)]
        stat=self.stat();self.assertEqual(stat['size'],10*1024**3);self.assertFalse(stat['webdav_compat_delete'])
        self.assertEqual(self.delete(stat),{'ok':True})
        calls=self.session.request.call_args_list
        self.assertEqual([x.args[0] for x in calls],['PROPFIND','PROPFIND','DELETE','PROPFIND'])
        self.assertTrue(all(x.kwargs['headers']['Depth']=='0' for x in calls if x.args[0]=='PROPFIND'))
        self.assertEqual(calls[2].kwargs['headers'],{'If-Match':'"v1"'})
        self.assertTrue(all(not x.kwargs['allow_redirects'] for x in calls))
        self.session.get.assert_not_called()

    def test_missing_strong_etag_requires_explicit_fast_acknowledgment(self):
        self.session.request.side_effect=[self.prop(modified=self.date),self.prop(modified=self.date),self.prop(modified=self.date),Response(204),Response(404)]
        stat=self.stat();self.assertTrue(stat['webdav_fast_compat_delete'])
        with self.assertRaisesRegex(core.SyncError,'快速兼容删除'):self.delete(stat,compat=True)
        self.assertEqual(self.delete(stat,compat=True,fast=True),{'ok':True})
        self.assertEqual(self.session.request.call_args_list[-2].kwargs['headers'],{'If-Unmodified-Since':self.date})
        self.session.get.assert_not_called()

    def test_changed_metadata_or_type_prevents_delete(self):
        for other in (self.prop(modified=self.date,size=11),self.prop(modified='Mon, 28 Dec 2026 10:00:00 GMT'),self.prop(modified=self.date,directory=True),self.prop(etag='"other"',modified=self.date),Response(404)):
            with self.subTest(other=other):
                self.session.request.reset_mock()
                self.session.request.side_effect=[self.prop(modified=self.date),other]
                stat=self.stat()
                with self.assertRaises(core.SyncError):self.delete(stat,compat=True,fast=True)
                self.assertEqual([c.args[0] for c in self.session.request.call_args_list],['PROPFIND','PROPFIND'])

    def test_missing_metadata_falls_back_to_full_content_check(self):
        self.session.request.return_value=self.prop()
        self.session.get.side_effect=None
        self.session.get.return_value=Response(200,{},b'abc')
        with patch.object(sm,'find_entry',return_value={'path':self.path,'directory':False,'size':3}):
            stat=self.stat()
        self.assertTrue(stat['version'].startswith('dav-delete:'))
        self.assertFalse(stat['webdav_fast_compat_delete'])
        self.session.get.assert_called_once()

    def test_depth_zero_unsupported_falls_back_to_strict_parent_lookup(self):
        self.session.request.return_value=Response(405)
        with patch.object(sm,'find_entry',return_value={'path':self.path,'directory':False,'size':3,'modified':self.date}) as lookup:
            stat=self.stat()
        self.assertTrue(stat['webdav_fast_compat_delete']);lookup.assert_called_once_with(self.storage,self.path)
        self.session.get.assert_not_called()

    def test_reject_wrong_path_or_bad_xml(self):
        for response in (self.prop(href='https://evil.test/dav/other.zip'),self.prop(href='/dav/wrong.zip'),Response(207,data=b'<!DOCTYPE x><x/>'),Response(403)):
            with self.subTest(response=response):
                self.session.request.return_value=response
                with self.assertRaises(core.SyncError):self.stat()

    def test_native_fallback_rechecks_metadata_only_and_verifies_absence(self):
        self.session.request.side_effect=[self.prop(modified=self.date),self.prop(modified=self.date),Response(500),self.prop(modified=self.date),self.prop(modified=self.date),Response(404)]
        stat=self.stat()
        def native(cfg,p,size,recheck):
            self.assertEqual(p,self.path);self.assertEqual(size,10*1024**3);recheck();return True
        with patch.object(rd,'alist_delete_file',side_effect=native) as fallback:
            self.assertEqual(self.delete(stat,compat=True,fast=True),{'ok':True})
            fallback.assert_called_once()
        self.session.get.assert_not_called()

    def test_denial_and_precondition_failure_never_retry(self):
        for status in (403,412,423):
            with self.subTest(status=status):
                self.session.request.side_effect=[self.prop(modified=self.date),self.prop(modified=self.date),Response(status)]
                with patch.object(rd,'alist_delete_file') as native:
                    stat=self.stat()
                    with self.assertRaisesRegex(core.SyncError,str(status)):self.delete(stat,compat=True,fast=True)
                    native.assert_not_called()
        self.session.get.assert_not_called()



    def test_alist_345_lan_generic_500_strong_etag_uses_same_account_web_api(self):
        # The real reported configuration: AList 3.45.0, HTTP via LAN IP,
        # the web UI can delete, WebDAV returns a generic HTTP 500.
        self.storage.cfg.update(url='http://192.168.1.25:5244/dav',password='test-password')
        self.session.request.side_effect=[self.prop(etag='"origin"'),self.prop(etag='"origin"'),Response(500),self.prop(etag='"origin"'),self.prop(etag='"origin"'),Response(404)]
        def raw(data):
            response=Mock(status=200,headers={})
            response.stream.return_value=[json.dumps({'code':200,'data':data}).encode()]
            return response
        pool=Mock()
        pool.urlopen.side_effect=[raw({'version':'v3.45.0','site_title':'AList','pagination_type':'all'}),
            raw({'token':'test-token'}),raw({'username':'test','base_path':'/'}),raw({'name':self.path.rsplit('/',1)[1],'is_dir':False,'size':10*1024**3}),raw(None)]
        native_session=Mock();native_session.__enter__=Mock(return_value=native_session);native_session.__exit__=Mock(return_value=False)
        stat=self.stat()
        self.assertTrue(stat['webdav_native_delete_candidate'])
        self.assertFalse(stat['webdav_compat_delete'])
        with patch.object(rd.requests,'Session',return_value=native_session),patch.object(rd.urllib3,'HTTPConnectionPool',return_value=pool):
            self.assertEqual(self.delete(stat,native=True),{'ok':True})
        self.assertEqual([c.args for c in pool.urlopen.call_args_list],[('GET','/api/public/settings'),('POST','/api/auth/login'),('GET','/api/me'),('POST','/api/fs/get'),('POST','/api/fs/remove')])
        self.assertEqual(json.loads(pool.urlopen.call_args.kwargs['body']),{'dir':'/百度','names':['大文件 1.zip'],'follow_seed':False})
        self.assertEqual([c.args[0] for c in self.session.request.call_args_list],['PROPFIND','PROPFIND','DELETE','PROPFIND','PROPFIND','PROPFIND'])
        self.assertEqual(self.session.request.call_args_list[2].kwargs['headers'],{'If-Match':'"origin"'})
        self.session.get.assert_not_called()

    def test_strong_etag_native_fallback_requires_acknowledgment_and_never_relaxes_dav(self):
        for explicit,reason in ((False,'未获确认'),(True,'公开设置无法确认')):
            with self.subTest(explicit=explicit):
                self.session.request.reset_mock()
                self.session.request.side_effect=[self.prop(etag='"v1"'),self.prop(etag='"v1"'),Response(500),self.prop(etag='"v1"')]
                with patch.object(rd,'alist_delete_file',return_value=rd.NativeDeleteUnavailable('公开设置无法确认')) as native:
                    stat=self.stat()
                    with self.assertRaisesRegex(core.SyncError,reason):self.delete(stat,native=explicit)
                    self.assertEqual(native.call_count,int(explicit))
                self.assertEqual(sum(c.args[0]=='DELETE' for c in self.session.request.call_args_list),1)

    def test_strong_etag_native_fallback_checks_changed_version_and_denial(self):
        self.session.request.side_effect=[self.prop(etag='"v1"'),self.prop(etag='"v1"'),Response(500),self.prop(etag='"v1"'),self.prop(etag='"v2"'),self.prop(etag='"v2"')]
        stat=self.stat()
        def fallback(cfg,path,size,recheck):
            recheck()
            self.fail('must not delete after version change')
        with patch.object(rd,'alist_delete_file',side_effect=fallback):
            with self.assertRaisesRegex(core.SyncError,'文件已变化'):self.delete(stat,native=True)
        for code,body in ((412,b''),(403,b''),(423,b''),(500,b'permission denied'),(500,b'precondition failed')):
            with self.subTest(code=code,body=body):
                self.session.request.side_effect=[self.prop(etag='"v1"'),self.prop(etag='"v1"'),Response(code,data=body),self.prop(etag='"v1"')]
                with patch.object(rd,'alist_delete_file') as native:
                    stat=self.stat()
                    with self.assertRaises(core.SyncError):self.delete(stat,native=True)
                    native.assert_not_called()

    def test_provider_code_and_skip_reason_without_leaking_server_content(self):
        self.session.request.side_effect=[self.prop(etag='"v1"'),self.prop(etag='"v1"'),Response(500,data=b'failed remove: errno: -9; token=SECRET'),self.prop(etag='"v1"')]
        with patch.object(rd,'alist_delete_file',return_value=rd.NativeDeleteUnavailable('公开设置无法确认')):
            stat=self.stat()
            with self.assertRaisesRegex(core.SyncError,'errno=-9.*公开设置无法确认') as exc:self.delete(stat,native=True)
        self.assertNotIn('SECRET',str(exc.exception))


class AListNativeDeleteTests(unittest.TestCase):
    def setUp(self):
        self.cfg={'url':'https://dav.test/alist/dav/%E7%99%BE%E5%BA%A6','verify_ssl':True,'timeout':5,'username':'test-user','password':'test-secret'}
        self.session=Mock()
        self.session.__enter__=Mock(return_value=self.session)
        self.session.__exit__=Mock(return_value=False)
        self.name='test.zip'
        self.settings={'version':'v3.45.0','site_title':'AList','pagination_type':'all'}
        self.me={'username':'test-user','base_path':'/private'}
        self.info={'name':self.name,'size':3,'is_dir':False}
        self.recheck=Mock()
        self.addCleanup(rd._openlist_auth_failures.clear)
        self.factory=patch.object(rd.requests,'Session',return_value=self.session)
        self.factory.start();self.addCleanup(self.factory.stop)

    def response(self,data,code=200):
        return Response(200,data=json.dumps({'code':code,'data':data}).encode())

    def setup_api(self):
        self.session.get.side_effect=[self.response(self.settings),self.response(self.me)]
        self.session.post.side_effect=[self.response({'token':'test-token'}),self.response(self.info),self.response(None)]

    def delete(self):
        return rd.alist_delete_file(self.cfg,'folder/'+self.name,3,self.recheck)

    def test_same_account_scoped_exact_path(self):
        self.setup_api()
        self.assertTrue(self.delete())
        self.recheck.assert_called_once()
        calls=self.session.post.call_args_list
        self.assertEqual(calls[0].args[0],'https://dav.test/alist/api/auth/login')
        self.assertEqual(calls[1].kwargs['json'],{'path':'/百度/folder/test.zip','password':''})
        self.assertEqual(calls[2].args[0],'https://dav.test/alist/api/fs/remove')
        self.assertEqual(calls[2].kwargs['json'],{'dir':'/百度/folder','names':['test.zip'],'follow_seed':False})
        self.assertEqual(calls[2].kwargs['headers'],{'Authorization':'test-token'})
        for c in [*self.session.get.call_args_list,*calls]:
            self.assertTrue(c.kwargs['verify']);self.assertFalse(c.kwargs['allow_redirects'])
        self.assertEqual(self.session.get.call_args_list[0].kwargs['headers'],{})

    def test_native_empty_form_file_part_has_zero_bytes(self):
        from email.parser import BytesParser
        from email.policy import default
        self.session.get.side_effect=[self.response(self.settings),self.response(self.me)]
        self.session.post.side_effect=[self.response({'token':'test-token'}),self.response({'write':True,'content':[],'total':0})]
        self.session.put.return_value=self.response(None)
        self.assertTrue(rd.alist_create_empty(self.cfg,'folder/empty.txt',self.recheck))
        self.recheck.assert_called_once()
        call=self.session.put.call_args
        self.assertEqual(call.args[0],'https://dav.test/alist/api/fs/form')
        h=call.kwargs['headers'];self.assertEqual(h['Overwrite'],'false')
        self.assertEqual(h['Authorization'],'test-token')
        self.assertEqual(h['File-Path'],'/%E7%99%BE%E5%BA%A6/folder/empty.txt')
        self.assertFalse(call.kwargs['allow_redirects'])
        msg=BytesParser(policy=default).parsebytes(('Content-Type: '+h['Content-Type']+'\r\n\r\n').encode()+call.kwargs['data'])
        part=list(msg.iter_parts())[0]
        self.assertEqual(part.get_filename(),'empty.txt')
        self.assertEqual(part.get_payload(decode=True),b'')
    def test_native_empty_form_refuses_read_only_or_duplicate(self):
        for listing in ({'write':False,'content':[],'total':0},{'write':True,'content':[{'name':'EMPTY.TXT'}],'total':1}):
            self.session.get.side_effect=[self.response(self.settings),self.response(self.me)]
            self.session.post.side_effect=[self.response({'token':'test-token'}),self.response(listing)]
            with self.assertRaises(core.SyncError):
                rd.alist_create_empty(self.cfg,'folder/empty.txt',self.recheck)
        self.session.put.assert_not_called();self.recheck.assert_not_called()

    def test_unsafe_address_and_unknown_provider_never_login(self):
        for url in ('http://dav.test/dav','https://dav.test/no-dav','https://dav.test/dav/%2e%2e','https://dav.test/dav/folder%2Fother','https://dav.test/dav?unsafe=1'):
            with self.subTest(url=url):
                self.cfg['url']=url
                with patch.object(rd,'alist_lan_address',return_value=None):self.assertFalse(self.delete())
        self.session.get.assert_not_called()
        self.cfg['url']='https://dav.test/dav'
        self.session.get.return_value=self.response({'site_title':'unknown'})
        self.assertFalse(self.delete());self.session.post.assert_not_called()

    def test_mismatched_account_or_file_never_mutates(self):
        for me,info in (({'username':'other','base_path':'/'},self.info),(self.me,dict(self.info,size=4)),(self.me,dict(self.info,is_dir=True)),(self.me,dict(self.info,name='other.zip'))):
            self.me=me;self.info=info;self.setup_api()
            with self.assertRaises(core.SyncError):self.delete()
            self.assertTrue(all(not c.args[0].endswith('/remove') for c in self.session.post.call_args_list))
            self.me={'username':'test-user','base_path':'/private'}
        self.recheck.assert_not_called()

    def test_failed_recheck_prevents_native_mutation(self):
        self.setup_api();self.recheck.side_effect=core.SyncError('changed')
        with self.assertRaisesRegex(core.SyncError,'changed'):self.delete()
        self.assertEqual(self.session.post.call_count,2)

    def test_api_error_does_not_leak_detail_or_repeat(self):
        self.setup_api()
        self.session.post.side_effect=[self.response({'token':'test-token'}),self.response(self.info),Response(200,data=b'{"code":500,"message":"permission denied secret-token"}')]
        with self.assertRaisesRegex(core.SyncError,'拒绝删除权限') as exc:self.delete()
        self.assertNotIn('secret-token',str(exc.exception))
        self.assertEqual(self.session.post.call_count,3)

    def test_native_probe_reason_and_error_stage_do_not_leak_server_body(self):
        self.session.get.return_value=Response(500,data=b'failed settings SECRET')
        result=self.delete()
        self.assertFalse(result);self.assertIn('识别服务',result.reason);self.assertIn('500',result.reason);self.assertNotIn('SECRET',result.reason)
        self.setup_api()
        self.session.post.side_effect=[self.response({'token':'test-token'}),self.response(self.info),Response(200,data=b'{"code":500,"message":"failed: errno: -9; secret-token"}')]
        with self.assertRaisesRegex(core.SyncError,'执行删除.*errno=-9') as exc:self.delete()
        self.assertNotIn('secret-token',str(exc.exception))
        self.assertEqual(self.session.post.call_count,3)

    def test_local_http_native_api_pins_connection_and_keeps_host(self):
        self.cfg['url']='http://alist.lan:5244/alist/dav/%E7%99%BE%E5%BA%A6'
        def raw(data):
            response=Mock(status=200,headers={})
            response.stream.return_value=[json.dumps({'code':200,'data':data}).encode()]
            return response
        responses=[raw(x) for x in (self.settings,{'token':'test-token'},self.me,self.info,None)]
        pool=Mock();pool.urlopen.side_effect=responses
        dns=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('192.168.1.25',5244))]
        with patch.object(rd.socket,'getaddrinfo',return_value=dns) as resolve,patch.object(rd.urllib3,'HTTPConnectionPool',return_value=pool) as factory:
            self.assertTrue(self.delete())
        resolve.assert_called_once()
        self.assertEqual(factory.call_args.args,('192.168.1.25',))
        self.assertEqual(factory.call_args.kwargs['port'],5244)
        self.assertEqual([c.args for c in pool.urlopen.call_args_list],[
            ('GET','/alist/api/public/settings'),('POST','/alist/api/auth/login'),('GET','/alist/api/me'),('POST','/alist/api/fs/get'),('POST','/alist/api/fs/remove')])
        for call in pool.urlopen.call_args_list:
            self.assertEqual(call.kwargs['headers']['Host'],'alist.lan:5244')
            self.assertFalse(call.kwargs['redirect']);self.assertFalse(call.kwargs['retries'])
        self.assertNotIn('Authorization',pool.urlopen.call_args_list[0].kwargs['headers'])
        self.assertEqual(pool.urlopen.call_args.kwargs['headers']['Authorization'],'test-token')
        self.assertEqual(json.loads(pool.urlopen.call_args.kwargs['body']),{'dir':'/百度/folder','names':['test.zip'],'follow_seed':False})
        self.recheck.assert_called_once()
        self.assertTrue(all(r.close.called for r in responses))
        pool.close.assert_called_once();self.session.get.assert_not_called();self.session.post.assert_not_called()

    def test_http_only_private_loopback_and_ula(self):
        for host in ('127.0.0.1','10.20.30.40','172.16.5.8','192.168.1.2','::1','fd01::30'):
            self.assertEqual(rd.alist_lan_address(host,5244),host)
        for host in ('8.8.8.8','169.254.169.254','100.64.0.1','192.0.2.1','224.0.0.1','fe80::1','::'):
            self.assertIsNone(rd.alist_lan_address(host,5244))
        for addresses in (['192.168.1.25','8.8.8.8'],['192.168.1.25','169.254.169.254']):
            dns=[(socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,5244)) for ip in addresses]
            with patch.object(rd.socket,'getaddrinfo',return_value=dns):
                self.assertIsNone(rd.alist_lan_address('alist.lan',5244))
        self.cfg['url']='http://8.8.8.8:5244/dav'
        with patch.object(rd.urllib3,'HTTPConnectionPool') as factory:
            self.assertFalse(self.delete());factory.assert_not_called()

    def test_local_http_redirect_never_followed_or_logged_in(self):
        self.cfg['url']='http://127.0.0.1:5244/dav'
        raw=Mock(status=302,headers={'Location':'http://public.test/'})
        raw.stream.return_value=[b'']
        pool=Mock();pool.urlopen.return_value=raw
        with patch.object(rd.urllib3,'HTTPConnectionPool',return_value=pool):
            self.assertFalse(self.delete())
        pool.urlopen.assert_called_once()
        self.assertFalse(pool.urlopen.call_args.kwargs['redirect'])
        self.recheck.assert_not_called()
