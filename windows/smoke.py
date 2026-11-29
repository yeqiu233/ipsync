"""Verify the shipped backend from an isolated temporary state directory."""
import json, os, pathlib, subprocess, sys, tempfile, time, requests
root=pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    data=pathlib.Path(tmp)
    ready=data/'ready.json'
    env=dict(os.environ,IPSYNC_WINDOWS='1',IPSYNC_WINDOWS_PORT='0',IPSYNC_WINDOWS_READY=str(ready),PYTHONUTF8='1',WEBUI_USERNAME='admin',WEBUI_PASSWORD='smoke-only-password',CONFIG_PATH=str(root/'config.yaml'),DATA_DIR=tmp)
    proc=subprocess.Popen([sys.executable,str(root/'app'/'webui.py')],env=env,stdin=subprocess.PIPE)
    try:
        for _ in range(120):
            if proc.poll() is not None:raise RuntimeError('Backend stopped')
            if ready.exists():break
            time.sleep(.5)
        port=json.loads(ready.read_text())['port']
        url=f'http://127.0.0.1:{port}'
        s=requests.Session();s.trust_env=False
        response=s.get(url+'/login',timeout=10)
        assert response.status_code==200
        assert 'SyncConsole/'+json.loads((root/'version.json').read_text())['version'] in response.headers['Server']
        response=s.post(url+'/api/login',json={'username':'admin','password':'smoke-only-password'},headers={'X-Sync-Console':'1'},timeout=10)
        assert response.status_code==200,response.status_code
        assert s.get(url+'/api/status',timeout=10).status_code==200
        assert s.get(url+'/',timeout=10).status_code==200
        assert s.get(url+'/login',headers={'Host':'not-local.example'},timeout=10).status_code==403
        print('Windows portable backend smoke test passed')
    finally:
        proc.stdin.close()
        try:proc.wait(timeout=90)
        except subprocess.TimeoutExpired:proc.kill();proc.wait();raise
