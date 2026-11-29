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
        def register():
            paths=[self.path]
            if self.recursive:
                for root,dirs,_ in os.walk(self.path):
                    dirs[:]=[d for d in dirs if not Path(root,d).is_symlink()]
                    paths.extend(Path(root,d) for d in dirs)
                    if len(paths)>1000:raise RuntimeError('watch limit')
            for p in paths:
                if lib.inotify_add_watch(fd,os.fsencode(p),mask)<0:raise OSError(ctypes.get_errno(),'inotify')
        try:
            register();self.ready=True
            while not self.stop.is_set():
                if not select.select([fd],[],[],1)[0]:continue
                try:raw=os.read(fd,65536)
                except BlockingIOError:continue
                self.callback()
                offset=0;refresh=False
                while offset+16<=len(raw):
                    _,flags,_,n=struct.unpack_from('iIII',raw,offset);offset+=16+n
                    if flags & (0x40000000|0x00004000|0x00008000):refresh=True
                if refresh:register()
        finally:os.close(fd)
    def windows(self):
        from ctypes import wintypes as w
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.FindFirstChangeNotificationW.argtypes=[w.LPCWSTR,w.BOOL,w.DWORD]
        k.FindFirstChangeNotificationW.restype=w.HANDLE
        k.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD];k.WaitForSingleObject.restype=w.DWORD
        k.FindNextChangeNotification.argtypes=[w.HANDLE];k.FindNextChangeNotification.restype=w.BOOL
        k.FindCloseChangeNotification.argtypes=[w.HANDLE];k.FindCloseChangeNotification.restype=w.BOOL
        handle=k.FindFirstChangeNotificationW(str(self.path),self.recursive,0x1|0x2|0x4|0x8|0x10|0x40)
        if not handle or handle==ctypes.c_void_p(-1).value:return
        try:
            self.ready=True
            while not self.stop.is_set():
                status=k.WaitForSingleObject(handle,1000)
                if status==258:continue
                if status!=0:return
                self.callback()
                if not k.FindNextChangeNotification(handle):return
        finally:k.FindCloseChangeNotification(handle)
