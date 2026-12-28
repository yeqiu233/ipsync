import sys, threading, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from storage_locks import StorageLocks,keys

class LockTests(unittest.TestCase):
    def test_other_scope_can_run_and_same_scope_waits(self):
        lock=StorageLocks();other=threading.Event();same=threading.Event();barrier=threading.Event()
        def work(keys,event):
            with lock.scoped(keys):event.set()
        def legacy():
            with lock:barrier.set()
        with lock.scoped(['a']):
            a=threading.Thread(target=work,args=(['a'],same));b=threading.Thread(target=work,args=(['b'],other))
            a.start();b.start()
            self.assertTrue(other.wait(2));self.assertFalse(same.is_set())
            c=threading.Thread(target=legacy);c.start();self.assertFalse(barrier.wait(.05))
        for t in (a,b,c):t.join(2);self.assertFalse(t.is_alive())
        self.assertTrue(same.is_set());self.assertTrue(barrier.is_set())
    def test_nested_exclusive_and_scoped(self):
        lock=StorageLocks()
        with lock:
            with lock:
                with lock.scoped(['a']):pass
        with lock.scoped(['a','b']):
            with lock.scoped(['b']):pass

    def test_distinct_netdisk_providers_do_not_block(self):
        a=keys('netdisk',{'provider':'baidu','credential':'one'})
        alias=keys('netdisk',{'provider':'baidu','credential':'other'})
        b=keys('netdisk',{'provider':'quark','credential':'one'})
        self.assertEqual(a,alias)
        self.assertNotEqual(a,b)
        lock=StorageLocks();other=threading.Event()
        def work():
            with lock.scoped(b):other.set()
        with lock.scoped(a):
            t=threading.Thread(target=work);t.start();self.assertTrue(other.wait(1))
        t.join(1)
