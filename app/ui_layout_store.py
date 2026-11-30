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
