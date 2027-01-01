"""万物同源：持久化后台任务、双端内容基线及保守冲突处理。"""
import copy
import io
import json
import os
from pathlib import Path
import re
import secrets
import tarfile
import threading
import time
import zipfile
from contextlib import ExitStack, nullcontext
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import main as core
import storage_manager as sm
import file_manage as fm
import task_plan
import profiles
import archive_backup
import archive_restore
import unified_stream
from unified_cancel import RunControl
import sync_group
import sync_fanout
import sync_safety
import sync_journal
import sync_operations
import sync_protection as protection
import yaml
from datetime import datetime
from unified_watch import Watch, RemoteWatch

LIMIT = 128 * 1024 * 1024
MAX_ENTRIES = 1000
MODES = ('archive', 'oneway', 'twoway')
MODE_LABELS = {'archive':'压缩上传', 'oneway':'单向同步', 'twoway':'双向同步'}
SERVICES = ('local', 'server', 'github', 'webdav', 'netdisk')
MIGRATION_FIELDS = {'name','mode','a','b','selections','archive_mode','directory','interval','initial','mirror','enabled','group','plan_source','plan','archive_options','extra_targets','sync_options','extra_peers','copy_pending'}



def err(message):
    raise core.SyncError(message)


def join(root, rel):
    return root + ('/' + rel if rel and root else rel)


def overlaps(a, b):
    return a == b or a.startswith(b + '/') or b.startswith(a + '/')


def local_roots(data):
    roots = {'local-tables': Path(data)/'local-tables', 'unified-files': Path(data)/'unified-files'}
    if os.name=='nt':
        import ctypes
        mask=ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if mask & (1<<i):
                letter=chr(65+i)
                roots['drive-'+letter]=Path(letter+':/')
    else:
        roots['filesystem']=Path('/')
    if os.environ.get('IPSYNC_UNIFIED_LOCAL_ROOT'):
        roots['custom'] = Path(os.environ['IPSYNC_UNIFIED_LOCAL_ROOT']).expanduser()
    return roots


class Local:
    kind = 'local'
    def __init__(self, data, ident):
        self.root = local_roots(data)[ident]
        if ident in ('local-tables','unified-files'):
            self.root.mkdir(parents=True, exist_ok=True)
        if not self.root.is_dir() or self.root.is_symlink():
            err('本地工作目录不存在或为符号链接')
        self.root = self.root.resolve()

    def __enter__(self): return self
    def __exit__(self, *_): pass

    def locate(self, p):
        p = sm.path(p, root=True)
        target = self.root
        for part in p.split('/') if p else []:
            if ':' in part or part.rstrip(' .') != part:
                err('本地路径含不支持的文件名')
            target = target / part
            if target.is_symlink() or getattr(target, 'is_junction', lambda: False)():
                err('禁止同步符号链接或联接点')
        if not target.resolve().is_relative_to(self.root):
            err('本地路径超出工作目录')
        return target

    def list(self, p, strict=False):
        folder = self.locate(p)
        if not folder.is_dir(): err('本地目录不存在')
        rows = []
        for item in folder.iterdir():
            if item.is_symlink() or getattr(item,'is_junction',lambda:False)() or not (item.is_dir() or item.is_file()):
                if strict:err('目录包含链接或特殊文件，请选择具体普通文件')
                continue
            try:
                self.locate(join(p,item.name)); st=item.stat()
            except (OSError,core.SyncError):
                if strict:raise
                continue
            rows.append({'path':join(p,item.name),'name':item.name,'directory':item.is_dir(),'size':None if item.is_dir() else st.st_size,'modified':st.st_mtime_ns})
        return rows

    def read(self,p,missing=False):
        path = self.locate(p)
        if missing and not path.exists(): return None,None
        if not path.is_file(): err('本地文件不存在或类型错误')
        before=path.stat()
        if before.st_size > LIMIT: err('文件超过同步大小上限')
        with path.open('rb') as handle: raw = handle.read(LIMIT+1)
        after=path.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):err('文件仍在写入，等待下一轮同步')
        if len(raw)>LIMIT: err('文件超过同步大小上限')
        return raw,core.digest(raw)

    def apply(self,p,raw,version,delete=False,create=False):
        old,ver = self.read(p,True)
        if (create and old is not None) or (not create and (old is None or ver!=version)):
            err('目标文件已经变化')
        path=self.locate(p)
        if delete: path.unlink()
        elif create:
            with path.open('xb') as handle: handle.write(raw)
        else: core.atomic_write(path,raw)

    def mkdir(self,p): self.locate(p).mkdir()


def children(storage,p):
    if storage.kind=='local': return storage.list(p,strict=True)
    if storage.kind=='server': return storage.remote.strict_list(p)
    return sm.children(storage,p)


def entry(storage,p):
    if storage.kind=='netdisk':return storage.entry(p)
    if storage.kind=='local':
        q=storage.locate(p)
        return {'path':p,'directory':q.is_dir(),'size':q.stat().st_size,'modified':q.stat().st_mtime_ns} if q.exists() else None
    return next((e for e in children(storage,p.rpartition('/')[0]) if e['path']==p),None)


def ensure_directory(storage,p):
    if not p or storage.kind=='github': return
    for i in range(1,len(p.split('/'))+1):
        q='/'.join(p.split('/')[:i])
        e=entry(storage,q)
        if e:
            if not e['directory']: err('目录路径与已有文件冲突：'+q)
        elif storage.kind=='local': storage.mkdir(q)
        else: sm.operate(storage,{'action':'mkdir','path':q,'confirm':True})


def fingerprint(storage,e):
    if not e:return None
    if storage.kind=='netdisk':
        # Only trustworthy metadata is eligible for incremental scans. The
        # periodic full scan and every write/delete still hash actual bytes.
        value=e.get('modified')
        if not isinstance(value,str) or type(e.get('size')) is not int:return None
        try:datetime.fromisoformat(value.replace('Z','+00:00'))
        except ValueError:return None
        return ['netdisk',e['id'],e['size'],value]
    if storage.kind=='github' and e.get('sha'):return ['sha',e['sha']]
    if storage.kind=='webdav' and e.get('etag') and not e['etag'].startswith('W/'):return ['etag',e['etag']]
    if e.get('size') is not None and e.get('modified') is not None:return ['stat',e['size'],e['modified']]
    return None

def snapshot(storage,root,directory,allow_missing=False,cache=None,index=None,full=True):
    cache=cache or {}
    def read_item(path,rel,e):
        key=fingerprint(storage,e)
        old=cache.get(rel)
        if not full and key is not None and isinstance(old,list) and len(old)==2 and old[0]==key:
            if index is not None:index[rel]=old
            return old[1],None,None
        raw,ver=storage.read(path,True)
        if raw is None:err('扫描期间文件消失，请重试')
        digest=core.digest(raw)
        if index is not None and key is not None:index[rel]=[key,digest]
        return digest,raw,ver

    if not directory:
        if index is None:
            raw,ver=storage.read(root,True)
            if raw is None and not allow_missing:err('源文件不存在')
            return ({'':(core.digest(raw),raw,ver)} if raw is not None else {}),set(),raw is not None
        e=entry(storage,root)
        if not e:
            if not allow_missing:err('源文件不存在')
            return {},set(),False
        if e['directory']:err('指定路径不是文件')
        return {'':read_item(root,'',e)},set(),True
    if root:
        e=entry(storage,root)
        if not e:
            if allow_missing: return {},set(),False
            err('源文件夹不存在')
        if not e['directory']: err('指定路径不是文件夹')
    dirs={''}; todo=['']; files={}; size=0
    while todo:
        folder=todo.pop()
        for e in children(storage,join(root,folder)):
            full=sm.path(e['path'])
            parent=join(root,folder)
            if full.rpartition('/')[0]!=parent: err('目录返回越界路径')
            rel=full[len(root)+1:] if root else full
            if len(dirs)+len(files)>=MAX_ENTRIES: err('单任务最多1000个文件及目录，请缩小范围')
            if e['directory']:
                if rel in dirs: err('目录重复')
                dirs.add(rel);todo.append(rel)
            else:
                if rel in files: err('文件重复')
                if isinstance(e.get('size'),int) and e['size']>LIMIT:err('单个文件超过128 MiB')
                v=read_item(full,rel,e)
                size+=len(v[1]) if v[1] is not None else 0
                if size>LIMIT:err('单端扫描超过128 MiB，请缩小范围')
                files[rel]=v
    return files,dirs,True


def materialize(storage,p,value):
    if value[1] is not None:return value
    raw,ver=storage.read(p)
    if core.digest(raw)!=value[0]:err('源文件在同步期间变化，请重试')
    return value[0],raw,ver


def put(storage,p,source,previous):
    ensure_directory(storage,p.rpartition('/')[0])
    current,ver=storage.read(p,True)
    expected=previous[0] if previous else None
    if (core.digest(current) if current is not None else None)!=expected:
        err('目标在同步过程中发生变化：'+p)
    storage.apply(p,source[1],ver,create=current is None)
    actual,_=storage.read(p)
    if core.digest(actual)!=source[0]: err('写入校验失败：'+p)


def remove(storage,p,previous):
    raw,ver=storage.read(p,True)
    if raw is None:return
    if not previous or core.digest(raw)!=previous[0]:err('删除前目标已变化：'+p)
    storage.apply(p,None,ver,delete=True)
    if storage.read(p,True)[0] is not None:err('删除校验失败：'+p)


def choose(mode, a, b, old, initial='safe', mirror=False, resolution=None):
    """Return a, b (direction), keep, conflict, or delete-a/b; no wall-clock guesses."""
    if a==b:return 'keep'
    if old is None:
        if mode=='oneway':
            if a is None:return 'keep'
            return 'a' if b is None or initial=='a' or resolution=='a' else 'conflict'
        if a is None:return 'b'
        if b is None:return 'a'
        return resolution or (initial if initial in ('a','b') else 'conflict')
    ac,bc=a!=old[0],b!=old[1]
    if mode=='oneway':
        if not ac:return 'keep'
        if a is None:
            if not mirror:return 'keep'
            if bc and resolution!='a':return 'conflict'
            return 'delete-b'
        if bc and resolution!='a':return 'conflict'
        return 'a'
    if ac and bc:
        if resolution=='a':return 'delete-b' if a is None and mirror else 'a' if a is not None else 'conflict'
        if resolution=='b':return 'delete-a' if b is None and mirror else 'b' if b is not None else 'conflict'
        return 'conflict'
    if ac:
        if a is None:return 'delete-b' if mirror else 'b'
        return 'a'
    if bc:
        if b is None:return 'delete-a' if mirror else 'a'
        return 'b'
    return 'keep'


def archive_bytes(kind,base,files,dirs):
    out=io.BytesIO()
    if kind=='server':
        with tarfile.open(fileobj=out,mode='w:gz') as z:
            for d in sorted(dirs):
                info=tarfile.TarInfo(join(base,d));info.type=tarfile.DIRTYPE;info.mode=0o755;z.addfile(info)
            for rel,v in files.items():
                info=tarfile.TarInfo(join(base,rel));info.size=len(v[1]);info.mode=0o644;z.addfile(info,io.BytesIO(v[1]))
    else:
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for d in sorted(dirs):z.writestr(join(base,d)+'/',b'')
            for rel,v in files.items():z.writestr(join(base,rel),v[1])
    raw=out.getvalue()
    if len(raw)>LIMIT:err('压缩包超过128 MiB')
    return raw


def picker_operation(storage,path,obj):
    action=obj.get('action')
    if action=='mkdir':
        if obj.get('confirm') is not True:err('请确认新建目录')
        if storage.kind=='local':
            storage.mkdir(path);return {'ok':True}
        return sm.operate(storage,obj)
    if action=='delete' and obj.get('directory') is True:
        if obj.get('confirm') is not True:err('请确认删除目录')
        # Only empty folders in the picker; recursive deletion stays in the file workspace.
        if children(storage,path):err('选择器只允许删除空目录；非空目录请使用文件管理')
        if storage.kind=='local':storage.locate(path).rmdir()
        elif storage.kind=='server':storage.remote.remove_entry(path,True)
        elif storage.kind=='github':err('GitHub 不支持空目录')
        else:err('WebDAV / 网盘目录删除请使用文件管理')
        return {'ok':True}
    if action=='create':
        if obj.get('confirm') is not True:err('请确认新建文件')
        raw=fm.create_payload(path,obj)
        put(storage,path,(core.digest(raw),raw,None),None)
        return {'ok':True}
    if action in ('read','save','stat','delete'):
        if action=='read' and Path(path).suffix.lower() not in fm.EXT:err('此格式请使用文件管理预览')
        return fm.operate(storage,obj)
    err('不支持此文件操作')


class Manager:
    def __init__(self,console):
        self.console=console
        self.path=console.data/'unified-sync.json'
        self.lock=threading.RLock()
        self.wake=threading.Event()
        self.jobs={}
        self.busy=set()
        self.parallel_path=console.data/'archive-parallel.json'
        try:self.parallel_limit=max(1,min(4,int(json.loads(self.parallel_path.read_text(encoding='utf-8')).get('limit',2))))
        except (OSError,ValueError,TypeError,AttributeError):self.parallel_limit=2
        self.queued={}
        self.delete_approvals={}
        self.sync_queues={}
        self.sync_speeds={}
        self.cancel_sync={}
        self.journal=sync_journal.Journal(console.data,lambda:getattr(console,'unified_history',None).retention_seconds() if getattr(console,'unified_history',None) else 30*86400)
        self.restore_path=console.data/'archive-restores.json'
        try:self.restores=json.loads(self.restore_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.restores={}
        if not isinstance(self.restores,dict):self.restores={}
        for record in self.restores.values():
            if record.get('state') in ('waiting','running'):record.update(state='error',message='服务重启，恢复已中断；请检查暂存目录后重新恢复')
        self.restore_queue=[]
        if self.path.exists():
            raw=json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(raw,dict):err('万物同源任务文件格式无效')
            self.jobs=raw
        self.cache_refs={}
        previously_enabled={i for i,j in self.jobs.items() if j.get('enabled') and not j.get('transfer_paused')}
        for ident,j in self.jobs.items():
            generation=j.get('index_generation')
            if generation and j['mode']!='archive':
                try:cache=self.journal.load_cache(ident,generation)
                except (ValueError,TypeError,KeyError,core.SyncError):cache={}
                for key in ('index_a','index_b','group_indexes'):
                    j.pop(key,None)
                    if key in cache:j[key]=cache[key]
                if not cache:j.update(last_full=0,audit_cursor=None,audit_remaining=0)
                else:self.cache_refs[ident]=(generation,tuple(j.get(key) for key in ('index_a','index_b','group_indexes')))
        migrated_archives=False
        for j in self.jobs.values():
            if j.get('copy_pending'):
                j.update(enabled=False,state='waiting',message='副本待配置，请调整路径后启用')
            if j.get('mode')=='archive':
                if archive_backup.retire_prechecks(j):migrated_archives=True
                if 'group' not in j:j['enabled']=True;j['group']=''
            stopping=j.pop('stopping',False)
            if j.get('state')=='running':
                j['state']='waiting'
                if j.get('mode')!='archive' or stopping:j.update(enabled=False,message='上次执行中断，请核对后手动执行')
                else:j['message']='上次备份中断，等待恢复或手动执行'
            j.pop('archive_progress',None);j.pop('sync_progress',None)
        self.next={}
        self.plan_deadlines={}
        self.plan_config={}
        self.plan_revision=None
        self.watchers={}
        self.events={}
        self.event_paths={}
        self.watch_retry={}
        self.last_run={}
        self.idle_rounds={}
        self.failures={}
        self.group_path=console.data/'unified-groups.json'
        try:self.groups=json.loads(self.group_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.groups={}
        if not isinstance(self.groups,dict):self.groups={}
        interrupted=self.journal.interrupted()
        for ident,run,sig,changes in interrupted:
            job=self.jobs.get(ident)
            if job and job.get('mode')!='archive':
                if sync_journal.signature(job)==sig and job.get('extra_targets') and job['mode']=='oneway':
                    sync_fanout.recover(job,changes)
                elif sync_journal.signature(job)==sig:
                    baseline=job.setdefault('baseline',{})
                    for path,value in changes.items():
                        if value is None:baseline.pop(path,None)
                        else:baseline[path]=value
                auto=ident in previously_enabled and sync_journal.signature(job)==sig and self.journal.recovery_safe(ident,run) and not job.get('mirror') and job.get('sync_options',{}).get('smart_recovery',False)
                job.update(enabled=auto,transfer_paused=not auto,state='waiting',message='上次扫描中断，安全条件满足，重新扫描' if auto else '上次执行异常中断，已恢复已校验基线；请核对后手动执行',index_a={},index_b={},group_indexes=[],last_full=0,audit_cursor=None,audit_remaining=0)
        if interrupted or migrated_archives:self.persist()
        for ident,run,_,_ in interrupted:self.journal.finish(ident,run)

    def persist(self):
        rows={}
        for ident,job in self.jobs.items():
            row=dict(job);rows[ident]=row
            if job['mode']=='archive':continue
            keys=('index_a','index_b','group_indexes');values=tuple(job.get(k) for k in keys)
            previous=self.cache_refs.get(ident)
            if not previous or not all(a is b for a,b in zip(previous[1],values)):
                generation=secrets.token_hex(16)
                self.journal.store_cache(ident,generation,{k:v for k,v in zip(keys,values) if v is not None})
                self.cache_refs[ident]=(generation,values);job['index_generation']=generation
            else:generation=previous[0]
            row['index_generation']=generation
            for k in keys:row.pop(k,None)
        core.atomic_write(self.path,json.dumps(rows,ensure_ascii=False).encode())
        for ident in set(self.cache_refs)-set(self.jobs):
            self.journal.forget_cache(ident);self.cache_refs.pop(ident,None)

    def connections(self):
        out=sm.connections(self.console)
        out['local']=[{'id':k,'label':{'local-tables':'本地汇总目录','unified-files':'万物同源目录','custom':'自定义本地目录','filesystem':'系统根目录 /'}.get(k,k.replace('drive-','')+': 盘'),
                       'root':str(v)} for k,v in local_roots(self.console.data).items()]
        return out

    def saved_endpoint(self,ep,service):
        return sm.saved(self.console,ep,service)

    def migration_export(self):
        # Config only: never copy baselines, indexes, queues, logs or restore history.
        return {'jobs':{i:{k:copy.deepcopy(v) for k,v in j.items() if k in MIGRATION_FIELDS}
                        for i,j in self.jobs.items()},
                'groups':copy.deepcopy(self.groups),'parallel_limit':self.parallel_limit}

    def migration_prepare(self,bundle,cfg,hosts,*,netdisks=None):
        """Validate against staged config/hosts without opening remote connections."""
        if not isinstance(bundle,dict) or set(bundle)!={'jobs','groups','parallel_limit'}:
            err('万物同源迁移格式无效')
        imported=bundle['jobs'];groups=bundle['groups'];limit=bundle['parallel_limit']
        if not isinstance(imported,dict) or len(imported)>50 or type(limit) is not int or not 1<=limit<=4:
            err('万物同源任务数或并行数无效')
        if not isinstance(groups,dict) or set(groups)-set(MODES):
            err('万物同源分组无效')
        merged_groups=copy.deepcopy(self.groups)
        for mode,names in groups.items():
            if not isinstance(names,list) or len(names)>200 or any(not isinstance(n,str) or not n.strip() or len(n)>60 or any(ord(c)<32 for c in n) for n in names):
                err('万物同源分组无效')
            merged_groups[mode]=list(dict.fromkeys([*merged_groups.get(mode,[]),*names]))
            if len(merged_groups[mode])>200:err('万物同源分组超出上限')
        def staged_saved(ep,service):
            ident=ep.get('profile_id','default')
            if service=='server':
                if ident not in hosts:err('请先迁移万物同源引用的服务器连接')
                return hosts[ident]
            if service=='netdisk':
                from netdisk_storage import revision
                if netdisks is not None:
                    if ident not in netdisks:err('请先迁移万物同源引用的网盘连接')
                    settings={**netdisks[ident],'_profile_id':ident}
                else:
                    try:settings=sm.saved(self.console,ep,service)
                    except core.SyncError:err('请先迁移万物同源引用的网盘连接')
                if not ep.get('netdisk_revision') or ep['netdisk_revision']!=revision(settings):
                    err('网盘连接未迁移或授权已变更，不能继承原同步路径；请先迁移对应网盘连接')
                return settings
            settings=dict(profiles.get(cfg,service,ident))
            if service=='github':
                for key in ('owner','repo'):
                    value=ep.get(key,settings.get(key))
                    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',value) or value in ('.','..'):
                        err('GitHub 仓库配置无效')
                    settings[key]=value
                branch=ep.get('branch',settings.get('branch','main'))
                if not isinstance(branch,str) or not branch or len(branch)>255 or any(ord(c)<32 for c in branch):
                    err('GitHub 分支配置无效')
                settings['branch']=branch
            return settings
        validator=copy.copy(self)
        validator.saved_endpoint=staged_saved
        validator.migration_allow_missing_netdisk=netdisks is not None
        validator.read_plans=lambda:cfg
        jobs=dict(self.jobs);affected=[]
        for ident,raw in imported.items():
            if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{20}',ident) or not isinstance(raw,dict) or set(raw)-MIGRATION_FIELDS:
                err('万物同源任务配置无效')
            if ident in self.busy:err('万物同源任务正在执行，不能迁移')
            draft=validator.draft(raw)
            if raw.get('copy_pending') is True:
                if raw.get('enabled') is not False:err('任务副本必须保持停用')
                draft['copy_pending']=True
            elif 'copy_pending' in raw and raw['copy_pending'] is not False:err('任务副本标识无效')
            old=self.jobs.get(ident)
            if old:
                if any(old.get(k)!=draft.get(k) for k in ('mode','a','b','directory')) or old.get('extra_peers',[])!=draft.get('extra_peers',[]) or old.get('extra_targets',[])!=draft.get('extra_targets',[]) or old.get('selections',[])!=draft.get('selections',[]):
                    err('万物同源任务 ID 冲突且同步范围不同，请先核对目标任务')
                if {k:v for k,v in old.items() if k in MIGRATION_FIELDS}==draft:
                    continue
            # Imported/changed jobs remain paused until explicitly enabled by the user.
            if old:
                item={**old,**draft,'id':ident,'enabled':False,'state':'waiting','message':'配置已导入，等待手动启用'}
                for k in MIGRATION_FIELDS:
                    if k not in draft:item.pop(k,None)
                for k in ('archive_progress','sync_progress','delete_guard','next_plan'):item.pop(k,None)
            else:
                item={**draft,'id':ident,'enabled':False,'group':draft.get('group',''),'state':'waiting','message':'配置已导入，等待手动启用','baseline':{},'last':None,'conflicts':[]}
            if item.get('copy_pending'):item['message']='副本待配置，请调整路径后启用'
            jobs[ident]=item;affected.append(ident)
        if len(jobs)>50:err('最多50个万物同源任务')
        for ident in affected:
            j=jobs[ident]
            if j.get('copy_pending'):continue
            for other_id,other in jobs.items():
                if other_id==ident or other.get('copy_pending'):continue
                if any(validator.endpoint_conflict(e,g) for e in validator.job_endpoints(j) for g in validator.job_endpoints(other)):
                    err('迁移任务路径与其他万物同源任务重叠')
        return jobs,merged_groups,limit,affected

    def migration_apply(self,prepared):
        self.jobs,self.groups,self.parallel_limit,affected=prepared
        for ident in affected:
            self.next[ident]=0
            self.plan_deadlines.pop(ident,None)
            self.queued.pop(ident,None)
            self.delete_approvals.pop(ident,None)
            self.drop_watch(ident)
        self.wake.set()

    def endpoint(self,obj):
        if not isinstance(obj,dict) or obj.get('service') not in SERVICES:err('请选择存储类型')
        service=obj['service'];ident=obj.get('profile_id','default')
        if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',ident):err('连接组无效')
        ep={'service':service,'profile_id':ident,'path':sm.path(obj.get('path',''),root=True)}
        if service=='local':
            if ident not in local_roots(self.console.data):err('本地目录未配置')
        else:
            if service=='github':
                for k in ('owner','repo','branch'):
                    if obj.get(k):ep[k]=obj[k]
            if service=='netdisk' and obj.get('netdisk_revision'):
                ep['netdisk_revision']=obj['netdisk_revision']
            cfg=self.saved_endpoint(ep,service)
            if service=='github':
                for k in ('owner','repo','branch'):ep[k]=cfg[k]
            elif service=='netdisk':
                import netdisk
                from netdisk_storage import revision
                if (netdisk.legacy_baidu(cfg) or not netdisk.public(ident,cfg)['has_credential']) and not getattr(self,'migration_allow_missing_netdisk',False):err('网盘需要重新授权')
                bound=revision(cfg)
                if ep.get('netdisk_revision',bound)!=bound:err('网盘连接已变更，请重新核对并新建任务')
                ep.update(netdisk_revision=bound,netdisk_provider=cfg['provider'])
                if ep['path']:
                    sync_safety.portable_key(ep['path'])
                    if unified_stream.excluded(ep['path'],[]):err('禁止选择网盘保护或临时恢复路径')
        return ep

    def open(self,ep,archive=False):
        if ep['service']=='local':return Local(self.console.data,ep['profile_id'])
        cfg=sm.saved(self.console,ep,ep['service'])
        if ep['service']=='netdisk':
            from netdisk_storage import revision
            if not ep.get('netdisk_revision') or ep['netdisk_revision']!=revision(cfg):
                err('网盘连接已变更或尚未绑定，禁止使用原同步任务；请核对网盘后新建任务')
            storage=sm.manual_storage(self.console,'netdisk',cfg,max_bytes=float('inf') if archive else LIMIT)
            storage.bound_revision=ep['netdisk_revision'];return storage
        return sm.ManagedStorage(ep['service'],cfg,self.console.data,max_bytes=(archive_backup.GITHUB_LIMIT if ep['service']=='github' else float('inf')) if archive else LIMIT)

    def same(self,a,b,ae,be):
        if a.kind==b.kind=='local':
            p,q=a.locate(ae['path']),b.locate(be['path'])
            return p==q or p.is_relative_to(q) or q.is_relative_to(p)
        if 'local' in (a.kind,b.kind):return False
        if a.kind==b.kind=='netdisk':
            # Different saved credentials can alias the same cloud namespace.
            if a.cfg['provider']==b.cfg['provider'] and a.ident!=b.ident:return True
            return a.ident==b.ident and overlaps(sync_safety.portable_key(ae['path']),sync_safety.portable_key(be['path']))
        return sm.same_scope(a,b) and overlaps(ae['path'],be['path'])

    def job_endpoints(self,j):
        sources=[{**j['a'],'path':x['path']} for x in j.get('selections',[])] or [j['a']]
        return sources+[j['b'],*j.get('extra_targets',[]),*j.get('extra_peers',[])]
    def endpoint_location(self,e):
        service=e['service'];p=e['path']
        if service=='local':
            root=local_roots(self.console.data)[e['profile_id']]
            return ('local',),(root/p).resolve().as_posix()
        if service=='netdisk':
            # Keep unrelated jobs editable even if an old connection was removed.
            return ('netdisk',e['profile_id']),sync_safety.portable_key(p)
        c=self.saved_endpoint(e,service)
        if service=='server':
            # Treat different logins on the same host as a shared filesystem.
            location=str(c.get('root','/')).rstrip('/')+'/'+p
            if c.get('protocol')=='smb':location=((('/'+c['share']) if c.get('share') else '')+location).casefold()
            return ('server',str(c['host']).lower()),location
        if service=='github':
            return ('github',str(c['owner']).lower(),str(c['repo']).lower(),c['branch']),p
        url=urlsplit(c['url'])
        return ('webdav',url.hostname,url.port or (443 if url.scheme=='https' else 80)),url.path.rstrip('/')+'/'+p
    def endpoint_conflict(self,e,g):
        if e['service']!=g['service']:return False
        se,p=self.endpoint_location(e);sg,q=self.endpoint_location(g)
        return se==sg and overlaps(p.casefold() if os.name=='nt' and e['service']=='local' else p,q.casefold() if os.name=='nt' and e['service']=='local' else q)
    def parallel_safe(self,a,b):
        try:
            ae=self.job_endpoints(a);be=self.job_endpoints(b)
            # Native netdisk credentials can alias the same account; serialize
            # cloud jobs even on different configured roots to avoid collisions
            # and simultaneous rotation of login tokens.
            if any(x['service']=='netdisk' for x in ae) and any(x['service']=='netdisk' for x in be):return False
            # Local paths and VPS aliases are not provably disjoint across protocols.
            if any(x['service']=='local' for x in ae+be):return False
            if a['a']['service']!='server' or b['a']['service']!='server':return False
            if self.endpoint_location(a['a'])[0]==self.endpoint_location(b['a'])[0]:return False
            # Custom commands may touch arbitrary paths on their source VPS.
            for j,other in ((a,be),(b,ae)):
                if any(j.get('archive_options',{}).get(k) or j.get('sync_options',{}).get(k) for k in ('before_command','after_compress_command','after_command','failure_command')):
                    if any(self.endpoint_location(j['a'])[0]==self.endpoint_location(e)[0] for e in other):return False
            return not any(self.endpoint_conflict(x,y) for x in ae for y in be)
        except Exception:return False

    def draft(self,obj):
        mode=obj.get('mode');name=obj.get('name')
        if mode not in MODES or not isinstance(name,str) or not name.strip() or len(name)>100:err('请输入任务名称及类型')
        a,b=self.endpoint(obj.get('a')),self.endpoint(obj.get('b'))
        directory=obj.get('directory') is True
        if not a['path'] or not b['path']:err('请选择具体文件或文件夹，不允许同步整个存储根目录')
        archive_mode=obj.get('archive_mode','merge')
        if archive_mode not in ('merge','separate'):err('压缩方式无效')
        if mode=='archive':
            ext='.tar.gz' if a['service']=='server' else '.zip'
            if archive_mode=='merge' and not b['path'].lower().endswith(ext):err('目标文件须以 '+ext+' 结尾')
        interval=obj.get('interval',30)
        if type(interval) is not int or not 2<=interval<=86400:err('扫描间隔须为2至86400秒')
        if 'github' in (a['service'],b['service']):interval=max(120,interval)
        elif any(e['service']!='local' for e in (a,b)):interval=max(30,interval)
        initial=obj.get('initial','safe')
        if initial not in ('safe','a','b') or (mode=='oneway' and initial=='b'):err('首次同步策略无效')
        if type(obj.get('mirror',False)) is not bool or type(obj.get('enabled',True)) is not bool:err('任务开关无效')
        if mode=='oneway' and 'incremental' in obj and type(obj['incremental']) is not bool:err('增量同步开关无效')
        selections=[]
        if mode=='archive' and obj.get('selections'):
            raw=obj['selections']
            if not isinstance(raw,list) or len(raw)>50:err('最多选择50个压缩对象')
            seen=set()
            for item in raw:
                if not isinstance(item,dict):err('压缩对象无效')
                path=sm.path(item.get('path',''));base=path.rsplit('/',1)[-1].casefold()
                if base in seen:err('压缩对象名称重复，请分别创建任务')
                seen.add(base);selections.append({'path':path,'directory':item.get('directory') is True})
        group=obj.get('group')
        if group is not None:
            if not isinstance(group,str) or len(group)>60 or any(ord(ch)<32 for ch in group):err('任务分组无效')
            group=group.strip()
        spec={k:obj[k] for k in ('plan_source','plan') if k in obj}
        resolved_plan=task_plan.resolve(spec,self.read_plans())
        result=dict(**spec,name=name.strip(),mode=mode,a=a,b=b,selections=selections,archive_mode=archive_mode,directory=directory,interval=interval,
                    initial=initial,mirror=(not obj['incremental'] if mode=='oneway' and 'incremental' in obj else obj.get('mirror',False)),enabled=obj.get('enabled',True))
        if mode=='archive':
            options=obj.get('archive_options',{})
            if not isinstance(options,dict):err('备份策略无效')
            policy=options.get('policy','legacy')
            if policy not in ('legacy','timestamp','skip','overwrite'):err('上传策略无效')
            for key,default,upper in (('keep_count',0,10000),('keep_days',0,36500),('retries',2,5)):
                value=options.get(key,default)
                if type(value) is not int or not 0<=value<=upper:err('备份保留或重试参数无效')
            if type(options.get('cleanup_source',False)) is not bool:err('源端自动清理配置无效')
            if options.get('cleanup_source') and a['service']!='server':err('上传后自动清理仅支持 VPS 服务器源端')
            result['archive_options']={'policy':policy,'keep_count':options.get('keep_count',0),'keep_days':options.get('keep_days',0),'retries':options.get('retries',2),'cleanup_source':options.get('cleanup_source',False)}
            extra=result['archive_options']
            targets=obj.get('extra_targets',[])
            if not isinstance(targets,list) or len(targets)>4:err('最多配置5个上传目标')
            result['extra_targets']=[self.endpoint(t) for t in targets]
            for t in result['extra_targets']:
                if not t['path'] or (archive_mode=='merge' and not t['path'].lower().endswith(ext)):err('附加目标路径或压缩包扩展名无效')
            endpoints=[b,*result['extra_targets']]
            for i,e in enumerate(endpoints):
                if any(self.endpoint_conflict(e,g) for g in endpoints[:i]):err('上传目标路径重复或重叠')
                for source in selections or [{'path':a['path']}]:
                    if self.endpoint_conflict({**a,'path':source['path']},e):err('源端与上传目标重叠')
            file_mode=options.get('file_mode','compress')
            if file_mode not in ('compress','smart','direct'):err('文件处理方式无效')
            if file_mode=='direct' and (archive_mode!='separate' or directory or any(x['directory'] for x in selections)):err('直接上传仅支持分别上传的普通文件')
            extra['file_mode']=file_mode
            for key,default,low,high in (('compression_level',6,1,9),('reserve_mib',256,0,1048576),('upload_kib',0,0,1048576),('hook_timeout',300,1,86400)):
                value=options.get(key,default)
                if type(value) is not int or not low<=value<=high:err('压缩、空间、限速或命令超时参数无效')
                extra[key]=value
            for key,default in (('reconnect',True),('clean_empty_dirs',True)):
                value=options.get(key,default)
                if type(value) is not bool:err('压缩开关配置无效')
                extra[key]=value
            patterns=options.get('exclude',[])
            if not isinstance(patterns,list) or len(patterns)>100 or any(not isinstance(x,str) or not x.strip() or len(x)>256 or any(ord(c)<32 for c in x) for x in patterns):err('排除规则无效，最多100项')
            extra['exclude']=patterns
            for key,default,upper in (('cleanup_limit',100,100000),('cleanup_delay_hours',0,8760),('target_workers',1,5)):
                value=options.get(key,default)
                if type(value) is not int or not (1 if key=='target_workers' else 0)<=value<=upper:err('备份清理或并行参数无效')
                extra[key]=value
            for key,default in (('parallel_compress',False),('smart_level',False)):
                value=options.get(key,default)
                if type(value) is not bool:err('备份选项无效')
                extra[key]=value
            upload_workers=options.get('upload_workers',4)
            if type(upload_workers) is not int or upload_workers not in (1,2,4,8,16):err('网盘上传线程数无效')
            extra['upload_workers']=upload_workers
            allow_live=options.get('allow_live_changes',True)
            if type(allow_live) is not bool:err('源文件变化处理选项无效')
            extra['allow_live_changes']=allow_live
            extra['verification_mode']='direct';extra['verify_archive']=archive_backup.full_verification(extra)
            extra['resume_upload']=False
            for key in ('before_command','after_compress_command','after_command','failure_command'):
                command=options.get(key,'')
                if not isinstance(command,str) or len(command)>8192 or chr(0) in command:err('VPS 执行命令无效')
                if command.strip() and a['service']!='server':err('备份执行命令仅支持 VPS 源端')
                extra[key]=command

        if mode!='archive':
            options=obj.get('sync_options',{})
            if not isinstance(options,dict):err('实时同步设置无效')
            result['sync_options']={}
            for key,default in (('remote_watch',True),('resume',True),('permissions',False),('smart_recovery',False),('group_directory_delete',False),('offline_copy',False),('direct_transfer',False)):
                value=options.get(key,default)
                if type(value) is not bool:err('实时同步开关无效')
                result['sync_options'][key]=value
            seconds=options.get('stable_seconds',2)
            if type(seconds) is not int or not 0<=seconds<=86400:err('文件稳定等待须为0至86400秒')
            patterns=options.get('exclude',[])
            if not isinstance(patterns,list) or len(patterns)>100 or any(not isinstance(x,str) or not x.strip() or len(x)>256 or any(ord(c)<32 for c in x) for x in patterns):err('排除规则无效，最多100项')
            result['sync_options'].update(stable_seconds=seconds,exclude=patterns)
            result['sync_options'].update(protection.validate(options,mode))
            if mode=='oneway':
                target_policy=options.get('target_policy','protect')
                if target_policy not in ('ignore','protect','missing','repair'):err('目标端修复策略无效')
                result['sync_options']['target_policy']=target_policy
                if target_policy=='repair':result['sync_options']['history']=True
                targets=obj.get('extra_targets',[])
                if not isinstance(targets,list) or len(targets)>4:err('最多5个同步目标')
                if targets:
                    if result['mirror']:err('一源多目标暂只支持不传播删除的增量同步')
                    if any(result['sync_options'][k].strip() for k in ('before_command','after_command','failure_command')):err('一源多目标暂不支持SSH钩子')
                    result['extra_targets']=[self.endpoint(t) for t in targets]
                    all_ends=sync_group.endpoints(result)
                    for i,e in enumerate(all_ends):
                        if not e['path'] or unified_stream.excluded(e['path'],[]):err('同步路径无效')
                        if any(self.endpoint_conflict(e,g) for g in all_ends[:i]):err('源端与同步目标重复或重叠')
                    result['interval']=max(interval,120 if any(e['service']=='github' for e in all_ends) else 30 if any(e['service']!='local' for e in all_ends) else 15)
            peers=obj.get('extra_peers',[])
            if not isinstance(peers,list) or len(peers)>4:err('最多6个同步端')
            if peers:
                if mode!='twoway' or not directory:err('多端同步仅支持文件夹')
                if result['mirror']:result['sync_options']['recycle']=True
                if initial!='safe' or result['sync_options']['conflict_policy']!='manual' or not result['sync_options']['conflict_copy']:err('多端同步必须手动解决冲突并启用冲突副本')
                if any(result['sync_options'][k].strip() for k in ('before_command','after_command','failure_command')):err('多端同步暂不支持 SSH 钩子')
                result['extra_peers']=[self.endpoint(e) for e in peers]
                all_peers=sync_group.endpoints(result)
                for i,e in enumerate(all_peers):
                    if not e['path'] or unified_stream.excluded(e['path'],[]):err('同步端路径无效')
                    if any(self.endpoint_conflict(e,g) for g in all_peers[:i]):err('多端同步目录重叠')
                result['interval']=max(result['interval'],120 if any(e['service']=='github' for e in all_peers) else 30 if any(e['service']!='local' for e in all_peers) else 15)
            if any(result['sync_options'][k].strip() for k in ('before_command','after_command','failure_command')):
                if a['service']!='server' or self.saved_endpoint(a,'server').get('protocol')!='sftp':err('同步执行命令仅支持 A 端 SFTP/SSH')
            protocols=[self.saved_endpoint(e,'server').get('protocol') if e['service']=='server' else e['service'] for e in sync_group.endpoints(result)]
            cap=protection.capabilities(mode,protocols[:2] if result.get('extra_targets') and mode=='oneway' else protocols,directory,result['mirror'],resolved_plan is not None)
            if mode=='oneway' and result.get('extra_targets'):
                caps=[protection.capabilities(mode,[protocols[0],proto],directory,result['mirror'],resolved_plan is not None) for proto in protocols[1:]]
                for key in ('resume','block_delta','permissions','upload_kib'):cap[key]=any(c[key] for c in caps)
                cap.update(file_workers=False,hooks=False,detect_moves=False)
            result['sync_options']=protection.applicable_options(result['sync_options'],cap)
            for ep in (a,b):
                if unified_stream.excluded(ep['path'],[]):err('不能选择同步临时或历史保护目录')
        # Same profile non-overlapping paths are supported, as are different
        # providers. Distinct profiles of the same provider cannot prove an
        # account boundary across arbitrary cookie/token/root-ID aliases.
        ends=[a,b,*result.get('extra_targets',[]),*result.get('extra_peers',[])]
        cloud=[ep for ep in ends if ep['service']=='netdisk']
        for i,ep in enumerate(cloud):
            for other in cloud[:i]:
                if ep['netdisk_provider']==other['netdisk_provider'] and ep['profile_id']!=other['profile_id']:
                    err('暂不能在同一任务关联同一网盘服务商的不同连接，无法可靠核对账号是否重叠；可通过本地目录分任务中转')
                if self.endpoint_conflict(ep,other):err('网盘源和目标路径重复或重叠')
        if cloud:
            if mode=='archive':
                # Same-provider multi-target adapter sessions may rotate credentials;
                # keep serial, while retaining full streaming archive verification.
                result['archive_options']['target_workers']=1
                for path in [x['path'] for x in selections]:
                    if unified_stream.excluded(path,[]):err('不能选择恢复副本或同步内部路径')
            else:
                # Provider directory deletes are recursive, not conditional-on-empty.
                result['sync_options']['group_directory_delete']=False
        if group is not None:result['group']=group
        return result

    def read_plans(self):
        path=self.console.path();stamp=(str(path),path.stat().st_mtime_ns)
        if stamp!=self.plan_revision:
            self.plan_config=yaml.safe_load(path.read_bytes()) or {};self.plan_revision=stamp
        return self.plan_config

    def public(self,j):
        result={k:v for k,v in j.items() if k not in ('baseline','index_a','index_b','dir_baseline','archive_history','group_indexes','root_identities','sentinels','index_generation','fanout_states','archive_sentinels')}
        if j['mode']=='oneway':result['target_stats']=sync_fanout.summary(j)
        result['sentinel_sides']=[sync_group.SIDES[int(i)] for i in j.get('sentinels',{}) if i.isdigit() and int(i)<6]
        if result.get('delete_guard'):result['delete_guard']={k:v for k,v in result['delete_guard'].items() if k!='items'}
        if j['mode']!='archive':
            watches={getattr(w,'side',''):w.ready and w.thread.is_alive() for w in self.watchers.get(j['id'],[])}
            reasons={getattr(w,'side',''):getattr(w,'error','') for w in self.watchers.get(j['id'],[])}
            result['watch_status']={side:('实时监听' if watches.get(side) else reasons.get(side) or '未监听 / 轮询或计划') for side in sync_group.SIDES[:len(sync_group.endpoints(j))] if side=='a' or j['mode']=='twoway'}
        return result

    def persist_restores(self):
        core.atomic_write(self.restore_path,json.dumps(self.restores,ensure_ascii=False).encode())

    def queue_restore(self,obj):
        if obj.get('confirm') is not True:err('请确认恢复操作')
        target=self.endpoint(obj.get('target'))
        strip_root=obj.get('strip_root',False)
        if type(strip_root) is not bool:err('恢复目录选项无效')
        if target['service'] not in ('server','local') or not target['path']:err('请选择本地或 VPS 上尚不存在的恢复目录')
        if target['service']=='server' and sm.saved(self.console,target,'server').get('protocol')!='sftp':err('服务器恢复仅支持 SFTP/SSH VPS')
        selection=obj.get('selection',[]);auto=obj.get('auto_copy',True)
        if not isinstance(selection,list) or len(selection)>1000 or any(not isinstance(x,str) or len(x)>4096 for x in selection) or type(auto) is not bool:err('恢复范围或副本选项无效')
        if selection and strip_root:err('指定对象恢复不能去掉顶层目录')
        with self.lock:
            job=self.jobs.get(obj.get('id'))
            if not job or job.get('mode')!='archive':err('找不到压缩任务')
            if job['id'] in self.busy:err('备份任务正在执行，请完成后再恢复')
            stamp=obj.get('stamp');slot=obj.get('slot');digest=obj.get('digest');copy_index=obj.get('copy_index',0)
            if not isinstance(stamp,str) or type(slot) is not int or not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest):err('备份记录无效')
            if type(copy_index) is not int or not 0<=copy_index<1+len(job.get('extra_targets',[])):err('请选择备份来源')
            run=next((x for x in job.get('archive_history',[]) if x.get('stamp')==stamp),None)
            record=next((x for x in (run or {}).get('files',[]) if x.get('slot')==slot and x.get('digest')==digest),None)
            if not record:err('备份记录已清理或发生变化，请刷新')
            for other in self.jobs.values():
                if other.get('enabled') and any(self.endpoint_conflict(target,ep) for ep in self.job_endpoints(other)):
                    err('恢复目录与已启用任务路径重叠，请先暂停相关任务')
            if any(x.get('state') in ('waiting','running') for x in self.restores.values()):err('已有恢复任务正在排队或运行')
            ident=secrets.token_hex(10)
            self.restores[ident]={'id':ident,'job_id':job['id'],'name':job['name'],'path':target['path'],'profile_id':target['profile_id'],'state':'waiting','message':'等待独占恢复','time':int(time.time()),'bytes':0,'total':0}
            for key in list(self.restores)[:-50]:
                if self.restores[key].get('state') not in ('waiting','running'):self.restores.pop(key)
            self.persist_restores()
            self.restore_queue.append((ident,copy.deepcopy(job),copy.deepcopy(run),copy.deepcopy(record),copy_index,target,strip_root,selection,auto))
            self.wake.set()
            return {'restore':copy.deepcopy(self.restores[ident])}

    def run_restore(self,item):
        ident,job,run,record,copy_index,target,strip_root,selection,auto=item
        last=0
        def report(message,done=0,total=0):
            nonlocal last
            now=time.monotonic()
            with self.lock:
                status=self.restores[ident]
                if status.get('message')==message and now-last<.5:return
                last=now;status.update(message=message,bytes=done,total=total)
                if message.startswith('已建立暂存目录：'):
                    status['staging_path']=message.split('：',1)[1];self.persist_restores()
        with self.lock:
            self.restores[ident].update(state='running',message='正在检查恢复条件');self.persist_restores()
        try:
            with self.console.file_write_lock:
                with self.lock:
                    if any(other.get('enabled') and any(self.endpoint_conflict(target,ep) for ep in self.job_endpoints(other)) for other in self.jobs.values()):
                        err('恢复目录与已启用任务重叠，请先暂停相关任务')
                result=archive_restore.execute(self,job,run,record,copy_index,target,report,strip_root,selection,auto)
            final=dict(state='success',message='恢复完成，已校验文件内容',result=result)
        except Exception as exc:
            final=dict(state='error',message=core.safe_error(exc))
        with self.lock:
            self.restores[ident].update(final,finished=int(time.time()))
            self.persist_restores()
        core.LOG.info('[备份恢复] %s：%s',job['name'],final['message'])

    def sync_report(self,ident,stage,path,done,total):
        with self.lock:
            j=self.jobs.get(ident)
            if j and ident in self.busy and not j.get('stopping'):
                now=time.monotonic();key=(ident,stage,path);previous=self.sync_speeds.get(key)
                start,base=previous if previous and done>=previous[1] else (now,done)
                self.sync_speeds[key]=(start,base)
                speed=max(0,done-base)/max(.001,now-start)
                j['sync_progress']={'stage':stage,'path':path,'done':done,'total':total,'average_bps':round(speed)}

    def sync_queue_event(self,ident,path,state,error=''):
        with self.lock:
            if ident not in self.busy:return
            rows=self.sync_queues.setdefault(ident,{})
            rows[path]={'path':path,'state':state,'error':error[:300],'time':time.time()}

    def sync_queue(self,ident):
        with self.lock:
            if not isinstance(ident,str) or ident not in self.jobs:err('任务不存在')
            rows=list(self.sync_queues.get(ident,{}).values())
            counts={state:sum(r['state']==state for r in rows) for state in ('waiting','running','success','error')}
            return {'counts':counts,'rows':sorted(rows,key=lambda r:(r['state'] not in ('error','running','waiting'),-r['time']))[:200],
                    'progress':copy.deepcopy(self.jobs[ident].get('sync_progress'))}

    def watch_tools(self,obj):
        ident=obj.get('id');side=obj.get('side')
        if not isinstance(ident,str) or side not in sync_group.SIDES:err('请选择监听端')
        with self.lock:
            j=self.jobs.get(ident)
            if not j or j['mode']=='archive':err('找不到同步任务')
            peers=sync_group.endpoints(j)
            if side not in sync_group.SIDES[:len(peers)] or (j['mode']=='oneway' and side!='a'):err('当前同步端不使用 SSH 实时监听')
            ep=copy.deepcopy(peers[sync_group.SIDES.index(side)])
            if obj['action']=='watch_install' and (j['enabled'] or ident in self.busy or ident in self.queued):err('安装前请暂停任务并等待执行结束')
        if ep['service']!='server' or sm.saved(self.console,ep,'server').get('protocol')!='sftp':err('远程监听组件仅支持 SFTP/SSH')
        with self.open(ep) as storage:
            remote=storage.remote
            if obj['action']=='watch_install':
                if obj.get('confirm') is not True:err('请确认安装 inotify-tools')
                command='command -v inotifywait >/dev/null 2>&1 || { command -v apt-get >/dev/null 2>&1 && { if [ "$(id -u)" = 0 ]; then apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y inotify-tools; else sudo -n apt-get update && sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y inotify-tools; fi; }; }'
                archive_backup.ssh_command(remote,command,lambda _:None,timeout=300,hard_timeout=600,stage='安装监听组件')
            output=bytearray()
            archive_backup.ssh_command(remote,'if command -v inotifywait >/dev/null 2>&1; then printf installed; else printf missing; fi',lambda chunk:output.extend(chunk[:max(0,64-len(output))]),timeout=30,hard_timeout=60,stage='检查监听组件')
            installed=bytes(output).strip()==b'installed'
            return {'installed':installed,'message':'已安装 inotifywait' if installed else '未安装 inotifywait；可在 Debian/Ubuntu 安装 inotify-tools，其他系统请手动安装'}

    def sync_history(self,obj):
        ident=obj.get('id')
        if not isinstance(ident,str):err('请选择任务')
        with self.console.file_write_lock,self.lock:
            j=self.jobs.get(ident)
            if not j or j['mode']=='archive':err('找不到同步任务')
            records=protection.records(self.console.data,ident)
            action=obj['action']
            if action=='sync_history':
                return {'history':records[:500],'total':len(records),'bytes':sum(r['size'] for r in records)}
            if j['enabled'] or ident in self.busy or ident in self.queued:err('请先暂停同步任务并等待执行结束')
            if obj.get('confirm') is not True:err('请确认历史操作')
            if action=='sync_history_clear':
                for r in records:protection.erase(self.console.data,ident,r)
                return {'ok':True}
            r=next((r for r in records if r['id']==obj.get('record')),None)
            if not r:err('找不到历史记录')
            side=obj.get('side')
            peers=sync_group.endpoints(j)
            if not isinstance(side,str) or side not in list(sync_group.SIDES[:len(peers)]):err('请选择恢复端')
            relative=sm.path(obj.get('path',''))
            if not relative or unified_stream.excluded(relative,[]):err('恢复路径无效')
            ep=peers[sync_group.SIDES.index(side)]
            root=ep['path'] if j['directory'] else ep['path'].rpartition('/')[0]
            dest=join(root,relative)
            with self.open(ep) as target:
                if target.kind=='local' and target.locate(dest).is_relative_to(Path(self.console.data).resolve()/protection.PREFIX):err('恢复路径不能位于保护目录')
                if any(other_id!=ident and other.get('enabled') and any(self.endpoint_conflict({**ep,'path':dest},x) for x in self.job_endpoints(other)) for other_id,other in self.jobs.items()):err('恢复路径与其他运行任务重叠')
                if unified_stream.entry(target,dest):err('恢复目标已存在，请使用新文件名')
                source=Local.__new__(Local);source.root=protection.folder(self.console.data,ident)/r['id']
                unified_stream.put(source,'content',target,dest,r['digest'],None,j,self.console.stop.is_set)
            return {'ok':True,'path':dest}

    def set_enabled(self,ident,j,enabled):
        if enabled and j.get('copy_pending'):err('请先编辑任务副本，调整冲突路径后再启用')
        if enabled and j.get('stopping'):err('任务正在停止，请等待连接释放')
        j['enabled']=enabled;self.next[ident]=0;self.delete_approvals.pop(ident,None)
        if not enabled:
            self.queued.pop(ident,None)
            self.drop_watch(ident)
            control=self.cancel_sync.get(ident)
            if ident in self.busy and control is not None:
                j.update(stopping=True,message='正在停止，关闭本任务连接')
                if j['mode']!='archive':j['transfer_paused']=True
                control.set()
        self.wake.set()

    def run_stage(self,j,message):
        control=j.get('_stop')
        if control and control():err('任务已暂停或取消')
        with self.lock:
            live=self.jobs.get(j.get('id'))
            if live and not live.get('stopping'):live['message']=message

    def copy_task(self,obj):
        ident=obj.get('id')
        if not isinstance(ident,str):err('请选择任务')
        with self.lock:
            original=self.jobs.get(ident)
            if not original:err('任务不存在')
            if len(self.jobs)>=50:err('最多50个万物同源任务')
            names={j['name'] for j in self.jobs.values() if j['mode']==original['mode']}
            n=1
            while True:
                suffix=' 副本 '+str(n);name=original['name'][:100-len(suffix)]+suffix
                if name not in names:break
                n+=1
            new_id=secrets.token_hex(10)
            draft={k:copy.deepcopy(v) for k,v in original.items() if k in MIGRATION_FIELDS and k!='copy_pending'}
            draft.update(id=new_id,name=name,enabled=False,copy_pending=True,state='waiting',
                         message='副本待配置，请调整路径后启用',baseline={},last=None,conflicts=[])
            before=self.jobs;ordered={}
            for old_id,job in before.items():
                ordered[old_id]=job
                if old_id==ident:ordered[new_id]=draft
            self.jobs=ordered
            try:self.persist()
            except Exception:self.jobs=before;raise
            return {'job':self.public(draft)}

    def reorder_tasks(self,obj):
        mode=obj.get('mode');order=obj.get('order');expected=obj.get('expected')
        if mode not in MODES or not isinstance(order,list) or not isinstance(expected,list) or len(order)>50 or len(expected)>50 or any(not isinstance(x,str) for x in order+expected):
            err('任务排序参数无效')
        with self.lock:
            current=[i for i,j in self.jobs.items() if j['mode']==mode]
            if expected!=current:err('任务顺序已变化，请刷新后重试')
            if len(order)!=len(current) or set(order)!=set(current):err('任务排序范围不正确')
            if order==current:return {'ok':True}
            before=self.jobs;replacements=iter(order)
            # Restore the order in the selected mode without affecting any
            # other mode, task identity, execution state or cached history.
            new={}
            for i,j in before.items():
                key=next(replacements) if j['mode']==mode else i
                new[key]=before[key]
            self.jobs=new
            try:self.persist()
            except Exception:self.jobs=before;raise
            return {'ok':True}

    def handle(self,obj):
        action=obj.get('action')
        if action=='copy':return self.copy_task(obj)
        if action=='reorder':return self.reorder_tasks(obj)
        if action in ('run','run_incremental','resolve','fanout_retry','continue_transfer','approve_delete','retry_file','conflict_apply','fanout_conflict_apply','sentinel_enroll','watch_install','sync_history_restore','archive_cleanup_approve','archive_repair','restore_start','archive_retry_slot'):
            ident=obj.get('id')
            if isinstance(ident,str):
                with self.lock:
                    if self.jobs.get(ident,{}).get('copy_pending'):err('请先编辑任务副本，调整冲突路径后再执行')
        if action=='connections':return self.connections()
        if action=='archive_parallel':
            with self.lock:
                if 'limit' in obj:
                    limit=obj['limit']
                    if type(limit) is not int or not 1<=limit<=4:err('并行任务数须为1至4')
                    core.atomic_write(self.parallel_path,json.dumps({'limit':limit}).encode())
                    self.parallel_limit=limit;self.wake.set()
                return {'limit':self.parallel_limit}
        if action=='archive_sentinels':
            if obj.get('enroll') is True:err('压缩上传不再使用存储哨兵，请刷新页面')
            return {'sides':[]}
        if action=='archive_cleanup_approve':
            with self.lock:
                job=self.jobs.get(obj.get('id'))
                if not job or job['mode']!='archive' or job['id'] in self.busy or job['enabled'] or obj.get('confirm') is not True:err('请先暂停备份任务并确认清理')
                run=next((r for r in job.get('archive_history',[]) if r.get('stamp')==obj.get('stamp') and not r.get('complete')),None)
                record=next((r for r in (run or {}).get('files',[]) if r.get('slot')==obj.get('slot')),None)
                if not record or not record.get('cleanup_plan') or record['cleanup_plan']['token']!=obj.get('token'):err('清理计划已变化')
                record['cleanup_approval']=obj['token'];self.persist()
                return {'ok':True}
        if action in ('archive_catalog','archive_compare','archive_repair'):return archive_restore.history_action(self,obj)
        if action=='restore_start':return self.queue_restore(obj)
        if action=='restore_status':
            with self.lock:
                if obj.get('restore_id'):
                    result=self.restores.get(obj['restore_id'])
                    if not result:err('找不到恢复记录')
                    return {'restore':copy.deepcopy(result)}
                return {'restores':copy.deepcopy(list(self.restores.values())[::-1])}
        if action=='execution_history':
            ident,page=obj.get('id'),obj.get('page',1)
            if not isinstance(ident,str) or type(page) is not int or page<1:err('历史记录查询参数无效')
            with self.lock:
                if ident not in self.jobs:err('找不到任务')
            return self.console.unified_history.page(ident,page)
        if action=='execution_history_clear':
            ident=obj.get('id')
            if obj.get('confirm') is not True or not isinstance(ident,str):err('请确认清空执行历史')
            with self.lock:
                if ident not in self.jobs:err('找不到任务')
                return {'cleared':self.console.unified_history.clear(ident)}
        if action=='sync_queue':return self.sync_queue(obj.get('id'))
        if action in ('fanout_conflict_list','fanout_conflict_detail','fanout_conflict_apply'):return sync_fanout.conflict_action(self,obj)
        if action=='oneway_stats':
            with self.lock:
                j=self.jobs.get(obj.get('id'))
                if not j or j['mode']!='oneway':err('单向同步任务不存在')
                return {'targets':sync_fanout.summary(j,True)}
        if action in ('conflict_list','conflict_detail','conflict_apply','retry_file'):
            with self.lock:
                j=self.jobs.get(obj.get('id'))
                if j and j['mode']=='oneway' and j.get('extra_targets'):err('多目标请在目标运行统计中按目标处理冲突或重试')
            return sync_operations.handle(self,obj)
        if action in ('sync_health','sentinel_enroll'):return sync_operations.handle(self,obj)
        if action=='sync_details':
            page=obj.get('page',1)
            if type(page) is not int or page<1:err('页码无效')
            with self.lock:
                j=self.jobs.get(obj.get('id'))
                if not j or j['mode']=='archive':err('同步任务不存在')
                return self.journal.details(j['id'],page,obj.get('failed') is True)
        if action=='stop_transfer':
            with self.lock:
                ident=obj.get('id');j=self.jobs.get(ident)
                if not j or ident not in self.busy or ident not in self.cancel_sync:err('当前没有可停止的任务')
                self.set_enabled(ident,j,False);self.persist()
                return {'ok':True}
        if action=='continue_transfer':
            with self.lock:
                ident=obj.get('id');j=self.jobs.get(ident)
                if not j or j['mode']=='archive' or not j.get('transfer_paused') or ident in self.busy or ident in self.queued:err('当前没有可继续的传输')
                if j.get('delete_guard'):err('请先核对删除计划')
                self.queued[ident]=None;self.delete_approvals.pop(ident,None);self.wake.set()
                return {'ok':True}
        if action=='delete_plan':
            page=obj.get('page',1)
            if type(page) is not int or page<1:err('页码无效')
            with self.lock:
                j=self.jobs.get(obj.get('id'))
                if not j:err('任务不存在')
                guard=j.get('delete_guard',{})
                if obj.get('token')!=guard.get('token') or not guard.get('token'):err('删除计划已变化，请刷新')
                items=guard.get('items',[]);pages=max(1,(len(items)+99)//100);page=min(page,pages)
                return {'items':items[(page-1)*100:page*100],'total':len(items),'page':page,'pages':pages}
        if action in ('watch_check','watch_install'):return self.watch_tools(obj)
        if action in ('sync_history','sync_history_restore','sync_history_clear'):return self.sync_history(obj)
        if action=='archive_history':
            with self.lock:
                job=self.jobs.get(obj.get('id'))
                if not job or job.get('mode')!='archive':err('找不到压缩任务')
                history=job.get('archive_history',[])
                return {'history':copy.deepcopy(history[-100:]),'total':len(history),'busy':job['id'] in self.busy or job['id'] in self.queued,'message':job.get('message','')}
        if action=='archive_history_clear':
            ident,days,include_failed=obj.get('id'),obj.get('days'),obj.get('include_failed',False)
            if obj.get('confirm') is not True or not isinstance(ident,str) or type(days) is not int or days not in (0,7,30,90) or type(include_failed) is not bool:
                err('请确认备份历史清理范围')
            with self.lock:
                job=self.jobs.get(ident)
                if not job or job.get('mode')!='archive':err('找不到压缩任务')
                if ident in self.busy or ident in self.queued or any(r.get('job_id')==ident and r.get('state') in ('waiting','running') for r in self.restores.values()):
                    err('任务正在执行、排队或恢复，请完成后清理')
                history=job.get('archive_history',[])
                cutoff=time.time()-days*86400
                retained=[];protected=0;unfinished=0
                for run in history:
                    ts=run.get('time')
                    if days and (not isinstance(ts,(int,float)) or ts>=cutoff):
                        retained.append(run);continue
                    # Recovery of delayed/approved cleanup, uncertain hooks and
                    # legacy spool ownership depends on these records. Never
                    # silently discard them, even for explicit "all" cleanup.
                    pending_cleanup=not run.get('complete') and not run.get('direct_run') and job.get('archive_options',{}).get('cleanup_source') is True
                    pending_cleanup=pending_cleanup or any(not f.get('source_cleanup_done') and (f.get('cleanup_plan') or f.get('cleanup_after') or f.get('cleanup_approval')) for f in run.get('files',[]))
                    if pending_cleanup or run.get('spools') or any(v=='running' for v in run.get('hooks',{}).values()):
                        protected+=1;retained.append(run);continue
                    if not include_failed and not run.get('complete'):
                        unfinished+=1;retained.append(run);continue
                # Only edit the task's catalog. No storage API, file removal,
                # restore-history clearing or other task metadata is touched.
                cleared=len(history)-len(retained)
                if cleared:
                    job['archive_history']=retained
                    try:self.persist()
                    except Exception:job['archive_history']=history;raise
                return {'cleared':cleared,'remaining':len(retained),'protected':protected,'unfinished':unfinished}
        if action=='browse':
            ep=self.endpoint(obj.get('endpoint'))
            with self.open(ep) as storage:
                # Interactive discovery must not fail just because a Linux root
                # contains symlinks (e.g. /bin, /lib), sockets or device nodes.
                # Remote.list verifies the selected path and exposes only ordinary
                # files/directories; strict children() remains mandatory for sync,
                # archive scans and destructive folder operations.
                if storage.kind=='server':rows=storage.remote.list(ep['path'])
                elif storage.kind=='local':rows=storage.list(ep['path'])
                else:rows=children(storage,ep['path'])
                if storage.kind=='netdisk':rows=[e for e in rows if not unified_stream.excluded(e['path'],[])]
                return {'path':ep['path'],'entries':rows}
        if action=='file':
            ep=self.endpoint(obj.get('endpoint'))
            operation=obj.get('operation')
            if not isinstance(operation,dict):err('文件操作无效')
            path=sm.path(operation.get('path',''))
            kind=operation.get('action')
            if ep['service']=='netdisk' and unified_stream.excluded(path,[]):err('禁止操作网盘同步内部或恢复路径')
            with self.console.file_write_lock,self.open(ep) as storage:
                return picker_operation(storage,path,operation)
        if action=='list':
            with self.lock:return {'jobs':[self.public(j) for j in self.jobs.values()],'groups':self.groups}
        if action=='batch':
            mode=obj.get('mode');changes=obj.get('changes');op=obj.get('operation')
            if mode not in MODES or op not in ('group','enabled','run') or not isinstance(changes,list) or len(changes)>50:err('批量任务参数无效')
            with self.lock:
                groups=obj.get('groups') if op=='group' else None
                if groups is not None and (not isinstance(groups,list) or len(groups)>200 or any(not isinstance(g,str) or not g.strip() or len(g)>60 or any(ord(c)<32 for c in g) for g in groups)):err('分组列表无效')
                seen=set()
                for change in changes:
                    if not isinstance(change,dict) or not isinstance(change.get('id'),str):err('任务标识无效')
                    ident=change['id'];j=self.jobs.get(ident)
                    if ident in seen or not j or j['mode']!=mode:err('任务已变化，请刷新')
                    seen.add(ident)
                    if op=='group' and (not isinstance(change.get('group'),str) or len(change['group'])>60 or any(ord(c)<32 for c in change['group'])):err('分组名称无效')
                    if op=='enabled' and type(change.get('enabled')) is not bool:err('启停参数无效')
                    if op=='enabled' and change['enabled'] and j.get('copy_pending'):err('批量启用包含待配置副本，请先编辑副本')
                    if op=='enabled' and change['enabled'] and j.get('stopping'):err('任务正在停止，请等待连接释放')
                for change in changes:
                    ident=change['id'];j=self.jobs[ident]
                    if op=='group':j['group']=change['group'].strip()
                    elif op=='enabled':
                        self.set_enabled(ident,j,change['enabled'])
                    elif j.get('enabled',True) and ident not in self.busy and not isinstance(self.queued.get(ident),dict):self.delete_approvals.pop(ident,None);self.queued[ident]=None
                if groups is not None:
                    self.groups[mode]=list(dict.fromkeys(groups))
                    core.atomic_write(self.group_path,json.dumps(self.groups,ensure_ascii=False).encode())
                self.persist();self.wake.set()
            return {'ok':True}
        if action=='plan_batch':
            changes=obj.get('changes')
            if not isinstance(changes,list) or len(changes)>50:err('任务计划参数无效')
            cfg=self.read_plans()
            with self.lock:
                for x in changes:
                    if not isinstance(x,dict) or x.get('id') not in self.jobs:err('任务不存在')
                    task_plan.resolve(x,cfg)
                for x in changes:
                    j=self.jobs[x['id']]
                    for key in ('plan_source','plan'):
                        if key in x:j[key]=x[key]
                        else:j.pop(key,None)
                    self.plan_deadlines.pop(x['id'],None)
                self.persist();self.wake.set()
            return {'ok':True}
        if action=='save_batch':
            drafts=obj.get('jobs')
            if not isinstance(drafts,list) or not 1<=len(drafts)<=50:err('请选择1至50个同步对象')
            with self.lock:
                previous=copy.deepcopy(self.jobs);previous_next=dict(self.next);previous_queue=dict(self.queued)
                try:
                    result=[self.handle({'action':'save','job':draft})['job'] for draft in drafts]
                except Exception:
                    self.jobs=previous;self.next=previous_next;self.queued=previous_queue;self.persist();raise
            return {'jobs':result}
        if action=='save':
            j=self.draft(obj.get('job') or {})
            ident=obj.get('id') or secrets.token_hex(10)
            with self.lock:
                if ident in self.busy:err('任务执行中，请稍后修改')
                old=self.jobs.get(ident)
                if obj.get('id') and not old:err('任务不存在')
                if old and not old.get('copy_pending'):
                    # An ordinary edit must never silently redirect an existing
                    # task to a newly authorized account under the same profile ID.
                    previous={ep['profile_id']:ep.get('netdisk_revision') for ep in self.job_endpoints(old) if ep['service']=='netdisk'}
                    for ep in self.job_endpoints(j):
                        if ep['service']=='netdisk' and ep['profile_id'] in previous and previous[ep['profile_id']]!=ep['netdisk_revision']:
                            err('原任务绑定的网盘已变更，请重新核对网盘连接并新建任务')
                if not old and len(self.jobs)>=50:err('最多50个万物同源任务')
                overlap=any(self.endpoint_conflict(e,g) for other_id,other in self.jobs.items()
                            if other_id!=ident and not other.get('copy_pending')
                            for e in self.job_endpoints(j) for g in self.job_endpoints(other))
                if overlap:
                    if old and old.get('copy_pending') and not j['enabled']:j['copy_pending']=True
                    else:err('任务路径与其他万物同源任务重叠，请避免循环同步')
                unchanged=old and all(old.get(k)==j[k] for k in ('mode','a','b','directory')) and old.get('extra_peers',[])==j.get('extra_peers',[])
                j.update(id=ident,group=j.get('group',old.get('group','') if old else ''),state='waiting',message='副本待配置，请调整路径后启用' if j.get('copy_pending') else '等待执行',baseline=old.get('baseline',{}) if unchanged else {},last=old.get('last') if unchanged else None,conflicts=[])
                if j['mode']!='archive' and unchanged:
                    j['dir_baseline']=old.get('dir_baseline',{})
                    j['root_identities']=old.get('root_identities',{})
                    j['sentinels']=old.get('sentinels',{})
                    if j.get('extra_peers'):j['group_indexes']=old.get('group_indexes',[])
                if j['mode']=='archive' and unchanged and all(old.get(k)==j.get(k) for k in ('selections','archive_mode')) and old.get('extra_targets',[])==j.get('extra_targets',[]):
                    j['archive_history']=old.get('archive_history',[])
                if j['mode']=='oneway':sync_fanout.reconfigure(j,old)
                self.jobs[ident]=j
                self.delete_approvals.pop(ident,None)
                self.next[ident]=0
                self.plan_deadlines.pop(ident,None)
                self.drop_watch(ident)
                self.queued.pop(ident,None)
                self.persist();self.wake.set()
                return {'job':self.public(j)}
        ident=obj.get('id')
        if not isinstance(ident,str):err('请选择任务')
        with self.lock:
            j=self.jobs.get(ident)
            if not j:err('任务不存在')
            if action=='approve_delete':
                guard=j.get('delete_guard') or {}
                if j['enabled'] or ident in self.busy or obj.get('confirm') is not True or not guard.get('token') or obj.get('token')!=guard['token']:err('任务须暂停且删除计划必须一致，请重新核对')
                self.delete_approvals[ident]=guard['token'];self.queued[ident]=guard.get('prefer');self.wake.set()
            elif action=='archive_retry_slot':
                if ident in self.busy or ident in self.queued:err('任务正在运行或排队，请等待完成')
                stamp,slot=obj.get('stamp'),obj.get('slot')
                archive_backup.retry_record(j,stamp,slot)
                self.queued[ident]={'archive_retry':{'stamp':stamp,'slot':slot}}
                self.wake.set()
            elif action=='fanout_retry':
                if j['mode']!='oneway' or not j.get('extra_targets') or ident in self.busy:err('当前不是可操作的多目标任务')
                key=obj.get('target')
                if key not in [sync_fanout.key(ep) for ep in sync_group.endpoints(j)[1:]]:err('目标端不存在')
                self.queued[ident]='fanout-retry:'+key;self.wake.set()
            elif action in ('run','run_incremental','resolve'):
                if ident in self.busy or isinstance(self.queued.get(ident),dict):err('任务执行中或已排队')
                resolution=obj.get('prefer') if action=='resolve' else None
                if action=='resolve' and (resolution not in list(sync_group.SIDES[:2+len(j.get('extra_peers',[]))]) or (j['mode']=='oneway' and resolution!='a')):err('请选择冲突处理方向')
                if action=='resolve' and obj.get('confirm') is not True:err('请确认冲突处理')
                if action=='resolve' and j['mode']=='oneway' and j.get('extra_targets'):err('请选择具体目标处理冲突')
                if action=='run_incremental' and j['mode'] not in ('oneway','twoway'):err('增量执行仅适用于同步任务')
                self.delete_approvals.pop(ident,None);self.queued[ident]={'sync_incremental':True} if action=='run_incremental' else resolution
                self.wake.set()
            elif action=='toggle':
                if type(obj.get('enabled')) is not bool:err('任务开关无效')
                self.set_enabled(ident,j,obj['enabled']);self.persist()
            elif action=='delete':
                if ident in self.busy:err('任务执行中，不能删除')
                if obj.get('confirm') is not True:err('请确认删除任务')
                self.sync_queues.pop(ident,None);self.jobs.pop(ident);self.delete_approvals.pop(ident,None);self.queued.pop(ident,None);self.next.pop(ident,None);self.drop_watch(ident);self.persist()
            else:err('未知操作')
        return {'ok':True}

    def targeted(self,j,a,b):
        if not j.get('_events') or not j.get('last_full') or time.time()-j['last_full']>=3600:return None
        old=j.get('baseline',{});paths=set()
        for side,rel in j['_events']:
            if rel is None:return None
            if j['directory']:
                rel=sm.path(rel)
                if any(k.startswith(rel+'/') for k in old):return None
            paths.add(rel)
        baseline=copy.deepcopy(old);ia=copy.deepcopy(j.get('index_a',{}));ib=copy.deepcopy(j.get('index_b',{}))
        conflicts=set(j.get('conflicts',[]));changed=0
        checked=[]
        for rel in sorted(paths):
            pa,pb=join(j['a']['path'],rel),join(j['b']['path'],rel)
            ea,eb=entry(a,pa),entry(b,pb)
            if (ea and ea['directory']) or (eb and eb['directory']):return None
            if j['directory'] and (not entry(a,j['a']['path']) or not entry(b,j['b']['path'])):return None
            checked.append((rel,pa,pb,ea,eb))
        for rel,pa,pb,ea,eb in checked:
            def fetch(s,p,e):
                if not e:return None
                raw,ver=s.read(p)
                return core.digest(raw),raw,ver
            av,bv=fetch(a,pa,ea),fetch(b,pb,eb)
            ah,bh=av[0] if av else None,bv[0] if bv else None
            direction=choose(j['mode'],ah,bh,old.get(rel),j['initial'],j['mirror'])
            # Never use an incomplete event scan to delete an unknown target.
            if direction=='a':put(b,pb,av,bv);bh=ah;changed+=1
            elif direction=='b':put(a,pa,bv,av);ah=bh;changed+=1
            elif direction=='delete-a':remove(a,pa,av);ah=None;changed+=1
            elif direction=='delete-b':remove(b,pb,bv);bh=None;changed+=1
            elif direction=='conflict':conflicts.add(rel or j['a']['path']);continue
            conflicts.discard(rel or j['a']['path'])
            if ah is not None or bh is not None:baseline[rel]=[ah,bh]
            else:baseline.pop(rel,None)
            ia.pop(rel,None);ib.pop(rel,None)
        j['index_a']=ia;j['index_b']=ib
        return baseline,sorted(conflicts),changed,'文件事件同步完成'

    def execute(self,j,resolution):
        if j['mode']=='archive' and isinstance(resolution,dict) and 'archive_retry' in resolution:j['_archive_retry']=resolution['archive_retry']
        with (nullcontext() if j.get('_archive_parallel') else self.console.file_write_lock), ExitStack() as stack:
            cloud_stores={}
            control=j.get('_stop')
            def check():
                if control and control():err('任务已暂停或取消')
            check()
            def connect(ep):
                check()
                self.run_stage(j,'正在连接'+({'server':'服务器','netdisk':'网盘','local':'本地存储','github':'GitHub','webdav':'WebDAV'}.get(ep['service'],'存储'))+' · '+ep.get('path',''))
                # Within one run, use one client per saved netdisk connection.
                # In particular, Baidu refresh-token rotation must not race a
                # second client still holding the old refresh token.
                ident=ep['profile_id'] if ep['service']=='netdisk' else None
                if ident is not None and ident in cloud_stores:
                    storage=cloud_stores[ident];storage.check_binding();return storage
                archive=j['mode']=='archive';options=j.get('archive_options',{})
                attempts=options.get('retries',2)+1 if archive and options.get('reconnect',True) else 1
                for attempt in range(attempts):
                    try:
                        storage=self.open(ep,archive)
                        if isinstance(control,RunControl):
                            storage._unified_control=control
                            if storage.kind in ('github','webdav'):control.bind_client(storage.client)
                        storage=stack.enter_context(storage)
                        check()
                        if ident is not None:
                            if archive:storage.client._transfer_workers=options.get('upload_workers',4)
                            cloud_stores[ident]=storage
                        return storage
                    except Exception:
                        check()
                        if attempt+1==attempts:raise
                        if isinstance(control,RunControl):control.wait(min(8,2**attempt));check()
                        else:time.sleep(min(8,2**attempt))
            if j['mode']=='archive':
                self.run_stage(j,'正在检查备份路径')
                sources=[{**j['a'],'path':x['path']} for x in j.get('selections',[])] or [j['a']]
                targets=[j['b'],*j.get('extra_targets',[])]
                for i,target in enumerate(targets):
                    if any(self.endpoint_conflict(target,e) for e in sources+targets[:i]):err('运行时检测到源端或目标路径重叠')
            if j.get('extra_peers') and j.get('sync_options',{}).get('offline_copy') and resolution is None and not j.get('_delete_approval') and not j.get('delete_guard'):
                peers=sync_group.endpoints(j);stores=[]
                for idx,ep in enumerate(peers):
                    if unified_stream.excluded(ep['path'],[]) or any(self.endpoint_conflict(ep,old) for old in peers[:idx]):err('多端同步路径无效或重叠')
                    try:store=connect(ep)
                    except Exception:
                        if ep['service']=='local':raise
                        store=None
                    stores.append(store)
                for idx,(store,ep) in enumerate(zip(stores,peers)):
                    if store is None:continue
                    if store.kind=='local' and store.locate(ep['path']).is_relative_to(Path(self.console.data).resolve()/protection.PREFIX):err('禁止同步保护历史目录')
                    if store.kind!='local':store.max_bytes=archive_backup.GITHUB_LIMIT if store.kind=='github' else float('inf')
                    for other,old in zip(stores[:idx],peers[:idx]):
                        if other is not None and self.same(store,other,ep,old):err('多端同步目录重叠')
                if any(st is None for st in stores):return sync_group.offline_copy(self,j,stores)
                # All peers are online; use the normal group reconciliation path.
                j['root_identities']=sync_safety.guard(j,stores,peers)
                j['_guard']=sync_safety.guard_callback(j,stores,peers)
                unified_stream.cleanup_local_stages(self,j,stores,peers)
                result=sync_group.execute(self,j,stores,resolution)
                j['root_identities']=sync_safety.identities(stores,peers,j['directory'])
                return result
            if j['mode']=='oneway' and j.get('extra_targets'):return sync_fanout.execute(self,j,connect,resolution)
            a=connect(j['a'])
            def archive_target(ep):
                try:return connect(ep)
                except Exception:
                    check()
                    dest=self.open(ep,True);dest._archive_offline=True
                    if getattr(dest,'client',None):stack.callback(dest.client.session.close)
                    return dest
            b=archive_target(j['b']) if j['mode']=='archive' and j.get('extra_targets') else connect(j['b'])
            if j['mode']!='archive':
                for storage,ep in ((a,j['a']),(b,j['b'])):
                    if unified_stream.excluded(ep['path'],[]) or storage.kind=='local' and storage.locate(ep['path']).is_relative_to(Path(self.console.data).resolve()/protection.PREFIX):err('禁止同步保护历史目录')
            if j['mode']!='archive':
                for endpoint in (a,b):
                    if endpoint.kind!='local':endpoint.max_bytes=archive_backup.GITHUB_LIMIT if endpoint.kind=='github' else float('inf')
            ap,bp=j['a']['path'],j['b']['path']
            if self.same(a,b,j['a'],j['b']):err('源和目标重叠，禁止递归同步')
            mode=j['mode'];directory=j['directory']
            if mode=='archive':
                if j.get('extra_targets'):
                    targets=[(b,bp)]
                    for ep in j['extra_targets']:
                        dest=archive_target(ep)
                        for item in j.get('selections') or [{'path':ap}]:
                            if self.same(a,dest,{**j['a'],'path':item['path']},ep):err('源与附加目标重叠')
                        targets.append((dest,ep['path']))
                    b=archive_backup.MultiTarget(targets,j.get('archive_mode')=='separate','.tar.gz' if a.kind=='server' else '.zip')
                def archive_guard():
                    check();archive_backup.check_bindings(a,b);check()
                j['_archive_guard']=archive_guard
                j['_archive_guard']()
                self.run_stage(j,'正在准备压缩')
                return archive_backup.execute(self,j,a,b)
            if j.get('extra_peers'):
                peers=sync_group.endpoints(j);stores=[a,b]
                for ep in peers[2:]:stores.append(connect(ep))
                for i,(storage,ep) in enumerate(zip(stores,peers)):
                    if unified_stream.excluded(ep['path'],[]) or storage.kind=='local' and storage.locate(ep['path']).is_relative_to(Path(self.console.data).resolve()/protection.PREFIX):err('禁止同步保护历史目录')
                    if storage.kind!='local':storage.max_bytes=archive_backup.GITHUB_LIMIT if storage.kind=='github' else float('inf')
                    for other,other_ep in zip(stores[:i],peers[:i]):
                        if self.same(storage,other,ep,other_ep) or self.endpoint_conflict(ep,other_ep):err('多端同步目录重叠')
                j['root_identities']=sync_safety.guard(j,stores,peers)
                j['_guard']=sync_safety.guard_callback(j,stores,peers)
                unified_stream.cleanup_local_stages(self,j,stores,peers)
                result=sync_group.execute(self,j,stores,resolution)
                j['root_identities']=sync_safety.identities(stores,peers,directory)
                return result
            j['root_identities']=sync_safety.guard(j,[a,b],[j['a'],j['b']])
            j['_guard']=sync_safety.guard_callback(j,[a,b],[j['a'],j['b']])
            unified_stream.cleanup_local_stages(self,j,[a,b],[j['a'],j['b']])
            def sync():
                result=unified_stream.execute(self,j,a,b,resolution)
                j['root_identities']=sync_safety.identities([a,b],[j['a'],j['b']],directory)
                return result
            options={**protection.settings(j),'_stop':j.get('_stop',self.console.stop.is_set)}
            # Hooks are explicit-run/plan only; watcher events must never create command loops.
            hooks=(j.get('_manual') or j.get('_force_full') or j.get('_scheduled')) and not j.get('transfer_paused')
            if not hooks:return sync()
            try:
                archive_backup.run_hook(a,options,'before_command')
                result=sync()
                j['_partial_baseline']=result[0]
                if not result[1] and not j.get('_stop',self.console.stop.is_set)():archive_backup.run_hook(a,options,'after_command')
            except Exception:
                try:
                    if not j.get('_stop',self.console.stop.is_set)():archive_backup.run_hook(a,options,'failure_command')
                except Exception as exc:core.LOG.warning('同步失败处理命令未完成：%s',core.safe_error(exc))
                raise
            if result[1] and not j.get('_stop',self.console.stop.is_set)():archive_backup.run_hook(a,options,'failure_command')
            return result

    def drop_watch(self,ident):
        for w in self.watchers.pop(ident,[]):w.close()
        self.events.pop(ident,None)
        self.event_paths.pop(ident,None)
    def event(self,ident,side,path):
        with self.lock:
            if ident in self.jobs and self.jobs[ident]['enabled']:
                if path and unified_stream.excluded(path,[]):return
                now=time.monotonic()
                self.events[ident]=min(now+2,self.events.get(ident,now+2)+1)
                pending=self.event_paths.setdefault(ident,set())
                pending.add((side,path))
                if len(pending)>1000:pending.clear();pending.add((side,None))
                self.wake.set()
    def monitor(self,ident,j):
        if not j['enabled'] or j['mode']=='archive':
            self.drop_watch(ident);return
        now=time.monotonic()
        existing=self.watchers.get(ident)
        if existing and all(w.thread.is_alive() for w in existing):return
        if now<self.watch_retry.get(ident,0):return
        self.watch_retry[ident]=now+30
        for w in self.watchers.pop(ident,[]):w.close()
        ws=[]
        for side,ep in zip(sync_group.SIDES,sync_group.endpoints(j)):
            if side!='a' and j['mode']=='oneway':continue
            if ep['service']=='server' and j.get('sync_options',{}).get('remote_watch',True):
                try:
                    cfg=sm.saved(self.console,ep,'server')
                    if cfg['protocol']=='sftp':
                        ws.append(RemoteWatch(cfg,self.console.data,ep['path'],j['directory'],lambda path,ident=ident,side=side:self.event(ident,side,path)));ws[-1].side=side
                except Exception:pass
                continue
            if ep['service']!='local':continue
            try:
                with self.open(ep) as s:
                    p=s.locate(ep['path'])
                    folder=p if j['directory'] and p.is_dir() else p.parent
                    if folder.is_dir():
                        def notify(path,ident=ident,side=side,p=p,directory=j['directory']):
                            if path is None:self.event(ident,side,None);return
                            try:
                                if directory:rel=path.relative_to(p).as_posix();self.event(ident,side,None if rel=='.' else rel)
                                elif path==p:self.event(ident,side,'')
                            except ValueError:pass
                        ws.append(Watch(folder,j['directory'],notify));ws[-1].side=side
            except Exception:pass
        self.watchers[ident]=ws
    def delay(self,ident,j):
        services=[e['service'] for e in sync_group.endpoints(j)]
        full=protection.settings(j)['full_seconds'] if j['mode']!='archive' else max(3600,j['interval'])
        if j['mode'] in ('oneway','twoway') and j.get('audit_remaining',0)>0:
            return 120 if 'github' in services else 30 if any(s!='local' for s in services) else 3
        if j.get('extra_peers') or (j['mode']=='oneway' and j.get('extra_targets')):return min(full,max(120 if 'github' in services else 30 if any(s!='local' for s in services) else 15,j['interval']))
        if 'github' in services:return min(full,max(120,j['interval']))
        if any(s!='local' for s in services):return min(full,max(30,j['interval']))
        ws=self.watchers.get(ident,[])
        return full if len(ws)==(1 if j['mode']=='oneway' else 2) and all(w.ready for w in ws) else min(full,max(15,j['interval']))

    def loop(self):
        # Only the scheduler owns the shared writer gate. Archive workers may
        # run concurrently while it is held; regular file writes and sync remain exclusive.
        active={};gate=False
        with ThreadPoolExecutor(max_workers=4) as pool:
            try:
                while not self.console.stop.is_set():
                    for ident,(future,_) in list(active.items()):
                        if not future.done():continue
                        try:future.result()
                        except Exception as exc:
                            core.LOG.error('压缩任务工作线程异常：%s',core.safe_error(exc))
                            with self.lock:
                                self.busy.discard(ident);self.cancel_sync.pop(ident,None)
                                if ident in self.jobs:
                                    self.jobs[ident].pop('stopping',None);self.jobs[ident].update(state='error',message=core.safe_error(exc))
                                    self.persist()
                        active.pop(ident,None)
                    if gate and not active:
                        lock=self.console.file_write_lock
                        if hasattr(lock,'acquire_exclusive'):lock.__exit__(None,None,None)
                        else:lock.release()
                        gate=False
                    restore=None
                    with self.lock:
                        if self.restore_queue and not active:restore=self.restore_queue.pop(0)
                        waiting_restore=bool(self.restore_queue)
                    if restore:
                        self.run_restore(restore);continue
                    if waiting_restore:
                        self.wake.wait(1);self.wake.clear();continue
                    batch=[]
                    try:config=self.read_plans()
                    except Exception:config=self.plan_config
                    with self.lock:
                        now=time.monotonic()
                        for ident,j in self.jobs.items():
                            if ident in self.busy or ident in active:continue
                            if j.get('copy_pending'):
                                self.queued.pop(ident,None);self.drop_watch(ident);continue
                            try:plan=task_plan.resolve(j,config)
                            except ValueError:plan={'mode':'manual','interval':1800,'times':[]}
                            if plan and j['enabled']:
                                prior=self.plan_deadlines.get(ident)
                                if not prior or prior[0]!=plan:
                                    self.plan_deadlines[ident]=(plan,now+task_plan.next_delay(plan))
                                planned_due=self.plan_deadlines[ident][1]
                                j['next_plan']=None if planned_due==float('inf') else time.time()+max(0,planned_due-now)
                            else:
                                self.plan_deadlines.pop(ident,None);planned_due=float('inf');j['next_plan']=None
                            if plan:self.drop_watch(ident)
                            else:self.monitor(ident,j)
                            if not plan and j['enabled'] and j['mode']!='archive' and not self.failures.get(ident):
                                self.next[ident]=min(self.next.get(ident,0),now+self.delay(ident,j))
                            remote=any(ep['service']!='local' for ep in sync_group.endpoints(j))
                            watch_ready=any(w.ready for w in self.watchers.get(ident,[]))
                            gap=120 if any(ep['service']=='github' for ep in sync_group.endpoints(j)) else 2 if watch_ready or not remote else 30
                            due=self.events.get(ident,float('inf'))<=now and not self.failures.get(ident) and now>=self.last_run.get(ident,-1e9)+gap
                            if ident in self.queued or (j['enabled'] and ((plan is not None and now>=planned_due and now>=self.next.get(ident,0)) or (plan is None and j['mode']!='archive' and (now>=self.next.get(ident,0) or due)))):
                                peers=[entry[1] for entry in active.values()]+[item[1] for item in batch]
                                if peers and (len(peers)>=self.parallel_limit or not all(self.parallel_safe(j,peer) for peer in peers)):continue
                                if plan and now>=planned_due:self.plan_deadlines[ident]=(plan,now+task_plan.next_delay(plan))
                                picked=ident;manual=ident in self.queued;resolution=self.queued.pop(ident,None);self.events.pop(ident,None);pending=self.event_paths.pop(ident,set());self.busy.add(ident);self.last_run[ident]=now
                                incremental=isinstance(resolution,dict) and resolution.get('sync_incremental') is True
                                if incremental:resolution=None
                                j['state']='running';j['message']='等待存储操作释放' if not gate else '正在准备任务';j.pop('stopping',None);draft=copy.deepcopy(j);draft['_manual']=manual;draft['_force_full']=manual and not incremental;draft['_delete_approval']=self.delete_approvals.pop(ident,None) if manual else None;draft['_scheduled']=bool(plan and not manual);draft['_events']=list(pending) if not manual or incremental else [];draft['_events_only']=bool(due and not manual and plan is None and now<self.next.get(ident,0))
                                self.cancel_sync[ident]=RunControl(self.console.stop.is_set)
                                if j['mode']!='archive':j.pop('transfer_paused',None)
                                batch.append((picked,draft,resolution))
                                if len(active)+len(batch)>=self.parallel_limit:break
                    if not batch:
                        self.wake.wait(1);self.wake.clear();continue
                    if not gate:
                        lock=self.console.file_write_lock
                        stopped=lambda:self.console.stop.is_set() or all(self.cancel_sync[item[0]].is_set() for item in batch)
                        if hasattr(lock,'acquire_exclusive'):
                            gate=lock.acquire_exclusive(stopped)
                        else:
                            while not stopped():
                                if lock.acquire(timeout=.1):gate=True;break
                        if not gate:
                            for item in batch:self.cancel_sync[item[0]].set()
                            # All selected jobs were stopped while awaiting the writer gate;
                            # retire them without touching any storage.
                            for item in batch:
                                item[1]['_archive_parallel']=True
                                self.run_one(*item)
                            continue
                    for item in batch:
                        ident,draft,_=item;draft['_archive_parallel']=True
                        active[ident]=(pool.submit(self.run_one,*item),draft)
            finally:
                # Interrupt task-owned channels on shutdown, then wait for safe unwind.
                with self.lock:
                    for control in self.cancel_sync.values():control.set()
                for future,_ in active.values():
                    try:future.result()
                    except Exception as exc:core.LOG.error('压缩任务退出异常：%s',core.safe_error(exc))
                if gate:
                    lock=self.console.file_write_lock
                    if hasattr(lock,'acquire_exclusive'):lock.__exit__(None,None,None)
                    else:lock.release()

    def run_one(self,picked,draft,resolution):
        mode_label=MODE_LABELS.get(draft.get('mode'), '万物同源')
        core.LOG.info('[万物同源][%s] %s：开始执行%s',mode_label,draft['name'],'（手动）' if draft.get('_manual',draft.get('_force_full')) else '（计划/监控）')
        run=None;cancel=None;started=time.monotonic();metrics={'files':0,'bytes':0};metric_lock=threading.Lock()
        def metric(size):
            with metric_lock:metrics['files']+=1;metrics['bytes']+=size
        try:
            with self.lock:cancel=self.cancel_sync.setdefault(picked,RunControl(self.console.stop.is_set))
            draft['_stop']=cancel if isinstance(cancel,RunControl) else lambda:self.console.stop.is_set() or cancel.is_set()
            if draft['_stop']():err('任务已暂停或取消')
            if draft['mode']!='archive':
                opts=draft.get('sync_options',{})
                draft['_recoverable']=bool(opts.get('smart_recovery') and draft.get('enabled') and not draft.get('mirror') and not draft.get('_manual',draft.get('_force_full')) and not draft.get('_scheduled') and draft.get('initial')=='safe' and opts.get('conflict_policy','manual')=='manual' and not any(opts.get(k) for k in ('before_command','after_command','failure_command')))
                run=self.journal.begin(draft)
                draft['_journal']=lambda path,op,state,error='':self.journal.event(picked,run,path,op,state,error)
                draft['_checkpoint']=lambda path,value:self.journal.checkpoint(picked,run,path,value)
                draft['_register_stage']=lambda path,st:self.journal.register_stage(picked,path,st)
                draft['_forget_stage']=self.journal.forget_stage
                if draft['mode']=='oneway':draft['_copy_metric']=metric
                if draft['mode']=='oneway' and draft.get('extra_targets'):
                    def save_target(key,state,roots):
                        with self.lock:
                            live=self.jobs[picked];live.setdefault('fanout_states',{})[key]=copy.deepcopy(state);live['root_identities']=dict(roots);self.persist()
                    draft['_save_target']=save_target
                if draft['_recoverable']:
                    recovery_lock=threading.Lock();recovery_disabled=False
                    def disable_recovery():
                        nonlocal recovery_disabled
                        with recovery_lock:
                            if not recovery_disabled:self.journal.disable_recovery(picked,run);recovery_disabled=True
                    draft['_disable_recovery']=disable_recovery
                with self.lock:
                    self.sync_queues[picked]={}
                last={};progress_lock=threading.Lock()
                def progress(stage,path,done,total):
                    now=time.monotonic();key=(stage,path)
                    with progress_lock:
                        if now-last.get(key,0)>=.5 or done==total:
                            last[key]=now;self.sync_report(picked,stage,path,done,total)
                draft['_report']=progress
                draft['_queue']=lambda path,state,error:self.sync_queue_event(picked,path,state,error)
            baseline,conflicts,changed,message=self.execute(draft,resolution)
            result=dict(state='conflict' if conflicts else 'success',message=message if not conflicts else '发现双端差异，请确认冲突处理',baseline=baseline,conflicts=conflicts,changed=changed,index_a=draft.get('index_a',{}),index_b=draft.get('index_b',{}),last_full=draft.get('last_full',0),dir_baseline=draft.get('dir_baseline',{}))
            if draft.get('extra_peers'):result['group_indexes']=draft.get('group_indexes',[])
            if draft['mode'] in ('oneway','twoway'):result.update(audit_cursor=draft.get('audit_cursor'),audit_remaining=draft.get('audit_remaining',0))
            if draft['mode']=='oneway':result['last_target_scan']=draft.get('last_target_scan',0)
            if draft['mode']!='archive':result['root_identities']=draft.get('root_identities',{})
            if conflicts:
                core.LOG.warning('[万物同源][%s] %s：检测到 %s 项冲突：%s',mode_label,draft['name'],len(conflicts),'、'.join(conflicts[:5]))
            else:
                core.LOG.info('[万物同源][%s] %s：执行完成，%s，变更 %s 项',mode_label,draft['name'],message,changed)
        except Exception as exc:
            result=dict(state='error',message=core.safe_error(exc))
            if draft['mode']!='archive' and run is None:result['enabled']=False
            if draft['mode']!='archive' and 'root_identities' in draft:result['root_identities']=draft['root_identities']
            if draft.get('_blocked_delete'):result.update(state='blocked',enabled=False,delete_guard={**draft['_blocked_delete'],'prefer':resolution})
            if '_partial_baseline' in draft:
                result.update(baseline=draft['_partial_baseline'],index_a={},index_b={},last_full=0,audit_cursor=None,audit_remaining=0,last_target_scan=0)
                if draft.get('extra_peers'):result['group_indexes']=[]
            core.LOG.error('[万物同源][%s] %s：执行失败：%s',mode_label,draft['name'],result['message'])
        with self.lock:
            if draft['mode']=='oneway':
                if draft.get('extra_targets'):
                    result['fanout_states']=draft.get('fanout_states',{});result['root_identities']=draft.get('root_identities',{})
                    if result['state']=='success' and any(x.get('state')=='error' for x in result['fanout_states'].values()):result.update(state='error',message=result.get('message','')+'；部分目标等待重试')
                else:result['oneway_stats']=sync_fanout.account(draft.get('oneway_stats',{}),result['state'],result.get('changed',0),metrics,time.monotonic()-started)
            if cancel is not None and cancel.is_set() and result['state']!='blocked':
                result.update(state='waiting',enabled=False,message='任务已停止，已完成及可恢复数据保留')
                if draft['mode']!='archive':result['transfer_paused']=True
            self.cancel_sync.pop(picked,None)
            j=self.jobs[picked]
            if draft.get('mode')=='archive' and isinstance(resolution,dict) and resolution.get('archive_retry') and result['state']!='success':
                req=resolution['archive_retry']
                old_run=next((r for r in j.get('archive_history',[]) if r.get('stamp')==req['stamp']),None)
                slot=(old_run or {}).get('slot_results',{}).get(str(req['slot']))
                if slot and slot.get('state')=='error':
                    slot['detail']=result.get('message','')[:500];slot['time']=int(time.time())
            # A no-change scan creates logically identical dictionaries.
            # Retain their identity so persist() can reuse the SQLite cache
            # generation instead of rewriting every file's fingerprint.
            if draft['mode']!='archive':
                for key in ('index_a','index_b','group_indexes'):
                    if key in result and key in j and result[key]==j[key]:result[key]=j[key]
            j.update(result,last=int(time.time()));j.pop('sync_progress',None);j.pop('archive_progress',None);j.pop('stopping',None)
            for key in list(self.sync_speeds):
                if key[0]==picked:self.sync_speeds.pop(key,None)
            if result['state']!='blocked':j.pop('delete_guard',None)
            if result['state']=='blocked':
                self.drop_watch(picked);self.failures.pop(picked,None);delay=0
            elif draft.get('plan_source','legacy')!='legacy':
                delay=0
                if result['state']=='error':delay=60
            elif result['state']=='error' and j['mode']=='oneway' and j.get('extra_targets') and result.get('message','').startswith('多目标同步'):
                self.failures.pop(picked,None);delay=min(self.delay(picked,j),30)
            elif result['state']=='error':
                self.failures[picked]=min(8,self.failures.get(picked,0)+1)
                if j['mode']=='archive':delay=min(3600,max(30,self.delay(picked,j))*2**self.failures[picked])
                else:delay=min(300,max(5,min(120,j['interval']))*2**self.failures[picked])
            else:
                self.failures.pop(picked,None);delay=self.delay(picked,j)
                # Fixed remote fallback interval; unstable files get a short recheck.
                if draft.get('_deferred'):
                    delay=min(delay,max(2,min(30,draft.get('sync_options',{}).get('stable_seconds',2))))
            ws=self.watchers.get(picked,[])
            j['monitor_mode']='SSH 事件 + 增量轮询' if any(isinstance(w,RemoteWatch) and w.ready for w in ws) else '本地事件 + 定期校验' if any(w.ready for w in ws) else '增量轮询'
            deadline=time.monotonic()+delay
            self.next[picked]=min(self.next.get(picked,deadline),deadline) if draft.get('_events') and result['state']!='error' else deadline
            self.busy.discard(picked)
            self.persist()
            if run is not None:self.journal.finish(picked,run)
        # Record execution independently of the archive catalog/protection copies.
        # Do not flood the history with automatic no-change checks.
        try:
            state=result['state'];changed=result.get('changed')
            if state=='success' and changed==0:state='unchanged'
            self.console.unified_history.record({'name':picked,'target':draft['name'],'sync_type':draft['mode']},state,{'changed':changed},bool(draft.get('_manual',draft.get('_force_full'))),result.get('message'))
        except Exception as exc:
            core.LOG.error('[万物同源][%s] %s：历史记录保存失败：%s',mode_label,draft['name'],core.safe_error(exc))
