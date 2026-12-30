"""Authenticated, read-only media response from an existing saved storage scope."""
from contextlib import contextmanager
from collections import deque
import threading
import time
from pathlib import PurePosixPath
import re
from urllib.parse import parse_qs
import main as core
import storage_manager as sm
import webdav_read

NETDISK_RANGE_WINDOW=32*1024**2
VIDEO_CONTAINERS={'matroska':'video/x-matroska','webm':'video/webm','mov':'video/mp4','mpegts':'video/mp2t'}

TYPES = {
    'mp4':'video/mp4','m4v':'video/mp4','webm':'video/webm','ogv':'video/ogg',
    'mov':'video/quicktime','mkv':'video/x-matroska','avi':'video/x-msvideo',
    'mpeg':'video/mpeg','mpg':'video/mpeg','ts':'video/mp2t','flv':'video/x-flv','wmv':'video/x-ms-wmv',
    'm2ts':'video/mp2t','mts':'video/mp2t','3gp':'video/3gpp','3g2':'video/3gpp2','asf':'video/x-ms-asf','vob':'video/mpeg','rm':'application/vnd.rn-realmedia','rmvb':'application/vnd.rn-realmedia','f4v':'video/mp4','mpe':'video/mpeg',
    'mp3':'audio/mpeg','m4a':'audio/mp4','aac':'audio/aac','wav':'audio/wav',
    'ogg':'audio/ogg','opus':'audio/ogg','flac':'audio/flac','wma':'audio/x-ms-wma',
    'aif':'audio/aiff','aiff':'audio/aiff','ape':'audio/x-ape','alac':'audio/mp4','m4b':'audio/mp4','mka':'audio/x-matroska','ac3':'audio/ac3','dts':'audio/vnd.dts','amr':'audio/amr',
}


def request_args(query):
    values = parse_qs(query, keep_blank_values=True, max_num_fields=10)
    if set(values)-{'service','profile_id','owner','repo','branch','path','download','item_id','buffer_id','container'} or any(len(v)!=1 for v in values.values()):
        raise core.SyncError('媒体请求参数无效')
    obj = {k:v[0] for k,v in values.items()}
    if obj.get('service') not in ('webdav','github','server','netdisk') or obj.get('download','0') not in ('0','1'):
        raise core.SyncError('媒体请求参数无效')
    p = sm.path(obj.get('path',''))
    name = PurePosixPath(p).name
    kind = TYPES.get(PurePosixPath(p).suffix.lower().lstrip('.'))
    if not kind: raise core.SyncError('仅支持音频和视频文件预览')
    if 'container' in obj:
        if not kind.startswith('video/') or obj.get('container') not in VIDEO_CONTAINERS or obj.get('download')=='1':raise core.SyncError('视频容器参数无效')
        kind=VIDEO_CONTAINERS[obj['container']]
    if 'buffer_id' in obj and (not kind.startswith('video/') or obj.get('download')=='1' or not re.fullmatch(r'[0-9a-f]{32}',obj['buffer_id'])):raise core.SyncError('视频缓存标识无效')
    return obj,p,name,kind


def parse_range(value):
    if not value: return None
    m = re.fullmatch(r'bytes=(\d{0,20})-(\d{0,20})',value)
    if not m or not any(m.groups()): raise core.SyncError('仅支持单个字节范围请求')
    a,b=m.groups()
    return (int(a) if a else None,int(b) if b else None)


def bounds(r,total):
    if r is None: return None
    a,b=r
    if not total: return None
    if a is None:
        if not b: return None
        return max(0,total-b),total-1
    if a>=total or (b is not None and b<a): return None
    return a,min(total-1,b if b is not None else total-1)


def bytes_response(raw,r):
    total=len(raw)
    if r is None: return 200,total,None,(raw,)
    span=bounds(r,total)
    if span is None: return 416,0,f'bytes */{total}',()
    a,b=span
    return 206,b-a+1,f'bytes {a}-{b}/{total}',(memoryview(raw)[a:b+1],)


def file_response(f,total,r):
    span=bounds(r,total) if r is not None else (0,total-1)
    if span is None:return 416,0,f'bytes */{total}',(),True
    a,b=span;length=max(0,b-a+1)
    def chunks():
        f.seek(a);remaining=length
        while remaining:
            data=f.read(min(1024*1024,remaining))
            if not data:raise core.SyncError('媒体文件读取不完整')
            remaining-=len(data);yield data
    return 206 if r is not None else 200,length,f'bytes {a}-{b}/{total}' if r is not None else None,chunks(),True


def header_int(response,key):
    value=response.headers.get(key)
    if value is None: return None
    if not re.fullmatch(r'\d{1,20}',value): raise core.SyncError('媒体响应长度无效')
    return int(value)


@contextmanager
def netdisk_media(storage,path,r,head=False,expected=None,stop=lambda:False,item_id=None,verified_row=False):
    """Read only requested bytes from the native provider, no temp spool."""
    row=expected if verified_row and expected is not None else storage.entry(path,stop=stop)
    if not row or row['directory'] or type(row.get('size')) is not int or row['size']<0:
        raise core.SyncError('网盘媒体文件不存在或大小无效')
    if item_id is not None and row.get('id')!=item_id:raise core.SyncError('网盘文件已变化，请刷新文件列表')
    if expected is not None and not storage._same_row(row,expected):raise core.SyncError('网盘媒体文件已变化，请重新打开')
    total=row['size']
    span=bounds(r,total) if r is not None else (0,total-1)
    if span is None:
        yield (416,0,f'bytes */{total}',(),True);return
    a,b=span;count=max(0,b-a+1)
    if r is not None:
        # Avoid requesting several GB in a single upstream Range. Browser
        # clients can request the following contiguous range as needed.
        b=min(b,a+NETDISK_RANGE_WINDOW-1);count=b-a+1
    if head or not total:
        # HEAD answers from provider file metadata, not a multi-GB media body.
        yield (206 if r is not None else 200,count,f'bytes {a}-{b}/{total}' if r is not None else None,(),True);return
    range_header=f'bytes={a}-{b}' if r is not None else None
    with storage.client.open_download_response(row,range_header,stop=stop,**({'reuse_link':True} if getattr(storage,'media_transport',None) is not None else {})) as (response,_):
        status=response.status_code
        if status not in (200,206):raise core.SyncError(f'网盘媒体读取失败 HTTP {status}，请检查授权、权限或限速')
        mime=response.headers.get('Content-Type','').split(';')[0].strip().lower()
        if mime in ('text/html','application/xhtml+xml','application/json') or response.headers.get('Content-Encoding','identity').lower()!='identity':
            raise core.SyncError('网盘返回非媒体内容或压缩响应，请检查授权')
        length=header_int(response,'Content-Length')
        if status==206:
            match=re.fullmatch(r'bytes (\d{1,20})-(\d{1,20})/(\d{1,20})',response.headers.get('Content-Range',''))
            if r is None or not match:
                raise core.SyncError('网盘媒体字节范围与请求不一致')
            start,end,reported_total=map(int,match.groups())
            # Some cloud CDNs cap the size of each response. Pass the actual
            # valid sub-range through rather than claiming the entire request.
            if start!=a or not a<=end<=b or reported_total!=total or length not in (None,end-start+1):
                raise core.SyncError('网盘媒体字节范围与请求不一致')
            b=end;count=b-a+1
        elif length not in (None,total):
            raise core.SyncError('网盘媒体响应大小与文件不符')
        elif r is not None and a:
            # No downloading gigabytes from the beginning just to seek.
            # Show a clear failure if the provider does not support random access.
            raise core.SyncError('当前网盘下载地址未支持所请求的字节范围，请尝试兼容播放')
        def chunks():
            remaining=count
            for chunk in response.iter_content(128*1024):
                if stop():raise core.SyncError('网盘媒体读取已取消')
                if not chunk:continue
                if not remaining:break
                data=chunk[:remaining];remaining-=len(data);yield data
                if not remaining:return
            if remaining:raise core.SyncError('网盘媒体读取不完整')
        yield (206 if r is not None else 200,count,f'bytes {a}-{b}/{total}' if r is not None else None,chunks(),status==206 or response.headers.get('Accept-Ranges','').lower()=='bytes')

def ftp_media_row(remote,path):
    remote.verify(path)
    row=next((x for x in remote.list(path.rpartition('/')[0]) if x['path']==path),None)
    if not row or row['directory'] or type(row.get('size')) is not int or row['size']<0:
        raise core.SyncError('FTP 媒体文件大小或类型无效')
    return {'size':row['size'],'modified':row.get('modified')}


@contextmanager
def open_media(console,obj,path,range_value,frozen_cfg=None,head=False,expected=None,stop=lambda:False,internal_preview=False,require_range=False,media_transport=None,verified_row=False):
    r=parse_range(range_value)
    service=obj['service']; cfg=frozen_cfg if frozen_cfg is not None else sm.saved(console,obj,service)
    if service=='server' and frozen_cfg is not None and ((not internal_preview and not cfg.get('public_links')) or sm.saved(console,obj,service)!=cfg):raise core.SyncError('服务器外链播放授权已失效')
    if service=='netdisk' and frozen_cfg is not None:
        from netdisk_storage import revision
        current=sm.saved(console,obj,service)
        if revision(current)!=revision(frozen_cfg):raise core.SyncError('网盘播放授权已失效')
        cfg=current
    if service=='webdav' and frozen_cfg is not None and internal_preview and sm.saved(console,obj,service)!=cfg:raise core.SyncError('WebDAV 播放授权已失效')
    # Read-only request: do not hold the file write lock during playback.
    storage_ctx=(sm.manual_storage(console,service,cfg,max_bytes=float('inf')) if service=='netdisk' else sm.manual_storage(console,service,cfg,max_bytes=float('inf'),reading=True) if service=='server' and internal_preview and cfg.get('protocol') not in ('ftp','ftps') else sm.ManagedStorage(service,cfg,console.data,max_bytes=float('inf')))
    if service=='netdisk' and internal_preview and media_transport is not None:storage_ctx.media_transport=media_transport
    with storage_ctx as storage:
        # SFTP supports actual random access: do not download the entire video on every seek or HEAD.
        if service=='server' and (storage.remote.sftp or getattr(storage.remote,'smb',False)):
            remote=storage.remote;remote.verify(path)
            with remote.conn.open(remote.absolute(path),'rb') as f:
                attr=remote.conn.lstat(remote.absolute(path)) if getattr(remote,'smb',False) else f.stat();total=attr.st_size
                if internal_preview and expected is not None:
                    modified=attr.st_mtime
                    if getattr(remote,'smb',False) and isinstance(expected.get('modified'),str):
                        row=next((x for x in remote.list(path.rpartition('/')[0]) if x['path']==path),None)
                        modified=row.get('modified') if row else None
                    if total!=expected.get('size') or modified!=expected.get('modified'):raise core.SyncError('服务器媒体文件已变化，请重新打开')
                yield file_response(f,total,r)
            return
        if service=='server' and getattr(storage.remote,'ftp',False):
            remote=storage.remote;row=ftp_media_row(remote,path)
            total=row['size']
            if expected is not None and (total!=expected.get('size') or row.get('modified')!=expected.get('modified')):
                raise core.SyncError('FTP 媒体文件已变化，请重新打开')
            span=bounds(r,total) if r is not None else (0,total-1)
            if span is None:
                yield (416,0,f'bytes */{total}',(),True);return
            a,b=span;length=max(0,b-a+1);seekable=remote.conn.supports_restart()
            if require_range and not seekable:raise core.SyncError('FTP 服务不支持 REST 字节定位，请使用兼容播放或外部播放器')
            # Non-seekable FTP can still stream from byte zero without a
            # full temporary copy. Retain the old spool path only if a
            # nonzero browser range cannot be fulfilled through REST.
            if seekable or a==0:
                cr=f'bytes {a}-{b}/{total}' if r is not None else None
                if head or not length:
                    yield (206 if r is not None else 200,length,cr,(),seekable);return
                with remote.conn.media_range(remote.absolute(path),a,length,stop) as chunks:
                    yield (206 if r is not None else 200,length,cr,chunks,seekable)
                return
            # Reset the tested restart marker before a legacy full-file read.
        if service=='netdisk':
            with netdisk_media(storage,path,r,head=head,expected=expected,stop=stop,item_id=obj.get('item_id'),verified_row=bool(internal_preview and verified_row)) as result:yield result
            return
        if service in ('github','server'):
            payload=sm.download_payload(storage,path)
            try:
                total=payload.size
                span=bounds(r,total) if r is not None else (0,total-1)
                if span is None:
                    yield (416,0,f'bytes */{total}',(),True);return
                a,b=span
                length=max(0,b-a+1)
                def chunks():
                    payload.file.seek(a)
                    remaining=length
                    while remaining:
                        chunk=payload.file.read(min(1024*1024,remaining))
                        if not chunk:raise core.SyncError('媒体文件读取不完整')
                        remaining-=len(chunk);yield chunk
                yield (206 if r is not None else 200,length,f'bytes {a}-{b}/{total}' if r is not None else None,chunks(),True)
            finally:payload.close()
            return
        headers={'Accept-Encoding':'identity','Cache-Control':'no-cache'}
        if r is not None: headers['Range']=range_value
        with webdav_read.open_read(storage.client.session,core.source_url(cfg['url'],path),headers=headers,timeout=cfg['timeout'],verify=cfg['verify_ssl']) as response:
            status=response.status_code
            if status==416 and r is not None:
                cr=response.headers.get('Content-Range','')
                if not re.fullmatch(r'bytes \*/\d{1,20}',cr): raise core.SyncError('WebDAV 范围响应无效')
                yield (416,0,cr,(),True);return
            if status not in (200,206): raise core.SyncError(f'WebDAV 媒体读取失败 HTTP {status}')
            if response.headers.get('Content-Type','').split(';')[0].strip().lower() in ('text/html','application/xhtml+xml','application/json'):raise core.SyncError('WebDAV 返回登录页或错误信息，而非媒体文件，请核对存储授权')
            if response.headers.get('Content-Encoding','identity').lower()!='identity': raise core.SyncError('WebDAV 媒体响应使用了不支持的压缩方式')
            length=header_int(response,'Content-Length'); cr=None
            if status==206:
                cr=response.headers.get('Content-Range','')
                m=re.fullmatch(r'bytes (\d{1,20})-(\d{1,20})/(\d{1,20})',cr)
                if not m or r is None: raise core.SyncError('WebDAV 范围响应无效')
                a,b,total=map(int,m.groups())
                if bounds(r,total)!=(a,b) or length not in (None,b-a+1): raise core.SyncError('WebDAV 范围响应与请求不一致')
                length=b-a+1
                if expected is not None and total!=expected.get('size'):raise core.SyncError('WebDAV 媒体文件大小已变化')
            if require_range and r is not None and status!=206:raise core.SyncError('WebDAV 不支持原生字节范围读取')
            # Some WebDAV gateways ignore Range. Slice a known-length full response
            # instead of sending 200 to a player expecting random access.
            if status==200 and r is not None and length is not None:
                span=bounds(r,length)
                if span is None:yield (416,0,f'bytes */{length}',(),True);return
                a,b=span
                def sliced():
                    skip=a;remaining=b-a+1
                    for chunk in response.iter_content(64*1024):
                        if skip>=len(chunk):skip-=len(chunk);continue
                        chunk=chunk[skip:];skip=0
                        if remaining<=0:break
                        chunk=chunk[:remaining];remaining-=len(chunk)
                        if chunk:yield chunk
                        if not remaining:break
                yield (206,b-a+1,f'bytes {a}-{b}/{length}',sliced(),True);return
            yield (status,length,cr,response.iter_content(64*1024),status==206 or response.headers.get('Accept-Ranges','').lower()=='bytes')

# Per-playback relay read-ahead. The native element still handles the actual
# container / Range requests. Only read the currently requested range and
# never spool the movie or perform a second independent provider download.
# The byte budget approximates timeline seconds using average bitrate, minus
# the browser's reported forward buffer. Hard cap regardless of bitrate.
_READ_AHEAD_MAX=48*1024**2
_READ_AHEAD_SLOTS=threading.BoundedSemaphore(4)
_read_ahead_lock=threading.Lock()
_read_ahead_info={}

def update_buffer(owner,obj):
    ident=obj.get('id');duration=obj.get('duration');ahead=obj.get('ahead')
    if set(obj)!={'id','duration','ahead'} or not isinstance(ident,str) or not re.fullmatch(r'[0-9a-f]{32}',ident) or type(duration) not in (int,float) or type(ahead) not in (int,float) or not .01<=duration<=604800 or not 0<=ahead<=120:
        raise core.SyncError('视频缓存参数无效')
    with _read_ahead_lock:
        now=time.monotonic()
        for key,value in list(_read_ahead_info.items()):
            if now-value[2]>60:_read_ahead_info.pop(key,None)
        if len(_read_ahead_info)>=32 and (owner,ident) not in _read_ahead_info:
            _read_ahead_info.pop(min(_read_ahead_info,key=lambda k:_read_ahead_info[k][2]),None)
        _read_ahead_info[(owner,ident)]=(duration,ahead,now)
    return {'ok':True}

def read_ahead_budget(owner,ident,total):
    with _read_ahead_lock:info=_read_ahead_info.get((owner,ident))
    if not info or not total or time.monotonic()-info[2]>60:return 2*1024**2
    duration,ahead,_=info
    return max(0,int(min(_READ_AHEAD_MAX,total/duration*max(0,120-ahead))))

@contextmanager
def buffered_media(console,obj,path,range_value,owner,ident):
    # No prefetch for already staged GitHub/FTP payloads or concurrent excess
    # sessions. This is an optimization, never a prerequisite for playback.
    if obj['service']=='github' or obj['service']=='server' and sm.saved(console,obj,'server').get('protocol') not in ('sftp','smb') or not _READ_AHEAD_SLOTS.acquire(blocking=False):
        with open_media(console,obj,path,range_value) as result:yield result
        return
    condition=threading.Condition();stopped=threading.Event();queue=deque()
    state={'meta':None,'done':False,'error':None,'bytes':0}
    def cancel():return stopped.is_set() or console.stop.is_set()
    def produce():
        try:
            with open_media(console,obj,path,range_value,stop=cancel) as (status,length,cr,chunks,seekable):
                total=length
                if cr and '/' in cr:
                    suffix=cr.rsplit('/',1)[-1]
                    if suffix.isdigit():total=int(suffix)
                with condition:
                    state['meta']=(status,length,cr,seekable);condition.notify_all()
                for chunk in chunks:
                    if not chunk:continue
                    data=bytes(chunk)
                    with condition:
                        # Always allow one incoming chunk for forward progress.
                        # The producer then waits for consumption or a changed
                        # time budget, instead of fetching the whole file.
                        while not cancel() and state['bytes'] and state['bytes']+len(data)>read_ahead_budget(owner,ident,total):
                            condition.wait(.25)
                        if cancel():return
                        queue.append(data);state['bytes']+=len(data);condition.notify_all()
        except Exception as exc:
            with condition:state['error']=exc
        finally:
            with condition:state['done']=True;condition.notify_all()
            _READ_AHEAD_SLOTS.release()
    worker=threading.Thread(target=produce,daemon=True,name='media-read-ahead')
    try:worker.start()
    except Exception:
        _READ_AHEAD_SLOTS.release();raise
    try:
        with condition:
            while state['meta'] is None and not state['done'] and not cancel():condition.wait(.25)
            if state['meta'] is None:
                if state['error']:raise state['error']
                raise core.SyncError('媒体缓存读取已取消')
            status,length,cr,seekable=state['meta']
        def buffered_chunks():
            while not cancel():
                with condition:
                    while not queue and not state['done'] and not cancel():condition.wait(.25)
                    if cancel():return
                    if not queue:
                        if state['error']:raise state['error']
                        return
                    data=queue.popleft();state['bytes']-=len(data);condition.notify_all()
                yield data
        yield status,length,cr,buffered_chunks(),seekable
    finally:
        stopped.set()
        with condition:queue.clear();state['bytes']=0;condition.notify_all()
        # Upstream I/O may still be unwinding; its owning thread closes the
        # context and releases the slot, not the HTTP handler.
        worker.join(timeout=.1)

def detect_container(raw):
    # Only recognize positive, allowlisted signatures, not file names. EBML
    # DocType distinguishes Matroska from WebM without downloading the movie.
    if raw.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm' if b'webm' in raw[:4096].lower() and b'matroska' not in raw[:4096].lower() else 'matroska'
    if len(raw)>=12 and raw[4:8]==b'ftyp':return 'mov'
    # MPEG-TS packets may be 188, 192 (M2TS, 4-byte timestamp) or 204 bytes.
    for stride in (188,192,204):
        for offset in (0,4):
            if len(raw)>offset+stride*3 and all(raw[offset+i*stride]==0x47 for i in range(4)):return 'mpegts'
    return ''

def probe_container(console,scope,path):
    service=scope['service']
    if service=='github':return ''
    deadline=time.monotonic()+10
    stop=lambda:console.stop.is_set() or time.monotonic()>deadline
    with open_media(console,scope,path,'bytes=0-4095',stop=stop) as (_,_,_,chunks,_):
        data=bytearray()
        for chunk in chunks:
            data.extend(chunk[:4096-len(data)])
            if len(data)>=4096 or stop():break
    return detect_container(bytes(data))
