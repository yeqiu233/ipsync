"""Temporary, user-confirmed Quark QR and Tianyi password login.

No automatic CAPTCHA solving. Interactive Tianyi passwords are encrypted in
the browser with the official login public key. Background renewal uses the
same verified login flow only for explicitly saved credentials. Passwords
and cookies stay on the IP Sync server; verified cookie rotations are saved
without changing the original storage binding.
"""
import json
import re
import secrets
import threading
import time
import uuid
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import requests
import netdisk as nd

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
HOME = {'tianyi':'https://cloud.189.cn/', 'quark':'https://pan.quark.cn/'}
API = {'tianyi':'https://cloud.189.cn/api/open/file/listFiles.action', 'quark':'https://drive.quark.cn/1/clouddrive/file/sort'}
HOSTS = {'tianyi':('cloud.189.cn','open.e.189.cn'),
         'quark':('uop.quark.cn','pan.quark.cn','drive.quark.cn','quark.cn')}
TIANYI = 'https://open.e.189.cn/api/logbox/oauth2'
QUARK = 'https://uop.quark.cn/cas/ajax'
TTL = 240
MAX_BODY = 2 * 1024 * 1024


def obj(value):
    if not isinstance(value,dict): nd.fail('网盘登录响应格式异常')
    return value


def token(value, maximum=4096):
    if not isinstance(value,str) or not value or len(value)>maximum or any(ord(c)<32 or ord(c)==127 for c in value):
        nd.fail('网盘登录未返回有效会话信息')
    return value


def bool_text(value):
    return 'true' if value is True else 'false' if value is False else str(value)

def num(value):
    if type(value) is int:return value
    if isinstance(value,str) and re.fullmatch(r'-?\d{1,12}',value):return int(value)
    return None


def json_response(raw):
    # Some Passport responses are JSONP, but we never execute provider scripts.
    try:
        text=raw.decode('utf-8-sig').strip()
        try: result=json.loads(text)
        except ValueError:
            m=re.fullmatch(r'(?:[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)?\((.*)\)\s*;?',text,re.S)
            if not m:raise
            result=json.loads(m.group(1))
        if isinstance(result,str):result=json.loads(result)
        return obj(result)
    except (ValueError,UnicodeError):nd.fail('网盘登录返回非预期数据，请稍后重试')


def address(url, hosts):
    try:
        x=urlsplit(url)
        if x.scheme!='https' or x.hostname not in hosts or x.username or x.password or x.port not in (None,443):
            raise ValueError()
    except (TypeError,ValueError):nd.fail('网盘登录返回了不受信任的地址')
    return url


def image_type(raw):
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):return 'image/png'
    if raw.startswith(b'\xff\xd8\xff'):return 'image/jpeg'
    if raw.startswith((b'GIF87a',b'GIF89a')):return 'image/gif'
    nd.fail('网盘未返回有效二维码图片')


class LoginRejected(nd.core.SyncError):
    """Provider refused password login; wait for a new manual authorization."""


class Flow:
    def __init__(self,provider,owner,profile):
        if provider not in HOME:nd.fail('当前网盘不支持直接登录，请使用公共授权或 Cookie')
        self.provider=provider;self.owner=owner;self.profile=profile
        self.ident=secrets.token_urlsafe(24);self.expires=time.monotonic()+TTL
        self.lock=threading.Lock();self.cancelled=threading.Event();self.state='starting'
        self.image=None;self.qr_content=None;self.credential=None;self.next_poll=0;self.password_key=None;self.password_prefix=''
        self.s=requests.Session()
        self.s.headers.update({'User-Agent':UA,'Accept':'application/json, text/plain, */*','Referer':HOME[provider]})

    def close(self):
        self.s.close();self.image=None;self.qr_content=None;self.credential=None;self.password_key=None;self.password_prefix=''
        self.s.cookies.clear()

    def check(self):
        if self.cancelled.is_set() or time.monotonic()>=self.expires:nd.fail('登录会话已取消或过期，请重新登录')

    def fetch(self,method,url,*,params=None,data=None,headers=None,follow=False,timeout=15):
        """Follow only fixed HTTPS provider hosts, preserving normal cookie scope."""
        for hop in range(7):
            self.check();address(url,HOSTS[self.provider])
            try:
                with self.s.request(method,url,params=params,data=data,headers=headers,timeout=(8,timeout),
                                    allow_redirects=False,stream=True) as r:
                    status=r.status_code
                    if status in (301,302,303,307,308) and follow:
                        loc=r.headers.get('Location')
                        if not loc:nd.fail('网盘登录跳转异常')
                        url=urljoin(r.url or url,loc);params=None
                        # Never replay a login POST body across redirects.
                        if method!='GET':
                            if status in (307,308):nd.fail('网盘登录跳转异常')
                            method='GET';data=None;headers=None
                        continue
                    if status!=200:nd.fail('网盘登录请求失败（HTTP '+str(status)+'），请稍后重试')
                    raw=bytearray()
                    for chunk in r.iter_content(65536):
                        self.check();raw.extend(chunk)
                        if len(raw)>MAX_BODY:nd.fail('网盘登录响应过大')
                    return bytes(raw),r.url or url
            except requests.Timeout:raise
            except requests.RequestException:nd.fail('无法连接网盘登录服务器，请检查网络')
        nd.fail('网盘登录跳转次数过多')

    def json(self,*args,**kwargs):return json_response(self.fetch(*args,**kwargs)[0])

    def qr_image(self,url,**kwargs):
        raw,_=self.fetch('GET',url,**kwargs)
        self.image=(image_type(raw),raw)

    def header(self):
        # Use the cookie jar's URL/path matching, not a cross-domain merged jar.
        header=self.s.prepare_request(requests.Request('GET',API[self.provider])).headers.get('Cookie','')
        return nd.secret(header,'网页 Cookie',32768)

    def verify(self):
        # A login response alone is not enough. Check the same provider's
        # read-only web file API with the captured session before claiming success.
        cfg=nd.validate({'provider':self.provider,'root':nd.ROOTS[self.provider],
                         'credential':self.header(),'user_agent':UA},{})
        with nd.Client(cfg) as c:
            if self.provider=='tianyi':
                value=c.tianyi('GET','file/listFiles',params={'folderId':'-11','pageNum':1,'pageSize':1,'mediaType':0,'iconOption':0})
                if not isinstance(value.get('fileListAO'),dict):nd.fail('登录成功但天翼文件授权尚未就绪')
            else:
                value=c.quark('GET','file/sort',params={'pdir_fid':'0','_page':1,'_size':1,'_fetch_total':1})
                if not isinstance(value.get('data'),dict) or not isinstance(value['data'].get('list'),list):nd.fail('扫码成功但夸克文件授权尚未就绪')
            self.credential=c.cfg['credential']
        self.check()
        self.state='ready';self.expires=time.monotonic()+300
        self.image=None;self.qr_content=None
        self.s.close();self.s.cookies.clear()

    def start(self):
        if self.provider!='quark':nd.fail('当前网盘不支持扫码登录，请使用公共授权、账号密码或 Cookie')
        # Quark's own web CAS client, not a third-party token service.
        j=self.json('GET',QUARK+'/getTokenForQrcodeLogin',params=self.quark_params())
        if num(j.get('status'))!=2000000:nd.fail('夸克网盘二维码获取失败')
        self.qr_token=token(obj(obj(j.get('data')).get('members')).get('token'))
        self.qr_content='https://su.quark.cn/4_eMHBJ?'+urlencode({'token':self.qr_token,'client_id':'532','ssb':'weblogin','v':'1.2','uc_param_str':'','uc_biz_str':'S:custom|OPT:SAREA@0|OPT:IMMERSIVE@1|OPT:BACK_BTN_STYLE@0'})
        self.check();self.state='waiting'

    def tianyi_init(self,redirect_path):
        # OpenList web-driver login route; the provider supplies all dynamic
        # parameters rather than using a copied app secret or device identity.
        _,url=self.fetch('GET',HOME['tianyi']+'api/portal/loginUrl.action',params={
            'redirectURL':HOME['tianyi']+redirect_path,'defaultSaveName':'3',
            'defaultSaveNameCheck':'uncheck','browserId':uuid.uuid4().hex},follow=True)
        if urlsplit(url).hostname!='open.e.189.cn':nd.fail('天翼云盘网页登录初始化失败')
        q=parse_qs(urlsplit(url).query)
        self.lt=token((q.get('lt') or [None])[0]);self.reqid=token((q.get('reqId') or [None])[0])
        app=token((q.get('appId') or [None])[0])
        self.tianyi_ref=url
        headers={'lt':self.lt,'reqId':self.reqid,'Referer':url,'Origin':'https://open.e.189.cn'}
        j=self.json('POST',TIANYI+'/appConf.do',data={'version':'2.0','appKey':app},headers=headers)
        if num(j.get('result'))!=0:nd.fail('天翼云盘登录配置获取失败')
        self.conf=obj(j.get('data'));app_key=token(self.conf.get('appKey'))
        if app_key!=app:nd.fail('天翼云盘登录配置不匹配')
        self.app_key=app_key
        return headers

    def start_password(self):
        if self.provider!='tianyi':nd.fail('仅天翼云盘支持此账号登录方式')
        headers=self.tianyi_init('main.action')
        j=self.json('POST','https://open.e.189.cn/api/logbox/config/encryptConf.do',data={'appId':self.app_key},headers=headers)
        if num(j.get('result'))!=0:nd.fail('天翼云盘登录公钥获取失败')
        data=obj(j.get('data'));key=token(data.get('pubKey'),4096)
        if not re.fullmatch(r'[A-Za-z0-9+/=]{100,4096}',key):nd.fail('天翼云盘登录公钥格式异常')
        prefix=data.get('pre','')
        if not isinstance(prefix,str) or len(prefix)>64 or any(ord(c)<32 for c in prefix):nd.fail('天翼云盘登录配置异常')
        self.password_key=key;self.password_prefix=prefix
        self.check();self.state='password'

    def submit_password(self,request):
        if self.provider!='tianyi' or self.state!='password' or not self.password_key:nd.fail('请重新获取天翼账号登录配置')
        # Browser encrypts PKCS#1 v1.5 with the provider's public key.
        # The provider login step receives only the ciphertext and never retries.
        # Remembering a password is a separate explicit save after verification.
        def cipher(key):
            value=request.get(key)
            if not isinstance(value,str) or len(value)%2 or not re.fullmatch(r'[0-9a-fA-F]{128,2048}',value):
                nd.fail('天翼账号登录加密数据格式异常')
            return self.password_prefix+value
        conf=self.conf
        form={'version':'v2.0','apToken':'','appKey':self.app_key,'accountType':conf.get('accountType',''),
              'pageKey':conf.get('pageKey',''),'userName':cipher('username_cipher'),'epd':cipher('password_cipher'),
              'captchaType':'','validateCode':'','smsValidateCode':'','captchaToken':'',
              'returnUrl':token(conf.get('returnUrl')),'mailSuffix':conf.get('mailSuffix',''),'dynamicCheck':'FALSE',
              'clientType':str(conf.get('clientType',1)),'cb_SaveName':'3',
              'isOauth2':bool_text(conf.get('isOauth2','')),'state':conf.get('state',''),'paramId':conf.get('paramId','')}
        j=self.json('POST',TIANYI+'/loginSubmit.do',data=form,headers={
            'lt':self.lt,'reqId':self.reqid,'Referer':self.tianyi_ref,'Origin':'https://open.e.189.cn'})
        self.password_key=None;self.password_prefix=''
        if num(j.get('result'))!=0:
            raise LoginRejected('天翼云盘未完成账号登录，请检查账号密码；如需验证码或设备验证，请先在天翼官网完成验证后填写 Cookie')
        redirect=j.get('toUrl') or j.get('redirectUrl')
        if redirect:self.fetch('GET',token(redirect),follow=True)
        self.verify()

    def quark_params(self):
        return {'client_id':'532','v':'1.2','request_id':str(uuid.uuid4()),'uc_param_str':''}

    def poll(self):
        if self.provider!='quark':nd.fail('当前网盘不支持扫码登录')
        j=self.json('GET',QUARK+'/getServiceTicketByQrcodeToken',params={**self.quark_params(),'token':self.qr_token})
        status=num(j.get('status'))
        if status==50004001:return
        if status==50004002:nd.fail('夸克二维码已过期，请刷新二维码')
        if status!=2000000:nd.fail('夸克扫码状态异常，请刷新二维码')
        ticket=token(obj(obj(j.get('data')).get('members')).get('service_ticket'))
        self.fetch('GET',HOME['quark']+'account/info',params={'st':ticket,'fr':'pc','platform':'pc'},follow=True)
        self.verify()

    def public(self,with_qr=False):
        result={'auth_id':self.ident,'provider':self.provider,'status':self.state,'expires_in':max(0,int(self.expires-time.monotonic()))}
        if with_qr and self.image:result['image_url']='/api/netdisk/login-qr/'+self.ident
        if with_qr and self.qr_content:result['qr_content']=self.qr_content
        if with_qr and self.state=='password':result['public_key']=self.password_key
        return result


class Logins:
    """Registry private to one web server; no QR token or Cookie is persisted."""
    def __init__(self,console):
        self.console=console;self.lock=threading.RLock();self.flows={}
        threading.Thread(target=self.cleanup,daemon=True).start()

    def cleanup(self):
        while not self.console.stop.wait(15):
            with self.lock:self.prune()
        with self.lock:
            for f in list(self.flows.values()):self.remove(f)

    def remove(self,f):
        if self.flows.get(f.ident) is f:self.flows.pop(f.ident,None)
        f.cancelled.set()
        if f.lock.acquire(blocking=False):
            try:f.close()
            finally:f.lock.release()

    def prune(self):
        for f in list(self.flows.values()):
            if f.expires<=time.monotonic():self.remove(f)

    def revoke(self,owner):
        with self.lock:
            for f in list(self.flows.values()):
                if f.owner==owner:self.remove(f)

    def find(self,owner,ident):
        self.prune()
        f=self.flows.get(ident) if isinstance(ident,str) else None
        if not owner or f is None or f.owner!=owner:nd.fail('登录会话不存在或已过期，请重新登录')
        f.check()
        return f

    def image(self,owner,ident):
        with self.lock:
            f=self.find(owner,ident)
            if not f.image or f.state not in ('waiting','scanned'):nd.fail('二维码已失效')
            return f.image

    def handle(self,owner,request):
        if not owner:nd.fail('请先使用 IP Sync 网页登录')
        action=request.get('action')
        if action in ('auth_start','auth_password_start'):
            provider=request.get('provider');profile=request.get('id')
            if not isinstance(provider,str) or provider not in nd.PROVIDERS:nd.fail('请选择网盘类型')
            if action=='auth_start' and provider!='quark':nd.fail('当前网盘不支持扫码登录，请使用公共授权、账号密码或 Cookie')
            if action=='auth_password_start' and provider!='tianyi':nd.fail('仅天翼云盘支持此账号登录方式')
            if profile is not None and nd.saved(self.console,profile)['provider']!=provider:nd.fail('网盘类型不匹配')
            with self.lock:
                self.prune()
                if any(f.owner==owner for f in self.flows.values()):nd.fail('请先结束原登录会话')
                if len(self.flows)>=8:nd.fail('登录会话过多，请稍后重试')
                f=Flow(provider,owner,profile);self.flows[f.ident]=f;f.lock.acquire()
            try:
                if action=='auth_password_start':f.start_password()
                else:f.start()
                return f.public(True)
            except requests.Timeout:
                with self.lock:self.remove(f)
                nd.fail('网盘登录请求超时，请重新登录')
            except BaseException:
                with self.lock:self.remove(f)
                raise
            finally:
                if f.cancelled.is_set():f.close()
                f.lock.release()
        with self.lock:
            f=self.find(owner,request.get('auth_id'))
            if action=='auth_cancel':
                self.remove(f);return {'ok':True}
        if not f.lock.acquire(blocking=False):
            if action=='auth_poll':return f.public()
            nd.fail('网盘登录正在处理中，请稍后重试')
        try:
            f.check()
            if action=='auth_poll':
                if f.state in ('waiting','scanned') and time.monotonic()>=f.next_poll:
                    f.next_poll=time.monotonic()+3
                    try:f.poll()
                    except requests.Timeout:
                        with self.lock:self.remove(f)
                        nd.fail('网盘登录请求超时，请重新登录')
                    except BaseException:
                        with self.lock:self.remove(f)
                        raise
                f.check()
                return f.public()
            if action=='auth_password':
                try:f.submit_password(request)
                except requests.Timeout:
                    with self.lock:self.remove(f)
                    nd.fail('天翼登录请求超时，请重新登录')
                except BaseException:
                    with self.lock:self.remove(f)
                    raise
                f.check();return f.public()
            if action=='save':
                config=request.get('config')
                if f.state!='ready' or not f.credential or not isinstance(config,dict):nd.fail('请先完成登录')
                if config.get('auth_mode','cookie')!='cookie' or f.provider!=config.get('provider') or f.profile!=request.get('id'):nd.fail('登录会话与当前网盘配置不匹配')
                with self.lock:
                    self.find(owner,f.ident)
                    login=request.get('login_credentials')
                    if login is not None:
                        if f.provider!='tianyi':nd.fail('当前网盘不支持保存账号密码')
                        login=nd.login_fields(login)
                    # Do not forward account passwords to provider requests, config
                    # listings, or the generic connection-save route.
                    result=nd.manage(self.console,{'action':'save','id':f.profile,
                        'config':{**config,'auth_mode':'cookie','credential':f.credential,'user_agent':UA}},
                        login_credentials=login or {})
                    self.remove(f)
                    return result
            nd.fail('网盘登录操作无效')
        finally:
            if f.cancelled.is_set():f.close()
            f.lock.release()
