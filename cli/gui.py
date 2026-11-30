#!/usr/bin/env python3
"""OctoLab Desktop Activator & Health Inspector GUI for the Qcom VoLTE & IMS Stack.

Runs identically:
  - From source (`python cli/gui.py` or `Start-GUI.cmd`)
  - From portable ZIP (`python3 cli/gui.py`)
  - From standalone Windows x64 EXE (`qcom-volte-2.0.0-r1-windows-x64.exe`, with bundled Python/Tk/ADB/Multi-ABI Payloads)

Supports:
  - `--self-test <report.json>` for automated offline build & packaging verification without touching any connected phone
  - `--cli <volte_ctl args...>` to invoke bundled CLI operations (`status`, `deploy`, `upgrade-apk`, `install-manager`, `rollback`) directly from the standalone EXE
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

APP_VERSION = "2.0.0-r1"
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
        "title": f"Qcom VoLTE · 高通双架构（32 位 + 64 位）Android 11 / 12 原生通话栈工具 v{APP_VERSION}",
        "eyebrow": "MULTI-ABI QUALCOMM (MSM8974 ARM32 + MSM8992 ARM64) · ANDROID 11 / 12 · CLEAN-ROOM IMS",
        "headline": "高通老旗舰 Android 11 / 12 原生 4G VoLTE 通话栈",
        "subhead": "已验证：黑莓 Passport wolverine（32位，A11 完整 / A12 内置 IMS）与黑莓 Priv venice（64位，联通+电信通话已测，移动待测）；其他代号默认只读。",
        "lang_btn": "English",
        "web_btn": "官方网站",
        "bb10_btn": "BB10 原生系统项目",
        "github_btn": "GitHub",
        "device_box": "设备与连接",
        "serial_lbl": "ADB 设备：",
        "refresh_devs": "刷新列表",
        "status_box": "当前检测状态",
        "state_idle": "待检测（连接手机并开启 USB 调试后点击“只读检查状态”或“多机型识别与只读体检”）",
        "state_healthy": "VoLTE 栈运行正常（IMS 已注册 + LTE 语音就绪）",
        "state_unhealthy": "已连接设备，但 VoLTE 尚未完成激活或当前 SIM 尚未注册",
        "state_rom_bundled": "已检出 ROM 内置 IMS（可点第 2 步选择「仅写基带 EFS」或「替换重刷官方版」）",
        "state_rom_replaced": "已替换为官方 org.octolab.qcom32ims（ROM 内置包已停用；支持热升级与回滚复原）",
        "state_radio_unavailable": "基带/SIM 未就绪无信号（可执行下方固定基带清理；不保证原值或信号恢复）",
        "actions_box": "操作（已验证 Passport wolverine & Priv venice 支持激活 / 升级 / 回滚；其他 Passport 代号只读，回滚保留）",
        "btn_status": "1. 只读检查状态",
        "btn_deploy": "2. 激活 VoLTE（Passport / Priv）",
        "btn_deploy_rom_bundled": "2. 配置 / 替换重刷 VoLTE（ROM 内置 IMS）",
        "btn_upgrade": "仅升级双架构 IMS 桥接 APK（零写入）",
        "btn_upgrade_rom_bundled": "替换内置 IMS 为官方 APK（零 EFS 写入）",
        "btn_readiness": "多机型识别与只读体检（AI 自助适配）",
        "btn_manager": "安装手机端管理 App（含多机型只读体检）",
        "btn_rollback": "执行对称 / 固定基带清理并卸载",
        "btn_export": "导出脱敏诊断报告",
        "btn_notices": "离线说明与使用许可",
        "log_box": "执行进度与诊断输出（自动隐去手机号/ICCID）",
        "confirm_deploy_title": "确认激活 VoLTE",
        "confirm_deploy_msg": (
            "已验证一台 Passport wolverine（32位）与一台 Priv venice（64位，联通+电信通话已测）。写入基带有风险，请先独立备份并保存在手机之外。即将执行：\n\n"
            "1. 预检 ROM、基带版本（Passport 需 AAB982；Priv 需 AAQ289）并保存 EFS 检查日志（不是可还原的原值备份）；\n"
            "2. 按机型写入对应协同基带配置并执行 EFS_SYNC（Priv 同步配置 WDS profile3 + QMI_DSD + Standalone DCM）；\n"
            "3. 安装双架构 Qcom VoLTE IMS APK v2.11 并写入持久化 CarrierConfig；\n"
            "4. 正常重启并核验注册状态；若符合重启无信号条件，将尝试自动回滚，不保证恢复原值或信号。\n\n"
            "请确认手机已插入开通 VoLTE 的 SIM 卡且当前无正在进行的通话。是否继续？"
        ),
        "rom_choice_title": "检出 ROM 内置 IMS — 请选择处理方式",
        "rom_choice_intro": (
            "检测到当前 ROM 已内置启用中的衍生 IMS 服务（{pkgs}）。\n"
            "为避免双 IMS 争抢 rild_ims0，请先做好独立 EFS 备份，再从以下两种安全模式中选择："
        ),
        "rom_choice_efs_btn": "模式 A（推荐）：仅配置基带 EFS（复用 ROM 内置 IMS）",
        "rom_choice_efs_desc": "不改动系统内置包、不受 release-keys 签名限制；仅写入 Stage 6A 基带配置并重启，适合新机直刷安卓 12 ROM 尚未激活基带。",
        "rom_choice_rep_btn": "模式 B（高阶）：停用内置 IMS 并替换重刷官方版（可回滚）",
        "rom_choice_rep_desc": "不改 /system_ext 分区：停用 ROM 内置包与内置守护脚本 → 先验证安装官方 org.octolab.qcom32ims（失败零 EFS 写入并自动复原）→ 写入 Stage 6A 基带配置并重启；要求 test-keys ROM，回滚可恢复内置包。",
        "rom_choice_cancel": "取消",
        "confirm_replace_apk_title": "确认替换内置 IMS 为官方 APK（零 EFS 写入）",
        "confirm_replace_apk_msg": (
            "即将以【零基带 EFS 写入】方式将 ROM 内置 IMS（{pkgs}）替换为官方双架构 IMS APK v2.11：\n\n"
            "1. 不改动 /system_ext 分区，仅写入托管停用标记并停用内置包；\n"
            "2. 安装官方 org.octolab.qcom32ims（若安装失败将自动重新启用内置包）；\n"
            "3. 写入持久化 CarrierConfig 并正常重启核验（要求 test-keys ROM，可通过回滚复原内置包）。\n\n"
            "是否继续？"
        ),
        "confirm_rollback_title": "确认执行基带清理并卸载",
        "confirm_rollback_msg": (
            "即将清除持久化 CarrierConfig、卸载 IMS 桥接 APK、恢复曾被停用的 ROM 内置 IMS，并按机型规则清理 EFS 项（Priv 同步移除 WDS profile3）后重启；并不保证恢复每机原值。\n\n"
            "是否确认执行回滚？"
        ),
        "busy_msg": "正在执行任务，请等待当前操作完成……",
        "saved_report": "脱敏诊断报告已保存至：\n",
        "readiness_win_title": "高通双架构多机型识别 · 100% 只读四门禁体检 · AI + GitHub 自助适配面板",
        "readiness_run_btn": "对当前连接手机执行 100% 只读四门禁体检",
        "readiness_matrix_btn": "显示支持机型与 AI 适配矩阵",
        "readiness_copy_btn": "复制报告与 AI 适配提示词",
        "readiness_git_btn": "打开 GitHub 仓库（含内置 AI Skill）",
        "readiness_search_lbl": "检索机型/代号：",
        "copied_msg": "已复制到剪贴板！可直接粘贴给 Claude Code / Cursor / Codex / Gemini CLI / Antigravity。",
    },
    "en": {
        "title": f"Qcom VoLTE · Multi-Arch (32-Bit & 64-Bit) Qualcomm Android 11 / 12 IMS Stack v{APP_VERSION}",
        "eyebrow": "MULTI-ABI QUALCOMM (MSM8974 ARM32 + MSM8992 ARM64) · ANDROID 11 / 12 · CLEAN-ROOM IMS",
        "headline": "Clean-Room 4G VoLTE & IMS Stack for Legacy Qualcomm Platforms",
        "subhead": "Verified on Passport wolverine (32-bit, A11/A12) & Priv venice (64-bit, Unicom+Telecom calls verified; Mobile pending); other editions read-only.",
        "lang_btn": "中文",
        "web_btn": "Website",
        "bb10_btn": "Sister Project (BB10 OS)",
        "github_btn": "GitHub",
        "device_box": "Device & USB Connection",
        "serial_lbl": "ADB Device:",
        "refresh_devs": "Refresh",
        "status_box": "Live Telemetry Summary",
        "state_idle": "Ready (Connect device with USB Debugging enabled and click 'Check Status' or 'Device Check')",
        "state_healthy": "VoLTE Stack Healthy (IMS REGISTERED + LTE Voice Ready)",
        "state_unhealthy": "Device connected, but VoLTE is not yet provisioned or registered",
        "state_rom_bundled": "ROM-bundled IMS detected (Step 2 offers EFS-Only or Official Replace)",
        "state_rom_replaced": "Official org.octolab.qcom32ims active (ROM-bundled IMS disabled; upgrades & rollback ready)",
        "state_radio_unavailable": "Cellular radio/SIM unavailable (fixed EFS cleanup is available; original values and signal recovery are not guaranteed)",
        "actions_box": "Operations (Verified Passport wolverine & Priv venice: activate, upgrade, rollback; other Passport editions read-only)",
        "btn_status": "1. Check Status (Read-Only)",
        "btn_deploy": "2. Activate VoLTE (Passport / Priv)",
        "btn_deploy_rom_bundled": "2. Provision / Replace VoLTE (ROM IMS)",
        "btn_upgrade": "Upgrade Multi-ABI IMS APK Only (Zero EFS Writes)",
        "btn_upgrade_rom_bundled": "Replace ROM IMS with Official APK (Zero EFS)",
        "btn_readiness": "Multi-Arch Device Check & AI Porting",
        "btn_manager": "Install Mobile Companion App (with Readiness Check)",
        "btn_rollback": "Run EFS Cleanup & Uninstall",
        "btn_export": "Export Redacted Report",
        "btn_notices": "Guide & License",
        "log_box": "Progress & Redacted Telemetry Log",
        "confirm_deploy_title": "Confirm VoLTE Activation",
        "confirm_deploy_msg": (
            "Verified on one Passport wolverine (32-bit) and one Priv venice (64-bit, Unicom+Telecom calls verified). Modem EFS writes carry risk; make an off-device backup first:\n\n"
            "1. Pre-flight check ROM & baseband (Passport: AAB982; Priv: AAQ289) and save EFS inspection log (not a restorable backup);\n"
            "2. Provision device-specific modem EFS + EFS_SYNC (Priv also configures WDS profile3 + QMI_DSD + Standalone DCM);\n"
            "3. Install Multi-ABI Qcom VoLTE IMS APK v2.11 & apply persistent CarrierConfig overrides;\n"
            "4. Reboot and verify registration; eligible radio loss triggers attempted automatic rollback, without a guarantee of restoring original values.\n\n"
            "Ensure a VoLTE-provisioned SIM card is inserted and no call is active. Continue?"
        ),
        "rom_choice_title": "ROM-Bundled IMS Detected — Choose Safe Mode",
        "rom_choice_intro": (
            "This ROM already includes an active bundled IMS service ({pkgs}).\n"
            "To prevent dual-IMS rild_ims0 contention, make an off-device EFS backup first and pick one safe mode:"
        ),
        "rom_choice_efs_btn": "Mode A (Recommended): Provision Modem EFS Only (Reuse ROM IMS)",
        "rom_choice_efs_desc": "Leaves ROM packages untouched and works even on release-keys ROMs. Runs Stage 6A EFS provisioning + reboot so the built-in IMS can register.",
        "rom_choice_rep_btn": "Mode B (Advanced): Disable ROM IMS & Replace with Official Stack",
        "rom_choice_rep_desc": "Zero /system_ext changes: disables ROM IMS + supervisor, verifies official org.octolab.qcom32ims install BEFORE touching EFS (auto-restores on failure), provisions Stage 6A EFS, and reboots. Requires test-keys; reversible via rollback.",
        "rom_choice_cancel": "Cancel",
        "confirm_replace_apk_title": "Replace ROM IMS with Official APK (Zero EFS Writes)",
        "confirm_replace_apk_msg": (
            "This switches from ROM-bundled IMS ({pkgs}) to official Multi-ABI IMS APK v2.11 with ZERO modem EFS writes:\n\n"
            "1. Leaves /system_ext untouched; disables ROM IMS & managed supervisor flag;\n"
            "2. Installs official org.octolab.qcom32ims (automatically re-enables ROM IMS if install fails);\n"
            "3. Applies persistent CarrierConfig override and reboots to verify (requires test-keys; reversible via rollback).\n\n"
            "Continue?"
        ),
        "confirm_rollback_title": "Confirm EFS Cleanup & Uninstall",
        "confirm_rollback_msg": (
            "This will clear CarrierConfig overrides, uninstall the IMS bridge APK, re-enable any disabled ROM-bundled IMS, clean provisioned EFS items (and Priv WDS profile3) and reboot; original per-device bytes are not guaranteed restored.\n\n"
            "Proceed with cleanup?"
        ),
        "busy_msg": "Working... please keep the USB cable connected.",
        "saved_report": "Redacted diagnostic report saved to:\n",
        "readiness_win_title": "Multi-Arch Qualcomm Catalog · 100% Read-Only 4-Gate Check · AI + GitHub Self-Adaptation",
        "readiness_run_btn": "Run 100% Read-Only 4-Gate Check on Phone",
        "readiness_matrix_btn": "Show Full Qualcomm Device Matrix",
        "readiness_copy_btn": "Copy Report & AI Prompt",
        "readiness_git_btn": "Open GitHub Repo (with AI Skill)",
        "readiness_search_lbl": "Filter model/codename:",
        "copied_msg": "Copied to clipboard! Paste directly into Claude Code / Cursor / Codex / Gemini CLI / Antigravity.",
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


class PassportVolteApp:
    def __init__(self, root: tk.Tk, auto_refresh_devices: bool = True, headless: bool = False):
        self.root = root
        self.headless = headless
        self.lang = "zh"
        self.busy = False
        self.device_write_route = "unknown"
        self.device_profile_id = ""
        self.device_build_tags = ""
        self.rom_bundled_ims = False
        self.rom_bundled_ims_disabled = False
        self.rom_bundled_ims_active_pkgs: list[str] = []
        self.last_result: dict[str, object] | None = None
        self.last_error: str | None = None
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
        self.btn_status.configure(text=self._t("btn_status"))
        self.btn_deploy.configure(text=self._t("btn_deploy_rom_bundled") if self.rom_bundled_ims else self._t("btn_deploy"))
        self.btn_upgrade.configure(text=self._t("btn_upgrade_rom_bundled") if self.rom_bundled_ims else self._t("btn_upgrade"))
        self.btn_readiness.configure(text=self._t("btn_readiness"))
        self.btn_manager.configure(text=self._t("btn_manager"))
        self.btn_rollback.configure(text=self._t("btn_rollback"))
        self.btn_export.configure(text=self._t("btn_export"))
        self.btn_notices.configure(text=self._t("btn_notices"))
        self.lbl_log.configure(text=self._t("log_box"))
        if self.last_result is None and not self.busy:
            self.lbl_status_banner.configure(text=self._t("state_idle"), bg=PALETTE["accent_soft"], fg=PALETTE["accent"])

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
            writable = self.device_write_route == "verified"
            self.btn_deploy.configure(
                text=self._t("btn_deploy_rom_bundled") if self.rom_bundled_ims else self._t("btn_deploy"),
                state=tk.NORMAL if writable else tk.DISABLED,
            )
            self.btn_upgrade.configure(
                text=self._t("btn_upgrade_rom_bundled") if self.rom_bundled_ims else self._t("btn_upgrade"),
                state=tk.NORMAL if writable else tk.DISABLED,
            )
            self.btn_manager.configure(state=tk.NORMAL if writable else tk.DISABLED)
        if flag:
            self.lbl_status_banner.configure(text=self._t("busy_msg"), bg="#fff3cf", fg=PALETTE["warn"])

    def _inspect_selected_identity(self) -> None:
        serial = self._selected_serial()
        self.device_write_route = "unknown"
        self.device_profile_id = ""
        self.device_build_tags = ""
        self.rom_bundled_ims = False
        self.rom_bundled_ims_disabled = False
        self.rom_bundled_ims_active_pkgs = []
        if not self.busy:
            self._set_busy(False)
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
                self.msg_queue.put(("identity", (serial, route, rom_state, build_tags, device, sdk_int, profile_id)))
            except Exception:
                self.msg_queue.put(("identity", (serial, "unknown", {"installed": [], "active": [], "disabled": []}, "", "", 0, "")))

        threading.Thread(target=inspect, daemon=True).start()

    def _append_log(self, line: str) -> None:
        stamp = dt.datetime.now().strftime("%H:%M:%S")
        clean = volte_ctl.sanitize_text(line)
        self.txt_log.insert(tk.END, f"[{stamp}] {clean}\n")
        self.txt_log.see(tk.END)

    def _poll_queue(self) -> None:
        while True:
            try:
                kind, payload = self.msg_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self._append_log(str(payload))
            elif kind == "identity":
                serial, route, rom_state, build_tags, device, sdk_int, profile_id = payload
                if serial == self._selected_serial():
                    self.device_write_route = route
                    self.device_profile_id = str(profile_id or "")
                    self.device_build_tags = str(build_tags or "")
                    active_pkgs = list(rom_state.get("active", [])) if isinstance(rom_state, dict) else []
                    disabled_pkgs = list(rom_state.get("disabled", [])) if isinstance(rom_state, dict) else []
                    self.rom_bundled_ims_active_pkgs = active_pkgs
                    self.rom_bundled_ims = bool(active_pkgs)
                    self.rom_bundled_ims_disabled = bool(disabled_pkgs) and not self.rom_bundled_ims
                    if not self.busy:
                        self._set_busy(False)
                    if route == "experimental":
                        self.lbl_status_banner.configure(text=volte_ctl.EXPERIMENTAL_BANNER + " · Read-only / 只读", bg="#fff3cf", fg=PALETTE["warn"])
                    elif self.rom_bundled_ims and self.last_result is None:
                        self.lbl_status_banner.configure(text=self._t("state_rom_bundled"), bg=PALETTE["accent_soft"], fg=PALETTE["accent"])
                        pkg_txt = ", ".join(active_pkgs)
                        self._append_log(
                            f"[Detect] {device} (SDK {sdk_int}, {self.device_build_tags or 'unknown'}): ROM-bundled IMS active ({pkg_txt}). "
                            "Step 2 supports EFS-only (reuse built-in) OR Replace with official org.octolab.qcom32ims."
                            if self.lang == "en"
                            else f"[检测] 已识别 {device}（SDK {sdk_int}，{self.device_build_tags or '未知签名'}），检出 ROM 内置 IMS（{pkg_txt}）。"
                            "可点「2. 配置 / 替换重刷 VoLTE」选择「仅配置基带 EFS（复用内置）」或「停用内置并替换重刷官方版」。"
                        )
                    elif self.rom_bundled_ims_disabled and self.last_result is None:
                        self.lbl_status_banner.configure(text=self._t("state_rom_replaced"), bg="#e4f5eb", fg=PALETTE["ok"])
            elif kind == "done":
                res = payload if isinstance(payload, dict) else {"result": payload}
                res_ident = res.get("identity")
                if isinstance(res_ident, dict):
                    raw_act = res_ident.get("rom_bundled_ims_packages")
                    raw_dis = res_ident.get("rom_bundled_ims_disabled_packages")
                    self.rom_bundled_ims_active_pkgs = [str(p) for p in raw_act] if isinstance(raw_act, list) else []
                    self.rom_bundled_ims = bool(self.rom_bundled_ims_active_pkgs)
                    self.rom_bundled_ims_disabled = bool(raw_dis) and not self.rom_bundled_ims
                    if res_ident.get("build_tags"):
                        self.device_build_tags = str(res_ident["build_tags"])
                self._set_busy(False)
                self.last_result = res
                self._append_log(json.dumps(res, indent=2, ensure_ascii=False))
                if res.get("radio_unavailable") is True:
                    prefix = (volte_ctl.EXPERIMENTAL_BANNER + " · Read-only / 只读\n"
                              if self.device_write_route == "experimental" else "")
                    self.lbl_status_banner.configure(
                        text=prefix + self._t("state_radio_unavailable"), bg="#fceaea", fg=PALETTE["danger"]
                    )
                    if res.get("recovery_hint"):
                        self._append_log(f"RECOVERY: {res['recovery_hint']}")
                elif self.device_write_route == "experimental":
                    self.lbl_status_banner.configure(
                        text=volte_ctl.EXPERIMENTAL_BANNER + " · Read-only / 只读", bg="#fff3cf", fg=PALETTE["warn"]
                    )
                elif res.get("volte_stack_healthy") is True:
                    self.lbl_status_banner.configure(
                        text=self._t("state_healthy"), bg="#e4f5eb", fg=PALETTE["ok"]
                    )
                elif "volte_stack_healthy" in res:
                    self.lbl_status_banner.configure(
                        text=self._t("state_unhealthy"), bg="#fff3cf", fg=PALETTE["warn"]
                    )
                else:
                    self.lbl_status_banner.configure(
                        text="OK", bg="#e4f5eb", fg=PALETTE["ok"]
                    )
            elif kind == "error":
                self._set_busy(False)
                err_txt = volte_ctl.sanitize_text(str(payload))
                self.last_error = err_txt
                self._append_log(f"ERROR: {err_txt}")
                self.lbl_status_banner.configure(text=f"Error: {err_txt[:72]}", bg="#fceaea", fg=PALETTE["danger"])
                if not self.headless:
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
        """Modal choice dialog when active ROM-bundled IMS (e.g. com.passport.volte) is detected."""
        font_family = "Microsoft YaHei UI" if os.name == "nt" else "Sans"
        choice: dict[str, str | None] = {"value": None}
        pkgs_txt = ", ".join(self.rom_bundled_ims_active_pkgs or list(volte_ctl.ROM_BUNDLED_IMS_PKGS))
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
            text=self._t("rom_choice_intro").format(pkgs=pkgs_txt),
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
                f"\n[Disabled: ROM tags `{self.device_build_tags}` != test-keys]"
                if self.lang == "en"
                else f"\n[当前不可选：ROM 签名为 `{self.device_build_tags}` 非 test-keys，请使用模式 A]"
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

    def on_status(self) -> None:
        self._run_bg(lambda adb, prog: (prog("Querying Qcom VoLTE / QMI_IMSA / ImsResolver state..."), volte_ctl.query_live_volte_status(adb))[1])

    def _resolve_device_provisioner_pair(self) -> tuple[Path, Path | None]:
        if self.device_profile_id == volte_ctl.PROFILE_VENICE_ID:
            return (
                volte_ctl.resolve_artifact(None, "venice_efs_provision_arm64"),
                volte_ctl.resolve_artifact(None, "venice_qmi_ctl_arm64"),
            )
        return (
            volte_ctl.resolve_artifact(None, "pp_regconfig_provision_v6", "build/regconfig-provision-v6/*/pp_regconfig_provision_v6"),
            None,
        )

    def on_deploy(self) -> None:
        prov, qmi_ctl = self._resolve_device_provisioner_pair()
        if self.rom_bundled_ims:
            picked = self._choose_rom_bundled_deploy_mode()
            if picked == "efs_only":
                self._run_bg(lambda adb, prog: volte_ctl.run_deploy_flow(adb, None, prov, on_progress=prog, efs_only=True, qmi_ctl_path=qmi_ctl))
            elif picked == "replace":
                apk = volte_ctl.resolve_artifact(None, "Qcom32VolteIms.apk")
                self._run_bg(
                    lambda adb, prog: volte_ctl.run_deploy_flow(
                        adb, apk, prov, on_progress=prog, replace_rom_bundled_ims=True, qmi_ctl_path=qmi_ctl
                    )
                )
            return
        if not messagebox.askyesno(self._t("confirm_deploy_title"), self._t("confirm_deploy_msg")):
            return
        apk = volte_ctl.resolve_artifact(None, "Qcom32VolteIms.apk")
        self._run_bg(lambda adb, prog: volte_ctl.run_deploy_flow(adb, apk, prov, on_progress=prog, qmi_ctl_path=qmi_ctl))

    def on_upgrade_apk(self) -> None:
        apk = volte_ctl.resolve_artifact(None, "Qcom32VolteIms.apk")
        if self.rom_bundled_ims:
            pkgs_txt = ", ".join(self.rom_bundled_ims_active_pkgs or list(volte_ctl.ROM_BUNDLED_IMS_PKGS))
            if not messagebox.askyesno(
                self._t("confirm_replace_apk_title"),
                self._t("confirm_replace_apk_msg").format(pkgs=pkgs_txt),
            ):
                return
            self._run_bg(
                lambda adb, prog: volte_ctl.run_upgrade_apk_flow(
                    adb, apk, do_reboot=True, on_progress=prog, replace_rom_bundled_ims=True
                )
            )
            return
        self._run_bg(lambda adb, prog: volte_ctl.run_upgrade_apk_flow(adb, apk, do_reboot=False, on_progress=prog))

    def on_install_manager(self) -> None:
        mgr = volte_ctl.resolve_artifact(None, "Qcom32VolteManager.apk")
        self._run_bg(lambda adb, prog: volte_ctl.run_install_manager_flow(adb, mgr, on_progress=prog))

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

            def _probe_worker() -> None:
                try:
                    adb = volte_ctl.AdbClient(volte_ctl.resolve_adb(None), selected_serial)
                    audit = device_readiness.run_readonly_readiness_audit(adb)
                    rendered = str(audit["formatted_en"] if self.lang == "en" else audit["formatted_zh"])
                    win.after(
                        0,
                        lambda: (
                            btn_probe.configure(state=tk.NORMAL),
                            set_panel_text(rendered),
                            self._append_log(rendered),
                        ),
                    )
                except Exception as exc:
                    err_msg = volte_ctl.sanitize_text(str(exc))
                    fallback = (
                        f"[ADB Read-Only Check Error]: {err_msg}\n\n"
                        + device_readiness.format_catalog_overview(self.lang)
                    )
                    win.after(0, lambda: (btn_probe.configure(state=tk.NORMAL), set_panel_text(fallback)))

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
        prov, qmi_ctl = self._resolve_device_provisioner_pair()
        self._run_bg(lambda adb, prog: volte_ctl.run_rollback_flow(adb, prov, on_progress=prog, qmi_ctl_path=qmi_ctl))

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
        notices_text = (
            f"Qcom VoLTE & IMS Stack v{APP_VERSION}\n"
            f"Website: {WEBSITE_URL}\n"
            f"GitHub:  {GITHUB_URL}\n"
            f"Sister Project (BB10 OS 10.3.3): {SISTER_URL}\n\n"
            "Quick Steps (verified on Passport wolverine 32-bit & Priv venice 64-bit; other Passport editions read-only by default):\n"
            "  1. Insert a VoLTE-enabled SIM card into your LineageOS 18.1 / 19.1 (Android 11 / 12) device.\n"
            "  2. Open Settings -> System -> Developer options:\n"
            "       - Enable 'Android debugging' (USB debugging)\n"
            "       - Set 'Rooted debugging' ON\n"
            "  3. Connect via USB, accept the RSA prompt on the phone, and click:\n"
            "       [1. Check Status] -> [2. Activate VoLTE].\n"
            "  4. Other Legacy Qualcomm Phones (Galaxy S5 klte, Mi 4 cancro, OnePlus One bacon, Xperia Z2/Z3, LG G3):\n"
            "       - Click [Multi-Arch Device Check & AI Porting] for a 100% read-only 4-Gate readiness report.\n"
            f"       - Clone {GITHUB_URL} and open it in Claude Code / Cursor / Codex / Gemini CLI / Antigravity\n"
            "         (uses the built-in `.agents/skills/qcom-volte/` AI Skill to adapt your model safely).\n\n"
            "Source-available: PolyForm Noncommercial 1.0.0; commercial license available.\n"
            "源码可见：PolyForm Noncommercial 1.0.0 + 商业授权。\n"
            f"See COMMERCIAL-LICENSE.md / {COMMERCIAL_EMAIL}.\n"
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
