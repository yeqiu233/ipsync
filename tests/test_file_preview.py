import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook
import main
from webui import Console

ROOT = Path(__file__).resolve().parents[1]
CSV = ('IP,地区,运营商,延迟,丢包率,平均速率,其他,地区代码\n'
       '48.36.136.55,HK,Cloudflare,35,0,18.365,,HKG\n'
       ',,跳过,,,,,\n'
       '104.16.23.15,US,Cloudflare,42,0,0,,USA\n'
       '172.67.15.20,,,,,,,\n'
       'not-ip,,,,,,,\n').encode()

class FilePreview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.console = Console(ROOT/'config.yaml',self.data)
        self.obj = {'webdav': {'url':'https://dav.example.test'}, 'credentials':{'username':'draft','password':'secret'}, 'task': {'source':'x.csv','enabled':False,'sheet':0,'start_row':2,'output_fields':[{'column':'H'},{'column':'F','decimals':2,'suffix':'MB/S'}]}}
    @patch('main.WebDAV')
    def test_csv_unsaved_disabled_and_preview_matches_sync(self, dav):
        dav.return_value.download.return_value = CSV
        r = self.console.test_file(self.obj)
        self.assertEqual((r['count'],r['valid_ips'],r['width']),(4,3,8))
        self.assertEqual(r['header'][5],'平均速率')
        self.assertEqual([x['row'] for x in r['samples']],[2,4,5,6])
        self.assertEqual(r['samples'][0]['cells'][2],'Cloudflare')
        self.assertEqual(dav.call_args.args[0]['username'],'draft')
        self.assertEqual(dav.call_args.args[0]['password'],'secret')
        dav.return_value.session.close.assert_called_once()
        preview = self.console.format_sample({'task':self.obj['task'],'samples':r['samples']})
        actual = main.extract(CSV,self.console.preview_config(self.obj,True)['tasks'][0])
        self.assertEqual([x['text'] for x in preview['rows']],actual)
        self.assertEqual(actual[:3],['48.36.136.55 HKG 18.37MB/S','104.16.23.15 USA 0.00MB/S','172.67.15.20'])
        self.assertFalse(self.console.managed.exists());self.assertFalse(self.console.pending);self.assertFalse((self.data/'state.json').exists())
    @patch('main.WebDAV')
    def test_xlsx_real_header_named_sheet_and_far_column(self,dav):
        wb=Workbook();ws=wb.active;ws.title='测速';ws['A1']='IP';ws['AA1']='远列';ws['A2']='1.1.1.1';ws['AA2']='测试';ws['A4']='2.2.2.2';ws['F4']=0
        stream=io.BytesIO();wb.save(stream);wb.close();dav.return_value.download.return_value=stream.getvalue()
        self.obj['task'].update(source='x.xlsx',sheet='测速',output_fields=[{'column':'AA','prefix':'远列:'}])
        r=self.console.test_file(self.obj)
        self.assertEqual(r['header'][26],'远列');self.assertEqual(r['count'],2)
        self.assertEqual([x['text'] for x in self.console.format_sample({'task':self.obj['task'],'samples':r['samples']})['rows']],['1.1.1.1 远列:测试','2.2.2.2'])
    @patch('main.WebDAV')
    def test_read_ignores_incomplete_output_and_error_on_format(self,dav):
        dav.return_value.download.return_value=CSV
        self.obj['task']['output_fields']=[{'column':'XFE'}]
        r=self.console.test_file(self.obj)
        with self.assertRaises(main.SyncError):self.console.format_sample({'task':self.obj['task'],'samples':r['samples']})
        self.obj['task']['output_fields']=[{'column':'H','decimals':2}]
        rows=self.console.format_sample({'task':self.obj['task'],'samples':r['samples']})['rows']
        self.assertIn('第 2 行 H 列',rows[0]['error'])
    @patch('main.WebDAV')
    def test_empty_and_limit_samples(self,dav):
        dav.return_value.download.return_value=b'IP,region\n,USA\n'
        self.assertEqual(self.console.test_file(self.obj)['samples'],[])
        dav.return_value.download.return_value=b'IP\n'+b'1.1.1.1\n'*10
        r=self.console.test_file(self.obj);self.assertEqual(r['count'],10);self.assertEqual(len(r['samples']),10)
    @patch('main.WebDAV')
    def test_manual_ip_and_ten_preview_rows(self,dav):
        dav.return_value.download.return_value=b'country,ip\n'+b'HK,1.1.1.1\n'*12
        self.obj['task'].update(ip_column='B',output_fields=[{'column':'A','prefix':'#'}])
        data=self.console.test_file(self.obj)
        self.assertEqual(data['count'],12)
        self.assertEqual(len(data['samples']),10)
        result=self.console.format_sample({'task':self.obj['task'],'samples':data['samples']})
        self.assertEqual([r['text'] for r in result['rows']],['1.1.1.1 #HK']*10)

    @patch('main.WebDAV')
    def test_invalid_encoding(self,dav):
        dav.return_value.download.return_value=b'IP\n\xff\n'
        with self.assertRaisesRegex(main.SyncError,'CSV 编码'):self.console.test_file(self.obj)
    @patch('main.WebDAV')
    def test_download_error(self,dav):
        dav.return_value.download.side_effect=main.SyncError('WebDAV GET 返回 HTTP 404')
        with self.assertRaisesRegex(main.SyncError,'404'):self.console.test_file(self.obj)
        dav.return_value.session.close.assert_called_once()
