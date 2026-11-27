from pathlib import Path
from playwright.sync_api import sync_playwright
import yaml, re, os, copy
root=Path(__file__).resolve().parents[1]; static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']={'zones':[{'id':'a'*32,'name':'example.com'}],'record_filter':{'mode':'selected','keywords':['zdx'],'names':['old.example.com']}};cfg['github'].update(owner='example',repo='ip-config')
rows=[{'zone_id':'a'*32,'zone':'example.com','name':n,'type':'A','count':1,'proxied':False,'proxy_count':0,'snapshot':'x'} for n in ['zdxhk.example.com','zltjp.example.com','old.example.com']];calls=[];errors=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(5000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 def route(path,body):
  if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
  if path=='/api/credentials':return {'credentials':{}}
  if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
  if path=='/api/logs':return {'text':''}
  if path=='/api/dns/records':calls.append((path,body));return {'records':rows,'errors':[]}
  if path=='/api/dns/change':
   calls.append((path,body));rows.append({**rows[0],'name':body['groups'][0]['name']});return {'results':[{'ok':True,'count':1,'zone':'example.com'}]}
  return {}
 page.expose_function('mockApi',route);html=(static/'index.html').read_text();html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>({ok:true,json:async()=>await window.mockApi(path,opt?.body?JSON.parse(opt.body):null)})");page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg !== "undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');panel.get_by_role('button',name='设置分组',exact=True).click();d=page.locator('dialog.dnsReadGroupDialog');assert d.get_by_label('按设置读取 默认分组').is_checked();assert 'zdx' in d.locator('.dnsSelectionChips').inner_text()
 d.get_by_role('button',name='＋ 添加分组').click();d.get_by_label('分组名称',exact=True).fill('联通');d.get_by_role('button',name='读取 DNS 记录',exact=True).click();d.get_by_label('zltjp.example.com',exact=True).check();d.get_by_label('按设置读取 默认分组').uncheck();d.get_by_role('button',name='＋ 新增记录组',exact=True).click();child=page.locator('dialog.recordDialog').filter(has=page.get_by_role('heading',name='新增 DNS 记录组',exact=True));child.get_by_label('记录名称（完整域名）').fill('zltkr.example.com');child.get_by_label('记录值（IP / 域名 / TXT）').fill('1.1.1.1');child.get_by_role('button',name='提交',exact=True).click();page.wait_for_function("document.querySelector('.dnsReadGroupDialog .dnsSelectionChips').textContent.includes('zltkr.example.com')");assert any(a=='/api/dns/change' and v['action']=='create_group' for a,v in calls)
 page.screenshot(path='/mnt/data/ip-sync-v1.8.13-groups.png');d.get_by_role('button',name='确定',exact=True).click();f=page.evaluate('cfg.cloudflare.record_filter');assert f['groups'][0]['enabled'] is False and f['groups'][1]['names']==['zltjp.example.com','zltkr.example.com'];panel.get_by_role('button',name='读取 DNS 记录',exact=True).click();page.wait_for_timeout(150);assert calls[-1][1]['record_filter']==f
 panel.get_by_role('button',name='设置分组',exact=True).click();d.get_by_label('按设置读取 联通').uncheck();d.get_by_role('button',name='取消',exact=True).click();assert page.evaluate('cfg.cloudflare.record_filter.groups[1].enabled') is True
 page.set_viewport_size({'width':390,'height':844});panel.get_by_role('button',name='设置分组',exact=True).click();rect=d.bounding_box();assert rect['x']>=0 and rect['x']+rect['width']<=390;page.screenshot(path='/mnt/data/ip-sync-v1.8.13-mobile.png');assert not errors,errors;print('PASS: legacy migration, group add/selection, nested create, request payload, cancel, mobile bounds');b.close()
