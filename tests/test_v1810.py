import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import yaml
import main
import webui
import profiles

ROOT = Path(__file__).resolve().parents[1]

class V1810(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.seed = Path(self.tmp.name) / 'config.yaml'
        self.cfg = yaml.safe_load((ROOT / 'config.yaml').read_text())
        self.cfg['github']['token'] = 'default-token'
        self.cfg['profiles'] = {'github': {'other': {'label':'旧组', 'token':'old-token','owner':'foo','repo':'bar','branch':'main'}}}
        self.seed.write_text(yaml.safe_dump(self.cfg))
        self.console = webui.Console(self.seed,self.tmp.name)

    def test_save_existing_group_token_only(self):
        before = self.console.config()
        after = self.console.save_token({'revision':before['revision'], 'profile_id':'other','token':' other-token ', 'label':'不应保存的名称'})
        self.assertEqual(before['config'],after['config'])
        vals = self.console.credentials({'revision':after['revision']})['credentials']
        self.assertEqual(vals['github']['token'],'default-token')
        self.assertEqual(vals['github:other']['token'],'other-token')
        self.assertNotIn('other-token',str(after))
        with self.assertRaises(main.SyncError):
            self.console.save_token({'revision':before['revision'],'profile_id':'other','token':'stale'})

    def test_new_group_token_before_repository_selection(self):
        before = self.console.config()
        after = self.console.save_token({'revision':before['revision'],'profile_id':'pnew','token':'new-token','label':'新组','repo':'should-not-save'})
        self.assertEqual(after['config']['profiles']['github']['pnew'],{'label':'新组'})
        self.assertEqual(after['config']['github'],before['config']['github'])
        _,stored = self.console.scoped_request({'profile_id':'pnew'},'github')
        self.assertEqual(stored['github']['token'],'new-token')
        checked = main.load_config(self.console.path(),allow_no_tasks=True)
        self.assertEqual(profiles.get(checked,'github','pnew')['token'],'new-token')

    def test_group_name_does_not_change_task_key(self):
        cfg = main.load_config(self.seed,allow_no_tasks=True)
        task = cfg['tasks'][0]
        orig = main.task_key(task,cfg)
        cfg['webdav']['label']='NAS';cfg['github']['label']='我的仓库'
        self.assertEqual(main.task_key(task,cfg),orig)
        custom=dict(task,github_profile='other');key=main.task_key(custom,cfg)
        cfg['profiles']['github']['other']['label']='改名'
        self.assertEqual(main.task_key(custom,cfg),key)

    def test_unsaved_extra_group_status_never_inherits_environment(self):
        with patch.dict(os.environ,{'GITHUB_TOKEN':'env-token'}):
            cfg={'github':{},'webdav':{},'profiles':{'github':{'new':{}}}}
            status=webui.credential_status(cfg)
            self.assertEqual(status['github']['token'],'env')
            self.assertEqual(status['github:new']['token'],'unset')

    def test_invalid_group_id_rejected(self):
        before=self.console.config()
        with self.assertRaises(main.SyncError):
            self.console.save_token({'revision':before['revision'],'profile_id':'../bad','token':'new-token'})
        self.assertEqual(self.console.config(),before)
