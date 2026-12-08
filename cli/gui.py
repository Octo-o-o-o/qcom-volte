#!/usr/bin/env python3
"""OctoLab Desktop Activator & Health Inspector GUI for the Qcom VoLTE & IMS Stack.

Runs identically:
  - From source (`python cli/gui.py` or `Start-GUI.cmd`)
  - From portable ZIP (`python3 cli/gui.py`)
  - From standalone Windows x64 EXE (`qcom-volte-2.0.6-r1-windows-x64.exe`, with bundled Python/Tk/ADB/Multi-ABI Payloads)

Supports:
  - `--self-test <report.json>` for automated offline build & packaging verification without touching any connected phone
  - `--cli <volte_ctl args...>` to invoke bundled CLI operations (`status`, `deploy`, `upgrade-apk`, `restore-rom-ims`, `install-manager`, `rollback`) directly from the standalone EXE
  - `--live-gui-check <report.json>` to exercise the live Tkinter GUI + ADB worker thread against a connected device
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import webbrowser

# Ensure sibling imports work whether invoked as `python cli/gui.py` or frozen PyInstaller EXE
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import device_readiness  # noqa: E402
import i18n as i18n_mod  # noqa: E402
import volte_ctl  # noqa: E402

APP_VERSION = "2.0.6-r1"
TARGET_IMS_SHORT = volte_ctl.format_short_ims_version(volte_ctl.EXPECTED_VERSION) or "2.16"
WEBSITE_URL = "https://qcom-volte.octoooo.com/"
SISTER_URL = "https://bb10-volte.octoooo.com/"
GITHUB_URL = "https://github.com/Octo-o-o-o/qcom-volte"
COMMERCIAL_EMAIL = "octoooo@octoooo.com"

PALETTE = {
    "canvas": "#f4f5f0",
    "surface": "#fcfcf8",
    "paper": "#fffdf7",
    "text": "#202923",
    "muted": "#657068",
    "line": "#d7ddd4",
    "accent": "#2e654d",
    "accent_hover": "#204c39",
    "accent_soft": "#e4ebe1",
    "on_accent": "#ffffff",
    "danger": "#984b3e",
    "warn": "#7b5510",
    "ok": "#176a42",
}


def enable_windows_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def locate_asset(rel_name: str) -> Path | None:
    for root in filter(None, [volte_ctl.FROZEN_ROOT, volte_ctl.REPO_ROOT]):
        cand = root / "assets" / rel_name
        if cand.is_file():
            return cand
    return None


def verify_embedded_payloads() -> dict[str, object]:
    """Verify presence and SHA-256 integrity of bundled release payloads."""
    manifest_path = None
    for sub in ("payloads/release-manifest.json", "build/release/release-manifest.json"):
        cand = volte_ctl.REPO_ROOT / sub
        if cand.is_file():
            manifest_path = cand
            break
    if manifest_path is None:
        raise FileNotFoundError("Missing release-manifest.json in payloads/ or build/release/")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifacts = manifest.get("artifacts", {})
    checked: dict[str, str] = {}
    for name in (
        "pp_regconfig_provision_v6",
        "libimsa_probe.so",
        "venice_efs_provision_arm64",
        "venice_diag_inspect_arm64",
        "venice_qmi_ctl_arm64",
        "libimsa_probe_arm64.so",
        "Qcom32VolteIms.apk",
        "Qcom32VolteManager.apk",
    ):
        art_path = volte_ctl.resolve_artifact(None, name)
        actual_sha = hashlib.sha256(art_path.read_bytes()).hexdigest()
        expected_sha = artifacts.get(name, {}).get("sha256")
        if expected_sha and actual_sha != expected_sha:
            raise RuntimeError(f"SHA-256 mismatch for {name}: expected {expected_sha}, got {actual_sha}")
        checked[name] = actual_sha
    profiles = volte_ctl.load_device_profiles()
    if not profiles:
        raise RuntimeError("Missing device profiles under devices/*/profile.json")
    pack_dir = i18n_mod.default_pack_dir()
    for req in ("en.json", "zh.json"):
        if not (pack_dir / req).is_file():
            raise FileNotFoundError(f"Missing desktop i18n pack: {pack_dir / req}")
    return {
        "manifest": str(manifest_path),
        "adb_path": volte_ctl.resolve_adb(None),
        "backup_root": str(volte_ctl.persistent_backup_root()),
        "verified_profiles": [p.get("profile_id") for p in profiles],
        "verified_artifacts": checked,
        "desktop_i18n": [p.name for p in sorted(pack_dir.glob("*.json"))],
    }


def is_experimental_confirmation_valid(typed: str) -> bool:
    return (typed or "").strip() == volte_ctl.EXPERIMENTAL_CONFIRMATION


class PassportVolteApp:
    def __init__(self, root: tk.Tk, auto_refresh_devices: bool = True, headless: bool = False):
        self.root = root
        self.headless = headless
        self.i18n = i18n_mod.I18n()
        self.busy = False
        self.device_write_route = "unknown"
        self.device_codename = ""
        self.device_profile_id = ""
        self.device_build_tags = ""
        self.rom_bundled_ims = False
        self.rom_official_system = False
        self.rom_bundled_ims_disabled = False
        self.rom_bundled_ims_active_pkgs: list[str] = []
        self.rom_bundled_ims_disabled_pkgs: list[str] = []
        self.installed_ims_ver = ""
        self.last_volte_healthy: bool | None = None
        self.last_result: dict[str, object] | None = None
        self.last_error: str | None = None
        self._last_deploy_opts: dict[str, object] | None = None
        self.msg_queue: queue.Queue[tuple[str, object]] = queue.Queue()

        self.root.configure(bg=PALETTE["canvas"])
        self.root.geometry("980x740")
        self.root.minsize(860, 640)

        ico_path = locate_asset("app.ico")
        png_path = locate_asset("icon-96.png") or locate_asset("icon.png")
        if os.name == "nt" and ico_path is not None:
            try:
                self.root.iconbitmap(default=str(ico_path))
            except Exception:
                pass
        self._icon_img = None
        if png_path is not None:
            try:
                self._icon_img = tk.PhotoImage(file=str(png_path))
                self.root.iconphoto(True, self._icon_img)
            except Exception:
                pass

        self._build_ui()
        self.apply_language()
        self._set_busy(False)
        if auto_refresh_devices:
            self.refresh_devices_silent()
        self.root.after(50, self._poll_queue)

    @property
    def lang(self) -> str:
        return self.i18n.effective

    def _t(self, key: str, *args: object, **kwargs: object) -> str:
        if "version" not in kwargs:
            kwargs["version"] = APP_VERSION
        if "target" not in kwargs:
            kwargs["target"] = TARGET_IMS_SHORT
        return self.i18n.tr(key, *args, **kwargs)

    def _build_ui(self) -> None:
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        mono_family = "Consolas" if os.name == "nt" else "Monospace"

        # Header
        hdr = tk.Frame(self.root, bg=PALETTE["canvas"], padx=24, pady=18)
        hdr.pack(fill=tk.X)

        hdr_top = tk.Frame(hdr, bg=PALETTE["canvas"])
        hdr_top.pack(fill=tk.X)

        self.lbl_eyebrow = tk.Label(
            hdr_top, text="", bg=PALETTE["canvas"], fg=PALETTE["accent"], font=(mono_family, 9, "bold")
        )
        self.lbl_eyebrow.pack(side=tk.LEFT)

        nav_bar = tk.Frame(hdr_top, bg=PALETTE["canvas"])
        nav_bar.pack(side=tk.RIGHT)

        self._lang_options: list[dict[str, str]] = self.i18n.available_languages()
        self.lang_var = tk.StringVar(value="")
        self.cmb_lang = ttk.Combobox(
            nav_bar,
            textvariable=self.lang_var,
            state="readonly",
            width=18,
            font=(font_family, 9),
        )
        self.cmb_lang.bind("<<ComboboxSelected>>", self._on_lang_selected)
        self.cmb_lang.pack(side=tk.RIGHT, padx=(6, 0))

        self.btn_git = tk.Button(
            nav_bar, command=lambda: webbrowser.open(GITHUB_URL), relief=tk.FLAT, bg=PALETTE["surface"],
            fg=PALETTE["text"], padx=10, pady=3, cursor="hand2", font=(font_family, 9)
        )
        self.btn_git.pack(side=tk.RIGHT, padx=4)

        self.btn_bb10 = tk.Button(
            nav_bar, command=lambda: webbrowser.open(SISTER_URL), relief=tk.FLAT, bg=PALETTE["surface"],
            fg=PALETTE["text"], padx=10, pady=3, cursor="hand2", font=(font_family, 9)
        )
        self.btn_bb10.pack(side=tk.RIGHT, padx=4)

        self.btn_web = tk.Button(
            nav_bar, command=lambda: webbrowser.open(WEBSITE_URL), relief=tk.FLAT, bg=PALETTE["surface"],
            fg=PALETTE["accent"], padx=10, pady=3, cursor="hand2", font=(font_family, 9, "bold")
        )
        self.btn_web.pack(side=tk.RIGHT, padx=4)

        self.lbl_headline = tk.Label(
            hdr, text="", bg=PALETTE["canvas"], fg=PALETTE["text"], font=(font_family, 18, "bold"), anchor="w"
        )
        self.lbl_headline.pack(fill=tk.X, pady=(8, 4))

        self.lbl_subhead = tk.Label(
            hdr, text="", bg=PALETTE["canvas"], fg=PALETTE["muted"], font=(font_family, 10), anchor="w", justify=tk.LEFT
        )
        self.lbl_subhead.pack(fill=tk.X)

        sep = tk.Frame(self.root, bg=PALETTE["line"], height=1)
        sep.pack(fill=tk.X, padx=24)

        # Device & Status Row
        mid = tk.Frame(self.root, bg=PALETTE["canvas"], padx=24, pady=14)
        mid.pack(fill=tk.X)

        dev_card = tk.Frame(mid, bg=PALETTE["surface"], highlightbackground=PALETTE["line"], highlightthickness=1, padx=14, pady=12)
        dev_card.pack(fill=tk.X, pady=(0, 10))

        self.lbl_serial = tk.Label(dev_card, text="", bg=PALETTE["surface"], fg=PALETTE["text"], font=(font_family, 10, "bold"))
        self.lbl_serial.pack(side=tk.LEFT)

        self.serial_var = tk.StringVar(value="")
        self.cmb_serial = ttk.Combobox(dev_card, textvariable=self.serial_var, width=32, state="normal")
        self.cmb_serial.pack(side=tk.LEFT, padx=10)
        self.serial_var.trace_add("write", lambda *_: self._inspect_selected_identity())

        self.btn_refresh = tk.Button(
            dev_card, command=self.refresh_devices_silent, relief=tk.SOLID, bd=1,
            bg=PALETTE["canvas"], fg=PALETTE["text"], padx=12, pady=3, cursor="hand2", font=(font_family, 9)
        )
        self.btn_refresh.pack(side=tk.LEFT)

        self.lbl_status_banner = tk.Label(
            dev_card, text="", bg=PALETTE["accent_soft"], fg=PALETTE["accent"],
            padx=12, pady=5, font=(font_family, 9, "bold"), anchor="w", justify=tk.LEFT, wraplength=420
        )
        self.lbl_status_banner.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(16, 0))

        # Action Buttons Grid
        act_card = tk.Frame(mid, bg=PALETTE["surface"], highlightbackground=PALETTE["line"], highlightthickness=1, padx=14, pady=12)
        act_card.pack(fill=tk.X)

        self.lbl_actions = tk.Label(
            act_card, text="", bg=PALETTE["surface"], fg=PALETTE["muted"], font=(font_family, 9, "bold"), anchor="w"
        )
        self.lbl_actions.pack(fill=tk.X, pady=(0, 8))

        row1 = tk.Frame(act_card, bg=PALETTE["surface"])
        row1.pack(fill=tk.X, pady=(0, 8))

        self.btn_status = tk.Button(
            row1, command=self.on_status, relief=tk.FLAT, bg=PALETTE["accent_soft"], fg=PALETTE["accent"],
            padx=16, pady=9, cursor="hand2", font=(font_family, 10, "bold")
        )
        self.btn_status.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_deploy = tk.Button(
            row1, command=self.on_deploy, relief=tk.FLAT, bg=PALETTE["accent"], fg=PALETTE["on_accent"],
            activebackground=PALETTE["accent_hover"], activeforeground=PALETTE["on_accent"],
            padx=18, pady=9, cursor="hand2", font=(font_family, 10, "bold")
        )
        self.btn_deploy.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_upgrade = tk.Button(
            row1, command=self.on_upgrade_apk, relief=tk.SOLID, bd=1, bg=PALETTE["canvas"], fg=PALETTE["text"],
            padx=12, pady=8, cursor="hand2", font=(font_family, 9)
        )
        self.btn_upgrade.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_readiness = tk.Button(
            row1, command=self.on_open_readiness_panel, relief=tk.FLAT, bg=PALETTE["accent_soft"], fg=PALETTE["accent"],
            padx=12, pady=8, cursor="hand2", font=(font_family, 9, "bold")
        )
        self.btn_readiness.pack(side=tk.LEFT, padx=(0, 4))

        row2 = tk.Frame(act_card, bg=PALETTE["surface"])
        row2.pack(fill=tk.X)

        self.btn_manager = tk.Button(
            row2, command=self.on_install_manager, relief=tk.SOLID, bd=1, bg=PALETTE["canvas"], fg=PALETTE["text"],
            padx=14, pady=7, cursor="hand2", font=(font_family, 9)
        )
        self.btn_manager.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_rollback = tk.Button(
            row2, command=self.on_rollback, relief=tk.FLAT, bg="#fceaea", fg=PALETTE["danger"],
            padx=14, pady=7, cursor="hand2", font=(font_family, 9, "bold")
        )
        self.btn_rollback.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_notices = tk.Button(
            row2, command=self.on_show_notices, relief=tk.SOLID, bd=1, bg=PALETTE["canvas"], fg=PALETTE["muted"],
            padx=12, pady=7, cursor="hand2", font=(font_family, 9)
        )
        self.btn_notices.pack(side=tk.RIGHT)

        self.btn_export = tk.Button(
            row2, command=self.on_export_report, relief=tk.SOLID, bd=1, bg=PALETTE["canvas"], fg=PALETTE["text"],
            padx=12, pady=7, cursor="hand2", font=(font_family, 9)
        )
        self.btn_export.pack(side=tk.RIGHT, padx=(0, 8))

        # Log Panel
        log_wrap = tk.Frame(self.root, bg=PALETTE["canvas"], padx=24, pady=4)
        log_wrap.pack(fill=tk.BOTH, expand=True, pady=(0, 18))

        self.lbl_log = tk.Label(
            log_wrap, text="", bg=PALETTE["canvas"], fg=PALETTE["muted"], font=(font_family, 9, "bold"), anchor="w"
        )
        self.lbl_log.pack(fill=tk.X, pady=(0, 6))

        self.txt_log = scrolledtext.ScrolledText(
            log_wrap, bg=PALETTE["paper"], fg=PALETTE["text"], insertbackground=PALETTE["text"],
            relief=tk.SOLID, bd=1, font=(mono_family, 9), wrap=tk.WORD
        )
        self.txt_log.pack(fill=tk.BOTH, expand=True)
        self._append_log(
            f"[Qcom VoLTE v{APP_VERSION}] Inspection log directory (not a restorable backup): {volte_ctl.persistent_backup_root()}"
        )

    def _refresh_lang_combo(self) -> None:
        self._lang_options = self.i18n.available_languages()
        labels = [
            o["native_name"] if o["code"] == "auto" else f"{o['native_name']} ({o['code']})"
            for o in self._lang_options
        ]
        self.cmb_lang.configure(values=labels)
        pref = self.i18n.preference
        idx = 0
        for i, o in enumerate(self._lang_options):
            if o["code"] == pref:
                idx = i
                break
        if labels:
            self.lang_var.set(labels[idx])

    def _on_lang_selected(self, _event: object = None) -> None:
        idx = self.cmb_lang.current()
        if 0 <= idx < len(self._lang_options):
            self.set_language(self._lang_options[idx]["code"], persist=True)

    def set_language(self, code: str, persist: bool = True) -> None:
        self.i18n.set_language(code, persist=persist)
        self.apply_language()

    def toggle_language(self) -> None:
        codes = self.i18n.ordered_codes or ["en", "zh"]
        cur = self.i18n.effective
        nxt = codes[(codes.index(cur) + 1) % len(codes)] if cur in codes else codes[0]
        self.set_language(nxt, persist=False)

    def _current_ver_label(self) -> str:
        if self.installed_ims_ver:
            return f"v{self.installed_ims_ver}"
        return self._t("ver_builtin")

    def _ims_summary_text(self) -> str:
        ver_suffix = f" · v{self.installed_ims_ver}" if self.installed_ims_ver else ""
        if self.rom_official_system and not self.rom_bundled_ims:
            return self._t("ims_summary_native") + ver_suffix
        pkgs_txt = ", ".join(self.rom_bundled_ims_active_pkgs or list(volte_ctl.ROM_BUNDLED_IMS_PKGS))
        return pkgs_txt + ver_suffix

    def _update_action_button_labels(self) -> None:
        self.btn_status.configure(text=self._t("btn_status"))
        self.btn_deploy.configure(
            text=self._t("btn_deploy_rom_bundled")
            if (self.rom_bundled_ims or self.rom_official_system)
            else self._t("btn_deploy")
        )
        if self.rom_bundled_ims:
            upg_text = self._t("btn_upgrade_rom_bundled")
        elif self.rom_bundled_ims_disabled:
            upg_text = self._t("btn_upgrade_rom_replaced")
        else:
            upg_text = self._t("btn_upgrade")
        self.btn_upgrade.configure(text=upg_text)
        self.btn_readiness.configure(text=self._t("btn_readiness"))
        self.btn_manager.configure(text=self._t("btn_manager"))
        self.btn_rollback.configure(text=self._t("btn_rollback"))
        self.btn_export.configure(text=self._t("btn_export"))
        self.btn_notices.configure(text=self._t("btn_notices"))

    def _refresh_status_banner(self) -> None:
        if self.busy:
            self.lbl_status_banner.configure(text=self._t("busy_msg"), bg="#fff3cf", fg=PALETTE["warn"])
            return
        res = self.last_result if isinstance(self.last_result, dict) else None
        eff = res.get("status_after") if (res and isinstance(res.get("status_after"), dict)) else res
        if eff and eff.get("radio_unavailable") is True:
            prefix = (
                volte_ctl.EXPERIMENTAL_BANNER + "\n"
                if self.device_write_route == "experimental"
                else ""
            )
            self.lbl_status_banner.configure(
                text=prefix + self._t("state_radio_unavailable"), bg="#fceaea", fg=PALETTE["danger"]
            )
            return
        if self.device_write_route == "experimental":
            dev_tag = f" ({self.device_codename})" if self.device_codename else ""
            if self.last_volte_healthy is True:
                txt = self._t("state_exp_healthy_prefix", dev_tag=dev_tag) + self._t("state_healthy")
                self.lbl_status_banner.configure(text=txt, bg="#e4f5eb", fg=PALETTE["ok"])
            else:
                txt = self._t("state_exp_unverified", dev_tag=dev_tag)
                self.lbl_status_banner.configure(text=txt, bg="#fff3cf", fg=PALETTE["warn"])
            return
        ver_lbl = self._current_ver_label()
        if self.rom_official_system and not self.rom_bundled_ims:
            if self.last_volte_healthy is True:
                self.lbl_status_banner.configure(
                    text=self._t("state_rom_official_healthy").format(ver=ver_lbl), bg="#e4f5eb", fg=PALETTE["ok"]
                )
            else:
                self.lbl_status_banner.configure(
                    text=self._t("state_rom_official").format(ver=ver_lbl), bg=PALETTE["accent_soft"], fg=PALETTE["accent"]
                )
            return
        if self.rom_bundled_ims:
            if self.last_volte_healthy is True:
                if self.installed_ims_ver and self.installed_ims_ver == TARGET_IMS_SHORT:
                    txt = self._t("state_rom_bundled_current").format(ver=ver_lbl)
                else:
                    txt = self._t("state_rom_bundled_healthy").format(ver=ver_lbl, target=TARGET_IMS_SHORT)
                self.lbl_status_banner.configure(text=txt, bg="#e4f5eb", fg=PALETTE["ok"])
            else:
                self.lbl_status_banner.configure(
                    text=self._t("state_rom_bundled").format(ver=ver_lbl, target=TARGET_IMS_SHORT),
                    bg=PALETTE["accent_soft"],
                    fg=PALETTE["accent"],
                )
            return
        if self.rom_bundled_ims_disabled:
            if self.last_volte_healthy is False:
                self.lbl_status_banner.configure(text=self._t("state_unhealthy"), bg="#fff3cf", fg=PALETTE["warn"])
            else:
                self.lbl_status_banner.configure(
                    text=self._t("state_rom_replaced").format(target=TARGET_IMS_SHORT),
                    bg="#e4f5eb",
                    fg=PALETTE["ok"],
                )
            return
        if self.last_volte_healthy is True:
            self.lbl_status_banner.configure(text=self._t("state_healthy"), bg="#e4f5eb", fg=PALETTE["ok"])
        elif self.last_volte_healthy is False:
            self.lbl_status_banner.configure(text=self._t("state_unhealthy"), bg="#fff3cf", fg=PALETTE["warn"])
        elif res is not None:
            self.lbl_status_banner.configure(text="OK", bg="#e4f5eb", fg=PALETTE["ok"])
        else:
            self.lbl_status_banner.configure(text=self._t("state_idle"), bg=PALETTE["accent_soft"], fg=PALETTE["accent"])

    def apply_language(self) -> None:
        self.root.title(self._t("title"))
        self.lbl_eyebrow.configure(text=self._t("eyebrow"))
        self.lbl_headline.configure(text=self._t("headline"))
        self.lbl_subhead.configure(text=self._t("subhead"))
        self._refresh_lang_combo()
        self.btn_web.configure(text=self._t("web_btn"))
        self.btn_bb10.configure(text=self._t("bb10_btn"))
        self.btn_git.configure(text=self._t("github_btn"))
        self.lbl_serial.configure(text=self._t("serial_lbl"))
        self.btn_refresh.configure(text=self._t("refresh_devs"))
        self.lbl_actions.configure(text=self._t("actions_box"))
        self._update_action_button_labels()
        self.lbl_log.configure(text=self._t("log_box"))
        self._refresh_status_banner()

    def _selected_serial(self) -> str | None:
        raw = self.serial_var.get().strip()
        if not raw:
            return None
        return raw.split()[0]

    def refresh_devices_silent(self) -> None:
        try:
            adb = volte_ctl.AdbClient(volte_ctl.resolve_adb(None))
            devs = adb.list_devices()
            items = [f"{serial} ({state})" for serial, state in devs]
            self.cmb_serial["values"] = items
            if items and not self.serial_var.get().strip():
                self.serial_var.set(items[0])
            else:
                self._inspect_selected_identity()
        except Exception as exc:
            self._append_log(f"[ADB] {exc}")

    def _set_busy(self, flag: bool) -> None:
        self.busy = flag
        state = tk.DISABLED if flag else tk.NORMAL
        for btn in (self.btn_status, self.btn_deploy, self.btn_upgrade, self.btn_readiness, self.btn_manager, self.btn_rollback):
            btn.configure(state=state)
        if not flag:
            writable = self.device_write_route in ("verified", "experimental")
            can_rollback = self.device_write_route != "other"
            self._update_action_button_labels()
            self.btn_deploy.configure(state=tk.NORMAL if writable else tk.DISABLED)
            self.btn_upgrade.configure(state=tk.NORMAL if writable else tk.DISABLED)
            self.btn_manager.configure(state=tk.NORMAL if writable else tk.DISABLED)
            self.btn_rollback.configure(state=tk.NORMAL if can_rollback else tk.DISABLED)
        if flag:
            self.lbl_status_banner.configure(text=self._t("busy_msg"), bg="#fff3cf", fg=PALETTE["warn"])

    def _inspect_selected_identity(self) -> None:
        serial = self._selected_serial()
        self.device_write_route = "unknown"
        self.device_codename = ""
        self.device_profile_id = ""
        self.device_build_tags = ""
        self.rom_bundled_ims = False
        self.rom_official_system = False
        self.rom_bundled_ims_disabled = False
        self.rom_bundled_ims_active_pkgs = []
        self.rom_bundled_ims_disabled_pkgs = []
        self.installed_ims_ver = ""
        self.last_volte_healthy = None
        if not self.busy:
            self._set_busy(False)
            self._refresh_status_banner()
        if not serial:
            return

        def inspect() -> None:
            try:
                adb = volte_ctl.AdbClient(volte_ctl.resolve_adb(None), serial)
                device = adb.shell("getprop ro.product.device").strip()
                model = adb.shell("getprop ro.product.model").strip()
                sdk = adb.shell("getprop ro.build.version.sdk").strip()
                build_tags = adb.shell("getprop ro.build.tags", check=False).strip()
                sdk_int = int(sdk) if sdk.isdigit() else 0
                verified_prof = volte_ctl.match_verified_profile(device, model, sdk_int)
                exp_prof = None if verified_prof else volte_ctl.match_device_profile(device, model, sdk_int, experimental=True)
                route = "verified" if verified_prof else ("experimental" if exp_prof else "other")
                profile_id = str((verified_prof or exp_prof or {}).get("profile_id") or "")
                rom_state = volte_ctl.detect_rom_bundled_ims_state(adb)
                ims_state = volte_ctl.detect_ims_installation_state(adb, rom_state)
                self.msg_queue.put(("identity", (serial, route, rom_state, ims_state, build_tags, device, sdk_int, profile_id)))
            except Exception:
                self.msg_queue.put(
                    (
                        "identity",
                        (serial, "unknown", {"installed": [], "active": [], "disabled": []}, {}, "", "", 0, ""),
                    )
                )

        threading.Thread(target=inspect, daemon=True).start()

    def _append_log(self, line: str) -> None:
        stamp = dt.datetime.now().strftime("%H:%M:%S")
        clean = volte_ctl.sanitize_text(line)
        self.txt_log.insert(tk.END, f"[{stamp}] {clean}\n")
        self.txt_log.see(tk.END)

    def _apply_identity_dict(self, res_ident: dict[str, object]) -> None:
        if "device" in res_ident:
            self.device_codename = str(res_ident.get("device") or "")
        if "matched_profile" in res_ident:
            self.device_profile_id = str(res_ident.get("matched_profile") or "")
        if "verified_efs_profile" in res_ident or "experimental_unverified_edition" in res_ident:
            if res_ident.get("verified_efs_profile") is True:
                self.device_write_route = "verified"
            elif res_ident.get("experimental_unverified_edition") is True:
                self.device_write_route = "experimental"
            else:
                self.device_write_route = "other"
        raw_act = res_ident.get("rom_bundled_ims_packages")
        raw_dis = res_ident.get("rom_bundled_ims_disabled_packages")
        self.rom_bundled_ims_active_pkgs = [str(p) for p in raw_act] if isinstance(raw_act, list) else []
        self.rom_bundled_ims_disabled_pkgs = [str(p) for p in raw_dis] if isinstance(raw_dis, list) else []
        self.rom_bundled_ims = bool(self.rom_bundled_ims_active_pkgs)
        self.rom_official_system = bool(res_ident.get("official_ims_system_preinstalled"))
        self.rom_bundled_ims_disabled = bool(self.rom_bundled_ims_disabled_pkgs) and not self.rom_bundled_ims
        raw_ver = (
            res_ident.get("rom_bundled_ims_version")
            if self.rom_bundled_ims
            else res_ident.get("official_ims_version")
        )
        self.installed_ims_ver = volte_ctl.format_short_ims_version(str(raw_ver or ""))
        if res_ident.get("build_tags"):
            self.device_build_tags = str(res_ident["build_tags"])

    def _poll_queue(self) -> None:
        while True:
            try:
                kind, payload = self.msg_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self._append_log(str(payload))
            elif kind == "identity":
                serial, route, rom_state, ims_state, build_tags, device, sdk_int, profile_id = payload
                if serial == self._selected_serial():
                    self.device_write_route = route
                    self.device_codename = str(device or "")
                    self.device_profile_id = str(profile_id or "")
                    self.device_build_tags = str(build_tags or "")
                    active_pkgs = list(rom_state.get("active", [])) if isinstance(rom_state, dict) else []
                    disabled_pkgs = list(rom_state.get("disabled", [])) if isinstance(rom_state, dict) else []
                    ims_dict = ims_state if isinstance(ims_state, dict) else {}
                    self.rom_bundled_ims_active_pkgs = active_pkgs
                    self.rom_bundled_ims_disabled_pkgs = disabled_pkgs
                    self.rom_bundled_ims = bool(active_pkgs)
                    self.rom_official_system = bool(ims_dict.get("official_ims_system_preinstalled"))
                    self.rom_bundled_ims_disabled = bool(disabled_pkgs) and not self.rom_bundled_ims
                    raw_ver = (
                        ims_dict.get("rom_bundled_ims_version")
                        if self.rom_bundled_ims
                        else ims_dict.get("official_ims_version")
                    )
                    self.installed_ims_ver = volte_ctl.format_short_ims_version(str(raw_ver or ""))
                    if not self.busy:
                        self._set_busy(False)
                        self._refresh_status_banner()
                    if self.rom_bundled_ims and self.last_result is None:
                        summary = self._ims_summary_text()
                        self._append_log(
                            self._t("detect_rom_bundled", device=device, sdk=sdk_int, summary=summary)
                        )
                    elif self.rom_official_system and self.last_result is None:
                        summary = self._ims_summary_text()
                        self._append_log(
                            self._t("detect_rom_official", device=device, sdk=sdk_int, summary=summary)
                        )
                    elif self.rom_bundled_ims_disabled and self.last_result is None:
                        self._append_log(
                            self._t(
                                "detect_rom_replaced",
                                device=device,
                                sdk=sdk_int,
                                ver=(self.installed_ims_ver or TARGET_IMS_SHORT),
                            )
                        )
            elif kind == "done":
                self._last_deploy_opts = None
                res = payload if isinstance(payload, dict) else {"result": payload}
                eff = res.get("status_after") if isinstance(res.get("status_after"), dict) else res
                res_ident = eff.get("identity") if isinstance(eff, dict) else None
                if isinstance(res_ident, dict):
                    self._apply_identity_dict(res_ident)
                if isinstance(eff, dict) and "volte_stack_healthy" in eff:
                    self.last_volte_healthy = bool(eff.get("volte_stack_healthy"))
                self.last_result = res
                self._set_busy(False)
                self._append_log(json.dumps(res, indent=2, ensure_ascii=False))
                if isinstance(eff, dict) and eff.get("recovery_hint"):
                    self._append_log(f"RECOVERY: {eff['recovery_hint']}")
                self._refresh_status_banner()
            elif kind == "error":
                self._set_busy(False)
                err_txt = volte_ctl.sanitize_text(str(payload))
                self.last_error = err_txt
                self._append_log(f"ERROR: {err_txt}")
                self.lbl_status_banner.configure(text=f"Error: {err_txt[:72]}", bg="#fceaea", fg=PALETTE["danger"])
                if (
                    isinstance(payload, volte_ctl.ExperimentalPrivBasebandError)
                    and not self.headless
                    and isinstance(self._last_deploy_opts, dict)
                ):
                    opts = dict(self._last_deploy_opts)
                    self._last_deploy_opts = None
                    if self._confirm_experimental_priv_baseband_dialog(payload):
                        apk_opt = opts.get("apk")
                        efs_only_opt = bool(opts.get("efs_only"))
                        replace_opt = bool(opts.get("replace_rom_bundled_ims"))
                        self._append_log(
                            f"[Experimental Priv Opt-In] Confirmed {payload.firmware_build_id} ({payload.baseband}); "
                            "starting mandatory off-device raw EFS partition backup before any modem write..."
                        )
                        self._run_bg(
                            lambda adb, prog: volte_ctl.run_deploy_flow(
                                adb,
                                apk_opt if isinstance(apk_opt, Path) else None,
                                None,
                                on_progress=prog,
                                efs_only=efs_only_opt,
                                replace_rom_bundled_ims=replace_opt,
                                qmi_ctl_path=None,
                                experimental_priv_baseband=True,
                                acknowledged_unverified_write=True,
                            )
                        )
                elif not self.headless:
                    self._last_deploy_opts = None
                    messagebox.showerror("Qcom VoLTE", err_txt)
        self.root.after(50, self._poll_queue)

    def _run_bg(self, worker) -> None:
        if self.busy:
            return
        selected_serial = self._selected_serial()
        self._set_busy(True)

        def _target() -> None:
            try:
                adb = volte_ctl.AdbClient(volte_ctl.resolve_adb(None), selected_serial)
                out = worker(adb, lambda msg: self.msg_queue.put(("progress", msg)))
                self.msg_queue.put(("done", out))
            except Exception as exc:
                self.msg_queue.put(("error", exc))

        threading.Thread(target=_target, daemon=True).start()

    def _choose_rom_bundled_deploy_mode(self) -> str | None:
        """Modal choice dialog when active ROM-bundled IMS or ROM-integrated official IMS is detected."""
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        choice: dict[str, str | None] = {"value": None}
        summary_txt = self._ims_summary_text()
        can_replace = (not self.device_build_tags) or ("test-keys" in self.device_build_tags.lower())

        dlg = tk.Toplevel(self.root)
        dlg.title(self._t("rom_choice_title"))
        dlg.configure(bg=PALETTE["canvas"])
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        wrap = tk.Frame(dlg, bg=PALETTE["canvas"], padx=20, pady=16)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=self._t("rom_choice_intro").format(summary=summary_txt, target=TARGET_IMS_SHORT),
            bg=PALETTE["canvas"],
            fg=PALETTE["text"],
            font=(font_family, 10, "bold"),
            justify=tk.LEFT,
            wraplength=560,
        ).pack(anchor="w", pady=(0, 12))

        def pick(val: str | None) -> None:
            choice["value"] = val
            dlg.destroy()

        card_a = tk.Frame(wrap, bg=PALETTE["surface"], highlightbackground=PALETTE["line"], highlightthickness=1, padx=14, pady=12)
        card_a.pack(fill=tk.X, pady=(0, 10))
        tk.Button(
            card_a,
            text=self._t("rom_choice_efs_btn"),
            command=lambda: pick("efs_only"),
            relief=tk.FLAT,
            bg=PALETTE["accent"],
            fg=PALETTE["on_accent"],
            padx=14,
            pady=8,
            cursor="hand2",
            font=(font_family, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            card_a,
            text=self._t("rom_choice_efs_desc"),
            bg=PALETTE["surface"],
            fg=PALETTE["muted"],
            font=(font_family, 9),
            justify=tk.LEFT,
            wraplength=530,
        ).pack(anchor="w", pady=(6, 0))

        card_b = tk.Frame(wrap, bg=PALETTE["surface"], highlightbackground=PALETTE["line"], highlightthickness=1, padx=14, pady=12)
        card_b.pack(fill=tk.X, pady=(0, 12))
        btn_rep = tk.Button(
            card_b,
            text=self._t("rom_choice_rep_btn"),
            command=lambda: pick("replace"),
            relief=tk.SOLID,
            bd=1,
            bg=PALETTE["accent_soft"],
            fg=PALETTE["accent"],
            padx=14,
            pady=8,
            cursor="hand2" if can_replace else "arrow",
            font=(font_family, 10, "bold"),
            anchor="w",
            state=tk.NORMAL if can_replace else tk.DISABLED,
        )
        btn_rep.pack(fill=tk.X)
        rep_desc = self._t("rom_choice_rep_desc")
        if not can_replace:
            rep_desc += self._t("rom_choice_disabled_sig", tags=self.device_build_tags)
        elif self.rom_official_system and self.installed_ims_ver == TARGET_IMS_SHORT:
            rep_desc += self._t("rom_choice_same_ver_tip")
        tk.Label(
            card_b,
            text=rep_desc,
            bg=PALETTE["surface"],
            fg=PALETTE["muted"],
            font=(font_family, 9),
            justify=tk.LEFT,
            wraplength=530,
        ).pack(anchor="w", pady=(6, 0))

        tk.Button(
            wrap,
            text=self._t("rom_choice_cancel"),
            command=lambda: pick(None),
            relief=tk.SOLID,
            bd=1,
            bg=PALETTE["surface"],
            fg=PALETTE["text"],
            padx=18,
            pady=6,
            cursor="hand2",
            font=(font_family, 9),
        ).pack(anchor="e")

        dlg.protocol("WM_DELETE_WINDOW", lambda: pick(None))
        self.root.wait_window(dlg)
        return choice["value"]

    def _choose_replaced_ims_action(self) -> str | None:
        """Modal dialog when official org.octolab.qcom32ims replaced a paused ROM-bundled IMS."""
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        choice: dict[str, str | None] = {"value": None}
        pkgs_txt = ", ".join(self.rom_bundled_ims_disabled_pkgs or list(volte_ctl.ROM_BUNDLED_IMS_PKGS))

        dlg = tk.Toplevel(self.root)
        dlg.title(self._t("replaced_choice_title"))
        dlg.configure(bg=PALETTE["canvas"])
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        wrap = tk.Frame(dlg, bg=PALETTE["canvas"], padx=20, pady=16)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=self._t("replaced_choice_intro").format(pkgs=pkgs_txt),
            bg=PALETTE["canvas"],
            fg=PALETTE["text"],
            font=(font_family, 10, "bold"),
            justify=tk.LEFT,
            wraplength=560,
        ).pack(anchor="w", pady=(0, 12))

        def pick(val: str | None) -> None:
            choice["value"] = val
            dlg.destroy()

        card_u = tk.Frame(wrap, bg=PALETTE["surface"], highlightbackground=PALETTE["line"], highlightthickness=1, padx=14, pady=12)
        card_u.pack(fill=tk.X, pady=(0, 10))
        tk.Button(
            card_u,
            text=self._t("replaced_choice_upg_btn"),
            command=lambda: pick("upgrade_official"),
            relief=tk.FLAT,
            bg=PALETTE["accent"],
            fg=PALETTE["on_accent"],
            padx=14,
            pady=8,
            cursor="hand2",
            font=(font_family, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            card_u,
            text=self._t("replaced_choice_upg_desc"),
            bg=PALETTE["surface"],
            fg=PALETTE["muted"],
            font=(font_family, 9),
            justify=tk.LEFT,
            wraplength=530,
        ).pack(anchor="w", pady=(6, 0))

        card_r = tk.Frame(wrap, bg=PALETTE["surface"], highlightbackground=PALETTE["line"], highlightthickness=1, padx=14, pady=12)
        card_r.pack(fill=tk.X, pady=(0, 12))
        tk.Button(
            card_r,
            text=self._t("replaced_choice_restore_btn"),
            command=lambda: pick("restore_rom_ims"),
            relief=tk.SOLID,
            bd=1,
            bg=PALETTE["accent_soft"],
            fg=PALETTE["accent"],
            padx=14,
            pady=8,
            cursor="hand2",
            font=(font_family, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            card_r,
            text=self._t("replaced_choice_restore_desc"),
            bg=PALETTE["surface"],
            fg=PALETTE["muted"],
            font=(font_family, 9),
            justify=tk.LEFT,
            wraplength=530,
        ).pack(anchor="w", pady=(6, 0))

        tk.Button(
            wrap,
            text=self._t("rom_choice_cancel"),
            command=lambda: pick(None),
            relief=tk.SOLID,
            bd=1,
            bg=PALETTE["surface"],
            fg=PALETTE["text"],
            padx=18,
            pady=6,
            cursor="hand2",
            font=(font_family, 9),
        ).pack(anchor="e")

        dlg.protocol("WM_DELETE_WINDOW", lambda: pick(None))
        self.root.wait_window(dlg)
        return choice["value"]

    def on_status(self) -> None:
        msg = self._t("checking_status_msg")
        self._run_bg(lambda adb, prog: (prog(msg), volte_ctl.query_live_volte_status(adb))[1])

    def _resolve_artifact_ui(self, release_name: str, fallback_glob: str | None = None) -> Path | None:
        try:
            return volte_ctl.resolve_artifact(None, release_name, fallback_glob)
        except Exception as exc:
            err_txt = volte_ctl.sanitize_text(str(exc))
            self._append_log(f"ERROR: {err_txt}")
            if not self.headless:
                messagebox.showerror("Qcom VoLTE", err_txt)
            return None

    def _confirm_experimental_priv_baseband_dialog(self, err: volte_ctl.ExperimentalPrivBasebandError) -> bool:
        """Fail-closed typed-confirmation modal for offline-audited Priv MPSS.BO.2.6.2.C2 basebands."""
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        mono_family = "Consolas" if os.name == "nt" else "Monospace"
        confirmed = {"ok": False}
        fw_id = err.firmware_build_id or "UNKNOWN"
        bb_str = err.baseband or "unknown"
        phrase = volte_ctl.EXPERIMENTAL_CONFIRMATION

        dlg = tk.Toplevel(self.root)
        dlg.title(self._t("exp_priv_title", fw_id=fw_id))
        dlg.configure(bg=PALETTE["canvas"])
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        wrap = tk.Frame(dlg, bg=PALETTE["canvas"], padx=20, pady=16)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=volte_ctl.EXPERIMENTAL_BANNER,
            bg="#fff3cf",
            fg=PALETTE["warn"],
            padx=12,
            pady=6,
            font=(font_family, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 12))

        body = self._t("exp_priv_body", fw_id=fw_id, bb=bb_str, phrase=phrase)
        tk.Label(
            wrap,
            text=body,
            bg=PALETTE["canvas"],
            fg=PALETTE["text"],
            font=(font_family, 9),
            justify=tk.LEFT,
            wraplength=580,
        ).pack(anchor="w", pady=(0, 10))

        typed_var = tk.StringVar(value="")
        ent = tk.Entry(wrap, textvariable=typed_var, width=54, font=(mono_family, 10))
        ent.pack(fill=tk.X, pady=(0, 12))
        ent.focus_set()

        btn_row = tk.Frame(wrap, bg=PALETTE["canvas"])
        btn_row.pack(fill=tk.X)

        def finish(ok: bool) -> None:
            confirmed["ok"] = ok
            dlg.destroy()

        btn_go = tk.Button(
            btn_row,
            text=self._t("exp_priv_confirm_btn"),
            command=lambda: finish(True),
            relief=tk.FLAT,
            bg=PALETTE["danger"],
            fg=PALETTE["on_accent"],
            padx=14,
            pady=7,
            cursor="hand2",
            font=(font_family, 9, "bold"),
            state=tk.DISABLED,
        )
        btn_go.pack(side=tk.RIGHT)

        tk.Button(
            btn_row,
            text=self._t("exp_cancel_btn"),
            command=lambda: finish(False),
            relief=tk.SOLID,
            bd=1,
            bg=PALETTE["surface"],
            fg=PALETTE["text"],
            padx=14,
            pady=7,
            cursor="hand2",
            font=(font_family, 9),
        ).pack(side=tk.RIGHT, padx=(0, 8))

        def on_typed(*_args) -> None:
            ok = is_experimental_confirmation_valid(typed_var.get())
            btn_go.configure(state=tk.NORMAL if ok else tk.DISABLED)

        typed_var.trace_add("write", on_typed)
        dlg.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        self.root.wait_window(dlg)
        return confirmed["ok"]

    def _confirm_experimental_passport_edition_dialog(self, codename: str) -> bool:
        """Fail-closed typed-confirmation modal for experimental Passport editions (oslo/wichita/keian/wseries/windermere)."""
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        mono_family = "Consolas" if os.name == "nt" else "Monospace"
        confirmed = {"ok": False}
        dev_lbl = (codename or "Passport").strip()
        phrase = volte_ctl.EXPERIMENTAL_CONFIRMATION

        dlg = tk.Toplevel(self.root)
        dlg.title(self._t("exp_passport_title", dev_lbl=dev_lbl))
        dlg.configure(bg=PALETTE["canvas"])
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        wrap = tk.Frame(dlg, bg=PALETTE["canvas"], padx=20, pady=16)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=volte_ctl.EXPERIMENTAL_BANNER,
            bg="#fff3cf",
            fg=PALETTE["warn"],
            padx=12,
            pady=6,
            font=(font_family, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 12))

        body = self._t("exp_passport_body", dev_lbl=dev_lbl, phrase=phrase)
        tk.Label(
            wrap,
            text=body,
            bg=PALETTE["canvas"],
            fg=PALETTE["text"],
            font=(font_family, 9),
            justify=tk.LEFT,
            wraplength=580,
        ).pack(anchor="w", pady=(0, 10))

        typed_var = tk.StringVar(value="")
        ent = tk.Entry(wrap, textvariable=typed_var, width=54, font=(mono_family, 10))
        ent.pack(fill=tk.X, pady=(0, 12))
        ent.focus_set()

        btn_row = tk.Frame(wrap, bg=PALETTE["canvas"])
        btn_row.pack(fill=tk.X)

        def finish(ok: bool) -> None:
            confirmed["ok"] = ok
            dlg.destroy()

        btn_go = tk.Button(
            btn_row,
            text=self._t("exp_passport_confirm_btn"),
            command=lambda: finish(True),
            relief=tk.FLAT,
            bg=PALETTE["danger"],
            fg=PALETTE["on_accent"],
            padx=14,
            pady=7,
            cursor="hand2",
            font=(font_family, 9, "bold"),
            state=tk.DISABLED,
        )
        btn_go.pack(side=tk.RIGHT)

        tk.Button(
            btn_row,
            text=self._t("exp_cancel_btn"),
            command=lambda: finish(False),
            relief=tk.SOLID,
            bd=1,
            bg=PALETTE["surface"],
            fg=PALETTE["text"],
            padx=14,
            pady=7,
            cursor="hand2",
            font=(font_family, 9),
        ).pack(side=tk.RIGHT, padx=(0, 8))

        def on_typed(*_args) -> None:
            ok = is_experimental_confirmation_valid(typed_var.get())
            btn_go.configure(state=tk.NORMAL if ok else tk.DISABLED)

        typed_var.trace_add("write", on_typed)
        dlg.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        self.root.wait_window(dlg)
        return confirmed["ok"]

    def on_deploy(self) -> None:
        is_exp_passport = self.device_write_route == "experimental"
        if is_exp_passport:
            if not self._confirm_experimental_passport_edition_dialog(self.device_codename):
                return
            self._append_log(
                f"[Experimental Passport Opt-In] Confirmed {self.device_codename or 'Passport'}; "
                "starting mandatory off-device raw EFS partition backup before any modem write..."
            )
        if self.rom_bundled_ims or self.rom_official_system:
            picked = self._choose_rom_bundled_deploy_mode()
            if picked == "efs_only":
                self._last_deploy_opts = {"apk": None, "efs_only": True, "replace_rom_bundled_ims": False}
                self._run_bg(
                    lambda adb, prog: volte_ctl.run_deploy_flow(
                        adb,
                        None,
                        None,
                        on_progress=prog,
                        experimental_unverified_edition=is_exp_passport,
                        acknowledged_unverified_write=is_exp_passport,
                        efs_only=True,
                        qmi_ctl_path=None,
                    )
                )
            elif picked == "replace":
                apk = self._resolve_artifact_ui("Qcom32VolteIms.apk")
                if apk is None:
                    return
                use_replace = bool(self.rom_bundled_ims)
                self._last_deploy_opts = {"apk": apk, "efs_only": False, "replace_rom_bundled_ims": use_replace}
                self._run_bg(
                    lambda adb, prog: volte_ctl.run_deploy_flow(
                        adb,
                        apk,
                        None,
                        on_progress=prog,
                        experimental_unverified_edition=is_exp_passport,
                        acknowledged_unverified_write=is_exp_passport,
                        replace_rom_bundled_ims=use_replace,
                        qmi_ctl_path=None,
                    )
                )
            return
        if not is_exp_passport:
            if not messagebox.askyesno(self._t("confirm_deploy_title"), self._t("confirm_deploy_msg")):
                return
        apk = self._resolve_artifact_ui("Qcom32VolteIms.apk")
        if apk is None:
            return
        self._last_deploy_opts = {"apk": apk, "efs_only": False, "replace_rom_bundled_ims": False}
        self._run_bg(
            lambda adb, prog: volte_ctl.run_deploy_flow(
                adb,
                apk,
                None,
                on_progress=prog,
                experimental_unverified_edition=is_exp_passport,
                acknowledged_unverified_write=is_exp_passport,
                qmi_ctl_path=None,
            )
        )

    def on_upgrade_apk(self) -> None:
        is_exp_passport = self.device_write_route == "experimental"
        can_replace = (not self.device_build_tags) or ("test-keys" in self.device_build_tags.lower())
        if (self.rom_bundled_ims or self.rom_official_system) and not can_replace:
            messagebox.showinfo(
                "Qcom VoLTE",
                self._t("upgrade_custom_sig_info", tags=self.device_build_tags),
            )
            return
        apk = self._resolve_artifact_ui("Qcom32VolteIms.apk")
        if apk is None:
            return
        if self.rom_bundled_ims:
            if not messagebox.askyesno(
                self._t("confirm_replace_apk_title"),
                self._t("confirm_replace_apk_msg").format(summary=self._ims_summary_text()),
            ):
                return
            self._run_bg(
                lambda adb, prog: volte_ctl.run_upgrade_apk_flow(
                    adb,
                    apk,
                    do_reboot=True,
                    on_progress=prog,
                    replace_rom_bundled_ims=True,
                    experimental_unverified_edition=is_exp_passport,
                )
            )
            return
        if self.rom_bundled_ims_disabled:
            picked = self._choose_replaced_ims_action()
            if picked == "upgrade_official":
                self._run_bg(
                    lambda adb, prog: volte_ctl.run_upgrade_apk_flow(
                        adb,
                        apk,
                        do_reboot=False,
                        on_progress=prog,
                        experimental_unverified_edition=is_exp_passport,
                    )
                )
            elif picked == "restore_rom_ims":
                self._run_bg(lambda adb, prog: volte_ctl.run_restore_rom_ims_flow(adb, do_reboot=True, on_progress=prog))
            return
        self._run_bg(
            lambda adb, prog: volte_ctl.run_upgrade_apk_flow(
                adb,
                apk,
                do_reboot=False,
                on_progress=prog,
                experimental_unverified_edition=is_exp_passport,
            )
        )

    def on_install_manager(self) -> None:
        is_exp_passport = self.device_write_route == "experimental"
        mgr = self._resolve_artifact_ui("Qcom32VolteManager.apk")
        if mgr is None:
            return
        self._run_bg(
            lambda adb, prog: volte_ctl.run_install_manager_flow(
                adb,
                mgr,
                on_progress=prog,
                experimental_unverified_edition=is_exp_passport,
            )
        )

    def on_open_readiness_panel(self) -> None:
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        mono_family = "Consolas" if os.name == "nt" else "Monospace"

        win = tk.Toplevel(self.root)
        win.title(self._t("readiness_win_title"))
        win.geometry("900x640")
        win.configure(bg=PALETTE["canvas"])

        top_bar = tk.Frame(win, bg=PALETTE["canvas"], padx=14, pady=10)
        top_bar.pack(fill=tk.X)

        txt = scrolledtext.ScrolledText(
            win, wrap=tk.WORD, font=(mono_family, 9), bg=PALETTE["paper"], fg=PALETTE["text"], relief=tk.SOLID, bd=1
        )

        def set_panel_text(content: str) -> None:
            txt.configure(state=tk.NORMAL)
            txt.delete("1.0", tk.END)
            txt.insert("1.0", content)
            txt.configure(state=tk.DISABLED)

        def show_matrix(query: str | None = None) -> None:
            if query and query.strip():
                hits = device_readiness.list_catalog_entries(query.strip())
                lines = [
                    f"Filter: {query.strip()} ({len(hits)} matched families) — GitHub: {GITHUB_URL}\n"
                ]
                for fam in hits:
                    nm = fam["name_zh"] if self.lang == "zh" else fam["name_en"]
                    st = fam["status_zh"] if self.lang == "zh" else fam["status_en"]
                    lines.append(f"* {nm} [{fam['family_id']}]")
                    lines.append(f"  SoC: {fam['soc']} | Codenames: {', '.join(fam['codenames'])}")
                    lines.append(f"  Models: {', '.join(fam['models'])}")
                    lines.append(f"  Status: {st}\n")
                set_panel_text("\n".join(lines))
            else:
                set_panel_text(device_readiness.format_catalog_overview("zh" if self.lang == "zh" else "en"))

        def run_live_readonly_check() -> None:
            selected_serial = self._selected_serial()
            btn_probe.configure(state=tk.DISABLED)
            set_panel_text(self._t("readiness_running_msg"))

            def _post_to_win(callback) -> None:
                try:
                    if win.winfo_exists():
                        win.after(0, lambda: callback() if win.winfo_exists() else None)
                except tk.TclError:
                    pass

            def _probe_worker() -> None:
                try:
                    adb = volte_ctl.AdbClient(volte_ctl.resolve_adb(None), selected_serial)
                    audit = device_readiness.run_readonly_readiness_audit(adb)
                    rendered = str(audit["formatted_zh"] if self.lang == "zh" else audit["formatted_en"])
                    _post_to_win(
                        lambda: (
                            btn_probe.configure(state=tk.NORMAL),
                            set_panel_text(rendered),
                            self._append_log(rendered),
                        )
                    )
                except Exception as exc:
                    err_msg = volte_ctl.sanitize_text(str(exc))
                    fallback = (
                        f"[ADB Read-Only Check Error]: {err_msg}\n\n"
                        + device_readiness.format_catalog_overview(self.lang)
                    )
                    _post_to_win(lambda: (btn_probe.configure(state=tk.NORMAL), set_panel_text(fallback)))

            threading.Thread(target=_probe_worker, daemon=True).start()

        def copy_current_text() -> None:
            raw = volte_ctl.sanitize_text(txt.get("1.0", tk.END).strip())
            if not raw:
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(raw)
            self.root.update_idletasks()
            if not self.headless:
                messagebox.showinfo("Qcom VoLTE", self._t("copied_msg"), parent=win)

        btn_probe = tk.Button(
            top_bar, text=self._t("readiness_run_btn"), command=run_live_readonly_check,
            relief=tk.FLAT, bg=PALETTE["accent"], fg=PALETTE["on_accent"],
            padx=12, pady=6, cursor="hand2", font=(font_family, 9, "bold")
        )
        btn_probe.pack(side=tk.LEFT, padx=(0, 8))

        btn_matrix = tk.Button(
            top_bar, text=self._t("readiness_matrix_btn"), command=lambda: show_matrix(search_var.get()),
            relief=tk.SOLID, bd=1, bg=PALETTE["surface"], fg=PALETTE["text"],
            padx=10, pady=6, cursor="hand2", font=(font_family, 9)
        )
        btn_matrix.pack(side=tk.LEFT, padx=(0, 8))

        btn_copy = tk.Button(
            top_bar, text=self._t("readiness_copy_btn"), command=copy_current_text,
            relief=tk.FLAT, bg=PALETTE["accent_soft"], fg=PALETTE["accent"],
            padx=10, pady=6, cursor="hand2", font=(font_family, 9, "bold")
        )
        btn_copy.pack(side=tk.LEFT, padx=(0, 8))

        btn_git = tk.Button(
            top_bar, text=self._t("readiness_git_btn"), command=lambda: webbrowser.open(GITHUB_URL),
            relief=tk.SOLID, bd=1, bg=PALETTE["surface"], fg=PALETTE["text"],
            padx=10, pady=6, cursor="hand2", font=(font_family, 9)
        )
        btn_git.pack(side=tk.LEFT)

        filter_bar = tk.Frame(win, bg=PALETTE["canvas"], padx=14, pady=2)
        filter_bar.pack(fill=tk.X)
        tk.Label(
            filter_bar, text=self._t("readiness_search_lbl"), bg=PALETTE["canvas"], fg=PALETTE["muted"],
            font=(font_family, 9)
        ).pack(side=tk.LEFT)
        search_var = tk.StringVar(value="")
        ent_search = tk.Entry(filter_bar, textvariable=search_var, width=36, font=(mono_family, 9))
        ent_search.pack(side=tk.LEFT, padx=8)
        ent_search.bind("<KeyRelease>", lambda _e: show_matrix(search_var.get()))

        txt.pack(fill=tk.BOTH, expand=True, padx=14, pady=(6, 14))
        show_matrix()

    def on_rollback(self) -> None:
        if not messagebox.askyesno(self._t("confirm_rollback_title"), self._t("confirm_rollback_msg")):
            return
        self._run_bg(lambda adb, prog: volte_ctl.run_rollback_flow(adb, None, on_progress=prog, qmi_ctl_path=None))

    def on_export_report(self) -> None:
        content = volte_ctl.sanitize_text(self.txt_log.get("1.0", tk.END))
        default_name = f"qcom-volte-report-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.txt"
        target = filedialog.asksaveasfilename(
            defaultextension=".txt",
            initialfile=default_name,
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if target:
            Path(target).write_text(content, encoding="utf-8")
            messagebox.showinfo("Qcom VoLTE", self._t("saved_report") + target)

    def on_show_notices(self) -> None:
        notices_text = self._t(
            "notices_body",
            website=WEBSITE_URL,
            github=GITHUB_URL,
            sister=SISTER_URL,
            email=COMMERCIAL_EMAIL,
        )
        bundled_notices = volte_ctl.REPO_ROOT / "THIRD-PARTY-NOTICES.txt"
        if bundled_notices.is_file():
            notices_text += "\n" + ("=" * 64) + "\n" + bundled_notices.read_text(encoding="utf-8", errors="replace")
        else:
            for cand_name in ("NOTICE.md", "COMMERCIAL-LICENSE.md", "LICENSE"):
                cand = volte_ctl.REPO_ROOT / cand_name
                if cand.is_file():
                    notices_text += "\n" + ("=" * 64) + "\n" + cand.read_text(encoding="utf-8", errors="replace")
        win = tk.Toplevel(self.root)
        win.title(self._t("btn_notices"))
        win.geometry("760x540")
        txt = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=("Consolas", 9), bg=PALETTE["paper"], fg=PALETTE["text"])
        txt.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        txt.insert("1.0", notices_text)
        txt.configure(state=tk.DISABLED)


def run_self_test(out_json: str, verify_payloads: bool = True) -> int:
    """Offline self-test for CI and PyInstaller Windows EXE validation (never touches connected devices)."""
    import tempfile

    enable_windows_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    app = PassportVolteApp(root, auto_refresh_devices=False, headless=True)
    # Exercise all banner/button states in every discovered language to catch any format string regression
    for state_cfg in (
        {"rom_bundled_ims": True, "rom_official_system": False, "rom_bundled_ims_disabled": False, "installed_ims_ver": "2.10", "last_volte_healthy": None},
        {"rom_bundled_ims": True, "rom_official_system": False, "rom_bundled_ims_disabled": False, "installed_ims_ver": "2.10", "last_volte_healthy": True},
        {"rom_bundled_ims": True, "rom_official_system": False, "rom_bundled_ims_disabled": False, "installed_ims_ver": TARGET_IMS_SHORT, "last_volte_healthy": True},
        {"rom_bundled_ims": False, "rom_official_system": True, "rom_bundled_ims_disabled": False, "installed_ims_ver": TARGET_IMS_SHORT, "last_volte_healthy": True},
        {"rom_bundled_ims": False, "rom_official_system": True, "rom_bundled_ims_disabled": False, "installed_ims_ver": TARGET_IMS_SHORT, "last_volte_healthy": False},
        {"rom_bundled_ims": False, "rom_official_system": False, "rom_bundled_ims_disabled": True, "installed_ims_ver": TARGET_IMS_SHORT, "last_volte_healthy": True},
        {"rom_bundled_ims": False, "rom_official_system": False, "rom_bundled_ims_disabled": False, "installed_ims_ver": "", "last_volte_healthy": None},
    ):
        for k, v in state_cfg.items():
            setattr(app, k, v)
        for code in (app.i18n.ordered_codes or ["en", "zh"]):
            app.set_language(code, persist=False)

    # Synthetic community pack drop-in & fallback test
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_packs = Path(tmpdir)
        en_raw = json.loads((i18n_mod.default_pack_dir() / "en.json").read_text(encoding="utf-8"))
        (tmp_packs / "en.json").write_text(json.dumps(en_raw, ensure_ascii=False), encoding="utf-8")
        (tmp_packs / "vi.json").write_text(
            json.dumps({"_meta": {"code": "vi", "name": "Vietnamese", "native_name": "Tieng Viet", "direction": "ltr"}, "strings": {"btn_status": "1. Kiem tra"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        synth_i18n = i18n_mod.I18n(pack_dir=tmp_packs, config_path=tmp_packs / "lang.json")
        synth_i18n.set_language("vi", persist=False)
        if synth_i18n.tr("btn_status") != "1. Kiem tra" or synth_i18n.tr("btn_rollback") != en_raw["strings"]["btn_rollback"]:
            raise RuntimeError("Desktop i18n synthetic vi.json fallback check failed")

    root.update_idletasks()
    payload_info = verify_embedded_payloads() if verify_payloads else {"skipped_payloads": True}
    ctl_rc = volte_ctl.cmd_self_test()
    if ctl_rc != 0:
        raise RuntimeError(f"volte_ctl self-test returned {ctl_rc}")
    zh_matrix = device_readiness.format_catalog_overview("zh")
    en_matrix = device_readiness.format_catalog_overview("en")
    if GITHUB_URL not in zh_matrix or "Silver Edition" not in en_matrix:
        raise RuntimeError("device_readiness catalog overview missing expected GitHub/Silver Edition markers")
    if is_experimental_confirmation_valid("yes") or not is_experimental_confirmation_valid(volte_ctl.EXPERIMENTAL_CONFIRMATION):
        raise RuntimeError("experimental typed-confirmation validator failed")
    # Verify GUI button gating across verified, experimental Passport (e.g. oslo), and non-Passport routes
    for route, codename, exp_write, exp_rb in (
        ("verified", "wolverine", "normal", "normal"),
        ("experimental", "oslo", "normal", "normal"),
        ("other", "bacon", "disabled", "disabled"),
    ):
        app.device_write_route = route
        app.device_codename = codename
        app._set_busy(False)
        app._refresh_status_banner()
        if str(app.btn_deploy.cget("state")) != exp_write or str(app.btn_upgrade.cget("state")) != exp_write:
            raise RuntimeError(f"GUI write button state mismatch for route={route} ({codename})")
        if str(app.btn_manager.cget("state")) != exp_write or str(app.btn_rollback.cget("state")) != exp_rb:
            raise RuntimeError(f"GUI manager/rollback button state mismatch for route={route} ({codename})")
    root.destroy()

    report = {
        "self_test": "PASS",
        "app_version": APP_VERSION,
        "frozen": bool(volte_ctl.FROZEN_ROOT is not None),
        "languages": app.i18n.ordered_codes,
        **payload_info,
    }
    out_path = Path(out_json).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if sys.stdout is not None:
        print(json.dumps(report, indent=2))
    return 0


def run_live_gui_check(out_json: str, serial: str | None = None) -> int:
    """Exercise the real Tkinter GUI + live ADB status worker against a connected Passport."""
    import time

    enable_windows_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    app = PassportVolteApp(root, auto_refresh_devices=True, headless=True)
    if serial:
        app.serial_var.set(serial)
    root.update()
    app.on_status()
    deadline = time.time() + 45.0
    while time.time() < deadline:
        root.update()
        if not app.busy and (app.last_result is not None or app.last_error is not None):
            break
        time.sleep(0.05)

    banner_text = str(app.lbl_status_banner.cget("text"))
    healthy = bool(app.last_result and app.last_result.get("volte_stack_healthy") is True)
    selected_serial = app._selected_serial()
    last_err = app.last_error
    root.destroy()

    report = {
        "live_gui_check": "PASS" if healthy else "UNHEALTHY",
        "app_version": APP_VERSION,
        "website_url": WEBSITE_URL,
        "frozen": bool(volte_ctl.FROZEN_ROOT is not None),
        "selected_serial": selected_serial,
        "banner_text": banner_text,
        "volte_stack_healthy": healthy,
        "last_error": last_err,
        "status_result": app.last_result,
    }
    out_path = Path(out_json).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = volte_ctl.sanitize_text(json.dumps(report, indent=2, ensure_ascii=False))
    out_path.write_text(rendered + "\n", encoding="utf-8")
    if sys.stdout is not None:
        print(rendered)
    return 0 if healthy else 2


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--cli":
        try:
            return volte_ctl.main(sys.argv[2:])
        except Exception as exc:
            if sys.stderr is not None:
                sys.stderr.write(f"ERROR: {exc}\n")
            return 1

    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--self-test", default=None, help="Run offline GUI + payload integrity self-test and write JSON report")
    ap.add_argument("--ui-self-test", default=None, help="Run offline GUI + i18n self-test without requiring prebuilt C payloads")
    ap.add_argument("--live-gui-check", default=None, help="Run live Tkinter GUI ADB status check and write JSON report")
    ap.add_argument("--serial", default=None, help="Optional ADB serial for --live-gui-check")
    args, _ = ap.parse_known_args()
    if args.self_test or args.ui_self_test:
        target_report = args.self_test or args.ui_self_test
        try:
            return run_self_test(target_report, verify_payloads=bool(args.self_test))
        except Exception as exc:
            err_path = Path(target_report).expanduser().resolve()
            err_path.parent.mkdir(parents=True, exist_ok=True)
            err_path.write_text(json.dumps({"self_test": "FAIL", "error": str(exc)}, indent=2) + "\n", encoding="utf-8")
            if sys.stderr is not None:
                sys.stderr.write(f"ERROR: {exc}\n")
            return 1
    if args.live_gui_check:
        try:
            return run_live_gui_check(args.live_gui_check, args.serial)
        except Exception as exc:
            err_path = Path(args.live_gui_check).expanduser().resolve()
            err_path.parent.mkdir(parents=True, exist_ok=True)
            err_path.write_text(json.dumps({"live_gui_check": "FAIL", "error": str(exc)}, indent=2) + "\n", encoding="utf-8")
            if sys.stderr is not None:
                sys.stderr.write(f"ERROR: {exc}\n")
            return 1

    enable_windows_dpi_awareness()
    root = tk.Tk()
    PassportVolteApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
