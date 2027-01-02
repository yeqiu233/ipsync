"""Native content uploads for personal netdisks.

No credential crosses to a provider other than its own documented endpoints.
Destination names are checked afresh before each commit; never retry writes
after ambiguous responses. All callers should hold the connection lock.
Protocols: Baidu official OpenAPI and conventional web multipart upload;
OpenList Cloud189 and Quark multipart drivers.
"""
import base64
import contextlib
import concurrent.futures
import threading
import hashlib
import hmac
import json
import mimetypes
import re
import secrets
import time
import uuid
from email.utils import formatdate
from urllib.parse import quote, quote_plus, unquote, urlsplit
from xml.sax.saxutils import escape

import requests
import netdisk as nd

MIB=1024*1024
MAX_PART=64*MIB
MAX_RESPONSE=MIB
OSS_UA='aliyun-sdk-js/6.6.1 Chrome 98.0.4758.80 on Windows 10 64-bit'
TIANYI_UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
TIANYI_SMALL_DIRECT=10*MIB
PCS='https://d.pcs.baidu.com/rest/2.0/pcs/superfile2'


def _fail(message):
    nd.fail(message)


def _check(stop):
    if stop():_fail('操作已取消')


def _read(file,n):
    data=file.read(n)
    if not isinstance(data,bytes) or len(data)!=n:
        _fail('上传源文件大小已变化')
    return data


def _hashes(file,size,part,stop):
    file.seek(0)
    md5=hashlib.md5();sha1=hashlib.sha1();first=hashlib.md5();blocks=[]
    remain=size
    while remain:
        _check(stop)
        data=_read(file,min(remain,part))
        if not blocks:first.update(data[:256*1024])
        md5.update(data);sha1.update(data)
        blocks.append(hashlib.md5(data).hexdigest())
        remain-=len(data)
    if file.read(1):_fail('上传源文件大小已变化')
    file.seek(0)
    return md5.hexdigest(),sha1.hexdigest(),first.hexdigest(),blocks


def _known(file,key,length):
    value=getattr(file,'rapid_hashes',{}).get(key)
    return value.lower() if isinstance(value,str) and re.fullmatch('[0-9a-fA-F]{'+str(length)+'}',value) else None

def _proof(file,start,length):
    if hasattr(file,'read_proof'):return file.read_proof(start,length)
    pos=file.tell()
    try:
        file.seek(start);return _read(file,length)
    finally:file.seek(pos)

def _rapid(file,progress,size):
    # A confirmed provider deduplication result, never inferred from elapsed time.
    try:file.rapid_used=size>0
    except (AttributeError,TypeError):pass
    progress(size)


def _dict(obj,label='网盘响应'):
    if not isinstance(obj,dict):_fail(label+'格式异常')
    return obj


def _string(obj,label,limit=4096):
    if not isinstance(obj,str) or not obj or len(obj)>limit or any(ord(c)<32 or ord(c)==127 for c in obj):
        _fail(label+'格式异常')
    return obj


class UploadHTTPError(nd.core.SyncError):
    def __init__(self,status,code='',stage=''):
        self.status=status
        self.code=code
        self.stage=stage
        super().__init__((stage+'：' if stage else '')+('网盘提交请求失败' if stage=='提交文件' else '网盘上传授权请求失败' if stage in ('初始化上传','获取分片授权','获取上传会话','获取上传密钥') else '网盘上传请求失败' if stage=='单文件上传' else '网盘分片请求失败')+' HTTP '+str(status)+(f' ({code})' if code else ''))


def _error_code(response):
    # Never include response bodies, signed URLs, credentials or signatures.
    known={'AccessDenied','SignatureDoesNotMatch','InvalidAccessKeyId','RequestTimeTooSkewed',
           'ExpiredToken','SecurityTokenExpired','InvalidSecurityToken','InvalidToken',
           'RequestExpired','InvalidPart','InvalidPartOrder','EntityTooSmall','NoSuchUpload',
           'InvalidSessionKey','Forbidden','AuthorizationFailure','AuthorizationPermissionMismatch',
           'InvalidArgument','InvalidPkId','InvalidSignature','UserInvalidOpenToken','SessionExpired',
           'FileAlreadyExists','UploadFileNotFound','FileDataNotExists','UploadFileNotComplete','DayFlowOverLimited'}
    try:
        raw=next(iter(response.iter_content(8192)),b'')[:8192]
        m=re.search(rb'<Code>\s*([A-Za-z0-9_-]{1,48})\s*</Code>',raw)
        code=m.group(1).decode() if m else ''
        if not code:
            obj=json.loads(raw)
            if isinstance(obj,dict):code=str(obj.get('code') or obj.get('errorCode') or obj.get('error_code') or obj.get('res_code') or obj.get('errno') or '')
        if code in known or re.fullmatch(r'-?[0-9]{1,10}',code):return code
    except (ValueError,TypeError,StopIteration,requests.RequestException):pass
    return ''


def _signed_part(send,stop):
    # Only retry a definitely rejected part. Never retry an ambiguous write,
    # upload initialization or final commit. The callback fetches a fresh URL/signature.
    for attempt in range(2):
        _check(stop)
        try:return send(attempt)
        except UploadHTTPError as exc:
            if attempt or exc.status not in (401,403):raise


def _parallel_parts(client,file,size,part,indexes,blocks,send,stop,progress,*,initial=0):
    """Independent numbered parts only. Read the seekable source on the
    coordinator, then send immutable, hash-verified payloads on bounded workers.
    Provider initialization, signing where necessary, and commit remain serial.
    Only explicitly rate-limited parts are replayed, never unknown writes."""
    indexes=list(indexes)
    # Requests' multipart encoder may temporarily make a second payload copy.
    width=min(nd.transfer_workers(client),len(indexes),max(1,nd.transfer_buffer_budget()//(2*max(1,part))))
    sent=initial;results={};cursor=0
    if not indexes:return results
    width=max(1,width)
    def payload(i):
        _check(stop);file.seek(i*part);raw=_read(file,min(part,max(0,size-i*part)))
        if size and hashlib.md5(raw).hexdigest()!=blocks[i]:_fail('上传源文件内容已变化')
        return raw
    def finish(i,reply):
        nonlocal sent
        results[i]=reply;sent+=min(part,max(0,size-i*part));progress(sent)
    def retry(i,raw):
        # 429 is a definite rejection. Honor backoff, retry this exact part
        # number once and reduce remaining concurrency to one connection.
        nd.transfer_backoff(stop,2)
        return send(i,raw)
    if width==1:
        for i in indexes:
            raw=payload(i)
            try:reply=send(i,raw)
            except UploadHTTPError as exc:
                if exc.status!=429:raise
                reply=retry(i,raw)
            finish(i,reply)
        return results
    with concurrent.futures.ThreadPoolExecutor(max_workers=width,thread_name_prefix='netdisk-part') as pool:
        while cursor<len(indexes):
            _check(stop);batch=indexes[cursor:cursor+width];cursor+=len(batch)
            # No producer prefetch beyond this memory-bounded batch.
            data={i:payload(i) for i in batch}
            futures={pool.submit(send,i,raw):i for i,raw in data.items()}
            limited=[];errors=[]
            for f in concurrent.futures.as_completed(futures):
                i=futures[f]
                try:reply=f.result()
                except UploadHTTPError as exc:
                    if exc.status==429:limited.append(i)
                    else:errors.append(exc)
                except Exception as exc:errors.append(exc)
                else:finish(i,reply)
            if errors:raise errors[0]
            if limited:
                width=1
                for i in limited:
                    _check(stop);finish(i,retry(i,data[i]))
            data.clear()
    return results


class UploadUnavailable(nd.core.SyncError):
    """Do not restart a whole upload after an explicit final rejection or ambiguous commit."""
    no_upload_retry=True


class UploadSessions:
    """Borrow isolated sessions. Only TLS connections persist; request
    credentials, cookies and signed URL parameters never cross hosts."""
    def __init__(self):
        self.lock=threading.RLock();self.idle={};self.closed=False
    @contextlib.contextmanager
    def borrow(self,url,headers,stop):
        from unified_cancel import RunControl,install_if_owned
        owner=stop if isinstance(stop,RunControl) else None
        auth=any(k.lower() in ('cookie','sessionkey') for k in headers)
        key=(urlsplit(url).hostname,owner,auth)
        with self.lock:
            if self.closed:_fail('上传连接已关闭')
            items=self.idle.get(key)
            session=items.pop() if items else None
            if items==[]:self.idle.pop(key,None)
        if session is None:
            session=requests.Session();session.trust_env=False
            install_if_owned(session,stop)
        # Explicit per-request headers only. Never retain Set-Cookie.
        session.cookies.clear()
        try:yield session
        finally:
            session.cookies.clear()
            with self.lock:
                if self.closed or sum(len(v) for v in self.idle.values())>=24:session.close()
                else:self.idle.setdefault(key,[]).append(session)
    def close(self):
        with self.lock:
            self.closed=True;sessions=[s for group in self.idle.values() for s in group];self.idle.clear()
        for session in sessions:session.close()


def _tianyi_transport(client,method,url,**kw):
    pool=getattr(client,'_upload_sessions',None)
    if pool is None:pool=client._upload_sessions=UploadSessions()
    return _transport(method,url,pool=pool,**kw)


def _tianyi_state(client):
    # Cache only within this client/account. A changed Cookie invalidates both
    # authorization and any learned compatibility route.
    fingerprint=hashlib.sha256(client.cfg['credential'].encode()).digest()
    state=getattr(client,'_tianyi_upload_state',None)
    if not state or state.get('fingerprint')!=fingerprint:
        state=client._tianyi_upload_state={'fingerprint':fingerprint,'lock':threading.RLock(),'rsa':{}}
        client._tianyi_small_direct=False
    return state


def _tianyi_session(client,stop,force=False):
    state=_tianyi_state(client)
    with state['lock']:
        if force or not state.get('session') or time.monotonic()>=state.get('session_deadline',0):
            session=_string(_tianyi_portal(client,'https://cloud.189.cn/v2/getUserBriefInfo.action',stop).get('sessionKey'),'天翼上传会话')
            if state.get('session')!=session:state['rsa'].clear()
            state.update(session=session,session_deadline=time.monotonic()+60)
        return state['session']


def _known_parts(file,size,part):
    info=getattr(file,'multipart_hashes',{}).get(part)
    md5=_known(file,'md5',32)
    if not isinstance(info,dict) or info.get('size')!=size or info.get('md5')!=md5 or not md5:return None
    blocks=info.get('blocks')
    if not isinstance(blocks,(list,tuple)) or len(blocks)!=(size+part-1)//part or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{32}',v) for v in blocks):return None
    return list(blocks)


def _transport(method,url,*,domains,exact=(),headers=None,params=None,data=None,files=None,want_json=False,stop=lambda:False,pool=None):
    """Isolated transport: no implicit account cookies or redirect forwarding."""
    _check(stop)
    try:url=nd.check_url(url,domains,exact)
    except nd.core.SyncError as exc:
        # This validation is shared with downloads; distinguish signed upload
        # URL failures without exposing the signed query or account headers.
        _fail(str(exc).replace('下载地址','上传地址').replace('初始下载服务','上传服务'))
    if urlsplit(url).fragment:_fail('网盘上传地址无效')
    headers=dict(headers or {})
    if method=='PUT' and data==b'' and files is None:headers['Content-Length']='0'
    try:
        with (pool.borrow(url,headers,stop) if pool else requests.Session()) as session:
            from unified_cancel import install_if_owned
            if not pool:install_if_owned(session,stop)
            # Do not obtain an ambient netrc account for provider storage URLs.
            session.trust_env=False
            with session.request(method,url,headers=headers or {},params=params,data=data,files=files,
                                 timeout=(10,120),allow_redirects=False,stream=True) as response:
                if not 200<=response.status_code<300:
                    path=urlsplit(url).path
                    stage={'/v2/getUserBriefInfo.action':'获取上传会话','/api/security/generateRsaKey.action':'获取上传密钥',
                           '/person/initMultiUpload':'初始化上传','/person/getMultiUploadUrls':'获取分片授权',
                           '/person/commitMultiUploadFile':'提交文件','/v1/DCIWebUploadAction':'单文件上传'}.get(path,'发送分片' if method=='PUT' or files else '提交上传')
                    raise UploadHTTPError(response.status_code,_error_code(response),stage)
                if not want_json:
                    # Consume bounded success bodies so keep-alive sockets can
                    # actually be reused. Larger replies are closed by context.
                    if pool:
                        length=0
                        for chunk in response.iter_content(65536):
                            length+=len(chunk)
                            if length>MAX_RESPONSE:break
                    return dict(response.headers)
                raw=bytearray()
                for chunk in response.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw)>MAX_RESPONSE:_fail('网盘上传响应过大')
                try:result=json.loads(raw)
                except (ValueError,UnicodeError):_fail('网盘上传接口未返回 JSON')
                return _dict(result)
    except requests.RequestException as exc:
        if urlsplit(url).path=='/person/commitMultiUploadFile':
            raise UploadUnavailable('天翼提交连接中断：'+type(exc).__name__+'；提交结果未确认，请刷新核对，不重复上传整个文件') from None
        _fail('网盘上传连接失败：'+type(exc).__name__)


def _fresh_target(client,path,expected):
    client.cache.clear()
    actual=client.check_target(path)
    if actual!=expected:_fail('上传目标目录已改变，请刷新并重试')


def _baidu(client,path,file,size,target,stop,progress):
    if not size and client.online:_fail('百度网盘开放 API 不支持 0 字节文件；不会写入替代内容')
    parent,name,remote=target
    part=4*MIB
    if size>2048*part and client.online:
        info=client.request('GET','https://pan.baidu.com/rest/2.0/xpan/nas',params={'method':'uinfo'})
        vip=nd.number(info.get('vip_type'),0)
        part={1:16*MIB,2:32*MIB}.get(vip,part)
    if size>2048*part:_fail('当前百度上传方式最多支持 2048 个分片，请拆分大文件')
    md5=_known(file,'md5',32) if 0<size<=part else None
    if md5:
        blocks=[md5];first=hashlib.md5(_proof(file,0,min(size,256*1024))).hexdigest() if client.online else None
    else:md5,_,first,blocks=_hashes(file,size,part,stop)
    if not size:blocks=[md5]
    form={'path':client.absolute(path),'size':size,'isdir':0,'rtype':0,
          'block_list':json.dumps(blocks,separators=(',',':'))}
    if not client.online:form['target_path']=remote.rstrip('/')+'/'
    _check(stop)
    _fresh_target(client,path,target)
    preform={**form,'autoinit':1}
    if client.online:preform.update({'content-md5':md5,'slice-md5':first})
    pre=client.baidu('POST','precreate',data=preform)
    kind=nd.number(pre.get('return_type'))
    if kind==2:
        _rapid(file,progress,size)
        return
    if kind!=1:_fail('百度网盘预上传未准备完成')
    upload_id=_string(pre.get('uploadid'),'百度上传标识')
    needed=pre.get('block_list')
    if not isinstance(needed,list):_fail('百度网盘未返回待上传分片')
    indexes=[]
    for x in needed:
        i=nd.number(x)
        if type(x) not in (str,int) or isinstance(x,bool) or i is None or i<0 or i>=len(blocks) or i in indexes:
            _fail('百度网盘返回异常的分片编号')
        indexes.append(i)
    sent=size-sum(min(part,size-i*part) for i in indexes)
    progress(sent)
    def send(i,payload):
        _check(stop)
        params={'method':'upload','type':'tmpfile','path':form['path'],'uploadid':upload_id,'partseq':i}
        headers={}
        if client.online:
            params['access_token']=client.cfg['credential']
            headers['User-Agent']='pan.baidu.com'
        else:
            params.update(app_id=250528,channel='chunlei',web=1,clienttype=0)
            headers={'Cookie':client.cfg['credential'],'Referer':'https://pan.baidu.com/','Origin':'https://pan.baidu.com',
                     'User-Agent':client.cfg.get('user_agent') or 'Mozilla/5.0'}
        result=_transport('POST',PCS,domains=('d.pcs.baidu.com',),headers=headers,params=params,
                          files={'file':(name,payload,'application/octet-stream')},want_json=True,stop=stop)
        if nd.number(result.get('errno'),0)!=0 or nd.number(result.get('error_code'),0)!=0 or result.get('md5')!=blocks[i]:
            _fail('百度网盘分片上传校验失败')
        return result
    _parallel_parts(client,file,size,part,indexes,blocks,send,stop,progress,initial=sent)
    _check(stop)
    _fresh_target(client,path,target)
    client.baidu('POST','create',data={**form,'uploadid':upload_id})


def _tianyi_portal(client,url,stop):
    headers={'Cookie':client.cfg['credential'],'Referer':'https://cloud.189.cn/',
             'Accept':'application/json;charset=UTF-8','User-Agent':client.cfg.get('user_agent') or TIANYI_UA}
    result=_tianyi_transport(client,'GET',url,domains=('cloud.189.cn',),headers=headers,params={'noCache':str(time.time_ns())},want_json=True,stop=stop)
    if nd.number(result.get('res_code'),0)!=0 or result.get('errorCode') not in (None,'',0,'0'):
        if any(str(result.get(k,'')).lower() in ('invalidsessionkey','userinvalidopentoken','sessionexpired','notlogin','loginexpired','401') for k in ('res_code','errorCode','error_code','code')):
            exc=nd.AuthExpired('天翼上传会话已失效，请重新授权')
            observe=getattr(client,'recovery_failure',None)
            if observe:observe(exc)
            raise exc
        _fail('天翼网盘上传授权无效，请更新登录态')
    return result


def _tianyi_sign(uri,form,session_key,pub_key,pk_id):
    # Standard AES/PKCS#7 and RSA PKCS#1 v1.5, as used by the provider's
    # upload API. No password is involved; use the authorized sessionKey.
    try:
        from cryptography.hazmat.primitives import padding,serialization
        from cryptography.hazmat.primitives.asymmetric import padding as rsa_padding,rsa
        from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    except ImportError:_fail('缺少 cryptography 依赖，无法使用天翼网盘分片上传')
    secret=secrets.token_hex(12)
    query='&'.join(str(k)+'='+str(v) for k,v in form.items()).encode('utf-8')
    pad=padding.PKCS7(128).padder()
    padded=pad.update(query)+pad.finalize()
    aes=Cipher(algorithms.AES(secret[:16].encode()),modes.ECB()).encryptor()
    params=(aes.update(padded)+aes.finalize()).hex()
    now=str(time.time_ns()//1_000_000)
    signature=hmac.new(secret.encode(),f'SessionKey={session_key}&Operate=GET&RequestURI={uri}&Date={now}&params={params}'.encode(),hashlib.sha1).hexdigest()
    try:
        key=serialization.load_der_public_key(base64.b64decode(pub_key,validate=True))
        if not isinstance(key,rsa.RSAPublicKey) or key.key_size<1024 or key.key_size>8192:raise ValueError()
        encrypted=base64.b64encode(key.encrypt(secret.encode(),rsa_padding.PKCS1v15())).decode()
    except (TypeError,ValueError):_fail('天翼网盘上传公钥无效')
    headers={'Accept':'application/json;charset=UTF-8','SessionKey':session_key,'Signature':signature,
             'X-Request-Date':now,'X-Request-ID':str(uuid.uuid4()),'EncryptionText':encrypted,'PkId':pk_id}
    return params,headers


def _tianyi_upload_headers(raw,size=None):
    if not isinstance(raw,str) or len(raw)>16384:_fail('天翼网盘上传签名响应无效')
    decoded=unquote(raw)
    out={};seen=set()
    for item in decoded.split('&'):
        k,sep,v=item.partition('=')
        low=k.lower()
        if not sep or low in seen or not re.fullmatch(r'[A-Za-z0-9-]{1,128}',k) or any(ord(c)<32 or ord(c)==127 for c in v):
            _fail('天翼网盘上传请求头无效')
        # Provider-scoped signed headers only, not cookies, Host, routing or
        # proxy settings. Do not trust a response to change the HTTP framing.
        if low=='content-length':
            if size is None or not re.fullmatch(r'[0-9]{1,12}',v) or int(v)!=size:_fail('天翼分片请求长度与实际数据不一致')
        elif low not in ('authorization','content-md5','content-type','date','cache-control') and not low.startswith(('x-cloud189-','x-amz-','x-oss-','x-ctyun-')):
            _fail('天翼网盘返回了不支持的上传请求头')
        out[k]=v;seen.add(low)
    if not out:_fail('天翼网盘上传请求头缺失')
    return out


def _tianyi_direct(client,path,target,session_key,file,size,expected_md5,stop):
    """Bounded legacy web single-file upload. No multipart commit is needed."""
    if size>TIANYI_SMALL_DIRECT:_fail('天翼单文件备用上传超过大小限制')
    parent,name,remote=target
    _check(stop);_fresh_target(client,path,target)
    file.seek(0);body=_read(file,size)
    digest=hashlib.md5(body).hexdigest()
    if expected_md5 and digest!=expected_md5:_fail('源文件内容已变化')
    result=_tianyi_transport(client,'POST','https://hb02.upload.cloud.189.cn/v1/DCIWebUploadAction',
        domains=('hb02.upload.cloud.189.cn',),
        headers={'Cookie':client.cfg['credential'],'Referer':'https://cloud.189.cn/',
                 'Origin':'https://cloud.189.cn','User-Agent':client.cfg.get('user_agent') or TIANYI_UA},
        data={'parentId':remote,'sessionKey':session_key,'opertype':'1','fname':name},
        files={'Filedata':(name,body,mimetypes.guess_type(name)[0] or 'application/octet-stream')},
        want_json=True,stop=stop)
    returned=result.get('MD5') or result.get('md5')
    if not isinstance(returned,str) or returned.lower()!=digest:
        _fail('天翼单文件上传未返回匹配的 MD5，请刷新核对，未重复提交')


def _tianyi_empty_direct(client,path,target,session_key,stop):
    import io
    return _tianyi_direct(client,path,target,session_key,io.BytesIO(),0,hashlib.md5(b'').hexdigest(),stop)


class TianyiAPIError(nd.core.SyncError):
    def __init__(self,stage,code):
        self.stage=stage;self.code=nd.code_text(code)
        super().__init__('天翼云盘'+stage+'失败（'+self.code+'）')


def _tianyi_rejected(exc):
    """Only definitely rejected auth/parameter requests, never timeouts/5xx."""
    if isinstance(exc,UploadHTTPError):return exc.status in (400,401,403)
    return isinstance(exc,TianyiAPIError) and exc.code.lower() in {
        'invalidsessionkey','userinvalidopentoken','sessionexpired','invalidpkid','invalidsignature',
        'invalidargument','accessdenied','forbidden','401','403'}


def _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
    """Reconcile explicit commit rejection before trying a second method.
    Never overwrite a newly visible same-name object; only an actual MD5 and
    exact size can turn a rejected commit into a confirmed successful one."""
    parent,name,remote=target
    for attempt in range(2):
        _check(stop);client.cache.clear()
        if client.directory(parent)!=remote:_fail('上传目标目录已改变，请刷新')
        row=next((e for e in client.list(parent) if e['name'].casefold()==name.casefold()),None)
        if row is not None:
            if row['name']==name and not row['directory'] and row.get('size')==size and str(row.get('md5','')).lower()==md5:
                return True
            raise UploadUnavailable('天翼提交响应异常后目标已出现同名项目，请刷新核对；未重复上传或覆盖')
        if attempt==0:nd.transfer_backoff(stop,.35)
    return False


def _tianyi_empty_visible(client,path,target,stop):
    # A provider can return an error after publishing the object. Verify
    # the same parent identity and actual size before considering another method.
    _check(stop);client.cache.clear()
    parent,name,remote=target
    if client.directory(parent)!=remote:_fail('上传目标目录已改变，请刷新')
    row=next((e for e in client.list(parent) if e['name'].casefold()==name.casefold()),None)
    if not row:return False
    if row['name']==name and not row['directory'] and row.get('size')==0:return True
    _fail('天翼目标出现同名项目，禁止覆盖')


def _tianyi(client,path,file,size,target,stop,progress):
    for attempt in range(2):
        session_key=_tianyi_session(client,stop,force=bool(attempt))
        if 0<size<=TIANYI_SMALL_DIRECT and getattr(client,'_tianyi_small_direct',False):
            md5=_known(file,'md5',32) or _hashes(file,size,TIANYI_SMALL_DIRECT,stop)[0]
            try:
                _tianyi_direct(client,path,target,session_key,file,size,md5,stop)
                progress(size);return
            except UploadHTTPError as exc:
                if exc.status not in (400,401,403,404,405,410,501,601):raise
                if _tianyi_confirm_or_absent(client,path,target,size,md5,stop):progress(size);return
                client._tianyi_small_direct=False
        try:
            return _tianyi_multipart(client,path,file,size,target,session_key,stop,progress)
        except (UploadHTTPError,TianyiAPIError) as exc:
            # Explicit initialization rejection may renew authorization once.
            # Final commit compatibility is handled within the same upload ID,
            # not by the outer initialization retry.
            status=getattr(exc,'status',None)
            if not attempt and exc.stage=='初始化上传' and (status in (401,403,511) or isinstance(exc,TianyiAPIError) and _tianyi_rejected(exc)):
                _fresh_target(client,path,target)
                _check(stop);file.seek(0)
                continue
            if size:raise
            if _tianyi_empty_visible(client,path,target,stop):progress(0);return
            if status not in (400,404,405,410,501,601):raise
            _tianyi_empty_direct(client,path,target,session_key,stop)
            progress(0);return


def _tianyi_multipart(client,path,file,size,target,session_key,stop,progress):
    parent,name,remote=target
    part=10*MIB
    if size>part*10000:_fail('天翼网盘文件分片数量过大')
    md5=_known(file,'md5',32) if size else None
    blocks=_known_parts(file,size,part) if md5 else None
    if md5 and size<=part:
        # The payload reader validates this single block during the actual
        # upload; another full MD5 read before that adds no protection.
        blocks=[md5]
    elif not md5 or blocks is None:
        md5,_,_,blocks=_hashes(file,size,part,stop)
    slice_md5=hashlib.md5('\n'.join(x.upper() for x in blocks).encode()).hexdigest() if size>part else md5
    state=_tianyi_state(client);key_lock=state['lock'];key_state=state['rsa']
    def rsa_key(force=False):
        with key_lock:
            if force or not key_state or time.monotonic()>=key_state['deadline']:
                key=_tianyi_portal(client,'https://cloud.189.cn/api/security/generateRsaKey.action',stop)
                expire=nd.number(key.get('expire'),0)
                # Website returns Unix milliseconds. Refresh before expiry;
                # older servers omit it, so avoid keeping one key for a long upload.
                lifetime=max(0,(expire-time.time()*1000)/1000-15) if expire>0 else 120
                key_state.update(pub=_string(key.get('pubKey'),'天翼上传公钥',16384),
                                 id=_string(key.get('pkId'),'天翼上传公钥标识'),
                                 deadline=time.monotonic()+lifetime)
            return key_state['pub'],key_state['id']
    def api(action,form,*,renew=False,cookie=False,session=None):
        _check(stop)
        uri='/person/'+action
        pub_key,pk_id=rsa_key(renew)
        params,headers=_tianyi_sign(uri,form,session or session_key,pub_key,pk_id)
        headers.update({'Referer':'https://cloud.189.cn/','Origin':'https://cloud.189.cn/','User-Agent':client.cfg.get('user_agent') or TIANYI_UA})
        # Only the exact official upload control endpoint gets web-cookie
        # context on an explicit auth rejection. Never include it on PUT URLs.
        if cookie:headers['Cookie']=client.cfg['credential']
        result=_tianyi_transport(client,'GET','https://upload.cloud.189.cn'+uri,domains=('upload.cloud.189.cn',),headers=headers,
                          params={'params':params},want_json=True,stop=stop)
        if result.get('code')!='SUCCESS':
            stage={'initMultiUpload':'初始化上传','getMultiUploadUrls':'获取分片授权','commitMultiUploadFile':'提交文件'}[action]
            raise TianyiAPIError(stage,result.get('code','unknown'))
        return result
    init={'parentFolderId':remote,'fileName':quote(name,safe=''),'fileSize':size,'sliceSize':part,
          'fileMd5':md5,'sliceMd5':slice_md5}
    pre=_dict(api('initMultiUpload',init).get('data'),'天翼预上传')
    upload_id=_string(pre.get('uploadFileId'),'天翼上传标识')
    exists=nd.number(pre.get('fileDataExists'),0)
    if exists!=1:
        if blocks is None:
            actual,_,_,blocks=_hashes(file,size,part,stop)
            if actual!=md5:_fail('源文件与网盘哈希不一致')
        if size==0:blocks=[md5]
        def send_part(index,payload):
            i=index+1;digest=blocks[index]
            part_info=str(i)+'-'+base64.b64encode(bytes.fromhex(digest)).decode()
            def send(attempt):
                response=api('getMultiUploadUrls',{'partInfo':part_info,'uploadFileId':upload_id},renew=bool(attempt),cookie=bool(attempt))
                upload=_dict(_dict(response.get('uploadUrls'),'天翼分片地址').get('partNumber_'+str(i)),'天翼分片')
                url=_string(upload.get('requestURL'),'天翼分片地址',16384)
                headers=_tianyi_upload_headers(upload.get('requestHeader'),len(payload))
                return _tianyi_transport(client,'PUT',url,domains=('189.cn','ctyun.cn','ctyuncdn.cn'),exact=nd.DOWNLOAD_EXACT['tianyi'],headers=headers,data=payload,stop=stop)
            try:return _signed_part(send,stop)
            except TianyiAPIError as exc:
                if not _tianyi_rejected(exc):raise
                return send(1)
        _parallel_parts(client,file,size,part,range(len(blocks)),blocks,send_part,stop,progress)
    _check(stop)
    _fresh_target(client,path,target)
    # Fresh destination: opertype=1 means create, not overwrite (3).
    # The pre-upload request already registered MD5/sliceMD5. Both the full
    # web commit and the minimal fast-upload commit use isLog=0 and create.
    commit={'uploadFileId':upload_id,'fileMd5':md5,'sliceMd5':slice_md5,'opertype':1,'isLog':0}
    if size:commit['lazyCheck']=1
    minimal_form={'uploadFileId':upload_id,'opertype':1,'isLog':0}
    preferred=bool(size and state.get('minimal_commit'))
    try:api('commitMultiUploadFile',minimal_form if preferred else commit,cookie=bool(state.get('commit_cookie')))
    except (UploadHTTPError,TianyiAPIError) as exc:
        status=getattr(exc,'status',0)
        if size and status==429:
            if not _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
                nd.transfer_backoff(stop,2)
                try:api('commitMultiUploadFile',minimal_form if preferred else commit,cookie=bool(state.get('commit_cookie')))
                except (UploadHTTPError,TianyiAPIError) as limited:
                    raise UploadUnavailable('天翼提交受限，未重新发送已完成分片：'+str(limited)) from None
            if exists==1:_rapid(file,progress,size)
            else:progress(size)
            return
        if size and status>=500 and status!=511:
            if _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
                if exists==1:_rapid(file,progress,size)
                else:progress(size)
                return
            raise UploadUnavailable('天翼提交结果未确认：'+str(exc)+'；未重新上传整个文件') from None
        if not size or not _tianyi_rejected(exc):raise
        if _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
            if exists==1:_rapid(file,progress,size)
            else:progress(size)
            return
        # Retry the same upload ID, never the data parts. Renew session
        # credentials and RSA key in case they expired during upload.
        fresh_session=_tianyi_session(client,stop,force=True)
        _fresh_target(client,path,target)
        try:
            api('commitMultiUploadFile',commit,renew=True,cookie=True,session=fresh_session)
            state.update(commit_cookie=True,minimal_commit=False)
        except (UploadHTTPError,TianyiAPIError) as renewed:
            if not _tianyi_rejected(renewed):raise
            if _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
                if exists==1:_rapid(file,progress,size)
                else:progress(size)
                return
            # Some versions accept only uploadFileId/isLog/opertype after
            # a hash-bearing init (OpenList 189PC fast-upload commit shape).
            _fresh_target(client,path,target)
            try:
                api('commitMultiUploadFile',minimal_form,cookie=True,session=fresh_session)
                state.update(commit_cookie=True,minimal_commit=True)
            except (UploadHTTPError,TianyiAPIError) as minimal:
                if not _tianyi_rejected(minimal):raise
                if _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
                    if exists==1:_rapid(file,progress,size)
                    else:progress(size)
                    return
                if size>TIANYI_SMALL_DIRECT:raise UploadUnavailable('天翼兼容提交仍被拒绝：'+str(minimal)+'；未重新传输分片，可使用 OpenList WebDAV 线路') from None
                # Small backups can bypass multipart completely using the
                # same provider's original web single-file upload endpoint.
                try:
                    _tianyi_direct(client,path,target,fresh_session,file,size,md5,stop)
                except UploadHTTPError as direct_error:
                    if direct_error.status in (400,401,403,404,405,410,501,601) and _tianyi_confirm_or_absent(client,path,target,size,md5,stop):
                        progress(size);return
                    raise UploadUnavailable('天翼云盘：'+str(minimal)+'；备用单文件上传也被拒绝：'+str(direct_error)+'；可使用已授权的 OpenList WebDAV 线路')
                client._tianyi_small_direct=True
                progress(size);return
    if exists==1:_rapid(file,progress,size)
    else:progress(size)


def _quark_oss(pre):
    bucket=_string(pre.get('bucket'),'网盘上传存储桶')
    key=_string(pre.get('obj_key'),'网盘上传对象')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]',bucket) or not re.fullmatch(r'[A-Za-z0-9._/-]{1,1024}',key) or any(x in ('','.','..') for x in key.split('/')):
        _fail('网盘上传对象地址异常')
    raw=_string(pre.get('upload_url'),'网盘上传地址')
    try:
        u=urlsplit(raw)
        if u.scheme not in ('http','https') or u.username or u.password or u.port not in (None,80,443) or u.path not in ('','/') or u.query or u.fragment or not u.hostname:
            raise ValueError()
        host=u.hostname
    except ValueError:_fail('网盘上传地址异常')
    if host!='aliyuncs.com' and not host.endswith('.aliyuncs.com'):_fail('网盘上传地址不受信任')
    return 'https://'+bucket+'.'+host+'/'+quote(key,safe='/'),'/'+bucket+'/'+key


def _quark(client,path,file,size,target,stop,progress):
    parent,name,remote=target
    # Bound the number of hash-loop reads independently of provider chunks.
    if size>MAX_PART*10000:_fail('网盘文件分片数量过大')
    md5,sha1=_known(file,'md5',32),_known(file,'sha1',40)
    if not md5 or not sha1:md5,sha1,_,_=_hashes(file,size,4*MIB,stop)
    mime=mimetypes.guess_type(name)[0] or 'application/octet-stream'
    now=time.time_ns()//1_000_000
    _check(stop)
    _fresh_target(client,path,target)
    reply=client.quark('POST','file/upload/pre',json_data={'ccp_hash_update':True,'dir_name':'','file_name':name,
        'format_type':mime,'l_created_at':now,'l_updated_at':now,'pdir_fid':remote,'size':size,'same_path_reuse':False})
    pre=_dict(reply.get('data'),'网盘预上传')
    task_id=_string(pre.get('task_id'),'网盘任务标识')
    _check(stop)
    result=_dict(client.quark('POST','file/update/hash',json_data={'md5':md5,'sha1':sha1,'task_id':task_id}).get('data'),'网盘文件哈希')
    if result.get('finish') is True:
        _rapid(file,progress,size);return
    part=1 if not size else nd.number(_dict(reply.get('metadata'),'网盘上传参数').get('part_size'))
    if part is None or part<1 or part>MAX_PART or (size+part-1)//part>10000:_fail('网盘返回无效分片大小')
    # Recalculate each bounded provider chunk, and compare before sending.
    md5_check,sha1_check,_,blocks=_hashes(file,size,part,stop)
    if md5_check!=md5 or sha1_check!=sha1:_fail('上传源文件内容已变化')
    if not size:blocks=[md5]
    base,canonical=_quark_oss(pre)
    upload_id=_string(pre.get('upload_id'),'网盘上传标识')
    if not re.fullmatch(r'[A-Za-z0-9._~+/=-]+',upload_id):_fail('网盘上传标识无效')
    auth_info=_string(pre.get('auth_info'),'网盘上传认证')
    auth_lock=threading.Lock()
    def auth(meta):
        _check(stop)
        with auth_lock:
            _check(stop)
            result=_dict(client.quark('POST','file/upload/auth',json_data={'auth_info':auth_info,'auth_meta':meta,'task_id':task_id}).get('data'),'网盘签名')
            return _string(result.get('auth_key'),'网盘上传签名')
    def send_part(index,payload):
        i=index+1
        def send(attempt):
            date=formatdate(usegmt=True)
            meta=f'PUT\n\n{mime}\n{date}\nx-oss-date:{date}\nx-oss-user-agent:{OSS_UA}\n{canonical}?partNumber={i}&uploadId={upload_id}'
            headers={'Authorization':auth(meta),'Content-Type':mime,'Referer':'https://drive.uc.cn/' if client.provider=='uc' else 'https://pan.quark.cn/',
                     'x-oss-date':date,'x-oss-user-agent':OSS_UA}
            return _transport('PUT',base,domains=('aliyuncs.com',),headers=headers,params={'partNumber':i,'uploadId':upload_id},data=payload,stop=stop)
        result=_signed_part(send,stop)
        etag=next((v for k,v in result.items() if k.lower()=='etag'),None)
        if not isinstance(etag,str) or not re.fullmatch(r'(?:[A-Fa-f0-9]{32}|"[A-Fa-f0-9]{32}")',etag):_fail('网盘分片返回校验标识异常')
        return etag
    uploaded=_parallel_parts(client,file,size,part,range(len(blocks)),blocks,send_part,stop,progress)
    etags=[uploaded[i] for i in range(len(blocks))]
    _check(stop)
    _fresh_target(client,path,target)
    body=('<?xml version="1.0" encoding="UTF-8"?>\n<CompleteMultipartUpload>\n'+
          ''.join(f'<Part>\n<PartNumber>{i}</PartNumber>\n<ETag>{escape(etag)}</ETag>\n</Part>\n' for i,etag in enumerate(etags,1))+'</CompleteMultipartUpload>').encode()
    content_md5=base64.b64encode(hashlib.md5(body).digest()).decode()
    callback=_dict(pre.get('callback'),'网盘上传回调')
    # OSS, rather than this server, invokes the callback. Restrict it to the
    # fields returned by Quark, never use it as a local HTTP destination.
    callback={'callbackUrl':_string(callback.get('callbackUrl'),'网盘上传回调地址',8192),
              'callbackBody':_string(callback.get('callbackBody'),'网盘上传回调内容',8192)}
    cb=base64.b64encode(json.dumps(callback,separators=(',',':'),ensure_ascii=False).encode()).decode()
    date=formatdate(usegmt=True)
    meta=f'POST\n{content_md5}\napplication/xml\n{date}\nx-oss-callback:{cb}\nx-oss-date:{date}\nx-oss-user-agent:{OSS_UA}\n{canonical}?uploadId={upload_id}'
    headers={'Authorization':auth(meta),'Content-MD5':content_md5,'Content-Type':'application/xml','Referer':'https://drive.uc.cn/' if client.provider=='uc' else 'https://pan.quark.cn/',
             'x-oss-callback':cb,'x-oss-date':date,'x-oss-user-agent':OSS_UA}
    _transport('POST',base,domains=('aliyuncs.com',),headers=headers,params={'uploadId':upload_id},data=body,stop=stop)
    _check(stop)
    client.quark('POST','file/upload/finish',json_data={'obj_key':pre['obj_key'],'task_id':task_id})


def _aliyun(client,path,file,size,target,stop,progress):
    """Official OpenAPI multipart upload via per-file signed URLs."""
    parent,name,remote=target
    part=max(20*MIB,(size+9999)//10000)
    if part>MAX_PART:_fail('阿里云盘文件分片数量过大')
    count=max(1,(size+part-1)//part)
    parts=[{'part_number':i} for i in range(1,count+1)]
    drive=client.aliyun_drive();proof={};blocks=None;sha1=None
    if size and hasattr(file,'rapid_hashes'):
        sha1=_known(file,'sha1',40)
        if not sha1:_,sha1,_,blocks=_hashes(file,size,part,stop)
        client.ensure_access()
        offset=int(hashlib.md5(client.cfg['credential'].encode()).hexdigest()[:16],16)%size
        proof={'content_hash':sha1,'content_hash_name':'sha1','proof_version':'v1',
               'proof_code':base64.b64encode(_proof(file,offset,min(8,size-offset))).decode()}
    else:_,_,_,blocks=_hashes(file,size,part,stop)
    _check(stop);_fresh_target(client,path,target)
    created=client.aliyun('openFile/create',drive_id=drive,parent_file_id=remote,name=name,type='file',
                          check_name_mode='refuse',size=size,part_info_list=parts,**proof)
    if created.get('exist') is True:_fail('阿里云盘目标已存在，不允许覆盖')
    file_id=_string(created.get('file_id'),'阿里云盘文件 ID')
    if created.get('rapid_upload') is True:
        if size and not proof:_fail('阿里云盘返回未请求的秒传结果，请核对目标文件')
        _rapid(file,progress,size);return
    if blocks is None:
        _,actual,_,blocks=_hashes(file,size,part,stop)
        if actual!=sha1:_fail('源文件与网盘哈希不一致')
    # Some zero-byte objects are created immediately without an upload
    # session. The caller still verifies the visible file and exact size.
    if size==0 and not created.get('upload_id') and not created.get('part_info_list'):
        progress(0);return
    upload_id=_string(created.get('upload_id'),'阿里云盘上传 ID')
    def urls(result):
        out={}
        for row in nd.obj_list(result.get('part_info_list')):
            i=nd.number(row.get('part_number'))
            if i is None or i<1 or i>count or i in out:_fail('阿里云盘分片编号异常')
            out[i]=nd.check_url(row.get('upload_url'),('aliyundrive.net','aliyundrive.cloud','aliyundrive.com','alipan.com','aliyuncs.com'))
        if len(out)!=count:_fail('阿里云盘分片地址不完整')
        return out
    links=urls(created);issued=time.monotonic();url_lock=threading.Lock()
    def send_part(index,data):
        i=index+1
        def send(attempt):
            nonlocal links,issued
            with url_lock:
                _check(stop)
                if attempt or time.monotonic()-issued>45*60:
                    links=urls(client.aliyun('openFile/getUploadUrl',read=True,drive_id=drive,file_id=file_id,upload_id=upload_id,part_info_list=parts))
                    issued=time.monotonic()
                link=links[i]
                if nd.url_secrets(client.cfg,link):_fail('阿里云盘上传地址包含账号授权信息')
            return _transport('PUT',link,domains=('aliyundrive.net','aliyundrive.cloud','aliyundrive.com','alipan.com','aliyuncs.com'),data=data,stop=stop)
        return _signed_part(send,stop)
    _parallel_parts(client,file,size,part,range(count),blocks,send_part,stop,progress)
    _check(stop)
    client.aliyun('openFile/complete',drive_id=drive,file_id=file_id,upload_id=upload_id)


def _pan115(client,path,file,size,target,stop,progress):
    """115 official upload initiation + scoped, signed OSS transfer."""
    import xml.etree.ElementTree as ET
    parent,name,remote=target
    part=max(20*MIB,(size+9999)//10000)
    if part>MAX_PART:_fail('115 网盘文件分片数量过大')
    sha1=_known(file,'sha1',40);blocks=None
    if not sha1:_,sha1,_,blocks=_hashes(file,size,part,stop)
    first=hashlib.sha1(_proof(file,0,min(size,128*1024))).hexdigest().upper();file.seek(0)
    form={'file_name':name,'file_size':size,'target':'U_1_'+remote,'fileid':sha1.upper(),'preid':first}
    _fresh_target(client,path,target);_check(stop)
    pre=_dict(client.p115('POST','upload/init',data=form).get('data'),'115 预上传')
    for _ in range(4):
        if nd.number(pre.get('status')) not in (6,7,8):break
        m=re.fullmatch(r'([0-9]+)-([0-9]+)',str(pre.get('sign_check','')))
        if not m:_fail('115 文件校验范围无效')
        start,end=map(int,m.groups())
        if not 0<=start<=end<size or end-start+1>MAX_PART:_fail('115 文件校验范围无效')
        sign=hashlib.sha1(_proof(file,start,end-start+1)).hexdigest().upper();file.seek(0)
        _check(stop);_fresh_target(client,path,target)
        pre=_dict(client.p115('POST','upload/init',data={**form,'sign_key':_string(pre.get('sign_key'),'115 校验标识'),'sign_val':sign}).get('data'),'115 预上传')
    if nd.number(pre.get('status'))==2:_rapid(file,progress,size);return
    if nd.number(pre.get('status'))!=1:_fail('115 未完成预上传')
    if blocks is None:
        _,actual,_,blocks=_hashes(file,size,part,stop)
        if actual!=sha1:_fail('源文件与网盘哈希不一致')
    _check(stop)
    tok=_dict(client.p115('GET','upload/get_token').get('data'),'115 上传授权')
    raw=_string(pre.get('endpoint') or tok.get('endpoint'),'115 上传地址');u=urlsplit(raw if '://' in raw else 'https://'+raw)
    if u.scheme not in ('http','https') or not u.hostname or not re.fullmatch(r'oss(?:-[a-z0-9-]+)?\.aliyuncs\.com',u.hostname) or u.username or u.password or u.path not in ('','/') or u.query or u.fragment or u.port not in (None,80,443):_fail('115 OSS 地址异常')
    bucket=_string(pre.get('bucket'),'115 存储桶');key=_string(pre.get('object'),'115 上传对象',1024)
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]',bucket) or not re.fullmatch(r'[A-Za-z0-9._/-]{1,1024}',key) or any(x in ('','.','..') for x in key.split('/')):_fail('115 OSS 对象地址异常')
    base='https://'+bucket+'.'+u.hostname+'/'+quote(key,safe='/');resource='/'+bucket+'/'+key
    ak=_string(tok.get('AccessKeyId'),'115 上传密钥标识');secret_key=_string(tok.get('AccessKeySecret'),'115 上传密钥');security=_string(tok.get('SecurityToken'),'115 上传令牌',16384)
    callback=_dict(pre.get('callback'),'115 上传回调')
    cb={k:base64.b64encode(_string(callback.get(v),'115 上传回调',16384).encode()).decode() for k,v in [('x-oss-callback','callback'),('x-oss-callback-var','callback_var')]}
    def oss(method,query='',body=b'',final=False,xml=False):
        _check(stop);date=formatdate(usegmt=True);digest=base64.b64encode(hashlib.md5(body).digest()).decode() if body else '';ctype='application/xml' if final and query else 'application/octet-stream' if method=='PUT' else ''
        extra={'x-oss-security-token':security};extra.update(cb if final else {})
        canonical=''.join(k+':'+extra[k]+'\n' for k in sorted(extra))
        meta=f'{method}\n{digest}\n{ctype}\n{date}\n{canonical}{resource}'+('?' + query if query else '')
        h={'Date':date,'Authorization':'OSS '+ak+':'+base64.b64encode(hmac.new(secret_key.encode(),meta.encode(),hashlib.sha1).digest()).decode(),**extra}
        if digest:h['Content-MD5']=digest
        if ctype:h['Content-Type']=ctype
        url=base+('?' + query if query else '')
        if not xml:return _transport(method,url,domains=('aliyuncs.com',),headers=h,data=body,stop=stop)
        nd.check_url(url,('aliyuncs.com',))
        try:
            with requests.Session() as session:
                from unified_cancel import install_if_owned
                install_if_owned(session,stop)
                session.trust_env=False
                with session.request(method,url,headers=h,data=body,timeout=(10,120),allow_redirects=False,stream=True) as response:
                    if response.status_code!=200:_fail('115 OSS 上传初始化失败')
                    raw=bytearray()
                    for chunk in response.iter_content(65536):
                        _check(stop);raw.extend(chunk)
                        if len(raw)>MAX_RESPONSE:_fail('115 OSS 响应过大')
            return ET.fromstring(raw)
        except (requests.RequestException,ET.ParseError):_fail('115 OSS 初始化响应异常')
    if size<=part:
        payload=_read(file,size)
        if size and hashlib.md5(payload).hexdigest()!=blocks[0]:_fail('上传源文件内容已变化')
        _fresh_target(client,path,target);oss('PUT',body=payload,final=True);progress(size);return
    root=oss('POST','uploads',xml=True);uid=next((e.text for e in root.iter() if e.tag.rsplit('}',1)[-1]=='UploadId'),None)
    if not isinstance(uid,str) or not re.fullmatch(r'[A-Za-z0-9._~-]{1,1024}',uid):_fail('115 OSS 上传标识异常')
    def send_part(index,payload):
        i=index+1;digest=blocks[index]
        reply=oss('PUT',f'partNumber={i}&uploadId={uid}',payload)
        etag=next((v for k,v in reply.items() if k.lower()=='etag'),None)
        if not isinstance(etag,str) or etag.strip('"').lower()!=digest:_fail('115 OSS 分片校验失败')
        return etag
    uploaded=_parallel_parts(client,file,size,part,range(len(blocks)),blocks,send_part,stop,progress)
    etags=[uploaded[i] for i in range(len(blocks))]
    _fresh_target(client,path,target);_check(stop)
    body=('<CompleteMultipartUpload>'+''.join(f'<Part><PartNumber>{i}</PartNumber><ETag>{escape(e)}</ETag></Part>' for i,e in enumerate(etags,1))+'</CompleteMultipartUpload>').encode()
    oss('POST','uploadId='+uid,body,final=True);progress(size)


def upload(client,path,file,size,*,stop=lambda:False,progress=lambda n:None):
    """Upload a seekable binary stream of known size, progress in cumulative bytes.

    The caller must validate visible destination after commit (and before a
    copy/move source deletion). Underlying APIs can be eventually consistent.
    """
    control=getattr(client,'_unified_control',None)
    if control:stop=control
    try:file.rapid_used=False
    except (AttributeError,TypeError):pass
    if type(size) is not int or size<0:_fail('上传文件大小无效')
    _check(stop)
    try:
        file.seek(0,2)
        if file.tell()!=size:_fail('上传源文件大小不匹配')
        file.seek(0)
    except (AttributeError,TypeError,OSError):_fail('上传源必须是可定位文件')
    client.cache.clear()
    target=client.check_target(path)
    action={'baidu':_baidu,'tianyi':_tianyi,'quark':_quark,'uc':_quark,'aliyun':_aliyun,'115':_pan115}.get(client.provider)
    if not action:_fail('当前网盘不支持上传')
    try:action(client,path,file,size,target,stop,progress)
    except UploadHTTPError as exc:
        if client.provider=='tianyi' and exc.stage in ('获取上传会话','获取上传密钥','初始化上传','提交文件') and exc.status in (401,403,511):
            observe=getattr(client,'recovery_failure',None)
            if observe:observe(nd.AuthExpired('天翼上传会话已失效') if exc.status==401 or exc.code.lower() in ('invalidsessionkey','userinvalidopentoken','sessionexpired') else exc)
        hint='；分片已传输或已命中秒传，但天翼最终提交接口拒绝；已尝试兼容提交，请检查网页登录授权、目标权限或使用 OpenList WebDAV 备用线路' if client.provider=='tianyi' and exc.stage=='提交文件' and exc.status in (400,401,403) and size else '；上传会话授权被拒绝（非文件分片传输错误），请重新授权并检查服务器时间或网络认证' if exc.status==511 else '；网盘拒绝 0 字节文件请求，未写入替代内容' if not size else '；请检查网盘授权、上传权限和服务器时间' if exc.status in (401,403) else '；请刷新确认后重试'
        message=nd.PROVIDERS[client.provider]+'：'+str(exc)+hint
        if client.provider=='tianyi' and exc.status in (401,403,511):raise UploadUnavailable(message)
        _fail(message)
    finally:client.cache.clear()
    progress(size)
    return {'submitted':True}
