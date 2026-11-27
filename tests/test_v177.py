"""Local XLSX mode: no remote destination access, safe writes, download."""
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch
import yaml
from openpyxl import load_workbook
import main
import table_sync as tables
import webui
from test_v173 import CSV
import test_webui

ROOT=Path(__file__).resolve().parents[1]

class LocalTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.data=Path(tmp.name)
        self.cfg=main.load_config(ROOT/'config.yaml')
        self.task=dict(self.cfg['tasks'][0],name='本地汇总',source='/测速.csv',target='测速/汇总.xlsx',sync_type='local_table',table_mode='all',target_sheet=0,create_if_missing=True)
        self.cfg['tasks']=[self.task]
        self.dav=Mock();self.dav.cfg=self.cfg['webdav'];self.dav.download.return_value=CSV
        self.state=main.State(self.data/'state.json')
        self.path=tables.local_path(self.data,self.task)
    def run_local(self,force=False):
        return main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data,force=force)
    def test_create_dedup_and_no_remote_write(self):
        self.assertEqual(self.run_local(),'synced');self.assertTrue(self.path.is_file())
        with self.path.open('rb') as f: wb=load_workbook(f)
        ws=wb.active;self.assertEqual(ws.max_row,3);self.assertEqual(ws['A1'].value,'日期');self.assertEqual(ws['A2'].value.date(),date.today());self.assertEqual(ws['A2'].number_format,tables.DATE_FORMAT);self.assertEqual(ws['B3'].value,'172.64.155.66');self.assertEqual(ws['G3'].value,87.5);self.assertEqual(ws['G3'].alignment.horizontal,'center');wb.close()
        self.dav.session.assert_not_called();self.assertEqual(self.dav.session.mock_calls,[])
        self.assertEqual(self.state.data[main.task_key(self.task,self.cfg)]['ip_stats'],{'new_ips':2,'total_ips':2,'extracted':3,'deduplicated':1})
        self.assertEqual(self.run_local(),'unchanged')
    def test_append_preserve_other_ip_and_latest(self):
        self.run_local(); self.dav.download.return_value=CSV.splitlines()[0]+b'\n1.1.1.1,8,8,0,30,12,15,SIN,,,\n172.64.155.66,8,8,0,20,99,100,SIN,,,\n'
        self.assertEqual(self.run_local(),'synced');self.assertEqual(tables.target_ips(self.dav,self.task,self.data),{'1.1.1.1','172.64.155.66','104.18.38.88'})
        wb=load_workbook(self.path);self.assertEqual(wb.active['G4'].value,99);wb.close()
        self.assertEqual(self.state.data[main.task_key(self.task,self.cfg)]['ip_stats']['new_ips'],1)
    def test_missing_and_invalid_protect(self):
        self.task['create_if_missing']=False
        with self.assertRaises(main.SyncError):self.run_local()
        self.path.parent.mkdir(parents=True);self.path.write_bytes(b'not a workbook')
        with self.assertRaises(main.SyncError):self.run_local()
        self.assertEqual(self.path.read_bytes(),b'not a workbook');self.assertFalse(self.state.data)
    def test_path_rejection(self):
        for name in ('/tmp/x.xlsx','../x.xlsx','nested/../x.xlsx','C:\\x.xlsx','x.csv','nested//x.xlsx'):
            with self.subTest(name=name),self.assertRaises(main.SyncError):tables.local_path(self.data,dict(self.task,target=name))
        self.path.parent.parent.mkdir();self.path.parent.symlink_to(self.data,target_is_directory=True)
        with self.assertRaises(main.SyncError):tables.local_path(self.data,self.task)
    def test_config_local_no_github_and_distinct_keys(self):
        self.cfg['github']={'branch':'main'};p=self.data/'cfg.yaml';p.write_text(yaml.safe_dump(self.cfg));cfg=main.load_config(p)
        t=cfg['tasks'][0];self.assertTrue(tables.is_table(t));self.assertEqual(t['sync_type'],'local_table')
        self.assertNotEqual(main.task_key(t,cfg),main.task_key(dict(t,sync_type='webdav_table'),cfg))
    def test_custom_columns_and_conflict(self):
        self.task.update(table_mode='custom',output_fields=[{'column':'H'},{'column':'F','decimals':2}]);self.run_local()
        wb=load_workbook(self.path);self.assertEqual([c.value for c in wb.active[1]],['日期','IP 地址','地区码','平均速率(MB/s)']);wb.close()
        original=self.path.read_bytes();self.task['output_fields']=[{'column':'D'}]
        with self.assertRaises(main.SyncError):self.run_local(force=True)
        self.assertEqual(self.path.read_bytes(),original)
    def test_atomic_write_failure(self):
        self.run_local();original=self.path.read_bytes()
        labels,rows=tables.extract_batch(CSV,self.task)
        with patch('main.os.replace',side_effect=OSError('disk')):
            with self.assertRaises(OSError):tables.write_local(self.dav,self.task,labels,rows,date.today(),self.data)
        self.assertEqual(self.path.read_bytes(),original)

class DownloadTest(test_webui.WebTests):
    # Do not inherit fixture's unrelated tests a second time.
    def test_local_download(self):
        cfg=self.get('/api/config').json(); t=cfg['config']['tasks'][0];t.update(sync_type='local_table',target='汇总.xlsx',create_if_missing=True,table_mode='all')
        r=self.post('/api/config',cfg);self.assertEqual(r.status_code,200,r.text)
        effective=main.load_config(self.console.managed);task=effective['tasks'][0];labels,rows=tables.extract_batch(CSV,dict(task,source='x.csv'))
        payload,_=tables.merge_workbook(None,task,labels,rows,date.today());main.atomic_write(tables.local_path(self.data,task),payload)
        r=self.post('/api/local-table/download',{'name':task['name']});self.assertEqual(r.status_code,200,r.text[:100]);self.assertEqual(r.content,payload);self.assertIn('attachment',r.headers['Content-Disposition']);self.assertEqual(self.post('/api/local-table/download',{'name':'../state.json'}).status_code,400)
        self.assertEqual(self.get('/api/local-table/download').status_code,404)

# Only one added HTTP test, fixture methods remain in their original module.
for _name in dir(test_webui.WebTests):
    if _name.startswith('test_'): setattr(DownloadTest,_name,None)
