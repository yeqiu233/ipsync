"""Cloudflare DNS task selection and RRset reconciliation. No extra dependencies."""
import ipaddress
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import requests
from openpyxl.utils import get_column_letter
import main as core
import table_sync as tables
import profiles

BASE = 'https://api.cloudflare.com/client/v4'
ID = re.compile(r'^[a-fA-F0-9]{32}$')


def hostname(value):
    if not isinstance(value, str):
        raise core.SyncError('DNS 名称无效')
    try:
        name = value.strip().rstrip('.').encode('idna').decode('ascii').lower()
    except UnicodeError:
        raise core.SyncError('DNS 名称无效') from None
    if len(name) > 253 or not all(re.fullmatch(r'(?:\*|[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)', p) for p in name.split('.')) or '*' in name[2:]:
        raise core.SyncError('DNS 名称无效，请填写完整域名')
    return name


def record_filter(value=None):
    """Per-account browsing preferences, never applied to automatic DNS tasks."""
    if value is None:
        return {'mode':'all','keywords':[],'names':[]}
    if not isinstance(value,dict) or value.get('mode','all') not in ('all','selected'):
        raise core.SyncError('DNS 读取方式无效')
    if 'groups' in value:
        if set(value)-{'mode','groups'}:
            raise core.SyncError('DNS 读取分组格式无效')
        groups=value['groups']
        if not isinstance(groups,list) or len(groups)>20:
            raise core.SyncError('DNS 读取分组最多20组')
        labels=set(); out={'mode':value.get('mode','all'),'keywords':[],'names':[]}
        for group in groups:
            if not isinstance(group,dict) or set(group)-{'label','enabled','keywords','names'}:
                raise core.SyncError('DNS 读取分组格式无效')
            label=group.get('label'); enabled=group.get('enabled',True)
            if not isinstance(label,str) or not label.strip() or len(label)>80 or type(enabled) is not bool or label.strip().casefold() in labels:
                raise core.SyncError('分组名称不能为空或重复，且最多80字符')
            labels.add(label.strip().casefold())
            items=record_filter({'mode':'selected','keywords':group.get('keywords',[]),'names':group.get('names',[])})
            if enabled:
                for key in ('keywords','names'):
                    out[key]=list(dict.fromkeys(out[key]+items[key]))
        if len(out['keywords'])+len(out['names'])>200:
            raise core.SyncError('已勾选分组去重后最多200项读取条件')
        return out
    if set(value)-{'mode','keywords','names'}:
        raise core.SyncError('DNS 读取方式无效')
    out={'mode':value.get('mode','all')}
    for key in ('keywords','names'):
        items=value.get(key,[])
        if not isinstance(items,list) or len(items)>50:
            raise core.SyncError('关键词及域名各最多50项')
        clean=[]
        for item in items:
            if not isinstance(item,str) or not item.strip() or len(item)>253 or any(c.isspace() for c in item.strip()) or any(ord(c)<32 for c in item):
                raise core.SyncError('关键词或记录名称格式无效')
            item=item.strip().lower()
            if key=='names': item=item.rstrip('.')
            if not item: raise core.SyncError('记录名称不能为空')
            if item not in clean: clean.append(item)
        out[key]=clean
    return out


def filtered_records(cf,zone_id,selection):
    # Read the stored zone inventory, not DNS resolution results or API search
    # indexes. Placeholder records (0.0.0.0, ::) are still real DNS records.
    if selection['mode']=='all': return cf.records(zone_id)
    if not selection['keywords'] and not selection['names']:
        raise core.SyncError('请先设置关键词或选择已有记录名称')
    names={n.rstrip('.').casefold() for n in selection['names']}
    keywords=[k.casefold() for k in selection['keywords']]
    rows={}
    for row in cf.records(zone_id):
        name=str(row.get('name','')).rstrip('.').casefold()
        if name in names or any(k in name for k in keywords):
            rows[row['id']]=row
    return list(rows.values())


def validate_link_naming(value):
    """Optional UI naming rules. Never used by automatic DNS writes."""
    if value is None:
        return
    if not isinstance(value, dict) or not {'mappings', 'parts'} <= set(value) or set(value) - {'mappings', 'parts', 'groups', 'rule_groups'}:
        raise core.SyncError('链接命名配置格式无效')
    mappings, parts = value['mappings'], value['parts']
    if not isinstance(mappings, list) or len(mappings) > 100:
        raise core.SyncError('域名关键词映射最多100项')
    for row in mappings:
        if not isinstance(row, dict) or set(row) != {'keyword', 'label'} or any(not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > limit or any(ord(c) < 32 for c in row[k]) for k, limit in [('keyword', 253), ('label', 100)]):
            raise core.SyncError('请完整填写关键词及映射标签')
    group_ids = set()
    group_labels = {}
    if 'groups' in value:
        groups = value['groups']
        if not isinstance(groups, list) or not 1 <= len(groups) <= 20:
            raise core.SyncError('映射分组须为1至20组')
        names = set()
        all_rows = []
        for group in groups:
            if not isinstance(group, dict) or set(group) != {'id', 'name', 'mappings'}:
                raise core.SyncError('映射分组格式无效')
            gid, name, rows = group['id'], group['name'], group['mappings']
            if not isinstance(gid, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', gid) or gid in group_ids:
                raise core.SyncError('映射分组 ID 无效或重复')
            if not isinstance(name, str) or not name.strip() or len(name) > 50 or name.strip() in names or any(ord(c) < 32 for c in name):
                raise core.SyncError('映射分组名称无效或重复')
            if not isinstance(rows, list):
                raise core.SyncError('分组映射格式无效')
            for row in rows:
                if not isinstance(row, dict) or set(row) != {'keyword', 'label'} or any(not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > limit or any(ord(c) < 32 for c in row[k]) for k, limit in [('keyword', 253), ('label', 100)]):
                    raise core.SyncError('请完整填写关键词及映射标签')
            group_ids.add(gid)
            group_labels[gid] = {r['label'].strip() for r in rows}
            names.add(name.strip())
            all_rows.extend(rows)
        if len(all_rows) > 100:
            raise core.SyncError('所有分组合计最多100条映射')
        if sorted((r['keyword'], r['label']) for r in all_rows) != sorted((r['keyword'], r['label']) for r in mappings):
            raise core.SyncError('分组映射与旧版映射列表不一致')
    def validate_parts(parts):
        if not isinstance(parts, list) or not 1 <= len(parts) <= 40:
            raise core.SyncError('命名规则需包含1至40项')
        for part in parts:
            if not isinstance(part, dict):
                raise core.SyncError('命名组合格式无效')
            kind = part.get('type')
            if kind == 'text':
                if set(part) != {'type', 'text'} or not isinstance(part['text'], str) or len(part['text']) > 500 or any(ord(c) < 32 for c in part['text']):
                    raise core.SyncError('自定义命名内容无效')
            elif kind in ('number', 'upper', 'lower'):
                if set(part) != {'type', 'start', 'direction'} or type(part['start']) is not int or not 1 <= part['start'] <= 1000000 or type(part['direction']) is not int or part['direction'] not in (-1, 1):
                    raise core.SyncError('序号起始值须为1至1000000的整数，方向为递增或递减')
            elif kind == 'group':
                if set(part) != {'type', 'group_id'} or not isinstance(part['group_id'], str) or part['group_id'] not in group_ids:
                    raise core.SyncError('命名规则引用的映射分组不存在')
            elif kind not in ('label', 'domain', 'subdomain', 'original') or set(part) != {'type'}:
                raise core.SyncError('命名组合类型无效')
    validate_parts(parts)
    if 'rule_groups' in value:
        rules = value['rule_groups']
        if not isinstance(rules, list) or not 1 <= len(rules) <= 100:
            raise core.SyncError('命名分组须为1至100组')
        ids, names, selectors = set(), set(), set()
        for rule in rules:
            if not isinstance(rule, dict) or set(rule) != {'id','name','group_id','label','parts'}:
                raise core.SyncError('命名分组格式无效')
            rid, name, gid, label = (rule[k] for k in ('id','name','group_id','label'))
            if not isinstance(rid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',rid) or rid in ids:
                raise core.SyncError('命名分组 ID 无效或重复')
            if not isinstance(name,str) or not name.strip() or len(name)>50 or any(ord(c)<32 for c in name) or name.strip() in names:
                raise core.SyncError('命名分组名称无效或重复')
            if not isinstance(gid,str) or gid not in group_labels or not isinstance(label,str) or label not in group_labels[gid]:
                raise core.SyncError('命名分组请选择有效的映射标签')
            if (gid,label) in selectors:
                raise core.SyncError('命名分组映射标签重复')
            ids.add(rid); names.add(name.strip()); selectors.add((gid,label))
            validate_parts(rule['parts'])


def zones_config(settings):
    record_filter(settings.get('record_filter'))
    zones = settings.get('zones', [])
    if not isinstance(zones, list) or len(zones) > 200:
        raise core.SyncError('Cloudflare 托管域名配置无效')
    result = {}
    for z in zones:
        if not isinstance(z, dict) or not isinstance(z.get('id'), str) or not ID.fullmatch(z['id']):
            raise core.SyncError('托管域名 ID 无效，请重新读取域名')
        if z['id'] in result:
            raise core.SyncError('托管域名重复')
        result[z['id']] = hostname(z.get('name'))
    return result


def countries(task):
    val = task.get('countries', '')
    if not isinstance(val, str) or len(val) > 8000:
        raise core.SyncError('国家筛选格式无效')
    return {v.strip().casefold() for v in re.split(r'[,，、;；\n]+', val) if v.strip()}


def validate(cfg, all_names=None):
    settings = cfg.get('cloudflare', {})
    if not isinstance(settings, dict):
        raise core.SyncError('DNS 托管配置无效')
    if settings.get('provider', 'cloudflare') != 'cloudflare':
        raise core.SyncError('目前仅支持 Cloudflare')
    zones = zones_config(settings)
    validate_link_naming(settings.get('link_naming'))
    timeout = settings.get('timeout', 30)
    if type(timeout) is not int or not 1 <= timeout <= 300:
        raise core.SyncError('Cloudflare 请求超时必须为 1~300 秒')
    tasks = cfg.get('dns_tasks', [])
    if not isinstance(tasks, list):
        raise core.SyncError('dns_tasks 必须为列表')
    names, targets = set(), set()
    available = set(all_names if all_names is not None else [t['name'] for t in cfg['tasks']])
    for t in tasks:
        if not isinstance(t, dict) or type(t.get('enabled', False)) is not bool:
            raise core.SyncError('DNS 任务格式无效')
        if any(k in t and type(t[k]) is not bool for k in ('ui_collapsed','ui_countries_collapsed')):
            raise core.SyncError('DNS 任务折叠状态无效')
        name = t.get('name')
        if not isinstance(name, str) or not name.strip() or name in names:
            raise core.SyncError('DNS 任务名称不能为空或重复')
        names.add(name)
        if not t.get('enabled', False):
            continue
        settings = profiles.get(cfg,'cloudflare',t.get('cloudflare_profile','default'))
        zones = zones_config(settings)
        if t.get('zone_id') not in zones:
            raise core.SyncError(f'{name}: 请先选择托管域名')
        target = hostname(t.get('record_name'))
        zone = zones[t['zone_id']]
        if target != zone and not target.endswith('.'+zone):
            raise core.SyncError(f'{name}: DNS 记录不属于所选域名')
        if t.get('record_type') not in ('A', 'AAAA'):
            raise core.SyncError('IP 解析仅支持 A / AAAA 记录')
        key = (t['zone_id'], target, t['record_type'])
        if key in targets:
            raise core.SyncError('多个 DNS 任务不能管理相同名称和类型')
        targets.add(key)
        if t.get('filter_mode') not in ('whitelist','blacklist') or t.get('upload_mode') not in ('conservative','full'):
            raise core.SyncError('DNS 筛选或上传方式无效')
        if t['filter_mode'] == 'whitelist' and not countries(t) and not t.get('all_countries',False):
            raise core.SyncError('白名单至少填写一个国家，或选择全部国家')
        countries(t)
        if type(t.get('delay_seconds',0)) is not int or not 0<=t.get('delay_seconds',0)<=604800: raise core.SyncError('关联任务延迟须为0~604800秒')
        if type(t.get('all_countries',False)) is not bool: raise core.SyncError('全部国家选项无效')
        for k, minimum, maximum in [('count',1,100),('start_row',2,1000000)]:
            v = t.get(k, 2 if k=='start_row' else None)
            if type(v) is not int or not minimum <= v <= maximum:
                raise core.SyncError(f'{name}: {k} 必须为 {minimum}~{maximum} 的整数')
        window_days(t)
        cols = [core.validate_column_selector(t.get(k),k) for k in ('ip_column','country_column','date_column')]
        speed_selector=t.get('speed_column','')
        if not isinstance(speed_selector,str) or speed_selector.strip():
            cols.append(core.validate_column_selector(speed_selector,'网速列'))
        if len(set(cols)) != len(cols):
            raise core.SyncError('IP、国家、日期、网速列必须不同')
        if t.get('source_kind') == 'local':
            tables.validate_local_name(t.get('source'))
        elif t.get('source_kind') == 'server':
            import server_storage
            if not server_storage.parse_reference(t.get('source')) or Path(t['source']).suffix.lower() not in ('.xlsx','.xlsm','.csv','.xls'):raise core.SyncError('请选择服务器表格文件')
        elif t.get('source_kind') == 'webdav':
            if not isinstance(t.get('source'),str) or not t['source']: raise core.SyncError('DNS 源文件路径不能为空')
            profiles.webdav_path(profiles.get(cfg,'webdav',t.get('webdav_profile','default')),t['source'])
            if Path(t['source']).suffix.lower() not in ('.xlsx','.xlsm','.csv','.xls'):
                raise core.SyncError('DNS 源文件必须是表格')
        else:
            raise core.SyncError('DNS 表格来源无效')
        if t.get('linked_task') and t['linked_task'] not in available:
            raise core.SyncError(f'{name}: 关联任务不存在或未启用')
        if t.get('proxy_mode','inherit') not in ('inherit','on','off'):
            raise core.SyncError('DNS 代理状态无效')
        sheet = t.get('sheet',0)
        if not ((type(sheet) is int and sheet >= 0) or (isinstance(sheet,str) and sheet)):
            raise core.SyncError('DNS 工作表无效')
        if not isinstance(t.get('csv_encoding','utf-8-sig'),str) or not isinstance(t.get('csv_delimiter',','),str) or len(t.get('csv_delimiter',','))!=1:
            raise core.SyncError('DNS CSV 配置无效')


class CloudflareError(core.SyncError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Cloudflare:
    def __init__(self, settings):
        self.account = core.configured_secret(settings, 'account_id','CF_ACCOUNT_ID',False).strip()
        self.token = core.configured_secret(settings, 'token','CF_API_TOKEN',False).strip()
        if not ID.fullmatch(self.account):
            raise core.SyncError('请填写正确的 Cloudflare 账户 ID（32 位）')
        if not self.token or len(self.token)>8192 or any(not 33<=ord(c)<=126 for c in self.token):
            raise core.SyncError('请填写有效的 Cloudflare API 令牌')
        self.timeout = settings.get('timeout',30)
        if type(self.timeout) is not int or not 1<=self.timeout<=300:
            raise core.SyncError('Cloudflare 超时无效')
        self.session = requests.Session()
        self.session.headers.update({'Authorization':'Bearer '+self.token,'Accept':'application/json'})

    def __enter__(self): return self
    def __exit__(self,*args): self.session.close()

    def request(self, method, path, **kwargs):
        if path == '/zones': stage = '读取账户域名'
        elif path.endswith('/dns_records/batch'): stage = '提交 DNS 记录'
        elif path.endswith('/dns_records'): stage = '读取 DNS 记录'
        elif '/dns_records/' in path: stage = '修改 DNS 记录'
        else: stage = '读取域名详情'
        with self.session.request(method, BASE+path, timeout=self.timeout, allow_redirects=False, **kwargs) as r:
            try: body = r.json()
            except ValueError:
                raise CloudflareError(r.status_code, f'{stage}：Cloudflare HTTP {r.status_code}，响应不是有效 JSON') from None
            if not r.ok or not isinstance(body,dict) or body.get('success') is not True:
                errors = body.get('errors',[]) if isinstance(body,dict) else []
                if not isinstance(errors,list): errors=[]
                codes = [str(e['code']) for e in errors if isinstance(e,dict) and type(e.get('code')) is int]
                messages=[]
                for e in errors[:5]:
                    if not isinstance(e,dict) or not isinstance(e.get('message'),str): continue
                    text=e['message'].replace(self.token,'[已隐藏]').replace(self.account,'[已隐藏]')
                    text=re.sub(r'(?i)Bearer\s+[^\s,;]+','Bearer [已隐藏]',text)
                    messages.append(' '.join(text.split())[:300])
                hint = {401:'请检查 API 令牌是否有效',403:'请核对该域名的授权范围、DNS 权限及令牌来源 IP 限制',429:'请求频繁，请稍后重试'}.get(r.status_code,'请核对账户、域名与 DNS 设置')
                detail = f'{stage}：Cloudflare HTTP {r.status_code}'+('（错误码 '+','.join(codes[:5])+'）' if codes else '')
                if messages: detail += '；官方返回：'+' / '.join(messages)
                raise CloudflareError(r.status_code,detail+'；'+hint)
            return body

    def pages(self,path,params=None,per_page=100):
        received=0
        for page in range(1,1001):
            b = self.request('GET',path,params={**(params or {}),'page':page,'per_page':per_page})
            rows = b.get('result')
            if not isinstance(rows,list): raise core.SyncError('Cloudflare 列表响应无效')
            info=b.get('result_info') or {}
            total=info.get('total_count'); pages=info.get('total_pages')
            if not rows:
                if (type(total) is int and received<total) or (type(pages) is int and page<pages):
                    raise core.SyncError('Cloudflare 分页返回不完整，请重新读取')
                return
            received+=len(rows)
            yield from rows
            if type(total) is int and total>=0:
                if received>=total: return
                if type(pages) is int and page>=pages:
                    raise core.SyncError('Cloudflare 分页数量不一致，请重新读取')
                continue
            if type(pages) is int and pages>=0:
                if page>=pages: return
                continue
            actual=info.get('per_page')
            if type(actual) is not int or actual<1: actual=per_page
            if len(rows)<actual: return
        raise core.SyncError('Cloudflare 分页超过安全上限')

    def zones(self):
        return [{'id':z['id'],'name':z['name'],'status':z.get('status','')} for z in self.pages('/zones',{'account.id':self.account},50)
                if z.get('account',{}).get('id')==self.account and ID.fullmatch(z.get('id',''))]

    def check_zone(self,zone_id,zone_name,require_active=True):
        if not ID.fullmatch(zone_id): raise core.SyncError('域名 ID 无效')
        try:
            z = self.request('GET','/zones/'+zone_id).get('result',{})
        except CloudflareError as exc:
            if exc.status != 403: raise
            # A scoped zone listing can prove the same ownership without the detail endpoint.
            self.check_listed_zone(zone_id,zone_name,self.zones(),require_active)
            return
        if z.get('account',{}).get('id')!=self.account or hostname(z.get('name'))!=hostname(zone_name):
            raise core.SyncError('域名不属于已配置的 Cloudflare 账户')
        if require_active and z.get('status')!='active': raise core.SyncError('域名尚未激活，不能执行 DNS 同步')

    @staticmethod
    def check_listed_zone(zone_id,zone_name,zones,require_active=True):
        # zones() has already checked the account ID for every returned zone.
        z=next((z for z in zones if z['id']==zone_id and hostname(z['name'])==hostname(zone_name)),None)
        if not z: raise core.SyncError('域名不在当前账户或令牌可访问范围内，请重新读取域名')
        if require_active and z.get('status')!='active': raise core.SyncError('域名尚未激活，不能执行 DNS 同步')

    def records(self,zone_id,name=None,kind=None,keyword=None):
        if not ID.fullmatch(zone_id): raise core.SyncError('域名 ID 无效')
        # Use the same unfiltered inventory for discovery, details and RRset
        # reconciliation. This also avoids a filtered response omitting some
        # members of an RRset, which could lead to incorrect counts or writes.
        rows=list(self.pages('/zones/'+zone_id+'/dns_records',{}))
        ids=set()
        for row in rows:
            rid=row.get('id')
            if not isinstance(rid,str) or not rid or rid in ids:
                raise core.SyncError('Cloudflare DNS 列表记录 ID 异常或重复，请重新读取')
            ids.add(rid)
        exact=name.rstrip('.').casefold() if name else None
        return [r for r in rows if (not exact or str(r.get('name','')).rstrip('.').casefold()==exact) and (not kind or r.get('type')==kind) and (not keyword or keyword.casefold() in str(r.get('name','')).casefold())]

    def batch(self,zone_id,body):
        if sum(len(v) for v in body.values())>200:
            raise core.SyncError('单批 DNS 变更超过 200 条安全上限，未提交；请减少记录数')
        return self.request('POST','/zones/'+zone_id+'/dns_records/batch',json=body)


def group_records(records):
    groups={}
    for r in records:
        key=(str(r.get('name','')),str(r.get('type','')))
        g=groups.setdefault(key,{'name':key[0],'type':key[1],'count':0,'proxied':False,'proxy_count':0})
        g['count']+=1
        if r.get('proxied') is True: g['proxied']=True;g['proxy_count']+=1
    return sorted(groups.values(),key=lambda g:(g['name'],g['type']))


def as_date(value):
    if isinstance(value,datetime): return value.date()
    if isinstance(value,date): return value
    if isinstance(value,str):
        for pattern in ('%Y/%m/%d','%Y-%m-%d','%Y/%m/%d %H:%M:%S','%Y-%m-%d %H:%M:%S'):
            try: return datetime.strptime(value.strip(),pattern).date()
            except ValueError: pass
    return None


def dns_rows(raw,sheet,indexes):
    if Path(sheet['source']).suffix.lower()!='.xls':
        yield from core.iter_rows(raw,sheet,indexes); return
    import xlrd
    wb=xlrd.open_workbook(file_contents=raw,on_demand=True)
    try:
        ws=wb.sheet_by_name(core.pick_sheet(wb.sheet_names(),sheet['sheet']))
        for n in range(sheet['start_row']-1,ws.nrows):
            row=[]
            for c in range(max(indexes)+1):
                if c>=ws.ncols: row.append(None); continue
                cell=ws.cell(n,c)
                row.append(xlrd.xldate_as_datetime(cell.value,wb.datemode) if cell.ctype==xlrd.XL_CELL_DATE else cell.value)
            yield row
    finally: wb.release_resources()


def window_days(task):
    """New inclusive count; legacy days is an offset (2 meant three days)."""
    if 'window_days' in task:
        n=task['window_days']
        if type(n) is not int or not 1<=n<=3651:
            raise core.SyncError('时间周期必须为 1~3651 天（包含今天）')
        return n
    n=task.get('days')
    if type(n) is not int or not 0<=n<=3650:
        raise core.SyncError('旧版时间周期必须为 0~3650')
    return n+1


def speed_index(task):
    val=task.get('speed_column','')
    if isinstance(val,str) and not val.strip(): return None
    return core.col_index(val.strip() if isinstance(val,str) else val,'网速列')


def speed_value(value):
    """Numeric MB/s, optionally with the existing export's MB/S suffix."""
    text=core.clean_cell(value)
    if not text: return None
    text=re.sub(r'\s*MB/S$', '', text, flags=re.IGNORECASE).strip()
    try:
        number=Decimal(text)
        return number if number.is_finite() and number>=0 else None
    except (InvalidOperation, ValueError):
        return None


def country_allowed(task, country, allowed):
    # Blacklist always applies, even when the UI scope is all countries.
    if task['filter_mode']=='blacklist':
        return country not in allowed
    return task.get('all_countries',False) or country in allowed


def select_ips(raw,task,today=None):
    today=today or date.today()
    first=today-timedelta(days=window_days(task)-1)
    sheet={'source':task['source'],'sheet':task.get('sheet',0),'start_row':task.get('start_row',2),'csv_encoding':task.get('csv_encoding','utf-8-sig'),'csv_delimiter':task.get('csv_delimiter',',')}
    keys=('ip_column','country_column','date_column')
    speed_selector=task.get('speed_column','')
    has_speed=not isinstance(speed_selector,str) or bool(speed_selector.strip())
    selectors=[task[k] for k in keys]+([speed_selector] if has_speed else [])
    header=core.read_source_header(raw,sheet) if any(core.header_aliases(v) for v in selectors) else ()
    indexes=[core.resolve_column(task[k],header,k) for k in keys]
    speed_idx=core.resolve_column(speed_selector,header,'网速列') if has_speed else None
    read_indexes=indexes+([speed_idx] if speed_idx is not None else [])
    if len(set(read_indexes))!=len(read_indexes):
        raise core.SyncError('IP、国家、日期、网速列必须不同')
    allowed=countries(task); eligible=[]; total=0; bad_dates=0; bad_speeds=0; known={}
    for n,row in enumerate(dns_rows(raw,sheet,read_indexes)):
        ip,country,day=(row[i] if i<len(row) else None for i in indexes)
        if not core.clean_cell(ip): continue
        total+=1
        day=as_date(day)
        if day is None: bad_dates+=1;continue
        if day>today: continue
        country=core.clean_cell(country).casefold()
        try: ip=ipaddress.ip_address(core.clean_cell(ip))
        except ValueError: continue
        if ip.version != (4 if task['record_type']=='A' else 6) or getattr(ip,'scope_id',None) or ip.is_unspecified: continue
        # Keep latest known country even outside the date window for safe old-IP fallback.
        if country and (str(ip) not in known or day>=known[str(ip)][0]):
            known[str(ip)]=(day,country)
        if day<first or not country_allowed(task,country,allowed): continue
        speed=speed_value(row[speed_idx] if speed_idx<len(row) else None) if speed_idx is not None else None
        if speed_idx is not None and speed is None: bad_speeds+=1
        eligible.append((day,n,str(ip),speed))
    # Stable sorts: date has priority over speed, ties preserve source row order.
    # Missing/invalid speeds rank after all valid nonnegative values on their day.
    if speed_idx is not None:
        eligible.sort(key=lambda x:x[3] if x[3] is not None else Decimal(-1),reverse=True)
    eligible.sort(key=lambda x:x[0],reverse=True)
    unique={}
    for item in eligible: unique.setdefault(item[2],item)
    chosen=list(unique.values())[:task['count']]
    return {'ips':[x[2] for x in chosen],'read_rows':total,'eligible':len(unique),'bad_dates':bad_dates,'bad_speeds':bad_speeds,
            'speed_column':get_column_letter(speed_idx+1) if speed_idx is not None else '',
            'selection_details':[{'ip':x[2],'date':x[0].isoformat(),'speed':str(x[3]) if x[3] is not None else None} for x in chosen],
            'from':first.isoformat(),'to':today.isoformat(),
            '_excluded_ips':[ip for ip,(_,country) in known.items() if not country_allowed(task,country,allowed)]}


def plan(task, existing, ips):
    if not ips: raise core.SyncError('没有符合条件的 IP，已保护原有 DNS 记录')
    if any(not isinstance(r.get('id'),str) or not ID.fullmatch(r['id']) for r in existing):
        raise core.SyncError('DNS 记录 ID 无效，拒绝写入')
    modes={bool(r.get('proxied')) for r in existing}
    proxy=task.get('proxy_mode','inherit')
    if proxy=='inherit' and len(modes)>1:
        raise core.SyncError('目标记录代理状态混合，请明确选择开启或关闭')
    proxied=proxy=='on' or (proxy=='inherit' and True in modes)
    ttls={r.get('ttl',1) for r in existing}
    ttl=1 if proxied or len(ttls)!=1 else next(iter(ttls))
    if type(ttl) is not int or ttl<1: ttl=1
    seen=set(); deletes=[]; patches=[]
    for r in existing:
        try: ip=str(ipaddress.ip_address(r.get('content','')))
        except ValueError: ip=''
        if task['upload_mode']=='full' or ip not in ips or ip in seen:
            deletes.append({'id':r['id']})
        else:
            seen.add(ip)
            if bool(r.get('proxied'))!=proxied:
                patches.append({'id':r['id'],'proxied':proxied,'ttl':1 if proxied else ttl})
    posts=[{'name':hostname(task['record_name']),'type':task['record_type'],'content':ip,'ttl':ttl,'proxied':proxied} for ip in ips if ip not in seen]
    return {k:v for k,v in [('deletes',deletes),('patches',patches),('posts',posts)] if v}


def read_source(task,cfg,data_dir):
    if task['source_kind']=='local':
        path=tables.local_path(data_dir,{'target':task['source']})
        return tables.local_read(path,{'create_if_missing':True},core.webdav_download_limit(cfg['webdav']))
    if task['source_kind']=='server':
        import server_storage
        return server_storage.download_reference(task['source'],data_dir)
    dav=core.WebDAV(profiles.get(cfg,'webdav',task.get('webdav_profile','default')),data_dir)
    try: return dav.download(task['source'])
    except core.SyncError as exc:
        if str(exc)=='WebDAV GET 返回 HTTP 404': return None
        raise
    finally: dav.session.close()


NO_RECORDS_MESSAGE = '没有符合条件的 IP，请检查国家、日期、IP 列及时间周期；原 DNS 不变'

def fill_existing(task, existing, ips, excluded=()):
    """Fresh IPs have priority. Fill remaining capacity from valid existing DNS.
    Known disallowed countries are not recycled; unknown old IPs are allowed as
    a continuity fallback, not as freshly screened data. No invented IPs.
    """
    result=list(ips); seen=set(result); blocked=set(excluded)
    for r in sorted(existing,key=lambda r: str(r.get('id',''))):
        if len(result)>=task['count']: break
        try: ip=ipaddress.ip_address(r.get('content',''))
        except ValueError: continue
        if ip.version!=(4 if task['record_type']=='A' else 6) or ip.is_unspecified or getattr(ip,'scope_id',None): continue
        value=str(ip)
        if value in seen or value in blocked: continue
        seen.add(value); result.append(value)
    return result


def execute(task,cfg,data_dir,preview=False,previous=None,force=False,audit=None):
    # Audit is owned by the calling execution, not the status cache. None means
    # unknown/unobserved; [] means positively known empty. Preview never persists.
    if audit is None: audit={}
    audit.update(stage='read_source', old_ips=None, selected_ips=None, fallback_ips=None,
                 removed_ips=None, added_ips=None, final_ips=None, planned_removed_ips=None,
                 planned_added_ips=None, desired_ips=None, write_state='not_started',
                 verified=False, upload_mode=task.get('upload_mode'))
    raw=read_source(task,cfg,data_dir)
    missing=raw is None
    if missing:
        today=date.today()
        selected={'ips':[],'eligible':0,'read_rows':0,'bad_dates':0,
                  'from':(today-timedelta(days=window_days(task)-1)).isoformat(),'to':today.isoformat()}
    else:
        selected=select_ips(raw,task)
    excluded=selected.pop('_excluded_ips',[])

    audit.update(stage='read_dns',selected_ips=list(selected['ips']),selection_details=selected.get('selection_details',[]),date_from=selected['from'],date_to=selected['to'])
    selected['selected_count']=len(selected['ips'])
    selected['fallback_count']=0
    settings=profiles.get(cfg,'cloudflare',task.get('cloudflare_profile','default')); zone=zones_config(settings)[task['zone_id']]
    key=core.digest(json.dumps([selected['ips'],selected['to'],{k:v for k,v in task.items() if not k.startswith('ui_')},zone,core.configured_secret(settings,'account_id','CF_ACCOUNT_ID',False)],sort_keys=True,ensure_ascii=False).encode())
    name=hostname(task['record_name']);kind=task['record_type']
    with Cloudflare(settings) as cf:
        cf.check_zone(task['zone_id'],zone)
        existing=cf.records(task['zone_id'],name,kind)
        old_ips=[r['content'] for r in existing]
        audit.update(stage='plan',old_ips=old_ips)
        # Even an empty selection needs an authoritative count of the target RRset.
        # No writes are permitted in this branch, regardless of upload mode.
        if not selected['ips']:
            audit.update(stage='complete',fallback_ips=[],removed_ips=[],added_ips=[],final_ips=old_ips,desired_ips=old_ips,write_state='not_needed',verified=True)
            return {**selected,'state':'no_records','old_count':len(existing),
                    'added':0,'removed':0,'patched':0,'total':len(existing),
                    'detail':('汇总源文件不存在；原 DNS 不变' if missing else NO_RECORDS_MESSAGE)}
        desired=fill_existing(task,existing,selected['ips'],excluded)
        fallback=desired[len(selected['ips']):]
        audit.update(fallback_ips=fallback,desired_ips=desired)
        # Skip repeated full rebuilds only when actual DNS still matches the
        # desired set. Otherwise a changed exclusion/fallback must be honored.
        if task['upload_mode']=='full' and not preview and not force and previous and previous.get('signature')==key:
            try:
                same=len(existing)==len(desired) and {str(ipaddress.ip_address(r['content'])) for r in existing}==set(desired)
            except (KeyError,ValueError): same=False
            if same:
                audit.update(stage='complete',removed_ips=[],added_ips=[],final_ips=old_ips,write_state='not_needed',verified=True)
                return {**selected,'state':'unchanged','signature':key,'old_count':len(existing),
                        'fallback_count':len(fallback),'added':0,'removed':0,'patched':0,'total':len(existing)}
        body=plan(task,existing,desired)
        by_id={r['id']:r['content'] for r in existing}
        audit.update(planned_removed_ips=[by_id[r['id']] for r in body.get('deletes',[])],
                     planned_added_ips=[r['content'] for r in body.get('posts',[])])
        result={**selected,'final_ips':desired,'fallback_ips':fallback,'fallback_count':len(fallback),'signature':key,'old_count':len(existing),'added':len(body.get('posts',[])),'removed':len(body.get('deletes',[])),'patched':len(body.get('patches',[]))}
        if preview: return {**result,'total':len(desired)}
        if body:
            audit.update(stage='submit',write_state='unknown')
            cf.batch(task['zone_id'],body)
            audit.update(write_state='acknowledged',removed_ips=audit['planned_removed_ips'],added_ips=audit['planned_added_ips'])
        else:
            audit.update(write_state='not_needed',removed_ips=[],added_ips=[])
        audit['stage']='verify'
        actual=cf.records(task['zone_id'],name,kind)
        audit['final_ips']=[r['content'] for r in actual]
        expected_proxy = task.get('proxy_mode','inherit')
        desired_proxy = expected_proxy=='on' or (expected_proxy=='inherit' and any(r.get('proxied') for r in existing))
        if any(bool(r.get('proxied'))!=desired_proxy for r in actual):
            raise core.SyncError('Cloudflare 提交后代理状态校验不一致')
        if len(actual)!=len(desired) or {str(ipaddress.ip_address(r['content'])) for r in actual}!=set(desired):
            raise core.SyncError('Cloudflare 提交后记录校验不一致，请重新读取 DNS 后重试')
        audit.update(stage='complete',verified=True)
        result.update(state='synced' if body else 'unchanged',total=len(actual))
        return result


def record_snapshot(rows):
    """Bind a displayed group to the actual IDs and values, independent of API ordering."""
    return core.digest(json.dumps(sorted(rows,key=lambda r:str(r.get('id',''))),sort_keys=True,ensure_ascii=False).encode())


def display_groups(rows):
    groups=group_records(rows)
    for group in groups:
        members=[r for r in rows if (r.get('name'),r.get('type'))==(group['name'],group['type'])]
        group['snapshot']=record_snapshot(members)
        group['comments']=sorted({r.get('comment') or '' for r in members})
        group['proxiable']=group['type'] in ('A','AAAA','CNAME') and all(r.get('proxiable') is not False for r in members)
        group['ttl_values']=sorted({r['ttl'] for r in members if type(r.get('ttl')) is int})
        group['values']=[str(r.get('content') or '') for r in members[:3]]
    return groups


def manual_group(cf, selected, available, group):
    if not isinstance(group,dict): raise core.SyncError('DNS 记录组格式无效')
    zone,name,kind=(group.get(k) for k in ('zone_id','name','type'))
    if not isinstance(zone,str) or zone not in selected: raise core.SyncError('请选择已托管域名')
    if not isinstance(name,str) or not 0<len(name)<=253 or not isinstance(kind,str) or not re.fullmatch(r'[A-Z0-9]+',kind):
        raise core.SyncError('DNS 名称或类型无效')
    name=name.rstrip('.').lower(); domain=selected[zone]
    if name!=domain and not name.endswith('.'+domain): raise core.SyncError('记录不属于所选域名')
    cf.check_listed_zone(zone,domain,available,require_active=False)
    rows=cf.records(zone,name,kind)
    if any(not ID.fullmatch(str(r.get('id',''))) or str(r.get('name','')).rstrip('.').lower()!=name or r.get('type')!=kind for r in rows):
        raise core.SyncError('DNS 返回记录范围异常，拒绝操作')
    return zone,rows


def require_snapshot(group,rows):
    if not rows or group.get('snapshot')!=record_snapshot(rows):
        raise core.SyncError('DNS 记录已变化，请重新读取记录后再操作')


def manual_plan(group,rows,action,record_id=None,content=None,proxied=None,ttl=1,comment=None):
    if action=='create_group':
        if rows: raise core.SyncError('记录组已存在，请展开后新增')
        return {'posts':[new_record(group,content,proxied,ttl,comment)]}
    require_snapshot(group,rows)
    if action=='add_record':
        new=new_record(group,content,proxied,ttl,comment)
        if any(canonical_value(group['type'],r.get('content'))==canonical_value(group['type'],new['content']) for r in rows): raise core.SyncError('该记录值已存在')
        return {'posts':[new]}
    if action=='delete_groups': return {'deletes':[{'id':r['id']} for r in rows]}
    if action in ('proxy_on','proxy_off'):
        if group['type'] not in ('A','AAAA','CNAME') or any(r.get('proxiable') is False for r in rows):
            raise core.SyncError('所选记录不支持代理切换')
        enabled=action=='proxy_on'
        return {'patches':[{'id':r['id'],'proxied':enabled,**({'ttl':1} if enabled else {})} for r in rows if bool(r.get('proxied'))!=enabled]}
    record=next((r for r in rows if r['id']==record_id),None)
    if record is None: raise core.SyncError('记录已不存在，请重新读取')
    if action=='edit_comment':
        value=validate_comment(comment)
        return {'patches':[{'id':record_id,'comment':value}]} if value!=(record.get('comment') or '') else {}
    if action=='record_proxy':
        if group['type'] not in ('A','AAAA','CNAME') or record.get('proxiable') is False or type(proxied) is not bool: raise core.SyncError('记录不支持代理切换')
        return {'patches':[{'id':record_id,'proxied':proxied,**({'ttl':1} if proxied else {})}]} if bool(record.get('proxied'))!=proxied else {}
    if action=='delete_record': return {'deletes':[{'id':record_id}]}
    if action!='edit_ip' or group['type'] not in ('A','AAAA'): raise core.SyncError('仅支持修改 A / AAAA 的 IP 值')
    if not isinstance(content,str): raise core.SyncError('请输入有效 IP')
    try: ip=ipaddress.ip_address(content.strip())
    except ValueError: raise core.SyncError('请输入有效 IP') from None
    if ip.version!=(4 if group['type']=='A' else 6) or getattr(ip,'scope_id',None): raise core.SyncError('IP 地址与记录类型不匹配')
    if str(ip)==record['content']: return {}
    if any(r['id']!=record_id and r.get('content')==str(ip) for r in rows): raise core.SyncError('该 IP 已存在于记录组')
    return {'patches':[{'id':record_id,'content':str(ip)}]}


def validate_comment(comment):
    if not isinstance(comment,str) or len(comment)>500: raise core.SyncError('注释必须为文本，最多500字符（免费套餐最多100字符）')
    return comment


def new_record(group,content,proxied,ttl=1,comment=None):
    kind=group['type'];name=hostname(group['name'])
    if kind not in ('A','AAAA','CNAME','TXT'): raise core.SyncError('新增支持 A、AAAA、CNAME、TXT')
    if not isinstance(content,str) or not content.strip() or len(content)>4096: raise core.SyncError('请输入记录值')
    content=content.strip()
    if kind in ('A','AAAA'):
        try: ip=ipaddress.ip_address(content)
        except ValueError: raise core.SyncError('请输入有效 IP') from None
        if ip.version!=(4 if kind=='A' else 6) or getattr(ip,'scope_id',None): raise core.SyncError('IP 与记录类型不匹配')
        content=str(ip)
    elif kind=='CNAME': content=hostname(content)
    if type(proxied) is not bool or (proxied and kind=='TXT'): raise core.SyncError('该类型不支持代理')
    if type(ttl) is not int or (ttl!=1 and not 60<=ttl<=86400): raise core.SyncError('TTL 须为1（自动）或60~86400秒')
    out={'name':name,'type':kind,'content':content,'ttl':1 if proxied else ttl}
    if kind!='TXT': out['proxied']=proxied
    if comment is not None: out['comment']=validate_comment(comment)
    return out


def delay_signature(task):
    return core.digest(json.dumps({k:v for k,v in task.items() if not k.startswith('ui_')},sort_keys=True,ensure_ascii=False).encode())


def inspect_columns(raw,task):
    """Return actual headers and unique values of requested country column."""
    start=task.get('start_row',2)
    if type(start) is not int or not 2<=start<=1000000: raise core.SyncError('起始行无效')
    idx=None; header_error=None
    cols=[]; values=set(); count=0
    spec={**task,'start_row':start-1,'sheet':task.get('sheet',0),'csv_encoding':task.get('csv_encoding','utf-8-sig'),'csv_delimiter':task.get('csv_delimiter',',')}
    for n,row in enumerate(core.iter_rows(raw,spec,None)):
        if n==0:
            cols=[core.clean_cell(v) for v in row]
            try:idx=core.resolve_column(task.get('country_column','J'),cols,'国家列')
            except core.SyncError as exc:header_error=str(exc)
            continue
        count+=1
        if idx is not None and idx<len(row):
            val=core.clean_cell(row[idx]);
            if val and len(val)<=200: values.add(val)
        if len(row)>len(cols): cols.extend(['']*(len(row)-len(cols)))
        if len(cols)>16384: raise core.SyncError('表格列数超限')
        if len(values)>5000: raise core.SyncError('国家列不同值过多，请核对所选列')
    if not cols: raise core.SyncError('表格没有表头')
    return {'headers':cols,'countries':sorted(values),'rows':count,'header_error':header_error}


def canonical_value(kind,value):
    if kind in ('A','AAAA'):
        try: return str(ipaddress.ip_address(value))
        except (ValueError,TypeError): pass
    return value


EDITABLE_GROUP_TYPES = ('A', 'AAAA', 'CNAME', 'TXT')


def edit_group_plan(cf, zone, domain, group, rows, draft):
    """Validate a complete staged RRset edit, preserving unchanged records."""
    require_snapshot(group, rows)
    if group['type'] not in EDITABLE_GROUP_TYPES or not isinstance(draft, dict):
        raise core.SyncError('仅支持编辑 A、AAAA、CNAME、TXT 记录组')
    if draft.get('zone_id') != zone:
        raise core.SyncError('不支持跨托管域名迁移记录组')
    name = hostname(draft.get('name'))
    kind = draft.get('type')
    if kind not in EDITABLE_GROUP_TYPES:
        raise core.SyncError('记录类型不支持')
    if name != domain and not name.endswith('.' + domain):
        raise core.SyncError('记录名称不属于当前托管域名')
    wanted = draft.get('records')
    if not isinstance(wanted, list) or not 1 <= len(wanted) <= 200:
        raise core.SyncError('请保留至少一条记录（全部删除请使用删除记录组），最多200条')
    if kind == 'CNAME' and len(wanted) != 1:
        raise core.SyncError('CNAME 记录组仅允许一个记录值')
    old_name = str(group['name']).rstrip('.').lower()
    old_kind = group['type']
    identity_changed = (name, kind) != (old_name, old_kind)
    old_by_id = {r['id']: r for r in rows}
    used_ids, used_values = set(), set()
    prepared = []
    for item in wanted:
        if not isinstance(item, dict):
            raise core.SyncError('记录值格式无效')
        rid = item.get('id')
        if rid is not None:
            if not isinstance(rid, str) or rid not in old_by_id or rid in used_ids:
                raise core.SyncError('子记录已不存在或重复，请重新读取')
            used_ids.add(rid)
        body = new_record({'name': name, 'type': kind}, item.get('content'), item.get('proxied'), item.get('ttl', 1), validate_comment(item['comment']) if 'comment' in item else None)
        val = canonical_value(kind, body['content'])
        if val in used_values:
            raise core.SyncError('记录值重复，请删除重复项')
        used_values.add(val)
        old = old_by_id.get(rid)
        if old and old_kind == kind and old.get('proxiable') is False and body.get('proxied'):
            raise core.SyncError('该记录不支持开启代理')
        prepared.append((rid, old, body))
    # Never merge into another existing group implicitly.
    if identity_changed and cf.records(zone, name, kind):
        raise core.SyncError('目标名称和类型的记录组已存在，请使用该记录组编辑')
    plan = {'deletes': [], 'patches': [], 'posts': []}
    deleted = set(old_by_id) - used_ids
    # Changing type requires recreating records. Also recreate value swaps within
    # an unchanged group so the API never sees a transient duplicate.
    recreate = set()
    for rid, old, body in prepared:
        if not old:
            continue
        if old_kind != kind:
            recreate.add(rid)
        elif not identity_changed:
            target = canonical_value(kind, body['content'])
            if target != canonical_value(kind, old['content']) and any(
                other_id != rid and other_id in used_ids and canonical_value(kind, other['content']) == target
                for other_id, other in old_by_id.items()
            ):
                recreate.add(rid)
    # If a retained row is to reuse a value released by a patch, recreate it
    # as well; posts run after every patch and delete.
    deleted.update(recreate)
    plan['deletes'] = [{'id': r['id']} for r in rows if r['id'] in deleted]
    for rid, old, body in prepared:
        if not old or rid in recreate:
            if old:
                for k in ('comment', 'tags'):
                    if k not in body and old.get(k) is not None:
                        body[k] = old[k]
                if old_kind == kind:
                    for k in ('settings', 'private_routing'):
                        if old.get(k) is not None:
                            body[k] = old[k]
            plan['posts'].append(body)
        else:
            changes = {k: v for k, v in body.items() if k != 'type' and (
                (canonical_value(kind, old.get(k)) != canonical_value(kind, v)) if k == 'content' else
                (bool(old.get(k)) != v) if k == 'proxied' else (old.get(k) or '') != v if k == 'comment' else old.get(k) != v
            )}
            if changes:
                plan['patches'].append({'id': rid, **changes})
    return {k: v for k, v in plan.items() if v}
