import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from contextlib import contextmanager
import io
import base64
import main
from webui import Console

ROOT = Path(__file__).resolve().parents[1]

def response(code, body=None, raw=b''):
    r = Mock(status_code=code)
    r.__enter__ = Mock(return_value=r)
    r.__exit__ = Mock(return_value=False)
    r.json.return_value = body
    r.raw.read.return_value = raw
    r.iter_content.return_value = iter([raw])
    return r

class Connections(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.console = Console(ROOT/'config.yaml',Path(temp.name))
        self.env = patch.dict(os.environ, {'WEBDAV_USERNAME':'envuser','WEBDAV_PASSWORD':'envpass','GITHUB_TOKEN':'envtoken'})
        self.env.start(); self.addCleanup(self.env.stop)
    def draft(self):
        obj = self.console.config()
        obj['config']['tasks'][0]['source']='x.csv'
        return obj
    def test_save_hide_preserve_reset(self):
        obj=self.draft(); obj['credentials']={'webdav':{'username':'webuser','password':'webpass'},'github':{'token':'webtoken'}}
        result=self.console.save(obj)
        self.assertNotIn('webpass',json.dumps(result));self.assertNotIn('webtoken',json.dumps(result));self.assertNotIn('webuser',json.dumps(result))
        self.assertEqual(result['credential_status']['github']['token'],'web')
        self.assertEqual(stat.S_IMODE(self.console.managed.stat().st_mode),0o600)
        cfg=main.load_config(self.console.managed);self.assertEqual(main.WebDAV(cfg['webdav']).session.auth,('webuser','webpass'))
        self.assertEqual(main.GitHub(cfg['github']).session.headers['Authorization'],'Bearer webtoken')
        saved=self.console.save(result);self.assertEqual(main.load_config(self.console.managed)['github']['token'],'webtoken')
        saved['credentials']={'github':{'token':None},'webdav':{'username':'','password':''}}
        result=self.console.save(saved);cfg=main.load_config(self.console.managed)
        self.assertEqual(main.GitHub(cfg['github']).session.headers['Authorization'],'Bearer envtoken')
        self.assertIsNone(main.WebDAV(cfg['webdav']).session.auth)
    @patch('main.requests.Session')
    def test_webdav_unsaved_read(self, session):
        ses=session.return_value
        ses.request.return_value=response(207,raw=b'<multistatus xmlns="DAV:"><response><propstat><status>HTTP/1.1 200 OK</status></propstat></response></multistatus>')
        ses.get.return_value=response(200,raw=b'ip\n1.1.1.1\n')
        obj=self.draft();obj.update(service='webdav',credentials={'webdav':{'username':'draft','password':'draftpass'}})
        result=self.console.test_connection(obj)
        self.assertTrue(result['ok'],result);self.assertEqual(ses.auth,('draft','draftpass'));self.assertFalse(self.console.managed.exists());ses.put.assert_not_called()
    @patch('main.requests.Session')
    def test_webdav_bad_credentials(self, session):
        ses=session.return_value;ses.request.return_value=response(401);ses.get.return_value=response(401)
        obj=self.draft();obj['service']='webdav';result=self.console.test_connection(obj)
        self.assertFalse(result['ok']);self.assertIn('401',json.dumps(result));self.assertFalse(self.console.managed.exists())
    @patch('main.requests.Session')
    def test_github_read_only(self, session):
        ses=session.return_value;ses.get.side_effect=[response(200,{'permissions':{'push':True}}),response(200,{}),response(200,{'type':'file','encoding':'base64','sha':'a','size':8,'content':base64.b64encode(b'1.1.1.1\n').decode()})]
        obj=self.draft();obj.update(service='github',credentials={'github':{'token':'draft-token'}})
        result=self.console.test_connection(obj)
        self.assertTrue(result['ok'],result);self.assertEqual(result['checks'][-1]['state'],'warn');self.assertNotIn('draft-token',json.dumps(result));ses.put.assert_not_called();self.assertFalse(self.console.managed.exists())
        self.assertEqual(ses.headers.update.call_args[0][0]['Authorization'],'Bearer draft-token')
    @patch('main.requests.Session')
    def test_github_missing_branch(self, session):
        session.return_value.get.side_effect=[response(200,{}),response(404)]
        obj=self.draft();obj['service']='github';result=self.console.test_connection(obj)
        self.assertFalse(result['ok']);self.assertIn('404',json.dumps(result))
