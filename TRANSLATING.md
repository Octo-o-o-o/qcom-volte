# Translating Qcom VoLTE (BB10 Passport / BlackBerry Priv)

All three user-facing components load language packs dynamically from JSON files — no Java or Python UI code changes are required to add a new language such as Vietnamese (`vi`).

## 1. JSON Schema

Every translation file uses UTF-8 JSON (no BOM):

```json
{
  "_meta": {
    "code": "vi",
    "name": "Vietnamese",
    "native_name": "Tiếng Việt",
    "direction": "ltr"
  },
  "strings": {
    "lang_auto": "Theo ngôn ngữ hệ thống"
  }
}
```

- Missing keys automatically fall back to English (`en.json`).
- Keep placeholders intact (`{0}`, `{1}` or named `{ver}`, `{target}`); you may reorder placeholders for natural grammar.

## 2. Language Pack Locations

| Component | Folder | Discovery |
| --- | --- | --- |
| IMS Service (`Qcom32VolteIms.apk`) | `src/android-ims-service/assets/i18n/<lang>.json` | Automatically enumerated from APK `assets/i18n/` |
| VoLTE Manager (`Qcom32VolteManager.apk`) | `src/android-volte-manager/assets/i18n/<lang>.json` | Automatically enumerated by `I18nCatalog`; picker lists `"auto"` -> `"en"` -> `"zh"` -> alphabetical |
| Desktop GUI (`cli/gui.py` & `QcomVoLTE.exe`) | `i18n/desktop/<lang>.json` | Automatically discovered by `cli/i18n.py` and bundled by `cli/build_windows_exe.py` |

## 3. Adding Vietnamese (`vi.json`)

1. Copy `en.json` to `vi.json` in each folder above:
   - `src/android-ims-service/assets/i18n/vi.json`
   - `src/android-volte-manager/assets/i18n/vi.json`
   - `i18n/desktop/vi.json`
2. Set `_meta`:
   - `"code": "vi"`, `"name": "Vietnamese"`, `"native_name": "Tiếng Việt"`, `"direction": "ltr"`.
3. Translate all string values under `"strings"` without renaming keys.
4. Run verification before submitting a Pull Request:

```bash
python tools/check_i18n.py
python cli/build_all.py --java-verify-only
python cli/gui.py --ui-self-test /tmp/qcom_volte_ui.json
cd website && npm test
```
