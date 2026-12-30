"""Browser regression: task picker uses the selected NAS WebDAV group."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui
from test_nas_protocols import ftp_server,make_config,call
import server_storage as ss

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        root=case.data/'nas';root.mkdir();(root/'目录').mkdir()
        (root/'目录'/'result.csv').write_text('IP,Country\n8.8.8.8,US\n')
        with ftp_server(root) as port:
            linked=call(case,'/api/server-connections',{'action':'save','config':{**make_config('ftp',port),'label':'郑州','webdav_profile':'default'}})['id']
            standalone=call(case,'/api/server-connections',{'action':'save','config':{**make_config('ftp',port),'label':'老家'}})['id']
            call(case,'/api/server-connections',{'action':'save','config':{**make_config('ftp',port),'label':'真正服务器','category':'server'}})
            public=case.get('/api/config').json();config=public['config'];task=config['tasks'][0]
            task['source']='server://'+linked+'/目录/result.csv';task['webdav_profile']='default'
            call(case,'/api/config',{'revision':public['revision'],'config':config,'credentials':{}})
            def route(r):
                u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
                response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
                r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1440,'height':900})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg&&taskWebdavAliases.length===2")
                page.evaluate("()=>openTaskEditor('sync',cfg.tasks[0])")
                dialog=page.locator('dialog.taskSettingsDialog[open]')
                group=dialog.locator('.syncIdentityGrid select').nth(1)
                expect(group.locator('option').filter(has_text='郑州 · FTP')).to_have_count(1)
                expect(group.locator('option').filter(has_text='老家 · FTP')).to_have_count(1)
                dialog.locator('.pathField').first.get_by_role('button',name='浏览',exact=True).click()
                picker=page.locator('dialog.sharedFilePicker[open]')
                expect(picker.get_by_text('result.csv',exact=True)).to_be_visible()
                picker.get_by_text('result.csv',exact=True).dblclick()
                expect(dialog.get_by_label('源文件路径',exact=True)).to_have_value('/目录/result.csv')
                # Other saved NAS protocols are still a WebDAV group, not a server.
                dialog.locator('.pathField').first.get_by_role('button',name='服务器',exact=True).click()
                picker=page.locator('dialog.sharedFilePicker[open]')
                expect(picker.locator('select option')).to_have_count(1)
                expect(picker.locator('select option').first).to_have_text('真正服务器 · FTP')
                page.keyboard.press('Escape')
                group.select_option('p'+standalone)
                dialog.locator('.pathField').first.get_by_role('button',name='浏览',exact=True).click()
                picker=page.locator('dialog.sharedFilePicker[open]')
                expect(picker.get_by_text('result.csv',exact=True)).to_be_visible()
                picker.get_by_text('result.csv',exact=True).dblclick()
                expect(dialog.get_by_label('源文件路径',exact=True)).to_have_value('/目录/result.csv')
                assert not errors,errors
                browser.close()
            ss.clear_manual_pool(case.console,close=True)
    finally:case.doCleanups()
    print('Browser: legacy URI, WebDAV aliases, true server picker, and standalone alias passed')
if __name__=='__main__':main()
