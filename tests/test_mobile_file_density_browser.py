"""Full authenticated file manager and actual shared terminal file controller."""
from pathlib import Path
import os
import re
import tempfile
import threading
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright
from webui import Console,make_handler
from test_mobile_console_browser import navigate,geometry
from test_mobile_content_browser import check_rows
import yaml

ROOT=Path(__file__).resolve().parents[1]
FILES=[f'目录 {i:02d}' for i in range(30)]
LONG='一个很长的无空格文件名称用于检验移动端完整换行及后续文件不重叠' * 2+'.txt'
SIZES={'容量样例-3.5GB.bin':int(3.5*1024**3),'容量样例-12TB.bin':12*1024**4,LONG:9_000_000_000_000_000,'大小未知.bin':None}
SHOTS=Path(os.environ.get('MOBILE_FILE_DENSITY_SHOTS',str(Path(tempfile.gettempdir())/'ipsync-mobile-file-density')))

def screenshot(page,name,width):
    if width in (370,390):
        SHOTS.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(SHOTS/(name+'-'+str(width)+'.png')),animations='disabled')

def column_geometry(win,width,label):
    result=win.locator('.fmTable').evaluate("""table=>{
      const r=e=>e.getBoundingClientRect(),mid=b=>(b.top+b.bottom)/2,center=b=>(b.left+b.right)/2,
        near=(a,b)=>Math.abs(a-b)<2.1, errors=[];
      const header=[...table.tHead.rows[0].cells],h=header.map(r),ssh=!!table.closest('.termFileWorkspace'),dateIndex=ssh?4:2,typeIndex=3,sizeIndex=ssh?2:4,favIndex=ssh?6:5;
      if(ssh&&header.slice(1).map(x=>x.querySelector('[data-fm-sort]')?.dataset.fmSort||x.textContent.trim()).join(',')!=='name,size,type,modified,权限,收藏')errors.push(['terminal header order']);
      for(const [i,row] of [...table.tBodies[0].rows].entries()){
        const cells=[...row.cells],c=cells.map(r),label=r(cells[1].querySelector('.fmFileName>span:last-child')),
          icon=r(cells[1].querySelector('.fmDocIcon')),favorite=r(cells[favIndex].querySelector('button')),
          date=cells[dateIndex],dateStyle=getComputedStyle(date),dateX=c[dateIndex].left+parseFloat(dateStyle.paddingLeft);
        if(!near(label.left,dateX)||Math.abs(c[dateIndex].top-c[1].bottom)>2||icon.right>label.left+1)
          errors.push(['name/date alignment',i,label.left,dateX,c[dateIndex].top,c[1].bottom,icon.right]);
        if(!near(mid(icon),mid(r(row))))errors.push(['icon vertically centered',i,mid(icon),mid(r(row))]);

        if(!near(h[1].left+parseFloat(getComputedStyle(header[1]).paddingLeft),label.left)||!near(h[dateIndex].left+parseFloat(getComputedStyle(header[dateIndex]).paddingLeft),dateX))
          errors.push(['identity header alignment',i]);
        for(const index of [typeIndex,sizeIndex,favIndex]){
          if(!near(h[index].left,c[index].left)||!near(h[index].right,c[index].right)||!near(mid(c[index]),mid(r(row))))
            errors.push(['attribute track',i,index,h[index].left,c[index].left,h[index].right,c[index].right,mid(c[index]),mid(r(row))]);
          if(cells[index].scrollWidth>cells[index].clientWidth+2)errors.push(['attribute overflow',i,index,cells[index].textContent]);
        }
        if(!near(center(favorite),center(h[favIndex])))errors.push(['favorite centering',i,center(favorite),center(h[favIndex])]);
        const missing=cells[sizeIndex].textContent==='—',sizeAlign=getComputedStyle(cells[sizeIndex]).textAlign;
        if(!near(center(h[typeIndex]),center(r(header[typeIndex].querySelector('button'))))||getComputedStyle(header[sizeIndex]).textAlign!==(ssh?'center':'right')||sizeAlign!==(ssh||missing?'center':'right'))
          errors.push(['type/size alignment',i,missing,sizeAlign]);
        if(missing){
          const range=document.createRange();range.selectNodeContents(cells[sizeIndex]);
          if(!near(center(range.getBoundingClientRect()),center(c[sizeIndex])))errors.push(['dash alignment',i,center(range.getBoundingClientRect()),center(c[sizeIndex])]);
        }
        if(date.scrollWidth>date.clientWidth+2)errors.push(['date overflows',i,date.textContent]);
      }
      return {count:table.tBodies[0].rows.length,errors};
    }""")
    assert result['count'] and not result['errors'],(width,label,result)

def check_panel(page,win,width,terminal=False):
    label='terminal' if terminal else 'file-manager'
    geo=win.locator('.fmTable tbody tr').evaluate_all("""rows=>{
      const boxes=rows.map(e=>e.getBoundingClientRect()),short=boxes.slice(0,-1).map(b=>Math.round(b.height));
      return {short,tableWidth:rows[0]?.closest('table').getBoundingClientRect().width,last:boxes.at(-1)?.height};
    }""")
    assert len(geo['short'])>=9 and min(geo['short'])>=44 and max(geo['short'])<=54,(width,label,geo)
    check_rows(page,('#terminalView .termFileWorkspace' if terminal else '#filesView .fmWindow.fmFocused')+' .fmTable tbody tr',f'{width} {label}',10)
    column_geometry(win,width,label)
    assert win.locator('.fmTable thead tr').bounding_box()['height']<=40
    nav=win.locator('.fmMobileNavToggle')
    assert nav.get_attribute('aria-expanded')=='false'
    assert not win.locator('.fmPathBar').is_visible()
    assert win.locator('.fmToolbar').is_visible()
    folded=win.locator('.fmViewArea').bounding_box()['height']
    screenshot(page,label+'-folded',width)
    nav.click()
    assert nav.get_attribute('aria-expanded')=='true'
    assert win.locator('.fmPathBar').is_visible()
    assert win.locator('[data-fm-id="fmSearch"]').is_visible()
    screenshot(page,label+'-expanded',width)
    nav.click()
    assert not win.locator('.fmPathBar').is_visible()
    assert win.locator('.fmViewArea').bounding_box()['height']>=folded-2
    more=win.locator('.fmMobileToolsToggle')
    more.click();assert win.locator('[data-fm-id="fmDelete"]').is_visible()
    more.click();assert not win.locator('[data-fm-id="fmDelete"]').is_visible()
    first=win.locator('.fmTable tbody tr').first
    first.locator('.fmDocIcon').scroll_into_view_if_needed()
    assert first.locator('.fmDocIcon').evaluate('e=>{const r=e.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return !!hit&&hit.closest(".fmFileName")===e.closest(".fmFileName")}'),(width,label)
    first.locator('input').check()
    assert first.locator('input').is_checked()
    first.locator('input').uncheck()
    favorite=first.locator('.fmFavoriteStar')
    before=favorite.get_attribute('aria-pressed')
    favorite.click();assert favorite.get_attribute('aria-pressed')!=before
    favorite.click();assert favorite.get_attribute('aria-pressed')==before
    pager=win.locator('.fmFooter>.listPager')
    assert pager.is_visible()
    assert pager.evaluate('e=>e.scrollWidth<=e.clientWidth+2'),(width,label)
    pager.locator('select').select_option('20')
    pager.get_by_role('button',name='下一页',exact=True).click()
    assert win.locator('.fmTable tbody tr').count()==14
    long=win.get_by_text(LONG,exact=True)
    long.scroll_into_view_if_needed()
    assert long.evaluate('e=>e.scrollHeight<=e.clientHeight+2'),width
    column_geometry(win,width,label+' long-name')
    for file,expected in [('容量样例-3.5GB.bin','3.5 GB'),('容量样例-12TB.bin','12.0 TB'),(LONG,'8.0 PB')]:
        size=win.locator('.fmTable tbody tr').filter(has=page.get_by_text(file,exact=True)).locator('.fmSize')
        assert size.locator('.fmMobileAttribute').inner_text()==expected,(width,file,size.inner_text())
        assert size.locator('.fmDesktopAttribute').is_hidden()
        assert size.get_attribute('aria-label')==f"{SIZES[file]:,} B"
    wrap=win.locator('.fmTableWrap')
    wrap.evaluate('e=>{e.scrollTop=e.scrollHeight}')
    reach=wrap.evaluate("""e=>{
      const last=e.querySelector('tbody tr:last-child'),ssh=!!e.closest('.termFileWorkspace'),date=last.cells[ssh?4:2].getBoundingClientRect(),fav=last.cells[ssh?6:5].getBoundingClientRect(),box=e.getBoundingClientRect();
      const main=e.closest('.fmMain'),footer=main.querySelector('.fmFooter').getBoundingClientRect();
      return {date:date.bottom,favorite:fav.bottom,bottom:Math.min(box.bottom,footer.top,main.getBoundingClientRect().bottom,innerHeight),remaining:e.scrollHeight-e.scrollTop-e.clientHeight};
    }""")
    unknown=win.locator('.fmTable tbody tr').filter(has=page.get_by_text('大小未知.bin',exact=True)).locator('.fmSize')
    assert unknown.inner_text()=='—' and unknown.evaluate('e=>getComputedStyle(e).textAlign')=='center'
    assert reach['remaining']<=2 and reach['date']<=reach['bottom']+2 and reach['favorite']<=reach['bottom']+2,(width,label,reach)
    screenshot(page,label+'-long-name',width)
    for sort in ('size','type','modified','name'):
        button=win.locator('[data-fm-sort="'+sort+'"]');button.click()
        order=button.locator('..').get_attribute('aria-sort')
        assert order in ('ascending','descending')
        if sort=='size':
            paths=win.locator('.fmTable tbody tr').evaluate_all('rows=>rows.map(r=>r.dataset.sshPath)')
            values=[SIZES[path] if SIZES[path] is not None else -1 for path in paths if path in SIZES]
            assert len(values)==4 and values==sorted(values,reverse=order=='descending'),(width,label,values,order)

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'));cfg['tasks']=[];cfg['dns_tasks']=[]
        source=data/'config.yaml';source.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=Console(source,data);storage=data/'unified-files';storage.mkdir(exist_ok=True)
        for name in FILES:(storage/name).mkdir()
        for name in SIZES:(storage/name).write_text('fixture')
        server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height in ((320,740),(360,780),(370,780),(379,780),(390,844),(430,932),(844,390)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    navigate(page,'[data-view="filesView"]',None,'#filesView')
                    page.wait_for_function("()=>window.fmState?.connections")
                    host=page.locator('#fmStorageHost')
                    if not host.is_visible():page.locator('#fmStorageToggle').click()
                    host.get_by_role('tab',name=re.compile('本地')).click()
                    def local_list(r):
                        obj=r.request.post_data_json
                        if obj.get('action')=='list' and obj.get('service')=='local':
                            res=r.fetch();result=res.json()
                            for entry in result.get('entries',[]):
                                if not entry.get('directory'):
                                    entry.update(size=SIZES[entry['name']],modified='2099-12-31T23:59:59+08:00')
                            r.fulfill(response=res,json=result)
                        else:r.continue_()
                    page.route('**/api/storage/files',local_list)
                    host.get_by_text('本地同步文件',exact=True).click()
                    win=page.locator('.fmWindow.fmFocused')
                    win.get_by_text(FILES[0],exact=True).wait_for()
                    page.evaluate("()=>spacingRefresh({'spacing.mobile.filesView.tableRowMode':0,'spacing.mobile.filesView.tableRowFixedHeight':36,'spacing.mobile.filesView.rowMinHeight':84})")
                    win.locator('.fmFooter>.listPager select').select_option('20')
                    geometry(page,width,'dense files')
                    check_panel(page,win,width)
                    title=win.locator('.fmTitleBar')
                    assert title.bounding_box()['height']<=36,width
                    assert page.locator('#fmDock').bounding_box()['height']<=40,width
                    # Default floating navigation may overlap the reserved dock
                    # corner but must not obscure the dock count or pager input.
                    menu=page.locator('#navOpen');count=page.locator('#fmDockCount');jump=win.locator('.fmFooter>.listPager input')
                    def intersects(a,b):
                        x,y=max(a['x'],b['x']),max(a['y'],b['y'])
                        return min(a['x']+a['width'],b['x']+b['width'])-x>1 and min(a['y']+a['height'],b['y']+b['height'])-y>1
                    assert not intersects(menu.bounding_box(),count.bounding_box()),(width,menu.bounding_box(),count.bounding_box())
                    assert not intersects(menu.bounding_box(),jump.bounding_box()),(width,menu.bounding_box(),jump.bounding_box())
                    dock=page.locator('#fmDock');tab=dock.locator('.fmWindowTab').first
                    d,t,c,m=dock.bounding_box(),tab.bounding_box(),count.bounding_box(),menu.bounding_box()
                    left=t['x']-d['x'];right=d['x']+d['width']-c['x']-c['width']
                    assert 6<=left<=18 and 4<=right<=18,(width,left,right)
                    assert m['x']+m['width']<=c['x']+1 and t['x']+t['width']<=m['x']+1,(width,t,c,m)
                    screenshot(page,'dock-default',width)
                    # A saved/user-positioned button isn't relocated by the
                    # dock rule, and releases its tab-width reservation.
                    page.evaluate("()=>{localStorage.setItem('ipsync.navFloatPosition',JSON.stringify({x:20,y:150}));window.dispatchEvent(new Event('ipSharedDisplayLoaded'))}")
                    assert menu.bounding_box()['x']==20
                    assert count.evaluate("e=>parseFloat(getComputedStyle(e).marginInlineStart)<8"),count.evaluate("e=>getComputedStyle(e).marginInlineStart")
                    screenshot(page,'dock-custom-nav',width)
                    page.evaluate("()=>{localStorage.removeItem('ipsync.navFloatPosition');window.dispatchEvent(new Event('ipSharedDisplayLoaded'))}")

                    # Use the actual terminal-file template and controller, with
                    # fake list responses rather than creating a real SSH session.
                    navigate(page,'[data-view="terminalView"]',None,'#terminalView')
                    entries=[{'name':name,'path':name,'directory':True,'size':None,'modified':1798430400,'permissions':'drwx------'} for name in FILES]
                    entries.extend({'name':name,'path':name,'directory':False,'size':size,'modified':'2099-12-31T23:59:59+08:00','permissions':'-rw-r--r--'} for name,size in SIZES.items())
                    fake={'id':'test-ssh','label':'测试服务器','root':'/home/fixture','protocol':'sftp'}
                    def route(r):
                        data=r.request.post_data_json
                        if data.get('action')=='connections':r.fulfill(json={'server':[fake],'webdav':[],'github':[],'local':[],'netdisk':[]})
                        elif data.get('action')=='list' and data.get('service')=='server':r.fulfill(json={'path':data.get('path',''),'entries':entries,'max_bytes':None})
                        else:r.continue_()
                    page.route('**/api/storage/files',route)
                    page.evaluate("""async host=>{
                      const files=document.getElementById('fmWindowTemplate').content.firstElementChild.cloneNode(true);
                      files.classList.add('termFileWorkspace');
                      for(const e of files.querySelectorAll('[id]')){e.dataset.fmId=e.id;e.id='fixture-'+e.id;}
                      files.querySelector('.fmStoragePanel').hidden=true;
                      const pane=document.getElementById('termFiles');pane.append(files);
                      document.getElementById('termSplit').classList.remove('termFilesHidden');
                      pane.hidden=false;files.hidden=false;
                      const controller=createFileController(files,()=>{},{rmrfProfile:host.id,absolute:p=>host.root+'/'+p,cd:()=>{}});
                      await controller.selectServer(host);
                    }""",fake)
                    term=page.locator('#termFiles .termFileWorkspace')
                    term.get_by_text(FILES[0],exact=True).wait_for()
                    term.locator('.fmFooter>.listPager select').select_option('20')
                    geometry(page,width,'dense terminal files')
                    assert term.locator('tbody td.fmPermissions').first.inner_text()=='drwx------'
                    assert term.locator('tbody td:nth-child(5)').first.inner_text()!='—'
                    check_panel(page,term,width,terminal=True)
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();thread.join(timeout=3)
    print('Mobile file manager and terminal 320/360/370/379/390/430/844 compact content and controls passed')

if __name__=='__main__':main()
