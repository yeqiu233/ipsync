"""Independent task policies, deadlines, retries, persistent overrides."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import yaml
import main
import webui
import table_sync as tables
import test_webui
from test_v173 import CSV

ROOT=Path(__file__).resolve().parents[1]

class PolicyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.data=Path(tmp.name)
        self.cfg=main.load_config(ROOT/'config.yaml')
        self.task=dict(self.cfg['tasks'][0],source='x.csv')
        self.cfg['tasks']=[self.task]
    def test_partial_override_and_key_compatibility(self):
        key=main.task_key(self.task,self.cfg)
        self.task['monitor']={'interval':120,'process_on_start':False}
        self.assertEqual(main.effective_monitor(self.task,self.cfg),dict(self.cfg['monitor'],interval=120,process_on_start=False))
        self.assertEqual(main.task_key(self.task,self.cfg),key)
        self.cfg['monitor']['retry_count']=7
        self.assertEqual(main.effective_monitor(self.task,self.cfg)['retry_count'],7)
        p=self.data/'config.yaml';p.write_text(yaml.safe_dump(self.cfg));loaded=main.load_config(p)
        self.assertEqual(loaded['tasks'][0]['monitor'],self.task['monitor'])
    def test_invalid_override_rejected_even_disabled(self):
        p=self.data/'config.yaml'
        for invalid in [{'interval':4},{'retry_count':0},{'retry_interval':False},{'process_on_start':'false'},{'interval':None},{'typo':1},[],None]:
            for enabled in (True,False):
                self.task.update(monitor=invalid,enabled=enabled);p.write_text(yaml.safe_dump(self.cfg))
                with self.subTest(invalid=invalid,enabled=enabled),self.assertRaises(main.SyncError):main.load_config(p,allow_no_tasks=True)
    def test_startup_behavior_github(self):
        dav,gh=Mock(),Mock();dav.download.return_value=b'ip,b,c,d,e,f,g,h\n1.1.1.1,,,,,2,,HKG\n';state=main.State(self.data/'state.json')
        self.task['monitor']={'process_on_start':False}
        self.assertEqual(main.run_task(self.task,self.cfg,dav,gh,state,self.data),'baseline');gh.write.assert_not_called()
        self.task['monitor']['process_on_start']=True
        self.assertEqual(main.run_task(self.task,self.cfg,dav,gh,state,self.data),'unchanged');gh.write.assert_not_called()
        self.assertEqual(main.run_task(self.task,self.cfg,dav,gh,state,self.data,force=True),'synced');gh.write.assert_called_once()
    def test_startup_behavior_both_table_types(self):
        dav=Mock();dav.cfg=self.cfg['webdav'];dav.download.return_value=CSV
        self.cfg['monitor']['process_on_start']=True
        for kind in ('webdav_table','local_table'):
            t=dict(self.task,sync_type=kind,target=kind+'.xlsx',table_mode='all',target_sheet=0,create_if_missing=True,monitor={'process_on_start':False})
            state=main.State(self.data/'state.json')
            with patch('table_sync.write',return_value={}) as remote,patch('table_sync.write_local',return_value={}) as local:
                self.assertEqual(main.run_task(t,self.cfg,dav,None,state,self.data),'baseline')
                remote.assert_not_called();local.assert_not_called()
                self.assertEqual(main.run_task(t,self.cfg,dav,None,state,self.data,force=True),'synced')
                (remote if kind=='webdav_table' else local).assert_called_once()
    def test_override_true_when_global_false(self):
        self.cfg['monitor']['process_on_start']=False;self.task['monitor']={'process_on_start':True}
        dav,gh=Mock(),Mock();dav.download.return_value=b'ip,b,c,d,e,f,g,h\n1.1.1.1,,,,,2,,HKG\n'
        self.assertEqual(main.run_task(self.task,self.cfg,dav,gh,main.State(self.data/'state.json'),self.data),'synced')
    def test_deadlines_and_policy_edit_without_resync(self):
        a=self.task;b=dict(a,name='B',target='b.txt',monitor={'interval':300})
        self.cfg['tasks']=[a,b];sc=main.TaskSchedule();sc.refresh(self.cfg,0)
        self.assertEqual(sc.ready(0),[a['name'],'B'])
        for t in (a,b):sc.begin(t['name']);sc.finish(t['name'],0)
        sc.refresh(self.cfg,10);self.assertEqual(sc.ready(10),[])
        self.assertEqual(sc.ready(60),[a['name']]);self.assertEqual(sc.ready(300),[a['name'],'B'])
        a['monitor']={'interval':120};sc.refresh(self.cfg,20)
        self.assertEqual(sc.entries[a['name']]['due'],120)
        sc.force({'B'},20);self.assertEqual(sc.ready(20),['B'])
        self.assertTrue(sc.begin('B')[2]);sc.finish('B',20)
        self.assertEqual(sc.entries['B']['due'],320)
        self.cfg['tasks']=[a];sc.refresh(self.cfg,21);self.assertNotIn('B',sc.entries)
    def test_retry_sequence_not_blocking_other_tasks(self):
        a=dict(self.task,name='A',monitor={'interval':60,'retry_count':3,'retry_interval':20});b=dict(self.task,name='B',target='b.txt',monitor={'interval':5})
        self.cfg['tasks']=[a,b];c=webui.Console(ROOT/'config.yaml',self.data);tick=[0];seen=[]
        def run(task,*args,**kwargs):
            seen.append((task['name'],tick[0],kwargs['force']))
            if task['name']=='A':raise main.SyncError('模拟失败')
            return 'unchanged'
        def wait(delay):
            if tick[0]>=60:c.stop.set()
            else:tick[0]+=delay
        with patch('main.load_config',return_value=self.cfg),patch('main.WebDAV',return_value=Mock()),patch('main.GitHub',return_value=Mock()),patch('main.run_task',side_effect=run),patch.object(c,'task_stats',return_value={}),patch('webui.time.monotonic',side_effect=lambda:tick[0]),patch.object(c.wake,'wait',side_effect=wait):
            c.worker()
        self.assertEqual([t for n,t,_ in seen if n=='A'],[0,20,60])
        self.assertEqual([t for n,t,_ in seen if n=='B'],list(range(0,61,5)))
        self.assertEqual(c.history.page('A')['total'],1)
        self.assertEqual(c.snapshot()['tasks']['A']['state'],'error')
        self.assertEqual(c.snapshot()['tasks']['B']['monitor']['interval'],5)
    def test_retry_policy_snapshot_and_independent_interval(self):
        t=self.task;t['monitor']={'retry_count':2,'retry_interval':7,'interval':45};sc=main.TaskSchedule();sc.refresh(self.cfg,0);name=t['name']
        attempt,policy,manual=sc.begin(name);self.assertEqual((attempt,policy['retry_count'],manual),(1,2,False));self.assertTrue(sc.retry(name,2));self.assertEqual(sc.entries[name]['due'],9)
        t['monitor']['retry_count']=4;t['monitor']['interval']=100;sc.refresh(self.cfg,3);self.assertEqual(sc.entries[name]['due'],9)
        self.assertEqual(sc.begin(name)[1]['retry_count'],2);self.assertFalse(sc.retry(name,9));sc.finish(name,9);self.assertEqual(sc.entries[name]['due'],109)

class PolicyAPI(test_webui.WebTests):
    def test_policy_save_import_and_clear(self):
        obj=self.get('/api/config').json();t=obj['config']['tasks'][0];t['monitor']={'interval':90,'process_on_start':False}
        r=self.post('/api/config',obj);self.assertEqual(r.status_code,200,r.text);obj=r.json()
        self.assertEqual(self.get('/api/config').json()['config']['tasks'][0]['monitor'],{'interval':90,'process_on_start':False})
        imported=self.post('/api/config/import',{'config':obj['config']});self.assertEqual(imported.status_code,200,imported.text)
        del obj['config']['tasks'][0]['monitor'];r=self.post('/api/config',obj);self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn('monitor',r.json()['config']['tasks'][0]);self.assertEqual(main.effective_monitor(main.load_config(self.console.managed)['tasks'][0],main.load_config(self.console.managed))['interval'],60)

for _name in dir(test_webui.WebTests):
    if _name.startswith('test_'):setattr(PolicyAPI,_name,None)
