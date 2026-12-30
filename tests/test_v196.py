import io, zipfile
from unittest.mock import patch, MagicMock
import pytest
import storage_manager as sm
import main as core
from test_v190 import MemoryStorage

class TreeStore(MemoryStorage):
    def __init__(self,kind,ident,files=None,dirs=None):
        super().__init__();self.kind=kind;self.files=files or {};self.dirs=set(dirs or []);self.max_bytes=1024*1024
        self.cfg={'url':'https://'+ident+'.invalid/dav','timeout':1,'verify_ssl':True,'owner':ident,'repo':'repo','branch':'main'}
    def listing(self,folder):
        all_dirs=set(self.dirs)
        for p in [*self.files,*self.dirs]:
            while '/' in p:p=p.rpartition('/')[0];all_dirs.add(p)
        if folder and folder not in all_dirs: raise core.SyncError('missing dir')
        return [dict(path=p,name=p.rsplit('/',1)[-1],directory=p in all_dirs) for p in sorted(all_dirs|set(self.files)) if p.rpartition('/')[0]==folder]

@pytest.fixture
def stores():
    a=TreeStore('webdav','a',{'folder/a.txt':b'abc','folder/sub/b.bin':b'\x00\xff'},['folder/empty']);b=TreeStore('github','b');
    with patch.object(sm,'children',lambda s,p:s.listing(p)):
        yield a,b

def obj(a,action='copy',target='new'):
    return dict(path='folder',target=target,action=action,version=sm.manifest(sm.tree(a,'folder')),confirm=True,directory=True)

def test_folder_zip(stores):
    a,b=stores;data,name=sm.operate(a,dict(path='folder',action='download',directory=True));assert name=='folder.zip'
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.read('folder/sub/b.bin')==b'\x00\xff' and 'folder/empty/' in z.namelist()

def test_folder_copy_cross(stores):
    a,b=stores;assert sm.transfer_tree(a,b,obj(a))['files']==2
    assert b.files=={'new/a.txt':b'abc','new/sub/b.bin':b'\x00\xff','new/empty/.gitkeep':b''};assert len(a.files)==2

def test_copy_conflict(stores):
    a,b=stores;b.files['new/x']=b'x'
    with pytest.raises(core.SyncError,match='目标已存在'):sm.transfer_tree(a,b,obj(a))
    assert len(a.files)==2 and len(b.files)==1

def test_reject_descendant(stores):
    a,b=stores
    with pytest.raises(core.SyncError,match='自身'):sm.transfer_tree(a,a,obj(a,target='folder/sub/new'))

def test_snapshot_stale(stores):
    a,b=stores;request=obj(a);a.files['folder/a.txt']=b'new'
    with pytest.raises(core.SyncError,match='已变化'):sm.transfer_tree(a,b,request)
    assert not b.files

def test_cross_move_no_lock_keeps_source(stores):
    a,b=stores
    with patch.object(sm,'remove_dav_tree',side_effect=core.SyncError('no lock')):
        with pytest.raises(core.SyncError,match='目标已完整复制'):sm.transfer_tree(a,b,obj(a,'move'))
    assert len(a.files)==2 and len(b.files)==3

def test_failed_copy_keeps_source(stores):
    a,b=stores
    with patch.object(b,'apply',side_effect=core.SyncError('write failed')):
        with pytest.raises(core.SyncError,match='源目录未删除'):sm.transfer_tree(a,b,obj(a,'move'))
    assert len(a.files)==2

def test_github_move(stores):
    a,b=stores;a.kind='github';a.dirs.clear();sm.transfer_tree(a,b,obj(a,'move'));assert not a.files and len(b.files)==2

def test_native_dav_move(stores):
    a,b=stores
    response=MagicMock();response.__enter__.return_value.status_code=201
    def move(s,method,p,**kwargs):
        assert method=='MOVE' and kwargs['headers']['Overwrite']=='F'
        a.files={q.replace('folder','new',1):v for q,v in a.files.items()};a.dirs={q.replace('folder','new',1) for q in a.dirs};return response
    with patch.object(sm,'dav_request',side_effect=move):sm.transfer_tree(a,a,obj(a,'move'))
    assert 'new/a.txt' in a.files and 'folder/a.txt' not in a.files

def test_ensure_git_directory(stores):
    a,b=stores;sm.operate(b,dict(path='nested/empty',action='ensure_dir',confirm=True));assert b.files['nested/empty/.gitkeep']==b''

def test_dav_distinct_account_same_url(stores):
    a,b=stores;b.kind='webdav';b.cfg['url']=a.cfg['url'];a.cfg['username']='alice';b.cfg['username']='bob';assert not sm.same_scope(a,b)

def test_recursive_lock_check(stores):
    a,b=stores;snapshot=sm.tree(a,'folder');token='<opaquelocktoken:example>'
    lock=MagicMock();r=lock.__enter__.return_value;r.status_code=200;r.headers={'Lock-Token':token};r.content=b'<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock><D:lockscope><D:exclusive/></D:lockscope><D:depth>infinity</D:depth><D:locktoken><D:href>opaquelocktoken:example</D:href></D:locktoken></D:activelock></D:lockdiscovery></D:prop>'
    delete=MagicMock();delete.__enter__.return_value.status_code=204
    calls=[]
    def call(s,method,p,**kw):
        calls.append(method)
        if method=='LOCK':
            assert kw['headers']['If-Match']=='*'
            return lock
        if method=='DELETE':
            assert kw['headers']['If']=='('+token+')';a.files.clear();a.dirs.clear()
        return delete
    with patch.object(sm,'dav_request',side_effect=call):sm.remove_dav_tree(a,'folder',snapshot)
    assert calls==['LOCK','DELETE','UNLOCK'] and not a.files

def test_nonrecursive_lock_rejected(stores):
    a,b=stores;res=MagicMock();r=res.__enter__.return_value;r.status_code=200;r.headers={'Lock-Token':'<opaquelocktoken:example>'};r.content=b'<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock><D:depth>0</D:depth></D:activelock></D:lockdiscovery></D:prop>'
    with patch.object(sm,'dav_request',return_value=res) as fn:
        with pytest.raises(core.SyncError,match='递归独占锁'):sm.remove_dav_tree(a,'folder',sm.tree(a,'folder'))
        assert [c.args[1] for c in fn.call_args_list]==['LOCK','UNLOCK']
    assert len(a.files)==2


def test_missing_directory_never_locked(stores):
    a,b=stores
    snapshot=sm.tree(a,'folder')
    a.files.clear();a.dirs.clear()
    with patch.object(sm,'dav_request') as req:
        with pytest.raises(core.SyncError,match='未申请写锁'):
            sm.remove_dav_tree(a,'folder',snapshot)
    req.assert_not_called()


@pytest.mark.parametrize('status',[404,412])
def test_directory_lock_existence_race_rejected(stores,status):
    a,b=stores
    res=MagicMock();res.__enter__.return_value.status_code=status
    with patch.object(sm,'dav_request',return_value=res) as req:
        with pytest.raises(core.SyncError,match='未执行删除'):
            sm.remove_dav_tree(a,'folder',sm.tree(a,'folder'))
    assert [c.args[1] for c in req.call_args_list]==['LOCK']
    assert req.call_args.kwargs['headers']['If-Match']=='*'
    assert a.files


def test_directory_lock_201_releases_owned_token_never_deletes(stores):
    a,b=stores
    res=MagicMock();r=res.__enter__.return_value
    r.status_code=201;r.headers={'Lock-Token':'<opaquelocktoken:created>'}
    with patch.object(sm,'dav_request',return_value=res) as req:
        with pytest.raises(core.SyncError,match='HTTP 201.*未执行删除'):
            sm.remove_dav_tree(a,'folder',sm.tree(a,'folder'))
    assert [c.args[1] for c in req.call_args_list]==['LOCK','UNLOCK']
    assert req.call_args.kwargs['headers']['Lock-Token']=='<opaquelocktoken:created>'
    assert a.files
