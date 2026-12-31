"""Conservative per-storage locking with an exclusive legacy barrier.
All local roots share a key (mount aliases); all remote aliases with the
same configured host share a key. Multiple keys are reserved atomically.
"""
import contextlib
import threading

class StorageLocks:
    def __init__(self):
        self.cv=threading.Condition(threading.RLock())
        self.exclusive=None;self.depth=0;self.waiting=0;self.held={}

    def acquire_exclusive(self,stop=None):
        ident=threading.get_ident()
        with self.cv:
            if self.exclusive==ident:self.depth+=1;return True
            if any(v[0]==ident for v in self.held.values()):raise RuntimeError('scoped lock cannot be upgraded')
            self.waiting+=1
            try:
                while self.exclusive is not None or self.held:
                    if stop and stop():return False
                    self.cv.wait(.1 if stop else None)
                if stop and stop():return False
                self.exclusive=ident;self.depth=1
            finally:
                self.waiting-=1;self.cv.notify_all()
        return True

    def __enter__(self):
        self.acquire_exclusive()
        return self

    def __exit__(self,*args):
        with self.cv:
            if self.exclusive!=threading.get_ident():raise RuntimeError('not lock owner')
            self.depth-=1
            if not self.depth:self.exclusive=None;self.cv.notify_all()

    @contextlib.contextmanager
    def scoped(self,keys,stop=None):
        keys=set(keys);ident=threading.get_ident()
        with self.cv:
            inherited=self.exclusive==ident
            if not inherited:
                owned={k for k,v in self.held.items() if v[0]==ident}
                if owned and not keys<=owned:raise RuntimeError('nested scope expansion not allowed')
                ready=lambda:self.exclusive is None and (not self.waiting or bool(owned)) and all(k not in self.held or self.held[k][0]==ident for k in keys)
                while not ready():
                    if stop and stop():raise RuntimeError('任务已暂停或取消')
                    self.cv.wait(.1 if stop else None)
                if stop and stop():raise RuntimeError('任务已暂停或取消')
                for k in keys:self.held[k]=(ident,self.held.get(k,(ident,0))[1]+1)
        try:yield
        finally:
            if not inherited:
                with self.cv:
                    for k in keys:
                        owner,depth=self.held[k]
                        if depth==1:del self.held[k]
                        else:self.held[k]=(owner,depth-1)
                    self.cv.notify_all()

def keys(service,cfg):
    if service=='server':
        # Include aliases under the same configured host even across user/port.
        return ('server:'+str(cfg['host']).strip().lower().rstrip('.'),)
    if service=='netdisk':
        # Different providers never address the same storage namespace. Keep
        # same-provider aliases serialized even when cookies or roots differ.
        return ('netdisk:'+str(cfg.get('provider','unknown')),)
    # Conservative shared keys across local roots, WebDAV roots and GitHub repos.
    return (service,)

def acquire(console,*bindings,stop=None):
    lock=console.file_write_lock
    if not hasattr(lock,'scoped'):return lock
    return lock.scoped((k for service,cfg in bindings for k in keys(service,cfg)),stop=stop)
