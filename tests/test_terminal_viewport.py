"""Exercise the pinned production xterm/FitAddon in Chromium, without an SSH server."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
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
        browser.close()


if __name__ == '__main__':
    main()
