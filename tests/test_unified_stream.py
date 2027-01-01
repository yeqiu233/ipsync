import tempfile
import threading
import time
import unittest
import os
from pathlib import Path
from types import SimpleNamespace

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import unified_sync as u
import unified_stream as s

class StreamSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.a=u.Local(root,'local-tables')
        self.b=u.Local(root,'unified-files')
        self.a.mkdir('src')
        self.b.mkdir('dst')
        self.manager=SimpleNamespace(console=SimpleNamespace(stop=threading.Event(),data=root))
        self.job={'id':'test-stream','a':{'path':'src'},'b':{'path':'dst'},'directory':True,'mode':'twoway','initial':'safe','mirror':True,'baseline':{},'sync_options':{'stable_seconds':0}}

    def run_sync(self):
        baseline,conflicts,changed,message=s.execute(self.manager,self.job,self.a,self.b,None)
        self.job.update(baseline=baseline,conflicts=conflicts)
        return conflicts,changed,message

    def test_portable_names_block_before_any_write(self):
        self.a.locate('src/Config.txt').write_text('left')
        self.b.locate('dst/config.txt').write_text('right')
        self.a.locate('src/new.txt').write_text('new')
        with self.assertRaisesRegex(Exception,'跨平台文件名冲突'):self.run_sync()
        self.assertFalse(self.b.locate('dst/new.txt').exists())

    def test_empty_remote_style_directory_requires_approval(self):
        self.job['sync_options'].update(delete_count=0,delete_percent=0,delete_mib=0)
        for i in range(10):self.a.locate('src/f'+str(i)).write_text(str(i))
        self.run_sync()
        for i in range(10):self.a.locate('src/f'+str(i)).unlink()
        with self.assertRaisesRegex(Exception,'批量删除保护'):self.run_sync()
        self.assertEqual(len(self.job['_blocked_delete']['items']),10)
        self.assertTrue(self.b.locate('dst/f0').exists())

    def test_local_root_identity_replacement(self):
        import sync_safety
        self.job['root_identities']=sync_safety.identities([self.a,self.b],[self.job['a'],self.job['b']],True)
        self.a.locate('src').rename(self.a.locate('old-src'))
        self.a.mkdir('src')
        with self.assertRaisesRegex(Exception,'根目录标识变化'):
            sync_safety.check_roots(self.job,[self.a,self.b],[self.job['a'],self.job['b']])

    def test_local_existing_file_event_uses_targeted_scan(self):
        from unittest.mock import patch
        self.job['mirror']=False
        self.a.locate('src/x').write_text('old')
        self.run_sync()
        self.a.locate('src/x').write_text('new')
        self.job.update(_events_only=True,_events=[('a','x')])
        with patch.object(s,'snapshot',side_effect=AssertionError('unexpected full scan')):
            self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'new')
        self.a.locate('src/x').unlink()
        with patch.object(s,'snapshot',wraps=s.snapshot) as scan:
            self.run_sync()
            self.assertTrue(scan.called)

    def test_new_file_event_needs_no_full_scan_and_alias_still_protected(self):
        from unittest.mock import patch
        self.job['mirror']=False
        self.a.locate('src/old').write_text('old')
        self.run_sync()
        self.a.locate('src/new').write_text('new')
        self.job.update(_events_only=True,_events=[('a','new')])
        with patch.object(s,'snapshot',side_effect=AssertionError('unexpected directory scan')):
            self.run_sync()
        self.assertEqual(self.b.locate('dst/new').read_text(),'new')
        self.a.locate('src/Test').write_text('a')
        self.b.locate('dst/test').write_text('b')
        self.job['_events']=[('a','Test')]
        with self.assertRaisesRegex(Exception,'大小写或 Unicode'):
            self.run_sync()
        self.assertEqual(self.b.locate('dst/test').read_text(),'b')
        self.assertFalse(self.b.locate('dst/Test').exists())

    def test_rolling_audit_detects_same_metadata_change_and_completes(self):
        from unittest.mock import patch
        self.job['mirror']=False
        for i in range(6):self.a.locate('src/f'+str(i)).write_text('a')
        self.run_sync();self.run_sync()
        last=time.time()-7200
        self.job['last_full']=last
        p=self.a.locate('src/f5');st=p.stat();p.write_text('b');os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns))
        with patch.object(s,'AUDIT_ITEMS',2),patch.object(s,'scan_digest',wraps=s.scan_digest) as hashed:
            self.run_sync()
            self.assertEqual(self.job['last_full'],last)
            self.assertEqual(self.job['audit_remaining'],4)
            self.assertEqual(hashed.call_count,4)
            self.assertEqual(self.b.locate('dst/f5').read_text(),'a')
            self.run_sync()
            self.assertEqual(self.job['audit_remaining'],2)
            self.run_sync()
        self.assertEqual(self.b.locate('dst/f5').read_text(),'b')
        self.assertEqual(self.job['audit_remaining'],0)
        self.assertIsNone(self.job['audit_cursor'])
        self.assertGreater(self.job['last_full'],last)

    def test_multipeer_scan_reuses_unaffected_hash_indexes(self):
        import sync_group as g
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        job={**self.job,'mirror':False,'extra_peers':[{'path':'third'}],'baseline':{}}
        def run():
            baseline,conflicts,_,_=g.execute(self.manager,job,[self.a,self.b,c])
            job.update(baseline=baseline,conflicts=conflicts)
        for n in ('x','y'):
            self.a.locate('src/'+n).write_text(n)
        run();run()
        self.a.locate('src/x').write_text('updated')
        run()
        self.assertEqual(c.locate('third/x').read_text(),'updated')
        self.assertTrue(all('y' in cache and 'x' not in cache for cache in job['group_indexes']))

    def test_two_scan_workers_do_not_share_authenticated_session(self):
        from unittest.mock import patch
        import time
        active=set();lock=threading.Lock();parallel=[]
        a=SimpleNamespace(client=object());b=SimpleNamespace(client=object());same=SimpleNamespace(client=a.client)
        def fake(st,*args,**kwargs):
            with lock:
                self.assertNotIn(id(st.client),active)
                active.add(id(st.client));parallel.append(len(active))
            time.sleep(.035)
            with lock:active.remove(id(st.client))
            return st
        def request(st):return ((st,'',True,True,{},False,[],0,lambda:False),{})
        with patch.object(s,'snapshot',side_effect=fake):
            self.assertEqual(s.scan_many([request(a),request(same),request(b)]),[a,same,b])
        self.assertEqual(max(parallel),2)

    def test_sftp_scan_verifies_binding_then_hashes_large_file_remotely(self):
        import hashlib,subprocess,sync_delta
        from unittest.mock import patch
        root=self.manager.console.data/'hashfixture';root.mkdir()
        (root/'small').write_bytes(b'test')
        large=b'z'*(8*sync_delta.MIB)
        (root/'large').write_bytes(large)
        conn=SimpleNamespace(lstat=os.lstat,open=lambda p,m:open(p,m))
        remote=SimpleNamespace(sftp=True,conn=conn,absolute=lambda p:str(root/p),verify=lambda *a,**kw:True)
        storage=SimpleNamespace(kind='server',remote=remote)
        def ssh(remote,command,write,**kwargs):
            result=subprocess.run(command,shell=True,capture_output=True,check=True)
            write(result.stdout)
        with patch.object(sync_delta.backup,'ssh_command',side_effect=ssh):
            self.assertEqual(s.scan_digest(storage,'small',s.entry(storage,'small'),lambda:False),hashlib.sha256(b'test').hexdigest())
            self.assertTrue(remote._sync_scan_hash_verified)
            with patch.object(s,'digest',side_effect=AssertionError('large hash unnecessarily downloaded')):
                self.assertEqual(s.scan_digest(storage,'large',s.entry(storage,'large'),lambda:False),hashlib.sha256(large).hexdigest())

    def test_local_transfer_avoids_controller_spool(self):
        from unittest.mock import patch
        self.a.locate('src/x').write_bytes(b'x'*1024)
        with patch.object(s.tempfile,'SpooledTemporaryFile',side_effect=AssertionError('unexpected controller spool')):
            self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_bytes(),b'x'*1024)

    def test_group_subtree_delete_and_excluded_child_protection(self):
        import sync_group as g
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        job={**self.job,'extra_peers':[{'path':'third'}],'baseline':{},'sync_options':{'stable_seconds':0,'group_directory_delete':True,'exclude':['*.log']}}
        stores=[self.a,self.b,c]
        def run():
            baseline,conflicts,_,_=g.execute(self.manager,job,stores)
            job.update(baseline=baseline,conflicts=conflicts)
        for folder in ('src/tree','src/tree/nested','src/keep'):
            self.a.mkdir(folder)
        self.a.locate('src/tree/nested/x').write_text('x')
        self.a.locate('src/keep/y').write_text('y')
        run()
        self.b.locate('dst/keep/private.log').write_text('excluded')
        self.a.locate('src/tree/nested/x').unlink()
        self.a.locate('src/tree/nested').rmdir()
        self.a.locate('src/tree').rmdir()
        self.a.locate('src/keep/y').unlink()
        self.a.locate('src/keep').rmdir()
        run()
        self.assertFalse(self.b.locate('dst/tree').exists())
        self.assertFalse(c.locate('third/tree').exists())
        self.assertTrue(self.b.locate('dst/keep/private.log').exists())

    def test_group_empty_directory_delete_opt_in(self):
        import sync_group as g
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        job={**self.job,'extra_peers':[{'path':'third'}],'baseline':{},'sync_options':{'stable_seconds':0,'group_directory_delete':True}}
        self.a.mkdir('src/empty')
        stores=[self.a,self.b,c]
        def run():
            baseline,conflicts,_,_=g.execute(self.manager,job,stores,None)
            job.update(baseline=baseline,conflicts=conflicts)
        run()
        self.assertTrue(c.locate('third/empty').is_dir())
        self.a.locate('src/empty').rmdir()
        run()
        self.assertFalse(self.b.locate('dst/empty').exists())
        self.assertFalse(c.locate('third/empty').exists())

    def test_offline_only_creates_new_files_without_advancing_baseline(self):
        import sync_group as g
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        job={**self.job,'extra_peers':[{'path':'third'}],'baseline':{},'sync_options':{'stable_seconds':0,'offline_copy':True}}
        stores=[self.a,self.b,c]
        self.a.locate('src/old').write_text('original')
        baseline,_,_,_=g.execute(self.manager,job,stores)
        job['baseline']=baseline
        self.a.locate('src/new').write_text('new')
        self.a.locate('src/old').write_text('changed')
        with self.assertRaisesRegex(Exception,'未推进共同基线'):
            g.offline_copy(self.manager,job,[self.a,self.b,None])
        self.assertEqual(self.b.locate('dst/new').read_text(),'new')
        self.assertEqual(self.b.locate('dst/old').read_text(),'original')
        self.assertNotIn('new',job['baseline'])
        baseline,conflicts,_,_=g.execute(self.manager,job,stores)
        self.assertFalse(conflicts)
        self.assertEqual(c.locate('third/new').read_text(),'new')

    def test_workspace_pipeline_overlaps_reads_and_writes_and_cleans_failed_stage(self):
        from unittest.mock import patch
        import hashlib
        source=self.a;destination=self.b;source.locate('src/file').write_bytes(b'abcdef')
        wrote=threading.Event();original_entry=s.entry;original_digest=s.digest
        class Writer:
            def __init__(self,file):self.file=file
            def __enter__(self):return self
            def __exit__(self,*args):self.file.close()
            def write(self,data):self.file.write(data);wrote.set()
        class Remote:
            sftp=False;smb=True
            def __init__(self):self.conn=self
            def absolute(self,p):return p
            def protect_namespace(self,p):destination.locate(p)
            def verify(self,p,directory=False):return destination.locate(p).exists()
            def occupied(self,p):return destination.locate(p).exists()
            def open(self,p,mode):return Writer(destination.locate(p).open('xb'))
            def remove_entry(self,p):destination.locate(p).unlink()
            def rename_entry(self,p,q):destination.locate(p).rename(destination.locate(q))
        target=SimpleNamespace(kind='server',remote=Remote())
        def entry(storage,p):return original_entry(destination if storage is target else storage,p)
        def digest(storage,p,stop):return original_digest(destination if storage is target else storage,p,stop)
        good=True
        def producer(storage,p,write,stop):
            self.assertIs(storage,source);write(b'abc')
            self.assertTrue(wrote.wait(2),'upload must start before download completes')
            if not good:raise RuntimeError('source read failed')
            write(b'def')
        with patch.object(s,'entry',side_effect=entry),patch.object(s,'digest',side_effect=lambda a,p,stop:hashlib.sha256(destination.locate(p).read_bytes()).hexdigest()),patch.object(s,'stream',side_effect=producer):
            h=s.workspace_put(source,'src/file',target,'dst/good',job={},stop=lambda:False)
            self.assertEqual(h,hashlib.sha256(b'abcdef').hexdigest())
            good=False;wrote.clear()
            with self.assertRaisesRegex(RuntimeError,'source read failed'):
                s.workspace_put(source,'src/file',target,'dst/bad',job={},stop=lambda:False)
        self.assertEqual(destination.locate('dst/good').read_bytes(),b'abcdef')
        self.assertFalse(destination.locate('dst/bad').exists())
        self.assertEqual(list(destination.locate('dst').iterdir()),[destination.locate('dst/good')])

    def test_direct_command_uses_pinned_key_and_no_credentials(self):
        import base64
        import hashlib
        from types import SimpleNamespace
        key=SimpleNamespace(asbytes=lambda:b'host-key',get_name=lambda:'ssh-ed25519',get_base64=lambda:base64.b64encode(b'host-key').decode())
        fingerprint='SHA256:'+base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')
        src=SimpleNamespace(absolute=lambda p:'/source/'+p)
        target=SimpleNamespace(cfg={'host':'node.example','username':'sync','port':2222,'fingerprint':fingerprint,'password':'secret-password'},absolute=lambda p:'/dest/'+p,ssh=SimpleNamespace(get_transport=lambda:SimpleNamespace(get_remote_server_key=lambda:key)))
        cmd=s.direct_command(src,target,'x','tmp')
        self.assertIn('StrictHostKeyChecking=yes',cmd)
        self.assertIn('[node.example]:2222',cmd)
        self.assertNotIn('secret-password',cmd)
        self.assertIsNone(s.direct_command(src,target,'x;command','tmp'))
        target.cfg['fingerprint']='wrong'
        with self.assertRaisesRegex(Exception,'主机密钥不匹配'):s.direct_command(src,target,'x','tmp')

    def test_oneway_target_drift_and_repair(self):
        self.job.update(mode='oneway',mirror=False,_manual=True)
        self.a.locate('src/x').write_text('original')
        self.run_sync()
        self.b.locate('dst/x').write_text('target-edit')
        self.assertEqual(self.run_sync()[0],['x'])
        self.a.locate('src/x').write_text('new-source')
        self.assertEqual(self.run_sync()[0],['x'])
        self.assertEqual(self.b.locate('dst/x').read_text(),'target-edit')
        self.job['sync_options']['target_policy']='repair'
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'new-source')
        self.b.locate('dst/x').unlink()
        self.job['sync_options']['target_policy']='missing'
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'new-source')

    def test_oneway_unchanged_source_skips_only_recent_target_poll(self):
        from unittest.mock import patch
        self.job.update(mode='oneway',mirror=False)
        self.a.locate('src/x').write_text('original')
        self.run_sync();self.run_sync()
        with patch.object(s,'snapshot',wraps=s.snapshot) as scan:
            self.run_sync()
            self.assertEqual(scan.call_count,1)
            self.assertIs(scan.call_args.args[0],self.a)
        self.b.locate('dst/x').write_text('target edit')
        self.job['last_target_scan']=time.time()-s.TARGET_POLL_MAX-1
        self.assertEqual(self.run_sync()[0],['x'])
        self.assertEqual(self.b.locate('dst/x').read_text(),'target edit')
        self.job['sync_options']['target_policy']='repair'
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'original')
        self.a.locate('src/x').write_text('updated source')
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'updated source')

    def test_oneway_rolling_audit_and_manual_full(self):
        from unittest.mock import patch
        self.job.update(mode='oneway',mirror=False)
        for i in range(4):self.a.locate('src/f'+str(i)).write_text('a')
        self.run_sync();self.run_sync()
        self.job['last_full']=time.time()-7200
        p=self.a.locate('src/f3');st=p.stat();p.write_text('b');os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns))
        with patch.object(s,'AUDIT_ITEMS',2):
            self.run_sync()
            self.assertEqual(self.job['audit_remaining'],2)
            self.assertEqual(self.b.locate('dst/f3').read_text(),'a')
            self.run_sync()
        self.assertEqual(self.job['audit_remaining'],0)
        self.assertEqual(self.b.locate('dst/f3').read_text(),'b')
        self.job['_force_full']=True
        p=self.b.locate('dst/f0');st=p.stat();p.write_text('z');os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns))
        self.assertEqual(self.run_sync()[0],['f0'])

    def test_oneway_mirror_still_scans_both_before_deleting(self):
        from unittest.mock import patch
        self.job.update(mode='oneway',mirror=True)
        self.a.locate('src/x').write_text('a')
        self.run_sync()
        with patch.object(s,'snapshot',wraps=s.snapshot) as scan:
            self.run_sync()
            self.assertEqual(scan.call_count,2)
        self.a.locate('src/x').unlink()
        self.run_sync()
        self.assertFalse(self.b.locate('dst/x').exists())

    def test_fanout_shared_rolling_audit(self):
        import sync_fanout as fan
        from unittest.mock import patch
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        self.job.update(mode='oneway',mirror=False,extra_targets=[{'path':'third'}])
        self.manager.endpoint_conflict=lambda a,b:False
        self.manager.same=lambda *args:False
        def run():return fan.execute(self.manager,self.job,lambda ep:{'src':self.a,'dst':self.b,'third':c}[ep['path']],None)
        for i in range(4):self.a.locate('src/f'+str(i)).write_text('a')
        run();run()
        self.job['last_full']=time.time()-7200
        p=self.a.locate('src/f3');st=p.stat();p.write_text('b');os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns))
        with patch.object(s,'AUDIT_ITEMS',2):
            run();self.assertEqual(self.job['audit_remaining'],2)
            self.assertEqual(c.locate('third/f3').read_text(),'a')
            run()
        self.assertEqual(self.job['audit_remaining'],0)
        self.assertEqual(c.locate('third/f3').read_text(),'b')
        self.assertEqual(self.b.locate('dst/f3').read_text(),'b')

    def test_fanout_missed_batch_forces_target_recheck(self):
        import sync_fanout as fan
        from unittest.mock import patch
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        self.job.update(mode='oneway',mirror=False,extra_targets=[{'path':'third'}])
        self.manager.endpoint_conflict=lambda a,b:False
        self.manager.same=lambda *args:False
        def run():return fan.execute(self.manager,self.job,lambda ep:{'src':self.a,'dst':self.b,'third':c}[ep['path']],None)
        for i in range(4):self.a.locate('src/f'+str(i)).write_text('a')
        run();run()
        self.job['last_full']=time.time()-7200
        st=self.job['fanout_states'][fan.key(self.job['extra_targets'][0])]
        st['retry_at']=time.time()+100
        p=c.locate('third/f0');old=p.stat();p.write_text('z');os.utime(p,ns=(old.st_atime_ns,old.st_mtime_ns))
        with patch.object(s,'AUDIT_ITEMS',2):
            run()
            self.assertEqual(st['last_full'],0)
            st['retry_at']=0
            result=run()
        self.assertIn('C:f0',result[1])
        self.assertEqual(p.read_text(),'z')

    def test_fanout_isolates_offline_target_and_reuses_scan(self):
        import sync_fanout as fan
        from unittest.mock import patch
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        self.job.update(mode='oneway',mirror=False,extra_targets=[{'path':'third'}],_force_full=True)
        self.manager.endpoint_conflict=lambda a,b:False
        self.manager.same=lambda *args:False
        self.a.locate('src/x').write_text('first')
        def connect(ep):
            if ep['path']=='src':return self.a
            if ep['path']=='dst':return self.b
            raise OSError('offline')
        with patch.object(s,'snapshot',wraps=s.snapshot) as scan:
            fan.execute(self.manager,self.job,connect,None)
            self.assertEqual(scan.call_count,2)
        self.assertEqual(self.b.locate('dst/x').read_text(),'first')
        k=fan.key(self.job['extra_targets'][0])
        self.assertEqual(self.job['fanout_states'][k]['state'],'error')
        self.assertGreater(self.job['fanout_states'][k]['retry_at'],0)
        fan.execute(self.manager,self.job,lambda ep:{'src':self.a,'dst':self.b,'third':c}[ep['path']],None)
        self.assertEqual(c.locate('third/x').read_text(),'first')
        self.assertEqual(self.job['fanout_states'][k]['state'],'success')
        self.assertEqual(self.job['fanout_states'][k]['stats']['rounds'],2)
        self.assertEqual(self.job['fanout_states'][k]['baseline']['x'],self.job['fanout_states'][fan.key(self.job['b'])]['baseline']['x'])

    def test_fanout_verified_body_cache(self):
        import hashlib
        import sync_fanout as fan
        from unittest.mock import patch
        self.a.locate('src/x').write_bytes(b'hello')
        cache=fan.ReadCache(self.a)
        self.addCleanup(cache.close)
        h=hashlib.sha256(b'hello').hexdigest()
        with patch.object(s,'stream',wraps=s.stream) as read:
            a=bytearray();b=bytearray()
            cache.read(self.a,'src/x',h,a.extend,lambda:False)
            cache.read(self.a,'src/x',h,b.extend,lambda:False)
            self.assertEqual(a,b)
            self.assertEqual(read.call_count,1)

    def test_large_file(self):
        p=self.a.locate('src/large.bin')
        with p.open('wb') as f:f.truncate(129*1024*1024)
        conflicts,changed,_=self.run_sync()
        self.assertFalse(conflicts)
        self.assertGreaterEqual(changed,1)
        self.assertEqual(self.b.locate('dst/large.bin').stat().st_size,129*1024*1024)

    def test_exclusion_and_delete(self):
        self.job['sync_options']['exclude']=['*.log','cache/']
        self.a.locate('src/a.txt').write_text('a')
        self.a.locate('src/a.log').write_text('log')
        self.a.mkdir('src/cache')
        self.a.locate('src/cache/x').write_text('x')
        self.run_sync()
        self.assertTrue(self.b.locate('dst/a.txt').exists())
        self.assertFalse(self.b.locate('dst/a.log').exists())
        self.assertFalse(self.b.locate('dst/cache').exists())
        self.a.locate('src/a.txt').unlink()
        self.run_sync()
        self.assertFalse(self.b.locate('dst/a.txt').exists())

    def test_conflict(self):
        self.a.locate('src/x').write_text('first')
        self.run_sync()
        self.a.locate('src/x').write_text('left')
        self.b.locate('dst/x').write_text('right')
        self.job['_force_full']=True
        conflicts,_,_=self.run_sync()
        self.assertIn('x',conflicts)
        self.assertEqual(self.a.locate('src/x').read_text(),'left')
        self.assertEqual(self.b.locate('dst/x').read_text(),'right')

    def test_stable_wait(self):
        self.job['sync_options']['stable_seconds']=60
        self.a.locate('src/recent').write_text('recent')
        self.run_sync()
        self.assertFalse(self.b.locate('dst/recent').exists())
        self.assertEqual(self.job['_deferred'],1)
        self.job['sync_options']['stable_seconds']=0
        self.run_sync()
        self.assertTrue(self.b.locate('dst/recent').exists())

    def test_empty_dir_delete(self):
        self.a.mkdir('src/empty')
        self.run_sync()
        self.assertTrue(self.b.locate('dst/empty').is_dir())
        self.a.locate('src/empty').rmdir()
        self.run_sync()
        self.assertFalse(self.b.locate('dst/empty').exists())

    def test_root_disappearance_stops(self):
        self.a.locate('src/x').write_text('x')
        self.run_sync()
        self.a.locate('src/x').unlink()
        self.a.locate('src').rmdir()
        with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/x').exists())

    def test_history_recycle_and_conflict_copies(self):
        import sync_protection as p
        self.a.locate('src/x').write_text('first')
        self.run_sync()
        self.a.locate('src/x').write_text('second')
        self.job['_force_full']=True
        self.run_sync()
        self.a.locate('src/x').write_text('left')
        self.b.locate('dst/x').write_text('right')
        self.run_sync()
        self.run_sync()
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertEqual(sum(r['reason']=='conflict' for r in items),2)
        self.assertEqual(sum(r['reason']=='overwrite' for r in items),1)
        self.job['sync_options']['conflict_policy']='a'
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'left')
        self.a.locate('src/x').unlink()
        self.run_sync()
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertTrue(any(r['reason']=='delete' for r in items))
        for r in items:
            self.assertEqual(__import__('hashlib').sha256((p.folder(self.manager.console.data,self.job['id'])/r['id']/'content').read_bytes()).hexdigest(),r['digest'])

    def test_changed_approval_even_below_threshold(self):
        import sync_protection as p
        self.job['sync_options']['delete_count']=1
        a=dict(side='b',path='a',kind='file',digest='a',size=1)
        b=dict(side='b',path='b',kind='file',digest='b',size=1)
        with self.assertRaises(Exception):p.check_deletions(self.job,[a,b],{'a':0,'b':2})
        self.job['_delete_approval']=self.job['_blocked_delete']['token']
        with self.assertRaisesRegex(Exception,'原批准计划已变化'):
            p.check_deletions(self.job,[a],{'a':0,'b':2})
        self.assertEqual(self.job['_blocked_delete']['count'],1)

    def test_batch_delete_guard_requires_matching_approval(self):
        self.job['sync_options']['delete_count']=1
        for name in ('x','y','z'):self.a.locate('src/'+name).write_text(name)
        self.run_sync()
        self.a.locate('src/x').unlink();self.a.locate('src/y').unlink()
        with self.assertRaises(Exception):self.run_sync()
        token=self.job['_blocked_delete']['token']
        self.assertTrue(self.b.locate('dst/x').exists())
        self.assertTrue(self.b.locate('dst/y').exists())
        self.a.locate('src/z').unlink()
        self.job['_delete_approval']=token
        with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/z').exists())
        self.job['_delete_approval']=self.job['_blocked_delete']['token']
        self.run_sync()
        self.assertFalse(self.b.locate('dst/x').exists())
        self.assertFalse(self.b.locate('dst/z').exists())

    def test_history_capacity_fails_before_overwrite(self):
        self.job['sync_options']['history_mib']=1
        self.a.locate('src/x').write_bytes(b'a'*(2*1024*1024))
        self.run_sync()
        self.a.locate('src/x').write_text('new')
        self.job['_force_full']=True
        with self.assertRaises(Exception):self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_bytes(),b'a'*(2*1024*1024))

    def test_mirror_event_does_not_bypass_delete_guard(self):
        self.job['sync_options']['delete_count']=1
        for name in ('x','y'):self.a.locate('src/'+name).write_text(name)
        self.run_sync()
        for name in ('x','y'):self.a.locate('src/'+name).unlink()
        self.job.update(_events_only=True,_events=[('a','x')])
        with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/x').exists())
        self.assertTrue(self.b.locate('dst/y').exists())

    def test_recover_deleted_file_without_overwrite(self):
        root=self.manager.console.data
        self.job['a'].update(service='local',profile_id='local-tables')
        self.job['b'].update(service='local',profile_id='unified-files')
        self.a.locate('src/x').write_text('recover me')
        self.run_sync()
        self.a.locate('src/x').unlink()
        self.run_sync()
        console=SimpleNamespace(data=root,stop=threading.Event(),file_write_lock=threading.RLock())
        manager=u.Manager(console)
        self.job.update(enabled=False)
        manager.jobs[self.job['id']]=self.job
        data=manager.handle({'action':'sync_history','id':self.job['id']})
        record=next(r for r in data['history'] if r['reason']=='delete')
        request={'action':'sync_history_restore','id':self.job['id'],'record':record['id'],'side':'a','path':'x.restored','confirm':True}
        manager.handle(request)
        self.assertEqual(self.a.locate('src/x.restored').read_text(),'recover me')
        with self.assertRaises(Exception):manager.handle(request)
        self.job['enabled']=True
        with self.assertRaises(Exception):manager.handle({**request,'path':'another'})
        self.assertFalse(self.a.locate('src/another').exists())

    def test_retention_prunes_old_versions(self):
        import sync_protection as p
        self.job['sync_options']['keep_versions']=2
        self.job['_force_full']=True
        for value in ('a','b','c','d'):
            self.a.locate('src/x').write_text(value)
            self.run_sync()
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertEqual(len(items),2)
        values=[(p.folder(self.manager.console.data,self.job['id'])/r['id']/'content').read_text() for r in items]
        self.assertEqual(values,['c','b'])

    def test_native_rename_and_move(self):
        from unittest.mock import patch
        self.a.locate('src/old').write_text('unique content')
        self.run_sync()
        self.a.mkdir('src/sub')
        self.a.locate('src/old').rename(self.a.locate('src/sub/new'))
        self.job['_force_full']=True
        with patch.object(s,'put',side_effect=AssertionError('rename should not transfer file bytes')):
            conflicts,changed,_=self.run_sync()
        self.assertFalse(conflicts)
        self.assertFalse(self.b.locate('dst/old').exists())
        self.assertEqual(self.b.locate('dst/sub/new').read_text(),'unique content')
        self.assertNotIn('old',self.job['baseline'])
        self.assertIn('sub/new',self.job['baseline'])

    def test_ambiguous_rename_not_guessed(self):
        self.a.locate('src/x').write_text('duplicate')
        self.a.locate('src/y').write_text('duplicate')
        self.run_sync()
        self.a.locate('src/x').rename(self.a.locate('src/z'))
        self.job['_force_full']=True
        from unittest.mock import patch
        with patch.object(s,'native_move',side_effect=AssertionError('ambiguous content')):
            self.run_sync()
        self.assertEqual(self.b.locate('dst/z').read_text(),'duplicate')
        self.assertFalse(self.b.locate('dst/x').exists())

    def test_copy_only_does_not_move_old_file(self):
        self.job['mirror']=False
        self.a.locate('src/x').write_text('keep')
        self.run_sync()
        self.a.locate('src/x').rename(self.a.locate('src/y'))
        self.job['_force_full']=True
        self.run_sync()
        self.assertEqual(self.b.locate('dst/x').read_text(),'keep')
        self.assertEqual(self.b.locate('dst/y').read_text(),'keep')

    def test_single_file_retry_preserves_other_progress(self):
        from unittest.mock import patch
        self.job['sync_options']['file_retries']=1
        self.a.locate('src/a').write_text('a')
        self.a.locate('src/b').write_text('b')
        self.a.locate('src/c').write_text('c')
        original=s.put;attempts={}
        def flaky(source,p,target,q,h,previous,job,stop):
            attempts[q]=attempts.get(q,0)+1
            if q.endswith('/a') and attempts[q]==1:raise OSError('temporary')
            if q.endswith('/b'):raise OSError('persistent')
            return original(source,p,target,q,h,previous,job,stop)
        with patch.object(s,'put',side_effect=flaky):
            with self.assertRaises(Exception):self.run_sync()
        self.assertEqual(attempts['dst/a'],2)
        self.assertEqual(attempts['dst/b'],2)
        self.assertEqual(self.b.locate('dst/a').read_text(),'a')
        self.assertEqual(self.b.locate('dst/c').read_text(),'c')
        self.assertIn('a',self.job['_partial_baseline'])
        self.assertNotIn('b',self.job['_partial_baseline'])

    def test_small_file_batches_preserve_direction_and_size(self):
        items=[(str(i),'a','h',None) for i in range(10)]+[('b','b','h',None),('large','a','h',None)]
        ia={str(i):[['stat',12,1],'h'] for i in range(10)}
        ia['large']=[['stat',2*1024*1024,1],'h']
        batches=s.transfer_batches(items,ia,{'b':[['stat',8,1],'h']})
        self.assertEqual(sum(map(len,batches)),12)
        self.assertIn(8,list(map(len,batches)))
        self.assertTrue(all(len({item[1] for item in batch})==1 for batch in batches))
        self.assertIn([('large','a','h',None)],batches)

    def test_parallel_new_files(self):
        self.job['sync_options']['file_workers']=3
        for i in range(12):
            self.a.locate('src/a'+str(i)).write_text(str(i))
            self.b.locate('dst/b'+str(i)).write_text(str(i))
        conflicts,changed,_=self.run_sync()
        self.assertFalse(conflicts)
        self.assertEqual(changed,24)
        for i in range(12):
            self.assertEqual(self.b.locate('dst/a'+str(i)).read_text(),str(i))
            self.assertEqual(self.a.locate('src/b'+str(i)).read_text(),str(i))

    def test_parallel_failure_does_not_propagate_deletion(self):
        from unittest.mock import patch
        self.a.locate('src/old').write_text('old')
        self.run_sync()
        self.a.locate('src/old').unlink()
        self.a.locate('src/new').write_text('new')
        self.job['sync_options'].update(file_workers=2,file_retries=0)
        with patch.object(s,'put',side_effect=OSError('transfer failure')):
            with self.assertRaises(Exception):self.run_sync()
        self.assertTrue(self.b.locate('dst/old').exists())
        self.assertNotIn('new',self.job['_partial_baseline'])

    def test_new_settings_validation(self):
        import sync_protection as p
        self.assertEqual(p.validate({},'twoway')['file_workers'],1)
        for bad in ({'file_workers':5},{'file_retries':True},{'before_command':chr(0)}):
            with self.assertRaises(Exception):p.validate(bad,'twoway')

    def test_parallel_updates_preserve_overwrite_history(self):
        import sync_protection as p
        self.job['sync_options']['file_workers']=3
        self.job['_force_full']=True
        for i in range(6):self.a.locate('src/'+str(i)).write_text('old '+str(i))
        self.run_sync()
        for i in range(6):self.a.locate('src/'+str(i)).write_text('new '+str(i))
        conflicts,changed,_=self.run_sync()
        self.assertFalse(conflicts)
        self.assertEqual(changed,6)
        items=p.records(self.manager.console.data,self.job['id'])
        self.assertEqual(sum(r['reason']=='overwrite' for r in items),6)
        for i in range(6):self.assertEqual(self.b.locate('dst/'+str(i)).read_text(),'new '+str(i))

    def test_delta_upload_only_changed_blocks(self):
        import hashlib
        import io
        import subprocess
        import sync_delta as delta
        from unittest.mock import patch
        from types import SimpleNamespace
        root=self.manager.console.data
        original=b'a'*(8*delta.MIB)
        replacement=original[:3*delta.MIB]+b'b'*delta.MIB+original[4*delta.MIB:]
        (root/'old').write_bytes(original)
        remote=SimpleNamespace(verify=lambda *a,**kw:True,occupied=lambda p:(root/p).exists(),absolute=lambda p:str(root/p),conn=SimpleNamespace(open=open))
        progress=[]
        def ssh(remote,command,write,**kwargs):
            result=subprocess.run(command,shell=True,capture_output=True,check=True)
            write(result.stdout)
        with patch.object(delta.backup,'ssh_command',side_effect=ssh):
            self.assertTrue(delta.upload(remote,'old','staged',io.BytesIO(replacement),len(original),len(replacement),hashlib.sha256(original).hexdigest(),lambda:False,lambda *args:progress.append(args)))
        self.assertEqual((root/'old').read_bytes(),original)
        self.assertEqual((root/'staged').read_bytes(),replacement)
        self.assertEqual(progress[-1],('正在写入变更块',delta.MIB,delta.MIB))

    def test_delta_helper_unavailable_falls_back(self):
        import io
        import sync_delta as delta
        from unittest.mock import patch
        from types import SimpleNamespace
        remote=SimpleNamespace(verify=lambda *a,**kw:True,occupied=lambda p:False)
        def ssh(remote,command,write,**kwargs):write(b'no')
        with patch.object(delta.backup,'ssh_command',side_effect=ssh):
            self.assertFalse(delta.upload(remote,'old','staged',io.BytesIO(),8*delta.MIB,8*delta.MIB,'0'*64,lambda:False,lambda *a:None))

    def test_remote_source_delta_sends_only_changed_block(self):
        import hashlib,subprocess
        import sync_delta as delta
        from unittest.mock import patch
        root=self.manager.console.data/'remote'
        root.mkdir()
        old=b'a'*(8*delta.MIB)
        new=old[:2*delta.MIB]+b'b'*delta.MIB+old[3*delta.MIB:]
        (root/'x').write_bytes(new)
        target=self.b.locate('dst/x');target.write_bytes(old)
        reads=[]
        class Reader:
            def __init__(self,f):self.f=f
            def __enter__(self):return self
            def __exit__(self,*args):self.f.close()
            def seek(self,n):return self.f.seek(n)
            def read(self,n):
                data=self.f.read(n);reads.append(len(data));return data
        conn=SimpleNamespace(lstat=os.lstat,open=lambda p,m:Reader(open(p,m)))
        remote=SimpleNamespace(sftp=True,conn=conn,absolute=lambda p:str(root/p),verify=lambda *a,**kw:True)
        source=SimpleNamespace(kind='server',remote=remote)
        def ssh(remote,command,write,**kwargs):
            result=subprocess.run(command,shell=True,capture_output=True,check=True)
            write(result.stdout)
        self.job['sync_options']['block_delta']=True
        with patch.object(delta.backup,'ssh_command',side_effect=ssh):
            s.put(source,'x',self.b,'dst/x',hashlib.sha256(new).hexdigest(),hashlib.sha256(old).hexdigest(),self.job,lambda:False)
        self.assertEqual(target.read_bytes(),new)
        self.assertEqual(sum(reads),delta.MIB)

    def test_group_three_peers_conflict_and_recovery(self):
        import sync_group as g
        root=self.manager.console.data
        c=u.Local(root,'unified-files');c.mkdir('third')
        job={**self.job,'mirror':False,'extra_peers':[{'path':'third'}],'baseline':{}}
        stores=[self.a,self.b,c]
        paths=['src','dst','third']
        def execute(prefer=None):
            baseline,conflicts,changed,message=g.execute(self.manager,job,stores,prefer)
            job.update(baseline=baseline,conflicts=conflicts)
            return conflicts
        self.a.locate('src/x').write_text('first')
        c.locate('third/y').write_text('another')
        self.assertFalse(execute())
        for storage,path in zip(stores,paths):
            self.assertEqual(storage.locate(path+'/x').read_text(),'first')
            self.assertEqual(storage.locate(path+'/y').read_text(),'another')
        c.locate('third/x').write_text('changed')
        job['_force_full']=True
        self.assertFalse(execute())
        for storage,path in zip(stores,paths):self.assertEqual(storage.locate(path+'/x').read_text(),'changed')
        self.a.locate('src/x').write_text('left')
        c.locate('third/x').write_text('right')
        self.assertEqual(execute(),['x'])
        self.assertEqual(self.a.locate('src/x').read_text(),'left')
        self.assertEqual(c.locate('third/x').read_text(),'right')
        self.assertFalse(execute('c'))
        for storage,path in zip(stores,paths):self.assertEqual(storage.locate(path+'/x').read_text(),'right')
        c.locate('third/x').unlink()
        self.assertFalse(execute())
        self.assertEqual(c.locate('third/x').read_text(),'right')
        c.locate('third/x').unlink();c.locate('third/y').unlink();c.locate('third').rmdir()
        with self.assertRaises(Exception):execute()
        self.assertTrue(self.a.locate('src/x').exists())

    def test_group_delete_tombstone_and_modify_conflict(self):
        import sync_group as g
        c=u.Local(self.manager.console.data,'unified-files');c.mkdir('third')
        job={**self.job,'extra_peers':[{'path':'third'}],'baseline':{}}
        stores=[self.a,self.b,c]
        def execute(prefer=None):
            baseline,conflicts,_,_=g.execute(self.manager,job,stores,prefer)
            job.update(baseline=baseline,conflicts=conflicts)
            return conflicts
        self.a.locate('src/x').write_text('old')
        execute()
        self.a.locate('src/x').unlink()
        c.locate('third/x').write_text('changed')
        job['_force_full']=True
        self.assertEqual(execute(),['x'])
        self.assertEqual(self.b.locate('dst/x').read_text(),'old')
        execute('c')
        self.assertEqual(self.a.locate('src/x').read_text(),'changed')
        self.a.locate('src/x').unlink()
        self.assertEqual(execute(),[])
        self.assertFalse(self.b.locate('dst/x').exists())
        self.assertFalse(c.locate('third/x').exists())
        self.assertEqual(job['baseline']['x'],[None,None,None])
        c.locate('third/x').write_text('stale')
        self.assertEqual(execute(),['x'])
        self.assertFalse(self.a.locate('src/x').exists())
        execute('c')
        self.assertEqual(self.a.locate('src/x').read_text(),'stale')

    def test_group_resolution_only_resolves_real_conflict(self):
        import sync_group as g
        self.assertEqual(g.select(['old','new','old'],'old','a'),('new',False))
        self.assertEqual(g.select(['a','b','old'],'old'),(None,True))
        self.assertEqual(g.select(['a','b','old'],'old','b'),('b',False))

    def test_sync_capability_matrix(self):
        import sync_protection as p
        cases=[
            ('oneway',['local','webdav'],True,False,False,dict(remote_watch=False,resume=False,block_delta=False,permissions=False,file_workers=False,detect_moves=False,hooks=False,recycle=False,upload_kib=True)),
            ('oneway',['sftp','local'],True,True,False,dict(remote_watch=True,resume=False,block_delta=True,permissions=True,file_workers=True,detect_moves=True,hooks=True,recycle=True)),
            ('oneway',['local','sftp'],True,True,False,dict(remote_watch=False,resume=True,block_delta=True,hooks=False,detect_moves=True)),
            ('twoway',['ftp','webdav'],True,True,False,dict(remote_watch=False,resume=False,block_delta=False,file_workers=False,detect_moves=False)),
            ('twoway',['sftp','sftp'],False,True,True,dict(remote_watch=False,resume=True,detect_moves=False,hooks=True)),
            ('twoway',['sftp','local','sftp'],True,False,False,dict(group=True,remote_watch=True,resume=True,block_delta=True,file_workers=False,hooks=False,recycle=False)),
            ('oneway',['local','github'],True,False,False,dict(upload_kib=False,block_delta=False)),
        ]
        for mode,protocols,directory,mirror,scheduled,expected in cases:
            with self.subTest(protocols=protocols,mode=mode,scheduled=scheduled):
                cap=p.capabilities(mode,protocols,directory,mirror,scheduled)
                for k,v in expected.items():self.assertEqual(cap[k],v,k)
        opts={**p.DEFAULTS,'remote_watch':True,'resume':True,'permissions':True,'block_delta':True,'file_workers':4,'upload_kib':123}
        result=p.applicable_options(opts,p.capabilities('oneway',['local','github'],True,False,False))
        for k in ('remote_watch','resume','permissions','block_delta','detect_moves','recycle'):self.assertFalse(result[k],k)
        self.assertEqual(result['file_workers'],1)
        self.assertEqual(result['upload_kib'],0)
        self.assertTrue(result['history'])
        self.assertEqual(opts['file_workers'],4)

    def test_draft_normalizes_unsupported_protocol_options(self):
        from unittest.mock import patch
        manager=u.Manager.__new__(u.Manager)
        manager.console=self.manager.console
        manager.endpoint=lambda ep:ep
        manager.read_plans=lambda:{}
        a={'service':'local','profile_id':'local-tables','path':'src'}
        b={'service':'server','profile_id':'test','path':'dst'}
        job=dict(mode='oneway',name='capabilities',a=a,b=b,directory=True,mirror=False,
                 sync_options=dict(remote_watch=True,resume=True,permissions=True,block_delta=True,file_workers=4))
        with patch.object(u.sm,'saved',return_value={'protocol':'ftp'}):
            opts=manager.draft(job)['sync_options']
            for key in ('remote_watch','resume','permissions','block_delta','detect_moves','recycle'):self.assertFalse(opts[key],key)
            self.assertEqual(opts['file_workers'],1)
        with patch.object(u.sm,'saved',return_value={'protocol':'sftp'}):
            opts=manager.draft(job)['sync_options']
            self.assertFalse(opts['remote_watch'])
            self.assertTrue(opts['resume'])
            self.assertTrue(opts['block_delta'])
            self.assertEqual(opts['file_workers'],4)

if __name__=='__main__':unittest.main()
