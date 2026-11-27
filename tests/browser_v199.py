"""Navigation persistence, modal isolation and media controls in Chromium."""
from pathlib import Path
import os,json
from urllib.parse import urlsplit
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from test_webui import WebTests
import storage_manager as sm
case=WebTests();case.setUp()
out=Path(os.getenv('SCREENSHOT_DIR','/tmp'));out.mkdir(exist_ok=True)
try:
    conf=case.get('/api/config').json()
    conf['config']['dns_tasks']=[dict(name='DNS 示例',enabled=False,zone_id='',record_name='test.example.com',record_type='A',filter_mode='whitelist',countries='日本',count=5,linked_task='',upload_mode='conservative',proxy_mode='off',source_kind='local',source='demo.xlsx',all_countries=False,delay_seconds=0,window_days=3,ip_column='B',country_column='J',date_column='A',speed_column='G',sheet=0,start_row=2)]
    assert case.post('/api/config',conf).ok
    task=conf['config']['tasks'][0]['name']
    def storage(console,obj):
        if obj['action']=='connections':return {'webdav':[{'id':'default','label':'媒体库'}],'github':[]}
        if obj['action']=='list':return {'entries':[dict(name='movie.mp4',path='movie.mp4',directory=False,size=1024)],'path':'','max_bytes':None}
        raise AssertionError(obj)
    with patch.object(sm,'handle',storage),patch.object(sm,'saved',return_value={'url':'https://example.invalid'}),sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':850});page.set_default_timeout(8000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        import re
        def bridge(path,body):
            if path=='/api/dns/preview':return {'ok':True,'status':200,'data':{'from':'2026-11-26','to':'2026-11-27','ips':['192.0.2.1'],'old_count':1,'added':1,'removed':1,'patched':0,'detail':'示例筛选明细','total':1}}
            if path=='/api/preview':return {'ok':True,'status':200,'data':{'exists':True,'text':'192.0.2.1\n192.0.2.2','truncated':False}}
            if path=='/api/status':return {'ok':True,'status':200,'data':{'tasks':{task:{'state':'synced','total_ips':2}},'dns_tasks':{'DNS 示例':{'state':'synced','total':1}}}}
            response=case.get(path) if body is None else case.post(path,body)
            return {'ok':response.ok,'status':response.status_code,'data':response.json()}
        html=case.get('/').text;html=re.sub(r'<link rel="stylesheet"[^>]+>','',html);html=re.sub(r'<script src="/ui.js[^>]+></script>','',html)
        def setup(page,nav='navigate',saved='overview'):
            page.expose_function('bridgeApi',bridge);page.set_content(html);page.add_style_tag(content=case.get('/ui.css').text)
            page.evaluate("""([nav,saved])=>{let values={'ipsync.activeView':saved};Object.defineProperty(window,'sessionStorage',{value:{getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v,removeItem:k=>delete values[k]}});Object.defineProperty(performance,'getEntriesByType',{value:()=>[{type:nav}]});window.fetch=async(path,opt)=>{const r=await bridgeApi(path,opt?.body?JSON.parse(opt.body):null);return {ok:r.ok,status:r.status,json:async()=>r.data}};}""",[nav,saved])
            page.add_script_tag(content=case.get('/ui.js').text);page.wait_for_function('typeof cfg!=="undefined" && !!cfg && savedConfig!==null')
        setup(page)
        page.locator('[data-view=tasksView]').click();card=page.locator('#tasks>.task').first
        card.get_by_role('button',name='历史记录',exact=True).click();d=page.locator('dialog.historyResultDialog');d.wait_for();assert page.locator('#tasksView').is_visible();d.get_by_role('button',name='关闭',exact=True).click();d.wait_for(state='detached')
        card.get_by_role('button',name='预览',exact=True).click();d=page.locator('dialog.previewResultDialog');d.get_by_text('192.0.2.1',exact=False).wait_for();assert page.locator('#tasksView').is_visible();page.screenshot(path=str(out/'ip-sync-v1.9.9-preview.png'));d.get_by_role('button',name='关闭',exact=True).click();d.wait_for(state='detached')
        page.locator('[data-view=dnsView]').click();card=page.locator('#dnsTasks>.task').first;card.get_by_role('button',name='历史记录',exact=True).click();d=page.locator('dialog.historyResultDialog');d.wait_for();assert page.locator('#dnsView').is_visible();page.screenshot(path=str(out/'ip-sync-v1.9.9-history.png'));d.get_by_role('button',name='关闭',exact=True).click();d.wait_for(state='detached');card.get_by_role('button',name='预览',exact=True).click();d=page.locator('dialog.previewResultDialog');d.get_by_text('示例筛选明细',exact=False).wait_for();d.get_by_role('button',name='关闭',exact=True).click();d.wait_for(state='detached')
        saved=page.evaluate("sessionStorage.getItem('ipsync.activeView')");assert saved=='dnsView';reload=b.new_page();setup(reload,'reload',saved);reload.locator('#dnsView').wait_for();assert reload.locator('[data-view=dnsView]').get_attribute('aria-current')=='page';reload.close()
        page.locator('[data-view=overview]').click();page.locator('#statusList').get_by_role('button',name='历史记录',exact=True).first.click();d=page.locator('dialog.historyResultDialog');d.wait_for();assert page.locator('#overview').is_visible();d.get_by_role('button',name='关闭',exact=True).click();d.wait_for(state='detached')
        page.locator('[data-view=filesView]').click();page.get_by_role('button',name='媒体库',exact=True).click();page.get_by_role('button',name='新窗口',exact=False).click();page.wait_for_function('document.querySelectorAll(".fmWindowTab").length===2');page.screenshot(path=str(out/'ip-sync-v1.9.9-files.png'));page.get_by_role('button',name='媒体库',exact=True).last.click();page.locator('.fmWindow.fmFocused').get_by_role('button',name='movie.mp4',exact=True).click();d=page.locator('dialog.fmMediaDialog');d.get_by_role('button',name='外部播放器').click();ext=page.get_by_role('dialog',name='使用外部播放器');page.evaluate("()=>{const U=window.URL;window.URL=class extends U{constructor(path,base){super(path,base==='null'?'https://ipsync.test':base)}}}");ext.get_by_role('button',name='创建限时播放地址').click();ext.get_by_label('限时播放地址').wait_for();assert '/api/storage/play/' in ext.get_by_label('限时播放地址').input_value();page.screenshot(path=str(out/'ip-sync-v1.9.9-player.png'));ext.get_by_role('button',name='撤销地址').click();ext.get_by_text('播放地址已撤销。').wait_for();ext.get_by_role('button',name='关闭',exact=True).last.click();d.get_by_role('button',name='关闭',exact=True).last.click()
        page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.screenshot(path=str(out/'ip-sync-v1.9.9-mobile.png'));fresh=b.new_page();setup(fresh,'navigate','filesView');fresh.locator('#filesView').wait_for();fresh.close();assert not errors,errors;b.close();print('Browser passed: in-place task/DNS/overview history and previews, simulated reload and retained normal navigation, window dock and external media link')
finally:case.doCleanups()
