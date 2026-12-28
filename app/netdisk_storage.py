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
    def list(self,p):
        self.client.cache.clear()
        return self.client.list(p)
    def entry(self,p):
        p=nd.relative(p,True)
        if not p:return {'path':'','name':'','directory':True,'id':self.original['root'],'size':None,'modified':None}
        parent=''
        for part in p.split('/'):
            entries=self.list(parent)
            row=next((e for e in entries if e['name']==part),None)
            if not row:return None
            parent=nd.join(parent,part)
            if parent!=p and not row['directory']:return None
        return row
    @staticmethod
    def token(row,digest):
        return 'netdisk:'+hashlib.sha256((row['id']+'\0'+digest).encode()).hexdigest()
    def stream_read(self,p,write,limit=float('inf')):
        row=self.entry(p)
        if not row or row['directory']:nd.fail('请选择普通网盘文件')
        if row['size']>limit:nd.fail('文件超过大小上限')
        payload,_=self.client.download(p,row['id'])
        try:
            total=0
            while chunk:=payload.file.read(1024*1024):
                total+=len(chunk)
                if total>min(limit,row['size']):nd.fail('网盘文件大小变化')
                write(chunk)
            after=self.entry(p)
            if total!=row['size'] or not after or any(after.get(k)!=row.get(k) for k in ('id','size','modified','directory')):
                nd.fail('网盘文件读取期间发生变化')
            return total
        finally:payload.close()
    def read(self,p,missing=False):
        row=self.entry(p)
        if row is None and missing:return None,None
        if not row or row['directory']:nd.fail('网盘文件不存在或不是普通文件')
        if row['size']>self.max_bytes:nd.fail('文件超过大小上限')
        core.check_file_memory(row['size'],multiplier=3)
        out=io.BytesIO();self.stream_read(p,out.write,self.max_bytes);raw=out.getvalue()
        after=self.entry(p)
        if not after or after['id']!=row['id']:nd.fail('网盘源文件已变化')
        return raw,self.token(after,core.digest(raw))
    def digest(self,p,stop=lambda:False):
        h=hashlib.sha256()
        def add(chunk):
            if stop():nd.fail('任务已暂停或取消')
            h.update(chunk)
        self.stream_read(p,add);return h.hexdigest()
    def wait_entry(self,p,check,stop=lambda:False):
        for attempt in range(6):
            if stop():nd.fail('任务已暂停或取消')
            row=self.entry(p)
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
    def rename_entry(self,p,q,directory=None):
        row=self.entry(p)
        if not row or directory is not None and row['directory']!=directory:nd.fail('网盘源项目已变化')
        if self.entry(q):nd.fail('目标已存在，不允许覆盖')
        action='rename' if p.rpartition('/')[0]==q.rpartition('/')[0] else 'move'
        self.client.mutate(action,p,row['id'],q)
        target=self.wait_entry(q,lambda r:r is not None and r['id']==row['id'] and r['directory']==row['directory'])
        self.wait_entry(p,lambda r:r is None)
        return target
    def remove_entry(self,p,ident=None):
        row=self.entry(p)
        if not row or ident is not None and row['id']!=ident:nd.fail('网盘源项目已变化，未删除')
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
