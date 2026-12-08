package org.octolab.qcom32volte;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Pure-Java i18n catalog for {@code org.octolab.qcom32volte} (zero Android SDK dependency).
 * Supports dynamic JSON pack loading, canonical English ({@code "en"}) fallback, single-pass
 * {@code {0}}..{@code {3}} placeholder substitution, and deterministic picker ordering.
 */
public final class I18nCatalog {
    public static final class Pack {
        public final String code;
        public final String name;
        public final String nativeName;
        public final String direction;
        public final Map<String, String> strings;

        public Pack(String code, String name, String nativeName, String direction, Map<String, String> strings) {
            this.code = code;
            this.name = name;
            this.nativeName = nativeName;
            this.direction = direction;
            this.strings = Collections.unmodifiableMap(new LinkedHashMap<>(strings));
        }
    }

    public static final class LangOption {
        public final String code;
        public final String name;
        public final String nativeName;

        public LangOption(String code, String name, String nativeName) {
            this.code = code;
            this.name = name;
            this.nativeName = nativeName;
        }
    }

    private final Map<String, Pack> packs = new LinkedHashMap<>();

    public void addPackJson(String jsonText) {
        if (jsonText == null || jsonText.trim().isEmpty()) {
            return;
        }
        Pack pack = parsePack(jsonText);
        if (pack != null && !pack.code.isEmpty()) {
            packs.put(pack.code, pack);
        }
    }

    public Set<String> availableCodes() {
        return Collections.unmodifiableSet(packs.keySet());
    }

    public Pack getPack(String code) {
        return packs.get(code);
    }

    public static String resolveTag(String rawLocale, Set<String> codes) {
        if (codes == null || codes.isEmpty()) {
            return "en";
        }
        String norm = rawLocale == null ? "" : rawLocale.trim().toLowerCase(Locale.ROOT).replace('_', '-');
        if (norm.isEmpty()) {
            return codes.contains("en") ? "en" : codes.iterator().next();
        }
        if (codes.contains(norm)) {
            return norm;
        }
        if (norm.startsWith("zh") && codes.contains("zh")) {
            return "zh";
        }
        int dash = norm.indexOf('-');
        if (dash > 0) {
            String base = norm.substring(0, dash);
            if (codes.contains(base)) {
                return base;
            }
        }
        return codes.contains("en") ? "en" : codes.iterator().next();
    }

    public List<String> orderedCodes() {
        List<String> out = new ArrayList<>();
        if (packs.containsKey("en")) {
            out.add("en");
        }
        if (packs.containsKey("zh")) {
            out.add("zh");
        }
        List<String> rest = new ArrayList<>();
        for (String c : packs.keySet()) {
            if (!"en".equals(c) && !"zh".equals(c)) {
                rest.add(c);
            }
        }
        Collections.sort(rest, String::compareTo);
        out.addAll(rest);
        return out;
    }

    public List<LangOption> availableLanguages(String activeEffectiveCode) {
        List<LangOption> opts = new ArrayList<>();
        String autoLabel = tr(activeEffectiveCode, "lang_auto");
        if ("lang_auto".equals(autoLabel) || autoLabel.isEmpty()) {
            autoLabel = "Follow System";
        }
        opts.add(new LangOption("auto", autoLabel, autoLabel));
        for (String code : orderedCodes()) {
            Pack p = packs.get(code);
            if (p != null) {
                opts.add(new LangOption(p.code, p.name, p.nativeName));
            }
        }
        return opts;
    }

    public String tr(String langCode, String key) {
        if (key == null || key.isEmpty()) {
            return "";
        }
        Pack p = packs.get(langCode);
        if (p != null) {
            String val = p.strings.get(key);
            if (val != null && !val.isEmpty()) {
                return val;
            }
        }
        Pack en = packs.get("en");
        if (en != null) {
            String val = en.strings.get(key);
            if (val != null && !val.isEmpty()) {
                return val;
            }
        }
        return key;
    }

    public String trf(String langCode, String key, String... args) {
        return substitutePlaceholders(tr(langCode, key), args);
    }

    public static String substitutePlaceholders(String tmpl, String... args) {
        if (tmpl == null || args == null || args.length == 0) {
            return tmpl == null ? "" : tmpl;
        }
        StringBuilder sb = new StringBuilder(tmpl.length() + 24);
        int n = tmpl.length();
        int i = 0;
        while (i < n) {
            char c = tmpl.charAt(i);
            if (c == '{') {
                int j = i + 1;
                int idx = 0;
                boolean hasDigit = false;
                while (j < n && tmpl.charAt(j) >= '0' && tmpl.charAt(j) <= '9') {
                    hasDigit = true;
                    idx = idx * 10 + (tmpl.charAt(j) - '0');
                    j++;
                }
                if (hasDigit && j < n && tmpl.charAt(j) == '}' && idx >= 0 && idx < args.length) {
                    sb.append(args[idx] == null ? "" : args[idx]);
                    i = j + 1;
                    continue;
                }
            }
            sb.append(c);
            i++;
        }
        return sb.toString();
    }

    static Pack parsePack(String src) {
        JsonParser parser = new JsonParser(src);
        Object root = parser.parseValue();
        if (!(root instanceof Map)) {
            return null;
        }
        @SuppressWarnings("unchecked")
        Map<String, Object> top = (Map<String, Object>) root;
        String code = "";
        String name = "";
        String nativeName = "";
        String direction = "ltr";
        Object metaObj = top.get("_meta");
        if (metaObj instanceof Map) {
            @SuppressWarnings("unchecked")
            Map<String, Object> meta = (Map<String, Object>) metaObj;
            code = strVal(meta.get("code")).toLowerCase(Locale.ROOT);
            name = strVal(meta.get("name"));
            nativeName = strVal(meta.get("native_name"));
            String dir = strVal(meta.get("direction")).toLowerCase(Locale.ROOT);
            if ("rtl".equals(dir)) {
                direction = "rtl";
            }
        }
        Map<String, String> strings = new LinkedHashMap<>();
        Object strObj = top.get("strings");
        if (strObj instanceof Map) {
            @SuppressWarnings("unchecked")
            Map<String, Object> rawStrs = (Map<String, Object>) strObj;
            for (Map.Entry<String, Object> e : rawStrs.entrySet()) {
                if (e.getValue() instanceof String) {
                    strings.put(e.getKey(), (String) e.getValue());
                }
            }
        }
        if (code.isEmpty()) {
            return null;
        }
        if (nativeName.isEmpty()) {
            nativeName = name.isEmpty() ? code : name;
        }
        if (name.isEmpty()) {
            name = nativeName;
        }
        return new Pack(code, name, nativeName, direction, strings);
    }

    private static String strVal(Object o) {
        return o instanceof String ? ((String) o).trim() : "";
    }

    private static final class JsonParser {
        private final String s;
        private int pos = 0;

        JsonParser(String s) {
            this.s = s;
        }

        Object parseValue() {
            skipWs();
            if (pos >= s.length()) {
                return null;
            }
            char c = s.charAt(pos);
            if (c == '{') {
                return parseObject();
            }
            if (c == '"') {
                return parseString();
            }
            if (c == '[') {
                skipArray();
                return null;
            }
            int start = pos;
            while (pos < s.length()) {
                char ch = s.charAt(pos);
                if (ch == ',' || ch == '}' || ch == ']' || ch <= ' ') {
                    break;
                }
                pos++;
            }
            return s.substring(start, pos);
        }

        private Map<String, Object> parseObject() {
            Map<String, Object> map = new LinkedHashMap<>();
            pos++;
            while (pos < s.length()) {
                skipWs();
                if (pos < s.length() && s.charAt(pos) == '}') {
                    pos++;
                    return map;
                }
                if (pos >= s.length() || s.charAt(pos) != '"') {
                    return map;
                }
                String key = parseString();
                skipWs();
                if (pos < s.length() && s.charAt(pos) == ':') {
                    pos++;
                }
                Object val = parseValue();
                if (key != null && val != null) {
                    map.put(key, val);
                }
                skipWs();
                if (pos < s.length() && s.charAt(pos) == ',') {
                    pos++;
                } else if (pos < s.length() && s.charAt(pos) == '}') {
                    pos++;
                    return map;
                }
            }
            return map;
        }

        private void skipArray() {
            int depth = 0;
            while (pos < s.length()) {
                char c = s.charAt(pos++);
                if (c == '"') {
                    pos--;
                    parseString();
                } else if (c == '[') {
                    depth++;
                } else if (c == ']') {
                    depth--;
                    if (depth <= 0) {
                        return;
                    }
                }
            }
        }

        private String parseString() {
            pos++;
            StringBuilder sb = new StringBuilder();
            while (pos < s.length()) {
                char c = s.charAt(pos++);
                if (c == '"') {
                    return sb.toString();
                }
                if (c == '\\' && pos < s.length()) {
                    char esc = s.charAt(pos++);
                    switch (esc) {
                        case '"':
                        case '\\':
                        case '/':
                            sb.append(esc);
                            break;
                        case 'b':
                            sb.append('\b');
                            break;
                        case 'f':
                            sb.append('\f');
                            break;
                        case 'n':
                            sb.append('\n');
                            break;
                        case 'r':
                            sb.append('\r');
                            break;
                        case 't':
                            sb.append('\t');
                            break;
                        case 'u':
                            if (pos + 4 <= s.length()) {
                                String hex = s.substring(pos, pos + 4);
                                try {
                                    sb.append((char) Integer.parseInt(hex, 16));
                                } catch (NumberFormatException ignored) { }
                                pos += 4;
                            }
                            break;
                        default:
                            sb.append(esc);
                            break;
                    }
                } else {
                    sb.append(c);
                }
            }
            return sb.toString();
        }

        private void skipWs() {
            while (pos < s.length()) {
                char c = s.charAt(pos);
                if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\ufeff') {
                    pos++;
                } else {
                    break;
                }
            }
        }
    }
}
