"""Memory-bounded file synchronization with verified staged writes."""
import contextlib
import fnmatch
import hashlib
import json
import os
import queue
import threading
import re
import secrets
import shutil
import stat
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict, Counter
from datetime import datetime, timezone

import main as core
import archive_backup as backup
import storage_manager as sm
import sync_protection as protection
import sync_delta
import sync_safety

CHUNK=backup.CHUNK
MAX_ENTRIES=100000
RESERVE=128*CHUNK

def fail(msg):
    raise core.SyncError(msg)

def excluded(rel,patterns):
    if not rel:return False
    parts=rel.split('/')
    if any(p.casefold().startswith(('.ipsync-','ipsync-恢复-','ipsync-解压暂存-','ipsync-移动恢复-','ipsync-copy-temp-','ipsync-delete-temp-','ipsync-move-backup-')) for p in parts):return True
    for i in range(1,len(parts)+1):
        prefix='/'.join(parts[:i])
        if any(fnmatch.fnmatchcase(prefix,p.rstrip('/')) or fnmatch.fnmatchcase(parts[i-1],p.rstrip('/')) for p in patterns):return True
    return False

def entry(storage,p):
    import unified_sync as u
    if storage.kind=='local':
        q=storage.locate(p)
        if not q.exists():return None
        v=q.stat()
        if not (stat.S_ISREG(v.st_mode) or stat.S_ISDIR(v.st_mode)):fail('路径不是普通文件或目录')
        return {'path':p,'directory':stat.S_ISDIR(v.st_mode),'size':v.st_size,'modified':v.st_mtime_ns,'mode':v.st_mode&0o777}
    if storage.kind=='server' and storage.remote.sftp:
        import errno
        remote=storage.remote
        parent=p.rpartition('/')[0]
        # Every ancestor must be a real directory; never follow a symlink.
        current=''
        for name in parent.split('/') if parent else []:
            current=(current+'/' if current else '')+name
            try:v=remote.conn.lstat(remote.absolute(current))
            except OSError as exc:
                if exc.errno==errno.ENOENT:return None
                raise
            if not stat.S_ISDIR(v.st_mode):fail('路径祖先不是普通目录')
        try:v=remote.conn.lstat(remote.absolute(p))
        except OSError as exc:
            if exc.errno==errno.ENOENT:return None
            raise
        if not (stat.S_ISREG(v.st_mode) or stat.S_ISDIR(v.st_mode)):fail('禁止同步符号链接或特殊文件')
        return {'path':p,'directory':stat.S_ISDIR(v.st_mode),'size':v.st_size,'modified':v.st_mtime,'mode':v.st_mode&0o777}
    return u.entry(storage,p)

def token(storage,e):
    import unified_sync as u
    if e is None:return None
    return u.fingerprint(storage,e)

def stable(storage,e,seconds):
    if not seconds:return True
    value=e.get('modified')
    if isinstance(value,(int,float)):
        if storage.kind=='local':value/=1e9
    elif isinstance(value,str):
        try:
            if re.fullmatch(r'\d{14}(?:\.\d+)?',value):value=datetime.strptime(value[:14],'%Y%m%d%H%M%S').replace(tzinfo=timezone.utc).timestamp()
            elif storage.kind=='netdisk':
                stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
                value=stamp.timestamp()
            else:
                from email.utils import parsedate_to_datetime
                value=parsedate_to_datetime(value).timestamp()
        except (ValueError,TypeError,OverflowError):return True
    else:return True # unknown time: still check content and metadata across the read
    return time.time()-value>=seconds

def stream(storage,p,write,stop):
    before=entry(storage,p)
    if not before or before['directory']:fail('文件不存在或类型已变化：'+p)
    n=0
    def add(data):
        nonlocal n
        if stop():fail('服务正在停止')
        n+=len(data);write(data)
    if storage.kind=='netdisk':
        storage.stream_read(p,add,expected=before,stop=stop)
        return before
    if storage.kind=='server' and storage.remote.sftp:
        with storage.remote.conn.open(storage.remote.absolute(p),'rb') as f:
            if hasattr(f,'prefetch'):f.prefetch(file_size=before.get('size'),max_concurrent_requests=32)
            while chunk:=f.read(CHUNK):add(chunk)
    else:backup.stream_source(storage,p,add)
    after=entry(storage,p)
    if not after or after['directory'] or token(storage,before)!=token(storage,after) or (isinstance(before.get('size'),int) and n!=before['size']):
        fail('文件在读取期间发生变化：'+p)
    return after

def digest(storage,p,stop):
    if getattr(storage,'_sync_remote_hash',False) and storage.kind=='server' and storage.remote.sftp and (not hasattr(storage,'_workspace_hash_parents') or p.rpartition('/')[0] in storage._workspace_hash_parents or p in getattr(storage,'_workspace_hash_files',set())):
        e=entry(storage,p)
        if e and not e['directory'] and type(e.get('size')) is int and e['size']>=8*sync_delta.MIB:
            result=sync_delta.manifest(storage.remote,p,e['size'],0,stop)
            if result is not None:return result[0]
    h=hashlib.sha256()
    stream(storage,p,h.update,stop)
    return h.hexdigest()

# The metadata index is persisted by the scheduler. Revalidate identical
# cached paths in bounded rounds rather than reading an entire established
# tree at once. First runs, explicit full checks and unknown events remain full.
AUDIT_ITEMS=1024
AUDIT_BYTES=512*1024*1024

def audit_plan(job,caches,resolution=None):
    opts=protection.settings(job)
    due=time.time()-job.get('last_full',0)>=opts['full_seconds']
    events=job.get('_events',[])
    force=(not job.get('last_full') or job.get('_force_full') or resolution is not None or
           job.get('_delete_approval') or job.get('delete_guard') or any(rel is None for _,rel in events))
    if force:return True,set(),None,0
    if not due:return False,set(),None,0
    # Only continuous directory jobs can schedule the remaining audit work.
    if job['mode'] not in ('oneway','twoway') or not job['directory'] or not job.get('enabled',True) or job.get('_scheduled') or job.get('plan_source','legacy')!='legacy':
        return True,set(),None,0
    keys=sorted(set().union(*(cache.keys() for cache in caches)))
    if not keys:return True,set(),None,0
    cursor=job.get('audit_cursor')
    pending=[rel for rel in keys if cursor is None or rel>cursor]
    chosen=[];total=0
    for rel in pending:
        size=0
        for cache in caches:
            record=cache.get(rel)
            key=record[0] if isinstance(record,list) and len(record)==2 else None
            # stat and netdisk tokens include the byte size; unknown providers
            # still consume a count slot, and all actual reads stay cancellable.
            pos=1 if isinstance(key,list) and key and key[0]=='stat' else 2 if isinstance(key,list) and key and key[0]=='netdisk' else None
            if pos is not None and len(key)>pos and type(key[pos]) is int:
                size+=max(0,key[pos])
        if chosen and (len(chosen)>=AUDIT_ITEMS or total+size>AUDIT_BYTES):break
        chosen.append(rel);total+=size
    remaining=len(pending)-len(chosen)
    return False,set(chosen),chosen[-1] if remaining else None,remaining

def finish_audit(job,full,audit_paths,cursor,remaining,deferred):
    if full or audit_paths or job.get('audit_cursor') is not None:
        # Unstable paths stay deferred and get their normal short recheck;
        # they are not considered deleted and never block the whole cycle.
        job['audit_cursor']=cursor
        job['audit_remaining']=remaining
        if not remaining:job['last_full']=time.time()
    return ('；分批校验剩余 '+str(job.get('audit_remaining',0))+' 项' if job.get('audit_remaining') else '')

def scan_digest(storage,p,e,stop):
    # The provider already validates the listing entry against a fresh parent
    # listing and re-resolves the full path AFTER download. Avoid a third
    # redundant fresh lookup when the scan supplied that exact entry.
    if storage.kind=='netdisk' and e.get('path')==p:
        h=hashlib.sha256();storage.stream_read(p,h.update,expected=e,stop=stop);return h.hexdigest()
    # Optional remote hashing is accelerated when available. Confirm the
    # SSH-visible file matches SFTP at least once per bound connection.
    if storage.kind=='server' and storage.remote.sftp and not getattr(storage,'_sync_remote_hash',False):
        remote=storage.remote;size=e.get('size')
        if type(size) is int and size>=0 and getattr(remote,'_sync_scan_hash_verified',None) is not False:
            try:
                if not sync_delta.available(remote):remote._sync_scan_hash_verified=False
                elif getattr(remote,'_sync_scan_hash_verified',None) is None:
                    real=digest(storage,p,stop)
                    result=sync_delta.manifest(remote,p,size,0,stop)
                    remote._sync_scan_hash_verified=bool(result and result[0]==real)
                    return real
                elif size>=8*sync_delta.MIB:
                    result=sync_delta.manifest(remote,p,size,0,stop)
                    if result is not None and token(storage,e) is not None and token(storage,e)==token(storage,entry(storage,p)):
                        return result[0]
            except Exception:
                if stop():fail('同步已停止')
                remote._sync_scan_hash_verified=False
    return digest(storage,p,stop)

def scan_many(requests):
    # Requests sharing an authenticated storage/client stay strictly serial.
    # Distinct endpoints may be read in parallel (at most two sessions).
    if len(requests)<=1:return [snapshot(*args,**kwargs) for args,kwargs in requests]
    groups={}
    for i,(args,kwargs) in enumerate(requests):
        st=args[0];client=getattr(st,'client',None)
        remote=getattr(st,'remote',None)
        key=id(client if client is not None else getattr(remote,'conn',None) or st)
        groups.setdefault(key,[]).append((i,args,kwargs))
    result=[None]*len(requests);abort=threading.Event()
    def run(group):
        out=[]
        for i,args,kwargs in group:
            original_stop=args[8]
            wrapped=(*args[:8],lambda stop=original_stop:abort.is_set() or stop(),*args[9:])
            out.append((i,snapshot(*wrapped,**kwargs)))
        return out
    if len(groups)==1:
        for i,value in run(next(iter(groups.values()))):result[i]=value
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(run,g) for g in groups.values()]
            try:
                for future in as_completed(futures):
                    for i,value in future.result():result[i]=value
            except BaseException:
                abort.set()
                for future in futures:future.cancel()
                raise
    return result

def snapshot(storage,root,directory,allow_missing,cache,full,patterns,seconds,stop,dirty=(),audit_paths=()):
    import unified_sync as u
    files={};dirs=set();index={};deferred=set()
    def read(p,rel,e):
        if excluded(rel or p.rsplit('/',1)[-1],patterns):return
        if not stable(storage,e,seconds):
            deferred.add(rel);return
        key=token(storage,e);old=cache.get(rel)
        # Missing or invalid cloud mtime yields no cache key. With valid
        # metadata, scan incrementally; periodic full scans and write/delete
        # preflights independently verify the actual SHA-256 contents.
        if not full and rel not in dirty and rel not in audit_paths and key is not None and isinstance(old,list) and len(old)==2 and old[0]==key:
            h=old[1]
        else:h=scan_digest(storage,p,e,stop)
        files[rel]=h
        if key is not None:index[rel]=[key,h]
    root_entry=entry(storage,root)
    if not root_entry:
        if not allow_missing:fail('源文件或目录不存在')
        return files,dirs,index,deferred,False
    if root_entry['directory']!=directory:fail('同步路径类型错误')
    if not directory:
        read(root,'',root_entry);return files,dirs,index,deferred,True
    dirs.add('');todo=[''];count=0
    while todo:
        if stop():fail('服务正在停止')
        rel=todo.pop();parent=u.join(root,rel)
        for e in u.children(storage,parent):
            p=sm.path(e['path'])
            if p.rpartition('/')[0]!=parent:fail('目录返回越界路径')
            q=p[len(root)+1:] if root else p
            count+=1
            if count>MAX_ENTRIES:fail('单端扫描超过100000项，请拆分任务')
            if excluded(q,patterns):continue
            if e['directory']:
                if q in dirs:fail('目录条目重复')
                dirs.add(q);todo.append(q)
            else:
                if q in files:fail('文件条目重复')
                read(p,q,e)
    return files,dirs,index,deferred,True

def current(storage,p,stop):
    e=entry(storage,p)
    if e is None:return None
    if e['directory']:fail('目标是目录：'+p)
    return digest(storage,p,stop)

def expected(storage,p,h,stop):
    if current(storage,p,stop)!=h:fail('目标在同步过程中发生变化：'+p)

def metadata(source,p,target,q,enabled):
    if not enabled or source.kind not in ('local','server') or target.kind not in ('local','server'):return
    if source.kind=='server' and not source.remote.sftp:return
    if target.kind=='server' and not target.remote.sftp:return
    e=entry(source,p)
    if not e or e['directory']:return
    mode=e.get('mode');mtime=e.get('modified')
    if source.kind=='local' and isinstance(mtime,int):mtime=mtime/1e9
    if target.kind=='local':
        loc=target.locate(q)
        if isinstance(mode,int):os.chmod(loc,mode&0o777)
        if isinstance(mtime,(int,float)):os.utime(loc,(mtime,mtime))
    else:
        remote=target.remote;absolute=remote.absolute(q)
        if isinstance(mode,int):remote.conn.chmod(absolute,mode&0o777)
        if isinstance(mtime,(int,float)):remote.conn.utime(absolute,(int(mtime),int(mtime)))

def report(job,stage,path='',done=0,total=0):
    callback=job.get('_report')
    if callback:callback(stage,path,done,total)

def throttle(start,done,rate,stop):
    if not rate:return
    until=start+done/(rate*1024)
    while time.monotonic()<until:
        if stop():fail('服务正在停止')
        time.sleep(min(.2,max(0,until-time.monotonic())))

class SyncReader(backup.ProgressReader):
    def __init__(self,stream,job,path,size,stop):
        super().__init__(stream,lambda *args:None,size)
        self.job=job;self.path=path;self.stop=stop
        self.limit=protection.settings(job)['upload_kib']
    def read(self,n=-1):
        if self.stop():fail('服务正在停止')
        data=self.stream.read(n);self.sent+=len(data)
        throttle(self.started,self.sent,self.limit,self.stop)
        report(self.job,'正在写入',self.path,self.stream.tell(),self.size)
        return data

def delta_from_remote(source,p,target,q,h,previous,job,stop):
    """SFTP source -> local/SFTP existing target, without full-file network reads."""
    import unified_sync as u
    if source.kind!='server' or not source.remote.sftp or previous is None or target.kind not in ('local','server'):return False
    if target.kind=='server' and not target.remote.sftp:return False
    se,te=entry(source,p),entry(target,q)
    if not se or not te or se['directory'] or te['directory']:return False
    size,old_size=se.get('size'),te.get('size')
    if type(size) is not int or type(old_size) is not int or size<8*sync_delta.MIB:return False
    block=sync_delta.block_size(old_size,size)
    if block>16*sync_delta.MIB:return False
    if target.kind=='server' and not sync_delta.available(target.remote):return False
    info=sync_delta.manifest(source.remote,p,size,block,stop)
    if info is None:return False
    if info[0]!=h:fail('源文件已变化，请重新同步：'+p)
    opts=protection.settings(job)
    progress=lambda stage,done,total:report(job,stage,q,done,total)
    report(job,'正在准备增量暂存文件',q)
    if target.kind=='local':
        loc=target.locate(q)
        with local_stage(job,loc) as (tmp,out):
            hashes=sync_delta.local_stage(loc,out,old_size,previous,block,stop)
            sync_delta.patch_from_remote(source.remote,p,out,info[1],hashes,size,block,stop,progress,opts['download_kib'],opts['upload_kib'])
            os.fsync(out.fileno());out.seek(0)
            if backup.digest_stream(out)!=h:fail('块级暂存文件校验失败')
            out.close()
            before_write(job,stop)
            expected(source,p,h,stop);expected(target,q,previous,stop)
            os.replace(tmp,loc)
    else:
        remote=target.remote;tmp=u.join(q.rpartition('/')[0],'.ipsync-sync-'+secrets.token_hex(16)+'.delta')
        try:
            hashes=sync_delta.remote_stage(remote,q,tmp,old_size,previous,block,stop)
            with remote.conn.open(remote.absolute(tmp),'r+b') as out:
                sync_delta.patch_from_remote(source.remote,p,out,info[1],hashes,size,block,stop,progress,opts['download_kib'],opts['upload_kib'])
            actual=sync_delta.manifest(remote,tmp,size,0,stop)
            if actual is None or actual[0]!=h:fail('块级暂存文件校验失败')
            before_write(job,stop)
            expected(source,p,h,stop);expected(target,q,previous,stop)
            remote.conn.posix_rename(remote.absolute(tmp),remote.absolute(q))
        finally:
            with contextlib.suppress(Exception):
                if remote.occupied(tmp):remote.remove_entry(tmp)
    expected(target,q,h,stop)
    try:metadata(source,p,target,q,opts.get('permissions',False))
    except Exception as exc:core.LOG.warning('同步内容已校验，但文件权限或时间保留失败：%s',core.safe_error(exc))
    return True

@contextlib.contextmanager
def local_stage(job,loc):
    # Register only files actually created by this process, including their identity.
    fd,tmp=tempfile.mkstemp(prefix='.ipsync-sync-',suffix='.stage',dir=loc.parent)
    try:
        register=job.get('_register_stage')
        if register:register(tmp,os.fstat(fd))
        with os.fdopen(fd,'w+b') as out:
            fd=-1
            yield tmp,out
    finally:
        if fd!=-1:os.close(fd)
        try:os.unlink(tmp)
        except FileNotFoundError:pass
        forget=job.get('_forget_stage')
        if forget:forget(tmp)

def read_for_copy(source,p,h,job,write,stop):
    cached=job.get('_read_source')
    if cached:cached(source,p,h,write,stop)
    else:stream(source,p,write,stop)

def captured_digest(h,actual,job):
    if h is not None and actual!=h:fail('源文件已变化，请重新同步')
    capture=job.get('_capture_digest')
    if capture:capture(actual)
    return actual

def put_local(source,p,target,q,h,previous,job,stop):
    loc=target.locate(q);opts=protection.settings(job)
    # Stream directly into the destination filesystem's verified staging file,
    # avoiding a full controller spool + second copy.
    with local_stage(job,loc) as (tmp,out):
        checked=backup.CheckedSpool(out,RESERVE,loc.parent)
        hh=hashlib.sha256();started=time.monotonic()
        total=(entry(source,p) or {}).get('size') or 0
        def add(chunk):
            checked.write(chunk);hh.update(chunk)
            throttle(started,out.tell(),opts['download_kib'],stop)
            throttle(started,out.tell(),opts['upload_kib'],stop)
            report(job,'正在写入',q,out.tell(),total)
        read_for_copy(source,p,h,job,add,stop)
        h=captured_digest(h,hh.hexdigest(),job)
        out.flush();os.fsync(out.fileno())
        if backup.digest_stream(out)!=h:fail('本地暂存校验失败')
        # Windows cannot rename an open temporary file.
        out.close()
        before_write(job,stop);expected(target,q,previous,stop)
        if job.get('_capture_digest') and previous==h:return h
        if previous is None:
            if os.name=='nt':os.rename(tmp,loc)
            else:os.link(tmp,loc)
        else:os.replace(tmp,loc)
    expected(target,q,h,stop)
    try:metadata(source,p,target,q,opts.get('permissions',False))
    except Exception as exc:core.LOG.warning('同步内容已校验，但文件权限或时间保留失败：%s',core.safe_error(exc))
    return h

def cleanup_local_stages(manager,job,stores,peers):
    from pathlib import Path
    journal=getattr(manager,'journal',None)
    if not journal:return
    for raw,device,inode in journal.old_stages(job['id']):
        path=Path(raw)
        if not path.name.startswith('.ipsync-sync-') or not path.name.endswith('.stage'):continue
        for storage,ep in zip(stores,peers):
            if storage is None or storage.kind!='local':continue
            root=storage.locate(ep['path'])
            if not job['directory']:root=root.parent
            if not path.is_relative_to(root):continue
            try:
                loc=storage.locate(path.relative_to(storage.root).as_posix())
                st=loc.lstat()
                if not stat.S_ISREG(st.st_mode) or str(st.st_dev)!=device or str(st.st_ino)!=inode or time.time()-st.st_mtime<86400:continue
                loc.unlink();journal.forget_stage(raw)
            except FileNotFoundError:journal.forget_stage(raw)
            except OSError as exc:core.LOG.warning('同步暂存文件清理失败：%s',core.safe_error(exc))
            break

def before_write(job,stop):
    if stop():fail('同步已暂停或服务正在停止')
    guard=job.get('_guard')
    if guard:guard()
    disable=job.get('_disable_recovery')
    if disable:disable()

def direct_command(source,target,p,tmp):
    import shlex
    from server_storage import host_fingerprint
    host=target.cfg.get('host','');user=target.cfg.get('username','');port=target.cfg.get('port',22)
    src=source.absolute(p);dst=target.absolute(tmp)
    # SFTP batch syntax is deliberately restricted to plain ASCII paths.
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*',host) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',user):return None
    if not all(re.fullmatch(r'/[A-Za-z0-9_./-]+',x) for x in (src,dst)):return None
    if type(port) is not int or not 1<=port<=65535:return None
    key=target.ssh.get_transport().get_remote_server_key()
    if host_fingerprint(key)!=target.cfg.get('fingerprint'):fail('直连目标主机密钥不匹配')
    keytype=key.get_name();encoded=key.get_base64()
    if not re.fullmatch(r'[A-Za-z0-9@._+-]+',keytype) or not re.fullmatch(r'[A-Za-z0-9+/=]+',encoded):return None
    hostfield=host if port==22 else '['+host+']:'+str(port)
    known=hostfield+' '+keytype+' '+encoded
    args=['sftp','-F','/dev/null','-b','-','-P',str(port),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','GlobalKnownHostsFile=/dev/null','-o','CheckHostIP=no','-o','PasswordAuthentication=no','-o','KbdInteractiveAuthentication=no','-o','IdentityAgent=none','-o','IdentitiesOnly=yes','-o','ForwardAgent=no','-o','ClearAllForwardings=yes','-o','ConnectTimeout=10','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
    return 'umask 077; f=$(mktemp) || exit 1; trap \'rm -f "$f"\' EXIT; trap \'exit 1\' HUP INT TERM; printf \'%s\\n\' '+shlex.quote(known)+' > "$f" || exit 1; printf \'%s\\n\' '+shlex.quote('put '+src+' '+dst)+' | '+ ' '.join(shlex.quote(x) for x in args)+' -o UserKnownHostsFile="$f" '+shlex.quote(user+'@'+host)

def direct_copy(source,p,target,q,h,previous,job,stop):
    import unified_sync as u
    opts=protection.settings(job)
    if not opts.get('direct_transfer') or opts['upload_kib'] or opts['download_kib']:return False
    if source.kind!='server' or target.kind!='server' or not source.remote.sftp or not target.remote.sftp:return False
    sr,tr=source.remote,target.remote
    e=entry(source,p);size=(e or {}).get('size')
    if type(size) is not int or size<8*1024*1024:return False
    tmp=u.join(q.rpartition('/')[0],'.ipsync-sync-'+(secrets.token_hex(20)+'.part' if job.get('_capture_digest') else secrets.token_hex(16)+'.direct'))
    command=direct_command(sr,tr,p,tmp)
    if command is None:return False
    try:
        if not sync_delta.available(sr) or not sync_delta.available(tr):return False
    except Exception:
        if stop():raise
        return False
    expected(source,p,h,stop);expected(target,q,previous,stop)
    if entry(target,tmp):fail('直连暂存名称冲突')
    published=False
    try:
        report(job,'服务器直连传输',q,0,size)
        try:
            backup.ssh_command(sr,command,lambda _:None,timeout=300,hard_timeout=86400,stage='服务器直连',stop=stop)
        except Exception:
            if stop():raise
            # Failure before publication: normal relay can safely retry.
            return False
        info=sync_delta.manifest(tr,tmp,size,0,stop)
        if info is None or info[0]!=h:fail('直连暂存文件校验失败')
        before_write(job,stop);expected(source,p,h,stop);expected(target,q,previous,stop)
        if previous is None:tr.rename_entry(tmp,q)
        else:tr.conn.posix_rename(tr.absolute(tmp),tr.absolute(q))
        published=True
        expected(target,q,h,stop)
        report(job,'服务器直连校验完成',q,size,size)
        try:metadata(source,p,target,q,opts.get('permissions',False))
        except Exception as exc:core.LOG.warning('同步内容已校验，但文件权限或时间保留失败：%s',core.safe_error(exc))
        return True
    finally:
        if not published:
            with contextlib.suppress(Exception):
                if tr.occupied(tmp):tr.remove_entry(tmp)

def workspace_remote_hash(storage,stop,path=None):
    """Detect SSH hashing capability. For a writable destination prove the
    SFTP/SSH path mapping with an exclusive, random, short-lived marker before
    allowing the automatic server-side write or remote hash fast path."""
    if storage.kind!='server' or not storage.remote.sftp:return False
    remote=storage.remote
    try:ready=sync_delta.available(remote)
    except Exception:
        if stop():raise
        remote._ipsync_delta_ready=False
        return False
    if not ready or path is None:return ready
    parent=path.rpartition('/')[0]
    tested=getattr(storage,'_workspace_hash_tests',{})
    storage._workspace_hash_tests=tested
    if parent in tested:return tested[parent]
    import unified_sync as u
    probe=u.join(parent,'.ipsync-sync-'+secrets.token_hex(20)+'.part')
    raw=secrets.token_bytes(32);owned=False;valid=False
    try:
        if stop():fail('服务正在停止')
        remote.protect_namespace(probe);remote.verify(parent,directory=True)
        with remote.conn.open(remote.absolute(probe),'wx') as body:
            owned=True;body.write(raw)
        result=sync_delta.manifest(remote,probe,len(raw),0,stop)
        valid=result is not None and result[0]==hashlib.sha256(raw).hexdigest()
    except Exception:
        if stop():raise
    finally:
        if owned:
            # Removal is restricted to the exact exclusive marker. If cleanup
            # is not confirmed, fail rather than create repeated hidden files.
            remote.remove_entry(probe)
    tested[parent]=valid
    if valid:
        storage._workspace_hash_parents=getattr(storage,'_workspace_hash_parents',set())|{parent}
        storage._sync_remote_hash=True
    return valid

def workspace_direct_source(source,p,stop):
    """Bind the remote shell's content to the actual SFTP source before
    permitting an automatic direct transfer. This is read-only on the source."""
    e=entry(source,p);size=(e or {}).get('size')
    if type(size) is not int or size<8*sync_delta.MIB:return None
    parent=p.rpartition('/')[0]
    if parent in getattr(source,'_workspace_hash_parents',set()):
        return digest(source,p,stop)
    hh=hashlib.sha256();stream(source,p,hh.update,stop);h=hh.hexdigest()
    try:result=sync_delta.manifest(source.remote,p,size,0,stop)
    except Exception:
        if stop():raise
        return None
    if result is None or result[0]!=h:return None
    source._workspace_hash_parents=getattr(source,'_workspace_hash_parents',set())
    source._workspace_hash_files=getattr(source,'_workspace_hash_files',set())|{p}
    source._sync_remote_hash=True
    return h

def workspace_pipeline(source,p,target,q,h,job,stop):
    """Bounded simultaneous read/write to an exclusive temporary remote file.
    Only distinct adapters, new files, and safe no-overwrite publication.
    The source reader exits before the target is verified or published."""
    import unified_sync as u
    remote=target.remote
    tmp=u.join(q.rpartition('/')[0],'.ipsync-sync-'+secrets.token_hex(20)+'.part')
    if entry(target,tmp):fail('流式暂存名冲突')
    total=(entry(source,p) or {}).get('size')
    fifo=queue.Queue(maxsize=8);aborted=threading.Event();ended=object()
    failure=[];hh=hashlib.sha256();actual=[];written=0
    def stopped():return aborted.is_set() or stop()
    def send(data):
        while not stopped():
            try:fifo.put(data,timeout=.2);return
            except queue.Full:pass
        fail('任务已暂停或取消')
    def produce():
        try:
            def add(data):
                hh.update(data)
                for i in range(0,len(data),CHUNK):send(data[i:i+CHUNK])
            stream(source,p,add,stopped)
            actual.append(hh.hexdigest())
        except Exception as exc:failure.append(exc)
        finally:
            if not stopped():
                with contextlib.suppress(Exception):send(ended)
    class Reader:
        pending=b''
        done=False
        def read(self,n=CHUNK):
            nonlocal written
            if self.done:return b''
            while not self.pending:
                if stopped():fail('任务已暂停或取消')
                try:value=fifo.get(timeout=.2)
                except queue.Empty:continue
                if value is ended:
                    self.done=True
                    if failure:raise failure[0]
                    return b''
                self.pending=value
            data,self.pending=self.pending[:n],self.pending[n:]
            written+=len(data);report(job,'边读取边写入',q,written,total)
            return data
    before_write(job,stop);expected(target,q,None,stop)
    worker=threading.Thread(target=produce,name='workspace-relay',daemon=True)
    worker.start()
    owned=False
    try:
        # Obtain the exclusive handle ourselves so a failed upload can clean
        # only its own stage, without guessing ownership after a failed call.
        remote.protect_namespace(tmp);remote.verify(tmp.rpartition('/')[0],directory=True)
        reader=Reader()
        with remote.conn.open(remote.absolute(tmp),'wx') as out:
            owned=True
            if hasattr(out,'set_pipelined'):out.set_pipelined(True)
            while data:=reader.read(CHUNK):out.write(data)
        if not reader.done:fail('目标未完整读取流式文件')
        worker.join()
        if failure:raise failure[0]
        if not actual or type(total) is int and written!=total:fail('流式传输长度不一致')
        h=captured_digest(h,actual[0],job)
        report(job,'校验远程暂存文件',q,written,total)
        if digest(target,tmp,stop)!=h:fail('远程暂存文件校验失败')
        before_write(job,stop);expected(target,q,None,stop)
        remote.rename_entry(tmp,q);owned=False
        expected(target,q,h,stop)
        try:metadata(source,p,target,q,False)
        except Exception as exc:core.LOG.warning('文件已校验，但修改时间保留失败：%s',core.safe_error(exc))
        return h
    finally:
        aborted.set();worker.join()
        # An ambiguous create may have left a partial file. Do not remove an
        # unconfirmed object. A successfully created exclusive stage is ours.
        if owned:
            with contextlib.suppress(Exception):
                if remote.occupied(tmp):remote.remove_entry(tmp)

def workspace_put(source,p,target,q,*,previous=None,expected_digest=None,job,stop,capture=lambda h:None):
    """Single source read for ordinary copies; keep strong destination checks.
    Direct SFTP is attempted only with pre-existing key authentication and a
    pinned destination host key. No passwords or agent keys are forwarded."""
    def record(h):
        if expected_digest is not None and h!=expected_digest:fail('源文件已变化，禁止续传原任务')
        capture(h)
    job={**job,'_capture_digest':record}
    e=entry(source,p);size=(e or {}).get('size')
    large=type(size) is int and size>=8*sync_delta.MIB
    sr=large and workspace_remote_hash(source,stop)
    tr=large and workspace_remote_hash(target,stop,q)
    options=job.get('sync_options',{})
    if sr and tr and source is target and previous is None:
        # The same pinned SFTP namespace can copy bytes locally on its host.
        e=entry(source,p);size=(e or {}).get('size')
        if type(size) is int and 8*sync_delta.MIB<=size<=8*sync_delta.MIB*sync_delta.MAX_BLOCKS:
            h=workspace_direct_source(source,p,stop)
            if h is None:return put(source,p,target,q,None,previous,job,stop)
            record(h)
            import unified_sync as u
            u.ensure_directory(target,q.rpartition('/')[0]);before_write(job,stop);expected(target,q,None,stop)
            tmp=u.join(q.rpartition('/')[0],'.ipsync-sync-'+secrets.token_hex(20)+'.part')
            report(job,'服务器内部复制',q,0,size)
            ready=False
            try:
                sync_delta.remote_stage(source.remote,p,tmp,size,h,8*sync_delta.MIB,stop);ready=True
                expected(target,tmp,h,stop);before_write(job,stop);expected(target,q,None,stop)
                target.remote.rename_entry(tmp,q);ready=False
                expected(target,q,h,stop)
                try:metadata(source,p,target,q,False)
                except Exception as exc:core.LOG.warning('文件已校验，但修改时间保留失败：%s',core.safe_error(exc))
                report(job,'服务器内部复制完成',q,size,size);return h
            except Exception:
                if ready or stop():raise
                # A failed exclusive remote command may have written data;
                # do not guess ownership or replay if its outcome is unclear.
                if entry(target,tmp) or entry(target,q):raise
                expected_digest=h
            finally:
                getattr(source,'_workspace_hash_files',set()).discard(p)
                if ready:
                    with contextlib.suppress(Exception):
                        if target.remote.occupied(tmp):target.remote.remove_entry(tmp)
    if sr and tr and source is not target and previous is None and not options.get('_workspace_direct_unavailable'):
        e=entry(source,p);size=(e or {}).get('size')
        if type(size) is int and size>=8*sync_delta.MIB:
            h=workspace_direct_source(source,p,stop)
            if h is None:
                options['_workspace_direct_unavailable']=True
                return put(source,p,target,q,None,previous,job,stop)
            record(h)
            direct_job={**job,'sync_options':{**options,'direct_transfer':True}}
            try:
                if direct_copy(source,p,target,q,h,None,direct_job,stop):return h
            finally:getattr(source,'_workspace_hash_files',set()).discard(p)
            options['_workspace_direct_unavailable']=True
            expected_digest=h
    # SFTP resumable single-file jobs keep the verified prefix and stable
    # digest-named .part; directory transfers and SMB can stream concurrently.
    if source is not target and target.kind=='server' and previous is None and (
            getattr(target.remote,'smb',False) or target.remote.sftp and not options.get('resume',True)):
        return workspace_pipeline(source,p,target,q,expected_digest,job,stop)
    return put(source,p,target,q,None,previous,job,stop)

def put(source,p,target,q,h,previous,job,stop):
    import unified_sync as u
    before_write(job,stop)
    opts=job.get('sync_options',{})
    if opts.get('block_delta',False) or opts.get('direct_transfer',False):
        for storage in (source,target):
            if storage.kind=='server':storage._sync_remote_hash=True
    u.ensure_directory(target,q.rpartition('/')[0])
    expected(target,q,previous,stop)
    if h is not None and opts.get('block_delta',False) and delta_from_remote(source,p,target,q,h,previous,job,stop):return
    if h is not None and opts.get('direct_transfer') and direct_copy(source,p,target,q,h,previous,job,stop):return
    if target.kind=='local':return put_local(source,p,target,q,h,previous,job,stop)
    with tempfile.SpooledTemporaryFile(max_size=1024*1024) as spool:
        checked=backup.CheckedSpool(spool,RESERVE)
        hh=hashlib.sha256()
        started=time.monotonic();total=(entry(source,p) or {}).get('size') or 0;rate=protection.settings(job)['download_kib']
        def add(chunk):
            checked.write(chunk);hh.update(chunk)
            throttle(started,spool.tell(),rate,stop)
            report(job,'正在读取',p,spool.tell(),total)
        read_for_copy(source,p,h,job,add,stop)
        h=captured_digest(h,hh.hexdigest(),job)
        if job.get('_capture_digest') and previous==h:
            expected(target,q,previous,stop);return h
        size=backup.size_of(spool);reader=SyncReader(spool,job,q,size,stop)
        if target.kind=='server':
            remote=target.remote
            used_delta=False
            if remote.sftp and previous is not None and opts.get('block_delta',False) and size>=8*1024*1024:
                old_entry=entry(target,q)
                old_size=(old_entry or {}).get('size')
                if type(old_size) is int:
                    tmp=u.join(q.rpartition('/')[0],'.ipsync-sync-'+secrets.token_hex(16)+'.delta')
                    try:
                        used_delta=sync_delta.upload(remote,q,tmp,spool,old_size,size,previous,stop,
                            lambda stage,done,total:report(job,stage,q,done,total),protection.settings(job)['upload_kib'])
                        if used_delta:
                            if digest(target,tmp,stop)!=h:fail('块级暂存内容校验失败')
                            before_write(job,stop)
                            expected(target,q,previous,stop)
                            remote.conn.posix_rename(remote.absolute(tmp),remote.absolute(q))
                    finally:
                        with contextlib.suppress(Exception):
                            if remote.occupied(tmp):remote.remove_entry(tmp)
                    spool.seek(0)
            if not used_delta:
                resume=remote.sftp and opts.get('resume',True)
                ident=hashlib.sha256(json.dumps([job['id'],q,h]).encode()).hexdigest()[:40] if resume else secrets.token_hex(16)
                tmp=u.join(q.rpartition('/')[0],'.ipsync-sync-'+ident+'.part')
                try:
                    if resume:backup.resume_sftp(remote,tmp,spool,reader,size,lambda *a:None)
                    else:remote.stream_create(tmp,reader)
                    if digest(target,tmp,stop)!=h:fail('远程暂存文件校验失败')
                    before_write(job,stop)
                    expected(target,q,previous,stop)
                    if previous is None:remote.rename_entry(tmp,q)
                    elif remote.sftp:remote.conn.posix_rename(remote.absolute(tmp),remote.absolute(q))
                    elif getattr(remote,'smb',False):remote.conn.replace(remote.absolute(tmp),remote.absolute(q))
                    else:remote.conn.rename(remote.absolute(tmp),remote.absolute(q))
                finally:
                    if not resume:
                        with contextlib.suppress(Exception):
                            if remote.occupied(tmp):remote.remove_entry(tmp)
        elif target.kind=='webdav':
            c=target.cfg
            version=backup.dav_version(target,q) if previous is not None else None
            expected(target,q,previous,stop)
            before_write(job,stop)
            headers={'Content-Type':'application/octet-stream','Content-Length':str(size)}
            headers.update({'If-Match':version} if version else {'If-None-Match':'*'})
            with target.client.session.put(core.source_url(c['url'],q),headers=headers,data=reader,timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as response:
                if response.status_code not in (200,201,204):fail('WebDAV 同步写入失败 HTTP '+str(response.status_code))
        elif target.kind=='netdisk':
            expected(target,q,previous,stop);before_write(job,stop)
            started=time.monotonic();rate=protection.settings(job)['upload_kib']
            def progress(n):
                throttle(started,n,rate,stop)
                report(job,'正在上传网盘',q,n,size)
            guard=lambda:before_write(job,stop)
            if previous is None:
                guard();target.stream_create(q,spool,size,stop=stop,progress=progress)
            else:
                target.stream_replace(q,spool,size,h,previous,stop=stop,progress=progress,guard=guard)
        else:
            if size>backup.GITHUB_LIMIT:fail('GitHub 单文件超过100 MiB')
            core.check_file_memory(size,multiplier=5)
            raw,version=target.read(q,True)
            if (core.digest(raw) if raw is not None else None)!=previous:fail('GitHub 目标已变化')
            before_write(job,stop)
            target.apply(q,spool.read(),version,create=raw is None)
        report(job,'正在校验',q,size,size)
        expected(target,q,h,stop)
        try:metadata(source,p,target,q,opts.get('permissions',False))
        except Exception as exc:core.LOG.warning('同步内容已校验，但文件权限或时间保留失败：%s',core.safe_error(exc))
    return h

def remove(storage,p,previous,stop):
    if stop():fail('同步已停止')
    if previous is None:return
    if storage.kind=='webdav':
        tag=backup.dav_version(storage,p)
        expected(storage,p,previous,stop)
        c=storage.cfg
        with storage.client.session.delete(core.source_url(c['url'],p),headers={'If-Match':tag},timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as r:
            if r.status_code not in (200,204):fail('WebDAV 删除失败')
    elif storage.kind=='github':
        raw,version=storage.read(p,True)
        if raw is None:return
        if core.digest(raw)!=previous:fail('删除前目标已变化')
        storage.apply(p,None,version,delete=True)
    elif storage.kind=='netdisk':
        # Only a positively identified ordinary file may be propagated.
        # Never use a recursive provider DELETE for an apparently empty folder.
        row=storage.entry(p,stop=stop)
        if not row or row['directory']:fail('删除前网盘项目已变化')
        expected(storage,p,previous,stop)
        storage.remove_entry(p,row['id'],expected=row)
    else:
        expected(storage,p,previous,stop)
        if storage.kind=='local':storage.locate(p).unlink()
        else:storage.remote.remove_entry(p)
    expected(storage,p,None,stop)

def remove_empty(storage,p):
    import unified_sync as u
    # WebDAV DELETE may recursively delete new children. Never use it here.
    if storage.kind=='local':
        loc=storage.locate(p)
        if loc.is_dir() and not any(loc.iterdir()):loc.rmdir();return True
    if storage.kind=='server' and storage.remote.sftp:
        if not u.children(storage,p):storage.remote.remove_entry(p,directory=True);return True
    return False

def base_direction(j,ah,bh,old,resolution=None):
    import unified_sync as u
    if j['mode']!='oneway':return u.choose(j['mode'],ah,bh,old,j['initial'],j['mirror'],resolution)
    policy=j.get('sync_options',{}).get('target_policy','protect')
    if policy=='ignore':return u.choose('oneway',ah,bh,old,j['initial'],j['mirror'],resolution)
    if ah==bh:return 'keep'
    if ah is None:
        if not j['mirror'] or old is None or old[0] is None:return 'keep'
        return 'delete-b' if bh==old[1] or resolution=='a' else 'conflict'
    if old is None or old[0] is None:
        if bh is None:return 'a'
        return 'a' if j['initial']=='a' or resolution=='a' else 'conflict'
    if resolution=='a':return 'a'
    if bh is None:return 'a' if policy in ('missing','repair') else 'conflict'
    if bh!=old[1] or old[0]!=old[1]:return 'a' if policy=='repair' else 'conflict'
    return 'a' if ah!=old[0] else 'conflict'

def direction_for(j,ah,bh,old,resolution=None):
    import unified_sync as u
    direction=base_direction(j,ah,bh,old,resolution)
    policy=protection.settings(j)['conflict_policy']
    if resolution is None and direction=='conflict' and old is not None and ah is not None and bh is not None and policy in ('a','b'):
        return policy
    return direction

def save_protection(manager,j,a,b,rel,ah,bh,direction,old,stop):
    import unified_sync as u
    opts=protection.settings(j)
    original=base_direction(j,ah,bh,old)
    if j['mode']=='oneway' and j.get('sync_options',{}).get('target_policy')=='repair' and direction=='a' and bh is not None:
        opts={**opts,'history':True};j={**j,'sync_options':{**j.get('sync_options',{}),'history':True}}
    requests=[]
    if (original=='conflict' or (old is None and ah is not None and bh is not None and ah!=bh)) and opts['conflict_copy']:
        requests.extend([('a',a,ah,'conflict'),('b',b,bh,'conflict')])
    if direction in ('a','b'):
        side='b' if direction=='a' else 'a'
        requests.append((side,b if side=='b' else a,bh if side=='b' else ah,'overwrite'))
    elif direction in ('delete-a','delete-b'):
        side=direction[-1]
        requests.append((side,a if side=='a' else b,ah if side=='a' else bh,'delete'))
    for side,storage,h,reason in requests:
        if h is None or not opts[{'overwrite':'history','delete':'recycle','conflict':'conflict_copy'}[reason]]:continue
        report(j,'正在保存保护副本',rel)
        protection.archive(manager.console.data,j,side,rel,reason,storage,u.join(j[side]['path'],rel),h,stop,stream)

def queue_event(job,path,state,error='',operation='copy'):
    journal=job.get('_journal')
    if journal:journal(path,operation,state,error)
    callback=job.get('_queue')
    if callback:callback(path,state,error)

def checkpoint(job,path,value):
    callback=job.get('_checkpoint')
    if callback:callback(path,value)

def retry_copy(source,p,target,q,h,previous,job,stop):
    """Retry a verified write, never overwrite a newly changed destination."""
    attempts=protection.settings(job)['file_retries']+1
    for attempt in range(attempts):
        if stop():fail('服务正在停止')
        if attempt:
            report(job,'文件重试 '+str(attempt),q)
            if stop():fail('服务正在停止')
            time.sleep(min(2,attempt*.25))
        try:
            if attempt:
                for storage in (source,target):
                    if storage.kind!='local':backup.reconnect(storage)
            if attempt:
                before_write(job,stop)
                expected(source,p,h,stop)
                actual=current(target,q,stop)
                if actual==h:return
                if actual!=previous:fail('目标在重试期间已变化：'+q)
            put(source,p,target,q,h,previous,job,stop)
            metric=job.get('_copy_metric')
            if metric:
                try:metric((entry(target,q) or {}).get('size') or 0)
                except Exception:pass
            return
        except Exception:
            if attempt+1==attempts or stop():raise

def move_supported(storage):
    return storage.kind=='local' or (storage.kind=='server' and (storage.remote.sftp or getattr(storage.remote,'smb',False)))

def move_pairs(j,af,bf,old,deferred):
    """Only unique, unchanged-content moves with a common baseline and an absent destination."""
    if not j['mirror'] or not j['directory'] or not protection.settings(j)['detect_moves']:return []
    pairs=[]
    for side,src,dst in [('a',af,bf),('b',bf,af)]:
        if side=='b' and j['mode']=='oneway':continue
        removed=defaultdict(list);added=defaultdict(list)
        src_counts=Counter(src.values());dst_counts=Counter(dst.values())
        for rel,before in old.items():
            h=before[0]
            if h is not None and before==[h,h] and rel not in src and dst.get(rel)==h and rel not in deferred:
                removed[h].append(rel)
        for rel,h in src.items():
            if rel not in old and rel not in dst and rel not in deferred:added[h].append(rel)
        for h,names in removed.items():
            if len(names)==len(added[h])==src_counts[h]==dst_counts[h]==1:
                pairs.append((side,names[0],added[h][0],h))
    # No ambiguity between the two directions.
    counts=Counter(rel for _,old_name,new_name,_ in pairs for rel in (old_name,new_name))
    return [x for x in pairs if counts[x[1]]==counts[x[2]]==1]

def native_move(storage,p,q,h,stop):
    import unified_sync as u
    expected(storage,p,h,stop);expected(storage,q,None,stop)
    u.ensure_directory(storage,q.rpartition('/')[0])
    if storage.kind=='local':
        old,new=storage.locate(p),storage.locate(q)
        # POSIX link refuses an occupied target. If interrupted, both names remain
        # recoverable; a later full scan re-evaluates them.
        if os.name=='nt':os.rename(old,new)
        else:
            try:os.link(old,new)
            except OSError as exc:
                import errno
                if exc.errno in (errno.EXDEV,errno.EOPNOTSUPP,errno.ENOSYS):return False
                raise
            expected(storage,q,h,stop);expected(storage,p,h,stop)
            old.unlink()
    else:storage.remote.rename_entry(p,q)
    expected(storage,q,h,stop);expected(storage,p,None,stop)
    return True

def targeted(manager,j,a,b):
    """Read only changed file paths for a pure event-triggered run."""
    import unified_sync as u
    # Mirror operations always preflight both directory indexes, even when triggered by one event.
    if j['mirror'] or j.get('_force_full') or j.get('_delete_approval') or j.get('delete_guard') or not j.get('_events_only') or not j.get('last_full') or time.time()-j['last_full']>=protection.settings(j)['full_seconds']:return None
    events=j.get('_events',[])
    if not events or any(rel is None for _,rel in events) or len(events)>128:return None
    opts=j.get('sync_options',{});patterns=opts.get('exclude',[])
    stop=j.get('_stop',manager.console.stop.is_set)
    ap,bp=j['a']['path'],j['b']['path']
    old=j.get('baseline',{});directories=j.get('dir_baseline',{})
    pending=[];namespace_cache={}
    for rel in sorted({rel for _,rel in events}):
        if j['directory']:
            rel=sm.path(rel)
            if rel in directories or any(k.startswith(rel+'/') for k in old):return None
        pa,pb=u.join(ap,rel),u.join(bp,rel)
        if excluded(rel or ap.rsplit('/',1)[-1],patterns) or (not j['directory'] and excluded(bp.rsplit('/',1)[-1],patterns)):continue
        if j['directory']:
            for storage,p in ((a,pa),(b,pb)):
                parent=entry(storage,p.rpartition('/')[0])
                if not parent or not parent['directory']:return None
        ea,eb=entry(a,pa),entry(b,pb)
        if (ea and ea['directory']) or (eb and eb['directory']):return None
        if j['mode']=='twoway':
            # Native endpoints support safe file-level event reads, including
            # an addition in an already-existing directory. Missing previously
            # synced files, directory changes and uncertain namespaces still
            # require a complete metadata scan and all deletion protections.
            if not all(st.kind=='local' or st.kind=='server' and st.remote.sftp for st in (a,b)):return None
            if rel in old:
                if not all(old[rel]) or not ea or not eb:return None
            elif bool(ea)==bool(eb):return None
        import sync_operations
        sync_operations.inspect_namespace(a,pa,namespace_cache);sync_operations.inspect_namespace(b,pb,namespace_cache)
        pending.append((rel,pa,pb,ea,eb))
    baseline=dict(old);j['_partial_baseline']=baseline
    ia=dict(j.get('index_a',{}));ib=dict(j.get('index_b',{}))
    conflicts=set(j.get('conflicts',[]));changed=0;deferred=0;errors=[]
    for rel,pa,pb,ea,eb in pending:
        if stop():fail('服务正在停止')
        if any(e and not stable(storage,e,opts.get('stable_seconds',2)) for storage,e in ((a,ea),(b,eb))):
            deferred+=1;continue
        ah=scan_digest(a,pa,ea,stop) if ea else None;bh=scan_digest(b,pb,eb,stop) if eb else None
        direction=direction_for(j,ah,bh,old.get(rel))
        save_protection(manager,j,a,b,rel,ah,bh,direction,old.get(rel),stop)
        if direction in ('a','b'):
            queue_event(j,rel,'running',operation=direction)
            try:
                if direction=='a':retry_copy(a,pa,b,pb,ah,bh,j,stop);bh=ah
                else:retry_copy(b,pb,a,pa,bh,ah,j,stop);ah=bh
                changed+=1;queue_event(j,rel,'success',operation=direction)
            except Exception as exc:
                error=core.safe_error(exc);errors.append((rel,error));queue_event(j,rel,'error',error,operation=direction);continue
        elif direction=='delete-a':
            if entry(b,pb):fail('删除来源已重新出现，请重试')
            remove(a,pa,ah,stop);ah=None;changed+=1
        elif direction=='delete-b':
            if entry(a,pa):fail('删除来源已重新出现，请重试')
            remove(b,pb,bh,stop);bh=None;changed+=1
        elif direction=='conflict':conflicts.add(rel or ap);continue
        conflicts.discard(rel or ap)
        if direction!='keep':ia.pop(rel,None);ib.pop(rel,None)
        else:
            for storage,p,e,h,index in ((a,pa,ea,ah,ia),(b,pb,eb,bh,ib)):
                key=token(storage,e)
                if h is not None and key is not None and token(storage,entry(storage,p))==key:index[rel]=[key,h]
                else:index.pop(rel,None)
        if ah is not None or bh is not None:baseline[rel]=[ah,bh]
        else:baseline.pop(rel,None)
        if direction!='keep':checkpoint(j,rel,baseline.get(rel))
    if errors:fail(str(len(errors))+' 个文件同步失败（其他已成功文件保留进度）：'+errors[0][0]+' · '+errors[0][1])
    j['index_a']=ia;j['index_b']=ib;j['_deferred']=deferred
    return baseline,sorted(conflicts),changed,'文件事件同步完成'+('；'+str(deferred)+' 个文件等待稳定' if deferred else '')

def transfer_batches(items,ia,ib,limit=8):
    buckets={'a':[],'b':[]};out=[]
    for item in items:
        rel,side,_,_=item
        rec=(ia if side=='a' else ib).get(rel)
        key=rec[0] if isinstance(rec,list) and len(rec)==2 else None
        small=isinstance(key,list) and len(key)>=3 and key[0]=='stat' and type(key[1]) is int and key[1]<=1024*1024
        if not small:
            out.append([item]);continue
        bucket=buckets[side];bucket.append(item)
        if len(bucket)>=limit:out.append(bucket[:]);bucket.clear()
    out.extend(bucket for bucket in buckets.values() if bucket)
    return out

# Poll the target at least once per two minutes (or the configured
# full-check interval, whichever is shorter). Only skip a read-only round
# when the complete source scan still matches an already reconciled baseline.
TARGET_POLL_MAX=120

def target_poll_can_wait(job,full,audit,dirty,resolution):
    return bool(job['mode']=='oneway' and job['directory'] and not job['mirror']
                and not full and not audit and not dirty and resolution is None
                and not job.get('_manual') and not job.get('_scheduled')
                and not job.get('_force_full') and not job.get('_delete_approval')
                and not job.get('delete_guard') and not job.get('conflicts')
                and job.get('last_target_scan',0)
                and 0<=time.time()-job['last_target_scan']<min(TARGET_POLL_MAX,protection.settings(job)['full_seconds']))

def source_matches_baseline(job,scan):
    files,dirs,index,deferred,exists=scan
    if not exists or deferred:return False
    old=job.get('baseline',{});prior=job.get('dir_baseline',{})
    # Require every source object to have an equal, previously observed
    # target. Never skip an outstanding conflict, repair or directory write.
    if any(v[0]!=v[1] for v in old.values() if v[0] is not None):return False
    if any(v[0] and not v[1] for v in prior.values()):return False
    return (files=={rel:v[0] for rel,v in old.items() if v[0] is not None}
            and dirs=={rel for rel,v in prior.items() if v[0]})

def execute(manager,j,a,b,resolution):
    import unified_sync as u
    if j.get('sync_options',{}).get('block_delta',False) or j.get('sync_options',{}).get('direct_transfer',False):
        for storage in (a,b):
            if storage.kind=='server':storage._sync_remote_hash=True
    if resolution is None and '_source_snapshot' not in j:
        result=targeted(manager,j,a,b)
        if result is not None:return result
    opts=j.get('sync_options',{});patterns=opts.get('exclude',[])
    stop=j.get('_stop',manager.console.stop.is_set)
    ap,bp=j['a']['path'],j['b']['path'];mode=j['mode'];directory=j['directory']
    events=j.get('_events',[])
    # Fan-out shares the source scan and audits the same batch on each
    # target. A target that missed a prior round must do its own full check.
    plan=j.get('_shared_audit')
    if plan is None:
        full,audit,cursor,remaining=audit_plan(j,[j.get('index_a',{}),j.get('index_b',{})],resolution)
    elif not j.get('last_full') or j.get('_force_full'):
        full,audit,cursor,remaining=True,set(),None,0
    else:full,audit,cursor,remaining=plan
    dirty={rel for _,rel in events if rel is not None}
    seconds=opts.get('stable_seconds',2)
    old=j.get('baseline',{})
    cached=j.get('_source_snapshot')
    req_a=((a,ap,directory,mode=='twoway' or bool(old) and not directory,j.get('index_a',{}),full,patterns,seconds,stop,dirty),{'audit_paths':audit})
    req_b=((b,bp,directory,True,j.get('index_b',{}),full,patterns,seconds,stop,dirty),{'audit_paths':audit})
    can_wait=target_poll_can_wait(j,full,audit,dirty,resolution)
    if cached is None and can_wait:
        report(j,'正在检查源端变化')
        cached=snapshot(*req_a[0],**req_a[1])
    if can_wait and cached is not None and source_matches_baseline(j,cached):
        sync_safety.validate_names([(set(cached[0]),cached[1])])
        if stop():fail('同步已停止')
        j['index_a']=dict(cached[2]);j['_deferred']=0
        return old,[],0,'源端无变化；目标端将在定期检查时复核'
    if cached is None:
        report(j,'正在扫描 A/B 端'+('（完整校验）' if full else '（分批校验）' if audit else '（增量）'))
        (af,ad,ia,da,ae),(bf,bd,ib,db,be)=scan_many([req_a,req_b])
    else:
        af,ad,ia,da,ae=cached;af=dict(af);ad=set(ad);ia=dict(ia);da=set(da)
        report(j,'正在扫描 B 端'+('（完整校验）' if full else '（分批校验）' if audit else '（增量）'))
        bf,bd,ib,db,be=snapshot(*req_b[0],**req_b[1])
    if mode=='oneway':j['last_target_scan']=time.time()
    if not ae and not be and not old:fail('两端均不存在')
    if (old or j.get('dir_baseline')) and directory and (not ae or not be):fail('同步根目录消失，已停止以避免批量误删')
    deferred=da|db
    if mode in ('twoway','oneway'):
        sync_safety.validate_names([(set(af)|da,ad),(set(bf)|db,bd)])
        if not directory:
            for path in (ap,bp):sync_safety.portable_key(path.rsplit('/',1)[-1])
    j['_deferred']=len(deferred)
    baseline={};conflicts=[];changed=0
    # Preflight all planned removals before making any changes.
    candidates=[];prior=j.get('dir_baseline',{});planned_dirs=set()
    for rel in sorted(set(af)|set(bf)|set(old)):
        if rel in deferred or excluded(rel or ap.rsplit('/',1)[-1],patterns) or (not directory and excluded(bp.rsplit('/',1)[-1],patterns)):continue
        direction=direction_for(j,af.get(rel),bf.get(rel),old.get(rel),resolution)
        if direction.startswith('delete-'):
            side=direction[-1];storage,root,files=(a,ap,af) if side=='a' else (b,bp,bf)
            e=entry(storage,u.join(root,rel));size=(e or {}).get('size')
            if not e or e['directory']:fail('删除候选已变化，请重新扫描')
            candidates.append(dict(side=side,path=rel,kind='file',digest=files.get(rel),size=size if type(size) is int and size>=0 else 0))
    if directory and j['mirror']:
        for rel in sorted(ad|bd):
            if not rel or excluded(rel,patterns) or prior.get(rel)!=[True,True]:continue
            left,right=rel in ad,rel in bd
            if left and not right and mode=='twoway':planned_dirs.add(('a',rel))
            if right and not left:planned_dirs.add(('b',rel))
        candidates.extend(dict(side=side,path=rel,kind='directory',digest=None,size=0) for side,rel in sorted(planned_dirs))
    totals={'a':sum(v[0] is not None for v in old.values())+sum(bool(v[0]) for v in prior.values()),'b':sum(v[1] is not None for v in old.values())+sum(bool(v[1]) for v in prior.values())}
    empty=sync_safety.empty_sides(old,[set(af)|da,set(bf)|db],[10 if st.kind=='local' else 1 for st in (a,b)]) if directory and j['mirror'] else []
    protection.check_deletions(j,candidates,totals,extra=['原有文件全部消失（'+','.join(empty)+'端）'] if empty else [])
    # Preserve verified progress even if a later unrelated transfer fails.
    partial=dict(old);j['_partial_baseline']=partial
    # Native rename is attempted only for mirror jobs; copy-only jobs preserve old names.
    moved=set()
    for side,old_name,new_name,h in move_pairs(j,af,bf,old,deferred):
        source,target,sroot,troot=(a,b,ap,bp) if side=='a' else (b,a,bp,ap)
        if not move_supported(target):continue
        if excluded(old_name,patterns) or excluded(new_name,patterns):continue
        expected(source,u.join(sroot,old_name),None,stop)
        expected(source,u.join(sroot,new_name),h,stop)
        # Preserve the previous name in recovery history, just as for deletion.
        if protection.settings(j)['recycle']:
            protection.archive(manager.console.data,j,'b' if side=='a' else 'a',old_name,'delete',target,u.join(troot,old_name),h,stop,stream)
        report(j,'正在重命名',new_name)
        queue_event(j,new_name,'running',operation='move-'+side)
        before_write(j,stop)
        if not native_move(target,u.join(troot,old_name),u.join(troot,new_name),h,stop):continue
        baseline[new_name]=[h,h];partial[new_name]=[h,h];partial.pop(old_name,None)
        moved.update((old_name,new_name));changed+=1
        for rel in (old_name,new_name):ia.pop(rel,None);ib.pop(rel,None)
        checkpoint(j,new_name,[h,h]);checkpoint(j,old_name,None)
        queue_event(j,new_name,'success',operation='move-'+side)
    # Parallelize independent non-conflicting writes. Protection copies and
    # parent folders are prepared serially; SFTP workers open independent sessions.
    workers=protection.settings(j)['file_workers'];parallel=[]
    if workers>1 and all(move_supported(x) for x in (a,b)):
        for rel in sorted(set(af)|set(bf)):
            if rel in moved or rel in deferred or excluded(rel or ap.rsplit('/',1)[-1],patterns) or (not directory and excluded(bp.rsplit('/',1)[-1],patterns)):continue
            ah,bh=af.get(rel),bf.get(rel)
            if (old.get(rel) is None and ah is not None and bh is not None) or base_direction(j,ah,bh,old.get(rel))=='conflict':continue
            direction=direction_for(j,ah,bh,old.get(rel),resolution)
            if direction=='a':parallel.append((rel,'a',ah,bh))
            elif direction=='b':parallel.append((rel,'b',bh,ah))
    errors=[]
    if parallel:
        for rel,side,h,previous in parallel:queue_event(j,rel,'waiting',operation=side)
        def transfer(batch):
            side=batch[0][1]
            source,target,sroot,troot=(a,b,ap,bp) if side=='a' else (b,a,bp,ap)
            results=[]
            try:
                with contextlib.ExitStack() as stack:
                    if source.kind!='local':source=stack.enter_context(manager.open(j[side],True))
                    if target.kind!='local':target=stack.enter_context(manager.open(j['b' if side=='a' else 'a'],True))
                    for rel,side,h,previous in batch:
                        queue_event(j,rel,'running',operation=side)
                        try:
                            retry_copy(source,u.join(sroot,rel),target,u.join(troot,rel),h,previous,j,stop)
                            checkpoint(j,rel,[h,h])
                            results.append((rel,side,h,None))
                        except Exception as exc:results.append((rel,side,h,core.safe_error(exc)))
            except Exception as exc:
                done={x[0] for x in results}
                results.extend((rel,side,h,core.safe_error(exc)) for rel,side,h,_ in batch if rel not in done)
            return results
        # Small files share one worker session per direction; large files remain
        # independent. Keep bounded batches to preserve cancellation and memory limits.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for offset in range(0,len(parallel),workers*8):
                if stop():fail('服务正在停止')
                ready=[]
                for item in parallel[offset:offset+workers*8]:
                    rel,side,h,previous=item;target,root=(b,bp) if side=='a' else (a,ap)
                    try:
                        save_protection(manager,j,a,b,rel,af.get(rel),bf.get(rel),side,old.get(rel),stop)
                        before_write(j,stop);u.ensure_directory(target,u.join(root,rel).rpartition('/')[0]);ready.append(item)
                    except Exception as exc:
                        error=core.safe_error(exc);errors.append((rel,error));moved.add(rel);queue_event(j,rel,'error',error,operation=side)
                for future in as_completed([pool.submit(transfer,x) for x in transfer_batches(ready,ia,ib)]):
                    for rel,side,h,error in future.result():
                        moved.add(rel)
                        if error:
                            errors.append((rel,error));queue_event(j,rel,'error',error,operation=side);continue
                        baseline[rel]=[h,h];partial[rel]=[h,h];ia.pop(rel,None);ib.pop(rel,None);changed+=1;queue_event(j,rel,'success',operation=side)
    # Defer both sides of a file that is still being written.
    def order(rel):
        direction=direction_for(j,af.get(rel),bf.get(rel),old.get(rel),resolution)
        return (direction.startswith('delete-'),rel)
    # Publish new/changed files before propagating removals (including renames).
    for rel in sorted(set(af)|set(bf)|set(old)|deferred,key=order):
        if rel in moved:continue
        if stop():fail('服务正在停止')
        if excluded(rel or ap.rsplit('/',1)[-1],patterns) or (not directory and excluded(bp.rsplit('/',1)[-1],patterns)):
            partial.pop(rel,None);ia.pop(rel,None);ib.pop(rel,None);continue
        if rel in deferred:
            if rel in old:baseline[rel]=old[rel]
            if rel in j.get('index_a',{}):ia[rel]=j['index_a'][rel]
            if rel in j.get('index_b',{}):ib[rel]=j['index_b'][rel]
            continue
        ah,bh=af.get(rel),bf.get(rel)
        direction=direction_for(j,ah,bh,old.get(rel),resolution)
        pa,pb=u.join(ap,rel),u.join(bp,rel)
        if errors and direction.startswith('delete-'):continue
        if direction in ('a','b'):
            queue_event(j,rel,'running',operation=direction)
            try:
                save_protection(manager,j,a,b,rel,ah,bh,direction,old.get(rel),stop)
                if direction=='a':retry_copy(a,pa,b,pb,ah,bh,j,stop);bh=ah;ib.pop(rel,None)
                else:retry_copy(b,pb,a,pa,bh,ah,j,stop);ah=bh;ia.pop(rel,None)
                changed+=1;queue_event(j,rel,'success',operation=direction)
            except Exception as exc:
                error=core.safe_error(exc);errors.append((rel,error));queue_event(j,rel,'error',error,operation=direction);continue
        else:save_protection(manager,j,a,b,rel,ah,bh,direction,old.get(rel),stop)
        if direction in ('delete-a','delete-b'):
            queue_event(j,rel,'running',operation=direction)
            try:
                before_write(j,stop)
                if direction=='delete-a':
                    if entry(b,pb):fail('删除来源已重新出现，请重试')
                    remove(a,pa,ah,stop);ah=None;ia.pop(rel,None)
                else:
                    if entry(a,pa):fail('删除来源已重新出现，请重试')
                    remove(b,pb,bh,stop);bh=None;ib.pop(rel,None)
                changed+=1;queue_event(j,rel,'success',operation=direction)
            except Exception as exc:
                queue_event(j,rel,'error',core.safe_error(exc),operation=direction);raise
        elif direction=='conflict':
            conflicts.append(rel or ap)
            if rel in old:baseline[rel]=old[rel]
            continue
        if ah is not None or bh is not None:baseline[rel]=[ah,bh];partial[rel]=[ah,bh]
        else:partial.pop(rel,None)
        if direction!='keep':checkpoint(j,rel,partial.get(rel))
    if errors:fail(str(len(errors))+' 个文件同步失败（其他已成功文件保留进度）：'+errors[0][0]+' · '+errors[0][1])
    if directory:
        if stop():fail('同步已停止')
        sync_safety.guard(j,[a,b],[j['a'],j['b']])
        prior=j.get('dir_baseline',{});blocked=set()
        # File writes may have created directories after the metadata scan.
        for rel in ad|bd|set(prior):
            if excluded(rel,patterns):continue
            for storage,root,dirs in ((a,ap,ad),(b,bp,bd)):
                if rel in dirs:continue
                if mode=='oneway' and not j['mirror'] and storage is a:continue
                e=entry(storage,u.join(root,rel))
                if e and e['directory']:dirs.add(rel)
                elif e:fail('目录与普通文件路径冲突：'+rel)
        for rel in sorted(ad|bd|set(prior),key=lambda x:(-x.count('/'),x)):
            if stop():fail('同步已停止')
            if not rel or excluded(rel,patterns):continue
            left,right=rel in ad,rel in bd
            if left==right:continue
            before=prior.get(rel)
            if j['mirror'] and before==[True,True] and (not left or mode=='twoway' and not right):
                if left and mode=='twoway':
                    if ('a',rel) not in planned_dirs or entry(b,u.join(bp,rel)):fail('目录删除计划已变化，请重新扫描')
                    before_write(j,stop)
                    if remove_empty(a,u.join(ap,rel)):ad.discard(rel);changed+=1
                    else:blocked.add(rel)
                if right and not left:
                    if ('b',rel) not in planned_dirs or entry(a,u.join(ap,rel)):fail('目录删除计划已变化，请重新扫描')
                    before_write(j,stop)
                    if remove_empty(b,u.join(bp,rel)):bd.discard(rel);changed+=1
                    else:blocked.add(rel)
        for rel in sorted(ad-bd,key=lambda x:(x.count('/'),x)):
            if stop():fail('同步已停止')
            if rel in blocked:continue
            before_write(j,stop);u.ensure_directory(b,u.join(bp,rel));bd.add(rel);changed+=1
        if mode=='twoway':
            for rel in sorted(bd-ad,key=lambda x:(x.count('/'),x)):
                if stop():fail('同步已停止')
                if rel in blocked:continue
                before_write(j,stop);u.ensure_directory(a,u.join(ap,rel));ad.add(rel);changed+=1
        j['dir_baseline']={rel:([True,True] if rel in blocked else [rel in ad,rel in bd]) for rel in ad|bd if not excluded(rel,patterns)}
    j['index_a']=ia;j['index_b']=ib
    audit_note=finish_audit(j,full,audit,cursor,remaining,deferred)
    return baseline,conflicts,changed,'本轮同步完成'+('；'+str(len(deferred))+' 个文件等待稳定' if deferred else '')+audit_note
