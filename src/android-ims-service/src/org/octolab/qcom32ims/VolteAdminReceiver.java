package org.octolab.qcom32ims;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * MODIFY_PHONE_STATE-protected administrative receiver supporting explicit
 * CarrierConfig override apply/clear and backend state refresh during deployment & rollback.
 */
public final class VolteAdminReceiver extends BroadcastReceiver {
    public static final String ACTION_ADMIN = "org.octolab.qcom32ims.ACTION_ADMIN";
    private static final ExecutorService ADMIN_EXECUTOR = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "qcom-volte-admin");
        t.setDaemon(true);
        return t;
    });

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        if (!ACTION_ADMIN.equals(intent.getAction())) {
            setResultCode(2);
            setResultData("unexpected_action:" + intent.getAction());
            return;
        }
        String opRaw = intent.getStringExtra("op");
        if (opRaw == null) opRaw = intent.getStringExtra("cmd");
        final String op = (opRaw == null || opRaw.trim().isEmpty()) ? "apply_override" : opRaw.trim();
        final boolean forceSettle = intent.getBooleanExtra("force_settle", true);
        final boolean rebootReq = intent.getBooleanExtra("reboot_required", false);
        final Context appCtx = context.getApplicationContext() != null ? context.getApplicationContext() : context;

        final PendingResult pending = goAsync();
        ADMIN_EXECUTOR.execute(() -> {
            int code = 0;
            String result = "";
            try {
                switch (op) {
                    case "clear_override":
                        result = CarrierConfigBootstrapReceiver.clearOverrideAll(appCtx, "admin_clear");
                        break;
                    case "refresh_backend":
                        result = Qcom32VolteImsService.triggerActiveInstanceRefresh();
                        break;
                    case "notify_check":
                        result = VolteNotificationManager.evaluateSynchronously(
                                appCtx, "admin_notify_check", forceSettle);
                        break;
                    case "apply_override":
                        result = CarrierConfigBootstrapReceiver.adminEnableAndApply(appCtx, rebootReq);
                        if (rebootReq) {
                            String notifyRes = VolteNotificationManager.markRebootRequiredAndNotify(appCtx);
                            result = result + "|" + notifyRes;
                        } else {
                            VolteNotificationManager.evaluateNowAsync(appCtx, "admin_apply", false);
                            Qcom32VolteImsService.schedulePostEventNotificationSettle("admin_apply");
                        }
                        break;
                    default:
                        code = 2;
                        result = "unknown_op:" + op;
                        break;
                }
            } catch (Throwable ex) {
                code = 3;
                result = "admin_err:" + ex.getClass().getSimpleName();
            } finally {
                if (pending != null) {
                    pending.setResultCode(code);
                    pending.setResultData(result);
                    pending.finish();
                }
            }
        });
    }
}
