"""V1.8.14: authenticated file management, mixed-format IPs, and workbook edits."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, MagicMock
import requests
from openpyxl import load_workbook
import main as core
import file_manage as fm
import test_webui

class FileTests(unittest.TestCase):
    def test_local_text_lifecycle_and_conflict(self):
        with tempfile.TemporaryDirectory() as d, fm.Storage('local',{},d) as storage:
            path='demo.yaml'
            fm.operate(storage,{'path':path,'action':'create','text':'a: 1\n','confirm':True})
            read=fm.operate(storage,{'path':path,'action':'read'});self.assertEqual(read['text'],'a: 1\n')
            with self.assertRaises(core.SyncError):fm.operate(storage,{'path':path,'action':'create','confirm':True})
            with self.assertRaises(core.SyncError):fm.operate(storage,{'path':path,'action':'save','text':'oops','version':'wrong','confirm':True})
            fm.operate(storage,{'path':path,'action':'save','text':'a: 2\n','version':read['version'],'confirm':True})
            ver=fm.operate(storage,{'path':path,'action':'stat'})['version']
            self.assertNotEqual(ver,read['version'])
            with self.assertRaises(core.SyncError):fm.operate(storage,{'path':path,'action':'delete','version':ver})
            fm.operate(storage,{'path':path,'action':'delete','version':ver,'confirm':True})
            self.assertFalse((Path(d)/'local-tables'/path).exists())
    def test_scope_and_types(self):
        for path in ('../config.yaml','foo/../config.yaml','a.exe','a\\b.txt',''):
            with self.assertRaises(core.SyncError):fm.filename(path)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'local-tables';root.mkdir();(root/'link.txt').symlink_to(Path(d)/'outside.txt')
            with self.assertRaises(core.SyncError):fm.local_path(d,'link.txt')
        with self.assertRaises(core.SyncError):fm.new_file('old.xls',{})
        with self.assertRaises(core.SyncError):fm.new_file('macros.xlsm',{})
    def test_spreadsheet_typed_edit(self):
        raw=fm.new_file('test.xlsx',{});v=fm.describe(raw,'test.xlsx')
        self.assertTrue(v['editable']);self.assertEqual(v['sheets'],['Sheet'])
        changed=fm.change_sheet(raw,'test.xlsx',{'sheet':0,'changes':[{'row':1,'col':1,'value':'日期'},{'row':2,'col':1,'value':'2026/11/26'},{'row':2,'col':2,'value':'172.64.155.66'},{'row':2,'col':3,'value':'86.40'},{'row':2,'col':4,'value':'=C2*2'}]})
        wb=load_workbook(io.BytesIO(changed));ws=wb.active
        self.assertEqual(ws['B2'].value,'172.64.155.66');self.assertEqual(ws['C2'].value,86.4);self.assertEqual(ws['D2'].value,'=C2*2');wb.close()
        with self.assertRaises(core.SyncError):fm.change_sheet(changed,'test.xlsx',{'sheet':0,'changes':[{'row':1,'col':41,'value':'a'}]})
    def test_text_encodings(self):
        self.assertEqual(fm.describe('测试'.encode('gb18030'),'test.csv')['encoding'],'gb18030')
        self.assertEqual(fm.encode_text({'text':'测试'},'utf-8-sig'),b'\xef\xbb\xbf'+ '测试'.encode())
    def test_mixed_hash_and_no_hash(self):
        self.assertEqual(core.format_row(['1.1.1.1','韩国'],2,[(1,{})],' '),'1.1.1.1 韩国')
        self.assertEqual(core.format_row(['1.1.1.1','韩国'],2,[(1,{'prefix':'#'})],' '),'1.1.1.1 #韩国')
        merged,removed,n=core.merge_text('1.1.1.1 #旧\n2001:db8::1 #旧\n',['1.1.1.1 新','2001:0db8::1 新'])
        self.assertEqual((removed,n),(2,2));self.assertNotIn('#旧',merged)
    def test_webdav_conditional_and_refusal(self):
        st=fm.Storage.__new__(fm.Storage);st.kind='webdav';st.cfg={'url':'https://example.invalid/dav','timeout':1,'verify_ssl':True};st.client=MagicMock()
        response=st.client.session.request.return_value.__enter__.return_value;response.status_code=204;st.read=Mock(return_value=(b'new','"new"'))
        st.apply('a.txt',b'new','"old"');self.assertEqual(st.client.session.request.call_args.kwargs['headers']['If-Match'],'"old"')
        with self.assertRaises(core.SyncError):st.apply('a.txt',b'new','W/"weak"')
    def test_github_sha(self):
        st=fm.Storage.__new__(fm.Storage);st.kind='github';st.cfg={'branch':'main','timeout':1};st.client=Mock();st.client.endpoint.return_value='https://example.invalid';st.client.put.return_value.status_code=200;st.read=Mock(return_value=(b'new','newsha'))
        st.apply('a.txt',b'new','oldsha');self.assertEqual(st.client.put.call_args.kwargs['json']['sha'],'oldsha')
        st.client.session.delete.return_value.status_code=200;st.read.return_value=(None,None);st.apply('a.txt',None,'newsha',delete=True);self.assertEqual(st.client.session.delete.call_args.kwargs['json']['sha'],'newsha')

class SessionTests(unittest.TestCase):
    def setUp(self):test_webui.WebTests.setUp(self)
    def close(self):test_webui.WebTests.close(self)
    def test_login_session_logout_and_protected_file_api(self):
        s=requests.Session();self.assertIn('欢迎回来',s.get(self.url+'/').text)
        self.assertEqual(s.post(self.url+'/api/login',json={'username':'admin','password':'bad'},headers=self.headers).status_code,401)
        self.assertEqual(s.post(self.url+'/api/login',json={'username':'admin','password':'test-password-long'}).status_code,403)
        self.assertEqual(s.post(self.url+'/api/login',json={'username':'admin','password':'test-password-long'},headers=self.headers).status_code,200)
        self.assertIn('ipsync_session',s.cookies);self.assertIn('同步管理控制台',s.get(self.url+'/').text)
        req={'role':'target','kind':'local_table','action':'create','path':'test.txt','text':'hello','confirm':True}
        self.assertEqual(s.post(self.url+'/api/files/manage',json=req).status_code,403)
        self.assertEqual(s.post(self.url+'/api/files/manage',json=req,headers=self.headers).status_code,200)
        read=s.post(self.url+'/api/files/manage',json={**req,'action':'read'},headers=self.headers).json();self.assertEqual(read['text'],'hello')
        self.assertEqual(s.post(self.url+'/api/logout',json={},headers=self.headers).status_code,200)
        self.assertEqual(s.get(self.url+'/api/config').status_code,401)
        self.assertEqual(s.post(self.url+'/api/files/manage',json=req,headers=self.headers).status_code,401)
