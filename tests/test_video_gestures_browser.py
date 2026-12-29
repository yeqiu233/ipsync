"""Exercise actual gesture controller with deterministic media state."""
from pathlib import Path
from playwright.sync_api import sync_playwright
STATIC=Path(__file__).resolve().parents[1]/'app/static'
source=(STATIC/'ui.js').read_text(encoding='utf-8')
space_source=source[source.index('function fmMediaSpaceKeys('):source.index('function fmCreateAudioQueue(')]
start=source.index('function fmVideoGestures(')
end=source.index('function fmMediaPreview(',start)
helpers=r"""
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function button(label,fn,cls='secondary'){const b=el('button',label,cls);b.onclick=fn;return b;}
const panel=document.querySelector('.video'),player=panel.querySelector('video');
let time=30,rate=1.25,paused=false,seekable=true,unavailable=[],lockChanges=[];
player.controls=true;
Object.defineProperties(player,{duration:{get:()=>120},currentTime:{get:()=>time,set:v=>time=v},playbackRate:{get:()=>rate,set:v=>rate=v},paused:{get:()=>paused},readyState:{get:()=>4},seekable:{get:()=>({length:seekable?1:0,start:()=>0,end:()=>120})}});
player.play=()=>{paused=false;player.dispatchEvent(new Event('play'));return Promise.resolve();};
player.pause=()=>{paused=true;player.dispatchEvent(new Event('pause'));};
"""
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1000,'height':800})
    page.set_content('<div class="fmMediaStage video" style="width:800px;height:450px"><video></video></div>')
    page.add_style_tag(path=str(STATIC/'ui.css'))
    page.add_script_tag(content=helpers+space_source+source[start:end]+";const gestures=fmVideoGestures(panel,player,t=>unavailable.push(t),v=>lockChanges.push(v));")
    assert page.evaluate('player.controls') is False
    assert page.locator('.fmVideoBar').is_visible()
    assert page.locator('.fmVideoClock').inner_text()=='00:30 / 02:00'
    page.locator('.fmVideoTimeline').evaluate("e=>{e.value=36;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}")
    assert page.evaluate('time')==36
    page.get_by_role('button',name='播放倍速',exact=True).click()
    page.get_by_role('button',name='1.5x',exact=True).click()
    assert page.evaluate('rate')==1.5
    page.get_by_role('button',name='播放倍速',exact=True).click()
    page.get_by_role('button',name='1.25x',exact=True).click()
    page.evaluate('time=30;gestures.cancelBoost();panel.classList.remove(\'fmVideoControlsVisible\')')
    surface=page.locator('.fmVideoGestureSurface')
    left=page.locator('.fmVideoLock.left')
    right=page.locator('.fmVideoLock.right')
    assert not left.is_visible() and not right.is_visible()
    surface.click(position={'x':100,'y':80})
    assert left.is_visible() and right.is_visible()
    assert page.get_by_role('button',name='快进15秒').is_visible()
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
    assert not left.is_visible()
    assert not page.get_by_role('button',name='快进15秒').is_visible()
    page.mouse.up()
    assert page.evaluate('rate')==1.25
    assert not page.get_by_role('button',name='快进15秒').is_visible()
    assert not left.is_visible()
    assert page.evaluate("!document.querySelector('.fmVideoGestureSurface').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}))")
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
    assert not left.is_visible() and not right.is_visible()
    surface.click(position={'x':100,'y':80})
    assert left.is_visible() and right.is_visible()
    page.wait_for_function("!panel.classList.contains('fmVideoControlsVisible')",timeout=6000)
    assert not left.is_visible() and not right.is_visible()
    surface.click(position={'x':100,'y':80})
    left.click()
    assert left.get_attribute('aria-pressed')=='true'
    assert right.get_attribute('aria-pressed')=='true'
    assert page.evaluate('player.controls') is False
    assert page.evaluate('document.querySelector(".fmVideoGestureControls").inert') is True
    assert page.evaluate('document.querySelector(".fmVideoBar").inert') is True
    assert not page.locator('.fmVideoBar').is_visible()
    assert page.evaluate('lockChanges')==[True]
    page.evaluate('gestures.seek(15)')
    assert page.evaluate('time')==30
    surface.click(position={'x':100,'y':80})
    assert not page.get_by_role('button',name='快进15秒').is_visible()
    box=surface.bounding_box()
    page.mouse.move(box['x']+90,box['y']+80)
    page.mouse.down()
    page.wait_for_timeout(550)
    assert page.evaluate('rate')==1.25
    page.mouse.up()
    page.evaluate("player.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))")
    assert page.evaluate('time')==30 and page.evaluate('paused') is False
    page.wait_for_function("!panel.classList.contains('fmVideoControlsVisible')",timeout=6000)
    assert not left.is_visible() and not right.is_visible()
    surface.click(position={'x':100,'y':80})
    assert right.is_visible() and not page.get_by_role('button',name='快进15秒').is_visible()
    right.click()
    assert left.get_attribute('aria-pressed')=='false'
    assert right.get_attribute('aria-pressed')=='false'
    assert page.evaluate('player.controls') is False
    assert page.locator('.fmVideoBar').is_visible()
    assert page.evaluate('lockChanges')==[True,False]
    page.get_by_role('button',name='快进15秒').click()
    assert page.evaluate('time')==45
    page.keyboard.press('ArrowLeft')
    assert page.evaluate('time')==30
    page.get_by_role('button',name='视频全屏').click()
    page.wait_for_function('document.fullscreenElement===panel')
    page.keyboard.press('ArrowRight')
    assert page.evaluate('time')==45
    page.keyboard.press('Space');assert page.evaluate('paused') is True
    page.keyboard.press('Space');assert page.evaluate('paused') is False
    page.keyboard.down('Space');page.wait_for_function('rate===2')
    page.keyboard.up('Space');assert page.evaluate('rate')==1.25 and page.evaluate('paused') is False
    surface.click(position={'x':100,'y':80})
    right.click()
    assert left.get_attribute('aria-pressed')=='true'
    assert page.evaluate('player.controls') is False
    left.click()
    assert right.get_attribute('aria-pressed')=='false'
    page.evaluate('document.exitFullscreen()')
    page.wait_for_function('!document.fullscreenElement')
    page.get_by_role('button',name='播放器全屏',exact=True).click()
    page.wait_for_function('document.fullscreenElement===panel')
    page.keyboard.press('ArrowLeft');assert page.evaluate('time')==30
    page.keyboard.down('Space');page.wait_for_function('rate===2')
    page.keyboard.up('Space');assert page.evaluate('rate')==1.25
    surface.click(position={'x':100,'y':80})
    page.get_by_role('button',name='退出播放器全屏').click()
    page.wait_for_function('!document.fullscreenElement')
    page.evaluate('gestures.dispose()')
    page.evaluate("""()=>{const d=document.createElement('dialog');d.innerHTML='<button>播放</button><input>';document.body.append(d);d.showModal();}""")
    page.add_script_tag(content="{const d=document.querySelector('dialog'),status={},active=()=>true,start=()=>player.play(),fmFormatMediaDuration=String;time=30;"+
                        source[source.index(' function seekAudio(delta)'):source.index(' tools.append(routeSelect,modeSelect')]+'}')
    page.keyboard.press('ArrowLeft')
    assert page.evaluate('time')==15
    page.keyboard.press('Space');assert page.evaluate('paused') is True
    page.keyboard.press('Space');assert page.evaluate('paused') is False
    page.keyboard.down('Space');page.wait_for_function('rate===2')
    page.keyboard.up('Space');assert page.evaluate('rate')==1.25
    page.locator('dialog input').focus()
    page.keyboard.press('ArrowRight')
    assert page.evaluate('time')==15
    page.locator('dialog').evaluate('d=>d.close()')
    # Production settings menu uses callbacks; unsupported codecs are disabled.
    settings_page=browser.new_page(viewport={'width':1000,'height':700})
    settings_page.set_content('<div class="fmMediaStage video" style="width:800px;height:450px"><video></video></div>')
    settings_page.add_style_tag(path=str(STATIC/'ui.css'))
    settings_page.add_script_tag(content=helpers+space_source+source[start:end]+"""
    const prefs={quality:'auto',codec:'default',normalize:'off',loop:'none',autoNext:false,ratio:'auto',mirror:false,buffer:true,index:0,queue:[{name:'a.mp4'},{name:'b.mp4'}]};
    const gestures=fmVideoGestures(panel,player,()=>{},()=>{},{get:()=>prefs,change:(k,v)=>prefs[k]=v,codecSupported:k=>k!=='hevc',select:i=>prefs.index=i,next:()=>prefs.index++});
    """)
    settings_page.get_by_role('button',name='清晰度',exact=True).click()
    assert settings_page.locator('.fmVideoMenu button').count()==5
    assert not settings_page.locator('.fmVideoMenu strong').count()
    assert not settings_page.locator('.fmVideoMenuNote').count()
    settings_page.get_by_role('button',name='480P 标清').click()
    assert settings_page.evaluate('prefs.quality')=='480'
    settings_page.get_by_role('button',name='播放设置',exact=True).click()
    settings_page.get_by_role('switch',name='单集循环').click()
    assert settings_page.evaluate('prefs.loop')=='single'
    settings_page.get_by_role('button',name='更多播放设置 ›').click()
    assert settings_page.get_by_role('button',name='HEVC',exact=True).is_disabled()
    settings_page.get_by_role('button',name='16:9',exact=True).click()
    assert settings_page.evaluate('prefs.ratio')=='16:9'
    settings_page.get_by_role('button',name='播放列表',exact=True).click()
    settings_page.get_by_role('button',name='2. b.mp4').click()
    assert settings_page.evaluate('prefs.index')==1
    settings_page.close()
    # Exercise a genuine Chromium touch sequence, not a synthetic click.
    mobile=browser.new_context(viewport={'width':390,'height':700},has_touch=True,is_mobile=True)
    phone=mobile.new_page()
    phone.set_content('<meta name="viewport" content="width=device-width, initial-scale=1"><div class="fmMediaStage video" style="width:360px;height:300px"><video></video></div>')
    phone.add_style_tag(path=str(STATIC/'ui.css'))
    phone.add_script_tag(content=helpers+space_source+source[start:end]+";const gestures=fmVideoGestures(panel,player,t=>unavailable.push(t),v=>lockChanges.push(v));")
    tap=phone.locator('.fmVideoGestureSurface')
    bounds=tap.bounding_box()
    px,py=bounds['x']+80,bounds['y']+60
    phone.touchscreen.tap(px,py)
    assert phone.get_by_role('button',name='快进15秒').is_visible()
    cdp=mobile.new_cdp_session(phone)
    cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':px,'y':py}]})
    phone.wait_for_function('rate===2')
    assert not phone.get_by_role('button',name='快进15秒').is_visible()
    cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
    phone.wait_for_function('rate===1.25')
    assert not phone.get_by_role('button',name='快进15秒').is_visible()
    phone.touchscreen.tap(px,py)
    assert phone.locator('.fmVideoLock.left').is_visible()
    phone.locator('.fmVideoLock.left').tap()
    phone.wait_for_function("!panel.classList.contains('fmVideoControlsVisible')",timeout=6000)
    phone.touchscreen.tap(px,py)
    assert phone.locator('.fmVideoLock.right').is_visible()
    assert not phone.get_by_role('button',name='快进15秒').is_visible()
    phone.locator('.fmVideoLock.right').tap()
    assert phone.get_by_role('button',name='快进15秒').is_visible()
    mobile.close()
    browser.close()
