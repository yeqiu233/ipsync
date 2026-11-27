"""Real UI with simulated saved connections and in-memory remote files."""
from pathlib import Path
import sys,os,re,base64,tempfile
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
import storage_manager as sm
from test_v196 import TreeStore
from test_webui import WebTests
case=WebTests();case.setUp()
output=Path(os.getenv('SCREENSHOT_DIR','/tmp'));output.mkdir(exist_ok=True)
store=TreeStore('webdav','a',{'exports/result.csv':b'IP,Speed\n192.0.2.1,80\n','exports/sub/a.txt':b'hi','notes.txt':b'notes'},['backup']);git=TreeStore('github','b',{'README.md':b'# repo','config/dns.yaml':b'old','move.txt':b'move'});
def mock(console,obj):
    action=obj['action'];service=obj.get('service');st=git if service=='github' else store
    if action=='connections':return {'webdav':[{'id':'default','label':'主存储'}],'github':[{'id':'default','label':'代码仓库','owner':'demo','repo':'ip-sync','branch':'main'}]}
    if action=='repos':return {'repositories':[{'owner':'demo','name':'ip-sync','default_branch':'main'}]}
    if action=='branches':return {'branches':[{'name':'main'}]}
    if action=='list':return {'entries':st.listing(obj['path']),'path':obj['path'],'max_bytes':st.max_bytes}
    if action in ('mkdir','ensure_dir') and st.kind=='webdav':st.dirs.add(obj['path']);return {'ok':True}
    if action in ('copy','move') and 'destination' in obj:
        target=git if obj['destination']['service']=='github' else store
        return (sm.transfer_tree if obj.get('directory') else sm.transfer)(st,target,obj)
    return sm.operate(st,obj)
try:
    with patch.object(sm,'handle',mock),patch.object(sm,'children',lambda s,p:s.listing(p)),sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1600,'height':950},accept_downloads=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(10000)
        def bridge(path,body):
            r=case.get(path) if body is None else case.post(path,body)
            if path=='/api/storage/files' and body and body.get('action')=='download' and r.ok:return {'ok':True,'status':r.status_code,'binary':base64.b64encode(r.content).decode()}
            return {'ok':r.ok,'status':r.status_code,'data':r.json()}
        page.expose_function('bridgeApi',bridge)
        html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
        page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data,blob:async()=>new Blob([Uint8Array.from(atob(r.binary),x=>x.charCodeAt(0))])}}}")
        page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=filesView]').click();w=page.locator('.fmWindow');w.get_by_role('button',name='主存储',exact=True).click();w.get_by_label('选择 exports').check();
        page.set_viewport_size({'width':1600,'height':768});page.wait_for_timeout(200);assert page.evaluate('document.documentElement.scrollHeight <= innerHeight+1');assert page.evaluate('document.querySelector("#fmDesktop").offsetWidth >= innerWidth-document.querySelector(".sidebar").offsetWidth-50');assert page.evaluate('document.querySelector(".fmFooter").getBoundingClientRect().bottom <= innerHeight+1');page.screenshot(path=str(output/'ip-sync-v1.9.7-files.png'));
        assert 'fmMaximized' in w.get_attribute('class');assert not w.locator('[data-fm-id=fmRename]').is_disabled();assert not w.locator('[data-fm-id=fmMove]').is_disabled()
        with page.expect_download() as info:w.locator('[data-fm-id=fmDownload]').click()
        assert info.value.suggested_filename=='exports.zip';page.wait_for_function('!fmState.busy')
        w.locator('[data-fm-id=fmCopy]').click();d=page.locator('dialog.fmDualDialog');d.get_by_label('目标存储空间').select_option(label='GitHub · 代码仓库');page.wait_for_function('!document.querySelector(".fmDualDialog .primary").disabled');assert d.locator('.fmSourceList').get_by_text('exports',exact=True).is_visible();assert d.locator('.fmTransferDirHead').count()==0;assert d.locator('.fmTransferNav').count()==2;page.screenshot(path=str(output/'ip-sync-v1.9.7-transfer.png'))
        d.get_by_role('button',name='复制到此处').click();page.locator('.decisionOK').click();page.wait_for_function('!fmState.busy');assert git.files['exports/sub/a.txt']==b'hi'
        w.get_by_label('选择 notes.txt').check();w.get_by_label('选择 exports').uncheck() if w.get_by_label('选择 exports').is_checked() else None
        w.locator('[data-fm-id=fmMove]').click();d=page.locator('dialog.fmDualDialog');d.get_by_label('目标存储空间').select_option(label='GitHub · 代码仓库');page.wait_for_function('!document.querySelector(".fmDualDialog .primary").disabled');d.locator('.fmDualPane').nth(1).locator('.fmTransferEntry').filter(has_text='move.txt').drag_to(d.locator('.fmSourceList'));page.locator('.decisionOK').click();d.get_by_text('移动成功：move.txt',exact=True).wait_for();assert 'move.txt' in store.files and 'move.txt' not in git.files;d.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('!fmState.busy')
        w.locator('[data-fm-id=fmUpload]').click();d=page.locator('dialog.fmUploadDialog');d.wait_for();page.screenshot(path=str(output/'ip-sync-v1.9.7-upload.png'))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'folder-upload';root.mkdir();(root/'a.txt').write_text('one');(root/'sub').mkdir();(root/'sub'/'b.txt').write_text('two');d.locator('input[webkitdirectory]').set_input_files(str(root));page.wait_for_function('!document.querySelector(".fmUploadDialog .primary").disabled');d.get_by_role('button',name='开始上传').click();page.wait_for_function('!fmState.busy');assert store.files['folder-upload/sub/b.txt']==b'two'
        page.locator('[data-view=tasksView]').click();page.locator('#tasks>.task').first.wait_for();page.evaluate("document.getElementById('notice').hidden=true");page.screenshot(path=str(output/'ip-sync-v1.9.7-tasks.png'))
        page.locator('[data-view=filesView]').click();page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');assert page.evaluate('document.documentElement.scrollHeight<=innerHeight+1');assert page.evaluate('document.querySelector("#fmDesktop").offsetWidth >= innerWidth-24');page.screenshot(path=str(output/'ip-sync-v1.9.7-mobile.png'));assert not errors,errors
        b.close();print('Browser passed: maximize, folder ZIP, dual-pane folder copy, reverse drag move, folder picker upload, responsive')
finally:case.doCleanups()
