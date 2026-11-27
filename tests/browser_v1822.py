from pathlib import Path
from playwright.sync_api import sync_playwright
import re, yaml, os, copy
root=Path(__file__).resolve().parents[1];static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text())
cfg['dns_tasks']=[{'name':'测试黑名单','enabled':False,'record_name':'x.example.com','record_type':'A','source_kind':'local','source':'history.xlsx','sheet':0,'country_column':'J','date_column':'A','ip_column':'B','speed_column':'G','countries':'美国,日本','all_countries':True,'filter_mode':'blacklist','count':5,'window_days':3}]
errors=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(5000);page.on('pageerror',lambda e:errors.append(str(e)))
 def route(path,payload):
  if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
  if path=='/api/credentials':return {'credentials':{}}
  if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
  if path=='/api/logs':return {'text':''}
  return {}
 page.expose_function('mockApi',route);html=(static/'index.html').read_text();html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>({ok:true,json:async()=>await window.mockApi(path,opt?.body?JSON.parse(opt.body):null)})");page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg !== "undefined" && !!cfg');page.locator('[data-view=dnsView]').click();card=page.locator('#dnsTasks .task').first
 country=card.locator('.countryField');assert '排除 美国、日本' in country.locator('select option:checked').inner_text();assert country.get_by_role('button',name='设置',exact=True).is_visible();country.get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog[open]');assert d.get_by_role('heading',name='设置排除国家').is_visible();d.get_by_label('国家 1',exact=True).fill('');d.get_by_label('国家 2',exact=True).fill('');d.get_by_role('button',name='确定',exact=True).click();assert page.evaluate('cfg.dns_tasks[0].all_countries && cfg.dns_tasks[0].countries === ""');assert '无排除' in country.locator('select option:checked').inner_text()
 card.locator('label.field').filter(has_text='国家筛选模式').locator('select').select_option('whitelist');assert country.get_by_role('button',name='设置',exact=True).is_hidden();card.locator('label.field').filter(has_text='国家筛选模式').locator('select').select_option('blacklist');assert country.get_by_role('button',name='设置',exact=True).is_visible();text=page.evaluate("dnsSelectionText({ips:['2.2.2.2'],fallback_ips:['1.1.1.1'],total:2})");assert '旧 DNS 补足 1 条' in text and '预计最终记录 2 条' in text;assert not errors,errors;print('PASS: blacklist all scope, edit and clear exclusions, switch whitelist, fallback preview');b.close()
