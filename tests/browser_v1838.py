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
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(6000);page.on('pageerror',lambda e:errors.append(str(e)));native=[];page.on('dialog',lambda d:(native.append(d.type),d.dismiss()));page.expose_function('mockApi',mock)
        html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
        page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');toggle=panel.locator('.settingsToggle');
        if toggle.get_attribute('aria-expanded')!='true':toggle.click()
        panel.get_by_role('button',name='IP 批量管理',exact=True).click()
        d=page.locator('dialog.ipGroupDialog');decision=page.locator('dialog.decisionDialog')
        def accept():
            decision.locator('.decisionOK').click()
            decision.wait_for(state='detached')
        d.get_by_label('账户 默认',exact=True).wait_for()
        assert d.get_by_label('账户 默认',exact=True).is_checked()
        assert d.get_by_label('账户 副账号',exact=True).is_checked()
        d.get_by_label('账户 alias',exact=True).uncheck()
        d.get_by_label('当前 VPS IP').fill(OLD)
        d.get_by_role('button',name='查询绑定此 IP 的记录').click()
        d.get_by_label('分组名称',exact=True).fill('B 韩国 VPS')
        assert d.locator('tbody tr').count()==4
        assert d.get_by_role('button',name='读取主域名').count()==0
        d.get_by_role('button',name='绑定并创建分组').click()
        d.get_by_role('button',name='应用选中记录').wait_for()
        assert len(Fake.writes)==0
        d.get_by_role('button',name='重命名').click()
        decision.get_by_label('分组名称',exact=True).wait_for()
        assert decision.get_by_label('分组名称',exact=True).input_value()=='B 韩国 VPS'
        page.screenshot(path='/mnt/data/ip-sync-v1.8.38-rename.png')
        decision.get_by_label('分组名称',exact=True).fill('  ')
        decision.locator('.decisionOK').click()
        assert decision.get_by_text('请输入有效内容。').is_visible()
        decision.get_by_label('分组名称',exact=True).fill('不应保存')
        page.keyboard.press('Escape')
        decision.wait_for(state='detached')
        assert case.call('list')['groups'][0]['name']=='B 韩国 VPS'
        d.get_by_role('button',name='重命名').click()
        decision.get_by_label('分组名称',exact=True).fill('B 韩国 VPS 新名称')
        decision.get_by_label('分组名称',exact=True).press('Enter')
        d.get_by_text('分组名称已更新。').wait_for()
        assert case.call('list')['groups'][0]['name']=='B 韩国 VPS 新名称'
        d.get_by_role('button',name='重命名').click()
        decision.get_by_label('分组名称',exact=True).fill('B 韩国 VPS');accept()
        d.get_by_text('分组名称已更新。').wait_for()
        d.get_by_role('button',name='删除分组',exact=True).click()
        decision.get_by_role('heading',name='删除 IP 分组').wait_for()
        assert decision.get_attribute('data-tone')=='danger'
        assert page.evaluate("document.activeElement.className==='decisionCancel'")
        page.screenshot(path='/mnt/data/ip-sync-v1.8.38-delete.png')
        decision.get_by_role('button',name='取消').click()
        decision.wait_for(state='detached')
        assert len(case.call('list')['groups'])==1 and not Fake.writes
        d.get_by_label('目标 IP',exact=True).fill(NEW)
        d.get_by_label('目标代理状态').select_option('true')
        d.get_by_role('button',name='应用选中记录').click()
        decision.wait_for()
        page.screenshot(path='/mnt/data/ip-sync-v1.8.38-apply.png')
        accept()
        d.get_by_text('已核实成功 4 / 4 条').wait_for()
        assert all(r['proxied'] and r['ttl']==1 for z in [Z1,Z2,Z3] for r in Fake.rows[z] if r['content']==NEW)
        d.get_by_role('button',name='单独编辑').first.click()
        d.get_by_label('目标注释').fill('新备注')
        d.get_by_label('目标代理状态').select_option('false')
        d.get_by_role('button',name='应用选中记录').click()
        accept()
        d.get_by_text('已核实成功 1 / 1 条').wait_for()
        assert Fake.rows[Z1][0]['comment']=='新备注' and not Fake.rows[Z1][0]['proxied']
        assert Fake.rows[Z1][2]['proxied']
        d.get_by_role('button',name='清空注释').click()
        d.get_by_role('button',name='应用选中记录').click()
        accept()
        d.get_by_text('已核实成功 1 / 1 条').wait_for()
        assert Fake.rows[Z1][0]['comment']==''
        d.get_by_role('button',name='＋ 新建 IP 分组').click()
        d.get_by_label('当前 VPS IP').fill('192.0.2.99')
        d.get_by_role('button',name='查询绑定此 IP 的记录').click()
        d.get_by_label('分组名称',exact=True).fill('A 新加坡 VPS')
        d.get_by_role('button',name='绑定并创建分组').click()
        d.get_by_text('A 新加坡 VPS',exact=True).first.wait_for()
        d.get_by_role('button',name='名称 ↑',exact=True).click()
        d.get_by_text('已保存分组顺序。').wait_for()
        assert d.locator('.ipgGroup strong').all_text_contents()==['A 新加坡 VPS','B 韩国 VPS']
        d.locator('.ipgDrag').first.drag_to(d.locator('.ipgGroupRow').last)
        page.wait_for_function("document.querySelector('.ipgGroup strong').textContent==='B 韩国 VPS'")
        assert [g['name'] for g in case.call('list')['groups']]==['B 韩国 VPS','A 新加坡 VPS']
        d.get_by_role('button',name='上移 A 新加坡 VPS').click()
        page.wait_for_function("document.querySelector('.ipgGroup strong').textContent==='A 新加坡 VPS'")
        d.get_by_role('button',name='名称 ↓',exact=True).click()
        page.wait_for_function("document.querySelector('.ipgGroup strong').textContent==='B 韩国 VPS'")
        d.locator('.ipgGroup').first.click(); d.get_by_text('绑定 4 条',exact=False).first.wait_for()
        page.set_viewport_size({'width':390,'height':844})
        assert d.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth')
        d.get_by_role('button',name='删除分组',exact=True).click()
        decision.wait_for()
        assert decision.evaluate('(e)=>{const r=e.getBoundingClientRect();return r.right<=innerWidth&&r.left>=0&&r.bottom<=innerHeight}')
        page.screenshot(path='/mnt/data/ip-sync-v1.8.38-mobile.png')
        page.evaluate("document.documentElement.dataset.theme='dark'")
        page.screenshot(path='/mnt/data/ip-sync-v1.8.38-dark.png')
        decision.get_by_role('button',name='取消').click();decision.wait_for(state='detached')
        assert not native,native
        assert not errors,errors
        b.close();print('PASS: auto scope search, bind, IP/proxy/comment edits, clear, name sort, drag, move, persistence, mobile bounds')
finally:case.doCleanups()
