"""Verified history restore to a new SFTP directory, with staged publication."""
import hashlib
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

def manifest(archive,kind):
    rows={}
    members=archive if kind=='tar' else archive.infolist()
    for member in members:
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
        while chunk:=reader.read(backup.CHUNK):
            count+=len(chunk)
            if count>size:fail('恢复文件长度超出归档声明')
            out.write(chunk);h.update(chunk);report(len(chunk))
        out.flush()
    if count!=size:fail('恢复文件长度不匹配')
    verify=hashlib.sha256();absolute=remote.absolute(path)
    if not stat.S_ISREG(remote.conn.lstat(absolute).st_mode):fail('恢复文件类型异常')
    with remote.conn.open(absolute,'rb') as actual:
        while chunk:=actual.read(backup.CHUNK):verify.update(chunk);report(0)
    if verify.hexdigest()!=h.hexdigest():fail('恢复文件 SHA-256 校验失败：'+path)

def apply_metadata(remote,path,row):
    absolute=remote.absolute(path)
    if row['mtime'] is not None:remote.conn.utime(absolute,(row['mtime'],row['mtime']))
    # Do not restore privileged setuid/setgid bits or change ownership.
    remote.conn.chmod(absolute,row['mode']&0o777)

def restore_archive(remote,spool,record,destination,report,stop,strip_root=False):
    parent=destination.rpartition('/')[0]
    remote.verify(parent,directory=True)
    if remote.occupied(destination):fail('恢复目录已存在，不允许覆盖，请指定新目录')
    stage=(parent+'/' if parent else '')+'.ipsync-restore-'+secrets.token_hex(12)
    done=0
    def check():
        if stop():fail('服务正在停止，恢复已中断')
    def progress(n):
        nonlocal done
        check();done+=n;report('写入并校验恢复文件',done,total)
    with ExitStack() as stack:
        spool.seek(0)
        if record.get('direct'):
            name=safe_name(record['path'].rsplit('/',1)[-1])
            rows={name:{'name':name,'type':'file','size':record['size'],'mode':0o644,'mtime':None,'member':None,'link':None}}
            kind='raw';archive=None
        elif record['path'].lower().endswith('.tar.gz'):
            kind='tar';archive=stack.enter_context(tarfile.open(fileobj=spool,mode='r:gz'));rows=manifest(archive,kind)
        elif record['path'].lower().endswith('.zip'):
            kind='zip';archive=stack.enter_context(zipfile.ZipFile(spool,'r'));rows=manifest(archive,kind)
        else:fail('备份格式不支持恢复')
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
        report('归档路径检查完成',0,total)
        check()
        # Keep staging private; never overwrite the final destination.
        remote.conn.mkdir(remote.absolute(stage),0o700)
        try:
            report('已建立暂存目录：'+stage,0,total)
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
            for row in reversed(dirs):apply_metadata(remote,stage+'/'+row['name'],row)
            if root_meta:apply_metadata(remote,stage,root_meta)
            check();report('发布恢复目录',done,total)
            remote.rename_entry(stage,destination,directory=True)
        except Exception as exc:
            # Leave only the uniquely named staging directory for inspection.
            # Never recursively delete a directory that may have been modified externally.
            fail(core.safe_error(exc)+'；恢复结果未确认，请检查目标目录及暂存位置：'+stage)
    return {'files':sum(r['type'] in ('file','hard') for r in rows.values()),'directories':len(dirs),'links':sum(r['type']=='link' for r in rows.values()),'bytes':total}

def execute(manager,job,run,record,copy_index,target,report,strip_root=False):
    endpoints=[job['b'],*job.get('extra_targets',[])]
    with ExitStack() as stack:
        adapters=[manager.open(ep,archive=True) for ep in endpoints]
        # Verify saved storage identity without needing every redundant target online.
        for adapter in adapters:
            if getattr(adapter,'client',None):stack.callback(adapter.client.session.close)
        logical=adapters[0] if len(adapters)==1 else backup.MultiTarget(list(zip(adapters,[e['path'] for e in endpoints])),job.get('archive_mode')=='separate','.tar.gz' if job['a']['service']=='server' else '.zip')
        if backup.storage_scope(logical)!=run.get('scope'):fail('备份存储配置已变化，无法确认历史备份位置')
        routes=logical.routes(record['path']) if logical.kind=='multi' else [(logical,record['path'])]
        source,path=routes[copy_index]
        if manager.endpoint_conflict({**endpoints[copy_index],'path':path},target):fail('恢复目录与备份文件重叠')
        source=stack.enter_context(source);dest=stack.enter_context(manager.open(target,archive=True))
        if dest.kind!='server' or not dest.remote.sftp:fail('一键恢复目前仅支持 SFTP/SSH 目标 VPS')
        dest.remote.verify(target['path'].rpartition('/')[0],directory=True)
        if dest.remote.occupied(target['path']):fail('恢复目录已存在，不允许覆盖')
        backup.check_space(256*backup.CHUNK,record['size'])
        report('下载并校验历史备份',0,record['size'])
        with tempfile.TemporaryFile() as spool:
            checked=backup.CheckedSpool(spool,256*backup.CHUNK)
            count=0
            def add(chunk):
                nonlocal count
                if manager.console.stop.is_set():fail('服务正在停止')
                count+=len(chunk)
                if count>record['size']:fail('备份文件大小已变化')
                checked.write(chunk);report('下载并校验历史备份',count,record['size'])
            backup.stream_source(source,path,add)
            if count!=record['size'] or backup.digest_stream(spool)!=record['digest']:
                fail('历史备份 SHA-256 或大小校验失败，未恢复任何文件')
            result=restore_archive(dest.remote,spool,record,target['path'],report,manager.console.stop.is_set,strip_root)
        return result
