"""Expiring read-only capabilities for saved WebDAV/GitHub paths."""
import html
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

MAX_BYTES = 100 * 1024 * 1024
MAX_ENTRIES = 2000


def duration(obj, default=120):
    minutes = obj.get('minutes', default)
    if type(minutes) is not int or not 1 <= minutes <= 43200:
        raise core.SyncError('有效期须为 1 至 43200 分钟（30 天）')
    return minutes * 60


class Shares:
    def __init__(self, console):
        self.console = console
        self.lock = threading.Lock()
        self.items = {}
        self.slots = threading.BoundedSemaphore(3)

    def prune(self):
        for key, entry in list(self.items.items()):
            if entry['expires'] <= time.time():
                del self.items[key]

    def manage(self, obj):
        action = obj.get('action')
        if action == 'revoke':
            token = obj.get('token')
            if not isinstance(token, str): raise core.SyncError('分享标识无效')
            with self.lock: self.items.pop(token, None)
            return {'ok': True}
        if action == 'list':
            with self.lock:
                self.prune()
                return {'entries': [self.public(k,e) for k,e in self.items.items()]}
        if action != 'create' or set(obj) - {'action','service','profile_id','owner','repo','branch','path','directory','minutes'}:
            raise core.SyncError('分享参数无效')
        service = obj.get('service')
        if service not in ('webdav','github','server') or type(obj.get('directory')) is not bool:
            raise core.SyncError('分享参数无效')
        p = sm.path(obj.get('path',''))
        seconds = duration(obj)
        cfg = sm.saved(self.console,obj,service)
        if service=='server' and not cfg.get('public_links'):raise core.SyncError('请先在服务器管理中启用外链分享')
        with sm.ManagedStorage(service,cfg,self.console.data,max_bytes=MAX_BYTES) as storage:
            entry = sm.find_entry(storage,p)
            if not entry or entry['directory'] != obj['directory']:
                raise core.SyncError('文件或文件夹不存在，请刷新')
        token = secrets.token_urlsafe(32)
        e = {'service':service,'cfg':cfg,'profile_id':obj.get('profile_id'),'path':p,'directory':obj['directory'],'expires':time.time()+seconds}
        with self.lock:
            self.prune()
            if len(self.items) >= 128: raise core.SyncError('分享数量已达上限，请撤销旧分享')
            self.items[token] = e
        return self.public(token,e)

    @staticmethod
    def public(token,e):
        return {'token':token,'url':'/share/'+token,'name':PurePosixPath(e['path']).name,'directory':e['directory'],'expires':int(e['expires'])}

    def get(self, token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token): return None
        with self.lock:
            self.prune()
            return self.items.get(token)

    @staticmethod
    def target(storage,e,rel):
        root=e['path']
        rel=sm.path(rel,root=True)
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
                    if q.rpartition('/')[0]!=folder: raise core.SyncError('目录路径无效')
                    if item['directory']:
                        todo.append(q)
                        if len(todo)+count>MAX_ENTRIES: raise core.SyncError('文件夹过大，请逐个下载')
                    else:
                        count+=1
                        if count>MAX_ENTRIES: raise core.SyncError('文件夹过大，请逐个下载')
                        storage.max_bytes=remaining
                        raw,_=storage.read(q);remaining-=len(raw)
                        if remaining<0: raise core.SyncError('文件夹超过 100 MB，请逐个下载')
                        z.writestr(q[offset:],raw)
        return out.getvalue()

    def serve(self, token, query):
        e=self.get(token)
        if e is None: return 404,b'\xe5\x88\x86\xe4\xba\xab\xe5\xb7\xb2\xe5\xa4\xb1\xe6\x95\x88','text/plain; charset=utf-8',None
        if e['service']=='server' and sm.saved(self.console,{'profile_id':e['profile_id']},'server')!=e['cfg']:raise core.SyncError('服务器配置已变化，分享已失效')
        args=parse_qs(query,keep_blank_values=True,max_num_fields=2)
        if set(args)-{'path','download'} or any(len(v)!=1 for v in args.values()) or args.get('download',['0'])[0] not in ('0','1'):
            raise core.SyncError('分享请求无效')
        rel=args.get('path',[''])[0];download=args.get('download',['0'])[0]=='1'
        if not self.slots.acquire(blocking=False): raise core.SyncError('分享下载繁忙，请稍后重试')
        try:
            with sm.ManagedStorage(e['service'],e['cfg'],self.console.data,max_bytes=MAX_BYTES) as storage:
                p,item=self.target(storage,e,rel)
                name=PurePosixPath(p).name
                if download:
                    if item['directory']: return 200,self.archive(storage,p),'application/zip',name+'.zip'
                    raw,_=storage.read(p);return 200,raw,'application/octet-stream',name
                def url(q='',dl=False):
                    return html.escape('/share/'+token+'?'+urlencode({'path':q,'download':'1' if dl else '0'}),quote=True)
                esc=html.escape
                parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>IP Sync 文件分享</title><style>body{font:15px/1.6 system-ui,sans-serif;background:#f4f6fa;color:#17243a;margin:0;padding:24px}main{max-width:760px;margin:auto;background:white;border:1px solid #e4e9f1;border-radius:16px;padding:24px}h1{font-size:22px;overflow-wrap:anywhere}a{color:#3659dc;text-decoration:none;overflow-wrap:anywhere}li{padding:12px 0;border-bottom:1px solid #e4e9f1;display:flex;justify-content:space-between;gap:16px}ul{padding:0;list-style:none}small{color:#69788c}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6fa;padding:12px}</style><main><small>IP Sync · 只读分享</small><h1>'+esc(name)+'</h1>']
                if rel:
                    parts.append('<p><a href="'+url(rel.rpartition('/')[0])+'">← 返回上一级</a></p>')
                if item['directory']:
                    parts.append('<p><a href="'+url(rel,True)+'">下载文件夹 ZIP（最多 100 MB）</a></p><ul>')
                    rows=sm.children(storage,p)
                    if len(rows)>MAX_ENTRIES: raise core.SyncError('目录过大，请联系分享者')
                    for child in sorted(rows,key=lambda x:(not x['directory'],x['name'].casefold())):
                        q=sm.path(child['path'])
                        if q.rpartition('/')[0]!=p: raise core.SyncError('目录路径无效')
                        sub=q[len(e['path'])+1:]
                        parts.append('<li><a href="'+url(sub)+'">'+('📁 ' if child['directory'] else '📄 ')+esc(child['name'])+'</a><a href="'+url(sub,True)+'">下载</a></li>')
                    parts.append('</ul>')
                else:
                    parts.append('<p><a href="'+url(rel,True)+'">下载原文件</a></p>')
                    if PurePosixPath(name).suffix.lower() in ('.txt','.md','.log','.json','.yaml','.yml','.csv','.ini','.conf') and 0 <= item.get('size',-1) <= 256*1024:
                        storage.max_bytes=256*1024;raw,_=storage.read(p)
                        parts.append('<pre>'+esc(raw.decode('utf-8',errors='replace'))+'</pre>')
                parts.append('<small>仅限有效期内访问，不允许修改原文件。</small></main></html>')
                return 200,''.join(parts).encode(),'text/html; charset=utf-8',None
        finally: self.slots.release()
