#!/usr/bin/env python3
"""Standalone deployment, health-status, APK upgrade, companion-app install, and factory-rollback CLI
for the Qcom VoLTE & IMS Stack (32-bit & 64-bit legacy Qualcomm platforms on Android 11 / 12; verified
device profiles: BlackBerry Passport `wolverine` / `MSM8974` on LineageOS 18.1 / 19.1, and BlackBerry
Priv `venice` / `MSM8992` on LineageOS 18.1).

Works identically in the research monorepo, standalone source-available export, portable ZIP,
and PyInstaller single-file Windows EXE (`zero` third-party Python dependencies).

Commands:
  python3 cli/volte_ctl.py self-test        # Run offline parser, profile-guard, catalog & PII-redaction unit tests
  python3 cli/volte_ctl.py status           # Read-only live VoLTE / QMI_IMSA / ImsResolver health check
  python3 cli/volte_ctl.py inspect-device   # 100% read-only 4-Gate readiness check + AI & GitHub self-porting guide
  python3 cli/volte_ctl.py list-models      # List verified devices and candidate Qualcomm families
  python3 cli/volte_ctl.py deploy           # Guarded modem EFS provisioning + APK install + reboot verification
  python3 cli/volte_ctl.py prepare-oslo-rom # Inspect or prepare the tested Silver Edition ROM
  python3 cli/volte_ctl.py upgrade-apk      # Zero-EFS-write in-place APK upgrade + optional reboot verification
  python3 cli/volte_ctl.py install-manager  # Install optional on-device companion app (Qcom32VolteManager.apk)
  python3 cli/volte_ctl.py rollback         # Fixed EFS cleanup + APK uninstall + reboot (not original-byte restoration)
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Callable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import device_readiness  # noqa: E402
import oslo_rom  # noqa: E402

FROZEN_ROOT: Path | None = (
    Path(getattr(sys, "_MEIPASS"))
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
    else None
)
REPO_ROOT = FROZEN_ROOT if FROZEN_ROOT is not None else Path(__file__).resolve().parents[1]

IMS_PKG = "org.octolab.qcom32ims"
LEGACY_IMS_PKG = "org.passport.volteims"
ROM_BUNDLED_IMS_PKGS: tuple[str, ...] = ("com.passport.volte",)
ROM_IMS_SUPERVISOR_DISABLE_FLAG = "/data/local/tmp/volte-dual-v6.disabled"
ROM_IMS_SUPERVISOR_MARKER = "# Managed by Qcom32 VoLTE replace-rom-bundled-ims"
ROM_IMS_SUPERVISOR_SERVICE = "vendor.passport_ims_v165_supervisor"
SUPPORTED_ANDROID_SDKS: tuple[int, ...] = (30, 31, 32)
MANAGER_PKG = "org.octolab.qcom32volte"
LEGACY_MANAGER_PKG = "org.passport.voltemanager"

IMS_SERVICE = f"{IMS_PKG}/.Qcom32VolteImsService"
LEGACY_IMS_SERVICE = f"{LEGACY_IMS_PKG}/.PassportVolteImsService"
IMS_ADMIN_RECEIVER = f"{IMS_PKG}/.VolteAdminReceiver"
IMS_ADMIN_ACTION = "org.octolab.qcom32ims.ACTION_ADMIN"
LEGACY_ADMIN_RECEIVER = f"{LEGACY_IMS_PKG}/.VolteAdminReceiver"
LEGACY_ADMIN_ACTION = "org.passport.volteims.ACTION_ADMIN"

REMOTE_TMP_PROVISIONER = "/data/local/tmp/pp_regconfig_provision_v6"
REMOTE_TMP_VENICE_PROVISIONER = "/data/local/tmp/venice_efs_provision_arm64"
REMOTE_TMP_VENICE_QMI_CTL = "/data/local/tmp/venice_qmi_ctl_arm64"
PROFILE_VENICE_ID = "blackberry-priv-venice"
EXPECTED_VERSION = "2.16-qcom32-volte"
TARGET_IMS_SHORT = EXPECTED_VERSION.split("-", 1)[0]

PII_REDACT_RE = re.compile(r"\b\d{11,20}\b")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sanitize_text(text: str) -> str:
    return PII_REDACT_RE.sub("<REDACTED_DIGITS>", text)


def emit_json(payload: dict[str, object], out_json: str | None = None) -> None:
    rendered = json.dumps(payload, indent=2, ensure_ascii=False)
    if out_json:
        out_path = Path(out_json).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
    if sys.stdout is not None:
        print(rendered)


def persistent_backup_root() -> Path:
    """Store inspection and operation logs in a persistent location for frozen EXEs."""
    if FROZEN_ROOT is not None:
        if os.name == "nt":
            base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
            target = base / "qcom32-volte" / "backups"
        elif sys.platform == "darwin":
            target = Path.home() / "Library/Application Support/qcom32-volte/backups"
        else:
            target = Path.home() / ".local/share/qcom32-volte/backups"
    else:
        target = REPO_ROOT / "private"
    target.mkdir(parents=True, exist_ok=True)
    return target


def load_device_profiles() -> list[dict[str, object]]:
    profiles: list[dict[str, object]] = []
    dev_dir = REPO_ROOT / "devices"
    if dev_dir.is_dir():
        for p in sorted(dev_dir.glob("*/profile.json")):
            profiles.append(json.loads(p.read_text(encoding="utf-8")))
    return profiles


def match_device_profile(device: str, model: str, sdk_int: int, *, experimental: bool = False) -> dict[str, object] | None:
    dev_norm = device.strip().lower()
    mod_norm = model.strip().lower()
    for prof in load_device_profiles():
        if prof.get("status") != "verified":
            continue
        m = prof.get("match", {})
        if not isinstance(m, dict):
            continue
        raw_sdks = m.get("supported_android_sdks")
        allowed_sdks = (
            {int(x) for x in raw_sdks}
            if isinstance(raw_sdks, list) and raw_sdks
            else {int(m.get("android_sdk", 30))}
        )
        if sdk_int not in allowed_sdks:
            continue
        raw_devs = m.get("experimental_unverified_device_props" if experimental else "ro_product_device_aliases")
        dev_aliases = (
            [str(x).strip().lower() for x in raw_devs if str(x).strip()]
            if isinstance(raw_devs, list) and raw_devs
            else ([] if experimental else [str(m.get("ro_product_device", "")).strip().lower()])
        )
        raw_mods = m.get("ro_product_model_aliases")
        mod_aliases = (
            [str(x).strip().lower() for x in raw_mods if str(x).strip()]
            if isinstance(raw_mods, list) and raw_mods
            else [str(m.get("ro_product_model_contains", "")).strip().lower()]
        )
        dev_ok = dev_norm in dev_aliases
        mod_ok = any(tok and tok in mod_norm for tok in mod_aliases)
        if dev_ok and mod_ok:
            return prof
    return None


def match_verified_profile(device: str, model: str, sdk_int: int) -> dict[str, object] | None:
    return match_device_profile(device, model, sdk_int)


EXPERIMENTAL_BANNER = "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证"
EXPERIMENTAL_CONFIRMATION = "I UNDERSTAND UNVERIFIED BASEBAND WRITE"


def authorize_device_operation(
    identity: dict[str, object],
    operation: str,
    *,
    experimental: bool = False,
    acknowledged: bool = False,
    rom_bundled_mode: str = "block",
    allow_custom_signed_apk: bool = False,
) -> None:
    if rom_bundled_mode not in ("block", "efs-only", "replace"):
        raise ValueError(f"Unsupported rom_bundled_mode: {rom_bundled_mode!r}")
    verified = identity.get("verified_efs_profile") is True
    unverified = identity.get("experimental_unverified_edition") is True
    raw_bundled = identity.get("rom_bundled_ims_packages")
    bundled_pkgs = [str(p) for p in raw_bundled] if isinstance(raw_bundled, list) else []
    rom_bundled = bool(identity.get("rom_bundled_ims_present")) or bool(bundled_pkgs)
    official_sys_preinstalled = bool(identity.get("official_ims_system_preinstalled"))
    if operation in ("rollback", "restore-rom-ims"):
        if verified or unverified:
            return
        raise RuntimeError(
            "Operation refused: this device does not match a recognized BlackBerry Passport or Priv profile on Android 11 / 12."
        )
    if operation in ("deploy", "upgrade") and rom_bundled:
        pkg_list = ", ".join(bundled_pkgs) if bundled_pkgs else ", ".join(ROM_BUNDLED_IMS_PKGS)
        if rom_bundled_mode == "block":
            raise RuntimeError(
                f"Your ROM already includes built-in VoLTE IMS ({pkg_list}), so standalone {operation} was paused (ZERO EFS items modified) "
                "to avoid running two IMS services at once. Pick one safe option:\n"
                "  1) `deploy --efs-only` — enable modem VoLTE only and keep your ROM's built-in IMS (recommended, works on any ROM signature);\n"
                "  2) `deploy --replace-rom-bundled-ims` or `upgrade-apk --replace-rom-bundled-ims` — safely pause the built-in IMS and switch to official org.octolab.qcom32ims (requires test-keys; reversible via `restore-rom-ims` or `rollback`). / "
                f"检测到当前系统已内置 VoLTE 服务（{pkg_list}），已暂停直接叠装（未改动基带）以免两个 VoLTE 服务互相冲突。请选择以下任一安全方式：\n"
                "  1）`deploy --efs-only`：仅开启基带 VoLTE，继续使用系统内置版本（推荐，不挑系统签名）；\n"
                "  2）`deploy --replace-rom-bundled-ims` 或 `upgrade-apk --replace-rom-bundled-ims`：自动暂停系统内置版并切换为官方新版（需 test-keys，之后随时可用 `restore-rom-ims` 无损切回）。"
            )
        if rom_bundled_mode == "efs-only" and operation != "deploy":
            raise RuntimeError("`--efs-only` mode is only valid for `deploy`.")
        if rom_bundled_mode == "replace" and not allow_custom_signed_apk:
            build_tags = str(identity.get("build_tags") or "").strip()
            if build_tags and "test-keys" not in build_tags.lower():
                raise RuntimeError(
                    f"Cannot install the prebuilt official APK on this ROM (ZERO EFS items modified; {pkg_list} untouched): "
                    f"this ROM uses custom signing (`{build_tags}`) instead of `test-keys`. "
                    "Use `deploy --efs-only` to enable modem VoLTE and keep your ROM's built-in IMS, or pass a ROM-signed APK via `--apk`. / "
                    f"当前系统使用独立签名（`{build_tags}`），不支持直接覆盖安装官方预编译包（未改动基带，也未停用 {pkg_list}）。"
                    "请改选「仅开启基带 VoLTE（沿用系统内置）」模式（`deploy --efs-only`），或传入该 ROM 密钥重签后的 `--apk`。"
                )
    if operation in ("deploy", "upgrade") and official_sys_preinstalled and rom_bundled_mode != "efs-only" and not allow_custom_signed_apk:
        build_tags = str(identity.get("build_tags") or "").strip()
        if build_tags and "test-keys" not in build_tags.lower():
            raise RuntimeError(
                f"Your ROM already integrates the official org.octolab.qcom32ims package with custom signing (`{build_tags}`), "
                "so the prebuilt test-keys APK cannot overwrite it (ZERO EFS items modified). "
                "Use `deploy --efs-only` to enable modem VoLTE and keep your ROM's integrated official IMS, or pass a ROM-signed APK via `--apk`. / "
                f"检测到当前系统已原生集成官方 VoLTE 服务且采用独立签名（`{build_tags}`），无需也无法覆盖安装预编译包（未改动基带）。"
                "请改用「仅开启基带 VoLTE」（`deploy --efs-only`）继续使用系统原生集成版，或传入匹配签名的 `--apk`。"
            )
    if operation == "deploy":
        if verified or (unverified and experimental and acknowledged):
            return
        if unverified:
            raise RuntimeError(EXPERIMENTAL_BANNER + "\nBaseband write refused: both --experimental-unverified-edition and typed confirmation (or --i-understand-unverified-baseband-write) are required.")
        raise RuntimeError("Baseband write refused: no verified Passport or Priv profile matches this device.")
    if operation in ("upgrade", "install-manager"):
        if verified or (unverified and experimental):
            return
        if unverified:
            raise RuntimeError(EXPERIMENTAL_BANNER + "\nThis edition is read-only by default; pass --experimental-unverified-edition for zero-EFS APK upgrade/manager install, or use status / inspect-device / rollback.")
        raise RuntimeError(f"Operation `{operation}` refused: this device does not match a recognized BlackBerry Passport or Priv profile on Android 11 / 12.")
    if unverified:
        raise RuntimeError(EXPERIMENTAL_BANNER + "\nThis edition is read-only; use status or inspect-device. Rollback remains available.")


def confirm_experimental_write(explicit: bool, acknowledged: bool, *,
                               is_tty: bool, read_confirmation: Callable[[str], str] = input) -> bool:
    if not explicit:
        return False
    if acknowledged:
        return True
    if not is_tty:
        raise RuntimeError("Non-interactive experimental write requires --i-understand-unverified-baseband-write.")
    try:
        return read_confirmation(f"Type {EXPERIMENTAL_CONFIRMATION} to continue: ").strip() == EXPERIMENTAL_CONFIRMATION
    except EOFError:
        return False


def parse_service_dump(raw: str) -> dict[str, object]:
    present = ("QCOM32_VOLTE_IMS_V1" in raw) or ("PASSPORT_VOLTE_IMS_V1" in raw)
    version = None
    ril_connected = "rilConnected=true" in raw
    voice_ready = "voiceImsReady=true" in raw
    feature_ready = "featureReadyCalled=true" in raw
    pub_reg = None
    for line in raw.splitlines():
        s = line.strip()
        if s.startswith("version="):
            version = s.split("=", 1)[1].strip()
        m = re.search(r"publishedFrameworkReg=(-?\d+)", s)
        if m:
            pub_reg = int(m.group(1))
    return {
        "present": present,
        "version": version,
        "ril_connected": ril_connected,
        "voice_ims_ready": voice_ready,
        "feature_ready": feature_ready,
        "published_framework_reg": pub_reg,
    }


def parse_qmi_probe(raw: str) -> dict[str, int | None]:
    def grab(key: str) -> int | None:
        m_json = re.search(rf'"{re.escape(key)}"\s*:\s*(-?\d+)', raw)
        if m_json:
            return int(m_json.group(1))
        m_kv = re.search(rf"\b{re.escape(key)}=(-?\d+)", raw)
        return int(m_kv.group(1)) if m_kv else None

    return {
        "pdp_connected": grab("pdp_connected"),
        "reg_status": grab("reg_status"),
        "legacy_reg": grab("legacy_reg"),
        "voip": grab("voip"),
        "voip_rat": grab("voip_rat"),
    }


def parse_status_provider_bundle(raw: str) -> dict[str, object]:
    if not raw or "Bundle[{" not in raw:
        return {"present": False}
    has_fields = any(tok in raw for tok in ("ril_connected=", "volte_healthy=", "published_framework_reg=", "version="))
    if not has_fields:
        return {"present": False}
    ver_m = re.search(r"\bversion=([^,\}\]\s]+)", raw)
    pub_m = re.search(r"\bpublished_framework_reg=(-?\d+)", raw)
    return {
        "present": True,
        "version": ver_m.group(1) if ver_m else None,
        "ril_connected": bool(re.search(r"\bril_connected=true\b", raw)),
        "voice_ims_ready": bool(re.search(r"\bvoice_ims_ready=true\b", raw)),
        "feature_ready": bool(re.search(r"\bfeature_ready=true\b", raw)),
        "published_framework_reg": int(pub_m.group(1)) if pub_m else None,
    }


def detect_rom_bundled_ims_state(adb: AdbClient) -> dict[str, list[str]]:
    installed: list[str] = []
    for pkg in ROM_BUNDLED_IMS_PKGS:
        out = adb.shell(f"pm path {pkg}", timeout=10, check=False).strip()
        if out.startswith("package:"):
            installed.append(pkg)
    disabled_set: set[str] = set()
    if installed:
        dis_raw = adb.shell("pm list packages -d", timeout=10, check=False)
        for line in dis_raw.splitlines():
            s = line.strip()
            if s.startswith("package:"):
                disabled_set.add(s[len("package:"):].strip())
    active = [p for p in installed if p not in disabled_set]
    disabled = [p for p in installed if p in disabled_set]
    return {"installed": installed, "active": active, "disabled": disabled}


SYSTEM_APK_PREFIXES = ("/system/", "/system_ext/", "/product/", "/vendor/")


def is_system_apk_path(path_line: str) -> bool:
    clean = path_line.strip()
    if clean.startswith("package:"):
        clean = clean[len("package:"):].strip()
    return clean.startswith(SYSTEM_APK_PREFIXES)


def extract_package_version_name(dumpsys_pkg: str) -> str:
    m = re.search(r"\bversionName=([^\s]+)", dumpsys_pkg or "")
    return m.group(1).strip() if m else ""


def format_short_ims_version(raw_ver: str | None) -> str:
    s = (raw_ver or "").strip()
    if not s:
        return ""
    if "-" in s:
        return s.split("-", 1)[0]
    return s


def detect_ims_installation_state(adb: AdbClient, rom_bundled_state: dict[str, list[str]] | None = None) -> dict[str, object]:
    """Detect whether official org.octolab.qcom32ims is preinstalled in ROM system partitions or standalone,
    alongside any ROM-bundled fork (e.g. com.passport.volte) and their installed versions."""
    bundled = rom_bundled_state if rom_bundled_state is not None else detect_rom_bundled_ims_state(adb)
    official_paths_raw = adb.shell(f"pm path {IMS_PKG}", timeout=10, check=False).strip()
    official_paths = [
        ln.strip()[len("package:"):].strip()
        for ln in official_paths_raw.splitlines()
        if ln.strip().startswith("package:")
    ]
    official_installed = bool(official_paths)
    official_system = any(is_system_apk_path(p) for p in official_paths)
    official_user_overlay = any(p.startswith("/data/") for p in official_paths)

    official_ver = ""
    if official_installed:
        dump_off = adb.shell(f"dumpsys package {IMS_PKG} | grep -m1 versionName=", timeout=12, check=False)
        official_ver = extract_package_version_name(dump_off)

    bundled_ver = ""
    bundled_ver_pkg = (bundled["active"][0] if bundled["active"] else (bundled["installed"][0] if bundled["installed"] else ""))
    if bundled_ver_pkg:
        dump_b = adb.shell(f"dumpsys package {bundled_ver_pkg} | grep -m1 versionName=", timeout=12, check=False)
        bundled_ver = extract_package_version_name(dump_b)

    if bundled["active"]:
        kind = "rom_bundled_fork"
    elif official_installed and bundled["disabled"]:
        kind = "official_replaced_fork"
    elif official_system:
        kind = "rom_official_system"
    elif official_installed:
        kind = "standalone_official"
    else:
        kind = "none"

    return {
        "official_ims_installed": official_installed,
        "official_ims_system_preinstalled": official_system,
        "official_ims_user_overlay": official_user_overlay,
        "official_ims_version": official_ver,
        "rom_bundled_ims_version": bundled_ver,
        "ims_install_kind": kind,
    }


def detect_rom_bundled_ims(adb: AdbClient) -> list[str]:
    """Return currently active (enabled) ROM-bundled IMS packages."""
    return detect_rom_bundled_ims_state(adb)["active"]


def _read_pkg_restrictions_mtime(adb: AdbClient) -> str:
    val = adb.shell(
        "stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true",
        timeout=10,
        check=False,
    ).strip()
    return val if val.isdigit() else ""


def _wait_for_pkg_restrictions_flush(adb: AdbClient, before_mtime: str, timeout_sec: float = 12.0) -> None:
    """Wait for PackageManagerService's 10s delayed WRITE_PACKAGE_RESTRICTIONS flush before adb reboot."""
    if not before_mtime:
        return
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        cur = _read_pkg_restrictions_mtime(adb)
        if cur and cur != before_mtime:
            break
        time.sleep(0.5)
    adb.shell("sync", timeout=15, check=False)


def disable_rom_bundled_ims_for_replace(adb: AdbClient, active_pkgs: list[str]) -> dict[str, object]:
    """Non-destructively disable ROM-bundled IMS packages and any known ROM IMS supervisor before installing official IMS.
    Never remounts or modifies `/system_ext` or `/vendor`; fully reversible via `restore_rom_bundled_ims_packages()`.
    """
    if not active_pkgs:
        return {"disabled_packages": [], "created_supervisor_disable_flag": False}

    flag_existed = adb.shell(
        f"test -e {ROM_IMS_SUPERVISOR_DISABLE_FLAG} && echo YES || echo NO",
        timeout=10,
        check=False,
    ).strip() == "YES"
    created_flag = False
    if not flag_existed:
        adb.shell(
            f"printf '%s\\n' '{ROM_IMS_SUPERVISOR_MARKER}' > {ROM_IMS_SUPERVISOR_DISABLE_FLAG} "
            f"&& chmod 0644 {ROM_IMS_SUPERVISOR_DISABLE_FLAG} && sync",
            timeout=15,
            check=True,
        )
        created_flag = True

    adb.shell(f"stop {ROM_IMS_SUPERVISOR_SERVICE} 2>/dev/null || true", timeout=15, check=False)

    before_mtime = _read_pkg_restrictions_mtime(adb)
    disabled_now: list[str] = []
    try:
        for pkg in active_pkgs:
            adb.shell(
                f"am broadcast -n {pkg}/.VolteAdminReceiver -a {pkg}.ACTION_ADMIN "
                "--es op clear_override --es cmd clear_override --include-stopped-packages 2>/dev/null || true",
                timeout=20,
                check=False,
            )
            adb.shell(
                f"rm -f /data/user_de/0/com.android.phone/files/carrierconfig-{pkg}-*.xml "
                "/data/user_de/0/com.android.phone/files/*override*.xml && sync",
                timeout=15,
                check=False,
            )
            adb.shell(f"pm disable-user --user 0 {pkg}", timeout=20, check=True)
            disabled_now.append(pkg)
        dis_check = detect_rom_bundled_ims_state(adb)
        still_active = [p for p in active_pkgs if p in dis_check["active"]]
        if still_active:
            raise RuntimeError(f"Failed to disable ROM-bundled IMS package(s): {', '.join(still_active)}")
        _wait_for_pkg_restrictions_flush(adb, before_mtime)
    except Exception:
        restore_rom_bundled_ims_packages(adb, disabled_now, remove_managed_supervisor_flag=created_flag)
        raise

    return {
        "disabled_packages": disabled_now,
        "created_supervisor_disable_flag": created_flag,
    }


def restore_rom_bundled_ims_packages(
    adb: AdbClient,
    pkgs: list[str],
    *,
    remove_managed_supervisor_flag: bool = True,
) -> list[str]:
    """Re-enable previously disabled ROM-bundled IMS packages and remove our managed supervisor disable flag."""
    before_mtime = _read_pkg_restrictions_mtime(adb) if pkgs else ""
    restored: list[str] = []
    for pkg in pkgs:
        rc1 = adb.shell(f"pm enable --user 0 {pkg} 2>&1 || pm enable {pkg} 2>&1 || true", timeout=20, check=False)
        if "enabled" in rc1.lower() or pkg not in detect_rom_bundled_ims_state(adb)["disabled"]:
            restored.append(pkg)
    if restored:
        _wait_for_pkg_restrictions_flush(adb, before_mtime)
    if remove_managed_supervisor_flag:
        adb.shell(
            f"if [ -f {ROM_IMS_SUPERVISOR_DISABLE_FLAG} ] && grep -q 'Qcom32 VoLTE' {ROM_IMS_SUPERVISOR_DISABLE_FLAG} 2>/dev/null; then "
            f"rm -f {ROM_IMS_SUPERVISOR_DISABLE_FLAG} && sync; fi",
            timeout=15,
            check=False,
        )
    return restored


def parse_package_stopped(dumpsys_pkg: str) -> bool | None:
    m = re.search(r"\bstopped=(true|false)\b", dumpsys_pkg)
    if not m:
        return None
    return m.group(1) == "true"


def subprocess_no_window_kwargs() -> dict[str, object]:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


class AdbClient:
    def __init__(self, adb_bin: str, serial: str | None = None):
        self.adb_bin = adb_bin
        self.serial = serial

    def _base_cmd(self) -> list[str]:
        cmd = [self.adb_bin]
        if self.serial:
            cmd.extend(["-s", self.serial])
        return cmd

    def run(self, args: list[str], timeout: int = 60, check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [*self._base_cmd(), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **subprocess_no_window_kwargs(),
        )
        if check and proc.returncode != 0:
            raise RuntimeError(
                f"adb {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return proc

    def list_devices(self) -> list[tuple[str, str]]:
        out = subprocess.run(
            [self.adb_bin, "devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            **subprocess_no_window_kwargs(),
        ).stdout
        devices: list[tuple[str, str]] = []
        for line in out.splitlines():
            s = line.strip()
            if not s or s.startswith("List of devices") or s.startswith("*"):
                continue
            parts = s.split()
            if len(parts) >= 2:
                devices.append((parts[0], parts[1]))
        return devices

    def shell(self, cmd: str, timeout: int = 60, check: bool = True) -> str:
        return self.run(["shell", cmd], timeout=timeout, check=check).stdout

    def ensure_root(self) -> None:
        uid_out = self.shell("id -u", check=False).strip()
        if uid_out != "0":
            self.run(["root"], timeout=30, check=True)
            time.sleep(2.0)
            self.run(["wait-for-device"], timeout=30, check=True)
            uid_out = self.shell("id -u", check=True).strip()
        if uid_out != "0":
            raise RuntimeError(
                f"ADB shell is UID {uid_out!r}, expected UID 0 (root). "
                "Enable Developer Options -> Rooted debugging on LineageOS 18.1 / 19.1."
            )

    def wait_after_reboot(self, old_boot_id: str, timeout_sec: int = 180) -> str:
        self.run(["reboot"], timeout=30, check=True)
        time.sleep(8.0)
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            step_timeout = max(5, int(min(30.0, max(5.0, deadline - time.time()))))
            try:
                w = self.run(["wait-for-device"], timeout=step_timeout, check=False)
            except subprocess.TimeoutExpired:
                continue
            if w.returncode == 0:
                try:
                    boot_done = self.shell("getprop sys.boot_completed", timeout=15, check=False).strip()
                    new_boot = self.shell("cat /proc/sys/kernel/random/boot_id", timeout=15, check=False).strip()
                except subprocess.TimeoutExpired:
                    time.sleep(3.0)
                    continue
                if boot_done == "1" and new_boot and new_boot != old_boot_id:
                    return new_boot
            time.sleep(3.0)
        raise TimeoutError("Timed out waiting for device to complete normal reboot")


def resolve_adb(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    exe_name = "adb.exe" if os.name == "nt" else "adb"
    candidates = [
        REPO_ROOT / "vendor/platform-tools" / exe_name,
        REPO_ROOT / "payloads/platform-tools" / exe_name,
        REPO_ROOT / "private/platform-tools" / exe_name,
        REPO_ROOT / "private/toolchain/platform-tools" / exe_name,
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand.resolve())
    hit = shutil.which("adb")
    if hit:
        return hit
    raise FileNotFoundError("Could not find `adb`. Install Android platform-tools, use the Windows EXE, or pass --adb.")


def resolve_artifact(explicit: str | None, release_name: str, fallback_glob: str | None = None) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Artifact not found: {p}")
        return p
    for subdir in ("payloads", "build/release"):
        cand = REPO_ROOT / subdir / release_name
        if cand.is_file():
            return cand.resolve()
    if fallback_glob:
        matches = sorted(REPO_ROOT.glob(fallback_glob))
        if matches:
            return matches[-1].resolve()
    raise FileNotFoundError(
        f"Missing built artifact `{release_name}`. Run `python3 cli/build_all.py` first or use a prebuilt release package."
    )


def validate_selinux_mode(selinux: str) -> str | None:
    mode = selinux.strip()
    if mode == "Enforcing":
        return None
    if mode == "Permissive":
        return (
            "Device kernel is running SELinux Permissive "
            "(official LineageOS builds use Enforcing; Qcom VoLTE never lowers SELinux mode)."
        )
    raise RuntimeError(f"Unexpected SELinux mode {selinux!r}; expected `Enforcing` (or custom-ROM `Permissive`).")


class VoltePollTimeoutError(RuntimeError):
    def __init__(self, message: str, last_status: dict[str, object]):
        super().__init__(message)
        self.last_status = last_status


class ExperimentalPrivBasebandError(RuntimeError):
    """Raised when Priv runs an offline-audited MPSS.BO.2.6.2.C2 firmware (AAV985/AAW068/AAQ280/AAQ281)
    without explicit dual-confirmation experimental opt-in. Always guarantees ZERO EFS items modified."""

    def __init__(self, message: str, *, baseband: str, firmware_build_id: str, reason: str):
        super().__init__(message)
        self.baseband = baseband
        self.firmware_build_id = firmware_build_id
        self.reason = reason


def verify_device_identity(adb: AdbClient, require_verified_efs_profile: bool = True) -> dict[str, object]:
    brand = adb.shell("getprop ro.product.brand", check=False).strip()
    device = adb.shell("getprop ro.product.device").strip()
    model = adb.shell("getprop ro.product.model").strip()
    platform = adb.shell("getprop ro.board.platform", check=False).strip()
    cpu_abi = adb.shell("getprop ro.product.cpu.abi", check=False).strip()
    build_tags = adb.shell("getprop ro.build.tags", check=False).strip()
    sdk_str = adb.shell("getprop ro.build.version.sdk").strip()
    sdk_int = int(sdk_str) if sdk_str.isdigit() else 0
    selinux = adb.shell("getenforce").strip()
    boot_id = adb.shell("cat /proc/sys/kernel/random/boot_id").strip()
    sim_state = adb.shell("getprop gsm.sim.state").strip()
    operator = adb.shell("getprop gsm.sim.operator.numeric").strip()
    net_type = adb.shell("getprop gsm.network.type").strip()
    baseband = sanitize_text(adb.shell("getprop gsm.version.baseband", check=False).strip())
    lineage_ver = sanitize_text(adb.shell("getprop ro.lineage.version", check=False).strip())
    display_id = sanitize_text(adb.shell("getprop ro.build.display.id", check=False).strip())
    rom_display = lineage_ver or display_id
    ril_daemon_svc = sanitize_text(adb.shell("getprop init.svc.ril-daemon", check=False).strip())
    airplane_raw = sanitize_text(adb.shell("settings get global airplane_mode_on", timeout=15, check=False).strip())

    legacy_svc_states: dict[str, str] = {}
    for svc_name in device_readiness.CONFLICTING_LEGACY_IMS_SERVICES:
        st = sanitize_text(adb.shell(f"getprop init.svc.{svc_name}", timeout=10, check=False).strip())
        if st:
            legacy_svc_states[svc_name] = st
    sys_ims_props: dict[str, str] = {}
    for sys_k in ("sys.ims.QMI_DAEMON_STATUS", "sys.ims.DATA_DAEMON_STATUS"):
        sv = sanitize_text(adb.shell(f"getprop {sys_k}", timeout=10, check=False).strip())
        if sv:
            sys_ims_props[sys_k] = sv
    is_priv_hw = device_readiness.is_priv_venice(device, model)
    legacy_conflict = (
        {"conflicting": False, "active_services": [], "active_sys_props": [], "detail_zh": "", "detail_en": ""}
        if is_priv_hw
        else device_readiness.assess_legacy_ims_daemon_conflict(legacy_svc_states, sys_ims_props)
    )

    cat_match = device_readiness.identify_device_props(
        {
            "ro.product.brand": brand,
            "ro.product.model": model,
            "ro.product.device": device,
            "ro.board.platform": platform,
            "ro.product.cpu.abi": cpu_abi,
            "ro.build.version.sdk": str(sdk_int),
            "ro.build.tags": build_tags,
        }
    )
    matched_prof = match_verified_profile(device, model, sdk_int)
    experimental_prof = match_device_profile(device, model, sdk_int, experimental=True)
    selinux_warn = validate_selinux_mode(selinux)
    rom_bundled_state = detect_rom_bundled_ims_state(adb)
    rom_bundled_pkgs = rom_bundled_state["active"]
    ims_install_state = detect_ims_installation_state(adb, rom_bundled_state)

    res: dict[str, object] = {
        "brand": brand,
        "device": device,
        "model": model,
        "board_platform": platform,
        "cpu_abi": cpu_abi,
        "build_tags": build_tags,
        "rom_display": rom_display,
        "baseband": baseband,
        "ril_daemon_svc": ril_daemon_svc,
        "airplane_mode": airplane_raw,
        "legacy_ims_daemons": legacy_svc_states,
        "legacy_sys_ims_props": sys_ims_props,
        "legacy_ims_conflict": legacy_conflict["conflicting"],
        "rom_bundled_ims_packages": rom_bundled_pkgs,
        "rom_bundled_ims_installed_packages": rom_bundled_state["installed"],
        "rom_bundled_ims_disabled_packages": rom_bundled_state["disabled"],
        "rom_bundled_ims_present": bool(rom_bundled_pkgs),
        "rom_bundled_ims_version": ims_install_state["rom_bundled_ims_version"],
        "official_ims_system_preinstalled": ims_install_state["official_ims_system_preinstalled"],
        "official_ims_user_overlay": ims_install_state["official_ims_user_overlay"],
        "official_ims_version": ims_install_state["official_ims_version"],
        "ims_install_kind": ims_install_state["ims_install_kind"],
        "sdk": sdk_int,
        "selinux": selinux,
        "boot_id": boot_id,
        "sim_state": sim_state,
        "sim_operator_numeric": operator,
        "network_type": net_type,
        "matched_profile": (matched_prof or experimental_prof)["profile_id"] if (matched_prof or experimental_prof) else "generic-qcom32-readonly",
        "verified_efs_profile": matched_prof is not None,
        "experimental_unverified_edition": experimental_prof is not None,
        "catalog_match": cat_match,
    }
    if selinux_warn is not None:
        res["selinux_warning"] = selinux_warn
    if require_verified_efs_profile:
        authorize_device_operation(res, "deploy")
    return res


def is_priv_venice_identity(ident: dict[str, object]) -> bool:
    return str(ident.get("matched_profile") or "") == PROFILE_VENICE_ID


EFS_BACKUP_BY_NAME_DIRS: tuple[str, ...] = (
    "/dev/block/bootdevice/by-name",
    "/dev/block/platform/f9824900.sdhci/by-name",
    "/dev/block/platform/msm_sdcc.1/by-name",
)
PRIV_REQUIRED_EFS_PARTITIONS: tuple[str, ...] = ("modemst1", "modemst2", "fsg", "fsc")
PRIV_OPTIONAL_EFS_PARTITIONS: tuple[str, ...] = ("nvuser", "perm", "boardid", "prdid", "blog")
PASSPORT_REQUIRED_EFS_PARTITIONS: tuple[str, ...] = ("modemst1", "modemst2", "fsg")
PASSPORT_OPTIONAL_EFS_PARTITIONS: tuple[str, ...] = ("fsc",)


def _parse_by_name_listing(ls_text: str) -> set[str]:
    names: set[str] = set()
    for line in (ls_text or "").splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        if "->" in parts:
            idx = parts.index("->")
            if idx >= 1:
                names.add(parts[idx - 1])
        else:
            cand = parts[-1]
            if cand not in (".", "..") and not cand.startswith("total"):
                names.add(cand)
    return names


def backup_raw_efs_partitions(
    adb: AdbClient,
    backup_dir: Path,
    *,
    is_priv: bool,
    on_progress: Callable[[str], None] | None = None,
) -> dict[str, object]:
    """Pull verified off-device raw EFS/NVRAM partition images under UID 0 (100% read-only on device partitions)."""
    def step(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    by_name_dir: str | None = None
    discovered: set[str] = set()
    for cand_dir in EFS_BACKUP_BY_NAME_DIRS:
        out = adb.shell(f"ls -la {cand_dir} 2>/dev/null || true", timeout=15, check=False)
        names = _parse_by_name_listing(out)
        if "modemst1" in names and "modemst2" in names:
            by_name_dir = cand_dir
            discovered = names
            break
    if by_name_dir is None:
        raise RuntimeError(
            "Refusing EFS write (ZERO EFS items modified): could not locate modemst1/modemst2 under "
            f"{', '.join(EFS_BACKUP_BY_NAME_DIRS)} for mandatory off-device raw EFS partition backup."
        )

    req_parts = PRIV_REQUIRED_EFS_PARTITIONS if is_priv else PASSPORT_REQUIRED_EFS_PARTITIONS
    opt_parts = PRIV_OPTIONAL_EFS_PARTITIONS if is_priv else PASSPORT_OPTIONAL_EFS_PARTITIONS
    missing_req = [p for p in req_parts if p not in discovered]
    if missing_req:
        raise RuntimeError(
            f"Refusing EFS write (ZERO EFS items modified): required EFS partition(s) {missing_req} missing in {by_name_dir}."
        )

    targets = list(req_parts) + [p for p in opt_parts if p in discovered]
    part_dir = backup_dir / "efs-partition-backups"
    part_dir.mkdir(parents=True, exist_ok=True)
    step(f"Backing up raw EFS partitions ({', '.join(targets)}) off-device to {part_dir}...")

    records: list[dict[str, object]] = []
    for pname in targets:
        dev_path = f"{by_name_dir}/{pname}"
        remote_tmp = f"/data/local/tmp/qcom_volte_bk_{pname}.img"
        local_img = part_dir / f"{pname}.img"
        try:
            dd_out = adb.shell(
                f"dd if='{dev_path}' of='{remote_tmp}' bs=65536 2>&1 && sha256sum '{remote_tmp}'",
                timeout=60,
                check=False,
            )
            sha_m = re.search(r"\b([0-9a-fA-F]{64})\b", dd_out)
            if not sha_m:
                if pname in req_parts:
                    raise RuntimeError(
                        f"Refusing EFS write (ZERO EFS items modified): failed to dump/hash required EFS partition `{pname}`: {sanitize_text(dd_out.strip())}"
                    )
                continue
            dev_sha = sha_m.group(1).lower()
            pull_proc = adb.run(["pull", remote_tmp, str(local_img)], timeout=60, check=False)
            if getattr(pull_proc, "returncode", 0) != 0:
                if pname in req_parts:
                    err_detail = (getattr(pull_proc, "stderr", "") or getattr(pull_proc, "stdout", "")).strip()
                    raise RuntimeError(
                        f"Refusing EFS write (ZERO EFS items modified): adb pull failed for required EFS partition `{pname}`: {sanitize_text(err_detail)}"
                    )
                continue
            if not local_img.is_file() or local_img.stat().st_size == 0:
                if pname in req_parts:
                    raise RuntimeError(
                        f"Refusing EFS write (ZERO EFS items modified): pulled EFS partition `{pname}` is missing or empty."
                    )
                continue
            host_sha = sha256_bytes(local_img.read_bytes())
            if host_sha != dev_sha:
                if pname in req_parts:
                    raise RuntimeError(
                        f"Refusing EFS write (ZERO EFS items modified): SHA-256 mismatch while backing up required EFS partition `{pname}` "
                        f"(device={dev_sha[:16]}..., host={host_sha[:16]}...)."
                    )
                continue
            records.append({
                "partition": pname,
                "device_node": dev_path,
                "file": f"{pname}.img",
                "bytes": local_img.stat().st_size,
                "sha256": host_sha,
                "required": pname in req_parts,
            })
        finally:
            adb.shell(f"rm -f '{remote_tmp}'", timeout=15, check=False)

    backed_names = {str(r["partition"]) for r in records}
    missing_after = [p for p in req_parts if p not in backed_names]
    if missing_after:
        raise RuntimeError(
            f"Refusing EFS write (ZERO EFS items modified): required EFS partition backup incomplete ({missing_after})."
        )

    manifest = {
        "backup_kind": "raw_efs_partitions_off_device",
        "created_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(),
        "by_name_dir": by_name_dir,
        "backup_dir": str(part_dir),
        "partitions_count": len(records),
        "partitions": records,
        "restore_note": "Keep this folder off-device. Restorable via TWRP/Recovery or rooted dd if ever needed; never flash another unit's EFS partitions.",
    }
    (part_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    step(f"Verified off-device raw EFS backup complete ({len(records)} partitions, SHA-256 matched): {part_dir}")
    return manifest


def run_backup_efs_flow(
    adb: AdbClient,
    on_progress: Callable[[str], None] | None = None,
    backup_root: Path | None = None,
) -> dict[str, object]:
    """Standalone read-only command to enable ADB Root and back up raw EFS partitions off-device."""
    if on_progress:
        on_progress("Enabling ADB Root (UID 0) for read-only raw EFS partition backup...")
    adb.ensure_root()
    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    is_priv = is_priv_venice_identity(ident)
    root_dir = backup_root if backup_root is not None else persistent_backup_root()
    backup_dir = root_dir / ("volte-ctl-efs-backup-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    manifest = backup_raw_efs_partitions(adb, backup_dir, is_priv=is_priv, on_progress=on_progress)
    return {
        "efs_backup": "COMPLETE",
        "efs_writes": 0,
        "identity": ident,
        **manifest,
    }


def validate_passport_deploy_environment(
    adb: AdbClient,
    ident: dict[str, object],
    *,
    experimental_priv_baseband: bool = False,
    acknowledged_unverified_write: bool = False,
) -> dict[str, object]:
    """Pre-flight ROM & baseband safety guard executed BEFORE any modem EFS write on Passport or Priv."""
    if is_priv_venice_identity(ident):
        fw_raw = sanitize_text(
            adb.shell(
                "cat /firmware/IMAGE/CONTENTS.TXT /firmware/image/contents.txt "
                "/vendor/firmware_mnt/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true",
                timeout=15,
                check=False,
            ).strip()
        )
        fw_build_id = device_readiness.extract_firmware_build_id(fw_raw)
        baseband = str(ident.get("baseband") or "")
        allow_exp = bool(experimental_priv_baseband and acknowledged_unverified_write)
        bb_check = device_readiness.assess_priv_baseband(
            baseband,
            fw_build_id,
            allow_experimental_firmware_id=allow_exp,
        )
        if not bb_check["compatible"]:
            if bb_check.get("experimental_priv_firmware"):
                raise ExperimentalPrivBasebandError(
                    f"{EXPERIMENTAL_BANNER}\n"
                    f"Refusing EFS write (ZERO EFS items modified): offline-audited Priv MPSS.BO.2.6.2.C2 baseband "
                    f"(gsm.version.baseband={baseband!r}, firmware_build_id={fw_build_id!r}, reason={bb_check['reason']}) "
                    "is NOT yet live-verified on real hardware (only `AAQ289` is live-verified). "
                    "2026-12-02 offline binary comparison confirmed identical embedded SW_DEFAULT/HW_DEFAULT MCFG and core VoLTE subsystems vs AAQ289 "
                    "— you do NOT need to downgrade to AAQ289. To opt in experimentally (with automatic off-device raw EFS partition backup first), "
                    "re-run with `--experimental-priv-baseband` and typed confirmation (`--i-understand-unverified-baseband-write` for non-interactive use). / "
                    f"已安全拦截（未改动任何基带 EFS 项）：检测到 Priv 同分支基带 ({baseband or '未知'} / {fw_build_id})，"
                    "该版本已完成离线镜像比对（内置 MCFG 与已实测 AAQ289 一致），无需降刷 AAQ289，但尚未在真机实测；"
                    "请通过实验入口并完成机外 EFS 原始分区自动备份与二次输入确认后再测试。",
                    baseband=baseband,
                    firmware_build_id=fw_build_id,
                    reason=str(bb_check["reason"]),
                )
            raise RuntimeError(
                f"Refusing EFS write (ZERO EFS items modified): incompatible Priv baseband "
                f"(gsm.version.baseband={baseband!r}, firmware_build_id={fw_build_id!r}, reason={bb_check['reason']}). "
                "BlackBerry Priv (`venice` / `MSM8992`) VoLTE requires stock `AAQ289` (`MPSS.BO.2.6` / `M8994FAAAANAZM`) modem firmware "
                "(offline-audited experimental builds: AAV985 / AAW068 / AAQ280 / AAQ281). / "
                f"已安全拦截（未改动任何基带 EFS 项）：当前 Priv 基带版本 ({baseband or '未知'} / {fw_build_id or '无容器标识'}) 不兼容，"
                "需原厂 `AAQ289`（或已完成离线审计的实验版本 AAV985 / AAW068 / AAQ280 / AAQ281）基带后再激活 VoLTE。"
            )
        return {
            "baseband": baseband,
            "firmware_build_id": fw_build_id,
            "experimental_priv_firmware": bool(bb_check.get("experimental_priv_firmware")),
        }

    legacy_svcs = ident.get("legacy_ims_daemons")
    sys_props = ident.get("legacy_sys_ims_props")
    conflict = device_readiness.assess_legacy_ims_daemon_conflict(
        legacy_svcs if isinstance(legacy_svcs, dict) else {},
        sys_props if isinstance(sys_props, dict) else {},
    )
    if conflict["conflicting"]:
        tokens = ", ".join(conflict["active_services"] + conflict["active_sys_props"])
        raise RuntimeError(
            f"Refusing EFS write (ZERO EFS items modified): conflicting legacy 32-bit vendor IMS daemon is active ({tokens}). "
            "On older Permissive LineageOS 18.1 ROMs, enabling IMS_enable=01 causes `imsqmidaemon` to fight `rild` over "
            "QMI_IMSS/IMSA and crash cellular signal. Please upgrade to Enforcing `lineage-18.1-20260129-UNOFFICIAL-wseries` "
            "(or disable legacy vendor ims* daemons) before activating VoLTE. / "
            f"已安全拦截（未改动任何基带 EFS 项）：检测到旧版 ROM 遗留 vendor IMS 守护进程运行中 ({tokens})，"
            "强行开启 VoLTE 会导致重启后无信号；请升级至 Enforcing 版 `lineage-18.1-20260129-UNOFFICIAL-wseries` 后再激活。"
        )

    fw_raw = sanitize_text(
        adb.shell(
            "cat /firmware/IMAGE/CONTENTS.TXT /firmware/image/contents.txt "
            "/vendor/firmware_mnt/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true",
            timeout=15,
            check=False,
        ).strip()
    )
    fw_build_id = device_readiness.extract_firmware_build_id(fw_raw)
    baseband = str(ident.get("baseband") or "")
    bb_check = device_readiness.assess_passport_baseband(baseband, fw_build_id)
    if not bb_check["compatible"]:
        raise RuntimeError(
            f"Refusing EFS write (ZERO EFS items modified): incompatible Passport baseband "
            f"(gsm.version.baseband={baseband!r}, firmware_build_id={fw_build_id!r}, reason={bb_check['reason']}). "
            "BlackBerry Passport VoLTE requires the BlackBerry Android `AAB982` (`.DI.4.0.1-00158-M8974AAAAANAZM-1`) "
            "`NON-HLOS.bin` baseband; older BB10 `DI.2.0.1` or `AAA*` engineering modems lose cellular signal when IMS_enable=01. / "
            f"已安全拦截（未改动任何基带 EFS 项）：当前基带版本 ({baseband or '未知'} / {fw_build_id or '无容器标识'}) 不兼容，"
            "请先刷入黑莓 Android `AAB982` 版 `NON-HLOS.bin` 基带镜像后再激活 VoLTE。"
        )
    return {"baseband": baseband, "firmware_build_id": fw_build_id}


def is_post_deploy_radio_unavailable(ident: dict[str, object]) -> bool:
    sim_st = str(ident.get("sim_state") or "").strip()
    airplane = str(ident.get("airplane_mode") or "").strip()
    return sim_st == "" and airplane != "1"


def cleanup_legacy_packages(adb: AdbClient, include_manager: bool = False) -> None:
    pm_out = adb.shell("pm list packages", timeout=20, check=False)
    pkgs = {ln.strip().replace("package:", "") for ln in pm_out.splitlines() if ln.strip().startswith("package:")}
    if LEGACY_IMS_PKG in pkgs:
        adb.shell(
            f"am broadcast -n {LEGACY_ADMIN_RECEIVER} -a {LEGACY_ADMIN_ACTION} "
            "--es op clear_override --es cmd clear_override --include-stopped-packages",
            timeout=20,
            check=False,
        )
        adb.run(["uninstall", LEGACY_IMS_PKG], timeout=30, check=False)
    if include_manager and LEGACY_MANAGER_PKG in pkgs:
        adb.run(["uninstall", LEGACY_MANAGER_PKG], timeout=30, check=False)


def query_live_volte_status(adb: AdbClient) -> dict[str, object]:
    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    active_pkg: str | None = None
    ims_origin = "none"
    svc_raw = adb.shell(f"dumpsys activity service {IMS_SERVICE} --qmi-probe", timeout=30, check=False)
    if "QCOM32_VOLTE_IMS_V1" in svc_raw:
        active_pkg = IMS_PKG
        ims_origin = "official"
    else:
        legacy_raw = adb.shell(f"dumpsys activity service {LEGACY_IMS_SERVICE} --qmi-probe", timeout=30, check=False)
        if "PASSPORT_VOLTE_IMS_V1" in legacy_raw:
            svc_raw = legacy_raw
            active_pkg = LEGACY_IMS_PKG
            ims_origin = "legacy"
        else:
            raw_bundled = ident.get("rom_bundled_ims_packages")
            bundled_list = [str(p) for p in raw_bundled] if isinstance(raw_bundled, list) else []
            for rpkg in bundled_list:
                bundled_raw = adb.shell(f"dumpsys activity service {rpkg} --qmi-probe", timeout=30, check=False)
                if "QCOM32_VOLTE_IMS_V1" in bundled_raw or "PASSPORT_VOLTE_IMS_V1" in bundled_raw:
                    svc_raw = bundled_raw
                    active_pkg = rpkg
                    ims_origin = "rom_bundled"
                    break

    svc = parse_service_dump(svc_raw)
    qmi = parse_qmi_probe(svc_raw)

    # Fallback to read-only VolteStatusProvider when dumpsys is absent or lacks QMI metrics (e.g. unrooted shell / ROM-bundled fork)
    if (not svc["present"]) or (qmi["reg_status"] is None):
        provider_candidates: list[tuple[str, str]] = [(IMS_PKG, "official")]
        raw_bundled = ident.get("rom_bundled_ims_packages")
        if isinstance(raw_bundled, list):
            for rpkg in raw_bundled:
                provider_candidates.append((str(rpkg), "rom_bundled"))
        for cand_pkg, cand_origin in provider_candidates:
            if active_pkg is not None and cand_pkg != active_pkg:
                continue
            p_raw = adb.shell(
                f"content call --uri content://{cand_pkg}.status --method get_status",
                timeout=20,
                check=False,
            )
            p_svc = parse_status_provider_bundle(p_raw)
            if p_svc.get("present") is True:
                if not svc["present"]:
                    svc = p_svc
                else:
                    for k, v in p_svc.items():
                        if svc.get(k) in (None, False) and v not in (None, False):
                            svc[k] = v
                p_qmi = parse_qmi_probe(p_raw)
                for qk, qv in p_qmi.items():
                    if qmi.get(qk) is None and qv is not None:
                        qmi[qk] = qv
                if active_pkg is None:
                    active_pkg = cand_pkg
                    ims_origin = cand_origin
                break

    svc["package"] = active_pkg
    svc["origin"] = ims_origin
    svc["system_preinstalled"] = (
        (active_pkg == IMS_PKG and bool(ident.get("official_ims_system_preinstalled")))
        or ims_origin == "rom_bundled"
    )

    tel_dbg = adb.shell("dumpsys activity service com.android.phone/.TelephonyDebugService", timeout=30, check=False)
    ims_reg_matches = re.findall(r"mImsRegistered=(true|false)", tel_dbg)
    reg_raw = adb.shell("dumpsys telephony.registry", timeout=30, check=False)
    call_states = re.findall(r"mCallState=(-?\d+)", reg_raw)
    data_states = re.findall(r"mDataConnectionState=(-?\d+)", reg_raw)

    healthy = (
        svc["present"] is True
        and svc["ril_connected"] is True
        and svc["voice_ims_ready"] is True
        and svc["published_framework_reg"] == 1
        and qmi["pdp_connected"] == 1
        and qmi["reg_status"] == 2
        and qmi["voip"] == 2
        and qmi["voip_rat"] == 1
        and "true" in ims_reg_matches
    )
    radio_unavail = is_post_deploy_radio_unavailable(ident)
    out: dict[str, object] = {
        "checked_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(),
        "volte_stack_healthy": healthy,
        "radio_unavailable": radio_unavail,
        "identity": ident,
        "ims_service": svc,
        "qmi_imsa": qmi,
        "framework_ims_registered": ims_reg_matches,
        "call_states": call_states[:2],
        "data_states": data_states[:2],
    }
    if radio_unavail:
        if is_priv_venice_identity(ident):
            out["recovery_hint"] = (
                "Cellular radio/SIM failed to initialize (gsm.sim.state=''). Consider symmetric `rollback` and check "
                "LineageOS 18.1 and stock AAQ289 (MPSS.BO.2.6) baseband. Original EFS values and signal recovery are not guaranteed."
            )
        else:
            out["recovery_hint"] = (
                "Cellular radio/SIM failed to initialize (gsm.sim.state=''). Consider fixed `rollback` and check ROM and AAB982 baseband. "
                "Original EFS values and signal recovery are not guaranteed."
            )
    return out


def poll_until_volte_ready(
    adb: AdbClient,
    timeout_sec: int = 90,
    poll_interval_sec: float = 4.0,
    expected_ims_package: str | None = None,
) -> dict[str, object]:
    def _matches(st: dict[str, object]) -> bool:
        if st.get("volte_stack_healthy") is not True:
            return False
        if expected_ims_package:
            svc = st.get("ims_service")
            ident = st.get("identity")
            if not isinstance(svc, dict) or svc.get("package") != expected_ims_package:
                return False
            if expected_ims_package == IMS_PKG and isinstance(ident, dict) and ident.get("rom_bundled_ims_present") is True:
                return False
        return True

    deadline = time.time() + timeout_sec
    last_status: dict[str, object] = query_live_volte_status(adb)
    if _matches(last_status):
        return last_status
    while time.time() < deadline:
        time.sleep(poll_interval_sec)
        last_status = query_live_volte_status(adb)
        if _matches(last_status):
            return last_status
    raise VoltePollTimeoutError(
        f"VoLTE stack did not reach healthy REGISTERED state within {timeout_sec}s: {json.dumps(last_status)}",
        last_status,
    )


def cmd_self_test(out_json: str | None = None) -> int:
    import contextlib
    import io
    sample_dump = (
        "SERVICE org.octolab.qcom32ims/.Qcom32VolteImsService\n"
        "  QCOM32_VOLTE_IMS_V1\n"
        f"  version={EXPECTED_VERSION}\n"
        "  rilConnected=true modemRegState=1\n"
        "  engine voiceImsReady=true publishedFrameworkReg=1\n"
        "  featureReadyCalled=true\n"
        "  qmi_probe={\"event\":\"imsa_pdp\",\"pdp_connected\":1}\n"
        "  qmi_probe={\"event\":\"imsa_reg\",\"legacy_reg\":1,\"reg_status\":2}\n"
        "  qmi_probe={\"event\":\"imsa_svc\",\"voip\":2,\"voip_rat\":1}\n"
    )
    svc = parse_service_dump(sample_dump)
    qmi = parse_qmi_probe(sample_dump)
    qmi_kv = parse_qmi_probe("pdp_connected=1 reg_status=2 legacy_reg=1 voip=2 voip_rat=1")
    assert svc["present"] is True and svc["version"] == EXPECTED_VERSION
    assert svc["ril_connected"] is True and svc["voice_ims_ready"] is True and svc["published_framework_reg"] == 1
    assert qmi == {"pdp_connected": 1, "reg_status": 2, "legacy_reg": 1, "voip": 2, "voip_rat": 1}
    assert qmi_kv == qmi
    prof = match_verified_profile("wolverine", "Passport", 30)
    assert prof is not None and prof["profile_id"] == "blackberry-passport-wolverine"
    for device in ("oslo", "wichita", "keian", "wseries", "windermere"):
        assert match_verified_profile(device, "Passport", 30) is None
        assert match_device_profile(device, "Passport", 30, experimental=True) is not None
        identity = {"verified_efs_profile": False, "experimental_unverified_edition": True}
        for first, second in ((False, False), (True, False), (False, True)):
            try:
                authorize_device_operation(identity, "deploy", experimental=first, acknowledged=second)
                raise AssertionError("experimental deploy unexpectedly allowed")
            except RuntimeError:
                pass
        authorize_device_operation(identity, "deploy", experimental=True, acknowledged=True)
        authorize_device_operation(identity, "rollback")
        for op in ("upgrade", "install-manager"):
            try:
                authorize_device_operation(identity, op)
                raise AssertionError("experimental edition unexpectedly writable")
            except RuntimeError:
                pass
            authorize_device_operation(identity, op, experimental=True)
    verified = {"verified_efs_profile": True, "experimental_unverified_edition": False}
    authorize_device_operation(verified, "deploy")
    authorize_device_operation(verified, "rollback")
    for op in ("deploy", "rollback", "upgrade", "install-manager"):
        try:
            authorize_device_operation({"verified_efs_profile": False, "experimental_unverified_edition": False}, op,
                                       experimental=True, acknowledged=True)
            raise AssertionError("non-Passport operation unexpectedly allowed")
        except RuntimeError:
            pass
    assert not confirm_experimental_write(False, True, is_tty=True)
    assert not confirm_experimental_write(True, False, is_tty=True, read_confirmation=lambda _: "yes")
    assert confirm_experimental_write(True, False, is_tty=True, read_confirmation=lambda _: EXPERIMENTAL_CONFIRMATION)
    assert confirm_experimental_write(True, True, is_tty=False)
    try:
        confirm_experimental_write(True, False, is_tty=False)
        raise AssertionError("non-interactive write without acknowledgement unexpectedly allowed")
    except RuntimeError:
        pass

    class FakeAdb:
        def __init__(self, device: str, model: str = "Passport"):
            self.device, self.model, self.root_requested = device, model, False

        def shell(self, command: str, **_kwargs: object) -> str:
            return {
                "getprop ro.product.device": self.device,
                "getprop ro.product.model": self.model,
                "getprop ro.build.version.sdk": "30",
                "getprop ro.product.cpu.abi": "armeabi-v7a",
                "getenforce": "Enforcing",
                "cat /proc/sys/kernel/random/boot_id": "fake-boot",
                "getprop gsm.sim.state": "NOT_READY",
            }.get(command, "")

        def ensure_root(self) -> None:
            self.root_requested = True

    for dev in ("wolverine", "oslo", "wichita", "keian", "wseries", "windermere", "bacon"):
        for first, second in ((False, False), (True, False), (False, True), (True, True)):
            fake = FakeAdb(dev, "OnePlus" if dev == "bacon" else "Passport")
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    run_deploy_flow(fake, Path("unused"), Path("unused"),
                                    experimental_unverified_edition=first, acknowledged_unverified_write=second)
                raise AssertionError("fake deployment should stop at SIM preflight")
            except RuntimeError as exc:
                allowed = dev == "wolverine" or (dev not in ("wolverine", "bacon") and first and second)
                assert fake.root_requested is allowed
                assert ("SIM must be LOADED" in str(exc)) is allowed
        fake = FakeAdb(dev, "OnePlus" if dev == "bacon" else "Passport")
        def stop_before_rollback() -> None:
            fake.root_requested = True
            raise RuntimeError("test stopped before rollback")
        fake.ensure_root = stop_before_rollback  # type: ignore[method-assign]
        try:
            run_rollback_flow(fake, Path("unused"))
            raise AssertionError("fake rollback must stop before device mutation")
        except RuntimeError as exc:
            assert fake.root_requested is (dev != "bacon")
            assert ("test stopped before rollback" in str(exc)) is (dev != "bacon")

    # Exercise the real CLI parser and confirmation plumbing without touching a device.
    from unittest.mock import patch
    this_module = sys.modules[__name__]
    for flags, allowed in (([], False), (["--experimental-unverified-edition"], False),
                           (["--i-understand-unverified-baseband-write"], False),
                           (["--experimental-unverified-edition", "--i-understand-unverified-baseband-write"], True)):
        fake = FakeAdb("oslo")
        with patch.object(this_module, "resolve_adb", return_value="fake-adb"), \
             patch.object(this_module, "AdbClient", return_value=fake), \
             patch.object(this_module, "resolve_artifact", return_value=Path("unused")), \
             patch.object(this_module, "run_deploy_flow", return_value={"test": "allowed"}) as deploy, \
             patch.object(sys, "stdin", io.StringIO()), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                assert main(["deploy", *flags]) == 0
                assert allowed and deploy.called
                assert deploy.call_args.kwargs["experimental_unverified_edition"] is True
                assert deploy.call_args.kwargs["acknowledged_unverified_write"] is True
            except RuntimeError:
                assert not allowed and not deploy.called
    assert match_verified_profile("oslo", "Passport Silver Edition", 29) is None
    assert match_verified_profile("wolverine", "Passport", 31) is not None
    assert match_verified_profile("wolverine", "Passport", 32) is not None
    assert match_verified_profile("wolverine", "Passport", 33) is None
    assert match_device_profile("oslo", "Passport Silver Edition", 32, experimental=True) is not None
    assert match_verified_profile("bacon", "A0001", 30) is None
    assert match_verified_profile("bacon", "A0001", 32) is None
    assert match_verified_profile("klte", "SM-G900F", 30) is None

    # Android 12 ROM-bundled IMS conflict guard & provider parser tests
    bundled_ident = {
        "verified_efs_profile": True,
        "experimental_unverified_edition": False,
        "rom_bundled_ims_packages": ["com.passport.volte"],
        "rom_bundled_ims_present": True,
    }
    for blocked_op in ("deploy", "upgrade"):
        try:
            authorize_device_operation(bundled_ident, blocked_op)
            raise AssertionError(f"ROM-bundled IMS unexpectedly allowed {blocked_op}")
        except RuntimeError as exc:
            assert "com.passport.volte" in str(exc) and "ZERO EFS items modified" in str(exc)
    authorize_device_operation(bundled_ident, "install-manager")
    authorize_device_operation(bundled_ident, "rollback")
    sample_bundle = (
        "Result: Bundle[{pdp_connected=1, reg_status=2, legacy_reg=1, voip=2, voip_rat=1, "
        "ril_connected=true, voice_ims_ready=true, feature_ready=true, published_framework_reg=1, "
        "volte_healthy=true, version=2.10-qcom32-volte}]"
    )
    parsed_b = parse_status_provider_bundle(sample_bundle)
    assert parsed_b["present"] is True and parsed_b["version"] == "2.10-qcom32-volte"
    assert parsed_b["ril_connected"] is True and parsed_b["voice_ims_ready"] is True
    assert parsed_b["published_framework_reg"] == 1
    assert parse_qmi_probe(sample_bundle) == {"pdp_connected": 1, "reg_status": 2, "legacy_reg": 1, "voip": 2, "voip_rat": 1}
    assert parse_status_provider_bundle("No result found.")["present"] is False
    assert parse_package_stopped("User 0: installed=true stopped=false") is False
    assert parse_package_stopped("User 0: installed=true stopped=true") is True
    fake_msisdn = "1" * 11
    fake_iccid = "8" * 20
    redacted = sanitize_text(f"num={fake_msisdn} iccid={fake_iccid} ok")
    assert fake_msisdn not in redacted and fake_iccid not in redacted
    assert validate_selinux_mode("Enforcing") is None
    perm_warn = validate_selinux_mode("Permissive")
    assert perm_warn is not None and "Permissive" in perm_warn
    rejected_selinux = False
    try:
        validate_selinux_mode("Disabled")
    except RuntimeError:
        rejected_selinux = True
    assert rejected_selinux is True

    # Offline mock-ADB safety tests: pre-flight ROM/baseband guards, post-reboot radio-loss auto-rollback,
    # non-destructive IMS timeout when SIM remains LOADED, and hardened rollback when radio is wedged.
    class _SimPassportAdb(AdbClient):
        def __init__(
            self,
            props: dict[str, str],
            fw_contents: str = "build_id:AAB982",
            post_reboot_sim: str = "LOADED",
            *,
            fail_backup: bool = False,
        ):
            super().__init__("mock-adb", "MOCKSERIAL")
            self.props = dict(props)
            self.fw_contents = fw_contents
            self.post_reboot_sim = post_reboot_sim
            self.fail_backup = fail_backup
            self._part_blobs = {
                "modemst1": b"PP_MODEMST1" * 64,
                "modemst2": b"PP_MODEMST2" * 64,
                "fsg": b"PP_FSG" * 64,
                "fsc": b"PP_FSC" * 16,
            }
            self.commands: list[str] = []
            self.reboots = 0

        def ensure_root(self) -> None:
            self.commands.append("ensure_root")

        def run(self, args: list[str], timeout: int = 60, check: bool = True) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "pull" and len(args) >= 3:
                remote, local = args[1], args[2]
                self.commands.append(f"run:pull:{remote}")
                for pname, blob in self._part_blobs.items():
                    if remote.endswith(f"qcom_volte_bk_{pname}.img"):
                        Path(local).write_bytes(blob)
                        return subprocess.CompletedProcess(["adb", *args], 0, stdout="1 file pulled\n", stderr="")
                return subprocess.CompletedProcess(["adb", *args], 1, stdout="", stderr="missing")
            joined = " ".join(args)
            self.commands.append(f"run:{joined}")
            return subprocess.CompletedProcess(["adb", *args], 0, stdout="Success\n", stderr="")

        def wait_after_reboot(self, old_boot_id: str, timeout_sec: int = 180) -> str:
            self.reboots += 1
            new_b = f"boot-after-{self.reboots}"
            self.props["boot_id"] = new_b
            if self.reboots == 1:
                self.props["gsm.sim.state"] = self.post_reboot_sim
                if not self.post_reboot_sim:
                    self.props["gsm.sim.operator.numeric"] = ""
                    self.props["gsm.network.type"] = "Unknown"
            else:
                self.props["gsm.sim.state"] = "LOADED"
                self.props["gsm.sim.operator.numeric"] = "46001"
                self.props["gsm.network.type"] = "LTE"
            self.commands.append(f"reboot->{new_b}")
            return new_b

        def shell(self, cmd: str, timeout: int = 60, check: bool = True) -> str:
            self.commands.append(f"shell:{cmd}")
            if "ls -la /dev/block/bootdevice/by-name" in cmd:
                if self.fail_backup:
                    return ""
                return "\n".join(
                    f"lrwxrwxrwx 1 root root 20 {p} -> /dev/block/mmcblk0p{i}"
                    for i, p in enumerate(self._part_blobs, start=10)
                ) + "\n"
            if cmd.startswith("dd if='") and "sha256sum" in cmd:
                if self.fail_backup:
                    return "dd: permission denied\n"
                for pname, blob in self._part_blobs.items():
                    if f"/{pname}'" in cmd:
                        return f"1+0 records in\n{sha256_bytes(blob)}  /data/local/tmp/qcom_volte_bk_{pname}.img\n"
                return ""
            if cmd == "getenforce":
                return self.props.get("selinux", "Enforcing")
            if cmd == "cat /proc/sys/kernel/random/boot_id":
                return self.props.get("boot_id", "boot-initial")
            if cmd == "settings get global airplane_mode_on":
                return self.props.get("airplane_mode", "0")
            if cmd.startswith("getprop "):
                k = cmd.split(" ", 1)[1].strip()
                return self.props.get(k, "")
            if "CONTENTS.TXT" in cmd:
                return self.fw_contents
            if cmd == f"dumpsys package {IMS_PKG}":
                return "User 0: installed=true stopped=false\n"
            if "--rollback-all" in cmd:
                self.post_reboot_sim = "LOADED"
                return "ROLLBACK_OK\n"
            if "--inspect-state" in cmd:
                return "INSPECT_OK\n"
            if "--provision-stage6a" in cmd:
                return "STAGE6A_OK\n"
            return ""

    base_pp_props = {
        "ro.product.brand": "blackberry",
        "ro.product.device": "wolverine",
        "ro.product.model": "Passport",
        "ro.board.platform": "msm8974",
        "ro.product.cpu.abi": "armeabi-v7a",
        "ro.build.tags": "test-keys",
        "ro.build.version.sdk": "30",
        "ro.lineage.version": "18.1-20260129-UNOFFICIAL-wseries",
        "gsm.version.baseband": ".DI.4.0.1-00158-M8974AAAAANAZM-1",
        "gsm.sim.state": "LOADED",
        "gsm.sim.operator.numeric": "46001",
        "gsm.network.type": "LTE",
        "selinux": "Enforcing",
        "boot_id": "boot-0",
        "airplane_mode": "0",
    }

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        fake_apk = td_path / "Qcom32VolteIms.apk"
        fake_prov = td_path / "pp_regconfig_provision_v6"
        fake_apk.write_bytes(b"apk-placeholder")
        fake_prov.write_bytes(b"prov-placeholder")

        # (a) Conflicting legacy imsqmidaemon -> blocked BEFORE any EFS push/write
        adb_conflict = _SimPassportAdb({**base_pp_props, "selinux": "Permissive", "init.svc.imsqmidaemon": "running"})
        blocked_daemon = False
        try:
            run_deploy_flow(adb_conflict, fake_apk, fake_prov, poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except RuntimeError as exc:
            blocked_daemon = "imsqmidaemon=running" in str(exc) and "ZERO EFS items modified" in str(exc)
        assert blocked_daemon is True
        assert not any("--provision-stage6a" in c or "run:push" in c for c in adb_conflict.commands)

        # (b) Legacy AAA596 engineering modem -> blocked BEFORE any EFS push/write
        adb_aaa = _SimPassportAdb(base_pp_props, fw_contents="build_id:AAA596")
        blocked_aaa = False
        try:
            run_deploy_flow(adb_aaa, fake_apk, fake_prov, poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except RuntimeError as exc:
            blocked_aaa = "AAA596" in str(exc) and "ZERO EFS items modified" in str(exc)
        assert blocked_aaa is True
        assert not any("--provision-stage6a" in c or "run:push" in c for c in adb_aaa.commands)

        # (c) BB10 DI.2.0.1 baseband -> blocked BEFORE any EFS push/write
        adb_bb10 = _SimPassportAdb({**base_pp_props, "gsm.version.baseband": "MPSS.DI.2.0.1.c1.16-M8974AAAAANPZM-1"}, fw_contents="")
        blocked_bb10 = False
        try:
            run_deploy_flow(adb_bb10, fake_apk, fake_prov, poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except RuntimeError as exc:
            blocked_bb10 = "INCOMPATIBLE_BASEBAND" in str(exc)
        assert blocked_bb10 is True
        assert not any("--provision-stage6a" in c or "run:push" in c for c in adb_bb10.commands)

        # (d) Post-reboot catastrophic radio loss (sim_state == '') -> triggers automatic factory rollback & restores LOADED!
        adb_radio_loss = _SimPassportAdb(base_pp_props, fw_contents="build_id:AAB982", post_reboot_sim="")
        auto_rb_triggered = False
        try:
            run_deploy_flow(adb_radio_loss, fake_apk, fake_prov, poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except RuntimeError as exc:
            msg = str(exc)
            auto_rb_triggered = "AUTOMATIC FIXED EFS ROLLBACK COMPLETED" in msg and "sim_state='LOADED'" in msg
        assert auto_rb_triggered is True
        assert adb_radio_loss.reboots == 2
        assert any("--rollback-all" in c for c in adb_radio_loss.commands)

        # (e) Post-reboot SIM stays LOADED (signal healthy, only IMS timed out) -> NO destructive auto-rollback
        adb_ims_timeout = _SimPassportAdb(base_pp_props, fw_contents="build_id:AAB982", post_reboot_sim="LOADED")
        plain_timeout = False
        try:
            run_deploy_flow(adb_ims_timeout, fake_apk, fake_prov, poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except VoltePollTimeoutError:
            plain_timeout = True
        assert plain_timeout is True
        assert adb_ims_timeout.reboots == 1
        assert not any("--rollback-all" in c for c in adb_ims_timeout.commands)

        # (f) Hardened rollback works even when phone already has no signal (sim_state='', baseband='', imsqmidaemon=running)
        adb_wedged = _SimPassportAdb(
            {
                **base_pp_props,
                "selinux": "Permissive",
                "gsm.sim.state": "",
                "gsm.version.baseband": "",
                "init.svc.imsqmidaemon": "running",
            },
            fw_contents="build_id:AAA596",
        )
        rb_done = run_rollback_flow(adb_wedged, fake_prov, post_reboot_sim_wait_sec=0, backup_root=td_path)
        assert rb_done["rollback"] == "COMPLETE"
        assert any("stop imscmservice ims_rtp_daemon imsdatadaemon imsqmidaemon" in c for c in adb_wedged.commands)
        assert any("*override*.xml" in c for c in adb_wedged.commands)
        assert any("--rollback-all" in c for c in adb_wedged.commands)

        class _DiagDeadPassportAdb(_SimPassportAdb):
            def shell(self, cmd: str, timeout: int = 30, check: bool = True) -> str:
                if "--rollback-all" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    raise RuntimeError("DIAG timeout waiting for MPSS EFS2")
                return super().shell(cmd, timeout=timeout, check=check)

        adb_diag_dead = _DiagDeadPassportAdb({**base_pp_props, "gsm.sim.state": "", "gsm.version.baseband": ""})
        diag_hint_ok = False
        try:
            run_rollback_flow(adb_diag_dead, fake_prov, post_reboot_sim_wait_sec=0, backup_root=td_path)
        except RuntimeError as exc:
            msg = str(exc)
            diag_hint_ok = "DIAG timeout" in msg and "NON-HLOS.bin" in msg and "modemst1" in msg
        assert diag_hint_ok is True
        assert any(f"rm -f {REMOTE_TMP_PROVISIONER}" in c for c in adb_diag_dead.commands)

        # Cross both branches' guards, then exercise rollback on the same unverified edition.
        oslo_props = {**base_pp_props, "ro.product.device": "oslo"}
        for daemon in device_readiness.CONFLICTING_LEGACY_IMS_SERVICES:
            adb_oslo_conflict = _SimPassportAdb({**oslo_props, f"init.svc.{daemon}": "running"})
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    run_deploy_flow(adb_oslo_conflict, fake_apk, fake_prov,
                                    experimental_unverified_edition=True, acknowledged_unverified_write=True,
                                    backup_root=td_path)
            except RuntimeError as exc:
                assert "conflicting legacy" in str(exc) and daemon in str(exc)
            else:
                raise AssertionError("Experimental opt-ins bypassed legacy daemon preflight")
            assert not any("run:push" in c or "--provision-stage6a" in c for c in adb_oslo_conflict.commands)

        adb_oslo_bkfail = _SimPassportAdb(oslo_props, fail_backup=True)
        oslo_bkfail_blocked = False
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                run_deploy_flow(adb_oslo_bkfail, fake_apk, fake_prov,
                                experimental_unverified_edition=True, acknowledged_unverified_write=True,
                                backup_root=td_path)
        except RuntimeError as exc:
            oslo_bkfail_blocked = "ZERO EFS items modified" in str(exc)
        assert oslo_bkfail_blocked is True
        assert not any("run:push" in c or "--provision-stage6a" in c for c in adb_oslo_bkfail.commands)

        adb_oslo_good = _SimPassportAdb(oslo_props)
        with patch.object(this_module, "poll_until_volte_ready", return_value={"volte_stack_healthy": True}), \
             contextlib.redirect_stderr(io.StringIO()):
            ready = run_deploy_flow(adb_oslo_good, fake_apk, fake_prov,
                                    experimental_unverified_edition=True, acknowledged_unverified_write=True,
                                    backup_root=td_path)
        assert ready["verified_firmware_build_id"] == "AAB982"
        assert ready["experimental_unverified_edition"] is True
        assert "Raw EFS partition backup" in str(ready["backup_limitation"])
        oslo_bk_manifest_p = Path(str(ready["efs_partition_backup_directory"])) / "MANIFEST.json"
        assert oslo_bk_manifest_p.is_file()
        oslo_bk_manifest = json.loads(oslo_bk_manifest_p.read_text(encoding="utf-8"))
        assert {"modemst1", "modemst2", "fsg"}.issubset({p["partition"] for p in oslo_bk_manifest["partitions"]})
        oslo_pull_idx = next((i for i, c in enumerate(adb_oslo_good.commands) if c.startswith("run:pull:")), -1)
        oslo_prov_idx = next((i for i, c in enumerate(adb_oslo_good.commands) if "--provision-stage6a" in c), -1)
        assert oslo_pull_idx >= 0 and oslo_prov_idx > oslo_pull_idx

        adb_oslo_missing_fw = _SimPassportAdb(oslo_props, fw_contents="")
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                run_deploy_flow(adb_oslo_missing_fw, fake_apk, fake_prov,
                                experimental_unverified_edition=True, acknowledged_unverified_write=True,
                                backup_root=td_path)
        except RuntimeError as exc:
            assert "MISSING_OR_UNVERIFIED_FIRMWARE_BUILD_ID" in str(exc)
        else:
            raise AssertionError("Experimental deploy accepted missing firmware build_id")
        assert not any("run:push" in c for c in adb_oslo_missing_fw.commands)

        adb_oslo_bad = _SimPassportAdb({**oslo_props, "gsm.version.baseband": "bad",
                                      "init.svc.imsqmidaemon": "running"}, fw_contents="build_id:AAA596")
        assert run_rollback_flow(adb_oslo_bad, fake_prov, post_reboot_sim_wait_sec=0,
                                 backup_root=td_path)["rollback"] == "COMPLETE"
        assert any("--rollback-all" in c for c in adb_oslo_bad.commands)

        adb_oslo_loss = _SimPassportAdb(oslo_props, post_reboot_sim="")
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                run_deploy_flow(adb_oslo_loss, fake_apk, fake_prov,
                                experimental_unverified_edition=True, acknowledged_unverified_write=True,
                                poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except RuntimeError as exc:
            assert "AUTOMATIC FIXED EFS ROLLBACK COMPLETED" in str(exc)
        else:
            raise AssertionError("Experimental radio loss did not trigger rollback")
        assert adb_oslo_loss.reboots == 2 and any("--rollback-all" in c for c in adb_oslo_loss.commands)

        # (g) v1.2.10-r1 Android 12 ROM-bundled IMS dual modes (efs-only + replace-rom-bundled-ims + symmetric rollback)
        class _SimBundledA12Adb(_SimPassportAdb):
            def __init__(self, *, build_tags: str = "test-keys", fail_install: bool = False):
                super().__init__(
                    {
                        **base_pp_props,
                        "ro.build.version.sdk": "32",
                        "ro.build.tags": build_tags,
                        "ro.lineage.version": "19.1-20261126-UNOFFICIAL-hoang-wseries",
                        "selinux": "Permissive",
                    },
                    fw_contents="build_id:AAB982",
                )
                self.fail_install = fail_install
                self.bundled_disabled = False
                self.official_installed = False
                self.supervisor_flag = ""

            def run(self, args: list[str], timeout: int = 60, check: bool = True) -> subprocess.CompletedProcess[str]:
                joined = " ".join(args)
                self.commands.append(f"run:{joined}")
                if args and args[0] == "install":
                    if self.fail_install:
                        raise RuntimeError("INSTALL_FAILED_SHARED_USER_INCOMPATIBLE")
                    self.official_installed = True
                elif args and args[0] == "uninstall" and len(args) > 1 and args[1] == IMS_PKG:
                    self.official_installed = False
                return subprocess.CompletedProcess(["adb", *args], 0, stdout="Success\n", stderr="")

            def shell(self, cmd: str, timeout: int = 60, check: bool = True) -> str:
                if cmd == "pm path com.passport.volte":
                    self.commands.append(f"shell:{cmd}")
                    return "package:/system/system_ext/priv-app/Volte/Volte.apk\n"
                if cmd == "pm list packages -d":
                    self.commands.append(f"shell:{cmd}")
                    return "package:com.passport.volte\n" if self.bundled_disabled else ""
                if cmd == "pm disable-user --user 0 com.passport.volte":
                    self.commands.append(f"shell:{cmd}")
                    self.bundled_disabled = True
                    return "Package com.passport.volte new state: disabled-user\n"
                if "pm enable com.passport.volte" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    self.bundled_disabled = False
                    return "Package com.passport.volte new state: enabled\n"
                if f"test -e {ROM_IMS_SUPERVISOR_DISABLE_FLAG}" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    return "YES\n" if self.supervisor_flag else "NO\n"
                if ROM_IMS_SUPERVISOR_MARKER in cmd:
                    self.commands.append(f"shell:{cmd}")
                    self.supervisor_flag = ROM_IMS_SUPERVISOR_MARKER
                    return ""
                if f"rm -f {ROM_IMS_SUPERVISOR_DISABLE_FLAG}" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    if "Qcom32 VoLTE" in self.supervisor_flag:
                        self.supervisor_flag = ""
                    return ""
                if cmd == f"dumpsys activity service {IMS_SERVICE} --qmi-probe":
                    self.commands.append(f"shell:{cmd}")
                    if self.official_installed:
                        return (
                            f"QCOM32_VOLTE_IMS_V1\nversion={EXPECTED_VERSION}\n"
                            "rilConnected=true\nvoiceImsReady=true\nfeatureReadyCalled=true\npublishedFrameworkReg=1\n"
                            '{"pdp_connected":1,"reg_status":2,"legacy_reg":1,"voip":2,"voip_rat":1}\n'
                        )
                    return ""
                if cmd == "dumpsys activity service com.passport.volte --qmi-probe":
                    self.commands.append(f"shell:{cmd}")
                    if not self.bundled_disabled:
                        return (
                            f"QCOM32_VOLTE_IMS_V1\nversion={EXPECTED_VERSION}\n"
                            "rilConnected=true\nvoiceImsReady=true\nfeatureReadyCalled=true\npublishedFrameworkReg=1\n"
                            '{"pdp_connected":1,"reg_status":2,"legacy_reg":1,"voip":2,"voip_rat":1}\n'
                        )
                    return ""
                if cmd == "dumpsys activity service com.android.phone/.TelephonyDebugService":
                    self.commands.append(f"shell:{cmd}")
                    return "mImsRegistered=true\n"
                return super().shell(cmd, timeout=timeout, check=check)

        # g1. Default deploy stays blocked when com.passport.volte is active
        adb_a12_default = _SimBundledA12Adb()
        blocked_default_a12 = False
        try:
            run_deploy_flow(adb_a12_default, fake_apk, fake_prov, poll_timeout_sec=0, poll_interval_sec=0.01, backup_root=td_path)
        except RuntimeError as exc:
            blocked_default_a12 = "--efs-only" in str(exc) and "--replace-rom-bundled-ims" in str(exc)
        assert blocked_default_a12 is True and not any("--provision-stage6a" in c for c in adb_a12_default.commands)

        # g2. EFS-only mode provisions Stage 6A EFS, skips APK install, preserves com.passport.volte
        adb_a12_efs = _SimBundledA12Adb(build_tags="release-keys")
        efs_res = run_deploy_flow(
            adb_a12_efs,
            None,
            fake_prov,
            efs_only=True,
            poll_timeout_sec=5,
            poll_interval_sec=0.01,
            backup_root=td_path,
        )
        assert efs_res["deploy_mode"] == "efs_only"
        assert efs_res["volte_stack_healthy"] is True
        assert efs_res["ims_service"]["package"] == "com.passport.volte"
        assert not adb_a12_efs.bundled_disabled and not adb_a12_efs.official_installed
        assert any("--provision-stage6a" in c for c in adb_a12_efs.commands)
        assert not any(c.startswith("run:install") for c in adb_a12_efs.commands)

        # g3. Replace mode rejects release-keys BEFORE disabling com.passport.volte or touching EFS
        adb_a12_rel = _SimBundledA12Adb(build_tags="release-keys")
        blocked_rel = False
        try:
            run_deploy_flow(
                adb_a12_rel,
                fake_apk,
                fake_prov,
                replace_rom_bundled_ims=True,
                poll_timeout_sec=5,
                poll_interval_sec=0.01,
                backup_root=td_path,
            )
        except RuntimeError as exc:
            blocked_rel = "release-keys" in str(exc) and "ZERO EFS items modified" in str(exc)
        assert blocked_rel is True and not adb_a12_rel.bundled_disabled and not adb_a12_rel.supervisor_flag
        assert not any("--provision-stage6a" in c for c in adb_a12_rel.commands)

        # g4. Replace mode restores com.passport.volte & supervisor flag if APK install fails (ZERO EFS writes!)
        adb_a12_fail_inst = _SimBundledA12Adb(build_tags="test-keys", fail_install=True)
        restored_on_fail = False
        try:
            run_deploy_flow(
                adb_a12_fail_inst,
                fake_apk,
                fake_prov,
                replace_rom_bundled_ims=True,
                poll_timeout_sec=5,
                poll_interval_sec=0.01,
                backup_root=td_path,
            )
        except RuntimeError as exc:
            restored_on_fail = "ZERO EFS items modified" in str(exc) and "restored" in str(exc)
        assert restored_on_fail is True
        assert not adb_a12_fail_inst.bundled_disabled and not adb_a12_fail_inst.supervisor_flag
        assert not any("--provision-stage6a" in c for c in adb_a12_fail_inst.commands)

        # g5. Replace mode end-to-end: disables supervisor & com.passport.volte, installs official APK before EFS, provisions EFS, reboots & verifies
        adb_a12_rep = _SimBundledA12Adb(build_tags="test-keys")
        rep_res = run_deploy_flow(
            adb_a12_rep,
            fake_apk,
            fake_prov,
            replace_rom_bundled_ims=True,
            poll_timeout_sec=5,
            poll_interval_sec=0.01,
            backup_root=td_path,
        )
        assert rep_res["deploy_mode"] == "replace_rom_bundled_ims"
        assert rep_res["volte_stack_healthy"] is True
        assert rep_res["ims_service"]["package"] == IMS_PKG and rep_res["ims_service"]["origin"] == "official"
        assert rep_res["disabled_rom_bundled_ims_packages"] == ["com.passport.volte"]
        assert adb_a12_rep.bundled_disabled is True and bool(adb_a12_rep.supervisor_flag)
        inst_idx = next(i for i, c in enumerate(adb_a12_rep.commands) if c.startswith("run:install"))
        prov_idx = next(i for i, c in enumerate(adb_a12_rep.commands) if "--provision-stage6a" in c)
        assert inst_idx < prov_idx, "Official APK install must succeed BEFORE writing EFS in replace mode"

        # g6. Once com.passport.volte is disabled, normal in-place upgrade-apk works without re-blocking
        upg_after_rep = run_upgrade_apk_flow(adb_a12_rep, fake_apk, do_reboot=False, poll_timeout_sec=5)
        assert upg_after_rep["apk_upgrade_verified"] is True

        # g7. Zero-EFS upgrade-apk --replace-rom-bundled-ims switches cleanly and forces reboot
        adb_a12_upg_rep = _SimBundledA12Adb(build_tags="test-keys")
        upg_rep_res = run_upgrade_apk_flow(
            adb_a12_upg_rep,
            fake_apk,
            do_reboot=False,
            replace_rom_bundled_ims=True,
            poll_timeout_sec=5,
        )
        assert upg_rep_res["apk_upgrade_verified"] is True and upg_rep_res["replace_rom_bundled_ims"] is True
        assert adb_a12_upg_rep.reboots == 1 and adb_a12_upg_rep.bundled_disabled is True
        assert not any("--provision-stage6a" in c for c in adb_a12_upg_rep.commands)

        # g8. Symmetric rollback uninstalls official APK, re-enables com.passport.volte, removes managed supervisor flag
        rb_a12 = run_rollback_flow(adb_a12_rep, fake_prov, post_reboot_sim_wait_sec=0, backup_root=td_path)
        assert rb_a12["rollback"] == "COMPLETE"
        assert rb_a12["restored_rom_bundled_ims_packages"] == ["com.passport.volte"]
        assert not adb_a12_rep.bundled_disabled and not adb_a12_rep.official_installed and not adb_a12_rep.supervisor_flag

        # g9. wait_after_reboot survives slow Android 12 adbd startup TimeoutExpired across retries
        class _SlowRebootAdb(AdbClient):
            def __init__(self) -> None:
                super().__init__("mock-adb", "MOCKSERIAL")
                self.wait_calls = 0

            def run(self, args: list[str], timeout: int = 60, check: bool = True) -> subprocess.CompletedProcess[str]:
                if args == ["wait-for-device"]:
                    self.wait_calls += 1
                    if self.wait_calls == 1:
                        raise subprocess.TimeoutExpired(["adb", *args], timeout)
                return subprocess.CompletedProcess(["adb", *args], 0, stdout="", stderr="")

            def shell(self, cmd: str, timeout: int = 60, check: bool = True) -> str:
                if cmd == "getprop sys.boot_completed":
                    return "1\n"
                if cmd == "cat /proc/sys/kernel/random/boot_id":
                    return "boot-slow-a12\n"
                return ""

        slow_adb = _SlowRebootAdb()
        with patch.object(time, "sleep", return_value=None):
            got_boot = slow_adb.wait_after_reboot("boot-old", timeout_sec=60)
        assert got_boot == "boot-slow-a12" and slow_adb.wait_calls == 2

        # (h) BlackBerry Priv (venice / MSM8992 / ARM64) verified profile, baseband guard, WDS+DSD+DCM deploy & rollback
        priv_prof = match_verified_profile("venice", "Priv", 30)
        assert priv_prof is not None and priv_prof["profile_id"] == PROFILE_VENICE_ID
        assert match_verified_profile("venice", "STV100-1", 30) is not None
        assert match_verified_profile("venice", "Priv", 31) is None

        fake_venice_prov = td_path / "venice_efs_provision_arm64"
        fake_venice_qmi = td_path / "venice_qmi_ctl_arm64"
        fake_venice_prov.write_bytes(b"venice-prov-placeholder")
        fake_venice_qmi.write_bytes(b"venice-qmi-placeholder")

        base_priv_props = {
            "ro.product.brand": "blackberry",
            "ro.product.device": "venice",
            "ro.product.model": "Priv",
            "ro.board.platform": "msm8992",
            "ro.product.cpu.abi": "arm64-v8a",
            "ro.build.tags": "test-keys",
            "ro.build.version.sdk": "30",
            "ro.lineage.version": "18.1-20260129-UNOFFICIAL-venice",
            "gsm.version.baseband": "6.2.c2-00007-M8994FAAAANAZM-1.73672.1.97850.1",
            "gsm.sim.state": "LOADED",
            "gsm.sim.operator.numeric": "46001",
            "gsm.network.type": "LTE",
            "init.svc.imsqmidaemon": "running",
            "sys.ims.QMI_DAEMON_STATUS": "1",
            "selinux": "Permissive",
            "boot_id": "priv-boot-0",
            "airplane_mode": "0",
        }

        class _SimPrivAdb(_SimPassportAdb):
            def shell(self, cmd: str, timeout: int = 60, check: bool = True) -> str:
                if "--provision-venice-volte" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    return "VENICE_PROVISION_OK\n"
                if "--rollback-venice-volte" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    return "VENICE_ROLLBACK_OK\n"
                if "--create-ims-profile" in cmd or "--dsd-set-ims-apn" in cmd or "--delete-profile" in cmd:
                    self.commands.append(f"shell:{cmd}")
                    return "VENICE_QMI_OK\n"
                if cmd == f"dumpsys activity service {IMS_SERVICE} --qmi-probe":
                    self.commands.append(f"shell:{cmd}")
                    return (
                        f"QCOM32_VOLTE_IMS_V1\nversion={EXPECTED_VERSION}\n"
                        "rilConnected=true\nvoiceImsReady=true\nfeatureReadyCalled=true\npublishedFrameworkReg=1\n"
                        '{"pdp_connected":1,"reg_status":2,"legacy_reg":1,"voip":2,"voip_rat":1}\n'
                    )
                if cmd == "dumpsys activity service com.android.phone/.TelephonyDebugService":
                    self.commands.append(f"shell:{cmd}")
                    return "mImsRegistered=true\n"
                return super().shell(cmd, timeout=timeout, check=check)

        # h1. Incompatible Priv baseband rejected BEFORE any push/write
        adb_priv_bad = _SimPrivAdb(base_priv_props, fw_contents="build_id:AAA111")
        blocked_priv_bb = False
        try:
            run_deploy_flow(
                adb_priv_bad, fake_apk, fake_venice_prov,
                qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
            )
        except RuntimeError as exc:
            blocked_priv_bb = "ZERO EFS items modified" in str(exc) and "AAQ289" in str(exc)
        assert blocked_priv_bb is True and not any("run:push" in c for c in adb_priv_bad.commands)

        # h2. Verified Priv deploy runs WDS + DSD + Standalone DCM EFS (NEVER QMI_IMSS 0x0053)
        adb_priv_ok = _SimPrivAdb(base_priv_props, fw_contents="build_id:AAQ289")
        priv_ident_check = verify_device_identity(adb_priv_ok, require_verified_efs_profile=False)
        assert priv_ident_check["legacy_ims_conflict"] is False, priv_ident_check
        priv_res = run_deploy_flow(
            adb_priv_ok, fake_apk, fake_venice_prov,
            qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
        )
        assert priv_res["volte_stack_healthy"] is True and priv_res["verified_firmware_build_id"] == "AAQ289"
        assert any("--create-ims-profile" in c for c in adb_priv_ok.commands)
        assert any("--dsd-set-ims-apn" in c for c in adb_priv_ok.commands)
        assert any("--provision-venice-volte" in c for c in adb_priv_ok.commands)
        assert not any("--imss-enable-volte" in c or "--provision-stage6a" in c for c in adb_priv_ok.commands)

        # h3. Verified Priv symmetric rollback runs --delete-ims-profile BEFORE --rollback-venice-volte (so EFS_SYNC persists it)
        adb_priv_ok.commands.clear()
        priv_rb = run_rollback_flow(
            adb_priv_ok, fake_venice_prov,
            qmi_ctl_path=fake_venice_qmi, post_reboot_sim_wait_sec=0, backup_root=td_path,
        )
        assert priv_rb["rollback"] == "COMPLETE"
        del_idx = next((i for i, c in enumerate(adb_priv_ok.commands) if "--delete-ims-profile" in c), -1)
        rb_idx = next((i for i, c in enumerate(adb_priv_ok.commands) if "--rollback-venice-volte" in c), -1)
        assert del_idx >= 0 and rb_idx > del_idx, f"expected --delete-ims-profile before --rollback-venice-volte: {adb_priv_ok.commands}"

        # h4. Cross-architecture binary guard refuses Passport binary on Priv and Priv binary on Passport
        try:
            _resolve_and_validate_provisioner_pair(True, fake_prov, fake_venice_qmi)
            raise AssertionError("Passport provisioner unexpectedly accepted for Priv")
        except ValueError:
            pass
        try:
            _resolve_and_validate_provisioner_pair(False, fake_venice_prov, None)
            raise AssertionError("Priv provisioner unexpectedly accepted for Passport")
        except ValueError:
            pass

        # h5. Priv radio_unavailable recovery_hint references AAQ289 (never Passport AAB982)
        priv_down_props = dict(base_priv_props)
        priv_down_props["gsm.sim.state"] = ""
        adb_priv_down = _SimPrivAdb(priv_down_props, fw_contents="build_id:AAQ289")
        priv_down_status = query_live_volte_status(adb_priv_down)
        assert priv_down_status["radio_unavailable"] is True
        assert "AAQ289" in str(priv_down_status.get("recovery_hint", ""))
        assert "AAB982" not in str(priv_down_status.get("recovery_hint", ""))

        # h6. Offline-audited Priv MPSS.BO.2.6.2.C2 basebands (AAV985/AAW068/AAQ280/AAQ281):
        #     fail-closed by default, mandatory raw EFS partition backup before experimental write,
        #     unaudited build_id AAA111 stays hard-blocked even with experimental opt-in.
        class _SimPrivBackupAdb(_SimPrivAdb):
            def __init__(self, props: dict[str, str], fw_contents: str, *, fail_backup: bool = False):
                super().__init__(props, fw_contents=fw_contents)
                self.fail_backup = fail_backup
                self.remote_blobs: dict[str, bytes] = {}

            def run(self, args: list[str], timeout: int = 30, check: bool = True) -> str:
                if args and args[0] == "pull" and len(args) == 3:
                    remote_p, local_p = args[1], args[2]
                    self.commands.append(f"run:pull:{remote_p}")
                    blob = self.remote_blobs.get(remote_p, b"")
                    if blob:
                        Path(local_p).write_bytes(blob)
                    return "1 file pulled\n"
                return super().run(args, timeout=timeout, check=check)

            def shell(self, cmd: str, timeout: int = 60, check: bool = True) -> str:
                if cmd.startswith("ls -la /dev/block/bootdevice/by-name"):
                    self.commands.append(f"shell:{cmd}")
                    if self.fail_backup:
                        return ""
                    return (
                        "lrwxrwxrwx 1 root root 21 modemst1 -> /dev/block/mmcblk0p19\n"
                        "lrwxrwxrwx 1 root root 21 modemst2 -> /dev/block/mmcblk0p20\n"
                        "lrwxrwxrwx 1 root root 20 fsg -> /dev/block/mmcblk0p5\n"
                        "lrwxrwxrwx 1 root root 21 fsc -> /dev/block/mmcblk0p21\n"
                        "lrwxrwxrwx 1 root root 21 nvuser -> /dev/block/mmcblk0p23\n"
                    )
                if cmd.startswith("dd if='/dev/block/bootdevice/by-name/"):
                    self.commands.append(f"shell:{cmd}")
                    m_in = re.search(r"by-name/([a-z0-9_]+)'", cmd)
                    m_out = re.search(r"of='([^']+)'", cmd)
                    assert m_in and m_out
                    pname, rtmp = m_in.group(1), m_out.group(1)
                    blob = f"RAW_EFS_BACKUP_{pname}".encode("utf-8")
                    self.remote_blobs[rtmp] = blob
                    return f"1+0 records out\n{sha256_bytes(blob)}  {rtmp}\n"
                return super().shell(cmd, timeout=timeout, check=check)

        priv_aav985_props = dict(base_priv_props)
        priv_aav985_props["gsm.version.baseband"] = "6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1"
        adb_aav_default = _SimPrivBackupAdb(priv_aav985_props, fw_contents="build_id:AAV985")
        raised_exp_err = False
        try:
            run_deploy_flow(
                adb_aav_default, fake_apk, fake_venice_prov,
                qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
            )
        except ExperimentalPrivBasebandError as exc:
            raised_exp_err = (
                exc.firmware_build_id == "AAV985"
                and "ZERO EFS items modified" in str(exc)
                and "--experimental-priv-baseband" in str(exc)
            )
        assert raised_exp_err is True and not any("run:push" in c for c in adb_aav_default.commands)

        # Without second acknowledgement, experimental_priv_baseband alone still refuses with ZERO writes
        adb_aav_noack = _SimPrivBackupAdb(priv_aav985_props, fw_contents="build_id:AAV985")
        refused_noack = False
        try:
            run_deploy_flow(
                adb_aav_noack, fake_apk, fake_venice_prov,
                qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
                experimental_priv_baseband=True, acknowledged_unverified_write=False,
            )
        except ExperimentalPrivBasebandError:
            refused_noack = True
        assert refused_noack is True and not any("run:push" in c for c in adb_aav_noack.commands)

        # If mandatory raw EFS partition backup fails, experimental deploy aborts with ZERO EFS writes
        adb_aav_bkfail = _SimPrivBackupAdb(priv_aav985_props, fw_contents="build_id:AAV985", fail_backup=True)
        aborted_bkfail = False
        try:
            run_deploy_flow(
                adb_aav_bkfail, fake_apk, fake_venice_prov,
                qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
                experimental_priv_baseband=True, acknowledged_unverified_write=True,
            )
        except RuntimeError as exc:
            aborted_bkfail = (not isinstance(exc, ExperimentalPrivBasebandError)) and "ZERO EFS items modified" in str(exc)
        assert aborted_bkfail is True and not any("run:push" in c for c in adb_aav_bkfail.commands)

        # With dual opt-in + healthy raw EFS backup, AAV985 backs up modemst1/modemst2/fsg/fsc BEFORE any modem write
        adb_aav_ok = _SimPrivBackupAdb(priv_aav985_props, fw_contents="build_id:AAV985")
        aav_res = run_deploy_flow(
            adb_aav_ok, fake_apk, fake_venice_prov,
            qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
            experimental_priv_baseband=True, acknowledged_unverified_write=True,
        )
        assert aav_res["volte_stack_healthy"] is True
        assert aav_res["experimental_priv_baseband"] is True
        assert aav_res["verified_firmware_build_id"] == "AAV985"
        bk_manifest_p = Path(str(aav_res["efs_partition_backup_directory"])) / "MANIFEST.json"
        assert bk_manifest_p.is_file()
        bk_manifest = json.loads(bk_manifest_p.read_text(encoding="utf-8"))
        assert {"modemst1", "modemst2", "fsg", "fsc"}.issubset({p["partition"] for p in bk_manifest["partitions"]})
        pull_idx = next((i for i, c in enumerate(adb_aav_ok.commands) if c.startswith("run:pull:")), -1)
        wds_idx = next((i for i, c in enumerate(adb_aav_ok.commands) if "--create-ims-profile" in c), -1)
        assert pull_idx >= 0 and wds_idx > pull_idx, f"expected raw EFS backup before WDS/EFS write: {adb_aav_ok.commands}"

        # Verify AAW068 / AAQ280 / AAQ281 also fail-closed by default and succeed only with dual opt-in + raw EFS backup
        for exp_fw, exp_bb in (
            ("AAW068", "6.2.c2-00007-M8994FAAAANAZM-1.88616.1.97840.1"),
            ("AAQ280", "6.2.c2-00007-M8994FAAAANAZM-1.88616.1.97840.1"),
            ("AAQ281", "6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1"),
        ):
            p_map = dict(base_priv_props)
            p_map["gsm.version.baseband"] = exp_bb
            adb_blk = _SimPrivBackupAdb(p_map, fw_contents=f"build_id:{exp_fw}")
            got_exp = False
            try:
                run_deploy_flow(
                    adb_blk, fake_apk, fake_venice_prov,
                    qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
                )
            except ExperimentalPrivBasebandError as exc:
                got_exp = exc.firmware_build_id == exp_fw and "ZERO EFS items modified" in str(exc)
            assert got_exp is True and not any("run:push" in c for c in adb_blk.commands)
            adb_go = _SimPrivBackupAdb(p_map, fw_contents=f"build_id:{exp_fw}")
            res_go = run_deploy_flow(
                adb_go, fake_apk, fake_venice_prov,
                qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
                experimental_priv_baseband=True, acknowledged_unverified_write=True,
            )
            assert res_go["volte_stack_healthy"] is True and res_go["experimental_priv_baseband"] is True and res_go["verified_firmware_build_id"] == exp_fw

        # Unaudited Priv build_id AAA111 stays hard-blocked (NOT ExperimentalPrivBasebandError) even with dual opt-in
        adb_priv_unaudited = _SimPrivBackupAdb(priv_aav985_props, fw_contents="build_id:AAA111")
        hard_blocked = False
        try:
            run_deploy_flow(
                adb_priv_unaudited, fake_apk, fake_venice_prov,
                qmi_ctl_path=fake_venice_qmi, poll_timeout_sec=5, poll_interval_sec=0.01, backup_root=td_path,
                experimental_priv_baseband=True, acknowledged_unverified_write=True,
            )
        except RuntimeError as exc:
            hard_blocked = (not isinstance(exc, ExperimentalPrivBasebandError)) and "ZERO EFS items modified" in str(exc)
        assert hard_blocked is True and not any("run:push" in c for c in adb_priv_unaudited.commands)

        # Standalone read-only backup-efs flow succeeds with zero EFS writes
        adb_bk_only = _SimPrivBackupAdb(priv_aav985_props, fw_contents="build_id:AAV985")
        bk_only_res = run_backup_efs_flow(adb_bk_only, backup_root=td_path)
        assert bk_only_res["efs_backup"] == "COMPLETE" and bk_only_res["efs_writes"] == 0
        assert bk_only_res["partitions_count"] == 5

        # i. v2.0.1-r1: ROM-integrated official org.octolab.qcom32ims detection, release-keys guard & zero-EFS restore-rom-ims
        assert is_system_apk_path("/system_ext/priv-app/Qcom32VolteIms/Qcom32VolteIms.apk") is True
        assert is_system_apk_path("/data/app/~~abc/org.octolab.qcom32ims/base.apk") is False
        assert format_short_ims_version("2.11-qcom32-volte") == "2.11"
        assert format_short_ims_version("2.12-qcom32-volte") == "2.12"
        assert format_short_ims_version("2.13-qcom32-volte") == "2.13"
        assert format_short_ims_version("2.14-qcom32-volte") == "2.14"
        assert format_short_ims_version("2.15-qcom32-volte") == "2.15"
        assert format_short_ims_version("2.16-qcom32-volte") == "2.16"
        assert format_short_ims_version("2.10-passport-volte") == "2.10"

        class _SimRomOfficialAdb(_SimPassportAdb):
            def __init__(self, props: dict[str, str], official_pm_path: str, rom_disabled: bool = False):
                super().__init__(props, fw_contents="build_id:AAB982")
                self.official_pm_path = official_pm_path
                self.rom_disabled = rom_disabled
                self.re_enabled = False
                self.uninstalled_official = False

            def run(self, args: list[str], timeout: int = 30, check: bool = True) -> str:
                if args[:2] == ["uninstall", IMS_PKG]:
                    self.commands.append(f"run:{' '.join(args)}")
                    self.uninstalled_official = True
                    return "Success\n"
                return super().run(args, timeout=timeout, check=check)

            def shell(self, cmd: str, timeout: int = 30, check: bool = True) -> str:
                if cmd.startswith(f"pm path {IMS_PKG}"):
                    return "" if self.uninstalled_official else f"package:{self.official_pm_path}\n"
                if cmd.startswith("pm path com.passport.volte"):
                    return "package:/system_ext/priv-app/PassportVolteIms/PassportVolteIms.apk\n" if (self.rom_disabled or self.re_enabled) else ""
                if cmd.startswith("pm list packages -d"):
                    return "package:com.passport.volte\n" if (self.rom_disabled and not self.re_enabled) else ""
                if cmd.startswith("pm enable --user 0 com.passport.volte"):
                    self.commands.append(f"shell:{cmd}")
                    self.re_enabled = True
                    return "Package com.passport.volte new state: enabled\n"
                if cmd.startswith("dumpsys package "):
                    return f"    versionName={EXPECTED_VERSION}\n    stopped=false\n"
                if "content://com.passport.volte.status" in cmd and self.re_enabled:
                    return (
                        "Result: Bundle[{version=2.10-qcom32-volte, ril_connected=true, voice_ims_ready=true, "
                        "feature_ready=true, published_framework_reg=1, pdp_connected=1, reg_status=2, "
                        "legacy_reg=1, voip=2, voip_rat=1}]"
                    )
                if cmd == "dumpsys activity service com.android.phone/.TelephonyDebugService":
                    return "mImsRegistered=true\n"
                return super().shell(cmd, timeout=timeout, check=check)

        # i1. ROM-integrated official org.octolab.qcom32ims on release-keys:
        #     standalone deploy/upgrade blocked cleanly, --efs-only allowed!
        rom_off_props = {
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.build.version.sdk": "32",
            "ro.build.version.release": "12",
            "ro.build.tags": "release-keys",
            "gsm.sim.state": "LOADED",
            "gsm.version.baseband": ".DI.4.0.1-00158-M8974AAAAANAZM-1",
            "gsm.network.type": "LTE",
        }
        adb_rom_off = _SimRomOfficialAdb(rom_off_props, "/system_ext/priv-app/Qcom32VolteIms/Qcom32VolteIms.apk")
        ident_rom_off = verify_device_identity(adb_rom_off, require_verified_efs_profile=False)
        assert ident_rom_off["official_ims_system_preinstalled"] is True
        assert ident_rom_off["ims_install_kind"] == "rom_official_system"
        blocked_rel_off = False
        try:
            authorize_device_operation(ident_rom_off, "deploy", rom_bundled_mode="block")
        except RuntimeError as exc:
            blocked_rel_off = "release-keys" in str(exc) and "--efs-only" in str(exc)
        assert blocked_rel_off is True, "release-keys ROM-integrated official IMS must block standalone overwrite"
        authorize_device_operation(ident_rom_off, "deploy", rom_bundled_mode="efs-only")

        # i2. Zero-EFS restore-rom-ims switches back cleanly with 0 EFS commands
        replaced_props = dict(rom_off_props)
        replaced_props["ro.build.tags"] = "test-keys"
        adb_restore = _SimRomOfficialAdb(
            replaced_props,
            "/data/app/~~xyz/org.octolab.qcom32ims/base.apk",
            rom_disabled=True,
        )
        ident_rep = verify_device_identity(adb_restore, require_verified_efs_profile=False)
        assert ident_rep["ims_install_kind"] == "official_replaced_fork"
        restore_res = run_restore_rom_ims_flow(adb_restore, poll_timeout_sec=5, poll_interval_sec=0.01)
        assert restore_res["restore_rom_ims"] == "COMPLETE"
        assert restore_res["efs_writes"] == 0
        assert restore_res["restored_rom_bundled_ims_packages"] == ["com.passport.volte"]
        assert any("run:uninstall org.octolab.qcom32ims" in c for c in adb_restore.commands)
        assert any("pm enable --user 0 com.passport.volte" in c for c in adb_restore.commands)
        assert not any("--provision-stage6a" in c or "--rollback-all" in c for c in adb_restore.commands)

    readiness_assertions = device_readiness.run_unit_tests()
    emit_json({"self_test": "PASS", "readiness_assertions": readiness_assertions,
               "edition_gate_cases": 32, "upstream_assertions": 89 + readiness_assertions}, out_json)
    return 0


def _resolve_and_validate_provisioner_pair(
    is_priv: bool,
    prov_path: Path | None,
    qmi_ctl_path: Path | None,
) -> tuple[Path, Path | None]:
    if is_priv:
        resolved_prov = prov_path if prov_path is not None else resolve_artifact(None, "venice_efs_provision_arm64")
        if "pp_regconfig_provision" in resolved_prov.name.lower():
            raise ValueError(
                f"Refusing cross-architecture provisioner `{resolved_prov.name}` for 64-bit BlackBerry Priv (venice)."
            )
        resolved_qmi = qmi_ctl_path if qmi_ctl_path is not None else resolve_artifact(None, "venice_qmi_ctl_arm64")
        return resolved_prov, resolved_qmi
    resolved_prov = (
        prov_path
        if prov_path is not None
        else resolve_artifact(None, "pp_regconfig_provision_v6", "build/regconfig-provision-v6/*/pp_regconfig_provision_v6")
    )
    low_name = resolved_prov.name.lower()
    if "venice_" in low_name or "arm64" in low_name:
        raise ValueError(
            f"Refusing cross-architecture provisioner `{resolved_prov.name}` for 32-bit BlackBerry Passport."
        )
    return resolved_prov, None


def run_deploy_flow(
    adb: AdbClient,
    apk_path: Path | None,
    prov_path: Path | None,
    on_progress: Callable[[str], None] | None = None,
    experimental_unverified_edition: bool = False,
    acknowledged_unverified_write: bool = False,
    expected_identity: dict[str, object] | None = None,
    poll_timeout_sec: int = 90,
    poll_interval_sec: float = 4.0,
    backup_root: Path | None = None,
    efs_only: bool = False,
    replace_rom_bundled_ims: bool = False,
    allow_custom_signed_apk: bool = False,
    qmi_ctl_path: Path | None = None,
    experimental_priv_baseband: bool = False,
) -> dict[str, object]:
    def step(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    if efs_only and replace_rom_bundled_ims:
        raise ValueError("Cannot combine --efs-only with --replace-rom-bundled-ims.")
    if not efs_only and apk_path is None:
        raise ValueError("apk_path is required unless efs_only=True.")

    rom_bundled_mode = "efs-only" if efs_only else ("replace" if replace_rom_bundled_ims else "block")

    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    if expected_identity is not None and any(ident[k] != expected_identity[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed after confirmation; deployment stopped.")
    if ident["experimental_unverified_edition"]:
        print("\n" + "=" * 72 + "\n" + EXPERIMENTAL_BANNER + "\n" + "=" * 72, file=sys.stderr)
    authorize_device_operation(
        ident,
        "deploy",
        experimental=experimental_unverified_edition,
        acknowledged=acknowledged_unverified_write,
        rom_bundled_mode=rom_bundled_mode,
        allow_custom_signed_apk=allow_custom_signed_apk,
    )
    step("Modem EFS write risk: make an independent off-device backup. The inspection log is not a restorable backup.")
    if on_progress is None:
        print("Modem EFS write risk: make an independent off-device backup; the inspection log is not a restorable backup.", file=sys.stderr)
    step("Enabling ADB Root (UID 0) & rechecking target device profile...")
    adb.ensure_root()
    ident_after_root = verify_device_identity(adb, require_verified_efs_profile=False)
    if any(ident_after_root[k] != ident[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed after authorization; deployment stopped.")
    ident = ident_after_root
    authorize_device_operation(
        ident,
        "deploy",
        experimental=experimental_unverified_edition,
        acknowledged=acknowledged_unverified_write,
        rom_bundled_mode=rom_bundled_mode,
        allow_custom_signed_apk=allow_custom_signed_apk,
    )
    if "LOADED" not in str(ident["sim_state"]):
        raise RuntimeError(f"SIM must be LOADED before deployment (got {ident['sim_state']!r}).")

    is_priv = is_priv_venice_identity(ident)
    resolved_prov, resolved_qmi = _resolve_and_validate_provisioner_pair(is_priv, prov_path, qmi_ctl_path)
    step("Checking ROM & baseband compatibility..." if is_priv else "Checking ROM legacy IMS daemons & Passport baseband compatibility...")
    env_info = validate_passport_deploy_environment(
        adb,
        ident,
        experimental_priv_baseband=experimental_priv_baseband,
        acknowledged_unverified_write=acknowledged_unverified_write,
    )
    is_exp_priv_bb = bool(is_priv and env_info.get("experimental_priv_firmware"))
    if is_exp_priv_bb:
        step(
            f"{EXPERIMENTAL_BANNER} — Proceeding with offline-audited Priv baseband "
            f"{env_info['firmware_build_id']} ({env_info['baseband']}) after explicit confirmation."
        )

    if not efs_only:
        step("Cleaning up any superseded legacy IMS package...")
        cleanup_legacy_packages(adb, include_manager=False)

    replace_state: dict[str, object] = {"disabled_packages": [], "created_supervisor_disable_flag": False}
    apk_installed_early = False
    raw_active_bundled = ident.get("rom_bundled_ims_packages")
    active_bundled = [str(p) for p in raw_active_bundled] if isinstance(raw_active_bundled, list) else []

    if replace_rom_bundled_ims and active_bundled:
        assert apk_path is not None
        step(
            f"Disabling ROM-bundled IMS ({', '.join(active_bundled)}) & ROM IMS supervisor (non-destructive, reversible) "
            "and verifying official Qcom32VolteIms.apk install BEFORE touching EFS..."
        )
        replace_state = disable_rom_bundled_ims_for_replace(adb, active_bundled)
        try:
            adb.run(["install", "-r", str(apk_path)], timeout=120)
            apk_installed_early = True
        except Exception as install_exc:
            restore_rom_bundled_ims_packages(
                adb,
                list(replace_state.get("disabled_packages", [])),
                remove_managed_supervisor_flag=bool(replace_state.get("created_supervisor_disable_flag")),
            )
            raise RuntimeError(
                f"Official Qcom32VolteIms.apk install failed (ZERO EFS items modified; ROM-bundled {', '.join(active_bundled)} restored): {install_exc}"
            ) from install_exc

    root_dir = backup_root if backup_root is not None else persistent_backup_root()
    backup_dir = root_dir / ("volte-ctl-deploy-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    raw_efs_backup: dict[str, object] | None = None

    if is_priv:
        assert resolved_qmi is not None
        if is_exp_priv_bb:
            step(
                "Experimental Priv baseband safety gate: taking mandatory verified off-device raw EFS partition backup "
                "(modemst1/modemst2/fsg/fsc) BEFORE any modem write..."
            )
            raw_efs_backup = backup_raw_efs_partitions(adb, backup_dir, is_priv=True, on_progress=step)
        try:
            step(f"Saving Priv EFS inspection log (not a restorable backup) to {backup_dir}...")
            adb.run(["push", str(resolved_prov), REMOTE_TMP_VENICE_PROVISIONER], timeout=30)
            adb.run(["push", str(resolved_qmi), REMOTE_TMP_VENICE_QMI_CTL], timeout=30)
            adb.shell(f"chmod 0700 {REMOTE_TMP_VENICE_PROVISIONER} {REMOTE_TMP_VENICE_QMI_CTL}")

            inspect_before = adb.shell(f"{REMOTE_TMP_VENICE_PROVISIONER} --inspect-state", timeout=60)
            (backup_dir / "efs-inspect-before.txt").write_text(inspect_before, encoding="utf-8")

            step("Configuring Priv WDS IMS profile3 & QMI_DSD IMS APN mapping (never sends QMI_IMSS 0x0053)...")
            qmi_wds = adb.shell(f"{REMOTE_TMP_VENICE_QMI_CTL} --create-ims-profile", timeout=60)
            qmi_dsd = adb.shell(f"{REMOTE_TMP_VENICE_QMI_CTL} --dsd-set-ims-apn", timeout=60)
            (backup_dir / "venice-qmi-setup.txt").write_text(qmi_wds + "\n" + qmi_dsd, encoding="utf-8")

            step("Provisioning Priv MPSS.BO.2.6 Standalone DCM + IMS EFS (53 items + EFS_SYNC)...")
            prov_out = adb.shell(f"{REMOTE_TMP_VENICE_PROVISIONER} --provision-venice-volte", timeout=120)
            (backup_dir / "efs-provision-venice.txt").write_text(prov_out, encoding="utf-8")
        finally:
            adb.shell(f"rm -f {REMOTE_TMP_VENICE_PROVISIONER} {REMOTE_TMP_VENICE_QMI_CTL}", check=False)
    else:
        if bool(ident.get("experimental_unverified_edition")):
            step(
                "Experimental Passport edition safety gate: taking mandatory verified off-device raw EFS partition backup "
                "(modemst1/modemst2/fsg) BEFORE any modem write..."
            )
            raw_efs_backup = backup_raw_efs_partitions(adb, backup_dir, is_priv=False, on_progress=step)
        try:
            step(f"Saving EFS inspection log (not a restorable backup) to {backup_dir}...")
            adb.run(["push", str(resolved_prov), REMOTE_TMP_PROVISIONER], timeout=30)
            adb.shell(f"chmod 0700 {REMOTE_TMP_PROVISIONER}")

            inspect_before = adb.shell(f"{REMOTE_TMP_PROVISIONER} --inspect-state", timeout=60)
            (backup_dir / "efs-inspect-before.txt").write_text(inspect_before, encoding="utf-8")

            step("Provisioning Stage 6A modem EFS items + IPV4V6 profile4 + EFS_SYNC...")
            prov_out = adb.shell(f"{REMOTE_TMP_PROVISIONER} --provision-stage6a", timeout=90)
            (backup_dir / "efs-provision-stage6a.txt").write_text(prov_out, encoding="utf-8")
        finally:
            adb.shell(f"rm -f {REMOTE_TMP_PROVISIONER}", check=False)

    if efs_only:
        if bool(ident.get("official_ims_system_preinstalled")):
            step("EFS-only mode: preserving ROM-integrated official org.octolab.qcom32ims & applying persistent CarrierConfig...")
            adb.shell(
                f"am broadcast -n {IMS_ADMIN_RECEIVER} -a {IMS_ADMIN_ACTION} "
                "--es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages",
                timeout=30,
                check=False,
            )
        else:
            step("EFS-only mode: preserving existing ROM-bundled IMS service (zero APK install)...")
    else:
        assert apk_path is not None
        if not apk_installed_early:
            step(f"Installing Qcom32VolteIms.apk v{TARGET_IMS_SHORT} & applying persistent CarrierConfig...")
            adb.run(["install", "-r", str(apk_path)], timeout=120)
        else:
            step(f"Applying persistent CarrierConfig override for official Qcom32VolteIms.apk v{TARGET_IMS_SHORT}...")
        adb.shell(
            f"am broadcast -n {IMS_ADMIN_RECEIVER} -a {IMS_ADMIN_ACTION} "
            "--es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages",
            timeout=30,
        )
        pkg_dump = adb.shell(f"dumpsys package {IMS_PKG}", timeout=30)
        if parse_package_stopped(pkg_dump) is not False:
            raise RuntimeError(f"{IMS_PKG} remained stopped=true after apply_override broadcast")

    step("Rebooting phone normally & waiting for hands-free IMS / VoLTE registration...")
    new_boot = adb.wait_after_reboot(str(ident["boot_id"]))
    expected_pkg = None if efs_only else (IMS_PKG if replace_rom_bundled_ims else None)
    try:
        ready_status = poll_until_volte_ready(
            adb,
            timeout_sec=poll_timeout_sec,
            poll_interval_sec=poll_interval_sec,
            expected_ims_package=expected_pkg,
        )
    except VoltePollTimeoutError as poll_err:
        last_status = poll_err.last_status
        post_ident = last_status.get("identity", {})
        if isinstance(post_ident, dict) and is_post_deploy_radio_unavailable(post_ident):
            step(
                "ALERT: Cellular radio/SIM failed to initialize after reboot (gsm.sim.state=''). "
                "Attempting automatic fixed EFS rollback; original values and signal recovery are not guaranteed..."
            )
            (backup_dir / "post-deploy-radio-unavailable.json").write_text(
                json.dumps(last_status, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            try:
                rb_res = run_rollback_flow(
                    adb,
                    resolved_prov,
                    on_progress=on_progress,
                    uninstall_manager=False,
                    backup_root=backup_root,
                    qmi_ctl_path=resolved_qmi,
                )
            except Exception as rb_exc:
                raise RuntimeError(
                    "Post-reboot cellular radio/SIM became unavailable (gsm.sim.state=''), AND automatic rollback "
                    f"encountered an error ({rb_exc}). Check the failure before attempting manual `rollback`. "
                    f"Pre-rollback failure snapshot: {json.dumps(last_status)}"
                ) from poll_err
            rb_ident = rb_res.get("identity", {})
            restored_sim = rb_ident.get("sim_state") if isinstance(rb_ident, dict) else None
            if is_priv:
                rb_kind = "SYMMETRIC"
                req_en = "LineageOS 18.1 (`venice`) and stock BlackBerry Priv `AAQ289` (`MPSS.BO.2.6`) modem firmware"
                req_zh = "LineageOS 18.1 与原厂 `AAQ289` (`MPSS.BO.2.6`) 基带镜像"
                if raw_efs_backup is not None:
                    req_en += f" (raw off-device EFS backup preserved at {raw_efs_backup['backup_dir']})"
                    req_zh += f"（原始机外 EFS 分区备份已保存在 {raw_efs_backup['backup_dir']}）"
            else:
                rb_kind = "FIXED"
                req_en = "Enforcing LineageOS 18.1 (`lineage-18.1-20260129-UNOFFICIAL-wseries`) and BlackBerry Android `AAB982` `NON-HLOS.bin` baseband"
                req_zh = "Enforcing 版 LineageOS 18.1 与 `AAB982` 基带镜像"
                if raw_efs_backup is not None:
                    req_en += f" (raw off-device EFS backup preserved at {raw_efs_backup['backup_dir']})"
                    req_zh += f"（原始机外 EFS 分区备份已保存在 {raw_efs_backup['backup_dir']}）"
            raise RuntimeError(
                "Post-reboot cellular radio/SIM became unavailable (gsm.sim.state='') on this ROM/baseband combination; "
                f"AUTOMATIC {rb_kind} EFS ROLLBACK COMPLETED (observed post-rollback sim_state={restored_sim!r}); original values and signal recovery are not guaranteed. "
                f"Please verify you are running {req_en} before trying again. / "
                f"重启后检测到基带/SIM 未就绪 (gsm.sim.state='')，已自动执行基带回滚并重启 (重启后 sim_state={restored_sim!r})；不保证恢复原值或信号。"
                f"请确认刷入 {req_zh} 后再重新激活。 "
                f"Pre-rollback failure snapshot: {json.dumps(last_status)}"
            ) from poll_err
        raise

    ready_status["deploy_mode"] = "efs_only" if efs_only else ("replace_rom_bundled_ims" if replace_rom_bundled_ims else "standard")
    if replace_state["disabled_packages"]:
        ready_status["disabled_rom_bundled_ims_packages"] = replace_state["disabled_packages"]
    ready_status["post_reboot_boot_id"] = new_boot
    ready_status["backup_directory"] = str(backup_dir)
    if raw_efs_backup is not None:
        if is_priv:
            ready_status["experimental_priv_baseband"] = True
        else:
            ready_status["experimental_unverified_edition"] = True
        ready_status["efs_partition_backup_directory"] = raw_efs_backup["backup_dir"]
        ready_status["efs_partition_backup"] = raw_efs_backup
        part_list = "modemst1/modemst2/fsg/fsc" if is_priv else "modemst1/modemst2/fsg"
        ready_status["backup_limitation"] = (
            f"Raw EFS partition backup ({part_list}) saved off-device with SHA-256 manifest; "
            "the separate EFS inspection log contains hashes only."
        )
    else:
        ready_status["backup_limitation"] = "Inspection log and hashes only; not a restorable EFS backup."
    ready_status["verified_firmware_build_id"] = env_info["firmware_build_id"]
    if apk_path is not None and not efs_only:
        ready_status["apk_sha256"] = sha256_bytes(apk_path.read_bytes())
    ready_status["provisioner_sha256"] = sha256_bytes(resolved_prov.read_bytes())
    return ready_status


def poll_until_apk_bound(
    adb: AdbClient,
    require_registered: bool = False,
    timeout_sec: int = 35,
    expected_ims_package: str | None = None,
) -> dict[str, object]:
    if require_registered:
        status = poll_until_volte_ready(
            adb,
            timeout_sec=max(timeout_sec, 90),
            expected_ims_package=expected_ims_package,
        )
        status["apk_upgrade_verified"] = True
        return status

    def _bound_ok(st: dict[str, object]) -> bool:
        svc = st.get("ims_service", {})
        ident = st.get("identity", {})
        ok = (
            isinstance(svc, dict)
            and svc.get("present") is True
            and svc.get("version") == EXPECTED_VERSION
            and svc.get("ril_connected") is True
            and svc.get("feature_ready") is True
        )
        if not ok:
            return False
        if expected_ims_package:
            if svc.get("package") != expected_ims_package:
                return False
            if expected_ims_package == IMS_PKG and isinstance(ident, dict) and ident.get("rom_bundled_ims_present") is True:
                return False
        return True

    deadline = time.time() + timeout_sec
    last_status: dict[str, object] = {}
    bound_since: float | None = None
    while time.time() < deadline:
        last_status = query_live_volte_status(adb)
        is_bound = _bound_ok(last_status)
        if is_bound and last_status.get("volte_stack_healthy") is True:
            last_status["apk_upgrade_verified"] = True
            return last_status
        if is_bound:
            if bound_since is None:
                bound_since = time.time()
            elif time.time() - bound_since >= 16.0:
                last_status["apk_upgrade_verified"] = True
                return last_status
        time.sleep(3.0)

    if _bound_ok(last_status):
        last_status["apk_upgrade_verified"] = True
        return last_status
    raise RuntimeError(
        f"Upgraded {IMS_PKG} ({EXPECTED_VERSION}) did not bind to ImsResolver + rild within {timeout_sec}s: "
        f"{json.dumps(last_status)}"
    )


def run_upgrade_apk_flow(
    adb: AdbClient,
    apk_path: Path,
    do_reboot: bool,
    on_progress: Callable[[str], None] | None = None,
    require_registered: bool = False,
    replace_rom_bundled_ims: bool = False,
    allow_custom_signed_apk: bool = False,
    poll_timeout_sec: int = 35,
    experimental_unverified_edition: bool = False,
) -> dict[str, object]:
    if on_progress:
        on_progress(
            "Verifying device identity & replacing ROM-bundled IMS with official Qcom32VolteIms.apk (zero EFS writes)..."
            if replace_rom_bundled_ims
            else "Verifying device identity & upgrading Qcom32VolteIms.apk in-place (zero EFS writes)..."
        )
    rom_bundled_mode = "replace" if replace_rom_bundled_ims else "block"
    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(
        ident,
        "upgrade",
        experimental=experimental_unverified_edition,
        rom_bundled_mode=rom_bundled_mode,
        allow_custom_signed_apk=allow_custom_signed_apk,
    )
    raw_active_bundled = ident.get("rom_bundled_ims_packages")
    active_bundled = [str(p) for p in raw_active_bundled] if isinstance(raw_active_bundled, list) else []
    replace_state: dict[str, object] = {"disabled_packages": [], "created_supervisor_disable_flag": False}

    if replace_rom_bundled_ims and active_bundled:
        if on_progress:
            on_progress(f"Enabling ADB Root & disabling ROM-bundled IMS ({', '.join(active_bundled)}) non-destructively...")
        adb.ensure_root()
        ident = verify_device_identity(adb, require_verified_efs_profile=False)
        authorize_device_operation(
            ident,
            "upgrade",
            experimental=experimental_unverified_edition,
            rom_bundled_mode="replace",
            allow_custom_signed_apk=allow_custom_signed_apk,
        )
        raw_active_bundled = ident.get("rom_bundled_ims_packages")
        active_bundled = [str(p) for p in raw_active_bundled] if isinstance(raw_active_bundled, list) else []
        replace_state = disable_rom_bundled_ims_for_replace(adb, active_bundled)

    cleanup_legacy_packages(adb, include_manager=False)
    try:
        adb.run(["install", "-r", str(apk_path)], timeout=120)
    except Exception as install_exc:
        if replace_state["disabled_packages"]:
            restore_rom_bundled_ims_packages(
                adb,
                list(replace_state.get("disabled_packages", [])),
                remove_managed_supervisor_flag=bool(replace_state.get("created_supervisor_disable_flag")),
            )
            raise RuntimeError(
                f"Official Qcom32VolteIms.apk install failed (zero EFS writes; ROM-bundled {', '.join(active_bundled)} restored): {install_exc}"
            ) from install_exc
        raise

    adb.shell(
        f"am broadcast -n {IMS_ADMIN_RECEIVER} -a {IMS_ADMIN_ACTION} "
        "--es op apply_override --es cmd apply_override --include-stopped-packages",
        timeout=30,
    )
    effective_reboot = do_reboot or bool(replace_state["disabled_packages"])
    expected_pkg = IMS_PKG if replace_rom_bundled_ims else None
    if effective_reboot:
        if on_progress:
            on_progress("Rebooting phone normally & verifying hands-free VoLTE / IMS binding...")
        new_boot = adb.wait_after_reboot(str(ident["boot_id"]))
        status = poll_until_apk_bound(
            adb,
            require_registered=require_registered,
            timeout_sec=max(poll_timeout_sec, 90),
            expected_ims_package=expected_pkg,
        )
        status["post_reboot_boot_id"] = new_boot
    else:
        status = poll_until_apk_bound(
            adb,
            require_registered=require_registered,
            timeout_sec=poll_timeout_sec,
            expected_ims_package=expected_pkg,
        )
    if replace_state["disabled_packages"]:
        status["replace_rom_bundled_ims"] = True
        status["disabled_rom_bundled_ims_packages"] = replace_state["disabled_packages"]
    status["upgraded_apk_sha256"] = sha256_bytes(apk_path.read_bytes())
    return status


def run_install_manager_flow(
    adb: AdbClient,
    manager_apk_path: Path,
    on_progress: Callable[[str], None] | None = None,
    experimental_unverified_edition: bool = False,
) -> dict[str, object]:
    if on_progress:
        on_progress("Verifying device identity & installing Qcom32VolteManager.apk...")
    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(ident, "install-manager", experimental=experimental_unverified_edition)
    cleanup_legacy_packages(adb, include_manager=True)
    adb.run(["install", "-r", str(manager_apk_path)], timeout=120)
    return {
        "installed_package": MANAGER_PKG,
        "manager_apk_sha256": sha256_bytes(manager_apk_path.read_bytes()),
        "identity": ident,
    }


def run_rollback_flow(
    adb: AdbClient,
    prov_path: Path | None,
    on_progress: Callable[[str], None] | None = None,
    uninstall_manager: bool = True,
    post_reboot_sim_wait_sec: int = 20,
    backup_root: Path | None = None,
    qmi_ctl_path: Path | None = None,
) -> dict[str, object]:
    def step(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(ident, "rollback")
    is_priv = is_priv_venice_identity(ident)
    resolved_prov, resolved_qmi = _resolve_and_validate_provisioner_pair(is_priv, prov_path, qmi_ctl_path)
    step("Enabling ADB Root & clearing CarrierConfig overrides..." if is_priv else "Enabling ADB Root, stopping any legacy vendor IMS daemons & clearing CarrierConfig overrides...")
    adb.ensure_root()
    after_root = verify_device_identity(adb, require_verified_efs_profile=False)
    if any(after_root[k] != ident[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed before rollback; operation stopped.")
    ident = after_root
    authorize_device_operation(ident, "rollback")

    if not is_priv:
        adb.shell(
            "setprop sys.ims.DATA_DAEMON_STATUS 0; setprop sys.ims.QMI_DAEMON_STATUS 0; "
            "stop imscmservice ims_rtp_daemon imsdatadaemon imsqmidaemon 2>/dev/null || true",
            timeout=15,
            check=False,
        )
    cleanup_legacy_packages(adb, include_manager=uninstall_manager)
    adb.shell(
        "timeout 10 content call --uri content://org.octolab.qcom32ims.status "
        "--method clear_override >/dev/null 2>&1 || true",
        timeout=20,
        check=False,
    )
    adb.shell(
        f"am broadcast -n {IMS_ADMIN_RECEIVER} -a {IMS_ADMIN_ACTION} "
        "--es op clear_override --es cmd clear_override --include-stopped-packages",
        timeout=25,
        check=False,
    )
    adb.shell(
        "rm -f /data/user_de/0/com.android.phone/files/carrierconfig-org.octolab.qcom32ims-*.xml "
        "/data/user_de/0/com.android.phone/files/carrierconfig-org.passport.volteims-*.xml "
        "/data/user_de/0/com.android.phone/files/carrierconfig-com.passport.volte-*.xml "
        "/data/user_de/0/com.android.phone/files/*override*.xml && sync",
        timeout=20,
        check=False,
    )
    adb.run(["uninstall", IMS_PKG], timeout=30, check=False)
    if uninstall_manager:
        adb.run(["uninstall", MANAGER_PKG], timeout=30, check=False)
    adb.shell("setprop persist.radio.fallbackmode ''", timeout=15, check=False)

    raw_disabled_bundled = ident.get("rom_bundled_ims_disabled_packages")
    disabled_bundled = [str(p) for p in raw_disabled_bundled] if isinstance(raw_disabled_bundled, list) else []
    restored_bundled = restore_rom_bundled_ims_packages(
        adb,
        disabled_bundled,
        remove_managed_supervisor_flag=True,
    )

    root_dir = backup_root if backup_root is not None else persistent_backup_root()
    backup_dir = root_dir / ("volte-ctl-rollback-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    if is_priv:
        assert resolved_qmi is not None
        try:
            step("Running Priv WDS IMS profile cleanup + symmetric EFS rollback + EFS_SYNC...")
            adb.run(["push", str(resolved_prov), REMOTE_TMP_VENICE_PROVISIONER], timeout=30)
            adb.run(["push", str(resolved_qmi), REMOTE_TMP_VENICE_QMI_CTL], timeout=30)
            adb.shell(f"chmod 0700 {REMOTE_TMP_VENICE_PROVISIONER} {REMOTE_TMP_VENICE_QMI_CTL}")
            qmi_del = adb.shell(f"{REMOTE_TMP_VENICE_QMI_CTL} --delete-ims-profile", timeout=60, check=False)
            rb_out = adb.shell(f"{REMOTE_TMP_VENICE_PROVISIONER} --rollback-venice-volte", timeout=120)
            (backup_dir / "efs-rollback-venice.txt").write_text(qmi_del + "\n" + rb_out, encoding="utf-8")
        finally:
            adb.shell(f"rm -f {REMOTE_TMP_VENICE_PROVISIONER} {REMOTE_TMP_VENICE_QMI_CTL}", check=False)
    else:
        try:
            step("Running fixed EFS cleanup + EFS_SYNC (not original-value restoration)...")
            adb.run(["push", str(resolved_prov), REMOTE_TMP_PROVISIONER], timeout=30)
            adb.shell(f"chmod 0700 {REMOTE_TMP_PROVISIONER}")
            try:
                rb_out = adb.shell(f"{REMOTE_TMP_PROVISIONER} --rollback-all", timeout=90)
            except Exception as exc:
                raise RuntimeError(
                    f"Fixed EFS rollback over `/dev/diag` failed ({exc}). "
                    "If Hexagon MPSS cannot boot or `/dev/diag` is unreachable (e.g. BB10 RCFS radio or incompatible `modem` image "
                    "crashing while `IMS_enable=01`), restore your off-device `modemst1`/`modemst2`/`fsg` backup first, or flash "
                    "unmodified BlackBerry Android `AAB982` `NON-HLOS.bin` to the `modem` partition so MPSS + `/dev/diag` come online "
                    "before retrying `rollback`. / "
                    f"通过 `/dev/diag` 执行固定基带回滚失败（{exc}）。若当前 `modem` 分区仍为原厂 BB10 射频或旧基带导致基带 DSP 未能启动，"
                    "若有刷机前手机外的 `modemst1`/`modemst2`/`fsg` 独立备份请优先恢复；否则请先刷入原版黑莓 Android `AAB982` 的 `NON-HLOS.bin` "
                    "到 `modem` 分区使 `/dev/diag` 上线后再试回滚（固定回滚不保证恢复单机原值或信号）。"
                ) from exc
            (backup_dir / "efs-rollback-all.txt").write_text(rb_out, encoding="utf-8")
        finally:
            adb.shell(f"rm -f {REMOTE_TMP_PROVISIONER}", check=False)

    step("Rebooting phone normally after fixed EFS cleanup...")
    new_boot = adb.wait_after_reboot(str(ident["boot_id"]))
    post_ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(post_ident, "rollback")
    sim_deadline = time.time() + post_reboot_sim_wait_sec
    while time.time() < sim_deadline:
        cur_sim = str(post_ident.get("sim_state") or "").strip().upper()
        if any(tok in cur_sim for tok in ("LOADED", "READY", "ABSENT", "PIN_REQUIRED", "PUK_REQUIRED")):
            break
        time.sleep(2.0)
        post_ident = verify_device_identity(adb, require_verified_efs_profile=False)
        authorize_device_operation(post_ident, "rollback")
    return {
        "rollback": "COMPLETE",
        "post_reboot_boot_id": new_boot,
        "rollback_log_directory": str(backup_dir),
        "restored_rom_bundled_ims_packages": restored_bundled,
        "identity": post_ident,
    }


def run_restore_rom_ims_flow(
    adb: AdbClient,
    do_reboot: bool = True,
    on_progress: Callable[[str], None] | None = None,
    poll_timeout_sec: int = 90,
    poll_interval_sec: float = 4.0,
) -> dict[str, object]:
    """Switch back from official org.octolab.qcom32ims to a previously paused ROM-bundled IMS package
    with ZERO modem EFS writes (keeps VoLTE modem provisioning intact)."""
    def step(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(ident, "restore-rom-ims")
    raw_disabled = ident.get("rom_bundled_ims_disabled_packages")
    disabled_pkgs = [str(p) for p in raw_disabled] if isinstance(raw_disabled, list) else []
    if not disabled_pkgs:
        raise RuntimeError(
            "No paused ROM-bundled IMS package found on this device (zero changes made). / "
            "未检测到曾暂停的系统内置 VoLTE 包，无需切回（未做任何改动）。"
        )

    step("Enabling ADB Root (UID 0) to switch back to ROM built-in IMS (zero modem EFS writes)...")
    adb.ensure_root()
    after_root = verify_device_identity(adb, require_verified_efs_profile=False)
    if any(after_root[k] != ident[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed before restore-rom-ims; operation stopped.")
    ident = after_root
    authorize_device_operation(ident, "restore-rom-ims")
    raw_disabled = ident.get("rom_bundled_ims_disabled_packages")
    disabled_pkgs = [str(p) for p in raw_disabled] if isinstance(raw_disabled, list) else []
    if not disabled_pkgs:
        raise RuntimeError("No paused ROM-bundled IMS package found after root check.")

    step("Clearing official IMS CarrierConfig override & uninstalling org.octolab.qcom32ims (zero EFS writes)...")
    adb.shell(
        "timeout 10 content call --uri content://org.octolab.qcom32ims.status "
        "--method clear_override >/dev/null 2>&1 || true",
        timeout=20,
        check=False,
    )
    adb.shell(
        f"am broadcast -n {IMS_ADMIN_RECEIVER} -a {IMS_ADMIN_ACTION} "
        "--es op clear_override --es cmd clear_override --include-stopped-packages",
        timeout=25,
        check=False,
    )
    adb.shell(
        "rm -f /data/user_de/0/com.android.phone/files/carrierconfig-org.octolab.qcom32ims-*.xml "
        "/data/user_de/0/com.android.phone/files/*override*.xml && sync",
        timeout=20,
        check=False,
    )
    adb.run(["uninstall", IMS_PKG], timeout=30, check=False)

    step(f"Re-enabling ROM built-in IMS ({', '.join(disabled_pkgs)}) & clearing managed pause flag...")
    restored_bundled = restore_rom_bundled_ims_packages(
        adb,
        disabled_pkgs,
        remove_managed_supervisor_flag=True,
    )
    if not restored_bundled:
        raise RuntimeError(f"Failed to re-enable ROM built-in IMS package(s): {', '.join(disabled_pkgs)}")

    new_boot: str | None = None
    if do_reboot:
        step("Rebooting phone normally & verifying ROM built-in IMS recovery (zero EFS writes)...")
        new_boot = adb.wait_after_reboot(str(ident["boot_id"]))
        target_pkg = restored_bundled[0]
        try:
            post_status = poll_until_volte_ready(
                adb,
                timeout_sec=poll_timeout_sec,
                poll_interval_sec=poll_interval_sec,
                expected_ims_package=target_pkg,
            )
        except VoltePollTimeoutError as poll_err:
            post_status = poll_err.last_status
    else:
        post_status = query_live_volte_status(adb)

    post_status["restore_rom_ims"] = "COMPLETE"
    post_status["efs_writes"] = 0
    post_status["post_reboot_boot_id"] = new_boot
    post_status["restored_rom_bundled_ims_packages"] = restored_bundled
    return post_status


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adb", default=None, help="Path to adb binary")
    ap.add_argument("--serial", default=None, help="Optional ADB device serial")
    ap.add_argument("--out-json", default=None, help="Optional file path to write JSON output")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    sub.add_parser("self-test", help="Run offline unit tests for parsers, profile guards, catalog & PII redaction")
    sub.add_parser("status", help="Read-only live VoLTE, ImsResolver & QMI_IMSA status check")
    sub.add_parser(
        "backup-efs",
        help="Read-only ADB Root dump of raw EFS partitions (modemst1/modemst2/fsg/fsc) off-device with SHA-256 verification",
    )
    sub.add_parser(
        "inspect-device",
        help="100% read-only 4-Gate readiness check for any connected 32-bit Qualcomm phone + AI/GitHub porting guide",
    )
    p_models = sub.add_parser(
        "list-models",
        help="List Passport editions and candidate 32-bit Qualcomm families",
    )
    p_models.add_argument("--query", default=None, help="Optional model/codename filter (e.g. oslo, klte, cancro)")

    p_deploy = sub.add_parser("deploy", help="Guarded modem EFS provisioning + APK install + reboot verification (Passport & Priv)")
    p_deploy.add_argument("--apk", default=None, help="Path to signed Multi-ABI Qcom32VolteIms.apk")
    p_deploy.add_argument("--provisioner", default=None, help="Path to provisioner binary (auto-selects ARM32 Passport or ARM64 Priv)")
    p_deploy.add_argument("--qmi-ctl", default=None, help="Optional path to ARM64 venice_qmi_ctl_arm64 (Priv only)")
    deploy_rom_mode = p_deploy.add_mutually_exclusive_group()
    deploy_rom_mode.add_argument(
        "--efs-only",
        action="store_true",
        help="Provision Stage 6A modem EFS only and preserve existing ROM-bundled IMS (no APK install)",
    )
    deploy_rom_mode.add_argument(
        "--replace-rom-bundled-ims",
        action="store_true",
        help="Non-destructively disable ROM-bundled IMS & supervisor, provision Stage 6A EFS, and install official org.octolab.qcom32ims (requires test-keys; reversible via rollback)",
    )
    p_deploy.add_argument("--experimental-unverified-edition", action="store_true", help="Opt in to an unverified Passport edition; separate confirmation also required")
    p_deploy.add_argument(
        "--experimental-priv-baseband",
        action="store_true",
        help="Opt in to an offline-audited Priv MPSS.BO.2.6.2.C2 baseband (AAV985/AAW068/AAQ280/AAQ281); separate confirmation and automatic off-device raw EFS partition backup also required",
    )
    p_deploy.add_argument("--i-understand-unverified-baseband-write", action="store_true", help="Second explicit acknowledgement for non-interactive experimental use")

    p_oslo = sub.add_parser("prepare-oslo-rom", help="Check or repair legacy IMS init on the tested oslo ROM")
    oslo_action = p_oslo.add_mutually_exclusive_group()
    oslo_action.add_argument("--apply", action="store_true", help="Back up the original init files and remove the conflicting services in Recovery")
    oslo_action.add_argument("--restore", metavar="BACKUP_DIRECTORY", help="Restore this phone's original init files after EFS has been restored")

    p_upg = sub.add_parser("upgrade-apk", help="In-place Qcom32VolteIms.apk upgrade (zero EFS writes)")
    p_upg.add_argument("--apk", default=None, help="Path to signed Qcom32VolteIms.apk")
    p_upg.add_argument("--reboot", action="store_true", help="Reboot and verify hands-free VoLTE restoration")
    p_upg.add_argument(
        "--require-registered",
        action="store_true",
        help="Require active SIM carrier VoLTE registration after APK upgrade",
    )
    p_upg.add_argument(
        "--replace-rom-bundled-ims",
        action="store_true",
        help="Non-destructively disable ROM-bundled IMS & supervisor and switch to official org.octolab.qcom32ims with zero EFS writes (implies reboot)",
    )
    p_upg.add_argument(
        "--experimental-unverified-edition",
        action="store_true",
        help="Allow zero-EFS APK upgrade on recognized unverified Passport editions (oslo/wichita/keian/wseries/windermere)",
    )

    p_mgr = sub.add_parser("install-manager", help="Install optional on-device companion app Qcom32VolteManager.apk")
    p_mgr.add_argument("--manager-apk", default=None, help="Path to signed Qcom32VolteManager.apk")
    p_mgr.add_argument(
        "--experimental-unverified-edition",
        action="store_true",
        help="Allow zero-EFS companion manager install on recognized unverified Passport editions",
    )

    p_rb = sub.add_parser("rollback", help="Run fixed/symmetric EFS cleanup, uninstall APK, and reboot")
    p_rb.add_argument("--provisioner", default=None, help="Path to provisioner binary (auto-selects ARM32 Passport or ARM64 Priv)")
    p_rb.add_argument("--qmi-ctl", default=None, help="Optional path to ARM64 venice_qmi_ctl_arm64 (Priv only)")

    sub.add_parser(
        "restore-rom-ims",
        help="Switch back from official org.octolab.qcom32ims to paused ROM-bundled IMS with ZERO modem EFS writes",
    )

    args = ap.parse_args(argv)
    if args.subcmd == "self-test":
        return cmd_self_test(args.out_json)
    if args.subcmd == "list-models":
        entries = device_readiness.list_catalog_entries(args.query)
        emit_json(
            {
                "github_repo": device_readiness.GITHUB_REPO_URL,
                "builtin_ai_skills": [device_readiness.SKILL_PATH_AGENTS, device_readiness.SKILL_PATH_CLAUDE],
                "count": len(entries),
                "families": entries,
            },
            args.out_json,
        )
        return 0

    adb = AdbClient(resolve_adb(args.adb), args.serial)
    if args.subcmd == "prepare-oslo-rom":
        emit_json(oslo_rom.run(adb, verify_device_identity, persistent_backup_root,
                              apply=args.apply, restore=args.restore), args.out_json)
        return 0
    if args.subcmd == "status":
        emit_json(query_live_volte_status(adb), args.out_json)
        return 0
    if args.subcmd == "backup-efs":
        emit_json(run_backup_efs_flow(adb), args.out_json)
        return 0
    if args.subcmd == "inspect-device":
        emit_json(device_readiness.run_readonly_readiness_audit(adb), args.out_json)
        return 0
    if args.subcmd == "deploy":
        ident = verify_device_identity(adb, require_verified_efs_profile=False)
        acknowledged = False
        if ident["experimental_unverified_edition"] or args.experimental_priv_baseband:
            print("\n" + "=" * 72 + "\n" + EXPERIMENTAL_BANNER + "\n" + "=" * 72, file=sys.stderr)
            explicit_opt_in = bool(
                args.experimental_unverified_edition if ident["experimental_unverified_edition"] else args.experimental_priv_baseband
            )
            acknowledged = confirm_experimental_write(
                explicit_opt_in,
                args.i_understand_unverified_baseband_write,
                is_tty=bool(sys.stdin and sys.stdin.isatty()),
            )
        rom_mode = "efs-only" if args.efs_only else ("replace" if args.replace_rom_bundled_ims else "block")
        authorize_device_operation(
            ident,
            "deploy",
            experimental=args.experimental_unverified_edition,
            acknowledged=acknowledged,
            rom_bundled_mode=rom_mode,
            allow_custom_signed_apk=bool(args.apk),
        )
        apk = None if args.efs_only else resolve_artifact(args.apk, "Qcom32VolteIms.apk")
        if is_priv_venice_identity(ident):
            prov = resolve_artifact(args.provisioner, "venice_efs_provision_arm64")
            qmi_ctl = resolve_artifact(args.qmi_ctl, "venice_qmi_ctl_arm64")
        else:
            prov = resolve_artifact(args.provisioner, "pp_regconfig_provision_v6", "build/regconfig-provision-v6/*/pp_regconfig_provision_v6")
            qmi_ctl = None
        emit_json(
            run_deploy_flow(
                adb,
                apk,
                prov,
                experimental_unverified_edition=args.experimental_unverified_edition,
                acknowledged_unverified_write=acknowledged,
                expected_identity=ident,
                efs_only=args.efs_only,
                replace_rom_bundled_ims=args.replace_rom_bundled_ims,
                allow_custom_signed_apk=bool(args.apk),
                qmi_ctl_path=qmi_ctl,
                experimental_priv_baseband=args.experimental_priv_baseband,
            ),
            args.out_json,
        )
        return 0
    if args.subcmd == "upgrade-apk":
        apk = resolve_artifact(args.apk, "Qcom32VolteIms.apk")
        emit_json(
            run_upgrade_apk_flow(
                adb,
                apk,
                args.reboot,
                require_registered=args.require_registered,
                replace_rom_bundled_ims=args.replace_rom_bundled_ims,
                allow_custom_signed_apk=bool(args.apk),
                experimental_unverified_edition=args.experimental_unverified_edition,
            ),
            args.out_json,
        )
        return 0
    if args.subcmd == "install-manager":
        mgr = resolve_artifact(args.manager_apk, "Qcom32VolteManager.apk")
        emit_json(
            run_install_manager_flow(
                adb,
                mgr,
                experimental_unverified_edition=args.experimental_unverified_edition,
            ),
            args.out_json,
        )
        return 0
    if args.subcmd == "rollback":
        rb_ident = verify_device_identity(adb, require_verified_efs_profile=False)
        if is_priv_venice_identity(rb_ident):
            prov = resolve_artifact(args.provisioner, "venice_efs_provision_arm64")
            qmi_ctl = resolve_artifact(args.qmi_ctl, "venice_qmi_ctl_arm64")
        else:
            prov = resolve_artifact(args.provisioner, "pp_regconfig_provision_v6", "build/regconfig-provision-v6/*/pp_regconfig_provision_v6")
            qmi_ctl = None
        emit_json(run_rollback_flow(adb, prov, qmi_ctl_path=qmi_ctl), args.out_json)
        return 0
    if args.subcmd == "restore-rom-ims":
        emit_json(run_restore_rom_ims_flow(adb), args.out_json)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
