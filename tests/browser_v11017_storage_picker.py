"""Focused browser regression for the searchable file-storage connection picker."""
from pathlib import Path
import re
import sys
from unittest.mock import patch

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import storage_manager as sm
from test_webui import WebTests

case = WebTests()
case.setUp()


def mock_storage(console, obj):
    action = obj.get("action")
    if action == "connections":
        return {
            "webdav": [
                {"id": "default", "label": "默认 WebDAV"},
                {"id": "backup", "label": "备用 WebDAV"},
            ],
            "github": [{"id": "gh-main", "label": "GitHub 账户", "owner": "demo", "repo": "ipsync", "branch": "main"}],
            "server": [
                {"id": "home", "label": "家中服务器"},
                {"id": "office", "label": "办公室服务器"},
            ],
        }
    if action == "repos":
        return {"repositories": [{"owner": "demo", "name": "ipsync", "default_branch": "main"}]}
    if action == "branches":
        return {"branches": [{"name": "main"}]}
    if action == "list":
        return {"entries": [], "path": obj.get("path", ""), "max_bytes": 1024 * 1024}
    raise AssertionError("unexpected storage action: " + str(action))


try:
    with patch.object(sm, "handle", mock_storage), sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/chromium", headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1365, "height": 900}, http_credentials={"username": case.auth[0], "password": case.auth[1]})
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("""(() => {
          const store = new Map();
          Object.defineProperty(window, 'localStorage', {configurable:true, value:{
            getItem:k=>store.has(k)?store.get(k):null,
            setItem:(k,v)=>store.set(k,String(v)),
            removeItem:k=>store.delete(k),
            clear:()=>store.clear()
          }});
        })();""")

        def bridge(path, body):
            response = case.get(path) if body is None else case.post(path, body)
            return {"ok": response.ok, "status": response.status_code, "data": response.json()}

        page.expose_function("bridgeApi", bridge)
        html = case.get("/").text
        html = re.sub(r'<link rel="stylesheet"[^>]+>', "", html)
        html = re.sub(r'<script src="/ui.js[^>]+></script>', "", html)
        page.set_content(html)
        page.add_style_tag(content=case.get("/ui.css").text)
        page.add_style_tag(content=case.get("/editor-vendor.css").text)
        page.add_script_tag(content=case.get("/editor-vendor.js").text)
        page.evaluate("""() => {
          window.fetch = async (path, opt) => {
            const body = opt?.body ? JSON.parse(opt.body) : null;
            if (path === '/api/storage/files') {
              const action = body?.action;
              let data = {};
              if (action === 'connections') data = {
                webdav:[{id:'default',label:'默认 WebDAV'},{id:'backup',label:'备用 WebDAV'}],
                github:[{id:'gh-main',label:'GitHub 账户',owner:'demo',repo:'ipsync',branch:'main'}],
                server:[{id:'home',label:'家中服务器'},{id:'office',label:'办公室服务器'}]
              };
              else if (action === 'repos') data = {repositories:[{owner:'demo',name:'ipsync',default_branch:'main'}]};
              else if (action === 'branches') data = {branches:[{name:'main'}]};
              else if (action === 'list') data = {entries:[],path:body?.path||'',max_bytes:1048576};
              return {ok:true,status:200,json:async()=>data};
            }
            const result = await bridgeApi(path, body);
            return {ok:result.ok, status:result.status, json:async()=>result.data};
          };
        }""")
        page.add_script_tag(content=case.get("/ui.js").text)
        page.evaluate("fileVendorPromise=Promise.resolve()")
        page.wait_for_function('typeof cfg !== "undefined" && !!cfg')
        page.evaluate("document.getElementById('filesView').hidden=false; fmCreateWindow()")
        page.wait_for_function("!!document.querySelector('.fmWindow')")
        page.wait_for_function("window.fmState && !window.fmState.busy")
        debug = page.evaluate("({active:fmActive,size:fmWindows.size,state:window.fmState,notice:document.getElementById('notice')?.textContent})")
        print("STORAGE PICKER DEBUG", debug)
        assert debug["state"] and debug["state"]["connections"], debug
        page.locator("#fmStorageToggle").click()
        page.locator("#fmConnectionTypes button").first.wait_for()
        page.locator("#fmConnectionPickerToggle").click()
        assert page.locator("#fmConnectionPickerMenu").is_visible()
        assert page.locator("#fmConnectionTypes button").count() == 3

        page.locator("#fmConnectionSearch").fill("备用")
        assert page.locator("#fmConnectionList .fmConnectionPick").count() == 1
        page.locator("#fmConnectionList").get_by_role("button", name="备用 WebDAV").click()
        page.wait_for_function("fmWindows.get(fmActive).controller.state.scope?.profile_id === 'backup'")
        prefs = page.evaluate("JSON.parse(localStorage.getItem('ipsync.fmConnectionPicker.v1'))")
        assert prefs["recent"][0] == {"service": "webdav", "id": "backup"}

        page.locator("#fmConnectionPickerToggle").click()
        page.locator("#fmConnectionSearch").fill("")
        page.locator("#fmConnectionList .fmConnectionFavorite").first.click()
        assert page.locator("#fmConnectionFavorites .fmConnectionPick").count() == 1
        prefs = page.evaluate("JSON.parse(localStorage.getItem('ipsync.fmConnectionPicker.v1'))")
        assert prefs["favorites"][0]["service"] == "webdav"

        page.locator("#fmConnectionTypes button").nth(1).click()
        assert page.locator("#fmConnectionPickerMenu").is_visible()
        page.locator("#fmConnectionList").get_by_role("button", name="GitHub 账户").click()
        page.wait_for_function("fmWindows.get(fmActive).controller.state.scope?.service === 'github'")
        page.locator("#fmConnectionTypes button").nth(2).click()
        page.locator("#fmConnectionList").get_by_role("button", name="家中服务器").click()
        page.wait_for_function("fmWindows.get(fmActive).controller.state.scope?.profile_id === 'home'")

        page.evaluate("window.__viewCalls=[];window.view=(...args)=>{window.__viewCalls.push(args);return Promise.resolve()}")
        page.locator("#fmManageConnections").click()
        page.wait_for_function("window.__viewCalls.length === 1")
        assert page.evaluate("window.__viewCalls[0]") == ["settings", "server"]
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_function("!document.getElementById('fmStorageHost').hidden")
        page.locator("#fmConnectionPickerToggle").click()
        box = page.locator("#fmConnectionPickerMenu").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 391, box
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert not errors, errors
        browser.close()
        print("PASS: service filters, search, recent connections, favorites, GitHub and server selection, connection management route, mobile overflow")
finally:
    case.doCleanups()
