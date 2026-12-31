"""Saved remote server connections. Never expose secrets or execute remote commands."""
import base64
import contextlib
import errno
import ftplib
import hashlib
import io
import json
import os
import platform
import posixpath
import re
import secrets
import shutil
import ssl
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
import main as core
import file_browser as browse

PROTOCOLS = ('ftp', 'ftps', 'sftp', 'smb')
MAX_BYTES = float('inf')  # compatibility alias; server determines file limits
PACKAGE = 'paramiko==5.1.0'
_dep_lock = threading.Lock()
_dep_state = {}


def dependency(data, start=False):
    """Install wheels into a versioned persistent directory, not the image."""
    if os.name=='nt' and os.environ.get('IPSYNC_WINDOWS')=='1':
        try:
            import paramiko
            return 'ready' if paramiko.__version__==PACKAGE.split('==')[1] else 'error'
        except ImportError:return 'error'
    root = Path(data)/'python-packages'/('paramiko-5.1.0-'+sys.implementation.cache_tag+'-'+platform.machine())
    key = str(root)
    with _dep_lock:
        if (root/'.ready').is_file():
            if str(root) not in sys.path: sys.path.append(str(root))
            return 'ready'
        current = _dep_state.get(key, ('missing',0))
        if start and current[0] != 'installing' and (current[0]=='missing' or time.monotonic()-current[1]>60):
            _dep_state[key] = ('installing',time.monotonic())
            def worker():
                status='error'
                try:
                    root.parent.mkdir(parents=True, exist_ok=True)
                    with tempfile.TemporaryDirectory(dir=root.parent,prefix='wheel-') as d:
                        target=Path(d)/'packages'
                        env={k:v for k,v in os.environ.items() if not k.startswith(('PIP_','PYTHONPATH'))}
                        env['PIP_CONFIG_FILE']=os.devnull
                        subprocess.run([sys.executable,'-m','pip','--isolated','install','--disable-pip-version-check','--no-input','--no-cache-dir','--only-binary=:all:','--index-url','https://pypi.org/simple','--target',str(target),PACKAGE],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=240,check=True)
                        subprocess.run([sys.executable,'-I','-c','import sys;sys.path.insert(0,sys.argv[1]);import paramiko',str(target)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,check=True)
                        (target/'.ready').write_text(PACKAGE)
                        if root.exists(): shutil.rmtree(root)
                        os.replace(target,root)
                        status='ready'
                except Exception: pass
                finally:
                    with _dep_lock: _dep_state[key]=(status,time.monotonic())
            threading.Thread(target=worker,daemon=True,name='sftp-dependency').start()
            return 'installing'
        return current[0]


def profiles(data):
    p=Path(data)/'server-connections.json'
    if not p.exists():return {}
    try:
        obj=json.loads(p.read_text())
        if not isinstance(obj,dict):raise ValueError()
        return obj
    except (ValueError,OSError):raise core.SyncError('服务器配置无法读取') from None


def public(ident,c):
    return {k:c.get(k,'') for k in ('label','protocol','host','port','username','root','timeout','group','description','share','webdav_profile')} | {'category':c.get('category','server')} | {'id':ident,'auth_mode':c.get('auth_mode','key' if c.get('private_key') else 'password'),'host_trusted':bool(c.get('fingerprint')),'has_password':bool(c.get('password')),'has_key':bool(c.get('private_key')),'has_passphrase':bool(c.get('passphrase')),'public_links':c.get('public_links',False)}


def saved(data, ident):
    c=profiles(data).get(ident)
    if not isinstance(c,dict):raise core.SyncError('服务器连接不存在')
    return dict(c)


def validate(obj, previous):
    allowed={'group','description','label','protocol','host','port','username','root','timeout','fingerprint','password','private_key','passphrase','public_links','auth_mode','category','share','webdav_profile'}
    if not isinstance(obj,dict) or set(obj)-allowed:raise core.SyncError('服务器配置字段无效')
    c=dict(previous);c.update(obj)
    c.setdefault('auth_mode','key' if c.get('private_key') else 'password')
    c.setdefault('category','server')
    if c['category'] not in ('server','webdav') or c['category']=='webdav' and c.get('protocol')=='sftp' or c.get('protocol')=='smb' and c['category']!='webdav':raise core.SyncError('连接协议与存储分类不匹配')
    for k in ('group','description','label','protocol','host','username','root','fingerprint','password','private_key','passphrase','share','webdav_profile'):
        v=c.setdefault(k,'')
        if not isinstance(v,str) or len(v)>(32768 if k=='private_key' else 4096) or '\x00' in v or (k!='private_key' and any(ch in v for ch in '\r\n')):raise core.SyncError('服务器配置格式无效')
    if c['webdav_profile'] and (c['category']!='webdav' or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',c['webdav_profile'])):raise core.SyncError('WebDAV 连接组标识无效')
    if c['protocol'] not in PROTOCOLS or not c['label'].strip() or not re.fullmatch(r'[A-Za-z0-9_.:\-]+',c['host']) or not c['username']:raise core.SyncError('请填写服务器名称、主机、协议和用户名')
    if not c['root'].startswith('/') or any(x in ('.','..') for x in c['root'].split('/')) or '\\' in c['root']:raise core.SyncError('根目录必须是绝对路径，不能包含 ..')
    c['root']=posixpath.normpath(c['root']); c['root']='/' + c['root'].lstrip('/')
    if c['protocol']=='smb':
        from smb_storage import component
        if ':' in c['host'] or c['share'] and (not component(c['share']) or c['share'].upper() in ('IPC$','ADMIN$')) or any(not component(x) for x in c['root'].strip('/').split('/') if x):raise core.SyncError('SMB 主机、共享名称或根目录无效，不能使用特殊名称')
        if not c['share'] and c['root']!='/':raise core.SyncError('共享名称留空时根目录须为 /，表示 NAS 共享列表')
    else:c['share']=''
    if previous and c['protocol']!=previous.get('protocol') and 'port' not in obj:c.pop('port',None)
    c.setdefault('port',22 if c['protocol']=='sftp' else 445 if c['protocol']=='smb' else 21);c.setdefault('timeout',30)
    if type(c['port']) is not int or not 1<=c['port']<=65535 or type(c['timeout']) is not int or not 3<=c['timeout']<=120:raise core.SyncError('端口或超时时间无效')
    if previous and any(c.get(k)!=previous.get(k) for k in ('protocol','host','port')):c['fingerprint']=''
    if c['fingerprint'] and not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',c['fingerprint']):raise core.SyncError('SSH 主机密钥记录无效')
    if c['auth_mode'] not in ('password','key'):raise core.SyncError('认证方式无效')
    if c['protocol']!='sftp':
        c['private_key']=c['passphrase']=c['fingerprint']='';c['auth_mode']='password'
    if c['auth_mode']=='key' and not c['private_key']:raise core.SyncError('请填写 SSH 私钥')
    c.setdefault('public_links',False)
    if type(c['public_links']) is not bool:raise core.SyncError('分享设置无效')
    c['max_download_mb']=100
    return c


def host_fingerprint(key):
    return 'SHA256:'+base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')


def probe_host_key(c,data):
    # Only negotiate SSH and read its public key. Never send a password or private key.
    if dependency(data,True)!='ready':raise core.SyncError('SFTP 组件准备中，请稍后重新检测')
    import paramiko
    try:
        with socket.create_connection((c['host'],c['port']),timeout=c['timeout']) as sock:
            transport=paramiko.Transport(sock)
            try:
                transport.banner_timeout=c['timeout']
                transport.start_client(timeout=c['timeout'])
                return host_fingerprint(transport.get_remote_server_key())
            finally:transport.close()
    except Exception as exc:raise core.SyncError('SSH 主机验证失败：'+type(exc).__name__) from None


def group_names(data,items):
    path=Path(data)/'server-groups.json'
    try:
        saved_groups=json.loads(path.read_text()) if path.exists() else []
        if not isinstance(saved_groups,list) or any(not isinstance(x,str) for x in saved_groups):raise ValueError()
    except (ValueError,OSError):raise core.SyncError('主机分组无法读取') from None
    return sorted({g for g in saved_groups if g}|{c.get('group','') for c in items.values() if c.get('group')},key=str.casefold)

def change_group(console,obj):
    data=console.data;action=obj.get('operation');name=obj.get('name');previous=obj.get('previous')
    if not isinstance(name,str) or not 1<=len(name)<=64 or name!=name.strip() or name.casefold()=='default' or name=='默认' or any(ord(c)<32 for c in name):raise core.SyncError('分组名称无效')
    with console.lock:
        items=profiles(data);groups=set(group_names(data,items))
        if action=='create':
            if name in groups:raise core.SyncError('分组已存在')
            groups.add(name)
        elif action=='rename':
            if not isinstance(previous,str) or previous not in groups:raise core.SyncError('原分组不存在')
            if name!=previous and name in groups:raise core.SyncError('分组已存在')
            groups.discard(previous);groups.add(name)
            for c in items.values():
                if c.get('group')==previous:c['group']=name
        elif action=='delete':
            if obj.get('confirm') is not True or name not in groups:raise core.SyncError('请确认删除有效分组')
            groups.remove(name)
            for c in items.values():
                if c.get('group')==name:c['group']=''
        else:raise core.SyncError('未知分组操作')
        if len(groups)>200:raise core.SyncError('最多200个分组')
        if action!='create':
            core.atomic_write(Path(data)/'server-connections.json',json.dumps(items,ensure_ascii=False).encode());os.chmod(Path(data)/'server-connections.json',0o600)
        core.atomic_write(Path(data)/'server-groups.json',json.dumps(sorted(groups),ensure_ascii=False).encode())
        os.chmod(Path(data)/'server-groups.json',0o600)
    return {'ok':True}


def test_connection(c,data,accepted=None):
    c=dict(c)
    if c['protocol']=='sftp' and not c.get('fingerprint'):
        actual=probe_host_key(c,data)
        if accepted is None:return {'ok':False,'trust_required':True,'fingerprint':actual}
        if not isinstance(accepted,str) or not secrets.compare_digest(accepted,actual):raise core.SyncError('SSH 主机密钥已变化，请重新检测')
        c['fingerprint']=actual
    if c['protocol']=='sftp':
        # Authentication/fingerprint trust is independent of the file subsystem.
        with Remote(c,data,shell_only=True) as remote:
            try:
                remote.open_files();count=len(remote.list(''))
            except Exception as exc:
                return {'ok':True,'ssh_ok':True,'sftp_ok':False,'count':None,'fingerprint':c['fingerprint'],'message':core.safe_error(exc)}
        return {'ok':True,'ssh_ok':True,'sftp_ok':True,'count':count,'fingerprint':c['fingerprint']}
    if c['protocol']=='smb':
        with Remote(c,data) as remote:count=remote.conn.probe()
        return {'ok':True,'count':count,'share_list':not c['share'],'readable':True,'fingerprint':''}
    with Remote(c,data) as remote:count=len(remote.list(''))
    return {'ok':True,'count':count,'fingerprint':c.get('fingerprint','')}

def logical_webdav_id(ident,c):
    return c.get('webdav_profile') or 'p'+ident


def webdav_aliases(items):
    result={}
    for ident,c in items.items():
        if c.get('category')!='webdav':continue
        profile=logical_webdav_id(ident,c)
        if profile in result:raise core.SyncError('WebDAV 连接组重复关联')
        result[profile]=(ident,c)
    return result


def resolve_webdav(data,profile):
    return webdav_aliases(profiles(data)).get(profile or 'default')


def webdav_path(value):
    path=browse.directory(value)
    if not path:raise core.SyncError('请选择连接组内的文件路径')
    return path


def webdav_binding(console, items, ident, c):
    profile=c.get('webdav_profile','')
    if not profile:return
    import yaml
    import profiles as named
    stored=yaml.safe_load(console.path().read_bytes())
    named.get(stored,'webdav',profile)
    if any(i!=ident and x.get('webdav_profile')==profile for i,x in items.items()):
        raise core.SyncError('该 WebDAV 连接组已有其他连接方式')


def convert_to_webdav(console, obj):
    """Switch a NAS group to HTTP DAV without changing the paths of existing jobs."""
    import yaml
    import profiles as named
    ident=obj.get('id')
    if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident):raise core.SyncError('服务器标识无效')
    draft=obj.get('config')
    if not isinstance(draft,dict) or set(draft)!={'label','url','username','password','timeout','verify_ssl','max_download_gb'}:raise core.SyncError('WebDAV 配置格式无效')
    for key in ('label','url','username','password'):
        if not isinstance(draft[key],str) or len(draft[key])>(80 if key=='label' else 8192) or any(ch in draft[key] for ch in '\r\n\x00'):raise core.SyncError('WebDAV 配置格式无效')
    if not draft['label'].strip() or not draft['url'].strip():raise core.SyncError('请填写连接组名称和 WebDAV 根地址')
    if type(draft['timeout']) is not int or not 1<=draft['timeout']<=300 or type(draft['verify_ssl']) is not bool or type(draft['max_download_gb']) is not int or draft['max_download_gb']<0:raise core.SyncError('WebDAV 连接选项无效')
    core.source_url(draft['url'],'probe')
    # Match the lock ordering used by configuration migration.
    with console.unified.lock,console.lock:
        items=profiles(console.data);old=items.get(ident)
        if not old or old.get('category')!='webdav':raise core.SyncError('WebDAV 连接组不存在')
        if obj.get('revision')!=console.config()['revision']:raise core.SyncError('配置已变化，请重新加载后修改')
        cfg=yaml.safe_load(console.path().read_bytes())
        profile=logical_webdav_id(ident,old)
        if any(ep.get('service')=='server' and ep.get('profile_id')==ident
            for j in console.unified.jobs.values() for ep in console.unified.job_endpoints(j)):
            raise core.SyncError('该连接组仍被万物同源任务引用，请先调整来源或目标')
        for task in cfg.get('tasks',[])+cfg.get('dns_tasks',[]):
            source=task.get('source','')
            if not isinstance(source,str) or not source.startswith('server://'+ident+'/'):continue
            if task.get('sync_type')=='webdav_table' and (task.get('webdav_profile') or 'default')!=profile:
                raise core.SyncError('汇总任务的源与目标使用不同连接组，请先调整来源')
            _,relative=parse_reference(source)
            task['source']='/'+relative
            task['webdav_profile']=profile
            if 'source_kind' in task:task['source_kind']='webdav'
        previous=named.get(cfg,'webdav',profile) if old.get('webdav_profile') else {}
        groups=cfg.setdefault('profiles',{}).setdefault('webdav',{})
        if not old.get('webdav_profile') and profile in groups:raise core.SyncError('连接组标识冲突')
        if profile!='default' and profile not in groups and len(groups)>=50:raise core.SyncError('连接组数量已达上限')
        new={**previous,**draft}
        # Explicit credentials replace any previous environment fallback.
        new.pop('username_env',None);new.pop('password_env',None)
        if profile=='default':cfg['webdav']=new
        else:groups[profile]=new
        items.pop(ident)
        raw=console.validate_config(cfg,server_items=items)
        path=Path(console.data)/'server-connections.json'
        old_raw=path.read_bytes()
        core.atomic_write(path,json.dumps(items,ensure_ascii=False).encode())
        try:
            os.chmod(path,0o600);core.atomic_write(console.managed,raw)
        except BaseException:
            core.atomic_write(path,old_raw);os.chmod(path,0o600);raise
        console.wake.set()
    clear_manual_pool(console)
    return {'ok':True,'profile_id':profile}


def manage(console,obj):
    action=obj.get('action');data=console.data
    if action=='list':
        with console.lock: items=profiles(data);groups=group_names(data,items)
        return {'groups':groups,'entries':[public(i,c) for i,c in items.items()],'sftp':dependency(data,any(c['protocol']=='sftp' for c in items.values()))}
    if action=='groups':return change_group(console,obj)
    if action=='to_webdav':return convert_to_webdav(console,obj)
    if action=='prepare':return {'sftp':dependency(data,True)}
    ident=obj.get('id')
    if action=='credentials':
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident):raise core.SyncError('服务器标识无效')
        with console.lock:
            c=saved(data,ident)
            return {k:c.get(k,'') for k in ('password','private_key','passphrase')}
    if action=='test_draft':
        if ident is not None and (not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident)):raise core.SyncError('服务器标识无效')
        draft=obj.get('config')
        if not isinstance(draft,dict) or 'fingerprint' in draft:raise core.SyncError('检测配置无效')
        with console.lock:
            previous=saved(data,ident) if ident is not None else {}
            c=validate(draft,previous)
        return test_connection(c,data,obj.get('trust_fingerprint'))
    # Only accept a newly trusted fingerprint after a fresh verification of that endpoint.
    accepted=obj.get('trust_fingerprint') if action=='save' else None
    checked_previous=None;checked_config=None
    if accepted is not None:
        if not isinstance(accepted,str) or not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',accepted):raise core.SyncError('SSH 主机密钥记录无效')
        with console.lock:
            checked_previous=saved(data,ident) if ident is not None else {}
            checked_config=validate(obj.get('config'),checked_previous)
        if checked_config['protocol']!='sftp' or (checked_config.get('fingerprint') and checked_config['fingerprint']!=accepted):raise core.SyncError('SSH 主机密钥已变化，请重新检测')
        result=test_connection(checked_config,data,accepted)
        if not result.get('ok') or result.get('fingerprint')!=accepted:raise core.SyncError('SSH 主机密钥已变化，请重新检测')
        checked_config['fingerprint']=accepted
    new_connection=action=='save' and ident is None
    if new_connection:
        profile=(obj.get('config') or {}).get('webdav_profile','') if isinstance(obj.get('config'),dict) else ''
        ident=profile[1:] if isinstance(profile,str) and re.fullmatch(r'p[a-f0-9]{20}',profile) and profile[1:] not in profiles(data) else secrets.token_hex(10)
    if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident):raise core.SyncError('服务器标识无效')
    # Match migration lock order when changing a saved connection. The same
    # relative path would mean a different share when the NAS root mode changes.
    unified=getattr(console,'unified',None)
    gate=unified.lock if action=='save' and not new_connection and unified is not None else contextlib.nullcontext()
    with gate,console.lock:
        items=profiles(data)
        if action=='test':c=saved(data,ident)
        elif action=='save':
            if new_connection and ident in items:raise core.SyncError('连接组配置已变化，请重新打开编辑')
            if len(items)>=50 and ident not in items:raise core.SyncError('最多50个服务器连接')
            if checked_config is not None:
                if items.get(ident,{})!=checked_previous:raise core.SyncError('连接配置已变化，请重新检测')
                c=checked_config
            else:c=validate(obj.get('config'),items.get(ident,{}))
            if items.get(ident,{}).get('webdav_profile') and c.get('webdav_profile')!=items[ident]['webdav_profile']:raise core.SyncError('连接组关联不可直接修改')
            webdav_binding(console,items,ident,c)
            old=items.get(ident,{})
            was_root=old.get('protocol')=='smb' and not old.get('share')
            is_root=c['protocol']=='smb' and not c.get('share')
            if old and was_root!=is_root and unified is not None:
                import yaml
                config=yaml.safe_load(console.path().read_bytes())
                if any(isinstance(t.get('source'),str) and t['source'].startswith('server://'+ident+'/') for t in config.get('tasks',[])+config.get('dns_tasks',[])) or any(
                    ep.get('service')=='server' and ep.get('profile_id')==ident for j in unified.jobs.values() for ep in unified.job_endpoints(j)):
                    raise core.SyncError('该连接关联了同步任务；根层模式会改变相对路径，请先调整任务或另建根层连接组')
            items[ident]=c
            webdav_aliases(items)
        elif action=='delete':
            if obj.get('confirm') is not True:raise core.SyncError('请确认删除连接')
            old=items.get(ident,{})
            if old.get('category')=='webdav':
                import yaml
                config=yaml.safe_load(console.path().read_bytes())
                profile=logical_webdav_id(ident,old)
                for t in config.get('tasks',[])+config.get('dns_tasks',[]):
                    source=t.get('source','')
                    explicit=isinstance(source,str) and source.startswith('server://'+ident+'/')
                    selected=(t.get('webdav_profile') or 'default')==profile and t.get('source_kind','webdav')=='webdav'
                    if explicit or selected:raise core.SyncError('连接组仍关联任务，请先调整任务再删除')
            items.pop(ident,None)
        else:raise core.SyncError('未知服务器操作')
        if action!='test':
            core.atomic_write(Path(data)/'server-connections.json',json.dumps(items,ensure_ascii=False).encode());os.chmod(Path(data)/'server-connections.json',0o600)
    if action=='test':
        result=test_connection(c,data,obj.get('trust_fingerprint'))
        if result.get('ok') and result.get('fingerprint') and not c.get('fingerprint'):
            with console.lock:
                items=profiles(data)
                if items.get(ident)!=c:raise core.SyncError('连接配置已变化，请重新检测')
                c['fingerprint']=result['fingerprint'];items[ident]=c
                core.atomic_write(Path(data)/'server-connections.json',json.dumps(items,ensure_ascii=False).encode());os.chmod(Path(data)/'server-connections.json',0o600)
        return result
    if action in ('save','delete'):
        clear_manual_pool(console)
        if getattr(console,'wake',None):console.wake.set()
    if action=='save' and c['protocol']=='sftp':dependency(data,True)
    return {'ok':True,'id':ident}


def load_smb(data):
    """Existing servers can prepare the new optional module without a container rebuild."""
    try:
        import smbclient
        return
    except ImportError:pass
    root=Path(data)/'python-packages'/('smbprotocol-1.18.0-'+sys.implementation.cache_tag+'-'+platform.machine())
    key=str(root)
    with _dep_lock:
        if (root/'.ready').is_file():
            if str(root) not in sys.path:sys.path.append(str(root))
            return
        current=_dep_state.get(key,('missing',0))
        if current[0]!='installing' and (current[0]=='missing' or time.monotonic()-current[1]>60):
            _dep_state[key]=('installing',time.monotonic())
            def worker():
                status='error'
                try:
                    root.parent.mkdir(parents=True,exist_ok=True)
                    with tempfile.TemporaryDirectory(dir=root.parent,prefix='smb-wheel-') as tmp:
                        target=Path(tmp)/'packages'
                        env={k:v for k,v in os.environ.items() if not k.startswith(('PIP_','PYTHONPATH'))};env['PIP_CONFIG_FILE']=os.devnull
                        subprocess.run([sys.executable,'-m','pip','--isolated','install','--disable-pip-version-check','--no-input','--no-cache-dir','--only-binary=:all:','--index-url','https://pypi.org/simple','--target',str(target),'smbprotocol==1.18.0'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=240,check=True)
                        subprocess.run([sys.executable,'-I','-c','import sys;sys.path.insert(0,sys.argv[1]);import smbclient',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,check=True)
                        (target/'.ready').write_text('smbprotocol==1.18.0')
                        if root.exists():shutil.rmtree(root)
                        os.replace(target,root);status='ready'
                except Exception:pass
                finally:
                    with _dep_lock:_dep_state[key]=(status,time.monotonic())
            threading.Thread(target=worker,daemon=True,name='smb-dependency').start()
    raise core.SyncError('SMB 组件未就绪，已请求安装，请稍后检测；若持续失败请升级完整服务镜像')


class Remote:
    def __init__(self,cfg,data,shell_only=False):self.cfg=cfg;self.data=data;self.conn=None;self.ssh=None;self.shell_only=shell_only
    def __enter__(self):
        c=self.cfg;control=getattr(self,'_unified_control',None)
        if control:control.check();control.track(self.abort)
        try:
            if c['protocol']=='sftp':
                if dependency(self.data,True)!='ready':raise core.SyncError('SFTP 组件未就绪，已请求自动安装，请稍后重试')
                import paramiko
                expected=c.get('fingerprint')
                if not expected:raise core.SyncError('请先在服务器管理中检测连接并确认首次信任')
                class Pin(paramiko.MissingHostKeyPolicy):
                    def missing_host_key(self,client,hostname,key):
                        actual=host_fingerprint(key)
                        if not secrets.compare_digest(actual,expected):raise core.SyncError('SSH 主机密钥指纹不匹配，连接已拒绝')
                self.ssh=paramiko.SSHClient();self.ssh.set_missing_host_key_policy(Pin())
                pkey=None
                mode=c.get('auth_mode','key' if c.get('private_key') else 'password')
                if mode=='key':
                    for cls in (paramiko.Ed25519Key,paramiko.ECDSAKey,paramiko.RSAKey):
                        try:pkey=cls.from_private_key(io.StringIO(c['private_key']),password=c.get('passphrase') or None);break
                        except Exception:continue
                    if pkey is None:raise core.SyncError('SSH 私钥或口令无效')
                self.ssh.connect(c['host'],port=c['port'],username=c['username'],password=(c.get('password') or None) if mode=='password' else None,pkey=pkey,allow_agent=False,look_for_keys=False,timeout=c['timeout'],banner_timeout=c['timeout'],auth_timeout=c['timeout'])
                if control:
                    control.track_socket(self.ssh.get_transport().sock);control.check()
                if self.shell_only:return self
                self.open_files()
            elif c['protocol']=='smb':
                load_smb(self.data)
                from smb_storage import SMBTransport
                self.conn=SMBTransport(c,control=control) if control else SMBTransport(c)
            else:
                cls=ftplib.FTP_TLS if c['protocol']=='ftps' else ftplib.FTP
                if control:
                    class TaskFTP(cls):
                        def ntransfercmd(self,*args,**kwargs):
                            control.check()
                            sock,size=super().ntransfercmd(*args,**kwargs)
                            control.track_socket(sock)
                            return sock,size
                    cls=TaskFTP
                self.conn=cls(context=ssl.create_default_context(),timeout=c['timeout']) if c['protocol']=='ftps' else cls(timeout=c['timeout'])
                self.conn.connect(c['host'],c['port'])
                if control:control.track_socket(self.conn.sock)
                self.conn.login(c['username'],c.get('password',''))
                if c['protocol']=='ftps':
                    if control:control.track_socket(self.conn.sock)
                    self.conn.prot_p()
                from ftp_storage import FTPTransport
                self.conn=FTPTransport(self.conn,c['root'])
                # Interactive readers already require MLSD on their first path check.
                if not getattr(self,'interactive_read',False):self.list('')
            if control:control.check()
            return self
        except Exception as exc:
            self.__exit__()
            if isinstance(exc,core.SyncError):raise
            if c['protocol']=='smb' and (type(exc).__name__=='BadNetworkName' or getattr(exc,'ntstatus',None)==0xc00000cc):
                raise core.SyncError('SMB 共享名称不存在，请核对实际名称或留空浏览全部共享') from None
            raise core.SyncError('服务器连接失败：'+type(exc).__name__) from None
    def open_files(self):
        import paramiko
        import ssh_deadline
        c=self.cfg;ch=None;watch=None
        try:
            ch=self.ssh.get_transport().open_session(timeout=c['timeout']);ch.settimeout(c['timeout'])
            watch=ssh_deadline.Watch(ch,c['timeout'])
            ch.invoke_subsystem('sftp');self.conn=paramiko.SFTPClient(ch)
            self.validate_root()
            if watch.expired.is_set():raise core.SyncError('SFTP 初始化超时')
        except Exception as exc:
            if ch:
                try:ch.close()
                except Exception:pass
            self.conn=None
            if watch and watch.expired.is_set():raise core.SyncError('SFTP 初始化超时') from None
            if isinstance(exc,core.SyncError):raise
            raise core.SyncError('SFTP 子系统不可用：'+type(exc).__name__) from None
        finally:
            if watch:watch.finish()
    def validate_root(self):
        root=self.cfg['root']
        if self.ftp:
            self.conn.validate_root();return
        if not self.sftp:
            self.conn.cwd(root)
            return
        if self.conn.normalize(root)!=root or not stat.S_ISDIR(self.conn.lstat(root).st_mode):
            raise core.SyncError('根目录不存在或包含符号链接')
    def reusable(self):
        if self.smb:return bool(self.conn and self.conn.connected)
        if not self.sftp:return getattr(self.conn,"sock",None) is not None
        if self.ssh is None or self.conn is None:return False
        transport=self.ssh.get_transport()
        channel=self.conn.get_channel()
        return bool(transport and transport.is_active() and not channel.closed)
    def abort(self):
        # Interrupt only this run's transport, including blocked SFTP/FTP reads.
        control=getattr(self,'_unified_control',None)
        if control:
            transport=self.ssh.get_transport() if self.ssh else None
            for sock in (getattr(transport,'sock',None),getattr(self.conn,'sock',None)):
                if sock is not None:control.disconnect(sock)
        self.__exit__()

    def __exit__(self,*_):
        if self.conn:
            try:self.conn.close()
            except Exception:pass
        if self.ssh:self.ssh.close()
    @property
    def sftp(self):return self.cfg['protocol']=='sftp'
    @property
    def smb(self):return self.cfg['protocol']=='smb'
    @property
    def ftp(self):return self.cfg['protocol'] in ('ftp','ftps')
    def absolute(self,p):
        control=getattr(self,'_unified_control',None)
        if control:control.check()
        p=browse.directory(p)
        if any(ord(ch)<32 or ord(ch)==127 for ch in p):raise core.SyncError('文件路径无效')
        return posixpath.join(self.cfg['root'],p) if p else self.cfg['root']
    def physical_path(self,p):
        a=self.absolute(p)
        if self.smb:
            return ((('/'+self.cfg['share']) if self.cfg.get('share') else '')+a).rstrip('/').casefold() or '/'
        return a

    def immutable_share(self,p):
        return self.smb and not self.cfg.get('share') and '/' not in browse.directory(p)

    def protect_namespace(self,p):
        if self.immutable_share(p):raise core.SyncError('禁止修改或删除 SMB 共享入口，请进入共享目录后操作')

    def same_share(self,p,target):
        return not self.smb or bool(self.cfg.get('share')) or p.split('/')[0].casefold()==target.split('/')[0].casefold()

    def _list(self,p,raw=None):
        a=self.absolute(p);rows=[]
        if self.sftp:
            for v in (self.conn.listdir_attr(a) if raw is None else raw):
                if stat.S_ISDIR(v.st_mode) or stat.S_ISREG(v.st_mode):rows.append((v.filename,stat.S_ISDIR(v.st_mode),v.st_size,v.st_mtime,stat.filemode(v.st_mode)))
        else:
            for name,f in (self.conn.mlsd(a) if raw is None else raw):
                kind=f.get('type','').lower()
                if kind in ('file','dir') and 'symlink' not in str(f).lower():
                    mode=f.get('unix.mode','')
                    permissions=None
                    if 3<=len(mode)<=6 and all(ch in '01234567' for ch in mode):
                        permissions=stat.filemode((stat.S_IFDIR if kind=='dir' else stat.S_IFREG)|(int(mode,8)&0o7777))
                    rows.append((name,kind=='dir',int(f['size']) if f.get('size','').isdigit() else None,f.get('modify'),permissions))
        out=[]
        for name,directory,size,modified,permissions in rows:
            if name in ('.','..') or '/' in name or '\\' in name or any(ord(ch)<32 or ord(ch)==127 for ch in name):continue
            q=(p+'/' if p else '')+name
            entry=browse.entry(q,directory)|{'size':None if directory else size,'modified':modified,'permissions':permissions}
            if self.smb and not self.cfg.get('share') and not p:entry['share_root']=True
            out.append(entry)
        if len(out)>10000:raise core.SyncError('目录条目超过10000项，请缩小范围')
        return out
    def sftp_attributes(self,p,missing=False,directory=False):
        p=browse.directory(p)
        parts=p.split('/') if p else []
        if not parts:return self.conn.lstat(self.absolute(''))
        for i in range(1,len(parts)+1):
            q='/'.join(parts[:i])
            try:v=self.conn.lstat(self.absolute(q))
            except OSError as exc:
                if exc.errno==errno.ENOENT:
                    if missing and i==len(parts):return None
                    raise core.SyncError('路径不存在或不是普通文件/目录') from None
                raise
            want_dir=i<len(parts) or directory
            if not (stat.S_ISDIR(v.st_mode) if want_dir else stat.S_ISREG(v.st_mode)):
                raise core.SyncError('路径类型不正确或包含链接、特殊文件')
        # A single canonical-path check after checking every ancestor with
        # LSTAT retains the no-symlink/root containment rule.
        if self.conn.normalize(self.absolute(p))!=self.absolute(p):raise core.SyncError('禁止通过符号链接访问')
        return v

    def verify(self,p,missing=False,directory=False):
        p=browse.directory(p)
        if self.sftp:
            return not p or self.sftp_attributes(p,missing=missing,directory=directory) is not None
        if self.smb:return self.conn.verify(self.absolute(p),missing=missing,directory=directory)
        parent='';parts=p.split('/') if p else []
        for i,name in enumerate(parts):
            q=(parent+'/' if parent else '')+name
            e=next((x for x in self._list(parent) if x['path']==q),None)
            if e is None:
                if missing and i==len(parts)-1:return False
                raise core.SyncError('路径不存在或不是普通文件/目录')
            want_dir=i<len(parts)-1 or directory
            if e['directory']!=want_dir:raise core.SyncError('路径类型不正确')
            parent=q
        return True
    def list(self,p):
        self.verify(p,directory=True)
        return self._list(p)

    def browse_list(self,p,emit,stop):
        """Progressive interactive listing only, with the same root checks.
        Mutations and sync still use complete/strict list snapshots."""
        def check():
            if stop():raise core.SyncError('读取已取消')
        check()
        self.verify(p,directory=True)
        check()
        absolute=self.absolute(p);seen=set()
        def publish(raw):
            check()
            for row in self._list(p,raw):
                if row['path'] in seen:raise core.SyncError('目录返回重复项目，请刷新')
                seen.add(row['path'])
                if len(seen)>10000:raise core.SyncError('目录条目超过10000项，请缩小范围')
                emit(row)
        if self.sftp:
            # Paramiko pipelines READDIR requests; unlike listdir_attr the
            # first response can be shown before the directory is exhausted.
            for attr in self.conn.listdir_iter(absolute,read_aheads=16):
                publish([attr])
        elif self.smb:
            for item in self.conn.mlsd(absolute):publish([item])
        else:
            # ftplib.mlsd() collects the entire response in memory first.
            # Consume its identical RFC 3659 facts one line at a time.
            def on_line(line):
                facts,sep,name=line.rstrip('\r\n').partition(' ')
                if not sep:return
                values={}
                for fact in facts[:-1].split(';') if facts.endswith(';') else facts.split(';'):
                    key,eq,value=fact.partition('=')
                    if eq:values[key.lower()]=value
                publish([(name,values)])
            self.conn.retrlines('MLSD '+absolute,on_line)
        check()

    def namespace_entries(self,p):
        """List immediate names (including special entries) without following links."""
        self.verify(p,directory=True)
        absolute=self.absolute(p)
        if self.sftp:
            def kind(v):
                mode=v.st_mode or 0
                return 'dir' if stat.S_ISDIR(mode) else 'file' if stat.S_ISREG(mode) else 'special'
            items=[(v.filename,kind(v)) for v in self.conn.listdir_attr(absolute)]
        else:
            items=[]
            for name,facts in self.conn.mlsd(absolute):
                kind=facts.get('type','').lower()
                if kind in ('cdir','pdir'):continue
                items.append((name,kind if kind in ('dir','file') and 'symlink' not in str(facts).lower() else 'special'))
        if len(items)>10000:raise core.SyncError('目录条目超过10000项，请缩小范围')
        return [(name,kind) for name,kind in items if name not in ('.','..')]

    def strict_list(self,p,metadata_tokens=False):
        # Never silently omit links, special files or invalid names in a cross-storage move.
        self.verify(p,directory=True)
        absolute=self.absolute(p)
        if self.sftp:
            raw=self.conn.listdir_attr(absolute)
            names=[v.filename for v in raw]
        else:
            raw=list(self.conn.mlsd(absolute))
            names=[n for n,f in raw if f.get('type','').lower() not in ('cdir','pdir')]
        rows=self._list(p,raw)
        if len(names)!=len(rows) or set(names)!={e['name'] for e in rows}:
            raise core.SyncError('目录包含链接、特殊文件或无法完整读取的项目，已停止操作，未忽略任何项目')
        if metadata_tokens and self.sftp:
            if len(names)!=len(set(names)):raise core.SyncError('目录返回重复项目，请重试')
            by_name={v.filename:v for v in raw}
            for row in rows:
                v=by_name[row['name']]
                fields=[getattr(v,k,None) for k in ('st_mode','st_uid','st_gid','st_size','st_mtime')]
                if any(type(x) is not int for x in fields):
                    # Some SFTP servers omit attributes from READDIR. Only
                    # those entries require the previous LSTAT fallback.
                    v=self.sftp_attributes(row['path'],directory=row['directory'])
                    row.update(modified=v.st_mtime,size=None if row['directory'] else v.st_size)
                row['native_token']=self.sftp_token(v)
        return rows

    def ftp_facts(self,p,directory=False):
        self.verify(p,directory=directory)
        name=p.rsplit('/',1)[-1]
        facts=next((f for n,f in self.conn.mlsd(self.absolute(p.rpartition('/')[0])) if n==name),None)
        if not facts or facts.get('type','').lower()!=('dir' if directory else 'file'):raise core.SyncError('源路径不存在或类型已变化')
        return facts

    @staticmethod
    def facts_token(facts):
        fields=[facts.get(k) for k in ('type','unique','modify','size')]
        return 'native:'+core.digest(json.dumps([fields],ensure_ascii=False).encode())

    @staticmethod
    def sftp_token(v):
        fields=[v.st_mode,v.st_uid,v.st_gid,v.st_size,v.st_mtime]
        return 'native:'+core.digest(json.dumps([fields],ensure_ascii=False).encode())

    def entry_token(self,p,directory=False):
        if self.ftp:return self.facts_token(self.ftp_facts(p,directory))
        if self.sftp:
            return self.sftp_token(self.sftp_attributes(p,directory=directory))
        else:
            self.verify(p,directory=directory)
            name=p.rsplit('/',1)[-1]
            facts=next((f for n,f in self.conn.mlsd(self.absolute(p.rpartition('/')[0])) if n==name),None)
            if not facts or facts.get('type','').lower()!=('dir' if directory else 'file'):raise core.SyncError('源路径不存在或类型已变化')
            fields=[facts.get(k) for k in ('type','unique','modify','size')]
        return 'native:'+core.digest(json.dumps([fields],ensure_ascii=False).encode())

    def directory_token(self,p):return self.entry_token(p,True)

    def occupied(self,p):
        if self.sftp:
            try:self.conn.lstat(self.absolute(p));return True
            except OSError as exc:
                if exc.errno==errno.ENOENT:return False
                raise
        name=p.rsplit('/',1)[-1]
        return any(n==name for n,_ in self.conn.mlsd(self.absolute(p.rpartition('/')[0])))

    def rename_entry(self,p,target,directory=False):
        p=browse.directory(p);target=browse.directory(target)
        self.protect_namespace(p);self.protect_namespace(target)
        if not p or not target or target==p or target.startswith(p+'/'):raise core.SyncError('不能移动根目录、移动到自身或子目录')
        self.verify(p,directory=directory)
        self.verify(target.rpartition('/')[0],directory=True)
        if self.occupied(target):raise core.SyncError('目标已存在，不允许覆盖')
        try:
            # Standard SFTP RENAME refuses existing destinations; do not use POSIX overwrite rename.
            # FTP/FTPS use RNFR/RNTO, with a preflight collision check.
            self.conn.rename(self.absolute(p),self.absolute(target))
        except Exception as exc:
            raise core.SyncError('服务器目录移动未确认，请刷新源和目标；'+core.safe_error(exc)) from None
        if self.occupied(p) or not self.verify(target,directory=directory):
            raise core.SyncError('目录移动后校验未通过，请刷新源和目标')
        return True

    def rename_directory(self,p,target):return self.rename_entry(p,target,True)

    def stream_read(self,p,write):
        self.verify(p)
        if self.sftp:
            with self.conn.open(self.absolute(p),'rb') as f:
                if hasattr(f,'prefetch'):f.prefetch(max_concurrent_requests=32)
                while chunk:=f.read(1024*1024):write(chunk)
        else:self.conn.retrbinary('RETR '+self.absolute(p),write,blocksize=1024*1024)

    def stream_create(self,p,stream):
        self.protect_namespace(p)
        self.verify(p.rpartition('/')[0],directory=True)
        if self.occupied(p):raise core.SyncError('目标已存在，不允许覆盖')
        a=self.absolute(p)
        if self.sftp:
            with self.conn.open(a,'wx') as f:
                if hasattr(f,'set_pipelined'):f.set_pipelined(True)
                while chunk:=stream.read(1024*1024):f.write(chunk)
        else:self.conn.storbinary('STOR '+a,stream,blocksize=1024*1024)

    def remove_entry(self,p,directory=False,*,verified_entry=False):
        self.protect_namespace(p)
        if not browse.directory(p):raise core.SyncError('禁止删除根目录')
        # Manual workspace manifest deletion has just rechecked this exact
        # path and file type. SFTP RMDIR itself atomically rejects nonempty
        # directories, so neither another LSTAT traversal nor another READDIR
        # is needed. Other protocols and callers retain the full verification.
        checked=self.sftp and verified_entry
        if not checked:self.verify(p,directory=directory)
        elif self.conn.normalize(self.absolute(p))!=self.absolute(p):raise core.SyncError('禁止通过符号链接访问')
        if directory:
            if not checked and self.strict_list(p):raise core.SyncError('目录新增了项目，已停止删除')
            self.conn.rmdir(self.absolute(p))
        else:(self.conn.remove if self.sftp else self.conn.delete)(self.absolute(p))
        if self.occupied(p):raise core.SyncError('删除未确认，请刷新')

    def read(self,p,limit,missing=False):
        if self.sftp:
            info=self.sftp_attributes(p,missing=missing)
            if info is None:return None,None
            size=info.st_size
            if size is not None and size>limit:raise core.SyncError('文件超过大小上限')
        elif not self.verify(p,missing=missing):return None,None
        raw=bytearray();available=core.file_memory_available()
        def add(chunk):
            if len(raw)+len(chunk)>limit:raise core.SyncError('文件超过大小上限')
            core.check_file_memory(len(raw)+len(chunk),multiplier=2,available=available)
            raw.extend(chunk)
        if self.sftp:
            with self.conn.open(self.absolute(p),'rb') as f:
                if size and size>65536 and hasattr(f,'prefetch'):
                    f.prefetch(file_size=min(size,8*1024*1024),max_concurrent_requests=16)
                while chunk:=f.read(256*1024):add(chunk)
        else:self.conn.retrbinary('RETR '+self.absolute(p),add,blocksize=256*1024)
        return bytes(raw),core.digest(raw)
    def mkdir(self,p,*,namespace_checked=False):
        self.protect_namespace(p)
        if not (self.sftp and namespace_checked):
            self.verify(p.rpartition('/')[0],directory=True)
            if self.occupied(p):raise core.SyncError('目标已存在')
        (self.conn.mkdir if self.sftp else self.conn.mkd)(self.absolute(p))
        if self.ftp:self.verify(p,directory=True)
    def create_empty(self,p,*,namespace_checked=False):
        self.protect_namespace(p)
        # The caller has already checked sibling portability conflicts and
        # parent containment when namespace_checked is true. Exclusive SFTP
        # creation rejects races with an existing file or symbolic link.
        if not (self.sftp or self.smb):raise core.SyncError('快速新建仅支持 SFTP/SMB')
        if not namespace_checked:
            self.verify(p.rpartition('/')[0],directory=True)
            if self.occupied(p):raise core.SyncError('目标已存在，不允许覆盖')
        a=self.absolute(p)
        with self.conn.open(a,'wx'):pass
        v=self.conn.lstat(a)
        if not stat.S_ISREG(v.st_mode) or v.st_size!=0:raise core.SyncError('新建结果校验失败，请刷新核对')
    def apply(self,p,raw,version,limit,delete=False,create=False):
        self.protect_namespace(p)
        old,ver=self.read(p,limit,missing=create)
        if create and old is not None or not create and ver!=version:raise core.SyncError('文件已变化或目标已存在')
        a=self.absolute(p)
        if delete:
            (self.conn.remove if self.sftp else self.conn.delete)(a)
            if self.ftp and self.occupied(p):raise core.SyncError('删除未确认，请刷新')
            return
        if self.ftp and create and raw==b'':
            # Create a true empty file directly. Some NAS FTP roots reject
            # dot-prefixed temporary files or renaming them into the root.
            self.verify(p.rpartition('/')[0],directory=True)
            if self.occupied(p):raise core.SyncError('目标已存在，不允许覆盖')
            self.conn.storbinary('STOR '+a,io.BytesIO(b''))
            if self.read(p,limit)[0]!=b'':raise core.SyncError('新建结果不是 0 字节文件，请刷新核对')
            return
        tmp=(p.rpartition('/')[0]+'/' if '/' in p else '')+'.ipsync-'+secrets.token_hex(16)
        t=self.absolute(tmp)
        try:
            if self.sftp:
                with self.conn.open(t,'wx') as f:f.write(raw)
            else:self.conn.storbinary('STOR '+t,io.BytesIO(raw))
            if self.read(tmp,limit)[0]!=raw:raise core.SyncError('临时文件校验失败')
            if self.read(p,limit,missing=create)[1]!=ver:raise core.SyncError('目标已变化')
            if self.sftp and not create:self.conn.posix_rename(t,a)
            elif self.smb and not create:self.conn.replace(t,a)
            else:self.conn.rename(t,a)
            if self.read(p,limit)[0]!=raw:raise core.SyncError('写入后校验失败，请刷新核对')
        finally:
            try:(self.conn.remove if self.sftp else self.conn.delete)(t)
            except Exception:pass


class ManualRemotePool:
    """Small, exclusive, short-lived SFTP and FTP(S) leases for interactive file requests.

    No automatic retry after a request starts: a failed write may have succeeded.
    Credentials, host key, root and all saved connection settings are part of
    the key. Other jobs keep their original independent connections.
    """
    def __init__(self,idle_seconds=120,max_idle=8):
        self.lock=threading.Lock();self.idle={};self.generation=0
        self.idle_seconds=idle_seconds;self.max_idle=max_idle;self.closed=False

    @staticmethod
    def close_remote(remote):
        with contextlib.suppress(Exception):remote.__exit__()

    @staticmethod
    def usable(remote):
        try:return remote.reusable()
        except Exception:return False

    def expire(self,key,token):
        with self.lock:
            entry=self.idle.get(key)
            if entry is None or entry[0] is not token:return
            self.idle.pop(key)
        self.close_remote(entry[1])

    def release(self,key,remote,generation):
        evicted=[]
        with self.lock:
            if self.closed or generation!=self.generation:
                evicted.append(remote)
            else:
                old=self.idle.pop(key,None)
                if old:old[2].cancel();evicted.append(old[1])
                token=object()
                timer=threading.Timer(self.idle_seconds,self.expire,args=(key,token));timer.daemon=True
                self.idle[key]=(token,remote,timer,time.monotonic()+self.idle_seconds)
                while len(self.idle)>self.max_idle:
                    oldest=next(iter(self.idle));entry=self.idle.pop(oldest);entry[2].cancel();evicted.append(entry[1])
                timer.start()
        for old in evicted:self.close_remote(old)

    @contextlib.contextmanager
    def borrow(self,cfg,data):
        key=hashlib.sha256(json.dumps(cfg,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with self.lock:
            generation=self.generation
            entry=self.idle.pop(key,None)
            if self.closed:raise core.SyncError('文件连接池已关闭')
        remote=None
        if entry:
            entry[2].cancel()
            candidate=entry[1]
            if entry[3]>time.monotonic() and self.usable(candidate):
                try:
                    candidate.validate_root()
                    remote=candidate
                except core.SyncError:
                    self.close_remote(candidate);raise
                except Exception:self.close_remote(candidate)
            else:self.close_remote(candidate)
        if remote is None:
            remote=Remote(cfg,data)
            if cfg.get('protocol') in ('ftp','ftps'):remote.interactive_read=True
            remote=remote.__enter__()
        success=False
        try:
            yield remote
            success=True
        finally:
            if success and self.usable(remote):self.release(key,remote,generation)
            else:self.close_remote(remote)

    def clear(self,close=False):
        with self.lock:
            self.generation+=1
            if close:self.closed=True
            entries=list(self.idle.values());self.idle.clear()
        for entry in entries:
            entry[2].cancel();self.close_remote(entry[1])

_manual_pool_init=threading.Lock()
def manual_pool(console):
    with _manual_pool_init:
        if not getattr(console,'manual_sftp_pool',None):console.manual_sftp_pool=ManualRemotePool()
        return console.manual_sftp_pool

def clear_manual_pool(console,close=False):
    pool=getattr(console,'manual_sftp_pool',None)
    if pool:pool.clear(close=close)


def parse_reference(value):
    """References contain only a saved connection ID and relative path, no secrets."""
    if not isinstance(value,str) or not value.startswith('server://'):return None
    m=re.fullmatch(r'server://([a-f0-9]{20})/(.+)',value)
    if not m or browse.directory(m[2])!=m[2] or any(ord(c)<32 or ord(c)==127 for c in m[2]):raise core.SyncError('服务器文件引用无效')
    return m[1],m[2]


def download_reference(value,data):
    ident,p=parse_reference(value)
    with Remote(saved(data,ident),data) as remote:return remote.read(p,MAX_BYTES)[0]
