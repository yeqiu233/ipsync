"""Verified terminal permission changes on disposable fixture files only."""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import terminal_service as term
import server_storage

class LocalSftp:
    def __init__(self):self.owners={};self.actions=[]
    def normalize(self,p):return str(Path(p).resolve(strict=True))
    def lstat(self,p):
        value=os.lstat(p);u,g=self.owners.get(p,(value.st_uid,value.st_gid))
        return SimpleNamespace(st_mode=value.st_mode,st_uid=u,st_gid=g,st_size=value.st_size,st_mtime=value.st_mtime)
    def listdir_attr(self,p):return [SimpleNamespace(filename=x.name) for x in Path(p).iterdir()]
    def chmod(self,p,m):self.actions.append(('chmod',p,m));os.chmod(p,m)
    def chown(self,p,u,g):self.actions.append(('chown',p,u,g));self.owners[p]=(u,g)

class PermissionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.remote=object.__new__(server_storage.Remote)
        self.remote.cfg={'root':str(self.root),'protocol':'sftp'};self.remote.conn=LocalSftp();self.remote.ssh=object()
        self.service=object.__new__(term.Terminals);self.session={'closed':False}
        self.a=self.root/'a.txt';self.a.write_text('a');self.a.chmod(0o644)
        self.b=self.root/'b.txt';self.b.write_text('b');self.b.chmod(0o600)

    def inspect(self,items):
        return self.service.permissions_inspect(self.session,{'items':items},lambda:True,self.remote)['items']

    def previous(self,items):
        return [{**{k:x[k] for k in ('path','directory')},'previous':[x['mode'],x['uid'],x['gid']]} for x in self.inspect(items)]

    def change(self,items,**fields):
        return self.service.permissions_batch(self.session,{'items':items,'confirm':True,**fields},lambda:True,self.remote)

    def test_single_multi_and_ownership_only(self):
        both=[{'path':'a.txt','directory':False},{'path':'b.txt','directory':False}]
        self.assertEqual([x['mode'] for x in self.inspect(both)],[0o644,0o600])
        self.assertEqual(self.change(self.previous(both),mode=None,uid=123,gid=456)['changed'],2)
        self.assertEqual(stat.S_IMODE(self.a.stat().st_mode),0o644)
        self.assertEqual(stat.S_IMODE(self.b.stat().st_mode),0o600)
        self.assertEqual(self.change(self.previous(both[:1]),mode=0o640)['changed'],1)
        self.assertEqual(stat.S_IMODE(self.a.stat().st_mode),0o640)
        self.assertEqual(self.change(self.previous(both),mode=0o644)['changed'],2)

    def test_stale_duplicate_or_symlink_rejected_before_any_write(self):
        both=[{'path':'a.txt','directory':False},{'path':'b.txt','directory':False}]
        old=self.previous(both);self.b.chmod(0o700)
        with self.assertRaisesRegex(term.core.SyncError,'权限或属主已变化'):self.change(old,mode=0o755)
        self.assertEqual(self.remote.conn.actions,[])
        with self.assertRaises(term.core.SyncError):self.inspect(both[:1]*2)
        (self.root/'link').symlink_to(self.a)
        with self.assertRaises(term.core.SyncError):self.inspect([{'path':'link','directory':False}])
        with self.assertRaises(term.core.SyncError):self.change(self.previous(both),mode=0o755,recursive=True)
        self.assertEqual(self.remote.conn.actions,[])

    def test_single_directory_recursive_sets_modes_but_root_ownership_only(self):
        tree=self.root/'dir';tree.mkdir();child=tree/'file';child.write_text('child')
        (tree/'link').symlink_to(self.a)
        owner=os.lstat(child).st_uid
        items=self.previous([{'path':'dir','directory':True}])
        r=self.change(items,mode=0o750,uid=123,gid=456,recursive=True)
        self.assertEqual((r['changed'],r['skipped']),(2,1))
        self.assertEqual(stat.S_IMODE(tree.stat().st_mode),0o750)
        self.assertEqual(stat.S_IMODE(child.stat().st_mode),0o750)
        self.assertEqual(self.remote.conn.lstat(str(tree)).st_uid,123)
        self.assertEqual(self.remote.conn.lstat(str(child)).st_uid,owner)
        self.assertEqual(stat.S_IMODE(self.a.stat().st_mode),0o644)

if __name__=='__main__':unittest.main()
