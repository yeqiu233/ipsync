"""Persistent, validated manual window geometry stored inside the application data directory."""
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading


_KEY_RE = re.compile(r"^(?:contentFit\.v\d+\.|viewportFit\.v\d+\.|dialog\.|fm\.window\.)[A-Za-z0-9._-]{1,180}$")
_MAX_ENTRIES = 500


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_key(key):
    if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
        raise ValueError("窗口布局标识无效")
    return key


def _validate_value(key, value):
    if not isinstance(value, dict):
        raise ValueError("窗口尺寸格式无效")
    rect = value.get("rect")
    if key.startswith("fm.window."):
        if not isinstance(rect, list) or len(rect) != 4 or not all(_number(x) for x in rect):
            raise ValueError("文件窗口尺寸格式无效")
        x, y, width, height = rect
        clean_rect = [round(x, 2), round(y, 2), round(width, 2), round(height, 2)]
    else:
        if not isinstance(rect, dict) or not all(_number(rect.get(k)) for k in ("x", "y", "width", "height")):
            raise ValueError("弹窗尺寸格式无效")
        x, y, width, height = (rect[k] for k in ("x", "y", "width", "height"))
        clean_rect = {
            "x": round(x, 2), "y": round(y, 2),
            "width": round(width, 2), "height": round(height, 2),
        }
    if abs(x) > 16000 or abs(y) > 16000 or not 100 <= width <= 16000 or not 80 <= height <= 16000:
        raise ValueError("窗口尺寸超出允许范围")
    result = {"rect": clean_rect, "maximized": value.get("maximized") is True}
    if not key.startswith("fm.window."):
        result["restoreAuto"] = value.get("restoreAuto") is True
    return result


class WindowLayoutStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def _read_unlocked(self):
        try:
            raw = self.path.read_bytes()
            if len(raw) > 512 * 1024:
                return {}
            obj = json.loads(raw)
        except (OSError, ValueError, UnicodeError):
            return {}
        source = obj.get("windows") if isinstance(obj, dict) else None
        if not isinstance(source, dict):
            return {}
        result = {}
        for key, value in source.items():
            try:
                result[_validate_key(key)] = _validate_value(key, value)
            except (ValueError, TypeError):
                continue
        return dict(list(result.items())[-_MAX_ENTRIES:])

    def _authoritative_unlocked(self):
        try:
            obj = json.loads(self.path.read_bytes())
            return isinstance(obj, dict) and obj.get("authoritative") is True
        except (OSError, ValueError):
            return False

    def _write_unlocked(self, windows, authoritative=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self.path.parent, mode="w", encoding="utf-8", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump({"windows": windows, "authoritative": authoritative}, stream, ensure_ascii=False, separators=(",", ":"))
        try:
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def read(self):
        with self.lock:
            result = {"windows": self._read_unlocked()}
            if self._authoritative_unlocked():
                result["authoritative"] = True
            return result

    def update(self, obj):
        if not isinstance(obj, dict):
            raise ValueError("窗口布局请求格式无效")
        action = obj.get("action")
        with self.lock:
            windows = self._read_unlocked()
            if action == "clear":
                windows = {}
            elif action == "delete":
                key = _validate_key(obj.get("key"))
                windows.pop(key, None)
            elif action == "save":
                key = _validate_key(obj.get("key"))
                windows.pop(key, None)
                windows[key] = _validate_value(key, obj.get("value"))
            elif action == "merge":
                incoming = obj.get("windows")
                if not isinstance(incoming, dict) or len(incoming) > _MAX_ENTRIES:
                    raise ValueError("窗口布局批量数据无效")
                for key, value in incoming.items():
                    key = _validate_key(key)
                    if value is None:
                        windows.pop(key, None)
                    else:
                        windows.pop(key, None)
                        windows[key] = _validate_value(key, value)
            else:
                raise ValueError("未知窗口布局操作")
            windows = dict(list(windows.items())[-_MAX_ENTRIES:])
            self._write_unlocked(windows, self._authoritative_unlocked() or action == "clear")
            return {"windows": windows}


# Server-side help preferences are deliberately separate from window geometry.
_HELP_FLAGS = ("enabled", "leftNav", "modulesEnabled", "dialogsEnabled", "itemsEnabled")
_HELP_MAPS = ("navItems", "items", "folds")
_HELP_MAX = 256 * 1024


def default_help_settings():
    return {**dict.fromkeys(_HELP_FLAGS, True), **{k: {} for k in _HELP_MAPS}, "modules": {}}


def _help_key(key):
    if not isinstance(key, str) or not 1 <= len(key) <= 200 or key in ("__proto__", "constructor", "prototype") or any(ord(c) < 32 for c in key):
        raise ValueError("帮助设置标识无效")
    return key


def validate_help_settings(obj):
    if not isinstance(obj, dict) or set(obj) - set(default_help_settings()):
        raise ValueError("帮助设置格式无效")
    result = default_help_settings()
    for key in _HELP_FLAGS:
        if key in obj:
            if type(obj[key]) is not bool:
                raise ValueError("帮助开关格式无效")
            result[key] = obj[key]
    for key in (*_HELP_MAPS, "modules"):
        values = obj.get(key, {})
        if not isinstance(values, dict) or len(values) > 2048:
            raise ValueError("帮助设置项目过多或格式无效")
        for name, value in values.items():
            _help_key(name)
            if key == "modules":
                if not isinstance(value, dict) or set(value) - {"enabled", "topNav", "page"} or any(type(v) is not bool for v in value.values()):
                    raise ValueError("模块帮助设置格式无效")
            elif type(value) is not bool:
                raise ValueError("帮助开关格式无效")
            result[key][name] = value
    if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > _HELP_MAX:
        raise ValueError("帮助设置过大")
    return result


def _help_merge(current, patch, depth=0):
    if depth > 3 or not isinstance(patch, dict):
        raise ValueError("帮助设置变更格式无效")
    result = dict(current)
    for key, value in patch.items():
        _help_key(key)
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict):
            old = result.get(key)
            result[key] = _help_merge(old if isinstance(old, dict) else {}, value, depth + 1)
        elif type(value) is bool:
            result[key] = value
        else:
            raise ValueError("帮助设置变更格式无效")
    return result


class HelpSettingsStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def _read(self):
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return None
        if len(raw) > _HELP_MAX:
            raise ValueError("帮助设置文件过大")
        return validate_help_settings(json.loads(raw))

    def _write(self, settings):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, mode="w", encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(settings, stream, ensure_ascii=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def read(self):
        with self.lock:
            return {"settings": self._read()}

    def update(self, obj):
        if not isinstance(obj, dict):
            raise ValueError("帮助设置请求格式无效")
        with self.lock:
            current = self._read()
            action = obj.get("action")
            if action == "initialize":
                # Only the first browser with legacy preferences may migrate them.
                if current is not None:
                    return {"settings": current}
                settings = validate_help_settings(obj.get("settings"))
            elif action == "save":
                settings = validate_help_settings(_help_merge(current or default_help_settings(), obj.get("changes")))
            elif action == "reset":
                settings = default_help_settings()
            else:
                raise ValueError("未知帮助设置操作")
            self._write(settings)
            return {"settings": settings}


# Shared display preferences, not session state, credentials or business settings.
_SYSTEM_CHOICES = {
    "font": ("default", "yahei", "system", "heiti", "serif"),
    "gap": ("default", "compact", "relaxed"),
    "radius": (0, 6, 10, 14, 18),
    "navWidth": (0, 218, 240, 260, 280, 300),
    "pageSize": (5, 10, 15, 20, 50, 100),
    "refreshSeconds": (3, 5, 10, 15, 30, 60),
    "unifiedRefreshSeconds": (3, 5, 10, 15, 30, 60),
    "startView": ("overview", "tasksView", "dnsView", "filesView", "terminalView",
                  "unifiedArchiveView", "unifiedOnewayView", "unifiedTwowayView", "settings", "logsView"),
    "theme": ("light", "dark"),
    "palette": ("aurora", "lavender", "mint", "peach", "deep-space", "classic"),
    "qualityRankSize": ("auto", "5", "10", "20", "50", "100"),
    "terminal.page": ("main", "hosts", "commands", "settings"),
    "audioQueue.mode": ("sequence", "shuffle"),
    "mediaPlaybackMode": ("auto", "direct", "openlist", "relay"),
    "imagePlaybackMode": ("auto", "direct", "openlist", "relay"),
    "fmDefaultView": ("xl","large","medium","small","list","details","tiles","content"),
    "sshDefaultView": ("xl","large","medium","small","list","details","tiles","content"),
    "fmDefaultPane": ("none","details","preview"),
    "sshDefaultPane": ("none","details","preview"),
    "videoDefaultQuality": ("auto","original"),
    "videoDefaultRate": ("0.5","0.75","1","1.25","1.5","2"),
    "transferPageSize": (10,20,30,50,100),
    "recyclePageSize": (10,20,30,50,100),
    "transferDateRange": ("all","1","7","15","30"),
}
_SYSTEM_BOOL = {"rememberWindows", "rememberTextarea", "rememberPage", "rememberView",
                "editorWrap", "editorLineNumbers", "navPinned", "collapseSync", "collapseDns", "extrasInitialized",
                "terminal.actions", "terminal.moreKeys", "terminal.filesHidden.mobile", "terminal.filesHidden.desktop", "fm.actions", "rememberFileViews", "rememberFileColumns", "videoAutoAudioRepair"}
_SYSTEM_SIZES = {group + axis for group in ("large", "output", "workspace", "medium", "normal", "file", "visual", "audio", "transfer", "diagnostic")
                 for axis in ("Width", "Height")}
_DISPLAY_KEY = re.compile(r"^(?:pageSize|page|textarea|systemPrefs\.fold|panel\.tasks|panel\.settings)\.[A-Za-z0-9._-]{1,180}$")



# Fine-grained spacing preferences: spacing accepts one decimal; module geometry stays integer-only.
_SPACING_BOUNDS = {
    "top": (0, 32),
    "left": (0, 32),
    "right": (0, 32),
    "bottom": (0, 32),
    "navGap": (0, 32),
    "moduleGap": (0, 32),
    "cardX": (0, 32),
    "cardY": (0, 32),
    "rowGap": (0, 24),
    "cardPadding": (0, 32),
    "rowPadding": (0, 24),
    "toolbarGap": (0, 32),
    "fieldGap": (0, 32),
    "menuGap": (0, 24),
    "menuHeight": (28, 64),
    "navWidth": (150, 300),
    "moduleWidth": (40, 100),
    "moduleMinHeight": (0, 800),
    "moduleColumns": (0, 2),
    "cardColumns": (0, 6),
    "cardMinWidth": (0, 800),
    "cardMinHeight": (0, 500),
    "cardHeight": (0, 2400),
    "rowMinHeight": (0, 180),
    "workHeight": (0, 1200),
    "rankColumns": (0, 4),
}
_SPACING_INTEGER_FIELDS = {"moduleWidth","moduleColumns","cardColumns","rankColumns"}

_SPACING_SCOPES = {
    "global": ["top","left","right","bottom","navGap","moduleGap","cardX","cardY","rowGap","cardPadding","rowPadding","toolbarGap","fieldGap","menuGap","menuHeight","navWidth","moduleWidth","moduleMinHeight","moduleColumns","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight","workHeight","rankColumns"],
    "overview": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","rowGap","rowPadding","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight","moduleColumns"],
    "overviewMetrics": ["cardX","cardY","cardPadding","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "overviewSync": ["rowGap","rowPadding","cardPadding","moduleWidth","moduleMinHeight","rowMinHeight"],
    "overviewDns": ["rowGap","rowPadding","cardPadding","moduleWidth","moduleMinHeight","rowMinHeight"],
    "quality": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","rowGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight","workHeight","rankColumns"],
    "qualityMetrics": ["cardX","cardY","cardPadding","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "qualityRank": ["cardX","cardPadding","rowGap","rowPadding","moduleWidth","workHeight","rowMinHeight","rankColumns"],
    "qualityToolbar": ["toolbarGap","cardPadding","moduleWidth","moduleMinHeight"],
    "tasksView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "dnsView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "filesView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","rowPadding","moduleWidth","workHeight","rowMinHeight"],
    "terminalView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","rowPadding","fieldGap","moduleWidth","workHeight","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight"],
    "terminalMain": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardPadding","moduleWidth","workHeight"],
    "terminalHosts": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","rowPadding","moduleWidth","workHeight","rowMinHeight"],
    "terminalCommands": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","rowPadding","moduleWidth","workHeight","rowMinHeight"],
    "terminalSettings": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","workHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "unifiedArchiveView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "unifiedOnewayView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "unifiedTwowayView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settings": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingWebdav": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingNetdisk": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingGithub": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingCloudflare": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingMonitor": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingEditor": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "settingLayout": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight"],
    "settingHelp": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight"],
    "settingAdvanced": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","cardX","cardY","cardPadding","fieldGap","moduleWidth","moduleMinHeight","cardColumns","cardMinWidth","cardMinHeight"],
    "logsView": ["top","left","right","bottom","navGap","moduleGap","toolbarGap","rowPadding","moduleWidth","workHeight","rowMinHeight"],
    "sidebar": ["menuGap","menuHeight","navWidth"],
    "preset1": ["top","left","right","bottom","navGap","moduleGap","cardX","cardY","rowGap","cardPadding","rowPadding","toolbarGap","fieldGap","menuGap","menuHeight","navWidth","moduleWidth","moduleMinHeight","moduleColumns","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight","workHeight","rankColumns"],
    "preset2": ["top","left","right","bottom","navGap","moduleGap","cardX","cardY","rowGap","cardPadding","rowPadding","toolbarGap","fieldGap","menuGap","menuHeight","navWidth","moduleWidth","moduleMinHeight","moduleColumns","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight","workHeight","rankColumns"],
    "preset3": ["top","left","right","bottom","navGap","moduleGap","cardX","cardY","rowGap","cardPadding","rowPadding","toolbarGap","fieldGap","menuGap","menuHeight","navWidth","moduleWidth","moduleMinHeight","moduleColumns","cardColumns","cardMinWidth","cardMinHeight","rowMinHeight","workHeight","rankColumns"],
}



# Extended manual module geometry and typography controls.
_SPACING_BOUNDS.update({
    "modulePadX": (0, 64), "modulePadY": (0, 64), "moduleRadius": (0, 32), "moduleBorderWidth": (0, 6),
    "headingMinHeight": (0, 180), "headingPadX": (0, 48), "headingPadY": (0, 32), "headingTitleSize": (8, 32),
    "headingDescSize": (8, 22), "headingDescGap": (0, 20), "headingActionHeight": (18, 64),
    "headingActionPadX": (0, 28), "headingActionGap": (0, 32), "headingActionFontSize": (8, 24),
    "headingBadgeFontSize": (8, 20), "headingBadgePadX": (0, 20), "headingBadgePadY": (0, 12),
    "cardPaddingX": (0, 64), "cardPaddingY": (0, 64), "cardRadius": (0, 32), "cardBorderWidth": (0, 6),
    "tableHeadHeight": (0, 120), "tableHeadPadX": (0, 40), "tableHeadPadY": (0, 32), "tableHeadFontSize": (8, 24),
    "rowPadX": (0, 48), "rowPadY": (0, 32), "rowRadius": (0, 32), "rowBorderWidth": (0, 6),
    "rowTitleSize": (8, 24), "rowDescSize": (8, 22), "rowMetricSize": (8, 32), "rowIconSize": (0, 72),
    "rowActionHeight": (18, 60), "rowActionPadX": (0, 24), "rowActionGap": (0, 24),
    "taskCardMinHeight": (0, 900), "taskCardRadius": (0, 32), "taskCardBorderWidth": (0, 6),
    "taskHeadMinHeight": (0, 180), "taskHeadPadX": (0, 64), "taskHeadPadY": (0, 48),
    "taskHeadTitleSize": (8, 28), "taskHeadDescSize": (8, 22), "taskHeadActionHeight": (18, 64),
    "taskHeadActionGap": (0, 24), "taskBodyPadX": (0, 64), "taskBodyPadY": (0, 64),
    "taskFooterPadX": (0, 64), "taskFooterPadY": (0, 48),
    "taskInfoGap": (0, 24), "taskInfoLabelSize": (8, 20), "taskInfoValueSize": (8, 24),
    "taskRunGap": (0, 24), "taskStatusSize": (8, 20), "taskMetricGap": (0, 24),
    "taskMetricLabelSize": (8, 20), "taskMetricValueSize": (8, 28),
    "taskFooterActionHeight": (18, 64), "taskFooterActionPadX": (0, 28),
    "taskFooterActionGap": (0, 24), "taskFooterActionFontSize": (8, 24),
})
# Detailed frame, heading, table and task-card measurements allow 0.1px precision.
_MODULE_FRAME_FIELDS = ["modulePadX", "modulePadY", "moduleRadius", "moduleBorderWidth"]
_HEADING_FIELDS = ["headingMinHeight", "headingPadX", "headingPadY", "headingTitleSize", "headingDescSize",
                   "headingDescGap", "headingActionHeight", "headingActionPadX", "headingActionGap",
                   "headingActionFontSize", "headingBadgeFontSize", "headingBadgePadX", "headingBadgePadY"]
_CARD_DETAIL_FIELDS = ["cardPaddingX", "cardPaddingY", "cardRadius", "cardBorderWidth"]
_TABLE_DETAIL_FIELDS = ["tableHeadHeight", "tableHeadPadX", "tableHeadPadY", "tableHeadFontSize"]
_ROW_DETAIL_FIELDS = ["rowPadX", "rowPadY", "rowRadius", "rowBorderWidth", "rowTitleSize", "rowDescSize",
                      "rowMetricSize", "rowIconSize", "rowActionHeight", "rowActionPadX", "rowActionGap"]
_TASK_CARD_FIELDS = ["taskCardMinHeight", "taskCardRadius", "taskCardBorderWidth", "taskHeadMinHeight",
                     "taskHeadPadX", "taskHeadPadY", "taskHeadTitleSize", "taskHeadDescSize",
                     "taskHeadActionHeight", "taskHeadActionGap", "taskBodyPadX", "taskBodyPadY",
                     "taskInfoGap", "taskInfoLabelSize", "taskInfoValueSize", "taskRunGap", "taskStatusSize",
                     "taskMetricGap", "taskMetricLabelSize", "taskMetricValueSize", "taskFooterPadX", "taskFooterPadY",
                     "taskFooterActionHeight", "taskFooterActionPadX", "taskFooterActionGap", "taskFooterActionFontSize"]
_EXTENDED_SCOPE_FIELDS = {
    "global": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS + _TASK_CARD_FIELDS,
    "overview": _MODULE_FRAME_FIELDS, "overviewMetrics": _CARD_DETAIL_FIELDS,
    "overviewSync": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "overviewDns": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "quality": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "qualityMetrics": _CARD_DETAIL_FIELDS, "qualityRank": _CARD_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "qualityToolbar": _MODULE_FRAME_FIELDS + _HEADING_FIELDS,
    "tasksView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TASK_CARD_FIELDS,
    "dnsView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TASK_CARD_FIELDS,
    "filesView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "terminalView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "terminalMain": _MODULE_FRAME_FIELDS + _HEADING_FIELDS,
    "terminalHosts": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "terminalCommands": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
    "terminalSettings": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "unifiedArchiveView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "unifiedOnewayView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "unifiedTwowayView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settings": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingWebdav": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingNetdisk": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingGithub": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingCloudflare": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingMonitor": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingEditor": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingLayout": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingHelp": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "settingAdvanced": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS,
    "logsView": _MODULE_FRAME_FIELDS + _HEADING_FIELDS + _CARD_DETAIL_FIELDS + _TABLE_DETAIL_FIELDS + _ROW_DETAIL_FIELDS,
}
for _scope, _fields in _EXTENDED_SCOPE_FIELDS.items():
    _SPACING_SCOPES[_scope] = list(dict.fromkeys(_SPACING_SCOPES.get(_scope, []) + _fields))

for _scope in ("global", "tasksView", "dnsView", "preset1", "preset2", "preset3"):
    _SPACING_SCOPES[_scope].append("cardHeight")

for _field, (_low, _high) in list(_SPACING_BOUNDS.items()):
    if _field not in {"navWidth", "moduleWidth"} and not _field.endswith("Size"):
        _SPACING_BOUNDS[_field] = (0, _high)
for _scope in ("filesView", "logsView", "terminalMain"):
    _SPACING_SCOPES[_scope] = list(dict.fromkeys(_SPACING_SCOPES[_scope] + ["cardPadding"]))

# Integrated compact-layout parameters, shared with the browser's defaults and validation.
_SPACING_BOUNDS.update({
    "navBarHeight": (0, 120),
    "navBarPadX": (0, 48),
    "navBarPadY": (0, 32),
    "navButtonHeight": (0, 80),
    "navButtonPadX": (0, 48),
    "navButtonPadY": (0, 32),
    "navButtonSize": (8, 24),
    "navButtonLineHeight": (0, 48),
    "subnavPadX": (0, 48),
    "subnavPadY": (0, 32),
    "subnavButtonMinWidth": (0, 240),
    "emptyPadX": (0, 64),
    "emptyPadY": (0, 64),
    "storagePadX": (0, 64),
    "storagePadY": (0, 64),
    "storageGap": (0, 32),
    "storageGroupGap": (0, 32),
    "storageButtonHeight": (0, 80),
    "storageButtonPadX": (0, 48),
    "storageSelectPadX": (0, 48),
    "storageButtonPadY": (0, 32),
    "storageButtonSize": (8, 24),
    "storageButtonLineHeight": (0, 48),
    "storageIconSize": (0, 48),
    "dockHeight": (0, 120),
    "dockPadX": (0, 48),
    "dockPadY": (0, 32),
    "dockGap": (0, 32),
    "dockLabelInset": (0, 32),
    "dockTabsHeight": (0, 100),
    "dockTabsPadX": (0, 32),
    "dockTabsPadY": (0, 32),
    "dockTabHeight": (0, 100),
    "dockTabPadX": (0, 48),
    "dockTabPadY": (0, 32),
    "dockTabLineHeight": (0, 48),
    "toolbarControlHeight": (0, 80),
    "toolbarSourceMinWidth": (0, 800),
    "toolbarPeriodInset": (0, 48),
    "taskPageCount": (1, 30),
    "overviewPageCount": (1, 20),
    "rankRowCount": (1, 30),
    "taskAutoMinHeight": (0, 300),
})
_SPACING_INTEGER_FIELDS.update({"taskPageCount", "overviewPageCount", "rankRowCount"})
for _scope, _fields in {
    "overview": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","overviewPageCount"],
    "quality": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","rankRowCount"],
    "tasksView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],
    "dnsView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],
    "filesView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight"],
    "terminalView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "terminalMain": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "terminalHosts": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "terminalCommands": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "terminalSettings": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "unifiedArchiveView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],
    "unifiedOnewayView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],
    "unifiedTwowayView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],
    "settings": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingWebdav": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingNetdisk": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingGithub": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingCloudflare": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingMonitor": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingEditor": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingLayout": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingHelp": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "settingAdvanced": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "logsView": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],
    "overviewSync": ["emptyPadX","emptyPadY","overviewPageCount"],
    "overviewDns": ["emptyPadX","emptyPadY","overviewPageCount"],
    "qualityToolbar": ["toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset"],
    "qualityRank": ["rankRowCount"],
    "global": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],
    "preset1": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],
    "preset2": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],
    "preset3": ["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],
}.items():
    _SPACING_SCOPES[_scope] = list(dict.fromkeys(_SPACING_SCOPES[_scope] + _fields))

_SPACING_BOUNDS.update({
    "storagePickerWidth": (260, 1600),
    "storagePickerHeight": (180, 1400),
    "storagePickerRadius": (0, 32),
    "storagePickerRowHeight": (0, 100),
    "storagePickerSearchHeight": (0, 80),
    "storagePickerFooterHeight": (0, 80),
})
for _scope in ("filesView", "global", "preset1", "preset2", "preset3"):
    _SPACING_SCOPES[_scope] = list(dict.fromkeys(_SPACING_SCOPES[_scope] + ["storagePickerWidth","storagePickerHeight","storagePickerRadius","storagePickerRowHeight","storagePickerSearchHeight","storagePickerFooterHeight"]))

_SPACING_BOUNDS.update({"tableRowMode": (0, 1), "tableRowFixedHeight": (0, 180), "tableRowMaxHeight": (0, 180), "tableRowFontSize": (8, 24)})
_SPACING_INTEGER_FIELDS.add("tableRowMode")
for _scope in ["filesView","terminalHosts","terminalCommands","logsView","quality","terminalView","global","preset1","preset2","preset3"]:
    _SPACING_SCOPES[_scope] = list(dict.fromkeys(_SPACING_SCOPES[_scope] + ["tableRowMode","tableRowFixedHeight","tableRowMaxHeight","tableRowFontSize"]))

_EXTRA_LAYOUT_FIELDS = {
    "fileToolPadding": (0,32), "fileToolGap": (0,32), "fileListHeight": (20,100), "fileListFontSize": (8,24), "fileListRadius": (0,24),
    "playerButtonHeight": (20,56), "playerButtonGap": (0,20), "playerMenuWidth": (150,550), "playerMenuRowHeight": (24,80), "playerMenuFontSize": (8,24),
    "terminalFileHeadHeight": (18,72), "terminalFileRowHeight": (20,100), "terminalFileFontSize": (8,24),
}
_SPACING_BOUNDS.update(_EXTRA_LAYOUT_FIELDS)
_FILE_TOOL_FIELDS = ["fileToolPadding","fileToolGap","fileListHeight","fileListFontSize","fileListRadius"]
_SPACING_SCOPES.update({
    "terminalFiles": ["terminalFileHeadHeight","terminalFileRowHeight","terminalFileFontSize"],
    "mediaVideo": ["fileToolPadding","fileToolGap","playerButtonHeight","playerButtonGap","playerMenuWidth","playerMenuRowHeight","playerMenuFontSize"],
    "mediaAudio": list(_FILE_TOOL_FIELDS), "mediaImage": ["fileToolPadding","fileToolGap"],
    "filesTransfer": list(_FILE_TOOL_FIELDS), "filesRecycle": list(_FILE_TOOL_FIELDS), "filesShare": list(_FILE_TOOL_FIELDS),
    "filesFavorites": list(_FILE_TOOL_FIELDS), "filesTools": ["fileToolPadding","fileToolGap"], "overviewDiagnostics": list(_FILE_TOOL_FIELDS),
})
for _scope in ("global","preset1","preset2","preset3"):
    _SPACING_SCOPES[_scope] = list(dict.fromkeys(_SPACING_SCOPES[_scope] + list(_EXTRA_LAYOUT_FIELDS)))

def _valid_spacing_scalar(key, value, active_only=False):
    if not isinstance(key, str):
        return False
    match = re.fullmatch(r"spacing\.(desktop|mobile)\.([A-Za-z0-9]+)\.([A-Za-z0-9]+)", key)
    if not match:
        return False
    _, scope, field = match.groups()
    if active_only and scope.startswith("preset"):
        return False
    if field not in _SPACING_SCOPES.get(scope, ()) or field not in _SPACING_BOUNDS:
        return False
    low, high = _SPACING_BOUNDS[field]
    if value is None:
        return True
    if field in _SPACING_INTEGER_FIELDS:
        return type(value) is int and low <= value <= high
    return (
        type(value) in (int, float) and math.isfinite(value) and low <= value <= high
        and abs(value * 10 - round(value * 10)) < 1e-7
    )


def _valid_spacing_profile_name(value):
    return (
        isinstance(value, str) and 0 < sum(2 if ord(char) > 0xFFFF else 1 for char in value) <= 24
        and value == value.strip()
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)
    )


def valid_spacing_preference(key, value):
    if not isinstance(key, str):
        return False
    if key == "spacing.schemaVersion":
        return value is None or (type(value) is int and value in (2, 3, 4, 5))
    if re.fullmatch(r"spacing\.globalPreset\.[123]", key):
        return value is None or (
            isinstance(value, dict) and len(value) <= 4097
            and ("name" not in value or _valid_spacing_profile_name(value["name"]))
            and sum(k != "name" for k in value) <= 4096
            and all(v is not None and _valid_spacing_scalar(k, v, True)
                    for k, v in value.items() if k != "name")
        )
    page = re.fullmatch(r"spacing\.pagePreset\.(desktop|mobile)\.([A-Za-z0-9]+)\.([123])", key)
    if page:
        device, scope, _ = page.groups()
        if scope not in _SPACING_SCOPES or scope.startswith("preset"):
            return False
        return value is None or (
            isinstance(value, dict) and len(value) <= len(_SPACING_SCOPES[scope]) + 1
            and ("name" not in value or _valid_spacing_profile_name(value["name"]))
            and all(isinstance(f, str) and v is not None
                    and _valid_spacing_scalar(f"spacing.{device}.{scope}.{f}", v, True)
                    for f, v in value.items() if f != "name")
        )
    return _valid_spacing_scalar(key, value)


def validate_display_preferences(values):
    if not isinstance(values, dict) or len(values) > 6000:
        raise ValueError("界面偏好格式无效")
    clean = {}
    for key, value in values.items():
        if key == "pageSize":
            valid = type(value) is int and 1 <= value <= 1000
        elif key in _SYSTEM_CHOICES:
            valid = type(value) in (str, int) and value in _SYSTEM_CHOICES[key]
        elif key in _SYSTEM_BOOL:
            valid = type(value) is bool
        elif key in _SYSTEM_SIZES:
            valid = type(value) is int and 320 <= value <= 2400
        elif key in ("fontSize", "editorFontSize"):
            low, high = (12, 20) if key == "fontSize" else (11, 22)
            valid = type(value) is int and low <= value <= high
        elif isinstance(key, str) and key.startswith("spacing."):
            valid = valid_spacing_preference(key, value)
        elif key in ("terminalPrefs", "terminalFunctions"):
            value = validate_terminal_preferences(key, value)
            valid = True
        elif key == "navFloatPosition":
            valid = isinstance(value, dict) and set(value) == {"x", "y"} and all(_number(v) and abs(v) <= 16000 for v in value.values())
        elif key == "fm.video.settings":
            valid = (isinstance(value, dict) and set(value) == {"mirror","loop","autoNext","ratio","buffer"}
                     and all(type(value[k]) is bool for k in ("mirror","autoNext","buffer"))
                     and value["loop"] in ("none","single","list") and value["ratio"] in ("auto","4:3","16:9")
                     and (value["loop"] != "list" or value["autoNext"]))
        elif isinstance(key,str) and re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.columnWidths",key):
            valid = value is None or (isinstance(value,list) and len(value)==(7 if key.startswith("ssh.") else 6)
                                     and all(type(n) is int and 20<=n<=2400 for n in value))
        elif key == "quality.detailPageSize":
            valid = type(value) is int and 1 <= value <= 1000
        elif isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,180}\.sort", key):
            valid = isinstance(value, dict) and set(value) == {"sort", "asc"} and isinstance(value["sort"], str) and len(value["sort"]) <= 100 and type(value["asc"]) is bool
        elif isinstance(key,str) and re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.view",key):
            valid=isinstance(value,str) and value in ("xl","large","medium","small","list","details","tiles","content")
        elif isinstance(key,str) and re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.pane",key):
            valid=isinstance(value,str) and value in ("none","details","preview")
        elif isinstance(key, str) and re.fullmatch(r"fm\.[A-Za-z0-9._-]{1,180}\.expanded", key):
            valid = type(value) is bool
        elif isinstance(key, str) and _DISPLAY_KEY.fullmatch(key):
            if key.startswith("pageSize."):
                valid = type(value) is int and 1 <= value <= 1000
            elif key.startswith("page."):
                valid = type(value) is int and 1 <= value <= 1000000
            elif key.startswith("textarea."):
                valid = isinstance(value, dict) and set(value) == {"height"} and _number(value["height"]) and 40 <= value["height"] <= 16000
            else:
                valid = type(value) is bool
        else:
            valid = False
        if not valid:
            raise ValueError("界面偏好项目无效")
        clean[key] = value
    return clean


class DisplayPreferencesStore(HelpSettingsStore):
    def _read(self):
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return None
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError("界面偏好文件过大")
        return validate_display_preferences(json.loads(raw))

    def update(self, obj):
        if not isinstance(obj, dict):
            raise ValueError("界面偏好请求无效")
        with self.lock:
            current = self._read()
            action = obj.get("action")
            if action == "initialize":
                if current is not None:
                    return {"settings": current}
                settings = validate_display_preferences(obj.get("settings"))
                # A fresh origin must not prevent a configured legacy origin migrating later.
                if not settings:
                    return {"settings": None}
            elif action == "save":
                changes = validate_display_preferences(obj.get("changes"))
                settings = validate_display_preferences({**(current or {}), **changes})
                settings = {k: v for k, v in settings.items() if not (v is None and (k.startswith("spacing.") or k.endswith(".columnWidths")))}
            elif action == "initialize_extras":
                changes = validate_display_preferences(obj.get("changes"))
                if any(not (k in ("qualityRankSize", "collapseSync", "collapseDns", "quality.detailPageSize", "audioQueue.mode", "fm.actions")
                            or k.startswith(("panel.", "terminal.")) or k.endswith((".sort", ".expanded")) or re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.(?:view|pane)",k)) for k in changes):
                    raise ValueError("扩展界面偏好无效")
                settings = dict(current or {})
                if settings.get("extrasInitialized") or not changes:
                    return {"settings": current}
                for key, value in changes.items():
                    settings.setdefault(key, value)
                settings["extrasInitialized"] = True
            elif action == "initialize_terminal":
                changes = validate_display_preferences(obj.get("changes"))
                if set(changes) - {"terminalPrefs", "terminalFunctions"}:
                    raise ValueError("终端偏好无效")
                settings = dict(current or {})
                for key, value in changes.items():
                    settings.setdefault(key, value)
            elif action == "initialize_media":
                changes = validate_display_preferences(obj.get("changes"))
                if any(k not in ("fm.video.settings","mediaPlaybackMode","imagePlaybackMode") and not re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.columnWidths",k) for k in changes):
                    raise ValueError("文件与媒体偏好无效")
                settings = dict(current or {})
                for key,value in changes.items():
                    if value is not None:settings.setdefault(key,value)
            elif action == "clear_file_columns":
                settings = {k:v for k,v in (current or {}).items() if not re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.columnWidths",k)}
            elif action == "clear_file_views":
                settings = {k:v for k,v in (current or {}).items() if not re.fullmatch(r"(?:fm\.files\.\d+|ssh\.files)\.(?:view|pane)",k)}
            elif action == "clear_pages":
                settings = {k: v for k, v in (current or {}).items() if not k.startswith(("page.", "pageSize."))}
            elif action == "reset":
                settings = {k: v for k, v in (current or {}).items() if k in ("terminalPrefs", "terminalFunctions")}
                if (current or {}).get("extrasInitialized"):
                    settings["extrasInitialized"] = True
            else:
                raise ValueError("未知界面偏好操作")
            self._write(settings)
            return {"settings": settings}


_TERMINAL_FUNCTIONS = {"ratio", "defaultHost", "autoConnect", "shortcut"}
_TERMINAL_CHOICES = {"cursorStyle": ("block", "underline", "bar"),
                     "theme": ("black", "white", "tango", "solarized", "dracula", "nord", "monokai", "custom")}
_TERMINAL_BOUNDS = {"fontSize": (10, 24), "scrollback": (100, 50000),
                    "ratio": (30, 80), "lineHeight": (1, 2),
                    "letterSpacing": (-1, 5), "scrollSensitivity": (1, 20)}


def validate_terminal_preferences(section, values):
    if not isinstance(values, dict) or len(values) > 30:
        raise ValueError("终端偏好格式无效")
    result = {}
    for key, value in values.items():
        if (key in _TERMINAL_FUNCTIONS) != (section == "terminalFunctions"):
            raise ValueError("终端偏好分组无效")
        if key in _TERMINAL_CHOICES:
            valid = isinstance(value, str) and value in _TERMINAL_CHOICES[key]
        elif key in _TERMINAL_BOUNDS:
            low, high = _TERMINAL_BOUNDS[key]
            valid = _number(value) and low <= value <= high
            if key in ("fontSize", "scrollback"):
                valid = valid and type(value) is int
        elif key in ("light", "cursorBlink", "autoConnect", "shortcut"):
            valid = type(value) is bool
        elif key in ("background", "foreground", "cursorColor"):
            valid = isinstance(value, str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))
        elif key == "fontFamily":
            valid = isinstance(value, str) and len(value) <= 160
        elif key == "defaultHost":
            valid = isinstance(value, str) and len(value) <= 128
        else:
            valid = False
        if not valid:
            raise ValueError("终端偏好项目无效")
        result[key] = value
    return result


def validate_window_bundle(windows):
    if not isinstance(windows, dict) or len(windows) > _MAX_ENTRIES:
        raise ValueError("窗口布局格式无效")
    return {_validate_key(key): _validate_value(key, value) for key, value in windows.items()}


def validate_ui_bundle(bundle):
    if not isinstance(bundle, dict) or not bundle or set(bundle) - {"display", "windows", "help"}:
        raise ValueError("界面迁移格式无效")
    result = {}
    if "display" in bundle:
        result["display"] = validate_display_preferences(bundle["display"])
        if set(result["display"]) & {"terminalPrefs", "terminalFunctions"}:
            raise ValueError("终端设置应单独迁移")
    if "windows" in bundle:
        result["windows"] = validate_window_bundle(bundle["windows"])
    if "help" in bundle:
        result["help"] = validate_help_settings(bundle["help"])
    return result
