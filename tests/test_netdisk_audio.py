"""Native music compatibility: synthetic WMA -> decodable seekable Opus."""
import tempfile
import threading
import time
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import unittest
import imageio_ffmpeg
import media_compat as compat
import media_preview as media
import netdisk as nd

class NativeAudioTests(unittest.TestCase):
    def test_real_audio_conversion_and_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);binary=imageio_ffmpeg.get_ffmpeg_exe();tone=root/'tone.wma'
            subprocess.run([binary,'-hide_banner','-loglevel','error','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','2','-c:a','wmav2',str(tone)],check=True,timeout=30)
            raw=tone.read_bytes()
            console=SimpleNamespace(data=root,stop=threading.Event(),lock=threading.RLock(),file_write_lock=threading.RLock())
            ident=nd.manage(console,{'action':'save','config':{'provider':'quark','root':'0','label':'Fixture','credential':'__pus=fixture'}})['entry']['id']
            row={'path':'song.wma','name':'song.wma','directory':False,'size':len(raw),'id':'track1','modified':None}
            scope={'service':'netdisk','profile_id':ident,'item_id':'track1'}
            def stream(client,entry,write,limit=float('inf'),*,stop=lambda:False):
                self.assertEqual(entry,row);self.assertGreaterEqual(limit,len(raw));write(raw);return len(raw)
            manager=compat.Previews(console)
            try:
                with patch.object(nd.Client,'list',return_value=[row]),patch.object(nd.Client,'stream_download',stream),patch.object(compat,'executable',return_value=binary):
                    result=manager.manage({'action':'prepare',**scope,'path':'song.wma'},'owner')
                    ident=result['id'];deadline=time.monotonic()+10
                    while result['state']=='preparing' and time.monotonic()<deadline:
                        time.sleep(.05);result=manager.manage({'action':'status','id':ident},'owner')
                    self.assertEqual(result['state'],'ready',result)
                    self.assertEqual(manager.content_type(ident,'owner'),'audio/ogg')
                    with self.assertRaises(nd.core.SyncError):manager.content_type(ident,'not-owner')
                    self.assertFalse(result['streaming'])
                    with manager.open(ident,'owner','bytes=0-3') as response:
                        self.assertEqual(response[:2],(206,4));self.assertEqual(b''.join(response[3]),b'OggS')
                    with manager.open(ident,'owner',None) as response:
                        output=root/'converted.ogg';output.write_bytes(b''.join(response[3]))
                    subprocess.run([binary,'-v','error','-i',str(output),'-f','null','-'],check=True,timeout=30)
                    manager.manage({'action':'cancel','id':ident},'owner')
                    self.assertFalse((manager.root/ident).exists())
                    with self.assertRaises(nd.core.SyncError):
                        with media.open_media(console,{**scope,'item_id':'replaced'},'song.wma','bytes=0-3'):pass
            finally:console.stop.set()

    def test_ape_and_lossless_formats_recognized(self):
        for ext in ('ape','flac','wav','alac','mka','wma','mp3','m4b'):
            self.assertIn(ext,compat.AUDIO_FORMATS)
            self.assertTrue(media.TYPES[ext].startswith('audio/'))

if __name__=='__main__':unittest.main()
