#!/usr/bin/env python3
"""AI-oriented device identifier, compatibility router, read-only porting inspector,
789-byte PDP profile decoder, and `devices/*/profile.json` validator for `qcom-volte`
(Multi-ABI 32-bit & 64-bit legacy Qualcomm Android 11 / 12 VoLTE stack).

Zero third-party Python dependencies (Python 3.9+ stdlib only).
Strictly read-only when inspecting connected USB devices (ADB / Fastboot):
  - Never writes modem EFS, NV items, partitions, or persistent system properties.
  - Never lowers SELinux mode or dials phone numbers.
  - Automatically redacts long digit sequences (IMEI / IMSI / ICCID / MSISDN).

Subcommands:
  python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py self-test
  python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py catalog [--query venice]
  python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py inspect [--adb PATH] [--serial ID]
  python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py decode-pdp <789B-bin-or-hex-file>
  python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py validate-profile [path-or-all]
  python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py scaffold-profile --profile-id ID --device CODENAME --model-contains STR --display-name NAME [--ims-pdp-path /pdp_profiles/profile4] [--out PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

PII_DIGITS_RE = re.compile(r"(?<![0-9a-fA-F])\b\d{11,20}\b(?![0-9a-fA-F])")

SUPPORTED_32BIT_PLATFORMS = {"msm8974", "apq8084", "msm8226", "msm8926", "msm8610"}
SUPPORTED_ANDROID_SDKS: tuple[int, ...] = (30, 31, 32)
ROM_BUNDLED_IMS_PKGS: tuple[str, ...] = ("com.passport.volte",)
CONFLICTING_LEGACY_IMS_SERVICES: tuple[str, ...] = (
    "imsqmidaemon",
    "imsdatadaemon",
    "ims_rtp_daemon",
    "imscmservice",
)

PDP_TYPE_NAMES = {
    0: "IPV4",
    1: "PPP",
    2: "IPV6",
    3: "IPV4V6",
}

DEVICE_FAMILIES: tuple[dict[str, Any], ...] = (
    {
        "family_id": "blackberry-passport",
        "brand": "BlackBerry",
        "marketing_names": [
            "BlackBerry Passport",
            "Passport Silver Edition",
            "Passport AT&T",
            "Passport Porsche Design",
            "SQW100-1",
            "SQW100-2",
            "SQW100-3",
            "SQW100-4",
            "Oslo",
            "Wichita",
            "Keian",
        ],
        "codenames": ["wolverine", "oslo", "wichita", "keian", "wseries", "windermere"],
        "soc": "Snapdragon 801 (MSM8974AA/AC, 32-bit ARMv7-A)",
        "support_tier": "mixed_verified_and_experimental",
        "verified_profile_id": "blackberry-passport-wolverine",
        "flash_protocol": "BlackBerry autoloader / emmc + LineageOS 18.1-wseries recovery",
        "recommended_variants": [
            "SQW100-1 (wolverine — one unit live-verified on LineageOS 18.1 / 19.1, China Unicom 46001)",
        ],
        "blocked_or_risky_variants": [
            "Unverified Passport editions (`oslo` Silver Edition SQW100-4, `wichita` SQW100-2, `keian` Porsche Design, `wseries`, `windermere`) default to read-only (one `oslo` unit completed experimental Unicom 46001 calls on prepared `20251205` ROM via `prepare-oslo-rom`).",
            "Phones still running stock BlackBerry 10 OS (QNX 10.3.3): do NOT use qcom-volte; use sister repo Octo-o-o-o/bb10-volte instead.",
            "Older Permissive LineageOS 18.1 ROMs with active legacy vendor `imsqmidaemon` (`init.svc.imsqmidaemon=running`): enabling `IMS_enable=01` causes QMI_IMSS/IMSA contention with `rild` and loses cellular signal (`gsm.sim.state=''`). Upgrade to Enforcing `lineage-18.1-20260129-UNOFFICIAL-wseries` first.",
            "Older BB10 `DI.2.0.1` radios or engineering `AAA*` (`AAA594`/`AAA596`/`AAA620`) `NON-HLOS.bin` basebands: flash BlackBerry Android `AAB982` (`.DI.4.0.1-00158-M8974AAAAANAZM-1`) `NON-HLOS.bin` before activating VoLTE.",
        ],
        "notes": "One wolverine unit verified; other Passport editions unverified and read-only by default. Rollback remains available; inspection logs are not full backups.",
    },
    {
        "family_id": "blackberry-priv",
        "brand": "BlackBerry",
        "marketing_names": [
            "BlackBerry Priv",
            "PRIV",
            "STV100-1",
            "STV100-2",
            "STV100-3",
            "STV100-4",
            "Venice",
        ],
        "codenames": ["venice"],
        "soc": "Snapdragon 808 (MSM8992, 64-bit arm64-v8a)",
        "support_tier": "verified",
        "verified_profile_id": "blackberry-priv-venice",
        "flash_protocol": "eMMC hardware unlock + balika011 LineageOS 18.1 (Android 11) + AAQ289 MPSS.BO.2.6 modem",
        "recommended_variants": [
            "STV100-1 / STV100-2 / STV100-3 / STV100-4 running LineageOS 18.1 (Android 11, AAQ289 MPSS.BO.2.6)",
        ],
        "blocked_or_risky_variants": [
            "Stock locked BlackBerry Android 6.0.1 without bootloader/eMMC unlock cannot install LineageOS 18.1 or rooted debugging.",
            "NEVER send QMI_IMSS 0x0053 on MPSS.BO.2.6: it writes qp_ims_config[3]=0x0d and locks dm_volte_disabled=1.",
        ],
        "notes": "One STV100 unit verified: China Unicom 46001 & China Telecom 46003/46011 MO/MT voice calls, unattended cold reboot & 5.1s airplane recovery passed; China Mobile 46000 IMS config ready and pending live SIM check.",
    },
    {
        "family_id": "samsung-galaxy-s5-klte",
        "brand": "Samsung",
        "marketing_names": ["Galaxy S5", "SM-G900F", "SM-G900M", "SM-G900T", "SM-G900W8", "SM-G900I", "SM-G9006V", "SM-G9008V", "SM-G9009D", "SM-G9009W", "SM-G900P", "SCL23", "SC-04F", "Galaxy Note 3", "Galaxy Note 4"],
        "codenames": ["klte", "kltechn", "kltechnduo", "klteduos", "kltedv", "kltekdi", "kltekor", "klteactivexx", "kltespr", "hlte", "trlte"],
        "soc": "Snapdragon 801 / 800 / 805 (MSM8974AC / MSM8974 / APQ8084, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Download Mode (VolDown+Home+Power) via Heimdall CLI or Odin -> TWRP / Lineage Recovery -> LineageOS 18.1",
        "recommended_variants": ["SM-G900F (Global)", "SM-G9006V (China Unicom)", "SM-G9008V (China Mobile)", "SM-G900M", "SM-G900T", "SM-G900W8"],
        "blocked_or_risky_variants": [
            "SM-G900A (AT&T): Permanently locked bootloader — cannot flash custom Android 11.",
            "SM-G900V (Verizon eMMC CID 11): Locked bootloader (only Samsung CID 15 eMMC units can unlock bootloader).",
            "SM-G900H (k3gxx): Exynos 5422 SoC, NOT Qualcomm — incompatible with qcom-volte.",
        ],
        "notes": "Mature official/unofficial LineageOS 18.1 support and complete Samsung IMS baseband firmware. Audit /pdp_profiles/* in read-only mode before creating devices/samsung-s5-klte/profile.json.",
    },
    {
        "family_id": "xiaomi-mi4-minote-cancro",
        "brand": "Xiaomi",
        "marketing_names": ["Xiaomi Mi 4 LTE", "MI 4LTE", "Xiaomi Mi Note", "MI NOTE LTE"],
        "codenames": ["cancro", "virgo"],
        "soc": "Snapdragon 801 (MSM8974AC, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode (VolDown+Power) -> TWRP (requires 1.2GB merged system partition layout) -> LineageOS 18.1",
        "recommended_variants": ["MI 4LTE China Unicom 4G", "MI 4LTE China Telecom 4G", "MI NOTE LTE (virgo)"],
        "blocked_or_risky_variants": [
            "MI 4W / MI 4C (3G) / MI 3W (pisces): 3G-only WCDMA/CDMA2000 hardware — physically lacks a 4G LTE baseband, VoLTE is impossible.",
            "Mi 4c (libra) / Mi 4s (aqua): 64-bit Snapdragon 808 (MSM8992), NOT 32-bit MSM8974.",
            "MI 4LTE China Mobile TDD-only edition: Limited FDD-LTE bands outside TDD B38-41 coverage.",
        ],
        "notes": "Easy fastboot workflow without legacy unlock servers on stock bootloaders, but ensure system1+system2 partitions are merged before flashing Android 11.",
    },
    {
        "family_id": "lg-g3-g2-msm8974",
        "brand": "LG",
        "marketing_names": ["LG G3", "LG-D855", "LG-D850", "LG-D851", "LG-D852", "LG-F400", "VS985", "LS990", "LG G2", "LG-D802"],
        "codenames": ["d855", "d850", "d851", "d852", "f400", "vs985", "ls990", "g3", "d802", "d800", "d801", "g2"],
        "soc": "Snapdragon 801 / 800 (MSM8974AC / MSM8974, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Stock KitKat/Lollipop KDZ downgrade -> Root -> Bump! / TWRP injection -> LineageOS 18.1 (except D851 which supports fastboot oem unlock)",
        "recommended_variants": ["LG-D855 (Global single-SIM)", "LG-F400S/K/L (Korea)", "LG-D851 (T-Mobile unlocked BL)", "LG-D802"],
        "blocked_or_risky_variants": [
            "LG-D858 / LG-D858HK / LG-D859 (China Dual-SIM): Dual-SIM RIL diverges and stable LineageOS 18.1 trees are largely unavailable.",
            "Flashing mismatched variant aboot/boot partitions on LG G3 triggers immediate Qualcomm HS-USB QDLoader 9008 brick.",
        ],
        "notes": "Highest bootloader-prep complexity among MSM8974 flagships; verify exact model sticker under battery and current Android build before touching boot/recovery.",
    },
    {
        "family_id": "oneplus-one-bacon",
        "brand": "OnePlus",
        "marketing_names": ["OnePlus One", "A0001", "One"],
        "codenames": ["bacon", "A0001"],
        "soc": "Snapdragon 801 (MSM8974AC, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode (VolUp+Power) -> fastboot oem unlock -> TWRP / Lineage Recovery -> LineageOS 18.1",
        "recommended_variants": ["A0001 Global 64GB/16GB", "A0001 China edition (check FDD band mask)"],
        "blocked_or_risky_variants": [],
        "notes": "Developer-friendly bootloader and clean CAF MSM8974 HALs; prime candidate for porting after read-only /pdp_profiles/* inspection.",
    },
    {
        "family_id": "sony-xperia-z1-z2-z3",
        "brand": "Sony",
        "marketing_names": ["Xperia Z1", "Xperia Z1 Compact", "Xperia Z2", "Xperia Z3", "Xperia Z3 Compact", "D6503", "D6603", "D6653", "D5803", "D5833"],
        "codenames": ["honami", "amami", "sirius", "leo", "z3", "aries", "z3c", "z3dual"],
        "soc": "Snapdragon 800 / 801 (MSM8974 / MSM8974AB / MSM8974AC, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode (VolUp + USB plug, blue LED) -> Sony Open Devices unlock -> TWRP / Lineage Recovery -> LineageOS 18.1",
        "recommended_variants": ["D6603 / D6653 (Xperia Z3)", "D5803 / D5833 (Z3 Compact)", "D6503 (Xperia Z2)"],
        "blocked_or_risky_variants": [
            "Carrier-locked Japan/US variants (SO-01G, SOL26, 401SO, D6616) where Service Menu (*#*#7378423#*#*) shows 'Bootloader unlock allowed: No'.",
        ],
        "notes": "Back up Sony Trim Area (TA / DRM keys) if still on stock Android before unlocking bootloader.",
    },
    {
        "family_id": "htc-one-m8",
        "brand": "HTC",
        "marketing_names": ["HTC One M8", "One (M8)"],
        "codenames": ["m8", "m8wl", "m8d"],
        "soc": "Snapdragon 801 (MSM8974AB, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "HBOOT Fastboot -> HTCDev unlock token -> TWRP -> LineageOS 18.1",
        "recommended_variants": ["International GSM M8_UL", "Developer Edition"],
        "blocked_or_risky_variants": [
            "Verizon / AT&T M8 without S-OFF cannot unlock via standard HTCDev.",
        ],
        "notes": "Standard CAF RIL/QMI layout on LineageOS 18.1; verify Voice-MMode1 in mixer_paths.xml.",
    },
    {
        "family_id": "moto-x-2014-nexus6",
        "brand": "Motorola / Google",
        "marketing_names": ["Moto X (2nd Gen 2014)", "XT1092", "XT1095", "XT1097", "Nexus 6", "XT1100", "XT1103"],
        "codenames": ["victara", "shamu"],
        "soc": "Snapdragon 801 (MSM8974AC) / Snapdragon 805 (APQ8084 + MDM9625M, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode -> fastboot oem unlock -> TWRP / Lineage Recovery -> LineageOS 18.1",
        "recommended_variants": ["Nexus 6 (shamu, factory VoLTE-capable MDM9625M modem)", "XT1092 / XT1095 Pure Edition"],
        "blocked_or_risky_variants": [
            "XT1096 (Verizon) / XT1097 (AT&T) locked bootloaders.",
        ],
        "notes": "Nexus 6 (shamu) shipped with official Android 5.1+ VoLTE modem firmware, making its baseband IMS stack well-populated.",
    },
    {
        "family_id": "oppo-find7-msm8974",
        "brand": "OPPO",
        "marketing_names": ["OPPO Find 7", "Find 7a", "X9007", "X9077", "X9006", "X9076"],
        "codenames": ["find7", "find7a", "find7s"],
        "soc": "Snapdragon 801 (MSM8974AB / MSM8974AC, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode -> TWRP (unified storage layout) -> LineageOS 18.1",
        "recommended_variants": ["X9006 / X9076 (International)", "X9007 / X9077"],
        "blocked_or_risky_variants": [],
        "notes": "MSM8974 CAF baseline; run read-only 4-Gate audit and decode /pdp_profiles/* before scaffolding a profile.",
    },
    {
        "family_id": "moto-g-lte-msm8926",
        "brand": "Motorola",
        "marketing_names": ["Moto G LTE (2014)", "XT1039", "XT1040", "XT1042", "XT1045"],
        "codenames": ["peregrine"],
        "soc": "Snapdragon 400 LTE (MSM8926, 32-bit ARMv7-A)",
        "support_tier": "candidate_port",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode -> Motorola unlock token -> TWRP -> LineageOS 18.1",
        "recommended_variants": ["XT1039 / XT1040 / XT1045"],
        "blocked_or_risky_variants": [],
        "notes": "Snapdragon 400 LTE (MSM8926) candidate; verify modem IMS symbols and /pdp_profiles/* read-only first.",
    },
    {
        "family_id": "google-nexus-5-hammerhead",
        "brand": "Google / LG",
        "marketing_names": ["Nexus 5", "LG-D820", "LG-D821"],
        "codenames": ["hammerhead"],
        "soc": "Snapdragon 800 (MSM8974, 32-bit ARMv7-A)",
        "support_tier": "unsupported_modem",
        "verified_profile_id": None,
        "flash_protocol": "Fastboot Mode (fastboot oem unlock)",
        "recommended_variants": [],
        "blocked_or_risky_variants": [
            "All stock Nexus 5 (D820/D821) basebands: Google shipped hammerhead radio firmware WITHOUT Hexagon IMS / qipcall VoLTE services compiled in.",
        ],
        "notes": "Do NOT promise VoLTE on Nexus 5 unless read-only modem ELF inspection explicitly proves qp_ims_reg_config and qipcall symbols exist.",
    },
)


def discover_repo_root(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    cur = Path(__file__).resolve().parent
    for candidate in (cur, *cur.parents):
        if (candidate / "project.json").is_file() and (candidate / "devices").is_dir() and (candidate / "cli/volte_ctl.py").is_file():
            return candidate
    parents = Path(__file__).resolve().parents
    return parents[4] if len(parents) > 4 else cur


def sanitize_text(text: str) -> str:
    return PII_DIGITS_RE.sub("<REDACTED_DIGITS>", text)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ascii_z(buf: bytes) -> str:
    nul = buf.find(0)
    raw = buf[:nul] if nul >= 0 else buf
    return raw.decode("ascii", errors="replace").strip()


def subprocess_no_window_kwargs() -> dict[str, object]:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def load_repo_profiles(repo_root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    dev_dir = repo_root / "devices"
    if dev_dir.is_dir():
        for p in sorted(dev_dir.glob("*/profile.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            data["_path"] = p.relative_to(repo_root).as_posix()
            out.append(data)
    return out


def match_repo_profile(
    profiles: list[dict[str, Any]],
    device: str,
    model: str,
    sdk_int: int,
    *,
    experimental: bool = False,
    cpu_abi: str = "",
) -> dict[str, Any] | None:
    dev_norm = device.strip().lower()
    mod_norm = model.strip().lower()
    abi_norm = cpu_abi.strip().lower()
    for prof in profiles:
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
        req_abi = str(m.get("cpu_abi") or "").strip().lower()
        if req_abi and abi_norm and abi_norm != req_abi:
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
        if dev_norm in dev_aliases and any(tok and tok in mod_norm for tok in mod_aliases):
            return prof
    return None


def search_catalog(query: str | None = None) -> list[dict[str, Any]]:
    if not query or not query.strip():
        return list(DEVICE_FAMILIES)
    q = query.strip().lower()
    hits: list[dict[str, Any]] = []
    for fam in DEVICE_FAMILIES:
        haystack = " ".join(
            [
                str(fam["family_id"]),
                str(fam["brand"]),
                str(fam["soc"]),
                *fam.get("marketing_names", []),
                *fam.get("codenames", []),
                *fam.get("recommended_variants", []),
                *fam.get("blocked_or_risky_variants", []),
            ]
        ).lower()
        if q in haystack:
            hits.append(fam)
    return hits


def match_catalog_family(device: str, model: str, brand: str = "") -> dict[str, Any] | None:
    dev_l = device.strip().lower()
    mod_l = model.strip().lower()
    br_l = brand.strip().lower()
    for fam in DEVICE_FAMILIES:
        codes = [c.strip().lower() for c in fam.get("codenames", [])]
        if dev_l and dev_l in codes:
            return fam
        for code in codes:
            if code and len(code) >= 4 and dev_l.startswith(code):
                return fam
    for fam in DEVICE_FAMILIES:
        for mname in fam.get("marketing_names", []):
            mn_l = mname.strip().lower()
            if mn_l and mn_l in mod_l:
                return fam
        if br_l and br_l == str(fam["brand"]).lower() and dev_l in ("pisces", "k3gxx", "libra", "aqua"):
            return fam
    return None


def detect_specific_variant_blocker(device: str, model: str, platform: str, abi: str) -> tuple[str | None, str | None]:
    dev_l = device.strip().lower()
    mod_u = model.strip().upper()
    plat_l = platform.strip().lower()
    abi_l = abi.strip().lower()

    if dev_l == "venice" or any(tok in mod_u for tok in ("PRIV", "STV100", "VENICE")):
        return None, None
    if abi_l.startswith("arm64"):
        return (
            "UNSUPPORTED_64BIT_PLATFORM",
            f"Device ABI is 64-bit ({abi!r}, platform={platform!r}). Currently only BlackBerry Priv (`venice` / `MSM8992`) is verified for 64-bit writes; other 64-bit platforms stay read-only.",
        )
    if plat_l and any(tag in plat_l for tag in ("exynos", "universal5422", "mt6", "mt8", "hi36", "kirin", "tegra")):
        return (
            "UNSUPPORTED_NON_QUALCOMM",
            f"Board platform {platform!r} ({model!r} / {device!r}) is not a Qualcomm Snapdragon platform.",
        )
    if dev_l in ("k3gxx", "k3g") or "G900H" in mod_u:
        return (
            "UNSUPPORTED_NON_QUALCOMM",
            "Samsung Galaxy S5 SM-G900H (k3gxx) uses Samsung Exynos 5422 rather than Qualcomm MSM8974.",
        )
    if dev_l == "pisces" or mod_u in ("MI 4W", "MI 3W", "MI 4C"):
        return (
            "UNSUPPORTED_HARDWARE_VARIANT",
            f"Xiaomi model {model!r} ({device!r}) is a 3G-only (WCDMA/CDMA) hardware edition without a 4G LTE baseband; hardware VoLTE is impossible.",
        )
    if "G900A" in mod_u:
        return (
            "UNSUPPORTED_HARDWARE_VARIANT",
            "AT&T Galaxy S5 (SM-G900A) has a permanently locked bootloader and cannot run LineageOS 18.1.",
        )
    if "G900V" in mod_u or dev_l == "kltevzw":
        return (
            "UNSUPPORTED_HARDWARE_VARIANT",
            "Verizon Galaxy S5 (SM-G900V / kltevzw) typically ships with a locked CID-11 bootloader (only Samsung eMMC CID-15 units can unlock to run LineageOS 18.1).",
        )
    if dev_l == "hammerhead" or mod_u in ("NEXUS 5", "LG-D820", "LG-D821"):
        return (
            "MODEM_LACKS_IMS_ENGINE",
            "Google Nexus 5 (hammerhead) stock Qualcomm baseband omits the Hexagon IMS / qipcall engine. Verify modem ELF symbols before attempting any port.",
        )
    return None, None


def assess_rom_signature(build_tags: str, build_display: str) -> dict[str, Any]:
    tags_l = build_tags.strip().lower()
    disp_l = build_display.strip().lower()
    uses_test_keys = "test-keys" in tags_l
    if uses_test_keys:
        return {
            "build_tags": build_tags,
            "prebuilt_apk_compatible": True,
            "summary": "ROM uses standard AOSP `test-keys`; prebuilt `Qcom32VolteIms.apk` (`sharedUserId=android.uid.phone`) can be installed directly via `adb install -r`.",
        }
    return {
        "build_tags": build_tags or "unknown",
        "prebuilt_apk_compatible": False,
        "summary": (
            f"ROM reports `{build_tags or 'release-keys'}` ({disp_l or 'custom/official build'}). "
            "Installing an AOSP-testkey-signed APK with `sharedUserId=android.uid.phone` via `adb install` will fail with "
            "`INSTALL_FAILED_SHARED_USER_INCOMPATIBLE`. Either: (1) sign `Qcom32VolteIms.apk` with your ROM's `platform.pk8`/`platform.x509.pem` "
            "via `python3 cli/build_all.py --sign-key ... --sign-cert ...`, (2) integrate `rom-integration/` into your LineageOS 18.1 source tree, "
            "or (3) flash an AOSP/self-signed LineageOS 18.1 build."
        ),
    }


def analyze_mixer_paths_xml(xml_text: str) -> dict[str, Any]:
    markers = ("Voice-MMode1", "voice-ims", "compress-voip", "VoLTE", "VOLTE", "QCHAT")
    found = [m for m in markers if m in xml_text]
    has_mmode1_or_ims = any(m in found for m in ("Voice-MMode1", "voice-ims", "VoLTE", "VOLTE"))
    return {
        "has_volte_audio_markers": has_mmode1_or_ims,
        "matched_markers": found,
    }


def decode_pdp_profile_bytes(buf: bytes) -> dict[str, Any]:
    if len(buf) != 789:
        return {
            "valid_789b_struct": False,
            "byte_length": len(buf),
            "sha256": sha256_bytes(buf),
            "error": f"Expected 789-byte ds_umts_pdp_profile_type regular file, got {len(buf)} bytes",
        }
    version = buf[0]
    prof_name = ascii_z(buf[2:18])
    context_valid = buf[34]
    prof_num = buf[35]
    pdp_type_raw = buf[36]
    pdp_type = PDP_TYPE_NAMES.get(pdp_type_raw, f"UNKNOWN({pdp_type_raw})")
    apn_name = ascii_z(buf[61:165])
    im_cn_flag = buf[750]
    req_pcscf_flag = buf[751]
    dhcp_pcscf_flag = buf[752]
    apn_disabled_flag = buf[753]

    is_ims_apn = apn_name.lower() == "ims" or prof_name.lower() == "ims" or im_cn_flag == 1
    if is_ims_apn and context_valid == 1 and im_cn_flag == 1 and req_pcscf_flag == 1 and apn_disabled_flag == 0 and pdp_type_raw in (2, 3):
        slot_classification = "IMS_READY_SLOT"
    elif is_ims_apn:
        slot_classification = "IMS_CANDIDATE_NEEDS_STAGE6A_FLAGS"
    else:
        slot_classification = "NON_IMS_DATA_OR_MMS_DO_NOT_OVERWRITE"

    return {
        "valid_789b_struct": version == 0x15,
        "byte_length": 789,
        "sha256": sha256_bytes(buf),
        "struct_version": f"0x{version:02x}",
        "profile_number": prof_num,
        "profile_name": prof_name,
        "apn_name": apn_name,
        "context_valid_flag": context_valid,
        "pdp_type_code": pdp_type_raw,
        "pdp_type": pdp_type,
        "im_cn_flag_b750": im_cn_flag,
        "request_pcscf_flag_b751": req_pcscf_flag,
        "dhcp_pcscf_flag_b752": dhcp_pcscf_flag,
        "apn_disabled_flag_b753": apn_disabled_flag,
        "slot_classification": slot_classification,
    }


def validate_profile_dict(prof: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required_top = ("profile_id", "display_name", "status", "soc", "match", "modem_provisioning", "ims_service")
    for k in required_top:
        if k not in prof:
            errors.append(f"Missing top-level field `{k}`")
    status = prof.get("status")
    if status not in ("verified", "experimental", "draft"):
        errors.append(f"`status` must be 'verified', 'experimental', or 'draft' (got {status!r})")

    pid = str(prof.get("profile_id", ""))
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", pid):
        errors.append(f"`profile_id` must be lowercase kebab-case (got {pid!r})")

    m = prof.get("match")
    if not isinstance(m, dict):
        errors.append("`match` must be an object")
    else:
        if not str(m.get("ro_product_device", "")).strip():
            errors.append("`match.ro_product_device` must be non-empty")
        if not str(m.get("ro_product_model_contains", "")).strip():
            errors.append("`match.ro_product_model_contains` must be non-empty")
        if int(m.get("android_sdk", 0)) not in SUPPORTED_ANDROID_SDKS:
            errors.append(f"`match.android_sdk` must be in {SUPPORTED_ANDROID_SDKS} for Android 11 / 12 (got {m.get('android_sdk')!r})")
        if "supported_android_sdks" in m:
            raw_sdks = m.get("supported_android_sdks")
            if (
                not isinstance(raw_sdks, list)
                or not raw_sdks
                or not all(isinstance(x, int) and x in SUPPORTED_ANDROID_SDKS for x in raw_sdks)
            ):
                errors.append(f"`match.supported_android_sdks` must be a non-empty list of ints in {SUPPORTED_ANDROID_SDKS}")

    mp = prof.get("modem_provisioning")
    if not isinstance(mp, dict):
        errors.append("`modem_provisioning` must be an object")
    else:
        mode = str(mp.get("mode", "")).strip()
        pdp_path = str(mp.get("ims_pdp_profile_path", ""))
        if mode == "venice_standalone_hexagon_dcm_v1":
            if not re.fullmatch(r"/Data_Profiles/Profile([1-9]|1[0-6])", pdp_path):
                errors.append(f"`modem_provisioning.ims_pdp_profile_path` must match `/Data_Profiles/Profile<N>` for venice (got {pdp_path!r})")
            if not str(mp.get("qmi_ctl_binary", "")).strip():
                errors.append("`modem_provisioning.qmi_ctl_binary` must be non-empty for venice")
        else:
            if not re.fullmatch(r"/pdp_profiles/profile([1-9]|1[0-6])", pdp_path):
                errors.append(f"`modem_provisioning.ims_pdp_profile_path` must match `/pdp_profiles/profile<N>` (got {pdp_path!r})")
            if int(mp.get("ims_pdp_profile_bytes", 0)) != 789:
                errors.append("`modem_provisioning.ims_pdp_profile_bytes` must be 789")
        if int(mp.get("reg_config_bytes", 0)) != 405:
            errors.append("`modem_provisioning.reg_config_bytes` must be 405")
        if int(mp.get("reg_config_mode", -1)) != 0:
            errors.append("`modem_provisioning.reg_config_mode` must be 0 (USIM auto-derived, zero foreign P-CSCF)")
        prov_bin = str(mp.get("provisioner_binary", "")).strip()
        if not prov_bin or ("TODO" in prov_bin.upper() and status == "verified"):
            errors.append("`modem_provisioning.provisioner_binary` cannot be empty or TODO when status=='verified'")
        for opt_list_key in (
            "verified_baseband_tokens",
            "verified_firmware_build_ids",
            "experimental_offline_audited_firmware_build_ids",
            "unverified_legacy_firmware_prefixes",
            "conflicting_init_services",
        ):
            if opt_list_key in mp:
                val = mp[opt_list_key]
                if not isinstance(val, list) or not val or not all(isinstance(x, str) and x.strip() for x in val):
                    errors.append(f"`modem_provisioning.{opt_list_key}` must be a non-empty list of strings when present")

    ims = prof.get("ims_service")
    if not isinstance(ims, dict):
        errors.append("`ims_service` must be an object")
    else:
        if ims.get("package") != "org.octolab.qcom32ims":
            errors.append("`ims_service.package` must be `org.octolab.qcom32ims`")
        if ims.get("ril_socket") != "/dev/socket/qmux_radio/rild_ims0":
            errors.append("`ims_service.ril_socket` must be `/dev/socket/qmux_radio/rild_ims0`")
        if "rom_bundled_packages" in ims:
            rb = ims.get("rom_bundled_packages")
            if not isinstance(rb, list) or not rb or not all(isinstance(x, str) and x.strip() for x in rb):
                errors.append("`ims_service.rom_bundled_packages` must be a non-empty list of package names when present")
    return errors


def extract_firmware_build_id(contents_text: str) -> str:
    if not contents_text:
        return ""
    m = re.search(r"(?im)^\s*build_id\s*:\s*([A-Za-z0-9_.-]+)", contents_text)
    if m:
        return m.group(1).strip()
    m_any = re.search(r"(?i)build_id\s*:\s*([A-Za-z0-9_.-]+)", contents_text)
    return m_any.group(1).strip() if m_any else ""


def assess_legacy_ims_daemon_conflict(props: dict[str, str]) -> list[str]:
    hits: list[str] = []
    for svc in CONFLICTING_LEGACY_IMS_SERVICES:
        st = (props.get(f"init.svc.{svc}") or "").strip().lower()
        if st in ("running", "restarting"):
            hits.append(f"init.svc.{svc}={st}")
    for sys_k in ("sys.ims.QMI_DAEMON_STATUS", "sys.ims.DATA_DAEMON_STATUS"):
        if (props.get(sys_k) or "").strip() == "1":
            hits.append(f"{sys_k}=1")
    return hits


PRIV_VERIFIED_FIRMWARE_BUILD_IDS: tuple[str, ...] = ("AAQ289",)
PRIV_EXPERIMENTAL_FIRMWARE_BUILD_IDS: tuple[str, ...] = ("AAV985", "AAW068", "AAQ280", "AAQ281")


def assess_priv_baseband(
    baseband: str,
    fw_build_id: str = "",
    *,
    require_firmware_id: bool = True,
    allow_experimental_firmware_id: bool = False,
) -> tuple[bool, str]:
    bb = (baseband or "").strip()
    bb_u = bb.upper()
    fw = (fw_build_id or "").strip()
    fw_u = fw.upper()
    if not bb:
        return False, "`gsm.version.baseband` is empty on Priv."
    if "M8994FAAAANAZM" not in bb_u and "BO.2.6" not in bb_u:
        return False, f"Priv baseband `{bb}` does not match verified `MPSS.BO.2.6 / M8994FAAAANAZM`."
    if not fw and not require_firmware_id:
        return True, "BASEBAND_PROP_OK_PENDING_ROOT_AAQ289_CHECK"
    if fw_u in PRIV_VERIFIED_FIRMWARE_BUILD_IDS:
        return True, "OK"
    if fw_u in PRIV_EXPERIMENTAL_FIRMWARE_BUILD_IDS:
        if allow_experimental_firmware_id:
            return True, f"EXPERIMENTAL_PRIV_BASEBAND_OPT_IN:{fw_u}"
        return (
            False,
            f"EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED:{fw_u} — Priv MPSS.BO.2.6.2.C2 firmware `{fw_u}` passed 2026-12-02 offline binary comparison (identical embedded SW_DEFAULT/HW_DEFAULT MCFG vs AAQ289) but is NOT yet live-verified on hardware. Do NOT downgrade to AAQ289; use explicit `--experimental-priv-baseband` + typed confirmation (auto-backs up raw EFS partitions off-device first).",
        )
    return False, f"Priv firmware build_id `{fw or 'unknown'}` is unaudited; `AAQ289` is live-verified (offline-audited experimental: {', '.join(PRIV_EXPERIMENTAL_FIRMWARE_BUILD_IDS)})."


def assess_passport_baseband(
    baseband: str,
    fw_build_id: str = "",
    *,
    require_firmware_id: bool = True,
) -> tuple[bool, str]:
    bb = (baseband or "").strip()
    bb_u = bb.upper()
    fw = (fw_build_id or "").strip()
    if fw.upper().startswith("AAA"):
        return (
            False,
            f"Legacy engineering modem container `build_id:{fw}` lacks the full 135-item AAB982 MCFG IMS baseline and loses signal when IMS_enable=01. Flash BlackBerry Android `AAB982` `NON-HLOS.bin` first.",
        )
    if not bb:
        return (
            False,
            "`gsm.version.baseband` is empty (radio/RIL uninitialized or wedged). If signal was lost after a prior deploy, run `python3 cli/volte_ctl.py rollback` first.",
        )
    if "DI.4.0.1" not in bb_u or "AAAAANAZM" not in bb_u or "DI.2.0.1" in bb_u or "AAAAANPZM" in bb_u:
        return (
            False,
            f"Baseband `{bb}` is not BlackBerry Android `DI.4.0.1 / M8974AAAAANAZM` (e.g. BB10 `DI.2.0.1` radio). Flash `AAB982` `NON-HLOS.bin` first.",
        )
    if not fw and not require_firmware_id:
        return True, "BASEBAND_PROP_OK_PENDING_ROOT_AAB982_CHECK"
    if fw.upper() != "AAB982":
        return False, f"Firmware build_id `{fw or 'unknown'}` is unverified; AAB982 is required."
    return True, "OK"


def classify_device_props(
    props: dict[str, str],
    profiles: list[dict[str, Any]],
    gates: dict[str, Any] | None = None,
    volte_healthy: bool = False,
) -> dict[str, Any]:
    gates = gates or {}
    device = props.get("ro.product.device", "").strip()
    model = props.get("ro.product.model", "").strip()
    brand = props.get("ro.product.brand", "").strip()
    platform = props.get("ro.board.platform", "").strip()
    abi = props.get("ro.product.cpu.abi", "").strip()
    sdk_s = props.get("ro.build.version.sdk", "").strip()
    sdk_int = int(sdk_s) if sdk_s.isdigit() else 0
    build_tags = props.get("ro.build.tags", "").strip()
    build_display = props.get("ro.build.display.id", "").strip()
    selinux = props.get("selinux", "").strip()
    sim_state = props.get("gsm.sim.state", "").strip()
    net_type = props.get("gsm.network.type", "").strip()
    adb_uid = props.get("adb_uid", "").strip()

    blocker_code, blocker_reason = detect_specific_variant_blocker(device, model, platform, abi)
    fam = match_catalog_family(device, model, brand)
    matched_prof = match_repo_profile(profiles, device, model, sdk_int, cpu_abi=abi)
    experimental_prof = match_repo_profile(profiles, device, model, sdk_int, experimental=True, cpu_abi=abi)
    rom_sig = assess_rom_signature(build_tags, build_display)

    warnings: list[str] = []
    if fam:
        warnings.extend(fam.get("blocked_or_risky_variants", []))
    if not rom_sig["prebuilt_apk_compatible"] and sdk_int in SUPPORTED_ANDROID_SDKS:
        warnings.append(rom_sig["summary"])
    if selinux == "Permissive":
        warnings.append("Kernel SELinux is Permissive; Qcom VoLTE natively supports Enforcing and never lowers SELinux.")
    if sdk_int >= 31 and sdk_int in SUPPORTED_ANDROID_SDKS:
        warnings.append(
            "Android 12 (API 31/32, LineageOS 19.1): live calls verified on one wolverine unit with ROM-bundled `com.passport.volte`; "
            "standalone `deploy` and `rollback` on clean Android 12 ROMs without bundled IMS have not been live-tested yet."
        )

    if blocker_code is not None:
        return {
            "route": blocker_code,
            "reason": blocker_reason,
            "matched_profile": None,
            "catalog_family": fam["family_id"] if fam else None,
            "rom_signature": rom_sig,
            "warnings": warnings,
            "recommended_commands": [],
        }

    if sdk_int not in SUPPORTED_ANDROID_SDKS:
        flash_hint = fam["flash_protocol"] if fam else "Unlock bootloader -> Flash TWRP/Recovery -> Flash LineageOS 18.1 / 19.1 (Android 11 / 12, API 30-32)"
        return {
            "route": "NEEDS_ANDROID11_ROM_FIRST",
            "reason": f"Connected phone is running Android SDK {sdk_int} ({build_display or 'unsupported-sdk'}), whereas `qcom-volte` targets Android 11 / 12 (LineageOS 18.1 / 19.1, API 30-32).",
            "matched_profile": None,
            "catalog_family": fam["family_id"] if fam else None,
            "flash_protocol_hint": flash_hint,
            "rom_signature": rom_sig,
            "warnings": warnings,
            "recommended_commands": [
                "python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py catalog"
            ],
        }

    is_priv_hw = (fam is not None and fam.get("family_id") == "blackberry-priv") or device.lower() == "venice"
    if is_priv_hw and matched_prof is None:
        flash_hint = fam["flash_protocol"] if fam else "eMMC hardware unlock + LineageOS 18.1 (Android 11, API 30) + AAQ289 MPSS.BO.2.6 modem"
        return {
            "route": "NEEDS_ANDROID11_ROM_FIRST",
            "reason": (
                f"BlackBerry Priv (`venice` / `MSM8992`) is verified on Android 11 (LineageOS 18.1, API 30) only; "
                f"detected Android SDK {sdk_int} ({build_display or 'unsupported-sdk'})."
            ),
            "matched_profile": None,
            "catalog_family": fam["family_id"] if fam else "blackberry-priv",
            "flash_protocol_hint": flash_hint,
            "rom_signature": rom_sig,
            "warnings": warnings,
            "recommended_commands": [
                "python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py catalog --query venice"
            ],
        }

    if experimental_prof is not None:
        if ("gsm.sim.state" in props and sim_state == "" and (props.get("airplane_mode") or "").strip() != "1"
                and bool(gates.get("ims_package_installed") or props.get("ims_package_installed") == "true")):
            return {
                "route": "POST_DEPLOY_RADIO_LOSS_NEEDS_ROLLBACK",
                "reason": ("EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证. "
                           "Radio/SIM unavailable after deployment; fixed rollback may be attempted, "
                           "but original EFS values and signal recovery are not guaranteed."),
                "matched_profile": experimental_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": ["python3 cli/volte_ctl.py rollback"],
            }
        legacy_hits = assess_legacy_ims_daemon_conflict(props)
        exp_cmds = ["python3 cli/volte_ctl.py status", "python3 cli/volte_ctl.py inspect-device"]
        if legacy_hits:
            warnings.append("Deployment preflight blocks conflicting legacy IMS daemons: " + ", ".join(legacy_hits))
            if device.lower() == "oslo":
                exp_cmds.append("python3 cli/volte_ctl.py --serial <adb-serial> prepare-oslo-rom")
        unrooted_without_fw = bool(adb_uid and adb_uid != "0" and "firmware_build_id" not in props)
        if "gsm.version.baseband" in props or "firmware_build_id" in props:
            bb_ok, bb_msg = assess_passport_baseband(
                props.get("gsm.version.baseband", ""),
                props.get("firmware_build_id", ""),
                require_firmware_id=not unrooted_without_fw,
            )
            if not bb_ok:
                warnings.append("Deployment preflight blocks baseband: " + bb_msg)
        return {
            "route": "EXPERIMENTAL_UNVERIFIED_EDITION",
            "reason": "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证. Read-only by default; rollback remains available.",
            "matched_profile": experimental_prof["profile_id"],
            "catalog_family": fam["family_id"] if fam else None,
            "rom_signature": rom_sig,
            "warnings": warnings,
            "recommended_commands": exp_cmds,
        }

    if matched_prof is not None and matched_prof.get("status") == "verified":
        is_priv_prof = matched_prof["profile_id"] == "blackberry-priv-venice"
        rom_bundled_list = gates.get("rom_bundled_ims_packages") if isinstance(gates.get("rom_bundled_ims_packages"), list) else []
        rom_disabled_list = gates.get("rom_bundled_ims_disabled_packages") if isinstance(gates.get("rom_bundled_ims_disabled_packages"), list) else []
        rom_bundled_present = bool(rom_bundled_list) or props.get("rom_bundled_ims_present") == "true"
        ims_sys_preinstalled = bool(gates.get("ims_system_preinstalled") or props.get("ims_system_preinstalled") == "true")
        if volte_healthy:
            rec_cmds = [
                "python3 cli/volte_ctl.py status",
                "python3 cli/volte_ctl.py install-manager",
            ]
            if rom_bundled_present:
                pkg_label = ", ".join(rom_bundled_list) if rom_bundled_list else "ROM-bundled IMS"
                bundled_note = (
                    f" (via ROM-bundled `{pkg_label}` — no action needed unless the user wants to switch smoothly to official `org.octolab.qcom32ims` with zero EFS writes)"
                )
                if rom_sig["prebuilt_apk_compatible"]:
                    rec_cmds.append("python3 cli/volte_ctl.py upgrade-apk --replace-rom-bundled-ims --reboot")
            elif ims_sys_preinstalled:
                bundled_note = " (via ROM-integrated official `org.octolab.qcom32ims` — already working, no action needed)"
            elif rom_disabled_list:
                bundled_note = " (via official `org.octolab.qcom32ims`; ROM built-in IMS is paused and can be restored anytime with zero EFS writes)"
                rec_cmds.append("python3 cli/volte_ctl.py restore-rom-ims")
            else:
                bundled_note = ""
            return {
                "route": "ALREADY_ACTIVE_HEALTHY",
                "reason": f"Verified profile `{matched_prof['profile_id']}` is matched and live VoLTE stack is already REGISTERED & healthy{bundled_note}. Do NOT re-run EFS provisioning unnecessarily.",
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": rec_cmds,
            }
        ims_installed = bool(gates.get("ims_package_installed") or props.get("ims_package_installed") == "true")
        airplane_on = (props.get("airplane_mode") or "").strip() == "1"
        legacy_hits = assess_legacy_ims_daemon_conflict(props)
        if sim_state == "" and not airplane_on and ims_installed:
            cause_detail = (
                "Check LineageOS 18.1 and stock `AAQ289` (`MPSS.BO.2.6`) baseband before trying again; consider symmetric `python3 cli/volte_ctl.py rollback`."
                if is_priv_prof
                else "This happens when VoLTE EFS was provisioned on an older Permissive ROM with `imsqmidaemon` or a non-`AAB982` (`AAA*` / `DI.2.0.1`) baseband. Consider fixed `python3 cli/volte_ctl.py rollback`."
            )
            return {
                "route": "POST_DEPLOY_RADIO_LOSS_NEEDS_ROLLBACK",
                "reason": (
                    f"Verified profile `{matched_prof['profile_id']}` has an IMS service installed, but cellular radio/SIM is unavailable "
                    f"(`gsm.sim.state=''`). {cause_detail} Original EFS values and signal recovery are not guaranteed."
                ),
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": [
                    "python3 cli/volte_ctl.py rollback",
                ],
            }
        voice_oos = (props.get("service_voice_state") or "").strip().upper() == "OUT_OF_SERVICE"
        data_oos = (props.get("service_data_state") or "").strip().upper() == "OUT_OF_SERVICE"
        if (
            not is_priv_prof
            and "LOADED" in sim_state
            and not airplane_on
            and voice_oos
            and data_oos
            and not (props.get("gsm.version.baseband") or "").strip()
        ):
            return {
                "route": "PASSPORT_RADIO_STARTUP_UNAVAILABLE",
                "reason": (
                    "SIM is loaded, but voice and data are OUT_OF_SERVICE and runtime `gsm.version.baseband` is blank. "
                    "Inspect modem operating mode (e.g. factory test mode) and firmware provenance read-only before any EFS write."
                ),
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": [
                    "python3 cli/volte_ctl.py inspect-device",
                ],
            }
        if legacy_hits and not is_priv_prof:
            return {
                "route": "NEEDS_ROM_UPGRADE_LEGACY_IMS_DAEMON",
                "reason": (
                    f"Conflicting legacy 32-bit vendor IMS daemon active ({', '.join(legacy_hits)}). "
                    "Enabling `IMS_enable=01` on this ROM causes QMI_IMSS/IMSA contention with `rild` and loses cellular signal. "
                    "Upgrade to Enforcing `lineage-18.1-20260129-UNOFFICIAL-wseries` (or disable vendor ims* daemons) before running `deploy`."
                ),
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": [
                    "python3 cli/volte_ctl.py status",
                ],
            }
        unrooted_without_fw = bool(adb_uid and adb_uid != "0" and "firmware_build_id" not in props)
        if is_priv_prof and ("gsm.version.baseband" in props or "firmware_build_id" in props):
            bb_ok, bb_msg = assess_priv_baseband(
                props.get("gsm.version.baseband", ""),
                props.get("firmware_build_id", ""),
                require_firmware_id=not unrooted_without_fw,
            )
            if not bb_ok:
                if bb_msg.startswith("EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED:"):
                    return {
                        "route": "EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED",
                        "reason": bb_msg,
                        "matched_profile": matched_prof["profile_id"],
                        "catalog_family": fam["family_id"] if fam else None,
                        "rom_signature": rom_sig,
                        "warnings": warnings + [
                            "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE: automatic off-device raw EFS partition backup (`modemst1`/`modemst2`/`fsg`/`fsc`) runs before any EFS write."
                        ],
                        "recommended_commands": [
                            "python3 cli/volte_ctl.py backup-efs",
                            "python3 cli/volte_ctl.py deploy --experimental-priv-baseband",
                        ],
                    }
                return {
                    "route": "NEEDS_COMPATIBLE_BASEBAND",
                    "reason": bb_msg,
                    "matched_profile": matched_prof["profile_id"],
                    "catalog_family": fam["family_id"] if fam else None,
                    "rom_signature": rom_sig,
                    "warnings": warnings,
                    "recommended_commands": [
                        "python3 cli/volte_ctl.py status",
                    ],
                }
            if bb_msg == "BASEBAND_PROP_OK_PENDING_ROOT_AAQ289_CHECK":
                warnings.append(
                    "ADB shell is currently unrooted (UID != 0); `deploy` will enable ADB Root and verify `build_id:AAQ289` in `/firmware/image/contents.txt` before touching EFS."
                )
        if matched_prof["profile_id"] == "blackberry-passport-wolverine" and (
            "gsm.version.baseband" in props or "firmware_build_id" in props
        ):
            bb_ok, bb_msg = assess_passport_baseband(
                props.get("gsm.version.baseband", ""),
                props.get("firmware_build_id", ""),
                require_firmware_id=not unrooted_without_fw,
            )
            if not bb_ok:
                return {
                    "route": "NEEDS_COMPATIBLE_BASEBAND",
                    "reason": bb_msg,
                    "matched_profile": matched_prof["profile_id"],
                    "catalog_family": fam["family_id"] if fam else None,
                    "rom_signature": rom_sig,
                    "warnings": warnings,
                    "recommended_commands": [
                        "python3 cli/volte_ctl.py status",
                    ],
                }
            if bb_msg == "BASEBAND_PROP_OK_PENDING_ROOT_AAB982_CHECK":
                warnings.append(
                    "ADB shell is currently unrooted (UID != 0); `deploy` will enable ADB Root and verify `build_id:AAB982` in `/firmware/image/contents.txt` before touching EFS."
                )
        if "LOADED" not in sim_state:
            return {
                "route": "NEEDS_SIM_OR_LTE",
                "reason": f"Verified profile `{matched_prof['profile_id']}` matched, but SIM state is {sim_state!r} (network={net_type!r}). Insert an active VoLTE-provisioned 4G USIM and confirm LTE data attachment before running deploy.",
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": [
                    "python3 cli/volte_ctl.py status",
                ],
            }
        if rom_bundled_present:
            pkg_desc = ", ".join(rom_bundled_list) if rom_bundled_list else ", ".join(ROM_BUNDLED_IMS_PKGS)
            rec_cmds = [
                "python3 cli/volte_ctl.py status",
                "python3 cli/volte_ctl.py deploy --efs-only",
            ]
            if rom_sig["prebuilt_apk_compatible"]:
                rec_cmds.append("python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims")
                rec_cmds.append("python3 cli/volte_ctl.py upgrade-apk --replace-rom-bundled-ims --reboot")
            rec_cmds.append("python3 cli/volte_ctl.py install-manager")
            return {
                "route": "ROM_BUNDLED_IMS_CONFLICT_GUARD",
                "reason": (
                    f"ROM already bundles an active fork of Qcom32VolteIms ({pkg_desc}). "
                    "Default standalone `deploy` / `upgrade-apk` remain blocked to prevent dual-IMS `rild_ims0` contention. "
                    "Use `deploy --efs-only` to enable modem VoLTE and reuse the built-in IMS (works on release-keys too), "
                    "or use `deploy --replace-rom-bundled-ims` / `upgrade-apk --replace-rom-bundled-ims --reboot` to non-destructively "
                    "pause the ROM-bundled IMS and switch to official `org.octolab.qcom32ims` (requires test-keys; switch back anytime with zero EFS writes via `restore-rom-ims`)."
                ),
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": rec_cmds,
            }
        if ims_sys_preinstalled and not rom_sig["prebuilt_apk_compatible"]:
            warnings.append(
                "ROM natively integrates official `org.octolab.qcom32ims` signed with its own platform key (`release-keys`). "
                "Use `python3 cli/volte_ctl.py deploy --efs-only` to enable modem VoLTE without replacing the ROM's built-in official APK."
            )
        if adb_uid and adb_uid != "0" and gates.get("adb_root_available") is False:
            return {
                "route": "NEEDS_ROOTED_DEBUGGING",
                "reason": f"Verified profile `{matched_prof['profile_id']}` matched, but ADB Root (UID 0) is disabled. Enable Settings -> System -> Developer options -> Rooted debugging on the phone first.",
                "matched_profile": matched_prof["profile_id"],
                "catalog_family": fam["family_id"] if fam else None,
                "rom_signature": rom_sig,
                "warnings": warnings,
                "recommended_commands": [
                    "python3 cli/volte_ctl.py deploy",
                    "python3 cli/volte_ctl.py install-manager",
                ],
            }
        rec_deploy_cmd = (
            "python3 cli/volte_ctl.py deploy --efs-only"
            if (ims_sys_preinstalled and not rom_sig["prebuilt_apk_compatible"])
            else "python3 cli/volte_ctl.py deploy"
        )
        rec_cmds = [
            "python3 cli/volte_ctl.py self-test",
            rec_deploy_cmd,
            "python3 cli/volte_ctl.py install-manager",
        ]
        if rom_disabled_list:
            rec_cmds.append("python3 cli/volte_ctl.py restore-rom-ims")
        return {
            "route": "VERIFIED_PROFILE_READY",
            "reason": f"Verified profile `{matched_prof['profile_id']}` matched on Android {props.get('ro.build.version.release') or '11/12'} with SIM LOADED. Modem provisioning is available after an independent off-device EFS backup; inspection logs cannot restore original bytes.",
            "matched_profile": matched_prof["profile_id"],
            "catalog_family": fam["family_id"] if fam else None,
            "rom_signature": rom_sig,
            "warnings": warnings,
            "recommended_commands": rec_cmds,
        }

    if abi.lower().startswith("arm64"):
        return {
            "route": "UNSUPPORTED_64BIT_PLATFORM",
            "reason": f"Device ABI is 64-bit ({abi!r}, platform={platform!r}) without a verified 64-bit profile. Stay read-only.",
            "matched_profile": None,
            "catalog_family": fam["family_id"] if fam else None,
            "rom_signature": rom_sig,
            "warnings": warnings,
            "recommended_commands": [],
        }

    if gates.get("modem_ims_symbols_checked") is True and gates.get("modem_has_ims_symbols") is False:
        warnings.append(
            "Plain-string scan of `/firmware/{IMAGE/MODEM*,image/modem*}` did not match `qp_ims_reg_config` or `qipcall`. "
            "On Q6ZIP-compressed modems (such as Passport AAB982), symbols live inside compressed segments; verify decompressed modem ELF before ruling out IMS."
        )

    plat_ok = (not platform) or (platform.lower() in SUPPORTED_32BIT_PLATFORMS)
    if not plat_ok:
        warnings.append(f"Board platform {platform!r} is outside tested 32-bit MSM8974/APQ8084/MSM8926 set; inspect RIL and `/dev/diag` carefully.")

    return {
        "route": "CANDIDATE_MSM8974_PORTING",
        "reason": (
            f"32-bit Qualcomm Android 11 / 12 device ({model!r} / `{device}`, platform `{platform or 'unknown'}`) has no verified `devices/*/profile.json` yet. "
            "NEVER write Passport's `/pdp_profiles/profile4` blindly — follow the 4-Gate Read-Only Porting Workflow in `.agents/skills/qcom-volte/references/PORTING_AND_EFS_SAFETY.md`."
        ),
        "matched_profile": matched_prof["profile_id"] if matched_prof else None,
        "catalog_family": fam["family_id"] if fam else None,
        "rom_signature": rom_sig,
        "gates": gates,
        "warnings": warnings,
        "recommended_commands": [
            "python3 cli/build_all.py --host-tests-only",
            f"python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py scaffold-profile --profile-id {(brand or 'qcom').lower()}-{device.lower() or 'device'} --device {device or 'codename'} --model-contains \"{model.split()[0] if model else 'Model'}\" --display-name \"{brand} {model} (LineageOS 18.1)\"",
        ],
    }


def resolve_tool_optional(explicit: str | None, tool_name: str, repo_root: Path) -> str | None:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        return str(p) if p.is_file() else None
    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    for sub in ("vendor/platform-tools", "payloads/platform-tools", "private/platform-tools", "private/toolchain/platform-tools"):
        cand = repo_root / sub / exe
        if cand.is_file():
            return str(cand.resolve())
    hit = shutil.which(tool_name)
    return hit


def _early_inspect_result(
    *,
    connected: bool,
    transport: str | None,
    route: str,
    reason: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "connected": connected,
        "transport": transport,
        "route": route,
        "reason": reason,
        "decision": {
            "route": route,
            "reason": reason,
            "matched_profile": None,
            "catalog_family": None,
            "warnings": [],
            "recommended_commands": [],
        },
    }
    if extra:
        out.update(extra)
    return out


def run_live_inspect(repo_root: Path, adb_explicit: str | None, serial: str | None) -> dict[str, Any]:
    profiles = load_repo_profiles(repo_root)
    adb_bin = resolve_tool_optional(adb_explicit, "adb", repo_root)
    fastboot_bin = resolve_tool_optional(None, "fastboot", repo_root)

    if not adb_bin:
        return _early_inspect_result(
            connected=False,
            transport=None,
            route="ADB_NOT_FOUND",
            reason="Could not find `adb` in PATH or bundled platform-tools. Install Android platform-tools or pass --adb.",
            extra={"error": "Could not find `adb` in PATH or bundled platform-tools. Install Android platform-tools or pass --adb."},
        )

    try:
        dev_proc = subprocess.run(
            [adb_bin, "devices", "-l"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            **subprocess_no_window_kwargs(),
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return _early_inspect_result(
            connected=False,
            transport="adb",
            route="ADB_EXECUTION_ERROR",
            reason=f"Failed to query `adb devices -l`: {sanitize_text(str(exc))}",
            extra={"error": sanitize_text(str(exc))},
        )
    adb_lines = [
        ln.strip()
        for ln in dev_proc.stdout.splitlines()
        if ln.strip() and not ln.strip().startswith("List of devices") and not ln.strip().startswith("*")
    ]
    parsed_adb: list[dict[str, str]] = []
    for ln in adb_lines:
        parts = ln.split()
        if len(parts) >= 2:
            parsed_adb.append({"serial": sanitize_text(parts[0]), "raw_serial": parts[0], "state": parts[1], "detail": sanitize_text(" ".join(parts[2:]))})

    if not parsed_adb:
        fb_devices: list[str] = []
        if fastboot_bin:
            try:
                fb_proc = subprocess.run(
                    [fastboot_bin, "devices"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10,
                    **subprocess_no_window_kwargs(),
                )
                fb_devices = [sanitize_text(ln.strip()) for ln in fb_proc.stdout.splitlines() if ln.strip()]
            except (subprocess.TimeoutExpired, OSError):
                fb_devices = []
        if fb_devices:
            return _early_inspect_result(
                connected=True,
                transport="fastboot",
                route="IN_FASTBOOT_BOOTLOADER_MODE",
                reason="Device is currently in Fastboot/Bootloader mode rather than booted Android OS. Check unlock state (`fastboot oem device-info` or `fastboot getvar all`) before flashing TWRP / LineageOS 18.1.",
                extra={"fastboot_devices": fb_devices},
            )
        return _early_inspect_result(
            connected=False,
            transport=None,
            route="NO_USB_DEVICE_DETECTED",
            reason="No ADB or Fastboot device detected. Ensure USB data cable is connected and USB debugging (or Fastboot/Download mode) is enabled.",
            extra={"verified_profiles_in_repo": [p["profile_id"] for p in profiles if p.get("status") == "verified"]},
        )

    chosen = None
    if serial:
        for item in parsed_adb:
            if item["raw_serial"] == serial:
                chosen = item
                break
        if chosen is None:
            msg = f"Requested serial {sanitize_text(serial)!r} not found among connected ADB devices."
            return _early_inspect_result(
                connected=False,
                transport="adb",
                route="ADB_SERIAL_NOT_FOUND",
                reason=msg,
                extra={"error": msg},
            )
    else:
        chosen = parsed_adb[0]

    if chosen["state"] != "device":
        return _early_inspect_result(
            connected=True,
            transport="adb",
            route="ADB_NOT_AUTHORIZED_OR_RECOVERY",
            reason=(
                f"Device is in ADB state `{chosen['state']}` ({chosen['detail']}). "
                "If `unauthorized`, ask the user to tap 'Allow USB debugging' on the phone screen; "
                "if `recovery` or `sideload`, complete LineageOS 18.1 flashing first and boot into Android."
            ),
            extra={"adb_state": chosen["state"]},
        )

    base_cmd = [adb_bin, "-s", chosen["raw_serial"]]

    def sh(cmd: str, timeout: int = 20) -> str:
        try:
            p = subprocess.run(
                [*base_cmd, "shell", cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **subprocess_no_window_kwargs(),
            )
            return p.stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            return ""

    prop_keys = (
        "ro.product.brand",
        "ro.product.model",
        "ro.product.device",
        "ro.board.platform",
        "ro.product.cpu.abi",
        "ro.build.version.sdk",
        "ro.build.version.release",
        "ro.build.display.id",
        "ro.build.tags",
        "gsm.version.baseband",
        "gsm.sim.state",
        "gsm.sim.operator.numeric",
        "gsm.network.type",
    )
    props: dict[str, str] = {}
    for k in prop_keys:
        props[k] = sanitize_text(sh(f"getprop {k}"))
    for svc in CONFLICTING_LEGACY_IMS_SERVICES:
        st = sanitize_text(sh(f"getprop init.svc.{svc}"))
        if st:
            props[f"init.svc.{svc}"] = st
    for sys_k in ("sys.ims.QMI_DAEMON_STATUS", "sys.ims.DATA_DAEMON_STATUS"):
        sv = sanitize_text(sh(f"getprop {sys_k}"))
        if sv:
            props[sys_k] = sv
    props["airplane_mode"] = sanitize_text(sh("settings get global airplane_mode_on 2>/dev/null || true"))
    props["selinux"] = sanitize_text(sh("getenforce"))
    props["adb_uid"] = sanitize_text(sh("id -u"))
    ro_debuggable = sanitize_text(sh("getprop ro.debuggable"))
    adb_root_prop = sanitize_text(sh("getprop persist.sys.root_access"))
    adb_root_available: bool | None = True if props["adb_uid"] == "0" else (False if ro_debuggable == "0" else None)
    if adb_root_prop == "0":
        adb_root_available = False
    if props["adb_uid"] == "0":
        fw_txt = sanitize_text(
            sh(
                "cat /firmware/IMAGE/CONTENTS.TXT /firmware/image/contents.txt "
                "/vendor/firmware_mnt/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true"
            )
        )
        fw_id = extract_firmware_build_id(fw_txt)
        props["firmware_build_id"] = fw_id
    ims_pm = sh("pm path org.octolab.qcom32ims 2>/dev/null || true")
    official_ims_installed = any(ln.strip().startswith("package:") for ln in ims_pm.splitlines())
    rom_bundled_installed: list[str] = []
    for rpkg in ROM_BUNDLED_IMS_PKGS:
        if any(ln.strip().startswith("package:") for ln in sh(f"pm path {rpkg} 2>/dev/null || true").splitlines()):
            rom_bundled_installed.append(rpkg)
    disabled_pkgs: set[str] = set()
    if rom_bundled_installed:
        for ln in sh("pm list packages -d 2>/dev/null || true").splitlines():
            s = ln.strip()
            if s.startswith("package:"):
                disabled_pkgs.add(s[len("package:"):].strip())
    rom_bundled_pkgs = [p for p in rom_bundled_installed if p not in disabled_pkgs]
    rom_bundled_disabled = [p for p in rom_bundled_installed if p in disabled_pkgs]

    rild_sock_out = sh("ls -lZ /dev/socket/qmux_radio/rild_ims0 2>/dev/null || true")
    diag_node_out = sh("ls -lZ /dev/diag 2>/dev/null || true")
    mixer_sample = sh("cat /vendor/etc/mixer_paths*.xml /system/etc/mixer_paths*.xml 2>/dev/null || true", timeout=25)
    mixer_info = analyze_mixer_paths_xml(mixer_sample) if mixer_sample else {"has_volte_audio_markers": False, "matched_markers": []}

    modem_checked = False
    modem_has_syms = False
    if props["adb_uid"] == "0":
        sym_out = sh(
            "grep -a -l -E 'qp_ims_reg_config|qipcall' "
            "/firmware/IMAGE/MODEM* /firmware/image/modem* "
            "/vendor/firmware_mnt/IMAGE/MODEM* /vendor/firmware_mnt/image/modem* 2>/dev/null | head -n 3 || true",
            timeout=25,
        )
        if sym_out:
            modem_checked = True
            modem_has_syms = True
        else:
            modem_files = sh(
                "ls /firmware/IMAGE/MODEM* /firmware/image/modem* "
                "/vendor/firmware_mnt/IMAGE/MODEM* /vendor/firmware_mnt/image/modem* 2>/dev/null || true"
            )
            if modem_files:
                modem_checked = True
                modem_has_syms = False

    active_pkg: str | None = None
    svc_dump = sh("dumpsys activity service org.octolab.qcom32ims/.Qcom32VolteImsService --qmi-probe 2>/dev/null || true", timeout=25)
    if "QCOM32_VOLTE_IMS_V1" in svc_dump or "PASSPORT_VOLTE_IMS_V1" in svc_dump:
        active_pkg = "org.octolab.qcom32ims"
    else:
        for rpkg in rom_bundled_pkgs:
            cand_dump = sh(f"dumpsys activity service {rpkg} --qmi-probe 2>/dev/null || true", timeout=25)
            if "QCOM32_VOLTE_IMS_V1" in cand_dump or "PASSPORT_VOLTE_IMS_V1" in cand_dump:
                svc_dump = cand_dump
                active_pkg = rpkg
                break

    def _grab_int(raw: str, key: str) -> int | None:
        m_json = re.search(rf'"{re.escape(key)}"\s*:\s*(-?\d+)', raw)
        if m_json:
            return int(m_json.group(1))
        m_kv = re.search(rf"\b{re.escape(key)}=(-?\d+)", raw)
        return int(m_kv.group(1)) if m_kv else None

    provider_dump = ""
    if _grab_int(svc_dump, "reg_status") is None:
        provider_candidates = [active_pkg] if active_pkg else ["org.octolab.qcom32ims", *rom_bundled_pkgs]
        for cand_pkg in provider_candidates:
            p_out = sh(f"content call --uri content://{cand_pkg}.status --method get_status 2>/dev/null || true", timeout=20)
            if "Bundle[{" in p_out and any(tok in p_out for tok in ("ril_connected=", "volte_healthy=", "published_framework_reg=")):
                provider_dump = p_out
                if active_pkg is None:
                    active_pkg = cand_pkg
                break

    tel_dbg = sh("dumpsys activity service com.android.phone/.TelephonyDebugService 2>/dev/null || true", timeout=25)
    combined_qmi_src = svc_dump + "\n" + provider_dump
    qmi_pdp = _grab_int(combined_qmi_src, "pdp_connected")
    qmi_reg = _grab_int(combined_qmi_src, "reg_status")
    qmi_voip = _grab_int(combined_qmi_src, "voip")
    qmi_voip_rat = _grab_int(combined_qmi_src, "voip_rat")
    pub_reg = _grab_int(svc_dump, "publishedFrameworkReg")
    if pub_reg is None:
        pub_reg = _grab_int(provider_dump, "published_framework_reg")
    svc_present = ("QCOM32_VOLTE_IMS_V1" in svc_dump or "PASSPORT_VOLTE_IMS_V1" in svc_dump) or bool(provider_dump)
    ril_conn = ("rilConnected=true" in svc_dump) or bool(re.search(r"\bril_connected=true\b", provider_dump))
    voice_rdy = ("voiceImsReady=true" in svc_dump) or bool(re.search(r"\bvoice_ims_ready=true\b", provider_dump))

    volte_healthy = (
        svc_present
        and ril_conn
        and voice_rdy
        and pub_reg == 1
        and qmi_pdp == 1
        and qmi_reg == 2
        and qmi_voip == 2
        and qmi_voip_rat == 1
        and "mImsRegistered=true" in tel_dbg
    )

    ims_sys_preinstalled = any(
        ln.strip().startswith("package:")
        and any(ln.strip()[len("package:"):].strip().startswith(pref) for pref in ("/system/", "/system_ext/", "/product/", "/vendor/"))
        for ln in ims_pm.splitlines()
    )
    if rom_bundled_pkgs:
        ims_install_kind = "rom_bundled_fork"
    elif ims_sys_preinstalled:
        ims_install_kind = "rom_official_system"
    elif official_ims_installed and rom_bundled_disabled:
        ims_install_kind = "official_replaced_fork"
    elif official_ims_installed:
        ims_install_kind = "standalone_official"
    else:
        ims_install_kind = "none"

    gates = {
        "rild_ims0_socket_present": "rild_ims0" in rild_sock_out and "No such file" not in rild_sock_out,
        "dev_diag_present": "/dev/diag" in diag_node_out and "No such file" not in diag_node_out,
        "mixer_paths_audio": mixer_info,
        "modem_ims_symbols_checked": modem_checked,
        "modem_has_ims_symbols": modem_has_syms if modem_checked else None,
        "adb_root_currently_uid0": props["adb_uid"] == "0",
        "adb_root_available": adb_root_available,
        "ims_package_installed": official_ims_installed,
        "ims_system_preinstalled": ims_sys_preinstalled,
        "ims_install_kind": ims_install_kind,
        "active_ims_package": active_pkg,
        "rom_bundled_ims_packages": rom_bundled_pkgs,
        "rom_bundled_ims_installed_packages": rom_bundled_installed,
        "rom_bundled_ims_disabled_packages": rom_bundled_disabled,
    }

    decision = classify_device_props(props, profiles, gates=gates, volte_healthy=volte_healthy)
    return {
        "connected": True,
        "transport": "adb",
        "device_count": len(parsed_adb),
        "properties": props,
        "gates": gates,
        "volte_currently_healthy": volte_healthy,
        "decision": decision,
    }


def cmd_self_test(repo_root: Path) -> int:
    profiles = load_repo_profiles(repo_root)
    assert len(profiles) >= 1, "Expected at least blackberry-passport-wolverine profile in devices/"
    for p in profiles:
        errs = validate_profile_dict(p)
        assert not errs, f"Existing repo profile {p.get('_path')} failed validation: {errs}"

    # 1. Verified Passport ready for deployment
    d_pp_ready = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.network.type": "LTE",
            "adb_uid": "0",
        },
        profiles,
    )
    assert d_pp_ready["route"] == "VERIFIED_PROFILE_READY"
    assert d_pp_ready["matched_profile"] == "blackberry-passport-wolverine"
    assert d_pp_ready["rom_signature"]["prebuilt_apk_compatible"] is True

    # 1B. Other Passport codenames stay experimental, including when healthy.
    d_oslo_ready = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "oslo",
            "ro.product.model": "Passport Silver Edition",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.network.type": "LTE",
            "adb_uid": "0",
        },
        profiles,
    )
    assert d_oslo_ready["route"] == "EXPERIMENTAL_UNVERIFIED_EDITION"
    assert d_oslo_ready["matched_profile"] == "blackberry-passport-wolverine"

    d_wichita_ready = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wichita",
            "ro.product.model": "SQW100-2",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.network.type": "LTE",
            "adb_uid": "0",
        },
        profiles,
    )
    assert d_wichita_ready["route"] == "EXPERIMENTAL_UNVERIFIED_EDITION"
    for dev in ("oslo", "wichita", "keian", "wseries", "windermere"):
        route = classify_device_props({"ro.product.device": dev, "ro.product.model": "Passport",
                                       "ro.build.version.sdk": "30"}, profiles, volte_healthy=True)
        assert route["route"] == "EXPERIMENTAL_UNVERIFIED_EDITION"

    # 2. Verified Passport already healthy
    d_pp_healthy = classify_device_props(
        {
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
        },
        profiles,
        volte_healthy=True,
    )
    assert d_pp_healthy["route"] == "ALREADY_ACTIVE_HEALTHY"

    # 3. Candidate Samsung Galaxy S5 (klte) on official LineageOS 18.1 (release-keys warning)
    d_s5 = classify_device_props(
        {
            "ro.product.brand": "samsung",
            "ro.product.device": "klte",
            "ro.product.model": "SM-G900F",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "release-keys",
            "ro.build.display.id": "lineage_klte-userdebug 11 RQ3A",
            "selinux": "Enforcing",
        },
        profiles,
        gates={"rild_ims0_socket_present": True, "dev_diag_present": True},
    )
    assert d_s5["route"] == "CANDIDATE_MSM8974_PORTING"
    assert d_s5["catalog_family"] == "samsung-galaxy-s5-klte"
    assert d_s5["rom_signature"]["prebuilt_apk_compatible"] is False

    # 4. Candidate LG G3 (d855) still on stock Android 6.0 (SDK 23)
    d_g3_stock = classify_device_props(
        {
            "ro.product.brand": "lge",
            "ro.product.device": "g3",
            "ro.product.model": "LG-D855",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "23",
        },
        profiles,
    )
    assert d_g3_stock["route"] == "NEEDS_ANDROID11_ROM_FIRST"
    assert d_g3_stock["catalog_family"] == "lg-g3-g2-msm8974"

    # 5. Blocker: Xiaomi Mi 4 3G WCDMA (MI 4W)
    d_mi4_3g = classify_device_props(
        {
            "ro.product.brand": "Xiaomi",
            "ro.product.device": "cancro",
            "ro.product.model": "MI 4W",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
        },
        profiles,
    )
    assert d_mi4_3g["route"] == "UNSUPPORTED_HARDWARE_VARIANT"

    # 6. Blocker: Samsung S5 Exynos (SM-G900H / k3gxx) & AT&T SM-G900A & 64-bit platform & Nexus 5 hammerhead
    assert classify_device_props({"ro.product.device": "k3gxx", "ro.product.model": "SM-G900H", "ro.build.version.sdk": "30"}, profiles)["route"] == "UNSUPPORTED_NON_QUALCOMM"
    assert classify_device_props({"ro.product.device": "klteatt", "ro.product.model": "SAMSUNG-SM-G900A", "ro.build.version.sdk": "23"}, profiles)["route"] == "UNSUPPORTED_HARDWARE_VARIANT"
    assert classify_device_props({"ro.product.device": "libra", "ro.product.model": "Mi-4c", "ro.product.cpu.abi": "arm64-v8a", "ro.build.version.sdk": "30"}, profiles)["route"] == "UNSUPPORTED_64BIT_PLATFORM"
    assert classify_device_props({"ro.product.device": "hammerhead", "ro.product.model": "Nexus 5", "ro.product.cpu.abi": "armeabi-v7a", "ro.build.version.sdk": "30"}, profiles)["route"] == "MODEM_LACKS_IMS_ENGINE"

    # 7. 789B DS PDP profile binary decoder check (IMS ready vs Non-IMS data slot)
    fake_ims = bytearray(789)
    fake_ims[0] = 0x15
    fake_ims[2:5] = b"ims"
    fake_ims[34] = 1
    fake_ims[35] = 4
    fake_ims[36] = 3  # IPV4V6
    fake_ims[61:64] = b"ims"
    fake_ims[750] = 1
    fake_ims[751] = 1
    fake_ims[753] = 0
    dec_ims = decode_pdp_profile_bytes(bytes(fake_ims))
    assert dec_ims["valid_789b_struct"] is True
    assert dec_ims["pdp_type"] == "IPV4V6"
    assert dec_ims["slot_classification"] == "IMS_READY_SLOT"

    fake_mms = bytearray(789)
    fake_mms[0] = 0x15
    fake_mms[2:5] = b"mms"
    fake_mms[35] = 2
    fake_mms[61:66] = b"3gwap"
    dec_mms = decode_pdp_profile_bytes(bytes(fake_mms))
    assert dec_mms["slot_classification"] == "NON_IMS_DATA_OR_MMS_DO_NOT_OVERWRITE"

    # 8. Mixer paths & PII sanitizer checks
    mx = analyze_mixer_paths_xml('<mixer><path name="voice-ims"><ctl name="Voice-MMode1"/></path></mixer>')
    assert mx["has_volte_audio_markers"] is True
    synth_digits = "9" * 15
    assert synth_digits not in sanitize_text(f"imei={synth_digits} ok")

    # 9. Catalog query check
    assert len(search_catalog("oslo")) == 1
    assert len(search_catalog("klte")) == 1
    assert len(search_catalog("cancro")) == 1
    assert len(search_catalog("d855")) == 1

    # 10. Passport legacy vendor IMS daemon conflict, incompatible baseband & post-deploy radio-loss rollback routing
    d_pp_radio_loss = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Permissive",
            "gsm.sim.state": "",
            "gsm.network.type": "Unknown",
        },
        profiles,
        gates={"ims_package_installed": True},
    )
    assert d_pp_radio_loss["route"] == "POST_DEPLOY_RADIO_LOSS_NEEDS_ROLLBACK"
    assert "python3 cli/volte_ctl.py rollback" in d_pp_radio_loss["recommended_commands"]

    d_pp_daemon = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Permissive",
            "gsm.sim.state": "LOADED",
            "init.svc.imsqmidaemon": "running",
        },
        profiles,
    )
    assert d_pp_daemon["route"] == "NEEDS_ROM_UPGRADE_LEGACY_IMS_DAEMON"

    d_pp_aaa = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.version.baseband": ".DI.4.0.1-00158-M8974AAAAANAZM-1",
            "firmware_build_id": "AAA596",
        },
        profiles,
    )
    assert d_pp_aaa["route"] == "NEEDS_COMPATIBLE_BASEBAND"

    d_pp_bb10 = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.version.baseband": "MPSS.DI.2.0.1.c1.16-M8974AAAAANPZM-1",
        },
        profiles,
    )
    assert d_pp_bb10["route"] == "NEEDS_COMPATIBLE_BASEBAND"
    assert extract_firmware_build_id("build_id:AAB982\n") == "AAB982"

    live_bb = ".DI.4.0.1-00158-M8974AAAAANAZM-1"
    good_bb = "MPSS.DI.4.0.1-00158-M8974AAAAANAZM-1"
    assert assess_passport_baseband(live_bb, "AAB982")[0]
    assert assess_passport_baseband(good_bb, "AAB982")[0]
    assert assess_passport_baseband(live_bb, "", require_firmware_id=False)[0]
    assert not assess_passport_baseband(live_bb, "")[0]
    assert not assess_passport_baseband(".DI.4.0.1-AAAAANPZM", "AAB982")[0]

    d_pp_unrooted = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.version.baseband": live_bb,
            "adb_uid": "2000",
        },
        profiles,
    )
    assert d_pp_unrooted["route"] == "VERIFIED_PROFILE_READY"
    assert any("build_id:AAB982" in w for w in d_pp_unrooted["warnings"])

    d_pp_root_missing_fw = classify_device_props(
        {
            "ro.product.brand": "blackberry",
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
            "selinux": "Enforcing",
            "gsm.sim.state": "LOADED",
            "gsm.version.baseband": live_bb,
            "adb_uid": "0",
            "firmware_build_id": "",
        },
        profiles,
    )
    assert d_pp_root_missing_fw["route"] == "NEEDS_COMPATIBLE_BASEBAND"
    experimental_base = {"ro.product.device": "oslo", "ro.product.model": "Passport", "ro.build.version.sdk": "30"}
    experimental_loss = classify_device_props({**experimental_base, "gsm.sim.state": "", "airplane_mode": "0"},
                                              profiles, gates={"ims_package_installed": True})
    assert experimental_loss["route"] == "POST_DEPLOY_RADIO_LOSS_NEEDS_ROLLBACK"
    assert "NOT VERIFIED" in experimental_loss["reason"]
    assert "python3 cli/volte_ctl.py rollback" in experimental_loss["recommended_commands"]
    experimental_conflict = classify_device_props({**experimental_base, "gsm.sim.state": "LOADED", "init.svc.imsqmidaemon": "running"}, profiles)
    assert experimental_conflict["route"] == "EXPERIMENTAL_UNVERIFIED_EDITION"
    assert any("preflight blocks" in warning for warning in experimental_conflict["warnings"])

    # 11. Android 12 (API 31/32) routing, ROM-bundled com.passport.volte guard, and SDK 33 rejection
    a12_props = {
        "ro.product.brand": "BlackBerry",
        "ro.product.device": "wolverine",
        "ro.product.model": "Passport",
        "ro.board.platform": "msm8974",
        "ro.product.cpu.abi": "armeabi-v7a",
        "ro.build.version.sdk": "32",
        "ro.build.tags": "test-keys",
        "selinux": "Permissive",
        "gsm.sim.state": "LOADED",
        "gsm.version.baseband": live_bb,
        "adb_uid": "2000",
    }
    d_a12_healthy = classify_device_props(a12_props, profiles, gates={"rom_bundled_ims_packages": ["com.passport.volte"]}, volte_healthy=True)
    assert d_a12_healthy["route"] == "ALREADY_ACTIVE_HEALTHY"
    assert "com.passport.volte" in d_a12_healthy["reason"]
    d_a12_bundled_guard = classify_device_props(a12_props, profiles, gates={"rom_bundled_ims_packages": ["com.passport.volte"]}, volte_healthy=False)
    assert d_a12_bundled_guard["route"] == "ROM_BUNDLED_IMS_CONFLICT_GUARD"
    assert "python3 cli/volte_ctl.py deploy --efs-only" in d_a12_bundled_guard["recommended_commands"]
    assert "python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims" in d_a12_bundled_guard["recommended_commands"]
    a12_rel_props = {**a12_props, "ro.build.tags": "release-keys"}
    d_a12_bundled_rel = classify_device_props(a12_rel_props, profiles, gates={"rom_bundled_ims_packages": ["com.passport.volte"]}, volte_healthy=False)
    assert "python3 cli/volte_ctl.py deploy --efs-only" in d_a12_bundled_rel["recommended_commands"]
    assert "python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims" not in d_a12_bundled_rel["recommended_commands"]
    d_a12_clean = classify_device_props(a12_props, profiles, gates={"rom_bundled_ims_packages": []}, volte_healthy=False)
    assert d_a12_clean["route"] == "VERIFIED_PROFILE_READY"
    assert any("Android 12" in w for w in d_a12_clean["warnings"])
    d_a13 = classify_device_props({**a12_props, "ro.build.version.sdk": "33"}, profiles)
    assert d_a13["route"] == "NEEDS_ANDROID11_ROM_FIRST"

    # 12. BlackBerry Priv (venice / MSM8992 / ARM64) verified routing & baseband checks (including live clipped runtime baseband)
    priv_props = {
        "ro.product.brand": "blackberry",
        "ro.product.device": "venice",
        "ro.product.model": "Priv",
        "ro.board.platform": "msm8992",
        "ro.product.cpu.abi": "arm64-v8a",
        "ro.build.version.sdk": "30",
        "ro.build.tags": "test-keys",
        "selinux": "Permissive",
        "gsm.sim.state": "LOADED",
        "gsm.network.type": "LTE",
        "gsm.version.baseband": "6.2.c2-00007-M8994FAAAANAZM-1.73672.1.97850.1",
        "firmware_build_id": "AAQ289",
        "init.svc.imsqmidaemon": "running",
        "adb_uid": "0",
    }
    d_priv_ready = classify_device_props(priv_props, profiles)
    assert d_priv_ready["route"] == "VERIFIED_PROFILE_READY"
    assert d_priv_ready["matched_profile"] == "blackberry-priv-venice"
    priv_unrooted_no_sim = {k: v for k, v in priv_props.items() if k != "firmware_build_id"}
    priv_unrooted_no_sim.update({"adb_uid": "2000", "gsm.sim.state": "ABSENT", "gsm.network.type": "Unknown"})
    d_priv_nosim = classify_device_props(priv_unrooted_no_sim, profiles)
    assert d_priv_nosim["route"] == "NEEDS_SIM_OR_LTE"
    assert d_priv_nosim["matched_profile"] == "blackberry-priv-venice"
    d_priv_healthy = classify_device_props(priv_props, profiles, volte_healthy=True)
    assert d_priv_healthy["route"] == "ALREADY_ACTIVE_HEALTHY"
    d_priv_bad_fw = classify_device_props({**priv_props, "firmware_build_id": "AAA111"}, profiles)
    assert d_priv_bad_fw["route"] == "NEEDS_COMPATIBLE_BASEBAND"
    for exp_fw, exp_bb in (
        ("AAV985", "6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1"),
        ("AAW068", "6.2.c2-00007-M8994FAAAANAZM-1.88616.1.97840.1"),
        ("AAQ280", "6.2.c2-00007-M8994FAAAANAZM-1.88616.1.97840.1"),
        ("AAQ281", "6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1"),
    ):
        d_priv_exp = classify_device_props(
            {**priv_props, "gsm.version.baseband": exp_bb, "firmware_build_id": exp_fw},
            profiles,
        )
        assert d_priv_exp["route"] == "EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED", d_priv_exp
        assert "python3 cli/volte_ctl.py deploy --experimental-priv-baseband" in d_priv_exp["recommended_commands"]
    assert len(search_catalog("venice")) == 1

    # 13. v2.0.4-r1 regressions: Priv SDK 31/32 routing, preflight order before ROM-bundled guard,
    #     non-deployed bundled ROM radio-loss guard, Priv radio-loss wording, context_valid==0, Q6ZIP soft warning,
    #     and unified early-inspect decision schema
    d_priv_a12 = classify_device_props({**priv_props, "ro.build.version.sdk": "32"}, profiles)
    assert d_priv_a12["route"] == "NEEDS_ANDROID11_ROM_FIRST", d_priv_a12
    d_a12_bad_bb_bundled = classify_device_props(
        {**a12_props, "gsm.version.baseband": "MPSS.DI.2.0.1.c1.16-M8974AAAAANPZM-1"},
        profiles,
        gates={"rom_bundled_ims_packages": ["com.passport.volte"]},
        volte_healthy=False,
    )
    assert d_a12_bad_bb_bundled["route"] == "NEEDS_COMPATIBLE_BASEBAND", d_a12_bad_bb_bundled
    d_a12_nosim_bundled = classify_device_props(
        {**a12_props, "gsm.sim.state": ""},
        profiles,
        gates={"rom_bundled_ims_packages": ["com.passport.volte"], "ims_package_installed": False},
        volte_healthy=False,
    )
    assert d_a12_nosim_bundled["route"] == "NEEDS_SIM_OR_LTE", d_a12_nosim_bundled
    d_priv_loss = classify_device_props(
        {**priv_props, "gsm.sim.state": ""},
        profiles,
        gates={"ims_package_installed": True},
        volte_healthy=False,
    )
    assert d_priv_loss["route"] == "POST_DEPLOY_RADIO_LOSS_NEEDS_ROLLBACK"
    assert "AAQ289" in d_priv_loss["reason"] and "AAB982" not in d_priv_loss["reason"]
    d_pp_startup = classify_device_props(
        {
            "ro.product.device": "wolverine",
            "ro.product.model": "Passport",
            "ro.build.version.sdk": "30",
            "gsm.sim.state": "LOADED",
            "gsm.version.baseband": "",
            "service_voice_state": "OUT_OF_SERVICE",
            "service_data_state": "OUT_OF_SERVICE",
        },
        profiles,
    )
    assert d_pp_startup["route"] == "PASSPORT_RADIO_STARTUP_UNAVAILABLE"
    fake_ims_invalid_ctx = bytearray(fake_ims)
    fake_ims_invalid_ctx[34] = 0
    assert decode_pdp_profile_bytes(bytes(fake_ims_invalid_ctx))["slot_classification"] == "IMS_CANDIDATE_NEEDS_STAGE6A_FLAGS"
    d_s5_q6zip = classify_device_props(
        {
            "ro.product.brand": "samsung",
            "ro.product.device": "klte",
            "ro.product.model": "SM-G900F",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
        },
        profiles,
        gates={"modem_ims_symbols_checked": True, "modem_has_ims_symbols": False},
    )
    assert d_s5_q6zip["route"] == "CANDIDATE_MSM8974_PORTING"
    assert any("Q6ZIP" in w for w in d_s5_q6zip["warnings"])
    assert classify_device_props({"ro.product.device": "kltevzw", "ro.product.model": "SM-G900V", "ro.build.version.sdk": "30"}, profiles)["route"] == "UNSUPPORTED_HARDWARE_VARIANT"
    early = _early_inspect_result(connected=False, transport=None, route="NO_USB_DEVICE_DETECTED", reason="none")
    assert early["decision"]["route"] == "NO_USB_DEVICE_DETECTED"

    print(json.dumps({"self_test": "PASS", "assertions": 79, "catalog_families": len(DEVICE_FAMILIES)}, indent=2))
    return 0


def build_scaffold_profile(
    profile_id: str,
    device: str,
    model_contains: str,
    display_name: str,
    ims_pdp_path: str,
) -> dict[str, Any]:
    return {
        "profile_id": profile_id,
        "display_name": display_name,
        "status": "experimental",
        "soc": "Qualcomm Snapdragon 800/801 (MSM8974, 32-bit ARMv7-A)",
        "match": {
            "ro_product_device": device,
            "ro_product_model_contains": model_contains,
            "android_sdk": 30,
            "selinux": "Enforcing",
        },
        "modem_provisioning": {
            "mode": "stage6a_standalone_dcm",
            "provisioner_binary": "TODO_BUILD_DEVICE_VERIFIED_PROVISIONER",
            "ims_pdp_profile_path": ims_pdp_path,
            "ims_pdp_profile_bytes": 789,
            "ims_pdp_type": "IPV4V6",
            "reg_config_path": "/nv/item_files/ims/qp_ims_reg_config",
            "reg_config_bytes": 405,
            "reg_config_mode": 0,
            "total_managed_efs_items": 54,
        },
        "ims_service": {
            "package": "org.octolab.qcom32ims",
            "service_component": "org.octolab.qcom32ims/.Qcom32VolteImsService",
            "ril_socket": "/dev/socket/qmux_radio/rild_ims0",
            "audio_hal_notes": "Verify Voice-MMode1 / voice-ims path in mixer_paths.xml before promoting status to verified",
        },
        "rf_capabilities": {
            "fdd_lte_bands": [],
            "tdd_lte_bands": [],
            "cdma_1x_voice": False,
            "notes": "Populate exact hardware RF bands for this variant after live verification",
        },
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-root", default=None, help="Optional override path to qcom-volte repository root")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    sub.add_parser("self-test", help="Run offline deterministic unit tests for device routing, PDP decoding, and profile validation")

    p_cat = sub.add_parser("catalog", help="List supported/candidate legacy Qualcomm families, recommended variants, and hardware blockers")
    p_cat.add_argument("--query", default=None, help="Filter by model, codename, or brand (e.g. klte, G900F, cancro, d855, bacon)")

    p_ins = sub.add_parser("inspect", help="Read-only USB/ADB/Fastboot inspection and automatic workflow routing for connected phone")
    p_ins.add_argument("--adb", default=None, help="Optional explicit path to adb executable")
    p_ins.add_argument("--serial", default=None, help="Optional ADB device serial")

    p_pdp = sub.add_parser("decode-pdp", help="Decode a 789-byte /pdp_profiles/profileN binary or hex dump")
    p_pdp.add_argument("path", help="Path to raw 789-byte binary file or hex text file")

    p_val = sub.add_parser("validate-profile", help="Validate one profile.json or all devices/*/profile.json files")
    p_val.add_argument("target", nargs="?", default="all", help="Path to profile.json, or 'all' (default)")

    p_scaf = sub.add_parser("scaffold-profile", help="Generate an experimental devices/<id>/profile.json template for a new MSM8974 port")
    p_scaf.add_argument("--profile-id", required=True, help="Lowercase kebab-case profile ID (e.g. samsung-s5-klte)")
    p_scaf.add_argument("--device", required=True, help="Exact ro.product.device value (e.g. klte)")
    p_scaf.add_argument("--model-contains", required=True, help="Substring of ro.product.model (e.g. SM-G900)")
    p_scaf.add_argument("--display-name", required=True, help="Human-readable device & OS name")
    p_scaf.add_argument("--ims-pdp-path", default="/pdp_profiles/profile4", help="Verified IMS PDP slot path after read-only EFS audit")
    p_scaf.add_argument("--out", default=None, help="Optional output file path (prints JSON to stdout if omitted)")

    args = ap.parse_args(argv)
    repo_root = discover_repo_root(args.repo_root)

    if args.subcmd == "self-test":
        return cmd_self_test(repo_root)

    if args.subcmd == "catalog":
        matches = search_catalog(args.query)
        print(json.dumps({"query": args.query, "count": len(matches), "families": matches}, indent=2, ensure_ascii=False))
        return 0

    if args.subcmd == "inspect":
        report = run_live_inspect(repo_root, args.adb, args.serial)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    if args.subcmd == "decode-pdp":
        p = Path(args.path).expanduser().resolve()
        raw = p.read_bytes()
        if len(raw) != 789:
            txt = raw.decode("ascii", errors="ignore").strip()
            hex_clean = re.sub(r"[^0-9a-fA-F]", "", txt)
            if len(hex_clean) == 789 * 2:
                raw = bytes.fromhex(hex_clean)
        decoded = decode_pdp_profile_bytes(raw)
        print(json.dumps(decoded, indent=2, ensure_ascii=False))
        return 0 if decoded.get("valid_789b_struct") else 1

    if args.subcmd == "validate-profile":
        targets: list[Path] = []
        if args.target == "all":
            targets = sorted((repo_root / "devices").glob("*/profile.json"))
        else:
            targets = [Path(args.target).expanduser().resolve()]
        results: list[dict[str, Any]] = []
        any_err = False
        for t in targets:
            prof = json.loads(t.read_text(encoding="utf-8"))
            errs = validate_profile_dict(prof)
            if errs:
                any_err = True
            results.append({"file": str(t), "profile_id": prof.get("profile_id"), "status": prof.get("status"), "valid": not errs, "errors": errs})
        print(json.dumps({"all_valid": not any_err, "profiles": results}, indent=2, ensure_ascii=False))
        return 1 if any_err else 0

    if args.subcmd == "scaffold-profile":
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", args.profile_id.strip()):
            raise ValueError(f"Invalid --profile-id {args.profile_id!r}: expected lowercase kebab-case (e.g. samsung-s5-klte)")
        draft = build_scaffold_profile(
            args.profile_id.strip(),
            args.device,
            args.model_contains,
            args.display_name,
            args.ims_pdp_path,
        )
        errs = validate_profile_dict(draft)
        if errs:
            raise ValueError(f"Generated profile failed schema check: {errs}")
        rendered = json.dumps(draft, indent=2, ensure_ascii=False) + "\n"
        if args.out:
            out_p = Path(args.out).expanduser().resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(rendered, encoding="utf-8", newline="\n")
        print(rendered, end="")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
