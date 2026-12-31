"""File workspace: bounded upload sessions, durable transfer queue and safe recycle plans."""
import base64
import contextlib
import concurrent.futures
import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
from pathlib import Path
import main as core
import storage_locks

CHUNK=1024*1024
RESERVE=128*CHUNK
PREFIX='.ipsync-sync-workspace-'
MAX_ITEMS=20000
TASK_CREATED_SQL="CAST(json_extract(payload,'$.created') AS REAL)"
TASK_KIND_SQL="json_extract(payload,'$.kind')"
TASK_KINDS=('upload','copy','move','compress','extract','hash')
TASK_SEARCH_SQL=(
    "workspace_fold(COALESCE(json_extract(payload,'$.path'),'') || char(10) || "
    "COALESCE(json_extract(payload,'$.source_path'),'') || char(10) || "
    "COALESCE(json_extract(payload,'$.kind'),'') || char(10) || "
    "CASE json_extract(payload,'$.kind') WHEN 'upload' THEN '上传' WHEN 'copy' THEN '复制' "
    "WHEN 'move' THEN '移动' WHEN 'compress' THEN '压缩' WHEN 'extract' THEN '解压' WHEN 'hash' THEN '文件哈希' ELSE '' END)"
)
TASK_STATES=('receiving','queued','running','success','paused','error','interrupted','cancelled','pausing','cancelling')
HISTORY_SECONDS=30*86400
DEFAULT_TRANSFER_WORKERS=4
TRANSFER_WORKER_CHOICES=(1,2,4,8,16)
# Retryable failures, paused/receiving tasks and interrupted queue jobs are
# not history yet. Inline operations cannot be retried by this queue.
HISTORY_SQL="(state IN ('success','cancelled') OR (state IN ('error','interrupted') AND json_extract(payload,'$.inline')=1))"
HISTORY_END_SQL="COALESCE(CAST(json_extract(payload,'$.ended') AS REAL),(SELECT MAX(time) FROM events WHERE events.id=tasks.id),"+TASK_CREATED_SQL+")"
def task_filters(obj):
    # All criteria are bound values. Date boundaries are the browser's local
    # calendar midnights in Unix seconds; upper bound is exclusive.
    filters=[];args=[]
    state=obj.get('state','')
    if state:
        if state not in TASK_STATES:fail('任务状态无效')
        filters.append('state=?');args.append(state)
    kind=obj.get('kind','')
    if not isinstance(kind,str) or kind and kind not in TASK_KINDS:fail('任务类型无效')
    if kind:filters.append(TASK_KIND_SQL+'=?');args.append(kind)
    query=obj.get('query','')
    if not isinstance(query,str) or len(query)>512:fail('搜索关键词无效或过长')
    query=query.strip().casefold()
    if query:
        filters.append('instr('+TASK_SEARCH_SQL+',?)>0');args.append(query)
    start=obj.get('created_from');end=obj.get('created_before')
    for value in (start,end):
        if value is not None and (type(value) not in (int,float) or not 0<=value<=253402300800):
            fail('任务日期范围无效')
    if start is not None and end is not None and start>=end:fail('开始日期不能晚于结束日期')
    if start is not None:filters.append(TASK_CREATED_SQL+'>=?');args.append(start)
    if end is not None:filters.append(TASK_CREATED_SQL+'<?');args.append(end)
    return (' WHERE '+' AND '.join(filters) if filters else ''),args
def fail(message):raise core.SyncError(message)
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str)
def fingerprint(value):return hashlib.sha256(canonical(value).encode()).hexdigest()
def internal_name(name):
    return name.startswith(PREFIX) or bool(re.fullmatch(r'\.ipsync-(?:archive|sync)-[0-9a-f]{40}\.part',name))
def path(value,root=False):
    import storage_manager as sm
    p=sm.path(value,root)
    if any(internal_name(part) for part in p.split('/')):fail('禁止直接访问文件管理内部目录')
    return p

def scope(obj):
    service=obj.get('service')
    if service not in ('local','server','webdav','github','netdisk'):fail('请选择存储空间')
    result={'service':service,'profile_id':obj.get('profile_id','default')}
    if service=='github':
        for key in ('owner','repo','branch'):
            if key in obj:result[key]=obj[key]
    return result

def local_ids(data):
    import unified_sync as u
    return {k:v for k,v in u.local_roots(data).items() if k in ('local-tables','unified-files','custom')}

def configuration(console,ep):
    import storage_manager as sm
    if ep['service']=='local':
        roots=local_ids(console.data)
        if ep['profile_id'] not in roots:fail('本地工作目录未授权')
        root=roots[ep['profile_id']].resolve()
        data=Path(console.data).resolve()
        if ep['profile_id']=='custom' and (data.is_relative_to(root) or root.is_relative_to(data) and not any(root.is_relative_to(data/x) for x in ('unified-files','local-tables'))):fail('自定义目录不得包含系统配置数据')
        return {'root':str(root)}
    return sm.saved(console,ep,ep['service'])

def transfer_scope_label(console,ep,cache=None):
    """Non-secret display name only. Cache each local config catalog for a
    paged response; old tasks use currently available labels, new tasks
    preserve a snapshot so deleting/renaming a connection cannot relabel history.
    """
    if not isinstance(ep,dict):return ''
    cache={} if cache is None else cache
    service=ep.get('service');ident=ep.get('profile_id','default')
    kinds={'netdisk':'网盘','local':'本地','server':'服务器','webdav':'WebDAV','github':'GitHub'}
    if service not in kinds:return ''
    def clean(value):
        return ''.join(ch if ord(ch)>=32 and ord(ch)!=127 else ' ' for ch in str(value or '')).strip()[:180]
    if service not in cache:
        labels={}
        try:
            if service=='local':
                labels={'local-tables':'本地表格','unified-files':'本地同步文件','custom':'自定义授权目录'}
            elif service=='netdisk':
                import netdisk as nd
                labels={i:clean(c.get('label') or nd.PROVIDERS.get(c.get('provider'),'网盘')) for i,c in nd.records(console).items() if isinstance(c,dict)}
            elif service=='server':
                import server_storage as servers
                for i,c in servers.profiles(console.data).items():
                    name=clean(c.get('label'));protocol=clean(c.get('protocol')).upper()
                    labels[i]=name+(' · '+protocol if name and protocol else '') or '服务器'
            else:
                import yaml
                config=yaml.safe_load(console.path().read_bytes()) or {}
                for i,c in [('default',config.get(service,{})),*config.get('profiles',{}).get(service,{}).items()]:
                    if isinstance(c,dict):labels[i]=clean(c.get('label') or ('默认' if i=='default' else i))
        except Exception:pass # historical display metadata must not block the task list
        cache[service]=labels
    name=cache[service].get(ident)
    if not name:return kinds[service]+' · 已移除连接'+(' ('+clean(ident)[:8]+')' if ident!='default' else '')
    if service=='github':
        repo=('/'.join(clean(ep.get(k)) for k in ('owner','repo'))).strip('/')
        branch=clean(ep.get('branch'))
        return name+(' · '+repo if repo else '')+(' @ '+branch if branch else '')
    if service=='webdav' and name=='默认':return 'WebDAV · 默认'
    return name


def seal(console,ep):
    cfg=configuration(console,ep)
    if ep['service']=='netdisk':
        from netdisk_storage import revision
        return fingerprint([ep['profile_id'],revision(cfg)])
    return fingerprint(cfg)
@contextlib.contextmanager
def scope_lock(console,*endpoints,stop=None):
    configs=[configuration(console,ep) for ep in endpoints]
    with storage_locks.acquire(console,*[(ep['service'],cfg) for ep,cfg in zip(endpoints,configs)],stop=stop):
        for ep,cfg in zip(endpoints,configs):
            current=configuration(console,ep)
            if ep['service']=='netdisk':
                from netdisk_storage import revision
                changed=revision(current)!=revision(cfg)
            else:changed=current!=cfg
            if changed:fail('存储配置已变化，请重新操作')
        yield

def adapter(console,ep):
    import storage_manager as sm
    import unified_sync as u
    cfg=configuration(console,ep)
    if ep['service']=='local':return u.Local(console.data,ep['profile_id'])
    return sm.manual_storage(console,ep['service'],cfg)

def guarded_path(storage,p):
    if storage.kind=='local':
        from sync_protection import PREFIX as protected
        loc=storage.locate(p)
        # Do not expose IPSync internal history if custom root includes the data directory.
        data=getattr(storage,'_workspace_data',None)
        if data and (loc.is_relative_to(Path(data).resolve()/protected) or loc.is_relative_to(Path(data).resolve()/'workspace-private')):fail('禁止操作系统保护目录')
    return p

def native(storage):return storage.kind=='local' or storage.kind=='server' and (storage.remote.sftp or getattr(storage.remote,'smb',False))
def rename(storage,p,q,directory):
    import archive_restore as restore
    if storage.kind=='local':restore.LocalRestore(storage).rename_entry(p,q,directory)
    elif storage.kind=='netdisk':storage.rename_entry(p,q,directory)
    elif native(storage):storage.remote.rename_entry(p,q,directory)
    else:fail('此存储不支持安全无覆盖移动')

def dav_trash_move(storage,p,q,directory):
    """Rename within the same parent. Never emulate MOVE with COPY + DELETE."""
    import storage_manager as sm
    if p.rpartition('/')[0]!=q.rpartition('/')[0]:fail('回收路径异常')
    return sm.dav_move(storage,p,q,directory,sm.dav_manual_snapshot(storage,p,directory)['version'])

def dav_manual_rows(storage,p,directory,internal_root=None):
    result=rows(storage,p,directory,internal_root=internal_root)
    for e in result:e.pop('etag',None)
    return result

class DavMoveRejected(core.SyncError):pass

def rows(storage,p,directory,stop=lambda:False,internal_root=None):
    import unified_stream as stream
    import unified_sync as u
    e=stream.entry(storage,p)
    if not e or bool(e['directory'])!=directory:fail('源路径不存在或类型变化')
    result=[];todo=[(p,e)];seen=set()
    for q,entry in todo:
        if stop():fail('操作已暂停')
        if q in seen or len(seen)>=MAX_ITEMS:fail('目录过大或路径重复')
        relative=q[len(internal_root):].lstrip('/') if internal_root and (q==internal_root or q.startswith(internal_root+'/')) else q
        if any(internal_name(part) for part in relative.split('/')):fail('目录包含回收站或内部数据，请先处理')
        seen.add(q);result.append(dict(entry,path=q,name=q.rsplit('/',1)[-1]))
        if entry['directory']:
            for child in sorted(u.children(storage,q),key=lambda x:x['path']):
                import storage_manager as sm
                name=sm.path(child['path']) if internal_root else path(child['path'])
                if name.rpartition('/')[0]!=q:fail('目录返回越界路径')
                todo.append((name,child))
    return sorted(result,key=lambda x:x['path'])

def hash_file(storage,p,stop=lambda:False):
    import unified_stream as stream
    return stream.digest(storage,p,stop)

def copy_replace_snapshot(console,ep,storage,p,stop=lambda:False):
    import unified_stream as stream
    before=stream.entry(storage,p)
    if not before or before['directory']:fail('同名目标不存在或不是普通文件，请刷新后重试')
    digest=hash_file(storage,p,stop)
    after=stream.entry(storage,p)
    if not after or after['directory'] or stream.token(storage,before)!=stream.token(storage,after):fail('目标文件在核对期间变化')
    return {'digest':digest,'token':fingerprint([ep,seal(console,ep),p,stream.token(storage,after),after.get('id'),digest])}

def verify_namespace(storage,p):
    import sync_safety as safety
    import unified_stream as stream
    import unified_sync as u
    safety.portable_key(p)
    parts=p.split('/')
    if storage.kind=='server':
        # A manual single-path operation only needs to validate its destination
        # namespace, not recursively inventory every sibling. Include all names
        # in collision checks, but do not follow or reject unrelated links.
        for i,part in enumerate(parts):
            parent='/'.join(parts[:i]);q='/'.join(parts[:i+1])
            # Existing ancestors are not being created or renamed. Check the
            # exact directory using LSTAT and scan names only at the new
            # destination (or the first missing ancestor).
            if storage.remote.sftp and i<len(parts)-1:
                try:v=storage.remote.conn.lstat(storage.remote.absolute(q))
                except OSError as exc:
                    if exc.errno!=errno.ENOENT:raise
                else:
                    if not stat.S_ISDIR(v.st_mode):fail('目标父路径不是普通目录：'+q)
                    continue
            key=safety.portable_key(q);found=None
            for name,kind in storage.remote.namespace_entries(parent):
                if name==part:
                    if kind not in ('dir','file'):fail('目标路径是链接或特殊文件：'+q)
                    found=kind
                    continue
                if '/' in name:continue
                other_path=(parent+'/' if parent else '')+name
                try:other=safety.portable_key(other_path)
                except core.SyncError:continue
                if other==key:fail('目标存在跨平台同名冲突：'+other_path)
            if found is None:return i==len(parts)-1 # Only immediate missing destination is verified.
            if i<len(parts)-1 and found!='dir':fail('目标父路径不是普通目录：'+q)
        return False
    if storage.kind=='netdisk':
        storage.client.cache.clear();parent=''
        for part in parts:
            q=(parent+'/' if parent else '')+part;key=safety.portable_key(q);found=None
            for e in storage.client.list(parent):
                if e['path']==q:found=e;continue
                try:other=safety.portable_key(e['path'])
                except core.SyncError:continue
                if other==key:fail('目标存在跨平台同名冲突：'+e['path'])
            if found is None:break
            if q!=p and not found['directory']:fail('目标父路径不是目录：'+q)
            parent=q
        return
    for i in range(1,len(parts)+1):
        q='/'.join(parts[:i]);parent=q.rpartition('/')[0]
        if parent and not stream.entry(storage,parent):continue
        key=safety.portable_key(q)
        for e in u.children(storage,parent):
            if e['path']==q:continue
            try:other=safety.portable_key(e['path'])
            except core.SyncError:continue
            if other==key:fail('目标存在跨平台同名冲突：'+e['path'])

def read_progress(storage,p,write,report,stop,stage):
    import unified_stream as stream
    e=stream.entry(storage,p)
    if not e or e['directory']:fail('源文件不存在或类型变化')
    total=e.get('size');done=0
    report(stage,0,total)
    def add(chunk):
        nonlocal done
        write(chunk);done+=len(chunk);report(stage,done,total)
    if storage.kind=='netdisk':storage.stream_read(p,add,expected=e,stop=stop)
    else:stream.stream(storage,p,add,stop)
    report(stage,done,done)

def file_hashes(storage,p,report,stop):
    """One read for all algorithms. On SSH, hash remotely when Python is available."""
    import unified_stream as stream
    import archive_backup as backup
    before=stream.entry(storage,p)
    if not before or before['directory']:fail('请选择普通文件')
    size=before.get('size')
    if storage.kind=='server' and storage.remote.sftp and getattr(storage.remote,'ssh',None):
        import shlex
        remote=storage.remote;remote.verify(p)
        script="""import sys,hashlib,json
h=[hashlib.md5(),hashlib.sha1(),hashlib.sha256()]
n=0
last=0
with open(sys.argv[1],'rb') as f:
    while True:
        b=f.read(1048576)
        if not b:break
        for x in h:x.update(b)
        n+=len(b)
        if n-last>=8388608:
            print(n,flush=True)
            last=n
print(json.dumps([n,*[x.hexdigest() for x in h]]),flush=True)
"""
        pending=bytearray();result=None
        def receive(chunk):
            nonlocal result
            pending.extend(chunk)
            while b'\n' in pending:
                line,_,remain=pending.partition(b'\n');pending[:]=remain
                if line.strip().isdigit():
                    n=int(line);report('服务器原地计算哈希',n,size)
                else:result=json.loads(line)
            if len(pending)>4096:fail('服务器哈希输出异常')
        try:
            report('服务器原地计算哈希',0,size)
            backup.ssh_command(remote,'python3 -c '+shlex.quote(script)+' '+shlex.quote(remote.absolute(p)),receive,stage='服务器哈希',stop=stop)
            if pending or not isinstance(result,list) or len(result)!=4 or result[0]!=size or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{'+str(n)+'}',v) for v,n in zip(result[1:],(32,40,64))):fail('服务器哈希输出异常')
        except Exception:
            if stop():fail('任务已暂停或取消')
            # No Python/exec on some SFTP hosts; use bounded streaming instead.
        else:
            after=stream.entry(storage,p)
            if not after or after['directory'] or stream.token(storage,before)!=stream.token(storage,after):fail('源文件在计算期间发生变化')
            report('哈希计算完成',size,size)
            return dict(zip(('md5','sha1','sha256'),result[1:]))
    hashes={k:hashlib.new(k) for k in ('md5','sha1','sha256')}
    def add(chunk):
        for h in hashes.values():h.update(chunk)
    read_progress(storage,p,add,report,stop,'读取并计算文件哈希')
    return {k:h.hexdigest() for k,h in hashes.items()}

@contextlib.contextmanager
def prepared_archive(body,source,root,report,stop):
    """Expand compressed TAR once. Reading to EOF validates the compressor trailer."""
    import archive_backup as backup
    import gzip,bz2,lzma
    lower=source.lower()
    opener=(gzip.GzipFile if lower.endswith(('.tar.gz','.tgz')) else
            bz2.BZ2File if lower.endswith(('.tar.bz2','.tbz2')) else
            lzma.LZMAFile if lower.endswith(('.tar.xz','.txz')) else None)
    body.seek(0)
    if not opener:
        if not lower.endswith(('.tar','.zip')):fail('不支持此压缩格式')
        yield body,{'path':source,'size':backup.size_of(body),'_tar_uncompressed':lower.endswith('.tar')}
        return
    with tempfile.TemporaryFile(dir=root) as tar:
        checked=backup.CheckedSpool(tar,RESERVE,root);done=0
        report('解码 TAR 压缩流',0,None)
        reader=gzip.GzipFile(fileobj=body,mode='rb') if opener==gzip.GzipFile else opener(body,'rb')
        with reader:
            while True:
                if stop():fail('任务已暂停或取消')
                chunk=reader.read(CHUNK)
                if not chunk:break
                checked.write(chunk);done+=len(chunk);report('解码 TAR 压缩流',done,None)
        yield tar,{'path':source+'.tar','size':backup.size_of(tar),'_tar_uncompressed':True}

def extract_remote(storage,body,record,target,selection,root,report,stop,guard,on_write=lambda:None,on_members=lambda done,total:None):
    """Validate before remote publication; never buffer a whole archive in RAM."""
    import archive_backup as backup
    import archive_restore as restore
    import storage_manager as sm
    import unified_sync as u
    import unified_stream as stream
    import sync_safety
    kind='zip' if record['path'].lower().endswith('.zip') else 'tar'
    netdisk=storage.kind=='netdisk'
    # Netdisk restores publish a staged directory only after all selected
    # member streams have been read and verified (ZIP CRC and sized TAR).
    # Partial extraction must still validate the unselected archive members.
    if not netdisk or selection:backup.verify_archive(body,kind,stop,report,tar_mode='r:')
    with restore.opened_manifest(body,record,stop) as (kind,archive,all_rows):
        if any(row['type'] not in ('file','dir') for row in all_rows.values()):fail('当前存储不支持恢复链接或特殊文件')
        if len(all_rows)>sm.ARCHIVE_ITEMS:fail('解压超过2000项')
        members=restore.select_rows(all_rows,selection)
        dirs={n for n,row in members.items() if row['type']=='dir'}
        files={n for n,row in members.items() if row['type']=='file'}
        sync_safety.validate_names([(files,dirs)])
        for n in members:
            path(target+'/'+n)
            if storage.kind=='github' and members[n]['size']>backup.GITHUB_LIMIT:fail('GitHub 单文件最多100 MiB')
        guard(target)
        if stream.entry(storage,target):fail('目标已存在，禁止覆盖')
        publish_target=target
        if netdisk:
            # Stage under a unique ordinary sibling. On cancellation/error it
            # can be inspected from the provider itself, never overwrite a
            # user's existing path and never delete an uncertain result.
            target=u.join(target.rpartition('/')[0],'IPSync-解压暂存-'+secrets.token_hex(12))
            guard(target)
            if stream.entry(storage,target):fail('解压暂存目录已存在')
        on_write();on_members(0,len(files));verified={};stage_id=None
        try:
            if storage.kind!='github':
                for n in ['',*sorted(dirs,key=lambda x:(x.count('/'),x))]:
                    q=target+'/'+n if n else target
                    report('创建解压目录',0,None);guard(q)
                    sm.operate(storage,{'action':'mkdir','path':q,'confirm':True})
                    if netdisk and not n:stage_id=(storage.entry(q,fresh=False) or {}).get('id')
            else:
                for n in ['',*sorted(dirs)]:
                    prefix=n+'/' if n else ''
                    if not any(q.startswith(prefix) and q!=n for q in members):
                        q=target+'/'+prefix+'.gitkeep'
                        report('创建空目录标记',0,None);guard(q);sm.create(storage,q,b'')
            total=sum(members[n]['size'] for n in files);done=0;completed=0
            for n,row in members.items():
                if n not in files:continue
                q=target+'/'+n;guard(q)
                if stream.entry(storage,q):fail('解压目标已存在：'+q)
                with tempfile.TemporaryFile(dir=root) as temp:
                    checked=backup.CheckedSpool(temp,RESERVE,root);h=hashlib.sha256();size=0
                    reader=archive.extractfile(row['member']) if kind=='tar' else archive.open(row['member'])
                    with reader:
                        while True:
                            if stop():fail('任务已暂停或取消')
                            chunk=reader.read(CHUNK)
                            if not chunk:break
                            size+=len(chunk);checked.write(chunk);h.update(chunk);report('解压归档成员 · '+n,done+size,total)
                    if size!=row['size']:fail('归档成员长度不匹配')
                    if not netdisk and stream.entry(storage,q):fail('解压目标已出现：'+q)
                    def member_progress(stage,nbytes=0,maximum=None,*args):report(stage+' · '+n,nbytes,maximum,*args)
                    outcome=backup.upload(storage,q,temp,h.hexdigest(),'timestamp',member_progress,guard=lambda:guard(q),stop=stop)
                    if netdisk:
                        if outcome!='uploaded':fail('网盘暂存目录出现未知文件，停止发布')
                        row=storage.entry(q,fresh=False)
                        if not row or row['directory'] or row['size']!=size:fail('网盘暂存文件未确认')
                        verified[n]={k:row.get(k) for k in ('id','size','modified')}
                done+=size;completed+=1;on_members(completed,len(files));report('已解压并校验 · '+n,done,total)
            if netdisk:
                # Verification of every uploaded member happened in upload().
                # Recheck structure before publishing the whole completed tree.
                snapshot=rows(storage,target,True,stop)
                actual={e['path'][len(target):].lstrip('/'):e for e in snapshot if e['path']!=target}
                stage_row=next((e for e in snapshot if e['path']==target),None)
                if not stage_id or not stage_row or stage_row['id']!=stage_id or set(actual)!=files|dirs or any(actual[n]['directory']!=(n in dirs) or n in files and any(actual[n].get(k)!=v for k,v in verified[n].items()) for n in actual):fail('暂存目录结构或已校验文件发生变化')
                guard(publish_target)
                if stream.entry(storage,publish_target):fail('解压目标已出现，禁止覆盖')
                report('发布已校验的解压目录',total,total)
                storage.rename_entry(target,publish_target,True,expected={'id':stage_id,'directory':True})
        except Exception as exc:
            fail(core.safe_error(exc)+'；原压缩包保留，'+('已完成部分留在暂存目录：' if netdisk else '目标可能有部分文件：')+target)

def transfer_version(storage,p,directory,item_id=None,*,digest_out=None):
    import unified_stream as stream
    row=stream.entry(storage,p)
    if not row or row['directory']!=directory or item_id is not None and row.get('id')!=item_id:fail('源项目已变化，请刷新')
    if directory:return 'native-workspace:'+fingerprint(rows(storage,p,True))
    h=hash_file(storage,p)
    if digest_out is not None:digest_out.append(h)
    return 'native-workspace:'+fingerprint([row,h])

def netdisk_move_metadata_version(storage,p,item_id):
    import unified_stream as stream
    row=stream.entry(storage,p)
    if storage.kind!='netdisk' or not row or row['directory'] or item_id is not None and row.get('id')!=item_id:fail('源网盘项目已变化，请刷新')
    # The selected provider ID and version bind the read-only plan. Actual
    # bytes are compared with SHA256 after publication and before deletion.
    return 'native-workspace-meta:'+fingerprint(row)


def netdisk_stat(console,obj):
    ep=scope(obj);p=path(obj.get('path',''));directory=obj.get('directory') is True
    with scope_lock(console,ep),adapter(console,ep) as storage:
        guarded_path(storage,p)
        version=netdisk_move_metadata_version(storage,p,obj.get('item_id')) if obj.get('move_check') is True and storage.kind=='netdisk' and not directory else transfer_version(storage,p,directory,obj.get('item_id'))
        return {'version':version,'size':None}

def netdisk_transfer(console,obj):
    """Verified relay for cloud transfers and explicitly confirmed file moves.
    Never remove a source prior to full destination content verification.
    """
    import unified_stream as stream
    import unified_sync as u
    import storage_manager as sm
    import sync_safety
    source_ep=scope(obj);dest_ep=scope(obj.get('destination',{}))
    p=path(obj.get('path',''));q=path(obj.get('target',''));directory=obj.get('directory') is True
    action=obj.get('action')
    if action not in ('copy','move') or obj.get('confirm') is not True:fail('请确认网盘传输')
    if source_ep==dest_ep and (p==q or q.startswith(p+'/')):fail('不能传输到自身或子目录')
    replacement=obj.get('replace')
    if replacement is not None and (action!='move' or directory or not isinstance(replacement,dict) or set(replacement)!={'digest','token'} or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}',v) for v in replacement.values())):fail('仅已核对的普通文件可覆盖移动')
    stop=console.stop.is_set
    transfer_workers=instance(console).transfer_workers()
    with scope_lock(console,source_ep,dest_ep,stop=stop),contextlib.ExitStack() as stack:
        source=stack.enter_context(adapter(console,source_ep))
        dest=source if source_ep==dest_ep else stack.enter_context(adapter(console,dest_ep))
        for storage in (source,dest):
            if storage.kind=='netdisk':storage.client._transfer_workers=transfer_workers
        source._workspace_data=dest._workspace_data=console.data
        source_seal,dest_seal=seal(console,source_ep),seal(console,dest_ep)
        def guard():
            if stop():fail('操作已暂停')
            if seal(console,source_ep)!=source_seal or seal(console,dest_ep)!=dest_seal:fail('传输期间存储连接已变化')
            guarded_path(source,p);guarded_path(dest,q)
            if source.kind=='server' and action=='move':source.remote.protect_namespace(p)
            if dest.kind=='server':dest.remote.protect_namespace(q)
            verify_namespace(dest,q)
        guard()
        # Reject aliases even if two displayed connection IDs differ.
        if source.kind==dest.kind=='local':
            a,b=source.locate(p),dest.locate(q)
            if a==b or b.is_relative_to(a):fail('源目标重叠')
        elif source.kind==dest.kind=='server' and all(source.cfg.get(k)==dest.cfg.get(k) for k in ('host','port','username')):
            a,b=source.remote.physical_path(p),dest.remote.physical_path(q)
            if a==b or b.startswith(a.rstrip('/')+'/'):fail('源目标重叠')
        elif source.kind==dest.kind=='webdav' and sm.dav_account(source)==sm.dav_account(dest):
            a,b=core.source_url(source.cfg['url'],p).rstrip('/'),core.source_url(dest.cfg['url'],q).rstrip('/')
            if a==b or b.startswith(a+'/'):fail('源目标重叠')
        elif source.kind==dest.kind=='github' and sm.same_scope(source,dest) and (p==q or q.startswith(p+'/')):fail('源目标重叠')
        old=stream.entry(dest,q)
        previous=None
        if replacement is not None:
            if copy_replace_snapshot(console,dest_ep,dest,q,stop)!=replacement:fail('同名目标在确认后发生变化，未覆盖')
            previous=replacement['digest']
        elif old:fail('目标已存在，禁止覆盖')
        if source.kind==dest.kind=='netdisk' and old and (stream.entry(source,p) or {}).get('id')==old.get('id'):fail('源目标可能为同一网盘项目')
        if q.rpartition('/')[0] and not (stream.entry(dest,q.rpartition('/')[0]) or {}).get('directory'):fail('目标父目录不存在')
        metadata_version=action=='move' and source.kind=='netdisk' and not directory and str(obj.get('version','')).startswith('native-workspace-meta:')
        def current_version():
            return netdisk_move_metadata_version(source,p,obj.get('item_id')) if metadata_version else transfer_version(source,p,directory,obj.get('item_id'))
        initial_digest=[]
        version=current_version() if metadata_version or directory else transfer_version(source,p,directory,obj.get('item_id'),digest_out=initial_digest)
        if obj.get('version')!=version:fail('源项目已变化，请刷新并重新确认')
        if source is dest and source.kind=='netdisk' and (action=='move' or source.client.supports_native_copy()):
            return native_netdisk_operation(console,source_ep,source,p,q,directory,action,item_id=obj.get('item_id'),replacement=replacement,stop=stop,guard=guard)
        # Same local namespace can rename without copying bytes or creating a recovery folder.
        if action=='move' and previous is None and source is dest and source.kind=='local':
            guard()
            if transfer_version(source,p,directory,obj.get('item_id'))!=version:fail('源项目已变化，未移动')
            rename(source,p,q,directory)
            return {'ok':True}
        if directory and action=='move' and (source.kind=='github' or source.kind=='server' and not native(source)):
            fail('当前源存储不支持安全的跨存储目录移动，请先复制核对')
        if directory and dest.kind=='github':fail('GitHub 不支持完整网盘目录传输，请选择本地、WebDAV、SFTP或网盘')
        if directory and dest.kind=='server' and not native(dest):fail('跨盘目录传输需要 SFTP 或 SMB')
        snapshot=rows(source,p,directory,stop)
        sync_safety.validate_names([(set(e['path'] for e in snapshot if not e['directory']),set(e['path'] for e in snapshot if e['directory']))])
        stage=u.join(q.rpartition('/')[0],PREFIX+'copy-'+secrets.token_hex(16)) if directory else q
        checks={};options={'id':secrets.token_hex(10),'sync_options':{'resume':False},'_guard':guard}
        if directory:
            if stream.entry(dest,stage):fail('暂存目录发生冲突')
            u.ensure_directory(dest,stage)
        try:
            for item in sorted(snapshot,key=lambda x:(x['path'].count('/'),x['path'])):
                rel=item['path'][len(p):].lstrip('/') if directory else ''
                target=u.join(stage,rel)
                if item['directory']:u.ensure_directory(dest,target);continue
                if dest.kind=='netdisk':
                    h=cloud_copy_file(source,item['path'],dest,target,previous=previous if not directory else None,expected_digest=initial_digest[0] if initial_digest and not directory else None,item_id=item.get('id') if source.kind=='netdisk' else None,stop=stop,guard=guard,require_digest=True)
                    if not directory and previous==h and action=='move' and source_ep!=dest_ep:fail('源目标内容相同，跨连接可能指向同一文件；保留源文件，请核对后处理')
                    checks[rel]=h
                    continue
                def verify_read(h):
                    if not directory and previous==h and action=='move' and source_ep!=dest_ep and not source.kind==dest.kind=='local':fail('源目标内容相同，跨连接可能指向同一文件；保留源文件，请核对后处理')
                h=stream.workspace_put(source,item['path'],dest,target,previous=previous if not directory else None,expected_digest=initial_digest[0] if initial_digest and not directory else None,job=options,stop=stop,capture=verify_read)
                checks[rel]=h
            if rows(source,p,directory,stop)!=snapshot:fail('源目录或文件结构发生变化')
            for rel,h in checks.items():
                if not directory:continue # Actual bytes verified by the transfer; deletion rechecks below.
                source_path=u.join(p,rel);target=u.join(stage,rel)
                if hash_file(source,source_path,stop)!=h or hash_file(dest,target,stop)!=h:fail('源或目标内容哈希不一致')
            if directory:
                reference={x['path'][len(p):].lstrip('/') for x in snapshot}
                if {x['path'][len(stage):].lstrip('/') for x in rows(dest,stage,True,stop,internal_root=stage)}!=reference:fail('暂存目录内容不完整')
                if stream.entry(dest,q):fail('目标已出现')
                if dest.kind=='webdav':dav_trash_move(dest,stage,q,True)
                else:rename(dest,stage,q,True)
                if {x['path'][len(q):].lstrip('/') for x in rows(dest,q,True,stop)}!=reference:fail('发布目录内容不完整')
            if action=='move':
                guard()
                # A directory can change between the final check and deletion;
                # preserve the source as an ordinary recoverable sibling.
                if directory:
                    if rows(source,p,True,stop)!=snapshot:fail('源目录变化，未移动')
                    recovery=u.join(p.rpartition('/')[0],'IPSync-移动恢复-'+secrets.token_hex(8)+'-'+p.rsplit('/',1)[-1])
                    if source.kind=='webdav':dav_trash_move(source,p,recovery,True)
                    else:rename(source,p,recovery,True)
                    return {'ok':True,'recovery_path':recovery}
                if current_version()!=version or metadata_version and hash_file(source,p,stop)!=checks['']:fail('源文件已变化，未删除')
                stream.expected(dest,q,checks[''],stop)
                if source.kind=='netdisk':
                    original=snapshot[0]
                    if dest.kind=='netdisk' and (stream.entry(dest,q) or {}).get('id')==original.get('id'):fail('源目标可能为同一网盘项目，未删除')
                    source.remove_entry(p,original['id'],expected=original)
                elif source.kind=='local':
                    stream.remove(source,p,checks[''],stop)
                else:
                    # Preserve the existing version-bound deletion checks.
                    raw,ver=source.read(p)
                    if core.digest(raw)!=checks['']:fail('源文件已变化，未删除')
                    source.apply(p,None,ver,delete=True)
                stream.expected(dest,q,checks[''],stop)
            return {'ok':True}
        except Exception as exc:
            fail('传输未完全确认，源数据保留或请核对恢复副本；目标可能保留于 '+stage+'；'+core.safe_error(exc))

class CloudTransferSource:
    """Seekable lazy spool for a file reached through an authenticated adapter.

    The provider's pre-upload may finish using its own verified content hash
    and range proof. Otherwise materialize the source once, using the same
    pre-upload session for the ordinary upload. No arbitrary user hash input.
    """
    def __init__(self,source,p,entry,spool,stop,guard,report,on_digest):
        self.source=source;self.p=p;self.entry=entry;self.size=entry['size'];self.spool=spool
        self.stop=stop;self.guard=guard;self.report=report;self.on_digest=on_digest
        self.pos=0;self.loaded=False;self.sha256=None;self.actual_hashes={};self.rapid_used=False
        self.rapid_hashes={k:entry[k] for k,n in (('md5',32),('sha1',40)) if source.kind=='netdisk' and isinstance(entry.get(k),str) and re.fullmatch('[0-9a-fA-F]{'+str(n)+'}',entry[k])}
    def check(self):
        import unified_stream as stream
        if self.stop():fail('任务已暂停或取消')
        self.guard()
        now=stream.entry(self.source,self.p)
        if not now or now['directory'] or now.get('size')!=self.size or stream.token(self.source,now)!=stream.token(self.source,self.entry):fail('源文件已变化，请刷新')
        if self.source.kind=='netdisk':
            if not self.source._matches_expected(now,self.entry) or any(str(now.get(k,'')).lower()!=v.lower() for k,v in self.rapid_hashes.items()):fail('网盘源项目已变化，请刷新')
        return now
    def seek(self,offset,whence=0):
        target=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset if whence==2 else -1
        if target<0:raise OSError('无效文件偏移')
        self.pos=target;return target
    def tell(self):return self.pos
    def materialize(self):
        if self.loaded:return
        import archive_backup as backup
        import unified_stream as stream
        self.check()
        sha=hashlib.sha256();md5=hashlib.md5();sha1=hashlib.sha1();done=0
        checked=backup.CheckedSpool(self.spool,RESERVE)
        self.spool.seek(0);self.spool.truncate(0)
        self.report('读取源文件（优先尝试秒传）',0,self.size)
        def add(chunk):
            nonlocal done
            if self.stop():fail('任务已暂停')
            checked.write(chunk);sha.update(chunk);md5.update(chunk);sha1.update(chunk)
            done+=len(chunk);self.report('读取源文件（优先尝试秒传）',done,self.size)
        stream.stream(self.source,self.p,add,self.stop)
        if done!=self.size:fail('源文件大小变化')
        actual={'md5':md5.hexdigest(),'sha1':sha1.hexdigest()}
        if any(actual[k]!=v.lower() for k,v in self.rapid_hashes.items()):fail('源文件与网盘返回的哈希不一致')
        self.check()
        self.sha256=sha.hexdigest();self.actual_hashes=actual;self.loaded=True
        self.on_digest(self.sha256)
    def read(self,n=-1):
        if self.pos>=self.size:return b''
        self.materialize();self.spool.seek(self.pos)
        raw=self.spool.read(n);self.pos+=len(raw);return raw
    def read_proof(self,start,length):
        if not 0<=start<=self.size or length<0 or start+length>self.size:fail('秒传校验范围无效')
        if not length:return b''
        if not self.loaded and self.source.kind=='netdisk' and self.rapid_hashes and length<=64*CHUNK:
            row=self.check();end=start+length-1
            # Authenticated pinned range GET, never a guessed proof or a
            # capability supplied by the user. If Range is ignored, fall back
            # to the normal full source read.
            with self.source.client.open_download_response(row,f'bytes={start}-{end}',stop=self.stop) as (resp,_):
                if resp.status_code==206 and resp.headers.get('Content-Range')==f'bytes {start}-{end}/{self.size}' and resp.headers.get('Content-Encoding','identity').lower()=='identity':
                    data=bytearray()
                    for chunk in resp.iter_content(min(CHUNK,length)):
                        if self.stop():fail('任务已暂停')
                        data.extend(chunk)
                        if len(data)>length:fail('秒传校验范围响应异常')
                    if len(data)!=length:fail('秒传校验范围响应不完整')
                    self.check();return bytes(data)
                if resp.status_code not in (200,206):fail('读取秒传校验范围失败 HTTP '+str(resp.status_code))
        self.materialize();self.spool.seek(start);raw=self.spool.read(length)
        if len(raw)!=length:fail('秒传校验范围响应不完整')
        return raw

def copy_content_proof(row,proof):
    hashes=proof.get('hashes')
    return bool(row and not row.get('directory') and row.get('size')==proof.get('size') and isinstance(hashes,dict) and hashes and
                all(k in ('sha1','md5') and isinstance(v,str) and re.fullmatch('[0-9a-f]{'+str(40 if k=='sha1' else 32)+'}',v) and str(row.get(k,'')).lower()==v for k,v in hashes.items()))

def cloud_copy_file(source,p,dest,q,*,previous=None,expected_digest=None,item_id=None,stop=lambda:False,guard=lambda:None,report=lambda *args:None,on_digest=lambda h:None,on_rapid=lambda:None,require_digest=False,on_proof=None):
    """A new destination on a cloud drive: provider rapid check first, normal
    upload on miss. For deletion or overwritten targets insist on SHA256
    verification of actual bytes, irrespective of the rapid-hit metadata.
    """
    import unified_stream as stream
    row=stream.entry(source,p)
    if not row or row['directory'] or type(row.get('size')) is not int or row['size']<0 or item_id is not None and row.get('id')!=item_id:fail('源文件不存在、大小未知或标识已变化')
    guard();stream.expected(dest,q,previous,stop)
    def save_verified_digest(h):
        if expected_digest is not None and h!=expected_digest:fail('源文件已变化，禁止续传原任务')
        on_digest(h)
    with tempfile.SpooledTemporaryFile(max_size=CHUNK) as spool:
        body=CloudTransferSource(source,p,row,spool,stop,guard,report,save_verified_digest)
        if previous is not None or expected_digest is not None:
            body.materialize()
            if expected_digest is not None and body.sha256!=expected_digest:fail('源文件已变化，禁止续传原任务')
        if previous is not None and body.sha256==previous:
            stream.expected(dest,q,previous,stop);return previous
        body.check();report('尝试网盘秒传',0,body.size)
        def progress(n):
            stage='秒传命中，等待核对' if body.rapid_used else '正在上传网盘'
            report(stage,n,body.size)
        if previous is None:
            published=dest.stream_create(q,body,body.size,stop=stop,progress=progress)
        else:
            dest.stream_replace(q,body,body.size,body.sha256,previous,stop=stop,progress=progress,guard=guard)
            published=dest.entry(q,stop=stop)
        body.check();guard()
        # Copies can trust a matching authenticated provider content hash on
        # both positively identified files. Moving or replacing data always
        # keeps the existing full SHA256 verification before source deletion.
        if body.rapid_used and not body.loaded and not require_digest and previous is None and published and published.get('size')==body.size:
            same=[k for k in ('sha1','md5') if k in body.rapid_hashes and isinstance(published.get(k),str)]
            if same and all(published[k].lower()==body.rapid_hashes[k].lower() for k in same):
                report('网盘秒传成功（源目标哈希一致）',body.size,body.size)
                if on_proof:on_proof({'size':body.size,'hashes':{k:body.rapid_hashes[k].lower() for k in same}})
                on_rapid()
                return None
        body.materialize()
        report('校验目标内容',body.size,body.size)
        # New copies may verify using authenticated destination content hashes
        # matched against the bytes we just read. A move/replacement still
        # verifies full SHA256 before any destructive step.
        matching=False
        if not require_digest and previous is None and published and published.get('size')==body.size:
            hashes={k:published[k].lower() for k,n in (('sha1',40),('md5',32)) if isinstance(published.get(k),str) and re.fullmatch('[0-9a-fA-F]{'+str(n)+'}',published[k])}
            if hashes:
                if any(v!=body.actual_hashes[k] for k,v in hashes.items()):fail('目标网盘返回的文件哈希不一致')
                fresh=dest.entry(q,stop=stop)
                matching=bool(fresh and dest._matches_expected(fresh,published) and all(str(fresh.get(k,'')).lower()==v for k,v in hashes.items()))
        if not matching:stream.expected(dest,q,body.sha256,stop)
        body.check()
        if matching and on_proof:
            shared={k:v for k,v in hashes.items() if body.rapid_hashes.get(k,'').lower()==v}
            if shared:on_proof({'size':body.size,'hashes':shared})
        report('网盘秒传成功' if body.rapid_used else '网盘文件传输完成',body.size,body.size)
        if body.rapid_used:on_rapid()
        return body.sha256


def native_netdisk_operation(console,ep,storage,p,q,directory,action,*,item_id=None,replacement=None,stop=lambda:False,guard=lambda:None,report=lambda *args:None,ident=None):
    """Same connection only. Copy using provider IDs, never the upload API.
    Publish from an isolated directory when copying or changing the basename
    across parents. A failed provider request retains identifiable recovery data.
    """
    import netdisk as nd
    import sync_safety
    if storage.kind!='netdisk' or action not in ('copy','move') or p==q or q.startswith(p+'/'):fail('网盘源目标重叠或操作无效')
    if replacement is not None and (directory or not isinstance(replacement,dict) or set(replacement)!={'digest','token'} or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}',v) for v in replacement.values())):fail('同名覆盖计划无效')
    parent=q.rpartition('/')[0]
    stage=nd.join(parent,'IPSync-传输暂存-'+(ident or secrets.token_hex(16)))
    backup=nd.join(parent,'IPSync-恢复-'+secrets.token_hex(12))
    bound=seal(console,ep)
    def light_check():
        if stop():fail('任务已暂停或取消')
        if seal(console,ep)!=bound:fail('网盘连接已变化')
    def check():
        light_check();guard()
    check();verify_namespace(storage,q)
    source=storage.entry(p,stop=stop)
    if not source or source['directory']!=directory or item_id is not None and source['id']!=item_id:fail('源项目已变化，请刷新')
    if parent and not (storage.entry(parent,stop=stop) or {}).get('directory'):fail('目标父目录不存在')
    old=storage.entry(q,stop=stop)
    if replacement is not None:
        if not old or old['directory'] or old['id']==source['id'] or copy_replace_snapshot(console,ep,storage,q,stop)!=replacement:fail('同名目标已变化，未覆盖')
    elif old:fail('目标已存在，禁止覆盖')
    total=source.get('size') or 0
    stage_row=None;current=p;current_row=source;backup_row=None;backup_attempted=False;stage_attempted=False
    # The provider's native copy result has a different ID. Check directory
    # membership and sizes from listings, not a second media download.
    def inventory(root):
        entries=rows(storage,root,True,stop)
        sync_safety.validate_names([(set(e['path'] for e in entries if not e['directory']),set(e['path'] for e in entries if e['directory']))])
        return {e['path'][len(root):].lstrip('/'):(e['directory'],None if e['directory'] else e['size']) for e in entries}
    try:
        if action=='copy' and replacement is None and p.rsplit('/',1)[-1]==q.rsplit('/',1)[-1]:
            # Ordinary same-space copy is a single provider copy call; no
            # temporary directory, extra move, or file data download.
            before=inventory(p) if directory else None
            check();report('网盘内原生复制',0,total)
            result=storage.copy_entry(p,q,directory,source,stop)
            if directory:
                for attempt in range(6):
                    check()
                    if inventory(q)==before:break
                    if attempt==5:fail('网盘目录复制尚未完整确认，请刷新目标')
                    time.sleep(.4*(attempt+1))
                if inventory(p)!=before:fail('复制期间源目录已变化')
            nd._browse_clear(console,ep['profile_id'])
            report('网盘原生复制完成',total,total)
            return {'ok':True,'native':True}
        if action=='copy' and not directory and replacement is None and storage.client.provider=='tianyi':
            stage_attempted=True
            storage.tianyi_copy_named(p,q,source,stage,stop=stop,guard=check,light_guard=light_check,report=report)
            nd._browse_clear(console,ep['profile_id'])
            report('网盘原生复制完成',total,total)
            return {'ok':True,'native':True}
        if action=='copy' or (p.rpartition('/')[0]!=parent and p.rsplit('/',1)[-1]!=q.rsplit('/',1)[-1]):
            # A random or task-bound visible staging directory avoids copying
            # an original basename over an existing destination, even when
            # "keep both" was selected.
            if storage.entry(stage,stop=stop):fail('存在上次未确认的暂存目录，请核对后再重试：'+stage)
            stage_attempted=True;check();stage_row=storage.mkdir(stage)
            current=nd.join(stage,p.rsplit('/',1)[-1])
            check();report('网盘内原生'+('复制' if action=='copy' else '移动'),0,total)
            if action=='copy':
                before=inventory(p) if directory else None
                current_row=storage.copy_entry(p,current,directory,source,stop)
                if directory:
                    # Directory batch tasks may expose the root before all
                    # children. Do not publish a partially copied tree.
                    for attempt in range(6):
                        check()
                        if inventory(current)==before:break
                        if attempt==5:fail('网盘目录复制尚未完整确认')
                        time.sleep(.4*(attempt+1))
                    if inventory(p)!=before:fail('复制期间源目录已变化')
            else:current_row=storage.rename_entry(p,current,directory,expected=source)
            renamed=nd.join(stage,q.rsplit('/',1)[-1])
            if current!=renamed:
                check();current_row=storage.rename_entry(current,renamed,directory,expected=current_row);current=renamed
        if action=='copy' and not storage._matches_expected(storage.entry(p,stop=stop),source):fail('原生复制期间源项目已变化')
        if action=='copy' and replacement is not None and storage.digest(p,stop)!=storage.digest(current,stop):fail('原生副本内容校验失败，原目标未覆盖')
        check();verify_namespace(storage,q)
        if replacement is not None:
            if copy_replace_snapshot(console,ep,storage,q,stop)!=replacement:fail('目标确认后发生变化，未覆盖')
            backup_attempted=True;backup_row=storage.rename_entry(q,backup,False,expected=old)
        elif storage.entry(q,stop=stop):fail('目标已出现，禁止覆盖')
        check();report('核对并发布网盘项目',0,total)
        published=storage.rename_entry(current,q,directory,expected=current_row)
        if published['id']!=current_row['id']:fail('原生传输目标标识不一致')
        if action=='move' and storage.entry(p,stop=stop):fail('源路径仍存在，请核对移动结果')
        if backup_row:
            check()
            saved=storage.entry(backup,stop=stop)
            if not storage._matches_expected(saved,backup_row) or storage.digest(backup,stop)!=replacement['digest']:fail('原目标恢复副本已变化，未清理')
            storage.remove_entry(backup,backup_row['id'],expected=saved)
        if stage_row:
            report('清理网盘暂存目录',total,total)
            storage.cleanup_transfer_stage(stage,stage_row,current_row,stop=stop,guard=check)
        nd._browse_clear(console,ep['profile_id'])
        report('网盘原生'+('复制' if action=='copy' else '移动')+'完成',total,total)
        return {'ok':True,'native':True}
    except Exception as exc:
        # Never retry a write on an ambiguous provider response. If the old
        # target was moved out but publication did not occur, restore only
        # the exact previous ID into a still-empty target.
        if backup_attempted:
            with contextlib.suppress(Exception):
                saved=storage.entry(backup)
                if saved and saved['id']==old['id'] and not storage.entry(q):storage.rename_entry(backup,q,False,expected=saved)
        nd._browse_clear(console,ep['profile_id'])
        fail(core.safe_error(exc)+('；请核对暂存目录 /'+stage if stage_attempted else '')+('；原目标恢复位置 /'+backup if backup_attempted else '')+'；请刷新源与目标后再操作')


def transfer_elapsed(job,now=None):
    """Active transfer seconds: receiving + executing, excluding queue/pause.
    Legacy finished tasks use their original start/end timestamps when present.
    """
    def seconds(value):
        return float(value) if type(value) in (int,float) and 0<=value<float('inf') else None
    now=time.time() if now is None else now
    saved=seconds(job.get('elapsed_seconds'))
    started=seconds(job.get('started'));ended=seconds(job.get('ended'))
    state=job.get('state')
    if state=='receiving':
        created=seconds(job.get('created'))
        if created is not None:return max(saved or 0,now-created,0)
    if state in ('running','pausing','cancelling') and started is not None:
        return max(saved or 0,(seconds(job.get('elapsed_base')) or 0)+max(0,now-started))
    if 'elapsed_seconds' in job:return saved
    if started is not None and ended is not None:return max(0,ended-started)
    return None


class Workspace:
    def __init__(self,console):
        self.console=console;self.root=Path(console.data)/'workspace-private'
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.root.is_symlink():fail('工作区数据目录无效')
        self.lock=threading.RLock();self.wake=threading.Event();self.active=None;self.signals={};self.rmrf_plans={}
        self.read_lock=threading.Lock();self.reads={};self.cancelled_reads={};self.history_next=0.
        with self.db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, state TEXT NOT NULL, payload TEXT NOT NULL); CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, time REAL, state TEXT, detail TEXT); CREATE TABLE IF NOT EXISTS recycle(id TEXT PRIMARY KEY,payload TEXT NOT NULL); CREATE TABLE IF NOT EXISTS task_recovery(id TEXT PRIMARY KEY,payload TEXT NOT NULL); CREATE TABLE IF NOT EXISTS workspace_settings(key TEXT PRIMARY KEY,value INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS search_index(scope TEXT,root TEXT,path TEXT,payload TEXT,PRIMARY KEY(scope,root,path));')
            db.execute('CREATE INDEX IF NOT EXISTS workspace_events_id_time_idx ON events(id,time)')
            db.execute('CREATE INDEX IF NOT EXISTS workspace_tasks_created_idx ON tasks('+TASK_CREATED_SQL+')')
            db.execute('CREATE INDEX IF NOT EXISTS workspace_tasks_state_idx ON tasks(state)')
            db.execute('CREATE INDEX IF NOT EXISTS workspace_tasks_kind_idx ON tasks('+TASK_KIND_SQL+')')
            for ident,raw in db.execute("SELECT id,payload FROM tasks WHERE state IN ('running','pausing','cancelling')").fetchall():
                job=json.loads(raw)
                if job.get('inline'):job.update(state='interrupted',ended=time.time(),message='上次原窗口传输中断，请核对源和目标后手动处理')
                else:job.update(state='interrupted',message='上次传输中断，请核对目标后重试')
                self.save(job,db)
        self.prune_history(force=True)
        self.worker=threading.Thread(target=self.loop,daemon=True,name='workspace-transfer');self.worker.start()
    @contextlib.contextmanager
    def db(self):
        db=sqlite3.connect(self.root/'workspace.sqlite3',timeout=30)
        db.create_function('workspace_fold',1,lambda value:str(value or '').casefold(),deterministic=True)
        try:
            with db:yield db
        finally:db.close()
    def transfer_workers(self,db=None):
        if db is None:
            with self.db() as connection:return self.transfer_workers(connection)
        row=db.execute("SELECT value FROM workspace_settings WHERE key='transfer_workers'").fetchone()
        return row[0] if row and row[0] in TRANSFER_WORKER_CHOICES else DEFAULT_TRANSFER_WORKERS
    def set_transfer_workers(self,obj):
        workers=obj.get('workers')
        if type(workers) is not int or workers not in TRANSFER_WORKER_CHOICES:fail('传输并发数无效')
        with self.lock,self.db() as db:
            db.execute("INSERT INTO workspace_settings(key,value) VALUES('transfer_workers',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(workers,))
        return {'workers':workers}
    def get(self,ident,db):
        row=db.execute('SELECT payload FROM tasks WHERE id=?',(ident,)).fetchone()
        if not row:fail('传输任务不存在')
        return json.loads(row[0])
    def save(self,job,db):
        db.execute('INSERT INTO tasks VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,payload=excluded.payload',(job['id'],job['state'],canonical(job)))
    def event(self,job,db):
        db.execute('INSERT INTO events(id,time,state,detail) VALUES(?,?,?,?)',(job['id'],time.time(),job['state'],job.get('message','')[:500]))
        db.execute('DELETE FROM events WHERE seq < (SELECT coalesce(max(seq),0)-20000 FROM events)')
    @staticmethod
    def pending_remote_cleanup(job):
        return (job['state']=='cancelled' and job.get('digest') and not job.get('remote_cleanup')
                and job.get('scope',{}).get('service')=='server' and job['kind'] in ('upload','copy') and not job.get('directory'))
    def archive_recovery(self,job,db):
        # Keep the smallest independent recovery reference after removing the
        # history record; cleaning the history never deletes a user file or
        # loses a cancelled SFTP partial's exact identity.
        stage=job.get('stage') if job['state']!='success' else None
        partial=self.pending_remote_cleanup(job)
        if not stage and not partial:return
        recovery={'id':job['id'],'scope':job['scope']}
        if stage:recovery['stage']=stage
        if partial:recovery.update({k:job.get(k) for k in ('kind','path','seal','digest')},state='cancelled',directory=False)
        db.execute('INSERT OR REPLACE INTO task_recovery(id,payload) VALUES(?,?)',(job['id'],canonical(recovery)))
    def prune_history(self,*,clear=False,force=False,now=None):
        """Atomic deletion of finished history and its detailed events only."""
        tick=time.monotonic()
        with self.lock:
            if not clear and not force and tick<self.history_next:return {'cleared':0}
            now=time.time() if now is None else now
            where=HISTORY_SQL if clear else HISTORY_SQL+' AND '+HISTORY_END_SQL+'<=?'
            args=() if clear else (now-HISTORY_SECONDS,)
            with self.db() as db:
                # Acquire the write lock before selecting IDs so another
                # process cannot change a selected record mid-transaction.
                db.execute('BEGIN IMMEDIATE')
                rows=db.execute('SELECT id,payload FROM tasks WHERE '+where,args).fetchall()
                for ident,payload in rows:self.archive_recovery(json.loads(payload),db)
                db.executemany('DELETE FROM events WHERE id=?',((ident,) for ident,_ in rows))
                db.executemany('DELETE FROM tasks WHERE id=?',((ident,) for ident,_ in rows))
                if not clear:db.execute('DELETE FROM events WHERE time<=?',(now-HISTORY_SECONDS,))
                remaining=db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]
            if not clear:self.history_next=tick+60
            return {'cleared':len(rows),'remaining':remaining}
    def clear_history(self,obj):
        if obj.get('confirm') is not True:fail('请确认清空已结束的传输记录')
        return self.prune_history(clear=True)
    def spool(self,ident):
        if not isinstance(ident,str) or len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident):fail('任务标识无效')
        return self.root/(ident+'.upload')
    def public(self,job,label_cache=None):
        out={k:v for k,v in job.items() if k not in ('seal','source_seal','digest','directory_snapshot','checks','stage','directory_paths','replace','elapsed_base')}
        elapsed=transfer_elapsed(job);out['elapsed_seconds']=round(elapsed,2) if elapsed is not None else None
        label_cache={} if label_cache is None else label_cache
        out['target_label']=job.get('target_label') or transfer_scope_label(self.console,job.get('scope'),label_cache)
        if job.get('source') or job.get('source_path'):
            out['source_label']=job.get('source_label') or transfer_scope_label(self.console,job.get('source') or job.get('scope'),label_cache)
        elif job.get('kind')=='upload':out['source_label']='本机上传'
        return out
    def record_inline_transfer(self,obj,run):
        # Manual moves and a few direct copies are intentionally synchronous.
        # Record their real result without placing a destructive operation in
        # the retryable queue or changing its original locking/verification.
        source=scope(obj);dest=source if obj['action']=='workspace_netdisk_move' else scope(obj['destination'])
        p=path(obj.get('path',''));q=path(obj.get('target',''))
        kind='copy' if obj['action']=='copy' else 'move'
        # Resolve both saved configurations before writing any history entry.
        configuration(self.console,source)
        if dest!=source:configuration(self.console,dest)
        labels={};now=time.time();started=time.monotonic()
        job=dict(id=secrets.token_hex(16),kind=kind,inline=True,source=source,scope=dest,
            source_path=p,path=q,source_label=transfer_scope_label(self.console,source,labels),
            target_label=transfer_scope_label(self.console,dest,labels),directory=obj.get('directory') is True,
            created=now,started=now,elapsed_seconds=0,state='running',done=0,total=None,speed=0,
            message='正在'+('移动' if kind=='move' else '复制'))
        with self.lock,self.db() as db:self.save(job,db);self.event(job,db)
        def finish(state,message):
            job.update(state=state,message=message,ended=time.time(),elapsed_seconds=max(0,time.monotonic()-started))
            try:
                with self.lock,self.db() as db:self.save(job,db);self.event(job,db)
            except Exception as exc:
                # A history write failure must not turn a completed move into a
                # reported move failure, or encourage replaying it.
                core.LOG.warning('传输记录保存失败：%s',core.safe_error(exc))
        try:result=run()
        except Exception as exc:
            finish('error',core.safe_error(exc));raise
        message=('移动' if kind=='move' else '复制')+'完成'
        if isinstance(result,dict) and result.get('recovery_path'):message+='；源端恢复备份：/'+result['recovery_path']
        finish('success',message)
        return result

    def new(self,obj,action):
        ep=scope(obj);p=path(obj.get('path',''))
        j=dict(id=secrets.token_hex(16),kind=action,scope=ep,path=p,seal=seal(self.console,ep),created=time.time(),state='queued',done=0,total=0,speed=0,message='等待执行')
        if obj.get('confirm') is not True:fail('请确认操作')
        label_cache={};j['target_label']=transfer_scope_label(self.console,ep,label_cache)
        import sync_safety
        sync_safety.portable_key(p)
        if action=='upload':
            total=obj.get('size')
            if type(total) is not int or not 0<=total<=2**40:fail('上传大小无效')
            if ep['service']=='github' and total>100*CHUNK:fail('GitHub 单文件最多100 MiB')
            j.update(state='receiving',total=total,received=0,message='等待浏览器上传',source_label='本机上传')
        elif action=='copy':
            src=scope(obj.get('source',{}));sp=path(obj['source'].get('path',''))
            j.update(source=src,source_path=sp,source_seal=seal(self.console,src),directory=obj.get('directory') is True,source_label=transfer_scope_label(self.console,src,label_cache))
            if src['service']=='netdisk' and obj['source'].get('item_id') is not None:
                item_id=obj['source']['item_id']
                if not isinstance(item_id,str) or not item_id or len(item_id)>512:fail('网盘源项目标识无效')
                j['source_id']=item_id
            if src==ep and (sp==p or p.startswith(sp+'/')):fail('不能复制到自身或子目录')
            if j['directory'] and ep['service'] not in ('local','server','netdisk'):fail('后台目录复制目标暂支持本地、SFTP及网盘')
            replacement=obj.get('replace')
            if replacement is not None:
                if j['directory'] or not isinstance(replacement,dict) or set(replacement)!= {'digest','token'} or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}',v) for v in replacement.values()):fail('覆盖计划无效，仅允许显式覆盖普通文件')
                j['replace']=dict(replacement)
        elif action=='hash':
            pass
        elif action in ('compress','extract'):
            j['archive_step']=0
            j['source_path']=path(obj.get('source_path',''));j['source_label']=j['target_label']
            if p==j['source_path'] or p.startswith(j['source_path']+'/'):fail('目标与源路径重叠')
            j['directory']=obj.get('directory') is True
            j['selection']=obj.get('selection',[])
            if not isinstance(j['selection'],list) or len(j['selection'])>1000 or any(not isinstance(x,str) for x in j['selection']):fail('恢复选择无效')
        else:fail('任务类型无效')
        with self.lock,self.db() as db:
            if db.execute("SELECT count(*) FROM tasks WHERE state IN ('queued','running','receiving','paused','interrupted','error') AND COALESCE(json_extract(payload,'$.inline'),0)=0").fetchone()[0]>=500:fail('未完成任务过多')
            if action=='upload':
                with self.spool(j['id']).open('xb'):pass
            self.save(j,db);self.event(j,db)
        self.wake.set();return self.public(j)
    def append(self,obj):
        ident=obj.get('id');offset=obj.get('offset')
        raw=obj.get('content')
        if not isinstance(raw,str) or len(raw)>2*CHUNK:fail('上传分片过大')
        try:data=base64.b64decode(raw,validate=True)
        except Exception:fail('上传分片编码无效')
        if not data or len(data)>CHUNK or type(offset) is not int:fail('上传分片无效')
        with self.lock,self.db() as db:
            j=self.get(ident,db)
            if j['state']!='receiving' or j['kind']!='upload' or offset<0 or offset>j['received'] or offset+len(data)>j['total']:fail('上传分片位置或状态无效')
            p=self.receiving_spool(j)
            if offset<j['received']:
                if offset+len(data)>j['received']:fail('分片跨越已确认边界')
                with p.open('rb') as f:
                    f.seek(offset)
                    if f.read(len(data))!=data:fail('重发分片内容不匹配')
                return self.public(j)
            if shutil.disk_usage(self.root).free<RESERVE+len(data):fail('主控暂存空间不足')
            with p.open('ab') as out:out.write(data);out.flush();os.fsync(out.fileno())
            j.update(received=offset+len(data),message='接收本地文件',updated=time.time());self.save(j,db)
            return self.public(j)
    def receiving_spool(self,j):
        p=self.spool(j['id'])
        if p.is_symlink() or not p.is_file():fail('上传暂存文件异常')
        size=p.stat().st_size
        if not j['received']<=size<=j['total']:fail('上传暂存长度异常，禁止继续')
        if size>j['received']:
            # A crash between fsync and the SQLite commit may leave unacknowledged bytes.
            with p.open('r+b') as f:
                f.truncate(j['received']);f.flush();os.fsync(f.fileno())
        return p
    def resume_upload(self,obj):
        offset=obj.get('offset',0)
        if type(offset) is not int or offset<0 or offset%CHUNK:fail('校验分片位置无效')
        with self.lock,self.db() as db:
            j=self.get(obj.get('id'),db)
            if j['kind']!='upload' or j['state']!='receiving' or obj.get('size')!=j['total']:fail('请选择原上传文件')
            if offset>j['received']:fail('校验位置超出已接收长度')
            p=self.receiving_spool(j)
            hashes=[];end=min(j['received'],offset+64*CHUNK)
            with p.open('rb') as f:
                f.seek(offset);pos=offset
                while pos<end:
                    chunk=f.read(min(CHUNK,end-pos))
                    if not chunk:fail('暂存文件读取失败')
                    hashes.append({'offset':pos,'length':len(chunk),'sha256':hashlib.sha256(chunk).hexdigest()});pos+=len(chunk)
            return {'received':j['received'],'next':end,'hashes':hashes}
    def cleanup(self,obj):
        # Never expire resumable uploads or delete arbitrary remote paths.
        if obj.get('confirm') is not True:fail('请确认清理已取消、已完成及孤立暂存文件')
        removed=0;released=0
        with self.lock,self.db() as db:
            for p in self.root.glob('*.upload'):
                ident=p.stem
                if len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident) or p.is_symlink() or not p.is_file():continue
                row=db.execute('SELECT state FROM tasks WHERE id=?',(ident,)).fetchone()
                info=p.stat()
                if (row and row[0] in ('success','cancelled')) or (not row and time.time()-info.st_mtime>86400):
                    p.unlink();removed+=1;released+=info.st_size
        # Only the exact partial name of a cancelled task is eligible.
        remote_removed=0;remote_bytes=0;errors=[]
        with self.db() as db:
            candidates=[json.loads(row[0]) for row in db.execute("SELECT payload FROM tasks WHERE state='cancelled' UNION ALL SELECT payload FROM task_recovery WHERE json_extract(payload,'$.state')='cancelled'")]
        candidates=[j for j in candidates if self.pending_remote_cleanup(j)][:100]
        for j in candidates:
            try:
                digest=j['digest'];ident=j['id']
                if not re.fullmatch(r'[0-9a-f]{64}',digest) or not re.fullmatch(r'[0-9a-f]{32}',ident):fail('暂存标识无效')
                p=path(j['path']);parent=p.rpartition('/')[0]
                token=hashlib.sha256(json.dumps([ident,p,digest]).encode()).hexdigest()[:40]
                name=('.ipsync-archive-' if j['kind']=='upload' else '.ipsync-sync-')+token+'.part'
                q=(parent+'/' if parent else '')+name
                with scope_lock(self.console,j['scope']),self.open(j['scope'],j['seal']) as storage:
                    if storage.remote.sftp and storage.remote.occupied(q):
                        storage.remote.verify(q)
                        info=storage.remote.conn.lstat(storage.remote.absolute(q))
                        if not stat.S_ISREG(info.st_mode):fail('暂存文件类型异常')
                        storage.remote.remove_entry(q)
                        remote_removed+=1;remote_bytes+=info.st_size
                with self.lock,self.db() as db:
                    row=db.execute('SELECT payload FROM tasks WHERE id=?',(ident,)).fetchone()
                    if row:
                        live=json.loads(row[0]);live['remote_cleanup']=True;self.save(live,db)
                    archived=db.execute('SELECT payload FROM task_recovery WHERE id=?',(ident,)).fetchone()
                    if archived:
                        recovery=json.loads(archived[0])
                        if recovery.get('stage'):
                            recovery={k:recovery[k] for k in ('id','scope','stage')}
                            db.execute('UPDATE task_recovery SET payload=? WHERE id=?',(canonical(recovery),ident))
                        else:db.execute('DELETE FROM task_recovery WHERE id=?',(ident,))
            except Exception as exc:
                errors.append(j['path']+'：'+core.safe_error(exc))
        return {'removed':removed,'bytes':released,'remote_removed':remote_removed,'remote_bytes':remote_bytes,'errors':errors}
    def command(self,obj):
        import archive_backup as backup
        action=obj['action'];ident=obj.get('id')
        with self.lock,self.db() as db:
            j=self.get(ident,db)
            if j.get('inline'):fail('该记录由原窗口执行，不支持队列暂停、取消或重试')
            if action=='workspace_upload_finish':
                if j['kind']!='upload' or j['state']!='receiving' or j['received']!=j['total']:fail('文件尚未完整接收')
                p=self.receiving_spool(j)
                if p.stat().st_size!=j['total']:fail('暂存大小异常')
                with p.open('rb') as f:j['digest']=backup.digest_stream(f)
                j['elapsed_seconds']=transfer_elapsed(j)
                j.update(state='queued',message='文件已接收，等待校验上传')
            elif action=='workspace_pause':
                if j['state'] not in ('queued','running'):fail('当前任务无法暂停')
                j.update(state='pausing' if j['state']=='running' else 'paused',message='请求暂停')
            elif action=='workspace_cancel':
                if j['state'] not in ('queued','running','receiving','paused','interrupted','error'):fail('当前任务无法取消')
                if j['state']!='running':j['elapsed_seconds']=transfer_elapsed(j)
                j.update(state='cancelling' if j['state']=='running' else 'cancelled',message='请求取消')
                if j['state']=='cancelled':
                    j['ended']=time.time()
                    if j['kind']=='upload':self.spool(ident).unlink(missing_ok=True)
            elif action=='workspace_retry':
                if j['state'] not in ('error','paused','interrupted'):fail('当前任务无法重试')
                # No blind replay of uncertain publications: user must inspect existing target.
                if obj.get('confirm') is not True:fail('请确认重试')
                j['elapsed_seconds']=transfer_elapsed(j);j.pop('rapid',None)
                j.update(state='queued',message='重新执行',done=0,speed=0);j.pop('hashes',None)
                if j['kind']!='upload':j['total']=0
                if j['kind'] in ('compress','extract'):j['archive_step']=0;j.pop('archive_members',None)
            else:fail('未知队列操作')
            self.save(j,db);self.event(j,db)
            if j['state'] in ('pausing','cancelling') and ident in self.signals:self.signals[ident].set()
        self.wake.set();return self.public(j)
    def open(self,ep,expected=None):
        if expected is not None and seal(self.console,ep)!=expected:fail('存储配置已变化，请重新提交')
        storage=adapter(self.console,ep)
        storage._workspace_data=self.console.data
        return storage
    def loop(self):
        # Four workers; only one task per endpoint at a time. Physical host
        # aliases are additionally serialized by StorageLocks.
        running={}
        with concurrent.futures.ThreadPoolExecutor(max_workers=4,thread_name_prefix='workspace-transfer') as pool:
            while not self.console.stop.is_set():
                try:
                    self.prune_history()
                    for future in list(running):
                        if future.done():
                            ident,_=running.pop(future)
                            try:future.result()
                            except Exception as exc:
                                with self.lock,self.db() as db:
                                    job=self.get(ident,db);job.update(state='interrupted',message=core.safe_error(exc));self.save(job,db);self.event(job,db)
                    occupied=set().union(*(v[1] for v in running.values())) if running else set()
                    if len(running)<4:
                        with self.lock,self.db() as db:
                            for (raw,) in db.execute("SELECT payload FROM tasks WHERE state='queued' ORDER BY rowid").fetchall():
                                if len(running)>=4:break
                                job=json.loads(raw);endpoints={fingerprint(job['scope'])}
                                if job.get('source'):endpoints.add(fingerprint(job['source']))
                                # Aliased accounts of one netdisk provider share the
                                # physical lock; don't occupy a worker waiting for it.
                                for ep in [job['scope']]+([job['source']] if job.get('source') else []):
                                    if ep.get('service')=='netdisk':
                                        try:endpoints.add('provider:'+configuration(self.console,ep)['provider'])
                                        except core.SyncError:pass # The worker reports invalid/removed saved connection.
                                if occupied & endpoints:continue
                                base=transfer_elapsed(job) or 0
                                job.update(state='running',started=time.time(),elapsed_base=base,elapsed_seconds=base,message='正在检查源和目标');job.pop('ended',None);job.pop('rapid',None);self.save(job,db);self.event(job,db)
                                # Workers wait for the database transaction to commit.
                                running[pool.submit(self.run,job)]=(job['id'],endpoints);occupied.update(endpoints)
                    self.wake.wait(.25);self.wake.clear()
                except Exception as exc:
                    core.LOG.warning('文件队列异常：%s',core.safe_error(exc));self.console.stop.wait(1)
    def run(self,job):
        import unified_stream as stream
        import archive_backup as backup
        import archive_restore as restore
        import unified_sync as u
        ident=job['id'];last=0.;execution_start=time.monotonic();start=execution_start;phase=None;previous=None;baseline=0
        elapsed_base=job.get('elapsed_base') or 0;rapid_hits=0;rapid_expected=0
        def mark_rapid():
            nonlocal rapid_hits
            rapid_hits+=1
        archive_step=1 if job['kind'] in ('compress','extract') else None;archive_members=None
        signal=threading.Event()
        with self.lock,self.db() as db:
            self.signals[ident]=signal
            live=self.get(ident,db)
            if live.get('started') is None:
                live['started']=time.time();live['elapsed_base']=elapsed_base;self.save(live,db)
            if live['state'] in ('pausing','cancelling'):signal.set()
        def stop():return self.console.stop.is_set() or signal.is_set()
        def report(stage,done=0,total=None,*args):
            nonlocal last,start,phase,previous,baseline
            if stop():fail('任务已暂停或取消')
            now=time.monotonic()
            # Item counters are text, not a new speed-measurement phase.
            key=stage.split(' · ')[0]
            changed=key!=phase
            if changed or previous and (done or 0)<previous[0]:phase=key;start=now;baseline=done or 0
            # Persist at most ~3 updates/second, plus stage transitions and completion.
            if not changed and now-last<.4 and not (total is not None and done==total and previous!=(done,total)):return
            last=now;previous=(done or 0,total)
            with self.lock,self.db() as db:
                live=self.get(ident,db)
                if live['state'] in ('pausing','cancelling'):fail('任务已暂停或取消')
                live.update(message=stage,done=done or 0,speed=round(max(0,(done or 0)-baseline)/max(.1,now-start)),elapsed_seconds=elapsed_base+max(0,now-execution_start))
                if archive_step is not None:live['archive_step']=archive_step
                if archive_members is not None:live['archive_members']=archive_members
                if live['kind']!='upload' or total is not None:live['total']=total
                self.save(live,db)
        def advance_archive(step,stage):
            nonlocal archive_step
            archive_step=step
            report(stage,0,None)
        def update_members(done,total):
            nonlocal archive_members
            archive_members={'done':done,'total':total}
        def write_checked(storage,p):
            if stop():fail('操作已暂停')
            if seal(self.console,job['scope'])!=job['seal'] or job.get('source') and seal(self.console,job['source'])!=job['source_seal']:fail('传输期间连接配置已变化，禁止继续发布')
            guarded_path(storage,p)
            if storage.kind=='server':storage.remote.protect_namespace(p)
            verify_namespace(storage,p)
            if stop():fail('任务已暂停或取消')
        try:
            endpoints=[job['scope']]+([job['source']] if job.get('source') else [])
            workers=self.transfer_workers()
            report('等待存储连接',0,None)
            with scope_lock(self.console,*endpoints,stop=stop),contextlib.ExitStack() as stack:
                dest=stack.enter_context(self.open(job['scope'],job['seal']))
                if dest.kind=='netdisk':dest.client._transfer_workers=workers
                p=job['path']
                report('检查存储和文件路径',0,None)
                if job['kind']=='hash':
                    guarded_path(dest,p)
                else:write_checked(dest,p)
                previous=None
                replacement=job.get('replace') if job['kind']=='copy' and not job.get('directory') else None
                if replacement is not None:
                    report('核对已确认的覆盖目标',0,None)
                    actual=copy_replace_snapshot(self.console,job['scope'],dest,p,stop)
                    if actual!=replacement:fail('同名目标在确认后发生变化，未覆盖')
                    previous=actual['digest']
                elif job['kind']!='hash' and stream.entry(dest,p):fail('目标已存在，禁止自动覆盖或删除；可在传输中心核对结果')
                parent=p.rpartition('/')[0]
                if job['kind']!='hash' and parent and not (stream.entry(dest,parent) or {}).get('directory'):fail('目标父目录不存在')
                if job['kind']=='hash':
                    result=file_hashes(dest,p,report,stop)
                elif job['kind']=='upload':
                    spool=self.spool(ident)
                    if spool.is_symlink() or spool.stat().st_size!=job['total']:fail('上传暂存文件异常')
                    with spool.open('rb') as body:
                        if backup.digest_stream(body,stop,report)!=job['digest']:fail('上传暂存哈希不一致')
                        write_checked(dest,p);backup.upload(dest,p,body,job['digest'],'timestamp',report,resume_key=ident,guard=lambda:write_checked(dest,p),stop=stop)
                        if dest.kind=='netdisk':
                            rapid_expected=1
                            if getattr(body,'rapid_used',False):mark_rapid()
                elif job['kind']=='copy':
                    src=dest if job['source']==job['scope'] else stack.enter_context(self.open(job['source'],job['source_seal']))
                    if src.kind=='netdisk':src.client._transfer_workers=workers
                    sp=guarded_path(src,job['source_path'])
                    if src.kind==dest.kind=='local' and (dest.locate(p)==src.locate(sp) or dest.locate(p).is_relative_to(src.locate(sp))):fail('源目标重叠')
                    if src.kind==dest.kind=='server' and all(src.cfg.get(k)==dest.cfg.get(k) for k in ('host','port','username')):
                        a,b=src.remote.physical_path(sp),dest.remote.physical_path(p)
                        if a==b or b.startswith(a.rstrip('/')+'/'):fail('源目标重叠')
                    options={'id':ident,'sync_options':{'resume':not job['directory']},'_guard':lambda:write_checked(dest,p),'_report':lambda stage,path,done,total:report(stage,done,total)}
                    if src is dest and dest.kind=='netdisk' and dest.client.supports_native_copy():
                        if job.get('digest') and hash_file(src,sp,stop)!=job['digest']:fail('源文件已变化，禁止续传原任务')
                        if job.get('directory_snapshot') and fingerprint(rows(src,sp,True,stop))!=job['directory_snapshot']:fail('源目录已变化，禁止续传原任务')
                        native_netdisk_operation(self.console,job['scope'],dest,sp,p,job['directory'],'copy',item_id=job.get('source_id'),replacement=replacement,stop=stop,guard=lambda:write_checked(dest,p),report=report,ident=ident)
                    elif not job['directory'] and dest.kind=='netdisk':
                        rapid_expected=1
                        def save_digest(h):
                            with self.lock,self.db() as db:
                                live=self.get(ident,db);live['digest']=h;self.save(live,db)
                        cloud_copy_file(src,sp,dest,p,previous=previous,expected_digest=job.get('digest'),item_id=job.get('source_id'),stop=stop,guard=lambda:write_checked(dest,p),report=report,on_digest=save_digest,on_rapid=mark_rapid)
                    elif not job['directory']:
                        selected=stream.entry(src,sp)
                        if not selected or selected['directory'] or job.get('source_id') is not None and selected.get('id')!=job['source_id']:fail('源文件不存在或标识变化')
                        def saved(h):
                            now=stream.entry(src,sp)
                            if not now or now['directory'] or stream.token(src,now)!=stream.token(src,selected) or src.kind=='netdisk' and not src._matches_expected(now,selected):fail('源文件已变化')
                            with self.lock,self.db() as db:
                                live=self.get(ident,db);live['digest']=h;self.save(live,db)
                        stream.workspace_put(src,sp,dest,p,previous=previous,expected_digest=job.get('digest'),job=options,stop=stop,capture=saved)
                    else:
                        if not native(dest) and dest.kind!='netdisk':fail('目录后台复制目标暂支持本地、SFTP、SMB及网盘')
                        snapshot=rows(src,sp,True,stop)
                        if job.get('directory_snapshot') and job['directory_snapshot']!=fingerprint(snapshot):fail('源目录已变化，禁止续传原任务')
                        import sync_safety
                        sync_safety.validate_names([(set(x['path'] for x in snapshot if not x['directory']),set(x['path'] for x in snapshot if x['directory']))])
                        total=sum(x.get('size') or 0 for x in snapshot if not x['directory'])
                        if dest.kind=='netdisk':rapid_expected=sum(not x['directory'] for x in snapshot)
                        stage=job.get('stage') or u.join(p.rpartition('/')[0],PREFIX+'copy-'+secrets.token_hex(16))
                        if stage.rpartition('/')[0]!=p.rpartition('/')[0] or not re.fullmatch(re.escape(PREFIX)+'copy-[0-9a-f]{32}',stage.rsplit('/',1)[-1]):fail('暂存目录标识异常')
                        if not job.get('stage') and stream.entry(dest,stage):fail('暂存目录已存在')
                        with self.lock,self.db() as db:
                            live=self.get(ident,db);live.update(stage=stage,directory_snapshot=fingerprint(snapshot));self.save(live,db)
                        write_checked(dest,p);u.ensure_directory(dest,stage)
                        wanted={e['path'][len(sp):].lstrip('/'):e for e in snapshot}
                        existing=rows(dest,stage,True,stop,internal_root=stage)
                        for e in existing:
                            rel=e['path'][len(stage):].lstrip('/')
                            if rel not in wanted or e['directory']!=wanted[rel]['directory']:fail('暂存目录包含未知或类型变化的项目')
                        done=0;checks={}
                        try:
                            for e in sorted(snapshot,key=lambda x:(x['path'].count('/'),x['path'])):
                                if stop():fail('任务已暂停')
                                rel=e['path'][len(sp):].lstrip('/');q=u.join(stage,rel)
                                if e['directory']:u.ensure_directory(dest,q);continue
                                base=done
                                options['_report']=lambda phase,name,n,maximum:report(phase+' · '+rel,base+min(n or 0,e.get('size') or 0),total)
                                found=stream.entry(dest,q)
                                if dest.kind=='netdisk' and not found:
                                    proofs=[]
                                    h=cloud_copy_file(src,e['path'],dest,q,item_id=e.get('id') if src.kind=='netdisk' else None,stop=stop,guard=lambda:write_checked(dest,p),report=lambda phase,n,t:report(phase+' · '+rel,base+min(n or 0,e.get('size') or 0),total),on_rapid=mark_rapid,require_digest=src.kind!='netdisk',on_proof=proofs.append)
                                    if proofs:h=proofs[0]
                                else:
                                    if found:
                                        h=hash_file(src,e['path'],stop)
                                        if found['directory'] or hash_file(dest,q,stop)!=h:fail('暂存文件内容已变化：'+rel)
                                    else:h=stream.workspace_put(src,e['path'],dest,q,job=options,stop=stop)
                                checks[rel]=h;done+=e.get('size') or 0;report('已校验 · '+rel,done,total)
                            source_now=rows(src,sp,True,stop)
                            if source_now!=snapshot:fail('源目录结构或元数据已变化')
                            staged={x['path'][len(stage):].lstrip('/'):x for x in rows(dest,stage,True,stop,internal_root=stage)}
                            if set(staged)!=set(wanted):fail('暂存目录项目已变化')
                            for rel,h in checks.items():
                                if isinstance(h,dict):
                                    if not copy_content_proof(wanted[rel],h) or not copy_content_proof(staged[rel],h):fail('文件在发布前发生变化：'+rel)
                                elif hash_file(src,u.join(sp,rel),stop)!=h or hash_file(dest,u.join(stage,rel),stop)!=h:fail('文件在发布前发生变化：'+rel)
                            with self.lock,self.db() as db:
                                live=self.get(ident,db);live.update(checks=checks,directory_paths=sorted(wanted));self.save(live,db)
                            write_checked(dest,p);rename(dest,stage,p,True)
                        except Exception as exc:
                            fail(core.safe_error(exc)+'；源目录保留，暂存目录：'+stage)
                elif job['kind'] in ('compress','extract'):
                    sp=guarded_path(dest,job['source_path']);write_checked(dest,p)
                    with tempfile.TemporaryFile(dir=self.root) as body:
                        checked=backup.CheckedSpool(body,RESERVE,self.root)
                        if job['kind']=='compress':
                            kind='tar' if dest.kind=='server' else 'zip'
                            if not p.lower().endswith('.tar.gz' if kind=='tar' else '.zip'):fail('当前存储压缩后缀不匹配')
                            report('检查压缩源',0,None)
                            e=stream.entry(dest,sp)
                            if not e or bool(e['directory'])!=job['directory']:fail('源路径不存在或类型变化')
                            options={'parallel_compress':True,'compression_level':1,'store_compressed':True,'_stop':stop,'_total':e.get('size') if not e['directory'] else None,'_measure_progress':e['directory']}
                            advance_archive(2,'准备压缩文件')
                            backup.make_archive(dest,[{'path':sp,'directory':job['directory']}],checked,report,options)
                            # Compressed TAR validation is faster on an uncompressed, disk-backed stream.
                            advance_archive(3,'准备校验压缩包')
                            if kind=='tar':
                                with prepared_archive(body,p,self.root,report,stop) as (tar,_):
                                    backup.verify_archive(tar,kind,stop,report,tar_mode='r:')
                            else:backup.verify_archive(body,kind,stop,report)
                            h=backup.digest_stream(body,stop,report);write_checked(dest,p)
                            advance_archive(4,'准备保存压缩包')
                            backup.upload(dest,p,body,h,'timestamp',report,guard=lambda:write_checked(dest,p),stop=stop)
                        else:
                            advance_archive(2,'准备读取压缩包')
                            read_progress(dest,sp,checked.write,report,stop,'读取压缩包')
                            advance_archive(3,'检查归档内容')
                            with prepared_archive(body,sp,self.root,report,stop) as (archive,record):
                                kind='zip' if record['path'].lower().endswith('.zip') else 'tar'
                                write_checked(dest,p)
                                if native(dest):
                                    # Full staged restore validates every member as it is read.
                                    # Partial restore also verifies members not selected.
                                    if job['selection']:backup.verify_archive(archive,kind,stop,report,tar_mode='r:')
                                    remote=restore.LocalRestore(dest) if dest.kind=='local' else dest.remote
                                    advance_archive(4,'检查归档目录')
                                    restore.restore_archive(remote,archive,record,p,report,stop,False,job['selection'],guard=lambda:write_checked(dest,p))
                                else:
                                    extract_remote(dest,archive,record,p,job['selection'],self.root,report,stop,lambda q:write_checked(dest,q),
                                                   on_write=lambda:advance_archive(4,'准备解压文件'),on_members=update_members)
            state='success';message='哈希计算完成' if job['kind']=='hash' else '传输完成并校验'
        except Exception as exc:
            state='error';message=core.safe_error(exc)
        with self.lock,self.db() as db:
            live=self.get(ident,db)
            if state!='success':
                if live['state']=='pausing':state='paused'
                elif live['state']=='cancelling':state='cancelled'
                elif self.console.stop.is_set():state='interrupted'
            self.signals.pop(ident,None)
            live.update(state=state,message=message,ended=time.time(),speed=0,elapsed_seconds=elapsed_base+max(0,time.monotonic()-execution_start),rapid=state=='success' and rapid_expected>0 and rapid_hits==rapid_expected)
            if archive_members is not None:live['archive_members']=archive_members
            if state=='success':
                if job['kind']=='hash':live['hashes']=result
                if job['kind'] in ('compress','extract'):live['archive_step']=4
                if live['total'] is None:live['total']=live['done']
                live['done']=live['total']
            self.save(live,db);self.event(live,db)
            if live['kind']=='upload' and state in ('success','cancelled'):self.spool(ident).unlink(missing_ok=True)
    def reconcile(self,obj):
        import unified_stream as stream
        if obj.get('confirm') is not True:fail('请确认仅核对结果，不覆盖目标')
        ident=obj.get('id')
        with self.lock,self.db() as db:
            job=self.get(ident,db)
            if job.get('inline'):fail('请在原存储核对源与目标，禁止自动重试移动')
            if job['state'] not in ('error','interrupted','paused'):fail('当前任务无法核对')
        with scope_lock(self.console,job['scope']),self.open(job['scope'],job['seal']) as storage:
            p=guarded_path(storage,path(job['path']))
            e=stream.entry(storage,p)
            if not e:fail('目标不存在，可继续原任务')
            if job['kind']=='copy' and job.get('directory') and job.get('checks') is not None:
                if not e['directory']:fail('目标类型不匹配')
                expected=job['checks']
                tree=rows(storage,p,True)
                actual={x['path'][len(p):].lstrip('/'):x for x in tree if not x['directory']}
                if set(actual)!=set(expected):fail('目标内容与发布前校验不一致')
                for rel,h in expected.items():
                    row=actual[rel]
                    if isinstance(h,dict):
                        if not copy_content_proof(row,h):fail('目标内容与发布前校验不一致')
                    elif hash_file(storage,row['path'])!=h:fail('目标内容与发布前校验不一致')
                # Preserve the exact directory tree as well as file hashes.
                if job.get('directory_paths') is None:fail('旧任务缺少完整目录清单，无法确认')
                if sorted(x['path'][len(p):].lstrip('/') for x in tree)!=job['directory_paths']:fail('目录结构不一致')
            elif job['kind'] in ('upload','copy') and not job.get('directory') and job.get('digest'):
                if e['directory'] or hash_file(storage,p)!=job['digest']:fail('目标内容不匹配，禁止标记完成')
            else:fail('任务缺少可核对的完整校验信息')
            with self.lock,self.db() as db:
                live=self.get(ident,db)
                if live['state']!=job['state']:fail('任务状态已变化')
                elapsed=transfer_elapsed(live)
                live.update(state='success',message='目标内容已核对一致（不判定文件创建者）',done=live['total'],speed=0,ended=time.time(),elapsed_seconds=elapsed,rapid=False);self.save(live,db);self.event(live,db)
            if live['kind']=='upload':
                with contextlib.suppress(OSError):self.spool(ident).unlink(missing_ok=True)
            return self.public(live)

    def recycle_clear(self,obj):
        # Capture all records, not just the visible page. Only confirmed,
        # unchanged records can be purged; new or ambiguous records remain.
        with self.db() as db:
            records=[(ident,json.loads(payload)) for ident,payload in db.execute('SELECT id,payload FROM recycle ORDER BY id')]
        eligible=[(ident,record) for ident,record in records if record.get('state') in ('recycled','purging')]
        token=fingerprint([(ident,fingerprint(record)) for ident,record in records])
        total=len(records);skipped=total-len(eligible)
        netdisk_count=sum(record.get('scope',{}).get('service')=='netdisk' for _,record in eligible)
        recursive=any(record.get('scope',{}).get('service')=='netdisk' and record.get('native_recursive') is True and record.get('directory') is True for _,record in eligible)
        if obj['action']=='workspace_recycle_clear_plan':
            return {'token':token,'total':total,'count':len(eligible),'skipped':skipped,'netdisk_count':netdisk_count,'native_recursive':recursive}
        if obj.get('confirm') is not True or obj.get('token')!=token:fail('回收站清理计划已变化，请刷新后重新确认')
        if recursive and obj.get('native_recursive_confirm') is not True:fail('请确认原生清理将删除网盘回收文件夹的当前全部内容')
        cleared=0;failed=0;errors=[]
        for ident,record in eligible:
            if self.console.stop.is_set():break
            try:
                ep=scope(record['scope'])
                with scope_lock(self.console,ep),self.open(ep) as storage:
                    with self.db() as db:
                        live=db.execute('SELECT payload FROM recycle WHERE id=?',(ident,)).fetchone()
                    if not live or fingerprint(json.loads(live[0]))!=fingerprint(record):fail('回收记录已变化，请重新确认')
                    self.recycle_action({'action':'workspace_purge','id':ident,'confirm':True,'native_recursive_confirm':obj.get('native_recursive_confirm') is True},ep,storage)
                    cleared+=1
            except Exception as exc:
                failed+=1
                if len(errors)<20:errors.append({'path':record.get('path',''),'error':core.safe_error(exc)})
        with self.db() as db:remaining=db.execute('SELECT count(*) FROM recycle').fetchone()[0]
        return {'total':total,'cleared':cleared,'failed':failed,'skipped':skipped,'unprocessed':len(eligible)-cleared-failed,'remaining':remaining,'errors':errors}

    @staticmethod
    def netdisk_meta(row):
        return {k:row.get(k) for k in ('id','directory','size','modified')}

    def netdisk_protect_recovery(self,ep,directories):
        # Preserve known recovery objects without recursively enumerating
        # ordinary children. Provider-native directory operations include
        # the selected directory's current contents.
        if not directories:return
        def nested(q):return isinstance(q,str) and any(q.startswith(p+'/') for p in directories)
        with self.db() as db:
            for raw, in db.execute('SELECT payload FROM recycle'):
                record=json.loads(raw)
                if record.get('scope')==ep and nested(record.get('trash')):fail('所选目录包含 IP Sync 回收记录，请先恢复或清理该记录')
            for raw, in db.execute("SELECT payload FROM tasks WHERE state!='success' UNION ALL SELECT payload FROM task_recovery WHERE json_extract(payload,'$.stage') IS NOT NULL"):
                record=json.loads(raw)
                if record.get('scope')==ep and nested(record.get('stage')):fail('所选目录包含未完成的传输恢复暂存，请先核对传输中心')

    def netdisk_delete(self,obj,ep,storage):
        action=obj['action'];permanent=action=='workspace_delete_permanent' or action=='workspace_delete_plan' and obj.get('permanent') is True
        items=obj.get('items')
        if not isinstance(items,list) or not 1<=len(items)<=500:fail('请选择1至500个项目')
        selected=[];seen=set()
        for item in items:
            if not isinstance(item,dict) or type(item.get('directory')) is not bool or not isinstance(item.get('item_id'),str) or not item['item_id']:fail('网盘删除项目格式无效，请刷新并重新选择')
            p=guarded_path(storage,path(item.get('path')))
            if p in seen:fail('删除项目重复或重叠')
            seen.add(p);selected.append({'path':p,'directory':item['directory'],'item_id':item['item_id'],'count':1})
        if any(p.startswith(q+'/') for p in seen for q in seen if p!=q):fail('删除项目重复或重叠')
        dirs=[x['path'] for x in selected if x['directory']]
        self.netdisk_protect_recovery(ep,dirs)
        live=storage.entry_many([x['path'] for x in selected]);total=0
        for x in selected:
            row=live[x['path']]
            if not row or row.get('id')!=x['item_id'] or row.get('directory')!=x['directory']:fail('网盘项目已变化，请刷新并重新选择')
            x['source_meta']=self.netdisk_meta(row)
            if not x['directory']:total+=row.get('size') or 0
        count=len(selected);connection_seal=seal(self.console,ep)
        token=fingerprint([ep,connection_seal,'netdisk-native-top-level-v1',permanent,selected])
        large=count>=100 or total>=10*1024**3 or bool(permanent and dirs)
        if action=='workspace_delete_plan':
            return {'token':token,'count':count,'bytes':total,'items':[{k:v for k,v in x.items() if k!='source_meta'} for x in selected],'large':large,
                    'native_recursive':True,'contains_directories':bool(dirs),'bytes_known':not dirs}
        if obj.get('confirm') is not True or obj.get('token')!=token:fail('网盘删除计划已变化，请刷新并重新确认')
        if dirs and obj.get('native_recursive_confirm') is not True:fail('请确认网盘原生操作将处理文件夹当前全部内容')
        if large and obj.get('large_confirm') is not True:fail('大批量删除须再次确认')
        if permanent and obj.get('permanent_confirm') is not True:fail('直接删除须明确确认')
        done=0
        try:
            for x in selected:
                p=x['path'];meta=x['source_meta']
                if permanent:storage.remove_entry(p,x['item_id'],expected=meta)
                else:
                    ident=secrets.token_hex(16);q=(p.rpartition('/')[0]+'/' if '/' in p else '')+PREFIX+'trash-'+ident
                    record={**x,'id':ident,'scope':ep,'seal':connection_seal,'trash':q,'time':time.time(),'state':'moving','native_recursive':True}
                    with self.db() as db:db.execute('INSERT INTO recycle VALUES(?,?)',(ident,canonical(record)))
                    moved=storage.rename_entry(p,q,x['directory'],expected=meta)
                    if not moved or moved.get('id')!=x['item_id'] or moved.get('directory')!=x['directory']:fail('回收项目身份未确认，请核对回收站')
                    record.update(state='recycled',trash_meta=self.netdisk_meta(moved))
                    with self.db() as db:db.execute('UPDATE recycle SET payload=? WHERE id=?',(canonical(record),ident))
                done+=1
        except Exception as exc:
            fail(('已确认直接删除 ' if permanent else '已确认移入回收站 ')+str(done)+' 项；未确认项目请刷新核对，网盘恢复规则由服务商决定；'+core.safe_error(exc))
        return {'ok':True,'count':done,'native_recursive':True,'provider_recovery':permanent}

    def netdisk_recovery(self,obj,ep,storage,record):
        action=obj['action'];original=path(record['path']);ident=record['id']
        expected=(original.rpartition('/')[0]+'/' if '/' in original else '')+PREFIX+'trash-'+ident
        if record['trash']!=expected or not re.fullmatch('[0-9a-f]{32}',ident):fail('回收路径异常')
        identity={'id':record['item_id'],'directory':record['directory']}
        if action=='workspace_restore':
            if record['state'] not in ('recycled','moving'):fail('回收状态异常，请核对')
            verify_namespace(storage,original)
            storage.rename_entry(expected,original,record['directory'],expected=identity)
        elif action=='workspace_purge' and record['state']=='recycled':
            if record['directory'] and obj.get('native_recursive_confirm') is not True:fail('请确认直接删除网盘回收文件夹当前全部内容')
            self.netdisk_protect_recovery(ep,[expected] if record['directory'] else [])
            meta=record.get('trash_meta')
            if not isinstance(meta,dict) or any(meta.get(k)!=v for k,v in identity.items()):fail('回收项目身份未确认，请核对')
            storage.remove_entry(expected,record['item_id'],expected=meta)
        else:fail('回收状态异常，请核对')
        with self.db() as db:db.execute('DELETE FROM recycle WHERE id=?',(ident,))
        return {'ok':True,'count':record['count'],'native_recursive':True,'provider_recovery':action=='workspace_purge'}

    def ssh_delete(self,obj,ep,storage):
        """Reuse the terminal's guarded command path without requiring a PTY."""
        import terminal_rmrf as rmrf
        if ep['service']!='server' or not storage.remote.sftp:fail('命令式删除仅支持 SSH/SFTP 存储')
        stop=self.console.stop.is_set
        binding=seal(self.console,ep)
        if obj['action']=='workspace_rmrf_plan':
            session={'profile_id':ep['profile_id']}
            result=rmrf.handle(session,{**obj,'action':'rmrf_plan'},storage.remote,stop)
            with self.lock:
                self.rmrf_plans={k:v for k,v in self.rmrf_plans.items() if v['session']['rmrf_plan']['expires']>time.monotonic()}
                if len(self.rmrf_plans)>=64:fail('删除计划过多，请稍后重新确认')
                self.rmrf_plans[result['token']]={'scope':ep,'seal':binding,'session':session}
            return result
        token=obj.get('token')
        if not isinstance(token,str) or obj.get('confirm') is not True or obj.get('permanent_confirm') is not True:fail('删除授权已失效或未明确确认')
        with self.lock:
            record=self.rmrf_plans.get(token)
            if record is None or record['scope']!=ep or record['seal']!=binding:fail('删除授权或存储连接已变化，请重新确认')
            self.rmrf_plans.pop(token)
        return rmrf.handle(record['session'],{**obj,'action':'rmrf_delete'},storage.remote,stop)

    def recycle_action(self,obj,ep,storage):
        import unified_stream as stream
        action=obj['action']
        dav=storage.kind=='webdav';netdisk=storage.kind=='netdisk'
        if netdisk and action in ('workspace_delete_plan','workspace_recycle','workspace_delete_permanent'):return self.netdisk_delete(obj,ep,storage)
        if not native(storage) and not dav and not netdisk:fail('当前存储不支持回收站')
        move=dav_trash_move if dav else rename
        collect=dav_manual_rows if dav else rows
        if action in ('workspace_delete_plan','workspace_recycle','workspace_delete_permanent'):
            permanent=action=='workspace_delete_permanent' or action=='workspace_delete_plan' and obj.get('permanent') is True
            if dav and permanent:fail('WebDAV 彻底删除须单独核对版本')
            items=obj.get('items')
            if not isinstance(items,list) or not 1<=len(items)<=500:fail('请选择1至500个项目')
            selected=[];snapshots={};total=0;count=0
            for item in items:
                if not isinstance(item,dict):fail('删除项目格式无效')
                p=guarded_path(storage,path(item['path']));directory=item.get('directory') is True
                if storage.kind=='server':storage.remote.protect_namespace(p)
                snapshot=collect(storage,p,directory)
                if netdisk and item.get('item_id') and (storage.entry(p) or {}).get('id')!=item['item_id']:fail('网盘项目已变化，请刷新')
                count+=len(snapshot);total+=sum(e.get('size') or 0 for e in snapshot if not e['directory'])
                if count>MAX_ITEMS:fail('删除计划超过20000项')
                selected.append({'path':p,'directory':directory,'snapshot':fingerprint(snapshot),'count':len(snapshot)})
                if permanent:snapshots[p]=snapshot
            if len({x['path'] for x in selected})!=len(selected) or any(a['path'].startswith(b['path']+'/') for a in selected for b in selected if a!=b):fail('删除项目重复或重叠')
            token=fingerprint([ep,seal(self.console,ep),selected,'permanent']) if permanent else fingerprint([ep,seal(self.console,ep),selected])
            if action=='workspace_delete_plan':return {'token':token,'count':count,'bytes':total,'items':[{k:v for k,v in x.items() if k!='snapshot'} for x in selected],'large':count>=100 or total>=10*1024**3}
            if obj.get('confirm') is not True or obj.get('token')!=token:fail('删除计划已变化，请重新检查')
            if (count>=100 or total>=10*1024**3) and obj.get('large_confirm') is not True:fail('大批量删除须再次确认')
            if permanent:
                if obj.get('permanent_confirm') is not True:fail('彻底删除须明确确认')
                deleted=0
                try:
                    for x in selected:
                        p=x['path']
                        if (len(selected)>1 or dav) and fingerprint(collect(storage,p,x['directory']))!=x['snapshot']:fail('源项目已变化')
                        # Delete only the confirmed manifest, children before parents.
                        # Never recursively delete a newly discovered directory or item.
                        for entry in sorted(snapshots[p],key=lambda e:(e['path'].count('/'),e['path']),reverse=True):
                            q=guarded_path(storage,path(entry['path']))
                            now=stream.entry(storage,q)
                            if not now or now['directory']!=entry['directory']:fail('源项目已变化，删除中断')
                            if not entry['directory'] and any(now.get(k)!=entry[k] for k in ('size','modified','mode') if k in entry):fail('源文件已变化，删除中断')
                            if storage.kind=='local':
                                loc=storage.locate(q)
                                if entry['directory']:loc.rmdir()
                                else:loc.unlink()
                            elif netdisk:
                                if entry['directory'] and storage.list(q):fail('目录出现新的项目，未删除')
                                storage.remove_entry(q,entry['id'])
                            else:storage.remote.remove_entry(q,entry['directory'],verified_entry=True)
                            deleted+=1
                except Exception as exc:
                    fail('彻底删除已完成 '+str(deleted)+' 项，剩余项目未删除；'+core.safe_error(exc))
                return {'ok':True,'count':deleted}
            for x in selected:
                p=x['path'];ident=secrets.token_hex(16);q=(p.rpartition('/')[0]+'/' if '/' in p else '')+PREFIX+'trash-'+ident
                record={**x,'id':ident,'scope':ep,'seal':seal(self.console,ep),'trash':q,'time':time.time(),'state':'moving'}
                if (len(selected)>1 or dav) and fingerprint(collect(storage,p,x['directory']))!=x['snapshot']:fail('源项目已变化')
                with self.db() as db:db.execute('INSERT INTO recycle VALUES(?,?)',(ident,canonical(record)))
                try:move(storage,p,q,x['directory'])
                except DavMoveRejected:
                    with self.db() as db:db.execute('DELETE FROM recycle WHERE id=?',(ident,))
                    raise
                if dav or netdisk:
                    moved=collect(storage,q,x['directory'],internal_root=q)
                    if len(moved)!=x['count']:fail('回收项目数量异常，请核对回收站')
                    record['trash_snapshot']=fingerprint(moved)
                    record['attributes_only']=True
                record['state']='recycled'
                with self.db() as db:db.execute('UPDATE recycle SET payload=? WHERE id=?',(canonical(record),ident))
            return {'ok':True,'count':count}
        with self.db() as db:row=db.execute('SELECT payload FROM recycle WHERE id=?',(obj.get('id'),)).fetchone()
        if not row:fail('回收记录不存在')
        record=json.loads(row[0])
        if record['scope']!=ep or record['seal']!=seal(self.console,ep) or obj.get('confirm') is not True:fail('回收位置已变化或未确认')
        if netdisk and record.get('native_recursive') is True:return self.netdisk_recovery(obj,ep,storage,record)
        if dav or netdisk:
            import storage_manager as sm
            original=path(record['path'])
            expected=(original.rpartition('/')[0]+'/' if '/' in original else '')+PREFIX+'trash-'+record['id']
            if record['trash']!=expected or not re.fullmatch('[0-9a-f]{32}',record['id']):fail('回收路径异常')
            def verify_trash():
                current=(collect if record.get('attributes_only') else rows)(storage,expected,record['directory'],internal_root=expected)
                if fingerprint(current)!=record.get('trash_snapshot'):fail('回收内容已变化，禁止清理')
            if action=='workspace_restore':
                if record['state'] not in ('recycled','moving'):fail('回收状态异常，请核对')
                verify_namespace(storage,original)
                move(storage,expected,original,record['directory'])
            elif action=='workspace_purge' and record['state']=='recycled':
                verify_trash()
                if netdisk:
                    snapshot=collect(storage,expected,record['directory'],internal_root=expected)
                    for e in sorted(snapshot,key=lambda x:(x['path'].count('/'),x['path']),reverse=True):
                        now=storage.entry(e['path'])
                        if not now or now['id']!=e['id'] or (not e['directory'] and (now['size'],now['modified'])!=(e['size'],e['modified'])):fail('回收项目已变化，停止清理')
                        if e['directory'] and storage.list(e['path']):fail('回收目录出现新项目，停止清理')
                        storage.remove_entry(e['path'],e['id'])
                elif record['directory']:
                    sm.remove_dav_tree(storage,expected,None,verify_locked=verify_trash)
                else:
                    snap=sm.dav_manual_snapshot(storage,expected)
                    verify_trash()
                    sm.dav_delete_file(storage,expected,{'version':snap['version'],'confirm':True,'allow_native_delete':True})
            else:fail('回收状态异常，请核对')
            with self.db() as db:db.execute('DELETE FROM recycle WHERE id=?',(record['id'],))
            return {'ok':True,'count':record['count']}
        if action=='workspace_purge':
            if record['state'] not in ('recycled','purging'):fail('回收状态异常，请手工核对')
            expected=(record['path'].rpartition('/')[0]+'/' if '/' in record['path'] else '')+PREFIX+'trash-'+record['id']
            if record['trash']!=expected:fail('回收路径异常')
            snapshot=rows(storage,expected,record['directory'],internal_root=expected) if stream.entry(storage,expected) else []
            if record['state']=='recycled':
                original=[]
                for entry in snapshot:
                    q=record['path']+entry['path'][len(expected):]
                    original.append({**entry,'path':q,'name':q.rsplit('/',1)[-1]})
                if fingerprint(original)!=record['snapshot']:fail('回收文件已变化，禁止清理')
                record['state']='purging';record['purge_plan']=snapshot
                with self.db() as db:db.execute('UPDATE recycle SET payload=? WHERE id=?',(canonical(record),record['id']))
            if 'purge_plan' not in record:fail('旧任务缺少清理清单，请人工核对')
            plan={e['path']:e for e in record['purge_plan']}
            for e in snapshot:
                old=plan.get(e['path'])
                if not old or e['directory']!=old['directory'] or not e['directory'] and any(e.get(k)!=old.get(k) for k in ('size','modified','mode')):fail('回收内容已变化，禁止继续清理')
            for entry in sorted(snapshot,key=lambda e:(e['path'].count('/'),e['path']),reverse=True):
                q=entry['path'];now=stream.entry(storage,q)
                if not now or now['directory']!=entry['directory']:fail('回收文件已变化，清理中断')
                if not entry['directory'] and any(now.get(k)!=entry[k] for k in ('size','modified','mode') if k in entry):fail('回收文件已变化，清理中断')
                if storage.kind=='local':
                    loc=storage.locate(q)
                    if entry['directory']:loc.rmdir()
                    else:loc.unlink()
                else:storage.remote.remove_entry(q,entry['directory'],verified_entry=True)
            with self.db() as db:db.execute('DELETE FROM recycle WHERE id=?',(record['id'],))
            return {'ok':True,'count':len(snapshot)}
        if record['state'] not in ('recycled','moving'):fail('回收状态异常，请手工核对')
        if stream.entry(storage,record['path']) or not stream.entry(storage,record['trash']):fail('原路径已存在或回收文件不存在，请手动核对')
        verify_namespace(storage,record['path']);rename(storage,record['trash'],record['path'],record['directory'])
        with self.db() as db:db.execute('DELETE FROM recycle WHERE id=?',(record['id'],))
        return {'ok':True}
    @staticmethod
    def read_id(obj):
        ident=obj.get('read_id')
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident):fail('无效读取请求编号')
        return ident
    def prune_cancelled_reads(self):
        now=time.monotonic()
        for ident,until in list(self.cancelled_reads.items()):
            if until<=now:self.cancelled_reads.pop(ident,None)
    @contextlib.contextmanager
    def read_operation(self,obj):
        ident=self.read_id(obj);event=threading.Event()
        with self.read_lock:
            self.prune_cancelled_reads()
            if ident in self.reads:fail('读取请求编号重复')
            if len(self.reads)>=64:fail('当前读取请求过多，请稍后重试')
            if ident in self.cancelled_reads:event.set()
            self.reads[ident]=event
        try:
            def stop():return event.is_set() or self.console.stop.is_set()
            if stop():fail('读取已取消')
            yield stop
        finally:
            with self.read_lock:self.reads.pop(ident,None)
    def cancel_read(self,obj):
        ident=self.read_id(obj)
        # Independent of the storage lock: cancellation can also arrive before
        # the original request starts or while it waits to acquire a lock.
        with self.read_lock:
            self.prune_cancelled_reads()
            active=self.reads.get(ident)
            if active is not None:active.set()
            else:
                if len(self.cancelled_reads)>=256:self.cancelled_reads.pop(next(iter(self.cancelled_reads)))
                self.cancelled_reads[ident]=time.monotonic()+120
        return {'ok':True}
    def search(self,obj,ep,storage,stop=None):
        import unified_sync as u
        stop=stop or self.console.stop.is_set
        def check():
            if stop():fail('搜索已取消')
        check()
        root=guarded_path(storage,path(obj.get('path',''),True));term=obj.get('term','')
        if not isinstance(term,str) or len(term)>256:fail('搜索关键词无效')
        mode=obj.get('mode','name');minimum=obj.get('minimum',0)
        if mode not in ('name','content','large','empty','regex','duplicates') or type(minimum) is not int or minimum<0:fail('搜索条件无效')
        regex=None
        if mode=='regex':
            import re
            # Deliberately limited regex syntax: no grouping, alternation, backreferences,
            # counted repetitions or multiple unbounded repetitions (ReDoS protection).
            if len(term)>80 or any(c in term for c in '(){}|\\') or sum(term.count(c) for c in '*+?')>1:fail('正则仅支持基础字符、字符组、锚点和单个重复量词')
            try:regex=re.compile(term,re.IGNORECASE)
            except re.error:fail('正则表达式无效')
        key=fingerprint([ep,seal(self.console,ep)]);todo=[root];seen=set();found=[];all_rows=[];partial=False;duplicates={}
        if mode=='name' and obj.get('cached') is True:
            with self.db() as db:cached=[json.loads(x[0]) for x in db.execute('SELECT payload FROM search_index WHERE scope=? AND root=?',(key,root))]
            check()
            found=[x for x in cached if term.casefold() in x['name'].casefold()]
            return {'entries':found[:1000],'partial':True,'scanned':len(cached),'cached':True}
        for folder in todo:
            if len(seen)>=MAX_ITEMS or len(todo)>2000:partial=True;break
            check()
            children=storage.list(folder,fresh=False,stop=stop) if storage.kind=='netdisk' else u.children(storage,folder)
            check()
            entries=[x for x in children if not any(internal_name(part) for part in x['path'].split('/'))]
            if not entries and mode=='empty' and folder:found.append({'path':folder,'name':folder.rsplit('/',1)[-1],'directory':True,'size':None})
            for e in entries:
                check()
                p=guarded_path(storage,path(e['path']))
                if p in seen or p.rpartition('/')[0]!=folder:fail('目录返回重复或越界路径')
                seen.add(p);all_rows.append(e)
                if e['directory']:todo.append(p)
                match=mode=='name' and term.casefold() in e['name'].casefold() or mode=='large' and not e['directory'] and (e.get('size') or 0)>=minimum
                if mode=='regex':match=bool(regex.search(e['name'][:512]))
                if mode=='duplicates' and not e['directory'] and type(e.get('size')) is int:duplicates.setdefault(e['size'],[]).append(e)
                if mode=='content' and not e['directory'] and type(e.get('size')) is int and e['size']<=CHUNK:
                    try:
                        import unified_stream as stream
                        data=bytearray()
                        def add(chunk):
                            if len(data)+len(chunk)>CHUNK:fail('文件过大')
                            data.extend(chunk)
                        stream.stream(storage,p,add,stop)
                        match=b'\x00' not in data and term.casefold() in data.decode('utf-8').casefold()
                    except UnicodeError:pass
                    except Exception:
                        check();partial=True
                if match:found.append(e)
                if len(seen)>=MAX_ITEMS:partial=True;break
        if mode=='duplicates':
            hashes={};checked=0
            for items in duplicates.values():
                if len(items)<2:continue
                for e in items:
                    if checked>=500:partial=True;break
                    check();checked+=1;digest=hash_file(storage,e['path'],stop);hashes.setdefault(digest,[]).append(e)
            found=[{**e,'digest':digest} for digest,items in hashes.items() if len(items)>1 for e in items]
        check()
        def index_rows():
            for e in all_rows:
                check();yield (key,root,e['path'],canonical(e))
        with self.db() as db:
            db.execute('DELETE FROM search_index WHERE scope=? AND root=?',(key,root))
            db.executemany('INSERT INTO search_index VALUES(?,?,?,?)',index_rows());check()
        return {'entries':found[:1000],'partial':partial or len(found)>1000,'scanned':len(seen)}
    def handle(self,obj,stop=None):
        import unified_stream as stream
        import archive_backup as backup
        import archive_restore as restore
        action=obj['action']
        if action=='workspace_enqueue':return self.new(obj,obj.get('kind'))
        if action=='workspace_task':
            with self.db() as db:return self.public(self.get(obj.get('id'),db))
        if action=='workspace_upload_chunk':return self.append(obj)
        if action=='workspace_upload_resume':return self.resume_upload(obj)
        if action=='workspace_cleanup':return self.cleanup(obj)
        if action=='workspace_clear_history':return self.clear_history(obj)
        if action=='workspace_transfer_workers':return self.set_transfer_workers(obj)
        if action in ('workspace_recycle_clear_plan','workspace_recycle_clear'):return self.recycle_clear(obj)
        if action in ('workspace_upload_finish','workspace_pause','workspace_cancel','workspace_retry'):return self.command(obj)
        if action in ('workspace_tasks','workspace_recycle_list'):
            page=obj.get('page',1);size=obj.get('page_size',200)
            if type(page) is not int or not 1<=page<=1000000 or type(size) is not int or not 1<=size<=200:fail('分页参数无效')
            table='tasks' if action=='workspace_tasks' else 'recycle'
            if table=='tasks':self.prune_history()
            where,args=task_filters(obj) if table=='tasks' else ('',[])
            with self.db() as db:
                total=db.execute('SELECT count(*) FROM '+table+where,args).fetchone()[0]
                page=min(page,max(1,(total+size-1)//size))
                raw=[json.loads(x[0]) for x in db.execute('SELECT payload FROM '+table+where+' ORDER BY rowid DESC LIMIT ? OFFSET ?',args+[size,(page-1)*size])]
                result={'page':page,'page_size':size,'total':total}
                if table=='tasks':
                    event_where=' WHERE id IN (SELECT id FROM tasks'+where+')' if where else ''
                    label_cache={}
                    result.update(transfer_workers=self.transfer_workers(db),history_count=db.execute('SELECT COUNT(*) FROM tasks WHERE '+HISTORY_SQL).fetchone()[0],tasks=[self.public(x,label_cache) for x in raw],stats=dict(db.execute('SELECT state,count(*) FROM tasks'+where+' GROUP BY state',args)),events=[{'id':i,'time':t,'state':s,'detail':d} for i,t,s,d in db.execute('SELECT id,time,state,detail FROM events'+event_where+' ORDER BY seq DESC LIMIT 100',args)])
                else:result['items']=[{k:v for k,v in x.items() if k not in ('seal','snapshot','trash_snapshot','purge_plan','source_meta','trash_meta')} for x in raw]
                return result
        if action=='workspace_reconcile':return self.reconcile(obj)
        if action in ('workspace_sentinel','workspace_sentinel_list'):fail('文件工作区已移除存储哨兵，请刷新页面')

        ep=scope(obj)
        endpoints=[ep]+([scope(obj.get('other',{}))] if action=='workspace_compare' else [])
        with scope_lock(self.console,*endpoints,stop=stop if action=='workspace_search' else None),self.open(ep) as storage:
            if action in ('workspace_rmrf_plan','workspace_rmrf_delete'):return self.ssh_delete(obj,ep,storage)
            if action in ('workspace_delete_plan','workspace_recycle','workspace_delete_permanent','workspace_restore','workspace_purge'):return self.recycle_action(obj,ep,storage)
            p=guarded_path(storage,path(obj.get('path',''),True))
            if action=='workspace_search':return self.search(obj,ep,storage,stop=stop)
            if action=='workspace_netdisk_move':
                if storage.kind!='netdisk' or obj.get('confirm') is not True:fail('请确认同网盘移动')
                p=path(p);q=path(obj.get('target',''));item_id=obj.get('item_id')
                if not isinstance(item_id,str) or not item_id:fail('请刷新后选择网盘文件')
                return native_netdisk_operation(self.console,ep,storage,p,q,obj.get('directory') is True,'move',item_id=item_id,replacement=obj.get('replace'),stop=self.console.stop.is_set)
            if action=='workspace_copy_conflict':
                p=path(p)
                verify_namespace(storage,p)
                return copy_replace_snapshot(self.console,ep,storage,p,self.console.stop.is_set)
            if action=='workspace_hash':
                return file_hashes(storage,path(p),lambda *args:None,self.console.stop.is_set)
            if action=='workspace_capacity':
                if storage.kind=='netdisk':
                    q=storage.client.quota();return {'total':q['total_bytes'],'used':q['used_bytes'],'free':q['free_bytes']}
                if storage.kind=='local':
                    d=shutil.disk_usage(storage.locate(p));return {'total':d.total,'used':d.used,'free':d.free}
                if storage.kind=='server' and storage.remote.sftp and hasattr(storage.remote.conn,'statvfs'):
                    d=storage.remote.conn.statvfs(storage.remote.absolute(p));return {'total':d.f_blocks*d.f_frsize,'used':(d.f_blocks-d.f_bfree)*d.f_frsize,'free':d.f_bavail*d.f_frsize}
                fail('当前协议未提供可靠容量接口')
            if action=='workspace_rename_batch':
                if not native(storage) and storage.kind not in ('webdav','netdisk'):fail('此存储不支持批量重命名')
                if storage.kind=='server':
                    # Like a single native SFTP rename, batch rename changes
                    # directory entries atomically without traversing children.
                    def collect(storage,p,directory):return storage.remote.entry_token(p,directory)
                elif storage.kind=='netdisk':
                    def collect(storage,p,directory):
                        row=storage.entry(p)
                        if not row or row['directory']!=directory:fail('源项目已变化')
                        return (row['id'],row['size'],row['modified'])
                else:collect=dav_manual_rows if storage.kind=='webdav' else rows
                items=obj.get('items')
                if obj.get('confirm') is not True or not isinstance(items,list) or not 1<=len(items)<=500:fail('请确认重命名计划')
                plans=[];seen=set()
                for item in items:
                    old=guarded_path(storage,path(item['path']));new=guarded_path(storage,path(item['target']));e=stream.entry(storage,old)
                    if storage.kind=='server':storage.remote.protect_namespace(old);storage.remote.protect_namespace(new)
                    if not e or old.rpartition('/')[0]!=new.rpartition('/')[0] or new in seen or stream.entry(storage,new):fail('重命名目标已存在或无效：'+new)
                    verify_namespace(storage,new);seen.add(new);plans.append((old,new,bool(e['directory']),collect(storage,old,bool(e['directory']))))
                done=[]
                for old,new,directory,snapshot in plans:
                    if collect(storage,old,directory)!=snapshot:fail('源已变化，已完成：'+str(len(done))+' 项')
                    (dav_trash_move if storage.kind=='webdav' else rename)(storage,old,new,directory);done.append(new)
                return {'items':done,'count':len(done)}
            if action=='workspace_compare':
                other=scope(obj.get('other',{}));q=path(obj['other'].get('path',''))
                with self.open(other) as right:
                    guarded_path(right,q)
                    if obj.get('directory') is True:
                        left_rows={x['path'][len(p):].lstrip('/'):x for x in rows(storage,path(p),True)};right_rows={x['path'][len(q):].lstrip('/'):x for x in rows(right,q,True)};changes=[]
                        for rel in sorted(set(left_rows)|set(right_rows)):
                            a,b=left_rows.get(rel),right_rows.get(rel)
                            state='right-only' if a is None else 'left-only' if b is None else 'different' if a['directory']!=b['directory'] else 'same'
                            if state=='same' and not a['directory'] and (a.get('size')!=b.get('size') or hash_file(storage,a['path'])!=hash_file(right,b['path'])):state='different'
                            if state!='same':changes.append({'path':rel,'state':state})
                        return {'equal':not changes,'items':changes[:1000],'total':len(changes)}
                    left=hash_file(storage,path(p));right_hash=hash_file(right,q)
                    return {'equal':left==right_hash,'left':left,'right':right_hash}
            if action=='workspace_batch_download':
                import zipfile
                import storage_manager as sm
                import sync_safety
                items=obj.get('items');root=path(obj.get('path',''),True)
                if not isinstance(items,list) or not 1<=len(items)<=500:fail('请选择1至500个项目')
                result=sm.DownloadPayload();seen=set();files=[];dirs=[];total=0
                try:
                    for item in items:
                        q=guarded_path(storage,path(item['path']))
                        if root and not q.startswith(root+'/'):fail('所选路径超出当前目录')
                        for e in rows(storage,q,item.get('directory') is True):
                            name=e['path'][len(root):].lstrip('/') if root else e['path']
                            if name in seen or len(seen)>=MAX_ITEMS:fail('重复项目或超过下载上限')
                            seen.add(name);(dirs if e['directory'] else files).append((name,e))
                    sync_safety.validate_names([(set(x[0] for x in files),set(x[0] for x in dirs))])
                    with zipfile.ZipFile(result.file,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as archive:
                        for name,e in dirs:archive.writestr(name+'/',b'')
                        for name,e in files:
                            with archive.open(name,'w',force_zip64=True) as out:
                                def add(chunk):
                                    nonlocal total
                                    total+=len(chunk)
                                    if storage.kind=='webdav' and total>core.webdav_download_limit(storage.cfg):fail('超出WebDAV下载上限')
                                    if shutil.disk_usage(tempfile.gettempdir()).free<RESERVE+len(chunk):fail('临时磁盘空间不足')
                                    out.write(chunk)
                                stream.stream(storage,e['path'],add,self.console.stop.is_set)
                    return result.finish(),'selected-files.zip'
                except BaseException:result.close();raise
            if action=='workspace_catalog':
                with tempfile.TemporaryFile(dir=self.root) as spool:
                    checked=backup.CheckedSpool(spool,RESERVE,self.root);stream.stream(storage,path(p),checked.write,self.console.stop.is_set)
                    record={'path':p,'size':backup.size_of(spool)}
                    catalog_rows=restore.catalog(spool,record,False,self.console.stop.is_set)
                    return {'items':[catalog_rows[k] for k in sorted(catalog_rows)][:1000],'total':len(catalog_rows)}
            fail('未知工作区操作')

_INIT=threading.Lock()
def instance(console):
    with _INIT:
        if not getattr(console,'file_workspace',None):console.file_workspace=Workspace(console)
        return console.file_workspace
