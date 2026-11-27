"""V1.9.5 cards, window chrome and save-on-leave against real config API."""
from pathlib import Path
import sys, re, os
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
from test_webui import WebTests
case=WebTests();case.setUp()
output=Path(os.getenv('SCREENSHOT_DIR','/tmp'));output.mkdir(exist_ok=True)
try:
    initial=case.get('/api/config').json()
    # Real persisted configuration, with disabled sample DNS tasks for visual/test use.
    initial['config']['dns_tasks']=[dict(name='电信'+country+'优选',enabled=False,zone_id='',record_name='zdx'+code+'.example.com',record_type='A',filter_mode='whitelist',countries=country,count=5,linked_task='',upload_mode='conservative',proxy_mode='off',source_kind='local',source='优质IP保留电信.xlsx',all_countries=False,delay_seconds=0,window_days=3,ip_column='B',country_column='J',date_column='A',speed_column='G',sheet=0,start_row=2) for country,code in [('日本','jp'),('新加坡','sg'),('韩国','kr'),('美国','us'),('中国香港','hk'),('德国','de')]]
    r=case.post('/api/config',initial);assert r.ok,r.text
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1600,'height':950})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(8000)
        state={'fail':False,'posts':0}
        def bridge(path,body):
            if path=='/api/config' and body is not None:
                state['posts']+=1
                if state['fail']:return {'ok':False,'status':400,'data':{'error':'模拟配置保存失败'}}
            r=case.get(path) if body is None else case.post(path,body)
            return {'ok':r.ok,'status':r.status_code,'data':r.json()}
        page.expose_function('bridgeApi',bridge)
        html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
        page.evaluate("()=>{window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}}}")
        page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg && !dirty && savedConfig!==null');page.locator('[data-view=tasksView]').click()
        page.locator('#tasks>.task').first.wait_for();assert page.locator('#tasks>.task').count()==2
        assert page.locator('#tasks .taskBody').count()==0
        page.screenshot(path=str(output/'ip-sync-v1.9.5-tasks.png'))
        page.locator('#tasks>.task').first.get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog.taskSettingsDialog');d.wait_for()
        assert d.get_by_text('输出列组合',exact=True).is_visible()
        # Drag and resize; the application modal keeps its controls and state.
        d.locator('.dialogWindowMax').click();d.locator('.dialogWindowMax').click()
        # Shrink first to leave movement room.
        grip=d.locator('.dialogWindowResize').bounding_box();before=d.bounding_box();page.mouse.move(grip['x']+7,grip['y']+7);page.mouse.down();page.mouse.move(grip['x']-160,grip['y']-100,steps=10);page.mouse.up();after=d.bounding_box();assert after['width']<before['width']-70,(before,after)
        bar=d.locator('.dialogWindowBar').bounding_box();page.mouse.move(bar['x']+120,bar['y']+12);page.mouse.down();page.mouse.move(bar['x']+200,bar['y']+40,steps=10);page.mouse.up();assert d.bounding_box()['x']>after['x']+30
        page.screenshot(path=str(output/'ip-sync-v1.9.5-settings.png'))
        name=d.get_by_label('任务名称',exact=True);name.fill('IP测速结果新版');assert page.locator('#autoSaveStatus').get_attribute('data-state')=='pending'
        # Rebuilding dependent fields must not close the modal or lose the draft.
        d.locator('label.field').filter(has_text='同步类型').locator('select').select_option('local_table');d.locator('label.field').filter(has_text='同步类型').locator('select').select_option('github');assert d.get_by_label('任务名称',exact=True).input_value()=='IP测速结果新版'
        state['fail']=True;d.get_by_role('button',name='完成',exact=True).click();page.wait_for_function('document.querySelector("#autoSaveStatus").dataset.state==="error"');assert d.is_visible();assert name.input_value()=='IP测速结果新版'
        state['fail']=False;d.get_by_role('button',name='完成',exact=True).click();d.wait_for(state='detached');assert case.get('/api/config').json()['config']['tasks'][0]['name']=='IP测速结果新版';assert page.locator('#autoSaveStatus').get_attribute('data-state')=='saved'
        page.locator('[data-view=dnsView]').click();assert page.locator('#dnsTasks>.task').count()==6
        page.screenshot(path=str(output/'ip-sync-v1.9.5-dns.png'))
        page.locator('#dnsTasks>.task').first.get_by_role('button',name='设置',exact=True).click();d=page.locator('dialog.taskSettingsDialog');assert d.get_by_text('执行策略',exact=True).is_visible();d.get_by_role('button',name='完成',exact=True).click();d.wait_for(state='detached')
        # Card toggles save on navigation; failure must stay on source page.
        page.locator('[data-view=tasksView]').click();page.locator('#tasks>.task').first.get_by_label('启用任务').uncheck();state['fail']=True;page.locator('[data-view=settings]').click();page.wait_for_function('document.querySelector("#autoSaveStatus").dataset.state==="error"');assert page.locator('#tasksView').is_visible()
        state['fail']=False;page.locator('[data-view=settings]').click();page.locator('#settings').wait_for();assert case.get('/api/config').json()['config']['tasks'][0]['enabled'] is False
        page.locator('[data-view=tasksView]').click();page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.screenshot(path=str(output/'ip-sync-v1.9.5-mobile.png'))
        page.locator('#tasks>.task').first.get_by_role('button',name='设置',exact=True).click();assert page.locator('dialog.taskSettingsDialog').is_visible();assert page.locator('dialog.taskSettingsDialog .dialogWindowBar').is_hidden();page.locator('dialog.taskSettingsDialog').get_by_role('button',name='完成',exact=True).click();assert not errors,errors
        b.close();print('V1.9.5 browser test passed: responsive cards, modal drag/resize, form rebuild, save failure/retry, navigation autosave and mobile')
finally:case.doCleanups()
