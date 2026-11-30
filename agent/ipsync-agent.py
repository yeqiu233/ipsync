#!/usr/bin/env python3
"""Optional independent, uncompressed peer sync service for Debian/Ubuntu.

Uses Syncthing's device-authenticated peer protocol rather than inventing
another network protocol. The IP Sync web service is not required.
"""
import argparse
import contextlib
import copy
import fcntl
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

STATE=Path('/var/lib/ipsync-agent')
USER='ipsync-agent'
UNIT='ipsync-agent.service'
UNIT_PATH=Path('/etc/systemd/system')/UNIT
CONFIG=STATE/'config.xml'
ID_FILE=STATE/'device-id'
ID_RE=re.compile(r'(?:[A-Z2-7]{7}-){7}[A-Z2-7]{7}')
FOLDER_RE=re.compile(r'[A-Za-z0-9_-]{1,64}')

def fail(message):raise ValueError(message)

def run(*args,check=True,**kwargs):
    return subprocess.run(args,check=check,**kwargs)

def set_text(node,key,value):
    child=node.find(key)
    if child is None:child=ET.SubElement(node,key)
    child.text=str(value)

def replace_children(node,key,values):
    for child in node.findall(key):node.remove(child)
    for value in values:ET.SubElement(node,key).text=value

def harden(root,listen):
    gui=root.find('gui')
    if gui is None:gui=ET.SubElement(root,'gui')
    gui.set('enabled','false');set_text(gui,'address','127.0.0.1:8385')
    options=root.find('options')
    if options is None:options=ET.SubElement(root,'options')
    replace_children(options,'listenAddress',[listen])
    for key in ('globalAnnounceEnabled','localAnnounceEnabled','relaysEnabled','natEnabled','startBrowser','crashReportingEnabled'):
        set_text(options,key,'false')
    set_text(options,'urAccepted','-1');set_text(options,'autoUpgradeIntervalH','0')
    for device in root.findall('device'):
        device.set('compression','never');device.set('introducer','false')
        set_text(device,'autoAcceptFolders','false')

def address(value):
    v=urlsplit(value)
    if v.scheme!='tcp' or not v.hostname or v.port is None or not 1<=v.port<=65535 or v.username or v.password or v.path or v.query or v.fragment:
        fail('地址格式为 tcp://服务器IP:22001（IPv6 使用方括号）')
    if not re.fullmatch(r'[A-Za-z0-9.:%_-]+',v.hostname):fail('连接地址无效')
    return value

def add_peer(root,local,ident,addr,name):
    if not ID_RE.fullmatch(ident) or ident==local:fail('远端设备 ID 无效或为本机')
    addr=address(addr)
    device=next((d for d in root.findall('device') if d.get('id')==ident),None)
    if device is None:device=ET.SubElement(root,'device',{'id':ident})
    device.set('name',name or ident[:7]);device.set('compression','never');device.set('introducer','false')
    replace_children(device,'address',[addr])
    set_text(device,'autoAcceptFolders','false');set_text(device,'paused','false')

def add_folder(root,local,ident,path,peers):
    if not FOLDER_RE.fullmatch(ident):fail('组 ID 仅允许字母、数字、下划线及短横线')
    if any(f.get('id')==ident for f in root.findall('folder')):fail('组已存在；不自动重置已有组')
    known={d.get('id') for d in root.findall('device')}
    if not peers or len(set(peers))!=len(peers) or local in peers or any(p not in known for p in peers):
        fail('请先登记所有远端设备 ID')
    path=Path(path)
    if not path.is_absolute() or path==Path('/') or not path.is_dir() or path.resolve()!=path:
        fail('目录必须是已存在的绝对路径，不允许符号链接')
    if path.is_relative_to(STATE) or STATE.is_relative_to(path):
        fail('禁止同步代理数据目录')
    for f in root.findall('folder'):
        other=Path(f.get('path','')).expanduser().resolve()
        if path.is_relative_to(other) or other.is_relative_to(path):fail('同步目录重叠')
    default=root.find('defaults/folder')
    folder=copy.deepcopy(default) if default is not None else ET.Element('folder')
    folder.attrib.update(id=ident,label=ident,path=str(path),type='sendreceive',rescanIntervalS='300',fsWatcherEnabled='true',fsWatcherDelayS='2',ignorePerms='true')
    for child in folder.findall('device'):folder.remove(child)
    for device in [local,*peers]:ET.SubElement(folder,'device',{'id':device})
    for child in folder.findall('versioning'):folder.remove(child)
    version=ET.SubElement(folder,'versioning',{'type':'simple'})
    ET.SubElement(version,'param',{'key':'keep','val':'5'})
    ET.SubElement(version,'param',{'key':'cleanoutDays','val':'30'})
    set_text(folder,'syncOwnership','false');set_text(folder,'sendOwnership','false')
    set_text(folder,'syncXattrs','false');set_text(folder,'sendXattrs','false')
    root.append(folder)

def write_config(root):
    account=pwd.getpwnam(USER)
    fd,tmp=tempfile.mkstemp(prefix='.config-',dir=STATE)
    try:
        with os.fdopen(fd,'wb') as out:
            ET.ElementTree(root).write(out,encoding='utf-8',xml_declaration=True)
            out.flush();os.fsync(out.fileno())
        os.chown(tmp,account.pw_uid,account.pw_gid)
        os.chmod(tmp,0o600)
        os.replace(tmp,CONFIG)
    finally:
        with contextlib.suppress(FileNotFoundError):os.unlink(tmp)

def active():return run('systemctl','is-active','--quiet',UNIT,check=False).returncode==0

def edit(action):
    if not CONFIG.is_file() or CONFIG.is_symlink() or not ID_FILE.is_file():fail('请先安装代理')
    was_active=active()
    if was_active:run('systemctl','stop',UNIT)
    try:
        root=ET.parse(CONFIG).getroot()
        action(root,ID_FILE.read_text().strip())
        listen=root.findtext('options/listenAddress','tcp://0.0.0.0:22001')
        harden(root,listen);write_config(root)
    finally:
        if was_active:run('systemctl','start',UNIT)

def install(listen):
    listen=address(listen)
    if STATE.is_symlink():fail('禁止代理目录符号链接')
    if CONFIG.exists() or UNIT_PATH.exists():fail('代理已安装或存在旧配置，请勿覆盖')
    if not shutil.which('systemctl') or not shutil.which('apt-get'):fail('仅支持 systemd Debian/Ubuntu')
    run('apt-get','update')
    run('apt-get','install','-y','syncthing')
    try:account=pwd.getpwnam(USER)
    except KeyError:
        run('useradd','--system','--home-dir',str(STATE),'--shell','/usr/sbin/nologin',USER)
        account=pwd.getpwnam(USER)
    if account.pw_uid==0:fail('独立代理禁止使用 root 身份运行')
    if STATE.exists() and (STATE.is_symlink() or not STATE.is_dir() or any(STATE.iterdir())):fail('代理数据目录已存在且非空')
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True);os.chown(STATE,account.pw_uid,account.pw_gid);os.chmod(STATE,0o700)
    binary=shutil.which('syncthing')
    if not binary:fail('未找到 Syncthing')
    prefix=['runuser','-u',USER,'--',binary]
    result=run(*prefix,'generate','--home='+str(STATE),'--no-port-probing',check=False)
    if result.returncode!=0 and not CONFIG.exists():
        run(*prefix,'-generate='+str(STATE),'-no-port-probing')
    root=ET.parse(CONFIG).getroot()
    devices=root.findall('device')
    if len(devices)!=1 or not ID_RE.fullmatch(devices[0].get('id','')):fail('无法确定本机设备 ID')
    local=devices[0].get('id')
    for folder in root.findall('folder'):root.remove(folder)
    harden(root,listen);write_config(root)
    ID_FILE.write_text(local+'\n');os.chmod(ID_FILE,0o600)
    service='''[Unit]
Description=IP Sync independent peer agent (Syncthing)
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
User=ipsync-agent
Group=ipsync-agent
UMask=0077
ExecStart={binary} --home={state} --no-browser --no-restart
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
[Install]
WantedBy=multi-user.target
'''.format(binary=binary,state=STATE)
    with UNIT_PATH.open('x') as out:out.write(service)
    run('systemctl','daemon-reload')
    run('systemctl','enable','--now',UNIT)
    print('设备 ID：'+local)

def main():
    parser=argparse.ArgumentParser(description='IP Sync 独立节点管理（Syncthing 引擎）')
    subs=parser.add_subparsers(dest='action',required=True)
    p=subs.add_parser('install');p.add_argument('--listen',default='tcp://0.0.0.0:22001')
    p=subs.add_parser('peer');p.add_argument('id');p.add_argument('address');p.add_argument('--name',default='')
    p=subs.add_parser('folder');p.add_argument('id');p.add_argument('path');p.add_argument('peers',nargs='+');p.add_argument('--accept-deletions',action='store_true')
    for action in ('id','status','start','stop','logs'):subs.add_parser(action)
    args=parser.parse_args()
    if os.geteuid()!=0:fail('请使用 root 或 sudo 执行节点管理')
    # Serialize configuration updates and prevent two administrators
    # from editing the same stopped service at once.
    with open('/run/ipsync-agent.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.action=='install':install(args.listen)
        elif args.action=='peer':edit(lambda root,local:add_peer(root,local,args.id.upper(),args.address,args.name))
        elif args.action=='folder':
            if not args.accept_deletions:fail('独立代理会传播文件删除；核对目录后增加 --accept-deletions')
            path=Path(args.path)
            for flag in ('-r','-w','-x'):
                run('runuser','-u',USER,'--','test',flag,str(path))
            edit(lambda root,local:add_folder(root,local,args.id,path,[p.upper() for p in args.peers]))
        elif args.action=='id':print(ID_FILE.read_text().strip())
        elif args.action=='logs':run('journalctl','-u',UNIT,'-n','80','--no-pager')
        else:run('systemctl',args.action,UNIT,check=False)

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,subprocess.CalledProcessError,ET.ParseError) as exc:
        raise SystemExit('操作失败：'+str(exc))
