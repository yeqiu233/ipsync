"""Verify the real connection form's compact layout and checkbox behavior."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
import test_webui

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            response=case.post(path,r.request.post_data_json) if r.request.method=='POST' else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            opts=dict(args=['--no-sandbox','--disable-dev-shm-usage'])
            if os.getenv('IPSYNC_CHROMIUM'):opts['executable_path']=os.environ['IPSYNC_CHROMIUM']
            browser=pw.chromium.launch(**opts)
            def open_form(page):
                page.route('http://ipsync.test/**',route)
                page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                page.set_default_timeout(8000)
                if page.locator('#navOpen').is_visible():
                    page.locator('#navOpen').click()
                    if not page.locator('[data-setting=webdav]').is_visible():page.locator('#settingsNav').click()
                    page.locator('[data-setting=webdav]').click()
                else:
                    page.locator('[data-view=filesView]').first.click()
                    page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='WebDAV').first.click()
                    page.locator('[data-fm-id="fmManageConnections"]').first.click()
                page.get_by_role('button',name='＋ 添加连接组',exact=True).first.click()
                page.locator('.webdavProtocolChooser').get_by_text('SMB',exact=True).click()
                d=page.locator('.serverEditDialog[open]')
                d.locator('[name=share]').wait_for()
                return d
            page=browser.new_page(viewport={'width':1440,'height':900})
            d=open_form(page);check=d.get_by_role('checkbox',name='允许外链分享与外部播放')
            check.scroll_into_view_if_needed();check.click()
            assert check.is_checked()
            css=check.evaluate("(e)=>({height:e.getBoundingClientRect().height,width:e.getBoundingClientRect().width,shadow:getComputedStyle(e).boxShadow})")
            assert css=={'height':16,'width':16,'shadow':'none'},css
            check.click();assert not check.is_checked()
            cards=d.locator('.serverFormCard')
            total=sum(cards.nth(i).bounding_box()['height'] for i in range(cards.count()))
            assert total<470,total
            assert all(cards.nth(i).evaluate('(e)=>e.scrollWidth<=e.clientWidth+1') for i in range(cards.count()))
            print('Desktop cards total height:',total,'checkbox:',css)
            assert d.bounding_box()['height']<=540
            page.screenshot(path='/tmp/ipsync-compact-desktop.png')
            # Same actual form at mobile dimensions.
            mobile=browser.new_page(viewport={'width':430,'height':900},has_touch=True,is_mobile=True)
            dm=open_form(mobile)
            cm=dm.get_by_role('checkbox',name='允许外链分享与外部播放')
            cm.scroll_into_view_if_needed()
            assert cm.bounding_box()['height']==16
            assert cm.locator('..').bounding_box()['height']>=36
            assert dm.locator('.externalEditorBody').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            print('Mobile checkbox label remains touch sized.')
            browser.close()
    finally:case.doCleanups()
if __name__=='__main__':main()
