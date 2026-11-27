import json
from unittest.mock import patch
from test_connections import response
from webui import Console
import main
import unittest
import tempfile
from pathlib import Path

class Discovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.console = Console(Path(__file__).resolve().parents[1]/'config.yaml', self.tmp.name)
    def obj(self, mode='repos', **kwargs):
        return dict(mode=mode, credentials={'github':{'token':'draft-secret'}}, **kwargs)
    @patch('main.requests.Session')
    def test_list_pagination_and_no_save(self, session):
        ses=session.return_value
        def repo(i): return {'owner':{'login':'org'},'name':f'repo{i:03}','default_branch':'dev','private':True,'archived':False}
        ses.get.side_effect=[response(200,{'login':'alice'}),response(200,[repo(i) for i in range(100)]),response(200,[repo(100)])]
        result=self.console.github_discover(self.obj())
        self.assertEqual(result['login'],'alice'); self.assertEqual(len(result['repositories']),101)
        self.assertEqual(ses.get.call_args_list[-1].kwargs['params']['page'],2)
        self.assertFalse(self.console.managed.exists()); self.assertNotIn('draft-secret',json.dumps(result))
        ses.put.assert_not_called(); ses.post.assert_not_called()
        self.assertEqual(ses.headers.update.call_args.args[0]['Authorization'],'Bearer draft-secret')
    @patch('main.requests.Session')
    def test_branches(self, session):
        ses=session.return_value; ses.get.return_value=response(200,[{'name':'release/v1','protected':True}])
        self.assertEqual(self.console.github_discover(self.obj('branches',owner='org',repo='name'))['branches'],[{'name':'release/v1','protected':True}])
        self.assertEqual(ses.get.call_args.args[0],'https://api.github.com/repos/org/name/branches')
        ses.put.assert_not_called()
    @patch('main.requests.Session')
    def test_failure_no_secret(self, session):
        session.return_value.get.return_value=response(401,{'message':'draft-secret'})
        with self.assertRaisesRegex(main.SyncError,'HTTP 401') as exc: self.console.github_discover(self.obj())
        self.assertNotIn('draft-secret',str(exc.exception))
    @patch('main.requests.Session')
    def test_invalid_target(self, session):
        with self.assertRaises(main.SyncError): self.console.github_discover(self.obj('branches',owner='../a',repo='b'))
        session.return_value.get.assert_not_called()
    @patch.dict('os.environ',{'GITHUB_TOKEN':'fallback-token'})
    @patch('main.requests.Session')
    def test_existing_token(self, session):
        ses=session.return_value; ses.get.side_effect=[response(200,{'login':'alice'}),response(200,[])]
        self.console.github_discover({'mode':'repos'})
        self.assertEqual(ses.headers.update.call_args.args[0]['Authorization'],'Bearer fallback-token')
