"""Offline Markdown renderer. Raw HTML and remote images are never executed/loaded."""
from html import escape
import re
from urllib.parse import urlsplit
from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML

class PreviewRenderer(RendererHTML):
    def link_open(self, tokens, idx, options, env):
        href = tokens[idx].attrGet('href') or ''
        try:
            url = urlsplit(href)
            if url.scheme in ('http', 'https') and url.hostname and not url.username and not url.password:
                return '<a target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" href="'+escape(href, quote=True)+'">'
        except ValueError:
            pass
        return '<a>'

    def image(self, tokens, idx, options, env):
        alt = self.renderInlineAsText(tokens[idx].children, options, env)
        return '<span class="md-image-placeholder">[图片：'+escape(alt)+']</span>'

    def fence(self, tokens, idx, options, env):
        line = tokens[idx].map[0] if tokens[idx].map else 0
        return f'<div data-md-line="{line}">'+super().fence(tokens, idx, options, env)+'</div>\n'


class JoplinPreviewRenderer(PreviewRenderer):
    """Only allow validated Joplin item IDs; never render untrusted raw HTML or remote images."""
    def link_open(self, tokens, idx, options, env):
        href = tokens[idx].attrGet('href') or ''
        if re.fullmatch(r':/[a-fA-F0-9]{32}', href):
            return '<a href="#" data-jp-ref="'+href[2:].lower()+'" data-jp-kind="link">'
        return super().link_open(tokens, idx, options, env)

    def image(self, tokens, idx, options, env):
        src = tokens[idx].attrGet('src') or ''
        alt = self.renderInlineAsText(tokens[idx].children, options, env)
        if re.fullmatch(r':/[a-fA-F0-9]{32}', src):
            return '<span class="jpInlineResource" data-jp-ref="'+src[2:].lower()+'" data-jp-kind="image">'+escape(alt or '图片')+'</span>'
        return super().image(tokens, idx, options, env)


def render(text, joplin=False):
    md = MarkdownIt('gfm-like2', {'html':False, 'linkify':False, 'alerts':False, 'maxNesting':40}, renderer_cls=JoplinPreviewRenderer if joplin else PreviewRenderer)
    tokens = md.parse(text)
    lines = text.split('\n')
    for token in tokens:
        if joplin and token.type == 'list_item_open' and token.map:
            line = token.map[0]
            if line < len(lines) and re.match(r'^ {0,3}(?:[-+*]|\d+[.)])[ \t]+\[[ xX]\](?:[ \t]|$)', lines[line]):
                token.attrSet('data-jp-task', str(line))
        if token.map and token.block and token.nesting >= 0 and token.type != 'inline':
            token.attrSet('data-md-line', str(token.map[0]))
    return md.renderer.render(tokens, md.options, {})
