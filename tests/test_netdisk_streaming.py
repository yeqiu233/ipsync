"""Deterministic provider call-count and bounded-memory streaming regressions."""
import io
import json
import tempfile
import threading
import tracemalloc
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import netdisk as nd
from netdisk_storage import NetdiskStorage
import storage_manager as sm


class Response:
    def __init__(self,obj=None,*,length=None,generator=None,status=200,headers=None):
        self.status_code=status
        self.headers=headers or {}
        if length is not None:self.headers['Content-Length']=str(length)
        self.cookies={};self.generator=generator
        self.raw=json.dumps(obj).encode() if obj is not None else b''
        self.closed=False
    def __enter__(self):return self
    def __exit__(self,*_):self.closed=True
    def iter_content(self,size):
        if self.generator is not None:yield from self.generator(size)
        else:yield self.raw


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.console=SimpleNamespace(data=Path(self.tmp.name),lock=threading.RLock())
        cfg={'provider':'quark','root':'0','label':'Fixture','credential':'cookie=secret','auth_mode':'cookie',
             '_profile_id':'a'*20}
        self.storage=NetdiskStorage(self.console,cfg).__enter__()
        self.addCleanup(self.storage.__exit__,None,None,None)
        self.depth=6;self.path='/'.join(['d'+str(i) for i in range(1,self.depth+1)])+'/a.txt'
        self.file_id='file1';self.modified=1700000000000;self.size=3
        self.list_calls=[];self.link_calls=[];self.siblings=0
        def metadata(method,url,**kw):
            if url.endswith('/file/download'):
                self.link_calls.append(kw['json'])
                return Response({'code':0,'status':200,'data':[{'download_url':'https://bucket.aliyuncs.com/object'}]})
            self.assertTrue(url.endswith('/file/sort'),url)
            directory=int(kw['params']['pdir_fid']);self.list_calls.append(directory)
            if directory<self.depth:
                rows=[{'file_name':'d'+str(directory+1),'fid':str(directory+1),'file':False,'updated_at':self.modified}]
            else:
                rows=[{'file_name':'a.txt','fid':self.file_id,'file':True,'updated_at':self.modified,'size':self.size}]
                rows.extend({'file_name':'s'+str(i)+'.txt','fid':'s'+str(i),'file':True,'updated_at':self.modified,'size':3} for i in range(self.siblings))
            # simulate provider pagination at 100 entries
            start=(kw['params']['_page']-1)*100;total=len(rows)
            return Response({'code':0,'status':200,'data':{'list':rows[start:start+100]},'metadata':{'_total':total}})
        p=patch.object(nd.requests.Session,'request',side_effect=metadata);p.start();self.addCleanup(p.stop)

    def snapshot(self):
        self.storage.client.cache.clear();folder=''
        for i in range(1,self.depth+1):
            self.storage.list(folder,fresh=False)
            folder=nd.join(folder,'d'+str(i))
        return self.storage.list(folder,fresh=False)[0]

    def test_deep_path_provider_calls_and_no_intermediate_spool(self):
        # Reproduce the old adapter's two complete entry resolutions:
        # list() cleared all ancestors on *every* path segment.
        for _ in range(2):
            parent=''
            for part in self.path.split('/'):
                self.storage.client.cache.clear()
                rows=self.storage.client.list(parent)
                row=next(r for r in rows if r['name']==part)
                parent=nd.join(parent,part)
        old=len(self.list_calls)
        self.assertEqual(old,2*sum(range(1,self.depth+2)))
        row=self.snapshot()
        self.list_calls.clear()
        out=io.BytesIO()
        response=Response(length=3,generator=lambda _:iter((b'a',b'bc')))
        with patch.object(nd.ndl.Transport,'get',return_value=response) as get,patch.object(sm,'DownloadPayload',side_effect=AssertionError('unexpected spool')):
            self.assertEqual(self.storage.stream_read(self.path,out.write,expected=row),3)
        self.assertEqual(out.getvalue(),b'abc')
        # One fresh containing folder before, complete path after, not two
        # nested ancestor scans. Download-link and content each requested once.
        new=len(self.list_calls)
        self.assertEqual(new,self.depth+2)
        self.assertEqual(len(self.link_calls),1);self.assertEqual(get.call_count,1)
        self.assertTrue(response.closed)
        self.assertGreaterEqual((old-new)/old,.8)
        print(f'deep path metadata fixture: {old} -> {new} HTTP listings ({(old-new)/old:.1%} fewer)')

    def test_preview_checks_id_once_before_stream_and_rechecks_after(self):
        response=Response(length=3,generator=lambda _:iter((b'abc',)))
        with patch.object(nd.ndl.Transport,'get',return_value=response) as get:
            payload=sm.download_payload(self.storage,self.path,False,item_id=self.file_id)
            self.addCleanup(payload.close)
            self.assertEqual(payload.file.read(),b'abc')
            self.assertEqual(self.list_calls,list(range(self.depth+1))*2)
            with self.assertRaises(nd.core.SyncError):
                sm.download_payload(self.storage,self.path,False,item_id='replaced')
            self.assertEqual(get.call_count,1)

    def test_grouped_siblings_snapshot(self):
        self.siblings=150
        prefix=self.path.rpartition('/')[0]
        names=[prefix+'/s'+str(i)+'.txt' for i in range(self.siblings)]
        self.list_calls.clear()
        rows=self.storage.entry_many(names+['missing'])
        self.assertEqual(len(rows),151)
        self.assertIsNone(rows['missing'])
        self.assertTrue(all(rows[p]['id']=='s'+str(i) for i,p in enumerate(names)))
        self.assertEqual(len(self.list_calls),self.depth+2) # 6 parents + 2 paginated leaf lists

    def test_read_rejects_changed_source_and_uses_snapshot_only_as_hint(self):
        self.snapshot();row=self.storage.entry(self.path,fresh=False)
        self.file_id='replacement'
        with patch.object(nd.ndl.Transport,'get') as get:
            with self.assertRaisesRegex(nd.core.SyncError,'源文件已变化'):
                self.storage.stream_read(self.path,lambda _:None,expected=row)
            get.assert_not_called()
        self.file_id='file1'
        row=self.snapshot()
        def write(chunk):self.modified+=1000
        with patch.object(nd.ndl.Transport,'get',return_value=Response(length=3,generator=lambda _:iter((b'abc',)))):
            with self.assertRaisesRegex(nd.core.SyncError,'读取期间发生变化'):
                self.storage.stream_read(self.path,write,expected=row)

    def test_stream_updates_before_end_bounded_memory_and_cancel(self):
        self.size=64*1024*1024
        row=self.snapshot();count=0;chunks=[]
        def generate(n):
            self.assertLessEqual(n,128*1024)
            for start in range(0,self.size,n):
                # Writer must already have received earlier chunks. A complete
                # temporary download, followed by local copies, fails here.
                self.assertEqual(count,start)
                chunks.append(start)
                yield b'x'*min(n,self.size-start)
        def add(data):
            nonlocal count
            count+=len(data)
        response=Response(length=self.size,generator=generate)
        tracemalloc.start()
        try:
            with patch.object(nd.ndl.Transport,'get',return_value=response),patch.object(sm,'DownloadPayload',side_effect=AssertionError('unexpected spool')):
                self.assertEqual(self.storage.stream_read(self.path,add,expected=row),self.size)
            _,peak=tracemalloc.get_traced_memory()
        finally:tracemalloc.stop()
        self.assertLess(peak,4*1024*1024)
        self.assertEqual(count,self.size)
        print(f'stream memory fixture: {self.size/(1024*1024):.0f} MiB streamed; peak Python allocations {peak/(1024*1024):.2f} MiB')
        count=0;chunks.clear()
        row=self.snapshot();response=Response(length=self.size,generator=generate)
        with patch.object(nd.ndl.Transport,'get',return_value=response):
            with self.assertRaisesRegex(nd.core.SyncError,'暂停或取消'):
                self.storage.stream_read(self.path,add,expected=row,stop=lambda:count>0)
        self.assertEqual(count,nd.DOWNLOAD_CHUNK)
        self.assertEqual(len(chunks),1)
        self.assertTrue(response.closed)

    def test_content_length_stream_size_and_cookie_redirect_isolation(self):
        row=self.snapshot()
        for response in (Response(length=2,generator=lambda _:iter((b'ab',))),
                         Response(generator=lambda _:iter((b'ab',))),
                         Response(generator=lambda _:iter((b'abcd',)))):
            with patch.object(nd.ndl.Transport,'get',return_value=response):
                with self.assertRaises(nd.core.SyncError):
                    self.storage.stream_read(self.path,lambda _:None,expected=row)
        # The pinned transport has no ambient cookie jar. After a real CDN
        # redirect the provider Cookie must not be reintroduced, even when a
        # later hop returns to a provider-owned hostname.
        c=self.storage.client;calls=[]
        def get(url,**kw):
            self.assertFalse(hasattr(c._downloads,'cookies'))
            calls.append((url,kw))
            if len(calls)==1:return Response(status=302,headers={'Location':'https://bucket.aliyuncs.com/object'})
            if len(calls)==2:return Response(status=302,headers={'Location':'https://drive.quark.cn/final'})
            return Response(length=3,generator=lambda _:iter((b'abc',)))
        with patch.object(c,'download_link',return_value='https://drive.quark.cn/d'),patch.object(nd.ndl.Transport,'get',side_effect=get):
            self.assertEqual(c.stream_download(row,lambda _:None),3)
            self.assertEqual(c.stream_download(row,lambda _:None),3)
        self.assertIn('Cookie',calls[0][1]['headers']);self.assertNotIn('Cookie',calls[1][1]['headers'])
        self.assertNotIn('Cookie',calls[2][1]['headers']);self.assertIn('Cookie',calls[3][1]['headers'])
        self.assertTrue(all(x[1]['headers']['Accept-Encoding']=='identity' for x in calls))
        self.assertFalse(hasattr(c._downloads,'cookies'))

    def test_expected_mutation_rejects_same_id_changed_metadata(self):
        row=self.storage.entry(self.path)
        self.modified+=1000
        self.assertTrue(self.storage._matches_expected(self.storage.entry(self.path),{'id':row['id'],'directory':False}))
        with patch.object(self.storage.client,'mutate') as mutate:
            with self.assertRaisesRegex(nd.core.SyncError,'源项目已变化'):
                self.storage.remove_entry(self.path,row['id'],expected=row)
            with self.assertRaisesRegex(nd.core.SyncError,'源项目已变化'):
                self.storage.rename_entry(self.path,self.path+'-new',False,expected=row)
            mutate.assert_not_called()

if __name__=='__main__':unittest.main()
