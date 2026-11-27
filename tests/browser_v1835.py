from pathlib import Path
from playwright.sync_api import sync_playwright
import re,yaml,sys,os
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'));static=root/'app/static'
import dns_sync as dns
from unittest.mock import Mock
from test_v180_dns import ZONE,record
cfg=yaml.safe_load((root/'config.yaml').read_text());cfg['cloudflare']['zones']=[{'id':ZONE,'name':'example.com'}]
rows=[dict(record('192.0.2.1',1,False),name='kr.example.com',comment='韩国节点'),dict(record('192.0.2.2',2,True),name='jp.example.com',comment='日本节点'),dict(record('192.0.2.3',3,False),name='sg.example.com',comment='新加坡主节点'),dict(record('192.0.2.4',4,True),name='sg.example.com',comment='新加坡备用'),dict(record('192.0.2.5',5,False),name='us.example.com'),dict(record('text',6,False,'TXT'),name='verify.example.com',proxiable=False,comment='域名验证')]
rows.extend([dict(record('192.0.2.7',7,False),name='*.lmy.example.com'),dict(record('192.0.2.8',8,False),name='*.me.example.com')]);requests=[];errors=[]
def groups():return [{'zone_id':ZONE,'zone':'example.com',**r} for r in dns.display_groups(rows)]
def mock(path,obj):
    if path=='/api/config':return {'config':cfg,'revision':'r','managed':True,'credential_status':{}}
    if path=='/api/credentials':return {'credentials':{}}
    if path=='/api/status':return {'tasks':{},'dns_tasks':{},'running':False}
    if path=='/api/logs':return {'text':''}
    if path=='/api/dns/records':return {'records':list(reversed(groups())),'errors':[]}
    if path=='/api/dns/details':
        g=obj['group'];found=[r for r in rows if (r['name'],r['type'])==(g['name'],g['type'])];return {'snapshot':dns.record_snapshot(found),'records':found}
    if path=='/api/dns/change':
        requests.append(obj);g=obj['groups'][0];found=[r for r in rows if (r['name'],r['type'])==(g['name'],g['type'])];a=obj['action'];cf=Mock();cf.records.return_value=[]
        plan=dns.edit_group_plan(cf,ZONE,'example.com',g,found,obj['draft']) if a=='edit_group' else dns.manual_plan(g,found,a,obj.get('record_id'),obj.get('content'),obj.get('proxied'),obj.get('ttl',1),obj.get('comment'))
        for patch in plan.get('patches',[]):next(r for r in rows if r['id']==patch['id']).update(patch)
        for post in plan.get('posts',[]):rows.append(dict(post,id=f'{len(rows)+1:032x}'))
        return {'results':[{'zone':'example.com','ok':True,'count':sum(map(len,plan.values()))}]}
    return {}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(8000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.expose_function('mockApi',mock)
    html=re.sub(r'<link rel="stylesheet"[^>]+>','',(static/'index.html').read_text());html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=(static/'ui.css').read_text());page.evaluate("window.fetch=async(path,opt)=>{const j=await window.mockApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:!j.error,json:async()=>j}}")
    page.add_script_tag(content=(static/'ui.js').read_text());page.wait_for_function('typeof cfg!=="undefined" && !!cfg');page.locator('[data-view=settings]').click();panel=page.locator('[data-profile-service=cloudflare]');page.screenshot(path='/mnt/data/ip-sync-v1.8.35-settings-expanded.png');page.locator('#globals>.settingsPanel').evaluate_all('(els)=>els.forEach(e=>{const b=e.querySelector(".settingsToggle");if(b.getAttribute("aria-expanded")=="true")b.click()})');page.wait_for_function('document.querySelectorAll("#globals>.settingsCollapsed").length===4');page.locator('#advancedPanel .settingsToggle').evaluate('(b)=>{if(b.getAttribute("aria-expanded")=="true")b.click()}');page.screenshot(path='/mnt/data/ip-sync-v1.8.35-settings.png');page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.35-settings-mobile.png');page.set_viewport_size({'width':1600,'height':1000});panel.locator('.settingsToggle').click();panel.get_by_role('button',name='读取 DNS 记录',exact=True).click();table=panel.locator('.dnsRecordTable');table.wait_for();assert table.locator('.dnsDataRow').count()==7;assert table.locator('.dnsCloud.on').count()==1;assert table.locator('.dnsCloud.mixed').count()==1;assert '韩国节点' in table.inner_text();assert '多种注释' in table.inner_text();table.scroll_into_view_if_needed();page.screenshot(path='/mnt/data/ip-sync-v1.8.35-dns.png')
    def names():return table.locator('.dnsDataRow .dnsNameCell').all_text_contents()
    assert names()==sorted(n for n in names() if not n.startswith('*.'))+sorted(n for n in names() if n.startswith('*.')),names()
    assert table.locator('[data-sort-key=name]').evaluate("e=>e.parentElement.getAttribute('aria-sort')")=='ascending'
    table.locator('.dnsDataRow').filter(has_text='kr.example.com').get_by_role('checkbox').check()
    table.locator('.dnsDataRow').filter(has_text='sg.example.com').get_by_role('button',name='查看记录').click()
    table.locator('.dnsDetailRow:visible .dnsDetailItem').first.wait_for()
    table.locator('[data-sort-key=name]').click();assert names()==sorted((n for n in names() if not n.startswith('*.')),reverse=True)+sorted((n for n in names() if n.startswith('*.')),reverse=True)
    assert table.locator('.dnsDataRow').filter(has_text='kr.example.com').get_by_role('checkbox').is_checked()
    assert table.locator('.dnsDetailRow:visible').count()==1
    assert 'sg.example.com' in table.locator('.dnsDetailRow:visible').inner_text()
    table.locator('[data-sort-key=count]').click();assert names()[-1]=='sg.example.com'
    table.locator('[data-sort-key=count]').click();assert names()[0]=='sg.example.com'
    for key in ['zone','type','value','proxy','comment','ttl']:
        table.locator('[data-sort-key='+key+']').click();assert table.locator('[data-sort-key='+key+']').evaluate("e=>e.parentElement.getAttribute('aria-sort')")=='ascending'
    table.locator('[data-sort-key=name]').click();assert names()==sorted(n for n in names() if not n.startswith('*.'))+sorted(n for n in names() if n.startswith('*.'))
    table.locator('.dnsDataRow').filter(has_text='sg.example.com').get_by_role('button',name='收起').click()
    table.locator('.dnsDataRow').filter(has_text='kr.example.com').get_by_role('checkbox').uncheck()
    assert not requests
    table.scroll_into_view_if_needed();page.screenshot(path='/mnt/data/ip-sync-v1.8.35-dns.png')
    kr=table.locator('.dnsDataRow').filter(has_text='kr.example.com');kr.get_by_role('button',name='编辑记录组').click();d=page.locator('dialog[open]');assert d.get_by_label('第 1 条注释').input_value()=='韩国节点';d.locator('.dnsSwitchTrack').click();assert d.get_by_role('switch').is_checked();assert '已代理' in d.locator('.dnsCloud').inner_text();assert d.locator('.recordGroupRow input[type=number]').is_disabled();d.get_by_label('第 1 条注释').fill('韩国主节点');assert not requests;page.screenshot(path='/mnt/data/ip-sync-v1.8.35-edit.png',animations='disabled');page.set_viewport_size({'width':390,'height':844});assert d.evaluate('(e)=>e.getBoundingClientRect().right<=innerWidth');page.screenshot(path='/mnt/data/ip-sync-v1.8.35-mobile.png');d.get_by_role('button',name='保存记录组').click();page.wait_for_function('!document.querySelector("dialog[open]")');assert rows[0]['comment']=='韩国主节点' and rows[0]['proxied'];table.locator('.dnsDataRow').filter(has_text='韩国主节点').wait_for();page.set_viewport_size({'width':1600,'height':1000})
    panel.get_by_role('button',name='＋ 新增记录组',exact=True).click();d=page.locator('dialog[open]');d.get_by_label('记录名称（完整域名）').fill('new.example.com');d.get_by_label('记录值（IP / 域名 / TXT）').fill('192.0.2.6');d.get_by_label('注释（可选）').fill('新增注释');d.locator('.dnsSwitchTrack').click();assert d.get_by_role('switch').is_checked();d.get_by_label('记录类型').select_option('TXT');assert d.get_by_role('switch').is_disabled() and not d.get_by_role('switch').is_checked();d.get_by_label('记录类型').select_option('A');d.locator('.dnsSwitchTrack').click();page.screenshot(path='/mnt/data/ip-sync-v1.8.35-add.png',animations='disabled');d.get_by_role('button',name='提交').click();table.locator('.dnsDataRow').filter(has_text='新增注释').wait_for();assert rows[-1]['comment']=='新增注释' and rows[-1]['proxied']
    panel.get_by_role('button',name='打开筛选').click();table.get_by_label('筛选 comment').fill('韩国');table.get_by_label('筛选 comment').press('Enter');assert table.locator('.dnsDataRow').count()==1;panel.get_by_role('button',name='关闭筛选').click();vr=table.locator('.dnsDataRow').filter(has_text='verify.example.com');vr.get_by_role('button',name='查看记录').click();detail=table.locator('.dnsDetailRow:visible');detail.get_by_label('记录注释 text').fill('新验证');detail.get_by_role('button',name='保存注释').click();table.locator('.dnsDataRow').filter(has_text='新验证').wait_for();assert rows[5]['comment']=='新验证';assert not errors,errors;page.locator('[data-view=overview]').click();page.screenshot(path='/mnt/data/ip-sync-v1.8.35-overview.png');page.locator('[data-view=tasksView]').click();page.screenshot(path='/mnt/data/ip-sync-v1.8.35-tasks.png');page.locator('[data-view=logsView]').click();page.locator('[data-view=settings]').click();page.locator('#theme').click();page.screenshot(path='/mnt/data/ip-sync-v1.8.35-dark.png');assert not errors,errors;print('PASS: default and eight column sorts, selection and expanded row preservation, DNS group inventory, cloud status, mixed comments, staged proxy and comment, add, TXT switch disabled, filter, detail comment, mobile')
    b.close()
