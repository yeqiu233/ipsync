"""Persistent ordering and inert copied tasks, plus the compact eight-card UI."""
import json
import os
from urllib.parse import urlsplit
import pytest
import test_webui


def call(case,action,**kw):
    r=case.post('/api/unified-sync',dict(action=action,**kw))
    assert r.status_code==200,r.text
    return r.json()


def ep(profile,path):
    return dict(service='local',profile_id=profile,path=path)


def new(case,name,mode='archive',index=1):
    payload=dict(name=name,mode=mode,a=ep('local-tables',f'source-{index}'),
                 b=ep('unified-files',f'backup-{index}.zip' if mode=='archive' else f'target-{index}'),
                 directory=True,enabled=False,interval=30,
                 archive_mode='merge',archive_options={'policy':'overwrite'})
    return call(case,'save',job=payload)['job']


def test_copy_configuration_and_persistent_reorder_with_conflict_guard():
    case=test_webui.WebTests();case.setUp()
    try:
        first=new(case,'原任务',index=1);other=new(case,'单向任务','oneway',3);second=new(case,'第二项',index=2)
        manager=case.console.unified
        old=manager.jobs[first['id']];old['archive_history']=[{'private':'old history'}];old['last']=123;old['state']='success'
        cloned=call(case,'copy',id=first['id'])['job']
        assert cloned['name']=='原任务 副本 1' and cloned['id']!=first['id']
        assert cloned['copy_pending'] and not cloned['enabled'] and cloned['last'] is None
        assert cloned['a']==first['a'] and cloned['b']==first['b'] and cloned['archive_options']==first['archive_options']
        assert not manager.jobs[cloned['id']].get('archive_history')
        assert list(manager.jobs)==[first['id'],cloned['id'],other['id'],second['id']]
        for action,args in [('run',{}),('toggle',{'enabled':True}),('archive_cleanup_approve',{})]:
            r=case.post('/api/unified-sync',dict(action=action,id=cloned['id'],**args))
            assert r.status_code!=200
        r=case.post('/api/unified-sync',{'action':'batch','mode':'archive','operation':'enabled','changes':[{'id':cloned['id'],'enabled':True}]})
        assert r.status_code!=200
        # A dormant copy doesn't block editing the original or creating another valid task.
        assert call(case,'save',id=first['id'],job={**first,'name':'原任务改'})['job']['name']=='原任务改'
        assert call(case,'save',id=cloned['id'],job={**cloned,'name':'待配置的副本'})['job']['copy_pending']
        expected=[first['id'],cloned['id'],second['id']];order=[second['id'],first['id'],cloned['id']]
        call(case,'reorder',mode='archive',expected=expected,order=order)
        assert [j['id'] for j in call(case,'list')['jobs'] if j['mode']=='archive']==order
        assert list(manager.jobs)==[second['id'],first['id'],other['id'],cloned['id']]
        assert list(json.loads(manager.path.read_text()))==list(manager.jobs)
        stale=case.post('/api/unified-sync',{'action':'reorder','mode':'archive','expected':expected,'order':order})
        assert stale.status_code!=200
        # Exported pending configuration remains inert when validating migration.
        bundle=manager.migration_export()
        assert bundle['jobs'][cloned['id']]['copy_pending'] is True
        assert manager.migration_prepare(bundle,manager.read_plans(),{})[0][cloned['id']]['copy_pending']
        # Editing disjoint endpoints activates the normal validation path.
        updated=call(case,'save',id=cloned['id'],job={**cloned,'a':ep('local-tables','source-new'),'b':ep('unified-files','new.zip')})['job']
        assert not updated.get('copy_pending') and not updated['enabled']
        call(case,'run',id=cloned['id'])
        assert cloned['id'] in manager.queued
    finally:case.console.stop.set();case.doCleanups()


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM for UI regression')
def test_compact_cards_eight_per_page_drag_and_copy():
    from playwright.sync_api import sync_playwright,expect
    case=test_webui.WebTests();case.setUp()
    try:
        ids=[new(case,'任务 '+str(i),index=i)['id'] for i in range(1,10)]
        manager=case.console.unified
        manager.jobs[ids[0]].update(state='running',enabled=True,archive_progress={'stage':'准备压缩','index':1,'count':11,'bytes':0,'total':None,'average_bps':0})
        manager.busy.add(ids[0])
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
            cards=page.locator('#unifiedContent>.unifiedCard:not([hidden])')
            expect(cards).to_have_count(8)
            expect(cards.first.get_by_text('准备压缩 1/11')).to_be_visible()
            expect(page.locator('#unifiedContent progress')).to_have_count(0)
            def adaptive_metrics():
                page.wait_for_function("()=>{const r=document.querySelector('#unifiedContent'),p=r.nextElementSibling,c=[...r.querySelectorAll('.unifiedCard:not([hidden])')];return c.length===8&&parseFloat(r.style.getPropertyValue('--task-page-row-height'))>72&&Math.abs(p.getBoundingClientRect().top-c[7].getBoundingClientRect().bottom-4)<0.5}")
                return cards.evaluate_all("els=>els.map(e=>({height:e.getBoundingClientRect().height,bottom:e.getBoundingClientRect().bottom,overflow:e.scrollWidth>e.clientWidth+2}))")
            metrics=adaptive_metrics()
            assert max(x['height'] for x in metrics)-min(x['height'] for x in metrics)<1 and metrics[-1]['bottom']<=900 and not any(x['overflow'] for x in metrics),metrics
            expect(cards.first.locator('.unifiedCardHead').get_by_role('button',name='复制',exact=True)).to_be_visible()
            expect(cards.first.locator('.unifiedCardHead').get_by_role('button',name='删除',exact=True)).to_be_visible()
            expect(cards.first.locator('.unifiedActions button')).to_have_count(4)
            def assert_left_alignment():
                positions=cards.first.evaluate("""e=>{const start=s=>{const n=e.querySelector(s),r=document.createRange();r.selectNodeContents(n);return r.getBoundingClientRect().left};return ['.unifiedEndpointLabel small','.unifiedEndpointPath','.unifiedTimeItem small'].map(start)}""")
                assert max(positions)-min(positions)<1,positions
            assert_left_alignment()
            geometry=cards.first.evaluate("""e=>{const box=s=>e.querySelector(s).getBoundingClientRect();return {grip:box('.unifiedDragHandle').bottom,copy:box('.unifiedCopyDelete').top,source:box('.unifiedEndpointLabel').bottom,path:box('.unifiedEndpointPath').top,left:box('.unifiedCardHead').width,right:box('.unifiedActions').width}}""")
            assert geometry['grip']<=geometry['copy'] and geometry['source']<=geometry['path'] and geometry['left']>246 and geometry['right']>174,geometry
            page.set_viewport_size({'width':1440,'height':1080})
            page.wait_for_function("(h)=>document.querySelector('#unifiedContent .unifiedCard').getBoundingClientRect().height>h+15",arg=metrics[0]['height'])
            tall=adaptive_metrics()
            assert tall[0]['height']>metrics[0]['height'] and tall[-1]['bottom']<=1080,tall
            print('adaptive desktop card heights',metrics[0]['height'],tall[0]['height'])
            if os.environ.get('IPSYNC_CARD_SHOT'):page.screenshot(path=os.environ['IPSYNC_CARD_SHOT'])
            page.set_viewport_size({'width':1440,'height':900})
            page.wait_for_function("(h)=>Math.abs(document.querySelector('#unifiedContent .unifiedCard').getBoundingClientRect().height-h)<2",arg=metrics[0]['height'])
            adaptive_metrics()
            # Drag row 2 below row 4. The actual backend must persist that order.
            handle=cards.nth(1).get_by_role('button',name='排序：任务 2')
            start=handle.bounding_box();target=cards.nth(3).bounding_box()
            page.mouse.move(start['x']+start['width']/2,start['y']+start['height']/2);page.mouse.down()
            page.mouse.move(target['x']+target['width']/2,target['y']+target['height']*.8,steps=10);page.mouse.up()
            page.wait_for_function("(id)=>document.querySelectorAll('#unifiedContent>.unifiedCard')[3].dataset.taskId===id",arg=ids[1])
            assert [j['id'] for j in call(case,'list')['jobs']][:4]==[ids[0],ids[2],ids[3],ids[1]]
            cards.nth(1).get_by_role('button',name='复制',exact=True).click()
            clone=page.locator('#unifiedContent>.unifiedCard').filter(has_text='任务 3 副本 1')
            expect(clone.get_by_text('待配置',exact=True)).to_be_visible()
            expect(clone.get_by_role('button',name='立即执行',exact=True)).to_be_disabled()
            expect(clone.get_by_role('switch')).to_be_disabled()
            clone.get_by_role('button',name='编辑',exact=True).click()
            edit=page.locator('dialog.modernUnifiedDialog[open]')
            expect(edit.get_by_role('textbox',name='任务名称')).to_have_value('任务 3 副本 1')
            page.keyboard.press('Escape')
            page.set_viewport_size({'width':390,'height':820})
            expect(cards.first).to_be_visible()
            page.wait_for_function("""()=>{const e=document.querySelector('#unifiedContent>.unifiedCard:not([hidden])');return e&&getComputedStyle(e).gridTemplateColumns.split(' ').length===1&&e.scrollWidth<=e.clientWidth+2}""")
            assert cards.first.evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            assert_left_alignment()
            expect(cards.first.locator('.unifiedCardHead').get_by_role('button',name='复制',exact=True)).to_be_visible()
            assert not errors,errors
            browser.close()
    finally:case.console.stop.set();case.doCleanups()


@pytest.mark.skipif(not os.environ.get('IPSYNC_CHROMIUM'),reason='Set IPSYNC_CHROMIUM for UI regression')
def test_all_task_pages_share_four_pixel_rows_and_card_layout():
    from playwright.sync_api import sync_playwright,expect
    case=test_webui.WebTests();case.setUp()
    try:
        for i in range(1,10):new(case,'备份任务 '+str(i),index=i)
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
            page.evaluate("""()=>{
              const base=cfg.tasks[0];
              cfg.tasks=Array.from({length:9},(_,i)=>({...base,name:'同步测试 '+(i+1),enabled:false,source:'/测速结果/测试-'+i+'.xlsx',target:'ip-'+i+'.txt'}));
              cfg.dns_tasks=Array.from({length:9},(_,i)=>({...dnsDefaults(),name:'DNS 测试 '+(i+1),record_name:'speed-'+i+'.example.com',source:'/测速结果/测试-'+i+'.xlsx',linked_task:cfg.tasks[i].name}));
              renderTasks();renderDnsTasks();
            }""")
            for view,root,selector in [('tasksView','tasks','.task'),('dnsView','dnsTasks','.task'),('unifiedArchiveView','unifiedContent','.unifiedCard')]:
                if root=='unifiedContent':page.locator('#unifiedSidebarNav').click()
                page.locator('[data-view="'+view+'"]').click()
                cards=page.locator('#'+root+'>'+selector+':not([hidden])')
                expect(cards).to_have_count(8)
                page.wait_for_function("""([root,selector])=>{const r=document.getElementById(root),c=r.querySelectorAll(selector+':not([hidden])');return c.length===8&&parseFloat(r.style.getPropertyValue('--task-page-row-height'))>72&&getComputedStyle(r).rowGap==='4px'}""",arg=[root,selector])
                geometry=cards.evaluate_all("""els=>els.map(e=>{const r=e.getBoundingClientRect(),g=e.querySelector('.taskDragHandle').getBoundingClientRect(),b=e.querySelector('.taskHeadCopyDelete,.unifiedCopyDelete').getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height,grip:g.bottom,copy:b.top,overflow:e.scrollWidth>e.clientWidth+2||e.scrollHeight>e.clientHeight+2}})""")
                print(view,geometry[0],geometry[-1])
                assert all(abs(b['top']-a['bottom']-4)<0.5 for a,b in zip(geometry,geometry[1:])),geometry
                assert all(x['grip']<=x['copy'] and not x['overflow'] for x in geometry),geometry
                assert geometry[-1]['bottom']<=900,geometry
                if root in ('tasks','dnsTasks'):
                    assert cards.first.evaluate("""e=>e.querySelector('.taskCardRun').getBoundingClientRect().bottom<=e.querySelector('.taskCardMetrics').getBoundingClientRect().top"""),root
                if os.environ.get('IPSYNC_CARD_SHOT'):page.screenshot(path=os.environ['IPSYNC_CARD_SHOT']+'-'+root+'.png')
                page.set_viewport_size({'width':390,'height':820})
                expect(cards.first).to_be_visible()
                page.wait_for_function("""([root,selector])=>{const e=document.querySelector('#'+root+'>'+selector+':not([hidden])');return e&&getComputedStyle(document.getElementById(root)).rowGap==='4px'&&e.scrollWidth<=e.clientWidth+2}""",arg=[root,selector])
                expect(cards.first.get_by_role('button',name='复制',exact=True)).to_be_visible()
                if root in ('tasks','dnsTasks'):
                    assert cards.first.evaluate("""e=>e.querySelector('.taskCardRun').getBoundingClientRect().bottom<=e.querySelector('.taskCardMetrics').getBoundingClientRect().top"""),root
                if os.environ.get('IPSYNC_CARD_SHOT'):page.screenshot(path=os.environ['IPSYNC_CARD_SHOT']+'-'+root+'-mobile.png')
                page.set_viewport_size({'width':1440,'height':900})
            assert not errors,errors
            browser.close()
    finally:case.console.stop.set();case.doCleanups()
