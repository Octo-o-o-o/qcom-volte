# Qcom VoLTE — Multi-Arch (32-Bit & 64-Bit) Android 11 / 12 Calling Stack for Legacy Qualcomm

**Source-available (PolyForm Noncommercial 1.0.0; commercial license available)** · [中文](README.md) · [Devices](devices/README.md) · [Install and rollback](docs/guide/INSTALL_AND_ROLLBACK.md)

**Qcom VoLTE** (evolved from `qcom32-volte` in `v2.0.0-r1` to a unified Multi-ABI 32-bit & 64-bit stack) provides an Android 11 / 12 (API 30–32) `ImsService` and device-guarded modem EFS / QMI provisioning tooling:

- **BlackBerry Passport (`wolverine` / SQW100-1, 32-bit `MSM8974`)**: One unit fully live-verified on community LineageOS 18.1 (Android 11, `AAB982` `DI.4.0.1 M8974AAAAANAZM`, China Unicom `46001`); the same unit completed two-way Unicom `46001` calls and read-only manager checks on community LineageOS 19.1 (Android 12, API 32, `Permissive`, bundling `com.passport.volte` v2.10).
- **BlackBerry Priv (`venice` / STV100, 64-bit `MSM8992`, NEW in `v2.0.0-r1`)**: One unit live-verified on LineageOS 18.1 (Android 11, `AAQ289` `MPSS.BO.2.6`) with Multi-ABI Fat APK cold-boot registration, 5.1 s airplane-mode recovery, and **live MO/MT voice calls on China Unicom `46001` and China Telecom `46003`/`46011`**; China Mobile `46000` IMS config is ready and pending live SIM confirmation.

> ⚠️ **Emergency calls are not supported or certified. Keep another phone for emergencies.** On LTE-only networks where 2G/3G have shut down, this device may be unable to reach 110, 112, 119, 120 or 911.
>
> **Modem EFS writes are risky.** Make an independent device-specific EFS backup (for example `modemst1`, `modemst2`, `fsg`) first, keep it off-device, and use at your own risk. The tool automatically saves an inspection log and hashes, **not a complete restorable backup**. Rollback performs fixed/symmetric cleanup and does not guarantee restoration of every original byte.
>
> **v1.2.4-r1 and earlier lack the unverified-edition gate** (still permitting one-click writes on unverified editions), **v1.2.4-r1 / v1.2.5-r1 falsely reject the real-device `.DI.4.0.1` runtime baseband string and unrooted read-only checks**, and **v2.0.0-r1–v2.0.3-r1 ARM64 Priv PIE binaries lacked `PT_INTERP`**. Upgrade to `v2.0.4-r1`.

## Verification checklist

| Item | Evidence |
| --- | --- |
| Passport `wolverine` (32-bit, Android 11 / LineageOS 18.1, Unicom `46001`) | Live-verified outgoing and incoming calls, two-way AMR-WB, caller ID, LTE data during calls, USB-unplugged reboot recovery, and all four delivery methods. |
| Passport `wolverine` (32-bit, Android 12 / community LineageOS 19.1, Unicom `46001`) | Live-verified on community `Permissive` ROM (bundling `com.passport.volte` v2.10) with `AAB982`: two-way calls, `--efs-only`, `--replace-rom-bundled-ims` (official `2.11`), zero-EFS `restore-rom-ims`, rollback, and 8h+ soak. Standalone clean Android 12 deploy/rollback and `Enforcing` Android 12 are not yet live-verified. |
| Passport Silver Edition (`oslo`) | Incoming and outgoing Unicom `46001` calls confirmed on prepared `20251205` ROM with `AAB982`. CLI experimental confirmations still apply. |
| Passport Telecom `46003`/`46011` & Mobile | Telecom LTE + IMS verified (separate `46011` unit had speakerphone audio with a silent earpiece; EPS-only `fallbackmode=9` observed 149 s without drops). Passport Mobile **untested** (lacks TDD B38–41). |
| **Priv `venice` (64-bit `MSM8992`, Android 11 / LineageOS 18.1, `AAQ289`)** | One STV100 unit verified on China Unicom `46001` (`SIP/2.0 200 OK`, cold reboot, 5.1 s airplane recovery, MO/MT calls) and China Telecom `46003`/`46011` (MO/MT calls). China Mobile `46000` config is ready and **pending live SIM check**. |
| SMS over IMS | **Not implemented**; the service never claims `CAPABILITY_TYPE_SMS`. |
| Emergency calling, VoWiFi, video calls, supplementary services | Unsupported or untested; do not rely on them. |
| Non-Chinese carriers, other Passport editions and unverified devices | Not tested; compatibility unknown. |

## Quick 3-step start

1. Insert a VoLTE-enabled SIM card, then enable **USB debugging** and **Rooted debugging** in Developer Options.
2. Back up your modem EFS off-device first, connect via USB, and click **1. Check Status** -> **2. Enable VoLTE**.
3. **ROM already includes VoLTE?** The helper automatically recognizes both renamed ROM forks (`com.passport.volte`) and ROM-integrated official `org.octolab.qcom32ims`. If VoLTE is already working, no action is needed; otherwise pick **Option A (Enable Modem Only)**, or switch smoothly between official v2.14 and ROM built-in anytime with **zero modem EFS writes**.

Deployment is enabled by default only on verified **Passport `wolverine`** (Android 11 / 12, API 30–32) and **Priv `venice`** (Android 11, API 30). Other Passport codenames (`oslo`, `wichita`, `keian`, `wseries`, `windermere`) stay read-only by default (rollback kept; CLI experimental opt-ins required).

```bash
python3 cli/volte_ctl.py status                           # Read-only status check
python3 cli/volte_ctl.py inspect-device                   # 100% read-only compatibility audit
python3 cli/volte_ctl.py deploy                           # Auto-selects Passport ARM32 or Priv ARM64
python3 cli/volte_ctl.py deploy --efs-only                # ROM already has VoLTE: enable modem only
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # ROM already has VoLTE: enable modem & switch to official v2.14
python3 cli/volte_ctl.py upgrade-apk --reboot             # Zero EFS writes: in-place upgrade to official v2.14 + reboot check
python3 cli/volte_ctl.py restore-rom-ims                  # Zero EFS writes: switch back to built-in ROM VoLTE
python3 cli/volte_ctl.py rollback                         # Device-specific EFS cleanup & uninstall
python3 cli/gui.py                                        # Launch desktop helper GUI
```

After activation, you can uninstall the optional **Qcom VoLTE** companion (`org.octolab.qcom32volte`) and turn off Rooted debugging. Keep **Qcom VoLTE IMS** (`org.octolab.qcom32ims`) enabled.

## v2.0.4-r1 — Full-Repository Audit Fixes, Priv ARM64 `PT_INTERP` Fix & `QcomVolteIms` v2.14 Security Hardening

- **Critical Priv ARM64 Native C & Rollback Safety Fixes** (Passport 32-bit `pp_regconfig_provision_v6` & `libimsa_probe.so` remain 100% byte-identical):
  1. **Restored ARM64 PIE `PT_INTERP=/system/bin/linker64` (`v2.0.0-r1`–`v2.0.3-r1` caused guaranteed `SIGSEGV 139` on Priv)**: Fixed `-Wl,-u,priv_arm64_interpreter` in `cli/build_all.py` and added build-time ELF `PT_INTERP` and Multi-ABI APK `.so` verification;
  2. **Fixed mutating QMI msg IDs in read-only `imsa_probe_arm64_main.c --probe-pdc-wds`**: Replaced `WDS_CREATE_PROFILE (0x0027)` / `PDC_SET_SELECTED_CONFIG (0x0023)` with strictly read-only `0x002A` / `0x0022` / `0x0024` and a 3-state atomic RX ring;
  3. **Safer Priv Rollback & DIAG Framing**: Stopped rollback from clobbering `/data/ps_sys_data_configurations.txt` (`cmnet`), added automatic rollback on provisioning failure, added `--delete-ims-profile` run BEFORE `--rollback-venice-volte` so `EFS_SYNC` persists WDS profile deletion, refused `--imss-enable-volte` (`0x0053`), and hardened DIAG F3 bad-CRC resync;
- **Android `QcomVolteIms` `v2.14`, `QcomVolteManager` `v2.0.4-r1`, CLI/GUI & AI Skill Hardening**:
  4. **IPC Security & Call-State Defenses**: Added caller-UID allowlist (`0`/`1000`/`1001`/`2000` + official packages) on `VolteStatusProvider`, rejected unknown `VolteAdminReceiver` ops off the main thread, fixed MO-replaces-MO `callIndex` reuse, prevented `REQ_8` on IDLE sessions, implemented immediate fail callbacks for unsupported `merge()`/`update()`/`extendToConference()`, gated remote hold on MT `+CSSU`, moved slow QMI status out of `STATE_LOCK`, and preserved runtime baseband strings during PII redaction;
  5. **Cross-Architecture Protection**: Fixed Manager App executing 32-bit probe / falsely blocking Priv with `imsqmidaemon`; CLI & GUI now auto-resolve provisioners from live identity and refuse cross-architecture binary pushes;
  6. **Skills, Docs, ROM Integration & Website Fixes**: Fixed `ai_device_helper.py` Priv SDK routing, preflight ordering, and Windows `cp1252` output; split `config_ims_mmtel_package` into `TeleService` overlay; fixed `MSM8974_PORTING_GUIDE` EFS path and website language-switch loop, CSP inline style, and WCAG AA contrast.
- **Verification note**: Passport ARM32 native binaries and signing certificates are byte-identical to `v2.0.3-r1`. Priv ARM64 C fixes, `QcomVolteIms` `v2.14`, `QcomVolteManager` `v2.0.4-r1`, and desktop/web updates are verified via full offline host test suites (629 C + 257 IMS + 169 Manager + CLI/Skill/website tests) and ELF audits; **live hardware confirmation is pending**.

## v2.0.4-r1 downloads

Each asset also has an individual `.sha256` file.

| Asset | R2 mirror (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [Download](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe.sha256) |
| Manager APK | [Download](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk.sha256) |
| Multi-ABI IMS APK 2.14 | [Download](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk.sha256) |
| Portable ZIP | [Download](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip.sha256) |
| Source ZIP | [Download](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip.sha256) |
| Checksums | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.4-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/SHA256SUMS.txt) |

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
