"""Actual standalone editor HTML/JS/CSS with a synthetic document API.
Exercises narrow workspace, accessible overflow actions, diff and Markdown resizing.
No external document server or provider account is needed.
"""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
import json

STATIC=Path(__file__).resolve().parents[1]/'app'/'static'

def main():
    with sync_playwright() as p:
        opts={'args':['--no-sandbox','--disable-dev-shm-usage']}
        if not Path(p.chromium.executable_path).exists() and Path('/usr/lib/chromium/chromium').exists():opts['executable_path']='/usr/bin/chromium'
        browser=p.chromium.launch(**opts)
        for width,height in [(390,844),(768,1024),(844,390)]:
            ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=True,is_mobile=True,device_scale_factor=1)
            page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            fixture={'name':'移动端测试文档.md','text':'# Markdown\n\n内容和长文本。\n\n| A | B |\n|---|---|\n| 1 | 2 |'}
            def route_handler(route):
                req=route.request;path=urlsplit(req.url).path
                if path=='/editor/text':
                    route.fulfill(status=200,content_type='text/html; charset=utf-8',body=(STATIC/'external-editor.html').read_text(encoding='utf-8'));return
                if path=='/api/editors':
                    action=req.post_data_json.get('action')
                    if action=='status':value={'name':fixture['name'],'status':'已打开，等待保存','finished':False}
                    elif action=='text':value={**fixture,'encoding':'utf-8'}
                    elif action=='settings':value={'monaco_ready':False,'assets':{}}
                    elif action=='render_markdown':value={'html':'<h1 data-md-line="0">Markdown</h1><p data-md-line="2">内容</p>'}
                    elif action=='close':value={'ok':True}
                    else:raise AssertionError(action)
                    route.fulfill(status=200,content_type='application/json',body=json.dumps(value,ensure_ascii=False));return
                if path.startswith('/') and '/' not in path[1:]:
                    file=STATIC/path[1:]
                    if file.is_file():
                        ct='text/css' if file.suffix=='.css' else 'application/javascript' if file.suffix=='.js' else 'image/svg+xml'
                        route.fulfill(status=200,content_type=ct,body=file.read_bytes());return
                route.fulfill(status=404,body='')
            page.route('**/*',route_handler)
            page.goto('http://ipsync.test/editor/text#'+'A'*43)
            page.locator('#save').wait_for(state='visible')
            page.locator('#workspace.split').wait_for(state='visible')
            page.wait_for_function("()=>document.querySelector('#preview h1')?.textContent==='Markdown'")
            rect=page.evaluate("()=>({body:document.body.getBoundingClientRect().width,root:document.documentElement.scrollWidth,bar:document.querySelector('#workbar').scrollWidth,client:document.querySelector('#workbar').clientWidth,editor:document.querySelector('#editor').getBoundingClientRect().width})")
            assert rect['body']<=width+2 and rect['root']<=width+2 and rect['bar']<=rect['client']+2 and rect['editor']<=width+2,(width,height,rect)
            assert page.locator('#save').is_visible() and page.locator('#close').is_visible()
            divider=page.locator('#mdDivider');assert divider.get_attribute('aria-orientation')=='horizontal'
            before=divider.get_attribute('aria-valuenow');divider.focus();divider.press('ArrowDown')
            assert int(divider.get_attribute('aria-valuenow'))>int(before)
            page.locator('#moreToggle').click()
            assert page.locator('#moreMenu #diff').is_visible()
            page.locator('#diff').click()
            d=page.locator('dialog.editorDiff[open]');d.wait_for(state='visible')
            box=d.bounding_box();assert box and box['x']>=-1 and box['y']>=-1 and box['x']+box['width']<=width+2 and box['y']+box['height']<=height+2,(width,height,box)
            d.get_by_role('button',name='关闭',exact=True).click()
            page.locator('#statusToggle').click()
            status=page.locator('#statusPanel[open]');status.wait_for(state='visible')
            box=status.bounding_box();assert box and box['width']<=width+1 and box['height']<=height+1
            page.locator('#dismissStatus').click()
            assert not errors,(width,height,errors)
            ctx.close()
        browser.close()
    print('Mobile standalone editor: 390/768/844px width, short landscape, Markdown split, overflow actions and modal fit passed')

if __name__=='__main__':main()
