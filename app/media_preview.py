"""Authenticated, read-only media response from an existing saved storage scope."""
from contextlib import contextmanager
from pathlib import PurePosixPath
import re
from urllib.parse import parse_qs
import main as core
import storage_manager as sm
import webdav_read

TYPES = {
    'mp4':'video/mp4','m4v':'video/mp4','webm':'video/webm','ogv':'video/ogg',
    'mov':'video/quicktime','mkv':'video/x-matroska','avi':'video/x-msvideo',
    'mpeg':'video/mpeg','mpg':'video/mpeg','ts':'video/mp2t','flv':'video/x-flv','wmv':'video/x-ms-wmv',
    'm2ts':'video/mp2t','mts':'video/mp2t','3gp':'video/3gpp','3g2':'video/3gpp2','asf':'video/x-ms-asf','vob':'video/mpeg','rm':'application/vnd.rn-realmedia','rmvb':'application/vnd.rn-realmedia','f4v':'video/mp4','mpe':'video/mpeg',
    'mp3':'audio/mpeg','m4a':'audio/mp4','aac':'audio/aac','wav':'audio/wav',
    'ogg':'audio/ogg','opus':'audio/ogg','flac':'audio/flac','wma':'audio/x-ms-wma',
    'aif':'audio/aiff','aiff':'audio/aiff',
}


def request_args(query):
    values = parse_qs(query, keep_blank_values=True, max_num_fields=8)
    if set(values)-{'service','profile_id','owner','repo','branch','path','download'} or any(len(v)!=1 for v in values.values()):
        raise core.SyncError('媒体请求参数无效')
    obj = {k:v[0] for k,v in values.items()}
    if obj.get('service') not in ('webdav','github','server','netdisk') or obj.get('download','0') not in ('0','1'):
        raise core.SyncError('媒体请求参数无效')
    p = sm.path(obj.get('path',''))
    name = PurePosixPath(p).name
    kind = TYPES.get(PurePosixPath(p).suffix.lower().lstrip('.'))
    if not kind: raise core.SyncError('仅支持音频和视频文件预览')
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
    if not re.fullmatch(r'\d{1,20}',value): raise core.SyncError('WebDAV 媒体响应长度无效')
    return int(value)


@contextmanager
def open_media(console,obj,path,range_value,frozen_cfg=None):
    r=parse_range(range_value)
    service=obj['service']; cfg=frozen_cfg if frozen_cfg is not None else sm.saved(console,obj,service)
    if service=='server' and frozen_cfg is not None and (not cfg.get('public_links') or sm.saved(console,obj,service)!=cfg):raise core.SyncError('服务器外链播放授权已失效')
    if service=='netdisk' and frozen_cfg is not None:
        from netdisk_storage import revision
        current=sm.saved(console,obj,service)
        if revision(current)!=revision(frozen_cfg):raise core.SyncError('网盘播放授权已失效')
        cfg=current
    # Read-only request: do not hold the file write lock during playback.
    with (sm.manual_storage(console,service,cfg,max_bytes=float('inf')) if service=='netdisk' else sm.ManagedStorage(service,cfg,console.data,max_bytes=float('inf'))) as storage:
        # SFTP supports actual random access: do not download the entire video on every seek or HEAD.
        if service=='server' and storage.remote.sftp:
            remote=storage.remote;remote.verify(path)
            with remote.conn.open(remote.absolute(path),'rb') as f:
                total=f.stat().st_size
                yield file_response(f,total,r)
            return
        if service in ('github','server','netdisk'):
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
