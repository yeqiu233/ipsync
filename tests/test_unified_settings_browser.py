"""Exercise the real unified task editor and all nested setting panels."""
import os
from urllib.parse import urlsplit

import pytest
import test_webui
from test_unified_task_cards import new, call


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'), reason='Set IPSYNC_CHROMIUM')
def test_unified_settings_all_panels():
    from playwright.sync_api import sync_playwright, expect
    case=test_webui.WebTests();case.setUp()
    try:
        archive_job=new(case,'压缩测试',index=1)
        archive_job=call(case,'save',id=archive_job['id'],job={**archive_job,'archive_options':{**archive_job['archive_options'],'policy':'legacy'}})['job']
        assert archive_job['archive_options']['policy']=='legacy'
        new(case,'单向测试','oneway',2)
        new(case,'双向测试','twoway',3)
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['IPSYNC_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900})
            page.set_default_timeout(10000)
            errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&!!cfg")
            archive=['备份与上传策略','压缩与传输优化','多目标上传（选填）','VPS 备份执行命令（高级）']
            common=['同步规则','监听与校验','传输与重试','历史与恢复','批量删除保护','文件排除规则']
            def view(name):
                nav=page.locator('#unifiedSidebarNav')
                target=page.locator('[data-view="'+name+'"]')
                if target.get_attribute('aria-current')=='page':return
                if not target.is_visible():nav.click()
                target.click()
            def open_parent(name):
                view(name)
                page.locator('#unifiedContent>.unifiedCard').get_by_role('button',name='编辑',exact=True).click()
                parent=page.locator('dialog.unifiedDialog[open]');expect(parent).to_be_visible()
                expect(parent.locator('.dialogWindowCaption')).not_to_be_visible()
                expect(parent.locator('.dialogWindowClose')).to_be_visible()
                return parent
            def open_panel(parent,title):
                parent.locator('.taskSettingTile').filter(has=page.get_by_text(title,exact=True)).click()
                child=page.locator('dialog.unifiedSettingDialog[open]')
                expect(child).to_be_visible()
                expect(child.locator('.dialogWindowCaption')).not_to_be_visible()
                expect(child.locator('.dialogWindowClose')).to_be_visible()
                expect(child.locator('.unifiedSettingSection').first).to_be_visible()
                expect(child.locator('.unifiedSettingIntro')).to_have_count(0)
                expect(child.locator('.unifiedSettingSectionHead>p')).to_have_count(0)
                box=child.bounding_box();assert 0<=box['x'] and box['x']+box['width']<=1441 and box['height']<900,box
                assert child.locator('.externalEditorBody').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
                if title=='同步规则':
                    assert box['height']<610,box
                    bottom=child.locator('.externalEditorFoot').bounding_box()
                    assert box['y']+box['height']-(bottom['y']+bottom['height'])<5,(box,bottom)
                if os.environ.get('IPSYNC_SETTINGS_SHOT'):page.screenshot(path='/tmp/settings-'+title.split('（')[0]+'.png')
                return child
            def done(child):child.locator('.externalEditorFoot').get_by_role('button',name='完成',exact=True).click()
            parent=open_parent('unifiedArchiveView')
            for title in archive:
                child=open_panel(parent,title)
                if title==archive[0]:
                    policy=child.locator('select').first
                    expect(policy.locator('option')).to_have_count(3)
                    expect(policy).to_have_value('timestamp')
                    assert policy.locator('option').evaluate_all('xs=>xs.map(x=>x.value)')==['timestamp','skip','overwrite']
                    policy.select_option('skip')
                    expect(policy).to_have_value('skip')
                    policy.select_option('overwrite')
                    expect(policy).to_have_value('overwrite')
                    policy.select_option('timestamp')
                    for cls in ('.unifiedArchiveRetention','.unifiedArchiveCleanup'):
                        positions=child.locator(cls+' .unifiedSettingFields>label').evaluate_all("els=>els.map(e=>Math.round(e.getBoundingClientRect().top))")
                        assert len(positions)==3 and len(set(positions))==1,positions
                if title==archive[1]:
                    grid=child.locator('.unifiedArchiveCompression .unifiedSettingFields')
                    positions=grid.locator(':scope>label').evaluate_all("els=>els.map(e=>Math.round(e.getBoundingClientRect().top))")
                    assert len(positions)==5 and positions[0]==positions[1] and positions[2]==positions[3]==positions[4] and positions[2]>positions[1],positions
                    modes=grid.locator('select').first
                    expect(modes.locator('option')).to_have_count(3)
                    modes.select_option('smart')
                    expect(grid.get_by_text('分别上传已有压缩包时直传，其余正常压缩。',exact=True)).to_be_visible()
                    modes.select_option('compress')
                    expect(grid.locator('select').nth(1).locator('option')).to_have_count(9)
                    transfer=child.locator('.unifiedArchiveTransfer .unifiedSettingFields')
                    positions=transfer.locator(':scope>label').evaluate_all("els=>els.map(e=>Math.round(e.getBoundingClientRect().top))")
                    assert len(positions)==7 and len(set(positions[:3]))==len(set(positions[3:]))==1 and positions[3]>positions[0],positions
                    assert child.locator('.unifiedArchiveTransfer h3').get_attribute('title')
                if title==archive[2]:
                    expect(child.get_by_text('附加上传目标',exact=True)).to_be_visible()
                    child.get_by_role('button',name='＋ 添加上传目标').click()
                    expect(child.locator('.unifiedEndpointForm')).to_have_count(1)
                    child.get_by_role('button',name='移除此目标').click()
                    expect(child.locator('.unifiedEndpointForm')).to_have_count(0)
                done(child)
            child=open_panel(parent,archive[0])
            expect(child.locator('select').first).to_have_value('timestamp')
            done(child)
            parent.locator('.externalEditorFoot').get_by_role('button',name='完成',exact=True).click()
            expect(parent).not_to_be_visible()
            assert next(j for j in call(case,'list')['jobs'] if j['id']==archive_job['id'])['archive_options']['policy']=='timestamp'
            if not page.locator('#unifiedAdd').is_visible():page.locator('#unifiedTaskManage').click()
            page.locator('#unifiedAdd').click()
            new_parent=page.locator('dialog.unifiedDialog[open]')
            child=open_panel(new_parent,archive[0]);expect(child.locator('select').first).to_have_value('timestamp')
            done(child);new_parent.locator('.dialogWindowBar .dialogWindowClose').click()
            for mode,extra in [('unifiedOnewayView','一源多目标（选填）'),('unifiedTwowayView','多端同步组（选填）')]:
                parent=open_parent(mode)
                for title in common+[extra,'VPS 同步执行命令（高级）']:
                    child=open_panel(parent,title)
                    done(child)
                parent.locator('.taskSettingTile').filter(has=page.get_by_text('定时设置',exact=True)).click()
                schedule=page.locator('dialog.unifiedScheduleDialog[open]');expect(schedule).to_be_visible()
                done(schedule)
                parent.locator('.dialogWindowBar .dialogWindowClose').click()
            view('unifiedArchiveView')
            if not page.locator('#unifiedParallel').is_visible():page.locator('#unifiedTaskManage').click()
            page.locator('#unifiedParallel').click()
            parallel=page.locator('.unifiedParallelDialog[open]')
            expect(parallel.locator('input[type=radio]')).to_have_count(4)
            parallel.locator('.dialogWindowBar .dialogWindowClose').click()
            page.set_viewport_size({'width':390,'height':844})
            parent=open_parent('unifiedArchiveView')
            child=open_panel(parent,'压缩与传输优化')
            assert child.bounding_box()['width']<=390
            assert child.locator('.unifiedSettingFields').first.evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').length")==1
            if os.environ.get('IPSYNC_SETTINGS_SHOT'):page.screenshot(path='/tmp/settings-mobile.png')
            done(child)
            assert not errors,errors
            browser.close()
    finally:case.console.stop.set();case.doCleanups()
