"""Read-only pinned HTTPS transport for provider-issued netdisk download URLs.

Never accept an arbitrary initial URL from a browser. The caller restricts
the initial provider/CDN hostname; authenticated upstream redirects can name
other public HTTPS hosts. All network GETs are bound to verified public IPs,
with the original hostname used for SNI/certificate/Host validation.
"""
import ipaddress
import re
from contextlib import contextmanager
from urllib.parse import urlsplit,urlunsplit

import requests
import urllib3
import main as core
import webdav_read

MAX_URL=16384


def host_hint(host):
    """Only a bounded, sanitized hostname; omit path, query, userinfo and IP."""
    if not isinstance(host,str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',host):return '未知'
    try:
        ipaddress.ip_address(host)
        return 'IP 地址'
    except ValueError:pass
    return '.'.join((label[:6]+'…' if len(label)>24 else label) for label in host.split('.'))[:120] or '未知'


def fail_url(host,reason):
    raise core.SyncError('网盘返回了不受信任的下载地址（域名：'+host_hint(host)+'；'+reason+'）')


def clean_url_input(url):
    # Do not let urlsplit/urljoin silently discard controls or a backslash
    # that the browser / HTTP client might interpret as a path separator.
    if (not isinstance(url,str) or not 1<=len(url)<=MAX_URL or url!=url.strip() or '\\' in url
        or any(ord(c)<32 or ord(c)==127 for c in url)):
        fail_url(None,'地址格式无效')


def parse_url(url,*,allow_http=False):
    clean_url_input(url)
    if url.startswith('//'):url='https:'+url
    host=None
    try:
        u=urlsplit(url);host=u.hostname
        if u.scheme not in ('https','http') or not host or u.username is not None or u.password is not None or u.fragment:
            fail_url(host,'仅允许不含用户信息和片段的 HTTPS 地址')
        if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',host) or '.' not in host or any(not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',x) for x in host.split('.')):
            fail_url(host,'域名格式无效')
        try:ipaddress.ip_address(host)
        except ValueError:
            # Reject odd textual IPv4 forms as well (inet_aton accepts
            # integer/octal/short addresses); real service domains contain
            # DNS letters somewhere outside their numeric labels.
            if all(re.fullmatch(r'(?:0[xX][0-9a-fA-F]+|[0-9]+)',x) for x in host.split('.')):
                fail_url(host,'禁止 IP 地址')
        else:fail_url(host,'禁止 IP 地址')
        if u.scheme=='https':
            if u.port not in (None,443):fail_url(host,'仅允许 HTTPS 标准端口')
        else:
            if not allow_http or u.port not in (None,80):fail_url(host,'禁止非 HTTPS 或非标准端口')
        return url,u,host.lower()
    except (ValueError,UnicodeError):fail_url(host,'地址解析失败')


def matches(host,suffixes,exact=()):
    return host in exact or any(host==d or host.endswith('.'+d) for d in suffixes)


def destination(url,suffixes,exact=(),*,redirect=False,upgrade_http=False):
    url,u,host=parse_url(url,allow_http=upgrade_http)
    known=matches(host,suffixes,exact)
    if not known and not redirect:fail_url(host,'不在该网盘初始下载服务范围内')
    if u.scheme=='http':
        if not known:fail_url(host,'禁止不明 CDN 的 HTTP 重定向')
        # Tianyi sometimes issues a plain-HTTP hint/Location. As upstream
        # OpenList does, request its HTTPS counterpart instead; never send an
        # HTTP request or fall back to HTTP if TLS cannot be established.
        url=urlunsplit(('https',host,u.path or '/',u.query,''))
    return url,host,known


def public_ips(host):
    # Use the same public-address protection as WebDAV, including mixed
    # public/private answers, localhost and IPv4-mapped/tunnel IPv6. Keep
    # netdisk diagnostics host-only and never print a signed query string.
    try:addresses=webdav_read.public_addresses(host,443)
    except core.SyncError as exc:
        message=str(exc)
        reason='域名解析失败' if '解析失败' in message else 'DNS 返回非公网/不可用地址'
        fail_url(host,reason)
    except (ValueError,OSError):fail_url(host,'域名解析异常')
    for value in addresses:
        try:ip=ipaddress.ip_address(value)
        except ValueError:fail_url(host,'DNS 返回无效地址')
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
            or getattr(ip,'ipv4_mapped',None) is not None or getattr(ip,'sixtofour',None) is not None
            or getattr(ip,'teredo',None) is not None
            or ip.version==6 and (ip in ipaddress.ip_network('64:ff9b::/96') or ip in ipaddress.ip_network('64:ff9b:1::/48'))):
            fail_url(host,'DNS 返回非公网地址')
    if not addresses:fail_url(host,'域名无可用地址')
    return addresses


class Response:
    def __init__(self,raw):
        self.raw=raw;self.status_code=raw.status;self.headers=raw.headers
    def iter_content(self,size):
        yield from self.raw.stream(size,decode_content=True)


class Transport:
    """Per-client TLS pool keyed by actual public IP + authenticated host.

    No cookie jar, ambient netrc or proxy configuration, automatic redirects
    or DNS lookup during connection (the IP is fixed by the preceding check).
    """
    def __init__(self,control=None):
        self.pools={};self.control=control
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
    def close(self):
        for pool in self.pools.values():pool.close()
        self.pools.clear()
    def _pool(self,host,address):
        key=(host,address)
        if key not in self.pools:
            if len(self.pools)>=16:self.pools.pop(next(iter(self.pools))).close()
            pool_class=self.control.pool_classes['https'] if self.control else urllib3.HTTPSConnectionPool
            self.pools[key]=pool_class(address,port=443,server_hostname=host,assert_hostname=host,
                cert_reqs='CERT_REQUIRED',ca_certs=requests.certs.where(),maxsize=1)
        return self.pools[key]
    @contextmanager
    def get(self,url,headers,timeout=(10,60)):
        _,u,host=parse_url(url)
        addresses=public_ips(host)
        if isinstance(timeout,tuple):connect,read=timeout
        else:connect=read=timeout
        target=requests.utils.requote_uri(urlunsplit(('','',u.path or '/',u.query,'')))
        if not target.startswith('/'):fail_url(host,'下载路径无效')
        # Host must be exactly the validated TLS/SNI name. The caller alone
        # decides if a provider-owned hop may receive an explicit Cookie.
        raw=None
        for address in addresses[:4]:
            key=(host,address);pool=self._pool(host,address)
            try:
                raw=pool.urlopen('GET',target,headers={**headers,'Host':host},timeout=urllib3.Timeout(connect=connect,read=read),
                                 redirect=False,retries=False,preload_content=False)
                break
            except (urllib3.exceptions.HTTPError,OSError,ValueError):
                if key in self.pools:self.pools.pop(key).close()
        if raw is None:
            raise core.SyncError('网盘下载连接失败（域名：'+host_hint(host)+'；公网 HTTPS/TLS 不可用）')
        try:yield Response(raw)
        finally:
            # Return a fully-consumed response's connection to the pool;
            # an abandoned/partially-consumed one is closed first.
            raw.close();raw.release_conn()
