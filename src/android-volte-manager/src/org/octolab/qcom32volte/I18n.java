package org.octolab.qcom32volte;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.AssetManager;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

/**
 * Android SharedPreferences + AssetManager wrapper around {@link I18nCatalog}.
 */
public final class I18n {
    private static final String PREFS_NAME = "qcom32_volte_i18n";
    private static final String KEY_PREF_LANG = "language";

    private final Context appContext;
    private final I18nCatalog catalog;
    private String preference;
    private String effectiveCode;

    public I18n(Context context) {
        this.appContext = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        this.catalog = loadCatalog(this.appContext.getAssets());
        SharedPreferences prefs = this.appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        this.preference = prefs.getString(KEY_PREF_LANG, "auto");
        if (this.preference == null || this.preference.trim().isEmpty()) {
            this.preference = "auto";
        }
        recomputeEffective();
    }

    private static I18nCatalog loadCatalog(AssetManager assets) {
        I18nCatalog cat = new I18nCatalog();
        if (assets == null) {
            return cat;
        }
        try {
            String[] files = assets.list("i18n");
            if (files == null) {
                return cat;
            }
            Arrays.sort(files);
            for (String f : files) {
                if (f == null || !f.endsWith(".json")) {
                    continue;
                }
                try (InputStream in = assets.open("i18n/" + f);
                     ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                    byte[] buf = new byte[4096];
                    int n;
                    while ((n = in.read(buf)) != -1) {
                        out.write(buf, 0, n);
                    }
                    cat.addPackJson(new String(out.toByteArray(), StandardCharsets.UTF_8));
                } catch (IOException ignored) { }
            }
        } catch (IOException ignored) { }
        return cat;
    }

    private void recomputeEffective() {
        if ("auto".equals(preference)) {
            effectiveCode = I18nCatalog.resolveTag(Locale.getDefault().toLanguageTag(), catalog.availableCodes());
        } else {
            effectiveCode = I18nCatalog.resolveTag(preference, catalog.availableCodes());
        }
    }

    public String getPreference() {
        return preference;
    }

    public String getEffectiveCode() {
        return effectiveCode;
    }

    public void setLanguage(String code) {
        String cleaned = code == null ? "" : code.trim();
        if (cleaned.isEmpty() || "auto".equalsIgnoreCase(cleaned)) {
            preference = "auto";
        } else {
            preference = I18nCatalog.resolveTag(cleaned, catalog.availableCodes());
        }
        recomputeEffective();
        appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .edit()
                .putString(KEY_PREF_LANG, preference)
                .apply();
    }

    public List<I18nCatalog.LangOption> availableLanguages() {
        return catalog.availableLanguages(effectiveCode);
    }

    public String currentDisplayName() {
        if ("auto".equals(preference)) {
            return tr("lang_auto");
        }
        I18nCatalog.Pack p = catalog.getPack(effectiveCode);
        return p != null ? p.nativeName : effectiveCode;
    }

    public String tr(String key) {
        return catalog.tr(effectiveCode, key);
    }

    public String trf(String key, String... args) {
        return catalog.trf(effectiveCode, key, args);
    }
}
