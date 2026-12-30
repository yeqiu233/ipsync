"""Opt-in external editors. Capabilities are restricted to one existing file.
No remote storage credentials are sent to an editor. All saves are version checked.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import io
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import requests
import storage_locks
import main as core
import storage_manager as sm
import monaco_install
import editor_assets
import file_manage as fm
import yaml
import markdown_preview

# ONLYOFFICE can view legacy, macro and template formats, but exporting to a
# different format must never overwrite the source file.
OFFICE_EDITABLE = {'.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.csv', '.pdf'}
OFFICE = {**dict.fromkeys('.doc .docx .docm .dot .dotx .dotm .odt .ott .rtf .fodt .sxw .stw .wps .wpt'.split(),'word'),
          **dict.fromkeys('.xls .xlsx .xlsm .xlsb .xlt .xltx .xltm .ods .ots .fods .sxc .csv .tsv .et .ett'.split(),'cell'),
          **dict.fromkeys('.ppt .pptx .pptm .pot .potx .potm .pps .ppsx .ppsm  .odp .otp .fodp .sxi .dps .dpt'.split(),'slide'), '.pdf':'pdf'}
# Desktop WPS can edit common binary Office formats without a server-side conversion.
WPS_CAP = 256*1024*1024
WPS_EDITABLE = OFFICE_EDITABLE | {'.doc','.xls','.ppt','.rtf','.tsv'}
ODF_MIME = {'.odt':b'application/vnd.oasis.opendocument.text','.ods':b'application/vnd.oasis.opendocument.spreadsheet','.odp':b'application/vnd.oasis.opendocument.presentation'}
TEXT = set('.txt .md .csv .json .jsom .yaml .yml .sh .js .ts .jsx .tsx .py .html .htm .css .sql .xml .ini .toml .conf .log .java .cs .cpp .c .h .go .rs .kt .ps1 .bat .env .dockerfile .txt .log .properties .cfg .hxx .hpp .vue .svelte'.split())
LOCAL = TEXT | set('.doc .docx .xls .xlsx .xlsm .ppt .pptx .odt .ods .odp .rtf'.split())
TTL = 12*3600
MAX = float('inf')


def origin(value):
    if not isinstance(value,str) or len(value)>512 or re.search(r'[\s\x00-\x1f\x7f]',value):
        raise core.SyncError('服务地址无效')
    try:
        u=urlsplit(value)
        if u.scheme not in ('https','http') or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
            raise ValueError()
        port=u.port
        if not re.fullmatch(r'[A-Za-z0-9.:-]+',u.hostname): raise ValueError()
        host='['+u.hostname.lower()+']' if ':' in u.hostname else u.hostname.lower()
        return u.scheme+'://'+host+(':'+str(port) if port and port!=(443 if u.scheme=='https' else 80) else '')
    except ValueError: raise core.SyncError('请填写 HTTP/HTTPS 服务根地址，不包含账号、路径或参数') from None


def b64(raw): return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')
def unb64(raw): return base64.urlsafe_b64decode(raw+'='*(-len(raw)%4))
def sign(obj,key):
    part=b64(b'{"alg":"HS256","typ":"JWT"}')+'.'+b64(json.dumps(obj,separators=(',',':'),ensure_ascii=False).encode())
    return part+'.'+b64(hmac.new(key.encode(),part.encode(),hashlib.sha256).digest())
def verify(token,key):
    try:
        if not isinstance(token,str) or len(token)>65536: raise ValueError()
        a,b,c=token.split('.')
        if json.loads(unb64(a)).get('alg')!='HS256' or not hmac.compare_digest(b64(hmac.new(key.encode(),(a+'.'+b).encode(),hashlib.sha256).digest()),c): raise ValueError()
        obj=json.loads(unb64(b))
        if not isinstance(obj,dict) or ('exp' in obj and float(obj['exp'])<time.time()): raise ValueError()
        return obj
    except Exception: raise core.SyncError('ONLYOFFICE 回调签名校验失败') from None


class Bridge:
    def __init__(self,console):
        self.console=console; self.lock=threading.RLock(); self.sessions={}
        self.assets=editor_assets.Assets(console.data)
        self.settings_path=console.data/'editor-bridge.json'
    def settings(self):
        if not self.settings_path.exists(): return {}
        return json.loads(self.settings_path.read_text('utf-8'))
    def monaco_root(self): return self.console.data/'monaco'/'vs'
    def public(self):
        s=self.settings()
        return {'office_url':s.get('office_url',''),'sync_url':s.get('sync_url',''),'jwt_set':bool(s.get('secret')),'office_enabled':bool(s.get('office_url') and s.get('sync_url') and s.get('secret')),'local_enabled':False, 'assets':self.assets.status(), 'monaco_ready':(self.monaco_root()/'loader.js').is_file() and (self.monaco_root()/'editor'/'editor.main.js').is_file()}
    def configure(self,obj):
        with self.lock:
            old=self.settings(); o=obj.get('office_url',''); u=obj.get('sync_url',''); key=obj.get('secret','') or old.get('secret','')
            if o: o=origin(o)
            if u: u=origin(u)
            if o and (not u or not isinstance(key,str) or not 16<=len(key)<=4096 or any(c in key for c in '\r\n\x00')):
                raise core.SyncError('启用 ONLYOFFICE 需要回调地址及至少16字符的 JWT 密钥')
            if o and o==u: raise core.SyncError('文档服务器和 IP Sync 必须使用不同的服务地址')
            if u and u.startswith('https:') and o and o.startswith('http:'): raise core.SyncError('HTTPS IP Sync 不应嵌入 HTTP 文档服务')
            if obj.get('clear_secret') is True:
                if o: raise core.SyncError('请先关闭 ONLYOFFICE')
                key=''
            core.atomic_write(self.settings_path,json.dumps({'office_url':o,'sync_url':u,'secret':key,'local_enabled':False}).encode())
            # Configuration changes revoke old capabilities.
            self.sessions.clear()
            return self.public()
    def get(self,token,kind=None):
        if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token): raise core.SyncError('编辑授权无效')
        s=self.sessions.get(token)
        if not s or s['expires']<time.monotonic() or (kind and s['kind']!=kind): raise core.SyncError('编辑授权已过期或已关闭，请重新打开文件')
        return s
    def storage(self,s):
        # A changed connection must not silently redirect an existing edit session.
        import file_workspace as ws
        cfg=ws.configuration(self.console,s['scope'])
        if s['scope']['service']=='netdisk':
            from netdisk_storage import revision
            changed=revision(cfg)!=revision(s['cfg'])
        else:changed=cfg!=s['cfg']
        if changed:raise core.SyncError('存储连接配置已变化，请重新打开文件')
        if s['scope']['service']=='local':
            storage=ws.adapter(self.console,s['scope'])
            storage._workspace_data=self.console.data
            ws.guarded_path(storage,s['path'])
            return storage
        return sm.manual_storage(self.console,s['scope']['service'],cfg,max_bytes=s['cap']) if s['scope']['service']=='netdisk' else sm.ManagedStorage(s['scope']['service'],cfg,self.console.data,max_bytes=s['cap'])
    def start(self,obj):
        import file_workspace as ws
        kind=obj.get('kind'); p=ws.path(obj.get('path','')); ext=Path(p).suffix.lower()
        settings=self.settings(); pub=self.public()
        if kind=='office' and (ext not in OFFICE or not pub['office_enabled']): raise core.SyncError('ONLYOFFICE 未配置或不支持此格式；请配置外部服务或下载原文件')
        if kind=='wps' and ext not in OFFICE:raise core.SyncError('此文件格式不支持本地 WPS')
        if kind=='monaco' and (ext not in TEXT or not pub['monaco_ready']): raise core.SyncError('Monaco 资源未安装或文件类型不支持')
        if kind in ('code','text') and ext not in TEXT and Path(p).name.lower() not in ('.env','dockerfile','makefile','.gitignore','.dockerignore'): raise core.SyncError('不支持的文本格式')
        if kind not in ('office','wps','monaco','code','text'): raise core.SyncError('未知编辑器')
        scope=ws.scope(obj)
        cfg=ws.configuration(self.console,scope);cap=WPS_CAP if kind=='wps' else float('inf')
        with self.lock,storage_locks.acquire(self.console,(scope['service'],cfg)),self.storage({'scope':scope,'cfg':cfg,'path':p,'cap':cap}) as storage:
            for k,v in list(self.sessions.items()):
                if v['expires']<time.monotonic(): self.sessions.pop(k,None)
            if len(self.sessions)>=32:
                for k,v in list(self.sessions.items()):
                    if v.get('finished_at'): self.sessions.pop(k,None)
            if len(self.sessions)>=32: raise core.SyncError('编辑会话过多，请关闭不再使用的会话')
            raw,version=fm.selected_read(storage,p,obj)
            if kind=='wps' and len(raw)>cap:raise core.SyncError('本地 WPS 编辑文件大小不能超过 256 MB')
            csv_encoding=None
            if kind in ('office','wps') and ext in ('.csv','.tsv'):
                try: _,csv_encoding=self.decode(raw)
                except core.SyncError: pass  # Other encodings can still be viewed in ONLYOFFICE.
            office_editable=((kind=='office' and ext in OFFICE_EDITABLE) or (kind=='wps' and ext in WPS_EDITABLE)) and (ext not in ('.csv','.tsv') or csv_encoding is not None)
            if scope['service']=='webdav' and (kind not in ('office','wps') or office_editable) and (not isinstance(version,str) or not re.fullmatch(r'"[^"\r\n]*"',version)):
                if kind=='wps' or kind=='office' and ext in ('.csv','.pdf'): office_editable=False
                else: raise core.SyncError('WebDAV 未提供强 ETag，无法安全回传')
            if kind not in ('office','wps'): self.decode(raw)
            token=secrets.token_urlsafe(32)
            s={'kind':kind,'path':p,'scope':scope,'cfg':cfg,'cap':cap,'digest':core.digest(raw),'version':version,'expires':time.monotonic()+TTL,'status':'已打开，等待保存','key':secrets.token_hex(24),'office':settings,'office_editable':office_editable,'csv_encoding':csv_encoding}
            self.sessions[token]=s
            return {'session':token,'name':p.rsplit('/',1)[-1],'cap':None if cap==float('inf') else cap}
    @staticmethod
    def decode(raw):
        for encoding in ('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8','gb18030'):
            try: text=raw.decode(encoding);break
            except UnicodeDecodeError: continue
        else: raise core.SyncError('无法识别文本编码')
        if '\x00' in text: raise core.SyncError('不是普通文本文件')
        return text,encoding
    def read(self,s):
        with storage_locks.acquire(self.console,(s['scope']['service'],s['cfg'])),self.storage(s) as storage:
            raw,v=storage.read(s['path'])
            if core.digest(raw)!=s['digest'] or v!=s['version']: raise core.SyncError('远程文件已变化，请重新打开；本地修改不会覆盖')
            return raw
    def save(self,s,raw):
        if len(raw)>s['cap']: raise core.SyncError('文件超过回传大小限制')
        with storage_locks.acquire(self.console,(s['scope']['service'],s['cfg'])),self.storage(s) as storage:
            import file_workspace as ws
            ws.path(s['path'])
            old,v=storage.read(s['path'])
            if core.digest(old)!=s['digest'] or v!=s['version']: raise core.SyncError('远程文件已变化，已拒绝覆盖，请保存本地副本')
            if old!=raw: storage.apply(s['path'],raw,v)
            actual,new=storage.read(s['path'])
            if actual!=raw: raise core.SyncError('保存结果校验失败，请刷新核对')
            s['digest']=core.digest(actual);s['version']=new;s['status']='已保存并核验 · '+time.strftime('%Y/%m/%d %H:%M:%S')
            return {'ok':True,'status':s['status'],'finished':bool(s.get('finished_at'))}
    def wps_metadata(self,s):
        name=s['path'].rsplit('/',1)[-1];ext=Path(name).suffix.lower()
        return {'name':name,'component':OFFICE[ext],'editable':bool(s.get('office_editable')),'max_bytes':WPS_CAP}
    def wps_save(self,s,raw):
        # Only the existing scoped file can be updated. Reject format changes,
        # stale source versions, and unsupported encodings before writes.
        ext=Path(s['path']).suffix.lower()
        if s['kind']!='wps' or not s.get('office_editable') or ext not in WPS_EDITABLE:raise core.SyncError('该文件仅可在 WPS 中查看，禁止回写')
        if len(raw)>WPS_CAP:raise core.SyncError('文件超过本地编辑大小限制')
        if ext in ('.csv','.tsv'):
            text,_=self.decode(raw)
            try:raw=text.encode(s['csv_encoding'])
            except UnicodeError:raise core.SyncError('无法保留原文件编码，已保留本地副本') from None
        elif ext=='.pdf':
            if not re.match(rb'%PDF-[12]\.\d',raw[:8]):raise core.SyncError('返回的不是 PDF，拒绝覆盖')
        elif ext in ('.doc','.xls','.ppt'):
            if not raw.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):raise core.SyncError('返回文件不是原始 Office 二进制格式，拒绝覆盖')
        elif ext=='.rtf':
            if not raw.lstrip().startswith(b'{\\rtf'):raise core.SyncError('返回的不是 RTF 文件，拒绝覆盖')
        else:
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    if ext in ODF_MIME:
                        info=archive.getinfo('mimetype')
                        if info.file_size>128 or archive.read(info)!=ODF_MIME[ext]:raise ValueError('format')
                    else:
                        archive.getinfo('[Content_Types].xml')
                        archive.getinfo({'.docx':'word/document.xml','.xlsx':'xl/workbook.xml','.pptx':'ppt/presentation.xml'}[ext])
            except (ValueError,KeyError,zipfile.BadZipFile):raise core.SyncError('返回文件格式与原文件不一致，拒绝覆盖') from None
        result=self.save(s,raw)
        s['expires']=time.monotonic()+TTL
        return result
    def office_read(self,s):
        d=s.setdefault('office_diagnostics',{})
        d['file_requests']=d.get('file_requests',0)+1
        try:
            raw=self.read(s)
        except Exception as exc:
            d['file_result']='读取失败：'+core.safe_error(exc)
            raise
        d['file_result']='原文件读取成功（%d 字节）'%len(raw)
        return raw
    def metadata(self,s):
        result={'name':s['path'].rsplit('/',1)[-1],'kind':s['kind'],'cap':None if s['cap']==float('inf') else s['cap'],'status':s['status'],'finished':bool(s.get('finished_at'))}
        if s['kind']=='office': result['office_diagnostics']=dict(s.get('office_diagnostics',{}))
        return result
    def office_config(self,s,token):
        settings=s['office']; name=s['path'].rsplit('/',1)[-1];ext=Path(name).suffix.lower();base=settings['sync_url']
        editable=s.get('office_editable',ext in OFFICE_EDITABLE)
        obj={'width':'100%','height':'100%','document':{'fileType':ext[1:],'key':s['key'],'title':name,'url':base+'/api/editor-office/file/'+token,'permissions':{'edit':editable,'download':True}},'documentType':OFFICE[ext],'editorConfig':{'mode':'edit' if editable else 'view','lang':'zh-CN','callbackUrl':base+'/api/editor-office/callback/'+token,'user':{'id':'ipsync','name':'IP Sync'},'customization':{'forcesave':editable}}}
        obj['token']=sign(obj,settings['secret']);return {'config':obj,'office_url':settings['office_url']}
    def handle(self,obj):
        action=obj.get('action')
        if action=='settings': return self.public() | {'secret':self.settings().get('secret','')}
        if action=='ensure_assets':
            self.assets.ensure(force=True);return self.public()
        if action=='test_office':
            # Test the current form URL, without changing saved settings or edit sessions.
            value=obj.get('office_url',self.settings().get('office_url',''))
            if not isinstance(value,str) or not value.strip():
                raise core.SyncError('请先填写 ONLYOFFICE 文档服务器根地址')
            url=origin(value.strip())
            started=time.monotonic()
            def result(ok,message,**extra):
                return {'ok':ok,'message':message,'endpoint':url+'/healthcheck',
                        'elapsed_ms':round((time.monotonic()-started)*1000),**extra}
            try:
                with requests.get(url+'/healthcheck',timeout=(5,10),allow_redirects=False,stream=True) as response:
                    status=response.status_code
                    if status!=200:
                        hint='；请检查反向代理是否直接转发 /healthcheck，不能跳转' if 300<=status<400 else '；请检查反向代理、访问限制和文档服务状态'
                        return result(False,f'健康检查返回 HTTP {status}'+hint,http_status=status)
                    body=bytearray()
                    for chunk in response.iter_content(128):
                        body.extend(chunk)
                        if len(body)>128 or time.monotonic()-started>15:
                            return result(False,'健康检查响应异常（内容过长或读取超时）',http_status=status)
                    if bytes(body).strip()!=b'true':
                        return result(False,'HTTP 200，但 /healthcheck 未返回 true；请检查是否转发到了 ONLYOFFICE，而非登录页或其他站点',http_status=status)
                    return result(True,'ONLYOFFICE 健康检查通过；JWT 和文件回调仍需实际打开文档验证',http_status=status)
            except requests.exceptions.SSLError:
                return result(False,'HTTPS 证书校验失败；请检查证书域名、有效期和完整证书链')
            except requests.exceptions.Timeout:
                return result(False,'连接或读取超时；请检查 IP Sync 容器到文档服务的网络和端口')
            except requests.exceptions.ConnectionError:
                return result(False,'无法连接或读取文档服务；请检查容器 DNS、网络、端口、防火墙及反向代理')
            except requests.RequestException:
                return result(False,'健康检查请求失败；请检查文档服务与反向代理')
        if action=='configure': return self.configure(obj) | {'secret':self.settings().get('secret','')}
        if action=='install_monaco':
            self.assets.ensure(force=True)
            return self.public()
        if action=='render_markdown':
            with self.lock:
                s=self.get(obj.get('session')); text=obj.get('text')
                if s['kind'] not in ('code','monaco','text') or Path(s['path']).suffix.lower()!='.md': raise core.SyncError('仅支持 Markdown 编辑会话')
                if not isinstance(text,str) or len(text)>s['cap'] or len(text.encode('utf-8'))>4*s['cap']: raise core.SyncError('文本大小无效')
            return {'html':markdown_preview.render(text)}
        if action=='start':
            with self.lock: return self.start(obj)
        with self.lock:
            token=obj.get('session');s=self.get(token)
            if action=='status': return self.metadata(s)
            if action=='close': self.sessions.pop(token,None);return {'ok':True}
            if action=='office_config' and s['kind']=='office': return self.office_config(s,token)
            if action=='text' and s['kind'] in ('monaco','code','text'):
                text,enc=self.decode(self.read(s));s['encoding']=enc
                return {'text':text,'name':self.metadata(s)['name'],'encoding':enc}
            if action=='validate' and s['kind'] in ('monaco','code','text'):
                text=obj.get('text');ext=Path(s['path']).suffix.lower()
                if not isinstance(text,str) or len(text)>s['cap']: raise core.SyncError('文本大小无效')
                try:
                    if ext in ('.json','.jsom'): json.loads(text,parse_constant=lambda value: (_ for _ in ()).throw(ValueError('不允许 '+value)))
                    elif ext in ('.yaml','.yml'):
                        for _ in yaml.parse(text,Loader=yaml.SafeLoader): pass
                except (ValueError,yaml.YAMLError,RecursionError) as exc: return {'ok':False,'error':str(exc)[:600]}
                return {'ok':True}
            if action=='save_text' and s['kind'] in ('monaco','code','text'):
                if 'encoding' not in s or not isinstance(obj.get('text'),str): raise core.SyncError('请先读取文件')
                try: raw=obj['text'].encode(s['encoding'])
                except UnicodeError: raise core.SyncError('字符无法用原编码保存，请复制草稿') from None
                return self.save(s,raw)
            raise core.SyncError('编辑操作无效')
    def callback(self,token,obj,auth):
        with self.lock:
            s=self.get(token,'office');key=s['office']['secret']
            d=s.setdefault('office_diagnostics',{})
            d['callback_requests']=d.get('callback_requests',0)+1
            try:
                signed=verify(auth.removeprefix('Bearer ') if auth.startswith('Bearer ') else obj.get('token'),key)
                payload=signed.get('payload',signed)
                if not isinstance(payload,dict) or payload.get('key')!=s['key'] or obj.get('key')!=s['key'] or payload.get('status')!=obj.get('status'): raise core.SyncError('回调与编辑会话不匹配')
                status=obj['status']
                d['callback_result']='签名通过，状态 %s'%status
                if s.get('finished_at'): return {'error':0} if status in (2,4) else {'error':1}
                if status in (2,6):
                    ext=Path(s['path']).suffix.lower()
                    if ext not in OFFICE_EDITABLE or not s.get('office_editable',ext in OFFICE_EDITABLE):raise core.SyncError('当前格式或连接只允许查看，不允许覆盖原文件')
                    returned=obj.get('filetype')
                    if returned is not None and (payload.get('filetype')!=returned or not isinstance(returned,str) or returned.lower().lstrip('.')!=ext[1:]):raise core.SyncError('文档服务器返回格式与原文件不一致，拒绝覆盖')
                    if (ext in ODF_MIME or ext=='.csv') and returned is None:raise core.SyncError('文档服务器未确认原始文件格式，拒绝覆盖')
                    url=obj.get('url')
                    if not isinstance(url,str) or payload.get('url')!=url: raise core.SyncError('回调下载地址未签名')
                    u=urlsplit(url)
                    if origin(u.scheme+'://'+u.netloc)!=s['office']['office_url'] or u.username or u.password or u.fragment: raise core.SyncError('回调文件地址不属于配置的文档服务器')
                    raw=bytearray()
                    with requests.get(url,timeout=(10,60),stream=True,allow_redirects=False) as r:
                        if r.status_code!=200: raise core.SyncError('文档服务器下载失败')
                        for chunk in r.iter_content(65536):
                            raw.extend(chunk)
                            if len(raw)>s['cap']: raise core.SyncError('文档超过存储大小限制')
                    if ext in ODF_MIME:
                        try:
                            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                                info=archive.getinfo('mimetype')
                                if info.file_size>128 or archive.read(info)!=ODF_MIME[ext]:raise ValueError('format')
                        except (ValueError,KeyError,zipfile.BadZipFile):raise core.SyncError('返回文档不是原始 ODF 格式，拒绝覆盖') from None
                    if ext=='.pdf' and not re.match(rb'%PDF-[12]\.\d',bytes(raw[:8])):
                        raise core.SyncError('文档服务器未返回有效 PDF，拒绝覆盖')
                    if ext=='.csv':
                        # A CSV callback must be explicitly signed as CSV, contain text,
                        # and be encodable in the original file encoding (including BOM).
                        if not s.get('csv_encoding'):raise core.SyncError('未确认原始 CSV 编码，拒绝覆盖')
                        text,_=self.decode(bytes(raw))
                        try: raw=text.encode(s['csv_encoding'])
                        except UnicodeError:raise core.SyncError('返回 CSV 无法按原文件编码保存，拒绝覆盖') from None
                    self.save(s,bytes(raw))
                    if status==2: s['finished_at']=time.monotonic()
                elif status==4: s['status']='文档已关闭，无待保存修改';s['finished_at']=time.monotonic()
                elif status in (3,7): s['status']='文档服务器报告保存失败'
                elif status not in (1,4): raise core.SyncError('未知文档状态')
                return {'error':0}
            except Exception as e:
                s['status']='回传失败：'+core.safe_error(e);d['callback_result']=s['status'];return {'error':1}
