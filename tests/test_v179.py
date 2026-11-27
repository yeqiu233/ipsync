"""V1.7.9 read-only file browsers, proxy routing, retry details and history deletion."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import requests
import yaml
import main
import webui
import file_browser
from run_history import History
from test_webui import WebTests as Fixture
from test_v175 import WorkerTests as WorkerFixture

ROOT=Path(__file__).resolve().parents[1]

def response(code, body=None, raw=None):
    r=Mock(status_code=code)
    r.json.return_value=body
    r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False)
    r.iter_content.return_value=[raw or b'']
    return r

class ProxyTests(unittest.TestCase):
    def cfg(self, **kw):
        return dict(main.load_config(ROOT/'config.yaml')['github'],token='fake-token',**{})|kw
    def test_proxy_default_and_forward(self):
        with patch('main.requests.Session') as sess:
            gh=main.GitHub(self.cfg())
            self.assertEqual(gh.api_root,'https://api.github.com')
            gh=main.GitHub(self.cfg(proxy_mode='forward',proxy_url='http://172.20.0.2:7890'))
            self.assertEqual(gh.api_root,'https://api.github.com');sess.return_value.proxies.update.assert_called_once_with({'http':'http://172.20.0.2:7890','https':'http://172.20.0.2:7890'})
    def test_proxy_url_validation(self):
        for url in ['http://relay.test','https://user:pass@relay.test','https://relay.test?token=x','https://relay.test:abc','file:///x']:
            with self.subTest(url=url), self.assertRaises(main.SyncError): main.validate_github_proxy(self.cfg(proxy_mode='relay',proxy_url=url))
    def test_relay_read_and_put(self):
        with patch('main.requests.Session') as sess:
            gh=main.GitHub(self.cfg(proxy_mode='relay',proxy_url='https://relay.test'))
            self.assertEqual(gh.api_root,'https://relay.test/https://api.github.com')
            gh.read=Mock(return_value=(b'',None));task=main.load_config(ROOT/'config.yaml')['tasks'][0]
            sess.return_value.put.return_value=response(200,{'html':'not a commit'})
            with self.assertRaisesRegex(main.SyncError,'有效提交确认'): gh.write(task,['1.1.1.1'])
            data=b'1.1.1.1\n';sha=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
            sess.return_value.put.return_value=response(201,{'content':{'sha':sha,'path':task['target']},'commit':{'sha':'commit'}})
            self.assertEqual(gh.write(task,['1.1.1.1'])['total_ips'],1)
            self.assertTrue(sess.return_value.put.call_args.args[0].startswith('https://relay.test/https://api.github.com/repos/'))
            self.assertFalse(sess.return_value.put.call_args.kwargs['allow_redirects'])
    def test_safe_timeout(self):
        from urllib3.exceptions import ReadTimeoutError
        error=requests.exceptions.ConnectionError(ReadTimeoutError(None,'https://secret.test','secret-token'))
        self.assertIn('ReadTimeout',main.safe_error(error));self.assertNotIn('secret',main.safe_error(error))
    def test_ui_collapse_key_stable(self):
        cfg=main.load_config(ROOT/'config.yaml');task=cfg['tasks'][0];key=main.task_key(task,cfg)
        task['ui_monitor_collapsed']=True
        self.assertEqual(main.task_key(task,cfg),key)

class BrowserTests(unittest.TestCase):
    def test_dav_unicode_and_scope(self):
        def prop(href,collection=False):
            return f'<D:response><D:href>{href}</D:href><D:propstat><D:prop><D:resourcetype>{"<D:collection/>" if collection else ""}</D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
        xml=('<D:multistatus xmlns:D="DAV:">'+prop('/dav/',True)+prop('/dav/%E6%B5%8B%E8%AF%95/',True)+prop('/dav/a.csv')+prop('/dav/no.txt')+prop('https://other.test/dav/evil.csv')+prop('/dav/../evil.csv')+prop('/outside/evil.csv')+'</D:multistatus>').encode()
        cfg=dict(main.load_config(ROOT/'config.yaml')['webdav'],url='https://dav.test/dav')
        with patch('main.requests.Session') as sess:
            sess.return_value.request.return_value=response(207,raw=xml)
            result=file_browser.finish(file_browser.webdav(cfg,''),'','source','github')
            self.assertEqual([(x['path'],x['directory']) for x in result['entries']],[('测试',True),('a.csv',False)])
            args=sess.return_value.request.call_args
            self.assertEqual(args.args,('PROPFIND','https://dav.test/dav/'));self.assertEqual(args.kwargs['headers']['Depth'],'1');self.assertFalse(args.kwargs['allow_redirects'])
    def test_github_contents_branch_and_types(self):
        cfg=dict(main.load_config(ROOT/'config.yaml')['github'],token='fake',branch='release/v1')
        with patch('main.requests.Session') as sess:
            sess.return_value.get.return_value=response(200,[{'type':'file','path':'folder/ip.txt'},{'type':'dir','path':'folder/sub'},{'type':'symlink','path':'folder/link'},{'type':'file','path':'elsewhere.txt'}])
            result=file_browser.finish(file_browser.github(cfg,'folder'),'folder','target','github')
            self.assertEqual([x['path'] for x in result['entries']],['folder/sub','folder/ip.txt'])
            self.assertEqual(sess.return_value.get.call_args.kwargs['params'],{'ref':'release/v1'})
    def test_local_paths_and_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'local-tables';root.mkdir();(root/'nested').mkdir();(root/'data.xlsx').touch();(root/'a.txt').touch();(root/'link.xlsx').symlink_to('/etc/passwd')
            result=file_browser.finish(file_browser.local(tmp,''),'','target','local_table')
            self.assertEqual([e['path'] for e in result['entries']],['nested','data.xlsx'])
            for x in ['../secret','a/../b','a\\b']:
                with self.assertRaises(main.SyncError):file_browser.directory(x)
    def test_clear_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            h=History(Path(tmp)/'h.sqlite3');h.record({'name':'A','target':'a'},'synced',{});h.record({'name':'B','target':'b'},'synced',{})
            self.assertEqual(h.clear('A'),1);self.assertEqual(h.page('A')['total'],0);self.assertEqual(h.page('B')['total'],1)

class NewAPI(Fixture):
    def test_clear_history_authenticated_and_scoped(self):
        name=self.console.config()['config']['tasks'][0]['name'];self.console.history.record({'name':name,'target':'a'},'error',{},error='ReadTimeout')
        self.assertEqual(self.post('/api/history/clear',{'name':name}).status_code,400)
        self.assertEqual(requests.post(self.url+'/api/history/clear',json={'name':name,'confirm':True},headers=self.headers,timeout=5).status_code,401)
        self.assertEqual(self.post('/api/history/clear',{'name':name,'confirm':True}).json()['removed'],1)
        self.assertEqual(self.post('/api/history',{'name':name}).json()['total'],0)
    def test_file_browse_api(self):
        with patch('file_browser.webdav',return_value=[file_browser.entry('a.xlsx',False)]) as browse:
            r=self.post('/api/files/browse',{'role':'source','kind':'github','path':''});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['entries'][0]['path'],'a.xlsx');browse.assert_called_once()
        self.assertEqual(self.post('/api/files/browse',{'role':'source','kind':'github','path':'../x'}).status_code,400)
    def test_proxy_discover_draft(self):
        with patch('main.requests.Session') as sess:
            sess.return_value.get.side_effect=[response(200,{'login':'me'}),response(200,[])]
            r=self.post('/api/github/discover',{'mode':'repos','github':{'proxy_mode':'relay','proxy_url':'https://relay.test'},'credentials':{'github':{'token':'dummy'}}})
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(sess.return_value.get.call_args_list[0].args[0],'https://relay.test/https://api.github.com/user')
for name in list(vars(Fixture)):
    if name.startswith('test_'):setattr(NewAPI,name,None)
del Fixture

class RetryDetail(WorkerFixture):
    def test_recovered_timeout(self):
        self.dav.download.side_effect=[requests.exceptions.ReadTimeout('secret'),self.dav.download.return_value]
        self.cycle();row=self.c.history.page(self.task['name'])['records'][0]
        self.assertEqual(row['result'],'synced');self.assertIn('读取 WebDAV 源文件',row['error']);self.assertIn('ReadTimeout',row['error']);self.assertNotIn('secret',row['error'])
    def test_final_timeout(self):
        self.dav.download.side_effect=requests.exceptions.ReadTimeout('secret');self.cycle()
        row=self.c.history.page(self.task['name'])['records'][0];self.assertEqual(row['result'],'error');self.assertIn('第 1/2 次',row['error']);self.assertIn('第 2/2 次',row['error']);self.assertIn('ReadTimeout',row['error'])
for name in list(vars(WorkerFixture)):
    if name.startswith('test_'):setattr(RetryDetail,name,None)
del WorkerFixture
