"""Install the fixed Monaco distribution into the writable project data directory."""
import base64
import hashlib
import hmac
import io
import re
import shutil
import tarfile
import tempfile
from pathlib import Path

import requests
import main as core

VERSION = '0.52.2'
REGISTRY = 'https://registry.npmjs.org/monaco-editor'
TARBALL = f'{REGISTRY}/-/monaco-editor-{VERSION}.tgz'
MAX_DOWNLOAD = 64 * 1024 * 1024
MAX_EXPANDED = 100 * 1024 * 1024


def ready(root):
    return (root / 'loader.js').is_file() and (root / 'editor/editor.main.js').is_file()


def download(url, limit):
    data = bytearray()
    with requests.get(url, timeout=(10, 30), stream=True, allow_redirects=False) as r:
        if r.status_code != 200:
            raise core.SyncError(f'Monaco 下载失败 HTTP {r.status_code}')
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data) > limit:
                raise core.SyncError('Monaco 下载文件超过大小限制')
    return bytes(data)


def install(root):
    import json
    root = Path(root)
    if ready(root):
        return
    try:
        meta = json.loads(download(f'{REGISTRY}/{VERSION}', 1024 * 1024))
        dist = meta['dist']
        integrity = dist['integrity']
        if meta.get('name') != 'monaco-editor' or meta.get('version') != VERSION or dist.get('tarball') != TARBALL or not re.fullmatch(r'sha512-[A-Za-z0-9+/=]+', integrity):
            raise core.SyncError('Monaco 官方包元数据校验失败')
        raw = download(TARBALL, MAX_DOWNLOAD)
        actual = 'sha512-' + base64.b64encode(hashlib.sha512(raw).digest()).decode('ascii')
        if not hmac.compare_digest(actual, integrity):
            raise core.SyncError('Monaco 压缩包完整性校验失败')
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.monaco-', dir=root.parent) as tmp:
            stage = Path(tmp) / 'vs'; stage.mkdir()
            total = 0; count = 0
            with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
                for m in archive:
                    if not m.name.startswith('package/min/vs/'):
                        if m.name == 'package/LICENSE' and m.isfile() and m.size < 1024*1024:
                            (stage/'LICENSE.txt').write_bytes(archive.extractfile(m).read())
                        continue
                    rel = m.name[len('package/min/vs/'):].rstrip('/')
                    if not rel: continue
                    if not re.fullmatch(r'[A-Za-z0-9_./-]+', rel) or any(x in ('', '.', '..') for x in rel.split('/')) or not (m.isdir() or m.isfile()):
                        raise core.SyncError('Monaco 包含不安全资源路径')
                    dest = stage / rel
                    if m.isdir(): dest.mkdir(parents=True, exist_ok=True); continue
                    total += m.size; count += 1
                    if total > MAX_EXPANDED or count > 5000 or m.size > 32*1024*1024:
                        raise core.SyncError('Monaco 解压大小超限')
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with dest.open('xb') as output, archive.extractfile(m) as source:
                        shutil.copyfileobj(source, output)
            if not ready(stage): raise core.SyncError('Monaco 包缺少必要资源')
            # Leave a previously installed directory untouched until validation completes.
            if root.exists():
                if root.is_symlink() or not root.is_dir(): raise core.SyncError('Monaco 资源目录无效')
                backup = Path(tmp) / 'old'; root.rename(backup)
                try: stage.rename(root)
                except Exception: backup.rename(root); raise
            else: stage.rename(root)
    except core.SyncError:
        raise
    except requests.RequestException as exc:
        raise core.SyncError('无法连接官方 npm 仓库，请检查服务器网络后重试；内置编辑器仍可使用') from exc
    except Exception as exc:
        raise core.SyncError('Monaco 安装失败，请检查资源包及 data 目录写入权限') from exc
