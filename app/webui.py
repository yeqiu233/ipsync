"""Authenticated local web console, using only existing runtime dependencies."""
import base64
import copy
from contextlib import nullcontext
import xml.etree.ElementTree as ET
from urllib.parse import quote
from process_lock import lock_exclusive
import hmac
import hashlib
import json
import os
import re
import signal
import tempfile
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urlencode, parse_qs

import yaml
import main as core
import table_sync as tables
import file_browser
import file_manage
import storage_manager
import unified_sync
import task_plan
import server_storage
import netdisk
import netdisk_auth
import netdisk_renewal
import storage_locks
import terminal_service
import terminal_wire
import media_preview
import media_compat
import share_links
import command_library
import editor_bridge
import update_manager
import ui_layout_store
import mimetypes
import secrets
from http.cookies import SimpleCookie
import dns_sync as dns
import dns_ip_groups
import profiles
import quality_summary
from run_history import History, METRICS, DNSHistory, DNS_METRICS, UnifiedHistory, history_settings
from logging.handlers import RotatingFileHandler

ROOT = Path(__file__).resolve().parent
MAX_BODY = 512 * 1024
CREDENTIALS = {'webdav': {'username': 'WEBDAV_USERNAME', 'password': 'WEBDAV_PASSWORD'},
               'github': {'token': 'GITHUB_TOKEN'},
               'cloudflare': {'account_id':'CF_ACCOUNT_ID','token':'CF_API_TOKEN'}}


def credential_sections(cfg):
    result={k:v for k,v in CREDENTIALS.items()}
    for service,ident,_ in profiles.entries(cfg): result[service+':'+ident]=CREDENTIALS[service]
    return result


def normalize_download_settings(cfg):
    if isinstance(cfg.get('webdav'), dict):
        core.normalize_webdav_limit(cfg['webdav'])
    groups = cfg.get('profiles', {})
    if isinstance(groups, dict) and isinstance(groups.get('webdav'), dict):
        for settings in groups['webdav'].values():
            if isinstance(settings, dict):
                core.normalize_webdav_limit(settings)


def public_config(cfg):
    cfg = copy.deepcopy(cfg)
    normalize_download_settings(cfg)
    for section, keys in credential_sections(cfg).items():
        for key in keys:
            profiles.secret_section(cfg,section).pop(key, None)
    return cfg


def credential_status(cfg):
    result = {}
    for section, keys in credential_sections(cfg).items():
        result[section] = {}
        for key, env in keys.items():
            settings = profiles.secret_section(cfg,section)
            if key in settings:
                result[section][key] = 'web' if settings[key] else 'empty'
            else:
                result[section][key] = 'env' if ':' not in section and os.environ.get(settings.get(key+'_env', env)) else 'unset'
    return result


def with_credentials(draft, stored, edits):
    if not isinstance(draft, dict) or not isinstance(edits, dict) or set(edits)-set(credential_sections(draft)):
        raise core.SyncError('配置或认证信息格式无效')
    for section in CREDENTIALS:
        if section == 'cloudflare' and section not in draft and section not in edits:
            continue
        if not isinstance(draft.get(section), dict):
            raise core.SyncError('连接配置格式无效')
    cfg = public_config(draft)
    for section, keys in credential_sections(cfg).items():
        if section == 'cloudflare' and section not in cfg:
            if section in stored or section in edits: cfg[section] = {}
            else: continue
        dest=profiles.secret_section(cfg,section)
        previous=profiles.secret_section(stored,section)
        changes = edits.get(section, {})
        if not isinstance(changes, dict) or set(changes)-set(keys):
            raise core.SyncError('认证信息字段无效')
        for key in keys:
            if key in changes:
                value = changes[key]
                if value is None:  # explicitly return to environment fallback
                    if ':' in section: dest[key]=''
                    continue
                if section.split(':')[0] == 'github' and key == 'token' and isinstance(value, str):
                    value = value.strip()
                    if value: core.github_token({'token':value})
                if not isinstance(value, str) or len(value)>8192 or any(c in value for c in '\r\n\x00'):
                    raise core.SyncError('认证信息格式无效')
                dest[key] = value
            elif key in previous:
                dest[key] = previous[key]
            elif ':' in section:
                dest[key] = ''  # extra profiles never inherit default environment credentials
    return cfg



def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')



# Selective configuration migration; never exports runtime sessions or histories.
MIGRATION_KEYS={'sync','dns','webdav','netdisk','github','cloudflare','dns_filters','link_rules','ip_groups','hosts','quality','monitor','office','uiPrefs','uiLayout','terminalPrefs','terminalFunctions','taskPlans','taskGroups','configFolds','unified','history'}
HOST_FIELDS={'label','protocol','host','port','username','root','timeout','group','description','auth_mode','public_links','category','share','webdav_profile'}
HOST_SECRETS={'password','private_key','passphrase'}

def migrate_settings(console,bridge,obj,display_preferences=None,window_layouts=None,help_settings=None):
    display_preferences = display_preferences or ui_layout_store.DisplayPreferencesStore(Path(console.data)/'ui-display-preferences.json')
    window_layouts = window_layouts or ui_layout_store.WindowLayoutStore(Path(console.data)/'ui-window-layouts.json')
    help_settings = help_settings or ui_layout_store.HelpSettingsStore(Path(console.data)/'ui-help-settings.json')
    keys=obj.get('sections')
    if not isinstance(keys,list) or not keys or any(not isinstance(k,str) or k not in MIGRATION_KEYS for k in keys) or len(set(keys))!=len(keys):raise core.SyncError('迁移模块无效')
    sensitive=obj.get('include_secrets') is True
    netdisk_gate=storage_locks.acquire(console,('netdisk',{}),*(('netdisk',{'provider':p}) for p in netdisk.PROVIDERS)) if 'netdisk' in keys and obj.get('action')=='import' else nullcontext()
    with netdisk_gate,console.dns_write_lock,console.quality_lock,bridge.lock,console.unified.lock,console.lock,display_preferences.lock,window_layouts.lock,help_settings.lock:
        raw=console.path().read_bytes();stored=yaml.safe_load(raw);cfg=copy.deepcopy(stored)
        items=server_storage.profiles(console.data)
        def cf_entries():return [('default',cfg.get('cloudflare',{})),*cfg.get('profiles',{}).get('cloudflare',{}).items()]
        def clean(service,value,resolve_env=False):
            value=copy.deepcopy(value)
            if service=='cloudflare':
                value.pop('record_filter',None);value.pop('link_naming',None)
            if not sensitive:
                for k in CREDENTIALS[service]:value.pop(k,None);value.pop(k+'_env',None)
            elif resolve_env:
                for k,env in CREDENTIALS[service].items():
                    if k not in value:value[k]=os.environ.get(value.get(k+'_env',env),'')
            return value
        if obj.get('action')=='export':
            out={}
            for k in keys:
                if k in CREDENTIALS:out[k]={'default':clean(k,cfg.get(k,{}),True),'groups':{i:clean(k,v) for i,v in cfg.get('profiles',{}).get(k,{}).items()}}
                elif k in ('sync','dns'):out[k]=cfg.get('tasks' if k=='sync' else 'dns_tasks',[])
                elif k=='monitor':out[k]={x:cfg.get(x,{}) for x in ('monitor','logging')}
                elif k=='history':out[k]=history_settings(cfg)
                elif k=='taskPlans':out[k]={x:copy.deepcopy(cfg[x]) for x in ('task_plan','task_plans') if x in cfg}
                elif k=='taskGroups':out[k]=copy.deepcopy(cfg.get('ui_task_groups',{}))
                elif k=='configFolds':out[k]=copy.deepcopy(cfg.get('ui_settings_collapsed',{}))
                elif k=='unified':out[k]=console.unified.migration_export()
                elif k in ('dns_filters','link_rules'):
                    field='record_filter' if k=='dns_filters' else 'link_naming';out[k]={i:v[field] for i,v in cf_entries() if field in v}
                elif k=='netdisk':out[k]=netdisk.migration_export(console,sensitive)
                elif k=='hosts':
                    fields=HOST_FIELDS|(HOST_SECRETS if sensitive else set());out[k]={'entries':{i:{x:v for x,v in h.items() if x in fields} for i,h in items.items()},'groups':server_storage.group_names(console.data,items)}
                elif k=='ip_groups':
                    p=console.data/'dns-ip-groups.json';out[k]=json.loads(p.read_text()) if p.exists() else []
                elif k=='office':
                    old=bridge.settings();out[k]={x:old.get(x,'') for x in ('office_url','sync_url')+(('secret',) if sensitive else ())}
                elif k=='uiPrefs':
                    display=display_preferences.read()['settings'] or {}
                    out[k]={'display':{n:v for n,v in display.items() if n not in ('terminalPrefs','terminalFunctions') and not n.startswith('spacing.')},
                            'windows':window_layouts.read()['windows'],
                            'help':help_settings.read()['settings'] or ui_layout_store.default_help_settings()}
                elif k=='uiLayout':
                    out[k]={n:v for n,v in (display_preferences.read()['settings'] or {}).items() if n.startswith('spacing.')}
                elif k in ('terminalPrefs','terminalFunctions'):
                    out[k]=(display_preferences.read()['settings'] or {}).get(k,{})
                elif k=='quality':
                    cache=quality_summary.read_cache(console.quality_path);out[k]={x:cache.get(x,[] if x=='manual_sources' else {}) for x in ('manual_sources','layouts','table_layouts')}
            return {'sections':out}
        data=obj.get('data')
        if obj.get('action')!='import' or obj.get('confirm') is not True or not isinstance(data,dict) or any(k not in data for k in keys):raise core.SyncError('请确认迁移操作')
        if obj.get('revision')!=core.digest(raw):raise core.SyncError('配置已变化，请重新加载')
        writes={};messages=[];unified_prepared=None;netdisk_items=None
        if 'netdisk' in keys:
            netdisk_items,missing=netdisk.migration_prepare(console,data['netdisk'],sensitive)
            writes[console.data/'netdisk-connections.json']=json.dumps(netdisk_items,ensure_ascii=False).encode()
            if 'renewal' in data['netdisk']:writes[console.data/netdisk_renewal.SETTINGS]=json.dumps(netdisk_renewal.validate_policy(data['netdisk']['renewal'])).encode()
            if missing:messages.append(f'{missing} 个网盘连接缺少授权，需重新登录；相关同步任务请核对后启用')
        if set(keys)&{'uiPrefs','uiLayout','terminalPrefs','terminalFunctions'}:
            display=display_preferences.read()['settings'] or {}
            if 'uiPrefs' in keys:
                bundle=ui_layout_store.validate_ui_bundle(data['uiPrefs'])
                if 'display' in bundle:
                    legacy_layout=any(k.startswith('spacing.') for k in bundle['display'])
                    display={k:v for k,v in display.items() if k in ('terminalPrefs','terminalFunctions') or (k.startswith('spacing.') and not legacy_layout)}
                    display.update(bundle['display'])
                    display['extrasInitialized']=True
                if 'windows' in bundle:
                    writes[window_layouts.path]=json.dumps({'windows':bundle['windows'],'authoritative':True},ensure_ascii=False).encode()
                if 'help' in bundle:
                    writes[help_settings.path]=json.dumps(bundle['help'],ensure_ascii=False).encode()
            if 'uiLayout' in keys:
                imported=ui_layout_store.validate_display_preferences(data['uiLayout'])
                if any(not k.startswith('spacing.') or v is None for k,v in imported.items()):raise core.SyncError('界面布局配置无效')
                display={k:v for k,v in display.items() if not k.startswith('spacing.')}
                display.update(imported)
            for k in ('terminalPrefs','terminalFunctions'):
                if k in keys:
                    display[k]=ui_layout_store.validate_terminal_preferences(k,data[k])
            writes[display_preferences.path]=json.dumps(ui_layout_store.validate_display_preferences(display),ensure_ascii=False).encode()
        if 'hosts' in keys:
            b=data['hosts']
            if not isinstance(b,dict) or not isinstance(b.get('entries'),dict) or not isinstance(b.get('groups'),list):raise core.SyncError('主机配置格式无效')
            if any(not isinstance(g,str) or not g.strip() or len(g)>64 or any(ord(ch)<32 for ch in g) for g in b['groups']):raise core.SyncError('主机分组无效')
            groups=sorted(set(b['groups'])|set(server_storage.group_names(console.data,items)))
            for i,h in b['entries'].items():
                if not re.fullmatch(r'[a-f0-9]{20}',i) or not isinstance(h,dict) or set(h)-(HOST_FIELDS|HOST_SECRETS):raise core.SyncError('主机配置无效')
                prev=items.get(i,{})
                if prev and any(h.get(k)!=prev.get(k) for k in ('protocol','host','port','username','root','share') if k!='share' or h.get('protocol')=='smb'):raise core.SyncError('主机 ID 冲突且连接身份不同')
                draft={k:v for k,v in h.items() if k in HOST_FIELDS or sensitive and k in HOST_SECRETS}
                missing=draft.get('auth_mode',prev.get('auth_mode'))=='key' and not draft.get('private_key',prev.get('private_key',''))
                if missing:draft['private_key']='migration-placeholder'
                item=server_storage.validate(draft,prev)
                if missing:item['private_key']=''
                if not prev:item['fingerprint']=''
                items[i]=item
            if len(items)>50 or len(groups)>200:raise core.SyncError('主机或分组超出上限')
            writes[console.data/'server-connections.json']=json.dumps(items,ensure_ascii=False).encode()
            writes[console.data/'server-groups.json']=json.dumps(groups,ensure_ascii=False).encode()
            messages.append('新主机需重新验证 SSH 指纹，缺少凭据时需补填')
        for service in CREDENTIALS:
            if service not in keys:continue
            b=data[service]
            if not isinstance(b,dict) or set(b)!={'default','groups'} or not isinstance(b['default'],dict) or not isinstance(b['groups'],dict):raise core.SyncError('连接组格式无效')
            for i,v in [('default',b['default']),*b['groups'].items()]:
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',i) or not isinstance(v,dict):raise core.SyncError('连接组无效')
                dest=cfg.setdefault(service,{}) if i=='default' else cfg.setdefault('profiles',{}).setdefault(service,{}).setdefault(i,{})
                dest.update(clean(service,v))
        for k,field in [('dns_filters','record_filter'),('link_rules','link_naming')]:
            if k in keys:
                if not isinstance(data[k],dict):raise core.SyncError('DNS 配置格式无效')
                for i,v in data[k].items():
                    if field=='record_filter':dns.record_filter(v)
                    else:dns.validate_link_naming(v)
                    if i=='default':cfg.setdefault('cloudflare',{})[field]=copy.deepcopy(v)
                    else:profiles.get(cfg,'cloudflare',i)[field]=copy.deepcopy(v)
        for k,field in [('sync','tasks'),('dns','dns_tasks')]:
            if k in keys:
                if not isinstance(data[k],list):raise core.SyncError('任务列表格式无效')
                cfg[field]=copy.deepcopy(data[k])
        if 'monitor' in keys:
            b=data['monitor']
            if not isinstance(b,dict) or set(b)!={'monitor','logging'} or any(not isinstance(v,dict) for v in b.values()):raise core.SyncError('监控配置无效')
            cfg.update(b)
        if 'history' in keys:
            try:cfg['history']=history_settings({'history':data['history']})
            except ValueError as exc:raise core.SyncError(str(exc)) from None
        if 'taskPlans' in keys:
            b=data['taskPlans']
            if not isinstance(b,dict) or set(b)-{'task_plan','task_plans'}:raise core.SyncError('共享计划格式无效')
            for key in ('task_plan','task_plans'):
                if key in b:cfg[key]=copy.deepcopy(b[key])
                else:cfg.pop(key,None)
            task_plan.config_validate(cfg)
        if 'taskGroups' in keys:
            b=data['taskGroups']
            if not isinstance(b,dict) or set(b)-{'sync','dns'}:raise core.SyncError('任务分组格式无效')
            for names in b.values():
                if not isinstance(names,list) or len(names)>200 or any(not isinstance(n,str) or not n.strip() or len(n)>60 or any(ord(ch)<32 for ch in n) for n in names):
                    raise core.SyncError('任务分组名称无效')
            cfg['ui_task_groups']=copy.deepcopy(b)
        if 'configFolds' in keys:
            b=data['configFolds']
            if not isinstance(b,dict) or len(b)>1000 or any(not isinstance(k,str) or not 1<=len(k)<=180 or type(v) is not bool for k,v in b.items()):
                raise core.SyncError('配置面板折叠状态无效')
            cfg['ui_settings_collapsed']=copy.deepcopy(b)
        if set(keys)&{'sync','dns','webdav','github','cloudflare','dns_filters','link_rules','monitor','taskPlans','taskGroups','configFolds','history'}:
            # Validate credentials using the existing configuration contract.
            edits={}
            if sensitive:
                for section,fields in credential_sections(cfg).items():
                    service=section.split(':')[0]
                    if service in keys:
                        dest=profiles.secret_section(cfg,section)
                        edits[section]={k:dest[k] for k in fields if k in dest}
            cfg=with_credentials(cfg,stored,edits)
            writes[console.managed]=console.validate_config(cfg,server_items=items)
        if 'hosts' in keys:
            bindings=set()
            for item in items.values():
                profile=item.get('webdav_profile')
                if not profile:continue
                if profile in bindings:raise core.SyncError('WebDAV 连接组重复关联')
                profiles.get(cfg,'webdav',profile)
                bindings.add(profile)
        if 'unified' in keys:
            if netdisk_items is not None:
                unified_prepared=console.unified.migration_prepare(data['unified'],cfg,items,netdisks=netdisk_items)
            else:unified_prepared=console.unified.migration_prepare(data['unified'],cfg,items)
            jobs,groups,limit,affected=unified_prepared
            writes[console.unified.path]=json.dumps(jobs,ensure_ascii=False).encode()
            writes[console.unified.group_path]=json.dumps(groups,ensure_ascii=False).encode()
            writes[console.unified.parallel_path]=json.dumps({'limit':limit}).encode()
            messages.append('新导入或已变更的万物同源任务保持暂停，请核对源端、目标端后手动启用')
        if 'taskPlans' in keys or 'unified' in keys:
            for job in (unified_prepared[0] if unified_prepared else console.unified.jobs).values():
                task_plan.resolve(job,cfg)
        if 'quality' in keys:
            b=data['quality']
            if not isinstance(b,dict) or set(b)!={'manual_sources','layouts','table_layouts'} or not isinstance(b['manual_sources'],list):raise core.SyncError('优选统计配置无效')
            cache=quality_summary.read_cache(console.quality_path);manual={}
            for t in [*cache.get('manual_sources',[]),*b['manual_sources']]:
                if not isinstance(t,dict):raise core.SyncError('统计来源无效')
                manual[quality_summary.source_entry(cfg,t,True)['id']]=t
            if len(manual)>100:raise core.SyncError('最多100个手动来源')
            cache['manual_sources']=list(manual.values())
            for k,validate in [('layouts',quality_summary.validate_layout),('table_layouts',quality_summary.validate_table_layout)]:
                if not isinstance(b[k],dict):raise core.SyncError('统计字段配置无效')
                for i,v in b[k].items():
                    if not re.fullmatch(r'[a-f0-9]{64}',i):raise core.SyncError('统计来源 ID 无效')
                    cache.setdefault(k,{})[i]=validate(v);cache['snapshots'].pop(i,None)
            writes[console.quality_path]=json.dumps(cache,ensure_ascii=False).encode()
        if 'ip_groups' in keys:
            p=console.data/'dns-ip-groups.json';existing=json.loads(p.read_text()) if p.exists() else []
            imported=data['ip_groups']
            if not isinstance(imported,list) or len(imported)>100 or not isinstance(existing,list):raise core.SyncError('IP 分组格式无效')
            merged={g['id']:g for g in existing}
            for g in imported:
                if not isinstance(g,dict) or set(g)!={'id','name','source_ip','members'} or not re.fullmatch(r'[a-f0-9]{32}',str(g.get('id',''))):raise core.SyncError('IP 分组格式无效')
                name=dns_ip_groups.label(g['name']);address=dns_ip_groups.ip(g['source_ip'])
                members=dns_ip_groups.valid_list(g['members'],dns_ip_groups.MAX_MEMBERS,'记录',min_count=0);seen=set();checked=[]
                for m in members:
                    if set(m)!={'profile_id','account','zone_id','zone','id','name','type'} or m['type'] not in ('A','AAAA') or not dns.ID.fullmatch(str(m['zone_id'])) or not dns.ID.fullmatch(str(m['id'])) or not re.fullmatch(r'[a-f0-9]{64}',str(m['account'])):raise core.SyncError('IP 分组记录无效')
                    profiles.get(cfg,'cloudflare',m['profile_id'])
                    zone=dns.hostname(m['zone']);host=dns.hostname(m['name'])
                    if host!=zone and not host.endswith('.'+zone):raise core.SyncError('IP 分组域名不匹配')
                    ident=dns_ip_groups.identity(m)
                    if ident in seen:raise core.SyncError('IP 分组存在重复记录')
                    seen.add(ident);checked.append(m)
                merged[g['id']]={'id':g['id'],'name':name,'source_ip':address,'members':checked}
            if len(merged)>100:raise core.SyncError('最多100个 IP 分组')
            writes[p]=json.dumps(list(merged.values()),ensure_ascii=False).encode()
            messages.append('IP 分组仅迁移绑定设置，不修改远端 DNS 记录；使用前会重新核验账户和记录')
        if 'office' in keys:
            b=data['office']
            if not isinstance(b,dict) or set(b)-{'office_url','sync_url','secret'}:raise core.SyncError('Office 配置无效')
            old=bridge.settings();o=b.get('office_url','');u=b.get('sync_url','');o=editor_bridge.origin(o) if o else '';u=editor_bridge.origin(u) if u else ''
            key=b.get('secret',old.get('secret','')) if sensitive else old.get('secret','')
            if not isinstance(key,str) or len(key)>4096 or any(ch in key for ch in '\r\n\x00'):raise core.SyncError('JWT 密钥无效')
            if o and (not u or o==u or u.startswith('https:') and o.startswith('http:') or len(key)<16):
                if not u or o==u or u.startswith('https:') and o.startswith('http:'):raise core.SyncError('Office 地址无效')
                messages.append('Office 缺少 JWT 密钥，已保留地址并等待补填密钥后启用')
            writes[bridge.settings_path]=json.dumps({'office_url':o,'sync_url':u,'secret':key,'local_enabled':False}).encode()
        previous={p:p.read_bytes() if p.exists() else None for p in writes};done=[]
        try:
            for p,v in writes.items():
                core.atomic_write(p,v);done.append(p);os.chmod(p,0o600)
        except Exception:
            for p in reversed(done):
                if previous[p] is None:p.unlink(missing_ok=True)
                else:core.atomic_write(p,previous[p]);os.chmod(p,0o600)
            raise
        if netdisk_items is not None:
            for ident in data['netdisk']['entries']:netdisk._browse_clear(console,ident)
        if unified_prepared is not None:console.unified.migration_apply(unified_prepared)
        if 'office' in keys:bridge.sessions.clear()
        if console.managed in writes:console.wake.set();console.unified.wake.set()
        return {'ok':True,'messages':messages}


def normalize_instances(raw):
    if not isinstance(raw,list) or len(raw)>20:
        raise core.SyncError('实例列表格式无效或超过20个')
    result=[];seen=set()
    for entry in raw:
        if not isinstance(entry,dict) or set(entry)!={'origin','name'}:
            raise core.SyncError('实例列表仅允许名称和服务器地址')
        origin,name=entry['origin'],entry['name']
        if not isinstance(origin,str) or not 1<=len(origin)<=512 or re.search(r'[\s\x00-\x1f\x7f\\]',origin):
            raise core.SyncError('服务器地址无效')
        if not isinstance(name,str) or not 1<=len(name.strip())<=60 or re.search(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]',name):
            raise core.SyncError('实例名称无效')
        try:
            u=urlsplit(origin)
            host=u.hostname;port=u.port
            if u.scheme not in ('http','https') or not host or u.username is not None or u.password is not None or u.path not in ('','/') or '?' in origin or '#' in origin or '%' in host:
                raise ValueError()
            if ':' in host:
                import ipaddress
                host='['+ipaddress.IPv6Address(host).compressed+']'
            elif not re.fullmatch(r'[a-z0-9.-]+',host):
                raise ValueError()
            if port is not None and not 1<=port<=65535:raise ValueError()
            value=u.scheme+'://'+host
            if port is not None and port!=(443 if u.scheme=='https' else 80):
                value+=':'+str(port)
        except (ValueError,TypeError):
            raise core.SyncError('仅支持不含凭据及路径的 HTTP/HTTPS 根地址')
        if value in seen:raise core.SyncError('实例地址重复')
        seen.add(value);result.append({'origin':value,'name':name.strip()})
    return result


def instance_registry(console,obj=None):
    path=console.data/'instances.json'
    with console.lock:
        try:
            raw=path.read_bytes()
        except FileNotFoundError:
            raw=None
        entries=normalize_instances(json.loads(raw)) if raw is not None else []
        revision=core.digest(raw) if raw is not None else None
        if obj is None:
            return {'instances':entries,'revision':revision,'initialized':raw is not None}
        if obj.get('revision')!=revision:
            raise core.SyncError('实例列表已被其他设备修改，请刷新后重试')
        entries=normalize_instances(obj.get('instances'))
        data=json.dumps(entries,ensure_ascii=False,separators=(',',':')).encode('utf-8')
        core.atomic_write(path,data)
        return {'instances':entries,'revision':core.digest(data),'initialized':True}


class Console:
    def __init__(self, config, data):
        self.seed = Path(config)
        self.data = Path(data)
        self.managed = self.data / 'web-config.yaml'
        self.lock = threading.RLock()
        self.dns_write_lock = threading.RLock()
        from storage_locks import StorageLocks
        self.file_write_lock = StorageLocks()
        self.quality_lock = threading.Lock()
        self.quality_path = self.data / "quality-summary.json"
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.netdisk_renewal = netdisk_renewal.Manager(self)
        self.unified = unified_sync.Manager(self)
        self.pending = set()
        self.dns_pending = set()
        self.dns_state_path = self.data/'dns-state.json'
        try:
            self.dns_status = json.loads(self.dns_state_path.read_text())
            if not isinstance(self.dns_status,dict): self.dns_status = {}
        except (OSError, ValueError): self.dns_status = {}
        for value in self.dns_status.values():
            if isinstance(value,dict):
                value.pop('next_run',None); value.pop('poll_interval',None); value.pop('schedule_kind',None)
                if value.get('state')=='running': value['state']='waiting'
            if isinstance(value,dict) and value.get('state')=='error' and value.get('error')==dns.NO_RECORDS_MESSAGE:
                value.update(state='no_records',selected_count=0,old_count=None,removed=0,added=0,total=None,error=None)
                value.pop('signature',None)
        self.history = History(self.data / 'history.sqlite3', lambda: self.history_days('sync_days'))
        self.dns_history = DNSHistory(self.data / 'dns-history.sqlite3', lambda: self.history_days('dns_days'))
        self.unified_history = UnifiedHistory(self.data / 'unified-history.sqlite3', lambda: self.history_days('unified_days'))
        self.status = {'running': False, 'last_cycle': None, 'tasks': {}, 'error': None}

    def path(self):
        return self.managed if self.managed.exists() else self.seed

    def history_days(self, key):
        # Read only persisted policy; a failed or unconfirmed edit cannot prune records.
        with self.lock:
            return history_settings(yaml.safe_load(self.path().read_bytes()))[key]

    def config(self):
        with self.lock:
            raw = self.path().read_bytes()
            stored = yaml.safe_load(raw)
            return {'config': public_config(stored), 'credential_status': credential_status(stored), 'revision': core.digest(raw), 'managed': self.managed.exists(), 'webdav_aliases':[server_storage.public(i,c) for i,c in server_storage.profiles(self.data).items() if c.get('category')=='webdav']}

    def credentials(self, obj):
        # Only the authenticated, CSRF-protected endpoint reveals values. Normal
        # config responses, advanced editor, exports and logs remain redacted.
        with self.lock:
            raw = self.path().read_bytes()
            if obj.get('revision') != core.digest(raw):
                raise core.SyncError('配置已修改，请重新加载')
            stored = yaml.safe_load(raw)
            values = {section: {key: profiles.secret_section(stored,section).get(key, '' if ':' in section else os.environ.get(profiles.secret_section(stored,section).get(key+'_env', env), ''))
                                for key, env in keys.items()}
                      for section, keys in credential_sections(stored).items()}
            return {'credentials': values}

    def save_token(self, obj):
        # Save just the Token, without committing unrelated unsaved forms or
        # requiring a repository to have already been selected.
        with self.lock:
            raw = self.path().read_bytes()
            if obj.get('revision') != core.digest(raw):
                raise core.SyncError('配置已被其他操作修改，请重新加载后编辑')
            token = core.github_token({'token': obj.get('token')})
            if len(token) > 8192:
                raise core.SyncError('Token 过长，请重新复制完整 Token')
            stored = yaml.safe_load(raw)
            ident = obj.get('profile_id', 'default')
            if ident == 'default':
                stored.setdefault('github', {})['token'] = token
            else:
                if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', ident):
                    raise core.SyncError('连接组标识无效')
                groups = stored.setdefault('profiles', {}).setdefault('github', {})
                if ident not in groups:
                    if len(groups) >= 50:
                        raise core.SyncError('每类最多50个附加连接组')
                    label = obj.get('label', '')
                    if not isinstance(label, str) or len(label) > 80 or any(c in label for c in '\r\n\x00'):
                        raise core.SyncError('连接组名称无效')
                    # Explicit token save may establish a new group, but must not
                    # commit any other pending settings or inherit default secrets.
                    groups[ident] = {'label': label}
                groups[ident]['token'] = token
            core.atomic_write(self.managed, yaml.safe_dump(stored, allow_unicode=True, sort_keys=False).encode())
            # The regular monitor will pick up the Token on its next cycle.
            return self.config()

    def validate_config(self, cfg, server_items=None):
        bindings=set()
        cfg.pop('_webdav_aliases',None)
        items=server_items if server_items is not None else server_storage.profiles(self.data)
        for item in items.values():
            profile=item.get('webdav_profile')
            if not profile:continue
            if profile in bindings:raise core.SyncError('WebDAV 连接组重复关联')
            profiles.get(cfg,'webdav',profile)
            bindings.add(profile)
        normalize_download_settings(cfg)
        try:cfg['history']=history_settings(cfg)
        except ValueError as exc:raise core.SyncError(str(exc)) from None
        raw = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False).encode()
        with tempfile.TemporaryDirectory(dir=self.data,prefix='.validate-') as tmp_dir:
            tmp_path=Path(tmp_dir)/'config.yaml'
            tmp_path.write_bytes(raw)
            checked = core.load_config(tmp_path, allow_no_tasks=True,server_items=items)
            for task in checked['tasks']:
                if task['source'].startswith('server://'):
                    ident,_=server_storage.parse_reference(task['source']);server_storage.saved(self.data,ident) if server_items is None else (server_items[ident] if ident in server_items else (_ for _ in ()).throw(core.SyncError('服务器连接不存在：'+ident)))
                else: profiles.webdav_path(profiles.get(checked,'webdav',task.get('webdav_profile','default')),task['source'])
                if Path(task['source']).suffix.lower() not in ('.csv', '.xls', '.xlsx', '.xlsm'):
                    raise core.SyncError('源文件扩展名必须是 csv/xls/xlsx/xlsm')
            for task in checked.get('dns_tasks',[]):
                if task.get('enabled',True) and task.get('source_kind')=='server':
                    ident,_=server_storage.parse_reference(task['source']);server_storage.saved(self.data,ident) if server_items is None else (server_items[ident] if ident in server_items else (_ for _ in ()).throw(core.SyncError('服务器连接不存在：'+ident)))
        return raw

    def import_config(self, obj):
        # Validate the imported draft, but do not save or trigger a sync.
        # Keep credentials already configured on this installation.
        with self.lock:
            stored = yaml.safe_load(self.path().read_bytes())
            cfg = with_credentials(obj.get('config'), stored, {})
            # Preserve legacy environment references as well as explicit values.
            for section, keys in CREDENTIALS.items():
                if section not in cfg: continue
                for key in keys:
                    env_key = key + '_env'
                    if env_key in stored.get(section, {}):
                        cfg[section][env_key] = stored[section][env_key]
                    else:
                        cfg[section].pop(env_key, None)
            self.validate_config(cfg)
            return {'config': public_config(cfg)}

    def save(self, obj):
        with self.lock:
            if obj.get('revision') != self.config()['revision']:
                raise core.SyncError('配置已被其他操作修改，请重新加载后编辑')
            cfg = with_credentials(obj.get('config'), yaml.safe_load(self.path().read_bytes()), obj.get('credentials', {}))
            # JSON input has no custom YAML tags. Retain disabled tasks and comments are not required.
            raw = self.validate_config(cfg)
            core.atomic_write(self.managed, raw)
            self.wake.set()
            return self.config()

    def scoped_request(self,obj,service):
        ident=obj.get('profile_id','default')
        with self.lock:
            stored=yaml.safe_load(self.path().read_bytes())
        if not ident or ident=='default': return obj,stored
        if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',ident): raise core.SyncError('连接组标识无效')
        original=stored.get('profiles',{}).get(service,{}).get(ident,{})
        previous={**original,**{k:original.get(k,'') for k in CREDENTIALS[service]}}
        return obj,{**stored,service:previous}

    def github_discover(self, obj):
        """Read-only discovery, independent of WebDAV and incomplete task forms."""
        mode = obj.get('mode')
        if mode not in ('repos', 'branches'):
            raise core.SyncError('未知 GitHub 查询类型')
        with self.lock:
            _,stored=self.scoped_request(obj,'github')
            edits = obj.get('credentials', {})
            if not isinstance(edits, dict):
                raise core.SyncError('认证信息格式无效')
            # Use the saved environment fallback, not arbitrary client-supplied env names.
            proxy = obj.get('github', stored.get('github',{}))
            if not isinstance(proxy,dict): raise core.SyncError('GitHub 配置无效')
            gh = {'owner':'placeholder', 'repo':'placeholder', 'timeout':15,
                  **{k:proxy[k] for k in ('proxy_mode','proxy_url') if k in proxy},
                  'token_env':stored.get('github',{}).get('token_env','GITHUB_TOKEN')}
            candidate = with_credentials({'github':gh,'webdav':{}}, stored,
                                         {'github':edits.get('github',{})})['github']
        client = core.GitHub(candidate)
        try:
            def get(path, params=None):
                with client.session.get(client.api_root+path, params=params,
                                        timeout=15, allow_redirects=False) as r:
                    if r.status_code != 200:
                        message = {401:'Token 无效或已过期，请重新创建并填写', 403:'权限不足或请求受限，请检查 Token 授权范围，稍后重试',
                                   404:'资源不存在或无权访问，请确认仓库及 Token 授权', 429:'请求过于频繁，请稍后重试'}
                        raise core.SyncError(f'GitHub HTTP {r.status_code} · '+message.get(r.status_code,'GitHub 服务暂不可用，请稍后重试'))
                    return r.json()
            def pages(path, **params):
                for page in range(1, 101):
                    items = get(path, dict(params, per_page=100, page=page))
                    if not isinstance(items,list):
                        raise core.SyncError('GitHub 列表响应格式无效')
                    yield from items
                    if len(items)<100:
                        return
                raise core.SyncError('列表超过 10000 项，请手动填写目标')
            if mode == 'repos':
                user = get('/user')
                repos = []
                for item in pages('/user/repos', affiliation='owner,collaborator,organization_member', sort='full_name'):
                    repos.append({'owner':item['owner']['login'], 'name':item['name'],
                                  'default_branch':item.get('default_branch','main'),
                                  'private':bool(item.get('private')), 'archived':bool(item.get('archived'))})
                repos.sort(key=lambda x:(x['owner'].casefold(),x['name'].casefold()))
                return {'login':user['login'], 'repositories':repos}
            owner, repo = obj.get('owner'), obj.get('repo')
            if not all(isinstance(x,str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',x) and x not in ('.','..') for x in (owner,repo)):
                raise core.SyncError('请指定有效的仓库所属账号和名称')
            path='/repos/'+quote(owner,safe='')+'/'+quote(repo,safe='')+'/branches'
            return {'branches':[{'name':x['name'], 'protected':bool(x.get('protected'))} for x in pages(path)]}
        except core.SyncError:
            raise
        except core.requests.exceptions.SSLError:
            raise core.SyncError('证书验证失败，请检查服务器时间和 CA 证书') from None
        except core.requests.exceptions.Timeout:
            raise core.SyncError('连接超时，请检查 Docker 容器到 api.github.com 的网络后重试') from None
        except core.requests.exceptions.ConnectionError:
            raise core.SyncError('无法连接 GitHub，请检查 Docker 容器的网络、DNS 或代理设置') from None
        except UnicodeError:
            raise core.SyncError('Token 或响应编码异常，请重新复制 Token 后重试') from None
        except Exception:
            raise core.SyncError('无法读取 GitHub 数据，请检查 Token 和网络后重试') from None
        finally:
            client.session.close()

    def test_connection(self, obj):
        service = obj.get('service')
        if service not in ('github','webdav'):
            raise core.SyncError('未知连接类型')
        with self.lock:
            _,stored=self.scoped_request(obj,service)
            draft = obj.get('config')
            if not isinstance(draft, dict):
                raise core.SyncError('配置格式无效')
            # Validate this service independently of the other service/task forms.
            other = 'github' if service == 'webdav' else 'webdav'
            dummy = {'github': {'owner':'placeholder','repo':'placeholder'}, 'webdav': {'url':'https://example.invalid'}}
            relevant = {service: draft.get(service), other: dummy[other], 'tasks': []}
            edits = obj.get('credentials', {})
            if not isinstance(edits, dict):
                raise core.SyncError('认证信息格式无效')
            candidate = with_credentials(relevant, stored, {service: edits.get(service,{})})
            with tempfile.TemporaryDirectory(dir=self.data,prefix='.validate-') as tmp_dir:
                tmp_path=Path(tmp_dir)/'config.yaml'
                tmp_path.write_bytes(yaml.safe_dump(candidate).encode())
                cfg = core.load_config(tmp_path, allow_no_tasks=True)[service]
        cfg['timeout'] = min(cfg['timeout'], 15)
        tasks = draft.get('tasks', [])
        if isinstance(tasks,list): tasks=[t for t in tasks if isinstance(t,dict) and (t.get(service+'_profile') or 'default')==(obj.get('profile_id') or 'default')]
        if not isinstance(tasks, list):
            raise core.SyncError('tasks 必须为列表')
        checks = []
        def add(label, state, detail):
            checks.append({'label':label,'state':state,'detail':detail})
        def result():
            return {'ok':bool(checks) and not any(x['state']=='error' for x in checks) and any(x['state']=='ok' for x in checks), 'checks':checks}
        client = None
        try:
            if service == 'webdav':
                core.source_url(cfg['url'], 'probe')  # validate base URL before sending credentials
                client = core.WebDAV(cfg)
                root_ok = False
                # Depth 0 is read-only; limit XML read and require real DAV response.
                try:
                    with client.session.request('PROPFIND', cfg['url'].rstrip('/')+'/', headers={'Depth':'0','Content-Type':'application/xml'}, data=b'<propfind xmlns="DAV:"><prop><resourcetype/></prop></propfind>', timeout=cfg['timeout'], verify=cfg['verify_ssl'], stream=True) as r:
                        if r.status_code == 207:
                            raw = r.raw.read(65537, decode_content=True)
                            if len(raw)<=65536:
                                xml = ET.fromstring(raw)
                                root_ok = xml.tag == '{DAV:}multistatus' and any(' 200 ' in (node.text or '') for node in xml.iter('{DAV:}status'))
                        add('WebDAV 根目录', 'ok' if root_ok else 'warn', f'HTTP {r.status_code}'+(' · WebDAV 响应正常' if root_ok else ' · 未确认目录访问，将检查源文件'))
                except Exception as exc:
                    add('WebDAV 根目录','warn',core.safe_error(exc))
                sources = [t['source'] for t in tasks if isinstance(t,dict) and t.get('enabled',True) and isinstance(t.get('source'),str) and t['source']]
                if not sources and not root_ok:
                    add('WebDAV 连接','error','无法验证根目录；请检查地址、认证或添加源文件')
                for source in dict.fromkeys(sources):
                    try:
                        raw = client.download(source)
                        head = raw[:512].lstrip().lower()
                        if head.startswith((b'<!doctype html', b'<html')):
                            raise core.SyncError('返回 HTML 页面而不是表格（可能是登录页）')
                        suffix = Path(source).suffix.lower()
                        if suffix in ('.xlsx','.xlsm') and not raw.startswith(b'PK'):
                            raise core.SyncError('返回数据不是预期的 Excel 文件')
                        if not raw:
                            raise core.SyncError('源文件为空')
                        add('源文件 '+source,'ok',f'读取成功 · {len(raw)} 字节')
                    except Exception as exc:
                        add('源文件 '+source,'error',core.safe_error(exc))
                for t in tasks:
                    if not isinstance(t,dict) or t.get('sync_type') != 'webdav_table' or not t.get('enabled',True) or not t.get('target'):
                        continue
                    try:
                        raw,etag = tables.target_read(client,t)
                        if raw is None:
                            add('汇总目标 '+t['target'],'warn','文件不存在，已允许创建；未验证写权限')
                        else:
                            wb,ws = tables.open_target(raw,t); wb.close()
                            add('汇总目标 '+t['target'],'ok' if tables.strong_etag(etag) else 'warn','工作表读取成功；写入需 PUT 权限，条件上传不兼容时可启用单写入者兼容模式')
                    except Exception as exc:
                        add('汇总目标 '+t['target'],'error',core.safe_error(exc))
            else:
                if not cfg.get('owner') or not cfg.get('repo'):
                    raise core.SyncError('请先选择 GitHub 仓库')
                client = core.GitHub(cfg)
                with client.get(client.base, timeout=cfg['timeout']) as r:
                    if r.status_code!=200:
                        add('GitHub 仓库','error',f'HTTP {r.status_code} · 检查 Token、仓库名和授权'); return result()
                    info = r.json()
                add('GitHub 仓库','ok','仓库访问正常')
                with client.get(client.base+'/branches/'+quote(cfg['branch'],safe=''),timeout=cfg['timeout']) as r:
                    if r.status_code!=200:
                        add('目标分支','error',f'HTTP {r.status_code} · 检查分支名和权限'); return result()
                add('目标分支','ok','分支访问正常')
                for t in tasks:
                    if not isinstance(t,dict) or tables.is_table(t) or not t.get('enabled',True) or not isinstance(t.get('target'),str) or not t['target']:
                        continue
                    target=t['target']
                    try:
                        if any(p in ('','.','..') for p in target.split('/')) or '\\' in target:
                            raise core.SyncError('目标文件路径无效')
                        raw, sha = client.read(target, t.get('create_if_missing',False) is True)
                        raw.decode('utf-8-sig')
                        add('目标文件 '+target,'ok' if sha else 'warn','读取成功 · UTF-8 文本' if sha else '文件不存在，已允许创建；未验证创建权限')
                    except Exception as exc:
                        add('目标文件 '+target,'error',core.safe_error(exc))
                push = info.get('permissions',{}).get('push')
                add('写入权限','warn','仓库返回 push=false；请检查写入授权。' if push is False else '只读检测通过不代表可写；请确保 Token 的 Contents: Read and write，并检查分支保护。')
        except Exception as exc:
            add('连接检测','error',core.safe_error(exc))
        finally:
            if client: client.session.close()
        return result()

    def preview_config(self, obj, formatting=False):
        """Validate only fields relevant to a read-only test, even for disabled tasks."""
        task = obj.get('task')
        if not isinstance(task, dict):
            raise core.SyncError('任务配置格式无效')
        keys = ('source', 'sheet', 'start_row', 'csv_encoding', 'csv_delimiter', 'ip_column')
        selected = {k: task[k] for k in keys if k in task}
        selected.update(name='文件测试', enabled=True, target='preview.txt')
        if formatting:
            selected.update({k: task[k] for k in ('output_fields', 'field_separator', 'region_column', 'speed_column', 'speed_unit', 'speed_decimals') if k in task})
            selected['source'] = 'preview.csv'
            if tables.is_table(task):
                selected.update(sync_type='webdav_table',table_mode=task.get('table_mode','all'),target='preview-target.xlsx')
        else:
            selected['output_fields'] = []
            if not selected.get('ip_column'):
                selected.pop('ip_column', None)
        candidate = {'webdav': {'url':'https://example.invalid'}, 'github': {'owner':'placeholder','repo':'placeholder'}, 'tasks':[selected]}
        if not formatting:
            alias=server_storage.resolve_webdav(self.data,obj.get('profile_id','default'))
            if alias and not str(selected.get('source','')).startswith('server://'):
                selected['source']='server://'+alias[0]+'/'+server_storage.webdav_path(selected.get('source',''))
            if str(selected.get('source','')).startswith('server://'):
                ident,_=server_storage.parse_reference(selected['source']);server_storage.saved(self.data,ident)
                candidate['webdav']={'url':'https://example.invalid'}
            else:
                candidate['webdav'] = obj.get('webdav')
                edits = obj.get('credentials', {})
                with self.lock:
                    _,stored=self.scoped_request(obj,'webdav')
                    candidate = with_credentials(candidate, stored, {'webdav': edits} )
        with tempfile.TemporaryDirectory(dir=self.data,prefix='.validate-') as tmp_dir:
            tmp_path=Path(tmp_dir)/'config.yaml'
            tmp_path.write_bytes(yaml.safe_dump(candidate).encode())
            return core.load_config(tmp_path)

    def test_file(self, obj):
        cfg = self.preview_config(obj)
        task = cfg['tasks'][0]
        if task['source'].startswith('server://'):
            raw=server_storage.download_reference(task['source'],self.data)
        else:
            dav = core.WebDAV(cfg['webdav'])
            try: raw = dav.download(task['source'])
            finally: dav.session.close()
        start = task['start_row']
        header, samples = [], []
        count = valid = width = data_width = 0
        raw_ip = obj['task'].get('ip_column', 'A')
        # Source inspection must work even if a saved selector no longer matches.
        ip_index = core.col_index(task['ip_column'], 'IP 列') if raw_ip and not core.header_aliases(task['ip_column']) else None
        header_error = None
        # Read actual cells, not just the currently selected output columns.
        # Header is the row immediately preceding the configured start row.
        first = max(1, start-1)
        try:
            for i, row in enumerate(core.iter_rows(raw, dict(task,start_row=first), None), first):
                ip_value = core.clean_cell(row[ip_index]) if ip_index is not None and ip_index < len(row) else ''
                has_record = bool(ip_value) if ip_index is not None else any(core.clean_cell(v) for v in row)
                if i < start or has_record:
                    n = len(row)
                    while n and row[n-1] in (None,''): n -= 1
                    data_width = max(data_width,n)
                if i < start or len(samples) < 10:
                    cells = [core.clean_cell(v) for v in row]
                    while cells and not cells[-1]: cells.pop()
                    if i < start:
                        header = cells
                        if raw_ip and core.header_aliases(task['ip_column']):
                            try: ip_index=core.resolve_column(task['ip_column'],header,'IP 列')
                            except core.SyncError as exc: header_error=str(exc)
                # Count records in the selected IP column, or nonempty rows before selection.
                if i >= start and has_record:
                    count += 1
                    valid += core.ip_key(ip_value) is not None
                    if len(samples) < 10:
                        samples.append({'row':i,'cells':cells})
                width = max(width, len(row))
        except UnicodeError:
            raise core.SyncError('CSV 编码不匹配，请检查 CSV 编码设置') from None
        except (LookupError, ValueError) as exc:
            if isinstance(exc, core.SyncError): raise
            raise core.SyncError('表格解析失败，请检查文件格式、编码及工作表设置') from None
        result = {'source':task['source'], 'bytes':len(raw), 'sheet':task['sheet'], 'start_row':start,
                  'count':count, 'valid_ips':valid, 'width':width, 'data_width':data_width, 'header':header, 'samples':samples, 'header_error':header_error}
        if len(json.dumps(result,ensure_ascii=False).encode()) > 240*1024:
            raise core.SyncError('表格样本过大（超过 240 KiB），无法在网页安全预览')
        return result

    def format_sample(self, obj):
        task = self.preview_config(obj, formatting=True)['tasks'][0]
        samples = obj.get('samples')
        if core.uses_header_selectors(task):
            header=obj.get('header')
            if not isinstance(header,list) or len(header)>16384 or any(not isinstance(v,str) for v in header):
                raise core.SyncError('请先读取实际表头，再预览智能匹配结果')
            task=core.resolve_task_columns(task,header)
        if not isinstance(samples,list) or len(samples)>10:
            raise core.SyncError('预览样本无效')
        if tables.is_table(task):
            indexed, separator = [], ''
        else:
            indexed, separator = core.output_spec(task)
        if tables.is_table(task):
            task['source'] = obj['task'].get('source','preview.csv')
        result = []
        for item in samples:
            if not isinstance(item,dict) or type(item.get('row')) is not int or item['row'] < 1 or not isinstance(item.get('cells'),list) or len(item['cells'])>16384 or any(not isinstance(v,str) for v in item['cells']):
                raise core.SyncError('预览行格式无效')
            try:
                if tables.is_table(task):
                    values = tables.project_row(item['cells'],task,item['row'])
                    if values is not None and task.get('table_mode','all')=='all':
                        width=obj.get('width',len(values))
                        if type(width) is not int or not 0<=width<=16383:
                            raise core.SyncError('表格列数超出 XLSX 限制')
                        values += [None]*max(0,width-len(values))
                    line = tables.text_preview([values],task=task).rstrip('\n') if values is not None else ''
                else:
                    line = core.format_row(item['cells'], item['row'], indexed, separator, core.col_index(task['ip_column'], 'IP 列'))
                entry = {'row':item['row'],'text':line or ''}
                if tables.is_table(task) and values is not None:
                    entry['cells'] = [tables.date_text(tables.date.today()), *[core.clean_cell(v) for v in tables.display_values(values,task)]]
                result.append(entry)
            except core.SyncError as exc:
                result.append({'row':item['row'],'error':str(exc)})
        return {'rows':result}

    def trigger(self, name):
        with self.lock:
            cfg = core.load_config(self.path(), allow_no_tasks=True,data_dir=self.data)
            names = {t['name'] for t in cfg['tasks']}
            if name is not None and name not in names:
                raise core.SyncError('任务不存在或未启用')
            if not names:
                raise core.SyncError('没有启用的任务')
            self.pending.update(names if name is None else {name})
            self.wake.set()

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps({**self.status,'dns_tasks':self.dns_status}, ensure_ascii=False))

    def mark(self, task, **kwargs):
        with self.lock:
            self.status['tasks'].setdefault(task, {}).update(kwargs)

    def file_settings(self,obj,service):
        with self.lock:
            _,stored=self.scoped_request(obj,service)
            settings=obj.get(service,stored.get(service))
            if not isinstance(settings,dict): raise core.SyncError('连接配置无效')
            # Never accept arbitrary environment-variable names from a browser request.
            settings={k:v for k,v in settings.items() if not k.endswith('_env')}
            for key in CREDENTIALS[service]:
                envkey=key+'_env'
                if envkey in stored.get(service,{}): settings[envkey]=stored[service][envkey]
            edits=obj.get('credentials',{})
            if not isinstance(edits,dict): raise core.SyncError('认证配置无效')
            candidate={'github':{'owner':'placeholder','repo':'placeholder'},'webdav':{'url':'https://example.invalid'},'tasks':[]}
            candidate[service]=settings
            candidate=with_credentials(candidate,stored,{service:edits.get(service,{})})
            with tempfile.TemporaryDirectory(dir=self.data,prefix='.validate-') as tmp_dir:
                tmp_path=Path(tmp_dir)/'config.yaml'
                tmp_path.write_bytes(yaml.safe_dump(candidate).encode())
                cfg=core.load_config(tmp_path,allow_no_tasks=True)[service]
        cfg['timeout']=min(cfg['timeout'],30)
        if service=='github' and (not cfg.get('owner') or not cfg.get('repo')): raise core.SyncError('请先选择 GitHub 仓库和分支')
        return cfg

    def browse_files(self,obj):
        role,kind=obj.get('role'),obj.get('kind')
        if role not in ('source','target') or kind not in ('github','webdav_table','local_table'):
            raise core.SyncError('文件浏览类型无效')
        folder=file_browser.directory(obj.get('path',''))
        manage=obj.get('manage') is True
        if role=='target' and kind=='local_table':
            items=file_manage.local_list(self.data,folder) if manage else file_browser.local(self.data,folder)
        else:
            service='github' if role=='target' and kind=='github' else 'webdav'
            alias=server_storage.resolve_webdav(self.data,obj.get('profile_id','default')) if service=='webdav' else None
            if alias:
                with storage_manager.ManagedStorage('server',alias[1],self.data,remote_pool=server_storage.manual_pool(self)) as storage:
                    items=storage.remote.list(folder)
                return file_browser.finish(items,folder,'target' if manage else role,'github' if manage else kind)
            cfg=self.file_settings(obj,service)
            items=file_browser.github(cfg,folder,metadata=True) if service=='github' else file_browser.webdav(cfg,folder,metadata=True)
        if manage:
            return file_browser.finish(items,folder,'target','github')
        return file_browser.finish(items,folder,role,kind)

    def manage_file(self,obj):
        role,kind=obj.get('role'),obj.get('kind')
        if role not in ('source','target') or kind not in ('github','webdav_table','local_table'):
            raise core.SyncError('文件浏览类型无效')
        service='local' if role=='target' and kind=='local_table' else 'github' if role=='target' and kind=='github' else 'webdav'
        alias=server_storage.resolve_webdav(self.data,obj.get('profile_id','default')) if service=='webdav' else None
        if alias:
            adapter=storage_manager.ManagedStorage('server',alias[1],self.data,max_bytes=unified_sync.LIMIT,remote_pool=server_storage.manual_pool(self))
            with self.file_write_lock,adapter as storage:
                return unified_sync.picker_operation(storage,storage_manager.path(obj.get('path','')),obj)
        cfg={} if service=='local' else self.file_settings(obj,service)
        if service=='local':
            adapter=unified_sync.Local(self.data,'local-tables')
        else:adapter=storage_manager.ManagedStorage(service,cfg,self.data,max_bytes=unified_sync.LIMIT)
        with self.file_write_lock, adapter as storage:
            return unified_sync.picker_operation(storage,storage_manager.path(obj.get('path','')),obj)

    def clear_history(self,obj):
        if obj.get('confirm') is not True: raise core.SyncError('请确认清空任务历史记录')
        name=obj.get('name')
        history=self.history_for(obj,name)
        return {'ok':True,'removed':history.clear(name)}

    def history_for(self,obj,name):
        kind=obj.get('kind','sync')
        if kind not in ('sync','dns') or not isinstance(name,str):
            raise core.SyncError('历史记录查询参数无效')
        with self.lock:
            stored=yaml.safe_load(self.path().read_bytes())
            if not any(t.get('name')==name for t in stored.get('dns_tasks' if kind=='dns' else 'tasks',[])):
                raise core.SyncError('任务不存在')
        return self.dns_history if kind=='dns' else self.history

    def history_page(self, obj):
        name, page = obj.get('name'), obj.get('page', 1)
        if not isinstance(name, str) or type(page) is not int or page < 1:
            raise core.SyncError('历史记录查询参数无效')
        return self.history_for(obj,name).page(name, page)

    def record_history(self, task, result, stats, forced=False, error=None):
        try:
            self.history.record(task, result, stats, forced, error)
        except Exception as exc:
            # A local history failure must not retry an already successful remote write.
            core.LOG.error('[%s] 历史记录保存失败: %s', task['name'], core.safe_error(exc))

    def dns_settings(self, obj):
        with self.lock:
            _,stored=self.scoped_request(obj,'cloudflare')
            draft=obj.get('settings',{})
            if not isinstance(draft,dict): raise core.SyncError('DNS 托管配置无效')
            edits=obj.get('credentials',{})
            draft={k:v for k,v in draft.items() if not k.endswith('_env')}
            candidate=with_credentials({'webdav':{},'github':{},'cloudflare':draft},stored,{'cloudflare':edits})
            settings=candidate['cloudflare']
            for k in ('account_id_env','token_env'):
                if k in stored.get('cloudflare',{}): settings[k]=stored['cloudflare'][k]
        return settings

    def dns_discover(self, obj, records=False):
        settings=self.dns_settings(obj)
        keyword=obj.get("keyword", "")
        if not isinstance(keyword,str) or len(keyword)>253: raise core.SyncError("域名关键词无效")
        keyword=keyword.strip()
        selection=dns.record_filter(obj['record_filter']) if 'record_filter' in obj else dns.record_filter({'mode':'selected','keywords':[keyword]}) if keyword else dns.record_filter()
        if records and selection['mode']=='selected' and not (selection['keywords'] or selection['names']):
            raise core.SyncError('请先设置关键词或选择已有记录名称')
        with dns.Cloudflare(settings) as cf:
            if not records: return {'zones':cf.zones()}
            selected=dns.zones_config(settings)
            groups=[]
            available=cf.zones()
            errors=[]
            for zone_id,name in selected.items():
                try:
                    cf.check_listed_zone(zone_id,name,available,require_active=False)
                    groups.extend({'zone_id':zone_id,'zone':name,**r} for r in dns.display_groups(dns.filtered_records(cf,zone_id,selection)))
                except (core.SyncError, core.requests.RequestException) as exc:
                    errors.append({'zone':name,'error':core.safe_error(exc)})
            return {'records':groups,'errors':errors}

    def dns_record_details(self,obj):
        settings=self.dns_settings(obj)
        with dns.Cloudflare(settings) as cf:
            _,rows=dns.manual_group(cf,dns.zones_config(settings),cf.zones(),obj.get('group'))
            return {'snapshot':dns.record_snapshot(rows),'records':[{k:r.get(k) for k in ('id','content','ttl','proxied','proxiable','priority','comment')} for r in rows]}

    def dns_record_change(self,obj):
        if obj.get('confirm') is not True: raise core.SyncError('请确认 DNS 变更')
        action=obj.get('action'); groups=obj.get('groups')
        if action not in ('delete_groups','delete_record','edit_ip','edit_comment','proxy_on','proxy_off','record_proxy','add_record','create_group','edit_group') or not isinstance(groups,list) or not 1<=len(groups)<=200:
            raise core.SyncError('DNS 操作或选择范围无效')
        if action in ('delete_record','edit_ip','edit_comment','record_proxy','add_record','create_group','edit_group') and len(groups)!=1: raise core.SyncError('请选择单个记录组')
        settings=self.dns_settings(obj)
        with self.dns_write_lock, dns.Cloudflare(settings) as cf:
            selected=dns.zones_config(settings); available=cf.zones(); plans={}; seen=set()
            # Preflight every selected group before sending any mutations.
            for group in groups:
                zone,rows=dns.manual_group(cf,selected,available,group)
                key=(zone,group['name'].lower().rstrip('.'),group['type'])
                if key in seen: raise core.SyncError('重复选择 DNS 记录组')
                seen.add(key)
                body=(dns.edit_group_plan(cf,zone,selected[zone],group,rows,obj.get('draft'))
                      if action=='edit_group' else dns.manual_plan(group,rows,action,obj.get('record_id'),obj.get('content'),obj.get('proxied'),obj.get('ttl',1),obj.get('comment')))
                plan=plans.setdefault(zone,{})
                for k,v in body.items(): plan.setdefault(k,[]).extend(v)
            if any(sum(len(v) for v in plan.values())>200 for plan in plans.values()): raise core.SyncError('单个域名超过 200 条变更，请分批操作')
            results=[]
            for zone,plan in plans.items():
                plan={k:v for k,v in plan.items() if v}
                try:
                    if plan: cf.batch(zone,plan)
                    results.append({'zone':selected[zone],'ok':True,'count':sum(len(v) for v in plan.values())})
                    core.LOG.info('DNS 手动管理 %s %s：%d 条',selected[zone],{'proxy_on':'开启代理','proxy_off':'关闭代理','delete_groups':'删除记录组','delete_record':'删除记录','edit_ip':'修改 IP','edit_comment':'修改注释','record_proxy':'切换代理','add_record':'新增记录','create_group':'创建记录组','edit_group':'编辑记录组'}.get(action,'记录变更'),sum(len(v) for v in plan.values()))
                except (core.SyncError,core.requests.RequestException) as exc:
                    results.append({'zone':selected[zone],'ok':False,'error':core.safe_error(exc)})
                    core.LOG.warning('DNS 手动管理 %s：%s',selected[zone],core.safe_error(exc))
            return {'results':results}

    def dns_columns(self,obj):
        task=obj.get('task')
        if not isinstance(task,dict): raise core.SyncError('任务配置无效')
        if task.get('source_kind')=='local':
            path=tables.local_path(self.data,{'target':task.get('source')})
            raw=tables.local_read(path,{},float('inf'))
        elif task.get('source_kind')=='server':
            if not server_storage.parse_reference(task.get('source')):raise core.SyncError('请选择服务器文件')
            raw=server_storage.download_reference(task['source'],self.data)
        elif task.get('source_kind')=='webdav':
            alias=server_storage.resolve_webdav(self.data,obj.get('profile_id','default'))
            if alias:
                raw=server_storage.download_reference('server://'+alias[0]+'/'+server_storage.webdav_path(task['source']),self.data)
                return dns.inspect_columns(raw,task)
            settings=obj.get('webdav')
            if not isinstance(settings,dict): raise core.SyncError('WebDAV 配置无效')
            _,stored=self.scoped_request(obj,'webdav')
            settings={k:v for k,v in settings.items() if not k.endswith('_env')}
            for k in CREDENTIALS['webdav']:
                if k+'_env' in stored.get('webdav',{}): settings[k+'_env']=stored['webdav'][k+'_env']
            candidate=with_credentials({'webdav':settings,'github':{}},stored,{'webdav':obj.get('credentials',{})})
            settings=candidate['webdav'];settings.setdefault('timeout',30);settings.setdefault('verify_ssl',True);core.normalize_webdav_limit(settings)
            dav=core.WebDAV(settings)
            try: raw=dav.download(task['source'])
            finally: dav.session.close()
        else: raise core.SyncError('请选择表格来源')
        return dns.inspect_columns(raw,task)

    def dns_task(self,name,preview=False):
        with self.lock:
            cfg=core.load_config(self.path(),allow_no_tasks=True,data_dir=self.data)
            task=next((t for t in cfg.get('dns_tasks',[]) if t.get('name')==name and (preview or t.get('enabled'))),None)
            if not task: raise core.SyncError('请先保存 DNS 任务；执行时必须启用')
            if preview:
                task={**task,'enabled':True}
                dns.validate({**cfg,'dns_tasks':[task]})
            return cfg,task

    def dns_preview(self,obj):
        cfg,task=self.dns_task(obj.get('name'),preview=True)
        return dns.execute(task,cfg,self.data,preview=True)

    def trigger_dns(self,obj):
        if obj.get('confirm') is not True: raise core.SyncError('请确认 DNS 变更')
        if obj.get('all') is True:
            if obj.get('name') is not None: raise core.SyncError('不能同时指定全部任务和单个任务')
            with self.lock:
                cfg=core.load_config(self.path(),allow_no_tasks=True,data_dir=self.data)
                names={t['name'] for t in cfg.get('dns_tasks',[]) if t.get('enabled')}
                if not names: raise core.SyncError('没有启用的 DNS 任务')
                self.dns_pending.update(names); self.wake.set()
            return {'ok':True,'queued':len(names)}
        cfg,task=self.dns_task(obj.get('name'))
        with self.lock:
            self.dns_pending.add(task['name']); self.wake.set()
        return {'ok':True}

    def execute_dns(self,task,cfg,force=False,manual=False):
        name=task['name']
        with self.lock:
            previous=self.dns_status.get(name,{})
            self.dns_status[name]={**previous,'state':'running','error':None,'next_run':None}
        metrics={}
        detail=None
        audit={}
        try:
            with self.dns_write_lock:
                result=dns.execute(task,cfg,self.data,previous=previous,force=force,audit=audit)
            status={**previous,**result,'finished':now(),'error':None}
            # Do not expose record values or diagnostic details on the status endpoint.
            status.pop('ips',None);status.pop('selection_details',None);status.pop('final_ips',None);status.pop('fallback_ips',None);status.pop('next_run',None);status.pop('detail',None)
            metrics={k:result.get(k) for k in DNS_METRICS}
            if result['state']=='no_records':
                status.pop('signature',None)
                detail=(f'{result.get("detail",dns.NO_RECORDS_MESSAGE)}\n日期范围：{result["from"]} ~ {result["to"]}；'
                        f'读取 {result["read_rows"]} 行，日期无效 {result["bad_dates"]} 行，合格 IP {result["eligible"]} 个。'
                        f'\n已读取 Cloudflare 原有记录 {result["old_count"]} 条，本次未修改任何记录。')
                core.LOG.info('[DNS %s] %s',name,detail)
            else:
                if result.get('fallback_count',0):
                    detail=f'本次筛选 {result["selected_count"]} 个 IP，旧 DNS 补足 {result["fallback_count"]} 个；旧 IP 未必符合当前日期或国家条件。最终 {result["total"]} 条。'
                core.LOG.info('[DNS %s] %s %s',name,{'unchanged':'无变化','synced':'处理完成','baseline':'已建立基线','recovered':'重试恢复','empty':'空表跳过','no_records':'无记录','error':'失败'}.get(result['state'],'执行结束'),detail or '')
        except Exception as exc:
            status={**previous,'state':'error','finished':now(),'error':core.safe_error(exc)}
            # A failed verification must be retried against actual DNS.
            status.pop('signature',None);status.pop('next_run',None)
            detail=status['error']
            # Keep observed values in the failed run only; don't reuse last run's numbers.
            metrics={k:len(audit[v]) for k,v in [('selected_count','selected_ips'),('old_count','old_ips'),('removed','removed_ips'),('added','added_ips'),('total','final_ips')] if isinstance(audit.get(v),list)}
            core.LOG.error('[DNS %s] %s',name,status['error'])
        with self.lock:
            self.dns_status[name]=status
            try: core.atomic_write(self.dns_state_path,json.dumps(self.dns_status,ensure_ascii=False).encode())
            except OSError as exc: core.LOG.error('DNS 状态保存失败: %s',core.safe_error(exc))
        try:
            self.dns_history.record({'name':name,'target':task['record_name']+' · '+task['record_type'],'sync_type':'dns'},status['state'],metrics,manual,detail,ip_details=audit or None)
        except Exception as exc:
            core.LOG.error('[DNS %s] 历史记录保存失败: %s',name,core.safe_error(exc))

    def dns_schedule_status(self, tasks, schedule, delayed, forced=(), running_link=None):
        """Show the actual queued deadline or estimate from the linked poll."""
        tick=time.monotonic()
        wall=datetime.now().astimezone()
        with self.lock:
            for task in tasks:
                name=task['name']; linked=task.get('linked_task')
                entry=schedule.entries.get(linked)
                status=self.dns_status.setdefault(name,{'state':'waiting'})
                status['poll_interval']=entry['policy']['interval'] if entry else None
                due=None; kind=('unavailable' if linked else 'manual') if not entry else 'linked'
                if status.get('state')=='running': kind='running'
                elif name in forced or name in self.dns_pending: due=tick; kind='queued'
                elif name in delayed: due=delayed[name][0]; kind='delayed'
                elif entry and linked==running_link: kind='linked_running'
                elif entry:
                    due=entry['due']+task.get('delay_seconds',0)
                    kind='estimated'
                status['schedule_kind']=kind
                status['next_run']=(wall+timedelta(seconds=max(0,due-tick))).isoformat(timespec='seconds') if due is not None and due!=float('inf') else None

    def worker(self):
        schedule = core.TaskSchedule()
        delayed = {}
        dns_plans={}
        while not self.stop.is_set():
            dav = gh = None
            delay = 60
            with self.lock:
                self.wake.clear()
                forced = self.pending.copy(); self.pending.clear()
                dns_forced = self.dns_pending.copy(); self.dns_pending.clear()
            try:
                try:
                    self.history.prune()
                    self.dns_history.prune()
                    self.unified_history.prune()
                except Exception as exc:
                    core.LOG.error('历史记录清理失败: %s', core.safe_error(exc))
                with self.lock:
                    cfg = core.load_config(self.path(), allow_no_tasks=True,data_dir=self.data)
                dns_tasks = [t for t in cfg.get('dns_tasks',[]) if t.get('enabled')]
                with self.lock:
                    self.dns_status = {t['name']:self.dns_status.get(t['name'],{'state':'waiting'}) for t in dns_tasks}
                tick = time.monotonic()
                active_plans={}
                for dt in dns_tasks:
                    plan=core.task_plan.resolve(dt,cfg)
                    if plan:
                        name=dt['name'];previous=dns_plans.get(name)
                        active_plans[name]=previous if previous and previous[0]==plan else (plan,tick+core.task_plan.next_delay(plan))
                        if active_plans[name][1]<=tick:
                            dns_forced.add(name);active_plans[name]=(plan,tick+core.task_plan.next_delay(plan))
                dns_plans=active_plans
                active_dns={t['name']:t for t in dns_tasks}
                delayed={n:v for n,v in delayed.items() if n in active_dns and v[2]==dns.delay_signature(active_dns[n])}
                schedule.refresh(cfg, tick)
                schedule.force(forced, tick)
                self.dns_schedule_status(dns_tasks,schedule,delayed,dns_forced)
                by_name = {task['name']: task for task in cfg['tasks']}
                state = core.State(self.data / 'state.json')
                def next_time(name):
                    remaining = max(0, schedule.entries[name]['due'] - time.monotonic())
                    return (datetime.now().astimezone() + timedelta(seconds=remaining)).isoformat(timespec='seconds') if remaining!=float('inf') else None
                with self.lock:
                    statuses = {}
                    for name, task in by_name.items():
                        key = core.task_key(task, cfg)
                        old = self.status['tasks'].get(name, {})
                        status = old.copy() if old.get('task_key') == key else {'state':'waiting'}
                        stats = state.data.get(key, {}).get('ip_stats', {})
                        status.update(task_key=key, sync_type=task.get('sync_type','github'),
                                      monitor=schedule.entries[name]['policy'], next_run=next_time(name),
                                      **{k:stats.get(k) for k in METRICS})
                        statuses[name] = status
                    self.status['tasks'] = statuses
                    self.status['error'] = None
                ready = schedule.ready(time.monotonic())
                if ready:
                    with self.lock: self.status.update(running=True, last_cycle=now())
                    for name in ready:
                        if self.stop.is_set(): break
                        task = by_name[name]
                        attempt, policy, manual = schedule.begin(name)
                        changes = dict(state='running', error=None, next_run=None)
                        if attempt == 1:
                            changes['started'] = now()
                            schedule.entries[name]['errors'] = []
                        self.mark(name, **changes)
                        self.dns_schedule_status(dns_tasks,schedule,delayed,dns_forced,running_link=name)
                        progress = {'phase':'初始化连接'}
                        try:
                            if dav: dav.session.close(); dav=None
                            if gh: gh.session.close(); gh=None
                            scoped=profiles.scoped(cfg,task)
                            dav=core.WebDAV(scoped['webdav'],self.data)
                            if not tables.is_table(task): gh=core.GitHub(scoped['github'])
                            with self.file_write_lock:
                                result = core.run_task(task, cfg, dav, gh, state, self.data, force=manual, progress=progress)
                            stats = self.task_stats(task, cfg, gh, state, dav)
                            schedule.finish(name, time.monotonic())
                            self.mark(name, state=result, finished=now(), error=None, next_run=next_time(name), **stats)
                            errors = schedule.entries[name].get('errors',[])
                            detail = '\n'.join(errors) or None
                            # A recovered retry remains visible even if the source is now unchanged.
                            self.record_history(task, 'recovered' if result=='unchanged' and errors else result, stats if result == 'synced' else progress, manual, detail)
                            if result in ('synced','unchanged'):
                                for dt in dns_tasks:
                                    if self.stop.is_set(): break
                                    if dt.get('linked_task')==name and core.task_plan.resolve(dt,cfg) is None:
                                        n=dt['name']; force_dns=n in dns_forced or (result=='synced' and dt['upload_mode']=='full')
                                        wait=dt.get('delay_seconds',0)
                                        if wait and n not in dns_forced:
                                            # Coalesce polls; do not postpone forever when polling faster than delay.
                                            prior=delayed.get(n)
                                            delayed[n]=(prior[0] if prior else time.monotonic()+wait,force_dns or bool(prior and prior[1]),dns.delay_signature(dt))
                                            with self.lock: self.dns_status[n]={**self.dns_status.get(n,{}),'state':'waiting','next_run':(datetime.now().astimezone()+timedelta(seconds=max(0,delayed[n][0]-time.monotonic()))).isoformat(timespec='seconds')}
                                        else:
                                            delayed.pop(n,None);self.execute_dns(dt,cfg,force=force_dns,**({'manual':True} if n in dns_forced else {}))
                                        dns_forced.discard(n)
                        except Exception as exc:
                            msg = progress.get('phase','执行任务') + '：' + core.safe_error(exc)
                            errors = schedule.entries[name].setdefault('errors',[])
                            errors.append(f'第 {attempt}/{policy["retry_count"]} 次：{msg}')
                            core.LOG.error('[%s] 第 %d/%d 次: %s', name, attempt, policy['retry_count'], msg)
                            if schedule.retry(name, time.monotonic()):
                                self.mark(name, state='retrying', error=msg, next_run=next_time(name))
                            else:
                                # Preserve manual lock retries, without waking other tasks early.
                                schedule.finish(name, time.monotonic(), defer_force=isinstance(exc, tables.TargetLocked) and manual)
                                self.mark(name, state='error', finished=now(), error=msg, next_run=next_time(name))
                                self.record_history(task, 'error', progress, manual, '\n'.join(errors))
                for dt in dns_tasks:
                    if self.stop.is_set(): break
                    n=dt['name']
                    if n in dns_forced:
                        delayed.pop(n,None);self.execute_dns(dt,cfg,force=True,manual=True)
                    elif n in delayed and delayed[n][0]<=time.monotonic():
                        _,force_dns,_=delayed.pop(n);self.execute_dns(dt,cfg,force=force_dns)
                self.dns_schedule_status(dns_tasks,schedule,delayed)
                with self.lock:
                    for n,(plan,due) in dns_plans.items():
                        if n in self.dns_status:
                            self.dns_status[n].update(schedule_kind='planned',next_run=(datetime.now().astimezone()+timedelta(seconds=max(0,due-time.monotonic()))).isoformat(timespec='seconds') if due!=float('inf') else None)
                delay = min(min((max(0,v[1]-time.monotonic()) for v in dns_plans.values()),default=60),schedule.delay(time.monotonic()),max(0,min((v[0]-time.monotonic() for v in delayed.values()),default=60)))
            except Exception as exc:
                msg = core.safe_error(exc)
                with self.lock:
                    self.status['error'] = msg
                    self.pending.update(forced)
                    self.dns_pending.update(dns_forced)
                core.LOG.error('监控轮次失败: %s', msg)
            finally:
                if dav: dav.session.close()
                if gh: gh.session.close()
                with self.lock: self.status['running'] = False
            self.wake.wait(delay)

    def task_stats(self, task, cfg, gh, state, dav=None):
        key = core.task_key(task, cfg)
        stats = state.data.get(key, {}).get('ip_stats')
        if stats is None:
            # V1.7.1 state contains hashes only. Backfill total via a read-only
            # request; historical new count is unknowable until the next sync.
            try:
                if tables.is_table(task):
                    stats = {'new_ips': None, 'total_ips':len(tables.target_ips(dav,task,self.data))}
                else:
                    raw, _ = gh.read(task['target'], task['create_if_missing'])
                    stats = {'new_ips': None, 'total_ips': len(core.unique_ips(raw.decode('utf-8-sig')))}
                state.update(key, {'ip_stats': stats})
            except Exception as exc:
                core.LOG.warning('[%s] IP 统计暂不可用: %s', task['name'], core.safe_error(exc))
                stats = {'new_ips': None, 'total_ips': None}
        return {k:stats[k] for k in METRICS if k in stats}

    def logs(self):
        path = self.data / 'logs' / 'monitor.log'
        with self.lock:
            try:
                with path.open('rb') as f:
                    f.seek(max(0, os.fstat(f.fileno()).st_size - 96 * 1024)); raw = f.read(96 * 1024)
            except FileNotFoundError:
                return ''
        return '\n'.join(raw.decode('utf-8', errors='replace').splitlines()[-200:])

    def clear_logs(self, obj):
        if obj.get('confirm') is not True:
            raise core.SyncError('请确认清空运行日志')
        path = self.data / 'logs' / 'monitor.log'
        with self.lock:
            handlers = [h for h in core.LOG.handlers if isinstance(h, RotatingFileHandler)
                        and Path(h.baseFilename) == path.absolute()]
            for h in handlers: h.acquire()
            try:
                # Coordinate with the active rotating handler; never unlink its open file.
                for h in handlers: h.flush()
                if path.is_file():
                    with path.open('wb'): pass
                removed = 0
                if path.parent.exists():
                    for backup in path.parent.iterdir():
                        if re.fullmatch(r'monitor\.log\.[1-9][0-9]*', backup.name) and backup.is_file():
                            backup.unlink(); removed += 1
                return {'ok':True, 'removed_backups':removed}
            finally:
                for h in reversed(handlers): h.release()

    def quality_summary(self, obj=None):
        with self.quality_lock:
            with self.lock:
                cfg = core.load_config(self.path(), allow_no_tasks=True,data_dir=self.data)
            cache=quality_summary.read_cache(self.quality_path)
            entries=quality_summary.sources(cfg,cache)
            if obj is None: return quality_summary.state(entries,cache)
            action=obj.get('action','refresh')
            if action=='add_source':
                task=quality_summary.manual_task(obj,cfg)
                entry=quality_summary.source_entry(cfg,task,True)
                manual=cache.setdefault('manual_sources',[])
                if len(manual)>=100 and not any(e['id']==entry['id'] for e in entries): raise core.SyncError('最多100个手动来源')
                manual[:]=[t for t in manual if (t.get('sync_type'),t.get('target'),t.get('target_sheet'),t.get('webdav_profile'),t.get('github_profile'))!=(task.get('sync_type'),task.get('target'),task.get('target_sheet'),task.get('webdav_profile'),task.get('github_profile'))]
                manual.append(task);cache['last_source']=entry['id']
                quality_summary.save_cache(self.quality_path,cache)
                return quality_summary.state(quality_summary.sources(cfg,cache),cache)
            if action=='link_table':
                if obj.get('direct') is not None:
                    direct=obj['direct']
                    if not isinstance(direct,dict) or direct.get('kind') not in ('local_table','webdav_table'):
                        raise core.SyncError('请选择本地或 WebDAV XLSX 表格')
                    entry=quality_summary.source_entry(cfg,quality_summary.manual_task(direct,cfg),True)
                    layout=None
                else:
                    entry=next((e for e in entries if e['id']==obj.get('source')),None)
                    if entry is None or entry['kind']=='github': raise core.SyncError('请选择 XLSX 汇总来源')
                    layout=cache.get('table_layouts',{}).get(entry['id'])
                return quality_summary.link_table_rows(quality_summary.read_target(entry,cfg,self.data),entry['sheet'],layout)
            entry=next((e for e in entries if e['id']==obj.get('source')),None)
            if entry is None: raise core.SyncError('汇总来源不存在，请保存任务配置后重新选择')
            ident=entry['id']
            if action=='remove_source':
                if not entry['manual'] or obj.get('confirm') is not True: raise core.SyncError('仅可移除手动来源，且需要确认')
                cache['manual_sources'].remove(entry['task']);cache['snapshots'].pop(ident,None);cache.get('layouts',{}).pop(ident,None);cache.get('table_layouts',{}).pop(ident,None)
                quality_summary.save_cache(self.quality_path,cache)
                return quality_summary.state(quality_summary.sources(cfg,cache),cache)
            if action=='layout':
                if entry['kind']!='github': raise core.SyncError('仅 TXT 需要字段配置')
                layout=quality_summary.validate_layout(obj.get('layout'))
                if cache.setdefault('layouts',{}).get(ident)!=layout: cache['snapshots'].pop(ident,None)
                cache['layouts'][ident]=layout;quality_summary.save_cache(self.quality_path,cache)
                return quality_summary.state(entries,cache)
            if action=='table_sample':
                if entry['kind']=='github': raise core.SyncError('仅 XLSX 支持表格字段设置')
                return quality_summary.table_sample(quality_summary.read_target(entry,cfg,self.data),obj.get('sheet',entry['sheet']),obj.get('header_row',1),obj.get('start_row',2))
            if action=='table_layout':
                if entry['kind']=='github': raise core.SyncError('仅 XLSX 支持表格字段设置')
                layouts=cache.setdefault('table_layouts',{})
                if obj.get('layout') is None:
                    if ident in layouts: layouts.pop(ident);cache['snapshots'].pop(ident,None)
                else:
                    layout=quality_summary.check_table_layout(quality_summary.read_target(entry,cfg,self.data),obj['layout'])
                    if layouts.get(ident)!=layout: cache['snapshots'].pop(ident,None)
                    layouts[ident]=layout
                quality_summary.save_cache(self.quality_path,cache)
                return quality_summary.state(entries,cache)
            if action=='detail': return quality_summary.country_detail(entry,cache,obj)
            if action=='rule_preview':
                if entry['kind']!='github': raise core.SyncError('仅 TXT 支持提取模板')
                return quality_summary.rule_preview(obj.get('lines'),obj.get('rule'))
            if action=='sample':
                if entry['kind']!='github': raise core.SyncError('仅 TXT 支持文本样本')
                return quality_summary.text_sample(quality_summary.read_target(entry,cfg,self.data),obj.get('separator',' '))
            if action=='delete':
                with self.file_write_lock:
                    return quality_summary.delete_country(entry,cfg,self.data,self.quality_path,entries,obj)
            if action!='refresh': raise core.SyncError('未知汇总操作')
            return quality_summary.refresh(entry,cfg,self.data,obj.get('days'),self.quality_path,entries)

    def download_local(self,name):
        with self.lock:
            cfg=core.load_config(self.path(),allow_no_tasks=True,data_dir=self.data)
        task=next((t for t in cfg['tasks'] if t['name']==name and t.get('sync_type')=='local_table'),None)
        if task is None: raise core.SyncError('本地表格任务不存在或未启用')
        path=tables.local_path(self.data,task)
        raw=tables.local_read(path,dict(task,create_if_missing=False),core.webdav_download_limit(profiles.get(cfg,'webdav',task.get('webdav_profile','default'))))
        return raw,path.name

    def preview(self, name):
        with self.lock:
            cfg = core.load_config(self.path(), allow_no_tasks=True,data_dir=self.data)
        task = next((t for t in cfg['tasks'] if t['name'] == name), None)
        if task is None: raise core.SyncError('任务不存在或未启用')
        root = (self.data / ('table-output' if tables.is_table(task) else 'output')).resolve()
        if not tables.is_table(task) and task.get('github_profile') not in (None,'','default'):
            root=(self.data/'profile-output'/task['github_profile']).resolve()
        path = (root / (core.task_key(task,cfg)+'.tsv' if tables.is_table(task) else task['target'])).resolve()
        if not path.is_relative_to(root): raise core.SyncError('预览路径无效')
        if not path.is_file(): return {'text': '', 'exists': False}
        with path.open('rb') as f: raw = f.read(64 * 1024 + 1)
        return {'text': raw[:64*1024].decode('utf-8', errors='replace'), 'exists': True, 'truncated': len(raw)>64*1024}


def make_handler(console, username, password):
    expected = ('Basic ' + base64.b64encode((username + ':' + password).encode()).decode()).encode()
    account_path = Path(console.data)/'web-account.json'
    account = None
    try:
        raw_account = json.loads(account_path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        pass
    else:
        if (not isinstance(raw_account,dict) or raw_account.get('version') != 1
                or not isinstance(raw_account.get('username'),str)
                or not 1 <= len(raw_account['username']) <= 128 or ':' in raw_account['username']
                or not all(isinstance(raw_account.get(k),str) and re.fullmatch(r'[0-9a-f]{'+str(n)+r'}',raw_account[k])
                           for k,n in (('salt',32),('hash',64),('session_secret',64)))):
            raise ValueError('登录账号文件格式无效，请从可信备份恢复')
        account = raw_account
    def account_name():
        return account['username'] if account else username
    def account_matches(user,pwd):
        if not isinstance(user,str) or not isinstance(pwd,str) or len(user)>1024 or len(pwd)>8192:
            return False
        try:
            correct_user=hmac.compare_digest(user.encode(),account_name().encode())
            if account is None:
                correct_password=hmac.compare_digest(pwd.encode(),password.encode())
            else:
                digest=hashlib.pbkdf2_hmac('sha256',pwd.encode(),bytes.fromhex(account['salt']),600000)
                correct_password=hmac.compare_digest(digest,bytes.fromhex(account['hash']))
            return correct_user & correct_password
        except UnicodeError:
            return False
    def save_account(user,pwd):
        salt=secrets.token_bytes(16)
        record={'version':1,'username':user,'salt':salt.hex(),
                'hash':hashlib.pbkdf2_hmac('sha256',pwd.encode(),salt,600000).hex(),
                'session_secret':secrets.token_hex(32)}
        with tempfile.NamedTemporaryFile(dir=account_path.parent,mode='w',encoding='utf-8',delete=False) as f:
            temp=Path(f.name)
            try:
                json.dump(record,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
            except Exception:
                f.close();temp.unlink(missing_ok=True);raise
        try:
            os.chmod(temp,0o600);os.replace(temp,account_path)
        finally:
            temp.unlink(missing_ok=True)
        return record
    session_path = Path(console.data)/'web-sessions.json'
    window_layouts = ui_layout_store.WindowLayoutStore(Path(console.data)/'ui-window-layouts.json')
    help_settings = ui_layout_store.HelpSettingsStore(Path(console.data)/'ui-help-settings.json')
    display_preferences = ui_layout_store.DisplayPreferencesStore(Path(console.data)/'ui-display-preferences.json')
    def session_key(token):
        key=bytes.fromhex(account['session_secret']) if account else expected
        return hmac.new(key, token.encode(), hashlib.sha256).hexdigest() if token else ''
    try:
        with session_path.open('rb') as f: raw_sessions=json.loads(f.read(65536))
        sessions={k:v for k,v in raw_sessions.items() if re.fullmatch(r'[0-9a-f]{64}',k) and isinstance(v,(int,float)) and time.time()<v<=time.time()+86400} if isinstance(raw_sessions,dict) else {}
        sessions=dict(list(sessions.items())[-256:])
    except (OSError,ValueError): sessions={}
    def persist_sessions():
        # Called only while holding session_lock. Persist revocations as well.
        with tempfile.NamedTemporaryFile(dir=session_path.parent,mode='w',encoding='utf-8',delete=False) as f:
            temp=Path(f.name);json.dump(sessions,f)
        try:
            os.chmod(temp,0o600);os.replace(temp,session_path)
        finally:temp.unlink(missing_ok=True)
    session_lock = threading.Lock()
    failures = []
    bridge = editor_bridge.Bridge(console)
    if getattr(console,'auto_editor_assets',False): threading.Thread(target=bridge.assets.loop,args=(console.stop,),daemon=True).start()
    shares = share_links.Shares(console)
    # Single administrator identity, stable across logins/restarts but rotated
    # when account credentials change. Never persist the underlying secret.
    def terminal_principal():
        return session_key('ipsync-terminal-persistent-owner')
    terminals = terminal_service.Terminals(console,terminal_principal)
    netdisk_logins = netdisk_auth.Logins(console)
    compatible_media = media_compat.Previews(console)
    media_links = {}
    media_lock = threading.Lock()
    download_tickets = {}
    download_lock = threading.Lock()
    def prune_media_links():
        now = time.monotonic()
        for key, entry in list(media_links.items()):
            if entry[0] <= now: media_links.pop(key, None)
    class Handler(BaseHTTPRequestHandler):
        server_version = 'SyncConsole/1.14.135'
        def log_message(self, *args): pass
        def send(self, status, content, kind='application/json; charset=utf-8', attachment=None, cookie=None, csp=None, same_origin_frame=False):
            if isinstance(content,storage_manager.DownloadPayload):
                try:self.send_download(status,content,kind,attachment,cookie,csp)
                finally:content.close()
                return
            if not isinstance(content, bytes): content = json.dumps(content, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(content)))
            if attachment is not None: self.send_header('Content-Disposition', "attachment; filename*=UTF-8''"+quote(attachment,safe=''))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'SAMEORIGIN' if same_origin_frame else 'DENY')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', csp or "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if cookie is not None: self.send_header('Set-Cookie', cookie)
            self.end_headers();
            if self.command != 'HEAD': self.wfile.write(content)
        def send_download(self,status,content,kind,attachment=None,cookie=None,csp=None,byte_range=None,etag=None):
            length=content.size
            if byte_range is not None:
                start,end=byte_range;content.file.seek(start);length=end-start+1;status=206
            self.send_response(status)
            self.send_header('Content-Type',kind)
            self.send_header('Content-Length',str(length))
            if etag:
                self.send_header('ETag',etag);self.send_header('Accept-Ranges','bytes')
            if byte_range is not None:self.send_header('Content-Range',f'bytes {start}-{end}/{content.size}')
            if attachment is not None:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(attachment,safe=''))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',csp or "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if cookie is not None:self.send_header('Set-Cookie',cookie)
            self.end_headers()
            if self.command!='HEAD':
                try:
                    remaining=length
                    while remaining:
                        chunk=content.file.read(min(1024*1024,remaining))
                        if not chunk:raise OSError('下载源提前结束')
                        self.wfile.write(chunk);remaining-=len(chunk)
                except Exception:
                    self.close_connection=True
        def session_id(self):
            try:
                jar=SimpleCookie();jar.load(self.headers.get('Cookie',''))
                return session_key(jar['ipsync_session'].value) if 'ipsync_session' in jar else ''
            except Exception: return ''
        def authenticated(self):
            with session_lock:
                if sessions.get(self.session_id(),0)>time.time(): return True
                auth=self.headers.get('Authorization','')
                if account is None:
                    return hmac.compare_digest(auth.encode(),expected)
                if auth.startswith('Basic ') and len(auth)<=16000:
                    try:
                        user,pwd=base64.b64decode(auth[6:],validate=True).decode().split(':',1)
                    except (ValueError,UnicodeError):
                        return False
                    now=time.monotonic();failures[:]=[x for x in failures if x>now-60]
                    if len(failures)>=20:return False
                    valid=account_matches(user,pwd)
                    if not valid:failures.append(now)
                    return valid
                return False
        def authorized(self):
            if not self.authenticated():
                self.send(401, {'error':'登录已失效，请重新登录'}); return False
            return True
        def cookie(self,value,age):
            # For deployments behind HTTPS, set WEBUI_SECURE_COOKIE=true in .env.
            secure='; Secure' if os.getenv('WEBUI_SECURE_COOKIE','').lower() in ('1','true','yes') else ''
            return f'ipsync_session={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}'+secure
        def login(self,obj):
            user,pwd=obj.get('username'),obj.get('password')
            if not isinstance(user,str) or not isinstance(pwd,str) or len(user)>1024 or len(pwd)>8192:
                self.send(400,{'error':'账号或密码格式无效'});return
            with session_lock:
                t=time.monotonic();failures[:]=[x for x in failures if x>t-60]
                if len(failures)>=20:
                    self.send(429,{'error':'尝试次数过多，请稍后重试'});return
                valid=account_matches(user,pwd)
                if not valid:
                    failures.append(t);self.send(401,{'error':'用户名或密码错误'});return
                for k,v in list(sessions.items()):
                    if v<=time.time(): sessions.pop(k,None)
                sessions.pop(self.session_id(),None)
                if len(sessions)>=256: sessions.pop(next(iter(sessions)),None)
                token=secrets.token_urlsafe(32);sessions[session_key(token)]=time.time()+86400
                try:persist_sessions()
                except OSError:
                    sessions.pop(session_key(token),None);self.send(500,{'error':'无法保存登录会话，请检查数据目录权限'});return
            self.send(200,{'ok':True},cookie=self.cookie(token,86400))
        def manage_account(self,obj):
            nonlocal account
            action=obj.get('action')
            if action not in ('verify','change'):
                self.send(400,{'error':'账号操作无效'});return
            current=obj.get('current_password')
            if not isinstance(current,str) or not 1<=len(current)<=8192:
                self.send(400,{'error':'请输入当前登录密码'});return
            if action=='change':
                user,pwd,confirmation=obj.get('username'),obj.get('password'),obj.get('confirmation')
                if (not isinstance(user,str) or not 1<=len(user)<=128 or user!=user.strip()
                        or ':' in user or any(ord(c)<32 or ord(c)==127 for c in user)):
                    self.send(400,{'error':'账号格式无效（1至128字符，不含冒号和控制字符）'});return
                if pwd==confirmation=='':pwd=confirmation=current
                if (not isinstance(pwd,str) or not 12<=len(pwd)<=512 or pwd!=pwd.strip()
                        or any(ord(c)<32 or ord(c)==127 for c in pwd) or pwd!=confirmation):
                    self.send(400,{'error':'新密码须为12至512字符，两次输入一致且不能含控制字符或首尾空格'});return
                try:user.encode();pwd.encode()
                except UnicodeError:self.send(400,{'error':'账号或密码编码无效'});return
            with session_lock:
                # Only a currently valid browser session may manage credentials.
                sid=self.session_id()
                if not sid or sessions.get(sid,0)<=time.time():
                    self.send(403,{'error':'请使用网页登录后再管理账号'});return
                now=time.monotonic();failures[:]=[x for x in failures if x>now-60]
                if len(failures)>=20:
                    self.send(429,{'error':'尝试次数过多，请稍后重试'});return
                if not account_matches(account_name(),current):
                    failures.append(now);self.send(403,{'error':'当前密码不正确'});return
                if action=='verify':
                    self.send(200,{'verified':True,'username':account_name()});return
                try:
                    record=save_account(user,pwd)
                except OSError:
                    self.send(500,{'error':'账号保存失败，原账号保持不变，请检查数据目录权限'});return
                old_sessions=list(sessions)
                account=record;sessions.clear()
                # The rotated session secret invalidates old cookies even if the session-file cleanup fails.
                try:persist_sessions()
                except OSError:pass
            for sid in old_sessions:
                netdisk_logins.revoke(sid)
                try:terminals.revoke(sid)
                except Exception:pass
            with media_lock:
                media_links.clear()
            with download_lock:download_tickets.clear()
            self.send(200,{'ok':True,'username':user,'relogin':True},cookie=self.cookie('',0))
        def serve_media(self,query,head=False,frozen_cfg=None):
            started=False
            try:
                obj,p,name,kind=media_preview.request_args(query)
                ident=obj.pop('buffer_id',None);obj.pop('container',None)
                opened=(media_preview.buffered_media(console,obj,p,self.headers.get('Range'),self.session_id() or 'basic-auth',ident)
                        if ident and not head and frozen_cfg is None else media_preview.open_media(console,obj,p,self.headers.get('Range'),frozen_cfg=frozen_cfg,head=head))
                with opened as (status,length,content_range,chunks,seekable):
                    self.send_response(status)
                    self.send_header('Content-Type',kind)
                    if length is not None: self.send_header('Content-Length',str(length))
                    else: self.send_header('Connection','close'); self.close_connection=True
                    if content_range is not None: self.send_header('Content-Range',content_range)
                    if seekable: self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Disposition',('attachment' if obj.get('download')=='1' else 'inline')+"; filename*=UTF-8''"+quote(name,safe=''))
                    self.send_header('Cache-Control','no-store')
                    self.send_header('X-Accel-Buffering','no')
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('X-Frame-Options','DENY')
                    self.send_header('Referrer-Policy','no-referrer')
                    self.send_header('Cross-Origin-Resource-Policy','same-origin')
                    self.send_header('Content-Security-Policy',"default-src 'none'; media-src 'self'; sandbox; frame-ancestors 'none'")
                    self.end_headers();started=True
                    if head: return
                    remaining=length
                    for chunk in chunks:
                        if not chunk: continue
                        if remaining is not None:
                            if remaining<=0: break
                            chunk=chunk[:remaining];remaining-=len(chunk)
                        self.wfile.write(chunk)
                    if remaining not in (None,0): self.close_connection=True
            except (BrokenPipeError,ConnectionResetError): self.close_connection=True
            except Exception as exc:
                if started: self.close_connection=True
                else: self.send(400,{'error':core.safe_error(exc)})
        def compatible_video(self,path,head=False):
            if not self.authorized():return
            if self.headers.get('Sec-Fetch-Site')=='cross-site':self.send(403,{'error':'请求来源校验失败'});return
            ident=path.rsplit('/',1)[-1];started=False
            try:
                if not re.fullmatch(r'[A-Za-z0-9_-]{43}',ident):raise core.SyncError('播放地址无效')
                query=urlsplit(self.path).query;start=0
                if query:
                    match=re.fullmatch(r'start=(\d{1,6}(?:\.\d{1,3})?)',query)
                    if not match or not 0<=float(match[1])<=604800:raise core.SyncError('播放位置无效')
                    start=float(match[1])
                owner=self.session_id() or 'basic-auth'
                mime=compatible_media.content_type(ident,owner)
                with compatible_media.open(ident,owner,self.headers.get('Range'),head=head,start=start) as (status,length,content_range,chunks,seekable):
                    self.send_response(status)
                    self.send_header('Content-Type',mime)
                    encoder=compatible_media.encoder(ident,owner)
                    if encoder:self.send_header('X-IPSync-Video-Encoder',encoder)
                    if length is not None:self.send_header('Content-Length',str(length))
                    else:self.send_header('Connection','close');self.close_connection=True
                    if seekable:self.send_header('Accept-Ranges','bytes')
                    if content_range:self.send_header('Content-Range',content_range)
                    self.send_header('Cache-Control','no-store')
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('Cross-Origin-Resource-Policy','same-origin')
                    self.send_header('X-Frame-Options','DENY')
                    self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'")
                    self.send_header('X-Accel-Buffering','no')
                    self.end_headers();started=True
                    if not head:
                        for chunk in chunks:self.wfile.write(chunk)
            except (BrokenPipeError,ConnectionResetError):self.close_connection=True
            except Exception as exc:
                if started:self.close_connection=True
                else:self.send(400,{'error':core.safe_error(exc)})
        def media_capability(self,path,head=False):
            token=path.rsplit('/',1)[-1]
            if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token) or urlsplit(self.path).query:
                self.send(404,{'error':'播放地址无效或已过期'});return
            with media_lock:
                prune_media_links();entry=media_links.get(token)
            if entry is None:
                self.send(404,{'error':'播放地址无效或已过期'});return
            self.serve_media(entry[1],head=head,frozen_cfg=entry[2])
        def do_HEAD(self):
            if os.name=='nt' and os.environ.get('IPSYNC_WINDOWS')=='1' and self.headers.get('Host')!='127.0.0.1:'+str(self.server.server_port):
                self.send(403,{'error':'非法本地访问地址'});return
            path=urlsplit(self.path).path
            if path.startswith('/api/storage/compatible/'):
                self.compatible_video(path,head=True);return
            if path.startswith('/api/storage/play/'):
                self.media_capability(path,head=True);return
            if path=='/api/storage/media':
                if not self.authorized():return
                if self.headers.get('Sec-Fetch-Site')=='cross-site': self.send(403,{'error':'请求来源校验失败'});return
                self.serve_media(urlsplit(self.path).query,head=True);return
            self.send(404,{'error':'Not found'})
        def media_link(self,obj):
            action=obj.get('action')
            if action=='revoke':
                token=obj.get('token')
                if not isinstance(token,str): raise core.SyncError('播放地址无效')
                with media_lock: media_links.pop(token,None)
                return {'ok':True}
            if action!='create' or set(obj)-{'action','service','profile_id','owner','repo','branch','path','item_id','minutes'}:
                raise core.SyncError('媒体请求参数无效')
            seconds=share_links.duration(obj)
            args={k:v for k,v in obj.items() if k not in ('action','minutes')}
            if any(not isinstance(v,str) for v in args.values()): raise core.SyncError('媒体请求参数无效')
            query=urlencode(args);scope,p,_,_=media_preview.request_args(query)
            frozen=storage_manager.saved(console,scope,scope['service'])
            if scope['service']=='server' and not frozen.get('public_links'):raise core.SyncError('请先在服务器管理中启用外链播放')
            token=secrets.token_urlsafe(32)
            with media_lock:
                prune_media_links()
                if len(media_links)>=128: raise core.SyncError('限时播放地址数量已达上限，请撤销旧地址或等待过期')
                media_links[token]=(time.monotonic()+seconds,query,frozen,self.session_id())
            return {'token':token,'path':'/api/storage/play/'+token,'expires_in':seconds}
        def share_cookie(self,token):
            try:
                jar=SimpleCookie();jar.load(self.headers.get('Cookie',''))
                return jar['ipsync_share'].value if 'ipsync_share' in jar else ''
            except Exception:return ''
        def share_response(self,result,cookie=None):
            status,raw,kind,attachment=result
            self.send(status,raw,kind,attachment=attachment,cookie=cookie,csp="default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        def share_unlock(self,path):
            token=path[len('/share/'):];query=urlsplit(self.path).query
            try:
                if self.headers.get('Sec-Fetch-Site')=='cross-site' or self.headers.get_content_type()!='application/x-www-form-urlencoded':
                    self.send(403,{'error':'请求来源校验失败'});return
                size=int(self.headers.get('Content-Length','0'))
                if not 1<=size<=4096:raise ValueError('invalid body')
                data=parse_qs(self.rfile.read(size).decode('utf-8'),keep_blank_values=True,max_num_fields=1)
                if set(data)!={'password'} or len(data['password'])!=1:raise ValueError('invalid form')
                value,status=shares.unlock(token,data['password'][0])
                if not value:
                    self.share_response(shares.locked(token,query,403 if status==401 else status));return
                secure='; Secure' if os.getenv('WEBUI_SECURE_COOKIE','').lower() in ('1','true','yes') else ''
                age=max(0,int(value.split('.',1)[0])-int(time.time()))
                cookie=f'ipsync_share={value}; Path=/share/{token}; HttpOnly; SameSite=Lax; Max-Age={age}'+secure
                self.share_response(shares.serve(token,query,value),cookie)
            except Exception:
                self.send(400,{'error':'分享内容不可用或请求无效'})
        def do_GET(self):
            if os.name=='nt' and os.environ.get('IPSYNC_WINDOWS')=='1' and self.headers.get('Host')!='127.0.0.1:'+str(self.server.server_port):
                self.send(403,{'error':'非法本地访问地址'});return
            path = urlsplit(self.path).path
            if path.startswith('/share/'):
                try:
                    token=path[len('/share/'):]
                    self.share_response(shares.serve(token,urlsplit(self.path).query,self.share_cookie(token)))
                except Exception:
                    self.send(400,{'error':'分享内容不可用或超过下载限制'})
                return
            if path.startswith('/api/storage/compatible/'):
                self.compatible_video(path);return
            if path.startswith('/api/storage/play/'):
                self.media_capability(path);return
            if path in ('/favicon.svg','/brand.svg'):
                self.send(200,(ROOT/'static'/path[1:]).read_bytes(),'image/svg+xml');return
            if path in ('/login','/login.css','/login.js') or (path=='/' and not self.authenticated()):
                filename,kind={'/login.css':('login.css','text/css'),'/login.js':('login.js','application/javascript')}.get(path,('login.html','text/html'))
                self.send(200,(ROOT/'static'/filename).read_bytes(),kind+'; charset=utf-8');return
            # Scoped desktop WPS endpoints use only the one-file capability returned by an authenticated start request.
            if path in ('/api/editor-wps/meta','/api/editor-wps/file'):
                try:
                    if urlsplit(self.path).query or self.headers.get('Sec-Fetch-Site')=='cross-site':raise core.SyncError('本地编辑请求来源无效')
                    with bridge.lock:
                        s=bridge.get(self.headers.get('X-IPSync-WPS-Session'),'wps')
                        if path.endswith('/meta'):self.send(200,bridge.wps_metadata(s))
                        else:self.send(200,bridge.read(s),'application/octet-stream',attachment=bridge.metadata(s)['name'])
                except Exception as exc:self.send(400,{'error':core.safe_error(exc)})
                return
            # Scoped editor endpoints do not accept browser login as a substitute for a capability.
            if path.startswith('/api/editor-office/file/'):
                try:
                    with bridge.lock:
                        token=path.rsplit('/',1)[-1]
                        s=bridge.get(token,'office')
                        self.send(200,bridge.office_read(s),'application/octet-stream',attachment=bridge.metadata(s)['name'])
                except Exception as exc: self.send(400,{'error':core.safe_error(exc)})
                return
            if not self.authorized(): return
            if path.startswith('/api/netdisk/login-qr/'):
                sid=self.session_id()
                with session_lock:valid=bool(sid) and sessions.get(sid,0)>time.time()
                if not valid or self.headers.get('Sec-Fetch-Site')=='cross-site':
                    self.send(403,{'error':'登录已失效或请求来源无效'});return
                try:
                    kind,image=netdisk_logins.image(sid,path.rsplit('/',1)[-1])
                    self.send(200,image,kind)
                except Exception:self.send(404,{'error':'二维码已过期，请重新获取'})
                return
            if path.startswith('/api/storage/download/'):
                # Browser-native download: same-session capability, reusable only
                # for local files with a pinned file identity.
                if self.headers.get('Sec-Fetch-Site')=='cross-site':
                    self.send(403,{'error':'请求来源校验失败'});return
                token=path.rsplit('/',1)[-1];sid=self.session_id()
                with session_lock:
                    session_valid=bool(sid) and sessions.get(sid,0)>time.time()
                if not session_valid:
                    self.send(403,{'error':'登录已失效'});return
                with download_lock:
                    entry=download_tickets.get(token)
                    if not entry or not sid or entry[0]!=sid or entry[1]<=time.monotonic():
                        entry=None
                    elif len(entry)==4:download_tickets.pop(token,None)
                if not entry:
                    self.send(403,{'error':'下载授权已失效，请重新发起下载'});return
                try:
                    import file_workspace as ws
                    if ws.seal(console,ws.scope(entry[2]))!=entry[3]:raise core.SyncError('存储配置已变化，请重新发起下载')
                    with storage_manager.direct_file_download(console,entry[2],entry[3]) as direct:
                        if direct is not None:
                            content,name=direct
                            if len(entry)==5:
                                import download_range
                                if not content.identity:raise core.SyncError('当前存储不支持安全下载续传')
                                etag='"'+content.identity+'"'
                                with download_lock:
                                    current=download_tickets.get(token)
                                    if current is None or current[:4]!=entry[:4]:raise core.SyncError('下载授权已失效')
                                    if current[4] is not None and current[4]!=content.identity:raise core.SyncError('源文件已变化，请重新下载')
                                    download_tickets[token]=(*current[:4],content.identity)
                                requested=self.headers.get('Range')
                                if requested and self.headers.get('If-Range') not in (None,etag):requested=None
                                try:byte_range=download_range.select_range(content.size,requested)
                                except ValueError:
                                    self.send_response(416);self.send_header('Content-Range',f'bytes */{content.size}');self.send_header('Content-Length','0');self.end_headers();return
                                self.send_download(200,content,'application/octet-stream',attachment=name,byte_range=byte_range,etag=etag);return
                            self.send_download(200,content,'application/octet-stream',attachment=name);return
                    result=storage_manager.handle(console,entry[2],stream_download=True)
                except Exception as exc:
                    self.send(400,{'error':core.safe_error(exc)});return
                self.send(200,result[0],'application/octet-stream',attachment=result[1]);return
            if path=='/api/terminal/ws':
                sid=self.session_id()
                def valid():
                    with session_lock:return bool(sid) and sessions.get(sid,0)>time.time()
                terminal_wire.serve(self,terminals,sid,valid);return
            if path=='/api/storage/media':
                if self.headers.get('Sec-Fetch-Site')=='cross-site': self.send(403,{'error':'请求来源校验失败'});return
                self.serve_media(urlsplit(self.path).query);return
            try:
                if path in ('/editor/office','/editor/monaco','/editor/code','/editor/text','/editor/preview'):
                    office=path.endswith('/office'); url=bridge.public()['office_url'] if office else ''
                    if office and not url: raise core.SyncError('请先配置文档服务器')
                    if office: url=editor_bridge.origin(url)
                    # Embedded text/PDF workspaces are same-origin only. Office remains a separate top-level page.
                    embedded=not office and urlsplit(self.path).query=='embedded=1'
                    csp=("default-src 'none'; script-src 'self' "+(url if office else "'unsafe-eval'")+"; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' blob: "+url+"; frame-src "+(url if office else "'none'")+"; worker-src 'self' blob:; frame-ancestors "+("'self'" if embedded else "'none'")+"; base-uri 'none'; form-action 'none'")
                    self.send(200,(ROOT/'static'/'external-editor.html').read_bytes(),'text/html; charset=utf-8',csp=csp,same_origin_frame=embedded);return
                if path.startswith('/monaco/vs/'):
                    root=bridge.monaco_root().resolve(); rel=path[len('/monaco/vs/'):]
                    if not re.fullmatch(r'[A-Za-z0-9_./-]+',rel) or any(x in ('','.','..') for x in rel.split('/')): raise core.SyncError('资源路径无效')
                    file=(root/rel).resolve()
                    if not file.is_relative_to(root) or file.suffix not in ('.js','.css','.ttf','.woff','.woff2','.svg','.json','.map') or not file.is_file() or file.stat().st_size>32*1024*1024: self.send(404,{'error':'Monaco 资源不存在'});return
                    self.send(200,file.read_bytes(),mimetypes.guess_type(str(file))[0] or 'application/octet-stream',csp="default-src 'self'; script-src 'self' 'unsafe-eval'; connect-src 'self'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'");return
                if path.startswith('/editor-assets/'):
                    parts=path.split('/',3)
                    if len(parts)!=4 or parts[2] not in editor_bridge.editor_assets.PACKAGES: raise core.SyncError('资源路径无效')
                    key,rel=parts[2:];root=(console.data/'editors'/key).resolve()
                    if not re.fullmatch(r'[A-Za-z0-9_. /-]+',rel) or any(x in ('','.','..') for x in rel.split('/')): raise core.SyncError('资源路径无效')
                    file=(root/rel).resolve()
                    if not file.is_relative_to(root) or not file.is_file() or file.suffix not in ('.js','.mjs','.bcmap','.pfb','.ttf','.otf','.css') or file.stat().st_size>32*1024*1024: self.send(404,{'error':'资源未安装'});return
                    kind='application/javascript' if file.suffix in ('.mjs','.js') else mimetypes.guess_type(str(file))[0] or 'application/octet-stream'
                    self.send(200,file.read_bytes(),kind);return
                static = {'/':('index.html','text/html'), '/ui.js':('ui.js','application/javascript'), '/layout-preferences.js':('layout-preferences.js','application/javascript'), '/layout-preview.js':('layout-preview.js','application/javascript'), '/terminal.js':('terminal.js','application/javascript'), '/system-update.js':('system-update.js','application/javascript'), '/instances.js':('instances.js','application/javascript'), '/unified-sync.js':('unified-sync.js','application/javascript'), '/server-settings.js':('server-settings.js','application/javascript'), '/netdisk.js':('netdisk.js','application/javascript'), '/netdisk-qrcode.js':('netdisk-qrcode.js','application/javascript'), '/netdisk-rsa.js':('netdisk-rsa.js','application/javascript'), '/netdisk-baidu.png':('netdisk-baidu.png','image/png'), '/netdisk-tianyi.png':('netdisk-tianyi.png','image/png'), '/netdisk-quark.png':('netdisk-quark.png','image/png'), '/netdisk-uc.png':('netdisk-uc.png','image/png'), '/netdisk-115.png':('netdisk-115.png','image/png'), '/netdisk-aliyun.png':('netdisk-aliyun.png','image/png'), '/ui.css':('ui.css','text/css'), '/compact-startup.css':('compact-startup.css','text/css'),'/mobile-shell.css':('mobile-shell.css','text/css'), '/mobile-tasks.css':('mobile-tasks.css','text/css'), '/mobile-files.css':('mobile-files.css','text/css'), '/mobile-management.css':('mobile-management.css','text/css'), '/mobile-pagination.css':('mobile-pagination.css','text/css'),  '/help-content.js':('help-content.js','application/javascript'), '/help-ui.js':('help-ui.js','application/javascript'), '/help-ui.css':('help-ui.css','text/css'), '/editor-vendor.js':('editor-vendor.js','application/javascript'), '/editor-vendor.css':('editor-vendor.css','text/css'), '/external-editor.js':('external-editor.js','application/javascript'), '/external-editor.css':('external-editor.css','text/css'), '/preview-editor.js':('preview-editor.js','application/javascript')}
                if path in static:
                    filename, kind = static[path]
                    # xterm's DOM renderer creates runtime style elements for glyph metrics and cursor colors.
                    page_csp = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: https:; media-src 'self' blob: https:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'" if path == '/' else None
                    content = (ROOT/'static'/filename).read_bytes()
                    if path == '/': content = update_manager.render_console_version(content)
                    self.send(200, content, kind+'; charset=utf-8', csp=page_csp)
                elif path == '/api/ui-layout': self.send(200, window_layouts.read())
                elif path == '/api/ui-help': self.send(200, help_settings.read())
                elif path == '/api/ui-preferences': self.send(200, display_preferences.read())
                elif path == '/api/layout-preview-data':
                    view=parse_qs(urlsplit(self.path).query).get('view',[''])[0]
                    if view=='unified':
                        with console.unified.lock:
                            fields=('name','mode','a','b','enabled','state')
                            jobs=[{k:j.get(k) for k in fields} for j in console.unified.jobs.values()]
                        self.send(200,{'jobs':jobs})
                    elif view=='hosts':
                        with console.lock:
                            items=server_storage.profiles(console.data)
                            hosts=[{k:c.get(k,'') for k in ('label','host','port','protocol')} for c in items.values()]
                        self.send(200,{'hosts':hosts})
                    else:raise core.SyncError('预览页面无效')
                elif path == '/api/status': self.send(200, console.snapshot())
                elif path == '/api/system-update': self.send(200, update_manager.state(console.data))
                elif path == '/api/quality-summary': self.send(200, console.quality_summary())
                elif path == '/api/instances': self.send(200, instance_registry(console))
                elif path == '/api/account':
                    with session_lock:self.send(200,{'username':account_name(),'managed':account is not None})
                elif path == '/api/config': self.send(200, console.config())
                elif path == '/api/logs': self.send(200, {'text':console.logs()})
                else: self.send(404, {'error':'Not found'})
            except Exception as exc: self.send(400, {'error':core.safe_error(exc)})
        def do_POST(self):
            if os.name=='nt' and os.environ.get('IPSYNC_WINDOWS')=='1' and self.headers.get('Host')!='127.0.0.1:'+str(self.server.server_port):
                self.send(403,{'error':'非法本地访问地址'});return
            path=urlsplit(self.path).path
            if path.startswith('/share/'):
                self.share_unlock(path);return
            if path in ('/api/editor-wps/file','/api/editor-wps/close'):
                try:
                    if urlsplit(self.path).query or self.headers.get('Sec-Fetch-Site')=='cross-site':raise core.SyncError('本地编辑请求来源无效')
                    token=self.headers.get('X-IPSync-WPS-Session')
                    with bridge.lock:
                        s=bridge.get(token,'wps')
                        if path.endswith('/close'):
                            bridge.sessions.pop(token,None);self.send(200,{'ok':True})
                        else:
                            size=int(self.headers.get('Content-Length','-1'))
                            if self.headers.get_content_type()!='application/octet-stream' or not 0<=size<=editor_bridge.WPS_CAP:raise core.SyncError('本地回传文件格式或大小无效')
                            core.check_file_memory(size,multiplier=3)
                            raw=self.rfile.read(size)
                            if len(raw)!=size:raise core.SyncError('本地回传文件不完整')
                            self.send(200,bridge.wps_save(s,raw))
                except Exception as exc:self.send(400,{'error':core.safe_error(exc)})
                return
            if path.startswith('/api/editor-office/callback/'):
                try:
                    with bridge.lock:
                        token=path.rsplit('/',1)[-1]
                        bridge.get(token,'office')
                        size=int(self.headers.get('Content-Length','-1'))
                        if not 0<=size<=MAX_BODY: raise core.SyncError('回传文件大小无效')
                        raw=self.rfile.read(size)
                        if len(raw)!=size: raise core.SyncError('回传内容不完整')
                        obj=json.loads(raw)
                        if not isinstance(obj,dict): raise core.SyncError('回调格式无效')
                        self.send(200,bridge.callback(token,obj,self.headers.get('Authorization','')))
                except Exception: self.send(200,{'error':1})
                return
            if path!='/api/login' and not self.authorized(): return
            # Non-simple custom header prevents cross-origin form/fetch CSRF; no CORS is enabled.
            if self.headers.get('X-Sync-Console') != '1' or self.headers.get_content_type() != 'application/json':
                self.send(403, {'error':'请求来源校验失败'}); return
            try:
                size = int(self.headers.get('Content-Length','0'))
                if size <= 0 or (path not in ('/api/storage/files','/api/editors','/api/files/manage') and size > (16*1024*1024 if path=='/api/config/migrate' else 2*1024*1024 if path=='/api/ui-preferences' else 16*1024 if path in ('/api/login','/api/account') else MAX_BODY)): raise core.SyncError('请求大小无效')
                if path in ('/api/storage/files','/api/editors','/api/files/manage'):
                    core.check_file_memory(size,multiplier=3)
                obj = json.loads(self.rfile.read(size))
                if not isinstance(obj, dict): raise core.SyncError('请求格式无效')
                path = urlsplit(self.path).path
                if path == '/api/login': self.login(obj)
                elif path == '/api/logout':
                    sid=self.session_id()
                    with session_lock:
                        sessions.pop(sid,None);persist_sessions()
                    terminals.revoke(sid)
                    netdisk_logins.revoke(sid)
                    with download_lock:
                        for key,value in list(download_tickets.items()):
                            if value[0]==sid:download_tickets.pop(key,None)
                    with media_lock:
                        for key,entry in list(media_links.items()):
                            if entry[3]==sid: media_links.pop(key,None)
                    self.send(200,{'ok':True},cookie=self.cookie('',0))
                elif path == '/api/terminal':
                    sid=self.session_id()
                    def valid():
                        with session_lock:return bool(sid) and sessions.get(sid,0)>time.time()
                    if obj.get('action')=='assets':
                        if not valid():raise core.SyncError('请使用网页登录')
                        bridge.assets.ensure();self.send(200,bridge.assets.status())
                    else:self.send(200,terminals.handle(sid,obj,valid))
                elif path == '/api/ui-layout': self.send(200, window_layouts.update(obj))
                elif path == '/api/ui-help': self.send(200, help_settings.update(obj))
                elif path == '/api/ui-preferences': self.send(200, display_preferences.update(obj))
                elif path == '/api/instances': self.send(200, instance_registry(console,obj))
                elif path == '/api/config': self.send(200, console.save(obj))
                elif path == '/api/system-update':
                    try:self.send(202, update_manager.request(console.data,obj))
                    except ValueError as exc:raise core.SyncError(str(exc)) from exc
                elif path == '/api/quality-summary': self.send(200, console.quality_summary(obj))
                elif path == '/api/account': self.manage_account(obj)
                elif path == '/api/credentials': self.send(200, console.credentials(obj))
                elif path == '/api/github/token': self.send(200, console.save_token(obj))
                elif path == '/api/dns/discover': self.send(200, console.dns_discover(obj))
                elif path == '/api/dns/records': self.send(200, console.dns_discover(obj,records=True))
                elif path == '/api/dns/details': self.send(200, console.dns_record_details(obj))
                elif path == '/api/dns/change': self.send(200, console.dns_record_change(obj))
                elif path == '/api/dns/ip-groups': self.send(200, dns_ip_groups.handle(console,obj))
                elif path == '/api/dns/columns': self.send(200, console.dns_columns(obj))
                elif path == '/api/dns/preview': self.send(200, console.dns_preview(obj))
                elif path == '/api/dns/run': self.send(202, console.trigger_dns(obj))
                elif path == '/api/config/import': self.send(200, console.import_config(obj))
                elif path == '/api/config/migrate': self.send(200,migrate_settings(console,bridge,obj,display_preferences,window_layouts,help_settings))
                elif path == '/api/test-connection': self.send(200, console.test_connection(obj))
                elif path == '/api/github/discover': self.send(200, console.github_discover(obj))
                elif path == '/api/logs/clear': self.send(200, console.clear_logs(obj))
                elif path == '/api/run': console.trigger(obj.get('name')); self.send(202, {'ok':True})
                elif path == '/api/preview': self.send(200, console.preview(obj.get('name')))
                elif path == '/api/local-table/download':
                    raw,filename=console.download_local(obj.get('name'))
                    self.send(200,raw,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',attachment=filename)
                elif path == '/api/history': self.send(200, console.history_page(obj))
                elif path == '/api/history/clear': self.send(200, console.clear_history(obj))
                elif path == '/api/files/browse': self.send(200, console.browse_files(obj))
                elif path == '/api/files/manage': self.send(200, console.manage_file(obj))
                elif path == '/api/editors': self.send(200,bridge.handle(obj))
                elif path == '/api/server-connections': self.send(200,server_storage.manage(console,obj))
                elif path == '/api/netdisk':
                    if obj.get('action')=='download':raise core.SyncError('请通过文件下载授权入口操作')
                    if obj.get('action') in ('reveal_credentials','save_web_cookie'):
                        # Sensitive retrieval is confined to the live browser session
                        # and the existing authenticated, same-origin POST channel.
                        sid=self.session_id()
                        with session_lock:valid=bool(sid) and sessions.get(sid,0)>time.time()
                        if not valid or self.headers.get('Sec-Fetch-Site')=='cross-site':
                            self.send(403,{'error':'请使用 IP Sync 网页登录后查看凭据'});return
                        self.send(200,netdisk.manage(console,obj));return
                    if str(obj.get('action','')).startswith('auth_') or obj.get('action')=='save' and obj.get('auth_id'):
                        sid=self.session_id()
                        with session_lock:valid=bool(sid) and sessions.get(sid,0)>time.time()
                        if not valid:raise core.SyncError('请使用 IP Sync 网页登录')
                        self.send(200,netdisk_logins.handle(sid,obj))
                    elif obj.get('action') in ('renewal_status','renewal_save'):self.send(200,console.netdisk_renewal.handle(obj))
                    elif obj.get('action')=='connections':self.send(200,{**netdisk.manage(console,obj),'renewal':console.netdisk_renewal.status()})
                    else:self.send(200,netdisk.manage(console,obj))
                elif path == '/api/storage/share': self.send(200,shares.manage(obj))
                elif path == '/api/terminal/command-library': self.send(200,command_library.lookup(obj,console.data))
                elif path == '/api/storage/media-link': self.send(200,self.media_link(obj))
                elif path == '/api/storage/compatible': self.send(200,compatible_media.manage(obj,self.session_id() or 'basic-auth'))
                elif path == '/api/storage/media-buffer': self.send(200,media_preview.update_buffer(self.session_id() or 'basic-auth',obj))
                elif path == '/api/unified-sync': self.send(200,console.unified.handle(obj))
                elif path == '/api/storage/files':
                    if obj.get('action')=='download_ticket':
                        import file_workspace as ws
                        sid=self.session_id()
                        with session_lock:
                            if not sid or sessions.get(sid,0)<=time.time():raise core.SyncError('请使用网页登录')
                        kind=obj.get('kind')
                        if kind not in ('download','workspace_batch_download'):raise core.SyncError('无效下载类型')
                        ep=ws.scope(obj)
                        request={**ep,'action':kind,'path':ws.path(obj.get('path',''),root=kind=='workspace_batch_download'),'directory':obj.get('directory') is True}
                        if ep['service']=='netdisk' and obj.get('item_id') is not None:
                            item_id=obj.get('item_id')
                            if not isinstance(item_id,str) or not item_id:raise core.SyncError('请选择网盘文件')
                            request['item_id']=item_id
                        if kind=='workspace_batch_download':
                            items=obj.get('items')
                            if not isinstance(items,list) or not 1<=len(items)<=500:raise core.SyncError('下载数量无效')
                            request['items']=[{'path':ws.path(x['path']),'directory':x.get('directory') is True} for x in items]
                        config=ws.seal(console,ep)
                        token=secrets.token_urlsafe(32)
                        with download_lock:
                            now=time.monotonic()
                            for key,value in list(download_tickets.items()):
                                if value[1]<=now:download_tickets.pop(key,None)
                            if len(download_tickets)>=128:
                                old=next((key for key,value in download_tickets.items() if len(value)==5 and value[0]==sid),None)
                                if old is None:raise core.SyncError('下载请求过多')
                                download_tickets.pop(old,None)
                            resumable=ep['service']=='local' and kind=='download' and not request['directory']
                            download_tickets[token]=(sid,now+86400,request,config,None) if resumable else (sid,now+60,request,config)
                        self.send(200,{'url':'/api/storage/download/'+token});return
                    if obj.get('action')=='media_direct':
                        self.send(200,storage_manager.direct_media_url(console,obj));return
                    if obj.get('action')=='image_preview':
                        content,kind=storage_manager.image_preview(console,obj)
                        self.send(200,content,kind);return
                    result=storage_manager.handle(console,obj,stream_download=True)
                    if obj.get('action') in ('download','preview_download','workspace_batch_download'): self.send(200,result[0],'application/octet-stream',attachment=result[1])
                    else: self.send(200,result)
                elif path == '/api/task/test-file': self.send(200, console.test_file(obj))
                elif path == '/api/task/format-sample': self.send(200, console.format_sample(obj))
                else: self.send(404, {'error':'Not found'})
            except Exception as exc: self.send(400, {'error':core.safe_error(exc)})
    return Handler


def main():
    data = Path(os.environ.get('DATA_DIR', '/data')); data.mkdir(parents=True, exist_ok=True)
    password = os.environ.get('WEBUI_PASSWORD', '')
    username = os.environ.get('WEBUI_USERNAME', 'admin')
    if len(password) < 12 or not username or ':' in username:
        print('请在 .env 中设置 WEBUI_PASSWORD（至少12字符）及有效 WEBUI_USERNAME'); return 1
    with (data/'.lock').open('a') as lock:
        try: lock_exclusive(lock)
        except BlockingIOError: print('已有监控进程使用此 data 目录'); return 1
        console = Console(os.environ.get('CONFIG_PATH','/app/config.yaml'), data)
        console.auto_editor_assets=True
        try: log_cfg = console.config()['config']
        except Exception: log_cfg = {}
        core.setup_logging(log_cfg if isinstance(log_cfg,dict) else {}, data)
        windows = os.name == 'nt' and os.environ.get('IPSYNC_WINDOWS') == '1'
        server = ThreadingHTTPServer(('127.0.0.1', int(os.environ.get('IPSYNC_WINDOWS_PORT','0'))) if windows else ('0.0.0.0',8080), make_handler(console, username, password))
        server.daemon_threads = True
        def stop(*_):
            console.stop.set(); console.wake.set()
            threading.Thread(target=server.shutdown, daemon=True).start()
        for sig in (signal.SIGINT,signal.SIGTERM): signal.signal(sig,stop)
        worker = threading.Thread(target=console.worker, daemon=True); worker.start()
        unified_worker=threading.Thread(target=console.unified.loop,daemon=True); unified_worker.start()
        threading.Thread(target=console.netdisk_renewal.loop,daemon=True,name='netdisk-renewal').start()
        import file_workspace
        file_workspace.instance(console)
        if windows:
            import sys
            def watch_parent():
                sys.stdin.buffer.read(1)
                stop()
            threading.Thread(target=watch_parent, daemon=True).start()
            core.atomic_write(Path(os.environ['IPSYNC_WINDOWS_READY']), json.dumps({'port':server.server_port,'pid':os.getpid()}).encode())
        core.LOG.info('Web 管理后台已启动，容器端口 8080')
        try: server.serve_forever(poll_interval=0.5)
        finally:
            console.stop.set(); console.wake.set(); server.server_close(); worker.join(); unified_worker.join()
            server_storage.clear_manual_pool(console,close=True)
        return 0

if __name__ == '__main__':
    raise SystemExit(main())
