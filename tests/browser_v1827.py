from pathlib import Path
from playwright.sync_api import sync_playwright
import copy,re,yaml,sys,os
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'));static=root/'app/static'
import quality_summary as qs
cfg=yaml.safe_load((root/'config.yaml').read_text())
raw=('104.18.36.53 #新加坡| 延迟77.93| 8 速度67MB/S\n1.1.1.1 #德国| 延迟195.24| 8 速度18.35MB/S\n2.2.2.2 #德国 延迟83.21| 8 速度50MB/S\n').encode()
summary={'sources':[{'id':'b','name':'优选 IP 文本','target':'ip.txt','kind':'github','sheet':0,'layout':None}],'last_source':'b','snapshots':{}};requests=[];errors=[]
def mock(path,obj):
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
    if path=='/api/logs':return {'text':''}
    if path=='/api/quality-summary':
        if obj:
            requests.append(obj)
            if obj.get('action')=='sample':return qs.text_sample(raw,obj.get('separator',' '))
            if obj.get('action')=='rule_preview':return qs.rule_preview(obj['lines'],obj['rule'])
            if obj.get('action')=='layout':summary['sources'][0]['layout']=qs.validate_layout(obj['layout'])
            elif obj.get('action')=='detail':return {'rows':qs.summarize_text(raw,summary['sources'][0]['layout'])['detail_rows'][obj['country']],'delete_count':2,'version':'v','updated':'2026-11-27T10:45:00+08:00'}
            elif 'days' in obj:
                s=qs.summarize_text(raw,summary['sources'][0]['layout']);s['updated']='2026-11-27T10:45:00+08:00';summary['snapshots']['b']=s
        return copy.deepcopy(summary)
    return {}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':1000},timezone_id='Asia/Shanghai');page.set_default_timeout(10000);page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('mockApi',mock)
    html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
    page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('#qualityStatusTab').click();page.locator('#qualityLayout').click();d=page.locator('dialog[open]');d.locator('.qualityFieldTable').wait_for();
    # Pointer-based reorder of original field five before original field two.
    h=d.get_by_label('排序 原第 5 项'); a=h.bounding_box(); target=d.get_by_label('排序 原第 2 项').bounding_box();page.mouse.move(a['x']+a['width']/2,a['y']+a['height']/2);page.mouse.down();page.mouse.move(target['x']+target['width']/2,target['y']+3,steps=15);page.mouse.up();
    assert d.locator('.qualityFieldTable tbody tr').nth(1).locator('select').get_attribute('aria-label')=='第 5 项用途'
    assert d.locator('.qualityMappingPreview th').nth(1).inner_text()=='平均速度'
    page.screenshot(path='/mnt/data/ip-sync-v1.8.27-fields.png');d.get_by_role('button',name='保存字段设置').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert summary['sources'][0]['layout']['field_order']==[5,2,3,4]
    page.locator('#qualityLayout').click();d=page.locator('dialog[open]');d.locator('.qualityFieldTable').wait_for();assert d.locator('.qualityFieldTable tbody tr').nth(1).locator('select').get_attribute('aria-label')=='第 5 项用途'
    # Switch to a manual rule, copy sample, insert token by replacing selected text.
    d.get_by_label('提取方式').select_option('template');d.get_by_role('button',name='复制当前样本到模板').click();rule=d.get_by_label('手动提取模板');assert rule.input_value().startswith('104.18.36.53');rule.evaluate('(e)=>e.setSelectionRange(0,12)');d.get_by_role('button',name='+ IP',exact=True).click();assert rule.input_value().startswith('{ip}')
    rule.fill('{ip} #{country}| 延迟{latency}| {ignore} 速度{speed}');d.get_by_role('button',name='验证规则').click();d.locator('.qualityMappingPreview').get_by_text('67MB/S',exact=True).wait_for();assert '195.24' in d.locator('.qualityMappingPreview').inner_text();assert d.get_by_role('button',name='保存字段设置').is_enabled();
    d.get_by_label('排序 平均速度').focus();d.get_by_label('排序 平均速度').press('ArrowUp');assert d.locator('.qualityMappingPreview th').nth(2).inner_text()=='平均速度';
    d.locator('.qualityDialogBody').evaluate('(e)=>e.scrollTop=0');page.screenshot(path='/mnt/data/ip-sync-v1.8.27-rule.png');page.set_viewport_size({'width':390,'height':844});assert d.evaluate('(d)=>d.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.27-mobile.png');
    d.get_by_role('button',name='保存字段设置').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert summary['sources'][0]['layout']['mode']=='template';assert summary['sources'][0]['layout']['order']==['country','speed','latency'];page.locator('[data-days="all"]').click();page.wait_for_selector('.qualityRow');assert page.locator('.qualityRow').count()==2;
    page.locator('#qualityLayout').click();d=page.locator('dialog[open]');d.locator('.qualityMappingPreview').get_by_text('67MB/S',exact=True).wait_for();assert d.get_by_label('提取方式').input_value()=='template';assert d.locator('.qualityMappingPreview th').nth(2).inner_text()=='平均速度';assert not errors,errors;print('PASS: pointer drag, source position unchanged, persistence, manual sample editing, shared preview, keyboard reorder, mobile and statistics');b.close()
