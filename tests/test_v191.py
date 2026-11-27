"""Cross-scope copy/move and failure protection using independent stores."""
import pytest
from unittest.mock import patch
import main as core
import storage_manager as sm
from test_v190 import MemoryStorage

@pytest.fixture
def stores():
    a,b=MemoryStorage(),MemoryStorage();b.files={};return a,b

def transfer(a,b,action='move',**kw):
    return sm.transfer(a,b,dict(action=action,path='a.txt',target='out.txt',version=core.digest(b'old'),confirm=True,**kw))

@pytest.mark.parametrize('source,dest',[('webdav','github'),('github','webdav'),('webdav','webdav'),('github','github')])
@pytest.mark.parametrize('action',['copy','move'])
def test_cross_scope(stores,source,dest,action):
    a,b=stores;a.kind=source;b.kind=dest
    transfer(a,b,action)
    assert b.files['out.txt']==b'old'
    assert ('a.txt' in a.files)==(action=='copy')

def test_conflict(stores):
    a,b=stores;b.files['out.txt']=b'existing'
    with pytest.raises(core.SyncError,match='目标已存在'):transfer(a,b)
    assert a.files['a.txt']==b'old' and b.files['out.txt']==b'existing'

def test_target_size(stores):
    a,b=stores;b.max_bytes=2
    with pytest.raises(core.SyncError):transfer(a,b)
    assert a.files and not b.files

def test_no_strong_etag(stores):
    a,b=stores;a.etag='W/"weak"'
    with pytest.raises(core.SyncError):transfer(a,b)
    assert a.files and not b.files
    transfer(a,b,'copy');assert b.files

def test_target_readback_failed(stores):
    a,b=stores
    with patch.object(b,'apply',side_effect=lambda p,*args,**kwargs:b.files.update({p:b'wrong'})):
        with pytest.raises(core.SyncError,match='目标文件校验失败'):transfer(a,b)
    assert a.files['a.txt']==b'old'

def test_source_changed_after_target_write(stores):
    a,b=stores
    def changed(p,raw,*args,**kwargs):
        b.files[p]=raw;a.files['a.txt']=b'new'
    with patch.object(b,'apply',side_effect=changed):
        with pytest.raises(core.SyncError,match='源文件删除未确认'):transfer(a,b)
    assert a.files['a.txt']==b'new' and b.files['out.txt']==b'old'

def test_delete_failed(stores):
    a,b=stores;a.fail_delete=True
    with pytest.raises(core.SyncError,match='目标已复制'):transfer(a,b)
    assert a.files['a.txt']==b.files['out.txt']

def test_same_physical_path(stores):
    a,b=stores;b.files=a.files
    with pytest.raises(core.SyncError,match='目标已存在'):
        sm.transfer(a,b,dict(action='move',path='a.txt',target='a.txt',version=core.digest(b'old'),confirm=True))
    assert a.files['a.txt']==b'old'
