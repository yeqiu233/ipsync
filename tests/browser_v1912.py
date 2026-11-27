"""Chromium editor workspace with real HTTP handler, mocked remote storage."""
from pathlib import Path
import sys
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
from test_webui import WebTests
from test_v192 import Store
import editor_bridge as eb
case=WebTests();case.setUp();store=Store();store.files['a.json']=b'{"large":9007199254740993,"list":[1,2]}';store.files['a.yaml']=b'foo: 1\r\n'
try:
 with patch.object(eb.sm,'saved',return_value={'max_download_mb':20}),patch.object(eb.sm,'ManagedStorage',return_value=store),sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);ctx=browser.new_context(http_credentials={'username':'admin','password':'test-password-long'});errors=[]
    def start(path,kind):
        r=case.post('/api/editors',{'action':'start','kind':kind,'service':'webdav','path':path});assert r.ok,r.text
        page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        import re
        def api(path,body):
            r=case.post(path,body);return {'ok':r.ok,'data':r.json()}
        page.expose_function('bridgeApi',api)
        html=case.get('/editor/'+kind).text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script defer[^>]+></script>','',html)
        page.set_content(html);page.add_style_tag(content=case.get('/external-editor.css').text);page.add_style_tag(content=case.get('/editor-vendor.css').text);page.add_script_tag(content=case.get('/editor-vendor.js').text)
        page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,JSON.parse(opt.body));return {ok:r.ok,json:async()=>r.data}}}")
        js=case.get('/external-editor.js').text.replace("session=location.hash.slice(1),kind=location.pathname.split('/').pop()",f"session={r.json()['session']!r},kind={kind!r}")
        js=re.sub(r'function load\(src\)\{[^\n]+', 'function load(src){return Promise.resolve();}',js)
        js=re.sub(r'function css\(src\)\{[^\n]+','function css(src){return Promise.resolve();}',js)
        page.add_script_tag(content=js);page.locator('#save').wait_for(timeout=15000);return page
    page=start('a.json','code');assert 'CodeMirror 代码备用' in page.locator('#status').inner_text();page.locator('#format').click();assert '9007199254740993' in page.evaluate('value()');page.locator('#save').click();page.wait_for_function("document.querySelector('#status').textContent.includes('已保存并核验')");assert b'9007199254740993' in store.files['a.json'];page.evaluate("ed.setValue('{bad')");page.locator('#save').click();page.wait_for_function("document.querySelector('#status').textContent.includes('语法检查失败')");page.locator('#close').click();page.locator('dialog.editorDecision').get_by_text('取消',exact=True).click();assert page.evaluate('dirty');page.locator('#close').click();page.locator('dialog.editorDecision').get_by_text('放弃修改',exact=True).click();page.wait_for_function('closed');page.close()
    page=start('a.yaml','code');page.evaluate("ed.setValue('foo: [1,')");page.locator('#check').click();page.wait_for_function("document.querySelector('#status').classList.contains('bad')");page.evaluate("ed.setValue('foo: 2\\n')");page.locator('#save').click();page.wait_for_function("document.querySelector('#status').textContent.includes('已保存并核验')");assert store.files['a.yaml']==b'foo: 2\r\n';page.close()
    page=start('a.txt','text');assert 'CodeMirror 文本' in page.locator('#status').inner_text();assert page.evaluate('ed.getOption("mode")===null');page.evaluate("ed.setValue('text changed')");page.locator('#save').click();page.wait_for_function("document.querySelector('#status').textContent.includes('已保存并核验')");assert store.files['a.txt']==b'text changed';page.close();assert not errors,errors;browser.close();print('PASS: offline text/code, exact JSON formatting, YAML validation, CRLF, manual save, custom confirm')
finally:case.doCleanups()
