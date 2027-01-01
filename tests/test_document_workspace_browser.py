"""Real file-manager document opening, visible modeless geometry and safe multi-tab save."""
from pathlib import Path
from urllib.parse import urlsplit
import sys
import os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from test_webui import WebTests

def main():
    case = WebTests()
    case.setUp()
    try:
        local = case.data / 'local-tables'
        local.mkdir(exist_ok=True)
        (local / 'hello.txt').write_bytes(b'synthetic TXT content\r\nsynthetic TXT content')
        (local / 'sheet.csv').write_text('name,value\nfoo,foo', encoding='utf-8')
        (local / '.env').write_text('SAMPLE=example', encoding='utf-8')
        def route(r):
            u = urlsplit(r.request.url)
            path = u.path + ('?' + u.query if u.query else '')
            response = case.post(path, r.request.post_data_json) if r.request.method == 'POST' else case.get(path)
            headers = {k: v for k, v in response.headers.items()
                       if k.lower() not in ('content-encoding', 'content-length', 'transfer-encoding', 'connection', 'server', 'date')}
            r.fulfill(status=response.status_code, headers=headers, body=response.content)
        with sync_playwright() as pw:
            opts = {'args': ['--no-sandbox', '--disable-dev-shm-usage']}
            if os.getenv('IPSYNC_CHROMIUM'):
                opts['executable_path'] = os.environ['IPSYNC_CHROMIUM']
            elif not Path(pw.chromium.executable_path).exists() and Path('/usr/lib/chromium/chromium').exists():
                opts['executable_path'] = '/usr/bin/chromium'
            browser = pw.chromium.launch(**opts)
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.route('http://ipsync.test/**', route)
            page.goto('http://ipsync.test/', wait_until='domcontentloaded')
            page.locator('[data-view=filesView]').first.click()
            page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='本地').first.click()
            page.locator('[data-fm-id="fmConnectionList"] .fmConnectionPick').filter(has_text='本地表格').first.click()
            name=page.locator('.fmFileName').filter(has_text='hello.txt').first
            name.click()
            assert page.locator('.fileTabWorkspace[open]').count()==0
            page.wait_for_timeout(500)
            name.dblclick()
            workspace = page.locator('.fileTabWorkspace[open]')
            page.locator('.fileTabNativeEditor .CodeMirror').wait_for(state='visible')
            box = workspace.bounding_box()
            assert box and box['x'] >= 0 and box['y'] >= 0 and box['x'] + box['width'] <= 1441 and box['y'] + box['height'] <= 901, box
            assert page.locator('iframe.fileTabFrame').count() == 0
            assert not page.locator('.fileTabNativeEditor .fileWorkspaceHeader').is_visible()
            assert page.locator('.fileTabWindowHeader').count() == 0
            assert page.locator('.dialogWindowBar .fileTabMinimize').is_visible()
            assert page.locator('.fileTabWindowPath').text_content() == 'hello.txt'
            assert page.locator('.fileTabWindowPath').is_visible()
            assert not page.locator('.fileTabWindowTitle').is_visible()
            assert page.locator('.fileTabNativeEditor .fileWorkspaceFooter .fileWorkspaceBadge').is_visible()
            page.locator('.fileTabMinimize').click()
            page.locator('.fmFileName').filter(has_text='.env').first.dblclick()
            page.locator('.fileTab.active').get_by_text('.env', exact=True).wait_for()
            assert page.locator('.fileTab').count() == 2
            assert page.locator('.fileTabWindowPath').text_content() == '.env'
            page.locator('.fileTabPane:not([hidden]) .CodeMirror').wait_for()
            assert 'SAMPLE=example' in page.locator('.fileTabPane:not([hidden])').inner_text()
            page.locator('.fileTabSelect').filter(has_text='hello.txt').click()
            assert page.locator('.fileTabWindowPath').text_content() == 'hello.txt'
            assert page.locator('.fileTabWindowPath').is_visible()
            assert not page.locator('.fileTabWindowTitle').is_visible()
            page.locator('.fileTabPane:not([hidden])').get_by_role('button', name='替换', exact=True).click()
            search = page.locator('.fileSearchDialog[open]')
            assert not search.locator('.dialogWindowCaption').is_visible()
            search.get_by_label('查找内容', exact=True).fill('synthetic TXT content')
            search.get_by_label('替换为', exact=True).fill('updated synthetic')
            search.get_by_role('button', name='查找全部', exact=True).click()
            assert search.locator('.fileSearchResult').count() == 2
            search.get_by_role('button', name='全部替换', exact=True).click()
            search.get_by_role('button', name='关闭', exact=True).click()
            page.locator('.fileTabPane:not([hidden])').get_by_role('button', name='保存文件', exact=True).click()
            page.locator('.fileTab').nth(1).wait_for(state='detached')
            assert (local / 'hello.txt').read_bytes() == b'updated synthetic\r\nupdated synthetic'
            page.locator('.fileTabMinimize').click()
            page.locator('.fmFileName').filter(has_text='sheet.csv').first.dblclick()
            pane = page.locator('.fileTabPane:not([hidden])')
            pane.get_by_role('button', name='替换', exact=True).click()
            search = page.locator('.fileSearchDialog[open]')
            assert not search.locator('.dialogWindowCaption').is_visible()
            search.get_by_label('查找内容', exact=True).fill('foo')
            search.get_by_label('替换为', exact=True).fill('bar')
            search.get_by_role('button', name='全部替换', exact=True).click()
            search.get_by_role('button', name='关闭', exact=True).click()
            pane.get_by_role('button', name='保存文件', exact=True).click()
            page.locator('.fileTab').nth(1).wait_for(state='detached')
            assert (local / 'sheet.csv').read_text(encoding='utf-8') == 'name,value\nbar,bar'
            assert not errors, errors
            browser.close()
    finally:
        case.doCleanups()
    print('Document workspace: TXT and CSV search/replace, .env, tabs and save passed')

if __name__ == '__main__':
    main()
