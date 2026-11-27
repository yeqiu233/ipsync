"""Browser UI test with mocked health endpoint; no external network required."""
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]/'app'/'static'
js=(root/'ui.js').read_text();block=js[js.index('const editorsCall='):js.index('// V1.9.3:')]
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page();page.set_content('<body></body>');page.add_style_tag(content=(root/'ui.css').read_text())
    page.add_script_tag(content='''
    const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
    const button=(text,fn,cls)=>{const b=el('button',text,cls);b.addEventListener('click',fn);return b};
    const notice=()=>{},uiConfirm=async()=>true;
    window.calls=[];const api=async(path,data,signal)=>{calls.push(data);if(data.action==='settings')return {office_url:'',sync_url:'',jwt_set:false,office_enabled:false,assets:{}};
    if(data.action==='test_office')return await new Promise((resolve,reject)=>{window.finish=resolve;signal.addEventListener('abort',()=>reject(new DOMException('aborted','AbortError')),{once:true})});};
    '''+block)
    page.evaluate('editorSettings()');d=page.locator('dialog');d.wait_for();test=d.locator('.externalEditorCard').first.locator('button');status=d.locator('.officeTestStatus')
    test.click();assert '请先填写' in status.inner_text()
    d.get_by_label('文档服务器根地址').fill('https://office.example:4443');test.click();assert status.get_attribute('data-state')=='pending';assert test.is_disabled();assert d.get_by_label('文档服务器根地址').is_disabled()
    assert page.evaluate('calls.find(x=>x.action==="test_office").office_url')=='https://office.example:4443'
    page.evaluate("finish({ok:true,message:'ONLYOFFICE 健康检查通过',endpoint:'https://office.example:4443/healthcheck',elapsed_ms:42})");page.wait_for_function("document.querySelector('.officeTestStatus').dataset.state==='good'");assert '42 ms' in status.inner_text();assert '不保存表单' in status.inner_text();assert test.is_enabled()
    test.click();page.evaluate("finish({ok:false,message:'HTTPS 证书校验失败',elapsed_ms:10})");page.wait_for_function("document.querySelector('.officeTestStatus').dataset.state==='error'");assert '证书校验失败' in status.inner_text();assert test.is_enabled()
    assert not page.evaluate("calls.some(x=>x.action==='configure')")
    test.click();page.evaluate("finish({ok:false,message:'连接超时'})");page.wait_for_function("document.querySelector('.officeTestStatus').dataset.state==='error'");assert '连接超时' in status.inner_text()
    d.get_by_role('button',name='关闭',exact=True).click();d.wait_for(state='detached');browser.close();print('PASS: test current URL, immediate loading, success/failure, no config writes')
