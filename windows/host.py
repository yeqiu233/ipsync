"""Windows desktop supervisor; only replace app/ after explicit update approval."""
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import traceback
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
import requests
import yaml
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(sys.argv[1]).resolve()
DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True)
READY = DATA / 'desktop-ready.json'
CHILD_READY = DATA / 'desktop-child-ready.json'
STATUS = DATA / 'update-status.json'
REQUEST = DATA / 'update-request.json'
STOP = threading.Event()
LOG = (DATA / 'desktop.log').open('a', encoding='utf-8')
API = 'https://api.github.com/repos/yeqiu233/ipsync'
BACKUP = ROOT / 'app.previous'
JOURNAL = DATA / 'desktop-update-journal.json'

def retry_fs(fn, label):
    for attempt in range(12):
        try:return fn()
        except OSError as exc:
            if attempt==11:raise RuntimeError(f'{label}失败：{exc}') from exc
            time.sleep(min(0.25*(attempt+1),2))

def diagnostic(message):
    LOG.write(time.strftime('%Y-%m-%d %H:%M:%S')+' [更新] '+message+'\n')
    LOG.flush()

def wait_port(port):
    if not port:return
    for _ in range(40):
        with socket.socket() as sock:
            try:
                sock.bind(('127.0.0.1',port))
                return
            except OSError:pass
        time.sleep(.25)
    raise RuntimeError('原后端端口未释放：'+str(port))

def atomic(path, obj):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        retry_fs(lambda:os.replace(name,path),'状态文件替换')
    finally:
        Path(name).unlink(missing_ok=True)

def version(app=None):
    src = ((app or ROOT/'app')/'webui.py').read_text(encoding='utf-8')
    return re.search(r"server_version\s*=\s*['\"]SyncConsole/(\d+\.\d+\.\d+)", src).group(1)

def vt(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d+\.\d+\.\d+',v): raise RuntimeError('版本清单中的版本号无效')
    return tuple(map(int,v.split('.')))

def environment():
    env = dict(os.environ, IPSYNC_WINDOWS='1', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               DATA_DIR=str(DATA), CONFIG_PATH=str(ROOT/'config.yaml'), WEBUI_SECURE_COOKIE='0',
               IPSYNC_WINDOWS_READY=str(CHILD_READY))
    for line in (ROOT/'.env').read_text(encoding='utf-8-sig').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key,value=line.split('=',1)
            if re.fullmatch(r'(?:WEBUI_USERNAME|WEBUI_PASSWORD|WEBDAV_USERNAME|WEBDAV_PASSWORD|GITHUB_TOKEN|CF_ACCOUNT_ID|CF_API_TOKEN)',key.strip()):
                env[key.strip()]=value.strip().strip('"').strip("'")
    return env

def launch(port=0):
    CHILD_READY.unlink(missing_ok=True)
    env=environment();env['IPSYNC_WINDOWS_PORT']=str(port)
    proc=subprocess.Popen([sys.executable,str(ROOT/'app'/'webui.py')],cwd=ROOT,env=env,stdin=subprocess.PIPE,stdout=LOG,stderr=LOG,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    last='等待后端就绪文件'
    try:
        for _ in range(120):
            if proc.poll() is not None: raise RuntimeError('后端进程退出，退出码 '+str(proc.returncode))
            if CHILD_READY.exists():
                try:info=json.loads(CHILD_READY.read_text(encoding='utf-8'))
                except (OSError,ValueError):time.sleep(.5);continue
                if info['pid']==proc.pid:
                    p=int(info['port'])
                    try:
                        with requests.Session() as local:
                            local.trust_env=False
                            resp=local.get(f'http://127.0.0.1:{p}/login',timeout=2)
                        if resp.status_code==200 and 'SyncConsole/'+version() in resp.headers.get('Server',''):
                            atomic(READY,{'port':p});return proc,p
                        last=f'HTTP {resp.status_code}，版本标识 {resp.headers.get("Server", "无")}'
                    except requests.RequestException as exc:last=type(exc).__name__
            time.sleep(.5)
        raise RuntimeError('后端健康检查超时：'+last)
    except BaseException:
        diagnostic(traceback.format_exc())
        stop(proc);raise

def stop(proc):
    if proc.poll() is None:
        if proc.stdin and not proc.stdin.closed:proc.stdin.close()
        # Do not forcibly terminate ongoing synchronization/file operations.
        proc.wait()

def recover():
    if not JOURNAL.exists():return
    if BACKUP.is_dir():
        if (ROOT/'app').is_dir():retry_fs(lambda:shutil.rmtree(ROOT/'app'),'清理失败版本')
        retry_fs(lambda:BACKUP.rename(ROOT/'app'),'恢复旧版目录')
    JOURNAL.unlink()

state={}
def report(phase, **kw):
    state.update(phase=phase,current=version(),heartbeat=int(time.time()),check_mode='manual',**kw)
    atomic(STATUS,state)

def update_proxy():
    path=DATA/'web-config.yaml'
    if not path.exists():path=ROOT/'config.yaml'
    cfg=yaml.safe_load(path.read_bytes()) or {}
    gh=cfg.get('github',{})
    mode=gh.get('proxy_mode','off')
    address=gh.get('proxy_url','').rstrip('/')
    if mode not in ('off','relay','forward'):raise RuntimeError('GitHub 更新代理模式无效')
    if mode!='off':
        try:
            u=urlsplit(address)
            if not u.hostname or u.username or u.password or u.query or u.fragment or any(c.isspace() for c in address) or u.scheme not in (('https',) if mode=='relay' else ('http','https')) or (mode=='forward' and u.path not in ('','/')):raise ValueError()
            _=u.port
        except ValueError:raise RuntimeError('GitHub 更新代理地址无效') from None
    return mode,address

class UpdateHttpError(RuntimeError):
    def __init__(self, mode, status, retry_after=''):
        self.status=status
        hint='；请稍后重试，或在托盘配置只读更新令牌' if status in (403,429) else ''
        if str(retry_after).isdigit():hint+=f'（建议等待 {min(int(retry_after),86400)} 秒）'
        super().__init__(f'GitHub 更新请求失败（{mode}，HTTP {status}）{hint}')

def update_get(url, headers=None, stream=False):
    mode,address=update_proxy()
    if mode=='relay':url=address+'/'+url
    proxies={'http':address,'https':address} if mode=='forward' else None
    last='未知错误'
    for attempt in range(2):
        try:
            with requests.Session() as session:
                if mode!='off':session.trust_env=False
                response=session.get(url,headers=headers or {},proxies=proxies,timeout=(8,35),stream=stream)
            if response.status_code==200:return response
            status=response.status_code;retry_after=response.headers.get('Retry-After','');response.close()
            if status not in (500,502,503,504) or attempt==1:raise UpdateHttpError(mode,status,retry_after)
            last=f'HTTP {status}'
        except requests.RequestException as exc:last=type(exc).__name__
        if attempt==0:time.sleep(1)
    raise RuntimeError(f'GitHub 更新请求失败（{mode}，{last}）')

def github(path,stream=False):
    token_path=ROOT/'update-token.txt'
    token=token_path.read_text(encoding='utf-8-sig').strip() if token_path.is_file() else ''
    mode,_=update_proxy()
    headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'IP-Sync-Windows'}
    if token and mode!='relay':headers['Authorization']='Bearer '+token
    return update_get(API+path,headers,stream)

def commit_sha():
    try:
        with github('/commits/main') as r:info=r.json()
        sha=info.get('sha') if isinstance(info,dict) else None
        if isinstance(sha,str) and re.fullmatch('[a-f0-9]{40}',sha):return sha
        raise RuntimeError('GitHub 版本接口缺少有效提交标识')
    except (RuntimeError,ValueError) as primary:
        if isinstance(primary,UpdateHttpError) and primary.status==401:
            raise RuntimeError('GitHub 更新令牌无效，请在托盘修改或清除令牌') from None
        # The public commit feed is independent of the REST API quota. Never attach a token.
        try:
            with update_get('https://github.com/yeqiu233/ipsync/commits/main.atom',{'Accept':'application/atom+xml','User-Agent':'IP-Sync-Windows'},stream=True) as r:
                content=bytearray()
                for part in r.iter_content(16384):
                    content.extend(part)
                    if len(content)>2*1024*1024:raise RuntimeError('提交列表过大')
            entry=ElementTree.fromstring(content).find('{http://www.w3.org/2005/Atom}entry')
            if entry is None:raise RuntimeError('提交列表为空')
            identifier=entry.findtext('{http://www.w3.org/2005/Atom}id','')
            match=re.fullmatch(r'tag:github\.com,2008:Grit::Commit/([a-f0-9]{40})',identifier)
            if match:return match.group(1)
            for link in entry.findall('{http://www.w3.org/2005/Atom}link'):
                match=re.fullmatch(r'https://github\.com/yeqiu233/ipsync/commit/([a-f0-9]{40})',link.get('href',''))
                if match:return match.group(1)
            raise RuntimeError('提交列表缺少有效提交标识')
        except (RuntimeError,ValueError,ElementTree.ParseError,requests.RequestException):
            raise RuntimeError(str(primary)+'；公共提交接口也暂不可用，请检查网络或 GitHub 代理') from None

def archive(sha):
    if not re.fullmatch('[a-f0-9]{40}',sha):raise RuntimeError('更新提交标识无效')
    # Immutable SHA on both endpoints. The public codeload endpoint does not consume API quota.
    try:response=update_get('https://codeload.github.com/yeqiu233/ipsync/zip/'+sha,stream=True)
    except RuntimeError:response=github('/zipball/'+sha,stream=True)
    with response:
        buffer=io.BytesIO()
        for chunk in response.iter_content(1024*1024):
            if buffer.tell()+len(chunk)>128*1024*1024:raise RuntimeError('更新包过大')
            buffer.write(chunk)
        try:return zipfile.ZipFile(buffer)
        except zipfile.BadZipFile:raise RuntimeError('GitHub 返回的不是有效 ZIP 更新包，请检查代理及网络') from None

def member(z,name):
    roots={p.split('/')[0] for p in z.namelist()}
    if len(roots)!=1:raise RuntimeError('更新包目录无效')
    return next(iter(roots))+'/'+name

def package_change(z):
    for name in ('requirements.txt','windows/requirements.txt','windows/host.py','windows/IPSync.csproj','windows/Program.cs'):
        try:
            if z.read(member(z,name)).replace(b'\r\n',b'\n')!=(ROOT/name).read_bytes().replace(b'\r\n',b'\n'):return name
        except (OSError,KeyError):return name
    return ''

def check():
    sha=commit_sha()
    with archive(sha) as z:
        try:manifest=json.loads(z.read(member(z,'version.json')))
        except KeyError:raise RuntimeError('下载的源码包缺少 version.json，请检查 GitHub 代理是否返回正确源码包') from None
        except (ValueError,UnicodeError):raise RuntimeError('下载的 version.json 内容无效') from None
        if not isinstance(manifest,dict) or manifest.get('channel')!='stable' or manifest.get('updater_protocol')!=1:raise RuntimeError('不兼容的更新协议')
        latest=manifest.get('version');vt(latest)
        source=z.read(member(z,'app/webui.py')).decode('utf-8')
        match=re.search(r"server_version\s*=\s*['\"]SyncConsole/(\d+\.\d+\.\d+)",source)
        if not match or match.group(1)!=latest:raise RuntimeError('源码版本与版本清单不一致')
        changed=package_change(z) if vt(latest)>vt(version()) else ''
    return sha,latest,changed

def extract_app(z,dest):
    prefix=member(z,'app/')
    total=0
    for item in z.infolist():
        if not item.filename.startswith(prefix) or item.is_dir():continue
        rel=item.filename[len(prefix):];parts=rel.split('/')
        if any(not p or p in ('.','..') or '\\' in p or ':' in p or p.rstrip(' .')!=p for p in parts):raise RuntimeError('更新文件路径无效')
        if (item.external_attr>>16)&0o170000==0o120000:raise RuntimeError('不允许符号链接')
        total+=item.file_size
        if total>128*1024*1024:raise RuntimeError('源码超出限制')
        target=dest.joinpath(*parts);target.parent.mkdir(parents=True,exist_ok=True)
        with z.open(item) as src,target.open('xb') as out:shutil.copyfileobj(src,out)
    if not (dest/'webui.py').is_file():raise RuntimeError('源码不完整')

def install(proc,port,sha,latest):
    steps=[]
    def step(message):
        steps.append(message)
        diagnostic(message)
        report('installing',message=message,steps=steps[:],failure='')
    with tempfile.TemporaryDirectory(dir=ROOT,prefix='.update-') as tmp:
        stage=Path(tmp)/'app';stage.mkdir()
        step('下载并解压更新源码')
        with archive(sha) as z:
            if package_change(z):raise RuntimeError('运行环境或启动器有变化，请使用新版完整 Windows 包')
            extract_app(z,stage)
        if version(stage)!=latest:raise RuntimeError('源码版本不一致')
        step('检查 Python 源码语法')
        for source in stage.rglob('*.py'):
            compile(source.read_bytes(),str(source.relative_to(stage)),'exec')
        if STOP.is_set():return proc,port
        step('清理旧备份并准备恢复日志')
        if BACKUP.exists():retry_fs(lambda:shutil.rmtree(BACKUP),'清理旧备份')
        atomic(JOURNAL,{'previous':version()})
        phase='停止旧后端'
        try:
            step(phase);stop(proc)
            phase='等待端口释放';step(phase);wait_port(port)
            phase='备份旧版目录';step(phase);retry_fs(lambda:(ROOT/'app').rename(BACKUP),'备份旧版目录')
            phase='替换新版目录'
            diagnostic(phase);steps.append(phase)
            retry_fs(lambda:stage.rename(ROOT/'app'),'替换新版目录')
            phase='启动新版并检查健康状态';step(phase)
            proc,port=launch(port)
        except Exception as exc:
            reason=phase+'：'+str(exc)
            diagnostic(reason+'\n'+traceback.format_exc())
            recover()
            if proc.poll() is not None:
                wait_port(port)
                proc,port=launch(port)
            steps.append('已恢复旧版')
            report('rolled_back',message='升级失败，已恢复上一版：'+reason,failure=reason,steps=steps)
        else:
            JOURNAL.unlink(missing_ok=True);steps.append('更新完成')
            report('success',message='升级成功，请刷新页面',failure='',steps=steps)
            try:
                atomic(ROOT/'version.json',{'version':latest,'channel':'stable','updater_protocol':1})
            except OSError:diagnostic('根目录版本文件同步失败')
    return proc,port

def main():
    recover()
    REQUEST.unlink(missing_ok=True)
    port_file=DATA/'desktop-port.json'
    saved_port=0
    for candidate in (port_file,CHILD_READY):
        try:
            saved_port=int(json.loads(candidate.read_text(encoding='utf-8'))['port'])
            if 1024<=saved_port<=65535:break
        except (OSError,ValueError,KeyError,TypeError):pass
        saved_port=0
    proc,port=launch(saved_port)
    atomic(port_file,{'port':port})
    report('ready',message='Windows 升级服务就绪；公开仓库无需令牌')
    try:
        while not STOP.wait(1):
            if proc.poll() is not None:raise RuntimeError('后台意外退出')
            if REQUEST.exists():
                try:
                    try:raw=REQUEST.read_text(encoding='utf-8')
                    except FileNotFoundError:continue
                    REQUEST.unlink(missing_ok=True)
                    try:obj=json.loads(raw)
                    except ValueError:
                        report('error',message='更新请求文件内容无效，请重新检查更新',failure='更新请求文件格式无效');continue
                    if not isinstance(obj,dict):continue
                    if obj.get('action')=='check':
                        report('checking',message='检查 GitHub 版本',steps=[],failure='')
                        sha,latest,changed=check()
                        phase='package_required' if changed else 'available' if vt(latest)>vt(version()) else 'ready'
                        report(phase,sha=sha,latest=latest,last_check=int(time.time()),message='发现新版，需手动构建或下载完整 Windows 包（启动器或运行环境已变更）' if changed else '检查完成')
                    elif obj.get('action')=='install' and state.get('phase')=='available' and obj.get('sha')==state.get('sha'):
                        proc,port=install(proc,port,state['sha'],state['latest'])
                except Exception as exc:
                    diagnostic(traceback.format_exc())
                    report('error',message=str(exc) if isinstance(exc,(RuntimeError,SyntaxError,OSError)) else '更新失败：'+type(exc).__name__,last_check=int(time.time()))
            elif int(time.time())-state.get('heartbeat',0)>=15:
                report(state['phase'])
    finally:
        stop(proc);READY.unlink(missing_ok=True)

if __name__=='__main__':
    def watch():
        sys.stdin.buffer.read(1);STOP.set()
    threading.Thread(target=watch,daemon=True).start()
    try:main()
    except Exception as e:
        LOG.write(str(e)+'\n');LOG.flush();raise
