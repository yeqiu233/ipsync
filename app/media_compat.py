"""On-demand browser-compatible video preview, independent of the core runtime."""
import contextlib
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode

import main as core
import media_preview as media
import storage_manager as sm

PACKAGE='imageio-ffmpeg==0.6.0'
LIMIT=2*1024**3
TTL=7200
LEASE_TTL=150
ERROR_TTL=60
MAX_ACTIVE=2
MAX_DRAINING=4
FORMATS={ext:fmt for fmt,exts in (
    ('mov','mp4 m4v mov 3gp 3g2 f4v'),('matroska','mkv webm'),('avi','avi'),
    ('ogg','ogv'),('mpeg','mpeg mpg mpe vob'),('mpegts','ts m2ts mts'),
    ('flv','flv'),('asf','wmv asf'),('rm','rm rmvb')) for ext in exts.split()}
AUDIO_FORMATS={ext:fmt for fmt,exts in (('mp3','mp3'),('mov','m4a m4b alac'),('aac','aac'),('wav','wav'),('ogg','ogg opus'),('flac','flac'),('asf','wma'),('aiff','aif aiff'),('ape','ape'),('matroska','mka'),('ac3','ac3'),('dts','dts'),('amr','amr')) for ext in exts.split()}
_dep_lock=threading.Lock()

def executable(data,install=False):
    # System FFmpeg or the fixed, optional wheel in persistent data.
    system=shutil.which('ffmpeg')
    if system:return system
    parent=Path(data)/'python-packages'
    root=parent/('media-ffmpeg-0.6.0-'+sys.platform+'-'+platform.machine())
    def binary(base):
        directory=base/'imageio_ffmpeg'/'binaries'
        if directory.is_dir():
            found=[p for p in directory.glob('ffmpeg-*') if p.is_file() and not p.is_symlink() and (os.name!='nt' or p.suffix.lower()=='.exe')]
            if len(found)==1:return str(found[0])
        return None
    with _dep_lock:
        found=binary(root)
        if found and (root/'.ready').is_file():return found
        if not install:return None
        parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent,prefix='media-wheel-') as tmp:
            dest=Path(tmp)/'packages'
            env={k:v for k,v in os.environ.items() if not k.startswith(('PIP_','PYTHONPATH'))}
            env['PIP_CONFIG_FILE']=os.devnull
            subprocess.run([sys.executable,'-m','pip','--isolated','install','--disable-pip-version-check','--no-input','--no-cache-dir','--only-binary=:all:','--no-deps','--index-url','https://pypi.org/simple','--target',str(dest),PACKAGE],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=240,check=True)
            found=binary(dest)
            if not found:raise core.SyncError('当前平台没有可用的 FFmpeg 组件')
            subprocess.run([found,'-version'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            (dest/'.ready').write_text(PACKAGE)
            if root.exists():shutil.rmtree(root)
            os.replace(dest,root)
        return binary(root)

QUALITIES={'360':(640,360,'550k'),'480':(854,480,'900k'),'720':(1280,720,'1800k'),'1080':(1920,1080,'3500k'),'1440':(2560,1440,'6000k')}
CODECS={'default':('webm','video/webm','VP8 / Opus'),'avc':('mp4','video/mp4','AVC / AAC'),
        'hevc':('mp4','video/mp4','HEVC / AAC'),'av1':('webm','video/webm','AV1 / Opus')}
NORMALIZE={'off':None,'standard':'loudnorm=I=-16:TP=-1.5:LRA=7','dynamic':'loudnorm=I=-20:TP=-2:LRA=16'}

def validate_profile(quality='720',codec='default',normalize='off'):
    if not all(isinstance(v,str) for v in (quality,codec,normalize)) or quality not in QUALITIES or codec not in CODECS or normalize not in NORMALIZE:
        raise core.SyncError('视频清晰度、编码或音量均衡参数无效')
    return quality,codec,normalize

def audio_index(value):
    if not isinstance(value,str) or not re.fullmatch(r'(?:[0-9]|1[0-5])',value):raise core.SyncError('音轨编号无效')
    return int(value)

def video_args(quality='720',codec='default',normalize='off',streaming=False,track='0',hardware=None):
    quality,codec,normalize=validate_profile(quality,codec,normalize)
    width,height,bitrate=QUALITIES[quality];container=CODECS[codec][0]
    # Fixed allowlisted profiles; never accept arbitrary filters, paths or argv.
    cmd=['-map','0:v:0','-map',f'0:a:{audio_index(track)}?','-sn','-dn','-map_metadata','-1','-map_chapters','-1',
         '-vf',f"scale=w='min({width},iw)':h='min({height},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"]
    if hardware:
        import media_hw
        if hardware not in media_hw.ENCODERS.get(codec,()):raise core.SyncError('硬件编码器不匹配')
        cmd+=media_hw.options(hardware)
        if codec=='hevc':cmd+=['-tag:v','hvc1']
    elif codec=='default':cmd+=['-c:v','libvpx','-deadline','realtime','-cpu-used','6']
    elif codec=='avc':cmd+=['-c:v','libx264','-preset','veryfast','-tune','zerolatency']
    elif codec=='hevc':cmd+=['-c:v','libx265','-preset','ultrafast','-x265-params','pools=2:frame-threads=1','-tag:v','hvc1']
    else:cmd+=['-c:v','libaom-av1','-cpu-used','8','-row-mt','1']
    cmd+=['-b:v',bitrate]+([] if hardware else ['-pix_fmt','yuv420p'])+['-threads','2','-c:a','aac' if container=='mp4' else 'libopus','-b:a','96k','-ac','2']
    if NORMALIZE[normalize]:cmd+=['-af',NORMALIZE[normalize]]
    if container=='mp4':
        cmd+=['-movflags','+frag_keyframe+empty_moov+default_base_moof' if streaming else '+faststart']
        if streaming:cmd+=['-frag_duration','1000000']
    elif streaming:cmd+=['-live','1','-cluster_time_limit','1000']
    cmd+=['-f',container]
    if streaming:cmd+=['-flush_packets','1']
    return cmd

def fast_video_args(streaming=False,track='0'):
    # Keep original video packets; decode the selected audio track to AAC.
    # A browser that cannot decode the copied video can retry full transcoding.
    args=['-map','0:v:0','-map',f'0:a:{audio_index(track)}?','-sn','-dn','-map_metadata','-1','-map_chapters','-1',
          '-c:v','copy','-c:a','aac','-b:a','160k','-ac','2','-ar','48000',
          '-movflags','+frag_keyframe+empty_moov+default_base_moof' if streaming else '+faststart']
    if streaming:args+=['-frag_duration','1000000','-flush_packets','1']
    return args+['-f','mp4']

def probe_media(binary,source,fmt,remote=False,timeout=15):
    """Bounded metadata inspection, without returning raw FFmpeg diagnostics."""
    cmd=[binary,'-nostdin','-hide_banner','-loglevel','info','-protocol_whitelist','http,tcp' if remote else 'file,pipe',
         '-probesize','2097152','-analyzeduration','2000000','-f',fmt]
    if fmt=='mov':cmd+=['-enable_drefs','0']
    cmd+=['-i',str(source)]
    try:
        with tempfile.TemporaryFile() as log:
            subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=log,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            log.seek(0);raw=log.read(256*1024).decode('utf-8',errors='replace')
    except (OSError,subprocess.SubprocessError):return {'known':False,'audio_tracks':[]}
    video='';found={};duration=0
    for line in raw.splitlines():
        dm=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',line)
        if dm:
            h,mi,sec=dm.groups();duration=min(604800,int(h)*3600+int(mi)*60+float(sec))
        match=re.match(r'^\s*Stream #0:(\d+)(?:\[[^\]]+\])?(?:\([^)]*\))?:\s*(Video|Audio):\s*([a-zA-Z0-9_]+)',line)
        if not match:continue
        index,kind,codec=match.groups();found[int(index)]=(kind,codec.lower())
    tracks=[]
    for kind,codec in (found[k] for k in sorted(found)):
        if kind=='Video' and not video:video=codec
        if kind=='Audio' and len(tracks)<16:tracks.append({'index':len(tracks),'codec':codec})
    return {'known':bool(video or tracks),'video_codec':video,'audio_tracks':tracks,'duration':duration}

def video_filename(job):
    return 'audio.mp4' if job.get('method')=='audio' else 'audio.ogg' if job.get('audio') else 'video.'+CODECS[job.get('codec','default')][0]

def convert(binary,source,target,fmt,cancel,audio=False,quality='720',codec='default',normalize='off',method='normal',track='0'):
    import media_hw
    base=[binary,'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file,pipe']
    if fmt=='mpegts':base+=['-fflags','+genpts']
    attempts=(*media_hw.candidates(binary,codec,cancel),None) if method not in ('fast','audio') and not audio else (None,)
    for hardware in attempts:
        if cancel():raise core.SyncError('兼容播放已取消')
        cmd=base+(['-hwaccel','auto'] if hardware else [])+['-f',fmt,'-i',str(source)]
        if method=='audio':
            cmd+=['-map',f'0:a:{audio_index(track)}','-vn','-sn','-dn','-map_metadata','-1','-map_chapters','-1','-c:a','aac','-b:a','160k','-ac','2','-movflags','+faststart','-f','mp4']
        elif audio:
            cmd+=['-map','0:a:0','-vn','-sn','-dn','-map_metadata','-1','-map_chapters','-1','-c:a','libopus','-b:a','160k','-ac','2','-f','ogg']
        elif method=='fast':cmd+=fast_video_args(track=track)
        else:cmd+=video_args(quality,codec,normalize,track=track,hardware=hardware)
        cmd+=['-fs',str(LIMIT),'-n',str(target)]
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            end=time.monotonic()+1800
            try:
                while proc.poll() is None:
                    if cancel():raise core.SyncError('兼容播放已取消')
                    if time.monotonic()>=end:raise core.SyncError('视频转换超时，请使用外部播放器')
                    if shutil.disk_usage(target.parent).free<128*1024**2:raise core.SyncError('视频转换磁盘空间不足')
                    time.sleep(.2)
                if not proc.returncode and target.is_file() and 0<target.stat().st_size<LIMIT-1024*1024:
                    return hardware or ('copy' if method=='fast' else 'software')
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
        if hardware:
            # Private target only; a failed GPU attempt must not block fallback.
            target.unlink(missing_ok=True);media_hw.reject(binary,codec,hardware)
            core.LOG.warning('媒体硬件编码 %s 失败，回退软件编码',hardware)
            continue
        raise core.SyncError('视频转换失败、文件超限或编码不受支持，请使用外部播放器')

class Previews:
    def __init__(self,console):
        self.console=console
        self.lock=threading.RLock()
        self.jobs={}
        self.inspect_slots=threading.BoundedSemaphore(2)
        self.root=Path(console.data)/'.ipsync-media-preview-cache'
        # Console uses a process lock. Old transient previews are not business data.
        if self.root.is_symlink():raise core.SyncError('媒体缓存目录不能为符号链接')
        self.root.mkdir(parents=True,exist_ok=True)
        for p in self.root.iterdir():
            if p.name.startswith('preview-') and p.is_dir() and not p.is_symlink():
                with contextlib.suppress(OSError):shutil.rmtree(p)
        threading.Thread(target=self.clean_loop,daemon=True,name='media-preview-cleaner').start()

    def touch(self,j,client=False):
        # A leased preview belongs to a live player, not to a lingering GET.
        if j['state']!='error' and not j['cancel'].is_set() and (client or not j.get('lease')):
            j['expires']=time.monotonic()+(LEASE_TTL if j.get('lease') else TTL)

    def clean(self):
        now=time.monotonic()
        for ident,j in list(self.jobs.items()):
            if j['expires']<=now or self.console.stop.is_set():j['cancel'].set()
            if j['cancel'].is_set() and not j['working'] and not j['readers']:
                source=j.get('range_source')
                if source is not None:source.close()
                try:j['temp'].cleanup()
                except OSError:continue
                self.jobs.pop(ident)
        # Preserve recent failure messages for polling without retaining slots.
        errors=[(ident,j) for ident,j in self.jobs.items() if j['state']=='error' and not j['working'] and not j['readers']]
        for ident,j in errors[:-8]:j['cancel'].set()

    def clean_loop(self):
        while not self.console.stop.wait(30):
            with self.lock:self.clean()
        with self.lock:self.clean()

    def find(self,ident,owner):
        self.clean()
        if not isinstance(ident,str):raise core.SyncError('播放标识无效')
        j=self.jobs.get(ident)
        if not j or j['owner']!=owner or j['cancel'].is_set():raise core.SyncError('兼容播放地址已过期')
        return j

    def public(self,ident,j):
        return dict(id=ident,state=j['state'],message=j['message'],streaming=bool(j.get('streaming')),duration=j.get('duration',0),duration_pending=bool(j.get('duration_pending')),quality=j.get('quality','720'),codec=j.get('codec','default'),method=j.get('method','normal'),encoder=j.get('encoder',''),path='/api/storage/compatible/'+ident if j['state']=='ready' else '')

    def manage(self,obj,owner):
        action=obj.get('action')
        if action in ('status','cancel'):
            with self.lock:
                if action=='cancel':
                    ident=obj.get('id')
                    if not isinstance(ident,str):raise core.SyncError('播放标识无效')
                    j=self.jobs.get(ident)
                    if j and j['owner']!=owner:raise core.SyncError('兼容播放地址已过期')
                    if j:j['cancel'].set();self.clean()
                    return {'ok':True}
                j=self.find(obj.get('id'),owner)
                self.touch(j,client=True)
                return self.public(obj['id'],j)
        if action=='format':
            if set(obj)-{'action','service','profile_id','owner','repo','branch','path','item_id'}:raise core.SyncError('媒体格式参数无效')
            args={k:v for k,v in obj.items() if k!='action'}
            if any(not isinstance(v,str) for v in args.values()):raise core.SyncError('媒体格式参数无效')
            scope,path,_,mime=media.request_args(urlencode(args))
            if not mime.startswith('video/'):raise core.SyncError('仅支持视频格式识别')
            if not self.inspect_slots.acquire(blocking=False):return {'container':''}
            try:return {'container':media.probe_container(self.console,scope,path)}
            finally:self.inspect_slots.release()
        if action=='inspect':
            if not self.inspect_slots.acquire(blocking=False):raise core.SyncError('正在检测其他音轨，请稍后重试')
            try:return self.inspect(obj)
            finally:self.inspect_slots.release()
        if action!='prepare' or set(obj)-{'action','service','profile_id','owner','repo','branch','path','item_id','quality','codec','normalize','method','audio_track','container','lease'}:raise core.SyncError('兼容播放参数无效')
        lease=obj.get('lease')
        if lease is not None and (not isinstance(lease,str) or not re.fullmatch(r'[0-9a-f]{32}',lease)):raise core.SyncError('播放窗口标识无效')
        args={k:v for k,v in obj.items() if k not in ('action','quality','codec','normalize','method','audio_track','lease')}
        if any(not isinstance(v,str) for v in args.values()):raise core.SyncError('兼容播放参数无效')
        scope,path,name,mime=media.request_args(urlencode(args))
        source_audio=mime.startswith('audio/');audio=source_audio or obj.get('method')=='audio'
        quality,codec,normalize=validate_profile(obj.get('quality','720'),obj.get('codec','default'),obj.get('normalize','off'))
        method=obj.get('method','normal');track=obj.get('audio_track','0');audio_index(track)
        if method not in ('normal','fast','stream','audio'):raise core.SyncError('兼容播放方式无效')
        if method=='fast':codec='avc';normalize='off'
        if source_audio and any(k in obj for k in ('quality','codec','normalize','method','audio_track','container')):raise core.SyncError('音频不支持视频转码设置')
        fmt=('matroska' if scope.get('container')=='webm' else scope.get('container')) or (AUDIO_FORMATS if source_audio and scope['service']=='netdisk' else FORMATS).get(Path(name).suffix.lower().lstrip('.'))
        container_hint=scope.pop('container',None)
        if not fmt:raise core.SyncError('兼容播放仅支持普通视频或原生网盘音频文件')
        cfg=sm.saved(self.console,scope,scope['service'])
        with self.lock:
            self.clean()
            # Each actual player has its own lease. Switching quality/file or
            # recovering after a lost prepare response supersedes only that player.
            if lease:
                for j in self.jobs.values():
                    if j['owner']==owner and j.get('lease')==lease:j['cancel'].set()
                self.clean()
            active=sum(not j['cancel'].is_set() and j['state']!='error' for j in self.jobs.values())
            if active>=MAX_ACTIVE:raise core.SyncError('还有两个兼容播放窗口正在使用资源，请关闭其他视频或后台媒体窗口')
            # Cancelled workers may still be unwinding a remote read. Keep a
            # separate hard resource bound rather than charging them as windows.
            if sum(bool(j['working'] or j['readers']) for j in self.jobs.values())>=MAX_DRAINING:
                raise core.SyncError('之前的播放任务正在释放资源，请稍后重试')
            ident=secrets.token_urlsafe(32)
            temp=tempfile.TemporaryDirectory(prefix='preview-',dir=self.root)
            j=dict(owner=owner,lease=lease,temp=temp,audio=audio,container_hint=container_hint,quality=quality,codec=codec,normalize=normalize,method=method,track=track,state='preparing',message='正在准备解码组件…',working=True,readers=0,cancel=threading.Event(),expires=time.monotonic()+(LEASE_TTL if lease else TTL))
            self.jobs[ident]=j
            threading.Thread(target=self.worker,args=(ident,j,scope,path,cfg,fmt),daemon=True,name='media-preview').start()
            return self.public(ident,j)

    def source_row(self,scope,path,cfg,stop=lambda:False):
        if scope['service']=='netdisk':
            with sm.manual_storage(self.console,'netdisk',cfg,max_bytes=float('inf')) as storage:
                row=storage.entry(path,stop=stop)
                if not row or row['directory'] or type(row.get('size')) is not int:raise core.SyncError('网盘媒体文件不存在或大小无效')
                if scope.get('item_id') is not None and row.get('id')!=scope['item_id']:raise core.SyncError('网盘文件已变化，请刷新文件列表')
                return row
        if scope['service']=='server' and cfg.get('protocol') in ('sftp','smb'):
            with sm.manual_storage(self.console,'server',cfg,max_bytes=float('inf'),reading=True) as storage:
                attr=storage.remote.conn.lstat(storage.remote.absolute(path)) if getattr(storage.remote,'smb',False) else storage.remote.sftp_attributes(path,directory=False)
                if attr.st_size is None or attr.st_size<0:raise core.SyncError('服务器媒体文件大小无效')
                return {'size':attr.st_size,'modified':attr.st_mtime}
        if scope['service']=='server' and cfg.get('protocol') in ('ftp','ftps'):
            # Do not borrow a pooled connection while probing FTP REST.
            with sm.ManagedStorage('server',cfg,self.console.data,max_bytes=float('inf')) as storage:
                row=media.ftp_media_row(storage.remote,path)
                return row if storage.remote.conn.supports_restart() else None
        if scope['service']=='webdav':
            try:
                with media.open_media(self.console,scope,path,'bytes=0-0',stop=stop,require_range=True) as (status,_,cr,__,___):
                    if status==206 and cr:return {'size':int(cr.rsplit('/',1)[-1])}
            except Exception:pass
        return None

    def inspect(self,obj):
        if set(obj)-{'action','service','profile_id','owner','repo','branch','path','item_id','container'}:raise core.SyncError('媒体检测参数无效')
        args={k:v for k,v in obj.items() if k!='action'}
        if any(not isinstance(v,str) for v in args.values()):raise core.SyncError('媒体检测参数无效')
        scope,path,name,mime=media.request_args(urlencode(args));fmt=('matroska' if scope.get('container')=='webm' else scope.get('container')) or FORMATS.get(Path(name).suffix.lower().lstrip('.'));scope.pop('container',None)
        if not fmt:raise core.SyncError('仅支持视频音轨检测')
        cfg=sm.saved(self.console,scope,scope['service']);binary=executable(self.console.data,False)
        if not binary:return {'known':False,'audio_tracks':[]}
        deadline=time.monotonic()+20
        stop=lambda:self.console.stop.is_set() or time.monotonic()>deadline
        row=self.source_row(scope,path,cfg,stop)
        if row is not None and row['size']>0:
            import media_live
            with media_live.source_bridge(self.console,scope,path,cfg,row,stop) as url:
                return probe_media(binary,url,fmt,remote=True)
        # Do not spool FTP/GitHub files just to detect an audio track.
        if scope['service']!='webdav':return {'known':False,'audio_tracks':[]}
        with tempfile.TemporaryDirectory(prefix='inspect-',dir=self.root) as directory:
            target=Path(directory)/'prefix'
            with media.open_media(self.console,scope,path,'bytes=0-4194303',stop=stop) as (_,_,_,chunks,_),target.open('xb') as out:
                remaining=4194304
                for chunk in chunks:
                    if stop() or remaining<=0:break
                    data=chunk[:remaining];out.write(data);remaining-=len(data)
            return probe_media(binary,target,fmt)

    def worker(self,ident,j,scope,path,cfg,fmt):
        root=Path(j['temp'].name);source=root/'source';audio=j.get('audio',False);target=root/video_filename(j)
        def cancel():return j['cancel'].is_set() or self.console.stop.is_set()
        def status(message):
            with self.lock:j['message']=message
        try:
            binary=executable(self.console.data,True)
            if not binary:raise core.SyncError('FFmpeg 组件未安装')
            if cancel():raise core.SyncError('兼容播放已取消')
            method=j.get('method','normal')
            row=self.source_row(scope,path,cfg,cancel) if scope['service']=='netdisk' or method in ('fast','stream','audio') else None
            if fmt=='mpegts' and row is not None and not j.get('container_hint'):
                actual=media.probe_container(self.console,scope,path)
                if actual:fmt='matroska' if actual=='webm' else actual
            if row is not None and (method in ('fast','stream','audio') or scope['service']=='netdisk' and row['size']>LIMIT):
                # Reuse verified source reads and connection pools across seek generations.
                import media_live
                range_source=media_live.RangeSource(self.console,scope,path,cfg,row)
                with self.lock:
                    j.update(state='ready',duration_pending=not audio,message='独立音轨兼容 · 原视频不转封装' if method=='audio' else '快速转封装 · 原画尺寸 / AAC 音轨' if method=='fast' else '流式兼容播放 · 正在启动解码与缓存',streaming=True,
                             source_scope=scope,source_path=path,source_cfg=cfg,source_row=row,range_source=range_source,binary=binary,fmt=fmt)
                    self.touch(j)
                if not audio:
                    # Duration probing is asynchronous: don't make the first
                    # fragment wait for the source's end-of-file/index lookup.
                    def duration_probe():
                        import media_live
                        try:
                            with media_live.source_bridge(self.console,scope,path,cfg,row,cancel,source=range_source) as url:
                                info=probe_media(binary,url,fmt,remote=True,timeout=12)
                            with self.lock:j['duration']=info.get('duration',0)
                        except Exception:pass
                        finally:
                            with self.lock:j['duration_pending']=False
                    threading.Thread(target=duration_probe,daemon=True,name='media-duration').start()
                return
            if method=='audio':raise core.SyncError('当前存储不支持独立音轨流式读取，请尝试兼容播放')
            status('正在读取原音频准备兼容解码…' if audio else '正在读取原视频准备兼容解码…')
            with (sm.manual_storage(self.console,scope['service'],cfg,max_bytes=LIMIT) if scope['service']=='netdisk' else sm.ManagedStorage(scope['service'],cfg,self.console.data,max_bytes=LIMIT)) as storage,source.open('xb') as out:
                def write(chunk):
                    if cancel():raise core.SyncError('兼容播放已取消')
                    if shutil.disk_usage(root).free<len(chunk)+256*1024**2:raise core.SyncError('媒体暂存空间不足')
                    out.write(chunk)
                if scope['service']=='netdisk':storage.stream_read(path,write,LIMIT,expected=row,stop=cancel)
                else:sm.stream_file(storage,path,write,LIMIT)
            if shutil.disk_usage(root).free<min(LIMIT,max(256*1024**2,source.stat().st_size))+256*1024**2:raise core.SyncError('视频转换磁盘空间不足')
            status('正在转换音频编码…' if audio else '正在快速转封装并转换 AAC 音轨…' if method=='fast' else '正在转换 '+j['quality']+'P · '+CODECS[j['codec']][2]+'，完成后可拖动进度条…')
            if fmt=='mpegts':
                with source.open('rb') as f:actual=media.detect_container(f.read(4096))
                if actual:fmt='matroska' if actual=='webm' else actual
            encoder=convert(binary,source,target,fmt,cancel,audio=audio,quality=j['quality'],codec=j['codec'],normalize=j['normalize'],method=method,track=j.get('track','0'))
            with self.lock:
                j.update(state='ready',encoder=encoder,message='兼容播放 · Ogg / Opus' if audio else '快速转封装完成 · 原画 / AAC' if method=='fast' else '转码完成 · 最高 '+j['quality']+'P · '+CODECS[j['codec']][2])
                self.touch(j)
        except (subprocess.SubprocessError,OSError) as exc:
            with self.lock:j.update(state='error',message='媒体组件安装或视频处理失败，请检查网络、磁盘或使用外部播放器（'+type(exc).__name__+'）')
        except Exception as exc:
            with self.lock:j.update(state='error',message=core.safe_error(exc))
        finally:
            with contextlib.suppress(OSError):source.unlink()
            with self.lock:
                j['working']=False
                if j['state']!='ready':
                    j['expires']=time.monotonic()+ERROR_TTL
                    with contextlib.suppress(OSError):target.unlink()
                self.clean()

    def encoder(self,ident,owner):
        with self.lock:return self.find(ident,owner).get('encoder','')

    def content_type(self,ident,owner):
        with self.lock:
            j=self.find(ident,owner)
            return 'audio/mp4' if j.get('method')=='audio' else 'audio/ogg' if j.get('audio') else CODECS[j.get('codec','default')][1]

    @contextlib.contextmanager
    def open(self,ident,owner,range_value,head=False,start=0):
        if type(start) not in (int,float) or not 0<=start<=604800:raise core.SyncError('播放位置无效')
        with self.lock:
            j=self.find(ident,owner)
            if j['state']!='ready':raise core.SyncError('兼容视频尚未准备完成')
            streaming=j.get('streaming',False)
            if start and (not streaming or j.get('duration',0)>0 and start>=j['duration']):raise core.SyncError('播放位置超出可用范围')
            generation=None
            if streaming and not head:
                if j['readers']>=3:raise core.SyncError('流式兼容连接正在切换，请稍后重试')
                # Browsers can abandon a preload GET and immediately open a
                # new one. Replace the obsolete decoder instead of rejecting
                # the new media request or retaining two live FFmpeg jobs.
                generation=j.get('stream_generation',0)+1;j['stream_generation']=generation
            j['readers']+=1
            self.touch(j)
        try:
            if streaming:
                if head:yield (200,None,None,(),False);return
                r=media.parse_range(range_value)
                if r is not None and r[0]!=0:raise core.SyncError('大文件流式兼容播放暂不支持字节跳转，请使用原画或外部播放器')
                import media_live
                def cancel():
                    if j['cancel'].is_set() or self.console.stop.is_set() or j.get('stream_generation')!=generation:return True
                    return False
                def encoder_ready(encoder):
                    with self.lock:
                        if j.get('stream_generation')==generation:j['encoder']=encoder
                with media_live.transcode(self.console,j['source_scope'],j['source_path'],j['source_cfg'],j['source_row'],j['binary'],j['fmt'],cancel,audio=j.get('audio',False),quality=j.get('quality','720'),codec=j.get('codec','default'),normalize=j.get('normalize','off'),method=j.get('method','normal'),track=j.get('track','0'),start=start,source=j.get('range_source'),on_encoder=encoder_ready) as chunks:
                    def live_chunks():
                        for chunk in chunks:
                            if cancel():return
                            self.touch(j)
                            yield chunk
                    yield (200,None,None,live_chunks(),False)
            else:
                with (Path(j['temp'].name)/video_filename(j)).open('rb') as f:
                    yield media.file_response(f,os.fstat(f.fileno()).st_size,media.parse_range(range_value))
        finally:
            with self.lock:j['readers']-=1;self.clean()
