"""The real netdisk control persists the backend policy and toolbar state."""
import os
from unittest.mock import patch
import netdisk as nd
import netdisk_renewal as renewal
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1280,'height':850});page.set_default_timeout(8000)
            page.route('http://ipsync.test/**',route)
            page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg")
            if not page.locator('[data-setting="netdisk"]').is_visible():page.locator('#settingsNav').click()
            page.locator('[data-setting="netdisk"]').click()
            b=page.locator('#netdiskRenewal')
            expect(b).to_have_text('自动续期 · 12h')
            assert page.locator('#netdiskRefreshAll + #netdiskRenewal + #netdiskAdd').count()==1
            # Save a fixture bound to its original account. Only the login
            # service is simulated; the web API, recovery worker and UI are real.
            cfg=nd.validate({'provider':'tianyi','label':'恢复测试','credential':'session=old-cookie'}, {},
                            login_credentials={'login_username':'fixture-user','login_password':'fixture-password'})
            cfg['workspace_revision']='a'*32;ident='a'*20
            nd.persist(case.console,{ident:cfg})
            manager=case.console.netdisk_renewal
            def probe(client):
                if client.cfg['credential']==cfg['credential']:raise nd.AuthExpired('expired')
                return {'ok':True}
            with patch.object(nd.Client,'connection_status',autospec=True,side_effect=probe),patch.object(renewal,'tianyi_login',return_value={**cfg,'credential':'session=fresh-cookie'}) as login:
                page.evaluate('loadNetdisks()')
                card=page.locator('[data-netdisk-id="'+ident+'"]')
                expect(card).to_be_visible()
                expect(card.locator('.netdiskCardStatus')).to_have_text('自动恢复中')
                manager.tick()
                page.evaluate('netdiskPollRenewal()')
                expect(card.locator('.netdiskCardStatus')).to_have_text('连接正常')
                assert login.call_count==1
            b.click()
            d=page.locator('dialog.netdiskRenewalDialog[open]')
            expect(d.get_by_label('启用后台自动续期')).to_be_checked()
            expect(d.get_by_label('检查间隔（小时）')).to_have_value('12')
            d.get_by_label('检查间隔（小时）').fill('24')
            d.get_by_role('button',name='保存',exact=True).click()
            expect(b).to_have_text('自动续期 · 24h')
            b.click();d.get_by_label('启用后台自动续期').uncheck()
            expect(d.get_by_label('检查间隔（小时）')).to_be_disabled()
            d.get_by_role('button',name='保存',exact=True).click()
            expect(b).to_have_text('自动续期 · 已关闭')
            r=case.post('/api/netdisk',{'action':'renewal_status'}).json()
            assert not r['enabled'] and r['hours']==24 and r['next_at'] is None
            migration=case.post('/api/config/migrate',{'action':'export','sections':['netdisk'],'include_secrets':False})
            assert migration.status_code==200,migration.text
            bundle=migration.json()['sections']
            assert bundle['netdisk']['renewal']=={'enabled':False,'hours':24}
            assert case.post('/api/netdisk',{'action':'renewal_save','enabled':True,'hours':8}).status_code==200
            revision=case.get('/api/config').json()['revision']
            restored=case.post('/api/config/migrate',{'action':'import','sections':['netdisk'],'data':bundle,'revision':revision,'confirm':True})
            assert restored.status_code==200,restored.text
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg")
            if not page.locator('#netdiskTool').is_visible():
                if not page.locator('[data-setting="netdisk"]').is_visible():page.locator('#settingsNav').click()
                page.locator('[data-setting="netdisk"]').click()
            expect(b).to_have_text('自动续期 · 已关闭')
            browser.close()
    finally:case.doCleanups()
    print('Browser: automatic recovery badge, default 12h, custom 24h, disable and reload passed')
if __name__=='__main__':main()
