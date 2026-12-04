"""V1.7.5 statistics, task history, retention and authenticated API."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import requests
import main
import webui
from run_history import History, RETENTION
from test_webui import WebTests as Fixture

ROOT=Path(__file__).resolve().parents[1]

class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.data=Path(tmp.name)
        self.h=History(self.data/'history.sqlite3')
        self.task={'name':'同步','target':'ip.txt'}
        self.stats={'extracted':4,'deduplicated':2,'new_ips':1,'total_ips':3}
    def test_rolling_thirty_days_and_persistence(self):
        with patch('run_history.time.time',return_value=1000000):
            self.h.record(self.task,'synced',self.stats)
        with patch('run_history.time.time',return_value=1000000+RETENTION-1):
            self.assertEqual(History(self.h.path).page('同步')['total'],1)
        with patch('run_history.time.time',return_value=1000000+RETENTION):
            self.h.prune();self.assertEqual(self.h.page('同步')['total'],0)
    def test_pagination_filter_and_order(self):
        with patch('run_history.time.time',return_value=1000000):
            for i in range(52): self.h.record(self.task,'synced',dict(self.stats,total_ips=i))
            self.h.record(dict(self.task,name='另一任务'),'error',{},error='连接失败')
            self.h.record(self.task,'unchanged',self.stats)
            p=self.h.page('同步');self.assertEqual((p['total'],p['pages'],len(p['records'])),(52,2,50))
            self.assertEqual(p['records'][0]['total_ips'],51)
            self.assertEqual(len(self.h.page('同步',2)['records']),2)
            self.assertEqual(self.h.page('另一任务')['records'][0]['error'],'连接失败')
    def test_history_failure_not_sync_failure(self):
        c=webui.Console(ROOT/'config.yaml',self.data)
        with patch.object(c.history,'record',side_effect=OSError('disk')):
            c.record_history(self.task,'synced',self.stats)

class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.data=Path(tmp.name)
        self.cfg=main.load_config(ROOT/'config.yaml');self.task=dict(self.cfg['tasks'][0],source='x.csv');self.cfg['tasks']=[self.task]
        self.cfg['monitor']['retry_count']=2
        self.c=webui.Console(ROOT/'config.yaml',self.data)
        self.dav=Mock();self.dav.download.return_value=b'ip,b,c,d,e,f,g,h\n1.1.1.1,,,,,2,,HKG\n8.8.8.8,,,,,3,,USA\n8.8.8.8,,,,,4,,HKG\n'
        self.gh=main.GitHub.__new__(main.GitHub);self.gh.cfg=self.cfg['github'];self.gh.base='https://api.github.com/repos/test/test';self.gh.session=Mock();self.gh.read=Mock(return_value=(b'1.1.1.1 #old\n','sha'));self.gh.session.put.return_value=Mock(status_code=200)
    def cycle(self):
        self.c.stop.clear()
        # Virtual clock: complete the retry sequence, then stop before the next regular poll.
        tick=[0]
        def wait(delay):
            if self.c.snapshot()['tasks'][self.task['name']]['state']=='retrying': tick[0]+=delay
            else: self.c.stop.set()
        with patch('main.load_config',return_value=self.cfg),patch('main.WebDAV',return_value=self.dav),patch('main.GitHub',return_value=self.gh),patch('webui.time.monotonic',side_effect=lambda:tick[0]),patch.object(self.c.wake,'wait',side_effect=wait):
            self.c.worker()
    def test_success_unchanged_and_manual(self):
        self.cycle();name=self.task['name'];status=self.c.snapshot()['tasks'][name]
        expected={'extracted':3,'deduplicated':2,'new_ips':1,'total_ips':2}
        self.assertEqual({k:status[k] for k in expected},expected)
        self.assertEqual(self.c.history.page(name)['total'],1)
        self.cycle();self.assertEqual(self.c.history.page(name)['total'],1)
        self.assertEqual(self.c.snapshot()['tasks'][name]['extracted'],3)
        self.c.pending.add(name);self.cycle();p=self.c.history.page(name)
        self.assertEqual(p['total'],2);self.assertEqual(p['records'][0]['trigger'],'manual')
        self.assertEqual(main.State(self.data/'state.json').data[main.task_key(self.task,self.cfg)]['ip_stats'],expected)
    def test_failure_only_once_after_retries(self):
        self.gh.session.put.return_value=Mock(status_code=409);self.cycle()
        p=self.c.history.page(self.task['name']);self.assertEqual(p['total'],1)
        row=p['records'][0];self.assertEqual(row['result'],'error');self.assertEqual(row['extracted'],3);self.assertIsNone(row['deduplicated']);self.assertIn('409',row['error'])
        self.assertEqual(self.gh.session.put.call_count,2);self.assertFalse((self.data/'state.json').exists())

class APITests(Fixture):
    def test_history_api_auth_validation_and_clear_logs_independent(self):
        task=self.console.config()['config']['tasks'][0]
        self.console.history.record(task,'synced',{'extracted':3,'deduplicated':1,'new_ips':2,'total_ips':5})
        obj={'name':task['name'],'page':1}
        self.assertEqual(requests.post(self.url+'/api/history',json=obj,headers=self.headers,timeout=5).status_code,401)
        self.assertEqual(requests.post(self.url+'/api/history',json=obj,auth=self.auth,timeout=5).status_code,403)
        r=self.post('/api/history',obj);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['records'][0]['extracted'],3)
        self.assertEqual(self.post('/api/history',dict(obj,page=0)).status_code,400)
        self.assertEqual(self.post('/api/history',{'name':'不存在'}).status_code,400)
        self.assertEqual(self.post('/api/logs/clear',{'confirm':True}).status_code,200)
        self.assertEqual(self.post('/api/history',obj).json()['total'],1)
for name in list(vars(Fixture)):
    if name.startswith('test_'):setattr(APITests,name,None)
del Fixture
