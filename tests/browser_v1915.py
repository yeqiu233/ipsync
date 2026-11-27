"""Real Chromium + HTTP, offline CodeMirror fallback, no remote storage writes during preview."""
from pathlib import Path
import requests
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from test_webui import WebTests
from test_v192 import Store
import editor_bridge as eb
case=WebTests();case.setUp();store=Store();store.files['README.md']=('# 标题\n\n**粗体**\n\n| 组件 | 值 |\n|---|---|\n|A|B|\n\n```sh\necho hi\n```\n\n'+''.join(f'## Section {i}\n\nline {i}\n\n' for i in range(50))).encode()
try:
 with patch.object(eb.sm,'saved',return_value={'max_download_mb':20}),patch.object(eb.sm,'ManagedStorage',return_value=store),sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);ctx=browser.new_context(http_credentials={'username':'admin','password':'test-password-long'},viewport={'width':1400,'height':850});errors=[]
    # Sandbox Chromium blocks direct loopback: inject page and bridge API through real local HTTP.
    import re
    page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e))); token=case.post('/api/editors',{'action':'start','kind':'code','service':'webdav','path':'README.md'}).json()['session']
    def api(path,body):
        r=case.post(path,body);return {'ok':r.ok,'data':r.json()}
    page.expose_function('bridgeApi',api)
    html=case.get('/editor/code').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script defer[^>]+></script>','',html)
    page.set_content(html);page.add_style_tag(content=case.get('/external-editor.css').text);page.add_style_tag(content=case.get('/editor-vendor.css').text);page.add_script_tag(content=case.get('/editor-vendor.js').text)
    page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,JSON.parse(opt.body));return {ok:r.ok,json:async()=>r.data}}}")
    js=case.get('/external-editor.js').text.replace("session=location.hash.slice(1),kind=location.pathname.split('/').pop()",f"session={token!r},kind='code'")
    js=re.sub(r'function load\(src\)\{[^\n]+','function load(src){return Promise.resolve();}',js);js=re.sub(r'function css\(src\)\{[^\n]+','function css(src){return Promise.resolve();}',js)
    page.add_script_tag(content=js);page.locator('#preview h1').wait_for(timeout=15000);assert page.locator('#preview h1').inner_text()=='标题';assert page.locator('#preview td').all_inner_texts()==['A','B'];assert page.locator('#preview pre').inner_text().strip()=='echo hi';assert page.locator('#workspace').evaluate('(e)=>e.classList.contains("split")')
    page.wait_for_timeout(200);page.evaluate('ed.scrollTo(null,ed.heightAtLine(65,"local"))');page.wait_for_timeout(200);assert page.locator('#preview').evaluate('(e)=>e.scrollTop')>100
    page.wait_for_timeout(200);page.locator('#preview').evaluate('(e)=>e.scrollTop=0');page.wait_for_timeout(200);assert page.evaluate('ed.getScrollInfo().top')<40
    page.locator('[data-md-mode=preview]').click();assert page.locator('#editor').is_hidden();page.locator('[data-md-mode=source]').click();assert page.locator('#preview').is_hidden();page.locator('[data-md-mode=split]').click();page.locator('#preview h1').wait_for()
    page.locator('#mdDivider').focus();page.keyboard.press('ArrowRight');assert page.locator('#mdDivider').get_attribute('aria-valuenow')=='55'
    page.evaluate('ed.setValue("# 新标题\\n\\n<script>alert(1)</script>\\n\\n![x](https://example.org/x)")');page.wait_for_function("document.querySelector('#preview h1').textContent==='新标题'");assert page.locator('#preview script').count()==0 and page.locator('#preview img').count()==0
    assert store.writes==0;page.locator('#save').click();page.wait_for_function("document.querySelector('#status').textContent.includes('已保存并核验')");assert store.writes==1
    assert not errors,errors;browser.close();print('PASS: real HTTP offline Markdown, live preview, scroll, modes, divider, safety, manual save')
finally:case.doCleanups()
