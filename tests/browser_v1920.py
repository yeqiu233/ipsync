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
        page.evaluate("showUpdateState({current:'1.9.20',latest:'1.9.20',phase:'ready',check_mode:'manual',last_check:Date.now()/1000})")
        assert page.locator('#updateCheck').is_enabled() and not page.locator('#updateInstall').is_visible()
        card=page.locator('#systemUpdatePanel');card.screenshot(path=str(out/'ipsync-v1.9.20-mobile.png'))
        page.evaluate("showUpdateState({current:'1.9.20',latest:'1.9.20',phase:'ready',last_check:Date.now()/1000})")
        assert page.locator('#updateRepair').is_visible() and page.locator('#updateCheck').is_disabled()
        page.evaluate("showUpdateState({current:'1.9.20',latest:'1.9.21',phase:'available',check_mode:'manual',last_check:Date.now()/1000})")
        assert page.locator('#updateInstall').is_enabled()
        for width in [320,390,680,1024,1440]:
            page.set_viewport_size({'width':width,'height':844});assert card.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        page.set_viewport_size({'width':1440,'height':850});card.screenshot(path=str(out/'ipsync-v1.9.20-desktop.png'))
        page.locator('[data-view=filesView]').click();page.get_by_role('button',name='媒体库',exact=True).click();page.wait_for_function('document.querySelectorAll(".fmWindowTab").length===1');page.locator('.fmWindow').get_by_role('button',name='最小化窗口').click();assert page.locator('.fmWindow').is_hidden();page.locator('#fmDock .fmWindowTab').click();assert page.locator('.fmWindow').is_visible()
        page.locator('.fmWindow').get_by_label('选择 movie.mp4').check();page.locator('.fmWindow').get_by_role('button',name='分享',exact=True).click();d=page.get_by_role('dialog');d.get_by_label('有效期数值').fill('3');d.get_by_label('有效期单位').select_option('60');d.get_by_role('button',name='创建分享').click();d.get_by_label('分享地址').wait_for();assert '/share/' in d.get_by_label('分享地址').input_value();d.get_by_role('button',name='关闭',exact=True).click();page.get_by_role('button',name='分享管理').click();d=page.get_by_role('dialog');d.get_by_text('文件 · movie.mp4').wait_for();d.get_by_role('button',name='关闭',exact=True).click();page.locator('#fmDock').screenshot(path=str(out/'ipsync-v1.9.20-dock.png'))
        assert not errors,errors;b.close();print('browser passed')
finally:case.doCleanups()
