import tempfile
import threading
import time
import unittest
import os
from pathlib import Path
from types import SimpleNamespace

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import unified_sync as u
import unified_stream as s

class StreamSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.a=u.Local(root,'local-tables')
        self.b=u.Local(root,'unified-files')
        self.a.mkdir('src')
        self.b.mkdir('dst')
        self.manager=SimpleNamespace(console=SimpleNamespace(stop=threading.Event()))
        self.job={'id':'test-stream','a':{'path':'src'},'b':{'path':'dst'},'directory':True,'mode':'twoway','initial':'safe','mirror':True,'baseline':{},'sync_options':{'stable_seconds':0}}

    def run_sync(self):
        baseline,conflicts,changed,message=s.execute(self.manager,self.job,self.a,self.b,None)
        self.job.update(baseline=baseline,conflicts=conflicts)
        return conflicts,changed,message

    def test_large_file(self):
        p=self.a.locate('src/large.bin')
        with p.open('wb') as f:f.truncate(129*1024*1024)
        conflicts,changed,_=self.run_sync()
        self.assertFalse(conflicts)
        self.assertGreaterEqual(changed,1)
        self.assertEqual(self.b.locate('dst/large.bin').stat().st_size,129*1024*1024)

    def test_exclusion_and_delete(self):
        self.job['sync_options']['exclude']=['*.log','cache/']
        self.a.locate('src/a.txt').write_text('a')
        self.a.locate('src/a.log').write_text('log')
        self.a.mkdir('src/cache')
        self.a.locate('src/cache/x').write_text('x')
        self.run_sync()
        self.assertTrue(self.b.locate('dst/a.txt').exists())
        self.assertFalse(self.b.locate('dst/a.log').exists())
        self.assertFalse(self.b.locate('dst/cache').exists())
        self.a.locate('src/a.txt').unlink()
        self.run_sync()
        self.assertFalse(self.b.locate('dst/a.txt').exists())

    def test_conflict(self):
        self.a.locate('src/x').write_text('first')
        self.run_sync()
        self.a.locate('src/x').write_text('left')
        self.b.locate('dst/x').write_text('right')
        self.job['_force_full']=True
        conflicts,_,_=self.run_sync()
        self.assertIn('x',conflicts)
        self.assertEqual(self.a.locate('src/x').read_text(),'left')
        self.assertEqual(self.b.locate('dst/x').read_text(),'right')

    def test_stable_wait(self):
        self.job['sync_options']['stable_seconds']=60
        self.a.locate('src/recent').write_text('recent')
        self.run_sync()
        self.assertFalse(self.b.locate('dst/recent').exists())
        self.assertEqual(self.job['_deferred'],1)
        self.job['sync_options']['stable_seconds']=0
        self.run_sync()
        self.assertTrue(self.b.locate('dst/recent').exists())

    def test_empty_dir_delete(self):
        self.a.mkdir('src/empty')
        self.run_sync()
        self.assertTrue(self.b.locate('dst/empty').is_dir())
        self.a.locate('src/empty').rmdir()
        self.run_sync()
        self.assertFalse(self.b.locate('dst/empty').exists())

    def test_root_disappearance_stops(self):
        self.a.locate('src/x').write_text('x')
        self.run_sync()
        self.a.locate('src/x').unlink()
        self.a.locate('src').rmdir()
        with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/x').exists())

if __name__=='__main__':unittest.main()
