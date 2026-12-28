"""Exercise the real netdisk settings page and direct-drive file dialog."""
from pathlib import Path
import shutil
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import webui
import netdisk
import yaml

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp)
        cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        cfg['tasks']=[];cfg['dns_tasks']=[]
        source=data/'config.yaml';source.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=webui.Console(source,data)
        server=ThreadingHTTPServer(('127.0.0.1',0),webui.make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        files=[{'name':'原文件.txt','path':'原文件.txt','id':'101','directory':False,'size':3,'modified':None}]
        def list_files(client,path):
            return list(files) if not path else []
        def mkdir(client,path):
            files.append({'name':path,'path':path,'id':'102','directory':True,'size':None,'modified':None})
        def mutate(client,action,p,item_id,target=None):
            for i,row in enumerate(files):
                if row['id']==item_id and row['path']==p:
                    if action=='delete':files.pop(i)
                    else:files[i]={**row,'path':target,'name':target}
                    return {'submitted':True}
            raise AssertionError('unexpected mutation')
        try:
            with patch.object(netdisk.Client,'list',list_files),patch.object(netdisk.Client,'mkdir',mkdir),patch.object(netdisk.Client,'mutate',mutate),sync_playwright() as p:
                options={'args':['--no-sandbox','--disable-dev-shm-usage']}
                if not Path(p.chromium.executable_path).exists() and Path('/usr/lib/chromium/chromium').exists():options['executable_path']='/usr/bin/chromium'
                browser=p.chromium.launch(**options)
                ctx=browser.new_context(viewport={'width':1280,'height':850})
                assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                page=ctx.new_page();errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
                page.goto(url+'/',wait_until='domcontentloaded')
                page.locator('#settingsNav').click()
                page.locator('[data-setting="netdisk"]').click()
                page.locator('#netdiskTool').wait_for(state='visible')
                assert page.locator('#settingsNavChildren [data-setting]').evaluate_all('a=>a.map(b=>b.dataset.setting)')[:3]==['webdav','netdisk','github']
                page.locator('#netdiskAdd').click()
                dlg=page.locator('dialog[open].netdiskDialog')
                assert dlg.locator('input[data-netdisk-cookie]').get_attribute('data-netdisk-cookie')=='baidu'
                assert dlg.locator('a[download]').get_attribute('href')=='/api/netdisk/auth-helper.zip'
                assert dlg.locator('a[target=_blank]').get_attribute('href')=='https://pan.baidu.com/'
                # Exercise the extension's real DOM bridge on the production form.
                helper=(ROOT/'app/static/netdisk-auth-helper/popup.js').read_text(encoding='utf-8')
                inspect=helper[helper.index('function inspectForm('):helper.index('function fillForm(')]
                fill=helper[helper.index('function fillForm('):helper.index('function cookieHeader(')]
                info=page.evaluate('()=>{'+inspect+';return inspectForm();}')
                assert info['provider']=='baidu' and info['origin']==url
                # Load the real popup markup and script in Chromium with mocked
                # extension APIs. Disabled controls must become usable after
                # asynchronous detection without requiring a checkbox click.
                popup=ctx.new_page()
                popup_html=(ROOT/'app/static/netdisk-auth-helper/popup.html').read_text(encoding='utf-8')
                popup.set_content(popup_html.replace('<script src="popup.js"></script>',''))
                popup.evaluate("""info=>{
                    window.popupCalls=[];
                    window.mockChrome={
                        tabs:{query:async()=>[{id:7,url:info.origin+'/'}],
                              create:async input=>window.popupCalls.push(['login',input.url])},
                        scripting:{executeScript:async()=>[{result:info}]},
                        permissions:{request:async input=>{window.popupCalls.push(['permission',input.origins]);return false;}}
                    };
                }""",info)
                popup.add_script_tag(content='const chrome=window.mockChrome;\n'+helper)
                popup.locator('#login').click(timeout=3000)
                assert popup.evaluate('window.popupCalls')==[['login','https://pan.baidu.com/']]
                assert popup.locator('#import').is_disabled()
                popup.locator('#agree').check(timeout=3000)
                popup.locator('#import').click(timeout=3000)
                assert popup.locator('#status').get_attribute('role')=='status'
                popup.get_by_text('未授权读取该网盘登录态',exact=True).wait_for()
                assert popup.locator('#import').is_disabled()
                assert popup.evaluate('window.popupCalls')[1]==['permission',['https://pan.baidu.com/*']]
                popup.close()
                assert not page.evaluate('(info)=>{'+fill+';return fillForm({...info,nonce:"wrong"},"BDUSS=not-imported","Browser/1");}',info)
                assert page.evaluate('(info)=>{'+fill+';return fillForm(info,"BDUSS=test-secret-token; STOKEN=test-session","Browser/1");}',info)
                assert dlg.locator('input[type=password]').first.input_value()=='BDUSS=test-secret-token; STOKEN=test-session'
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('百度网盘',exact=True).wait_for()
                assert 'test-secret-token' not in page.locator('#netdiskConnections').inner_text()
                saved=next(iter(netdisk.records(console).values()))
                assert saved['auth_mode']=='cookie' and saved['user_agent']=='Browser/1'
                page.locator('#netdiskConnections').get_by_role('button',name='打开文件',exact=True).click()
                files_dlg=page.locator('dialog[open].netdiskFilesDialog');files_dlg.get_by_text('原文件.txt',exact=True).wait_for()
                files_dlg.get_by_role('button',name='新建文件夹',exact=True).click()
                prompt=page.locator('dialog[open].decisionDialog');prompt.locator('input').fill('新目录');prompt.get_by_role('button',name='创建',exact=True).click()
                files_dlg.get_by_role('button',name='📁 新目录',exact=True).wait_for()
                files_dlg.get_by_role('button',name='重命名',exact=True).first.click()
                prompt=page.locator('dialog[open].decisionDialog');prompt.locator('input').fill('新名字');prompt.get_by_role('button',name='保存',exact=True).click()
                files_dlg.get_by_text('新名字',exact=False).first.wait_for()
                # Verify direct file manager entry remains visible, and no page errors.
                files_dlg.get_by_role('button',name='关闭',exact=True).click()
                page.locator('[data-view="filesView"]').click()
                page.locator('#fmNetdisk').wait_for(state='visible')
                assert not errors,errors
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close()

if __name__=='__main__':main()
