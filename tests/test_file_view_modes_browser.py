"""Exercise production file-controller rendering with mocked storage responses."""
from pathlib import Path
from playwright.sync_api import sync_playwright
STATIC=Path(__file__).resolve().parents[1]/'app/static'
source=(STATIC/'ui.js').read_text(encoding='utf-8')
start=source.index('let fmPagerNode=null;')
end=source.index('async function fmProperties',start)
resize_start=source.index('function fmAdjustedColumnWidths(')
resize_end=source.index('function createFileController(',resize_start)
helpers=r"""
const root=document.querySelector('.fmWorkspace'),$=id=>root.querySelector('[id="'+id+'"]');
const fmLayoutKey='fm.files.1',fmPagerState={size:20};let ssh=null;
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
    page.add_script_tag(content=helpers+source[resize_start:resize_end]+source[start:end]+';fmRenderRows();')
    assert page.evaluate("fmModifiedTime('20231114221320.000')===fmModifiedTime(1700000000) && fmModifiedTime(1700000000000)===Date.parse('2023-11-14T22:13:20Z')")
    assert page.evaluate("fmModifiedLabel(null)==='—' && fmModifiedLabel(0)!=='—'")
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
    const operations=[],confirmations=[];let confirmResult=true;
    async function uiConfirm(message,options){confirmations.push({message,options});return confirmResult;}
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
    # The production delete dialog exposes rm -rf only for the currently
    # attached SSH host. It neither pre-scans nor changes the default radio.
    page.evaluate('''() => {
      operations.length=0;
      fmState.scope={service:'server',profile_id:'host'};
      ssh={rmrfProfile:'host',rmrfPlan:async (scope,items)=>{
        operations.push({action:'rmrf_plan',scope,items});
        return {token:'ssh-once',count:items.length,items:items.map(e=>({path:'/srv/'+e.path,directory:e.directory}))};
      },rmrfDelete:async (scope,token)=>{operations.push({action:'rmrf_delete',scope,token});return {count:1};}};
      window.task=fmDelete();
    }''')
    dlg=page.locator('dialog[open].fmDeleteDialog')
    assert dlg.locator('input').count()==3 and dlg.locator('input').first.is_checked()
    assert page.evaluate('operations.length')==0
    dlg.locator('[data-rmrf] input').check()
    dlg.get_by_text('/srv/a.png',exact=False).wait_for()
    assert page.evaluate('operations.map(x=>x.action)')==['rmrf_plan']
    dlg.get_by_role('button',name='rm -rf 删除',exact=True).click()
    page.evaluate('window.task')
    assert page.evaluate('operations.map(x=>x.action)')==['rmrf_plan','rmrf_delete']
    assert page.evaluate('operations.at(-1).token')=='ssh-once'
    assert '/srv/a.png' in page.evaluate('confirmations.at(-1).message')
    # Cancel after choosing the command mode: a plan is not an execution.
    page.evaluate('()=>{operations.length=0;confirmResult=false;window.task=fmDelete()}')
    dlg=page.locator('dialog[open].fmDeleteDialog')
    dlg.locator('[data-rmrf] input').check()
    dlg.get_by_role('button',name='rm -rf 删除',exact=True).click()
    page.evaluate('window.task')
    assert page.evaluate('operations.map(x=>x.action)')==['rmrf_plan']
    # Ordinary recycle remains the default, with an explicit preflight to
    # avoid locking the server before the user can select the command mode.
    page.evaluate('()=>{operations.length=0;window.task=fmDelete()}')
    dlg=page.locator('dialog[open].fmDeleteDialog')
    assert dlg.locator('input').first.is_checked()
    dlg.get_by_role('button',name='检查所选项目',exact=True).click()
    dlg.get_by_role('button',name='移入回收站',exact=True).click()
    page.evaluate('window.task')
    assert page.evaluate('operations.map(x=>x.action)')==['workspace_delete_plan','workspace_recycle']
    # A different server scope cannot invoke the current SSH session.
    page.evaluate("()=>{fmState.scope.profile_id='other';window.task=fmDelete()}")
    dlg=page.locator('dialog[open].fmDeleteDialog')
    assert dlg.locator('input').count()==2
    page.keyboard.press('Escape')
    page.evaluate('window.task')
    # Use the production divider with the current folder already loaded.
    page.add_script_tag(content=source[source.index('let sshTree=null'):source.index('function fmCopyablePath()')])
    page.evaluate('''()=>{
        document.body.id='terminalView';root.classList.add('termFileWorkspace');
        ssh={};fmState.ready=true;fmState.folder='';fmState.entries=[];
        sshToggleColumns();Object.assign(sshTree.parentElement.style,{position:'fixed',top:'60px',left:'20px',width:'800px',height:'400px',zIndex:100});
    }''')
    bar=page.locator('.sshTreeDivider')
    tree=page.locator('.sshDirectoryTree')
    rect=bar.bounding_box()
    initial=tree.bounding_box()['width']
    page.mouse.move(rect['x']+4,rect['y']+4)
    page.mouse.down()
    page.mouse.move(rect['x']+54,rect['y']+4)
    page.mouse.up()
    assert tree.bounding_box()['width']>initial+40
    bar.focus()
    page.keyboard.press('ArrowLeft')
    assert tree.bounding_box()['width']<initial+45
    page.evaluate('sshToggleColumns()')
    assert not bar.is_visible()
    browser.close()
