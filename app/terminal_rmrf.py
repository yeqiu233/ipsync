"""Explicit SSH command deletion for the currently selected terminal files.

The HTTP browser never supplies a shell command or absolute filesystem path.
A one-use plan captures top-level SFTP attributes and remote device/inode,
then the server constructs a guarded, shell-quoted command. No PTY input,
silent fallback to another delete mode, recursive SFTP scan, or auto-retry.
"""
import errno
import fnmatch
import posixpath
import re
import secrets
import shlex
import stat
import time

import main as core
import ssh_deadline

MAX_ITEMS=200
MAX_COMMAND=64*1024
PLAN_SECONDS=180
RUN_SECONDS=1200
STAT_FORMAT='%d:%i:%f:%s:%Y:%Z:%u:%g'
STAT_ID=re.compile(r'[0-9]+:[0-9]+:[0-9a-fA-F]+:[0-9]+:-?[0-9]+:-?[0-9]+:[0-9]+:[0-9]+')
PROTECTED={'/','/bin','/sbin','/usr','/etc','/boot','/lib','/lib32','/lib64','/libx32','/dev','/proc','/sys','/run','/var','/home','/root','/mnt','/media','/tmp','/opt','/srv'}
VIRTUAL=('/dev/','/proc/','/sys/','/run/')
PROTECTED_NAMES=('.ipsync-sync-workspace-*','.ipsync-sync-history*','.ipsync-sync-guard-*','.ipsync-sync-*.part','.ipsync-archive-*.part','.ipsync-archive-guard-*','IPSync-*恢复-*','IPSync-解压暂存-*')


def fail(message):
    raise core.SyncError(message)


def stopped(stop):
    if stop():fail('SSH 会话已结束或登录失效')


def _select(remote,items,stop):
    import file_workspace as ws
    if not remote.sftp or not remote.ssh:fail('命令式删除仅支持 SSH/SFTP')
    if not isinstance(items,list) or not 1<=len(items)<=MAX_ITEMS:fail('请选择1至200个文件或目录')
    root=remote.cfg['root']
    if not isinstance(root,str) or not root.startswith('/') or posixpath.normpath(root)!=root or any(ord(c)<32 or ord(c)==127 for c in root):
        fail('服务器根目录无效')
    remote.validate_root()
    rows=[];seen=set()
    for item in items:
        stopped(stop)
        if not isinstance(item,dict) or type(item.get('directory')) is not bool:fail('请选择有效文件或目录')
        value=item.get('path');p=ws.path(value)
        # Unlike generic browse normalization, do not accept absolute paths,
        # trailing separators, or a normalized variant of the chosen name.
        if not p or p!=value or p in seen:fail('文件路径无效、重复或指向根目录')
        seen.add(p);absolute=remote.absolute(p)
        if (absolute!=posixpath.join(root,p) or absolute==root or
            posixpath.commonpath((root,absolute))!=root or absolute in PROTECTED or
            absolute.startswith(VIRTUAL) or any(ws.internal_name(x) or any(fnmatch.fnmatchcase(x,n) for n in PROTECTED_NAMES) for x in absolute.split('/'))):
            fail('禁止删除根目录、关键系统目录或内部保护路径')
        info=remote.sftp_attributes(p,directory=item['directory'])
        if info is None or not (stat.S_ISDIR(info.st_mode) if item['directory'] else stat.S_ISREG(info.st_mode)):
            fail('目标不存在或包含不支持的路径类型')
        attrs=tuple(getattr(info,k,None) for k in ('st_mode','st_size','st_mtime','st_uid','st_gid'))
        rows.append({'path':p,'absolute':absolute,'directory':item['directory'],'attrs':attrs})
    if any(a['directory'] and b['path'].startswith(a['path']+'/') for a in rows for b in rows):
        fail('禁止同时选择目录和其中的子项')
    return rows


def _mount_table_guard(absolute):
    # Linux mountinfo encodes spaces, tabs, newlines and backslashes in field
    # five. The selected path rejects control characters and backslashes;
    # encode spaces exactly and compare the mount target/prefix literally.
    encoded=absolute.replace(' ',r'\040')
    awk='BEGIN { p=ENVIRON["IPSYNC_MOUNT_PATH"] } NF<10 { bad=1 } $5==p || index($5,p "/")==1 { found=1 } END { exit (!NR || bad || found) ? 1 : 0 }'
    return 'command env IPSYNC_MOUNT_PATH='+shlex.quote(encoded)+' awk '+shlex.quote(awk)+' /proc/self/mountinfo'


def _guard(row):
    parent,name=posixpath.split(row['absolute']);operand=shlex.quote('./'+name)
    # Anchor at the physical parent directory. A symlink swap in its ancestors
    # between SFTP validation and SSH exec cannot redirect rm to another tree.
    enter='cd -P '+shlex.quote(parent)+' && [ "$(pwd -P)" = '+shlex.quote(parent)+' ]'
    kind='-d' if row['directory'] else '-f'
    verify=enter+' && [ ! -L '+operand+' ] && [ '+kind+' '+operand+' ]'
    # GNU rm's --one-file-system uses the operand as its initial device and
    # does not detect same-device bind mounts. Reject a mounted operand and
    # any nested mount before deletion as well as checking the device.
    verify+=' && parent_dev=$(command stat -c %d -- .) && target_dev=$(command stat -c %d -- '+operand+') && [ "$parent_dev" = "$target_dev" ]'
    # util-linux mountpoint returns 32 for an ordinary non-mount path. Zero,
    # unsupported syntax, a missing utility, or any other error is unsafe.
    verify+=' && ( mount_status=0; command mountpoint -q -- '+operand+' || mount_status=$?; [ "$mount_status" -eq 32 ] )'
    verify+=' && '+_mount_table_guard(row['absolute'])
    inspect='command stat -c '+shlex.quote(STAT_FORMAT)+' -- '+operand
    return verify,inspect,operand


def _script(rows,execute=False):
    lines=['LC_ALL=C; export LC_ALL']
    if execute:
        # Validate every chosen identity before mutating any of them. The local
        # find guard only protects hidden IP Sync data, without transmitting
        # descendant names/statistics over SFTP or following symlinks.
        for row in rows:
            check,inspect,operand=_guard(row)
            check+=' && [ "$('+inspect+')" = '+shlex.quote(row['identity'])+' ]'
            if row['directory']:
                patterns=' -o '.join('-name '+shlex.quote(pattern) for pattern in PROTECTED_NAMES)
                check+=' && protected=$(command find -P '+operand+' -xdev \\( '+patterns+' \\) -print -quit) && [ -z "$protected" ]'
            lines.append('('+check+') || exit 22')
        for i,row in enumerate(rows,1):
            check,inspect,operand=_guard(row)
            check+=' && [ "$('+inspect+')" = '+shlex.quote(row['identity'])+' ]'
            # Do not traverse submounts. If the remote rm lacks this safety
            # option, report failure rather than silently opting out.
            command=check+' && command rm -rf --one-file-system -- '+operand+' && [ ! -e '+operand+' ] && [ ! -L '+operand+' ]'
            lines.append('('+command+') || exit 23')
            lines.append("printf '%s\\n' "+shlex.quote('DONE '+str(i)))
    else:
        for row in rows:
            check,inspect,_=_guard(row)
            lines.append('('+check+' && '+inspect+') || exit 22')
    command='\n'.join(lines)
    if len(command.encode('utf-8'))>MAX_COMMAND:fail('所选路径过多或过长，请分批删除')
    return command


def _run(remote,command,stop,seconds):
    """Bound acknowledgement, output and channel lifetime. Never replay a write."""
    ch=None;watch=None;out=bytearray()
    try:
        stopped(stop)
        transport=remote.ssh.get_transport()
        ch=transport.open_session(timeout=min(15,remote.cfg['timeout']));ch.settimeout(10)
        watch=ssh_deadline.Watch(ch,seconds,stop)
        ch.exec_command(command);ch.shutdown_write()
        while not watch.expired.is_set():
            stopped(stop)
            if ch.recv_ready():
                out.extend(ch.recv(16384))
                if len(out)>MAX_COMMAND:fail('远程删除应答异常，操作结果需刷新核对')
            # Drain bounded chunks from stderr; do not expose untrusted shell
            # output or user-specific command strings to console logs.
            if ch.recv_stderr_ready():ch.recv_stderr(16384)
            if ch.exit_status_ready() and not ch.recv_ready() and not ch.recv_stderr_ready():
                code=ch.recv_exit_status()
                if watch.expired.is_set():break
                stopped(stop)
                return code,out.decode('utf-8','strict')
            time.sleep(.035)
        fail('SSH 命令超时或会话关闭，操作结果需刷新核对，未自动重试')
    except core.SyncError:raise
    except Exception as exc:fail('SSH 命令应答失败（'+type(exc).__name__+'），请刷新核对，未自动重试')
    finally:
        if watch:watch.finish()
        if ch:
            try:ch.close()
            except Exception:pass


def handle(session,obj,remote,stop):
    if obj.get('profile_id')!=session['profile_id']:fail('当前文件存储与 SSH 主机不一致')
    stopped(stop)
    if obj['action']=='rmrf_plan':
        session.pop('rmrf_plan',None)
        rows=_select(remote,obj.get('items'),stop)
        code,raw=_run(remote,_script(rows),stop,max(15,min(120,remote.cfg['timeout']*2)))
        identities=raw.splitlines()
        if code or len(identities)!=len(rows) or any(STAT_ID.fullmatch(x) is None for x in identities):
            fail('身份、挂载点或路径核验不通过；需要 Linux stat、util-linux mountpoint 及 mountinfo，禁止删除挂载目录')
        for row,identity in zip(rows,identities):row['identity']=identity
        # Enforce execution command size now, before giving the user a plan.
        _script(rows,execute=True)
        token=secrets.token_urlsafe(24)
        session['rmrf_plan']={'token':token,'expires':time.monotonic()+PLAN_SECONDS,'rows':rows}
        return {'token':token,'count':len(rows),'items':[{'path':r['absolute'],'directory':r['directory']} for r in rows],
                'native_recursive':any(r['directory'] for r in rows)}
    if obj['action']!='rmrf_delete':fail('未知命令式删除操作')
    token=obj.get('token');plan=session.get('rmrf_plan')
    if obj.get('confirm') is not True or obj.get('permanent_confirm') is not True or not isinstance(token,str) or not plan or token!=plan['token'] or time.monotonic()>=plan['expires']:
        fail('删除授权已失效，请重新选择并确认')
    # Consume the exact one-use plan before touching any file. Execution takes
    # no path or command arguments from the browser.
    session.pop('rmrf_plan',None)
    planned=plan['rows']
    rows=_select(remote,[{'path':r['path'],'directory':r['directory']} for r in planned],stop)
    if any(row!={k:v for k,v in old.items() if k!='identity'} for row,old in zip(rows,planned)):
        fail('文件或目录属性已变化，请刷新后重新确认')
    code,raw=_run(remote,_script(planned,execute=True),stop,RUN_SECONDS)
    done=raw.splitlines();count=len(done)
    if count>len(rows) or done!=['DONE '+str(i) for i in range(1,count+1)]:
        fail('SSH 命令应答异常，未确认删除结果，请刷新核对')
    if code or count!=len(rows):
        message='目标已变化、含内部保护数据或挂载点，或远程主机不支持必要安全参数' if code==22 else 'rm -rf 执行失败（远程命令可能不支持 --one-file-system 或 --）；当前项目可能已部分删除'
        fail('已确认删除 '+str(count)+'/'+str(len(rows))+' 项；'+message+'。请刷新核对，未自动重试')
    for row in rows:
        stopped(stop)
        try:remote.conn.lstat(row['absolute'])
        except OSError as exc:
            if exc.errno==errno.ENOENT:continue
            fail('远程删除结果无法核对，请刷新检查，未自动重试')
        fail('远程删除后目标仍存在，请刷新核对')
    return {'ok':True,'count':count}
