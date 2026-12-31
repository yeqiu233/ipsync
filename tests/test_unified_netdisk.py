"""Native cloud endpoints use the actual unified Manager and provider adapter."""
import io
import copy
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import netdisk as nd
import netdisk_upload
import unified_sync as u
import unified_stream as stream
import sync_protection as protection
import sync_safety as safety

class UnifiedNetdiskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        cfg=self.root/'config.yaml';cfg.write_text('{}',encoding='utf-8')
        self.console=SimpleNamespace(data=self.root,lock=threading.RLock(),file_write_lock=threading.RLock(),stop=threading.Event(),path=lambda:cfg)
        self.addCleanup(self.console.stop.set)
        self.manager=u.Manager(self.console)
        self.ident=nd.manage(self.console,{'action':'save','config':{'provider':'quark','root':'0','label':'Netdisk','credential':'__pus=private-test-cookie'}})['entry']['id']
        self.cloud={'service':'netdisk','profile_id':self.ident,'path':'cloud'}
        self.local={'service':'local','profile_id':'unified-files','path':'local'}
        self.localstore=u.Local(self.root,'unified-files');self.localstore.mkdir('local')
        self.entries={};self.counter=0;self.reads=[]
        self.put('cloud',None);self.put('archive',None)
        def listing(client,path):
            return [{'path':q,'name':q.rsplit('/',1)[-1],'id':v['id'],'directory':v['raw'] is None,'size':len(v['raw']) if v['raw'] is not None else None,'modified':v['modified']} for q,v in self.entries.items() if q.rpartition('/')[0]==path]
        def mkdir(client,path):
            if path in self.entries:nd.fail('collision')
            self.put(path,None)
        def mutate(client,action,path,item_id,target=None):
            if self.entries[path]['id']!=item_id:nd.fail('stale ID')
            children=[q for q in self.entries if q==path or q.startswith(path+'/')]
            if action=='delete':
                for q in children:del self.entries[q]
            else:
                if target in self.entries:nd.fail('collision')
                for q in children:self.entries[target+q[len(path):]]=self.entries.pop(q)
            return {'submitted':True}
        def download(client,row,write,limit=float('inf'),*,stop=lambda:False):
            self.reads.append(row['path'])
            v=self.entries[row['path']]
            assert v['id']==row['id'] and v['raw'] is not None
            if stop():nd.fail('stopped')
            assert len(v['raw'])<=limit
            write(v['raw']);return len(v['raw'])
        def upload(client,path,body,size,*,stop=lambda:False,progress=lambda n:None):
            if stop() or path in self.entries:nd.fail('cancelled or collision')
            body.seek(0);raw=body.read();assert len(raw)==size
            self.put(path,raw);progress(size);return {'submitted':True}
        for obj,name,side in [(nd.Client,'list',listing),(nd.Client,'mkdir',mkdir),(nd.Client,'mutate',mutate),(nd.Client,'stream_download',download),(netdisk_upload,'upload',upload)]:
            p=patch.object(obj,name,side);p.start();self.addCleanup(p.stop)
    def put(self,path,raw,modified='2026-01-01T00:00:00+00:00'):
        self.counter+=1;self.entries[path]={'id':str(self.counter),'raw':raw,'modified':modified}
    def add(self,mode,a=None,b=None,**extra):
        payload={'name':mode,'mode':mode,'a':a or self.local,'b':b or self.cloud,'directory':True,'interval':2,'enabled':False,'initial':'safe','mirror':False,'sync_options':{'stable_seconds':0},**extra}
        result=self.manager.handle({'action':'save','job':payload})
        return self.manager.jobs[result['job']['id']]
    def run_job(self,job):
        # The scheduler executes a private task draft, not the persisted object.
        draft=copy.deepcopy(job)
        baseline,conflicts,changed,message=self.manager.execute(draft,None)
        job.update(baseline=baseline,conflicts=conflicts)
        for key in ('root_identities','dir_baseline','index_a','index_b','last_full','group_indexes','fanout_states'):
            if key in draft:job[key]=draft[key]
        return changed
    def test_connections_picker_and_local_oneway_verified_overwrite(self):
        connections=self.manager.handle({'action':'connections'})
        self.assertEqual(connections['netdisk'][0]['id'],self.ident)
        self.assertNotIn('private-test-cookie',str(connections))
        rows=self.manager.handle({'action':'browse','endpoint':{**self.cloud,'path':''}})['entries']
        self.assertEqual({r['name'] for r in rows},{'cloud','archive'})
        self.manager.handle({'action':'file','endpoint':self.cloud,'operation':{'action':'mkdir','path':'cloud/new','confirm':True}})
        self.assertIn('cloud/new',self.entries)
        job=self.add('oneway')
        self.assertEqual(job['interval'],30);self.assertTrue(job['b']['netdisk_revision'])
        self.localstore.locate('local/x.txt').write_bytes(b'first')
        self.assertEqual(self.run_job(job),1)
        self.assertEqual(self.entries['cloud/x.txt']['raw'],b'first')
        self.localstore.locate('local/x.txt').write_bytes(b'second')
        job['_force_full']=True;self.assertEqual(self.run_job(job),1)
        self.assertEqual(self.entries['cloud/x.txt']['raw'],b'second')
        record=next(r for r in protection.records(self.root,job['id']) if r['reason']=='overwrite')
        self.assertFalse(any('IPSync-恢复-' in q or '.ipsync-' in q for q in self.entries))
        self.manager.handle({'action':'sync_history_restore','id':job['id'],'record':record['id'],'side':'b','path':'restored.txt','confirm':True})
        self.assertEqual(self.entries['cloud/restored.txt']['raw'],b'first')
    def test_failed_overwrite_preserves_original_cloud_file(self):
        job=self.add('oneway',sync_options={'stable_seconds':0,'file_retries':0})
        self.localstore.locate('local/x.txt').write_bytes(b'old')
        self.run_job(job)
        self.localstore.locate('local/x.txt').write_bytes(b'new');job['_force_full']=True
        original=nd.Client.mutate
        def fail_publish(client,action,path,item_id,target=None):
            if action=='rename' and path.startswith('cloud/.ipsync-sync-') and target=='cloud/x.txt':
                nd.fail('simulated publish failure')
            return original(client,action,path,item_id,target)
        with patch.object(nd.Client,'mutate',fail_publish):
            with self.assertRaises(nd.core.SyncError):self.run_job(job)
        self.assertEqual(self.entries['cloud/x.txt']['raw'],b'old')
        stage=next(q for q in self.entries if q.startswith('cloud/.ipsync-sync-'))
        self.assertEqual(self.entries[stage]['raw'],b'new')
        self.assertTrue(stream.excluded(stage,[]))
    def test_twoway_cloud_read_write_delete_and_recovery_exclusion(self):
        self.put('cloud/x.txt',b'cloud');self.put('cloud/y.txt',b'keep')
        self.put('cloud/IPSync-恢复-abc.txt',b'private')
        self.put('cloud/IPSync-移动恢复-xyz.txt',b'private')
        self.put('cloud/IPSync-解压暂存-abc',None)
        self.put('cloud/IPSync-解压暂存-abc/z.txt',b'private')
        job=self.add('twoway',mirror=True,sync_options={'stable_seconds':0,'delete_count':0,'delete_percent':0,'delete_mib':0})
        self.run_job(job);self.assertEqual(self.localstore.locate('local/x.txt').read_bytes(),b'cloud')
        self.assertEqual(set(p.name for p in self.localstore.locate('local').iterdir()),{'x.txt','y.txt'})
        self.localstore.locate('local/x.txt').write_bytes(b'local');job['_force_full']=True
        self.run_job(job);self.assertEqual(self.entries['cloud/x.txt']['raw'],b'local')
        self.localstore.locate('local/x.txt').unlink()
        self.run_job(job);self.assertNotIn('cloud/x.txt',self.entries)
        self.assertIn('cloud/y.txt',self.entries)
        self.assertTrue(any(r['reason']=='delete' for r in protection.records(self.root,job['id'])))
    def test_archive_both_directions_and_history_catalog(self):
        self.localstore.locate('local/x.txt').write_bytes(b'one')
        job=self.add('archive',b={**self.cloud,'path':'archive/local.zip'},archive_options={'policy':'overwrite','resume_upload':False})
        self.run_job(job)
        self.assertEqual(zipfile.ZipFile(io.BytesIO(self.entries['archive/local.zip']['raw'])).read('local/x.txt'),b'one')
        self.localstore.locate('local/x.txt').write_bytes(b'two')
        self.run_job(job)
        self.assertEqual(zipfile.ZipFile(io.BytesIO(self.entries['archive/local.zip']['raw'])).read('local/x.txt'),b'two')
        run=job['archive_history'][-1];record=run['files'][0]
        result=self.manager.handle({'action':'archive_catalog','id':job['id'],'stamp':run['stamp'],'slot':record['slot'],'digest':record['digest']})
        self.assertTrue(any(x['name']=='local/x.txt' for x in result['items']))
        # Independent job source is disjoint from the first backup destination.
        self.put('cloud/z.txt',b'from cloud')
        self.put('cloud/IPSync-解压暂存-x',None)
        source=self.add('archive',a=self.cloud,b={**self.local,'path':'cloud.zip'},archive_options={'policy':'overwrite','resume_upload':False,'fast_check':True})
        self.assertNotIn('fast_check',source['archive_options'])
        self.run_job(source)
        with zipfile.ZipFile(self.localstore.locate('cloud.zip')) as z:
            self.assertEqual(z.read('cloud/z.txt'),b'from cloud')
            self.assertFalse(any('IPSync-解压暂存-' in q for q in z.namelist()))
    def test_direct_archive_without_provider_hash_avoids_download(self):
        self.localstore.locate('local/x.txt').write_bytes(b'first')
        job=self.add('archive',b={**self.cloud,'path':'archive/fast.zip'},archive_options={'policy':'timestamp'})
        self.assertEqual(job['archive_options']['verification_mode'],'direct')
        self.assertEqual(self.run_job(job),1)
        record=job['archive_history'][-1]['files'][0]
        self.assertEqual(record['verification'],'submitted')
        self.assertEqual(self.reads,[])
        self.assertEqual(zipfile.ZipFile(io.BytesIO(self.entries[record['path']]['raw'])).read('local/x.txt'),b'first')

    def test_direct_archive_does_not_download_for_provider_hash(self):
        import hashlib
        self.localstore.locate('local/x.txt').write_bytes(b'first')
        job=self.add('archive',b={**self.cloud,'path':'archive/hashed.zip'},archive_options={'policy':'timestamp'})
        listing=nd.Client.list
        def with_hash(client,path):
            rows=listing(client,path)
            for row in rows:
                if not row['directory']:
                    row['md5']=hashlib.md5(self.entries[row['path']]['raw']).hexdigest()
            return rows
        with patch.object(nd.Client,'list',with_hash):
            self.assertEqual(self.run_job(job),1)
            record=job['archive_history'][-1]['files'][0]
            self.assertEqual(record['verification'],'submitted')
            self.assertFalse(self.reads)
            upload=netdisk_upload.upload
            def corrupt(client,path,body,size,**kw):
                result=upload(client,path,body,size,**kw)
                raw=self.entries[path]['raw'];self.entries[path]['raw']=bytes([raw[0]^1])+raw[1:]
                return result
            with patch.object(netdisk_upload,'upload',side_effect=corrupt):
                self.assertEqual(self.run_job(job),1)
            # Ordinary uploads deliberately trust the provider's upload result.
            self.assertFalse(self.reads)
            self.assertTrue(job['archive_history'][-1]['complete'])

    def test_old_full_and_overwrite_and_retention_settings_use_direct_upload(self):
        for i,opts in enumerate(({'verification_mode':'full','policy':'timestamp'},{'verification_mode':'fast','policy':'overwrite'},
                                 {'verification_mode':'fast','policy':'timestamp','keep_count':1})):
            self.localstore.locate('local/x.txt').write_bytes(str(i).encode())
            if i: self.manager.jobs.pop(job['id'])
            job=self.add('archive',b={**self.cloud,'path':'archive/full-'+str(i)+'.zip'},archive_options=opts)
            self.reads.clear()
            self.assertEqual(self.run_job(job),1)
            record=job['archive_history'][-1]['files'][0]
            self.assertEqual(record['verification'],'submitted')
            self.assertNotIn(record['path'],self.reads)

    def test_eleven_separate_ssh_tar_uploads_continue_and_restart_all_slots(self):
        import shlex
        import subprocess
        import tarfile
        import server_storage as servers
        from test_unified_server_picker import sftp_fixture
        source=(self.root/'server').resolve();source.mkdir()
        names=['file-%02d.txt'%i for i in range(1,12)]
        for name in names:(source/name).write_text(name)
        commands=[]
        def native_tar(channel,command):
            args=shlex.split(command.decode())
            if args[:1]==['LC_ALL=C']:args=args[1:]
            if args[:3]!=['tar','-cf','-'] or args[-3:-1]!=['-C',str(source)] or args[-1] not in ['./'+name for name in names]:return False
            commands.append(args[-1])
            def send():
                try:
                    result=subprocess.run(args,capture_output=True,timeout=10)
                    channel.sendall(result.stdout)
                    if result.stderr:channel.sendall_stderr(result.stderr)
                    channel.send_exit_status(result.returncode)
                finally:channel.close()
            threading.Thread(target=send,daemon=True).start();return True
        # Use the real native SSH tar + NetdiskStorage adapter; the network
        # provider's listing, upload, and download endpoints are simulated.
        ident=nd.manage(self.console,{'action':'save','config':{'provider':'tianyi','root':'0','label':'天翼测试','credential':'sessionKey=fixture'}})['entry']['id']
        with sftp_fixture(source,exec_handler=native_tar) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
            cfg=dict(label='SFTP',category='server',protocol='sftp',host='127.0.0.1',port=port,username='fixture',password='fixture-password',root=str(source),timeout=5)
            server=servers.manage(self.console,{'action':'save','config':cfg,'trust_fingerprint':fingerprint})['id']
            job=self.add('archive',a=dict(service='server',profile_id=server,path=names[0]),b=dict(service='netdisk',profile_id=ident,path='archive'),
                         directory=False,archive_mode='separate',selections=[dict(path=name,directory=False) for name in names],
                         archive_options=dict(policy='timestamp',retries=0,reserve_mib=0,reconnect=False))
            upload=netdisk_upload.upload;attempts=[]
            def fail_once(client,path,*args,**kw):
                self.assertEqual(nd.transfer_workers(client),4)
                attempts.append(path)
                if path.endswith('/file-03.txt.tar.gz'):nd.fail('模拟天翼上传失败 HTTP 403')
                return upload(client,path,*args,**kw)
            with patch.object(netdisk_upload,'upload',side_effect=fail_once):
                with self.assertRaisesRegex(nd.core.SyncError,'已上传 10.*失败 1.*file-03.txt.*HTTP 403'):self.run_job(job)
            history=job['archive_history'][-1];stamp=history['stamp']
            self.assertFalse(history['complete']);self.assertEqual(len(history['files']),10)
            self.assertEqual(history['slot_results']['3']['state'],'error')
            self.assertIn('HTTP 403',history['slot_results']['3']['detail'])
            self.assertEqual(len(attempts),11);self.assertEqual(len(commands),11)
            self.assertFalse(history['spools'])
            old_ids={p:r['id'] for p,r in self.entries.items() if p.endswith('.tar.gz')}
            self.assertFalse(self.reads);attempts.clear()
            def track(client,path,*args,**kw):
                attempts.append(path);return upload(client,path,*args,**kw)
            with patch.object(netdisk_upload,'upload',side_effect=track):
                self.assertEqual(self.run_job(job),11)
            history=job['archive_history'][-1]
            self.assertNotEqual(history['stamp'],stamp);self.assertTrue(history['complete'])
            self.assertEqual(len(history['files']),11);self.assertEqual(len(commands),22)
            self.assertEqual(len(attempts),11);self.assertFalse(self.reads)
            self.assertTrue(all(self.entries[p]['id']==ident for p,ident in old_ids.items()))
            for name in names:
                raw=self.entries['archive/'+history['stamp']+'/'+name+'.tar.gz']['raw']
                with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as z:
                    self.assertEqual(z.extractfile('./'+name).read(),name.encode())
            self.assertFalse(history['spools'])

    def test_bind_revision_root_and_same_profile_reuse(self):
        job=self.add('oneway')
        self.localstore.locate('local/x.txt').write_bytes(b'x')
        self.run_job(job)
        self.entries['cloud']['id']='replacement-id'
        with self.assertRaisesRegex(nd.core.SyncError,'根目录标识变化'):self.run_job(job)
        # Explicit auth change must never silently redirect a saved task.
        nd.manage(self.console,{'action':'save','id':self.ident,'config':{'provider':'quark','root':'0','label':'Changed','credential':'__pus=new-account'}})
        with self.assertRaisesRegex(nd.core.SyncError,'网盘连接已变更'):self.run_job(job)
        with self.assertRaisesRegex(nd.core.SyncError,'网盘已变更|网盘连接已变更'):
            self.manager.handle({'action':'save','id':job['id'],'job':{k:v for k,v in job.items() if k in u.MIGRATION_FIELDS}})
        exported=self.manager.migration_export()
        with self.assertRaisesRegex(nd.core.SyncError,'未迁移或授权已变更'):
            self.manager.migration_prepare(exported,{}, {})
    def test_same_profile_disjoint_paths_and_alias_rejection(self):
        self.put('cloud/a.txt',b'x')
        self.put('other',None)
        job=self.add('oneway',a=self.cloud,b={**self.cloud,'path':'other'})
        with patch.object(self.manager,'open',wraps=self.manager.open) as opening:
            self.run_job(job)
            self.assertEqual(opening.call_count,1)
        self.assertEqual(self.entries['other/a.txt']['raw'],b'x')
        with self.assertRaisesRegex(nd.core.SyncError,'路径重复或重叠'):
            self.add('twoway',a=self.cloud,b={**self.cloud,'path':'cloud/child'})
        other=nd.manage(self.console,{'action':'save','config':{'provider':'quark','root':'other-root','label':'Alias','credential':'__pus=other-cookie'}})['entry']['id']
        with self.assertRaisesRegex(nd.core.SyncError,'同一网盘服务商'):
            self.add('twoway',a=self.cloud,b={**self.cloud,'profile_id':other,'path':'other'})
    def test_incremental_metadata_and_periodic_full_sha(self):
        fake=SimpleNamespace(kind='netdisk')
        self.assertIsNone(u.fingerprint(fake,{'id':'f','size':3,'modified':None}))
        self.assertIsNone(u.fingerprint(fake,{'id':'f','size':3,'modified':'invalid'}))
        self.put('cloud/x.txt',b'old')
        ep=self.manager.endpoint(self.cloud)
        with self.manager.open(ep,True) as storage:
            a=stream.snapshot(storage,'cloud',True,False,{},True,[],0,lambda:False)
            self.reads.clear()
            b=stream.snapshot(storage,'cloud',True,False,a[2],False,[],0,lambda:False)
            self.assertEqual(a[0],b[0]);self.assertEqual(self.reads,[])
            # Same metadata but changed bytes is caught by the next full round.
            self.entries['cloud/x.txt']['raw']=b'new'
            c=stream.snapshot(storage,'cloud',True,False,b[2],True,[],0,lambda:False)
            self.assertNotEqual(a[0],c[0])
            self.entries['cloud/x.txt']['modified']=None;self.reads.clear()
            stream.snapshot(storage,'cloud',True,False,c[2],False,[],0,lambda:False)
            self.assertEqual(self.reads,['cloud/x.txt'])

if __name__=='__main__':unittest.main()
