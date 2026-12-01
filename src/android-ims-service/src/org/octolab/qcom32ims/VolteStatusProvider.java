package org.octolab.qcom32ims;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Binder;
import android.os.Bundle;
import android.os.Process;

/**
 * Read-only, zero-PII status ContentProvider ({@code content://org.octolab.qcom32ims.status})
 * hosted inside the {@code :qcom32ims} process.
 *
 * Allows the companion app ({@code org.octolab.qcom32volte}) and ADB/system/phone diagnostics
 * to inspect live {@code rild_ims0}, {@code QMI_IMSA}, and Android {@code ImsService} registration
 * health while blocking untrusted third-party apps from reading telephony state or starving Binder
 * threads in {@code :qcom32ims}.
 */
public final class VolteStatusProvider extends ContentProvider {
    public static final String AUTHORITY = "org.octolab.qcom32ims.status";
    public static final String METHOD_GET_STATUS = "get_status";
    private static final String COMPANION_PKG = "org.octolab.qcom32volte";
    private static final String SELF_PKG = "org.octolab.qcom32ims";
    private static final String PHONE_PKG = "com.android.phone";

    @Override
    public boolean onCreate() {
        return true;
    }

    private boolean isCallerAllowed(Context ctx) {
        int uid = Binder.getCallingUid();
        if (uid == 0 || uid == Process.SYSTEM_UID || uid == Process.PHONE_UID || uid == Process.SHELL_UID) {
            return true;
        }
        String callingPkg = getCallingPackage();
        if (COMPANION_PKG.equals(callingPkg) || SELF_PKG.equals(callingPkg) || PHONE_PKG.equals(callingPkg)) {
            return true;
        }
        if (ctx == null) {
            return false;
        }
        try {
            PackageManager pm = ctx.getPackageManager();
            if (pm != null) {
                String[] pkgs = pm.getPackagesForUid(uid);
                if (pkgs != null) {
                    for (String pkg : pkgs) {
                        if (COMPANION_PKG.equals(pkg) || SELF_PKG.equals(pkg) || PHONE_PKG.equals(pkg)) {
                            return true;
                        }
                    }
                }
            }
        } catch (Exception ignored) { }
        return false;
    }

    @Override
    public Bundle call(String method, String arg, Bundle extras) {
        if (!METHOD_GET_STATUS.equals(method)) {
            return null;
        }
        Context ctx = getContext();
        if (!isCallerAllowed(ctx)) {
            return null;
        }
        long ident = Binder.clearCallingIdentity();
        try {
            return Qcom32VolteImsService.buildSanitizedStatusBundle(ctx);
        } finally {
            Binder.restoreCallingIdentity(ident);
        }
    }

    @Override
    public Cursor query(
            Uri uri,
            String[] projection,
            String selection,
            String[] selectionArgs,
            String sortOrder) {
        return null;
    }

    @Override
    public String getType(Uri uri) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("VolteStatusProvider is strictly read-only");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("VolteStatusProvider is strictly read-only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("VolteStatusProvider is strictly read-only");
    }
}
