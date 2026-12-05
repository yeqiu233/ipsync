"""On-demand, read-only TLDR command examples (CC BY 4.0).
Source: https://github.com/tldr-pages/tldr . No command is executed here.
"""
import re
import threading
import time
from collections import OrderedDict
import requests
import json
import os
from pathlib import Path
import tempfile
import main as core

BASE = 'https://raw.githubusercontent.com/tldr-pages/tldr/main/'
MAX_PAGE = 128 * 1024
CACHE_TTL = 12 * 3600
_cache = OrderedDict()
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(3)
RELATED = {
    'docker': ['docker-compose','docker-ps','docker-run','docker-exec','docker-logs','docker-images','docker-pull','docker-build','docker-volume','docker-network','docker-inspect','docker-system'],
    'git': ['git-status','git-log','git-branch','git-checkout','git-switch','git-add','git-commit','git-pull','git-push'],
    'kubectl': ['kubectl-get','kubectl-describe','kubectl-logs','kubectl-exec','kubectl-apply'],
    'systemctl': ['journalctl','systemd-analyze'],
}

def slug(value):
    if not isinstance(value,str) or len(value)>100:
        raise core.SyncError('请输入命令名称，例如 docker 或 docker compose')
    value=re.sub(r'\s+','-',value.strip().lower())
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.+-]{0,79}',value) or '..' in value:
        raise core.SyncError('仅支持命令名称或子命令，例如 docker compose')
    return value

def parse_page(content, name):
    examples=[];description=''
    for line in content.splitlines():
        line=line.strip()
        if line.startswith('- '):
            description=line[2:].rstrip(':：').strip()
        elif line.startswith('\x60') and line.endswith('\x60') and description:
            command=line.strip('\x60').strip()
            if not command or len(command)>8192:
                description='';continue
            # Render TLDR option alternatives as the long form; preserve literal braces.
            command=re.sub(r'\{\{\[([^\]\n]+)\]\}\}',lambda m:m.group(1).split('|')[-1],command)
            command=re.sub(r'\{\{(.*?)\}\}',r'\1',command)
            command=command.replace(r'\{\{','{{').replace(r'\}\}','}}')
            examples.append({'name':description[:200],'command':command,'page':name})
            description=''
            if len(examples)>=32:break
    return examples

def get_page(name,data_dir=None):
    now=time.monotonic()
    with _lock:
        entry=_cache.get(name)
        if entry and now-entry[0]<CACHE_TTL:
            _cache.move_to_end(name);return entry[1]
    cached=None
    if data_dir is not None:
        cached=Path(data_dir)/'terminal-command-cache.json'
        try:
            if cached.stat().st_size<=4*1024*1024:
                with cached.open(encoding='utf-8') as f:disk=json.load(f)
                item=disk.get(name)
                if isinstance(item,dict) and time.time()-CACHE_TTL<item.get('time',0)<=time.time() and isinstance(item.get('result'),dict):return item['result']
        except (OSError,ValueError,TypeError,AttributeError):pass
    # Fixed host and constrained slug. Never accept a URL from the client.
    if not _slots.acquire(blocking=False):
        raise core.SyncError('命令库查询繁忙，请稍后再试')
    try:
        result=None
        for locale,platform in [('zh','common'),('zh','linux'),('en','common'),('en','linux')]:
            folder='pages.zh' if locale=='zh' else 'pages'
            relative=f'{folder}/{platform}/{name}.md'
            try:
                with requests.get(BASE+relative,timeout=(4,7),stream=True,allow_redirects=False,headers={'Accept':'text/plain'}) as response:
                    if response.status_code==404:continue
                    response.raise_for_status()
                    if response.status_code!=200:raise core.SyncError('网络命令库返回异常')
                    data=bytearray()
                    for chunk in response.iter_content(8192):
                        data.extend(chunk)
                        if len(data)>MAX_PAGE:raise core.SyncError('命令示例文件过大')
                examples=parse_page(data.decode('utf-8'),name)
                if examples:
                    result={'examples':examples,'language':locale,'source':'https://github.com/tldr-pages/tldr/blob/main/'+relative};break
            except (requests.RequestException,UnicodeError):
                raise core.SyncError('无法连接网络命令库，请检查 IP Sync 服务器的网络或稍后重试')
        if result is None:result={'examples':[],'language':'','source':'https://github.com/tldr-pages/tldr'}
        with _lock:
            _cache[name]=(time.monotonic(),result);_cache.move_to_end(name)
            while len(_cache)>128:_cache.popitem(last=False)
            if cached is not None:
                temp=None
                try:
                    disk={}
                    if cached.exists() and cached.stat().st_size<=4*1024*1024:
                        with cached.open(encoding='utf-8') as f:disk=json.load(f)
                    if not isinstance(disk,dict):disk={}
                    disk[name]={'time':time.time(),'result':result}
                    while len(disk)>128:disk.pop(next(iter(disk)))
                    raw=json.dumps(disk,ensure_ascii=False).encode()
                    if len(raw)<=4*1024*1024:
                        with tempfile.NamedTemporaryFile(dir=cached.parent,delete=False) as f:temp=Path(f.name);f.write(raw)
                        os.replace(temp,cached)
                except (OSError,ValueError,TypeError):pass
                finally:
                    if temp:temp.unlink(missing_ok=True)
        return result
    finally:_slots.release()

def lookup(obj,data_dir=None):
    if set(obj)!={'query'}:raise core.SyncError('命令查询参数无效')
    name=slug(obj['query'])
    result=get_page(name,data_dir)
    related=RELATED.get(name,RELATED.get(name.split('-')[0],[]))
    return {**result,'query':name,'related':[x for x in related if x!=name],'license':'CC BY 4.0'}
