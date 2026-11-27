import io
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import yaml
from openpyxl import Workbook
import main as core
import quality_summary as qs
import webui

ROOT = Path(__file__).resolve().parents[1]

def workbook(rows, headers=None):
    wb = Workbook(); ws = wb.active; ws.title = 'IP汇总'
    ws.append(headers or ['日期', 'IP 地址', '国家/地区'])
    for row in rows: ws.append(row)
    f = io.BytesIO(); wb.save(f); wb.close(); return f.getvalue()

class QualityTests(unittest.TestCase):
    def test_periods_and_country_dedup(self):
        day = date(2026,11,26)
        raw = workbook([(day,'1.1.1.1','日本'),('2026/11/26','1.1.1.1','韩国'),('2026/11/25','2.2.2.2','日本'),('2026/11/24','3.3.3.3','日本'),('2026/11/23','4.4.4.4','美国'),('2026/11/20','5.5.5.5','新加坡'),('2026/11/12','6.6.6.6','美国'),('2026/10/28','7.7.7.7','德国'),('2026/10/27','8.8.8.8','德国'),('2026/11/27','9.9.9.9','美国')])
        for days,count in [(1,1),(3,3),(7,5),(15,6),(30,7)]:
            r=qs.summarize(raw,0,days,day);self.assertEqual(r['total'],count)
        self.assertEqual(qs.summarize(raw,0,3,day)['countries'],[{'name':'日本','count':2},{'name':'韩国','count':1}])
    def test_invalid_unknown_and_ipv6(self):
        day=date.today();raw=workbook([(day,'2001:db8::1','日本'),(day,'2001:0db8:0:0::1','韩国'),(day,'1.2.3.4',''),(day,'invalid','美国'),('bad','9.9.9.9','美国'),(day,'0.0.0.0','美国')])
        r=qs.summarize(raw,0,1,day);self.assertEqual((r['total'],r['country_count'],r['unknown'],r['bad_dates'],r['bad_ips']),(2,1,1,1,2))
    def test_header_detection_and_validation(self):
        raw=workbook([(date.today(),'1.1.1.1','JP','日本')],['日期','IP 地址','地区码','国家 / 地区'])
        r=qs.summarize(raw,0,1);self.assertEqual(r['country_column'],'D')
        with self.assertRaisesRegex(core.SyncError,'国家/地区'):qs.summarize(workbook([],['日期','IP 地址','地区码']),0,1)
        with self.assertRaises(core.SyncError):qs.summarize(raw,0,2)
    def test_latest_date_wins_even_if_old_row_last(self):
        today=date.today();r=qs.summarize(workbook([(today,'1.1.1.1','韩国'),(today-timedelta(days=1),'1.1.1.1','日本')]),0,3)
        self.assertEqual(r['countries'],[{'name':'韩国','count':1}])
    def test_cache_restart_no_read_and_failure_preserves(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cfg=yaml.safe_load((ROOT/'config.yaml').read_text());cfg['tasks']=[dict(cfg['tasks'][0],name='电信汇总',sync_type='local_table',target='优质IP保留电信.xlsx')];path=root/'config.yaml';path.write_text(yaml.safe_dump(cfg,allow_unicode=True));data=root/'data';data.mkdir();local=data/'local-tables';local.mkdir();target=local/'优质IP保留电信.xlsx';target.write_bytes(workbook([(date.today(),'1.1.1.1','韩国')]))
            c=webui.Console(path,data);initial=c.quality_summary();self.assertEqual(initial['snapshots'],{});ident=initial['sources'][0]['id'];before=target.read_bytes();r=c.quality_summary({'source':ident,'days':1});self.assertEqual(r['snapshots'][ident]['total'],1);self.assertEqual(target.read_bytes(),before)
            target.write_bytes(workbook([(date.today(),'2.2.2.2','日本'),(date.today(),'3.3.3.3','美国')]))
            c=webui.Console(path,data)
            with patch('quality_summary.read_target',side_effect=AssertionError('must not reread')):self.assertEqual(c.quality_summary(),r)
            target.unlink()
            with self.assertRaises(core.SyncError):c.quality_summary({'source':ident,'days':3})
            self.assertEqual(c.quality_summary(),r)
            target.write_bytes(workbook([(date.today(),'2.2.2.2','日本'),(date.today(),'3.3.3.3','美国')]))
            self.assertEqual(c.quality_summary({'source':ident,'days':7})['snapshots'][ident]['total'],2)
    def test_webdav_read_only_and_profile(self):
        cfg=core.load_config(ROOT/'config.yaml');cfg['tasks']=[dict(cfg['tasks'][0],sync_type='webdav_table',target='/汇总.xlsx')];entry=qs.sources(cfg)[0]
        with patch('quality_summary.core.WebDAV') as dav,patch('quality_summary.tables.target_read',return_value=(b'xlsx','etag')) as read:
            self.assertEqual(qs.read_target(entry,cfg,'.'),b'xlsx');self.assertFalse(read.call_args.args[1]['create_if_missing']);dav.return_value.session.close.assert_called_once()
