from pathlib import Path
from playwright.sync_api import sync_playwright
import copy,re,yaml,sys
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'));static=root/'app/static'
import quality_summary as qs
from test_v1828 import workbook, LAYOUT
cfg=yaml.safe_load((root/'config.yaml').read_text());raw=workbook();errors=[]
summary={'sources':[{'id':'a','name':'电信优选汇总','target':'优质IP保留电信.xlsx','kind':'local_table','sheet':0,'table_layout':None}],'last_source':'a','snapshots':{}}
def mock(path,obj):
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
    if path=='/api/logs':return {'text':''}
    if path=='/api/quality-summary':
        if obj:
            if obj.get('action')=='table_sample':return qs.table_sample(raw,obj['sheet'],obj['header_row'],obj['start_row'])
            if obj.get('action')=='table_layout':summary['sources'][0]['table_layout']=qs.check_table_layout(raw,obj['layout']) if obj['layout'] else None;summary['snapshots']={}
            elif 'days' in obj:
                s=qs.summarize(raw,0,obj['days'],details=True,layout=summary['sources'][0]['table_layout']);s['updated']='2026-11-27T10:45:00+08:00';summary['snapshots']['a']=s
        return copy.deepcopy(summary)
    return {}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1050});page.set_default_timeout(10000);page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('mockApi',mock)
    html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
    page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('#qualityStatusTab').click();page.locator('#qualityLayout').click();d=page.locator('dialog[open]');d.get_by_label('工作表',exact=True).locator('option').nth(1).wait_for(state='attached');d.get_by_label('工作表',exact=True).select_option(label='新模板');d.get_by_label('表头行',exact=True).fill('2');d.get_by_label('数据起始行',exact=True).fill('4');d.get_by_role('button',name='读取样本',exact=True).click();d.get_by_label('IP 地址列',exact=True).locator('option',has_text='C · 地址').wait_for(state='attached')
    for label,col in [('日期列','D'),('IP 地址列','C'),('国家 / 地区列','A'),('延迟列','E'),('平均速度列','B')]:d.get_by_label(label,exact=True).select_option(col)
    d.locator('.qualityMappingPreview').get_by_text('77.93',exact=True).wait_for();assert d.locator('.qualityMappingPreview').get_by_text('18.35MB/S',exact=True).count()==1;assert d.locator('.qualityMappingPreview').get_by_text('德国',exact=True).count()==2
    page.screenshot(path='/mnt/data/ip-sync-v1.8.28-table-fields.png');page.set_viewport_size({'width':390,'height':844});assert d.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.28-mobile.png');d.get_by_role('button',name='保存字段设置').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert summary['sources'][0]['table_layout']==LAYOUT
    page.locator('[data-days="1"]').click();page.wait_for_selector('.qualityRow');assert page.locator('.qualityRow').count()==3;page.locator('#qualityLayout').click();d=page.locator('dialog[open]');d.get_by_label('IP 地址列',exact=True).wait_for();assert d.get_by_label('IP 地址列',exact=True).input_value()=='C';assert d.get_by_label('数据起始行',exact=True).input_value()=='4';assert not errors,errors;b.close();print('PASS: workbook selection, row numbers, custom mapping, cleaned preview, mobile bounds, persistence and statistics')
