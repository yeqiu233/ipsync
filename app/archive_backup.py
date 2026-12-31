"""Disk-backed full archives with native SSH tar, verified delivery and owned retention."""
import contextlib
import copy
import gzip
import fnmatch
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import tarfile
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import zipfile
from datetime import datetime
from pathlib import Path

import main as core
import storage_manager as sm

CHUNK = 1024 * 1024
GITHUB_LIMIT = 100 * 1024 * 1024

class ArchiveDeliveryMismatch(core.SyncError):
    """A published target did not match; retain it for inspection, not blind retries."""

class ArchiveNameConflict(core.SyncError):
    """Existing different bytes under a no-overwrite policy cannot be retried."""

class VpsTarError(core.SyncError):
    """Remote tar failed. Only expose bounded, recognizable tar/compressor
    diagnostics, never stderr from general-purpose SSH hooks."""
    def __init__(self,code,raw,truncated=False):
        self.code=code;self.compressor_fallback=False
        decoded=raw.decode('utf-8','replace')
        decoded=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',decoded)
        # Limit the displayed stderr to tool diagnostics, sanitize controls
        # and URL/credential-like values before persisting in backup history.
        lines=[]
        for line in decoded.splitlines():
            line=''.join(ch for ch in line if ord(ch)>=32 and ord(ch)!=127)
            if re.match(r'^(?:[^ :]+/)?(?:tar|gzip|pigz|sh|bash|env):',line,re.I):
                line=re.sub(r'https?://\S+','[URL]',line,flags=re.I)
                line=re.sub(r'(?i)(password|passwd|token|secret|authorization|cookie|sessionkey)=([^\s]+)',r'\1=[隐藏]',line)
                lines.append(line[:240])
        text='；'.join(lines[:3])[:340]
        # Only the exact GNU tar live-change warning is admissible. No
        # missing/shrunk/unreadable file, compressor error, mixed diagnostic,
        # truncated stderr or unknown exit code qualifies.
        diagnostics=[line.strip() for line in decoded.splitlines() if line.strip()]
        self.live_change_only=code==1 and not truncated and bool(diagnostics) and all(
            re.fullmatch(r'(?:[^ :]+/)?tar: .+: file changed as we read it',line) is not None for line in diagnostics)
        self.warning_detail=text
        low=decoded.lower()
        changed=any(x in low for x in ('file changed as we read it','file shrank by','file removed before we read it'))
        compressor=any(x in low for x in ('pigz:','gzip:','child returned status','child died with signal'))
        self.source_changed=code==1 and changed and not compressor and not any(x in low for x in ('permission denied','cannot open','cannot stat','no space left','broken pipe'))
        self.compressor_error=compressor or 'not found' in low and ('gzip' in low or 'pigz' in low)
        if self.source_changed:reason='压缩时源文件发生变化（不是网盘上传失败）；请排除持续写入的日志、缓存或先停止写入/生成快照'
        elif 'permission denied' in low:reason='SSH 用户没有部分文件读取权限'
        elif 'no such file or directory' in low or 'cannot stat' in low:reason='源文件或目录已不存在，或压缩时被移动'
        elif 'no space left' in low:reason='VPS 磁盘空间不足'
        elif self.compressor_error:reason='gzip/pigz 压缩器执行失败，请检查压缩工具及 VPS 资源'
        elif 'invalid option' in low or 'unrecognized option' in low:reason='VPS 的 tar 版本不支持当前压缩参数'
        elif code==1:reason='可能是压缩期间文件变化或压缩器异常；不能仅凭退出码确定'
        else:reason='VPS tar 未成功生成可靠备份'
        super().__init__('VPS tar 压缩执行失败（退出码 '+str(code)+'）：'+reason+('；远端详情：'+text if text else '；远端未返回可识别的 tar 错误详情'))


def fail(message):
    raise core.SyncError(message)

def digest_stream(stream,stop=lambda:False,report=None):
    stream.seek(0)
    h=hashlib.sha256()
    total=size_of(stream) if report else None
    done=0
    while True:
        if stop():fail('任务已暂停或取消')
        chunk=stream.read(CHUNK)
        if not chunk:break
        h.update(chunk);done+=len(chunk)
        if report:report('计算归档校验值',done,total)
    stream.seek(0)
    return h.hexdigest()

def archive_hashes(stream,stop=lambda:False,report=None,cloud=False):
    stream.seek(0)
    hashes={k:hashlib.new(k) for k in (('sha256','md5','sha1') if cloud else ('sha256',))}
    total=size_of(stream);done=0
    while True:
        if stop():fail('任务已暂停或取消')
        chunk=stream.read(CHUNK)
        if not chunk:break
        for h in hashes.values():h.update(chunk)
        done+=len(chunk)
        if report:report('计算归档校验值',done,total)
    stream.seek(0)
    return {k:h.hexdigest() for k,h in hashes.items()}


def quick_archive_check(spool,kind,stop=lambda:False):
    """Validate format/metadata without decompressing the whole backup."""
    if stop():fail('任务已暂停或取消')
    spool.seek(0)
    try:
        if kind=='zip':
            import archive_restore
            with zipfile.ZipFile(spool) as archive:archive_restore.manifest(archive,'zip',stop)
        elif kind=='tar':
            # Native tar must already have exited successfully. Read only the
            # first TAR header from gzip; full mode still checks every member.
            with tarfile.open(fileobj=spool,mode='r|gz') as archive:
                if archive.next() is None:fail('压缩包没有可恢复的文件或目录')
        elif kind!='raw':fail('未知压缩包格式')
    finally:spool.seek(0)


def full_verification(options):
    # Source deletion is a separate destructive operation and still requires proof.
    return options.get('cleanup_source') is True


def fast_delivery_proof(storage,p,size,hashes,row=None,stop=lambda:False):
    """A successful new upload plus an authenticated fresh size/hash is enough
    for optional fast backups. Never use file size alone to overwrite a file."""
    import unified_sync as u
    if stop():fail('任务已暂停或取消')
    if row is None:
        row=storage.entry(p,stop=stop) if storage.kind=='netdisk' else u.entry(storage,p)
    if not row or row.get('path')!=p or row.get('directory') or type(row.get('size')) is not int or row['size']!=size:
        return None   # cloud visibility/metadata may lag; use full byte verification
    matches={k:str(row.get(k,'')).lower() for k in ('md5','sha1') if k in hashes and re.fullmatch(r'[0-9a-fA-F]{'+str(32 if k=='md5' else 40)+'}',str(row.get(k,'')))}
    if matches and any(hashes[k]!=v for k,v in matches.items()):return None
    if stop():fail('任务已暂停或取消')
    return {'method':'provider_hash' if matches else 'size','size':size,'hashes':matches,
            **{k:row[k] for k in ('id','modified','etag') if isinstance(row.get(k),str) and row[k]}}

def fast_resume_proof(storage,p,proof,stop=lambda:False):
    """Avoid downloading already-confirmed files on a fast-mode resume only
    when fresh provider metadata still identifies the same object."""
    if not isinstance(proof,dict) or proof.get('method') not in ('size','provider_hash'):return False
    import unified_sync as u
    if storage.kind not in ('netdisk','webdav'):return False
    if stop():fail('任务已暂停或取消')
    row=storage.entry(p,stop=stop) if storage.kind=='netdisk' else u.entry(storage,p)
    if not row or row.get('path')!=p or row.get('directory') or row.get('size')!=proof.get('size'):return False
    hashes=proof.get('hashes') or {}
    if hashes:
        return all(str(row.get(k,'')).lower()==v for k,v in hashes.items())
    if storage.kind=='netdisk':
        return bool(proof.get('id') and proof.get('modified') and row.get('id')==proof['id'] and row.get('modified')==proof['modified'])
    tag=proof.get('etag','')
    return bool(tag and not tag.startswith('W/') and row.get('etag')==tag)


def size_of(stream):
    stream.seek(0,2); size=stream.tell(); stream.seek(0)
    return size

def stream_source(storage,p,write):
    if storage.kind=='multi':
        primary,path=storage.routes(p)[0];return stream_source(primary,path,write)
    if storage.kind=='local':
        path=storage.locate(p); before=path.stat()
        if not stat.S_ISREG(before.st_mode):fail('源不是普通文件')
        with path.open('rb') as f:
            while chunk:=f.read(CHUNK):write(chunk)
        after=path.stat()
        if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):fail('源文件在备份期间发生变化：'+p)
    else:
        sm.stream_file(storage,p,write, GITHUB_LIMIT if storage.kind=='github' else float('inf'))

def ssh_command(remote,command,write,timeout=300,stage='SSH',hard_timeout=None,stop=None):
    """Drain both streams with inactivity timeout and bounded diagnostics."""
    if stop and stop():fail('任务已暂停或取消')
    channel=remote.ssh.get_transport().open_session(window_size=8*CHUNK,max_packet_size=256*1024,timeout=remote.cfg['timeout'])
    last=time.monotonic(); started=last; errors=bytearray(); truncated=False;total=0
    try:
        import ssh_deadline
        watch=ssh_deadline.Watch(channel,remote.cfg['timeout'],stop or (lambda:False))
        try:channel.exec_command(command)
        finally:watch.finish()
        if watch.expired.is_set():fail(stage+' SSH 命令启动超时或已取消')
        while True:
            if stop and stop():fail('服务正在停止')
            moved=False
            if channel.recv_ready():
                chunk=channel.recv(CHUNK)
                if chunk:write(chunk);total+=len(chunk);moved=True
            if channel.recv_stderr_ready():
                chunk=channel.recv_stderr(65536)
                if chunk:
                    errors.extend(chunk)
                    if len(errors)>8192:truncated=True;errors[:]=errors[:4096]+errors[-4096:]
                    moved=True
            if moved:last=time.monotonic()
            if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                code=channel.recv_exit_status()
                if code!=0:
                    if stage=='VPS tar 压缩':raise VpsTarError(code,bytes(errors),truncated)
                    fail(stage+' 执行失败（退出码 '+str(code)+'）')
                return total
            if hard_timeout and time.monotonic()-started>hard_timeout:fail(stage+' 超过执行时限')
            if time.monotonic()-last>max(timeout,remote.cfg['timeout']):fail(stage+' 长时间无响应')
            if not moved:time.sleep(.01)
    finally:channel.close()

def native_tar(storage,items,out,report,options=None):
    """Run tar on the pinned SSH host. Stream stdout, drain stderr, never invoke a local shell."""
    remote=storage.remote
    if not remote.sftp or remote.ssh is None:fail('原地压缩需要 SFTP/SSH')
    options=options or {}
    stop=options.get('_stop',lambda:False)
    # gzip level is chosen by tar's compressor; all paths and patterns are shell quoted.
    compressor='gzip'
    if options.get('parallel_compress'):
        available=getattr(remote,'_archive_pigz',None)
        if available is None:
            try:
                ssh_command(remote,'command -v pigz',lambda _:None,timeout=10,stage='pigz 检测',hard_timeout=15,stop=stop)
                available=True
            except Exception:
                if stop():fail('任务已暂停或取消')
                available=False
            remote._archive_pigz=available
        if available:compressor='pigz -p 2'
    args=['tar','-cf','-','-I',compressor+' -'+str(options.get('compression_level',6))]
    for pattern in ['.ipsync-archive-guard-*','.ipsync-sync-workspace-*',*options.get('exclude',[])]:
        args.append('--exclude='+pattern)
    for item in items:
        if stop():fail('任务已暂停或取消')
        p=item['path'];remote.verify(p,directory=item['directory'])
        absolute=remote.absolute(p)
        parent,_,base=absolute.rpartition('/')
        args.extend(['-C',parent or '/', './'+base])
    total=0;prefix=bytearray()
    def add(chunk):
        nonlocal total
        if len(prefix)<3:prefix.extend(chunk[:3-len(prefix)])
        out.write(chunk);total+=len(chunk);report('VPS 原地压缩并传输',total,None)
    try:
        # Use a known diagnostic language without a source tree pre-scan.
        ssh_command(remote,'LC_ALL=C '+' '.join(shlex.quote(x) for x in args),add,stage='VPS tar 压缩',stop=stop)
    except VpsTarError as exc:
        notes=options.get('_archive_warnings')
        # Explicitly ordinary backup only. Never accept a warning during
        # source cleanup, restore, or unrelated file-manager compression.
        if (options.get('allow_live_changes') is True and not options.get('cleanup_source')
                and isinstance(notes,list) and exc.live_change_only
                and total>18 and bytes(prefix)==b'\x1f\x8b\x08'):
            warning='压缩期间部分源文件发生变化，备份不保证为同一时刻的完整快照；'+exc.warning_detail
            notes.append(warning[:450]);report('源文件发生变化，继续上传（有警告）',total,total)
            return
        if compressor.startswith('pigz') and exc.compressor_error:
            remote._archive_pigz=False;exc.compressor_fallback=True
        raise
    if not total:fail('VPS 未返回压缩包')

def excluded(member,patterns):
    name=member.rstrip('/')
    parts=name.split('/')
    if any(x.casefold().startswith(('.ipsync-','ipsync-恢复-','ipsync-解压暂存-','ipsync-移动恢复-','ipsync-copy-temp-','ipsync-delete-temp-','ipsync-move-backup-')) for x in parts):return True
    return any(fnmatch.fnmatchcase(name,p.rstrip('/')) or fnmatch.fnmatchcase(name.rsplit('/',1)[-1],p.rstrip('/')) or any(fnmatch.fnmatchcase('/'.join(parts[i:]),p.rstrip('/')) for i in range(len(parts))) for p in patterns)

def walk(storage,items,patterns=(),stop=lambda:False):
    import unified_sync as u
    for item in items:
        root=item['path']; base=root.rsplit('/',1)[-1]
        if stop():fail('任务已暂停或取消')
        if storage.kind=='server':
            storage.remote.verify(root,directory=item['directory'])
            e=next((row for row in storage.remote.list(root.rpartition('/')[0]) if row['path']==root),None)
        else:e=storage.entry(root,fresh=False) if storage.kind=='netdisk' else u.entry(storage,root)
        if not e or bool(e['directory'])!=item['directory']:fail('源路径不存在或类型变化：'+root)
        stack=[(root,base,e)]
        while stack:
            if stop():fail('任务已暂停或取消')
            p,member,e=stack.pop()
            if excluded(member,patterns):continue
            yield p,member,e
            if e['directory']:
                rows=storage.list(p,fresh=False) if storage.kind=='netdisk' else u.children(storage,p)
                for child in reversed(sorted(rows,key=lambda x:x['path'])):
                    q=sm.path(child['path'])
                    if q.rpartition('/')[0]!=p:fail('目录路径越界')
                    stack.append((q,member+'/'+q.rsplit('/',1)[-1],child))

def verify_archive(spool,kind,stop=lambda:False,report=None,tar_mode='r:gz'):
    """Read every member and (for gzip) its footer before publication."""
    import archive_restore
    spool.seek(0)
    if kind=='raw':return
    def check():
        if stop():fail('任务已暂停或取消')
    try:
        with (zipfile.ZipFile(spool) if kind=='zip' else tarfile.open(fileobj=spool,mode=tar_mode)) as archive:
            rows=archive_restore.manifest(archive,kind,stop)
            total=sum(row['size'] for row in rows.values() if row['type']=='file');done=0
            if report:report('校验归档内容',0,total)
            for row in rows.values():
                check()
                if row['type']!='file':continue
                reader=archive.open(row['member']) if kind=='zip' else archive.extractfile(row['member'])
                with reader:
                    count=0
                    while True:
                        check();chunk=reader.read(CHUNK)
                        if not chunk:break
                        count+=len(chunk);done+=len(chunk)
                        if report:report('校验归档内容',done,total)
                    if count!=row['size']:fail('归档成员长度不匹配')
        if kind=='tar' and tar_mode=='r:gz':
            spool.seek(0)
            if report:report('校验 GZIP 完整性',0,None)
            with gzip.GzipFile(fileobj=spool,mode='rb') as gz:
                while True:
                    check()
                    if not gz.read(CHUNK):break
    finally:spool.seek(0)

def make_archive(storage,items,out,report,options=None):
    options=options or {}
    patterns=options.get('exclude',[])
    stop=options.get('_stop',lambda:False)
    level=options.get('compression_level',6)
    if options.get('smart_level') and all(not x['directory'] and x['path'].lower().endswith(ARCHIVE_EXTENSIONS+('.mp4','.mkv','.jpg','.jpeg','.png','.webp','.pdf','.mp3')) for x in items):
        level=1;options={**options,'compression_level':1}
    if storage.kind=='server' and storage.remote.sftp:
        native_tar(storage,items,out,report,options)
        return
    count=0;total=0
    if storage.kind=='netdisk':storage.client.cache.clear()
    entries=walk(storage,items,patterns,stop)
    maximum=options.get('_total')
    if options.get('_measure_progress'):
        # Enumerate once, bounded. Reuse these entries for compression instead
        # of repeating PROPFIND/list calls; very large/unknown trees stay indeterminate.
        import itertools
        measured=[];size=0;known=True
        for index,e in enumerate(entries,1):
            measured.append(e)
            if not e[2]['directory']:
                n=e[2].get('size')
                if type(n) is not int or n<0:known=False
                else:size+=n
            report('统计压缩文件 · '+str(index)+' 项',0,None)
            if index>=20000:known=False;break
        entries=itertools.chain(measured,entries)
        maximum=size if known else None
    if storage.kind=='server':
        # FTP has no SSH shell. Stage one file at a time on disk for TAR.GZ.
        with gzip.GzipFile(fileobj=out,mode='wb',mtime=0,compresslevel=level) as gz, tarfile.open(fileobj=gz,mode='w|') as archive:
            for p,name,e in entries:
                info=tarfile.TarInfo(name);info.mode=0o755 if e['directory'] else 0o644
                if e['directory']:
                    info.type=tarfile.DIRTYPE;archive.addfile(info)
                else:
                    with tempfile.TemporaryFile() as temp:
                        def add(chunk):
                            if stop():fail('任务已暂停或取消')
                            temp.write(chunk);report('读取 FTP 源文件',temp.tell(),e.get('size'))
                        stream_source(storage,p,add);info.size=size_of(temp)
                        def advance(stage,n,member_size):report('流式压缩 · '+str(count+1)+' 项',total+n,maximum)
                        archive.addfile(info,ProgressReader(temp,advance,info.size));total+=info.size
                count+=1;report('流式压缩 · '+str(count)+' 项',total,maximum)
    else:
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,allowZip64=True,compresslevel=level) as archive:
            for p,name,e in entries:
                if storage.kind=='local':
                    info=zipfile.ZipInfo.from_file(storage.locate(p),name,strict_timestamps=False)
                    info.compress_type=zipfile.ZIP_DEFLATED
                else:
                    info=zipfile.ZipInfo(name+('/' if e['directory'] else ''));info.compress_type=zipfile.ZIP_DEFLATED
                if options.get('store_compressed') and name.lower().endswith(ARCHIVE_EXTENSIONS+('.pdf','.jpg','.jpeg','.png','.webp','.heic','.avif','.mp3','.flac','.ape','.aac','.m4a','.ogg','.opus','.mp4','.mkv','.mov','.webm','.ts','.7z','.rar','.gz','.bz2','.xz','.docx','.xlsx','.pptx')):
                    info.compress_type=zipfile.ZIP_STORED
                info._compresslevel=level
                if e['directory']:archive.writestr(info,b'')
                else:
                    with archive.open(info,'w',force_zip64=True) as dest:
                        def add(chunk):
                            nonlocal total
                            if stop():fail('任务已暂停或取消')
                            dest.write(chunk);total+=len(chunk);report('流式压缩 · '+str(count+1)+' 项',total,maximum)
                        if storage.kind=='netdisk':storage.stream_read(p,add,expected=e,stop=stop)
                        else:stream_source(storage,p,add)
                count+=1
                report('流式压缩 · '+str(count)+' 项',total,maximum)

def existing(storage,p):
    if getattr(storage,'_archive_offline',False):fail('备份目标暂不可用')
    if storage.kind=='multi':return all(existing(dest,path) for dest,path in storage.routes(p))
    import unified_sync as u
    if storage.kind=='github':return storage.read(p,True)[1] is not None
    if storage.kind=='server' and storage.remote.occupied(p):
        storage.remote.verify(p);return True
    e=u.entry(storage,p)
    if e and e['directory']:fail('目标路径是目录：'+p)
    return bool(e)

def target_digest(storage,p,native=False,stop=lambda:False,report=None,total=None):
    control=getattr(storage,'_unified_control',None)
    if control:stop=control
    if stop():fail('任务已暂停或取消')
    if getattr(storage,'_archive_offline',False):fail('备份目标暂不可用')
    if storage.kind=='multi':
        values=[target_digest(dest,path,native=True,stop=stop) for dest,path in storage.routes(p)]
        return values[0] if len(set(values))==1 else None
    if native and storage.kind=='server' and getattr(storage.remote,'sftp',False) and getattr(storage.remote,'ssh',None):
        remote=storage.remote;remote.verify(p)
        result=bytearray()
        def add(chunk):
            if len(result)+len(chunk)>4096:fail('SSH SHA-256 返回异常')
            result.extend(chunk)
        try:
            # stdin redirection avoids filename escaping in sha256sum output.
            ssh_command(remote,'sha256sum < '+shlex.quote(remote.absolute(p)),add,stage='VPS 本地 SHA-256',stop=stop)
            match=re.fullmatch(rb'([0-9a-fA-F]{64})[ \t]+-\r?\n?',bytes(result))
            if match:return match.group(1).decode().lower()
        except Exception:
            if stop():fail('任务已暂停或取消')
            # Restricted SSH shells may disallow exec; retain the streaming verification fallback.
            pass
    h=hashlib.sha256();done=0
    def add(chunk):
        nonlocal done
        if stop():fail('任务已暂停或取消')
        h.update(chunk);done+=len(chunk)
        if report:report('正在校验上传结果',done,total)
    if storage.kind=='netdisk':storage.stream_read(p,add,stop=stop)
    else:stream_source(storage,p,add)
    if stop():fail('任务已暂停或取消')
    return h.hexdigest()

ARCHIVE_EXTENSIONS=('.tar.gz','.tgz','.tar.bz2','.tbz2','.tar.xz','.txz','.tar.zst','.zip','.7z','.rar','.gz','.bz2','.xz','.zst','.tar')
def direct_file(items,options,separate):
    mode=options.get('file_mode','compress')
    if not separate or len(items)!=1 or items[0]['directory']:
        if mode=='direct':fail('直接上传仅支持分别上传的普通文件')
        return False
    return mode=='direct' or (mode=='smart' and items[0]['path'].lower().endswith(ARCHIVE_EXTENSIONS))

def check_space(reserve,expected=0,folder=None):
    if shutil.disk_usage(folder or tempfile.gettempdir()).free<reserve+expected:fail('IP Sync 临时磁盘空间不足，请释放空间后重试')

class CheckedSpool:
    def __init__(self,stream,reserve,folder=None):
        self.stream=stream;self.reserve=reserve;self.folder=folder;self.next_check=0
    def __getattr__(self,name):return getattr(self.stream,name)
    def write(self,data):
        if self.stream.tell()>=self.next_check:
            check_space(self.reserve,len(data),self.folder);self.next_check=self.stream.tell()+8*CHUNK
        return self.stream.write(data)

class DirectSpool(CheckedSpool):
    """Record restore fingerprints during the initial write, never re-read
    or validate the compressed archive during ordinary backup."""
    def __init__(self,stream,reserve,folder,cloud,tianyi=False):
        super().__init__(stream,reserve,folder)
        self.part_size=10*CHUNK if tianyi else 0;self.part_hash=hashlib.md5() if tianyi else None;self.part_bytes=0;self.parts=[]
        self.hashes={k:hashlib.new(k) for k in (('sha256','md5','sha1') if cloud else ('sha256',))}
    def seek(self,*args):
        raise OSError('archive output is append-only')
    def seekable(self):return False
    def write(self,data):
        n=super().write(data)
        view=memoryview(data)[:n]
        for h in self.hashes.values():h.update(view)
        if self.part_size:
            while view:
                use=min(len(view),self.part_size-self.part_bytes)
                self.part_hash.update(view[:use]);self.part_bytes+=use;view=view[use:]
                if self.part_bytes==self.part_size:
                    self.parts.append(self.part_hash.hexdigest())
                    self.part_hash=hashlib.md5();self.part_bytes=0
        return n
    def multipart_fingerprints(self,size):
        if not self.part_size:return {}
        blocks=self.parts+([self.part_hash.hexdigest()] if self.part_bytes else [])
        return {self.part_size:{'size':size,'md5':self.hashes['md5'].hexdigest(),'blocks':blocks}}
    def fingerprints(self):return {k:h.hexdigest() for k,h in self.hashes.items()}


def reconnect(storage):
    control=getattr(storage,'_unified_control',None)
    if control:control.check()
    if getattr(storage,'_archive_offline',False):return
    if storage.kind=='multi':
        for dest,_ in storage.targets:
            with contextlib.suppress(Exception):reconnect(dest)
    elif storage.kind=='server':
        storage.__exit__(None,None,None);storage.__enter__()
    elif storage.kind=='netdisk':
        storage.reconnect()
    elif storage.kind in ('webdav','github'):
        storage.client.session.close()
        storage.client=core.WebDAV(storage.cfg) if storage.kind=='webdav' else core.GitHub(storage.cfg)
        if control:control.bind_client(storage.client)

def run_hook(storage,options,key):
    command=options.get(key,'').strip()
    if not command:return
    if storage.kind!='server' or not storage.remote.sftp:fail('VPS 执行命令仅支持 SSH/SFTP')
    ssh_command(storage.remote,command,lambda chunk:None,timeout=options.get('hook_timeout',300),stage='VPS '+key,hard_timeout=options.get('hook_timeout',300),stop=options.get('_stop'))


def dav_version(storage,p):
    c=storage.cfg
    with storage.client.session.head(core.source_url(c['url'],p),timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as r:
        tag=r.headers.get('ETag')
        if r.status_code!=200 or not isinstance(tag,str) or not re.fullmatch(r'"[^"\r\n]*"',tag):fail('WebDAV 未提供强 ETag，不能安全覆盖或删除')
        return tag

class ProgressReader:
    def __init__(self,stream,report,size,rate=0,stop=None):
        self.stream=stream;self.report=report;self.size=size;self.rate=rate;self.started=time.monotonic();self.sent=0;self.stop=stop or (lambda:False)
    def __getattr__(self,name):return getattr(self.stream,name)
    def read(self,n=-1):
        if self.stop():fail('任务已暂停或取消')
        data=self.stream.read(n);self.sent+=len(data)
        if self.rate and data:
            wait=self.sent/self.rate-(time.monotonic()-self.started)
            while wait>0:
                if self.stop():fail('任务已暂停或取消')
                time.sleep(min(.2,wait));wait=self.sent/self.rate-(time.monotonic()-self.started)
        self.report('正在上传',self.stream.tell(),self.size);return data

def upload(storage,p,stream,digest,policy,report,rate=0,resume_key=None,guard=lambda:None,stop=None,*,verification='full',hashes=None,receipt=None,prepared=None):
    if stop and stop():fail('任务已暂停或取消')
    hashes=hashes or {};receipt={} if receipt is None else receipt
    direct=verification=='direct'
    if storage.kind=='multi':
        routes=storage.routes(p);results=[];errors=[];lock=threading.RLock()
        def deliver(i,dest,path,body):
            start=time.monotonic()
            prior=storage.prior_state(i,p,digest) or {}
            if not storage.force and prior.get('retry_at',0)>time.time():
                return None,core.SyncError('目标等待退避重试')
            def progress(stage,done=0,total=None,force=False):
                with lock:report('目标 '+str(i+1)+'/'+str(len(routes))+' · '+stage,done,total,force)
            try:
                body.seek(0)
                with lock:storage.target_state(i,p,digest,dict(state='running',path=path,failures=prior.get('failures',0)))
                proof={}
                if hashes:body.rapid_hashes={k:v for k,v in hashes.items() if k in ('md5','sha1')}
                result=upload(dest,path,body,digest,policy,progress,rate,resume_key,guard,stop,verification=verification,hashes=hashes,receipt=proof,prepared=prepared)
                if result=='skipped':fail('多目标备份存在不同内容的同名文件：'+path)
                if verification not in ('fast','direct') and target_digest(dest,path,native=True)!=digest:fail('目标备份校验失败')
                if result not in ('uploaded','identical'):fail('目标上传未确认')
                with lock:
                    if result=='uploaded':storage.mark_uploaded(i,p,digest)
                    storage.target_state(i,p,digest,dict(state='success',path=path,error='',failures=0,retry_at=0,size=size_of(body),elapsed=round(time.monotonic()-start,2),uploaded=result=='uploaded',verification=proof.get('method','sha256')))
                    receipt.setdefault('targets',{})[str(i)]=proof.get('method','sha256')
                return result,None
            except Exception as exc:
                failures=min(6,prior.get('failures',0)+1)
                with lock:storage.target_state(i,p,digest,dict(state='error',path=path,failures=failures,retry_at=int(time.time())+min(600,30*2**(failures-1)),error=core.safe_error(exc)))
                return None,exc
        # Each parallel worker opens an independent read handle on the verified disk spool.
        # BytesIO or anonymous temporary files continue serially.
        name=getattr(stream,'name',None)
        if storage.workers>1 and isinstance(name,(str,os.PathLike)) and Path(name).is_file():
            stream.flush()
            def worker(args):
                i,(dest,path)=args
                with open(name,'rb') as body:return deliver(i,dest,path,body)
            with ThreadPoolExecutor(max_workers=min(storage.workers,len(routes))) as pool:
                outcomes=list(pool.map(worker,enumerate(routes)))
        else:outcomes=[deliver(i,dest,path,stream) for i,(dest,path) in enumerate(routes)]
        for result,error in outcomes:
            if error:errors.append(error)
            else:results.append(result)
        if errors:raise errors[0]
        if verification not in ('fast','direct') and target_digest(storage,p)!=digest:fail('多目标备份未全部通过校验')
        methods=set(receipt.get('targets',{}).values());receipt['method']='submitted' if direct else 'size' if 'size' in methods else 'provider_hash' if 'provider_hash' in methods else 'sha256'
        return 'uploaded' if 'uploaded' in results else 'identical'
    import unified_sync as u
    parent=p.rpartition('/')[0];directory_key=(id(storage),parent)
    if prepared is None or directory_key not in prepared:
        u.ensure_directory(storage,parent)
        if prepared is not None:prepared.add(directory_key)
    guard()
    github_version=None
    if direct and storage.kind=='github':
        client=storage.client;c=storage.cfg
        response=client.get(client.endpoint(p),params={'ref':c['branch']},timeout=c['timeout'],headers={'Accept':'application/vnd.github.object+json'})
        if response.status_code==404:
            branch=client.get(client.base+'/branches/'+core.quote(c['branch'],safe=''),timeout=c['timeout'])
            if branch.status_code!=200:fail('GitHub 分支不可访问')
            found=False
        elif response.status_code==200:
            obj=response.json()
            if not isinstance(obj,dict) or obj.get('type')!='file' or not re.fullmatch(r'[0-9a-f]{40}',str(obj.get('sha',''))):fail('GitHub 目标不是普通文件')
            github_version=obj['sha'];found=True
        else:fail('GitHub 目标查询失败 HTTP '+str(response.status_code))
    else:found=existing(storage,p)
    if found:
        if not direct:
            actual=target_digest(storage,p)
            if actual==digest:receipt['method']='sha256';return 'identical'
        else:actual=None
        if policy=='skip':return 'skipped'
        if policy!='overwrite':raise ArchiveNameConflict('目标压缩包已存在：'+p+'；如需每次生成独立备份，请选择时间戳命名')
    else:actual=None
    # For direct overwrite use protocol metadata/conditional operations, not
    # a full download. Other callers retain their content-based checks.
    before=u.entry(storage,p) if direct and found and storage.kind in ('local','server','netdisk') else None
    if direct and found and storage.kind in ('local','server','netdisk') and (not before or before.get('directory')):fail('目标在上传前变化')
    def unchanged():
        if direct:
            if not before or u.entry(storage,p)!=before:fail('目标在上传期间变化')
        elif target_digest(storage,p)!=actual:fail('目标在上传期间变化')
    size=size_of(stream);reader=ProgressReader(stream,report,size,rate,stop);published=None
    if storage.kind=='local':
        target=storage.locate(p)
        fd,tmp=tempfile.mkstemp(prefix='.ipsync-archive-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb') as f:shutil.copyfileobj(reader,f,CHUNK);f.flush();os.fsync(f.fileno())
            guard()
            if found:
                unchanged()
                os.replace(tmp,target)
            elif os.name=='nt':os.rename(tmp,target)
            else:os.link(tmp,target)
        finally:
            with contextlib.suppress(FileNotFoundError):os.unlink(tmp)
    elif storage.kind=='server':
        remote=storage.remote
        if found and not (remote.sftp or getattr(remote,'smb',False)):fail('FTP/FTPS 不支持安全覆盖，请使用时间戳或跳过')
        stable=bool(resume_key and remote.sftp)
        token=hashlib.sha256(json.dumps([resume_key,p,digest]).encode()).hexdigest()[:40] if stable else secrets.token_hex(16)
        tmp=u.join(p.rpartition('/')[0],'.ipsync-archive-'+token+('.part' if stable else ''))
        try:
            if stable:resume_sftp(remote,tmp,stream,reader,size,report)
            else:remote.stream_create(tmp,reader)
            if direct:actual_digest=digest
            elif stop:
                report('校验服务器临时文件',0,size)
                actual_digest=target_digest(storage,tmp,native=True,stop=stop,report=report,total=size)
            else:actual_digest=target_digest(storage,tmp)
            if actual_digest!=digest:fail('服务器临时压缩包校验失败')
            guard()
            if found:
                unchanged()
                if getattr(remote,'smb',False):remote.conn.replace(remote.absolute(tmp),remote.absolute(p))
                else:remote.conn.posix_rename(remote.absolute(tmp),remote.absolute(p))
            else:remote.rename_entry(tmp,p)
        finally:
            if not stable:
                with contextlib.suppress(Exception):
                    if remote.occupied(tmp):remote.remove_entry(tmp)
    elif storage.kind=='webdav':
        c=storage.cfg
        tag=dav_version(storage,p) if found else None
        if found and not direct and target_digest(storage,p)!=actual:fail('目标在上传期间变化')
        headers={'Content-Type':'application/octet-stream','Content-Length':str(size),**({'If-Match':tag} if found else {'If-None-Match':'*'})}
        guard()
        with storage.client.session.put(core.source_url(c['url'],p),headers=headers,data=reader,timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as r:
            if r.status_code not in (200,201,204):fail('WebDAV 上传失败 HTTP '+str(r.status_code))
    elif storage.kind=='netdisk':
        cancel=stop or (lambda:False);started=time.monotonic()
        def progress(n):
            if rate>0:
                while time.monotonic()-started<n/rate:
                    if cancel():fail('任务已暂停或取消')
                    time.sleep(min(.2,max(0,n/rate-(time.monotonic()-started))))
            report('正在上传网盘',n,size)
        guard()
        if found:
            if direct:storage.stream_replace(p,stream,size,digest,None,stop=cancel,progress=progress,guard=guard,expected=before,verify_content=False)
            else:storage.stream_replace(p,stream,size,digest,actual,stop=cancel,progress=progress,guard=guard)
        else:published=storage.stream_create(p,stream,size,stop=cancel,progress=progress)
    else:
        if size>GITHUB_LIMIT:fail('GitHub 单文件最多 100 MiB，请选择 WebDAV、本地或 VPS')
        core.check_file_memory(size,multiplier=5)
        raw=stream.read();report('正在上传 GitHub',0,size)
        if direct:version=github_version
        else:_,version=storage.read(p,True)
        if found and not direct and target_digest(storage,p)!=actual:fail('目标在上传期间变化')
        if not found and version is not None:fail('目标已出现')
        guard()
        storage.apply(p,raw,version,create=not found)
    if direct:
        receipt['method']='submitted'
        report('上传完成',size,size,True)
        return 'uploaded'
    # Only a newly committed non-destructive upload may use the weaker proof.
    # An existing file (including overwrite/identical detection) always uses SHA-256.
    if verification=='fast' and not found and storage.kind in ('netdisk','webdav'):
        guard()
        report('快速确认上传结果',0,size,True)
        proof=fast_delivery_proof(storage,p,size,hashes,published,stop or (lambda:False))
        if proof:
            receipt.update(proof)
            report('网盘哈希校验完成' if proof['method']=='provider_hash' else '上传大小确认完成',size,size,True)
            return 'uploaded'
    report('正在校验上传结果',0,size)
    actual_digest=target_digest(storage,p,native=True,stop=stop,report=report,total=size) if stop else target_digest(storage,p)
    if actual_digest!=digest:raise ArchiveDeliveryMismatch('上传后 SHA-256 校验失败：'+p+'；已保留源文件及缓存，请核对目标文件')
    receipt['method']='sha256'
    report('上传校验完成',size,size)
    return 'uploaded'

def delete_owned(storage,p,digest,owned_targets=None):
    if storage.kind=='multi':
        routes=[pair for i,pair in enumerate(storage.routes(p)) if i in (owned_targets or [])]
        if any(existing(dest,path) and target_digest(dest,path)!=digest for dest,path in routes):return False
        return all(delete_owned(dest,path,digest) for dest,path in routes)
    if not existing(storage,p):return True
    if storage.kind=='webdav':
        tag=dav_version(storage,p)
        if target_digest(storage,p)!=digest:return False
        storage.apply(p,None,tag,delete=True)
    elif storage.kind=='github':
        raw,version=storage.read(p)
        if hashlib.sha256(raw).hexdigest()!=digest:return False
        storage.apply(p,None,version,delete=True)
    elif storage.kind=='netdisk':
        row=storage.entry(p)
        if not row or row['directory'] or target_digest(storage,p)!=digest:return False
        storage.remove_entry(p,row['id'],expected=row)
    else:
        if target_digest(storage,p)!=digest:return False
        if storage.kind=='local':storage.locate(p).unlink()
        else:storage.remote.remove_entry(p)
    return not existing(storage,p)

def cleanup_source(storage,sources,spool,report,direct=False,patterns=(),approve=None,guard=lambda:None):
    """Only remove ordinary files represented by the verified archive. Keep directories.
    Never follow links, and never remove a changed or newly discovered source file.
    """
    if storage.kind!='server':fail('上传后清理目前仅支持 VPS 服务器源端')
    remote=storage.remote
    stop=getattr(storage,'_unified_control',lambda:False)
    roots={item['path'].rsplit('/',1)[-1]:item for item in sources}
    removed=retained=0
    spool.seek(0)
    # Validate archive members and build a path/digest manifest before any deletion.
    files={};unsupported=set();seen=set()
    if direct:
        if len(sources)!=1 or sources[0]['directory']:fail('直接上传清理范围无效')
        files[sources[0]['path']]=digest_stream(spool,stop=stop)
    else:
        with tarfile.open(fileobj=spool,mode='r|gz') as archive:
            for member in archive:
                if stop():fail('任务已暂停或取消')
                name=member.name
                while name.startswith('./'):name=name[2:]
                name=name.rstrip('/')
                parts=name.split('/')
                if not name or any(p in ('','.','..') for p in parts) or '\\' in name or any(ord(c)<32 or ord(c)==127 for c in name):
                    fail('压缩包含不安全路径，源文件全部保留')
                item=roots.get(parts[0])
                if item is None or (len(parts)>1 and not item['directory']):
                    fail('压缩包路径与源端配置不匹配，源文件全部保留')
                p=item['path']+('/'+'/'.join(parts[1:]) if len(parts)>1 else '')
                if p in seen:fail('压缩包存在重复路径，源文件全部保留')
                seen.add(p)
                if member.isdir():continue
                if not member.isfile():
                    unsupported.add(p);continue
                f=archive.extractfile(member)
                if f is None:fail('压缩包文件无法校验，源文件全部保留')
                h=hashlib.sha256()
                while chunk:=f.read(CHUNK):
                    if stop():fail('任务已暂停或取消')
                    h.update(chunk)
                files[p]=h.hexdigest()
    # Do not follow symlinks/hardlinks; their source paths are left intact.
    retained+=len(unsupported)
    candidates=[]
    for p,digest in files.items():
        if any(excluded('/'.join(p.split('/')[:i]),patterns) for i in range(1,len(p.split('/'))+1)):retained+=1;continue
        report('正在清理已备份源文件（已删除 '+str(removed)+'，保留 '+str(retained)+'）',0,None)
        try:
            if not remote.occupied(p):continue
            before=remote.entry_token(p)
            if target_digest(storage,p,native=True)!=digest or remote.entry_token(p)!=before:
                retained+=1;continue
            candidates.append((p,digest,before))
        except Exception as exc:
            retained+=1
            core.LOG.warning('压缩上传：源文件未清理 %s：%s',p,core.safe_error(exc))
    if approve:approve(candidates)
    for p,digest,before in candidates:
        guard()
        try:
            if remote.entry_token(p)!=before or target_digest(storage,p,native=True)!=digest or remote.entry_token(p)!=before:retained+=1;continue
            guard();remote.remove_entry(p);removed+=1
        except Exception as exc:
            retained+=1;core.LOG.warning('压缩上传：源文件未清理 %s：%s',p,core.safe_error(exc))
    return removed,retained

def storage_scope(storage):
    if storage.kind=='multi':identity=[[storage_scope(dest),base] for dest,base in storage.targets]
    elif storage.kind=='local':identity=[str(storage.root)]
    elif storage.kind=='server':identity=[storage.cfg.get(k) for k in ('protocol','host','port','username','root','fingerprint')]
    elif storage.kind=='github':identity=[storage.cfg.get(k) for k in ('owner','repo','branch')]
    elif storage.kind=='netdisk':
        from netdisk_storage import revision
        identity=[storage.ident,storage.cfg['provider'],storage.cfg['root'],revision(storage.cfg)]
    else:identity=[storage.cfg.get('url'),sm.dav_account(storage)]
    return hashlib.sha256(json.dumps([storage.kind,identity],ensure_ascii=False).encode()).hexdigest()

class MultiTarget:
    """One logical backup path, independently mapped to each configured target."""
    kind='multi'
    def __init__(self,targets,separate,suffix):
        self.targets=targets;self.separate=separate;self.suffix=suffix;self.mark_uploaded=lambda *args:None
        self.target_state=lambda *args:None;self.prior_state=lambda *args:{};self.workers=1;self.force=True
    def routes(self,p):
        primary=self.targets[0][1]
        if self.separate:
            if not p.startswith(primary+'/'):fail('多目标路径超出范围')
            tail=p[len(primary):]
            return [(dest,base+tail) for dest,base in self.targets]
        stem=primary[:-len(self.suffix)]
        if not p.startswith(stem) or not p.lower().endswith(self.suffix):fail('多目标压缩包路径无效')
        tail=p[len(stem):]
        return [(dest,base[:-len(self.suffix)]+tail) for dest,base in self.targets]

def resume_sftp(remote,tmp,stream,reader,size,report):
    """Resume only after byte-for-byte verification of the existing partial prefix."""
    remote.verify(tmp.rpartition('/')[0],directory=True)
    path=remote.absolute(tmp)
    if not remote.occupied(tmp):
        remote.stream_create(tmp,reader);return
    remote.verify(tmp)
    offset=remote.conn.lstat(path).st_size
    if offset<0 or offset>size:fail('SFTP 断点文件长度异常，保留源文件')
    stream.seek(0)
    with remote.conn.open(path,'rb') as part:
        left=offset
        while left:
            data=part.read(min(CHUNK,left))
            if not data or data!=stream.read(len(data)):fail('SFTP 断点内容不匹配，请检查目标临时文件')
            left-=len(data)
    if remote.conn.lstat(path).st_size!=offset:fail('SFTP 断点文件在校验时变化')
    report('断点续传',offset,size,True)
    if offset==size:return
    reader.started=time.monotonic();reader.sent=0
    stream.seek(offset)
    with remote.conn.open(path,'r+b') as part:
        part.seek(offset)
        while chunk:=reader.read(CHUNK):part.write(chunk)
        part.flush()

@contextlib.contextmanager
def backup_spool(manager,j,run,index,enabled):
    """Keep the exact archive bytes for an interrupted run; never trust a cached file without its hash."""
    if not enabled or not getattr(getattr(manager,'console',None),'data',None):
        with tempfile.TemporaryFile() as f:yield f,None
        return
    if not re.fullmatch(r'[0-9a-f]{20}',j['id']):fail('备份任务标识无效')
    folder=Path(manager.console.data)/'archive-spool'/j['id']
    folder.mkdir(parents=True,exist_ok=True)
    if folder.is_symlink() or folder.parent.is_symlink():fail('备份缓存目录不能是链接')
    path=spool_location(manager,j,run,index)
    if path.is_symlink():fail('备份缓存文件不能是链接')
    with path.open('r+b' if path.exists() else 'x+b') as f:yield f,path

def spool_location(manager,j,run,index):
    if not getattr(getattr(manager,'console',None),'data',None):return None
    if not re.fullmatch(r'[0-9a-f]{20}',j['id']):return None
    folder=Path(manager.console.data)/'archive-spool'/j['id']
    if folder.is_symlink() or folder.parent.is_symlink():fail('备份缓存目录不能是链接')
    token=hashlib.sha256((run['stamp']+':'+str(index)).encode()).hexdigest()
    return folder/(token+'.part')

def remove_spool(path):
    if path:
        with contextlib.suppress(FileNotFoundError):path.unlink()
        with contextlib.suppress(OSError):path.parent.rmdir()

def config_key(job,options=None):
    if options is None:options=job.get('archive_options',{})
    options={k:v for k,v in options.items() if k not in ('upload_workers','allow_live_changes')} # operational controls do not change the destination or source identity
    return hashlib.sha256(json.dumps([job.get('archive_mode'),job.get('a'),job.get('b'),job.get('extra_targets',[]),job.get('selections'),job.get('directory'),options],sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def retire_prechecks(job):
    """Migrate ordinary archive tasks to one-shot uploads; preserve pending source-cleanup authorization."""
    old=job.get('archive_options',{})
    options={key:value for key,value in old.items() if key not in ('fast_check','stable_seconds','skip_unchanged')}
    options['verification_mode']='direct'
    options['verify_archive']=full_verification(options)
    options['resume_upload']=False
    changed=options!=old
    if changed:
        previous=config_key(job,old);current=config_key(job,options)
        for run in job.get('archive_history',[]):
            if options.get('cleanup_source') and not run.get('complete') and run.get('config_key')==previous:run['config_key']=current
        job['archive_options']=options
    # Never delete historical marker files on the source/target; they remain
    # excluded from archives and no longer participate in execution.
    if 'archive_sentinels' in job:
        job.pop('archive_sentinels');changed=True
    return changed


def retry_record(job,stamp,slot):
    """Resolve a failed slot from the server-side history, never from a client path."""
    if job.get('mode')!='archive' or type(slot) is not int or slot<1 or not isinstance(stamp,str) or not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9]{6}',stamp):
        fail('备份重试参数无效')
    run=next((r for r in job.get('archive_history',[]) if r.get('stamp')==stamp),None)
    record=(run or {}).get('slot_results',{}).get(str(slot))
    if not run or run.get('complete') or not record or record.get('state')!='error':fail('该备份项已变化或不是失败记录，请刷新')
    options=job.get('archive_options',{})
    # Upgrades only changed verification/resume settings; accept an exact
    # older fingerprint with those fields varied, never a changed endpoint.
    keys={config_key(job)}
    for mode in ('fast','full','direct'):
        for resume in (True,False):
            for verify in (True,False):
                keys.add(config_key(job,{**options,'verification_mode':mode,'resume_upload':resume,'verify_archive':verify}))
    if run.get('config_key') not in keys:fail('任务配置已变更，请使用当前配置重新执行任务')
    if any(v=='running' for v in run.get('hooks',{}).values()):fail('历史 SSH 命令结果不明确，请核对后重新执行任务')
    return run,record


def execute(manager,j,a,b):
    import unified_sync as u
    retire_prechecks(j)
    options=j.get('archive_options',{})
    policy=options.get('policy','legacy')
    clean_source=options.get('cleanup_source',False) is True
    strict=full_verification(options)
    cloud_target=b.kind=='netdisk' or b.kind=='multi' and any(dest.kind=='netdisk' for dest,_ in b.targets)
    tianyi_target=any(dest.kind=='netdisk' and dest.cfg.get('provider')=='tianyi' for dest in ([s for s,_ in b.targets] if b.kind=='multi' else [b]))
    fast_target=cloud_target or b.kind=='webdav' or b.kind=='multi' and any(dest.kind=='webdav' for dest,_ in b.targets)
    if clean_source and a.kind!='server':fail('上传后清理目前仅支持 VPS 服务器源端')
    scope=storage_scope(b);source_scope=storage_scope(a)
    history=j.setdefault('archive_history',[])
    retry=j.get('_archive_retry')
    retry_run=retry_row=None
    if retry:
        retry_run,retry_row=retry_record(j,retry['stamp'],retry['slot'])
        if retry_run.get('scope')!=scope or retry_run.get('source_scope')!=source_scope:fail('备份连接已变更，请核对后重新执行任务')
    if not clean_source and not retry:
        for previous in history:
            if previous.get('complete') or previous.get('direct_run') or not previous.get('stamp'):continue
            for key in list(previous.get('spools',{})):
                if str(key).isdigit():
                    remove_spool(spool_location(manager,j,previous,int(key)))
                    previous['spools'].pop(key,None)
            previous['direct_run']=True
    config_signature=config_key(j,options)
    stop=j.get('_stop',lambda:False)
    options={**options,'_stop':stop}
    def check():
        if stop():fail('任务已暂停或取消')
    def retry_wait(seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            check();time.sleep(min(.2,max(0,deadline-time.monotonic())))
        check()
    check()

    # Resume a partially completed run on the same source/destination and policy.
    pending=next((x for x in reversed(history) if not x.get('complete') and not x.get('direct_run') and x.get('scope')==scope and x.get('source_scope')==source_scope and x.get('policy')==policy and x.get('stamp') and (x.get('config_key')==config_signature or ('config_key' not in x and options.get('file_mode','compress')=='compress' and not options.get('exclude')))),None)
    if retry:pending=retry_run
    elif not clean_source:pending=None
    stamp=pending['stamp'] if pending else datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    bp=j['b']['path'];separate=j.get('archive_mode')=='separate'
    suffix='.tar.gz' if a.kind=='server' else '.zip'
    scheduled=pending['scheduled'] if pending else bool(j.get('_scheduled'))
    if policy=='timestamp' or (policy=='legacy' and scheduled):
        bp=u.join(bp,stamp) if separate else bp[:-len(suffix)]+'-'+stamp+suffix
    items=j.get('selections') or [{'path':j['a']['path'],'directory':j['directory']}]
    tasks=[([item],u.join(bp,item['path'].rsplit('/',1)[-1]+('' if direct_file([item],options,True) else suffix))) for item in items] if separate else [(items,bp)]
    if len({target.casefold() for _,target in tasks})!=len(tasks):fail('压缩或直传后目标文件名重复，请调整源对象')
    selected=list(enumerate(tasks,1));retry_number=0
    if retry:
        slot=retry['slot']
        if slot>len(tasks):fail('源文件列表已变更，请重新执行任务')
        sources,original_target=tasks[slot-1]
        if retry_row.get('base_path',retry_row.get('path'))!=original_target:fail('备份目标已变更，请重新执行任务')
        retry_number=int(retry_row.get('retry_count',0))+1
        selected=[(slot,(sources,original_target))]

    run=pending or {'time':int(time.time()),'files':[],'complete':False,'stamp':stamp,'scope':scope,'source_scope':source_scope,'policy':policy,'scheduled':scheduled,'config_key':config_signature,'direct_run':not clean_source}
    # Every successful output is checkpointed. Retention never enumerates or deletes unrelated files.
    if pending is None:history.append(run)
    original_elapsed=float(run.get('elapsed_seconds') or 0) if retry else 0
    last_report=0;last_stage=None;last_bytes=0;speed=0
    def report(stage,done=0,total=None,force=False):
        nonlocal last_report,last_stage,last_bytes,speed
        check()
        now=time.monotonic()
        if stage==last_stage and not force and now-last_report<.5:return
        speed=int(max(0,done-last_bytes)/max(.1,now-last_report)) if stage==last_stage else 0
        last_report=now;last_stage=stage;last_bytes=done
        msg=stage+' · '+str(index)+'/'+str(len(tasks))+((' · '+current_item) if current_item else '')+' · '+format(done/1048576,'.2f')+' MiB'
        if total:msg+=' / '+format(total/1048576,'.2f')+' MiB'
        with manager.lock:
            live=manager.jobs.get(j['id'])
            if live is not None and not live.get('stopping'):
                live['message']=msg;live['archive_progress']={'stage':stage,'bytes':done,'total':total,'index':index,'count':len(tasks),'item':current_item,'average_bps':speed}
    def checkpoint():
        with manager.lock:
            manager.jobs[j['id']]['archive_history']=copy.deepcopy(history)
            manager.persist()
    uploaded=skipped=removed=retained=0
    spool_path=None;index=0
    run.setdefault('spools',{});run.setdefault('deliveries',{})
    run.setdefault('target_states',{});run.setdefault('hooks',{});run.setdefault('events',[]);run.setdefault('slot_results',{})
    slots=run['slot_results'];failed=[];current_item=''
    def event(stage,state,detail=''):
        run['events'].append(dict(time=int(time.time()),slot=index,stage=stage,state=state,detail=detail[:500]));run['events']=run['events'][-500:];checkpoint()
    def hook(key,slot=0):
        check()
        if not options.get(key,'').strip():return
        tag=(('retry:'+str(retry['slot'])+':'+str(retry_number)+':') if retry else '')+str(slot)+':'+key;state=run['hooks'].get(tag)
        if state=='success':return
        if state=='running':fail('SSH 命令执行结果不明确，禁止自动重放：'+key)
        run['hooks'][tag]='running';event(key,'running')
        run_hook(a,options,key)
        run['hooks'][tag]='success';event(key,'success')
    def clean(record,sources,spool,direct):
        nonlocal removed,retained
        check()
        if not clean_source or record.get('source_cleanup_done'):return True
        record.setdefault('cleanup_after',int(time.time())+options.get('cleanup_delay_hours',0)*3600);checkpoint()
        if time.time()<record['cleanup_after']:return False
        if target_digest(b,record['path'])!=record['digest']:fail('目标校验失败，源文件保留')
        verify_archive(spool,'raw' if direct else 'tar',stop=stop)
        def approve(candidates):
            count=len(candidates);limit=options.get('cleanup_limit',100)
            items=[dict(path=p,digest=d) for p,d,_ in candidates]
            token=hashlib.sha256(json.dumps([record['digest'],items],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            approval=record.get('cleanup_approval')
            if (limit and count>limit or record.get('cleanup_plan') or approval and approval!=token) and approval!=token:
                record['cleanup_plan']=dict(token=token,count=count,items=items);checkpoint();fail('源端清理计划需要确认，共 '+str(count)+' 个文件')
            record.pop('cleanup_plan',None);event('源端清理','running',str(count))
        guard=j.get('_archive_guard',lambda:None)
        guard();count,left=cleanup_source(a,sources,spool,report,direct,options.get('exclude',[]),approve,guard)
        removed+=count;retained+=left;record['source_cleanup_done']=True;record.pop('cleanup_approval',None);event('源端清理','success',str(count))
        return True
    if b.kind=='multi':
        def mark_uploaded(i,p,digest):
            key=hashlib.sha256(json.dumps([p,digest]).encode()).hexdigest()
            dests=run['deliveries'].setdefault(key,[])
            if i not in dests:dests.append(i);checkpoint()
        b.mark_uploaded=mark_uploaded
        b.workers=options.get('target_workers',1);b.force=bool(j.get('_force_full'))
        def state_key(i,p,digest):return hashlib.sha256(json.dumps([i,p,digest]).encode()).hexdigest()
        b.prior_state=lambda i,p,d:run['target_states'].get(state_key(i,p,d),{})
        def target_state(i,p,d,state):
            key=state_key(i,p,d);prior=run['target_states'].get(key,{})
            run['target_states'][key]={**prior,**state,'target':i,'digest':d,'logical_path':p,'time':int(time.time())};checkpoint()
        b.target_state=target_state
    reserve=options.get('reserve_mib',256)*CHUNK;started=time.monotonic()
    def slot_result(state,detail='',digest=None):
        row=dict(slot=index,source=current_item,path=target,state=state,stage=last_stage or '准备压缩',detail=detail[:500],time=int(time.time()))
        if digest is not None:row['digest']=digest
        elif state=='error' and slots.get(str(index),{}).get('digest'):row['digest']=slots[str(index)]['digest']
        if retry:
            row.update(retry_count=retry_number,base_path=original_target,last_retry=int(time.time()))
            row['previous_error']=retry_row.get('detail','')
        slots[str(index)]=row;checkpoint()
    pending_cleanup=False;prepared_dirs=set()
    def process_item(sources,target,direct):
        nonlocal uploaded,skipped,spool_path,pending_cleanup
        report('准备压缩',force=True)
        if not clean_source:
            check_space(reserve)
            with tempfile.TemporaryDirectory(prefix='ipsync-archive-') as folder:
                with open(Path(folder)/'archive.part','w+b') as spool:
                    compression_retry=False;warnings=[]
                    for compression_attempt in range(2):
                        warnings.clear();spool.seek(0);spool.truncate()
                        checked=DirectSpool(spool,reserve,folder,cloud_target,tianyi_target)
                        try:
                            if direct:
                                def write(chunk):check();checked.write(chunk)
                                stream_source(a,sources[0]['path'],write)
                            else:make_archive(a,sources,checked,report,{**options,'allow_live_changes':options.get('allow_live_changes',True),'_archive_warnings':warnings})
                            break
                        except VpsTarError as exc:
                            check()
                            # Only a specifically diagnosed transient change
                            # or pigz failure warrants one fresh compression.
                            # Never publish the unsuccessful output.
                            if compression_attempt or not (exc.source_changed or exc.compressor_fallback):raise
                            compression_retry=True
                            report('源文件发生变化，重新压缩' if exc.source_changed else 'pigz 压缩失败，改用 gzip 重新压缩',force=True)
                            retry_wait(.3)
                    check()
                    size=size_of(spool);known=checked.fingerprints()
                    digest=known['sha256']  # recorded inline for optional future restore/retention, not checked now
                    if cloud_target:spool.rapid_hashes={k:v for k,v in known.items() if k in ('md5','sha1')}
                    if tianyi_target:spool.multipart_hashes=checked.multipart_fingerprints(size)
                    spool.archive_direct_upload=True
                    hook('after_compress_command',index)
                    receipt={}
                    warning='；'.join(warnings)[:450]
                    upload_policy='legacy' if retry else policy
                    # Never replace an older good backup with a best-effort
                    # live archive. Retain the original, and use a unique
                    # warning suffix if overwrite was configured.
                    if warning and upload_policy=='overwrite':
                        routes=b.routes(target) if b.kind=='multi' else [(b,target)]
                        if any(existing(dest,path) for dest,path in routes):
                            stem=target[:-len(suffix)]
                            target=stem+'-warning-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+suffix
                        upload_policy='legacy'
                    for attempt in range(options.get('retries',2)+1):
                        try:
                            check();j.get('_archive_guard',lambda:None)()
                            spool.seek(0);report('准备上传',0,size,True)
                            outcome=upload(b,target,spool,digest,upload_policy,report,options.get('upload_kib',0)*1024,
                                guard=j.get('_archive_guard',lambda:None),stop=stop,verification='direct',hashes=known,receipt=receipt,prepared=prepared_dirs)
                            break
                        except Exception as exc:
                            check()
                            if isinstance(exc,ArchiveNameConflict) or getattr(exc,'no_upload_retry',False) or b.kind=='multi' or attempt>=options.get('retries',2):raise
                            prepared_dirs.clear();report('上传失败，从头重试 '+str(attempt+1),force=True);retry_wait(min(8,2**attempt))
                            if options.get('reconnect',True):
                                with contextlib.suppress(Exception):reconnect(b)
                    check()
                    if outcome=='skipped':
                        skipped+=1;slot_result('skipped','按同名策略跳过');return
                    owned_targets=list(run['deliveries'].get(hashlib.sha256(json.dumps([target,digest]).encode()).hexdigest(),[])) if b.kind=='multi' else []
                    record={'path':target,'targets':[path for _,path in b.routes(target)] if b.kind=='multi' else [target],
                        'owned_targets':owned_targets,'digest':digest,'size':size,'slot':index,'direct':direct,
                        'verification':'submitted','elapsed_seconds':round(time.monotonic()-started,2)}
                    if warning:record['warning']=warning
                    run['files'].append(record);uploaded+=1;slot_result('uploaded','重新压缩后上传完成' if compression_retry else '上传完成')
                    if compression_retry or warning:
                        if compression_retry:slots[str(index)]['compression_retry']=1
                        if warning:slots[str(index)].update(warning=warning,path=target)
                        checkpoint()
            return
        completed=next((f for f in run['files'] if f.get('slot')==index),None)
        if completed:
            if (not strict and fast_resume_proof(b,completed['path'],completed.get('verification_proof'),stop)) or (existing(b,completed['path']) and target_digest(b,completed['path'])==completed['digest']):
                if clean_source and not completed.get('source_cleanup_done'):
                    # Re-read the verified target archive for cleanup after interruption.
                    with tempfile.TemporaryFile() as previous:
                        stream_source(b,completed['path'],CheckedSpool(previous,reserve).write)
                        if digest_stream(previous)!=completed['digest']:fail('目标压缩包变化，源文件保留')
                        if not clean(completed,sources,previous,completed.get('direct',False)):pending_cleanup=True
                run['spools'].pop(str(index),None);checkpoint()
                remove_spool(spool_location(manager,j,run,index))
                skipped+=1;slot_result('verified','已校验，跳过重复上传',completed['digest']);return
            # Do not overwrite a previously successful output that was externally changed.
            if existing(b,completed['path']):fail('已完成备份在续跑前被修改：'+completed['path'])
            run['files'].remove(completed);checkpoint()
        prior=slots.get(str(index),{})
        if not completed and prior.get('digest'):
            if existing(b,target):
                if target_digest(b,target)!=prior['digest']:fail('已校验备份在续跑前被修改：'+target)
                skipped+=1;slot_result('verified','已校验，跳过重复上传',prior['digest']);return
        cached=run['spools'].get(str(index))
        if clean_source and not cached:
            # A scheduled cleanup job may have consumed all selected files on its previous run.
            sources=[item for item in sources if a.remote.occupied(item['path'])]
            if not sources:skipped+=1;slot_result('skipped','源端已清理');return
        spool_path=None
        with backup_spool(manager,j,run,index,bool(cached)) as (spool,spool_path):
            known=archive_hashes(spool,stop=stop,cloud=cloud_target) if cached and spool_path and size_of(spool)==cached['size'] else {}
            valid_cache=bool(cached and known.get('sha256')==cached['digest'])
            if cached and not valid_cache:fail('断点缓存缺失或校验失败，已保留源文件和已有目标备份；请检查中转缓存')
            check_space(reserve,0,spool_path.parent if spool_path else None)
            if valid_cache:
                report('复用断点压缩包',cached['size'],cached['size'],True)
            for attempt in range(options.get('retries',2)+1):
                try:
                    check()
                    if valid_cache:break
                    spool.seek(0);spool.truncate();checked=CheckedSpool(spool,reserve,spool_path.parent if spool_path else None)
                    if direct:
                        def write(chunk):check();checked.write(chunk)
                        stream_source(a,sources[0]['path'],write)
                    else:make_archive(a,sources,checked,report,options)
                    break
                except Exception as exc:
                    check()
                    if attempt>=options.get('retries',2):raise
                    report('压缩失败，正在重试 '+str(attempt+1),force=True);retry_wait(min(8,2**attempt))
                    if options.get('reconnect',True) and not (isinstance(exc,VpsTarError) and (exc.source_changed or exc.compressor_fallback)):
                        with contextlib.suppress(Exception):reconnect(a)
            size=size_of(spool)
            if not valid_cache:known=archive_hashes(spool,stop=stop,report=report,cloud=cloud_target)
            digest=known['sha256'];kind='raw' if direct else 'tar' if suffix=='.tar.gz' else 'zip'
            # Old cached spools did not record their verification level; in full
            # mode recheck once unless the exact cached bytes were fully verified.
            if strict and (not valid_cache or cached.get('archive_verified')!='full'):
                report('验证压缩包内部完整性',force=True);verify_archive(spool,kind,stop=stop,report=report);event('归档校验','success',digest)
            elif not valid_cache:
                report('快速检查压缩包格式',force=True);quick_archive_check(spool,kind,stop)
            if cloud_target:spool.rapid_hashes={k:v for k,v in known.items() if k in ('md5','sha1')}
            if spool_path:
                spool.flush();os.fsync(spool.fileno())
                run['spools'][str(index)]={'digest':digest,'size':size,'archive_verified':'full' if strict else 'fast'};checkpoint()
            receipt={}
            hook('after_compress_command',index)
            for attempt in range(options.get('retries',2)+1):
                try:
                    j.get('_archive_guard',lambda:None)()
                    spool.seek(0);report('准备上传',0,size,True)
                    args=(b,target,spool,digest,'legacy' if retry else policy,report,options.get('upload_kib',0)*1024)
                    kw={'guard':j.get('_archive_guard',lambda:None),'stop':stop} if cloud_target or '_stop' in j else {}
                    if fast_target:
                        kw.update(verification='full' if strict else 'fast',hashes=known,receipt=receipt)
                    outcome=upload(*args,j['id'],**kw) if options.get('resume_upload',True) else upload(*args,**kw)
                    break
                except Exception as exc:
                    check()
                    if isinstance(exc,(ArchiveNameConflict,ArchiveDeliveryMismatch)) or getattr(exc,'no_upload_retry',False) or attempt>=options.get('retries',2):raise
                    report('上传失败，正在重试 '+str(attempt+1),force=True)
                    retry_wait(min(8,2**attempt))
                    if options.get('reconnect',True):
                        with contextlib.suppress(Exception):reconnect(b)
            check()
            if outcome=='skipped':
                skipped+=1;run['spools'].pop(str(index),None);checkpoint()
                if spool_path:spool.close();remove_spool(spool_path)
                slot_result('skipped','按同名策略跳过');return
            # Identical pre-existing files are not claimed unless this task already owns them.
            record=None
            owned_targets=[]
            if b.kind=='multi':
                key=hashlib.sha256(json.dumps([target,digest]).encode()).hexdigest()
                owned_targets=list(run['deliveries'].get(key,[]))
                for old in history:
                    if old is run or old.get('scope')!=scope:continue
                    for f in old['files']:
                        if f['path']==target and f['digest']==digest:owned_targets.extend(f.get('owned_targets',[]))
                owned_targets=sorted(set(owned_targets))
            if outcome=='uploaded' or owned_targets or any(f['path']==target and f['digest']==digest for old in history if old is not run and old.get('scope')==scope for f in old['files']):
                record={'path':target,'targets':[path for _,path in b.routes(target)] if b.kind=='multi' else [target],'owned_targets':owned_targets,'digest':digest,'size':size,'slot':index,'direct':direct,'verification':receipt.get('method','sha256'),'verification_proof':receipt.copy(),'elapsed_seconds':round(time.monotonic()-started,2)};run['files'].append(record);run['files'].sort(key=lambda f:f.get('slot',0));checkpoint()
            if outcome=='uploaded':uploaded+=1
            else:skipped+=1
            # A same-name skip or unrelated identical file is never a deletion authorization.
            if clean_source and record is not None:
                if target_digest(b,target)!=digest:fail('目标校验失败，源文件保留')
                if not clean(record,sources,spool,direct):pending_cleanup=True
            run['spools'].pop(str(index),None);checkpoint()
        remove_spool(spool_path)
        slot_result('verified',('已上传 · '+{'size':'大小确认','provider_hash':'网盘哈希一致','sha256':'SHA-256校验'}[receipt.get('method','sha256')]) if outcome=='uploaded' else '已有相同内容，已校验',digest)
    try:
        j.get('_archive_guard',lambda:None)()
        hook('before_command')
        for index,(sources,target) in selected:
            check()
            current_item=sources[0]['path'] if len(sources)==1 else '合并 '+str(len(sources))+' 项'
            spool_path=None;last_stage=None
            direct=direct_file(sources,options,separate)
            if direct and excluded(sources[0]['path'],options.get('exclude',[])):
                skipped+=1;slot_result('skipped','排除规则');continue
            for item in sources:
                routes=b.routes(target) if b.kind=='multi' else [(b,target)]
                if any(manager.same(a,dest,{**j['a'],'path':item['path']},{**j['b'],'path':path}) for dest,path in routes):fail('压缩源与目标重叠')
            j.get('_archive_guard',lambda:None)()
            try:
                if retry:
                    completed=next((f for f in run['files'] if f.get('slot')==index),None)
                    if completed:
                        if not clean_source:fail('此项已存在成功备份记录，请使用恢复或副本修复')
                        target=completed['path']
                        if not existing(b,target):fail('已上传的备份不存在，禁止继续源端清理；请核对备份副本')
                    else:
                        # A historical overwrite policy must not replace a newer
                        # backup or an already committed partial multi-target copy.
                        routes=b.routes(target) if b.kind=='multi' else [(b,target)]
                        if any(existing(dest,path) for dest,path in routes):
                            extension=Path(target).suffix if direct else suffix
                            stem=target[:-len(extension)] if extension else target
                            target=stem+'-retry-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+extension
                        # No byte-offset resume or persisted spool, even for old runs.
                        if str(index) in run.get('spools',{}):
                            remove_spool(spool_location(manager,j,run,index));run['spools'].pop(str(index),None)
                        slots[str(index)].pop('digest',None)
                process_item(sources,target,direct)
            except Exception as exc:
                check()
                # A changed account, canceled task, ambiguous user command,
                # or source-cleanup failure must stop the entire operation.
                j.get('_archive_guard',lambda:None)()
                detail=core.safe_error(exc)
                slot_result('error',detail)
                if not separate or clean_source or any(v=='running' for v in run['hooks'].values()):raise
                if spool_path and str(index) not in run['spools']:
                    with contextlib.suppress(OSError):remove_spool(spool_path)
                failed.append((index,current_item,detail));prepared_dirs.clear()
                report('本项失败，继续下一项',force=True)
                if options.get('reconnect',True) and not getattr(exc,'no_upload_retry',False):
                    with contextlib.suppress(Exception):reconnect(a)
                    with contextlib.suppress(Exception):reconnect(b)
        if retry:
            check()
            if failed:fail(failed[0][2])
            if pending_cleanup:fail('备份已校验，等待源端延迟清理时间')
            hook('after_command')
            run['files'].sort(key=lambda f:f.get('slot',0))
            done=sum(v.get('state') in ('verified','uploaded') for v in slots.values())
            ignored=sum(v.get('state')=='skipped' for v in slots.values())
            errors=sum(v.get('state')=='error' for v in slots.values())
            warning_count=sum(bool(v.get('warning')) for v in slots.values())
            run.update(elapsed_seconds=round(original_elapsed+time.monotonic()-started,2),uploaded=done,skipped=ignored,failed=errors,warning_count=warning_count,
                source_removed=run.get('source_removed',0)+removed,source_retained=run.get('source_retained',0)+retained,
                complete=done+ignored==len(tasks) and not errors,config_key=config_signature)
            checkpoint()
            return {},[],uploaded,'第 '+str(index)+' 项重试完成；本轮已完成 '+str(done)+'/'+str(len(tasks))+' 项，失败 '+str(errors)+' 项'+('；'+str(warning_count)+' 项源文件变化警告' if warning_count else '')
        if failed:
            done=sum(v.get('state') in ('verified','uploaded') for v in slots.values())
            ignored=sum(v.get('state')=='skipped' for v in slots.values())
            run.update(elapsed_seconds=round(time.monotonic()-started,2),uploaded=uploaded,skipped=ignored,failed=len(failed),warning_count=sum(bool(v.get('warning')) for v in slots.values()));checkpoint()
            examples='；'.join(str(i)+'/'+str(len(tasks))+' '+p+'：'+err for i,p,err in failed[:3])
            fail('本轮 '+str(len(tasks))+' 项，已上传 '+str(done)+'，跳过 '+str(ignored)+'，失败 '+str(len(failed))+'；'+examples+'；可在备份历史查看各项错误，下次重新执行')
        check()
        if pending_cleanup:fail('备份已校验，等待源端延迟清理时间')
        hook('after_command')
        run['elapsed_seconds']=round(time.monotonic()-started,2);run['uploaded']=uploaded;run['skipped']=skipped;run['source_removed']=removed;run['source_retained']=retained
        run['complete']=True;run['failed']=0;run['warning_count']=sum(bool(v.get('warning')) for v in slots.values())
        if not run['files'] or (not uploaded and pending is None and not clean_source):history.remove(run)
        checkpoint()
        keep_count=options.get('keep_count',0);keep_days=options.get('keep_days',0)
        if run in history and run['files'] and not run.get('warning_count') and (keep_count or keep_days):
            protected={f['path'] for f in run['files']}
            complete=[x for x in history if x.get('complete') and x.get('scope')==scope]
            keep_ids={id(x) for x in complete[-keep_count:]} if keep_count else set()
            for old in history[:]:
                if old is run or not old.get('complete') or old.get('scope')!=scope:continue
                old_parents={f['path'].rpartition('/')[0] for f in old['files']}
                if not ((keep_count and id(old) not in keep_ids) or (keep_days and old['time']<time.time()-keep_days*86400)):continue
                for f in old['files'][:]:
                    if f['path'] in protected or any(f['path']==n['path'] for newer in history[history.index(old)+1:] if newer.get('scope')==scope for n in newer['files']):
                        old['files'].remove(f);continue
                    check()
                    try:
                        if delete_owned(b,f['path'],f['digest'],f.get('owned_targets')):old['files'].remove(f)
                        else:core.LOG.warning('备份保留：目标内容已变化，跳过清理 %s',f['path'])
                    except Exception as exc:core.LOG.warning('备份保留清理失败：%s',core.safe_error(exc))
                if not old['files']:
                    if options.get('clean_empty_dirs',True) and separate and old.get('stamp'):
                        for parent in old_parents:
                            if parent!=u.join(j['b']['path'],old['stamp']):continue
                            try:
                                if b.kind=='local':b.locate(parent).rmdir()
                                elif b.kind=='server' and b.remote.sftp:b.remote.remove_entry(parent,directory=True)
                                # WebDAV DELETE may recursively delete a concurrently added file; never use it on directories.
                            except Exception:pass
                    history.remove(old)
            checkpoint()
        verified=sum(v.get('state') in ('verified','uploaded') for v in slots.values())
        return {},[],uploaded,'压缩上传完成：已完成 '+str(verified)+'/'+str(len(tasks))+' 项，本次上传 '+str(uploaded)+' 个，跳过 '+str(skipped)+' 个'+('；'+str(run['warning_count'])+' 项源文件变化警告（本轮保留旧备份）' if run.get('warning_count') else '')+('；源文件已清理 '+str(removed)+' 个，未清理 '+str(retained)+' 个' if clean_source else '')
    except Exception as exc:
        if retry:
            run['failed']=sum(v.get('state')=='error' for v in slots.values())
            run['elapsed_seconds']=round(original_elapsed+time.monotonic()-started,2)
            run['complete']=False
        if spool_path and str(index) not in run.get('spools',{}):
            with contextlib.suppress(OSError):remove_spool(spool_path)
        if not run['files'] and run in history and not run.get('spools') and not run.get('deliveries') and not run.get('hooks') and not run.get('target_states') and not run.get('slot_results'):
            history.remove(run)
        checkpoint()
        try:
            if not any(v=='running' for v in run.get('hooks',{}).values()) and '等待源端延迟清理时间' not in str(exc) and '清理计划需要确认' not in str(exc):hook('failure_command')
        except Exception as hook_exc:core.LOG.warning('VPS 失败后命令未完成：%s',core.safe_error(hook_exc))
        fail('已上传 '+str(uploaded)+' 个；'+core.safe_error(exc))
    finally:
        with manager.lock:
            manager.jobs[j['id']].pop('archive_progress',None)

def check_bindings(a,b):
    """Pin native cloud accounts without any remote marker reads."""
    targets=[dest for dest,_ in b.targets] if b.kind=='multi' else [b]
    seen=set()
    for storage in [a,*targets]:
        if storage.kind=='netdisk' and id(storage) not in seen:
            storage.check_binding();seen.add(id(storage))
