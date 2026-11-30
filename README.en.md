# Qcom32 VoLTE — Android 11 / 12 calling stack for 32-bit Qualcomm

**Source-available (PolyForm Noncommercial 1.0.0; commercial license available)** · [中文](README.md) · [Devices](devices/README.md) · [Install and rollback](docs/guide/INSTALL_AND_ROLLBACK.md)

Qcom32 VoLTE provides an Android 11 / 12 (API 30–32) IMS service and device-specific modem EFS tooling. One BlackBerry Passport **SQW100-1 / `wolverine`** unit was fully live-verified on the community LineageOS 18.1 `wseries` ROM (Android 11), baseband DI.4.0.1 M8974AAAAANAZM, with China Unicom 46001. On Android 12 (community LineageOS 19.1, API 32, Permissive, with ROM-bundled `com.passport.volte`), the same unit live-verified EFS-only provisioning (`--efs-only`), non-destructive replacement with official `org.octolab.qcom32ims` v2.11 (`--replace-rom-bundled-ims` + 65 s supervisor soak), in-place APK upgrades, and symmetric rollback. Retail Passports require eMMC hardware conversion and a community Android ROM first.

> ⚠️ **Emergency calls are not supported or certified. Keep another phone for emergencies.** On LTE-only networks where 2G/3G have shut down, this device may be unable to reach 110, 112, 119, 120 or 911.
>
> **Modem EFS writes are risky.** Make an independent device-specific EFS backup (for example `modemst1`, `modemst2`, `fsg`) first, keep it off-device, and use at your own risk. The tool automatically saves an inspection log and hashes, **not a complete restorable backup**. Rollback writes fixed values and deletes items; it does not guarantee restoration of original bytes. Verify your own recovery plan.
>
> **v1.2.4-r1 and earlier lack the unverified-edition gate** (still permitting one-click writes on unverified editions), and **v1.2.4-r1 / v1.2.5-r1 falsely reject the real-device `.DI.4.0.1` runtime baseband string and unrooted read-only checks**. Upgrade to v1.2.10-r1; do not use older builds to write on unverified devices.

## Verification checklist

| Item | Evidence |
| --- | --- |
| China Unicom 46001, one `wolverine` (Android 11 / LineageOS 18.1) | Live-verified outgoing and incoming calls, two-way AMR-WB, caller ID, LTE data during calls, USB-unplugged reboot recovery, and all four delivery methods. |
| China Unicom 46001, one `wolverine` (Android 12 / community LineageOS 19.1) | Live-verified on a community Permissive build bundling `com.passport.volte` with AAB982: two-way VoLTE calls on ROM-bundled IMS, `--efs-only` provisioning, non-destructive `--replace-rom-bundled-ims` to official `org.octolab.qcom32ims` v2.11 (with Android 12 persistent XML CarrierConfig fallback and 65 s anti-resurrection soak), in-place `upgrade-apk`, and symmetric `rollback` (manual voice-call confirmation on replaced official IMS 2.11 pending). Standalone `deploy`/`rollback` on clean Android 12 ROMs without bundled IMS and `SELinux=Enforcing` Android 12 are not yet live-verified. |
| China Unicom 46001, one Silver Edition (`oslo`) | Incoming and outgoing calls confirmed on the prepared 20251205 ROM with AAB982. CLI experimental confirmations still apply. |
| China Telecom 46003 / 46011 | LTE and IMS registration verified. A separate 46011 unit had two-way speakerphone audio with a silent earpiece still under investigation. EPS-only `fallbackmode=9` was observed for 149 seconds without drops. |
| China Mobile | **Not tested**. FDD B3/B8 is only a theoretical possibility; Passport lacks TDD B38–41. |
| SMS over IMS | **Not implemented**; the service never claims `CAPABILITY_TYPE_SMS`. |
| Emergency calling, VoWiFi, video calls, supplementary services (forwarding/USSD/UT) | Unsupported or untested; do not rely on them. |
| Non-Chinese carriers, other Passport editions and devices | Not tested; compatibility unknown. |

## Use and rollback

The source defaults to deployment only on `wolverine` (Android 11 / 12, API 30–32). `oslo` (Silver Edition), `wichita` (AT&T), `keian` (Porsche), and generic `wseries` / `windermere` are read-only by default. When a community Android 12 ROM already bundles a fork such as `com.passport.volte`, default `deploy` / `upgrade-apk` continues to block blind overlay installation to prevent dual-IMS `rild_ims0` contention, while `v1.2.10-r1` offers two explicit choices across CLI, desktop GUI, and Android manager: **Mode A (`--efs-only`)** provisions Stage 6A modem EFS and keeps ROM-bundled IMS (works even on `release-keys`), and **Mode B (`--replace-rom-bundled-ims`)** non-destructively disables the bundled package + supervisor without touching `/system_ext`, installs official `org.octolab.qcom32ims` v2.11 (requires `test-keys`), and restores `com.passport.volte` on rollback. Experimental CLI writes require both `--experimental-unverified-edition` and an interactive typed confirmation, or `--i-understand-unverified-baseband-write` as the second non-interactive acknowledgement. The desktop GUI and Android manager do not offer one-click activation for these editions. Rollback remains available for recognized Passport editions; non-Passport baseband writes are blocked.

Deployment also requires no conflicting legacy IMS daemon, both `DI.4.0.1` and `AAAAANAZM` baseband identifiers (matching runtime `.DI.4.0.1-00158-M8974AAAAANAZM-1`), and firmware `build_id:AAB982`; missing or conflicting data blocks writes. Desktop deployment attempts fixed rollback after qualifying post-reboot radio loss, but does not auto-clean on an IMS-only timeout with a ready SIM. Rollback bypasses both deployment gates and cannot guarantee original values or signal recovery. The v1.2.4 safety features were checked offline or with mocks, not on the affected hardware.

```bash
python3 cli/volte_ctl.py status
python3 cli/volte_ctl.py inspect-device
python3 cli/volte_ctl.py deploy                              # wolverine; make independent backup first
python3 cli/volte_ctl.py deploy --efs-only                   # community Android 12 bundled IMS: EFS only
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims    # community Android 12: switch to official IMS 2.11
python3 cli/volte_ctl.py rollback                            # fixed cleanup; restores disabled bundled IMS
python3 cli/gui.py
```

Use the Windows EXE GUI “Run Fixed EFS Cleanup & Uninstall”, or `<EXE> --cli rollback`; the Android manager also has a rollback action. The same original-backup limitation applies. Registration alone does not establish successful calls. Four delivery methods (Windows EXE, Android manager, portable CLI/GUI and ROM integration) were tested end to end only on the one Unicom unit.

After activation, you can uninstall the optional **Qcom32 VoLTE** companion (`org.octolab.qcom32volte`), disconnect the computer, and turn off USB and rooted debugging. Keep **Qcom32 VoLTE IMS** (`org.octolab.qcom32ims`) installed and enabled for native VoLTE. Use Android’s app settings to remove the companion. The rollback action also clears modem configuration.

## v1.2.10-r1 — Dual-mode community Android 12 ROM IMS support & IMS 2.11

- **Dual-mode community Android 12 ROM-bundled IMS support**: Bare `deploy` / `upgrade-apk` still refuses blind overlay installation when `com.passport.volte` is active. Across CLI, Desktop GUI/EXE, and `Qcom32VolteManager` v1.2.10-r1, users now get two explicit modes: **Mode A (`--efs-only`)** writes Stage 6A modem EFS while reusing ROM-bundled IMS (works on `release-keys`), and **Mode B (`--replace-rom-bundled-ims`)** disables the community supervisor (`/data/local/tmp/volte-dual-v6.disabled`) and `com.passport.volte` without modifying `/system_ext`, verifies official `org.octolab.qcom32ims` v2.11 install before writing EFS (auto-restoring on failure), and supports zero-EFS `upgrade-apk --replace-rom-bundled-ims` plus symmetric `rollback`.
- **`Qcom32VolteIms` v2.11 (Android 12 `TeleService` compatibility fix)**: Fixes a real-device `com.android.phone` crash loop on community LineageOS 19.1 builds whose `TeleService.apk` calls `TelephonyPermissions.isShell(int)` missing from `framework.jar`. Probes `isShell(int)` safely via reflection and falls back to writing persistent `carrierconfig-*-override-*.xml` directly as `UID 1001` + `updateConfigForPhoneId()`; also adds `PackageManagerService` `package-restrictions.xml` flush wait before `adb reboot`, `wait_after_reboot()` slow-boot timeout resilience, and desktop high-DPI status banner wrapping.
- **5-phase live Android 12 verification**: Verified end-to-end on one `wolverine` unit (China Unicom 46001, community LineageOS 19.1 `API 32` / `Permissive`): `--efs-only` → `--replace-rom-bundled-ims` + 65 s soak → in-place `upgrade-apk` → symmetric `rollback` → final official `org.octolab.qcom32ims` v2.11 active state (unrooted `UID 2000`). Manual voice-call verification on replaced official IMS 2.11 is pending; standalone deploy on clean Android 12 ROMs without bundled IMS and `SELinux=Enforcing` Android 12 remain untested.

## v1.2.10-r1 downloads

Each asset also has an individual `.sha256` file.

| Asset | R2 mirror | GitHub Release |
| --- | --- | --- |
| Windows EXE | [Download](https://qcom32-downloads.octoooo.com/v1.2.10-r1/qcom32-volte-1.2.10-r1-windows-x64.exe) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.10-r1/qcom32-volte-1.2.10-r1-windows-x64.exe.sha256) | [Download](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/qcom32-volte-1.2.10-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/qcom32-volte-1.2.10-r1-windows-x64.exe.sha256) |
| Manager APK | [Download](https://qcom32-downloads.octoooo.com/v1.2.10-r1/Qcom32VolteManager-1.2.10-r1.apk) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.10-r1/Qcom32VolteManager-1.2.10-r1.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/Qcom32VolteManager-1.2.10-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/Qcom32VolteManager-1.2.10-r1.apk.sha256) |
| IMS APK 2.11 | [Download](https://qcom32-downloads.octoooo.com/v1.2.10-r1/Qcom32VolteIms-2.11-r1-platform.apk) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.10-r1/Qcom32VolteIms-2.11-r1-platform.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/Qcom32VolteIms-2.11-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/Qcom32VolteIms-2.11-r1-platform.apk.sha256) |
| Portable ZIP | [Download](https://qcom32-downloads.octoooo.com/v1.2.10-r1/qcom32-volte-1.2.10-r1-portable.zip) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.10-r1/qcom32-volte-1.2.10-r1-portable.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/qcom32-volte-1.2.10-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/qcom32-volte-1.2.10-r1-portable.zip.sha256) |
| Source ZIP | [Download](https://qcom32-downloads.octoooo.com/v1.2.10-r1/qcom32-volte-1.2.10-r1-source.zip) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.10-r1/qcom32-volte-1.2.10-r1-source.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/qcom32-volte-1.2.10-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/qcom32-volte-1.2.10-r1-source.zip.sha256) |
| Checksums | [SHA256SUMS.txt](https://qcom32-downloads.octoooo.com/v1.2.10-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.10-r1/SHA256SUMS.txt) |

## Local checks

```bash
python3 cli/build_all.py --host-tests-only
python3 cli/volte_ctl.py self-test
python3 .agents/skills/qcom32-volte/scripts/ai_device_helper.py self-test
cd website && npm test
```

## Credits

Thanks to [balika011](https://balika011.hu) for the LineageOS 18.1 `wseries` port and conversion tools ([device tree](https://github.com/BBAndroids/android_device_blackberry_wseries)); guizmox for Passport LineageOS stabilization and community work; and [ikimi615](https://github.com/ikimi615/qualcomm-volte-enabler) for the early `/dev/diag` idea.

## License

Source-available under [PolyForm Noncommercial 1.0.0](LICENSE); a commercial license is available: [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md).

## v1.2.6-r1 (2026-11-15)

- Fixed a baseband preflight false-positive in `v1.2.4-r1` / `v1.2.5-r1`: Android 11 RIL on the verified `wolverine` unit reports `gsm.version.baseband=.DI.4.0.1-00158-M8974AAAAANAZM-1` (without the `MPSS.` prefix). The CLI, GUI/EXE, Manager APK, and AI helper now validate `DI.4.0.1` + `AAAAANAZM` while continuing to strictly require `build_id:AAB982` in `/firmware/image/contents.txt` during root deployment (blocking `DI.2.0.1`, `AAA*`, and missing firmware IDs).
- Fixed unrooted read-only readiness false-positives when ADB Root or local `su` is not enabled yet (requesting root visibility to verify `AAB982` once `DI.4.0.1` + `AAAAANAZM` matches), and added actionable `/dev/diag` rollback recovery guidance for unreachable `MPSS` modems.
- Retains all `v1.2.5-r1` read-only edition gates and corrected claims: `oslo`, `wichita`, `keian`, `wseries`, and `windermere` default to read-only (rollback kept); calls were verified on one SQW100-1 `wolverine` on China Unicom 46001, China Telecom has LTE attach and IMS registration only (calls untested), China Mobile is untested, SMS over IMS is not implemented, emergency calls are unsupported, and fixed rollback cannot guarantee original values. `v1.2.4-r1` and earlier still allow one-click writes on unverified editions; upgrade to `v1.2.6-r1`.
