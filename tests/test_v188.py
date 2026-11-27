import tempfile
import unittest
from unittest.mock import patch
import requests
import dns_sync as dns
import webui
from test_v180_dns import config, task, record, ROOT, ZONE

EMPTY={'ips':[],'eligible':0,'read_rows':100,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26'}

class V188(unittest.TestCase):
    def test_no_records_preview_and_full_protect_existing(self):
        for mode in ('full','conservative'):
            for preview in (True,False):
                with self.subTest(mode=mode,preview=preview),patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=EMPTY.copy()),patch('dns_sync.Cloudflare') as factory:
                    t=task(upload_mode=mode);cf=factory.return_value.__enter__.return_value
                    cf.records.return_value=[record('9.9.9.9',1),record('8.8.8.8',2),record('1.1.1.1',3)]
                    result=dns.execute(t,config(t),'.',preview=preview,force=True)
                    self.assertEqual(result['state'],'no_records')
                    self.assertEqual([result[k] for k in ('selected_count','old_count','removed','added','total')],[0,3,0,0,3])
                    cf.check_zone.assert_called_once();cf.records.assert_called_once_with(ZONE,t['record_name'],'A');cf.batch.assert_not_called()

    def test_truly_empty_target_is_zero(self):
        with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=EMPTY.copy()),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value;cf.records.return_value=[]
            result=dns.execute(task(),config(),'.')
            self.assertEqual((result['old_count'],result['total']),(0,0));cf.batch.assert_not_called()

    def test_empty_read_failure_remains_error_no_fake_counts(self):
        with tempfile.TemporaryDirectory() as d,patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=EMPTY.copy()),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value;cf.records.side_effect=requests.exceptions.ReadTimeout('private URL')
            console=webui.Console(ROOT/'config.yaml',d);t=task();console.execute_dns(t,config(t))
            self.assertEqual(console.dns_status[t['name']]['state'],'error')
            row=console.dns_history.page(t['name'])['records'][0]
            self.assertIsNone(row['old_count']);self.assertIsNone(row['total']);self.assertIn('ReadTimeout',row['error']);cf.batch.assert_not_called()

    def test_no_records_refreshes_previous_counts_and_clears_signature(self):
        with tempfile.TemporaryDirectory() as d,patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=EMPTY.copy()),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value;cf.records.return_value=[record('9.9.9.9')]
            console=webui.Console(ROOT/'config.yaml',d);t=task(upload_mode='full');name=t['name']
            console.dns_status[name]={'state':'synced','old_count':5,'total':5,'added':4,'removed':4,'signature':'previous'}
            console.execute_dns(t,config(t));status=console.dns_status[name]
            self.assertEqual([status[k] for k in ('selected_count','old_count','removed','added','total')],[0,1,0,0,1]);self.assertNotIn('signature',status);self.assertNotIn('detail',status)
            restored=webui.Console(ROOT/'config.yaml',d).dns_status[name];self.assertEqual(restored['total'],1)
            cf.batch.assert_not_called()

    def test_full_unchanged_reads_actual_count_without_rebuilding(self):
        t=task(upload_mode='full');c=config(t);selected={**EMPTY,'ips':['9.9.9.9'],'eligible':1}
        with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',return_value=selected),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.side_effect=[[record('8.8.8.8')],[record('9.9.9.9',1),record('8.8.8.8',2)],[record('9.9.9.9',1),record('8.8.8.8',2)]]
            first=dns.execute(t,c,'.');cf.batch.reset_mock()
            result=dns.execute(t,c,'.',previous=first)
            self.assertEqual(result['state'],'unchanged');self.assertEqual((result['old_count'],result['total'],result['added'],result['removed']),(2,2,0,0));cf.batch.assert_not_called()
