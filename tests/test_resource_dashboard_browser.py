"""Render the production resource dashboard with deterministic mocked SSH samples."""
from pathlib import Path
from playwright.sync_api import sync_playwright

STATIC=Path(__file__).resolve().parents[1]/'app'/'static'
source=(STATIC/'terminal.js').read_text(encoding='utf-8')
start=source.index('async function overviewInspect(')
end=source.index("on('termResourceMonitor',resourceMonitor);",start)
helpers=r"""
const active='host';
const sessions=new Map([[active,{id:'ssh',connected:true,host:{id:'p',label:'测试服务器'}}]]);
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function button(label,fn,cls='secondary'){const b=el('button',label,cls);b.onclick=fn;return b;}
function editorModal(title,subtitle,keep,extra){
 const d=el('dialog',undefined,'externalEditorDialog '+extra),head=el('header',undefined,'externalEditorHead'),body=el('div',undefined,'externalEditorBody'),footer=el('footer',undefined,'externalEditorFoot');
 head.append(el('h2',title),el('p',subtitle));d.append(head,body,footer);document.body.append(d);d.showModal();return {d,body,footer};
}
let samples=0,inspections=[],inspectFail=false;
async function call(action,extra){if(action==='overview_inspect'){inspections.push(extra);return {kind:extra.kind,exit_code:inspectFail?127:0,stdout:inspectFail?'':extra.kind==='docker'?JSON.stringify({ID:'abc',Names:'nginx',Image:'nginx:latest',Status:'Up 3 days',Ports:'80/tcp',CreatedAt:'2026-12-01'}):extra.kind==='processes'?'PID PPID USER %CPU %MEM STAT COMMAND\n42 1 root 3.0 1.0 S python':extra.kind==='logs'?'Dec 05 host test log\nDec 05 host other line':'actual '+extra.kind,stderr:inspectFail?'command not found':'',truncated:false};}if(action!=='metrics')throw Error('unexpected request');samples++;return {time:samples*5,cpu_total:samples*100,cpu_idle:samples*70,memory_total:1073741824,memory_available:536870912,swap_total:0,swap_free:0,network:{eth0:[samples*5000,samples*10000]},disks:[{mount:'/',filesystem:'/dev/test',used:536870912,total:1073741824,available:536870912}],system:'Linux test',cpu_model:'Test CPU',load:[.1,.2,.3],uptime:86400,processes:[{name:'python',pid:42,cpu:3.0,memory:1.0}]};}
function batchDialog(){throw Error('dashboard must not open batch jobs');}
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1600,'height':1000})
    page.set_content('<html data-theme="dark" data-palette="deep-space"><body></body></html>')
    page.add_style_tag(path=str(STATIC/'ui.css'))
    page.add_script_tag(content=helpers+source[start:end])
    page.evaluate('resourceMonitor()')
    assert page.locator('.rmKpi').count()==6
    assert page.locator('.rmChart').count()==3
    assert page.locator('.rmMain > .rmCard').count()==7
    assert page.locator('.rmQuickTile').count()==6
    assert page.locator('.rmEyebrow').count()==0
    for selector in ('.rmDashboard','.rmKpis','.rmMain','.rmTop','.rmActions'):
        assert page.locator(selector).evaluate("e=>getComputedStyle(e).gap")=='4px'
    assert page.locator('.resourceMonitorDialog .externalEditorBody').evaluate("e=>getComputedStyle(e).padding")=='4px'
    assert page.locator('.rmMain [data-area=cpu]').bounding_box()['y']==page.locator('.rmMain [data-area=network]').bounding_box()['y']
    assert page.locator('.rmKpi[data-kind=cpu] .rmKpiValue').inner_text()=='—'
    assert page.locator('.rmKpi[data-kind=memory] .rmKpiValue').inner_text()=='50.0%'
    page.get_by_role('button',name='刷新',exact=True).click()
    page.wait_for_function("document.querySelector('.rmKpi[data-kind=cpu] .rmKpiValue').textContent==='30.0%'")
    assert page.locator('.rmChart path').count()>0
    assert page.locator('.rmDiskList').inner_text().find('50.0%')>=0
    assert page.locator('.rmTable').inner_text().find('python')>=0
    for label,kind in [('Docker 容器','docker'),('监听端口','ports'),('系统日志','logs'),('系统服务','services'),('进程查询','processes'),('网络连接','network')]:
        page.locator('.rmQuickTile').filter(has_text=label).click()
        detail=page.locator('.overviewInspectDialog[open]')
        assert detail.locator('.oiIdentity h3').inner_text()==label
        if kind in ('docker','processes','logs'):
            assert detail.locator('.oiTable').count()==1
            assert not detail.locator('.overviewInspectOutput').is_visible()
            assert detail.locator('.oiTable tbody tr').count()==(2 if kind=='logs' else 1)
            if kind=='docker':
                assert detail.locator('.oiBadge').inner_text()=='Up 3 days'
                detail.get_by_role('searchbox').fill('not-found')
                assert detail.locator('.oiTable tbody tr').count()==0
                detail.get_by_role('searchbox').fill('')
                detail.get_by_role('button',name='原始输出',exact=True).click()
                assert 'nginx' in detail.locator('.overviewInspectOutput').inner_text()
                detail.get_by_role('button',name='表格视图',exact=True).click()
        else:
            assert detail.locator('.overviewInspectOutput').is_visible()
            assert detail.locator('.overviewInspectOutput').inner_text()=='actual '+kind
        assert detail.locator('.oiView').evaluate('e=>e.clientHeight')>100
        assert page.evaluate('inspections.at(-1)')=={'id':'ssh','kind':kind}
        detail.get_by_role('button',name='刷新',exact=True).click()
        assert page.evaluate('inspections.at(-1).kind')==kind
        detail.get_by_role('button',name='关闭',exact=True).click()
    page.evaluate('inspectFail=true')
    page.locator('.rmQuickTile').filter(has_text='Docker 容器').click()
    detail=page.locator('.overviewInspectDialog[open]')
    assert '读取失败' in detail.locator('.rmStatus').inner_text()
    assert detail.locator('.overviewInspectError').inner_text()=='command not found'
    detail.get_by_role('button',name='关闭',exact=True).click()
    for width in [1600,900,390]:
        page.set_viewport_size({'width':width,'height':900})
        page.wait_for_timeout(100)
        result=page.evaluate("""() => {const d=document.querySelector('.resourceMonitorDialog'),b=d.querySelector('.externalEditorBody'),k=d.querySelector('.rmKpis');return {dialog:d.getBoundingClientRect().width,body:b.clientWidth,scroll:b.scrollWidth,columns:getComputedStyle(k).gridTemplateColumns.split(' ').length,mainColumns:getComputedStyle(d.querySelector('.rmMain')).gridTemplateColumns.split(' ').length};}""")
        assert result['dialog']<=width,result
        assert result['scroll']<=result['body']+2,result
        assert result['columns']<= (6 if width==1600 else 3 if width==900 else 2),result
        assert result['mainColumns']==(4 if width==1600 else 2 if width==900 else 1),result
        print('resource dashboard',width,result)
    page.get_by_role('button',name='最大化',exact=True).click()
    assert page.locator('.resourceMonitorDialog').evaluate("d=>d.classList.contains('rmExpanded')")
    page.get_by_role('button',name='还原窗口',exact=True).click()
    page.get_by_role('button',name='暂停刷新',exact=True).click()
    assert '已暂停' in page.locator('.resourceMonitorDialog .rmStatus').inner_text()
    page.get_by_role('button',name='关闭',exact=True).click()
    browser.close()
