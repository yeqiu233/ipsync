"""Six actual terminal tool windows with safe mocked SSH operations."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui

ROOT=Path(__file__).resolve().parents[1]
def main():
    case=test_webui.WebTests();case.setUp()
    try:
        hosts=[{'id':'a'*20,'label':'家中主机','host':'192.0.2.1','port':22,'protocol':'sftp','host_trusted':True,'group':'家中'},
               {'id':'b'*20,'label':'远程主机','host':'192.0.2.2','port':22,'protocol':'sftp','host_trusted':True,'group':'远程'},
               {'id':'c'*20,'label':'未验证主机','host':'192.0.2.3','port':22,'protocol':'sftp','host_trusted':False,'group':'家中'}]
        hosts.extend({'id':f'{i:020x}','label':f'其他主机 {i}','host':f'192.0.2.{i+10}','port':22,'protocol':'sftp','host_trusted':True,'group':'其他'} for i in range(12))
        commands=[{'name':'服务器命令','command':'uptime','group':'Linux'}];revision=['fixture-revision']
        builtin=[{'name':'内存使用','command':'free -h','group':'Linux'},{'name':'磁盘容量','command':'df -h','group':'Linux'}]
        jobs=[];calls=[];version={'revision':'historical','time':1767000000}
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            if u.path=='/terminal.js':
                source=(ROOT/'app/static/terminal.js').read_text()
                source=source[:source.rfind('})();')] + 'window.__fixtureTools=terminalTools;window.__fixtureAnsi=ansiDialog;\n})();'
                r.fulfill(content_type='application/javascript',body=source);return
            if u.path=='/api/server-connections' and obj and obj.get('action')=='list':
                r.fulfill(json={'entries':hosts,'groups':['家中','远程']});return
            if u.path=='/api/terminal' and obj:
                action=obj['action'];calls.append(obj)
                if action=='commands_get':reply={'revision':revision[0],'commands':commands,'builtins':builtin}
                elif action=='commands_versions':reply={'versions':[version]}
                elif action=='commands_version':reply={'commands':[{'name':'历史命令','command':'pwd','group':'Linux'}]}
                elif action=='commands_save':
                    assert obj['revision']==revision[0]
                    commands[:]=obj['commands'];revision[0]='updated';reply={'revision':revision[0],'commands':commands}
                elif action=='batch_list':reply={'jobs':jobs}
                elif action in ('inspect_create','batch_create'):
                    j={'id':'job1','command':'系统巡检' if action=='inspect_create' else obj['command'],'state':'success','persistent':False,'created':1767000000,'targets':[{'profile_id':i,'label':next(x['label'] for x in hosts if x['id']==i),'state':'success','exit_code':0,'stdout':'fixture output','stderr':''} for i in obj['hosts']]}
                    jobs.insert(0,j);reply={'job':j}
                elif action=='batch_detail':reply=next(j for j in jobs if j['id']==obj['id'])
                elif action=='list':reply={'sessions':[]}
                else:reply={'ok':True}
                r.fulfill(json=reply);return
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(8000)
            history=[{'command':'echo test','host':hosts[0]['id'],'label':hosts[0]['label'],'time':1767000000000},{'command':'pwd','host':hosts[1]['id'],'label':hosts[1]['label'],'time':1767000001000}]
            page.add_init_script("localStorage.setItem('ipsync.term.history',"+json.dumps(json.dumps(history))+");")
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg&&typeof window.__fixtureTools==='function'")
            page.locator('[data-view="terminalView"]').click()
            if not page.locator('#termActions').is_visible():page.locator('#termActionsToggle').click()
            def dialog(kind):
                return page.locator('dialog.terminalToolDialog.tu-'+kind+'[open]')
            shots=os.environ.get('IPSYNC_TERMINAL_SHOTS')
            def paired(d,selector):
                cards=d.locator(selector)
                expect(cards).to_have_count(2)
                a,b=[c.bounding_box() for c in cards.all()]
                assert abs(a['width']-b['width'])<=1 and abs(a['height']-b['height'])<=1 and abs(a['y']-b['y'])<=1,(selector,a,b)
            def picture(kind,mobile=True):
                d=dialog(kind);expect(d).to_be_visible()
                for selector in {'keys':['.tuKeysLayout>.tuCard'],'batch':['.tuBatchLayout>.tuCard'],'shared':['.tuSyncOperations>.tuCard'],'ansi':['.tuAnsiGrid>.tuCard']}.get(kind,[]):paired(d,selector)
                if kind in ('keys','batch','ansi'):
                    assert d.locator('.externalEditorBody').evaluate('e=>e.scrollHeight<=e.clientHeight+3'),kind
                if shots:d.screenshot(path=shots+'/'+kind+'.png')
                if mobile:
                    page.set_viewport_size({'width':390,'height':820})
                    # Resized desktop or mobile dialogs retain a scrollable body.
                    assert d.locator('.externalEditorBody').evaluate('e=>e.scrollWidth<=e.clientWidth+3'),kind
                    page.set_viewport_size({'width':1440,'height':900})
                return d
            page.locator('#termHistory').click();d=picture('history')
            d.get_by_label('按主机筛选',exact=True).select_option(hosts[1]['id'])
            expect(d.locator('.tuHistoryRow')).to_have_count(1)
            d.get_by_role('button',name='填入',exact=True).click()
            expect(page.locator('#termCommand')).to_have_value('pwd')
            page.locator('#termKeyConfig').click();d=picture('keys')
            d.get_by_role('button',name='Ctrl+D',exact=True).click()
            d.get_by_role('button',name='上移 Ctrl+D',exact=True).click()
            d.get_by_label('按键栏显示',exact=True).select_option('expanded')
            d.get_by_role('button',name='保存',exact=True).click()
            assert 'Ctrl+D' in page.evaluate("JSON.parse(localStorage.getItem('ipsync.term.keys'))")
            assert page.evaluate("JSON.parse(localStorage.getItem('ipsync.term.keyMode'))")=='expanded'
            page.locator('#termConnectionOptions').click();d=picture('connection')
            d.get_by_label('同时连接上限',exact=True).fill('5');d.get_by_role('button',name='15 分钟',exact=True).click();d.locator('input[value="http"]').check()
            d.get_by_role('button',name='保存',exact=True).click()
            assert page.evaluate("JSON.parse(localStorage.getItem('ipsync.terminalConnection'))")=={'idle':900,'transport':'http','limit':5}
            page.evaluate("""()=>{const lines=['INFO boot','ERROR first','ERROR second'];const term={buffer:{active:{length:lines.length,getLine:i=>({length:lines[i].length,translateToString:()=>lines[i],getCell:c=>({getChars:()=>lines[i][c],getWidth:()=>1})})}},scrollToLine:i=>window.fixtureLine=i,select:()=>{},scrollToBottom:()=>{},focus:()=>{},clear:()=>{},write:()=>{}};window.__fixtureTools({host:{label:'测试主机'},connected:true,term});}""")
            d=picture('search');d.get_by_label('搜索终端输出',exact=True).fill('ERROR');d.get_by_role('button',name='搜索',exact=True).click()
            expect(d.locator('.tuSearchResult')).to_have_count(2);d.get_by_role('button',name='↓ 下一个',exact=True).click();assert page.evaluate('fixtureLine')==2
            d.get_by_role('tab',name='日志与输出').click()
            paired(d,'.tuLogLayout>.tuCard');paired(d,'.tuCleanupGrid>.tuActionRow')
            if shots:d.screenshot(path=shots+'/logs.png')
            page.set_viewport_size({'width':390,'height':820})
            page.wait_for_function("()=>{const [a,b]=[...document.querySelectorAll('dialog.tu-search[open] .tuLogLayout>.tuCard')].map(x=>x.getBoundingClientRect());return Math.abs(a.x-b.x)<1&&b.y>=a.bottom;}")
            a,b=[c.bounding_box() for c in d.locator('.tuLogLayout>.tuCard').all()];assert b['y']>=a['y']+a['height']-1,(a,b)
            assert d.locator('.externalEditorBody').evaluate('e=>e.scrollWidth<=e.clientWidth+3')
            page.set_viewport_size({'width':1440,'height':900})
            d.get_by_role('button',name='开始录制',exact=True).click()
            expect(d.get_by_text('录制中',exact=True)).to_be_visible();d.get_by_role('button',name='暂停显示',exact=True).click()
            expect(d.get_by_role('button',name='继续显示',exact=True)).to_be_visible();d.get_by_role('button',name='关闭',exact=True).click()
            page.evaluate('window.__fixtureAnsi()');d=picture('ansi')
            expect(d.locator('input[type=color]')).to_have_count(16)
            d.get_by_role('button',name='保存',exact=True).click()
            page.locator('#termSplitMode').click();d=picture('split')
            expect(d.locator('.tuSplitChoice')).to_have_count(4)
            d.get_by_role('button',name='关闭',exact=True).click()
            page.locator('#termBatchJobs').click();d=picture('batch')
            d.get_by_label('主机分组筛选',exact=True).select_option('家中');d.get_by_role('button',name='选择筛选结果').click()
            expect(d.get_by_label('选择主机 家中主机',exact=True)).to_be_checked();expect(d.get_by_label('选择主机 未验证主机',exact=True)).to_be_disabled()
            d.get_by_label('任务类型',exact=True).select_option('inspect');expect(d.get_by_label('并行度',exact=True)).not_to_be_visible()
            d.get_by_role('button',name='开始巡检').click()
            page.locator('dialog.decisionDialog[open]').get_by_role('button',name='执行',exact=True).click()
            expect(d.locator('.tuJobRow')).to_have_count(1)
            sent=next(x for x in calls if x['action']=='inspect_create');assert sent['hosts']==[hosts[0]['id']] and sent['workers']==1 and sent['timeout']==30 and 'command' not in sent,sent
            d.get_by_role('button',name='详情').click();expect(dialog('result').get_by_text('fixture output',exact=True)).to_be_visible()
            dialog('result').get_by_role('button',name='关闭',exact=True).click();d.get_by_role('button',name='关闭',exact=True).click()
            page.locator('#termSharedCommands').click();d=picture('shared')
            d.get_by_role('tab',name='内置命令').click();d.get_by_role('button',name='选择全部可添加').click();d.get_by_role('button',name='加入所选命令').click()
            assert len(page.evaluate("JSON.parse(localStorage.getItem('ipsync.terminalCommands'))"))==2
            d.get_by_role('tab',name='同步管理').click();d.get_by_text('核对两端命令内容',exact=True).click();expect(d.get_by_text('服务器命令',exact=True)).to_be_visible();d.get_by_text('核对两端命令内容',exact=True).click();d.get_by_role('button',name='本地 → 服务器').click();page.locator('dialog.decisionDialog[open]').get_by_role('button',name='上传',exact=True).click();expect(d.get_by_text('两端命令库一致。',exact=True)).to_be_visible()
            d.get_by_label('自动同步',exact=True).click();page.locator('dialog.decisionDialog[open]').get_by_role('button',name='启用',exact=True).click();expect(d.get_by_label('自动同步',exact=True)).to_be_checked()
            d.get_by_role('tab',name='版本历史').click();d.get_by_role('button',name='载入本地').click();page.locator('dialog.decisionDialog[open]').get_by_role('button',name='载入本地',exact=True).click()
            page.wait_for_function("()=>JSON.parse(localStorage.getItem('ipsync.terminalCommands'))?.[0]?.name==='历史命令'")
            assert page.evaluate("JSON.parse(localStorage.getItem('ipsync.commandSync')).enabled") is False
            assert len([x for x in calls if x['action']=='commands_save'])==1
            assert not errors,errors
            browser.close()
    finally:case.doCleanups()
    print('Browser: six terminal tools, desktop/mobile layouts and safe mock interactions passed')
if __name__=='__main__':main()
