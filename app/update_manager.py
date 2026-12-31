"""Restricted handoff to the independent host updater; never run Docker here."""
import json
import os
from pathlib import Path
import re
import tempfile
import time

VERSION = '1.14.152'


def render_console_version(template):
    # Keep the initial HTML and the update API on the running backend's version.
    return template.replace('data-current-version>—'.encode('utf-8'),
                            ('data-current-version>V' + VERSION).encode('utf-8'))


def clean_release_notes(value):
    if not isinstance(value, list):
        return []
    return [x.strip()[:80] for x in value[:3] if isinstance(x, str) and x.strip()]


def installed_release_notes():
    try:
        with Path(__file__).with_name('release_notes.json').open('rb') as f:
            raw = f.read(8193)
        if len(raw) > 8192:
            return []
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get('version') == VERSION:
            return clean_release_notes(obj.get('notes'))
    except (OSError, ValueError):
        pass
    return []


def state(data):
    data=Path(data)
    try:
        with (data/'update-status.json').open('rb') as f:
            raw=f.read(262145)
        if len(raw)>262144:raise ValueError('更新状态文件超出限制')
        result=json.loads(raw)
        if not isinstance(result,dict) or result.get('phase') not in ('checking','installing','available','package_required','ready','success','error','rolled_back') or not isinstance(result.get('heartbeat'),(int,float)):raise ValueError()
    except FileNotFoundError:
        return {'current':VERSION,'phase':'unconfigured','message':'Windows 升级服务尚未启动' if os.name=='nt' and os.getenv('IPSYNC_WINDOWS')=='1' else '未安装宿主机升级服务，请按首次安装说明启用'}
    except (OSError,ValueError):
        return {'current':VERSION,'phase':'offline','message':'更新状态文件暂不可读或内容不完整，请检查升级服务'}
    result={key:result[key] for key in ('phase','latest','sha','message','last_check','updated','heartbeat','check_mode','steps','failure','release_notes','release_notes_version') if key in result}
    result['current']=VERSION
    if result.get('latest') == VERSION:
        result['release_notes']=installed_release_notes()
    elif result.get('release_notes_version') == result.get('latest') and result.get('latest'):
        result['release_notes']=clean_release_notes(result.get('release_notes'))
    else:
        result['release_notes']=[]
    result.pop('release_notes_version', None)
    if time.time()-result.get('heartbeat',0)>1200:
        result.update(phase='offline',message='Windows 升级服务未响应，请检查托盘程序' if os.name=='nt' and os.getenv('IPSYNC_WINDOWS')=='1' else '宿主机升级服务未响应，请检查 systemd 服务')
        return result
    if (data/'update-request.json').exists():result['phase']='queued';result['message']='请求已提交，等待宿主机处理'
    return result


def request(data,obj):
    data=Path(data); action=obj.get('action'); current=state(data)
    if action not in ('check','install'):raise ValueError('未知更新操作')
    if current['phase'] in ('unconfigured','offline','queued','checking','installing'):raise ValueError('升级服务未安装或正在处理其他请求')
    payload={'action':action}
    if action=='install':
        sha=obj.get('sha')
        if current.get('phase')!='available' or not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{40}',sha) or current.get('sha')!=sha:
            raise ValueError('请先检查并确认可用版本')
        payload['sha']=sha
    payload['created']=int(time.time())
    with tempfile.NamedTemporaryFile(dir=data,mode='w',encoding='utf-8',delete=False) as f:
        temp=Path(f.name);json.dump(payload,f)
    try:
        # Atomic, non-overwriting queue; two clicks cannot replace a request.
        os.link(temp,data/'update-request.json')
    except FileExistsError:raise ValueError('已有更新请求正在等待处理')
    finally:temp.unlink(missing_ok=True)
    return state(data)
