import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlencode
from contextlib import contextmanager
from unittest.mock import patch
import requests
import pytest
import main as core
import media_preview as media
import storage_manager as sm
import test_webui


@contextmanager
def dav_server(files,ignore_range=False):
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            from urllib.parse import unquote
            name=unquote(self.path).lstrip('/')
            seen.append((name,self.headers.get('Range')))
            if name not in files: self.send_error(404);return
            raw=files[name];r=media.parse_range(self.headers.get('Range')) if not ignore_range else None
            status,length,cr,chunks=media.bytes_response(raw,r)
            self.send_response(status);self.send_header('Content-Length',str(length));self.send_header('Content-Type','application/octet-stream')
            if not ignore_range:self.send_header('Accept-Ranges','bytes')
            if cr:self.send_header('Content-Range',cr)
            self.end_headers()
            try:
                for chunk in chunks:self.wfile.write(chunk)
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield dict(url='http://127.0.0.1:'+str(server.server_port),verify_ssl=True,timeout=3,username='',password=''),seen
    finally:server.shutdown();server.server_close();thread.join()


def test_range_and_extensions():
    assert media.bytes_response(b'abcdef',media.parse_range('bytes=1-3'))[:3]==(206,3,'bytes 1-3/6')
    assert media.bytes_response(b'abcdef',media.parse_range('bytes=-2'))[:3]==(206,2,'bytes 4-5/6')
    assert media.bytes_response(b'abcdef',media.parse_range('bytes=3-'))[:3]==(206,3,'bytes 3-5/6')
    assert media.bytes_response(b'abcdef',media.parse_range('bytes=6-'))[:3]==(416,0,'bytes */6')
    assert media.bytes_response(b'abcdef',media.parse_range('bytes=-0'))[0]==416
    with pytest.raises(core.SyncError):media.parse_range('bytes=0-1,3-4')
    for p in ['index.html','../secret.mp4','folder/../../secret.wav']:
        with pytest.raises(core.SyncError):media.request_args(urlencode({'service':'webdav','path':p}))
    with pytest.raises(core.SyncError):media.request_args('service=webdav&path=a.mp3&url=http://example.invalid')


def test_webdav_http_playback():
    case=test_webui.WebTests();case.setUp()
    try:
        raw=bytes(range(256))*8192
        with dav_server({'视频/sample.mp4':raw}) as (cfg,seen),patch.object(sm,'saved',return_value=cfg):
            url=case.url+'/api/storage/media?'+urlencode({'service':'webdav','profile_id':'default','path':'视频/sample.mp4'})
            assert requests.get(url,timeout=5).status_code==401
            r=requests.get(url,auth=case.auth,headers={'Range':'bytes=100-199'},timeout=5)
            assert r.status_code==206 and r.content==raw[100:200] and r.headers['Content-Range']==f'bytes 100-199/{len(raw)}'
            assert r.headers['Content-Type']=='video/mp4' and r.headers['X-Content-Type-Options']=='nosniff'
            assert seen[-1]==('视频/sample.mp4','bytes=100-199')
            r=requests.get(url,auth=case.auth,headers={'Range':'bytes=-30'},timeout=5);assert r.content==raw[-30:]
            r=requests.get(url,auth=case.auth,headers={'Range':f'bytes={len(raw)}-'},timeout=5);assert r.status_code==416
            r=requests.get(url+'&download=1',auth=case.auth,timeout=5);assert r.content==raw and r.headers['Content-Disposition'].startswith('attachment')
            assert requests.get(url,auth=case.auth,headers={'Sec-Fetch-Site':'cross-site'},timeout=5).status_code==403
        with dav_server({'a.wav':b'abcd'},ignore_range=True) as (cfg,_),patch.object(sm,'saved',return_value=cfg):
            r=requests.get(case.url+'/api/storage/media?service=webdav&path=a.wav',auth=case.auth,headers={'Range':'bytes=1-'},timeout=5)
            assert r.status_code==200 and r.content==b'abcd' and 'Content-Range' not in r.headers
    finally:case.doCleanups()


def test_github_audio_http_range():
    case=test_webui.WebTests();case.setUp()
    try:
        with patch.object(sm,'saved',return_value={}),patch.object(sm,'ManagedStorage') as storage:
            storage.return_value.__enter__.return_value.read.return_value=(b'abcdef','sha')
            r=requests.get(case.url+'/api/storage/media?service=github&path=a.mp3&owner=demo&repo=repo&branch=main',auth=case.auth,headers={'Range':'bytes=2-4'},timeout=5)
            assert r.status_code==206 and r.content==b'cde' and r.headers['Content-Type']=='audio/mpeg'
            storage.return_value.__enter__.return_value.read.assert_called_once_with('a.mp3')
    finally:case.doCleanups()
