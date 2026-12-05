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
    def test_marker_pending_repair_and_mismatch(self):
        from unittest.mock import patch
        from main import SyncError
        with patch.object(self.storage,'apply',side_effect=SyncError('failed')):
            with self.assertRaises(SyncError):self.manager.marker({'enroll':True,'confirm':True},self.ep,self.storage)
        with self.assertRaises(SyncError):self.manager.guard(self.ep,self.storage)
        self.assertTrue(self.manager.marker({'enroll':True,'confirm':True},self.ep,self.storage)['healthy'])
        marker=self.storage.locate(ws.PREFIX+'guard')
        marker.write_bytes(b'x'*64)
        with self.assertRaises(SyncError):self.manager.marker({'enroll':True,'confirm':True,'repair':True},self.ep,self.storage)
        self.assertEqual(marker.read_bytes(),b'x'*64)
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
