package org.octolab.qcom32volte;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.telephony.TelephonyManager;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Companion on-device status & Magisk Root manager UI for the Qcom32 VoLTE Android 11 / 12 IMS Stack.
 * First verified modem EFS profile: BlackBerry Passport (wolverine / MSM8974 / LineageOS 18.1 / 19.1).
 */
public final class MainActivity extends Activity {
    private static final int COLOR_CANVAS = Color.parseColor("#F4F5F0");
    private static final int COLOR_SURFACE = Color.parseColor("#FCFCF8");
    private static final int COLOR_TEXT = Color.parseColor("#202923");
    private static final int COLOR_MUTED = Color.parseColor("#657068");
    private static final int COLOR_LINE = Color.parseColor("#D7DDD4");
    private static final int COLOR_ACCENT = Color.parseColor("#2E654D");
    private static final int COLOR_DANGER = Color.parseColor("#984B3E");

    private static final String[] BUNDLED_ASSET_NAMES = new String[]{
            "pp_regconfig_provision_v6",
            "libimsa_probe.so",
            "venice_efs_provision_arm64",
            "venice_diag_inspect_arm64",
            "venice_qmi_ctl_arm64",
            "libimsa_probe_arm64.so",
            "Qcom32VolteIms.apk"
    };

    private static final class ProviderStatusResult {
        final Bundle bundle;
        final String packageName;
        final boolean romBundled;

        ProviderStatusResult(Bundle bundle, String packageName, boolean romBundled) {
            this.bundle = bundle;
            this.packageName = packageName;
            this.romBundled = romBundled;
        }
    }

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private boolean englishMode = false;
    private boolean busy = false;
    private volatile boolean romBundledImsDetected = false;
    private volatile boolean romOfficialSystemDetected = false;
    private volatile boolean romBundledImsDisabled = false;
    private volatile String installedImsVerShort = "";

    private TextView titleView;
    private TextView subtitleView;
    private Button langButton;
    private TextView statusBadgeView;
    private TextView statusDetailsView;
    private TextView logView;
    private TextView licenseNoteView;
    private Button refreshButton;
    private Button readinessButton;
    private Button deployButton;
    private Button upgradeButton;
    private Button rollbackButton;
    private Button copyButton;
    private String lastSanitizedReport = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        englishMode = !Locale.getDefault().getLanguage().toLowerCase(Locale.ROOT).startsWith("zh");
        romBundledImsDetected = isRomBundledImsActive();
        romOfficialSystemDetected = isOfficialImsSystemPreinstalled();
        romBundledImsDisabled = isRomBundledImsDisabled() && !romBundledImsDetected;
        buildResponsiveUi();
        refreshLabels();
        runCheckStatus();
    }

    private boolean isRomBundledImsActive() {
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(VolteManagerLogic.ROM_BUNDLED_IMS_PKG, 0);
            return pi.applicationInfo == null || pi.applicationInfo.enabled;
        } catch (PackageManager.NameNotFoundException ignored) {
            return false;
        }
    }

    private boolean isRomBundledImsDisabled() {
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(VolteManagerLogic.ROM_BUNDLED_IMS_PKG, 0);
            return pi.applicationInfo != null && !pi.applicationInfo.enabled;
        } catch (PackageManager.NameNotFoundException ignored) {
            return false;
        }
    }

    private boolean isOfficialImsSystemPreinstalled() {
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(VolteManagerLogic.IMS_PKG, 0);
            return pi.applicationInfo != null
                    && VolteManagerLogic.isSystemPreinstalledPackagePath(pi.applicationInfo.sourceDir);
        } catch (PackageManager.NameNotFoundException ignored) {
            return false;
        }
    }

    private boolean isRomTestKeys() {
        return Build.TAGS == null || Build.TAGS.isEmpty()
                || Build.TAGS.toLowerCase(Locale.ROOT).contains("test-keys");
    }

    @Override
    protected void onDestroy() {
        worker.shutdownNow();
        super.onDestroy();
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private GradientDrawable roundedBox(int fill, int stroke, int radiusDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fill);
        gd.setCornerRadius(dp(radiusDp));
        gd.setStroke(dp(1), stroke);
        return gd;
    }

    private Button createActionButton(String label, boolean primary, boolean danger) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        int padV = dp(12);
        int padH = dp(16);
        b.setPadding(padH, padV, padH, padV);
        if (primary) {
            b.setTextColor(Color.WHITE);
            b.setBackground(roundedBox(COLOR_ACCENT, COLOR_ACCENT, 4));
        } else if (danger) {
            b.setTextColor(COLOR_DANGER);
            b.setBackground(roundedBox(COLOR_SURFACE, COLOR_DANGER, 4));
        } else {
            b.setTextColor(COLOR_TEXT);
            b.setBackground(roundedBox(COLOR_SURFACE, COLOR_LINE, 4));
        }
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(10);
        b.setLayoutParams(lp);
        b.setText(label);
        return b;
    }

    private void buildResponsiveUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(COLOR_CANVAS);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(18);
        root.setPadding(pad, pad, pad, pad);

        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams titleLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        titleCol.setLayoutParams(titleLp);

        titleView = new TextView(this);
        titleView.setTextColor(COLOR_TEXT);
        titleView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        titleView.setTypeface(Typeface.DEFAULT_BOLD);
        titleCol.addView(titleView);

        subtitleView = new TextView(this);
        subtitleView.setTextColor(COLOR_MUTED);
        subtitleView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        titleCol.addView(subtitleView);

        langButton = new Button(this);
        langButton.setAllCaps(false);
        langButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        langButton.setTextColor(COLOR_ACCENT);
        langButton.setBackground(roundedBox(COLOR_SURFACE, COLOR_LINE, 4));
        langButton.setPadding(dp(12), dp(6), dp(12), dp(6));
        langButton.setOnClickListener(v -> {
            englishMode = !englishMode;
            refreshLabels();
            runCheckStatus();
        });

        header.addView(titleCol);
        header.addView(langButton);
        root.addView(header);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(roundedBox(COLOR_SURFACE, COLOR_LINE, 6));
        card.setPadding(dp(16), dp(14), dp(16), dp(14));
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cardLp.topMargin = dp(14);
        cardLp.bottomMargin = dp(14);
        card.setLayoutParams(cardLp);

        statusBadgeView = new TextView(this);
        statusBadgeView.setTextColor(COLOR_ACCENT);
        statusBadgeView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        statusBadgeView.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(statusBadgeView);

        statusDetailsView = new TextView(this);
        statusDetailsView.setTextColor(COLOR_TEXT);
        statusDetailsView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        statusDetailsView.setTypeface(Typeface.MONOSPACE);
        LinearLayout.LayoutParams detLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        detLp.topMargin = dp(8);
        statusDetailsView.setLayoutParams(detLp);
        card.addView(statusDetailsView);
        root.addView(card);

        refreshButton = createActionButton("", false, false);
        refreshButton.setOnClickListener(v -> runCheckStatus());
        root.addView(refreshButton);

        readinessButton = createActionButton("", false, false);
        readinessButton.setOnClickListener(v -> runReadOnlyPortingCheck());
        root.addView(readinessButton);

        deployButton = createActionButton("", true, false);
        deployButton.setOnClickListener(v -> confirmAndRunDeploy());
        root.addView(deployButton);

        upgradeButton = createActionButton("", false, false);
        upgradeButton.setOnClickListener(v -> confirmAndRunUpgrade());
        root.addView(upgradeButton);

        rollbackButton = createActionButton("", false, true);
        rollbackButton.setOnClickListener(v -> confirmAndRunRollback());
        root.addView(rollbackButton);

        copyButton = createActionButton("", false, false);
        copyButton.setOnClickListener(v -> copyReportToClipboard());
        root.addView(copyButton);

        logView = new TextView(this);
        logView.setTextColor(COLOR_MUTED);
        logView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        logView.setTypeface(Typeface.MONOSPACE);
        logView.setBackground(roundedBox(COLOR_SURFACE, COLOR_LINE, 6));
        logView.setPadding(dp(14), dp(12), dp(14), dp(12));
        root.addView(logView);

        licenseNoteView = new TextView(this);
        licenseNoteView.setTextColor(COLOR_MUTED);
        licenseNoteView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        LinearLayout.LayoutParams licLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        licLp.topMargin = dp(10);
        licenseNoteView.setLayoutParams(licLp);
        root.addView(licenseNoteView);

        scroll.addView(root);
        setContentView(scroll);
        setBusy(false);
    }

    private void refreshLabels() {
        boolean isVenice = VolteManagerLogic.isPrivVeniceIdentity(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        boolean isExpPassport = VolteManagerLogic.isExperimentalPassportEdition(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        boolean hasRomBuiltIn = romBundledImsDetected || romOfficialSystemDetected;
        String targetVer = VolteManagerLogic.TARGET_IMS_SHORT;
        if (englishMode) {
            titleView.setText("Qcom VoLTE Phone Helper");
            subtitleView.setText("OCTOLAB · 32/64-Bit · Android 11 / 12 · Service " + targetVer);
            langButton.setText("中文");
            refreshButton.setText("Check VoLTE & SIM Status");
            readinessButton.setText("Device Check & Porting Guide (Read-Only)");
            deployButton.setText(hasRomBuiltIn
                    ? (isExpPassport ? "Enable Modem / Official (Experimental · Root)" : "Enable Modem / Switch to Official (Root)")
                    : (isVenice
                        ? "Enable VoLTE (Priv venice · Root)"
                        : (isExpPassport ? "Enable VoLTE (Passport Experimental · Root)" : "Enable VoLTE (Passport wolverine · Root)")));
            if (romBundledImsDetected) {
                upgradeButton.setText("Switch Smoothly to Official " + targetVer + " (No Modem Changes)");
            } else if (romBundledImsDisabled) {
                upgradeButton.setText("Update Official / Switch Back to ROM Built-In");
            } else {
                upgradeButton.setText("Update VoLTE Service " + targetVer + " (No Modem Changes)");
            }
            rollbackButton.setText("Uninstall & Reset Modem VoLTE");
            copyButton.setText("Copy Redacted Report");
            licenseNoteView.setText("Source-available: PolyForm Noncommercial 1.0.0; commercial license: octoooo@octoooo.com");
        } else {
            titleView.setText("Qcom VoLTE 手机端助手");
            subtitleView.setText("OCTOLAB · 高通 32/64 位 · Android 11 / 12 · 服务 " + targetVer);
            langButton.setText("English");
            refreshButton.setText("检查当前 VoLTE 与手机卡状态");
            readinessButton.setText("机型识别与适配指引（只读体检）");
            deployButton.setText(hasRomBuiltIn
                    ? (isExpPassport ? "开启基带 / 官方新版（实验版 · 需 Root）" : "开启基带 / 切换官方新版（需 Root）")
                    : (isVenice
                        ? "一键开启 VoLTE（Priv venice · 需 Root）"
                        : (isExpPassport ? "一键开启 VoLTE（Passport 实验版 · 需 Root）" : "一键开启 VoLTE（Passport wolverine · 需 Root）")));
            if (romBundledImsDetected) {
                upgradeButton.setText("平滑升级到官方 " + targetVer + "（不动基带）");
            } else if (romBundledImsDisabled) {
                upgradeButton.setText("升级官方版 / 切回系统内置（不动基带）");
            } else {
                upgradeButton.setText("升级 VoLTE 服务 " + targetVer + "（不动基带）");
            }
            rollbackButton.setText("卸载并清理基带设置");
            copyButton.setText("复制脱敏诊断报告");
            licenseNoteView.setText("源码可见：PolyForm Noncommercial 1.0.0（个人非商用免费）；商业授权：octoooo@octoooo.com");
        }
    }

    private void setBusy(boolean isBusy) {
        busy = isBusy;
        refreshButton.setEnabled(!isBusy);
        readinessButton.setEnabled(!isBusy);
        String deployMode = (romBundledImsDetected || romOfficialSystemDetected) ? "deploy_efs_only" : "deploy";
        String upgradeMode = romBundledImsDetected
                ? "upgrade_replace"
                : (romBundledImsDisabled ? "restore_rom_ims" : "upgrade");
        deployButton.setEnabled(!isBusy && VolteManagerLogic.isRootOperationAllowed(
                deployMode, Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT, romBundledImsDetected, true));
        upgradeButton.setEnabled(!isBusy && VolteManagerLogic.isRootOperationAllowed(
                upgradeMode, Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT, romBundledImsDetected, true));
        rollbackButton.setEnabled(!isBusy && VolteManagerLogic.isRootOperationAllowed(
                "rollback", Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT, romBundledImsDetected, true));
        copyButton.setEnabled(!isBusy);
    }

    private void runCheckStatus() {
        if (busy) return;
        setBusy(true);
        statusBadgeView.setText(englishMode ? "Checking device & IMS state..." : "正在读取设备与 IMS 状态…");
        final boolean stageForTest = getIntent() != null
                && getIntent().getBooleanExtra("stage_assets_for_test", false);
        worker.execute(() -> {
            String model = Build.MODEL;
            String device = Build.DEVICE;
            int sdk = Build.VERSION.SDK_INT;
            String simNum = readLocalSimOperator();
            String netType = readSystemProp("gsm.network.type");
            String simStateProp = readSystemProp("gsm.sim.state");
            String basebandProp = readSystemProp("gsm.version.baseband");
            boolean airplaneMode = false;
            try {
                airplaneMode = android.provider.Settings.Global.getInt(
                        getContentResolver(), android.provider.Settings.Global.AIRPLANE_MODE_ON, 0) != 0;
            } catch (Exception ignored) {}

            boolean imsInstalled = false;
            String imsPkgName = "";
            String imsVer = null;
            boolean hasRomBundledIms = isRomBundledImsActive();
            for (String pkgName : new String[]{
                    VolteManagerLogic.IMS_PKG,
                    VolteManagerLogic.LEGACY_IMS_PKG,
                    VolteManagerLogic.ROM_BUNDLED_IMS_PKG}) {
                try {
                    PackageInfo pi = getPackageManager().getPackageInfo(pkgName, 0);
                    if (pi.applicationInfo != null && !pi.applicationInfo.enabled) {
                        continue;
                    }
                    imsInstalled = true;
                    imsPkgName = pkgName;
                    imsVer = pi.versionName;
                    break;
                } catch (PackageManager.NameNotFoundException ignored) {}
            }

            boolean assetsVerified = false;
            String stagedTestNote = "";
            try {
                if (stageForTest) {
                    File stagedDir = stageVerifiedAssets();
                    assetsVerified = stagedDir.isDirectory();
                    stagedTestNote = "STAGED_PAYLOADS_OK=" + assetsVerified + "\n";
                } else {
                    assetsVerified = verifyBundledAssetsOnly();
                }
            } catch (Exception e) {
                stagedTestNote = "ASSET_VERIFY_ERR=" + e.getClass().getSimpleName() + "\n";
            }

            boolean suOk = checkSuAvailable();
            String svcDump = imsInstalled
                    ? ("package=" + imsPkgName + "\nversion=" + imsVer
                        + (VolteManagerLogic.ROM_BUNDLED_IMS_PKG.equals(imsPkgName) ? "\nimsOrigin=rom_bundled" : ""))
                    : "";
            String qmiOut = "";
            String phoneDump = "";

            String notifyKind = "Auto (Boot / SIM Swap)";
            ProviderStatusResult providerRes = queryReadOnlyStatusProvider();
            if (providerRes != null && providerRes.bundle != null) {
                Bundle providerStatus = providerRes.bundle;
                String nk = providerStatus.getString("notification_kind", "");
                if (!nk.isEmpty() && !"NONE".equals(nk)) {
                    notifyKind = nk;
                }
                imsInstalled = true;
                imsPkgName = providerRes.packageName;
                if (providerRes.romBundled) {
                    hasRomBundledIms = true;
                }
                String pv = providerStatus.getString("version");
                if (pv != null && !pv.isEmpty()) {
                    imsVer = pv;
                }
                String pSim = providerStatus.getString("sim_operator", "");
                if (!pSim.isEmpty()) {
                    simNum = pSim;
                }
                String pNet = providerStatus.getString("network_type", "");
                if (!pNet.isEmpty()) {
                    netType = pNet;
                }
                String pSimSt = providerStatus.getString("sim_state", "");
                if (simStateProp.isEmpty() && !pSimSt.isEmpty()) {
                    simStateProp = pSimSt;
                }
                String pBb = providerStatus.getString("baseband", "");
                if (basebandProp.isEmpty() && !pBb.isEmpty()) {
                    basebandProp = pBb;
                }
                boolean rilConn = providerStatus.getBoolean("ril_connected", false);
                boolean voiceReady = providerStatus.getBoolean("voice_ims_ready", false);
                boolean featReady = providerStatus.getBoolean("feature_ready", false);
                int pubReg = providerStatus.getInt("published_framework_reg", -1);
                svcDump = "QCOM32_VOLTE_IMS_V1\n"
                        + "package=" + imsPkgName + "\n"
                        + (providerRes.romBundled ? "imsOrigin=rom_bundled\n" : "")
                        + "version=" + (imsVer != null ? imsVer : "unknown") + "\n"
                        + "rilConnected=" + rilConn + "\n"
                        + "voiceImsReady=" + voiceReady + "\n"
                        + "featureReadyCalled=" + featReady + "\n"
                        + "publishedFrameworkReg=" + pubReg;
                qmiOut = "pdp_connected=" + providerStatus.getInt("pdp_connected", -1)
                        + " reg_status=" + providerStatus.getInt("reg_status", -1)
                        + " legacy_reg=" + providerStatus.getInt("legacy_reg", -1)
                        + " voip=" + providerStatus.getInt("voip", -1)
                        + " voip_rat=" + providerStatus.getInt("voip_rat", -1)
                        + " test_mode=" + providerStatus.getInt("test_mode", -1);
                if (pubReg == 1) {
                    phoneDump = "mImsRegistered=true";
                }
            } else if (suOk) {
                svcDump = execRoot("dumpsys activity service org.octolab.qcom32ims/.Qcom32VolteImsService --qmi-probe || true")
                        + "\n" + svcDump;
                phoneDump = execRoot("dumpsys activity service com.android.phone/.TelephonyDebugService | grep -E 'mImsRegistered=' | head -n 4 || true");
                try {
                    File staged = stageVerifiedAssets();
                    String primaryAbi = (Build.SUPPORTED_ABIS != null && Build.SUPPORTED_ABIS.length > 0)
                            ? Build.SUPPORTED_ABIS[0] : Build.CPU_ABI;
                    String probeAsset = VolteManagerLogic.selectProbeAssetName(model, device, sdk, primaryAbi);
                    String probePath = new File(staged, probeAsset).getAbsolutePath();
                    qmiOut = execRoot("cp " + VolteManagerLogic.quoteSh(probePath) + " /data/local/tmp/pp_imsa_probe && chmod 0700 /data/local/tmp/pp_imsa_probe && /data/local/tmp/pp_imsa_probe --probe-all; rm -f /data/local/tmp/pp_imsa_probe");
                } catch (Exception e) {
                    qmiOut = "probe_error=" + e.getMessage();
                }
            }
            boolean hasRomOfficialSystem = isOfficialImsSystemPreinstalled();
            boolean hasRomDisabled = isRomBundledImsDisabled() && !hasRomBundledIms;
            romBundledImsDetected = hasRomBundledIms;
            romOfficialSystemDetected = hasRomOfficialSystem;
            romBundledImsDisabled = hasRomDisabled;
            installedImsVerShort = VolteManagerLogic.formatShortImsVersion(imsVer);

            VolteManagerLogic.StatusSnapshot snap = VolteManagerLogic.parseStatusSummary(
                    model, device, sdk, suOk, svcDump, qmiOut, phoneDump, simNum, netType, simStateProp, airplaneMode);
            String boardPlatform = readSystemProp("ro.board.platform");
            String cpuAbi = (Build.SUPPORTED_ABIS != null && Build.SUPPORTED_ABIS.length > 0)
                    ? Build.SUPPORTED_ABIS[0] : Build.CPU_ABI;
            VolteManagerLogic.DeviceCatalogMatch catMatch = VolteManagerLogic.identifyDeviceCatalog(
                    Build.BRAND, model, device, boardPlatform, cpuAbi, sdk, Build.TAGS);
            String radioHint = "";
            if (VolteManagerLogic.isPassportFamilyIdentity(model, device, sdk)
                    && !airplaneMode && "LOADED".equals(simStateProp) && basebandProp.isEmpty()
                    && (netType.isEmpty() || "UNKNOWN".equalsIgnoreCase(netType))) {
                radioHint = englishMode
                        ? "SIM loaded; runtime baseband missing. Use the desktop read-only radio check.\n"
                        : "SIM 已加载，运行时基带版本为空。请用桌面只读体检确认蜂窝状态。\n";
            }

            String imsApkLine;
            if (!snap.imsServicePresent) {
                imsApkLine = "Not installed";
            } else if (hasRomOfficialSystem && !snap.romBundledIms) {
                imsApkLine = "ROM-integrated official (" + snap.imsPackageName + " · " + snap.imsServiceVersion + ")";
            } else if (snap.romBundledIms) {
                imsApkLine = "ROM built-in (" + snap.imsPackageName + " · " + snap.imsServiceVersion + ")";
            } else if (hasRomDisabled) {
                imsApkLine = "Official (" + snap.imsPackageName + " · " + snap.imsServiceVersion + "; ROM built-in paused)";
            } else {
                imsApkLine = "Installed (" + snap.imsPackageName + " · " + snap.imsServiceVersion + ")";
            }

            String details = "Model / Device : " + model + " (" + device + ", SDK " + sdk + ")\n"
                    + "Catalog Family : " + (englishMode ? catMatch.displayNameEn : catMatch.displayNameZh) + "\n"
                    + "Device Profile : " + snap.matchedProfileId + "\n"
                    + "Baseband / SIM : " + (basebandProp.isEmpty() ? "unknown" : basebandProp)
                    + " | sim_state=" + (simStateProp.isEmpty() ? "<empty>" : simStateProp) + "\n"
                    + "SIM / Network  : " + snap.carrierSummary + "\n"
                    + radioHint
                    + "Local Root (su): " + (snap.suAvailable ? "YES (UID 0)" : "NO (Use PC ADB Root tool)") + "\n"
                    + "Bundled Assets : " + (assetsVerified ? "Verified (7 payloads SHA-256 OK)" : "Unverified") + "\n"
                    + "ImsService APK : " + imsApkLine + "\n"
                    + "rild_ims0 Link : " + (snap.telemetryAvailable ? String.valueOf(snap.rilConnected) : "Requires su / PC") + "\n"
                    + "QMI_IMSA VoIP  : " + (snap.telemetryAvailable ? String.valueOf(snap.qmiRegistered) : "Requires su / PC") + "\n"
                    + "Framework IMS  : " + (snap.telemetryAvailable ? String.valueOf(snap.frameworkRegistered) : "Requires su / PC") + "\n"
                    + "System Alerts  : " + notifyKind;

            String rawLog = "[Sanitized Diagnostic Log]\n"
                    + details + "\n"
                    + stagedTestNote
                    + (!qmiOut.isEmpty() ? ("QMI: " + qmiOut.trim() + "\n") : "")
                    + (!phoneDump.isEmpty() ? ("Phone: " + phoneDump.trim() + "\n") : "");
            String cleanLog = VolteManagerLogic.redactSensitiveDigits(rawLog);

            String uiHeadline = englishMode ? snap.headlineEn : snap.headlineZh;
            if (!snap.radioUnavailable && !VolteManagerLogic.isExperimentalPassportEdition(model, device, sdk)) {
                String vTag = installedImsVerShort.isEmpty() ? "" : (" v" + installedImsVerShort);
                if (hasRomOfficialSystem && !snap.romBundledIms) {
                    if (snap.volteHealthy) {
                        uiHeadline = englishMode
                                ? ("ROM-integrated official VoLTE" + vTag + " is active — no action needed")
                                : ("系统已原生集成官方 VoLTE" + vTag + "，运行正常，无需重复操作");
                    } else {
                        uiHeadline = englishMode
                                ? ("ROM natively includes official VoLTE" + vTag + " — tap below to enable modem VoLTE")
                                : ("系统已原生集成官方 VoLTE" + vTag + "，若尚未通话可点下方仅开启基带");
                    }
                } else if (hasRomDisabled && snap.volteHealthy) {
                    uiHeadline = englishMode
                            ? ("Running official VoLTE" + vTag + " (ROM built-in paused, switch back anytime)")
                            : ("当前运行官方 VoLTE" + vTag + "（系统内置版已暂停，随时可不动基带切回）");
                }
            }
            final boolean isExpPassportNow = VolteManagerLogic.isExperimentalPassportEdition(model, device, sdk);
            final String finalHeadline = isExpPassportNow
                    ? (snap.volteHealthy
                        ? (englishMode
                            ? "EXPERIMENTAL · VoLTE Active (" + device + ")"
                            : "实验版 · VoLTE 已激活就绪（" + device + "）")
                        : "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证 · Confirm before write"
                            + (snap.radioUnavailable ? "\n" + uiHeadline : ""))
                    : uiHeadline;

            runOnUiThread(() -> {
                statusBadgeView.setText(finalHeadline);
                statusBadgeView.setTextColor(snap.radioUnavailable ? COLOR_DANGER
                        : (snap.volteHealthy ? COLOR_ACCENT : COLOR_TEXT));
                statusDetailsView.setText(details);
                logView.setText(cleanLog);
                lastSanitizedReport = cleanLog;
                refreshLabels();
                setBusy(false);
            });
        });
    }

    private void runReadOnlyPortingCheck() {
        if (busy) return;
        setBusy(true);
        statusBadgeView.setText(englishMode
                ? "Running 100% read-only 4-Gate readiness check..."
                : "正在执行 100% 只读四门禁适配体检（零基带写入）…");
        worker.execute(() -> {
            String brand = Build.BRAND;
            String model = Build.MODEL;
            String device = Build.DEVICE;
            int sdk = Build.VERSION.SDK_INT;
            String boardPlatform = readSystemProp("ro.board.platform");
            String cpuAbi = (Build.SUPPORTED_ABIS != null && Build.SUPPORTED_ABIS.length > 0)
                    ? Build.SUPPORTED_ABIS[0] : Build.CPU_ABI;
            String selinux = readSelinuxMode();
            boolean suOk = checkSuAvailable();
            boolean rildPresent = new File("/dev/socket/qmux_radio/rild_ims0").exists()
                    || (suOk && execRootQuiet("test -S /dev/socket/qmux_radio/rild_ims0 && echo YES || echo NO").contains("YES"));
            boolean diagPresent = new File("/dev/diag").exists()
                    || (suOk && execRootQuiet("test -c /dev/diag && echo YES || echo NO").contains("YES"));
            boolean audioOk = readAudioMarkersPresent(suOk);
            Boolean modemIms = null;
            String fwContents = "";
            if (suOk) {
                String hit = execRootQuiet(
                        "grep -a -l 'qp_ims_reg_config' /firmware/image/modem* /vendor/firmware_mnt/image/modem* 2>/dev/null | head -n 1 || true");
                modemIms = !hit.trim().isEmpty();
                fwContents = execRootQuiet(
                        "cat /firmware/IMAGE/CONTENTS.TXT /firmware/image/contents.txt /vendor/firmware_mnt/IMAGE/CONTENTS.TXT /vendor/firmware_mnt/image/contents.txt 2>/dev/null || true");
            }
            String basebandProp = readSystemProp("gsm.version.baseband");
            StringBuilder daemonSb = new StringBuilder();
            for (String svc : new String[]{"imsqmidaemon", "imsdatadaemon", "ims_rtp_daemon", "imscmservice"}) {
                String st = readSystemProp("init.svc." + svc);
                if (!st.isEmpty()) {
                    if (daemonSb.length() > 0) daemonSb.append(", ");
                    daemonSb.append(svc).append('=').append(st);
                }
            }
            for (String prop : new String[]{"sys.ims.QMI_DAEMON_STATUS", "sys.ims.DATA_DAEMON_STATUS"}) {
                String val = readSystemProp(prop);
                if ("1".equals(val)) {
                    if (daemonSb.length() > 0) daemonSb.append(", ");
                    daemonSb.append(prop).append("=1");
                }
            }

            String romBundledPkg = isRomBundledImsActive() ? VolteManagerLogic.ROM_BUNDLED_IMS_PKG : "";
            romBundledImsDetected = !romBundledPkg.isEmpty();

            String report = VolteManagerLogic.buildReadOnlyPortingReport(
                    brand, model, device, boardPlatform, cpuAbi, sdk, Build.TAGS,
                    selinux, suOk, rildPresent, diagPresent, audioOk, modemIms, englishMode,
                    basebandProp, fwContents, daemonSb.toString(), romBundledPkg);
            String cleanReport = VolteManagerLogic.redactSensitiveDigits(report);
            VolteManagerLogic.DeviceCatalogMatch match = VolteManagerLogic.identifyDeviceCatalog(
                    brand, model, device, boardPlatform, cpuAbi, sdk, Build.TAGS);

            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) return;
                statusBadgeView.setText((englishMode ? match.displayNameEn : match.displayNameZh) + " · " + match.route);
                statusBadgeView.setTextColor(
                        ("VERIFIED_PASSPORT_READY".equals(match.route) || "VERIFIED_PRIV_READY".equals(match.route))
                                ? COLOR_ACCENT : COLOR_TEXT);
                logView.setText(cleanReport);
                lastSanitizedReport = cleanReport;
                setBusy(false);

                new AlertDialog.Builder(this)
                        .setTitle(englishMode
                                ? "Read-Only Readiness & AI Self-Adaptation"
                                : "多机型只读体检与 AI + GitHub 自助适配")
                        .setMessage(cleanReport)
                        .setPositiveButton(englishMode ? "Copy Report & AI Prompt" : "复制报告与 AI 提示词",
                                (d, w) -> copyReportToClipboard())
                        .setNeutralButton(englishMode ? "Open GitHub Repo" : "打开 GitHub 仓库", (d, w) -> {
                            try {
                                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(VolteManagerLogic.GITHUB_REPO_URL)));
                            } catch (Exception ignored) {}
                        })
                        .setNegativeButton(englishMode ? "Close" : "关闭", null)
                        .show();
            });
        });
    }

    private void showExperimentalTypedConfirmationDialog(
            String title, String message, Runnable onConfirmed) {
        if (isFinishing() || isDestroyed()) return;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(16);
        box.setPadding(pad, dp(8), pad, dp(4));

        TextView msgTv = new TextView(this);
        msgTv.setText(message);
        msgTv.setTextColor(COLOR_TEXT);
        msgTv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        box.addView(msgTv);

        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setHint(VolteManagerLogic.EXPERIMENTAL_CONFIRMATION);
        input.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        input.setTypeface(Typeface.MONOSPACE);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(10);
        input.setLayoutParams(lp);
        box.addView(input);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(box);

        new AlertDialog.Builder(this)
                .setTitle(title)
                .setView(scroll)
                .setPositiveButton(englishMode ? "Back Up EFS & Proceed" : "先自动备份 EFS 并继续", (d, w) -> {
                    String typed = input.getText() != null ? input.getText().toString() : "";
                    if (!VolteManagerLogic.isExperimentalConfirmationValid(typed)) {
                        Toast.makeText(
                                this,
                                englishMode
                                        ? "Confirmation phrase mismatch; cancelled with ZERO modem writes."
                                        : "确认口令不匹配，已安全取消（未改动基带）。",
                                Toast.LENGTH_LONG).show();
                        return;
                    }
                    onConfirmed.run();
                })
                .setNegativeButton(englishMode ? "Cancel" : "取消", null)
                .show();
    }

    private void confirmExperimentalPassportDeploy(String deployMode) {
        String title = englishMode
                ? "Experimental Passport Edition (" + Build.DEVICE + ")"
                : "Passport 实验版本确认（" + Build.DEVICE + "）";
        String msg = englishMode
                ? "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE.\n"
                + "Your Passport edition (" + Build.DEVICE + ") shares the unified wseries AAB982 modem, "
                + "but only wolverine (SQW100-1) has completed full hardware verification.\n\n"
                + "Safety protection: before ANY modem EFS write, this app will automatically back up raw "
                + "modemst1 / modemst2 / fsg partitions with SHA-256 (copying to /sdcard/Download/QcomVolte-EFS-Backup-*). "
                + "Copy that folder off your phone!\n\n"
                + "Type the exact phrase below to proceed:\n"
                + VolteManagerLogic.EXPERIMENTAL_CONFIRMATION
                : "实验性，未经真机验证（当前代号：" + Build.DEVICE + "）。\n"
                + "银色版（oslo）等同系 Passport 共享统一 wseries AAB982 基带，但完整真机实测仅覆盖黑版 wolverine。\n\n"
                + "安全兜底：写入任何基带 EFS 前，将自动先对 modemst1 / modemst2 / fsg 原始分区做 SHA-256 备份（并复制一份到 /sdcard/Download/QcomVolte-EFS-Backup-*，请务必拷出手机保存）。\n\n"
                + "如确认测试，请完整输入下方口令：\n"
                + VolteManagerLogic.EXPERIMENTAL_CONFIRMATION;
        showExperimentalTypedConfirmationDialog(title, msg, () -> executeRootOperation(deployMode, true));
    }

    private void confirmExperimentalPrivBasebandDeploy(String fwBuildId) {
        String title = englishMode
                ? "Offline-Audited Priv Baseband (" + fwBuildId + ")"
                : "Priv 同分支基带实验确认（" + fwBuildId + "）";
        String msg = englishMode
                ? "EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE.\n"
                + "Detected Priv MPSS.BO.2.6.2.C2 firmware " + fwBuildId + ". "
                + "Offline binary audit confirmed identical SW_DEFAULT/HW_DEFAULT MCFG and core VoLTE subsystems vs verified AAQ289 — you do NOT need to downgrade.\n\n"
                + "Safety protection: before ANY modem write, this app will automatically back up raw "
                + "modemst1 / modemst2 / fsg / fsc (and optional partitions) with SHA-256 to /sdcard/Download/QcomVolte-EFS-Backup-*. "
                + "Copy that folder off your phone!\n\n"
                + "Type the exact phrase below to proceed:\n"
                + VolteManagerLogic.EXPERIMENTAL_CONFIRMATION
                : "实验性，未经真机验证：检测到 Priv 同分支基带 " + fwBuildId + "。\n"
                + "离线二进制比对已确认其内置 SW_DEFAULT/HW_DEFAULT MCFG 与核心 VoLTE 子系统与已实测 AAQ289 一致，无需降刷 AAQ289。\n\n"
                + "安全兜底：写入任何基带 EFS 前，将自动先对 modemst1 / modemst2 / fsg / fsc 等原始分区做 SHA-256 备份并保存到 /sdcard/Download/QcomVolte-EFS-Backup-*（请务必拷出手机保存）。\n\n"
                + "如确认测试，请完整输入下方口令：\n"
                + VolteManagerLogic.EXPERIMENTAL_CONFIRMATION;
        showExperimentalTypedConfirmationDialog(title, msg, () -> executeRootOperation("deploy", true));
    }

    private void confirmAndRunDeploy() {
        if (busy || isFinishing() || isDestroyed()) return;
        String targetVer = VolteManagerLogic.TARGET_IMS_SHORT;
        boolean isExpPassport = VolteManagerLogic.isExperimentalPassportEdition(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        if (romBundledImsDetected || romOfficialSystemDetected) {
            boolean canReplace = isRomTestKeys();
            String verSuffix = installedImsVerShort.isEmpty() ? "" : (" v" + installedImsVerShort);
            String builtInSummary = (romOfficialSystemDetected && !romBundledImsDetected)
                    ? (englishMode ? "native official org.octolab.qcom32ims" + verSuffix : "原生官方版 org.octolab.qcom32ims" + verSuffix)
                    : (VolteManagerLogic.ROM_BUNDLED_IMS_PKG + verSuffix);
            String title = englishMode ? "Built-In ROM VoLTE Detected — Pick an Option" : "检测到系统已内置 VoLTE — 请选择方式";
            String msg = englishMode
                    ? "Good news: your ROM already includes VoLTE (" + builtInSummary + "); this app bundles official " + targetVer + ".\n"
                    + "Make an off-device EFS backup first, then pick what you prefer:\n\n"
                    + "• Option A (Recommended): Enable modem VoLTE only and keep using your ROM's built-in VoLTE (works on any ROM signature).\n\n"
                    + (canReplace
                        ? "• Option B (Reversible): Enable modem VoLTE and switch to latest official " + targetVer + " (leaves system files untouched; switch back anytime with zero modem writes)."
                        : "• Note: Your ROM uses its own signing key (" + Build.TAGS + "), so only Option A is available.")
                    : "好消息：您的系统已经内置了 VoLTE（" + builtInSummary + "），本工具内置官方版为 " + targetVer + "。\n"
                    + "改动基带前请先做好手机外备份，再按需要选择：\n\n"
                    + "· 方式 A（推荐 · 最省心）：只开启基带 VoLTE，继续使用系统内置版（不挑签名、不动系统应用）。\n\n"
                    + (canReplace
                        ? "· 方式 B（升级体验 · 可随时切回）：开启基带并切换为官方最新版 " + targetVer + "（不删系统文件，以后随时可不动基带切回系统内置版）。"
                        : "· 提示：您的系统使用作者独立签名（" + Build.TAGS + "），不支持替换安装包，请直接选方式 A。");
            AlertDialog.Builder builder = new AlertDialog.Builder(this)
                    .setTitle(title)
                    .setMessage(msg)
                    .setPositiveButton(englishMode ? "Option A: Enable Modem Only" : "方式 A：只开启基带", (d, w) -> {
                        if (isExpPassport) confirmExperimentalPassportDeploy("deploy_efs_only");
                        else executeRootOperation("deploy_efs_only", false);
                    })
                    .setNegativeButton(englishMode ? "Not Now" : "先不操作", null);
            if (canReplace) {
                String modeB = romBundledImsDetected ? "deploy_replace" : "deploy";
                builder.setNeutralButton(englishMode ? "Option B: Switch to Official " + targetVer : "方式 B：切换官方 " + targetVer, (d, w) -> {
                    if (isExpPassport) confirmExperimentalPassportDeploy(modeB);
                    else executeRootOperation(modeB, false);
                });
            }
            builder.show();
            return;
        }
        if (isExpPassport) {
            confirmExperimentalPassportDeploy("deploy");
            return;
        }
        String title = englishMode ? "Enable VoLTE" : "确认开启 VoLTE";
        String msg = englishMode
                ? "Verified on one Passport wolverine (Unicom 46001) and one Priv venice (Unicom/Telecom).\n"
                + "Modem changes carry risk — back up your modem EFS off-device first (the saved log is not a restorable backup).\n\n"
                + "This checks ROM & baseband compatibility, enables modem VoLTE, installs official " + targetVer + ", and asks you to reboot. Continue?"
                : "本功能已在一台 Passport wolverine（联通 46001）与一台 Priv venice（联通/电信）上实测通过。\n"
                + "改动基带存在风险，请先自行做好手机外独立备份（自动保存的仅为检查日志，不是完整原值备份）。\n\n"
                + "接下来将核对基带、写入 VoLTE 基带配置并安装官方服务 " + targetVer + "，完成后需重启手机。是否继续？";
        new AlertDialog.Builder(this)
                .setTitle(title)
                .setMessage(msg)
                .setPositiveButton(englishMode ? "Enable VoLTE" : "确认开启", (d, w) -> executeRootOperation("deploy", false))
                .setNegativeButton(englishMode ? "Cancel" : "取消", null)
                .show();
    }

    private void confirmAndRunUpgrade() {
        if (busy || isFinishing() || isDestroyed()) return;
        String targetVer = VolteManagerLogic.TARGET_IMS_SHORT;
        boolean allowExp = VolteManagerLogic.isExperimentalPassportEdition(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        if ((romBundledImsDetected || romOfficialSystemDetected) && !isRomTestKeys()) {
            new AlertDialog.Builder(this)
                    .setTitle(englishMode ? "Keep Using ROM Built-In VoLTE" : "建议直接使用系统内置 VoLTE")
                    .setMessage(englishMode
                            ? "Your ROM uses its own signing key (" + Build.TAGS + "), so Android blocks overwriting the built-in system VoLTE package.\n\n"
                            + "No worries — if VoLTE isn't enabled yet, tap 'Enable Modem / Switch to Official' and pick Option A (Enable Modem Only)."
                            : "您的系统使用了作者独立签名（" + Build.TAGS + "），Android 不允许用其他签名覆盖系统内置 VoLTE。\n\n"
                            + "无需担心：如果还没开启 VoLTE，点上方「开启基带」选「方式 A：只开启基带」即可直接使用系统内置版。")
                    .setPositiveButton(englishMode ? "OK" : "知道了", null)
                    .show();
            return;
        }
        if (romBundledImsDetected) {
            String verSuffix = installedImsVerShort.isEmpty() ? "" : (" v" + installedImsVerShort);
            new AlertDialog.Builder(this)
                    .setTitle(englishMode ? "Switch Smoothly to Official " + targetVer : "平滑升级到官方 " + targetVer + "（不动基带）")
                    .setMessage(englishMode
                            ? "Switch from ROM built-in (" + VolteManagerLogic.ROM_BUNDLED_IMS_PKG + verSuffix + ") to official " + targetVer + ":\n\n"
                            + "• Zero modem EFS writes and zero system partition changes;\n"
                            + "• Pauses built-in VoLTE and installs official " + targetVer + " (auto-restores if install fails);\n"
                            + "• Reboot once to apply; switch back to ROM built-in anytime from this same button without touching modem settings."
                            : "即将把系统内置版（" + VolteManagerLogic.ROM_BUNDLED_IMS_PKG + verSuffix + "）平滑切换为官方最新版 " + targetVer + "：\n\n"
                            + "· 完全不动基带，也不删系统文件；\n"
                            + "· 自动暂停系统内置版并安装官方 " + targetVer + "（如安装失败会自动复原）；\n"
                            + "· 重启后生效，之后随时可点同一按钮「切回系统内置版」（同样不动基带）。")
                    .setPositiveButton(englishMode ? "Switch Now" : "立即切换", (d, w) -> executeRootOperation("upgrade_replace", allowExp))
                    .setNegativeButton(englishMode ? "Not Now" : "先不操作", null)
                    .show();
            return;
        }
        if (romBundledImsDisabled) {
            new AlertDialog.Builder(this)
                    .setTitle(englishMode ? "Manage Official VoLTE (No Modem Changes)" : "官方 VoLTE 管理（不动基带）")
                    .setMessage(englishMode
                            ? "Official VoLTE " + targetVer + " is active and built-in ROM VoLTE (" + VolteManagerLogic.ROM_BUNDLED_IMS_PKG + ") is safely paused.\n"
                            + "Neither option touches modem EFS:"
                            : "当前运行官方 VoLTE " + targetVer + "，系统内置版（" + VolteManagerLogic.ROM_BUNDLED_IMS_PKG + "）已安全暂停。\n"
                            + "以下两项均不改动手机基带，可放心选择：")
                    .setPositiveButton(englishMode ? "Reinstall Official " + targetVer : "原位更新官方 " + targetVer, (d, w) -> executeRootOperation("upgrade", allowExp))
                    .setNeutralButton(englishMode ? "Switch Back to ROM Built-In" : "切回系统内置版", (d, w) -> executeRootOperation("restore_rom_ims", allowExp))
                    .setNegativeButton(englishMode ? "Cancel" : "取消", null)
                    .show();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(englishMode ? "Update VoLTE Service " + targetVer : "升级 VoLTE 服务 " + targetVer)
                .setMessage(englishMode
                        ? "Updates official VoLTE service to " + targetVer + " in place with zero modem EFS writes (a single normal reboot is recommended after updating)."
                        : "仅原位更新官方 VoLTE 服务到 " + targetVer + "，完全不改动基带设置（安装完成后建议正常重启一次手机以确保全部新特性生效）。")
                .setPositiveButton(englishMode ? "Update Now" : "确认更新", (d, w) -> executeRootOperation("upgrade", allowExp))
                .setNegativeButton(englishMode ? "Cancel" : "取消", null)
                .show();
    }

    private void confirmAndRunRollback() {
        if (busy) return;
        new AlertDialog.Builder(this)
                .setTitle(englishMode ? "Uninstall & Reset Modem VoLTE" : "卸载并清理基带设置")
                .setMessage(englishMode
                        ? "Removes the official VoLTE service, re-enables any paused ROM built-in VoLTE, and runs fixed modem cleanup (note: fixed cleanup cannot guarantee restoring original factory bytes on every unit). Continue?"
                        : "即将卸载官方 VoLTE 服务、恢复曾暂停的系统内置版，并执行固定基带清理。\n提示：固定清理不保证把基带恢复到每台手机的出厂原始字节。\n\n确认执行？")
                .setPositiveButton(englishMode ? "Continue" : "确认清理", (d, w) -> executeRootOperation("rollback", false))
                .setNegativeButton(englishMode ? "Cancel" : "取消", null)
                .show();
    }

    private void executeRootOperation(String mode, boolean allowExperimental) {
        setBusy(true);
        statusBadgeView.setText(englishMode ? "Working, please keep phone powered..." : "正在处理中，请保持电量充足…");
        worker.execute(() -> {
            try {
                boolean romBundledNow = isRomBundledImsActive();
                romBundledImsDetected = romBundledNow;
                if (!VolteManagerLogic.isRootOperationAllowed(mode, Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT, romBundledNow, allowExperimental)) {
                    if (romBundledNow && ("deploy".equals(mode) || "upgrade".equals(mode))) {
                        throw new IllegalStateException(englishMode
                                ? "Your ROM already includes " + VolteManagerLogic.ROM_BUNDLED_IMS_PKG + ". Pick Option A (Enable Modem Only) or Option B (Switch to Official) instead."
                                : "系统已自带 " + VolteManagerLogic.ROM_BUNDLED_IMS_PKG + "，请选择「方式 A：只开启基带」或「平滑升级到官方版」。");
                    }
                    throw new IllegalStateException(englishMode
                            ? "Modem writes stay locked on " + Build.MODEL + " (" + Build.DEVICE + ") to protect your cellular signal. Tap 'Device Check & Porting Guide' for a read-only check."
                            : "当前型号不支持自动基带写入，请点击「机型识别与适配指引」查看只读体检结果。");
                }
                if (!checkSuAvailable()) {
                    throw new IllegalStateException(englishMode
                            ? "Local root (Magisk su) is not available on this phone. Connect to a computer and use the Qcom VoLTE desktop helper instead."
                            : "本机未检测到 Magisk Root（su）。如果使用纯净 LineageOS，请用数据线连电脑运行 Qcom VoLTE 桌面助手。");
                }
                File staged = stageVerifiedAssets();
                boolean isVenice = VolteManagerLogic.isPrivVeniceIdentity(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
                String script;
                boolean touchedEfs = true;
                if ("deploy".equals(mode) || "deploy_efs_only".equals(mode) || "deploy_replace".equals(mode)) {
                    String stamp = new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
                    File backupDir = new File(getFilesDir(), "efs-backups/backup-" + stamp);
                    backupDir.mkdirs();
                    if (isVenice) {
                        script = VolteManagerLogic.buildVeniceRootDeployScript(staged.getAbsolutePath(), backupDir.getAbsolutePath(), allowExperimental);
                    } else if ("deploy_efs_only".equals(mode)) {
                        script = VolteManagerLogic.buildRootDeployEfsOnlyScript(staged.getAbsolutePath(), backupDir.getAbsolutePath(), allowExperimental);
                    } else if ("deploy_replace".equals(mode)) {
                        script = VolteManagerLogic.buildRootDeployReplaceRomImsScript(staged.getAbsolutePath(), backupDir.getAbsolutePath(), allowExperimental);
                    } else {
                        script = VolteManagerLogic.buildRootDeployScript(staged.getAbsolutePath(), backupDir.getAbsolutePath(), allowExperimental);
                    }
                } else if ("upgrade_replace".equals(mode)) {
                    touchedEfs = false;
                    script = VolteManagerLogic.buildRootUpgradeReplaceRomImsScript(staged.getAbsolutePath(), allowExperimental);
                } else if ("restore_rom_ims".equals(mode)) {
                    touchedEfs = false;
                    script = VolteManagerLogic.buildRootRestoreRomImsScript();
                } else if ("upgrade".equals(mode)) {
                    touchedEfs = false;
                    script = isVenice
                            ? VolteManagerLogic.buildVeniceRootUpgradeApkScript(staged.getAbsolutePath())
                            : VolteManagerLogic.buildRootUpgradeApkScript(staged.getAbsolutePath(), allowExperimental);
                } else {
                    script = isVenice
                            ? VolteManagerLogic.buildVeniceRootRollbackScript(staged.getAbsolutePath())
                            : VolteManagerLogic.buildRootRollbackScript(staged.getAbsolutePath());
                }
                final boolean finalTouchedEfs = touchedEfs;
                String out = execRoot(script);
                String redacted = VolteManagerLogic.redactSensitiveDigits(out);
                romBundledImsDetected = isRomBundledImsActive();
                romOfficialSystemDetected = isOfficialImsSystemPreinstalled();
                romBundledImsDisabled = isRomBundledImsDisabled() && !romBundledImsDetected;
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    logView.setText(redacted);
                    lastSanitizedReport = redacted;
                    refreshLabels();
                    setBusy(false);
                    if ("rollback".equals(mode)) {
                        postLocalRollbackRebootNotification();
                    }
                    promptNormalReboot(finalTouchedEfs);
                });
            } catch (Exception e) {
                String rawMsg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                if (!allowExperimental && "deploy".equals(mode) && rawMsg.contains("ERR_EXPERIMENTAL_PRIV_FIRMWARE_BUILD_ID:")) {
                    int idx = rawMsg.indexOf("ERR_EXPERIMENTAL_PRIV_FIRMWARE_BUILD_ID:");
                    String tail = rawMsg.substring(idx + "ERR_EXPERIMENTAL_PRIV_FIRMWARE_BUILD_ID:".length()).trim();
                    String fwId = tail.split("[\\s\\r\\n]+", 2)[0].trim();
                    if (fwId.isEmpty()) fwId = "MPSS.BO.2.6";
                    final String detectedFw = fwId;
                    runOnUiThread(() -> {
                        if (isFinishing() || isDestroyed()) return;
                        setBusy(false);
                        confirmExperimentalPrivBasebandDeploy(detectedFw);
                    });
                    return;
                }
                String err = VolteManagerLogic.redactSensitiveDigits("ERROR: " + rawMsg);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    statusBadgeView.setText(englishMode ? "Stopped safely" : "操作已安全中止");
                    statusBadgeView.setTextColor(COLOR_DANGER);
                    logView.setText(err);
                    setBusy(false);
                });
            }
        });
    }

    private void postLocalRollbackRebootNotification() {
        try {
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm == null) return;
            String channelId = "qcom32_volte_manager_alerts";
            NotificationChannel ch = new NotificationChannel(
                    channelId,
                    englishMode ? "VoLTE Helper Reboot Alerts" : "VoLTE 助手重启提醒",
                    NotificationManager.IMPORTANCE_DEFAULT);
            ch.enableVibration(false);
            ch.setSound(null, null);
            nm.createNotificationChannel(ch);

            Intent tap = new Intent(this, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(
                    this, 0, tap, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

            String title = englishMode
                    ? "Cleanup Done — Reboot to Apply"
                    : "已完成固定清理 — 请重启手机生效";
            String body = englishMode
                    ? "Official service uninstalled and fixed modem cleanup completed. Reboot once to finish."
                    : "已完成固定基带清理并卸载官方服务；请正常重启一次手机使其完全生效。";

            Notification n = new Notification.Builder(this, channelId)
                    .setSmallIcon(R.drawable.ic_stat_volte)
                    .setContentTitle(title)
                    .setContentText(body)
                    .setStyle(new Notification.BigTextStyle().bigText(body))
                    .setColor(COLOR_DANGER)
                    .setAutoCancel(true)
                    .setOnlyAlertOnce(true)
                    .setContentIntent(pi)
                    .build();
            nm.notify(32012, n);
        } catch (Exception ignored) { }
    }

    private void promptNormalReboot(boolean touchedEfs) {
        if (isFinishing() || isDestroyed()) return;
        String msg = touchedEfs
                ? (englishMode
                    ? "Done! Modem changes were saved safely. Reboot now to apply?"
                    : "已完成基带设置并安全保存！是否现在正常重启手机使其生效？")
                : (englishMode
                    ? "Done! Service updated without touching modem settings. Reboot once now to apply cleanly?"
                    : "已完成服务更新（未改动基带）！建议正常重启一次手机使其完整生效，是否立即重启？");
        new AlertDialog.Builder(this)
                .setTitle(englishMode ? "Completed — Reboot Recommended" : "已完成 — 建议重启生效")
                .setMessage(msg)
                .setPositiveButton(englishMode ? "Reboot Now" : "立即重启", (d, w) -> worker.execute(() -> execRoot("svc power reboot")))
                .setNegativeButton(englishMode ? "Later" : "稍后手动重启", (d, w) -> runCheckStatus())
                .show();
    }

    private void copyReportToClipboard() {
        if (lastSanitizedReport == null || lastSanitizedReport.isEmpty()) {
            return;
        }
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText("QcomVoLTE", lastSanitizedReport));
            Toast.makeText(this, englishMode ? "Redacted report copied" : "已复制脱敏诊断摘要", Toast.LENGTH_SHORT).show();
        }
    }

    private ProviderStatusResult queryReadOnlyStatusProvider() {
        String[][] authorities = new String[][]{
                {VolteManagerLogic.STATUS_AUTHORITY, VolteManagerLogic.IMS_PKG, "official"},
                {VolteManagerLogic.ROM_BUNDLED_STATUS_AUTHORITY, VolteManagerLogic.ROM_BUNDLED_IMS_PKG, "rom_bundled"}
        };
        for (String[] entry : authorities) {
            try {
                Uri uri = Uri.parse("content://" + entry[0]);
                Bundle res = getContentResolver().call(uri, VolteManagerLogic.STATUS_METHOD, null, null);
                if (res != null) {
                    return new ProviderStatusResult(res, entry[1], "rom_bundled".equals(entry[2]));
                }
            } catch (Exception ignored) {}
        }
        return null;
    }

    private String readLocalSimOperator() {
        try {
            TelephonyManager tm = getSystemService(TelephonyManager.class);
            if (tm != null) {
                String op = tm.getSimOperator();
                if (op != null && !op.trim().isEmpty()) {
                    return op.trim();
                }
            }
        } catch (Exception ignored) {}
        return readSystemProp("gsm.sim.operator.numeric");
    }

    private boolean verifyBundledAssetsOnly() throws Exception {
        AssetManager am = getAssets();
        JSONObject manifest = new JSONObject(new String(readAssetBytes(am, "payload-manifest.json"), StandardCharsets.UTF_8));
        for (String name : BUNDLED_ASSET_NAMES) {
            String expectedSha = manifest.getString(name);
            byte[] raw = readAssetBytes(am, name);
            String actualSha = VolteManagerLogic.sha256Hex(raw);
            if (!expectedSha.equalsIgnoreCase(actualSha)) {
                throw new SecurityException("Asset SHA-256 mismatch for " + name);
            }
        }
        return true;
    }

    private File stageVerifiedAssets() throws Exception {
        AssetManager am = getAssets();
        JSONObject manifest = new JSONObject(new String(readAssetBytes(am, "payload-manifest.json"), StandardCharsets.UTF_8));
        File dir = new File(getFilesDir(), "staged-payloads");
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IOException("Could not create staged-payloads directory");
        }
        for (String name : BUNDLED_ASSET_NAMES) {
            String expectedSha = manifest.getString(name);
            byte[] raw = readAssetBytes(am, name);
            String actualSha = VolteManagerLogic.sha256Hex(raw);
            if (!expectedSha.equalsIgnoreCase(actualSha)) {
                throw new SecurityException("Asset SHA-256 mismatch for " + name);
            }
            File out = new File(dir, name);
            try (FileOutputStream fos = new FileOutputStream(out)) {
                fos.write(raw);
            }
            out.setReadable(true, false);
            if (!name.endsWith(".apk")) {
                out.setExecutable(true, false);
            }
        }
        return dir;
    }

    private static byte[] readAssetBytes(AssetManager am, String name) throws IOException {
        try (InputStream in = am.open(name); ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        }
    }

    private static String readSelinuxMode() {
        Process p = null;
        try {
            p = new ProcessBuilder("getenforce").redirectErrorStream(true).start();
            String out = new String(readStreamWithTimeout(p, 5_000L), StandardCharsets.UTF_8).trim();
            if (!out.isEmpty()) {
                return out;
            }
        } catch (Exception ignored) {
        } finally {
            if (p != null && p.isAlive()) p.destroyForcibly();
        }
        String prop = readSystemProp("ro.boot.selinux");
        return prop.isEmpty() ? "Enforcing/Default" : prop;
    }

    private static boolean readAudioMarkersPresent(boolean suOk) {
        String[] candidates = new String[]{
                "/vendor/etc/mixer_paths.xml",
                "/vendor/etc/mixer_paths_msm8974.xml",
                "/system/etc/mixer_paths.xml"
        };
        for (String path : candidates) {
            File f = new File(path);
            if (f.isFile() && f.canRead() && f.length() < 4 * 1024 * 1024L) {
                try (FileInputStream fis = new FileInputStream(f)) {
                    String txt = new String(readStream(fis), StandardCharsets.UTF_8).toLowerCase(Locale.ROOT);
                    if (txt.contains("voice-mmode1") || txt.contains("voice-ims")
                            || txt.contains("compress-voip") || txt.contains("volte")) {
                        return true;
                    }
                } catch (Exception ignored) {}
            }
        }
        if (suOk) {
            String hit = execRootQuiet(
                    "grep -E -i -l 'Voice-MMode1|voice-ims|compress-voip|VoLTE' /vendor/etc/mixer_paths*.xml /system/etc/mixer_paths*.xml 2>/dev/null | head -n 1 || true");
            return !hit.trim().isEmpty();
        }
        return false;
    }

    private static String execRootQuiet(String script) {
        try {
            return execRoot(script);
        } catch (Exception e) {
            return "";
        }
    }

    private static String readSystemProp(String key) {
        Process p = null;
        try {
            p = new ProcessBuilder("getprop", key).redirectErrorStream(true).start();
            byte[] out = readStreamWithTimeout(p, 5_000L);
            return new String(out, StandardCharsets.UTF_8).trim();
        } catch (Exception e) {
            return "";
        } finally {
            if (p != null && p.isAlive()) p.destroyForcibly();
        }
    }

    private static boolean checkSuAvailable() {
        Process p = null;
        try {
            p = new ProcessBuilder("su", "-c", "id -u").redirectErrorStream(true).start();
            byte[] raw = readStreamWithTimeout(p, 8_000L);
            if (!p.waitFor(2L, java.util.concurrent.TimeUnit.SECONDS)) {
                p.destroyForcibly();
                return false;
            }
            String out = new String(raw, StandardCharsets.UTF_8).trim();
            return p.exitValue() == 0 && "0".equals(out);
        } catch (Exception e) {
            return false;
        } finally {
            if (p != null && p.isAlive()) p.destroyForcibly();
        }
    }

    private static String execRoot(String script) {
        Process p = null;
        try {
            p = new ProcessBuilder("su").redirectErrorStream(true).start();
            try (OutputStream os = p.getOutputStream()) {
                os.write(VolteManagerLogic.utf8Bytes(script + "\nexit\n"));
                os.flush();
            }
            byte[] raw = readStreamWithTimeout(p, 150_000L);
            if (!p.waitFor(5L, java.util.concurrent.TimeUnit.SECONDS)) {
                p.destroyForcibly();
                throw new IllegalStateException("su timed out after 150s");
            }
            String out = new String(raw, StandardCharsets.UTF_8);
            int rc = p.exitValue();
            if (rc != 0) {
                throw new IllegalStateException("su exited with code " + rc + ": " + out.trim());
            }
            return out;
        } catch (RuntimeException re) {
            throw re;
        } catch (Exception e) {
            throw new IllegalStateException("Root execution failed: " + e.getMessage(), e);
        } finally {
            if (p != null && p.isAlive()) p.destroyForcibly();
        }
    }

    private static byte[] readStreamWithTimeout(Process p, long timeoutMs) throws Exception {
        final ByteArrayOutputStream bos = new ByteArrayOutputStream();
        Thread reader = new Thread(() -> {
            try (InputStream in = p.getInputStream()) {
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) != -1) {
                    synchronized (bos) {
                        bos.write(buf, 0, n);
                    }
                }
            } catch (Exception ignored) { }
        }, "qcom-proc-read");
        reader.setDaemon(true);
        reader.start();
        if (!p.waitFor(timeoutMs, java.util.concurrent.TimeUnit.MILLISECONDS)) {
            p.destroyForcibly();
            reader.join(1000L);
            throw new IllegalStateException("process timed out after " + (timeoutMs / 1000L) + "s");
        }
        reader.join(2000L);
        synchronized (bos) {
            return bos.toByteArray();
        }
    }

    private static byte[] readStream(InputStream in) throws IOException {
        try (InputStream s = in; ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = s.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        }
    }
}
