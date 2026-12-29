"""Real file-window template, controller rows and touch layout in Chromium."""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

STATIC=Path(__file__).resolve().parents[1]/'app'/'static'
HTML=re.sub(r'<script\b[^>]*>.*?</script>','',(STATIC/'index.html').read_text(encoding='utf-8'),flags=re.S|re.I)
UI=(STATIC/'ui.js').read_text(encoding='utf-8')
def part(a,b):
    start=UI.index(a)
    return UI[start:UI.index(b,start)]

HELPERS=r"""
for(const view of document.querySelectorAll('main>.view'))view.hidden=view.id!=='filesView';
const root=document.getElementById('fmWindowTemplate').content.firstElementChild.cloneNode(true);
const node=document.createElement('section');node.className='fmWindow fmFocused';node.append(root);
document.getElementById('fmDesktop').append(node);
document.getElementById('fmDesktop').classList.add('hasWindows');
document.querySelector('.fmDesktopEmpty').hidden=true;
const $=id=>root.querySelector('[id="'+id+'"]');
const fmLayoutKey='fm.files.1',fmPagerState={size:20};let ssh=null;
const fmViewModes={xl:'超大图标',large:'大图标',medium:'中图标',small:'小图标',list:'列表',details:'详细信息',tiles:'平铺',content:'内容'};
let prefs={};function uiPreference(k,v){return prefs[k]??v;}function uiRemember(k,v){prefs[k]=v;}
function el(t,v,c){const n=document.createElement(t);if(v!==undefined)n.textContent=v;if(c)n.className=c;return n;}
function button(label,fn,c='secondary'){const b=el('button',label,c);b.onclick=fn;return b;}
const fmState={scope:{service:'netdisk',profile_id:'cloud'},selected:new Set(),entries:Array.from({length:12},(_,i)=>({path:'文件目录/非常长的文件名称-'+i+'.txt',name:'非常长的文件名称用于检验窄屏不会被截断-'+i+'.txt',size:1024,directory:false,modified:'2026-12-28T12:00:00Z'})),busy:false,ready:true,searchResults:null,sort:'name',asc:true};
const fmVisible=()=>fmState.entries,fmChosen=()=>fmVisible().filter(x=>fmState.selected.has(x.path));
const pageSlice=x=>x,listPager=()=>el('div'),fmMediaKind=()=>'',fmImageSupported=()=>false,fmEditSupported=()=>true,fmOpenEditor=()=>{},fmImagePreview=()=>{},fmMediaPreview=()=>{},fmNavigate=()=>{},fmDownload=()=>{},fmFormatSize=n=>n+' B',fmType=e=>e.name.split('.').pop(),fmTopItems=x=>x,fmSameScope=()=>true,fmBindMoveTarget=()=>{},fmMessage=()=>{},fmButtons=()=>{},bindTableFit=()=>{},uiSortLabel=x=>x;
const notice=()=>{},copy=()=>{},fmMediaRequest=()=>{};
function fmColoredIcon(){return el('span','▣','fmDocIcon');}
let localDrag=null;const fmDirectMedia=async()=>null;
window.fetch=async()=>new Response(new Uint8Array(),{status:400});
"""

def main():
    with sync_playwright() as p:
        opts={'args':['--no-sandbox','--disable-dev-shm-usage']}
        if not Path(p.chromium.executable_path).exists() and Path('/usr/bin/chromium').exists():opts['executable_path']='/usr/bin/chromium'
        browser=p.chromium.launch(**opts)
        page=browser.new_page(viewport={'width':390,'height':844},has_touch=True)
        def route(r):
            name=r.request.url.split('?',1)[0].removeprefix('http://ipsync.test/')
            if not name:r.fulfill(status=200,content_type='text/html',body=HTML)
            elif name in ('ui.css','help-ui.css','mobile-files.css','mobile-tasks.css','mobile-shell.css','mobile-management.css','mobile-pagination.css') and (STATIC/name).exists():r.fulfill(status=200,content_type='text/css',body=(STATIC/name).read_text(encoding='utf-8'))
            else:r.fulfill(status=404)
        page.route('**/*',route);page.goto('http://ipsync.test/')
        page.add_style_tag(path=str(STATIC/'mobile-files.css'))
        page.add_script_tag(content=HELPERS+part("  const toolbar=root.querySelector('.fmToolbar')","  const $=id=>root.querySelector")+part('let fmPagerNode=null;','async function fmProperties')+';fmRenderRows();')
        for width,height in ((320,740),(360,780),(390,844),(430,932),(844,390)):
            page.set_viewport_size({'width':width,'height':height})
            page.wait_for_timeout(150)
            assert page.locator('.fmWindow .fmTable').evaluate('e=>e.scrollWidth<=e.clientWidth+2'), width
            assert page.locator('.fmWindow .fmTable').evaluate('e=>getComputedStyle(e).display')=='block'
            assert page.locator('.fmWindow .fmTable tbody tr').first.evaluate('e=>e.getBoundingClientRect().height')>=44
            nav=page.locator('.fmWindow .fmMobileNavToggle')
            assert nav.is_visible() and nav.get_attribute('aria-expanded')=='false'
            assert not page.locator('.fmWindow .fmPathBar').is_visible()
            nav.click()
            assert page.locator('.fmWindow .fmPathBar').is_visible()
            assert nav.get_attribute('aria-expanded')=='true'
            nav.click()
            assert not page.locator('.fmWindow .fmPathBar').is_visible()
            page.locator('.fmWindow .fmMobileToolsToggle').click()
            assert page.locator('.fmWindow #fmDelete').is_visible()
            page.locator('.fmWindow .fmMobileToolsToggle').click()
            assert not page.locator('.fmWindow #fmDelete').is_visible()
            assert page.locator('.fmWindow .fmViewArea').bounding_box()['height']>=100
            first=page.locator('.fmWindow #fmRows tr').first
            check=first.locator('input')
            first.locator('td').first.click(position={'x':2,'y':3});assert check.is_checked()
            page.locator('.fmWindow #fmRows tr').nth(1).locator('input').check()
            assert page.evaluate('fmState.selected.size')==2
            page.evaluate('fmState.selected.clear();fmRenderRows()')
        page.evaluate("fmState.entries[0].size=12*1024**4;fmRenderRows()")
        assert page.locator('.fmWindow .fmTable tbody tr').first.locator('.fmMobileAttribute').inner_text()=='12.0 TB'
        page.set_viewport_size({'width':1280,'height':900})
        large=page.locator('.fmWindow .fmTable tbody tr').first.locator('.fmSize')
        assert not large.locator('.fmMobileAttribute').is_visible()
        assert large.locator('.fmDesktopAttribute').inner_text()==str(12*1024**4)+' B'

        assert page.locator('.fmWindow .fmTable').evaluate('e=>getComputedStyle(e).display')=='table'
        assert not page.locator('.fmWindow .fmMobileNavToggle').is_visible()
        assert page.locator('.fmWindow .fmPathBar').is_visible()
        assert not page.locator('.fmWindow .fmMobileToolsToggle').is_visible()
        assert page.locator('.fmWindow #fmDelete').is_visible()
        browser.close()
    print('Mobile file manager 320/360/390/430 and landscape plus desktop regression passed')

if __name__=='__main__':main()
