from pathlib import Path
from playwright.sync_api import sync_playwright
import re,yaml,sys,os
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'));static=root/'app/static'
from test_v1836 import IPGroups,Z1,Z2,Z3,OLD,NEW,Fake
from unittest.mock import patch
case=IPGroups();case.setUp();cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']['zones']=[{'id':Z1,'name':'example.com'}];cfg['profiles']={'cloudflare':{'second':{'label':'副账号','zones':[]}}};errors=[]
def mock(path,obj):
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
    if path=='/api/logs':return {'text':''}
    if path=='/api/dns/ip-groups':
        try:return case.call(**obj)
        except Exception as e:return {'error':str(e)}
    return {}
try:
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(6000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.expose_function('mockApi',mock)
        html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
        page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');toggle=panel.locator('.settingsToggle');
        if toggle.get_attribute('aria-expanded')!='true':toggle.click()
        panel.get_by_role('button',name='IP 批量管理',exact=True).click();d=page.locator('dialog.ipGroupDialog');d.get_by_role('button',name='读取主域名').click();d.get_by_label('example.com',exact=False).first.check();d.get_by_label('example.net',exact=False).first.check();d.get_by_label('Cloudflare 账户').select_option('second');d.get_by_role('button',name='读取主域名').click();d.get_by_label('example.org',exact=False).first.check();d.get_by_label('当前 VPS IP').fill(OLD);d.get_by_role('button',name='查询绑定此 IP 的记录').click();d.get_by_label('分组名称',exact=True).fill('韩国 VPS · 主节点');assert d.locator('tbody tr').count()==4;assert d.locator('.ipgChip').count()==3;page.screenshot(path='/mnt/data/ip-sync-v1.8.36-search.png');d.get_by_role('button',name='绑定并创建分组').click();d.get_by_role('button',name='应用选中记录').wait_for();assert len(Fake.writes)==0;page.screenshot(path='/mnt/data/ip-sync-v1.8.36-group.png');d.get_by_label('修改 IP',exact=True).check();d.get_by_label('目标 IP',exact=True).fill(NEW);d.get_by_role('button',name='应用选中记录').click();d.get_by_text('已核实成功 4 / 4 条').wait_for();assert len(Fake.writes)==3;d.get_by_role('button',name='单独编辑').first.click();d.get_by_label('修改注释',exact=True).check();d.get_by_label('目标注释').fill('新备注');d.get_by_role('button',name='应用选中记录').click();d.get_by_text('已核实成功 1 / 1 条').wait_for();assert len(Fake.writes)==4;page.set_viewport_size({'width':390,'height':844});assert d.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.36-mobile.png');assert not errors,errors;b.close();print('PASS: multi-account scope selection, lookup, group binding, batch IP, single comment, mobile bounds')
finally:case.doCleanups()
