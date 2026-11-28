"""Authenticated console-to-sidecar bridge. No public TCP listener or extra dependencies."""
import http.client
import json
import socket
import os
import re
import stat
import storage_manager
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
