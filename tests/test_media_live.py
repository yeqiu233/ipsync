"""Large native video compatibility, actual FFmpeg and sparse synthetic input."""
from contextlib import contextmanager
import io
from pathlib import Path
import struct
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import imageio_ffmpeg
import media_compat as compat
import media_preview as media
import netdisk as nd
import storage_manager as sm

class LargeVideoTests(unittest.TestCase):
    def test_two_gib_boundary_and_live_decode_without_spooling(self):
        for ext in ('mp4','mkv'):
            with self.subTest(container=ext):self.check_large(ext)
    def check_large(self,ext):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/('synthetic.'+ext)
            binary=imageio_ffmpeg.get_ffmpeg_exe()
            subprocess.run([binary,'-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=160x120:rate=10','-t','3' if ext=='mkv' else '2',
                            '-c:v','mpeg4',*(['-movflags','+faststart'] if ext=='mp4' else []),str(source)],check=True,timeout=30)
            # Append sparse container padding. The media is synthetic, with
            # a >2 GiB container and a tiny real video track.
            size=2*1024**3+1024**2
            start=source.stat().st_size
            with source.open('ab') as f:
                if ext=='mp4':f.write(struct.pack('>I4s',size-start,b'free'))
                else:f.write(b'\xec'+((1<<56)|(size-start-9)).to_bytes(8,'big'))
                f.truncate(size)
            console=SimpleNamespace(data=root,stop=threading.Event(),lock=threading.RLock(),file_write_lock=threading.RLock())
            ident=nd.manage(console,{'action':'save','config':{'provider':'quark','root':'0','label':'Fixture','credential':'__pus=test-cookie'}})['entry']['id']
            name='large.'+ext
            row={'path':name,'name':name,'id':'123','directory':False,'size':size,'modified':None}
            scope={'service':'netdisk','profile_id':ident}
            requests=[];read_bytes=[0]
            @contextmanager
            def range_response(client,selected,range_header=None,**kw):
                self.assertEqual(selected,row)
                a,b=media.bounds(media.parse_range(range_header),size)
                requests.append((a,b))
                self.assertLessEqual(b-a+1,media.NETDISK_RANGE_WINDOW)
                def chunks(n):
                    with source.open('rb') as f:
                        f.seek(a);left=b-a+1
                        while left:
                            raw=f.read(min(left,n));left-=len(raw);read_bytes[0]+=len(raw)
                            if not raw:raise AssertionError('truncated sparse media')
                            yield raw
                yield SimpleNamespace(status_code=206,headers={'Content-Length':str(b-a+1),'Content-Range':f'bytes {a}-{b}/{size}'},iter_content=chunks),'https://drive.quark.cn/file'
            manager=compat.Previews(console)
            try:
                with patch.object(nd.Client,'list',return_value=[row]),patch.object(nd.Client,'open_download_response',range_response),patch.object(compat,'executable',return_value=binary),patch.object(sm,'stream_file',side_effect=AssertionError('large source must not be spooled')):
                    # Raw browser request above 2GiB is also split to a bounded range.
                    with media.open_media(console,scope,name,'bytes=0-') as response:
                        self.assertEqual(response[:3],(206,media.NETDISK_RANGE_WINDOW,f'bytes 0-{media.NETDISK_RANGE_WINDOW-1}/{size}'))
                        data=next(response[3]);self.assertEqual(data[4:8] if ext=='mp4' else data[:4],b'ftyp' if ext=='mp4' else bytes.fromhex('1a45dfa3'))
                    # Read a position beyond the signed 32-bit offset.
                    offset=2*1024**3+32
                    with media.open_media(console,scope,name,f'bytes={offset}-{offset+7}') as response:
                        self.assertEqual(response[:3],(206,8,f'bytes {offset}-{offset+7}/{size}'))
                        self.assertEqual(b''.join(response[3]),b'\0'*8)
                    entry=manager.manage({'action':'prepare',**scope,'path':name},'owner')
                    job=entry['id'];end=time.monotonic()+10
                    while entry['state']=='preparing' and time.monotonic()<end:
                        time.sleep(.05);entry=manager.manage({'action':'status','id':job},'owner')
                    self.assertEqual(entry['state'],'ready',entry)
                    self.assertTrue(entry['streaming'])
                    self.assertFalse((Path(manager.jobs[job]['temp'].name)/'source').exists())
                    with manager.open(job,'owner',None,head=True) as result:self.assertEqual(result,(200,None,None,(),False))
                    with manager.open(job,'owner','bytes=0-') as (code,length,cr,chunks,seek):
                        self.assertEqual((code,length,cr,seek),(200,None,None,False))
                        if ext=='mp4':data=b''.join(chunks)
                        else:
                            # A Matroska demuxer may inspect trailing padding at
                            # EOF; demonstrate actual early playback and stop
                            # without ever consuming the rest of the movie.
                            used=bytearray()
                            for part in chunks:
                                used.extend(part)
                                if len(used)>=32768:break
                            data=bytes(used)
                        self.assertLess(read_bytes[0],128*1024**2)
                    self.assertEqual(data[:4],bytes.fromhex('1a45dfa3'))
                    converted=root/'decoded.webm';converted.write_bytes(data)
                    subprocess.run([binary,'-v','error','-i',str(converted),'-frames:v','1','-f','null','-'],check=True,timeout=30)
                    manager.manage({'action':'cancel','id':job},'owner')
                    print(ext,'sparse source:',size,'bytes; fetched:',read_bytes[0],'bytes; decoded:',len(data),'bytes')
            finally:console.stop.set()

if __name__=='__main__':unittest.main()
