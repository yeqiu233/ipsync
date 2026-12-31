"""Two-level exchange/Unified NAS routing and upload resizing in production UI."""
import os
from urllib.parse import urlsplit
from contextlib import ExitStack
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
import test_webui
from test_nas_protocols import ftp_server,make_config,call
import server_storage as ss

def check_delete(browser):
    page=browser.new_page(viewport={'width':1000,'height':700})
    page.set_content('<main></main>')
    ui=(Path(__file__).resolve().parents[1]/'app/static/ui.js').read_text()
    modal=ui[ui.index('function editorModal('):ui.index('function editorField(')]
    delete=ui[ui.index('async function fmDelete()'):ui.index("on('fmReload',fmReload)")]
    page.add_script_tag(content="""
    const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
    const button=(text,fn,cls)=>{const b=el('button',text,cls);b.onclick=fn;return b;};
    const uiLayoutHash=()=>1,notice=()=>{},fmWorking=fn=>fn(),fmLoad=async()=>{},fmSupportsRecycle=()=>true,fmDeleteTargets=x=>x,fmRenderRows=()=>{},fmMessage=()=>{},fmFormatSize=x=>x+' B',fmButtons=()=>{};
    const operations=[];let confirmResult=false;
    const fmState={scope:{service:'server',profile_id:'host'},selected:new Set(['sample.txt']),ready:true,busy:false,folder:''};
    const fmChosen=()=>[{name:'sample.txt',path:'sample.txt',directory:false}];
    const ssh={rmrfProfile:'host',rmrfPlan:async(scope,items)=>{operations.push('rmrf_plan');return {count:1,token:'fixture-token',items};},rmrfDelete:async()=>{operations.push('rmrf_delete');return {count:1};}};
    async function uiConfirm(){operations.push('confirm');return confirmResult;}
    async function fmCall(action,scope,obj){operations.push(action);return {count:1,token:'ordinary',bytes:10,large:false};}
    """+modal+delete)
    page.evaluate("()=>{window.task=fmDelete()}")
    dlg=page.locator('dialog.fmDeleteDialog[open]')
    expect(dlg.locator('[data-rmrf] input')).to_be_checked()
    dlg.get_by_role('button',name='rm -rf 删除',exact=True).click()
    page.evaluate('window.task')
    assert page.evaluate('operations')==['rmrf_plan','confirm']
    page.evaluate("()=>{operations.length=0;confirmResult=true;window.task=fmDelete()}")
    dlg.locator('input').first.check()
    dlg.get_by_role('button',name='检查所选项目').click()
    dlg.get_by_role('button',name='移入回收站').click()
    page.evaluate('window.task')
    assert page.evaluate('operations')==['rmrf_plan','workspace_delete_plan','workspace_recycle']
    page.close()

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        root=case.data/'nas';root.mkdir();(root/'sample.txt').write_text('fixture');(root/'folder'/'child').mkdir(parents=True);(root/'folder'/'child'/'nested.txt').write_text('nested');(root/'folder'/'inner.txt').write_text('inner')
        with ExitStack() as stack:
            port=stack.enter_context(ftp_server(root))
            stack.callback(ss.clear_manual_pool,case.console,close=True)
            linked=call(case,'/api/server-connections',{'action':'save','config':{**make_config('ftp',port),'label':'朋友','webdav_profile':'default'}})['id']
            other=call(case,'/api/server-connections',{'action':'save','config':{**make_config('ftp',port),'label':'老家'}})['id']
            server=call(case,'/api/server-connections',{'action':'save','config':{**make_config('ftp',port),'label':'真正服务器','category':'server'}})['id']
            requests=[]
            def route(r):
                u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
                obj=r.request.post_data_json if r.request.method=='POST' else None
                if obj:requests.append((u.path,obj))
                response=case.post(path,obj) if obj is not None else case.get(path)
                r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(8000)
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg&&taskWebdavAliases.length===2")
                page.evaluate("()=>{void fmExchangeDialog()}")
                dlg=page.locator('dialog.fmExchangeDialog[open]');left=dlg.locator('.fmExchangePane').first
                types=left.get_by_label('左侧空间存储类型');spaces=left.get_by_label('左侧空间存储空间')
                expect(types.locator('option')).to_have_text(['WebDAV','GitHub','服务器','本地','网盘'])
                expect(types).to_have_value('webdav')
                expect(spaces.locator('option')).to_have_text(['朋友 · FTP','老家 · FTP'])
                expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
                right=dlg.locator('.fmExchangePane').nth(1)
                expect(right.get_by_text('sample.txt',exact=True)).to_be_visible()
                query=left.get_by_label('左侧空间目录路径或搜索')
                expect(left.get_by_role('button',name='后退',exact=True)).to_have_count(0)
                expect(left.get_by_role('button',name='前进',exact=True)).to_have_count(0)
                for pane in (left,right):
                    assert pane.locator('.fmExchangeNavIcons button').count()==2
                    layout=pane.evaluate("""e=>{const r=e.querySelector('.fmExchangePath'),a=[...r.querySelectorAll('button,input')].map(n=>n.getBoundingClientRect()),c=e.querySelector('.fmExchangeCrumbTrail').getBoundingClientRect();return {sameRow:a.every(x=>Math.abs(x.top-a[0].top)<2),under:c.top>=r.getBoundingClientRect().bottom&&c.height<=22,plain:getComputedStyle(e.querySelector('.fmExchangeCrumbTrail')).borderTopWidth==='0px'}}""")
                    assert all(layout.values()),layout
                list_calls=lambda:len([x for path,x in requests if path=='/api/storage/files' and x.get('action')=='list'])
                before=list_calls();query.fill('sample');expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
                expect(left.get_by_text('folder',exact=True)).to_have_count(0);query.press('Enter');assert list_calls()==before
                query.fill('folder/child');left.get_by_role('button',name='打开',exact=True).click()
                expect(left.get_by_text('nested.txt',exact=True)).to_be_visible();expect(query).to_have_value('');expect(left.locator('.fmExchangeCrumbTrail [aria-current=location]')).to_have_text('child')
                expect(right.get_by_text('sample.txt',exact=True)).to_be_visible()
                left.locator('.fmTransferCrumbs').get_by_role('button',name='folder',exact=True).click();expect(left.get_by_text('inner.txt',exact=True)).to_be_visible()
                expect(left.get_by_role('button',name='前进',exact=True)).to_have_count(0)
                left.get_by_role('button',name='返回根目录',exact=True).click();expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
                left.get_by_role('button',name='刷新目录',exact=True).click();expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
                expect(left.get_by_role('button',name='前进',exact=True)).to_have_count(0)
                # The panels end exactly three pixels above the footer at both window heights.
                def geometry():
                    return dlg.evaluate("""d=>{const grid=d.querySelector('.fmExchangeGrid').getBoundingClientRect(),foot=d.querySelector('.externalEditorFoot').getBoundingClientRect(),lists=[...d.querySelectorAll('.fmExchangeList')].map(x=>x.getBoundingClientRect());return {gap:foot.top-grid.bottom,listHeight:lists[0].height,otherHeight:lists[1].height,countGap:d.querySelector('.fmExchangeCount').getBoundingClientRect().top-lists[0].bottom}}""")
                page.wait_for_function("()=>{const d=document.querySelector('.fmExchangeDialog[open]'),g=d.querySelector('.fmExchangeGrid').getBoundingClientRect(),f=d.querySelector('.externalEditorFoot').getBoundingClientRect();return Math.abs(f.top-g.bottom-3)<1}")
                first=geometry();assert abs(first['listHeight']-first['otherHeight'])<1 and 0<=first['countGap']<=8,first
                if os.environ.get('IPSYNC_EXCHANGE_SHOT'):dlg.screenshot(path=os.environ['IPSYNC_EXCHANGE_SHOT'])
                dlg.get_by_role('button',name='最大化或还原弹窗').click()
                page.wait_for_function("(h)=>document.querySelector('.fmExchangeDialog[open] .fmExchangeList').getBoundingClientRect().height>h+20",arg=first['listHeight'])
                second=geometry();assert abs(second['gap']-3)<1 and abs(second['listHeight']-second['otherHeight'])<1 and 0<=second['countGap']<=8,second
                page.set_viewport_size({'width':390,'height':820})
                page.wait_for_function("()=>{const p=[...document.querySelectorAll('.fmExchangeDialog[open] .fmExchangePane')].map(x=>x.getBoundingClientRect());return p[1].y>=p[0].bottom&&Math.abs(p[1].x-p[0].x)<1}")
                assert dlg.locator('.externalEditorBody').evaluate('e=>e.scrollWidth<=e.clientWidth+2')
                page.set_viewport_size({'width':1440,'height':900})
                types.select_option('server');expect(spaces.locator('option')).to_have_text(['真正服务器 · FTP'])
                expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
                assert any(p=='/api/storage/files' and x.get('action')=='list' and x.get('service')=='server' and x.get('profile_id')==server for p,x in requests)
                types.select_option('netdisk');expect(spaces.locator('option')).to_have_text(['暂无可用空间'])
                expect(left.get_by_text('sample.txt',exact=True)).to_have_count(0)
                types.select_option('webdav');expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
                page.keyboard.press('Escape')
                page.locator('#unifiedSidebarNav').click()
                page.locator('[data-view="unifiedOnewayView"]').click()
                page.locator('#unifiedTaskManage').click()
                page.locator('#unifiedAdd').click()
                dlg=page.locator('dialog.modernUnifiedDialog[open]');source=dlg.locator('.unifiedEndpointForm').first
                types=source.locator('select').nth(0);spaces=source.locator('select').nth(1)
                types.select_option('webdav');expect(spaces.locator('option')).to_have_text(['朋友 · FTP','老家 · FTP'])
                spaces.select_option(linked)
                source.get_by_role('button',name='浏览',exact=True).click()
                picker=page.locator('dialog.sharedFilePicker[open]')
                expect(picker.get_by_text('sample.txt',exact=True)).to_be_visible()
                assert any(p=='/api/unified-sync' and x.get('action')=='browse' and x['endpoint']['service']=='server' and x['endpoint']['profile_id']==linked for p,x in requests)
                page.keyboard.press('Escape')
                types.select_option('server');expect(spaces.locator('option')).to_have_text(['真正服务器 · FTP'])
                page.keyboard.press('Escape')
                page.locator('[data-view="filesView"]').click()
                page.wait_for_function("()=>[...fmWindows.values()].some(w=>w.controller.state.connections&&!w.controller.state.busy)")
                page.evaluate("async id=>{const w=[...fmWindows.values()][0];await w.controller.selectServer(w.controller.state.connections.server.find(c=>c.id===id))}",linked)
                page.wait_for_function("()=>[...fmWindows.values()].some(w=>w.controller.state.ready&&!w.controller.state.busy)")
                page.locator('[data-fm-id="fmUpload"]').first.click()
                dlg=page.locator('dialog.fmUploadDialog[open]');zone=dlg.locator('.fmUploadZone');grip=dlg.locator('.fmUploadZoneGrip')
                before=zone.bounding_box();g=grip.bounding_box()
                page.mouse.move(g['x']+g['width']/2,g['y']+g['height']/2);page.mouse.down();page.mouse.move(g['x']+g['width']/2,g['y']+g['height']/2+75,steps=5);page.mouse.up()
                assert zone.bounding_box()['height']>before['height']+50
                # Expand the actual window: the selected-file list now follows.
                dlg.get_by_role('button',name='最大化或还原弹窗').click()
                assert dlg.locator('.fmTransferList').bounding_box()['height']>220
                expect(dlg.get_by_role('button',name='开始上传')).to_be_visible()
                assert not errors,errors
                check_delete(browser)
                browser.close()
    finally:case.doCleanups()
    print('Browser: exchange categories, Unified native routing, and independent upload resizing passed')
if __name__=='__main__':main()
