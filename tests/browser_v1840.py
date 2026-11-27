from pathlib import Path
from playwright.sync_api import sync_playwright
import re,yaml,sys,os
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'));static=root/'app/static'
from test_v1836 import IPGroups,Z1,Z2,Z3,OLD,NEW,Fake
from unittest.mock import patch
from test_v1840 import fake_post
post_patch=patch.object(Fake,'batch',fake_post);post_patch.start()
case=IPGroups();case.setUp();case.create();cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']['zones']=[{'id':Z1,'name':'example.com'}];cfg['profiles']={'cloudflare':{'second':{'label':'副账号','zones':[]}}};errors=[]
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
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(6000);page.on('pageerror',lambda e:errors.append(str(e)));native=[];page.on('dialog',lambda d:(native.append(d.type),d.dismiss()));page.expose_function('mockApi',mock)
        html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
        page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');toggle=panel.locator('.settingsToggle');
        if toggle.get_attribute('aria-expanded')!='true':toggle.click()
        panel.get_by_role('button',name='IP 批量管理',exact=True).click()
        d=page.locator('dialog.ipGroupDialog');decision=page.locator('dialog.decisionDialog')
        def accept():
            decision.locator('.decisionOK').click()
            decision.wait_for(state='detached')
        d.get_by_role('button',name='＋ 添加新记录').wait_for()
        editor=page.locator('dialog.ipgRecordDialog')
        d.get_by_role('button',name='单独编辑').first.click()
        editor.get_by_label('记录值（IP）').wait_for()
        assert editor.get_by_label('记录值（IP）').input_value()==OLD
        editor.get_by_label('记录值（IP）').fill(NEW)
        editor.get_by_label('注释',exact=True).fill('单条备注')
        editor.locator('.dnsSwitchTrack').click();assert editor.get_by_role('switch',name='代理状态').is_checked()
        page.screenshot(path='/mnt/data/ip-sync-v1.8.40-edit.png')
        editor.get_by_role('button',name='保存修改').click();accept()
        d.get_by_text('已保存并核实单条 DNS 记录。').wait_for()
        assert Fake.rows[Z1][0]['content']==NEW and Fake.rows[Z1][0]['comment']=='单条备注'
        assert Fake.rows[Z3][0]['content']==OLD
        d.get_by_role('button',name='＋ 添加新记录').click()
        editor.get_by_label('Cloudflare 账户').select_option('second')
        editor.get_by_label('主域名',exact=True).locator('option',has_text='example.org').wait_for(state='attached')
        editor.get_by_label('主域名',exact=True).select_option(Z3)
        editor.get_by_label('记录名称',exact=False).fill('new')
        assert editor.get_by_label('记录值（IP）').input_value()==OLD
        editor.get_by_label('注释',exact=True).fill('跨账号新增')
        page.screenshot(path='/mnt/data/ip-sync-v1.8.40-add.png')
        page.set_viewport_size({'width':390,'height':844});assert editor.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.40-mobile.png')
        page.set_viewport_size({'width':1440,'height':950})
        editor.get_by_role('button',name='创建并绑定').click();decision.get_by_role('button',name='取消').click();decision.wait_for(state='detached');assert len(Fake.writes)==1
        editor.get_by_role('button',name='创建并绑定').click();accept()
        d.get_by_text('已创建 DNS 记录并绑定到当前分组。').wait_for()
        assert d.get_by_text('new.example.org',exact=True).is_visible()
        assert Fake.rows[Z3][-1]['comment']=='跨账号新增' and len(Fake.writes)==2
        assert case.call('list')['groups'][0]['count']==5
        assert not native and not errors,(native,errors)
        b.close();print('PASS: single edit, new IP, comment, proxy, cross-account zone loading, create-and-bind, cancel, mobile bounds')
finally:case.doCleanups();post_patch.stop()
