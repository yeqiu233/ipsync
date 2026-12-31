import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import file_workspace as ws

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.console=SimpleNamespace(data=Path(self.tmp.name),stop=threading.Event(),file_write_lock=threading.RLock())
        self.manager=ws.Workspace(self.console)
        self.console.stop.set();self.manager.worker.join(3)
        self.ep={'service':'local','profile_id':'unified-files'}
        self.storage=ws.adapter(self.console,self.ep)
    def run_task(self,kind,**values):
        self.console.stop.clear()
        job=self.manager.handle({'action':'workspace_enqueue','kind':kind,**self.ep,'confirm':True,**values})
        with self.manager.db() as db:
            internal=self.manager.get(job['id'],db);internal['state']='running';self.manager.save(internal,db)
        self.manager.run(internal)
        return self.manager.handle({'action':'workspace_task','id':job['id']})

    def test_transfer_elapsed_active_and_history(self):
        self.assertIsNone(ws.transfer_elapsed({'state':'queued','created':1},now=100))
        self.assertEqual(ws.transfer_elapsed({'state':'receiving','created':10},now=15),5)
        self.assertEqual(ws.transfer_elapsed({'state':'running','started':100,'elapsed_base':4,'elapsed_seconds':6},now=109),13)
        self.assertEqual(ws.transfer_elapsed({'state':'paused','started':100,'elapsed_seconds':13},now=1000),13)
        self.assertEqual(ws.transfer_elapsed({'state':'success','started':100,'ended':113},now=1000),13)
        self.assertEqual(ws.transfer_elapsed({'state':'queued','started':100,'ended':113,'elapsed_seconds':13},now=1000),13)
        self.storage.locate('elapsed.txt').write_bytes(b'abc')
        job=self.run_task('hash',path='elapsed.txt')
        self.assertEqual(job['state'],'success');self.assertFalse(job['rapid'])
        self.assertIsInstance(job['elapsed_seconds'],(int,float))
        self.assertGreaterEqual(job['elapsed_seconds'],0)

    def test_copy_explicit_overwrite_and_stale_conflict(self):
        self.console.stop.clear()
        src=self.storage.locate('source.txt');dst=self.storage.locate('target.txt')
        src.write_bytes(b'new version');dst.write_bytes(b'old version')
        values={'path':'target.txt','source':{**self.ep,'path':'source.txt'},'directory':False}
        snapshot=lambda:self.manager.handle({'action':'workspace_copy_conflict',**self.ep,'path':'target.txt'})
        plan=snapshot()
        denied=self.run_task('copy',**values)
        self.assertEqual(denied['state'],'error',denied)
        self.assertEqual(dst.read_bytes(),b'old version')
        dst.write_bytes(b'changed after confirmation')
        stale=self.run_task('copy',**values,replace=plan)
        self.assertEqual(stale['state'],'error',stale)
        self.assertEqual(dst.read_bytes(),b'changed after confirmation')
        approved=self.run_task('copy',**values,replace=snapshot())
        self.assertEqual(approved['state'],'success',approved)
        self.assertEqual(dst.read_bytes(),b'new version')
        self.assertEqual(src.read_bytes(),b'new version')
        identical=self.run_task('copy',**values,replace=snapshot())
        self.assertEqual(identical['state'],'success',identical)
        with self.assertRaises(ws.core.SyncError):self.manager.new({**self.ep,**values,'directory':True,'replace':snapshot(),'confirm':True},'copy')

    def test_new_copy_reads_source_once_and_keeps_retry_digest(self):
        from unittest.mock import patch
        import unified_stream as stream
        import hashlib
        src=self.storage.locate('source.bin');src.write_bytes(b'content'*10000)
        original=stream.stream;reads=[]
        def count(storage,p,write,stop):
            reads.append(p);return original(storage,p,write,stop)
        with patch.object(stream,'stream',side_effect=count):
            job=self.run_task('copy',path='target.bin',source={**self.ep,'path':'source.bin'},directory=False)
        self.assertEqual(job['state'],'success',job)
        self.assertEqual(reads.count('source.bin'),1)
        self.assertEqual(self.storage.locate('target.bin').read_bytes(),src.read_bytes())
        with self.manager.db() as db:stored=self.manager.get(job['id'],db)
        self.assertEqual(stored['digest'],hashlib.sha256(src.read_bytes()).hexdigest())
        with self.assertRaises(ws.core.SyncError):
            stream.workspace_put(self.storage,'source.bin',self.storage,'invalid.bin',expected_digest='0'*64,job={},stop=lambda:False)
        self.assertFalse(self.storage.locate('invalid.bin').exists())

    def test_verified_move_conflict_policy(self):
        import storage_manager as sm
        self.console.file_workspace=self.manager
        self.console.stop.clear()
        a=self.storage.locate('source.txt');b=self.storage.locate('target.txt')
        a.write_bytes(b'new');b.write_bytes(b'old')
        version=sm.handle(self.console,{**self.ep,'action':'stat','path':'source.txt','netdisk_transfer':True})['version']
        plan=self.manager.handle({'action':'workspace_copy_conflict',**self.ep,'path':'target.txt'})
        obj={**self.ep,'action':'move','path':'source.txt','target':'target.txt','destination':self.ep,'version':version,'confirm':True,'verified_move':True}
        with self.assertRaises(ws.core.SyncError):sm.handle(self.console,obj)
        b.write_bytes(b'changed')
        with self.assertRaises(ws.core.SyncError):sm.handle(self.console,{**obj,'replace':plan})
        self.assertEqual(a.read_bytes(),b'new');self.assertEqual(b.read_bytes(),b'changed')
        plan=self.manager.handle({'action':'workspace_copy_conflict',**self.ep,'path':'target.txt'})
        self.assertTrue(sm.handle(self.console,{**obj,'replace':plan})['ok'])
        self.assertFalse(a.exists());self.assertEqual(b.read_bytes(),b'new')
        a.write_bytes(b'keep me')
        obj['version']=sm.handle(self.console,{**self.ep,'action':'stat','path':'source.txt','netdisk_transfer':True})['version']
        self.assertTrue(sm.handle(self.console,{**obj,'target':'target - 副本.txt'})['ok'])
        self.assertFalse(a.exists());self.assertEqual(b.read_bytes(),b'new')
        self.assertEqual(self.storage.locate('target - 副本.txt').read_bytes(),b'keep me')
        history=self.manager.handle({'action':'workspace_tasks','kind':'move'})
        self.assertEqual(history['total'],4)
        self.assertEqual(history['stats'],{'success':2,'error':2})
        self.assertTrue(all(x['inline'] and x['elapsed_seconds']>=0 for x in history['tasks']))
        self.assertEqual(history['tasks'][0]['path'],'target - 副本.txt')
        self.assertEqual(history['tasks'][0]['source_path'],'source.txt')
        self.assertEqual(self.manager.handle({'action':'workspace_tasks','kind':'copy'})['total'],0)
        failed=next(x for x in history['tasks'] if x['state']=='error')
        for action in ('workspace_retry','workspace_cancel','workspace_pause','workspace_reconcile'):
            with self.assertRaises(ws.core.SyncError):self.manager.handle({'action':action,'id':failed['id'],'confirm':True})

    def test_hash_job_is_read_only_and_returns_all_digests(self):
        import hashlib
        raw=b'abc'*1000000
        self.storage.locate('source.bin').write_bytes(raw)
        task=self.run_task('hash',path='source.bin')
        self.assertEqual(task['state'],'success',task)
        self.assertEqual(task['hashes'],{k:hashlib.new(k,raw).hexdigest() for k in ('md5','sha1','sha256')})
        self.assertEqual(task['done'],len(raw));self.assertEqual(task['total'],len(raw))
        self.assertEqual(self.storage.locate('source.bin').read_bytes(),raw)
        self.assertEqual(self.manager.handle({'action':'workspace_tasks'})['tasks'][0]['hashes'],task['hashes'])

    def test_fast_compress_and_queued_extract(self):
        import zipfile
        raw=b'%PDF-'+b'a'*2000000
        self.storage.locate('source.pdf').write_bytes(raw)
        task=self.run_task('compress',path='source.zip',source_path='source.pdf')
        self.assertEqual(task['state'],'success',task)
        with zipfile.ZipFile(self.storage.locate('source.zip')) as archive:
            self.assertEqual(archive.getinfo('source.pdf').compress_type,zipfile.ZIP_STORED)
            self.assertEqual(archive.read('source.pdf'),raw)
        task=self.run_task('extract',path='out',source_path='source.zip')
        self.assertEqual(task['state'],'success',task)
        self.assertEqual(self.storage.locate('out/source.pdf').read_bytes(),raw)
        task=self.run_task('extract',path='out',source_path='source.zip')
        self.assertEqual(task['state'],'error')
        self.assertEqual(self.storage.locate('out/source.pdf').read_bytes(),raw)

    def test_archive_stages_and_measured_directory_progress(self):
        import archive_backup as backup
        import archive_restore as restore
        import zipfile
        from unittest.mock import patch
        (self.storage.locate('folder')).mkdir()
        self.storage.locate('folder/a.txt').write_bytes(b'a'*(ws.CHUNK+10))
        self.storage.locate('folder/b.txt').write_bytes(b'b'*(ws.CHUNK+20))
        total=2*ws.CHUNK+30
        stages=[];reports=[]
        def current():
            return self.manager.handle({'action':'workspace_tasks'})['tasks'][0]
        make0=backup.make_archive;verify0=backup.verify_archive;upload0=backup.upload
        def make(storage,items,out,report,options):
            stages.append(current()['archive_step'])
            def capture(stage,done=0,maximum=None,*args):
                reports.append((stage,done,maximum))
                report(stage,done,maximum,*args)
            return make0(storage,items,out,capture,options)
        def verify(*args,**kwargs):
            stages.append(current()['archive_step']);return verify0(*args,**kwargs)
        def upload(*args,**kwargs):
            stages.append(current()['archive_step']);return upload0(*args,**kwargs)
        with patch.object(backup,'make_archive',side_effect=make),patch.object(backup,'verify_archive',side_effect=verify),patch.object(backup,'upload',side_effect=upload):
            task=self.run_task('compress',path='folder.zip',source_path='folder',directory=True)
        self.assertEqual(task['state'],'success',task)
        self.assertEqual(task['archive_step'],4);self.assertEqual(stages,[2,3,4])
        self.assertTrue(any(label.startswith('统计压缩文件') for label,_,_ in reports))
        compressed=[(done,maximum) for label,done,maximum in reports if label.startswith('流式压缩')]
        self.assertTrue(any(0<done<total and maximum==total for done,maximum in compressed))
        self.assertEqual(compressed[-1],(total,total))
        with zipfile.ZipFile(self.storage.locate('folder.zip')) as z:
            self.assertEqual(z.read('folder/a.txt'),b'a'*(ws.CHUNK+10))
        read0=ws.read_progress;restore0=restore.restore_archive;stages=[]
        def read(*args,**kwargs):
            stages.append(current()['archive_step']);return read0(*args,**kwargs)
        def extract(*args,**kwargs):
            stages.append(current()['archive_step']);return restore0(*args,**kwargs)
        with patch.object(ws,'read_progress',side_effect=read),patch.object(restore,'restore_archive',side_effect=extract):
            result=self.run_task('extract',path='restored',source_path='folder.zip')
        self.assertEqual(result['state'],'success',result);self.assertEqual(result['archive_step'],4)
        self.assertEqual(stages,[2,4]);self.assertEqual(self.storage.locate('restored/folder/b.txt').read_bytes(),b'b'*(ws.CHUNK+20))

    def test_archive_retry_clears_prior_progress(self):
        job=self.manager.new({**self.ep,'path':'out','source_path':'source.zip','confirm':True},'extract')
        self.assertEqual(job['archive_step'],0)
        with self.manager.db() as db:
            live=self.manager.get(job['id'],db)
            live.update(state='error',archive_step=4,archive_members={'done':2,'total':5},done=50,total=100)
            self.manager.save(live,db)
        result=self.manager.command({'action':'workspace_retry','id':job['id'],'confirm':True})
        self.assertEqual(result['archive_step'],0);self.assertEqual(result['done'],0)
        self.assertNotIn('archive_members',result)

    def test_queued_tar_variants(self):
        import io,tarfile
        raw=b'Hello archive'*1000
        for i,(suffix,mode) in enumerate((('.tar','w'),('.tgz','w:gz'),('.tbz2','w:bz2'),('.txz','w:xz'))):
            source='source'+suffix
            with tarfile.open(self.storage.locate(source),mode) as a:
                item=tarfile.TarInfo('data.txt');item.size=len(raw);a.addfile(item,io.BytesIO(raw))
            out='out'+str(i)
            task=self.run_task('extract',path=out,source_path=source)
            self.assertEqual(task['state'],'success',task)
            self.assertEqual(self.storage.locate(out+'/data.txt').read_bytes(),raw)

    def test_cancel_before_archive_verification_publishes_nothing(self):
        import archive_backup as backup
        from unittest.mock import patch
        self.storage.locate('src.txt').write_bytes(b'x'*ws.CHUNK*3)
        original=backup.verify_archive
        def cancel(body,kind,stop,report,*args,**kwargs):
            task=self.manager.handle({'action':'workspace_tasks'})['tasks'][0]
            self.manager.command({'action':'workspace_cancel','id':task['id']})
            self.assertTrue(stop())
            return original(body,kind,stop,report,*args,**kwargs)
        with patch.object(backup,'verify_archive',side_effect=cancel):
            result=self.run_task('compress',path='dest.zip',source_path='src.txt')
        self.assertEqual(result['state'],'cancelled',result)
        self.assertFalse(self.storage.locate('dest.zip').exists())
        self.assertTrue(self.storage.locate('src.txt').exists())

    def test_cancel_hash_during_stream_and_waiting_lock(self):
        import unified_stream as stream
        from unittest.mock import patch
        import storage_locks,time
        self.storage.locate('large.bin').write_bytes(b'12345')
        self.console.stop.clear()
        job=self.manager.new({**self.ep,'path':'large.bin','confirm':True},'hash')
        with self.manager.db() as db:
            internal=self.manager.get(job['id'],db);internal['state']='running';self.manager.save(internal,db)
        started=threading.Event()
        def read(storage,p,write,stop):
            write(b'1');started.set()
            deadline=time.monotonic()+2
            while not stop() and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(stop())
            ws.fail('任务已暂停或取消')
        with patch.object(stream,'stream',side_effect=read):
            worker=threading.Thread(target=self.manager.run,args=(internal,));worker.start()
            self.assertTrue(started.wait(2))
            self.manager.command({'action':'workspace_cancel','id':job['id']})
            worker.join(1);self.assertFalse(worker.is_alive())
        self.assertEqual(self.manager.handle({'action':'workspace_task','id':job['id']})['state'],'cancelled')
        # A task waiting for another storage operation must also be cancellable.
        self.console.file_write_lock=storage_locks.StorageLocks()
        job=self.manager.new({**self.ep,'path':'large.bin','confirm':True},'hash')
        with self.manager.db() as db:
            internal=self.manager.get(job['id'],db);internal['state']='running';self.manager.save(internal,db)
        with self.console.file_write_lock:
            worker=threading.Thread(target=self.manager.run,args=(internal,));worker.start()
            self.manager.command({'action':'workspace_cancel','id':job['id']})
            worker.join(1);self.assertFalse(worker.is_alive())
        self.assertEqual(self.manager.handle({'action':'workspace_task','id':job['id']})['state'],'cancelled')

    def test_remote_extract_validates_before_writes_and_streams_files(self):
        import io,zipfile,hashlib
        import storage_manager as sm,archive_backup as backup,unified_stream as stream
        from unittest.mock import patch
        remote=SimpleNamespace(kind='webdav')
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w') as z:
            z.writestr('nested/a.txt',b'hello');z.writestr('nested/b.txt',b'world')
        dirs=[];files={};progress=[];members=[];started=[]
        def mkdir(storage,obj):dirs.append(obj['path'])
        def upload(storage,p,body,digest,policy,report,**kwargs):
            kwargs['guard']();body.seek(0);files[p]=body.read()
            self.assertEqual(digest,hashlib.sha256(files[p]).hexdigest());self.assertFalse(kwargs['stop']())
        with patch.object(sm,'operate',side_effect=mkdir),patch.object(backup,'upload',side_effect=upload),patch.object(stream,'entry',return_value=None):
            ws.extract_remote(remote,raw,{'path':'archive.zip'},'out',[],self.manager.root,lambda *x:progress.append(x),lambda:False,lambda p:None,on_write=lambda:started.append(True),on_members=lambda done,total:members.append((done,total)))
            self.assertEqual(dirs,['out','out/nested'])
            self.assertEqual(files,{'out/nested/a.txt':b'hello','out/nested/b.txt':b'world'})
            self.assertTrue(any(x[0]=='校验归档内容' for x in progress))
            self.assertEqual(started,[True]);self.assertEqual(members,[(0,2),(1,2),(2,2)])
            self.assertTrue(any(x[0]=='解压归档成员 · nested/a.txt' for x in progress))
            invalid=io.BytesIO()
            with zipfile.ZipFile(invalid,'w') as z:z.writestr('../oops',b'bad')
            with self.assertRaises(Exception):ws.extract_remote(remote,invalid,{'path':'bad.zip'},'bad',[],self.manager.root,lambda *x:None,lambda:False,lambda p:None)
            self.assertEqual(dirs,['out','out/nested'])
    def test_transfer_worker_preference_is_server_persisted_and_bounded(self):
        self.assertEqual(self.manager.handle({'action':'workspace_tasks'})['transfer_workers'],4)
        self.assertEqual(self.manager.handle({'action':'workspace_transfer_workers','workers':8}),{'workers':8})
        self.assertEqual(self.manager.handle({'action':'workspace_tasks'})['transfer_workers'],8)
        for workers in (0,3,17,True,'4',None):
            with self.assertRaises(ws.core.SyncError):
                self.manager.handle({'action':'workspace_transfer_workers','workers':workers})
        restarted=ws.Workspace(self.console);restarted.worker.join(3)
        self.assertEqual(restarted.transfer_workers(),8)

    def test_transfer_history_retention_and_manual_clear_preserve_recovery(self):
        import time,json
        now=time.time();old=now-ws.HISTORY_SECONDS-1
        scope={'service':'server','profile_id':'server-a'}
        jobs=[
            dict(state='success',ended=old),
            dict(state='success',ended=now-1),
            dict(state='cancelled',ended=old,scope=scope,digest='a'*64,seal='seal'),
            dict(state='cancelled',ended=now-1,stage='parent/.ipsync-sync-workspace-copy-deadbeef'),
            dict(state='error',inline=True,ended=old),
            dict(state='interrupted',inline=True,ended=now-1),
            dict(state='error',ended=old),dict(state='paused'),
            dict(state='receiving'),dict(state='queued'),dict(state='running'),
            dict(state='interrupted',ended=old),dict(state='cancelling'),
        ]
        # Old created dates must not expire a recently completed job.
        with self.manager.db() as db:
            for i,fields in enumerate(jobs,1):
                job=dict(id=f'{i:032x}',kind='copy',scope=self.ep,path=f'file{i}',created=old-86400,done=0,total=1,**{k:v for k,v in fields.items() if k!='scope'})
                if 'scope' in fields:job['scope']=fields['scope']
                self.manager.save(job,db);self.manager.event(job,db)
            # Legacy cancelled record lacking ended uses the last event time.
            legacy=dict(id=f'{14:032x}',kind='copy',scope=self.ep,path='legacy',created=old-1,state='cancelled')
            self.manager.save(legacy,db)
            db.execute('INSERT INTO events(id,time,state,detail) VALUES(?,?,?,?)',(legacy['id'],old,'cancelled','old'))
            # A recent legacy completion may have an old creation date.
            recent={**legacy,'id':f'{15:032x}','path':'legacy-recent'}
            self.manager.save(recent,db);self.manager.event(recent,db)
        actual=self.storage.locate('file1');actual.write_text('untouched')
        expired=self.manager.prune_history(force=True,now=now)
        self.assertEqual(expired['cleared'],4)
        result=self.manager.handle({'action':'workspace_tasks','state':'error'})
        self.assertEqual(result['history_count'],4)
        self.assertEqual(result['total'],1)
        self.assertEqual(result['tasks'][0]['path'],'file7')
        with self.manager.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE id=?",(f'{1:032x}',)).fetchone()[0],0)
            recovery=json.loads(db.execute('SELECT payload FROM task_recovery WHERE id=?',(f'{3:032x}',)).fetchone()[0])
            self.assertEqual(recovery['digest'],'a'*64)
        with self.assertRaises(ws.core.SyncError):self.manager.handle({'action':'workspace_clear_history'})
        cleared=self.manager.handle({'action':'workspace_clear_history','confirm':True})
        self.assertEqual(cleared,{'cleared':4,'remaining':7})
        after=self.manager.handle({'action':'workspace_tasks'})
        self.assertEqual(after['history_count'],0)
        self.assertEqual({x['state'] for x in after['tasks']},{'error','paused','receiving','queued','running','interrupted','cancelling'})
        with self.manager.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM task_recovery').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0],7)
        self.assertEqual(actual.read_text(),'untouched')
        self.assertEqual(self.manager.handle({'action':'workspace_clear_history','confirm':True})['cleared'],0)
        # The old cancelled SFTP partial remains manually cleanable even
        # though its public history record has been deleted.
        import contextlib,hashlib,stat
        from unittest.mock import patch
        ident=f'{3:032x}';token=hashlib.sha256(json.dumps([ident,'file3','a'*64]).encode()).hexdigest()[:40]
        partial='.ipsync-sync-'+token+'.part';removed=[]
        remote=SimpleNamespace(sftp=True,occupied=lambda q:q==partial,verify=lambda q:None,
            absolute=lambda q:q,conn=SimpleNamespace(lstat=lambda q:SimpleNamespace(st_mode=stat.S_IFREG|0o600,st_size=9)),
            remove_entry=removed.append)
        with patch.object(ws,'scope_lock',return_value=contextlib.nullcontext()),patch.object(self.manager,'open',return_value=contextlib.nullcontext(SimpleNamespace(remote=remote))):
            result=self.manager.handle({'action':'workspace_cleanup','confirm':True})
        self.assertEqual((result['remote_removed'],result['remote_bytes'],result['errors']),(1,9,[]))
        self.assertEqual(removed,[partial])
        with self.manager.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM task_recovery').fetchone()[0],1)

    def test_transfer_search_dates_states_and_paging(self):
        from datetime import datetime,timezone
        base=datetime(2026,12,27,tzinfo=timezone.utc).timestamp()
        def item(i,kind,offset,name,state='success',source=None):
            return dict(id=f'{i:032x}',kind=kind,scope=self.ep,path=name,state=state,
                        source_path=source,created=base+offset,done=1,total=1,message='test')
        jobs=[
            item(1,'compress',-1,'目录/OLD.zip'),
            item(2,'extract',0,'目标/结果',source='百度网盘/Straße.ZIP'),
            item(3,'copy',86400-1,'目标/百分号%_file.txt',state='error'),
            item(4,'upload',86400,'目标/next-day.txt'),
            item(5,'compress',-7*86400,'旧历史/特殊.zip'),
        ]
        jobs.extend(item(i,'upload',-i*86400,f'历史/file-{i}.txt') for i in range(6,76))
        with self.manager.db() as db:
            for job in jobs:self.manager.save(job,db);self.manager.event(job,db)
        def query(**filters):
            return self.manager.handle({'action':'workspace_tasks',**filters})
        self.assertEqual(query()['total'],75)
        # The day is inclusive at midnight and exclusive at the next midnight.
        result=query(created_from=base,created_before=base+86400)
        self.assertEqual({t['id'] for t in result['tasks']},{jobs[1]['id'],jobs[2]['id']})
        self.assertEqual(result['stats'],{'success':1,'error':1})
        self.assertEqual({e['id'] for e in result['events']},{jobs[1]['id'],jobs[2]['id']})
        self.assertEqual(query(query='STRASSE')['tasks'][0]['id'],jobs[1]['id'])
        self.assertEqual(query(query='百度网盘',created_from=base,created_before=base+86400,state='success')['total'],1)
        self.assertEqual(query(query='百度网盘',created_from=base,created_before=base+86400,state='error')['total'],0)
        self.assertEqual(query(query='%_')['tasks'][0]['id'],jobs[2]['id'])
        self.assertEqual(query(query="x' OR 1=1 --")['total'],0)
        self.assertEqual(query(query='压缩')['total'],2)
        self.assertEqual(query(kind='compress',page_size=1)['total'],2)
        self.assertEqual(query(kind='compress',page_size=1)['stats'],{'success':2})
        self.assertEqual(query(kind='copy',state='error',created_from=base,created_before=base+86400,query='%_')['total'],1)
        self.assertEqual(query(kind='upload',state='error')['total'],0)
        self.assertEqual(query(kind='move')['total'],0)
        self.assertEqual(query(query='特殊.zip',page=100,page_size=1)['page'],1,'search applies before pagination')
        self.assertEqual(query(query='历史/',page=2,page_size=30)['total'],71)
        page1=query(query='历史/',page=1,page_size=30)
        page2=query(query='历史/',page=2,page_size=30)
        self.assertEqual(len(page1['tasks']),30);self.assertEqual(len(page2['tasks']),30)
        self.assertFalse({t['id'] for t in page1['tasks']}&{t['id'] for t in page2['tasks']})
        for criteria in ({'kind':None},{'kind':'invalid'},{'query':None},{'query':'x'*513},{'created_from':True},{'created_before':float('nan')},{'created_from':base,'created_before':base},{'created_before':'tomorrow'}):
            with self.subTest(criteria=criteria),self.assertRaises(ws.core.SyncError):query(**criteria)
        # Index creation does not require adding or migrating task columns.
        with self.manager.db() as db:
            self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(tasks)")],['id','state','payload'])
            self.assertIn('workspace_tasks_created_idx',[r[1] for r in db.execute("PRAGMA index_list(tasks)")])

    def test_paging_and_result_reconcile(self):
        import hashlib
        for name in ('a','b','c'):
            job=self.manager.new({**self.ep,'path':name,'size':1,'confirm':True},'upload')
        r=self.manager.handle({'action':'workspace_tasks','page_size':2,'page':2})
        self.assertEqual(r['total'],3);self.assertEqual(len(r['tasks']),1)
        self.storage.locate('c').write_bytes(b'x')
        with self.manager.db() as db:
            live=self.manager.get(job['id'],db);live.update(state='error',digest=hashlib.sha256(b'x').hexdigest());self.manager.save(live,db)
        self.assertEqual(self.manager.reconcile({'id':job['id'],'confirm':True})['state'],'success')
        self.assertEqual(self.storage.locate('c').read_bytes(),b'x')
    def test_image_preview_local_and_reject_fake_or_internal(self):
        import base64
        import storage_manager as sm
        png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR9sAAAAASUVORK5CYII=')
        self.storage.locate('照片.PNG').write_bytes(png)
        result,kind=sm.image_preview(self.console,{**self.ep,'path':'照片.PNG'})
        try:
            self.assertEqual(kind,'image/png');self.assertEqual(result.file.read(),png)
        finally:result.close()
        self.storage.locate('fake.jpg').write_bytes(b'<html>not an image</html>')
        for name in ('fake.jpg','foo.svg',ws.PREFIX+'hidden.png','../照片.PNG'):
            with self.assertRaises(Exception):sm.image_preview(self.console,{**self.ep,'path':name})
        from unittest.mock import patch
        with patch.object(sm,'IMAGE_PREVIEW_LIMIT',8):
            with self.assertRaises(Exception):sm.image_preview(self.console,{**self.ep,'path':'照片.PNG'})
    def test_native_local_download(self):
        import storage_manager as sm
        self.storage.locate('native.bin').write_bytes(b'abc')
        request={**self.ep,'path':'native.bin','action':'download'}
        with sm.direct_file_download(self.console,request,ws.seal(self.console,self.ep)) as direct:
            self.assertEqual(direct[1],'native.bin')
            self.assertEqual(direct[0].size,3)
            self.assertEqual(direct[0].file.read(),b'abc')
        with self.assertRaises(Exception):
            with sm.direct_file_download(self.console,request,'bad'):pass
    def test_chunk_upload(self):
        import base64
        job=self.manager.new({**self.ep,'path':'x','size':3,'confirm':True},'upload')
        with self.assertRaises(Exception):self.manager.append({'id':job['id'],'offset':1,'content':base64.b64encode(b'abc').decode()})
        self.manager.append({'id':job['id'],'offset':0,'content':base64.b64encode(b'abc').decode()})
        job=self.manager.command({'id':job['id'],'action':'workspace_upload_finish'})
        self.assertEqual(job['state'],'queued')
        self.console.stop.clear()
        with self.manager.db() as db:internal=self.manager.get(job['id'],db)
        self.manager.run(internal)
        self.assertEqual(self.storage.locate('x').read_bytes(),b'abc')
        self.console.stop.set()
    def test_resume_verified_prefix_and_uncommitted_tail(self):
        import base64,hashlib
        j=self.manager.new({**self.ep,'path':'x','size':6,'confirm':True},'upload')
        chunk={'id':j['id'],'offset':0,'content':base64.b64encode(b'abc').decode()}
        self.manager.append(chunk)
        self.assertEqual(self.manager.append(chunk)['received'],3)
        with self.assertRaises(Exception):self.manager.append({**chunk,'content':base64.b64encode(b'xyz').decode()})
        with self.manager.spool(j['id']).open('ab') as f:f.write(b'???')
        r=self.manager.resume_upload({'id':j['id'],'size':6})
        self.assertEqual(r['received'],3)
        self.assertEqual(r['hashes'][0]['sha256'],hashlib.sha256(b'abc').hexdigest())
        self.assertEqual(self.manager.spool(j['id']).read_bytes(),b'abc')
        self.manager.append({'id':j['id'],'offset':3,'content':base64.b64encode(b'def').decode()})
        self.assertEqual(self.manager.spool(j['id']).read_bytes(),b'abcdef')
    def legacy_marker(self,ep):
        # Simulate an upgrade from a version with a registered but missing marker.
        marker={"path":ws.PREFIX+'guard',"digest":'0'*64,"seal":'obsolete',"scope":ep}
        with self.manager.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS markers(scope TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            db.execute('INSERT INTO markers VALUES(?,?)',(ws.fingerprint(ep),ws.canonical(marker)))

    def test_old_workspace_marker_does_not_block_local_operations(self):
        import storage_manager as sm
        self.console.file_workspace=self.manager
        self.legacy_marker(self.ep)
        def call(action,**kw):return sm.handle(self.console,{**self.ep,'action':action,**kw})
        call('mkdir',path='folder',confirm=True)
        marker=self.storage.locate(ws.PREFIX+'guard')
        marker.write_bytes(b'old invalid marker')
        call('create',path='folder/a.txt',confirm=True)
        with self.assertRaises(ws.core.SyncError):call('create',path='folder/a.txt',confirm=True)
        items=[{'path':'folder/a.txt','directory':False}]
        plan=call('workspace_delete_plan',items=items)
        call('workspace_recycle',items=items,token=plan['token'],confirm=True)
        self.assertFalse(self.storage.locate('folder/a.txt').exists())
        record=call('workspace_recycle_list')['items'][0]
        call('workspace_restore',id=record['id'],confirm=True)
        self.assertTrue(self.storage.locate('folder/a.txt').exists())
        items=[{'path':'folder','directory':True}]
        plan=call('workspace_delete_plan',items=items,permanent=True)
        with self.assertRaises(ws.core.SyncError):
            call('workspace_delete_permanent',items=items,token=plan['token'],confirm=True)
        call('workspace_delete_permanent',items=items,token=plan['token'],confirm=True,permanent_confirm=True)
        self.assertFalse(self.storage.locate('folder').exists())
        self.assertEqual(marker.read_bytes(),b'old invalid marker')
        self.assertNotIn(marker.name,[e['name'] for e in call('list',path='')['entries']])
        with self.assertRaisesRegex(ws.core.SyncError,'已移除'):
            call('workspace_sentinel',enroll=True,confirm=True)

    def test_terminal_metadata_and_ftp_read_reuse(self):
        from unittest.mock import patch
        import server_storage as servers
        import storage_manager as sm
        remote=servers.Remote({'protocol':'sftp','root':'/'},self.console.data)
        row=remote._list('',[SimpleNamespace(filename='dir',st_mode=0o40700,st_size=0,st_mtime=1700000000)])[0]
        self.assertEqual((row['modified'],row['permissions']),(1700000000,'drwx------'))
        cfg=dict(protocol='ftp',host='test',port=21,username='u',timeout=10,root='/')
        self.addCleanup(servers.clear_manual_pool,self.console,True)
        with patch.object(servers.ftplib,'FTP') as ftp:
            conn=ftp.return_value
            conn.mlsd.return_value=[('f',{'type':'file','unix.mode':'0644'}),('g',{'type':'file','perm':'rw'})]
            for _ in range(2):
                with sm.manual_storage(self.console,'server',cfg,reading=True) as storage:
                    rows=storage.remote.list('')
                    self.assertEqual([x['permissions'] for x in rows],['-rw-r--r--',None])
            self.assertEqual(conn.login.call_count,1)
            self.assertEqual(conn.mlsd.call_count,2)
            with sm.manual_storage(self.console,'server',cfg):pass
            self.assertEqual(conn.login.call_count,2)

    def test_sftp_deep_manual_paths_list_only_destination_parent(self):
        import os
        from unittest.mock import patch
        import storage_manager as sm
        import server_storage as ss
        root=Path(self.tmp.name)/'remote';root.mkdir()
        parent=root/'a/b/c/d';parent.mkdir(parents=True)
        (root/'link').symlink_to(parent,target_is_directory=True)
        (parent/'existing').write_bytes(b'x')
        ep={'service':'server','profile_id':'test'}
        cfg={'root':str(root),'protocol':'sftp','host':'example.test'}
        self.console.file_workspace=self.manager;self.console.lock=threading.RLock()
        listing=[];opens=[];attrs=[];normalizes=[]
        class FakeSFTP:
            def close(self):pass
            def normalize(self,p):normalizes.append(p);return str(Path(p).resolve())
            def lstat(self,p):attrs.append(p);return os.lstat(p)
            def listdir_attr(self,p):
                listing.append(p)
                return [SimpleNamespace(filename=x.name,st_mode=v.st_mode,st_size=v.st_size,st_mtime=v.st_mtime)
                        for x in Path(p).iterdir() for v in [x.lstat()]]
            def mkdir(self,p):Path(p).mkdir()
            def open(self,p,mode):
                opens.append((p,mode))
                return open(p,'xb' if mode=='wx' else mode)
            def rename(self,p,q):
                if Path(q).exists():raise FileExistsError(q)
                Path(p).rename(q)
        def connect(remote):remote.conn=FakeSFTP();return remote
        def call(action,**kw):return sm.handle(self.console,{**ep,'action':action,**kw})
        with patch.object(ss,'saved',return_value=cfg),patch.object(ss.Remote,'__enter__',connect):
            call('mkdir',path='a/b/c/d/newdir',confirm=True)
            self.assertEqual(listing,[str(parent)])
            # Parent canonicalized once for name collision checks; no second
            # traversal/target lstat before atomic SFTP mkdir.
            self.assertEqual(normalizes.count(str(parent)),1)
            self.assertNotIn(str(parent/'newdir'),attrs)
            listing.clear();attrs.clear();normalizes.clear()
            call('create',path='a/b/c/d/new.txt',confirm=True)
            self.assertEqual(listing,[str(parent)])
            self.assertEqual(normalizes.count(str(parent)),1)
            self.assertEqual(attrs.count(str(parent/'new.txt')),1) # post-create only
            self.assertEqual(opens,[(str(parent/'new.txt'),'wx')])
            listing.clear()
            version=call('stat',path='a/b/c/d/new.txt',native_move=True)['version']
            call('move',path='a/b/c/d/new.txt',target='a/b/c/d/renamed.txt',version=version,confirm=True)
            self.assertEqual(listing,[str(parent)])
            listing.clear()
            items=[{'path':'a/b/c/d/renamed.txt','directory':False}]
            plan=call('workspace_delete_plan',items=items)
            call('workspace_recycle',items=items,token=plan['token'],confirm=True)
            self.assertEqual(listing,[])
            self.assertTrue((parent/'existing').is_file())

    def test_sftp_panel_operations_with_old_marker_and_unrelated_special_files(self):
        import os
        import stat
        from unittest.mock import patch
        import storage_manager as sm
        import server_storage as ss
        import terminal_service as term
        import terminal_jobs
        root=Path(self.tmp.name)/'server-root';root.mkdir()
        outside=Path(self.tmp.name)/'outside'
        outside.mkdir()
        (outside/'untouched.txt').write_bytes(b'untouched')
        (root/'LINK').symlink_to(outside,target_is_directory=True)
        (root/'dangling').symlink_to(outside/'absent')
        if hasattr(os,'mkfifo'):os.mkfifo(root/'pipe')
        ep={'service':'server','profile_id':'test'}
        cfg={'root':str(root),'protocol':'sftp','host':'example.test'}
        self.console.file_workspace=self.manager
        self.console.lock=threading.RLock()
        self.legacy_marker(ep)

        class FakeSFTP:
            def close(self):pass
            def normalize(self,p):return str(Path(p).resolve())
            def lstat(self,p):return os.lstat(p)
            def listdir_attr(self,p):
                return [SimpleNamespace(filename=x.name,st_mode=v.st_mode,st_size=v.st_size,st_mtime=v.st_mtime)
                        for x in Path(p).iterdir() for v in [x.lstat()]]
            def mkdir(self,p):Path(p).mkdir()
            def open(self,p,mode):return open(p,'xb' if mode=='wx' else mode)
            def remove(self,p):Path(p).unlink()
            def rmdir(self,p):Path(p).rmdir()
            def rename(self,p,q):
                if Path(q).exists():raise FileExistsError(q)
                Path(p).rename(q)
            def posix_rename(self,p,q):os.replace(p,q)
            def chmod(self,p,mode):os.chmod(p,mode)

        def connect(remote):remote.conn=FakeSFTP();return remote
        def call(action,**kw):return sm.handle(self.console,{**ep,'action':action,**kw})
        with patch.object(ss,'saved',return_value=cfg),patch.object(ss.Remote,'__enter__',connect):
            call('mkdir',path='folder',confirm=True)
            (root/'folder'/'neighbor-link').symlink_to(outside,target_is_directory=True)
            call('create',path='folder/a.txt',confirm=True)
            version=call('read',path='folder/a.txt')['version']
            call('save',path='folder/a.txt',version=version,text='edited',confirm=True)
            self.assertEqual((root/'folder/a.txt').read_bytes(),b'edited')
            call('mkdir',path='folder/child',confirm=True)
            for path in ('LINK','link','dangling','LINK/new','folder/neighbor-link/new','folder/neighbor-Link','pipe'):
                if path=='pipe' and not hasattr(os,'mkfifo'):continue
                with self.assertRaises(ws.core.SyncError):
                    call('create',path=path,confirm=True)
            # Native same-connection rename must not scan unrelated sibling links,
            # and can move a whole directory without traversing its contents.
            for old,new,directory in [('folder/a.txt','folder/renamed.txt',False),
                                      ('folder/child','folder/renamed-dir',True),
                                      ('folder','renamed-folder',True),
                                      ('renamed-folder','folder',True),
                                      ('folder/renamed.txt','folder/a.txt',False)]:
                version=call('stat',path=old,directory=directory,native_move=True)['version']
                call('move',path=old,target=new,directory=directory,version=version,confirm=True)
            self.assertTrue((root/'folder/neighbor-link').is_symlink())
            self.assertTrue((root/'folder/renamed-dir').is_dir())
            call('workspace_rename_batch',items=[{'path':'folder','target':'batch-folder'}],confirm=True)
            self.assertTrue((root/'batch-folder/neighbor-link').is_symlink())
            call('workspace_rename_batch',items=[{'path':'batch-folder','target':'folder'}],confirm=True)
            marker=root/(ws.PREFIX+'guard');marker.write_bytes(b'changed marker')
            service=object.__new__(term.Terminals);service.console=self.console
            session={'profile_id':ep['profile_id'],'connection_seal':terminal_jobs.connection_seal(cfg),'closed':False}
            previous=stat.S_IMODE((root/'folder/a.txt').stat().st_mode)
            service.file_operation(session,{'action':'chmod','path':'folder/a.txt','mode':0o600,'previous':previous,'confirm':True},lambda:True)
            items=[{'path':'folder/a.txt','directory':False}]
            plan=call('workspace_delete_plan',items=items)
            call('workspace_recycle',items=items,token=plan['token'],confirm=True)
            self.assertFalse((root/'folder/a.txt').exists())
            record=call('workspace_recycle_list')['items'][0]
            call('workspace_restore',id=record['id'],confirm=True)
            self.assertTrue((root/'folder/a.txt').is_file())
            items=[{'path':'folder','directory':True}]
            # A recursive delete must still refuse to silently omit items inside
            # the selected subtree. Unrelated siblings must not block it.
            with self.assertRaisesRegex(ws.core.SyncError,'目录包含'):
                call('workspace_delete_plan',items=items,permanent=True)
            (root/'folder/neighbor-link').unlink()
            plan=call('workspace_delete_plan',items=items,permanent=True)
            call('workspace_delete_permanent',items=items,token=plan['token'],confirm=True,permanent_confirm=True)
            self.assertFalse((root/'folder').exists())
            self.assertTrue((root/'LINK').is_symlink())
            self.assertTrue((root/'dangling').is_symlink())
            self.assertEqual((outside/'untouched.txt').read_bytes(),b'untouched')
            self.assertEqual(marker.read_bytes(),b'changed marker')
            self.assertNotIn(marker.name,[e['name'] for e in call('list',path='')['entries']])

    def test_dav_recycle_restore_conflict_and_move_failure(self):
        from unittest.mock import patch,Mock
        from urllib.parse import unquote,urlsplit
        import storage_manager as sm
        ep={'service':'webdav','profile_id':'test'}
        storage=SimpleNamespace(kind='webdav',cfg={'url':'http://192.168.1.1:5244/dav','verify_ssl':True,'timeout':5},client=SimpleNamespace(session=Mock()))
        name='目录/测试文件.zip'
        entries={name:dict(path=name,name='测试文件.zip',size=42,directory=False,etag='"v1"')}
        items=[dict(path=name,directory=False)]
        def entry(storage,p):return entries.get(p)
        def children(storage,p):return [e for k,e in entries.items() if k.rpartition('/')[0]==p]
        def request(method,url,**kw):
            self.assertEqual(method,'MOVE')
            self.assertEqual(kw['headers']['Overwrite'],'F')
            self.assertNotIn('If-Match',kw['headers']);self.assertNotIn('If-Unmodified-Since',kw['headers'])
            self.assertFalse(kw['allow_redirects'])
            src=unquote(urlsplit(url).path)[5:]
            dest=unquote(urlsplit(kw['headers']['Destination']).path)[5:]
            self.assertNotIn(dest,entries)
            entries[dest]=dict(entries.pop(src),path=dest,name=dest.split('/')[-1])
            return SimpleResponse(201)
        class SimpleResponse:
            def __init__(self,status):self.status_code=status
            def iter_content(self,n):yield b""
            def __enter__(self):return self
            def __exit__(self,*args):pass
        def run(action,**kw):return self.manager.recycle_action(dict(action=action,confirm=True,**kw),ep,storage)
        with patch.object(ws,'seal',return_value='s'),patch.object(sm,'dav_delete_entry',side_effect=entry),patch.object(sm,'children',side_effect=children):
            plan=run('workspace_delete_plan',items=items)
            entries[name]['etag']='changed'
            storage.client.session.request.return_value=SimpleResponse(405)
            with self.assertRaisesRegex(ws.core.SyncError,'405'):run('workspace_recycle',items=items,token=plan['token'])
            self.assertIn(name,entries)
            self.assertEqual(self.manager.handle({'action':'workspace_recycle_list'})['total'],0)
            storage.client.session.request.side_effect=request
            run('workspace_recycle',items=items,token=plan['token'])
            record=self.manager.handle({'action':'workspace_recycle_list'})['items'][0]
            self.assertNotIn(name,entries)
            self.assertTrue(ws.internal_name(next(iter(entries)).split('/')[-1]))
            entries[name]=dict(entries[record['trash']],path=name)
            with self.assertRaisesRegex(ws.core.SyncError,'禁止覆盖'):run('workspace_restore',id=record['id'])
            entries.pop(name)
            entries[record['trash']]['size']=50
            with self.assertRaisesRegex(ws.core.SyncError,'禁止清理'):run('workspace_purge',id=record['id'])
            entries[record['trash']]['size']=42
            run('workspace_restore',id=record['id'])
            self.assertEqual(list(entries),[name])
            self.assertEqual(self.manager.handle({'action':'workspace_recycle_list'})['total'],0)
            with self.assertRaises(ws.core.SyncError):run('workspace_delete_permanent',items=items,token=plan['token'],permanent_confirm=True)

    def test_recycle_purge_keeps_original_and_other_files(self):
        self.storage.mkdir('folder')
        self.storage.locate('folder/a').write_bytes(b'a')
        self.storage.locate('other').write_bytes(b'b')
        items=[{'path':'folder','directory':True}]
        plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
        self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        record=self.manager.handle({'action':'workspace_recycle_list'})['items'][0]
        self.storage.mkdir('folder')
        self.storage.locate('folder/new').write_bytes(b'new')
        self.manager.recycle_action({'action':'workspace_purge','id':record['id'],'confirm':True},self.ep,self.storage)
        self.assertEqual(self.storage.locate('folder/new').read_bytes(),b'new')
        self.assertEqual(self.storage.locate('other').read_bytes(),b'b')
        self.assertFalse(self.manager.handle({'action':'workspace_recycle_list'})['items'])
    def test_permanent_delete_requires_separate_plan_and_confirmation(self):
        self.storage.mkdir('folder')
        self.storage.mkdir('folder/sub')
        self.storage.locate('folder/sub/a').write_bytes(b'a')
        self.storage.locate('other').write_bytes(b'b')
        items=[{'path':'folder','directory':True}]
        recycle=self.manager.handle({**self.ep,'action':'workspace_delete_plan','items':items})
        plan=self.manager.handle({**self.ep,'action':'workspace_delete_plan','items':items,'permanent':True})
        self.assertNotEqual(plan['token'],recycle['token'])
        request={**self.ep,'action':'workspace_delete_permanent','items':items,'token':plan['token'],'confirm':True,'permanent_confirm':True}
        for changes in ({'token':recycle['token']},{'confirm':False},{'permanent_confirm':False}):
            with self.assertRaises(Exception):self.manager.handle({**request,**changes})
            self.assertTrue(self.storage.locate('folder/sub/a').exists())
        self.storage.locate('folder/sub/new').write_bytes(b'new')
        with self.assertRaises(Exception):self.manager.handle(request)
        plan=self.manager.handle({**self.ep,'action':'workspace_delete_plan','items':items,'permanent':True})
        result=self.manager.handle({**request,'token':plan['token']})
        self.assertEqual(result['count'],4)
        self.assertFalse(self.storage.locate('folder').exists())
        self.assertEqual(self.storage.locate('other').read_bytes(),b'b')
        self.assertFalse(self.manager.handle({'action':'workspace_recycle_list'})['items'])
    def test_permanent_delete_large_batch_and_internal_paths(self):
        self.storage.mkdir('folder')
        for i in range(100):self.storage.locate('folder/'+str(i)).write_bytes(b'x')
        items=[{'path':'folder','directory':True}]
        plan=self.manager.handle({**self.ep,'action':'workspace_delete_plan','items':items,'permanent':True})
        self.assertTrue(plan['large'])
        with self.assertRaises(Exception):self.manager.handle({**self.ep,'action':'workspace_delete_permanent','items':items,'token':plan['token'],'confirm':True,'permanent_confirm':True})
        self.assertEqual(len(list(self.storage.locate('folder').iterdir())),100)
        for path in ('','../outside',ws.PREFIX+'guard'):
            with self.assertRaises(Exception):self.manager.handle({**self.ep,'action':'workspace_delete_plan','items':[{'path':path,'directory':False}],'permanent':True})
    def test_clear_recycle_all_pages_and_preserve_original(self):
        # Workspace tests stop the background worker; clear is an explicit foreground operation.
        for i in range(32):
            name='file-'+str(i)
            self.storage.locate(name).write_bytes(b'x')
            items=[{'path':name,'directory':False}]
            plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
            self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        self.storage.locate('file-0').write_bytes(b'new')
        self.storage.locate('other').write_bytes(b'keep')
        records=self.manager.handle({'action':'workspace_recycle_list','page_size':30})
        self.assertEqual(records['total'],32)
        plan=self.manager.handle({'action':'workspace_recycle_clear_plan'})
        self.assertEqual(plan['count'],32)
        with self.assertRaises(Exception):self.manager.handle({'action':'workspace_recycle_clear','token':plan['token']})
        self.console.stop.clear()
        try:result=self.manager.handle({'action':'workspace_recycle_clear','token':plan['token'],'confirm':True})
        finally:self.console.stop.set()
        self.assertEqual((result['cleared'],result['remaining']),(32,0))
        self.assertEqual(self.storage.locate('file-0').read_bytes(),b'new')
        self.assertEqual(self.storage.locate('other').read_bytes(),b'keep')
    def test_clear_recycle_changed_plan_and_failed_records(self):
        import json
        for name in ('a','b','c'):
            self.storage.locate(name).write_bytes(b'x')
            items=[{'path':name,'directory':False}]
            plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
            self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        old=self.manager.handle({'action':'workspace_recycle_clear_plan'})
        records={r['path']:r for r in self.manager.handle({'action':'workspace_recycle_list'})['items']}
        with self.manager.db() as db:
            ident=records['b']['id']
            record=json.loads(db.execute('SELECT payload FROM recycle WHERE id=?',(ident,)).fetchone()[0])
            record['state']='moving'
            db.execute('UPDATE recycle SET payload=? WHERE id=?',(ws.canonical(record),ident))
        self.storage.locate(records['c']['trash']).write_bytes(b'changed')
        with self.assertRaises(Exception):self.manager.handle({'action':'workspace_recycle_clear','token':old['token'],'confirm':True})
        plan=self.manager.handle({'action':'workspace_recycle_clear_plan'})
        self.assertEqual((plan['count'],plan['skipped']),(2,1))
        self.console.stop.clear()
        try:result=self.manager.handle({'action':'workspace_recycle_clear','token':plan['token'],'confirm':True})
        finally:self.console.stop.set()
        self.assertEqual((result['cleared'],result['failed'],result['skipped'],result['remaining']),(1,1,1,2))
        self.assertEqual(result['errors'][0]['path'],'c')
        self.assertTrue(self.storage.locate(records['b']['trash']).exists())
        self.assertTrue(self.storage.locate(records['c']['trash']).exists())
    def test_plan_changed_and_restore(self):
        self.storage.locate('x').write_bytes(b'x')
        items=[{'path':'x','directory':False}]
        plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
        self.storage.locate('x').write_bytes(b'changed')
        with self.assertRaises(Exception):self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
        self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        self.assertFalse(self.storage.locate('x').exists())
        record=self.manager.handle({'action':'workspace_recycle_list'})['items'][0]
        self.manager.recycle_action({'action':'workspace_restore','id':record['id'],'confirm':True},self.ep,self.storage)
        self.assertEqual(self.storage.locate('x').read_bytes(),b'changed')
    def test_directory_resume_skips_verified_files(self):
        from unittest.mock import patch
        import unified_stream as stream
        from main import SyncError
        self.storage.mkdir('source')
        for name in ('a','b'):self.storage.locate('source/'+name).write_text(name)
        job=self.manager.new({**self.ep,'path':'dest','source':{**self.ep,'path':'source'},'directory':True,'confirm':True},'copy')
        self.console.stop.clear()
        original=stream.put
        def interrupted(src,p,*args,**kwargs):
            if p.endswith('/b'):raise SyncError('断开')
            return original(src,p,*args,**kwargs)
        with self.manager.db() as db:live=self.manager.get(job['id'],db)
        with patch.object(stream,'put',side_effect=interrupted):self.manager.run(live)
        with self.manager.db() as db:live=self.manager.get(job['id'],db)
        self.assertEqual(live['state'],'error')
        self.assertEqual(self.storage.locate(live['stage']+'/a').read_text(),'a')
        self.manager.command({'action':'workspace_retry','id':job['id'],'confirm':True})
        with self.manager.db() as db:live=self.manager.get(job['id'],db)
        def remaining(src,p,*args,**kwargs):
            self.assertTrue(p.endswith('/b'))
            return original(src,p,*args,**kwargs)
        with patch.object(stream,'put',side_effect=remaining):self.manager.run(live)
        self.assertEqual(self.storage.locate('dest/b').read_text(),'b')
        self.assertFalse(self.storage.locate(live['stage']).exists())
        self.console.stop.set()
    def test_purge_interruption_can_continue(self):
        from unittest.mock import patch
        self.storage.mkdir('folder')
        for name in ('a','b'):self.storage.locate('folder/'+name).write_text(name)
        items=[{'path':'folder','directory':True}]
        plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
        self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        record=self.manager.handle({'action':'workspace_recycle_list'})['items'][0]
        request={'action':'workspace_purge','id':record['id'],'confirm':True}
        original=Path.unlink
        def interrupted(path,*a,**kw):
            if path.name=='a':raise OSError('interrupted')
            return original(path,*a,**kw)
        with patch.object(type(self.storage.locate(record['trash'])),'unlink',interrupted):
            with self.assertRaises(OSError):self.manager.recycle_action(request,self.ep,self.storage)
        self.assertEqual(self.manager.handle({'action':'workspace_recycle_list'})['items'][0]['state'],'purging')
        self.manager.recycle_action(request,self.ep,self.storage)
        self.assertFalse(self.manager.handle({'action':'workspace_recycle_list'})['items'])
    def test_cancel_read_before_start_and_during_search_preserves_index(self):
        from unittest.mock import patch
        import unified_sync as u
        self.console.stop.clear()
        self.storage.locate('src').mkdir()
        self.storage.locate('src/a.txt').write_text('a')
        query={'path':'src','mode':'name','term':'a'}
        self.manager.search(query,self.ep,self.storage)
        self.storage.locate('src/a.txt').unlink()
        ident='1'*32
        self.manager.cancel_read({'read_id':ident})
        with self.assertRaises(ws.core.SyncError):
            with self.manager.read_operation({'read_id':ident}):self.fail('cancelled read started')
        ident='2'*32
        children=u.children
        def stop_after_listing(storage,folder):
            result=children(storage,folder)
            self.manager.cancel_read({'read_id':ident})
            return result
        with self.manager.read_operation({'read_id':ident}) as stop:
            with patch.object(u,'children',stop_after_listing):
                with self.assertRaisesRegex(ws.core.SyncError,'搜索已取消'):
                    self.manager.search(query,self.ep,self.storage,stop=stop)
        self.assertNotIn(ident,self.manager.reads)
        result=self.manager.search({**query,'cached':True},self.ep,self.storage)
        self.assertEqual([e['path'] for e in result['entries']],['src/a.txt'])

    def test_directory_copy_and_search(self):
        self.storage.mkdir('src')
        self.storage.locate('src/a.txt').write_text('hello')
        self.storage.locate('src/b.txt').write_text('hello')
        job=self.manager.new({**self.ep,'path':'dst','source':{**self.ep,'path':'src'},'directory':True,'confirm':True},'copy')
        self.console.stop.clear()
        with self.manager.db() as db:internal=self.manager.get(job['id'],db)
        self.manager.run(internal)
        self.assertEqual(self.storage.locate('dst/a.txt').read_text(),'hello')
        result=self.manager.search({'path':'src','mode':'duplicates'},self.ep,self.storage)
        self.assertEqual(len(result['entries']),2)
        result=self.manager.search({'path':'src','mode':'content','term':'hello'},self.ep,self.storage)
        self.assertEqual(len(result['entries']),2)
        result=self.manager.search({'path':'src','mode':'name','term':'a','cached':True},self.ep,self.storage)
        self.assertTrue(result['cached']);self.assertEqual(len(result['entries']),1)
        self.console.stop.set()

    def test_reject_internal_and_portable_names(self):
        with self.assertRaises(Exception):ws.path(ws.PREFIX+'trash-a')
        with self.assertRaises(Exception):ws.path('.ipsync-sync-'+'a'*40+'.part')
        with self.assertRaises(Exception):ws.verify_namespace(self.storage,'CON.txt')
        self.storage.locate('File.txt').write_bytes(b'x')
        with self.assertRaises(Exception):ws.verify_namespace(self.storage,'file.txt')

if __name__=='__main__':unittest.main()
