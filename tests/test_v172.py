import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import requests
import main
import webui
from test_webui import WebTests as Fixture

ROOT = Path(__file__).resolve().parents[1]

class UpgradeTests(Fixture):
    def test_credentials_and_token_save(self):
        with patch.dict(os.environ, {'WEBDAV_USERNAME':'demo-user','WEBDAV_PASSWORD':'demo-password','GITHUB_TOKEN':'old-token'}):
            obj=self.get('/api/config').json()
            self.assertNotIn('demo-password',str(obj))
            r=self.post('/api/credentials',{'revision':obj['revision']})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()['credentials']['webdav'],{'username':'demo-user','password':'demo-password'})
            self.assertEqual(r.json()['credentials']['github']['token'],'old-token')
            self.assertEqual(requests.post(self.url+'/api/credentials',json={'revision':obj['revision']},headers=self.headers,timeout=5).status_code,401)
            self.assertEqual(requests.post(self.url+'/api/credentials',json={'revision':obj['revision']},auth=self.auth,timeout=5).status_code,403)
            with patch('main.requests.Session') as session:
                # Direct method to avoid mocking HTTP test transport.
                new=self.console.save_token({'revision':obj['revision'],'token':' new-token '})
                session.assert_not_called()
            self.assertEqual(new['config'],obj['config'])
            self.assertNotIn('new-token',str(new))
            self.assertEqual(self.post('/api/credentials',{'revision':new['revision']}).json()['credentials']['github']['token'],'new-token')
            self.assertEqual(self.post('/api/github/token',{'revision':obj['revision'],'token':'stale'}).status_code,400)
            self.assertEqual(self.post('/api/github/token',{'revision':new['revision'],'token':'中文'}).status_code,400)
            self.assertEqual(self.post('/api/credentials',{'revision':new['revision']}).json()['credentials']['github']['token'],'new-token')
    def test_import_validate_and_preserve_credentials(self):
        obj=self.get('/api/config').json();obj['credentials']={'github':{'token':'saved-token'},'webdav':{'username':'saved-user','password':'saved-pass'}}
        saved=self.post('/api/config',obj).json();draft=saved['config'];draft['monitor']['interval']=180;draft['github']['token']='ignored-token';draft['tasks'][0]['ui_collapsed']=True;draft['tasks'][0]['ui_columns_collapsed']=True
        result=self.post('/api/config/import',{'config':draft});self.assertEqual(result.status_code,200,result.text)
        self.assertNotIn('ignored-token',result.text);self.assertNotIn('saved-token',result.text)
        self.assertEqual(self.get('/api/config').json()['config']['monitor']['interval'],60)
        imported=result.json()['config'];self.assertTrue(imported['tasks'][0]['ui_columns_collapsed'])
        r=self.post('/api/config',{'config':imported,'revision':saved['revision']});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.post('/api/credentials',{'revision':r.json()['revision']}).json()['credentials']['github']['token'],'saved-token')
        imported['tasks'][0]['output_fields']=[{'column':'XFE'}]
        self.assertEqual(self.post('/api/config/import',{'config':imported}).status_code,400)
    def test_fold_persistence(self):
        obj=self.get('/api/config').json();cfg=main.load_config(ROOT/'config.yaml');key=main.task_key(cfg['tasks'][0],cfg)
        obj['config']['tasks'][0].update(ui_collapsed=True,ui_columns_collapsed=True)
        result=self.post('/api/config',obj);self.assertEqual(result.status_code,200,result.text)
        stored=main.load_config(self.console.managed);self.assertEqual(main.task_key(stored['tasks'][0],stored),key)
        self.assertTrue(webui.Console(ROOT/'config.yaml',self.data).config()['config']['tasks'][0]['ui_collapsed'])
        self.assertTrue(webui.Console(ROOT/'config.yaml',self.data).config()['config']['tasks'][0]['ui_columns_collapsed'])
    def test_token_endpoint(self):
        obj=self.get('/api/config').json();r=self.post('/api/github/token',{'revision':obj['revision'],'token':'abc-token'});self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn('abc-token',r.text)
        self.assertEqual(self.post('/api/credentials',{'revision':r.json()['revision']}).json()['credentials']['github']['token'],'abc-token')

for name in list(vars(Fixture)):
    if name.startswith('test_'):setattr(UpgradeTests,name,None)
del Fixture

class StatsTests(unittest.TestCase):
    def setUp(self):
        self.cfg=main.load_config(ROOT/'config.yaml');self.task=dict(self.cfg['tasks'][0],source='x.csv');self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.data=Path(self.tmp.name)
        self.state=main.State(self.data/'state.json');self.key=main.task_key(self.task,self.cfg)
        self.gh=main.GitHub.__new__(main.GitHub);self.gh.cfg=self.cfg['github'];self.gh.base='https://api.github.com/repos/test/test';self.gh.session=Mock();self.gh.read=Mock()
    def test_unique_count_and_new_count(self):
        self.gh.read.return_value=(b'1.1.1.1 #old\n1.1.1.1 #dup\n2001:0db8::1\n# comment\n', 'sha')
        self.gh.session.put.return_value=Mock(status_code=200)
        stats=self.gh.write(self.task,['1.1.1.1 #new','2001:db8::1 #new','8.8.8.8','8.8.8.8','invalid'])
        self.assertEqual(stats,{'new_ips':1,'total_ips':3,'extracted':5,'deduplicated':4})
    def test_no_commit_zero(self):
        self.gh.read.return_value=(b'1.1.1.1\n','sha')
        self.assertEqual(self.gh.write(self.task,['1.1.1.1']),{'new_ips':0,'total_ips':1,'extracted':1,'deduplicated':1});self.gh.session.put.assert_not_called()
    def test_failed_commit_does_not_record(self):
        self.gh.read.return_value=(b'1.1.1.1\n','sha');self.gh.session.put.return_value=Mock(status_code=409)
        dav=Mock();dav.download.return_value=b'ip,b,c,d,e,f,g,h\n8.8.8.8,,,,,2,,HKG\n'
        with self.assertRaises(main.SyncError): main.run_task(self.task,self.cfg,dav,self.gh,self.state,self.data)
        self.assertFalse(self.state.path.exists())
        self.gh.session.put.return_value=Mock(status_code=200)
        main.run_task(self.task,self.cfg,dav,self.gh,self.state,self.data)
        self.assertEqual(main.State(self.state.path).data[self.key]['ip_stats'],{'new_ips':1,'total_ips':2,'extracted':1,'deduplicated':0})
        dav.download.return_value=b'ip,b,c,d,e,f,g,h\n8.8.8.8,different,,,,2,,HKG\n'
        self.assertEqual(main.run_task(self.task,self.cfg,dav,self.gh,self.state,self.data),'unchanged')
        self.assertEqual(main.State(self.state.path).data[self.key]['ip_stats'],{'new_ips':1,'total_ips':2,'extracted':1,'deduplicated':0})
    def test_backfill_without_writing(self):
        self.state.record(self.key,'existing','old-hash');self.gh.read.return_value=(b'1.1.1.1\n1.1.1.1 #old\n8.8.8.8\n# comment\n','sha')
        console=webui.Console(ROOT/'config.yaml',self.data)
        self.assertEqual(console.task_stats(self.task,self.cfg,self.gh,self.state),{'new_ips':None,'total_ips':2})
        self.assertEqual(self.state.data[self.key]['content_sha256'],'existing')
        self.assertEqual(console.task_stats(self.task,self.cfg,self.gh,main.State(self.state.path)),{'new_ips':None,'total_ips':2})
        self.gh.read.assert_called_once();self.gh.session.put.assert_not_called()
    def test_stats_only_does_not_bypass_baseline(self):
        self.cfg['monitor']['process_on_start']=False;self.state.update(self.key,{'ip_stats':{'new_ips':None,'total_ips':1}})
        dav=Mock();dav.download.return_value=b'ip,b,c,d,e,f,g,h\n8.8.8.8,,,,,2,,HKG\n'
        self.assertEqual(main.run_task(self.task,self.cfg,dav,self.gh,self.state,self.data),'baseline');self.gh.read.assert_not_called()
