"""Navigation drawer and settings page browser regression, real local HTTP API via bridge."""
import re, os
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_webui import WebTests
case=WebTests();case.setUp()
try:
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':390,'height':844});page.set_default_timeout(7000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def bridge(path,body):
   r=case.get(path) if body is None else case.post(path,body)
   return {'ok':r.ok,'status':r.status_code,'data':r.json()}
  html=re.sub(r'<link rel="stylesheet"[^>]+>|<script src="[^>]+></script>','',case.get('/').text)
  page.expose_function('bridgeApi',bridge);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
  page.evaluate("""()=>{let values={};for(const name of ['sessionStorage','localStorage'])Object.defineProperty(window,name,{value:{getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v,removeItem:k=>delete values[k]}});window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}};}""")
  for name in ['ui.js','system-update.js','server-settings.js']:page.add_script_tag(content=case.get('/'+name).text)
  page.wait_for_function('typeof cfg!=="undefined" && !!cfg && savedConfig!==null')
  assert page.locator('#overview').is_visible();assert page.locator('.topbar,#flowToggle,#refresh,#runAll,[data-page-help]').count()==0
  assert page.locator('#navOpen').is_visible();page.locator('#navOpen').click();page.locator('#settingsNav').click();assert page.locator('[data-setting]').count()==8;assert page.locator('#settingsNavChildren').is_visible()
  page.locator('#settingsNav').click();assert page.locator('#settingsNavChildren').is_hidden();page.locator('#settingsNav').click()
  if os.environ.get('SCREENSHOT_DIR'):page.screenshot(path=os.environ['SCREENSHOT_DIR']+'/drawer-mobile.png')
  for key,selector in [('webdav','[data-profile-service=webdav]'),('github','[data-profile-service=github]'),('cloudflare','[data-profile-service=cloudflare]'),('server','#serverPanel'),('monitor','#monitorTool'),('editor','#editorTool'),('advanced','#advancedPanel'),('update','#systemUpdatePanel')]:
   if page.locator('#navOpen').is_visible():page.locator('#navOpen').click()
   if not page.locator('#settingsNavChildren').is_visible():page.locator('#settingsNav').click()
   page.locator('[data-setting='+key+']').click();page.wait_for_function('(k)=>activeView==="settings"&&activeSetting===k',arg=key);assert page.locator(selector).is_visible();assert page.locator('#navOpen').is_visible();assert page.locator('dialog[open]').count()==0
   assert page.locator('#settings').evaluate('(e)=>[...e.querySelectorAll("[data-profile-service],#serverPanel,#monitorTool,#editorTool,#advancedPanel,#systemUpdatePanel")].filter(x=>x.getClientRects().length).length===1')
   if key=='editor':page.locator('#editorTool .externalEditorCard').first.wait_for()
  assert page.evaluate('sessionRead("settingsPage")')=='update'
  page.locator('#navOpen').click();page.locator('#theme').click();assert page.locator('html').get_attribute('data-theme')=='dark';page.locator('#navClose').click();assert page.locator('#navOpen').is_visible()
  page.set_viewport_size({'width':1440,'height':850});page.wait_for_function('document.body.classList.contains("navPinned")');page.locator('#navPin').click();page.locator('#navClose').click();page.locator('#navOpen').click();page.locator('#navPin').click();assert page.locator('body').evaluate('e=>e.classList.contains("navPinned")');assert page.locator('.workspace').evaluate('e=>e.getBoundingClientRect().left>=269')
  page.locator('[data-setting=monitor]').click();assert page.locator('#monitorTool').is_visible();assert page.locator('#appSidebar').is_visible()
  if os.environ.get('SCREENSHOT_DIR'):page.screenshot(path=os.environ['SCREENSHOT_DIR']+'/drawer-desktop.png')
  page.locator('[data-view=filesView]').click();page.wait_for_function('activeView==="filesView"');assert page.locator('#filesView').is_visible();assert page.locator('#fmEditorSettings').count()==0
  for width in [320,390,680,900,1024,1440]:
   page.set_viewport_size({'width':width,'height':850});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
  assert not errors,errors
  b.close();print('navigation browser passed')
finally:case.doCleanups()
