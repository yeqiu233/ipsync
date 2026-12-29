"""Test the selected-file terminal API and generated shell using only temp paths."""
import contextlib
import os
import shlex
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock

import terminal_rmrf as rmrf
import terminal_service as term
import terminal_jobs
import server_storage


class LocalConnection:
    def normalize(self,p):return str(Path(p).resolve(strict=True))
    def lstat(self,p):return os.lstat(p)


class TerminalRmrfTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.top=Path(self.temp.name).resolve();self.root=self.top/'remote root'
        self.root.mkdir()
        self.cfg={'root':str(self.root),'protocol':'sftp','fingerprint':'fixture','timeout':10,'host':'fake'}
        remote=object.__new__(server_storage.Remote);remote.cfg=self.cfg;remote.conn=LocalConnection();remote.ssh=object()
        self.remote=remote
        self.console=SimpleNamespace(data=self.top,stop=threading.Event(),lock=threading.RLock())
        self.service=object.__new__(term.Terminals);self.service.console=self.console
        self.service.lock=threading.RLock()
        self.session={'owner':'owner','profile_id':'a'*20,'connection_seal':terminal_jobs.connection_seal(self.cfg),
                      'closed':False,'ended':False,'lock':threading.RLock(),'channel':object()}
        self.service.sessions={'session':self.session}
        self.commands=[]
        def run(remote,command,stop,seconds):
            self.assertIs(remote,self.remote);self.assertFalse(stop())
            self.commands.append(command)
            result=subprocess.run(['/bin/sh','-c',command],cwd=self.top,capture_output=True,text=True,timeout=15)
            return result.returncode,result.stdout
        patches=[patch.object(term.servers,'saved',return_value=self.cfg),
                 patch.object(term.storage_locks,'acquire',side_effect=lambda *a,**kw:contextlib.nullcontext()),
                 patch('storage_manager.manual_storage',side_effect=lambda *a,**kw:contextlib.nullcontext(SimpleNamespace(remote=self.remote))),
                 patch.object(rmrf,'_run',side_effect=run)]
        for p in patches:p.start();self.addCleanup(p.stop)

    def call(self,action,**kw):
        return self.service.handle('owner',{'action':action,'id':'session','profile_id':'a'*20,**kw},lambda:True)
    def plan(self,*items):
        return self.call('rmrf_plan',items=[{'path':p,'directory':d} for p,d in items])
    def execute(self,plan,**kw):
        return self.call('rmrf_delete',token=plan['token'],**({'confirm':True,'permanent_confirm':True}|kw))

    def test_file_empty_and_tree_special_names_without_following_links(self):
        file=self.root/"a'b ;$(touch SHOULD_NOT_EXIST) *"
        file.write_text('file')
        empty=self.root/'-empty';empty.mkdir()
        tree=self.root/'tree 空格';tree.mkdir();(tree/'.hidden').write_text('hidden')
        (tree/'sub').mkdir();(tree/'sub'/'child').write_text('child')
        outside=self.top/'untouched';outside.mkdir();(outside/'keep').write_text('safe')
        (tree/'linked').symlink_to(outside,target_is_directory=True)
        plan=self.plan((file.name,False),(empty.name,True),(tree.name,True))
        self.assertEqual(plan['count'],3);self.assertTrue(plan['native_recursive'])
        self.assertEqual(plan['items'][0]['path'],str(file))
        self.assertTrue(file.exists() and tree.exists() and empty.exists())
        self.assertNotIn('command rm',self.commands[-1])
        with self.assertRaisesRegex(rmrf.core.SyncError,'授权'):
            self.execute(plan,permanent_confirm=False)
        self.assertTrue(file.exists())
        # Additional browser parameters cannot substitute a different command
        # or path; the server uses only the consumed plan.
        self.assertEqual(self.execute(plan,items=[{'path':'../untouched','directory':True}],command='unexpected'),{'ok':True,'count':3})
        self.assertFalse(file.exists() or tree.exists() or empty.exists())
        self.assertTrue((outside/'keep').exists())
        self.assertFalse((self.top/'SHOULD_NOT_EXIST').exists())
        self.assertIn('command rm -rf --one-file-system --',self.commands[-1])
        with self.assertRaisesRegex(rmrf.core.SyncError,'授权'):
            self.execute(plan)
        self.assertEqual(len(self.commands),2)

    def test_file_manager_guarded_command_uses_same_plan_and_two_roundtrips(self):
        import file_workspace as ws
        import storage_manager as sm
        manager=object.__new__(ws.Workspace);manager.console=self.console
        manager.lock=threading.RLock();manager.rmrf_plans={}
        scope={'service':'server','profile_id':'a'*20}
        tree=self.root/'lots';tree.mkdir()
        for n in range(240):(tree/str(n)).write_text('x')
        outside=self.top/'outside';outside.mkdir();(outside/'keep').write_text('safe')
        (tree/'link').symlink_to(outside,target_is_directory=True)
        def call(action,**kwargs):return sm.handle(self.console,{**scope,'action':action,**kwargs})
        with patch.object(ws,'instance',return_value=manager),patch.object(ws,'scope_lock',return_value=contextlib.nullcontext()),patch.object(ws,'seal',return_value='bound') as seal,patch.object(manager,'open',side_effect=lambda *a:contextlib.nullcontext(SimpleNamespace(remote=self.remote))):
            plan=call('workspace_rmrf_plan',items=[{'path':'lots','directory':True}])
            self.assertEqual(plan['count'],1);self.assertEqual(len(self.commands),1)
            with self.assertRaises(rmrf.core.SyncError):call('workspace_rmrf_delete',token=plan['token'],confirm=True)
            seal.return_value='different'
            with self.assertRaises(rmrf.core.SyncError):call('workspace_rmrf_delete',token=plan['token'],confirm=True,permanent_confirm=True)
            seal.return_value='bound'
            self.assertEqual(call('workspace_rmrf_delete',token=plan['token'],confirm=True,permanent_confirm=True),{'ok':True,'count':1})
            self.assertEqual(len(self.commands),2)
            self.assertFalse(tree.exists());self.assertTrue((outside/'keep').exists())
            with self.assertRaises(rmrf.core.SyncError):call('workspace_rmrf_delete',token=plan['token'],confirm=True,permanent_confirm=True)

    def test_forbidden_root_absolute_outside_duplicate_and_symlinks(self):
        (self.root/'folder').mkdir();(self.root/'folder'/'f').write_text('x')
        outside=self.top/'outside';outside.mkdir();(outside/'file').write_text('safe')
        (self.root/'link').symlink_to(outside,target_is_directory=True)
        internal=self.root/'.ipsync-sync-workspace-private';internal.mkdir()
        sentinel=self.root/'.ipsync-sync-guard-example';sentinel.mkdir()
        recovery=self.root/'IPSync-移动恢复-abc';recovery.mkdir()
        stage=self.root/'IPSync-解压暂存-abc';stage.mkdir()
        for p,d in [('',True),('/',True),('.',True),('..',True),('../outside',True),
                    ('/folder',True),('folder/',True),('folder/../folder',True),('folder//f',False),
                    ('link',True),('link/file',False),(internal.name,True),(sentinel.name,True),(recovery.name,True),(stage.name,True),('folder',False)]:
            with self.subTest(p=p):
                with self.assertRaises(rmrf.core.SyncError):self.plan((p,d))
        for items in [(('folder',True),('folder/f',False)),(('folder/f',False),('folder/f',False))]:
            with self.assertRaises(rmrf.core.SyncError):self.plan(*items)
        self.assertEqual(self.commands,[])
        self.assertTrue((outside/'file').exists())
        with self.assertRaises(rmrf.core.SyncError):self.call('rmrf_plan',profile_id='another',items=[{'path':'folder','directory':True}])
        # Explicit guard of critical Linux top-level paths even for root=/.
        self.remote.cfg['root']='/'
        for name in ('etc','bin','usr','proc/1','dev/null'):
            with self.assertRaises(rmrf.core.SyncError):rmrf._select(self.remote,[{'path':name,'directory':True}],lambda:False)

    def test_plan_expiry_attribute_change_and_identity_replacement(self):
        file=self.root/'file';file.write_text('before')
        other=self.root/'other';other.write_text('keep')
        plan=self.plan(('file',False),('other',False))
        self.session['rmrf_plan']['expires']=time.monotonic()-1
        with self.assertRaisesRegex(rmrf.core.SyncError,'授权'):
            self.execute(plan)
        plan=self.plan(('file',False),('other',False))
        file.write_text('new length')
        with self.assertRaisesRegex(rmrf.core.SyncError,'属性已变化'):
            self.execute(plan)
        self.assertTrue(other.exists())
        plan=self.plan(('file',False),('other',False))
        # A replacement can keep the SFTP-visible metadata: the SSH inode
        # check must still fail closed before deleting either selected file.
        old=file.stat();replacement=self.root/'replacement';replacement.write_bytes(file.read_bytes())
        os.utime(replacement,ns=(old.st_atime_ns,old.st_mtime_ns))
        replacement.replace(file)
        with self.assertRaisesRegex(rmrf.core.SyncError,'目标已变化'):
            self.execute(plan)
        self.assertTrue(file.exists() and other.exists())

    def test_mountpoint_and_device_guards_fail_closed(self):
        f=self.root/'file';f.write_text('content')
        plan=self.plan(('file',False))
        row=self.session['rmrf_plan']['rows'][0]
        script=rmrf._script([row],execute=True)
        fake=self.top/'fake-bin';fake.mkdir()
        utility=fake/'mountpoint'
        def run():
            return subprocess.run(['/bin/sh','-c',script],env=dict(os.environ,PATH=str(fake)+':'+os.environ['PATH']),
                                  capture_output=True,text=True,timeout=10)
        for status in (0,1,127):
            utility.write_text('#!/bin/sh\nexit '+str(status)+'\n');utility.chmod(0o755)
            self.assertNotEqual(run().returncode,0)
            self.assertTrue(f.exists())
        utility.unlink()
        # Simulate a nested mount on the same device via a fixture mount table.
        subtree=self.root/'folder spaces';subtree.mkdir()
        fake_table=self.top/'mountinfo'
        def line(target):return '1 0 0:1 / '+str(target).replace(' ',r'\040')+' rw - ext4 fixture rw\n'
        command=rmrf._mount_table_guard(str(subtree)).replace('/proc/self/mountinfo',shlex.quote(str(fake_table)))
        for target in (subtree,subtree/'bind nested'):
            fake_table.write_text(line('/')+line(target))
            self.assertNotEqual(subprocess.run(['/bin/sh','-c',command]).returncode,0)
        fake_table.write_text(line('/')+line(self.root/'folder spaces-other'))
        self.assertEqual(subprocess.run(['/bin/sh','-c',command]).returncode,0)
        self.assertTrue(f.exists())

    def test_hidden_internal_descendant_and_parent_redirect_not_deleted(self):
        tree=self.root/'tree';tree.mkdir();(tree/'.ipsync-sync-guard-child').mkdir()
        other=self.root/'other';other.write_text('keep')
        plan=self.plan(('other',False),('tree',True))
        with self.assertRaisesRegex(rmrf.core.SyncError,'内部保护'):
            self.execute(plan)
        self.assertTrue(other.exists() and tree.exists())
        parent=self.root/'parent';parent.mkdir();(parent/'file').write_text('inside')
        outside=self.top/'outside';outside.mkdir();(outside/'file').write_text('outside')
        plan=self.plan(('parent/file',False))
        planned=self.session['rmrf_plan']['rows']
        script=rmrf._script(planned,execute=True)
        parent.rename(self.root/'parent-original');parent.symlink_to(outside,target_is_directory=True)
        # Simulate the race after SFTP checks, just before SSH exec: physical
        # parent guard must block any write outside root.
        result=subprocess.run(['/bin/sh','-c',script],capture_output=True,text=True,timeout=10)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual((outside/'file').read_text(),'outside')
        self.assertTrue((self.root/'parent-original'/'file').exists())


if __name__=='__main__':unittest.main()
