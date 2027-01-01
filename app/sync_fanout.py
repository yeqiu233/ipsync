"""Independent one-way target state and bounded, verified per-round source reuse."""
import copy
import contextlib
import hashlib
import json
import tempfile
import time
from pathlib import Path
import main as core
import sync_group as group
import sync_protection as protection
import sync_safety as safety
import unified_stream as stream
import archive_backup as backup

def key(ep):
    return hashlib.sha256(json.dumps(ep,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]

def account(previous,state,changed,metrics,elapsed):
    out=dict(previous or {})
    out['rounds']=out.get('rounds',0)+1
    bucket='successes' if state=='success' else 'conflicts' if state=='conflict' else 'failures'
    out[bucket]=out.get(bucket,0)+1
    for k in ('files','bytes'):out[k]=out.get(k,0)+metrics.get(k,0)
    out['changes']=out.get('changes',0)+(changed or 0)
    out.update(last=int(time.time()),elapsed=round(elapsed,3),last_changed=changed or 0,last_files=metrics.get('files',0),last_bytes=metrics.get('bytes',0))
    if state=='success':out['last_success']=out['last']
    return out

def summary(job,details=False):
    multi=bool(job.get('extra_targets'));out=[]
    for i,ep in enumerate(group.endpoints(job)[1:],1):
        k=key(ep);st=job.get('fanout_states',{}).get(k,{}) if multi else job
        conflicts=st.get('conflicts',[])
        row=dict(key=k,side=group.SIDES[i],endpoint=ep,state=st.get('state','waiting'),message=st.get('message','等待首次同步'),retry_at=st.get('retry_at',0),conflict_count=len(conflicts),stats=st.get('stats',{}) if multi else job.get('oneway_stats',{}))
        if details:row['conflicts']=conflicts[:100]
        out.append(row)
    return out

def reconfigure(job,old):
    if not old or old.get('mode')!='oneway' or old.get('a')!=job['a'] or old.get('directory')!=job['directory']:return
    old_keys=[key(x) for x in group.endpoints(old)[1:]];new_keys=[key(x) for x in group.endpoints(job)[1:]]
    states=copy.deepcopy(old.get('fanout_states',{}))
    if not old.get('extra_targets'):
        states[old_keys[0]]={k:copy.deepcopy(old[k]) for k in ('baseline','dir_baseline','index_b','conflicts','state','message','last') if k in old}
        states[old_keys[0]]['stats']=copy.deepcopy(old.get('oneway_stats',{}))
    for field in ('root_identities','sentinels'):
        previous=old.get(field,{})
        mapped={'0':previous['0']} if '0' in previous else {}
        for i,k in enumerate(new_keys,1):
            if k in old_keys and str(old_keys.index(k)+1) in previous:mapped[str(i)]=previous[str(old_keys.index(k)+1)]
        job[field]=mapped
    if job.get('extra_targets'):
        job['fanout_states']={k:states[k] for k in new_keys if k in states}
        job['baseline']={};job['dir_baseline']={}
    elif new_keys[0] in states:
        st=states[new_keys[0]]
        for name in ('baseline','dir_baseline','index_b','conflicts'):
            if name in st:job[name]=st[name]
        job['oneway_stats']=st.get('stats',{})

def recover(job,changes):
    states=job.setdefault('fanout_states',{})
    valid={key(ep) for ep in group.endpoints(job)[1:]}
    for label,value in changes.items():
        target,sep,rel=label.partition(':')
        if not sep or target not in valid:continue
        st=states.setdefault(target,{})
        baseline=st.setdefault('baseline',{})
        if value is None:baseline.pop(rel,None)
        else:baseline[rel]=value
        st['index_b']={};st['last_full']=0;st['last_target_scan']=0

class ReadCache:
    LIMIT=256*1024*1024
    def __init__(self,source):self.source=source;self.items={};self.size=0
    def close(self):
        for _,_,spool,size in self.items.values():spool.close()
        self.items.clear();self.size=0
    def stamp(self,source,path):
        e=stream.entry(source,path)
        if not e or e['directory']:return None,None
        token=stream.token(source,e)
        if source.kind=='local':
            st=source.locate(path).stat();token=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        return e.get('size'),token
    def read(self,source,path,expected,write,stop):
        size,token=self.stamp(source,path)
        if source.kind=='netdisk' or source is not self.source or token is None or type(size) is not int or size<0 or size>self.LIMIT:
            return stream.stream(source,path,write,stop)
        item=self.items.get(path)
        if item and item[0]==token and item[1]==expected:
            # For weak remote stat metadata, confirm current hash on the source
            # host when possible; otherwise reread instead of trusting timestamps.
            if source.kind!='local' and isinstance(token,list) and token[0]=='stat':
                if source.kind=='server' and source.remote.sftp:
                    import sync_delta
                    info=sync_delta.manifest(source.remote,path,size,0,stop)
                    if info is None:return stream.stream(source,path,write,stop)
                    if info[0]!=expected:stream.fail('源文件内容已变化')
                else:return stream.stream(source,path,write,stop)
            spool=item[2];spool.seek(0);h=hashlib.sha256()
            while chunk:=spool.read(stream.CHUNK):
                if stop():stream.fail('同步已停止')
                h.update(chunk);write(chunk)
            if h.hexdigest()!=expected or self.stamp(source,path)!=(size,token):stream.fail('共享源文件缓存或源内容已变化')
            return
        if item:self.size-=item[3];item[2].close();self.items.pop(path)
        if self.size+size>self.LIMIT or len(self.items)>=128:return stream.stream(source,path,write,stop)
        spool=tempfile.SpooledTemporaryFile(max_size=1024*1024);h=hashlib.sha256()
        try:
            checked=backup.CheckedSpool(spool,stream.RESERVE)
            def add(chunk):
                if spool.tell()+len(chunk)>size:stream.fail('源文件大小已变化')
                checked.write(chunk);h.update(chunk);write(chunk)
            stream.stream(source,path,add,stop)
            if h.hexdigest()!=expected or spool.tell()!=size or self.stamp(source,path)!=(size,token):stream.fail('源文件内容已变化')
            self.items[path]=(token,expected,spool,size);self.size+=size
        except BaseException:
            spool.close();raise

def execute(manager,job,connect,resolution):
    if job['mirror']:stream.fail('多目标仅支持不传播删除')
    endpoints=group.endpoints(job);source_ep=endpoints[0]
    for i,ep in enumerate(endpoints):
        if any(manager.endpoint_conflict(ep,other) for other in endpoints[:i]):stream.fail('多目标路径重复或重叠')
    stop=job.get('_stop',manager.console.stop.is_set)
    opts=protection.settings(job);source=connect(source_ep)
    if source.kind!='local':source.max_bytes=backup.GITHUB_LIMIT if source.kind=='github' else float('inf')
    def check_path(st,ep):
        if stream.excluded(ep['path'],[]) or (st.kind=='local' and st.locate(ep['path']).is_relative_to(Path(manager.console.data).resolve()/protection.PREFIX)):stream.fail('禁止同步内部目录')
    check_path(source,source_ep)
    roots=dict(job.get('root_identities',{}));sentinels=job.get('sentinels',{})
    source_guard={**job,'root_identities':{'0':roots['0']} if '0' in roots else {},'sentinels':{'0':sentinels['0']} if '0' in sentinels else {}}
    roots.update(safety.guard(source_guard,[source],[source_ep]))
    job['root_identities']=roots
    if opts.get('block_delta') or opts.get('direct_transfer'):source._sync_remote_hash=True
    states=job.setdefault('fanout_states',{})
    plan=stream.audit_plan(job,[job.get('index_a',{}),*(st.get('index_b',{}) for st in states.values())],resolution)
    full,audit,cursor,remaining=plan
    stream.report(job,'正在扫描公共源端'+('（完整校验）' if full else '（分批校验）' if audit else '（增量）'))
    dirty={rel for _,rel in job.get('_events',[]) if rel is not None}
    scan=stream.snapshot(source,source_ep['path'],job['directory'],False,job.get('index_a',{}),full,opts.get('exclude',[]),opts.get('stable_seconds',2),stop,dirty,audit_paths=audit)
    safety.validate_names([(set(scan[0])|scan[3],scan[1])])
    job['index_a']=scan[2];job['_deferred']=len(scan[3])
    cache=ReadCache(source);changed=0;conflicts=[]
    requested=None;prefer=None;opened=[]
    if resolution:
        action,sep,requested=resolution.partition(':')
        if not sep or action!='fanout-retry':stream.fail('请选择具体目标')
    try:
        for i,ep in enumerate(endpoints[1:],1):
            if stop():stream.fail('同步已停止')
            k=key(ep);side=group.SIDES[i];previous=states.get(k,{})
            if (requested and requested!=k) or (not job.get('_force_full') and previous.get('retry_at',0)>time.time()):
                # A missed batch must not be counted as a verified target.
                if full or audit:
                    previous.update(last_full=0,last_target_scan=0)
                continue
            start=time.monotonic();metrics={'files':0,'bytes':0}
            def metric(size):metrics['files']+=1;metrics['bytes']+=size
            pair={**job,**{name:copy.deepcopy(previous.get(name,default)) for name,default in (('baseline',{}),('dir_baseline',{}),('index_b',{}),('conflicts',[]))},'b':ep,'extra_targets':[],'_source_snapshot':scan,'_events_only':False,'_force_full':job.get('_force_full',False),'last_full':previous.get('last_full',0),'last_target_scan':previous.get('last_target_scan',0),'_shared_audit':plan,'audit_cursor':previous.get('audit_cursor'),'audit_remaining':previous.get('audit_remaining',0),'_history_side':{'b':side},'_read_source':cache.read,'_copy_metric':metric}
            pair['root_identities']={str(x):roots[str(y)] for x,y in enumerate((0,i)) if str(y) in roots}
            pair['sentinels']={str(x):sentinels[str(y)] for x,y in enumerate((0,i)) if str(y) in sentinels}
            pair['sync_options']={**job['sync_options'],'file_workers':1}
            for name in ('_partial_baseline','_blocked_delete'):pair.pop(name,None)
            def scoped(path):return side.upper()+':'+path
            if job.get('_journal'):pair['_journal']=lambda path,op,state,error='':job['_journal'](scoped(path),'a-'+side if op=='a' else op,state,error)
            if job.get('_queue'):pair['_queue']=lambda path,state,error:job['_queue'](scoped(path),state,error)
            if job.get('_checkpoint'):pair['_checkpoint']=lambda path,value:job['_checkpoint'](k+':'+path,value)
            if job.get('_report'):pair['_report']=lambda stage,path='',done=0,total=0:job['_report'](side.upper()+' 端 · '+stage,path,done,total)
            state=dict(previous);delta=0
            try:
                target=connect(ep)
                if target.kind!='local':target.max_bytes=backup.GITHUB_LIMIT if target.kind=='github' else float('inf')
                if manager.same(source,target,source_ep,ep) or any(manager.same(other,target,other_ep,ep) for other,other_ep in opened):stream.fail('源与目标或目标之间重叠')
                opened.append((target,ep))
                check_path(target,ep)
                protocols=[st.remote.cfg['protocol'] if st.kind=='server' else st.kind for st in (source,target)]
                cap=protection.capabilities('oneway',protocols,job['directory'],False,False)
                pair['sync_options']=protection.applicable_options(pair['sync_options'],cap)
                pair['root_identities']=safety.guard(pair,[source,target],[source_ep,ep])
                pair['_guard']=safety.guard_callback(pair,[source,target],[source_ep,ep])
                stream.cleanup_local_stages(manager,pair,[source,target],[source_ep,ep])
                baseline,items,delta,message=stream.execute(manager,pair,source,target,prefer)
                pair['root_identities']=safety.guard(pair,[source,target],[source_ep,ep])
                state.update(baseline=baseline,dir_baseline=pair.get('dir_baseline',{}),index_b=pair.get('index_b',{}),conflicts=items,last_full=pair.get('last_full',0),last_target_scan=pair.get('last_target_scan',0),audit_cursor=pair.get('audit_cursor'),audit_remaining=pair.get('audit_remaining',0),state='conflict' if items else 'success',message=message if not items else '发现目标端差异',failures=0,retry_at=0)
                changed+=delta
            except Exception as exc:
                state.update(state='error',message=core.safe_error(exc),baseline=pair.get('_partial_baseline',pair['baseline']),index_b={},last_full=0,last_target_scan=0,audit_cursor=None,audit_remaining=0,failures=min(6,previous.get('failures',0)+1))
                state['retry_at']=int(time.time())+min(600,30*2**(state['failures']-1))
            for x,y in enumerate((0,i)):
                if str(x) in pair['root_identities']:roots[str(y)]=pair['root_identities'][str(x)]
            state['stats']=account(previous.get('stats',{}),state['state'],delta,metrics,time.monotonic()-start)
            states[k]=state
            if job.get('_save_target'):job['_save_target'](k,state,roots)
        for i,ep in enumerate(endpoints[1:],1):
            st=states.get(key(ep),{})
            conflicts.extend(group.SIDES[i].upper()+':'+x for x in st.get('conflicts',[]))
        errors=sum(x.get('state')=='error' for x in states.values())
        note=stream.finish_audit(job,full,audit,cursor,remaining,scan[3])
        return {},conflicts,changed,'多目标同步：'+str(len(endpoints)-1)+' 个目标，'+str(errors)+' 个等待重试'+note
    finally:cache.close()

def conflict_action(manager,obj):
    import sync_operations as operations
    action=obj['action'];ident=obj.get('id')
    with manager.console.file_write_lock,manager.lock,contextlib.ExitStack() as stack:
        job=manager.jobs.get(ident)
        if not job or job['mode']!='oneway' or not job.get('extra_targets'):stream.fail('多目标同步任务不存在')
        targets=group.endpoints(job)[1:];target_key=obj.get('target')
        i=next((i for i,ep in enumerate(targets,1) if key(ep)==target_key),None)
        if i is None:stream.fail('目标端不存在')
        state=job.get('fanout_states',{}).get(target_key,{})
        items=state.get('conflicts',[])
        if action=='fanout_conflict_list':
            page=obj.get('page',1)
            if type(page) is not int or page<1:stream.fail('页码无效')
            pages=max(1,(len(items)+99)//100);page=min(page,pages)
            return {'items':items[(page-1)*100:page*100],'total':len(items),'page':page,'pages':pages}
        if ident in manager.busy or ident in manager.queued:stream.fail('请等待当前任务执行结束')
        if obj.get('path') not in items:stream.fail('冲突已变化，请刷新')
        if action=='fanout_conflict_apply' and (job['enabled'] or obj.get('confirm') is not True):stream.fail('请先暂停任务并确认')
        ep=targets[i-1];side=group.SIDES[i]
        pair={**job,'b':ep,'extra_targets':[],'baseline':state.get('baseline',{}),'_history_side':{'b':side}}
        for field in ('root_identities','sentinels'):
            pair[field]={str(x):job[field][str(y)] for x,y in enumerate((0,i)) if str(y) in job.get(field,{})}
        rel=operations.relative(pair,obj['path']);stores,endpoints=operations.open_checked(manager,pair,stack)
        stop=manager.console.stop.is_set
        values,rows=operations.read_state(pair,stores,endpoints,rel,stop)
        _,conflict,_=operations.decision(pair,rel,values)
        token=operations.token(pair,rel,values);rows[1]['side']=side
        if action=='fanout_conflict_detail':
            out=dict(versions=rows,token=token,conflict=conflict)
            if obj.get('compare') is True:
                try:out['diff']=operations.compare(pair,stores,endpoints,rel,values,'a','b',stop)
                except core.SyncError as exc:out['diff_error']=str(exc)
            return out
        if obj.get('token')!=token or not conflict or values[0] is None:stream.fail('冲突版本已变化或源文件不存在')
        run=manager.journal.begin(job)
        path=operations.path_at(pair,ep,rel);src=operations.path_at(pair,job['a'],rel)
        pair['sync_options']={**job['sync_options'],'conflict_copy':True,'history':True}
        pair['_guard']=safety.guard_callback(pair,stores,endpoints)
        label=side.upper()+':'+rel
        try:
            manager.journal.event(ident,run,label,'resolve-a-'+side,'running')
            if values[1] is not None:protection.archive(manager.console.data,pair,'b',rel,'conflict',stores[1],path,values[1],stop,stream.stream)
            stream.expected(stores[0],src,values[0],stop)
            stream.retry_copy(stores[0],src,stores[1],path,values[0],values[1],pair,stop)
            manager.journal.checkpoint(ident,run,target_key+':'+rel,[values[0],values[0]])
            state.setdefault('baseline',{})[rel]=[values[0],values[0]]
            state['conflicts']=[x for x in items if x!=obj['path']]
            state.update(index_b={},last_full=0,state='conflict' if state['conflicts'] else 'waiting',message='冲突文件已修复，请核对后启用任务')
            job['conflicts']=[group.SIDES[k].upper()+':'+x for k,e in enumerate(targets,1) for x in job.get('fanout_states',{}).get(key(e),{}).get('conflicts',[])]
            manager.journal.event(ident,run,label,'resolve-a-'+side,'success')
        except Exception as exc:
            manager.journal.event(ident,run,label,'resolve-a-'+side,'error',core.safe_error(exc));raise
        finally:
            manager.persist()
            manager.journal.finish(ident,run)
        return {'ok':True}
