"""Clear only archive catalog records, including hidden history beyond the 100-row view."""
import os
import json
import time
from urllib.parse import urlsplit
import pytest
import test_webui
from test_unified_task_cards import call,new


def test_clear_archive_history_scoped_and_non_destructive():
    case=test_webui.WebTests();case.setUp()
    try:
        j=new(case,'备份历史清理');other=new(case,'其他备份',index=2)
        m=case.console.unified;job=m.jobs[j['id']]
        dest=case.data/'unified-files';dest.mkdir(exist_ok=True);p=dest/'backup-1.zip';p.write_bytes(b'actual backup bytes')
        now=int(time.time())
        def run(i,complete=True,age=45,**kw):
            return dict(time=now-age*86400,stamp=str(i),complete=complete,files=[dict(path='backup-1.zip',digest='a'*64,size=19)],direct_run=True,**kw)
        # 123 old complete records, one recent complete, and several unfinished records.
        job['archive_history']=[run(i) for i in range(123)]+[run('recent',age=1),run('failed',False),
            run('spool',False,spools={'1':{'size':9}}),run('hook',False,hooks={'before_command':'running'}),
            dict(time=now-45*86400,stamp='cleanup',complete=False,files=[dict(path='backup.zip',cleanup_plan={'count':1})])]
        m.jobs[other['id']]['archive_history']=[run('other')]
        case.console.unified_history.record(dict(name=j['id'],target=j['name'],sync_type='archive'),'success',dict(changed=1),forced=True)
        data=call(case,'archive_history',id=j['id']);assert data['total']==128 and len(data['history'])==100
        before=job['archive_history'][:]
        wrong=case.post('/api/unified-sync',dict(action='archive_history_clear',id=j['id'],days=0,include_failed=True))
        assert wrong.status_code!=200 and job['archive_history']==before
        for busy in ('queued','running','restoring'):
            if busy=='queued':m.queued[j['id']]=None
            if busy=='running':m.busy.add(j['id'])
            if busy=='restoring':m.restores['fixture']={'job_id':j['id'],'state':'waiting'}
            wrong=case.post('/api/unified-sync',dict(action='archive_history_clear',id=j['id'],days=0,include_failed=True,confirm=True))
            assert wrong.status_code!=200 and job['archive_history']==before
            m.queued.clear();m.busy.clear();m.restores.clear()
        result=call(case,'archive_history_clear',id=j['id'],days=30,include_failed=False,confirm=True)
        assert result==dict(cleared=123,remaining=5,protected=3,unfinished=1)
        result=call(case,'archive_history_clear',id=j['id'],days=0,include_failed=True,confirm=True)
        assert result==dict(cleared=2,remaining=3,protected=3,unfinished=0)
        assert [r['stamp'] for r in job['archive_history']]==['spool','hook','cleanup']
        assert json.loads(m.path.read_text())[j['id']]['archive_history']==job['archive_history']
        assert p.read_bytes()==b'actual backup bytes'
        assert len(m.jobs[other['id']]['archive_history'])==1
        assert call(case,'execution_history',id=j['id'])['total']==1
    finally:case.console.stop.set();case.doCleanups()


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM')
def test_clear_history_dialog_refreshes_records_without_removing_failed():
    from playwright.sync_api import sync_playwright,expect
    case=test_webui.WebTests();case.setUp()
    try:
        j=new(case,'历史清理测试')
        now=int(time.time())
        case.console.unified.jobs[j['id']]['archive_history']=[
            dict(time=now-45*86400,stamp='20261001-010101-000001',complete=True,files=[],direct_run=True),
            dict(time=now,stamp='20261231-010101-000001',complete=False,files=[],direct_run=True,failed=1)]
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['IPSYNC_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1366,'height':900})
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&!!cfg")
            page.locator('#unifiedSidebarNav').click();page.locator('[data-view="unifiedArchiveView"]').click()
            page.locator('#unifiedContent>.unifiedCard').get_by_role('button',name='备份历史',exact=True).click()
            hist=page.locator('dialog.unifiedHistoryResult[aria-label="备份历史"][open]')
            expect(hist.locator('tbody tr')).to_have_count(2)
            hist.get_by_role('button',name='清理历史',exact=True).click()
            modal=page.locator('dialog.externalEditorDialog.taskOptionDialog[open]')
            expect(modal.locator('input[type=radio][value="30"]')).to_be_checked()
            expect(modal.locator('.archiveClearChoice')).to_have_count(4)
            assert modal.bounding_box()['width']<=515
            widths=modal.locator('.archiveClearChoice').evaluate_all("xs=>xs.map(x=>x.getBoundingClientRect().width)")
            assert max(widths)-min(widths)<2,widths
            if os.environ.get('IPSYNC_HISTORY_SHOT'):page.screenshot(path='/tmp/archive-clear164.png')
            expect(modal.get_by_text('仅删除历史记录',exact=False)).to_be_visible()
            modal.get_by_role('button',name='确认清理',exact=True).click()
            expect(hist.locator('tbody tr')).to_have_count(1)
            expect(hist.get_by_text('执行失败',exact=True)).to_be_visible()
            hist.get_by_role('button',name='清理历史',exact=True).click()
            page.set_viewport_size({'width':390,'height':844})
            modal.locator('input[type=radio][value="0"]').check()
            expect(modal.locator('input[type=radio][value="0"]')).to_be_checked()
            assert modal.locator('.dialogWindowCaption').evaluate("e=>getComputedStyle(e,'::before').content")=='none'
            box=modal.bounding_box();assert box['x']>=0 and box['x']+box['width']<=391,box
            if os.environ.get('IPSYNC_HISTORY_SHOT'):page.screenshot(path='/tmp/archive-clear164-mobile.png')
            modal.locator('input[type=checkbox]').check()
            modal.get_by_role('button',name='确认清理',exact=True).click()
            expect(hist.get_by_text('暂无备份记录',exact=True)).to_be_visible()
            expect(hist.get_by_role('button',name='清理历史',exact=True)).to_be_disabled()
            browser.close()
    finally:case.console.stop.set();case.doCleanups()
