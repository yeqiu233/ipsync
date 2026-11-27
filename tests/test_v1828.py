import io, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import yaml
from openpyxl import Workbook, load_workbook
import quality_summary as qs
import webui

ROOT=Path(__file__).resolve().parents[1]
LAYOUT={'sheet':'新模板','header_row':2,'start_row':4,'date':'D','ip':'C','country':'A','latency':'E','speed':'B','headers':{'date':'采集时间','ip':'地址','country':'归属地','latency':'时延值','speed':'下载值'}}
def workbook(changed=False):
    wb=Workbook();wb.active.title='旧表';wb.active.append(['保留']);ws=wb.create_sheet('新模板')
    ws.append(['标题']);ws.append(['归属地','下载值','地址' if not changed else '变动','采集时间','时延值']);ws.append(['说明，不删除'])
    ws.append(['德国|','速度18.35MB/S','1.1.1.1',date.today(),'延迟77.93|']);ws.append(['日本',12,'2.2.2.2',date.today(),32]);ws.append(['德国',25,'3.3.3.3',date.today()-timedelta(days=8),24]);ws.append([None]*5);ws.append(['韩国',15,'4.4.4.4',date.today(),21]);ws.auto_filter.ref='A2:E8'
    out=io.BytesIO();wb.save(out);wb.close();return out.getvalue()

class TableMapping(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root=Path(tmp.name);cfg=yaml.safe_load((ROOT/'config.yaml').read_text());cfg['tasks']=[dict(cfg['tasks'][0],name='汇总',sync_type='local_table',target='a.xlsx')];p=root/'config.yaml';p.write_text(yaml.safe_dump(cfg));self.data=root/'data';self.target=self.data/'local-tables/a.xlsx';self.target.parent.mkdir(parents=True);self.target.write_bytes(workbook());self.console=webui.Console(p,self.data);self.id=self.console.quality_summary()['sources'][0]['id']
    def action(self,action,**kw):return self.console.quality_summary(dict(source=self.id,action=action,**kw))
    def test_sample_real_headers_sheet_and_clean(self):
        raw=workbook();r=qs.table_sample(raw,'新模板',2,4);self.assertEqual(r['sheets'],['旧表','新模板']);self.assertEqual(r['columns'][2],{'column':'C','header':'地址'});self.assertEqual(r['rows'][0]['row'],4);self.assertEqual(r['rows'][0]['clean'][0]['country'],'德国');self.assertEqual(r['rows'][0]['clean'][4]['latency'],'77.93');self.assertEqual(r['rows'][0]['clean'][3]['date'],date.today().isoformat());self.assertTrue(qs.table_sample(raw,'missing')['missing_sheet'])
    def test_custom_map_statistics_and_persistence(self):
        before=self.target.read_bytes();self.action('table_layout',layout=LAYOUT);s=self.action('refresh',days=1)['snapshots'][self.id];self.assertEqual(s['total'],3);self.assertEqual(s['sheet_name'],'新模板');self.assertEqual(self.action('detail',country='德国')['rows'],[{'ip':'1.1.1.1','latency':'77.93','speed':'18.35MB/S'}]);self.assertEqual(self.target.read_bytes(),before);self.assertEqual(self.console.quality_summary()['sources'][0]['table_layout'],LAYOUT)
    def test_delete_uses_mapped_sheet_ip_country_and_rows(self):
        self.action('table_layout',layout=LAYOUT);self.action('refresh',days=1);d=self.action('detail',country='德国');self.assertEqual(d['delete_count'],2);r=self.action('delete',country='德国',version=d['version'],updated=d['updated'],confirm=True);self.assertEqual(r['removed'],2);wb=load_workbook(self.target);ws=wb['新模板'];self.assertEqual(wb['旧表']['A1'].value,'保留');self.assertEqual(ws['A3'].value,'说明，不删除');self.assertEqual([ws['C4'].value,ws['C5'].value],['2.2.2.2','4.4.4.4']);self.assertEqual(ws.max_row,5);self.assertEqual(ws.auto_filter.ref,'A2:E5');wb.close()
    def test_changed_template_stale_protection(self):
        self.action('table_layout',layout=LAYOUT);before=self.action('refresh',days=1);d=self.action('detail',country='德国');self.target.write_bytes(workbook(True));with_changed=self.target.read_bytes()
        with self.assertRaisesRegex(qs.core.SyncError,'模板已变化'):self.action('refresh',days=1)
        self.assertEqual(self.console.quality_summary(),before)
        with self.assertRaisesRegex(qs.core.SyncError,'文件已变化'):self.action('delete',country='德国',version=d['version'],updated=d['updated'],confirm=True)
        self.assertEqual(self.target.read_bytes(),with_changed)
    def test_layout_change_invalidates_cache_optional_fields_and_reset(self):
        self.action('table_layout',layout=LAYOUT);self.action('refresh',days=1);layout=dict(LAYOUT,speed=None,latency=None);self.assertEqual(self.action('table_layout',layout=layout)['snapshots'],{});self.action('refresh',days=1);self.assertEqual(self.action('detail',country='德国')['rows'][0]['speed'],'');self.assertEqual(self.action('table_layout',layout=None)['snapshots'],{});self.assertIsNone(self.console.quality_summary()['sources'][0]['table_layout'])
    def test_bad_map_rejected(self):
        for layout in [dict(LAYOUT,ip='A'),dict(LAYOUT,start_row=2),dict(LAYOUT,headers=dict(LAYOUT['headers'],ip='wrong'))]:
            with self.assertRaises(qs.core.SyncError):self.action('table_layout',layout=layout)
        self.assertIsNone(self.console.quality_summary()['sources'][0]['table_layout'])
