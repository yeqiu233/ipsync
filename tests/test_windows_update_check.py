"""Offline tests for Windows update discovery and portable-package compatibility."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]

class WindowsUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        spec=importlib.util.spec_from_file_location('windows_host_test',ROOT/'windows'/'host.py')
        self.host=importlib.util.module_from_spec(spec)
        with patch.object(sys,'argv',['host.py',self.tmp.name]):
            spec.loader.exec_module(self.host)
        self.addCleanup(self.host.LOG.close)

    class Response:
        def __init__(self,data):self.data=data
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def iter_content(self,size):yield self.data

    def test_rate_limit_falls_back_to_public_commit_feed(self):
        sha='a'*40
        atom=f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>tag:github.com,2008:Grit::Commit/{sha}</id></entry></feed>'.encode()
        with patch.object(self.host,'github',side_effect=self.host.UpdateHttpError('off',429,'60')), patch.object(self.host,'update_get',return_value=self.Response(atom)) as fallback:
            self.assertEqual(self.host.commit_sha(),sha)
            url,headers=fallback.call_args.args
            self.assertIn('commits/main.atom',url)
            self.assertNotIn('Authorization',headers)

    def test_invalid_token_does_not_trigger_public_fallback(self):
        with patch.object(self.host,'github',side_effect=self.host.UpdateHttpError('off',401)),patch.object(self.host,'update_get') as fallback:
            with self.assertRaisesRegex(RuntimeError,'令牌无效'):self.host.commit_sha()
            fallback.assert_not_called()

    def test_codeload_uses_immutable_commit(self):
        sha='b'*40
        data=io.BytesIO()
        with zipfile.ZipFile(data,'w') as z:z.writestr('ipsync-'+sha+'/version.json','{}')
        with patch.object(self.host,'update_get',return_value=self.Response(data.getvalue())) as get,patch.object(self.host,'github') as api:
            with self.host.archive(sha) as z:self.assertEqual(z.read(self.host.member(z,'version.json')),b'{}')
            self.assertTrue(get.call_args.args[0].endswith('/'+sha))
            api.assert_not_called()

    def test_new_launcher_returns_full_package_required(self):
        sha='c'*40
        data=io.BytesIO()
        with zipfile.ZipFile(data,'w') as z:
            z.writestr('ipsync/version.json',json.dumps({'version':'1.13.67','channel':'stable','updater_protocol':1}))
            z.writestr('ipsync/app/webui.py',"server_version = 'SyncConsole/1.13.67'")
        with patch.object(self.host,'commit_sha',return_value=sha),patch.object(self.host,'archive',side_effect=lambda _:zipfile.ZipFile(io.BytesIO(data.getvalue()))),patch.object(self.host,'version',return_value='1.13.66'):
            self.assertEqual(self.host.check(),(sha,'1.13.67','requirements.txt'))

if __name__=='__main__':unittest.main()
