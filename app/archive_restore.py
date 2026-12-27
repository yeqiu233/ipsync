"""Verified history restore to a new SFTP directory, with staged publication."""
import hashlib
import contextlib
import os
import shutil
from pathlib import Path
import math
import posixpath
import re
import secrets
import stat
import tarfile
import tempfile
import zipfile
from contextlib import ExitStack
from datetime import datetime

import archive_backup as backup
import main as core

MAX_MEMBERS=100000

def fail(message):
    raise core.SyncError(message)

def safe_name(name):
    while name.startswith('./'):name=name[2:]
    name=name.rstrip('/')
    if not name or name.startswith('/') or '\\' in name or re.match(r'^[A-Za-z]:',name) or any(x in ('','.','..') for x in name.split('/')) or any(ord(c)<32 or ord(c)==127 for c in name):
        fail('压缩包含不安全路径，已拒绝恢复')
    return name

def safe_link(name,target):
    if not target or target.startswith('/') or '\\' in target or '..' in target.split('/') or any(ord(c)<32 or ord(c)==127 for c in target):
        fail('压缩包含外部或不安全符号链接：'+name)
    resolved=posixpath.normpath(posixpath.join(posixpath.dirname(name),target))
    if resolved=='..' or resolved.startswith('../') or resolved.startswith('/'):
        fail('符号链接超出恢复目录：'+name)
    return target

def timestamp(value):
    try:
        value=float(value)
        if math.isfinite(value) and 0<=value<=2147483647:return int(value)
    except (ValueError,TypeError,OverflowError):pass
    return None

def manifest(archive,kind,stop=lambda:False):
    rows={}
    members=archive if kind=='tar' else archive.infolist()
    for member in members:
        if stop():fail('任务已暂停或取消')
        if len(rows)>=MAX_MEMBERS:fail('恢复文件数量超过100000项')
        if kind=='tar':
            if member.isdir() and member.name.rstrip('/') in ('.',''):continue
            name=safe_name(member.name)
            mode=member.mode&0o777;mtime=timestamp(member.mtime)
            if member.isdir():typ='dir'
            elif member.issym():typ='link'
            elif member.islnk():typ='hard'
            elif member.isfile():typ='file'
            else:fail('压缩包含设备文件或其他不支持的特殊文件：'+name)
            link=safe_link(name,member.linkname) if typ=='link' else safe_name(member.linkname) if typ=='hard' else None
            size=member.size
        else:
            name=safe_name(member.filename);rawmode=member.external_attr>>16
            if member.flag_bits&1 or stat.S_IFMT(rawmode) not in (0,stat.S_IFREG,stat.S_IFDIR):
                fail('ZIP 包含加密、链接或特殊文件：'+name)
            typ='dir' if member.is_dir() else 'file';mode=(rawmode&0o777) or (0o755 if typ=='dir' else 0o644)
            try:mtime=timestamp(datetime(*member.date_time).timestamp())
            except (ValueError,OverflowError,OSError):mtime=None
            link=None;size=member.file_size
        if name in rows:fail('压缩包内存在重复路径：'+name)
        if size<0:fail('压缩包文件大小无效')
        rows[name]={'name':name,'type':typ,'mode':mode,'mtime':mtime,'size':size,'member':member,'link':link}
    if not rows:fail('压缩包没有可恢复的文件或目录')
    # Never write through a symbolic link or a non-directory archive member.
    for name,row in list(rows.items()):
        if stop():fail('任务已暂停或取消')
        parts=name.split('/')
        for i in range(1,len(parts)):
            parent='/'.join(parts[:i]);existing=rows.get(parent)
            if existing and existing['type']!='dir':fail('压缩包路径与文件或链接冲突：'+name)
            if existing is None:
                if len(rows)>=MAX_MEMBERS:fail('恢复文件数量超过100000项')
                rows[parent]={'name':parent,'type':'dir','mode':0o755,'mtime':None,'size':0,'member':None,'link':None}
        if row['type']=='hard':
            target=rows.get(row['link'])
            if not target or target['type']!='file':fail('硬链接目标不是归档中的普通文件：'+name)
            row['size']=target['size']
    return rows

def write_verified(remote,path,reader,size,report):
    h=hashlib.sha256();count=0
    with remote.conn.open(remote.absolute(path),'wx') as out:
        if hasattr(out,'set_pipelined'):out.set_pipelined(True)
        while chunk:=reader.read(backup.CHUNK):
            count+=len(chunk)
            if count>size:fail('恢复文件长度超出归档声明')
            out.write(chunk);h.update(chunk);report(len(chunk))
        out.flush()
    if count!=size:fail('恢复文件长度不匹配')
    verify=hashlib.sha256();absolute=remote.absolute(path)
    if not stat.S_ISREG(remote.conn.lstat(absolute).st_mode):fail('恢复文件类型异常')
    with remote.conn.open(absolute,'rb') as actual:
        if hasattr(actual,'prefetch'):actual.prefetch(file_size=size,max_concurrent_requests=32)
        while chunk:=actual.read(backup.CHUNK):verify.update(chunk);report(len(chunk))
    if verify.hexdigest()!=h.hexdigest():fail('恢复文件 SHA-256 校验失败：'+path)

def apply_metadata(remote,path,row):
    absolute=remote.absolute(path)
    if row['mtime'] is not None:remote.conn.utime(absolute,(row['mtime'],row['mtime']))
    # Do not restore privileged setuid/setgid bits or change ownership.
    remote.conn.chmod(absolute,row['mode']&0o777)

@contextlib.contextmanager
def opened_manifest(spool,record,stop=lambda:False):
    with ExitStack() as stack:
        spool.seek(0)
        if record.get('direct'):
            name=safe_name(record['path'].rsplit('/',1)[-1])
            rows={name:{'name':name,'type':'file','size':record['size'],'mode':0o644,'mtime':None,'member':None,'link':None}}
            kind='raw';archive=None
        elif record['path'].lower().endswith(('.tar','.tar.gz','.tgz','.tar.bz2','.tbz2','.tar.xz','.txz')):
            kind='tar';archive=stack.enter_context(tarfile.open(fileobj=spool,mode='r:' if record.get('_tar_uncompressed') else 'r:*'));rows=manifest(archive,kind,stop)
        elif record['path'].lower().endswith('.zip'):
            kind='zip';archive=stack.enter_context(zipfile.ZipFile(spool,'r'));rows=manifest(archive,kind,stop)
        else:fail('备份格式不支持恢复')
        yield kind,archive,rows

def select_rows(rows,selection):
    if not selection:return rows
    if not isinstance(selection,list) or len(selection)>1000:fail('最多选择1000个恢复对象')
    wanted=set()
    for name in selection:
        if not isinstance(name,str) or safe_name(name)!=name or name not in rows:fail('所选恢复对象不在归档中')
        wanted.add(name)
        if rows[name]['type']=='dir':wanted.update(x for x in rows if x.startswith(name+'/'))
    for name in list(wanted):
        parts=name.split('/')
        wanted.update('/'.join(parts[:i]) for i in range(1,len(parts)))
        # Hard links require their archive data source; do not silently expand selection.
        if rows[name]['type']=='hard' and rows[name]['link'] not in wanted:fail('请选择硬链接及其原始文件')
        if rows[name]['type']=='link':
            dest=posixpath.normpath(posixpath.join(posixpath.dirname(name),rows[name]['link']))
            if dest not in wanted:fail('请选择符号链接及其归档内目标')
    return {name:row for name,row in rows.items() if name in wanted}

class LocalRestore:
    """Local staging with a non-overwriting directory publication."""
    local=True
    class Connection:
        def mkdir(self,p,mode=0o777):os.mkdir(p,mode)
        def open(self,p,mode):return open(p,'xb' if mode=='wx' else mode)
        def lstat(self,p):return os.lstat(p)
        def utime(self,p,times):os.utime(p,times)
        def chmod(self,p,mode):os.chmod(p,mode)
    def __init__(self,storage):self.storage=storage;self.conn=self.Connection()
    def absolute(self,p):return str(self.storage.locate(p))
    def occupied(self,p):return os.path.lexists(self.absolute(p))
    def verify(self,p,directory=False):
        q=self.storage.locate(p)
        if not (q.is_dir() if directory else q.is_file()):fail('恢复路径不存在或类型错误')
    def rename_entry(self,p,target,directory=False):
        source,dest=self.absolute(p),self.absolute(target)
        if os.path.lexists(dest):fail('恢复目标已存在')
        if os.name=='nt':os.rename(source,dest);return
        import ctypes
        libc=ctypes.CDLL(None,use_errno=True)
        if not hasattr(libc,'renameat2'):fail('当前系统不支持原子无覆盖目录发布，已保留暂存目录')
        rc=libc.renameat2(-100,os.fsencode(source),-100,os.fsencode(dest),1)
        if rc:raise OSError(ctypes.get_errno(),'无覆盖目录发布失败')

def restore_archive(remote,spool,record,destination,report,stop,strip_root=False,selection=None,guard=lambda:None):
    parent=destination.rpartition('/')[0]
    remote.verify(parent,directory=True)
    if remote.occupied(destination):fail('恢复目录已存在，不允许覆盖，请指定新目录')
    stage=(parent+'/' if parent else '')+'.ipsync-restore-'+secrets.token_hex(12)
    done=0
    def check():
        if stop():fail('服务正在停止，恢复已中断')
    def progress(n):
        nonlocal done
        check();done+=n;report('写入并校验恢复文件',done,2*total)
    with opened_manifest(spool,record,stop) as (kind,archive,rows):
        if selection and strip_root:fail('指定文件恢复不能同时去掉顶层目录')
        rows=select_rows(rows,selection)
        if getattr(remote,'local',False):
            import sync_safety
            if any(row['type']=='link' for row in rows.values()):fail('本地恢复暂不支持符号链接，请选择普通文件或使用SFTP')
            sync_safety.validate_names([(set(name for name,row in rows.items() if row['type']!='dir'),set(name for name,row in rows.items() if row['type']=='dir'))])
        root_meta=None
        if strip_root:
            tops=[name for name in rows if '/' not in name]
            if kind=='raw' or len(tops)!=1 or rows[tops[0]]['type']!='dir':
                fail('去掉顶层目录仅适用于包含单一顶层文件夹的压缩包')
            root=tops[0];root_meta=rows[root];prefix=root+'/'
            flattened={}
            for name,row in rows.items():
                if name==root:continue
                if not name.startswith(prefix):fail('归档顶层目录不一致')
                row=dict(row,name=name[len(prefix):])
                if row['type']=='hard':
                    if not row['link'].startswith(prefix):fail('硬链接超出顶层目录')
                    row['link']=row['link'][len(prefix):]
                flattened[row['name']]=row
            rows=flattened
        total=sum(row['size'] for row in rows.values() if row['type'] in ('file','hard'))
        if getattr(remote,'local',False) and shutil.disk_usage(remote.absolute(parent)).free<total+256*backup.CHUNK:fail('本地恢复空间不足')
        report('归档路径检查完成',0,2*total)
        check()
        # Keep staging private; never overwrite the final destination.
        remote.conn.mkdir(remote.absolute(stage),0o700)
        try:
            report('已建立暂存目录：'+stage,0,2*total)
            dirs=sorted((r for r in rows.values() if r['type']=='dir'),key=lambda r:(r['name'].count('/'),r['name']))
            for row in dirs:
                check();remote.conn.mkdir(remote.absolute(stage+'/'+row['name']),0o700)
            for row in rows.values():
                if row['type'] not in ('file','hard'):continue
                check();path=stage+'/'+row['name']
                if kind=='raw':
                    spool.seek(0);write_verified(remote,path,spool,row['size'],progress)
                else:
                    source=rows[row['link']] if row['type']=='hard' else row
                    reader=archive.extractfile(source['member']) if kind=='tar' else archive.open(source['member'],'r')
                    if reader is None:fail('归档文件无法读取')
                    with reader:write_verified(remote,path,reader,row['size'],progress)
                apply_metadata(remote,path,row)
            # Links are created last and no writes traverse them.
            for row in rows.values():
                if row['type']!='link':continue
                check();path=remote.absolute(stage+'/'+row['name'])
                remote.conn.symlink(row['link'],path)
                if not stat.S_ISLNK(remote.conn.lstat(path).st_mode) or remote.conn.readlink(path)!=row['link']:
                    fail('符号链接恢复校验失败')
            for row in reversed(dirs):
                check();apply_metadata(remote,stage+'/'+row['name'],row)
            if root_meta:apply_metadata(remote,stage,root_meta)
            check();report('发布恢复目录',done,2*total)
            guard();remote.rename_entry(stage,destination,directory=True)
        except Exception as exc:
            # Leave only the uniquely named staging directory for inspection.
            # Never recursively delete a directory that may have been modified externally.
            fail(core.safe_error(exc)+'；恢复结果未确认，请检查目标目录及暂存位置：'+stage)
    return {'files':sum(r['type'] in ('file','hard') for r in rows.values()),'directories':len(dirs),'links':sum(r['type']=='link' for r in rows.values()),'bytes':total}

@contextlib.contextmanager
def verified_copy(manager,job,run,record,copy_index,report,auto=True):
    endpoints=[job['b'],*job.get('extra_targets',[])]
    with ExitStack() as stack:
        adapters=[manager.open(ep,archive=True) for ep in endpoints]
        for adapter in adapters:
            if getattr(adapter,'client',None):stack.callback(adapter.client.session.close)
        logical=adapters[0] if len(adapters)==1 else backup.MultiTarget(list(zip(adapters,[e['path'] for e in endpoints])),job.get('archive_mode')=='separate','.tar.gz' if job['a']['service']=='server' else '.zip')
        if backup.storage_scope(logical)!=run.get('scope'):fail('备份存储配置已变化，无法确认历史备份位置')
        routes=logical.routes(record['path']) if logical.kind=='multi' else [(logical,record['path'])]
        order=[copy_index]+([i for i in range(len(routes)) if i!=copy_index] if auto else [])
        errors=[]
        backup.check_space(256*backup.CHUNK,record['size'])
        with tempfile.TemporaryFile() as spool:
            for i in order:
                source,path=routes[i]
                try:
                    spool.seek(0);spool.truncate();checked=backup.CheckedSpool(spool,256*backup.CHUNK);count=0
                    report('下载并校验备份副本 '+str(i+1),0,record['size'])
                    def add(chunk):
                        nonlocal count
                        if manager.console.stop.is_set():fail('服务正在停止')
                        count+=len(chunk)
                        if count>record['size']:fail('备份文件大小已变化')
                        checked.write(chunk);report('下载并校验备份副本 '+str(i+1),count,record['size'])
                    with source:backup.stream_source(source,path,add)
                    if count!=record['size'] or backup.digest_stream(spool)!=record['digest']:fail('历史备份 SHA-256 或大小校验失败')
                except Exception as exc:
                    if manager.console.stop.is_set():raise
                    errors.append(str(i+1)+': '+core.safe_error(exc));continue
                yield spool,i,routes
                return
        fail('没有可校验的备份副本：'+'；'.join(errors))

def catalog(spool,record,with_hash=False,stop=lambda:False):
    with opened_manifest(spool,record,stop) as (kind,archive,rows):
        result={}
        for name,row in rows.items():
            if stop():fail('服务正在停止')
            item={k:row[k] for k in ('name','type','size','mtime','mode','link')}
            if with_hash and row['type'] in ('file','hard'):
                h=hashlib.sha256()
                if kind=='raw':spool.seek(0);reader=contextlib.nullcontext(spool)
                else:
                    source=rows[row['link']] if row['type']=='hard' else row
                    reader=archive.extractfile(source['member']) if kind=='tar' else archive.open(source['member'])
                with reader as content:
                    while chunk:=content.read(backup.CHUNK):
                        if stop():fail('服务正在停止')
                        h.update(chunk)
                item['digest']=h.hexdigest()
            result[name]=item
        return result

def history_record(job,obj):
    run=next((x for x in job.get('archive_history',[]) if x.get('stamp')==obj.get('stamp')),None)
    record=next((x for x in (run or {}).get('files',[]) if x.get('slot')==obj.get('slot') and x.get('digest')==obj.get('digest')),None)
    if not record:fail('历史备份记录已变化')
    return run,record

def history_action(manager,obj):
    with manager.console.file_write_lock,manager.lock:
        job=manager.jobs.get(obj.get('id'))
        if not job or job['mode']!='archive' or job['id'] in manager.busy:fail('请选择空闲备份任务')
        run,record=history_record(job,obj)
        copy_index=obj.get('copy_index',0);n=1+len(job.get('extra_targets',[]))
        if type(copy_index) is not int or not 0<=copy_index<n:fail('备份副本无效')
        action=obj['action'];stop=manager.console.stop.is_set
        if action=='archive_repair':
            if job['enabled'] or obj.get('confirm') is not True:fail('请暂停任务并确认补齐备份副本')
            target=obj.get('target')
            if type(target) is not int or not 0<=target<n:fail('目标副本无效')
            with verified_copy(manager,job,run,record,copy_index,lambda *a:None) as (spool,used,routes):
                dest,path=routes[target]
                with dest:
                    endpoint=[job['b'],*job.get('extra_targets',[])][target]
                    root=endpoint['path'] if job.get('archive_mode')=='separate' else endpoint['path'].rpartition('/')[0]
                    expected=job.get('archive_sentinels',{}).get('target:'+str(target))
                    if expected and backup.target_digest(dest,backup.marker(job,root),native=True)!=expected:fail('目标存储哨兵变化')
                    if backup.existing(dest,path):
                        if backup.target_digest(dest,path)!=record['digest']:fail('目标存在不同内容，禁止覆盖')
                        return {'ok':True,'message':'目标副本已经一致'}
                    backup.upload(dest,path,spool,record['digest'],'timestamp',lambda *a:None)
                    if backup.target_digest(dest,path,native=True)!=record['digest']:fail('副本修复校验失败')
                    record['owned_targets']=sorted(set(record.get('owned_targets',[])+[target]));manager.persist()
                    return {'ok':True,'message':'缺失副本已校验补齐'}
        with verified_copy(manager,job,run,record,copy_index,lambda *a:None) as (spool,used,_):
            rows=catalog(spool,record,action=='archive_compare',stop)
        if action=='archive_compare':
            other=obj.get('other')
            if not isinstance(other,dict):fail('请选择另一个备份版本')
            old,previous=history_record(job,other)
            with verified_copy(manager,job,old,previous,copy_index,lambda *a:None) as (spool,_,_):
                before=catalog(spool,previous,True,stop)
            changed=[]
            for path in sorted(set(rows)|set(before)):
                left,right=before.get(path),rows.get(path)
                state='added' if left is None else 'removed' if right is None else 'changed' if any(left.get(k)!=right.get(k) for k in ('type','digest','link','mode')) else 'same'
                if state!='same':changed.append(dict(name=path,type=(right or left)['type'],size=(right or left)['size'],state=state))
            items=changed
        else:items=[rows[x] for x in sorted(rows)]
        page=obj.get('page',1)
        if type(page) is not int or page<1:fail('页码无效')
        pages=max(1,(len(items)+99)//100);page=min(page,pages)
        return dict(items=items[(page-1)*100:page*100],page=page,pages=pages,total=len(items),copy_index=used)

def execute(manager,job,run,record,copy_index,target,report,strip_root=False,selection=None,auto=True):
    endpoints=[job['b'],*job.get('extra_targets',[])]
    paths=record.get('targets',[record['path']])
    for i,ep in enumerate(endpoints):
        if manager.endpoint_conflict({**ep,'path':paths[i] if i<len(paths) else record['path']},target):fail('恢复目录与备份文件重叠')
    with verified_copy(manager,job,run,record,copy_index,report,auto) as (spool,used,routes):
        with manager.open(target,archive=True) as dest:
            if dest.kind=='local':
                from pathlib import Path
                import sync_protection
                if dest.locate(target['path']).is_relative_to(Path(manager.console.data).resolve()/sync_protection.PREFIX):fail('禁止恢复到保护历史目录')
                remote=LocalRestore(dest)
            elif dest.kind=='server' and dest.remote.sftp:remote=dest.remote
            else:fail('恢复目标仅支持本地存储或 SFTP/SSH VPS')
            remote.verify(target['path'].rpartition('/')[0],directory=True)
            if remote.occupied(target['path']):fail('恢复目录已存在，不允许覆盖')
            result=restore_archive(remote,spool,record,target['path'],report,manager.console.stop.is_set,strip_root,selection)
            result['copy_index']=used
            return result
