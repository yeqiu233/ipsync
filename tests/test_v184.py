import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import dns_sync as dns
import main as core
import webui
from test_v180_dns import config, task, record, ROOT

class V184(unittest.TestCase):
    def test_selected_count_and_write_metrics(self):
        t=task(count=2); c=config(t)
        selected={'ips':['9.9.9.9','8.8.8.8'],'eligible':6,'read_rows':8,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26'}
        with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=selected),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.side_effect=[[record('9.9.9.9',1),record('1.1.1.1',2)],[record('9.9.9.9',1),record('8.8.8.8',3)]]
            result=dns.execute(t,c,'.')
            self.assertEqual([result[k] for k in ('selected_count','old_count','added','total')],[2,2,1,2])
    def test_full_unchanged_refreshes_counts_and_ignores_ui_fold(self):
        t=task(upload_mode='full',count=1);c=config(t)
        selected={'ips':['9.9.9.9'],'eligible':4,'read_rows':5,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26'}
        with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=selected),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.side_effect=[[record('8.8.8.8')],[record('9.9.9.9')]]
            first=dns.execute(t,c,'.');t['ui_countries_collapsed']=True
            factory.reset_mock();cf.records.side_effect=None;cf.records.return_value=[record('9.9.9.9')]
            second=dns.execute(t,c,'.',previous=first)
            self.assertEqual(second['state'],'unchanged');self.assertEqual(second['selected_count'],1);self.assertEqual((second['old_count'],second['total'],second['added'],second['removed']),(1,1,0,0));cf.records.assert_called_once();cf.batch.assert_not_called()
    def test_status_persistence_and_no_ip_values(self):
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d)
            with patch('dns_sync.execute',return_value={'state':'synced','ips':['9.9.9.9'],'selected_count':1,'old_count':2,'added':1,'total':1}):
                console.execute_dns(task(),config())
            restored=webui.Console(ROOT/'config.yaml',d)
            status=restored.dns_status[task()['name']]
            self.assertEqual([status[k] for k in ('selected_count','old_count','added','total')],[1,2,1,1]);self.assertNotIn('ips',status)
    def test_country_fold_validation(self):
        t=task(ui_countries_collapsed=True);c=config(t);dns.validate(c)
        t['ui_countries_collapsed']='bad'
        with self.assertRaises(core.SyncError):dns.validate(c)
