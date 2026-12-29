"""Phone task list scroll/resize/pager regression using real shell, styles and paginator."""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

STATIC=Path(__file__).resolve().parents[1]/'app'/'static'
HTML=re.sub(r'<script\b[^>]*>.*?</script>','',(STATIC/'index.html').read_text(encoding='utf-8'),flags=re.S|re.I)
UI=(STATIC/'ui.js').read_text(encoding='utf-8')
def part(a,b):
    start=UI.index(a)
    return UI[start:UI.index(b,start)]

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':390,'height':844})
        def route(r):
            name=r.request.url.split('?',1)[0].removeprefix('http://ipsync.test/')
            if not name:r.fulfill(status=200,content_type='text/html',body=HTML)
            elif name in {'ui.css','help-ui.css','mobile-shell.css','mobile-tasks.css','mobile-files.css','mobile-management.css','mobile-pagination.css'} and (STATIC/name).exists():r.fulfill(status=200,content_type='text/css',body=(STATIC/name).read_text(encoding='utf-8'))
            else:r.fulfill(status=404)
        page.route('**/*',route)
        page.goto('http://ipsync.test/')
        page.add_script_tag(content=(STATIC/'layout-preferences.js').read_text(encoding='utf-8'))
        page.add_script_tag(content="""
          window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
          window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
          window.uiPreference=(k,defaultValue)=>defaultValue;
          window.uiRemember=()=>{};
          window.readSystemPreferences=()=>({pageSize:20,rememberPage:true});
        """+part('function validPageSize(','function normalizeSystemPreferences(')+part('function uiPageState(','\n')+part('function bindPageSizeSelect(','function selectOverviewPage('))
        for view,id,scope in [('tasksView','tasks','tasksView'),('dnsView','dnsTasks','dnsView'),('unifiedView','unifiedContent','unifiedArchiveView')]:
            page.set_viewport_size({'width':390,'height':844})
            page.evaluate("""([view,id,scope])=>{
              for(const v of document.querySelectorAll('main > .view'))v.hidden=v.id!==view;
              document.body.dataset.spacingActive=scope;
              let style=document.getElementById('testSpacing');if(!style){style=document.createElement('style');style.id='testSpacing';document.head.append(style);}
              style.textContent=spacingCSS({},'mobile',scope);
              const root=document.getElementById(id);root.replaceChildren();
              if(id==='unifiedContent')root.dataset.pageKey='unifiedContent.archive';
              for(let i=0;i<24;i++){const card=el('article','任务 '+i,id==='unifiedContent'?'unifiedCard':'task');card.append(el('p','测试内容'));card.style.minHeight='210px';root.append(card);}
              paginateRendered(root);document.querySelector('.workspace').scrollTop=0;
            }""",[view,id,scope])
            root=page.locator('#'+id)
            pager=page.locator('#'+id+' + .listPager')
            assert pager.locator('select').is_enabled()
            pager.locator('select').select_option('20')
            assert root.evaluate("n=>[...n.children].filter(x=>!x.hidden).length")==20
            assert root.evaluate("n=>n.scrollHeight<=n.clientHeight+1")
            geometry=page.evaluate("""() => {const w=document.querySelector('.workspace'),m=document.querySelector('main'),r=w.getBoundingClientRect();return {width:r.width,viewport:innerWidth,height:r.height,viewportHeight:innerHeight,scrollWidth:w.scrollWidth,clientWidth:w.clientWidth,scrollHeight:w.scrollHeight,clientHeight:w.clientHeight,mainHeight:m.getBoundingClientRect().height,mainWidth:m.scrollWidth,mainClientWidth:m.clientWidth};}""")
            assert geometry['scrollHeight']>geometry['clientHeight'] and geometry['mainHeight']>geometry['height'],geometry
            assert geometry['width']<=geometry['viewport']+1 and geometry['height']<=geometry['viewportHeight']+1,geometry
            assert geometry['scrollWidth']<=geometry['clientWidth']+1 and geometry['mainWidth']<=geometry['mainClientWidth']+1,geometry
            pager.scroll_into_view_if_needed()
            assert page.locator('.workspace').evaluate("n=>n.scrollTop>0")
            assert pager.is_visible()
            pager.get_by_role('button',name='下一页',exact=True).click()
            assert root.evaluate("n=>[...n.children].filter(x=>!x.hidden).length")==4
            page.set_viewport_size({'width':1280,'height':844})
            page.evaluate("scope=>{document.getElementById('testSpacing').textContent=spacingCSS({},'desktop',scope);scheduleTaskPagination();}",scope)
            page.wait_for_function("id=>{const s=document.getElementById(id).nextElementSibling.querySelector('select');return s.disabled&&s.value==='8'}",arg=id)
            assert pager.locator('select').input_value()=='8'
            page.set_viewport_size({'width':390,'height':844})
            page.evaluate("scope=>{document.getElementById('testSpacing').textContent=spacingCSS({},'mobile',scope);scheduleTaskPagination();}",scope)
            page.wait_for_function("id=>{const s=document.getElementById(id).nextElementSibling.querySelector('select');return !s.disabled&&s.value==='20'}",arg=id)
            assert pager.locator('select').input_value()=='20'
        browser.close()
    print('Mobile task, DNS and unified scrolling with selectable pagination passed')

if __name__=='__main__':main()
