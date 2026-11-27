"""Chromium with real local HTTP API bridge (browser policy blocks network navigation)."""
import sys,re
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'app'))
from test_webui import WebTests
case=WebTests();case.setUp()
try:
    obj=case.get('/api/config').json();obj['config']['dns_tasks']=[dict(name='DNS 示例',enabled=False,zone_id='',record_name='test.example.com',record_type='A',filter_mode='whitelist',countries='日本',count=5,linked_task='',upload_mode='conservative',proxy_mode='off',source_kind='local',source='demo.xlsx',all_countries=False,delay_seconds=0,window_days=3,ip_column='B',country_column='J',date_column='A',speed_column='G',sheet=0,start_row=2)]
    assert case.post('/api/config',obj).ok
    calls=[];errors=[]
    def bridge(path,body):
        if path=='/api/config' and body is not None:calls.append(body)
        r=case.get(path) if body is None else case.post(path,body)
        return {'ok':r.ok,'status':r.status_code,'data':r.json()}
    html=re.sub(r'<link rel="stylesheet"[^>]+>','',case.get('/').text);html=re.sub(r'<script src="[^>]+></script>','',html)
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        def setup(state=None,local=None):
            page=b.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(10000);page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('bridgeApi',bridge);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
            page.evaluate("""([state,local])=>{window.testStorage=state||{};window.testLocal=local||{};Object.defineProperty(window,'localStorage',{value:{getItem:k=>testLocal[k]??null,setItem:(k,v)=>testLocal[k]=v,removeItem:k=>delete testLocal[k]}});Object.defineProperty(window,'sessionStorage',{value:{getItem:k=>testStorage[k]??null,setItem:(k,v)=>testStorage[k]=v,removeItem:k=>delete testStorage[k]}});window.holdConfig=false;window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);if(path==='/api/config'&&opt?.method==='POST'&&holdConfig)await new Promise(resolve=>window.releaseSave=resolve);return {ok:r.ok,status:r.status,json:async()=>r.data};};}""",[state,local])
            page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg && savedConfig!==null');page.add_script_tag(content=case.get('/system-update.js').text);page.add_script_tag(content=case.get('/server-settings.js').text);return page
        def recreate(page):
            state,local=page.evaluate('[testStorage,testLocal]');page.close();return setup(state,local)
        def saved():page.wait_for_function('!saving && !dirty && savedConfig!==null')
        def stored():return case.get('/api/config').json()['config']
        page=setup();page.locator('#overview').wait_for();page.locator('[data-view=settings]').click();page.locator('[data-tool=monitor]').click();mon=page.locator('dialog[open] #monitorTool')
        interval=mon.get_by_label('监控间隔（分钟）');retry=mon.get_by_label('失败重试次数')
        n=len(calls);interval.fill('6');page.wait_for_timeout(250);interval.fill('60');page.wait_for_timeout(250);assert len(calls)==n,'saved before blur'
        interval.press('Tab');page.wait_for_function("document.querySelector('#autoSaveStatus').dataset.state==='saved'");assert stored()['monitor']['interval']==3600 and len(calls)==n+1;assert page.locator('#settings').is_visible()
        # Previous response delayed: next edit keeps focus and waits for its own commit boundary.
        page.evaluate('holdConfig=true');interval.fill('61');interval.press('Tab');page.wait_for_function('saving && typeof releaseSave==="function"');retry.fill('4');page.wait_for_timeout(150);page.evaluate('holdConfig=false;releaseSave()');page.wait_for_function('!saving');assert retry.evaluate('(e)=>document.activeElement===e') and retry.input_value()=='4';assert stored()['monitor']['interval']==3660 and stored()['monitor']['retry_count']==3
        retry.press('Enter');saved();assert stored()['monitor']['retry_count']==4
        interval.fill('0');interval.press('Tab');page.wait_for_function("document.querySelector('#autoSaveStatus').dataset.state==='error'");assert stored()['monitor']['interval']==3660;assert interval.input_value()=='0'
        interval.fill('60');interval.press('Tab');saved();assert stored()['monitor']['interval']==3600
        check=mon.get_by_label('首次运行立即同步');check.uncheck();saved();assert stored()['monitor']['process_on_start'] is False
        page.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('!settingsToolDialog');saved()
        dav=page.locator('[data-profile-service=webdav]');dt=dav.locator('.settingsToggle');
        if dt.get_attribute('aria-expanded')!='true':dt.click();saved()
        secret=dav.get_by_label('WebDAV 账号');secret.fill('test-user');secret.press('Tab');saved();assert case.console.credentials({'revision':case.console.config()['revision']})['credentials']['webdav']['username']=='test-user';assert secret.input_value()=='test-user'
        assert page.locator('#reload').count()==0;page=recreate(page);page.locator('#settings').wait_for();saved();page.locator('[data-tool=monitor]').click();assert page.get_by_label('监控间隔（分钟）').input_value()=='60';page.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('!settingsToolDialog')
        page.locator('[data-view=tasksView]').click();page.locator('#tasks>.task').first.get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog.taskSettingsDialog');d.wait_for();taskInterval=d.get_by_label('轮询间隔（分钟）');
        if not taskInterval.is_visible():d.get_by_label('展开或收起任务监控策略').click();saved()
        taskInterval.fill('15');taskInterval.press('Tab');saved();assert d.is_visible();assert stored()['tasks'][0]['monitor']['interval']==900
        d.get_by_role('button',name='完成',exact=True).click();d.wait_for(state='detached');page=recreate(page);page.locator('#tasksView').wait_for()
        for view in ['dnsView','filesView','logsView']:
            page.locator('[data-view='+view+']').click();page.locator('#'+view).wait_for();page=recreate(page);page.locator('#'+view).wait_for();assert page.locator('[data-view='+view+']').get_attribute('aria-current')=='page'
        page.locator('[data-view=overview]').click();page.locator('#dnsStatusTab').click();page=recreate(page);page.locator('#dnsStatusGroup').wait_for()
        page.locator('[data-view=logsView]').click();fallback=setup(None,page.evaluate('testLocal'));fallback.locator('#logsView').wait_for();fallback.close()
        page.locator('[data-view=settings]').click();page.locator('#logout').click();page.wait_for_function("!sessionStorage.getItem('ipsync.activeView') && !sessionStorage.getItem('ipsync.overviewGroup')");page=recreate(page);page.locator('#overview').wait_for();assert page.locator('#syncStatusGroup').is_visible();assert not errors,errors
        # Execute actual login JS, verifying successful login clears any previous session view.
        login=b.new_page();login.expose_function('bridgeApi',bridge);lh=case.get('/login').text;lh=re.sub(r'<link rel="stylesheet"[^>]+>','',lh);lh=re.sub(r'<script src="/login.js[^>]+></script>','',lh);login.set_content(lh);login.evaluate("""()=>{window.testStorage={'ipsync.activeView':'dnsView','ipsync.overviewGroup':'dns','ipsync.activeProfiles':'{}'};window.testLocal={...testStorage};Object.defineProperty(window,'localStorage',{value:{getItem:k=>testLocal[k]??null,setItem:(k,v)=>testLocal[k]=v,removeItem:k=>delete testLocal[k]}});Object.defineProperty(window,'sessionStorage',{value:{getItem:k=>testStorage[k]??null,setItem:(k,v)=>testStorage[k]=v,removeItem:k=>delete testStorage[k]}});window.fetch=async(path,opt)=>{const r=await bridgeApi(path,JSON.parse(opt.body));return {ok:r.ok,status:r.status,json:async()=>r.data}};}""");login.add_script_tag(content=case.get('/login.js').text);login.locator('#username').fill('admin');login.locator('#password').fill('test-password-long');login.locator('#submit').click();login.wait_for_function("!testStorage['ipsync.activeView'] && !testLocal['ipsync.activeView'] && !!testLocal['ipsync.viewEpoch'] && testStorage['ipsync.viewEpoch']===testLocal['ipsync.viewEpoch']")
        b.close();print('PASS: blur, Enter, checkbox, serial save race, invalid/retry, task modal, reload, all main views, overview tab, logout/login storage reset')
finally:case.doCleanups()
