"""Authenticated console-to-sidecar bridge. No public TCP listener or extra dependencies."""
import http.client
import json
import socket
import os
import re
import stat
from urllib.parse import urlencode, unquote
import storage_manager
import profiles
import yaml
from pathlib import Path
import main as core
import markdown_preview

class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=150)
        self.socket_path = str(path)
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)

def handle(data_dir, obj):
    if obj.get('action') == 'preview':
        text = obj.get('text')
        if not isinstance(text, str) or len(text.encode('utf-8')) > 400000:
            raise core.SyncError('Markdown 内容无效或超过 400KB')
        return {'html': markdown_preview.render(text, joplin=True)}
    conn = UnixConnection(Path(data_dir) / "joplin" / "bridge.sock")
    try:
        conn.request("POST", "/api", body=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                     headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(30 * 1024 * 1024 + 1)
        if len(raw) > 30 * 1024 * 1024:
            raise core.SyncError("Joplin 响应过大")
        result = json.loads(raw)
        if response.status != 200:
            raise core.SyncError(str(result.get("error", "Joplin 操作失败"))[:500])
        return result
    except (FileNotFoundError, ConnectionRefusedError, PermissionError):
        if obj.get("action") == "status":
            return {"installed": False, "profiles": {}}
        raise core.SyncError("Joplin 组件未安装或未启动")
    except (OSError, ValueError, http.client.HTTPException):
        raise core.SyncError("Joplin 组件通信失败，请检查服务")
    finally:
        conn.close()

def download_backup(data_dir, target, name):
    if target not in ('webdav', 'server') or not isinstance(name, str) or not re.fullmatch(r'\d{13}-[a-f0-9]{12}\.jex', name):
        raise core.SyncError('备份路径无效')
    dirs = []
    fd = None
    try:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        dirs.append(os.open(data_dir, flags))
        for part in ('joplin', 'backups', target):
            dirs.append(os.open(part, flags, dir_fd=dirs[-1]))
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dirs[-1])
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise core.SyncError('备份文件无效')
        result = storage_manager.DownloadPayload()
        result.file.close()
        result.file = os.fdopen(fd, 'rb')
        fd = None
        result.size = info.st_size
        return result
    except OSError:
        raise core.SyncError('备份文件不存在或无法读取') from None
    finally:
        if fd is not None:
            os.close(fd)
        for directory in reversed(dirs):
            os.close(directory)

MAX_STREAM = 100 * 1024 * 1024
INLINE_MIME = re.compile(r'^(?:image/(?:png|jpeg|gif|webp)|audio/(?:mpeg|ogg|wav|mp4|webm|flac|x-wav)|video/(?:mp4|webm|ogg)|application/pdf)$')

def transfer_query(query, upload=False):
    keys = ('target', 'id', 'name', 'updated_time') if upload else ('target', 'id', 'resource')
    values = {k: query.get(k, [''])[0] for k in keys}
    if values['target'] not in ('webdav', 'server') or not re.fullmatch(r'[a-fA-F0-9]{32}', values['id']):
        raise core.SyncError('同步目标或笔记 ID 无效')
    if upload:
        if not re.fullmatch(r'\d{1,16}', values['updated_time']) or not values['name'] or len(values['name']) > 200 or re.search(r'[\x00-\x1f\x7f/\\]', values['name']):
            raise core.SyncError('文件名或笔记版本无效')
    elif not re.fullmatch(r'[a-fA-F0-9]{32}', values['resource']):
        raise core.SyncError('附件 ID 无效')
    return urlencode(values)

def bridge_error(response):
    try:
        return str(json.loads(response.read(65536)).get('error', 'Joplin 传输失败'))[:500]
    except (ValueError, OSError, http.client.HTTPException):
        return 'Joplin 传输失败'

def upload_stream(data_dir, query, source, size):
    if type(size) is not int or not 0 < size <= MAX_STREAM:
        raise core.SyncError('附件大小无效或超过 100 MiB')
    route = '/upload?' + transfer_query(query, upload=True)
    conn = UnixConnection(Path(data_dir) / 'joplin' / 'bridge.sock')
    conn.timeout = 330
    try:
        conn.putrequest('POST', route)
        conn.putheader('Content-Type', 'application/octet-stream')
        conn.putheader('Content-Length', str(size))
        conn.endheaders()
        remaining = size
        while remaining:
            part = source.read(min(1024 * 1024, remaining))
            if not part:
                raise core.SyncError('附件传输不完整')
            conn.send(part)
            remaining -= len(part)
        response = conn.getresponse()
        if response.status != 200:
            raise core.SyncError(bridge_error(response))
        raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise core.SyncError('附件响应过大')
        return json.loads(raw)
    except (OSError, ValueError, http.client.HTTPException):
        raise core.SyncError('附件传输失败，请检查组件和当前同步状态') from None
    finally:
        conn.close()

def open_resource(data_dir, query, byte_range=None):
    route = '/resource?' + transfer_query(query)
    conn = UnixConnection(Path(data_dir) / 'joplin' / 'bridge.sock')
    conn.timeout = 330
    try:
        headers = {}
        if byte_range:
            if len(byte_range) > 100 or not re.fullmatch(r'bytes=\d*-\d*', byte_range):
                raise core.SyncError('仅支持单段附件读取')
            headers['Range'] = byte_range
        conn.request('GET', route, headers=headers)
        response = conn.getresponse()
        if response.status not in (200, 206, 416):
            raise core.SyncError(bridge_error(response))
        kind = response.getheader('Content-Type', '')
        kind = kind if INLINE_MIME.fullmatch(kind) else 'application/octet-stream'
        name = unquote(response.getheader('X-Joplin-Name', 'attachment'))
        name = re.sub(r'[\x00-\x1f\x7f/\\]', '_', name)[:200] or 'attachment'
        length = response.getheader('Content-Length')
        if length is not None:
            if not length.isdigit() or int(length) > MAX_STREAM:
                raise core.SyncError('附件长度无效')
            length = int(length)
        return conn, response, kind, name, length
    except Exception:
        conn.close()
        raise


def handle_console(console, obj):
    action = obj.get('action')
    if action == 'webdav_profiles':
        with console.lock:
            cfg = yaml.safe_load(console.path().read_bytes())
            entries = [('default', cfg.get('webdav', {}))] + list(cfg.get('profiles', {}).get('webdav', {}).items())
            return {'items': [{'id': key, 'label': item.get('label') or ('默认 WebDAV' if key == 'default' else key), 'url': item.get('url', '')}
                              for key, item in entries if isinstance(item, dict) and item.get('url')]}
    if action in ('configure', 'test_connection') and obj.get('webdav_profile'):
        if obj.get('target') != 'webdav':
            raise core.SyncError('仅 WebDAV 同步目标支持连接组')
        ident = obj['webdav_profile']
        if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', ident):
            raise core.SyncError('WebDAV 连接组无效')
        directory = obj.get('directory', '')
        if not isinstance(directory, str) or len(directory) > 1500 or '\x00' in directory:
            raise core.SyncError('同步目录无效')
        with console.lock:
            cfg = yaml.safe_load(console.path().read_bytes())
            item = profiles.get(cfg, 'webdav', ident)
            base = item.get('url', '')
            if not base:
                raise core.SyncError('该 WebDAV 连接组没有地址')
            if not directory.strip('/'):
                raise core.SyncError('请选择非空 Joplin 专用目录；根目录请使用手动配置')
            address = core.source_url(base, directory)
            username = core.configured_secret(item, 'username', 'WEBDAV_USERNAME', required=False)
            password = core.configured_secret(item, 'password', 'WEBDAV_PASSWORD', required=False)
        if not username or not password:
            raise core.SyncError('请先在 WebDAV 连接组配置账号和密码')
        obj = {**obj, 'url': address, 'username': username, 'password': password}
    return handle(console.data, obj)
