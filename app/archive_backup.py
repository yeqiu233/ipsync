"""Disk-backed full archives with native SSH tar, verified delivery and owned retention."""
import contextlib
import gzip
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
import time
import zipfile
from datetime import datetime
from pathlib import Path

import main as core
import storage_manager as sm

CHUNK = 1024 * 1024
GITHUB_LIMIT = 100 * 1024 * 1024

def fail(message):
    raise core.SyncError(message)

def digest_stream(stream):
    stream.seek(0)
    h=hashlib.sha256()
    while chunk:=stream.read(CHUNK): h.update(chunk)
    stream.seek(0)
    return h.hexdigest()

def size_of(stream):
    stream.seek(0,2); size=stream.tell(); stream.seek(0)
    return size

def stream_source(storage,p,write):
    if storage.kind=='local':
        path=storage.locate(p); before=path.stat()
        if not stat.S_ISREG(before.st_mode):fail('源不是普通文件')
        with path.open('rb') as f:
            while chunk:=f.read(CHUNK):write(chunk)
        after=path.stat()
        if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):fail('源文件在备份期间发生变化：'+p)
    else:
        sm.stream_file(storage,p,write, GITHUB_LIMIT if storage.kind=='github' else float('inf'))

def native_tar(storage,items,out,report):
    """Run tar on the pinned SSH host. Stream stdout, drain stderr, never invoke a local shell."""
    remote=storage.remote
    if not remote.sftp or remote.ssh is None:fail('原地压缩需要 SFTP/SSH')
    args=['tar','-czf','-']
    for item in items:
        p=item['path'];remote.verify(p,directory=item['directory'])
        absolute=remote.absolute(p)
        parent,_,base=absolute.rpartition('/')
        # -C and -T are positional GNU tar options. Prefix a filename with ./ so it is never an option.
        args.extend(['-C',parent or '/', './'+base])
    command=' '.join(shlex.quote(x) for x in args)
    # No remote temporary archive; disk spool is on the IP Sync host.
    channel=remote.ssh.get_transport().open_session(timeout=remote.cfg['timeout'])
    last=time.monotonic(); errors=bytearray(); total=0
    try:
        channel.exec_command(command)
        while True:
            moved=False
            if channel.recv_ready():
                chunk=channel.recv(CHUNK)
                if chunk:out.write(chunk);total+=len(chunk);report('VPS 原地压缩并传输',total,None);moved=True
            if channel.recv_stderr_ready():
                chunk=channel.recv_stderr(65536)
                if chunk:errors.extend(chunk[:max(0,8192-len(errors))]);moved=True
            if moved:last=time.monotonic()
            if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                code=channel.recv_exit_status()
                if code!=0:fail('VPS tar 压缩失败（退出码 '+str(code)+'）：'+errors.decode('utf-8','replace')[:500])
                break
            if time.monotonic()-last>max(300,remote.cfg['timeout']):fail('VPS 压缩/传输长时间无响应')
            if not moved:time.sleep(.05)
        if not total:fail('VPS 未返回压缩包')
    finally:channel.close()

def walk(storage,items):
    import unified_sync as u
    for item in items:
        root=item['path']; base=root.rsplit('/',1)[-1]
        e=u.entry(storage,root)
        if not e or bool(e['directory'])!=item['directory']:fail('源路径不存在或类型变化：'+root)
        stack=[(root,base,e)]
        while stack:
            p,member,e=stack.pop()
            yield p,member,e
            if e['directory']:
                rows=u.children(storage,p)
                for child in reversed(sorted(rows,key=lambda x:x['path'])):
                    q=sm.path(child['path'])
                    if q.rpartition('/')[0]!=p:fail('目录路径越界')
                    stack.append((q,member+'/'+q.rsplit('/',1)[-1],child))

def make_archive(storage,items,out,report):
    if storage.kind=='server' and storage.remote.sftp:
        native_tar(storage,items,out,report)
        return
    count=0;total=0
    if storage.kind=='server':
        # FTP has no SSH shell. Stage one file at a time on disk for TAR.GZ.
        with gzip.GzipFile(fileobj=out,mode='wb',mtime=0) as gz, tarfile.open(fileobj=gz,mode='w|') as archive:
            for p,name,e in walk(storage,items):
                info=tarfile.TarInfo(name);info.mode=0o755 if e['directory'] else 0o644
                if e['directory']:
                    info.type=tarfile.DIRTYPE;archive.addfile(info)
                else:
                    with tempfile.TemporaryFile() as temp:
                        stream_source(storage,p,temp.write);info.size=size_of(temp)
                        archive.addfile(info,temp);total+=info.size
                count+=1;report('流式压缩 · '+str(count)+' 项',total,None)
    else:
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as archive:
            for p,name,e in walk(storage,items):
                if storage.kind=='local':
                    info=zipfile.ZipInfo.from_file(storage.locate(p),name,strict_timestamps=False)
                    info.compress_type=zipfile.ZIP_DEFLATED
                else:
                    info=zipfile.ZipInfo(name+('/' if e['directory'] else ''));info.compress_type=zipfile.ZIP_DEFLATED
                if e['directory']:archive.writestr(info,b'')
                else:
                    with archive.open(info,'w',force_zip64=True) as dest:
                        def add(chunk):
                            nonlocal total
                            dest.write(chunk);total+=len(chunk);report('流式压缩 · '+str(count+1)+' 项',total,None)
                        stream_source(storage,p,add)
                count+=1
                report('流式压缩 · '+str(count)+' 项',total,None)

def existing(storage,p):
    import unified_sync as u
    if storage.kind=='github':return storage.read(p,True)[1] is not None
    if storage.kind=='server' and storage.remote.occupied(p):
        storage.remote.verify(p);return True
    e=u.entry(storage,p)
    if e and e['directory']:fail('目标路径是目录：'+p)
    return bool(e)

def target_digest(storage,p):
    h=hashlib.sha256();stream_source(storage,p,h.update);return h.hexdigest()

def dav_version(storage,p):
    c=storage.cfg
    with storage.client.session.head(core.source_url(c['url'],p),timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as r:
        tag=r.headers.get('ETag')
        if r.status_code!=200 or not isinstance(tag,str) or not re.fullmatch(r'"[^"\r\n]*"',tag):fail('WebDAV 未提供强 ETag，不能安全覆盖或删除')
        return tag

class ProgressReader:
    def __init__(self,stream,report,size):
        self.stream=stream;self.report=report;self.size=size
    def __getattr__(self,name):return getattr(self.stream,name)
    def read(self,n=-1):
        data=self.stream.read(n);self.report('正在上传',self.stream.tell(),self.size);return data

def upload(storage,p,stream,digest,policy,report):
    import unified_sync as u
    u.ensure_directory(storage,p.rpartition('/')[0])
    found=existing(storage,p)
    if found:
        actual=target_digest(storage,p)
        if actual==digest:return 'identical'
        if policy=='skip':return 'skipped'
        if policy!='overwrite':fail('目标压缩包已存在：'+p)
    else:actual=None
    size=size_of(stream);reader=ProgressReader(stream,report,size)
    if storage.kind=='local':
        target=storage.locate(p)
        fd,tmp=tempfile.mkstemp(prefix='.ipsync-archive-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb') as f:shutil.copyfileobj(reader,f,CHUNK);f.flush();os.fsync(f.fileno())
            if found:
                if target_digest(storage,p)!=actual:fail('目标在上传期间变化')
                os.replace(tmp,target)
            elif os.name=='nt':os.rename(tmp,target)
            else:os.link(tmp,target)
        finally:
            with contextlib.suppress(FileNotFoundError):os.unlink(tmp)
    elif storage.kind=='server':
        remote=storage.remote
        if found and not remote.sftp:fail('FTP/FTPS 不支持安全覆盖，请使用时间戳或跳过')
        tmp=u.join(p.rpartition('/')[0],'.ipsync-archive-'+secrets.token_hex(16))
        try:
            remote.stream_create(tmp,reader)
            if target_digest(storage,tmp)!=digest:fail('服务器临时压缩包校验失败')
            if found:
                if target_digest(storage,p)!=actual:fail('目标在上传期间变化')
                remote.conn.posix_rename(remote.absolute(tmp),remote.absolute(p))
            else:remote.rename_entry(tmp,p)
        finally:
            with contextlib.suppress(Exception):
                if remote.occupied(tmp):remote.remove_entry(tmp)
    elif storage.kind=='webdav':
        c=storage.cfg
        tag=dav_version(storage,p) if found else None
        if found and target_digest(storage,p)!=actual:fail('目标在上传期间变化')
        headers={'Content-Type':'application/octet-stream','Content-Length':str(size),**({'If-Match':tag} if found else {'If-None-Match':'*'})}
        with storage.client.session.put(core.source_url(c['url'],p),headers=headers,data=reader,timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as r:
            if r.status_code not in (200,201,204):fail('WebDAV 上传失败 HTTP '+str(r.status_code))
    else:
        if size>GITHUB_LIMIT:fail('GitHub 单文件最多 100 MiB，请选择 WebDAV、本地或 VPS')
        core.check_file_memory(size,multiplier=5)
        raw=stream.read();report('正在上传 GitHub',0,size)
        _,version=storage.read(p,True)
        if found and target_digest(storage,p)!=actual:fail('目标在上传期间变化')
        if not found and version is not None:fail('目标已出现')
        storage.apply(p,raw,version,create=not found)
    report('正在校验上传结果',0,size)
    if target_digest(storage,p)!=digest:fail('上传后 SHA-256 校验失败：'+p)
    report('上传校验完成',size,size)
    return 'uploaded'

def delete_owned(storage,p,digest):
    if not existing(storage,p):return True
    if storage.kind=='webdav':
        tag=dav_version(storage,p)
        if target_digest(storage,p)!=digest:return False
        storage.apply(p,None,tag,delete=True)
    elif storage.kind=='github':
        raw,version=storage.read(p)
        if hashlib.sha256(raw).hexdigest()!=digest:return False
        storage.apply(p,None,version,delete=True)
    else:
        if target_digest(storage,p)!=digest:return False
        if storage.kind=='local':storage.locate(p).unlink()
        else:storage.remote.remove_entry(p)
    return not existing(storage,p)

def cleanup_source(storage,sources,spool,report):
    """Only remove ordinary files represented by the verified archive. Keep directories.
    Never follow links, and never remove a changed or newly discovered source file.
    """
    if storage.kind!='server':fail('上传后清理目前仅支持 VPS 服务器源端')
    remote=storage.remote
    roots={item['path'].rsplit('/',1)[-1]:item for item in sources}
    removed=retained=0
    spool.seek(0)
    # Validate archive members and build a path/digest manifest before any deletion.
    files={};unsupported=set();seen=set()
    with tarfile.open(fileobj=spool,mode='r|gz') as archive:
        for member in archive:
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
            while chunk:=f.read(CHUNK):h.update(chunk)
            files[p]=h.hexdigest()
    # Do not follow symlinks/hardlinks; their source paths are left intact.
    retained+=len(unsupported)
    for p,digest in files.items():
        report('正在清理已备份源文件（已删除 '+str(removed)+'，保留 '+str(retained)+'）',0,None)
        try:
            if not remote.occupied(p):continue
            before=remote.entry_token(p)
            if target_digest(storage,p)!=digest or remote.entry_token(p)!=before:
                retained+=1;continue
            remote.remove_entry(p)
            removed+=1
        except Exception as exc:
            retained+=1
            core.LOG.warning('压缩上传：源文件未清理 %s：%s',p,core.safe_error(exc))
    return removed,retained

def storage_scope(storage):
    if storage.kind=='local':identity=[str(storage.root)]
    elif storage.kind=='server':identity=[storage.cfg.get(k) for k in ('protocol','host','port','username','root','fingerprint')]
    elif storage.kind=='github':identity=[storage.cfg.get(k) for k in ('owner','repo','branch')]
    else:identity=[storage.cfg.get('url'),sm.dav_account(storage)]
    return hashlib.sha256(json.dumps([storage.kind,identity],ensure_ascii=False).encode()).hexdigest()

def execute(manager,j,a,b):
    import unified_sync as u
    options=j.get('archive_options',{})
    policy=options.get('policy','legacy')
    clean_source=options.get('cleanup_source',False) is True
    if clean_source and a.kind!='server':fail('上传后清理目前仅支持 VPS 服务器源端')
    scope=storage_scope(b);source_scope=storage_scope(a)
    history=j.setdefault('archive_history',[])
    # Resume a partially completed run on the same source/destination and policy.
    pending=next((x for x in reversed(history) if not x.get('complete') and x.get('scope')==scope and x.get('source_scope')==source_scope and x.get('policy')==policy and x.get('stamp')),None)
    stamp=pending['stamp'] if pending else datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    bp=j['b']['path'];separate=j.get('archive_mode')=='separate'
    suffix='.tar.gz' if a.kind=='server' else '.zip'
    scheduled=pending['scheduled'] if pending else bool(j.get('_scheduled'))
    if policy=='timestamp' or (policy=='legacy' and scheduled):
        bp=u.join(bp,stamp) if separate else bp[:-len(suffix)]+'-'+stamp+suffix
    items=j.get('selections') or [{'path':j['a']['path'],'directory':j['directory']}]
    tasks=[([item],u.join(bp,item['path'].rsplit('/',1)[-1]+suffix)) for item in items] if separate else [(items,bp)]
    run=pending or {'time':int(time.time()),'files':[],'complete':False,'stamp':stamp,'scope':scope,'source_scope':source_scope,'policy':policy,'scheduled':scheduled}
    # Every successful output is checkpointed. Retention never enumerates or deletes unrelated files.
    if pending is None:history.append(run)
    last_report=0;last_stage=None;last_bytes=0;speed=0
    def report(stage,done=0,total=None,force=False):
        nonlocal last_report,last_stage,last_bytes,speed
        now=time.monotonic()
        if stage==last_stage and not force and now-last_report<.5:return
        speed=int(max(0,done-last_bytes)/max(.1,now-last_report)) if stage==last_stage else 0
        last_report=now;last_stage=stage;last_bytes=done
        msg=stage+' · '+str(index)+'/'+str(len(tasks))+' · '+format(done/1048576,'.2f')+' MiB'
        if total:msg+=' / '+format(total/1048576,'.2f')+' MiB'
        with manager.lock:
            live=manager.jobs.get(j['id'])
            if live is not None:
                live['message']=msg;live['archive_progress']={'stage':stage,'bytes':done,'total':total,'index':index,'count':len(tasks),'average_bps':speed}
    def checkpoint():
        with manager.lock:
            manager.jobs[j['id']]['archive_history']=history.copy()
            manager.persist()
    uploaded=skipped=removed=retained=0
    try:
        for index,(sources,target) in enumerate(tasks,1):
            for item in sources:
                if manager.same(a,b,{**j['a'],'path':item['path']},{**j['b'],'path':target}):fail('压缩源与目标重叠')
            report('准备压缩',force=True)
            completed=next((f for f in run['files'] if f.get('slot')==index),None)
            if completed:
                if existing(b,completed['path']) and target_digest(b,completed['path'])==completed['digest']:
                    if clean_source and not completed.get('source_cleanup_done'):
                        # Re-read the verified target archive for cleanup after interruption.
                        with tempfile.TemporaryFile() as previous:
                            stream_source(b,completed['path'],previous.write)
                            if digest_stream(previous)!=completed['digest']:fail('目标压缩包变化，源文件保留')
                            count,left=cleanup_source(a,sources,previous,report)
                        removed+=count;retained+=left;completed['source_cleanup_done']=True;checkpoint()
                    skipped+=1;continue
                # Do not overwrite a previously successful output that was externally changed.
                if existing(b,completed['path']):fail('已完成备份在续跑前被修改：'+completed['path'])
                run['files'].remove(completed);checkpoint()
            if clean_source:
                # A scheduled cleanup job may have consumed all selected files on its previous run.
                sources=[item for item in sources if a.remote.occupied(item['path'])]
                if not sources:skipped+=1;continue
                if not any(not e['directory'] for _,_,e in walk(a,sources)):
                    skipped+=1;continue
            with tempfile.TemporaryFile() as spool:
                for attempt in range(options.get('retries',2)+1):
                    try:
                        spool.seek(0);spool.truncate();make_archive(a,sources,spool,report);break
                    except Exception:
                        if attempt>=options.get('retries',2):raise
                        report('压缩失败，正在重试 '+str(attempt+1),force=True);time.sleep(min(8,2**attempt))
                size=size_of(spool);digest=digest_stream(spool)
                if options.get('skip_unchanged'):
                    prior=next((f for old in reversed(history) if old is not run and old.get('scope')==scope and old.get('source_scope')==source_scope and old.get('complete') for f in old['files'] if f.get('slot')==index and f.get('digest')==digest),None)
                    if prior and existing(b,prior['path']) and target_digest(b,prior['path'])==digest:
                        record=dict(prior);record['source_cleanup_done']=False;run['files'].append(record);checkpoint()
                        if clean_source:
                            if target_digest(b,prior['path'])!=digest:fail('目标校验失败，源文件保留')
                            count,left=cleanup_source(a,sources,spool,report);removed+=count;retained+=left;record['source_cleanup_done']=True;checkpoint()
                        skipped+=1;continue
                for attempt in range(options.get('retries',2)+1):
                    try:
                        spool.seek(0)
                        outcome=upload(b,target,spool,digest,policy,report)
                        break
                    except Exception:
                        if attempt>=options.get('retries',2):raise
                        report('上传失败，正在重试 '+str(attempt+1),force=True)
                        time.sleep(min(8,2**attempt))
                if outcome=='skipped':skipped+=1;continue
                # Identical pre-existing files are not claimed unless this task already owns them.
                record=None
                if outcome=='uploaded' or any(f['path']==target and f['digest']==digest for old in history if old is not run and old.get('scope')==scope for f in old['files']):
                    record={'path':target,'digest':digest,'size':size,'slot':index};run['files'].append(record);checkpoint()
                if outcome=='uploaded':uploaded+=1
                else:skipped+=1
                # A same-name skip or unrelated identical file is never a deletion authorization.
                if clean_source and record is not None:
                    if target_digest(b,target)!=digest:fail('目标校验失败，源文件保留')
                    count,left=cleanup_source(a,sources,spool,report);removed+=count;retained+=left;record['source_cleanup_done']=True;checkpoint()
        run['complete']=True
        if not run['files']:history.remove(run)
        checkpoint()
        keep_count=options.get('keep_count',0);keep_days=options.get('keep_days',0)
        if run['files'] and (keep_count or keep_days):
            protected={f['path'] for f in run['files']}
            complete=[x for x in history if x.get('complete') and x.get('scope')==scope]
            keep_ids={id(x) for x in complete[-keep_count:]} if keep_count else set()
            for old in history[:]:
                if old is run or not old.get('complete') or old.get('scope')!=scope:continue
                if not ((keep_count and id(old) not in keep_ids) or (keep_days and old['time']<time.time()-keep_days*86400)):continue
                for f in old['files'][:]:
                    if f['path'] in protected or any(f['path']==n['path'] for newer in history[history.index(old)+1:] if newer.get('scope')==scope for n in newer['files']):
                        old['files'].remove(f);continue
                    try:
                        if delete_owned(b,f['path'],f['digest']):old['files'].remove(f)
                        else:core.LOG.warning('备份保留：目标内容已变化，跳过清理 %s',f['path'])
                    except Exception as exc:core.LOG.warning('备份保留清理失败：%s',core.safe_error(exc))
                if not old['files']:history.remove(old)
            checkpoint()
        return {},[],uploaded,'压缩上传完成：上传 '+str(uploaded)+' 个，跳过 '+str(skipped)+' 个'+('；源文件已清理 '+str(removed)+' 个，未清理 '+str(retained)+' 个' if clean_source else '')
    except Exception as exc:
        if not run['files'] and run in history:history.remove(run)
        checkpoint()
        fail('已上传 '+str(uploaded)+' 个；'+core.safe_error(exc))
    finally:
        with manager.lock:
            manager.jobs[j['id']].pop('archive_progress',None)
