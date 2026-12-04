import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import sync_journal

class JournalTests(unittest.TestCase):
    def test_registered_stage_cleanup(self):
        import os
        import time
        from types import SimpleNamespace
        import unified_sync as u
        import unified_stream as s
        with tempfile.TemporaryDirectory() as d:
            journal=sync_journal.Journal(d)
            storage=u.Local(d,'unified-files')
            storage.mkdir('root')
            path=storage.locate('root/.ipsync-sync-test.stage')
            path.write_bytes(b'x')
            unrelated=storage.locate('root/.ipsync-sync-other.stage');unrelated.write_bytes(b'x')
            journal.register_stage('job',path,path.stat())
            old=time.time()-90000
            os.utime(path,(old,old));os.utime(unrelated,(old,old))
            with journal.db() as db:db.execute('UPDATE stages SET created=?',(old,))
            s.cleanup_local_stages(SimpleNamespace(journal=journal),{'id':'job','directory':True},[storage],[{'path':'root'}])
            self.assertFalse(path.exists());self.assertTrue(unrelated.exists())

    def test_reopen_recovers_verified_checkpoints(self):
        with tempfile.TemporaryDirectory() as d:
            job={'id':'test','mode':'twoway','directory':True,'a':{'path':'a'},'b':{'path':'b'}}
            journal=sync_journal.Journal(d)
            run=journal.begin(job)
            journal.event('test',run,'x','a','running')
            journal.checkpoint('test',run,'x',['a','a'])
            journal.event('test',run,'x','a','success')
            journal.checkpoint('test',run,'deleted',None)
            journal.event('test',run,'y','b','error','network')
            reopened=sync_journal.Journal(d)
            self.assertEqual(reopened.interrupted(),[('test',run,sync_journal.signature(job),{'x':['a','a'],'deleted':None})])
            self.assertEqual(reopened.details('test',failed=True)['rows'][0]['path'],'y')
            with self.assertRaises(Exception):reopened.begin(job)
            reopened.finish('test',run)
            self.assertEqual(reopened.interrupted(),[])
            self.assertEqual(reopened.details('test')['total'],3)
            self.assertNotEqual(reopened.begin(job),run)
