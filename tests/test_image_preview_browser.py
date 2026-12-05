"""Exercise the actual image viewer with deterministic photo responses."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import base64

source=(Path(__file__).resolve().parents[1]/'app/static/ui.js').read_text(encoding='utf-8')
start=source.index('const fmImageSupported=')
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
window.fetch=async (url,opt)=>{const obj=JSON.parse(opt.body);requests.push(obj);if(obj.path==='bad.png')return new Response(JSON.stringify({error:'文件无法读取'}),{status:400,headers:{'Content-Type':'application/json'}});return nativeFetch('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR9sAAAAASUVORK5CYII=');};
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1200,'height':800})
    page.set_content('<html><body></body></html>')
    page.add_script_tag(content=helpers+source[start:end])
    page.evaluate('fmImagePreview(photos[0],scope,photos)')
    dialog=page.locator('.fmImageDialog')
    page.wait_for_function("document.querySelector('.fmImageStatus, .fmMediaStatus').textContent.includes('像素')")
    assert dialog.locator('img').evaluate('e=>e.naturalWidth')==1
    assert dialog.get_by_role('button',name='上一张').is_disabled()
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
    browser.close()
