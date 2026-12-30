"""WebDAV XLSX aggregation. No new runtime dependencies."""
import csv
import os
import json
import io
import re
from copy import copy
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.worksheet.table import TableColumn

import main as core


def is_table(task):
    return task.get('sync_type', 'github') in ('webdav_table', 'local_table')


def normalized_path(path):
    return path.strip('/')


def validate(task, dav):
    target = task['target']
    if task.get('sync_type') == 'local_table':
        validate_local_name(target)
    else:
        import profiles
        profiles.webdav_path(dav,target)
        if '\\' in target or Path(target).suffix.lower() != '.xlsx':
            raise core.SyncError('WebDAV 汇总目标必须是 .xlsx 文件路径')
        source=task['source']
        if dav.get('_server_id') and source.startswith('server://'+dav['_server_id']+'/'):
            import server_storage
            _,source=server_storage.parse_reference(source)
        left,right=normalized_path(source),normalized_path(target)
        if dav.get('_server_protocol')=='smb':left,right=left.casefold(),right.casefold()
        if left==right:
            raise core.SyncError('源文件与汇总目标不能是同一个文件')
    if task.get('table_mode', 'all') not in ('all', 'custom'):
        raise core.SyncError('表格输出模式必须为 all 或 custom')
    selector = task.get('target_sheet', 0)
    if not (type(selector) is int and selector >= 0 or isinstance(selector, str) and selector.strip()):
        raise core.SyncError('目标工作表必须为非负序号或工作表名称')
    if 'allow_unsafe_put' in task and type(task['allow_unsafe_put']) is not bool:
        raise core.SyncError('allow_unsafe_put 必须为布尔值')
    if task.get('keep', 'last') != 'last':
        raise core.SyncError('汇总表格仅支持保留最后一条 IP 记录')
    ip_column = core.validate_column_selector(task.get('ip_column','A'),'IP 列')
    if task.get('table_mode', 'all') == 'custom' and isinstance(task.get('output_fields'),list) and any(isinstance(f,dict) and core.validate_column_selector(f.get('column'),'输出字段') == ip_column for f in task['output_fields']):
        raise core.SyncError('指定的 IP 列会自动输出，无需在自定义列中重复添加')


def cell_value(value, csv_source=False):
    # Keep original strings, but make unambiguous CSV numeric cells usable in Excel.
    if value is None or value == '':
        return None
    if csv_source and isinstance(value, str):
        s = value.strip()
        if re.fullmatch(r'[+-]?(?:0|[1-9]\d*)(?:\.\d+)?', s) and len(s.replace('.','').lstrip('+-')) <= 15:
            return float(s) if '.' in s else int(s)
    return value


def project_row(row, task, rownum, preview=False):
    ip_index = core.col_index(task.get('ip_column', 'A'), 'IP 列')
    ip = core.clean_cell(row[ip_index] if ip_index < len(row) else None)
    if not ip:
        return None
    if task.get('table_mode','all') == 'all':
        csv_source = Path(task['source']).suffix.lower() == '.csv'
        return [ip] + [cell_value(v, csv_source) for j,v in enumerate(row) if j != ip_index]
    values = [ip]
    for idx, spec in core.output_spec(task)[0]:
        value = row[idx] if idx < len(row) else None
        if not core.clean_cell(value):
            values.append(None)
            continue
        prefix, suffix = spec.get('prefix',''), spec.get('suffix','')
        if 'decimals' in spec:
            try:
                s = core.format_speed(value, spec['decimals'], suffix)
            except core.SyncError as exc:
                raise core.SyncError(f'第 {rownum} 行 {spec["column"]} 列: {exc}') from None
            if prefix or suffix:
                values.append(prefix + s)
            else:
                values.append(float(s) if spec['decimals'] else int(s))
        elif prefix or suffix:
            values.append(prefix + core.clean_cell(value) + suffix)
        else:
            values.append(cell_value(value, Path(task['source']).suffix.lower() == '.csv'))
    return values


def extract_batch(raw, task):
    original = task
    start = task['start_row']
    if core.uses_header_selectors(task):
        task=core.resolve_task_columns(task,core.read_source_header(raw,task))
    first = max(1, start - 1)
    header, rows = [], []
    width = 1
    for i, row in enumerate(core.iter_rows(raw, dict(task,start_row=first), None), first):
        # Ignore empty formatted trailing cells; retain header width and data width.
        row = list(row)
        while row and row[-1] in (None,''):
            row.pop()
        if i < start:
            header = row
            width = max(width,len(row))
            continue
        projected = project_row(row, task, i)
        if projected is not None:
            rows.append(projected)
            width = max(width,len(row))
    ip_index = core.col_index(task.get('ip_column', 'A'), 'IP 列')
    if task.get('table_mode','all') == 'all':
        cols = [ip_index] + [i for i in range(max(width, ip_index+1)) if i != ip_index]
    else:
        cols = [ip_index] + [i for i,_ in core.output_spec(task)[0]]
    labels = [core.clean_cell(header[i] if i < len(header) else None) or ('IP 地址' if i == ip_index else get_column_letter(i+1)) for i in cols]
    selectors = [original.get('ip_column','A')]
    if task.get('table_mode','all')=='custom':
        selectors += [f['column'] for f in core.task_fields(original)]
    for i,selector in enumerate(selectors):
        names=core.header_aliases(selector)
        if names: labels[i]=names[0]  # date column is prepended after source labels are resolved
    labels = ['日期'] + labels
    if len(labels)>16384:
        raise core.SyncError('源列数加日期列后超过 XLSX 列数限制')
    rows = [r + [None]*(len(labels)-1-len(r)) for r in rows]
    return labels, rows


def key_for(value):
    # Match GitHub IPv4/IPv6 canonicalization, but only inspect the IP cell.
    return core.ip_key(core.clean_cell(value))


def display_values(row, task=None):
    values = list(row)
    if task and task.get('table_mode','all') == 'custom':
        for j, spec in enumerate(core.task_fields(task),1):
            if j<len(values) and values[j] is not None and 'decimals' in spec and not spec.get('prefix') and not spec.get('suffix'):
                values[j] = core.format_speed(values[j], spec['decimals'], '')
    return values


DATE_FORMAT = 'yyyy"/"mm"/"dd'

def date_text(day):
    return day.strftime("%Y/%m/%d")

def normalize_date(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", value):
        try:
            return datetime.strptime(value.replace("-", "/"), "%Y/%m/%d").date()
        except ValueError:
            pass
    return value

def text_preview(rows, day=None, task=None):
    day = day or date.today()
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, delimiter='\t', lineterminator='\n')
    for row in rows:
        writer.writerow([date_text(day), *display_values(row,task)])
    return stream.getvalue()


class TargetLocked(core.SyncError):
    """Retryable WebDAV lock conflict; never authorizes bypassing another lock."""


class PutLocked(TargetLocked):
    """A PUT was rejected before verification; safe to attempt lock acquisition."""


def target_read(dav, task):
    if dav.cfg.get('_server_id'):
        import server_storage
        with dav.remote() as remote:
            return remote.read(server_storage.webdav_path(task['target']),core.webdav_download_limit(dav.cfg),missing=task.get('create_if_missing',False))
    url = core.source_url(dav.cfg['url'], task['target'])
    limit = core.webdav_download_limit(dav.cfg)
    with dav.session.get(url, timeout=dav.cfg['timeout'], verify=dav.cfg['verify_ssl'], stream=True, allow_redirects=False,
                         headers={"Accept-Encoding":"identity", "Cache-Control":"no-cache, no-store", "Pragma":"no-cache"}) as r:
        if r.status_code == 404 and task.get('create_if_missing',False):
            return None, None
        if r.status_code == 423:
            raise TargetLocked('WebDAV HTTP 423：汇总目标暂时无法读取（文件或目录被锁定），将自动重试')
        if r.status_code != 200:
            raise core.SyncError(f'WebDAV 汇总目标读取失败 HTTP {r.status_code}，请检查路径及权限')
        chunks = bytearray()
        for chunk in r.iter_content(65536):
            chunks.extend(chunk)
            if len(chunks)>limit:
                raise core.SyncError('汇总表格超过下载大小上限')
        etag = r.headers.get('ETag')
        return bytes(chunks), etag


def open_target(raw, task, labels=None):
    selector = task.get('target_sheet',0)
    if raw is None:
        wb = Workbook()
        ws = wb.active
        if isinstance(selector,str):
            ws.title = selector
        elif selector != 0:
            raise core.SyncError('新建汇总文件时请选择第一张工作表（网页编号 1）或填写工作表名称')
        if labels:
            for col,label in enumerate(labels,1):
                c = ws.cell(1,col); c.value = label; c.data_type = 's'
                c.font = Font(bold=True,color='FFFFFF')
                c.fill = PatternFill('solid',fgColor='315D9E')
                ws.column_dimensions[get_column_letter(col)].width = min(32,max(13,len(label)*2+2))
            ws.freeze_panes='C2'
        return wb,ws
    try:
        wb = load_workbook(io.BytesIO(raw))
    except Exception:
        raise core.SyncError('目标文件不是可读取的 XLSX 工作簿，未执行覆盖') from None
    try:
        return wb, wb[core.pick_sheet(wb.sheetnames,selector)]
    except Exception:
        wb.close()
        raise


def target_ips(dav, task, data_dir=None):
    if task.get('sync_type') == 'local_table':
        raw = local_read(local_path(data_dir,task),task,core.webdav_download_limit(dav.cfg))
    else:
        raw,_ = target_read(dav,task)
    if raw is None: return set()
    wb,ws = open_target(raw,task)
    try:
        return {k for (v,) in ws.iter_rows(min_row=2,min_col=2,max_col=2,values_only=True) if (k:=key_for(v)) is not None}
    finally:
        wb.close()


def snapshot_row(row):
    return [(c.value, copy(c._style), c.data_type, copy(c.comment), copy(c.hyperlink)) for c in row]


def align_headers(existing, incoming):
    """Keep the target schema stable; map incoming data by header, never by position."""
    if len(existing) < 2 or len(incoming) < 2 or existing[:2] != incoming[:2] or existing[0] != '日期' or not existing[1]:
        raise core.SyncError('目标表头日期列或 IP 列不一致，请核对前两列，未修改目标')
    if existing == incoming:
        # Preserve existing positional behavior for an unchanged schema.
        return list(existing), list(range(len(incoming)))
    if (not all(existing) or not all(incoming) or
            len(set(existing)) != len(existing) or len(set(incoming)) != len(incoming)):
        raise core.SyncError('目标或来源表头存在空列名或重复列名，无法安全自动对齐，未修改目标')
    merged = list(existing)
    positions = {label: i for i, label in enumerate(merged)}
    for label in incoming[2:]:
        if label not in positions:
            positions[label] = len(merged)
            merged.append(label)
    if len(merged) > 16384:
        raise core.SyncError('汇总表格追加新列后超过 XLSX 列数限制，未修改目标')
    return merged, [positions[label] for label in incoming]


def merge_workbook(raw, task, labels, rows, day):
    wb,ws = open_target(raw,task,labels)
    try:
        if ws.merged_cells.ranges:
            raise core.SyncError('目标工作表包含合并单元格，请使用普通汇总表格，未修改目标')
        if ws.protection.sheet:
            raise core.SyncError('目标工作表已保护，请解除保护后再同步')
        # A completely blank existing worksheet can be initialized, too.
        if raw is not None and not any(c.value is not None for row in ws.iter_rows() for c in row):
            for j,label in enumerate(labels,1):
                c=ws.cell(1,j); c.value=label; c.data_type='s'
        actual = [core.clean_cell(c.value) for c in ws[1]]
        while actual and not actual[-1]:
            actual.pop()
        old_width = len(actual)
        merged_labels, incoming_positions = align_headers(actual, list(labels))
        width = len(merged_labels)
        empty_cell = (None,None,None,None,None)
        # Map custom output formats with the same column mapping as incoming values.
        formats = {}
        if task.get('table_mode','all')=='custom':
            for i,spec in enumerate(core.task_fields(task),2):
                if 'decimals' in spec and not spec.get('prefix') and not spec.get('suffix'):
                    formats[incoming_positions[i]+1] = '0'+('.'+'0'*spec['decimals'] if spec['decimals'] else '')
        # Only support plain tabular data, not formulas that would be invalidated by row movement.
        old = []
        for row in ws.iter_rows(min_row=2,max_col=max(ws.max_column,old_width)):
            if any(c.data_type=='f' for c in row):
                raise core.SyncError('目标数据区含公式，为防止引用失效，未修改目标')
            if any(c.value is not None for c in row[old_width:]):
                raise core.SyncError('目标表格有超出表头列的数据，未修改目标')
            cells = snapshot_row(row[:old_width]) + [empty_cell]*(width-old_width)
            if task.get('remove_empty_lines',True) and not any(c[0] not in (None,'') for c in cells):
                continue
            old.append(cells)
        before = {k for r in old if (k:=key_for(r[1][0])) is not None}
        # Retain rows without a valid IP, as in GitHub mode; exact invalid rows
        # from a repeated batch are not allowed to accumulate.
        new = []
        for row in rows:
            incoming = [day,*row]
            if len(incoming) != len(labels):
                raise core.SyncError('来源数据列数与输出表头不一致，未修改目标')
            cells = [empty_cell]*width
            for position,v in zip(incoming_positions,incoming):
                cells[position] = (v,None,'s' if isinstance(v,str) else None,None,None)
            new.append(cells)
        all_rows = old+new
        seen, seen_invalid, retained = set(),set(),[]
        invalid_new = {tuple(c[0] for c in r) for r in new if key_for(r[1][0]) is None}
        removed = 0
        for r in reversed(all_rows):
            k = key_for(r[1][0])
            if k is not None:
                if k in seen:
                    removed+=1; continue
                seen.add(k)
            else:
                values=tuple(c[0] for c in r)
                if values in invalid_new:
                    if values in seen_invalid: continue
                    seen_invalid.add(values)
            retained.append(r)
        retained.reverse()
        if len(retained)+1 > 1048576 or width > 16384:
            raise core.SyncError('汇总表格超过 XLSX 行列上限，未修改目标')
        # Existing Excel table objects must cover the same simple header/data block.
        for tab in ws.tables.values():
            x1,y1,x2,y2=range_boundaries(tab.ref)
            if (x1,y1,x2)!=(1,1,old_width) or tab.totalsRowCount or tab.totalsRowShown:
                raise core.SyncError('目标包含不兼容的 Excel 表对象，未修改目标')
            if width > old_width:
                if (len(tab.tableColumns) != old_width or
                        [core.clean_cell(c.name) for c in tab.tableColumns] != actual or
                        len({label.casefold() for label in merged_labels}) != width):
                    raise core.SyncError('Excel 表对象的列名不兼容，无法安全追加新列，未修改目标')
                next_id = max(c.id for c in tab.tableColumns)+1
                for i,label in enumerate(merged_labels[old_width:],next_id):
                    tab.tableColumns.append(TableColumn(id=i,name=label))
        # Append headers only; never move or rename existing target columns.
        for j,label in enumerate(merged_labels[old_width:],old_width+1):
            c=ws.cell(1,j); c.value=label; c.data_type='s'
            c._style=copy(ws.cell(1,old_width)._style)
            ws.column_dimensions[get_column_letter(j)].width=min(32,max(13,len(label)*2+2))
        if ws.max_row>1:
            ws.delete_rows(2,ws.max_row-1)
        def center(c):
            a=copy(c.alignment); a.horizontal='center'; a.vertical='center'; c.alignment=a
        for c in ws[1][:width]: center(c)
        for i, row in enumerate(retained,2):
            for j,(value,style,typ,comment,link) in enumerate(row,1):
                c=ws.cell(i,j)
                if j==1:
                    normalized=normalize_date(value)
                    if isinstance(normalized,(date,datetime)) and isinstance(value,str): typ=None
                    value=normalized
                c.value=value
                if typ=='s': c.data_type='s'  # no formula interpretation of incoming text
                if style is not None: c._style=style
                if comment: c.comment=comment
                if link: c.hyperlink=link
                if j==1 and isinstance(value,(date,datetime)): c.number_format=DATE_FORMAT
                if style is None and j in formats:
                    c.number_format=formats[j]
                center(c)
        ref=f'A1:{get_column_letter(width)}{len(retained)+1}'
        ws.auto_filter.ref=ref
        for tab in ws.tables.values():
            tab.ref=ref
            if tab.autoFilter is not None: tab.autoFilter.ref=ref
        out=io.BytesIO(); wb.save(out)
        if actual != list(labels):
            core.LOG.info('[%s] 汇总列已按目标表头对齐，追加 %d 列，保留目标原列 %d 列',task['name'],width-old_width,old_width)
        core.LOG.info('[%s] 汇总表格原有 %d 行，本次 %d 行，去重 %d 行，新增 IP %d 个，总 IP %d 个',task['name'],len(old),len(rows),removed,len(seen-before),len(seen))
        return out.getvalue(), {'new_ips':len(seen-before),'total_ips':len(seen),'extracted':len(rows),'deduplicated':removed}
    finally:
        wb.close()


def strong_etag(etag):
    return isinstance(etag,str) and re.fullmatch(r'"[!#-~\x80-\xff]*"',etag) is not None


# RFC 4918: an exclusive depth-0 lock belongs only to this write attempt.
LOCK_BODY = b'''<?xml version="1.0" encoding="UTF-8"?>
<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:exclusive/></D:lockscope>
<D:locktype><D:write/></D:locktype><D:owner>IP Sync</D:owner></D:lockinfo>'''


def lock_token(value):
    # A coded URL in angle brackets. Reject whitespace, delimiters and non-ASCII
    # characters before echoing the server's token into a request header.
    return value if isinstance(value,str) and re.fullmatch(r'<[A-Za-z][A-Za-z0-9+.-]*:[!#$%&*+,.\-/0-9:;=?@A-Z\[\]_a-z~]+>',value) else None


def write_with_lock(dav,task,labels,rows,day,url,base):
    """Recover a rejected PUT only by acquiring our own lock, never stealing one."""
    opts=dict(timeout=dav.cfg['timeout'],verify=dav.cfg['verify_ssl'],allow_redirects=False)
    headers={'Content-Type':'application/xml; charset=utf-8','Depth':'0','Timeout':'Second-120',
             'Cache-Control':'no-cache, no-store','If-Match':'*'}
    with dav.session.request('LOCK',url,data=LOCK_BODY,headers=headers,**opts) as response:
        status=response.status_code
        token=lock_token(response.headers.get('Lock-Token')) if status in (200,201) else None
    if status not in (200,201):
        if status in (405,501,403):
            raise TargetLocked(f'WebDAV HTTP 423：服务端不支持或不允许申请写锁（LOCK HTTP {status}），将自动重试；持续失败请检查服务端锁状态及权限')
        raise TargetLocked(f'WebDAV HTTP 423：目标仍处于锁定状态或暂未获得独占写锁（LOCK HTTP {status}），将自动重试；不会强制解除其他程序的锁')
    if not token:
        raise TargetLocked('WebDAV HTTP 423：服务端未返回有效写锁令牌，未上传；将自动重试，请检查 WebDAV LOCK 支持')
    try:
        # 201 means LOCK may have created a previously absent resource. Never
        # write a stale snapshot over it; release our lock and let a later run re-read.
        if status==201:
            raise TargetLocked('WebDAV HTTP 423：申请写锁时目标文件已不存在或被重新创建，未覆盖，将重新读取后重试')
        current,etag=target_read(dav,task)
        if current is None:
            raise TargetLocked('WebDAV HTTP 423：申请写锁后目标文件不存在，未覆盖，将重新读取后重试')
        # Rebuild from the current content, not the snapshot taken before the lock.
        payload,stats=merge_workbook(current,task,labels,rows,day)
        if len(payload)>core.webdav_download_limit(dav.cfg):
            raise core.SyncError('汇总文件超过 WebDAV 大小上限，未上传')
        condition={'If':f'({token})'}
        if strong_etag(etag):
            condition['If-Match']=etag
        def put():
            with dav.session.put(url,data=payload,headers={**base,**condition},**opts) as response:
                return response.status_code
        status=put()
        if status==412 and 'If-Match' in condition:
            latest,latest_etag=target_read(dav,task)
            if latest!=current:
                raise core.SyncError('WebDAV HTTP 412：持锁期间目标内容变化，未覆盖，将重新读取并合并')
            if strong_etag(latest_etag) and latest_etag!=etag:
                condition['If-Match']=latest_etag
                status=put()
            if status==412 and task.get('allow_unsafe_put',False):
                latest,_=target_read(dav,task)
                if latest!=current:
                    raise core.SyncError('WebDAV HTTP 412：持锁期间目标内容变化，未覆盖，将重新读取并合并')
                # Compatibility may omit the ETag, but NEVER the lock condition.
                condition.pop('If-Match')
                status=put()
        if status==423:
            raise TargetLocked('WebDAV HTTP 423：持锁上传仍被拒绝，可能是服务端内部锁或写锁已失效，将自动重试')
        if status==412:
            raise core.SyncError('WebDAV HTTP 412：持锁上传条件未满足，将重新读取后重试')
        if status not in (200,201,204):
            raise core.SyncError(f'WebDAV 持锁上传失败 HTTP {status}，请检查目标路径及 PUT 权限')
        saved,_=target_read(dav,task)
        if saved!=payload:
            raise core.SyncError('WebDAV 持锁上传后文件内容核验失败，未记录同步成功')
        core.LOG.info('[%s] WebDAV 自动申请写锁并上传成功，文件校验通过',task['name'])
        return stats
    finally:
        # Release only the token just issued to this attempt, even on failure.
        # A failed release must not mask the original result or retry a verified write.
        try:
            with dav.session.request('UNLOCK',url,headers={'Lock-Token':token},**opts) as response:
                if response.status_code not in (200,204):
                    core.LOG.warning('[%s] WebDAV 写锁释放失败 HTTP %s，请等待服务端锁过期或检查服务端',task['name'],response.status_code)
        except Exception:
            core.LOG.warning('[%s] WebDAV 写锁释放请求失败，请等待服务端锁过期或检查服务端',task['name'])


def write(dav,task,labels,rows,day):
    if dav.cfg.get('_server_id'):
        import server_storage
        limit=core.webdav_download_limit(dav.cfg);path=server_storage.webdav_path(task['target'])
        with dav.remote() as remote:
            raw,version=remote.read(path,limit,missing=task.get('create_if_missing',False))
            payload,stats=merge_workbook(raw,task,labels,rows,day)
            if len(payload)>limit:raise core.SyncError('汇总文件超过下载大小上限，未修改目标')
            remote.apply(path,payload,version,limit,create=raw is None)
        return stats
    raw,etag=target_read(dav,task)
    strong=strong_etag(etag)
    compatibility=task.get('allow_unsafe_put',False)
    if raw is not None and not strong and not compatibility:
        raise core.SyncError('目标 WebDAV 未返回强 ETag；确认只有本程序写入后，可勾选「WebDAV 兼容上传（仅单写入者）」并保存重试')
    payload,stats=merge_workbook(raw,task,labels,rows,day)
    if len(payload)>core.webdav_download_limit(dav.cfg):
        raise core.SyncError('汇总文件超过 WebDAV 大小上限，未上传')
    url=core.source_url(dav.cfg['url'],task['target'])
    base={'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
          'Accept-Encoding':'identity','Cache-Control':'no-cache, no-store'}
    def put(condition=None):
        with dav.session.put(url,data=payload,headers={**base,**(condition or {})},timeout=dav.cfg['timeout'],verify=dav.cfg['verify_ssl'],allow_redirects=False) as r:
            return r.status_code
    def read_again():
        current,current_etag=target_read(dav,task)
        if current!=raw:
            raise core.SyncError('WebDAV HTTP 412：目标内容已变化或文件已被创建，将重新读取并合并，未覆盖目标')
        return current_etag
    def fallback():
        read_again()  # Recheck immediately before unconditional PUT.
        core.LOG.warning('[%s] WebDAV 兼容上传：文件内容核对一致，仅允许单写入者使用；请勿同时修改目标',task['name'])
        status=put()
        if status not in (200,201,204):
            upload_error(status,compat=True)
        # Confirm bytes actually saved. Never advance state if this check fails.
        saved,_=target_read(dav,task)
        if saved!=payload:
            raise core.SyncError('WebDAV 兼容上传后文件内容核验失败，请检查是否有其他写入者或服务端转换文件')
    def upload_error(status,compat=False):
        if status==412:
            raise core.SyncError('WebDAV HTTP 412：服务端仍拒绝上传，请检查 WebDAV 写入策略、文件锁或服务端日志' if compat else 'WebDAV HTTP 412：创建条件被拒绝，请确认目标文件是否已存在，必要时先创建空白 XLSX 后重试')
        if status==423:
            raise PutLocked('WebDAV HTTP 423：目标文件或目录暂时被锁定，将自动重试')
        raise core.SyncError(f'WebDAV 汇总上传失败 HTTP {status}，请检查目标路径和 PUT 写入权限')
    try:
        if raw is None:
            status=put({'If-None-Match':'*'})
            if status==412:
                read_again()  # A concurrent creation is never overwritten.
                if compatibility:
                    fallback()  # Explicit single-writer opt-in; recheck absence before PUT.
                else:
                    raise core.SyncError('WebDAV HTTP 412：服务端拒绝创建条件；确认仅本程序写入后，可勾选「WebDAV 兼容上传（仅单写入者）」并保存重试，或先创建空白 XLSX')
            elif status not in (200,201,204): upload_error(status)
        elif strong:
            status=put({'If-Match':etag})
            if status==412:
                current_etag=read_again()
                # A fresh ETag may differ while the downloaded bytes are unchanged.
                if strong_etag(current_etag) and current_etag!=etag:
                    status=put({'If-Match':current_etag})
                    if status==412: read_again()
                if status==412:
                    if not compatibility:
                        raise core.SyncError('WebDAV HTTP 412：目标内容未变化，但服务端拒绝条件上传；确认仅本程序写入后，在任务中勾选「WebDAV 兼容上传（仅单写入者）」并保存重试')
                    fallback()
                elif status not in (200,201,204): upload_error(status)
            elif status not in (200,201,204): upload_error(status)
        else:
            fallback()
    except PutLocked:
        if raw is None:
            # LOCK on a nonexistent path can create an empty resource. Avoid it.
            raise TargetLocked('WebDAV HTTP 423：目标文件尚不存在或父目录被锁定，将自动重试创建；不会对目录申请锁') from None
        core.LOG.info('[%s] WebDAV 上传遇到锁冲突，尝试申请本次写入专用锁',task['name'])
        stats=write_with_lock(dav,task,labels,rows,day,url,base)
    core.LOG.info('[%s] WebDAV 汇总表格同步成功',task['name'])
    return stats


def validate_local_name(target):
    if not isinstance(target,str) or not target or any(c in target for c in '\r\n\x00'):
        raise core.SyncError('本地表格路径无效')
    # Relative paths retain the original local-tables semantics.
    value=target.replace('\\','/')
    drive=bool(re.match(r'^[A-Za-z]:/',value))
    rest=value[3:] if drive else value.lstrip('/') if value.startswith('/') else value
    if value.startswith('//') or ':' in rest or any(part in ('','.','..') for part in rest.split('/')) or Path(rest).suffix.lower()!='.xlsx':
        raise core.SyncError('请选择有效的 XLSX 文件路径，可使用系统绝对路径或原本地汇总相对路径')
    if drive and os.name!='nt' or value.startswith('/') and os.name=='nt':
        raise core.SyncError('本地路径与当前后端操作系统不匹配')


def local_path(data_dir,task):
    name=task['target'];validate_local_name(name)
    name=name.replace('\\','/')
    root=Path(data_dir).resolve()/'local-tables'
    candidate=Path(name)
    if candidate.is_absolute():
        path=candidate
        current=Path(candidate.anchor)
        parts=candidate.parts[1:]
    else:
        path=root/candidate
        current=root
        parts=candidate.parts
    def link(p):
        return p.is_symlink() or getattr(p,'is_junction',lambda:False)()
    if link(current):raise core.SyncError('本地目录不能是符号链接或联接点')
    for part in parts:
        current=current/part
        if link(current):raise core.SyncError('本地路径不能包含符号链接或联接点')
    if not candidate.is_absolute() and not path.resolve().is_relative_to(root.resolve()):
        raise core.SyncError('本地汇总路径无效')
    return path


def local_read(path,task,limit):
    try:
        with path.open('rb') as f:
            raw=bytearray()
            for chunk in iter(lambda: f.read(65536), b''):
                raw.extend(chunk)
                if len(raw)>limit: raise core.SyncError('本地汇总文件超过大小上限')
            raw=bytes(raw)
    except FileNotFoundError:
        if task.get('create_if_missing',False): return None
        raise core.SyncError('本地汇总文件不存在，请勾选允许创建目标文件或放入已有 XLSX') from None
    if len(raw)>limit: raise core.SyncError('本地汇总文件超过大小上限')
    return raw


def write_local(dav,task,labels,rows,day,data_dir):
    path=local_path(data_dir,task); limit=core.webdav_download_limit(dav.cfg)
    raw=local_read(path,task,limit)
    payload,stats=merge_workbook(raw,task,labels,rows,day)
    if len(payload)>limit: raise core.SyncError('本地汇总文件超过大小上限，未修改目标')
    # Detect external edits before atomic replace; one worker owns the directory.
    if local_read(local_path(data_dir,task),task,limit)!=raw:
        raise core.SyncError('本地汇总文件已被其他程序修改，将重新读取后重试')
    core.atomic_write(path,payload)
    core.LOG.info('[%s] 本地汇总表格同步成功: %s',task['name'],task['target'])
    return stats


def run(task,cfg,dav,state,data_dir,force=False,progress=None):
    key=core.task_key(task,cfg)
    previous=state.data.get(key,{})
    if progress is not None: progress['phase']='读取服务器源文件' if task['source'].startswith('server://') else '读取 WebDAV 源文件'
    raw=core.read_task_source(task,dav,data_dir); raw_hash=core.digest(raw)
    if progress is not None: progress['phase']='解析源表格'
    if not force and raw_hash==previous.get('file_sha256'):
        return 'unchanged'
    labels,rows=extract_batch(raw,task)
    if progress is not None: progress['extracted'] = len(rows)
    if not rows:
        core.LOG.warning('[%s] 源表格指定 IP 列无内容，未修改汇总表格',task['name']); return 'empty'
    content_hash=core.digest(json.dumps([labels,rows],ensure_ascii=False,default=str).encode())
    if not force and content_hash==previous.get('content_sha256'):
        state.record(key,content_hash,raw_hash); return 'unchanged'
    day=date.today()
    core.atomic_write(Path(data_dir)/'table-output'/(key+'.tsv'),text_preview(rows,day,task).encode())
    if not force and not previous.get('content_sha256') and not core.effective_monitor(task,cfg)['process_on_start']:
        state.record(key,content_hash,raw_hash); return 'baseline'
    if progress is not None: progress['phase']='本地表格汇总' if task.get('sync_type')=='local_table' else 'WebDAV 汇总表格读写'
    stats=write_local(dav,task,labels,rows,day,data_dir) if task.get('sync_type')=='local_table' else write(dav,task,labels,rows,day)
    state.record(key,content_hash,raw_hash,stats)
    return 'synced'
