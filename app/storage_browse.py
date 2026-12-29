"""Bounded, cancellable interactive directory streams for SFTP, FTP and WebDAV.

A worker owns the remote session until the listing completes or is cancelled.
No stream is used for synchronization, mutation or recursive snapshots.
"""
import queue
import re
import secrets
import threading
import time

import main as core

_LOCK=threading.Lock()
_JOBS={}
_WORKERS=threading.BoundedSemaphore(16)
_IDLE=60
_LIMIT=64


class BrowseJob:
    def __init__(self,console,service,profile,path,cfg,producer):
        self.console=console
        self.service=service
        self.profile=profile
        self.path=path
        self.cfg=cfg
        self.token=secrets.token_hex(16)
        self.queue=queue.Queue(maxsize=2)
        self.cancelled=threading.Event()
        self.finished=threading.Event()
        self.pull_lock=threading.Lock()
        self.last=time.monotonic()
        self.producer=producer
        self.rows=[]
        self.count=0
        self.batch_size=40

    def stop(self):
        return self.cancelled.is_set() or time.monotonic()-self.last>_IDLE

    def put(self,packet):
        while not self.stop():
            try:self.queue.put(packet,timeout=.1);return
            except queue.Full:pass
        raise core.SyncError('读取已取消')

    def emit(self,row):
        if self.stop():raise core.SyncError('读取已取消')
        self.count+=1
        if self.count>10000:raise core.SyncError('目录条目超过10000项，请缩小范围')
        self.rows.append(row)
        if len(self.rows)>=self.batch_size:
            self.put((self.rows,False,None))
            self.rows=[]
            self.batch_size=200

    def run(self):
        try:
            self.producer(self.emit,self.stop)
            self.put((self.rows,True,None))
        except Exception as exc:
            if not self.stop():
                message=str(exc) if isinstance(exc,core.SyncError) else '读取目录失败：'+type(exc).__name__
                try:self.put(([],True,message))
                except core.SyncError:pass
        finally:
            self.rows=[]
            self.producer=None
            self.finished.set()
            _WORKERS.release()
            if self.stop():drop(self)

    def next(self,stop):
        self.last=time.monotonic()
        while True:
            if self.cancelled.is_set() or stop and stop():
                drop(self);raise core.SyncError('读取已取消')
            if time.monotonic()-self.last>_IDLE:
                drop(self);raise core.SyncError('目录读取超时，请刷新')
            try:rows,done,error=self.queue.get(timeout=.1)
            except queue.Empty:
                if self.finished.is_set() and self.queue.empty():
                    drop(self);raise core.SyncError('目录读取已结束，请刷新')
                continue
            if self.cancelled.is_set() or stop and stop():
                drop(self);raise core.SyncError('读取已取消')
            if done:drop(self)
            if error:raise core.SyncError(error)
            return {'path':self.path,'entries':rows,'next_cursor':None if done else self.token,
                    'truncated':False,'max_bytes':None}


def drop(job):
    job.cancelled.set()
    with _LOCK:
        if _JOBS.get(job.token) is job:_JOBS.pop(job.token)


def valid_token(token):
    return isinstance(token,str) and re.fullmatch(r'[a-f0-9]{32}',token) is not None


def cancel(console,service,profile,token):
    if not valid_token(token):raise core.SyncError('目录分页标识无效')
    with _LOCK:job=_JOBS.get(token)
    if job is not None and job.console is console and job.service==service and job.profile==profile:drop(job)
    return {'ok':True}


def page(console,service,profile,path,cfg,token,producer,stop=None):
    if token is not None:
        if not valid_token(token):raise core.SyncError('目录分页标识无效')
        with _LOCK:job=_JOBS.get(token)
        if job is None or job.console is not console or (job.service,job.profile,job.path,job.cfg)!=(service,profile,path,cfg):
            raise core.SyncError('目录分页已失效，请刷新')
    else:
        with _LOCK:
            now=time.monotonic()
            for key,old in list(_JOBS.items()):
                if old.cancelled.is_set() or now-old.last>_IDLE:
                    old.cancelled.set();_JOBS.pop(key,None)
            if len(_JOBS)>=_LIMIT or not _WORKERS.acquire(blocking=False):
                raise core.SyncError('正在读取的目录过多，请稍后重试')
            job=BrowseJob(console,service,profile,path,cfg,producer)
            _JOBS[job.token]=job
        try:threading.Thread(target=job.run,daemon=True,name='storage-browse').start()
        except BaseException:
            drop(job);_WORKERS.release();raise
    if not job.pull_lock.acquire(blocking=False):raise core.SyncError('目录正在读取，请稍后重试')
    try:return job.next(stop)
    finally:job.pull_lock.release()
