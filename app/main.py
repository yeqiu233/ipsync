#!/usr/bin/env python3
"""Poll WebDAV spreadsheets, merge into GitHub text, keep last IP occurrence."""
import base64
import binascii
import csv
import hashlib
import io
import ipaddress
import json
import logging
import os
import signal
import sys
import tempfile
import threading
import time
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests
import task_plan
from run_history import history_settings
import yaml
from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string, get_column_letter

LOG = logging.getLogger('sync')
STOP = threading.Event()


class SyncError(Exception):
    pass


def file_memory_available():
    """Return current host/container memory headroom, not a fixed file size cap."""
    candidates = []
    if os.name == 'nt':
        import ctypes
        class MemoryStatus(ctypes.Structure):
            _fields_ = [('length',ctypes.c_ulong),('load',ctypes.c_ulong)] + [(k,ctypes.c_ulonglong) for k in ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]
        status=MemoryStatus();status.length=ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            candidates.append(status.available)
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                candidates.append(int(line.split()[1]) * 1024)
                break
    except (OSError, ValueError, IndexError):
        pass
    for maximum, used in (
        ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory.current'),
        ('/sys/fs/cgroup/memory/memory.limit_in_bytes', '/sys/fs/cgroup/memory/memory.usage_in_bytes'),
    ):
        try:
            limit = int(Path(maximum).read_text().strip())
            usage = int(Path(used).read_text().strip())
            if 0 < limit < (1 << 60):
                candidates.append(max(0, limit - usage))
        except (OSError, ValueError):
            pass
    return min(candidates) if candidates else None


def check_file_memory(size, multiplier=1, available=None):
    if type(size) is not int or size < 0:
        raise SyncError('文件长度无效')
    if available is None:
        available = file_memory_available()
    if available is not None and size * multiplier > available:
        raise SyncError('当前服务器可用内存不足以安全处理该文件，请释放资源后重试')


def atomic_write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        # Persist the rename on Linux as well as the file contents.
        if os.name == 'posix':
            dfd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def secret(name, required=True):
    val = os.environ.get(name, '')
    if required and not val:
        raise SyncError(f'环境变量 {name} 未设置')
    return val


def configured_secret(cfg, key, default_env, required=True):
    # A saved web override wins; absent keys retain legacy .env support.
    if key in cfg:
        value = cfg[key]
        if not isinstance(value, str) or any(c in value for c in '\r\n'):
            raise SyncError('认证信息格式无效')
        if required and not value:
            raise SyncError('请设置 GitHub Token')
        return value
    return secret(cfg.get(key + '_env', default_env), required)


def github_token(cfg):
    value = cfg.get('token', os.environ.get(cfg.get('token_env', 'GITHUB_TOKEN'), ''))
    if not isinstance(value, str):
        raise SyncError('Token 格式不正确，请复制 GitHub 生成的完整 Token')
    value = value.strip()
    if not value or value.upper() in ('YOUR_GITHUB_TOKEN', 'GITHUB_TOKEN', 'YOUR_TOKEN', 'TOKEN'):
        raise SyncError('未配置 Token，请先填写 GitHub Token')
    if any(not 33 <= ord(c) <= 126 for c in value):
        raise SyncError('Token 格式不正确，请复制 GitHub 生成的完整 Token，不要包含中文、空格或换行')
    return value


DEFAULT_GITHUB_PROXY = 'https://gh-proxy.com'


def validate_github_proxy(cfg):
    mode = cfg.get('proxy_mode', 'off')
    if mode not in ('off', 'relay', 'forward'):
        raise SyncError('GitHub 代理模式无效')
    address = cfg.get('proxy_url', DEFAULT_GITHUB_PROXY)
    if not isinstance(address, str) or any(c.isspace() for c in address):
        raise SyncError('GitHub 代理地址格式无效')
    if mode != 'off':
        try:
            parts = urlsplit(address)
            valid = parts.hostname and not parts.username and not parts.password and not parts.query and not parts.fragment
            port = parts.port
        except ValueError:
            valid = False
        if not valid or parts.scheme not in (('https',) if mode == 'relay' else ('http','https')):
            raise SyncError('代理地址必须为有效 HTTP(S) 地址；URL 中不得含凭据、查询参数或片段，中转模式必须 HTTPS')
        if mode == 'forward' and parts.path not in ('','/'):
            raise SyncError('HTTP 正向代理地址不能包含路径')
    return mode, address.rstrip('/')


def col_index(value, label):
    try:
        if not isinstance(value, str):
            raise ValueError()
        index = column_index_from_string(value.upper()) - 1
        if not 0 <= index < 16384:
            raise ValueError()
        return index
    except (ValueError, AttributeError):
        raise SyncError(f'{label} 不是有效 Excel 列（A 至 XFD）') from None


def header_key(value):
    """Normalize case, Unicode width and whitespace; preserve punctuation and units."""
    return ''.join(unicodedata.normalize('NFKC', clean_cell(value)).split()).casefold()


def header_aliases(value):
    if not isinstance(value,str) or not value.strip().startswith('表头:'):
        return None
    names = [s.strip() for s in value.strip()[3:].split('|')]
    if (not 1 <= len(names) <= 20 or any(not n or len(n)>200 or any(c in n for c in '\r\n\x00') for n in names)
            or len({header_key(n) for n in names}) != len(names)):
        raise SyncError('表头匹配名称无效：请填写表头:名称，多个别名用 | 分隔')
    return names


def validate_column_selector(value, label):
    names = header_aliases(value)
    if names is not None:
        return '表头:'+'|'.join(names)
    col_index(value.strip() if isinstance(value,str) else value,label)
    return value.strip().upper()


def resolve_column(value, header, label):
    names = header_aliases(value)
    if names is None:
        return col_index(value.strip() if isinstance(value,str) else value,label)
    return resolve_header_names(names,header,label)


def resolve_header_names(names, header, label):
    keys = {header_key(n) for n in names}
    hits = [i for i,v in enumerate(header) if header_key(v) in keys]
    if not hits:
        raise SyncError(f'列名缺失：{label} 未找到表头 {" | ".join(names)}')
    if len(hits)!=1:
        raise SyncError(f'列名重复：{label} 同时匹配 '+', '.join(get_column_letter(i+1) for i in hits))
    return hits[0]


def task_fields(task):
    fields = task.get('output_fields')
    return fields if fields is not None else [
        {'column':task['region_column']},
        {'column':task['speed_column'],'decimals':task['speed_decimals'],'suffix':task['speed_unit']},
    ]


def uses_header_selectors(task):
    all_columns = task.get('sync_type') in ('local_table','webdav_table') and task.get('table_mode','all')=='all'
    return header_aliases(task.get('ip_column','A')) is not None or (
        not all_columns and any(header_aliases(f['column']) is not None for f in task_fields(task)))


def resolve_task_columns(task, header):
    """Resolve selectors against this exact source snapshot without changing saved config."""
    result = dict(task)
    result['ip_column'] = get_column_letter(resolve_column(task.get('ip_column','A'),header,'IP 列')+1)
    if task.get('sync_type') in ('local_table','webdav_table') and task.get('table_mode','all')=='all':
        return result
    fields = [{**f,'column':get_column_letter(resolve_column(f['column'],header,'输出字段 '+str(i))+1)}
              for i,f in enumerate(task_fields(task),1)]
    if task.get('sync_type') in ('local_table','webdav_table') and any(f['column']==result['ip_column'] for f in fields):
        raise SyncError('指定的 IP 列会自动输出，无需在自定义列中重复添加')
    if 'output_fields' in task:
        result['output_fields']=fields
    else:
        result['region_column'],result['speed_column']=[f['column'] for f in fields]
    return result


def read_source_header(data, task):
    if task['start_row'] <= 1:
        raise SyncError('智能表头匹配需要标题行，数据起始行必须大于1')
    reader=iter_rows(data,dict(task,start_row=task['start_row']-1),None)
    try:
        return next(reader,())
    finally:
        reader.close()


def validate_text(value, label):
    if not isinstance(value, str) or any(c in value for c in '\r\n'):
        raise SyncError(f'{label} 必须为不含换行的字符串')


MONITOR_NUMBERS = {'interval': (60, 5), 'retry_count': (3, 1), 'retry_interval': (10, 1)}
MONITOR_KEYS = frozenset((*MONITOR_NUMBERS, 'process_on_start'))


def validate_monitor(settings, label, defaults=False):
    if not isinstance(settings, dict):
        raise SyncError(f'{label} 必须为对象')
    if not defaults and set(settings) - MONITOR_KEYS:
        raise SyncError(f'{label} 包含未知监控策略字段')
    for key, (default, minimum) in MONITOR_NUMBERS.items():
        if defaults:
            settings.setdefault(key, default)
        if key in settings and (type(settings[key]) is not int or settings[key] < minimum):
            raise SyncError(f'{label}.{key} 必须为不小于 {minimum} 的整数')
    if defaults:
        settings.setdefault('process_on_start', True)
    if 'process_on_start' in settings and type(settings['process_on_start']) is not bool:
        raise SyncError(f'{label}.process_on_start 必须为布尔值')


def effective_monitor(task, cfg):
    return {**cfg['monitor'], **task.get('monitor', {}), 'plan':task_plan.resolve(task,cfg)}


def webdav_download_gb(settings):
    """Integer GiB policy; legacy MB values migrate to whole GiB."""
    if 'max_download_gb' in settings:
        value = settings['max_download_gb']
        if type(value) is not int or value < 0:
            raise SyncError('WebDAV 最大下载 GB 必须为非负整数，0 表示不限')
        return value
    old = settings.get('max_download_mb', 30)
    if type(old) is not int or old < 0:
        raise SyncError('max_download_mb 必须为非负整数')
    return 5 if old == 30 else (old + 1023) // 1024


def normalize_webdav_limit(settings):
    settings['max_download_gb'] = webdav_download_gb(settings)
    settings.pop('max_download_mb', None)


def github_file_limit(settings):
    # 1,000,000 was the old implementation default, not a GitHub service limit.
    value=settings.get('max_file_bytes',0)
    if type(value) is not int or value<0:raise SyncError('GitHub 文件限制必须为非负整数')
    return float('inf') if value in (0,1000000) else value


def webdav_download_limit(settings):
    gb = webdav_download_gb(settings)
    return gb * 1024 ** 3 if gb else float('inf')


def load_config(path, allow_no_tasks=False, *, data_dir=None, server_items=None):
    with open(path, encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    if not isinstance(cfg, dict):
        raise SyncError('config.yaml 必须为 YAML 对象')
    try:
        cfg['history'] = history_settings(cfg)
    except ValueError as exc:
        raise SyncError(str(exc)) from None
    folds = cfg.get('ui_settings_collapsed', {})
    if not isinstance(folds, dict) or any(type(v) is not bool for v in folds.values()):
        raise SyncError('ui_settings_collapsed 必须为布尔值映射')
    mon = cfg.setdefault('monitor', {})
    validate_monitor(mon, 'monitor', defaults=True)
    try:task_plan.config_validate(cfg)
    except ValueError as exc:raise SyncError(str(exc)) from None
    for sec in ('webdav', 'github'):
        if not isinstance(cfg.get(sec), dict):
            raise SyncError(f'缺少 {sec} 配置')
    dav, gh = cfg['webdav'], cfg['github']
    if not dav.get('url'):
        raise SyncError('必须设置 webdav.url')
    gh.setdefault('branch', 'main')
    validate_github_proxy(gh)
    for sec in (dav, gh):
        sec.setdefault('timeout', 30)
        if not isinstance(sec['timeout'], (int, float)) or sec['timeout'] <= 0:
            raise SyncError('timeout 必须为正数')
    dav.setdefault('verify_ssl', True)
    normalize_webdav_limit(dav)
    if type(dav['verify_ssl']) is not bool:
        raise SyncError('verify_ssl 必须为布尔值')
    gh.setdefault('max_file_bytes', 1000000)
    github_file_limit(gh)
    if not isinstance(cfg.get('tasks'), list):
        raise SyncError('tasks 必须为列表')
    import profiles
    profiles.validate(cfg)
    import server_storage
    profiles.attach_webdav_aliases(cfg,server_items if server_items is not None else server_storage.profiles(data_dir if data_dir is not None else Path(path).parent))
    names, targets = set(), set()
    enabled = []
    for task in cfg['tasks']:
        if not isinstance(task, dict):
            raise SyncError('任务必须为 YAML 对象')
        for flag in ('ui_collapsed', 'ui_columns_collapsed', 'ui_monitor_collapsed'):
            if flag in task and type(task[flag]) is not bool:
                raise SyncError(f'{flag} 必须为布尔值')
        if 'monitor' in task:
            validate_monitor(task['monitor'], f"{task.get('name', '任务')}.monitor")
        if not task.get('enabled', True):
            continue
        name = task.get('name', '')
        if not isinstance(name, str) or not name or name in names:
            raise SyncError('启用的任务必须拥有唯一的非空 name')
        names.add(name)
        source, target = task.get('source'), task.get('target')
        if not isinstance(source, str) or not source or not isinstance(target, str) or not target:
            raise SyncError(f'{name}: 必须设置 source 和 target')
        if source.startswith('server://'):
            import server_storage
            server_storage.parse_reference(source)
        kind = task.get('sync_type', 'github')
        selected = profiles.scoped(cfg, task)
        dav, gh = selected['webdav'], selected['github']
        if not dav.get('url'): raise SyncError(f'{name}: WebDAV 地址不能为空')
        if kind not in ('github', 'webdav_table', 'local_table'):
            raise SyncError(f'{name}: 未知同步类型')
        if kind in ('webdav_table', 'local_table'):
            from table_sync import validate
            validate(task, dav)
            destination = (kind, dav['url'].rstrip('/') if kind=='webdav_table' else '', os.path.normcase(target.replace('\\','/')) if kind=='local_table' else target.strip('/'))
        else:
            if not gh.get('owner') or not gh.get('repo'):
                raise SyncError('必须设置 github.owner、github.repo')
            if any(x in ('', '.', '..') for x in target.split('/')) or '\\' in target:
                raise SyncError(f'{name}: target 必须为仓库相对文件路径')
            destination = (kind, gh['owner'].lower(), gh['repo'].lower(), gh['branch'], target)
        if destination in targets:
            raise SyncError(f'{name}: 多任务不能写入同一目标文件')
        targets.add(destination)
        task.setdefault('sheet', 0)
        task.setdefault('start_row', 2)
        task.setdefault('ip_column', 'A')
        task.setdefault('speed_column', 'F')
        task.setdefault('region_column', 'H')
        task.setdefault('speed_unit', 'MB/S')
        task.setdefault('speed_decimals', 2)
        task.setdefault('csv_encoding', 'utf-8-sig')
        task.setdefault('csv_delimiter', ',')
        task.setdefault('keep', 'last')
        task.setdefault('remove_empty_lines', True)
        task.setdefault('create_if_missing', False)
        if type(task['start_row']) is not int or task['start_row'] < 1:
            raise SyncError(f'{name}: start_row 无效')
        if type(task['speed_decimals']) is not int or not 0 <= task['speed_decimals'] <= 10:
            raise SyncError(f'{name}: speed_decimals 必须为 0 到 10')
        if task['keep'] not in ('last', 'first'):
            raise SyncError(f'{name}: keep 必须为 last 或 first')
        if not isinstance(task['csv_delimiter'], str) or len(task['csv_delimiter']) != 1:
            raise SyncError(f'{name}: csv_delimiter 必须为单个字符')
        if not isinstance(task['speed_unit'], str) or any(c in task['speed_unit'] for c in '\r\n'):
            raise SyncError(f'{name}: speed_unit 无效')
        for k in ('create_if_missing', 'remove_empty_lines'):
            if type(task[k]) is not bool:
                raise SyncError(f'{name}: {k} 必须为布尔值')
        if not isinstance(task['ip_column'], str):
            raise SyncError(f'{name}: IP 列必须为文本列名')
        task['ip_column'] = validate_column_selector(task['ip_column'], f'{name}: IP 列')
        if kind in ('webdav_table', 'local_table') and task.get('table_mode','all') == 'all':
            pass  # Unused custom columns do not affect copying the entire row.
        elif 'output_fields' in task:
            if not isinstance(task['output_fields'], list):
                raise SyncError(f'{name}: output_fields 必须为列表')
            validate_text(task.setdefault('field_separator', ' '), f'{name}: field_separator')
            for index, field in enumerate(task['output_fields'], 1):
                label = f'{name}: output_fields[{index}]'
                if not isinstance(field, dict) or set(field) - {'column', 'prefix', 'suffix', 'decimals'}:
                    raise SyncError(f'{label} 必须包含 column，其他可选项为 prefix、suffix、decimals')
                # Preserve existing fixed-column configuration hashes (including lowercase letters).
                selector = validate_column_selector(field.get('column'), label)
                if header_aliases(selector): field['column'] = selector
                for k in ('prefix', 'suffix'):
                    validate_text(field.get(k, ''), f'{label}.{k}')
                if 'decimals' in field and (type(field['decimals']) is not int or not 0 <= field['decimals'] <= 10):
                    raise SyncError(f'{label}.decimals 必须为 0 到 10 的整数')
        else:
            for k in ('speed_column', 'region_column'):
                selector = validate_column_selector(task[k], f'{name}: {k}')
                if header_aliases(selector): task[k] = selector
        if task['start_row']<=1 and uses_header_selectors(task):
            raise SyncError('智能表头匹配需要标题行，数据起始行必须大于1')
        enabled.append(task)
    if not enabled and not allow_no_tasks:
        raise SyncError('没有启用的监控任务')
    cfg['tasks'] = enabled
    from dns_sync import validate as validate_dns
    validate_dns(cfg, names)
    return cfg


def source_url(base, source):
    base_parts = urlsplit(base)
    if base_parts.scheme not in ('https', 'http') or not base_parts.netloc or base_parts.username or base_parts.password or base_parts.query or base_parts.fragment:
        raise SyncError('webdav.url 必须是无凭据、查询参数或片段的 HTTP(S) 根地址')
    # Paths in config are decoded paths relative to the base, even with a leading slash.
    parts = source.strip('/').split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise SyncError('source 必须为相对 WebDAV 路径')
    return base.rstrip('/') + '/' + '/'.join(quote(p, safe='') for p in parts)


class WebDAV:
    def __init__(self, cfg, data_dir=None):
        self.cfg = cfg
        self.session = requests.Session()
        self.data_dir=data_dir
        self.remote_config=None
        if cfg.get('_server_id'):
            if data_dir is None:raise SyncError('缺少连接组数据目录')
            import server_storage
            self.remote_config=server_storage.saved(data_dir,cfg['_server_id'])
            if self.remote_config.get('category')!='webdav':raise SyncError('WebDAV 连接组已变化，请刷新')
            return
        username = configured_secret(cfg, 'username', 'WEBDAV_USERNAME', required=False)
        password = configured_secret(cfg, 'password', 'WEBDAV_PASSWORD', required=False)
        if username or password:
            if not username or not password:
                raise SyncError('WebDAV 账号和密码需要同时设置')
            self.session.auth = (username, password)
        if not cfg['verify_ssl']:
            LOG.warning('WebDAV SSL 校验已关闭，不建议用于生产环境')
        if urlsplit(cfg['url']).scheme == 'http':
            LOG.warning('WebDAV 使用 HTTP，账号密码及文件内容可能明文传输')

    def remote(self):
        import server_storage
        if self.remote_config is None:raise SyncError('连接组不是 NAS 协议')
        return server_storage.Remote(self.remote_config,self.data_dir)

    def download(self, path):
        if self.remote_config is not None:
            import server_storage
            with self.remote() as remote:
                return remote.read(server_storage.webdav_path(path),webdav_download_limit(self.cfg))[0]
        url = source_url(self.cfg['url'], path)
        limit = webdav_download_limit(self.cfg)
        # GET every poll: does not rely on WebDAV servers providing correct ETags.
        with self.session.get(url, timeout=self.cfg['timeout'], verify=self.cfg['verify_ssl'], stream=True) as r:
            if r.status_code != 200:
                raise SyncError(f'WebDAV GET 返回 HTTP {r.status_code}')
            chunks = bytearray()
            for chunk in r.iter_content(65536):
                chunks.extend(chunk)
                if len(chunks) > limit:
                    raise SyncError('WebDAV 文件超过下载大小上限')
            return bytes(chunks)


def clean_cell(value):
    if value is None:
        return ''
    return ' '.join(str(value).split())


def format_speed(value, decimals, unit):
    s = clean_cell(value)
    if not s:
        return ''
    if unit and s.lower().endswith(unit.lower()):
        s = s[:-len(unit)].strip()
    try:
        d = Decimal(s)
        if not d.is_finite():
            raise InvalidOperation()
        d = d.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise SyncError('数值不是有效数字，请检查表格（该批次不会上传）') from None
    return f'{d:.{decimals}f}{unit}'


def pick_sheet(names, selector):
    if type(selector) is int and 0 <= selector < len(names):
        return names[selector]
    if isinstance(selector, str) and selector in names:
        return selector
    raise SyncError(f'找不到配置指定的工作表: {selector!r}')


def iter_rows(data, task, columns):
    suffix = Path(task['source']).suffix.lower()
    maxcol = max(columns) + 1 if columns is not None else None
    start = task['start_row']
    if suffix in ('.xlsx', '.xlsm'):
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            ws = wb[pick_sheet(wb.sheetnames, task['sheet'])]
            # Some exporters write incorrect worksheet dimensions.
            ws.reset_dimensions()
            yield from ws.iter_rows(min_row=start, max_col=maxcol, values_only=True)
        finally:
            wb.close()
    elif suffix == '.xls':
        import xlrd
        wb = xlrd.open_workbook(file_contents=data, on_demand=True)
        try:
            ws = wb.sheet_by_name(pick_sheet(wb.sheet_names(), task['sheet']))
            for row in range(start - 1, ws.nrows):
                yield tuple(ws.cell_value(row, c) if c < ws.ncols else None for c in range(ws.ncols if maxcol is None else maxcol))
        finally:
            wb.release_resources()
    elif suffix == '.csv':
        if task['sheet'] != 0:
            raise SyncError('CSV 只有一张表，网页工作表请选择 1（底层索引为 0）')
        reader = csv.reader(io.StringIO(data.decode(task['csv_encoding']), newline=''), delimiter=task['csv_delimiter'])
        for i, row in enumerate(reader, 1):
            if i >= start:
                yield row
    else:
        raise SyncError('仅支持 .xlsx、.xlsm、.xls、.csv')


def output_spec(task):
    # Legacy configuration remains valid when output_fields is absent.
    fields = task_fields(task)
    indexed = [(col_index(field['column'], 'output_fields'), field) for field in fields]
    separator = task.get('field_separator', ' ') if 'output_fields' in task else ' '
    return indexed, separator


def format_row(row, i, indexed, separator, ip_index=0):
    """Shared by real sync and preview: identical empty/zero/rounding rules."""
    ip = clean_cell(row[ip_index] if ip_index < len(row) else None)
    if not ip:
        return None
    parts = []
    for index, field in indexed:
        value = row[index] if index < len(row) else None
        if not clean_cell(value):
            continue
        prefix, suffix = field.get('prefix', ''), field.get('suffix', '')
        if 'decimals' in field:
            try:
                formatted = format_speed(value, field['decimals'], suffix)
            except SyncError as exc:
                raise SyncError(f'第 {i} 行 {field["column"]} 列: {exc}') from None
            parts.append(prefix + formatted)
        else:
            parts.append(prefix + clean_cell(value) + suffix)
    comment = separator.join(parts)
    return ip + (' ' + comment if comment else '')


def extract(data, task):
    if uses_header_selectors(task):
        task=resolve_task_columns(task,read_source_header(data,task))
    indexed, separator = output_spec(task)
    ip_index = col_index(task.get('ip_column', 'A'), 'IP 列')
    cols = [ip_index] + [index for index, _ in indexed]
    result = []
    invalid_ips = 0
    for i, row in enumerate(iter_rows(data, task, cols), task['start_row']):
        line = format_row(row, i, indexed, separator, ip_index)
        if line is None:
            continue
        if ip_key(clean_cell(row[ip_index])) is None:
            invalid_ips += 1
        result.append(line)
    if invalid_ips:
        LOG.warning('指定 IP 列包含 %d 条非标准 IP，按原值输出；仅合法 IPv4/IPv6 参与 IP 去重', invalid_ips)
    return result


def ip_key(line):
    parts = line.split('#', 1)[0].split()
    candidate = parts[0] if parts else ''
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def unique_ips(text):
    return {key for line in text.splitlines() if (key := ip_key(line)) is not None}


def merge_text(old, new_lines, keep='last', remove_empty=True):
    new_lines = list(new_lines)
    lines = old.splitlines() + new_lines
    non_ip_batch = {line for line in new_lines if ip_key(line) is None}
    seen = set()
    seen_non_ip = set()
    result = []
    duplicates = 0
    iterable = reversed(lines) if keep == 'last' else iter(lines)
    for line in iterable:
        if remove_empty and not line.strip():
            continue
        key = ip_key(line)
        if key is not None:
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
        elif line in non_ip_batch:
            # Preserve nonstandard A values, but prevent exact replays from accumulating.
            if line in seen_non_ip:
                continue
            seen_non_ip.add(line)
        result.append(line)
    if keep == 'last':
        result.reverse()
    keys = [key for line in result if (key := ip_key(line)) is not None]
    if len(keys) != len(set(keys)):
        raise SyncError('最终 IP 去重校验失败')
    return ('\n'.join(result) + '\n' if result else ''), duplicates, len(keys)


class GitHub:
    def __init__(self, cfg):
        self.cfg = cfg
        token = github_token(cfg)
        self.session = requests.Session()
        self.session.headers.update({
            'Authorization': 'Bearer ' + token,
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'webdav-github-sync/1.1',
        })
        mode, address = validate_github_proxy(cfg)
        self.api_root = (address + '/' if mode == 'relay' else '') + 'https://api.github.com'
        if mode != 'off':
            self.session.trust_env = False
        if mode == 'relay':
            self.session.headers['Cache-Control'] = 'no-cache, no-store'
            self.session.headers['Pragma'] = 'no-cache'
        if mode == 'forward':
            self.session.proxies.update({'http':address, 'https':address})
        self.base = self.api_root + '/repos/' + quote(cfg['owner'], safe='') + '/' + quote(cfg['repo'], safe='')

    def get(self, url, **kwargs):
        try:
            return self.session.get(url, allow_redirects=False, **kwargs)
        except requests.RequestException as exc:
            raise SyncError('GitHub 读取：' + safe_error(exc)) from None

    def put(self, url, **kwargs):
        try:
            return self.session.put(url, allow_redirects=False, **kwargs)
        except requests.RequestException as exc:
            raise SyncError('GitHub 提交：' + safe_error(exc)) from None

    def endpoint(self, path):
        return self.base + '/contents/' + '/'.join(quote(p, safe='') for p in path.split('/'))

    def read(self, path, create=False):
        r = self.get(self.endpoint(path), params={'ref': self.cfg['branch']}, timeout=self.cfg['timeout'], headers={'Accept':'application/vnd.github.object+json'})
        if r.status_code == 404 and create:
            branch = self.get(self.base + '/branches/' + quote(self.cfg['branch'], safe=''), timeout=self.cfg['timeout'])
            if branch.status_code != 200:
                raise SyncError(f'GitHub 分支不可访问: HTTP {branch.status_code}')
            return b'', None
        if r.status_code != 200:
            raise SyncError(f'GitHub 读取目标返回 HTTP {r.status_code}（检查路径、分支及 Token 权限）')
        obj = r.json()
        if not isinstance(obj, dict) or obj.get('type') != 'file' or not obj.get('sha'):
            raise SyncError('GitHub 目标不是可读取的普通文件')
        limit=github_file_limit(self.cfg)
        size=obj.get('size',0)
        if type(size) is not int or size<0 or size>limit:raise SyncError('GitHub 原文件超过配置的大小上限或长度无效')
        if obj.get('encoding')=='base64':
            try:raw=base64.b64decode(''.join(obj['content'].split()),validate=True)
            except (KeyError,ValueError,TypeError,binascii.Error):raise SyncError('GitHub 文件 Base64 数据无效') from None
        else:
            sha=obj['sha']
            if not isinstance(sha,str) or len(sha)!=40 or any(c not in '0123456789abcdef' for c in sha):raise SyncError('GitHub 文件版本无效')
            with self.get(self.base+'/git/blobs/'+sha,headers={'Accept':'application/vnd.github.raw+json'},timeout=self.cfg['timeout'],stream=True) as response:
                if response.status_code!=200:raise SyncError(f'GitHub 大文件读取失败 HTTP {response.status_code}')
                chunks=bytearray()
                for chunk in response.iter_content(1024*1024):
                    chunks.extend(chunk)
                    if len(chunks)>limit:raise SyncError('GitHub 原文件超过配置的大小上限')
                raw=bytes(chunks)
            fingerprint=hashlib.sha1(f'blob {len(raw)}\0'.encode());fingerprint.update(raw)
            if len(raw)!=size or fingerprint.hexdigest()!=sha:raise SyncError('GitHub 文件内容校验失败')
        if len(raw)>limit:raise SyncError('GitHub 原文件超过配置的大小上限')
        return raw,obj['sha']

    def write(self, task, lines):
        raw, sha = self.read(task['target'], task['create_if_missing'])
        try:
            old = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise SyncError('GitHub 原文件不是 UTF-8 文本，不执行覆盖') from None
        merged, removed, count = merge_text(old, lines, task['keep'], task['remove_empty_lines'])
        payload = merged.encode('utf-8')
        stats = {'new_ips': len(unique_ips(merged) - unique_ips(old)), 'total_ips': count, 'extracted': len(lines), 'deduplicated': removed}
        LOG.info('[%s] 原文本 %d 行，提取 %d 行，去重 %d 行，新增 IP %d 个，最终有效 IP %d 个', task['name'], len(old.splitlines()), len(lines), removed, stats['new_ips'], count)
        if not payload:
            raise SyncError('禁止提交空文件')
        if len(payload) > github_file_limit(self.cfg):
            raise SyncError('合并后超过 GitHub 文件大小上限，未修改远程文件')
        if payload == raw:
            LOG.info('[%s] GitHub 最终内容未变，无需 Commit', task['name'])
            return stats
        body = {'message': f"sync: {task['target']} (WebDAV IP update)", 'branch': self.cfg['branch'], 'content': base64.b64encode(payload).decode('ascii')}
        if sha is not None:
            body['sha'] = sha
        response = self.put(self.endpoint(task['target']), json=body, timeout=self.cfg['timeout'])
        if response.status_code not in (200, 201):
            # The outer retry always re-reads latest SHA/content, even after an ambiguous timeout.
            raise SyncError(f'GitHub 提交返回 HTTP {response.status_code}（将重新读取后重试）')
        if self.cfg.get('proxy_mode') == 'relay':
            # A relay can return a generic HTTP 200 page rather than an actual GitHub write result.
            expected = hashlib.sha1(b'blob ' + str(len(payload)).encode('ascii') + b'\0' + payload).hexdigest()
            try:
                obj = response.json()
                confirmed = (obj['content']['sha'] == expected and obj['content']['path'] == task['target']
                             and bool(obj['commit']['sha']))
            except (ValueError, KeyError, TypeError, AttributeError):
                confirmed = False
            if not confirmed:
                raise SyncError('GitHub 中转代理未返回有效提交确认；请检查代理是否支持 PUT，或改用正向代理')
        LOG.info('[%s] GitHub 提交成功', task['name'])
        return stats


class State:
    def __init__(self, path):
        self.path = Path(path)
        self.data = {}
        if self.path.exists():
            with open(self.path, encoding='utf-8') as f:
                self.data = json.load(f)
            if not isinstance(self.data, dict):
                raise SyncError('state.json 格式无效，拒绝继续')

    def update(self, key, values):
        updated = dict(self.data)
        updated[key] = {**updated.get(key, {}), **values}
        atomic_write(self.path, (json.dumps(updated, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
        self.data = updated

    def record(self, key, content_hash, raw_hash, stats=None):
        values = {'content_sha256': content_hash, 'file_sha256': raw_hash}
        if isinstance(stats, dict):
            values['ip_stats'] = stats
        self.update(key, values)


def task_key(task, cfg):
    import profiles
    cfg = profiles.scoped(cfg, task)
    # Changing a source, destination or output format triggers a fresh baseline.
    fields = {k: v for k, v in task.items() if k not in ('enabled', 'name', 'ui_collapsed', 'ui_columns_collapsed', 'ui_monitor_collapsed', 'monitor')}
    for k in ('webdav_profile','github_profile','cloudflare_profile'):
        if fields.get(k) in ('',None,'default'): fields.pop(k,None)
    fields['dav_url'] = cfg['webdav']['url']
    if task.get('sync_type','github') in ('webdav_table', 'local_table'):
        fields['destination'] = [task.get('sync_type'), task['target'].strip('/')]
        fields['target'] = task['target'].strip('/')
    else:
        # Keep V1.7.2 keys byte-for-byte compatible for existing GitHub tasks.
        fields.pop('sync_type', None)
        fields.pop('table_mode', None)
        fields.pop('target_sheet', None)
        fields['destination'] = [cfg['github'][k] for k in ('owner', 'repo', 'branch')]
    return digest(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode('utf-8'))


def read_task_source(task,dav,data_dir):
    source=task['source']
    if source.startswith('server://'):
        import server_storage
        return server_storage.download_reference(source,data_dir)
    return dav.download(source)


def run_task(task, cfg, dav, gh, state, data_dir, force=False, progress=None):
    if task.get('sync_type','github') in ('webdav_table', 'local_table'):
        from table_sync import run
        return run(task,cfg,dav,state,data_dir,force,progress)
    key = task_key(task, cfg)
    previous = state.data.get(key, {})
    if progress is not None: progress['phase'] = '读取服务器源文件' if task['source'].startswith('server://') else '读取 WebDAV 源文件'
    raw = read_task_source(task,dav,data_dir)
    if progress is not None: progress['phase'] = '解析源表格'
    raw_hash = digest(raw)
    if not force and raw_hash == previous.get('file_sha256'):
        LOG.info('[%s] 文件未变化', task['name'])
        return 'unchanged'
    lines = extract(raw, task)
    if progress is not None: progress['extracted'] = len(lines)
    if not lines:
        LOG.warning('[%s] 指定 IP 列没有有效内容，跳过且不修改 GitHub', task['name'])
        return 'empty'
    local = ('\n'.join(lines) + '\n').encode('utf-8')
    content_hash = digest(local)
    if not force and content_hash == previous.get('content_sha256'):
        state.record(key, content_hash, raw_hash)
        LOG.info('[%s] 表格有效内容未变化（仅格式或其他列变化）', task['name'])
        return 'unchanged'
    # Write the latest extracted batch locally; state advances only after remote success.
    atomic_write((Path(data_dir) / 'profile-output' / task['github_profile'] if task.get('github_profile') not in (None,'','default') else Path(data_dir) / 'output') / task['target'], local)
    if not force and not previous.get('content_sha256') and not effective_monitor(task, cfg)['process_on_start']:
        state.record(key, content_hash, raw_hash)
        LOG.info('[%s] 首次建立基线，按配置不上传', task['name'])
        return 'baseline'
    LOG.info('[%s] 检测到有效内容变化，提取 %d 行', task['name'], len(lines))
    if progress is not None: progress['phase'] = 'GitHub 合并及提交'
    stats = gh.write(task, lines)
    state.record(key, content_hash, raw_hash, stats)
    LOG.info('[%s] 状态已保存', task['name'])
    return 'synced'


class TaskSchedule:
    """One serial writer, independent monotonic deadlines and retry sequences."""
    def __init__(self):
        self.entries = {}

    def refresh(self, cfg, tick):
        current = {}
        for task in cfg['tasks']:
            name = task['name']
            key = task_key(task, cfg)
            policy = effective_monitor(task, cfg)
            entry = self.entries.get(name)
            if entry is None or entry['key'] != key:
                entry = dict(key=key, due=tick+task_plan.next_delay(policy['plan']) if policy['plan'] else tick, finished=None, attempt=0,
                             forced=False, series=None, policy=policy)
            else:
                # Recalculate normal deadlines on policy edits, not on unrelated saves.
                # An in-progress retry sequence retains its retry policy until completion.
                if entry['attempt']==0 and entry['policy'].get('plan')!=policy.get('plan'):
                    entry['due']=tick+task_plan.next_delay(policy['plan']) if policy['plan'] else tick
                elif entry['attempt'] == 0 and entry['finished'] is not None and entry['policy']['interval'] != policy['interval'] and not policy['plan']:
                    entry['due'] = entry['finished'] + policy['interval']
                entry['policy'] = policy
            current[name] = entry
        self.entries = current

    def force(self, names, tick):
        for name in names:
            if name in self.entries:
                entry = self.entries[name]
                entry.update(due=tick, attempt=0, forced=True, series=None)

    def ready(self, tick):
        return sorted((name for name, e in self.entries.items() if e['due'] <= tick),
                      key=lambda name: (not self.entries[name]['forced'], self.entries[name]['due']))

    def begin(self, name):
        entry = self.entries[name]
        if entry['attempt'] == 0:
            entry['series'] = dict(entry['policy'])
        entry['attempt'] += 1
        return entry['attempt'], entry['series'], entry['forced']

    def retry(self, name, tick):
        entry = self.entries[name]
        if entry['attempt'] >= entry['series']['retry_count']:
            return False
        entry['due'] = tick + entry['series']['retry_interval'] * entry['attempt']
        return True

    def finish(self, name, tick, defer_force=False):
        entry = self.entries[name]
        entry.update(due=tick + (task_plan.next_delay(entry['policy']['plan']) if entry['policy']['plan'] else entry['policy']['interval']), finished=tick,
                     attempt=0, forced=defer_force, series=None)

    def delay(self, tick, ceiling=60):
        # Wake periodically for maintenance/config reload even with long polling intervals.
        return max(0, min(ceiling, min((e['due']-tick for e in self.entries.values()), default=ceiling)))


def setup_logging(cfg, data_dir):
    log_cfg = cfg.get('logging', {})
    level = getattr(logging, str(log_cfg.get('level', 'INFO')).upper(), logging.INFO)
    fmt = logging.Formatter('%(asctime)s %(levelname)s %(message)s', '%Y-%m-%d %H:%M:%S')
    LOG.setLevel(level)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    LOG.addHandler(console)
    path = Path(data_dir) / 'logs' / 'monitor.log'
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=int(log_cfg.get('max_size_mb', 10))*1024*1024, backupCount=int(log_cfg.get('backup_count', 3)), encoding='utf-8')
    handler.setFormatter(fmt)
    LOG.addHandler(handler)


def safe_error(exc):
    # Do not log raw request URLs, response bodies, headers or credentials.
    if isinstance(exc, SyncError):
        return str(exc)
    if isinstance(exc, requests.RequestException):
        # requests may wrap urllib3 ReadTimeoutError in ConnectionError during streaming.
        classes = set()
        todo = [exc]
        seen = set()
        while todo and len(seen) < 20:
            item = todo.pop()
            if not isinstance(item, BaseException) or id(item) in seen: continue
            seen.add(id(item)); classes.add(type(item).__name__)
            todo.extend([item.__cause__, item.__context__, *item.args])
        kind = type(exc).__name__
        if 'ReadTimeoutError' in classes or 'ReadTimeout' in classes: kind = 'ReadTimeout'
        labels = {'ReadTimeout':'读取响应超时，请检查网络或适当增大请求超时',
                  'ConnectTimeout':'建立连接超时，请检查网络、DNS 或代理',
                  'ProxyError':'代理连接失败，请检查代理地址及服务状态',
                  'SSLError':'TLS 证书校验失败，请检查证书与服务器时间',
                  'ConnectionError':'连接中断或不可达，请检查网络、DNS 或代理'}
        return f'网络请求异常: {kind}'+ ('（'+labels[kind]+'）' if kind in labels else '')
    return f'处理失败: {type(exc).__name__}'


def main():
    from process_lock import lock_exclusive
    config_path = os.environ.get('CONFIG_PATH', '/app/config.yaml')
    data_dir = Path(os.environ.get('DATA_DIR', '/data'))
    data_dir.mkdir(parents=True, exist_ok=True)
    with open(data_dir / '.lock', 'a') as lock:
        try:
            lock_exclusive(lock)
        except BlockingIOError:
            print('同一 data 目录已存在运行实例，拒绝重复启动', file=sys.stderr)
            return 1
        try:
            cfg = load_config(config_path,data_dir=data_dir)
            setup_logging(cfg, data_dir)
            dav = WebDAV(cfg['webdav'])
            gh = None
            state = State(data_dir / 'state.json')
        except Exception as exc:
            print(f'启动失败: {safe_error(exc)}', file=sys.stderr)
            return 1
        schedule = TaskSchedule()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: STOP.set())
        LOG.info('监控启动: %d 个任务，独立轮询策略', len(cfg['tasks']))
        try:
            while not STOP.is_set():
                schedule.refresh(cfg, time.monotonic())
                by_name = {task['name']: task for task in cfg['tasks']}
                for name in schedule.ready(time.monotonic()):
                    if STOP.is_set():
                        break
                    task = by_name[name]
                    attempt, policy, forced = schedule.begin(name)
                    try:
                        import profiles
                        scoped=profiles.scoped(cfg,task)
                        dav.session.close(); dav=WebDAV(scoped['webdav'],data_dir)
                        if gh: gh.session.close(); gh=None
                        if task.get('sync_type','github') == 'github': gh=GitHub(scoped['github'])
                        run_task(task, cfg, dav, gh, state, data_dir, force=forced)
                        schedule.finish(name, time.monotonic())
                    except Exception as exc:
                        LOG.error('[%s] 第 %d/%d 次: %s', name, attempt, policy['retry_count'], safe_error(exc))
                        if not schedule.retry(name, time.monotonic()):
                            schedule.finish(name, time.monotonic())
                STOP.wait(schedule.delay(time.monotonic()))
        finally:
            dav.session.close()
            if gh: gh.session.close()
            LOG.info('监控已停止')
    return 0


if __name__ == '__main__':
    sys.modules.setdefault('main',sys.modules[__name__])
    sys.exit(main())
