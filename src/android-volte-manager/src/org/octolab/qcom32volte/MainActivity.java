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
import java.util.List;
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
    private I18n i18n;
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
        i18n = new I18n(this);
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
        langButton.setOnClickListener(v -> showLanguagePickerDialog());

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

    private void showLanguagePickerDialog() {
        if (isFinishing() || isDestroyed()) return;
        List<I18nCatalog.LangOption> options = i18n.availableLanguages();
        String[] labels = new String[options.size()];
        String currentPref = i18n.getPreference();
        int checked = 0;
        for (int i = 0; i < options.size(); i++) {
            I18nCatalog.LangOption opt = options.get(i);
            labels[i] = "auto".equals(opt.code) ? opt.nativeName : (opt.nativeName + " (" + opt.code + ")");
            if (opt.code.equals(currentPref)) {
                checked = i;
            }
        }
        new AlertDialog.Builder(this)
                .setTitle(i18n.tr("lang_picker_title"))
                .setSingleChoiceItems(labels, checked, (dialog, which) -> {
                    if (which >= 0 && which < options.size()) {
                        I18nCatalog.LangOption chosen = options.get(which);
                        i18n.setLanguage(chosen.code);
                        dialog.dismiss();
                        refreshLabels();
                        runCheckStatus();
                        Toast.makeText(this, i18n.trf("lang_switched", chosen.nativeName), Toast.LENGTH_SHORT).show();
                    }
                })
                .setNegativeButton(i18n.tr("btn_cancel"), null)
                .show();
    }

    private void refreshLabels() {
        boolean isVenice = VolteManagerLogic.isPrivVeniceIdentity(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        boolean isExpPassport = VolteManagerLogic.isExperimentalPassportEdition(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        boolean hasRomBuiltIn = romBundledImsDetected || romOfficialSystemDetected;
        String targetVer = VolteManagerLogic.TARGET_IMS_SHORT;
        titleView.setText(i18n.tr("app_title"));
        subtitleView.setText(i18n.trf("app_subtitle", targetVer));
        langButton.setText(i18n.trf("lang_btn_fmt", i18n.currentDisplayName()));
        refreshButton.setText(i18n.tr("btn_refresh"));
        readinessButton.setText(i18n.tr("btn_readiness"));
        deployButton.setText(hasRomBuiltIn
                ? i18n.tr(isExpPassport ? "btn_deploy_rom_exp" : "btn_deploy_rom")
                : i18n.tr(isVenice
                    ? "btn_deploy_venice"
                    : (isExpPassport ? "btn_deploy_passport_exp" : "btn_deploy_passport")));
        if (romBundledImsDetected) {
            upgradeButton.setText(i18n.trf("btn_upgrade_switch", targetVer));
        } else if (romBundledImsDisabled) {
            upgradeButton.setText(i18n.tr("btn_upgrade_manage"));
        } else {
            upgradeButton.setText(i18n.trf("btn_upgrade_std", targetVer));
        }
        rollbackButton.setText(i18n.tr("btn_rollback"));
        copyButton.setText(i18n.tr("btn_copy"));
        licenseNoteView.setText(i18n.tr("license_note"));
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
        statusBadgeView.setText(i18n.tr("status_checking"));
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
                radioHint = i18n.tr("radio_hint_missing_bb");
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

            String catNameText = !catMatch.displayNameKey.isEmpty()
                    ? i18n.trf(catMatch.displayNameKey, catMatch.displayNameArgs)
                    : catMatch.displayNameEn;
            String details = "Model / Device : " + model + " (" + device + ", SDK " + sdk + ")\n"
                    + "Catalog Family : " + catNameText + "\n"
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

            String uiHeadline = !snap.headlineKey.isEmpty()
                    ? i18n.trf(snap.headlineKey, snap.headlineArgs)
                    : snap.headlineEn;
            if (!snap.radioUnavailable && !VolteManagerLogic.isExperimentalPassportEdition(model, device, sdk)) {
                String vTag = installedImsVerShort.isEmpty() ? "" : (" v" + installedImsVerShort);
                if (hasRomOfficialSystem && !snap.romBundledIms) {
                    if (snap.volteHealthy) {
                        uiHeadline = i18n.trf("headline_rom_official_healthy", vTag);
                    } else {
                        uiHeadline = i18n.trf("headline_rom_official_need_modem", vTag);
                    }
                } else if (hasRomDisabled && snap.volteHealthy) {
                    uiHeadline = i18n.trf("headline_rom_replaced_healthy", vTag);
                }
            }
            final boolean isExpPassportNow = VolteManagerLogic.isExperimentalPassportEdition(model, device, sdk);
            final String finalHeadline = isExpPassportNow
                    ? (snap.volteHealthy
                        ? i18n.trf("headline_exp_active", device)
                        : i18n.tr("headline_exp_unverified")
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
        statusBadgeView.setText(i18n.tr("status_porting_checking"));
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

            boolean reportEnglish = !"zh".equals(i18n.getEffectiveCode());
            String report = VolteManagerLogic.buildReadOnlyPortingReport(
                    brand, model, device, boardPlatform, cpuAbi, sdk, Build.TAGS,
                    selinux, suOk, rildPresent, diagPresent, audioOk, modemIms, reportEnglish,
                    basebandProp, fwContents, daemonSb.toString(), romBundledPkg);
            String cleanReport = VolteManagerLogic.redactSensitiveDigits(report);
            VolteManagerLogic.DeviceCatalogMatch match = VolteManagerLogic.identifyDeviceCatalog(
                    brand, model, device, boardPlatform, cpuAbi, sdk, Build.TAGS);
            String matchDisplayName = !match.displayNameKey.isEmpty()
                    ? i18n.trf(match.displayNameKey, match.displayNameArgs)
                    : match.displayNameEn;

            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) return;
                statusBadgeView.setText(matchDisplayName + " · " + match.route);
                statusBadgeView.setTextColor(
                        ("VERIFIED_PASSPORT_READY".equals(match.route) || "VERIFIED_PRIV_READY".equals(match.route))
                                ? COLOR_ACCENT : COLOR_TEXT);
                logView.setText(cleanReport);
                lastSanitizedReport = cleanReport;
                setBusy(false);

                new AlertDialog.Builder(this)
                        .setTitle(i18n.tr("dlg_porting_title"))
                        .setMessage(cleanReport)
                        .setPositiveButton(i18n.tr("dlg_porting_copy"),
                                (d, w) -> copyReportToClipboard())
                        .setNeutralButton(i18n.tr("dlg_porting_github"), (d, w) -> {
                            try {
                                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(VolteManagerLogic.GITHUB_REPO_URL)));
                            } catch (Exception ignored) {}
                        })
                        .setNegativeButton(i18n.tr("btn_close"), null)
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
                .setPositiveButton(i18n.tr("exp_btn_backup"), (d, w) -> {
                    String typed = input.getText() != null ? input.getText().toString() : "";
                    if (!VolteManagerLogic.isExperimentalConfirmationValid(typed)) {
                        Toast.makeText(
                                this,
                                i18n.tr("exp_toast_mismatch"),
                                Toast.LENGTH_LONG).show();
                        return;
                    }
                    onConfirmed.run();
                })
                .setNegativeButton(i18n.tr("btn_cancel"), null)
                .show();
    }

    private void confirmExperimentalPassportDeploy(String deployMode) {
        String title = i18n.trf("exp_passport_title", Build.DEVICE);
        String msg = i18n.trf("exp_passport_msg", Build.DEVICE, VolteManagerLogic.EXPERIMENTAL_CONFIRMATION);
        showExperimentalTypedConfirmationDialog(title, msg, () -> executeRootOperation(deployMode, true));
    }

    private void confirmExperimentalPrivBasebandDeploy(String fwBuildId) {
        String title = i18n.trf("exp_priv_title", fwBuildId);
        String msg = i18n.trf("exp_priv_msg", fwBuildId, VolteManagerLogic.EXPERIMENTAL_CONFIRMATION);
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
                    ? i18n.trf("rom_summary_native_official", verSuffix)
                    : (VolteManagerLogic.ROM_BUNDLED_IMS_PKG + verSuffix);
            String title = i18n.tr("dlg_rom_deploy_title");
            String thirdLine = canReplace
                    ? i18n.trf("dlg_rom_deploy_opt_b_desc", targetVer)
                    : i18n.trf("dlg_rom_deploy_rel_note", String.valueOf(Build.TAGS));
            String msg = i18n.trf("dlg_rom_deploy_msg", builtInSummary, targetVer, thirdLine);
            AlertDialog.Builder builder = new AlertDialog.Builder(this)
                    .setTitle(title)
                    .setMessage(msg)
                    .setPositiveButton(i18n.tr("dlg_rom_opt_a_btn"), (d, w) -> {
                        if (isExpPassport) confirmExperimentalPassportDeploy("deploy_efs_only");
                        else executeRootOperation("deploy_efs_only", false);
                    })
                    .setNegativeButton(i18n.tr("btn_not_now"), null);
            if (canReplace) {
                String modeB = romBundledImsDetected ? "deploy_replace" : "deploy";
                builder.setNeutralButton(i18n.trf("dlg_rom_opt_b_btn", targetVer), (d, w) -> {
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
        String title = i18n.tr("dlg_deploy_title");
        String msg = i18n.trf("dlg_deploy_msg", targetVer);
        new AlertDialog.Builder(this)
                .setTitle(title)
                .setMessage(msg)
                .setPositiveButton(i18n.tr("dlg_deploy_btn"), (d, w) -> executeRootOperation("deploy", false))
                .setNegativeButton(i18n.tr("btn_cancel"), null)
                .show();
    }

    private void confirmAndRunUpgrade() {
        if (busy || isFinishing() || isDestroyed()) return;
        String targetVer = VolteManagerLogic.TARGET_IMS_SHORT;
        boolean allowExp = VolteManagerLogic.isExperimentalPassportEdition(Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT);
        if ((romBundledImsDetected || romOfficialSystemDetected) && !isRomTestKeys()) {
            new AlertDialog.Builder(this)
                    .setTitle(i18n.tr("dlg_keep_rom_title"))
                    .setMessage(i18n.trf("dlg_keep_rom_msg", String.valueOf(Build.TAGS)))
                    .setPositiveButton(i18n.tr("btn_ok"), null)
                    .show();
            return;
        }
        if (romBundledImsDetected) {
            String verSuffix = installedImsVerShort.isEmpty() ? "" : (" v" + installedImsVerShort);
            new AlertDialog.Builder(this)
                    .setTitle(i18n.trf("dlg_switch_title", targetVer))
                    .setMessage(i18n.trf("dlg_switch_msg", VolteManagerLogic.ROM_BUNDLED_IMS_PKG, verSuffix, targetVer))
                    .setPositiveButton(i18n.tr("dlg_switch_btn"), (d, w) -> executeRootOperation("upgrade_replace", allowExp))
                    .setNegativeButton(i18n.tr("btn_not_now"), null)
                    .show();
            return;
        }
        if (romBundledImsDisabled) {
            new AlertDialog.Builder(this)
                    .setTitle(i18n.tr("dlg_manage_title"))
                    .setMessage(i18n.trf("dlg_manage_msg", targetVer, VolteManagerLogic.ROM_BUNDLED_IMS_PKG))
                    .setPositiveButton(i18n.trf("dlg_manage_reinstall", targetVer), (d, w) -> executeRootOperation("upgrade", allowExp))
                    .setNeutralButton(i18n.tr("dlg_manage_restore"), (d, w) -> executeRootOperation("restore_rom_ims", allowExp))
                    .setNegativeButton(i18n.tr("btn_cancel"), null)
                    .show();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(i18n.trf("dlg_update_title", targetVer))
                .setMessage(i18n.trf("dlg_update_msg", targetVer))
                .setPositiveButton(i18n.tr("dlg_update_btn"), (d, w) -> executeRootOperation("upgrade", allowExp))
                .setNegativeButton(i18n.tr("btn_cancel"), null)
                .show();
    }

    private void confirmAndRunRollback() {
        if (busy) return;
        new AlertDialog.Builder(this)
                .setTitle(i18n.tr("dlg_rollback_title"))
                .setMessage(i18n.tr("dlg_rollback_msg"))
                .setPositiveButton(i18n.tr("dlg_rollback_btn"), (d, w) -> executeRootOperation("rollback", false))
                .setNegativeButton(i18n.tr("btn_cancel"), null)
                .show();
    }

    private void executeRootOperation(String mode, boolean allowExperimental) {
        setBusy(true);
        statusBadgeView.setText(i18n.tr("status_working"));
        worker.execute(() -> {
            try {
                boolean romBundledNow = isRomBundledImsActive();
                romBundledImsDetected = romBundledNow;
                if (!VolteManagerLogic.isRootOperationAllowed(mode, Build.MODEL, Build.DEVICE, Build.VERSION.SDK_INT, romBundledNow, allowExperimental)) {
                    if (romBundledNow && ("deploy".equals(mode) || "upgrade".equals(mode))) {
                        throw new IllegalStateException(i18n.trf("err_rom_bundled", VolteManagerLogic.ROM_BUNDLED_IMS_PKG));
                    }
                    throw new IllegalStateException(i18n.trf("err_unsupported_write", Build.MODEL, Build.DEVICE));
                }
                if (!checkSuAvailable()) {
                    throw new IllegalStateException(i18n.tr("err_no_local_su"));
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
                    statusBadgeView.setText(i18n.tr("status_stopped"));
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
                    i18n.tr("mgr_notif_channel"),
                    NotificationManager.IMPORTANCE_DEFAULT);
            ch.enableVibration(false);
            ch.setSound(null, null);
            nm.createNotificationChannel(ch);

            Intent tap = new Intent(this, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(
                    this, 0, tap, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

            String title = i18n.tr("mgr_notif_rb_title");
            String body = i18n.tr("mgr_notif_rb_body");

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
        String msg = i18n.tr(touchedEfs ? "dlg_reboot_efs_msg" : "dlg_reboot_svc_msg");
        new AlertDialog.Builder(this)
                .setTitle(i18n.tr("dlg_reboot_title"))
                .setMessage(msg)
                .setPositiveButton(i18n.tr("dlg_reboot_now"), (d, w) -> worker.execute(() -> execRoot("svc power reboot")))
                .setNegativeButton(i18n.tr("dlg_reboot_later"), (d, w) -> runCheckStatus())
                .show();
    }

    private void copyReportToClipboard() {
        if (lastSanitizedReport == null || lastSanitizedReport.isEmpty()) {
            return;
        }
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText("QcomVoLTE", lastSanitizedReport));
            Toast.makeText(this, i18n.tr("toast_copied"), Toast.LENGTH_SHORT).show();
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
