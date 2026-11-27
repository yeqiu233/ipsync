"""Compact toolbar and Office status UI in Chromium; fake DocsAPI and API responses."""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]/'app/static'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=b.new_page(viewport={'width':1440,'height':900});errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    # Sandbox blocks navigation, so simulate localStorage on the injected page.
    html=re.sub(r'<link rel="stylesheet"[^>]+>|<script defer[^>]+></script>','',(root/'external-editor.html').read_text());page.set_content(html)
    page.add_style_tag(content=(root/'external-editor.css').read_text())
    page.evaluate('''()=>{const prefs=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>prefs.get(k)||null,setItem:(k,v)=>prefs.set(k,v)}});window.mockStatus={name:'test.xlsx',status:'已打开，等待保存',finished:false,office_diagnostics:{file_requests:1,file_result:'读取成功',callback_requests:1,callback_result:'签名通过，状态 1'}}; window.fetch=async(_,opt)=>({ok:true,json:async()=>JSON.parse(opt.body).action==='office_config'?{office_url:'https://docs.test',config:{}}:mockStatus});window.DocsAPI={DocEditor:class{constructor(id,c){window.events=c.events;const div=document.getElementById(id);div.textContent='Office mock';c.events.onAppReady();c.events.onDocumentReady();}}};}''')
    js=(root/'external-editor.js').read_text().replace('session=location.hash.slice(1),kind=location.pathname.split(\'/\').pop()',"session='"+'A'*43+"',kind='office'")
    js=re.sub(r'function load\(src\)\{[^\n]+','function load(src){return Promise.resolve();}',js);page.add_script_tag(content=js)
    page.wait_for_function("document.querySelector('#statusLabel').textContent==='已就绪'")
    assert page.locator('#workbar').bounding_box()['height']==44
    assert page.locator('#workspace').bounding_box()['height']==856
    assert not page.locator('#officeDiag').is_visible()
    page.locator('#statusToggle').click();assert page.locator('#officeDiag').is_visible();assert '读取成功' in page.locator('#officeDiag').inner_text();page.locator('#dismissStatus').click()
    page.evaluate('events.onDocumentStateChange({data:true})');assert page.locator('#statusLabel').inner_text()=='等待写回'
    page.evaluate("mockStatus.status='已保存并核验 · 2026/11/27 12:00:00';mockStatus.office_diagnostics.callback_requests=2;mockStatus.office_diagnostics.callback_result='签名通过，状态 6'")
    page.wait_for_function("document.querySelector('#statusLabel').textContent==='上次已保存'",timeout=7000)
    page.evaluate('events.onDocumentStateChange({data:true})');page.evaluate('refresh()');assert page.locator('#statusLabel').inner_text()=='等待写回'
    page.locator('#fullscreen').click();assert not page.locator('#workbar').is_visible();assert page.locator('#workspace').bounding_box()['height']==900
    assert page.evaluate("localStorage.getItem('ipsync.workspace.immersive.office')")=='1'
    page.keyboard.press('Escape');assert page.locator('#workbar').is_visible()
    page.set_viewport_size({'width':360,'height':740});assert page.locator('#workbar').bounding_box()['height']==44;assert page.locator('#close').bounding_box()['x']+page.locator('#close').bounding_box()['width']<=360
    page.locator('#fullscreen').click();page.evaluate("events.onError({data:{errorCode:-4,errorDescription:'Download failed'}})");assert page.locator('#workbar').is_visible();assert page.locator('#statusLabel').inner_text()=='编辑异常'
    page.locator('#close').click();assert page.locator('dialog[open]').is_visible();page.locator('dialog[open] button').first.click()
    assert not errors,errors;b.close();print('PASS: 44px toolbar, diagnostics, automatic callback status, fullscreen preference, mobile, error and close confirmation (mock Office)')
