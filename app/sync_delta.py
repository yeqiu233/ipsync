"""Optional uncompressed SFTP delta upload to a private staged file.

The old destination is copied and hashed on its SSH host. Only changed
blocks are sent over SFTP. The caller must verify the complete staged
file and the previous destination digest before publishing it.
"""
import hashlib
import shlex
import time
import re

import main as core
import archive_backup as backup

MIB=1024*1024
MAX_BLOCKS=8192
REMOTE_COPY=r'''
import hashlib, os, stat, sys
source,target,expected_size,expected_digest,block=sys.argv[1:]
expected_size,block=int(expected_size),int(block)
flags=os.O_RDONLY|os.O_NOFOLLOW
with os.fdopen(os.open(source,flags),'rb') as src:
    before=os.fstat(src.fileno())
    if not stat.S_ISREG(before.st_mode) or before.st_size!=expected_size:
        raise RuntimeError('source changed')
    total=0
    whole=hashlib.sha256()
    with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as dst:
        while data:=src.read(block):
            total+=len(data)
            if total>expected_size:raise RuntimeError('source grew')
            whole.update(data);dst.write(data)
            print(hashlib.sha256(data).hexdigest(),flush=True)
        dst.flush();os.fsync(dst.fileno())
    after=os.fstat(src.fileno())
    if total!=expected_size or whole.hexdigest()!=expected_digest or (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
        raise RuntimeError('source changed')
'''

def fail(message):
    raise core.SyncError(message)

def block_size(old_size,new_size):
    size=max(old_size,new_size)
    return max(MIB, ((size+MAX_BLOCKS*MIB-1)//(MAX_BLOCKS*MIB))*MIB)

def upload(remote,old_path,tmp_path,spool,old_size,new_size,previous,stop,progress,rate=0):
    """Return False when the optional SSH helper is unavailable (safe full-upload fallback)."""
    if new_size<8*MIB or old_size<0:return False
    block=block_size(old_size,new_size)
    if block>16*MIB:return False
    if stop():fail('服务正在停止')
    remote.verify(old_path)
    remote.verify(tmp_path.rpartition('/')[0],directory=True)
    if remote.occupied(tmp_path):fail('增量传输暂存路径已存在')
    probe=bytearray()
    backup.ssh_command(remote,"if python3 -c 'import os,sys; sys.exit(0 if sys.version_info >= (3,8) and hasattr(os, \"O_NOFOLLOW\") else 1)' >/dev/null 2>&1; then printf yes; else printf no; fi",lambda data:probe.extend(data[:max(0,16-len(probe))]),timeout=30,hard_timeout=60,stage='检测块级传输组件')
    if bytes(probe).strip()!=b'yes':return False
    expected_count=(old_size+block-1)//block
    output=bytearray()
    def collect(chunk):
        if stop():fail('服务正在停止')
        if len(output)+len(chunk)>65*expected_count+1024:fail('块级校验结果超出限制')
        output.extend(chunk)
    command=' '.join(shlex.quote(x) for x in ('python3','-c',REMOTE_COPY,remote.absolute(old_path),remote.absolute(tmp_path),str(old_size),previous,str(block)))
    progress('正在准备增量暂存文件',0,0)
    backup.ssh_command(remote,command,collect,timeout=120,hard_timeout=3600,stage='准备块级传输')
    try:hashes=bytes(output).decode('ascii').splitlines()
    except UnicodeError:fail('块级校验结果无效')
    if len(hashes)!=expected_count or any(not re.fullmatch('[0-9a-f]{64}',h) for h in hashes):fail('块级校验结果无效')
    remote.verify(tmp_path)
    changes=[];offset=0;spool.seek(0)
    while data:=spool.read(block):
        if stop():fail('服务正在停止')
        index=offset//block
        if index>=len(hashes) or hashlib.sha256(data).hexdigest()!=hashes[index]:changes.append((offset,len(data)))
        offset+=len(data)
    if offset!=new_size:fail('源暂存长度发生变化')
    total=sum(n for _,n in changes);sent=0;start=time.monotonic()
    progress('正在写入变更块',0,total)
    with remote.conn.open(remote.absolute(tmp_path),'r+b') as dest:
        for offset,n in changes:
            if stop():fail('服务正在停止')
            spool.seek(offset);data=spool.read(n)
            if len(data)!=n:fail('源暂存读取不完整')
            if rate:
                deadline=start+(sent+n)/(rate*1024)
                while time.monotonic()<deadline:
                    if stop():fail('服务正在停止')
                    time.sleep(min(.2,max(0,deadline-time.monotonic())))
            dest.seek(offset);dest.write(data);sent+=n
            progress('正在写入变更块',sent,total)
        dest.truncate(new_size);dest.flush()
    return True
