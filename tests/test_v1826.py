"""Country label cleanup and real TXT sample field mapping."""
import io
import unittest
from datetime import date
from openpyxl import Workbook,load_workbook
import quality_summary as qs

LAYOUT={'separator':' ','count':5,'country':2,'latency':3,'speed':5}
RAW=('104.18.36.53 #新加坡| 延迟77.93| 8 速度67MB/S\n'
     '1.1.1.1 #德国| 延迟195.24| 8 速度18.35MB/S\n'
     '2.2.2.2 #德国 延迟83.21| 8 速度50MB/S\n'
     '3.3.3.3 #日本｜ 延迟92ms| 8 速度30MB/S\n'
     '4.4.4.4 #德国| 延迟77.93| 速度67MB/S\n').encode()

class TextMapping(unittest.TestCase):
    def test_real_example_sample(self):
        s=qs.text_sample(RAW)
        self.assertEqual(s['fields'][0],['104.18.36.53','新加坡|','延迟77.93|','8','速度67MB/S'])
        self.assertEqual(s['values'][0][1]['country'],'新加坡')
        self.assertEqual(s['values'][0][2]['latency'],'77.93')
        self.assertEqual(s['values'][0][4]['speed'],'67MB/S')
        self.assertEqual(len(s['fields'][-1]),4)
    def test_normalized_country_counts_and_delete(self):
        s=qs.summarize_text(RAW,LAYOUT)
        self.assertEqual(s['total'],4);self.assertEqual(s['unparsed'],1)
        self.assertEqual(s['all_counts'],{'新加坡':1,'德国':2,'日本':1})
        self.assertEqual(s['detail_rows']['新加坡'],[{'ip':'104.18.36.53','latency':'77.93','speed':'67MB/S'}])
        out,n=qs.remove_country(RAW,{'kind':'github'},s,'德国',LAYOUT)
        self.assertEqual(n,2);self.assertEqual(out.decode(),RAW.decode().splitlines()[0]+'\n'+RAW.decode().splitlines()[3]+'\n'+RAW.decode().splitlines()[4]+'\n')
    def test_actual_order_can_change(self):
        layout={'separator':' ','count':5,'country':5,'latency':4,'speed':2}
        row=qs.parse_line('1.1.1.1 速度67MB/S 8 延迟77.93| #德国|',layout)
        self.assertEqual(row,('1.1.1.1','德国','延迟77.93|','速度67MB/S'))
    def test_separators_and_ipv6(self):
        for sep,line in [('|','2001:db8::1|德国|80ms|20MB/S'),(' | ','2001:db8::1 | 德国 | 80ms | 20MB/S'),(',', '2001:db8::1,德国,80ms,20MB/S'),('\t','2001:db8::1\t德国\t80ms\t20MB/S')]:
            with self.subTest(sep=sep):
                self.assertEqual(qs.split_text_fields(line,sep),['2001:db8::1','德国','80ms','20MB/S'])
        self.assertEqual(qs.split_text_fields('1.1.1.1 #32ms 韩国 18MB/S',' '),['1.1.1.1','32ms','韩国','18MB/S'])
    def test_country_cleanup_keeps_inner_words(self):
        for raw,expected in [('#德国|','德国'),('国家：中国香港｜','中国香港'),('United States;','United States'),('Bosnia and Herzegovina','Bosnia and Herzegovina'),('中国香港 / 澳门','中国香港 / 澳门')]:
            self.assertEqual(qs.clean_country(raw),expected)
    def test_xlsx_country_cleanup_and_deletion(self):
        wb=Workbook();ws=wb.active;ws.append(['日期','IP 地址','国家/地区','延迟','平均速度']);ws.append([date.today(),'1.1.1.1','德国|',1,20]);ws.append([date.today(),'2.2.2.2','德国',2,30]);ws.append([date.today(),'3.3.3.3','日本|',3,40]);buf=io.BytesIO();wb.save(buf);wb.close();raw=buf.getvalue()
        s=qs.summarize(raw,0,1,details=True);self.assertEqual(s['all_counts'],{'德国':2,'日本':1});out,n=qs.remove_country(raw,{'kind':'local_table','sheet':0},s,'德国');self.assertEqual(n,2);w=load_workbook(io.BytesIO(out));self.assertEqual(w.active['C2'].value,'日本|');self.assertEqual(w.active.max_row,2);w.close()
    def test_stale_country_cache_guard(self):
        old={'all_counts':{'德国|':1},'detail_rows':{'德国|':[]},'version':'v','updated':'t'}
        self.assertTrue(qs.stale_country_snapshot(old))
        with self.assertRaisesRegex(qs.core.SyncError,'重新读取'):qs.country_detail({'id':'a'},{'snapshots':{'a':old}},{'country':'德国|'})
    def test_sample_is_read_only_and_limited(self):
        raw=b'\n'+b'1.1.1.1 #DE| 2ms 3MB/S\n'*20
        self.assertEqual(len(qs.text_sample(raw)['lines']),12)
        with self.assertRaises(qs.core.SyncError):qs.text_sample(raw,'')
