"""Follow bounded read-only WebDAV redirects without forwarding credentials.

Same origin and standard same-host HTTP-to-HTTPS upgrades may use the saved
session. Other targets must use public HTTPS, with DNS pinned to an approved
address and independent TLS hostname verification. Never forward cookies or auth to external hosts. Explicit media discovery
returns only an eligible short-lived URL to the authenticated browser. Write methods are unchanged.
"""
from contextlib import contextmanager,ExitStack
import ipaddress
import socket
import json
import re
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


def delete_error_hint(body):
    """Classify bounded server diagnostics without echoing secrets or paths."""
    detail=body.decode('utf-8',errors='replace').lower()
    for words,label in (
        (('permission denied','access denied','forbidden','unauthorized','not allowed','no permission','权限','禁止'),'服务端拒绝删除权限'),
        (('locked','lock token','锁定','文件锁'),'文件被锁定'),
        (('precondition failed','etag mismatch','file changed','条件失败'),'文件条件校验失败'),
        (('rate limit','too many requests','频率','限流'),'服务端限流'),
        (('captcha','验证码','token expired','login expired','登录过期','invalid token','refresh token'),'网盘登录或验证失效'),
        (('not supported','not implemented','unsupported','不支持'),'存储驱动不支持此操作'),
        (('read-only','readonly','只读'),'存储为只读'),
    ):
        if any(word in detail for word in words):return label
    return None



def delete_error_code(body):
    """Expose only a bounded numeric provider error code, never raw messages."""
    detail=body.decode('utf-8',errors='replace')
    try:
        envelope=json.loads(detail)
        if isinstance(envelope,dict):
            message=envelope.get('message')
            if isinstance(message,str):detail=message
            for key in ('errno','errcode','error_code'):
                value=envelope.get(key)
                if type(value) is int and -99999999<=value<=99999999:return f'{key}={value}'
    except (ValueError,TypeError):pass
    match=re.search(r'(?i)\b(errno|errcode|error_code)["\']?\s*[:=]\s*["\']?(-?\d{1,8})(?!\d)',detail)
    return match.group(1).lower()+'='+match.group(2) if match else None


class NativeDeleteUnavailable:
    """Falsey, with a safe explanation of why no native mutation was attempted."""
    def __init__(self,reason):self.reason=reason
    def __bool__(self):return False


def alist_delete_candidate(cfg):
    """Local syntactic check for the one-confirmation UI; no network or login."""
    try:
        u,origin=parsed(cfg['url'])
        return not (u.query or u.fragment) and u.path.strip('/').split('/').count('dav')==1 and (origin[0]=='http' or cfg['verify_ssl'])
    except (core.SyncError,KeyError):return False

def bounded_body(response,limit=8192):
    raw=bytearray()
    for chunk in response.iter_content(min(limit,8192)):
        raw.extend(chunk[:limit-len(raw)])
        if len(raw)>=limit:break
    return bytes(raw)


def alist_lan_address(host,port):
    """Resolve an HTTP mount to a verified local address and pin that address.

    Do not treat all non-global addresses as LAN (metadata/link-local and
    reserved ranges are excluded). Mixed public/private DNS answers fail closed.
    """
    networks=tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8','fc00::/7','::1/128'))
    try:
        try:addresses=[ipaddress.ip_address(host)]
        except ValueError:addresses=[ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)]
    except (OSError,ValueError):return None
    for ip in addresses:
        check=getattr(ip,'ipv4_mapped',None) or ip
        if not any(check.version==n.version and check in n for n in networks):return None
    return str(addresses[0]) if addresses else None


@contextmanager
def alist_lan_response(pool,authority,endpoint,headers,payload,*,multipart=None):
    # Connect only to the verified address, but keep the configured Host and
    # API prefix. No proxy, re-resolution, redirects or automatic write retry.
    h={'Host':authority,'Accept':'application/json',**headers}
    body=None
    if payload is not None:
        h['Content-Type']='application/json'
        body=json.dumps(payload,ensure_ascii=False).encode('utf-8')
    method='GET' if payload is None else 'POST'
    if multipart is not None:
        method='PUT';body,extra=multipart;h.update(extra)
    raw=pool.urlopen(method,requests.utils.requote_uri(endpoint),body=body,headers=h,redirect=False,retries=False,preload_content=False)
    try:yield ExternalResponse(raw)
    finally:raw.close()


def _normal_lock_token(value):
    """Normalize common nonconforming NAS headers without guessing a token.
    Never echo control characters, whitespace or multiple tokens.
    """
    if not isinstance(value,str) or len(value)>2048:return None
    value=value.strip()
    if len(value)>=2 and value[0]==value[-1]=='"':value=value[1:-1].strip()
    if value.startswith('<') and value.endswith('>'):value=value[1:-1].strip()
    # An absolute coded URI is standard. A few NAS implementations issue a
    # bare UUID instead; preserve the server-issued value exactly.
    if not re.fullmatch(r"[A-Za-z0-9!#$%&*+,./:;=?@_~\-\[\]]{1,2046}",value):return None
    if not (re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:',value) or re.fullmatch(r'[A-Fa-f0-9]{8}(?:-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}',value)):
        return None
    return '<'+value+'>'


def _dav_xml(response):
    import xml.etree.ElementTree as ET
    raw=bounded_body(response,64*1024)
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():return None
    try:return ET.fromstring(raw)
    except ET.ParseError:return None


def _dav_nodes(node,name):
    # Be compatible with products that omit the DAV namespace, but never
    # interpret arbitrary extension namespaces as a lock-discovery response.
    return [x for x in node if x.tag in (name,'{DAV:}'+name)]


def _dav_desc(node,name):
    return [x for x in node.iter() if x.tag in (name,'{DAV:}'+name)]


def _dav_text(node):
    return ''.join(node.itertext()).strip()


def _same_lock_url(base,href):
    from urllib.parse import unquote
    if not href:return False
    try:
        u,origin=parsed(base);v,where=parsed(urljoin(base,href))
        return origin==where and not v.query and not v.fragment and unquote(u.path).rstrip('/')==unquote(v.path).rstrip('/')
    except (ValueError,core.SyncError):return False


def _active_lock_token(lock,owner,url,*,require_owner):
    if require_owner and not any(_dav_text(x)==owner for x in _dav_nodes(lock,'owner')):return None
    roots=[_dav_text(h) for r in _dav_nodes(lock,'lockroot') for h in _dav_nodes(r,'href')]
    if roots and (len(roots)!=1 or not _same_lock_url(url,roots[0])):return None
    depths=_dav_nodes(lock,'depth')
    if depths and any(_dav_text(d)!='0' for d in depths):return None
    tokens=[_normal_lock_token(_dav_text(h)) for t in _dav_nodes(lock,'locktoken') for h in _dav_nodes(t,'href')]
    return tokens[0] if len(tokens)==1 and tokens[0] else None


def _empty_lock_token(response,owner,url):
    # Check the header even if a proxy altered its capitalization or
    # stripped angle brackets. If it is malformed, also inspect the XML.
    values=[v for k,v in response.headers.items() if k.lower()=='lock-token']
    token=_normal_lock_token(values[0]) if len(values)==1 else None
    if token:return token
    root=_dav_xml(response)
    if root is None:return None
    locks=_dav_desc(root,'activelock')
    owned=[t for lock in locks if (t:=_active_lock_token(lock,owner,url,require_owner=True))]
    if len(owned)==1:return owned[0]
    # A direct exclusive LOCK response with a single active lock describes
    # the just-issued lock even if this NAS omits the owner element.
    if len(locks)==1 and not any(_dav_text(x) for x in _dav_nodes(locks[0],'owner')):
        return _active_lock_token(locks[0],owner,url,require_owner=False)
    if not locks:
        tokens=[_normal_lock_token(_dav_text(h)) for t in _dav_desc(root,'locktoken') for h in _dav_nodes(t,'href')]
        if len(tokens)==1:return tokens[0]
    return None


def _dav_lockdiscovery(session,url,opts):
    """Return exact target's active lock elements and a safe diagnostic."""
    body=b'''<D:propfind xmlns:D="DAV:"><D:prop><D:lockdiscovery/><D:resourcetype/><D:getcontentlength/></D:prop></D:propfind>'''
    try:
        with session.request('PROPFIND',url,data=body,headers={'Depth':'0','Content-Type':'application/xml; charset=utf-8',
                     'Cache-Control':'no-cache'},stream=True,**opts) as response:
            status=response.status_code
            if status!=207:return None,f'PROPFIND HTTP {status}'
            root=_dav_xml(response)
    except requests.RequestException:return None,'PROPFIND 连接失败'
    if root is None:return None,'PROPFIND 锁属性无法解析'
    matches=[r for r in _dav_desc(root,'response') if any(_same_lock_url(url,_dav_text(h)) for h in _dav_nodes(r,'href'))]
    if len(matches)!=1:return None,'PROPFIND 未返回目标文件属性'
    properties=[]
    for ps in _dav_nodes(matches[0],'propstat'):
        if not any(re.search(r'\b200\b',_dav_text(st)) for st in _dav_nodes(ps,'status')):continue
        for prop in _dav_nodes(ps,'prop'):properties.extend(_dav_nodes(prop,'lockdiscovery'))
    if len(properties)!=1:return None,'PROPFIND 未返回有效 lockdiscovery'
    locks=_dav_nodes(properties[0],'activelock')
    if not locks:
        if not len(properties[0]) and not _dav_text(properties[0]):return [],'PROPFIND 无活动锁'
        return None,'PROPFIND 锁属性结构异常'
    return locks,'PROPFIND 返回活动锁'


def _discover_own_lock(session,url,owner,opts):
    locks,stage=_dav_lockdiscovery(session,url,opts)
    if locks is None:return None,False,stage
    if not locks:return None,True,stage
    tokens=[t for lock in locks if (t:=_active_lock_token(lock,owner,url,require_owner=True))]
    if len(tokens)==1:return tokens[0],False,'PROPFIND 找回本次锁'
    return None,False,'PROPFIND 未找到本次锁令牌'


def dav_delete_lock_info(session,cfg,path):
    """Read-only exact-file lock discovery for a separately confirmed
    unlock-and-delete action. Never offer a parent, recursive, shared or
    multiple lock. This function does not unlock anything.
    """
    url=core.source_url(cfg['url'],path)
    opts=dict(timeout=cfg['timeout'],verify=cfg['verify_ssl'],allow_redirects=False)
    locks,stage=_dav_lockdiscovery(session,url,opts)
    if locks is None or not locks:return None,stage
    if len(locks)!=1:return None,'目标有多个写锁，不自动解除'
    lock=locks[0]
    scopes=_dav_nodes(lock,'lockscope')
    if len(scopes)!=1 or len(_dav_nodes(scopes[0],'exclusive'))!=1:return None,'未确认单一独占写锁'
    roots=[_dav_text(h) for r in _dav_nodes(lock,'lockroot') for h in _dav_nodes(r,'href')]
    depths=_dav_nodes(lock,'depth')
    # RFC2518 omitted lockroot, but depth 0 still identifies a direct lock.
    if roots:
        if len(roots)!=1 or not _same_lock_url(url,roots[0]):return None,'写锁属于其他路径，未解除'
    elif len(depths)!=1 or _dav_text(depths[0])!='0':return None,'无法确认写锁仅限当前文件'
    token=_active_lock_token(lock,'',url,require_owner=False)
    if not token:return None,'服务端未提供可安全使用的当前文件锁令牌'
    return token,'当前文件存在单独写锁'


def dav_unlock_confirmed_file(session,cfg,path,token):
    # Token is obtained and checked in the same authenticated request, never
    # accepted from an untrusted client body or applied to any other URL.
    url=core.source_url(cfg['url'],path)
    with session.request('UNLOCK',url,headers={'Lock-Token':token},
            timeout=cfg['timeout'],verify=cfg['verify_ssl'],allow_redirects=False) as response:
        status=response.status_code
    if status not in (200,204):raise core.SyncError(f'WebDAV UNLOCK HTTP {status}，未解除该文件写锁')


def dav_delete_methods(session,cfg,path):
    """Return only known HTTP methods, never raw headers, server body or URL."""
    url=core.source_url(cfg['url'],path)
    try:
        with session.request('OPTIONS',url,headers={'Cache-Control':'no-cache'},timeout=cfg['timeout'],verify=cfg['verify_ssl'],
                allow_redirects=False,stream=True) as response:
            status=response.status_code
            allow={x.strip().upper() for x in str(response.headers.get('Allow','')).split(',')}
    except requests.RequestException:return 'OPTIONS 连接失败'
    if status not in (200,204):return f'OPTIONS HTTP {status}'
    known=allow & {'OPTIONS','GET','HEAD','PROPFIND','PUT','DELETE','MOVE','COPY','MKCOL','LOCK','UNLOCK'}
    if known:return '服务端'+('声明允许 DELETE，但实际拒绝' if 'DELETE' in known else '未声明允许 DELETE')
    return '服务端未返回方法列表'


def dav_create_empty_with_lock(session,cfg,path,metadata,recheck):
    """RFC 4918 sections 7.3 / 9.10.4: LOCK on an unmapped URL creates
    an empty, non-collection resource. Only use it when the configured DAV
    endpoint advertises write locks, and release exactly our issued token.
    A legacy lock-null server may require a zero-byte conditional PUT while
    holding that lock to persist the resource after UNLOCK.
    """
    parent=path.rpartition('/')[0]
    url=core.source_url(cfg['url'],path)
    parent_url=(core.source_url(cfg['url'],parent) if parent else cfg['url']).rstrip('/')+'/'
    opts=dict(timeout=cfg['timeout'],verify=cfg['verify_ssl'],allow_redirects=False)
    with session.request('OPTIONS',parent_url,headers={'Cache-Control':'no-cache'},**opts) as response:
        status=response.status_code
        if status in (401,403):raise core.SyncError(f'WebDAV OPTIONS HTTP {status}，无法确认该目录的写入能力')
        if status not in (200,204):return NativeDeleteUnavailable(f'标准 WebDAV OPTIONS HTTP {status}，未确认支持写锁')
        allow={x.strip().upper() for x in str(response.headers.get('Allow','')).split(',') if x.strip()}
        classes={x.strip().strip('"') for x in str(response.headers.get('DAV','')).split(',') if x.strip()}
    if not ({'LOCK','UNLOCK'}<=allow or '2' in classes):
        return NativeDeleteUnavailable('NAS 未声明支持 WebDAV LOCK/UNLOCK')
    recheck()
    import uuid
    owner='urn:uuid:'+str(uuid.uuid4())
    body=f'''<?xml version="1.0" encoding="UTF-8"?>
<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:exclusive/></D:lockscope>
<D:locktype><D:write/></D:locktype><D:owner><D:href>{owner}</D:href></D:owner></D:lockinfo>'''.encode('utf-8')
    with session.request('LOCK',url,data=body,headers={'Content-Type':'application/xml; charset=utf-8',
              'Depth':'0','Timeout':'Second-60','If-None-Match':'*','Cache-Control':'no-cache, no-store'},stream=True,**opts) as response:
        status=response.status_code
        token=_empty_lock_token(response,owner,url) if status in (200,201) else None
    if status not in (200,201):
        if status in (405,501):return NativeDeleteUnavailable(f'NAS 不支持 LOCK 新建空文件 HTTP {status}')
        raise core.SyncError(f'WebDAV LOCK 创建空文件失败 HTTP {status}，不会覆盖或强制解除其他锁')
    if not token:
        token,no_lock,stage=_discover_own_lock(session,url,owner,opts)
        if not token:
            row=metadata()
            if no_lock and status==201 and row and not row['directory'] and row.get('size')==0:
                # Confirm the resource is real, not a lock-null placeholder.
                return True
            if status==200:raise core.SyncError('LOCK 锁定了已存在的目标，禁止覆盖；'+stage)
            visible='目录中已出现 0 字节文件' if row and not row['directory'] and row.get('size')==0 else '目录尚未确认 0 字节文件'
            raise core.SyncError(f'WebDAV LOCK HTTP {status} 未返回可用锁令牌；{stage}；{visible}，请刷新核对（不会猜测或解除其他锁）')
    put_status=None
    try:
        # 200 means the lock belongs to a pre-existing resource. Never PUT
        # to it, even if its size is zero. Release our lock in finally.
        if status!=201:raise core.SyncError('LOCK 时发现目标已存在，禁止覆盖')
        row=metadata()
        if row is not None and (row['directory'] or row.get('size') not in (None,0)):
            raise core.SyncError('LOCK 后目标并非新建空文件，禁止覆盖')
        # Compatible with RFC 2518 lock-null resources: explicitly persist
        # a zero-byte body using only the newly acquired token.
        with session.request('PUT',url,data=b'',headers={'If':f'({token})',
                'Content-Type':'application/octet-stream','Content-Length':'0','Cache-Control':'no-cache'},**opts) as response:
            put_status=response.status_code
    finally:
        try:
            with session.request('UNLOCK',url,headers={'Lock-Token':token},**opts) as response:
                released=response.status_code in (200,204)
        except requests.RequestException:released=False
        if not released:raise core.SyncError('WebDAV 新建操作的写锁未能释放，请等待短时锁过期后刷新核对')
    # Some servers correctly persist an empty resource on LOCK alone, even
    # when PUT returns 405. Others remove lock-null placeholders on UNLOCK.
    # Never claim success on a lock marker; the caller must verify the file
    # exists after UNLOCK in the origin's directory listing.
    row=metadata()
    for delay in (.15,.35):
        if row is not None:break
        time.sleep(delay);row=metadata()
    if row is None:
        raise core.SyncError(f'WebDAV LOCK 后空文件未持久保存（持锁 PUT HTTP {put_status}），NAS 未接受空文件创建')
    if row['directory'] or row.get('size') not in (None,0):
        raise core.SyncError('WebDAV 创建结果不是 0 字节普通文件，请刷新核对')
    return True


def alist_create_empty(cfg,path,recheck):
    """Use the verified same-account native multipart form upload for a
    genuinely empty object when DAV PUT is not supported."""
    return _alist_native_file(cfg,path,0,recheck,create=True)


def alist_delete_file(cfg,path,size,recheck):
    return _alist_native_file(cfg,path,size,recheck)


def _alist_native_file(cfg,path,size,recheck,*,create=False):
    """Try a same-account native operation only for a verified AList/OpenList mount.

    For HTTPS require certificate verification; for configured HTTP require a
    verified local address and pin the connection. Return a falsey reason if
    the API cannot be identified safely; once identified, errors
    are explicit. Never follow redirects or use administrator tokens. The
    recheck callback verifies the exact user-confirmed DAV version immediately
    before the one native mutation.
    """
    from urllib.parse import unquote
    u,origin=parsed(cfg['url'])
    unavailable=NativeDeleteUnavailable
    if u.query or u.fragment:return unavailable('连接地址包含查询参数或片段，不能安全识别原生接口')
    if origin[0]=='https' and not cfg['verify_ssl']:return unavailable('HTTPS 证书校验未启用')
    parts=u.path.strip('/').split('/')
    if parts.count('dav')!=1:return unavailable('连接地址缺少唯一的 /dav 路径')
    i=parts.index('dav')
    decoded=[unquote(x) for x in parts]
    components=decoded[i+1:]+path.split('/')
    def safe_component(x):
        return bool(x) and x not in ('.','..') and '/' not in x and chr(92) not in x and not any(ord(c)<32 or ord(c)==127 for c in x)
    if not all(safe_component(x) for x in decoded+components):return unavailable('连接或文件路径无法安全映射至原生接口')
    prefix='/'+'/'.join(parts[:i]) if i else ''
    root=urlunsplit((u.scheme,u.netloc,prefix,'',''))
    requested='/'+ '/'.join(components)
    username=core.configured_secret(cfg,'username','WEBDAV_USERNAME',required=False)
    password=core.configured_secret(cfg,'password','WEBDAV_PASSWORD',required=False)
    if not username or not password:return unavailable('未配置可用于网页登录的 WebDAV 账户密码')
    timeout=min(cfg['timeout'],15)
    local=None
    if origin[0]=='http':
        local=alist_lan_address(origin[1],origin[2])
        if local is None:return unavailable('HTTP 地址未解析为可信内网或本地地址')
    with requests.Session() as session, ExitStack() as resources:
        session.trust_env=False
        pool=None
        if local is not None:
            pool=urllib3.HTTPConnectionPool(local,port=origin[2],timeout=urllib3.Timeout(connect=timeout,read=timeout),maxsize=1,retries=False)
            resources.callback(pool.close)
        host=origin[1]
        authority=('['+host+']' if ':' in host else host)+(':'+str(origin[2]) if u.port is not None else '')
        headers={}
        def api(endpoint,payload=None,*,multipart=None):
            stage={'/api/public/settings':'识别服务','/api/auth/login':'账户登录','/api/me':'账户校验','/api/fs/get':'目标校验','/api/fs/remove':'执行删除','/api/fs/list':'目标目录校验','/api/fs/form':'创建空文件'}[endpoint]
            label='AList 原生接口('+stage+')'
            opts=dict(headers=headers,timeout=timeout,verify=True,allow_redirects=False,stream=True)
            try:
                if multipart is not None:
                    body,extra=multipart
                    if pool is not None:request=alist_lan_response(pool,authority,prefix+endpoint,headers,None,multipart=multipart)
                    else:request=session.put(root+endpoint,data=body,**{**opts,'headers':{**headers,**extra}})
                elif pool is not None:request=alist_lan_response(pool,authority,prefix+endpoint,headers,payload)
                else:request=session.get(root+endpoint,**opts) if payload is None else session.post(root+endpoint,json=payload,**opts)
                with request as r:
                    raw=bounded_body(r,1024*1024)
                    if r.status_code!=200:
                        detail='；'.join(x for x in (delete_error_hint(raw),delete_error_code(raw)) if x)
                        if create:detail=detail.replace('拒绝删除权限','拒绝上传权限')
                        raise core.SyncError(label+' HTTP '+str(r.status_code)+(('：'+detail) if detail else ''))
                data=json.loads(raw)
            except (requests.RequestException,urllib3.exceptions.HTTPError,OSError,ValueError,UnicodeError):
                raise core.SyncError(label+'连接或响应异常，请检查服务端日志') from None
            if not isinstance(data,dict) or data.get('code')!=200:
                code=data.get('code') if isinstance(data,dict) else None
                hint='；'.join(x for x in (delete_error_hint(raw),delete_error_code(raw)) if x)
                if create:hint=hint.replace('拒绝删除权限','拒绝上传权限')
                raise core.SyncError(label+'返回错误'+(' '+str(code) if type(code) is int else '')+('：'+hint if hint else '，请检查 AList 存储驱动日志'))
            return data.get('data')
        try:settings=api('/api/public/settings')
        except core.SyncError as exc:return unavailable(str(exc))
        if not isinstance(settings,dict) or not {'version','site_title'}.issubset(settings) or not {'allow_indexed','allow_mounted','filename_char_mapping','pagination_type'}.intersection(settings):return unavailable('公开设置无法确认 AList/OpenList 服务身份')
        # Shared cooldown with media discovery: never hammer an account with
        # a WebDAV-only password or one requiring a second login factor.
        cache_key=hashlib.sha256(json.dumps([root,username,password]).encode()).digest()
        with _openlist_auth_lock:
            now=time.monotonic()
            for k,v in list(_openlist_auth_failures.items()):
                if v<=now:_openlist_auth_failures.pop(k,None)
            if cache_key in _openlist_auth_failures:raise core.SyncError('AList 登录暂时受限，请检查账户密码或双重验证后重试')
            if len(_openlist_auth_failures)>=128:_openlist_auth_failures.pop(next(iter(_openlist_auth_failures)))
            _openlist_auth_failures[cache_key]=now+300
        auth=api('/api/auth/login',{'username':username,'password':password})
        token=auth.get('token') if isinstance(auth,dict) else None
        if not isinstance(token,str) or not token or len(token)>8192 or any(ord(c)<33 or ord(c)>126 for c in token):raise core.SyncError('AList 未返回有效登录令牌')
        with _openlist_auth_lock:_openlist_auth_failures.pop(cache_key,None)
        headers={'Authorization':token}
        me=api('/api/me')
        base=me.get('base_path') if isinstance(me,dict) else None
        if not isinstance(me,dict) or me.get('username')!=username or not isinstance(base,str) or not base.startswith('/') or (base!='/' and not all(safe_component(x) for x in base.strip('/').split('/'))):
            raise core.SyncError('AList 账户或根目录不匹配，未执行'+('创建' if create else '删除'))
        if create:
            from urllib.parse import quote
            parent=requested.rpartition('/')[0] or '/'
            listing=api('/api/fs/list',{'path':parent,'password':'','page':1,'per_page':0,'refresh':True})
            if not isinstance(listing,dict) or listing.get('write') is not True:
                raise core.SyncError('AList 当前目录未提供写入权限，未创建文件')
            content=listing.get('content') or [];total=listing.get('total')
            if not isinstance(content,list) or type(total) is not int or total!=len(content) or any(not isinstance(x,dict) or not isinstance(x.get('name'),str) for x in content):
                raise core.SyncError('AList 未返回完整目录，不能安全创建')
            if any(x['name'].casefold()==components[-1].casefold() for x in content):
                raise core.SyncError('AList 目标已存在，不允许覆盖')
            # Generate a *multipart form* with a literal zero-byte file.
            # Content-Length includes the MIME envelope, not file content.
            prepared=requests.Request('PUT',root+'/api/fs/form',files={'file':(components[-1],b'','application/octet-stream')}).prepare()
            extra={'Content-Type':prepared.headers['Content-Type'],'Content-Length':prepared.headers['Content-Length'],
                   'File-Path':quote(requested,safe='/'),'Overwrite':'false','As-Task':'false',
                   'X-File-Md5':hashlib.md5(b'').hexdigest()}
            recheck()
            api('/api/fs/form',multipart=(prepared.body,extra))
            return True
        info=api('/api/fs/get',{'path':requested,'password':''})
        if not isinstance(info,dict) or info.get('name')!=components[-1] or info.get('is_dir') is not False or type(info.get('size')) is not int or info['size']!=size:
            raise core.SyncError('AList 文件与 WebDAV 文件不匹配，未执行删除')
        recheck()
        api('/api/fs/remove',{'dir':requested.rpartition('/')[0] or '/','names':[components[-1]],'follow_seed':False})
        return True
