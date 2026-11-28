"""Pinned npm resources, installed once into data; no browser CDN or Node runtime."""
import base64, hashlib, hmac, io, json, re, shutil, tarfile, tempfile, threading, time
from pathlib import Path
import main as core
import monaco_install as mi

PACKAGES = {
    'xterm': ('@xterm/xterm','5.5.0', ('lib/xterm.js','css/xterm.css'), ('lib/xterm.js','css/xterm.css','LICENSE')),
    'xterm_fit': ('@xterm/addon-fit','0.10.0', ('lib/addon-fit.js',), ('lib/addon-fit.js','LICENSE')),
    'pdf': ('pdfjs-dist','4.10.38', ('build/pdf.mjs','build/pdf.worker.mjs'), ('build/pdf.mjs','build/pdf.worker.mjs','cmaps/','standard_fonts/','LICENSE')),
    'markdown': ('markdown-it','14.1.0', ('dist/markdown-it.min.js',), ('dist/markdown-it.min.js','LICENSE')),
    'yaml_format': ('prettier','3.5.3', ('standalone.mjs','plugins/yaml.mjs'), ('standalone.mjs','plugins/yaml.mjs','LICENSE')),
    'purify': ('dompurify','3.2.7', ('dist/purify.min.js',), ('dist/purify.min.js','LICENSE')),
}

def ready(root,key):
    if key=='monaco': return mi.ready(root/'monaco'/'vs')
    name,ver,required,_=PACKAGES[key]; dest=root/'editors'/key
    try: return all((dest/f).is_file() for f in required) and (dest/'.version').is_file() and (dest/'.version').read_text()==ver
    except (OSError,UnicodeError): return False

def install(root,key):
    if key=='monaco': return mi.install(root/'monaco'/'vs')
    if ready(root,key): return
    name,ver,required,allowed=PACKAGES[key]
    registry='https://registry.npmjs.org/'+name; url=registry+'/-/'+name.rsplit('/',1)[-1]+'-'+ver+'.tgz'
    meta=json.loads(mi.download(registry+'/'+ver,1024*1024)); dist=meta['dist']
    if meta.get('name')!=name or meta.get('version')!=ver or dist.get('tarball')!=url: raise core.SyncError('编辑器资源元数据不匹配')
    raw=mi.download(url,64*1024*1024)
    if not hmac.compare_digest('sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode(),dist['integrity']): raise core.SyncError('编辑器资源完整性校验失败')
    parent=root/'editors'; parent.mkdir(parents=True,exist_ok=True); dest=parent/key
    with tempfile.TemporaryDirectory(dir=parent,prefix='.install-') as tmp:
        stage=Path(tmp)/'files'; stage.mkdir(); total=0; count=0
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as tar:
            for item in tar:
                if not item.name.startswith('package/'): continue
                rel=item.name[8:]
                if not any(rel==a or (a.endswith('/') and rel.startswith(a)) for a in allowed): continue
                if not re.fullmatch(r'[A-Za-z0-9_. /-]+',rel) or any(x in ('','.','..') for x in rel.rstrip('/').split('/')) or not (item.isfile() or item.isdir()): raise core.SyncError('资源路径不安全')
                if item.isdir(): continue
                total+=item.size;count+=1
                if total>100*1024*1024 or count>5000 or item.size>32*1024*1024: raise core.SyncError('资源大小超限')
                target=stage/rel;target.parent.mkdir(parents=True,exist_ok=True)
                with target.open('xb') as out,tar.extractfile(item) as src: shutil.copyfileobj(src,out)
        if not all((stage/f).is_file() for f in required): raise core.SyncError('编辑器资源不完整')
        (stage/'.version').write_text(ver)
        if dest.exists():
            if dest.is_symlink() or not dest.is_dir(): raise core.SyncError('资源目录无效')
            backup=Path(tmp)/'old';dest.rename(backup)
            try: stage.rename(dest)
            except Exception: backup.rename(dest);raise
        else: stage.rename(dest)

# Markdown is now bundled as a Python renderer. Old asset paths remain readable.
ACTIVE_KEYS = ('monaco','pdf','yaml_format','xterm','xterm_fit')

class Assets:
    def __init__(self,root):
        self.root=root;self.lock=threading.Lock();self.state={};self.last={}
    def status(self):
        with self.lock:
            return {k:('ready' if ready(self.root,k) else self.state.get(k,'pending')) for k in ACTIVE_KEYS}
    def ensure(self,force=False):
        with self.lock:
            for key in ACTIVE_KEYS:
                if ready(self.root,key) or self.state.get(key)=='installing' or (not force and time.monotonic()-self.last.get(key,-10000)<300): continue
                self.state[key]='installing';self.last[key]=time.monotonic()
                threading.Thread(target=self.run,args=(key,),daemon=True).start()
    def run(self,key):
        try: install(self.root,key); result='ready'
        except Exception as exc: result='failed';core.LOG.warning('编辑器资源 %s 自动安装失败；保留降级功能，稍后重试：%s',key,core.safe_error(exc))
        with self.lock: self.state[key]=result;self.last[key]=time.monotonic()
    def loop(self,stop):
        while not stop.is_set():
            self.ensure();stop.wait(300)
