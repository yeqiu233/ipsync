"""In-memory browser UI with a Python bridge to the real HTTP handler and mock storage."""
import os
import re
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from test_webui import WebTests
import storage_manager as sm
from test_v192 import Store

case=WebTests();case.setUp()
store=Store();cfg={'url':'https://dav.example','max_download_mb':20}
out=Path(os.getenv('SCREENSHOT_DIR','/tmp'))
def handle(console,obj):
    if obj['action']=='connections':return {'webdav':[{'id':'default','label':'默认连接'}],'github':[]}
    if obj['action']=='list':return {'entries':[{'name':x,'path':x,'directory':False,'size':len(y)} for x,y in store.files.items()],'path':'','max_bytes':1024*1024}
    raise ValueError('unexpected action')
try:
    with patch.object(sm,'handle',handle),patch.object(sm,'saved',return_value=cfg),patch.object(sm,'ManagedStorage',return_value=store),sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(10000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def bridge(path,body):
            r=case.get(path) if body is None else case.post(path,body)
            return {'ok':r.ok,'status':r.status_code,'data':r.json()}
        page.expose_function('bridgeApi',bridge)
        html=re.sub(r'<link rel="stylesheet"[^>]+>','',case.get('/').text);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html)
        page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
        page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}}}")
        page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg')
        page.locator('[data-view=filesView]').click();page.get_by_role('button',name='默认连接',exact=True).click();page.get_by_label('选择 a.txt',exact=True).check()
        page.locator('#fmEditorSettings').click();d=page.locator('dialog.externalEditorDialog');d.get_by_role('button',name='一键安装 Monaco').wait_for();assert d.get_by_text('允许 Windows 本地编辑助手').count()==0
        page.screenshot(path=str(out/'ip-sync-v1.9.4-editors.png'))
        with patch('editor_bridge.monaco_install.install',side_effect=__import__('main').SyncError('无法连接官方 npm 仓库，请检查服务器网络后重试；内置编辑器仍可使用')):
            d.get_by_role('button',name='一键安装 Monaco').click();d.get_by_text('无法连接官方 npm 仓库',exact=False).wait_for();assert d.get_by_role('button',name='一键安装 Monaco').is_enabled()
        def fake_install(root):
            (root/'editor').mkdir(parents=True,exist_ok=True);(root/'loader.js').touch();(root/'editor/editor.main.js').touch()
        with patch('editor_bridge.monaco_install.install',side_effect=fake_install):
            d.get_by_role('button',name='一键安装 Monaco').click();d.get_by_role('button',name='已安装',exact=True).wait_for();assert d.get_by_role('button',name='已安装',exact=True).is_disabled()
        d.get_by_role('button',name='取消',exact=True).click();d.wait_for(state='detached')
        page.locator('#fmOpenWith').click();d=page.locator('dialog.externalEditorDialog');d.get_by_text('打开方式',exact=True).wait_for();assert d.get_by_role('button',name='Monaco Editor',exact=False).is_enabled();assert d.get_by_text('本地软件',exact=True).count()==0
        page.set_viewport_size({'width':390,'height':844});assert d.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');assert not errors,errors;b.close()
finally:case.doCleanups()
print('Editor configuration browser test passed: installation failure/retry, ready state, local helper removed')
