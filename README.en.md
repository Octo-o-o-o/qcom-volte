# Qcom VoLTE — Multi-Arch (32-Bit & 64-Bit) Android 11 / 12 Calling Stack for Legacy Qualcomm

**Source-available (PolyForm Noncommercial 1.0.0; commercial license available)** · [中文](README.md) · [Devices](devices/README.md) · [Install and rollback](docs/guide/INSTALL_AND_ROLLBACK.md)

**Qcom VoLTE** (evolved from `qcom32-volte` in `v2.0.0-r1` to a unified Multi-ABI 32-bit & 64-bit stack) provides an Android 11 / 12 (API 30–32) `ImsService` and device-guarded modem EFS / QMI provisioning tooling:

- **BlackBerry Passport (`wolverine` / SQW100-1, 32-bit `MSM8974`)**: One unit fully live-verified on community LineageOS 18.1 (Android 11, `AAB982` `DI.4.0.1 M8974AAAAANAZM`, China Unicom `46001`); the same unit completed two-way Unicom `46001` calls and read-only manager checks on community LineageOS 19.1 (Android 12, API 32, `Permissive`, bundling `com.passport.volte` v2.10).
- **BlackBerry Priv (`venice` / STV100, 64-bit `MSM8992`, NEW in `v2.0.0-r1`)**: One unit live-verified on LineageOS 18.1 (Android 11, `AAQ289` `MPSS.BO.2.6`) with Multi-ABI Fat APK cold-boot registration, 5.1 s airplane-mode recovery, and **live MO/MT voice calls on China Unicom `46001` and China Telecom `46003`/`46011`**; China Mobile `46000` IMS config is ready and pending live SIM confirmation.

> ⚠️ **Emergency calls are not supported or certified. Keep another phone for emergencies.** On LTE-only networks where 2G/3G have shut down, this device may be unable to reach 110, 112, 119, 120 or 911.
>
> **Modem EFS writes are risky.** Make an independent device-specific EFS backup (for example `modemst1`, `modemst2`, `fsg`) first, keep it off-device, and use at your own risk. The tool automatically saves an inspection log and hashes, **not a complete restorable backup**. Rollback performs fixed/symmetric cleanup and does not guarantee restoration of every original byte.
>
> **v1.2.4-r1 and earlier lack the unverified-edition gate** (still permitting one-click writes on unverified editions), and **v1.2.4-r1 / v1.2.5-r1 falsely reject the real-device `.DI.4.0.1` runtime baseband string and unrooted read-only checks**. Upgrade to `v2.0.0-r1`.

## Verification checklist

| Item | Evidence |
| --- | --- |
| Passport `wolverine` (32-bit, Android 11 / LineageOS 18.1, Unicom `46001`) | Live-verified outgoing and incoming calls, two-way AMR-WB, caller ID, LTE data during calls, USB-unplugged reboot recovery, and all four delivery methods. |
| Passport `wolverine` (32-bit, Android 12 / community LineageOS 19.1, Unicom `46001`) | Live-verified LTE attach, IMS registration, two-way VoLTE calls, and zero-su status on community `Permissive` ROM bundling `com.passport.volte` with `AAB982`; `v2.0.0-r1` adds explicit `--efs-only` and `--replace-rom-bundled-ims` modes. Standalone clean Android 12 deploy/rollback and `Enforcing` Android 12 are not yet live-verified. |
| Passport Silver Edition (`oslo`) | Incoming and outgoing Unicom `46001` calls confirmed on prepared `20251205` ROM with `AAB982`. CLI experimental confirmations still apply. |
| Passport Telecom `46003`/`46011` & Mobile | Telecom LTE + IMS verified (separate `46011` unit had speakerphone audio with a silent earpiece; EPS-only `fallbackmode=9` observed 149 s without drops). Passport Mobile **untested** (lacks TDD B38–41). |
| **Priv `venice` (64-bit `MSM8992`, Android 11 / LineageOS 18.1, `AAQ289`)** | One STV100 unit verified on China Unicom `46001` (`SIP/2.0 200 OK`, cold reboot, 5.1 s airplane recovery, MO/MT calls) and China Telecom `46003`/`46011` (MO/MT calls). China Mobile `46000` config is ready and **pending live SIM check**. |
| SMS over IMS | **Not implemented**; the service never claims `CAPABILITY_TYPE_SMS`. |
| Emergency calling, VoWiFi, video calls, supplementary services | Unsupported or untested; do not rely on them. |
| Non-Chinese carriers, other Passport editions and unverified devices | Not tested; compatibility unknown. |

## Use and rollback

Deployment is enabled by default only on verified **Passport `wolverine`** (Android 11 / 12, API 30–32) and **Priv `venice`** (Android 11, API 30). Other Passport codenames (`oslo`, `wichita`, `keian`, `wseries`, `windermere`) default to read-only (rollback kept; CLI experimental writes require dual explicit confirmations). Unverified 32/64-bit devices remain read-only with 4-Gate readiness inspection and `.agents/skills/qcom-volte/` AI self-adaptation.

- **Passport preflight**: Blocks active legacy IMS daemons (`imsqmidaemon`, etc.) and requires `DI.4.0.1` + `AAAAANAZM` baseband and firmware `build_id:AAB982`. When Android 12 bundles `com.passport.volte`, default overlay installs stay blocked while explicit `--efs-only` (reuse built-in IMS) and reversible `--replace-rom-bundled-ims` (`test-keys`, zero `/system_ext` writes) are supported.
- **Priv preflight**: Requires `MPSS.BO.2.6` / `M8994FAAAANAZM` baseband and firmware `build_id:AAQ289`; runs `venice_qmi_ctl_arm64` (WDS `Profile3` + `QMI_DSD` APN mapping; **NEVER sends `QMI_IMSS 0x0053`**) + `venice_efs_provision_arm64 --provision-venice-volte` (53 Standalone Hexagon DCM items, keeping `qp_ims_config[3]=00`) with symmetric `--rollback-venice-volte`.

```bash
python3 cli/volte_ctl.py status
python3 cli/volte_ctl.py inspect-device
python3 cli/volte_ctl.py deploy                           # Auto-selects Passport ARM32 or Priv ARM64
python3 cli/volte_ctl.py deploy --efs-only                # Android 12 ROM-bundled IMS Mode A
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # Android 12 ROM-bundled IMS Mode B (reversible)
python3 cli/volte_ctl.py rollback                         # Device-specific EFS cleanup & uninstall
python3 cli/gui.py
```

After activation, you can uninstall the optional **Qcom VoLTE** companion (`org.octolab.qcom32volte`) and turn off Rooted debugging. Keep **Qcom VoLTE IMS** (`org.octolab.qcom32ims`, technical package preserved for seamless v1.x upgrades) enabled.

## v2.0.0-r1 — Smooth upgrade to `qcom-volte`, BlackBerry Priv 64-bit support & Android 12 dual modes

- **Unified brand `qcom-volte`**: Public repository renamed to [`Octo-o-o-o/qcom-volte`](https://github.com/Octo-o-o-o/qcom-volte) (permanent GitHub redirect from `qcom32-volte`), website at [`qcom-volte.octoooo.com`](https://qcom-volte.octoooo.com/) (301 redirects from `qcom32-volte.octoooo.com` & `passport-volte.octoooo.com`), keeping all prior immutable `v1.0.0-r1`–`v1.2.9-r1` releases and in-place APK upgrades intact.
- **BlackBerry Priv (`venice` / `MSM8992` / `arm64-v8a`)**: Added `src/modem-efs-provisioner-msm8992/`, ARM64 `libimsa_probe.so`, and Multi-ABI Fat `QcomVolteIms` APK (`armeabi-v7a` + `arm64-v8a`) while keeping Passport ARM32 binaries bit-for-bit identical to `v1.2.9-r1`.
- **Android 12 ROM-bundled IMS dual safe modes**: Added explicit `--efs-only` and non-destructive `--replace-rom-bundled-ims` modes alongside `wait_after_reboot` retry hardening.

## v2.0.0-r1 downloads

Each asset also has an individual `.sha256` file.

| Asset | R2 mirror (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [Download](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe.sha256) |
| Manager APK | [Download](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk.sha256) |
| Multi-ABI IMS APK 2.10 | [Download](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk.sha256) |
| Portable ZIP | [Download](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip.sha256) |
| Source ZIP | [Download](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip.sha256) | [Download](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip.sha256) |
| Checksums | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.0-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/SHA256SUMS.txt) |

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
