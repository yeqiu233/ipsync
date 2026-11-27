"""Browser regression: saved checkboxes, literal keyword expansion and partial reads."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import yaml, re, os
root=Path(__file__).resolve().parents[1]; static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text())
names=['zdxhk.example.com','zdxjp.example.com','zdxkr.example.com','zdxsg.example.com','zdxsj.example.com','zdxus.example.com']
cfg['cloudflare']={'zones':[{'id':'a'*32,'name':'example.com'}],'record_filter':{'mode':'selected','groups':[{'label':'默认分组','enabled':True,'keywords':['ZLT','unmatched'],'names':[names[0].upper()+'.',*names[1:]]}]}}
cfg['github'].update(owner='example',repo='ip-config')
def rr(n):return {'zone_id':'a'*32,'zone':'example.com','name':n,'type':'A','count':1,'proxied':False,'proxy_count':0,'snapshot':'x'}
rows=[rr(n) for n in [names[0].upper()+'.',names[1],names[2],names[3],'zltjp.example.com','zltkr.example.com','other.example.com']]
errors=[];calls=[];partial=False
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(8000);page.on('pageerror',lambda e:errors.append(str(e)))
 def route(path,body):
  if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
  if path=='/api/credentials':return {'credentials':{}}
  if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
  if path=='/api/logs':return {'text':''}
  if path=='/api/dns/records':
   calls.append(body);return {'records':rows,'errors':[{'zone':'example.com','error':'mock timeout'}] if partial else []}
  return {}
 page.expose_function('mockApi',route);html=(static/'index.html').read_text();html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>({ok:true,json:async()=>await window.mockApi(path,opt?.body?JSON.parse(opt.body):null)})");page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg !== "undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');panel.get_by_role('button',name='设置分组',exact=True).click();d=page.locator('dialog.dnsReadGroupDialog');page.wait_for_function("document.querySelector('.dnsReadGroupDialog').textContent.includes('已将 1 个关键词转为指定域名')")
 for n in names+['zltjp.example.com','zltkr.example.com']: assert d.get_by_label(n,exact=True).is_checked(),n
 assert d.get_by_text('已设置 · 本次未返回',exact=True).count()==2
 assert '关键词 · zlt' not in d.locator('.dnsSelectionChips').inner_text()
 assert '关键词 · unmatched' in d.locator('.dnsSelectionChips').inner_text()
 # Add a keyword to an already-open dialog; it should read and expand immediately.
 d.get_by_label('新关键词或完整域名').fill('other');d.get_by_role('button',name='添加关键词',exact=True).click();page.wait_for_function("document.querySelector('.dnsReadGroupDialog .dnsSelectionChips').textContent.includes('指定域名 · other.example.com')")
 assert d.get_by_label('other.example.com',exact=True).is_checked()
 page.screenshot(path='/mnt/data/ip-sync-v1.8.16-groups.png')
 d.get_by_role('button',name='确定',exact=True).click();f=page.evaluate('cfg.cloudflare.record_filter.groups[0]');assert f['keywords']==['unmatched'];assert len(f['names'])==9
 # A partial API inventory must not discard a keyword even if it has matches.
 partial=True;panel.get_by_role('button',name='设置分组',exact=True).click();page.wait_for_function("document.querySelector('.dnsReadGroupDialog').textContent.includes('部分读取失败')");d.get_by_label('新关键词或完整域名').fill('zdx');d.get_by_role('button',name='添加关键词',exact=True).click();page.wait_for_function("document.querySelector('.dnsReadGroupDialog').textContent.includes('部分读取失败')");assert '关键词 · zdx' in d.locator('.dnsSelectionChips').inner_text();d.get_by_role('button',name='取消',exact=True).click();assert page.evaluate('cfg.cloudflare.record_filter.groups[0].keywords')==['unmatched']
 # Unit checks for caps and deduplication with the actual JS implementation.
 result=page.evaluate("""()=>{const g={groups:[{names:[],keywords:['x','nothing']}]};const r=dnsResolveGroupKeywords(g,Array.from({length:51},(_,i)=>({name:'x'+i+'.example.com'})));return {g,r}}""");assert result['g']['groups'][0]['keywords']==['x','nothing'] and result['r']['limited']==1
 assert not errors,errors;print('PASS: normalized saved selections, missing names, keyword expansion, partial read, cancel, caps');b.close()
