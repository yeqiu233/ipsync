import io,tempfile,unittest
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch,MagicMock
import yaml
from openpyxl import Workbook,load_workbook
from openpyxl.worksheet.table import Table
import main as core
import quality_summary as qs
import webui

ROOT=Path(__file__).resolve().parents[1]
LAYOUT={'separator':' | ','count':4,'country':3,'latency':2,'speed':4}

def xlsx():
    wb=Workbook();ws=wb.active;ws.append(['日期','IP 地址','TCP延迟(ms)','平均速率(MB/s)','国家/地区']);
    ws.append([date.today(),'1.1.1.1',30,18.35,'韩国']);ws.append([date.today(),'2.2.2.2',42,12,'日本']);ws.append([date.today()-timedelta(days=8),'3.3.3.3',15,99,'韩国']);ws.append([None,None,None,None,None]);ws.append([date.today(),'4.4.4.4',21,22,'美国']);ws.auto_filter.ref='A1:E6';ws.add_table(Table(displayName='DataTable',ref='A1:E6'));wb.create_sheet('其他').append(['保留']);f=io.BytesIO();wb.save(f);wb.close();return f.getvalue()

class QualityManagement(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);cfg=yaml.safe_load((ROOT/'config.yaml').read_text());cfg['tasks']=[dict(cfg['tasks'][0],name='汇总',sync_type='local_table',target='a.xlsx')];p=self.root/'config.yaml';p.write_text(yaml.safe_dump(cfg,allow_unicode=True));self.data=self.root/'data';self.local=self.data/'local-tables';self.local.mkdir(parents=True);self.target=self.local/'a.xlsx';self.target.write_bytes(xlsx());self.c=webui.Console(p,self.data);self.id=self.c.quality_summary()['sources'][0]['id']
    def read(self): return self.c.quality_summary({'source':self.id,'days':1})
    def detail(self,country='韩国'):return self.c.quality_summary({'source':self.id,'action':'detail','country':country})
    def delete(self,d,country='韩国'):return self.c.quality_summary({'source':self.id,'action':'delete','country':country,'confirm':True,'version':d['version'],'updated':d['updated']})
    def test_snapshot_details_and_delete_all_dates(self):
        s=self.read()['snapshots'][self.id];self.assertEqual(s['total'],3);self.assertNotIn('detail_rows',s)
        d=self.detail();self.assertEqual(d['rows'],[{'ip':'1.1.1.1','latency':'30','speed':'18.35'}]);self.assertEqual(d['delete_count'],2)
        r=self.delete(d);self.assertEqual(r['removed'],2);self.assertEqual(r['snapshots'][self.id]['total'],2)
        wb=load_workbook(self.target);ws=wb.active;self.assertEqual(ws.max_row,3);self.assertEqual([c.value for c in ws['B']][1:],['2.2.2.2','4.4.4.4']);self.assertEqual(ws.auto_filter.ref,'A1:E3');self.assertEqual(ws.tables['DataTable'].ref,'A1:E3');self.assertEqual(wb['其他']['A1'].value,'保留');wb.close()
    def test_stale_file_rejected(self):
        self.read();d=self.detail();wb=load_workbook(self.target);wb.active['C2']=99;wb.save(self.target);wb.close();before=self.target.read_bytes()
        with self.assertRaisesRegex(core.SyncError,'文件已变化'):self.delete(d)
        self.assertEqual(self.target.read_bytes(),before)
    def test_manual_source_persist_and_remove(self):
        state=self.c.quality_summary({'action':'add_source','kind':'local_table','target':'a.xlsx','name':'手动','sheet':0});ident=state['last_source'];self.assertNotEqual(ident,self.id);self.assertEqual(self.c.quality_summary()['last_source'],ident)
        self.c.quality_summary({'source':ident,'days':3});self.c.quality_summary({'source':ident,'action':'remove_source','confirm':True});self.assertTrue(self.target.exists());self.assertEqual(len(self.c.quality_summary()['sources']),1)
    def test_manual_traversal_rejected(self):
        with self.assertRaises(core.SyncError):self.c.quality_summary({'action':'add_source','kind':'local_table','target':'../x.xlsx','sheet':0})
    def test_txt_parse_and_compact(self):
        raw='1.1.1.1 #30ms | 韩国 | 18.35MB/S\n\n2.2.2.2 12ms | 日本 | 30MB/S\n3.3.3.3 19ms | 韩国 | 22MB/S\n# comment\n4.4.4.4 韩国\n'.encode();s=qs.summarize_text(raw,LAYOUT);self.assertEqual(s['total'],3);self.assertEqual(s['unparsed'],2);self.assertEqual(s['all_counts']['韩国'],2);self.assertEqual(s['detail_rows']['韩国'][0]['latency'],'30ms');p,n=qs.remove_country(raw,{'kind':'github'},s,'韩国',LAYOUT);self.assertEqual(n,2);self.assertEqual(p.decode(),'2.2.2.2 12ms | 日本 | 30MB/S\n# comment\n4.4.4.4 韩国\n')
    def test_github_manual_full_cycle_and_sha(self):
        state=self.c.quality_summary({'action':'add_source','kind':'github','target':'ip.txt','name':'文本'});ident=state['last_source'];self.c.quality_summary({'action':'layout','source':ident,'layout':LAYOUT});raw='1.1.1.1 30ms | 韩国 | 18MB/S\n\n2.2.2.2 12ms | 日本 | 30MB/S\n'.encode();actual=[raw,'sha-before'];
        with patch('quality_summary.core.GitHub') as gh:
            gh.return_value.read.side_effect=lambda *a,**kw:tuple(actual)
            def put(url,**kw):
                import base64
                self.assertEqual(kw['json']['sha'],'sha-before');actual[:]=[base64.b64decode(kw['json']['content']),'sha-after'];return MagicMock(status_code=200)
            gh.return_value.put.side_effect=put
            s=self.c.quality_summary({'source':ident,'days':None});self.assertEqual(s['snapshots'][ident]['total'],2);d=self.c.quality_summary({'source':ident,'action':'detail','country':'韩国'});r=self.c.quality_summary({'source':ident,'action':'delete','country':'韩国','version':d['version'],'updated':d['updated'],'confirm':True});self.assertEqual(r['removed'],1);self.assertEqual(actual[0].decode(),'2.2.2.2 12ms | 日本 | 30MB/S\n')
    def test_missing_layout_or_old_cache_safe(self):
        with self.assertRaises(core.SyncError):self.detail()
        s=self.c.quality_summary({'action':'add_source','kind':'github','target':'ip.txt'});ident=s['last_source']
        with self.assertRaisesRegex(core.SyncError,'字段位置'):self.c.quality_summary({'source':ident,'days':None})
    def test_formula_protection(self):
        wb=load_workbook(self.target);wb['其他']['B1']='=1+1';wb.save(self.target);wb.close();self.read();d=self.detail();before=self.target.read_bytes()
        with self.assertRaisesRegex(core.SyncError,'公式'):self.delete(d)
        self.assertEqual(before,self.target.read_bytes())
