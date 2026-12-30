"""Bounded file manager. No file execution; optimistic writes and scoped paths."""
import base64
import io
import re
from datetime import date, datetime
from pathlib import Path
import zipfile
import time

import main as core
import file_browser as browse
import webdav_read
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell

TEXT = set('.txt .md .csv .sh .json .jsom .yaml .yml .log .js .ts .jsx .tsx .py .html .htm .css .sql .xml .ini .toml .conf .java .cs .cpp .c .h .go .rs .kt .ps1 .bat .env .dockerfile .properties .cfg .hxx .hpp .vue .svelte'.split())
EXCEL = {'.xls','.xlsx','.xlsm'}
EXT = TEXT | EXCEL
# Path.suffix is empty for Unix dotfiles and common extensionless configuration files.
TEXT_NAMES = {'.env':'.env','dockerfile':'.dockerfile','makefile':'.conf','.gitignore':'.conf','.dockerignore':'.conf'}
def file_suffix(path):
    return TEXT_NAMES.get(Path(path).name.lower(),Path(path).suffix.lower())
MAX = float('inf')
ROWS, COLS = 100, 40


def filename(value):
    path=browse.directory(value)
    if not path or file_suffix(path) not in EXT:
        raise core.SyncError('请选择支持的普通文件（TXT、MD、CSV、JSON、YAML、SH、Excel）')
    return path


def local_path(data,path):
    root=Path(data).resolve()/'local-tables'
    current=root
    if root.is_symlink(): raise core.SyncError('本地目录不能为符号链接')
    for part in path.split('/'):
        current=current/part
        if current.is_symlink(): raise core.SyncError('路径不能包含符号链接')
    if not current.resolve().is_relative_to(root.resolve()): raise core.SyncError('本地路径无效')
    return current


def local_list(data,folder):
    p=local_path(data,folder) if folder else Path(data).resolve()/'local-tables'
    if p.is_symlink(): raise core.SyncError('本地目录不能为符号链接')
    if not p.exists(): return []
    return [browse.entry((folder+'/' if folder else '')+x.name,x.is_dir()) for x in p.iterdir() if not x.is_symlink() and (x.is_dir() or x.is_file())]


def bounded(raw):
    return raw


def checked_xlsx(raw,ext):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist())>2000:
                raise core.SyncError('工作簿内部条目过多')
            core.check_file_memory(sum(i.file_size for i in z.infolist()),multiplier=8)
        return load_workbook(io.BytesIO(raw),keep_vba=ext=='.xlsm',data_only=False)
    except core.SyncError: raise
    except Exception: raise core.SyncError('无法解析工作簿，请检查文件格式') from None


def cell_display(v):
    if v is None: return ''
    if isinstance(v,(date,datetime)): return v.isoformat()
    if isinstance(v,bool): return 'TRUE' if v else 'FALSE'
    return str(v)


def describe(raw, path, sheet=0, start=1, limit=ROWS):
    ext=file_suffix(path)
    if ext in TEXT:
        for enc in ('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8','gb18030'):
            try: text=raw.decode(enc);break
            except UnicodeDecodeError: continue
        else: raise core.SyncError('无法识别文本编码，仅支持 UTF-8、GB18030')
        if '\x00' in text: raise core.SyncError('文件不是普通文本')
        return {'kind':'text','text':text,'encoding':enc,'editable':True}
    if type(sheet) is not int or sheet<0 or type(start) is not int or not 1<=start<=1048576 or type(limit) is not int or not 1<=limit<=500:
        raise core.SyncError('工作表或起始行无效')
    if ext=='.xls':
        import xlrd
        wb=xlrd.open_workbook(file_contents=raw,on_demand=True)
        try:
            names=wb.sheet_names()
            if sheet>=len(names): raise core.SyncError('工作表不存在')
            ws=wb.sheet_by_index(sheet)
            return {'kind':'sheet','editable':False,'sheets':names,'sheet':sheet,'start':start,'total_rows':ws.nrows,'total_cols':ws.ncols,'rows':[[cell_display(ws.cell_value(r,c)) for c in range(min(COLS,ws.ncols))] for r in range(start-1,min(ws.nrows,start-1+limit))]}
        finally: wb.release_resources()
    wb=checked_xlsx(raw,ext)
    try:
        if sheet>=len(wb.worksheets): raise core.SyncError('工作表不存在')
        ws=wb.worksheets[sheet]; nr=ws.max_row; nc=ws.max_column
        width=min(COLS,max(nc,16)); end=min(1048576,max(start+min(9,limit-1),min(nr,start+limit-1)))
        return {'kind':'sheet','editable':True,'sheets':wb.sheetnames,'sheet':sheet,'start':start,'total_rows':nr,'total_cols':nc,'rows':[[cell_display(ws.cell(r,c).value) for c in range(1,width+1)] for r in range(start,end+1)]}
    finally: wb.close()


def encode_text(obj,encoding):
    text=obj.get('text','')
    if not isinstance(text,str) or '\x00' in text: raise core.SyncError('文本格式无效')
    if encoding not in ('utf-8','utf-8-sig','gb18030'): raise core.SyncError('编码无效')
    try: return bounded(text.encode(encoding))
    except UnicodeEncodeError: raise core.SyncError('当前编码无法保存这些字符，请改用 UTF-8') from None


def workbook_bytes(wb):
    out=io.BytesIO(); wb.save(out); return bounded(out.getvalue())


def new_file(path,obj):
    ext=file_suffix(path)
    if ext in TEXT:return encode_text(obj,'utf-8')
    if ext=='.xlsx':
        wb=Workbook()
        try: return workbook_bytes(wb)
        finally: wb.close()
    raise core.SyncError('新建 Excel 仅支持 XLSX；旧 XLS 和宏工作簿需使用已有文件')


def create_payload(path,obj):
    # File-manager New File creates a real empty file regardless of suffix.
    # Legacy document-template pickers can still explicitly create a workbook.
    if obj.get('empty') is True:
        if obj.get('text') not in (None,''):raise core.SyncError('零字节文件不能包含初始内容')
        return b''
    ext=file_suffix(path)
    if ext in EXT:return new_file(path,obj)
    if not ext and 'text' in obj:return encode_text(obj,'utf-8')
    return b''


def change_sheet(raw,path,obj):
    ext=file_suffix(path)
    if ext not in ('.xlsx','.xlsm'): raise core.SyncError('旧 XLS 不支持直接保存，请先转换为 XLSX')
    changes=obj.get('changes'); sheet=obj.get('sheet',0)
    if not isinstance(changes,list) or len(changes)>4000 or type(sheet) is not int or sheet<0: raise core.SyncError('单元格修改无效')
    wb=checked_xlsx(raw,ext)
    try:
        if sheet>=len(wb.worksheets): raise core.SyncError('工作表不存在')
        for edit in changes:
            if not isinstance(edit,dict): raise core.SyncError('单元格修改无效')
            r,c,v=edit.get('row'),edit.get('col'),edit.get('value')
            if type(r) is not int or type(c) is not int or not 1<=r<=1048576 or not 1<=c<=COLS or not isinstance(v,str) or len(v)>32767 or '\x00' in v: raise core.SyncError('单元格内容或位置无效')
            target=edit.get('sheet',sheet)
            if type(target) is not int or not 0<=target<len(wb.worksheets): raise core.SyncError('工作表不存在')
            cell=wb.worksheets[target].cell(r,c)
            if isinstance(cell,MergedCell): raise core.SyncError('不能修改合并单元格的非起始位置')
            if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',v): raise core.SyncError('单元格包含非法控制字符')
            if v=='': cell.value=None
            elif v.startswith('='): cell.value=v
            elif v in ('TRUE','FALSE'): cell.value=v=='TRUE'
            elif re.fullmatch(r'-?(?:0|[1-9]\d*)(?:\.\d+)?',v) and len(v.replace('.','').lstrip('-'))<=15: cell.value=float(v) if '.' in v else int(v)
            else: cell.value=v; cell.data_type='s'
        return workbook_bytes(wb)
    finally: wb.close()


class Storage:
    def __init__(self,kind,cfg,data,max_bytes=MAX):
        self.kind=kind; self.cfg=cfg; self.data=data; self.max_bytes=max_bytes
        self.client=core.GitHub(cfg) if kind=='github' else core.WebDAV(cfg) if kind=='webdav' else None
    def __enter__(self): return self
    def __exit__(self,*_):
        if self.client: self.client.session.close()
    def bounded(self,raw):
        if len(raw)>self.max_bytes: raise core.SyncError("文件超过大小上限")
        return raw
    def read(self,path,missing=False):
        if self.kind=='local':
            p=local_path(self.data,path)
            if not p.exists() and missing: return None,None
            if not p.is_file(): raise core.SyncError('文件不存在或不是普通文件')
            with p.open('rb') as f:
                raw=bytearray();available=core.file_memory_available()
                for chunk in iter(lambda: f.read(65536), b''):
                    core.check_file_memory(len(raw)+len(chunk),multiplier=2,available=available)
                    raw.extend(chunk);self.bounded(raw)
                raw=bytes(raw)
            return raw,core.digest(raw)
        if self.kind=='github':
            raw,sha=self.client.read(path,missing)
            return (self.bounded(raw),sha) if sha else (None,None)
        url=core.source_url(self.cfg['url'],path)
        opts=dict(headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'},timeout=self.cfg['timeout'],verify=self.cfg['verify_ssl'])
        def consume(r,tag):
            if r.status_code!=200: raise core.SyncError(f'WebDAV 文件读取失败 HTTP {r.status_code}')
            raw=bytearray();available=core.file_memory_available()
            for chunk in r.iter_content(65536):
                core.check_file_memory(len(raw)+len(chunk),multiplier=2,available=available)
                raw.extend(chunk);self.bounded(raw)
            return bytes(raw),tag
        with self.client.session.get(url,**opts,allow_redirects=False,stream=True) as r:
            status=r.status_code
            if missing and status==404:return None,None
            if status==200:return consume(r,r.headers.get('ETag'))
            if status==204:return b'',r.headers.get('ETag')
        # AList and other cloud-backed DAV servers redirect file reads to
        # signed CDN URLs. Use only the guarded read transport; CDN ETags
        # are NOT valid origin write validators.
        if status in webdav_read.REDIRECTS:
            with webdav_read.open_read(self.client.session,url,**opts) as r:return consume(r,None)
        if status in (403,405):
            row=self.dav_file_metadata(path)
            if row is None and missing:return None,None
            if row and not row['directory'] and row.get('size')==0:return b'',row.get('etag')
        raise core.SyncError(f'WebDAV 文件读取失败 HTTP {status}')
    def dav_file_metadata(self,path):
        parent=path.rpartition('/')[0]
        return next((e for e in browse.webdav(self.cfg,parent,metadata=True,strict=True) if e['path']==path),None)
    def apply(self,path,raw,version,delete=False,create=False):
        if self.kind=='local':
            p=local_path(self.data,path)
            if create and p.parent==Path(self.data).resolve()/'local-tables': p.parent.mkdir(parents=True,exist_ok=True)
            if not p.parent.is_dir(): raise core.SyncError('请先选择已有目录')
            if create:
                try:
                    with p.open('xb') as f: f.write(raw)
                except FileExistsError: raise core.SyncError('文件已存在') from None
            elif delete: p.unlink()
            else: core.atomic_write(p,raw)
            return
        if self.kind=='github':
            cfg=self.cfg; client=self.client; url=client.endpoint(path)
            body={'message':'IP Sync: manage file','branch':cfg['branch']}
            if version: body['sha']=version
            if delete:
                # Same session/proxy and same SHA as the read.
                response=client.session.delete(url,json=body,timeout=cfg['timeout'],allow_redirects=False)
            else:
                body['content']=base64.b64encode(raw).decode('ascii');response=client.put(url,json=body,timeout=cfg['timeout'])
            if response.status_code not in (200,201): raise core.SyncError(f'GitHub 文件操作失败 HTTP {response.status_code}，请重新读取')
        else:
            if not create and (not isinstance(version,str) or not re.fullmatch(r'"[^"\r\n]*"',version)): raise core.SyncError('WebDAV 未提供强 ETag，无法安全修改或删除；请使用服务端文件管理器')
            if create and self.dav_file_metadata(path) is not None:raise core.SyncError('目标已存在，不允许覆盖')
            headers={'If-None-Match':'*'} if create else {'If-Match':version}
            if not delete:
                headers['Content-Type']='application/octet-stream'
                # Explicit framing for a genuine empty PUT, never add a BOM or newline.
                if create and raw==b'':headers['Content-Length']='0'
            method='DELETE' if delete else 'PUT'
            with self.client.session.request(method,core.source_url(self.cfg['url'],path),headers=headers,data=None if delete else raw,timeout=self.cfg['timeout'],verify=self.cfg['verify_ssl'],allow_redirects=False) as r:
                status=r.status_code
            if status not in (200,201,204):
                if create and raw==b'':
                    if status==405:
                        # AList may return 405 when its storage driver reports
                        # an error after publishing. Check before any fallback.
                        row=self.dav_file_metadata(path)
                        if row and not row['directory'] and row.get('size')==0:return
                        if row is not None:raise core.SyncError('WebDAV 目标出现同名项目，禁止覆盖')
                        def recheck():
                            if self.dav_file_metadata(path) is not None:raise core.SyncError('WebDAV 目标已存在，请刷新核对，禁止覆盖')
                        # NAS-native DAV has no /dav convention. First use
                        # standard RFC 4918 locking, independent of URL prefix.
                        try:
                            locked=webdav_read.dav_create_empty_with_lock(self.client.session,self.cfg,path,lambda:self.dav_file_metadata(path),recheck)
                        except core.SyncError as exc:
                            raise core.SyncError('WebDAV PUT HTTP 405；'+str(exc)) from None
                        if not locked:
                            # Only inspect AList/OpenList native API when the
                            # configured URL is a syntactic candidate. A plain
                            # NAS endpoint never needs an invented /dav path.
                            if not webdav_read.alist_delete_candidate(self.cfg):
                                raise core.SyncError('WebDAV PUT 创建 0 字节文件 HTTP 405；'+locked.reason)
                            try:
                                native=webdav_read.alist_create_empty(self.cfg,path,recheck)
                            except core.SyncError as exc:
                                row=self.dav_file_metadata(path)
                                if row and not row['directory'] and row.get('size')==0:return
                                raise core.SyncError('WebDAV PUT HTTP 405；'+str(exc)) from None
                            if not native:raise core.SyncError('WebDAV PUT 创建 0 字节文件 HTTP 405；'+locked.reason+'；'+getattr(native,'reason','服务端未提供兼容上传接口'))
                    else:raise core.SyncError(f'WebDAV PUT 创建 0 字节文件被服务端拒绝 HTTP {status}；请检查上传权限或底层存储是否支持空文件，未写入替代内容')
                else:raise core.SyncError(f'WebDAV 文件操作失败 HTTP {status}，请检查 PUT 写入权限、锁定或文件变化后重试')
            # Verify truly empty files by origin metadata: cloud-backed DAV
            # often cannot return a download link for an empty object.
            if create and raw==b'':
                for attempt in range(4):
                    row=self.dav_file_metadata(path)
                    if row is not None:
                        if row['directory'] or row.get('size') not in (None,0):raise core.SyncError('WebDAV 创建结果不是 0 字节普通文件，请刷新核对')
                        if row.get('size')==0:return
                        break # unknown size: verify by guarded GET below
                    if attempt<3:time.sleep(.25*(attempt+1))
                if row is None:raise core.SyncError('WebDAV 已接收创建请求，但目录尚未确认文件存在，请刷新核对')
        actual,_=self.read(path,True)
        if actual!=(None if delete else raw): raise core.SyncError('文件操作结果校验失败，请重新读取确认')


def edit_version(storage,raw,version):
    # For native cloud storage, the adapter version includes the provider file
    # ID and content hash. Bind it to the selected account revision as well.
    if getattr(storage,'kind',None)=='netdisk':
        from netdisk_storage import revision
        return core.digest((storage.cfg['_profile_id']+'\0'+revision(storage.cfg)+'\0'+version).encode())
    return core.digest(raw)


def selected_read(storage,path,obj):
    if getattr(storage,'kind',None)=='netdisk':
        return storage.read(path,item_id=obj.get('item_id'))
    return storage.read(path)


def operate(storage,obj):
    path=filename(obj.get('path','')); action=obj.get('action')
    if action=='stat':
        raw,version=selected_read(storage,path,obj); return {'version':edit_version(storage,raw,version),'size':len(raw),'path':path}
    if action=='read':
        raw,version=selected_read(storage,path,obj); return {**describe(raw,path,obj.get('sheet',0),obj.get('start',1),obj.get('limit',ROWS)),'version':edit_version(storage,raw,version),'path':path}
    if action not in ('create','save','delete') or obj.get('confirm') is not True: raise core.SyncError('文件操作未经确认')
    if action=='create':
        if storage.kind=='webdav':version=None
        else:
            raw,version=storage.read(path,True)
            if raw is not None: raise core.SyncError('文件已存在，请重新选择名称')
        storage.apply(path,new_file(path,obj),version,create=True)
    else:
        raw,version=selected_read(storage,path,obj)
        if obj.get('version')!=edit_version(storage,raw,version): raise core.SyncError('文件已被修改，请重新打开后再操作')
        if action=='delete': storage.apply(path,None,version,delete=True)
        else:
            ext=file_suffix(path); payload=encode_text(obj,obj.get('encoding','utf-8')) if ext in TEXT else change_sheet(raw,path,obj)
            if payload!=raw: storage.apply(path,payload,version)
    return {'ok':True}
