"""Authenticated, file-scoped sync management; mutations require a paused job."""
import contextlib
import copy
import difflib
import hashlib
import json
import re
import shutil
from pathlib import Path

import main as core
import storage_manager as sm
import sync_group as group
import sync_journal
import sync_protection as protection
import sync_safety as safety
import unified_stream as stream

TEXT_LIMIT=128*1024

def fail(message):
    raise core.SyncError(message)

def peers(job):
    return group.endpoints(job)

def conflict_label(job,rel):
    return rel if job['directory'] else job['a']['path']

def relative(job,label):
    if not isinstance(label,str):fail('请选择文件')
    if not job['directory']:
        if label not in ('',job['a']['path']):fail('单文件任务路径无效')
        return ''
    path=sm.path(label)
    safety.portable_key(path)
    if stream.excluded(path,job.get('sync_options',{}).get('exclude',[])):fail('文件已被排除')
    return path

def path_at(job,ep,rel):
    import unified_sync as u
    return u.join(ep['path'],rel)

def open_checked(manager,job,stack):
    endpoints=peers(job);stores=[];cloud_stores={}
    for i,ep in enumerate(endpoints):
        ident=ep['profile_id'] if ep.get('service')=='netdisk' else None
        if ident is not None and ident in cloud_stores:
            st=cloud_stores[ident];st.check_binding()
        else:
            st=stack.enter_context(manager.open(ep,True))
            if ident is not None:cloud_stores[ident]=st
        if stream.excluded(ep['path'],[]):fail('禁止同步内部目录')
        if st.kind=='local' and st.locate(ep['path']).is_relative_to(Path(manager.console.data).resolve()/protection.PREFIX):
            fail('禁止同步保护历史目录')
        if any(manager.same(st,other,ep,old) or manager.endpoint_conflict(ep,old) for other,old in zip(stores,endpoints[:i])):
            fail('同步端点重叠')
        stores.append(st)
    safety.guard(job,stores,endpoints)
    if job['directory']:
        for st,ep in zip(stores,endpoints):
            root=stream.entry(st,ep['path'])
            if not root or not root['directory']:fail('同步根目录不存在，请先核对挂载状态')
    return stores,endpoints

def inspect_namespace(storage,path,listing_cache=None):
    # Check the actual sibling names, including case/Unicode aliases, before creating or replacing.
    import unified_sync as u
    parts=path.split('/') if path else []
    for i,part in enumerate(parts):
        parent='/'.join(parts[:i]);wanted='/'.join(parts[:i+1]);key=safety.portable_key(part)
        if parent:
            e=stream.entry(storage,parent)
            if e is None:return
            if not e['directory']:fail('路径祖先不是目录：'+parent)
        key_cache=(id(storage),parent)
        if listing_cache is None:children=u.children(storage,parent)
        elif key_cache in listing_cache:children=listing_cache[key_cache]
        else:children=listing_cache[key_cache]=u.children(storage,parent)
        for e in children:
            name=e['path'].rsplit('/',1)[-1]
            # Unrelated nonportable names cannot shadow the requested name.
            try:other=safety.portable_key(name)
            except core.SyncError:continue
            if other==key and e['path']!=wanted:fail('目标存在大小写或 Unicode 文件名冲突：'+e['path'])
        if i<len(parts)-1:
            e=stream.entry(storage,wanted)
            if e is None:return
            if not e['directory']:fail('路径祖先不是目录：'+wanted)

def read_state(job,stores,endpoints,rel,stop):
    values=[];rows=[]
    for side,storage,ep in zip(group.SIDES,stores,endpoints):
        path=path_at(job,ep,rel)
        inspect_namespace(storage,path)
        e=stream.entry(storage,path)
        if e and e['directory']:fail('文件与目录路径冲突：'+path)
        if e and not stream.stable(storage,e,job.get('sync_options',{}).get('stable_seconds',2)):
            fail('文件尚未稳定，请稍后重新检查')
        h=stream.digest(storage,path,stop) if e else None
        values.append(h);rows.append(dict(side=side,path=path,exists=e is not None,digest=h,size=e.get('size') if e else None,modified=e.get('modified') if e else None))
    return values,rows

def decision(job,rel,values):
    import unified_sync as u
    old=job.get('baseline',{}).get(rel)
    if len(values)>2:return group.decision(values,old,job['mirror'])
    action=stream.base_direction(job,values[0],values[1],old)
    return (values[0] if action=='a' else values[1] if action=='b' else None,action=='conflict',action.startswith('delete-'))

def token(job,rel,values):
    payload=[sync_journal.signature(job),rel,values,job.get('baseline',{}).get(rel),job.get('mirror'),job.get('initial')]
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def read_text(storage,path,digest,stop):
    if digest is None:return ''
    raw=bytearray()
    def add(chunk):
        if len(raw)+len(chunk)>TEXT_LIMIT:fail('仅支持128 KiB以内的文本差异')
        raw.extend(chunk)
    stream.stream(storage,path,add,stop)
    if hashlib.sha256(raw).hexdigest()!=digest:fail('文件内容已变化，请重新检查')
    if b'\x00' in raw:fail('二进制文件不支持文本差异')
    try:text=raw.decode('utf-8-sig')
    except UnicodeDecodeError:fail('仅支持 UTF-8 文本差异')
    if len(text.splitlines())>1000:fail('文本超过1000行，请下载后比较')
    return text

def compare(job,stores,endpoints,rel,values,first,second,stop):
    n=len(stores);sides=group.SIDES[:n]
    if first not in list(sides) or second not in list(sides) or first==second:fail('请选择两个不同同步端')
    i,k=sides.index(first),sides.index(second)
    left=read_text(stores[i],path_at(job,endpoints[i],rel),values[i],stop)
    right=read_text(stores[k],path_at(job,endpoints[k],rel),values[k],stop)
    lines=list(difflib.unified_diff(left.splitlines(),right.splitlines(),fromfile=first.upper(),tofile=second.upper(),lineterm=''))
    return '\n'.join(lines)[:TEXT_LIMIT]

def variant_path(rel,side,digest):
    parent,_,name=rel.rpartition('/')
    # Fixed-length digest suffix, including the extension if it fits in the conservative limit.
    stem,dot,ext=name.rpartition('.')
    if not stem or len(ext)>20:stem=name;dot=ext=''
    stem=stem[:70]
    result=stem+'.conflict-'+side.upper()+'-'+digest[:16]+(dot+ext if dot else '')
    return (parent+'/' if parent else '')+result

def write_versions(manager,job,stores,endpoints,rel,values,chosen,keep_both,run):
    stop=manager.console.stop.is_set
    n=len(stores);selected=values.index(chosen)
    protected={**job,'sync_options':{**job.get('sync_options',{}),'conflict_copy':True,'history':True}}
    def record(path,op,state,error=''):
        manager.journal.event(job['id'],run,path,op,state,error)
    def copy_one(source,target,src_rel,dst_rel,digest,previous,op):
        label=group.SIDES[target].upper()+':'+dst_rel
        record(label,op,'running')
        try:
            safety.guard(job,stores,endpoints)
            stream.retry_copy(stores[source],path_at(job,endpoints[source],src_rel),stores[target],path_at(job,endpoints[target],dst_rel),digest,previous,protected,stop)
            record(label,op,'success')
        except Exception as exc:
            record(label,op,'error',core.safe_error(exc));raise
    # Save all original versions before any destructive overwrite.
    for i,h in enumerate(values):
        if h is not None and h!=chosen:
            side=group.SIDES[i]
            protection.archive(manager.console.data,{**protected,side:endpoints[i]},side,rel,'conflict',stores[i],path_at(job,endpoints[i],rel),h,stop,stream.stream)
    changes={}
    if keep_both:
        if not job['directory']:fail('保留双方为独立文件仅支持目录同步任务')
        for h in dict.fromkeys(x for x in values if x is not None and x!=chosen):
            source=values.index(h);variant=variant_path(rel,group.SIDES[source],h)
            if stream.excluded(variant,job.get('sync_options',{}).get('exclude',[])):fail('冲突副本路径被排除')
            for i,storage in enumerate(stores):
                dest=path_at(job,endpoints[i],variant);inspect_namespace(storage,dest)
                existing=stream.current(storage,dest,stop)
                if existing not in (None,h):fail('冲突副本名称已被占用：'+variant)
                if existing is None:copy_one(source,i,rel,variant,h,None,'keep-both')
            changes[variant]=[h]*n
            manager.journal.checkpoint(job['id'],run,variant,[h]*n)
    for i,h in enumerate(values):
        if h==chosen:continue
        # Revalidate the live originals to avoid overwriting a change made after the dialog opened.
        for k,v in enumerate(values):
            stream.expected(stores[k],path_at(job,endpoints[k],rel),v,stop)
        copy_one(selected,i,rel,rel,chosen,h,'resolve-'+group.SIDES[selected]+'-'+group.SIDES[i])
        values[i]=chosen
    changes[rel]=[chosen]*n
    manager.journal.checkpoint(job['id'],run,rel,[chosen]*n)
    return changes

def health(manager,job):
    import unified_sync as u
    rows=[]
    for i,ep in enumerate(peers(job)):
        side=group.SIDES[i];row={'side':side,'path':ep['path'],'watch':manager.public(job).get('watch_status',{}).get(side),'write':'未执行写入测试'}
        try:
            with manager.open(ep,True) as storage:
                e=stream.entry(storage,ep['path'])
                if not e or e['directory']!=job['directory']:fail('路径不存在或类型不匹配')
                if e['directory']:u.children(storage,ep['path'])
                elif storage.kind=='local':
                    with storage.locate(ep['path']).open('rb') as f:f.read(1)
                else:
                    # Metadata alone is not proof of file read permission.
                    row['read']='文件元数据可读取，未下载内容'
                if storage.kind=='local':
                    current=safety.identities([storage],[ep],job['directory']).get('0')
                    if str(i) in job.get('root_identities',{}) and current!=job['root_identities'][str(i)]:fail('根目录标识变化')
                    row['free']=shutil.disk_usage(storage.locate(ep['path'])).free
                expected=job.get('sentinels',{}).get(str(i))
                if expected is not None:
                    marker=safety.sentinel_path(job,ep)
                    if stream.current(storage,marker,manager.console.stop.is_set)!=expected:fail('存储哨兵缺失或变化')
                row['sentinel']='已校验' if expected is not None else '未配置'
                row.update(ok=True,message='路径检查通过')
        except Exception as exc:row.update(ok=False,message=core.safe_error(exc))
        rows.append(row)
    try:
        records=protection.records(manager.console.data,job['id'])
        used=sum(r['size'] for r in records);limit=protection.settings(job)['history_mib']*1048576
        free=shutil.disk_usage(manager.console.data).free
        history={'ok':used<limit and free>128*1048576,'used':used,'limit':limit,'free':free}
    except Exception as exc:history={'ok':False,'message':core.safe_error(exc)}
    return {'endpoints':rows,'history':history,'last':job.get('last'),'state':job.get('state'),'ok':all(r['ok'] for r in rows) and history['ok']}

def handle(manager,obj):
    action=obj['action'];ident=obj.get('id')
    if not isinstance(ident,str):fail('请选择同步任务')
    if action=='conflict_list':
        with manager.lock:
            job=manager.jobs.get(ident)
            if not job or job['mode']=='archive':fail('同步任务不存在')
            page=obj.get('page',1)
            if type(page) is not int or page<1:fail('页码无效')
            items=job.get('conflicts',[]);pages=max(1,(len(items)+99)//100);page=min(page,pages)
            return {'items':items[(page-1)*100:page*100],'total':len(items),'page':page,'pages':pages}
    # Keep the same file-write lock ordering as the existing restore and scheduler paths.
    with manager.console.file_write_lock,manager.lock,contextlib.ExitStack() as stack:
        job=manager.jobs.get(ident)
        if not job or job['mode']=='archive':fail('同步任务不存在')
        if ident in manager.busy or ident in manager.queued:fail('请等待当前任务执行结束')
        if action=='sync_health':return health(manager,job)
        if action=='sentinel_enroll':
            if job['enabled'] or obj.get('confirm') is not True:fail('请暂停任务并确认创建存储哨兵')
            stores,endpoints=open_checked(manager,job,stack)
            import secrets
            enrolled=job.setdefault('sentinels',{})
            for i,(storage,ep) in enumerate(zip(stores,endpoints)):
                if str(i) in enrolled:continue
                path=safety.sentinel_path(job,ep)
                if stream.entry(storage,path):fail('哨兵文件已存在，禁止自动覆盖：'+path)
                raw=secrets.token_hex(32).encode('ascii');digest=hashlib.sha256(raw).hexdigest()
                enrolled[str(i)]=digest;manager.persist()
                storage.apply(path,raw,None,create=True)
                stream.expected(storage,path,digest,manager.console.stop.is_set)
            return {'ok':True,'sides':list(group.SIDES[:len(endpoints)])}
        if action in ('conflict_apply','retry_file'):
            if job['enabled'] or obj.get('confirm') is not True:fail('请先暂停任务并确认文件操作')
            if job.get('delete_guard'):fail('存在待确认删除计划，请先核对该计划')
        if action=='retry_file':
            event=obj.get('record')
            if type(event) is not int:fail('请选择失败记录')
            label,op=manager.journal.failure(job,event)
            if not re.fullmatch(r'[ab]|[a-f]-[a-f]|copy',op):fail('此操作需重新扫描任务，不能单独重试')
            if job.get('extra_peers') and re.match(r'^[A-F]:',label):label=label[2:]
            rel=relative(job,label)
        else:
            label=obj.get('path')
            if label not in job.get('conflicts',[]):fail('冲突列表已变化，请刷新')
            rel=relative(job,label)
        stores,endpoints=open_checked(manager,job,stack)
        stop=manager.console.stop.is_set
        values,rows=read_state(job,stores,endpoints,rel,stop)
        chosen,conflict,delete=decision(job,rel,values)
        current_token=token(job,rel,values)
        if action=='conflict_detail':
            result={'path':label,'versions':rows,'token':current_token,'conflict':conflict,'keep_both':job['directory']}
            if 'compare' in obj:
                pair=obj['compare']
                if not isinstance(pair,list) or len(pair)!=2:fail('请选择比较端')
                try:result['diff']=compare(job,stores,endpoints,rel,values,*pair,stop)
                except core.SyncError as exc:result['diff_error']=str(exc)
            return result
        if action=='conflict_apply':
            if obj.get('token')!=current_token or not conflict:fail('冲突内容已变化，请重新检查')
            side=obj.get('prefer')
            if side not in list(group.SIDES[:len(values)]) or (job['mode']=='oneway' and side!='a'):fail('请选择有效版本')
            chosen=values[group.SIDES.index(side)]
            if chosen is None:fail('不能直接采用缺失文件；删除须经同步删除计划确认')
        else:
            if conflict or delete:fail('文件状态已改变，需要通过冲突或删除计划处理')
            if chosen is None:
                if len(set(values))==1:return {'ok':True,'message':'文件已一致，无需重试'}
                fail('当前基线不再要求传输该文件，请执行任务重新检查')
        run=manager.journal.begin(job)
        try:
            changes=write_versions(manager,job,stores,endpoints,rel,values,chosen,obj.get('keep_both') is True if action=='conflict_apply' else False,run)
            job.setdefault('baseline',{}).update(changes)
            job['conflicts']=[x for x in job.get('conflicts',[]) if x!=conflict_label(job,rel)]
            job.update(state='conflict' if job['conflicts'] else 'waiting',message='文件操作完成，请核对后启用任务')
        except Exception as exc:
            job.update(state='error',message=core.safe_error(exc))
            raise
        finally:
            for _,active_run,_,changes in manager.journal.interrupted():
                if active_run==run:
                    job.setdefault('baseline',{}).update({p:v for p,v in changes.items() if v is not None})
            job.update(index_a={},index_b={},group_indexes=[],last_full=0)
            manager.persist()
            manager.journal.finish(ident,run)
        return {'ok':True,'message':'文件操作完成'}
