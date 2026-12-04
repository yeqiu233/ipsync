"""Private, verified sync recovery copies and deletion preflight."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import time

import main as core

PREFIX='.ipsync-sync-history'
DEFAULTS=dict(history=True,recycle=True,conflict_copy=True,conflict_policy='manual',
              keep_versions=5,keep_days=30,history_mib=5120,
              delete_count=100,delete_percent=20,delete_mib=5120,
              full_seconds=3600,download_kib=0,upload_kib=0,
              detect_moves=True,block_delta=False,file_retries=2,file_workers=1,hook_timeout=300,before_command='',after_command='',failure_command='')

def settings(job):
    return {**DEFAULTS,**job.get('sync_options',{})}

def capabilities(mode,protocols,directory,mirror,scheduled):
    group=len(protocols)>2
    source,target=protocols[:2]
    native=('local','sftp')
    destinations=[target] if mode=='oneway' else protocols
    watched=[source] if mode=='oneway' else protocols
    return dict(group=group,remote_watch=not scheduled and 'sftp' in watched,
                resume='sftp' in destinations,block_delta='sftp' in destinations or (source=='sftp' and target=='local'),
                permissions=(source in native and target in native) if mode=='oneway' else sum(p in native for p in protocols)>=2,
                file_workers=not group and all(p in native for p in protocols),
                detect_moves=not group and directory and mirror and any(p in native for p in destinations),
                hooks=not group and source=='sftp',recycle=mirror,
                upload_kib=any(p!='github' for p in destinations))


def applicable_options(options,cap):
    """Keep supported settings; no ineffective enabled switches in new saves."""
    result=dict(options)
    for key in ('remote_watch','resume','block_delta','permissions','detect_moves','recycle'):
        if not cap[key]:result[key]=False
    if not cap['file_workers']:result['file_workers']=1
    if not cap['upload_kib']:result['upload_kib']=0
    return result


def validate(options,mode):
    out={}
    for key in ('history','recycle','conflict_copy','detect_moves','block_delta'):
        v=options.get(key,DEFAULTS[key])
        if type(v) is not bool:raise core.SyncError('同步保护开关无效')
        out[key]=v
    for key,low,high in (
        ('keep_versions',1,100),('keep_days',0,36500),('history_mib',1,1048576),
        ('delete_count',0,100000),('delete_percent',0,100),('delete_mib',0,1048576),
        ('full_seconds',300,86400),('download_kib',0,1048576),('upload_kib',0,1048576),
        ('file_retries',0,5),('file_workers',1,4),('hook_timeout',1,86400)):
        v=options.get(key,DEFAULTS[key])
        if type(v) is not int or not low<=v<=high:raise core.SyncError('同步保护参数无效：'+key)
        out[key]=v
    policy=options.get('conflict_policy','manual')
    if policy not in ('manual','a','b') or (mode=='oneway' and policy=='b'):raise core.SyncError('冲突策略无效')
    if policy!='manual' and not out['conflict_copy']:raise core.SyncError('自动冲突处理必须启用冲突副本')
    out['conflict_policy']=policy
    for key in ('before_command','after_command','failure_command'):
        value=options.get(key,'')
        if not isinstance(value,str) or len(value)>8192 or chr(0) in value:raise core.SyncError('同步命令无效')
        out[key]=value
    return out

def folder(data,job_id):
    if not isinstance(job_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',job_id):raise core.SyncError('同步历史任务标识无效')
    root=Path(data).resolve()/PREFIX
    dest=root/job_id
    for p in (root,dest):
        if p.is_symlink() or (p.exists() and not p.is_dir()):raise core.SyncError('同步保护目录无效')
    return dest

def records(data,job_id):
    root=folder(data,job_id)
    if not root.exists():return []
    items=[]
    for d in root.iterdir():
        if not re.fullmatch(r'[a-f0-9]{32}',d.name):continue
        meta,content=d/'meta.json',d/'content'
        if d.is_symlink() or not d.is_dir() or meta.is_symlink() or content.is_symlink() or not meta.is_file() or not content.is_file():raise core.SyncError('同步历史记录损坏：'+d.name)
        try:
            if meta.stat().st_size>65536:raise ValueError()
            r=json.loads(meta.read_bytes())
            if (not isinstance(r,dict) or r.get('id')!=d.name or r.get('side') not in ('a','b','c','d','e','f')
                or r.get('reason') not in ('overwrite','delete','conflict')
                or not isinstance(r.get('path'),str) or not isinstance(r.get('endpoint'),dict)
                or type(r.get('time')) is not int or type(r.get('created_ns')) is not int
                or type(r.get('size')) is not int or r['size']!=content.stat().st_size
                or not re.fullmatch(r'[a-f0-9]{64}',str(r.get('digest','')))):raise ValueError()
        except (OSError,ValueError,TypeError,KeyError):raise core.SyncError('同步历史记录损坏：'+d.name)
        items.append(r)
    return sorted(items,key=lambda x:(x['created_ns'],x['id']),reverse=True)

def erase(data,job_id,record):
    ident=record['id']
    if not re.fullmatch(r'[a-f0-9]{32}',ident):raise core.SyncError('历史记录标识无效')
    path=folder(data,job_id)/ident
    if path.is_symlink():raise core.SyncError('历史记录路径无效')
    shutil.rmtree(path)

def prune(data,job,items,now):
    opts=settings(job);kept=[];counts={}
    for r in items:
        key=(r['side'],json.dumps(r['endpoint'],sort_keys=True),r['path'],r['reason'])
        n=counts.get(key,0)
        if (opts['keep_days'] and r['time']<now-opts['keep_days']*86400) or n>=opts['keep_versions']:
            erase(data,job['id'],r)
        else:
            counts[key]=n+1;kept.append(r)
    return kept

def archive(data,job,side,rel,reason,storage,path,digest,stop,stream):
    if digest is None:return
    opts=settings(job)
    if not opts[{'overwrite':'history','delete':'recycle','conflict':'conflict_copy'}[reason]]:return
    root=folder(data,job['id']);root.mkdir(parents=True,exist_ok=True)
    for p in (root.parent,root):
        if os.name!='nt':os.chmod(p,0o700)
    now=int(time.time())
    items=prune(data,job,records(data,job['id']),now)
    endpoint=job[side]
    side=job.get('_history_side',{}).get(side,side)
    if reason=='conflict':
        r=next((r for r in items if r['side']==side and r['endpoint']==endpoint and r['path']==rel and r['reason']==reason and r['digest']==digest),None)
        if r:
            h=hashlib.sha256()
            with (root/r['id']/'content').open('rb') as f:
                while chunk:=f.read(1024*1024):
                    if stop():raise core.SyncError('服务正在停止')
                    h.update(chunk)
            if h.hexdigest()!=digest:raise core.SyncError('冲突副本校验失败')
            return
    remaining=opts['history_mib']*1048576-sum(r['size'] for r in items)
    if len(items)>=10000 or remaining<0:raise core.SyncError('同步历史容量不足，已停止以保护原文件')
    ident=secrets.token_hex(16);temp=Path(tempfile.mkdtemp(prefix='.pending-',dir=root))
    try:
        h=hashlib.sha256();size=0
        with (temp/'content').open('xb') as out:
            def add(chunk):
                nonlocal size
                size+=len(chunk)
                if size>remaining or shutil.disk_usage(root).free<len(chunk)+128*1024*1024:raise core.SyncError('同步历史空间不足，已停止以保护原文件')
                h.update(chunk);out.write(chunk)
            stream(storage,path,add,stop)
            out.flush();os.fsync(out.fileno())
        if h.hexdigest()!=digest:raise core.SyncError('同步保护副本内容已变化')
        r=dict(id=ident,side=side,path=rel,endpoint=endpoint,reason=reason,time=now,created_ns=time.time_ns(),size=size,digest=digest)
        with (temp/'meta.json').open('x',encoding='utf-8') as out:
            json.dump(r,out,ensure_ascii=False);out.flush();os.fsync(out.fileno())
        os.replace(temp,root/ident)
        prune(data,job,[r,*items],now)
    finally:
        if temp.exists():shutil.rmtree(temp)

def check_deletions(job,candidates,totals,extra=()):
    if not candidates:return
    opts=settings(job);count=len(candidates);size=sum(c['size'] for c in candidates)
    counts={x:sum(c['side']==x for c in candidates) for x in totals}
    reasons=list(extra)
    if opts['delete_count'] and count>opts['delete_count']:reasons.append('数量')
    if opts['delete_percent'] and any(counts[x]>=10 and counts[x]*100>max(1,totals[x])*opts['delete_percent'] for x in counts):reasons.append('比例')
    if opts['delete_mib'] and size>opts['delete_mib']*1048576:reasons.append('容量')
    token=hashlib.sha256(json.dumps(sorted(candidates,key=lambda x:(x['side'],x['path'],x['kind'])),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    approval=job.get('_delete_approval')
    if approval==token:return
    if approval:reasons.append('原批准计划已变化')
    if not reasons:return
    job['_blocked_delete']={'token':token,'count':count,'bytes':size,'a':counts.get('a',0),'b':counts.get('b',0),'sides':counts,'reasons':reasons,'items':candidates}
    raise core.SyncError('批量删除保护：预计删除 '+str(count)+' 项；'+ '、'.join(reasons)+'，请核对后确认')
