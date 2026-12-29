"""Validate server-side video transcode profile arguments without a remote file."""
import unittest
import media_compat as compat

class VideoProfileTests(unittest.TestCase):
    def test_quality_profiles_do_not_enlarge_original(self):
        for quality,width,height,bitrate in [('360',640,360,'550k'),('480',854,480,'900k'),('720',1280,720,'1800k'),('1080',1920,1080,'3500k'),('1440',2560,1440,'6000k')]:
            with self.subTest(quality=quality):
                args=compat.video_args(quality)
                scale=args[args.index('-vf')+1]
                self.assertIn(f'min({width},iw)',scale)
                self.assertIn(f'min({height},ih)',scale)
                self.assertEqual(args[args.index('-b:v')+1],bitrate)
    def test_container_and_streaming_options_match(self):
        for codec,container,video in [('default','webm','libvpx'),('av1','webm','libaom-av1'),('avc','mp4','libx264'),('hevc','mp4','libx265')]:
            for streaming in (False,True):
                args=compat.video_args('480',codec,'standard',streaming)
                self.assertEqual(args[args.index('-f')+1],container)
                self.assertEqual(args[args.index('-c:v')+1],video)
                self.assertIn('loudnorm',args[args.index('-af')+1])
                self.assertEqual(compat.video_filename({'codec':codec}),'video.'+container)
                if streaming and container=='mp4':self.assertIn('empty_moov',args[args.index('-movflags')+1])
    def test_fast_path_keeps_video_and_converts_selected_audio(self):
        args=compat.fast_video_args(streaming=True,track='1')
        self.assertIn('0:a:1?',args)
        self.assertEqual(args[args.index('-c:v')+1],'copy')
        self.assertEqual(args[args.index('-c:a')+1],'aac')
        self.assertEqual(args[args.index('-f')+1],'mp4')
        self.assertIn('empty_moov',args[args.index('-movflags')+1])
        self.assertIn('0:a:2?',compat.video_args('720',track='2'))
        with self.assertRaises(compat.core.SyncError):compat.fast_video_args(track='99')
    def test_invalid_values_rejected(self):
        for values in [('800','default','off'),('720','bad','off'),('720','default','-vf'),([], 'default','off')]:
            with self.assertRaises(compat.core.SyncError):compat.validate_profile(*values)

if __name__=='__main__':unittest.main()
