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
  page.set_viewport_size({'width':1440,'height':900});page.wait_for_function('document.body.classList.contains("navPinned")')
  out=Path(os.environ['SCREENSHOT_DIR'])
  def capture(name):page.screenshot(path=str(out/(name+'.png')))
  def nav(key):
   if page.locator('#navOpen').is_visible():
    page.locator('#navOpen').click();page.wait_for_timeout(240)
   if key.startswith('setting:'):
    if page.locator('#settingsNavChildren').get_attribute('hidden') is not None:page.locator('#settingsNav').click()
    page.locator('[data-setting='+key.split(':')[1]+']').click()
   else:page.locator('[data-view='+key+']').click()
   page.wait_for_timeout(180)
  for theme in ['light','dark']:
   if page.locator('html').get_attribute('data-theme')!=theme:page.locator('#theme').click()
   for key in ['overview','tasksView','dnsView','filesView','logsView']+['setting:'+x for x in ['webdav','github','cloudflare','server','monitor','editor','advanced','update']]:
    nav(key);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(theme,key,1440)
    if key in ['overview','tasksView','setting:webdav','filesView']:capture(theme+'-'+key.replace(':','-'))
  if page.locator('html').get_attribute('data-theme')!='light':page.locator('#theme').click()
  for width in [320,390,768,1024]:
   page.set_viewport_size({'width':width,'height':850});page.wait_for_timeout(150)
   for key in ['overview','tasksView','dnsView','filesView','logsView']+['setting:'+x for x in ['webdav','github','cloudflare','server','monitor','editor','advanced','update']]:
    nav(key);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,key)
    if width<=680:
     assert page.evaluate('parseFloat(getComputedStyle(document.querySelector("main")).paddingTop)<=12'),(width,key,'top padding')
     if key=='overview':
      assert page.evaluate('''()=>{const cards=[...document.querySelectorAll('#overview .metric')];return cards.length===4&&cards.every(e=>parseFloat(getComputedStyle(e).borderTopWidth)>0&&parseFloat(getComputedStyle(e).borderTopLeftRadius)>0)&&parseFloat(getComputedStyle(cards[0].parentElement).gap)>0}''')
     if key=='setting:webdav':assert page.locator('#settings [data-profile-service=webdav] .configCard').count()==3
    if width==390 and key in ['overview','tasksView','setting:webdav']:capture('mobile-'+key.replace(':','-'))
  assert not errors,errors
  b.close();print('all 13 routes in two themes and five screen widths passed')
finally:case.doCleanups()
