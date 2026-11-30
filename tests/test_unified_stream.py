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
        self.manager=SimpleNamespace(console=SimpleNamespace(stop=threading.Event(),data=root))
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

    def test_history_recycle_and_conflict_copies(self):
        import sync_protection as p
        self.a.locate('src/x').write_text('first')
        self.run_sync()
        self.a.locate('src/x').write_text('second')
        self.job['_force_full']=True
        self.run_sync()
        self.a.locate('src/x').write_text('left')
        self.b.locate('dst/x').write_text('right')
        self.run_sync()
        self.run_sync()
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertEqual(sum(r['reason']=='conflict' for r in items),2)
        self.assertEqual(sum(r['reason']=='overwrite' for r in items),1)
        self.job['sync_options']['conflict_policy']='a'
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'left')
        self.a.locate('src/x').unlink()
        self.run_sync()
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertTrue(any(r['reason']=='delete' for r in items))
        for r in items:
            self.assertEqual(__import__('hashlib').sha256((p.folder(self.manager.console.data,self.job['id'])/r['id']/'content').read_bytes()).hexdigest(),r['digest'])

    def test_batch_delete_guard_requires_matching_approval(self):
        self.job['sync_options']['delete_count']=1
        for name in ('x','y','z'):self.a.locate('src/'+name).write_text(name)
        self.run_sync()
        self.a.locate('src/x').unlink();self.a.locate('src/y').unlink()
        with self.assertRaises(Exception):self.run_sync()
        token=self.job['_blocked_delete']['token']
        self.assertTrue(self.b.locate('dst/x').exists())
        self.assertTrue(self.b.locate('dst/y').exists())
        self.a.locate('src/z').unlink()
        self.job['_delete_approval']=token
        with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/z').exists())
        self.job['_delete_approval']=self.job['_blocked_delete']['token']
        self.run_sync()
        self.assertFalse(self.b.locate('dst/x').exists())
        self.assertFalse(self.b.locate('dst/z').exists())

    def test_history_capacity_fails_before_overwrite(self):
        self.job['sync_options']['history_mib']=1
        self.a.locate('src/x').write_bytes(b'a'*(2*1024*1024))
        self.run_sync()
        self.a.locate('src/x').write_text('new')
        self.job['_force_full']=True
        with self.assertRaises(Exception):self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_bytes(),b'a'*(2*1024*1024))

    def test_mirror_event_does_not_bypass_delete_guard(self):
        self.job['sync_options']['delete_count']=1
        for name in ('x','y'):self.a.locate('src/'+name).write_text(name)
        self.run_sync()
        for name in ('x','y'):self.a.locate('src/'+name).unlink()
        self.job.update(_events_only=True,_events=[('a','x')])
        with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/x').exists())
        self.assertTrue(self.b.locate('dst/y').exists())

    def test_recover_deleted_file_without_overwrite(self):
        root=self.manager.console.data
        self.job['a'].update(service='local',profile_id='local-tables')
        self.job['b'].update(service='local',profile_id='unified-files')
        self.a.locate('src/x').write_text('recover me')
        self.run_sync()
        self.a.locate('src/x').unlink()
        self.run_sync()
        console=SimpleNamespace(data=root,stop=threading.Event(),file_write_lock=threading.RLock())
        manager=u.Manager(console)
        self.job.update(enabled=False)
        manager.jobs[self.job['id']]=self.job
        data=manager.handle({'action':'sync_history','id':self.job['id']})
        record=next(r for r in data['history'] if r['reason']=='delete')
        request={'action':'sync_history_restore','id':self.job['id'],'record':record['id'],'side':'a','path':'x.restored','confirm':True}
        manager.handle(request)
        self.assertEqual(self.a.locate('src/x.restored').read_text(),'recover me')
        with self.assertRaises(Exception):manager.handle(request)
        self.job['enabled']=True
        with self.assertRaises(Exception):manager.handle({**request,'path':'another'})
        self.assertFalse(self.a.locate('src/another').exists())

    def test_retention_prunes_old_versions(self):
        import sync_protection as p
        self.job['sync_options']['keep_versions']=2
        self.job['_force_full']=True
        for value in ('a','b','c','d'):
            self.a.locate('src/x').write_text(value)
            self.run_sync()
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertEqual(len(items),2)
        values=[(p.folder(self.manager.console.data,self.job['id'])/r['id']/'content').read_text() for r in items]
        self.assertEqual(values,['c','b'])

if __name__=='__main__':unittest.main()
