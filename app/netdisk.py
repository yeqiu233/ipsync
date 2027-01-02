"""Personal cloud-drive management, separate from WebDAV and sync jobs.

Baidu can explicitly opt into OpenList's public authorization service and
use Baidu's published file endpoints; website Cookie connections remain
compatible. Tianyi and Quark use their own authenticated website endpoints.
No CAPTCHA bypass or third-party service for website credentials.
"""
import html
import hashlib
import threading
import concurrent.futures
from collections import OrderedDict
from contextlib import contextmanager, nullcontext
import json
import os
import re
import secrets
import shutil
import time
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

import requests
import urllib3
import netdisk_download as ndl
import main as core
import file_browser as browse
import storage_locks

PROVIDERS={'baidu':'百度网盘','tianyi':'天翼云盘','quark':'夸克网盘','uc':'UC 网盘','115':'115 网盘','aliyun':'阿里云盘'}
ROOTS={'baidu':'/','tianyi':'-11','quark':'0','uc':'0','115':'0','aliyun':'root'}
MAX_ENTRIES=20000
MAX_JSON=8*1024*1024
MIN_FREE=128*1024*1024
DOWNLOAD_CHUNK=128*1024
TRANSFER_MIB=1024*1024
TRANSFER_WORKERS=(1,2,4,8,16)
TRANSFER_MIN=16*TRANSFER_MIB
# Browsing-only state; never used to resolve a write/download target.
_BROWSE_LOCK=threading.RLock()
_BROWSE_IDS=OrderedDict()
_BROWSE_CURSORS=OrderedDict()
_BROWSE_ADAPTER=requests.adapters.HTTPAdapter(pool_connections=8,pool_maxsize=16)
_BROWSE_ID_TTL=30
_BROWSE_CURSOR_TTL=120

OPENLIST_ENDPOINTS={
    'global':'https://api.oplist.org/baiduyun/renewapi',
    'china':'https://api-cn.oplist.org/baiduyun/renewapi',
}
ALI_OPENLIST_ENDPOINTS={
    'global':'https://api.oplist.org/alicloud/renewapi',
    'china':'https://api-cn.oplist.org/alicloud/renewapi',
}
ALI_API='https://openapi.alipan.com'
PAN115_API='https://proapi.115.com/open/'
PAN115_REFRESH='https://passportapi.115.com/open/refreshToken'
BAIDU_EXPIRED={111,-6,20016,20017}
DOWNLOAD_SUFFIXES={'baidu':('baidu.com','baidupcs.com'),'tianyi':('189.cn','ctyun.cn','ctyuncdn.cn','ctyunxs.cn'),'quark':('quark.cn','myquark.cn','alicdn.com','aliyuncs.com'),
                   'uc':('uc.cn','alicdn.com','aliyuncs.com'),'115':('115.com','115cdn.net','115cdn.com'),
                   'aliyun':('aliyundrive.net','aliyundrive.cloud','aliyundrive.com','alipan.com','aliyuncs.com')}
# OpenList issue #2159 shows the first exact S3 endpoint in issued download
# links; other Cloud189 clients document the second. Do not trust unrelated
# telecomjs.com or wuxi.cn subdomains.
DOWNLOAD_EXACT={'tianyi':('cloudcube.telecomjs.com','cloudcube.wuxi.cn')}
ACCOUNT_URL_FIELDS={'accesstoken','refreshtoken','authorization','cookie','credential','bduss','bdussbfess','stoken','stokenbfess','bdstoken',
                    'ssotoken','session','sessionid','sessionkey','authtoken','logintoken','usertoken','password','passwd'}



def transfer_workers(client):
    value=getattr(client,'_transfer_workers',1)
    return value if type(value) is int and value in TRANSFER_WORKERS else 1

def transfer_buffer_budget():
    # Four queue workers may run simultaneously. Keep in-flight range/part
    # buffers small relative to actual available memory, including containers.
    available=core.file_memory_available()
    return min(128*TRANSFER_MIB,max(TRANSFER_MIB,(available if available is not None else 128*TRANSFER_MIB)//8))

def transfer_backoff(stop,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if stop():fail('任务已暂停或取消')
        time.sleep(min(.1,max(0,end-time.monotonic())))

class RangeRejected(core.SyncError):
    def __init__(self,status,message='网盘分段响应未通过校验'):
        self.status=status
        super().__init__(message+' HTTP '+str(status))

class AuthExpired(core.SyncError):
    """The provider explicitly rejected the saved login session."""

def fail(message):raise core.SyncError(message)

def records(console):
    p=Path(console.data)/'netdisk-connections.json'
    if not p.exists():return {}
    try:
        value=json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(value,dict):raise ValueError()
        return value
    except (OSError,ValueError):fail('网盘配置文件无法读取')

def persist(console,value):
    p=Path(console.data)/'netdisk-connections.json'
    core.atomic_write(p,json.dumps(value,ensure_ascii=False).encode())
    os.chmod(p,0o600)

def saved(console,ident):
    if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident):fail('网盘连接标识无效')
    with console.lock:
        cfg=records(console).get(ident)
        if not isinstance(cfg,dict) or cfg.get('provider') not in PROVIDERS:fail('网盘连接不存在')
        return cfg

def openlist_baidu(cfg):
    return cfg.get('provider')=='baidu' and cfg.get('auth_mode')=='openlist'

def authorization(cfg):
    provider=cfg.get('provider')
    if provider=='aliyun' and cfg.get('auth_mode') in ('openlist','openapi'):return cfg['auth_mode']
    if provider=='115' and cfg.get('auth_mode')=='openapi':return 'openapi'
    return 'openlist' if openlist_baidu(cfg) else 'cookie'

def token_auth(cfg):
    return authorization(cfg) in ('openlist','openapi')

def legacy_baidu(cfg):
    # Never send a pre-1.14.38 private application token to OpenList.
    return cfg.get('provider')=='baidu' and cfg.get('auth_mode') not in ('cookie','openlist')

def cached_quota(cfg):
    q=cfg.get('quota_snapshot')
    if not isinstance(q,dict):return None
    total,used,free=(q.get(k) for k in ('total_bytes','used_bytes','free_bytes'))
    if any(type(v) is not int or not 0<=v<=9007199254740991 for v in (total,used,free)):return None
    if total==0 or free!=max(0,total-used):return None
    checked=q.get('checked_at')
    if not isinstance(checked,str) or len(checked)>40:return None
    try:
        if datetime.fromisoformat(checked).tzinfo is None:return None
    except ValueError:return None
    return {'total_bytes':total,'used_bytes':used,'free_bytes':free,'checked_at':checked}

def same_capacity_account(prev,cfg):
    if not prev or legacy_baidu(prev) or prev.get('provider')!=cfg.get('provider') or authorization(prev)!=authorization(cfg):return False
    if token_auth(cfg):
        return all(prev.get(k)==cfg.get(k) for k in ('openlist_region','refresh_token','client_id','drive_type'))
    return prev.get('credential')==cfg.get('credential')

def has_credentials(cfg):
    return not legacy_baidu(cfg) and bool(cfg.get('refresh_token') if token_auth(cfg) else cfg.get('credential')) and not (cfg.get('provider')=='aliyun' and authorization(cfg)=='openapi' and not (cfg.get('client_id') and cfg.get('client_secret')))

def public(ident,cfg):
    legacy=legacy_baidu(cfg);online=token_auth(cfg)
    needs_reauth=not has_credentials(cfg)
    return {'id':ident,'provider':cfg['provider'],'label':cfg['label'],'root':cfg['root'],
            'authorization':authorization(cfg),'has_credential':not needs_reauth,
            'has_cookie':not legacy and bool(cfg.get('web_cookie') if online else cfg.get('credential')),'needs_reauth':needs_reauth,'has_user_agent':bool(cfg.get('user_agent')),
            'has_refresh':online and bool(cfg.get('refresh_token')),
            'has_login':cfg.get('provider')=='tianyi' and not online and bool(cfg.get('login_username') and cfg.get('login_password')),
            'openlist_region':cfg.get('openlist_region','global') if online else 'global',
            'drive_type':cfg.get('drive_type','resource'),'client_id':cfg.get('client_id',''),'has_client_secret':bool(cfg.get('client_secret')),
            'quota':cached_quota(cfg) if not needs_reauth else None}

def connections(console):
    with console.lock:return [public(k,v) for k,v in records(console).items()]

def secret(value,label,maximum=16384):
    if not isinstance(value,str) or len(value)>maximum or any(ord(c)<32 or ord(c)==127 for c in value):fail(label+' 格式无效')
    return value.strip()

def opaque_token(value,label):
    value=secret(value,label,4096)
    if not re.fullmatch(r'[A-Za-z0-9._~+/-]{8,4096}={0,2}',value):fail(label+' 格式无效，请复制完整令牌')
    return value

def login_fields(value):
    """Opt-in account/password storage, only after a confirmed password login
    or explicit sensitive configuration restore. Preserve password whitespace."""
    if not isinstance(value,dict) or set(value)!={'login_username','login_password'}:
        fail('网盘账号密码格式无效')
    username=secret(value['login_username'],'网盘账号',256)
    password=value['login_password']
    if not username or not isinstance(password,str) or not password or len(password)>512 or any(ord(c)<32 or ord(c)==127 for c in password):
        fail('网盘账号密码格式无效')
    return {'login_username':username,'login_password':password}

def validate(obj,prev,*,allow_missing=False,login_credentials=None):
    if not isinstance(obj,dict):fail('网盘配置无效')
    provider=obj.get('provider',prev.get('provider'))
    if not isinstance(provider,str) or provider not in PROVIDERS:fail('请选择网盘类型')
    if prev and prev['provider']!=provider:fail('请新建连接以切换网盘类型')
    label=obj.get('label',prev.get('label') or PROVIDERS[provider])
    if not isinstance(label,str) or not label.strip() or len(label)>80 or any(ord(c)<32 for c in label):fail('连接名称无效')
    root=obj.get('root',prev.get('root',ROOTS[provider]))
    if not isinstance(root,str):fail('根目录无效')
    if provider=='baidu':
        root='/'+browse.directory(root)
    elif not re.fullmatch(r'-?[0-9]{1,25}' if provider=='tianyi' else r'[0-9]{1,25}' if provider=='115' else r'[A-Za-z0-9_-]{1,128}',root):
        fail('网盘根目录 ID 无效')
    # Existing API callers continue using website Cookie unless explicitly
    # switching modes. Website credentials must never be sent to OpenList.
    default_mode='openapi' if provider=='115' else 'openlist' if provider=='aliyun' else 'cookie'
    mode=obj.get('auth_mode',authorization(prev) if prev else default_mode)
    modes={'baidu':('cookie','openlist'),'tianyi':('cookie',),'quark':('cookie',),'uc':('cookie',),'115':('openapi',),'aliyun':('openlist','openapi')}
    if mode not in modes[provider]:fail('网盘授权方式无效')
    if login_credentials and (provider!='tianyi' or mode!='cookie'):fail('仅天翼账号密码登录支持保存账号密码')
    if mode in ('openlist','openapi'):
        same=bool(prev) and authorization(prev)==mode
        config={}
        if mode=='openlist':
            region=obj.get('openlist_region',prev.get('openlist_region','global'))
            if not isinstance(region,str) or region not in OPENLIST_ENDPOINTS:fail('请选择 OpenList 授权区')
            config['openlist_region']=region
            same=same and prev.get('openlist_region')==region
        if provider=='aliyun':
            drive=obj.get('drive_type',prev.get('drive_type','resource'))
            if drive not in ('default','resource','backup'):fail('请选择阿里云盘空间')
            config['drive_type']=drive
            if mode=='openapi':
                client_id=secret(obj.get('client_id',prev.get('client_id','')),'应用 ID',256)
                same=same and prev.get('client_id')==client_id
                client_secret=secret(obj.get('client_secret',''),'应用密钥',4096) or (prev.get('client_secret','') if same else '')
                if (not client_id or not client_secret) and not allow_missing:fail('请填写阿里云盘开放平台应用 ID 与密钥')
                config.update(client_id=client_id,client_secret=client_secret)
        entered=secret(obj.get('refresh_token',''),'Refresh Token',4096)
        refresh=entered or (prev.get('refresh_token','') if same else '')
        if refresh or not allow_missing:refresh=opaque_token(refresh,'Refresh Token')
        keep=same and not entered
        result={'provider':provider,'label':label.strip(),'root':root,'auth_mode':mode,**config,
                'credential':prev.get('credential','') if keep else '', 'refresh_token':refresh,
                'expires_at':prev.get('expires_at',0) if keep else 0}
        if provider=='baidu' and keep and prev.get('web_cookie'):result['web_cookie']=prev['web_cookie']
        if provider=='aliyun' and keep and prev.get('drive_type','resource')==config['drive_type'] and prev.get('drive_id'):result['drive_id']=prev['drive_id']
        return result
    entered=secret(obj.get('credential',''),'网页 Cookie',32768)
    credential=entered or ('' if legacy_baidu(prev) or openlist_baidu(prev) else prev.get('credential',''))
    if not credential and not allow_missing:fail('请先登录网盘，或手动填写网页 Cookie')
    if credential and not re.search(r'[^;=\s]+=[^;]*',credential):fail('请输入网页 Cookie 的完整值')
    if credential and provider=='baidu' and not re.search(r'(?:^|;\s*)(?:BDUSS(?:_BFESS)?|STOKEN(?:_BFESS)?)=[^;]+',credential):
        fail('百度网盘需要网页登录 Cookie，而不是开放平台 Access Token')
    user_agent=secret(obj.get('user_agent',''),'浏览器标识',512) or prev.get('user_agent','')
    # A replacement deliberately drops the obsolete OAuth app ID, refresh
    # token and secret from this connection. Other connections are untouched.
    result={'provider':provider,'label':label.strip(),'root':root,'credential':credential,
            'auth_mode':'cookie','user_agent':user_agent}
    if provider=='tianyi':
        if login_credentials is not None:
            if login_credentials:result.update(login_fields(login_credentials))
        elif credential==prev.get('credential') and prev.get('login_username') and prev.get('login_password'):
            result.update(login_fields({k:prev[k] for k in ('login_username','login_password')}))
    return result

# Backups contain only connection configuration, never quota snapshots,
# temporary QR sessions, browser caches or deprecated private-app credentials.
_MIGRATION_PUBLIC={'provider','label','root','auth_mode','openlist_region','user_agent','workspace_revision','drive_type','client_id'}
_MIGRATION_SECRET={'credential','refresh_token','expires_at','web_cookie','login_username','login_password','client_secret'}

def migration_export(console,sensitive):
    from netdisk_storage import revision
    out={}
    for ident,cfg in records(console).items():
        row={k:cfg[k] for k in _MIGRATION_PUBLIC if k in cfg}
        row['auth_mode']=authorization(cfg)
        row['workspace_revision']=revision(cfg)
        if sensitive and not legacy_baidu(cfg):
            fields={'credential','refresh_token','expires_at','web_cookie','client_secret'} if token_auth(cfg) else {'credential','login_username','login_password'} if cfg.get('provider')=='tianyi' else {'credential'}
            row.update({k:cfg[k] for k in fields if k in cfg})
        out[ident]=row
    from netdisk_renewal import read_policy
    return {'entries':out,'renewal':read_policy(console)}

def migration_prepare(console,bundle,sensitive):
    from netdisk_storage import revision
    if not isinstance(bundle,dict) or set(bundle)-{'entries','renewal'} or not isinstance(bundle.get('entries'),dict) or len(bundle['entries'])>50:
        fail('网盘迁移格式无效')
    if 'renewal' in bundle:
        from netdisk_renewal import validate_policy
        validate_policy(bundle['renewal'])
    merged=records(console);missing=0
    for ident,row in bundle['entries'].items():
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident) or not isinstance(row,dict) or set(row)-(_MIGRATION_PUBLIC|_MIGRATION_SECRET) or not {'provider','label','root','auth_mode','workspace_revision'}<=set(row):
            fail('网盘连接配置无效')
        bound=row['workspace_revision']
        if not isinstance(bound,str) or not re.fullmatch(r'[a-f0-9]{32}|[a-f0-9]{64}',bound):fail('网盘连接绑定无效')
        if row['auth_mode'] not in ('cookie','openlist','openapi'):fail('网盘授权方式无效')
        prev=merged.get(ident,{})
        if prev and (revision(prev)!=bound or prev.get('provider')!=row['provider'] or prev.get('root')!=row['root'] or authorization(prev)!=row['auth_mode'] or authorization(prev)=='openlist' and prev.get('openlist_region','global')!=row.get('openlist_region','global') or row['provider']=='aliyun' and (prev.get('drive_type','resource')!=row.get('drive_type','resource') or prev.get('client_id','')!=row.get('client_id',''))):
            fail('网盘连接 ID 冲突或授权绑定不同，请核对后迁移')
        draft={k:v for k,v in row.items() if k in _MIGRATION_PUBLIC}
        online=row['auth_mode'] in ('openlist','openapi')
        if sensitive:
            for k in ('refresh_token','client_secret') if online else ('credential',):
                if k in row:draft[k]=row[k]
        login=None
        if sensitive and ('login_username' in row or 'login_password' in row):
            if row['provider']!='tianyi' or online:fail('网盘账号密码与授权类型不匹配')
            login=login_fields({k:row[k] for k in ('login_username','login_password') if k in row})
        cfg=validate(draft,prev,allow_missing=True,login_credentials=login)
        if online and sensitive:
            if 'credential' in row:
                access=secret(row['credential'],'Access Token',4096)
                cfg['credential']=opaque_token(access,'Access Token') if access else ''
                expires=row.get('expires_at',0)
                if type(expires) not in (int,float) or not 0<=expires<=253402300799:fail('网盘令牌期限无效')
                cfg['expires_at']=expires if access else 0
            if 'web_cookie' in row and row['provider']=='baidu':
                value=secret(row['web_cookie'],'网页 Cookie',32768)
                if value:
                    if not re.search(r'(?:^|;\s*)(?:BDUSS(?:_BFESS)?|STOKEN(?:_BFESS)?)=[^;]+',value):
                        fail('百度网盘网页登录 Cookie 格式无效')
                    cfg['web_cookie']=value
                else:cfg.pop('web_cookie',None)
        if online and not cfg.get('refresh_token'):
            cfg['credential']='';cfg['expires_at']=0;cfg.pop('web_cookie',None)
        cfg['workspace_revision']=bound
        if not public(ident,cfg)['has_credential']:missing+=1
        merged[ident]=cfg
    if len(merged)>50:fail('最多50个网盘连接')
    return merged,missing

def code_text(value):
    v=str(value)
    return v if re.fullmatch(r'[A-Za-z0-9_-]{1,40}',v) else 'unknown'

def obj_list(value):
    if not isinstance(value,list) or any(not isinstance(x,dict) for x in value):fail('网盘返回的文件列表格式异常')
    return value

def number(value,default=None):
    try:
        if isinstance(value,bool):return default
        return int(value)
    except (ValueError,TypeError,OverflowError):return default

def timestamp(value,millis=False):
    n=number(value)
    if n and n>0:
        try:return datetime.fromtimestamp(n/(1000 if millis else 1),timezone.utc).isoformat()
        except (OverflowError,OSError,ValueError):pass
    return value if isinstance(value,str) and len(value)<40 else None

def relative(value,root=False):
    p=browse.directory(value)
    if not root and not p:fail('禁止操作网盘根目录')
    if any(ord(c)<32 or ord(c)==127 for c in p):fail('网盘路径无效')
    return p

def filename(value):
    if not isinstance(value,str) or not value or '/' in value or '\\' in value or value in ('.','..') or len(value)>255 or any(ord(c)<32 or ord(c)==127 for c in value):
        fail('文件名无效')
    return value

def join(parent,name):return (parent+'/' if parent else '')+name

def entry(parent,name,ident,directory,size,modified):
    name=filename(name)
    ident=str(ident) if isinstance(ident,(str,int)) and not isinstance(ident,bool) else ''
    if not ident or len(ident)>128 or not re.fullmatch(r'[A-Za-z0-9_-]+',ident):fail('网盘返回无效文件 ID')
    if not directory and (type(size) is not int or size<0):fail('网盘返回无效文件大小')
    return {'path':join(parent,name),'name':name,'id':ident,'directory':directory,'size':None if directory else size,'modified':modified}

def check_url(url,domains,exact=()):
    # Also used for fixed API and upload targets: never accept an unknown
    # host or HTTP scheme here. Dynamic download redirects have a separate,
    # narrowly scoped pinned transport below.
    return ndl.destination(url,domains,exact)[0]


def account_query_name(value):
    for _ in range(6):
        decoded=unquote(value)
        if decoded==value:break
        value=decoded
    return re.sub(r'[^a-z0-9]','',value.lower())


def url_secrets(cfg,url,*,block_generic=False):
    # Only inspect, never rewrite file-specific signed query parameters.
    decoded=url
    variants=[url]
    for _ in range(6):
        changed=unquote(decoded)
        if changed==decoded:break
        variants.append(changed);decoded=changed
    query=urlsplit(url).query
    pairs=parse_qsl(query,keep_blank_values=True)
    for key,_ in pairs:
        name=account_query_name(key)
        if name in ACCOUNT_URL_FIELDS or block_generic and name=='token':return True
    for name in ('credential','refresh_token','web_cookie','client_secret'):
        value=cfg.get(name,'')
        if not isinstance(value,str) or not value:continue
        secrets_=[value]
        # Compare complete saved account tokens plus cookie values (never
        # short common cookie flag values). Account values may be nested-
        # percent-encoded in a provider's redirect query or path.
        if name in ('credential','web_cookie'):
            cookie_values=[part.partition('=')[2].strip() for part in value.split(';') if '=' in part]
            secrets_ += [v for v in cookie_values if len(v)>=4]
            # Short flags must not accidentally block every URL containing
            # a digit, but the exact value in a query field can be a secret.
            if any(v and len(v)<4 and any(v==qv for _,qv in pairs) for v in cookie_values):return True
        for secret_ in secrets_:
            if secret_ and any(secret_ in candidate for candidate in variants):return True
    return False

class Client:
    def __init__(self,cfg,*,browsing=False):
        if legacy_baidu(cfg):fail('旧版百度应用令牌需要重新授权，请选择 OpenList 公共授权或网页登录 Cookie')
        if not has_credentials(cfg):fail('网盘连接尚未授权，请在高级设置中重新授权')
        self.cfg=dict(cfg);self.provider=cfg['provider'];self.session=requests.Session();self._downloads=None;self._cancel_list=lambda:False;self.cache={};self._bdstoken=None;self.online=openlist_baidu(cfg);self._page_markers={}
        self.user_agent=cfg.get('user_agent') or ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch' if self.provider=='uc' else 'Mozilla/5.0')
        self.session.headers.update({'User-Agent':self.user_agent,'Accept':'application/json'})
        self._browsing=browsing
        if browsing:
            # Pool TLS/TCP connections only: each request owns its cookies,
            # headers and Session, including when different accounts browse.
            self.session.adapters['https://'].close()
            self.session.mount('https://',_BROWSE_ADAPTER)
    def __enter__(self):return self
    def __exit__(self,*_):
        try:
            if self._browsing:self.session.adapters.pop('https://',None)
            self.session.close()
        finally:
            if self._downloads is not None:self._downloads.close()
            uploads=getattr(self,'_upload_sessions',None)
            if uploads is not None:uploads.close()

    def refresh_openlist(self):
        try:return self._refresh_openlist()
        except Exception as exc:
            self.recovery_failure(exc)
            raise

    def _refresh_openlist(self):
        if not self.online:fail('当前连接未启用 OpenList 公共授权')
        endpoint=OPENLIST_ENDPOINTS.get(self.cfg.get('openlist_region'))
        if not endpoint:fail('OpenList 授权区无效')
        refresh=opaque_token(self.cfg.get('refresh_token',''),'Refresh Token')
        # Fixed documented endpoint, used only after explicit opt-in.
        result=self.request('GET',endpoint,params={'refresh_ui':refresh,'server_use':'true','driver_txt':'baiduyun_go'},auth=False)
        try:
            access=opaque_token(result.get('access_token',''),'Access Token')
            rotated=opaque_token(result.get('refresh_token',''),'Refresh Token')
        except core.SyncError:fail('OpenList 未返回有效令牌，请确认选择公共授权并重新获取 Refresh Token')
        ttl=number(result.get('expires_in'),0)
        self.cfg.update(credential=access,refresh_token=rotated,expires_at=time.time()+ttl if 0<ttl<366*86400 else 0)
        self._bdstoken=None
        return self.cfg

    def refresh_access(self):
        try:return self._refresh_access()
        except Exception as exc:
            self.recovery_failure(exc)
            raise

    def _refresh_access(self):
        if self.online:return self.refresh_openlist()
        provider=self.provider
        refresh=opaque_token(self.cfg.get('refresh_token',''),'Refresh Token')
        if provider=='aliyun':
            if authorization(self.cfg)=='openlist':
                endpoint=ALI_OPENLIST_ENDPOINTS.get(self.cfg.get('openlist_region'))
                if not endpoint:fail('OpenList 授权区无效')
                result=self.request('GET',endpoint,params={'refresh_ui':refresh,'server_use':'true','driver_txt':'alicloud_qr'},auth=False)
            else:
                result=self.request('POST',ALI_API+'/oauth/access_token',json_data={'client_id':self.cfg['client_id'],'client_secret':self.cfg['client_secret'],'grant_type':'refresh_token','refresh_token':refresh},auth=False)
        elif provider=='115':
            response=self.request('POST',PAN115_REFRESH,data={'refresh_token':refresh},auth=False)
            if number(response.get('code'))!=0 or not isinstance(response.get('data'),dict):fail('115 网盘令牌更新失败，请重新授权')
            result=response['data']
        else:fail('当前网盘未启用令牌授权')
        access=opaque_token(result.get('access_token',''),'Access Token')
        rotated=opaque_token(result.get('refresh_token',''),'Refresh Token')
        ttl=number(result.get('expires_in'),0)
        self.cfg.update(credential=access,refresh_token=rotated,expires_at=time.time()+ttl if 0<ttl<366*86400 else 0)
        return self.cfg

    def ensure_access(self):
        expires=self.cfg.get('expires_at',0)
        if not self.cfg.get('credential') or isinstance(expires,(int,float)) and 0<expires<=time.time()+60:
            self.refresh_access()

    def bind_recovery(self,console,ident,original):
        manager=getattr(console,'netdisk_renewal',None)
        self._recovery_failure=(lambda exc:manager.report_failure(ident,original,exc)) if manager else None

    def recovery_failure(self,exc):
        callback=getattr(self,'_recovery_failure',None)
        if callback:
            try:callback(exc)
            except Exception:core.LOG.warning('网盘恢复计划登记失败')

    def request(self,method,url,params=None,data=None,json_data=None,auth=True,retried=False,timeout=(10,45),read_only=False):
        try:return self._request(method,url,params,data,json_data,auth,retried,timeout,read_only)
        except AuthExpired as exc:
            if auth:self.recovery_failure(exc)
            raise

    def _request(self,method,url,params=None,data=None,json_data=None,auth=True,retried=False,timeout=(10,45),read_only=False):
        if self._cancel_list() or getattr(self,'_unified_control',lambda:False)():fail('读取已取消')
        headers={}
        params=dict(params or {})
        if auth and self.provider=='baidu':
            if self.online:
                check_url(url,('pan.baidu.com',))
                if urlsplit(url).hostname!='pan.baidu.com' or (urlsplit(url).path!='/api/quota' and not urlsplit(url).path.startswith('/rest/2.0/')):
                    fail('百度公共授权仅允许开放文件接口')
                expires=self.cfg.get('expires_at',0)
                if not self.cfg.get('credential') or isinstance(expires,(float,int)) and 0<expires<=time.time()+60:
                    self.refresh_openlist()
                params['access_token']=self.cfg['credential']
            else:
                headers={'Cookie':self.cfg['credential'],'Referer':'https://pan.baidu.com/','Origin':'https://pan.baidu.com'}
                params.update(channel='chunlei',web=1,clienttype=0,app_id=250528)
        elif auth and self.provider=='tianyi':
            headers={'Cookie':self.cfg['credential'],'Referer':'https://cloud.189.cn/','Accept':'application/json;charset=UTF-8'}
            params['noCache']=str(time.time_ns())
        elif auth and self.provider in ('quark','uc'):
            uc=self.provider=='uc'
            headers={'Cookie':self.cfg['credential'],'Referer':'https://drive.uc.cn/' if uc else 'https://pan.quark.cn/','Accept':'application/json, text/plain, */*'}
            params.update(pr='UCBrowser' if uc else 'ucpro',fr='pc')
        elif auth and self.provider in ('aliyun','115'):
            domain='openapi.alipan.com' if self.provider=='aliyun' else 'proapi.115.com'
            check_url(url,(domain,))
            if urlsplit(url).hostname!=domain or not urlsplit(url).path.startswith('/adrive/v1.0/' if self.provider=='aliyun' else '/open/'):
                fail('网盘令牌仅可发送至对应官方开放接口')
            self.ensure_access()
            headers={'Authorization':'Bearer '+self.cfg['credential'],'Accept':'application/json'}
        try:
            with self.session.request(method,url,params=params,data=data,json=json_data,headers=headers,
                                      timeout=timeout,allow_redirects=False,stream=True) as response:
                http_status=response.status_code
                token_api=auth and self.provider in ('aliyun','115')
                if auth and not token_api and http_status==401:raise AuthExpired('网盘登录已失效（HTTP 401），请重新授权')
                if auth and self.provider=='tianyi' and http_status in (301,302,303,307,308):
                    location=urlsplit(urljoin(url,response.headers.get('Location','')))
                    if location.scheme=='https' and location.hostname=='open.e.189.cn':raise AuthExpired('天翼网页登录已失效，请重新授权')
                if http_status!=200 and not token_api:fail('网盘请求失败 HTTP '+str(http_status)+'；请检查账号授权')
                raw=bytearray()
                for chunk in response.iter_content(65536):
                    if self._cancel_list():fail('读取已取消')
                    raw.extend(chunk)
                    if len(raw)>MAX_JSON:fail('网盘响应过大')
                if self._cancel_list():fail('读取已取消')
                try:result={} if token_api and http_status==204 and not raw else json.loads(raw)
                except (ValueError,UnicodeError):
                    if token_api and http_status==401:result={}
                    else:fail('网盘返回非 JSON，登录可能已过期，请更新凭据')
                if auth and self.provider in ('quark','uc') and isinstance(result,dict) and number(result.get('code'))==0 and number(result.get('status'),200)<400:
                    # Quark can rotate the web-session cookies in successful
                    # responses. Retain only provider-issued session updates.
                    replacements={k:response.cookies.get(k) for k in (('__puus',) if self.provider=='uc' else ('__puus','__pus')) if response.cookies.get(k)}
                    if replacements:
                        parts=[v.strip() for v in self.cfg['credential'].split(';') if v.strip()]
                        for key,value in replacements.items():
                            parts=[v for v in parts if v.split('=',1)[0].strip()!=key]
                            parts.append(key+'='+secret(value,'Cookie',4096))
                        self.cfg['credential']='; '.join(parts)
        except requests.RequestException as exc:fail('网盘连接失败：'+type(exc).__name__)
        if not isinstance(result,dict):fail('网盘响应格式异常')
        if token_api:
            code=result.get('code')
            expired=http_status==401 or (self.provider=='aliyun' and code in ('AccessTokenInvalid','AccessTokenExpired','I400JD')) or (self.provider=='115' and (number(code)==99 or str(code).startswith('401')))
            if expired and not retried:
                self.refresh_access()
                if method=='GET' or read_only:
                    return self.request(method,url,params=params,data=data,json_data=json_data,auth=True,retried=True,timeout=timeout,read_only=read_only)
                fail('网盘令牌已续期，请刷新目录后重新确认操作（未自动重试写入）')
            if expired:raise AuthExpired('网盘令牌已失效（'+code_text(code if code is not None else http_status)+'），请重新授权')
            valid=200<=http_status<300 and (not code if self.provider=='aliyun' else result.get('state') is True or result.get('state')==1)
            if self.provider=='115' and url==PAN115_API+'upload/init' and http_status==200 and isinstance(result.get('data'),dict):
                info=result['data']
                if number(info.get('status')) in (6,7,8) and info.get('sign_key') and info.get('sign_check'):valid=True
            if not valid:fail(PROVIDERS[self.provider]+' 接口失败（'+code_text(code if code is not None else http_status)+'）；请检查授权、权限和网盘限制')
            return result
        if auth:
            code=result.get({'baidu':'errno','tianyi':'res_code','quark':'code','uc':'code'}[self.provider])
            if self.online and number(code) in BAIDU_EXPIRED and not retried:
                self.refresh_openlist()
                if method=='GET':
                    params.pop('access_token',None)
                    return self.request(method,url,params=params,data=data,json_data=json_data,auth=True,retried=True,timeout=timeout)
                fail('百度令牌已续期，请刷新目录后重新确认操作（未自动重试写入）')
            # The 189 web driver uses InvalidSessionKey for an expired web session:
            # https://github.com/OpenListTeam/OpenList/blob/main/drivers/189/util.go
            if (self.provider=='tianyi' and any(str(result.get(k,'')).lower() in ('invalidsessionkey','userinvalidopentoken','sessionexpired','notlogin','loginexpired','notloggedin','usernotlogin','usernotloggedin','loginrequired','invalidsession','unauthorized','401','未登录','未登陆','用户未登录','登录已失效','登录已过期','登录超时','请先登录','请重新登录') for k in ('res_code','errorCode','error_code','code','res_message','errorMsg','message'))) or (self.provider=='baidu' and number(code) in BAIDU_EXPIRED) or (self.provider in ('quark','uc') and (number(code)==401 or number(result.get('status'))==401)):
                raise AuthExpired(PROVIDERS[self.provider]+' 登录已失效（'+code_text(code if number(code) not in (None,0) else result.get('errorCode',result.get('status',code)))+'），请重新授权')
            if number(code)!=0 or self.provider in ('quark','uc') and number(result.get('status'),200)>=400:
                fail(PROVIDERS[self.provider]+' 接口失败（'+code_text(code if code is not None else result.get('errorCode','unknown'))+'）；请检查权限、登录状态和网盘限制')
        return result

    def connection_status(self):
        """Check the configured root with one bounded page, never capacity."""
        remote=self.cfg['root'];timeout=(5,12)
        if self.provider=='baidu':
            params={'dir':remote,'order':'name','desc':0}
            params.update({'start':0,'limit':1,'web':'web'} if self.online else {'page':1,'num':1,'showempty':0})
            obj_list(self.baidu('GET','list',params=params,timeout=timeout).get('list'))
        elif self.provider=='tianyi':
            data=self.tianyi('GET','file/listFiles',params={'pageNum':1,'pageSize':1,'folderId':remote,'mediaType':0,'iconOption':0,'orderBy':'lastOpTime','descending':'false'},timeout=timeout).get('fileListAO')
            if not isinstance(data,dict):fail('天翼云盘未返回文件列表，凭据可能已失效')
            obj_list(data.get('folderList') or []);obj_list(data.get('fileList') or [])
        elif self.provider in ('aliyun','115'):
            self._list_page('',remote,1,0,browsing=True)
        else:
            data=self.quark('GET','file/sort',params={'pdir_fid':remote,'_page':1,'_size':1,'fetch_all_file':1,'fetch_risk_file_name':1},timeout=timeout).get('data')
            if not isinstance(data,dict):fail('夸克网盘未返回文件列表')
            obj_list(data.get('list'))
        return {'ok':True}

    def quota(self):
        """Account-wide personal storage capacity, never a subtree estimate."""
        timeout=(5,12)
        if self.provider=='baidu':
            data=self.request('GET','https://pan.baidu.com/api/quota',timeout=timeout)
            total,used=data.get('total'),data.get('used')
        elif self.provider=='tianyi':
            data=self.request('GET','https://cloud.189.cn/api/portal/getUserSizeInfo.action',timeout=timeout)
            data=data.get('cloudCapacityInfo')
            if not isinstance(data,dict):fail('天翼云盘未返回个人云容量')
            total,used=data.get('totalSize'),data.get('usedSize')
        elif self.provider=='aliyun':
            data=self.aliyun('user/getSpaceInfo',read=True).get('personal_space_info')
            if not isinstance(data,dict):fail('阿里云盘未返回容量信息')
            total,used=data.get('total_size'),data.get('used_size')
        elif self.provider=='115':
            data=self.p115('GET','user/info').get('data')
            info=data.get('rt_space_info') if isinstance(data,dict) else None
            if not isinstance(info,dict):fail('115 网盘未返回容量信息')
            total=(info.get('all_total') or {}).get('size');used=(info.get('all_use') or {}).get('size')
        else:
            data=self.quark('GET','member',params={'fetch_subscribe':'false','_ch':'home','fetch_identity':'false'},timeout=timeout)
            data=data.get('data')
            if not isinstance(data,dict):fail('夸克网盘未返回容量信息')
            total,used=data.get('total_capacity'),data.get('use_capacity')
        def bytes_value(v):
            if type(v) is int:n=v
            elif isinstance(v,str) and re.fullmatch(r'[0-9]{1,16}',v):n=int(v)
            else:fail('网盘未返回有效容量数据')
            if not 0<=n<=9007199254740991:fail('网盘容量数据超出可显示范围')
            return n
        total,used=bytes_value(total),bytes_value(used)
        if not total:fail('网盘容量不可用，请检查账号状态')
        # After membership expiry used space can exceed the current quota.
        return {'total_bytes':total,'used_bytes':used,'free_bytes':max(0,total-used),
                'checked_at':datetime.now(timezone.utc).isoformat()}

    def baidu_token(self):
        if not self._bdstoken:
            result=self.request('GET','https://pan.baidu.com/api/gettemplatevariable',params={'fields':json.dumps(['bdstoken'])})
            token=(result.get('result') or {}).get('bdstoken') if isinstance(result.get('result'),dict) else None
            if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,256}',token):
                fail('无法获取百度网页登录操作令牌，请重新登录授权')
            self._bdstoken=token
        return self._bdstoken

    def baidu(self,method,action,**kw):
        params=dict(kw.pop('params',{}))
        if self.online:
            params['method']=action
            return self.request(method,'https://pan.baidu.com/rest/2.0/xpan/file',params=params,**kw)
        if method=='POST':params['bdstoken']=self.baidu_token()
        return self.request(method,'https://pan.baidu.com/api/'+action,params=params,**kw)
    def tianyi(self,method,action,**kw):
        return self.request(method,'https://cloud.189.cn/api/open/'+action+'.action',**kw)
    def quark(self,method,action,**kw):
        host='https://pc-api.uc.cn' if self.provider=='uc' else 'https://drive.quark.cn'
        return self.request(method,host+'/1/clouddrive/'+action,**kw)
    def aliyun(self,action,*,read=False,**fields):
        return self.request('POST',ALI_API+'/adrive/v1.0/'+action,json_data=fields,read_only=read)
    def aliyun_drive(self):
        drive=self.cfg.get('drive_id')
        if not drive:
            result=self.aliyun('user/getDriveInfo',read=True)
            drive=result.get(self.cfg.get('drive_type','resource')+'_drive_id')
            if not isinstance(drive,str) or not re.fullmatch(r'[0-9]{1,32}',drive):fail('阿里云盘未提供所选空间，请检查授权')
            self.cfg['drive_id']=drive
        return drive
    def p115(self,method,action,**kw):
        return self.request(method,PAN115_API+action,**kw)

    @staticmethod
    def _row_hashes(row,md5=None,sha1=None):
        # Never accept hashes from the browser or a user-provided hash list.
        # These optional hashes are from this authenticated listing itself.
        if row['directory']:return row
        for key,value,length in (('md5',md5,32),('sha1',sha1,40)):
            if isinstance(value,str) and re.fullmatch('[0-9a-fA-F]{'+str(length)+'}',value):
                row[key]=value.lower()
        return row

    def _list_page(self,parent,remote,page,previous_count=0,*,browsing=False):
        if self._cancel_list():fail('任务已暂停或取消')
        if self.provider=='baidu':
            size=100 if browsing else 1000
            params={'dir':remote,'order':'name','desc':0}
            params.update({'start':(page-1)*size,'limit':size,'web':'web'} if self.online else {'page':page,'num':size,'showempty':0})
            batch=obj_list(self.baidu('GET','list',params=params).get('list'))
            rows=[]
            for x in batch:
                if number(x.get('isdir')) not in (0,1):fail('百度网盘返回无效文件类型')
                name=x.get('server_filename')
                if x.get('path')!=remote.rstrip('/')+'/'+str(name):fail('百度网盘返回越界路径')
                rows.append(self._row_hashes(entry(parent,name,x.get('fs_id'),number(x.get('isdir'))==1,number(x.get('size')),timestamp(x.get('server_mtime'))),md5=x.get('md5')))
            end=len(batch)<size
        elif self.provider=='tianyi':
            x=self.tianyi('GET','file/listFiles',params={'pageNum':page,'pageSize':60,'folderId':remote,'mediaType':0,'iconOption':0,'orderBy':'lastOpTime','descending':'false'}).get('fileListAO')
            if not isinstance(x,dict):fail('天翼云盘未返回文件列表，凭据可能已失效')
            folders=obj_list(x.get('folderList') or []);files=obj_list(x.get('fileList') or [])
            rows=[entry(parent,y.get('name'),y.get('id'),True,None,timestamp(y.get('lastOpTime'))) for y in folders]
            rows.extend(self._row_hashes(entry(parent,y.get('name'),y.get('id'),False,number(y.get('size')),timestamp(y.get('lastOpTime'))),md5=y.get('md5')) for y in files)
            # Tianyi count may be page count or total depending on account.
            end=not rows or (len(rows)<60 and number(x.get('count'),len(rows))<=previous_count+len(rows))
        elif self.provider=='aliyun':
            drive=self.aliyun_drive()
            marker='' if page==1 else self._page_markers.get((remote,page))
            if marker is None:fail('阿里云盘分页已失效，请刷新')
            x=self.aliyun('openFile/list',read=True,drive_id=drive,parent_file_id=remote,limit=100 if browsing else 200,marker=marker,order_by='name',order_direction='ASC')
            rows=[]
            for y in obj_list(x.get('items')):
                if y.get('type') not in ('file','folder') or y.get('parent_file_id',remote)!=remote or str(y.get('drive_id',drive))!=drive:fail('阿里云盘返回越界文件')
                rows.append(self._row_hashes(entry(parent,y.get('name'),y.get('file_id'),y['type']=='folder',number(y.get('size')),timestamp(y.get('updated_at'))),sha1=y.get('content_hash') if str(y.get('content_hash_name','')).lower()=='sha1' else None))
            next_marker=x.get('next_marker') or ''
            if not isinstance(next_marker,str) or len(next_marker)>4096 or any(ord(c)<32 for c in next_marker) or (next_marker and next_marker==marker):fail('阿里云盘分页标识异常')
            end=not next_marker
            if not end:self._page_markers[(remote,page+1)]=next_marker
        elif self.provider=='115':
            limit=100 if browsing else 200
            x=self.p115('GET','ufile/files',params={'cid':remote,'limit':limit,'offset':previous_count,'asc':1,'o':'file_name','custom_order':0,'stdir':1,'star':0,'cur':1,'show_dir':1})
            rows=[]
            for y in obj_list(x.get('data')):
                if str(y.get('pid'))!=remote or str(y.get('fc')) not in ('0','1'):fail('115 网盘返回越界文件')
                folder=str(y['fc'])=='0'
                row=entry(parent,y.get('fn'),y.get('fid'),folder,number(y.get('fs')),timestamp(y.get('upt')))
                if not folder:
                    self._row_hashes(row,sha1=y.get('sha1') or y.get('sha'))
                    pick=y.get('pc')
                    if isinstance(pick,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',pick):row['pick_code']=pick
                rows.append(row)
            total=number(x.get('count'))
            if total is None or total<0:fail('115 网盘分页信息异常')
            end=previous_count+len(rows)>=total
        else:
            x=self.quark('GET','file/sort',params={'pdir_fid':remote,'_page':page,'_size':100,'_fetch_total':1,'fetch_all_file':1,'fetch_risk_file_name':1,'_sort':'file_type:asc,file_name:asc'})
            data=x.get('data');meta=x.get('metadata')
            if not isinstance(data,dict) or not isinstance(meta,dict):fail('夸克网盘未返回文件列表')
            batch=obj_list(data.get('list'));rows=[]
            for y in batch:
                if type(y.get('file')) is not bool:fail('夸克网盘返回无效文件类型')
                rows.append(self._row_hashes(entry(parent,html.unescape(y['file_name']) if isinstance(y.get('file_name'),str) else None,y.get('fid'),not y['file'],number(y.get('size')),timestamp(y.get('updated_at'),True)),md5=y.get('md5'),sha1=y.get('sha1')))
            total=number(meta.get('_total'))
            if total is None or total<0:fail('夸克网盘文件分页信息异常')
            end=page*100>=total
            if not rows and not end:fail('夸克网盘目录列表不完整')
        if not rows and not end:fail('网盘目录列表不完整')
        return rows,end

    def _list(self,parent,remote):
        all_rows=[];seen=set()
        for page in range(1,MAX_ENTRIES+1):
            rows,end=self._list_page(parent,remote,page,len(all_rows))
            for row in rows:
                key=row['name']
                if key in seen:fail('网盘目录存在重复名称或分页异常，请刷新')
                seen.add(key);all_rows.append(row)
            if len(all_rows)>MAX_ENTRIES:fail('网盘目录超过20000项，请缩小范围')
            if end:return sorted(all_rows,key=lambda y:(not y['directory'],y['name'].casefold()))
        fail('网盘目录分页过多')

    def directory(self,path):
        p=relative(path,True)
        if not p:return self.cfg['root']
        # Resolve every segment to an actual child of the configured root.
        a=''
        for name in p.split('/'):
            if self._cancel_list():fail('任务已暂停或取消')
            row=next((e for e in self.list(a) if e['name']==name),None)
            if not row or not row['directory']:fail('网盘目录不存在：'+join(a,name))
            a=join(a,name)
        return self.cfg['root'].rstrip('/')+'/'+p if self.provider=='baidu' else row['id']

    def list(self,path):
        if self._cancel_list():fail('任务已暂停或取消')
        p=relative(path,True)
        if p not in self.cache:self.cache[p]=self._list(p,self.directory(p))
        return self.cache[p]

    def lookup(self,p,item_id=None):
        p=relative(p);parent,name=p.rpartition('/')[::2]
        row=next((e for e in self.list(parent) if e['name']==name),None)
        if not row:fail('网盘项目不存在，请刷新')
        if item_id is not None and row['id']!=item_id:fail('源项目已被替换，请刷新')
        return row

    def check_target(self,p):
        p=relative(p);parent,name=p.rpartition('/')[::2]
        filename(name)
        if any(e['name'].casefold()==name.casefold() for e in self.list(parent)):fail('目标已存在，不允许覆盖')
        return parent,name,self.directory(parent)

    def absolute(self,p):return self.cfg['root'].rstrip('/')+'/'+relative(p)

    def manager(self,operation,items):
        form={'ondup':'fail','filelist':json.dumps(items,ensure_ascii=False,separators=(',',':'))}
        params={'opera':operation}
        if self.online:form['async']=0
        else:params.update({'async':2,'onnest':'fail'})
        result=self.baidu('POST','filemanager',params=params,data=form)
        for row in result.get('info') or []:
            if not isinstance(row,dict) or number(row.get('errno'),0)!=0:fail('百度网盘部分项目操作失败，请刷新核对')
        return result

    def mkdir(self,p):
        parent,name,remote=self.check_target(p)
        if self.provider=='baidu':
            # rtype=0 rejects an existing destination instead of overwriting.
            self.baidu('POST','create',data={'path':self.absolute(p),'size':0,'isdir':1,'rtype':0,'block_list':'[]'})
        elif self.provider=='tianyi':self.tianyi('POST','file/createFolder',data={'parentFolderId':remote,'folderName':name})
        elif self.provider=='aliyun':self.aliyun('openFile/create',drive_id=self.aliyun_drive(),parent_file_id=remote,name=name,type='folder',check_name_mode='refuse')
        elif self.provider=='115':self.p115('POST','folder/add',data={'pid':remote,'file_name':name})
        else:self.quark('POST','file',json_data={'dir_init_lock':False,'dir_path':'','file_name':name,'pdir_fid':remote})
        self.cache.clear()

    def supports_native_copy(self):
        return self.provider in ('baidu','tianyi','aliyun','115')

    def mutate(self,action,p,item_id,target=None):
        if action not in ('rename','move','copy','delete'):fail('无效网盘操作')
        if action=='copy' and not self.supports_native_copy():fail('当前网盘未提供已验证的原生复制接口')
        self.cache.clear()
        if not isinstance(item_id,str) or not item_id:fail('请刷新并选择要操作的网盘项目')
        row=self.lookup(p,item_id);p=row['path'];parent=p.rpartition('/')[0];name=row['name']
        if action in ('rename','move','copy'):
            target=relative(target)
            if target==p or target.startswith(p+'/'):fail('不能移动到自身或子目录')
            dest,new,remote=self.check_target(target)
            if action=='rename' and dest!=parent or action in ('move','copy') and new!=name:fail('重命名必须在同目录，移动必须保留原名称')
        if self.provider=='baidu':
            if action=='delete':self.manager('delete',[self.absolute(p)])
            elif action=='rename':self.manager('rename',[{'path':self.absolute(p),'newname':new}])
            else:self.manager(action,[{'path':self.absolute(p),'dest':self.cfg['root'].rstrip('/')+'/'+dest,'newname':name,'ondup':'fail'}])
        elif self.provider=='tianyi':
            if action=='rename':
                if row['directory']:self.tianyi('POST','file/renameFolder',data={'folderId':row['id'],'destFolderName':new})
                else:self.tianyi('POST','file/renameFile',data={'fileId':row['id'],'destFileName':new})
            else:
                items=[{'fileId':row['id'],'fileName':name,'isFolder':int(row['directory'])}]
                self.tianyi('POST','batch/createBatchTask',data={'type':action.upper(),'targetFolderId':remote if action in ('move','copy') else '', 'taskInfos':json.dumps(items,ensure_ascii=False,separators=(',',':'))})
        elif self.provider=='aliyun':
            fields={'drive_id':self.aliyun_drive(),'file_id':row['id']}
            if action=='delete':self.aliyun('openFile/recyclebin/trash',**fields)
            elif action=='rename':self.aliyun('openFile/update',**fields,name=new,check_name_mode='refuse')
            elif action=='copy':self.aliyun('openFile/copy',**fields,to_parent_file_id=remote,auto_rename=False)
            else:self.aliyun('openFile/move',**fields,to_parent_file_id=remote,check_name_mode='refuse')
        elif self.provider=='115':
            if action=='delete':self.p115('POST','ufile/delete',data={'file_ids':row['id'],'parent_id':self.directory(parent)})
            elif action=='rename':self.p115('POST','ufile/update',data={'file_id':row['id'],'file_name':new})
            elif action=='copy':self.p115('POST','ufile/copy',data={'file_id':row['id'],'pid':remote,'no_dupli':'1'})
            else:self.p115('POST','ufile/move',data={'file_ids':row['id'],'to_cid':remote})
        else:
            if action=='rename':self.quark('POST','file/rename',json_data={'fid':row['id'],'file_name':new})
            else:
                data={'action_type':1,'exclude_fids':[],'filelist':[row['id']]}
                if action=='move':data['to_pdir_fid']=remote
                self.quark('POST','file/'+action,json_data=data)
        self.cache.clear()
        # Some native services submit asynchronous tasks. Do not promise
        # completion until the affected names are visible or absent.
        return {'submitted':True}

    def download_link(self,row):
        if row['directory']:fail('暂不支持网盘文件夹打包下载')
        if self.provider=='baidu':
            if self.online:
                result=self.request('GET','https://pan.baidu.com/rest/2.0/xpan/multimedia',params={'method':'filemetas','fsids':json.dumps([int(row['id'])]),'dlink':1})
                items=obj_list(result.get('list'))
                if len(items)!=1 or str(items[0].get('fs_id'))!=row['id'] or items[0].get('path')!=self.absolute(row['path']):
                    fail('百度网盘未提供匹配文件的授权下载地址')
                raw=items[0].get('dlink')
                url,host,_=ndl.destination(raw,self.download_domains())
                if not self._auth_download_host(host):
                    ndl.fail_url(host,'百度授权令牌仅可发送至百度下载服务')
                u=urlsplit(url)
                # Preserve the original signed query octets and order. Never
                # add an Access Token to external storage/CDN domains.
                existing=[v for k,v in parse_qsl(u.query,keep_blank_values=True) if account_query_name(k)=='accesstoken']
                if existing and existing!=[self.cfg['credential']]:ndl.fail_url(host,'下载地址带有异常授权令牌')
                if existing:return url
                query=u.query+('&' if u.query else '')+urlencode({'access_token':self.cfg['credential']})
                return urlunsplit((u.scheme,u.netloc,u.path,query,''))
            # Only use the normal website's authorized download link. Never
            # emulate another client or bypass membership/download limits.
            result=self.baidu('GET','filemetas',params={'target':json.dumps([self.absolute(row['path'])],ensure_ascii=False),'dlink':1})
            items=obj_list(result.get('info'))
            if len(items)!=1 or str(items[0].get('fs_id'))!=row['id'] or items[0].get('path')!=self.absolute(row['path']):
                fail('百度网盘未提供匹配文件的网页下载地址')
            return check_url(items[0].get('dlink'),('baidu.com','baidupcs.com'))
        if self.provider=='tianyi':
            result=self.request('GET','https://cloud.189.cn/api/portal/getFileInfo.action',params={'fileId':row['id']})
            if result.get('fileId') is not None and str(result['fileId'])!=row['id']:fail('天翼未返回匹配文件的下载地址')
            return result.get('downloadUrl') or result.get('fileDownloadUrl')
        if self.provider=='aliyun':
            result=self.aliyun('openFile/getDownloadUrl',read=True,drive_id=self.aliyun_drive(),file_id=row['id'],expire_sec=600)
            return result.get('url')
        if self.provider=='115':
            pick=row.get('pick_code')
            if not isinstance(pick,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',pick):fail('115 网盘下载标识缺失，请刷新')
            result=self.p115('POST','ufile/downurl',data={'pick_code':pick},read_only=True).get('data')
            info=result.get(row['id']) if isinstance(result,dict) else None
            if not isinstance(info,dict) or not isinstance(info.get('url'),dict):fail('115 网盘未返回匹配文件的下载地址')
            return info['url'].get('url')
        result=self.quark('POST','file/download',json_data={'fids':[row['id']]})
        items=obj_list(result.get('data'))
        if len(items)!=1 or items[0].get('fid') is not None and str(items[0]['fid'])!=row['id']:fail('夸克网盘未提供匹配文件的下载地址')
        return items[0].get('download_url')

    def download_domains(self):
        return DOWNLOAD_SUFFIXES[self.provider]

    def _auth_download_host(self,host):
        if self.provider=='baidu':
            return host=='pan.baidu.com' or ndl.matches(host,('pcs.baidu.com',)) or self.online and ndl.matches(host,('baidupcs.com',))
        if self.provider=='tianyi':return ndl.matches(host,('cloud.189.cn',))
        if self.provider=='uc':return ndl.matches(host,('uc.cn',))
        if self.provider in ('aliyun','115'):return False
        return ndl.matches(host,('quark.cn',))

    def _download_destination(self,url,redirect=False):
        return ndl.destination(url,self.download_domains(),DOWNLOAD_EXACT.get(self.provider,()),
                               redirect=redirect,upgrade_http=self.provider=='tianyi')

    @contextmanager
    def open_download_response(self,row,range_header=None,*,stop=lambda:False,timeout=(10,60),reuse_link=False,_transport=None,_link=None):
        """Open a pinned provider GET without buffering; retain byte ranges on redirects."""
        def check():
            if stop():fail('任务已暂停或取消')
        check()
        size=row.get('size')
        if row.get('directory') or type(size) is not int or size<0:fail('请选择普通网盘文件')
        if _transport is None:
            if self._downloads is None:
                control=getattr(self,'_unified_control',None)
                self._downloads=ndl.Transport(control) if control else ndl.Transport()
            transport=self._downloads
        else:transport=_transport
        # The transport is private to one compatible-playback source. A short
        # file capability lease avoids an API link lookup on every range seek.
        cached=getattr(transport,'media_link',None) if reuse_link else None
        def fingerprint():
            return hashlib.sha256((str(self.cfg.get('credential',''))+'\0'+str(self.cfg.get('refresh_token',''))).encode()).digest()
        hit=bool(cached and cached[0]==row.get('id') and cached[1]>time.monotonic() and cached[3]==fingerprint())
        original=_link if _link is not None else cached[2] if hit else self.download_link(row)
        url,host,known=self._download_destination(original)
        # A provider-authenticated chain starts only at an allowlisted origin;
        # once it reaches a signed CDN, never reintroduce account headers,
        # even if a later hop points back to a provider-owned hostname.
        crossed=False;seen=set();refresh_link=False
        try:
            for _ in range(6):
                check()
                if url in seen:ndl.fail_url(host,'下载重定向循环')
                seen.add(url)
                auth=self._auth_download_host(host) and not crossed
                if not auth:crossed=True
                if not auth and url_secrets(self.cfg,url,block_generic=not known):
                    ndl.fail_url(None,'禁止向 CDN 转发账号级授权')
                headers={'User-Agent':'pan.baidu.com' if self.online else (self.user_agent if known or self.provider=='115' else None) or 'Mozilla/5.0',
                         'Accept-Encoding':'identity'}
                if range_header:headers['Range']=range_header
                if auth and not self.online:
                    origin={'baidu':'https://pan.baidu.com/','tianyi':'https://cloud.189.cn/','quark':'https://pan.quark.cn/','uc':'https://drive.uc.cn/'}[self.provider]
                    headers.update(Cookie=self.cfg['credential'],Referer=origin)
                with transport.get(url,headers=headers,timeout=timeout) as response:
                    check()
                    if response.status_code in (301,302,303,307,308):
                        location=response.headers.get('Location')
                        if not location:ndl.fail_url(host,'下载重定向缺少目标')
                        ndl.clean_url_input(location)
                        url,host,known=self._download_destination(urljoin(url,location),redirect=True)
                        continue
                    if reuse_link and hit and response.status_code in (401,403,404,410):
                        transport.media_link=None
                        # Finish/close the invalid response before using a fresh
                        # provider link; no credential or redirect checks change.
                        refresh_link=True;break
                    if reuse_link and not hit and response.status_code in (200,206):transport.media_link=(row.get('id'),time.monotonic()+30,original,fingerprint())
                    yield response,url
                    return
            if refresh_link:
                with self.open_download_response(row,range_header,stop=stop,timeout=timeout,reuse_link=True) as fresh:yield fresh
                return
            ndl.fail_url(host,'下载重定向过多')
        except (requests.RequestException,urllib3.exceptions.HTTPError) as exc:
            fail('网盘下载连接失败（域名：'+ndl.host_hint(host)+'；'+type(exc).__name__+'）')

    def browser_safe_url(self,url,*,from_provider_chain=False):
        """Only expose existing file capabilities, never account credentials."""
        try:
            ndl.destination(url,self.download_domains(),DOWNLOAD_EXACT.get(self.provider,()),redirect=False)
        except core.SyncError:return False
        return not url_secrets(self.cfg,url,block_generic=True)

    def browser_download_url(self,row):
        """Try an original file capability only with a cookie-free pinned probe.

        Provider requirements for actual account credentials, custom headers,
        unavailable Range, or access limits are never bypassed. Such files use
        the authenticated range proxy instead.
        """
        size=row.get('size')
        if self.provider=='uc' or row.get('directory') or type(size) is not int or size<=0:return None
        with self.open_download_response(row,'bytes=0-0',timeout=(5,8)) as (response,url):
            if response.status_code not in (200,206) or not self.browser_safe_url(url,from_provider_chain=True):return None
        # Independent transport: no provider cookies, Referer, custom UA, or
        # follow-up redirects. An allowed Range proves browser-shaped access
        # at the exact final URL, without downloading the file.
        with ndl.Transport() as anonymous:
            with anonymous.get(url,headers={'Range':'bytes=0-0','Accept-Encoding':'identity','User-Agent':'Mozilla/5.0'},timeout=(5,8)) as response:
                if (response.status_code!=206 or response.headers.get('Content-Range')!=f'bytes 0-0/{size}'
                    or response.headers.get('Content-Length') not in (None,'1')
                    or response.headers.get('Content-Encoding','identity').lower()!='identity'
                    or response.headers.get('Content-Type','').split(';')[0].lower().strip() in ('text/html','application/xhtml+xml','application/json')):
                    return None
                # Check that the promised byte is actually available; don't
                # return a direct URL on headers-only/empty error responses.
                chunks=iter(response.iter_content(1))
                first=next((chunk for chunk in chunks if chunk),b'')
                if len(first)!=1 or any(chunk for chunk in chunks):return None
        return url

    def parallel_stream_download(self,row,write,stop):
        """IDM-style byte ranges from one authenticated, pinned file link.

        Only deliver complete validated batches, in order. No threads touch
        the account API session or caller's file object. Unsupported ranges
        fall back before the first output; transient range failures retry
        downloads serially, never concatenate an unexpected HTTP 200 body.
        """
        size=row['size'];workers=transfer_workers(self)
        budget=transfer_buffer_budget()
        span=max(TRANSFER_MIB,min(8*TRANSFER_MIB,budget//(2*workers),(size+workers-1)//workers))
        workers=min(workers,(size+span-1)//span,max(1,budget//(2*span)))
        if workers<=1:return None
        link=self.download_link(row)
        fingerprint=None
        def read_range(transport,first,last,expected_etag=None):
            if stop():fail('任务已暂停或取消')
            with self.open_download_response(row,f'bytes={first}-{last}',stop=stop,_transport=transport,_link=link) as (response,_):
                status=response.status_code;expected=last-first+1
                headers=response.headers
                if status!=206:raise RangeRejected(status)
                if (headers.get('Content-Range')!=f'bytes {first}-{last}/{size}'
                        or headers.get('Content-Length') not in (None,str(expected))
                        or headers.get('Content-Encoding','identity').lower()!='identity'
                        or headers.get('Content-Type','').split(';')[0].lower().strip() in ('text/html','application/xhtml+xml','application/json')):
                    raise RangeRejected(status)
                etag=headers.get('ETag')
                if expected_etag and etag!=expected_etag:raise RangeRejected(status,'网盘分段文件版本不一致')
                raw=bytearray()
                for chunk in response.iter_content(DOWNLOAD_CHUNK):
                    if stop():fail('任务已暂停或取消')
                    if len(raw)+len(chunk)>expected:raise RangeRejected(status)
                    raw.extend(chunk)
                if len(raw)!=expected:raise RangeRejected(status,'网盘分段下载不完整')
                return raw,etag
        # A one-byte probe confirms genuine Range support, not just an
        # Accept-Ranges header. Use a separate pinned connection per worker.
        try:
            with ndl.Transport() as probe:
                _,etag=read_range(probe,0,0)
            fingerprint=etag if isinstance(etag,str) and not etag.startswith('W/') else None
        except RangeRejected as exc:
            if stop():raise
            if exc.status==429:transfer_backoff(stop,1)
            return None
        local=threading.local();transports=[];mu=threading.Lock()
        def segment(first,last):
            if not hasattr(local,'transport'):
                local.transport=ndl.Transport()
                with mu:transports.append(local.transport)
            return read_range(local.transport,first,last,fingerprint)[0]
        hashes={k:hashlib.new(k) for k,n in (('md5',32),('sha1',40)) if isinstance(row.get(k),str) and re.fullmatch('[0-9a-fA-F]{'+str(n)+'}',row[k])}
        done=0
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers,thread_name_prefix='netdisk-range') as pool:
                width=workers
                while done<size:
                    if stop():fail('任务已暂停或取消')
                    starts=list(range(done,min(size,done+span*width),span))
                    ranges=[(first,min(size-1,first+span-1)) for first in starts]
                    futures=[pool.submit(segment,*r) for r in ranges]
                    data=[None]*len(ranges);bad=[]
                    for i,future in enumerate(futures):
                        try:data[i]=future.result()
                        except Exception as exc:bad.append((i,exc))
                    if bad:
                        if stop():fail('任务已暂停或取消')
                        # A 200/416 or bad range/encoding is not a valid
                        # segment. Before any output, normal download is safe.
                        if any(isinstance(exc,RangeRejected) and exc.status not in (401,403,404,410,429,500,502,503,504) for _,exc in bad):
                            if not done:return None
                            raise bad[0][1]
                        width=1
                        # A signed link can expire while a large transfer is
                        # running. Renew through the same account API only
                        # once for this failed batch, then retry reads serially.
                        if any(isinstance(exc,RangeRejected) and exc.status in (401,403,404,410) for _,exc in bad):
                            link=self.download_link(row)
                        transfer_backoff(stop,1)
                        for i,exc in bad:
                            try:data[i]=segment(*ranges[i])
                            except Exception:
                                if stop():raise
                                if not done:return None
                                raise
                    for raw in data:
                        if stop():fail('任务已暂停或取消')
                        for h in hashes.values():h.update(raw)
                        write(bytes(raw));done+=len(raw)
            if done!=size:fail('网盘分段下载不完整')
            if any(h.hexdigest()!=row[k].lower() for k,h in hashes.items()):fail('网盘分段下载内容哈希不一致')
            return done
        finally:
            for transport in transports:transport.close()

    def stream_download(self,row,write,limit=float('inf'),*,stop=lambda:False):
        """Deliver chunks directly to the caller, without a second local spool."""
        def check():
            if stop():fail('任务已暂停或取消')
        check()
        size=row.get('size')
        if row.get('directory') or type(size) is not int or size<0:fail('请选择普通网盘文件')
        if size>limit:fail('文件超过大小上限')
        if size>=TRANSFER_MIN and transfer_workers(self)>1:
            total=self.parallel_stream_download(row,write,stop)
            if total is not None:return total
        with self.open_download_response(row,stop=stop) as (response,_):
            if response.status_code!=200:fail('网盘下载失败 HTTP '+str(response.status_code))
            content_length=response.headers.get('Content-Length')
            if content_length is not None and response.headers.get('Content-Encoding','identity').lower()=='identity':
                if number(content_length)!=size:fail('网盘下载响应大小与文件不符')
            total=0;chunks=iter(response.iter_content(DOWNLOAD_CHUNK))
            while True:
                check()
                try:chunk=next(chunks)
                except StopIteration:break
                check()
                if not chunk:continue
                total+=len(chunk)
                if total>size or total>limit:fail('网盘下载响应大小与文件不符')
                write(chunk)
            check()
            if total!=size:fail('网盘下载不完整')
            return total

    def download(self,p,item_id=None):
        """Standalone downloadable payload; workspace reads stream directly."""
        import storage_manager as sm
        row=self.lookup(p,item_id)
        if row.get('directory') or type(row.get('size')) is not int or row['size']<0:fail('请选择普通网盘文件')
        if shutil.disk_usage(tempfile.gettempdir()).free<row['size']+MIN_FREE:fail('临时磁盘空间不足')
        payload=sm.DownloadPayload()
        try:
            self.stream_download(row,payload.file.write)
            return payload.finish(),row['name']
        except BaseException:
            payload.close();raise

def _browse_get(cache,key,ttl):
    with _BROWSE_LOCK:
        value=cache.get(key)
        if value is None:return None
        if time.monotonic()-value[0]>ttl:
            del cache[key];return None
        cache.move_to_end(key)
        return value[1]

def _browse_put(cache,key,value,limit):
    with _BROWSE_LOCK:
        cache[key]=(time.monotonic(),value);cache.move_to_end(key)
        while len(cache)>limit:cache.popitem(last=False)

def _browse_clear(console,ident,*,ids_only=False):
    with _BROWSE_LOCK:
        for cache in ((_BROWSE_IDS,) if ids_only else (_BROWSE_IDS,_BROWSE_CURSORS)):
            for key in list(cache):
                if key[:2]==(id(console),ident):del cache[key]

def _browse_directory(client,path,key,refresh):
    cfg=client.cfg;remote=cfg['root']
    if not path:return remote
    if client.provider=='baidu' and '%' not in path:return remote.rstrip('/')+'/'+path
    # Only use cached directory IDs for account-wide roots. A restricted
    # root must still verify the actual ancestry rather than trusting an ID.
    cache_ids=cfg['root']==ROOTS[client.provider] and client.provider!='baidu'
    if cache_ids and not refresh:
        cached=_browse_get(_BROWSE_IDS,(*key,path),_BROWSE_ID_TTL)
        if cached is not None:return cached
    parent=''
    for name in path.split('/'):
        child=join(parent,name)
        cached=_browse_get(_BROWSE_IDS,(*key,child),_BROWSE_ID_TTL) if cache_ids and not refresh else None
        if cached is not None:
            remote=cached;parent=child;continue
        seen=set();row=None
        for page in range(1,MAX_ENTRIES+1):
            rows,end=client._list_page(parent,remote,page,len(seen))
            for item in rows:
                if item['name'] in seen:fail('网盘目录存在重复名称或分页异常，请刷新')
                seen.add(item['name'])
                if cache_ids and item['directory']:_browse_put(_BROWSE_IDS,(*key,item['path']),item['id'],4096)
            if len(seen)>MAX_ENTRIES:fail('网盘目录超过20000项，请缩小范围')
            row=next((item for item in rows if item['name']==name),None)
            if row or end:break
        if not row or not row['directory']:fail('网盘目录不存在：'+child)
        remote=cfg['root'].rstrip('/')+'/'+child if client.provider=='baidu' else row['id']
        parent=child
    return remote

def browse_page(console,ident,cfg,obj,stop):
    from netdisk_storage import revision
    path=relative(obj.get('path',''),True)
    cursor=obj.get('browse_cursor')
    if cursor is not None and (not isinstance(cursor,str) or not re.fullmatch(r'[a-f0-9]{32}',cursor)):fail('网盘分页标识无效')
    refresh=obj.get('browse_refresh') is True
    # Tianyi and Baidu Cookie browse calls do not rotate saved credentials.
    # Read-only listing may run alongside search/transfer without holding
    # the write lock. Quark/OpenList retain credential-update serialization.
    independent=cfg['provider']=='tianyi' or cfg['provider']=='baidu' and not openlist_baidu(cfg)
    lock=nullcontext() if independent else storage_locks.acquire(console,('netdisk',cfg),stop=stop)
    with lock:
        fresh=saved(console,ident)
        if revision(fresh)!=revision(cfg):fail('连接配置已变化，请重新操作')
        cfg=fresh;key=(id(console),ident,revision(cfg))
        if refresh and cursor is None:_browse_clear(console,ident,ids_only=True)
        with Client(cfg,browsing=True) as c:
            c.bind_recovery(console,ident,cfg)
            c._cancel_list=stop or (lambda:False)
            try:
                if cursor:
                    state=_browse_get(_BROWSE_CURSORS,(*key,cursor),_BROWSE_CURSOR_TTL)
                    if state is None or state[0]!=path:fail('目录分页已失效，请刷新')
                    _,remote,page,previous,marker=state
                    # Restricted roots must retain fresh ancestry checks.
                    if cfg['root']!=ROOTS[c.provider] and _browse_directory(c,path,key,True)!=remote:
                        fail('目录已变化，请刷新')
                    if marker is not None:c._page_markers[(remote,page)]=marker
                else:
                    remote=_browse_directory(c,path,key,refresh);page=1;previous=frozenset()
                rows,end=c._list_page(path,remote,page,len(previous),browsing=True)
                names={row['name'] for row in rows}
                if len(names)!=len(rows) or names & previous:fail('网盘目录已变化或分页异常，请刷新')
                seen=previous|names
                if len(seen)>MAX_ENTRIES or page>=MAX_ENTRIES and not end:fail('网盘目录超过20000项，请缩小范围')
                if c._cancel_list():fail('读取已取消')
                if revision(saved(console,ident))!=revision(cfg):fail('连接配置已变化，请重新操作')
                if cfg['root']==ROOTS[c.provider] and c.provider!='baidu':
                    for row in rows:
                        if row['directory']:_browse_put(_BROWSE_IDS,(*key,row['path']),row['id'],4096)
                if cursor:
                    with _BROWSE_LOCK:_BROWSE_CURSORS.pop((*key,cursor),None)
                next_cursor=None
                if not end:
                    next_cursor=secrets.token_hex(16)
                    _browse_put(_BROWSE_CURSORS,(*key,next_cursor),(path,remote,page+1,frozenset(seen),c._page_markers.get((remote,page+1))),32)
                return {'path':path,'entries':rows,'next_cursor':next_cursor}
            finally:
                if c.cfg!=cfg and not independent:
                    with console.lock:
                        all_cfg=records(console)
                        if all_cfg.get(ident)==cfg:
                            c.cfg['workspace_revision']=revision(cfg)
                            all_cfg[ident]=c.cfg;persist(console,all_cfg)

def manage(console,obj,stop=None,*,login_credentials=None):
    action=obj.get('action')
    if action=='connections':return {'entries':connections(console)}
    if action=='save':
        ident=obj.get('id')
        if ident is not None and (not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident)):fail('网盘连接标识无效')
        # Serialize edits with the same provider's quota/credential updates.
        requested=obj.get('config')
        if not isinstance(requested,dict):fail('网盘配置无效')
        provider=saved(console,ident)['provider'] if ident is not None else requested.get('provider')
        if not isinstance(provider,str) or provider not in PROVIDERS:fail('请选择网盘类型')
        with storage_locks.acquire(console,('netdisk',{}),('netdisk',{'provider':provider})):
            with console.lock:
                all_cfg=records(console)
                if ident is not None and ident not in all_cfg:fail('网盘连接不存在')
                if ident is None and len(all_cfg)>=50:fail('最多50个网盘连接')
                ident=ident or secrets.token_hex(10);prev=all_cfg.get(ident,{})
                cfg=validate(obj.get('config'),prev,login_credentials=login_credentials);cfg['workspace_revision']=secrets.token_hex(16)
                if same_capacity_account(prev,cfg) and cached_quota(prev):cfg['quota_snapshot']=cached_quota(prev)
            if token_auth(cfg) and not cfg['credential']:
                with Client(cfg) as c:
                    cfg=c.refresh_access()
            with console.lock:
                all_cfg=records(console);all_cfg[ident]=cfg;persist(console,all_cfg)
        return {'ok':True,'entry':public(ident,cfg)}
    ident=obj.get('id',obj.get('profile_id'));cfg=saved(console,ident)
    if action=='list' and obj.get('browse') is True:return browse_page(console,ident,cfg,obj,stop)
    if action in ('mkdir','rename','move','delete','remove_connection'):_browse_clear(console,ident)
    if action=='save_web_cookie':
        if obj.get('confirm') is not True:fail('请确认保存或清除网页 Cookie')
        if 'clear' in obj and type(obj['clear']) is not bool:fail('清除标记无效')
        with storage_locks.acquire(console,('netdisk',cfg)):
            original=saved(console,ident);cfg=dict(original)
            if not openlist_baidu(cfg):fail('只有百度 OpenList 连接可单独保存网页 Cookie')
            if obj.get('clear') is True:
                cfg.pop('web_cookie',None)
            else:
                value=secret(obj.get('cookie'),'网页 Cookie',32768)
                if value[:7].lower()=='cookie:':value=value[7:].strip()
                if not re.search(r'(?:^|;\s*)(?:BDUSS(?:_BFESS)?|STOKEN(?:_BFESS)?)=[^;]+',value):
                    fail('请输入百度网盘网页登录 Cookie，而不是开放平台 Access Token')
                # Verify only against Baidu's authenticated web endpoint. Do
                # not send this independently supplied Cookie to OpenList.
                web_cfg={'provider':'baidu','auth_mode':'cookie','root':cfg['root'],'label':cfg['label'],'credential':value}
                with Client(web_cfg) as web:web.quota()
                cfg['web_cookie']=value
            with console.lock:
                all_cfg=records(console)
                if all_cfg.get(ident)!=original:fail('连接配置已变化，请重新操作')
                all_cfg[ident]=cfg;persist(console,all_cfg)
        return {'ok':True,'entry':public(ident,cfg)}
    if action=='reveal_credentials':
        if obj.get('confirm') is not True:fail('请确认查看登录凭据')
        with storage_locks.acquire(console,('netdisk',cfg)):
            cfg=saved(console,ident)
            if legacy_baidu(cfg):fail('旧版百度应用令牌需重新授权')
            # Only the selected connection's currently saved credentials.
            # Account passwords are opt-in and only exposed through this authenticated endpoint.
            online=token_auth(cfg)
            kind=obj.get('kind','token' if online else 'cookie')
            if kind not in ('token','cookie','account'):fail('凭据类型无效')
            fields={}
            if kind=='token' and online:
                if cfg.get('credential'):fields['access_token']=cfg['credential']
                if cfg.get('refresh_token'):fields['refresh_token']=cfg['refresh_token']
                if cfg.get('client_secret'):fields['client_secret']=cfg['client_secret']
            elif kind=='account' and cfg.get('provider')=='tianyi' and not online:
                if cfg.get('login_username') and cfg.get('login_password'):
                    fields=login_fields({k:cfg[k] for k in ('login_username','login_password')})
            elif kind=='cookie':
                cookie=cfg.get('web_cookie') if online else cfg.get('credential')
                if cookie:fields['cookie']=cookie
                if not online and cfg.get('user_agent'):fields['user_agent']=cfg['user_agent']
            if not fields:fail('此连接尚未保存该类型登录凭据')
            return {'provider':cfg['provider'],'authorization':authorization(cfg),'fields':fields}
    if action=='remove_connection':
        if obj.get('confirm') is not True:fail('请确认移除连接')
        with storage_locks.acquire(console,('netdisk',cfg)),console.lock:
            all_cfg=records(console);all_cfg.pop(ident,None);persist(console,all_cfg)
        return {'ok':True}
    with storage_locks.acquire(console,('netdisk',cfg),stop=stop if action=='list' else None):
        fresh=saved(console,ident)
        from netdisk_storage import revision
        if revision(fresh)!=revision(cfg):fail('连接配置已变化，请重新操作')
        cfg=fresh
        with Client(cfg) as c:
            c.bind_recovery(console,ident,cfg)
            if action=='list' and stop is not None:c._cancel_list=stop
            try:
                if action=='connection_status':
                    result=c.connection_status()
                    manager=getattr(console,'netdisk_renewal',None)
                    if manager:manager.report_success(ident,cfg)
                    return result
                if action=='quota':
                    q=c.quota()
                    c.cfg['quota_snapshot']=q
                    return q
                if action=='refresh_token':c.refresh_access();return {'ok':True,'entry':public(ident,c.cfg)}
                if action=='test':return {'ok':True,'count':len(c.list('')),'entry':public(ident,c.cfg)}
                if action=='list':
                    path=relative(obj.get('path',''),True)
                    # Baidu accepts absolute paths and _list checks each returned
                    # child's exact path. Keep ID resolution for all mutations.
                    if cfg['provider']=='baidu' and path and '%' not in path:
                        return {'path':path,'entries':c._list(path,cfg['root'].rstrip('/')+'/'+path)}
                    return {'path':path,'entries':c.list(path)}
                if action=='properties':
                    if not isinstance(obj.get('item_id'),str) or not obj['item_id']:fail('请选择网盘文件')
                    row=c.lookup(obj.get('path'),obj['item_id'])
                    return {**row,'service':'netdisk'}
                if action=='download':return c.download(obj.get('path'),obj.get('item_id'))
                if action not in ('mkdir','rename','move','delete') or obj.get('confirm') is not True:fail('请确认网盘文件操作')
                if action=='mkdir':c.mkdir(obj.get('path'));return {'submitted':True}
                return c.mutate(action,obj.get('path'),obj.get('item_id'),obj.get('target'))
            except Exception as exc:
                if action in ('connection_status','quota','test','refresh_token') and not (stop and stop()):
                    c.recovery_failure(exc)
                raise
            finally:
                if c.cfg!=cfg:
                    with console.lock:
                        all_cfg=records(console)
                        if all_cfg.get(ident)==cfg:
                            c.cfg['workspace_revision']=revision(cfg)
                            all_cfg[ident]=c.cfg;persist(console,all_cfg)
