#!/usr/bin/env python3
"""Validate community-extensible JSON language packs across bb-passport-android11-volte."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

SURFACES = {
    "ims": ROOT / "src" / "android-ims-service" / "assets" / "i18n",
    "manager": ROOT / "src" / "android-volte-manager" / "assets" / "i18n",
    "desktop": ROOT / "i18n" / "desktop",
}


def load_pack(path: Path) -> tuple[dict, dict]:
    raw = path.read_text(encoding="utf-8")
    if raw.startswith("\ufeff"):
        raise AssertionError(f"{path}: UTF-8 BOM is not allowed")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise AssertionError(f"{path}: root must be JSON object")
    meta = data.get("_meta")
    strings = data.get("strings")
    if not isinstance(meta, dict) or not isinstance(strings, dict):
        raise AssertionError(f"{path}: missing _meta or strings object")
    for req in ("code", "name", "native_name", "direction"):
        val = meta.get(req)
        if not isinstance(val, str) or not val.strip():
            raise AssertionError(f"{path}: _meta.{req} must be non-empty string")
    if meta["code"] != path.stem:
        raise AssertionError(f"{path}: _meta.code {meta['code']!r} != filename stem {path.stem!r}")
    if meta["direction"] not in ("ltr", "rtl"):
        raise AssertionError(f"{path}: _meta.direction must be ltr or rtl")
    for k, v in strings.items():
        if not isinstance(k, str) or not k:
            raise AssertionError(f"{path}: invalid key {k!r}")
        if not isinstance(v, str) or not v.strip():
            raise AssertionError(f"{path}: empty value for key {k!r}")
    return meta, strings


def check_surface(name: str, folder: Path) -> tuple[int, dict[str, str]]:
    if not folder.is_dir():
        raise AssertionError(f"missing surface dir: {folder}")
    files = sorted(folder.glob("*.json"))
    packs: dict[str, dict[str, str]] = {}
    for fp in files:
        meta, strings = load_pack(fp)
        packs[meta["code"]] = strings
    for req in ("en", "zh"):
        if req not in packs:
            raise AssertionError(f"{name}: missing required pack {req}.json")

    en = packs["en"]
    en_keys = set(en.keys())
    for code, strings in packs.items():
        if code == "en":
            continue
        keys = set(strings.keys())
        missing = sorted(en_keys - keys)
        extra = sorted(keys - en_keys)
        if missing:
            raise AssertionError(f"{name}/{code}.json missing keys: {missing[:10]}")
        if extra:
            raise AssertionError(f"{name}/{code}.json extra keys: {extra[:10]}")
        for k in en_keys:
            p_en = sorted(set(PLACEHOLDER_RE.findall(en[k])))
            p_loc = sorted(set(PLACEHOLDER_RE.findall(strings[k])))
            if p_en != p_loc:
                raise AssertionError(
                    f"{name}/{code}.json placeholder mismatch for {k}: {p_loc} != {p_en}"
                )
    return len(packs), en


def check_source_references(en_ims: dict[str, str], en_mgr: dict[str, str], en_desk: dict[str, str]) -> None:
    ims_mgr = (ROOT / "src" / "android-ims-service" / "src" / "org" / "octolab" / "qcom32ims" / "VolteNotificationManager.java").read_text(encoding="utf-8")
    ims_logic = (ROOT / "src" / "android-ims-service" / "src" / "org" / "octolab" / "qcom32ims" / "VolteStatusNotificationLogic.java").read_text(encoding="utf-8")
    if CJK_RE.search(ims_mgr):
        raise AssertionError("VolteNotificationManager.java still contains hardcoded CJK")
    for m in re.finditer(r'tr(?:Fmt)?\(\s*"([^"]+)"', ims_mgr + "\n" + ims_logic):
        key = m.group(1)
        if key not in en_ims:
            raise AssertionError(f"IMS Java references missing key {key!r}")

    mgr_act = (ROOT / "src" / "android-volte-manager" / "src" / "org" / "octolab" / "qcom32volte" / "MainActivity.java").read_text(encoding="utf-8")
    mgr_logic = (ROOT / "src" / "android-volte-manager" / "src" / "org" / "octolab" / "qcom32volte" / "VolteManagerLogic.java").read_text(encoding="utf-8")
    if CJK_RE.search(mgr_act):
        raise AssertionError("MainActivity.java still contains hardcoded CJK")
    for m in re.finditer(r'tr(?:Fmt)?\(\s*"([^"]+)"', mgr_act + "\n" + mgr_logic):
        key = m.group(1)
        if key not in en_mgr:
            raise AssertionError(f"Manager Java references missing key {key!r}")

    gui_src = (ROOT / "cli" / "gui.py").read_text(encoding="utf-8")
    for idx, line in enumerate(gui_src.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if CJK_RE.search(line):
            raise AssertionError(f"cli/gui.py:{idx} contains hardcoded CJK")
    for m in re.finditer(r'self\._t\(\s*"([^"]+)"', gui_src):
        key = m.group(1)
        if key not in en_desk:
            raise AssertionError(f"cli/gui.py references missing desktop key {key!r}")


def check_desktop_vi_dropin() -> None:
    sys.path.insert(0, str(ROOT / "cli"))
    import i18n as desktop_i18n  # type: ignore

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        pack_dir = tmp_path / "packs"
        shutil.copytree(SURFACES["desktop"], pack_dir)
        vi_payload = {
            "_meta": {
                "code": "vi",
                "name": "Vietnamese",
                "native_name": "Ti\u1ebfng Vi\u1ec7t",
                "direction": "ltr",
            },
            "strings": {
                "title": "Qcom VoLTE · Cong cu 4G VoLTE cho Qualcomm v{version}",
            },
        }
        (pack_dir / "vi.json").write_text(json.dumps(vi_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        engine = desktop_i18n.I18n(pack_dir=pack_dir, config_path=tmp_path / "lang.json")
        if engine.ordered_codes != ["en", "zh", "vi"]:
            raise AssertionError(f"unexpected ordered_codes: {engine.ordered_codes}")
        engine.set_language("vi", persist=False)
        if engine.tr("title", version="2.1.0") != "Qcom VoLTE · Cong cu 4G VoLTE cho Qualcomm v2.1.0":
            raise AssertionError("vi.json override did not apply")
        en_raw = json.loads((SURFACES["desktop"] / "en.json").read_text(encoding="utf-8"))
        if engine.tr("refresh_devs") != en_raw["strings"]["refresh_devs"]:
            raise AssertionError("missing vi key did not fall back to en")


def main() -> int:
    counts = {}
    en_maps = {}
    for name, folder in SURFACES.items():
        cnt, en_map = check_surface(name, folder)
        counts[name] = cnt
        en_maps[name] = en_map
    check_source_references(en_maps["ims"], en_maps["manager"], en_maps["desktop"])
    check_desktop_vi_dropin()
    print(
        "OK: qcom-volte i18n validated ("
        + ", ".join(f"{k}={v} packs/{len(en_maps[k])} keys" for k, v in counts.items())
        + ")"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
