"""Expiring read-only capabilities for saved WebDAV/GitHub paths."""
import html
import hashlib
import hmac
import json
import os
import base64
from openpyxl import load_workbook
import io
import re
import secrets
import threading
import time
import zipfile
from urllib.parse import urlencode, parse_qs
from pathlib import PurePosixPath
import main as core
import storage_manager as sm

MAX_BYTES = float('inf')
MAX_ENTRIES = 2000


def duration(obj, default=120):
    minutes = obj.get('minutes', default)
    if type(minutes) is not int or not 1 <= minutes <= 43200:
        raise core.SyncError('有效期须为 1 至 43200 分钟（30 天）')
    return minutes * 60


SHARE_MAX_MINUTES = 365 * 1440
SHARE_PERMISSIONS = {'view', 'download', 'read'}
TEXT_EXT = {'.txt','.md','.log','.json','.yaml','.yml','.csv','.ini','.conf','.sh','.py','.js','.xml','.html','.css','.sql','.toml'}
SHEET_EXT = {'.xlsx','.xlsm'}
IMAGE_TYPES = {'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.gif':'image/gif','.webp':'image/webp'}
PAGE_STYLE = """*{box-sizing:border-box}body{margin:0;background:#f2f5fa;color:#17243a;font:15px/1.6 system-ui,sans-serif;padding:32px 16px}main{max-width:900px;margin:auto;background:#fff;border:1px solid #dce4f0;border-radius:18px;overflow:hidden;box-shadow:0 12px 40px #17243a0b}header{padding:24px 28px;background:#f8faff;border-bottom:1px solid #e4eaf3}section{padding:22px 28px}h1{font-size:24px;margin:5px 0;overflow-wrap:anywhere}p{margin:8px 0 16px}a{color:#2457bf;text-decoration:none;overflow-wrap:anywhere}a:hover{text-decoration:underline}.btn,button{display:inline-block;background:#2058c9;border:1px solid #2058c9;color:white;padding:9px 15px;border-radius:8px;font:inherit;cursor:pointer;text-decoration:none}.secondary{background:white;color:#2457bf;border-color:#cbd9ed}.tools{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px}.row{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:13px 0;border-bottom:1px solid #e4e9f1}.row>div:first-child{min-width:0;overflow-wrap:anywhere}.actions{display:flex;gap:12px;flex-wrap:wrap;flex:none}.muted,small{color:#62748d}.badge{display:inline-block;background:#e8f0ff;color:#2457bf;border-radius:6px;padding:3px 8px;margin-right:5px;font-size:12px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6fa;border:1px solid #e4e9f1;border-radius:9px;padding:16px;max-height:65vh;overflow:auto}input{display:block;width:100%;max-width:380px;font:inherit;padding:11px;border:1px solid #bccce2;border-radius:8px;margin:8px 0 14px}img{max-width:100%;height:auto}.sheet{overflow:auto;max-height:50vh;border:1px solid #dce4f0;margin-bottom:18px}.sheet table{border-collapse:collapse;font-size:13px}.sheet td{border:1px solid #dce4f0;padding:5px 9px;white-space:pre-wrap;min-width:60px;max-width:360px;overflow-wrap:anywhere}footer{padding:14px 28px;background:#f8faff;border-top:1px solid #e4eaf3}.error{color:#ae2939}@media(max-width:560px){body{padding:12px}header,section,footer{padding:16px}.row{align-items:flex-start;flex-wrap:wrap}.actions{flex:none}h1{font-size:20px}}@media(prefers-color-scheme:dark){body{background:#141c29;color:#e4eaf5}main{background:#1b2638;border-color:#35435b}header,footer,pre{background:#222f43;border-color:#35435b}.row{border-color:#35435b}.muted,small{color:#aab9ce}a,.secondary{color:#9fbeff}.secondary,input{background:#1b2638;color:#e4eaf5;border-color:#536581}.badge{background:#2b4269;color:#c1d6ff}.error{color:#ffacb8}}"""


def share_duration(obj):
    permanent=obj.get('permanent',False)
    if type(permanent) is not bool: raise core.SyncError('有效期无效')
    if permanent: return None
    minutes=obj.get('minutes',120)
    if type(minutes) is not int or not 1<=minutes<=SHARE_MAX_MINUTES:
        raise core.SyncError('有效期须为 1 分钟至 365 天')
    return minutes*60


def config_digest(cfg):
    if '_profile_id' in cfg and cfg.get('provider') in ('baidu','tianyi','quark'):
        from netdisk_storage import revision
        cfg={'profile_id':cfg['_profile_id'],'revision':revision(cfg)}
    return hashlib.sha256(json.dumps(cfg,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def matches_config_digest(cfg, service, expected):
    if hmac.compare_digest(config_digest(cfg), expected):
        return True
    # Existing shares used the legacy MB setting in their connection fingerprint.
    if service == 'webdav' and 'max_download_gb' in cfg:
        gb = cfg['max_download_gb']
        legacy = dict(cfg)
        legacy.pop('max_download_gb')
        for mb in ([30, gb * 1024] if gb == 5 else [gb * 1024]):
            legacy['max_download_mb'] = mb
            if hmac.compare_digest(config_digest(legacy), expected):
                return True
    return False


def password_digest(password,salt):
    return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),310000).hex()


class Shares:
    def __init__(self, console):
        self.console=console
        self.lock=threading.Lock()
        self.file=console.data/'shares.json'
        self.items={}
        self.attempts={}
        self.slots=threading.BoundedSemaphore(3)
        if self.file.exists():
            try:
                raw=json.loads(self.file.read_text(encoding='utf-8'))
                if isinstance(raw,dict):
                    self.items={k:e for k,e in raw.items() if re.fullmatch(r'[A-Za-z0-9_-]{43}',k) and isinstance(e,dict) and 'scope' in e and 'config_digest' in e and 'permissions' in e and 'expires' in e}
            except (OSError,ValueError):
                # Do not overwrite an unreadable registry.
                raise core.SyncError('无法读取分享记录')
        with self.lock: self.prune()

    def persist(self,items):
        core.atomic_write(self.file,json.dumps(items,ensure_ascii=False).encode())
        os.chmod(self.file,0o600)
        self.items=items

    def prune(self):
        now=time.time()
        live={k:e for k,e in self.items.items() if e['expires'] is None or e['expires']>now}
        if len(live)!=len(self.items): self.persist(live)
        self.attempts={k:[t for t in v if t>now-60] for k,v in self.attempts.items() if k in live}

    def manage(self,obj):
        action=obj.get('action')
        if action=='revoke':
            token=obj.get('token')
            if not isinstance(token,str): raise core.SyncError('分享标识无效')
            with self.lock:
                items=dict(self.items);items.pop(token,None);self.persist(items);self.attempts.pop(token,None)
            return {'ok':True}
        if action=='list':
            with self.lock:
                self.prune()
                return {'entries':[self.public(k,e) for k,e in self.items.items()]}
        if action!='create' or set(obj)-{'action','service','profile_id','owner','repo','branch','path','directory','minutes','permanent','password','permissions','max_downloads'}:
            raise core.SyncError('分享参数无效')
        service=obj.get('service')
        if service not in ('webdav','github','server','netdisk') or type(obj.get('directory')) is not bool: raise core.SyncError('分享参数无效')
        import file_workspace as ws
        p=ws.path(obj.get('path',''));seconds=share_duration(obj)
        perms=obj.get('permissions',['view','download'])
        if not isinstance(perms,list) or not perms or any(not isinstance(v,str) or v not in SHARE_PERMISSIONS for v in perms) or len(set(perms))!=len(perms):
            raise core.SyncError('请选择有效的分享权限')
        if obj['directory'] and 'view' not in perms: raise core.SyncError('分享文件夹必须允许查看目录')
        max_downloads=obj.get('max_downloads',0)
        if type(max_downloads) is not int or not 0<=max_downloads<=1000000:raise core.SyncError('下载次数限制无效')
        password=obj.get('password','')
        if not isinstance(password,str) or len(password)>128: raise core.SyncError('分享密码最多 128 个字符')
        scope={k:obj[k] for k in ('service','profile_id','owner','repo','branch') if k in obj}
        cfg=sm.saved(self.console,scope,service)
        if service=='server' and not cfg.get('public_links'): raise core.SyncError('请先在服务器管理中启用外链分享')
        with (sm.manual_storage(self.console,service,cfg,max_bytes=MAX_BYTES) if service=='netdisk' else sm.ManagedStorage(service,cfg,self.console.data,max_bytes=MAX_BYTES)) as storage:
            entry=sm.find_entry(storage,p)
            if not entry or entry['directory']!=obj['directory']: raise core.SyncError('文件或文件夹不存在，请刷新')
        token=secrets.token_urlsafe(32);salt=secrets.token_hex(16) if password else ''
        e={'scope':scope,'config_digest':config_digest(cfg),'path':p,'directory':obj['directory'],'expires':None if seconds is None else time.time()+seconds,'created':time.time(),'permissions':perms,'salt':salt,'password_hash':password_digest(password,salt) if password else '', 'max_downloads':max_downloads,'downloads':0,'visits':0}
        with self.lock:
            self.prune()
            if len(self.items)>=128: raise core.SyncError('分享数量已达上限，请撤销旧分享')
            items=dict(self.items);items[token]=e;self.persist(items)
        return self.public(token,e)

    @staticmethod
    def public(token,e):
        return {'token':token,'url':'/share/'+token,'name':PurePosixPath(e['path']).name,'path':e['path'],'service':e['scope']['service'],'directory':e['directory'],'expires':None if e['expires'] is None else int(e['expires']),'created':int(e.get('created',0)),'permissions':e['permissions'],'password_required':bool(e.get('password_hash')),'max_downloads':e.get('max_downloads',0),'downloads':e.get('downloads',0),'visits':e.get('visits',0)}

    def get(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token): return None
        with self.lock:
            self.prune()
            return self.items.get(token)

    def count_access(self,token,download=False):
        with self.lock:
            self.prune();current=self.items.get(token)
            if current is None:raise core.SyncError('分享已失效')
            count=current.get('downloads',0);limit=current.get('max_downloads',0)
            if download and limit and count>=limit:raise core.SyncError('分享下载次数已用尽')
            entry=dict(current);entry['visits']=entry.get('visits',0)+1
            if download:entry['downloads']=count+1
            items=dict(self.items);items[token]=entry;self.persist(items)
    @staticmethod
    def session(token,e,expires):
        signature=hmac.new(bytes.fromhex(e['password_hash']),(token+':'+str(expires)).encode(),hashlib.sha256).hexdigest()
        return str(expires)+'.'+signature

    def authorized(self,token,e,cookie):
        if not e.get('password_hash'): return True
        try:
            stamp,sig=cookie.split('.',1);expires=int(stamp)
            return time.time()<expires and hmac.compare_digest(cookie,self.session(token,e,expires))
        except (ValueError,AttributeError): return False

    def unlock(self,token,password):
        e=self.get(token)
        if e is None or not e.get('password_hash'): return None,404
        if not isinstance(password,str) or len(password)>128:return None,400
        with self.lock:
            now=time.time();attempts=[t for t in self.attempts.get(token,[]) if t>now-60]
            if len(attempts)>=8:return None,429
            attempts.append(now);self.attempts[token]=attempts
        if not hmac.compare_digest(password_digest(password,e['salt']),e['password_hash']):return None,401
        with self.lock:
            if self.items.get(token) is not e:return None,404
            self.attempts.pop(token,None)
        expires=int(min(time.time()+43200,e['expires'] if e['expires'] is not None else time.time()+43200))
        return self.session(token,e,expires),200

    @staticmethod
    def page(title,content,subtitle='安全文件分享',footer='IP Sync · 只读访问，不允许修改原文件'):
        esc=html.escape
        return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'+esc(title)+' · IP Sync</title><style>'+PAGE_STYLE+'</style><main><header><small>IP Sync / '+esc(subtitle)+'</small><h1>'+esc(title)+'</h1></header><section>'+content+'</section><footer><small>'+esc(footer)+'</small></footer></main></html>').encode()

    def locked(self,token,query,status=401):
        e=self.get(token)
        if e is None:return 404,self.page('分享已失效','<p>请联系分享者获取新的链接。</p>'),'text/html; charset=utf-8',None
        action=html.escape('/share/'+token+('?' + query if query else ''),quote=True)
        error='<p class="error">尝试次数过多，请稍后重试。</p>' if status==429 else '<p class="error">密码错误，请重试。</p>' if status==403 else ''
        body='<p class="muted">此分享受密码保护，输入分享者提供的密码后继续。</p>'+error+'<form method="post" action="'+action+'"><label>访问密码<input type="password" name="password" maxlength="128" required autocomplete="current-password"></label><button type="submit">验证并访问</button></form>'
        return status,self.page('受保护的分享',body),'text/html; charset=utf-8',None

    @staticmethod
    def target(storage,e,rel):
        root=e['path']
        import file_workspace as ws
        ws.path(root);rel=ws.path(rel,root=True)
        if not e['directory'] and rel: raise core.SyncError('超出分享范围')
        item=sm.find_entry(storage,root)
        if not item or item['directory']!=e['directory']: raise core.SyncError('原始分享已失效')
        p=root
        if rel:
            for part in rel.split('/'):
                if not item['directory']: raise core.SyncError('无效目录')
                p += '/'+part
                item=sm.find_entry(storage,p)
                if not item: raise core.SyncError('文件不存在')
        return p,item

    @staticmethod
    def archive(storage,p):
        # Bound total uncompressed bytes, recursion depth and number of entries.
        out=io.BytesIO(); todo=[p]; count=0; remaining=MAX_BYTES
        prefix=len(p.rpartition('/')[0]);offset=prefix+1 if prefix else 0
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            while todo:
                folder=todo.pop(); count+=1
                if count>MAX_ENTRIES or folder.count('/')-p.count('/')>32: raise core.SyncError('文件夹过大，请逐个下载')
                z.writestr(folder[offset:]+'/',b'')
                for item in sm.children(storage,folder):
                    q=sm.path(item['path'])
                    if any(part.startswith('.ipsync-sync-workspace-') for part in q.split('/')):continue
                    if q.rpartition('/')[0]!=folder: raise core.SyncError('目录路径无效')
                    if item['directory']:
                        todo.append(q)
                        if len(todo)+count>MAX_ENTRIES: raise core.SyncError('文件夹过大，请逐个下载')
                    else:
                        count+=1
                        if count>MAX_ENTRIES: raise core.SyncError('文件夹过大，请逐个下载')
                        storage.max_bytes=remaining
                        raw,_=storage.read(q);remaining-=len(raw)
                        z.writestr(q[offset:],raw)
        return out.getvalue()

    @staticmethod
    def sheet_preview(raw):
        # Bound expanded XML and output; formulas are never executed.
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist()
            if len(infos)>1000:raise core.SyncError('表格内部条目过多')
            core.check_file_memory(sum(i.file_size for i in infos),multiplier=6)
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        parts=['<p class="muted">在线预览：最多 3 张工作表，每张 100 行、40 列；不会执行公式。</p>']
        try:
            for ws in wb.worksheets[:3]:
                parts.append('<h3>'+html.escape(ws.title)+'</h3><div class="sheet"><table>')
                for row in ws.iter_rows(max_row=min(ws.max_row or 100,100),max_col=min(ws.max_column or 40,40),values_only=True):
                    parts.append('<tr>'+''.join('<td>'+html.escape(str(v if v is not None else '')[:1000])+'</td>' for v in row)+'</tr>')
                parts.append('</table></div>')
        finally:wb.close()
        return ''.join(parts)

    def serve(self,token,query,cookie=''):
        e=self.get(token)
        if e is None:return 404,self.page('分享已失效','<p>链接已过期或被撤销。</p>'),'text/html; charset=utf-8',None
        args=parse_qs(query,keep_blank_values=True,max_num_fields=3)
        if set(args)-{'path','download','read'} or any(len(v)!=1 for v in args.values()) or any(args.get(k,['0'])[0] not in ('0','1') for k in ('download','read')):
            raise core.SyncError('分享请求无效')
        if not self.authorized(token,e,cookie):return self.locked(token,query)
        rel=args.get('path',[''])[0];download=args.get('download',['0'])[0]=='1';read=args.get('read',['0'])[0]=='1';perms=set(e['permissions'])
        if download and read or download and 'download' not in perms or read and 'read' not in perms or rel and 'view' not in perms:
            return 403,self.page('没有访问权限','<p>分享者未开启此操作。</p>'),'text/html; charset=utf-8',None
        service=e['scope']['service'];cfg=sm.saved(self.console,e['scope'],service)
        if not matches_config_digest(cfg,service,e['config_digest']) or service=='server' and not cfg.get('public_links'): raise core.SyncError('连接配置已变化，分享已失效')
        if not self.slots.acquire(blocking=False):raise core.SyncError('分享访问繁忙，请稍后重试')
        try:
            with (sm.manual_storage(self.console,service,cfg,max_bytes=MAX_BYTES) if service=='netdisk' else sm.ManagedStorage(service,cfg,self.console.data,max_bytes=MAX_BYTES)) as storage:
                p,item=self.target(storage,e,rel);name=PurePosixPath(p).name
                if download:
                    if e.get('max_downloads',0) and e.get('downloads',0)>=e['max_downloads']:raise core.SyncError('分享下载次数已用尽')
                    limit=core.webdav_download_limit(cfg) if service=='webdav' else float('inf')
                    payload=sm.download_payload(storage,p,item['directory'],limit)
                    try:self.count_access(token,True)
                    except BaseException:payload.close();raise
                    return 200,payload,'application/zip' if item['directory'] else 'application/octet-stream',name+('.zip' if item['directory'] else '')
                self.count_access(token)
                def url(q='',op=''):
                    values={'path':q}
                    if op:values[op]='1'
                    return html.escape('/share/'+token+'?'+urlencode(values),quote=True)
                esc=html.escape
                parts=['<p>'+''.join('<span class="badge">'+{'view':'查看','download':'下载','read':'在线读取'}[k]+'</span>' for k in ('view','download','read') if k in perms)+'</p><div class="tools">']
                if rel:parts.append('<a class="btn secondary" href="'+url(rel.rpartition('/')[0])+'">← 上一级</a>')
                if 'download' in perms:parts.append('<a class="btn" href="'+url(rel,'download')+'">'+('下载文件夹 ZIP' if item['directory'] else '下载原文件')+'</a>')
                if 'read' in perms and not item['directory'] and not read:parts.append('<a class="btn secondary" href="'+url(rel,'read')+'">在线读取</a>')
                parts.append('</div>')
                if item['directory'] and 'view' in perms:
                    rows=[x for x in sm.children(storage,p) if not x['name'].startswith('.ipsync-sync-workspace-')]
                    if len(rows)>MAX_ENTRIES:raise core.SyncError('目录过大，请联系分享者')
                    parts.append('<p class="muted">'+str(len(rows))+' 项 · 文件夹与文件</p>')
                    for child in sorted(rows,key=lambda x:(not x['directory'],x['name'].casefold())):
                        q=sm.path(child['path'])
                        if q.rpartition('/')[0]!=p:raise core.SyncError('目录路径无效')
                        sub=q[len(e['path'])+1:]
                        parts.append('<div class="row"><div><a href="'+url(sub)+'">'+('📁 ' if child['directory'] else '📄 ')+esc(child['name'])+'</a></div><div class="actions">')
                        if 'read' in perms and not child['directory']:parts.append('<a href="'+url(sub,'read')+'">读取</a>')
                        if 'download' in perms:parts.append('<a href="'+url(sub,'download')+'">下载</a>')
                        parts.append('</div></div>')
                    if not rows:parts.append('<p class="muted">此文件夹为空。</p>')
                elif not item['directory']:
                    if 'view' in perms:parts.append('<p class="muted">文件类型：'+esc(PurePosixPath(name).suffix.upper().lstrip('.') or '文件')+'</p>')
                    if read:
                        ext=PurePosixPath(name).suffix.lower()
                        if ext not in TEXT_EXT and ext not in IMAGE_TYPES and ext not in SHEET_EXT:parts.append('<p class="muted">暂不支持此文件类型在线读取。</p>')
                        else:
                            if ext in TEXT_EXT or ext in IMAGE_TYPES:
                                return 200,sm.download_payload(storage,p),'text/plain; charset=utf-8' if ext in TEXT_EXT else IMAGE_TYPES[ext],None
                            raw,_=storage.read(p);parts.append(self.sheet_preview(raw))
                expiry='永久有效' if e['expires'] is None else '有效至 '+time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(e['expires']))
                return 200,self.page(name,''.join(parts),footer=expiry+' · IP Sync · 只读分享'),'text/html; charset=utf-8',None
        finally:self.slots.release()
