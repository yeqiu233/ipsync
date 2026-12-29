"""Exercise the production login entry in Chromium at phone and desktop sizes."""
from pathlib import Path
from urllib.parse import urlsplit
import os
from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
BASE = "https://ipsync.test"
ASSETS = {
    "/": ("login.html", "text/html"),
    "/login": ("login.html", "text/html"),
    "/login.css": ("login.css", "text/css"),
    "/login.js": ("login.js", "application/javascript"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}


def check_layout(page, w, h, *, touch=False, fit=True):
    page.set_viewport_size({"width": w, "height": h})
    result = page.evaluate("""() => {
      const card=document.querySelector('.card'), box=card.getBoundingClientRect(),
        root=document.documentElement, style=getComputedStyle,
        theme=document.querySelector('.theme').getBoundingClientRect();
      return {viewport:innerWidth, documentWidth:root.scrollWidth,
        card:{left:box.left,right:box.right,width:box.width,top:box.top,bottom:box.bottom},
        theme:{right:theme.right,bottom:theme.bottom},
        font:parseFloat(style(document.querySelector('#password')).fontSize),
        inputHeight:document.querySelector('.control').offsetHeight,
        eyeHeight:document.querySelector('#eye').offsetHeight,
        submitHeight:document.querySelector('#submit').offsetHeight};
    }""")
    assert result["viewport"] == w and result["documentWidth"] <= w + 1, result
    card = result["card"]
    assert card["left"] >= 0 and card["right"] <= w + 1, result
    assert card["width"] <= 390 and abs(card["left"] - (w-card["right"])) <= 2, result
    if fit:
        assert card["top"] >= 0 and card["bottom"] <= h, result
    assert result["theme"]["right"] <= w, result
    if touch:
        assert result["font"] >= 16, result
        assert result["inputHeight"] >= 44, result
        assert result["eyeHeight"] >= 44 and result["submitHeight"] >= 44, result
    print("login", w, h, result)


with sync_playwright() as p:
    executable = os.environ.get("CHROMIUM_EXECUTABLE")
    browser = p.chromium.launch(**({"executable_path": executable} if executable else {}))
    for w,h,touch in [(360,640,True),(390,844,True),(768,1024,True),(1440,900,False)]:
        context = browser.new_context(viewport={"width":w,"height":h},
                                      is_mobile=touch, has_touch=touch, device_scale_factor=1, color_scheme="light")
        page = context.new_page()
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def route(request):
            path = urlsplit(request.request.url).path
            if path in ASSETS:
                name, mime = ASSETS[path]
                request.fulfill(path=str(STATIC / name), content_type=mime+"; charset=utf-8")
            elif path == "/api/status":
                request.fulfill(status=401, json={})
            elif path == "/api/login":
                requests.append(request.request.post_data_json)
                if touch:
                    request.fulfill(status=403, json={"error": "测试登录错误" * 50})
                else:
                    request.fulfill(status=200, json={"ok": True})
            else:
                request.abort()
        page.route(BASE+"/**", route)
        page.goto(BASE+"/login")
        check_layout(page,w,h,touch=touch)
        page.locator("#username").fill("test")
        page.locator("#password").fill("sample-only")
        page.get_by_role("button", name="显示密码").click()
        assert page.locator("#password").get_attribute("type") == "text"
        page.get_by_role("button", name="隐藏密码").click()
        assert page.locator("#password").get_attribute("type") == "password"
        page.get_by_role("button", name="切换明暗主题").click()
        assert page.locator("html").evaluate("e => e.classList.contains('dark')")
        if touch:
            # Resize after loading/focus: approximates the available height with
            # the soft keyboard visible. Then rotate and return to portrait.
            page.locator("#password").focus()
            check_layout(page,w,300,touch=True,fit=False)
            page.locator("#submit").scroll_into_view_if_needed()
            page.get_by_role("button",name="登 录").click()
            page.locator("#loginError").wait_for(state="visible")
            assert requests == [{"username": "test", "password": "sample-only"}]
            assert page.get_by_role("button", name="登 录").is_enabled()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            check_layout(page,h,w,touch=True,fit=False)
            check_layout(page,w,h,touch=True,fit=False)
        else:
            assert page.locator(".card").bounding_box()["width"] == 390
            page.get_by_role("button",name="登 录").click()
            page.wait_for_url(BASE+"/")
            assert requests == [{"username": "test", "password": "sample-only"}]
        assert not errors, errors
        context.close()
    browser.close()
