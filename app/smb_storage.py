"""SMB2/3 storage transport for a saved NAS share.

A private connection cache belongs to one saved account. Never resolve DFS
referrals, follow reparse points, or use an ambient OS credential. The small
file-operation interface is consumed by the existing remote storage adapter.
"""
import datetime
import errno
import re
import stat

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
    def __init__(self,cfg,client=None):
        if client is None:
            import smbclient as client
        self.client=client;self.cfg=cfg;self.cache={};self.connected=False
        # No other SMB adapter uses the global default client configuration.
        # Disabling DFS avoids forwarding a NAS account to a referred host.
        client.ClientConfig(skip_dfs=True,domain_controller=None)
        self.kw=dict(username=cfg['username'],password=cfg.get('password',''),port=cfg['port'],
                     connection_timeout=cfg['timeout'],connection_cache=self.cache,
                     auth_protocol='ntlm',require_signing=True)
        self.base='\\\\'+cfg['host']+'\\'+cfg['share']
        try:
            client.register_session(cfg['host'],**self.kw)
            # Inspect the selected share before any file request. A DFS
            # namespace is outside the supported direct-share workflow.
            from smbclient._pool import get_smb_tree
            tree,_=get_smb_tree(self.base,**self.kw)
            if tree.is_dfs_share:raise core.SyncError('SMB DFS 共享不受支持，请填写 NAS 实际共享名称')
            self.connected=True
            self.cwd(cfg['root'])
        except BaseException:
            self.close();raise

    def close(self):
        self.connected=False
        self.client.reset_connection_cache(fail_on_error=False,connection_cache=self.cache)

    def _parts(self,path):
        if not isinstance(path,str) or not path.startswith('/') or '\\' in path:raise core.SyncError('SMB 路径无效')
        parts=path.strip('/').split('/') if path.strip('/') else []
        if any(not component(p) for p in parts):raise core.SyncError('SMB 路径含不支持的名称')
        root=self.cfg['root'].strip('/').split('/') if self.cfg['root'].strip('/') else []
        if parts[:len(root)]!=root:raise core.SyncError('SMB 路径超出配置根目录')
        return parts

    def _unc_parts(self,parts):
        return self.base+('\\'+'\\'.join(parts) if parts else '\\')

    def _unc(self,path):
        return self._unc_parts(self._parts(path))

    def _check(self,path,*,directory=False,missing=False):
        parts=self._parts(path)
        for n in range(len(parts)+1):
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
            self._check(path)
        elif mode in ('xb','wx'):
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
        self._check(path.rpartition('/')[0] or '/',directory=True)
        self.client.mkdir(self._unc(path),**self.kw)

    def _existing(self,path):
        # Verify exact path and its ancestors; source may be a file or dir.
        parts=self._parts(path)
        if path==self.cfg['root']:raise core.SyncError('禁止修改 SMB 根目录')
        self._check(path.rpartition('/')[0] or '/',directory=True)
        v=self.client.lstat(self._unc_parts(parts),**self.kw)
        if v.st_file_attributes & REPARSE or not (stat.S_ISREG(v.st_mode) or stat.S_ISDIR(v.st_mode)):
            raise core.SyncError('禁止操作 SMB 链接或特殊文件')
        return v

    def _rename(self,source,target,replace=False):
        from smbclient._io import SMBRawIO,SMBFileTransaction,set_info
        from smbprotocol.open import CreateOptions,FilePipePrinterAccessMask
        from smbprotocol.file_info import FileRenameInformation
        self._existing(source);self._check(target.rpartition('/')[0] or '/',directory=True)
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
                info['file_name']='\\'.join(self._parts(target))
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
