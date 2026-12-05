import unittest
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
