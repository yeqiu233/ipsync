"""Exercise production file-controller rendering with mocked storage responses."""
from pathlib import Path
from playwright.sync_api import sync_playwright
STATIC=Path(__file__).resolve().parents[1]/'app/static'
source=(STATIC/'ui.js').read_text(encoding='utf-8')
start=source.index('let fmPagerNode=null;')
end=source.index('async function fmProperties',start)
helpers=r"""
const root=document.querySelector('.fmWorkspace'),$=id=>root.querySelector('[id="'+id+'"]');
const fmLayoutKey='fm.files.1',fmPagerState={size:20},ssh=null;
const fmViewModes={xl:'超大图标',large:'大图标',medium:'中图标',small:'小图标',list:'列表',details:'详细信息',tiles:'平铺',content:'内容'};
let prefs={};function uiPreference(k,v){return prefs[k]??v;}function uiRemember(k,v){prefs[k]=v;}
function el(t,v,c){const n=document.createElement(t);if(v!==undefined)n.textContent=v;if(c)n.className=c;return n;}
function button(label,fn,c='secondary'){const b=el('button',label,c);b.onclick=fn;return b;}
const fmState={scope:{service:'local',profile_id:'unified-files'},selected:new Set(),entries:[{path:'a.png',name:'a.png',size:10},{path:'b.txt',name:'b.txt',size:20}],busy:false,ready:true,searchResults:null,sort:'name',asc:true};
const fmVisible=()=>fmState.entries,fmChosen=()=>fmVisible().filter(x=>fmState.selected.has(x.path));
const pageSlice=x=>x,listPager=()=>el('div'),fmMediaKind=()=>'',fmImageSupported=n=>n.endsWith('.png'),fmEditSupported=()=>true,fmOpenEditor=()=>{},fmImagePreview=()=>{},fmMediaPreview=()=>{},fmNavigate=()=>{},fmDownload=()=>{},fmFormatSize=n=>n+' B',fmType=e=>e.name.split('.').pop(),fmTopItems=x=>x,fmSameScope=()=>true,fmBindMoveTarget=()=>{},fmMessage=()=>{},fmButtons=()=>{},bindTableFit=()=>{},uiSortLabel=x=>x;
function fmColoredIcon(){return el('span','▣','fmDocIcon');}
let localDrag=null;const fmDirectMedia=async()=>null;
window.fetch=async()=>new Response(new Uint8Array(),{status:400});
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1000,'height':700})
    page.set_content('<div class="fmWorkspace"><div class="fmMain"><button id="fmView">查看</button><div class="fmTableWrap"><table class="fmTable"><thead><tr><th><input id="fmSelectAll" type="checkbox"></th><th><button data-fm-sort="name">名称</button></th></tr></thead><tbody id="fmRows"></tbody></table><div id="fmEmpty"></div></div><div class="fmFooter"></div></div></div>')
    page.add_style_tag(path=str(STATIC/'ui.css'))
    # Use the production file-window sizing context, not the standalone legacy 220px storage column.
    page.locator('.fmWorkspace').evaluate("e=>{e.style.gridTemplateColumns='minmax(0,1fr)';e.style.width='980px'}")
    page.locator('.fmMain').evaluate("e=>{e.style.width='100%';e.style.minWidth='0'}")
    page.add_script_tag(content=helpers+source[start:end]+';fmRenderRows();')
    for mode,label in [('xl','超大图标'),('large','大图标'),('medium','中图标'),('small','小图标'),('list','列表'),('tiles','平铺'),('content','内容'),('details','详细信息')]:
        page.locator('#fmView').click()
        page.locator('.fmViewMenu').get_by_text(label,exact=True).click()
        assert page.locator('.fmTableWrap').get_attribute('data-view')==mode
        if mode=='details':
            assert page.locator('#fmRows tr').count()==2
            assert not page.locator('.fmCards').is_visible()
        else:
            assert page.locator('.fmCard').count()==2
            assert not page.locator('.fmTable').is_visible()
            assert page.locator('.fmCards').evaluate('e=>getComputedStyle(e).display')=='grid'
            boxes=[x.bounding_box() for x in page.locator('.fmCard').all()]
            assert all(x and x['height']>20 for x in boxes)
            if mode in ('xl','large','medium','tiles'):
                assert page.locator('.fmCards').bounding_box()['width']>700
                assert abs(boxes[0]['y']-boxes[1]['y'])<2, (mode,boxes)
            if mode=='content':assert boxes[1]['y']>=boxes[0]['y']+boxes[0]['height']-1
    page.locator('#fmRows tr').first.locator('input').check()
    page.locator('#fmView').click()
    page.get_by_role('menuitemradio',name='详细信息窗格',exact=False).click()
    assert page.locator('.fmViewPane').is_visible()
    assert 'a.png' in page.locator('.fmViewPane').inner_text()
    assert page.evaluate("prefs['fm.files.1.pane']")=='details'
    page.locator('#fmView').click()
    page.get_by_role('menuitemradio',name='预览窗格',exact=False).click()
    assert page.get_by_role('button',name='打开完整图片').is_visible()
    modal=source[source.index('function editorModal('):source.index('function editorField(')]
    delete=source[source.index('async function fmDelete()'):source.index("on('fmReload',fmReload)")]
    page.add_script_tag(content="""
    const uiLayoutHash=()=>1,fail=e=>{throw e;},notice=()=>{},fmWorking=fn=>fn(),fmLoad=async()=>{},fmSupportsRecycle=()=>true,fmDeleteTargets=x=>x;
    const operations=[];
    async function fmCall(action,scope,obj){
      operations.push({action,...obj});
      return {count:1,bytes:10,large:false,token:obj.permanent?'permanent':'recycle'};
    }
    """+modal+delete)
    star=page.locator('#fmRows .fmFavoriteStar').first
    assert star.get_attribute('aria-pressed')=='false'
    page.evaluate("prefs['fm.folderFavorites']=[{scope:fmState.scope,path:'old/folder'}]")
    star.click()
    assert star.get_attribute('aria-pressed')=='true'
    page.evaluate('fmShowFavorites()')
    assert page.locator('dialog .fmFavoriteRow').count()==2
    page.locator('dialog .fmFavoriteStar').first.click()
    assert page.locator('dialog .fmFavoriteRow').count()==1
    page.locator('dialog .fmFavoriteStar').click()
    assert star.get_attribute('aria-pressed')=='false'
    page.keyboard.press('Escape')
    page.evaluate('fmShowFavorites()')
    assert page.locator('dialog[open] .fmFavoriteRow').count()==0
    page.keyboard.press('Escape')
    for permanent in (False,True):
        page.evaluate('()=>{window.task=fmDelete()}')
        dlg=page.locator('dialog[open].fmDeleteDialog')
        assert dlg.locator('input').first.is_checked()
        if permanent:dlg.locator('input').last.check()
        dlg.locator('footer button').click()
        page.evaluate('window.task')
        last=page.evaluate('operations.at(-1)')
        assert last['action']==('workspace_delete_permanent' if permanent else 'workspace_recycle')
        assert last['token']==('permanent' if permanent else 'recycle')
    browser.close()
