"""Offline regression tests: python -m unittest discover -s tests -p test_archive_backup.py."""
import copy
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import archive_backup as backup
import unified_sync as unified

class Manager:
    def __init__(self,job):
        self.jobs={job['id']:job}
        self.lock=threading.RLock()
    def persist(self):pass
    def same(self,a,b,ae,be):return unified.Manager.same(self,a,b,ae,be)

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        data=Path(self.temp.name)
        self.a=unified.Local(data,'local-tables')
        self.b=unified.Local(data,'unified-files')
        self.a.locate('source').mkdir()
        self.a.locate('source/one.txt').write_bytes(b'one')
        self.b.locate('backups').mkdir()
        self.job={'id':'test','mode':'archive','a':{'path':'source'},'b':{'path':'backups/backup.zip'},'directory':True,'archive_mode':'merge','archive_options':{'policy':'timestamp','retries':0}}
        self.manager=Manager(self.job)

    def run_backup(self):
        return backup.execute(self.manager,copy.deepcopy(self.job),self.a,self.b)

    def test_large_file_and_empty_directory(self):
        self.a.locate('source/empty').mkdir()
        with self.a.locate('source/large.bin').open('wb') as f:f.truncate(129*1024*1024)
        self.run_backup()
        result=next(self.b.locate('backups').glob('*.zip'))
        with zipfile.ZipFile(result) as z:
            self.assertEqual(z.getinfo('source/large.bin').file_size,129*1024*1024)
            self.assertIn('source/empty/',z.namelist())
            self.assertIsNone(z.testzip())

    def test_retention_and_skip_unchanged(self):
        self.job['archive_options'].update(keep_count=1,skip_unchanged=True)
        unrelated=self.b.locate('backups/unrelated.zip');unrelated.write_bytes(b'not owned')
        self.run_backup()
        first=next(self.b.locate('backups').glob('backup-*.zip'))
        self.run_backup()
        self.assertTrue(first.exists())
        self.assertEqual(len(list(self.b.locate('backups').glob('backup-*.zip'))),1)
        self.a.locate('source/one.txt').write_bytes(b'changed')
        self.run_backup()
        self.assertFalse(first.exists())
        self.assertEqual(unrelated.read_bytes(),b'not owned')
        self.assertEqual(len(list(self.b.locate('backups').glob('backup-*.zip'))),1)

    def test_separate_resume_after_failure(self):
        self.a.locate('source/two.txt').write_bytes(b'two')
        self.job.update(archive_mode='separate',b={'path':'backups'},selections=[{'path':'source/one.txt','directory':False},{'path':'source/two.txt','directory':False}])
        real=backup.upload
        def fail_second(storage,p,*args):
            if p.endswith('/two.txt.zip'):raise OSError('simulated')
            return real(storage,p,*args)
        with patch.object(backup,'upload',side_effect=fail_second):
            with self.assertRaises(Exception):self.run_backup()
        first=next(self.b.locate('backups').glob('*/one.txt.zip'))
        before=first.stat().st_mtime_ns
        self.run_backup()
        self.assertEqual(first.stat().st_mtime_ns,before)
        self.assertTrue(first.with_name('two.txt.zip').exists())
        self.assertEqual(len(list(self.b.locate('backups').iterdir())),1)


class SourceCleanupTests(unittest.TestCase):
    def test_only_matching_archived_regular_files_are_removed(self):
        import io
        import tarfile
        class Remote:
            def __init__(self):
                self.files={'backup/old.sql':b'old','backup/changed.sql':b'new','backup/new.sql':b'new file','backup/link':b'leave'}
            def occupied(self,p):return p in self.files
            def entry_token(self,p):return self.files[p]
            def stream_read(self,p,write):write(self.files[p])
            def remove_entry(self,p):del self.files[p]
        class Storage:
            kind='server'
            remote=Remote()
        storage=Storage()
        spool=io.BytesIO()
        with tarfile.open(fileobj=spool,mode='w:gz') as archive:
            for name,raw in [('old.sql',b'old'),('changed.sql',b'old content')]:
                member=tarfile.TarInfo('./backup/'+name);member.size=len(raw)
                archive.addfile(member,io.BytesIO(raw))
            member=tarfile.TarInfo('./backup/link');member.type=tarfile.SYMTYPE;member.linkname='old.sql'
            archive.addfile(member)
        result=backup.cleanup_source(storage,[{'path':'backup','directory':True}],spool,lambda *args,**kwargs:None)
        self.assertEqual(result,(1,2))
        self.assertEqual(storage.remote.files,{'backup/changed.sql':b'new','backup/new.sql':b'new file','backup/link':b'leave'})

    def test_invalid_archive_path_prevents_all_deletion(self):
        import io
        import tarfile
        class Storage:
            kind='server'
            remote=None
        spool=io.BytesIO()
        with tarfile.open(fileobj=spool,mode='w:gz') as archive:
            member=tarfile.TarInfo('backup/../../outside');member.size=1
            archive.addfile(member,io.BytesIO(b'x'))
        with self.assertRaises(Exception):
            backup.cleanup_source(Storage(),[{'path':'backup','directory':True}],spool,lambda *args,**kwargs:None)


class AdvancedArchiveTests(unittest.TestCase):
    def test_smart_mode_preserves_original_archive_name(self):
        options={'file_mode':'smart'}
        self.assertTrue(backup.direct_file([{'path':'backup/db.sql.gz','directory':False}],options,True))
        self.assertFalse(backup.direct_file([{'path':'backup','directory':True}],options,True))
        self.assertFalse(backup.direct_file([{'path':'backup/db.sql.gz','directory':False}],options,False))
        self.assertFalse(backup.direct_file([{'path':'backup/db.sql','directory':False}],options,True))

    def test_exclusion_patterns(self):
        self.assertTrue(backup.excluded('app/logs',['logs']))
        self.assertTrue(backup.excluded('app/test.log',['*.log']))
        self.assertFalse(backup.excluded('app/config.yaml',['*.log','logs']))

    def test_source_stability_rejects_recent_file(self):
        import time
        class Remote:
            def entry_token(self,p,directory=False):return 'token'
        class Storage:
            kind='server'
            remote=Remote()
        rows=[('db.sql','db.sql',{'directory':False,'modified':time.time(),'size':100})]
        with patch.object(backup,'walk',return_value=iter(rows)):
            with self.assertRaises(backup.SourceNotStable):
                backup.scan_source(Storage(),[],{'stable_seconds':60})

    def test_direct_cleanup_uses_raw_file_digest(self):
        import io
        class Remote:
            def __init__(self):self.files={'backup/db.sql.gz':b'compressed backup'}
            def occupied(self,p):return p in self.files
            def entry_token(self,p):return self.files[p]
            def stream_read(self,p,write):write(self.files[p])
            def remove_entry(self,p):del self.files[p]
        class Storage:
            kind='server'
            remote=Remote()
        storage=Storage()
        source=[{'path':'backup/db.sql.gz','directory':False}]
        result=backup.cleanup_source(storage,source,io.BytesIO(b'compressed backup'),lambda *args,**kwargs:None,direct=True)
        self.assertEqual(result,(1,0))
        self.assertFalse(storage.remote.files)

    def test_space_reservation(self):
        with patch.object(backup.shutil,'disk_usage',return_value=type('Usage',(),{'free':10})()):
            with self.assertRaises(Exception):backup.check_space(11)

if __name__=='__main__':unittest.main()
