"""Browser regression of compact card, bottom dock and share creation."""
from pathlib import Path
from unittest.mock import patch
import re
import os
import time
from playwright.sync_api import sync_playwright
from test_webui import WebTests
import storage_manager as sm
case=WebTests();case.setUp()
out=Path(os.getenv('SCREENSHOT_DIR','/tmp'));out.mkdir(exist_ok=True)
try:
    def storage(console,obj):
        if obj['action']=='connections':return {'webdav':[{'id':'default','label':'媒体库'}],'github':[]}
        if obj['action']=='list':return {'entries':[dict(name='movie.mp4',path='movie.mp4',directory=False,size=1024)],'path':'','max_bytes':None}
        raise AssertionError(obj)
    with patch.object(sm,'handle',storage),patch.object(sm,'saved',return_value={'url':'https://example.invalid','timeout':3,'verify_ssl':True,'username':'','password':''}),patch.object(sm,'find_entry',return_value={'path':'movie.mp4','name':'movie.mp4','directory':False}),sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':390,'height':844});page.set_default_timeout(8000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def bridge(path,body):
            response=case.get(path) if body is None else case.post(path,body)
            
            return {'ok':response.ok,'status':response.status_code,'data':response.json()}
        html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="[^>]+></script>','',html)
        page.expose_function('bridgeApi',bridge);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
        page.evaluate("""()=>{let values={};Object.defineProperty(window,'sessionStorage',{value:{getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v,removeItem:k=>delete values[k]}});Object.defineProperty(performance,'getEntriesByType',{value:()=>[{type:'navigate'}]});window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}};const U=window.URL;window.URL=class extends U{constructor(path,base){super(path,base==='null'?'https://ipsync.test':base)}};}""")
        page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg && savedConfig!==null')
        page.locator('[data-view=settings]').click();page.add_script_tag(content=case.get('/system-update.js').text);page.wait_for_function('typeof showUpdateState==="function" && !updatePolling')
        page.add_script_tag(content=case.get('/server-settings.js').text)
        for width in [320,390,680,1024,1440]:
            page.set_viewport_size({'width':width,'height':850});grid=page.locator('#settingsToolGrid');assert grid.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');assert grid.evaluate('(e)=>new Set([...e.children].map(x=>Math.round(x.getBoundingClientRect().top))).size===1')
        page.locator('[data-tool=monitor]').click();assert page.locator('dialog[open] #monitorTool').is_visible()
        page.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('!settingsToolDialog');assert page.locator('#monitorTool').is_hidden()
        page.locator('[data-tool=advanced]').click();assert page.locator('dialog[open] #advancedPanel').is_visible()
        page.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('!settingsToolDialog')
        page.locator('[data-tool=update]').click();assert page.locator('dialog[open] #systemUpdatePanel').is_visible()
        page.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('!settingsToolDialog')
        page.locator('[data-tool=editor]').click();page.get_by_role('heading',name='编辑器管理',exact=True).wait_for();page.locator('dialog[open] .externalEditorHead button').click()
        assert page.locator('#reload').count()==0
        page.get_by_text('尚未添加服务器',exact=True).wait_for();page.locator('#serverManage').click()
        assert page.locator('select[name=auth_mode]').input_value()=='password' and page.locator('input[name=password]').is_visible()
        assert page.locator('textarea[name=private_key]').is_hidden() and page.locator('input[name=fingerprint]').count()==0
        page.locator('select[name=auth_mode]').select_option('key');assert page.locator('textarea[name=private_key]').is_visible() and page.locator('input[name=password]').is_hidden()
        page.locator('select[name=protocol]').select_option('ftp');assert page.locator('input[name=port]').input_value()=='21';assert page.locator('textarea[name=private_key]').is_hidden() and page.locator('input[name=password]').is_visible()
        for width in [320,390,680,1024,1440]:
            page.set_viewport_size({'width':width,'height':850});assert page.locator('.serverEditDialog').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        page.locator('input[name=label]').fill('测试服务器');page.locator('input[name=host]').fill('example.test');page.locator('input[name=username]').fill('test');page.locator('input[name=password]').fill('test-password')
        page.get_by_role('button',name='保存',exact=True).click();page.locator('.serverEditDialog').wait_for(state='detached');page.locator('#serverTabs button',has_text='测试服务器').wait_for()
        assert page.locator('#serverContent').get_by_text('example.test:21',exact=True).is_visible()
        page.locator('#serverToggle').click();assert page.locator('#serverBody').is_hidden();page.locator('#serverToggle').click();assert page.locator('#serverBody').is_visible()
        page.locator('#serverContent').get_by_role('button',name='编辑',exact=True).click();assert page.locator('input[name=password]').get_attribute('placeholder')=='已保存 · 留空保留';assert page.locator('input[name=password]').input_value()==''
        page.get_by_role('button',name='取消',exact=True).click();page.locator('.serverEditDialog').wait_for(state='detached')
        assert not errors,errors
        b.close();print('browser passed')
finally:case.doCleanups()
