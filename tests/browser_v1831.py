from pathlib import Path
import os,sys,unittest,requests
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from playwright.sync_api import sync_playwright
from test_webui import WebTests
from openpyxl import Workbook,load_workbook

case=WebTests();case.setUp()
try:
 root=case.data/'local-tables';root.mkdir();wb=Workbook();a=wb.active;a.title='测速结果';b=wb.create_sheet('备注');a.append(['IP地址','端口','延迟(ms)','平均速率(MB/s)','地区']);
 for i in range(2,119):a.append([f'192.0.2.{i}',443,100+i,18.5,'新加坡'])
 b['A1']='原始备注';wb.save(root/'test.xlsx');wb.close();(root/'config.json').write_bytes(b'{\r\n  "name": "test",\r\n  "enabled": true\r\n}\r\n')
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1367,'height':900},http_credentials={'username':'admin','password':'test-password-long'});page.set_default_timeout(12000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());
  # Browser sandbox blocks navigation; bridge API requests to real HTTP server, inject authenticated assets.
  import re
  assert requests.get(case.url+'/editor-vendor.js').status_code==401
  def bridge(path,body):
   res=case.get(path) if body is None else case.post(path,body);return {'ok':res.ok,'status':res.status_code,'data':res.json()}
  page.expose_function('bridgeApi',bridge)
  html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text);page.add_style_tag(content=case.get('/editor-vendor.css').text);page.add_script_tag(content=case.get('/editor-vendor.js').text);page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}}}")
  page.add_script_tag(content=case.get('/ui.js').text);page.evaluate('fileVendorPromise=Promise.resolve()');page.wait_for_function('!!cfg');
  def open_file(name):
   page.evaluate('name=>{fileEditDialog(name,obj=>api("/api/files/manage",{role:"target",kind:"local_table",...obj}),()=>{});}',name)
  open_file('test.xlsx');d=page.get_by_role('dialog',name='文件查看与编辑');d.get_by_label('A118',exact=True).wait_for();assert d.locator('tbody tr').count()==118;assert d.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1 && e.scrollHeight<=e.clientHeight+1');page.screenshot(path='/mnt/data/ip-sync-v1.8.31-sheet.png');d.get_by_label('A2',exact=True).fill('203.0.113.1');d.get_by_role('button',name='备注',exact=True).click();d.get_by_label('A1',exact=True).fill('新备注');d.get_by_role('button',name='测速结果',exact=True).click();assert d.get_by_label('A2',exact=True).input_value()=='203.0.113.1';d.get_by_role('button',name='撤销',exact=True).click();d.get_by_role('button',name='备注',exact=True).click();assert d.get_by_label('A1',exact=True).input_value()=='原始备注';d.get_by_role('button',name='重做',exact=True).click();assert d.get_by_label('A1',exact=True).input_value()=='新备注';d.get_by_role('button',name='保存文件').click();d.wait_for(state='detached');wb=load_workbook(root/'test.xlsx');assert wb['测速结果']['A2'].value=='203.0.113.1';assert wb['备注']['A1'].value=='新备注';wb.close();
  open_file('config.json');d=page.get_by_role('dialog',name='文件查看与编辑');d.locator('.CodeMirror').wait_for();page.wait_for_function("document.querySelector('.CodeMirror')?.CodeMirror?.getValue().includes('test')");assert d.get_by_role('button',name='保存文件').is_disabled();d.get_by_role('button',name='查找',exact=True).click();d.locator('.CodeMirror-dialog input').wait_for();page.locator('.CodeMirror-dialog input').press('Escape');page.screenshot(path='/mnt/data/ip-sync-v1.8.31-code.png');page.evaluate("document.querySelector('.CodeMirror').CodeMirror.replaceRange('new',{line:1,ch:11},{line:1,ch:15})");assert not d.get_by_role('button',name='保存文件').is_disabled();page.set_viewport_size({'width':390,'height':844});assert d.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth+1 && e.scrollWidth<=e.clientWidth+1');page.screenshot(path='/mnt/data/ip-sync-v1.8.31-mobile.png');d.get_by_role('button',name='保存文件').click();d.wait_for(state='detached');raw=(root/'config.json').read_bytes();assert b'\r\n' in raw and b'new' in raw,raw;assert not errors,errors;browser.close();print('PASS: live HTTP/auth, 118 rows, no outer overflow, multi-sheet edit/undo/redo/save, offline CodeMirror/find, CRLF, mobile')
finally:case.doCleanups()
