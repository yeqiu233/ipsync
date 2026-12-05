"""Restore tests with a local filesystem stand-in for the SFTP connection."""
import hashlib
import io
import os
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import archive_restore as restore

class Connection:
    def mkdir(self,p,mode=0o777):os.mkdir(p,mode)
    def open(self,p,mode):return open(p,'xb' if mode=='wx' else mode)
    def lstat(self,p):return os.lstat(p)
    def utime(self,p,times):os.utime(p,times)
    def chmod(self,p,mode):os.chmod(p,mode)
    def symlink(self,target,p):os.symlink(target,p)
    def readlink(self,p):return os.readlink(p)

class Remote:
    def __init__(self,root):self.root=Path(root);self.conn=Connection()
    def absolute(self,p):return str(self.root/p)
    def verify(self,p,directory=False):
        q=self.root/p
        if directory and not q.is_dir():raise OSError('missing directory')
        return True
    def occupied(self,p):return os.path.lexists(self.root/p)
    def rename_entry(self,p,target,directory=False):
        if self.occupied(target):raise OSError('collision')
        os.rename(self.root/p,self.root/target)

def tar_bytes(name='app/data.txt',data=b'backup',link=None):
    f=io.BytesIO()
    with tarfile.open(fileobj=f,mode='w:gz') as archive:
        info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o640
        archive.addfile(info,io.BytesIO(data))
        if link is not None:
            info=tarfile.TarInfo('app/link');info.type=tarfile.SYMTYPE;info.linkname=link
            archive.addfile(info)
    f.seek(0);return f

class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.remote=Remote(self.root)

    def restore(self,spool,path='new',name='backup.tar.gz',direct=False):
        record={'path':name,'direct':direct,'size':len(spool.getvalue())}
        return restore.restore_archive(self.remote,spool,record,path,lambda *args:None,lambda:False)

    def test_tar_restore_preserves_data_mode_and_internal_link(self):
        result=self.restore(tar_bytes(link='data.txt'))
        self.assertEqual(result['files'],1)
        self.assertEqual((self.root/'new/app/data.txt').read_bytes(),b'backup')
        self.assertEqual((self.root/'new/app/data.txt').stat().st_mode&0o777,0o640)
        self.assertEqual(os.readlink(self.root/'new/app/link'),'data.txt')

    def test_restore_single_root_without_extra_nesting(self):
        spool=tar_bytes()
        result=restore.restore_archive(self.remote,spool,{'path':'backup.tar.gz','size':len(spool.getvalue())},'new',lambda *args:None,lambda:False,True)
        self.assertEqual(result['files'],1)
        self.assertEqual((self.root/'new/data.txt').read_bytes(),b'backup')
        self.assertFalse((self.root/'new/app').exists())

    def test_no_overwrite(self):
        (self.root/'new').mkdir();(self.root/'new/keep').write_bytes(b'keep')
        with self.assertRaises(Exception):self.restore(tar_bytes())
        self.assertEqual((self.root/'new/keep').read_bytes(),b'keep')

    def test_path_traversal_rejected_before_staging(self):
        with self.assertRaises(Exception):self.restore(tar_bytes('../escape'))
        self.assertFalse(list(self.root.iterdir()))

    def test_unsafe_symlink_rejected(self):
        with self.assertRaises(Exception):self.restore(tar_bytes(link='../../escape'))
        self.assertFalse(list(self.root.iterdir()))

    def test_selected_directory_and_local_restore(self):
        import unified_sync as u
        storage=u.Local(self.root,'unified-files')
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:
            z.writestr('app/config.txt',b'config')
            z.writestr('other.txt',b'other')
        result=restore.restore_archive(restore.LocalRestore(storage),f,{'path':'backup.zip','size':len(f.getvalue())},'new',lambda *a:None,lambda:False,selection=['app'])
        self.assertEqual(result['files'],1)
        self.assertEqual(storage.locate('new/app/config.txt').read_bytes(),b'config')
        self.assertFalse(storage.locate('new/other.txt').exists())

    def test_catalog_detects_content_difference(self):
        f=tar_bytes(data=b'old')
        g=tar_bytes(data=b'new')
        record={'path':'backup.tar.gz'}
        self.assertNotEqual(restore.catalog(f,record,True)['app/data.txt']['digest'],restore.catalog(g,record,True)['app/data.txt']['digest'])

    def test_zip_restore(self):
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:z.writestr('app/config.txt',b'config')
        self.restore(f,name='backup.zip')
        self.assertEqual((self.root/'new/app/config.txt').read_bytes(),b'config')

    def test_direct_file_restore(self):
        self.restore(io.BytesIO(b'raw'),name='backup.sql.gz',direct=True)
        self.assertEqual((self.root/'new/backup.sql.gz').read_bytes(),b'raw')

    def test_publish_only_after_verified_content(self):
        from unittest.mock import patch
        with patch.object(restore,'write_verified',side_effect=OSError('network interrupted')):
            with self.assertRaises(Exception):self.restore(tar_bytes())
        self.assertFalse((self.root/'new').exists())

if __name__=='__main__':unittest.main()
