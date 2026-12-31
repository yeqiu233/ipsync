"""One SSH metadata walk for backup change checks; no source file bodies or writes."""
import json
import re
import shlex

import main as core
import storage_manager as sm

# Keep the legacy signature exactly: sorted depth-first paths, the same
# exclusion rules and SFTP-second timestamps. This permits existing backup
# checkpoints and unchanged-file decisions to survive an online upgrade.
REMOTE_SCAN=r'''
import fnmatch, hashlib, json, os, stat, sys, time
roots,header,patterns=json.loads(sys.argv[1])
prefixes=('.ipsync-','ipsync-恢复-','ipsync-解压暂存-','ipsync-移动恢复-','ipsync-copy-temp-','ipsync-delete-temp-','ipsync-move-backup-')
def excluded(member):
    name=member.rstrip('/')
    parts=name.split('/')
    return any(x.casefold().startswith(prefixes) for x in parts) or any(fnmatch.fnmatchcase(name,p.rstrip('/')) or fnmatch.fnmatchcase(name.rsplit('/',1)[-1],p.rstrip('/')) or any(fnmatch.fnmatchcase('/'.join(parts[i:]),p.rstrip('/')) for i in range(len(parts))) for p in patterns)
def encode(row):
    return json.dumps(row,ensure_ascii=False,separators=(',',':')).encode('utf-8')
def fields(st):
    return [st.st_mode,st.st_uid,st.st_gid,st.st_size,int(st.st_mtime)]
def identity(st):
    return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_size,st.st_mtime_ns)
def valid_name(name):
    return name not in ('','.','..') and '/' not in name and chr(92) not in name and not any(ord(c)<32 or ord(c)==127 or 0xd800<=ord(c)<=0xdfff for c in name)
flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
def open_dir(path):
    # Resolve by directory descriptors so no symlink ancestor can redirect
    # the helper to a different location after the initial path check.
    if not path.startswith('/') or os.path.normpath(path)!=path:
        raise RuntimeError('invalid root')
    fd=os.open('/',flags)
    try:
        for name in path.split('/')[1:]:
            if not name:continue
            nxt=os.open(name,flags,dir_fd=fd)
            os.close(fd);fd=nxt
        return fd
    except BaseException:
        os.close(fd);raise
h=hashlib.sha256(b'['+encode(header));count=total=0;latest=None;sample=None;observed=[];last=0
def progress():
    global last
    now=time.monotonic()
    if now-last>=.5:
        print(json.dumps(['progress',count,total],separators=(',',':')),flush=True);last=now
def walk(parent,name,p,member,st):
    global count,total,latest,sample
    if excluded(member):return
    directory=stat.S_ISDIR(st.st_mode)
    if not directory and not stat.S_ISREG(st.st_mode):
        raise RuntimeError('special file')
    if len(p)>4096:raise RuntimeError('path too long')
    f=fields(st)
    token='native:'+hashlib.sha256(json.dumps([f],ensure_ascii=False).encode()).hexdigest()
    h.update(b','+encode([p,directory,None if directory else st.st_size,f[-1],token]))
    count+=1
    if not directory:
        total+=st.st_size
        if latest is None or f[-1]>latest:latest=f[-1]
        if sample is None:sample=[p,f]
    progress()
    if not directory:return
    fd=os.open(name,flags,dir_fd=parent)
    try:
        if identity(os.fstat(fd))!=identity(st):raise RuntimeError('directory changed')
        entries=[]
        with os.scandir(fd) as it:
            for child in it:
                if not valid_name(child.name):raise RuntimeError('invalid name')
                value=child.stat(follow_symlinks=False)
                if not (stat.S_ISDIR(value.st_mode) or stat.S_ISREG(value.st_mode)):
                    raise RuntimeError('special file')
                entries.append((child.name,value))
                # A single very large directory still has a bounded metadata
                # footprint. The normal SFTP listing limit is lower.
                if len(entries)>100000:raise RuntimeError('directory too large')
                progress()
        for child,value in sorted(entries,key=lambda pair:pair[0]):
            walk(fd,child,p+'/'+child,member+'/'+child,value)
        if identity(os.fstat(fd))!=identity(st):raise RuntimeError('directory changed')
    finally:os.close(fd)
for p,absolute,directory in roots:
    parent,name=os.path.split(absolute)
    if not valid_name(name):raise RuntimeError('invalid selected path')
    fd=open_dir(parent or '/')
    try:
        st=os.stat(name,dir_fd=fd,follow_symlinks=False)
        if not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)):
            raise RuntimeError('selected path changed')
        observed.append(fields(st))
        walk(fd,name,p,p.rsplit('/',1)[-1],st)
        if identity(os.stat(name,dir_fd=fd,follow_symlinks=False))!=identity(st):
            raise RuntimeError('selected path changed')
    finally:os.close(fd)
h.update(b']')
print(json.dumps(['result',h.hexdigest(),total,count,latest,observed,sample],ensure_ascii=True,separators=(',',':')),flush=True)
'''


def fields(attr):
    result=[attr.st_mode,attr.st_uid,attr.st_gid,attr.st_size,attr.st_mtime]
    if any(type(x) is not int for x in result):
        raise core.SyncError('SFTP 元数据不完整，无法使用 SSH 批量校验')
    return result


def native_signature(remote,items,header,patterns,stop,report,ssh_command):
    """Compute the old fingerprint on the authenticated source host.

    Cross-check the selected roots and a regular file with SFTP before
    accepting the result, rather than trusting a different SSH namespace.
    """
    roots=[];expected=[]
    for item in items:
        if stop():raise core.SyncError('任务已暂停或取消')
        p=sm.path(item['path'])
        d=item['directory']
        expected.append(fields(remote.sftp_attributes(p,directory=d)))
        roots.append([p,remote.absolute(p),d])
    if not roots:raise core.SyncError('没有需要检查的源文件')
    command=' '.join(shlex.quote(x) for x in ('python3','-c',REMOTE_SCAN,json.dumps([roots,header,patterns],ensure_ascii=True,separators=(',',':'))))
    pending=bytearray();result=None;previous=(0,0)
    def progress(n,total):
        if report:report('SSH 批量检查源文件 · '+str(n)+' 项',total,None)
    def consume(data):
        nonlocal pending,result,previous
        if stop():raise core.SyncError('任务已暂停或取消')
        pending.extend(data)
        while b'\n' in pending:
            line,_,rest=pending.partition(b'\n');pending=bytearray(rest)
            if len(line)>65536 or result is not None:raise core.SyncError('SSH 批量检查响应异常')
            row=json.loads(line)
            if not isinstance(row,list) or not row:raise core.SyncError('SSH 批量检查响应无效')
            if row[0]=='progress' and len(row)==3:
                n,total=row[1:]
                if any(type(x) is not int or x<0 for x in (n,total)) or n<previous[0] or total<previous[1]:raise core.SyncError('SSH 检查进度无效')
                previous=(n,total);progress(n,total)
            elif row[0]=='result' and len(row)==7:result=row
            else:raise core.SyncError('SSH 批量检查响应无效')
        if len(pending)>65536:raise core.SyncError('SSH 批量检查响应过大')
    progress(0,0)
    ssh_command(remote,command,consume,timeout=120,hard_timeout=3600,stage='SSH 批量检查源文件',stop=stop)
    if pending or result is None:raise core.SyncError('SSH 批量检查结果不完整')
    _,digest,total,n,latest,observed,sample=result
    if (not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest)
        or any(type(x) is not int or x<0 for x in (total,n)) or n<previous[0] or total<previous[1]
        or (latest is not None and type(latest) is not int)
        or observed!=expected or (latest is None)!=(sample is None)):
        raise core.SyncError('SSH 与 SFTP 元数据不一致')
    for (p,_,d),before in zip(roots,expected):
        if stop():raise core.SyncError('任务已暂停或取消')
        if fields(remote.sftp_attributes(p,directory=d))!=before:
            raise core.SyncError('源路径在扫描期间发生变化')
    if sample is not None:
        if not isinstance(sample,list) or len(sample)!=2:raise core.SyncError('SSH 样本无效')
        p=sm.path(sample[0])
        if not any(p==root or d and p.startswith(root+'/') for root,_,d in roots):
            raise core.SyncError('SSH 样本超出源路径')
        if fields(remote.sftp_attributes(p))!=sample[1]:
            raise core.SyncError('SSH 与 SFTP 文件元数据不一致')
    progress(n,total)
    return digest,total,latest


def sftp_rows(remote,items,excluded,patterns,stop):
    """Fallback: one READDIR snapshot per directory, no LSTAT per ordinary file."""
    for item in items:
        root=sm.path(item['path'])
        attr=remote.sftp_attributes(root,directory=item['directory'])
        e={'path':root,'name':root.rsplit('/',1)[-1],'directory':item['directory'],
           'size':None if item['directory'] else attr.st_size,'modified':attr.st_mtime,
           'native_token':remote.sftp_token(attr)}
        stack=[(root,e['name'],e)]
        while stack:
            if stop():raise core.SyncError('任务已暂停或取消')
            p,member,e=stack.pop()
            if excluded(member,patterns):continue
            yield p,member,e
            if e['directory']:
                for child in reversed(sorted(remote.strict_list(p,metadata_tokens=True),key=lambda x:x['path'])):
                    q=sm.path(child['path'])
                    if q.rpartition('/')[0]!=p:raise core.SyncError('目录路径越界')
                    stack.append((q,member+'/'+q.rsplit('/',1)[-1],child))
