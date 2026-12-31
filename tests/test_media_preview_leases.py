"""Preview quota distinguishes live windows from failed or retiring jobs."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import media_compat as compat
import main as core


class PreviewLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.console=SimpleNamespace(data=Path(self.tmp.name),stop=threading.Event())
        self.manager=compat.Previews(self.console)
        self.saved=patch.object(compat.sm,'saved',return_value={})
        self.saved.start()
        # Keep a cancelled worker in flight to reproduce slow remote reads.
        self.done=threading.Event()
        self.threads=[]
        def worker(ident,j,*args):
            self.threads.append(threading.current_thread())
            self.done.wait(5)
            with self.manager.lock:
                j['working']=False
                self.manager.clean()
        self.worker=patch.object(self.manager,'worker',side_effect=worker)
        self.worker.start()

    def tearDown(self):
        self.console.stop.set()
        self.done.set()
        for thread in self.threads:thread.join(5)
        with self.manager.lock:self.manager.clean()
        self.worker.stop()
        self.saved.stop()
        self.tmp.cleanup()

    def prepare(self,lease='a'*32,owner='owner'):
        return self.manager.manage({'action':'prepare','service':'webdav','path':'test.ts','method':'fast','lease':lease},owner)['id']

    def cancel(self,ident):
        return self.manager.manage({'action':'cancel','id':ident},'owner')

    def test_cancelled_workers_do_not_occupy_window_slots(self):
        first=self.prepare()
        self.cancel(first)
        self.assertTrue(self.manager.jobs[first]['working'])
        second=self.prepare('b'*32)
        third=self.prepare('c'*32)
        with self.assertRaisesRegex(core.SyncError,'两个兼容播放窗口'):
            self.prepare('d'*32)
        self.cancel(second)
        self.cancel(second)  # Idempotent even while a worker is retiring.
        fourth=self.prepare('d'*32)
        self.cancel(third)
        with self.assertRaisesRegex(core.SyncError,'正在释放资源'):
            self.prepare('e'*32)
        self.assertIn(fourth,self.manager.jobs)

    def test_same_window_replaces_lost_or_obsolete_request(self):
        first=self.prepare()
        other=self.prepare('b'*32)
        second=self.prepare()
        self.assertTrue(self.manager.jobs[first]['cancel'].is_set())
        self.assertFalse(self.manager.jobs[other]['cancel'].is_set())
        self.assertFalse(self.manager.jobs[second]['cancel'].is_set())
        with self.assertRaisesRegex(core.SyncError,'两个兼容播放窗口'):
            self.prepare('a'*32,owner='other-session')
        self.assertFalse(self.manager.jobs[second]['cancel'].is_set())

    def test_failed_job_does_not_block_and_status_available(self):
        a=self.prepare();b=self.prepare('b'*32)
        with self.manager.lock:
            for ident in (a,b):
                j=self.manager.jobs[ident]
                j.update(state='error',message='unsupported codec',expires=time.monotonic()+60)
        status=self.manager.manage({'action':'status','id':a},'owner')
        self.assertEqual(status['message'],'unsupported codec')
        self.prepare('c'*32)
        self.prepare('d'*32)

    def test_heartbeat_preserves_live_window_but_stream_does_not_renew(self):
        a=self.prepare();b=self.prepare('b'*32)
        with self.manager.lock:
            j=self.manager.jobs[a]
            j['expires']=time.monotonic()+10
            before=j['expires']
            self.manager.touch(j)
            self.assertEqual(j['expires'],before)
        self.manager.manage({'action':'status','id':a},'owner')
        self.assertGreater(j['expires'],before+100)
        with self.manager.lock:self.manager.jobs[b]['expires']=time.monotonic()-1
        self.prepare('c'*32)
        self.assertTrue(self.manager.jobs[b]['cancel'].is_set())
        self.assertFalse(j['cancel'].is_set())


if __name__=='__main__':unittest.main()
