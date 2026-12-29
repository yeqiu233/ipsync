"""Exercise the pinned production xterm/FitAddon in Chromium, without an SSH server."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
def check_shortcut_toolbar(browser, modules, src):
    # Actual terminal markup, production CSS, shortcut renderer and xterm fit
    # logic; no SSH connection or remote commands are needed.
    page=browser.new_page(viewport={'width':1920,'height':900})
    html=(STATIC/'index.html').read_text(encoding='utf-8')
    terminal=html[html.index('<section id="terminalView"'):html.index('<section id="settings"')]
    terminal=terminal.replace('class="view" hidden','class="view"',1)
    page.set_content('<div class="workspace"><main>'+terminal+'</main></div>')
    for css in ('ui.css','mobile-shell.css'):
        page.add_style_tag(path=str(STATIC/css))
    page.add_style_tag(path=str(modules/'@xterm/xterm/css/xterm.css'))
    page.add_script_tag(path=str(modules/'@xterm/xterm/lib/xterm.js'))
    page.add_script_tag(path=str(modules/'@xterm/addon-fit/lib/addon-fit.js'))
    page.evaluate("""() => {
      window.$=id=>document.getElementById(id);
      window.button=(label,fn,cls)=>{const b=document.createElement('button');b.className=cls;b.textContent=label;b.onclick=fn;return b;};
      window.termLocal=(key,value)=>value;window.saved={};window.termSave=(key,value)=>saved[key]=value;
      window.page='main';window.active=1;window.sessions=new Map();
      $('termSplit').classList.add('termFilesHidden');$('termStatus').hidden=true;
      const screen=document.createElement('div');screen.className='termScreen';$('termScreens').append(screen);
      window.terminal=new Terminal({fontSize:14,fontFamily:'monospace',lineHeight:1.2});
      window.addon=new FitAddon.FitAddon();terminal.loadAddon(addon);terminal.open(screen);
      window.sent=[];window.send=(s,data)=>sent.push(data);
      sessions.set(active,{screen,fit:addon});
    }""")
    page.add_script_tag(content=src[src.index('const keyValues='):src.index('let historyEnabled=')])
    page.add_script_tag(content=src[src.index('function fitSession('):src.index('const fitObserver=')])
    page.add_script_tag(content=src[src.index('const keyBar='):src.index('function keyConfigDialog(')]+'\nbuildKeys();')
    toggle=page.locator('#termMoreKeys')
    bar=page.locator('#termKeyBar')
    def verify_fit():
        result=page.evaluate("""async () => {
          fit();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const host=terminal.element.closest('.termScreen'),rect=n=>n.getBoundingClientRect(),outer=rect(host),screen=rect(host.querySelector('.xterm-screen')),tb=rect(document.querySelector('.termCommandBar'));
          return {rows:terminal.rows,cols:terminal.cols,screenFits:screen.bottom<=outer.bottom+1&&screen.right<=outer.right+1,
            toolbarFits:tb.bottom<=innerHeight+1&&tb.right<=innerWidth+1,hostHeight:outer.height,
            toolbarHeight:tb.height,viewportHeight:innerHeight};
        }""")
        assert result['rows']>0 and result['cols']>0 and result['screenFits'] and result['toolbarFits'],result
        assert result['hostHeight']>result['toolbarHeight'],result
    page.wait_for_function("document.getElementById('termMoreKeys').dataset.keyAction==='hide'")
    assert bar.evaluate("n=>n.scrollWidth<=n.clientWidth+1")
    assert toggle.evaluate("n=>n.getBoundingClientRect().left-n.previousElementSibling.getBoundingClientRect().right<=8")
    assert toggle.get_attribute('aria-expanded')=='true'
    verify_fit()
    toggle.click();assert bar.is_hidden() and toggle.get_attribute('data-key-action')=='show'
    toggle.click();assert bar.is_visible() and toggle.get_attribute('data-key-action')=='hide'
    for width,height in ((320,568),(360,740),(379,729),(390,844),(430,932),(640,420),(320,480)):
        page.set_viewport_size({'width':width,'height':height})
        page.wait_for_function("document.getElementById('termMoreKeys').dataset.keyAction==='expand'")
        assert toggle.get_attribute('aria-expanded')=='false'
        assert bar.evaluate("n=>n.scrollWidth>n.clientWidth")
        verify_fit()
        toggle.click()
        page.wait_for_function("document.getElementById('termMoreKeys').dataset.keyAction==='hide'")
        assert toggle.get_attribute('aria-expanded')=='true'
        assert bar.evaluate("n=>getComputedStyle(n).flexWrap==='wrap'")
        assert bar.evaluate("n=>[...n.querySelectorAll('.termCustomKey')].every(b=>b.getBoundingClientRect().right<=n.getBoundingClientRect().right+1)")
        bar.get_by_role('button',name='~',exact=True).scroll_into_view_if_needed()
        bar.get_by_role('button',name='~',exact=True).click()
        assert page.evaluate('sent.at(-1)')=='~'
        bar.get_by_role('button',name='Ctrl',exact=True).click();assert page.evaluate("keyButtons.get('Ctrl').getAttribute('aria-pressed')")=='true'
        bar.get_by_role('button',name='Alt',exact=True).click();assert page.evaluate("keyButtons.get('Alt').getAttribute('aria-pressed')")=='true'
        bar.get_by_role('button',name='↑',exact=True).click()
        assert page.evaluate('sent.at(-1)')=='\x1b\x1b[A'
        assert page.evaluate("['Ctrl','Alt'].every(k=>keyButtons.get(k).getAttribute('aria-pressed')==='false')")
        verify_fit()
        toggle.click();assert bar.is_hidden()
        toggle.click();assert bar.is_visible()
    page.set_viewport_size({'width':1920,'height':900})
    page.wait_for_function("document.getElementById('termMoreKeys').dataset.keyAction==='hide'")
    verify_fit()
    page.close()
    print('Terminal keyboard shortcut toolbar: desktop adjacency, truthful expand/hide, mobile/short viewports, key dispatch and xterm fit passed')


def main():
    MODULES = Path(sys.argv[1])
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content('<section id="terminalView"><div class="termScreens" style="position:relative;width:100%;height:407px"><div class="termScreen"></div></div></section>')
        page.add_style_tag(path=str(STATIC / "ui.css"))
        page.add_style_tag(path=str(MODULES / "@xterm/xterm/css/xterm.css"))
        page.add_script_tag(path=str(MODULES / "@xterm/xterm/lib/xterm.js"))
        page.add_script_tag(path=str(MODULES / "@xterm/addon-fit/lib/addon-fit.js"))
        page.evaluate("""() => {
          window.host=document.querySelector('.termScreen');
          window.term=new Terminal({fontFamily:'monospace',fontSize:14,lineHeight:1.2});
          window.addon=new FitAddon.FitAddon();
          term.loadAddon(addon);term.open(host);
        }""")
        for width,height,font,line in [(2048,407,14,1.2),(1536,503,16,1.3),(390,317,14,1.2),(1920,601,13,1.1)]:
            page.set_viewport_size({"width":width,"height":900})
            result=page.evaluate("""async ({height,font,line}) => {
              host.parentElement.style.height=height+'px';
              term.options.fontSize=font;term.options.lineHeight=line;
              await document.fonts.ready;
              await new Promise(requestAnimationFrame);
              addon.fit();
              const prompt='FINAL PROMPT';
              await new Promise(resolve=>term.write('\\x1b[2J\\x1b[H'+'line\\r\\n'.repeat(term.rows-1)+prompt,resolve));
              await new Promise(requestAnimationFrame);
              const rect=n=>n.getBoundingClientRect(),outer=rect(host),view=rect(term.element),screen=rect(host.querySelector('.xterm-screen'));
              const rows=host.querySelector('.xterm-rows'),last=rows?.lastElementChild;
              return {rows:term.rows,cols:term.cols,hostHeight:outer.height,screenHeight:screen.height,padding:getComputedStyle(host).padding,
                screenFits:screen.bottom<=Math.min(outer.bottom,view.bottom)+0.5&&screen.right<=outer.right+0.5,
                lastFits:!last||rect(last).bottom<=Math.min(outer.bottom,view.bottom)+0.5,
                prompt:term.buffer.active.getLine(term.buffer.active.baseY+term.rows-1)?.translateToString(true)};
            }""",{"height":height,"font":font,"line":line})
            assert result["rows"]>0 and result["cols"]>0,result
            assert result["padding"]=="0px" and result["screenFits"] and result["lastFits"],result
            assert result["prompt"]=="FINAL PROMPT",result
            print("SSH terminal viewport:",width,height,result)
        # Test the actual new controller helpers without connecting to a remote host.
        src=(STATIC/'terminal.js').read_text(encoding='utf-8')
        snippets=[
            src[src.index('function terminalName('):src.index('function draw(){',src.index('function terminalName('))],
            src[src.index('function modifiedInput('):src.index('function renderModifierKeys(',src.index('function modifiedInput('))],
            src[src.index('function rememberCommand('):src.index('try{const c=JSON.parse',src.index('function rememberCommand('))]
        ]
        page.evaluate("""() => {window.sessions=new Map([[1,{host:{id:'a',label:'A'}}],[2,{host:{id:'b',label:'B'}}],[3,{host:{id:'c',label:'C'}}],[4,{host:{id:'d',label:'D'}}],[5,{host:{id:'e',label:'E'}}]]);window.active=1;window.splitLayout='quad';window.paneKeys=[];window.rememberSessions=()=>{};window.draw=()=>{};window.renderModifierKeys=()=>{};window.historyEnabled=true;window.commandHistory=[];window.commands=[{command:'docker ps'}];window.applicableCommand=()=>true;window.termSave=()=>{};}""")
        for snippet in snippets:page.add_script_tag(content=snippet)
        assert page.evaluate('choosePanes()')==[1,2,3,4]
        assert page.evaluate('active=5;choosePanes()')==[1,2,3,5]
        assert page.evaluate('reorderTab(1,3);[...sessions.keys()]')==[2,3,1,4,5]
        assert page.evaluate('splitLayout="single";choosePanes()')==[5]
        assert page.evaluate("""() => {const s={modifiers:{Ctrl:1,Alt:0}};return [modifiedInput(s,'c').charCodeAt(0),s.modifiers.Ctrl,modifiedInput(s,'中')]}""")==[3,0,'中']
        assert page.evaluate("""() => {const s={modifiers:{Ctrl:0,Alt:2}};return [modifiedInput(s,'x').charCodeAt(0),s.modifiers.Alt]}""")==[27,2]
        assert page.evaluate("""() => {const s=sessions.get(1);rememberCommand(s,'docker logs app');rememberCommand(s,'export TOKEN=secret');rememberCommand(s,'ls\\npwd');return commandSuggestions(s,'docker')}""")==['docker logs app','docker ps']
        assert page.evaluate('commandHistory.length')==1
        check_shortcut_toolbar(browser,MODULES,src)
        browser.close()


if __name__ == '__main__':
    main()
