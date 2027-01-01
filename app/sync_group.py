"""Conservative multi-end synchronization: one common baseline for all peers.

Optional file deletion propagation uses a common baseline and retained tombstones.
Conflicts are never resolved by timestamps; directory deletion remains conservative.
"""
import unified_stream as stream
import sync_protection as protection
import sync_safety
import main as core

SIDES='abcdef'

def endpoints(job):
    return [job['a'],job['b'],*(job.get('extra_targets',[]) if job['mode']=='oneway' else job.get('extra_peers',[]))]

def select(values,old,prefer=None):
    """Return the content to converge on, or a conflict flag."""
    live=set(x for x in values if x is not None)
    if len(live)<=1:return next(iter(live),None),False
    if old is not None:
        changes=live-{old}
        if len(changes)==1:return next(iter(changes)),False
    if isinstance(prefer,str) and prefer in list(SIDES[:len(values)]):
        value=values[SIDES.index(prefer)]
        if value is not None:return value,False
    return None,True

def decision(values,record,mirror,prefer=None):
    """Return (chosen hash, conflict, propagate file deletion).
    An all-None baseline is a tombstone; a reappearing file needs explicit approval.
    """
    live={h for h in values if h is not None}
    previous=record[0] if record else None
    if record is not None and previous is None and live:
        if prefer in list(SIDES[:len(values)]) and values[SIDES.index(prefer)] is not None:
            return values[SIDES.index(prefer)],False,False
        return None,True,False
    if mirror and previous is not None and None in values:
        if live-{previous}:
            if prefer in list(SIDES[:len(values)]) and values[SIDES.index(prefer)] is not None:
                return values[SIDES.index(prefer)],False,False
            return None,True,False
        return None,False,True
    chosen,conflict=select(values,previous,prefer)
    return chosen,conflict,False

def offline_copy(manager,job,stores):
    import unified_sync as u
    peers=endpoints(job);online=[i for i,st in enumerate(stores) if st is not None]
    if len(online)<2 or not job.get('dir_baseline') or not job.get('sync_options',{}).get('offline_copy'):
        stream.fail('同步端不可用，等待所有端点恢复')
    stop=job.get('_stop',manager.console.stop.is_set)
    opts=protection.settings(job);patterns=opts.get('exclude',[])
    # Keep positional identity/sentinel indices stable while checking only reachable nodes.
    subset={**job,'root_identities':{},'sentinels':{}}
    for key in ('root_identities','sentinels'):
        subset[key]={str(k):job.get(key,{}).get(str(idx)) for k,idx in enumerate(online) if str(idx) in job.get(key,{})}
    active=[stores[i] for i in online];endpoints_online=[peers[i] for i in online]
    def guard():sync_safety.guard(subset,active,endpoints_online)
    guard();job['_guard']=guard
    scans=[stream.snapshot(st,ep['path'],True,False,{},True,patterns,opts.get('stable_seconds',2),stop) for st,ep in zip(active,endpoints_online)]
    sync_safety.validate_names([(set(x[0])|x[3],x[1]) for x in scans])
    old=job.get('baseline',{});deferred=set().union(*(x[3] for x in scans))
    files=[x[0] for x in scans];changed=0
    for rel in sorted(set().union(*files)):
        if stop():stream.fail('同步已停止')
        if rel in deferred or stream.excluded(rel,patterns):continue
        values=[x.get(rel) for x in files];live={x for x in values if x is not None}
        if len(live)!=1:continue
        # Only additions never seen in the shared baseline. No existing-file
        # overwrite, no deleted-name resurrection, no directory deletion.
        if rel in old:continue
        digest=next(iter(live));source=values.index(digest)
        for k,value in enumerate(values):
            if value is not None:continue
            dest=u.join(endpoints_online[k]['path'],rel)
            from sync_operations import inspect_namespace
            inspect_namespace(active[k],dest)
            label=SIDES[online[k]].upper()+':'+rel
            op=SIDES[online[source]]+'-'+SIDES[online[k]]
            stream.queue_event(job,label,'running',operation=op)
            try:
                guard()
                stream.retry_copy(active[source],u.join(endpoints_online[source]['path'],rel),active[k],dest,digest,None,job,stop)
                stream.queue_event(job,label,'success',operation=op);changed+=1
            except Exception as exc:
                stream.queue_event(job,label,'error',core.safe_error(exc),operation=op);raise
    unavailable=','.join(SIDES[i].upper() for i,st in enumerate(stores) if st is None)
    stream.fail('同步端 '+unavailable+' 暂不可用；在线端安全新增 '+str(changed)+' 项，等待全端重新核对，未推进共同基线')

def execute(manager,job,stores,resolution=None):
    import unified_sync as u
    peers=endpoints(job);n=len(peers)
    opts=protection.settings(job);patterns=opts.get('exclude',[])
    if n<3 or n>6 or len(stores)!=n or not job['directory']:
        stream.fail('多端同步组仅支持3至6个目录')
    stop=job.get('_stop',manager.console.stop.is_set)
    old=job.get('baseline',{})
    for values in old.values():
        if not isinstance(values,list) or len(values)!=n or len(set(values))!=1:
            stream.fail('多端基线格式不一致，请重新创建任务')
    indexes=job.get('group_indexes',[])
    events=job.get('_events',[])
    caches=[indexes[i] if i<len(indexes) else {} for i in range(n)]
    full,audit,cursor,remaining=stream.audit_plan(job,caches,resolution)
    dirty={rel for _,rel in events if rel is not None}
    requests=[]
    for i,(storage,ep) in enumerate(zip(stores,peers)):
        if (opts.get('block_delta') or opts.get('direct_transfer')) and storage.kind=='server':storage._sync_remote_hash=True
        requests.append(((storage,ep['path'],True,True,caches[i],full,patterns,opts.get('stable_seconds',2),stop,dirty),{'audit_paths':audit}))
    stream.report(job,'正在扫描多端'+('（完整校验）' if full else '（分批校验）' if audit else '（增量）'))
    scans=stream.scan_many(requests)
    if not any(x[4] for x in scans):stream.fail('所有同步根目录均不存在')
    if (old or job.get('dir_baseline')) and not all(x[4] for x in scans):
        stream.fail('多端同步根目录消失，已停止保护数据')
    files=[x[0] for x in scans];dirs=set().union(*(x[1] for x in scans));deferred=set().union(*(x[3] for x in scans))
    sync_safety.validate_names([(set(x[0])|x[3],x[1]) for x in scans])
    baseline=dict(old);job['_partial_baseline']=baseline
    conflicts=[];changed=0;errors=[];deletions=[];candidates=[];touched=set()
    paths=sorted(set(old).union(*files,deferred))
    if len(paths)>stream.MAX_ENTRIES:stream.fail('多端基线与删除标记超过100000项，请拆分任务')
    for rel in paths:
        if rel in deferred or stream.excluded(rel,patterns):continue
        values=[f.get(rel) for f in files]
        _,_,delete=decision(values,old.get(rel),job['mirror'],resolution)
        if not delete:continue
        deletions.append((rel,values))
        for i,h in enumerate(values):
            if h is None:continue
            e=stream.entry(stores[i],u.join(peers[i]['path'],rel))
            if not e or e['directory']:stream.fail('删除计划已变化，请重新扫描')
            candidates.append(dict(side=SIDES[i],path=rel,kind='file',digest=h,size=e.get('size') if type(e.get('size')) is int else 0))
    prior_dirs=job.get('dir_baseline',{});dir_deletions=[]
    if job['mirror'] and opts.get('group_directory_delete',False):
        planned={(c['side'],c['path']) for c in candidates}
        for rel in sorted(dirs,key=lambda x:(-x.count('/'),x)):
            if not rel or prior_dirs.get(rel)!=[True]*n or stream.excluded(rel,patterns):continue
            present=[rel in x[1] for x in scans]
            if all(present) or not any(present):continue
            # Native rmdir only; every current child must already have a file or
            # deeper-directory deletion in this exact plan. Never remove recursively.
            if not all(stream.move_supported(st) for st in stores):continue
            safe=True
            for i,(st,ep,exists) in enumerate(zip(stores,peers,present)):
                if not exists:continue
                parent=u.join(ep['path'],rel)
                for child in u.children(st,parent):
                    if child['path'].rpartition('/')[0]!=parent:stream.fail('目录返回越界路径')
                    relative=u.join(rel,child['path'].rsplit('/',1)[-1])
                    if (SIDES[i],relative) not in planned:safe=False;break
                if not safe:break
            if not safe:continue
            dir_deletions.append((rel,present))
            for i,v in enumerate(present):
                if v:
                    planned.add((SIDES[i],rel))
                    candidates.append(dict(side=SIDES[i],path=rel,kind='directory',digest=None,size=0))
    totals={SIDES[i]:sum(v[i] is not None for v in old.values())+sum(len(v)==n and bool(v[i]) for v in prior_dirs.values()) for i in range(n)}
    empty=sync_safety.empty_sides(old,[set(x[0])|x[3] for x in scans],[10 if st.kind=='local' else 1 for st in stores]) if job['mirror'] else []
    protection.check_deletions(job,candidates,totals,extra=['原有文件全部消失（'+','.join(empty)+'端）'] if empty else [])
    for rel in paths:
        if stop():stream.fail('服务正在停止')
        if stream.excluded(rel,patterns):
            if rel not in old or old[rel][0] is not None:baseline.pop(rel,None)
            continue
        if rel in deferred:continue
        values=[f.get(rel) for f in files]
        previous=old.get(rel,[None])[0]
        chosen,conflict,delete=decision(values,old.get(rel),job['mirror'],resolution)
        if delete:continue
        if conflict or len(set(x for x in values if x is not None)-{previous})>1:
            # Before any explicit conflict resolution, keep every existing peer copy.
            if opts['conflict_copy']:
                for i,h in enumerate(values):
                    if h is not None:
                        protected={**job,SIDES[i]:peers[i]}
                        protection.archive(manager.console.data,protected,SIDES[i],rel,'conflict',stores[i],u.join(peers[i]['path'],rel),h,stop,stream.stream)
            if conflict:
                conflicts.append(rel);continue
        if chosen is None:
            if rel not in old or old[rel][0] is not None:baseline.pop(rel,None)
            continue
        source=values.index(chosen);failed=False
        for i,h in enumerate(values):
            if h==chosen:continue
            path=u.join(peers[i]['path'],rel)
            label=SIDES[i].upper()+':'+rel
            stream.queue_event(job,label,'running',operation=SIDES[source]+'-'+SIDES[i])
            try:
                if h is not None:
                    protected={**job,SIDES[i]:peers[i]}
                    protection.archive(manager.console.data,protected,SIDES[i],rel,'overwrite',stores[i],path,h,stop,stream.stream)
                stream.retry_copy(stores[source],u.join(peers[source]['path'],rel),stores[i],path,chosen,h,job,stop)
                stream.queue_event(job,label,'success',operation=SIDES[source]+'-'+SIDES[i]);changed+=1;touched.add(rel)
            except Exception as exc:
                failed=True;error=core.safe_error(exc);errors.append((label,error))
                stream.queue_event(job,label,'error',error,operation=SIDES[source]+'-'+SIDES[i])
        if not failed:
            baseline[rel]=[chosen]*n
            if any(h!=chosen for h in values):stream.checkpoint(job,rel,[chosen]*n)
    if errors:stream.fail(str(len(errors))+' 个多端传输失败：'+errors[0][0]+' · '+errors[0][1])
    # Copies must finish before deletions. Every surviving original is archived first.
    # A partial deletion leaves the old common baseline, so the next run rechecks it.
    for rel,values in deletions:
        if stop():stream.fail('同步已停止')
        sync_safety.guard(job,stores,peers)
        for i,h in enumerate(values):
            stream.expected(stores[i],u.join(peers[i]['path'],rel),h,stop)
        for i,h in enumerate(values):
            if h is None:continue
            protected={**job,SIDES[i]:peers[i],'sync_options':{**job.get('sync_options',{}),'recycle':True}}
            protection.archive(manager.console.data,protected,SIDES[i],rel,'delete',stores[i],u.join(peers[i]['path'],rel),h,stop,stream.stream)
        for i,h in enumerate(values):
            if h is None:continue
            label=SIDES[i].upper()+':'+rel
            stream.queue_event(job,label,'running',operation='delete-'+SIDES[i])
            try:
                for k,other in enumerate(values):
                    stream.expected(stores[k],u.join(peers[k]['path'],rel),other,stop)
                stream.remove(stores[i],u.join(peers[i]['path'],rel),h,stop)
                values[i]=None;changed+=1;touched.add(rel)
                stream.queue_event(job,label,'success',operation='delete-'+SIDES[i])
            except Exception as exc:
                stream.queue_event(job,label,'error',core.safe_error(exc),operation='delete-'+SIDES[i]);raise
        baseline[rel]=[None]*n
        stream.checkpoint(job,rel,[None]*n)
    deleted_dirs=set()
    for rel,present in dir_deletions:
        stream.before_write(job,stop)
        for i,(storage,ep) in enumerate(zip(stores,peers)):
            path=u.join(ep['path'],rel);e=stream.entry(storage,path)
            if bool(e)!=present[i] or (e and (not e['directory'] or u.children(storage,path))):stream.fail('空目录删除计划已变化，请重新扫描')
        for i,exists in enumerate(present):
            if not exists:continue
            stream.before_write(job,stop)
            path=u.join(peers[i]['path'],rel)
            if not stream.remove_empty(stores[i],path):stream.fail('目录已不为空，停止删除')
            stream.queue_event(job,SIDES[i].upper()+':'+rel,'success',operation='rmdir-'+SIDES[i]);changed+=1
        deleted_dirs.add(rel)
    for rel in sorted(dirs-deleted_dirs,key=lambda x:(x.count('/'),x)):
        if stop():stream.fail('同步已停止')
        if stream.excluded(rel,patterns):continue
        for i,(storage,ep) in enumerate(zip(stores,peers)):
            # A directory seen during this complete metadata scan needs no
            # extra per-directory probe unless it is missing at that endpoint.
            if not job['mirror'] and rel in scans[i][1]:continue
            path=u.join(ep['path'],rel)
            e=stream.entry(storage,path)
            if e is None:stream.before_write(job,stop);u.ensure_directory(storage,path);changed+=1
            elif not e['directory']:stream.fail('目录与文件冲突：'+rel)
    # Invalidate every changed path on all peers, not every unrelated file.
    job['group_indexes']=[{rel:v for rel,v in x[2].items() if rel not in touched} for x in scans]
    job['dir_baseline']={rel:[True]*n for rel in dirs-deleted_dirs if not stream.excluded(rel,patterns)}
    job['dir_baseline']['']=[True]*n
    audit_note=stream.finish_audit(job,full,audit,cursor,remaining,deferred)
    job['_deferred']=len(deferred)
    return baseline,conflicts,changed,'多端同步完成（'+str(n)+' 端）'+audit_note
