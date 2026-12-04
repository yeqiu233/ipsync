import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

import yaml
from openpyxl import Workbook

import main as core
import table_sync
import dns_sync
import quality_summary

ROOT = Path(__file__).resolve().parents[1]


def xlsx(header, rows=()):
    wb=Workbook();ws=wb.active;ws.append(header)
    for row in rows:ws.append(row)
    out=io.BytesIO();wb.save(out);wb.close();return out.getvalue()


class HeaderMatchingTests(unittest.TestCase):
    def setUp(self):
        self.task=core.load_config(ROOT/'config.yaml')['tasks'][0]

    def test_text_sync_matches_reordered_headers_and_units(self):
        task=dict(self.task,source='source.csv',ip_column='表头:IP 地址',
                  output_fields=[
                    {'column':'表头:TCP延迟(ms)','prefix':'延迟','suffix':'ms'},
                    {'column':'表头:国家/地区|Country','prefix':'#'},
                  ])
        raw='国家/地区,TCP 延迟（ms）,IP 地址\n德国,35,1.1.1.1\n'.encode()
        self.assertEqual(core.extract(raw,task),['1.1.1.1 延迟35ms #德国'])

    def test_missing_duplicate_and_ambiguous_aliases_stop(self):
        task=dict(self.task,source='source.csv',ip_column='表头:IP 地址',
                  output_fields=[{'column':'表头:国家/地区'}])
        with self.assertRaisesRegex(core.SyncError,'列名缺失'):
            core.extract('国家/地区,其他列\n德国,x\n'.encode(),task)
        with self.assertRaisesRegex(core.SyncError,'列名重复'):
            core.extract('IP 地址,国家/地区,国家/地区\n1.1.1.1,德国,DE\n'.encode(),task)
        task['ip_column']='表头:IP 地址|IP'
        with self.assertRaisesRegex(core.SyncError,'列名重复'):
            core.extract('IP 地址,IP,国家/地区\n1.1.1.1,1.1.1.1,德国\n'.encode(),task)

    def test_header_matching_requires_a_real_header_row(self):
        import copy
        cfg=copy.deepcopy(core.load_config(ROOT/'config.yaml'))
        cfg['tasks'][0]['ip_column']='表头:IP 地址'
        cfg['tasks'][0]['start_row']=1
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'config.yaml';path.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
            with self.assertRaisesRegex(core.SyncError,'标题行'):
                core.load_config(path)

    def test_invalid_alias_syntax_is_rejected(self):
        for value in ('表头:','表头:IP| IP','表头:IP||地址'):
            with self.subTest(value=value),self.assertRaises(core.SyncError):
                core.validate_column_selector(value,'IP 列')

    def test_table_custom_output_labels_follow_ip_and_field_mapping(self):
        task=dict(self.task,sync_type='local_table',source='source.csv',start_row=2,
                  table_mode='custom',ip_column='表头:IP 地址',
                  output_fields=[
                    {'column':'表头:国家/地区'},
                    {'column':'表头:TCP延迟(ms)'},
                  ])
        raw='TCP 延迟（ms）,国家/地区,IP 地址\n35,德国,1.1.1.1\n'.encode()
        labels,rows=table_sync.extract_batch(raw,task)
        self.assertEqual(labels,['日期','IP 地址','国家/地区','TCP延迟(ms)'])
        self.assertEqual(rows,[['1.1.1.1','德国',35]])

    def test_dns_selection_matches_header_aliases_after_reordering(self):
        task=dict(name='DNS',days=0,count=5,source='source.csv',sheet=0,start_row=2,
                  csv_encoding='utf-8-sig',csv_delimiter=',',
                  ip_column='表头:IP 地址',country_column='表头:国家/地区|Country',
                  date_column='表头:日期',speed_column='表头:平均速率(MB/s)',
                  filter_mode='whitelist',countries='德国',all_countries=False,
                  record_type='A')
        raw='平均速率（MB/s）,国家/地区,IP 地址,日期\n12.5,德国,1.1.1.1,2026/12/04\n'.encode()
        result=dns_sync.select_ips(raw,task,date(2026,12,4))
        self.assertEqual(result['ips'],['1.1.1.1'])
        self.assertEqual(result['speed_column'],'A')

    def test_dns_missing_or_duplicate_headers_stop(self):
        task=dict(name='DNS',days=0,count=5,source='source.csv',sheet=0,start_row=2,
                  csv_encoding='utf-8-sig',csv_delimiter=',',
                  ip_column='表头:IP 地址',country_column='表头:国家/地区',
                  date_column='表头:日期',speed_column='',
                  filter_mode='whitelist',countries='德国',all_countries=False,
                  record_type='A')
        with self.assertRaisesRegex(core.SyncError,'列名缺失'):
            dns_sync.select_ips('IP 地址,日期\n1.1.1.1,2026/12/04\n'.encode(),task,date(2026,12,4))
        with self.assertRaisesRegex(core.SyncError,'列名重复'):
            dns_sync.select_ips('IP 地址,国家/地区,国家/地区,日期\n1.1.1.1,德国,DE,2026/12/04\n'.encode(),task,date(2026,12,4))

    def test_quality_summary_resolves_saved_fields_by_header_not_old_position(self):
        raw=xlsx(['TCP 延迟（ms）','国家/地区','IP Address','平均速率（MB/s）','日期'])
        wb=quality_summary.open_summary_book(raw);ws=wb['Sheet']
        layout={'sheet':'Sheet','header_row':1,'start_row':2,
                'date':'E','ip':'C','country':'B','latency':'A','speed':'D',
                'headers':{
                    'date':'表头:日期','ip':'表头:IP 地址|IP Address',
                    'country':'表头:国家/地区','latency':'表头:TCP延迟(ms)',
                    'speed':'表头:平均速率(MB/s)'}}
        try:
            result=quality_summary.resolve_table_layout(ws,layout)
            self.assertEqual({k:result[k] for k in ('date','ip','country','latency','speed')},
                             {'date':'E','ip':'C','country':'B','latency':'A','speed':'D'})
        finally:wb.close()

    def test_quality_summary_missing_and_duplicate_headers_stop(self):
        for header in (['日期','IP 地址','其他'],['日期','IP 地址','国家/地区','国家/地区']):
            raw=xlsx(header);wb=quality_summary.open_summary_book(raw);ws=wb['Sheet']
            layout={'sheet':'Sheet','header_row':1,'start_row':2,
                    'date':'A','ip':'B','country':'C','latency':None,'speed':None,
                    'headers':{'date':'日期','ip':'IP 地址','country':'表头:国家/地区'}}
            try:
                with self.subTest(header=header),self.assertRaises(core.SyncError):
                    quality_summary.resolve_table_layout(ws,layout)
            finally:wb.close()

    def test_webdav_table_custom_output_matches_reordered_headers(self):
        task=dict(self.task,sync_type='webdav_table',source='/source.csv',target='/summary.xlsx',
                  start_row=2,table_mode='custom',ip_column='表头:IP 地址|IP Address',
                  output_fields=[
                    {'column':'表头:国家/地区|Country'},
                    {'column':'表头:TCP延迟(ms)'},
                  ])
        table_sync.validate(task,{'url':'https://dav.example.com/dav'})
        raw='TCP 延迟（ms）,Country,IP Address\n35,德国,1.1.1.1\n'.encode()
        labels,rows=table_sync.extract_batch(raw,task)
        self.assertEqual(labels,['日期','IP 地址','国家/地区','TCP延迟(ms)'])
        self.assertEqual(rows,[['1.1.1.1','德国',35]])

    def test_webdav_table_all_columns_resolves_ip_header_after_reordering(self):
        task=dict(self.task,sync_type='webdav_table',source='/source.csv',target='/summary.xlsx',
                  start_row=2,table_mode='all',ip_column='表头:IP 地址')
        raw='日期,网速,IP 地址,国家\n2026-12-04,100,1.1.1.1,德国\n'.encode()
        labels,rows=table_sync.extract_batch(raw,task)
        self.assertEqual(labels,['日期','IP 地址','日期','网速','国家'])
        self.assertEqual(rows,[['1.1.1.1','2026-12-04',100,'德国']])

    def test_webdav_table_missing_or_duplicate_headers_stop_before_output(self):
        task=dict(self.task,sync_type='webdav_table',source='/source.csv',target='/summary.xlsx',
                  start_row=2,table_mode='custom',ip_column='表头:IP 地址',
                  output_fields=[{'column':'表头:国家/地区'}])
        for raw,reason in [
            ('IP 地址,其他列\n1.1.1.1,德国\n','列名缺失'),
            ('IP 地址,国家/地区,国家/地区\n1.1.1.1,德国,DE\n','列名重复'),
        ]:
            with self.subTest(reason=reason),self.assertRaisesRegex(core.SyncError,reason):
                table_sync.extract_batch(raw.encode(),task)


if __name__=='__main__':
    unittest.main()
