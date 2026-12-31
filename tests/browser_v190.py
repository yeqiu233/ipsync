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
store.files={'exports/result.csv':b'IP,Speed\n192.0.2.1,80\n','config.yaml':b'enable: true\n','README.md':b'# IP Sync\n','电信优选IP.txt':b'192.0.2.1\n','联通优选IP.txt':b'192.0.2.2\n','logo.png':b'\x89PNG\r\n','notes.txt':b'notes'}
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
        page.add_script_tag(content=case.get('/ui.js').text);page.evaluate('fileVendorPromise=Promise.resolve()');page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=filesView]').click();page.get_by_role('button',name='默认连接',exact=True).click();page.locator('#fmRows').get_by_text('exports',exact=True).wait_for();page.screenshot(path=str(output/'ip-sync-v1.9.0-files.png'))
        page.locator('#fmRows').get_by_role('button',name='exports',exact=True).dblclick();page.get_by_role('button',name='result.csv',exact=True).wait_for();page.locator('#fmBack').click();page.get_by_role('button',name='config.yaml',exact=True).wait_for()
        page.locator('#fmSearch').fill('优选');assert page.locator('#fmRows tr').count()==2;page.locator('#fmSearch').fill('')
        page.get_by_role('button',name='config.yaml',exact=True).click();page.locator('dialog.fileWorkspace .CodeMirror').wait_for();page.screenshot(path=str(output/'ip-sync-v1.9.0-editor.png'));page.locator('dialog.fileWorkspace').get_by_role('button',name='关闭 ×').click();page.locator('dialog.fileWorkspace').wait_for(state='detached')
        page.locator('#fmNewFile').click();page.locator('dialog.decisionDialog input').fill('new.txt');page.locator('.decisionOK').click();page.get_by_role('button',name='new.txt',exact=True).wait_for();assert store.files['new.txt']==b''
        page.locator('#fmUploadInput').set_input_files({'name':'hello.bin','mimeType':'application/octet-stream','buffer':b'\x00hello'});page.locator('.decisionOK').click();page.get_by_role('button',name='hello.bin',exact=True).wait_for();assert store.files['hello.bin']==b'\x00hello'
        page.get_by_label('选择 hello.bin',exact=True).check();page.locator('#fmRename').click();page.locator('dialog.decisionDialog input').fill('renamed.bin');page.locator('.decisionOK').click();page.locator('.decisionOK').click();page.get_by_role('button',name='renamed.bin',exact=True).wait_for();assert 'hello.bin' not in store.files
        page.get_by_label('选择 renamed.bin',exact=True).check();page.locator('#fmCopy').click();d=page.locator('dialog.fmTransferDialog');d.get_by_role('button',name='backup',exact=True).click();d.get_by_label('目标文件名称').fill('copied.bin');d.get_by_role('button',name='复制到此处').click();page.locator('.decisionOK').click();page.wait_for_function('!fmState.busy');assert store.files['backup/copied.bin']==b'\x00hello'
        page.get_by_label('选择 renamed.bin',exact=True).check();page.locator('#fmCopy').click();d=page.locator('dialog.fmTransferDialog');d.get_by_label('目标存储空间').select_option(label='GitHub · 默认账户');d.get_by_role('button',name='config',exact=True).wait_for();d.get_by_label('目标仓库').select_option('demo/config');d.get_by_role('button',name='复制到此处').wait_for();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');d.get_by_label('目标分支').select_option('dev');page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');d.get_by_role('button',name='config',exact=True).click();page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');page.screenshot(path=str(output/'ip-sync-v1.9.1-transfer.png'));d.get_by_role('button',name='复制到此处').click();page.locator('.decisionOK').click();page.wait_for_function('!fmState.busy');assert git.files['config/renamed.bin']==b'\x00hello' and store.files['renamed.bin']==b'\x00hello'
        page.get_by_label('选择 logo.png',exact=True).check();page.get_by_label('选择 renamed.bin',exact=True).uncheck() if page.get_by_label('选择 renamed.bin',exact=True).is_checked() else None;page.locator('#fmMove').click();d=page.locator('dialog.fmTransferDialog');d.get_by_label('目标存储空间').select_option(label='GitHub · 默认账户');page.wait_for_function('!document.querySelector(".fmTransferDialog .primary").disabled');page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(output/'ip-sync-v1.9.1-mobile.png'));assert d.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');d.get_by_role('button',name='移动到此处').click();page.locator('.decisionOK').click();page.wait_for_function('!fmState.busy');assert git.files['logo.png']==b'\x89PNG\r\n' and 'logo.png' not in store.files;page.set_viewport_size({'width':1440,'height':900})
        page.get_by_label('选择 renamed.bin',exact=True).check();with_download=page.expect_download();
        with with_download as info: page.locator('#fmDownload').click()
        assert Path(info.value.path()).read_bytes()==b'\x00hello';page.wait_for_function('!fmState.busy')
        page.locator('#fmDelete').click();page.locator('.decisionOK').click();page.get_by_role('button',name='renamed.bin',exact=True).wait_for(state='detached');assert 'renamed.bin' not in store.files
        page.get_by_role('button',name='默认账户',exact=True).click();page.get_by_role('button',name='sync.sh',exact=True).wait_for();page.locator('#fmRepo').select_option('demo/config');page.wait_for_function('!fmState.busy && fmState.scope.repo==="config"');assert page.locator('#fmBranch').input_value()=='dev';page.screenshot(path=str(output/'ip-sync-v1.9.0-github.png'))
        page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(output/'ip-sync-v1.9.0-mobile.png'));assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1');assert not errors,errors
        b.close();print('Browser test passed: navigation, search, editor, create, binary upload, rename, copy, download, delete, repository/branch switching, mobile')
finally:case.doCleanups()
