"""Native netdisk Range streaming and credential-safe direct URLs."""
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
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
        with patch.object(nd.requests.Session,'get',side_effect=[redirect,target]) as get:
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
        with patch.object(nd.requests.Session,'get',return_value=response):
            with media.open_media(self.console,self.scope,'video.mp4','bytes=4-') as result:
                self.assertEqual(result[:3],(206,4,f'bytes 4-7/{self.size}'))
                self.assertEqual(b''.join(result[3]),b'4567')

    def test_head_and_invalid_ranges_never_obtain_download_link(self):
        with patch.object(nd.requests.Session,'get',side_effect=AssertionError('unnecessary download')):
            with media.open_media(self.console,self.scope,'video.mp4',None,head=True) as result:
                self.assertEqual(result[:3],(200,self.size,None))
                self.assertEqual(list(result[3]),[])
            with media.open_media(self.console,self.scope,'video.mp4',f'bytes={self.size}-') as result:
                self.assertEqual(result[:3],(416,0,f'bytes */{self.size}'))
        self.link.assert_not_called()

    def test_range_ignored_does_not_download_entire_movie(self):
        response=Response(200,{'Content-Length':str(self.size)},[b'12345678',b'extra'])
        with patch.object(nd.requests.Session,'get',return_value=response):
            with media.open_media(self.console,self.scope,'video.mp4','bytes=0-3') as result:
                self.assertEqual(b''.join(result[3]),b'1234')
            self.assertEqual(response.read,8)
        response=Response(200,{'Content-Length':str(self.size)},[b'12345678'])
        with patch.object(nd.requests.Session,'get',return_value=response):
            with self.assertRaisesRegex(nd.core.SyncError,'字节范围'):
                with media.open_media(self.console,self.scope,'video.mp4','bytes=5000000000-5000000010'):pass
            self.assertEqual(response.read,0)
        for bad in (Response(206,{'Content-Range':'bytes 0-1/100'}),Response(200,{'Content-Type':'text/html'}),Response(200,{'Content-Encoding':'gzip'})):
            with patch.object(nd.requests.Session,'get',return_value=bad):
                with self.assertRaises(nd.core.SyncError):
                    with media.open_media(self.console,self.scope,'video.mp4','bytes=0-3'):pass
                self.assertEqual(bad.read,0)

    def test_direct_link_cookie_free_verified_and_no_account_token(self):
        signed='https://cdn.aliyuncs.com/object?Signature=one-file'
        headers={'Content-Range':f'bytes 0-0/{self.size}','Content-Length':'1'}
        first=Response(302,{'Location':signed});second=Response(206,headers);probe=Response(206,headers)
        with patch.object(nd.requests.Session,'get',side_effect=[first,second,probe]) as get:
            result=sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4','mode':'direct'})
            self.assertEqual(result,{'url':signed})
            self.assertNotIn('Cookie',get.call_args_list[-1].kwargs['headers'])
            self.assertNotIn('Referer',get.call_args_list[-1].kwargs['headers'])
            self.assertEqual(get.call_args_list[-1].kwargs['headers']['Range'],'bytes=0-0')
            self.assertTrue(all(x.closed for x in (first,second,probe)))
            self.assertTrue(all(x.read==0 for x in (first,second,probe)))
        for unsafe in ('https://drive.quark.cn/object?access_token=account-token',
                       'https://cdn.aliyuncs.com/object?sign=private-account-cookie'):
            self.link.return_value=unsafe
            with patch.object(nd.requests.Session,'get',return_value=Response(206,headers)) as get:
                self.assertEqual(sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4'}),{'url':None})
                self.assertEqual(get.call_count,1)
        self.link.return_value=signed
        with patch.object(nd.requests.Session,'get',side_effect=[Response(206,headers),Response(403)]) as get:
            self.assertEqual(sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4'}),{'url':None})
        with patch.object(nd.requests.Session,'get',side_effect=AssertionError('not OpenList')):
            self.assertEqual(sm.direct_media_url(self.console,{**self.scope,'path':'video.mp4','mode':'openlist'}),{'url':None})

    def test_wrong_provider_redirect_rejected(self):
        with patch.object(nd.requests.Session,'get',return_value=Response(302,{'Location':'https://untrusted.example/video'})) as get:
            with self.assertRaises(nd.core.SyncError):
                with media.open_media(self.console,self.scope,'video.mp4','bytes=0-3'):pass
            self.assertEqual(get.call_count,1)

if __name__=='__main__':unittest.main()
