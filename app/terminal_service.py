"""Authenticated SSH PTY sessions. No local shell, arbitrary host or credential input."""
import base64
import stat
import re
import secrets
import threading
import time
import socket
import struct
import sys
import terminal_jobs
import ssh_deadline
import storage_locks
import main as core
import server_storage as servers


def tmux_command(name):
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}',name):
        raise core.SyncError('Tmux 会话名称无效')
    return "command -v tmux >/dev/null 2>&1 || { echo 'tmux is not installed'; exit 127; }; exec tmux new-session -A -s ipsync-"+name

def terminal_limit(value):
    if type(value) is not int or not 1<=value<=12:raise core.SyncError('终端会话上限必须为1至12')
    return value

def permission_targets(remote,p):
    # Preflight the whole tree, never follow symbolic links or special files.
    import file_workspace as ws
    root=remote.absolute(p);targets=[];pending=[root];skipped=0;seen=set()
    while pending:
        a=pending.pop()
        if a in seen:raise core.SyncError('目录包含重复路径')
        seen.add(a)
        if len(seen)>2000:raise core.SyncError('递归操作最多2000项')
        if any(ws.internal_name(part) for part in a.split('/')):raise core.SyncError('目录包含内部保护数据，禁止递归权限修改')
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
    def __init__(self, console,principal=lambda:None):
        self.console=console
        self.lock=threading.RLock()
        self.sessions={};self.tickets={}
        self.closed=False
        self.jobs=terminal_jobs.Jobs(console,principal)
        threading.Thread(target=self.reap,daemon=True).start()

    def reap(self):
        while not self.console.stop.wait(2):
            with self.lock:
                now=time.monotonic();self.tickets={k:v for k,v in self.tickets.items() if v[2]>now}
                snapshot=list(self.sessions.items())
            expired=[token for token,s in snapshot if now-s['last']>s['idle'] or not s['valid']()]
            for token in expired:self.close(token)
        with self.lock:
            self.closed=True;tokens=list(self.sessions)
        for token in tokens:self.close(token)

    def close(self,token):
        with self.lock:s=self.sessions.pop(token,None)
        if s:
            s['closed']=True
            # Close transport outside the session registry lock. A blocked SFTP
            # request must not prevent other sessions from being created or read.
            try:
                if s.get('channel'):s['channel'].close()
            except Exception:pass
            try:
                if s.get('remote'):s['remote'].__exit__()
            except Exception:pass

    def revoke(self,owner):
        with self.lock:tokens=[token for token,s in self.sessions.items() if s['owner']==owner]
        for token in tokens:self.close(token)
        self.jobs.revoke(owner)

    def check_config(self,s,read_only=False):
        # Existing connection identity is frozen; display-only edits are harmless.
        if 'connection_seal' not in s:return
        if read_only and time.monotonic()-s.get('config_checked',0)<2:return
        try:
            with self.console.lock:cfg=servers.saved(self.console.data,s['profile_id'])
            if terminal_jobs.connection_seal(cfg)==s['connection_seal']:
                s['config_checked']=time.monotonic();return
        except Exception:pass
        raise core.SyncError('主机连接配置已变化，请关闭旧会话并重新连接')

    def wire_ticket(self,owner,token,s):
        ticket=secrets.token_urlsafe(32)
        with self.lock:
            if len(self.tickets)>=64:raise core.SyncError('实时连接请求过多')
            self.tickets[ticket]=(owner,token,time.monotonic()+20)
        return {'ticket':ticket}

    def consume_ticket(self,owner,ticket):
        with self.lock:
            entry=self.tickets.get(ticket)
            if not entry or entry[0]!=owner or entry[2]<=time.monotonic():raise core.SyncError('实时连接授权已失效')
            self.tickets.pop(ticket,None);token=entry[1];s=self.sessions.get(token)
            if not s or s['closed'] or s.get('wire'):raise core.SyncError('会话不可用或已存在实时连接')
            s['wire']=True
            return token,s

    def release_wire(self,s):
        with self.lock:s['wire']=False

    def reader(self,token,s):
        ch=s['channel']
        try:
            while not s['closed'] and not self.console.stop.is_set():
                if ch.recv_ready():
                    chunk=ch.recv(32768)
                    if not chunk:break
                    with s['buffer_lock']:
                        s['buffer'].extend(chunk);s['end']+=len(chunk)
                        excess=len(s['buffer'])-2*1024*1024
                        if excess>0:del s['buffer'][:excess]
                    continue
                if ch.closed or ch.exit_status_ready():break
                self.console.stop.wait(.035)
        except Exception:
            s['reason']='transport'
        finally:
            try:
                if not s['remote'].ssh.get_transport().is_active():s['reason']='transport'
            except Exception:s['reason']='transport'
            s['ended']=True

    def output(self,s,offset):
        if type(offset) is not int or offset<0:raise core.SyncError('终端输出位置无效')
        with s['buffer_lock']:
            end=s['end'];start=end-len(s['buffer'])
            if offset>end:raise core.SyncError('终端输出位置已失效')
            gap=offset<start;offset=max(offset,start)
            raw=bytes(s['buffer'][offset-start:offset-start+65536]);next_offset=offset+len(raw)
        return {'data':base64.b64encode(raw).decode('ascii'),'offset':next_offset,'gap':gap,'closed':s['ended'] and next_offset==end,'reason':s.get('reason','ended'),'more':next_offset<end,'tcp_rtt':self.tcp_rtt(s)}

    @staticmethod
    def tcp_rtt(s):
        # Linux TCP_INFO smoothed round-trip time to the actual SSH peer,
        # not browser/API duration. Other platforms report unavailable.
        if not sys.platform.startswith('linux') or not hasattr(socket,'TCP_INFO'):return None
        try:
            sock=s['remote'].ssh.get_transport().sock
            info=sock.getsockopt(socket.IPPROTO_TCP,socket.TCP_INFO,104)
            value=struct.unpack_from('=I',info,68)[0]
            return round(value/1000,2) if value else None
        except Exception:return None

    def shell_home(self,remote,s):
        ch=None;watch=None
        try:
            ch=remote.ssh.get_transport().open_session(timeout=2);ch.settimeout(2)
            watch=ssh_deadline.Watch(ch,2,lambda:s['closed'] or self.console.stop.is_set())
            ch.exec_command('printf "%s" "$HOME"');ch.shutdown_write()
            data=bytearray()
            while not watch.expired.is_set():
                if ch.recv_ready():
                    data.extend(ch.recv(4096))
                    if len(data)>4096:return None
                if ch.exit_status_ready() and not ch.recv_ready():
                    value=data.decode('utf-8','strict')
                    return value if ch.recv_exit_status()==0 and value.startswith('/') and not any(ord(c)<32 or ord(c)==127 for c in value) else None
                time.sleep(.025)
        except Exception:return None
        finally:
            if watch:watch.finish()
            if ch:
                try:ch.close()
                except Exception:pass
        return None

    def metrics(self,s):
        gate=s['metrics_lock']
        if not gate.acquire(blocking=False):raise core.SyncError('上次资源采集尚未完成')
        ch=None;watch=None
        try:
            transport=s['remote'].ssh.get_transport()
            ch=transport.open_session(timeout=5);ch.settimeout(5)
            watch=ssh_deadline.Watch(ch,8,lambda:s['closed'] or self.console.stop.is_set() or not s['valid']())
            ch.exec_command(terminal_jobs.METRICS_COMMAND);ch.shutdown_write()
            data=bytearray();deadline=time.monotonic()+8
            while time.monotonic()<deadline and not watch.expired.is_set():
                if s['closed'] or self.console.stop.is_set():raise core.SyncError('会话已关闭')
                if ch.recv_ready():
                    data.extend(ch.recv(16384))
                    if len(data)>131072:raise core.SyncError('采集结果过大')
                if ch.recv_stderr_ready():ch.recv_stderr(16384)
                if ch.exit_status_ready() and not ch.recv_ready() and not ch.recv_stderr_ready():
                    if watch.expired.is_set():break
                    if ch.recv_exit_status()!=0:raise core.SyncError('资源采集未成功完成')
                    return terminal_jobs.parse_metrics(data.decode('utf-8','replace'))
                time.sleep(.05)
            raise core.SyncError('资源采集超时')
        except Exception:
            if watch and watch.expired.is_set():raise core.SyncError('资源采集超时或会话已关闭') from None
            raise
        finally:
            if watch:watch.finish()
            try:
                if ch:ch.close()
            finally:gate.release()

    def overview_inspect(self,s,kind,valid):
        command=terminal_jobs.OVERVIEW_INSPECT.get(kind) if isinstance(kind,str) else None
        if command is None:raise core.SyncError('未知运维巡检项目')
        if s['closed'] or s['ended'] or not valid():raise core.SyncError('SSH 会话已结束或登录失效')
        gate=s['inspect_lock']
        if not gate.acquire(blocking=False):raise core.SyncError('上次巡检尚未完成，请稍后刷新')
        ch=None;watchdog=None;expired=threading.Event()
        try:
            transport=s['remote'].ssh.get_transport()
            ch=transport.open_session(timeout=5);ch.settimeout(3)
            # Bound exec acknowledgement as well as output reads.
            watchdog=ssh_deadline.Watch(ch,15,lambda:s['closed'] or s['ended'] or not valid() or self.console.stop.is_set())
            expired=watchdog.expired
            deadline=time.monotonic()+15
            ch.exec_command('LC_ALL=C; export LC_ALL; '+command);ch.shutdown_write()
            out=bytearray();err=bytearray();truncated=False
            def append(target,chunk,limit):
                nonlocal truncated
                remaining=limit-len(target)
                if len(chunk)>remaining:truncated=True
                target.extend(chunk[:remaining])
            while time.monotonic()<deadline and not expired.is_set():
                if s['closed'] or s['ended'] or not valid() or self.console.stop.is_set():raise core.SyncError('SSH 会话已结束或登录失效')
                if ch.recv_ready():append(out,ch.recv(16384),131072)
                if ch.recv_stderr_ready():append(err,ch.recv_stderr(16384),16384)
                if ch.exit_status_ready() and not ch.recv_ready() and not ch.recv_stderr_ready():
                    code=ch.recv_exit_status()
                    if expired.is_set():break
                    if s['closed'] or not valid():raise core.SyncError('SSH 会话已结束或登录失效')
                    return {'kind':kind,'exit_code':code,'stdout':out.decode('utf-8','replace'),'stderr':err.decode('utf-8','replace'),'truncated':truncated}
                time.sleep(.025)
            raise core.SyncError('运维巡检超时，请稍后刷新')
        except Exception:
            if expired.is_set():raise core.SyncError('运维巡检超时，请稍后刷新') from None
            raise
        finally:
            if watchdog:watchdog.finish()
            try:
                if ch:ch.close()
            finally:gate.release()

    def handle(self,owner,obj,valid):
        if not owner or not valid():raise core.SyncError('请重新登录')
        action=obj.get('action')
        if isinstance(action,str) and action.startswith(('batch_','commands_','inspect_')):return self.jobs.handle(owner,obj,valid)
        if action=='list':
            with self.lock:return {'sessions':[{'id':k,'profile_id':s['profile_id'],'ended':s['ended'],'idle':s['idle'],'tmux':s.get('tmux',''),'age':max(0,time.monotonic()-s.get('created',s['last'])),'inactive':max(0,time.monotonic()-s['last'])} for k,s in self.sessions.items() if s['owner']==owner and not s['closed'] and s.get('channel')]}
        if action=='open':
            ident=obj.get('profile_id')
            if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident):raise core.SyncError('无效主机')
            with self.console.lock:
                cfg=servers.saved(self.console.data,ident)
            if cfg.get('protocol')!='sftp' or not cfg.get('fingerprint'):raise core.SyncError('仅支持已验证主机指纹的 SFTP 连接，请先在 VPS 配置中测试')
            cols,rows=self.size(obj)
            idle=obj.get('idle',600)
            if type(idle) is not int or not 90<=idle<=3600:raise core.SyncError('后台保留时间必须为90至3600秒')
            limit=terminal_limit(obj.get('limit',8));tmux=obj.get('tmux','');command=tmux_command(tmux) if tmux!='' else None
            token=secrets.token_urlsafe(32)
            s={'created':time.monotonic(),'tmux':tmux,'owner':owner,'profile_id':ident,'idle':idle,'valid':valid,'last':time.monotonic(),'lock':threading.RLock(),'buffer_lock':threading.Lock(),'metrics_lock':threading.Lock(),'inspect_lock':threading.Lock(),'input_lock':threading.Lock(),'buffer':bytearray(),'end':0,'ended':False,'legacy_offset':0,'closed':False,'remote':None,'channel':None}
            with self.lock:
                if self.closed or len(self.sessions)>=16 or sum(x['owner']==owner for x in self.sessions.values())>=limit:raise core.SyncError('终端会话已达上限')
                if tmux and any(x['profile_id']==ident and x.get('tmux')==tmux and not x['ended'] for x in self.sessions.values()):raise core.SyncError('此 Tmux 会话已连接，请恢复或关闭旧连接')
                self.sessions[token]=s
            try:
                with s['lock']:
                    if s['closed']:raise core.SyncError('会话已关闭')
                    remote=servers.Remote(cfg,self.console.data,shell_only=True)
                    remote.__enter__();s['remote']=remote
                    if s['closed']:remote.__exit__();raise core.SyncError('会话已关闭')
                    # A disabled SFTP subsystem must not prevent SSH shell access.
                    # The terminal learns the actual working directory from OSC 7/prompt.
                    home=self.shell_home(remote,s)
                    ch=remote.ssh.get_transport().open_session(timeout=cfg['timeout'])
                    s['channel']=ch;ch.settimeout(2)
                    watch=ssh_deadline.Watch(ch,cfg['timeout'],lambda:s['closed'] or not valid() or self.console.stop.is_set())
                    try:
                        ch.get_pty(term='xterm-256color',width=cols,height=rows)
                        if command:ch.exec_command(command)
                        else:ch.invoke_shell()
                        if watch.expired.is_set():raise core.SyncError('SSH Shell 初始化超时')
                    except Exception:
                        if watch.expired.is_set():raise core.SyncError('SSH Shell 初始化超时或会话关闭') from None
                        raise
                    finally:watch.finish()
                    remote.ssh.get_transport().set_keepalive(15)
                    s['last']=time.monotonic()
                    if s['closed'] or not valid():remote.__exit__();raise core.SyncError('登录已失效或会话已关闭')
                    s.update(root=cfg['root'],home=home,config_seal=terminal_jobs.config_seal(cfg),connection_seal=terminal_jobs.connection_seal(cfg))
                    threading.Thread(target=self.reader,args=(token,s),daemon=True).start()
                return {'id':token,'root':cfg['root'],'home':home,'offset':0,'idle':idle,'tmux':tmux}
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
        try:self.check_config(s,read_only=action in ('poll','touch'))
        except Exception:
            self.close(token);raise
        if action=='overview_inspect':return self.overview_inspect(s,obj.get('kind'),valid)
        if action=='metrics':
            if s['ended']:raise core.SyncError('SSH 会话已结束')
            return self.metrics(s)
        if action=='touch':return {'ok':True,'closed':s['ended']}
        if action=='ws_ticket':return self.wire_ticket(owner,token,s)
        if action=='attach':
            if s['ended'] or not s.get('channel'):raise core.SyncError('SSH 会话已结束，请新建连接')
            with self.console.lock:cfg=servers.saved(self.console.data,s['profile_id'])
            if terminal_jobs.connection_seal(cfg)!=s.get('connection_seal',terminal_jobs.connection_seal(cfg)):raise core.SyncError('原主机配置已改变，请关闭旧会话并新建连接')
            # Same authenticated owner only. Start at oldest retained output.
            with s['buffer_lock']:offset=s['end']-len(s['buffer'])
            return {'id':token,'profile_id':s['profile_id'],'root':s['root'],'home':s['home'],'offset':offset,'idle':s['idle'],'tmux':s.get('tmux','')}
        if action=='poll':
            legacy='offset' not in obj
            result=self.output(s,obj.get('offset',s['legacy_offset']))
            if legacy:s['legacy_offset']=result['offset']
            return result
        with (s['input_lock'] if action in ('resize','input') else s['lock']):
            if s['closed'] or not valid():raise core.SyncError('会话已关闭')
            ch=s['channel']
            if not ch:raise core.SyncError('终端尚未连接')
            if action in ('permissions_inspect','permissions_batch','permissions','chmod','properties','rmrf_plan','rmrf_delete'):
                # File permissions use a separate SFTP transport, never the PTY.
                return self.file_operation(s,obj,valid)
            if s['ended']:raise core.SyncError('SSH 会话已结束')
            if action=='resize':
                cols,rows=self.size(obj);ch.resize_pty(width=cols,height=rows)
            elif action=='input':
                value=obj.get('data')
                if not isinstance(value,str) or len(value.encode('utf-8'))>16384:raise core.SyncError('终端输入过长')
                ch.sendall(value.encode('utf-8'))
            else:raise core.SyncError('未知终端操作')
            return {'ok':True}

    def file_operation(self,s,obj,valid):
        import file_workspace as ws
        import storage_manager as sm
        action=obj['action']
        with self.console.lock:cfg=servers.saved(self.console.data,s['profile_id'])
        if terminal_jobs.connection_seal(cfg)!=s['connection_seal']:raise core.SyncError('主机配置已变化，请重新连接')
        with storage_locks.acquire(self.console,('server',cfg)),sm.manual_storage(self.console,'server',cfg) as storage:
            with self.console.lock:
                if terminal_jobs.connection_seal(servers.saved(self.console.data,s['profile_id']))!=s['connection_seal']:raise core.SyncError('主机配置已变化，请重新连接')
            if s['closed'] or not valid():raise core.SyncError('会话已关闭')
            remote=storage.remote
            if action in ('rmrf_plan','rmrf_delete'):
                import terminal_rmrf
                return terminal_rmrf.handle(s,obj,remote,lambda:s['closed'] or s['ended'] or not valid() or self.console.stop.is_set())
            if action=='permissions_inspect':
                return self.permissions_inspect(s,obj,valid,remote)
            if action=='permissions_batch':
                return self.permissions_batch(s,obj,valid,remote)
            if action in ('permissions','chmod','properties'):
                path=ws.path(obj.get('path'))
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
                                if s['closed'] or not valid():raise core.SyncError('会话已关闭')
                                now=remote.conn.lstat(a)
                                if now.st_mode!=old.st_mode or remote.conn.normalize(a)!=a:raise core.SyncError('路径已变化')
                                remote.conn.chmod(a,value);changed+=1
                            except Exception as exc:raise core.SyncError('递归修改未完成，已修改 '+str(changed)+' 项：'+core.safe_error(exc)) from None
                        return {'mode':value,'uid':info.st_uid,'gid':info.st_gid,'changed':changed,'skipped':skipped}
                    remote.conn.chmod(absolute,value);mode=stat.S_IMODE(remote.conn.lstat(absolute).st_mode)
                return {'mode':mode,'uid':info.st_uid,'gid':info.st_gid}

    @staticmethod
    def permission_item(remote,item):
        import file_workspace as ws
        if not isinstance(item,dict) or not isinstance(item.get('path'),str) or not item['path']:raise core.SyncError('文件路径无效')
        p=ws.path(item['path'])
        remote.verify(p,directory=item.get('directory') is True);absolute=remote.absolute(p)
        now=remote.conn.lstat(absolute)
        if not (stat.S_ISREG(now.st_mode) or stat.S_ISDIR(now.st_mode)) or stat.S_ISDIR(now.st_mode)!=(item.get('directory') is True) or remote.conn.normalize(absolute)!=absolute:raise core.SyncError('路径类型已变化或包含链接、特殊文件')
        return p,absolute,now

    def permissions_inspect(self,s,obj,valid,remote):
        items=obj.get('items')
        if not isinstance(items,list) or not 1<=len(items)<=200:raise core.SyncError('请选择1至200个权限修改对象')
        values=[];seen=set()
        for item in items:
            if s['closed'] or not valid():raise core.SyncError('会话已关闭')
            p,absolute,now=self.permission_item(remote,item)
            if absolute in seen:raise core.SyncError('重复路径')
            seen.add(absolute)
            values.append({'path':p,'directory':stat.S_ISDIR(now.st_mode),'mode':stat.S_IMODE(now.st_mode),'uid':now.st_uid,'gid':now.st_gid})
        return {'items':values}

    def permissions_batch(self,s,obj,valid,remote):
        items=obj.get('items');mode=obj.get('mode');uid=obj.get('uid');gid=obj.get('gid');recursive=obj.get('recursive',False)
        if obj.get('confirm') is not True or not isinstance(items,list) or not 1<=len(items)<=200:raise core.SyncError('请确认1至200个权限修改对象')
        if mode is None and uid is None and gid is None:raise core.SyncError('没有修改项目')
        if mode is not None and (type(mode) is not int or not 0<=mode<=0o7777):raise core.SyncError('八进制权限无效')
        if (uid is None)!=(gid is None) or uid is not None and any(type(x) is not int or not 0<=x<=2147483647 for x in (uid,gid)):raise core.SyncError('UID/GID无效')
        if type(recursive) is not bool or recursive and (len(items)!=1 or mode is None or not isinstance(items[0],dict) or items[0].get('directory') is not True):
            raise core.SyncError('递归仅支持单个目录的权限修改')
        plans=[];seen=set()
        def inspect(item):
            p,absolute,now=self.permission_item(remote,item)
            if [stat.S_IMODE(now.st_mode),now.st_uid,now.st_gid]!=item.get('previous'):raise core.SyncError('权限或属主已变化')
            return p,absolute
        for item in items:
            if s['closed'] or not valid():raise core.SyncError('会话已关闭')
            p,absolute=inspect(item)
            if absolute in seen:raise core.SyncError('重复路径')
            seen.add(absolute);plans.append(item)
        if recursive:
            item=plans[0];p,root=inspect(item)
            targets,skipped=permission_targets(remote,p)
            inspect(item)  # Recheck the root after the recursive preflight.
            changed=0
            for absolute,old in reversed(targets):
                try:
                    if s['closed'] or not valid():raise core.SyncError('会话已关闭')
                    now=remote.conn.lstat(absolute)
                    if now.st_mode!=old.st_mode or remote.conn.normalize(absolute)!=absolute:raise core.SyncError('路径已变化')
                    if absolute==root:
                        inspect(item)
                        # Ownership applies to the selected directory only, not descendants.
                        if uid is not None:remote.conn.chown(absolute,uid,gid)
                    remote.conn.chmod(absolute,mode);changed+=1
                except Exception as exc:raise core.SyncError('递归修改部分完成 '+str(changed)+' 项；当前项可能已修改：'+core.safe_error(exc)) from None
            return {'changed':changed,'skipped':skipped,'items':[item['path']]}
        changed=[]
        for item in plans:
            if s['closed'] or not valid():raise core.SyncError('会话已结束，已完成 '+str(len(changed))+' 项')
            try:
                _,absolute=inspect(item)
                if uid is not None:remote.conn.chown(absolute,uid,gid)
                if mode is not None:remote.conn.chmod(absolute,mode)
                changed.append(item['path'])
            except Exception as exc:raise core.SyncError('批量操作部分完成 '+str(len(changed))+' 项；当前项可能已修改：'+core.safe_error(exc)) from None
        return {'changed':len(changed),'items':changed}

    @staticmethod
    def size(obj):
        cols,rows=obj.get('cols',80),obj.get('rows',24)
        if type(cols) is not int or type(rows) is not int or not 2<=cols<=500 or not 2<=rows<=300:raise core.SyncError('终端尺寸无效')
        return cols,rows
