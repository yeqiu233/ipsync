"""Display normalization must not change synchronization or deletion semantics."""
import io
import unittest
from datetime import date
from openpyxl import Workbook
import quality_summary as qs


class MetricDisplayTests(unittest.TestCase):
    def test_latency_cleanup(self):
        for raw, expected in [('195.24|','195.24'), ('延迟195.24|','195.24'), ('#延迟：195.24 ms｜','195.24ms'), ('195.24-','195.24'), ('[195.24ms]','195.24ms'), ('0','0'), ('０．５；','0.5'), ('0.05s','0.05s')]:
            with self.subTest(raw=raw): self.assertEqual(qs.clean_measurement(raw,'latency'),expected)

    def test_speed_cleanup_preserves_unit(self):
        for raw,expected in [('平均速率:18.35MB/S|','18.35MB/S'),('18.35 MB/s ;','18.35MB/s'),('20Mbps#','20Mbps'),('速度=1.5 MiB/s','1.5MiB/s'),('0|','0')]:
            with self.subTest(raw=raw): self.assertEqual(qs.clean_measurement(raw,'speed'),expected)

    def test_invalid_or_ambiguous_is_blank(self):
        for raw in [None,'','NaN','Infinity','-12','12|34','1.2.3','未知','foo123bar','12 apples','1,234.5']:
            for kind in ('latency','speed'):
                with self.subTest(raw=raw,kind=kind): self.assertEqual(qs.clean_measurement(raw,kind),'')

    def test_text_details_and_delete_unchanged(self):
        raw='1.1.1.1 #延迟195.24| 韩国 速度18.35MB/S|\n\n2.2.2.2 99ms| 日本 12MB/S|\n3.3.3.3 12|34 韩国 1MB/S\n'.encode()
        layout={'separator':' ','count':4,'latency':2,'country':3,'speed':4}
        result=qs.summarize_text(raw,layout)
        self.assertEqual(result['total'],3)
        self.assertEqual(result['detail_rows']['韩国'],[{'ip':'1.1.1.1','latency':'195.24','speed':'18.35MB/S'},{'ip':'3.3.3.3','latency':'','speed':'1MB/S'}])
        out,n=qs.remove_country(raw,{'kind':'github'},result,'韩国',layout)
        self.assertEqual(n,2)
        self.assertEqual(out,'2.2.2.2 99ms| 日本 12MB/S|\n'.encode())

    def test_xlsx_details_clean_only(self):
        wb=Workbook();ws=wb.active;ws.append(['日期','IP 地址','国家/地区','TCP延迟(ms)','平均速率(MB/s)']);ws.append([date.today(),'1.1.1.1','韩国','195.24|','18.35MB/S#']);b=io.BytesIO();wb.save(b);wb.close();raw=b.getvalue()
        s=qs.summarize(raw,0,1,details=True)
        self.assertEqual(s['total'],1)
        self.assertEqual(s['detail_rows']['韩国'],[{'ip':'1.1.1.1','latency':'195.24','speed':'18.35MB/S'}])
        self.assertEqual(s['version'],qs.core.digest(raw))

    def test_existing_snapshot_without_refresh(self):
        old={'ip':'1.1.1.1','latency':'195.24|','speed':'18.35MB/S|'}
        cache={'snapshots':{'id':{'detail_rows':{'韩国':[old]},'all_counts':{'韩国':1},'version':'hash','updated':'time'}}}
        d=qs.country_detail({'id':'id'},cache,{'country':'韩国'})
        self.assertEqual(d['rows'],[{'ip':'1.1.1.1','latency':'195.24','speed':'18.35MB/S'}]);self.assertEqual(d['delete_count'],1);self.assertEqual(d['version'],'hash');self.assertEqual(old['latency'],'195.24|')
        self.assertEqual(qs.clean_detail_row(d['rows'][0]),d['rows'][0])
