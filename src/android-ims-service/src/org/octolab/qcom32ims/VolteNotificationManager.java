package org.octolab.qcom32ims;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.Settings;
import android.service.notification.StatusBarNotification;
import android.telephony.TelephonyManager;
import android.util.Log;
import java.io.FileInputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Direct-Boot-safe Android 11 system notification publisher for {@code org.octolab.qcom32ims}.
 *
 * Requires ZERO {@code <uses-permission>} declarations on Android 11 (API 30), preserving
 * {@code com.android.phone}'s exact granted permissions under {@code sharedUserId="android.uid.phone"}.
 */
public final class VolteNotificationManager {
    private static final String TAG = "Qcom32VolteNotify";
    public static final String CHANNEL_ID = "qcom32_volte_status";
    public static final int NOTIFICATION_ID = 32011;
    private static final String PREFS_NAME = "volte_notification_state";
    private static final String COMPANION_PKG = "org.octolab.qcom32volte";

    private static final Object STATE_LOCK = new Object();
    private static final ExecutorService WORKER = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "qcom32-volte-notify");
        t.setDaemon(true);
        return t;
    });

    private static volatile String lastSummary = "idle";
    private static volatile String lastKind = VolteStatusNotificationLogic.Kind.NONE.name();
    private static volatile String lastTitle = "";

    private VolteNotificationManager() {}

    public static String getLastSummary() {
        return lastSummary;
    }

    public static String getLastKind() {
        return lastKind;
    }

    public static String getLastTitle() {
        return lastTitle;
    }

    public static void onSimAbsentAsync(Context context) {
        if (context == null) return;
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        WORKER.execute(() -> {
            synchronized (STATE_LOCK) {
                try {
                    if (CarrierConfigBootstrapReceiver.isBootstrapDisabled(appCtx)) {
                        return;
                    }
                    VolteStatusNotificationLogic.SessionState cur = loadState(appCtx);
                    VolteStatusNotificationLogic.Decision dec =
                            VolteStatusNotificationLogic.onSimAbsent(
                                    cur, readBootToken(appCtx), SystemClock.elapsedRealtime());
                    saveState(appCtx, dec.nextState);
                    applyDecision(appCtx, dec, "sim_absent");
                } catch (Exception ex) {
                    Log.w(TAG, "onSimAbsent err=" + ex.getClass().getSimpleName());
                }
            }
        });
    }

    public static String markRebootRequiredAndNotify(Context context) {
        if (context == null) return "null_context";
        Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        synchronized (STATE_LOCK) {
            try {
                boolean en = isEnglishLocale();
                VolteStatusNotificationLogic.SessionState cur = loadState(appCtx);
                VolteStatusNotificationLogic.Decision dec =
                        VolteStatusNotificationLogic.markRebootRequired(cur, readBootToken(appCtx), en);
                saveState(appCtx, dec.nextState);
                applyDecision(appCtx, dec, "mark_reboot_required");
                return lastSummary;
            } catch (Exception ex) {
                lastSummary = "mark_reboot_err:" + ex.getClass().getSimpleName();
                Log.w(TAG, lastSummary);
                return lastSummary;
            }
        }
    }

    public static void cancelAllAndReset(Context context) {
        if (context == null) return;
        Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        synchronized (STATE_LOCK) {
            try {
                Context deCtx = appCtx.createDeviceProtectedStorageContext();
                deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).edit().clear().commit();
            } catch (Exception ignored) { }
            try {
                NotificationManager nm = appCtx.getSystemService(NotificationManager.class);
                if (nm != null) {
                    nm.cancel(NOTIFICATION_ID);
                }
            } catch (Exception ignored) { }
            lastKind = VolteStatusNotificationLogic.Kind.NONE.name();
            lastTitle = "";
            lastSummary = "reset_and_cancelled";
        }
    }

    public static void onPackageReplacedAsync(Context context) {
        if (context == null) return;
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        WORKER.execute(() -> {
            synchronized (STATE_LOCK) {
                try {
                    if (CarrierConfigBootstrapReceiver.isBootstrapDisabled(appCtx)) {
                        return;
                    }
                    VolteStatusNotificationLogic.SessionState cur = loadState(appCtx);
                    VolteStatusNotificationLogic.SessionState next =
                            VolteStatusNotificationLogic.onPackageReplaced(cur, readBootToken(appCtx));
                    saveState(appCtx, next);
                } catch (Exception ex) {
                    Log.w(TAG, "onPackageReplaced err=" + ex.getClass().getSimpleName());
                }
            }
            evaluateSynchronously(appCtx, "pkg_replaced", false);
        });
    }

    public static void evaluateNowAsync(Context context, String trigger, boolean settleWindowElapsed) {
        if (context == null) return;
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        WORKER.execute(() -> evaluateSynchronously(appCtx, trigger, settleWindowElapsed));
    }

    public static String evaluateSynchronously(Context context, String trigger, boolean settleWindowElapsed) {
        if (context == null) return "null_context";
        Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        try {
            // Gather potentially slow QMI subprocess + TelephonyManager snapshot OUTSIDE STATE_LOCK
            // so cancelAllAndReset() and markRebootRequiredAndNotify() never stall behind a QMI probe.
            String bootToken = readBootToken(appCtx);
            boolean bootstrapDisabled = CarrierConfigBootstrapReceiver.isBootstrapDisabled(appCtx);

            int simState = TelephonyManager.SIM_STATE_UNKNOWN;
            try {
                TelephonyManager tm = appCtx.getSystemService(TelephonyManager.class);
                if (tm != null) {
                    simState = tm.getSimState();
                }
            } catch (Exception ignored) { }
            boolean airplaneMode = false;
            try {
                airplaneMode = Settings.Global.getInt(
                        appCtx.getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0) != 0;
            } catch (Exception ignored) { }
            boolean simAbsent = (simState == TelephonyManager.SIM_STATE_ABSENT);
            boolean simReady = (simState == TelephonyManager.SIM_STATE_READY);

            Bundle status = bootstrapDisabled
                    ? new Bundle()
                    : Qcom32VolteImsService.buildSanitizedStatusBundle(appCtx);
            String simOp = status.getString("sim_operator", "");
            String rawSimState = status.getString("sim_state", "");
            if (!simOp.isEmpty()) {
                simReady = true;
            }
            boolean radioUnavailable = !airplaneMode
                    && !simAbsent
                    && !simReady
                    && simOp.isEmpty()
                    && rawSimState.trim().isEmpty()
                    && simState == TelephonyManager.SIM_STATE_UNKNOWN;
            String netType = status.getString("network_type", "");
            boolean imsHealthy = status.getBoolean("volte_healthy", false)
                    || (status.getBoolean("voice_ims_ready", false)
                            && status.getInt("published_framework_reg", -1) == RilImsWire.REG_STATE_REGISTERED);
            int qmiTestMode = status.getInt("test_mode", -1);
            boolean qmiProbeAvailable = status.getBoolean("qmi_probe_available", false);

            synchronized (STATE_LOCK) {
                boolean latestDisabled = CarrierConfigBootstrapReceiver.isBootstrapDisabled(appCtx);
                VolteStatusNotificationLogic.EvalInput input = new VolteStatusNotificationLogic.EvalInput(
                        bootToken,
                        bootstrapDisabled || latestDisabled,
                        simAbsent,
                        simReady,
                        simOp,
                        netType,
                        Build.DEVICE,
                        imsHealthy,
                        settleWindowElapsed,
                        qmiTestMode,
                        isEnglishLocale(),
                        SystemClock.elapsedRealtime(),
                        radioUnavailable,
                        qmiProbeAvailable);

                VolteStatusNotificationLogic.SessionState cur = loadState(appCtx);
                if (trigger != null
                        && (trigger.startsWith("admin_") || trigger.startsWith("pkg_replaced"))
                        && !isStatusNotificationActive(appCtx)) {
                    cur = VolteStatusNotificationLogic.onPackageReplaced(cur, bootToken);
                }
                VolteStatusNotificationLogic.Decision dec = VolteStatusNotificationLogic.evaluate(cur, input);
                saveState(appCtx, dec.nextState);
                applyDecision(appCtx, dec, trigger);
                return lastSummary;
            }
        } catch (Exception ex) {
            lastSummary = trigger + ":err=" + ex.getClass().getSimpleName();
            Log.w(TAG, lastSummary);
            return lastSummary;
        }
    }

    private static void applyDecision(
            Context context,
            VolteStatusNotificationLogic.Decision dec,
            String trigger) {
        lastKind = dec.nextState.lastPostedKind;
        lastTitle = dec.nextState.lastPostedTitle;

        if (dec.action == VolteStatusNotificationLogic.Action.NOOP) {
            lastSummary = trigger + ":noop:" + dec.reason + ":activeKind=" + lastKind;
            return;
        }

        NotificationManager nm = context.getSystemService(NotificationManager.class);
        if (nm == null) {
            lastSummary = trigger + ":missing_nm";
            return;
        }

        if (dec.action == VolteStatusNotificationLogic.Action.CANCEL) {
            nm.cancel(NOTIFICATION_ID);
            lastSummary = trigger + ":cancelled:" + dec.reason;
            Log.i(TAG, lastSummary);
            return;
        }

        ImsI18n i18n = ImsI18n.forContext(context);
        ensureChannel(nm, i18n);

        String carrierShort = (dec.carrierKey != null && !dec.carrierKey.isEmpty())
                ? i18n.tr(dec.carrierKey)
                : (dec.carrierPlmn != null && !dec.carrierPlmn.isEmpty() ? ("PLMN " + dec.carrierPlmn) : "");
        String carrierFull = (dec.carrierKey != null && !dec.carrierKey.isEmpty()
                && dec.carrierPlmn != null && !dec.carrierPlmn.isEmpty())
                ? (carrierShort + " (" + dec.carrierPlmn + ")")
                : carrierShort;

        String titleArg = ("notif_swap_active_title".equals(dec.titleKey)
                || "notif_active_title".equals(dec.titleKey)
                || "notif_wait_4g_title".equals(dec.titleKey)
                || "notif_lte_pending_title".equals(dec.titleKey))
                ? carrierShort
                : "";
        String bodyArg;
        if ("notif_wait_4g_cmcc_body".equals(dec.bodyKey) || "notif_wait_4g_body".equals(dec.bodyKey)) {
            bodyArg = dec.networkLabel;
        } else if ("notif_swap_active_body".equals(dec.bodyKey)
                || "notif_active_body".equals(dec.bodyKey)
                || "notif_swap_reboot_body".equals(dec.bodyKey)
                || "notif_modem_inactive_body".equals(dec.bodyKey)
                || "notif_lte_pending_body".equals(dec.bodyKey)) {
            bodyArg = carrierFull;
        } else {
            bodyArg = "";
        }
        String renderedTitle = (dec.titleKey != null && !dec.titleKey.isEmpty())
                ? (titleArg.isEmpty() ? i18n.tr(dec.titleKey) : i18n.trf(dec.titleKey, titleArg))
                : dec.title;
        if (renderedTitle.equals(dec.titleKey)) {
            renderedTitle = dec.title;
        }
        String renderedBody = (dec.bodyKey != null && !dec.bodyKey.isEmpty())
                ? (bodyArg.isEmpty() ? i18n.tr(dec.bodyKey) : i18n.trf(dec.bodyKey, bodyArg))
                : dec.body;
        if (renderedBody.equals(dec.bodyKey)) {
            renderedBody = dec.body;
        }

        PendingIntent tapIntent = buildTapPendingIntent(context);
        int accentArgb = (dec.kind == VolteStatusNotificationLogic.Kind.ACTIVATED) ? 0xFF2E654D : 0xFF984B3E;

        Notification.Builder nb = new Notification.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_volte)
                .setContentTitle(renderedTitle)
                .setContentText(renderedBody)
                .setStyle(new Notification.BigTextStyle().bigText(renderedBody))
                .setColor(accentArgb)
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setCategory(Notification.CATEGORY_STATUS)
                .setShowWhen(true)
                .setWhen(System.currentTimeMillis());

        if (tapIntent != null) {
            nb.setContentIntent(tapIntent);
        }

        nm.notify(NOTIFICATION_ID, nb.build());
        lastSummary = trigger + ":posted:" + dec.kind.name();
        Log.i(TAG, lastSummary + " title=" + renderedTitle);
    }

    private static void ensureChannel(NotificationManager nm, ImsI18n i18n) {
        String name = i18n.tr("notif_channel_name");
        String desc = i18n.tr("notif_channel_desc");
        NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID, name, NotificationManager.IMPORTANCE_DEFAULT);
        ch.setDescription(desc);
        ch.enableVibration(false);
        ch.setSound(null, null);
        ch.setShowBadge(false);
        ch.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        nm.createNotificationChannel(ch);
    }

    private static PendingIntent buildTapPendingIntent(Context context) {
        try {
            Intent target = context.getPackageManager().getLaunchIntentForPackage(COMPANION_PKG);
            if (target == null) {
                target = new Intent(Settings.ACTION_DATA_ROAMING_SETTINGS);
            }
            target.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            return PendingIntent.getActivity(
                    context,
                    0,
                    target,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        } catch (Exception ex) {
            return null;
        }
    }

    private static boolean isStatusNotificationActive(Context context) {
        try {
            NotificationManager nm = context.getSystemService(NotificationManager.class);
            if (nm == null) return false;
            StatusBarNotification[] active = nm.getActiveNotifications();
            if (active == null) return false;
            for (StatusBarNotification sbn : active) {
                if (sbn != null && sbn.getId() == NOTIFICATION_ID) {
                    return true;
                }
            }
        } catch (Exception ignored) { }
        return false;
    }

    private static boolean isEnglishLocale() {
        String lang = Locale.getDefault().getLanguage();
        return lang == null || !lang.toLowerCase(Locale.ROOT).startsWith("zh");
    }

    static String readBootToken(Context context) {
        try (InputStream in = new FileInputStream("/proc/sys/kernel/random/boot_id")) {
            byte[] buf = new byte[64];
            int n = in.read(buf);
            if (n > 0) {
                String id = new String(buf, 0, n, StandardCharsets.UTF_8).trim();
                if (!id.isEmpty()) {
                    return id;
                }
            }
        } catch (Exception ignored) { }
        if (context != null) {
            try {
                int bootCount = Settings.Global.getInt(
                        context.getContentResolver(), Settings.Global.BOOT_COUNT, -1);
                if (bootCount >= 0) {
                    return "boot_count_" + bootCount;
                }
            } catch (Exception ignored) { }
        }
        long bootEpochBucket = (System.currentTimeMillis() - SystemClock.elapsedRealtime()) / 15000L;
        return "epoch_" + bootEpochBucket;
    }

    private static VolteStatusNotificationLogic.SessionState loadState(Context context) {
        VolteStatusNotificationLogic.SessionState st = new VolteStatusNotificationLogic.SessionState();
        try {
            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences p = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            st.bootToken = p.getString("bootToken", "");
            st.activeSimOperator = p.getString("activeSimOperator", "");
            st.swapSeq = p.getInt("swapSeq", 0);
            st.sawSimAbsentInBoot = p.getBoolean("sawSimAbsentInBoot", false);
            st.hotSwappedInBoot = p.getBoolean("hotSwappedInBoot", false);
            st.pendingRebootBootToken = p.getString("pendingRebootBootToken", "");
            st.notifiedActivatedInSession = p.getBoolean("notifiedActivatedInSession", false);
            st.lastPostedFingerprint = p.getString("lastPostedFingerprint", "");
            st.lastPostedKind = p.getString("lastPostedKind", VolteStatusNotificationLogic.Kind.NONE.name());
            st.lastPostedTitle = p.getString("lastPostedTitle", "");
        } catch (Exception ignored) { }
        return st;
    }

    private static void saveState(Context context, VolteStatusNotificationLogic.SessionState st) {
        try {
            Context deCtx = context.createDeviceProtectedStorageContext();
            SharedPreferences p = deCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            p.edit()
                    .putString("bootToken", st.bootToken)
                    .putString("activeSimOperator", st.activeSimOperator)
                    .putInt("swapSeq", st.swapSeq)
                    .putBoolean("sawSimAbsentInBoot", st.sawSimAbsentInBoot)
                    .putBoolean("hotSwappedInBoot", st.hotSwappedInBoot)
                    .putString("pendingRebootBootToken", st.pendingRebootBootToken)
                    .putBoolean("notifiedActivatedInSession", st.notifiedActivatedInSession)
                    .putString("lastPostedFingerprint", st.lastPostedFingerprint)
                    .putString("lastPostedKind", st.lastPostedKind)
                    .putString("lastPostedTitle", st.lastPostedTitle)
                    .commit();
        } catch (Exception ignored) { }
    }
}
