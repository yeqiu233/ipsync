"""Live browser-compatible transcoding of a large native netdisk file.

FFmpeg only receives a private, per-reader loopback URL; the bridge resolves
the saved provider authorization, checks identity, and assembles capped HTTP
ranges. No account credential in argv or browser URLs; no whole movie spool.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
import subprocess
import threading
import time
import main as core
import media_preview as media


@contextmanager
def source_bridge(console,scope,path,cfg,row,stop):
    total=row['size']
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
                if head:
                    # Check authorization and identity via metadata, no body.
                    with media.open_media(console,scope,path,None,frozen_cfg=cfg,head=True,expected=row,stop=stop,require_range=scope['service']=='webdav',**({'internal_preview':True} if scope['service'] in ('server','webdav') else {})):respond()
                    return
                pos=start
                while pos<=end and not stop():
                    # The upstream may return a short capped range; stitch
                    # verified contiguous ranges to answer FFmpeg's request.
                    with media.open_media(console,scope,path,f'bytes={pos}-{end}',frozen_cfg=cfg,expected=row,stop=stop,require_range=scope['service']=='webdav',**({'internal_preview':True} if scope['service'] in ('server','webdav') else {})) as (status,length,cr,chunks,_):
                        if status!=206 or type(length) is not int or length<=0 or length>end-pos+1 or cr!=f'bytes {pos}-{pos+length-1}/{total}':
                            raise core.SyncError('网盘媒体段读取不完整')
                        if not started:respond()
                        remaining=length
                        for chunk in chunks:
                            if stop():return
                            if len(chunk)>remaining:raise core.SyncError('网盘媒体段长度无效')
                            self.wfile.write(chunk);remaining-=len(chunk)
                        if remaining:raise core.SyncError('网盘媒体段读取不完整')
                        pos+=length
            except (BrokenPipeError,ConnectionResetError):pass
            except Exception:
                if not started:self.send_error(502)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.daemon_threads=True
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:yield f'http://127.0.0.1:{server.server_port}'+token
    finally:server.shutdown();server.server_close();worker.join(timeout=2)


@contextmanager
def transcode(console,scope,path,cfg,row,binary,fmt,cancel,audio=False,quality='720',codec='default',normalize='off',method='normal',track='0',start=0):
    stopped=threading.Event()
    stop=lambda: stopped.is_set() or cancel()
    # The forced demuxer excludes playlists and does not enable MOV external
    # data references. FFmpeg receives no provider URL, cookie or account token.
    with source_bridge(console,scope,path,cfg,row,stop) as url:
        cmd=[binary,'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','http,tcp',
             '-rw_timeout','60000000']
        if fmt=='mpegts' or method=='fast':cmd+=['-probesize','2097152','-analyzeduration','2000000','-fflags','+genpts']
        if start:cmd+=['-ss',f'{start:.3f}']
        cmd+=['-f',fmt]
        if fmt=='mov':cmd+=['-enable_drefs','0']
        cmd+=['-i',url]
        if method=='audio':
            from media_compat import audio_index
            cmd+=['-map',f'0:a:{audio_index(track)}','-vn','-sn','-dn','-map_metadata','-1','-map_chapters','-1',
                  '-c:a','aac','-b:a','160k','-ac','2','-ar','48000','-movflags','+frag_keyframe+empty_moov+default_base_moof','-frag_duration','1000000','-f','mp4','-flush_packets','1','pipe:1']
        elif audio:
            cmd+=['-map','0:a:0','-vn','-sn','-dn','-map_metadata','-1','-map_chapters','-1',
                  '-c:a','libopus','-b:a','160k','-ac','2','-f','ogg','-flush_packets','1','pipe:1']
        else:
            from media_compat import video_args,fast_video_args
            cmd+=(fast_video_args(streaming=True,track=track) if method=='fast' else video_args(quality,codec,normalize,streaming=True,track=track))+['pipe:1']
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            started=time.monotonic();ready=threading.Event()
            def kill():
                while not stopped.wait(.2):
                    if cancel() or (not ready.is_set() and time.monotonic()-started>120):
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
                    if not stop() and proc.wait()!=0:raise core.SyncError('网盘流式兼容解码失败，请检查文件编码或网盘 Range 支持')
                iterator=iter(chunks())
                first=next(iterator,None)
                if not first:raise core.SyncError('网盘流式兼容解码未返回媒体，请检查文件编码或网盘 Range 支持')
                ready.set()
                def body():
                    yield first
                    yield from iterator
                yield body()
            finally:
                stopped.set()
                if proc.poll() is None:proc.kill()
                proc.wait();watcher.join(timeout=1)
