import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch
import requests
import yaml
import dns_sync as dns
import webui
from run_history import DNSHistory, DNS_RETENTION
from test_v180_dns import config, task, record, ROOT, wb

class V186(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name);self.console=webui.Console(ROOT/'config.yaml',self.data)
        self.task=task();self.cfg=config(self.task)
        self.console.managed.write_text(yaml.safe_dump(self.cfg))

    def test_no_records_is_not_error_or_write(self):
        t=task(countries='NO COUNTRY')
        with patch('dns_sync.read_source',return_value=wb()),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.return_value=[record('9.9.9.9',1),record('8.8.8.8',2)]
            self.console.execute_dns(t,self.cfg,force=True,manual=True)
            cf.records.assert_called_once();cf.batch.assert_not_called()
        status=self.console.dns_status[t['name']]
        self.assertEqual(status['state'],'no_records');self.assertIsNone(status['error'])
        self.assertEqual([status[k] for k in ('selected_count','removed','added')],[0,0,0]);self.assertEqual((status['old_count'],status['total']),(2,2))
        row=self.console.history_page({'name':t['name'],'kind':'dns'})['records'][0]
        self.assertEqual(row['result'],'no_records');self.assertEqual(row['trigger'],'manual');self.assertIn('没有符合条件',row['error']);self.assertIn('日期范围',row['error']);self.assertEqual((row['old_count'],row['total']),(2,2))
        self.assertEqual(webui.Console(ROOT/'config.yaml',self.data).dns_status[t['name']]['state'],'no_records')

    def test_actual_deletes_for_conservative_and_full(self):
        selected={'ips':['9.9.9.9','8.8.8.8'],'eligible':2,'read_rows':3,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26'}
        for mode,removed,added in [('conservative',1,1),('full',2,2)]:
            t=task(upload_mode=mode,count=2)
            with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=selected.copy()),patch('dns_sync.Cloudflare') as factory:
                cf=factory.return_value.__enter__.return_value
                cf.records.side_effect=[[record('9.9.9.9',1),record('1.1.1.1',2)],[record('9.9.9.9',3),record('8.8.8.8',4)]]
                self.console.execute_dns(t,self.cfg,force=True,manual=True)
                self.assertEqual(len(cf.batch.call_args.args[1]['deletes']),removed)
            status=self.console.dns_status[t['name']]
            self.assertEqual([status[k] for k in ('selected_count','old_count','removed','added','total')],[2,2,removed,added,2])
            row=self.console.dns_history.page(t['name'])['records'][0];self.assertEqual((row['removed'],row['added']),(removed,added))

    def test_timeout_history_and_statistics_not_fabricated(self):
        with patch('dns_sync.execute',side_effect=requests.exceptions.ReadTimeout('private URL')):
            self.console.execute_dns(self.task,self.cfg)
        row=self.console.dns_history.page(self.task['name'])['records'][0]
        self.assertEqual(row['result'],'error');self.assertIn('ReadTimeout',row['error']);self.assertNotIn('private URL',row['error']);self.assertIsNone(row['removed'])

    def test_namespace_isolation_and_clear(self):
        name=self.task['name'];self.cfg['tasks'][0]['name']=name;self.console.managed.write_text(yaml.safe_dump(self.cfg))
        self.console.history.record({'name':name,'target':'ip.txt'},'synced',{'total_ips':3})
        self.console.dns_history.record({'name':name,'target':'ip.example.com','sync_type':'dns'},'synced',{'total':2})
        self.assertEqual(self.console.history_page({'name':name})['records'][0]['total_ips'],3)
        self.assertEqual(self.console.history_page({'name':name,'kind':'dns'})['records'][0]['total'],2)
        self.assertEqual(self.console.clear_history({'name':name,'kind':'dns','confirm':True})['removed'],1)
        self.assertEqual(self.console.history.page(name)['total'],1)
        self.assertEqual(self.console.dns_history.page(name)['total'],0)
        with self.assertRaises(Exception):self.console.clear_history({'name':name,'kind':'dns'})

    def test_retention_and_unchanged(self):
        h=DNSHistory(self.data/'retention.sqlite3');t={'name':'dns','target':'ip.example.com','sync_type':'dns'}
        with patch('run_history.time.time',return_value=1000000):
            h.record(t,'unchanged',{},False);h.record(t,'unchanged',{},True)
            for _ in range(51):h.record(t,'no_records',{'selected_count':0})
            self.assertEqual(h.page('dns')['total'],53);self.assertEqual(len(h.page('dns',2)['records']),3)
        with patch('run_history.time.time',return_value=1000000+DNS_RETENTION):
            h.prune();self.assertEqual(h.page('dns')['total'],0)

    def test_old_empty_state_compatibility(self):
        self.console.dns_state_path.write_text(json.dumps({self.task['name']:{'state':'error','error':dns.NO_RECORDS_MESSAGE}}))
        status=webui.Console(ROOT/'config.yaml',self.data).dns_status[self.task['name']]
        self.assertEqual(status['state'],'no_records');self.assertEqual(status['removed'],0)
