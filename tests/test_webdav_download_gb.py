import tempfile
import unittest
from pathlib import Path

import main as core
import table_sync as tables


class WebDAVDownloadLimitTests(unittest.TestCase):
    def test_default_and_migration(self):
        for settings, expected in [({}, 5), ({'max_download_mb': 30}, 5),
                                   ({'max_download_mb': 2048}, 2),
                                   ({'max_download_mb': 1025}, 2),
                                   ({'max_download_mb': 0}, 0)]:
            core.normalize_webdav_limit(settings)
            self.assertEqual(settings, {'max_download_gb': expected})

    def test_integer_and_unlimited(self):
        self.assertEqual(core.webdav_download_limit({'max_download_gb': 5}), 5 * 1024 ** 3)
        self.assertEqual(core.webdav_download_limit({'max_download_gb': 0}), float('inf'))
        for value in (-1, 1.5, 5.0, True, '5', None):
            with self.assertRaises(core.SyncError):
                core.webdav_download_limit({'max_download_gb': value})

    def test_local_reader_unlimited_and_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.xlsx'
            path.write_bytes(b'12345')
            self.assertEqual(tables.local_read(path, {}, float('inf')), b'12345')
            self.assertEqual(tables.local_read(path, {}, 5), b'12345')
            with self.assertRaises(core.SyncError):
                tables.local_read(path, {}, 4)


if __name__ == '__main__':
    unittest.main()
