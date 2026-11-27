"""Markdown rendering without network downloads; capability and security checks."""
import pytest
from test_v1912 import bridge, start
from main import SyncError
from markdown_preview import render


def test_markdown_render(bridge):
    b, store = bridge
    token = start(b, 'README.md')
    text = '# 标题\n\n**粗体**\n\n| 列 | 值 |\n|---|---|\n|a|b|\n\n```sh\necho hi\n```\n\n- [x] 完成\n\n> 引用'
    html = b.handle({'action':'render_markdown','session':token,'text':text})['html']
    for x in ['<h1 data-md-line="0">标题','<strong>粗体</strong>','<table','<td>a</td>','<pre>','echo hi','checked=""','<blockquote']:
        assert x in html
    assert store.files['README.md']==b'# hello' and store.writes==0
    with pytest.raises(SyncError): b.handle({'action':'render_markdown','session':start(b,'a.txt','text'),'text':text})
    with pytest.raises(SyncError): b.handle({'action':'render_markdown','session':token,'text':'a'*(1024*1024+1)})
    b.handle({'action':'close','session':token})
    with pytest.raises(SyncError): b.handle({'action':'render_markdown','session':token,'text':text})


def test_preview_security():
    html=render('<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n![x](https://example.org/a.png)\n\n[x](javascript:alert(1))\n\n[x](data:text/html,abc)\n\n[x](https://example.org/?a=1&b=2)\n\n[x](/api/editors)\n\n```html\n<script>alert(1)</script>\n```')
    assert '<script>' not in html and '<img' not in html and 'href="javascript:' not in html and 'href="data:' not in html and 'href="/api/' not in html
    assert 'href="https://example.org/?a=1&amp;b=2"' in html and 'noopener noreferrer' in html
    assert '&lt;script&gt;' in html and '[图片：x]' in html
