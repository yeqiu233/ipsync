"""Real transfer center UI with a local authenticated test fixture."""
import os,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui
import file_workspace as ws
import netdisk as nd

def main():
    case=test_webui.WebTests();case.setUp()
    manager=ws.instance(case.console)
    now=time.time()
    source_id=nd.manage(case.console,{'action':'save','config':{'provider':'baidu','auth_mode':'cookie','root':'/','label':'百度灰灰','credential':'BDUSS=fixture'}})['entry']['id']
    target_id=nd.manage(case.console,{'action':'save','config':{'provider':'tianyi','root':'0','label':'天翼【3870】','credential':'session=fixture'}})['entry']['id']
    with manager.lock,manager.db() as db:
        for i,name,elapsed,rapid,state in [(1,'normal.txt',74,False,'success'),(2,'instant.txt',.4,True,'success'),(3,'failed.txt',2,True,'error'),(4,'active.txt',None,False,'running')]:
            job=dict(id=f'{i:032x}',scope={'service':'local','profile_id':'unified-files'},kind='copy',path=name,state=state,created=now-90,started=now-5,done=10,total=10,speed=0,message='test',rapid=rapid,elapsed_seconds=elapsed)
            if state!='running':job['ended']=now
            if i==1:
                job.update(scope={'service':'netdisk','profile_id':target_id},source={'service':'netdisk','profile_id':source_id},source_path='很长的目录/另一个文件目录/normal.txt',message='传输完成并校验')
            manager.save(job,db)
        manager.save(dict(id='5'.zfill(32),scope={'service':'netdisk','profile_id':target_id},
            source={'service':'netdisk','profile_id':source_id},source_path='source/moved.txt',
            kind='move',inline=True,path='moved.txt',state='success',created=now-90,
            started=now-7,ended=now,elapsed_seconds=7,done=0,total=None,message='移动完成'),db)
        manager.save(dict(id='6'.zfill(32),scope={'service':'local','profile_id':'unified-files'},
            kind='upload',path='uploaded.txt',state='error',created=now-90,elapsed_seconds=2,
            done=0,total=5,message='test error'),db)
    def route(r):
        u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
        obj=r.request.post_data_json if r.request.method=='POST' else None
        response=case.post(path,obj) if obj is not None else case.get(path)
        r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.locator('[data-view="filesView"]').first.click()
            if not page.locator('#fmWindowActions').is_visible():page.locator('#fmWindowToggle').click()
            page.locator('#fmTransferCenter').click()
            dialog=page.locator('dialog.fmTransferCenterDialog[open]')
            def duration(name):return dialog.locator('article.fmShareRow').filter(has=page.get_by_text(name,exact=True)).locator('.fmTransferDuration')
            expect(duration('normal.txt')).to_have_text('用时 1 分 14 秒')
            normal=dialog.locator('article.fmShareRow').filter(has=page.get_by_text('normal.txt',exact=True))
            expect(normal.locator('.fmTransferEndpoint strong').nth(0)).to_have_text('百度灰灰')
            expect(normal.locator('.fmTransferEndpoint strong').nth(1)).to_have_text('天翼【3870】')
            assert normal.bounding_box()['height']<100,normal.bounding_box()
            expect(duration('instant.txt')).to_have_text('秒传')
            expect(duration('failed.txt')).to_have_text('用时 2 秒')
            initial=duration('active.txt').inner_text()
            page.wait_for_function("initial=>[...document.querySelectorAll('.fmShareRow')].find(x=>x.textContent.includes('active.txt'))?.querySelector('.fmTransferDuration').textContent!==initial",arg=initial)
            workers=dialog.get_by_label('传输并发线程',exact=True)
            expect(workers).to_have_value('4')
            workers.select_option('8')
            expect(workers).to_be_enabled()
            page.wait_for_function("()=>document.querySelector('.fmTransferWorkers')?.value==='8'")
            assert manager.transfer_workers()==8
            category=dialog.get_by_label('任务类型',exact=True)
            state=dialog.get_by_label('任务状态',exact=True)
            search=dialog.get_by_label('搜索传输任务',exact=True)
            category.select_option('move')
            expect(dialog.locator('article.fmShareRow')).to_have_count(1)
            expect(duration('moved.txt')).to_have_text('用时 7 秒')
            expect(dialog.locator('[data-task-kind=move] .fmTransferTaskActions')).to_have_count(0)
            expect(dialog.locator('.fmTransferSummary')).to_contain_text('成功 1')
            search.fill('移动')
            expect(dialog.locator('[data-task-kind=move]')).to_have_count(1)
            state.select_option('error')
            expect(dialog.locator('article.fmShareRow')).to_have_count(0)
            expect(dialog.locator('.fmTransferEmpty')).to_be_visible()
            search.fill('');category.select_option('upload')
            expect(dialog.locator('[data-task-kind=upload]')).to_have_count(1)
            expect(dialog.locator('article.fmShareRow')).to_have_count(1)
            state.select_option('');category.select_option('')
            expect(dialog.locator('article.fmShareRow')).to_have_count(6)
            # Several live independent tool windows may be parked together.
            category.select_option('move')
            expect(dialog.locator('article.fmShareRow')).to_have_count(1)
            page.evaluate("()=>window.originalTransferDialog=document.querySelector('dialog.fmTransferCenterDialog')")
            dialog.get_by_role('button',name='最小化到窗口栏').click()
            expect(dialog).to_have_count(0)
            dock=page.locator('#fmWindowTabs')
            expect(dock.get_by_role('button',name='恢复全局传输中心')).to_be_visible()
            page.locator('#fmRecycleCenter').click()
            recycle=page.locator('dialog.fmRecycleCenterDialog[open]')
            expect(recycle.get_by_text('回收站为空',exact=True)).to_be_visible()
            recycle.get_by_role('button',name='最小化到窗口栏').click()
            expect(dock.get_by_role('button',name='恢复文件回收站')).to_be_visible()
            page.locator('#fmManageShares').click()
            shares=page.locator('dialog.fmShareManagerDialog[open]')
            shares.get_by_label('搜索分享').fill('保留搜索')
            shares.get_by_role('button',name='最小化到窗口栏').click()
            expect(dock.get_by_role('button',name='恢复分享管理')).to_be_visible()
            expect(dock.locator('.fmDockToolTab.minimized')).to_have_count(3)
            # Toolbar button restores existing dialog and keeps search/filter.
            page.locator('#fmTransferCenter').click()
            expect(dialog).to_be_visible()
            assert page.evaluate("()=>window.originalTransferDialog===document.querySelector('dialog.fmTransferCenterDialog')")
            expect(category).to_have_value('move')
            expect(duration('moved.txt')).to_have_text('用时 7 秒')
            dialog.get_by_role('button',name='最小化到窗口栏').click()
            dock.get_by_role('button',name='恢复分享管理').click()
            expect(shares.get_by_label('搜索分享')).to_have_value('保留搜索')
            shares.get_by_role('button',name='关闭',exact=True).click()
            expect(page.locator('dialog.fmShareManagerDialog')).to_have_count(0)
            dock.get_by_role('button',name='恢复文件回收站').click()
            expect(recycle.get_by_text('回收站为空',exact=True)).to_be_visible()
            recycle.get_by_role('button',name='关闭',exact=True).click()
            expect(page.locator('dialog.fmRecycleCenterDialog')).to_have_count(0)
            dock.get_by_role('button',name='恢复全局传输中心').click()
            expect(category).to_have_value('move')
            category.select_option('')
            expect(dialog.locator('article.fmShareRow')).to_have_count(6)
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):dialog.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.desktop.png')
            dialog.evaluate("d=>{d.classList.add('dialogSized');d.style.setProperty('width','546px','important')}")
            assert normal.bounding_box()['height']<100,normal.bounding_box()
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):normal.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.compact.png')
            page.set_viewport_size({'width':390,'height':844})
            expect(duration('instant.txt')).to_have_text('秒传')
            assert dialog.locator('.fmTransferResults').evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            assert dialog.locator('.fmTransferFilterRow').evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            category.select_option('move')
            expect(dialog.locator('article.fmShareRow')).to_have_count(1)
            expect(duration('moved.txt')).to_have_text('用时 7 秒')
            # Mobile also exposes a real minimize button and a restore tab.
            dialog.get_by_role('button',name='最小化到窗口栏').click()
            expect(dock.get_by_role('button',name='恢复全局传输中心')).to_be_visible()
            dock.get_by_role('button',name='恢复全局传输中心').click()
            expect(category).to_have_value('move')
            expect(workers).to_have_value('8')
            if os.environ.get('IPSYNC_TRANSFER_SHOT'):dialog.screenshot(path=os.environ['IPSYNC_TRANSFER_SHOT']+'.mobile.png')
            # Clearing history is global despite a move-only filter, requires
            # confirmation, and preserves queued/retryable tasks.
            clear=dialog.get_by_role('button',name='清空记录',exact=True)
            expect(clear).to_be_enabled()
            assert dialog.locator('.fmTransferFooterTools').evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            clear.click()
            confirm=page.locator('dialog[open]').filter(has=page.get_by_text('清空传输记录',exact=True))
            expect(confirm).to_be_visible()
            confirm.get_by_role('button',name='清空记录',exact=True).click()
            expect(dialog.locator('article.fmShareRow')).to_have_count(0)
            expect(clear).to_be_disabled()
            category.select_option('')
            expect(dialog.locator('article.fmShareRow')).to_have_count(3)
            expect(dialog.get_by_text('active.txt',exact=True)).to_be_visible()
            expect(dialog.get_by_text('failed.txt',exact=True)).to_be_visible()
            dialog.get_by_role('button',name='关闭',exact=True).click()
            expect(dock.locator('.fmDockToolTab')).to_have_count(0)
            browser.close()
    finally:
        case.console.stop.set();case.doCleanups()
    print('Transfer center duration, verified rapid label and live mobile/desktop display passed')
if __name__=='__main__':main()
