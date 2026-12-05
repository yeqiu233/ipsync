"""Exercise the real quick-command renderer and spacing rules at several widths."""
from playwright.sync_api import sync_playwright
from test_layout_browser_parity import STATIC, SHELL

ui = (STATIC / "ui.js").read_text(encoding="utf-8")
terminal = (STATIC / "terminal.js").read_text(encoding="utf-8")
renderer = terminal[terminal.index("function drawCommands(){"):terminal.index("function drawSettings(){")]
helpers = ui[ui.index("function validPageSize("):ui.index("function normalizeSystemPreferences(")] + ui[ui.index("function bindPageSizeSelect("):ui.index("function selectOverviewPage(")]

with sync_playwright() as p:
    browser = p.chromium.launch()
    for width in (1920, 1536, 900, 390):
        page = browser.new_page(viewport={"width": width, "height": 1000})
        def route_handler(route):
            path = route.request.url.split("?", 1)[0].removeprefix("http://ipsync.test/")
            if not path:
                route.fulfill(status=200, content_type="text/html; charset=utf-8", body=SHELL)
            elif path in ("ui.css", "help-ui.css", "compact-startup.css"):
                route.fulfill(status=200, content_type="text/css; charset=utf-8", body=(STATIC / path).read_text(encoding="utf-8"))
            else:
                route.fulfill(status=404, body="")
        page.route("**/*", route_handler)
        page.goto("http://ipsync.test/")
        page.add_script_tag(content=(STATIC / "layout-preferences.js").read_text(encoding="utf-8"))
        page.add_script_tag(content=helpers)
        page.add_script_tag(content=renderer)
        result = page.evaluate("""async width => {
          window.$=id=>document.getElementById(id);
          window.el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
          window.button=(text,fn,cls)=>{const n=el('button',text,cls);n.onclick=fn;return n;};
          window.uiSortHeader=label=>{const th=el('th');th.append(el('button',label+' ↕','uiTableSortButton'));return th;};
          window.uiSortedRows=rows=>rows;
          window.readSystemPreferences=()=>({rememberPage:false});window.allCommandGroups=()=>[];window.sharedCommands=()=>{};
          window.commandPage={page:1,size:15};window.commandGroup='';window.commandSearch='';window.commandSelected=new Set();window.commandSort={};
          window.commands=[];
          if(width>900)document.body.classList.add('navPinned');
          const view=$('terminalView');for(const n of document.querySelectorAll('main > .view'))n.hidden=n!==view;
          $('serverPanel').hidden=true;$('termMain').hidden=true;const aux=$('termAux');aux.hidden=false;aux.classList.add('terminalCommandsPage');
          document.body.dataset.spacingActive='terminalCommands';
          document.body.removeAttribute('data-spacing-bootstrap');
          const style=document.createElement('style');style.textContent=spacingCSS({},width<=900?'mobile':'desktop','terminalCommands');document.head.append(style);
          const wait=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const measure=()=>{
            const table=aux.querySelector('table'),wrap=table.parentElement,rect=n=>n.getBoundingClientRect(),head=table.tHead.rows[0].lastElementChild;
            const right=rect(wrap).left+wrap.clientLeft+wrap.clientWidth;
            const buttons=[...table.querySelectorAll('tbody .actions button')];
            return {width:wrap.clientWidth,scroll:wrap.scrollWidth,tableFits:rect(table).right<=right+1,headerFits:rect(head).right<=right+1,
              buttonsFit:buttons.every(b=>rect(b).right<=Math.min(right,rect(b.closest('td')).right)+1&&b.scrollWidth<=b.clientWidth+1),
              buttons:buttons.length,empty:!!table.querySelector('.commandEmptyCell'),
              preview:table.tBodies[0].rows[0].cells[2]?.title||'',ellipsis:table.tBodies[0].rows[0].cells[2]&&getComputedStyle(table.tBodies[0].rows[0].cells[2]).textOverflow};
          };
          drawCommands();await wait();const empty=measure();
          commands=[{name:'测试命令'.repeat(50),command:'echo '+ 'long-command-'.repeat(200),group:'测试分组'.repeat(30),favorite:true},{name:'普通命令',command:'pwd',group:''}];
          drawCommands();await wait();const populated=measure();
          return {empty,populated};
        }""", width)
        for state in result.values():
            assert state["width"] > 0 and state["scroll"] <= state["width"] + 1, (width, result)
            assert state["tableFits"] and state["headerFits"] and state["buttonsFit"], (width, result)
        assert result["empty"]["empty"], result
        assert result["populated"]["buttons"] == 4, result
        assert result["populated"]["preview"].startswith("echo long-command-") and result["populated"]["ellipsis"] == "ellipsis", result
        print("Quick command width:", width, {k: {x:y for x,y in v.items() if x!="preview"} for k,v in result.items()})
        page.close()
    browser.close()
