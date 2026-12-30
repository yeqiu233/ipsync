"""FTP/FTPS path adapter. Use a verified parent CWD and a bare basename
for file operations, as some NAS virtual FTP roots reject absolute operands.
Never retry a mutation after an uncertain reply.
"""
import contextlib
import ftplib
import posixpath
import re

import main as core


class FTPTransport:
    def __init__(self,client,root):
        self.client=client;self.root=root;self.current=None
        self.cwd(root)

    @property
    def sock(self):return getattr(self.client,'sock',None)

    def close(self):self.client.close()

    def validate_root(self):
        # Probe a pooled connection before handing it to a new request.
        self._call('进入目录',self.client.cwd,self.root)
        self.current=self.root

    def _path(self,path):
        if (not isinstance(path,str) or not path.startswith('/') or
            '\\' in path or any(ord(ch)<32 or ord(ch)==127 for ch in path) or
            any(part in ('.','..') for part in path.split('/')) or
            (self.root!='/' and path!=self.root and not path.startswith(self.root+'/'))):
            raise core.SyncError('FTP 路径超出配置根目录')
        return path

    @staticmethod
    def _call(action,fn,*args,**kw):
        try:return fn(*args,**kw)
        except (ftplib.error_perm,ftplib.error_temp) as exc:
            status=re.match(r'^([45][0-9]{2})',str(exc))
            code=status[1] if status else '服务端错误'
            raise core.SyncError('FTP '+action+'失败（'+code+'）；请核对该目录的访问、写入或删除权限') from None

    def cwd(self,path):
        self._path(path)
        if self.current!=path:
            self._call('进入目录',self.client.cwd,path)
            self.current=path

    @contextlib.contextmanager
    def in_directory(self,path):
        old=self.current
        self.cwd(path)
        try:yield
        finally:
            if old is not None and old!=self.current:
                try:self.cwd(old)
                except Exception:
                    # Never return a session with an unknown working directory to the pool.
                    self.close()
                    raise

    def _parent(self,path):
        path=self._path(path)
        if path==self.root:raise core.SyncError('禁止修改 FTP 配置根目录本身')
        parent,name=posixpath.split(path)
        if not name or name in ('.','..'):raise core.SyncError('FTP 项目名称无效')
        return parent or '/',name

    def mlsd(self,path):
        self._path(path)
        # Preserve the existing fast absolute listing; some NAS servers only
        # support MLSD without parameters. A read-only failure is safe to retry.
        try:return list(self.client.mlsd(path))
        except (ftplib.error_perm,ftplib.error_temp):
            with self.in_directory(path):return self._call('读取目录',lambda:list(self.client.mlsd()))

    def retrlines(self,command,callback):
        verb,_,path=command.partition(' ')
        if verb!='MLSD':raise core.SyncError('FTP 目录读取命令无效')
        self._path(path)
        # Streaming list cannot be retried after any row was delivered.
        delivered=False
        def emit(line):
            nonlocal delivered
            delivered=True;callback(line)
        try:return self.client.retrlines(command,emit)
        except (ftplib.error_perm,ftplib.error_temp) as exc:
            if delivered:raise
            if not str(exc).startswith(('500','501','502','550')):raise
            with self.in_directory(path):return self._call('读取目录',self.client.retrlines,'MLSD',callback)

    def mkd(self,path):
        parent,name=self._parent(path)
        with self.in_directory(parent):return self._call('新建文件夹',self.client.mkd,name)

    def rmdir(self,path):
        parent,name=self._parent(path)
        with self.in_directory(parent):return self._call('删除文件夹',self.client.rmd,name)

    def delete(self,path):
        parent,name=self._parent(path)
        with self.in_directory(parent):return self._call('删除文件',self.client.delete,name)

    def rename(self,source,target):
        parent,name=self._parent(source);dst_parent,dst=self._parent(target)
        # A same-directory rename needs no absolute operand; cross-directory
        # RNTO retains the existing absolute destination on the same server.
        with self.in_directory(parent):
            return self._call('重命名',self.client.rename,name,dst if parent==dst_parent else target)

    def retrbinary(self,command,callback,blocksize=8192):
        verb,_,path=command.partition(' ')
        if verb!='RETR':raise core.SyncError('FTP 读取命令无效')
        parent,name=self._parent(path)
        with self.in_directory(parent):return self._call('读取文件',self.client.retrbinary,'RETR '+name,callback,blocksize=blocksize)

    def supports_restart(self):
        # A read-only FEAT/REST probe on a dedicated media session. Do not
        # leave a restart marker on a pooled client that may later upload.
        try:
            self.client.voidcmd('TYPE I')
            return str(self.client.sendcmd('REST 0')).startswith('350')
        except (ftplib.error_perm,ftplib.error_temp):
            return False

    @contextlib.contextmanager
    def media_range(self,path,start,length,stop=lambda:False):
        # This adapter is used only on a dedicated disposable media connection.
        # Closing an unfinished RETR may leave an ABOR/426 on the control
        # channel; explicitly close the whole session, never pool it.
        parent,name=self._parent(path);self.cwd(parent)
        self._call('设置二进制传输',self.client.voidcmd,'TYPE I')
        sock=None
        try:
            sock=self._call('读取文件范围',self.client.transfercmd,'RETR '+name,rest=start if start else None)
            def chunks():
                left=length
                while left and not stop():
                    data=sock.recv(min(left,256*1024))
                    if not data:raise core.SyncError('FTP 媒体范围读取不完整')
                    left-=len(data)
                    yield data
            yield chunks()
        finally:
            if sock is not None:sock.close()
            self.close()

    def storbinary(self,command,stream,blocksize=8192):
        verb,_,path=command.partition(' ')
        if verb!='STOR':raise core.SyncError('FTP 写入命令无效')
        parent,name=self._parent(path)
        with self.in_directory(parent):return self._call('写入文件',self.client.storbinary,'STOR '+name,stream,blocksize=blocksize)
