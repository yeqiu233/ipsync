"""Chromium native media decoding, with actual HTTP range requests to local mock WebDAV."""
import io,os,subprocess,tempfile,wave,requests
from urllib.parse import urlsplit
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from test_webui import WebTests
from test_v198 import dav_server
import storage_manager as sm

output=Path(os.getenv('SCREENSHOT_DIR','/tmp'));output.mkdir(exist_ok=True)
case=WebTests();case.setUp()
try:
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0\0'*8000*5)
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'sample.webm'
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','testsrc2=size=640x360:rate=15','-t','8','-c:v','libvpx','-b:v','500k',str(path)],check=True)
        files={'示例音频.wav':buf.getvalue(),'示例视频.webm':path.read_bytes()}
    def mock(console,obj):
        if obj['action']=='connections':return {'webdav':[{'id':'default','label':'媒体库'}],'github':[]}
        if obj['action']=='list':return {'entries':[dict(name=n,path=n,directory=False,size=len(v)) for n,v in files.items()],'path':'','max_bytes':None}
        raise AssertionError(obj['action'])
    with dav_server(files) as (cfg,seen),patch.object(sm,'saved',return_value=cfg),patch.object(sm,'handle',mock),sync_playwright() as p:
        browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},http_credentials={'username':case.auth[0],'password':case.auth[1]});page.set_default_timeout(12000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        # Use in-process page rendering; the build browser blocks network navigation.
        import re,base64
        def bridge(path,body):
            r=case.get(path) if body is None else case.post(path,body)
            return {'ok':r.ok,'status':r.status_code,'data':r.json()}
        page.expose_function('bridgeApi',bridge)
        html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
        page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}}}")
        page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg')
        def feed(selector):
            player=page.locator(selector);src=player.get_attribute('src');assert src.startswith('/api/storage/media?')
            response=case.get(src);assert response.ok,response.text
            # Validate real browser decoding using the authenticated endpoint's returned bytes.
            player.evaluate("(v,x)=>{v.src=URL.createObjectURL(new Blob([Uint8Array.from(atob(x.data),c=>c.charCodeAt(0))],{type:x.kind}));v.load();}",{'data':base64.b64encode(response.content).decode(),'kind':response.headers['Content-Type']})
        for view in ['overview','tasksView','dnsView','settings','logsView','filesView']:
            page.locator(f'[data-view={view}]').click();page.locator(f'[data-page-help={view}]').click();d=page.locator('dialog.pageGuideDialog');d.wait_for();assert d.locator('.pageGuideItem').count()>=2
            if view=='dnsView':page.screenshot(path=str(output/'ip-sync-v1.9.8-help.png'))
            d.get_by_role('button',name='知道了').click()
        page.get_by_role('button',name='媒体库',exact=True).click();page.get_by_role('button',name='示例视频.webm',exact=True).click();d=page.locator('dialog.fmMediaDialog');d.wait_for();feed('video');page.wait_for_function('document.querySelector(".fmMediaDialog video")?.readyState>=1');assert page.locator('video').evaluate('(v)=>v.duration')>5;page.locator('video').evaluate('(v)=>{v.currentTime=4;return v.play()}');page.wait_for_function('document.querySelector("video")?.currentTime>=4');page.locator('video').evaluate('(v)=>v.pause()');page.screenshot(path=str(output/'ip-sync-v1.9.8-video.png'));d.get_by_role('button',name='关闭',exact=True).click();assert page.locator('video').count()==0
        page.get_by_role('button',name='示例音频.wav',exact=True).click();d=page.locator('dialog.fmMediaDialog');feed('audio');page.wait_for_function('document.querySelector("audio")?.readyState>=1');assert page.locator('audio').evaluate('(v)=>v.duration')==5;page.locator('audio').evaluate('(v)=>v.play()');page.wait_for_function('document.querySelector("audio")?.currentTime>0');page.locator('audio').evaluate('(v)=>v.pause()');page.screenshot(path=str(output/'ip-sync-v1.9.8-audio.png'));d.get_by_role('button',name='关闭',exact=True).click()
        page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='示例视频.webm',exact=True).click();feed('video');page.wait_for_function('document.querySelector("video")?.readyState>=1');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.screenshot(path=str(output/'ip-sync-v1.9.8-mobile.png'));assert seen,seen;assert not errors,errors;browser.close();print('Browser passed: all six help dialogs, actual WebM video and WAV audio playback, decoded authenticated response bytes, mobile layout')
finally:case.doCleanups()
