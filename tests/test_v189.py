import io
import unittest
from unittest.mock import patch
import openpyxl
import dns_sync as dns
import main as core
from test_v180_dns import task, config, TODAY, ZONE, record


def workbook(rows):
    w=openpyxl.Workbook(); s=w.active
    s.append(['日期','IP','国家','速度'])
    for row in rows: s.append(row)
    b=io.BytesIO();w.save(b);w.close();return b.getvalue()


def settings(**kwargs):
    t=task(country_column='C',speed_column='D',window_days=3,count=5,all_countries=True)
    t.update(kwargs);return t


class SpeedRanking(unittest.TestCase):
    def test_newest_day_then_speed_fill(self):
        rows=[('2026/11/24','1.1.1.1','美国',100),('2026/11/24','1.1.1.2','美国',200),('2026/11/25','2.2.2.2','美国',1),('2026/11/26','3.3.3.1','美国',3),('2026/11/26','3.3.3.2','美国',12),('2026/11/26','3.3.3.3','美国','9 MB/S'),('2026/11/23','4.4.4.4','美国',999)]
        r=dns.select_ips(workbook(rows),settings(),TODAY)
        self.assertEqual(r['ips'],['3.3.3.2','3.3.3.3','3.3.3.1','2.2.2.2','1.1.1.2'])
        self.assertEqual(r['from'],'2026-11-24');self.assertEqual(r['selection_details'][1]['speed'],'9')
    def test_today_only_top_five(self):
        rows=[('2026/11/26',f'1.1.1.{n}','美国',n) for n in range(1,11)]+[('2026/11/25','8.8.8.8','美国',999)]
        self.assertEqual(dns.select_ips(workbook(rows),settings(),TODAY)['ips'],[f'1.1.1.{n}' for n in range(10,5,-1)])
    def test_bad_speed_and_duplicate_and_stable_ties(self):
        rows=[('2026/11/26','1.1.1.1','美国',None),('2026/11/26','1.1.1.2','美国',0),('2026/11/26','1.1.1.3','美国','NaN'),('2026/11/26','1.1.1.4','美国',9),('2026/11/26','1.1.1.4','美国',20),('2026/11/26','1.1.1.5','美国',20),('2026/11/25','1.1.1.1','美国',100)]
        r=dns.select_ips(workbook(rows),settings(),TODAY)
        self.assertEqual(r['ips'],['1.1.1.4','1.1.1.5','1.1.1.2','1.1.1.1','1.1.1.3']);self.assertEqual(r['bad_speeds'],2);self.assertEqual(r['eligible'],5)
    def test_old_and_new_days(self):
        self.assertEqual(dns.window_days(task(days=2)),3)
        self.assertEqual(dns.window_days(task(days=0)),1)
        self.assertEqual(dns.window_days(settings(window_days=3)),3)
        self.assertEqual(dns.window_days(settings(window_days=1)),1)
        for n in (0,-1,True,None,1.5):
            with self.assertRaises(core.SyncError):dns.window_days(settings(window_days=n))
    def test_blank_speed_keeps_row_order(self):
        rows=[('2026/11/26','1.1.1.1','美国',1),('2026/11/26','1.1.1.2','美国',10)]
        self.assertEqual(dns.select_ips(workbook(rows),settings(speed_column=''),TODAY)['ips'],['1.1.1.1','1.1.1.2'])
    def test_speed_validation(self):
        dns.validate(config(settings()))
        for col in ('A','B','C','XFE',None):
            with self.assertRaises(core.SyncError):dns.validate(config(settings(speed_column=col)))
    def test_csv_and_whitelist(self):
        raw='日期,IP,国家,速度\n2026/11/26,1.1.1.1,日本,2.5\n2026/11/26,1.1.1.2,日本,18.36MB/S\n2026/11/26,1.1.1.3,美国,100\n'.encode()
        r=dns.select_ips(raw,settings(source='source.csv',all_countries=False,countries='日本'),TODAY)
        self.assertEqual(r['ips'],['1.1.1.2','1.1.1.1'])
    def test_same_selection_used_for_preview_and_upload(self):
        t=settings(count=1)
        with patch('dns_sync.read_source',return_value=workbook([(dns.date.today(),'1.1.1.1','美国',1),(dns.date.today(),'1.1.1.2','美国',99)])),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.side_effect=[[record('8.8.8.8')],[record('8.8.8.8')],[record('1.1.1.2')]]
            preview=dns.execute(t,config(t),'.',preview=True);cf.batch.assert_not_called()
            result=dns.execute(t,config(t),'.');self.assertEqual(preview['ips'],result['ips']);self.assertEqual(cf.batch.call_args.args[1]['posts'][0]['content'],'1.1.1.2')
