from pathlib import Path
from playwright.sync_api import sync_playwright
from urllib.parse import unquote
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import quality_summary as qs
from test_v1828 import workbook, LAYOUT
import yaml, re, os, copy
root=Path(__file__).resolve().parents[1];static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']={'zones':[{'id':'a'*32,'name':'example.com'}],'record_filter':{'mode':'selected','groups':[{'label':'测试组','enabled':True,'keywords':['zdx'],'names':[]}]}};cfg['github'].update(owner='example',repo='ip-config');cfg['cloudflare']['link_naming']={'mappings':[{'keyword':k,'label':v} for k,v in [('hk','香港'),('jp','日本'),('kr','韩国'),('sg','新加坡'),('us','美国'),('zdx','电信优选'),('zlt','联通优选'),('zyd','移动优选')]], 'parts':[{'type':'text','text':'电信优选'},{'type':'number','start':1,'direction':1},{'type':'text','text':'|美国|TCP|'},{'type':'label'},{'type':'text','text':'|8443'}]}
rows=[{'name':n,'type':t} for n,t in [('zdxsg.example.com','A'),('zlthk.example.com','A'),('zltjp.example.com','A'),('zydsg.example.com','A'),('ZDXSG.example.com.','AAAA'),('zdxjp.example.com','A'),('zdxkr.example.com','A'),('zdxhk.example.com','A'),('zdxus.example.com','A')]]
errors=[];calls=[];requests=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1100});page.set_default_timeout(8000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 def route(path,body):
  requests.append(path)
  if path=='/api/config':
   if body is not None:cfg.clear();cfg.update(copy.deepcopy(body['config']));calls.append(body)
   return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
  if path=='/api/credentials':return {'credentials':{}}
  if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
  if path=='/api/logs':return {'text':''}
  if path=='/api/dns/records':return {'records':rows,'errors':[]}
  if path=='/api/quality-summary':
   if body and body.get('action')=='link_table':return qs.link_table_rows(workbook(),0,LAYOUT)
   return {'sources':[{'id':'sample','name':'电信汇总','target':'test.xlsx','kind':'local_table','sheet':0}],'last_source':'sample','snapshots':{}}
  return {}
 page.expose_function('mockApi',route);html=(static/'index.html').read_text();html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>({ok:true,json:async()=>await window.mockApi(path,opt?.body?JSON.parse(opt.body):null)})");page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg !== "undefined" && !!cfg');page.locator('[data-view=settings]').click();link=page.locator('.dnsLinkPanel');link.get_by_role('button',name='展开 ▾',exact=True).click();link.get_by_role('button',name='读取分组记录').click();page.wait_for_function("document.querySelectorAll('.linkPreviewTable tbody tr').length===8");link.get_by_label('原始链接模板').fill('vless://dummy@old.example.com:8443?security=tls&sni=old.example.com#test');
 link.get_by_role('button',name='设置命名规则').click();d=page.get_by_role('dialog',name='命名规则');d.get_by_role('button',name='创建命名分组',exact=True).click();d.get_by_role('button',name='确定',exact=True).click()
 link.get_by_role('button',name='生成链接').click();old=link.get_by_label('生成结果（一行一条）').input_value();assert len(old.splitlines())==8
 count=requests.count('/api/dns/records');link.get_by_role('button',name='按照 IP 拆分').click();d=page.get_by_role('dialog',name='按照 IP 拆分');d.get_by_label('IP 列表').fill('192.0.2.10\n198.51.100.20\n2001:db8::1\n192.0.2.10\n2001:0db8:0:0:0:0:0:1\n999.1.1.1');assert d.get_by_role('button',name='确认拆分').is_disabled();assert '999.1.1.1' in d.locator('.errorText').inner_text();d.get_by_role('button',name='取消',exact=True).click();assert link.get_by_label('生成结果（一行一条）').input_value()==old
 link.get_by_role('button',name='按照 IP 拆分').click();d=page.get_by_role('dialog',name='按照 IP 拆分');d.get_by_label('IP 列表').fill('192.0.2.10\n198.51.100.20\n2001:db8::1\n192.0.2.10\n2001:0db8:0:0:0:0:0:1');d.get_by_label('命名分组').select_option(label='联通优选');d.get_by_label('地区',exact=True).select_option(label='香港');assert '联通优选1|美国|TCP|香港|8443' in d.locator('.linkModalLive').inner_text();assert d.locator('.linkIpCounts').inner_text().split()==['有效','3','重复','2','无效','0'];page.set_viewport_size({'width':390,'height':844});assert d.locator('.linkModalScroll').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');d.get_by_role('button',name='确认拆分').click();out=link.get_by_label('生成结果（一行一条）').input_value().splitlines();assert len(out)==3;assert [unquote(x.split('#')[1]) for x in out]==[f'联通优选{i}|美国|TCP|香港|8443' for i in range(1,4)];assert '@192.0.2.10:8443?security=tls&sni=old.example.com#' in out[0];assert '@198.51.100.20:8443?' in out[1];assert '@[2001:db8::1]:8443?' in out[2];assert requests.count('/api/dns/records')==count
 page.set_viewport_size({'width':1440,'height':1100});link.get_by_label('原始链接模板').fill('vless://dummy@old.example.com:443?security=tls#test');assert not link.get_by_label('生成结果（一行一条）').input_value();link.get_by_role('button',name='生成链接').click();assert '@[2001:db8::1]:443?' in link.get_by_label('生成结果（一行一条）').input_value()
 page.locator('#save').click();page.wait_for_function('!saving && !dirty');assert '192.0.2.10' not in str(calls) and 'vless://' not in str(calls)
 # Minute roundtrip and persistent integer seconds.
 assert page.evaluate("minuteValue(1200)")==20 and page.evaluate("minuteSeconds(minuteValue(10))")==10
 assert page.get_by_label('监控间隔（分钟）',exact=True).input_value()=='1'
 page.get_by_label('监控间隔（分钟）',exact=True).fill('20');assert page.evaluate('cfg.monitor.interval')==1200
 page.locator('#settings').get_by_label('重试间隔（分钟）',exact=True).fill('0.5');assert page.evaluate('cfg.monitor.retry_interval')==30
 # Table picker nested modal, real XLSX fixture parsed by actual backend.
 link.get_by_role('button',name='按照 IP 拆分').click();d=page.get_by_role('dialog',name='按照 IP 拆分');d.get_by_label('IP 列表').fill('192.0.2.99');d.get_by_role('button',name='读取表格并筛选 IP').click();t=page.get_by_role('dialog',name='读取表格并筛选 IP');t.get_by_label('表格来源').locator('option',has_text='电信汇总').wait_for(state='attached');t.get_by_role('button',name='读取表格',exact=True).click();t.get_by_label('国家 / 地区',exact=True).select_option(label='德国');t.get_by_label('日期范围').select_option('1');t.get_by_label('最低平均速度（MB/s）').fill('10');assert t.locator('.linkTableList tbody tr').count()==1
 page.screenshot(path='/mnt/data/ip-sync-v1.8.30-table.png');page.set_viewport_size({'width':390,'height':844});assert t.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth+1');page.screenshot(path='/mnt/data/ip-sync-v1.8.30-mobile.png');t.get_by_role('button',name='导入 1 个 IP').click();assert d.get_by_label('IP 列表').input_value()=='1.1.1.1';d.get_by_role('button',name='取消',exact=True).click();page.set_viewport_size({'width':1440,'height':1100})
 # DNS mode still reads and groups actual DNS names after IP mode.
 link.get_by_label('原始链接模板').fill('vless://dummy@old.example.com:8443#test')
 link.get_by_role('button',name='读取分组记录').click();page.wait_for_function("document.querySelectorAll('.linkPreviewTable tbody tr').length===8");link.get_by_role('button',name='生成链接').click();assert len(link.get_by_label('生成结果（一行一条）').input_value().splitlines())==8
 # No template: confirm imports list and generation can follow later.
 link.get_by_label('原始链接模板').fill('');link.get_by_role('button',name='按照 IP 拆分').click();d=page.get_by_role('dialog',name='按照 IP 拆分');d.get_by_label('IP 列表').fill('203.0.113.3，203.0.113.4;[2001:db8::2]');d.get_by_label('命名分组').select_option(label='单一规则');d.get_by_role('button',name='确认拆分').click();assert not link.get_by_label('生成结果（一行一条）').input_value();link.get_by_label('原始链接模板').fill('vless://dummy@old.example.com:8443#test');link.get_by_role('button',name='生成链接').click();assert len(link.get_by_label('生成结果（一行一条）').input_value().splitlines())==3
 assert page.evaluate("()=>{const x=parsePastedLinkIps('01.2.3.4 1.2.3.4:80 example.com [1.2.3.4] ::ffff:192.0.2.1');return x.invalid.length===4&&x.valid.length===1}")
 assert not errors,errors;print('PASS: IP validation, canonical deduplication, IPv6 authority, group labels, cancel, local-only processing, DNS switch, no-template import, mobile');b.close()
