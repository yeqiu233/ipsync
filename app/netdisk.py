"""Personal cloud-drive management, separate from WebDAV and sync jobs.

Baidu can explicitly opt into OpenList's public authorization service and
use Baidu's published file endpoints; website Cookie connections remain
compatible. Tianyi and Quark use their own authenticated website endpoints.
No CAPTCHA bypass or third-party service for website credentials.
"""
import html
from contextlib import contextmanager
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
import main as core
import file_browser as browse
import storage_locks

PROVIDERS={'baidu':'百度网盘','tianyi':'天翼云盘','quark':'夸克网盘'}
ROOTS={'baidu':'/','tianyi':'-11','quark':'0'}
MAX_ENTRIES=20000
MAX_JSON=8*1024*1024
MIN_FREE=128*1024*1024
DOWNLOAD_CHUNK=128*1024
OPENLIST_ENDPOINTS={
    'global':'https://api.oplist.org/baiduyun/renewapi',
    'china':'https://api-cn.oplist.org/baiduyun/renewapi',
}
BAIDU_EXPIRED={111,-6,20016,20017}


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

def legacy_baidu(cfg):
    # Never send a pre-1.14.38 private application token to OpenList.
    return cfg.get('provider')=='baidu' and cfg.get('auth_mode') not in ('cookie','openlist')

def public(ident,cfg):
    legacy=legacy_baidu(cfg);online=openlist_baidu(cfg)
    return {'id':ident,'provider':cfg['provider'],'label':cfg['label'],'root':cfg['root'],
            'authorization':'openlist' if online else 'cookie','has_credential':(bool(cfg.get('refresh_token')) if online else bool(cfg.get('credential'))) and not legacy,
            'has_cookie':not legacy and bool(cfg.get('web_cookie') if online else cfg.get('credential')),'needs_reauth':legacy,'has_user_agent':bool(cfg.get('user_agent')),
            'has_refresh':online and bool(cfg.get('refresh_token')),
            'openlist_region':cfg.get('openlist_region','global') if online else 'global'}

def connections(console):
    with console.lock:return [public(k,v) for k,v in records(console).items()]

def secret(value,label,maximum=16384):
    if not isinstance(value,str) or len(value)>maximum or any(ord(c)<32 or ord(c)==127 for c in value):fail(label+' 格式无效')
    return value.strip()

def opaque_token(value,label):
    value=secret(value,label,4096)
    if not re.fullmatch(r'[A-Za-z0-9._~+/-]{8,4096}={0,2}',value):fail(label+' 格式无效，请复制完整令牌')
    return value

def validate(obj,prev):
    if not isinstance(obj,dict):fail('网盘配置无效')
    provider=obj.get('provider',prev.get('provider'))
    if provider not in PROVIDERS:fail('请选择网盘类型')
    if prev and prev['provider']!=provider:fail('请新建连接以切换网盘类型')
    label=obj.get('label',prev.get('label') or PROVIDERS[provider])
    if not isinstance(label,str) or not label.strip() or len(label)>80 or any(ord(c)<32 for c in label):fail('连接名称无效')
    root=obj.get('root',prev.get('root',ROOTS[provider]))
    if not isinstance(root,str):fail('根目录无效')
    if provider=='baidu':
        root='/'+browse.directory(root)
    elif not re.fullmatch(r'-?[0-9]{1,25}' if provider=='tianyi' else r'[A-Za-z0-9_-]{1,128}',root):
        fail('网盘根目录 ID 无效')
    # Existing API callers continue using website Cookie unless explicitly
    # switching modes. Website credentials must never be sent to OpenList.
    mode=obj.get('auth_mode','openlist' if openlist_baidu(prev) else 'cookie')
    if mode not in ('cookie','openlist') or mode=='openlist' and provider!='baidu':fail('网盘授权方式无效')
    if mode=='openlist':
        region=obj.get('openlist_region',prev.get('openlist_region','global'))
        if region not in OPENLIST_ENDPOINTS:fail('请选择 OpenList 授权区')
        entered=secret(obj.get('refresh_token',''),'Refresh Token',4096)
        same=openlist_baidu(prev) and prev.get('openlist_region')==region
        refresh=opaque_token(entered or (prev.get('refresh_token','') if same else ''),'Refresh Token')
        keep=same and not entered
        result={'provider':provider,'label':label.strip(),'root':root,'auth_mode':'openlist','openlist_region':region,
                'credential':prev.get('credential','') if keep else '', 'refresh_token':refresh,
                'expires_at':prev.get('expires_at',0) if keep else 0}
        if keep and prev.get('web_cookie'):result['web_cookie']=prev['web_cookie']
        return result
    entered=secret(obj.get('credential',''),'网页 Cookie',32768)
    credential=entered or ('' if legacy_baidu(prev) or openlist_baidu(prev) else prev.get('credential',''))
    if not credential:fail('请先登录网盘，或手动填写网页 Cookie')
    if not re.search(r'[^;=\s]+=[^;]*',credential):fail('请输入网页 Cookie 的完整值')
    if provider=='baidu' and not re.search(r'(?:^|;\s*)(?:BDUSS(?:_BFESS)?|STOKEN(?:_BFESS)?)=[^;]+',credential):
        fail('百度网盘需要网页登录 Cookie，而不是开放平台 Access Token')
    user_agent=secret(obj.get('user_agent',''),'浏览器标识',512) or prev.get('user_agent','')
    # A replacement deliberately drops the obsolete OAuth app ID, refresh
    # token and secret from this connection. Other connections are untouched.
    return {'provider':provider,'label':label.strip(),'root':root,'credential':credential,
            'auth_mode':'cookie','user_agent':user_agent}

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

def check_url(url,domains):
    if isinstance(url,str) and url.startswith('//'):url='https:'+url
    try:
        u=urlsplit(url)
        if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or not u.hostname:raise ValueError()
        if not any(u.hostname==d or u.hostname.endswith('.'+d) for d in domains):raise ValueError()
    except (ValueError,TypeError):fail('网盘返回了不受信任的下载地址')
    return url

class Client:
    def __init__(self,cfg):
        if legacy_baidu(cfg):fail('旧版百度应用令牌需要重新授权，请选择 OpenList 公共授权或网页登录 Cookie')
        self.cfg=dict(cfg);self.provider=cfg['provider'];self.session=requests.Session();self._downloads=None;self._cancel_list=lambda:False;self.cache={};self._bdstoken=None;self.online=openlist_baidu(cfg)
        self.session.headers.update({'User-Agent':cfg.get('user_agent') or 'Mozilla/5.0','Accept':'application/json'})
    def __enter__(self):return self
    def __exit__(self,*_):
        try:self.session.close()
        finally:
            if self._downloads is not None:self._downloads.close()

    def refresh_openlist(self):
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

    def request(self,method,url,params=None,data=None,json_data=None,auth=True,retried=False,timeout=(10,45)):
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
        elif auth and self.provider=='quark':
            headers={'Cookie':self.cfg['credential'],'Referer':'https://pan.quark.cn/','Accept':'application/json, text/plain, */*'}
            params.update(pr='ucpro',fr='pc')
        try:
            with self.session.request(method,url,params=params,data=data,json=json_data,headers=headers,
                                      timeout=timeout,allow_redirects=False,stream=True) as response:
                if response.status_code!=200:fail('网盘请求失败 HTTP '+str(response.status_code)+'；请检查账号授权')
                raw=bytearray()
                for chunk in response.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw)>MAX_JSON:fail('网盘响应过大')
                try:result=json.loads(raw)
                except (ValueError,UnicodeError):fail('网盘返回非 JSON，登录可能已过期，请更新凭据')
                if auth and self.provider=='quark':
                    # Quark can rotate the web-session cookies in successful
                    # responses. Retain only provider-issued session updates.
                    replacements={k:response.cookies.get(k) for k in ('__puus','__pus') if response.cookies.get(k)}
                    if replacements:
                        parts=[v.strip() for v in self.cfg['credential'].split(';') if v.strip()]
                        for key,value in replacements.items():
                            parts=[v for v in parts if v.split('=',1)[0].strip()!=key]
                            parts.append(key+'='+secret(value,'Cookie',4096))
                        self.cfg['credential']='; '.join(parts)
        except requests.RequestException as exc:fail('网盘连接失败：'+type(exc).__name__)
        if not isinstance(result,dict):fail('网盘响应格式异常')
        if auth:
            code=result.get({'baidu':'errno','tianyi':'res_code','quark':'code'}[self.provider])
            if self.online and number(code) in BAIDU_EXPIRED and not retried:
                self.refresh_openlist()
                if method=='GET':
                    params.pop('access_token',None)
                    return self.request(method,url,params=params,data=data,json_data=json_data,auth=True,retried=True,timeout=timeout)
                fail('百度令牌已续期，请刷新目录后重新确认操作（未自动重试写入）')
            if number(code)!=0 or self.provider=='quark' and number(result.get('status'),200)>=400:
                fail(PROVIDERS[self.provider]+' 接口失败（'+code_text(code if code is not None else result.get('errorCode','unknown'))+'）；请检查权限、登录状态和网盘限制')
        return result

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
        return self.request(method,'https://drive.quark.cn/1/clouddrive/'+action,**kw)

    def _list(self,parent,remote):
        all_rows=[];seen=set()
        for page in range(1,MAX_ENTRIES+1):
            if self._cancel_list():fail('任务已暂停或取消')
            if self.provider=='baidu':
                params={'dir':remote,'order':'name','desc':0}
                params.update({'start':(page-1)*1000,'limit':1000,'web':'web'} if self.online else {'page':page,'num':1000,'showempty':0})
                batch=obj_list(self.baidu('GET','list',params=params).get('list'))
                rows=[]
                for x in batch:
                    if number(x.get('isdir')) not in (0,1):fail('百度网盘返回无效文件类型')
                    name=x.get('server_filename')
                    if x.get('path')!=remote.rstrip('/')+'/'+str(name):fail('百度网盘返回越界路径')
                    rows.append(entry(parent,name,x.get('fs_id'),number(x.get('isdir'))==1,number(x.get('size')),timestamp(x.get('server_mtime'))))
                end=len(batch)<1000
            elif self.provider=='tianyi':
                x=self.tianyi('GET','file/listFiles',params={'pageNum':page,'pageSize':60,'folderId':remote,'mediaType':0,'iconOption':0,'orderBy':'lastOpTime','descending':'false'}).get('fileListAO')
                if not isinstance(x,dict):fail('天翼云盘未返回文件列表，凭据可能已失效')
                folders=obj_list(x.get('folderList') or []);files=obj_list(x.get('fileList') or [])
                rows=[entry(parent,y.get('name'),y.get('id'),True,None,timestamp(y.get('lastOpTime'))) for y in folders]
                rows.extend(entry(parent,y.get('name'),y.get('id'),False,number(y.get('size')),timestamp(y.get('lastOpTime'))) for y in files)
                # Tianyi count may be page count or total depending on account.
                end=not rows or (len(rows)<60 and number(x.get('count'),len(rows))<=len(all_rows)+len(rows))
            else:
                x=self.quark('GET','file/sort',params={'pdir_fid':remote,'_page':page,'_size':100,'_fetch_total':1,'fetch_all_file':1,'fetch_risk_file_name':1,'_sort':'file_type:asc,file_name:asc'})
                data=x.get('data');meta=x.get('metadata')
                if not isinstance(data,dict) or not isinstance(meta,dict):fail('夸克网盘未返回文件列表')
                batch=obj_list(data.get('list'));rows=[]
                for y in batch:
                    if type(y.get('file')) is not bool:fail('夸克网盘返回无效文件类型')
                    rows.append(entry(parent,html.unescape(y['file_name']) if isinstance(y.get('file_name'),str) else None,y.get('fid'),not y['file'],number(y.get('size')),timestamp(y.get('updated_at'),True)))
                total=number(meta.get('_total'))
                if total is None or total<0:fail('夸克网盘文件分页信息异常')
                end=page*100>=total
                if not rows and not end:fail('夸克网盘目录列表不完整')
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
        else:self.quark('POST','file',json_data={'dir_init_lock':False,'dir_path':'','file_name':name,'pdir_fid':remote})
        self.cache.clear()

    def mutate(self,action,p,item_id,target=None):
        if not isinstance(item_id,str) or not item_id:fail('请刷新并选择要操作的网盘项目')
        row=self.lookup(p,item_id);p=row['path'];parent=p.rpartition('/')[0];name=row['name']
        if action in ('rename','move'):
            target=relative(target)
            if target==p or target.startswith(p+'/'):fail('不能移动到自身或子目录')
            dest,new,remote=self.check_target(target)
            if action=='rename' and dest!=parent or action=='move' and new!=name:fail('重命名必须在同目录，移动必须保留原名称')
        if self.provider=='baidu':
            if action=='delete':self.manager('delete',[self.absolute(p)])
            elif action=='rename':self.manager('rename',[{'path':self.absolute(p),'newname':new}])
            else:self.manager('move',[{'path':self.absolute(p),'dest':self.cfg['root'].rstrip('/')+'/'+dest,'newname':name,'ondup':'fail'}])
        elif self.provider=='tianyi':
            if action=='rename':
                if row['directory']:self.tianyi('POST','file/renameFolder',data={'folderId':row['id'],'destFolderName':new})
                else:self.tianyi('POST','file/renameFile',data={'fileId':row['id'],'destFileName':new})
            else:
                items=[{'fileId':row['id'],'fileName':name,'isFolder':int(row['directory'])}]
                self.tianyi('POST','batch/createBatchTask',data={'type':action.upper(),'targetFolderId':remote if action=='move' else '', 'taskInfos':json.dumps(items,ensure_ascii=False,separators=(',',':'))})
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
                url=check_url(items[0].get('dlink'),('baidu.com','baidupcs.com'))
                u=urlsplit(url);query=dict(parse_qsl(u.query,keep_blank_values=True));query['access_token']=self.cfg['credential']
                return urlunsplit((u.scheme,u.netloc,u.path,urlencode(query),u.fragment))
            # Only use the normal website's authorized download link. Never
            # emulate another client or bypass membership/download limits.
            result=self.baidu('GET','filemetas',params={'target':json.dumps([self.absolute(row['path'])],ensure_ascii=False),'dlink':1})
            items=obj_list(result.get('info'))
            if len(items)!=1 or str(items[0].get('fs_id'))!=row['id'] or items[0].get('path')!=self.absolute(row['path']):
                fail('百度网盘未提供匹配文件的网页下载地址')
            return check_url(items[0].get('dlink'),('baidu.com','baidupcs.com'))
        if self.provider=='tianyi':
            result=self.request('GET','https://cloud.189.cn/api/portal/getFileInfo.action',params={'fileId':row['id']})
            return result.get('downloadUrl') or result.get('fileDownloadUrl')
        result=self.quark('POST','file/download',json_data={'fids':[row['id']]})
        items=obj_list(result.get('data'))
        if len(items)!=1:fail('夸克网盘未提供下载地址')
        return items[0].get('download_url')

    def download_domains(self):
        return {'baidu':('baidu.com','baidupcs.com'),'tianyi':('189.cn','ctyun.cn','ctyuncdn.cn'),'quark':('quark.cn','myquark.cn','alicdn.com','aliyuncs.com')}[self.provider]

    @contextmanager
    def open_download_response(self,row,range_header=None,*,stop=lambda:False,timeout=(10,60)):
        """Open a provider GET without buffering; keep byte ranges on redirects."""
        def check():
            if stop():fail('任务已暂停或取消')
        check()
        size=row.get('size')
        if row.get('directory') or type(size) is not int or size<0:fail('请选择普通网盘文件')
        domains=self.download_domains()
        url=check_url(self.download_link(row),domains)
        if self._downloads is None:self._downloads=requests.Session()
        session=self._downloads
        try:
            for _ in range(6):
                check()
                host=urlsplit(url).hostname
                headers={'User-Agent':'pan.baidu.com' if self.online else self.cfg.get('user_agent') or 'Mozilla/5.0',
                         'Accept-Encoding':'identity'}
                if range_header:headers['Range']=range_header
                # Only explicit account credentials to the provider's own
                # authenticated origin; never forward cookies to signed CDNs.
                if self.provider=='baidu' and not self.online and (host in ('pan.baidu.com','pcs.baidu.com') or host.endswith('.pcs.baidu.com')):headers.update(Cookie=self.cfg['credential'],Referer='https://pan.baidu.com/')
                if self.provider=='tianyi' and (host=='cloud.189.cn' or host.endswith('.cloud.189.cn')):headers.update(Cookie=self.cfg['credential'],Referer='https://cloud.189.cn/')
                if self.provider=='quark' and (host=='quark.cn' or host.endswith('.quark.cn')):headers.update(Cookie=self.cfg['credential'],Referer='https://pan.quark.cn/')
                session.cookies.clear()
                with session.get(url,headers=headers,timeout=timeout,allow_redirects=False,stream=True) as response:
                    check()
                    if response.status_code in (301,302,303,307,308):
                        location=response.headers.get('Location')
                        if not location:fail('网盘下载重定向缺少目标')
                        url=check_url(urljoin(url,location),domains);continue
                    yield response,url
                    return
            fail('网盘下载重定向过多')
        except requests.RequestException as exc:
            fail('网盘下载连接失败：'+type(exc).__name__)
        finally:session.cookies.clear()

    def browser_safe_url(self,url):
        """Reject URLs that could expose saved account-wide authentication."""
        url=check_url(url,self.download_domains());u=urlsplit(url)
        if u.fragment:return False
        decoded=unquote(unquote(url))
        blocked={'access_token','accesstoken','refresh_token','refreshtoken','authorization','cookie','credential','bduss','stoken','ssotoken','sso_token','session','sessionid','auth_token','authtoken','token','password','passwd'}
        for key,value in parse_qsl(u.query,keep_blank_values=True):
            if key.lower().replace('-','_') in blocked:return False
        for name in ('credential','refresh_token','web_cookie'):
            v=self.cfg.get(name,'')
            if not isinstance(v,str) or not v:continue
            if v in decoded:return False
            if name!='refresh_token':
                for part in v.split(';'):
                    val=part.partition('=')[2].strip()
                    if len(val)>=4 and val in decoded:return False
        return True

    def browser_download_url(self,row):
        """Try an existing, file-specific provider URL with a cookie-free probe.

        A URL requiring access tokens, account cookies, custom headers, or
        returning anything other than the requested verified byte is not a
        browser direct link. Never return account credentials to the player.
        """
        size=row.get('size')
        if row.get('directory') or type(size) is not int or size<=0:return None
        with self.open_download_response(row,'bytes=0-0',timeout=(5,8)) as (response,url):
            if response.status_code not in (200,206) or not self.browser_safe_url(url):return None
        # A fresh session, generic browser UA, no provider cookies / Referer.
        with requests.Session() as anonymous:
            with anonymous.get(url,headers={'Range':'bytes=0-0','Accept-Encoding':'identity','User-Agent':'Mozilla/5.0'},timeout=(5,8),allow_redirects=False,stream=True) as response:
                if (response.status_code!=206 or response.headers.get('Content-Range')!=f'bytes 0-0/{size}'
                    or response.headers.get('Content-Length') not in (None,'1')
                    or response.headers.get('Content-Encoding','identity').lower()!='identity'
                    or response.headers.get('Content-Type','').split(';')[0].lower().strip() in ('text/html','application/xhtml+xml','application/json')):
                    return None
        return url

    def stream_download(self,row,write,limit=float('inf'),*,stop=lambda:False):
        """Deliver chunks directly to the caller, without a second local spool."""
        def check():
            if stop():fail('任务已暂停或取消')
        check()
        size=row.get('size')
        if row.get('directory') or type(size) is not int or size<0:fail('请选择普通网盘文件')
        if size>limit:fail('文件超过大小上限')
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

def manage(console,obj):
    action=obj.get('action')
    if action=='connections':return {'entries':connections(console)}
    if action=='save':
        ident=obj.get('id')
        if ident is not None and (not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident)):fail('网盘连接标识无效')
        with storage_locks.acquire(console,('netdisk',{})):
            with console.lock:
                all_cfg=records(console)
                if ident is not None and ident not in all_cfg:fail('网盘连接不存在')
                if ident is None and len(all_cfg)>=50:fail('最多50个网盘连接')
                ident=ident or secrets.token_hex(10);prev=all_cfg.get(ident,{})
                cfg=validate(obj.get('config'),prev);cfg['workspace_revision']=secrets.token_hex(16)
            if openlist_baidu(cfg) and not cfg['credential']:
                with Client(cfg) as c:cfg=c.refresh_openlist()
            with console.lock:
                all_cfg=records(console);all_cfg[ident]=cfg;persist(console,all_cfg)
        return {'ok':True,'entry':public(ident,cfg)}
    ident=obj.get('id',obj.get('profile_id'));cfg=saved(console,ident)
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
            # Passwords are never stored; OAuth tokens are not Cookies.
            online=openlist_baidu(cfg)
            kind=obj.get('kind','token' if online else 'cookie')
            if kind not in ('token','cookie'):fail('凭据类型无效')
            fields={}
            if kind=='token' and online:
                if cfg.get('credential'):fields['access_token']=cfg['credential']
                if cfg.get('refresh_token'):fields['refresh_token']=cfg['refresh_token']
            elif kind=='cookie':
                cookie=cfg.get('web_cookie') if online else cfg.get('credential')
                if cookie:fields['cookie']=cookie
                if not online and cfg.get('user_agent'):fields['user_agent']=cfg['user_agent']
            if not fields:fail('此连接尚未保存该类型登录凭据')
            return {'provider':cfg['provider'],'authorization':'openlist' if openlist_baidu(cfg) else 'cookie','fields':fields}
    if action=='remove_connection':
        if obj.get('confirm') is not True:fail('请确认移除连接')
        with storage_locks.acquire(console,('netdisk',cfg)),console.lock:
            all_cfg=records(console);all_cfg.pop(ident,None);persist(console,all_cfg)
        return {'ok':True}
    with storage_locks.acquire(console,('netdisk',cfg)),Client(cfg) as c:
        with console.lock:
            if records(console).get(ident)!=cfg:fail('连接配置已变化，请重新操作')
        try:
            if action=='quota':return c.quota()
            if action=='refresh_token':c.refresh_openlist();return {'ok':True,'entry':public(ident,c.cfg)}
            if action=='test':return {'ok':True,'count':len(c.list('')),'entry':public(ident,c.cfg)}
            if action=='list':return {'path':relative(obj.get('path',''),True),'entries':c.list(obj.get('path',''))}
            if action=='properties':
                if not isinstance(obj.get('item_id'),str) or not obj['item_id']:fail('请选择网盘文件')
                row=c.lookup(obj.get('path'),obj['item_id'])
                return {**row,'service':'netdisk'}
            if action=='download':return c.download(obj.get('path'),obj.get('item_id'))
            if action not in ('mkdir','rename','move','delete') or obj.get('confirm') is not True:fail('请确认网盘文件操作')
            if action=='mkdir':c.mkdir(obj.get('path'));return {'submitted':True}
            return c.mutate(action,obj.get('path'),obj.get('item_id'),obj.get('target'))
        finally:
            if c.cfg!=cfg:
                with console.lock:
                    all_cfg=records(console)
                    if all_cfg.get(ident)==cfg:
                        from netdisk_storage import revision
                        c.cfg['workspace_revision']=revision(cfg)
                        all_cfg[ident]=c.cfg;persist(console,all_cfg)
