package org.octolab.qcom32ims;

import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.PersistableBundle;
import android.provider.Settings;
import android.telephony.CarrierConfigManager;
import android.telephony.SubscriptionInfo;
import android.telephony.SubscriptionManager;
import android.telephony.TelephonyManager;
import android.telephony.ims.ImsMmTelManager;
import android.util.Log;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Idempotent Direct-Boot-aware BroadcastReceiver that binds Android 11 ImsResolver
 * to org.octolab.qcom32ims (MMTEL only, leaving RCS untouched) and persists CarrierConfig
 * VoLTE overrides across reboots via CarrierConfigManager.overrideConfig(subId, bundle, true)
 * (verified in EP40D/EP40E/EP40F against LineageOS 18.1 CarrierConfigLoader.java & ImsResolver.java).
 *
 * Checks getConfigForSubId(subId) BEFORE calling overrideConfig(subId, bundle, true) so
 * ACTION_CARRIER_CONFIG_CHANGED never re-triggers an override loop, flushes ext4 buffers
 * before reboot, and deletes the persistent -override XML cleanly on clear_override.
 */
public final class CarrierConfigBootstrapReceiver extends android.content.BroadcastReceiver {
    static final String TAG = "Qcom32VolteBootstrap";
    static final String PACKAGE_NAME = "org.octolab.qcom32ims";
    private static final String PREFS_NAME = "volte_bootstrap_state";
    private static final String KEY_SEEDED_PREFIX = "seeded_advanced_calling_sub_";
    private static final String KEY_ORIG_NET_MASK_PREFIX = "orig_net_bitmask_sub_";
    private static final String KEY_ORIG_SUB_NET_MODE_PREFIX = "orig_sub_pref_net_mode_";
    private static final String KEY_ORIG_GLOBAL_NET_MODE = "orig_global_pref_net_mode";
    private static final String KEY_ORIG_FALLBACK_PROP = "orig_persist_radio_fallbackmode";
    private static final String KEY_FALLBACK_MANAGED = "wolverine_fallback_managed";
    private static final String PROP_FALLBACK_MODE = "persist.radio.fallbackmode";
    private static final String KEY_ROLLBACK_DISABLED = "rollback_disabled";
    private static final AtomicBoolean RADIO_CYCLE_IN_FLIGHT = new AtomicBoolean(false);
    private static final ExecutorService BG_EXECUTOR = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "qcom-volte-bootstrap");
        t.setDaemon(true);
        return t;
    });

    private static volatile String lastBootstrapSummary = "never";
    private static volatile boolean lastApplyComplete;

    static void applyOverrideAsync(
            Context context, final String trigger, final boolean force, final Runnable onDone) {
        if (context == null) {
            if (onDone != null) onDone.run();
            return;
        }
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        BG_EXECUTOR.execute(() -> {
            try {
                applyOverrideIfNeeded(appCtx, trigger, force);
            } finally {
                if (onDone != null) {
                    try {
                        onDone.run();
                    } catch (Throwable ignored) { }
                }
            }
        });
    }

    static String getLastBootstrapSummary() {
        return lastBootstrapSummary;
    }

    static boolean isLastApplyComplete() {
        return lastApplyComplete;
    }

    static boolean isBootstrapDisabled(Context context) {
        if (context == null) return false;
        try {
            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences prefs = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            return prefs.getBoolean(KEY_ROLLBACK_DISABLED, false);
        } catch (Exception ex) {
            return false;
        }
    }

    static void setBootstrapDisabled(Context context, boolean disabled) {
        if (context == null) return;
        try {
            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences prefs = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            prefs.edit().putBoolean(KEY_ROLLBACK_DISABLED, disabled).commit();
        } catch (Exception ignored) { }
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) {
            return;
        }
        final String action = intent.getAction();
        if (!VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction(action)) {
            Log.w(TAG, "ignoring non-whitelisted broadcast action=" + action);
            return;
        }
        if (isBootstrapDisabled(context)) {
            return;
        }
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        if ("android.intent.action.SIM_STATE_CHANGED".equals(action)) {
            final String ss = intent.getStringExtra("ss");
            if ("ABSENT".equals(ss)) {
                VolteNotificationManager.onSimAbsentAsync(appCtx);
                return;
            }
            if (!"LOADED".equals(ss) && !"READY".equals(ss) && !"IMSI".equals(ss)) {
                return;
            }
            final PendingResult pending = goAsync();
            BG_EXECUTOR.execute(() -> {
                try {
                    applyOverrideIfNeeded(appCtx, "rx:SIM_" + ss, false);
                    startBootstrapWatcherQuietly(appCtx);
                    Qcom32VolteImsService.schedulePostEventNotificationSettle("sim_" + ss);
                } finally {
                    if (pending != null) pending.finish();
                }
            });
            return;
        }
        if ("android.intent.action.MY_PACKAGE_REPLACED".equals(action)) {
            final PendingResult pending = goAsync();
            BG_EXECUTOR.execute(() -> {
                try {
                    // Force refresh on package upgrade so newly added safety CarrierConfig keys take effect.
                    applyOverrideIfNeeded(appCtx, "rx:MY_PACKAGE_REPLACED", true);
                    VolteNotificationManager.onPackageReplacedAsync(appCtx);
                    Qcom32VolteImsService.schedulePostEventNotificationSettle("rx:MY_PACKAGE_REPLACED");
                    if (!Qcom32VolteImsService.isFeatureBound()) {
                        startBootstrapWatcherQuietly(appCtx);
                    }
                } finally {
                    if (pending != null) pending.finish();
                }
            });
            return;
        }
        final PendingResult pending = goAsync();
        BG_EXECUTOR.execute(() -> {
            try {
                applyOverrideIfNeeded(appCtx, "rx:" + action, false);
                if ("android.intent.action.BOOT_COMPLETED".equals(action)
                        || "android.intent.action.USER_UNLOCKED".equals(action)
                        || "android.telephony.action.DEFAULT_SUBSCRIPTION_CHANGED".equals(action)) {
                    VolteNotificationManager.evaluateNowAsync(appCtx, "rx:" + action, false);
                    Qcom32VolteImsService.schedulePostEventNotificationSettle("rx:" + action);
                }
                if (!Qcom32VolteImsService.isFeatureBound()) {
                    startBootstrapWatcherQuietly(appCtx);
                }
            } finally {
                if (pending != null) pending.finish();
            }
        });
    }

    static String adminEnableAndApply(Context context) {
        return adminEnableAndApply(context, false);
    }

    static String adminEnableAndApply(Context context, boolean suppressLiveRadioCycle) {
        setBootstrapDisabled(context, false);
        String res = applyOverrideIfNeeded(context, "admin_apply", true, suppressLiveRadioCycle);
        if (!Qcom32VolteImsService.isFeatureBound()) {
            startBootstrapWatcherQuietly(context);
        }
        return res;
    }

    private static void startBootstrapWatcherQuietly(Context context) {
        try {
            context.startService(new Intent(context, VolteBootstrapService.class));
        } catch (Exception ex) {
            Log.w(TAG, "startBootstrapWatcher err=" + ex.getClass().getSimpleName());
        }
    }

    private static void flushFilesystemQuietly() {
        java.lang.Process p = null;
        try {
            p = new ProcessBuilder("/system/bin/sync").start();
            if (!p.waitFor(3, TimeUnit.SECONDS)) {
                p.destroyForcibly();
            }
        } catch (Throwable ignored) {
        } finally {
            if (p != null) {
                try { p.getInputStream().close(); } catch (Throwable ignored) { }
                try { p.getErrorStream().close(); } catch (Throwable ignored) { }
                try { p.getOutputStream().close(); } catch (Throwable ignored) { }
                if (p.isAlive()) p.destroyForcibly();
            }
        }
    }

    private static final String DEFAULT_PLATFORM_CARRIER_CONFIG_PKG = "com.android.carrierconfig";
    private static final String CARRIER_CONFIG_PKG_VERSION_KEY = "__carrier_config_package_version__";
    private static final String PHONE_FILES_DIR = "/data/user_de/0/com.android.phone/files";

    /**
     * Some community Android 12 (API 31/32) ROMs ship a newer TeleService.apk whose
     * CarrierConfigLoader.overrideConfig() calls TelephonyPermissions.isShell(int), while
     * framework.jar omits that method — causing an uncaught NoSuchMethodError crash loop in
     * com.android.phone. Probe safely before ever invoking overrideConfig().
     */
    private static boolean isCarrierConfigOverrideSafe() {
        if (Build.VERSION.SDK_INT < 31) {
            return true;
        }
        try {
            Class<?> tp = Class.forName("com.android.internal.telephony.TelephonyPermissions");
            tp.getMethod("isShell", int.class);
            return true;
        } catch (Throwable missing) {
            return false;
        }
    }

    private static String resolvePlatformCarrierConfigPackage(CarrierConfigManager ccm) {
        try {
            Method m = ccm.getClass().getMethod("getDefaultCarrierServicePackageName");
            Object v = m.invoke(ccm);
            if (v instanceof String && !((String) v).trim().isEmpty()) {
                return ((String) v).trim();
            }
        } catch (Throwable ignored) { }
        return DEFAULT_PLATFORM_CARRIER_CONFIG_PKG;
    }

    private static String resolvePackageVersionCode(Context context, String pkgName) {
        try {
            PackageInfo pi = context.getPackageManager().getPackageInfo(pkgName, 0);
            if (pi != null) {
                return Long.toString(pi.getLongVersionCode());
            }
        } catch (Throwable ignored) { }
        return "1";
    }

    private static boolean triggerCarrierConfigReload(CarrierConfigManager ccm, int phoneId) {
        try {
            Method m = ccm.getClass().getMethod("updateConfigForPhoneId", int.class, String.class);
            m.invoke(ccm, phoneId, "LOADED");
            return true;
        } catch (Throwable ex) {
            Log.w(TAG, "updateConfigForPhoneId err=" + ex.getClass().getSimpleName());
            return false;
        }
    }

    private static String applyPersistentOverrideXmlFallback(
            Context context,
            CarrierConfigManager ccm,
            SubscriptionManager sm,
            int subId,
            PersistableBundle override) {
        try {
            SubscriptionInfo si = sm.getActiveSubscriptionInfo(subId);
            int phoneId = (si != null && si.getSimSlotIndex() >= 0)
                    ? si.getSimSlotIndex()
                    : SubscriptionManager.getSlotIndex(subId);
            if (phoneId < 0) phoneId = 0;

            TelephonyManager tm = (TelephonyManager) context.getSystemService(Context.TELEPHONY_SERVICE);
            TelephonyManager tmSub = tm != null ? tm.createForSubscriptionId(subId) : null;
            String iccid = si != null ? si.getIccId() : null;
            if ((iccid == null || iccid.trim().isEmpty()) && tmSub != null) {
                try {
                    iccid = tmSub.getSimSerialNumber();
                } catch (Throwable ignored) { }
            }
            if (iccid == null || iccid.trim().isEmpty()) {
                return "XML_NO_ICCID";
            }
            iccid = iccid.trim();

            int specificCarrierId = -1;
            if (tmSub != null) {
                try {
                    specificCarrierId = tmSub.getSimSpecificCarrierId();
                } catch (Throwable ignored) { }
            }

            String platformPkg = resolvePlatformCarrierConfigPackage(ccm);
            String pkgVer = resolvePackageVersionCode(context, platformPkg);
            String fileName = VolteStatusNotificationLogic.buildPersistentCarrierConfigOverrideFilename(
                    platformPkg, iccid, specificCarrierId);

            File dir = new File(PHONE_FILES_DIR);
            if (!dir.isDirectory()) {
                return "XML_NO_PHONE_DIR";
            }
            File target = new File(dir, fileName);
            File tmp = new File(dir, fileName + ".tmp");

            PersistableBundle xmlBundle = new PersistableBundle(override);
            xmlBundle.putString(CARRIER_CONFIG_PKG_VERSION_KEY, pkgVer);
            try {
                try (FileOutputStream fos = new FileOutputStream(tmp)) {
                    xmlBundle.writeToStream(fos);
                    fos.flush();
                    try {
                        fos.getFD().sync();
                    } catch (Throwable ignored) { }
                }
                if (!tmp.renameTo(target)) {
                    tmp.delete();
                    return "XML_RENAME_FAIL";
                }
            } catch (Throwable writeEx) {
                try { tmp.delete(); } catch (Throwable ignored) { }
                throw writeEx;
            }
            if (specificCarrierId >= 0) {
                // Remove stale early-boot -1 (or old carrier-id) override XML for the same ICCID.
                String iccidPrefix = "carrierconfig-" + platformPkg + "-override-" + iccid + "-";
                File[] existing = dir.listFiles();
                if (existing != null) {
                    for (File f : existing) {
                        String n = f.getName();
                        if (n.startsWith(iccidPrefix) && n.endsWith(".xml") && !n.equals(fileName)) {
                            f.delete();
                        }
                    }
                }
            }
            boolean reloaded = triggerCarrierConfigReload(ccm, phoneId);
            return reloaded ? "XML_PERSISTED_OK" : "XML_PERSISTED_NO_RELOAD";
        } catch (Throwable ex) {
            Log.w(TAG, "applyPersistentOverrideXmlFallback err=" + ex.getClass().getSimpleName() + ":" + ex.getMessage());
            return "XML_ERR_" + ex.getClass().getSimpleName();
        }
    }

    private static boolean fileReferencesOurPackage(File f) {
        if (f == null || !f.isFile() || f.length() > 65536L) return false;
        try (FileInputStream fis = new FileInputStream(f)) {
            byte[] buf = new byte[(int) f.length()];
            int off = 0;
            int n;
            while (off < buf.length && (n = fis.read(buf, off, buf.length - off)) > 0) {
                off += n;
            }
            String text = new String(buf, 0, off, StandardCharsets.UTF_8);
            return text.contains(PACKAGE_NAME);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static int clearOwnedOverrideXmlFiles(boolean deleteAllOverrides) {
        int deleted = 0;
        try {
            File dir = new File(PHONE_FILES_DIR);
            File[] files = dir.isDirectory() ? dir.listFiles() : null;
            if (files != null) {
                for (File f : files) {
                    String n = f.getName();
                    boolean isOverrideXml = n.startsWith("carrierconfig-") && n.contains("-override-")
                            && (n.endsWith(".xml") || n.endsWith(".xml.tmp"));
                    if (!isOverrideXml) continue;
                    if (deleteAllOverrides || fileReferencesOurPackage(f)) {
                        if (f.delete()) {
                            deleted++;
                        }
                    }
                }
            }
        } catch (Throwable ignored) { }
        return deleted;
    }

    private static int clearPersistentOverrideXmlFallback(CarrierConfigManager ccm, int[] subs) {
        int deleted = clearOwnedOverrideXmlFiles(true);
        flushFilesystemQuietly();
        boolean triggeredAny = false;
        if (subs != null) {
            for (int subId : subs) {
                if (!SubscriptionManager.isValidSubscriptionId(subId)) continue;
                int phoneId = SubscriptionManager.getSlotIndex(subId);
                if (phoneId >= 0) {
                    triggerCarrierConfigReload(ccm, phoneId);
                    triggeredAny = true;
                }
            }
        }
        if (!triggeredAny) {
            triggerCarrierConfigReload(ccm, 0);
        }
        return deleted;
    }

    private static boolean isVolteOverridePresent(PersistableBundle bundle) {
        if (bundle == null) return false;
        String mmtelPkg = bundle.getString(
                CarrierConfigManager.KEY_CONFIG_IMS_MMTEL_PACKAGE_OVERRIDE_STRING, "");
        boolean avail = bundle.getBoolean(
                CarrierConfigManager.KEY_CARRIER_VOLTE_AVAILABLE_BOOL, false);
        boolean prov = bundle.getBoolean(
                CarrierConfigManager.KEY_CARRIER_VOLTE_PROVISIONED_BOOL, false);
        boolean defOn = bundle.getBoolean(
                CarrierConfigManager.KEY_ENHANCED_4G_LTE_ON_BY_DEFAULT_BOOL, false);
        boolean emergImsFirst = bundle.getBoolean(
                CarrierConfigManager.KEY_CARRIER_USE_IMS_FIRST_FOR_EMERGENCY_BOOL, true);
        boolean vtAvail = bundle.getBoolean(
                CarrierConfigManager.KEY_CARRIER_VT_AVAILABLE_BOOL, true);
        boolean wfcAvail = bundle.getBoolean(
                CarrierConfigManager.KEY_CARRIER_WFC_IMS_AVAILABLE_BOOL, true);
        return PACKAGE_NAME.equals(mmtelPkg) && avail && prov && defOn
                && !emergImsFirst && !vtAvail && !wfcAvail;
    }

    static synchronized String applyOverrideIfNeeded(Context context, String trigger, boolean force) {
        return applyOverrideIfNeeded(context, trigger, force, false);
    }

    static synchronized String applyOverrideIfNeeded(
            Context context, String trigger, boolean force, boolean suppressLiveRadioCycle) {
        if (context == null) return "null_context";
        if (!force && isBootstrapDisabled(context)) {
            lastApplyComplete = false;
            lastBootstrapSummary = trigger + ":disabled_for_rollback";
            return lastBootstrapSummary;
        }
        try {
            CarrierConfigManager ccm = (CarrierConfigManager) context.getSystemService(Context.CARRIER_CONFIG_SERVICE);
            SubscriptionManager sm = SubscriptionManager.from(context);
            if (ccm == null || sm == null) {
                lastApplyComplete = false;
                lastBootstrapSummary = trigger + ":missing_managers";
                return lastBootstrapSummary;
            }

            int[] activeSubs = sm.getActiveSubscriptionIdList();
            if (activeSubs == null || activeSubs.length == 0) {
                int defSub = SubscriptionManager.getDefaultSubscriptionId();
                if (SubscriptionManager.isValidSubscriptionId(defSub)) {
                    activeSubs = new int[] { defSub };
                } else {
                    lastApplyComplete = false;
                    lastBootstrapSummary = trigger + ":no_active_sub";
                    return lastBootstrapSummary;
                }
            }

            StringBuilder sb = new StringBuilder();
            sb.append(trigger).append(":subs=").append(activeSubs.length);
            boolean appliedOrVerifiedAny = false;
            boolean wrotePersistent = false;

            boolean overrideApiSafe = isCarrierConfigOverrideSafe();
            for (int subId : activeSubs) {
                if (!SubscriptionManager.isValidSubscriptionId(subId)) continue;
                PersistableBundle cur = ccm.getConfigForSubId(subId);
                boolean alreadyApplied = !force && isVolteOverridePresent(cur);

                if (!alreadyApplied) {
                    PersistableBundle override = buildVolteOverrideBundle();
                    String persistTag;
                    boolean persistSucceeded;
                    if (overrideApiSafe) {
                        // Persist -override XML inside com.android.phone so CarrierConfigLoader
                        // restores it automatically on every boot when SIM reaches SIM_STATE_LOADED.
                        ccm.overrideConfig(subId, override, true);
                        persistTag = "PERSISTED_OK";
                        persistSucceeded = true;
                    } else {
                        persistTag = applyPersistentOverrideXmlFallback(context, ccm, sm, subId, override);
                        persistSucceeded = persistTag.startsWith("XML_PERSISTED_");
                    }
                    if (persistSucceeded) {
                        wrotePersistent = true;
                    }
                    boolean readbackOk = persistSucceeded && isVolteOverridePresent(ccm.getConfigForSubId(subId));
                    if (persistSucceeded && !readbackOk) {
                        int maxAttempts = overrideApiSafe ? 10 : 25;
                        for (int attempt = 0; attempt < maxAttempts && !readbackOk; attempt++) {
                            try {
                                Thread.sleep(100L);
                            } catch (InterruptedException ie) {
                                Thread.currentThread().interrupt();
                                break;
                            }
                            readbackOk = isVolteOverridePresent(ccm.getConfigForSubId(subId));
                        }
                    }
                    sb.append(",sub").append(subId).append('=').append(readbackOk ? persistTag : (persistTag + ":READBACK_MISMATCH"));
                    if (readbackOk) {
                        appliedOrVerifiedAny = true;
                    }
                } else {
                    sb.append(",sub").append(subId).append("=OK");
                    appliedOrVerifiedAny = true;
                }

                seedAdvancedCallingOnce(context, subId, force, sb);
                alignWolverineChinaTelecomModeIfNeeded(context, subId, suppressLiveRadioCycle, sb);
            }

            if (wrotePersistent) {
                flushFilesystemQuietly();
            }

            lastApplyComplete = appliedOrVerifiedAny;
            lastBootstrapSummary = sb.toString();
            Log.i(TAG, lastBootstrapSummary);
            return lastBootstrapSummary;
        } catch (Exception ex) {
            lastApplyComplete = false;
            lastBootstrapSummary = trigger + ":err=" + ex.getClass().getSimpleName() + ":" + ex.getMessage();
            Log.w(TAG, lastBootstrapSummary);
            return lastBootstrapSummary;
        }
    }

    static synchronized String clearOverrideAll(Context context, String trigger) {
        if (context == null) return "null_context";
        setBootstrapDisabled(context, true);
        VolteNotificationManager.cancelAllAndReset(context);
        restoreSavedNetworkBitmasksQuietly(context);
        lastApplyComplete = false;
        try {
            context.stopService(new Intent(context, VolteBootstrapService.class));
        } catch (Exception ignored) { }
        try {
            CarrierConfigManager ccm = (CarrierConfigManager) context.getSystemService(Context.CARRIER_CONFIG_SERVICE);
            SubscriptionManager sm = SubscriptionManager.from(context);
            if (ccm == null || sm == null) {
                lastBootstrapSummary = trigger + ":missing_managers";
                return lastBootstrapSummary;
            }
            int[] subs = sm.getCompleteActiveSubscriptionIdList();
            if (subs == null || subs.length == 0) {
                int defSub = SubscriptionManager.getDefaultSubscriptionId();
                subs = SubscriptionManager.isValidSubscriptionId(defSub) ? new int[] { defSub } : new int[0];
            }
            if (isCarrierConfigOverrideSafe()) {
                for (int subId : subs) {
                    if (SubscriptionManager.isValidSubscriptionId(subId)) {
                        // Deletes persistent -override XML and clears mPersistentOverrideConfigs + mOverrideConfigs.
                        ccm.overrideConfig(subId, null, true);
                    }
                }
                // Also remove any orphaned org.octolab.qcom32ims override XMLs from swapped-out/absent SIMs.
                int extraXml = clearOwnedOverrideXmlFiles(false);
                flushFilesystemQuietly();
                lastBootstrapSummary = trigger + ":cleared=" + subs.length + ",orphan_xml=" + extraXml;
            } else {
                int del = clearPersistentOverrideXmlFallback(ccm, subs);
                lastBootstrapSummary = trigger + ":xml_cleared=" + del;
            }
            Log.i(TAG, lastBootstrapSummary);
            return lastBootstrapSummary;
        } catch (Exception ex) {
            lastBootstrapSummary = trigger + ":clear_err=" + ex.getClass().getSimpleName();
            Log.w(TAG, lastBootstrapSummary);
            return lastBootstrapSummary;
        }
    }

    private static PersistableBundle buildVolteOverrideBundle() {
        PersistableBundle b = new PersistableBundle();
        // Set ONLY KEY_CONFIG_IMS_MMTEL_PACKAGE_OVERRIDE_STRING so ImsResolver leaves RCS untouched.
        b.putString(CarrierConfigManager.KEY_CONFIG_IMS_MMTEL_PACKAGE_OVERRIDE_STRING, PACKAGE_NAME);
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_VOLTE_AVAILABLE_BOOL, true);
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_VOLTE_PROVISIONED_BOOL, true);
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_VOLTE_PROVISIONING_REQUIRED_BOOL, false);
        b.putBoolean(CarrierConfigManager.KEY_ENHANCED_4G_LTE_ON_BY_DEFAULT_BOOL, true);
        b.putBoolean(CarrierConfigManager.KEY_EDITABLE_ENHANCED_4G_LTE_BOOL, true);
        b.putBoolean(CarrierConfigManager.KEY_HIDE_ENHANCED_4G_LTE_BOOL, false);
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_ALLOW_TURNOFF_IMS_BOOL, true);
        b.putBoolean(CarrierConfigManager.KEY_DISPLAY_HD_AUDIO_PROPERTY_BOOL, true);
        b.putBoolean(CarrierConfigManager.KEY_SHOW_IMS_REGISTRATION_STATUS_BOOL, true);
        // Keep emergency calls on CSFB first and disable unsupported VT/WFC truthfully
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_USE_IMS_FIRST_FOR_EMERGENCY_BOOL, false);
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_VT_AVAILABLE_BOOL, false);
        b.putBoolean(CarrierConfigManager.KEY_CARRIER_WFC_IMS_AVAILABLE_BOOL, false);
        return b;
    }

    private static void seedAdvancedCallingOnce(
            Context context, int subId, boolean force, StringBuilder sb) {
        try {
            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences prefs = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            String prefKey = KEY_SEEDED_PREFIX + subId;
            if (force || !prefs.getBoolean(prefKey, false)) {
                ImsMmTelManager mgr = ImsMmTelManager.createForSubscriptionId(subId);
                if (!mgr.isAdvancedCallingSettingEnabled()) {
                    mgr.setAdvancedCallingSettingEnabled(true);
                    sb.append("(adv=enabled)");
                } else {
                    sb.append("(adv=already_on)");
                }
                prefs.edit().putBoolean(prefKey, true).apply();
            }
        } catch (Exception ex) {
            sb.append("(adv_err=").append(ex.getClass().getSimpleName()).append(')');
        }
    }

    private static String getSystemProperty(String key, String defVal) {
        try {
            Class<?> cls = Class.forName("android.os.SystemProperties");
            Method m = cls.getMethod("get", String.class, String.class);
            Object v = m.invoke(null, key, defVal);
            return v != null ? String.valueOf(v) : defVal;
        } catch (Throwable ex) {
            return defVal;
        }
    }

    private static boolean writeFallbackModeProperty(String targetVal) {
        String desired = targetVal != null ? targetVal.trim() : "";
        try {
            Class<?> cls = Class.forName("android.os.SystemProperties");
            Method m = cls.getMethod("set", String.class, String.class);
            m.invoke(null, PROP_FALLBACK_MODE, desired);
        } catch (Throwable ex) {
            Log.w(TAG, "SystemProperties.set(" + PROP_FALLBACK_MODE + ") err=" + ex.getClass().getSimpleName());
        }
        if (!desired.equals(getSystemProperty(PROP_FALLBACK_MODE, "").trim())) {
            java.lang.Process p = null;
            try {
                p = new ProcessBuilder("/system/bin/setprop", PROP_FALLBACK_MODE, desired).start();
                if (!p.waitFor(2, TimeUnit.SECONDS)) {
                    p.destroyForcibly();
                }
            } catch (Throwable ignored) {
            } finally {
                if (p != null) {
                    try { p.getInputStream().close(); } catch (Throwable ignored) { }
                    try { p.getErrorStream().close(); } catch (Throwable ignored) { }
                    try { p.getOutputStream().close(); } catch (Throwable ignored) { }
                    if (p.isAlive()) p.destroyForcibly();
                }
            }
        }
        return desired.equals(getSystemProperty(PROP_FALLBACK_MODE, "").trim());
    }

    private static void scheduleOneShotRadioPowerReload(Context context, final int subId, final String reason) {
        if (context == null || !RADIO_CYCLE_IN_FLIGHT.compareAndSet(false, true)) {
            return;
        }
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        Thread t = new Thread(() -> {
            try {
                try {
                    if (Settings.Global.getInt(appCtx.getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0) != 0) {
                        Log.i(TAG, "skip radio reload (" + reason + "): airplane mode on");
                        return;
                    }
                } catch (Throwable ignored) { }
                TelephonyManager tm = appCtx.getSystemService(TelephonyManager.class);
                if (tm == null || tm.getCallState() != TelephonyManager.CALL_STATE_IDLE) {
                    Log.i(TAG, "skip radio reload (" + reason + "): call not idle");
                    return;
                }
                TelephonyManager tmSub = tm.createForSubscriptionId(subId);
                Method setPower = TelephonyManager.class.getMethod("setRadioPower", boolean.class);
                Object offRes = setPower.invoke(tmSub, Boolean.FALSE);
                Object onRes = null;
                try {
                    Thread.sleep(1000L);
                } finally {
                    onRes = setPower.invoke(tmSub, Boolean.TRUE);
                }
                Log.i(TAG, "radio power reloaded fallbackmode (" + reason + ") off=" + offRes + " on=" + onRes);
                Qcom32VolteImsService.schedulePostEventNotificationSettle("radio_reload_" + reason);
            } catch (Throwable ex) {
                Log.w(TAG, "radio reload err=" + ex.getClass().getSimpleName() + ":" + ex.getMessage());
            } finally {
                RADIO_CYCLE_IN_FLIGHT.set(false);
            }
        }, "wolverine-fb-reload");
        t.setDaemon(true);
        t.start();
    }

    private static void alignWolverineChinaTelecomModeIfNeeded(
            Context context, int subId, boolean suppressLiveRadioCycle, StringBuilder sb) {
        try {
            if (!VolteStatusNotificationLogic.isWolverineDevice(Build.DEVICE)) {
                return;
            }
            TelephonyManager tm = context.getSystemService(TelephonyManager.class);
            if (tm == null) return;
            TelephonyManager tmSub = tm.createForSubscriptionId(subId);
            String simOp = QmiProbeSummaryParser.sanitizeSimOperator(tmSub.getSimOperator());
            if (simOp.isEmpty()) {
                simOp = Qcom32VolteImsService.readSafeSimOperator(context);
            }
            if (simOp.isEmpty()) {
                return;
            }

            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences prefs = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            ContentResolver cr = context.getContentResolver();
            String curProp = getSystemProperty(PROP_FALLBACK_MODE, "").trim();

            if (!VolteStatusNotificationLogic.isChinaTelecom(simOp)) {
                SharedPreferences.Editor ed = prefs.edit();
                boolean prefsChanged = false;
                int origMode = prefs.getInt(
                        KEY_ORIG_GLOBAL_NET_MODE,
                        VolteStatusNotificationLogic.NETWORK_MODE_LTE_CDMA_EVDO_GSM_WCDMA);
                if (prefs.contains(KEY_ORIG_GLOBAL_NET_MODE) && cr != null) {
                    try {
                        Settings.Global.putInt(cr, "preferred_network_mode", origMode);
                    } catch (Exception ignored) { }
                    ed.remove(KEY_ORIG_GLOBAL_NET_MODE);
                    prefsChanged = true;
                }
                Map<String, ?> allSaved = prefs.getAll();
                if (allSaved != null) {
                    for (Map.Entry<String, ?> entry : allSaved.entrySet()) {
                        String k = entry.getKey();
                        if (k == null) continue;
                        if (k.startsWith(KEY_ORIG_SUB_NET_MODE_PREFIX) && entry.getValue() instanceof Integer && cr != null) {
                            try {
                                int savedSubId = Integer.parseInt(k.substring(KEY_ORIG_SUB_NET_MODE_PREFIX.length()));
                                int origSubMode = (Integer) entry.getValue();
                                Settings.Global.putInt(
                                        cr, "preferred_network_mode" + savedSubId, origSubMode >= 0 ? origSubMode : origMode);
                            } catch (Exception ignored) { }
                            ed.remove(k);
                            prefsChanged = true;
                        } else if (k.startsWith(KEY_ORIG_NET_MASK_PREFIX) && entry.getValue() instanceof Long) {
                            try {
                                int savedSubId = Integer.parseInt(k.substring(KEY_ORIG_NET_MASK_PREFIX.length()));
                                long origMask = (Long) entry.getValue();
                                if (SubscriptionManager.isValidSubscriptionId(savedSubId) && origMask > 0L) {
                                    tm.createForSubscriptionId(savedSubId).setPreferredNetworkTypeBitmask(origMask);
                                }
                            } catch (Exception ignored) { }
                            ed.remove(k);
                            prefsChanged = true;
                        }
                    }
                }
                boolean propRestored = false;
                if (prefs.getBoolean(KEY_FALLBACK_MANAGED, false)) {
                    String origProp = prefs.getString(KEY_ORIG_FALLBACK_PROP, "");
                    boolean ok = origProp.equals(curProp);
                    if (!ok) {
                        ok = writeFallbackModeProperty(origProp);
                        propRestored = ok;
                    }
                    if (ok) {
                        ed.remove(KEY_FALLBACK_MANAGED);
                        ed.remove(KEY_ORIG_FALLBACK_PROP);
                        prefsChanged = true;
                    }
                }
                if (prefsChanged) {
                    ed.commit();
                    sb.append("(restored_non_ct=").append(origMode)
                            .append(",fb_restored=").append(propRestored).append(')');
                }
                if (propRestored && !suppressLiveRadioCycle) {
                    scheduleOneShotRadioPowerReload(context, subId, "restore_non_ct");
                }
                return;
            }

            int targetMode = VolteStatusNotificationLogic.NETWORK_MODE_LTE_GSM_WCDMA;
            long targetMask = VolteStatusNotificationLogic.BITMASK_LTE_GSM_WCDMA;
            String targetProp = VolteStatusNotificationLogic.targetWolverineFallbackModeProp(Build.DEVICE, simOp);

            int curGlobal = cr != null
                    ? Settings.Global.getInt(
                            cr,
                            "preferred_network_mode",
                            VolteStatusNotificationLogic.NETWORK_MODE_LTE_CDMA_EVDO_GSM_WCDMA)
                    : targetMode;
            int curSubMode = cr != null
                    ? Settings.Global.getInt(cr, "preferred_network_mode" + subId, -1)
                    : targetMode;
            long curMask = tmSub.getPreferredNetworkTypeBitmask();

            SharedPreferences.Editor saveEd = prefs.edit();
            boolean savedAny = false;
            if (!prefs.contains(KEY_ORIG_GLOBAL_NET_MODE) && cr != null) {
                int toSave = (curGlobal == VolteStatusNotificationLogic.NETWORK_MODE_LTE_ONLY
                        || curGlobal == targetMode)
                        ? VolteStatusNotificationLogic.NETWORK_MODE_LTE_CDMA_EVDO_GSM_WCDMA
                        : curGlobal;
                saveEd.putInt(KEY_ORIG_GLOBAL_NET_MODE, toSave);
                savedAny = true;
            }
            String subModeKey = KEY_ORIG_SUB_NET_MODE_PREFIX + subId;
            if (!prefs.contains(subModeKey) && cr != null) {
                int toSaveSub = (curSubMode == VolteStatusNotificationLogic.NETWORK_MODE_LTE_ONLY
                        || curSubMode == targetMode)
                        ? VolteStatusNotificationLogic.NETWORK_MODE_LTE_CDMA_EVDO_GSM_WCDMA
                        : curSubMode;
                saveEd.putInt(subModeKey, toSaveSub);
                savedAny = true;
            }
            String origMaskKey = KEY_ORIG_NET_MASK_PREFIX + subId;
            if (!prefs.contains(origMaskKey)
                    && curMask > 0L
                    && curMask != VolteStatusNotificationLogic.BITMASK_LTE_ONLY
                    && curMask != targetMask) {
                saveEd.putLong(origMaskKey, curMask);
                savedAny = true;
            }
            if (!prefs.getBoolean(KEY_FALLBACK_MANAGED, false)) {
                saveEd.putString(KEY_ORIG_FALLBACK_PROP, targetProp.equals(curProp) ? "" : curProp);
                saveEd.putBoolean(KEY_FALLBACK_MANAGED, true);
                savedAny = true;
            }
            if (savedAny) {
                saveEd.commit();
            }

            if (!VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                    Build.DEVICE, simOp, curGlobal, curMask, curProp)
                    && curSubMode == targetMode) {
                sb.append("(ct_wolverine_already=9/").append(curMask).append("/fb=").append(curProp).append(')');
                return;
            }

            if (cr != null) {
                if (curGlobal != targetMode) {
                    Settings.Global.putInt(cr, "preferred_network_mode", targetMode);
                }
                if (curSubMode != targetMode) {
                    Settings.Global.putInt(cr, "preferred_network_mode" + subId, targetMode);
                }
            }
            boolean maskOk = true;
            if (!VolteStatusNotificationLogic.isLteGsmWcdmaMask(curMask)) {
                maskOk = tmSub.setPreferredNetworkTypeBitmask(targetMask);
            }
            boolean propChanged = false;
            if (!targetProp.equals(curProp)) {
                propChanged = writeFallbackModeProperty(targetProp);
            }
            String verifyProp = getSystemProperty(PROP_FALLBACK_MODE, "").trim();
            sb.append("(ct_wolverine_align=9,maskOk=").append(maskOk)
                    .append(",prevMask=").append(curMask)
                    .append(",fb=").append(verifyProp).append(')');
            if (propChanged && !suppressLiveRadioCycle) {
                scheduleOneShotRadioPowerReload(context, subId, "ct_fallback_align");
            }
        } catch (Exception ex) {
            sb.append("(ct_net_err=").append(ex.getClass().getSimpleName()).append(')');
        }
    }

    private static void restoreSavedNetworkBitmasksQuietly(Context context) {
        try {
            TelephonyManager tm = context.getSystemService(TelephonyManager.class);
            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences prefs = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            Map<String, ?> all = prefs.getAll();
            SharedPreferences.Editor ed = prefs.edit();
            boolean changed = false;
            ContentResolver cr = context.getContentResolver();
            int origGlobal = prefs.getInt(
                    KEY_ORIG_GLOBAL_NET_MODE,
                    VolteStatusNotificationLogic.NETWORK_MODE_LTE_CDMA_EVDO_GSM_WCDMA);
            if (prefs.contains(KEY_ORIG_GLOBAL_NET_MODE) && cr != null) {
                try {
                    Settings.Global.putInt(cr, "preferred_network_mode", origGlobal);
                } catch (Exception ignored) { }
                ed.remove(KEY_ORIG_GLOBAL_NET_MODE);
                changed = true;
            }
            if (all != null) {
                for (Map.Entry<String, ?> entry : all.entrySet()) {
                    String k = entry.getKey();
                    if (k == null) continue;
                    if (k.startsWith(KEY_ORIG_SUB_NET_MODE_PREFIX) && entry.getValue() instanceof Integer && cr != null) {
                        try {
                            int subId = Integer.parseInt(k.substring(KEY_ORIG_SUB_NET_MODE_PREFIX.length()));
                            int savedSub = (Integer) entry.getValue();
                            Settings.Global.putInt(
                                    cr, "preferred_network_mode" + subId, savedSub >= 0 ? savedSub : origGlobal);
                        } catch (Exception ignored) { }
                        ed.remove(k);
                        changed = true;
                    } else if (k.startsWith(KEY_ORIG_NET_MASK_PREFIX)
                            && entry.getValue() instanceof Long
                            && tm != null) {
                        try {
                            int subId = Integer.parseInt(k.substring(KEY_ORIG_NET_MASK_PREFIX.length()));
                            long origMask = (Long) entry.getValue();
                            if (SubscriptionManager.isValidSubscriptionId(subId) && origMask > 0L) {
                                tm.createForSubscriptionId(subId).setPreferredNetworkTypeBitmask(origMask);
                            }
                        } catch (Exception ignored) { }
                        ed.remove(k);
                        changed = true;
                    }
                }
            }
            if (prefs.getBoolean(KEY_FALLBACK_MANAGED, false)) {
                String origProp = prefs.getString(KEY_ORIG_FALLBACK_PROP, "");
                if (writeFallbackModeProperty(origProp)) {
                    ed.remove(KEY_FALLBACK_MANAGED);
                    ed.remove(KEY_ORIG_FALLBACK_PROP);
                    changed = true;
                }
            } else if ("9".equals(getSystemProperty(PROP_FALLBACK_MODE, "").trim())) {
                writeFallbackModeProperty("");
            }
            if (changed) {
                ed.commit();
            }
        } catch (Exception ignored) { }
    }
}
