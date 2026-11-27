"""Ensure the file-manager help link is centered below its own title."""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'app' / 'static'
html = (ROOT / 'index.html').read_text()
html = re.sub(r'<link rel="stylesheet"[^>]+>|<script src="/ui.js[^>]+></script>', '', html)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
    page = browser.new_page()
    page.set_content(html)
    page.add_style_tag(content=(ROOT / 'ui.css').read_text())
    page.evaluate('''() => {document.querySelectorAll('.view').forEach(v => v.hidden = v.id !== 'filesView');}''')
    for width in (1440, 1024, 681, 680, 390, 320):
        page.set_viewport_size({'width': width, 'height': 850})
        title = page.locator('#filesView .fmPageIntro h1').bounding_box()
        link = page.locator('#filesView .pageMore').bounding_box()
        assert title and link, width
        assert abs(title['x'] + title['width']/2 - link['x'] - link['width']/2) <= 1, (width,title,link)
        assert link['y'] >= title['y'] + title['height'] - 1, (width,title,link)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), width
        print(f'{width}px: help centered below title')
    browser.close()
