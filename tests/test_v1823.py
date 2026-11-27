import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import requests
import dns_sync as dns
import webui
from run_history import History, DNSHistory, DNS_RETENTION, RETENTION
from test_v180_dns import task, config, record, ROOT

class DNSAuditTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.data=Path(d.name)
        self.t=task(count=2);self.cfg=config(self.t);self.console=webui.Console(ROOT/'config.yaml',self.data)
        self.old=[record('1.1.1.1',1),record('2.2.2.2',2)]
        self.fresh={'ips':['3.3.3.3'],'eligible':1,'read_rows':1,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26','selection_details':[{'ip':'3.3.3.3','date':'2026-11-26','speed':'15.2'}]}
    def run_case(self, actual, mode='conservative', fresh=None, batch_error=None):
        t={**self.t,'upload_mode':mode}
        with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=dict(self.fresh if fresh is None else fresh)),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.side_effect=[self.old,actual]
            if batch_error:cf.batch.side_effect=batch_error
            self.console.execute_dns(t,self.cfg,force=True,manual=True)
        return self.console.dns_history.page(t['name'])['records'][0]
    def test_conservative_snapshots_fallback_and_reload(self):
        row=self.run_case([self.old[0],record('3.3.3.3',3)])
        a=row['ip_details'];self.assertEqual(a['old_ips'],['1.1.1.1','2.2.2.2']);self.assertEqual(a['selected_ips'],['3.3.3.3']);self.assertEqual(a['fallback_ips'],['1.1.1.1']);self.assertEqual(a['removed_ips'],['2.2.2.2']);self.assertEqual(a['added_ips'],['3.3.3.3']);self.assertEqual(a['final_ips'],['1.1.1.1','3.3.3.3']);self.assertTrue(a['verified']);self.assertEqual(row['removed'],1);self.assertEqual(row['added'],1)
        self.assertEqual(DNSHistory(self.data/'dns-history.sqlite3').page(self.t['name'])['records'][0]['ip_details'],a)
        self.assertNotIn('ip_details',self.console.dns_status[self.t['name']]);self.assertNotIn('test_token',json.dumps(a))
    def test_full_records_both_removed_and_recreated(self):
        a=self.run_case([self.old[0],record('3.3.3.3',3)],mode='full')['ip_details']
        self.assertEqual(a['removed_ips'],['1.1.1.1','2.2.2.2']);self.assertEqual(a['added_ips'],['3.3.3.3','1.1.1.1'])
    def test_no_records_keeps_original(self):
        a=self.run_case(None,fresh={**self.fresh,'ips':[],'selection_details':[]})['ip_details']
        self.assertEqual(a['old_ips'],a['final_ips']);self.assertEqual(a['selected_ips'],[]);self.assertEqual(a['removed_ips'],[]);self.assertEqual(a['added_ips'],[]);self.assertEqual(a['write_state'],'not_needed')
    def test_batch_timeout_not_claimed_as_written(self):
        r=self.run_case(None,batch_error=requests.exceptions.ReadTimeout('secret'))
        a=r['ip_details'];self.assertEqual(r['result'],'error');self.assertEqual(a['stage'],'submit');self.assertEqual(a['write_state'],'unknown');self.assertEqual(a['planned_removed_ips'],['2.2.2.2']);self.assertIsNone(a['removed_ips']);self.assertIsNone(a['added_ips']);self.assertIsNone(a['final_ips']);self.assertIsNone(r['removed']);self.assertNotIn('secret',r['error'])
    def test_verification_read_failure_preserves_acknowledgement(self):
        r=self.run_case(requests.exceptions.ReadTimeout('private'))
        a=r['ip_details'];self.assertEqual(r['result'],'error');self.assertEqual(a['stage'],'verify');self.assertEqual(a['write_state'],'acknowledged');self.assertEqual(a['removed_ips'],['2.2.2.2']);self.assertIsNone(a['final_ips']);self.assertFalse(a['verified'])
    def test_verification_mismatch_shows_actual_not_desired(self):
        r=self.run_case(self.old);a=r['ip_details'];self.assertEqual(r['result'],'error');self.assertFalse(a['verified']);self.assertEqual(a['final_ips'],['1.1.1.1','2.2.2.2']);self.assertEqual(a['desired_ips'],['3.3.3.3','1.1.1.1'])
    def test_old_schema_migrates_and_retention_is_dns_only(self):
        path=self.data/'legacy.sqlite3';t={'name':'x','target':'example.com','sync_type':'dns'}
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL, ts REAL NOT NULL, finished TEXT NOT NULL, sync_type TEXT NOT NULL, target TEXT NOT NULL, trigger TEXT NOT NULL, result TEXT NOT NULL, selected_count INTEGER, old_count INTEGER, removed INTEGER, added INTEGER, total INTEGER, error TEXT)')
            db.execute("INSERT INTO runs(task,ts,finished,sync_type,target,trigger,result,total) VALUES ('x',1000000,'old','dns','example.com','auto','synced',2)")
        h=DNSHistory(path);normal=History(self.data/'normal.sqlite3')
        with patch('run_history.time.time',return_value=1000000):
            h.record(t,'unchanged',{'total':1},ip_details={'old_ips':['1.1.1.1']});normal.record(t,'synced',{})
        with patch('run_history.time.time',return_value=1000000+RETENTION):
            self.assertEqual(normal.page('x')['total'],0);p=h.page('x');self.assertEqual(p['total'],2);self.assertEqual(p['retention_days'],30);self.assertIsNone(p['records'][1]['ip_details'])
        with patch('run_history.time.time',return_value=1000000+DNS_RETENTION):self.assertEqual(h.page('x')['total'],0)
    def test_clear_is_task_specific(self):
        h=self.console.dns_history
        for n in ('a','b'):h.record({'name':n,'target':'example.com'},'synced',{},ip_details={'final_ips':['1.1.1.1']})
        self.assertEqual(h.clear('a'),1);self.assertEqual(h.page('a')['total'],0);self.assertEqual(h.page('b')['total'],1)
