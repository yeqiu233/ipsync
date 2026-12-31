"""Production file windows, in-place address edit and real cross-window copies."""
import os,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui

def main():
    case=test_webui.WebTests();case.setUp()
    local=case.data/'local-tables';local.mkdir(exist_ok=True)
    dst=case.data/'unified-files';dst.mkdir(exist_ok=True)
    (local/'inside').mkdir()
    (dst/'remember-right').mkdir()
    (local/'sample.txt').write_text('from source')
    (dst/'sample.txt').write_text('original target')
    (local/'fresh.txt').write_text('fresh')
    (local/'clipboard.txt').write_text('clipboard contents')
    sent=[]
    def route(r):
        u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
        obj=r.request.post_data_json if r.request.method=='POST' else None
        if u.path=='/api/storage/files' and obj:sent.append(obj)
        response=case.post(path,obj) if obj is not None else case.get(path)
        r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(10000)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.locator('[data-view="filesView"]').first.click()
            windows=page.locator('.fmWindow')
            def select_local(name):
                if not page.locator('#fmStorageHost').is_visible():page.locator('#fmStorageToggle').click()
                panel=page.locator('#fmStorageHost .fmStoragePanel:visible')
                expect(panel).to_have_count(1)
                panel.locator('.fmConnectionType').filter(has_text='本地').click()
                if not panel.locator('.fmConnectionPickerMenu').is_visible():panel.locator('.fmConnectionPickerToggle').click()
                panel.locator('.fmConnectionPick').filter(has_text=name).click()
            select_local('本地表格')
            w1=windows.nth(0)
            expect(w1.get_by_text('sample.txt',exact=True)).to_be_visible()
            tab1=page.locator('#fmWindowTabs .fmWindowTab:not(.fmDockToolTab)').first
            expect(tab1).to_have_text('根目录')
            expect(tab1).to_have_attribute('title','本地表格 / 根目录')
            # Parking an upload must keep the original target, even if the
            # file window navigates to another directory before restoring it.
            w1.locator('[data-fm-id="fmUpload"]').click()
            upload=page.locator('dialog.fmUploadDialog[open]')
            upload.locator('input[type=file]').first.set_input_files({'name':'dock-upload.txt','mimeType':'text/plain','buffer':b'dock test'})
            expect(upload.get_by_text('dock-upload.txt',exact=True)).to_be_visible()
            upload.get_by_role('button',name='最小化到窗口栏').click()
            dock=page.locator('#fmWindowTabs').get_by_role('button',name='恢复上传文件和文件夹')
            expect(dock).to_be_visible()
            w1.locator('[data-ssh-path="inside"] .fmFileName').dblclick()
            expect(w1.locator('.fmAddress nav').get_by_text('inside',exact=True)).to_be_visible()
            expect(tab1).to_have_text('inside')
            expect(tab1).to_have_attribute('title','本地表格 / inside')
            dock.click()
            expect(upload.get_by_text('dock-upload.txt',exact=True)).to_be_visible()
            upload.get_by_role('button',name='开始上传',exact=True).click()
            page.wait_for_function("""async()=>{const r=await fmStorageCall('workspace_tasks',{}, {kind:'upload'});return r.tasks.some(x=>x.path==='dock-upload.txt'&&x.state==='success')}""")
            assert (local/'dock-upload.txt').read_bytes()==b'dock test'
            assert not (local/'inside'/'dock-upload.txt').exists()
            expect(w1.locator('.fmAddress nav').get_by_text('inside',exact=True)).to_be_visible()
            expect(page.locator('dialog.fmUploadDialog')).to_have_count(0)
            w1.locator('.fmAddress nav button').first.click()
            expect(w1.get_by_text('sample.txt',exact=True)).to_be_visible()
            inside=w1.locator('[data-ssh-path="inside"] .fmFileName')
            inside.click()
            expect(w1.get_by_label('选择 inside',exact=True)).to_be_checked()
            expect(w1.get_by_text('sample.txt',exact=True)).to_be_visible()
            assert not w1.locator('.fmAddress nav').get_by_text('inside',exact=True).count()
            page.wait_for_timeout(500)
            inside.dblclick()
            expect(w1.locator('.fmAddress nav').get_by_text('inside',exact=True)).to_be_visible()
            w1.locator('.fmAddress nav button').first.click()
            expect(w1.get_by_text('sample.txt',exact=True)).to_be_visible()
            w1.locator('[data-ssh-path="sample.txt"] .fmFileName').click()
            expect(w1.get_by_label('选择 sample.txt',exact=True)).to_be_checked()
            expect(page.locator('dialog.fileTabWorkspace[open]')).to_have_count(0)
            w1.get_by_label('选择 sample.txt',exact=True).check()
            w1.locator('[data-fm-id="fmMove"]').click()
            move=page.locator('dialog.fmLocalMoveDialog[open]')
            expect(move.get_by_text('inside',exact=True)).to_be_visible()
            assert move.bounding_box()['width']<=621 and move.bounding_box()['height']<=521
            pane=move.locator('.fmExchangePane');body=move.locator('.externalEditorBody')
            def move_fill():
                pb,bb=pane.bounding_box(),body.bounding_box()
                assert pb['width']>=bb['width']-25,(pb,bb)
                assert bb['y']+bb['height']-(pb['y']+pb['height'])<=15,(pb,bb)
            move_fill()
            type_picker=move.get_by_label('目标目录存储类型');space_picker=move.get_by_label('目标目录存储空间')
            expect(type_picker).to_be_enabled();expect(space_picker).to_be_enabled()
            expect(space_picker.locator('option:checked')).to_have_text('本地表格')
            space_picker.select_option(label='本地同步文件')
            expect(move.locator('.fmMovePickerSummary strong')).to_contain_text('本地同步文件')
            space_picker.select_option(label='本地表格')
            expect(move.get_by_text('inside',exact=True)).to_be_visible()
            move.get_by_text('inside',exact=True).click()
            expect(move.locator('.fmMovePickerSummary strong')).to_contain_text('/inside')
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):move.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.picker.png')
            move.get_by_role('button',name='最大化或还原弹窗').click();move_fill()
            move.get_by_role('button',name='最大化或还原弹窗').click()
            move.get_by_role('button',name='取消',exact=True).click()
            assert (local/'sample.txt').is_file() and not (local/'inside'/'sample.txt').exists()
            page.wait_for_function("()=>[...fmWindows.values()].every(w=>!w.controller.state.busy)")
            w1.get_by_label('选择 sample.txt',exact=True).uncheck()
            addr=w1.locator('.fmAddress');before=addr.bounding_box()
            w1.locator('[data-fm-id="fmEditPath"]').click();inp=w1.locator('.fmAddressInput')
            expect(inp).to_be_visible()
            after=addr.bounding_box();box=inp.bounding_box()
            assert abs(before['width']-after['width'])<=1 and box['width']>=after['width']-62,(before,after,box)
            inp.fill('/inside');inp.press('Enter');expect(w1.locator('.fmAddress nav').get_by_text('inside',exact=True)).to_be_visible()
            w1.locator('.fmAddress nav button').first.click();expect(w1.get_by_text('sample.txt',exact=True)).to_be_visible()
            if not page.locator('#fmWindowActions').is_visible():page.locator('#fmWindowToggle').click()
            page.locator('#fmNewWindow').click();expect(windows).to_have_count(2)
            w2=windows.nth(1);select_local('本地同步文件')
            expect(w2.get_by_text('sample.txt',exact=True)).to_be_visible()
            page.locator('#fmArrangeWindows').click()
            def assert_tiles(n):
                page.wait_for_function("n=>document.querySelectorAll('.fmWindow.fmTiled').length===n",arg=n)
                bounds=[w.bounding_box() for w in windows.all()]
                for i,a in enumerate(bounds):
                    for b in bounds[i+1:]:
                        assert a['x']+a['width']<=b['x']+1 or b['x']+b['width']<=a['x']+1 or a['y']+a['height']<=b['y']+1 or b['y']+b['height']<=a['y']+1,(n,a,b)
                assert len({round(a['y']) for a in bounds})==(1 if n<=2 else 2),bounds
            assert_tiles(2)
            def drag(name):
                page.wait_for_function("()=>[...fmWindows.values()].every(w=>w.controller.state.ready&&!w.controller.state.busy)")
                w1.locator('[data-ssh-path="'+name+'"]').drag_to(w2.locator('.fmTableWrap'),target_position={'x':45,'y':90})
            # Ctrl+C uses the selected file, and Ctrl+V targets the activated
            # window. An ordinary paste submits directly, without a modal.
            w1.locator('[data-ssh-path="clipboard.txt"] .fmFileName').click()
            page.keyboard.press('Control+c')
            expect(w2.locator('[data-fm-id="fmPaste"]')).to_be_enabled()
            w2.locator('.fmTitleBar').click()
            before=len([x for x in sent if x['action']=='workspace_enqueue'])
            page.keyboard.press('Control+v')
            expect(w2.get_by_text('clipboard.txt',exact=True)).to_be_visible(timeout=15000)
            assert (dst/'clipboard.txt').read_text()=='clipboard contents'
            assert len([x for x in sent if x['action']=='workspace_enqueue'])==before+1
            expect(page.locator('dialog[open]')).to_have_count(0)
            # Text entry must keep its native shortcuts.
            search=w2.locator('[data-fm-id="fmSearch"]')
            search.fill('clipboard');search.press('Control+a');search.press('Control+c');search.press('Control+v')
            assert len([x for x in sent if x['action']=='workspace_enqueue'])==before+1
            search.fill('')
            # Paste collision still uses the compact decision and supports cancel.
            w2.locator('.fmTitleBar').click()
            page.keyboard.press('Control+v')
            paste_conflict=page.locator('dialog.fmDropConflictDialog[open]')
            expect(paste_conflict.get_by_text('clipboard.txt',exact=True)).to_be_visible()
            paste_conflict.get_by_role('button',name='取消本次复制').click()
            page.wait_for_function("()=>!fmState.busy")
            assert len([x for x in sent if x['action']=='workspace_enqueue'])==before+1
            # Button paste has exactly the same conflict-only policy.
            w2.locator('[data-fm-id="fmPaste"]').click()
            paste_conflict.get_by_role('button',name='保留两者',exact=True).click()
            expect(w2.get_by_text('clipboard - 副本.txt',exact=True)).to_be_visible(timeout=15000)
            assert (dst/'clipboard - 副本.txt').read_text()=='clipboard contents'
            expect(page.locator('dialog[open]')).to_have_count(0)
            # Same-directory paste creates a renamed copy, no confirmation.
            w1.locator('[data-ssh-path="clipboard.txt"] .fmFileName').click()
            w1.locator('[data-fm-id="fmCopy"]').click()
            w1.locator('[data-fm-id="fmPaste"]').click()
            expect(w1.get_by_text('clipboard - 副本.txt',exact=True)).to_be_visible(timeout=15000)
            assert (local/'clipboard - 副本.txt').read_text()=='clipboard contents'
            expect(page.locator('dialog[open]')).to_have_count(0)
            sent.clear()  # isolate request counts in the existing drag regression
            # A cross-window duplicate prompts: skip leaves the old bytes intact.
            drag('sample.txt')
            conflict=page.locator('dialog.fmDropConflictDialog[open]')
            expect(conflict.locator('.fmConflictMessage strong').get_by_text('sample.txt',exact=True)).to_be_visible()
            expect(conflict.locator('.fmConflictHead h2')).to_have_text('同名文件处理')
            expect(conflict.locator('.dialogWindowBar,.dialogWindowResize')).to_have_count(0)
            expect(conflict.get_by_role('button')).to_have_count(4)
            widths=[b.bounding_box()['width'] for b in conflict.locator('.fmConflictActions button').all()]
            assert max(widths)-min(widths)<=1
            assert conflict.bounding_box()['height']<300
            # Closing conflict via the top-right X cancels before any copy.
            conflict.get_by_role('button',name='取消本次复制').click()
            page.wait_for_function("()=>[...fmWindows.values()].every(w=>!w.controller.state.busy)")
            assert not any(x.get('action')=='workspace_enqueue' for x in sent)
            drag('sample.txt')
            conflict.get_by_role('button',name='跳过同名',exact=True).click()
            expect(conflict).to_have_count(0)
            page.wait_for_function("()=>[...fmWindows.values()].every(w=>!w.controller.state.busy)")
            assert (dst/'sample.txt').read_text()=='original target'
            assert not any(x.get('action')=='workspace_enqueue' for x in sent)
            drag('sample.txt')
            expect(conflict).to_be_visible()
            conflict.get_by_role('button',name='复制并覆盖',exact=True).click()
            end=time.monotonic()+15
            while (dst/'sample.txt').read_text()!='from source' and time.monotonic()<end:page.wait_for_timeout(200)
            assert (dst/'sample.txt').read_text()=='from source' and (local/'sample.txt').read_text()=='from source'
            assert any(x.get('action')=='workspace_enqueue' and x.get('replace') for x in sent)
            page.wait_for_function("()=>[...fmWindows.values()].every(w=>!w.controller.state.busy)")
            # Every valid drop must show the SAME modal, even without duplicates.
            before=len([x for x in sent if x.get('action')=='workspace_enqueue'])
            drag('fresh.txt')
            expect(conflict.locator('.fmConflictHead h2')).to_have_text('同名文件处理')
            expect(conflict.locator('.fmConflictMessage')).to_contain_text('当前未发现同名文件')
            expect(conflict.get_by_role('button')).to_have_count(4)
            expect(page.locator('dialog.fmWindowTransferDialog[open],dialog.fmTransferConfirmDialog[open]')).to_have_count(0)
            assert conflict.bounding_box()['height']<330
            assert len([x for x in sent if x.get('action')=='workspace_enqueue'])==before
            assert not (dst/'fresh.txt').exists()
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):conflict.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.fresh.png')
            conflict.get_by_role('button',name='取消本次复制').click()
            page.wait_for_function("()=>[...fmWindows.values()].every(w=>!w.controller.state.busy)")
            assert len([x for x in sent if x.get('action')=='workspace_enqueue'])==before
            assert not (dst/'fresh.txt').exists()
            drag('fresh.txt')
            expect(conflict).to_be_visible()
            # Skip refers only to same-name files. With none, copy normally.
            conflict.get_by_role('button',name='跳过同名',exact=True).click()
            expect(w2.get_by_text('fresh.txt',exact=True)).to_be_visible(timeout=12000)
            assert (dst/'fresh.txt').read_text()=='fresh'
            drag('sample.txt')
            expect(conflict).to_be_visible()
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):conflict.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.conflict.png')
            conflict.get_by_role('button',name='保留两者',exact=True).click()
            expect(w2.get_by_text('sample - 副本.txt',exact=True)).to_be_visible(timeout=12000)
            assert (dst/'sample - 副本.txt').read_text()=='from source'
            # Multi-selection uses one decision only if this batch's checkbox is checked.
            page.evaluate("""async()=>{const a=[...fmWindows.values()][0].controller.state.scope,b=[...fmWindows.values()][1].controller.state.scope;window.batchResult=fmRunTransfer('copy',a,[{name:'sample.txt',path:'sample.txt',size:11},{name:'fresh.txt',path:'fresh.txt',size:5}],b,'',{drop:true});}""")
            expect(conflict.get_by_text('对本次所有重复文件执行此操作')).to_be_visible()
            conflict.locator('input[type=checkbox]').check()
            conflict.get_by_role('button',name='跳过同名',exact=True).click()
            assert page.evaluate('async()=>await window.batchResult')['done']==0
            expect(conflict).to_have_count(0)
            # Same named storage in a different window: copy to a different directory.
            w2.locator('.fmTitleBar').click();select_local('本地表格')
            expect(w2.get_by_text('inside',exact=True)).to_be_visible()
            w2.locator('[data-ssh-path="inside"] .fmFileName').dblclick()
            expect(w2.locator('.fmAddress nav').get_by_text('inside',exact=True)).to_be_visible()
            drag('fresh.txt')
            expect(conflict).to_be_visible()
            assert not (local/'inside'/'fresh.txt').exists()
            conflict.get_by_role('button',name='保留两者',exact=True).click()
            expect(w2.get_by_text('fresh.txt',exact=True)).to_be_visible(timeout=12000)
            assert (local/'inside'/'fresh.txt').read_text()=='fresh'
            page.locator('#fmExchange').click()
            exchange=page.locator('dialog.fmExchangeDialog[open]')
            left=exchange.locator('.fmExchangePane').first;right=exchange.locator('.fmExchangePane').nth(1)
            left.get_by_label('左侧空间存储类型').select_option('local')
            left.get_by_label('左侧空间存储空间').select_option(label='本地表格')
            expect(left.get_by_text('sample.txt',exact=True)).to_be_visible()
            right.get_by_label('右侧空间存储类型').select_option('local')
            right.get_by_label('右侧空间存储空间').select_option(label='本地同步文件')
            expect(right.get_by_text('sample.txt',exact=True)).to_be_visible()
            # Real minimize, not reset: park a live dialog in the file dock.
            mode=exchange.locator('.fmExchangeActions select')
            mode.select_option('move')
            left.get_by_label('选择 sample.txt',exact=True).check()
            search=left.get_by_label('左侧空间目录路径或搜索');search.fill('sample')
            saved_box=exchange.bounding_box()
            page.evaluate("()=>window.exchangeBeforeMinimize=document.querySelector('dialog.fmExchangeDialog')")
            exchange.get_by_role('button',name='最小化到窗口栏').click()
            expect(exchange).to_have_count(0)
            parked=page.locator('#fmWindowTabs .fmExchangeWindowTab.minimized')
            expect(parked).to_be_visible()
            expect(page.locator('#fmDockCount')).to_have_text('3')
            expect(page.locator('dialog.fmExchangeDialog')).to_have_count(1)
            parked.click()
            expect(exchange).to_be_visible()
            assert page.evaluate("()=>window.exchangeBeforeMinimize===document.querySelector('dialog.fmExchangeDialog')")
            expect(mode).to_have_value('move')
            expect(search).to_have_value('sample')
            expect(left.get_by_label('选择 sample.txt',exact=True)).to_be_checked()
            assert abs(saved_box['width']-exchange.bounding_box()['width'])<=1
            # The top action restores rather than creating a second instance.
            exchange.get_by_role('button',name='最小化到窗口栏').click()
            expect(parked).to_be_visible()
            page.locator('#fmExchange').click();expect(exchange).to_be_visible()
            expect(page.locator('dialog.fmExchangeDialog')).to_have_count(1)
            expect(left.get_by_label('选择 sample.txt',exact=True)).to_be_checked()
            search.fill('');left.get_by_label('选择 sample.txt',exact=True).uncheck();mode.select_option('copy')
            confirm=page.locator('dialog.fmTransferConfirmDialog[open]')
            # Use a source directory not present at the target.
            left.get_by_label('选择 inside',exact=True).check()
            exchange.get_by_role('button',name='向右传输 →',exact=True).click()
            expect(confirm.locator('.dialogWindowCaption')).to_have_text('确认复制')
            confirm.get_by_role('button',name='取消',exact=True).click()
            expect(confirm).to_have_count(0)
            mode=exchange.locator('.fmExchangeActions select');mode.select_option('move')
            left.get_by_label('选择 inside',exact=True).check()
            exchange.get_by_role('button',name='向右传输 →',exact=True).click()
            expect(confirm.locator('.dialogWindowCaption')).to_have_text('确认移动')
            assert confirm.bounding_box()['height']<510
            expect(confirm.locator('.fmTransferPolicyOption')).to_have_count(3)
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):confirm.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.move.png')
            confirm.get_by_role('button',name='取消',exact=True).click()
            expect(confirm).to_have_count(0)
            assert (local/'inside').is_dir() and not (dst/'inside').exists()
            # Exchange move keeps the source on skip; selecting overwrite moves only after verification.
            left.get_by_label('选择 sample.txt',exact=True).check()
            exchange.get_by_role('button',name='向右传输 →',exact=True).click()
            expect(confirm.locator('.dialogWindowCaption')).to_have_text('确认移动')
            expect(confirm.locator('input[value="skip"]')).to_be_checked()
            confirm.get_by_role('button',name='确认移动',exact=True).click()
            expect(confirm).to_have_count(0)
            expect(exchange.get_by_role('button',name='关闭',exact=True)).to_be_enabled()
            assert (local/'sample.txt').is_file()
            (dst/'sample.txt').write_text('new target bytes')
            left.get_by_label('选择 sample.txt',exact=True).check()
            exchange.get_by_role('button',name='向右传输 →',exact=True).click()
            confirm.locator('input[value="overwrite"]').check()
            confirm.get_by_role('button',name='确认移动',exact=True).click()
            expect(exchange.get_by_role('button',name='关闭',exact=True)).to_be_enabled()
            assert not (local/'sample.txt').exists() and (dst/'sample.txt').read_text()=='from source'
            expect(exchange.get_by_role('button',name='关闭',exact=True)).to_be_enabled()
            # Closing and reopening follows the active file manager on the left
            # but restores the independently selected right space and directory.
            right.get_by_text('remember-right',exact=True).click()
            expect(right.locator('.fmTransferCrumbs').get_by_text('remember-right',exact=True)).to_be_visible()
            assert page.evaluate("()=>uiPreference('fm.exchange.right')")=={'scope':{'service':'local','profile_id':'unified-files'},'folder':'remember-right'}
            exchange.get_by_role('button',name='关闭',exact=True).click()
            expect(exchange).to_have_count(0)
            expect(page.locator('#fmWindowTabs .fmExchangeWindowTab')).to_have_count(0)
            expect(page.locator('#fmDockCount')).to_have_text('2')
            w1.locator('.fmTitleBar').click()
            w1.locator('[data-ssh-path="inside"] .fmFileName').dblclick()
            expect(w1.locator('.fmAddress nav').get_by_text('inside',exact=True)).to_be_visible()
            expect(tab1).to_have_text('inside')
            page.locator('#fmExchange').click();expect(exchange).to_be_visible()
            expect(left.get_by_label('左侧空间存储空间').locator('option:checked')).to_have_text('本地表格')
            expect(left.locator('.fmTransferCrumbs').get_by_text('inside',exact=True)).to_be_visible()
            expect(right.get_by_label('右侧空间存储空间').locator('option:checked')).to_have_text('本地同步文件')
            expect(right.locator('.fmTransferCrumbs').get_by_text('remember-right',exact=True)).to_be_visible()
            exchange.get_by_role('button',name='关闭',exact=True).click()
            expect(exchange).to_have_count(0)
            # 3/4 -> four, 5/6 -> six, 7/8 -> eight; nine cascade.
            for n in range(3,10):
                page.locator('#fmNewWindow').click()
                expect(windows).to_have_count(n)
                if n<=8:assert_tiles(n)
                if n==6 and os.environ.get('IPSYNC_WINDOWS_SHOT'):page.screenshot(path=os.environ['IPSYNC_WINDOWS_SHOT']+'.six.png')
            expect(page.locator('.fmWindow.fmTiled')).to_have_count(0)
            if os.environ.get('IPSYNC_WINDOWS_SHOT'):page.screenshot(path=os.environ['IPSYNC_WINDOWS_SHOT'])
            assert not errors,errors
            browser.close()
    finally:
        case.console.stop.set();case.doCleanups()
    print('Browser: full-width address, captions, safe same/cross-scope drag copy, tile/cascade passed')
if __name__=='__main__':main()
