"""Regression tests for WebDAV 412 handling and date formatting."""
import io
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import Workbook, load_workbook
import main
import table_sync as tables
import webui
from test_v173 import CSV, DAY, pack, fake_response
import tempfile

ROOT=Path(__file__).resolve().parents[1]

class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.cfg=main.load_config(ROOT/'config.yaml')
        self.task=dict(self.cfg['tasks'][0],name='汇总',source='/测速.csv',target='/汇总.xlsx',sync_type='webdav_table',table_mode='all',target_sheet=0,create_if_missing=True)
        self.labels,self.rows=tables.extract_batch(CSV,self.task)
        self.dav=Mock();self.dav.cfg=self.cfg['webdav']
        wb=Workbook();wb.active.append(self.labels);wb.active.append(['2026-11-25','8.8.8.8']);self.raw=pack(wb)
        self.compat=dict(self.task,allow_unsafe_put=True)

    def test_fresh_read_identity_no_cache(self):
        self.dav.session.get.return_value=fake_response(200,self.raw)
        tables.target_read(self.dav,self.task)
        headers=self.dav.session.get.call_args.kwargs['headers']
        self.assertEqual(headers['Accept-Encoding'],'identity');self.assertIn('no-cache',headers['Cache-Control'])

    def test_412_stable_default_protects(self):
        self.dav.session.get.side_effect=[fake_response(200,self.raw),fake_response(200,self.raw)]
        self.dav.session.put.return_value=fake_response(412)
        with self.assertRaisesRegex(main.SyncError,'兼容上传'): tables.write(self.dav,self.task,self.labels,self.rows,DAY)
        self.dav.session.put.assert_called_once()

    def test_412_changed_etag_same_bytes_retries_conditionally(self):
        self.dav.session.get.side_effect=[fake_response(200,self.raw,'"old"'),fake_response(200,self.raw,'"fresh"')]
        self.dav.session.put.side_effect=[fake_response(412),fake_response(204)]
        stats=tables.write(self.dav,self.task,self.labels,self.rows,DAY)
        self.assertEqual(stats,{'new_ips':2,'total_ips':3,'extracted':3,'deduplicated':1})
        self.assertEqual([c.kwargs['headers']['If-Match'] for c in self.dav.session.put.call_args_list],['"old"','"fresh"'])

    def test_412_compat_success_checks_bytes_and_dates(self):
        def get(*args,**kw):
            raw=self.dav.session.put.call_args.kwargs['data'] if self.dav.session.put.call_count==2 else self.raw
            return fake_response(200,raw)
        self.dav.session.get.side_effect=get
        self.dav.session.put.side_effect=[fake_response(412),fake_response(204)]
        self.assertEqual(tables.write(self.dav,self.compat,self.labels,self.rows,DAY),{'new_ips':2,'total_ips':3,'extracted':3,'deduplicated':1})
        self.assertNotIn('If-Match',self.dav.session.put.call_args.kwargs['headers'])
        self.assertEqual(self.dav.session.get.call_count,4)
        wb=load_workbook(io.BytesIO(self.dav.session.put.call_args.kwargs['data']))
        self.assertEqual(wb.active['A2'].value.date(),date(2026,11,25));self.assertEqual(wb.active['A3'].value.date(),DAY)
        self.assertEqual(wb.active['A2'].number_format,'yyyy"/"mm"/"dd');wb.close()

    def test_compat_conflict_never_overwrites(self):
        self.dav.session.get.side_effect=[fake_response(200,self.raw),fake_response(200,b'changed')]
        self.dav.session.put.return_value=fake_response(412)
        with self.assertRaisesRegex(main.SyncError,'目标内容已变化'):tables.write(self.dav,self.compat,self.labels,self.rows,DAY)
        self.dav.session.put.assert_called_once()

    def test_compat_second_read_conflict_never_overwrites(self):
        self.dav.session.get.side_effect=[fake_response(200,self.raw),fake_response(200,self.raw),fake_response(200,b'changed')]
        self.dav.session.put.return_value=fake_response(412)
        with self.assertRaisesRegex(main.SyncError,'目标内容已变化'):tables.write(self.dav,self.compat,self.labels,self.rows,DAY)
        self.dav.session.put.assert_called_once()

    def test_compat_verification_failure_no_state(self):
        self.dav.download.return_value=CSV
        self.dav.session.get.side_effect=[fake_response(200,self.raw) for _ in range(4)]
        self.dav.session.put.side_effect=[fake_response(412),fake_response(204)]
        with tempfile.TemporaryDirectory() as tmp:
            state=main.State(Path(tmp)/'state.json')
            with self.assertRaisesRegex(main.SyncError,'核验失败'):main.run_task(self.compat,self.cfg,self.dav,None,state,Path(tmp))
            self.assertFalse(state.path.exists())

    def test_create_412_compat_success(self):
        def get(*args,**kw):
            if self.dav.session.put.call_count<2:return fake_response(404)
            return fake_response(200,self.dav.session.put.call_args.kwargs['data'])
        self.dav.session.get.side_effect=get
        self.dav.session.put.side_effect=[fake_response(412),fake_response(201)]
        tables.write(self.dav,self.compat,self.labels,self.rows,DAY)
        self.assertEqual(self.dav.session.put.call_args_list[0].kwargs['headers']['If-None-Match'],'*')
        self.assertNotIn('If-None-Match',self.dav.session.put.call_args.kwargs['headers'])

    def test_create_412_concurrent_creation_protected(self):
        self.dav.session.get.side_effect=[fake_response(404),fake_response(200,self.raw)]
        self.dav.session.put.return_value=fake_response(412)
        with self.assertRaisesRegex(main.SyncError,'文件已被创建'):tables.write(self.dav,self.compat,self.labels,self.rows,DAY)
        self.dav.session.put.assert_called_once()

    def test_slash_preview_tsv_and_web(self):
        self.assertTrue(tables.text_preview(self.rows,DAY,self.task).startswith('2026/11/26\t'))
        with tempfile.TemporaryDirectory() as tmp:
            console=webui.Console(ROOT/'config.yaml',Path(tmp))
            with patch('main.WebDAV') as dav:
                dav.return_value.download.return_value=CSV
                sample=console.test_file({'task':self.task,'webdav':self.cfg['webdav']})
            with patch('table_sync.date') as d:
                d.today.return_value=DAY
                result=console.format_sample({'task':self.task,'samples':sample['samples'],'width':sample['data_width']})
            self.assertEqual(result['rows'][0]['cells'][0],'2026/11/26')

    def test_lock_failure_never_bypassed(self):
        self.dav.session.get.return_value=fake_response(200,self.raw)
        self.dav.session.put.return_value=fake_response(423)
        self.dav.session.request.return_value=fake_response(423)
        with self.assertRaisesRegex(main.SyncError,'锁定'):tables.write(self.dav,self.compat,self.labels,self.rows,DAY)
        self.dav.session.put.assert_called_once()

if __name__=='__main__':unittest.main()
