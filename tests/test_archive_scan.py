"""Native SSH bulk scan and strict SFTP fallback preserve the legacy fingerprint."""
import hashlib
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import archive_backup as backup
import archive_scan
import server_storage as servers
from test_unified_server_picker import sftp_fixture


def legacy(storage,items,options):
    rows=[['options',options.get('compression_level',6),options.get('file_mode','compress'),options.get('exclude',[])]]
    total=0
    for p,_,e in backup.walk(storage,items,options.get('exclude',[])):
        if not e['directory']:total+=e['size']
        rows.append([p,e['directory'],e['size'],e['modified'],storage.remote.entry_token(p,e['directory'])])
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest(),total


def handler(calls):
    def exec_handler(channel,command):
        args=shlex.split(command.decode())
        # Run only the exact read-only helper on this isolated test fixture.
        if args[:3]!=['python3','-c',archive_scan.REMOTE_SCAN] or len(args)!=4:return False
        calls.append(args)
        def run():
            try:
                result=subprocess.run([sys.executable,*args[1:]],capture_output=True,timeout=10)
                if result.stdout:channel.sendall(result.stdout)
                if result.stderr:channel.sendall_stderr(result.stderr)
                channel.send_exit_status(result.returncode)
            except Exception:
                try:channel.send_exit_status(1)
                except Exception:pass
            finally:channel.close()
        threading.Thread(target=run,daemon=True).start()
        return True
    return exec_handler


def settings(root,port,fingerprint):
    return dict(protocol='sftp',root=str(root),host='127.0.0.1',port=port,
                username='fixture',password='fixture-password',timeout=5,fingerprint=fingerprint)


def test_real_ssh_bulk_scan_matches_existing_signature_and_detects_changes(tmp_path):
    root=tmp_path/'root';root.mkdir();d=root/'数据';d.mkdir()
    (d/'empty').mkdir();(d/'cache').mkdir();(d/'cache'/'ignored').write_text('cache')
    # Quotes, spaces, Unicode and excluded nested names exercise exact shell and JSON handling.
    for i in range(120): (d/f"file '{i}.txt").write_text(str(i))
    (d/'ignored.log').write_text('log')
    (d/'empty'/'nested').write_text('content')
    items=[{'path':'数据','directory':True}]
    opts={'exclude':['cache','*.log']}
    calls=[]
    with sftp_fixture(root.resolve(),exec_handler=handler(calls)) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
        with servers.Remote(settings(root,port,fingerprint),tmp_path) as remote:
            storage=SimpleNamespace(kind='server',remote=remote)
            expected=legacy(storage,items,opts)
            with patch.object(remote.conn,'lstat',wraps=remote.conn.lstat) as lstat,patch.object(remote.conn,'listdir_attr',wraps=remote.conn.listdir_attr) as listing:
                assert backup.scan_source(storage,items,opts)==expected
                # One SSH command; metadata signatures computed at the source.
                assert len(calls)==1
                assert listing.call_count==0 and lstat.call_count<=8
            # Unsupported/restricted shell fallback also avoids per-file LSTAT.
            remote._archive_scan_native=False
            with patch.object(remote.conn,'lstat',wraps=remote.conn.lstat) as lstat,patch.object(remote.conn,'listdir_attr',wraps=remote.conn.listdir_attr) as listing:
                assert backup.scan_source(storage,items,opts)==expected
                assert listing.call_count==2 and lstat.call_count<15
            remote._archive_scan_native=True
            (d/'file \'0.txt').write_text('new and longer')
            changed=backup.scan_source(storage,items,opts)
            assert changed!=expected and changed==legacy(storage,items,opts)
            with pytest.raises(backup.SourceNotStable):backup.scan_source(storage,items,{**opts,'stable_seconds':3600})


def test_shell_unavailable_falls_back_and_special_files_are_not_silently_ignored(tmp_path):
    root=tmp_path/'root';root.mkdir();d=root/'folder';d.mkdir();(d/'empty').mkdir()
    items=[{'path':'folder','directory':True}]
    with sftp_fixture(root.resolve()) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
        with servers.Remote(settings(root,port,fingerprint),tmp_path) as remote:
            storage=SimpleNamespace(kind='server',remote=remote)
            assert backup.scan_source(storage,items,{})==legacy(storage,items,{})
            assert remote._archive_scan_native is False
            (d/'link').symlink_to(root/'outside')
            with pytest.raises(backup.core.SyncError,match='特殊文件'):
                backup.scan_source(storage,items,{})


def test_native_result_mismatch_cannot_skip_backup(tmp_path):
    calls=[];root=tmp_path/'root';root.mkdir();d=root/'folder';d.mkdir();(d/'a').write_text('a')
    items=[{'path':'folder','directory':True}]
    def mismatched(channel,command):
        # An SSH namespace with an unrelated root identity must never be trusted.
        calls.append(command)
        def run():
            channel.sendall(b'["result","' + b'0'*64 + b'",0,1,null,[[16877,0,0,0,0]],null]\n')
            channel.send_exit_status(0);channel.close()
        threading.Thread(target=run,daemon=True).start();return True
    with sftp_fixture(root.resolve(),exec_handler=mismatched) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
        with servers.Remote(settings(root,port,fingerprint),tmp_path) as remote:
            storage=SimpleNamespace(kind='server',remote=remote)
            actual=backup.scan_source(storage,items,{})
            assert actual==legacy(storage,items,{}) and actual[0]!='0'*64
            assert remote._archive_scan_native is False and len(calls)==1
