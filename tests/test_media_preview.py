import io
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import imageio_ffmpeg
import media_preview as media
import media_compat as compat

class MediaTests(unittest.TestCase):
    def test_sftp_range_is_random_access(self):
        class Stream(io.BytesIO):
            def stat(self):return SimpleNamespace(st_size=len(self.getvalue()))
        remote=SimpleNamespace(sftp=True,verify=lambda p:True,absolute=lambda p:p,conn=SimpleNamespace(open=lambda *a:Stream(b'0123456789')))
        class Storage:
            def __enter__(self):return SimpleNamespace(remote=remote)
            def __exit__(self,*a):pass
        with patch.object(media.sm,'saved',return_value={}),patch.object(media.sm,'ManagedStorage',return_value=Storage()):
            with media.open_media(SimpleNamespace(data='.'),{'service':'server'},'x.mp4','bytes=3-5') as (status,length,span,chunks,seek):
                self.assertEqual((status,length,span,seek),(206,3,'bytes 3-5/10',True))
                self.assertEqual(b''.join(chunks),b'345')
            with media.open_media(SimpleNamespace(data='.'),{'service':'server'},'x.mp4','bytes=20-') as result:
                self.assertEqual(result[:3],(416,0,'bytes */10'))

    def test_webdav_ignoring_range_is_sliced(self):
        class Response:
            status_code=200
            headers={'Content-Length':'10'}
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def iter_content(self,n):return iter([b'012',b'345',b'6789'])
        class Storage:
            def __enter__(self):return SimpleNamespace(client=SimpleNamespace(session=SimpleNamespace(get=lambda *a,**kw:Response())))
            def __exit__(self,*a):pass
        cfg={'url':'https://example.com','timeout':5,'verify_ssl':True}
        with patch.object(media.sm,'saved',return_value=cfg),patch.object(media.sm,'ManagedStorage',return_value=Storage()):
            with media.open_media(SimpleNamespace(data='.'),{'service':'webdav'},'x.mp4','bytes=4-7') as result:
                self.assertEqual(result[:3],(206,4,'bytes 4-7/10'))
                self.assertEqual(b''.join(result[3]),b'4567')

    def test_webdav_302_preserves_range(self):
        from unittest.mock import Mock
        from contextlib import contextmanager
        class Response:
            status_code=206
            headers={'Content-Length':'3','Content-Range':'bytes 2-4/10'}
            def iter_content(self,n):return iter([b'234'])
        @contextmanager
        def redirected(*a,**kw):
            self.assertEqual(kw['headers']['Range'],'bytes=2-4')
            yield Response()
        storage=Mock();storage.__enter__=Mock(return_value=SimpleNamespace(client=SimpleNamespace(session=Mock())));storage.__exit__=Mock(return_value=False)
        cfg={'url':'https://dav.test','timeout':5,'verify_ssl':True}
        with patch.object(media.sm,'saved',return_value=cfg),patch.object(media.sm,'ManagedStorage',return_value=storage),patch.object(media.webdav_read,'open_read',side_effect=redirected):
            with media.open_media(SimpleNamespace(data='.'),{'service':'webdav'},'x.mp4','bytes=2-4') as result:
                self.assertEqual(result[:3],(206,3,'bytes 2-4/10'))
                self.assertEqual(b''.join(result[3]),b'234')
    def test_actual_ffmpeg_and_seekable_cache(self):
        binary=imageio_ffmpeg.get_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as root:
            source=Path(root)/'original.mp4'
            subprocess.run([binary,'-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=160x120:rate=10','-f','lavfi','-i','sine=frequency=440','-t','1','-c:v','mpeg4','-c:a','aac',str(source)],check=True,timeout=30)
            console=SimpleNamespace(data=Path(root),stop=threading.Event())
            previews=compat.Previews(console)
            class Storage:
                def __enter__(self):return self
                def __exit__(self,*a):pass
            try:
                with patch.object(compat,'executable',return_value=binary),patch.object(compat.sm,'saved',return_value={}),patch.object(compat.sm,'ManagedStorage',return_value=Storage()),patch.object(compat.sm,'stream_file',side_effect=lambda s,p,w,l:w(source.read_bytes())):
                    entry=previews.manage({'action':'prepare','service':'webdav','path':'test.mp4'},'session-one')
                    ident=entry['id'];deadline=time.monotonic()+30
                    while time.monotonic()<deadline:
                        entry=previews.manage({'action':'status','id':ident},'session-one')
                        if entry['state']!='preparing':break
                        time.sleep(.1)
                    self.assertEqual(entry['state'],'ready',entry)
                    with self.assertRaises(Exception):previews.manage({'action':'status','id':ident},'session-two')
                    with previews.open(ident,'session-one','bytes=0-3') as result:
                        self.assertEqual(result[0],206)
                        self.assertEqual(b''.join(result[3]),bytes.fromhex('1a45dfa3'))
                    with previews.open(ident,'session-one',None) as result:
                        self.assertEqual(result[0],200);self.assertGreater(result[1],4)
                    output=Path(previews.jobs[ident]['temp'].name)/'video.webm'
                    subprocess.run([binary,'-v','error','-i',str(output),'-f','null','-'],check=True,timeout=30)
                    previews.manage({'action':'cancel','id':ident},'session-one')
                    self.assertFalse(output.exists())
                    self.assertTrue(source.exists())
            finally:console.stop.set()

    def test_compatible_source_cache_reuses_ranges(self):
        import media_live
        source=media_live.RangeSource(None,{'service':'netdisk'},'x.mp4',{}, {'size':16*1024**2})
        source.LIMIT=8;source.PIN=2
        source.put(0,b'0123')
        source.put(100,b'4567')
        self.assertEqual(source.get(1,2),b'12')
        self.assertEqual(source.get(101,105),b'567')
        self.assertEqual(source.next_cached(20,120),99)
        source.put(200,b'89ab')
        source.put(300,b'cdef')
        self.assertIsNone(source.get(100,102))
        self.assertEqual(source.get(0,3),b'0123')
        self.assertLessEqual(source.used,source.LIMIT)
        self.assertLessEqual(source.pinned_used,2*source.PIN+2*1024**2)
        source.close()
        self.assertIsNone(source.get(0,3))

    def test_mislabeled_matroska_and_transport_stream_signatures(self):
        self.assertEqual(media.detect_container(b'\x1a\x45\xdf\xa3'+b'matroska'), 'matroska')
        self.assertEqual(media.detect_container(b'\x1a\x45\xdf\xa3'+b'webm'), 'webm')
        self.assertEqual(media.detect_container((b'\x47'+bytes(187))*4),'mpegts')
        self.assertEqual(media.detect_container((bytes(4)+b'\x47'+bytes(187))*4),'mpegts')
        self.assertEqual(media.detect_container(b'not a video'),'')
        self.assertEqual(media.request_args('service=netdisk&path=movie.mkv.m2ts&container=matroska')[3],'video/x-matroska')
        with self.assertRaises(Exception):media.request_args('service=netdisk&path=movie.m2ts&container=concat')

    def test_video_read_ahead_preserves_range_and_session_budget(self):
        from contextlib import contextmanager
        owner='read-ahead-test';ident='a'*32
        console=SimpleNamespace(stop=threading.Event())
        media.update_buffer(owner,{'id':ident,'duration':240,'ahead':30})
        self.assertEqual(media.read_ahead_budget(owner,ident,2400000),900000)
        self.assertEqual(media.read_ahead_budget('other',ident,2400000),2*1024**2)
        media.update_buffer(owner,{'id':ident,'duration':240,'ahead':120})
        self.assertEqual(media.read_ahead_budget(owner,ident,2400000),0)
        with self.assertRaises(Exception):media.update_buffer(owner,{'id':ident,'duration':0,'ahead':0})
        @contextmanager
        def fake(*args,**kwargs):
            yield (206,6,'bytes 2-7/10',iter([b'23',b'45',b'67']),True)
        with patch.object(media,'open_media',side_effect=fake):
            with media.buffered_media(console,{'service':'netdisk'},'x.mp4','bytes=2-7',owner,ident) as result:
                self.assertEqual(result[:3],(206,6,'bytes 2-7/10'))
                self.assertEqual(b''.join(result[3]),b'234567')
        self.assertEqual(media.request_args('service=netdisk&path=x.mp4&buffer_id='+ident)[0]['buffer_id'],ident)
        with self.assertRaises(Exception):media.request_args('service=netdisk&path=x.mp3&buffer_id='+ident)

    def test_invalid_media_type(self):
        for ext in ('mkv','avi','rmvb','3gp','m2ts','vob'):
            self.assertIn(ext,compat.FORMATS)
            self.assertIn(ext,media.TYPES)
        self.assertNotIn('m3u8',compat.FORMATS)

if __name__=='__main__':unittest.main()
