"""Populated native-layout regression for mobile task, log, settings and terminal management pages.

Uses the actual authenticated console and production renderers with test-only data.
Screenshots can be inspected via MOBILE_MANAGEMENT_VISUAL_DIR.
"""
from pathlib import Path
import os
import re
import json
import copy
import tempfile
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
from test_mobile_console_browser import navigate, geometry
import yaml

ROOT=Path(__file__).resolve().parents[1]
STATUS={'running':False,'last_cycle':'2026-12-29T08:25:06+08:00','tasks':{},'dns_tasks':{}}
LOGS='\n'.join(f"2026-12-29 08:25:{i:02d} {'ERROR' if i%4==0 else 'INFO'} [DNS 测速联通优选测试] 同步任务执行完成，已更新 {i} 项，包含很长的日志内容和路径 /test/sample/long_file_name_用于验证换行和完整内容.txt" for i in range(24))
HOSTS=[{'id':f'{i:032x}','label':f'SSH 测试主机 {i+1}','host':f'server-{i+1}.long-test.example.com','username':'test-user','port':22,'protocol':'sftp','group':'生产服务器','description':'测试描述 · 备份应用程序','root':'/home/test-user/data/backups','host_trusted':i%2==0} for i in range(8)]
COMMANDS=[{'name':'长命令用于移动端验证 '+str(i+1),'command':'printf '+('long-command-preview-'*20),'group':'日常维护','favorite':i%2==0} for i in range(12)]
JOBS=[]
for mode in ('archive','oneway','twoway'):
    for i in range(6):
        JOBS.append({'id':f'{mode}-{i}','mode':mode,'name':f'{mode} 长任务名称 · 测试 '+str(i+1),'enabled':True,'state':'success','interval':300,'message':'同步成功，涉及 23 个文件','changed':23,'last':1766985900,'directory':True,'monitor_mode':'智能增量','archive_mode':'merge','a':{'service':'local','profile_id':'unified-files','path':'来源/这里是需要适配长路径的测试文件夹/'+str(i)},'b':{'service':'server','profile_id':'test','path':'目标/另外一个很长的目录名称/文件夹/'+str(i)}})

def capture(page,width,height,name):
    root=Path(os.environ.get('MOBILE_MANAGEMENT_VISUAL_DIR','/tmp/ipsync-management-visuals'));root.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=str(root/f'{width}x{height}-{name}.png'),animations='disabled')

def bounds(page,selector):
    return page.locator(selector).evaluate_all("""a=>a.filter(e=>e.getClientRects().length).map(e=>{const r=e.getBoundingClientRect();return {height:Math.round(r.height),width:Math.round(r.width),scroll:e.scrollWidth,client:e.clientWidth}})""")

def cards(page,selector,minimum):
    result=page.locator(selector).evaluate_all("""rows=>{const visible=rows.filter(n=>!n.hidden&&n.getClientRects().length),errors=[];
      for(let i=0;i<visible.length;i++){const row=visible[i],r=row.getBoundingClientRect();
       if(i&&r.top<visible[i-1].getBoundingClientRect().bottom-1&&r.left<visible[i-1].getBoundingClientRect().right-1)errors.push(['overlap',i]);
       for(const child of row.children){if(child.hidden||!child.getClientRects().length)continue;const c=child.getBoundingClientRect();if(c.bottom>r.bottom+1||c.right>r.right+1||c.top<r.top-1||c.left<r.left-1)errors.push(['overflow',i,child.className]);}
      }return {count:visible.length,errors,heights:visible.map(e=>Math.round(e.getBoundingClientRect().height))};}""")
    assert result['count']>=minimum and not result['errors'],(selector,result)
    return result

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);config=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        example=config['tasks'][0];config['tasks']=[];config['dns_tasks']=[];config['monitor']['process_on_start']=False
        for i in range(8):
            label=f'优选IP汇总测试任务 {i+1}';t=copy.deepcopy(example);t.update(name=label,enabled=False,source='/测速/一个很长的源路径/测速结果.xlsx',target=f'目标目录/测试优选{str(i+1)}.txt')
            config['tasks'].append(t);STATUS['tasks'][label]={'state':'synced','sync_type':'github_text','finished':'2026-12-29T08:25:06+08:00','next_run':'2026-12-29T11:25:06+08:00','extracted':1426,'deduplicated':342,'new_ips':15,'total_ips':1084}
        config['cloudflare']['zones']=[{'id':'0'*32,'name':'example.com'}]
        for i in range(8):
            label=f'联通DNS国家筛选测试 {i+1}';config['dns_tasks'].append({'name':label,'enabled':False,'zone_id':'0'*32,'record_name':f'test-{i}.long-name.example.com','record_type':'A','filter_mode':'whitelist','countries':'美国，日本，德国，新加坡','count':25,'days':2,'source_kind':'local','source':'summary.xlsx','date_column':'A','ip_column':'B','country_column':'J','upload_mode':'conservative','sheet':0,'start_row':2,'linked_task':config['tasks'][0]['name']})
            STATUS['dns_tasks'][label]={'state':'synced','poll_interval':10800,'finished':'2026-12-29T08:25:06+08:00','next_run':'2026-12-29T11:25:06+08:00','selected_count':25,'old_count':25,'added':2,'removed':2,'total':25}
        cfg=data/'config.yaml';cfg.write_text(yaml.safe_dump(config,allow_unicode=True),encoding='utf-8')
        console=Console(cfg,data);server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'));worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        url=f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                samples=[(320,568),(360,740),(390,844),(430,932),(844,390)]
                if os.environ.get('MOBILE_MANAGEMENT_BASELINE'):samples=[(390,844),(320,568),(844,390)]
                for width,height in samples:
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    ctx.add_init_script("localStorage.setItem('ipsync.terminalCommands',"+json.dumps(json.dumps(COMMANDS,ensure_ascii=False),ensure_ascii=False)+");")
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.route('**/api/status',lambda r:r.fulfill(json=STATUS))
                    page.route('**/api/logs',lambda r:r.fulfill(json={'text':LOGS}))
                    def unified_route(r):
                        a=r.request.post_data_json.get('action')
                        if a=='list':r.fulfill(json={'jobs':JOBS,'groups':{}})
                        else:r.continue_()
                    page.route('**/api/unified-sync',unified_route)
                    def servers_route(r):
                        if r.request.post_data_json.get('action')=='list':r.fulfill(json={'entries':HOSTS,'groups':['生产服务器'],'sftp':True})
                        else:r.continue_()
                    page.route('**/api/server-connections',servers_route)
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    for key,target in [('tasksView','#tasks'),('dnsView','#dnsTasks')]:
                        navigate(page,f'[data-view="{key}"]',None,'#'+key)
                        page.locator(target+' > .task').first.wait_for()
                        geometry(page,width,key)
                        result=cards(page,target+' > .task',5)
                        print(width,key,result,flush=True);capture(page,width,height,key)
                        if not os.environ.get('MOBILE_MANAGEMENT_BASELINE'):
                            assert max(result['heights'])<390,(key,result)
                            for button in page.locator(target+' > .task').first.locator('.taskCardFooter button').all():assert button.is_visible()
                        page.locator(target+' + .listPager').scroll_into_view_if_needed();capture(page,width,height,key+'-pager')
                    for key in ('unifiedArchiveView','unifiedOnewayView','unifiedTwowayView'):
                        navigate(page,f'[data-view="{key}"]','#unifiedSidebarNav','#unifiedView')
                        page.locator('.unifiedCard').first.wait_for()
                        geometry(page,width,key);result=cards(page,'.unifiedCard',5);assert max(result['heights'])<340;print(width,key,result,flush=True);capture(page,width,height,key)
                    navigate(page,'[data-view="logsView"]',None,'#logsView')
                    page.locator('#logs .logMessageCell').first.wait_for()
                    geometry(page,width,'logs');print(width,'logs',bounds(page,'.logToolbar,.logTableWrap,.logDataTable tbody tr'),flush=True);capture(page,width,height,'logs')
                    if not os.environ.get('MOBILE_MANAGEMENT_BASELINE'):
                        cards(page,'.logDataTable tbody tr',5)
                        assert all(v['scroll']<=v['client']+1 for v in bounds(page,'.logTableWrap,.logDataTable tbody tr'))
                        page.locator('#logPager').scroll_into_view_if_needed()
                    navigate(page,'[data-view="terminalView"]',None,'#terminalView')
                    page.locator('#termHostsTab').click();page.locator('#serverContent .termHostTable tbody tr').first.wait_for()
                    geometry(page,width,'hosts');assert all(v['scroll']<=v['client']+1 for v in bounds(page,'#serverContent .termHostTableWrap,#serverContent .termHostTable tbody tr'));print(width,'hosts',bounds(page,'.termHostToolbar,.termHostTableWrap,.termHostTable tbody tr'),flush=True);capture(page,width,height,'hosts')
                    page.locator('#termCommandsTab').click();page.locator('.terminalCommandsPage .commandManagementTable tbody tr').first.wait_for()
                    geometry(page,width,'commands');assert page.locator('#termAux').bounding_box()['height']>150;print(width,'commands',bounds(page,'.termHostToolbar,.termHostTableWrap,.termHostTable tbody tr'),flush=True);capture(page,width,height,'commands')
                    page.locator('#termSettingsTab').click();geometry(page,width,'terminal settings');
                    if width<=650:
                        assert page.locator('.settingsStudio').evaluate('(e)=>getComputedStyle(e).display')=='flex'
                        assert page.locator('.studioFont').bounding_box()['width']>=width-40
                    else:
                        a=page.locator('.studioAppearance').bounding_box();b=page.locator('.studioInteraction').bounding_box()
                        assert a and b and abs(a['width']-b['width'])<=2 and min(a['width'],b['width'])>=width*.4,(a,b)
                    page.locator('.terminalSettingsActions').scroll_into_view_if_needed();capture(page,width,height,'terminal-settings-footer');page.locator('#termMainTab').scroll_into_view_if_needed();capture(page,width,height,'terminal-settings')
                    page.locator('#termMainTab').click();geometry(page,width,'terminal main');capture(page,width,height,'terminal-main')
                    for key in ('webdav','github','cloudflare','monitor','editor','layout','help','advanced'):
                        navigate(page,f'[data-setting="{key}"]','#settingsNav','#settings')
                        geometry(page,width,key);capture(page,width,height,key)
                    assert not errors,(width,height,errors)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();worker.join(timeout=3)
    print('Mobile management populated layout passed')

if __name__=='__main__':main()
