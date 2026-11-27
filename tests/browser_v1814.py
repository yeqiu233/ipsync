"""Real local login, and browser UI using a deterministic API bridge for remote services."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import copy, json, os, re, yaml
root=Path(__file__).resolve().parents[1]; static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']={'zones':[{'id':'a'*32,'name':'example.com'}],'record_filter':{'mode':'selected','groups':[{'label':'测试组','enabled':True,'keywords':['test'],'names':[]}]}};cfg['github'].update(owner='example',repo='ip-config');cfg['tasks'][0]['ui_collapsed']=False
rows=[{'zone_id':'a'*32,'zone':'example.com','name':n,'type':typ,'count':1,'proxied':False,'proxy_count':0,'snapshot':'x'} for n,typ in [('testkr.example.com','A'),('testkr.example.com','AAAA'),('testsg.example.com','A')]]
files={'Cloudflare.xlsx':'sample', 'test.txt':'old'};calls=[];errors=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(8000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 def route(path,body):
  if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
  if path=='/api/credentials':return {'credentials':{}}
  if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
  if path=='/api/logs':return {'text':''}
  if path=='/api/dns/records':calls.append((path,body));return {'records':rows,'errors':[]}
  if path=='/api/files/browse':return {'path':body['path'],'entries':[{'name':n,'path':(body['path']+'/' if body['path'] else '')+n,'directory':False} for n in files]}
  if path=='/api/files/manage':
   calls.append((path,body));action=body['action'];name=body['path'].split('/')[-1]
   if action=='read':return {'kind':'text','text':files[name],'encoding':'utf-8','editable':True,'version':'hash'}
   if action=='stat':return {'version':'hash'}
   if action in ('save','create'):files[name]=body.get('text','')
   if action=='delete':files.pop(name)
   return {'ok':True}
  return {}
 page.expose_function('mockApi',route);html=(static/'index.html').read_text();html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>({ok:true,json:async()=>await window.mockApi(path,opt?.body?JSON.parse(opt.body):null)})");page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg !== "undefined" && !!cfg')
 page.locator('[data-view=tasksView]').click();page.locator('.pathField').first.get_by_role('button',name='浏览',exact=True).click();d=page.locator('dialog.fileManagerDialog');d.get_by_role('button',name=re.compile('test.txt')).click();d.get_by_role('button',name='查看 / 编辑').click();editor=page.locator('dialog.fileEditorDialog');editor.get_by_label('文件内容').fill('changed');editor.get_by_role('button',name='保存文件').click();page.wait_for_function("!document.querySelector('dialog.fileEditorDialog')");assert files['test.txt']=='changed';d.get_by_role('button',name='＋ 新建文件').click();create=page.locator('dialog').filter(has=page.get_by_role('heading',name='新建文件'));create.get_by_label('新文件名称').fill('new.md');create.get_by_label('初始内容').fill('hello');create.get_by_role('button',name='创建文件').click();d.get_by_role('button',name=re.compile('new.md')).click();page.screenshot(path='/mnt/data/ip-sync-v1.8.14-files.png');d.get_by_role('button',name='删除文件').click();page.wait_for_timeout(100);assert 'new.md' not in files;d.get_by_role('button',name='取消',exact=True).click()
 page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');link=panel.locator('.dnsLinkPanel');link.get_by_role('button',name='展开 ▾').click();link.get_by_role('button',name='读取分组记录').click();link.get_by_label('原始链接模板').fill('vless://dummy@old.example.com:8443?security=tls&sni=old.example.com#%E6%B5%8B%E8%AF%95');link.get_by_label('第 1 项类型').select_option('original');link.get_by_label('第 2 项类型').select_option('text');link.get_by_label('第 2 项自定义内容').fill(' | ');link.get_by_label('第 3 项类型').select_option('subdomain');link.get_by_role('button',name='删除第 5 项',exact=True).click();link.get_by_role('button',name='删除第 4 项',exact=True).click();link.get_by_role('button',name='生成链接').click();out=link.get_by_label('生成结果（一行一条）').input_value();assert len(out.splitlines())==2,out;assert '@testkr.example.com:8443?security=tls&sni=old.example.com#' in out;assert '%E6%B5%8B%E8%AF%95%20%7C%20testkr' in out;link.scroll_into_view_if_needed();page.screenshot(path='/mnt/data/ip-sync-v1.8.14-links.png');assert not errors,errors
 # Login page rendered with reference-inspired CSS, without real credentials.
 page.set_content((static/'login.html').read_text().replace('<link rel="stylesheet" href="/login.css?v=1.8.14">','').replace('<script src="/login.js?v=1.8.14" defer></script>',''));page.add_style_tag(content=(static/'login.css').read_text());page.add_script_tag(content=(static/'login.js').read_text());page.get_by_label('用户名').fill('admin');page.get_by_label('密码',exact=True).fill('sample-password');page.get_by_role('button',name='显示密码').click();assert page.locator('#password').get_attribute('type')=='text';page.get_by_role('button',name='隐藏密码').click();page.screenshot(path='/mnt/data/ip-sync-v1.8.14-login.png');page.set_viewport_size({'width':390,'height':844});page.screenshot(path='/mnt/data/ip-sync-v1.8.14-login-mobile.png');print('PASS: file manager create/edit/delete, DNS link generation and dedup, login password eye');b.close()
