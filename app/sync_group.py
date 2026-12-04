"""Conservative multi-end synchronization: one common baseline for all peers.

No deletion propagation in groups: a missing copy is restored from the
unambiguous surviving content. Conflicts are never resolved by timestamps.
"""
import unified_stream as stream
import sync_protection as protection
import sync_safety
import main as core

SIDES='abcdef'

def endpoints(job):
    return [job['a'],job['b'],*job.get('extra_peers',[])]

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

def execute(manager,job,stores,resolution=None):
    import unified_sync as u
    peers=endpoints(job);n=len(peers)
    opts=protection.settings(job);patterns=opts.get('exclude',[])
    if n<3 or n>6 or len(stores)!=n or not job['directory'] or job['mirror']:
        stream.fail('多端同步组仅支持3至6个目录，暂不传播删除')
    stop=job.get('_stop',manager.console.stop.is_set)
    old=job.get('baseline',{})
    for values in old.values():
        if not isinstance(values,list) or len(values)!=n or len(set(values))!=1:
            stream.fail('多端基线格式不一致，请重新创建任务')
    indexes=job.get('group_indexes',[])
    full=job.get('_force_full',False) or __import__('time').time()-job.get('last_full',0)>=opts['full_seconds']
    scans=[]
    for i,(storage,ep) in enumerate(zip(stores,peers)):
        if opts.get('block_delta') and storage.kind=='server':storage._sync_remote_hash=True
        stream.report(job,'正在扫描 '+SIDES[i].upper()+' 端')
        cache=indexes[i] if i<len(indexes) else {}
        scans.append(stream.snapshot(storage,ep['path'],True,True,cache,full,patterns,opts.get('stable_seconds',2),stop))
    if not any(x[4] for x in scans):stream.fail('所有同步根目录均不存在')
    if (old or job.get('dir_baseline')) and not all(x[4] for x in scans):
        stream.fail('多端同步根目录消失，已停止保护数据')
    files=[x[0] for x in scans];dirs=set().union(*(x[1] for x in scans));deferred=set().union(*(x[3] for x in scans))
    sync_safety.validate_names([(set(x[0])|x[3],x[1]) for x in scans])
    baseline=dict(old);job['_partial_baseline']=baseline
    conflicts=[];changed=0;errors=[]
    for rel in sorted(set(old).union(*files,deferred)):
        if stop():stream.fail('服务正在停止')
        if stream.excluded(rel,patterns):baseline.pop(rel,None);continue
        if rel in deferred:continue
        values=[f.get(rel) for f in files]
        previous=old.get(rel,[None])[0]
        chosen,conflict=select(values,previous,resolution)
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
            baseline.pop(rel,None);continue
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
                stream.queue_event(job,label,'success',operation=SIDES[source]+'-'+SIDES[i]);changed+=1
            except Exception as exc:
                failed=True;error=core.safe_error(exc);errors.append((label,error))
                stream.queue_event(job,label,'error',error,operation=SIDES[source]+'-'+SIDES[i])
        if not failed:
            baseline[rel]=[chosen]*n
            if any(h!=chosen for h in values):stream.checkpoint(job,rel,[chosen]*n)
    if errors:stream.fail(str(len(errors))+' 个多端传输失败：'+errors[0][0]+' · '+errors[0][1])
    for rel in sorted(dirs,key=lambda x:(x.count('/'),x)):
        if stop():stream.fail('同步已停止')
        if stream.excluded(rel,patterns):continue
        for storage,ep in zip(stores,peers):
            path=u.join(ep['path'],rel)
            e=stream.entry(storage,path)
            if e is None:u.ensure_directory(storage,path);changed+=1
            elif not e['directory']:stream.fail('目录与文件冲突：'+rel)
    # A complete re-scan on the next round after any write avoids stale
    # cached metadata on changed peers, including coarse SFTP timestamps.
    job['group_indexes']=[{} for _ in peers] if changed else [x[2] for x in scans]
    job['dir_baseline']={'':[True]*n}
    if full:job['last_full']=__import__('time').time()
    job['_deferred']=len(deferred)
    return baseline,conflicts,changed,'多端同步完成（'+str(n)+' 端）'
