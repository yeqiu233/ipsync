"""Compact searchable IP group sidebar; mock Cloudflare with real group storage."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import re, yaml, sys, os
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'));static=root/'app/static'
from test_v1836 import IPGroups,Z1,Fake,rec
case=IPGroups();case.setUp();cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']['zones']=[{'id':Z1,'name':'example.com'}];cfg['profiles']={'cloudflare':{'second':{'label':'副账号','zones':[]}}};errors=[];calls=[]
for i in range(1,31):
    address=f'198.51.100.{i}'
    Fake.rows[Z1].append(rec(100+i,f'vps{i}.example.com',address))
    found=case.search(ip=address,scopes=[{'profile_id':'default','zone_id':Z1}])
    name=('韩国 VPS ' if i<=10 else '新加坡 VPS ' if i<=20 else '日本 VPS ')+str(i)
    case.call('create',name=name,ip=address,rows=found['rows'])
original=[g['id'] for g in case.call('list')['groups']]
def mock(path,obj):
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
    if path=='/api/logs':return {'text':''}
    if path=='/api/dns/ip-groups':
        calls.append(obj['action'])
        try:return case.call(**obj)
        except Exception as e:return {'error':str(e)}
    return {}
try:
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(6000);page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('mockApi',mock)
        html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
        page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');toggle=panel.locator('.settingsToggle');
        if toggle.get_attribute('aria-expanded')!='true':toggle.click()
        panel.get_by_role('button',name='IP 批量管理',exact=True).click()
        d=page.locator('dialog.ipGroupDialog');search=d.get_by_role('searchbox',name='搜索 IP 分组');search.wait_for();d.get_by_text('已加载 IP 分组。').wait_for()
        lst=d.locator('.ipgList');assert lst.locator('.ipgGroupRow').count()==30
        assert lst.evaluate('(e)=>e.scrollHeight>e.clientHeight && e.clientHeight<=520')
        assert lst.locator('.ipgGroupRow').first.evaluate('(e)=>e.getBoundingClientRect().height<=48')
        before=search.bounding_box()['y'];lst.evaluate('(e)=>e.scrollTop=e.scrollHeight');assert search.bounding_box()['y']==before
        lst.evaluate('(e)=>e.scrollTop=0');page.screenshot(path='/mnt/data/ip-sync-v1.8.39-groups.png')
        nc=len(calls);search.fill('韩国');assert lst.locator('.ipgGroupRow').count()==10
        assert d.locator('.ipgSideTitle .pill').inner_text()=='10/30';assert d.get_by_role('button',name='名称 ↑').is_disabled();assert lst.locator('.ipgDrag').first.get_attribute('draggable')=='false'
        search.fill('vPs 198.51.100.2');assert lst.locator('.ipgGroupRow').count()==11
        search.fill('198.51.100.29');assert lst.locator('.ipgGroup strong').all_text_contents()==['日本 VPS 29']
        assert len(calls)==nc
        lst.locator('.ipgGroup').click();d.get_by_text('已读取 1 条绑定记录。').wait_for()
        assert search.input_value()=='198.51.100.29';assert lst.locator('.ipgGroupRow.active').count()==1
        search.fill('未找到的分组');assert lst.locator('.ipgGroupRow').count()==0;assert lst.get_by_text('未找到匹配分组',exact=False).is_visible()
        d.get_by_role('button',name='清除分组搜索').click();assert lst.locator('.ipgGroupRow').count()==30;assert d.get_by_role('button',name='名称 ↑').is_enabled()
        assert [g['id'] for g in case.call('list')['groups']]==original
        search.fill('新加坡');page.screenshot(path='/mnt/data/ip-sync-v1.8.39-search.png')
        page.set_viewport_size({'width':390,'height':844});assert lst.evaluate('(e)=>e.scrollHeight>e.clientHeight&&e.clientHeight<=180');assert d.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.39-mobile.png')
        search.press('Escape');assert search.input_value()=='';assert d.is_visible()
        assert not errors,errors;assert not Fake.writes
        b.close();print('PASS: 30 groups, compact rows, independent scrolling, fixed search, name/IP multi-keyword, clear, empty state, selection, no API on filter, mobile, ordering preserved')
finally:case.doCleanups()
