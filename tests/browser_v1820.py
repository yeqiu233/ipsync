from pathlib import Path
from playwright.sync_api import sync_playwright
import yaml,re,copy,os
root=Path(__file__).resolve().parents[1];static=root/'app/static'
cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['tasks'][0]['name']='优质IP保留电信.xlsx';cfg['tasks'][0]['sync_type']='local_table';cfg['tasks'][0]['target']='优质IP保留电信.xlsx'
state={'sources':[{'id':'ct','name':'优质IP保留电信.xlsx','target':'优质IP保留电信.xlsx','kind':'local_table','sheet':0}],'last_source':None,'snapshots':{}}
calls=[];errors=[];failure=False

def mock(path,body):
    global failure
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
    if path=='/api/logs':return {'text':''}
    if path=='/api/quality-summary':
        if body is not None:
            calls.append(body)
            if failure:return {'error':'模拟读取失败'}
            state['last_source']='ct';state['snapshots']['ct']={'days':body['days'],'total':42,'country_count':6,'unknown':0,'bad_dates':0,'bad_ips':0,'from':'2026-11-20','to':'2026-11-26','updated':'2026-11-26T23:55:00+08:00','sheet_name':'IP汇总','country_column':'J','countries':[{'name':n,'count':v} for n,v in [('新加坡',15),('日本',9),('韩国',7),('美国',5),('中国香港',4),('德国',2)]]}
        return copy.deepcopy(state)
    return {}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1100});page.set_default_timeout(8000);page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('mockApi',mock)
    html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
    page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('#qualityStatusTab').click();page.wait_for_function('!document.querySelector("#qualityDays button").disabled');assert not calls
    page.locator('[data-days="7"]').click();page.wait_for_selector('.qualityRow');assert len(calls)==1;assert page.locator('.qualityMetric').first.inner_text().find('42')>=0;assert page.locator('.qualityRow').count()==6
    page.locator('#dnsStatusTab').click();assert page.locator('#manageStatus').get_attribute('data-go')=='dnsView';page.locator('#syncStatusTab').click();assert page.locator('#manageStatus').get_attribute('data-go')=='tasksView';page.locator('#qualityStatusTab').click();page.wait_for_function('!document.querySelector("#qualityDays button").disabled');assert len(calls)==1
    if page.locator('#flowToggle').get_attribute('aria-expanded')=='true':page.locator('#flowToggle').click()
    page.locator('#statusPanel').screenshot(path='/mnt/data/ip-sync-v1.8.20-overview.png');page.set_viewport_size({'width':390,'height':844});page.locator('#statusPanel').scroll_into_view_if_needed();page.screenshot(path='/mnt/data/ip-sync-v1.8.20-mobile.png');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert page.locator('.qualityRow').count()==6
    failure=True;page.locator('[data-days="3"]').click();page.wait_for_selector('#qualityError:visible');assert page.locator('[data-days="7"]').get_attribute('aria-pressed')=='true';assert page.locator('.qualityRow').count()==6;assert not errors,errors;print('PASS: tabs, manual reads, cached results, failed read retention, mobile layout');b.close()
