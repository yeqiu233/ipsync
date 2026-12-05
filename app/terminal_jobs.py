"""Bounded non-interactive SSH jobs and versioned command library.
No command is retried automatically after an uncertain result."""
import concurrent.futures
import contextlib
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
import main as core
import server_storage as servers
import ssh_deadline

LIMIT=256*1024
METRICS_COMMAND="LC_ALL=C; export LC_ALL; printf '\\n@@cpu\\n'; head -n 1 /proc/stat; printf '\\n@@mem\\n'; cat /proc/meminfo; printf '\\n@@load\\n'; cat /proc/loadavg; printf '\\n@@uptime\\n'; cat /proc/uptime; printf '\\n@@net\\n'; cat /proc/net/dev; printf '\\n@@disk\\n'; df -Pk; printf '\\n@@system\\n'; uname -srmo; printf '\\n@@model\\n'; grep -m 1 -E '^(model name|Hardware|Processor)[[:space:]]*:' /proc/cpuinfo; printf '\\n@@processes\\n'; ps -eo pid=,pcpu=,pmem=,comm= --sort=-pcpu 2>/dev/null | head -n 8"

def fail(message):raise core.SyncError(message)
def dump(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'))
def config_seal(cfg):
    return hashlib.sha256(json.dumps(cfg,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def connection_seal(cfg):
    return config_seal({k:v for k,v in cfg.items() if k not in ('label','group','description')})

INSPECT={
 'system':"uname -a; uptime; cat /proc/loadavg; cat /proc/uptime; cat /proc/meminfo; df -Pk; cat /proc/stat; cat /proc/net/dev; lscpu",
 'processes':"ps -eo pid,ppid,user,pcpu,pmem,stat,comm --sort=-pcpu | head -n 101",
 'services':"systemctl list-units --type=service --all --no-pager --plain",
 'docker':"docker ps -a --no-trunc",
 'ports':"ss -lntup",
 'logs':"journalctl -n 100 --no-pager",
 'network':"ip -brief address; ip route; ss -tunap"
}
# Dashboard inspections run on the existing authenticated SSH transport.
# Never accept a command, hostname or shell argument from the browser.
OVERVIEW_INSPECT={
 'docker':"docker ps -a --format '{{json .}}'",
 'ports':"if command -v ss >/dev/null 2>&1; then ss -lntup; else netstat -lntup; fi",
 'logs':"if command -v journalctl >/dev/null 2>&1; then journalctl -n 100 --no-pager; elif [ -r /var/log/syslog ]; then tail -n 100 /var/log/syslog; elif [ -r /var/log/messages ]; then tail -n 100 /var/log/messages; else printf '%s\\n' 'No readable system log available' >&2; exit 1; fi",
 'services':"if command -v systemctl >/dev/null 2>&1; then systemctl list-units --type=service --all --no-pager --plain; else service --status-all; fi",
 'processes':"ps -eo pid,ppid,user,pcpu,pmem,stat,comm --sort=-pcpu",
 'network':"printf '%s\\n' '@@ADDRESS'; ip -brief address && printf '%s\\n' '@@ROUTE' && ip route && printf '%s\\n' '@@SOCKET' && ss -tunap"
}
BUILTINS=[
 {'name':'系统负载','command':'uptime','group':'Linux'},
 {'name':'磁盘空间','command':'df -h','group':'Linux'},
 {'name':'内存使用','command':'free -h','group':'Linux'},
 {'name':'Docker 容器','command':'docker ps -a','group':'Docker'},
 {'name':'系统服务','command':'systemctl list-units --type=service --state=running --no-pager','group':'systemd'},
 {'name':'Tailscale 状态','command':'tailscale status','group':'网络'},
 {'name':'sing-box 状态','command':'systemctl status sing-box --no-pager','group':'网络'},
 {'name':'监听端口','command':'ss -lntup','group':'网络'}
]

def parse_metrics(raw):
    parts={};section=''
    for line in raw.splitlines():
        if line in ('@@cpu','@@mem','@@load','@@uptime','@@net','@@disk','@@system','@@model','@@processes'):section=line[2:];parts[section]=[]
        elif section:parts[section].append(line)
    result={'time':time.monotonic(),'disks':[],'network':{},'system':' '.join(parts.get('system',[]))[:300],'cpu_model':' '.join(parts.get('model',[]))[:300]}
    try:
        values=[int(x) for x in parts['cpu'][0].split()[1:9]]
        if len(values)>=5:result['cpu_total']=sum(values);result['cpu_idle']=values[3]+values[4]
    except (KeyError,IndexError,ValueError):pass
    try:
        mem={x.split(':',1)[0]:int(x.split(':',1)[1].split()[0])*1024 for x in parts['mem'] if ':' in x and x.split(':',1)[1].strip()}
        result['memory_total']=mem['MemTotal'];result['memory_available']=mem.get('MemAvailable')
        result['swap_total']=mem.get('SwapTotal');result['swap_free']=mem.get('SwapFree')
    except (KeyError,IndexError,ValueError):pass
    try:result['load']=[float(x) for x in parts['load'][0].split()[:3]]
    except (KeyError,IndexError,ValueError):pass
    try:result['uptime']=float(parts['uptime'][0].split()[0])
    except (KeyError,IndexError,ValueError):pass
    for line in parts.get('net',[]):
        if ':' not in line:continue
        name,rest=line.split(':',1);values=rest.split()
        try:
            if len(values)>=16:result['network'][name.strip()]=[int(values[0]),int(values[8])]
        except ValueError:pass
    for line in parts.get('disk',[])[1:101]:
        values=line.split(None,5)
        if len(values)!=6:continue
        try:result['disks'].append({'filesystem':values[0],'total':int(values[1])*1024,'used':int(values[2])*1024,'available':int(values[3])*1024,'mount':values[5]})
        except ValueError:pass
    result['processes']=[]
    for line in parts.get('processes',[])[:8]:
        values=line.split(None,3)
        if len(values)!=4:continue
        try:
            pid=int(values[0]);cpu=float(values[1]);memory=float(values[2])
            if pid>0 and 0<=cpu<100000 and 0<=memory<=100:result['processes'].append({'pid':pid,'cpu':cpu,'memory':memory,'name':values[3][:160]})
        except ValueError:pass
    return result

class Jobs:
    def __init__(self,console,principal=lambda:None):
        self.console=console;self.principal=principal;self.lock=threading.RLock();self.cancel={};self.owners={};self.valid={};self.detached=set();self.wake=threading.Event()
        self.path=Path(console.data)/'terminal-jobs.sqlite3'
        with self.db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,owner TEXT,state TEXT,payload TEXT); CREATE TABLE IF NOT EXISTS library(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT,payload TEXT); CREATE TABLE IF NOT EXISTS versions(revision TEXT PRIMARY KEY,time REAL,payload TEXT);')
            for row in db.execute("SELECT id,payload FROM jobs WHERE state IN ('queued','running')").fetchall():
                j=json.loads(row[1]);ident=j['id']
                if j['state']=='queued' and j.get('persistent') is True and j.get('principal') and j['principal']==self.principal() and j.get('run_at',0)>=time.time()-300 and all(t['state']=='queued' for t in j['targets']):
                    self.cancel[ident]=threading.Event();self.owners[ident]=j['owner'];self.detached.add(ident)
                    self.valid[ident]=self.persistent_valid(j);continue
                j['state']='interrupted'
                for item in j['targets']:
                    if item['state']=='queued':item.update(state='cancelled',message='服务重启，尚未执行；不会自动重放')
                    elif item['state']=='running':item.update(state='unknown',message='服务重启，执行结果未确认')
                self.save(db,j)
        try:os.chmod(self.path,0o600)
        except OSError:pass
        threading.Thread(target=self.loop,daemon=True,name='terminal-jobs').start()
    @contextlib.contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=15)
        try:
            with db:yield db
        finally:db.close()
    def save(self,db,j):db.execute('INSERT OR REPLACE INTO jobs VALUES(?,?,?,?)',(j['id'],j['owner'],j['state'],dump(j)))
    def public(self,j):
        return {**{k:v for k,v in j.items() if k not in ('owner','principal','targets')},'targets':[{k:v for k,v in t.items() if k not in ('seal','connection_seal')} for t in j['targets']]}
    def persistent_valid(self,j):
        return lambda:bool(j.get('principal')) and j['principal']==self.principal()
    def accessible(self,j,owner):
        return j['owner']==owner or bool(j.get('principal')) and j['principal']==self.principal()
    def revoke(self,owner):
        with self.lock:
            for ident,value in list(self.owners.items()):
                if value==owner and ident not in self.detached:self.cancel[ident].set()
    def config(self,ident):
        if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{20}',ident):fail('主机标识无效')
        with self.console.lock:cfg=servers.saved(self.console.data,ident)
        if cfg.get('protocol')!='sftp' or not cfg.get('fingerprint'):fail('仅支持已验证 SSH 主机')
        return cfg
    def enqueue(self,owner,obj,valid):
        ids=obj.get('hosts');command=obj.get('command');timeout=obj.get('timeout',60);workers=obj.get('workers',1)
        if obj.get('confirm') is not True:fail('请核对命令及目标后确认')
        if not isinstance(ids,list) or not 1<=len(ids)<=16 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):fail('请选择1至16个不同主机')
        if not isinstance(command,str) or not command.strip() or len(command.encode())>16384 or '\x00' in command:fail('命令为空或过长')
        if type(timeout) is not int or not 5<=timeout<=600 or type(workers) is not int or not 1<=workers<=4:fail('执行参数无效')
        run_at=obj.get('run_at')
        if run_at is None:run_at=time.time()
        if type(run_at) not in (int,float) or not time.time()-60<=run_at<=time.time()+86400:fail('计划执行时间必须在未来24小时以内')
        persistent=obj.get('persistent') is True
        principal=self.principal()
        if persistent and (not principal or obj.get('persistent_confirm') is not True):fail('请明确确认退出登录后仍执行计划任务')
        targets=[]
        for ident in ids:
            cfg=self.config(ident);targets.append(dict(profile_id=ident,label=cfg.get('label',ident),seal=config_seal(cfg),connection_seal=connection_seal(cfg),state='queued'))
        j=dict(id=secrets.token_hex(16),owner=owner,principal=principal,persistent=persistent,command=command,timeout=timeout,workers=workers,state='queued',created=time.time(),run_at=run_at,targets=targets)
        with self.lock,self.db() as db:
            if db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]>=16:fail('批量任务队列已满')
            self.save(db,j);self.cancel[j['id']]=threading.Event();self.owners[j['id']]=owner
            self.valid[j['id']]=self.persistent_valid(j) if persistent else valid
            if persistent:self.detached.add(j['id'])
        self.wake.set();return self.public(j)
    def loop(self):
        while not self.console.stop.is_set():
            try:
                with self.lock,self.db() as db:
                    j=None
                    for (raw,) in db.execute("SELECT payload FROM jobs WHERE state='queued' ORDER BY rowid").fetchall():
                        candidate=json.loads(raw);ident=candidate['id']
                        if candidate.get('persistent') and candidate.get('run_at',0)<time.time()-300:self.cancel[ident].set()
                        if self.cancel[ident].is_set() or not self.valid[ident]() or candidate.get('run_at',0)<=time.time():j=candidate;break
                    if j:j['state']='running';self.save(db,j)
                if not j:self.wake.wait(.5);self.wake.clear();continue
                self.run(j)
            except Exception as exc:core.LOG.warning('终端任务队列异常：%s',core.safe_error(exc));self.console.stop.wait(1)
    def run(self,j):
        ident=j['id'];cancel=self.cancel[ident];valid=self.valid[ident]
        def stopped():return cancel.is_set() or self.console.stop.is_set() or not valid()
        def update(t,**fields):
            with self.lock,self.db() as db:t.update(fields);self.save(db,j)
        def run_one(t):
            if stopped():update(t,state='cancelled',message='执行前取消');return
            start=time.monotonic();update(t,state='running')
            out=bytearray();err=bytearray();truncated=False
            try:
                cfg=self.config(t['profile_id'])
                if (connection_seal(cfg)!=t['connection_seal'] if t.get('connection_seal') else config_seal(cfg)!=t['seal']):fail('主机配置已变化，禁止执行')
                cfg={**cfg,'timeout':min(cfg['timeout'],j['timeout'])}
                with servers.Remote(cfg,self.console.data,shell_only=True) as remote:
                    if stopped():update(t,state='cancelled',message='执行前取消');return
                    transport=remote.ssh.get_transport()
                    ch=transport.open_session(timeout=min(cfg['timeout'],10))
                    watch=ssh_deadline.Watch(ch,max(0,j['timeout']-(time.monotonic()-start)),stopped)
                    try:
                        ch.settimeout(min(10,j['timeout']));ch.exec_command(j['command']);ch.shutdown_write()
                        while True:
                            if watch.expired.is_set() or stopped() or time.monotonic()-start>=j['timeout']:
                                update(t,state='unknown',message='取消或超时，已关闭通道；远程进程可能仍在运行');break
                            for ready,recv,buf in ((ch.recv_ready,ch.recv,out),(ch.recv_stderr_ready,ch.recv_stderr,err)):
                                if ready():
                                    data=recv(32768);left=max(0,LIMIT-len(buf));buf.extend(data[:left]);truncated=truncated or len(data)>left
                            if ch.exit_status_ready() and not ch.recv_ready() and not ch.recv_stderr_ready():
                                code=ch.recv_exit_status()
                                state='success' if code==0 else 'unknown' if code<0 else 'failed'
                                update(t,state=state,exit_code=code,message='已返回退出状态' if code>=0 else '远程退出状态不明');break
                            if stopped() or time.monotonic()-start>=j['timeout']:
                                update(t,state='unknown',message='取消或超时，已关闭通道；远程进程可能仍在运行');break
                            time.sleep(.05)
                    finally:
                        watch.finish();ch.close()
            except Exception as exc:update(t,state='unknown',message='取消或超时，远程执行结果未确认' if stopped() or time.monotonic()-start>=j['timeout'] else core.safe_error(exc))
            finally:update(t,stdout=out.decode('utf-8','replace'),stderr=err.decode('utf-8','replace'),truncated=truncated,elapsed=round(time.monotonic()-start,3))
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=j['workers']) as pool:list(pool.map(run_one,j['targets']))
        finally:
            with self.lock,self.db() as db:
                j['state']='success' if all(x['state']=='success' for x in j['targets']) else 'finished'
                j['ended']=time.time();self.save(db,j);self.cancel.pop(ident,None);self.owners.pop(ident,None);self.valid.pop(ident,None);self.detached.discard(ident)
                db.execute("DELETE FROM jobs WHERE id IN (SELECT id FROM jobs WHERE state NOT IN ('queued','running') ORDER BY rowid DESC LIMIT -1 OFFSET 100)")
    def library(self,obj):
        action=obj['action']
        with self.lock,self.db() as db:
            row=db.execute('SELECT revision,payload FROM library WHERE id=1').fetchone()
            revision=row[0] if row else '';commands=json.loads(row[1]) if row else []
            if action=='commands_get':return {'revision':revision,'commands':commands,'builtins':BUILTINS}
            if action=='commands_versions':return {'versions':[{'revision':r,'time':t} for r,t in db.execute('SELECT revision,time FROM versions ORDER BY time DESC LIMIT 20')]}
            if action=='commands_version':
                old=db.execute('SELECT payload FROM versions WHERE revision=?',(obj.get('revision'),)).fetchone()
                if not old:fail('历史版本不存在')
                return {'commands':json.loads(old[0])}
            if action!='commands_save' or obj.get('confirm') is not True or obj.get('revision')!=revision:fail('命令库版本已变化或未确认')
            items=obj.get('commands')
            if not isinstance(items,list) or len(items)>5000 or len(dump(items).encode())>384*1024:fail('命令库过大')
            clean=[]
            for item in items:
                if not isinstance(item,dict):fail('命令格式无效')
                entry={}
                for k,limit in (('name',200),('command',16384),('group',100),('notes',1000),('tags',500),('host',128),('host_group',100)):
                    value=item.get(k,'')
                    if not isinstance(value,str) or len(value)>limit or '\x00' in value:fail('命令字段无效')
                    entry[k]=value
                if not entry['name'].strip() or not entry['command'].strip():fail('命令名称或内容为空')
                entry['favorite']=item.get('favorite') is True
                for key in ('uses','last_used'):
                    value=item.get(key,0)
                    if type(value) is not int or not 0<=value<=2**53-1:fail('命令使用统计无效')
                    entry[key]=value
                clean.append(entry)
            if row:db.execute('INSERT OR REPLACE INTO versions VALUES(?,?,?)',(revision,time.time(),row[1]))
            rev=secrets.token_hex(16);db.execute('INSERT OR REPLACE INTO library VALUES(1,?,?)',(rev,dump(clean)))
            db.execute('DELETE FROM versions WHERE revision IN (SELECT revision FROM versions ORDER BY time DESC LIMIT -1 OFFSET 20)')
            return {'revision':rev,'commands':clean}
    def handle(self,owner,obj,valid):
        action=obj['action']
        if action.startswith('commands_'):return self.library(obj)
        if action=='batch_create':return self.enqueue(owner,obj,valid)
        if action=='inspect_create':
            command=INSPECT.get(obj.get('kind'))
            if command is None:fail('未知巡检项目')
            return self.enqueue(owner,{**obj,'command':command,'workers':1,'timeout':30},valid)
        if action=='batch_list':
            with self.lock,self.db() as db:
                # Full output is read separately, avoiding enormous list responses.
                rows=[]
                for (raw,) in db.execute('SELECT payload FROM jobs ORDER BY rowid DESC LIMIT 116'):
                    internal=json.loads(raw)
                    if not self.accessible(internal,owner):continue
                    if len(rows)>=50:break
                    j=self.public(internal);j['targets']=[{k:v for k,v in t.items() if k not in ('stdout','stderr')} for t in j['targets']];rows.append(j)
                return {'jobs':rows}
        with self.lock,self.db() as db:
            row=db.execute('SELECT payload FROM jobs WHERE id=?',(obj.get('id'),)).fetchone()
            if not row:fail('批量任务不存在')
            j=json.loads(row[0])
            if not self.accessible(j,owner):fail('批量任务不存在')
            if action=='batch_detail':return self.public(j)
            if action=='batch_cancel':
                if j['id'] not in self.cancel:fail('任务已结束')
                self.cancel[j['id']].set();return {'ok':True}
            if action=='batch_retry':
                if j['state'] not in ('finished','interrupted'):fail('任务尚未结束')
                ident=obj.get('host')
                target=next((t for t in j['targets'] if t['profile_id']==ident and t['state']!='success'),None)
                if not target:fail('请选择未成功主机')
                if obj.get('confirm') is not True:fail('请确认上次命令可能已执行')
                return self.enqueue(owner,dict(hosts=[ident],command=j['command'],timeout=j['timeout'],workers=1,confirm=True),valid)
            fail('未知终端任务')
