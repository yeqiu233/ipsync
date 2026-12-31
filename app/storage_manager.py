"""Standalone file workspace: saved connections, scoped paths and verified transfers."""
import base64
import contextlib
import os
import hashlib
import io
import json
import zipfile
import tarfile
import stat
import secrets
import tempfile
import xml.etree.ElementTree as ET
import binascii
import re
from pathlib import Path
import yaml
import main as core
import storage_locks
import webdav_read
import profiles
import file_browser as browse
import file_manage as fm
import server_storage as servers



class ManagedStorage(fm.Storage):
    def __init__(self,kind,cfg,data,max_bytes=fm.MAX,remote_pool=None):
        super().__init__(kind,cfg,data,max_bytes=max_bytes)
        self.remote_pool=remote_pool;self.remote_lease=None

    def __enter__(self):
        if self.kind == 'server':
            if self.remote_pool is not None:
                self.remote_lease=self.remote_pool.borrow(self.cfg,self.data)
                self.remote=self.remote_lease.__enter__()
            else:
                self.remote=servers.Remote(self.cfg,self.data)
                control=getattr(self,'_unified_control',None)
                if control:self.remote._unified_control=control
                self.remote.__enter__()
        return self

    def __exit__(self,*args):
        if self.kind == 'server':
            if self.remote_lease is not None:return self.remote_lease.__exit__(*args)
            return self.remote.__exit__(*args)
        return super().__exit__(*args)

    def read(self, path, missing=False):
        if self.kind == 'server': return self.remote.read(path,self.max_bytes,missing)
        if self.kind != 'github':
            return super().read(path, missing)
        # File workspace is independent of the automatic TXT sync size policy.
        # GitHub Contents returns metadata but no Base64 for files over 1 MB.
        client = self.client
        params = {'ref': self.cfg['branch']}
        response = client.get(client.endpoint(path), params=params, timeout=self.cfg['timeout'],
                              headers={'Accept':'application/vnd.github.object+json'})
        if response.status_code == 404 and missing:
            branch = client.get(client.base + '/branches/' + core.quote(self.cfg['branch'], safe=''), timeout=self.cfg['timeout'])
            if branch.status_code != 200: raise core.SyncError('GitHub 分支不可访问')
            return None, None
        if response.status_code != 200: raise core.SyncError('GitHub 文件读取失败 HTTP '+str(response.status_code))
        obj = response.json()
        if not isinstance(obj,dict) or obj.get('type') != 'file' or not re.fullmatch(r'[0-9a-f]{40}',str(obj.get('sha',''))):
            raise core.SyncError('GitHub 目标不是普通文件')
        sha = obj['sha']
        if type(obj.get('size')) is not int or obj['size']<0 or obj['size']>self.max_bytes: raise core.SyncError('文件超过大小上限')
        core.check_file_memory(obj['size'],multiplier=3)
        if obj.get('encoding') == 'base64':
            try: raw = base64.b64decode(''.join(obj['content'].split()), validate=True)
            except (KeyError,ValueError,TypeError,binascii.Error): raise core.SyncError('GitHub 文件编码无效') from None
        else:
            # Read the immutable blob by SHA, avoiding races with branch changes.
            with client.get(client.base+'/git/blobs/'+sha, headers={'Accept':'application/vnd.github.raw+json'},timeout=self.cfg['timeout'],stream=True) as r:
                if r.status_code != 200: raise core.SyncError('GitHub 大文件读取失败 HTTP '+str(r.status_code))
                chunks=bytearray()
                for chunk in r.iter_content(1024*1024):
                    chunks.extend(chunk);self.bounded(chunks)
                raw=bytes(chunks)
        digest=hashlib.sha1(f'blob {len(raw)}\0'.encode());digest.update(raw)
        if len(raw)!=obj.get('size') or digest.hexdigest()!=sha:
            raise core.SyncError('GitHub 文件内容校验失败')
        return raw, sha

    def apply(self,p,raw,version,delete=False,create=False):
        if not delete: self.bounded(raw)
        if self.kind == "server": return self.remote.apply(p,raw,version,self.max_bytes,delete,create)
        return super().apply(p,raw,version,delete=delete,create=create)


def path(value, root=False):
    p = browse.directory(value)
    if (not p and not root) or any(ord(c) < 32 or ord(c) == 127 for c in p):
        raise core.SyncError('文件路径无效')
    return p


def saved(console, obj, service):
    ident = obj.get('profile_id', 'default')
    if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', ident):
        raise core.SyncError('连接组无效')
    with console.lock:
        if service=='server': return servers.saved(console.data,ident)
        if service=='netdisk':
            import netdisk
            return {**netdisk.saved(console,ident),'_profile_id':ident}
        stored = yaml.safe_load(console.path().read_bytes())
        settings = dict(profiles.get(stored, service, ident))
        if service == 'github':
            for key in ('owner', 'repo'):
                value = obj.get(key, settings.get(key))
                if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', value) or value in ('.', '..'):
                    raise core.SyncError('请选择有效的 GitHub 仓库')
                settings[key] = value
            branch = obj.get('branch', settings.get('branch','main'))
            if not isinstance(branch,str) or not branch or len(branch)>255 or any(ord(c)<32 for c in branch):
                raise core.SyncError('请选择有效的 GitHub 分支')
            settings['branch'] = branch
        return console.file_settings({'profile_id':ident, service:settings},service)


def connections(console):
    with console.lock:
        cfg = yaml.safe_load(console.path().read_bytes())
        server_items=servers.profiles(console.data)
    linked={c.get('webdav_profile') for c in server_items.values() if c.get('category')=='webdav' and c.get('webdav_profile')}
    out = {}
    for service in ('webdav','github'):
        out[service] = [dict(id=ident,label=s.get('label') or ('默认' if ident=='default' else ident),
                             **({'owner':s.get('owner',''),'repo':s.get('repo',''),'branch':s.get('branch','main')} if service=='github' else {}))
                        for ident,s in [('default',cfg.get(service,{})),*cfg.get('profiles',{}).get(service,{}).items()] if service!='webdav' or ident not in linked]
    with console.lock:
        out['server']=[{'id':i,'label':c['label'],'protocol':c['protocol'],'root':c.get('root','/'),'category':c.get('category','server'),'share':c.get('share','')} for i,c in server_items.items()]
    import file_workspace as ws
    out['local']=[{'id':k,'label':{'local-tables':'本地表格','unified-files':'本地同步文件','custom':'自定义授权目录'}[k],'root':str(v)} for k,v in ws.local_ids(console.data).items()]
    import netdisk
    out['netdisk']=netdisk.connections(console)
    return out


def limit_for(service,cfg):
    return float('inf')  # no application size ceiling for workspace transfers


def existing(storage, p, obj):
    raw, version = storage.read(p)
    if obj.get('version') != core.digest(raw):
        raise core.SyncError('文件已变化，请刷新并重新确认')
    return raw, version


def create(storage, p, raw):
    if storage.kind!='local':storage.bounded(raw)
    if storage.kind=='server' and (storage.remote.sftp or getattr(storage.remote,'smb',False)) and raw==b'':
        storage.remote.create_empty(p,namespace_checked=getattr(storage,'_new_namespace_checked',None)==p);return
    # DAV create validates the parent namespace and conditional PUT in apply;
    # do not attempt to download a missing cloud object before creation.
    if storage.kind!='webdav':
        current, _ = storage.read(p, True)
        if current is not None:
            raise core.SyncError('目标已存在，不允许覆盖')
    storage.apply(p, raw, None, create=True)


def transfer(source, destination, obj):
    """Copy bytes between saved scopes, verify destination before deleting source."""
    action = obj.get('action')
    if action not in ('copy', 'move') or obj.get('confirm') is not True:
        raise core.SyncError('请确认文件传输操作')
    p = path(obj.get('path',''))
    target = path(obj.get('target',''))
    if source is destination and p == target:
        raise core.SyncError('源和目标路径相同')
    if source.kind==destination.kind=='server' and str(obj.get('version','')).startswith(('native:','stream:')):
        return server_transfer(source,destination,obj,False)
    manual=action=='move' and source.kind=='webdav' and str(obj.get('version','')).startswith('dav-manual:')
    if manual and same_scope(source,destination):return dav_move(source,p,target,False,obj['version'])
    if manual:
        if dav_manual_snapshot(source,p)['version']!=obj['version']:raise core.SyncError('源文件已变化')
        raw,version=source.read(p)
    else:raw, version = existing(source, p, obj)
    if action == 'move' and source.kind == 'webdav' and not manual and (not isinstance(version,str) or not re.fullmatch(r'"[^"\r\n]*"',version)):
        raise core.SyncError('WebDAV 未提供强 ETag，不能安全移动；可单独复制')
    if action == 'move' and source.kind == 'github' and not version:
        raise core.SyncError('源文件缺少版本标识，不能安全移动')
    destination.bounded(raw)
    create(destination, target, raw)
    # Verify explicitly even when the destination adapter already verifies writes.
    actual, _ = destination.read(target)
    if actual != raw:
        raise core.SyncError('目标文件校验失败，源文件未删除，请检查目标')
    if action == 'move':
        try:
            actual,current=source.read(p)
            if actual!=raw or (not manual and current!=version):
                raise core.SyncError('源文件已变化')
            if manual:dav_delete_file(source,p,{'confirm':True,'version':obj['version'],'allow_native_delete':obj.get('allow_native_delete') is True})
            else:source.apply(p,None,version,delete=True)
        except Exception as exc:
            raise core.SyncError('目标已复制，源文件删除未确认，请刷新检查；'+core.safe_error(exc)) from None
    return {'ok':True}


# Directory operations fail closed on incomplete listings; no recursive deletion without a lock.


def children(storage, folder):
    if storage.kind=='netdisk':return storage.list(folder)
    if storage.kind=='local':return storage.list(folder,strict=True)
    if storage.kind=='server': return storage.remote.list(folder)
    control=getattr(storage,'_unified_control',None)
    kw={'control':control} if control else {}
    rows = (browse.github(storage.cfg, folder, metadata=True, strict=True,**kw)
            if storage.kind == 'github' else browse.webdav(storage.cfg, folder, metadata=True, strict=True,**kw))
    return rows


def find_entry(storage, p):
    return next((e for e in children(storage,p.rpartition('/')[0]) if e['path']==p),None)


def tree(storage, root, strict_server=False, total_limit=float('inf')):
    e=find_entry(storage,root)
    if not e or not e['directory']: raise core.SyncError('源文件夹不存在，请刷新')
    dirs, files = [root], {}
    total=0
    for folder in dirs:
        entries=storage.remote.strict_list(folder) if strict_server and storage.kind=='server' else children(storage,folder)
        for e in entries:
            p=path(e['path'])
            if any(part.startswith('.ipsync-sync-workspace-') for part in p.split('/')):raise core.SyncError('目录包含内部回收数据，禁止递归操作')
            if p.rpartition('/')[0]!=folder: raise core.SyncError('目录返回非法路径')
            if storage.kind=='server' and len(dirs)+len(files)>=2000:raise core.SyncError('服务器目录超过2000项，请缩小范围')
            if e['directory']: dirs.append(p)
            else:
                raw, ver=storage.read(p)
                total+=len(raw)
                if total>total_limit: raise core.SyncError('WebDAV 文件夹超过下载大小上限')
                files[p]=(raw,ver)
    return dirs,files


def manifest(snapshot):
    dirs,files=snapshot
    return core.digest(json.dumps([sorted(dirs),[(p,core.digest(raw),ver) for p,(raw,ver) in sorted(files.items())]],ensure_ascii=False).encode())


def dav_content_manifest(snapshot):
    dirs,files=snapshot
    return 'dav-content:'+manifest((dirs,{p:(raw,None) for p,(raw,_) in files.items()}))


def dav_account(storage):
    return core.configured_secret(storage.cfg,'username','WEBDAV_USERNAME',required=False)


def same_scope(a,b):
    if a is b: return True
    if a.kind!=b.kind: return False
    if a.kind=='netdisk':return a.cfg['_profile_id']==b.cfg['_profile_id']
    if a.kind=='server': return all(a.cfg.get(k)==b.cfg.get(k) for k in ('protocol','host','port','username','root','share'))
    if a.kind=='github': return all(str(a.cfg.get(k,'')).lower()==str(b.cfg.get(k,'')).lower() for k in ('owner','repo')) and a.cfg.get('branch')==b.cfg.get('branch')
    return a.cfg.get('url','').rstrip('/')==b.cfg.get('url','').rstrip('/') and dav_account(a)==dav_account(b) and core.configured_secret(a.cfg,'password','WEBDAV_PASSWORD',required=False)==core.configured_secret(b.cfg,'password','WEBDAV_PASSWORD',required=False)


def dav_request(storage,method,p,**kwargs):
    c=storage.cfg
    return storage.client.session.request(method,core.source_url(c['url'],p)+'/',timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False,**kwargs)


def dav_strong_etag(value):
    return isinstance(value,str) and re.fullmatch(r'"[^"\r\n]*"',value) is not None

def dav_http_date(value):
    # Never send an arbitrary header value returned by a storage provider.
    from email.utils import parsedate_to_datetime,format_datetime
    from datetime import timezone
    if not isinstance(value,str) or len(value)>100:return None
    try:
        dt=parsedate_to_datetime(value)
        if dt.tzinfo is None:return None
        return format_datetime(dt.astimezone(timezone.utc),usegmt=True)
    except (TypeError,ValueError,OverflowError):return None

def dav_delete_entry(storage,p):
    """Read only the origin resource's metadata, not its parent or file body."""
    from urllib.parse import urlsplit,unquote,urljoin
    c=storage.cfg;url=core.source_url(c['url'],p);base=urlsplit(url)
    data=b'<D:propfind xmlns:D="DAV:"><D:prop><D:resourcetype/><D:getcontentlength/><D:getlastmodified/><D:getetag/></D:prop></D:propfind>'
    with storage.client.session.request('PROPFIND',url,headers={'Depth':'0','Content-Type':'application/xml; charset=utf-8','Cache-Control':'no-cache'},
            data=data,timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False,stream=True) as r:
        if r.status_code==404:return None
        if r.status_code in (400,405,501):
            # Older servers may support only directory listings.
            fallback=True
        elif r.status_code!=207:raise core.SyncError('WebDAV 文件属性读取失败 HTTP '+str(r.status_code))
        else:
            fallback=False;raw=bytearray()
            for chunk in r.iter_content(65536):
                raw.extend(chunk)
                if len(raw)>1024*1024:raise core.SyncError('WebDAV 文件属性响应过大')
    if fallback:return find_entry(storage,p)
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise core.SyncError('WebDAV 文件属性响应不安全')
    try:tree=ET.fromstring(raw)
    except ET.ParseError:raise core.SyncError('WebDAV 文件属性响应格式无效') from None
    ns='{DAV:}';responses=tree.findall(ns+'response')
    if tree.tag!=ns+'multistatus' or len(responses)!=1:raise core.SyncError('WebDAV 未返回唯一文件属性')
    res=responses[0];href=res.findtext(ns+'href')
    if not href:raise core.SyncError('WebDAV 文件属性缺少路径')
    target=urlsplit(urljoin(url,href))
    if target.scheme!=base.scheme or target.netloc.lower()!=base.netloc.lower() or target.query or target.fragment or unquote(target.path).rstrip('/')!=unquote(base.path).rstrip('/'):
        raise core.SyncError('WebDAV 文件属性与请求路径不匹配')
    if ' 404 ' in (res.findtext(ns+'status') or ''):return None
    props=[ps.find(ns+'prop') for ps in res.findall(ns+'propstat') if ' 200 ' in (ps.findtext(ns+'status') or '')]
    types=[prop.find(ns+'resourcetype') for prop in props if prop is not None and prop.find(ns+'resourcetype') is not None]
    if len(types)!=1:raise core.SyncError('WebDAV 无法确认文件类型或权限')
    kind=types[0]
    if len(kind) and (len(kind)!=1 or kind[0].tag!=ns+'collection'):raise core.SyncError('WebDAV 目标不是普通文件或文件夹')
    entry={'path':p,'directory':bool(len(kind))}
    for name,key in (('getcontentlength','size'),('getlastmodified','modified'),('getetag','etag')):
        values=[prop.findtext(ns+name) for prop in props if prop is not None and prop.find(ns+name) is not None]
        if len(values)>1:raise core.SyncError('WebDAV 文件属性重复')
        if values and values[0]:
            value=values[0]
            if key=='size':
                if value.isdigit() and len(value)<20:entry[key]=int(value)
            elif len(value)<=(100 if key=='modified' else 512):entry[key]=value
    return entry


def dav_manual_snapshot(storage,p,directory=False):
    """File manager only. Bind a confirmation to the path, account, type and attributes."""
    e=dav_delete_entry(storage,p)
    if not e or e['directory']!=directory:raise core.SyncError('源项目不存在或类型已改变，请刷新')
    attrs=[core.source_url(storage.cfg['url'],p),dav_account(storage),directory,e.get('size'),e.get('modified')]
    return {'version':'dav-manual:'+core.digest(json.dumps(attrs,ensure_ascii=False).encode()),
            'size':e.get('size'),'etag':None,'last_modified':None}


def dav_move(storage,p,target,directory,version):
    if target==p or target.startswith(p+'/'):raise core.SyncError('不能移动到自身或子目录')
    if dav_delete_entry(storage,target) is not None:raise core.SyncError('目标已存在，禁止覆盖')
    src=dav_manual_snapshot(storage,p,directory)
    if src['version']!=version:raise core.SyncError('源项目已变化，请刷新')
    cfg=storage.cfg
    headers={'Destination':core.source_url(cfg['url'],target),'Overwrite':'F'}
    with storage.client.session.request('MOVE',core.source_url(cfg['url'],p),headers=headers,timeout=cfg['timeout'],
            verify=cfg['verify_ssl'],allow_redirects=False,stream=True) as r:
        status=r.status_code
        hint=webdav_read.delete_error_hint(webdav_read.bounded_body(r)) if status>=400 else None
    old=dav_delete_entry(storage,p);new=dav_delete_entry(storage,target)
    if old is not None and new is None:
        from file_workspace import DavMoveRejected
        reason={403:'请检查 WebDAV 管理、移动及重命名权限',405:'服务端不支持 MOVE',409:'目标父目录不存在或路径冲突',412:'目标冲突或服务端条件检查失败',423:'文件被锁定',501:'服务端不支持 MOVE'}.get(status,'请检查 AList 驱动、移动及重命名权限')
        raise DavMoveRejected('WebDAV 移动失败 HTTP '+str(status)+'，原项目仍在。'+(hint.replace('删除权限','移动权限') if hint else reason))
    if old is not None or not new or new['directory']!=directory or (not directory and src['size'] is not None and src['size']!=new.get('size')):
        raise core.SyncError('WebDAV 移动结果不明确，请刷新检查源和目标位置')
    if status not in (200,201,204):raise core.SyncError('WebDAV 移动返回 HTTP '+str(status)+'，请核对源和目标位置')
    return {'ok':True,'native':True}


def dav_delete_metadata_snapshot(storage,p):
    """Fast manual plan: strong origin ETag or explicitly accepted metadata.

    Without a usable size and validator/date, retain full content verification.
    A weak/no ETag cannot establish content identity; the caller must explicitly
    accept that limitation independently from legacy compatibility confirmation.
    """
    e=dav_delete_entry(storage,p)
    if not e or e['directory']:raise core.SyncError('文件不存在或已变为目录，请刷新并重新确认')
    size=e.get('size');tag=e.get('etag');modified=e.get('modified')
    etag=tag if dav_strong_etag(tag) else None
    last_modified=dav_http_date(modified)
    if type(size) is not int or size<0 or not (etag or last_modified):return None
    token=core.digest(json.dumps([core.source_url(storage.cfg['url'],p),dav_account(storage),size,tag,modified],ensure_ascii=False,sort_keys=True).encode())
    return {'version':'dav-delete-meta:'+token,'size':size,'etag':etag,'last_modified':last_modified}


def dav_delete_snapshot(storage,p):
    """Version token for an explicitly confirmed, ordinary-file deletion.

    Check resource type and metadata before/after streaming its content. Unlike
    editor operations, the manual delete path does not buffer the whole file.
    A validator from a redirected CDN response must never guard an origin DELETE.
    """
    def metadata():
        e=find_entry(storage,p)
        if not e or e['directory']:raise core.SyncError('文件不存在或已变为目录，请刷新并重新确认')
        return {key:e.get(key) for key in ('size','modified','etag')}
    before=metadata()
    c=storage.cfg;url=core.source_url(c['url'],p)
    headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'}
    opts=dict(headers=headers,timeout=c['timeout'],verify=c['verify_ssl'])
    h=hashlib.sha256();n=0;tag=None;modified=None
    def consume(response):
        nonlocal n
        if response.status_code!=200:raise core.SyncError('WebDAV 文件读取失败 HTTP '+str(response.status_code))
        for chunk in response.iter_content(256*1024):
            h.update(chunk);n+=len(chunk)
            if n>getattr(storage,'max_bytes',float('inf')):raise core.SyncError('文件超过大小上限')
    with storage.client.session.get(url,**opts,allow_redirects=False,stream=True) as r:
        redirected=r.status_code in webdav_read.REDIRECTS
        if not redirected:
            tag=r.headers.get('ETag');modified=r.headers.get('Last-Modified');consume(r)
    if redirected:
        with webdav_read.open_read(storage.client.session,url,**opts) as r:consume(r)
    after=metadata()
    if before!=after or type(after['size']) is int and n!=after['size']:
        raise core.SyncError('文件在检查期间发生变化，请刷新并重新确认')
    # PROPFIND getetag describes the origin resource. Only use it if the
    # direct GET provides no tag (e.g. a download redirect).
    validator=tag if tag is not None else after['etag']
    etag=validator if dav_strong_etag(validator) else None
    last_modified=dav_http_date(modified) or dav_http_date(after['modified'])
    token=core.digest(json.dumps([url,dav_account(storage),h.hexdigest(),n,after,tag,modified],ensure_ascii=False,sort_keys=True).encode())
    return {'version':'dav-delete:'+token,'size':n,'etag':etag,'last_modified':last_modified}

def dav_delete_file(storage,p,obj):
    """Manual deletion only; never relax conditional writes, moves or recursion."""
    if obj.get('confirm') is not True or obj.get('directory') is True:
        raise core.SyncError('请确认普通文件的删除操作')
    manual=str(obj.get('version','')).startswith('dav-manual:')
    metadata_only=str(obj.get('version','')).startswith('dav-delete-meta:')
    read_snapshot=dav_manual_snapshot if manual else dav_delete_metadata_snapshot if metadata_only else dav_delete_snapshot
    snapshot=read_snapshot(storage,p)
    if not snapshot or snapshot['version']!=obj.get('version'):
        raise core.SyncError('文件已变化，请刷新并重新确认')
    headers={}
    if snapshot['etag']:
        headers['If-Match']=snapshot['etag']
    elif not manual:
        if obj.get('allow_compat_delete') is not True:
            raise core.SyncError('WebDAV 未提供强 ETag，请确认兼容删除（仅在没有其他客户端同时修改时使用）')
        if metadata_only and obj.get('allow_fast_compat_delete') is not True:
            raise core.SyncError('缺少强 ETag，请明确确认快速兼容删除（仅复核大小、时间和可用 ETag）')
        # Best-effort concurrency protection; some providers ignore this
        # conditional header, hence explicit opt-in and a version recheck.
        if snapshot['last_modified']:headers['If-Unmodified-Since']=snapshot['last_modified']
    c=storage.cfg
    def recheck():
        live=read_snapshot(storage,p)
        if not live or live['version']!=snapshot['version']:
            raise core.SyncError('文件已变化，请刷新并重新确认')
    def remove(request_headers):
        with storage.client.session.request('DELETE',core.source_url(c['url'],p),headers=request_headers,timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False,stream=True) as r:
            status=r.status_code
            raw=webdav_read.bounded_body(r) if status==500 else b''
            hint=webdav_read.delete_error_hint(raw) if raw else None
            code=webdav_read.delete_error_code(raw) if raw else None
        return status,hint,code
    def absent():
        return (dav_delete_entry(storage,p) if metadata_only or manual else find_entry(storage,p)) is None
    def confirmed():
        if not absent():raise core.SyncError('WebDAV 文件删除结果未确认，文件仍存在，请刷新检查')
        return {'ok':True}
    if obj.get('allow_unlock_delete') is True:
        if not manual or snapshot['size']!=0:
            raise core.SyncError('仅允许确认后解除当前空文件的独占写锁')
        token,reason=webdav_read.dav_delete_lock_info(storage.client.session,c,p)
        supplied=obj.get('unlock_version')
        if not token or not isinstance(supplied,str) or supplied!=core.digest((snapshot['version']+'\0'+token).encode()):
            raise core.SyncError('写锁已变化，请刷新后重新确认；未解除任何锁')
        recheck()
        webdav_read.dav_unlock_confirmed_file(storage.client.session,c,p,token)
        # RFC 2518 lock-null resources disappear when unlocked. In that
        # case there is no remaining object to DELETE.
        if absent():return {'ok':True}
        recheck() # a remaining resource must still match the confirmed one
    status,hint,provider_code=remove(headers)
    native_reason=None
    if status in (200,204):return confirmed()
    if manual and status in (405,423):
        if absent():return {'ok':True}
        # A new LOCK can leave a lock-null placeholder (RFC2518 DELETE
        # responds 405). Offer a separately confirmed target-specific UNLOCK.
        if manual and snapshot['size']==0 and obj.get('allow_unlock_delete') is not True:
            token,reason=webdav_read.dav_delete_lock_info(storage.client.session,c,p)
            if token:raise core.SyncError(f'WebDAV HTTP {status}；空文件存在单独写锁，请确认解除该文件写锁后删除')
        else:reason='未确认可单独解除的空文件写锁'
        methods=webdav_read.dav_delete_methods(storage.client.session,c,p)
        raise core.SyncError(f'WebDAV 文件删除失败 HTTP {status}；{reason}；{methods}，请检查 NAS 共享目录的删除权限或服务端限制')
    if status==500:
        # A cloud driver may commit the delete before the DAV wrapper fails.
        if absent():return {'ok':True}
        if not hint and (not snapshot['etag'] or obj.get('allow_native_delete') is True) and (not manual or (type(snapshot['size']) is int and obj.get('allow_native_delete') is True)):
            # Use the same-account AList/OpenList API only after an ambiguous
            # 500. A strong ETag normally stays conditional; a separately
            # acknowledged native fallback still rechecks the confirmed DAV
            # version immediately before the one mutation, but is not atomic.
            # Never fall back after a denial, lock, or precondition failure.
            try:
                native=webdav_read.alist_delete_file(c,p,snapshot['size'],recheck)
            except core.SyncError as exc:
                if absent():return {'ok':True}
                raise core.SyncError('WebDAV HTTP 500；'+str(exc)) from None
            if native:return confirmed()
            native_reason=getattr(native,'reason',None) or '未识别到可安全使用的 AList/OpenList 原生接口'
            if not snapshot['etag'] and 'If-Unmodified-Since' in headers:
                # Some DAV implementations cannot handle date preconditions.
                # Revalidate the confirmed version, then retry at most once.
                recheck()
                status,hint,retry_code=remove({})
                provider_code=retry_code or provider_code
                if status in (200,204):return confirmed()
                if status==500 and absent():return {'ok':True}
        if status==500:
            if not hint and snapshot['etag'] and obj.get('allow_native_delete') is not True:
                native_reason='为保持版本保护，未获确认切换原生删除接口'
            details=[hint or '服务端内部错误',provider_code,('原生删除未执行：'+native_reason) if native_reason else None,'请检查 AList/WebDAV 服务端日志；未确认删除']
            raise core.SyncError('WebDAV 文件删除失败 HTTP 500：'+'；'.join(x for x in details if x))
    raise core.SyncError('WebDAV 文件删除失败 HTTP '+str(status)+'，请检查删除权限、锁定或文件变化后重试')

def remove_dav_tree(storage,p,snapshot,allow_unlocked=False,*,verify_locked=None):
    # A LOCK on a missing URL can create a placeholder. Check the parent
    # listing and require existence atomically on the server (RFC 4918).
    entry=find_entry(storage,p)
    if not entry or not entry['directory']:
        raise core.SyncError('源文件夹已不存在或类型变化，未申请写锁')
    payload=b'<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:exclusive/></D:lockscope><D:locktype><D:write/></D:locktype></D:lockinfo>'
    token=None
    try:
        with dav_request(storage,'LOCK',p,headers={'Depth':'infinity','Timeout':'Second-600','Content-Type':'application/xml','If-Match':'*'},data=payload) as r:
            status=r.status_code
            if status in (200,201):
                token=webdav_read._normal_lock_token(r.headers.get('Lock-Token',''))
            if allow_unlocked and status in (405,501):
                if manifest(tree(storage,p))!=manifest(snapshot):raise core.SyncError('源目录已变化，请刷新并重新确认')
                with dav_request(storage,'DELETE',p) as deleted:
                    if deleted.status_code not in (200,204):raise core.SyncError('WebDAV 目录删除未完全确认 HTTP '+str(deleted.status_code)+'，请刷新检查')
                if find_entry(storage,p):raise core.SyncError('源目录仍存在，请刷新检查')
                return
            # A nonconforming server may ignore If-Match:* and return 201.
            # Never DELETE a newly created lock-null resource; release only
            # the token issued by this response in finally.
            if status==201:
                raise core.SyncError('WebDAV LOCK 返回 HTTP 201，目标可能已不存在并产生占位；未执行删除，请刷新核对')
            if status in (404,412):
                raise core.SyncError('WebDAV 源目录已不存在或存在条件不满足，未执行删除')
            if status!=200 or not token:
                raise core.SyncError('WebDAV 未返回有效安全目录锁，请手动核对并删除源目录')
            lock_info=r.content
        try:
            if len(lock_info)>65536 or b'<!DOCTYPE' in lock_info.upper() or b'<!ENTITY' in lock_info.upper(): raise ValueError()
            locks=ET.fromstring(lock_info).findall('.//{DAV:}activelock')
            if not any(x.findtext('{DAV:}depth','').lower()=='infinity' and x.find('{DAV:}lockscope/{DAV:}exclusive') is not None and webdav_read._normal_lock_token(x.findtext('{DAV:}locktoken/{DAV:}href'))==token for x in locks): raise ValueError()
        except (ValueError,ET.ParseError): raise core.SyncError('WebDAV 未确认递归独占锁，保留源目录') from None
        if verify_locked is not None:verify_locked()
        elif manifest(tree(storage,p))!=manifest(snapshot): raise core.SyncError('源目录在传输期间发生变化')
        with dav_request(storage,'DELETE',p,headers={'If':'('+token+')'}) as r:
            if r.status_code not in (200,204): raise core.SyncError('目录删除未确认 HTTP '+str(r.status_code))
        if find_entry(storage,p): raise core.SyncError('源目录仍存在')
    finally:
        if token:
            try:
                with dav_request(storage,'UNLOCK',p,headers={'Lock-Token':token}) as response:
                    if response.status_code not in (200,204,404):
                        core.LOG.warning('WebDAV 目录锁解除未确认 HTTP %s，请检查服务端锁状态',response.status_code)
            except Exception:
                core.LOG.warning('WebDAV 目录锁解除请求失败，请检查服务端锁状态')



def server_snapshot(remote,p,directory):
    # Only metadata is retained; data is streamed separately, one file at a time.
    if not directory:return [('',False,remote.entry_token(p))]
    rows=[('',True,remote.directory_token(p))]
    for rel,is_dir,_ in rows:
        if not is_dir:continue
        folder=p+('/'+rel if rel else '')
        for e in sorted(remote.strict_list(folder),key=lambda x:x['name']):
            q=path(e['path'])
            if any(part.startswith('.ipsync-sync-workspace-') for part in q.split('/')):raise core.SyncError('目录包含内部回收数据，禁止递归操作')
            if q.rpartition('/')[0]!=folder:raise core.SyncError('目录返回非法路径')
            d=e['directory'];rows.append((q[len(p)+1:],d,remote.entry_token(q,d)))
    return rows

def server_manifest(rows):
    return 'stream:'+core.digest(json.dumps(sorted(rows),ensure_ascii=False).encode())

def server_stage(p,kind):
    parent=p.rpartition('/')[0]
    return (parent+'/' if parent else '')+'ipsync-'+kind+'-'+secrets.token_hex(12)

def server_copy_file(source,destination,p,q,token,options=None):
    a,b=source.remote,destination.remote
    if b.sftp or getattr(b,'smb',False):
        import unified_stream as stream
        def guard():
            if a.entry_token(p)!=token:raise core.SyncError('源文件在读取期间发生变化')
            b.protect_namespace(q)
        guard()
        stream.workspace_put(source,p,destination,job={'sync_options':options if options is not None else {'resume':False},'_guard':guard},stop=lambda:False)
        guard();return
    source,destination=a,b
    if source.entry_token(p)!=token:raise core.SyncError('源文件已变化')
    expected=hashlib.sha256()
    with tempfile.TemporaryFile() as spool:
        def add(chunk):expected.update(chunk);spool.write(chunk)
        source.stream_read(p,add)
        if source.entry_token(p)!=token:raise core.SyncError('源文件在读取期间发生变化')
        spool.seek(0);destination.stream_create(q,spool)
    actual=hashlib.sha256();destination.stream_read(q,actual.update)
    if expected.digest()!=actual.digest():raise core.SyncError('目标文件内容校验失败')

def server_transfer(source,destination,obj,directory):
    p,target=path(obj.get('path','')),path(obj.get('target',''))
    action=obj.get('action');a,b=source.remote,destination.remote
    if action not in ('copy','move') or obj.get('confirm') is not True:raise core.SyncError('请确认文件操作')
    b.protect_namespace(target)
    if action=='move':a.protect_namespace(p)
    if all(source.cfg.get(k)==destination.cfg.get(k) for k in ('host','port','username')):
        aa=a.physical_path(p);bb=b.physical_path(target)
        if aa==bb or bb.startswith(aa.rstrip('/')+'/'):raise core.SyncError('不能传输到自身或子目录')
    version=obj.get('version')
    if action=='move' and same_scope(source,destination) and a.same_share(p,target):
        current=a.entry_token(p,directory) if isinstance(version,str) and version.startswith('native:') else server_manifest(server_snapshot(a,p,directory))
        if current!=version:raise core.SyncError('源路径已变化，请刷新并重新确认')
        a.rename_entry(p,target,directory)
        return {'ok':True,'native':True}
    rows=server_snapshot(a,p,directory)
    if isinstance(version,str) and version.startswith('native:'):
        # The single logical NAS scope may span different SMB trees. A native
        # token binds the chosen source; copy into a destination-local stage
        # and retain a recoverable source sibling only after verification.
        if a.entry_token(p,directory)!=version:raise core.SyncError('源路径已变化，请刷新并重新确认')
    elif server_manifest(rows)!=version:raise core.SyncError('源路径已变化，请刷新并重新确认')
    b.verify(target.rpartition('/')[0],directory=True)
    if b.occupied(target):raise core.SyncError('目标已存在，不允许覆盖')
    stage=server_stage(target,'copy-temp')
    def join(root,rel):return root+('/'+rel if rel else '')
    options={'resume':False}
    try:
        for rel,d,token in rows:
            q=join(stage,rel)
            if d:b.mkdir(q)
            else:server_copy_file(source,destination,join(p,rel),q,token,options)
        if server_snapshot(a,p,directory)!=rows:raise core.SyncError('源路径在复制期间发生变化')
        if {(r,d) for r,d,_ in server_snapshot(b,stage,directory)}!={(r,d) for r,d,_ in rows}:raise core.SyncError('目标目录结构校验失败')
        # Publish only after every copied file and directory has been verified.
        b.rename_entry(stage,target,directory)
    except Exception as exc:
        raise core.SyncError('复制未完成，源数据未删除；请检查目标及临时路径 /'+stage+'：'+core.safe_error(exc)) from None
    if action=='move':
        try:
            if server_snapshot(a,p,directory)!=rows:raise core.SyncError('源路径在传输期间发生变化')
            backup=server_stage(p,'move-backup');a.rename_entry(p,backup,directory)
            return {'ok':True,'recovery_path':backup}
        except Exception as exc:raise core.SyncError('目标已复制，源路径移动未确认：'+core.safe_error(exc)) from None
    return {'ok':True,'files':sum(not d for _,d,_ in rows)}

def delete_tree(storage,p,obj):
    if obj.get('confirm') is not True:raise core.SyncError('请确认递归删除')
    if storage.kind=='webdav' and str(obj.get('version','')).startswith('dav-tree:'):
        import file_workspace as ws
        def check():
            if 'dav-tree:'+ws.fingerprint(ws.dav_manual_rows(storage,p,True))!=obj['version']:raise core.SyncError('源目录已变化，请重新确认')
        check()
        remove_dav_tree(storage,p,None,verify_locked=check)
        return {'ok':True}
    if storage.kind=='server':
        a=storage.remote;a.protect_namespace(p);rows=server_snapshot(a,p,True)
        if server_manifest(rows)!=obj.get('version'):raise core.SyncError('源目录已变化，请刷新并重新确认')
        if a.ftp:
            # FTP has no transactional directory rename/delete. Renaming the
            # entire tree before removal can strand it as ipsync-delete-temp
            # when MLSD metadata changes or the server refuses a child deletion.
            # Verify the confirmed manifest and delete exact entries in place.
            identities={}
            for rel,d,token in rows:
                if not d:continue
                q=p+('/'+rel if rel else '')
                facts=a.ftp_facts(q,True)
                if a.facts_token(facts)!=token:raise core.SyncError('源目录已变化，请重新确认')
                identities[q]=facts.get('unique')
            count=0
            try:
                for rel,d,token in reversed(rows):
                    q=p+('/'+rel if rel else '')
                    if d:
                        now=a.ftp_facts(q,True)
                        if identities[q] and now.get('unique')!=identities[q]:raise core.SyncError('目录已被替换，停止删除')
                        # remove_entry checks that RMD targets an actually empty directory.
                    elif a.entry_token(q)!=token:raise core.SyncError('文件已变化，停止删除')
                    a.remove_entry(q,d);count+=1
            except Exception as exc:
                raise core.SyncError('已删除 '+str(count)+' 项，剩余项目保留在原目录 /'+p+'；'+core.safe_error(exc)) from None
            return {'ok':True,'deleted':count}
        backup=server_stage(p,'delete-temp')
        a.rename_directory(p,backup)
        count=0
        try:
            # Revalidate after rename; do not delete newly added or changed entries.
            if server_snapshot(a,backup,True)!=rows:raise core.SyncError('目录在删除前发生变化')
            for rel,d,token in reversed(rows):
                q=backup+('/'+rel if rel else '')
                if not d and a.entry_token(q)!=token:raise core.SyncError('文件在删除期间发生变化')
                a.remove_entry(q,d);count+=1
        except Exception as exc:raise core.SyncError('已删除 '+str(count)+' 项，剩余数据位于 /'+backup+'；'+core.safe_error(exc)) from None
        return {'ok':True,'deleted':count}
    snapshot=tree(storage,p)
    if manifest(snapshot)!=obj.get('version'):raise core.SyncError('源目录已变化，请刷新并重新确认')
    if storage.kind=='webdav':
        remove_dav_tree(storage,p,snapshot,allow_unlocked=obj.get('allow_unlocked_delete') is True)
        return {'ok':True}
    count=0
    try:
        for q,(raw,ver) in snapshot[1].items():
            if not ver or storage.read(q)!=(raw,ver):raise core.SyncError('源文件已变化')
            storage.apply(q,None,ver,delete=True);count+=1
        if find_entry(storage,p):raise core.SyncError('目录仍有文件')
    except Exception as exc:raise core.SyncError('已删除 '+str(count)+' 个文件，剩余文件保留；'+core.safe_error(exc)) from None
    return {'ok':True,'deleted':count}


def transfer_tree(source,destination,obj):
    p,target=path(obj.get('path','')),path(obj.get('target',''))
    action=obj.get('action')
    if action not in ('copy','move') or obj.get('confirm') is not True: raise core.SyncError('请确认文件夹操作')
    if destination.kind=='server':destination.remote.protect_namespace(target)
    if source.kind=='server' and action=='move':source.remote.protect_namespace(p)
    if same_scope(source,destination) and (target==p or target.startswith(p+'/')): raise core.SyncError('不能传输到自身或子目录')
    # Also reject overlapping WebDAV roots even when configured as different profiles.
    if source.kind==destination.kind=='webdav' and hasattr(source,'cfg') and hasattr(destination,'cfg') and dav_account(source)==dav_account(destination):
        a=core.source_url(source.cfg['url'],p).rstrip('/');b=core.source_url(destination.cfg['url'],target).rstrip('/')
        if b==a or b.startswith(a+'/'): raise core.SyncError('不能传输到自身或子目录')
    if source.kind==destination.kind=='server' and all(source.cfg.get(k)==destination.cfg.get(k) for k in ('host','port','username')):
        import posixpath
        a=source.remote.physical_path(p); b=destination.remote.physical_path(target)
        if b==a or b.startswith(a.rstrip('/')+'/'): raise core.SyncError('不能传输到自身或子目录')
    if source.kind==destination.kind=='server' and str(obj.get('version','')).startswith(('native:','stream:')):
        return server_transfer(source,destination,obj,True)
    if action=='move' and source.kind=='server' and same_scope(source,destination) and source.remote.same_share(p,target):
        version=obj.get('version')
        if isinstance(version,str) and version.startswith('native:'):
            current=source.remote.directory_token(p)
        else:current=manifest(tree(source,p))
        if current!=version:raise core.SyncError('源文件夹已变化，请刷新并重新确认')
        source.remote.rename_directory(p,target)
        return {'ok':True,'native':True}
    if action=='move' and source.kind=='webdav' and same_scope(source,destination) and str(obj.get('version','')).startswith('dav-manual:'):
        import file_workspace as ws
        ws.dav_manual_rows(source,p,True)  # Reject nested recycle data.
        return dav_move(source,p,target,True,obj['version'])
    server_move=action=='move' and source.kind=='server'
    snapshot=tree(source,p,strict_server=source.kind=='server');dirs,files=snapshot
    content_only=action=='move' and source.kind=='webdav' and str(obj.get('version','')).startswith('dav-content:')
    signature=dav_content_manifest if content_only else manifest
    if signature(snapshot)!=obj.get('version'): raise core.SyncError('源文件夹已变化，请刷新并重新确认')
    if find_entry(destination,target): raise core.SyncError('目标已存在，不允许覆盖')
    # Native same-space WebDAV MOVE renames the collection without re-uploading.
    # Overwrite:F is mandatory; verify both sides after the server operation.
    if action=='move' and source.kind=='webdav' and same_scope(source,destination):
        if signature(tree(source,p))!=signature(snapshot): raise core.SyncError('源文件夹已变化')
        url=core.source_url(destination.cfg['url'],target)+'/'
        with dav_request(source,'MOVE',p,headers={'Destination':url,'Overwrite':'F'}) as r:
            if r.status_code not in (201,204): raise core.SyncError('WebDAV 目录移动未确认 HTTP '+str(r.status_code)+'，请刷新源和目标')
        dd,ff=tree(destination,target)
        if find_entry(source,p) or set(dd)!={target+q[len(p):] for q in dirs} or {q:raw for q,(raw,_) in ff.items()}!={target+q[len(p):]:raw for q,(raw,_) in files.items()}:
            raise core.SyncError('目录移动后校验不一致，请检查源和目标')
        return {'ok':True,'files':len(files)}
    for raw,ver in files.values():
        destination.bounded(raw)
        if action=='move' and source.kind=='github' and not ver: raise core.SyncError('源文件缺少版本标识')
    def dest(q):return target+q[len(p):]
    try:
        for folder in dirs:
            if destination.kind in ('webdav','server'): operate(destination,{'action':'mkdir','path':dest(folder),'confirm':True})
            elif not any(q.rpartition('/')[0]==folder for q in [*dirs,*files]):
                create(destination,dest(folder)+'/.gitkeep',b'')
        for q,(raw,ver) in files.items(): create(destination,dest(q),raw)
        # Verify all bytes and directory membership before deleting anything.
        dd,ff=tree(destination,target)
        expected={dest(q):raw for q,(raw,_) in files.items()}
        if destination.kind=='github':
            for folder in dirs:
                if not any(q.rpartition('/')[0]==folder for q in [*dirs,*files]): expected[dest(folder)+'/.gitkeep']=b''
        if set(dd)!=set(map(dest,dirs)) or {q:raw for q,(raw,_) in ff.items()}!=expected:
            raise core.SyncError('目标文件夹完整性校验失败')
    except Exception as exc:
        raise core.SyncError('文件夹复制未完成，源目录未删除；目标可能有部分文件：'+core.safe_error(exc)) from None
    if action=='move':
        try:
            if signature(tree(source,p,strict_server=server_move))!=signature(snapshot): raise core.SyncError('源目录已变化')
            check_dirs,check_files=tree(destination,target)
            if set(check_dirs)!=set(dd) or {q:raw for q,(raw,_) in check_files.items()}!=expected: raise core.SyncError('目标目录在传输期间发生变化')
            if server_move:
                # Cross-storage moves cannot be atomic. Keep a recoverable source directory rather
                # than recursively deleting data that another server process might still be writing.
                parent=p.rpartition('/')[0];backup=(parent+'/' if parent else '')+'ipsync-move-backup-'+secrets.token_hex(8)
                source.remote.rename_directory(p,backup)
                return {'ok':True,'files':len(files),'recovery_path':backup}
            if source.kind=='webdav':
                def verify_locked():
                    if signature(tree(source,p))!=signature(snapshot):raise core.SyncError('源目录在传输期间发生变化')
                remove_dav_tree(source,p,snapshot,verify_locked=verify_locked)
            else:
                for q,(raw,ver) in files.items():
                    if source.read(q)!=(raw,ver): raise core.SyncError('源文件已变化')
                    source.apply(q,None,ver,delete=True)
                if find_entry(source,p): raise core.SyncError('源目录仍有文件，请检查')
        except Exception as exc:
            raise core.SyncError('目标已完整复制，源目录清理未完成，请刷新核对；'+core.safe_error(exc)) from None
    return {'ok':True,'files':len(files)}


class DownloadPayload:
    """A completed download on disk; HTTP owns and closes the temporary file."""
    def __init__(self):
        self.file=tempfile.TemporaryFile()
        self.size=0
    def finish(self):
        self.size=self.file.tell();self.file.seek(0);return self
    def close(self):self.file.close()


@contextlib.contextmanager
def direct_file_download(console,obj,expected_seal):
    """Stream ordinary local/SFTP files while their source handle stays open."""
    import file_workspace as ws
    ep=ws.scope(obj)
    if obj.get('action')!='download' or obj.get('directory') is True or ep['service'] not in ('local','server'):
        yield None;return
    cfg=ws.configuration(console,ep)
    if ws.fingerprint(cfg)!=expected_seal:raise core.SyncError('存储配置已变化，请重新发起下载')
    if ep['service']=='server' and cfg.get('protocol') not in ('sftp','smb'):
        yield None;return
    p=ws.path(obj.get('path',''))
    with (ws.adapter(console,ep) if ep['service']=='local' else ManagedStorage('server',cfg,console.data,max_bytes=float('inf'))) as storage:
        storage._workspace_data=console.data;ws.guarded_path(storage,p)
        if ep['service']=='local':
            loc=storage.locate(p)
            if not loc.is_file():raise core.SyncError('下载目标不是普通文件')
            file=loc.open('rb')
        else:
            remote=storage.remote;remote.verify(p);file=remote.conn.open(remote.absolute(p),'rb')
        with file:
            info=os.fstat(file.fileno()) if ep['service']=='local' else remote.conn.lstat(remote.absolute(p)) if getattr(remote,'smb',False) else file.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_size<0:raise core.SyncError('下载目标不是普通文件')
            from types import SimpleNamespace
            identity=None
            if ep['service']=='local':
                identity=ws.fingerprint([info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns])
            yield SimpleNamespace(file=file,size=info.st_size,identity=identity),p.rsplit('/',1)[-1]


def stream_file(storage,p,write,limit=float('inf')):
    total=0
    def add(chunk):
        nonlocal total
        total+=len(chunk)
        if total>limit:raise core.SyncError('文件超过配置的下载大小上限')
        write(chunk)
    if storage.kind=='netdisk':return storage.stream_read(p,write,limit)
    if storage.kind=='local':
        with storage.locate(p).open('rb') as f:
            while chunk:=f.read(1024*1024):add(chunk)
    elif storage.kind=='server':
        storage.remote.stream_read(p,add)
    elif storage.kind=='webdav':
        c=storage.cfg
        with webdav_read.open_read(storage.client.session,core.source_url(c['url'],p),headers={'Accept-Encoding':'identity','Cache-Control':'no-cache'},timeout=c['timeout'],verify=c['verify_ssl']) as r:
            if r.status_code!=200:raise core.SyncError(f'WebDAV 文件读取失败 HTTP {r.status_code}')
            for chunk in r.iter_content(128*1024):add(chunk)
    else:
        raw,_=storage.read(p);add(raw)
    return total


IMAGE_PREVIEW_LIMIT=64*1024*1024
IMAGE_PREVIEW_TYPES={'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.gif':'image/gif','.webp':'image/webp','.bmp':'image/bmp','.ico':'image/x-icon','.avif':'image/avif'}

def image_preview_type(p,head):
    ext=Path(p).suffix.lower()
    valid={
        '.jpg':head.startswith(b'\xff\xd8\xff'),
        '.jpeg':head.startswith(b'\xff\xd8\xff'),
        '.png':head.startswith(b'\x89PNG\r\n\x1a\n'),
        '.gif':head[:6] in (b'GIF87a',b'GIF89a'),
        '.webp':head[:4]==b'RIFF' and head[8:12]==b'WEBP',
        '.bmp':head.startswith(b'BM'),
        '.ico':head.startswith(b'\x00\x00\x01\x00'),
        '.avif':head[4:8]==b'ftyp' and (head[8:12] in (b'avif',b'avis') or any(head[i:i+4] in (b'avif',b'avis') for i in range(16,min(len(head),int.from_bytes(head[:4],'big')),4))),
    }
    if ext not in IMAGE_PREVIEW_TYPES or not valid.get(ext):raise core.SyncError('文件不是有效的受支持图片格式')
    return IMAGE_PREVIEW_TYPES[ext]

def direct_media_url(console,obj):
    import file_workspace as ws
    import media_preview
    ep=ws.scope(obj);p=ws.path(obj.get('path',''));ext=Path(p).suffix.lower()
    if ep['service'] not in ('webdav','netdisk') or obj.get('directory') is True:return {'url':None}
    if ext not in IMAGE_PREVIEW_TYPES and ext.lstrip('.') not in media_preview.TYPES:raise core.SyncError('不支持此媒体格式')
    cfg=ws.configuration(console,ep)
    mode=obj.get('mode','direct')
    if mode not in ('direct','openlist'):raise core.SyncError('无效媒体线路')
    if ep['service']=='netdisk':
        if mode!='direct':return {'url':None,'reason':'原生网盘不是 OpenList 连接'}
        from netdisk_storage import revision
        try:
            with manual_storage(console,'netdisk',cfg,max_bytes=float('inf')) as storage:
                row=storage.entry(p)
                if not row or row['directory'] or (obj.get('item_id') is not None and row.get('id')!=obj['item_id']):
                    return {'url':None,'reason':'网盘项目已变化，请刷新'}
                direct=storage.client.browser_download_url(row)
            if revision(ws.configuration(console,ep))!=revision(cfg):return {'url':None,'reason':'存储连接已变化，请刷新'}
            return {'url':direct} if direct else {'url':None,'reason':'服务商未提供不需要账户凭据的浏览器直链'}
        except core.SyncError as exc:
            return {'url':None,'reason':core.safe_error(exc)}
        except Exception:return {'url':None,'reason':'无法获取可由浏览器直接访问的网盘链接'}
    try:
        if mode=='openlist':direct=webdav_read.openlist_proxy_url(cfg,p)
        else:
            with ManagedStorage('webdav',cfg,console.data,max_bytes=IMAGE_PREVIEW_LIMIT) as storage:
                direct=webdav_read.discover_direct(storage.client.session,core.source_url(cfg['url'],p),min(cfg['timeout'],10),cfg['verify_ssl'])
    except Exception:return {'url':None}
    if ws.configuration(console,ep)!=cfg:return {'url':None}
    return {'url':direct}

def image_preview(console,obj):
    import file_workspace as ws
    ep=ws.scope(obj);p=ws.path(obj.get('path',''))
    if obj.get('directory') is True or Path(p).suffix.lower() not in IMAGE_PREVIEW_TYPES:raise core.SyncError('不支持此图片格式')
    limit=min(IMAGE_PREVIEW_LIMIT,8*1024*1024) if obj.get('thumbnail') is True else IMAGE_PREVIEW_LIMIT
    cfg=ws.configuration(console,ep)
    adapter=ws.adapter(console,ep) if ep['service']=='local' else manual_storage(console,ep['service'],cfg,max_bytes=limit,reading=True)
    with adapter as storage:
        storage._workspace_data=console.data;ws.guarded_path(storage,p)
        result=download_payload(storage,p,False,limit,item_id=obj.get('item_id'))
        try:
            if ep['service']=='netdisk':
                from netdisk_storage import revision
                if revision(ws.configuration(console,ep))!=revision(cfg):raise core.SyncError('存储连接已变化，请重新打开图片')
            kind=image_preview_type(p,result.file.read(256));result.file.seek(0)
            return result,kind
        except BaseException:
            result.close();raise

def download_payload(storage,p,directory=False,limit=float('inf'),*,item_id=None):
    result=DownloadPayload()
    try:
        if not directory:
            if storage.kind=='netdisk' and item_id is not None:
                storage.stream_read(p,result.file.write,limit,item_id=item_id)
            else:stream_file(storage,p,result.file.write,limit)
        else:
            entry=find_entry(storage,p)
            if not entry or not entry['directory']:raise core.SyncError('文件夹不存在')
            prefix=p.rpartition('/')[0];offset=len(prefix)+1 if prefix else 0
            todo=[p];seen={p};total=0
            with zipfile.ZipFile(result.file,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as z:
                for folder in todo:
                    z.writestr(folder[offset:]+'/',b'')
                    for e in children(storage,folder):
                        q=path(e['path'])
                        if any(part.startswith('.ipsync-sync-workspace-') for part in q.split('/')):continue
                        if q.rpartition('/')[0]!=folder or q in seen:raise core.SyncError('目录路径重复或无效')
                        seen.add(q)
                        if e['directory']:todo.append(q)
                        else:
                            with z.open(q[offset:],'w',force_zip64=True) as out:
                                total+=stream_file(storage,q,out.write,limit-total)
        return result.finish()
    except BaseException:
        result.close();raise


def directory_download(storage,p):
    limit=core.webdav_download_limit(storage.cfg) if storage.kind=='webdav' else float('inf')
    storage.max_bytes=min(storage.max_bytes,limit)
    dirs,files=tree(storage,p,total_limit=limit)
    out=io.BytesIO();prefix=p.rpartition('/')[0];offset=len(prefix)+1 if prefix else 0
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for q in dirs:z.writestr(q[offset:]+'/',b'')
        for q,(raw,_) in files.items():z.writestr(q[offset:],raw)
    return out.getvalue(),p.rsplit('/',1)[-1]+'.zip'



# Archive operations are bounded and never overwrite existing destinations.
ARCHIVE_ITEMS=2000

def metadata_tree(storage,root):
    dirs=[root];files=[];seen={root}
    for folder in dirs:
        for e in children(storage,folder):
            q=path(e['path'])
            if any(part.startswith('.ipsync-sync-workspace-') for part in q.split('/')):raise core.SyncError('目录包含内部回收数据，禁止递归操作')
            if q.rpartition('/')[0]!=folder or q in seen:raise core.SyncError('目录返回非法或重复路径')
            seen.add(q)
            if len(seen)>ARCHIVE_ITEMS:raise core.SyncError('目录超过2000项')
            if e['directory']:dirs.append(q)
            else:files.append(e)
    return dirs,files

def properties(storage,p,calculate=False):
    e=find_entry(storage,p)
    if not e:raise core.SyncError('文件或目录不存在')
    result={**e,'service':storage.kind}
    if storage.kind=='server' and storage.cfg.get('category')=='webdav':result.update(category='webdav',protocol=storage.cfg['protocol'])
    if storage.kind=='github':
        result.update(repository=storage.cfg['owner']+'/'+storage.cfg['repo'],branch=storage.cfg['branch'])
    if e['directory'] and calculate:
        dirs,files=metadata_tree(storage,p)
        result.update(size=sum(f['size'] for f in files) if all(type(f.get('size')) is int for f in files) else None,files=len(files),folders=len(dirs)-1)
    return result

def archive_operation(storage,p,obj):
    if obj.get('confirm') is not True:raise core.SyncError('请确认压缩或解压')
    target=path(obj.get('target',''))
    if target==p or target.rpartition('/')[0]!=p.rpartition('/')[0]:raise core.SyncError('目标必须位于源文件同一目录')
    if find_entry(storage,target):raise core.SyncError('目标已存在，不允许覆盖')
    if obj['action']=='compress':
        if not target.lower().endswith('.zip'):raise core.SyncError('压缩文件须使用 .zip 后缀')
        e=find_entry(storage,p)
        if not e:raise core.SyncError('源不存在')
        dirs,files=metadata_tree(storage,p) if e['directory'] else ([],[e])
        out=io.BytesIO();offset=len(p.rpartition('/')[0])+1 if '/' in p else 0;total=0
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for q in dirs:z.writestr(q[offset:]+'/',b'')
            for f in files:
                raw,_=storage.read(f['path']);total+=len(raw)
                z.writestr(f['path'][offset:],raw)
        raw=out.getvalue();create(storage,target,raw)
        return {'ok':True,'files':len(files)}
    raw,_=storage.read(p)
    dirs=set();files={};seen=set();total=0;available=core.file_memory_available()
    def member(name,is_dir,size,reader):
        nonlocal total
        n=name.rstrip('/') if is_dir else name
        if n in ('.','') and is_dir:return
        if not n or n.startswith('/') or '\\' in n or re.match(r'^[A-Za-z]:',n) or any(x in ('','.','..') for x in n.split('/')) or any(ord(x)<32 or ord(x)==127 for x in n):raise core.SyncError('压缩包包含不安全路径')
        if n in seen:raise core.SyncError('压缩包包含重复路径')
        seen.add(n);total+=size
        if len(seen)>ARCHIVE_ITEMS:raise core.SyncError('解压超过2000项')
        core.check_file_memory(total,multiplier=3,available=available)
        parts=n.split('/')
        for i in range(1,len(parts)):dirs.add('/'.join(parts[:i]))
        if is_dir:dirs.add(n)
        else:
            data=reader()
            if len(data)!=size:raise core.SyncError('压缩包内容长度异常')
            files[n]=data
        if len(dirs)+len(files)>ARCHIVE_ITEMS:raise core.SyncError('解压超过2000项')
    try:
        if p.lower().endswith('.zip'):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if len(z.infolist())>ARCHIVE_ITEMS:raise core.SyncError('压缩包超过2000项')
                for i in z.infolist():
                    mode=i.external_attr>>16
                    if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR) or i.flag_bits&1:raise core.SyncError('不支持链接、特殊文件或加密压缩包')
                    member(i.filename,i.is_dir(),i.file_size,lambda i=i:z.read(i))
        elif p.lower().endswith(('.tar','.tar.gz','.tgz','.tar.bz2','.tbz2','.tar.xz','.txz')):
            with tarfile.open(fileobj=io.BytesIO(raw),mode='r:*') as z:
                for i in z:
                    if not (i.isdir() or i.isfile()):raise core.SyncError('不支持链接或特殊文件')
                    member(i.name,i.isdir(),i.size,lambda i=i:z.extractfile(i).read(i.size+1))
        else:raise core.SyncError('不支持此压缩格式')
    except (zipfile.BadZipFile,tarfile.TarError,OSError,RuntimeError,NotImplementedError) as exc:raise core.SyncError('压缩包读取失败或格式不支持') from exc
    if dirs.intersection(files):raise core.SyncError('压缩包内文件与目录冲突')
    # Validate entire archive before any destination write; Git has no empty directories.
    try:
        if storage.kind!='github':
            for q in [target,*[target+'/'+n for n in sorted(dirs,key=lambda n:(n.count('/'),n))]]:
                operate(storage,{'action':'mkdir','path':q,'confirm':True})
        else:
            for n in ['',*sorted(dirs)]:
                prefix=n+'/' if n else ''
                if not any(q.startswith(prefix) and q!=n for q in [*dirs,*files]):
                    create(storage,target+'/'+prefix+'.gitkeep',b'')
        for n,data in files.items():create(storage,target+'/'+n,data)
    except Exception as exc:raise core.SyncError('解压未完成，原压缩包保留，目标可能有部分文件：'+core.safe_error(exc)) from None
    return {'ok':True,'files':len(files)}


def operate(storage, obj):
    action = obj.get('action')
    p = path(obj.get('path',''))
    if action=='stat' and obj.get('manual_dav') is True and storage.kind=='webdav':
        if obj.get('directory') is True and obj.get('cross_move') is True:
            return {'version':dav_content_manifest(tree(storage,p)),'size':None}
        if obj.get('directory') is True and obj.get('delete_check') is True:
            import file_workspace as ws
            return {'version':'dav-tree:'+ws.fingerprint(ws.dav_manual_rows(storage,p,True)),'size':None}
        snap=dav_manual_snapshot(storage,p,obj.get('directory') is True)
        result={'version':snap['version'],'size':snap['size'],'webdav_native_delete_candidate':webdav_read.alist_delete_candidate(storage.cfg)}
        if obj.get('unlock_delete_check') is True:
            if obj.get('delete_check') is not True or obj.get('directory') is True or snap['size']!=0:
                raise core.SyncError('仅允许单独确认空文件的写锁解除')
            token,reason=webdav_read.dav_delete_lock_info(storage.client.session,storage.cfg,p)
            if not token:raise core.SyncError('无法确认可解除的当前文件写锁：'+reason)
            result['unlock_version']=core.digest((snap['version']+'\0'+token).encode())
        return result
    if action=='properties':
        if storage.kind=='netdisk' and obj.get('item_id') and (storage.entry(p) or {}).get('id')!=obj['item_id']:raise core.SyncError('网盘项目已变化，请刷新')
        return properties(storage,p,obj.get('calculate') is True)
    if action in ('compress','extract'):return archive_operation(storage,p,obj)
    if obj.get('directory') is True:
        if action=='stat':
            if storage.kind=='server' and obj.get('stream_tree') is True:
                return {'version':server_manifest(server_snapshot(storage.remote,p,True)),'size':None}
            if storage.kind=='server' and obj.get('native_move') is True:
                return {'version':storage.remote.directory_token(p),'size':None}
            snapshot=tree(storage,p,strict_server=storage.kind=='server')
            return {'version':manifest(snapshot),'size':sum(len(raw) for raw,_ in snapshot[1].values())}
        if action=='download': return directory_download(storage,p)
        if action=='delete': return delete_tree(storage,p,obj)
        if action in ('copy','move'): return transfer_tree(storage,storage,obj)
        raise core.SyncError('当前操作不支持文件夹')
    if action=='office_preview':
        raw,_=fm.selected_read(storage,p,obj)
        ext=Path(p).suffix.lower()
        if ext in fm.EXCEL:
            result=fm.describe(raw,p,obj.get('sheet',0),1,100);result['editable']=False;return result
        if ext not in ('.docx','.pptx'): raise core.SyncError('该格式仅支持下载原文件')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist()
            if len(infos)>2000: raise core.SyncError('文档内部条目过多')
            core.check_file_memory(sum(x.file_size for x in infos),multiplier=6)
            names=['word/document.xml'] if ext=='.docx' else sorted((x.filename for x in infos if re.fullmatch(r'ppt/slides/slide\d+\.xml',x.filename)),key=lambda n:int(re.search(r'(\d+)\.xml$',n).group(1)))[:100]
            lines=[];remaining=60000
            for n in names:
                data=z.read(n)
                if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper(): raise core.SyncError('不支持含 DTD 的文档')
                root=ET.fromstring(data)
                if ext=='.pptx': lines.append('—— 幻灯片 '+str(len([v for v in lines if v.startswith('—— 幻灯片')])+1)+' ——')
                for para in root.iter():
                    if para.tag.rsplit('}',1)[-1]!='p': continue
                    line=''.join(t.text or '' for t in para.iter() if t.tag.rsplit('}',1)[-1]=='t')
                    if line:
                        lines.append(line[:remaining]);remaining-=len(line)
                        if remaining<=0: break
                if remaining<=0: break
            return {'kind':'text','text':'\n'.join(lines),'truncated':remaining<=0,'editable':False}
    if action in ('read','save'):
        return fm.operate(storage,obj)
    if action == 'stat':
        if storage.kind=='webdav' and obj.get('delete_check') is True:
            snapshot=dav_delete_metadata_snapshot(storage,p) if obj.get('fast_delete_check') is True else None
            metadata_only=snapshot is not None
            if not snapshot:snapshot=dav_delete_snapshot(storage,p)
            return {'size':snapshot['size'],'version':snapshot['version'],'webdav_compat_delete':snapshot['etag'] is None,
                    'webdav_fast_compat_delete':metadata_only and snapshot['etag'] is None,
                    'webdav_native_delete_candidate':webdav_read.alist_delete_candidate(storage.cfg)}
        if storage.kind=='server' and obj.get('native_move') is True:return {'version':storage.remote.entry_token(p),'size':None}
        if storage.kind=='server' and obj.get('stream_tree') is True:return {'version':server_manifest(server_snapshot(storage.remote,p,False)),'size':None}
        raw,_=storage.read(p)
        return {'size':len(raw),'version':core.digest(raw)}
    if action in ('download','preview_download'):
        if action=='download' and storage.kind=='webdav':
            storage.max_bytes=min(storage.max_bytes,core.webdav_download_limit(storage.cfg))
        if action=='preview_download':
            if Path(p).suffix.lower() not in ('.pdf','.png','.jpg','.jpeg','.gif','.webp','.bmp','.ico','.avif'): raise core.SyncError('不支持此预览格式')
        raw,_=storage.read(p)
        return raw,p.rsplit('/',1)[-1]
    if obj.get('confirm') is not True:
        raise core.SyncError('请确认文件操作')
    if action=='ensure_dir':
        if storage.kind=='github':
            marker=p+'/.gitkeep'
            raw,_=storage.read(marker,True)
            if raw is None: create(storage,marker,b'')
            return {'ok':True}
        e=find_entry(storage,p)
        if e:
            if not e['directory']: raise core.SyncError('同名文件存在，不能创建目录')
            return {'ok':True}
        action='mkdir'
    if action == 'mkdir':
        if storage.kind in ('local','netdisk'):storage.mkdir(p);return {'ok':True}
        if storage.kind=='server':
            if storage.remote.sftp and getattr(storage,'_new_namespace_checked',None)==p:storage.remote.mkdir(p,namespace_checked=True)
            else:storage.remote.mkdir(p)
            return {'ok':True}
        if storage.kind=='github':
            # A Git folder is represented by a tracked marker; never reuse an existing directory.
            parent=p.rpartition('/')[0]
            if any(e['path']==p for e in browse.github(storage.cfg,parent)):
                raise core.SyncError('目标已存在')
            create(storage,p+'/.gitkeep',b'')
        else:
            c=storage.cfg
            with storage.client.session.request('MKCOL',core.source_url(c['url'],p),timeout=c['timeout'],verify=c['verify_ssl'],allow_redirects=False) as r:
                if r.status_code!=201: raise core.SyncError(f'WebDAV 新建目录失败 HTTP {r.status_code}')
        return {'ok':True}
    if action in ('upload','create'):
        if action=='upload':
            try: raw=base64.b64decode(obj.get('content',''),validate=True)
            except (ValueError,TypeError,binascii.Error): raise core.SyncError('上传文件编码无效') from None
        else:
            raw=fm.create_payload(p,obj)
        create(storage,p,raw)
    elif action == 'delete':
        if storage.kind=='webdav' and str(obj.get('version','')).startswith(('dav-delete:','dav-delete-meta:','dav-manual:')):
            return dav_delete_file(storage,p,obj)
        if storage.kind=='server' and str(obj.get('version','')).startswith('native:'):
            if storage.remote.entry_token(p)!=obj['version']:raise core.SyncError('源文件已变化，请刷新')
            storage.remote.remove_entry(p);return {'ok':True}
        _,version=existing(storage,p,obj)
        storage.apply(p,None,version,delete=True)
    elif action in ('copy','move'):
        return transfer(storage,storage,obj)
    else: raise core.SyncError('未知文件操作')
    return {'ok':True}


def manual_storage(console,service,cfg,max_bytes=float('inf'),*,reading=False):
    if service=='netdisk':
        from netdisk_storage import NetdiskStorage
        return NetdiskStorage(console,cfg,max_bytes)
    pool=servers.manual_pool(console) if service=='server' and (cfg['protocol']=='sftp' or reading and cfg['protocol'] in ('ftp','ftps','smb')) else None
    return ManagedStorage(service,cfg,console.data,max_bytes=max_bytes,remote_pool=pool)


def handle(console,obj,stream_download=False):
    action=obj.get('action')
    if action=='workspace_cancel_read':
        import file_workspace as ws
        return ws.instance(console).cancel_read(obj)
    if action in ('list','workspace_search') and obj.get('read_id') is not None:
        import file_workspace as ws
        with ws.instance(console).read_operation(obj) as stop:
            result=_handle(console,obj,stream_download,stop=stop)
            if stop():raise core.SyncError('读取已取消')
            return result
    if obj.get('confirm') is True and (action=='workspace_netdisk_move' or action in ('copy','move') and isinstance(obj.get('destination'),dict)):
        import file_workspace as ws
        return ws.instance(console).record_inline_transfer(obj,lambda:_handle(console,obj,stream_download))
    return _handle(console,obj,stream_download)


def _handle(console,obj,stream_download=False,stop=None):
    action=obj.get('action')
    if action=='connections': return connections(console)
    if action=='browse_cancel' and obj.get('service') in ('server','webdav'):
        import storage_browse
        return storage_browse.cancel(console,obj.get('service'),obj.get('profile_id','default'),obj.get('browse_cursor'))
    if action=='list' and obj.get('browse') is True and obj.get('service') in ('server','webdav'):
        import file_workspace as ws
        import storage_browse
        service=obj['service'];folder=ws.path(obj.get('path',''),root=True)
        cfg=saved(console,obj,service)
        def produce(emit,stopped):
            def visible(row):
                if not ws.internal_name(row['name']):emit(row)
            if service=='server':
                with manual_storage(console,service,cfg,max_bytes=limit_for(service,cfg),reading=True) as storage:
                    storage.remote.browse_list(folder,visible,stopped)
            else:browse.webdav_browse(cfg,folder,visible,stopped)
        token=obj.get('browse_cursor');profile=obj.get('profile_id','default')
        result=storage_browse.page(console,service,profile,folder,cfg,token,produce,stop=stop)
        if saved(console,obj,service)!=cfg:
            if result['next_cursor']:storage_browse.cancel(console,service,profile,result['next_cursor'])
            raise core.SyncError('存储配置已变化，请重新操作')
        return result
    if obj.get('service')=='netdisk' and action in ('list','mkdir','rename','move','delete') and 'destination' not in obj and (action in ('list','mkdir') or obj.get('item_id')):
        # Preserve the fast native ID-bound actions for the interactive manager.
        import netdisk
        import file_workspace as ws
        for k in ('path','target'):
            if obj.get(k) is not None:ws.path(obj[k],root=k=='path' and action=='list')
        request={'action':action,'profile_id':obj.get('profile_id'),'path':obj.get('path',''),
                 'item_id':obj.get('item_id'),'target':obj.get('target'),'confirm':obj.get('confirm')}
        if action=='list' and obj.get('browse') is True:
            request.update(browse=True,browse_cursor=obj.get('browse_cursor'),browse_refresh=obj.get('browse_refresh') is True)
        result=netdisk.manage(console,request,stop=stop) if stop is not None else netdisk.manage(console,request)
        if action=='list':result['entries']=[e for e in result['entries'] if not ws.internal_name(e['name'])]
        return result
    import file_workspace as ws
    if isinstance(action,str) and action.startswith('workspace_'):
        manager=ws.instance(console)
        return manager.handle(obj,stop=stop) if stop is not None else manager.handle(obj)
    service=obj.get('service')
    if action=='preview_download' and (obj.get('directory') is True or Path(obj.get('path','')).suffix.lower() not in {'.pdf',*IMAGE_PREVIEW_TYPES}):
        raise core.SyncError('不支持此预览格式')
    if action=='stat' and (obj.get('netdisk_transfer') is True or service=='netdisk'):
        return ws.netdisk_stat(console,obj)
    if action=='move' and obj.get('verified_move') is True and isinstance(obj.get('destination'),dict):
        return ws.netdisk_transfer(console,obj)
    if 'destination' in obj and (service=='netdisk' or (isinstance(obj['destination'],dict) and obj['destination'].get('service')=='netdisk')):
        return ws.netdisk_transfer(console,obj)
    if service=='local':
        ep=ws.scope(obj);storage=ws.adapter(console,ep);storage._workspace_data=console.data
        p=ws.guarded_path(storage,ws.path(obj.get('path',''),root=action=='list'))
        if action=='list':return {'path':p,'entries':[{**e,'modified':__import__('datetime').datetime.fromtimestamp(e['modified']/1e9,__import__('datetime').timezone.utc).isoformat()} for e in storage.list(p) if not ws.internal_name(e['name'])],'truncated':False,'max_bytes':None}
        if action in ('download','preview_download') and stream_download:return download_payload(storage,p,obj.get('directory') is True),p.rsplit('/',1)[-1]+('.zip' if obj.get('directory') is True else '')
        if action not in ('properties','stat','read','save','mkdir','ensure_dir','create','office_preview'):raise core.SyncError('本地存储请使用传输中心或回收站操作')
        with ws.scope_lock(console,ep):
            if action in ('mkdir','create','ensure_dir'):ws.verify_namespace(storage,p)
            return operate(storage,obj)
    for key in ('path','target'):
        if key in obj:ws.path(obj[key],root=key=='path' and action=='list')
    if service not in ('github','webdav','server','netdisk'): raise core.SyncError('请选择存储连接')
    if action in ('repos','branches'):
        if service!='github': raise core.SyncError('仅 GitHub 支持仓库和分支')
        ident=obj.get('profile_id','default')
        # Validate that the saved profile exists before using discovery.
        with console.lock:
            stored=yaml.safe_load(console.path().read_bytes())
            if not isinstance(ident,str): raise core.SyncError('连接组无效')
            profiles.get(stored,service,ident)
        return console.github_discover({'profile_id':ident,'mode':action,'owner':obj.get('owner'),'repo':obj.get('repo')})
    if 'destination' in obj:
        dest=obj['destination']
        if action not in ('copy','move') or not isinstance(dest,dict) or dest.get('service') not in ('github','webdav','server'):
            raise core.SyncError('目标存储连接无效')
        if obj.get('confirm') is not True:
            raise core.SyncError('请确认文件传输操作')
        dest_service=dest['service']
        # Both scopes are resolved exclusively from saved credentials, under one lock.
        with console.lock:
            cfg=saved(console,obj,service)
            dest_cfg=saved(console,dest,dest_service)
        with storage_locks.acquire(console,(service,cfg),(dest_service,dest_cfg)), manual_storage(console,service,cfg,max_bytes=limit_for(service,cfg)) as source, manual_storage(console,dest_service,dest_cfg,max_bytes=limit_for(dest_service,dest_cfg)) as destination:
            if saved(console,obj,service)!=cfg or saved(console,dest,dest_service)!=dest_cfg:raise core.SyncError('存储配置已变化')
            ws.verify_namespace(destination,obj['target'])
            return (transfer_tree if obj.get('directory') is True else transfer)(source,destination,obj)
    cfg=saved(console,obj,service)
    cap=limit_for(service,cfg)
    if action=='list':
        folder=path(obj.get('path',''),root=True)
        if service in ('server','netdisk'):
            with manual_storage(console,service,cfg,max_bytes=cap,reading=True) as storage: items=children(storage,folder)
        else: items=browse.github(cfg,folder,metadata=True) if service=='github' else browse.webdav(cfg,folder,metadata=True)
        return {'path':folder,'entries':sorted((e for e in items if not ws.internal_name(e['name'])),key=lambda e:(not e['directory'],e['name'].casefold())),
                'truncated':False,'max_bytes':None,'github_limit':service=='github' and len(items)>=1000}
    if stream_download and action in ('download','preview_download'):
        p=path(obj.get('path',''))
        if action=='preview_download' and Path(p).suffix.lower() not in ('.pdf','.png','.jpg','.jpeg','.gif','.webp','.bmp','.ico','.avif'):
            raise core.SyncError('不支持此预览格式')
        with manual_storage(console,service,cfg,max_bytes=cap,reading=True) as storage:
            directory=obj.get('directory') is True
            if service=='netdisk' and action=='download' and obj.get('item_id'):
                if not directory:return storage.client.download(p,obj['item_id'])
                if (storage.entry(p) or {}).get('id')!=obj['item_id']:raise core.SyncError('网盘目录已变化，请刷新')
            limit=core.webdav_download_limit(cfg) if service=='webdav' and action=='download' else float('inf')
            result=download_payload(storage,p,directory,limit,item_id=obj.get('item_id'))
            if service=='netdisk' and action=='preview_download':
                from netdisk_storage import revision
                try:
                    if revision(saved(console,obj,service))!=revision(cfg):raise core.SyncError('存储连接已变化，请重新打开文件')
                except BaseException:
                    result.close();raise
            return result,p.rsplit('/',1)[-1]+('.zip' if directory else '')
    with storage_locks.acquire(console,(service,cfg)), manual_storage(console,service,cfg,max_bytes=cap,reading=action in ('read','download','preview_download','office_preview')) as storage:
        if saved(console,obj,service)!=cfg:raise core.SyncError('存储配置已变化')
        if action in ('mkdir','create','upload','copy','move','compress','extract'):
            destination=obj.get('target',obj.get('path',''))
            verified=ws.verify_namespace(storage,destination)
            if verified is True and service=='server' and action in ('mkdir','create','upload'):
                storage._new_namespace_checked=destination
        return operate(storage,obj)
