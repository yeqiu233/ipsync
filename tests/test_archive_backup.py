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

    def test_compression_failure_never_uploads_partial_archive(self):
        def broken(storage,items,out,report,options):
            out.write(b'partial archive');raise OSError('compression failed')
        with patch.object(backup,'make_archive',side_effect=broken):
            with self.assertRaises(Exception):self.run_backup()
        self.assertFalse(list(self.b.locate('backups').glob('*.zip')))

    def test_direct_upload_without_extra_verification(self):
        import hashlib
        with patch.object(backup,'verify_archive',side_effect=AssertionError('archive validation')), patch.object(backup,'quick_archive_check',side_effect=AssertionError('quick validation')), patch.object(backup,'archive_hashes',side_effect=AssertionError('second hash pass')), patch.object(backup,'target_digest',side_effect=AssertionError('download verification')):
            self.run_backup()
        record=self.job['archive_history'][-1]['files'][0]
        raw=self.b.locate(record['path']).read_bytes()
        self.assertEqual(record['verification'],'submitted')
        self.assertEqual(record['digest'],hashlib.sha256(raw).hexdigest())

    def test_large_file_and_empty_directory(self):
        self.a.locate('source/empty').mkdir()
        with self.a.locate('source/large.bin').open('wb') as f:f.truncate(129*1024*1024)
        self.run_backup()
        result=next(self.b.locate('backups').glob('*.zip'))
        with zipfile.ZipFile(result) as z:
            self.assertEqual(z.getinfo('source/large.bin').file_size,129*1024*1024)
            self.assertIn('source/empty/',z.namelist())
            self.assertIsNone(z.testzip())

    def test_retention_and_no_unchanged_skip(self):
        self.job['archive_options'].update(keep_count=1,skip_unchanged=True)
        unrelated=self.b.locate('backups/unrelated.zip');unrelated.write_bytes(b'not owned')
        self.run_backup()
        first=next(self.b.locate('backups').glob('backup-*.zip'))
        self.run_backup()
        self.assertFalse(first.exists())
        current=next(self.b.locate('backups').glob('backup-*.zip'))
        self.assertEqual(len(list(self.b.locate('backups').glob('backup-*.zip'))),1)
        self.a.locate('source/one.txt').write_bytes(b'changed')
        self.run_backup()
        self.assertFalse(current.exists())
        self.assertEqual(unrelated.read_bytes(),b'not owned')
        self.assertEqual(len(list(self.b.locate('backups').glob('backup-*.zip'))),1)

    def test_separate_restarts_after_failure(self):
        self.a.locate('source/two.txt').write_bytes(b'two')
        self.job.update(archive_mode='separate',b={'path':'backups'},selections=[{'path':'source/one.txt','directory':False},{'path':'source/two.txt','directory':False}])
        real=backup.upload
        def fail_second(storage,p,*args,**kw):
            if p.endswith('/two.txt.zip'):raise OSError('simulated')
            return real(storage,p,*args,**kw)
        with patch.object(backup,'upload',side_effect=fail_second):
            with self.assertRaises(Exception):self.run_backup()
        first=next(self.b.locate('backups').glob('*/one.txt.zip'))
        before=first.stat().st_mtime_ns
        self.run_backup()
        self.assertEqual(first.stat().st_mtime_ns,before)
        self.assertFalse(first.with_name('two.txt.zip').exists())
        self.assertEqual(len(list(self.b.locate('backups').iterdir())),2)
        self.assertEqual(len(list(self.b.locate('backups').glob('*/two.txt.zip'))),1)

    def test_separate_cancel_never_continues_to_later_items(self):
        for name in ('two.txt','three.txt'):self.a.locate('source/'+name).write_text(name)
        self.job.update(archive_mode='separate',b={'path':'backups'},selections=[{'path':'source/'+name,'directory':False} for name in ('one.txt','two.txt','three.txt')])
        cancel=threading.Event()
        real=backup.upload
        def stop_second(storage,p,*args,**kw):
            if p.endswith('/two.txt.zip'):
                cancel.set();backup.fail('stopped')
            return real(storage,p,*args,**kw)
        draft=copy.deepcopy(self.job);draft['_stop']=cancel.is_set
        with patch.object(backup,'upload',side_effect=stop_second):
            with self.assertRaisesRegex(Exception,'暂停或取消'):backup.execute(self.manager,draft,self.a,self.b)
        self.assertTrue(list(self.b.locate('backups').glob('*/one.txt.zip')))
        self.assertFalse(list(self.b.locate('backups').glob('*/three.txt.zip')))
        self.assertFalse(self.job['archive_history'][-1]['complete'])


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

    def test_legacy_prechecks_and_resume_disabled(self):
        job={'mode':'archive','a':{'path':'source'},'b':{'path':'backup.tar.gz'},'archive_options':{'fast_check':True,'stable_seconds':86400,'skip_unchanged':True}}
        job['archive_sentinels']={'source:0':'legacy-marker'}
        previous=backup.config_key(job)
        pending={'complete':False,'config_key':previous,'spools':{'1':{'digest':'test','size':1}}}
        job['archive_history']=[pending]
        self.assertTrue(backup.retire_prechecks(job))
        self.assertNotIn('archive_sentinels',job)
        for key in ('fast_check','stable_seconds','skip_unchanged'):
            self.assertNotIn(key,job['archive_options'])
        self.assertNotEqual(pending['config_key'],backup.config_key(job))
        self.assertFalse(job['archive_options']['resume_upload'])
        self.assertEqual(job['archive_options']['verification_mode'],'direct')
        self.assertEqual(pending['spools'],{'1':{'digest':'test','size':1}})
        self.assertFalse(backup.retire_prechecks(job))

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


class ResumeMultiTargetTests(unittest.TestCase):
    def test_sftp_resumes_at_verified_offset(self):
        import io
        from types import SimpleNamespace
        from contextlib import contextmanager
        data=bytearray(b'abc')
        writes=[]
        class Connection:
            def lstat(self,path):return SimpleNamespace(st_size=len(data))
            @contextmanager
            def open(self,path,mode):
                f=io.BytesIO(bytes(data))
                yield f
                if mode=='r+b':
                    writes.append(f.getvalue())
                    data[:]=f.getvalue()
        class Remote:
            conn=Connection()
            def verify(self,*args,**kwargs):return True
            def occupied(self,p):return True
            def absolute(self,p):return p
        stream=io.BytesIO(b'abcdef')
        reader=backup.ProgressReader(stream,lambda *a:None,6)
        backup.resume_sftp(Remote(),'backup/.part',stream,reader,6,lambda *a:None)
        self.assertEqual(bytes(data),b'abcdef')
        self.assertEqual(reader.sent,3)
        self.assertEqual(writes,[b'abcdef'])

    def test_sftp_rejects_wrong_prefix(self):
        import io
        from types import SimpleNamespace
        class Connection:
            def lstat(self,path):return SimpleNamespace(st_size=3)
            def open(self,path,mode):
                if mode!='rb':raise AssertionError('must not overwrite unverified bytes')
                return io.BytesIO(b'bad')
        class Remote:
            conn=Connection()
            def verify(self,*args,**kwargs):return True
            def occupied(self,p):return True
            def absolute(self,p):return p
        stream=io.BytesIO(b'abcdef')
        reader=backup.ProgressReader(stream,lambda *a:None,6)
        with self.assertRaises(Exception):
            backup.resume_sftp(Remote(),'backup/.part',stream,reader,6,lambda *a:None)

    def test_multi_target_requires_all_verified(self):
        import io
        import hashlib
        with tempfile.TemporaryDirectory() as root:
            a=unified.Local(Path(root),'local-tables')
            b=unified.Local(Path(root),'unified-files')
            storage=backup.MultiTarget([(a,'backup'),(b,'backup')],True,'.zip')
            stream=io.BytesIO(b'archive bytes');digest=hashlib.sha256(stream.getvalue()).hexdigest()
            report=lambda *args:None
            self.assertEqual(backup.upload(storage,'backup/a.zip',stream,digest,'timestamp',report),'uploaded')
            self.assertEqual(a.locate('backup/a.zip').read_bytes(),b.locate('backup/a.zip').read_bytes())
            b.locate('backup/a.zip').write_bytes(b'conflict')
            self.assertIsNone(backup.target_digest(storage,'backup/a.zip'))
            with self.assertRaises(Exception):
                backup.upload(storage,'backup/a.zip',stream,digest,'skip',report)

    def test_multi_target_continues_after_first_failure(self):
        import io
        import hashlib
        with tempfile.TemporaryDirectory() as root:
            a=unified.Local(Path(root),'local-tables')
            b=unified.Local(Path(root),'unified-files')
            a._archive_offline=True
            storage=backup.MultiTarget([(a,'backup'),(b,'backup')],True,'.zip')
            body=io.BytesIO(b'archive');digest=hashlib.sha256(body.getvalue()).hexdigest()
            with self.assertRaises(Exception):backup.upload(storage,'backup/a.zip',body,digest,'timestamp',lambda *a:None)
            self.assertEqual(b.locate('backup/a.zip').read_bytes(),b'archive')

    def test_retention_preserves_unowned_target(self):
        import hashlib
        with tempfile.TemporaryDirectory() as root:
            a=unified.Local(Path(root),'local-tables')
            b=unified.Local(Path(root),'unified-files')
            for dest in (a,b):
                dest.locate('backup').mkdir()
                dest.locate('backup/a.zip').write_bytes(b'archive')
            storage=backup.MultiTarget([(a,'backup'),(b,'backup')],True,'.zip')
            digest=hashlib.sha256(b'archive').hexdigest()
            self.assertTrue(backup.delete_owned(storage,'backup/a.zip',digest,[0]))
            self.assertFalse(a.locate('backup/a.zip').exists())
            self.assertTrue(b.locate('backup/a.zip').exists())

    def test_spool_survives_interruption(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            manager=SimpleNamespace(console=SimpleNamespace(data=Path(root)))
            job={'id':'a'*20};run={'stamp':'test-run'}
            with backup.backup_spool(manager,job,run,1,True) as (stream,path):
                stream.write(b'archive')
            with backup.backup_spool(manager,job,run,1,True) as (stream,path):
                self.assertEqual(stream.read(),b'archive')
            backup.remove_spool(path)
            self.assertFalse(path.exists())


class ParallelArchiveTests(unittest.TestCase):
    def test_parallel_requires_disjoint_vps_endpoints(self):
        manager=unified.Manager.__new__(unified.Manager)
        manager.endpoint_location=lambda e:((e['service'],e['profile_id']),e['path'])
        def job(host,target):
            return {'mode':'archive','a':{'service':'server','profile_id':host,'path':'data'},'b':{'service':'webdav','profile_id':'cloud','path':target}}
        one=job('vps1','backup/one');two=job('vps2','backup/two')
        self.assertTrue(manager.parallel_safe(one,two))
        self.assertFalse(manager.parallel_safe(one,job('vps1','backup/two')))
        self.assertFalse(manager.parallel_safe(one,job('vps2','backup/one/child')))
        two['extra_targets']=[{'service':'webdav','profile_id':'cloud','path':'backup/one'}]
        self.assertFalse(manager.parallel_safe(one,two))

    def test_multi_target_failure_never_reaches_cleanup(self):
        import io
        import hashlib
        class Destination:
            kind='local'
        targets=backup.MultiTarget([(Destination(),'one'),(Destination(),'two')],True,'.tar.gz')
        stream=io.BytesIO(b'backup');digest=hashlib.sha256(b'backup').hexdigest()
        # Inject a transport failure on the second individual upload; the
        # composite operation must propagate it rather than report success.
        original=backup.upload
        def transport(storage,*args,**kwargs):
            if storage is targets:return original(storage,*args,**kwargs)
            if storage is targets.targets[1][0]:raise OSError('simulated disconnect')
            return 'uploaded'
        with patch.object(backup,'upload',side_effect=transport):
            with patch.object(backup,'target_digest',return_value=digest):
                with self.assertRaises(OSError):backup.upload(targets,'one/backup.tar.gz',stream,digest,'timestamp',lambda *a:None)

if __name__=='__main__':unittest.main()
