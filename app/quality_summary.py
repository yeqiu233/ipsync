"""Manually refreshed country/IP summaries and guarded country deletion."""
import io
import math
import ipaddress
import json
import re
import unicodedata
import zipfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from contextlib import contextmanager
from openpyxl.utils import range_boundaries
import file_browser
import file_manage
from datetime import date, datetime, timedelta

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
import main as core
import table_sync as tables
import dns_sync as dns
import profiles

DAYS = (1, 3, 7, 15, 30)

def source_entry(cfg, task, manual=False):
    kind = task.get('sync_type', 'github')
    if kind not in ('github','local_table','webdav_table'):
        raise core.SyncError('不支持的汇总来源')
    target = file_browser.directory(task['target'])
    if not target or Path(target).suffix.lower() != ('.txt' if kind=='github' else '.xlsx'):
        raise core.SyncError('请选择 TXT 或 XLSX 文件')
    sheet = task.get('target_sheet', 0)
    if not (type(sheet) is int and sheet >= 0 or isinstance(sheet,str) and sheet.strip()):
        raise core.SyncError('工作表无效')
    service = 'github' if kind=='github' else 'webdav'
    profile = task.get(service+'_profile') or 'default'
    settings = profiles.get(cfg,service,profile)
    identity = [kind,target,sheet]
    if kind == 'webdav_table': identity.extend([profile,settings['url']])
    if kind == 'github': identity.extend([profile,settings.get('owner'),settings.get('repo'),settings.get('branch','main')])
    if manual: identity.append('manual')
    return {'id':core.digest(json.dumps(identity,ensure_ascii=False).encode()),'name':task['name'],
            'target':task['target'],'kind':kind,'sheet':sheet,'profile':profile,'manual':manual,'task':task}


def sources(cfg, cache=None):
    result=[]
    for task in cfg['tasks']:
        if not tables.is_table(task) and Path(task['target']).suffix.lower()!='.txt': continue
        result.append(source_entry(cfg,task))
    for task in (cache or {}).get('manual_sources',[]):
        try: result.append(source_entry(cfg,task,True))
        except (core.SyncError,KeyError,TypeError): continue
    return result


def manual_task(obj,cfg):
    kind=obj.get('kind');target=file_browser.directory(obj.get('target',''))
    name=core.clean_cell(obj.get('name')) or target.rsplit('/',1)[-1]
    if not name or len(name)>120: raise core.SyncError('来源名称不能为空或超过120字符')
    task={'name':name,'sync_type':kind,'target':target,'target_sheet':obj.get('sheet',0)}
    if kind=='github': task['github_profile']=obj.get('profile','default')
    if kind=='webdav_table': task['webdav_profile']=obj.get('profile','default');task['target']='/'+target
    source_entry(cfg,task,True)
    return task


def read_target(entry, cfg, data):
    task = entry['task']
    if entry['kind']=='github':
        gh=core.GitHub(profiles.get(cfg,'github',entry['profile']))
        try: return gh.read(file_browser.directory(entry['target']))[0]
        finally: gh.session.close()
    settings = profiles.get(cfg, 'webdav', task.get('webdav_profile', 'default'))
    if entry['kind'] == 'local_table':
        return tables.local_read(tables.local_path(data, task), {}, core.webdav_download_limit(settings))
    dav = core.WebDAV(settings,data)
    try:
        raw, _ = tables.target_read(dav, dict(task, create_if_missing=False))
        return raw
    finally:
        dav.session.close()

def normalize_header(value):
    return re.sub(r'[\s/\\_\-()（）]+', '', unicodedata.normalize('NFKC', core.clean_cell(value))).casefold()


TABLE_ROLES = ('date', 'ip', 'country', 'region', 'latency', 'speed')
TABLE_HEADERS = {
    'date': {'日期','同步日期','date'},
    'ip': {'ip','ip地址','ipaddress'},
    'country': {'国家地区','国家','国家或地区','country','countryregion','countryname','countryorregion'},
    'region': {'地区码','地区代码','地区代号','区域码','区域代码','regioncode','colo','colocode','pop','popcode','airportcode','iata','机场代码','机场三字码','城市代码','数据中心代码'},
    'latency': {'tcp延迟ms','tcp延迟','延迟ms','延迟','latencyms','latency','delayms','delay'},
    'speed': {'平均速率mbs','平均速度mbs','平均速率','平均速度','averagespeed','averagespeedmbs','avgspeed','avgspeedmbs'},
}


def validate_table_layout(layout):
    if not isinstance(layout,dict): raise core.SyncError('请设置表格字段')
    sheet=layout.get('sheet'); header=layout.get('header_row'); start=layout.get('start_row')
    if not (isinstance(sheet,str) and sheet.strip() and len(sheet)<=31 or type(sheet) is int and sheet>=0):
        raise core.SyncError('工作表无效')
    if type(header) is not int or type(start) is not int or not 1<=header<start<=1048576:
        raise core.SyncError('表头行必须从1开始，数据起始行必须大于表头行')
    columns={}; headers={}; expected=layout.get('headers')
    if not isinstance(expected,dict): raise core.SyncError('请先读取表格样本')
    for role in TABLE_ROLES:
        col=layout.get(role)
        if role in ('region','latency','speed') and not col:
            columns[role]=None;continue
        col=get_column_letter(core.col_index(col,role)+1)
        if col in columns.values(): raise core.SyncError('各字段必须选择不同的列')
        value=expected.get(role)
        if not isinstance(value,str): raise core.SyncError('缺少字段表头，请重新读取样本')
        if value.startswith('表头:'): core.validate_column_selector(value,role)
        columns[role]=col;headers[role]=value
    return dict(sheet=sheet,header_row=header,start_row=start,headers=headers,**columns)


def open_summary_book(raw):
    try:
        return load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception:
        raise core.SyncError('汇总目标不是可读取的 XLSX 文件') from None


def suggested_columns(header):
    result={}
    for role,aliases in TABLE_HEADERS.items():
        hits=[get_column_letter(i+1) for i,v in enumerate(header) if normalize_header(v) in aliases]
        result[role]=hits[0] if len(hits)==1 else None
    return result


def resolve_table_layout(ws, layout=None):
    ws.reset_dimensions()
    header_row=layout['header_row'] if layout else 1
    header=next(ws.iter_rows(min_row=header_row,max_row=header_row,values_only=True),())
    if layout:
        layout=validate_table_layout(layout)
        for role,col in ((k,layout[k]) for k in TABLE_ROLES if layout[k]):
            expected=layout['headers'][role]
            if expected:
                names=core.header_aliases(expected) or [expected]
                try: index=core.resolve_header_names(names,header,role)
                except core.SyncError as exc:
                    raise core.SyncError('表格模板已变化：'+str(exc)+'，请重新设置表格字段') from None
                layout[role]=get_column_letter(index+1)
            else:
                # Old unnamed-column mappings have no identity; retain their strict positional check.
                index=core.col_index(col,role)
                if index>=len(header) or core.clean_cell(header[index]):
                    raise core.SyncError('表格模板已变化：'+col+' 列表头不一致，请重新设置表格字段')
        chosen=[layout[k] for k in TABLE_ROLES if layout[k]]
        if len(set(chosen))!=len(chosen):raise core.SyncError('各字段必须选择不同的列')
        return {**layout,'sheet':ws.title}
    cols={}
    for role,aliases in TABLE_HEADERS.items():
        hits=[get_column_letter(i+1) for i,v in enumerate(header) if normalize_header(v) in aliases]
        if len(hits)>1:
            if role=='region':
                cols[role]=None
                continue
            raise core.SyncError('列名重复：'+role+' 匹配多个表头，请设置表格字段')
        if not hits and role in ('date','ip','country'):
            raise core.SyncError('列名缺失：无法识别 '+role+' 表头，请设置表格字段')
        cols[role]=hits[0] if hits else None
    return dict(sheet=ws.title,header_row=1,start_row=2,headers={k:core.clean_cell(header[core.col_index(v,k)]) for k,v in cols.items() if v},**cols)


def table_sample(raw, sheet, header_row=1, start_row=2):
    if type(header_row) is not int or type(start_row) is not int or not 1<=header_row<start_row<=1048576:
        raise core.SyncError('数据起始行必须大于表头行')
    wb=open_summary_book(raw)
    try:
        try: selected=core.pick_sheet(wb.sheetnames,sheet)
        except core.SyncError: return {'sheets':wb.sheetnames,'missing_sheet':True}
        ws=wb[selected];ws.reset_dimensions()
        header=next(ws.iter_rows(min_row=header_row,max_row=header_row,values_only=True),())
        rows=[]
        for n,row in enumerate(ws.iter_rows(min_row=start_row,max_row=min(start_row+99,1048576),values_only=True),start_row):
            if any(v is not None and v!='' for v in row):
                rows.append((n,row))
                if len(rows)==8:break
        width=min(256,max([len(header)]+[len(row) for _,row in rows]))
        if not width: raise core.SyncError('工作表没有可识别的列')
        return {'sheets':wb.sheetnames,'sheet':ws.title,'header_row':header_row,'start_row':start_row,
                'columns':[{'column':get_column_letter(i+1),'header':cell_at(header,i)} for i in range(width)],
                'rows':[{'row':n,'values':[cell_at(row,i) for i in range(width)],'clean':[{
                    'country':clean_country(cell_at(row,i)),'region':clean_region_code(cell_at(row,i)),'latency':clean_measurement(cell_at(row,i),'latency'),
                    'speed':clean_measurement(cell_at(row,i),'speed'),'ip':valid_ip(cell_at(row,i)),
                    'date':day.isoformat() if (day:=dns.as_date(row[i] if i<len(row) else None)) else None
                    } for i in range(width)]} for n,row in rows],
                'suggested':suggested_columns(header[:width]),'truncated':len(header)>width or any(len(r)>width for _,r in rows)}
    finally: wb.close()


def check_table_layout(raw, layout):
    layout=validate_table_layout(layout);wb=open_summary_book(raw)
    try:return resolve_table_layout(wb[core.pick_sheet(wb.sheetnames,layout['sheet'])],layout)
    finally:wb.close()


def summarize(raw, sheet, days, today=None, details=False, layout=None):
    if days is not None and (type(days) is not int or days not in DAYS):
        raise core.SyncError('请选择 1、3、7、15、30 天或全部数据')
    today = today or date.today()
    first = today - timedelta(days=days - 1) if days is not None else None
    wb=open_summary_book(raw)
    try:
        ws = wb[core.pick_sheet(wb.sheetnames, layout['sheet'] if layout else sheet)]
        resolved=resolve_table_layout(ws,layout)
        indices={k:core.col_index(resolved[k],k) if resolved[k] else None for k in TABLE_ROLES}
        col,ipcol,daycol,regioncol,latency,speed=(indices[k] for k in ('country','ip','date','region','latency','speed'))
        latest = {}
        all_counts = Counter()
        bad_date = bad_ip = 0
        for row in ws.iter_rows(min_row=resolved['start_row'],values_only=True):
            if not cell_at(row,ipcol): continue
            country = clean_country(cell_at(row,col))
            ip = valid_ip(cell_at(row,ipcol))
            if ip: all_counts[country] += 1
            day = dns.as_date(row[daycol] if daycol<len(row) else None)
            if day is None:
                bad_date += 1
                if days is not None: continue
            elif days is not None and not first <= day <= today:
                continue
            if ip is None:
                bad_ip += 1
                continue
            candidate = (day, country, clean_region_code(cell_at(row,regioncol)),
                         cell_at(row,latency), cell_at(row,speed))
            previous = latest.get(ip)
            if days is None:
                # Full-file mode includes rows with missing dates. Prefer the
                # newest valid date; when neither row has a date, later file
                # order wins so the result remains deterministic.
                if previous is None or (day is not None and (previous[0] is None or day >= previous[0])) or (day is None and previous[0] is None):
                    latest[ip] = candidate
            elif previous is None or day >= previous[0]:
                latest[ip] = candidate
        counts = Counter(x[1] for x in latest.values())
        unknown = counts.pop('', 0)
        countries = [{'name': name, 'count': count} for name, count in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
        if unknown: countries.append({'name': '未填写国家/地区', 'count': unknown, 'unknown': True})
        result = {'days': days, 'from': first.isoformat() if first else None,
                'to': today.isoformat() if days is not None else None,
                'total': len(latest), 'country_count': len(counts), 'unknown': unknown,
                'countries': countries, 'bad_dates': bad_date, 'bad_ips': bad_ip,
                'country_column': get_column_letter(col + 1), 'region_column': resolved['region'],
                'sheet_name': ws.title}
        if details: result.update(detail_rows=detail_rows(latest), all_counts=dict(all_counts), version=core.digest(raw),table_layout=resolved)
        return result
    finally: wb.close()


def valid_ip(value):
    try:
        ip=ipaddress.ip_address(core.clean_cell(value))
        if getattr(ip,'scope_id',None) or ip.is_unspecified: return None
        return str(ip)
    except ValueError: return None


def cell_at(row,index):
    return core.clean_cell(row[index]) if index is not None and index<len(row) else ''


# Presentation only: never use cleaned measurements to decide which source
# rows count or may be deleted. A field can have a configured label, unit and
# decorative punctuation, but must contain one unambiguous nonnegative value.
_METRIC_EDGE = " \t|#;,:/\\_~·•—–-=+()[]{}<>\"'，；：、。｜【】《》"
_METRIC_LABELS = {
    'latency': r'(?:TCP\s*)?(?:延迟|时延|latency|delay|ping)(?:\s*\(\s*ms\s*\))?',
    'speed': r'(?:平均\s*)?(?:速率|速度|网速|下载速度|average\s*speed|avg\s*speed|speed|rate)(?:\s*\(\s*(?:MB/S|Mbps)\s*\))?',
}
_METRIC_UNITS = {
    'latency': r'(?:ms|msec|milliseconds?|毫秒|μs|us|微秒|s|sec|seconds?|秒)',
    'speed': r'(?:[KMGT]?[bB](?:\s*/\s*s|ps)|[KMGT]i[Bb](?:\s*/\s*s|ps)|字节/秒|千字节/秒|兆字节/秒|比特/秒|兆比特/秒)',
}


def clean_measurement(value, kind):
    text=unicodedata.normalize('NFKC',core.clean_cell(value))
    # Do not strip signs or decimal punctuation from the numeric value.
    edges=_METRIC_EDGE.replace('-', '').replace('+', '')
    text=text.strip(edges).rstrip(_METRIC_EDGE)
    text=re.sub(r'^'+_METRIC_LABELS[kind]+r'(?=\s|[：:=|#]|[-+0-9.]|$)', '', text, count=1, flags=re.IGNORECASE).strip(edges)
    # A dash used as a separator after an explicit label is ambiguous with a
    # negative number: do not silently turn negatives into positive values.
    m=re.fullmatch(r'([+]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)(?:\s*('+_METRIC_UNITS[kind]+r'))?',text,flags=re.IGNORECASE)
    if not m: return ''
    try:
        number=Decimal(m[1])
        if not number.is_finite() or number<0: return ''
    except InvalidOperation: return ''
    return m[1].lstrip('+')+(re.sub(r'\s+','',m[2]) if m[2] else '')


def clean_detail_row(row):
    return {'ip':row['ip'],'region_code':clean_region_code(row.get('region_code')),
            'latency':clean_measurement(row.get('latency'),'latency'),
            'speed':clean_measurement(row.get('speed'),'speed')}


def detail_rows(latest):
    result={}
    for ip,(_,country,region_code,latency,speed) in latest.items():
        result.setdefault(country,[]).append(clean_detail_row({
            'ip':ip,'region_code':region_code,'latency':latency,'speed':speed}))
    return result


def rule_parts(rule):
    """Literal template, not executable regex. Only known placeholders are allowed."""
    if not isinstance(rule,str) or not rule.strip() or len(rule)>1024 or any(c in rule for c in '\r\n\x00'):
        raise core.SyncError('请输入单行提取模板（最多1024字符）')
    pieces=re.split(r'\{(ip|country|latency|speed|ignore)\}',rule.strip())
    names=pieces[1::2];literals=pieces[::2]
    if (not names or names[0]!='ip' or literals[0] or len(names)>20 or
        any(names.count(k)!=1 for k in ('ip','country','latency','speed')) or
        any(not v for v in literals[1:-1]) or any('{' in v or '}' in v for v in literals)):
        raise core.SyncError('模板须以 {ip} 开头，国家、延迟、速度各出现一次，占位符之间须有分隔文字')
    return names,literals


def literal_pattern(text):
    return ''.join(r'\s+' if part.isspace() else re.escape(part) for part in re.findall(r'\s+|\S+',text))


def parse_rule_line(line,rule):
    names,literals=rule_parts(rule)
    line=line.strip()
    if not line or len(line)>8192: return None
    values={};pos=0
    # Consume each literal boundary once, from left to right. Never execute
    # a user-supplied regex or guess a missing separator.
    for i,name in enumerate(names):
        boundary=literals[i+1]
        if i==len(names)-1:
            if boundary:
                match=re.search(literal_pattern(boundary)+r'\Z',line[pos:])
                if not match: return None
                value=line[pos:pos+match.start()];pos=len(line)
            else: value=line[pos:];pos=len(line)
        else:
            match=re.search(literal_pattern(boundary),line[pos:])
            if not match: return None
            value=line[pos:pos+match.start()];pos+=match.end()
        value=value.strip()
        if not value: return None
        if name!='ignore': values[name]=value
    ip=valid_ip(values['ip']);country=clean_country(values['country'])
    latency=clean_measurement(values['latency'],'latency');speed=clean_measurement(values['speed'],'speed')
    if not ip or not country or not any(c.isalpha() for c in country) or not latency or not speed: return None
    return ip,country,latency,speed


def rule_preview(lines,rule):
    rule_parts(rule)
    if not isinstance(lines,list) or len(lines)>12 or any(not isinstance(line,str) or len(line)>8192 for line in lines):
        raise core.SyncError('样本无效或超出长度限制')
    return {'rows':[dict(zip(('ip','country','latency','speed'),row)) if (row:=parse_rule_line(line,rule)) else None for line in lines]}


def validate_layout(obj):
    if not isinstance(obj,dict): raise core.SyncError('请先配置 TXT 字段位置')
    if obj.get('mode')=='template':
        rule=obj.get('rule');rule_parts(rule)
        order=obj.get('order',['country','latency','speed'])
        if not isinstance(order,list) or len(order)!=3 or sorted(str(v) for v in order)!=['country','latency','speed']: raise core.SyncError('字段展示顺序无效')
        return {'mode':'template','rule':rule.strip(),'order':order}
    sep=obj.get('separator',' ')
    if not isinstance(sep,str) or len(sep)>20 or any(c in sep for c in '\r\n\x00'): raise core.SyncError('分隔符无效')
    if not sep: raise core.SyncError('无分隔符 TXT 无法安全识别字段')
    count=obj.get('count',4)
    fields=[obj.get(k) for k in ('country','latency','speed')]
    if type(count) is not int or not 4<=count<=100 or any(type(v) is not int or not 2<=v<=count for v in fields) or len(set(fields))!=3:
        raise core.SyncError('字段总数（含 IP）及国家、延迟、速度位置必须有效且不重复')
    result={'separator':sep,'count':count,**dict(zip(('country','latency','speed'),fields))}
    if 'field_order' in obj:
        order=obj['field_order']
        if not isinstance(order,list) or len(order)!=count-1 or any(type(v) is not int for v in order) or sorted(order)!=list(range(2,count+1)): raise core.SyncError('字段展示顺序无效')
        result['field_order']=order
    return result


def text_lines(raw):
    try: return raw.decode('utf-8-sig').splitlines()
    except UnicodeDecodeError: raise core.SyncError('GitHub TXT 必须是 UTF-8 编码') from None


def clean_country(value):
    """Remove decorative edge characters, not internal country-name punctuation."""
    text=unicodedata.normalize('NFKC',core.clean_cell(value)).strip(_METRIC_EDGE)
    text=re.sub(r'^(?:国家(?:/地区)?|地区|country|region)\s*[:=]\s*', '', text, count=1, flags=re.IGNORECASE)
    return text.strip(_METRIC_EDGE)


def clean_region_code(value):
    """Normalize POP / airport region codes for consistent grouping."""
    return unicodedata.normalize('NFKC',core.clean_cell(value)).strip(_METRIC_EDGE).upper()


def split_text_fields(line, sep):
    """IP first, then configured separator; legacy # is optional.
    A pipe attached to a field is not a delimiter in whitespace mode.
    Return raw tokens for visual mapping, even if fields are missing.
    """
    line=line.strip()
    if not sep or not line: return None
    # Also support ordinary delimiter-separated files whose IP is not followed by space.
    if not sep.isspace():
        left, found, tail=line.partition(sep)
        ip=valid_ip(left.strip().rstrip('#').strip()) if found else None
        if ip:
            tail=tail.strip().lstrip('#').strip()
            return [ip]+[p.strip() for p in tail.split(sep)]
    m=re.match(r'^([^\s#]+)(?:\s+|\s*#\s*)(.*)$',line)
    if not m:
        ip=valid_ip(line)
        return [ip] if ip else None
    ip=valid_ip(m[1]);tail=m[2].strip().lstrip('#').strip()
    if not ip: return None
    if not tail: return [ip]
    return [ip]+([p.strip() for p in tail.split()] if sep.isspace() else [p.strip() for p in tail.split(sep)])


def parse_line(line,layout):
    if layout.get('mode')=='template': return parse_rule_line(line,layout['rule'])
    parts=split_text_fields(line,layout['separator'])
    # A missing field can shift later positions: never guess during deletion.
    if not parts or len(parts)!=layout['count'] or not all(parts): return None
    country=clean_country(parts[layout['country']-1])
    latency,speed=(parts[layout[k]-1] for k in ('latency','speed'))
    if not country or not re.search(r'\d',latency) or not re.search(r'\d',speed) or re.fullmatch(r'[\d.]+',country): return None
    return parts[0],country,latency,speed


def text_sample(raw, separator=' '):
    if not isinstance(separator,str) or not separator or len(separator)>20 or any(c in separator for c in '\r\n\x00'):
        raise core.SyncError('分隔符无效')
    lines=[line for line in text_lines(raw) if line.strip()][:12]
    fields=[split_text_fields(line,separator) for line in lines]
    return {'lines':lines,'fields':fields,'values':[
        [dict(country=clean_country(v),latency=clean_measurement(v,'latency'),speed=clean_measurement(v,'speed')) for v in row] if row else None
        for row in fields]}


def stale_country_snapshot(snapshot):
    # Old snapshots used raw country keys; re-read rather than merge stale
    # deletion counts or silently reinterpret a previously confirmed scope.
    return any(clean_country(k)!=k for k in snapshot.get('all_counts',{}))


def summarize_text(raw,layout,details=True):
    layout=validate_layout(layout);latest={};counts=Counter();bad=0
    for line in text_lines(raw):
        if not line.strip(): continue
        row=parse_line(line,layout)
        if row is None: bad+=1;continue
        ip,country,latency,speed=row;counts[country]+=1
        latest[ip]=(None,country,'',latency,speed)
    grouped=Counter(v[1] for v in latest.values())
    result={'days':None,'from':None,'to':None,'total':len(latest),'country_count':len(grouped),'unknown':0,'bad_dates':0,'bad_ips':0,'unparsed':bad,'sheet_name':'TXT','country_column':('模板' if layout.get('mode')=='template' else str(layout['country'])), 'countries':[{'name':k,'count':v} for k,v in sorted(grouped.items(),key=lambda x:(-x[1],x[0]))]}
    if details: result.update(detail_rows=detail_rows(latest),all_counts=dict(counts),version=core.digest(raw))
    return result


def remove_country(raw,entry,snapshot,country,layout=None):
    if entry['kind']=='github':
        remaining=[];removed=0
        for line in text_lines(raw):
            row=parse_line(line,layout)
            if row and row[1]==country: removed+=1
            elif line.strip(): remaining.append(line)
        text='\n'.join(remaining)+('\n' if remaining else '')
        payload=text.encode('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8')
        return payload,removed
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        core.check_file_memory(sum(i.file_size for i in z.infolist()),multiplier=8)
    wb=load_workbook(io.BytesIO(raw))
    try:
        resolved=snapshot.get('table_layout') or {'sheet':entry['sheet'],'header_row':1,'start_row':2,'ip':'B','country':snapshot['country_column']}
        ws=wb[core.pick_sheet(wb.sheetnames,resolved['sheet'])]
        # Row moves cannot safely preserve arbitrary spreadsheet references.
        if ws.merged_cells.ranges or ws._charts or ws._images or ws.data_validations.dataValidation or any(c.data_type=='f' for sheet in wb for row in sheet.iter_rows() for c in row):
            raise core.SyncError('工作簿含公式或目标表含合并单元格、图表、图片、数据验证，请使用 Excel 手动删除')
        col=core.col_index(resolved['country'],'国家列')+1
        ipcol=core.col_index(resolved['ip'],'IP列')
        header_row=resolved['header_row'];start_row=resolved['start_row']
        width=ws.max_column
        for tab in ws.tables.values():
            x1,y1,x2,y2=range_boundaries(tab.ref)
            if (x1,y1,x2,y2)!=(1,header_row,width,ws.max_row) or start_row!=header_row+1 or tab.totalsRowCount or tab.totalsRowShown:
                raise core.SyncError('目标包含复杂表对象，请使用 Excel 手动删除')
        remove=[];removed=0
        for row in ws.iter_rows(min_row=start_row):
            if valid_ip(row[ipcol].value) and clean_country(row[col-1].value)==country:
                remove.append(row[0].row);removed+=1
            elif not any(c.value is not None and c.value!='' for c in row): remove.append(row[0].row)
        # Delete contiguous blocks in reverse order to preserve remaining row contents/styles.
        if remove:
            start=end=remove[-1]
            for n in reversed(remove[:-1]):
                if n==start-1: start=n
                else: ws.delete_rows(start,end-start+1);start=end=n
            ws.delete_rows(start,end-start+1)
        ref=f'A{header_row}:{get_column_letter(width)}{max(header_row,ws.max_row)}'
        if ws.auto_filter.ref:
            x1,y1,x2,y2=range_boundaries(ws.auto_filter.ref)
            if y1!=header_row: raise core.SyncError('筛选区域与配置表头不一致，请使用 Excel 手动删除')
            ws.auto_filter.ref=f'{get_column_letter(x1)}{y1}:{get_column_letter(x2)}{max(y1,ws.max_row)}'
        for tab in list(ws.tables.values()):
            if ws.max_row<=header_row: del ws.tables[tab.name]
            else:
                tab.ref=ref
                if tab.autoFilter: tab.autoFilter.ref=ref
        out=io.BytesIO();wb.save(out);return out.getvalue(),removed
    finally: wb.close()


@contextmanager
def storage_for(entry,cfg,data):
    kind=entry['kind'];service='local' if kind=='local_table' else 'github' if kind=='github' else 'webdav'
    settings=profiles.get(cfg,'github' if kind=='github' else 'webdav',entry['profile'])
    limit=core.github_file_limit(settings) if service=='github' else core.webdav_download_limit(settings)
    if service=='webdav' and settings.get('_server_id'):
        import server_storage,storage_manager
        with storage_manager.ManagedStorage('server',server_storage.saved(data,settings['_server_id']),data,max_bytes=limit) as storage:yield storage,limit
    else:
        with file_manage.Storage(service,settings,data,max_bytes=limit) as storage: yield storage,limit

def read_cache(path):
    try:
        obj = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(obj, dict) and isinstance(obj.get('snapshots'), dict):
            return obj
    except (OSError, ValueError):
        pass
    return {'snapshots': {}, 'last_source': None}


def state(entries, cache):
    public=[]
    for entry in entries:
        item={k:v for k,v in entry.items() if k!='task'}
        if entry['kind']=='github':
            item['layout']=cache.get('layouts',{}).get(entry['id'])
            task=entry['task']
            if not entry['manual'] and task.get('output_fields'):
                fields=task['output_fields'];cols=[str(f.get('column','')).upper() for f in fields]
                # Standard source layout (A=IP, E=TCP delay, F=average speed, I=country).
                # This is only an editable suggestion; never applied without user confirmation.
                if all(cols.count(k)==1 for k in ('E','F','I')):
                    item['suggested_layout']={'separator':task.get('field_separator',' '),'count':len(fields)+1,'latency':cols.index('E')+2,'speed':cols.index('F')+2,'country':cols.index('I')+2}
        else: item['table_layout']=cache.get('table_layouts',{}).get(entry['id'])
        public.append(item)
    return {'sources': public,'last_source':cache.get('last_source'),
            'snapshots':{e['id']:{**{k:v for k,v in cache['snapshots'][e['id']].items() if k not in ('detail_rows','all_counts')},'needs_country_refresh':stale_country_snapshot(cache['snapshots'][e['id']])} for e in entries if e['id'] in cache['snapshots']}}


def save_cache(path,cache):
    core.atomic_write(path,json.dumps(cache,ensure_ascii=False).encode('utf-8'))


def analyze(entry,raw,days,cache):
    if entry['kind']=='github': result=summarize_text(raw,cache.get('layouts',{}).get(entry['id']))
    else: result=summarize(raw,entry['sheet'],days,details=True,layout=cache.get('table_layouts',{}).get(entry['id']))
    result['updated']=datetime.now().astimezone().isoformat(timespec='microseconds')
    return result


def refresh(entry, cfg, data, days, cache_path, entries):
    if entry['kind']!='github' and days is not None and (type(days) is not int or days not in DAYS): raise core.SyncError('请选择 1、3、7、15、30 天或全部数据')
    cache=read_cache(cache_path)
    if entry['kind']=='github': validate_layout(cache.get('layouts',{}).get(entry['id']))
    raw=read_target(entry,cfg,data)
    result=analyze(entry,raw,days,cache)
    cache['snapshots'][entry['id']]=result;cache['last_source']=entry['id']
    save_cache(cache_path,cache)
    return state(entries,cache)


def country_detail(entry,cache,obj):
    snapshot=cache['snapshots'].get(entry['id'],{})
    if 'detail_rows' not in snapshot: raise core.SyncError('旧统计未保存 IP 明细，请重新点击统计周期读取')
    country=obj.get('country');
    if stale_country_snapshot(snapshot): raise core.SyncError('旧统计含国家连接符，请重新读取后再查看或删除')
    if not isinstance(country,str) or country not in snapshot['detail_rows']: raise core.SyncError('国家不存在于当前统计，请刷新')
    rows=[clean_detail_row(row) for row in snapshot['detail_rows'][country]]
    counts=Counter(row['region_code'] for row in rows if row['region_code'])
    region_counts=[{'code':code,'count':count} for code,count in sorted(counts.items(),key=lambda item:(-item[1],item[0]))]
    return {'rows':rows,'region_counts':region_counts,
            'unassigned_region_count':sum(not row['region_code'] for row in rows),
            'region_column':snapshot.get('region_column'),
            'region_supported':entry['kind']!='github',
            'delete_count':snapshot['all_counts'].get(country,0),
            'version':snapshot['version'],'updated':snapshot['updated']}


def delete_country(entry,cfg,data,cache_path,entries,obj):
    if obj.get('confirm') is not True: raise core.SyncError('请确认删除国家数据')
    cache=read_cache(cache_path);detail=country_detail(entry,cache,obj);snapshot=cache['snapshots'][entry['id']]
    if obj.get('version')!=detail['version'] or obj.get('updated')!=detail['updated']: raise core.SyncError('统计已变化，请重新查看')
    path=file_browser.directory(entry['target']);layout=cache.get('layouts',{}).get(entry['id'])
    with storage_for(entry,cfg,data) as (storage,limit):
        raw,version=storage.read(path)
        if core.digest(raw)!=detail['version']: raise core.SyncError('目标文件已变化，请重新读取统计后再删除')
        payload,removed=remove_country(raw,entry,snapshot,obj['country'],layout)
        if not removed or removed!=detail['delete_count']: raise core.SyncError('删除范围与统计不一致，请重新读取')
        if len(payload)>limit: raise core.SyncError('文件超过大小上限')
        result=analyze(entry,payload,snapshot['days'],cache)
        if storage.read(path)!=(raw,version): raise core.SyncError('目标文件已变化，请重新读取')
        storage.apply(path,payload,version)
        actual,_=storage.read(path)
        if actual!=payload: raise core.SyncError('删除后校验失败，请重新读取确认')
        cache['snapshots'][entry['id']]=result;cache['last_source']=entry['id'];save_cache(cache_path,cache)
    return {**state(entries,cache),'removed':removed}


# Read-only table picker for the link tool; never mutates summary snapshots.
def link_metric(value, kind):
    cleaned=clean_measurement(value,kind)
    m=re.fullmatch(r'([+]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)(.*)',cleaned)
    if not m: return None
    num=Decimal(m[1]);unit=m[2]
    if kind=='latency':
        factors={'':1,'ms':1,'msec':1,'millisecond':1,'milliseconds':1,'毫秒':1,'us':Decimal('0.001'),'μs':Decimal('0.001'),'微秒':Decimal('0.001'),'s':1000,'sec':1000,'second':1000,'seconds':1000,'秒':1000}
        factor=factors.get(unit.lower())
    else:
        if not unit: factor=1
        elif unit in ('字节/秒','千字节/秒','兆字节/秒','比特/秒','兆比特/秒'):
            factor={'字节/秒':Decimal('0.000001'),'千字节/秒':Decimal('0.001'),'兆字节/秒':1,'比特/秒':Decimal('0.000000125'),'兆比特/秒':Decimal('0.125')}[unit]
        else:
            u=re.fullmatch(r'([KMGT]?)(i?)([bB])(?:/[sS]|[pP][sS])',unit,re.I)
            if not u: return None
            power={'':0,'K':1,'M':2,'G':3,'T':4}[u[1].upper()]
            factor=Decimal((1024 if u[2] else 1000)**power)/1000000/(8 if u[3]=='b' else 1)
    if factor is None: return None
    try:
        val=float(num*factor)
        return val if math.isfinite(val) else None
    except (OverflowError,InvalidOperation): return None


def link_table_rows(raw,sheet,layout=None):
    wb=open_summary_book(raw)
    try:
        ws=wb[core.pick_sheet(wb.sheetnames,layout['sheet'] if layout else sheet)]
        if layout: resolved=resolve_table_layout(ws,layout)
        else:
            ws.reset_dimensions()
            header=next(ws.iter_rows(min_row=1,max_row=1,values_only=True),())
            cols=suggested_columns(header)
            if not cols['ip']: raise core.SyncError('无法识别唯一 IP 列，请先在优选汇总中设置表格字段')
            resolved=dict(cols,start_row=2)
        indices={k:core.col_index(resolved[k],k) if resolved[k] else None for k in TABLE_ROLES}
        rows=[];invalid=0
        for row in ws.iter_rows(min_row=resolved['start_row'],values_only=True):
            ip_raw=cell_at(row,indices['ip'])
            if not ip_raw: continue
            ip=valid_ip(ip_raw)
            if not ip: invalid+=1;continue
            if len(rows)>=50000: raise core.SyncError('表格有效记录超过50000行，请缩小源表范围')
            di=indices['date'];day=dns.as_date(row[di]) if di is not None and di<len(row) else None
            latency=cell_at(row,indices['latency']);speed=cell_at(row,indices['speed'])
            rows.append(dict(ip=ip,country=clean_country(cell_at(row,indices['country'])),region_code=clean_region_code(cell_at(row,indices['region'])),date=day.isoformat() if day else '',latency=clean_measurement(latency,'latency'),speed=clean_measurement(speed,'speed'),latency_ms=link_metric(latency,'latency'),speed_mbs=link_metric(speed,'speed')))
        return dict(rows=rows,invalid=invalid,sheet=ws.title,today=date.today().isoformat(),columns={k:resolved[k] for k in TABLE_ROLES})
    finally: wb.close()
