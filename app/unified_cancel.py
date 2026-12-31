"""Task-owned cancellation, never closes other file-manager/sync sessions."""
import contextlib
import socket
import threading
import weakref

import requests
import urllib3
import main as core


class RunControl:
    def __init__(self, shutdown=lambda:False):
        self.event=threading.Event()
        self.shutdown=shutdown
        self.lock=threading.RLock()
        self.sockets=weakref.WeakSet()
        self.resources=[]
        control=self

        def tracked(base):
            class Connection(base):
                def _new_conn(self):
                    control.check()
                    sock=super()._new_conn()
                    control.track_socket(sock)
                    return sock

                def connect(self):
                    control.check()
                    super().connect()
                    if self.sock is not None:control.track_socket(self.sock)
            return Connection

        class HTTPPool(urllib3.HTTPConnectionPool):
            ConnectionCls=tracked(urllib3.connection.HTTPConnection)

        class HTTPSPool(urllib3.HTTPSConnectionPool):
            ConnectionCls=tracked(urllib3.connection.HTTPSConnection)

        self.pool_classes={'http':HTTPPool,'https':HTTPSPool}

    def is_set(self):return self.event.is_set()
    def __call__(self):return self.is_set() or self.shutdown()
    def check(self):
        if self():raise core.SyncError('任务已暂停或取消')
    def wait(self,seconds):return self.event.wait(seconds) or self.shutdown()

    @staticmethod
    def disconnect(sock):
        with contextlib.suppress(OSError):sock.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):sock.close()

    def track_socket(self,sock):
        with self.lock:
            if not self():self.sockets.add(sock);return
        self.disconnect(sock)
        self.check()

    def track(self,close):
        with self.lock:
            if not self():self.resources.append(close);return
        self._close(close)
        self.check()

    @staticmethod
    def _close(close):
        with contextlib.suppress(Exception):close()

    def set(self):
        # Shut down active sockets, not just the idle urllib3 connection pool.
        # Remote close may wait on protocol internals: never block the API call.
        with self.lock:
            if self.event.is_set():return
            self.event.set()
            sockets=list(self.sockets);resources=list(self.resources)
        for sock in sockets:self.disconnect(sock)
        for close in resources:
            threading.Thread(target=self._close,args=(close,),daemon=True,name='unified-abort').start()

    def install_session(self,session):
        self.check()
        control=self
        class Adapter(requests.adapters.HTTPAdapter):
            def init_poolmanager(self,*args,**kwargs):
                super().init_poolmanager(*args,**kwargs)
                self.poolmanager.pool_classes_by_scheme=control.pool_classes

            def proxy_manager_for(self,*args,**kwargs):
                manager=super().proxy_manager_for(*args,**kwargs)
                # Preserve the original SOCKS transport if explicitly configured.
                if not str(args[0] if args else kwargs.get('proxy','')).lower().startswith('socks'):
                    manager.pool_classes_by_scheme=control.pool_classes
                return manager

            def send(self,*args,**kwargs):
                control.check()
                return super().send(*args,**kwargs)
        for scheme in ('http://','https://'):
            old=session.adapters.get(scheme)
            if old:old.close()
            session.mount(scheme,Adapter())
        session._unified_control=self

    def bind_client(self,client):
        client._unified_control=self
        self.install_session(client.session)


def install_if_owned(session,stop):
    if isinstance(stop,RunControl):stop.install_session(session)
