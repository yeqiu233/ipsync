"""Saved native netdisk connection adapter for the manual file workspace only."""
import contextlib
import hashlib
import io
import json
import secrets
import time
import main as core
import netdisk as nd

def revision(cfg):
    clean={k:v for k,v in cfg.items() if k not in ('_profile_id','workspace_revision','web_cookie')}
    return cfg.get('workspace_revision') or hashlib.sha256(json.dumps(clean,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

class NetdiskStorage:
    kind='netdisk'
    def __init__(self,console,cfg,max_bytes=float('inf')):
        self.console=console;self.data=console.data;self.cfg=dict(cfg);self.max_bytes=max_bytes
        self.ident=self.cfg['_profile_id'];self.original={k:v for k,v in cfg.items() if k!='_profile_id'}
    def __enter__(self):
        self.client=nd.Client(self.original);self.client.__enter__();return self
    def __exit__(self,*args):
        try:
            if self.client.cfg!=self.original:
                with self.console.lock:
                    records=nd.records(self.console)
                    if records.get(self.ident)==self.original:
                        cfg=dict(self.client.cfg);cfg['workspace_revision']=revision(self.original)
                        records[self.ident]=cfg;nd.persist(self.console,records)
        finally:self.client.__exit__(*args)
    def bounded(self,raw):
        if len(raw)>self.max_bytes:raise core.SyncError('文件超过大小上限')
        return raw
    @contextlib.contextmanager
    def _listing_stop(self,stop):
        previous=self.client._cancel_list
        self.client._cancel_list=stop
        try:yield
        finally:self.client._cancel_list=previous
    def list(self,p,*,fresh=True,stop=lambda:False):
        # A prewalk may reuse previously resolved parent folders; manual
        # listing and mutations default to fresh validation of the path.
        self._check_stop(stop)
        if fresh:self.client.cache.clear()
        with self._listing_stop(stop):return self.client.list(p)
    def entry(self,p,*,fresh=True,stop=lambda:False):
        self._check_stop(stop)
        p=nd.relative(p,True)
        if not p:return {'path':'','name':'','directory':True,'id':self.original['root'],'size':None,'modified':None}
        # Clear *once* per resolution. Client.directory() consults ancestor
        # lists, and clearing again for each segment makes a deep lookup
        # quadratic in provider HTTP requests.
        if fresh:self.client.cache.clear()
        parent=''
        with self._listing_stop(stop):
            for part in p.split('/'):
                self._check_stop(stop)
                entries=self.client.list(parent)
                row=next((e for e in entries if e['name']==part),None)
                if not row:return None
                parent=nd.join(parent,part)
                if parent!=p and not row['directory']:return None
        return row
    def entry_many(self,paths,*,stop=lambda:False):
        # One fresh snapshot for a batch of paths; group sibling name lookups
        # so 20,000 selected siblings don't scan the same list 20,000 times.
        self.client.cache.clear();indexed={};resolved={};out={}
        with self._listing_stop(stop):
            for value in paths:
                self._check_stop(stop);p=nd.relative(value,True)
                if not p:
                    out[p]={'path':'','name':'','directory':True,'id':self.original['root'],'size':None,'modified':None}
                    continue
                parent='';row=None
                for part in p.split('/'):
                    self._check_stop(stop);q=nd.join(parent,part)
                    if q not in resolved:
                        if parent not in indexed:indexed[parent]={e['name']:e for e in self.client.list(parent)}
                        resolved[q]=indexed[parent].get(part)
                    row=resolved[q]
                    if not row or (q!=p and not row['directory']):
                        row=None;break
                    parent=q
                out[p]=row
        return out
    @staticmethod
    def _matches_expected(row,expected):
        keys=('id','directory','size','modified','path')
        return (isinstance(expected,dict) and row is not None and
                'id' in expected and 'directory' in expected and
                all(k not in expected or expected[k]==row.get(k) for k in keys))
    @staticmethod
    def token(row,digest):
        return 'netdisk:'+hashlib.sha256((row['id']+'\0'+digest).encode()).hexdigest()
    @staticmethod
    def _same_row(a,b):
        return bool(a and b) and all(a.get(k)==b.get(k) for k in ('path','id','size','modified','directory'))
    @staticmethod
    def _check_stop(stop):
        if stop():nd.fail('任务已暂停或取消')
    def _stream_row(self,p,row,write,limit,stop):
        self._check_stop(stop)
        if not row or row['directory'] or type(row.get('size')) is not int or row['size']<0:nd.fail('请选择普通网盘文件')
        if row['size']>limit:nd.fail('文件超过大小上限')
        def add(chunk):
            self._check_stop(stop)
            write(chunk)
        total=self.client.stream_download(row,add,limit,stop=stop)
        self._check_stop(stop)
        # A fresh complete path resolution catches replacements/moves of the
        # file or its parent folders, even during a cached archive prewalk.
        after=self.entry(p,stop=stop)
        self._check_stop(stop)
        if total!=row['size'] or not self._same_row(after,row):
            nd.fail('网盘文件读取期间发生变化')
        return total
    def stream_read(self,p,write,limit=float('inf'),*,expected=None,stop=lambda:False):
        p=nd.relative(p)
        self._check_stop(stop)
        if expected is None:
            row=self.entry(p,stop=stop)
        else:
            # Expected is an internal archive prewalk entry. Reuse resolved
            # ancestors, but refresh the *actual* parent directory immediately
            # before obtaining a provider download link for this file ID.
            if not isinstance(expected,dict) or expected.get('path')!=p or expected.get('directory'):
                nd.fail('网盘源文件已变化')
            parent,_,name=p.rpartition('/')
            self.client.cache.pop(parent,None)
            with self._listing_stop(stop):
                row=next((r for r in self.client.list(parent) if r['name']==name),None)
            if not self._same_row(row,expected):nd.fail('网盘源文件已变化')
        return self._stream_row(p,row,write,limit,stop)
    def read(self,p,missing=False):
        p=nd.relative(p)
        row=self.entry(p)
        if row is None and missing:return None,None
        if not row or row['directory']:nd.fail('网盘文件不存在或不是普通文件')
        if row['size']>self.max_bytes:nd.fail('文件超过大小上限')
        core.check_file_memory(row['size'],multiplier=3)
        out=io.BytesIO()
        self._stream_row(p,row,out.write,self.max_bytes,lambda:False);raw=out.getvalue()
        return raw,self.token(row,core.digest(raw))
    def digest(self,p,stop=lambda:False):
        h=hashlib.sha256()
        self.stream_read(p,h.update,stop=stop);return h.hexdigest()
    def wait_entry(self,p,check,stop=lambda:False):
        for attempt in range(6):
            if stop():nd.fail('任务已暂停或取消')
            row=self.entry(p,stop=stop)
            if check(row):return row
            if attempt<5:time.sleep(.3*(attempt+1))
        nd.fail('网盘已提交操作但结果尚未确认，请刷新核对')
    def stream_create(self,p,body,size,*,stop=lambda:False,progress=lambda n:None):
        import netdisk_upload as upload
        if self.entry(p):nd.fail('目标已存在，不允许覆盖')
        if stop():nd.fail('任务已暂停或取消')
        upload.upload(self.client,p,body,size,stop=stop,progress=progress)
        row=self.wait_entry(p,lambda r:r is not None and not r['directory'] and r['size']==size,stop)
        return row
    def mkdir(self,p):
        self.client.cache.clear();self.client.mkdir(p)
        return self.wait_entry(p,lambda row:row is not None and row['directory'])
    def rename_entry(self,p,q,directory=None,expected=None):
        row=self.entry(p)
        if not row or directory is not None and row['directory']!=directory or expected is not None and not self._matches_expected(row,expected):nd.fail('网盘源项目已变化')
        if self.entry(q):nd.fail('目标已存在，不允许覆盖')
        action='rename' if p.rpartition('/')[0]==q.rpartition('/')[0] else 'move'
        self.client.mutate(action,p,row['id'],q)
        target=self.wait_entry(q,lambda r:r is not None and r['id']==row['id'] and r['directory']==row['directory'])
        self.wait_entry(p,lambda r:r is None)
        return target
    def remove_entry(self,p,ident=None,expected=None):
        row=self.entry(p)
        if not row or ident is not None and row['id']!=ident or expected is not None and not self._matches_expected(row,expected):nd.fail('网盘源项目已变化，未删除')
        self.client.mutate('delete',p,row['id']);self.wait_entry(p,lambda r:r is None)
    def apply(self,p,raw,version,delete=False,create=False):
        if not delete:self.bounded(raw)
        if create:
            self.stream_create(p,io.BytesIO(raw),len(raw))
            if self.digest(p)!=core.digest(raw):nd.fail('网盘上传后内容校验失败')
            return
        old=self.entry(p)
        if not old or old['directory']:nd.fail('网盘文件已变化')
        old_digest=self.digest(p)
        if self.token(old,old_digest)!=version:nd.fail('网盘文件已修改，请重新打开')
        if delete:self.remove_entry(p,old['id']);return
        # Upload and validate the edited content before ever moving the original.
        # Preserve a recovery copy when publication or verification is uncertain.
        parent=p.rpartition('/')[0]
        stage=nd.join(parent,'.ipsync-sync-'+secrets.token_hex(20)+'.part')
        backup=nd.join(parent,'IPSync-恢复-'+secrets.token_hex(8)+'-'+p.rsplit('/',1)[-1])
        new=self.stream_create(stage,io.BytesIO(raw),len(raw))
        wanted=core.digest(raw)
        if self.digest(stage)!=wanted:nd.fail('编辑暂存文件内容校验失败，原文件未更改')
        again=self.entry(p)
        if not again or again['id']!=old['id'] or self.digest(p)!=old_digest:nd.fail('网盘源文件已改变，原文件未覆盖')
        self.rename_entry(p,backup,False)
        try:
            self.rename_entry(stage,p,False)
            if self.digest(p)!=wanted:nd.fail('已发布文件内容校验失败')
        except Exception as exc:
            with contextlib.suppress(Exception):
                if not self.entry(p) and (self.entry(backup) or {}).get('id')==old['id']:self.rename_entry(backup,p,False)
            nd.fail('编辑发布未确认，原文件或恢复副本保留于 '+backup+'；'+core.safe_error(exc))
        # Never remove recovery content until new bytes have been independently verified.
        try:self.remove_entry(backup,old['id'])
        except Exception as exc:nd.fail('新内容已校验，原文件恢复副本仍在 '+backup+'；'+core.safe_error(exc))
