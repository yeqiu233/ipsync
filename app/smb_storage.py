"""SMB2/3 storage transport for a saved NAS share.

A private connection cache belongs to one saved account. Never resolve DFS
referrals, follow reparse points, or use an ambient OS credential. The small
file-operation interface is consumed by the existing remote storage adapter.
"""
import datetime
import errno
import re
import stat
import time
from types import SimpleNamespace

import main as core

PACKAGE='smbprotocol==1.18.0'
REPARSE=0x400
DIRECTORY=0x10
READONLY=0x1


def component(name):
    """Prevent Windows normalization, alternate streams and UNC traversal."""
    return (isinstance(name,str) and 0<len(name)<=255 and name not in ('.','..')
            and not name.endswith((' ','.')) and not re.search(r'[\\/:*?"<>|\x00-\x1f\x7f]',name)
            and not re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',name,re.I))


class SMBTransport:
    def __init__(self,cfg,client=None,control=None):
        if client is None:
            import smbclient as client
        self.client=client;self.cfg=cfg;self.connected=False;self.control=control
        if control:
            class TaskCache(dict):
                def get(self,*args):
                    control.check()
                    return super().get(*args)
                def __setitem__(self,key,connection):
                    sock=getattr(getattr(connection,'transport',None),'_sock',None)
                    if sock is not None:control.track_socket(sock)
                    control.check()
                    return super().__setitem__(key,connection)
            self.cache=TaskCache()
        else:self.cache={}
        # No other SMB adapter uses the global default client configuration.
        # Disabling DFS avoids forwarding a NAS account to a referred host.
        client.ClientConfig(skip_dfs=True,domain_controller=None)
        self.kw=dict(username=cfg['username'],password=cfg.get('password',''),port=cfg['port'],
                     connection_timeout=cfg['timeout'],connection_cache=self.cache,
                     auth_protocol='ntlm',require_signing=True)
        self.all_shares=not cfg['share'];self.host_base='\\\\'+cfg['host']
        self.base=self.host_base+('\\'+cfg['share'] if cfg['share'] else '')
        self._shares=None;self._shares_at=0
        try:
            if control:control.check();control.track(self.abort)
            client.register_session(cfg['host'],**self.kw)
            # Inspect the selected share before any file request. A DFS
            # namespace is outside the supported direct-share workflow.
            if not self.all_shares:self._tree(self.cfg['share'])
            self.connected=True
            self.cwd(cfg['root'])
        except BaseException:
            self.close();raise

    def _tree(self,name):
        from smbclient._pool import get_smb_tree
        tree,_=get_smb_tree(self.host_base+'\\'+name,**self.kw)
        if tree.is_dfs_share:raise core.SyncError('SMB DFS 共享不受支持，请填写 NAS 实际共享名称')
        return tree

    def _share_root(self,name):
        self._tree(name)
        v=self.client.lstat(self.host_base+'\\'+name+'\\',**self.kw)
        if v.st_file_attributes&REPARSE or not stat.S_ISDIR(v.st_mode):raise core.SyncError('共享根目录类型无效')
        return v

    def shares(self):
        """Only ordinary, visible disk shares with a readable root are exposed."""
        if not self.all_shares:return [self.cfg['share']]
        if self._shares is not None and time.monotonic()-self._shares_at<20:return list(self._shares)
        from smb_shares import list_shares
        try:raw=list_shares(self.client,self.cfg['host'],self.kw,self.cfg['timeout'])
        except core.SyncError:raise
        except Exception as exc:raise core.SyncError('SMB 共享列表读取失败（'+type(exc).__name__+'），请检查该账号的共享可见范围，或填写具体共享名称') from None
        names=[];seen=set()
        for name,kind in raw:
            # Skip special/hidden administrative shares, printer/IPC devices, DFS.
            if kind!=0 or not component(name) or name.endswith('$') or name.casefold() in seen:continue
            seen.add(name.casefold())
            try:
                self._share_root(name)
                it=self.client.scandir(self.host_base+'\\'+name+'\\',**self.kw)
                try:next(it,None)
                finally:it.close()
            except core.SyncError:continue # special or DFS
            except Exception as exc:
                status=getattr(exc,'ntstatus',getattr(exc,'status',None))
                if status in (0xc0000022,0xc00000cc,0xc0000034,0xc000003a,0xc00000ba,0xc000000f,0xc00000c9) or getattr(exc,'errno',None) in (errno.EACCES,errno.ENOENT,errno.ENOTDIR):continue
                raise
            names.append(name)
        self._shares=tuple(names);self._shares_at=time.monotonic()
        return names

    def _share_name(self,name):
        actual=next((n for n in self.shares() if n.casefold()==name.casefold()),None)
        if not actual:raise core.SyncError('SMB 共享不存在或当前账号不可访问，请刷新共享列表')
        return actual

    def protect(self,path):
        parts=self._parts(path)
        if (self.all_shares and len(parts)<2) or path==self.cfg['root']:
            raise core.SyncError('禁止修改或删除 SMB 共享入口，请进入共享目录后操作')
        return parts

    def probe(self):
        if self.all_shares:return len(self.shares())
        it=self.mlsd(self.cfg['root'])
        try:next(it,None)
        finally:it.close()
        return None

    def abort(self):
        self.connected=False
        for connection in list(self.cache.values()):
            sock=getattr(getattr(connection,'transport',None),'_sock',None)
            if sock is not None and self.control:self.control.disconnect(sock)
        self.close()

    def close(self):
        self.connected=False
        # On cancellation the private sockets were already shut down. Avoid a
        # graceful SMB logout that might initiate another network operation.
        if self.control and self.control():
            for connection in list(self.cache.values()):
                try:connection.disconnect(close=False)
                except Exception:pass
            self.cache.clear()
        else:self.client.reset_connection_cache(fail_on_error=False,connection_cache=self.cache)

    def _parts(self,path):
        if self.control:self.control.check()
        if not isinstance(path,str) or not path.startswith('/') or '\\' in path:raise core.SyncError('SMB 路径无效')
        parts=path.strip('/').split('/') if path.strip('/') else []
        if any(not component(p) for p in parts):raise core.SyncError('SMB 路径含不支持的名称')
        root=self.cfg['root'].strip('/').split('/') if self.cfg['root'].strip('/') else []
        if parts[:len(root)]!=root:raise core.SyncError('SMB 路径超出配置根目录')
        if self.all_shares and parts:parts[0]=self._share_name(parts[0])
        return parts

    def _unc_parts(self,parts):
        if self.all_shares:
            if not parts:raise core.SyncError('NAS 共享根层不是实际文件目录')
            return self.host_base+'\\'+'\\'.join(parts)+('\\' if len(parts)==1 else '')
        return self.base+('\\'+'\\'.join(parts) if parts else '\\')

    def _unc(self,path):
        return self._unc_parts(self._parts(path))

    def _check(self,path,*,directory=False,missing=False):
        parts=self._parts(path)
        if self.all_shares and not parts:
            return SimpleNamespace(st_mode=stat.S_IFDIR|0o555,st_size=0,st_mtime=0,st_file_attributes=DIRECTORY)
        if self.all_shares:self._tree(parts[0])
        for n in range(1 if self.all_shares else 0,len(parts)+1):
            try:v=self.client.lstat(self._unc_parts(parts[:n]),**self.kw)
            except OSError as e:
                if missing and n==len(parts) and (e.errno==errno.ENOENT or getattr(e,'ntstatus',None)==0xc000000f):return None
                raise
            if v.st_file_attributes & REPARSE or stat.S_ISLNK(v.st_mode):
                raise core.SyncError('禁止通过 SMB 符号链接或重解析点访问')
            want_dir=n<len(parts) or directory
            if not (stat.S_ISDIR(v.st_mode) if want_dir else stat.S_ISREG(v.st_mode)):
                raise core.SyncError('SMB 路径类型不正确')
        return v

    def cwd(self,path):
        self._check(path,directory=True)

    def verify(self,path,missing=False,directory=False):
        return self._check(path,missing=missing,directory=directory) is not None

    def lstat(self,path):
        return self._check(path,directory=False)

    def mlsd(self,path):
        self._check(path,directory=True)
        if self.all_shares and path=='/':
            for name in self.shares():yield name,{'type':'dir','size':'0','modify':'','unique':'share:'+name}
            return
        for item in self.client.scandir(self._unc(path),**self.kw):
            info=item.smb_info;name=item.name;attr=info.file_attributes
            kind='special' if not component(name) or attr&REPARSE else 'dir' if attr&DIRECTORY else 'file'
            modified=info.last_write_time
            if isinstance(modified,datetime.datetime):
                if modified.tzinfo is not None:modified=modified.astimezone(datetime.timezone.utc)
                modified=modified.strftime('%Y%m%d%H%M%S.%f')
            else:modified=''
            yield name,{'type':kind,'size':str(info.end_of_file),'modify':modified,'unique':str(info.file_id)}

    def open(self,path,mode='rb'):
        from smbprotocol.open import CreateOptions
        if mode=='rb':
            if not stat.S_ISREG(self._check(path).st_mode):raise core.SyncError('SMB 路径不是普通文件')
        elif mode in ('xb','wx'):
            self.protect(path)
            self._check(path.rpartition('/')[0] or '/',directory=True)
            mode='xb'
        else:raise core.SyncError('SMB 不支持未经校验的写入模式')
        return self.client.open_file(self._unc(path),mode=mode,share_access='r' if mode=='rb' else None,
                create_options=CreateOptions.FILE_OPEN_REPARSE_POINT,**self.kw)

    def retrbinary(self,command,callback,blocksize=1024*1024):
        if not command.startswith('RETR '):raise core.SyncError('SMB 读取命令无效')
        with self.open(command[5:],'rb') as f:
            while chunk:=f.read(blocksize):callback(chunk)

    def storbinary(self,command,stream,blocksize=1024*1024):
        if not command.startswith('STOR '):raise core.SyncError('SMB 写入命令无效')
        with self.open(command[5:],'xb') as f:
            while chunk:=stream.read(blocksize):f.write(chunk)

    def mkd(self,path):
        self.protect(path)
        self._check(path.rpartition('/')[0] or '/',directory=True)
        self.client.mkdir(self._unc(path),**self.kw)

    def _existing(self,path):
        # Verify exact path and its ancestors; source may be a file or dir.
        parts=self.protect(path)
        self._check(path.rpartition('/')[0] or '/',directory=True)
        v=self.client.lstat(self._unc_parts(parts),**self.kw)
        if v.st_file_attributes & REPARSE or not (stat.S_ISREG(v.st_mode) or stat.S_ISDIR(v.st_mode)):
            raise core.SyncError('禁止操作 SMB 链接或特殊文件')
        return v

    def _rename(self,source,target,replace=False):
        from smbclient._io import SMBRawIO,SMBFileTransaction,set_info
        from smbprotocol.open import CreateOptions,FilePipePrinterAccessMask
        from smbprotocol.file_info import FileRenameInformation
        self._existing(source);target_parts=self.protect(target)
        if self.all_shares and self._parts(source)[0].casefold()!=target_parts[0].casefold():
            raise core.SyncError('SMB 不支持跨共享原地重命名，请使用复制或移动传输')
        self._check(target.rpartition('/')[0] or '/',directory=True)
        # Same authenticated share, no DFS resolution. SetInfo can publish a
        # new destination atomically without opening a nonexistent target
        # (several servers return STATUS_NO_SUCH_FILE for that probe).
        with SMBRawIO(self._unc(source),mode='r',share_access='rwd',
                desired_access=FilePipePrinterAccessMask.DELETE,
                create_options=CreateOptions.FILE_OPEN_REPARSE_POINT,**self.kw) as src:
            if src.fd.tree_connect.is_dfs_share:raise core.SyncError('不允许 SMB DFS 转发')
            with SMBFileTransaction(src) as transaction:
                info=FileRenameInformation()
                info['replace_if_exists']=bool(replace)
                info['file_name']='\\'.join(target_parts[1:] if self.all_shares else target_parts)
                set_info(transaction,info)

    def rename(self,source,target):
        self._rename(source,target)

    def replace(self,source,target):
        if not stat.S_ISREG(self._existing(source).st_mode) or not stat.S_ISREG(self._existing(target).st_mode):
            raise core.SyncError('SMB 仅允许替换普通文件')
        self._rename(source,target,replace=True)

    def delete(self,path):
        v=self._existing(path)
        if not stat.S_ISREG(v.st_mode) or v.st_file_attributes&READONLY:raise core.SyncError('SMB 文件不是普通可删除文件或为只读')
        self.client.remove(self._unc(path),**self.kw)

    def rmdir(self,path):
        v=self._existing(path)
        if not stat.S_ISDIR(v.st_mode) or v.st_file_attributes&READONLY:raise core.SyncError('SMB 目录不是普通可删除目录或为只读')
        self.client.rmdir(self._unc(path),**self.kw)
