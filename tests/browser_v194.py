"""Browser integration against the real HTTP handler, with a simulated remote storage."""
from pathlib import Path
import sys
import os
import requests
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
import storage_manager as sm
from test_v190 import MemoryStorage
from test_webui import WebTests
case=WebTests();case.setUp()
output=Path(os.getenv('SCREENSHOT_DIR','/tmp'));output.mkdir(exist_ok=True)
store=MemoryStorage();store.max_bytes=1024*1024
store.files={'exports/result.csv':b'IP,Speed\n192.0.2.1,80\n', 'exports/data.xlsx':b'test','config.yaml':b'enable: true\n','README.md':b'# IP Sync\n','电信优选IP.txt':b'192.0.2.1\n','联通优选IP.txt':b'192.0.2.2\n','logo.png':b'\x89PNG\r\n','notes.txt':b'notes'}
git=MemoryStorage();git.kind='github';git.files={'README.md':b'# repo','config/dns.yaml':b'enabled: true\n','sync.sh':b'echo hello\n'}
folders={'exports','backup','config'}
def mock(console,obj):
    action=obj['action']; service=obj.get('service');st=git if service=='github' else store
    if action=='connections':return {'webdav':[{'id':'default','label':'默认连接'},{'id':'backup','label':'备用连接'}],'github':[{'id':'default','label':'默认账户','owner':'demo','repo':'ip-sync','branch':'main'}]}
    if action=='repos':return {'repositories':[{'owner':'demo','name':'ip-sync','default_branch':'main','private':True},{'owner':'demo','name':'config','default_branch':'dev'}]}
    if action=='branches':return {'branches':[{'name':'main'},{'name':'dev'}]}
    if action=='list':
        path=obj['path'];prefix=path+'/' if path else '';entries={}
        for p in list(st.files)+list(folders if st is store else []):
            if not p.startswith(prefix) or p==path:continue
            name=p[len(prefix):].split('/')[0];child=prefix+name;directory=child not in st.files
            entries[child]={'name':name,'path':child,'directory':directory,'size':None if directory else len(st.files[child]),'modified':'Fri, 27 Nov 2026 03:00:00 GMT' if st is store else None}
        return {'entries':list(entries.values()),'path':path,'max_bytes':st.max_bytes}
    if action=='mkdir':folders.add(obj['path']);return {'ok':True}
    if action in ('copy','move') and 'destination' in obj:
        target=git if obj['destination']['service']=='github' else store
        return sm.transfer(st,target,obj)
    return sm.operate(st,obj)
try:
    assert requests.post(case.url+'/api/storage/files',json={'action':'connections'},timeout=5).status_code==401
    assert requests.post(case.url+'/api/storage/files',auth=case.auth,json={'action':'connections'},timeout=5).status_code==403
    with patch.object(sm,'handle',mock),sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':900},http_credentials={'username':case.auth[0],'password':case.auth[1]},accept_downloads=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(10000)
        
        import re,base64
        def bridge(path,body):
            r=case.get(path) if body is None else case.post(path,body)
            if path=='/api/storage/files' and body and body.get('action')=='download' and r.ok:return {'ok':True,'status':r.status_code,'binary':base64.b64encode(r.content).decode()}
            return {'ok':r.ok,'status':r.status_code,'data':r.json()}
        page.expose_function('bridgeApi',bridge)
        html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text);page.add_style_tag(content=case.get('/editor-vendor.css').text);page.add_script_tag(content=case.get('/editor-vendor.js').text)
        page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data,blob:async()=>new Blob([Uint8Array.from(atob(r.binary),x=>x.charCodeAt(0))])}}}")
        page.add_script_tag(content=case.get('/ui.js').text);page.evaluate('fileVendorPromise=Promise.resolve()');page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=filesView]').click();page.get_by_role('button',name='默认连接',exact=True).click();page.locator('#fmRows').get_by_text('exports',exact=True).wait_for();
        w1=page.locator('.fmWindow[data-window-id="1"]');w1.get_by_role('button',name='exports',exact=True).click();w1.get_by_role('button',name='result.csv',exact=True).wait_for()
        w1.get_by_role('button',name='返回根目录',exact=True).click();w1.get_by_role('button',name='exports',exact=True).wait_for();w1.get_by_role('button',name='后退',exact=True).click();w1.get_by_role('button',name='result.csv',exact=True).wait_for();w1.locator('[data-fm-id=fmSearch]').fill('result');assert w1.locator('tbody tr').count()==1
        page.locator('#fmNewWindow').click();w2=page.locator('.fmWindow[data-window-id="2"]');w2.get_by_role('button',name='默认账户',exact=True).click();w2.get_by_role('button',name='sync.sh',exact=True).wait_for()
        assert page.evaluate("fmWindows.get(1).controller.state.folder==='exports' && fmWindows.get(2).controller.state.scope.service==='github'")
        assert w1.locator('[data-fm-id=fmSearch]').input_value()=='result';assert w2.locator('[data-fm-id=fmSearch]').input_value()==''
        assert page.evaluate("new Set([...document.querySelectorAll('[id]')].map(e=>e.id)).size===document.querySelectorAll('[id]').length")
        # Drag a window, resize, maximize/restore, preserve z order and scope.
        bar=w2.locator('.fmTitleBar').bounding_box();before=w2.bounding_box();page.mouse.move(bar['x']+120,bar['y']+15);page.mouse.down();page.mouse.move(bar['x']+230,bar['y']+33,steps=9);page.mouse.up();after=w2.bounding_box();assert after['x']>before['x']+20,(before,after)
        grip=w2.locator('.fmResizeGrip').bounding_box();before=w2.bounding_box();page.mouse.move(grip['x']+8,grip['y']+8);page.mouse.down();page.mouse.move(grip['x']-115,grip['y']-55,steps=8);page.mouse.up();after=w2.bounding_box();assert after['width']<before['width']-50,(before,after)
        w2.get_by_label('最大化窗口').click();assert 'fmMaximized' in w2.get_attribute('class');w2.get_by_label('还原窗口').click();assert 'fmMaximized' not in w2.get_attribute('class')
        page.locator('.fmWindowTab').nth(0).click();assert page.evaluate('fmActive===1');assert w1.locator('[data-fm-id=fmSearch]').input_value()=='result'
        w1.get_by_label('选择 result.csv').check();assert page.evaluate('fmWindows.get(2).controller.state.selected.size===0')
        # Copy from first window to second storage. Source scope never follows active window.
        w1.locator('[data-fm-id=fmCopy]').click();d=page.locator('dialog.fmTransferDialog');d.get_by_label('目标存储空间').select_option(label='GitHub · 默认账户');page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled')
        d.get_by_role('button',name='config',exact=True).click();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');assert d.get_by_label('目标目录',exact=True).input_value()=='config';assert d.get_by_label('目标目录路径').get_by_role('button',name='config').is_visible()
        page.screenshot(path=str(output/'ip-sync-v1.9.4-transfer.png'))
        d.get_by_role('button',name='后退',exact=True).click();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');assert d.get_by_label('目标目录',exact=True).input_value()==''
        d.get_by_role('button',name='前进',exact=True).click();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');assert d.get_by_label('目标目录',exact=True).input_value()=='config'
        d.get_by_role('button',name='刷新目录',exact=True).click();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');assert d.get_by_label('目标目录',exact=True).input_value()=='config'
        d.get_by_role('button',name='返回根目录',exact=True).click();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');assert d.get_by_label('目标目录',exact=True).input_value()==''
        d.get_by_role('button',name='复制到此处').click();page.locator('.decisionOK').click();page.wait_for_function('!fmWindows.get(1).controller.state.busy');assert git.files['result.csv']==store.files['exports/result.csv']
        page.locator('.fmWindowTab').nth(1).click();w2.locator('[data-fm-id=fmReload]').click();w2.get_by_role('button',name='result.csv',exact=True).wait_for();w2.get_by_label('最小化窗口').click();assert not w2.is_visible();page.locator('.fmWindowTab').nth(1).click();assert w2.is_visible()
        # A larger desktop permits side by side; then demonstrate overlap.
        page.set_viewport_size({'width':1800,'height':1000});page.locator('#fmArrangeWindows').click();assert w1.bounding_box()['x']+w1.bounding_box()['width']<=w2.bounding_box()['x']+2
        page.evaluate("document.getElementById('notice').hidden=true");page.screenshot(path=str(output/'ip-sync-v1.9.4-tiled.png'))
        page.evaluate("fmBounds(fmWindows.get(1),25,15,900,600);fmBounds(fmWindows.get(2),420,115,850,550);fmActivate(fmWindows.get(1))")
        w1.locator('[data-fm-id=fmSearch]').fill('');page.screenshot(path=str(output/'ip-sync-v1.9.4-windows.png'))
        page.set_viewport_size({'width':390,'height':844});assert w1.is_visible() and not w2.is_visible();page.locator('.fmWindowTab').nth(1).click();assert w2.is_visible() and not w1.is_visible();assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1');assert w2.locator('[data-fm-id=fmToggleConnections]').get_attribute('aria-expanded')=='false';w2.locator('[data-fm-id=fmToggleConnections]').click();assert w2.locator('[data-fm-id=fmConnections]').is_visible();w2.locator('[data-fm-id=fmToggleConnections]').click();page.screenshot(path=str(output/'ip-sync-v1.9.4-mobile.png'))
        w2.get_by_label('关闭窗口').click();assert page.locator('.fmWindow').count()==1 and w1.is_visible();page.locator('[data-view=overview]').click();page.locator('[data-view=filesView]').click();assert page.evaluate("fmWindows.get(1).controller.state.folder==='exports'");assert not errors,errors
        b.close();print('Multi-window browser test passed: independent state, drag/resize, maximize, minimize, close, cross-storage copy, layout, mobile, view persistence')
finally:case.doCleanups()
