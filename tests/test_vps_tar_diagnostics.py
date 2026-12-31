"""VPS tar diagnostics and a fresh compression retry through the real scheduler."""
import io
import shlex
import subprocess
import threading
import tarfile
from unittest.mock import patch
import pytest
import archive_backup as backup
import server_storage as servers
from test_unified_server_picker import sftp_fixture
from test_unified_scheduler import console, archive, local, call, job, wait_for


def test_tar_diagnostics_are_specific_and_bounded():
    changed=backup.VpsTarError(1,b'tar: ./data/live.db: file changed as we read it\n')
    assert changed.source_changed and 'live.db' in str(changed) and '源文件发生变化' in str(changed)
    denied=backup.VpsTarError(2,b'tar: ./data/private: Cannot open: Permission denied\n')
    assert not denied.source_changed and '读取权限' in str(denied)
    compressor=backup.VpsTarError(1,b'pigz: abort: write error\ntar: Child returned status 1\n')
    assert compressor.compressor_error and not compressor.source_changed
    unknown=backup.VpsTarError(1,b'')
    assert not unknown.source_changed and '不能仅凭退出码确定' in str(unknown)
    safe=backup.VpsTarError(2,b'tar: token=secret-password https://example.test/?key=hidden\n'+b'other output'*1000)
    assert 'secret-password' not in str(safe) and 'key=hidden' not in str(safe)
    assert len(str(safe))<500


@pytest.mark.parametrize('persistent',[False,True])
def test_source_change_retry_never_publishes_failed_tar(persistent):
    with console() as (case,worker):
        root=(case.data/'vps').resolve();root.mkdir()
        (root/'data').mkdir();(root/'data'/'live.txt').write_text('valid final data')
        dest=case.data/'unified-files';dest.mkdir(exist_ok=True)
        commands=[]
        def shell(channel,command):
            args=shlex.split(command.decode())
            if args[:4]!=['LC_ALL=C','tar','-cf','-']:return False
            assert args[-3:]==['-C',str(root),'./data']
            commands.append(args)
            def send():
                try:
                    if len(commands)==1 or persistent:
                        # A failed command may already have emitted partial tar
                        # bytes. They must not become part of the fresh archive.
                        channel.sendall(b'INVALID FIRST ATTEMPT')
                        channel.sendall_stderr(b'tar: ./data/live.txt: file changed as we read it\n')
                        channel.send_exit_status(1)
                    else:
                        result=subprocess.run(args[1:],capture_output=True,timeout=10)
                        channel.sendall(result.stdout)
                        if result.stderr:channel.sendall_stderr(result.stderr)
                        channel.send_exit_status(result.returncode)
                finally:channel.close()
            threading.Thread(target=send,daemon=True).start();return True
        with sftp_fixture(root,exec_handler=shell) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
            cfg=dict(label='SFTP',protocol='sftp',category='server',host='127.0.0.1',port=port,username='fixture',password='fixture-password',root=str(root),timeout=5)
            resp=case.post('/api/server-connections',{'action':'save','config':cfg,'trust_fingerprint':fingerprint})
            assert resp.status_code==200,resp.text
            ident=archive(case,dict(service='server',profile_id=resp.json()['id'],path='data'),local('unified-files','backup.tar.gz'))
            call(case,'run',id=ident);wait_for(lambda:job(case,ident)['state'] in ('success','error'))
            assert len(commands)==2
            row=job(case,ident)['archive_history'][-1]['slot_results']['1']
            if persistent:
                assert job(case,ident)['state']=='error'
                assert row['state']=='error' and 'live.txt' in row['detail'] and '源文件发生变化' in row['detail']
                assert not (dest/'backup.tar.gz').exists()
            else:
                assert job(case,ident)['state']=='success',job(case,ident)['message']
                assert row['state']=='uploaded' and row['compression_retry']==1
                with tarfile.open(dest/'backup.tar.gz','r:gz') as archive_file:
                    assert archive_file.extractfile('./data/live.txt').read()==b'valid final data'


def test_live_warning_is_exact_and_rejects_mixed_or_truncated_diagnostics():
    changed=b'tar: ./data/live.txt: file changed as we read it\n'
    assert backup.VpsTarError(1,changed).live_change_only
    for detail in (changed+b'tar: ./data/other: Cannot open: Permission denied\n',
                   changed+b'tar: Child returned status 1\n',
                   b'tar: ./data/live.txt: file shrank by 10 bytes; padding with zeros\n',
                   b'tar: ./data/live.txt: file removed before we read it\n',
                   changed+b'unknown stderr\n'):
        assert not backup.VpsTarError(1,detail).live_change_only
    assert not backup.VpsTarError(1,changed,truncated=True).live_change_only
    assert not backup.VpsTarError(2,changed).live_change_only


@pytest.mark.parametrize('mode',['default','disabled','mixed','overwrite','retention','cleanup'])
def test_valid_live_tar_warning_continues_only_for_ordinary_enabled_backup(mode):
    with console() as (case,worker):
        root=(case.data/'vps').resolve();root.mkdir()
        (root/'data').mkdir();(root/'data'/'live.txt').write_text('valid tar contents')
        dest=case.data/'unified-files';dest.mkdir(exist_ok=True)
        commands=[];state={'clean':mode=='retention'}
        def shell(channel,command):
            args=shlex.split(command.decode())
            if args[:4]!=['LC_ALL=C','tar','-cf','-']:return False
            commands.append(args)
            clean=state['clean']
            def send():
                try:
                    result=subprocess.run(args[1:],capture_output=True,timeout=10)
                    assert result.returncode==0
                    channel.sendall(result.stdout)
                    if clean:
                        channel.send_exit_status(0);return
                    channel.sendall_stderr(b'tar: ./data/live.txt: file changed as we read it\n')
                    if mode=='mixed':channel.sendall_stderr(b'tar: ./data/other: Cannot open: Permission denied\n')
                    channel.send_exit_status(1)
                finally:channel.close()
            threading.Thread(target=send,daemon=True).start();return True
        with sftp_fixture(root,exec_handler=shell) as (port,fingerprint),patch.object(servers,'dependency',return_value='ready'):
            cfg=dict(label='SFTP',protocol='sftp',category='server',host='127.0.0.1',port=port,username='fixture',password='fixture-password',root=str(root),timeout=5)
            resp=case.post('/api/server-connections',{'action':'save','config':cfg,'trust_fingerprint':fingerprint})
            assert resp.status_code==200,resp.text
            opts={'allow_live_changes':False} if mode=='disabled' else {'policy':'timestamp','keep_count':1} if mode=='retention' else {'cleanup_source':True} if mode=='cleanup' else {}
            ident=archive(case,dict(service='server',profile_id=resp.json()['id'],path='data'),local('unified-files','backup.tar.gz'),**opts)
            if mode=='overwrite':(dest/'backup.tar.gz').write_bytes(b'previous good backup')
            old_path=None
            if mode=='retention':
                call(case,'run',id=ident);wait_for(lambda:job(case,ident)['state']=='success')
                old_path=job(case,ident)['archive_history'][-1]['files'][0]['path']
                assert (dest/old_path).exists();state['clean']=False
            call(case,'run',id=ident)
            expected_attempts=2 if mode in ('disabled','retention') else 1
            # For mixed error the error is non-transient and should not retry.
            wait_for(lambda:len(commands)>=expected_attempts and ident not in case.console.unified.busy and ident not in case.console.unified.queued)
            run=job(case,ident)['archive_history'][-1];row=run['slot_results']['1']
            if mode in ('disabled','mixed','cleanup'):
                assert (root/'data'/'live.txt').exists()
                assert job(case,ident)['state']=='error';assert row['state']=='error'
                assert not (dest/'backup.tar.gz').exists()
            else:
                assert job(case,ident)['state']=='success',job(case,ident)['message']
                assert run['complete'] and run['warning_count']==1 and row['state']=='uploaded'
                assert 'live.txt' in row['warning'] and '源文件变化警告' in job(case,ident)['message']
                record=run['files'][0];assert record['warning']==row['warning']
                with tarfile.open(dest/record['path'],'r:gz') as f:assert f.extractfile('./data/live.txt').read()==b'valid tar contents'
                if mode=='overwrite':
                    assert record['path']!='backup.tar.gz' and (dest/'backup.tar.gz').read_bytes()==b'previous good backup'
                if mode=='retention':
                    assert (dest/old_path).exists() and len(job(case,ident)['archive_history'])==2
                assert len(commands)==expected_attempts
