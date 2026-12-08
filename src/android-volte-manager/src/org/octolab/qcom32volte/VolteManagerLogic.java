package org.octolab.qcom32volte;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure, host-unit-testable core logic for the Qcom32 VoLTE Companion Manager App.
 * Separates generic 32-bit Qualcomm IMS/QMI telemetry & 4-Gate read-only porting checks
 * from per-device EFS profile guards. One wolverine unit was verified; other editions are experimental.
 */
public final class VolteManagerLogic {
    public static final String PROFILE_WOLVERINE_ID = "blackberry-passport-wolverine";
    public static final String PROFILE_VENICE_ID = "blackberry-priv-venice";
    public static final String EXPECTED_DEVICE = "wolverine";
    public static final String EXPECTED_MODEL = "Passport";
    public static final String VENICE_DEVICE = "venice";
    public static final int EXPECTED_SDK = 30;
    public static final int MIN_SUPPORTED_SDK = 30;
    public static final int MAX_SUPPORTED_SDK = 32;
    public static final String IMS_PKG = "org.octolab.qcom32ims";
    public static final String LEGACY_IMS_PKG = "org.passport.volteims";
    public static final String ROM_BUNDLED_IMS_PKG = "com.passport.volte";
    public static final String ROM_IMS_SUPERVISOR_DISABLE_FLAG = "/data/local/tmp/volte-dual-v6.disabled";
    public static final String ROM_IMS_SUPERVISOR_MARKER = "# Managed by Qcom32 VoLTE replace-rom-bundled-ims";
    public static final String ROM_IMS_SUPERVISOR_SERVICE = "vendor.passport_ims_v165_supervisor";
    public static final String STATUS_AUTHORITY = "org.octolab.qcom32ims.status";
    public static final String ROM_BUNDLED_STATUS_AUTHORITY = "com.passport.volte.status";
    public static final String STATUS_METHOD = "get_status";
    public static final String TARGET_IMS_VERSION = "2.16-qcom32-volte";
    public static final String TARGET_IMS_SHORT = "v2.16";
    public static final String EXPERIMENTAL_CONFIRMATION = "I UNDERSTAND UNVERIFIED BASEBAND WRITE";
    public static final String GITHUB_REPO_URL = "https://github.com/Octo-o-o-o/qcom-volte";

    private static final String[] PASSPORT_WSERIES_DEVICES = new String[]{
            "wolverine", "oslo", "wichita", "keian", "wseries", "windermere"
    };
    private static final String[] PASSPORT_MODEL_TOKENS = new String[]{
            "passport", "sqw100", "oslo", "wichita", "keian", "windermere"
    };
    private static final String[] PRIV_MODEL_TOKENS = new String[]{
            "priv", "stv100", "venice"
    };

    private static final Pattern PII_DIGITS = Pattern.compile("\\b\\d{11,20}\\b");

    private VolteManagerLogic() {}

    public static final class StatusSnapshot {
        public final String matchedProfileId;
        public final boolean isVerifiedEfsProfile;
        public final boolean suAvailable;
        public final boolean telemetryAvailable;
        public final boolean imsServicePresent;
        public final String imsPackageName;
        public final boolean romBundledIms;
        public final String imsServiceVersion;
        public final boolean rilConnected;
        public final boolean qmiRegistered;
        public final boolean frameworkRegistered;
        public final boolean volteHealthy;
        public final boolean radioUnavailable;
        public final String carrierSummary;
        public final String headlineZh;
        public final String headlineEn;
        public final String headlineKey;
        public final String[] headlineArgs;

        public StatusSnapshot(
                String matchedProfileId,
                boolean isVerifiedEfsProfile,
                boolean suAvailable,
                boolean telemetryAvailable,
                boolean imsServicePresent,
                String imsServiceVersion,
                boolean rilConnected,
                boolean qmiRegistered,
                boolean frameworkRegistered,
                String carrierSummary) {
            this(
                    matchedProfileId,
                    isVerifiedEfsProfile,
                    suAvailable,
                    telemetryAvailable,
                    imsServicePresent,
                    imsServiceVersion,
                    rilConnected,
                    qmiRegistered,
                    frameworkRegistered,
                    carrierSummary,
                    false);
        }

        public StatusSnapshot(
                String matchedProfileId,
                boolean isVerifiedEfsProfile,
                boolean suAvailable,
                boolean telemetryAvailable,
                boolean imsServicePresent,
                String imsServiceVersion,
                boolean rilConnected,
                boolean qmiRegistered,
                boolean frameworkRegistered,
                String carrierSummary,
                boolean radioUnavailable) {
            this(
                    matchedProfileId,
                    isVerifiedEfsProfile,
                    suAvailable,
                    telemetryAvailable,
                    imsServicePresent,
                    imsServicePresent ? IMS_PKG : "",
                    false,
                    imsServiceVersion,
                    rilConnected,
                    qmiRegistered,
                    frameworkRegistered,
                    carrierSummary,
                    radioUnavailable);
        }

        public StatusSnapshot(
                String matchedProfileId,
                boolean isVerifiedEfsProfile,
                boolean suAvailable,
                boolean telemetryAvailable,
                boolean imsServicePresent,
                String imsPackageName,
                boolean romBundledIms,
                String imsServiceVersion,
                boolean rilConnected,
                boolean qmiRegistered,
                boolean frameworkRegistered,
                String carrierSummary,
                boolean radioUnavailable) {
            this.matchedProfileId = matchedProfileId != null ? matchedProfileId : "generic-qcom32-readonly";
            this.isVerifiedEfsProfile = isVerifiedEfsProfile;
            this.suAvailable = suAvailable;
            this.telemetryAvailable = telemetryAvailable;
            this.imsServicePresent = imsServicePresent;
            this.imsPackageName = imsPackageName != null ? imsPackageName : "";
            this.romBundledIms = romBundledIms;
            this.imsServiceVersion = imsServiceVersion != null ? imsServiceVersion : "—";
            this.rilConnected = rilConnected;
            this.qmiRegistered = qmiRegistered;
            this.frameworkRegistered = frameworkRegistered;
            this.volteHealthy = imsServicePresent
                    && rilConnected
                    && qmiRegistered
                    && frameworkRegistered;
            this.radioUnavailable = !this.volteHealthy && radioUnavailable;
            this.carrierSummary = carrierSummary != null ? carrierSummary : "UNKNOWN";

            String shortVer = formatShortImsVersion(this.imsServiceVersion);
            String verTag = shortVer.isEmpty() ? "" : (" v" + shortVer);
            if (this.volteHealthy && this.romBundledIms) {
                this.headlineKey = "headline_rom_bundled_healthy";
                this.headlineArgs = new String[]{this.imsPackageName, verTag};
                this.headlineZh = "VoLTE 已就绪 · 系统已内置 " + this.imsPackageName + verTag + "（可直接使用，也可不动基带平滑升级官方新版）";
                this.headlineEn = "VoLTE ready · ROM built-in " + this.imsPackageName + verTag + " active (ready to use, or switch smoothly to official APK)";
            } else if (this.volteHealthy) {
                this.headlineKey = "headline_healthy";
                this.headlineArgs = new String[]{verTag};
                this.headlineZh = "VoLTE 已就绪" + verTag + "（可直接拔线，用系统拨号器实测通话与 4G 信号）";
                this.headlineEn = "VoLTE ready" + verTag + " (unplug USB and verify with a native Dialer call + LTE)";
            } else if (this.radioUnavailable && imsServicePresent) {
                this.headlineKey = "headline_radio_unavailable";
                this.headlineArgs = new String[0];
                this.headlineZh = "手机当前无信号 / 未读到 SIM 卡 — 可点下方清理恢复再核查 ROM 与基带（不保证恢复原值或信号）";
                this.headlineEn = "No cellular signal / SIM unavailable — Run cleanup below and verify ROM & baseband (original bytes/signal not guaranteed)";
            } else if (this.romBundledIms) {
                this.headlineKey = "headline_rom_bundled_need_modem";
                this.headlineArgs = new String[]{this.imsPackageName, verTag};
                this.headlineZh = "系统已内置 VoLTE 组件（" + this.imsPackageName + verTag + "），只差开启手机基带 VoLTE · 点下方即可选择启用或升级官方新版";
                this.headlineEn = "ROM already includes VoLTE (" + this.imsPackageName + verTag + "), modem VoLTE not enabled yet — tap below to enable or switch to official";
            } else if (!isVerifiedEfsProfile) {
                this.headlineKey = "headline_readonly";
                this.headlineArgs = new String[0];
                this.headlineZh = "当前机型处于只读保护模式（点下方「机型检测与适配指引」查看详情或用 AI 自助适配）";
                this.headlineEn = "Read-only protection mode for this model (tap 'Device Check & Porting Guide' below)";
            } else if (imsServicePresent && telemetryAvailable) {
                this.headlineKey = "headline_waiting_reg";
                this.headlineArgs = new String[]{verTag};
                this.headlineZh = "VoLTE 服务已运行" + verTag + "，等待运营商 4G/VoLTE 注册（请确认 4G 信号与卡已开通 VoLTE）";
                this.headlineEn = "VoLTE service running" + verTag + ", waiting for 4G LTE / carrier VoLTE registration";
            } else if (imsServicePresent && !suAvailable) {
                this.headlineKey = "headline_installed_nosu";
                this.headlineArgs = new String[]{verTag};
                this.headlineZh = "VoLTE 服务已安装" + verTag + "（无本机 Root，可直接拨号实测或连电脑查看详细状态）";
                this.headlineEn = "VoLTE service installed" + verTag + " (no local su; test a call directly or check via PC)";
            } else if (!suAvailable) {
                this.headlineKey = "headline_no_su";
                this.headlineArgs = new String[0];
                this.headlineZh = "未检测到本机 Root：请用数据线连接电脑，打开 Qcom VoLTE 桌面工具一键开启";
                this.headlineEn = "No local su: connect USB and use the Qcom VoLTE desktop tool (ADB Root)";
            } else {
                this.headlineKey = "headline_not_active";
                this.headlineArgs = new String[0];
                this.headlineZh = "VoLTE 尚未开启：点击下方「一键开启 VoLTE」或重启后刷新状态";
                this.headlineEn = "VoLTE not active yet: tap 'Enable VoLTE' below or reboot and refresh";
            }
        }
    }

    public static final class DeviceCatalogMatch {
        public final String route;
        public final String familyId;
        public final String displayNameZh;
        public final String displayNameEn;
        public final String detailZh;
        public final String detailEn;
        public final boolean prebuiltApkCompatible;
        public final String displayNameKey;
        public final String[] displayNameArgs;
        public final String detailKey;
        public final String[] detailArgs;

        public DeviceCatalogMatch(
                String route,
                String familyId,
                String displayNameZh,
                String displayNameEn,
                String detailZh,
                String detailEn,
                boolean prebuiltApkCompatible) {
            this(
                    route,
                    familyId,
                    displayNameZh,
                    displayNameEn,
                    detailZh,
                    detailEn,
                    prebuiltApkCompatible,
                    "",
                    new String[0],
                    "",
                    new String[0]);
        }

        public DeviceCatalogMatch(
                String route,
                String familyId,
                String displayNameZh,
                String displayNameEn,
                String detailZh,
                String detailEn,
                boolean prebuiltApkCompatible,
                String displayNameKey,
                String[] displayNameArgs,
                String detailKey,
                String[] detailArgs) {
            this.route = route;
            this.familyId = familyId;
            this.displayNameZh = displayNameZh;
            this.displayNameEn = displayNameEn;
            this.detailZh = detailZh;
            this.detailEn = detailEn;
            this.prebuiltApkCompatible = prebuiltApkCompatible;
            this.displayNameKey = displayNameKey != null ? displayNameKey : "";
            this.displayNameArgs = displayNameArgs != null ? displayNameArgs : new String[0];
            this.detailKey = detailKey != null ? detailKey : "";
            this.detailArgs = detailArgs != null ? detailArgs : new String[0];
        }
    }

    public static boolean isPassportWseriesCodename(String device) {
        String dev = device == null ? "" : device.trim().toLowerCase(Locale.ROOT);
        for (String cand : PASSPORT_WSERIES_DEVICES) {
            if (cand.equals(dev)) {
                return true;
            }
        }
        return false;
    }

    private static boolean matchesPassportModelToken(String model) {
        String mod = model == null ? "" : model.trim().toLowerCase(Locale.ROOT);
        for (String tok : PASSPORT_MODEL_TOKENS) {
            if (mod.contains(tok)) {
                return true;
            }
        }
        return false;
    }

    public static boolean isSupportedAndroidSdk(int sdkInt) {
        return sdkInt >= MIN_SUPPORTED_SDK && sdkInt <= MAX_SUPPORTED_SDK;
    }

    private static boolean matchesPrivModelToken(String model) {
        String mod = model == null ? "" : model.trim().toLowerCase(Locale.ROOT);
        for (String tok : PRIV_MODEL_TOKENS) {
            if (mod.contains(tok)) {
                return true;
            }
        }
        return false;
    }

    public static boolean isPrivVeniceIdentity(String model, String device, int sdkInt) {
        return sdkInt == EXPECTED_SDK
                && VENICE_DEVICE.equalsIgnoreCase(device == null ? "" : device.trim())
                && matchesPrivModelToken(model);
    }

    public static String matchVerifiedDeviceProfile(String model, String device, int sdkInt) {
        if (isSupportedAndroidSdk(sdkInt) && EXPECTED_DEVICE.equalsIgnoreCase(device == null ? "" : device.trim()) && matchesPassportModelToken(model)) {
            return PROFILE_WOLVERINE_ID;
        }
        if (isPrivVeniceIdentity(model, device, sdkInt)) {
            return PROFILE_VENICE_ID;
        }
        return null;
    }

    public static boolean verifyPassportIdentity(String model, String device, int sdkInt) {
        return PROFILE_WOLVERINE_ID.equals(matchVerifiedDeviceProfile(model, device, sdkInt));
    }

    public static boolean isPassportFamilyIdentity(String model, String device, int sdkInt) {
        return isSupportedAndroidSdk(sdkInt) && isPassportWseriesCodename(device) && matchesPassportModelToken(model);
    }

    public static boolean isExperimentalPassportEdition(String model, String device, int sdkInt) {
        return isPassportFamilyIdentity(model, device, sdkInt) && !verifyPassportIdentity(model, device, sdkInt);
    }

    public static boolean isRootOperationAllowed(String mode, String model, String device, int sdkInt) {
        return isRootOperationAllowed(mode, model, device, sdkInt, false);
    }

    public static boolean isSystemPreinstalledPackagePath(String apkPath) {
        if (apkPath == null) return false;
        String p = apkPath.trim();
        return p.startsWith("/system/")
                || p.startsWith("/system_ext/")
                || p.startsWith("/product/")
                || p.startsWith("/vendor/");
    }

    public static String formatShortImsVersion(String rawVer) {
        if (rawVer == null) return "";
        String s = rawVer.trim();
        if (s.isEmpty() || "—".equals(s) || "unknown".equalsIgnoreCase(s)) return "";
        int dash = s.indexOf('-');
        return dash > 0 ? s.substring(0, dash) : s;
    }

    public static String selectProbeAssetName(String model, String device, int sdkInt, String primaryAbi) {
        if (isPrivVeniceIdentity(model, device, sdkInt)) {
            return "libimsa_probe_arm64.so";
        }
        String abi = primaryAbi == null ? "" : primaryAbi.trim().toLowerCase(Locale.ROOT);
        if (abi.startsWith("arm64") || abi.startsWith("aarch64")) {
            return "libimsa_probe_arm64.so";
        }
        return "libimsa_probe.so";
    }

    public static boolean isExperimentalConfirmationValid(String typed) {
        return EXPERIMENTAL_CONFIRMATION.equals(typed == null ? "" : typed.trim());
    }

    public static String extractPrivFirmwareBuildId(String firmwareContents) {
        if (firmwareContents == null || firmwareContents.isEmpty()) {
            return "";
        }
        Matcher m = Pattern.compile("(?im)^\\s*build_id\\s*:\\s*([A-Za-z0-9._-]+)").matcher(firmwareContents);
        return m.find() ? m.group(1).trim().toUpperCase(Locale.ROOT) : "";
    }

    public static boolean isPrivBasebandPropCompatible(String basebandProp) {
        String bb = basebandProp == null ? "" : basebandProp.trim().toUpperCase(Locale.ROOT);
        if (bb.isEmpty()) {
            return false;
        }
        return bb.contains("BO.2.6") || bb.contains("M8994FAAAANAZM");
    }

    public static boolean isPrivBasebandCompatible(String basebandProp, String firmwareContents) {
        if (!isPrivBasebandPropCompatible(basebandProp)) {
            return false;
        }
        String fw = firmwareContents == null ? "" : firmwareContents;
        return Pattern.compile("(?im)^\\s*build_id\\s*:\\s*AAQ289(?:\\s|$)").matcher(fw).find();
    }

    public static boolean isPrivExperimentalBasebandCompatible(String basebandProp, String firmwareContents) {
        if (!isPrivBasebandPropCompatible(basebandProp)) {
            return false;
        }
        String fw = firmwareContents == null ? "" : firmwareContents;
        return Pattern.compile("(?im)^\\s*build_id\\s*:\\s*(?:AAV985|AAW068|AAQ280|AAQ281)(?:\\s|$)").matcher(fw).find();
    }

    public static boolean isRootOperationAllowed(
            String mode,
            String model,
            String device,
            int sdkInt,
            boolean romBundledImsPresent) {
        return isRootOperationAllowed(mode, model, device, sdkInt, romBundledImsPresent, false);
    }

    public static boolean isRootOperationAllowed(
            String mode,
            String model,
            String device,
            int sdkInt,
            boolean romBundledImsPresent,
            boolean allowExperimentalEdition) {
        boolean passportAllowed = verifyPassportIdentity(model, device, sdkInt)
                || (allowExperimentalEdition && isExperimentalPassportEdition(model, device, sdkInt));
        if ("rollback".equals(mode)) {
            return isPassportFamilyIdentity(model, device, sdkInt) || isPrivVeniceIdentity(model, device, sdkInt);
        }
        if ("restore_rom_ims".equals(mode)) {
            return isPassportFamilyIdentity(model, device, sdkInt);
        }
        if ("deploy_efs_only".equals(mode)
                || "deploy_replace".equals(mode)
                || "upgrade_replace".equals(mode)) {
            return passportAllowed;
        }
        if (romBundledImsPresent) {
            return false;
        }
        if ("deploy".equals(mode) || "upgrade".equals(mode)) {
            return passportAllowed || isPrivVeniceIdentity(model, device, sdkInt);
        }
        return false;
    }

    public static DeviceCatalogMatch identifyDeviceCatalog(
            String brand,
            String model,
            String device,
            String boardPlatform,
            String cpuAbi,
            int sdkInt,
            String buildTags) {
        String devL = device == null ? "" : device.trim().toLowerCase(Locale.ROOT);
        String modU = model == null ? "" : model.trim().toUpperCase(Locale.ROOT);
        String brandL = brand == null ? "" : brand.trim().toLowerCase(Locale.ROOT);
        String platL = boardPlatform == null ? "" : boardPlatform.trim().toLowerCase(Locale.ROOT);
        String abiL = cpuAbi == null ? "" : cpuAbi.trim().toLowerCase(Locale.ROOT);
        String tagsL = buildTags == null ? "" : buildTags.trim().toLowerCase(Locale.ROOT);
        boolean testKeys = tagsL.contains("test-keys");

        if (isPrivVeniceIdentity(model, device, sdkInt)) {
            return new DeviceCatalogMatch(
                    "VERIFIED_PRIV_READY",
                    PROFILE_VENICE_ID,
                    "黑莓 Priv venice（ARM64 · 一台 STV100 联通/电信通话已验证）",
                    "BlackBerry Priv venice (ARM64 · one STV100 verified on Unicom & Telecom)",
                    "已在 LineageOS 18.1（Android 11 / AAQ289 MPSS.BO.2.6）验证一台联通 46001 与电信 46003/46011 主被叫通话、冷重启与 5.1 秒飞行模式自恢复；移动 46000 待实卡复核。",
                    "Verified on one LineageOS 18.1 (Android 11 / AAQ289 MPSS.BO.2.6) unit with Unicom 46001 & Telecom 46003/46011 MO/MT calls, cold reboot, and 5.1s airplane recovery; China Mobile 46000 pending live check.",
                    testKeys,
                    "cat_name_priv_ready",
                    new String[0],
                    "cat_detail_priv_ready",
                    new String[0]);
        }
        if (abiL.startsWith("arm64")) {
            return new DeviceCatalogMatch(
                    "UNSUPPORTED_64BIT_PLATFORM",
                    "unsupported-64bit",
                    "未建档 64 位平台（仅只读体检）",
                    "Unverified 64-Bit Platform (Read-Only)",
                    "检测到 64 位 ABI (" + cpuAbi + ")；当前仅验证了 BlackBerry Priv (venice / MSM8992)，其他 64 位机型保持只读锁定以防破坏基带。",
                    "Detected 64-bit ABI (" + cpuAbi + "); only BlackBerry Priv (venice / MSM8992) is verified for 64-bit writes; other 64-bit devices remain read-only.",
                    testKeys,
                    "cat_name_unsupported_64bit",
                    new String[0],
                    "cat_detail_unsupported_64bit",
                    new String[]{String.valueOf(cpuAbi)});
        }
        if (devL.equals("k3gxx") || devL.equals("k3g") || modU.contains("G900H")
                || platL.contains("exynos") || platL.contains("universal5422")
                || platL.contains("mt6") || platL.contains("mt8") || platL.contains("kirin") || platL.contains("hi36")) {
            return new DeviceCatalogMatch(
                    "UNSUPPORTED_NON_QUALCOMM",
                    "unsupported-non-qualcomm",
                    "非高通骁龙平台（硬件不支持）",
                    "Non-Qualcomm Platform (Unsupported)",
                    "当前设备平台 (" + boardPlatform + " / " + model + ") 并非高通骁龙基带，无法使用 QMI/EFS2 通话栈。",
                    "Board platform (" + boardPlatform + " / " + model + ") is not Qualcomm Snapdragon.",
                    testKeys,
                    "cat_name_non_qualcomm",
                    new String[0],
                    "cat_detail_non_qualcomm",
                    new String[]{String.valueOf(boardPlatform), String.valueOf(model)});
        }
        if (devL.equals("pisces") || modU.equals("MI 4W") || modU.equals("MI 3W") || modU.equals("MI 4C")) {
            return new DeviceCatalogMatch(
                    "UNSUPPORTED_HARDWARE_VARIANT",
                    "xiaomi-3g-only-variant",
                    "小米 3G 硬件版本（无 4G LTE 基带）",
                    "Xiaomi 3G-Only Variant (No LTE Baseband)",
                    model + " (" + device + ") 为联通/电信 3G 硬件版，无 4G LTE 基带，硬件上无法支持 VoLTE。",
                    model + " (" + device + ") is a 3G-only hardware edition without a 4G LTE modem.",
                    testKeys,
                    "cat_name_xiaomi_3g",
                    new String[0],
                    "cat_detail_xiaomi_3g",
                    new String[]{String.valueOf(model), String.valueOf(device)});
        }
        if (modU.contains("G900A") || modU.contains("G900V")) {
            return new DeviceCatalogMatch(
                    "UNSUPPORTED_HARDWARE_VARIANT",
                    "samsung-s5-locked-bl",
                    "美版锁 Bootloader 变体（SM-G900A/V）",
                    "Locked-Bootloader Carrier S5 Variant",
                    "美版定制款 " + model + " 存在 Bootloader 签名锁限制，请注意刷机风险。",
                    model + " has carrier bootloader restrictions; verify unlock status carefully.",
                    testKeys,
                    "cat_name_locked_s5",
                    new String[0],
                    "cat_detail_locked_s5",
                    new String[]{String.valueOf(model)});
        }
        if (devL.equals("hammerhead") || modU.equals("NEXUS 5") || modU.contains("LG-D820") || modU.contains("LG-D821")) {
            return new DeviceCatalogMatch(
                    "MODEM_LACKS_IMS_ENGINE",
                    "google-nexus-5-hammerhead",
                    "Google Nexus 5（原厂基带缺失 qipcall IMS 引擎）",
                    "Google Nexus 5 (Modem Lacks qipcall IMS Engine)",
                    "Nexus 5 (hammerhead) 原厂高通基带裁剪了 Hexagon qipcall VoLTE 引擎，需先核查基带符号。",
                    "Stock Nexus 5 (hammerhead) baseband omits the Hexagon qipcall IMS engine.",
                    testKeys,
                    "cat_name_nexus5",
                    new String[0],
                    "cat_detail_nexus5",
                    new String[0]);
        }

        if (verifyPassportIdentity(model, device, sdkInt)) {
            if (sdkInt >= 31) {
                return new DeviceCatalogMatch(
                        "VERIFIED_PASSPORT_READY",
                        PROFILE_WOLVERINE_ID,
                        "黑莓 Passport wolverine（Android 12 · 仅一台 SQW100-1 ROM 内置通话已验证）",
                        "BlackBerry Passport wolverine (Android 12 · ROM-bundled calls verified on one SQW100-1)",
                        "已在社区 LineageOS 19.1（Android 12）验证一台联通 46001 通过 ROM 内置 com.passport.volte 完成主被叫通话；无内置 IMS 的纯净 Android 12 独立部署尚未真机验证。",
                        "Android 12 (LineageOS 19.1) calls verified on one 46001 unit with ROM-bundled com.passport.volte; standalone deploy on clean Android 12 ROMs is not yet live-verified.",
                        testKeys,
                        "cat_name_passport_12_ready",
                        new String[0],
                        "cat_detail_passport_12_ready",
                        new String[0]);
            }
            return new DeviceCatalogMatch(
                    "VERIFIED_PASSPORT_READY",
                    PROFILE_WOLVERINE_ID,
                    "黑莓 Passport wolverine（仅一台 SQW100-1 已验证）",
                    "BlackBerry Passport wolverine (one SQW100-1 verified)",
                    "联通 46001 已实测通话；电信仅验证 LTE 与 IMS 注册，通话未测。",
                    "46001 calls verified on one unit; Telecom LTE and IMS registration only, calls untested.",
                    testKeys,
                    "cat_name_passport_ready",
                    new String[0],
                    "cat_detail_passport_ready",
                    new String[0]);
        }
        if (isExperimentalPassportEdition(model, device, sdkInt)) {
            return new DeviceCatalogMatch("EXPERIMENTAL_UNVERIFIED_EDITION", PROFILE_WOLVERINE_ID,
                    "Passport 实验性版本（如银色版 oslo / AT&T wichita / 保时捷 keian）",
                    "Passport experimental edition (Silver Edition oslo / AT&T wichita / Porsche keian)",
                    "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证；支持自动备份原始 EFS 与二次输入确认后一键开启，回滚始终可用。",
                    "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证; experimental enable available with mandatory raw EFS backup + typed confirmation; rollback remains available.",
                    testKeys,
                    "cat_name_passport_exp",
                    new String[0],
                    "cat_detail_passport_exp",
                    new String[0]);
        }
        if (isPassportWseriesCodename(devL) || matchesPassportModelToken(modU)) {
            return new DeviceCatalogMatch(
                    "NEEDS_ANDROID11_ROM_FIRST",
                    PROFILE_WOLVERINE_ID,
                    "黑莓 Passport 系列（需先运行 Android 11 / 12 · API 30–32）",
                    "BlackBerry Passport Family (Requires Android 11 / 12 · API 30–32)",
                    "检测到 Passport 机型但系统为 SDK " + sdkInt + "；若为原厂 BB10 系统请访问 bb10-volte.octoooo.com，Android 请刷 LineageOS 18.1 或 19.1。",
                    "Passport detected on SDK " + sdkInt + "; use bb10-volte.octoooo.com for BB10 OS or LineageOS 18.1 / 19.1 for Android 11 / 12.",
                    testKeys,
                    "cat_name_passport_needs_rom",
                    new String[0],
                    "cat_detail_passport_needs_rom",
                    new String[]{String.valueOf(sdkInt)});
        }

        String famId = "generic-qcom32-candidate";
        String modLabel = (model == null || model.isEmpty()) ? devL : model;
        String nameZh = "高通 32 位候选机型（" + modLabel + "）";
        String nameEn = "32-Bit Qualcomm Candidate (" + modLabel + ")";
        String nameKey = "cat_name_generic_candidate";
        String[] nameArgs = new String[]{modLabel};
        if (devL.startsWith("klte") || modU.contains("SM-G900") || modU.contains("SCL23") || modU.contains("SC-04F")) {
            famId = "samsung-galaxy-s5-klte";
            nameKey = "cat_name_klte";
            nameArgs = new String[0];
            nameZh = "三星 Galaxy S5 系列 (klte / MSM8974AC)";
            nameEn = "Samsung Galaxy S5 Family (klte / MSM8974AC)";
        } else if (devL.equals("cancro") || devL.equals("virgo") || modU.contains("MI 4") || modU.contains("MI NOTE")) {
            famId = "xiaomi-mi4-cancro";
            nameKey = "cat_name_cancro";
            nameArgs = new String[0];
            nameZh = "小米 4 LTE / 小米 Note 系列 (cancro / virgo / MSM8974AC)";
            nameEn = "Xiaomi Mi 4 LTE / Mi Note Family (cancro / virgo / MSM8974AC)";
        } else if (devL.equals("bacon") || devL.startsWith("find7") || modU.contains("A0001") || modU.contains("ONEPLUS") || modU.contains("X900") || modU.contains("X907")) {
            famId = "oneplus-one-bacon";
            nameKey = "cat_name_bacon";
            nameArgs = new String[0];
            nameZh = "一加 1 / OPPO Find 7 系列 (bacon / find7 / MSM8974AC)";
            nameEn = "OnePlus One / OPPO Find 7 Family (bacon / find7 / MSM8974AC)";
        } else if (devL.equals("sirius") || devL.equals("leo") || devL.equals("z3") || devL.equals("aries")
                || devL.equals("z3c") || devL.equals("honami") || devL.equals("amami") || devL.equals("castor")
                || brandL.equals("sony") || modU.contains("XPERIA") || modU.startsWith("D65") || modU.startsWith("D66") || modU.startsWith("D58")) {
            famId = "sony-xperia-z1-z2-z3";
            nameKey = "cat_name_sony";
            nameArgs = new String[0];
            nameZh = "索尼 Xperia Z1 / Z2 / Z3 系列 (Shinano / Rhine MSM8974)";
            nameEn = "Sony Xperia Z1 / Z2 / Z3 Family (Shinano / Rhine MSM8974)";
        } else if (devL.equals("d855") || devL.startsWith("d85") || devL.startsWith("f400") || devL.equals("ls990")
                || devL.equals("vs985") || devL.startsWith("d80") || devL.equals("g3") || devL.equals("g2")
                || modU.contains("LG-D85") || modU.contains("LG-D80") || modU.contains("LG-F400")) {
            famId = "lg-g3-g2-msm8974";
            nameKey = "cat_name_lg";
            nameArgs = new String[0];
            nameZh = "LG G3 / G2 系列 (d855 / d802 / MSM8974)";
            nameEn = "LG G3 / G2 Family (d855 / d802 / MSM8974)";
        } else if (devL.startsWith("m8") || devL.equals("b2ul") || modU.contains("ONE M8") || modU.contains("HTC_M8")) {
            famId = "htc-one-m8";
            nameKey = "cat_name_m8";
            nameArgs = new String[0];
            nameZh = "HTC One M8 系列 (m8 / MSM8974AB/AC)";
            nameEn = "HTC One M8 Family (m8 / MSM8974AB/AC)";
        } else if (devL.equals("victara") || devL.equals("shamu") || devL.equals("quark")
                || modU.contains("NEXUS 6") || modU.contains("XT109") || modU.contains("XT1225") || modU.contains("XT1254")) {
            famId = "motorola-victara-shamu";
            nameKey = "cat_name_moto";
            nameArgs = new String[0];
            nameZh = "Moto X 2014 / Droid Turbo / Nexus 6 系列 (victara / shamu)";
            nameEn = "Moto X 2014 / Droid Turbo / Nexus 6 Family (victara / shamu)";
        } else if (devL.startsWith("hlte") || devL.startsWith("trlte") || devL.startsWith("ks01lte")
                || modU.contains("SM-N9005") || modU.contains("SM-N910") || modU.contains("GT-I9506")) {
            famId = "samsung-note3-note4-s4ltea";
            nameKey = "cat_name_note3";
            nameArgs = new String[0];
            nameZh = "三星 Note 3 / Note 4 / S4 LTE-A 骁龙版 (hlte / trlte / ks01lte)";
            nameEn = "Samsung Note 3 / Note 4 / S4 LTE-A Snapdragon (hlte / trlte / ks01lte)";
        }

        if (!isSupportedAndroidSdk(sdkInt)) {
            return new DeviceCatalogMatch(
                    "NEEDS_ANDROID11_ROM_FIRST",
                    famId,
                    nameZh,
                    nameEn,
                    "当前系统为 Android SDK " + sdkInt + "，需先刷入 LineageOS 18.1 / 19.1 (Android 11 / 12, API 30–32) 再进行 4-Gate 适配。",
                    "Running Android SDK " + sdkInt + "; flash LineageOS 18.1 / 19.1 (Android 11 / 12, API 30–32) first before 4-Gate porting.",
                    testKeys,
                    nameKey,
                    nameArgs,
                    "cat_detail_needs_rom",
                    new String[]{String.valueOf(sdkInt)});
        }

        return new DeviceCatalogMatch(
                "CANDIDATE_MSM8974_PORTING",
                famId,
                nameZh,
                nameEn,
                "通用 Android 11 / 12 通话栈 Qcom32VolteIms 可复用；基带 EFS 槽位需使用 AI + GitHub 仓库内置 Skill 按 4-Gate 只读审计后建档。",
                "Generic Qcom32VolteIms stack is reusable on Android 11 / 12; use AI + the GitHub repo built-in Skill to run 4-Gate read-only PDP slot discovery.",
                testKeys,
                nameKey,
                nameArgs,
                "cat_detail_candidate",
                new String[0]);
    }

    public static boolean isPassportBasebandPropCompatible(String basebandProp) {
        String bb = basebandProp == null ? "" : basebandProp.trim().toUpperCase(Locale.ROOT);
        return bb.contains("DI.4.0.1") && bb.contains("AAAAANAZM")
                && !bb.contains("DI.2.0.1") && !bb.contains("AAAAANPZM");
    }

    public static boolean isPassportBasebandCompatible(String basebandProp, String firmwareContents) {
        if (!isPassportBasebandPropCompatible(basebandProp)) {
            return false;
        }
        String fw = firmwareContents == null ? "" : firmwareContents.toUpperCase(Locale.ROOT);
        java.util.regex.Matcher buildId = java.util.regex.Pattern.compile("(?m)^\\s*BUILD_ID\\s*:\\s*([A-Z0-9_.-]+)").matcher(fw);
        return buildId.find() && "AAB982".equals(buildId.group(1));
    }

    public static boolean hasConflictingLegacyImsDaemon(String daemonSummary) {
        if (daemonSummary == null || daemonSummary.trim().isEmpty()) {
            return false;
        }
        String s = daemonSummary.toLowerCase(Locale.ROOT);
        return s.contains("=running")
                || s.contains("=restarting")
                || s.contains("qmi_daemon_status=1")
                || s.contains("data_daemon_status=1");
    }

    public static String buildReadOnlyPortingReport(
            String brand,
            String model,
            String device,
            String boardPlatform,
            String cpuAbi,
            int sdkInt,
            String buildTags,
            String selinuxMode,
            boolean suAvailable,
            boolean rildSocketPresent,
            boolean diagNodePresent,
            boolean audioMarkersFound,
            Boolean modemHasImsSymbols,
            boolean english) {
        return buildReadOnlyPortingReport(
                brand,
                model,
                device,
                boardPlatform,
                cpuAbi,
                sdkInt,
                buildTags,
                selinuxMode,
                suAvailable,
                rildSocketPresent,
                diagNodePresent,
                audioMarkersFound,
                modemHasImsSymbols,
                english,
                "",
                "",
                "");
    }

    public static String buildReadOnlyPortingReport(
            String brand,
            String model,
            String device,
            String boardPlatform,
            String cpuAbi,
            int sdkInt,
            String buildTags,
            String selinuxMode,
            boolean suAvailable,
            boolean rildSocketPresent,
            boolean diagNodePresent,
            boolean audioMarkersFound,
            Boolean modemHasImsSymbols,
            boolean english,
            String basebandProp,
            String firmwareContents,
            String legacyDaemonSummary) {
        return buildReadOnlyPortingReport(
                brand,
                model,
                device,
                boardPlatform,
                cpuAbi,
                sdkInt,
                buildTags,
                selinuxMode,
                suAvailable,
                rildSocketPresent,
                diagNodePresent,
                audioMarkersFound,
                modemHasImsSymbols,
                english,
                basebandProp,
                firmwareContents,
                legacyDaemonSummary,
                "");
    }

    public static String buildReadOnlyPortingReport(
            String brand,
            String model,
            String device,
            String boardPlatform,
            String cpuAbi,
            int sdkInt,
            String buildTags,
            String selinuxMode,
            boolean suAvailable,
            boolean rildSocketPresent,
            boolean diagNodePresent,
            boolean audioMarkersFound,
            Boolean modemHasImsSymbols,
            boolean english,
            String basebandProp,
            String firmwareContents,
            String legacyDaemonSummary,
            String romBundledImsPkg) {
        DeviceCatalogMatch m = identifyDeviceCatalog(brand, model, device, boardPlatform, cpuAbi, sdkInt, buildTags);
        boolean legacyConflict = hasConflictingLegacyImsDaemon(legacyDaemonSummary);
        String bbClean = basebandProp == null ? "" : basebandProp.trim();
        String romBundledClean = romBundledImsPkg == null ? "" : romBundledImsPkg.trim();
        boolean isPassport = "VERIFIED_PASSPORT_READY".equals(m.route) || "EXPERIMENTAL_UNVERIFIED_EDITION".equals(m.route);
        boolean isPriv = "VERIFIED_PRIV_READY".equals(m.route);

        String modemGate;
        if (modemHasImsSymbols == null) {
            modemGate = english
                    ? "UNCHECKED (Requires Root / ADB Root to scan /firmware/image/modem*)"
                    : "待用电脑开启 ADB Root 或本地 su 只读扫描 /firmware/image/modem*";
        } else if (modemHasImsSymbols) {
            modemGate = english ? "PASS (qp_ims_reg_config / qipcall found)" : "通过（检出 qp_ims_reg_config / qipcall 引擎符号）";
        } else {
            modemGate = english ? "FAIL (No qipcall IMS symbol in modem firmware)" : "未检出（当前基带镜像不含 qipcall IMS 引擎）";
        }
        if (isPassport) {
            if (!bbClean.isEmpty() && !isPassportBasebandPropCompatible(bbClean)) {
                modemGate = english
                        ? ("FAIL (Incompatible Passport modem '" + safeText(bbClean) + "' — flash BlackBerry Android AAB982 NON-HLOS.bin first)")
                        : ("不兼容（当前基带 '" + safeText(bbClean) + "' 非 AAB982 DI.4.0.1-00158 正式版，请先刷入 AAB982 NON-HLOS.bin）");
            } else if (suAvailable || (firmwareContents != null && !firmwareContents.trim().isEmpty())) {
                if (isPassportBasebandCompatible(bbClean, firmwareContents)) {
                    modemGate += english
                            ? (" | Baseband PASS (" + safeText(bbClean) + " / AAB982)")
                            : (" | 基带版本通过 (" + safeText(bbClean) + " / AAB982)");
                } else {
                    modemGate = english
                            ? ("FAIL (Incompatible Passport modem '" + safeText(bbClean) + "' or missing build_id:AAB982 — flash BlackBerry Android AAB982 NON-HLOS.bin first)")
                            : ("不兼容（当前基带 '" + safeText(bbClean) + "' 或缺少 build_id:AAB982 正式版容器，请先刷入 AAB982 NON-HLOS.bin）");
                }
            } else if (!bbClean.isEmpty()) {
                modemGate += english
                        ? (" | Baseband prop OK (" + safeText(bbClean) + "; connect PC ADB Root to verify AAB982)")
                        : (" | 基带属性匹配 (" + safeText(bbClean) + "，连电脑 ADB Root 核验 AAB982 容器)");
            }
        } else if (isPriv) {
            if (!bbClean.isEmpty() && !isPrivBasebandPropCompatible(bbClean)) {
                modemGate = english
                        ? ("FAIL (Incompatible Priv modem '" + safeText(bbClean) + "' — AAQ289 MPSS.BO.2.6 baseband required)")
                        : ("不兼容（当前 Priv 基带 '" + safeText(bbClean) + "' 非 AAQ289 MPSS.BO.2.6 正式版）");
            } else if (suAvailable || (firmwareContents != null && !firmwareContents.trim().isEmpty())) {
                if (isPrivBasebandCompatible(bbClean, firmwareContents)) {
                    modemGate = english
                            ? ("PASS (Priv MPSS.BO.2.6 / AAQ289 verified: " + safeText(bbClean) + ")")
                            : ("通过（Priv MPSS.BO.2.6 / AAQ289 基带校验通过：" + safeText(bbClean) + "）");
                } else if (isPrivExperimentalBasebandCompatible(bbClean, firmwareContents)) {
                    String fwId = extractPrivFirmwareBuildId(firmwareContents);
                    modemGate = english
                            ? ("EXPERIMENTAL-AUDITED (Priv MPSS.BO.2.6.2.C2 / " + fwId + ": offline MCFG & VoLTE QSR match AAQ289; auto raw EFS backup + typed confirmation required)")
                            : ("离线已审计实验项（Priv MPSS.BO.2.6.2.C2 / " + fwId + "：内置 MCFG 与核心 VoLTE 与 AAQ289 一致，无需降刷；写入前需自动备份原始 EFS 并二次输入确认）");
                } else {
                    modemGate = english
                            ? ("FAIL (Incompatible Priv modem '" + safeText(bbClean) + "' or unaudited build_id — AAQ289 verified; AAV985/AAW068/AAQ280/AAQ281 offline-audited)")
                            : ("不兼容（当前 Priv 基带 '" + safeText(bbClean) + "' 或未审计 build_id；已验证 AAQ289，离线已审计 AAV985/AAW068/AAQ280/AAQ281）");
                }
            } else if (!bbClean.isEmpty()) {
                modemGate = english
                        ? ("PASS (Baseband prop OK: " + safeText(bbClean) + "; connect PC ADB Root to verify AAQ289)")
                        : ("基带属性匹配（" + safeText(bbClean) + "，连电脑 ADB Root 核验 AAQ289 容器）");
            }
        }

        String osLabel = (sdkInt == 30) ? "Android 11" : (sdkInt == 31 ? "Android 12" : "Android 12.1");
        String romGate;
        if (isSupportedAndroidSdk(sdkInt)) {
            if (m.prebuiltApkCompatible) {
                romGate = english
                        ? ("PASS (" + osLabel + " SDK " + sdkInt + " + test-keys; prebuilt APK installs directly)")
                        : ("通过（" + osLabel + " SDK " + sdkInt + " + test-keys，可直接安装预编译 APK）");
            } else {
                romGate = english
                        ? ("WARN (" + osLabel + " SDK " + sdkInt + " + release-keys; sign with ROM platform key or use rom-integration/)")
                        : ("注意（" + osLabel + " SDK " + sdkInt + " + release-keys 官方签名，需用 ROM 平台密钥重签或放入 priv-app）");
            }
            if (!romBundledClean.isEmpty()) {
                romGate += english
                        ? (" | Active ROM-bundled IMS detected (" + safeText(romBundledClean) + "); supports EFS-Only (reuse built-in) or Replace with official org.octolab.qcom32ims (test-keys, reversible)")
                        : (" | 检出启用中的 ROM 内置 IMS（" + safeText(romBundledClean) + "），支持「仅配置基带 EFS（复用内置）」或「停用内置并替换重刷官方版（需 test-keys，可回滚）」");
            } else if (sdkInt >= 31 && isPassport) {
                romGate += english
                        ? " | Standalone Android 12 deploy on clean ROMs is not yet live-verified"
                        : " | 无内置 IMS 的纯净 Android 12 独立部署尚未真机验证";
            }
        } else {
            romGate = english
                    ? ("FAIL (SDK " + sdkInt + ", requires Android 11 / 12 SDK 30-32)")
                    : ("未满足（当前 SDK " + sdkInt + "，需 Android 11 / 12 · LineageOS 18.1 / 19.1）");
        }
        if (legacyConflict && !isPriv) {
            romGate = english
                    ? ("FAIL (Legacy vendor imsqmidaemon active [" + safeText(legacyDaemonSummary) + "] — upgrade to Enforcing LineageOS 18.1 20260129+)")
                    : ("冲突拦截（检出旧版 ROM 残留 imsqmidaemon 运行中 [" + safeText(legacyDaemonSummary) + "]，开启 IMS_enable=01 会导致重启无信号；请先升级 Enforcing 版 LineageOS 18.1）");
        }

        String sockGate = rildSocketPresent
                ? (english ? "PASS (/dev/socket/qmux_radio/rild_ims0 present)" : "已检出 (/dev/socket/qmux_radio/rild_ims0)")
                : (suAvailable
                        ? (english ? "WARN (rild_ims0 not found)" : "未发现 rild_ims0 套接字")
                        : (english ? "INFO (Connect PC ADB Root or su to verify /dev/socket/qmux_radio/rild_ims0)" : "待核验（普通应用权限受 SELinux 限制，连电脑点「只读体检」可精确核验）"));

        String diagGate = diagNodePresent
                ? (english ? "PASS (/dev/diag character node present)" : "已检出 (/dev/diag 诊断节点)")
                : (suAvailable
                        ? (english ? "WARN (/dev/diag not found)" : "未发现 /dev/diag 节点")
                        : (english ? "INFO (Verify via PC Read-Only Check)" : "待核验（连电脑桌面端一键只读体检可精确核验）"));

        String audioGate = audioMarkersFound
                ? (english ? "PASS (Voice-MMode1 / voice-ims found in mixer_paths)" : "通过（mixer_paths 检出 Voice-MMode1 / voice-ims 通话路由）")
                : (english ? "WARN (Check /vendor/etc/mixer_paths.xml for Voice-MMode1)" : "待核查（建议检查 /vendor/etc/mixer_paths.xml 是否含 Voice-MMode1）");

        if (english) {
            return "=== Qcom VoLTE Read-Only Readiness & AI Porting Report ===\n"
                    + "Device       : " + safeText(brand) + " " + safeText(model) + " (" + safeText(device) + ")\n"
                    + "SoC / ABI    : " + safeText(boardPlatform) + " / " + safeText(cpuAbi) + " | SDK " + sdkInt + " | SELinux=" + safeText(selinuxMode) + "\n"
                    + "Catalog Match: " + m.displayNameEn + " [" + m.familyId + "]\n"
                    + "Route        : " + m.route + "\n"
                    + "Summary      : " + m.detailEn + "\n\n"
                    + "[4-Gate Read-Only Check (Zero EFS Writes)]\n"
                    + "  Gate 1 (ROM & Key)   : " + romGate + "\n"
                    + "  Gate 2 (RIL & Diag)  : " + sockGate + " | " + diagGate + "\n"
                    + "  Gate 3 (Modem IMS)   : " + modemGate + "\n"
                    + "  Gate 4 (Audio HAL)   : " + audioGate + "\n\n"
                    + "[How to Adapt Your Phone Yourself with AI + GitHub]\n"
                    + "  Why EFS write is locked: Passport's IMS APN is /pdp_profiles/profile4, Priv uses WDS profile3 +\n"
                    + "  QMI_DSD + Standalone DCM, whereas Samsung/Xiaomi/OnePlus/Sony may use those slots for data/MMS.\n"
                    + "  1. Clone the source-available repo (PolyForm Noncommercial 1.0.0; commercial license available): " + GITHUB_REPO_URL + "\n"
                    + "  2. Open the repo folder in Claude Code, Cursor, Codex, Gemini CLI, or Antigravity\n"
                    + "     (it includes the built-in `.agents/skills/qcom-volte/` & `.claude/skills/qcom-volte/` AI Skill!).\n"
                    + "  3. Connect USB, paste this report, and tell your AI assistant:\n"
                    + "     \"Run the qcom-volte 4-Gate read-only inspection on my connected " + safeText(model) + " (" + safeText(device) + "),\n"
                    + "      decode /pdp_profiles/ safely without overwriting data/MMS slots, and help me build its profile.json.\"\n";
        }
        return "=== Qcom VoLTE 多机型只读适配体检与 AI 自助适配报告 ===\n"
                + "当前设备   : " + safeText(brand) + " " + safeText(model) + " (" + safeText(device) + ")\n"
                + "平台与系统 : " + safeText(boardPlatform) + " / " + safeText(cpuAbi) + " | SDK " + sdkInt + " | SELinux=" + safeText(selinuxMode) + "\n"
                + "识别机系   : " + m.displayNameZh + " [" + m.familyId + "]\n"
                + "当前路由   : " + m.route + "\n"
                + "评估结论   : " + m.detailZh + "\n\n"
                + "【四门禁 100% 只读体检（零基带写入）】\n"
                + "  Gate 1 (ROM 与签名) : " + romGate + "\n"
                + "  Gate 2 (RIL 与诊断) : " + sockGate + " | " + diagGate + "\n"
                + "  Gate 3 (基带引擎)   : " + modemGate + "\n"
                + "  Gate 4 (音频通路)   : " + audioGate + "\n\n"
                + "【如何使用 AI + GitHub 项目自行适配本机型？】\n"
                + "  为什么默认锁定写基带：Passport 的 IMS 槽位是 /pdp_profiles/profile4，Priv 为 WDS profile3 + QMI_DSD + Standalone DCM；\n"
                + "  而三星 S5、小米 4、一加 1、索尼 Z2/Z3、LG G3 等机型的槽位可能是彩信或上网配置，盲写会破坏移动数据。\n"
                + "  项目已在 GitHub 内置多智能体 AI Skill，您可以用 AI 助手安全自助对应：\n"
                + "  1. 在电脑克隆源码可见仓库（PolyForm Noncommercial 1.0.0 + 商业授权）：" + GITHUB_REPO_URL + "\n"
                + "  2. 用 Claude Code、Cursor、Codex、Gemini CLI 或 Antigravity 打开仓库目录\n"
                + "     （会自动加载仓库内置的 `.agents/skills/qcom-volte/` 与 `.claude/skills/qcom-volte/` 适配技能）；\n"
                + "  3. 手机连上电脑 USB，复制本报告发给 AI 并输入：\n"
                + "     「请按仓库内置 qcom-volte 技能对这台 " + safeText(model) + " (" + safeText(device) + ") 执行只读 4-Gate 体检，\n"
                + "      只读解码 /pdp_profiles/ 找出安全的 IMS 槽位并生成专属 profile.json 完成适配。」\n";
    }

    private static String safeText(String s) {
        return (s == null || s.trim().isEmpty()) ? "unknown" : redactSensitiveDigits(s.trim());
    }

    public static String sha256Hex(byte[] data) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(data);
            StringBuilder sb = new StringBuilder(digest.length * 2);
            for (byte b : digest) {
                sb.append(String.format("%02x", b & 0xff));
            }
            return sb.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    public static String redactSensitiveDigits(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        return PII_DIGITS.matcher(raw).replaceAll("<REDACTED_DIGITS>");
    }

    public static String formatCarrierLabel(String numeric, String networkType) {
        String op = numeric == null ? "" : numeric.trim();
        if (op.contains(",")) {
            op = op.split(",", 2)[0].trim();
        }
        String net = (networkType == null || networkType.trim().isEmpty()) ? "UNKNOWN" : networkType.trim();
        if (net.contains(",")) {
            net = net.split(",", 2)[0].trim();
        }
        String name;
        switch (op) {
            case "46001":
            case "46006":
            case "46009":
                name = "China Unicom (" + op + ")";
                break;
            case "46000":
            case "46002":
            case "46004":
            case "46007":
            case "46008":
                name = "China Mobile (" + op + ")";
                break;
            case "46003":
            case "46005":
            case "46011":
            case "46012":
                name = "China Telecom (" + op + ")";
                break;
            case "46015":
            case "46020":
                name = "China Broadnet (" + op + ")";
                break;
            default:
                name = op.isEmpty() ? "No SIM / Unknown" : ("PLMN " + op);
                break;
        }
        return name + " · " + net;
    }

    public static StatusSnapshot parseStatusSummary(
            String model,
            String device,
            int sdkInt,
            boolean suAvailable,
            String serviceDump,
            String qmiOut,
            String phoneDump,
            String simNumeric,
            String networkType) {
        return parseStatusSummary(
                model,
                device,
                sdkInt,
                suAvailable,
                serviceDump,
                qmiOut,
                phoneDump,
                simNumeric,
                networkType,
                null,
                false);
    }

    public static StatusSnapshot parseStatusSummary(
            String model,
            String device,
            int sdkInt,
            boolean suAvailable,
            String serviceDump,
            String qmiOut,
            String phoneDump,
            String simNumeric,
            String networkType,
            String simStateProp,
            boolean airplaneMode) {
        String profile = matchVerifiedDeviceProfile(model, device, sdkInt);
        boolean verifiedProfile = profile != null;
        String sDump = serviceDump == null ? "" : serviceDump;
        String qDump = qmiOut == null ? "" : qmiOut;
        String pDump = phoneDump == null ? "" : phoneDump;

        boolean hasLiveProviderOrDump = sDump.contains("QCOM32_VOLTE_IMS_V1") || sDump.contains("PASSPORT_VOLTE_IMS_V1");
        boolean telemetryOk = suAvailable || hasLiveProviderOrDump || !qDump.trim().isEmpty();
        String parsedPkg = extractValue(sDump, "package=([^\\s]+)");
        boolean romBundled = ROM_BUNDLED_IMS_PKG.equals(parsedPkg)
                || sDump.contains("imsOrigin=rom_bundled");
        boolean present = hasLiveProviderOrDump
                || sDump.contains("package=" + IMS_PKG)
                || sDump.contains("package=" + LEGACY_IMS_PKG)
                || romBundled;
        String effectivePkg = parsedPkg != null ? parsedPkg : (romBundled ? ROM_BUNDLED_IMS_PKG : (present ? IMS_PKG : ""));
        String version = extractValue(sDump, "version=([^\\s]+)");
        boolean rilConn = sDump.contains("rilConnected=true");

        Integer pdp = extractMetric(qDump, "pdp_connected");
        Integer reg = extractMetric(qDump, "reg_status");
        Integer voip = extractMetric(qDump, "voip");
        boolean qmiOk = (pdp != null && pdp == 1) && (reg != null && reg == 2) && (voip != null && voip == 2);

        boolean fwReg = pDump.contains("mImsRegistered=true")
                || sDump.contains("publishedFrameworkReg=1");

        String simOpClean = simNumeric == null ? "" : simNumeric.trim();
        boolean radioDown = simStateProp != null
                && simStateProp.trim().isEmpty()
                && simOpClean.isEmpty()
                && !airplaneMode;

        return new StatusSnapshot(
                verifiedProfile ? profile : "generic-qcom32-readonly",
                verifiedProfile,
                suAvailable,
                telemetryOk,
                present,
                effectivePkg,
                romBundled,
                version,
                rilConn,
                qmiOk,
                fwReg,
                formatCarrierLabel(simNumeric, networkType),
                radioDown);
    }

    private static String extractValue(String text, String regex) {
        Matcher m = Pattern.compile(regex).matcher(text);
        return m.find() ? m.group(1) : null;
    }

    public static Integer extractMetric(String text, String key) {
        if (text == null || key == null || text.isEmpty() || key.isEmpty()) {
            return null;
        }
        String qKey = Pattern.quote(key);
        String v = extractValue(text, "\"" + qKey + "\"\\s*:\\s*(-?\\d+)");
        if (v == null) {
            v = extractValue(text, "\\b" + qKey + "=(-?\\d+)");
        }
        if (v == null) {
            return null;
        }
        try {
            return Integer.parseInt(v);
        } catch (NumberFormatException e) {
            return null;
        }
    }

    public static String quoteSh(String path) {
        if (path == null || path.isEmpty() || path.contains("'") || path.contains("\n") || path.contains("\r")) {
            throw new IllegalArgumentException("Unsafe shell path: " + path);
        }
        return "'" + path + "'";
    }

    private static String passportDeviceGuardLines() {
        return "DEV=$(getprop ro.product.device)\n"
                + "case \"$DEV\" in\n"
                + "  wolverine|oslo|wichita|keian|wseries|windermere) ;;\n"
                + "  *) echo \"ERR_UNVERIFIED_EFS_PROFILE:$DEV\"; exit 21 ;;\n"
                + "esac\n";
    }

    private static String verifiedDeployGuardLines() {
        return "DEV=$(getprop ro.product.device)\n"
                + "case \"$DEV\" in\n"
                + "  wolverine) ;;\n"
                + "  *) echo \"ERR_UNVERIFIED_EFS_PROFILE:$DEV\"; exit 21 ;;\n"
                + "esac\n";
    }

    private static String legacyCleanupLines() {
        return "if pm path org.passport.volteims >/dev/null 2>&1; then\n"
                + "  am broadcast -n org.passport.volteims/.VolteAdminReceiver "
                + "-a org.passport.volteims.ACTION_ADMIN --es op clear_override --es cmd clear_override --include-stopped-packages || true\n"
                + "  pm uninstall org.passport.volteims || true\n"
                + "fi\n";
    }

    private static String passportDeploySafetyGuardLines() {
        return "SIM_ST=$(getprop gsm.sim.state)\n"
                + "case \"$SIM_ST\" in\n"
                + "  *LOADED*) ;;\n"
                + "  *) echo \"ERR_SIM_NOT_LOADED:gsm.sim.state=$SIM_ST (Insert active 4G USIM and disable Airplane Mode first)\"; exit 22 ;;\n"
                + "esac\n"
                + "for SVC in imsqmidaemon imsdatadaemon ims_rtp_daemon imscmservice; do\n"
                + "  ST=$(getprop init.svc.$SVC)\n"
                + "  case \"$ST\" in\n"
                + "    running|restarting)\n"
                + "      echo \"ERR_LEGACY_IMS_DAEMON_CONFLICT:$SVC=$ST (Older Permissive ROM runs legacy vendor imsqmidaemon which collides with Stage 6A IMS_enable=01 after reboot; upgrade to Enforcing LineageOS 18.1 20260129+ first)\"; exit 23 ;;\n"
                + "  esac\n"
                + "done\n"
                + "if [ \"$(getprop sys.ims.QMI_DAEMON_STATUS)\" = \"1\" ] || [ \"$(getprop sys.ims.DATA_DAEMON_STATUS)\" = \"1\" ]; then\n"
                + "  echo \"ERR_LEGACY_IMS_DAEMON_CONFLICT:sys.ims_active=1 (Upgrade to Enforcing LineageOS 18.1 20260129+ without legacy vendor imsqmidaemon)\"; exit 23\n"
                + "fi\n"
                + "BB_VER=$(getprop gsm.version.baseband)\n"
                + "case \"$BB_VER\" in\n"
                + "  *DI.2.0.1*|*AAAAANPZM*) echo \"ERR_INCOMPATIBLE_PASSPORT_BASEBAND:baseband=$BB_VER\"; exit 24 ;;\n"
                + "  *DI.4.0.1*AAAAANAZM*) ;;\n"
                + "  *) echo \"ERR_INCOMPATIBLE_PASSPORT_BASEBAND:baseband=$BB_VER (Expected BlackBerry Android AAB982 .DI.4.0.1-00158-M8974AAAAANAZM-1)\"; exit 24 ;;\n"
                + "esac\n"
                + "FW_TXT=$(cat /firmware/IMAGE/CONTENTS.TXT /firmware/image/contents.txt /vendor/firmware_mnt/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true)\n"
                + "case \"$FW_TXT\" in\n"
                + "  *build_id:AAA*|*BUILD_ID:AAA*)\n"
                + "    echo \"ERR_LEGACY_AAA_BASEBAND:Older engineering AAA* NON-HLOS.bin detected; flash BlackBerry Android AAB982 NON-HLOS.bin first\"; exit 25 ;;\n"
                + "esac\n"
                + "if ! printf '%s\\n' \"$FW_TXT\" | grep -iqE '^[[:space:]]*build_id[[:space:]]*:[[:space:]]*AAB982([[:space:]]|$)'; then\n"
                + "  echo \"ERR_UNVERIFIED_FIRMWARE_BUILD_ID:AAB982 is required\"; exit 25\n"
                + "fi\n";
    }

    private static String stopLegacyVendorImsDaemonsLines() {
        return "setprop sys.ims.DATA_DAEMON_STATUS 0 2>/dev/null || true\n"
                + "setprop sys.ims.QMI_DAEMON_STATUS 0 2>/dev/null || true\n"
                + "for SVC in imscmservice ims_rtp_daemon imsdatadaemon imsqmidaemon; do\n"
                + "  stop \"$SVC\" 2>/dev/null || true\n"
                + "done\n";
    }

    private static String romBundledImsConflictGuardLines() {
        return "DIS_PKGS=$(pm list packages -d 2>/dev/null || true)\n"
                + "for RPKG in " + ROM_BUNDLED_IMS_PKG + "; do\n"
                + "  if pm path \"$RPKG\" >/dev/null 2>&1 && ! printf '%s\\n' \"$DIS_PKGS\" | grep -qx \"package:$RPKG\"; then\n"
                + "    echo \"ERR_ROM_BUNDLED_IMS_PRESENT:$RPKG (Active ROM-bundled IMS detected; use EFS-only or Replace-ROM-IMS mode instead)\"\n"
                + "    exit 26\n"
                + "  fi\n"
                + "done\n";
    }

    private static String testKeysGuardLines() {
        return "BUILD_TAGS=$(getprop ro.build.tags)\n"
                + "case \"$BUILD_TAGS\" in\n"
                + "  *test-keys*) ;;\n"
                + "  *) echo \"ERR_RELEASE_KEYS_INCOMPATIBLE:ro.build.tags=$BUILD_TAGS (Use EFS-only mode on non-test-keys ROMs)\"; exit 27 ;;\n"
                + "esac\n";
    }

    private static String replaceRomBundledPreambleLines() {
        return "CREATED_SUP_FLAG=0\n"
                + "DISABLED_BUNDLED=''\n"
                + "wait_pkg_restrictions_flush() {\n"
                + "  OLD_MT=\"$1\"\n"
                + "  if [ -z \"$OLD_MT\" ]; then sync || true; return 0; fi\n"
                + "  I=0\n"
                + "  while [ \"$I\" -lt 24 ]; do\n"
                + "    CUR_MT=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "    if [ -n \"$CUR_MT\" ] && [ \"$CUR_MT\" != \"$OLD_MT\" ]; then break; fi\n"
                + "    sleep 0.5\n"
                + "    I=$((I + 1))\n"
                + "  done\n"
                + "  sync || true\n"
                + "}\n"
                + "restore_bundled() {\n"
                + "  OLD_PR=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "  for RPKG in $DISABLED_BUNDLED; do\n"
                + "    pm enable --user 0 \"$RPKG\" >/dev/null 2>&1 || pm enable \"$RPKG\" >/dev/null 2>&1 || true\n"
                + "  done\n"
                + "  if [ -n \"$DISABLED_BUNDLED\" ]; then wait_pkg_restrictions_flush \"$OLD_PR\"; fi\n"
                + "  if [ \"$CREATED_SUP_FLAG\" = \"1\" ] && [ -f " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " ] && grep -q 'Qcom32 VoLTE' " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " 2>/dev/null; then\n"
                + "    rm -f " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " && sync || true\n"
                + "  fi\n"
                + "}\n"
                + "DIS_PKGS=$(pm list packages -d 2>/dev/null || true)\n"
                + "ACTIVE_BUNDLED=''\n"
                + "for RPKG in " + ROM_BUNDLED_IMS_PKG + "; do\n"
                + "  if pm path \"$RPKG\" >/dev/null 2>&1 && ! printf '%s\\n' \"$DIS_PKGS\" | grep -qx \"package:$RPKG\"; then\n"
                + "    ACTIVE_BUNDLED=\"$ACTIVE_BUNDLED $RPKG\"\n"
                + "  fi\n"
                + "done\n"
                + "if [ -n \"$ACTIVE_BUNDLED\" ]; then\n"
                + "  if [ ! -e " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " ]; then\n"
                + "    printf '%s\\n' '" + ROM_IMS_SUPERVISOR_MARKER + "' > " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + "\n"
                + "    chmod 0644 " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " && sync\n"
                + "    CREATED_SUP_FLAG=1\n"
                + "  fi\n"
                + "  stop " + ROM_IMS_SUPERVISOR_SERVICE + " 2>/dev/null || true\n"
                + "  OLD_PR=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "  for RPKG in $ACTIVE_BUNDLED; do\n"
                + "    am broadcast -n \"$RPKG/.VolteAdminReceiver\" -a \"$RPKG.ACTION_ADMIN\" --es op clear_override --es cmd clear_override --include-stopped-packages >/dev/null 2>&1 || true\n"
                + "    rm -f \"/data/user_de/0/com.android.phone/files/carrierconfig-$RPKG-\"*.xml /data/user_de/0/com.android.phone/files/*override*.xml || true\n"
                + "    if ! pm disable-user --user 0 \"$RPKG\"; then restore_bundled; exit 28; fi\n"
                + "    DISABLED_BUNDLED=\"$DISABLED_BUNDLED $RPKG\"\n"
                + "  done\n"
                + "  wait_pkg_restrictions_flush \"$OLD_PR\"\n"
                + "fi\n";
    }

    private static String rawEfsBackupShellLines(String backupQuoted, boolean isPriv) {
        String reqParts = isPriv ? "modemst1 modemst2 fsg fsc" : "modemst1 modemst2 fsg";
        String optParts = isPriv ? "nvuser perm boardid prdid blog" : "fsc";
        return "BY_NAME=''\n"
                + "for D in /dev/block/bootdevice/by-name /dev/block/platform/f9824900.sdhci/by-name /dev/block/platform/msm_sdcc.1/by-name; do\n"
                + "  if [ -e \"$D/modemst1\" ] && [ -e \"$D/modemst2\" ]; then BY_NAME=\"$D\"; break; fi\n"
                + "done\n"
                + "if [ -z \"$BY_NAME\" ]; then echo 'ERR_RAW_EFS_BACKUP_FAILED:by-name_missing'; exit 31; fi\n"
                + "EFS_BK_DIR=" + backupQuoted + "/efs-partition-backups\n"
                + "mkdir -p \"$EFS_BK_DIR\"\n"
                + "rm -f \"$EFS_BK_DIR/SHA256SUMS.txt\"\n"
                + "for P in " + reqParts + "; do\n"
                + "  if [ ! -e \"$BY_NAME/$P\" ]; then echo \"ERR_RAW_EFS_BACKUP_FAILED:missing_$P\"; exit 31; fi\n"
                + "  if ! dd if=\"$BY_NAME/$P\" of=\"$EFS_BK_DIR/$P.img\" bs=65536 2>/dev/null; then echo \"ERR_RAW_EFS_BACKUP_FAILED:dd_$P\"; exit 31; fi\n"
                + "  if [ ! -s \"$EFS_BK_DIR/$P.img\" ]; then echo \"ERR_RAW_EFS_BACKUP_FAILED:empty_$P\"; exit 31; fi\n"
                + "  sha256sum \"$EFS_BK_DIR/$P.img\" >> \"$EFS_BK_DIR/SHA256SUMS.txt\" || { echo \"ERR_RAW_EFS_BACKUP_FAILED:sha_$P\"; exit 31; }\n"
                + "done\n"
                + "for P in " + optParts + "; do\n"
                + "  if [ -e \"$BY_NAME/$P\" ]; then\n"
                + "    dd if=\"$BY_NAME/$P\" of=\"$EFS_BK_DIR/$P.img\" bs=65536 2>/dev/null || true\n"
                + "    if [ -s \"$EFS_BK_DIR/$P.img\" ]; then sha256sum \"$EFS_BK_DIR/$P.img\" >> \"$EFS_BK_DIR/SHA256SUMS.txt\" || true; fi\n"
                + "  fi\n"
                + "done\n"
                + "sync || true\n"
                + "PUB_BK=\"/sdcard/Download/QcomVolte-EFS-Backup-$(date +%Y%m%d-%H%M%S 2>/dev/null || echo latest)\"\n"
                + "mkdir -p \"$PUB_BK\" 2>/dev/null && cp -f \"$EFS_BK_DIR\"/* \"$PUB_BK/\" 2>/dev/null && sync || true\n"
                + "echo \"RAW_EFS_BACKUP_OK:$EFS_BK_DIR (copy:$PUB_BK)\"\n";
    }

    public static String buildRootDeployScript(String appStagedDir, String backupDir) {
        return buildRootDeployScript(appStagedDir, backupDir, false);
    }

    public static String buildRootDeployScript(String appStagedDir, String backupDir, boolean allowExperimentalEdition) {
        String stageQuoted = quoteSh(appStagedDir);
        String backupQuoted = quoteSh(backupDir);
        return "set -e\n"
                + (allowExperimentalEdition ? passportDeviceGuardLines() : verifiedDeployGuardLines())
                + romBundledImsConflictGuardLines()
                + passportDeploySafetyGuardLines()
                + "TMP_PROV='/data/local/tmp/pp_regconfig_provision_v6'\n"
                + "TMP_APK='/data/local/tmp/Qcom32VolteIms.apk'\n"
                + "trap 'rm -f /data/local/tmp/pp_regconfig_provision_v6 /data/local/tmp/Qcom32VolteIms.apk' EXIT\n"
                + legacyCleanupLines()
                + "mkdir -p " + backupQuoted + "\n"
                + (allowExperimentalEdition ? rawEfsBackupShellLines(backupQuoted, false) : "")
                + "cp " + stageQuoted + "/pp_regconfig_provision_v6 \"$TMP_PROV\"\n"
                + "cp " + stageQuoted + "/Qcom32VolteIms.apk \"$TMP_APK\"\n"
                + "chmod 0700 \"$TMP_PROV\"\n"
                + "chmod 0644 \"$TMP_APK\"\n"
                + "\"$TMP_PROV\" --inspect-state > " + backupQuoted + "/efs-inspect-before.txt\n"
                + "\"$TMP_PROV\" --provision-stage6a > " + backupQuoted + "/efs-provision-stage6a.txt\n"
                + "cat " + backupQuoted + "/efs-provision-stage6a.txt\n"
                + "pm install -r \"$TMP_APK\"\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages\n"
                + "echo 'DEPLOY_STAGE6A_AND_APK_OK'\n";
    }

    public static String buildRootDeployEfsOnlyScript(String appStagedDir, String backupDir) {
        return buildRootDeployEfsOnlyScript(appStagedDir, backupDir, false);
    }

    public static String buildRootDeployEfsOnlyScript(String appStagedDir, String backupDir, boolean allowExperimentalEdition) {
        String stageQuoted = quoteSh(appStagedDir);
        String backupQuoted = quoteSh(backupDir);
        return "set -e\n"
                + (allowExperimentalEdition ? passportDeviceGuardLines() : verifiedDeployGuardLines())
                + passportDeploySafetyGuardLines()
                + "TMP_PROV='/data/local/tmp/pp_regconfig_provision_v6'\n"
                + "trap 'rm -f /data/local/tmp/pp_regconfig_provision_v6' EXIT\n"
                + "mkdir -p " + backupQuoted + "\n"
                + (allowExperimentalEdition ? rawEfsBackupShellLines(backupQuoted, false) : "")
                + "cp " + stageQuoted + "/pp_regconfig_provision_v6 \"$TMP_PROV\"\n"
                + "chmod 0700 \"$TMP_PROV\"\n"
                + "\"$TMP_PROV\" --inspect-state > " + backupQuoted + "/efs-inspect-before.txt\n"
                + "\"$TMP_PROV\" --provision-stage6a > " + backupQuoted + "/efs-provision-stage6a.txt\n"
                + "cat " + backupQuoted + "/efs-provision-stage6a.txt\n"
                + "if pm path " + IMS_PKG + " 2>/dev/null | grep -qE '^package:/(system|system_ext|product|vendor)/'; then\n"
                + "  am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages || true\n"
                + "fi\n"
                + "echo 'DEPLOY_STAGE6A_EFS_ONLY_OK'\n";
    }

    public static String buildRootDeployReplaceRomImsScript(String appStagedDir, String backupDir) {
        return buildRootDeployReplaceRomImsScript(appStagedDir, backupDir, false);
    }

    public static String buildRootDeployReplaceRomImsScript(String appStagedDir, String backupDir, boolean allowExperimentalEdition) {
        String stageQuoted = quoteSh(appStagedDir);
        String backupQuoted = quoteSh(backupDir);
        return "set -e\n"
                + (allowExperimentalEdition ? passportDeviceGuardLines() : verifiedDeployGuardLines())
                + testKeysGuardLines()
                + passportDeploySafetyGuardLines()
                + "TMP_PROV='/data/local/tmp/pp_regconfig_provision_v6'\n"
                + "TMP_APK='/data/local/tmp/Qcom32VolteIms.apk'\n"
                + "trap 'rm -f /data/local/tmp/pp_regconfig_provision_v6 /data/local/tmp/Qcom32VolteIms.apk' EXIT\n"
                + legacyCleanupLines()
                + "mkdir -p " + backupQuoted + "\n"
                + (allowExperimentalEdition ? rawEfsBackupShellLines(backupQuoted, false) : "")
                + "cp " + stageQuoted + "/pp_regconfig_provision_v6 \"$TMP_PROV\"\n"
                + "cp " + stageQuoted + "/Qcom32VolteIms.apk \"$TMP_APK\"\n"
                + "chmod 0700 \"$TMP_PROV\"\n"
                + "chmod 0644 \"$TMP_APK\"\n"
                + replaceRomBundledPreambleLines()
                + "if ! pm install -r \"$TMP_APK\"; then restore_bundled; echo 'ERR_OFFICIAL_APK_INSTALL_FAILED_ZERO_EFS'; exit 29; fi\n"
                + "\"$TMP_PROV\" --inspect-state > " + backupQuoted + "/efs-inspect-before.txt\n"
                + "\"$TMP_PROV\" --provision-stage6a > " + backupQuoted + "/efs-provision-stage6a.txt\n"
                + "cat " + backupQuoted + "/efs-provision-stage6a.txt\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages\n"
                + "echo 'DEPLOY_STAGE6A_AND_REPLACE_ROM_IMS_OK'\n";
    }

    public static String buildRootUpgradeApkScript(String appStagedDir) {
        return buildRootUpgradeApkScript(appStagedDir, false);
    }

    public static String buildRootUpgradeApkScript(String appStagedDir, boolean allowExperimentalEdition) {
        String stageQuoted = quoteSh(appStagedDir);
        return "set -e\n"
                + (allowExperimentalEdition ? passportDeviceGuardLines() : verifiedDeployGuardLines())
                + romBundledImsConflictGuardLines()
                + "TMP_APK='/data/local/tmp/Qcom32VolteIms.apk'\n"
                + "trap 'rm -f /data/local/tmp/Qcom32VolteIms.apk' EXIT\n"
                + legacyCleanupLines()
                + "cp " + stageQuoted + "/Qcom32VolteIms.apk \"$TMP_APK\"\n"
                + "chmod 0644 \"$TMP_APK\"\n"
                + "pm install -r \"$TMP_APK\"\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --include-stopped-packages\n"
                + "echo 'UPGRADE_APK_OK'\n";
    }

    public static String buildRootUpgradeReplaceRomImsScript(String appStagedDir) {
        return buildRootUpgradeReplaceRomImsScript(appStagedDir, false);
    }

    public static String buildRootUpgradeReplaceRomImsScript(String appStagedDir, boolean allowExperimentalEdition) {
        String stageQuoted = quoteSh(appStagedDir);
        return "set -e\n"
                + (allowExperimentalEdition ? passportDeviceGuardLines() : verifiedDeployGuardLines())
                + testKeysGuardLines()
                + "TMP_APK='/data/local/tmp/Qcom32VolteIms.apk'\n"
                + "trap 'rm -f /data/local/tmp/Qcom32VolteIms.apk' EXIT\n"
                + legacyCleanupLines()
                + "cp " + stageQuoted + "/Qcom32VolteIms.apk \"$TMP_APK\"\n"
                + "chmod 0644 \"$TMP_APK\"\n"
                + replaceRomBundledPreambleLines()
                + "if ! pm install -r \"$TMP_APK\"; then restore_bundled; echo 'ERR_OFFICIAL_APK_INSTALL_FAILED_ZERO_EFS'; exit 29; fi\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages\n"
                + "echo 'UPGRADE_REPLACE_ROM_IMS_OK'\n";
    }

    public static String buildRootRollbackScript(String appStagedDir) {
        String stageQuoted = quoteSh(appStagedDir);
        return "set -e\n"
                + passportDeviceGuardLines()
                + "TMP_PROV='/data/local/tmp/pp_regconfig_provision_v6'\n"
                + "trap 'rm -f /data/local/tmp/pp_regconfig_provision_v6' EXIT\n"
                + stopLegacyVendorImsDaemonsLines()
                + legacyCleanupLines()
                + "(timeout 8 content call --uri content://org.octolab.qcom32ims.status --method clear_override || true) >/dev/null 2>&1 || true\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op clear_override --es cmd clear_override --include-stopped-packages || true\n"
                + "rm -f /data/user_de/0/com.android.phone/files/carrierconfig-org.octolab.qcom32ims-*.xml "
                + "/data/user_de/0/com.android.phone/files/carrierconfig-com.passport.volte-*.xml "
                + "/data/user_de/0/com.android.phone/files/*override*.xml || true\n"
                + "sync || true\n"
                + "sleep 1\n"
                + "pm uninstall org.octolab.qcom32ims || true\n"
                + "OLD_PR=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "RESTORED_ANY=0\n"
                + "for RPKG in " + ROM_BUNDLED_IMS_PKG + "; do\n"
                + "  if pm path \"$RPKG\" >/dev/null 2>&1; then\n"
                + "    pm enable --user 0 \"$RPKG\" >/dev/null 2>&1 || pm enable \"$RPKG\" >/dev/null 2>&1 || true\n"
                + "    RESTORED_ANY=1\n"
                + "  fi\n"
                + "done\n"
                + "if [ \"$RESTORED_ANY\" = \"1\" ] && [ -n \"$OLD_PR\" ]; then\n"
                + "  I=0\n"
                + "  while [ \"$I\" -lt 24 ]; do\n"
                + "    CUR_PR=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "    if [ -n \"$CUR_PR\" ] && [ \"$CUR_PR\" != \"$OLD_PR\" ]; then break; fi\n"
                + "    sleep 0.5\n"
                + "    I=$((I + 1))\n"
                + "  done\n"
                + "  sync || true\n"
                + "fi\n"
                + "if [ -f " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " ] && grep -q 'Qcom32 VoLTE' " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " 2>/dev/null; then\n"
                + "  rm -f " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " && sync || true\n"
                + "fi\n"
                + "setprop persist.radio.fallbackmode '' || true\n"
                + "cp " + stageQuoted + "/pp_regconfig_provision_v6 \"$TMP_PROV\"\n"
                + "chmod 0700 \"$TMP_PROV\"\n"
                + "\"$TMP_PROV\" --rollback-all\n"
                + "echo 'ROLLBACK_OK'\n";
    }

    public static String buildRootRestoreRomImsScript() {
        return "set -e\n"
                + passportDeviceGuardLines()
                + "(timeout 8 content call --uri content://org.octolab.qcom32ims.status --method clear_override || true) >/dev/null 2>&1 || true\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op clear_override --es cmd clear_override --include-stopped-packages || true\n"
                + "rm -f /data/user_de/0/com.android.phone/files/carrierconfig-org.octolab.qcom32ims-*.xml "
                + "/data/user_de/0/com.android.phone/files/*override*.xml || true\n"
                + "sync || true\n"
                + "pm uninstall org.octolab.qcom32ims || true\n"
                + "OLD_PR=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "RESTORED_ANY=0\n"
                + "for RPKG in " + ROM_BUNDLED_IMS_PKG + "; do\n"
                + "  if pm path \"$RPKG\" >/dev/null 2>&1; then\n"
                + "    pm enable --user 0 \"$RPKG\" >/dev/null 2>&1 || pm enable \"$RPKG\" >/dev/null 2>&1 || true\n"
                + "    RESTORED_ANY=1\n"
                + "  fi\n"
                + "done\n"
                + "if [ \"$RESTORED_ANY\" = \"1\" ] && [ -n \"$OLD_PR\" ]; then\n"
                + "  I=0\n"
                + "  while [ \"$I\" -lt 24 ]; do\n"
                + "    CUR_PR=$(stat -c %Y /data/system/users/0/package-restrictions.xml 2>/dev/null || true)\n"
                + "    if [ -n \"$CUR_PR\" ] && [ \"$CUR_PR\" != \"$OLD_PR\" ]; then break; fi\n"
                + "    sleep 0.5\n"
                + "    I=$((I + 1))\n"
                + "  done\n"
                + "  sync || true\n"
                + "fi\n"
                + "if [ -f " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " ] && grep -q 'Qcom32 VoLTE' " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " 2>/dev/null; then\n"
                + "  rm -f " + ROM_IMS_SUPERVISOR_DISABLE_FLAG + " && sync || true\n"
                + "fi\n"
                + "echo 'RESTORE_ROM_IMS_OK'\n";
    }

    private static String veniceDeviceGuardLines() {
        return "DEV=$(getprop ro.product.device)\n"
                + "case \"$DEV\" in\n"
                + "  venice) ;;\n"
                + "  *) echo \"ERR_UNVERIFIED_VENICE_DEVICE:$DEV\"; exit 21 ;;\n"
                + "esac\n";
    }

    private static String veniceDeploySafetyGuardLines(boolean allowExperimentalPrivBaseband) {
        String fwCheck = allowExperimentalPrivBaseband
                ? "if ! printf '%s\\n' \"$FW_TXT\" | grep -iqE '^[[:space:]]*build_id[[:space:]]*:[[:space:]]*(AAQ289|AAV985|AAW068|AAQ280|AAQ281)([[:space:]]|$)'; then\n"
                    + "  echo \"ERR_UNVERIFIED_PRIV_FIRMWARE_BUILD_ID:AAQ289 or offline-audited AAV985/AAW068/AAQ280/AAQ281 is required\"; exit 25\n"
                    + "fi\n"
                : "if printf '%s\\n' \"$FW_TXT\" | grep -iqE '^[[:space:]]*build_id[[:space:]]*:[[:space:]]*AAQ289([[:space:]]|$)'; then\n"
                    + "  :\n"
                    + "elif printf '%s\\n' \"$FW_TXT\" | grep -iqE '^[[:space:]]*build_id[[:space:]]*:[[:space:]]*(AAV985|AAW068|AAQ280|AAQ281)([[:space:]]|$)'; then\n"
                    + "  EXP_FW=$(printf '%s\\n' \"$FW_TXT\" | grep -ioE '(AAV985|AAW068|AAQ280|AAQ281)' | head -n 1 | tr 'a-z' 'A-Z')\n"
                    + "  echo \"ERR_EXPERIMENTAL_PRIV_FIRMWARE_BUILD_ID:$EXP_FW\"; exit 25\n"
                    + "else\n"
                    + "  echo \"ERR_UNVERIFIED_PRIV_FIRMWARE_BUILD_ID:AAQ289 is required\"; exit 25\n"
                    + "fi\n";
        return "SIM_ST=$(getprop gsm.sim.state)\n"
                + "case \"$SIM_ST\" in\n"
                + "  *LOADED*) ;;\n"
                + "  *) echo \"ERR_SIM_NOT_LOADED:gsm.sim.state=$SIM_ST\"; exit 22 ;;\n"
                + "esac\n"
                + "BB_VER=$(getprop gsm.version.baseband)\n"
                + "case \"$BB_VER\" in\n"
                + "  *M8994FAAAANAZM*|*BO.2.6*) ;;\n"
                + "  *) echo \"ERR_INCOMPATIBLE_PRIV_BASEBAND:baseband=$BB_VER (Expected AAQ289 MPSS.BO.2.6 / M8994FAAAANAZM)\"; exit 24 ;;\n"
                + "esac\n"
                + "FW_TXT=$(cat /firmware/image/contents.txt /firmware/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true)\n"
                + fwCheck;
    }

    public static String buildVeniceRootDeployScript(String appStagedDir, String backupDir) {
        return buildVeniceRootDeployScript(appStagedDir, backupDir, false);
    }

    public static String buildVeniceRootDeployScript(String appStagedDir, String backupDir, boolean allowExperimentalPrivBaseband) {
        String stageQuoted = quoteSh(appStagedDir);
        String backupQuoted = quoteSh(backupDir);
        return "set -e\n"
                + veniceDeviceGuardLines()
                + testKeysGuardLines()
                + veniceDeploySafetyGuardLines(allowExperimentalPrivBaseband)
                + "TMP_PROV='/data/local/tmp/venice_efs_provision_arm64'\n"
                + "TMP_QMI='/data/local/tmp/venice_qmi_ctl_arm64'\n"
                + "TMP_APK='/data/local/tmp/Qcom32VolteIms.apk'\n"
                + "trap 'rm -f /data/local/tmp/venice_efs_provision_arm64 /data/local/tmp/venice_qmi_ctl_arm64 /data/local/tmp/Qcom32VolteIms.apk' EXIT\n"
                + "mkdir -p " + backupQuoted + "\n"
                + (allowExperimentalPrivBaseband ? rawEfsBackupShellLines(backupQuoted, true) : "")
                + "cp " + stageQuoted + "/venice_efs_provision_arm64 \"$TMP_PROV\"\n"
                + "cp " + stageQuoted + "/venice_qmi_ctl_arm64 \"$TMP_QMI\"\n"
                + "cp " + stageQuoted + "/Qcom32VolteIms.apk \"$TMP_APK\"\n"
                + "chmod 0700 \"$TMP_PROV\" \"$TMP_QMI\"\n"
                + "chmod 0644 \"$TMP_APK\"\n"
                + "\"$TMP_PROV\" --inspect-state > " + backupQuoted + "/venice-efs-inspect-before.txt\n"
                + "\"$TMP_QMI\" --create-ims-profile > " + backupQuoted + "/venice-wds-profile.txt\n"
                + "\"$TMP_QMI\" --dsd-set-ims-apn > " + backupQuoted + "/venice-dsd-apn.txt\n"
                + "\"$TMP_PROV\" --provision-venice-volte > " + backupQuoted + "/venice-efs-provision.txt\n"
                + "cat " + backupQuoted + "/venice-efs-provision.txt\n"
                + "pm install -r \"$TMP_APK\"\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --ez reboot_required true --include-stopped-packages\n"
                + "echo 'DEPLOY_VENICE_VOLTE_AND_APK_OK'\n";
    }

    public static String buildVeniceRootUpgradeApkScript(String appStagedDir) {
        String stageQuoted = quoteSh(appStagedDir);
        return "set -e\n"
                + veniceDeviceGuardLines()
                + testKeysGuardLines()
                + "TMP_APK='/data/local/tmp/Qcom32VolteIms.apk'\n"
                + "trap 'rm -f /data/local/tmp/Qcom32VolteIms.apk' EXIT\n"
                + "cp " + stageQuoted + "/Qcom32VolteIms.apk \"$TMP_APK\"\n"
                + "chmod 0644 \"$TMP_APK\"\n"
                + "pm install -r \"$TMP_APK\"\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op apply_override --es cmd apply_override --include-stopped-packages\n"
                + "echo 'UPGRADE_VENICE_APK_OK'\n";
    }

    public static String buildVeniceRootRollbackScript(String appStagedDir) {
        String stageQuoted = quoteSh(appStagedDir);
        return "set -e\n"
                + veniceDeviceGuardLines()
                + "TMP_PROV='/data/local/tmp/venice_efs_provision_arm64'\n"
                + "TMP_QMI='/data/local/tmp/venice_qmi_ctl_arm64'\n"
                + "trap 'rm -f /data/local/tmp/venice_efs_provision_arm64 /data/local/tmp/venice_qmi_ctl_arm64' EXIT\n"
                + "am broadcast -n org.octolab.qcom32ims/.VolteAdminReceiver "
                + "-a org.octolab.qcom32ims.ACTION_ADMIN --es op clear_override --es cmd clear_override --include-stopped-packages || true\n"
                + "sleep 1\n"
                + "rm -f /data/user_de/0/com.android.phone/files/carrierconfig-org.octolab.qcom32ims-*.xml "
                + "/data/user_de/0/com.android.phone/files/*override*.xml || true\n"
                + "sync || true\n"
                + "pm uninstall org.octolab.qcom32ims || true\n"
                + "cp " + stageQuoted + "/venice_efs_provision_arm64 \"$TMP_PROV\"\n"
                + "cp " + stageQuoted + "/venice_qmi_ctl_arm64 \"$TMP_QMI\"\n"
                + "chmod 0700 \"$TMP_PROV\" \"$TMP_QMI\"\n"
                + "\"$TMP_QMI\" --delete-ims-profile || true\n"
                + "\"$TMP_PROV\" --rollback-venice-volte\n"
                + "echo 'ROLLBACK_VENICE_OK'\n";
    }

    public static byte[] utf8Bytes(String s) {
        return s.getBytes(StandardCharsets.UTF_8);
    }
}
