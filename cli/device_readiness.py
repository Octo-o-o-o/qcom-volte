#!/usr/bin/env python3
"""32-Bit Qualcomm Device Catalog, 100% Read-Only 4-Gate Readiness Inspector,
and AI + GitHub Self-Adaptation Guide for the Qcom32 VoLTE & IMS Stack.

Zero third-party dependencies. Runs identically in source checkouts, portable ZIPs,
and frozen PyInstaller Windows EXEs. Never performs any EFS, property, or filesystem writes.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

GITHUB_REPO_URL = "https://github.com/Octo-o-o-o/qcom-volte"
WEBSITE_URL = "https://qcom-volte.octoooo.com/"
BB10_SISTER_URL = "https://bb10-volte.octoooo.com/"
SKILL_PATH_AGENTS = ".agents/skills/qcom-volte/SKILL.md"
SKILL_PATH_CLAUDE = ".claude/skills/qcom-volte/SKILL.md"
SUPPORTED_ANDROID_SDKS: tuple[int, ...] = (30, 31, 32)
ROM_BUNDLED_IMS_PKGS: tuple[str, ...] = ("com.passport.volte",)

PRIV_VENICE_DEVICES: tuple[str, ...] = ("venice",)
PRIV_MODEL_TOKENS: tuple[str, ...] = ("priv", "stv100", "venice")
PRIV_VERIFIED_FIRMWARE_BUILD_IDS: tuple[str, ...] = ("AAQ289",)
PRIV_EXPERIMENTAL_FIRMWARE_BUILD_IDS: tuple[str, ...] = ("AAV985", "AAW068", "AAQ280", "AAQ281")

PASSPORT_WSERIES_DEVICES: tuple[str, ...] = (
    "wolverine",
    "oslo",
    "wichita",
    "keian",
    "wseries",
    "windermere",
)
PASSPORT_MODEL_TOKENS: tuple[str, ...] = (
    "passport",
    "sqw100",
    "oslo",
    "wichita",
    "keian",
    "windermere",
)

PII_REDACT_RE = re.compile(r"\b\d{11,20}\b")


def sanitize_text(text: str) -> str:
    return PII_REDACT_RE.sub("<REDACTED_DIGITS>", text or "")


CATALOG_FAMILIES: list[dict[str, Any]] = [
    {
        "family_id": "blackberry-passport-wolverine",
        "tier": "mixed_verified_and_experimental",
        "soc": "MSM8974AA (Snapdragon 801)",
        "codenames": list(PASSPORT_WSERIES_DEVICES),
        "models": [
            "Passport",
            "Passport Silver Edition",
            "SQW100-1",
            "SQW100-2",
            "SQW100-3",
            "SQW100-4",
            "Oslo",
            "Wichita",
            "Keian",
        ],
        "name_zh": "黑莓 Passport 家族（一台 wolverine 已验证；银色版 oslo 等未验证）",
        "name_en": "BlackBerry Passport family (one wolverine verified; Silver Edition oslo and others unverified)",
        "rom_zh": "LineageOS 18.1 / 19.1 (Android 11 / 12, API 30–32, lineage_wseries)",
        "rom_en": "LineageOS 18.1 / 19.1 (Android 11 / 12, API 30–32, lineage_wseries)",
        "status_zh": "仅一台 wolverine 真机验证（Android 11 完整验收；Android 12 仅验证 ROM 内置 com.passport.volte 通话）；其他代号未验证，默认只读；回滚可用",
        "status_en": "One wolverine unit verified (full Android 11 acceptance; Android 12 ROM-bundled com.passport.volte calls verified); other codenames unverified and read-only by default; rollback available",
    },
    {
        "family_id": "blackberry-priv-venice",
        "tier": "verified",
        "soc": "MSM8992 (Snapdragon 808, 64-bit ARM64)",
        "codenames": ["venice"],
        "models": ["Priv", "PRIV", "STV100-1", "STV100-2", "STV100-3", "STV100-4"],
        "name_zh": "黑莓 Priv (venice / STV100 · 64 位 ARM64 · 一台已验证)",
        "name_en": "BlackBerry Priv (venice / STV100 · 64-bit ARM64 · one unit verified)",
        "rom_zh": "LineageOS 18.1 (Android 11, API 30, AAQ289 / MPSS.BO.2.6)",
        "rom_en": "LineageOS 18.1 (Android 11, API 30, AAQ289 / MPSS.BO.2.6)",
        "status_zh": "一台 STV100 真机验证：联通 46001 与电信 46003/46011 主被叫通话、冷重启与 5.1 秒飞行模式自恢复通过；移动 46000 配置就绪待实卡复核；支持一键激活与对称回滚",
        "status_en": "One STV100 unit verified: China Unicom 46001 & China Telecom 46003/46011 MO/MT calls, cold reboot & 5.1s airplane recovery verified; China Mobile 46000 pending live SIM check; deploy & rollback supported",
    },
    {
        "family_id": "samsung-galaxy-s5-klte",
        "tier": "candidate",
        "soc": "MSM8974AC (Snapdragon 801)",
        "codenames": [
            "klte",
            "klteduos",
            "kltechn",
            "kltechnduo",
            "kltedv",
            "kltekdi",
            "kltekor",
            "klteactivexx",
        ],
        "models": [
            "SM-G900F",
            "SM-G900FD",
            "SM-G900I",
            "SM-G900K",
            "SM-G900L",
            "SM-G900M",
            "SM-G900P",
            "SM-G900S",
            "SM-G900T",
            "SM-G900W8",
            "SM-G9006V",
            "SM-G9008V",
            "SM-G9009D",
            "SCL23",
            "SC-04F",
        ],
        "name_zh": "三星 Galaxy S5 骁龙候选机型 (klte / klteduos / kltechn)",
        "name_en": "Samsung Galaxy S5 Snapdragon Family (klte / klteduos / kltechn)",
        "rom_zh": "官方/非官方 LineageOS 18.1（注意：官方签名为 release-keys，需平台密钥重签或放入 priv-app）",
        "rom_en": "Official/Unofficial LineageOS 18.1 (Note: official builds use release-keys; sign APK with ROM key or use priv-app)",
        "status_zh": "内置只读体检 + 可通过 AI + GitHub 仓库 Skill 安全解码 /pdp_profiles/ 自助建档（避开 SM-G900H 猎户座与 G900A/V 锁 BL）",
        "status_en": "Read-only check built in + self-adapt via AI + GitHub repo Skill (excludes Exynos SM-G900H & locked G900A/V)",
    },
    {
        "family_id": "xiaomi-mi4-cancro",
        "tier": "candidate",
        "soc": "MSM8974AC (Snapdragon 801)",
        "codenames": ["cancro", "virgo"],
        "models": ["MI 4LTE", "MI 4LTE-CT", "MI 4LTE-CU", "MI 4LTE-CMCC", "MI NOTE LTE"],
        "name_zh": "小米 4 LTE / 小米 Note 4G 版 (cancro / virgo)",
        "name_en": "Xiaomi Mi 4 LTE / Mi Note LTE (cancro / virgo)",
        "rom_zh": "社区非官方 LineageOS 18.1 (test-keys，先将底包合并分区刷至 MIUI MM 基带)",
        "rom_en": "Unofficial LineageOS 18.1 (test-keys; ensure Marshmallow partition layout + LTE modem firmware)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档（注意：联通/电信 3G 版 MI 4W / MI 3W 无 LTE 硬件不支持）",
        "status_en": "Read-only check + AI + GitHub self-porting (Note: 3G-only MI 4W / MI 3W lacks LTE baseband)",
    },
    {
        "family_id": "oneplus-one-bacon",
        "tier": "candidate",
        "soc": "MSM8974AC (Snapdragon 801)",
        "codenames": ["bacon", "find7", "find7s"],
        "models": ["A0001", "ONEPLUS A0001", "X9006", "X9007", "X9076", "X9077"],
        "name_zh": "一加手机 1 / OPPO Find 7 系列 (bacon / find7)",
        "name_en": "OnePlus One / OPPO Find 7 & 7a (bacon / find7)",
        "rom_zh": "LineageOS 18.1 (Android 11)",
        "rom_en": "LineageOS 18.1 (Android 11)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档（建议刷入含 qipcall 符号的 OxygenOS/氢OS/Find7 底包基带）",
        "status_en": "Read-only check + AI + GitHub self-porting (verify Gate 3 qipcall symbols in modem firmware first)",
    },
    {
        "family_id": "sony-xperia-z1-z2-z3",
        "tier": "candidate",
        "soc": "MSM8974AB / MSM8974AC (Shinano / Rhine)",
        "codenames": ["sirius", "leo", "z3", "aries", "z3c", "castor", "honami", "amami", "togari"],
        "models": ["D6503", "D6603", "D6633", "D6653", "D5803", "D5833", "C6903", "D5503", "SO-01G", "SO-02G"],
        "name_zh": "索尼 Xperia Z1 / Z2 / Z3 / Z3 Compact 系列 (sirius / leo / aries / honami)",
        "name_en": "Sony Xperia Z1 / Z2 / Z3 / Z3 Compact Family (sirius / leo / aries / honami)",
        "rom_zh": "LineageOS 18.1（注意解锁 BL 前先备份 TA 分区 DRM 密钥）",
        "rom_en": "LineageOS 18.1 (Back up TA partition DRM keys before bootloader unlock)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档（日版/欧版原厂已带 VoLTE 基带，适配成功率高）",
        "status_en": "Read-only check + AI + GitHub self-porting (stock Xperia Z2/Z3 modems commonly include full IMS engines)",
    },
    {
        "family_id": "lg-g3-g2-msm8974",
        "tier": "candidate",
        "soc": "MSM8974AC / MSM8974AA",
        "codenames": ["d855", "d850", "d851", "d852", "f400", "ls990", "vs985", "d802", "d800", "d801", "ls980", "vs980"],
        "models": ["LG-D855", "LG-D850", "LG-D851", "LG-F400", "LG-VS985", "LG-D802"],
        "name_zh": "LG G3 / LG G2 系列 (d855 / f400 / vs985 / d802)",
        "name_en": "LG G3 / LG G2 Family (d855 / f400 / vs985 / d802)",
        "rom_zh": "LineageOS 18.1 (Android 11)",
        "rom_en": "LineageOS 18.1 (Android 11)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档（韩版 F400 与美版 VS985 原厂即带完整 IMS 配置）",
        "status_en": "Read-only check + AI + GitHub self-porting (Korean F400 & Verizon VS985 ship with rich IMS modem tables)",
    },
    {
        "family_id": "htc-one-m8",
        "tier": "candidate",
        "soc": "MSM8974AB / MSM8974AC",
        "codenames": ["m8", "m8d", "b2ul"],
        "models": ["HTC One_M8", "HTC M8w", "HTC M8t", "0P6B"],
        "name_zh": "HTC One M8 / Butterfly 2 系列 (m8 / m8d / b2ul)",
        "name_en": "HTC One M8 / Butterfly 2 Family (m8 / m8d / b2ul)",
        "rom_zh": "LineageOS 18.1 (Android 11)",
        "rom_en": "LineageOS 18.1 (Android 11)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档",
        "status_en": "Read-only check + AI + GitHub self-porting",
    },
    {
        "family_id": "motorola-victara-shamu",
        "tier": "candidate",
        "soc": "MSM8974AC / APQ8084 + MDM9625M",
        "codenames": ["victara", "quark", "shamu"],
        "models": ["XT1092", "XT1095", "XT1096", "XT1097", "XT1225", "XT1254", "Nexus 6"],
        "name_zh": "Moto X 2014 / Droid Turbo / Google Nexus 6 (victara / quark / shamu)",
        "name_en": "Moto X 2014 / Droid Turbo / Google Nexus 6 (victara / quark / shamu)",
        "rom_zh": "LineageOS 18.1（注：Nexus 6 为外挂 MDM9625M 基带，需由 AI 先做 Gate 2/3 只读探测）",
        "rom_en": "LineageOS 18.1 (Note: Nexus 6 uses discrete MDM9625M modem; run Gate 2/3 read-only check first)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档",
        "status_en": "Read-only check + AI + GitHub self-porting",
    },
    {
        "family_id": "samsung-note3-note4-s4ltea",
        "tier": "candidate",
        "soc": "MSM8974 / APQ8084",
        "codenames": ["hlte", "hltechn", "hltekor", "trlte", "trlteduos", "ks01lte"],
        "models": ["SM-N9005", "SM-N9008V", "SM-N910F", "SM-N910G", "SM-N9100", "GT-I9506"],
        "name_zh": "三星 Note 3 / Note 4 / S4 LTE-A 骁龙版 (hlte / trlte / ks01lte)",
        "name_en": "Samsung Galaxy Note 3 / Note 4 / S4 LTE-A Snapdragon (hlte / trlte / ks01lte)",
        "rom_zh": "LineageOS 18.1（仅限骁龙版，不含 N9000 / N910C 猎户座版）",
        "rom_en": "LineageOS 18.1 (Snapdragon variants only; excludes Exynos N9000 / N910C)",
        "status_zh": "内置只读体检 + AI + GitHub 自助建档",
        "status_en": "Read-only check + AI + GitHub self-porting",
    },
    {
        "family_id": "qualcomm-msm8926-sd400",
        "tier": "candidate",
        "soc": "MSM8926 / MSM8928 (Snapdragon 400 LTE)",
        "codenames": ["peregrine", "thea", "titan", "eagle", "dior", "kminilte"],
        "models": ["XT1039", "XT1040", "XT1045", "XT1072", "D2303", "HM NOTE 1LTE", "SM-G800F"],
        "name_zh": "高通骁龙 400 32 位 4G 机型 (Moto G LTE / 红米 Note 4G / Xperia M2 / S5 Mini)",
        "name_en": "Snapdragon 400 32-Bit LTE Devices (Moto G LTE / Redmi Note 4G / Xperia M2 / S5 Mini)",
        "rom_zh": "LineageOS 18.1（须先在 Gate 3 确认基带含 qipcall 符号）",
        "rom_en": "LineageOS 18.1 (Verify Gate 3 qipcall modem symbols first)",
        "status_zh": "内置只读体检 + AI + GitHub 自助探索",
        "status_en": "Read-only check + AI + GitHub self-exploration",
    },
]


def is_passport_wseries(device: str, model: str) -> bool:
    dev_l = (device or "").strip().lower()
    mod_l = (model or "").strip().lower()
    dev_hit = dev_l in PASSPORT_WSERIES_DEVICES
    mod_hit = any(tok in mod_l for tok in PASSPORT_MODEL_TOKENS)
    return dev_hit and mod_hit


def is_priv_venice(device: str, model: str) -> bool:
    dev_l = (device or "").strip().lower()
    mod_l = (model or "").strip().lower()
    return dev_l in PRIV_VENICE_DEVICES and any(tok in mod_l for tok in PRIV_MODEL_TOKENS)


def assess_priv_baseband(
    baseband: str,
    firmware_build_id: str = "",
    *,
    require_firmware_id: bool = True,
    allow_experimental_firmware_id: bool = False,
) -> dict[str, Any]:
    bb = (baseband or "").strip()
    bb_u = bb.upper()
    fw = (firmware_build_id or "").strip().upper()
    has_bo26 = ("BO.2.6" in bb_u) or ("M8994FAAAANAZM" in bb_u)
    if not bb:
        return {
            "compatible": False,
            "experimental_priv_firmware": False,
            "reason": "missing_baseband",
            "detail_zh": "未读取到 gsm.version.baseband，请确认无线电已启动后再检查。",
            "detail_en": "gsm.version.baseband is empty; wait for radio startup before provisioning.",
        }
    if not has_bo26:
        return {
            "compatible": False,
            "experimental_priv_firmware": False,
            "reason": "unrecognized_priv_baseband",
            "detail_zh": f"当前 Priv 基带（{bb}）与已验证的 AAQ289（MPSS.BO.2.6 / M8994FAAAANAZM）不一致，禁止盲写。",
            "detail_en": f"Priv baseband ({bb}) does not match verified AAQ289 (MPSS.BO.2.6 / M8994FAAAANAZM); write blocked.",
        }
    if fw in PRIV_VERIFIED_FIRMWARE_BUILD_IDS:
        return {
            "compatible": True,
            "experimental_priv_firmware": False,
            "firmware_unverified_needs_root": False,
            "reason": "verified_aaq289",
            "detail_zh": f"通过（已核验 Priv {fw} / MPSS.BO.2.6 基带：{bb}）",
            "detail_en": f"PASS (Verified Priv {fw} / MPSS.BO.2.6 baseband: {bb})",
        }
    if fw in PRIV_EXPERIMENTAL_FIRMWARE_BUILD_IDS:
        if allow_experimental_firmware_id:
            return {
                "compatible": True,
                "experimental_priv_firmware": True,
                "firmware_unverified_needs_root": False,
                "reason": "experimental_offline_audited_priv_firmware",
                "detail_zh": (
                    f"实验放行（Priv 同分支 MPSS.BO.2.6.2.C2 基带 {fw} / {bb}：已完成离线镜像比对，"
                    "内置 MCFG 与核心 VoLTE 日志子系统与 AAQ289 一致，但未经真机实测；已要求双确认与机外 EFS 分区备份）"
                ),
                "detail_en": (
                    f"EXPERIMENTAL OPT-IN (Offline-audited Priv MPSS.BO.2.6.2.C2 baseband {fw} / {bb}: "
                    "identical embedded MCFG and core VoLTE QSR subsystems vs AAQ289, not yet live-verified on hardware; "
                    "explicit dual confirmation and off-device raw EFS partition backup required)"
                ),
            }
        return {
            "compatible": False,
            "experimental_priv_firmware": True,
            "reason": "experimental_priv_firmware_id",
            "detail_zh": (
                f"检测到 Priv 同分支 MPSS.BO.2.6.2.C2 基带容器 build_id={fw}（已完成离线镜像比对，内置 MCFG 与 AAQ289 一致，"
                "但尚未在真机实测；默认保护拦截，可使用实验入口在自动备份机外 EFS 分区并二次输入确认后测试，无需降级至 AAQ289）"
            ),
            "detail_en": (
                f"Detected offline-audited Priv MPSS.BO.2.6.2.C2 modem build_id={fw} (identical embedded MCFG vs AAQ289, "
                "not yet live-verified on real hardware; blocked by default — use explicit experimental opt-in with automatic "
                "off-device EFS partition backup and typed confirmation instead of downgrading to AAQ289)"
            ),
        }
    if fw:
        return {
            "compatible": False,
            "experimental_priv_firmware": False,
            "reason": "unverified_priv_firmware_id",
            "detail_zh": f"检测到未审计基带容器 build_id={fw}，目前仅实测 AAQ289（离线已审计实验项：AAV985 / AAW068 / AAQ280 / AAQ281）。",
            "detail_en": f"Detected unaudited modem firmware build_id={fw}; only AAQ289 is live-verified (offline-audited experimental: AAV985 / AAW068 / AAQ280 / AAQ281).",
        }
    if require_firmware_id:
        return {
            "compatible": False,
            "experimental_priv_firmware": False,
            "firmware_unverified_needs_root": True,
            "reason": "firmware_id_unreadable",
            "detail_zh": "运行基带匹配 MPSS.BO.2.6，但需 Root 读取 /firmware/image/contents.txt 核验 build_id（已实测 AAQ289）。",
            "detail_en": "Runtime baseband matches MPSS.BO.2.6; Root is needed to confirm build_id in /firmware/image/contents.txt (AAQ289 verified).",
        }
    return {
        "compatible": True,
        "experimental_priv_firmware": False,
        "firmware_unverified_needs_root": True,
        "reason": "verified_aaq289",
        "detail_zh": f"运行基带匹配 MPSS.BO.2.6（{bb}），部署时将在 Root 下核验 /firmware/image/contents.txt 容器版本。",
        "detail_en": f"Runtime baseband matches MPSS.BO.2.6 ({bb}); deploy will verify /firmware/image/contents.txt under Root.",
    }


def list_catalog_entries(query: str | None = None) -> list[dict[str, Any]]:
    if not query or not query.strip():
        return list(CATALOG_FAMILIES)
    q = query.strip().lower()
    matched: list[dict[str, Any]] = []
    for fam in CATALOG_FAMILIES:
        hay = " ".join(
            [
                str(fam["family_id"]),
                str(fam["soc"]),
                str(fam["name_zh"]),
                str(fam["name_en"]),
                *fam["codenames"],
                *fam["models"],
            ]
        ).lower()
        if q in hay:
            matched.append(fam)
    return matched


def identify_device_props(props: dict[str, str]) -> dict[str, Any]:
    brand = (props.get("ro.product.brand") or props.get("ro.product.manufacturer") or "").strip()
    model = (props.get("ro.product.model") or "").strip()
    device = (props.get("ro.product.device") or "").strip()
    platform = (props.get("ro.board.platform") or "").strip()
    abi = (props.get("ro.product.cpu.abi") or "").strip()
    sdk_raw = (props.get("ro.build.version.sdk") or "").strip()
    sdk_int = int(sdk_raw) if sdk_raw.isdigit() else 0
    tags = (props.get("ro.build.tags") or "").strip()

    dev_l = device.lower()
    mod_u = model.upper()
    brand_l = brand.lower()
    plat_l = platform.lower()
    abi_l = abi.lower()
    test_keys = "test-keys" in tags.lower()

    if is_priv_venice(device, model):
        if sdk_int == 30:
            return {
                "route": "VERIFIED_PRIV_READY",
                "family_id": "blackberry-priv-venice",
                "tier": "verified",
                "name_zh": "黑莓 Priv (venice / MSM8992 · ARM64 · 一台 STV100 已验证)",
                "name_en": "BlackBerry Priv (venice / MSM8992 · ARM64 · one STV100 verified)",
                "summary_zh": "已在 LineageOS 18.1（Android 11 / AAQ289 MPSS.BO.2.6）验证一台联通 46001 与电信 46003/46011 主被叫通话、冷重启与 5.1 秒飞行模式自恢复；移动 46000 配置就绪待实卡复核。",
                "summary_en": "Verified on one LineageOS 18.1 (Android 11 / AAQ289 MPSS.BO.2.6) unit with Unicom 46001 & Telecom 46003/46011 MO/MT calls, cold reboot & 5.1s airplane recovery; China Mobile 46000 pending live check.",
                "prebuilt_apk_compatible": test_keys,
            }
        return {
            "route": "NEEDS_ANDROID11_ROM_FIRST",
            "family_id": "blackberry-priv-venice",
            "tier": "verified",
            "name_zh": "黑莓 Priv (venice · 需 Android 11 LineageOS 18.1)",
            "name_en": "BlackBerry Priv (venice · requires Android 11 LineageOS 18.1)",
            "summary_zh": f"检测到 BlackBerry Priv (SDK {sdk_int})；当前仅验证了 Android 11 (SDK 30) LineageOS 18.1。",
            "summary_en": f"Detected BlackBerry Priv (SDK {sdk_int}); only Android 11 (SDK 30) LineageOS 18.1 is verified.",
            "prebuilt_apk_compatible": False,
        }

    if abi_l.startswith("arm64"):
        return {
            "route": "UNSUPPORTED_64BIT_PLATFORM",
            "family_id": "unsupported-64bit",
            "tier": "unsupported",
            "name_zh": "未建档 64 位平台（仅只读体检）",
            "name_en": "Unverified 64-Bit Platform (Read-Only)",
            "summary_zh": f"检测到 64 位 ABI ({abi})；当前 64 位仅验证了黑莓 Priv (venice / MSM8992)，其他 64 位机型保持只读锁定以防误写。",
            "summary_en": f"Detected 64-bit ABI ({abi}); only BlackBerry Priv (venice / MSM8992) is verified for 64-bit writes; other 64-bit devices remain read-only.",
            "prebuilt_apk_compatible": test_keys,
        }

    if (
        dev_l in ("k3gxx", "k3g", "ha3g", "treltexx", "tre3g")
        or "G900H" in mod_u
        or any(tok in plat_l for tok in ("exynos", "universal54", "mt6", "mt8", "kirin", "hi36", "hi62"))
    ):
        return {
            "route": "UNSUPPORTED_NON_QUALCOMM",
            "family_id": "unsupported-non-qualcomm",
            "tier": "unsupported",
            "name_zh": "非高通骁龙平台（硬件不支持）",
            "name_en": "Non-Qualcomm Platform (Hardware Unsupported)",
            "summary_zh": f"当前设备 ({model} / {platform}) 采用非高通基带（如三星 Exynos / 联发科 / 麒麟），无法使用高通 QMI/EFS2 通话栈。",
            "summary_en": f"Device ({model} / {platform}) does not use a Qualcomm Snapdragon baseband.",
            "prebuilt_apk_compatible": test_keys,
        }

    if dev_l == "pisces" or mod_u in ("MI 4W", "MI 3W", "MI 4C"):
        return {
            "route": "UNSUPPORTED_HARDWARE_VARIANT",
            "family_id": "xiaomi-3g-only-variant",
            "tier": "unsupported",
            "name_zh": "小米 3G 硬件版本（无 4G LTE 基带）",
            "name_en": "Xiaomi 3G-Only Hardware Variant (No LTE Modem)",
            "summary_zh": f"{model} ({device}) 为联通/电信 3G 硬件版，缺少 4G LTE 射频与基带，硬件无法支持 VoLTE。",
            "summary_en": f"{model} ({device}) is a 3G-only hardware edition without a 4G LTE modem.",
            "prebuilt_apk_compatible": test_keys,
        }

    if "G900A" in mod_u or "G900V" in mod_u:
        return {
            "route": "UNSUPPORTED_HARDWARE_VARIANT",
            "family_id": "samsung-s5-locked-bootloader",
            "tier": "unsupported",
            "name_zh": "美版锁 Bootloader 定制机型 (SM-G900A / SM-G900V)",
            "name_en": "Locked-Bootloader Carrier S5 Variant (SM-G900A / SM-G900V)",
            "summary_zh": f"{model} 存在运营商 Bootloader 锁限制（除非早期 eMMC CID 解锁版本），刷机前请谨慎核实。",
            "summary_en": f"{model} typically enforces carrier bootloader lock unless unlocked via early eMMC CID methods.",
            "prebuilt_apk_compatible": test_keys,
        }

    if dev_l == "hammerhead" or mod_u == "NEXUS 5" or "LG-D820" in mod_u or "LG-D821" in mod_u:
        return {
            "route": "MODEM_LACKS_IMS_ENGINE",
            "family_id": "google-nexus-5-hammerhead",
            "tier": "unsupported",
            "name_zh": "Google Nexus 5 (hammerhead — 原厂基带缺失 qipcall IMS 引擎)",
            "name_en": "Google Nexus 5 (hammerhead — Stock Modem Lacks qipcall IMS Engine)",
            "summary_zh": "Nexus 5 原厂高通基带固件裁剪了 Hexagon qipcall VoLTE 引擎，无法通过纯 AP/EFS 配置开启原生 VoLTE。",
            "summary_en": "Stock Nexus 5 baseband omits the Hexagon qipcall IMS engine required for native VoLTE.",
            "prebuilt_apk_compatible": test_keys,
        }

    if is_passport_wseries(device, model):
        if sdk_int in SUPPORTED_ANDROID_SDKS:
            if dev_l != "wolverine":
                return {
                    "route": "EXPERIMENTAL_UNVERIFIED_EDITION",
                    "family_id": "blackberry-passport-wolverine",
                    "tier": "experimental",
                    "name_zh": "Passport 未经真机验证版本（只读）",
                    "name_en": "Passport unverified edition (read-only)",
                    "summary_zh": "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证；默认只读，回滚可用。",
                    "summary_en": "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证; read-only by default; rollback remains available.",
                    "prebuilt_apk_compatible": test_keys,
                }
            if sdk_int >= 31:
                return {
                    "route": "VERIFIED_PASSPORT_READY",
                    "family_id": "blackberry-passport-wolverine",
                    "tier": "verified",
                    "name_zh": "黑莓 Passport wolverine（Android 12 · 仅一台 SQW100-1 ROM 内置通话已验证）",
                    "name_en": "BlackBerry Passport wolverine (Android 12 · ROM-bundled calls verified on one SQW100-1)",
                    "summary_zh": "已在社区 LineageOS 19.1（Android 12）验证一台联通 46001 通过 ROM 内置 com.passport.volte 完成主被叫通话；无内置 IMS 的纯净 Android 12 独立部署尚未真机验证。",
                    "summary_en": "Calls verified on one 46001 unit under community LineageOS 19.1 (Android 12) with ROM-bundled com.passport.volte; standalone deploy on clean Android 12 ROMs is not yet live-verified.",
                    "prebuilt_apk_compatible": test_keys,
                }
            return {
                "route": "VERIFIED_PASSPORT_READY",
                "family_id": "blackberry-passport-wolverine",
                "tier": "verified",
                "name_zh": "黑莓 Passport wolverine（仅一台 SQW100-1 已验证）",
                "name_en": "BlackBerry Passport wolverine (one SQW100-1 verified)",
                "summary_zh": "仅一台联通 46001 真机完成通话验证；其他运营商和机型请查看验证范围。",
                "summary_en": "Calls verified on one 46001 unit; see verification limits for other carriers and editions.",
                "prebuilt_apk_compatible": test_keys,
            }
        return {
            "route": "NEEDS_ANDROID11_ROM_FIRST",
            "family_id": "blackberry-passport-wolverine",
            "tier": "unverified",
            "name_zh": "黑莓 Passport 系列（当前非 Android 11 / 12 系统）",
            "name_en": "BlackBerry Passport Family (Requires Android 11 / 12 · API 30–32)",
            "summary_zh": f"检测到 Passport ({device}) 但当前 SDK 为 {sdk_int}；原厂 BB10 系统请看 {BB10_SISTER_URL}，Android 系统请刷入 LineageOS 18.1 / 19.1。",
            "summary_en": f"Passport ({device}) is on SDK {sdk_int}; visit {BB10_SISTER_URL} for BB10 OS or flash LineageOS 18.1 / 19.1 for Android 11 / 12.",
            "prebuilt_apk_compatible": test_keys,
        }

    matched_fam: dict[str, Any] | None = None
    for fam in CATALOG_FAMILIES[1:]:
        c_hit = any(dev_l == c.lower() or (len(c) >= 4 and dev_l.startswith(c.lower())) for c in fam["codenames"])
        m_hit = any(m.upper() in mod_u for m in fam["models"])
        if c_hit or m_hit:
            matched_fam = fam
            break
    if matched_fam is None and brand_l == "sony" and ("xperia" in mod_u.lower() or mod_u.startswith(("D65", "D66", "D58"))):
        matched_fam = next((f for f in CATALOG_FAMILIES if f["family_id"] == "sony-xperia-z1-z2-z3"), None)

    fam_id = matched_fam["family_id"] if matched_fam else "generic-qcom32-candidate"
    name_zh = matched_fam["name_zh"] if matched_fam else f"高通 32 位候选机型 ({model or device or 'Unknown'})"
    name_en = matched_fam["name_en"] if matched_fam else f"32-Bit Qualcomm Candidate ({model or device or 'Unknown'})"

    if sdk_int not in SUPPORTED_ANDROID_SDKS:
        return {
            "route": "NEEDS_ANDROID11_ROM_FIRST",
            "family_id": fam_id,
            "tier": "candidate",
            "name_zh": name_zh,
            "name_en": name_en,
            "summary_zh": f"当前系统为 Android SDK {sdk_int}；请先刷入 LineageOS 18.1 / 19.1 (Android 11 / 12, API 30–32)，再使用 AI + GitHub 仓库内置 Skill 完成 4-Gate 适配。",
            "summary_en": f"Currently running Android SDK {sdk_int}; flash LineageOS 18.1 / 19.1 (Android 11 / 12, API 30–32) first, then adapt via AI + GitHub repo Skill.",
            "prebuilt_apk_compatible": test_keys,
        }

    return {
        "route": "CANDIDATE_MSM8974_PORTING",
        "family_id": fam_id,
        "tier": "candidate",
        "name_zh": name_zh,
        "name_en": name_en,
        "summary_zh": "通用 Android 11 / 12 通话栈 Qcom32VolteIms 可直接复用；为防止误覆写移动数据/彩信槽位，基带写入已保护锁定，请用 AI + GitHub 仓库内置 Skill 自助适配。",
        "summary_en": "Generic Qcom32VolteIms stack is reusable on Android 11 / 12; direct EFS write is locked to protect data/MMS PDP slots — self-adapt safely with AI + GitHub repo Skill.",
        "prebuilt_apk_compatible": test_keys,
    }


def build_ai_prompt(props: dict[str, str], match: dict[str, Any], gates: dict[str, Any], lang: str = "zh") -> str:
    model = sanitize_text(props.get("ro.product.model") or "Unknown")
    device = sanitize_text(props.get("ro.product.device") or "unknown")
    platform = sanitize_text(props.get("ro.board.platform") or "unknown")
    sdk = sanitize_text(props.get("ro.build.version.sdk") or "0")
    tags = sanitize_text(props.get("ro.build.tags") or "unknown")
    g1 = gates.get("gate1_rom", {}).get("status", "UNKNOWN")
    g2 = gates.get("gate2_ril_diag", {}).get("status", "UNKNOWN")
    g3 = gates.get("gate3_modem_ims", {}).get("status", "UNKNOWN")
    g4 = gates.get("gate4_audio_hal", {}).get("status", "UNKNOWN")
    if not str(lang or "").lower().startswith("zh"):
        return (
            f"I cloned {GITHUB_REPO_URL} and connected my {model} (codename `{device}`, SoC `{platform}`, "
            f"SDK {sdk}, build tags `{tags}`, family `{match['family_id']}`, route `{match['route']}`). "
            f"Read-only 4-Gate summary: Gate1={g1}, Gate2={g2}, Gate3={g3}, Gate4={g4}. "
            f"Please load `{SKILL_PATH_AGENTS}` and guide me step-by-step: run `ai_device_helper.py inspect-adb`, "
            f"decode existing `/pdp_profiles/*` in read-only mode so we never overwrite mobile data or MMS APN slots, "
            f"back up original EFS items, and create a dedicated `devices/<id>/profile.json` for my phone."
        )
    return (
        f"我已经克隆了 {GITHUB_REPO_URL} 并连接了手机 {model}（代号 `{device}`，平台 `{platform}`，"
        f"SDK {sdk}，签名 `{tags}`，识别机系 `{match['family_id']}`，路由 `{match['route']}`）。"
        f"只读四门禁结果：Gate1={g1}, Gate2={g2}, Gate3={g3}, Gate4={g4}。"
        f"请读取仓库内置的 `{SKILL_PATH_AGENTS}` 技能，带我按步骤执行：运行 `ai_device_helper.py inspect-adb`，"
        f"100% 只读解码现有 `/pdp_profiles/*` 以避开移动上网与彩信槽位，先做完整原始 EFS 备份，再为这台机型生成专属 `devices/<id>/profile.json` 完成适配。"
    )


CONFLICTING_LEGACY_IMS_SERVICES: tuple[str, ...] = (
    "imsqmidaemon",
    "imsdatadaemon",
    "ims_rtp_daemon",
    "imscmservice",
)


def extract_firmware_build_id(contents_text: str) -> str:
    if not contents_text:
        return ""
    m = re.search(r"(?im)^\s*build_id\s*:\s*([A-Za-z0-9_.-]+)", contents_text)
    if m:
        return m.group(1).strip()
    m_any = re.search(r"(?i)build_id\s*:\s*([A-Za-z0-9_.-]+)", contents_text)
    return m_any.group(1).strip() if m_any else ""


def assess_legacy_ims_daemon_conflict(
    svc_states: dict[str, str],
    sys_ims_props: dict[str, str] | None = None,
) -> dict[str, Any]:
    active_services: list[str] = []
    for svc, raw_state in (svc_states or {}).items():
        st = (raw_state or "").strip().lower()
        if st in ("running", "restarting"):
            active_services.append(f"{svc}={st}")
    active_sys_props: list[str] = []
    for prop_k, raw_val in (sys_ims_props or {}).items():
        val = (raw_val or "").strip()
        if val == "1":
            active_sys_props.append(f"{prop_k}=1")
    conflicting = bool(active_services or active_sys_props)
    tokens = ", ".join(active_services + active_sys_props)
    if conflicting:
        detail_zh = (
            f"阻断（检测到旧版 ROM 遗留 32 位 vendor IMS 守护进程运行中：{tokens}；"
            "开启 IMS_enable=01 后会与 rild 争抢 QMI_IMSS/IMSA 导致 RIL 崩溃无信号。"
            "请升级 Enforcing 版 LineageOS 18.1 `lineage-18.1-20260129-UNOFFICIAL-wseries` 或在 vendor init 中禁用遗留 ims* 守护进程）"
        )
        detail_en = (
            f"FAIL (Conflicting legacy 32-bit vendor IMS daemon active: {tokens}; "
            "enabling IMS_enable=01 causes QMI_IMSS/IMSA contention and RIL radio loss. "
            "Upgrade to Enforcing LineageOS 18.1 `lineage-18.1-20260129-UNOFFICIAL-wseries` or disable vendor ims* daemons)"
        )
    else:
        detail_zh = "无遗留 vendor IMS 守护进程争抢"
        detail_en = "No conflicting legacy vendor IMS daemons running"
    return {
        "conflicting": conflicting,
        "active_services": active_services,
        "active_sys_props": active_sys_props,
        "detail_zh": detail_zh,
        "detail_en": detail_en,
    }


def assess_passport_baseband(
    baseband: str,
    fw_build_id: str = "",
    *,
    require_firmware_id: bool = True,
) -> dict[str, Any]:
    bb = (baseband or "").strip()
    bb_u = bb.upper()
    fw = (fw_build_id or "").strip()
    fw_u = fw.upper()
    if fw_u.startswith("AAA"):
        return {
            "compatible": False,
            "reason": "LEGACY_AAA_FIRMWARE",
            "baseband": bb,
            "firmware_build_id": fw,
            "detail_zh": (
                f"阻断（检测到早期工程版基带容器 `build_id:{fw}`，缺少正式版 AAB982 完整的 135 项 MCFG IMS 配置，"
                "写入 IMS_enable=01 会导致重启后无信号；请先刷入黑莓 Android `AAB982` 版 `NON-HLOS.bin` 基带镜像）"
            ),
            "detail_en": (
                f"FAIL (Legacy engineering modem container `build_id:{fw}` lacks the full 135-item AAB982 MCFG IMS baseline "
                "and loses cellular signal when IMS_enable=01; flash BlackBerry Android `AAB982` `NON-HLOS.bin` first)"
            ),
        }
    if not bb:
        return {
            "compatible": False,
            "reason": "EMPTY_BASEBAND_PROP",
            "baseband": bb,
            "firmware_build_id": fw,
            "detail_zh": (
                "阻断（当前 `gsm.version.baseband` 为空，基带/RIL 未就绪或处于失联状态；"
                "可尝试固定基带回滚并检查 `AAB982` 基带；不保证恢复原值或信号）"
            ),
            "detail_en": (
                "FAIL (`gsm.version.baseband` is empty — RIL/radio is uninitialized or wedged; "
                "fixed rollback may be attempted; original values and signal recovery are not guaranteed)"
            ),
        }
    if "DI.4.0.1" not in bb_u or "AAAAANAZM" not in bb_u or "DI.2.0.1" in bb_u or "AAAAANPZM" in bb_u:
        return {
            "compatible": False,
            "reason": "INCOMPATIBLE_BASEBAND",
            "baseband": bb,
            "firmware_build_id": fw,
            "detail_zh": (
                f"阻断（当前基带为 `{bb}`，非黑莓 Android `DI.4.0.1 / M8974AAAAANAZM` 基带——例如仍为 BB10 `DI.2.0.1` 射频；"
                "请先刷入 `AAB982` 版 `NON-HLOS.bin` 基带镜像后再激活 VoLTE）"
            ),
            "detail_en": (
                f"FAIL (Baseband `{bb}` is not BlackBerry Android `DI.4.0.1 / M8974AAAAANAZM` — e.g. BB10 `DI.2.0.1` radio; "
                "flash `AAB982` `NON-HLOS.bin` baseband before activating VoLTE)"
            ),
        }
    if not fw_u and not require_firmware_id:
        return {
            "compatible": True,
            "firmware_unverified_needs_root": True,
            "reason": "BASEBAND_PROP_OK_NEEDS_ROOT_FIRMWARE_CHECK",
            "baseband": bb,
            "firmware_build_id": "",
            "detail_zh": (
                f"基带属性已匹配 `{bb}`；当前未开启 ADB Root，开启「Root 授权的调试」后将核验 `/firmware/image/contents.txt` 是否为 `AAB982`"
            ),
            "detail_en": (
                f"Baseband property `{bb}` matched; enable Rooted debugging (UID 0) to verify `build_id:AAB982` in `/firmware/image/contents.txt`"
            ),
        }
    if fw_u != "AAB982":
        return {
            "compatible": False,
            "reason": "MISSING_OR_UNVERIFIED_FIRMWARE_BUILD_ID",
            "baseband": bb,
            "firmware_build_id": fw,
            "detail_zh": f"阻断（固件 build_id 为 `{fw or '未知'}`；必须独立核实 AAB982）",
            "detail_en": f"FAIL (firmware build_id is `{fw or 'unknown'}`; AAB982 is required)",
        }
    return {
        "compatible": True,
        "reason": "OK",
        "baseband": bb,
        "firmware_build_id": fw,
        "detail_zh": f"通过（已核验兼容 Android 基带 `{bb}`{f' / {fw}' if fw else ''}）",
        "detail_en": f"PASS (Compatible Android baseband `{bb}`{f' / {fw}' if fw else ''})",
    }


def run_readonly_readiness_audit(adb: Any) -> dict[str, Any]:
    """Run a 100% read-only 4-Gate hardware/ROM/RIL/Modem/Audio inspection over ADB.
    Never calls `adb root` and never writes any file, property, or EFS item.
    """
    prop_keys = (
        "ro.product.brand",
        "ro.product.manufacturer",
        "ro.product.model",
        "ro.product.device",
        "ro.board.platform",
        "ro.product.cpu.abi",
        "ro.build.version.sdk",
        "ro.build.version.release",
        "ro.build.display.id",
        "ro.build.tags",
        "ro.lineage.version",
        "gsm.version.baseband",
        "gsm.sim.state",
        "gsm.sim.operator.numeric",
        "gsm.network.type",
        "init.svc.ril-daemon",
    )
    props: dict[str, str] = {}
    for k in prop_keys:
        props[k] = sanitize_text(adb.shell(f"getprop {k}", timeout=15, check=False).strip())

    legacy_svc_states: dict[str, str] = {}
    for svc_name in CONFLICTING_LEGACY_IMS_SERVICES:
        st = sanitize_text(adb.shell(f"getprop init.svc.{svc_name}", timeout=10, check=False).strip())
        if st:
            legacy_svc_states[svc_name] = st
    sys_ims_props: dict[str, str] = {}
    for sys_k in ("sys.ims.QMI_DAEMON_STATUS", "sys.ims.DATA_DAEMON_STATUS"):
        sv = sanitize_text(adb.shell(f"getprop {sys_k}", timeout=10, check=False).strip())
        if sv:
            sys_ims_props[sys_k] = sv

    uid_out = adb.shell("id -u", timeout=15, check=False).strip()
    is_root_shell = uid_out == "0"
    selinux = sanitize_text(adb.shell("getenforce", timeout=15, check=False).strip() or "unknown")

    fw_contents_raw = ""
    if is_root_shell:
        fw_contents_raw = sanitize_text(
            adb.shell(
                "cat /firmware/IMAGE/CONTENTS.TXT /firmware/image/contents.txt "
                "/vendor/firmware_mnt/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true",
                timeout=15,
                check=False,
            ).strip()
        )
    fw_build_id = extract_firmware_build_id(fw_contents_raw)

    rild_ls = sanitize_text(
        adb.shell("ls -l /dev/socket/qmux_radio/rild_ims0 2>/dev/null || true", timeout=15, check=False).strip()
    )
    diag_ls = sanitize_text(adb.shell("ls -l /dev/diag 2>/dev/null || true", timeout=15, check=False).strip())
    qmuxd_pid = sanitize_text(adb.shell("pidof qmuxd rild 2>/dev/null || true", timeout=15, check=False).strip())

    audio_hits = sanitize_text(
        adb.shell(
            "grep -E -i -l 'Voice-MMode1|voice-ims|compress-voip|VoLTE' "
            "/vendor/etc/mixer_paths*.xml /system/etc/mixer_paths*.xml 2>/dev/null | head -n 4 || true",
            timeout=20,
            check=False,
        ).strip()
    )
    modem_hits = sanitize_text(
        adb.shell(
            "grep -a -l 'qp_ims_reg_config' "
            "/firmware/image/modem* /vendor/firmware_mnt/image/modem* 2>/dev/null | head -n 4 || true",
            timeout=25,
            check=False,
        ).strip()
    )

    rom_bundled_installed: list[str] = []
    for rpkg in ROM_BUNDLED_IMS_PKGS:
        pm_out = sanitize_text(adb.shell(f"pm path {rpkg} 2>/dev/null || true", timeout=10, check=False).strip())
        if pm_out.startswith("package:"):
            rom_bundled_installed.append(rpkg)
    disabled_pkgs: set[str] = set()
    if rom_bundled_installed:
        dis_out = adb.shell("pm list packages -d 2>/dev/null || true", timeout=10, check=False)
        for ln in dis_out.splitlines():
            s = ln.strip()
            if s.startswith("package:"):
                disabled_pkgs.add(s[len("package:"):].strip())
    rom_bundled_ims_pkgs = [p for p in rom_bundled_installed if p not in disabled_pkgs]
    rom_bundled_disabled_pkgs = [p for p in rom_bundled_installed if p in disabled_pkgs]

    match = dict(identify_device_props(props))
    sdk_str = props.get("ro.build.version.sdk") or "0"
    sdk_int = int(sdk_str) if sdk_str.isdigit() else 0
    test_keys = "test-keys" in (props.get("ro.build.tags") or "").lower()
    is_passport = is_passport_wseries(props.get("ro.product.device") or "", props.get("ro.product.model") or "")
    is_priv = is_priv_venice(props.get("ro.product.device") or "", props.get("ro.product.model") or "")
    legacy_conflict = (
        {"conflicting": False, "active_services": [], "active_sys_props": [], "detail_zh": "", "detail_en": ""}
        if is_priv
        else assess_legacy_ims_daemon_conflict(legacy_svc_states, sys_ims_props)
    )
    passport_bb = (
        assess_passport_baseband(
            props.get("gsm.version.baseband") or "",
            fw_build_id,
            require_firmware_id=is_root_shell,
        )
        if is_passport
        else (
            assess_priv_baseband(
                props.get("gsm.version.baseband") or "",
                fw_build_id,
                require_firmware_id=is_root_shell,
            )
            if is_priv
            else None
        )
    )
    radio_startup_unavailable = False
    if (is_passport and sdk_int in SUPPORTED_ANDROID_SDKS and props.get("gsm.sim.state") == "LOADED"
            and not props.get("gsm.version.baseband")
            and props.get("gsm.network.type", "").lower() in ("", "unknown")
            and fw_build_id in ("", "AAB982")
            and adb.shell("settings get global airplane_mode_on", timeout=10, check=False).strip() == "0"):
        registry = adb.shell("dumpsys -t 5 telephony.registry", timeout=8, check=False)
        radio_startup_unavailable = any(
            "mServiceState=" in line
            and "mVoiceRegState=1(OUT_OF_SERVICE)" in line
            and "mDataRegState=1(OUT_OF_SERVICE)" in line
            for line in registry.splitlines()
        )

    # Gate 1: Android 11 / 12 (SDK 30-32) & Platform Signature
    os_ver_label = props.get("ro.build.version.release") or ("11" if sdk_int == 30 else ("12" if sdk_int in (31, 32) else "?"))
    selinux_note_zh = "；注意当前内核为 SELinux Permissive，建议确认无旧版 vendor 守护进程冲突" if selinux.lower() == "permissive" else ""
    selinux_note_en = "; note kernel is SELinux Permissive — verify no legacy vendor daemon conflicts" if selinux.lower() == "permissive" else ""
    bundled_note_zh = (
        f"；检出启用中的 ROM 内置 IMS 服务（{', '.join(rom_bundled_ims_pkgs)}），支持「仅写基带 EFS（复用内置）」或「停用内置并替换重刷官方版（需 test-keys，可回滚）」"
        if rom_bundled_ims_pkgs
        else (
            f"；ROM 内置 IMS（{', '.join(rom_bundled_disabled_pkgs)}）已停用并切换至官方栈（回滚可复原）"
            if rom_bundled_disabled_pkgs
            else (
                "；无内置 IMS 的纯净 Android 12 独立部署尚未真机验证"
                if (sdk_int >= 31 and is_passport)
                else ""
            )
        )
    )
    bundled_note_en = (
        f"; active ROM-bundled IMS detected ({', '.join(rom_bundled_ims_pkgs)}) — supports EFS-Only (reuse ROM IMS) or Replace with official org.octolab.qcom32ims (test-keys, reversible)"
        if rom_bundled_ims_pkgs
        else (
            f"; ROM-bundled IMS ({', '.join(rom_bundled_disabled_pkgs)}) disabled in favor of official stack (restorable via rollback)"
            if rom_bundled_disabled_pkgs
            else (
                "; standalone Android 12 deploy on clean ROMs without bundled IMS is not yet live-verified"
                if (sdk_int >= 31 and is_passport)
                else ""
            )
        )
    )
    if sdk_int in SUPPORTED_ANDROID_SDKS and test_keys:
        g1_status = "PASS"
        g1_zh = f"通过（Android {os_ver_label} SDK {sdk_int} + test-keys，可直接安装预编译 Qcom32VolteIms.apk{selinux_note_zh}{bundled_note_zh}）"
        g1_en = f"PASS (Android {os_ver_label} SDK {sdk_int} + test-keys; prebuilt Qcom32VolteIms.apk installs directly{selinux_note_en}{bundled_note_en})"
    elif sdk_int in SUPPORTED_ANDROID_SDKS:
        g1_status = "WARN_RELEASE_KEYS"
        g1_zh = f"注意（Android {os_ver_label} SDK {sdk_int}，但签名为 `{props.get('ro.build.tags')}`；需用 ROM 平台密钥重签 APK 或通过 rom-integration/ 集成{bundled_note_zh}）"
        g1_en = f"WARN (Android {os_ver_label} SDK {sdk_int} with `{props.get('ro.build.tags')}`; re-sign APK with ROM platform key or use rom-integration/{bundled_note_en})"
    else:
        g1_status = "FAIL_NEEDS_ANDROID11"
        g1_zh = f"未满足（当前 SDK {sdk_int} / Android {props.get('ro.build.version.release') or '?'}，需先刷入 LineageOS 18.1 / 19.1 Android 11 / 12）"
        g1_en = f"FAIL (Running SDK {sdk_int} / Android {props.get('ro.build.version.release') or '?'}; flash LineageOS 18.1 / 19.1 Android 11 / 12 first)"

    # Gate 2: QCRIL IMS Socket, /dev/diag & Legacy IMS Daemon Conflict
    rild_ok = "rild_ims0" in rild_ls and "No such file" not in rild_ls
    diag_ok = "/dev/diag" in diag_ls and "No such file" not in diag_ls
    if legacy_conflict["conflicting"]:
        g2_status = "FAIL_LEGACY_IMS_DAEMON_CONFLICT"
        g2_zh = legacy_conflict["detail_zh"]
        g2_en = legacy_conflict["detail_en"]
    elif rild_ok and diag_ok:
        g2_status = "PASS"
        g2_zh = "通过（已检出 /dev/socket/qmux_radio/rild_ims0 与 /dev/diag，且无遗留 imsqmidaemon 争抢）"
        g2_en = "PASS (/dev/socket/qmux_radio/rild_ims0 and /dev/diag both present; no legacy imsqmidaemon contention)"
    elif not is_root_shell and (not rild_ok or not diag_ok):
        g2_status = "NEEDS_ROOT_VISIBILITY"
        g2_zh = (
            f"部分受 SELinux 隐藏（当前 shell UID={uid_out}；rild_ims0={'可见' if rild_ok else '需 Root 查看'}, "
            f"/dev/diag={'可见' if diag_ok else '需 Root 查看'}；开启开发者选项「Root 授权的调试」后可由 AI 完整核验）"
        )
        g2_en = (
            f"PARTIAL_VISIBILITY (shell UID={uid_out}; rild_ims0={'visible' if rild_ok else 'needs root'}, "
            f"/dev/diag={'visible' if diag_ok else 'needs root'}; enable Rooted debugging for full AI check)"
        )
    else:
        g2_status = "WARN_MISSING_NODE"
        g2_zh = f"待核查（rild_ims0={'存在' if rild_ok else '未检出'}, /dev/diag={'存在' if diag_ok else '未检出'}）"
        g2_en = f"WARN (rild_ims0={'present' if rild_ok else 'missing'}, /dev/diag={'present' if diag_ok else 'missing'})"

    # Gate 3: Modem Hexagon IMS Engine & Passport Baseband Verification
    if radio_startup_unavailable and not legacy_conflict["conflicting"]:
        g3_status = "FAIL_RADIO_STARTUP_UNAVAILABLE"
        g3_zh = "SIM 已加载，但语音和数据均无服务，运行时基带版本为空。先只读核对基带运行模式及固件来源；工厂测试模式是已见过的一种原因。"
        g3_en = "SIM loaded, but voice and data are out of service and the runtime baseband is blank. Check the modem operating mode and firmware provenance read-only. Factory test mode is one observed cause."
    elif passport_bb is not None and not passport_bb["compatible"]:
        if is_priv and passport_bb.get("experimental_priv_firmware"):
            g3_status = "WARN_EXPERIMENTAL_PRIV_BASEBAND"
        else:
            g3_status = "FAIL_INCOMPATIBLE_BASEBAND"
        g3_zh = passport_bb["detail_zh"]
        g3_en = passport_bb["detail_en"]
    elif passport_bb is not None and passport_bb.get("firmware_unverified_needs_root"):
        g3_status = "NEEDS_ROOT_VISIBILITY"
        g3_zh = passport_bb["detail_zh"]
        g3_en = passport_bb["detail_en"]
    elif modem_hits or (is_priv and passport_bb is not None and passport_bb["compatible"]):
        g3_status = "PASS"
        if modem_hits:
            first_modem = modem_hits.splitlines()[0]
            bb_note_zh = f"，基带版本 `{fw_build_id}`" if fw_build_id else ""
            bb_note_en = f", container `{fw_build_id}`" if fw_build_id else ""
            g3_zh = f"通过（基带镜像检出 `qp_ims_reg_config` IMS 引擎符号：{first_modem}{bb_note_zh}）"
            g3_en = f"PASS (`qp_ims_reg_config` IMS symbol confirmed in {first_modem}{bb_note_en})"
        else:
            g3_zh = passport_bb["detail_zh"]
            g3_en = passport_bb["detail_en"]
    elif not is_root_shell:
        g3_status = "NEEDS_ROOT_VISIBILITY"
        g3_zh = "待开启 Root 调试后只读扫描 `/firmware/image/modem*` 中的 `qp_ims_reg_config` 符号"
        g3_en = "UNCHECKED (Enable Rooted debugging so AI can read-only scan `/firmware/image/modem*` for `qp_ims_reg_config`)"
    else:
        g3_status = "WARN_NOT_DETECTED"
        g3_zh = "未直接扫到（可能基带分区为 Q6ZIP 压缩段或挂载路径不同，可由 AI 用 `qcom-volte` 技能深入核验）"
        g3_en = "WARN (Not matched in plain strings; may use Q6ZIP compressed segments or alternate mount path — check with AI Skill)"

    if g3_status == "FAIL_RADIO_STARTUP_UNAVAILABLE":
        match.update(route="PASSPORT_RADIO_STARTUP_UNAVAILABLE", summary_zh=g3_zh, summary_en=g3_en)
    elif (
        is_priv
        and sdk_int in SUPPORTED_ANDROID_SDKS
        and passport_bb is not None
        and not passport_bb["compatible"]
        and passport_bb.get("experimental_priv_firmware")
    ):
        match["route"] = "EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED"
        match["summary_zh"] = (
            f"实验性同分支 Priv 基带（build_id={fw_build_id}，未经真机实测）：默认保护拦截写入；"
            "已完成离线镜像比对（内置 MCFG 与 AAQ289 一致），无需降级至 AAQ289，"
            "可通过 `--experimental-priv-baseband` 或桌面工具双确认实验入口在自动备份机外 EFS 分区后测试。"
        )
        match["summary_en"] = (
            f"Experimental offline-audited Priv baseband (build_id={fw_build_id}, not live-verified on hardware): "
            "blocked by default; embedded MCFG matches AAQ289 — no need to downgrade. "
            "Use `--experimental-priv-baseband` or desktop typed confirmation (auto-backs up raw EFS partitions off-device first)."
        )
    elif (is_passport or is_priv) and sdk_int in SUPPORTED_ANDROID_SDKS and (
        legacy_conflict["conflicting"] or (passport_bb is not None and not passport_bb["compatible"])
    ):
        reasons_zh: list[str] = []
        reasons_en: list[str] = []
        if legacy_conflict["conflicting"]:
            reasons_zh.append(legacy_conflict["detail_zh"])
            reasons_en.append(legacy_conflict["detail_en"])
        if passport_bb is not None and not passport_bb["compatible"]:
            reasons_zh.append(passport_bb["detail_zh"])
            reasons_en.append(passport_bb["detail_en"])
        match["route"] = "NEEDS_ROM_OR_BASEBAND_UPGRADE"
        match["summary_zh"] = (
            "基带写入已自动保护阻断："
            + "；".join(reasons_zh)
            + "。若当前无信号可尝试固定基带回滚，但不保证恢复原值或信号。"
        )
        match["summary_en"] = (
            "EFS write guarded & blocked: "
            + "; ".join(reasons_en)
            + ". Fixed rollback may be attempted after signal loss; original values and signal recovery are not guaranteed."
        )

    # Gate 4: Audio HAL VoLTE Voice Path
    if audio_hits:
        g4_status = "PASS"
        first_audio = audio_hits.splitlines()[0]
        g4_zh = f"通过（检出语音路由配置：{first_audio}）"
        g4_en = f"PASS (Found VoLTE/Voice-MMode1 mixer route in {first_audio})"
    else:
        g4_status = "WARN_CHECK_MIXER"
        g4_zh = "待核查（未在默认 mixer_paths*.xml 匹配到 Voice-MMode1，请让 AI 检查 vendor 音频配置）"
        g4_en = "WARN (Voice-MMode1 not matched in default mixer_paths*.xml; let AI inspect vendor audio configs)"

    gates = {
        "gate1_rom": {"status": g1_status, "detail_zh": g1_zh, "detail_en": g1_en},
        "gate2_ril_diag": {
            "status": g2_status,
            "rild_ims0_ls": rild_ls,
            "diag_ls": diag_ls,
            "daemons": qmuxd_pid,
            "legacy_ims_conflict": legacy_conflict,
            "detail_zh": g2_zh,
            "detail_en": g2_en,
        },
        "gate3_modem_ims": {
            "status": g3_status,
            "modem_hits": modem_hits,
            "firmware_build_id": fw_build_id,
            "passport_baseband_check": passport_bb,
            "detail_zh": g3_zh,
            "detail_en": g3_en,
        },
        "gate4_audio_hal": {"status": g4_status, "audio_hits": audio_hits, "detail_zh": g4_zh, "detail_en": g4_en},
    }

    audit: dict[str, Any] = {
        "checked_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(),
        "readonly_zero_writes": True,
        "shell_uid": uid_out,
        "selinux": selinux,
        "firmware_build_id": fw_build_id,
        "rom_bundled_ims_packages": rom_bundled_ims_pkgs,
        "rom_bundled_ims_installed_packages": rom_bundled_installed,
        "rom_bundled_ims_disabled_packages": rom_bundled_disabled_pkgs,
        "legacy_ims_conflict": legacy_conflict,
        "passport_baseband_check": passport_bb,
        "props": props,
        "catalog_match": match,
        "gates": gates,
        "github_repo": GITHUB_REPO_URL,
        "builtin_ai_skills": [SKILL_PATH_AGENTS, SKILL_PATH_CLAUDE],
        "ai_prompt_zh": build_ai_prompt(props, match, gates, lang="zh"),
        "ai_prompt_en": build_ai_prompt(props, match, gates, lang="en"),
    }
    audit["formatted_zh"] = format_readiness_audit(audit, lang="zh")
    audit["formatted_en"] = format_readiness_audit(audit, lang="en")
    return audit


def format_readiness_audit(audit: dict[str, Any], lang: str = "zh") -> str:
    props = audit.get("props", {})
    match = audit.get("catalog_match", {})
    gates = audit.get("gates", {})
    brand = props.get("ro.product.brand") or "Unknown"
    model = props.get("ro.product.model") or "Unknown"
    device = props.get("ro.product.device") or "unknown"
    plat = props.get("ro.board.platform") or "unknown"
    abi = props.get("ro.product.cpu.abi") or "unknown"
    sdk = props.get("ro.build.version.sdk") or "?"
    rel = props.get("ro.build.version.release") or "?"
    tags = props.get("ro.build.tags") or "?"
    bb = props.get("gsm.version.baseband") or "?"

    if not str(lang or "").lower().startswith("zh"):
        return (
            "=== Qcom VoLTE · Multi-Arch Device Identification & Read-Only 4-Gate Report ===\n"
            f"Device        : {brand} {model} (codename: {device})\n"
            f"Platform / ABI: {plat} / {abi} | Android {rel} (SDK {sdk}, {tags})\n"
            f"Baseband      : {bb} | SELinux: {audit.get('selinux')} | Shell UID: {audit.get('shell_uid')}\n"
            f"Catalog Match : {match.get('name_en')} [{match.get('family_id')}]\n"
            f"Route         : {match.get('route')}\n"
            f"Assessment    : {match.get('summary_en')}\n\n"
            "[4-Gate 100% Read-Only Readiness Check (Zero EFS / Flash Writes)]\n"
            f"  Gate 1 (ROM & Keys)   : {gates['gate1_rom']['detail_en']}\n"
            f"  Gate 2 (RIL & /dev/diag): {gates['gate2_ril_diag']['detail_en']}\n"
            f"  Gate 3 (Modem Engine) : {gates['gate3_modem_ims']['detail_en']}\n"
            f"  Gate 4 (Audio HAL)    : {gates['gate4_audio_hal']['detail_en']}\n\n"
            "[Self-Adapt Your Phone Safely with AI + GitHub Source-Available Project]\n"
            "  Why EFS writes are guarded: only one Passport wolverine (32-bit) and one Priv venice (64-bit) unit were verified;\n"
            "  other Passport editions and candidate phones are unverified. Samsung S5, Xiaomi Mi 4, OnePlus One,\n"
            "  Sony Z2/Z3, and LG G3 may store MMS or mobile-data APNs in `profile4`. Blind writes would break data.\n\n"
            f"  Step 1: Clone the source-available repository (PolyForm Noncommercial 1.0.0; commercial license available) on your computer:\n"
            f"          git clone {GITHUB_REPO_URL}\n"
            "  Step 2: Open the cloned folder in Claude Code, Cursor, Codex, Gemini CLI, or Antigravity.\n"
            f"          It automatically loads `{SKILL_PATH_AGENTS}` & `{SKILL_PATH_CLAUDE}`!\n"
            "  Step 3: Paste the ready-to-use AI prompt below to your AI coding assistant:\n"
            "  ------------------------------------------------------------------------\n"
            f"  {audit.get('ai_prompt_en')}\n"
            "  ------------------------------------------------------------------------\n"
        )

    return (
        "=== Qcom VoLTE · 多架构多机型识别与 100% 只读四门禁适配体检报告 ===\n"
        f"当前设备   : {brand} {model} (代号: {device})\n"
        f"平台与系统 : {plat} / {abi} | Android {rel} (SDK {sdk}, {tags})\n"
        f"基带与安全 : {bb} | SELinux: {audit.get('selinux')} | Shell UID: {audit.get('shell_uid')}\n"
        f"识别机系   : {match.get('name_zh')} [{match.get('family_id')}]\n"
        f"适配路由   : {match.get('route')}\n"
        f"结论说明   : {match.get('summary_zh')}\n\n"
        "【四门禁 100% 只读体检结果（零基带写入 / 不改动手机任何设置）】\n"
        f"  Gate 1 (ROM 与签名) : {gates['gate1_rom']['detail_zh']}\n"
        f"  Gate 2 (RIL 与诊断) : {gates['gate2_ril_diag']['detail_zh']}\n"
        f"  Gate 3 (基带引擎)   : {gates['gate3_modem_ims']['detail_zh']}\n"
        f"  Gate 4 (音频通路)   : {gates['gate4_audio_hal']['detail_zh']}\n\n"
        "【如何使用 AI + GitHub 源码可见项目（PolyForm Noncommercial 1.0.0 + 商业授权）自行对应适配本机型？】\n"
        "  为什么基带写入默认受限：仅一台 Passport wolverine（32位）与一台 Priv venice（64位）真机验证；\n"
        "  其他 Passport 版本和候选机型均未验证，不能假设它们共用同一 EFS 布局；\n"
        "  而三星 S5、小米 4、一加 1、索尼 Z2/Z3、LG G3 等机型的 `profile4` 往往存着上网或彩信 APN，盲写会破坏移动数据。\n\n"
        f"  第 1 步：在电脑上克隆源码可见项目仓库：\n"
        f"          git clone {GITHUB_REPO_URL}\n"
        "  第 2 步：用 Claude Code、Cursor、Codex、Gemini CLI 或 Antigravity 打开克隆下来的项目文件夹\n"
        f"          （项目已内置 `{SKILL_PATH_AGENTS}` 与 `{SKILL_PATH_CLAUDE}` 智能体适配技能，AI 会自动识别！）。\n"
        "  第 3 步：手机保持 USB 调试连接电脑，直接复制下方【AI 一键适配提示词】发给 AI 助手即可安全对应：\n"
        "  ------------------------------------------------------------------------\n"
        f"  {audit.get('ai_prompt_zh')}\n"
        "  ------------------------------------------------------------------------\n"
    )


def format_catalog_overview(lang: str = "zh") -> str:
    if not str(lang or "").lower().startswith("zh"):
        lines = [
            "=== Qcom VoLTE · Verified Devices (32-Bit & 64-Bit) & Qualcomm Porting Matrix ===",
            "",
            "[1] Verified Hardware Profiles (One unit each; other Passport editions read-only by default):",
            f"  * {CATALOG_FAMILIES[0]['name_en']}",
            f"    Codenames: {', '.join(CATALOG_FAMILIES[0]['codenames'])} | Models: SQW100-1/2/3/4 (incl. Silver Edition)",
            f"  * {CATALOG_FAMILIES[1]['name_en']}",
            f"    Codename: venice | Models: STV100-1/2/3/4 | {CATALOG_FAMILIES[1]['status_en']}",
            "",
            "[2] Built-In Identification + Read-Only 4-Gate Check + AI & GitHub Self-Adaptation:",
        ]
        for fam in CATALOG_FAMILIES[2:]:
            lines.append(f"  * {fam['name_en']} [{fam['family_id']}]")
            lines.append(f"    Codenames: {', '.join(fam['codenames'][:6])} | {fam['status_en']}")
        lines.extend(
            [
                "",
                "[3] Known Hardware Blockers Automatically Flagged:",
                "  * Xiaomi Mi 4W / Mi 3W (`pisces` — 3G-only WCDMA hardware, no LTE modem)",
                "  * Samsung SM-G900H (`k3gxx` Exynos) & locked AT&T/Verizon SM-G900A / SM-G900V",
                "  * Google Nexus 5 (`hammerhead` — stock modem lacks Hexagon `qipcall` IMS engine)",
                "",
                "[How to Self-Adapt Any Candidate Legacy Qualcomm Phone with AI + GitHub]",
                "  1. Connect your phone via USB and click [Run Read-Only 4-Gate Check on Connected Phone].",
                f"  2. Clone `{GITHUB_REPO_URL}` and open it in Claude Code / Cursor / Codex / Gemini CLI / Antigravity.",
                f"  3. The repo ships `{SKILL_PATH_AGENTS}` — paste the generated report & prompt to let AI",
                "     inspect `/pdp_profiles/*` read-only and create your model's safe `devices/<id>/profile.json`!",
            ]
        )
        return "\n".join(lines) + "\n"

    lines = [
        "=== Qcom VoLTE · 已验证双架构机型（32 位 + 64 位）与高通遗留平台只读体检 / AI 自助适配矩阵 ===",
        "",
        "【一、已验证机型 Profile（各一台实机验收；Passport 其他代号实验性只读）】",
        f"  * {CATALOG_FAMILIES[0]['name_zh']}",
        f"    覆盖代号：{', '.join(CATALOG_FAMILIES[0]['codenames'])} | 型号：SQW100-1 / 2 / 3 / 4（含银色版 Silver Edition）",
        f"  * {CATALOG_FAMILIES[1]['name_zh']}",
        f"    代号：venice | 型号：STV100-1 / 2 / 3 / 4 | {CATALOG_FAMILIES[1]['status_zh']}",
        "",
        "【二、内置识别 + 100% 只读四门禁体检 + AI 配合 GitHub 自行对应适配的机型】",
    ]
    for fam in CATALOG_FAMILIES[2:]:
        lines.append(f"  * {fam['name_zh']} [{fam['family_id']}]")
        lines.append(f"    代号：{', '.join(fam['codenames'][:6])} | {fam['status_zh']}")
    lines.extend(
        [
            "",
            "【三、自动拦截提示的硬件不兼容变体（避免白刷机）】",
            "  * 小米 4 联通/电信 3G 版 `MI 4W` / 小米 3 联通版 `pisces`（无 4G LTE 基带硬件）",
            "  * 三星 Galaxy S5 双四核猎户座版 `SM-G900H` (`k3gxx`) 与美版锁 BL 定制款 `SM-G900A` / `SM-G900V`",
            "  * Google Nexus 5 (`hammerhead` — 原厂基带裁剪了 Hexagon `qipcall` IMS 语音引擎)",
            "",
            "【四、其他高通遗留平台机型如何用 AI + GitHub 项目自行对应？】",
            "  1. 将手机开启 USB 调试连上电脑，点击下方【对当前连接手机执行 100% 只读四门禁体检】；",
            f"  2. 在电脑克隆源码可见仓库：`git clone {GITHUB_REPO_URL}`；",
            "  3. 用 Claude Code / Cursor / Codex / Gemini CLI / Antigravity 打开该仓库目录",
            f"     （仓库内置 `{SKILL_PATH_AGENTS}` 与 `{SKILL_PATH_CLAUDE}` 智能体适配技能）；",
            "  4. 点击【复制体检报告与 AI 提示词】粘贴给 AI，AI 会按四门禁安全只读解码本机 `/pdp_profiles/*`，",
            "     避开上网与彩信槽位、先备份原值，再为您生成该机型的专属 `devices/<id>/profile.json`！",
        ]
    )
    return "\n".join(lines) + "\n"


def run_unit_tests() -> int:
    assertions = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal assertions
        if not cond:
            raise AssertionError(f"device_readiness test failed: {msg}")
        assertions += 1

    # 1. Only the wolverine codename is verified; others remain read-only.
    for dev, mod in (
        ("wolverine", "Passport"),
        ("oslo", "Passport Silver Edition"),
        ("oslo", "SQW100-4"),
        ("wichita", "Passport"),
        ("keian", "Passport Porsche Design"),
        ("wseries", "BlackBerry Passport"),
        ("windermere", "Passport"),
    ):
        m = identify_device_props(
            {
                "ro.product.brand": "blackberry",
                "ro.product.model": mod,
                "ro.product.device": dev,
                "ro.board.platform": "msm8974",
                "ro.product.cpu.abi": "armeabi-v7a",
                "ro.build.version.sdk": "30",
                "ro.build.tags": "test-keys",
            }
        )
        expected = "VERIFIED_PASSPORT_READY" if dev == "wolverine" else "EXPERIMENTAL_UNVERIFIED_EDITION"
        check(m["route"] == expected, f"{dev}/{mod} expected {expected}")
        check(m["prebuilt_apk_compatible"] is True, f"{dev}/{mod} test-keys compatible")

    # 2. Candidate 32-bit Qualcomm models
    s5 = identify_device_props(
        {
            "ro.product.brand": "samsung",
            "ro.product.model": "SM-G900F",
            "ro.product.device": "klte",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "release-keys",
        }
    )
    check(s5["route"] == "CANDIDATE_MSM8974_PORTING" and s5["family_id"] == "samsung-galaxy-s5-klte", "Galaxy S5 klte")
    check(s5["prebuilt_apk_compatible"] is False, "release-keys flagged")

    mi4 = identify_device_props(
        {
            "ro.product.brand": "Xiaomi",
            "ro.product.model": "MI 4LTE",
            "ro.product.device": "cancro",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
        }
    )
    check(mi4["route"] == "CANDIDATE_MSM8974_PORTING" and mi4["family_id"] == "xiaomi-mi4-cancro", "Mi 4LTE cancro")

    opo = identify_device_props(
        {
            "ro.product.brand": "oneplus",
            "ro.product.model": "A0001",
            "ro.product.device": "bacon",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "29",
            "ro.build.tags": "test-keys",
        }
    )
    check(opo["route"] == "NEEDS_ANDROID11_ROM_FIRST" and opo["family_id"] == "oneplus-one-bacon", "OnePlus One SDK 29")

    # 3. Hardware blockers
    mi4w = identify_device_props(
        {
            "ro.product.brand": "Xiaomi",
            "ro.product.model": "MI 4W",
            "ro.product.device": "cancro",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
        }
    )
    check(mi4w["route"] == "UNSUPPORTED_HARDWARE_VARIANT", "MI 4W 3G blocker")

    g900h = identify_device_props(
        {
            "ro.product.brand": "samsung",
            "ro.product.model": "SM-G900H",
            "ro.product.device": "k3gxx",
            "ro.board.platform": "universal5422",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
        }
    )
    check(g900h["route"] == "UNSUPPORTED_NON_QUALCOMM", "SM-G900H Exynos blocker")

    n5 = identify_device_props(
        {
            "ro.product.brand": "google",
            "ro.product.model": "Nexus 5",
            "ro.product.device": "hammerhead",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
        }
    )
    check(n5["route"] == "MODEM_LACKS_IMS_ENGINE", "Nexus 5 hammerhead blocker")

    arm64 = identify_device_props(
        {
            "ro.product.brand": "oneplus",
            "ro.product.model": "ONEPLUS A3000",
            "ro.product.device": "oneplus3",
            "ro.board.platform": "msm8996",
            "ro.product.cpu.abi": "arm64-v8a",
            "ro.build.version.sdk": "30",
            "ro.build.tags": "test-keys",
        }
    )
    check(arm64["route"] == "UNSUPPORTED_64BIT_PLATFORM", "64-bit blocker")

    # 4. Overview & search & mock ADB read-only audit
    zh_ov = format_catalog_overview("zh")
    en_ov = format_catalog_overview("en")
    check(GITHUB_REPO_URL in zh_ov and SKILL_PATH_AGENTS in zh_ov, "ZH overview links GitHub & Skill")
    check(GITHUB_REPO_URL in en_ov and "Silver Edition" in en_ov, "EN overview mentions Silver Edition & GitHub")
    check(len(list_catalog_entries("oslo")) == 1, "Search oslo finds Passport family")
    check(len(list_catalog_entries("D6603")) == 1, "Search D6603 finds Xperia Z3")

    class _MockAdb:
        def shell(self, cmd: str, timeout: int = 15, check: bool = False) -> str:
            table = {
                "getprop ro.product.brand": "samsung",
                "getprop ro.product.manufacturer": "samsung",
                "getprop ro.product.model": "SM-G900F",
                "getprop ro.product.device": "klte",
                "getprop ro.board.platform": "msm8974",
                "getprop ro.product.cpu.abi": "armeabi-v7a",
                "getprop ro.build.version.sdk": "30",
                "getprop ro.build.version.release": "11",
                "getprop ro.build.display.id": "lineage_klte-userdebug 11 RQ3A test-keys",
                "getprop ro.build.tags": "test-keys",
                "getprop gsm.version.baseband": "G900FXXU1CQK3",
                "getprop gsm.sim.operator.numeric": "46001",
                "getprop gsm.network.type": "LTE",
                "id -u": "0",
                "getenforce": "Enforcing",
            }
            if cmd in table:
                return table[cmd]
            if "rild_ims0" in cmd:
                return "srw-rw---- 1 radio radio 0 /dev/socket/qmux_radio/rild_ims0"
            if "/dev/diag" in cmd:
                return "crw-rw---- 1 system qcom_diag 249, 0 /dev/diag"
            if "mixer_paths" in cmd:
                return "/vendor/etc/mixer_paths.xml"
            if "qp_ims_reg_config" in cmd:
                return "/firmware/image/modem.b18"
            return ""

    mock_audit = run_readonly_readiness_audit(_MockAdb())
    check(mock_audit["readonly_zero_writes"] is True, "Read-only flag true")
    check(mock_audit["gates"]["gate1_rom"]["status"] == "PASS", "Mock Gate 1 PASS")
    check(mock_audit["gates"]["gate2_ril_diag"]["status"] == "PASS", "Mock Gate 2 PASS")
    check(mock_audit["gates"]["gate3_modem_ims"]["status"] == "PASS", "Mock Gate 3 PASS")
    check(mock_audit["gates"]["gate4_audio_hal"]["status"] == "PASS", "Mock Gate 4 PASS")
    check(GITHUB_REPO_URL in mock_audit["formatted_zh"], "Formatted ZH report has GitHub URL")
    check(SKILL_PATH_AGENTS in mock_audit["ai_prompt_en"], "AI prompt EN cites skill path")

    # 5. Legacy vendor IMS daemon & Passport baseband pre-flight helpers
    check(extract_firmware_build_id("flavor:none\nbuild_id:AAB982\n") == "AAB982", "extract AAB982")
    check(
        extract_firmware_build_id(
            "build_id:AAB982\nMP_QC_Release:MPSS.DI.4.0.1-00158\nRadioVariant:qc8974-4.0build_id:AAB982\n"
        )
        == "AAB982",
        "extract AAB982 from vfat dual-path cat",
    )
    check(extract_firmware_build_id("build_id:AAA596") == "AAA596", "extract AAA596")
    check(extract_firmware_build_id("") == "", "extract empty")

    no_conflict = assess_legacy_ims_daemon_conflict({"imsqmidaemon": "stopped"}, {"sys.ims.QMI_DAEMON_STATUS": "0"})
    check(no_conflict["conflicting"] is False, "stopped daemon is non-conflicting")
    yes_conflict = assess_legacy_ims_daemon_conflict({"imsqmidaemon": "running"}, {})
    check(yes_conflict["conflicting"] is True and "imsqmidaemon=running" in yes_conflict["active_services"], "running imsqmidaemon flagged")
    prop_conflict = assess_legacy_ims_daemon_conflict({}, {"sys.ims.QMI_DAEMON_STATUS": "1"})
    check(prop_conflict["conflicting"] is True, "sys.ims.QMI_DAEMON_STATUS=1 flagged")

    bb_live_ok = assess_passport_baseband(".DI.4.0.1-00158-M8974AAAAANAZM-1", "AAB982")
    check(bb_live_ok["compatible"] is True and bb_live_ok["reason"] == "OK", "Live wolverine .DI.4.0.1 compatible")
    bb_ok = assess_passport_baseband("MPSS.DI.4.0.1-00158-M8974AAAAANAZM-1", "AAB982")
    check(bb_ok["compatible"] is True, "AAB982 MPSS.DI.4.0.1 compatible")
    bb_unroot = assess_passport_baseband(".DI.4.0.1-00158-M8974AAAAANAZM-1", "", require_firmware_id=False)
    check(
        bb_unroot["compatible"] is True and bb_unroot.get("firmware_unverified_needs_root") is True,
        "Unrooted read-only check accepts .DI.4.0.1 prop pending root AAB982 check",
    )
    bb_aaa = assess_passport_baseband(".DI.4.0.1-00158-M8974AAAAANAZM-1", "AAA596")
    check(bb_aaa["compatible"] is False and bb_aaa["reason"] == "LEGACY_AAA_FIRMWARE", "AAA596 blocked")
    bb_bb10 = assess_passport_baseband("MPSS.DI.2.0.1.c1.16-00018-M8974AAAAANPZM-1", "", require_firmware_id=False)
    check(bb_bb10["compatible"] is False and bb_bb10["reason"] == "INCOMPATIBLE_BASEBAND", "BB10 DI.2.0.1 blocked even unrooted")
    bb_empty = assess_passport_baseband("", "", require_firmware_id=False)
    check(bb_empty["compatible"] is False and bb_empty["reason"] == "EMPTY_BASEBAND_PROP", "Empty baseband blocked even unrooted")
    bb_missing_fw = assess_passport_baseband(".DI.4.0.1-00158-M8974AAAAANAZM-1", "")
    check(bb_missing_fw["compatible"] is False, "Missing firmware build_id blocked when root required")
    bb_partial = assess_passport_baseband(".DI.4.0.1-AAAAANPZM", "AAB982")
    check(bb_partial["compatible"] is False, "Partial or conflicting baseband tokens blocked")

    class _MockPassportAdb:
        def __init__(self, *, uid: str = "0", fw: str = "build_id:AAB982", daemon: str = "",
                     radio_down: bool = False, airplane: str = "0") -> None:
            self.uid = uid
            self.fw = fw
            self.daemon = daemon
            self.radio_down = radio_down
            self.airplane = airplane

        def shell(self, cmd: str, timeout: int = 15, check: bool = False) -> str:
            table = {
                "getprop ro.product.brand": "blackberry",
                "getprop ro.product.manufacturer": "BlackBerry",
                "getprop ro.product.model": "Passport",
                "getprop ro.product.device": "wolverine",
                "getprop ro.board.platform": "msm8974",
                "getprop ro.product.cpu.abi": "armeabi-v7a",
                "getprop ro.build.version.sdk": "30",
                "getprop ro.build.version.release": "11",
                "getprop ro.build.display.id": "lineage_wseries-userdebug 11 RQ3A test-keys",
                "getprop ro.build.tags": "test-keys",
                "getprop gsm.version.baseband": "" if self.radio_down else ".DI.4.0.1-00158-M8974AAAAANAZM-1",
                "getprop gsm.sim.state": "LOADED",
                "settings get global airplane_mode_on": self.airplane,
                "dumpsys -t 5 telephony.registry": "mServiceState={mVoiceRegState=1(OUT_OF_SERVICE), mDataRegState=1(OUT_OF_SERVICE)}",
                "getprop init.svc.imsqmidaemon": self.daemon,
                "id -u": self.uid,
                "getenforce": "Permissive" if self.daemon else "Enforcing",
            }
            if cmd in table:
                return table[cmd]
            if "CONTENTS.TXT" in cmd:
                return self.fw if self.uid == "0" else ""
            if "rild_ims0" in cmd:
                return "srw-rw---- 1 radio radio 0 /dev/socket/qmux_radio/rild_ims0" if self.uid == "0" else ""
            if "/dev/diag" in cmd:
                return "crw-rw---- 1 system qcom_diag 249, 0 /dev/diag" if self.uid == "0" else ""
            if "mixer_paths" in cmd:
                return "/vendor/etc/mixer_paths.xml"
            if "qp_ims_reg_config" in cmd:
                return "/firmware/image/modem.b18" if self.uid == "0" else ""
            return ""

    good_root_pp = run_readonly_readiness_audit(_MockPassportAdb(uid="0", fw="build_id:AAB982"))
    check(good_root_pp["catalog_match"]["route"] == "VERIFIED_PASSPORT_READY", "Healthy rooted wolverine ready")
    check(good_root_pp["gates"]["gate3_modem_ims"]["status"] == "PASS", "Healthy rooted wolverine Gate 3 PASS")

    good_unroot_pp = run_readonly_readiness_audit(_MockPassportAdb(uid="2000", fw="build_id:AAB982"))
    check(good_unroot_pp["catalog_match"]["route"] == "VERIFIED_PASSPORT_READY", "Healthy unrooted wolverine not falsely blocked")
    check(good_unroot_pp["gates"]["gate3_modem_ims"]["status"] == "NEEDS_ROOT_VISIBILITY", "Unrooted wolverine Gate 3 requests root visibility")

    missing_fw_root_pp = run_readonly_readiness_audit(_MockPassportAdb(uid="0", fw=""))
    check(missing_fw_root_pp["catalog_match"]["route"] == "NEEDS_ROM_OR_BASEBAND_UPGRADE", "Rooted wolverine without AAB982 blocked")
    check(missing_fw_root_pp["gates"]["gate3_modem_ims"]["status"] == "FAIL_INCOMPATIBLE_BASEBAND", "Rooted missing AAB982 Gate 3 fails")

    bad_pp_audit = run_readonly_readiness_audit(_MockPassportAdb(uid="0", fw="build_id:AAA596", daemon="running"))
    check(bad_pp_audit["catalog_match"]["route"] == "NEEDS_ROM_OR_BASEBAND_UPGRADE", "Conflicted Passport route downgraded")
    check(bad_pp_audit["gates"]["gate2_ril_diag"]["status"] == "FAIL_LEGACY_IMS_DAEMON_CONFLICT", "Gate 2 catches imsqmidaemon")
    check(bad_pp_audit["gates"]["gate3_modem_ims"]["status"] == "FAIL_INCOMPATIBLE_BASEBAND", "Gate 3 catches AAA596")
    radio_down = run_readonly_readiness_audit(_MockPassportAdb(radio_down=True))
    check(radio_down["catalog_match"]["route"] == "PASSPORT_RADIO_STARTUP_UNAVAILABLE", "Loaded SIM with no service routes to radio diagnosis")
    check(radio_down["passport_baseband_check"]["compatible"] is False, "Radio diagnosis preserves baseband write guard")
    airplane = run_readonly_readiness_audit(_MockPassportAdb(radio_down=True, airplane="1"))
    check(airplane["catalog_match"]["route"] != "PASSPORT_RADIO_STARTUP_UNAVAILABLE", "Airplane mode excluded from radio diagnosis")
    legacy_radio = run_readonly_readiness_audit(_MockPassportAdb(radio_down=True, fw="build_id:AAA596"))
    check(legacy_radio["catalog_match"]["route"] == "NEEDS_ROM_OR_BASEBAND_UPGRADE", "Known incompatible modem remains blocked")

    # 6. Android 12 (SDK 31/32) support & ROM-bundled IMS detection
    for sdk12 in ("31", "32"):
        m12 = identify_device_props({
            "ro.product.brand": "BlackBerry",
            "ro.product.model": "Passport",
            "ro.product.device": "wolverine",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": sdk12,
            "ro.build.tags": "test-keys",
        })
        check(m12["route"] == "VERIFIED_PASSPORT_READY" and "Android 12" in m12["name_en"], f"wolverine SDK {sdk12} ready")
        o12 = identify_device_props({
            "ro.product.brand": "BlackBerry",
            "ro.product.model": "Passport Silver Edition",
            "ro.product.device": "oslo",
            "ro.board.platform": "msm8974",
            "ro.product.cpu.abi": "armeabi-v7a",
            "ro.build.version.sdk": sdk12,
            "ro.build.tags": "test-keys",
        })
        check(o12["route"] == "EXPERIMENTAL_UNVERIFIED_EDITION", f"oslo SDK {sdk12} stays experimental")
    m33 = identify_device_props({
        "ro.product.brand": "BlackBerry",
        "ro.product.model": "Passport",
        "ro.product.device": "wolverine",
        "ro.board.platform": "msm8974",
        "ro.product.cpu.abi": "armeabi-v7a",
        "ro.build.version.sdk": "33",
        "ro.build.tags": "test-keys",
    })
    check(m33["route"] == "NEEDS_ANDROID11_ROM_FIRST", "SDK 33 rejected cleanly")

    class _MockPassportA12BundledAdb(_MockPassportAdb):
        def shell(self, cmd: str, timeout: int = 15, check: bool = False) -> str:
            if cmd == "getprop ro.build.version.sdk":
                return "32"
            if cmd == "getprop ro.build.version.release":
                return "12"
            if "pm path com.passport.volte" in cmd:
                return "package:/system/system_ext/priv-app/Volte/Volte.apk"
            return super().shell(cmd, timeout=timeout, check=check)

    a12_audit = run_readonly_readiness_audit(_MockPassportA12BundledAdb(uid="2000"))
    check(a12_audit["catalog_match"]["route"] == "VERIFIED_PASSPORT_READY", "Android 12 wolverine audit ready")
    check(a12_audit["gates"]["gate1_rom"]["status"] == "PASS", "Android 12 SDK 32 passes Gate 1")
    check(a12_audit["rom_bundled_ims_packages"] == ["com.passport.volte"], "Active ROM-bundled com.passport.volte detected")
    check("com.passport.volte" in a12_audit["gates"]["gate1_rom"]["detail_zh"], "Gate 1 ZH notes ROM-bundled IMS")

    class _MockPassportA12DisabledBundledAdb(_MockPassportA12BundledAdb):
        def shell(self, cmd: str, timeout: int = 15, check: bool = False) -> str:
            if "pm list packages -d" in cmd:
                return "package:com.passport.volte\n"
            return super().shell(cmd, timeout=timeout, check=check)

    a12_dis_audit = run_readonly_readiness_audit(_MockPassportA12DisabledBundledAdb(uid="2000"))
    check(a12_dis_audit["rom_bundled_ims_packages"] == [], "Disabled ROM-bundled IMS not reported as active")
    check(a12_dis_audit["rom_bundled_ims_disabled_packages"] == ["com.passport.volte"], "Disabled ROM-bundled IMS tracked")

    # 7. BlackBerry Priv (venice / MSM8992 / ARM64) verified profile & baseband checks
    priv30 = identify_device_props({
        "ro.product.brand": "blackberry",
        "ro.product.model": "Priv",
        "ro.product.device": "venice",
        "ro.board.platform": "msm8992",
        "ro.product.cpu.abi": "arm64-v8a",
        "ro.build.version.sdk": "30",
        "ro.build.tags": "test-keys",
    })
    check(priv30["route"] == "VERIFIED_PRIV_READY" and priv30["family_id"] == "blackberry-priv-venice", "Priv venice SDK 30 ready")
    check(priv30["prebuilt_apk_compatible"] is True, "Priv test-keys compatible")
    priv31 = identify_device_props({
        "ro.product.brand": "blackberry",
        "ro.product.model": "STV100-1",
        "ro.product.device": "venice",
        "ro.board.platform": "msm8992",
        "ro.product.cpu.abi": "arm64-v8a",
        "ro.build.version.sdk": "31",
        "ro.build.tags": "test-keys",
    })
    check(priv31["route"] == "NEEDS_ANDROID11_ROM_FIRST", "Priv SDK 31 stays unverified / requires Android 11")
    check(assess_priv_baseband("MPSS.BO.2.6.c1-00018-M8994FAAAANAZM-1", "AAQ289")["compatible"] is True, "Priv AAQ289 BO.2.6 compatible")
    check(assess_priv_baseband("6.2.c2-00007-M8994FAAAANAZM-1.73672.1.97850.1", "AAQ289")["compatible"] is True, "Priv live clipped runtime baseband AAQ289 compatible")
    check(assess_priv_baseband("6.2.c2-00007-M8994FAAAANAZM-1.73672.1.97850.1", "", require_firmware_id=False)["compatible"] is True, "Priv unrooted live clipped baseband compatible pending root check")
    check(assess_priv_baseband("MPSS.BO.2.6.c1-00018-M8994FAAAANAZM-1", "", require_firmware_id=False)["compatible"] is True, "Priv unrooted BO.2.6 compatible pending root check")
    check(assess_priv_baseband("MPSS.DI.4.0.1-M8974AAAAANAZM-1", "AAQ289")["compatible"] is False, "Priv rejects non-BO.2.6 baseband")
    check(assess_priv_baseband("MPSS.BO.2.6.c1-00018-M8994FAAAANAZM-1", "AAA111")["compatible"] is False, "Priv rejects non-AAQ289 build_id")
    check(
        assess_priv_baseband("6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1", "AAA111", allow_experimental_firmware_id=True)["compatible"] is False,
        "Priv unaudited build_id AAA111 stays hard-blocked even with experimental flag",
    )
    for exp_fw, exp_bb in (
        ("AAV985", "6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1"),
        ("AAW068", "6.2.c2-00007-M8994FAAAANAZM-1.88616.1.97840.1"),
        ("AAQ280", "6.2.c2-00007-M8994FAAAANAZM-1.88616.1.97840.1"),
        ("AAQ281", "6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1"),
    ):
        blk = assess_priv_baseband(exp_bb, exp_fw)
        check(
            blk["compatible"] is False
            and blk["experimental_priv_firmware"] is True
            and blk["reason"] == "experimental_priv_firmware_id",
            f"Priv offline-audited {exp_fw} blocked by default as experimental",
        )
        opt = assess_priv_baseband(exp_bb, exp_fw, allow_experimental_firmware_id=True)
        check(
            opt["compatible"] is True
            and opt["experimental_priv_firmware"] is True
            and opt["reason"] == "experimental_offline_audited_priv_firmware",
            f"Priv offline-audited {exp_fw} allowed only with explicit experimental opt-in",
        )
        check(
            assess_priv_baseband("MPSS.DI.4.0.1-M8974AAAAANAZM-1", exp_fw, allow_experimental_firmware_id=True)["compatible"] is False,
            f"Priv {exp_fw} with wrong baseband family stays blocked even with experimental opt-in",
        )

    class _MockPrivAdb:
        def __init__(self, *, uid: str = "0", fw: str = "build_id:AAQ289", bb: str = "6.2.c2-00007-M8994FAAAANAZM-1.73672.1.97850.1") -> None:
            self.uid = uid
            self.fw = fw
            self.bb = bb

        def shell(self, cmd: str, timeout: int = 15, check: bool = False) -> str:
            table = {
                "getprop ro.product.brand": "blackberry",
                "getprop ro.product.manufacturer": "BlackBerry",
                "getprop ro.product.model": "Priv",
                "getprop ro.product.device": "venice",
                "getprop ro.board.platform": "msm8992",
                "getprop ro.product.cpu.abi": "arm64-v8a",
                "getprop ro.build.version.sdk": "30",
                "getprop ro.build.version.release": "11",
                "getprop ro.build.display.id": "lineage_venice-userdebug 11 RQ3A test-keys",
                "getprop ro.build.tags": "test-keys",
                "getprop gsm.version.baseband": self.bb,
                "getprop gsm.sim.state": "LOADED",
                "getprop gsm.sim.operator.numeric": "46001",
                "getprop gsm.network.type": "LTE",
                "getprop init.svc.imsqmidaemon": "running",
                "getprop sys.ims.QMI_DAEMON_STATUS": "1",
                "id -u": self.uid,
                "getenforce": "Permissive",
            }
            if cmd in table:
                return table[cmd]
            if "CONTENTS.TXT" in cmd:
                return self.fw if self.uid == "0" else ""
            if "rild_ims0" in cmd:
                return "srw-rw---- 1 radio radio 0 /dev/socket/qmux_radio/rild_ims0" if self.uid == "0" else ""
            if "/dev/diag" in cmd:
                return "crw-rw---- 1 system qcom_diag 249, 0 /dev/diag" if self.uid == "0" else ""
            if "mixer_paths" in cmd:
                return "/vendor/etc/mixer_paths.xml"
            return ""

    priv_root_ok = run_readonly_readiness_audit(_MockPrivAdb(uid="0"))
    check(priv_root_ok["catalog_match"]["route"] == "VERIFIED_PRIV_READY", "Healthy rooted Priv ready")
    check(priv_root_ok["legacy_ims_conflict"]["conflicting"] is False, "Stock Priv imsqmidaemon not flagged as legacy conflict")
    check(priv_root_ok["gates"]["gate1_rom"]["status"] == "PASS", "Priv Gate 1 PASS")
    check(priv_root_ok["gates"]["gate2_ril_diag"]["status"] == "PASS", "Priv Gate 2 PASS")
    check(priv_root_ok["gates"]["gate3_modem_ims"]["status"] == "PASS", "Priv Gate 3 PASS")
    check(priv_root_ok["gates"]["gate4_audio_hal"]["status"] == "PASS", "Priv Gate 4 PASS")
    priv_unroot_ok = run_readonly_readiness_audit(_MockPrivAdb(uid="2000"))
    check(priv_unroot_ok["catalog_match"]["route"] == "VERIFIED_PRIV_READY", "Unrooted Priv with live clipped baseband stays ready")
    check(priv_unroot_ok["passport_baseband_check"]["compatible"] is True, "Unrooted Priv clipped baseband compatible pending root")
    priv_bad_fw = run_readonly_readiness_audit(_MockPrivAdb(uid="0", fw="build_id:AAA111"))
    check(priv_bad_fw["catalog_match"]["route"] == "NEEDS_ROM_OR_BASEBAND_UPGRADE", "Priv incompatible firmware blocked")
    priv_exp_fw = run_readonly_readiness_audit(
        _MockPrivAdb(uid="0", fw="build_id:AAV985", bb="6.2.c2-00011-M8994FAAAANAZM-1.96809.1.98116.1")
    )
    check(
        priv_exp_fw["catalog_match"]["route"] == "EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED",
        "Priv offline-audited AAV985 routes to experimental offline-audited guidance",
    )
    check(
        priv_exp_fw["gates"]["gate3_modem_ims"]["status"] == "WARN_EXPERIMENTAL_PRIV_BASEBAND",
        "Priv AAV985 Gate 3 reports WARN_EXPERIMENTAL_PRIV_BASEBAND",
    )
    check(
        priv_exp_fw["passport_baseband_check"]["compatible"] is False,
        "Priv AAV985 stays fail-closed by default in readiness check",
    )
    check(len(list_catalog_entries("venice")) == 1, "Search venice finds Priv family")

    return assertions
