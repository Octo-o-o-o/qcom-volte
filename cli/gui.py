#!/usr/bin/env python3
"""OctoLab Desktop Activator & Health Inspector GUI for the Qcom VoLTE & IMS Stack.

Runs identically:
  - From source (`python cli/gui.py` or `Start-GUI.cmd`)
  - From portable ZIP (`python3 cli/gui.py`)
  - From standalone Windows x64 EXE (`qcom-volte-2.0.5-r1-windows-x64.exe`, with bundled Python/Tk/ADB/Multi-ABI Payloads)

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
import volte_ctl  # noqa: E402

APP_VERSION = "2.0.5-r1"
TARGET_IMS_SHORT = volte_ctl.format_short_ims_version(volte_ctl.EXPECTED_VERSION) or "2.15"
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

STRINGS = {
    "zh": {
        "title": f"Qcom VoLTE · 高通老旗舰 4G VoLTE 助手 v{APP_VERSION}",
        "eyebrow": "QCOM VOLTE · ANDROID 11 / 12 · 32-BIT & 64-BIT",
        "headline": "高通老旗舰 Android 11 / 12 原生 4G VoLTE 助手",
        "subhead": "已实测：黑莓 Passport wolverine（联通 46001）与 Priv venice（联通/电信，移动待测）；Passport 银色版等版本支持实验一键开启（自动备份 EFS + 二次确认）；其他型号只读。",
        "lang_btn": "English",
        "web_btn": "官网",
        "bb10_btn": "BB10 项目",
        "github_btn": "GitHub",
        "device_box": "手机连接",
        "serial_lbl": "当前手机：",
        "refresh_devs": "刷新设备",
        "status_box": "当前状态",
        "state_idle": "请插上数据线并开启「USB 调试」，然后点击「1. 检查状态」",
        "state_healthy": "VoLTE 已开启并运行正常（可直接拔线使用，建议实测一通电话）",
        "state_unhealthy": "手机已连接，VoLTE 尚未开启或当前 SIM 卡尚未注册",
        "state_rom_bundled": "系统已自带 VoLTE 组件（{ver}）· 点第 2 步可一键开启基带或升级官方 v{target}",
        "state_rom_bundled_healthy": "系统已自带 VoLTE（{ver}）且运行正常，无需重复激活 · 也可不动基带平滑升级到官方 v{target}",
        "state_rom_bundled_current": "系统已自带 VoLTE（{ver}）且运行正常，无需重复操作",
        "state_rom_official": "系统已原生集成官方 VoLTE（{ver}）· 若尚未通话可点第 2 步仅开启基带",
        "state_rom_official_healthy": "系统已原生集成官方 VoLTE（{ver}）且运行正常，无需重复操作",
        "state_rom_replaced": "当前运行官方 VoLTE（v{target}）· 系统内置版已安全暂停，随时可不动基带切回",
        "state_radio_unavailable": "手机当前无信号 / 未读到 SIM 卡（可点下方「卸载并清理基带」排查，不保证恢复原值或信号）",
        "actions_box": "常用操作（Passport 全版本与 Priv venice 可一键开启 / 升级 / 还原；实验版本写入前自动备份原机 EFS 并需二次确认）",
        "btn_status": "1. 检查状态",
        "btn_deploy": "2. 一键开启 VoLTE",
        "btn_deploy_rom_bundled": "2. 开启基带 / 切换官方新版",
        "btn_upgrade": f"升级 VoLTE 服务 v{TARGET_IMS_SHORT}（不动基带）",
        "btn_upgrade_rom_bundled": f"平滑升级到官方 v{TARGET_IMS_SHORT}（不动基带）",
        "btn_upgrade_rom_replaced": "升级官方版 / 切回系统内置（不动基带）",
        "btn_readiness": "机型检测与适配指引",
        "btn_manager": "安装手机端状态 App",
        "btn_rollback": "卸载并清理基带设置",
        "btn_export": "保存诊断报告",
        "btn_notices": "使用说明与许可",
        "log_box": "操作进度与诊断日志（已自动隐藏手机号/卡号）",
        "confirm_deploy_title": "确认开启 VoLTE",
        "confirm_deploy_msg": (
            "本功能已在一台 Passport wolverine（联通 46001）与一台 Priv venice（联通/电信）上实测通过。\n"
            "改动基带配置存在风险，请先自行做好手机外的基带备份（工具自动保存的仅为检查日志，不是完整原值备份）。\n\n"
            "接下来将自动完成：\n"
            "1. 检查系统与基带版本（Passport 需 AAB982；Priv 已实测 AAQ289，同分支 AAV985/AAW068/AAQ280/AAQ281 需二次输入确认并自动备份原机 EFS）；\n"
            "2. 写入 VoLTE 基带配置（不会改动您的应用与个人数据）；\n"
            f"3. 安装官方 VoLTE 服务 v{TARGET_IMS_SHORT} 并写入自启配置；\n"
            "4. 正常重启手机并自动检查是否注册成功。\n\n"
            "请确认已插入开通 VoLTE 的 SIM 卡且当前不在通话中。是否继续？"
        ),
        "rom_choice_title": "检测到系统已内置 VoLTE — 请选择方式",
        "rom_choice_intro": (
            "好消息：您的系统已经内置了 VoLTE 组件（{summary}），本工具内置官方版为 v{target}。\n"
            "操作基带前请先做好手机外独立备份，再按您的需要二选一："
        ),
        "rom_choice_efs_btn": "方式 A（推荐 · 最省心）：只开启基带 VoLTE，继续用系统内置",
        "rom_choice_efs_desc": "不改动任何系统应用、不挑系统签名；只补齐基带配置并重启，适合刚刷好安卓 12 系统、尚未开启基带的用户。",
        "rom_choice_rep_btn": f"方式 B（升级体验 · 可随时切回）：开启基带并切换为官方最新版 v{TARGET_IMS_SHORT}",
        "rom_choice_rep_desc": (
            "不删除系统文件：先安全暂停系统内置版并安装官方新版（若签名不匹配会自动退回且不动基带），"
            "再开启基带并重启；以后随时可不动基带一键切回系统内置版。"
        ),
        "rom_choice_cancel": "先不操作",
        "confirm_replace_apk_title": f"平滑升级到官方 v{TARGET_IMS_SHORT}（不动基带）",
        "confirm_replace_apk_msg": (
            f"即将把系统内置的 VoLTE（{{summary}}）平滑切换为官方最新版 v{TARGET_IMS_SHORT}。\n\n"
            "· 完全不改动基带配置，也不删除任何系统文件；\n"
            "· 自动暂停系统内置版并安装官方新版（如系统签名不兼容会自动复原）；\n"
            "· 重启后生效，之后随时可点同一按钮「切回系统内置版」（同样不动基带）。\n\n"
            "是否立即切换？"
        ),
        "replaced_choice_title": "官方 VoLTE 服务管理（不动基带）",
        "replaced_choice_intro": (
            f"当前手机正在运行官方 VoLTE（v{TARGET_IMS_SHORT}），系统内置版（{{pkgs}}）已安全暂停。\n"
            "以下两项操作均不改动手机基带，可放心选择："
        ),
        "replaced_choice_upg_btn": f"原位更新官方 VoLTE v{TARGET_IMS_SHORT}（无需重启）",
        "replaced_choice_upg_desc": "重新安装/更新当前官方版服务，保持现有基带与设置不变。",
        "replaced_choice_restore_btn": "切回系统内置 VoLTE（保留基带，重启生效）",
        "replaced_choice_restore_desc": "卸载官方版并重新启用系统内置版，保留已开启的基带 VoLTE 设置（零基带写入）。",
        "confirm_rollback_title": "确认卸载并清理基带设置",
        "confirm_rollback_msg": (
            "即将卸载官方 VoLTE 服务、恢复曾暂停的系统内置版，并执行固定基带清理后重启。\n"
            "提示：此操作为固定清理，不保证把基带恢复到每台手机的出厂原始字节。\n\n"
            "是否确认执行？"
        ),
        "busy_msg": "正在处理中，请保持数据线连接……",
        "saved_report": "诊断报告（已自动去隐私）已保存到：\n",
        "readiness_win_title": "多机型检测与 AI 自助适配指引",
        "readiness_run_btn": "对已连接手机做只读体检（零写入）",
        "readiness_matrix_btn": "查看支持机型列表",
        "readiness_copy_btn": "复制体检报告与 AI 提示词",
        "readiness_git_btn": "打开 GitHub 仓库",
        "readiness_search_lbl": "搜索机型/代号：",
        "copied_msg": "已复制到剪贴板，可直接粘贴给 AI 编程助手协助适配。",
    },
    "en": {
        "title": f"Qcom VoLTE · 4G VoLTE Helper for Legacy Qualcomm v{APP_VERSION}",
        "eyebrow": "QCOM VOLTE · ANDROID 11 / 12 · 32-BIT & 64-BIT",
        "headline": "Native 4G VoLTE Helper for Legacy Qualcomm Android 11 / 12",
        "subhead": "Verified: BlackBerry Passport wolverine (Unicom 46001) & Priv venice (Unicom/Telecom); Passport Silver Edition & siblings support experimental enable (auto EFS backup + confirmation); other models read-only.",
        "lang_btn": "中文",
        "web_btn": "Website",
        "bb10_btn": "BB10 Project",
        "github_btn": "GitHub",
        "device_box": "Phone Connection",
        "serial_lbl": "Phone:",
        "refresh_devs": "Refresh",
        "status_box": "Current Status",
        "state_idle": "Connect your phone with USB Debugging enabled, then click '1. Check Status'",
        "state_healthy": "VoLTE is active and ready (you can unplug USB and test a voice call)",
        "state_unhealthy": "Phone connected, but VoLTE is not enabled or SIM is not registered yet",
        "state_rom_bundled": "Your ROM already includes VoLTE ({ver}) · Click Step 2 to enable modem VoLTE or switch to official v{target}",
        "state_rom_bundled_healthy": "Built-in ROM VoLTE ({ver}) is already working · No need to re-activate (smooth zero-EFS upgrade to official v{target} available)",
        "state_rom_bundled_current": "Built-in ROM VoLTE ({ver}) is already working normally — no action needed",
        "state_rom_official": "Your ROM natively integrates official VoLTE ({ver}) · Click Step 2 if modem VoLTE still needs enabling",
        "state_rom_official_healthy": "ROM-integrated official VoLTE ({ver}) is already working normally — no action needed",
        "state_rom_replaced": "Running official VoLTE (v{target}) · Built-in ROM VoLTE is safely paused and can be restored anytime (zero EFS writes)",
        "state_radio_unavailable": "No cellular signal / SIM not ready (cleanup is available below; original bytes/signal are not guaranteed)",
        "actions_box": "Actions (Passport editions & Priv venice: enable, upgrade, restore; experimental editions require auto EFS backup + typed confirmation)",
        "btn_status": "1. Check Status",
        "btn_deploy": "2. Enable VoLTE",
        "btn_deploy_rom_bundled": "2. Enable Modem / Switch to Official",
        "btn_upgrade": f"Update VoLTE Service v{TARGET_IMS_SHORT} (No Modem Changes)",
        "btn_upgrade_rom_bundled": f"Switch Smoothly to Official v{TARGET_IMS_SHORT} (No Modem Changes)",
        "btn_upgrade_rom_replaced": "Update Official / Switch Back to ROM Built-In",
        "btn_readiness": "Device Check & Porting Guide",
        "btn_manager": "Install Phone Status App",
        "btn_rollback": "Uninstall & Reset Modem VoLTE",
        "btn_export": "Save Report",
        "btn_notices": "Guide & License",
        "log_box": "Progress & Redacted Log (Phone numbers & ICCIDs hidden)",
        "confirm_deploy_title": "Enable VoLTE",
        "confirm_deploy_msg": (
            "Verified on one Passport wolverine (Unicom 46001) and one Priv venice (Unicom/Telecom).\n"
            "Modem changes carry risk — back up your modem EFS off-device first (the saved log is not a restorable backup).\n\n"
            "Steps to run:\n"
            "1. Verify ROM & baseband compatibility (Passport: AAB982; Priv: AAQ289 verified; AAV985/AAW068/AAQ280/AAQ281 require typed confirmation + auto raw EFS backup);\n"
            "2. Enable VoLTE in modem settings (your apps & personal files stay untouched);\n"
            f"3. Install official VoLTE service v{TARGET_IMS_SHORT} and auto-start config;\n"
            "4. Reboot normally and verify VoLTE registration.\n\n"
            "Make sure a VoLTE-enabled SIM is inserted and no call is active. Continue?"
        ),
        "rom_choice_title": "Built-In ROM VoLTE Detected — Pick an Option",
        "rom_choice_intro": (
            "Good news: your ROM already includes VoLTE ({summary}); this tool bundles official v{target}.\n"
            "Make an off-device EFS backup first, then pick what you prefer:"
        ),
        "rom_choice_efs_btn": "Option A (Recommended · Easiest): Enable Modem VoLTE Only (Keep Built-In)",
        "rom_choice_efs_desc": "Leaves ROM apps untouched and works with any ROM signature. Enables modem VoLTE and reboots.",
        "rom_choice_rep_btn": f"Option B (Switch to Latest Official v{TARGET_IMS_SHORT} · Reversible)",
        "rom_choice_rep_desc": (
            f"Leaves system files untouched: pauses the built-in package, installs official v{TARGET_IMS_SHORT} first "
            "(auto-restores with zero modem changes if signing doesn't match), then enables modem VoLTE and reboots. "
            "You can switch back to ROM built-in anytime without touching modem settings."
        ),
        "rom_choice_cancel": "Not Now",
        "confirm_replace_apk_title": f"Switch Smoothly to Official v{TARGET_IMS_SHORT} (No Modem Changes)",
        "confirm_replace_apk_msg": (
            f"Switch from built-in ROM VoLTE ({{summary}}) to official v{TARGET_IMS_SHORT}:\n\n"
            "• Zero modem EFS writes and zero system partition changes;\n"
            f"• Pauses built-in VoLTE and installs official v{TARGET_IMS_SHORT} (auto-restores if install fails);\n"
            "• Reboots to apply; switch back to ROM built-in anytime from the same button without touching modem settings.\n\n"
            "Continue?"
        ),
        "replaced_choice_title": "Manage Official VoLTE (No Modem Changes)",
        "replaced_choice_intro": (
            f"Official VoLTE (v{TARGET_IMS_SHORT}) is active and built-in ROM VoLTE ({{pkgs}}) is safely paused.\n"
            "Neither option touches modem EFS:"
        ),
        "replaced_choice_upg_btn": f"Reinstall / Update Official v{TARGET_IMS_SHORT} (No Reboot)",
        "replaced_choice_upg_desc": "Refreshes official org.octolab.qcom32ims in place while keeping your modem setup intact.",
        "replaced_choice_restore_btn": "Switch Back to Built-In ROM VoLTE (Keep Modem VoLTE)",
        "replaced_choice_restore_desc": "Uninstalls the standalone official APK and re-enables the ROM's built-in VoLTE with zero modem changes (reboots once).",
        "confirm_rollback_title": "Uninstall & Reset Modem VoLTE",
        "confirm_rollback_msg": (
            "This removes the official VoLTE service, re-enables any paused ROM built-in VoLTE, runs fixed modem cleanup, and reboots.\n"
            "Note: fixed cleanup cannot guarantee restoring original factory bytes on every unit.\n\n"
            "Continue?"
        ),
        "busy_msg": "Working — please keep the USB cable connected...",
        "saved_report": "Redacted diagnostic report saved to:\n",
        "readiness_win_title": "Device Compatibility Check & AI Porting Guide",
        "readiness_run_btn": "Run Read-Only Device Check (Zero Writes)",
        "readiness_matrix_btn": "Show Supported Devices",
        "readiness_copy_btn": "Copy Report & AI Prompt",
        "readiness_git_btn": "Open GitHub Repo",
        "readiness_search_lbl": "Filter model/codename:",
        "copied_msg": "Copied! Paste it into your AI coding assistant for guided porting.",
    },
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
    return {
        "manifest": str(manifest_path),
        "adb_path": volte_ctl.resolve_adb(None),
        "backup_root": str(volte_ctl.persistent_backup_root()),
        "verified_profiles": [p.get("profile_id") for p in profiles],
        "verified_artifacts": checked,
    }


def is_experimental_confirmation_valid(typed: str) -> bool:
    return (typed or "").strip() == volte_ctl.EXPERIMENTAL_CONFIRMATION


class PassportVolteApp:
    def __init__(self, root: tk.Tk, auto_refresh_devices: bool = True, headless: bool = False):
        self.root = root
        self.headless = headless
        self.lang = "zh"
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

    def _t(self, key: str) -> str:
        return STRINGS[self.lang][key]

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

        self.btn_lang = tk.Button(
            nav_bar, command=self.toggle_language, relief=tk.FLAT, bg=PALETTE["accent_soft"], fg=PALETTE["accent"],
            padx=10, pady=3, cursor="hand2", font=(font_family, 9, "bold")
        )
        self.btn_lang.pack(side=tk.RIGHT, padx=(6, 0))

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

    def toggle_language(self) -> None:
        self.lang = "en" if self.lang == "zh" else "zh"
        self.apply_language()

    def _current_ver_label(self) -> str:
        if self.installed_ims_ver:
            return f"v{self.installed_ims_ver}"
        return "内置版" if self.lang == "zh" else "built-in"

    def _ims_summary_text(self) -> str:
        ver_suffix = f" · v{self.installed_ims_ver}" if self.installed_ims_ver else ""
        if self.rom_official_system and not self.rom_bundled_ims:
            base = "原生官方版 org.octolab.qcom32ims" if self.lang == "zh" else "native official org.octolab.qcom32ims"
            return base + ver_suffix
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
                volte_ctl.EXPERIMENTAL_BANNER + " · Read-only / 只读\n"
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
                txt = (
                    f"[实验版本{dev_tag}] " + self._t("state_healthy")
                    if self.lang == "zh"
                    else f"[EXPERIMENTAL{dev_tag}] " + self._t("state_healthy")
                )
                self.lbl_status_banner.configure(text=txt, bg="#e4f5eb", fg=PALETTE["ok"])
            else:
                txt = (
                    f"EXPERIMENTAL — 实验性 Passport 版本{dev_tag}（写入前自动备份原机 EFS 并需二次确认）"
                    if self.lang == "zh"
                    else f"EXPERIMENTAL — Unverified Passport Edition{dev_tag} (Auto EFS Backup + Confirmation)"
                )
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
        self.btn_lang.configure(text=self._t("lang_btn"))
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
                            f"[Detect] {device} (Android SDK {sdk_int}): Built-in ROM VoLTE found ({summary}). "
                            f"Use Step 2 to enable modem only or switch smoothly to official v{TARGET_IMS_SHORT}."
                            if self.lang == "en"
                            else f"[检测] 已连接 {device}（SDK {sdk_int}）：系统已自带 VoLTE 组件（{summary}）。"
                            f"点第 2 步可只开启基带，也可不动基带平滑升级到官方 v{TARGET_IMS_SHORT}。"
                        )
                    elif self.rom_official_system and self.last_result is None:
                        summary = self._ims_summary_text()
                        self._append_log(
                            f"[Detect] {device} (Android SDK {sdk_int}): ROM natively integrates official VoLTE ({summary}). "
                            "Click '1. Check Status' first; if modem VoLTE isn't active yet, Step 2 enables modem only."
                            if self.lang == "en"
                            else f"[检测] 已连接 {device}（SDK {sdk_int}）：系统已原生集成官方 VoLTE（{summary}）。"
                            "先点「1. 检查状态」确认是否已正常；若基带未开，点第 2 步只开启基带即可。"
                        )
                    elif self.rom_bundled_ims_disabled and self.last_result is None:
                        self._append_log(
                            f"[Detect] {device} (Android SDK {sdk_int}): Running official VoLTE (v{self.installed_ims_ver or TARGET_IMS_SHORT}); "
                            "built-in ROM VoLTE is paused and can be restored anytime without touching modem settings."
                            if self.lang == "en"
                            else f"[检测] 已连接 {device}（SDK {sdk_int}）：当前运行官方 VoLTE（v{self.installed_ims_ver or TARGET_IMS_SHORT}），"
                            "系统内置版已安全暂停，随时可不动基带切回。"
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
            rep_desc += (
                f"\n[Disabled: ROM uses its own signature `{self.device_build_tags}` (not test-keys) — pick Option A above]"
                if self.lang == "en"
                else f"\n[当前不可选：您的系统使用独立签名 `{self.device_build_tags}`（非 test-keys），无法覆盖官方包，请选择上方方式 A]"
            )
        elif self.rom_official_system and self.installed_ims_ver == TARGET_IMS_SHORT:
            rep_desc += (
                f"\n[Tip: your ROM already includes official v{TARGET_IMS_SHORT} — Option A is usually all you need]"
                if self.lang == "en"
                else f"\n[提示：系统内置的已经是官方 v{TARGET_IMS_SHORT}，通常直接选上方方式 A 即可]"
            )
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
        msg = "Checking VoLTE & SIM status..." if self.lang == "en" else "正在检查手机 VoLTE 与 SIM 状态……"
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
        dlg.title(
            f"实验性 Priv 基带确认（{fw_id}）"
            if self.lang == "zh"
            else f"Experimental Priv Baseband Confirmation ({fw_id})"
        )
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

        body = (
            f"检测到您的 BlackBerry Priv 当前基带为：{fw_id}（{bb_str}）。\n\n"
            "【状态说明（当前未改动任何基带 EFS 项）】\n"
            f"· `{fw_id}` 与已真机实测的 `AAQ289` 同属高通 `MPSS.BO.2.6.2.C2` 分支，已完成离线 5 镜像比对，"
            "内置 `SW_DEFAULT`/`HW_DEFAULT` MCFG 与核心 VoLTE 子系统一致——您无需降刷回 `AAQ289`。\n"
            f"· 但 `{fw_id}` 尚未在真机上实测验收，因此默认处于安全拦截状态。\n\n"
            "【继续前自动执行的安全保护】\n"
            "1. 在写入任何 EFS 项之前，工具将自动把本机原始 `modemst1` / `modemst2` / `fsg` / `fsc` 等分区备份到电脑并校验 SHA-256（若备份失败会立刻中止，零写入）；\n"
            "2. 如激活后不注册或异常，随时可点主界面「卸载并清理基带设置」执行对称回滚（不受 AAQ289 门禁阻断）。\n\n"
            f"若您确认自愿承担实验写入风险，请在下方手动输入完整确认短语：\n{phrase}"
            if self.lang == "zh"
            else f"Detected BlackBerry Priv baseband: {fw_id} ({bb_str}).\n\n"
            "[Status — ZERO EFS items modified so far]\n"
            f"• `{fw_id}` belongs to the same Qualcomm `MPSS.BO.2.6.2.C2` family as live-verified `AAQ289` and passed offline "
            "binary comparison (100% identical embedded `SW_DEFAULT`/`HW_DEFAULT` MCFG and core VoLTE subsystems) — "
            "you do NOT need to downgrade to `AAQ289`.\n"
            f"• However, `{fw_id}` has NOT yet been live-verified on real hardware, so default deployment stays blocked.\n\n"
            "[Mandatory safety steps if you proceed]\n"
            "1. Before touching any EFS item, this tool will automatically pull a SHA-256-verified raw off-device backup of "
            "`modemst1`, `modemst2`, `fsg`, and `fsc` to your PC (aborts with zero writes if backup fails).\n"
            "2. Symmetric rollback remains unconditionally available if needed.\n\n"
            f"To continue experimentally, manually type this exact phrase below:\n{phrase}"
        )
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
            text="备份原始 EFS 并实验开启 VoLTE" if self.lang == "zh" else "Back Up Raw EFS & Run Experimental Enable",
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
            text="取消（保持零写入）" if self.lang == "zh" else "Cancel (Zero Writes)",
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
        dlg.title(
            f"实验性 Passport 版本确认（{dev_lbl}）"
            if self.lang == "zh"
            else f"Experimental Passport Edition Confirmation ({dev_lbl})"
        )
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

        body = (
            f"检测到您的黑莓 Passport 版本代号为：{dev_lbl}（如银色版 oslo / AT&T wichita / 保时捷 keian 等）。\n\n"
            "【状态说明（当前未改动任何基带 EFS 项）】\n"
            f"· `{dev_lbl}` 与已实测的黑版 `wolverine` 共用同款 MSM8974 / `AAB982` 基带架构，但未在作者本地做完整实验室验收，因此归类为实验版本。\n\n"
            "【继续前自动执行的安全保护】\n"
            "1. 先校验手机当前 ROM 与基带（要求 `AAB982` 基带且无冲突旧版 `imsqmidaemon`，不符则零写入拦截）；\n"
            "2. 在写入任何 EFS 项之前，工具将自动把本机原始 `modemst1` / `modemst2` / `fsg` 分区备份到电脑并校验 SHA-256（若备份失败会立刻中止，零写入）；\n"
            "3. 若重启后出现无信号将自动触发回滚，主界面「卸载并清理基带设置」也始终可用。\n\n"
            f"若您确认已插好开通 VoLTE 的 SIM 卡并自愿承担实验写入风险，请在下方手动输入完整确认短语：\n{phrase}"
            if self.lang == "zh"
            else f"Detected BlackBerry Passport edition codename: {dev_lbl} (e.g. Silver Edition oslo / AT&T wichita / Porsche keian).\n\n"
            "[Status — ZERO EFS items modified so far]\n"
            f"• `{dev_lbl}` shares the MSM8974 / `AAB982` baseband architecture with lab-verified `wolverine`, "
            "but has not completed full lab verification on this edition and is therefore treated as experimental.\n\n"
            "[Mandatory safety steps if you proceed]\n"
            "1. Pre-flight check of `AAB982` baseband & zero conflicting legacy `imsqmidaemon` daemons (aborts with zero writes on mismatch);\n"
            "2. Before touching any EFS item, this tool will automatically pull a SHA-256-verified raw off-device backup of "
            "`modemst1`, `modemst2`, and `fsg` to your PC (aborts with zero writes if backup fails);\n"
            "3. Post-reboot radio-loss auto-rollback and manual rollback remain unconditionally available.\n\n"
            f"To continue experimentally, manually type this exact phrase below:\n{phrase}"
        )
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
            text="备份原始 EFS 并开启 VoLTE" if self.lang == "zh" else "Back Up Raw EFS & Enable VoLTE",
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
            text="取消（保持零写入）" if self.lang == "zh" else "Cancel (Zero Writes)",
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
                (
                    f"Your ROM uses its own signing key ({self.device_build_tags}), so Android won't allow overwriting the built-in system VoLTE package.\n\n"
                    "No worries — just use Step 2 -> Option A (Enable Modem VoLTE Only) to use your ROM's built-in VoLTE directly."
                    if self.lang == "en"
                    else f"您的系统使用了作者独立签名（{self.device_build_tags}），Android 不允许用其他签名覆盖系统内置的 VoLTE 应用。\n\n"
                    "无需担心：如果还没开启 VoLTE，请点第 2 步并选择「方式 A：只开启基带 VoLTE」，即可直接使用系统内置版。"
                ),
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
                    nm = fam["name_en"] if self.lang == "en" else fam["name_zh"]
                    st = fam["status_en"] if self.lang == "en" else fam["status_zh"]
                    lines.append(f"* {nm} [{fam['family_id']}]")
                    lines.append(f"  SoC: {fam['soc']} | Codenames: {', '.join(fam['codenames'])}")
                    lines.append(f"  Models: {', '.join(fam['models'])}")
                    lines.append(f"  Status: {st}\n")
                set_panel_text("\n".join(lines))
            else:
                set_panel_text(device_readiness.format_catalog_overview(self.lang))

        def run_live_readonly_check() -> None:
            selected_serial = self._selected_serial()
            btn_probe.configure(state=tk.DISABLED)
            set_panel_text(
                "Running 100% read-only 4-Gate readiness inspection over ADB (zero EFS writes)...\n"
                if self.lang == "en"
                else "正在通过 ADB 执行 100% 只读四门禁适配体检（不开启写操作、零基带写入）……\n"
            )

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
                    rendered = str(audit["formatted_en"] if self.lang == "en" else audit["formatted_zh"])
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
        if self.lang == "zh":
            notices_text = (
                f"Qcom VoLTE 助手 v{APP_VERSION}\n"
                f"官网：{WEBSITE_URL}\n"
                f"GitHub：{GITHUB_URL}\n"
                f"姐妹项目（BB10 原生系统 10.3.3）：{SISTER_URL}\n\n"
                "三步快速开始（已实测：Passport wolverine 32位 & Priv venice 64位；其他机型默认只读保护）：\n"
                "  1. 插入已开通 VoLTE 的手机卡。\n"
                "  2. 打开手机「设置 -> 系统 -> 开发者选项」：\n"
                "       - 打开「USB 调试」\n"
                "       - 打开「Root 身份调试」\n"
                "  3. 用数据线连电脑，在手机上点允许 USB 调试，然后点击「1. 检查状态」->「2. 一键开启 VoLTE」。\n\n"
                "系统已自带 VoLTE（如安卓 12 社区 ROM）怎么办？\n"
                "  · 工具会自动识别版本与当前状态。若已正常通话，无需重复操作；\n"
                "  · 若还没开基带，点第 2 步选「方式 A：只开启基带」最省心；\n"
                "  · 想体验官方最新版 v" + TARGET_IMS_SHORT + "，可随时不动基带平滑升级，不习惯也可不动基带一键切回系统内置版。\n\n"
                "其他高通老旗舰（Galaxy S5 / 小米 4 / 一加 1 / Xperia Z2-Z3 / LG G3 等）：\n"
                "  · 点「机型检测与适配指引」做 100% 只读体检，复制报告发给 AI 助手即可按向导适配。\n\n"
                "源码可见：PolyForm Noncommercial 1.0.0（免费个人/非商业使用）；商业授权请联系：\n"
                f"{COMMERCIAL_EMAIL}（详见 COMMERCIAL-LICENSE.md）。\n"
            )
        else:
            notices_text = (
                f"Qcom VoLTE Helper v{APP_VERSION}\n"
                f"Website: {WEBSITE_URL}\n"
                f"GitHub:  {GITHUB_URL}\n"
                f"Sister Project (BB10 OS 10.3.3): {SISTER_URL}\n\n"
                "Quick 3-Step Start (verified on Passport wolverine 32-bit & Priv venice 64-bit; other editions stay read-only):\n"
                "  1. Insert a VoLTE-enabled SIM card.\n"
                "  2. On your phone, open Settings -> System -> Developer options:\n"
                "       - Turn ON 'Android debugging' (USB debugging)\n"
                "       - Turn ON 'Rooted debugging'\n"
                "  3. Connect via USB, accept the RSA prompt on the phone, then click [1. Check Status] -> [2. Enable VoLTE].\n\n"
                "What if your ROM already includes built-in VoLTE (e.g., community Android 12 ROM)?\n"
                "  • The helper detects it automatically. If VoLTE already works, no action is needed.\n"
                "  • If modem VoLTE isn't enabled yet, click Step 2 -> Option A (Enable Modem Only) for the easiest setup.\n"
                "  • Want official v" + TARGET_IMS_SHORT + "? Switch smoothly with zero modem writes, and switch back anytime.\n\n"
                "Other Legacy Qualcomm Phones (Galaxy S5 klte, Mi 4 cancro, OnePlus One bacon, Xperia Z2/Z3, LG G3):\n"
                "  • Click [Device Check & Porting Guide] for a 100% read-only readiness check, then share it with your AI assistant.\n\n"
                "Source-available: PolyForm Noncommercial 1.0.0 (free personal/noncommercial use); commercial license:\n"
                f"{COMMERCIAL_EMAIL} (see COMMERCIAL-LICENSE.md).\n"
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


def run_self_test(out_json: str) -> int:
    """Offline self-test for CI and PyInstaller Windows EXE validation (never touches connected devices)."""
    enable_windows_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    app = PassportVolteApp(root, auto_refresh_devices=False, headless=True)
    # Exercise all banner/button states in both Chinese and English to catch any format string regression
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
        app.apply_language()
        app.toggle_language()
        app.toggle_language()
    root.update_idletasks()
    payload_info = verify_embedded_payloads()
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
    ap.add_argument("--live-gui-check", default=None, help="Run live Tkinter GUI ADB status check and write JSON report")
    ap.add_argument("--serial", default=None, help="Optional ADB serial for --live-gui-check")
    args, _ = ap.parse_known_args()
    if args.self_test:
        try:
            return run_self_test(args.self_test)
        except Exception as exc:
            err_path = Path(args.self_test).expanduser().resolve()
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
