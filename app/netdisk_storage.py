"""Saved native netdisk connection adapter for file management and verified synchronization."""
import contextlib
import hashlib
import io
import json
import re
import secrets
import time
import main as core
import netdisk as nd

def revision(cfg):
    clean={k:v for k,v in cfg.items() if k not in ('_profile_id','workspace_revision','web_cookie','quota_snapshot')}
    return cfg.get('workspace_revision') or hashlib.sha256(json.dumps(clean,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

class NetdiskStorage:
    kind='netdisk'
    def __init__(self,console,cfg,max_bytes=float('inf')):
        self.console=console;self.data=console.data;self.cfg=dict(cfg);self.max_bytes=max_bytes
        self.ident=self.cfg['_profile_id'];self.original={k:v for k,v in cfg.items() if k!='_profile_id'}
    def __enter__(self):
        if getattr(self,'bound_revision',None):
            # A historical archive adapter can be constructed before a
            # different replica finishes reading and rotates this account's
            # refresh token. Re-open with fresh credentials, never a new binding.
            cfg=nd.saved(self.console,self.ident)
            if revision(cfg)!=self.bound_revision:nd.fail('网盘连接已变更，禁止继续原同步任务')
            self.original=dict(cfg);self.cfg={**cfg,'_profile_id':self.ident}
        transport=getattr(self,'media_transport',None)
        self.client=nd.Client(self.original,browsing=True) if transport is not None else nd.Client(self.original)
        self.client.bind_recovery(self.console,self.ident,self.original)
        if transport is not None:self.client._downloads=transport
        control=getattr(self,'_unified_control',None)
        if control:control.bind_client(self.client)
        self.client.__enter__();return self
    def __exit__(self,*args):
        try:
            if self.client.cfg!=self.original:
                with self.console.lock:
                    records=nd.records(self.console)
                    if records.get(self.ident)==self.original:
                        cfg=dict(self.client.cfg);cfg['workspace_revision']=revision(self.original)
                        records[self.ident]=cfg;nd.persist(self.console,records)
        finally:
            if getattr(self,'media_transport',None) is not None:self.client._downloads=None
            self.client.__exit__(*args)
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
        total=0 if row['size']==0 else self.client.stream_download(row,add,limit,stop=stop)
        self._check_stop(stop)
        # A fresh complete path resolution catches replacements/moves of the
        # file or its parent folders, even during a cached archive prewalk.
        after=self.entry(p,stop=stop)
        self._check_stop(stop)
        if total!=row['size'] or not self._same_row(after,row):
            nd.fail('网盘文件读取期间发生变化')
        return total
    def stream_read(self,p,write,limit=float('inf'),*,expected=None,item_id=None,stop=lambda:False):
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
        if item_id is not None and (not row or row['id']!=item_id):nd.fail('网盘项目已变化，请刷新')
        return self._stream_row(p,row,write,limit,stop)
    def read(self,p,missing=False,*,item_id=None):
        p=nd.relative(p)
        row=self.entry(p)
        if item_id is not None and (not row or row['id']!=item_id):nd.fail('网盘项目已变化，请刷新')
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
        # Direct archive upload already checked existing() and upload()
        # itself resolves/checks the fresh target before creating a session.
        if not getattr(body,'archive_direct_upload',False) and self.entry(p):nd.fail('目标已存在，不允许覆盖')
        if stop():nd.fail('任务已暂停或取消')
        upload.upload(self.client,p,body,size,stop=stop,progress=progress)
        try:return self.wait_entry(p,lambda r:r is not None and not r['directory'] and r['size']==size,stop)
        except core.SyncError as exc:
            # Provider has accepted the commit. Do not restart a full upload
            # simply because eventual-consistency listing has not caught up.
            raise upload.UploadUnavailable(core.safe_error(exc)) from None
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
    def copy_entry(self,p,q,directory,expected,stop=lambda:False):
        row=self.entry(p,stop=stop)
        if not self._matches_expected(row,expected) or row['directory']!=directory:nd.fail('网盘源项目已变化')
        if self.entry(q,stop=stop):nd.fail('目标已存在，不允许覆盖')
        self._check_stop(stop)
        self.client.mutate('copy',p,row['id'],q)
        copied=self.wait_entry(q,lambda r:r is not None and r['directory']==directory and r['id']!=row['id'] and (directory or r.get('size')==row.get('size')),stop)
        if not self._matches_expected(self.entry(p,stop=stop),row):nd.fail('原生复制期间源项目已变化')
        return copied

    def finish_transfer_stage(self,stage,stage_id,moved,*,guard,lookup,contents,delete):
        """Remove only this operation's empty staging directory after publish.

        Cloud directory indexes may show the old child temporarily even after
        the published target is visible. Wait for that exact child to disappear,
        never delete a nonempty or replaced directory, and never replay a delete
        whose acknowledgement is uncertain.
        """
        if not re.fullmatch(r'IPSync-传输暂存-[0-9a-f]{32}',stage.rsplit('/',1)[-1]) or not stage_id:
            nd.fail('传输暂存目录标识无效')
        def owned():
            guard()
            row=lookup()
            if row is not None and (row['id']!=stage_id or not row['directory']):
                nd.fail('副本已发布，但暂存目录标识已变化，未删除')
            return row
        def delay(attempt):
            if attempt<11:time.sleep(min(2.5,.3*(attempt+1)))
        for attempt in range(12):
            row=owned()
            if row is None:return
            children=contents()
            if not children:
                # Reconfirm the directory ID before submitting one delete.
                row=owned()
                if row is None:return
                break
            if len(children)!=1 or any(children[0].get(k)!=moved.get(k) for k in ('id','directory','path')):
                nd.fail('副本已发布，但暂存目录包含未知内容，已保留')
            delay(attempt)
        else:nd.fail('副本已发布，但网盘暂存目录仍未同步为空，请稍后刷新核对')
        error=None
        try:
            guard();delete(row)
        except Exception as exc:
            # A timeout may mean the provider accepted the deletion. Check its
            # result without repeating any mutation.
            error=exc
        for attempt in range(12):
            if owned() is None:return
            delay(attempt)
        suffix=('；'+core.safe_error(error)) if error else ''
        nd.fail('副本已发布，但网盘尚未确认清理空暂存目录'+suffix+'，请稍后刷新核对')

    def cleanup_transfer_stage(self,stage,stage_row,moved,*,stop,guard):
        def lookup():return self.entry(stage,stop=stop)
        def contents():return self.list(stage,stop=stop)
        def delete(row):self.client.mutate('delete',stage,row['id'])
        self.finish_transfer_stage(stage,stage_row['id'],moved,guard=guard,lookup=lookup,contents=contents,delete=delete)

    def tianyi_copy_named(self,p,q,source,stage,*,stop=lambda:False,guard=lambda:None,light_guard=lambda:None,report=lambda *args:None):
        """Copy a regular file under a new name, using a validated directory ID.

        For deep paths, repeatedly traversing ancestors after each of the five
        provider mutations dominates transfer times. Resolve the parent once,
        poll its exact ID and the owned staging folder directly, then re-resolve
        both parents before publication. Never download/re-upload the file.
        """
        if self.client.provider!='tianyi' or source['directory'] or p==q or p.rsplit('/',1)[-1]==q.rsplit('/',1)[-1]:
            nd.fail('原生副本操作参数无效')
        c=self.client;parent=q.rpartition('/')[0];src_parent=p.rpartition('/')[0]
        stage_name=stage.rsplit('/',1)[-1];src_name=p.rsplit('/',1)[-1];dst_name=q.rsplit('/',1)[-1]
        if stage.rpartition('/')[0]!=parent or not re.fullmatch(r'IPSync-传输暂存-[0-9a-f]{32}',stage_name):
            nd.fail('暂存目录无效')
        guard();c.cache.clear()
        with self._listing_stop(stop):
            parent_id=c.directory(parent)
            source_parent_id=parent_id if src_parent==parent else c.directory(src_parent)
        def check():
            self._check_stop(stop);light_guard()
        def listing(folder,ident):
            check()
            with self._listing_stop(stop):
                return c._list(folder,ident)
        def get(rows,name):
            matched=[r for r in rows if r['name'].casefold()==name.casefold()]
            if len(matched)>1 or matched and matched[0]['name']!=name:nd.fail('网盘同名或大小写冲突：'+name)
            return matched[0] if matched else None
        def wait(folder,ident,name,condition):
            for attempt in range(8):
                values=listing(folder,ident);row=get(values,name)
                if condition(row):return row,values
                if attempt<7:time.sleep(.18+.24*attempt)
            nd.fail('网盘操作已提交但暂未确认：'+nd.join(folder,name))
        def batch(action,row,target=''):
            check()
            items=[{'fileId':row['id'],'fileName':row['name'],'isFolder':int(row['directory'])}]
            c.tianyi('POST','batch/createBatchTask',data={'type':action,'targetFolderId':target,'taskInfos':json.dumps(items,ensure_ascii=False,separators=(',',':'))})
        values=listing(parent,parent_id)
        original=get(values,src_name) if src_parent==parent else get(listing(src_parent,source_parent_id),src_name)
        if not self._matches_expected(original,source):nd.fail('源文件已变化，请刷新')
        if get(values,stage_name) or get(values,dst_name):nd.fail('副本目标或暂存目录已存在，禁止覆盖')
        report('创建网盘副本暂存目录',0,source['size'])
        check();c.tianyi('POST','file/createFolder',data={'parentFolderId':parent_id,'folderName':stage_name})
        owned,_=wait(parent,parent_id,stage_name,lambda r:bool(r and r['directory']))
        stage_id=owned['id']
        report('天翼云盘原生复制',0,source['size'])
        batch('COPY',original,stage_id)
        copied,_=wait(stage,stage_id,src_name,lambda r:bool(r and not r['directory'] and r['id']!=source['id'] and r['size']==source['size']))
        report('命名网盘副本',0,source['size'])
        check();c.tianyi('POST','file/renameFile',data={'fileId':copied['id'],'destFileName':dst_name})
        renamed,items=wait(stage,stage_id,dst_name,lambda r:bool(r and not r['directory'] and r['id']==copied['id'] and r['size']==source['size']))
        if len(items)!=1:nd.fail('暂存目录内容已变化，禁止发布')
        # Re-resolve the real paths just before MOVE. Do not publish into an
        # identically named replacement directory, or overwrite an entry that
        # appeared during the copy.
        guard();c.cache.clear()
        with self._listing_stop(stop):
            current_parent=c.directory(parent);current_source_parent=current_parent if src_parent==parent else c.directory(src_parent)
            if current_parent!=parent_id or current_source_parent!=source_parent_id:nd.fail('源或目标目录已变化')
        values=listing(parent,parent_id)
        current_source=get(values,src_name) if src_parent==parent else get(listing(src_parent,source_parent_id),src_name)
        current_stage=get(values,stage_name)
        if not self._matches_expected(current_source,source) or not current_stage or current_stage['id']!=stage_id or get(values,dst_name):
            nd.fail('源或目标已变化，禁止发布')
        final_items=listing(stage,stage_id)
        if len(final_items)!=1 or not self._matches_expected(get(final_items,dst_name),renamed):nd.fail('暂存副本已变化，未发布')
        report('发布网盘副本',0,source['size'])
        batch('MOVE',renamed,parent_id)
        published,values=wait(parent,parent_id,dst_name,lambda r:bool(r and not r['directory'] and r['id']==renamed['id'] and r['size']==source['size']))
        current_source=get(values,src_name) if src_parent==parent else get(listing(src_parent,source_parent_id),src_name)
        if not self._matches_expected(current_source,source):nd.fail('复制期间源文件已变化，请核对')
        report('清理网盘暂存目录',source['size'],source['size'])
        # The parent and stage have known IDs. Poll their fresh lists directly,
        # including delayed source-index removal after MOVE.
        self.finish_transfer_stage(stage,stage_id,renamed,guard=check,
            lookup=lambda:get(listing(parent,parent_id),stage_name),
            contents=lambda:listing(stage,stage_id),delete=lambda row:batch('DELETE',row))
        c.cache.clear()
        return published

    def remove_entry(self,p,ident=None,expected=None):
        row=self.entry(p)
        if not row or ident is not None and row['id']!=ident or expected is not None and not self._matches_expected(row,expected):nd.fail('网盘源项目已变化，未删除')
        self.client.mutate('delete',p,row['id']);self.wait_entry(p,lambda r:r is None)
    def check_binding(self):
        # Credential rotations preserve workspace_revision. Explicit saved
        # account/root changes and removed connections must never redirect a
        # synchronization job or a pending archive to another account.
        cfg=nd.saved(self.console,self.ident)
        if revision(cfg)!=revision(self.original):nd.fail('网盘连接已变更，禁止继续同步或发布文件')
        return cfg
    def reconnect(self):
        self.check_binding()
        cfg=dict(self.client.cfg);workers=nd.transfer_workers(self.client)
        self.client.__exit__(None,None,None)
        self.client=nd.Client(cfg);self.client.bind_recovery(self.console,self.ident,self.original);self.client._transfer_workers=workers
        control=getattr(self,'_unified_control',None)
        if control:control.bind_client(self.client)
        self.client.__enter__()
    def stream_replace(self,p,body,size,wanted,previous,*,stop=lambda:False,progress=lambda n:None,guard=lambda:None,expected=None,verify_content=True):
        """Verify a staged upload before renaming the previous file.

        Providers have no common atomic overwrite protocol. The old file is
        preserved under a recovery name until the replacement is published
        and independently hashed by default. Direct archive upload may rely
        on the provider commit and identity/size instead. A failure leaves a recoverable original,
        rather than deleting or overwriting an unverified object.
        """
        guard();self._check_stop(stop)
        old=self.entry(p,stop=stop)
        if not old or old['directory'] or (expected is not None and not self._matches_expected(old,expected)):
            nd.fail('网盘目标已变化')
        if verify_content and self.digest(p,stop)!=previous:nd.fail('网盘目标内容已变化')
        parent=p.rpartition('/')[0]
        stage=nd.join(parent,'.ipsync-sync-'+secrets.token_hex(20)+'.part')
        backup=nd.join(parent,'IPSync-恢复-'+secrets.token_hex(8)+'-'+p.rsplit('/',1)[-1][:200])
        new=self.stream_create(stage,body,size,stop=stop,progress=progress)
        if verify_content and self.digest(stage,stop)!=wanted:nd.fail('网盘暂存文件内容校验失败，原文件未更改')
        guard();self._check_stop(stop)
        again=self.entry(p,stop=stop)
        if not self._same_row(again,old) or verify_content and self.digest(p,stop)!=previous:nd.fail('网盘源文件已改变，原文件未覆盖')
        try:
            self.rename_entry(p,backup,False,expected=old)
            guard();self._check_stop(stop)
            self.rename_entry(stage,p,False,expected=new)
            if verify_content and self.digest(p,stop)!=wanted:nd.fail('已发布文件内容校验失败')
        except Exception as exc:
            with contextlib.suppress(Exception):
                if not self.entry(p) and (self.entry(backup) or {}).get('id')==old['id']:
                    self.rename_entry(backup,p,False)
            nd.fail('网盘发布未确认，原文件或恢复副本保留于 '+backup+'；'+core.safe_error(exc))
        # Only remove the old bytes after a verified publish and a fresh
        # identity/content check of the recovery entry itself.
        try:
            guard();self._check_stop(stop)
            saved=self.entry(backup,stop=stop)
            if not saved or saved['id']!=old['id'] or saved['directory'] or verify_content and self.digest(backup,stop)!=previous:
                nd.fail('原文件恢复副本已变化，未清理')
            self.remove_entry(backup,old['id'],expected=saved)
        except Exception as exc:
            nd.fail(('新内容已校验' if verify_content else '新内容已上传')+'，原文件恢复副本仍在 '+backup+'；'+core.safe_error(exc))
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
        if delete:self.remove_entry(p,old['id'],expected=old);return
        self.stream_replace(p,io.BytesIO(raw),len(raw),core.digest(raw),old_digest,expected=old)
