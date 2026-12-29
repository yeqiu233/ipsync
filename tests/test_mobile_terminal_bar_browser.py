"""Authenticated console terminal-command bar: real rendering, navigation and key layout.

No SSH host or external commands are used. The pinned-xterm viewport/dispatch
regression separately exercises the terminal controller with a local fake session.
Set MOBILE_TERMBAR_VISUAL_DIR to write full-page and command bar PNG screenshots.
"""
from pathlib import Path
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
from test_mobile_console_browser import navigate, geometry
import yaml

ROOT=Path(__file__).resolve().parents[1]
KEYS=['Ctrl+C','Esc','Tab','Ctrl','Alt','←','↑','↓','→','Home','End','PgUp','PgDn','Backspace','/','-','|','~']

def capture(page,width,height,state):
    target=os.environ.get('MOBILE_TERMBAR_VISUAL_DIR')
    if not target:return
    root=Path(target);root.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=str(root/f'{width}x{height}-{state}.png'),animations='disabled')
    page.locator('.termCommandBar').screenshot(path=str(root/f'{width}x{height}-{state}-bar.png'),animations='disabled')

def layout(page,width,height,scale=1):
    result=page.evaluate("""()=>{
      const sel=s=>document.querySelector(s),q=e=>{const r=e.getBoundingClientRect();return {x:r.left,right:r.right,y:r.top,bottom:r.bottom,width:r.width,height:r.height}},r=s=>q(sel(s)),bar=sel('.termCommandBar'),input=sel('#termCommand'),keys=sel('#termKeyBar'),nav=sel('#navOpen');
      const controls=['#termQuick','#termCommand','#termSend','#termMoreKeys'].map(r);
      const keyRects=[...keys.querySelectorAll('.termCustomKey,.termBatchControl')].filter(e=>e.getClientRects().length).map(q);
      const overlap=(a,b)=>Math.min(a.right,b.right)-Math.max(a.x,b.x)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y)>1;
      return {bar:q(bar),keys:q(keys),controls,keysShown:!keys.hidden,keyRects,keyScroll:keys.scrollWidth,keyClient:keys.clientWidth,keyHeight:keys.clientHeight,keyScrollHeight:keys.scrollHeight,
       font:parseFloat(getComputedStyle(input).fontSize),hint:input.placeholder,title:input.title,label:input.getAttribute('aria-label'),
       nav:q(nav),navHidden:nav.hidden,navStyle:nav.style.left,header:r('#terminalView>.modulePageNav'),
       navOverlaps:[...sel('#terminalView>.modulePageNav').querySelectorAll('button')].filter(e=>e.getClientRects().length&&overlap(q(e),q(nav))).map(e=>e.textContent),
       topGap:controls[0].x-q(bar).x,endGap:q(bar).right-controls.at(-1).right};
    }""")
    assert result['bar']['width']<=width+1 and result['bar']['bottom']<=height+2,result
    assert result['bar']['x']>=-1 and result['bar']['right']<=width+1,result
    assert result['hint']=='输入命令' and '不会自动执行' in result['title'] and '不会自动执行' in result['label'],result
    assert 12<=result['font']<=14*scale+0.2,result
    controls=result['controls']
    assert controls[1]['width']>=100 and controls[2]['width']>=28 and controls[3]['width']>=40,result
    assert all(abs(c['y']-controls[0]['y'])<=1 for c in controls),result
    assert all(a['right']<=b['x']+1 for a,b in zip(controls,controls[1:])),result
    assert result['topGap']<=8 and result['endGap']<=8,result
    if not result['navHidden'] and not result['navStyle']:
        assert result['nav']['bottom']<=result['header']['bottom']+3 and not result['navOverlaps'],result
    if result['keysShown']:
        # Entire second row available to keys, without a reserved menu/toggle strip.
        assert abs(result['keys']['x']-controls[0]['x'])<=1 and abs(result['keys']['right']-controls[-1]['right'])<=1,result
    return result

def key_reachable(page):
    bar=page.locator('#termKeyBar')
    assert bar.locator('.termCustomKey').count()==len(KEYS)
    for name in KEYS:
        key=bar.get_by_role('button',name=name,exact=True)
        key.scroll_into_view_if_needed()
        assert key.is_visible()
        assert key.evaluate("""e=>{const r=e.getBoundingClientRect(),hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return hit===e||e.contains(hit)}"""),name

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        cfg['tasks']=[];cfg['dns_tasks']=[];cfg['monitor']['process_on_start']=False
        config=data/'config.yaml';config.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=Console(config,data);server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'));worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        url=f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height in ((320,568),(360,740),(379,729),(390,844),(430,932),(844,390)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    navigate(page,'[data-view="terminalView"]',None,'#terminalView')
                    page.locator('#termMainTab').click();page.locator('#termKeyBar .termCustomKey').first.wait_for()
                    scale=1.15 if width==320 else 1
                    if scale!=1:page.evaluate("(scale)=>document.documentElement.style.setProperty('--system-font-scale',String(scale))",scale)
                    # Ensure each run begins compact even when the console shares the previous setting.
                    toggle=page.locator('#termMoreKeys')
                    if page.locator('#termKeyBar').evaluate("e=>e.classList.contains('termKeysHidden')"):toggle.click()
                    elif not page.locator('#termKeyBar').evaluate("e=>e.classList.contains('keysCollapsed')"):toggle.click();toggle.click()
                    geometry(page,width,'terminal command bar')
                    page.wait_for_timeout(150)
                    compact=layout(page,width,height,scale);assert not compact['navStyle'];capture(page,width,height,'compact')
                    print(width,'compact',compact['bar'],compact['controls'][1],compact['font'],flush=True)
                    if toggle.get_attribute('data-key-action')=='expand':
                        toggle.click();page.wait_for_function("()=>document.getElementById('termMoreKeys').dataset.keyAction==='hide'")
                        result=layout(page,width,height,scale)
                        assert result['keyScroll']<=result['keyClient']+1,result
                        assert all(r['x']>=result['keys']['x']-1 and r['right']<=result['keys']['right']+1 for r in result['keyRects']),result
                        if width>=360 and width<560:
                            assert result['keyScrollHeight']<=result['keyHeight']+1,result
                            row_right={}
                            for rect in result['keyRects']:
                                row_right[round(rect['y'])]=max(row_right.get(round(rect['y']),0),rect['right'])
                            assert len(row_right)==3 and all(abs(v-result['keys']['right'])<=1 for v in row_right.values()),(width,row_right,result)
                        capture(page,width,height,'expanded')
                        key_reachable(page)
                        page.locator('#termKeyBar').evaluate('e=>e.scrollTop=0')
                        print(width,'expanded',result['keys'],result['keyScrollHeight'],flush=True)
                    else:
                        # If all keys fit in landscape compact mode, expansion is unnecessary.
                        key_reachable(page)
                    toggle.click();assert toggle.get_attribute('data-key-action')=='show'
                    hidden=layout(page,width,height,scale);assert not hidden['keysShown'] and hidden['bar']['height']<=44,hidden
                    capture(page,width,height,'hidden')
                    toggle.click();assert page.locator('#termKeyBar').is_visible()
                    # The input accepts text without executing on entry or selection.
                    page.locator('#termCommand').fill('echo harmless-local-input')
                    assert page.locator('#termCommand').input_value()=='echo harmless-local-input'
                    page.locator('#termCommand').fill('')
                    if width==379:
                        # Simulate a shorter visual viewport with software keyboard style active.
                        page.set_viewport_size({'width':width,'height':390})
                        page.evaluate("()=>document.documentElement.dataset.mobileKeyboard=''")
                        page.wait_for_timeout(100)
                        short=layout(page,width,390,scale);assert short['bar']['bottom']<=392
                        if toggle.get_attribute('data-key-action')=='expand':
                            toggle.click();layout(page,width,390,scale);key_reachable(page);capture(page,width,390,'keyboard-expanded')
                        page.evaluate("()=>delete document.documentElement.dataset.mobileKeyboard")
                        page.set_viewport_size({'width':width,'height':height})
                    if width==844:
                        # Drag the actual floating button and verify it is not reset by the terminal dock.
                        nav=page.locator('#navOpen');b=nav.bounding_box()
                        page.mouse.move(b['x']+b['width']/2,b['y']+b['height']/2);page.mouse.down();page.mouse.move(40,160,steps=6);page.mouse.up()
                        actual=nav.evaluate("e=>[e.style.left,e.style.top]");assert all(actual),actual
                        toggle.click();assert nav.evaluate("e=>[e.style.left,e.style.top]")==actual
                        # Restore this test fixture's shared setting, not a user's configuration.
                        page.evaluate("()=>{localStorage.removeItem('ipsync.navFloatPosition');window.dispatchEvent(new Event('ipSharedDisplayLoaded'))}")
                    assert not errors,(width,height,errors)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();worker.join(timeout=3)
    print('Mobile terminal command bar passed: six phone widths, expanded/hidden keys, short viewport and dragged navigation.')

if __name__=='__main__':main()
