# Qcom VoLTE — Multi-Arch (32-Bit & 64-Bit) Android 11 / 12 Calling Stack for Legacy Qualcomm

**Source-available (PolyForm Noncommercial 1.0.0; commercial license available)** · [中文](README.md) · [Translating](TRANSLATING.md) · [Devices](devices/README.md) · [Install and rollback](docs/guide/INSTALL_AND_ROLLBACK.md)

**Qcom VoLTE** (evolved from `qcom32-volte` in `v2.0.0-r1` to a unified Multi-ABI 32-bit & 64-bit stack) provides an Android 11 / 12 (API 30–32) `ImsService` and device-guarded modem EFS / QMI provisioning tooling:

- **BlackBerry Passport (`wolverine` / SQW100-1 & other Passport codenames, 32-bit `MSM8974`)**: One SQW100-1 `wolverine` unit is fully live-verified on community LineageOS 18.1 (Android 11, `AAB982` `DI.4.0.1 M8974AAAAANAZM`, China Unicom `46001`) and community LineageOS 19.1 (Android 12, API 32, `Permissive`, bundling `com.passport.volte` v2.10). Starting with `v2.0.5-r1`, experimental Passport codenames (`oslo` Silver Edition, `wichita`, `keian`, `wseries`, `windermere`) are unlocked across the desktop GUI, Android Manager app, and CLI behind explicit typed risk confirmation (`I UNDERSTAND UNVERIFIED BASEBAND WRITE`) and mandatory SHA-256-verified raw EFS partition backup (`modemst1`/`modemst2`/`fsg`) before any write (external tester confirmed Passport Silver Edition `oslo` working on China Telecom `46011` with `v2.15`).
- **BlackBerry Priv (`venice` / STV100, 64-bit `MSM8992`)**: One unit live-verified on LineageOS 18.1 (Android 11, `AAQ289` `MPSS.BO.2.6`) with Multi-ABI Fat APK cold-boot registration, 5.1 s airplane-mode recovery, and **live MO/MT voice calls on China Unicom `46001` and China Telecom `46003`/`46011`**. Following a 5-image offline `NON-HLOS` binary audit, `v2.0.5-r1` also unlocks sibling `MPSS.BO.2.6.2.C2` stock basebands (`AAV985`, `AAW068`, `AAQ280`, `AAQ281` — no downgrade to `AAQ289` required) behind typed confirmation and mandatory off-device raw EFS partition backup (external tester confirmed `AAW068` working on China Telecom `46011` with `v2.15`); China Mobile `46000` IMS config is ready and pending live SIM confirmation.

> ⚠️ **Emergency calls are not supported or certified. Keep another phone for emergencies.** On LTE-only networks where 2G/3G have shut down, this device may be unable to reach 110, 112, 119, 120 or 911.
>
> **Modem EFS writes are risky.** Make an independent device-specific EFS backup (`modemst1`, `modemst2`, `fsg`) first, keep it off-device, and use at your own risk. `v2.0.5-r1` adds a standalone `backup-efs` command and enforces mandatory raw EFS partition backup before experimental Passport/Priv baseband writes; ordinary inspection logs and hashes remain **not a complete restorable backup**, and fixed/symmetric rollback does not guarantee restoration of every original byte.
>
> **Community-extensible multi-language (`v2.0.6-r1` / `QcomVolteIms v2.16`)**: Added dynamic JSON language packs across `QcomVolteIms`, `QcomVolteManager`, and the Desktop GUI/CLI (`Follow System` / `English` / `简体中文`, global English fallback, zero-code community drop-in such as Vietnamese `vi.json`; see [TRANSLATING.md](TRANSLATING.md)).
>
> **CRITICAL UPGRADE NOTICE (Upgrade to `v2.0.6-r1` immediately)**: **`v2.0.4-r1` (`QcomVolteIms v2.14`) contained a P0 `RADIO_STATE_ON` regression** (comparing against `2` instead of Qualcomm QCRIL's real `10`, locking real Passport & Priv units in permanent "IMS Not Registered"). **`v2.0.5-r1` and latest `v2.0.6-r1` (`QcomVolteIms v2.16`) fix this completely** via a zero-EFS in-place APK upgrade. Earlier `v1.2.4-r1` lacked the edition gate, `v1.2.4-r1`/`v1.2.5-r1` falsely rejected `.DI.4.0.1` runtime basebands, and `v2.0.0-r1`–`v2.0.3-r1` Priv ARM64 PIE binaries lacked `PT_INTERP`. Upgrade to **`v2.0.6-r1`**.

## Verification checklist

| Item | Evidence |
| --- | --- |
| Passport `wolverine` (32-bit, Android 11 / LineageOS 18.1, Unicom `46001`) | Live-verified outgoing and incoming calls, two-way AMR-WB, caller ID, LTE data during calls, USB-unplugged reboot recovery, and all four delivery methods. |
| Passport `wolverine` (32-bit, Android 12 / community LineageOS 19.1, Unicom `46001`) | Live-verified on community `Permissive` ROM (bundling `com.passport.volte` v2.10) with `AAB982`: two-way calls, `--efs-only`, `--replace-rom-bundled-ims` (official `2.11`), zero-EFS `restore-rom-ims`, rollback, and 8h+ soak. Standalone clean Android 12 deploy/rollback and `Enforcing` Android 12 are not yet live-verified. |
| Passport Silver Edition (`oslo`) & other Passport codenames (`wichita`/`keian`/`wseries`/`windermere`) | Incoming/outgoing Unicom `46001` calls confirmed on one `oslo` unit on prepared `20251205` ROM + `AAB982`, and an external tester confirmed `oslo` on China Telecom `46011` with `v2.0.5-r1` (`v2.15`). Unlocked in GUI, Manager `v2.0.5-r1`, and CLI with typed risk confirmation + mandatory raw EFS partition backup before writing. |
| Passport Telecom `46003`/`46011` & Mobile | Telecom LTE + IMS verified (separate `46011` unit had speakerphone audio with a silent earpiece; EPS-only `fallbackmode=9` observed 149 s without drops; external tester confirmed `oslo` Telecom `46011` working on `v2.0.5-r1`). Passport Mobile **untested** (lacks TDD B38–41). |
| **Priv `venice` (64-bit `MSM8992`, Android 11 / LineageOS 18.1, `AAQ289` + offline-audited `AAV985`/`AAW068`/`AAQ280`/`AAQ281`)** | One STV100 (`AAQ289`) verified on China Unicom `46001` (`SIP/2.0 200 OK`, cold reboot, 5.1 s airplane recovery, MO/MT calls) and China Telecom `46003`/`46011` (MO/MT calls). Sibling `MPSS.BO.2.6.2.C2` basebands (`AAV985`/`AAW068`/`AAQ280`/`AAQ281`) unlocked via 5-image offline audit with typed confirmation + mandatory raw EFS backup (external tester confirmed `AAW068` Telecom `46011` working on `v2.0.5-r1`). China Mobile `46000` config is ready and **pending live SIM check**. |
| SMS over IMS | **Not implemented**; the service never claims `CAPABILITY_TYPE_SMS`. |
| Emergency calling, VoWiFi, video calls, supplementary services | Unsupported or untested; do not rely on them. |
| Non-Chinese carriers and other unverified devices | Not tested; non-Passport / non-Priv devices stay strictly read-only with 4-Gate inspection & AI porting workflow. |

## Quick 3-step start

1. Insert a VoLTE-enabled SIM card, then enable **USB debugging** and **Rooted debugging** in Developer Options.
2. Connect via USB and click **1. Check Status** -> **2. Enable VoLTE** (verified Passport `wolverine` & Priv `AAQ289` activate directly; experimental Passport codenames & offline-audited Priv basebands `AAV985`/`AAW068`/`AAQ280`/`AAQ281` prompt for typed confirmation and automatically capture a SHA-256-verified raw EFS partition backup before writing).
3. **ROM already includes VoLTE?** The helper automatically recognizes both renamed ROM forks (`com.passport.volte`) and ROM-integrated official `org.octolab.qcom32ims`. If VoLTE is already working, no action is needed; otherwise pick **Option A (Enable Modem Only)**, or switch smoothly between official `v2.15` and ROM built-in anytime with **zero modem EFS writes**.

Passport editions (`wolverine`, `oslo`, `wichita`, `keian`, `wseries`, `windermere`, Android 11 / 12, API 30–32) and Priv `venice` (`AAQ289` plus offline-audited `AAV985`/`AAW068`/`AAQ280`/`AAQ281`, Android 11, API 30) are all accessible across the desktop GUI, Android Manager `v2.0.5-r1`, and CLI, with strict typed confirmation and mandatory raw EFS backup for experimental editions/basebands. Non-Passport / non-Priv models remain strictly read-only.

```bash
python3 cli/volte_ctl.py status                           # Read-only status check
python3 cli/volte_ctl.py inspect-device                   # 100% read-only compatibility audit
python3 cli/volte_ctl.py backup-efs                       # Pull SHA-256-verified raw modemst1/modemst2/fsg partitions to PC
python3 cli/volte_ctl.py deploy                           # Auto-selects Passport ARM32 or Priv ARM64 (verified primary models)
python3 cli/volte_ctl.py deploy --experimental-unverified-edition   # Experimental Passport codenames (auto raw EFS backup first)
python3 cli/volte_ctl.py deploy --experimental-priv-baseband        # Offline-audited Priv basebands (auto raw EFS backup first)
python3 cli/volte_ctl.py deploy --efs-only                # ROM already has VoLTE: enable modem only
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # ROM already has VoLTE: enable modem & switch to official v2.15
python3 cli/volte_ctl.py upgrade-apk --reboot             # Zero EFS writes: in-place upgrade from v2.14 to official v2.15
python3 cli/volte_ctl.py restore-rom-ims                  # Zero EFS writes: switch back to built-in ROM VoLTE
python3 cli/volte_ctl.py rollback                         # Device-specific EFS cleanup & uninstall
python3 cli/gui.py                                        # Launch desktop helper GUI
```

After activation, you can uninstall the optional **Qcom VoLTE** companion (`org.octolab.qcom32volte`) and turn off Rooted debugging. Keep **Qcom VoLTE IMS** (`org.octolab.qcom32ims`) enabled.

## v2.0.5-r1 — Critical `QcomVolteIms v2.15` Radio-State Fix, Unlocked Passport Editions & 5 Stock Priv Basebands, Mandatory Raw EFS Backup

- **P0 Emergency Fix: `QcomVolteIms` `2.15-qcom32-volte` (`versionCode=16`)**:
  1. **Fixed `RADIO_STATE_ON` wire mismatch (`2` -> `10`) that broke registration in `v2.0.4-r1` (`v2.14`)**: Disassembly of live Passport (32-bit) and Priv (64-bit) `libril-qc-qmi-1.so` confirmed Qualcomm QCRIL sends `UNSOL_RADIO_STATE_CHANGED (213)` with `RADIO_STATE_ON = 10` on `rild_ims0`. The polling pause added in `v2.14` compared against `2`, permanently pinning real phones in `radio_off_10` ("IMS Not Registered"). `v2.15` fixes `RADIO_STATE_ON = 10` (also accepting `2`), adds an `UNSOL 204 REGISTERED` fail-safe, and exposes `radioState=`/`radioOn=` in `dumpsys`. **All `v2.0.4-r1` users should immediately upgrade via zero-EFS `upgrade-apk --reboot` or the GUI/Manager "Upgrade VoLTE Service v2.15" button.**
- **Unlocked Passport Editions & Offline-Audited Priv `MPSS.BO.2.6.2.C2` Basebands (GUI + Manager `v2.0.5-r1` + CLI)**:
  2. **5-image Priv `NON-HLOS` offline binary audit**: Verified `AAV985`, `AAW068`, `AAQ280`, and `AAQ281` share 100% byte-identical `SW_DEFAULT`/`HW_DEFAULT` MCFG blocks and identical IMS/DCM/OMA-DM subsystems with live-verified `AAQ289` — **no downgrade to `AAQ289` required**.
  3. **Unified activation UX with mandatory raw EFS partition backup**: Desktop GUI and `QcomVolteManager v2.0.5-r1` no longer grey out `oslo`/`wichita`/`keian`/`wseries`/`windermere` or offline-audited Priv basebands. Instead, users complete a typed risk confirmation (`I UNDERSTAND UNVERIFIED BASEBAND WRITE`) and the tool **automatically captures and SHA-256-verifies raw `modemst1`/`modemst2`/`fsg` (+ `fsc`) partition images** to PC or `/sdcard/Download/QcomVolte-EFS-Backup-*` before any modem write. Also adds standalone `volte_ctl.py backup-efs` and raises `adb install -r` timeout from 35 s to 120 s.
- **Verification note**: External user live-confirmed `v2.0.5-r1` (`v2.15`) working cleanly on **both** a BlackBerry Passport Silver Edition (`oslo`) and a BlackBerry Priv (`AAW068`) on China Telecom `46011`. Passport ARM32 native binaries and signing certificates remain 100% byte-identical to `v2.0.3-r1` / `v2.0.4-r1`, and all offline host/CI suites pass (629 C + 266 IMS + 203 Manager + 335 CLI + 79 AI Skill + website tests).

## v2.0.5-r1 downloads

Each asset also has an individual `.sha256` file.

| Asset | R2 mirror (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [Download](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe.sha256) |
| Manager APK | [Download](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk.sha256) |
| Multi-ABI IMS APK 2.15 | [Download](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk.sha256) |
| Portable ZIP | [Download](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip.sha256) |
| Source ZIP | [Download](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip.sha256) |
| Checksums | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.5-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/SHA256SUMS.txt) |

## Local checks

```bash
python3 cli/build_all.py --host-tests-only
python3 cli/volte_ctl.py self-test
python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py self-test
python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py validate-profile
cd website && npm test
```

## Credits

Thanks to [balika011](https://balika011.hu) for the LineageOS 18.1 `wseries` and `venice` ports and conversion tools ([Passport device tree](https://github.com/BBAndroids/android_device_blackberry_wseries)); guizmox for Passport LineageOS stabilization and community work; and [ikimi615](https://github.com/ikimi615/qualcomm-volte-enabler) for the early `/dev/diag` idea.

## License

Source-available under [PolyForm Noncommercial 1.0.0](LICENSE); a commercial license is available: [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md).
