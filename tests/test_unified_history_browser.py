"""DNS-style unified history: live API, browser detail navigation and responsive shell."""
import os
import time
from urllib.parse import urlsplit

import pytest
import test_webui
from test_unified_task_cards import call, new


WARNING_TEXT="压缩期间部分源文件发生变化，备份不保证为同一时刻的完整快照；tar: ./mysql/date/binlog.000125: file changed as we read it"


def fixture(case):
    job=new(case,'历史测试')
    manager=case.console.unified
    files=[dict(slot=i,path=f'backups/server-{i:02}.tar.gz',targets=[f'backups/server-{i:02}.tar.gz'],size=1024*i,digest='a'*64,direct=False,verification='submitted') for i in range(1,15)]
    slot_results={str(i):dict(slot=i,source=f'源文件 {i}',state='uploaded',path=f['path'],detail='上传完成') for i,f in enumerate(files,1)}
    files[0]['warning']=WARNING_TEXT
    slot_results['1']['warning']=WARNING_TEXT
    slot_results['15']=dict(slot=15,source='失败文件',state='error',stage='上传',detail='HTTP 403',path='backups/failed.tar.gz',warning=WARNING_TEXT)
    history=[dict(time=int(time.time())-i*60,stamp=f'20261231-2200{i:02}',files=files if i==0 else [{k:v for k,v in files[0].items() if k!='warning'}],slot_results=slot_results if i==0 else {},complete=i!=0,failed=1 if i==0 else 0,elapsed_seconds=4,direct_run=True) for i in reversed(range(12))]
    history[-2]['warning_count']=1
    with manager.lock:
        manager.jobs[job['id']]['archive_history']=history
    for i in range(3):
        case.console.unified_history.record(dict(name=job['id'],target=job['name'],sync_type='archive'),'error' if i==2 else 'success',dict(changed=14),forced=True,error='HTTP 403' if i==2 else ('压缩上传完成：已完成 11/11 项，本次上传 11 个，跳过 0 个；1 项源文件变化警告（本轮保留旧备份）' if i==1 else '压缩上传完成'))
    return job


def test_clear_execution_history_preserves_backup_catalog():
    case=test_webui.WebTests();case.setUp()
    try:
        j=fixture(case)
        assert call(case,'execution_history',id=j['id'])['total']==3
        r=case.post('/api/unified-sync',dict(action='execution_history_clear',id=j['id']))
        assert r.status_code!=200
        assert call(case,'execution_history_clear',id=j['id'],confirm=True)['cleared']==3
        assert call(case,'execution_history',id=j['id'])['total']==0
        assert len(call(case,'archive_history',id=j['id'])['history'])==12
    finally:case.console.stop.set();case.doCleanups()


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM')
def test_unified_history_tables_pagination_details_and_mobile():
    from playwright.sync_api import sync_playwright,expect
    case=test_webui.WebTests();case.setUp()
    try:
        j=fixture(case)
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['IPSYNC_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(10000)
            errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&!!cfg")
            page.locator('#unifiedSidebarNav').click();page.locator('[data-view="unifiedArchiveView"]').click()
            card=page.locator('#unifiedContent>.unifiedCard')
            card.get_by_role('button',name='备份历史').click()
            hist=page.locator('dialog.unifiedHistoryResult[aria-label="备份历史"][open]')
            expect(hist.locator('tbody tr')).to_have_count(10)
            expect(hist.locator('.dialogWindowCaption')).not_to_be_visible()
            expect(hist.locator('.historyPager')).to_contain_text('第 1 / 2 页')
            expect(hist.get_by_text('完成（有警告）',exact=True)).to_be_visible()
            table=hist.locator('table')
            assert table.evaluate("t=>getComputedStyle(t).tableLayout==='fixed'")
            widths=table.locator('thead th').evaluate_all("xs=>xs.map(x=>x.getBoundingClientRect().width)")
            assert max(widths[3:6])-min(widths[3:6])<2, widths
            assert table.locator('thead th').nth(3).evaluate("e=>getComputedStyle(e).textAlign")=='left'
            assert table.locator('th,td').evaluate_all("xs=>xs.every(x=>getComputedStyle(x).textAlign==='left')")
            assert table.locator('tbody tr').first.locator('td').nth(1).evaluate("e=>getComputedStyle(e).textAlign")== 'left'
            if os.environ.get('IPSYNC_HISTORY_SHOT'):page.screenshot(path='/tmp/archive-history163.png')
            hist.get_by_role('button',name='下一页').click()
            expect(hist.locator('tbody tr')).to_have_count(2)
            hist.get_by_role('button',name='上一页').click()
            hist.get_by_role('button',name='备份明细').first.click()
            detail=page.locator('dialog.unifiedHistoryResult[aria-label="备份明细"][open]')
            expect(detail.locator('tbody tr')).to_have_count(12)
            expect(detail.locator('.dialogWindowCaption')).not_to_be_visible()
            assert detail.locator('table th,table td').evaluate_all("xs=>xs.every(x=>getComputedStyle(x).textAlign==='left')")
            if os.environ.get('IPSYNC_HISTORY_SHOT'):page.screenshot(path='/tmp/archive-detail155.png')
            expect(detail.get_by_role('columnheader',name='操作',exact=True)).to_have_count(0)
            expect(detail.get_by_text('未回下载校验',exact=False)).to_have_count(0)
            for action in ('一键恢复','查看内容','修复副本'):
                expect(detail.get_by_role('button',name=action,exact=True)).to_have_count(0)
            expect(detail.get_by_text('压缩上传',exact=True)).to_have_count(12)
            first=detail.locator('tbody tr').first
            expect(first.locator('.tag.warn').first).to_have_text('已上传')
            expect(first.get_by_text('已上传（有警告）',exact=True)).to_have_count(0)
            trigger=first.locator('.archiveWarningTrigger')
            tip=first.locator('.archiveWarningPopover')
            # The prior detail button can land over the chip when the modal opens.
            page.mouse.move(10,10)
            expect(tip).not_to_be_visible()
            trigger.hover()
            expect(tip).to_be_visible()
            expect(tip).to_have_text(WARNING_TEXT)
            box=tip.bounding_box();assert box['x']>=0 and box['x']+box['width']<=1441 and box['y']>=0 and box['y']+box['height']<=901,box
            page.mouse.move(10,10)
            expect(tip).not_to_be_visible()
            trigger.dispatch_event('click')
            expect(tip).to_be_visible()
            page.keyboard.press('Escape')
            expect(tip).not_to_be_visible()
            widths=detail.locator('thead th').evaluate_all("xs=>xs.map(x=>x.getBoundingClientRect().width)")
            assert widths[0]<widths[2] and widths[1]>widths[2]+widths[3]+widths[4] and widths[4]<.23*sum(widths),widths
            detail.get_by_role('button',name='下一页').click()
            expect(detail.locator('tbody tr')).to_have_count(3)
            expect(detail.get_by_text('上传：HTTP 403')).to_be_visible()
            expect(detail.locator('tbody tr').last.locator('.tag.bad')).to_have_text('执行失败')
            expect(detail.locator('.unifiedHistoryDetail').get_by_role('button',name='重试',exact=True)).to_be_visible()
            detail.locator('.heading').get_by_role('button',name='关闭',exact=True).click()
            hist.locator('.heading').get_by_role('button',name='执行记录').click()
            execution=page.locator('dialog.unifiedHistoryResult[aria-label="任务历史记录"][open]')
            expect(execution.locator('tbody tr')).to_have_count(3)
            assert execution.locator('table th,table td').evaluate_all("xs=>xs.every(x=>getComputedStyle(x).textAlign==='left')")
            expect(execution.get_by_text('HTTP 403',exact=True)).to_be_visible()
            expect(execution.get_by_text('最近 30 天',exact=True)).to_be_visible()
            warning=execution.get_by_text('完成（有警告）',exact=True)
            expect(warning).to_be_visible()
            note=execution.get_by_text('压缩上传完成：已完成 11/11 项，本次上传 11 个，跳过 0 个；1 项源文件变化警告（本轮保留旧备份）',exact=True)
            expect(note).to_be_visible()
            assert note.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            widths=execution.locator('thead th').evaluate_all("xs=>xs.map(x=>x.getBoundingClientRect().width)")
            assert widths[-1]>sum(widths[1:4]),widths
            assert execution.locator('tbody tr').first.locator('td').nth(4).evaluate("e=>getComputedStyle(e).textAlign")=='left'
            assert execution.locator('.historyPager').is_visible()
            assert execution.locator('thead th').nth(3).evaluate("e=>getComputedStyle(e).textAlign")=='left'
            assert execution.locator('thead th').nth(4).evaluate("e=>getComputedStyle(e).textAlign")=='left'
            box=execution.bounding_box(); assert box['height']<850,box
            # In fixed-size mode the scrollable area consumes spare room and
            # the pager stays close to the dialog bottom.
            if page.locator('html').get_attribute('data-system-dialog-mode')=='fixed':
                footer=execution.locator('.historyPager').bounding_box()
                assert box['y']+box['height']-(footer['y']+footer['height'])<65, (box,footer)
            else:
                assert box['height']<530,box
            if os.environ.get('IPSYNC_HISTORY_SHOT'):page.screenshot(path=os.environ['IPSYNC_HISTORY_SHOT'])
            page.set_viewport_size({'width':390,'height':844})
            page.wait_for_timeout(300)
            box=execution.bounding_box();assert box['x']>=-1 and box['x']+box['width']<=391,box
            expect(execution.locator('.historyPager')).to_be_visible()
            assert execution.locator('.historyScroll').evaluate('e=>e.scrollWidth>e.clientWidth')
            execution.locator('.heading').get_by_role('button',name='关闭',exact=True).click()
            card.get_by_role('button',name='备份历史').click()
            expect(hist.locator('tbody tr')).to_have_count(10)
            expect(hist.locator('.dialogWindowCaption')).not_to_be_visible()
            expect(hist.get_by_role('button',name='恢复记录',exact=True)).to_have_count(0)
            expect(page.locator('#unifiedRestores')).to_have_count(0)
            assert not errors,errors
            browser.close()
    finally:case.console.stop.set();case.doCleanups()
