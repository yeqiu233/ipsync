import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"


class ContextualHelpAssetTests(unittest.TestCase):
    def test_help_assets_are_served(self):
        webui = (ROOT / "app" / "webui.py").read_text(encoding="utf-8")
        for route, filename in (
            ("/help-content.js", "help-content.js"),
            ("/help-ui.js", "help-ui.js"),
            ("/help-ui.css", "help-ui.css"),
        ):
            with self.subTest(route=route):
                self.assertIn(f"'{route}':('{filename}'", webui)
                self.assertTrue((STATIC / filename).is_file())

    def test_console_loads_help_after_feature_scripts(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        for asset in ("help-ui.css", "help-content.js", "help-ui.js"):
            self.assertIn(asset, html)
        self.assertLess(html.index("unified-sync.js"), html.index("help-content.js"))
        self.assertLess(html.index("help-content.js"), html.index("help-ui.js"))

    def test_standalone_editor_also_loads_help(self):
        html = (STATIC / "external-editor.html").read_text(encoding="utf-8")
        for asset in ("help-ui.css", "help-content.js", "help-ui.js"):
            self.assertIn(asset, html)

    def test_catalog_covers_major_modules_with_examples_and_flows(self):
        source = (STATIC / "help-content.js").read_text(encoding="utf-8")
        self.assertIn("window.ipHelpContent=Object.freeze(entries)", source)
        self.assertGreaterEqual(len(re.findall(r"\badd\(", source)), 180)
        self.assertGreaterEqual(len(re.findall(r"\['[^']*','[^']*'", source)), 20)
        for feature in ("压缩上传", "单向同步", "双向同步", "一键恢复", "DNS 管理", "万物互传", "WebDAV 配置", "GitHub 配置", "Cloudflare 配置", "在线终端", "文件管理"):
            with self.subTest(feature=feature):
                self.assertIn(feature, source)

    def test_hierarchical_help_visibility_settings(self):
        ui = (STATIC / "ui.js").read_text(encoding="utf-8")
        help_ui = (STATIC / "help-ui.js").read_text(encoding="utf-8")
        css = (STATIC / "ui.css").read_text(encoding="utf-8")
        for token in ("ipsync.contextHelp.v1", "getSettings:copySettings", "setSettings", "leftNav", "modulesEnabled", "dialogsEnabled", "itemsEnabled"):
            with self.subTest(token=token):
                self.assertIn(token, help_ui)
        for label in ("全局帮助开关", "左侧功能导航栏", "模块帮助设置", "顶部导航", "页面显示", "弹窗帮助", "单项功能说明", "恢复全部帮助默认设置"):
            with self.subTest(label=label):
                self.assertIn(label, ui)
        for module in ("unifiedArchiveView", "unifiedOnewayView", "unifiedTwowayView", "settings.webdav", "settings.github", "settings.cloudflare", "settings.monitor", "settings.editor", "settings.advanced", "externalEditor"):
            with self.subTest(module=module):
                self.assertIn(module, ui)
        self.assertIn("systemPrefHelpItemList", css)
        self.assertIn("systemPrefHelpModuleControls", css)
        self.assertIn("ipsync.contextHelp.v1", ui)
        self.assertIn("ipHelpReady", help_ui)
        self.assertIn("addEventListener('ipHelpReady'", ui)
        self.assertIn("window.ipHelp?.refresh()", ui)
        catalog = (STATIC / "help-content.js").read_text(encoding="utf-8")
        self.assertIn("const id=names.split('|')[0]", catalog)
        self.assertIn("grouped.get(id)", help_ui)

    def test_help_settings_are_a_dedicated_advanced_module(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        ui = (STATIC / "ui.js").read_text(encoding="utf-8")
        help_ui = (STATIC / "help-ui.js").read_text(encoding="utf-8")
        help_css = (STATIC / "help-ui.css").read_text(encoding="utf-8")
        layout_css = (STATIC / "ui.css").read_text(encoding="utf-8")
        self.assertIn('data-setting="help"', html)
        self.assertIn('id="helpPreferences"', html)
        self.assertIn("help:'帮助设置'", ui)
        self.assertIn("function renderHelpPreferences", ui)
        self.assertIn("all&&hp.leftNav", ui)
        self.assertIn("p.itemsEnabled=false", ui)
        self.assertIn("if(window.ipHelp?.refresh)return", help_ui)
        self.assertIn("helpScope.querySelectorAll('.ipHelpTrigger')", help_ui)
        self.assertIn(".ipHelpTrigger[hidden]", help_css)
        self.assertIn(">.decisionShell{flex:0 1 auto", layout_css)
        self.assertIn("grid-auto-rows:max-content;align-content:start", layout_css)

    def test_no_orphan_update_help_and_server_verified_saves(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        ui = (STATIC / "ui.js").read_text(encoding="utf-8")
        source = (STATIC / "help-ui.js").read_text(encoding="utf-8")
        css = (STATIC / "help-ui.css").read_text(encoding="utf-8")
        self.assertIn('class="updateActions" data-no-help', html)
        self.assertIn("anchor.closest('.updateActions,.separatorField')", source)
        self.assertIn("info.anchor.nextElementSibling===info.trigger", source)
        self.assertIn(".updateActions .ipHelpTrigger", css)
        self.assertIn("saveVerified", source)
        self.assertIn("const persisted=await helpRequest()", source)
        self.assertNotIn("helpPrefSubNav", ui)
        self.assertNotIn("helpPrefCategoryNav", ui)
        self.assertNotIn("helpPrefFoldActions", ui)
        self.assertNotIn("helpPrefSavedStatus", ui)
        self.assertIn("helpFoldAll=expanded=>updateHelp", ui)
        self.assertIn("helpFoldToolbar=expanded=>updateHelp", ui)
        self.assertIn("settingModuleActions={", ui)
        self.assertIn("help:['全部展开','全部收起']", ui)
        self.assertIn("fold(row,heading,controls,'module.'+key)", ui)

    def test_subtle_help_and_recent_catalog(self):
        css = (STATIC / "help-ui.css").read_text(encoding="utf-8")
        catalog = (STATIC / "help-content.js").read_text(encoding="utf-8")
        ui = (STATIC / "ui.js").read_text(encoding="utf-8")
        for token in ("width:14px;height:14px", "border:1px solid currentColor", "background:transparent", "font-weight:400"):
            self.assertIn(token, css)
        for token in ("历史记录保留", "选择连接", "搜索连接", "连接选择框默认宽度", "数据来源预览"):
            self.assertIn(token, catalog)
        self.assertIn("['quality','优选统计']", ui)
        self.assertIn("['settings.layout','界面布局']", ui)

    def test_interaction_supports_hover_click_keyboard_and_mobile(self):
        source = (STATIC / "help-ui.js").read_text(encoding="utf-8")
        css = (STATIC / "help-ui.css").read_text(encoding="utf-8")
        for token in ("pointerenter", "pointerleave", "keydown", "MutationObserver", "showPopover", "aria-expanded", "Escape"):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertIn("@media(max-width:680px)", css)
        self.assertIn(".ipHelpFlow", css)
        self.assertIn(".ipHelpExample", css)


    def test_unified_task_nav_uses_same_rounded_card_surface_as_other_task_navs(self):
        css = (STATIC / "ui.css").read_text(encoding="utf-8")
        selector = "#tasksView>.pageHead,#dnsView>.pageHead,#logsView>.pageHead,#unifiedView>.pageHead,#filesView .fmPageHead{"
        self.assertIn(selector, css)
        declarations = css.split(selector, 1)[1].split("}", 1)[0]
        for declaration in (
            "background:var(--surface)",
            "border:1px solid var(--line)",
            "border-radius:var(--card-radius)",
            "box-shadow:var(--shadow)",
        ):
            with self.subTest(declaration=declaration):
                self.assertIn(declaration, declarations)



if __name__ == "__main__":
    unittest.main()
