"""Exercise actual gesture controller with deterministic media state."""
from pathlib import Path
from playwright.sync_api import sync_playwright
STATIC=Path(__file__).resolve().parents[1]/'app/static'
source=(STATIC/'ui.js').read_text(encoding='utf-8')
start=source.index('function fmVideoGestures(')
end=source.index('function fmMediaPreview(',start)
helpers=r"""
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function button(label,fn,cls='secondary'){const b=el('button',label,cls);b.onclick=fn;return b;}
const panel=document.querySelector('.video'),player=panel.querySelector('video');
let time=30,rate=1.25,paused=false,seekable=true,unavailable=[];
Object.defineProperties(player,{duration:{get:()=>120},currentTime:{get:()=>time,set:v=>time=v},playbackRate:{get:()=>rate,set:v=>rate=v},paused:{get:()=>paused},readyState:{get:()=>4},seekable:{get:()=>({length:seekable?1:0,start:()=>0,end:()=>120})}});
player.play=()=>{paused=false;player.dispatchEvent(new Event('play'));return Promise.resolve();};
player.pause=()=>{paused=true;player.dispatchEvent(new Event('pause'));};
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1000,'height':800})
    page.set_content('<div class="fmMediaStage video" style="width:800px;height:450px"><video></video></div>')
    page.add_style_tag(path=str(STATIC/'ui.css'))
    page.add_script_tag(content=helpers+source[start:end]+";const gestures=fmVideoGestures(panel,player,t=>unavailable.push(t));")
    surface=page.locator('.fmVideoGestureSurface')
    surface.click(position={'x':100,'y':80})
    page.get_by_role('button',name='快进15秒').click()
    page.get_by_role('button',name='快进15秒').click()
    assert page.evaluate('time')==60
    page.get_by_role('button',name='快退15秒').click()
    assert page.evaluate('time')==45
    page.evaluate('time=115;gestures.seek(15)')
    assert page.evaluate('time')==120
    page.evaluate('time=4;gestures.seek(-15)')
    assert page.evaluate('time')==0
    page.evaluate('seekable=false;gestures.seek(15)')
    assert page.evaluate('unavailable')==[15]
    page.evaluate('seekable=true;time=30')
    box=surface.bounding_box()
    page.mouse.move(box['x']+90,box['y']+80)
    page.mouse.down()
    page.wait_for_function('rate===2')
    assert '2×' in page.locator('.fmVideoGestureHint').inner_text()
    page.mouse.up()
    assert page.evaluate('rate')==1.25
    page.mouse.down()
    page.wait_for_function('rate===2')
    page.evaluate("window.dispatchEvent(new Event('blur'))")
    assert page.evaluate('rate')==1.25
    page.mouse.up()
    page.mouse.down()
    page.wait_for_function('rate===2')
    page.evaluate('gestures.cancelBoost()')
    assert page.evaluate('rate')==1.25
    page.mouse.up()
    page.evaluate('gestures.dispose()')
    browser.close()
