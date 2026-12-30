"""Synthetic TS through real FTP ranges; Windows encoder/fallback regression."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import time
from unittest.mock import patch,Mock
import pytest
import imageio_ffmpeg,shutil
import main as core
import media_compat as compat
import media_live as live
import media_preview as media
import media_hw
import server_storage as ss
import test_webui
from test_nas_protocols import call,ftp_server,make_config


def synthetic(binary,path):
    subprocess.run([binary,'-nostdin','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=160x120:rate=25',
        '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','3','-c:v','libx264','-preset','ultrafast','-g','25','-c:a','aac','-f','mpegts',str(path)],check=True,timeout=30)


def test_windows_hardware_probe_actual_encoder_required():
    failed=subprocess.CalledProcessError(1,['ffmpeg'])
    listing=b' V..... h264_nvenc NVIDIA\n V..... h264_qsv Intel\n V..... h264_amf AMD\n'
    calls=[Mock(stdout=listing),failed,Mock()]
    with patch.object(media_hw,'enabled',return_value=True),patch.object(media_hw,'_cache',{}),patch.object(media_hw.subprocess,'run',side_effect=calls) as run:
        assert media_hw.candidates('fixture.exe','avc')==('h264_qsv',)
        assert run.call_count==3
        first=run.call_args_list[1].args[0];second=run.call_args_list[2].args[0]
        assert 'h264_nvenc' in first and 'h264_qsv' in second
        assert media_hw.candidates('fixture.exe','avc')==('h264_qsv',)
        media_hw.reject('fixture.exe','avc','h264_qsv')
        assert media_hw.candidates('fixture.exe','avc')==()
    args=compat.video_args('720','avc',streaming=True,hardware='h264_qsv')
    assert args[args.index('-c:v')+1]=='h264_qsv' and args[args.index('-pix_fmt')+1]=='nv12'
    assert compat.fast_video_args(streaming=True)[compat.fast_video_args().index('-c:v')+1]=='copy'
    with pytest.raises(core.SyncError):compat.video_args('720','avc',hardware='hevc_qsv')


def test_ftp_ts_range_and_native_remux_and_gpu_fallback(tmp_path):
    binary=shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
    root=tmp_path/'nas';root.mkdir();source=root/'片段.ts';synthetic(binary,source);raw=source.read_bytes()
    case=test_webui.WebTests();case.setUp()
    try:
        with ftp_server(root) as port:
            ident=call(case,'/api/server-connections',{'action':'save','config':make_config('ftp',port)})['id']
            scope={'service':'server','profile_id':ident}
            with patch.object(media.sm,'download_payload',side_effect=AssertionError('FTP media must not spool entire file')),patch.object(compat,'executable',return_value=binary):
                with media.open_media(case.console,scope,source.name,'bytes=4096-8191') as (status,length,cr,chunks,seek):
                    assert (status,length,cr,seek)==(206,4096,f'bytes 4096-8191/{len(raw)}',True)
                    assert b''.join(chunks)==raw[4096:8192]
                with media.open_media(case.console,scope,source.name,'bytes=-1024',head=True) as result:
                    assert result[:3]==(206,1024,f'bytes {len(raw)-1024}-{len(raw)-1}/{len(raw)}')
                assert media.probe_container(case.console,scope,source.name)=='mpegts'
                manager=compat.Previews(case.console)
                def job(method):
                    r=manager.manage({'action':'prepare',**scope,'path':source.name,'method':method,'codec':'avc'},'owner')
                    deadline=time.monotonic()+15
                    while r['state']=='preparing' and time.monotonic()<deadline:
                        time.sleep(.05);r=manager.manage({'action':'status','id':r['id']},'owner')
                    assert r['state']=='ready' and r['streaming'],r
                    return r['id']
                ident_fast=job('fast')
                with manager.open(ident_fast,'owner',None) as result:
                    data=b''.join(result[3])
                assert manager.encoder(ident_fast,'owner')=='copy'
                out=tmp_path/'copy.mp4';out.write_bytes(data)
                subprocess.run([binary,'-v','error','-i',str(out),'-frames:v','1','-f','null','-'],check=True,timeout=15)
                manager.manage({'action':'cancel','id':ident_fast},'owner')
                # Simulate a Windows device that passes capability probing but
                # fails when opening this specific input. Only software frames
                # may be published after the startup failure.
                orig=live._ffmpeg_stream;attempts=[]
                @contextmanager
                def stream(cmd,cancel,hardware=False):
                    attempts.append(hardware)
                    if hardware:raise core.SyncError('fixture GPU failed')
                    with orig(cmd,cancel,hardware) as body:yield body
                ident_transcode=job('stream')
                with patch.object(media_hw,'candidates',return_value=('h264_nvenc',)),patch.object(live,'_ffmpeg_stream',stream):
                    with manager.open(ident_transcode,'owner',None) as result:
                        data=b''.join(result[3])
                assert attempts==[True,False]
                assert manager.encoder(ident_transcode,'owner')=='software'
                out=tmp_path/'fallback.mp4';out.write_bytes(data)
                subprocess.run([binary,'-v','error','-i',str(out),'-frames:v','1','-f','null','-'],check=True,timeout=15)
                manager.manage({'action':'cancel','id':ident_transcode},'owner')
            ss.clear_manual_pool(case.console,close=True)
    finally:case.console.stop.set();case.doCleanups()
