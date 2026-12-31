"""Failed archive entries are retried individually using the real scheduler."""
import os
import zipfile
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
import archive_backup as backup
from test_unified_scheduler import console, job, call, local, wait_for


def make_failed(case):
    a=case.data/'local-tables';a.mkdir(exist_ok=True)
    b=case.data/'unified-files';b.mkdir(exist_ok=True)
    names=['one.txt','two.txt','three.txt']
    for name in names:(a/name).write_text(name)
    ident=call(case,'save',job=dict(name='单项重试测试',mode='archive',a=local('local-tables',names[0]),b=local('unified-files','backups'),
        directory=False,enabled=False,interval=30,archive_mode='separate',selections=[dict(path=n,directory=False) for n in names],
        archive_options=dict(policy='timestamp',retries=0,reserve_mib=0,reconnect=False)))['job']['id']
    real=backup.upload
    def broken(storage,p,*args,**kw):
        if p.endswith('/two.txt.zip'):raise OSError('HTTP 403 模拟失败')
        return real(storage,p,*args,**kw)
    with patch.object(backup,'upload',side_effect=broken):
        call(case,'run',id=ident)
        wait_for(lambda:job(case,ident)['state']=='error')
    run=job(case,ident)['archive_history'][-1]
    assert run['slot_results']['2']['state']=='error'
    assert len(run['files'])==2 and not run['spools']
    return ident,run,b


def test_retry_only_failed_item_and_preserve_conflicting_existing_file():
    with console() as (case,worker):
        ident,run,b=make_failed(case);stamp=run['stamp']
        saved={f['path']:(b/f['path']).stat().st_mtime_ns for f in run['files']}
        failed_path=run['slot_results']['2']['path']
        (b/failed_path).write_bytes(b'existing newer file')
        # Cannot retry a successful slot, nor trust caller-supplied paths.
        r=case.post('/api/unified-sync',dict(action='archive_retry_slot',id=ident,stamp=stamp,slot=1))
        assert r.status_code!=200
        attempted=[];real=backup.make_archive
        def track(storage,items,*args,**kw):
            attempted.extend(x['path'] for x in items);return real(storage,items,*args,**kw)
        with patch.object(backup,'make_archive',side_effect=track):
            call(case,'archive_retry_slot',id=ident,stamp=stamp,slot=2)
            wait_for(lambda:job(case,ident)['archive_history'][-1]['complete'])
            wait_for(lambda:ident not in case.console.unified.busy)
        assert attempted==['two.txt']
        history=job(case,ident)['archive_history'];assert len(history)==1
        run=history[0];row=run['slot_results']['2']
        assert row['state']=='uploaded' and row['retry_count']==1 and run['failed']==0
        assert run['uploaded']==3 and len(run['files'])==3 and run['stamp']==stamp
        assert row['path']!=failed_path and (b/failed_path).read_bytes()==b'existing newer file'
        with zipfile.ZipFile(b/row['path']) as z:assert z.read('two.txt')==b'two.txt'
        assert all((b/path).stat().st_mtime_ns==mtime for path,mtime in saved.items())
        assert not run['spools']
        assert not call(case,'archive_history',id=ident)['busy']


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM')
def test_retry_button_updates_detail_without_rerunning_successes():
    from playwright.sync_api import sync_playwright,expect
    with console() as (case,worker):
        ident,run,b=make_failed(case)
        saved={f['path']:(b/f['path']).stat().st_mtime_ns for f in run['files']}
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
            hist.get_by_role('button',name='备份明细',exact=True).click()
            detail=page.locator('dialog.unifiedHistoryResult[aria-label="备份明细"][open]')
            failed=detail.locator('tbody tr').filter(has_text='two.txt')
            retry=failed.get_by_role('button',name='重试',exact=True)
            expect(retry).to_be_enabled()
            expect(detail.get_by_role('button',name='重试',exact=True)).to_have_count(1)
            retry.click()
            expect(failed.get_by_text('已上传',exact=True)).to_be_visible(timeout=15000)
            expect(failed.get_by_text('已重试 1 次',exact=True)).to_be_visible()
            expect(detail.get_by_role('button',name='重试',exact=True)).to_have_count(0)
            assert len(job(case,ident)['archive_history'])==1 and all((b/path).stat().st_mtime_ns==mtime for path,mtime in saved.items())
            browser.close()
