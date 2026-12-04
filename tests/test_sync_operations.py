import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import unified_sync as u
import sync_operations as o
import sync_journal
import unified_stream as s

class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        console=SimpleNamespace(data=root,stop=threading.Event(),file_write_lock=threading.RLock())
        self.manager=u.Manager(console)
        self.a=u.Local(root,'local-tables');self.a.mkdir('src')
        self.b=u.Local(root,'unified-files');self.b.mkdir('dst')
        self.job=dict(id='job',name='test',mode='twoway',directory=True,mirror=False,initial='safe',enabled=False,state='conflict',a=dict(service='local',profile_id='local-tables',path='src'),b=dict(service='local',profile_id='unified-files',path='dst'),conflicts=['x.txt'],baseline={},sync_options={'stable_seconds':0})
        self.manager.jobs['job']=self.job
        self.a.locate('src/x.txt').write_text('left')
        self.b.locate('dst/x.txt').write_text('right')
    def call(self,action,**kw):return self.manager.handle(dict(id='job',action=action,**kw))
    def test_keep_both_and_diff(self):
        result=self.call('conflict_detail',path='x.txt',compare=['a','b'])
        self.assertTrue(result['conflict'])
        self.assertIn('-left',result['diff'])
        self.assertIn('+right',result['diff'])
        self.call('conflict_apply',path='x.txt',token=result['token'],prefer='a',keep_both=True,confirm=True)
        self.assertEqual(self.b.locate('dst/x.txt').read_text(),'left')
        variants=list(self.a.locate('src').glob('*.conflict-*'))
        self.assertEqual(len(variants),1)
        self.assertEqual(variants[0].read_text(),'right')
        self.assertEqual(self.b.locate('dst/'+variants[0].name).read_text(),'right')
        self.assertEqual(self.job['conflicts'],[])
    def test_stale_token_and_enabled_job(self):
        result=self.call('conflict_detail',path='x.txt')
        self.b.locate('dst/x.txt').write_text('new')
        with self.assertRaisesRegex(Exception,'冲突内容已变化'):
            self.call('conflict_apply',path='x.txt',token=result['token'],prefer='a',confirm=True)
        self.assertEqual(self.b.locate('dst/x.txt').read_text(),'new')
        self.job['enabled']=True
        with self.assertRaisesRegex(Exception,'暂停任务'):
            self.call('conflict_apply',path='x.txt',token=result['token'],prefer='a',confirm=True)
    def test_retry_only_one_file(self):
        self.job['conflicts']=[]
        self.b.locate('dst/x.txt').unlink()
        self.a.locate('src/other').write_text('untouched')
        run=self.manager.journal.begin(self.job)
        self.manager.journal.event('job',run,'x.txt','a','error','network')
        self.manager.journal.finish('job',run)
        event=self.manager.journal.details('job',failed=True)['rows'][0]['id']
        self.call('retry_file',record=event,confirm=True)
        self.assertEqual(self.b.locate('dst/x.txt').read_text(),'left')
        self.assertFalse(self.b.locate('dst/other').exists())
    def test_pause_and_continue_request(self):
        self.manager.busy.add('job')
        self.manager.cancel_sync['job']=threading.Event()
        self.call('stop_transfer')
        self.assertTrue(self.manager.cancel_sync['job'].is_set())
        self.assertTrue(self.job['transfer_paused'])
        self.assertFalse(self.job['enabled'])
        self.manager.busy.clear()
        self.call('continue_transfer')
        self.assertIn('job',self.manager.queued)

    def test_sentinel_blocks_replaced_storage(self):
        import sync_safety as safety
        self.call('sentinel_enroll',confirm=True)
        self.assertEqual(set(self.job['sentinels']),{'0','1'})
        self.assertTrue(self.call('sync_health')['ok'])
        marker=safety.sentinel_path(self.job,self.job['a'])
        self.a.locate(marker).write_text('wrong')
        self.assertFalse(self.call('sync_health')['ok'])
        with self.assertRaisesRegex(Exception,'哨兵'):
            self.call('conflict_detail',path='x.txt')
        with self.assertRaisesRegex(Exception,'哨兵'):
            self.call('sentinel_enroll',confirm=True)

    def test_index_cache_roundtrip_and_mismatch(self):
        import json
        self.job['index_a']={'x.txt':[['stat',1,2],'hash']}
        self.manager.persist()
        raw=json.loads(self.manager.path.read_text())['job']
        self.assertNotIn('index_a',raw)
        self.assertIn('index_generation',raw)
        reopened=u.Manager(self.manager.console)
        self.assertEqual(reopened.jobs['job']['index_a'],self.job['index_a'])
        raw['index_generation']='missing'
        self.manager.path.write_text(json.dumps({'job':raw}))
        reopened=u.Manager(self.manager.console)
        self.assertFalse(reopened.jobs['job'].get('index_a'))
        self.assertEqual(reopened.jobs['job']['last_full'],0)

    def test_smart_recovery_only_before_writes(self):
        self.job.update(enabled=True,initial='safe')
        self.job['sync_options']['smart_recovery']=True
        self.manager.persist()
        run=self.manager.journal.begin({**self.job,'_recoverable':True})
        reopened=u.Manager(self.manager.console)
        self.assertTrue(reopened.jobs['job']['enabled'])
        run=reopened.journal.begin({**self.job,'_recoverable':True})
        reopened.journal.event('job',run,'x.txt','a','running')
        paused=u.Manager(self.manager.console)
        self.assertFalse(paused.jobs['job']['enabled'])

    def test_fanout_conflict_scope_and_stale_token(self):
        import sync_fanout as fan
        self.job.update(mode='oneway',extra_targets=[{'service':'local','profile_id':'unified-files','path':'third'}])
        self.b.mkdir('third')
        self.b.locate('third/x.txt').write_text('other')
        k=fan.key(self.job['extra_targets'][0])
        self.job['fanout_states']={k:{'conflicts':['x.txt'],'baseline':{}}}
        r=self.call('fanout_conflict_detail',target=k,path='x.txt',compare=True)
        self.assertTrue(r['conflict'])
        self.b.locate('third/x.txt').write_text('new')
        with self.assertRaisesRegex(Exception,'冲突版本已变化'):
            self.call('fanout_conflict_apply',target=k,path='x.txt',token=r['token'],confirm=True)
        r=self.call('fanout_conflict_detail',target=k,path='x.txt')
        self.call('fanout_conflict_apply',target=k,path='x.txt',token=r['token'],confirm=True)
        self.assertEqual(self.b.locate('third/x.txt').read_text(),'left')
        self.assertEqual(self.b.locate('dst/x.txt').read_text(),'right')
        self.assertEqual(self.job['fanout_states'][k]['conflicts'],[])

    def test_health_read_only(self):
        result=self.call('sync_health')
        self.assertTrue(result['ok'])
        self.assertEqual(result['endpoints'][0]['write'],'未执行写入测试')
    def test_restart_applies_verified_checkpoint_and_pauses(self):
        self.manager.persist()
        run=self.manager.journal.begin(self.job)
        self.manager.journal.checkpoint('job',run,'x.txt',['verified','verified'])
        reopened=u.Manager(self.manager.console)
        self.assertFalse(reopened.jobs['job']['enabled'])
        self.assertEqual(reopened.jobs['job']['baseline']['x.txt'],['verified','verified'])
        self.assertFalse(reopened.journal.interrupted())
