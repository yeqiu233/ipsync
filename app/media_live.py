"""Live browser-compatible transcoding of a large native netdisk file.

FFmpeg only receives a private, per-reader loopback URL; the bridge resolves
the saved provider authorization, checks identity, and assembles capped HTTP
ranges. No account credential in argv or browser URLs; no whole movie spool.
"""
from contextlib import contextmanager,ExitStack
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
import struct
import subprocess
import threading
import time
import main as core
import media_preview as media


class RangeSource:
    """Private, bounded cache for one validated compatible-playback job.

    Keep opening/index bytes and recently read source ranges across decoder
    generations. Never share data or signed URLs between files or accounts.
    """
    LIMIT=48*1024**2
    PIN=2*1024**2
    def __init__(self,console,scope,path,cfg,row):
        self.console=console;self.scope=scope;self.path=path;self.cfg=cfg;self.row=row
        self.total=row['size'];self.lock=threading.RLock();self.validation=threading.Lock()
        self.recent=OrderedDict();self.pinned=OrderedDict();self.used=0;self.pinned_used=0
        self.idle=[];self.closed=False;self.checked=0
        self.cacheable=scope['service'] in ('netdisk','server')
    def check_binding(self):
        current=media.sm.saved(self.console,self.scope,self.scope['service'])
        if self.scope['service']=='netdisk':
            from netdisk_storage import revision
            same=revision(current)==revision(self.cfg)
        else:same=current==self.cfg
        if not same or self.closed:raise core.SyncError('媒体来源授权已变化，请重新打开')
    @contextmanager
    def transport(self):
        if self.scope['service']!='netdisk':yield None;return
        from netdisk_download import Transport
        with self.lock:
            if self.closed:raise core.SyncError('媒体缓存已关闭')
            item=self.idle.pop() if self.idle else Transport()
        try:yield item
        finally:
            with self.lock:
                if not self.closed and len(self.idle)<2:self.idle.append(item)
                else:item.close()
    def validate(self,stop):
        if not self.cacheable:return
        self.check_binding()
        with self.validation:
            if stop():raise core.SyncError('媒体读取已取消')
            if self.checked and time.monotonic()-self.checked<8:return
            with self.transport() as transport:
                with media.open_media(self.console,self.scope,self.path,None,frozen_cfg=self.cfg,head=True,expected=self.row,stop=stop,internal_preview=True,media_transport=transport):pass
            self.checked=time.monotonic()
    def get(self,pos,end):
        if not self.cacheable:return None
        with self.lock:
            for cache in (self.pinned,self.recent):
                for start in reversed(cache):
                    data=cache[start]
                    if start<=pos<start+len(data):
                        cache.move_to_end(start)
                        return data[pos-start:min(len(data),end-start+1)]
        return None
    def next_cached(self,pos,end):
        if not self.cacheable:return end
        with self.lock:
            next_pos=min((start for cache in (self.pinned,self.recent) for start in cache if pos<start<=end),default=end+1)
        return next_pos-1
    def put(self,pos,data):
        if not self.cacheable or not data:return
        data=bytes(data)
        # Header and tail/index reads survive sequential playback. The separate
        # LRU is capped independently to avoid retaining an entire movie.
        pinned=pos<self.PIN or pos+len(data)>self.total-self.PIN
        with self.lock:
            if self.closed:return
            cache=self.pinned if pinned else self.recent
            attr='pinned_used' if pinned else 'used';limit=2*self.PIN+2*1024**2 if pinned else self.LIMIT
            size=getattr(self,attr);prior=cache.pop(pos,None)
            if prior is not None:size-=len(prior)
            cache[pos]=data;size+=len(data)
            while size>limit and cache:
                _,old=cache.popitem(last=False);size-=len(old)
            setattr(self,attr,size)
    @contextmanager
    def read(self,start,end,stop):
        self.check_binding()
        self.validate(stop)
        with self.transport() as transport:
            with media.open_media(self.console,self.scope,self.path,f'bytes={start}-{end}',frozen_cfg=self.cfg,expected=self.row,stop=stop,internal_preview=True,require_range=self.scope['service']=='webdav' or self.scope['service']=='server' and self.cfg.get('protocol') in ('ftp','ftps'),media_transport=transport,verified_row=self.cacheable and self.scope['service']=='netdisk') as result:yield result
    def close(self):
        with self.lock:
            self.closed=True
            self.recent.clear();self.pinned.clear();self.used=self.pinned_used=0
            while self.idle:self.idle.pop().close()


@contextmanager
def source_bridge(console,scope,path,cfg,row,stop,source=None):
    total=row['size'];owned=source is None
    if owned:source=RangeSource(console,scope,path,cfg,row)
    token='/input/'+secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*_):pass
        def do_HEAD(self):self.serve(True)
        def do_GET(self):self.serve(False)
        def serve(self,head):
            # Bind only loopback and reject arbitrary paths/Host values.
            self.close_connection=True
            if self.path!=token or self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}' or stop():
                self.send_error(404);return
            started=False
            try:
                r=media.parse_range(self.headers.get('Range'))
                span=media.bounds(r,total) if r is not None else (0,total-1)
                if span is None:
                    self.send_response(416);self.send_header('Content-Range',f'bytes */{total}')
                    self.send_header('Content-Length','0');self.end_headers();return
                start,end=span;count=end-start+1
                def respond():
                    nonlocal started
                    self.send_response(206 if r is not None else 200)
                    self.send_header('Content-Length',str(count))
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Type','application/octet-stream')
                    if r is not None:self.send_header('Content-Range',f'bytes {start}-{end}/{total}')
                    self.send_header('Connection','close');self.end_headers();started=True
                source.check_binding();source.validate(stop)
                if head:respond();return
                pos=start
                while pos<=end and not stop():
                    cached=source.get(pos,end)
                    if cached is not None:
                        if not started:respond()
                        self.wfile.write(cached);pos+=len(cached);continue
                    stop_at=source.next_cached(pos,end)
                    # Stitch verified cloud ranges without re-fetching cached
                    # probes or truncating the request at a CDN's range cap.
                    with source.read(pos,stop_at,stop) as (status,length,cr,chunks,_):
                        if status!=206 or type(length) is not int or length<=0 or length>stop_at-pos+1 or cr!=f'bytes {pos}-{pos+length-1}/{total}':
                            raise core.SyncError('网盘媒体段读取不完整')
                        if not started:respond()
                        remaining=length
                        for chunk in chunks:
                            if stop():return
                            if len(chunk)>remaining:raise core.SyncError('网盘媒体段长度无效')
                            source.put(pos+length-remaining,chunk);self.wfile.write(chunk);remaining-=len(chunk)
                        if remaining:raise core.SyncError('网盘媒体段读取不完整')
                        pos+=length
            except (BrokenPipeError,ConnectionResetError):pass
            except Exception:
                if not started:self.send_error(502)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.daemon_threads=True
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:yield f'http://127.0.0.1:{server.server_port}'+token
    finally:
        server.shutdown();server.server_close();worker.join(timeout=2)
        if owned:source.close()


def has_mp4_payload(data):
    """Only publish a hardware attempt after an actual media payload exists."""
    pos=0
    while pos+8<=len(data):
        size,tag=struct.unpack_from('>I4s',data,pos);header=8
        if size==1:
            if pos+16>len(data):return False
            size=struct.unpack_from('>Q',data,pos+8)[0];header=16
        if tag==b'mdat':return len(data)>pos+header
        if size<header or pos+size>len(data):return False
        pos+=size
    return False


@contextmanager
def _ffmpeg_stream(cmd,cancel,hardware=False):
    stopped=threading.Event();ready=threading.Event()
    stop=lambda:stopped.is_set() or cancel()
    with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        started=time.monotonic()
        def kill():
            while not stopped.wait(.2):
                if cancel() or (not ready.is_set() and time.monotonic()-started>(30 if hardware else 120)):
                    try:proc.kill()
                    except OSError:pass
                    return
                if proc.poll() is not None:return
        watcher=threading.Thread(target=kill,daemon=True);watcher.start()
        try:
            def chunks():
                while not stop():
                    raw=proc.stdout.read1(64*1024)
                    if not raw:break
                    yield raw
                if not stop():
                    code=proc.wait()
                    if code:raise core.SyncError(f'流式兼容解码失败（FFmpeg 退出码 {code}），请检查文件编码或存储 Range 支持')
            iterator=iter(chunks());first=next(iterator,None)
            if not first:raise core.SyncError('流式兼容解码未返回媒体，请检查文件编码或存储 Range 支持')
            if hardware:
                initial=bytearray(first)
                while not has_mp4_payload(initial):
                    if len(initial)>4*1024**2:raise core.SyncError('硬件编码未返回有效片段')
                    block=next(iterator,None)
                    if not block:raise core.SyncError('硬件编码未返回有效片段')
                    initial.extend(block)
                first=bytes(initial)
            ready.set()
            def body():
                yield first
                yield from iterator
            yield body()
        finally:
            stopped.set()
            if proc.poll() is None:proc.kill()
            proc.wait();watcher.join(timeout=1)


@contextmanager
def transcode(console,scope,path,cfg,row,binary,fmt,cancel,audio=False,quality='720',codec='default',normalize='off',method='normal',track='0',start=0,source=None,on_encoder=lambda _:None):
    import media_hw
    # The forced demuxer excludes playlists and does not enable MOV external
    # data references. Only the private validated loopback range bridge is read.
    attempts=(*media_hw.candidates(binary,codec,cancel),None) if method not in ('fast','audio') and not audio else (None,)
    stopped=threading.Event();stop=lambda:stopped.is_set() or cancel()
    with source_bridge(console,scope,path,cfg,row,stop,source=source) as url:
        try:
            for hardware in attempts:
                if stop():raise core.SyncError('兼容播放已取消')
                cmd=[binary,'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','http,tcp','-rw_timeout','60000000']
                if fmt=='mpegts' or method=='fast':cmd+=['-probesize','2097152','-analyzeduration','2000000','-fflags','+genpts']
                if hardware:cmd+=['-hwaccel','auto']
                if start:
                    if method=='fast':cmd+=['-noaccurate_seek']
                    cmd+=['-ss',f'{start:.3f}']
                cmd+=['-f',fmt]
                if fmt=='mov':cmd+=['-enable_drefs','0']
                cmd+=['-i',url]
                if method=='audio':
                    from media_compat import audio_index
                    cmd+=['-map',f'0:a:{audio_index(track)}','-vn','-sn','-dn','-map_metadata','-1','-map_chapters','-1',
                          '-c:a','aac','-b:a','160k','-ac','2','-ar','48000','-movflags','+frag_keyframe+empty_moov+default_base_moof','-frag_duration','1000000','-f','mp4','-flush_packets','1','pipe:1']
                elif audio:
                    cmd+=['-map','0:a:0','-vn','-sn','-dn','-map_metadata','-1','-map_chapters','-1','-c:a','libopus','-b:a','160k','-ac','2','-f','ogg','-flush_packets','1','pipe:1']
                else:
                    from media_compat import video_args,fast_video_args
                    cmd+=(fast_video_args(streaming=True,track=track) if method=='fast' else video_args(quality,codec,normalize,streaming=True,track=track,hardware=hardware))+['pipe:1']
                with ExitStack() as stack:
                    try:chunks=stack.enter_context(_ffmpeg_stream(cmd,cancel,hardware=bool(hardware)))
                    except (core.SyncError,OSError,subprocess.SubprocessError):
                        if not hardware or stop():raise
                        media_hw.reject(binary,codec,hardware)
                        core.LOG.warning('媒体硬件编码 %s 启动失败，回退软件编码',hardware)
                        continue
                    # After any bytes have been sent, never splice two encoders'
                    # different streams into a single browser response.
                    on_encoder(hardware or ('copy' if method=='fast' else 'software'))
                    def body():
                        try:yield from chunks
                        except core.SyncError:
                            # Only the next HTTP request may start a different
                            # encoder. Keep this response a single stream.
                            if hardware and not stop():
                                media_hw.reject(binary,codec,hardware)
                                core.LOG.warning('媒体硬件编码 %s 播放中断，下次定位使用软件编码',hardware)
                            raise
                    yield body()
                    return
        finally:stopped.set()
