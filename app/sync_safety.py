"""Conservative namespace and root-identity checks for sync writes."""
import re
import unicodedata
import main as core

def portable_key(path):
    parts=path.split('/') if path else []
    for part in parts:
        stem=part.split('.',1)[0].rstrip(' ').upper()
        if (not part or part in ('.','..') or part.rstrip(' .')!=part
                or re.search(r'[<>:"\\|?*\x00-\x1f]',part)
                or stem in ('CON','PRN','AUX','NUL','CONIN$','CONOUT$')
                or re.fullmatch(r'(COM|LPT)[1-9¹²³]',stem)
                or len(part.encode('utf-16-le'))//2>255):
            raise core.SyncError('跨平台文件名不兼容：'+path)
    return '/'.join(unicodedata.normalize('NFC',p).casefold() for p in parts)

def validate_names(scans):
    seen={};types={}
    for files,dirs in scans:
        for paths,kind in ((files,'file'),(dirs,'directory')):
            for path in paths:
                key=portable_key(path)
                if key in seen and seen[key]!=path:
                    raise core.SyncError('跨平台文件名冲突：'+seen[key]+' / '+path)
                if key in types and types[key]!=kind:
                    raise core.SyncError('文件与目录路径冲突：'+path)
                seen[key]=path;types[key]=kind

def identities(stores,peers,directory):
    out={}
    for i,(storage,ep) in enumerate(zip(stores,peers)):
        if storage.kind=='netdisk':
            storage.check_binding()
            path=ep['path'] if directory else ep['path'].rpartition('/')[0]
            row=storage.entry(path)
            if row and row['directory']:out[str(i)]=['netdisk',row['id']]
            continue
        if storage.kind!='local':continue
        path=storage.locate(ep['path'])
        if not directory:path=path.parent
        if path.is_dir():
            st=path.stat()
            out[str(i)]=[st.st_dev,st.st_ino]
    return out

def check_roots(job,stores,peers):
    actual=identities(stores,peers,job['directory'])
    for key,value in job.get('root_identities',{}).items():
        if actual.get(key)!=value:
            raise core.SyncError('存储挂载或根目录标识变化，已停止同步，请恢复原挂载并核对路径，不要直接清空基线')
    return actual

def empty_sides(old,files,minimums=None):
    out=[]
    for i,scan in enumerate(files):
        before=sum(1 for v in old.values() if len(v)>i and v[i] is not None)
        if before>=(minimums[i] if minimums else 10) and not scan:out.append(chr(65+i))
    return out


def sentinel_path(job,ep):
    import unified_sync as u
    ident=job['id']
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',ident):raise core.SyncError('任务标识无效')
    root=ep['path'] if job['directory'] else ep['path'].rpartition('/')[0]
    return u.join(root,'.ipsync-sync-guard-'+ident)

def check_sentinels(job,stores,peers):
    import unified_stream as stream
    for i,(storage,ep) in enumerate(zip(stores,peers)):
        digest=job.get('sentinels',{}).get(str(i))
        if digest is None:continue
        path=sentinel_path(job,ep)
        e=stream.entry(storage,path)
        if not e or e['directory'] or e.get('size')!=64 or stream.current(storage,path,lambda:False)!=digest:
            raise core.SyncError('存储哨兵缺失或变化：'+chr(65+i)+' 端；请恢复原存储，不要重新初始化')

def guard(job,stores,peers):
    result=check_roots(job,stores,peers)
    check_sentinels(job,stores,peers)
    return result


def guard_callback(job,stores,peers):
    import threading
    lock=threading.Lock()
    def verify():
        with lock:
            if job.get('_stop',lambda:False)():raise core.SyncError('任务已暂停或取消')
            guard(job,stores,peers)
            if job.get('_stop',lambda:False)():raise core.SyncError('任务已暂停或取消')
    return verify
