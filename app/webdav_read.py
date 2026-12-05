"""Follow bounded read-only WebDAV redirects without forwarding credentials.

Same origin and standard same-host HTTP-to-HTTPS upgrades may use the saved
session. Other targets must use public HTTPS, with DNS pinned to an approved
address and independent TLS hostname verification. Never forward cookies or auth to external hosts. Explicit media discovery
returns only an eligible short-lived URL to the authenticated browser. Write methods are unchanged.
"""
from contextlib import contextmanager
import ipaddress
import socket
import json
import hashlib
import time
import threading
from urllib.parse import urlsplit,urljoin,urlunsplit

import requests
import urllib3
import main as core

REDIRECTS={301,302,303,307,308}
MAX_REDIRECTS=5
_openlist_auth_lock=threading.Lock()
_openlist_auth_failures={}

def parsed(url):
    try:
        if not isinstance(url,str) or len(url)>16384 or any(ord(c)<32 or ord(c)==127 for c in url) or '\\' in url:raise ValueError()
        u=urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or '%' in u.hostname:raise ValueError()
        port=u.port or (443 if u.scheme=='https' else 80)
        if not 1<=port<=65535:raise ValueError()
        host=u.hostname.encode('idna').decode('ascii').lower().rstrip('.')
        if not host:raise ValueError()
        return u,(u.scheme,host,port)
    except (ValueError,UnicodeError):
        raise core.SyncError('WebDAV 重定向地址无效') from None

def public_addresses(host,port):
    try:infos=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    except OSError:raise core.SyncError('WebDAV 外链域名解析失败') from None
    addresses=[]
    for info in infos:
        ip=ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified or getattr(ip,'ipv4_mapped',None) is not None or getattr(ip,'sixtofour',None) is not None or getattr(ip,'teredo',None) is not None or (ip.version==6 and ip in ipaddress.ip_network('64:ff9b::/96')):
            raise core.SyncError('WebDAV 外链指向非公网地址，已拒绝；请使用原存储地址或配置可信公网 HTTPS 下载地址')
        if str(ip) not in addresses:addresses.append(str(ip))
    if not addresses:raise core.SyncError('WebDAV 外链域名无可用地址')
    return addresses

class ExternalResponse:
    def __init__(self,raw):
        self.raw=raw;self.status_code=raw.status;self.headers=raw.headers
    def iter_content(self,n):
        yield from self.raw.stream(n,decode_content=True)

@contextmanager
def public_get(url,headers,timeout):
    u,(_,host,port)=parsed(url)
    if u.scheme!='https' or port!=443:raise core.SyncError('WebDAV 跨域重定向仅允许公网 HTTPS 标准端口')
    addresses=public_addresses(host,port)
    # A direct pool connects to the already checked IP; SNI and certificate
    # validation still use the original hostname. No DNS rebinding on connect.
    target=requests.utils.requote_uri(urlunsplit(('', '',u.path or '/',u.query,'')))
    authority='['+host+']' if ':' in host else host
    pool=None;raw=None
    try:
        for address in addresses[:4]:
            pool=urllib3.HTTPSConnectionPool(address,port=port,server_hostname=host,assert_hostname=host,cert_reqs='CERT_REQUIRED',ca_certs=requests.certs.where(),maxsize=1)
            try:
                raw=pool.urlopen('GET',target,headers={**headers,'Host':authority},timeout=urllib3.Timeout(connect=timeout,read=timeout),redirect=False,retries=False,preload_content=False)
                break
            except (urllib3.exceptions.HTTPError,OSError,ValueError):
                pool.close();pool=None
        if raw is None:raise core.SyncError('WebDAV 公网 HTTPS 外链连接失败')
        yield ExternalResponse(raw)
    finally:
        if raw is not None:raw.close()
        if pool is not None:pool.close()

@contextmanager
def open_read(session,url,headers,timeout,verify):
    _,origin=parsed(url);current=url;previous=origin;seen=set();crossed=False
    # Never forward arbitrary caller headers to a public redirect.
    safe={k:v for k,v in headers.items() if k.lower() in ('range','accept-encoding','cache-control','accept')}
    for hop in range(MAX_REDIRECTS+1):
        u,where=parsed(current)
        if previous[0]=='https' and where[0]=='http':raise core.SyncError('WebDAV HTTPS 重定向到 HTTP，已拒绝')
        if current in seen:raise core.SyncError('WebDAV 重定向循环')
        seen.add(current)
        upgraded=origin[0]=='http' and origin[2]==80 and where==('https',origin[1],443)
        trusted=not crossed and (where==origin or upgraded)
        if not trusted:crossed=True
        request=session.get(current,headers=safe,timeout=timeout,verify=True if upgraded else verify,allow_redirects=False,stream=True) if trusted else public_get(current,safe,timeout)
        with request as response:
            if response.status_code not in REDIRECTS:
                yield response;return
            location=response.headers.get('Location')
            if not location or hop==MAX_REDIRECTS:raise core.SyncError('WebDAV 重定向缺少地址或超过5次')
            next_url=urljoin(current,location)
            parsed(next_url)
            current=next_url;previous=where
    raise core.SyncError('WebDAV 重定向次数过多')


def discover_direct(session,url,timeout,verify):
    """Inspect only the configured WebDAV origin, never fetch cloud content.
    A returned capability is untrusted until the browser decodes the media.
    Same-origin redirects may require authentication, so follow them server-side.
    """
    _,origin=parsed(url);current=url;seen=set()
    for hop in range(MAX_REDIRECTS+1):
        _,where=parsed(current)
        if current in seen:return None
        seen.add(current)
        upgraded=origin[0]=='http' and origin[2]==80 and where==('https',origin[1],443)
        if where!=origin and not upgraded:return None
        # A streamed request closes immediately even if the origin ignores Range.
        with session.get(current,headers={'Range':'bytes=0-0','Accept-Encoding':'identity','Cache-Control':'no-cache'},timeout=timeout,verify=True if upgraded else verify,allow_redirects=False,stream=True) as response:
            if response.status_code not in REDIRECTS:return None
            location=response.headers.get('Location')
            if not location or hop==MAX_REDIRECTS:return None
            target=urljoin(current,location);u,dest=parsed(target)
            if where[0]=='https' and dest[0]=='http':return None
            if dest==origin or origin[0]=='http' and origin[2]==80 and dest==('https',origin[1],443):
                current=target;continue
            if dest[0]!='https' or dest[2]!=443:return None
            public_addresses(dest[1],dest[2])
            return requests.utils.requote_uri(urlunsplit((u.scheme,u.netloc,u.path or '/',u.query,'')))
    return None


def openlist_proxy_url(cfg,path):
    """Use the configured account's OpenList API, not an invented proxy URL.
    Only an HTTPS /dav mount qualifies. Prefer the API-issued /p URL;
    newer OpenList versions also allow a verified file path with force+d.
    API credentials and JWT never leave the server.
    """
    from urllib.parse import unquote,parse_qsl,quote,urlencode
    u,origin=parsed(cfg['url'])
    if origin[0]!='https' or not cfg['verify_ssl']:return None
    parts=u.path.strip('/').split('/')
    if 'dav' not in parts:return None
    i=parts.index('dav')
    prefix='/'+'/'.join(parts[:i]) if i else ''
    root=urlunsplit((u.scheme,u.netloc,prefix,'',''))
    components=[unquote(x) for x in parts[i+1:]]+path.split('/')
    if any(not x or x in ('.','..') or '/' in x or '\\' in x or any(ord(c)<32 for c in x) for x in components):return None
    requested='/'+ '/'.join(components)
    username=core.configured_secret(cfg,'username','WEBDAV_USERNAME',required=False)
    password=core.configured_secret(cfg,'password','WEBDAV_PASSWORD',required=False)
    timeout=min(cfg['timeout'],10)
    def api(session,endpoint,payload=None,headers=None):
        options=dict(headers=headers or {},timeout=timeout,verify=True,allow_redirects=False,stream=True)
        response=session.get(root+endpoint,**options) if payload is None else session.post(root+endpoint,json=payload,**options)
        with response as r:
            if r.status_code!=200:return None
            raw=bytearray()
            for chunk in r.iter_content(65536):
                raw.extend(chunk)
                if len(raw)>2*1024*1024:return None
            data=json.loads(raw)
            return data.get('data') if isinstance(data,dict) and data.get('code')==200 else None
    with requests.Session() as session:
        headers={}
        if username or password:
            if not username or not password:return None
            # WebDAV-only passwords or 2FA can reject web login. Back off
            # rather than repeatedly locking out the account on each track.
            cache_key=hashlib.sha256(json.dumps([root,username,password]).encode()).digest()
            with _openlist_auth_lock:
                now=time.monotonic()
                for k,v in list(_openlist_auth_failures.items()):
                    if v<=now:_openlist_auth_failures.pop(k,None)
                if cache_key in _openlist_auth_failures:return None
                if len(_openlist_auth_failures)>=128:_openlist_auth_failures.pop(next(iter(_openlist_auth_failures)))
                _openlist_auth_failures[cache_key]=now+300
            auth=api(session,'/api/auth/login',{'username':username,'password':password})
            token=auth.get('token') if isinstance(auth,dict) else None
            if not isinstance(token,str) or not token or any(ord(c)<33 for c in token):return None
            with _openlist_auth_lock:_openlist_auth_failures.pop(cache_key,None)
            headers={'Authorization':token}
        info=api(session,'/api/fs/get',{'path':requested,'password':''},headers)
        if not isinstance(info,dict) or info.get('is_dir') is not False or info.get('name')!=components[-1]:return None
        raw=info.get('raw_url')
        if not isinstance(raw,str):return None
        target,where=parsed(raw)
        if where==origin and target.path.startswith(prefix+'/p/'):
            proxy_path=unquote(target.path[len(prefix+'/p'):])
            if not proxy_path.endswith(requested) or any(x in ('.','..') for x in proxy_path.split('/')):return None
            query=parse_qsl(target.query,keep_blank_values=True)
            if any(k!='sign' or not v for k,v in query) or len(query)>1:return None
        else:
            # OpenList v4 supports /p with force and d even when WebProxy
            # is off. The user's API base_path is the same path namespace
            # used by WebDAV. Never guess an administrator's root.
            if where==origin:return None
            if 'sign' not in info:return None
            sign=info['sign']
            if not isinstance(sign,str) or len(sign)>2048 or any(ord(c)<33 for c in sign):return None
            me=api(session,'/api/me',headers=headers)
            base=me.get('base_path') if isinstance(me,dict) else None
            if not isinstance(base,str) or not base.startswith('/') or any(x in ('.','..') for x in base.split('/')) or any(ord(c)<32 for c in base) or '\\' in base:return None
            proxy_path=base.rstrip('/')+requested
            query=[('force','1'),('d','1')]+([('sign',sign)] if sign else [])
            raw=root+'/p'+quote(proxy_path,safe='/')+'?'+urlencode(query)
            target,where=parsed(raw)
    # Prove that the returned URL works without authentication and actually
    # proxies bytes instead of redirecting. Do not read the response body.
    with requests.Session() as anonymous:
        anonymous.trust_env=False
        with anonymous.get(raw,headers={'Range':'bytes=0-0','Accept-Encoding':'identity'},timeout=timeout,verify=True,allow_redirects=False,stream=True) as r:
            if r.status_code not in (200,206) or r.headers.get('Content-Type','').split(';')[0].strip().lower() in ('text/html','application/json','application/xhtml+xml'):return None
    return requests.utils.requote_uri(urlunsplit((target.scheme,target.netloc,target.path,target.query,'')))
