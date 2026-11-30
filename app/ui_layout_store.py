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

    def _write_unlocked(self, windows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self.path.parent, mode="w", encoding="utf-8", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump({"windows": windows}, stream, ensure_ascii=False, separators=(",", ":"))
        try:
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def read(self):
        with self.lock:
            return {"windows": self._read_unlocked()}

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
            self._write_unlocked(windows)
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
    "pageSize": (5, 10, 20, 50, 100),
    "refreshSeconds": (3, 5, 10, 15, 30, 60),
    "unifiedRefreshSeconds": (3, 5, 10, 15, 30, 60),
    "startView": ("overview", "tasksView", "dnsView", "filesView", "terminalView",
                  "unifiedArchiveView", "unifiedOnewayView", "unifiedTwowayView", "settings", "logsView"),
    "theme": ("light", "dark"),
    "palette": ("aurora", "lavender", "mint", "peach", "classic"),
}
_SYSTEM_BOOL = {"rememberWindows", "rememberTextarea", "rememberPage", "rememberView",
                "editorWrap", "editorLineNumbers", "navPinned"}
_SYSTEM_SIZES = {group + axis for group in ("large", "output", "workspace", "medium", "normal", "file")
                 for axis in ("Width", "Height")}
_DISPLAY_KEY = re.compile(r"^(?:pageSize|page|textarea|systemPrefs\.fold|panel\.tasks|panel\.settings)\.[A-Za-z0-9._-]{1,180}$")


def validate_display_preferences(values):
    if not isinstance(values, dict) or len(values) > 1000:
        raise ValueError("界面偏好格式无效")
    clean = {}
    for key, value in values.items():
        if key in _SYSTEM_CHOICES:
            valid = type(value) in (str, int) and value in _SYSTEM_CHOICES[key]
        elif key in _SYSTEM_BOOL:
            valid = type(value) is bool
        elif key in _SYSTEM_SIZES:
            valid = type(value) is int and 320 <= value <= 2400
        elif key in ("fontSize", "editorFontSize"):
            low, high = (12, 20) if key == "fontSize" else (11, 22)
            valid = type(value) is int and low <= value <= high
        elif key == "navFloatPosition":
            valid = isinstance(value, dict) and set(value) == {"x", "y"} and all(_number(v) and abs(v) <= 16000 for v in value.values())
        elif isinstance(key, str) and _DISPLAY_KEY.fullmatch(key):
            if key.startswith("pageSize."):
                valid = type(value) is int and value in _SYSTEM_CHOICES["pageSize"]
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
        if len(raw) > _HELP_MAX:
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
            elif action == "clear_pages":
                settings = {k: v for k, v in (current or {}).items() if not k.startswith(("page.", "pageSize."))}
            elif action == "reset":
                settings = {}
            else:
                raise ValueError("未知界面偏好操作")
            self._write(settings)
            return {"settings": settings}
