"""Authenticated SSH PTY sessions. No local shell, arbitrary host or credential input."""
import base64
import stat
import re
import secrets
import threading
import time
import main as core
import server_storage as servers


def permission_targets(remote,p):
    # Preflight the whole tree, never follow symbolic links or special files.
    root=remote.absolute(p);targets=[];pending=[root];skipped=0;seen=set()
    while pending:
        a=pending.pop()
        if a in seen:raise core.SyncError('目录包含重复路径')
        seen.add(a)
        if len(seen)>2000:raise core.SyncError('递归操作最多2000项')
        info=remote.conn.lstat(a)
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            skipped+=1;continue
        if remote.conn.normalize(a)!=a:raise core.SyncError('禁止通过符号链接访问')
        targets.append((a,info))
        if stat.S_ISDIR(info.st_mode):
            for child in remote.conn.listdir_attr(a):
                n=child.filename
                if n in ('.','..') or '/' in n or '\\' in n or any(ord(x)<32 or ord(x)==127 for x in n):raise core.SyncError('目录包含非法名称')
                pending.append(a.rstrip('/')+'/'+n)
            if len(pending)+len(seen)>2000:raise core.SyncError('递归操作最多2000项')
    return targets,skipped


class Terminals:
    def __init__(self, console):
        self.console=console
        self.lock=threading.RLock()
        self.sessions={}
        self.closed=False
        threading.Thread(target=self.reap,daemon=True).start()

    def reap(self):
        while not self.console.stop.wait(5):
            with self.lock:
                for token,s in list(self.sessions.items()):
                    if time.monotonic()-s['last']>90:
                        self.close(token)
        with self.lock:
            self.closed=True
            for token in list(self.sessions): self.close(token)

    def close(self,token):
        with self.lock:
            s=self.sessions.pop(token,None)
        if s:
            with s['lock']:
                s['closed']=True
                try:
                    if s.get('channel'):s['channel'].close()
                finally:
                    if s.get('remote'):s['remote'].__exit__()

    def revoke(self,owner):
        with self.lock:
            for token,s in list(self.sessions.items()):
                if s['owner']==owner:self.close(token)

    def handle(self,owner,obj,valid):
        if not owner or not valid():raise core.SyncError('请重新登录')
        action=obj.get('action')
        if action=='open':
            ident=obj.get('profile_id')
            if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident):raise core.SyncError('无效主机')
            with self.console.lock:
                cfg=servers.saved(self.console.data,ident)
            if cfg.get('protocol')!='sftp' or not cfg.get('fingerprint'):raise core.SyncError('仅支持已验证主机指纹的 SFTP 连接，请先在 VPS 配置中测试')
            cols,rows=self.size(obj)
            token=secrets.token_urlsafe(32)
            s={'owner':owner,'last':time.monotonic(),'lock':threading.RLock(),'closed':False,'remote':None,'channel':None}
            with self.lock:
                if self.closed or len(self.sessions)>=16 or sum(x['owner']==owner for x in self.sessions.values())>=8:raise core.SyncError('终端会话已达上限')
                self.sessions[token]=s
            try:
                with s['lock']:
                    if s['closed']:raise core.SyncError('会话已关闭')
                    remote=servers.Remote(cfg,self.console.data)
                    remote.__enter__();s['remote']=remote
                    try:home=remote.conn.normalize('.')
                    except Exception:home=None
                    ch=remote.ssh.invoke_shell(term='xterm-256color',width=cols,height=rows)
                    s['channel']=ch;ch.settimeout(2)
                    remote.ssh.get_transport().set_keepalive(15)
                    s['last']=time.monotonic()
                    if not valid():raise core.SyncError('登录已失效')
                return {'id':token,'root':cfg['root'],'home':home}
            except Exception:
                self.close(token);raise
        token=obj.get('id')
        if not isinstance(token,str):raise core.SyncError('无效终端会话')
        with self.lock:
            s=self.sessions.get(token)
            if not s or s['owner']!=owner:raise core.SyncError('终端会话不存在或已过期')
            s['last']=time.monotonic()
        if action=='close':
            self.close(token);return {'ok':True}
        with s['lock']:
            if s['closed'] or not valid():raise core.SyncError('会话已关闭')
            ch=s['channel']
            if not ch:raise core.SyncError('终端尚未连接')
            if action in ('permissions','chmod','properties'):
                remote=s['remote'];path=obj.get('path')
                if not isinstance(path,str) or not path:raise core.SyncError('请选择文件或目录')
                remote.verify(path,directory=obj.get('directory') is True)
                absolute=remote.absolute(path)
                info=remote.conn.lstat(absolute)
                if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):raise core.SyncError('不支持此路径类型')
                mode=stat.S_IMODE(info.st_mode)
                if action=='properties':
                    result={'path':absolute,'name':path.rsplit('/',1)[-1],'directory':stat.S_ISDIR(info.st_mode),'size':None if stat.S_ISDIR(info.st_mode) else info.st_size,'mode':mode,'uid':info.st_uid,'gid':info.st_gid,'modified':info.st_mtime}
                    if result['directory'] and obj.get('calculate') is True:
                        targets,skipped=permission_targets(remote,path);result.update(size=sum(x.st_size for _,x in targets if stat.S_ISREG(x.st_mode)),files=sum(stat.S_ISREG(x.st_mode) for _,x in targets),folders=sum(stat.S_ISDIR(x.st_mode) for _,x in targets)-1,skipped=skipped)
                    return result
                if action=='chmod':
                    value=obj.get('mode')
                    if obj.get('confirm') is not True or type(value) is not int or not 0<=value<=0o7777 or obj.get('previous')!=mode:raise core.SyncError('权限已变化或参数无效，请重新确认')
                    if obj.get('recursive') is True:
                        if not stat.S_ISDIR(info.st_mode):raise core.SyncError('仅目录支持递归权限')
                        targets,skipped=permission_targets(remote,path);changed=0
                        for a,old in reversed(targets):
                            try:
                                now=remote.conn.lstat(a)
                                if now.st_mode!=old.st_mode or remote.conn.normalize(a)!=a:raise core.SyncError('路径已变化')
                                remote.conn.chmod(a,value);changed+=1
                            except Exception as exc:raise core.SyncError('递归修改未完成，已修改 '+str(changed)+' 项：'+core.safe_error(exc)) from None
                        return {'mode':value,'uid':info.st_uid,'gid':info.st_gid,'changed':changed,'skipped':skipped}
                    remote.conn.chmod(absolute,value);mode=stat.S_IMODE(remote.conn.lstat(absolute).st_mode)
                return {'mode':mode,'uid':info.st_uid,'gid':info.st_gid}
            if action=='resize':
                cols,rows=self.size(obj);ch.resize_pty(width=cols,height=rows)
            elif action=='input':
                value=obj.get('data')
                if not isinstance(value,str) or len(value.encode('utf-8'))>16384:raise core.SyncError('终端输入过长')
                ch.sendall(value.encode('utf-8'))
            elif action!='poll':raise core.SyncError('未知终端操作')
            if action!='poll':return {'ok':True}
            output=bytearray()
            while ch.recv_ready() and len(output)<65536:
                chunk=ch.recv(min(16384,65536-len(output)))
                if not chunk:break
                output.extend(chunk)
            ended=(ch.closed or ch.exit_status_ready()) and not ch.recv_ready()
        if ended:self.close(token)
        return {'data':base64.b64encode(output).decode('ascii'),'closed':ended}

    @staticmethod
    def size(obj):
        cols,rows=obj.get('cols',80),obj.get('rows',24)
        if type(cols) is not int or type(rows) is not int or not 2<=cols<=500 or not 2<=rows<=300:raise core.SyncError('终端尺寸无效')
        return cols,rows
