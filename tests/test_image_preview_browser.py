"""Exercise the actual image viewer with deterministic photo responses."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from media_browser_preferences import media_preferences_fixture
import base64

source=(Path(__file__).resolve().parents[1]/'app/static/ui.js').read_text(encoding='utf-8')
start=source.index('const fmPlaybackLabels=')
end=source.index('function fmMediaPreview(',start)
helpers=r"""
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function button(label,fn,cls='secondary'){const b=el('button',label,cls);b.onclick=fn;return b;}
function editorModal(title,subtitle,keep,extra){const d=el('dialog',undefined,extra),body=el('div'),footer=el('footer');d.append(el('h2',title),body,footer);document.body.append(d);d.showModal();return {d,body,footer};}
const scope={service:'local',profile_id:'unified-files'};
const photos=[{name:'照片.png',path:'照片.png'},{name:'second.png',path:'second.png'},{name:'bad.png',path:'bad.png'}];
let requests=[],downloads=[];
async function fmNativeDownload(s,p,n){downloads.push({s,p,n});}
const nativeFetch=window.fetch;
window.fetch=async (url,opt)=>{const obj=JSON.parse(opt.body);requests.push(obj);if(obj.action==='media_direct')return new Response(JSON.stringify({url:obj.mode==='openlist'?'https://proxy.example.test/'+obj.path:'https://cdn.example.test/'+obj.path}),{headers:{'Content-Type':'application/json'}});if(obj.path==='bad.png')return new Response(JSON.stringify({error:'文件无法读取'}),{status:400,headers:{'Content-Type':'application/json'}});return nativeFetch('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR9sAAAAASUVORK5CYII=');};
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1200,'height':800})
    page.route('https://fixture.example/**',lambda route:route.fulfill(status=200,content_type='text/html',body='<html><body></body></html>'))
    page.goto('https://fixture.example/')
    page.add_style_tag(path=str(Path(__file__).resolve().parents[1]/'app/static/ui.css'))
    page.add_script_tag(content=media_preferences_fixture(source)+helpers+source[start:end])
    page.evaluate('fmImagePreview(photos[0],scope,photos)')
    dialog=page.locator('.fmImageDialog')
    page.wait_for_function("document.querySelector('.fmImageStatus, .fmMediaStatus').textContent.includes('像素')")
    assert dialog.locator('img').evaluate('e=>e.naturalWidth')==1
    assert dialog.get_by_role('combobox',name='查看线路').locator('option').count()==4
    assert dialog.locator('footer select').count()==1
    stage=dialog.locator('.fmImageStage')
    initial=stage.bounding_box()['height']
    dialog.evaluate("e=>{e.style.height='780px';e.style.maxHeight='none';e.style.width='1160px';e.style.maxWidth='none'}")
    page.wait_for_function("document.querySelector('.fmImageStage').clientHeight > "+str(initial+30))
    assert dialog.get_by_role('button',name='上一张').is_disabled()
    dialog.get_by_role('button',name='全屏观看').click()
    page.wait_for_function("document.querySelector('.fmImageStage').classList.contains('fmImageFull')")
    assert dialog.get_by_role('button',name='全屏上一张').is_disabled()
    dialog.get_by_role('button',name='全屏下一张').click()
    page.wait_for_function("document.querySelector('.fmMediaStatus').textContent.includes('2 / 3')")
    dialog.get_by_role('button',name='全屏上一张').click()
    page.wait_for_function("document.querySelector('.fmMediaStatus').textContent.includes('1 / 3')")
    dialog.locator('.fmImageFullscreenBar').get_by_role('button',name='退出全屏').click()
    page.wait_for_function("!document.querySelector('.fmImageStage').classList.contains('fmImageFull')")
    dialog.get_by_role('button',name='下一张').click()
    page.wait_for_function("document.querySelector('.fmMediaStatus').textContent.includes('2 / 3')")
    assert page.evaluate('requests.at(-1).path')=='second.png'
    dialog.get_by_role('button',name='旋转').click()
    assert 'rotate(90deg)' in dialog.locator('img').evaluate('e=>e.style.transform')
    dialog.get_by_role('button',name='下载原图').click()
    assert page.evaluate('downloads.at(-1).p.path')=='second.png'
    dialog.get_by_role('button',name='下一张').click()
    page.wait_for_function("document.querySelector('.fmMediaStatus').textContent.includes('文件无法读取')")
    dialog.get_by_role('button',name='关闭').click()
    assert not dialog.is_visible()
    page.route('https://cdn.example.test/**',lambda route:route.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR9sAAAAASUVORK5CYII=')))
    page.evaluate("requests=[];fmImagePreview(photos[0],{service:'webdav',profile_id:'dav'},photos)")
    dialog=page.locator('.fmImageDialog[open]')
    page.wait_for_function("document.querySelector('.fmImageDialog[open] .fmMediaStatus').textContent.includes('网盘直连')")
    assert page.evaluate('requests.map(x=>x.action)')==['media_direct']
    dialog.get_by_role('button',name='关闭').click()
    page.unroute('https://cdn.example.test/**')
    page.route('https://cdn.example.test/**',lambda route:route.abort())
    page.route('https://proxy.example.test/**',lambda route:route.abort())
    page.evaluate("requests=[];fmImagePreview(photos[0],{service:'webdav',profile_id:'dav'},photos)")
    page.wait_for_function("document.querySelector('.fmImageDialog[open] .fmMediaStatus').textContent.includes('IP Sync 中转')")
    assert page.evaluate('requests.map(x=>x.action)')==['media_direct','media_direct','image_preview']
    dialog=page.locator('.fmImageDialog[open]')
    page.unroute('https://proxy.example.test/**')
    page.route('https://proxy.example.test/**',lambda route:route.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR9sAAAAASUVORK5CYII=')))
    page.evaluate('requests=[]')
    dialog.get_by_role('combobox',name='查看线路').select_option('openlist')
    page.wait_for_function("document.querySelector('.fmImageDialog[open] .fmMediaStatus').textContent.includes('OpenList 中转')")
    assert page.evaluate('requests.map(x=>x.mode)')==['openlist']
    assert page.evaluate("uiPreference('imagePlaybackMode')")=='openlist'
    assert page.evaluate('preferenceWrites.at(-1)')=={'imagePlaybackMode':'openlist'}
    page.evaluate('requests=[]')
    dialog.get_by_role('combobox',name='查看线路').select_option('direct')
    page.wait_for_function("document.querySelector('.fmImageDialog[open] .fmMediaStatus').classList.contains('errorText')")
    assert page.evaluate('requests.map(x=>x.mode)')==['direct']
    page.evaluate('requests=[]')
    dialog.get_by_role('combobox',name='查看线路').select_option('relay')
    page.wait_for_function("document.querySelector('.fmImageDialog[open] .fmMediaStatus').textContent.includes('IP Sync 中转')")
    assert page.evaluate('requests.map(x=>x.action)')==['image_preview']
    browser.close()
