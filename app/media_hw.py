"""Optional Windows hardware encoding, selected by an actual bounded test.

Transmuxing never uses these encoders. The active WebView/browser still owns
video decoding and rendering; a remote Linux backend cannot use a PC's GPU.
"""
import os
import subprocess
import threading
import time

# The same fixed encoder families are available on discrete and integrated GPUs.
ENCODERS={
    'avc':('h264_nvenc','h264_qsv','h264_amf','h264_mf'),
    'hevc':('hevc_nvenc','hevc_qsv','hevc_amf','hevc_mf'),
}
_lock=threading.Lock()
_cache={}


def enabled():
    return os.name=='nt' and os.environ.get('IPSYNC_WINDOWS')=='1' and os.environ.get('IPSYNC_MEDIA_HW','auto')!='off'


def options(encoder):
    if not any(encoder in names for names in ENCODERS.values()):
        raise ValueError('invalid hardware encoder')
    # Media Foundation otherwise permits a software implementation; insist
    # on hardware. NV12 is accepted by the hardware encoder families.
    return ['-c:v',encoder,*(['-hw_encoding','1'] if encoder.endswith('_mf') else []),'-pix_fmt','nv12']


def candidates(binary,codec,cancel=lambda:False):
    if not enabled() or codec not in ENCODERS:return ()
    key=(binary,codec)
    with _lock:
        now=time.monotonic()
        if key in _cache and now-_cache[key][0]<900:return _cache[key][1]
        # Encoder listing is insufficient: a driver, GPU, or session may be
        # missing. Encode a tiny generated frame sequence to prove startup.
        supported=[]
        try:
            result=subprocess.run([binary,'-hide_banner','-encoders'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            listing=result.stdout.decode('utf-8',errors='replace')
        except (OSError,subprocess.SubprocessError):return ()
        for encoder in ENCODERS[codec]:
            if cancel():return ()
            if not any(len(line.split())>=2 and line.split()[1]==encoder for line in listing.splitlines()):continue
            cmd=[binary,'-nostdin','-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=black:s=256x144:r=25',
                 '-frames:v','4','-an',*options(encoder),'-b:v','550k','-f','null','-']
            try:
                subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                supported.append(encoder)
                break  # Prefer one functioning device; keep initialization cheap.
            except (OSError,subprocess.SubprocessError):continue
        _cache[key]=(now,tuple(supported))
        return tuple(supported)


def reject(binary,codec,encoder):
    # A particular file or a busy device can still fail despite a successful
    # synthetic test. Avoid repeatedly attempting it on every seek.
    with _lock:_cache[(binary,codec)]=(time.monotonic(),())
