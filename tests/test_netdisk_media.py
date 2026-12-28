"""Native netdisk Range streaming and credential-safe direct URLs."""
import tempfile
import socket
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
import netdisk as nd
import media_preview as media
import storage_manager as sm

class Response:
    def __init__(self,status,headers=None,chunks=()):
        self.status_code=status;self.headers=headers or {};self.chunks=chunks;self.read=0;self.closed=False
    def __enter__(self):return self
    def __exit__(self,*args):self.closed=True
    def iter_content(self,n):
        for chunk in self.chunks:
            self.read+=len(chunk);yield chunk

class NetdiskMediaTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.console=SimpleNamespace(data=Path(tmp.name),lock=threading.RLock(),file_write_lock=threading.RLock())
        self.ident=nd.manage(self.console,{'action':'save','config':{'provider':'quark','root':'0','label':'Fixture','credential':'__pus=private-account-cookie'}})['entry']['id']
        self.scope={'service':'netdisk','profile_id':self.ident}
        self.size=9*1024**3
        self.row={'path':'video.mp4','name':'video.mp4','id':'file-123','directory':False,'size':self.size,'modified':None}
        p=patch.object(nd.Client,'list',return_value=[self.row]);p.start();self.addCleanup(p.stop)
        p=patch.object(nd.Client,'download_link',return_value='https://drive.quark.cn/download');self.link=p.start();self.addCleanup(p.stop)
        p=patch.object(sm,'download_payload',side_effect=AssertionError('must not download to disk'));p.start();self.addCleanup(p.stop)

    def test_large_movie_range_redirect_is_streamed_only(self):
        a=self.size-8;header=f'bytes={a}-{self.size-1}'
        redirect=Response(302,{'Location':'https://cdn.aliyuncs.com/signed'})
        target=Response(206,{'Content-Length':'8','Content-Range':f'bytes {a}-{self.size-1}/{self.size}','Content-Type':'video/mp4'},[b'1234',b'5678'])
        with patch.object(nd.ndl.Transport,'get',side_effect=[redirect,target]) as get:
            with media.open_media(self.console,self.scope,'video.mp4','bytes=-8') as result:
                self.assertEqual(result[:3],(206,8,f'bytes {a}-{self.size-1}/{self.size}'))
                self.assertEqual(target.read,0)
                self.assertEqual(next(result[3]),b'1234')
                self.assertEqual(target.read,4)
                # An abandoned browser request closes the upstream immediately.
            self.assertTrue(target.closed and redirect.closed)
            self.assertEqual(target.read,4)
            self.assertEqual([c.kwargs['headers']['Range'] for c in get.call_args_list],[header,header])
            self.assertIn('Cookie',get.call_args_list[0].kwargs['headers'])
            self.assertNotIn('Cookie',get.call_args_list[1].kwargs['headers'])

    def test_capped_upstream_range_reports_actual_bytes(self):
        response=Response(206,{'Content-Range':f'bytes 4-7/{self.size}','Content-Length':'4'},[b'4567'])
        with patch.object(nd.ndl.Transport,'get',return_value=response):
            with media.open_media(self.console,self.scope,'video.mp4','bytes=4-') as result:
                self.assertEqual(result[:3],(206,4,f'bytes 4-7/{self.size}'))
                self.assertEqual(b''.join(result[3]),b'4567')

    def test_head_and_invalid_ranges_never_obtain_download_link(self):
        with patch.object(nd.ndl.Transport,'get',side_effect=AssertionError('unnecessary download')):
            with media.open_media(self.console,self.scope,'video.mp4',None,head=True) as result:
                self.assertEqual(result[:3],(200,self.size,None))
                self.assertEqual(list(result[3]),[])
            with media.open_media(self.console,self.scope,'video.mp4',f'bytes={self.size}-') as result:
                self.assertEqual(result[:3],(416,0,f'bytes */{self.size}'))
        self.link.assert_not_called()

    def test_range_ignored_does_not_download_entire_movie(self):
        response=Response(200,{'Content-Length':str(self.size)},[b'12345678',b'extra'])
        with patch.object(nd.ndl.Transport,'get',return_value=response):
            with media.open_media(self.console,self.scope,'video.mp4','bytes=0-3') as result:
                self.assertEqual(b''.join(result[3]),b'1234')
            self.assertEqual(response.read,8)
        response=Response(200,{'Content-Length':str(self.size)},[b'12345678'])
        with patch.object(nd.ndl.Transport,'get',return_value=response):
            with self.assertRaisesRegex(nd.core.SyncError,'字节范围'):
                with media.open_media(self.console,self.scope,'video.mp4','bytes=5000000000-5000000010'):pass
            self.assertEqual(response.read,0)
        for bad in (Response(206,{'Content-Range':'bytes 0-1/100'}),Response(200,{'Content-Type':'text/html'}),Response(200,{'Content-Encoding':'gzip'})):
            with patch.object(nd.ndl.Transport,'get',return_value=bad):
                with self.assertRaises(nd.core.SyncError):
                    with media.open_media(self.console,self.scope,'video.mp4','bytes=0-3'):pass
                self.assertEqual(bad.read,0)

    def test_direct_link_cookie_free_verified_and_no_account_token(self):
        signed='https://cdn.aliyuncs.com/object?Signature=one-file'
        headers={'Content-Range':f'bytes 0-0/{self.size}','Content-Length':'1'}
        first=Response(302,{'Location':signed});second=Response(206,headers);probe=Response(206,headers,[b"x"])
        with patch.object(nd.ndl.Transport,'get',side_effect=[first,second,probe]) as get:
            result=sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4','mode':'direct'})
            self.assertEqual(result,{'url':signed})
            self.assertNotIn('Cookie',get.call_args_list[-1].kwargs['headers'])
            self.assertNotIn('Referer',get.call_args_list[-1].kwargs['headers'])
            self.assertEqual(get.call_args_list[-1].kwargs['headers']['Range'],'bytes=0-0')
            self.assertTrue(all(x.closed for x in (first,second,probe)))
            self.assertEqual((first.read,second.read,probe.read),(0,0,1))
        for unsafe in ('https://drive.quark.cn/object?access_token=account-token',
                       'https://cdn.aliyuncs.com/object?sign=private-account-cookie'):
            self.link.return_value=unsafe
            with patch.object(nd.ndl.Transport,'get',return_value=Response(206,headers)) as get:
                self.assertIsNone(sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4'})['url'])
                self.assertEqual(get.call_count,1 if 'drive.quark.cn' in unsafe else 0)
        self.link.return_value=signed
        with patch.object(nd.ndl.Transport,'get',side_effect=[Response(206,headers),Response(403)]) as get:
            self.assertIsNone(sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4'})['url'])
        with patch.object(nd.ndl.Transport,'get',side_effect=AssertionError('not OpenList')):
            self.assertIsNone(sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4','mode':'openlist'})['url'])

    def test_wrong_provider_redirect_rejected(self):
        with patch.object(nd.ndl.Transport,'get',return_value=Response(302,{'Location':'https://127.0.0.1/video'})) as get:
            with self.assertRaises(nd.core.SyncError):
                with media.open_media(self.console,self.scope,'video.mp4','bytes=0-3'):pass
            self.assertEqual(get.call_count,1)

class DownloadOriginTests(unittest.TestCase):
    def test_tianyi_http_hint_and_exact_cdn_hosts(self):
        # OpenList 189 driver explicitly upgrades provider-issued HTTP hints;
        # observed CDN hosts include cloudcube.telecomjs.com and ctyunxs.cn.
        row={'path':'movie.mp4','directory':False,'size':10,'id':'123'}
        with nd.Client({'provider':'tianyi','credential':'SSON=private-cookie','root':'-11'}) as client:
            with patch.object(client,'download_link',return_value='//cloud.189.cn/file'),patch.object(nd.ndl.Transport,'get',side_effect=[
                Response(302,{'Location':'http://cloudcube.telecomjs.com/media/file?Signature=file-signature'}),
                Response(206,{'Content-Range':'bytes 0-0/10'},[b'x'])]) as get:
                with client.open_download_response(row,'bytes=0-0') as (response,url):
                    self.assertEqual(url,'https://cloudcube.telecomjs.com/media/file?Signature=file-signature')
                    self.assertEqual(next(response.iter_content(1)),b'x')
                self.assertIn('Cookie',get.call_args_list[0].kwargs['headers'])
                self.assertNotIn('Cookie',get.call_args_list[1].kwargs['headers'])
                self.assertEqual([c.kwargs['headers']['Range'] for c in get.call_args_list],['bytes=0-0','bytes=0-0'])
            self.assertEqual(client._download_destination('http://media.example.ctyunxs.cn/file')[0],'https://media.example.ctyunxs.cn/file')
            for bad in ('https://sub.cloudcube.telecomjs.com/file','https://other.telecomjs.com/file','https://example.wuxi.cn/file'):
                with self.assertRaisesRegex(nd.core.SyncError,'初始下载服务'):client._download_destination(bad)
            for bad in ('http://unknown.example/file','http://ctyunxs.cn:8080/file','https://ctyunxs.cn:444/file'):
                with self.assertRaises(nd.core.SyncError):client._download_destination(bad,redirect=True)

    def test_authenticated_redirect_to_new_public_host_but_not_account_secrets(self):
        row={'path':'movie.mp4','directory':False,'size':10,'id':'file1'}
        with nd.Client({'provider':'quark','credential':'__pus=private-cookie','root':'0'}) as client:
            with patch.object(client,'download_link',return_value='https://unknown.example/file'),patch.object(nd.ndl.Transport,'get') as get:
                with self.assertRaisesRegex(nd.core.SyncError,'初始下载服务'):
                    with client.open_download_response(row):pass
                get.assert_not_called()
            signed='https://new-public-cdn.example/file?Signature=file-only'
            with patch.object(client,'download_link',return_value='https://drive.quark.cn/file'),patch.object(nd.ndl.Transport,'get',side_effect=[
                Response(302,{'Location':signed}),Response(206,{'Content-Range':'bytes 0-0/10'}),
                Response(206,{'Content-Range':'bytes 0-0/10','Content-Length':'1'},[b'a'])]) as get:
                self.assertIsNone(client.browser_download_url(row))
                self.assertIn('Cookie',get.call_args_list[0].kwargs['headers'])
                self.assertNotIn('Cookie',get.call_args_list[1].kwargs['headers'])
                self.assertEqual(get.call_count,2)
            for bad in ('https://new-public-cdn.example/file?access_token=opaque-private-token',
                        'https://new-public-cdn.example/file?sign=private%252dcookie',
                        'https://new-public-cdn.example/file?token=ambiguous-token',
                        'https://cdn.aliyuncs.com/file?sign=private-cookie'):
                with patch.object(client,'download_link',return_value='https://drive.quark.cn/file'),patch.object(nd.ndl.Transport,'get',return_value=Response(302,{'Location':bad})) as get:
                    with self.assertRaisesRegex(nd.core.SyncError,'禁止向 CDN 转发账号级授权') as e:
                        with client.open_download_response(row):pass
                    self.assertEqual(get.call_count,1)
                    self.assertNotIn('private-cookie',str(e.exception));self.assertNotIn('?sign',str(e.exception))

    def test_http_redirect_and_url_parser_reject_private_or_ambiguous_addresses(self):
        for bad in ('https://127.0.0.1/private?token=SECRET','https://2130706433.example./file',
                    'https://user:secret@drive.quark.cn/file','https://drive.quark.cn:444/file',
                    'https://drive.quark.cn/file#secret','https://drive.quark.cn/\\host',
                    'https://drive.quark.cn/\nsecret'):
            with self.assertRaises(nd.core.SyncError) as e:
                nd.ndl.destination(bad,('quark.cn',),redirect=True)
            for secret in ('SECRET','token=','user:secret','file#secret'):self.assertNotIn(secret,str(e.exception))
        with self.assertRaises(nd.core.SyncError):nd.ndl.destination('http://drive.quark.cn/file',('quark.cn',),redirect=True)

    def test_dns_pinned_tls_no_rebind_and_connection_reuse(self):
        def addr(*ips):
            return [(socket.AF_INET if ':' not in x else socket.AF_INET6,socket.SOCK_STREAM,6,'',(x,443)) for x in ips]
        raw=Mock(status=206,headers={'Content-Range':'bytes 0-0/10'});raw.stream.return_value=iter((b'x',))
        pool=Mock();pool.urlopen.return_value=raw
        # Resolve first two requests to a public IP; the third DNS response
        # includes a private address, which is refused even with a cached pool.
        with patch.object(nd.ndl.webdav_read.socket,'getaddrinfo',side_effect=[addr('93.184.216.34'),addr('93.184.216.34'),addr('93.184.216.34','10.0.0.1')]) as dns,patch.object(nd.ndl.urllib3,'HTTPSConnectionPool',return_value=pool) as conn:
            with nd.ndl.Transport() as t:
                for _ in range(2):
                    with t.get('https://video.example/file?Signature=one',{'Range':'bytes=0-0'},(5,8)) as result:
                        self.assertEqual(result.status_code,206)
                with self.assertRaisesRegex(nd.core.SyncError,'非公网') as err:
                    with t.get('https://video.example/file?Signature=never-show',{},(5,8)):pass
                self.assertNotIn('never-show',str(err.exception))
            self.assertEqual(dns.call_count,3);self.assertEqual(conn.call_count,1);self.assertEqual(pool.urlopen.call_count,2)
            self.assertEqual(conn.call_args.args,('93.184.216.34',))
            attrs=conn.call_args.kwargs
            self.assertEqual((attrs['server_hostname'],attrs['assert_hostname'],attrs['cert_reqs']),('video.example','video.example','CERT_REQUIRED'))
            kw=pool.urlopen.call_args.kwargs
            self.assertEqual(pool.urlopen.call_args.args,('GET','/file?Signature=one'))
            self.assertFalse(kw['redirect']);self.assertFalse(kw['retries']);self.assertFalse(kw['preload_content'])
            self.assertEqual(kw['headers']['Host'],'video.example');self.assertEqual(kw['timeout'].connect_timeout,5)
            self.assertEqual(kw['timeout'].read_timeout,8)
        for bad in ('127.0.0.1','169.254.169.254','::1','::ffff:8.8.8.8','64:ff9b::0808:0808','64:ff9b:1::1'):
            with patch.object(nd.ndl.webdav_read.socket,'getaddrinfo',return_value=addr(bad)),patch.object(nd.ndl.urllib3,'HTTPSConnectionPool') as conn:
                with self.assertRaises(nd.core.SyncError):
                    with nd.ndl.Transport() as t:
                        with t.get('https://cdn.example/file',{},(5,8)):pass
                conn.assert_not_called()

    def test_baidu_access_token_confined_to_provider_and_signed_query_preserved(self):
        cfg={'provider':'baidu','auth_mode':'openlist','credential':'private-access','refresh_token':'private-refresh','root':'/'}
        row={'path':'movie.mp4','directory':False,'size':10,'id':'123'}
        with nd.Client(cfg) as c:
            with patch.object(c,'request',return_value={'list':[{'fs_id':123,'path':'/movie.mp4','dlink':'https://d.pcs.baidu.com/file?key=a%2Bb&x=1&x=2'}]}):
                self.assertEqual(c.download_link(row),'https://d.pcs.baidu.com/file?key=a%2Bb&x=1&x=2&access_token=private-access')
            with patch.object(c,'request',return_value={'list':[{'fs_id':123,'path':'/movie.mp4','dlink':'https://other.baidu.com/file?sign=one'}]}):
                with self.assertRaisesRegex(nd.core.SyncError,'仅可发送至百度下载服务'):c.download_link(row)
            with patch.object(c,'download_link',return_value='https://d.pcs.baidu.com/file?access_token=private-access'),patch.object(nd.ndl.Transport,'get',return_value=Response(302,{'Location':'https://unknown.example/file?sign=private-access'})) as get:
                with self.assertRaisesRegex(nd.core.SyncError,'禁止向 CDN 转发') as e:
                    with c.open_download_response(row):pass
                self.assertEqual(get.call_count,1);self.assertNotIn('private-access',str(e.exception))

if __name__=='__main__':unittest.main()
