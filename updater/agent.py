#!/usr/bin/env python3
"""Host-side updater. Only fixed private repository and app/ are accepted."""
import argparse
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time

REPO = 'https://github.com/yeqiu233/ipsync.git'
HOME = Path('/etc/ipsync-updater')
STATE = Path('/var/lib/ipsync-updater')
RUNTIME = ('Dockerfile', 'requirements.txt')
VERSION_RE = re.compile(r"server_version\s*=\s*['\"]SyncConsole/(\d+\.\d+\.\d+)['\"]")
SHA_RE = re.compile(r'[0-9a-f]{40}')


def version(text):
    m = VERSION_RE.search(text)
    if not m:
        raise RuntimeError('无法识别程序版本')
    return m.group(1)


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}', value):
        raise RuntimeError('版本号无效')
    return tuple(map(int, value.split('.')))


def run(args, cwd=None, env=None, timeout=120, capture=True):
    p = subprocess.run(args, cwd=cwd, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE if capture else None)
    if p.returncode:
        # Do not echo process output: git/docker might include credentials.
        raise RuntimeError(f'{args[0]} {args[1]} 执行失败（退出码 {p.returncode}）')
    return p.stdout if capture else b''


def atomic_json(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as f:
        tmp = Path(f.name)
        json.dump(obj, f, ensure_ascii=False)
    try:
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def safe_data_fd(project):
    # The data directory is writable by the application. Never follow a symlink
    # from it as root, and never execute a command or path supplied by the app.
    return os.open(project / 'data', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


def publish(project, obj):
    atomic_json(STATE / 'status.json', obj)
    fd = safe_data_fd(project)
    name = '.update-status-' + os.urandom(12).hex()
    try:
        n = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=fd)
        with os.fdopen(n, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False)
            os.fchmod(f.fileno(), 0o644)
        os.replace(name, 'update-status.json', src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=fd)
        os.close(fd)


def consume(project):
    fd = safe_data_fd(project)
    try:
        try:
            n = os.open('update-request.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError:
            return None
        except OSError:
            with contextlib.suppress(FileNotFoundError):os.unlink('update-request.json', dir_fd=fd)
            return None
        with os.fdopen(n, 'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                obj = None
            else:
                raw = f.read(4097)
                try:
                    obj = json.loads(raw) if len(raw) <= 4096 else None
                except ValueError:
                    obj = None
        with contextlib.suppress(FileNotFoundError):os.unlink('update-request.json', dir_fd=fd)
        if not isinstance(obj, dict) or obj.get('action') not in ('check', 'install'):
            return None
        if obj['action'] == 'install':
            if not SHA_RE.fullmatch(str(obj.get('sha', ''))):return None
            created=obj.get('created',0)
            if not isinstance(created,(int,float)) or not 0<=time.time()-created<=600:return None
        return obj
    finally:
        os.close(fd)


class Agent:
    def __init__(self, project):
        self.project = Path(project).resolve(strict=True)
        self.repo = STATE / 'repo.git'
        self.status = read_json(STATE / 'status.json')
        self.env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_ASKPASS=str(HOME/'askpass'),
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
                        GIT_CONFIG_COUNT='0', LC_ALL='C', HOME=str(STATE))
        self.env['IPSYNC_UPDATE_TOKEN'] = (HOME/'token').read_text().strip()

    def git(self, *args, timeout=120):
        return run(['git', '--git-dir='+str(self.repo), *args], env=self.env, timeout=timeout)

    def current(self):
        return version((self.project/'app/webui.py').read_text())

    def sync_manifest(self,target):
        # App source remains the authoritative installed version. Repair a stale/missing root manifest.
        path=self.project/'version.json'
        obj={'version':target,'channel':'stable','updater_protocol':1}
        if read_json(path)!=obj:
            atomic_json(path,obj)
            path.chmod(0o644)

    def report(self, **fields):
        self.status.update(fields, updated=int(time.time()),heartbeat=int(time.time()),check_mode='manual')
        publish(self.project, self.status)

    def fetch(self):
        if not self.repo.exists():
            self.git('init', '--bare')
        self.git('-c', 'credential.helper=', 'fetch', '--no-tags', '--depth=1', REPO, 'refs/heads/main', timeout=180)
        sha = self.git('rev-parse', 'FETCH_HEAD').decode().strip()
        if not SHA_RE.fullmatch(sha):
            raise RuntimeError('Git 提交标识无效')
        try: raw=self.git('show', sha+':version.json')
        except RuntimeError:raise RuntimeError('Git 提交缺少 version.json 或版本清单不可读') from None
        try:manifest=json.loads(raw)
        except (ValueError,UnicodeError):raise RuntimeError('仓库 version.json 内容无效') from None
        if not isinstance(manifest,dict):raise RuntimeError('仓库版本清单格式无效')
        target = manifest.get('version'); version_tuple(target)
        if manifest.get('channel') != 'stable' or manifest.get('updater_protocol') != 1:
            raise RuntimeError('更新渠道或升级协议不兼容')
        if version(self.git('show', sha+':app/webui.py').decode()) != target:
            raise RuntimeError('版本清单与程序源码不一致')
        for name in RUNTIME:
            if (self.project/name).read_bytes() != self.git('show', sha+':'+name):
                raise RuntimeError('运行环境已变化，请使用该版本完整安装包升级')
        return sha, target

    def release_notes(self, sha, target):
        # Optional metadata: older releases remain installable.
        try:
            raw = self.git('show', sha+':app/release_notes.json')
            if len(raw) > 8192:
                return []
            obj = json.loads(raw)
            if isinstance(obj, dict) and obj.get('version') == target and isinstance(obj.get('notes'), list):
                return [x.strip()[:80] for x in obj['notes'][:3] if isinstance(x, str) and x.strip()]
        except (RuntimeError, ValueError):
            pass
        return []

    def compose(self, *args, timeout=120):
        return run(['docker', 'compose', *args], cwd=self.project, timeout=timeout)

    def health(self, target, timeout=90):
        # Check the real authenticated backend inside the container, not just
        # whether a container process is present. No credentials in host argv.
        code = ('import os,base64,urllib.request; '
                'a=base64.b64encode((os.environ.get("WEBUI_USERNAME","admin")+":"+'
                'os.environ["WEBUI_PASSWORD"]).encode()).decode(); '
                'q=urllib.request.Request("http://127.0.0.1:8080/api/status",headers={"Authorization":"Basic "+a}); '
                'r=urllib.request.urlopen(q,timeout=5); '
                'assert r.status==200 and r.headers.get("Server","").startswith("SyncConsole/'+target+' ")')
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            try:
                self.compose('exec','-T','webdav-github-sync','python','-c',code,timeout=12)
                return True
            except (RuntimeError, subprocess.TimeoutExpired):
                time.sleep(2)
        return False

    def stage(self, sha, folder):
        raw = self.git('archive', '--format=tar', sha, 'app', timeout=120)
        if len(raw)>100*1024*1024:
            raise RuntimeError('源码包过大')
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
            members=archive.getmembers()
            for m in members:
                p=Path(m.name)
                if p.is_absolute() or '..' in p.parts or p.parts[0]!='app' or not (m.isfile() or m.isdir()):
                    raise RuntimeError('源码包含不安全路径或链接')
            for m in members:
                dest=folder/m.name
                if m.isdir():dest.mkdir(parents=True,exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    with archive.extractfile(m) as source, dest.open('xb') as out:
                        shutil.copyfileobj(source,out)
        for p in (folder/'app').rglob('*'):
            p.chmod(0o755 if p.is_dir() else 0o644)
        (folder/'app').chmod(0o755)

    def recover(self):
        # Journal protects against a host reboot or interruption during update.
        journal=read_json(STATE/'journal.json')
        if not journal:
            return
        old=journal['old']; version_tuple(old)
        root=self.project
        backup=STATE/'backup-app'
        if not backup.is_dir():
            raise RuntimeError('升级中断且备份缺失，需要人工检查')
        with tempfile.TemporaryDirectory(prefix='.ipsync-restore-',dir=root) as d:
            temp=Path(d)
            shutil.copytree(backup,temp/'app',symlinks=True)
            self.compose('stop','webdav-github-sync')
            if (root/'app').exists():
                os.replace(root/'app',temp/'failed')
            os.replace(temp/'app',root/'app')
            self.compose('start','webdav-github-sync')
            if not self.health(old):
                raise RuntimeError('旧版本回滚后健康检查失败，请人工检查 Docker 日志')
        self.sync_manifest(old)
        (STATE/'journal.json').unlink(missing_ok=True)
        self.report(phase='rolled_back',current=old,message='升级中断或失败，已恢复上一版本')

    def install(self, sha, target):
        old=self.current()
        if version_tuple(target)<=version_tuple(old):
            self.report(phase='ready',current=old,message='当前已是最新版本');return
        self.report(phase='installing',current=old,latest=target,sha=sha,message='准备升级，请勿关闭服务器')
        with tempfile.TemporaryDirectory(prefix='.ipsync-stage-',dir=self.project) as d:
            folder=Path(d); self.stage(sha,folder)
            if version((folder/'app/webui.py').read_text())!=target:
                raise RuntimeError('待安装源码版本不一致')
            # Write the recovery journal before stopping the service.
            with tempfile.TemporaryDirectory(prefix='backup-',dir=STATE) as bd:
                b=Path(bd)/'app';shutil.copytree(self.project/'app',b,symlinks=True)
                prev=STATE/'backup-app'
                if prev.exists():shutil.rmtree(prev)
                os.replace(b,prev)
            atomic_json(STATE/'journal.json',{'old':old,'target':target})
            try:
                self.compose('stop','webdav-github-sync')
                os.replace(self.project/'app',folder/'old')
                os.replace(folder/'app',self.project/'app')
                self.compose('start','webdav-github-sync')
                if not self.health(target):raise RuntimeError('新版本健康检查失败')
                self.sync_manifest(target)
                (STATE/'journal.json').unlink(missing_ok=True)
            except BaseException:
                if (STATE/'journal.json').exists():self.recover()
                else:self.compose('start','webdav-github-sync')
                raise
        self.report(phase='success',current=target,latest=target,sha=sha,message='升级成功，请刷新页面；如登录已失效请重新登录')

    def tick(self, bootstrap=False):
        self.recover()
        self.sync_manifest(self.current())
        req=consume(self.project)
        if bootstrap: req={'action':'bootstrap'}
        if not req:
            # Timer only services local requests and publishes a heartbeat; no network I/O.
            if self.status.get('check_mode') != 'manual' or self.status.get('phase') not in ('ready','available','success','error','rolled_back'):
                self.status = {}
                self.report(phase='ready',current=self.current(),message='请点击检查更新')
            else:
                self.report()
            return
        old=self.current()
        self.report(phase='checking',current=old,message='正在检查 GitHub 版本')
        try:
            sha,target=self.fetch()
            self.report(last_check=int(time.time()),latest=target,sha=sha,current=old,release_notes_version=target,release_notes=self.release_notes(sha,target))
            if req and req['action'] in ('install','bootstrap'):
                if req['action']=='install' and req['sha']!=sha:
                    raise RuntimeError('仓库有新提交，请重新检查并确认升级')
                self.install(sha,target)
            else:
                self.report(phase='available' if version_tuple(target)>version_tuple(old) else 'ready',message='发现新版本' if version_tuple(target)>version_tuple(old) else '当前已是最新版本')
        except Exception as exc:
            if self.status.get('phase')!='rolled_back':
                self.report(phase='error',last_check=int(time.time()),message=str(exc)[:300] if isinstance(exc,RuntimeError) else '更新失败，请检查宿主机服务日志')
            if bootstrap:raise


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--bootstrap',action='store_true');args=parser.parse_args()
    os.umask(0o077);STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (STATE/'lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit('升级服务正在运行')
        agent=Agent((HOME/'project').read_text().strip())
        agent.tick(args.bootstrap)

if __name__=='__main__':main()
