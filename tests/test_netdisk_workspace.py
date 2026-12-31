"""Provider-independent integration of native cloud storage with the file workspace."""
import io
from contextlib import contextmanager
import threading
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import base64
import netdisk as nd
import netdisk_upload
import storage_manager as sm
import file_workspace as ws

class WorkspaceNetdiskTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'unified-files').mkdir();(self.root/'local-tables').mkdir()
        self.console=SimpleNamespace(data=self.root,lock=threading.RLock(),file_write_lock=threading.RLock(),stop=threading.Event())
        self.addCleanup(self.console.stop.set)
        self.ident=nd.manage(self.console,{'action':'save','config':{'provider':'quark','root':'0','label':'Test','credential':'__pus=test-secret'}})['entry']['id']
        self.scope={'service':'netdisk','profile_id':self.ident}
        self.local={'service':'local','profile_id':'unified-files'}
        self.entries={};self.counter=0;self.list_calls=[];self.mutation_calls=[]
        def put(path,raw):
            self.counter+=1;self.entries[path]={'id':str(self.counter),'raw':raw}
        self.put=put;put('folder',None);put('folder/a.txt',b'abc')
        def listing(client,path):
            self.list_calls.append(path)
            return [{'path':q,'name':q.rsplit('/',1)[-1],'id':value['id'],'directory':value['raw'] is None,
                     'size':len(value['raw']) if value['raw'] is not None else None,'modified':'2026-12-28T00:00:00+00:00'}
                    for q,value in self.entries.items() if q.rpartition('/')[0]==path]
        def mkdir(client,path):
            if path in self.entries:nd.fail('already exists')
            put(path,None)
        def mutate(client,action,path,item_id,target=None):
            self.mutation_calls.append((action,path,item_id,target))
            if self.entries[path]['id']!=item_id:nd.fail('id changed')
            items=[q for q in self.entries if q==path or q.startswith(path+'/')]
            if action=='delete':
                for q in items:del self.entries[q]
            elif action=='copy':
                if target in self.entries:nd.fail('collision')
                for q in items:put(target+q[len(path):],self.entries[q]['raw'])
            else:
                if target in self.entries:nd.fail('collision')
                for q in items:self.entries[target+q[len(path):]]=self.entries.pop(q)
            return {'submitted':True}
        def download(client,path,item_id=None):
            row=self.entries[path]
            self.assertEqual(row['id'],item_id)
            payload=sm.DownloadPayload();payload.file.write(row['raw'])
            return payload.finish(),path.rsplit('/',1)[-1]
        def stream_download(client,row,write,limit=float('inf'),*,stop=lambda:False):
            e=self.entries[row['path']];self.assertEqual(e['id'],row['id'])
            self.assertLessEqual(len(e['raw']),limit)
            if stop():nd.fail('任务已暂停或取消')
            write(e['raw']);return len(e['raw'])
        def upload(client,path,file,size,**kwargs):
            if path in self.entries:nd.fail('collision')
            file.seek(0);raw=file.read();self.assertEqual(len(raw),size);put(path,raw)
            kwargs.get('progress',lambda n:None)(size);return {'submitted':True}
        for target,name,side in [(nd.Client,'list',listing),(nd.Client,'mkdir',mkdir),(nd.Client,'mutate',mutate),(nd.Client,'download',download),(nd.Client,'stream_download',stream_download),(netdisk_upload,'upload',upload)]:
            p=patch.object(target,name,side);p.start();self.addCleanup(p.stop)
    def call(self,action,p='',**kw):
        return sm.handle(self.console,{**self.scope,'action':action,'path':p,**kw},stream_download=True)
    def wait(self,job):
        workspace=ws.instance(self.console)
        for _ in range(150):
            with workspace.db() as db:state=workspace.get(job['id'],db)
            if state['state'] in ('success','error','interrupted','cancelled'):
                self.assertEqual(state['state'],'success',state.get('message'));return state
            time.sleep(.04)
        self.fail('transfer timed out')
    def test_cross_space_rapid_metadata_and_one_read_fallback(self):
        import hashlib
        class FakeCloud:
            kind='netdisk'
            def __init__(self,raw=None,hit=False):
                self.raw=raw;self.hit=hit;self.reads=0;self.uploads=0
            def entry(self,p,**kwargs):
                if self.raw is None:return None
                return {'path':p,'name':p.rsplit('/',1)[-1],'id':'id-'+p,'directory':False,'size':len(self.raw),'modified':'2026-12-28T00:00:00+00:00','md5':hashlib.md5(self.raw).hexdigest(),'sha1':hashlib.sha1(self.raw).hexdigest()}
            def _matches_expected(self,a,b):return a==b
            def stream_read(self,p,write,**kwargs):
                self.reads+=1;write(self.raw)
            def stream_create(self,p,body,size,**kwargs):
                if self.hit:
                    self.raw=b'abc';body.rapid_used=True
                else:
                    self.uploads+=1;self.raw=body.read()
                return self.entry(p)
        for hit,strict in ((True,False),(True,True),(False,False)):
            src=FakeCloud(b'abc');dst=FakeCloud(hit=hit)
            h=ws.cloud_copy_file(src,'from.txt',dst,'to.txt',require_digest=strict)
            self.assertEqual(dst.raw,b'abc')
            self.assertEqual(dst.uploads,0 if hit else 1)
            self.assertEqual(src.reads,0 if hit and not strict else 1)
            self.assertEqual(dst.reads,1 if strict else 0)
            self.assertEqual(h,None if hit and not strict else hashlib.sha256(b'abc').hexdigest())
        src=FakeCloud(b'abc');dst=FakeCloud(hit=True);proofs=[]
        ws.cloud_copy_file(src,'from.txt',dst,'to.txt',on_proof=proofs.append)
        self.assertEqual((src.reads,dst.reads),(0,0))
        self.assertTrue(ws.copy_content_proof(dst.entry('to.txt'),proofs[0]))
        dst.raw=b'bad'
        self.assertFalse(ws.copy_content_proof(dst.entry('to.txt'),proofs[0]))
        src=FakeCloud(b'abc');dst=FakeCloud();record=[]
        with self.assertRaises(nd.core.SyncError):ws.cloud_copy_file(src,'from.txt',dst,'to.txt',expected_digest='0'*64,on_digest=record.append)
        self.assertEqual(record,[]);self.assertIsNone(dst.raw)

    def test_directory_rapid_copy_skips_body_reads_with_provider_hashes(self):
        import hashlib
        other=nd.manage(self.console,{'action':'save','config':{'provider':'quark','root':'0','label':'Target','credential':'__pus=other-secret'}})['entry']['id']
        original=nd.Client.list
        def with_hashes(client,path):
            rows=original(client,path)
            for row in rows:
                if not row['directory']:
                    row['sha1']=hashlib.sha1(self.entries[row['path']]['raw']).hexdigest()
            return rows
        def rapid(client,path,body,size,**kwargs):
            self.assertEqual(body.rapid_hashes['sha1'],hashlib.sha1(b'abc').hexdigest())
            self.put(path,b'abc');netdisk_upload._rapid(body,kwargs.get('progress',lambda n:None),size)
        with patch.object(nd.Client,'list',with_hashes),patch.object(netdisk_upload,'upload',rapid),patch.object(nd.Client,'stream_download',side_effect=AssertionError('unexpected entire body read')):
            job=sm.handle(self.console,{'service':'netdisk','profile_id':other,'action':'workspace_enqueue','kind':'copy','path':'newfolder','source':{**self.scope,'path':'folder'},'directory':True,'confirm':True})
            completed=self.wait(job)
        self.assertTrue(completed['rapid'])
        self.assertEqual(self.entries['newfolder/a.txt']['raw'],b'abc')
        self.assertEqual(self.entries['folder/a.txt']['raw'],b'abc')

    def test_transfer_labels_snapshot_and_legacy_lookup(self):
        other=nd.manage(self.console,{'action':'save','config':{'provider':'tianyi','root':'0','label':'天翼【3870】','credential':'session=fixture'}})['entry']['id']
        target={'service':'netdisk','profile_id':other}
        manager=ws.instance(self.console);self.console.stop.set();manager.worker.join(3)
        j=manager.new({**target,'path':'folder/a.txt','source':{**self.scope,'path':'folder/a.txt'},'confirm':True},'copy')
        self.assertEqual(j['target_label'],'天翼【3870】');self.assertEqual(j['source_label'],'Test')
        with self.console.lock:
            cfg=nd.records(self.console);cfg[other]['label']='天翼云盘主';nd.persist(self.console,cfg)
        with manager.db() as db:stored=manager.get(j['id'],db)
        self.assertEqual(manager.public(stored)['target_label'],'天翼【3870】')
        stored.pop('target_label');stored.pop('source_label')
        legacy=manager.public(stored)
        self.assertEqual(legacy['target_label'],'天翼云盘主');self.assertEqual(legacy['source_label'],'Test')
        self.assertNotIn('fixture',str(legacy))

    def test_transfer_center_rapid_and_duration_persisted(self):
        data=b'abc'
        (self.root/'unified-files'/'source.txt').write_bytes(data)
        def provider_rapid(client,path,file,size,**kwargs):
            file.seek(0);raw=file.read();self.assertEqual(raw,data)
            self.put(path,raw)
            netdisk_upload._rapid(file,kwargs.get('progress',lambda n:None),size)
            return {'submitted':True}
        with patch.object(netdisk_upload,'upload',side_effect=provider_rapid):
            copied=self.call('workspace_enqueue','rapid-copy.txt',kind='copy',source={**self.local,'path':'source.txt'},confirm=True)
            self.wait(copied)
            uploaded=self.call('workspace_enqueue','rapid-upload.txt',kind='upload',size=len(data),confirm=True)
            self.call('workspace_upload_chunk',id=uploaded['id'],offset=0,content=base64.b64encode(data).decode())
            self.call('workspace_upload_finish',id=uploaded['id']);self.wait(uploaded)
        ordinary=self.call('workspace_enqueue','ordinary.txt',kind='copy',source={**self.local,'path':'source.txt'},confirm=True)
        self.wait(ordinary)
        tasks={j['id']:j for j in self.call('workspace_tasks')['tasks']}
        for job in (copied,uploaded):
            row=tasks[job['id']]
            self.assertTrue(row['rapid']);self.assertGreaterEqual(row['elapsed_seconds'],0)
        self.assertFalse(tasks[ordinary['id']]['rapid'])
        self.assertGreaterEqual(tasks[ordinary['id']]['elapsed_seconds'],0)

    def test_tianyi_native_copy_move_no_upload(self):
        self.ident=nd.manage(self.console,{'action':'save','config':{'provider':'tianyi','root':'0','label':'Tianyi','credential':'session=fixture'}})['entry']['id']
        self.scope={'service':'netdisk','profile_id':self.ident}
        self.put('destination',None)
        original=self.entries['folder/a.txt']['id']
        def queued(p,q,directory=False,replace=None):
            return self.wait(self.call('workspace_enqueue',q,kind='copy',source={**self.scope,'path':p,'item_id':self.entries[p]['id']},directory=directory,confirm=True,**({'replace':replace} if replace else {})))
        def path_by_id(ident):
            if ident=='0':return ''
            return next(p for p,e in self.entries.items() if e['id']==ident)
        # Simulate eventual consistency: destination is visible before the
        # old stage index clears, and DELETE applies despite a lost response.
        stale_children={};stale_deleted={};cleanup_counts=[]
        def direct_list(client,parent,remote):
            self.assertEqual(path_by_id(remote),parent)
            rows=client.list(parent)
            if stale_children.get(parent):
                rows=stale_children[parent].pop(0)
            if stale_deleted.get(parent):
                rows=rows+stale_deleted[parent].pop(0)
            return rows
        def tianyi(client,method,action,**kw):
            self.assertEqual(method,'POST')
            d=kw['data']
            if action=='file/createFolder':
                parent=path_by_id(d['parentFolderId'])
                self.put(nd.join(parent,d['folderName']),None);return {}
            if action=='file/renameFile':
                p=path_by_id(d['fileId']);return client.mutate('rename',p,d['fileId'],nd.join(p.rpartition('/')[0],d['destFileName']))
            self.assertEqual(action,'batch/createBatchTask')
            item=__import__('json').loads(d['taskInfos'])[0]
            p=path_by_id(item['fileId']);target=nd.join(path_by_id(d['targetFolderId']),item['fileName']) if d['type']!='DELETE' else None
            parent=p.rpartition('/')[0]
            if d['type']=='MOVE' and parent.split('/')[-1].startswith('IPSync-传输暂存-'):
                old=client.list(parent);stale_children[parent]=[old,old]
            if d['type']=='DELETE' and p.split('/')[-1].startswith('IPSync-传输暂存-'):
                self.assertFalse(client.list(p), 'must never submit delete with an actual child')
                self.assertFalse(stale_children.get(p), 'must wait for the provider index to be empty')
                old=[x for x in client.list(parent) if x['path']==p]
                cleanup_counts.append(item['fileId'])
                client.mutate('delete',p,item['fileId'])
                stale_deleted[parent]=[old]
                nd.fail('模拟删除成功但响应丢失')
            return client.mutate(d['type'].lower(),p,item['fileId'],target)
        with patch.object(netdisk_upload,'upload',side_effect=AssertionError('same cloud must never upload')),patch.object(nd.Client,'stream_download',side_effect=AssertionError('native non-conflict copy must not download')),patch.object(nd.Client,'_list',direct_list),patch.object(nd.Client,'tianyi',tianyi):
            self.mutation_calls.clear()
            queued('folder/a.txt','destination/a.txt')
            self.assertEqual(self.mutation_calls,[('copy','folder/a.txt',original,'destination/a.txt')])
            queued('folder/a.txt','folder/a - 副本.txt')
            # Resolve a deep parent only at the initial and publication
            # checkpoints; all intermediate checks address its folder ID.
            self.put('folder/nested',None);self.put('folder/nested/deeper',None);self.put('folder/nested/deeper/deep.txt',b'deep')
            with ws.adapter(self.console,self.scope) as storage:
                original_row=storage.entry('folder/nested/deeper/deep.txt')
                self.list_calls.clear()
                storage.tianyi_copy_named('folder/nested/deeper/deep.txt','folder/nested/deeper/deep - 副本.txt',original_row,'folder/nested/deeper/IPSync-传输暂存-'+'a'*32)
                self.assertLessEqual(self.list_calls.count(''),2,self.list_calls)
            self.assertEqual(self.entries['folder/nested/deeper/deep - 副本.txt']['raw'],b'deep')
            self.assertEqual(len(cleanup_counts),2)
            self.assertEqual(len(set(cleanup_counts)),2,'never replay an ambiguous delete')
            self.assertFalse(any('IPSync-传输暂存-' in q for q in self.entries))
            queued('folder','destination/copied',True)
            self.assertEqual(self.entries['destination/copied/a.txt']['raw'],b'abc')
            self.assertEqual(self.entries['folder/a - 副本.txt']['raw'],b'abc')
            self.assertNotEqual(self.entries['destination/a.txt']['id'],original)
            item=self.entries['folder/a - 副本.txt']['id']
            self.call('workspace_netdisk_move','folder/a - 副本.txt',target='destination/renamed.txt',item_id=item,confirm=True)
            self.assertEqual(self.entries['destination/renamed.txt']['id'],item)
            self.assertNotIn('folder/a - 副本.txt',self.entries)
        self.put('destination/a.txt',b'old')
        plan=self.call('workspace_copy_conflict','destination/a.txt')
        with patch.object(netdisk_upload,'upload',side_effect=AssertionError('same cloud overwrite must never upload')):
            queued('folder/a.txt','destination/a.txt',replace=plan)
            self.assertEqual(self.entries['destination/a.txt']['raw'],b'abc')
            self.assertEqual(self.entries['folder/a.txt']['id'],original)
            self.put('destination/a.txt',b'old again')
            plan=self.call('workspace_copy_conflict','destination/a.txt')
            self.entries['destination/a.txt']['raw']=b'changed'
            with self.assertRaises(nd.core.SyncError):self.call('workspace_netdisk_move','folder/a.txt',target='destination/a.txt',item_id=original,replace=plan,confirm=True)
            self.assertIn('folder/a.txt',self.entries)
            plan=self.call('workspace_copy_conflict','destination/a.txt')
            self.call('workspace_netdisk_move','folder/a.txt',target='destination/a.txt',item_id=original,replace=plan,confirm=True)
            self.assertNotIn('folder/a.txt',self.entries)
            self.assertEqual(self.entries['destination/a.txt']['id'],original)
        self.assertFalse(any('IPSync-传输暂存-' in q or 'IPSync-恢复-' in q for q in self.entries),self.entries)

    def test_transfer_stage_cleanup_preserves_unknown_or_replaced_data(self):
        stage='folder/IPSync-传输暂存-'+'b'*32
        self.put(stage,None)
        with ws.adapter(self.console,self.scope) as storage:
            row=storage.entry(stage)
            moved={'id':'known','directory':False,'path':stage+'/old.txt'}
            deletes=[]
            self.put(stage+'/unrelated.txt',b'keep me')
            with self.assertRaisesRegex(nd.core.SyncError,'未知内容'):
                storage.finish_transfer_stage(stage,row['id'],moved,guard=lambda:None,
                    lookup=lambda:storage.entry(stage),contents=lambda:storage.list(stage),
                    delete=deletes.append)
            self.assertEqual(self.entries[stage+'/unrelated.txt']['raw'],b'keep me')
            # Same path but a new provider ID is not owned by the task.
            self.put(stage,None)
            with self.assertRaisesRegex(nd.core.SyncError,'标识已变化'):
                storage.finish_transfer_stage(stage,row['id'],moved,guard=lambda:None,
                    lookup=lambda:storage.entry(stage),contents=lambda:storage.list(stage),
                    delete=deletes.append)
            self.assertEqual(deletes,[])

    def test_read_edit_create_download_preview_and_properties(self):
        raw=self.call('read','folder/a.txt')
        self.assertEqual(raw['text'],'abc')
        self.call('save','folder/a.txt',confirm=True,version=raw['version'],text='changed',encoding='utf-8')
        self.assertEqual(self.entries['folder/a.txt']['raw'],b'changed')
        self.assertEqual(set(self.entries),{'folder','folder/a.txt'})
        self.call('create','folder/new.txt',confirm=True,text='new content')
        self.assertEqual(self.entries['folder/new.txt']['raw'],b'new content')
        prop=self.call('properties','folder',calculate=True)
        self.assertEqual(prop['files'],2)
        payload,name=self.call('download','folder',directory=True)
        try:
            self.assertEqual(name,'folder.zip')
            with zipfile.ZipFile(payload.file) as z:self.assertEqual(z.read('folder/a.txt'),b'changed')
        finally:payload.close()
        payload,name=self.call('workspace_batch_download','folder',items=[{'path':'folder/a.txt','directory':False},{'path':'folder/new.txt','directory':False}])
        try:
            with zipfile.ZipFile(payload.file) as z:self.assertEqual(z.read('new.txt'),b'new content')
        finally:payload.close()
        with self.assertRaises(nd.core.SyncError):self.call('save','folder/a.txt',confirm=True,version=raw['version'],text='stale')
        self.put('image.png',b'\x89PNG\r\n\x1a\n123456789')
        result,kind=sm.image_preview(self.console,{**self.scope,'path':'image.png'})
        try:self.assertEqual(kind,'image/png')
        finally:result.close()
    def test_create_empty_text_dotfile_and_explicit_empty(self):
        self.call('create','folder/empty.txt',confirm=True)
        self.assertEqual(self.entries['folder/empty.txt']['raw'],b'')
        with patch.object(nd.Client,'stream_download',side_effect=AssertionError('empty object does not need a download URL')):
            self.assertEqual(self.call('read','folder/empty.txt')['text'],'')
        self.call('create','folder/.env',confirm=True,text='KEY=value')
        self.assertEqual(self.entries['folder/.env']['raw'],b'KEY=value')
        self.call('create','folder/blank.txt',confirm=True,empty=True)
        self.assertEqual(self.entries['folder/blank.txt']['raw'],b'')
        self.call('create','folder/empty.xlsx',confirm=True,empty=True)
        self.assertEqual(self.entries['folder/empty.xlsx']['raw'],b'')
        self.call('create','folder/README',confirm=True,text='read me')
        self.assertEqual(self.entries['folder/README']['raw'],b'read me')
        with self.assertRaises(nd.core.SyncError):self.call('create','folder/blank.txt',confirm=True,text='overwrite')
        self.assertEqual(self.entries['folder/blank.txt']['raw'],b'')

    def test_queue_upload_copy_archive_and_hash(self):
        self.call('ensure_dir','folder/sub',confirm=True)
        data=b'contents'
        job=self.call('workspace_enqueue','folder/sub/new.txt',kind='upload',size=len(data),confirm=True)
        self.call('workspace_upload_chunk',id=job['id'],offset=0,content=base64.b64encode(data).decode())
        self.call('workspace_upload_finish',id=job['id']);self.wait(job)
        self.assertEqual(self.entries['folder/sub/new.txt']['raw'],data)
        job=self.call('workspace_enqueue','copied',kind='copy',source={**self.scope,'path':'folder'},directory=True,confirm=True)
        self.wait(job)
        self.assertEqual(self.entries['copied/sub/new.txt']['raw'],data)
        self.assertIn('folder/a.txt',self.entries)
        job=self.call('workspace_enqueue','copied.zip',kind='compress',source_path='copied',directory=True,confirm=True)
        self.wait(job)
        with zipfile.ZipFile(io.BytesIO(self.entries['copied.zip']['raw'])) as z:self.assertEqual(z.read('copied/sub/new.txt'),data)
        job=self.call('workspace_enqueue','restored',kind='extract',source_path='copied.zip',confirm=True)
        self.wait(job)
        self.assertEqual(self.entries['restored/copied/sub/new.txt']['raw'],data)
        result=self.call('workspace_hash','folder/a.txt')
        self.assertEqual(result['sha256'],nd.core.digest(b'abc'))
    def test_recycle_restore_and_direct_delete(self):
        selected=[{'path':'folder/a.txt','directory':False,'item_id':self.entries['folder/a.txt']['id']}]
        plan=self.call('workspace_delete_plan',items=selected)
        self.call('workspace_recycle',items=selected,token=plan['token'],confirm=True)
        self.assertNotIn('folder/a.txt',self.entries)
        result=self.call('workspace_recycle_list',page=1,page_size=20)
        item=result['items'][0]
        self.call('workspace_restore',id=item['id'],confirm=True)
        self.assertEqual(self.entries['folder/a.txt']['raw'],b'abc')
        plan=self.call('workspace_delete_plan',items=selected,permanent=True)
        self.call('workspace_delete_permanent',items=selected,token=plan['token'],confirm=True,permanent_confirm=True)
        self.assertNotIn('folder/a.txt',self.entries)
    def test_native_folder_delete_is_top_level_and_fast(self):
        for i in range(40):
            self.put('folder/sub'+str(i),None);self.put('folder/sub'+str(i)+'/a.txt',b'abc')
        self.list_calls.clear()
        with ws.adapter(self.console,self.scope) as storage:legacy=ws.rows(storage,'folder',True)
        legacy_calls=len(self.list_calls)
        self.assertEqual(len(legacy),82);self.assertGreaterEqual(legacy_calls,42)
        selected=[{'path':'folder','directory':True,'item_id':self.entries['folder']['id']}]
        self.list_calls.clear();self.mutation_calls.clear()
        plan=self.call('workspace_delete_plan',items=selected,permanent=True)
        self.assertTrue(plan['native_recursive']);self.assertTrue(plan['contains_directories']);self.assertFalse(plan['bytes_known'])
        self.assertEqual(plan['count'],1);self.assertEqual(self.list_calls,['']);self.assertTrue(plan['large'])
        result=self.call('workspace_delete_permanent',items=selected,token=plan['token'],confirm=True,permanent_confirm=True,large_confirm=True,native_recursive_confirm=True)
        self.assertEqual(result['count'],1);self.assertTrue(result['provider_recovery']);self.assertFalse(self.entries)
        self.assertEqual(self.mutation_calls,[('delete','folder',selected[0]['item_id'],None)])
        self.assertTrue(all(p=='' for p in self.list_calls),self.list_calls)
        self.assertLessEqual(len(self.list_calls),6)
        self.assertLess(len(self.list_calls),legacy_calls)
        print(f'native delete fixture: {legacy_calls} recursive listings vs {len(self.list_calls)} top-level listings + 1 native mutation')

    def test_native_recycle_restores_only_same_identity(self):
        self.put('folder/sub',None);self.put('folder/sub/data',b'bytes')
        chosen={'path':'folder','directory':True,'item_id':self.entries['folder']['id']}
        plan=self.call('workspace_delete_plan',items=[chosen]);self.mutation_calls.clear()
        with self.assertRaises(nd.core.SyncError):self.call('workspace_recycle',items=[chosen],token=plan['token'],confirm=True)
        self.assertFalse(self.mutation_calls)
        self.list_calls.clear()
        self.call('workspace_recycle',items=[chosen],token=plan['token'],confirm=True,native_recursive_confirm=True)
        record=self.call('workspace_recycle_list')['items'][0];trash=record['trash']
        self.assertTrue(record['native_recursive']);self.assertEqual(record['count'],1)
        self.assertEqual(self.mutation_calls,[('rename','folder',chosen['item_id'],trash)])
        self.assertTrue(all(p=='' for p in self.list_calls),self.list_calls)
        self.assertEqual(self.entries[trash+'/sub/data']['raw'],b'bytes')
        saved=self.entries[trash].copy();self.put(trash,None);self.mutation_calls.clear()
        with self.assertRaises(nd.core.SyncError):self.call('workspace_restore',id=record['id'],confirm=True)
        with self.assertRaises(nd.core.SyncError):self.call('workspace_purge',id=record['id'],confirm=True,native_recursive_confirm=True)
        self.assertFalse(self.mutation_calls);self.assertIn(trash,self.entries)
        self.entries[trash]=saved
        self.call('workspace_restore',id=record['id'],confirm=True)
        self.assertEqual(self.entries['folder/sub/data']['raw'],b'bytes')
        self.assertFalse(self.call('workspace_recycle_list')['items'])

    def test_native_plan_rejects_changed_id_and_nested_recovery(self):
        selected=[{'path':'folder/a.txt','directory':False,'item_id':self.entries['folder/a.txt']['id']}]
        plan=self.call('workspace_delete_plan',items=selected,permanent=True)
        self.put('folder/a.txt',b'abc');self.mutation_calls.clear()
        with self.assertRaises(nd.core.SyncError):self.call('workspace_delete_permanent',items=selected,token=plan['token'],confirm=True,permanent_confirm=True)
        self.assertFalse(self.mutation_calls)
        with self.assertRaises(nd.core.SyncError):self.call('workspace_delete_plan',items=[{'path':'folder/a.txt','directory':False}])
        selected[0]['item_id']=self.entries['folder/a.txt']['id'];plan=self.call('workspace_delete_plan',items=selected)
        self.call('workspace_recycle',items=selected,token=plan['token'],confirm=True)
        with self.assertRaises(nd.core.SyncError):self.call('workspace_delete_plan',items=[{'path':'folder','directory':True,'item_id':self.entries['folder']['id']}])
        self.assertIn('folder',self.entries)

    def test_native_purge_requires_recursive_confirmation(self):
        selected=[{'path':'folder','directory':True,'item_id':self.entries['folder']['id']}]
        plan=self.call('workspace_delete_plan',items=selected)
        self.call('workspace_recycle',items=selected,token=plan['token'],confirm=True,native_recursive_confirm=True)
        record=self.call('workspace_recycle_list')['items'][0];self.mutation_calls.clear()
        with self.assertRaises(nd.core.SyncError):self.call('workspace_purge',id=record['id'],confirm=True)
        plan=self.call('workspace_recycle_clear_plan')
        self.assertEqual(plan['netdisk_count'],1);self.assertTrue(plan['native_recursive'])
        with self.assertRaises(nd.core.SyncError):self.call('workspace_recycle_clear',token=plan['token'],confirm=True)
        self.list_calls.clear()
        result=self.call('workspace_recycle_clear',token=plan['token'],confirm=True,native_recursive_confirm=True)
        self.assertEqual(result['cleared'],1);self.assertFalse(self.entries)
        self.assertEqual(self.mutation_calls,[('delete',record['trash'],selected[0]['item_id'],None)])
        self.assertTrue(all(p=='' for p in self.list_calls))
    def test_share_media_and_editor(self):
        import share_links,media_preview,editor_bridge
        shares=share_links.Shares(self.console)
        link=shares.manage({**self.scope,'action':'create','path':'folder/a.txt','directory':False,'minutes':10})
        self.assertNotIn('test-secret',str(link))
        status,payload,kind,name=shares.serve(link['token'],'download=1')
        try:self.assertEqual(status,200);self.assertEqual(payload.file.read(),b'abc')
        finally:payload.close()
        self.put('sample.mp3',b'0123456789')
        @contextmanager
        def provider_range(client,row,range_header=None,**kwargs):
            self.assertEqual(range_header,'bytes=2-5')
            self.assertEqual(row['path'],'sample.mp3')
            response=SimpleNamespace(status_code=206,headers={'Content-Length':'4','Content-Range':'bytes 2-5/10'},iter_content=lambda n:iter([b'2345']))
            yield response,'https://drive.quark.cn/object'
        with patch.object(nd.Client,'open_download_response',provider_range),media_preview.open_media(self.console,self.scope,'sample.mp3','bytes=2-5') as response:
            status,length,content_range,chunks,seekable=response
            self.assertEqual((status,length,content_range,b''.join(chunks)),(206,4,'bytes 2-5/10',b'2345'))
        bridge=editor_bridge.Bridge(self.console)
        info=bridge.start({**self.scope,'kind':'text','path':'folder/a.txt'})
        session=bridge.get(info['session'])
        bridge.save(session,b'editor text')
        self.assertEqual(bridge.read(session),b'editor text')
        with ws.adapter(self.console,self.scope) as storage:storage.client.cfg['credential']='__pus=rotated'
        self.assertEqual(bridge.read(session),b'editor text')
        nd.manage(self.console,{'action':'save','id':self.ident,'config':{'credential':'__pus=different'}})
        with self.assertRaises(nd.core.SyncError):bridge.read(session)
        with self.assertRaises(nd.core.SyncError):shares.serve(link['token'],'download=1')
    def test_table_editor_and_readonly_document_preview(self):
        from openpyxl import Workbook, load_workbook
        self.put('rows.csv',b'a,b\r\n1,2\r\n')
        csv_id=self.entries['rows.csv']['id']
        result=self.call('read','rows.csv',item_id=csv_id)
        self.assertEqual(result['text'],'a,b\r\n1,2\r\n')
        # Grid editor submits original serialized CSV and original encoding.
        self.call('save','rows.csv',item_id=csv_id,version=result['version'],text='a,b\r\n1,3\r\n',encoding=result['encoding'],confirm=True)
        self.assertEqual(self.entries['rows.csv']['raw'],b'a,b\r\n1,3\r\n')
        wb=Workbook();ws1=wb.active;ws1['A1']='original';ws1['B1']='=SUM(1,2)';ws2=wb.create_sheet('second');ws2['A1']='keep'
        out=io.BytesIO();wb.save(out);wb.close();self.put('grid.xlsx',out.getvalue())
        grid_id=self.entries['grid.xlsx']['id']
        result=self.call('read','grid.xlsx',item_id=grid_id)
        self.assertEqual(result['rows'][0][:2],['original','=SUM(1,2)'])
        self.assertEqual(result['sheets'],['Sheet','second'])
        self.assertTrue(result['editable'])
        summary=self.call('office_preview','grid.xlsx',item_id=grid_id,sheet=1)
        self.assertEqual(summary['rows'][0][0],'keep');self.assertFalse(summary['editable'])
        self.call('save','grid.xlsx',item_id=grid_id,version=result['version'],changes=[{'sheet':0,'row':1,'col':1,'value':'edited'},{'sheet':1,'row':1,'col':1,'value':'second edit'}],confirm=True)
        wb=load_workbook(io.BytesIO(self.entries['grid.xlsx']['raw']))
        try:self.assertEqual((wb.worksheets[0]['A1'].value,wb.worksheets[0]['B1'].value,wb.worksheets[1]['A1'].value),('edited','=SUM(1,2)','second edit'))
        finally:wb.close()
        doc=io.BytesIO()
        with zipfile.ZipFile(doc,'w') as z:z.writestr('word/document.xml','<p><t>云盘文档</t></p>')
        self.put('word.docx',doc.getvalue())
        self.assertEqual(self.call('office_preview','word.docx',item_id=self.entries['word.docx']['id'])['text'],'云盘文档')
        self.put('book.pdf',b'%PDF-1.4\n% mock provider body')
        payload,name=self.call('preview_download','book.pdf',item_id=self.entries['book.pdf']['id'])
        try:self.assertEqual((name,payload.file.read()),('book.pdf',b'%PDF-1.4\n% mock provider body'))
        finally:payload.close()

    def test_editor_preview_identity_and_account_version(self):
        import editor_bridge
        old=self.entries['folder/a.txt']['id']
        result=self.call('read','folder/a.txt',item_id=old)
        self.put('folder/a.txt',b'abc')
        replacement=self.entries['folder/a.txt']['id']
        bridge=editor_bridge.Bridge(self.console)
        for action in (lambda:self.call('read','folder/a.txt',item_id=old),
                       lambda:self.call('save','folder/a.txt',version=result['version'],text='bad',confirm=True),
                       lambda:bridge.start({**self.scope,'kind':'text','path':'folder/a.txt','item_id':old})):
            with self.assertRaises(nd.core.SyncError):action()
        result=self.call('read','folder/a.txt',item_id=replacement)
        with ws.adapter(self.console,self.scope) as adapter:adapter.client.cfg['credential']='__pus=automatic-refresh'
        # Automatic credential refresh may not invalidate an editor version.
        self.assertEqual(self.call('read','folder/a.txt',item_id=replacement)['version'],result['version'])
        nd.manage(self.console,{'action':'save','id':self.ident,'config':{'credential':'__pus=new-account'}})
        with self.assertRaises(nd.core.SyncError):self.call('save','folder/a.txt',version=result['version'],text='bad',confirm=True)
        self.assertEqual(self.entries['folder/a.txt']['raw'],b'abc')
        for path,raw in (('book.pdf',b'%PDF-1.4'),('image.png',b'\x89PNG\r\n\x1a\n')):
            self.put(path,raw);item_id=self.entries[path]['id'];self.put(path,raw)
            with self.assertRaises(nd.core.SyncError):self.call('preview_download',path,item_id=item_id)
            if path.endswith('.png'):
                with self.assertRaises(nd.core.SyncError):sm.image_preview(self.console,{**self.scope,'path':path,'item_id':item_id})
                with patch.object(nd.Client,'browser_download_url',return_value='https://cdn.example/secret') as direct:
                    self.assertIsNone(sm.direct_media_url(self.console,{**self.scope,'path':path,'item_id':item_id})['url'])
                    direct.assert_not_called()

    def test_onlyoffice_native_editor_callback(self):
        import editor_bridge as eb
        self.put('deck.pptx',b'original')
        bridge=eb.Bridge(self.console);bridge.configure({'office_url':'https://docs.example','sync_url':'https://sync.example','secret':'long-test-secret-key'})
        token=bridge.handle({**self.scope,'action':'start','kind':'office','path':'deck.pptx','item_id':self.entries['deck.pptx']['id']})['session']
        session=bridge.get(token,'office');config=bridge.office_config(session,token)
        self.assertEqual(config['config']['documentType'],'slide')
        self.assertNotIn('__pus',str(config));self.assertEqual(bridge.office_read(session),b'original')
        obj={'key':session['key'],'status':6,'url':'https://docs.example/cache/result.pptx'}
        auth='Bearer '+eb.sign({'payload':obj},'long-test-secret-key')
        with patch.object(eb.requests,'get') as get:
            response=get.return_value.__enter__.return_value;response.status_code=200;response.iter_content.return_value=[b'edited']
            self.assertEqual(bridge.callback(token,obj,auth),{'error':0})
            self.assertEqual(self.entries['deck.pptx']['raw'],b'edited')
            self.assertEqual(bridge.office_read(session),b'edited')
            # Same-path, same-bytes replacement must reject an Office callback.
            self.put('deck.pptx',b'edited')
            response.iter_content.return_value=[b'overwrite']
            self.assertEqual(bridge.callback(token,obj,auth),{'error':1})
            self.assertEqual(self.entries['deck.pptx']['raw'],b'edited')

    def test_cross_storage_move_and_revision(self):
        st=self.call('stat','folder/a.txt',netdisk_transfer=True,move_check=True,item_id=self.entries['folder/a.txt']['id'])
        self.assertTrue(st['version'].startswith('native-workspace-meta:'))
        self.call('move','folder/a.txt',item_id=self.entries['folder/a.txt']['id'],target='to-local.txt',destination=self.local,version=st['version'],confirm=True)
        self.assertNotIn('folder/a.txt',self.entries)
        self.assertEqual((self.root/'unified-files'/'to-local.txt').read_bytes(),b'abc')
        st=sm.handle(self.console,{**self.local,'action':'stat','path':'to-local.txt','netdisk_transfer':True})
        sm.handle(self.console,{**self.local,'action':'move','path':'to-local.txt','target':'returned.txt','destination':self.scope,'version':st['version'],'confirm':True})
        self.assertEqual(self.entries['returned.txt']['raw'],b'abc')
        self.assertFalse((self.root/'unified-files'/'to-local.txt').exists())
        old=ws.seal(self.console,self.scope)
        with ws.adapter(self.console,self.scope) as storage:storage.client.cfg['credential']='__pus=rotated'
        self.assertEqual(old,ws.seal(self.console,self.scope))
        nd.manage(self.console,{'action':'save','id':self.ident,'config':{'credential':'__pus=different'}})
        self.assertNotEqual(old,ws.seal(self.console,self.scope))

if __name__=='__main__':unittest.main()
