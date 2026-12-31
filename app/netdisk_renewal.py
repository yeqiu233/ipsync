"""Low-frequency, server-side maintenance of saved netdisk authorizations."""
import base64
import json
import time
from pathlib import Path

import main as core
import netdisk as nd
import storage_locks
from netdisk_storage import revision

DEFAULT={'enabled':True,'hours':12}
SETTINGS='netdisk-renewal-settings.json'
STATE='netdisk-renewal-state.json'


def validate_policy(value):
    if not isinstance(value,dict) or set(value)!=set(DEFAULT) or type(value['enabled']) is not bool or type(value['hours']) is not int or not 1<=value['hours']<=168:
        raise core.SyncError('自动续期时间须为 1 至 168 个整数小时')
    return dict(value)


def read_policy(console):
    try:return validate_policy(json.loads((Path(console.data)/SETTINGS).read_text(encoding='utf-8')))
    except FileNotFoundError:return dict(DEFAULT)
    except (OSError,ValueError,core.SyncError):
        # Corrupt settings must not unexpectedly enable password login.
        return {'enabled':False,'hours':12}


def tianyi_login(cfg,stop):
    """Use only the saved user's password and the provider's existing login flow."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import padding,rsa
    from netdisk_auth import Flow
    flow=Flow('tianyi','background-renewal',None)
    check=flow.check
    def check_running():
        if stop():raise core.SyncError('自动续期已暂停')
        check()
    flow.check=check_running
    try:
        if stop():raise core.SyncError('自动续期已暂停')
        flow.start_password()
        if stop():raise core.SyncError('自动续期已暂停')
        key=serialization.load_der_public_key(base64.b64decode(flow.password_key,validate=True))
        if not isinstance(key,rsa.RSAPublicKey) or not 1024<=key.key_size<=8192:
            raise core.SyncError('天翼登录公钥无效')
        def encrypt(value):return key.encrypt(value.encode('utf-8'),padding.PKCS1v15()).hex()
        flow.submit_password({'username_cipher':encrypt(cfg['login_username']),'password_cipher':encrypt(cfg['login_password'])})
        if flow.state!='ready' or not flow.credential:raise core.SyncError('天翼重新登录未通过验证')
        # Flow.verify has already checked the official authenticated file API.
        from netdisk_auth import UA
        return {**cfg,'credential':flow.credential,'user_agent':UA}
    finally:flow.close()


class Manager:
    def __init__(self,console):
        self.console=console
        self.path=Path(console.data)/STATE
        self.running=False
        try:
            self.state=json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(self.state,dict) or not isinstance(self.state.get('entries'),dict):raise ValueError()
        except (OSError,ValueError):self.state={'entries':{}}

    def persist(self):
        core.atomic_write(self.path,json.dumps(self.state,ensure_ascii=False).encode())

    def policy(self):
        """Called under console.lock. A changed interval starts a new countdown."""
        policy=read_policy(self.console)
        if self.state.get('policy')!=policy or policy['enabled'] and not isinstance(self.state.get('next_at'),(int,float)):
            self.state.update(policy=policy,next_at=time.time()+policy['hours']*3600 if policy['enabled'] else None)
            self.persist()
        return policy

    def status(self):
        with self.console.lock:
            policy=self.policy()
            configs=nd.records(self.console)
            entries={}
            for ident,cfg in configs.items():
                row=self.state['entries'].get(ident)
                if isinstance(row,dict) and row.get('revision')==revision(cfg):
                    entries[ident]={k:row.get(k) for k in ('state','checked_at','message')}
            return {**policy,'running':self.running,'next_at':self.state.get('next_at'),'last_at':self.state.get('last_at'),'entries':entries}

    def handle(self,obj):
        if obj.get('action')=='renewal_status':
            return self.status()
        if obj.get('action')!='renewal_save' or set(obj)-{'action','enabled','hours'}:
            raise core.SyncError('自动续期设置无效')
        policy=validate_policy({k:obj.get(k) for k in DEFAULT})
        with self.console.lock:
            core.atomic_write(Path(self.console.data)/SETTINGS,json.dumps(policy).encode())
            return self.status()

    def stopped(self):
        return self.console.stop.is_set() or not read_policy(self.console)['enabled']

    def update(self,ident,rev,state,message,blocked=None):
        with self.console.lock:
            current=nd.records(self.console).get(ident)
            if current is None or revision(current)!=rev:return
            if blocked is None:
                previous=self.state['entries'].get(ident,{})
                blocked=isinstance(previous,dict) and previous.get('revision')==rev and previous.get('blocked') is True
            self.state['entries'][ident]={'revision':rev,'checked_at':time.time(),'state':state,'message':message,'blocked':blocked}
            self.persist()

    def check_one(self,ident,original):
        rev=revision(original)
        deadline=time.monotonic()+2
        try:
            with storage_locks.acquire(self.console,('netdisk',original),stop=lambda:self.stopped() or time.monotonic()>=deadline):
                if self.stopped():return
                cfg=nd.saved(self.console,ident)
                if revision(cfg)!=rev:return
                if not nd.has_credentials(cfg):
                    self.update(ident,rev,'reauth','尚未授权，请手动登录');return
                with self.console.lock:
                    prev=self.state['entries'].get(ident,{})
                    if not isinstance(prev,dict):prev={}
                    blocked=prev.get('revision')==rev and prev.get('blocked') is True
                from netdisk_auth import LoginRejected
                new=cfg;state='ok';message='登录状态正常';keep_blocked=False
                try:
                    with nd.Client(cfg) as c:
                        try:c.connection_status()
                        finally:new=c.cfg
                    if new.get('credential')!=cfg.get('credential') or new.get('refresh_token')!=cfg.get('refresh_token'):
                        state='renewed';message='登录凭据已自动更新'
                except nd.AuthExpired:
                    if cfg['provider']=='tianyi' and cfg.get('login_username') and cfg.get('login_password') and not blocked and not self.stopped():
                        try:
                            new=tianyi_login(cfg,self.stopped)
                            state='renewed';message='天翼账号已重新登录，Cookie 已更新'
                        except (LoginRejected,nd.AuthExpired):
                            state='reauth';message='天翼要求重新验证或密码有误，请手动授权';keep_blocked=True
                        except Exception:
                            state='error';message='天翼自动登录暂未完成，下次检查时重试'
                    else:
                        state='reauth';message='登录已失效，请手动重新授权';keep_blocked=blocked
                except Exception:
                    state='error';message='暂无法确认登录状态，请检查网络或授权';keep_blocked=blocked
                # Persist a successful refresh-token rotation even when the
                # following read fails; never overwrite a newer manual edit.
                if new!=cfg:
                    with self.console.lock:
                        records=nd.records(self.console)
                        if records.get(ident)!=cfg:return
                        new=dict(new);new['workspace_revision']=rev
                        records[ident]=new;nd.persist(self.console,records)
                self.update(ident,rev,state,message,keep_blocked)
        except RuntimeError:
            if not self.stopped():self.update(ident,rev,'busy','连接正在传输，本次跳过')
        except Exception:
            if not self.stopped():self.update(ident,rev,'error','检查暂未完成，请稍后重试')

    def tick(self):
        with self.console.lock:
            policy=self.policy()
            if self.running or self.stopped() or not policy['enabled'] or self.state['next_at']>time.time():return
            now=time.time()
            self.state.update(last_at=now,next_at=now+policy['hours']*3600)
            configs=nd.records(self.console)
            self.state['entries']={i:r for i,r in self.state['entries'].items() if i in configs}
            self.persist()
            self.running=True
        try:
            for ident,cfg in configs.items():
                if self.stopped():break
                self.check_one(ident,cfg)
        finally:
            with self.console.lock:self.running=False

    def loop(self):
        while not self.console.stop.is_set():
            try:self.tick()
            except Exception as exc:core.LOG.warning('网盘自动续期检查失败：%s',type(exc).__name__)
            if self.console.stop.wait(15):break
