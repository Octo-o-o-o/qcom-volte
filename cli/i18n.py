"""Community-extensible JSON i18n loader for Qcom VoLTE desktop GUI and CLI tools."""
from __future__ import annotations

import ctypes
import json
import locale
import os
from pathlib import Path
import sys
from typing import Any


class _SafeDict(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def default_pack_dir() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        cand = Path(frozen) / "i18n" / "desktop"
        if cand.is_dir():
            return cand
    return Path(__file__).resolve().parents[1] / "i18n" / "desktop"


def default_config_path() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "OctoLab" / "qcom-volte" / "lang.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg) if xdg else (Path.home() / ".config")
    return root / "qcom-volte" / "lang.json"


def detect_system_locale() -> str:
    if os.name == "nt":
        try:
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            buf = ctypes.create_unicode_buffer(85)
            if ctypes.windll.kernel32.LCIDToLocaleName(lcid, buf, len(buf), 0) > 0 and buf.value:
                return buf.value
        except Exception:
            pass
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return val.split(".", 1)[0]
    try:
        loc, _ = locale.getlocale()
        if loc:
            return loc
    except Exception:
        pass
    return "en"


class I18n:
    def __init__(self, pack_dir: Path | None = None, config_path: Path | None = None) -> None:
        self.pack_dir = Path(pack_dir) if pack_dir else default_pack_dir()
        self.config_path = Path(config_path) if config_path else default_config_path()
        self.packs: dict[str, dict[str, Any]] = {}
        self.ordered_codes: list[str] = []
        self.preference = "auto"
        self.effective = "en"
        self.reload()

    def reload(self) -> None:
        self.packs.clear()
        if self.pack_dir.is_dir():
            for fp in sorted(self.pack_dir.glob("*.json")):
                try:
                    data = json.loads(fp.read_text(encoding="utf-8"))
                except Exception:
                    continue
                meta = data.get("_meta") or {}
                code = str(meta.get("code") or fp.stem).strip().lower()
                if not code:
                    continue
                strings = data.get("strings") or {}
                if isinstance(strings, dict):
                    self.packs[code] = {
                        "code": code,
                        "name": str(meta.get("name") or code),
                        "native_name": str(meta.get("native_name") or meta.get("name") or code),
                        "direction": str(meta.get("direction") or "ltr"),
                        "strings": {str(k): str(v) for k, v in strings.items() if isinstance(v, str)},
                    }
        rest = sorted(c for c in self.packs if c not in ("en", "zh"))
        self.ordered_codes = [c for c in ("en", "zh") if c in self.packs] + rest
        pref = "auto"
        try:
            if self.config_path.is_file():
                saved = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict) and isinstance(saved.get("language"), str):
                    pref = saved["language"].strip() or "auto"
        except Exception:
            pref = "auto"
        self.preference = "auto" if pref == "auto" else self.resolve_tag(pref)
        self._update_effective()

    def resolve_tag(self, raw: str) -> str:
        norm = (raw or "").strip().lower().replace("_", "-")
        if not self.ordered_codes:
            return "en"
        if not norm:
            return "en" if "en" in self.packs else self.ordered_codes[0]
        if norm in self.packs:
            return norm
        if norm.startswith("zh") and "zh" in self.packs:
            return "zh"
        if "-" in norm:
            base = norm.split("-", 1)[0]
            if base in self.packs:
                return base
        return "en" if "en" in self.packs else self.ordered_codes[0]

    def _update_effective(self) -> None:
        if self.preference == "auto":
            self.effective = self.resolve_tag(detect_system_locale())
        else:
            self.effective = self.resolve_tag(self.preference)

    def set_language(self, code: str, persist: bool = True) -> None:
        cleaned = (code or "").strip()
        self.preference = "auto" if not cleaned or cleaned == "auto" else self.resolve_tag(cleaned)
        self._update_effective()
        if persist:
            try:
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                self.config_path.write_text(
                    json.dumps({"language": self.preference}, indent=2) + "\n", encoding="utf-8"
                )
            except Exception:
                pass

    def available_languages(self) -> list[dict[str, str]]:
        auto_label = self.tr("lang_auto")
        if auto_label == "lang_auto" or not auto_label:
            auto_label = "Follow System"
        items = [{"code": "auto", "name": auto_label, "native_name": auto_label}]
        for c in self.ordered_codes:
            p = self.packs[c]
            items.append({"code": c, "name": p["name"], "native_name": p["native_name"]})
        return items

    def tr(self, key: str, *args: Any, **kwargs: Any) -> str:
        val = None
        if self.effective in self.packs:
            val = self.packs[self.effective]["strings"].get(key) or None
        if not val and "en" in self.packs:
            val = self.packs["en"]["strings"].get(key) or None
        if not val:
            val = key
        if args or kwargs:
            try:
                return val.format_map(_SafeDict({str(k): str(v) for k, v in kwargs.items()})) if not args else val.format(*args, **kwargs)
            except Exception:
                return val
        return val
