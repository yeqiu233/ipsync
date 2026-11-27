import io
import os
import tempfile
import unittest
from datetime import date,datetime
from pathlib import Path
from unittest.mock import Mock,patch

import yaml
from openpyxl import Workbook,load_workbook
from openpyxl.worksheet.table import Table
import main
import table_sync as tables
import webui

ROOT=Path(__file__).resolve().parents[1]
CSV=('IP 地址,已发送,已接收,丢包率,TCP延迟(ms),平均速率(MB/s),最高速率(MB/s),地区码,国家/地区,追踪延迟(ms),备注\n'
     '172.64.155.66,8,8,0.00,82.15,86.40,89.96,SIN,新加坡,841.26,\n'
     ',,,,,,,,,,\n'
     '104.18.38.88,8,8,0,90.18,55.18,69.26,SIN,新加坡,844.43,\n'
     '172.64.155.66,8,8,0,80.00,87.50,90.00,HKG,中国香港,830.00,最新\n').encode()
DAY=date(2026,11,26)


def pack(wb):
    f=io.BytesIO();wb.save(f);wb.close();return f.getvalue()


def fake_response(status,raw=b'',etag='"rev1"'):
    r=Mock(status_code=status,headers={'ETag':etag} if etag else {})
    r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False)
    r.iter_content.return_value=iter([raw]);return r


class TableTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.data=Path(self.tmp.name)
        self.cfg=main.load_config(ROOT/'config.yaml')
        self.task=dict(self.cfg['tasks'][0],name='汇总',source='/测速.csv',target='/汇总.xlsx',sync_type='webdav_table',table_mode='all',target_sheet=0,create_if_missing=True)
        self.labels,self.rows=tables.extract_batch(CSV,self.task)
        self.dav=Mock();self.dav.cfg=self.cfg['webdav'];self.dav.download.return_value=CSV
        self.state=main.State(self.data/'state.json')

    def existing(self):
        wb=Workbook();ws=wb.active;ws.append(self.labels)
        ws.append([date(2026,11,25),'172.64.155.66',8,8,0,1,1,1,'OLD','旧',1,None]);ws.append([date(2026,11,24),'8.8.8.8',8,8,0,1,2,3,'USA','美国',1,None]);ws.append([date(2026,11,25),'8.8.8.8',8,8,0,1,4,5,'USA','美国',1,None]);ws.auto_filter.ref='A1:L4';ws.add_table(Table(displayName='History',ref='A1:L4'))
        wb.create_sheet('其他')['A1']='保留';return pack(wb)

    def test_all_row_values_and_latest_wins(self):
        self.assertEqual(self.labels[:3],['日期','IP 地址','已发送']);self.assertEqual(len(self.labels),12);self.assertEqual(len(self.rows),3)
        payload,stats=tables.merge_workbook(self.existing(),self.task,self.labels,self.rows,DAY)
        self.assertEqual(stats,{'new_ips':1,'total_ips':3,'extracted':3,'deduplicated':3})
        wb=load_workbook(io.BytesIO(payload));ws=wb.active
        self.assertEqual(ws.max_row,4);self.assertEqual([ws.cell(i,2).value for i in range(2,5)],['8.8.8.8','104.18.38.88','172.64.155.66'])
        self.assertEqual(ws['A2'].value.date(),date(2026,11,25));self.assertEqual(ws['A4'].value.date(),DAY);self.assertEqual(ws['A4'].number_format,tables.DATE_FORMAT)
        self.assertEqual(ws['G4'].value,87.5);self.assertEqual(ws['I4'].value,'HKG');self.assertEqual(ws['L4'].value,'最新');self.assertEqual(ws['G2'].value,4)
        self.assertTrue(all(c.alignment.horizontal=='center' and c.alignment.vertical=='center' for row in ws.iter_rows() for c in row))
        self.assertEqual(ws.auto_filter.ref,'A1:L4');self.assertEqual(ws.tables['History'].ref,'A1:L4');self.assertEqual(wb['其他']['A1'].value,'保留');wb.close()

    def test_custom_numeric_blank_and_prefix(self):
        task=dict(self.task,table_mode='custom',output_fields=[{'column':'H'},{'column':'F','decimals':2},{'column':'K','prefix':'备注:'},{'column':'E','suffix':'ms','decimals':0}])
        labels,rows=tables.extract_batch(CSV,task)
        self.assertEqual(labels,['日期','IP 地址','地区码','平均速率(MB/s)','备注','TCP延迟(ms)'])
        self.assertEqual(rows[0],['172.64.155.66','SIN',86.4,None,'82ms'])
        payload,stats=tables.merge_workbook(None,task,labels,rows,DAY)
        wb=load_workbook(io.BytesIO(payload));ws=wb.active
        self.assertEqual(ws['D2'].number_format,'0.00');self.assertIsNone(ws['E2'].value);self.assertEqual(ws['F2'].value,'90ms');self.assertEqual(ws['E3'].value,'备注:最新');self.assertEqual(ws['D3'].value,87.5);wb.close()

    def test_xlsx_source_and_new_target_named_sheet(self):
        wb=Workbook();ws=wb.active;ws.title='来源';ws.append(['IP 地址','速度','地区']);ws.append(['1.1.1.1',0,'HKG']);ws['A9']='8.8.8.8';ws['B9']=4.5
        task=dict(self.task,source='x.xlsx',sheet='来源',target_sheet='汇总');labels,rows=tables.extract_batch(pack(wb),task)
        self.assertEqual(rows,[['1.1.1.1',0,'HKG'],['8.8.8.8',4.5,None]])
        payload,_=tables.merge_workbook(None,task,labels,rows,DAY)
        wb=load_workbook(io.BytesIO(payload));self.assertEqual(wb.sheetnames,['汇总']);self.assertEqual(wb.active['D3'].value,None);wb.close()

    def test_incompatible_header_and_formula_rejected(self):
        wb=Workbook();wb.active.append(['日期','IP','错列'])
        with self.assertRaisesRegex(main.SyncError,'表头'):tables.merge_workbook(pack(wb),self.task,self.labels,self.rows,DAY)
        wb=Workbook();wb.active.append(self.labels);wb.active.append([DAY,'8.8.8.8','=1+1'])
        with self.assertRaisesRegex(main.SyncError,'公式'):tables.merge_workbook(pack(wb),self.task,self.labels,self.rows,DAY)

    def test_input_text_not_excel_formula(self):
        task=dict(self.task,table_mode='custom',output_fields=[{'column':'B'}]);labels,rows=tables.extract_batch(b'IP,test\n1.1.1.1,=1+1\n',task)
        payload,_=tables.merge_workbook(None,task,labels,rows,DAY);wb=load_workbook(io.BytesIO(payload));self.assertEqual(wb.active['C2'].data_type,'s');self.assertEqual(wb.active['C2'].value,'=1+1');wb.close()

    def test_run_creates_no_github_and_unchanged_keeps_stats(self):
        self.dav.session.get.return_value=fake_response(404);self.dav.session.put.return_value=fake_response(201)
        self.assertEqual(main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data),'synced')
        self.assertEqual(self.dav.session.put.call_args.kwargs['headers']['If-None-Match'],'*')
        key=main.task_key(self.task,self.cfg);self.assertEqual(self.state.data[key]['ip_stats'],{'new_ips':2,'total_ips':2,'extracted':3,'deduplicated':1})
        self.assertEqual(main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data),'unchanged');self.dav.session.put.assert_called_once()
        self.assertTrue((self.data/'table-output'/(key+'.tsv')).is_file())

    def test_failed_put_and_retry_reads_new_etag(self):
        old=self.existing()
        wb=load_workbook(io.BytesIO(old));wb.active['G3']=99;new=pack(wb)
        self.dav.session.get.side_effect=[fake_response(200,old,'"old"'),fake_response(200,new,'"new"'),fake_response(200,new,'"new"')]
        self.dav.session.put.side_effect=[fake_response(412),fake_response(204)]
        with self.assertRaisesRegex(main.SyncError,'412'):main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data)
        self.assertFalse(self.state.path.exists());main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data)
        self.assertEqual([c.kwargs['headers']['If-Match'] for c in self.dav.session.put.call_args_list],['"old"','"new"'])

    def test_no_etag_strict_and_opt_in(self):
        raw=self.existing()
        def get(*args,**kw):
            return fake_response(200,self.dav.session.put.call_args.kwargs['data'] if self.dav.session.put.called else raw,None)
        self.dav.session.get.side_effect=get
        with self.assertRaisesRegex(main.SyncError,'ETag'):tables.write(self.dav,self.task,self.labels,self.rows,DAY)
        self.dav.session.put.assert_not_called();self.dav.session.put.return_value=fake_response(204)
        tables.write(self.dav,dict(self.task,allow_unsafe_put=True),self.labels,self.rows,DAY)
        self.assertNotIn('If-Match',self.dav.session.put.call_args.kwargs['headers'])

    def test_missing_target_requires_permission(self):
        self.dav.session.get.return_value=fake_response(404)
        with self.assertRaisesRegex(main.SyncError,'404'):tables.write(self.dav,dict(self.task,create_if_missing=False),self.labels,self.rows,DAY)
        self.dav.session.put.assert_not_called()

    def test_config_table_only_and_duplicate_target(self):
        cfg=dict(self.cfg,github={},tasks=[self.task]);path=self.data/'config.yaml';path.write_text(yaml.safe_dump(cfg),encoding='utf-8');loaded=main.load_config(path)
        self.assertEqual(loaded['tasks'][0]['sync_type'],'webdav_table')
        k=main.task_key(loaded['tasks'][0],loaded);loaded['github']['owner']='other';self.assertEqual(k,main.task_key(loaded['tasks'][0],loaded))
        for extra in [dict(self.task,name='另一个',target='汇总.xlsx'),dict(self.task,name='另一个',target='/测速.csv'),dict(self.task,name='另一个',source='/汇总.xlsx',target='/汇总.xlsx')]:
            cfg['tasks']=[self.task,extra];path.write_text(yaml.safe_dump(cfg),encoding='utf-8')
            with self.assertRaises(main.SyncError):main.load_config(path)

    def test_legacy_task_key_not_changed_by_explicit_type(self):
        t=self.cfg['tasks'][0];self.assertEqual(main.task_key(t,self.cfg),main.task_key(dict(t,sync_type='github'),self.cfg))

    def test_real_sample_preview_and_blank_columns(self):
        console=webui.Console(ROOT/'config.yaml',self.data)
        draft=dict(self.task,table_mode='custom',output_fields=[{'column':'H'},{'column':'F','decimals':2},{'column':'K'}])
        with patch('main.WebDAV') as dav:
            dav.return_value.download.return_value=CSV
            sample=console.test_file({'task':draft,'webdav':self.cfg['webdav']})
        result=console.format_sample({'task':draft,'samples':sample['samples'],'width':sample['data_width']})
        self.assertEqual(result['rows'][0]['cells'][1:],['172.64.155.66','SIN','86.40',''])
        all_sample=console.format_sample({'task':self.task,'samples':sample['samples'],'width':sample['data_width']})
        self.assertEqual(len(all_sample['rows'][0]['cells']),12);self.assertEqual(all_sample['rows'][0]['cells'][-1],'')

    def test_baseline_then_updated_content_and_date(self):
        self.cfg['monitor']['process_on_start']=False
        self.assertEqual(main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data),'baseline');self.dav.session.put.assert_not_called()
        self.dav.download.return_value=CSV.replace(b'87.50',b'88.50');self.dav.session.get.return_value=fake_response(404);self.dav.session.put.return_value=fake_response(201)
        self.assertEqual(main.run_task(self.task,self.cfg,self.dav,None,self.state,self.data),'synced')

if __name__=='__main__':unittest.main()
