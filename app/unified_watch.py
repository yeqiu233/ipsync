"""Native directory change notifications, with bounded periodic reconciliation."""
import ctypes
import os
import select
import struct
import threading
from pathlib import Path

class Watch:
    def __init__(self,path,recursive,callback):
        self.path=Path(path);self.recursive=recursive;self.callback=callback
        self.stop=threading.Event();self.ready=False;self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()
    def close(self):
        self.stop.set()
    def run(self):
        try:
            if os.name=='nt':self.windows()
            elif os.name=='posix' and hasattr(select,'poll'):self.linux()
        except Exception:
            self.ready=False
        finally:self.ready=False
    def linux(self):
        lib=ctypes.CDLL(None,use_errno=True)
        fd=lib.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
        if fd<0:return
        mask=0x00000002|0x00000004|0x00000008|0x00000040|0x00000080|0x00000100|0x00000200|0x00000400|0x00000800
        watched={}
        def register():
            paths=[self.path]
            if self.recursive:
                for root,dirs,_ in os.walk(self.path):
                    dirs[:]=[d for d in dirs if not Path(root,d).is_symlink()]
                    paths.extend(Path(root,d) for d in dirs)
                    if len(paths)>1000:raise RuntimeError('watch limit')
            for p in paths:
                wd=lib.inotify_add_watch(fd,os.fsencode(p),mask)
                if wd<0:raise OSError(ctypes.get_errno(),'inotify')
                watched[wd]=p
        try:
            register();self.ready=True
            while not self.stop.is_set():
                if not select.select([fd],[],[],1)[0]:continue
                try:raw=os.read(fd,65536)
                except BlockingIOError:continue
                offset=0;refresh=False
                while offset+16<=len(raw):
                    wd,flags,_,n=struct.unpack_from('iIII',raw,offset)
                    name=os.fsdecode(raw[offset+16:offset+16+n].split(b'\0',1)[0]);offset+=16+n
                    if flags & (0x40000000|0x00004000|0x00008000|0x00000400|0x00000800):
                        refresh=True;self.callback(None)
                    elif wd in watched:self.callback(watched[wd]/name if name else watched[wd])
                if refresh:register()
        finally:os.close(fd)
    def windows(self):
        from ctypes import wintypes as t
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        class Overlapped(ctypes.Structure):
            _fields_=[('Internal',ctypes.c_size_t),('InternalHigh',ctypes.c_size_t),('Offset',t.DWORD),('OffsetHigh',t.DWORD),('hEvent',t.HANDLE)]
        k.CreateFileW.argtypes=[t.LPCWSTR,t.DWORD,t.DWORD,ctypes.c_void_p,t.DWORD,t.DWORD,t.HANDLE];k.CreateFileW.restype=t.HANDLE
        k.CreateEventW.argtypes=[ctypes.c_void_p,t.BOOL,t.BOOL,t.LPCWSTR];k.CreateEventW.restype=t.HANDLE
        k.ReadDirectoryChangesW.argtypes=[t.HANDLE,ctypes.c_void_p,t.DWORD,t.BOOL,t.DWORD,ctypes.c_void_p,ctypes.POINTER(Overlapped),ctypes.c_void_p]
        k.GetOverlappedResult.argtypes=[t.HANDLE,ctypes.POINTER(Overlapped),ctypes.POINTER(t.DWORD),t.BOOL]
        k.WaitForSingleObject.argtypes=[t.HANDLE,t.DWORD];k.WaitForSingleObject.restype=t.DWORD
        k.CancelIoEx.argtypes=[t.HANDLE,ctypes.POINTER(Overlapped)]
        k.CloseHandle.argtypes=[t.HANDLE];k.ResetEvent.argtypes=[t.HANDLE]
        h=k.CreateFileW(str(self.path),1,7,None,3,0x42000000,None)
        if not h or h==ctypes.c_void_p(-1).value:return
        event=k.CreateEventW(None,True,False,None)
        if not event:k.CloseHandle(h);return
        buf=ctypes.create_string_buffer(65536);ov=Overlapped();ov.hEvent=event
        try:
            while not self.stop.is_set():
                k.ResetEvent(event)
                if not k.ReadDirectoryChangesW(h,buf,len(buf),self.recursive,0x1|0x2|0x4|0x8|0x10|0x40,None,ctypes.byref(ov),None):return
                self.ready=True
                while not self.stop.is_set():
                    status=k.WaitForSingleObject(event,500)
                    if status==0:break
                    if status!=258:return
                if self.stop.is_set():break
                count=t.DWORD()
                if not k.GetOverlappedResult(h,ctypes.byref(ov),ctypes.byref(count),False) or not count.value:
                    self.callback(None);continue
                raw=buf.raw[:count.value];offset=0
                while offset+12<=len(raw):
                    nxt,action,n=struct.unpack_from('<III',raw,offset)
                    if offset+12+n>len(raw):self.callback(None);break
                    name=raw[offset+12:offset+12+n].decode('utf-16-le',errors='replace')
                    self.callback(self.path/name)
                    if not nxt:break
                    offset+=n
        finally:
            k.CancelIoEx(h,ctypes.byref(ov))
            count=t.DWORD();k.GetOverlappedResult(h,ctypes.byref(ov),ctypes.byref(count),True)
            k.CloseHandle(event);k.CloseHandle(h)


class RemoteWatch:
    """Optional SSH inotifywait watcher; failure leaves polling enabled."""
    def __init__(self,cfg,data,path,recursive,callback):
        self.cfg=cfg;self.data=data;self.path=path;self.recursive=recursive;self.callback=callback
        from unified_cancel import RunControl
        self.stop=RunControl();self.ready=False;self.error='正在连接 SSH'
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def close(self):self.stop.set()
    def run(self):
        import posixpath
        import shlex
        from server_storage import Remote
        try:
            remote=Remote(self.cfg,self.data);remote._unified_control=self.stop
            with remote:
                if not remote.sftp:return
                folder=self.path if self.recursive else self.path.rpartition('/')[0]
                remote.verify(folder,directory=True)
                absolute=remote.absolute(folder)
                transport=remote.ssh.get_transport();transport.set_keepalive(15)
                channel=transport.open_session(timeout=self.cfg['timeout'])
                try:
                    # No package installation or persistent agent. The remote command
                    # only observes names; it never changes source data.
                    command=['inotifywait','-m','-e','close_write,create,delete,moved_to,moved_from,attrib,delete_self,move_self','--format','%w%f']
                    if self.recursive:command.append('-r')
                    command+=['--',absolute]
                    channel.exec_command('LC_ALL=C '+ ' '.join(shlex.quote(x) for x in command))
                    errors=b'';pending=b''
                    while not self.stop.is_set():
                        if channel.recv_stderr_ready():
                            errors=(errors+channel.recv_stderr(8192))[-16384:]
                            if not self.ready and b'Watches established.' in errors:
                                self.ready=True;self.error='';self.callback(None)
                        if channel.recv_ready():
                            pending+=channel.recv(65536)
                            if len(pending)>262144:pending=b'';self.callback(None)
                            while b'\n' in pending:
                                line,pending=pending.split(b'\n',1)
                                try:
                                    p=line.decode('utf-8')
                                    if self.recursive:
                                        prefix=absolute.rstrip('/')+'/'
                                        if not p.startswith(prefix):self.callback(None);continue
                                        rel=p[len(prefix):].rstrip('/')
                                        self.callback(rel or None)
                                    elif p==remote.absolute(self.path):self.callback('')
                                except (ValueError,UnicodeError):self.callback(None)
                        if channel.exit_status_ready() or channel.closed or not transport.is_active():break
                        self.stop.wait(.15)
                    if not self.stop.is_set():
                        lower=errors.lower()
                        if b'not found' in lower or b'command not found' in lower:self.error='未安装 inotifywait'
                        elif b'permission denied' in lower:self.error='监听目录或命令权限不足'
                        elif b'no space left' in lower:self.error='系统 inotify 监听数量达到上限'
                        else:self.error='SSH 监听退出或连接中断，已回退轮询'
                finally:channel.close()
        except Exception:self.error='SSH 连接或目录检查失败，已回退轮询'
        finally:
            was_ready=self.ready;self.ready=False
            if was_ready and not self.stop.is_set():self.callback(None)
