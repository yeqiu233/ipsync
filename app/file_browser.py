"""Read-only, one-directory-at-a-time browser for configured storage roots."""
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
import xml.etree.ElementTree as ET
import requests
import main as core
import table_sync as tables

LIMIT = 2000
DAV = '{DAV:}'
SOURCE_EXT = {'.csv','.xls','.xlsx','.xlsm'}
_dav_browse_adapters={verify:{scheme:requests.adapters.HTTPAdapter(pool_connections=8,pool_maxsize=16) for scheme in ('http://','https://')} for verify in (False,True)}


def directory(value):
    if not isinstance(value,str) or len(value)>4096 or any(c in value for c in ('\\','\x00','\r','\n')):
        raise core.SyncError('目录路径无效')
    value=value.strip('/')
    if value and any(x in ('','.','..') for x in value.split('/')):
        raise core.SyncError('目录路径无效')
    return value


def entry(path, is_dir):
    return {'name':path.rsplit('/',1)[-1], 'path':path, 'directory':is_dir}


def finish(items, folder, role, kind):
    extensions=SOURCE_EXT if role=='source' else ({'.xlsx'} if kind!='github' else None)
    filtered=[e for e in items if e['directory'] or extensions is None or Path(e['path']).suffix.lower() in extensions]
    filtered.sort(key=lambda e:(not e['directory'],e['name'].casefold()))
    return {'path':folder,'entries':filtered[:LIMIT],'truncated':len(filtered)>LIMIT}


def _dav_row(res,base,prefix,folder,metadata,strict):
    href=res.findtext(DAV+'href')
    if not href:
        if strict: raise core.SyncError('目录响应缺少路径')
        return None
    h=urlsplit(href)
    if h.netloc and (h.netloc.lower()!=base.netloc.lower() or h.scheme!=base.scheme):
        if strict: raise core.SyncError('目录含外部路径')
        return None
    if h.query or h.fragment:
        if strict: raise core.SyncError('目录含无法确认的路径')
        return None
    # RFC 4918 permits absolute paths and absolute URI. Some servers emit relative names.
    path=unquote(h.path)
    if not path.startswith('/'): path=prefix+(folder+'/' if folder else '')+path
    if not folder and path.rstrip('/')==unquote(base.path).rstrip('/'): return None
    if not path.startswith(prefix):
        if strict: raise core.SyncError('目录路径超出配置范围')
        return None
    relative=path[len(prefix):].strip('/')
    try: relative=directory(relative)
    except core.SyncError:
        if strict: raise
        return None
    if not relative or relative==folder: return None
    if relative.rpartition('/')[0]!=folder:
        if strict: raise core.SyncError('目录返回超出当前层级的项目')
        return None
    props=[ps.find(DAV+'prop') for ps in res.findall(DAV+'propstat') if ' 200 ' in (ps.findtext(DAV+'status') or '')]
    if not props or not any(prop is not None and prop.find(DAV+'resourcetype') is not None for prop in props):
        if strict: raise core.SyncError('目录含无法确认类型或权限的项目')
        if not props: return None
    is_dir=any(prop is not None and prop.find(DAV+'resourcetype/'+DAV+'collection') is not None for prop in props)
    row=entry(relative,is_dir)
    if metadata:
        for prop in props:
            if prop is None: continue
            size=prop.findtext(DAV+'getcontentlength')
            if size and size.isdigit() and len(size)<20 and not is_dir: row['size']=int(size)
            modified=prop.findtext(DAV+'getlastmodified')
            if modified: row['modified']=modified[:100]
            etag=prop.findtext(DAV+'getetag')
            if etag:row['etag']=etag[:512]
    return row


def webdav_browse(cfg,folder,emit,stop):
    """Stream only immediate validated response rows for interactive browsing."""
    client=core.WebDAV(cfg)
    # Reuse transport pools, not authenticated Sessions or cookies. Keep
    # verification configurations separate even on older Requests versions.
    adapters=_dav_browse_adapters[bool(cfg['verify_ssl'])]
    mounted=[]
    try:
        for scheme,adapter in adapters.items():
            client.session.adapters[scheme].close()
            client.session.mount(scheme,adapter);mounted.append(scheme)
        root=cfg['url'].rstrip('/')+'/'
        core.source_url(root,'validation')
        url=(core.source_url(root,folder) if folder else root).rstrip('/')+'/'
        base=urlsplit(root);prefix=unquote(base.path).rstrip('/')+'/'
        parser=ET.XMLPullParser(events=('start','end'));depth=0;tree=None
        size=0;tail=b'';seen=set()
        def check():
            if stop():raise core.SyncError('读取已取消')
        def events():
            nonlocal depth,tree
            for event,node in parser.read_events():
                check()
                if event=='start':
                    depth+=1
                    if depth==1:tree=node
                    continue
                if depth==2 and tree is not None:
                    if node.tag==DAV+'response':
                        row=_dav_row(node,base,prefix,folder,True,False)
                        if row is not None:
                            if row['path'] in seen:raise core.SyncError('目录返回重复项目，请刷新')
                            seen.add(row['path']);emit(row)
                    tree.remove(node)
                depth-=1
        check()
        with client.session.request('PROPFIND',url,headers={'Depth':'1','Content-Type':'application/xml; charset=utf-8'},
                data=b'<D:propfind xmlns:D="DAV:"><D:prop><D:resourcetype/><D:getcontentlength/><D:getlastmodified/><D:getetag/></D:prop></D:propfind>',
                timeout=cfg['timeout'],verify=cfg['verify_ssl'],allow_redirects=False,stream=True) as r:
            if r.status_code!=207:raise core.SyncError(f'WebDAV 目录读取失败 HTTP {r.status_code}，请检查 PROPFIND 权限或手动填写路径')
            for chunk in r.iter_content(8192):
                check()
                size+=len(chunk)
                if size>4*1024*1024:raise core.SyncError('目录响应过大，请手动填写路径')
                # Detect declarations across chunks, including UTF-16/32.
                probe=(tail+chunk).replace(b'\x00',b'').upper()
                if b'<!DOCTYPE' in probe or b'<!ENTITY' in probe:raise core.SyncError('WebDAV 目录响应格式不安全')
                tail=(tail+chunk)[-64:]
                try:parser.feed(chunk);events()
                except ET.ParseError:raise core.SyncError('WebDAV 目录返回的不是有效 XML') from None
            try:parser.close();events()
            except ET.ParseError:raise core.SyncError('WebDAV 目录返回的不是有效 XML') from None
        check()
    finally:
        for scheme in mounted:client.session.adapters.pop(scheme,None)
        client.session.close()


def webdav(cfg, folder, metadata=False, strict=False,control=None):
    client=core.WebDAV(cfg)
    try:
        if control:control.bind_client(client)
        root=cfg['url'].rstrip('/')+'/'
        # Validate the configured root, even when browsing its first level.
        core.source_url(root,'validation')
        url=core.source_url(root,folder) if folder else root
        url=url.rstrip('/')+'/'
        with client.session.request('PROPFIND',url,headers={'Depth':'1','Content-Type':'application/xml; charset=utf-8'},
                data=(b'<D:propfind xmlns:D="DAV:"><D:prop><D:resourcetype/><D:getcontentlength/><D:getlastmodified/><D:getetag/></D:prop></D:propfind>' if metadata else b'<D:propfind xmlns:D="DAV:"><D:prop><D:resourcetype/></D:prop></D:propfind>'),
                timeout=cfg['timeout'],verify=cfg['verify_ssl'],allow_redirects=False,stream=True) as r:
            if r.status_code!=207:
                raise core.SyncError(f'WebDAV 目录读取失败 HTTP {r.status_code}，请检查 PROPFIND 权限或手动填写路径')
            raw=bytearray()
            for chunk in r.iter_content(65536):
                raw.extend(chunk)
                if len(raw)>4*1024*1024: raise core.SyncError('目录响应过大，请手动填写路径')
        if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper(): raise core.SyncError('WebDAV 目录响应格式不安全')
        try: tree=ET.fromstring(raw)
        except ET.ParseError: raise core.SyncError('WebDAV 目录返回的不是有效 XML') from None
        base=urlsplit(root); prefix=unquote(base.path).rstrip('/')+'/'
        items={}
        for res in tree.findall(DAV+'response'):
            row=_dav_row(res,base,prefix,folder,metadata,strict)
            if row is not None:items[row['path']]=row
        return list(items.values())
    finally: client.session.close()


def github(cfg,folder,metadata=False,strict=False,control=None):
    client=core.GitHub(cfg)
    try:
        if control:control.bind_client(client)
        url=client.endpoint(folder) if folder else client.base+'/contents'
        with client.get(url,params={'ref':cfg['branch']},timeout=cfg['timeout']) as r:
            if r.status_code!=200: raise core.SyncError(f'GitHub 目录读取失败 HTTP {r.status_code}，请检查仓库、分支、Token 或代理')
            data=r.json()
        if not isinstance(data,list): raise core.SyncError('GitHub 返回的不是目录')
        if strict and len(data)>=1000: raise core.SyncError('GitHub 目录达到读取上限，无法安全处理整个目录')
        items=[]
        for obj in data:
            path=obj.get('path','')
            if obj.get('type') not in ('dir','file') or not path or (strict and obj.get('submodule_git_url')):
                if strict: raise core.SyncError('目录包含不支持的链接或子模块')
                continue
            try: path=directory(path)
            except core.SyncError:
                if strict: raise
                continue
            if strict and path.rpartition('/')[0]!=folder: raise core.SyncError('目录返回非法路径')
            if path.rpartition('/')[0]==folder:
                e=entry(path,obj['type']=='dir')
                if metadata and not e['directory'] and type(obj.get('size')) is int: e['size']=obj['size']
                if metadata and obj.get('sha'):e['sha']=obj['sha']
                items.append(e)
        return items
    finally: client.session.close()


def local(data,folder):
    root=Path(data).resolve()/'local-tables'
    path=tables.local_path(data,{'target':(folder+'/' if folder else '')+'placeholder.xlsx'}).parent
    if not path.exists(): return []
    if not path.is_dir(): raise core.SyncError('本地目录不存在')
    return [entry(p.relative_to(root).as_posix(),p.is_dir()) for p in path.iterdir() if not p.is_symlink() and (p.is_dir() or p.is_file())]
