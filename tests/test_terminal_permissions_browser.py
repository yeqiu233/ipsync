"""Production terminal controller: unified single and multi permission dialog."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        host={'id':'a'*20,'label':'测试服务器','root':'/home/fixture','protocol':'sftp','category':'server'}
        entries=[{'name':n,'path':n,'directory':d,'size':None if d else 10,'modified':1798430400,'permissions':p} for n,d,p in [('folder',True,'drwxr-xr-x'),('a.txt',False,'-rw-r--r--'),('b.txt',False,'-rw-------')]]
        def route(r):
            u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
            obj=r.request.post_data_json if r.request.method=='POST' else None
            if u.path=='/api/storage/files' and obj:
                if obj.get('action')=='connections':r.fulfill(json={'server':[host],'webdav':[],'github':[],'local':[],'netdisk':[]});return
                if obj.get('action')=='list':r.fulfill(json={'path':obj.get('path',''),'entries':entries,'max_bytes':None});return
            response=case.post(path,obj) if obj is not None else case.get(path)
            r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1360,'height':850});page.set_default_timeout(8000)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg")
            page.locator('[data-view="terminalView"]').click()
            page.evaluate("""async host=>{
              const files=document.getElementById('fmWindowTemplate').content.firstElementChild.cloneNode(true);
              files.classList.add('termFileWorkspace');
              for(const e of files.querySelectorAll('[id]')){e.dataset.fmId=e.id;e.id='fixture-'+e.id;}
              files.querySelector('.fmStoragePanel').hidden=true;
              const pane=document.getElementById('termFiles');pane.append(files);
              document.getElementById('termSplit').classList.remove('termFilesHidden');pane.hidden=false;files.hidden=false;
              window.permissionCalls=[];const modes={'folder':0o755,'a.txt':0o644,'b.txt':0o600};
              window.permController=createFileController(files,()=>{},{rmrfProfile:host.id,absolute:p=>host.root+'/'+p,cd:()=>{},
               inspectPermissions:async items=>{permissionCalls.push({inspect:items});return {items:items.map(x=>({...x,mode:modes[x.path],uid:1000,gid:1000}))};},
               batchPermissions:async(items,mode,uid,gid,recursive)=>{permissionCalls.push({items,mode,uid,gid,recursive});return {changed:items.length,skipped:0};}});
              await permController.selectServer(host);
            }""",host)
            pane=page.locator('#termFiles .termFileWorkspace')
            def menu(name):
                pane.get_by_text(name,exact=True).first.click(button='right')
                m=page.locator('.sshContextMenu')
                expect(m.get_by_role('menuitem',name='文件权限',exact=True)).to_have_count(1)
                expect(m.get_by_text('批量权限 / 属主属组',exact=True)).to_have_count(0)
                m.get_by_role('menuitem',name='文件权限',exact=True).click()
                dlg=page.locator('dialog.sshPermissionsDialog[open]')
                expect(dlg.get_by_label('修改权限')).to_be_enabled()
                return dlg
            d=menu('a.txt')
            a,b=[c.bounding_box() for c in d.locator('.sshPermCard').all()]
            assert abs(a['width']-b['width'])<=1 and abs(a['height']-b['height'])<=1 and abs(a['y']-b['y'])<=1,(a,b)
            expect(d.get_by_label('八进制权限')).to_have_value('0644')
            expect(d.get_by_label('用户组 写入')).not_to_be_checked()
            d.get_by_label('用户组 写入').check()
            expect(d.get_by_label('八进制权限')).to_have_value('0664')
            if os.environ.get('IPSYNC_PERM_SCREENSHOT'):d.screenshot(path=os.environ['IPSYNC_PERM_SCREENSHOT'])
            d.get_by_role('button',name='应用修改').click()
            expect(d).to_have_count(0)
            call=page.evaluate("permissionCalls.at(-1)")
            assert call['mode']==0o664 and call['uid'] is None and len(call['items'])==1,call
            page.wait_for_function("()=>permController.state.ready&&!permController.state.busy")
            page.evaluate("()=>{permController.state.selected=new Set(['a.txt','b.txt'])}")
            d=menu('b.txt')
            expect(d.get_by_text('权限不一致',exact=True)).to_be_visible()
            expect(d.get_by_label('修改权限')).not_to_be_checked()
            d.get_by_label('修改权限').check()
            d.get_by_role('button',name='0755',exact=True).click()
            d.get_by_label('修改属主属组').check();d.get_by_label('属主 UID').fill('1002');d.get_by_label('属组 GID').fill('1003')
            d.get_by_role('button',name='应用修改').click()
            page.locator('dialog.decisionDialog[open]').get_by_role('button',name='修改',exact=True).click()
            expect(d).to_have_count(0)
            call=page.evaluate("permissionCalls.at(-1)")
            assert call['mode']==0o755 and call['uid']==1002 and call['gid']==1003 and {x['path'] for x in call['items']}=={'a.txt','b.txt'},call
            page.wait_for_function("()=>permController.state.ready&&!permController.state.busy")
            d=menu('folder')
            expect(d.get_by_label('递归修改子项权限')).to_be_visible()
            d.get_by_label('递归修改子项权限').check()
            page.set_viewport_size({'width':390,'height':820})
            boxes=[x.bounding_box() for x in d.locator('.sshPermCard').all()]
            assert boxes[1]['y']>boxes[0]['y'],boxes
            assert d.locator('.externalEditorBody').evaluate('e=>e.scrollWidth<=e.clientWidth+2')
            d.get_by_role('button',name='应用修改').click()
            page.locator('dialog.decisionDialog[open]').get_by_role('button',name='修改',exact=True).click()
            expect(d).to_have_count(0)
            assert page.evaluate("permissionCalls.at(-1).recursive") is True
            assert not errors,errors
            browser.close()
    finally:case.doCleanups()
    print('Browser: single entry, matrix/octal, mixed multi-selection, ownership, recursive and mobile layout passed')
if __name__=='__main__':main()
