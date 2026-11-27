"""Persistent cross-account VPS DNS groups. Only explicit A/AAAA record IDs are bound."""
import ipaddress
import json
import uuid
from contextlib import ExitStack

import yaml
import main as core
import dns_sync as dns
import profiles

MAX_MEMBERS = 200
MAX_SCOPES = 50


def ip(value):
    try:
        if not isinstance(value, str): raise ValueError()
        address = ipaddress.ip_address(value.strip())
        if getattr(address, 'scope_id', None): raise ValueError()
        return str(address)
    except ValueError:
        raise core.SyncError('请输入有效 IPv4 或 IPv6 地址') from None


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 100:
        raise core.SyncError('请输入分组名称（最多100字符）')
    return value.strip()


def identity(row):
    values=tuple(row.get(k) for k in ('account','zone_id','id'))
    if not all(isinstance(v,str) and v for v in values): raise core.SyncError('记录身份无效')
    return values


def scope_key(row):
    ident,zid=row.get('profile_id'),row.get('zone_id')
    if not isinstance(ident,str) or not ident or not isinstance(zid,str): raise core.SyncError('账户或域名标识无效')
    return ident,zid


def member(row):
    return {k: row[k] for k in ('profile_id','account','zone_id','zone','id','name','type')}


def valid_list(value, max_count, title, min_count=1):
    if not isinstance(value, list) or not min_count <= len(value) <= max_count or any(not isinstance(r,dict) for r in value):
        raise core.SyncError(title + '数量或格式无效')
    return value


class Manager:
    def __init__(self, console, stack):
        self.console=console
        self.path=console.data/'dns-ip-groups.json'
        with console.lock:
            self.cfg=yaml.safe_load(console.path().read_bytes())
        self.stack=stack
        self.clients={}; self.zone_lists={}; self.inventories={}
        try:
            self.groups=json.loads(self.path.read_text())
        except FileNotFoundError:
            self.groups=[]
        except (OSError, ValueError):
            raise core.SyncError('IP 分组存储读取失败，未覆盖原文件') from None
        if not isinstance(self.groups,list) or any(not isinstance(g,dict) or not isinstance(g.get('members'),list) for g in self.groups):
            raise core.SyncError('IP 分组存储格式异常，未覆盖原文件')

    def save(self):
        core.atomic_write(self.path,json.dumps(self.groups,ensure_ascii=False,indent=2).encode())

    def client(self, ident):
        if not isinstance(ident,str) or not ident: raise core.SyncError('账户无效')
        if ident not in self.clients:
            settings=profiles.get(self.cfg,'cloudflare',ident)
            self.clients[ident]=self.stack.enter_context(dns.Cloudflare(settings))
        return self.clients[ident]

    def account(self, ident):
        return core.digest(self.client(ident).account.encode())

    def zones(self, ident):
        if ident not in self.zone_lists:
            self.zone_lists[ident]=self.client(ident).zones()
        return self.zone_lists[ident]

    def inventory(self, scope):
        ident,zid=scope_key(scope)
        if not isinstance(zid,str) or not dns.ID.fullmatch(zid): raise core.SyncError('域名 ID 无效')
        cf=self.client(ident)
        account=self.account(ident)
        if scope.get('account') not in (None,account): raise core.SyncError('连接组所关联的 Cloudflare 账户已改变，请重新绑定')
        zone=next((z for z in self.zones(ident) if z['id']==zid),None)
        if not zone or (scope.get('zone') and dns.hostname(scope['zone'])!=dns.hostname(zone['name'])):
            raise core.SyncError('域名不属于所选 Cloudflare 账户或名称已改变')
        key=(account,zid)
        if key not in self.inventories:
            self.inventories[key]=cf.records(zid)
        return zone,self.inventories[key]

    def view(self, scope, zone, row):
        kind=row.get('type'); name=dns.hostname(row.get('name'))
        if kind not in ('A','AAAA') or not dns.ID.fullmatch(str(row.get('id',''))): raise core.SyncError('DNS 记录标识无效')
        domain=dns.hostname(zone['name'])
        if name!=domain and not name.endswith('.'+domain): raise core.SyncError('DNS 记录超出所选域名范围')
        address=ip(row.get('content'))
        if ipaddress.ip_address(address).version!=(4 if kind=='A' else 6): raise core.SyncError('DNS 记录类型异常')
        ident=scope['profile_id']
        return {'profile_id':ident,'account':self.account(ident),'zone_id':zone['id'],'zone':zone['name'],'id':row['id'],'name':name,'type':kind,'content':address,'comment':row.get('comment') or '', 'proxied':bool(row.get('proxied')),'proxiable':row.get('proxiable') is not False,'ttl':row.get('ttl'),'snapshot':dns.record_snapshot([row])}

    def find(self, m):
        zone,rows=self.inventory(m)
        row=next((r for r in rows if r['id']==m.get('id')),None)
        if row is None: raise core.SyncError('记录已不存在；重新查询后绑定新记录')
        v=self.view(m,zone,row)
        if any(v[k]!=m.get(k) for k in ('account','zone_id','name','type','id')): raise core.SyncError('记录身份已改变；请重新绑定')
        return v

    def get(self, obj):
        g=next((g for g in self.groups if g['id']==obj.get('group_id')),None)
        if g is None: raise core.SyncError('IP 分组不存在，请重新加载')
        return g

    def revision(self,g):
        return core.digest(json.dumps(g,sort_keys=True,ensure_ascii=False).encode())

    def check_revision(self,obj,g):
        if obj.get('revision')!=self.revision(g): raise core.SyncError('分组已修改，请重新加载')

    def summary(self,g):
        return {'id':g['id'],'name':g['name'],'source_ip':g['source_ip'],'count':len(g['members']),'revision':self.revision(g)}

    def refresh(self,g):
        rows=[]
        for m in g['members']:
            try: rows.append(self.find(m))
            except (core.SyncError,core.requests.RequestException) as exc:
                rows.append({**m,'error':core.safe_error(exc)})
        return {'group':self.summary(g),'rows':rows}

    def verified(self, raw, expected=None):
        rows=[]; seen=set()
        for m in valid_list(raw,MAX_MEMBERS,'记录'):
            v=self.find(m)
            if identity(v) in seen: raise core.SyncError('同一 DNS 记录不能重复绑定')
            seen.add(identity(v))
            if m.get('snapshot')!=v['snapshot'] or (expected is not None and v['content']!=expected):
                raise core.SyncError('DNS 记录已变化，请重新查询')
            rows.append(v)
        return rows

    def add_record(self,obj,g):
        if obj.get('confirm') is not True: raise core.SyncError('请确认新增 DNS 记录')
        if len(g['members'])>=MAX_MEMBERS: raise core.SyncError('每组最多200条记录')
        scope={'profile_id':obj.get('profile_id'),'zone_id':obj.get('zone_id'),'zone':obj.get('zone')}
        zone,inventory=self.inventory(scope)
        if obj.get('type') not in ('A','AAAA'): raise core.SyncError('IP 分组仅支持 A / AAAA 记录')
        new=dns.new_record({'name':obj.get('name'),'type':obj['type']},obj.get('content'),obj.get('proxied'),obj.get('ttl',1),obj.get('comment',''))
        domain=dns.hostname(zone['name'])
        if new['name']!=domain and not new['name'].endswith('.'+domain): raise core.SyncError('记录名称不属于所选主域名')
        def matches(r):
            return (str(r.get('name','')).rstrip('.').lower()==new['name'] and r.get('type')==new['type']
                    and dns.canonical_value(new['type'],r.get('content'))==new['content'])
        if any(matches(r) for r in inventory): raise core.SyncError('该 DNS 记录已存在，请使用「添加绑定」，不会重复创建')
        previous_ids={r['id'] for r in inventory}
        cf=self.client(scope['profile_id'])
        try:
            result=cf.batch(zone['id'],{'posts':[new]})
        except (core.SyncError,core.requests.RequestException) as exc:
            raise core.SyncError('新增结果未确认：'+core.safe_error(exc)+'；请先查询实际 DNS，若已创建请使用添加绑定，不要直接重试') from None
        # Never bind a record based solely on its name or IP. Use the ID returned by Cloudflare.
        try:
            posted=result['result']['posts']
            rid=posted[0]['id'] if len(posted)==1 else None
            if not isinstance(rid,str) or not dns.ID.fullmatch(rid) or rid in previous_ids: raise ValueError()
            self.inventories.clear()
            _,fresh=self.inventory(scope)
            r=next((r for r in fresh if r['id']==rid and matches(r)),None)
            if not r: raise ValueError()
            v=self.view(scope,zone,r)
            if v['proxied']!=new['proxied'] or v['ttl']!=new['ttl'] or v['comment']!=new['comment']: raise ValueError()
            if identity(v) in {identity(m) for other in self.groups for m in other['members']}: raise ValueError()
        except (KeyError,TypeError,ValueError,core.SyncError,core.requests.RequestException) as exc:
            raise core.SyncError('Cloudflare 已响应，但无法核实新增记录，未写入分组；请先刷新或使用添加绑定查询实际 DNS') from None
        g['members'].append(member(v))
        try: self.save()
        except OSError:
            raise core.SyncError('DNS 已创建，但本地分组保存失败；请使用添加绑定恢复，勿重复新增') from None
        core.LOG.info('IP 分组新增 DNS 记录：%s',v['name'])
        return {**self.refresh(g),'created':v}

    def dispatch(self,obj):
        action=obj.get('action')
        if action=='list':
            return {'groups':[self.summary(g) for g in self.groups],'profiles':[{'id':'default','label':self.cfg.get('cloudflare',{}).get('label') or '默认'}, *[{'id':i,'label':s.get('label') or i} for svc,i,s in profiles.entries(self.cfg) if svc=='cloudflare']]}
        if action=='reorder':
            current=[g['id'] for g in self.groups]
            order=obj.get('order')
            if obj.get('previous')!=current: raise core.SyncError('分组顺序已变化，请重新打开 IP 批量管理')
            if not isinstance(order,list) or any(not isinstance(x,str) for x in order) or len(order)!=len(current) or set(order)!=set(current):
                raise core.SyncError('分组排序数据无效')
            by_id={g['id']:g for g in self.groups}
            self.groups=[by_id[i] for i in order]; self.save()
            return {'groups':[self.summary(g) for g in self.groups]}
        if action=='zones': return {'zones':self.zones(obj.get('profile_id'))}
        if action=='search':
            address=ip(obj.get('ip')); kind='A' if ipaddress.ip_address(address).version==4 else 'AAAA'
            results=[]; errors=[]; seen=set()
            auto='profile_ids' in obj
            if auto:
                ids=obj['profile_ids']
                if not isinstance(ids,list) or not ids or any(not isinstance(i,str) or not i for i in ids) or len(set(ids))!=len(ids):
                    raise core.SyncError('请选择有效的 Cloudflare 账户')
                known={'default', *[i for svc,i,_ in profiles.entries(self.cfg) if svc=='cloudflare']}
                if not set(ids)<=known: raise core.SyncError('账户不存在，请重新加载')
                scopes=[]
                for ident in ids:
                    try:
                        scopes.extend({'profile_id':ident,'zone_id':z['id'],'zone':z['name']} for z in self.zones(ident))
                    except (core.SyncError,core.requests.RequestException,KeyError) as exc:
                        errors.append({'profile_id':ident,'zone':'全部主域名','error':core.safe_error(exc)})
            else:
                scopes=valid_list(obj.get('scopes'),MAX_SCOPES,'域名')
            for scope in scopes:
                try:
                    zone,rows=self.inventory(scope)
                    for r in rows:
                        if r.get('type')!=kind or dns.canonical_value(kind,r.get('content'))!=address: continue
                        v=self.view(scope,zone,r)
                        if identity(v) not in seen: seen.add(identity(v)); results.append(v)
                except (core.SyncError,core.requests.RequestException,KeyError) as exc:
                    errors.append({'profile_id':scope.get('profile_id'),'zone':scope.get('zone'),'error':core.safe_error(exc)})
            skipped=0
            if auto:
                bound={identity(m) for g in self.groups for m in g['members']}
                skipped=sum(identity(r) in bound for r in results)
                results=[r for r in results if identity(r) not in bound]
            if len(results)>MAX_MEMBERS: raise core.SyncError('可绑定记录超过200条，请减少查询账户范围')
            return {'rows':sorted(results,key=lambda r:(r['name'].startswith('*.'),r['name'],r['profile_id'])),'errors':errors,'skipped':skipped,'zone_count':len(scopes)}
        if action in ('create','append'):
            address=ip(obj.get('ip')); rows=self.verified(obj.get('rows'),address)
            if action=='create':
                if len(self.groups)>=100: raise core.SyncError('最多100个 IP 分组')
                g={'id':uuid.uuid4().hex,'name':label(obj.get('name')),'source_ip':address,'members':[]}
            else:
                g=self.get(obj); self.check_revision(obj,g)
            known={identity(m) for other in self.groups for m in other['members']}
            if any(identity(r) in known for r in rows): raise core.SyncError('记录已绑定至 IP 分组，请先解除原绑定')
            if len(g['members'])+len(rows)>MAX_MEMBERS: raise core.SyncError('每组最多200条记录')
            if action=='create': self.groups.append(g)
            g['members'].extend(member(r) for r in rows); self.save(); return self.refresh(g)
        g=self.get(obj)
        if action=='refresh': return self.refresh(g)
        self.check_revision(obj,g)
        if action=='add_record': return self.add_record(obj,g)
        if action=='rename':
            g['name']=label(obj.get('name')); self.save(); return {'group':self.summary(g)}
        if action=='delete':
            self.groups.remove(g); self.save(); return {'ok':True}
        if action=='unbind':
            keys={identity(m) for m in valid_list(obj.get('rows'),MAX_MEMBERS,'记录')}
            g['members']=[m for m in g['members'] if identity(m) not in keys]; self.save(); return {'group':self.summary(g)}
        if action!='change' or obj.get('confirm') is not True: raise core.SyncError('请确认 DNS 变更')
        wanted=valid_list(obj.get('rows'),MAX_MEMBERS,'记录'); allowed={identity(m):m for m in g['members']}
        # Do not accept a different profile/zone/name from the caller.
        candidates=[]
        for row in wanted:
            m=allowed.get(identity(row))
            if not m: raise core.SyncError('记录不属于当前分组')
            candidates.append({**m,'snapshot':row.get('snapshot')})
        rows=self.verified(candidates)
        new_ip=ip(obj['new_ip']) if 'new_ip' in obj else None
        comment=dns.validate_comment(obj['comment']) if 'comment' in obj else None
        proxied=obj.get('proxied')
        if 'proxied' in obj and type(proxied) is not bool: raise core.SyncError('代理状态无效')
        if new_ip is None and comment is None and proxied is None: raise core.SyncError('请输入目标 IP、注释或选择代理状态')
        plans={}; desired={}; selected={identity(r) for r in rows}
        for r in rows:
            if new_ip and ipaddress.ip_address(new_ip).version!=(4 if r['type']=='A' else 6): raise core.SyncError('新 IP 与记录类型不匹配，IPv4/IPv6 不可混改')
            patch={'id':r['id']}
            if new_ip and new_ip!=r['content']: patch['content']=new_ip
            if comment is not None and comment!=r['comment']: patch['comment']=comment
            if proxied is not None and proxied!=r['proxied']:
                if proxied and not r['proxiable']: raise core.SyncError('记录不支持代理：'+r['name'])
                patch['proxied']=proxied
                if proxied: patch['ttl']=1
            if new_ip and new_ip!=r['content']:
                _,inventory=self.inventory(r)
                for old in inventory:
                    if old['id']==r['id'] or old.get('type')!=r['type'] or str(old.get('name','')).rstrip('.').lower()!=r['name']: continue
                    if dns.canonical_value(r['type'],old.get('content'))==new_ip or (r['account'],r['zone_id'],old['id']) in selected:
                        raise core.SyncError('目标 IP 将产生重复 DNS 记录：'+r['name'])
            desired[identity(r)]=patch
            if len(patch)>1: plans.setdefault(scope_key(r),[]).append(patch)
        # All selected records validated before the first write. No cross-zone transaction.
        failures={}
        for (ident,zid),patches in plans.items():
            try: self.client(ident).batch(zid,{'patches':patches})
            except (core.SyncError,core.requests.RequestException) as exc: failures[(ident,zid)]=core.safe_error(exc)
        self.inventories.clear()
        results=[]
        for r in rows:
            patch=desired[identity(r)]
            try:
                current=self.find(r)
                ok=all(current.get(k)==v for k,v in patch.items())
                results.append({'id':r['id'],'profile_id':r['profile_id'],'zone':r['zone'],'name':r['name'],'ok':ok,'error':None if ok else failures.get(scope_key(r),'实际记录与目标不一致')})
            except (core.SyncError,core.requests.RequestException) as exc:
                results.append({'id':r['id'],'profile_id':r['profile_id'],'zone':r['zone'],'name':r['name'],'ok':False,'error':'未能确认实际结果：'+core.safe_error(exc)})
        refreshed=self.refresh(g)
        actual={r.get('content') for r in refreshed['rows'] if not r.get('error')}
        if len(actual)==1 and all(not r.get('error') for r in refreshed['rows']) and next(iter(actual))!=g['source_ip']:
            g['source_ip']=next(iter(actual)); self.save(); refreshed['group']=self.summary(g)
        core.LOG.info('IP 分组手动变更：%d 条，确认成功 %d 条',len(results),sum(r['ok'] for r in results))
        return {**refreshed,'results':results}


def handle(console,obj):
    with console.dns_write_lock, ExitStack() as stack:
        return Manager(console,stack).dispatch(obj)
