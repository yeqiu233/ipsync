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
import netdisk_auth
import base64
import re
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
        def login_start(flow):
            flow.state='waiting'
            if flow.provider=='quark':flow.qr_content='https://su.quark.cn/4_eMHBJ?token=mock-challenge'
            else:flow.image=('image/png',base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aR0sAAAAASUVORK5CYII='))
        def login_poll(flow):
            if flow.state=='waiting':flow.state='scanned';return
            flow.credential='BDUSS=test-secret-token; STOKEN=test-session';flow.state='ready';flow.image=None
        def password_start(flow):
            flow.state='password'
            flow.password_key='MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCw++XkVzCAwt2B52M0Bya1hGJmnrYnANVstPEqaHeqKx3Oq7aRuunWjpHzRJCvHW5eQUFTHS/8B67ypS/v4yf/8iXEhFn+11seOCrq05unSk2YRPVpJOlLx0OxC7kut81Esjq9Et8Bj2uK7CGnAvbMnBVxg8iE7YsxCxoC18JIYQIDAQAB'
        def password_submit(flow,request):
            assert re.fullmatch(r'[0-9a-f]{256}',request['username_cipher'])
            assert re.fullmatch(r'[0-9a-f]{256}',request['password_cipher'])
            assert 'test-plain-password' not in str(request) and 'test-plain-account' not in str(request)
            flow.state='ready';flow.credential='SSON=encrypted-login-session'
        def openlist_refresh(client):
            assert client.cfg['refresh_token']=='mock-refresh-token'
            client.cfg.update(credential='mock-access-token',refresh_token='rotated-refresh-token',expires_at=0)
            return client.cfg
        try:
            with patch.object(netdisk_auth.Flow,'start',login_start),patch.object(netdisk_auth.Flow,'poll',login_poll),patch.object(netdisk_auth.Flow,'start_password',password_start),patch.object(netdisk_auth.Flow,'submit_password',password_submit),patch.object(netdisk.Client,'refresh_openlist',openlist_refresh),patch.object(netdisk.Client,'list',list_files),patch.object(netdisk.Client,'mkdir',mkdir),patch.object(netdisk.Client,'mutate',mutate),sync_playwright() as p:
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
                assert not dlg.get_by_text('下载授权助手').count()
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_disabled()
                # The real QR SVG renderer runs locally for Quark, and cancel
                # discards the server-side temporary state before a new login.
                assert dlg.locator('.netdiskOpenlistPanel').is_visible()
                assert dlg.locator('.netdiskOpenlistPanel a').get_attribute('href').startswith('https://api.oplist.org/#')
                dlg.locator('.netdiskForm select').first.select_option('quark')
                dlg.get_by_role('button',name='扫码登录',exact=True).click()
                dlg.locator('.netdiskQrImage svg path').wait_for(state='attached')
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_disabled()
                dlg.get_by_role('button',name='取消登录',exact=True).click()
                dlg.get_by_text('已取消扫码。',exact=True).wait_for()
                dlg.locator('.netdiskForm select').first.select_option('baidu')
                dlg.locator('.netdiskForm select').nth(1).select_option('cookie')
                dlg.get_by_role('button',name='扫码登录',exact=True).click()
                qr=dlg.locator('.netdiskQrImage img')
                qr.wait_for(state='visible')
                assert qr.get_attribute('src').startswith('/api/netdisk/login-qr/')
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_disabled()
                dlg.get_by_text('已扫码，请在手机上确认登录。',exact=False).wait_for()
                dlg.get_by_text('登录已确认，网盘连接验证成功。请保存连接。',exact=True).wait_for()
                assert dlg.locator('.netdiskManualAuth input').input_value()==''
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_enabled()
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('百度网盘',exact=True).wait_for()
                assert 'test-secret-token' not in page.locator('#netdiskConnections').inner_text()
                saved=next(iter(netdisk.records(console).values()))
                assert saved['auth_mode']=='cookie' and saved['user_agent']==netdisk_auth.UA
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
                # Default Baidu OpenList flow: a public refresh token is
                # entered once; neither access nor refresh token appears in the listing.
                page.locator('#netdiskAdd').click()
                dlg=page.locator('dialog[open].netdiskDialog')
                dlg.locator('.netdiskForm input').first.fill('百度公共授权')
                dlg.locator('.netdiskOpenlistPanel input').fill('mock-refresh-token')
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('百度公共授权',exact=True).wait_for()
                entry=next(x for x in netdisk.records(console).values() if x['label']=='百度公共授权')
                assert entry['auth_mode']=='openlist' and entry['refresh_token']=='rotated-refresh-token'
                assert 'mock-access-token' not in page.locator('#netdiskConnections').inner_text()
                # Real JSEncrypt browser entry point; only RSA ciphertext
                # reaches the server, not the account or password.
                page.locator('#netdiskAdd').click()
                dlg=page.locator('dialog[open].netdiskDialog')
                dlg.locator('.netdiskForm select').first.select_option('tianyi')
                dlg.get_by_role('button',name='账号密码登录',exact=True).click()
                dlg.locator('.netdiskPasswordPanel input').first.fill('test-plain-account')
                dlg.locator('.netdiskPasswordPanel input').nth(1).fill('test-plain-password')
                dlg.get_by_role('button',name='登录并获取登录态',exact=True).click()
                dlg.get_by_text('登录已确认，网盘连接验证成功。请保存连接。',exact=True).wait_for()
                assert dlg.locator('.netdiskPasswordPanel input').first.input_value()==''
                assert dlg.locator('.netdiskPasswordPanel input').nth(1).input_value()==''
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('天翼云盘',exact=True).wait_for()
                assert not any('test-plain' in str(x) for x in netdisk.records(console).values())
                page.locator('[data-view="filesView"]').click()
                page.locator('#fmNetdisk').wait_for(state='visible')
                assert not errors,errors
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close()

if __name__=='__main__':main()
