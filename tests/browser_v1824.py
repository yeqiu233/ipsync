from pathlib import Path
from playwright.sync_api import sync_playwright
import copy,re,yaml,os,sys
root=Path(__file__).resolve().parents[1];static=root/'app/static';sys.path.insert(0,str(root/'app'))
import quality_summary as qs
cfg=yaml.safe_load((root/'config.yaml').read_text())
status={'tasks':{'任务甲':{'state':'synced','sync_type':'local_table','total_ips':42},'任务乙':{'state':'waiting','sync_type':'github'}},'dns_tasks':{'DNS甲':{'state':'synced','total':5},'DNS乙':{'state':'waiting'}},'running':False}
summary={'sources':[{'id':'a','name':'优质IP保留电信.xlsx','target':'优质IP保留电信.xlsx','kind':'local_table','sheet':0},{'id':'b','name':'电信优选 TXT','target':'ip.txt','kind':'github','sheet':0,'layout':None}],'last_source':'a','snapshots':{'a':{'days':7,'total':20,'country_count':5,'unknown':0,'bad_dates':0,'bad_ips':0,'from':'2026-11-21','to':'2026-11-27','updated':'2026-11-27T10:45:00+08:00','sheet_name':'Sheet','country_column':'J','countries':[{'name':n,'count':v} for n,v in [('新加坡',2),('日本',10),('美国',6),('中国香港',1),('韩国',1)]]}}}
records=[];requests=[];errors=[]
def mock(path,obj):
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return copy.deepcopy(status)
    if path=='/api/logs':return {'text':''}
    if path=='/api/history':return {'records':records,'page':1,'pages':1,'total':0}
    if path=='/api/quality-summary':
        if obj:
            requests.append(obj)
            if obj.get('action')=='detail':return {'rows':[{'ip':'172.64.155.66','latency':'82.15','speed':'86.4'},{'ip':'172.64.157.88','latency':'85.27','speed':'83.84'}],'delete_count':2,'version':'v','updated':'2026-11-27T10:45:00+08:00'}
            if obj.get('action')=='delete':
                summary['snapshots']['a']['countries'].pop(0);summary['snapshots']['a']['total']=18;return {**copy.deepcopy(summary),'removed':2}
            if obj.get('action')=='add_source':
                summary['sources'].append({'id':'c','name':obj['name'],'target':obj['target'],'kind':obj['kind'],'sheet':0,'manual':True});summary['last_source']='c'
            if obj.get('action')=='layout':summary['sources'][1]['layout']=obj['layout']
            if obj.get('action')=='sample':return qs.text_sample('1.1.1.1 #32ms 韩国 18.35MB/S'.encode(),obj.get('separator',' '))
        return copy.deepcopy(summary)
    if path=='/api/files/browse':return {'path':'','entries':[{'path':'测试.xlsx','name':'测试.xlsx','directory':False}]}
    return {}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000},timezone_id='Asia/Shanghai');page.set_default_timeout(7000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.expose_function('mockApi',mock)
    html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
    page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.wait_for_selector('#statusList .stateRow');page.locator('#statusList .stateRow').first.get_by_role('button',name='历史记录').click();page.wait_for_selector('#historyPanel:visible');assert page.evaluate("document.querySelector('#historyPanel').previousElementSibling.dataset.historyName")=='任务甲';status['tasks']['任务甲']['total_ips']=43;page.evaluate('refresh()');assert page.evaluate("document.querySelector('#historyPanel').previousElementSibling.dataset.historyName")=='任务甲';page.locator('#statusList .stateRow').nth(1).get_by_role('button',name='历史记录').click();assert page.evaluate("document.querySelector('#historyPanel').previousElementSibling.dataset.historyName")=='任务乙';page.locator('#dnsStatusTab').click();page.locator('#dnsStatusList .stateRow').first.get_by_role('button',name='历史记录').click();assert page.evaluate("document.querySelector('#historyPanel').previousElementSibling.dataset.historyName")=='DNS甲';page.locator('#statusPanel').screenshot(path='/tmp/ip-sync-v1.8.24-regression-history.png')
    page.locator('#qualityStatusTab').click();page.wait_for_selector('.qualityRow');page.locator('#statusPanel').screenshot(path='/tmp/ip-sync-v1.8.24-regression-overview.png');page.locator('.qualityRow').first.get_by_role('button',name='查看',exact=True).click();page.wait_for_selector('.qualityDetailTable');assert page.locator('.qualityDetailTable tbody tr').count()==2;page.screenshot(path='/tmp/ip-sync-v1.8.24-regression-detail.png');page.set_viewport_size({'width':390,'height':844});assert page.locator('dialog[open]').evaluate('(d)=>d.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/tmp/ip-sync-v1.8.24-regression-mobile.png');page.get_by_role('button',name='删除该国家数据').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert len(page.locator('.qualityRow').all())==4;assert requests[-1]['action']=='delete'
    page.locator('#qualityAddSource').click();d=page.locator('dialog[open]');d.get_by_role('textbox',name='来源名称（可选）').fill('手动文件');d.get_by_role('button',name='浏览').click();browser=page.locator('dialog[open]').last;browser.get_by_role('button',name='测试.xlsx XLSX 文件').click();browser.get_by_role('button',name='选择文件').click();d=page.locator('dialog[open]');assert d.get_by_role('textbox',name='文件路径').input_value()=='测试.xlsx';d.get_by_role('button',name='添加来源').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert page.locator('#qualitySource').input_value()=='c'
    page.locator('#qualitySource').select_option('b');page.locator('#qualityLayout').click();d=page.locator('dialog[open]');d.get_by_role('button',name='读取样本').click();page.wait_for_function('document.querySelector(".qualitySample").textContent.includes("1.1.1.1")');d.get_by_role('button',name='保存字段设置').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert page.locator('[data-days="all"]').is_visible();assert not page.locator('[data-days="1"]').is_visible();assert not errors,errors;print('PASS: inline history both groups after refresh, country dialog/delete, manual file browsing, TXT layout, 390px mobile');b.close()
