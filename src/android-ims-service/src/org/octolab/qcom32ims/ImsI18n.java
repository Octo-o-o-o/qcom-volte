package org.octolab.qcom32ims;

import android.content.Context;
import android.content.res.AssetManager;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Locale;

/**
 * Android AssetManager loader around {@link ImsI18nCatalog}.
 */
public final class ImsI18n {
    private static volatile ImsI18nCatalog cachedCatalog;
    private final ImsI18nCatalog catalog;
    private final String activeCode;

    private ImsI18n(ImsI18nCatalog catalog, String activeCode) {
        this.catalog = catalog;
        this.activeCode = activeCode;
    }

    public static ImsI18n forContext(Context context) {
        ImsI18nCatalog cat = cachedCatalog;
        if (cat == null && context != null) {
            synchronized (ImsI18n.class) {
                cat = cachedCatalog;
                if (cat == null) {
                    cat = loadFromAssets(context.getAssets());
                    cachedCatalog = cat;
                }
            }
        }
        if (cat == null) {
            cat = new ImsI18nCatalog();
        }
        String tag = Locale.getDefault().toLanguageTag();
        String code = ImsI18nCatalog.resolveTag(tag, cat.availableCodes());
        return new ImsI18n(cat, code);
    }

    private static ImsI18nCatalog loadFromAssets(AssetManager assets) {
        ImsI18nCatalog cat = new ImsI18nCatalog();
        if (assets == null) {
            return cat;
        }
        try {
            String[] names = assets.list("i18n");
            if (names == null) {
                return cat;
            }
            Arrays.sort(names);
            for (String name : names) {
                if (name == null || !name.endsWith(".json")) {
                    continue;
                }
                try (InputStream in = assets.open("i18n/" + name);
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

    public String languageCode() {
        return activeCode;
    }

    public String tr(String key) {
        return catalog.tr(activeCode, key);
    }

    public String trf(String key, String... args) {
        return catalog.trf(activeCode, key, args);
    }
}
