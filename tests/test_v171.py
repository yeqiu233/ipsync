import os
import tempfile
import unittest
from pathlib import Path
from logging.handlers import RotatingFileHandler
from unittest.mock import patch
import main
from webui import Console
from test_webui import WebTests

class TokenTests(unittest.TestCase):
    def test_empty(self):
        with patch.dict(os.environ, {'GITHUB_TOKEN':''}):
            with self.assertRaisesRegex(main.SyncError, '未配置 Token'):
                main.GitHub({'owner':'org','repo':'repo'})
    def test_invalid(self):
        for token in ['你的令牌', 'abc def', 'abc\ndef', 'abc\x00def']:
            with self.subTest(token=token), patch('main.requests.Session') as session:
                with self.assertRaisesRegex(main.SyncError,'Token 格式不正确'):
                    main.GitHub({'owner':'org','repo':'repo','token':token})
                session.assert_not_called()
    def test_trim(self):
        self.assertEqual(main.github_token({'token':'  ghp_abc123\n'}), 'ghp_abc123')
    def test_placeholder(self):
        with self.assertRaisesRegex(main.SyncError,'未配置 Token'):
            main.github_token({'token':'YOUR_GITHUB_TOKEN'})

class EndpointTests(WebTests):
    # Inherit test fixture only; inherited tests excluded below.
    def test_discover_missing_and_invalid(self):
        with patch.dict(os.environ, {'GITHUB_TOKEN':''}):
            r=self.post('/api/github/discover',{'mode':'repos'})
            self.assertEqual(r.status_code,400)
            self.assertIn('未配置 Token',r.json()['error'])
        r=self.post('/api/github/discover',{'mode':'repos','credentials':{'github':{'token':'中文测试'}}})
        self.assertEqual(r.status_code,400)
        self.assertIn('Token 格式不正确',r.json()['error'])
        self.assertNotIn('中文测试',r.text)
    def test_network_error(self):
        with patch('main.requests.Session') as session:
            session.return_value.get.side_effect=main.requests.exceptions.ConnectTimeout('secret')
            r=self.post('/api/github/discover',{'mode':'repos','credentials':{'github':{'token':'abc'}}})
            self.assertEqual(r.status_code,400)
            self.assertIn('连接超时',r.json()['error']);self.assertNotIn('secret',r.text)
    def test_clear_logs(self):
        p=self.data/'logs';p.mkdir();log=p/'monitor.log';backup=p/'monitor.log.1';backup.write_text('old');(p/'other.log').write_text('keep')
        state=self.data/'state.json';state.write_text('keep state')
        h=RotatingFileHandler(log,maxBytes=1024,backupCount=3,encoding='utf-8');main.LOG.addHandler(h)
        self.addCleanup(h.close);self.addCleanup(main.LOG.removeHandler,h)
        main.LOG.warning('before clear')
        self.assertIn('before clear',self.get('/api/logs').json()['text'])
        self.assertEqual(self.post('/api/logs/clear',{}).status_code,400)
        self.assertTrue(backup.exists())
        r=self.post('/api/logs/clear',{'confirm':True});self.assertEqual(r.status_code,200);self.assertEqual(r.json()['removed_backups'],1)
        self.assertEqual(self.get('/api/logs').json()['text'],'');self.assertFalse(backup.exists())
        self.assertEqual(state.read_text(),'keep state');self.assertTrue((p/'other.log').exists())
        main.LOG.warning('after clear');self.assertEqual(log.read_text(),'after clear\n')
    def test_clear_requires_auth(self):
        import requests
        self.assertEqual(requests.post(self.url+'/api/logs/clear',json={'confirm':True},headers=self.headers,timeout=5).status_code,401)
        self.assertEqual(requests.post(self.url+'/api/logs/clear',json={'confirm':True},auth=self.auth,timeout=5).status_code,403)

# Avoid rerunning inherited tests and imported test class in discovery.
for name in list(vars(WebTests)):
    if name.startswith('test_'): setattr(EndpointTests,name,None)
del WebTests
