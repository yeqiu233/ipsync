import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from base64 import b64encode

import requests
from openpyxl import Workbook

from main import extract, merge_text, load_config, State, run_task, GitHub, source_url, SyncError, task_key

ROOT = Path(__file__).resolve().parents[1]


def workbook(rows):
    wb = Workbook()
    ws = wb.active
    ws.append(['IP', '', '', '', '', 'speed', '', 'region'])
    for ip, speed, region in rows:
        ws.append([ip, None, None, None, None, speed, None, region])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


class Tests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT / 'config.yaml')
        self.task = self.cfg['tasks'][0]

    def test_extract(self):
        raw = workbook([('48.36.136.55', 18.355, 'HKG'), ('1.1.1.1', None, 'HKG'), ('2.2.2.2', 0, None), ('3.3.3.3', None, None), (None, 15, 'USA'), ('4.4.4.4', '1.20', 'SGP')])
        self.assertEqual(extract(raw, self.task), ['48.36.136.55 HKG 18.36MB/S', '1.1.1.1 HKG', '2.2.2.2 0.00MB/S', '3.3.3.3', '4.4.4.4 SGP 1.20MB/S'])

    def test_last_row_100(self):
        raw = workbook([('1.1.1.1', 1, 'HKG')] + [(None, None, None)] * 97 + [('8.8.8.8', 2, 'USA')])
        self.assertEqual(extract(raw, self.task), ['1.1.1.1 HKG 1.00MB/S', '8.8.8.8 USA 2.00MB/S'])

    def test_csv(self):
        task = dict(self.task, source='file.csv')
        raw = 'a,b,c,d,e,f,g,h\n1.1.1.1,,,,,1.2,,HKG\n2.2.2.2\n'.encode()
        self.assertEqual(extract(raw, task), ['1.1.1.1 HKG 1.20MB/S', '2.2.2.2'])

    def test_custom_fields_order_prefix_suffix(self):
        task = dict(self.task, source='data.csv', field_separator=' | ', output_fields=[
            {'column': 'h', 'prefix': '地区:'},
            {'column': 'C'},
            {'column': 'D', 'suffix': 'ms'},
            {'column': 'F', 'prefix': '速度:', 'suffix': 'MB/S', 'decimals': 2},
            {'column': 'E', 'suffix': '%'},
        ])
        raw = 'a,b,c,d,e,f,g,h\n1.1.1.1,HK,Cloudflare,35,0,18.355,,HKG\n2.2.2.2,,,,0\n3.3.3.3\n'.encode()
        self.assertEqual(extract(raw, task), [
            '1.1.1.1 地区:HKG | Cloudflare | 35ms | 速度:18.36MB/S | 0%',
            '2.2.2.2 0%', '3.3.3.3'])

    def test_custom_excel_wide_columns_and_missing(self):
        wb = Workbook(); ws = wb.active
        ws['A1'] = 'IP'; ws['A2'] = '1.1.1.1'; ws['AA2'] = 'wide'
        ws['A100'] = '8.8.8.8'; ws['B100'] = 0
        out = io.BytesIO(); wb.save(out); wb.close()
        task = dict(self.task, output_fields=[{'column': 'AA'}, {'column': 'B', 'decimals': 0, 'suffix': 'ms'}])
        self.assertEqual(extract(out.getvalue(), task), ['1.1.1.1 wide', '8.8.8.8 0ms'])
        self.assertEqual(extract(out.getvalue(), dict(task, output_fields=[])), ['1.1.1.1', '8.8.8.8'])

    def test_legacy_and_config_change(self):
        legacy = dict(self.task)
        legacy.pop('output_fields'); legacy.pop('field_separator')
        raw = workbook([('1.1.1.1', '2MB/S', 'HKG')])
        self.assertEqual(extract(raw, legacy), extract(raw, self.task))
        self.assertNotEqual(task_key(self.task, self.cfg), task_key(dict(self.task, output_fields=[]), self.cfg))

    def test_invalid_custom_config(self):
        import yaml
        cases = [dict(ip_column='XFE'), dict(output_fields=[{'column': 'XFE'}]),
                 dict(output_fields=[{'column': 'H', 'suffix': '\n'}]),
                 dict(output_fields=[{'column': 'F', 'decimals': -1}]),
                 dict(output_fields=[{'column': 'H', 'typo': True}]),
                 dict(output_fields='H,F'), dict(field_separator='\n')]
        for overrides in cases:
            with self.subTest(overrides=overrides), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'config.yaml'
                cfg = dict(self.cfg, tasks=[dict(self.task, **overrides)])
                path.write_text(yaml.safe_dump(cfg), encoding='utf-8')
                with self.assertRaises(SyncError):
                    load_config(path)

    def test_manual_ip_column(self):
        task = dict(self.task, source='x.csv', ip_column='B', output_fields=[{'column':'A','prefix':'#'}])
        raw = b'country,ip\nHK,1.1.1.1\nUS,\nJP,8.8.8.8\n'
        self.assertEqual(extract(raw, task), ['1.1.1.1 #HK', '8.8.8.8 #JP'])
        from table_sync import extract_batch
        labels, rows = extract_batch(raw, dict(task, table_mode='all'))
        self.assertEqual(labels, ['日期','ip','country'])
        self.assertEqual(rows, [['1.1.1.1','HK'],['8.8.8.8','JP']])

    def test_custom_invalid_number(self):
        task = dict(self.task, output_fields=[{'column': 'H', 'decimals': 2}])
        with self.assertRaisesRegex(SyncError, '第 2 行 H 列'):
            extract(workbook([('1.1.1.1', 1, 'HKG')]), task)

    def test_invalid_speed(self):
        with self.assertRaises(SyncError):
            extract(workbook([('1.1.1.1', 'bad', '')]), self.task)

    def test_last_wins_and_idempotent(self):
        old = '# comment\n1.1.1.1 #OLD\n8.8.8.8 #USA\n1.1.1.1 #older\n\n2001:0db8::1 #old\n'
        new = ['1.1.1.1 #HKG 5.00MB/S', '2001:db8::1', '1.1.1.1']
        merged, removed, count = merge_text(old, new)
        self.assertEqual(merged, '# comment\n8.8.8.8 #USA\n2001:db8::1\n1.1.1.1\n')
        self.assertEqual((removed, count), (4, 3))
        self.assertEqual(merge_text(merged, new)[0], merged)

    def test_nonstandard_replay(self):
        lines = ['not-an-ip #HKG']
        merged = merge_text('# preserved comment\n', lines)[0]
        self.assertEqual(merged, '# preserved comment\nnot-an-ip #HKG\n')
        self.assertEqual(merge_text(merged, lines)[0], merged)

    def test_first_wins(self):
        self.assertEqual(merge_text('1.1.1.1 #OLD', ['1.1.1.1'], 'first')[0], '1.1.1.1 #OLD\n')

    def test_url(self):
        self.assertEqual(source_url('https://host/dav/', '/测速/CF IP.xlsx'), 'https://host/dav/%E6%B5%8B%E9%80%9F/CF%20IP.xlsx')
        with self.assertRaises(SyncError):
            source_url('https://host/dav', '../secret')

    def test_state_failure_restart_and_format_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            state = State(path)
            dav, gh = Mock(), Mock()
            raw = workbook([('1.1.1.1', 1, 'HKG')])
            dav.download.return_value = raw
            gh.write.side_effect = requests.Timeout()
            with self.assertRaises(requests.Timeout):
                run_task(self.task, self.cfg, dav, gh, state, directory)
            self.assertFalse(path.exists())
            gh.write.side_effect = None
            run_task(self.task, self.cfg, dav, gh, state, directory)
            self.assertTrue(path.exists())
            state = State(path)
            gh.write.reset_mock()
            run_task(self.task, self.cfg, dav, gh, state, directory)
            gh.write.assert_not_called()
            wb = Workbook(); ws = wb.active
            ws.append(['IP', '', '', '', '', 'speed', '', 'region'])
            ws.append(['1.1.1.1', 'unrelated', '', '', '', 1, '', 'HKG'])
            out = io.BytesIO(); wb.save(out); wb.close()
            dav.download.return_value = out.getvalue()
            run_task(self.task, self.cfg, dav, gh, state, directory)
            gh.write.assert_not_called()
            dav.download.return_value = workbook([(None, 1, 'HKG')])
            run_task(self.task, self.cfg, dav, gh, state, directory)
            gh.write.assert_not_called()

    def test_baseline_only(self):
        with tempfile.TemporaryDirectory() as directory:
            self.cfg['monitor']['process_on_start'] = False
            dav, gh = Mock(), Mock()
            state = State(Path(directory) / 'state.json')
            dav.download.return_value = workbook([('1.1.1.1', 1, 'HKG')])
            run_task(self.task, self.cfg, dav, gh, state, directory)
            gh.write.assert_not_called()
            dav.download.return_value = workbook([('1.1.1.1', 2, 'HKG')])
            run_task(self.task, self.cfg, dav, gh, state, directory)
            gh.write.assert_called_once()

    def test_github_conflict_and_latest_sha(self):
        gh = GitHub.__new__(GitHub)
        gh.cfg = self.cfg['github']
        gh.base = 'https://api.github.com/repos/test/test'
        gh.session = Mock()
        def file_response(raw, sha):
            r = Mock(status_code=200)
            r.json.return_value = {'type':'file','encoding':'base64','sha':sha,'size':len(raw),'content':b64encode(raw).decode()}
            return r
        gh.session.get.side_effect = [file_response(b'1.1.1.1 #old\n', 'oldsha'), file_response(b'1.1.1.1 #old\n8.8.8.8\n', 'newsha'), file_response(b'8.8.8.8\n1.1.1.1 #new\n', 'done')]
        gh.session.put.side_effect = [Mock(status_code=409), Mock(status_code=200)]
        with self.assertRaises(SyncError):
            gh.write(self.task, ['1.1.1.1 #new'])
        gh.write(self.task, ['1.1.1.1 #new'])
        body = gh.session.put.call_args.kwargs['json']
        self.assertEqual(body['sha'], 'newsha')
        self.assertEqual(body['content'], b64encode(b'8.8.8.8\n1.1.1.1 #new\n').decode())
        gh.write(self.task, ['1.1.1.1 #new'])
        self.assertEqual(gh.session.put.call_count, 2)


if __name__ == '__main__':
    unittest.main()
