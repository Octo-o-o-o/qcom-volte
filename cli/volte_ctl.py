#!/usr/bin/env python3
"""Standalone deployment, health-status, APK upgrade, companion-app install, and factory-rollback CLI
for the Qcom32 VoLTE & IMS Stack (32-bit Qualcomm Legacy Platforms on Android 11 / 12; first verified
device profile: BlackBerry Passport `wolverine` / `MSM8974` on LineageOS 18.1 / 19.1).

Works identically in the research monorepo, standalone source-available export, portable ZIP,
and PyInstaller single-file Windows EXE (`zero` third-party Python dependencies).

Commands:
  python3 cli/volte_ctl.py self-test        # Run offline parser, profile-guard, catalog & PII-redaction unit tests
  python3 cli/volte_ctl.py status           # Read-only live VoLTE / QMI_IMSA / ImsResolver health check
  python3 cli/volte_ctl.py inspect-device   # 100% read-only 4-Gate readiness check + AI & GitHub self-porting guide
  python3 cli/volte_ctl.py list-models      # List Passport editions and candidate 32-bit Qualcomm families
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
EXPECTED_VERSION = "2.10-qcom32-volte"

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


def authorize_device_operation(identity: dict[str, object], operation: str, *,
                               experimental: bool = False, acknowledged: bool = False) -> None:
    verified = identity.get("verified_efs_profile") is True
    unverified = identity.get("experimental_unverified_edition") is True
    raw_bundled = identity.get("rom_bundled_ims_packages")
    bundled_pkgs = [str(p) for p in raw_bundled] if isinstance(raw_bundled, list) else []
    rom_bundled = bool(identity.get("rom_bundled_ims_present")) or bool(bundled_pkgs)
    if operation == "rollback":
        if verified or unverified:
            return
        raise RuntimeError("Rollback refused: device is not a recognized Passport edition on Android 11 / 12 (API 30-32).")
    if operation in ("deploy", "upgrade") and rom_bundled:
        pkg_list = ", ".join(bundled_pkgs) if bundled_pkgs else ", ".join(ROM_BUNDLED_IMS_PKGS)
        raise RuntimeError(
            f"Refusing standalone IMS {operation} (ZERO EFS items modified): this ROM already bundles a fork of Qcom32VolteIms ({pkg_list}). "
            "Installing org.octolab.qcom32ims alongside it would create dual-IMS rild_ims0 contention. "
            "Use `status`, `inspect-device`, `install-manager`, or `rollback` instead. / "
            f"已安全拦截（未改动任何基带 EFS 项）：当前 ROM 已内置 Qcom32VolteIms 衍生服务（{pkg_list}），"
            "叠加安装独立包会导致双 IMS 争抢 rild_ims0；请改用只读状态检查、安装管理 App 或固定回滚。"
        )
    if operation == "deploy":
        if verified or (unverified and experimental and acknowledged):
            return
        if unverified:
            raise RuntimeError(EXPERIMENTAL_BANNER + "\nBaseband write refused: both --experimental-unverified-edition and typed confirmation (or --i-understand-unverified-baseband-write) are required.")
        raise RuntimeError("Baseband write refused: no verified Passport profile matches this device.")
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


def detect_rom_bundled_ims(adb: AdbClient) -> list[str]:
    found: list[str] = []
    for pkg in ROM_BUNDLED_IMS_PKGS:
        out = adb.shell(f"pm path {pkg}", timeout=10, check=False).strip()
        if out.startswith("package:"):
            found.append(pkg)
    return found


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
            w = self.run(["wait-for-device"], timeout=30, check=False)
            if w.returncode == 0:
                boot_done = self.shell("getprop sys.boot_completed", timeout=15, check=False).strip()
                new_boot = self.shell("cat /proc/sys/kernel/random/boot_id", timeout=15, check=False).strip()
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
            "(official LineageOS builds use Enforcing; Qcom32 VoLTE never lowers SELinux mode)."
        )
    raise RuntimeError(f"Unexpected SELinux mode {selinux!r}; expected `Enforcing` (or custom-ROM `Permissive`).")


class VoltePollTimeoutError(RuntimeError):
    def __init__(self, message: str, last_status: dict[str, object]):
        super().__init__(message)
        self.last_status = last_status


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
    legacy_conflict = device_readiness.assess_legacy_ims_daemon_conflict(legacy_svc_states, sys_ims_props)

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
    rom_bundled_pkgs = detect_rom_bundled_ims(adb)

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
        "rom_bundled_ims_present": bool(rom_bundled_pkgs),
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


def validate_passport_deploy_environment(adb: AdbClient, ident: dict[str, object]) -> dict[str, str]:
    """Pre-flight ROM & baseband safety guard executed BEFORE any modem EFS write on Passport."""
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
        out["recovery_hint"] = (
            "Cellular radio/SIM failed to initialize (gsm.sim.state=''). Consider fixed `rollback` and check ROM and AAB982 baseband. "
            "Original EFS values and signal recovery are not guaranteed."
        )
    return out


def poll_until_volte_ready(
    adb: AdbClient,
    timeout_sec: int = 90,
    poll_interval_sec: float = 4.0,
) -> dict[str, object]:
    deadline = time.time() + timeout_sec
    last_status: dict[str, object] = query_live_volte_status(adb)
    if last_status.get("volte_stack_healthy") is True:
        return last_status
    while time.time() < deadline:
        time.sleep(poll_interval_sec)
        last_status = query_live_volte_status(adb)
        if last_status.get("volte_stack_healthy") is True:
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
    verified = {"verified_efs_profile": True, "experimental_unverified_edition": False}
    authorize_device_operation(verified, "deploy")
    authorize_device_operation(verified, "rollback")
    for op in ("deploy", "rollback"):
        try:
            authorize_device_operation({"verified_efs_profile": False, "experimental_unverified_edition": False}, op,
                                       experimental=True, acknowledged=True)
            raise AssertionError("non-Passport EFS write unexpectedly allowed")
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
        def __init__(self, props: dict[str, str], fw_contents: str = "build_id:AAB982", post_reboot_sim: str = "LOADED"):
            super().__init__("mock-adb", "MOCKSERIAL")
            self.props = dict(props)
            self.fw_contents = fw_contents
            self.post_reboot_sim = post_reboot_sim
            self.commands: list[str] = []
            self.reboots = 0

        def ensure_root(self) -> None:
            self.commands.append("ensure_root")

        def run(self, args: list[str], timeout: int = 60, check: bool = True) -> subprocess.CompletedProcess[str]:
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

        adb_oslo_good = _SimPassportAdb(oslo_props)
        with patch.object(this_module, "poll_until_volte_ready", return_value={"volte_stack_healthy": True}), \
             contextlib.redirect_stderr(io.StringIO()):
            ready = run_deploy_flow(adb_oslo_good, fake_apk, fake_prov,
                                    experimental_unverified_edition=True, acknowledged_unverified_write=True,
                                    backup_root=td_path)
        assert ready["verified_firmware_build_id"] == "AAB982"
        assert "not a restorable" in str(ready["backup_limitation"])
        assert any("--provision-stage6a" in c for c in adb_oslo_good.commands)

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

    readiness_assertions = device_readiness.run_unit_tests()
    emit_json({"self_test": "PASS", "readiness_assertions": readiness_assertions,
               "edition_gate_cases": 28, "upstream_assertions": 37 + readiness_assertions}, out_json)
    return 0


def run_deploy_flow(
    adb: AdbClient,
    apk_path: Path,
    prov_path: Path,
    on_progress: Callable[[str], None] | None = None,
    experimental_unverified_edition: bool = False,
    acknowledged_unverified_write: bool = False,
    expected_identity: dict[str, object] | None = None,
    poll_timeout_sec: int = 90,
    poll_interval_sec: float = 4.0,
    backup_root: Path | None = None,
) -> dict[str, object]:
    def step(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    if expected_identity is not None and any(ident[k] != expected_identity[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed after confirmation; deployment stopped.")
    if ident["experimental_unverified_edition"]:
        print("\n" + "=" * 72 + "\n" + EXPERIMENTAL_BANNER + "\n" + "=" * 72, file=sys.stderr)
    authorize_device_operation(ident, "deploy", experimental=experimental_unverified_edition,
                               acknowledged=acknowledged_unverified_write)
    step("Modem EFS write risk: make an independent off-device backup. The inspection log is not a restorable backup.")
    if on_progress is None:
        print("Modem EFS write risk: make an independent off-device backup; the inspection log is not a restorable backup.", file=sys.stderr)
    step("Enabling ADB Root (UID 0) & rechecking target device profile...")
    adb.ensure_root()
    ident_after_root = verify_device_identity(adb, require_verified_efs_profile=False)
    if any(ident_after_root[k] != ident[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed after authorization; deployment stopped.")
    ident = ident_after_root
    authorize_device_operation(ident, "deploy", experimental=experimental_unverified_edition,
                               acknowledged=acknowledged_unverified_write)
    if "LOADED" not in str(ident["sim_state"]):
        raise RuntimeError(f"SIM must be LOADED before deployment (got {ident['sim_state']!r}).")

    step("Checking ROM legacy IMS daemons & Passport baseband compatibility...")
    env_info = validate_passport_deploy_environment(adb, ident)

    step("Cleaning up any superseded legacy IMS package...")
    cleanup_legacy_packages(adb, include_manager=False)

    root_dir = backup_root if backup_root is not None else persistent_backup_root()
    backup_dir = root_dir / ("volte-ctl-deploy-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_dir.mkdir(parents=True, exist_ok=True)

    try:
        step(f"Saving EFS inspection log (not a restorable backup) to {backup_dir}...")
        adb.run(["push", str(prov_path), REMOTE_TMP_PROVISIONER], timeout=30)
        adb.shell(f"chmod 0700 {REMOTE_TMP_PROVISIONER}")

        inspect_before = adb.shell(f"{REMOTE_TMP_PROVISIONER} --inspect-state", timeout=60)
        (backup_dir / "efs-inspect-before.txt").write_text(inspect_before, encoding="utf-8")

        step("Provisioning Stage 6A modem EFS items + IPV4V6 profile4 + EFS_SYNC...")
        prov_out = adb.shell(f"{REMOTE_TMP_PROVISIONER} --provision-stage6a", timeout=90)
        (backup_dir / "efs-provision-stage6a.txt").write_text(prov_out, encoding="utf-8")
    finally:
        adb.shell(f"rm -f {REMOTE_TMP_PROVISIONER}", check=False)

    step("Installing Qcom32VolteIms.apk v2.10 & applying persistent CarrierConfig...")
    adb.run(["install", "-r", str(apk_path)], timeout=60)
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
    try:
        ready_status = poll_until_volte_ready(
            adb,
            timeout_sec=poll_timeout_sec,
            poll_interval_sec=poll_interval_sec,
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
                    prov_path,
                    on_progress=on_progress,
                    uninstall_manager=False,
                    backup_root=backup_root,
                )
            except Exception as rb_exc:
                raise RuntimeError(
                    "Post-reboot cellular radio/SIM became unavailable (gsm.sim.state=''), AND automatic rollback "
                    f"encountered an error ({rb_exc}). Check the failure before attempting manual `rollback`. "
                    f"Pre-rollback failure snapshot: {json.dumps(last_status)}"
                ) from poll_err
            rb_ident = rb_res.get("identity", {})
            restored_sim = rb_ident.get("sim_state") if isinstance(rb_ident, dict) else None
            raise RuntimeError(
                "Post-reboot cellular radio/SIM became unavailable (gsm.sim.state='') on this ROM/baseband combination; "
                f"AUTOMATIC FIXED EFS ROLLBACK COMPLETED (observed post-rollback sim_state={restored_sim!r}); original values and signal recovery are not guaranteed. "
                "Please verify you are running Enforcing LineageOS 18.1 (`lineage-18.1-20260129-UNOFFICIAL-wseries`) "
                "and BlackBerry Android `AAB982` `NON-HLOS.bin` baseband before trying again. / "
                f"重启后检测到基带/SIM 未就绪 (gsm.sim.state='')，已自动执行固定基带回滚并重启 (重启后 sim_state={restored_sim!r})；不保证恢复原值或信号。"
                "请确认刷入 Enforcing 版 LineageOS 18.1 与 `AAB982` 基带镜像后再重新激活。 "
                f"Pre-rollback failure snapshot: {json.dumps(last_status)}"
            ) from poll_err
        raise

    ready_status["post_reboot_boot_id"] = new_boot
    ready_status["backup_directory"] = str(backup_dir)
    ready_status["backup_limitation"] = "Inspection log and hashes only; not a restorable EFS backup."
    ready_status["verified_firmware_build_id"] = env_info["firmware_build_id"]
    ready_status["apk_sha256"] = sha256_bytes(apk_path.read_bytes())
    ready_status["provisioner_sha256"] = sha256_bytes(prov_path.read_bytes())
    return ready_status


def poll_until_apk_bound(
    adb: AdbClient,
    require_registered: bool = False,
    timeout_sec: int = 35,
) -> dict[str, object]:
    if require_registered:
        status = poll_until_volte_ready(adb, timeout_sec=max(timeout_sec, 90))
        status["apk_upgrade_verified"] = True
        return status

    deadline = time.time() + timeout_sec
    last_status: dict[str, object] = {}
    bound_since: float | None = None
    while time.time() < deadline:
        last_status = query_live_volte_status(adb)
        svc = last_status.get("ims_service", {})
        is_bound = (
            isinstance(svc, dict)
            and svc.get("present") is True
            and svc.get("version") == EXPECTED_VERSION
            and svc.get("ril_connected") is True
            and svc.get("feature_ready") is True
        )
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

    svc = last_status.get("ims_service", {})
    if (
        isinstance(svc, dict)
        and svc.get("present") is True
        and svc.get("version") == EXPECTED_VERSION
        and svc.get("ril_connected") is True
        and svc.get("feature_ready") is True
    ):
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
) -> dict[str, object]:
    if on_progress:
        on_progress("Verifying device identity & upgrading Qcom32VolteIms.apk in-place (zero EFS writes)...")
    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(ident, "upgrade")
    cleanup_legacy_packages(adb, include_manager=False)
    adb.run(["install", "-r", str(apk_path)], timeout=60)
    adb.shell(
        f"am broadcast -n {IMS_ADMIN_RECEIVER} -a {IMS_ADMIN_ACTION} "
        "--es op apply_override --es cmd apply_override --include-stopped-packages",
        timeout=30,
    )
    if do_reboot:
        if on_progress:
            on_progress("Rebooting phone normally & verifying hands-free VoLTE restoration...")
        adb.wait_after_reboot(str(ident["boot_id"]))
        status = poll_until_apk_bound(adb, require_registered=require_registered, timeout_sec=90)
    else:
        status = poll_until_apk_bound(adb, require_registered=require_registered, timeout_sec=35)
    status["upgraded_apk_sha256"] = sha256_bytes(apk_path.read_bytes())
    return status


def run_install_manager_flow(
    adb: AdbClient,
    manager_apk_path: Path,
    on_progress: Callable[[str], None] | None = None,
) -> dict[str, object]:
    if on_progress:
        on_progress("Verifying device identity & installing Qcom32VolteManager.apk...")
    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(ident, "install-manager")
    cleanup_legacy_packages(adb, include_manager=True)
    adb.run(["install", "-r", str(manager_apk_path)], timeout=60)
    return {
        "installed_package": MANAGER_PKG,
        "manager_apk_sha256": sha256_bytes(manager_apk_path.read_bytes()),
        "identity": ident,
    }


def run_rollback_flow(
    adb: AdbClient,
    prov_path: Path,
    on_progress: Callable[[str], None] | None = None,
    uninstall_manager: bool = True,
    post_reboot_sim_wait_sec: int = 20,
    backup_root: Path | None = None,
) -> dict[str, object]:
    def step(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    ident = verify_device_identity(adb, require_verified_efs_profile=False)
    authorize_device_operation(ident, "rollback")
    step("Enabling ADB Root, stopping any legacy vendor IMS daemons & clearing CarrierConfig overrides...")
    adb.ensure_root()
    after_root = verify_device_identity(adb, require_verified_efs_profile=False)
    if any(after_root[k] != ident[k] for k in ("device", "model", "sdk", "boot_id")):
        raise RuntimeError("Device identity changed before rollback; operation stopped.")
    ident = after_root
    authorize_device_operation(ident, "rollback")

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
        "/data/user_de/0/com.android.phone/files/*override*.xml && sync",
        timeout=20,
        check=False,
    )
    adb.run(["uninstall", IMS_PKG], timeout=30, check=False)
    if uninstall_manager:
        adb.run(["uninstall", MANAGER_PKG], timeout=30, check=False)
    adb.shell("setprop persist.radio.fallbackmode ''", timeout=15, check=False)

    root_dir = backup_root if backup_root is not None else persistent_backup_root()
    backup_dir = root_dir / ("volte-ctl-rollback-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    try:
        step("Running fixed EFS cleanup + EFS_SYNC (not original-value restoration)...")
        adb.run(["push", str(prov_path), REMOTE_TMP_PROVISIONER], timeout=30)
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
        "identity": post_ident,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adb", default=None, help="Path to adb binary")
    ap.add_argument("--serial", default=None, help="Optional ADB device serial")
    ap.add_argument("--out-json", default=None, help="Optional file path to write JSON output")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    sub.add_parser("self-test", help="Run offline unit tests for parsers, profile guards, catalog & PII redaction")
    sub.add_parser("status", help="Read-only live VoLTE, ImsResolver & QMI_IMSA status check")
    sub.add_parser(
        "inspect-device",
        help="100% read-only 4-Gate readiness check for any connected 32-bit Qualcomm phone + AI/GitHub porting guide",
    )
    p_models = sub.add_parser(
        "list-models",
        help="List Passport editions and candidate 32-bit Qualcomm families",
    )
    p_models.add_argument("--query", default=None, help="Optional model/codename filter (e.g. oslo, klte, cancro)")

    p_deploy = sub.add_parser("deploy", help="Guarded Stage 6A modem EFS provisioning + APK install + reboot verification")
    p_deploy.add_argument("--apk", default=None, help="Path to signed Qcom32VolteIms.apk")
    p_deploy.add_argument("--provisioner", default=None, help="Path to ARM32 pp_regconfig_provision_v6")
    p_deploy.add_argument("--experimental-unverified-edition", action="store_true", help="Opt in to an unverified Passport edition; separate confirmation also required")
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

    p_mgr = sub.add_parser("install-manager", help="Install optional on-device companion app Qcom32VolteManager.apk")
    p_mgr.add_argument("--manager-apk", default=None, help="Path to signed Qcom32VolteManager.apk")

    p_rb = sub.add_parser("rollback", help="Run fixed EFS cleanup, uninstall APK, and reboot; does not restore original bytes")
    p_rb.add_argument("--provisioner", default=None, help="Path to ARM32 pp_regconfig_provision_v6")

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
    if args.subcmd == "inspect-device":
        emit_json(device_readiness.run_readonly_readiness_audit(adb), args.out_json)
        return 0
    if args.subcmd == "deploy":
        ident = verify_device_identity(adb, require_verified_efs_profile=False)
        acknowledged = False
        if ident["experimental_unverified_edition"]:
            print("\n" + "=" * 72 + "\n" + EXPERIMENTAL_BANNER + "\n" + "=" * 72, file=sys.stderr)
            acknowledged = confirm_experimental_write(args.experimental_unverified_edition,
                args.i_understand_unverified_baseband_write, is_tty=bool(sys.stdin and sys.stdin.isatty()))
        authorize_device_operation(ident, "deploy", experimental=args.experimental_unverified_edition, acknowledged=acknowledged)
        apk = resolve_artifact(args.apk, "Qcom32VolteIms.apk")
        prov = resolve_artifact(args.provisioner, "pp_regconfig_provision_v6", "build/regconfig-provision-v6/*/pp_regconfig_provision_v6")
        emit_json(run_deploy_flow(adb, apk, prov, experimental_unverified_edition=args.experimental_unverified_edition,
                                  acknowledged_unverified_write=acknowledged, expected_identity=ident), args.out_json)
        return 0
    if args.subcmd == "upgrade-apk":
        apk = resolve_artifact(args.apk, "Qcom32VolteIms.apk")
        emit_json(run_upgrade_apk_flow(adb, apk, args.reboot, require_registered=args.require_registered), args.out_json)
        return 0
    if args.subcmd == "install-manager":
        mgr = resolve_artifact(args.manager_apk, "Qcom32VolteManager.apk")
        emit_json(run_install_manager_flow(adb, mgr), args.out_json)
        return 0
    if args.subcmd == "rollback":
        prov = resolve_artifact(args.provisioner, "pp_regconfig_provision_v6", "build/regconfig-provision-v6/*/pp_regconfig_provision_v6")
        emit_json(run_rollback_flow(adb, prov), args.out_json)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
