"""Verify actual route selection, strict manual mode, and sequential fallback."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from media_browser_preferences import media_preferences_fixture
source=(Path(__file__).resolve().parents[1]/'app/static/ui.js').read_text(encoding='utf-8')
start=source.index('const fmPlaybackLabels=')
end=source.index('const fmImageSupported=',start)
helpers=r"""
function el(tag,text){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;}
let calls=[],links={direct:null,openlist:'https://dav.example/p/video.mp4?sign=x'};
window.fetch=async (url,opt)=>{const obj=JSON.parse(opt.body);calls.push(obj.mode);return new Response(JSON.stringify({url:links[obj.mode]}),{headers:{'Content-Type':'application/json'}});};
const scope={service:'webdav'};
const resolve=(mode,after='')=>fmResolvePlayback(scope,'video.mp4','/relay',mode,after);
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page()
    page.route('https://fixture.example/**',lambda route:route.fulfill(status=200,content_type='text/html',body='<html><body></body></html>'))
    page.goto('https://fixture.example/')
    page.add_script_tag(content=media_preferences_fixture(source)+helpers+source[start:end])
    assert page.evaluate("resolve('auto')")=={'key':'openlist','url':'https://dav.example/p/video.mp4?sign=x'}
    assert page.evaluate('calls')==['direct','openlist']
    assert page.evaluate("calls=[];resolve('direct')") is None
    assert page.evaluate('calls')==['direct']
    assert page.evaluate("calls=[];resolve('relay')")=={'key':'relay','url':'/relay'}
    assert page.evaluate('calls')==[]
    assert page.evaluate("calls=[];resolve('auto','openlist')")=={'key':'relay','url':'/relay'}
    assert page.evaluate("calls=[];resolve('openlist','openlist')") is None
    assert page.evaluate('calls')==[]
    assert page.evaluate("links.openlist=null;resolve('auto')")=={'key':'relay','url':'/relay'}
    page.evaluate("document.body.append(fmPlaybackSelect(true,()=>{}))")
    assert page.locator('select option').count()==4
    assert page.locator('select').input_value()=='auto'
    # Native cloud storage can choose direct or relay, not OpenList proxy.
    page.evaluate("document.body.replaceChildren(fmPlaybackSelect('netdisk',()=>{}))")
    assert not page.locator('option[value=direct]').is_disabled()
    assert page.locator('option[value=openlist]').is_disabled()
    # A mixed music queue must not keep an unavailable OpenList route
    # when moving from a WebDAV track to a native account.
    page.evaluate("localStorage.setItem('ipsync.mediaPlaybackMode','openlist');fmPlaybackSetService(document.querySelector('select'),'webdav')")
    assert page.locator('select').input_value()=='openlist'
    page.evaluate("fmPlaybackSetService(document.querySelector('select'),'netdisk')")
    assert page.locator('select').input_value()=='auto'
    page.evaluate("localStorage.removeItem('ipsync.mediaPlaybackMode')")
    page.locator('select').select_option('relay')
    assert page.evaluate("uiPreference('mediaPlaybackMode')")=='relay'
    assert page.evaluate('preferenceWrites.at(-1)')=={'mediaPlaybackMode':'relay'}
    assert page.evaluate("calls=[];links.direct='https://disk.example/file?sign=x';fmResolvePlayback({service:'netdisk'},'v.mp4','/relay','auto')")=={'key':'direct','url':'https://disk.example/file?sign=x'}
    assert page.evaluate('calls')==['direct']
    assert page.evaluate("calls=[];links.direct=null;fmResolvePlayback({service:'netdisk'},'v.mp4','/relay','auto')")=={'key':'relay','url':'/relay'}
    assert page.evaluate('calls')==['direct']
    page.add_style_tag(path=str(Path(__file__).resolve().parents[1]/'app/static/ui.css'))
    page.evaluate("""document.body.innerHTML='<dialog open class=\"externalEditorDialog fmMediaDialog fmVisualDialog\" style=\"height:400px;width:600px\"><div class=\"externalEditorBody fmVisualBody\"><strong>video.mp4</strong><div class=\"fmMediaStage video\"><video class=fmMediaPlayer></video></div><p class=fmMediaStatus>ready</p></div><footer class=\"externalEditorFoot fmVisualFooter\"></footer></dialog>';document.querySelector('footer').append(fmPlaybackSelect(true,()=>{}));""")
    stage=page.locator('.fmMediaStage.video')
    before=stage.bounding_box()['height']
    page.locator('dialog').evaluate("e=>{e.style.height='650px';e.style.width='900px'}")
    page.wait_for_function("document.querySelector('.fmMediaStage.video').clientHeight > "+str(before+100))
    assert abs(stage.bounding_box()['height']-page.locator('video').bounding_box()['height'])<2
    assert page.locator('footer select').count()==1
    browser.close()
