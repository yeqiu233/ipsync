import unittest
from types import SimpleNamespace
import main as core
import storage_manager as sm


class FileLimitTests(unittest.TestCase):
    def test_no_fixed_workspace_limit(self):
        for service in ('server','webdav','github'):
            self.assertEqual(sm.limit_for(service,{}),float('inf'))
        self.assertEqual(core.github_file_limit({'max_file_bytes':1000000}),float('inf'))
        self.assertEqual(core.github_file_limit({'max_file_bytes':0}),float('inf'))
        self.assertEqual(core.webdav_download_limit({'max_download_gb':0}),float('inf'))
        self.assertEqual(core.webdav_download_limit({'max_download_gb':5}),5*1024**3)

    def test_disk_download_over_old_100_mib_limit(self):
        chunk=b'x'*(1024*1024)
        def stream_read(path,write):
            for _ in range(101):write(chunk)
        storage=SimpleNamespace(kind='server',remote=SimpleNamespace(stream_read=stream_read))
        payload=sm.download_payload(storage,'large.bin')
        try:
            self.assertEqual(payload.size,101*len(chunk))
            self.assertEqual(payload.file.read(3),b'xxx')
        finally:payload.close()
        with self.assertRaises(core.SyncError):
            sm.download_payload(storage,'large.bin',limit=100*len(chunk))

    def test_memory_check_depends_on_available_resources(self):
        core.check_file_memory(200*1024**2,multiplier=3,available=1024**3)
        with self.assertRaises(core.SyncError):
            core.check_file_memory(200*1024**2,multiplier=3,available=512*1024**2)
