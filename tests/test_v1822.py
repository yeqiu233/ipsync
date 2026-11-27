import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import requests
import dns_sync as dns
import main as core
import webui
from test_v180_dns import task, config, record, ROOT, TODAY
from test_v189 import workbook, settings


class DNSContinuityTests(unittest.TestCase):
    def data(self, *rows):
        return workbook([(TODAY,ip,country,speed) for ip,country,speed in rows])

    def test_blacklist_all_countries_still_excludes(self):
        raw=self.data(('1.1.1.1','美国',100),('2.2.2.2','日本',20),('3.3.3.3','韩国',30))
        for all_countries in (True,False):
            t=settings(filter_mode='blacklist',all_countries=all_countries,countries='美国,日本')
            self.assertEqual(dns.select_ips(raw,t,TODAY)['ips'],['3.3.3.3'])
        self.assertEqual(len(dns.select_ips(raw,settings(filter_mode='blacklist',countries=''),TODAY)['ips']),3)
        self.assertEqual(len(dns.select_ips(raw,settings(filter_mode='whitelist',countries='美国'),TODAY)['ips']),3)

    def test_deleted_local_file_and_recreated_one_ip_both_modes(self):
        old=[record(f'1.1.1.{n}',n) for n in range(1,6)]
        fresh='2.2.2.2'
        for mode in ('conservative','full'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as d,patch('dns_sync.Cloudflare') as factory:
                t=settings(upload_mode=mode);c=config(t);cf=factory.return_value.__enter__.return_value
                cf.records.return_value=old
                r=dns.execute(t,c,d,force=True)
                self.assertEqual((r['state'],r['selected_count'],r['old_count'],r['total']),('no_records',0,5,5));cf.batch.assert_not_called()
                path=Path(d)/'local-tables'/t['source'];path.parent.mkdir();path.write_bytes(workbook([(dns.date.today(),fresh,'日本',10)]))
                preview=dns.execute(t,c,d,preview=True)
                self.assertEqual((preview['selected_count'],preview['fallback_count'],preview['total']),(1,4,5));cf.batch.assert_not_called()
                cf.records.side_effect=[old,old[:4]+[record(fresh,6)]]
                result=dns.execute(t,c,d,force=True)
                self.assertEqual((result['selected_count'],result['fallback_count'],result['total']),(1,4,5))
                self.assertEqual((result['removed'],result['added']),(1,1) if mode=='conservative' else (5,5))

    def test_real_selection_and_fallback_exclude_known_country_and_placeholder(self):
        t=settings(filter_mode='blacklist',countries='美国',count=5)
        raw=self.data(('2.2.2.2','日本',10),('1.1.1.1','美国',90),('0.0.0.0','日本',100))
        selected=dns.select_ips(raw,t,TODAY)
        self.assertEqual(selected['ips'],['2.2.2.2'])
        old=[record('1.1.1.1',1),record('1.1.1.2',2),record('0.0.0.0',3),record('1.1.1.2',4)]
        self.assertEqual(dns.fill_existing(t,old,selected['ips'],selected['_excluded_ips']),['2.2.2.2','1.1.1.2'])

    def test_fresh_enough_and_not_inventing_old(self):
        t=settings(count=2)
        self.assertEqual(dns.fill_existing(t,[record('1.1.1.1')],['2.2.2.2','3.3.3.3']),['2.2.2.2','3.3.3.3'])
        self.assertEqual(dns.fill_existing(t,[],['2.2.2.2']),['2.2.2.2'])

    def test_missing_webdav_only_404_is_no_records(self):
        t=settings(source_kind='webdav'); c=config(t)
        with patch('dns_sync.core.WebDAV') as dav,patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value;cf.records.return_value=[record('1.1.1.1')]
            dav.return_value.download.side_effect=core.SyncError('WebDAV GET 返回 HTTP 404')
            self.assertEqual(dns.execute(t,c,'.')['state'],'no_records');cf.batch.assert_not_called()
            dav.return_value.download.side_effect=requests.exceptions.ReadTimeout('private')
            with self.assertRaises(requests.exceptions.ReadTimeout):dns.execute(t,c,'.')
            cf.batch.assert_not_called()

    def test_history_reports_fallback_without_ip_leak(self):
        t=settings();c=config(t);result={'state':'synced','selected_count':1,'old_count':5,'removed':1,'added':1,'total':5,'fallback_count':4,'ips':['2.2.2.2'],'fallback_ips':['1.1.1.1'],'final_ips':['2.2.2.2','1.1.1.1']}
        with tempfile.TemporaryDirectory() as d,patch('dns_sync.execute',return_value=result):
            console=webui.Console(ROOT/'config.yaml',d);console.execute_dns(t,c)
            status=console.dns_status[t['name']];self.assertEqual(status['fallback_count'],4);self.assertNotIn('fallback_ips',status);self.assertNotIn('final_ips',status)
            self.assertIn('旧 DNS 补足 4 个',console.dns_history.page(t['name'])['records'][0]['error'])

    def test_full_same_signature_does_not_leave_known_excluded_ip(self):
        t=settings(filter_mode='blacklist',countries='美国',upload_mode='full',count=2)
        selected=dns.select_ips(self.data(('2.2.2.2','日本',10),('1.1.1.1','美国',90)),t,TODAY)
        old=[record('1.1.1.1',1),record('2.2.2.2',2)]
        with patch('dns_sync.read_source',return_value=b''),patch('dns_sync.select_ips',side_effect=lambda *a:dict(selected)),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.side_effect=[old,[record('2.2.2.2',2)],old,[record('2.2.2.2',2)]]
            first=dns.execute(t,config(t),'.');cf.batch.reset_mock();result=dns.execute(t,config(t),'.',previous=first)
            self.assertEqual(result['total'],1);cf.batch.assert_called_once()

