from pathlib import Path
from playwright.sync_api import sync_playwright
import json,yaml,copy,os
root=Path(__file__).resolve().parents[1]; static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['github'].update(owner='example',repo='ip-config');cfg['tasks'][1].update(sync_type='local_table',target='history.xlsx',target_sheet=1,sheet=1)
cfg['dns_tasks']=[{'name':'电信韩国优选','enabled':False,'record_name':'zdxkr.example.com','record_type':'A','source_kind':'local','source':'history.xlsx','sheet':0,'country_column':'J','date_column':'A','ip_column':'B','speed_column':'G','countries':'韩国,日本','all_countries':False,'filter_mode':'whitelist','count':5,'window_days':3}]
errors=[];requests=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=b.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(6000); page.on('pageerror',lambda e:errors.append(str(e)))
 def route(path,payload):
  if path=='/api/config': ans={'config':cfg,'revision':'r','managed':True,'credential_status':{}}
  elif path=='/api/credentials':ans={'credentials':{}}
  elif path=='/api/status':ans={'tasks':{},'dns_tasks':{},'running':False}
  elif path=='/api/logs':ans={'text':''}
  elif path=='/api/files/browse':
   requests.append(payload); folder=payload['path']; kind=payload['kind'];role=payload['role'];ans={'path':folder,'entries':([{'name':'测 速','path':'测 速','directory':True},{'name':'history.xlsx','path':'history.xlsx','directory':False},{'name':'ip.txt','path':'ip.txt','directory':False}] if not folder else [{'name':'测速结果.csv','path':folder+'/测速结果.csv','directory':False},{'name':'旧数据.xlsx','path':folder+'/旧数据.xlsx','directory':False}]),'truncated':False}
  elif path=='/api/dns/columns':requests.append(payload);ans={'headers':['日期','IP','C','D','E','F','速度','H','I','国家'],'countries':['韩国','日本','新加坡','中国香港','美国','德国','荷兰'],'rows':18}
  else: ans={}
  return ans
 page.expose_function('mockApi',route)
 html=(static/'index.html').read_text();import re
 html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html)
 page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>({ok:true,json:async()=>await window.mockApi(path,opt?.body?JSON.parse(opt.body):null)})");page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg !== "undefined" && !!cfg');page.locator('[data-view=tasksView]').click();first=page.locator('#tasksView .task').first
 # sheet indexes preserve underlying config
 assert first.get_by_label('源工作表',exact=True).input_value()=='1'
 first.get_by_label('源工作表',exact=True).fill('2');assert page.evaluate('cfg.tasks[0].sheet')==1
 first.get_by_label('源工作表',exact=True).fill('0');first.get_by_label('源工作表',exact=True).press('Tab');assert first.get_by_label('源工作表',exact=True).input_value()=='2';assert page.evaluate('cfg.tasks[0].sheet')==1
 first.get_by_label('源工作表',exact=True).fill('1');assert page.evaluate('cfg.tasks[0].sheet')==0
 second=page.locator('#tasksView .task').nth(1);assert second.get_by_label('目标工作表',exact=True).input_value()=='2'
 page.evaluate("document.getElementById('notice').hidden=true");first.locator('.pathField').first.get_by_role('button',name='浏览').click();d=page.locator('dialog[open]');d.get_by_role('button',name='根目录').click();d.get_by_role('button',name='测 速 文件夹').click();d.get_by_role('button',name='测速结果.csv CSV 文件').click();d.get_by_role('button',name='选择文件',exact=True).click();assert page.evaluate('cfg.tasks[0].source')=='/测 速/测速结果.csv';assert requests[-1]['role']=='source'
 first.locator('.pathField').nth(1).get_by_role('button',name='浏览').click();d=page.locator('dialog[open]');d.get_by_label('搜索当前目录').fill('ip');assert d.locator('.fileManagerEntry').count()==1;d.get_by_label('搜索当前目录').fill('');d.get_by_role('button',name='ip.txt TXT 文件').click();d.get_by_role('button',name='选择文件',exact=True).click();assert page.evaluate('cfg.tasks[0].target')=='ip.txt';assert requests[-1]['role']=='target' and requests[-1]['kind']=='github'
 second.locator('.pathField').nth(1).get_by_role('button',name='浏览').click();d=page.locator('dialog[open]');d.get_by_role('button',name='history.xlsx XLSX 文件').click();d.get_by_role('button',name='选择文件',exact=True).click();assert requests[-1]['kind']=='local_table' and requests[-1]['role']=='target';first.locator('.separatorField').first.get_by_role('button',name='用法 / 示例').click();page.locator('dialog[open]').get_by_role('button',name='Tab 制表符',exact=False).click();assert page.evaluate('cfg.tasks[0].csv_delimiter')=='\t';assert first.get_by_label('CSV 分隔符',exact=True).input_value()=='\\t'
 first.locator('.separatorField').nth(1).get_by_role('button',name='用法 / 示例').click();page.locator('dialog[open]').get_by_role('button',name='竖线（带空格）',exact=False).click();assert page.evaluate('cfg.tasks[0].field_separator')==' | '
 page.locator('[data-view=dnsView]').click();dns=page.locator('#dnsTasks .task').first;assert dns.get_by_label('工作表',exact=True).input_value()=='1';dns.locator('.pathField').get_by_role('button',name='浏览').click();d=page.locator('dialog[open]');d.get_by_role('button',name='取消',exact=True).click();assert page.evaluate('cfg.dns_tasks[0].source')=='history.xlsx';assert requests[-1]['kind']=='local_table';dns.locator('.countryField').get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog[open]');d.get_by_role('button',name='＋ 添加国家').click();d.get_by_label('国家 3',exact=True).fill('新加坡');d.get_by_role('button',name='读取表格国家').click();d.get_by_label('中国香港',exact=True).check();d.get_by_label('美国',exact=True).check();d.get_by_label('德国',exact=True).check();d.get_by_role('button',name='确定',exact=True).click();assert page.evaluate('cfg.dns_tasks[0].countries')=='韩国,日本,新加坡,中国香港,美国,德国';assert '等' in dns.locator('.countryField option[value=specified]').inner_text()
 dns.locator('.countryField').get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog[open]');d.get_by_label('国家 1',exact=True).fill('取消变更');d.get_by_role('button',name='取消',exact=True).click();assert page.evaluate('cfg.dns_tasks[0].countries').startswith('韩国')
 page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');account=panel.locator('.dnsAccountBox');account.locator('.heading button').click();assert account.locator('.dnsAccountBody').is_hidden();assert page.evaluate('cfg.ui_settings_collapsed.cloudflare_account_default') is True
 # domain independent, outer hide preserves inner state
 zones=panel.locator('.dnsManagedBody');assert zones.is_visible();panel.locator('.settingsToggle').click();assert zones.is_hidden();panel.locator('.settingsToggle').click();assert zones.is_visible() and account.locator('.dnsAccountBody').is_hidden();page.screenshot(path='/mnt/data/ip-sync-v1.8.12-settings.png')
 page.set_viewport_size({'width':390,'height':844});page.locator('[data-view=dnsView]').click();dns.locator('.countryField').get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog[open]');rect=d.bounding_box();assert rect['x']>=0 and rect['x']+rect['width']<=390;d.get_by_role('button',name='取消',exact=True).click()
 assert not errors,errors
 print('PASS: browser sheet indices, source & target browser, separator presets, country read/manual/cancel, fold independence, mobile bounds; no JS errors')
 b.close()
