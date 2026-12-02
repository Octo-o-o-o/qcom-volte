---
name: qcom-volte
description: >-
  Identifies connected or user-named phones, checks compatibility, deploys or rolls back native
  4G VoLTE on verified BlackBerry Passport `wolverine` (32-bit MSM8974, Android 11 / 12, API 30-32)
  and BlackBerry Priv `venice` (64-bit MSM8992, Android 11, API 30, AAQ289 + offline-audited
  AAV985/AAW068/AAQ280/AAQ281 MPSS.BO.2.6.2.C2), supports guarded experimental activation with
  mandatory raw EFS backup on Passport editions (oslo, wichita, keian, wseries, windermere), detects
  ROM-bundled IMS forks (`com.passport.volte`) to avoid dual-IMS conflicts, and guides safe 4-gate
  VoLTE porting and LineageOS 18.1 / 19.1 preparation for candidate MSM8974/APQ8084 devices
  (Samsung Galaxy S5 `klte`, Xiaomi Mi 4 `cancro`, LG G3 `d855`, OnePlus One `bacon`, Sony Xperia
  Z1/Z2/Z3, HTC One M8, Moto X 2014, Nexus 6). Use whenever the user asks to check device support,
  flash/enable/debug/upgrade/rollback VoLTE, or adapt a legacy 32-bit/64-bit Qualcomm phone
  （识别手机型号、刷机与激活高通32位/64位老旗舰安卓11/12 VoLTE、移植新机型或回滚基带配置）.
---

# Qcom VoLTE — AI Device Routing, Deployment & Safe Porting Skill

This project is source-available (PolyForm Noncommercial 1.0.0; commercial license available).

**Verified Hardware & Honest Carrier Scope**:
- **BlackBerry Passport (`wolverine` / `SQW100-1`, 32-bit `MSM8974`)**: Only one SQW100-1 `wolverine` / China Unicom `46001` has complete call and four-method verification on Android 11 (LineageOS 18.1). On Android 12 (LineageOS 19.1, API 31/32), live LTE attach, IMS registration, and two-way calls were verified on one `wolverine` unit with China Unicom `46001` on a community Permissive ROM that bundles `com.passport.volte`; standalone `deploy` and `rollback` on clean Android 12 ROMs without bundled IMS have not been live-tested yet. On Passport, China Telecom `46003`/`46011` has LTE attach and IMS registration only (EPS-only fix: 149 s without drops); China Mobile is untested (FDD B3/B8 theoretical; Passport lacks TDD B38–41).
- **BlackBerry Priv (`venice` / `STV100`, 64-bit `MSM8992`, LineageOS 18.1 Android 11, `AAQ289` + offline-audited `AAV985`/`AAW068`/`AAQ280`/`AAQ281` `MPSS.BO.2.6.2.C2`)**: One `AAQ289` `venice` unit live-verified with China Unicom `46001` (`SIP/2.0 200 OK`, `QMI_IMSA reg_status=2, voip=2, voip_rat=1`, Multi-ABI Fat APK `mImsRegistered=true`, unattended cold reboot, 5.1 s airplane-mode recovery) and **live MO/MT voice calls confirmed on China Unicom `46001` and China Telecom `46003`/`46011`**; sibling `MPSS.BO.2.6.2.C2` stock basebands (`AAV985`, `AAW068`, `AAQ280`, `AAQ281`) passed a 5-image offline `NON-HLOS` binary audit (byte-identical `SW_DEFAULT`/`HW_DEFAULT` MCFG blocks) and are unlocked via typed confirmation + mandatory raw EFS partition backup (external tester confirmed `AAW068` working on China Telecom `46011` with `v2.0.5-r1` / `v2.15`); China Mobile `46000` IMS config is ready and pending live SIM confirmation.
- **Shared Boundaries**: SMS over IMS is not implemented. Emergency calls are unsupported and uncertified; keep another phone. VoWiFi, video, supplementary services and non-Chinese carriers are unsupported or untested.

EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证: `oslo`, `wichita`, `keian`, `wseries` and `windermere` (and Priv offline-audited basebands `AAV985`, `AAW068`, `AAQ280`, `AAQ281`) remain experimental. Starting in `v2.0.5-r1`, GUI, Android Manager `v2.0.5-r1`, and CLI unlock them behind explicit typed confirmation (`I UNDERSTAND UNVERIFIED BASEBAND WRITE`, or CLI `--experimental-unverified-edition` / `--experimental-priv-baseband` + `--i-understand-unverified-baseband-write`) AND mandatory SHA-256-verified raw EFS partition backup (`modemst1`/`modemst2`/`fsg`) before any modem write; Passport & Priv rollback remain available. Non-Passport / non-Priv baseband writes remain strictly blocked. `v1.2.4-r1` and earlier do not contain this gate or the claims corrections; `v1.2.4-r1` and `v1.2.5-r1` falsely reject `.DI.4.0.1-00158-M8974AAAAANAZM-1`; `v2.0.0-r1`–`v2.0.3-r1` ARM64 Priv PIE binaries (`libimsa_probe_arm64.so`, `venice_qmi_ctl_arm64`) were missing `PT_INTERP`; **`v2.0.4-r1` (`QcomVolteIms v2.14`) had a P0 `RADIO_STATE_ON` (`2` vs real QCRIL `10`) regression causing permanent IMS registration failure on real hardware**; upgrade to **`v2.0.5-r1` (`v2.15`)** or later.

Make an independent EFS backup and keep it off-device (`python3 cli/volte_ctl.py backup-efs` pulls SHA-256-verified raw `modemst1`/`modemst2`/`fsg` partitions, and experimental Passport/Priv baseband writes enforce this backup automatically). Automatic inspection logs contain hashes, not restorable original bytes. Fixed rollback does not guarantee recovery of original values.

`qcom-volte` splits legacy 32-bit & 64-bit Qualcomm (`MSM8974` / `APQ8084` / `MSM8926` / `MSM8992`) Android 11 / 12 (API 30–32) VoLTE into two decoupled layers:
1. **Generic Multi-ABI Android 11 / 12 IMS Stack (~85%)**: Multi-ABI Fat `QcomVolteIms` APK (`org.octolab.qcom32ims`, embedding both `armeabi-v7a` and `arm64-v8a` `libimsa_probe.so`, `UID 1001`, zero `<uses-permission>`) + `QcomVolteManager` APK (`org.octolab.qcom32volte`) + `/dev/diag` EFS2 codecs.
2. **Hardware-Guarded Modem EFS Profiles (~15%)**:
   - `devices/blackberry-passport-wolverine/profile.json` (`MSM8974` ARM32): Stage 6A Hexagon DCM (`pp_regconfig_provision_v6`, 54 items, `mode=0` USIM dynamic discovery, 789B `IPV4V6` `/pdp_profiles/profile4`, deterministic `--rollback-all`).
   - `devices/blackberry-priv-venice/profile.json` (`MSM8992` ARM64): `MPSS.BO.2.6` Standalone Hexagon DCM (`venice_efs_provision_arm64` + `venice_qmi_ctl_arm64`, 53 EFS items + WDS `Profile3` + `QMI_DSD` APN mapping + `/data/ps_sys_data_configurations.txt` + symmetric rollback running `--delete-ims-profile` before `--rollback-venice-volte` so `EFS_SYNC` persists WDS cleanup). **CRITICAL**: On `MPSS.BO.2.6`, `qp_ims_config[3]` is the OMA-DM disabled mask and MUST remain `0x00`; **NEVER send `QMI_IMSS 0x0053`** on Priv (it writes `0x0d` and sets `dm_volte_disabled=1`). (`v2.0.5-r1` / `v2.15` fixes the `v2.14` `RADIO_STATE_ON=10` bug, retains all `v2.0.4-r1` ARM64 PIE `PT_INTERP`/QMI/EFS/IMS security fixes, and unlocks offline-audited Priv basebands + experimental Passport editions with mandatory raw EFS backup.)

- **ROM-Integrated & ROM-Bundled IMS Friendly Handling (`v2.0.1-r1`)**: Community LineageOS 19.1 ROMs may bundle either a renamed fork (`com.passport.volte` in `/system_ext/priv-app/`) or natively integrate official `org.octolab.qcom32ims` under `/system_ext/priv-app/`. Never install standalone `org.octolab.qcom32ims` alongside an active `com.passport.volte` (dual `android.uid.phone` `ImsService`s fight over `rild_ims0`). `volte_ctl.py`, the desktop GUI, and `QcomVolteManager` detect all states (`rom_official_system`, `rom_bundled_fork`, `official_replaced_fork`, `standalone_official`), keep default standalone `deploy`/`upgrade-apk` fail-closed against forks and `release-keys` mismatches, and provide three explicit safe operations:
  - **EFS-Only (`deploy --efs-only`)**: Provisions Stage 6A modem EFS and reboots without installing `org.octolab.qcom32ims` or touching ROM packages (works for both `com.passport.volte` and ROM-integrated `org.octolab.qcom32ims`, including `release-keys` ROMs).
  - **Non-Destructive Official Replace (`deploy --replace-rom-bundled-ims` / zero-EFS `upgrade-apk --replace-rom-bundled-ims --reboot`)**: Never remounts `/system_ext`; writes a managed supervisor disable marker (`/data/local/tmp/volte-dual-v6.disabled`), pauses `com.passport.volte`, verifies official `org.octolab.qcom32ims` install BEFORE touching EFS (auto-restoring on failure), and reboots (`test-keys` required).
  - **Zero-EFS Restore ROM Built-In (`restore-rom-ims`)**: Uninstalls standalone `org.octolab.qcom32ims`, clears CarrierConfig overrides, re-enables paused `com.passport.volte` (waiting for Android 12 PMS ABX `package-restrictions.xml` flush), removes the managed supervisor marker, and reboots with **zero modem EFS writes**.

---

## Mandatory Safety Rules (Never Violate)

- **Never blind-write Passport's ARM32 provisioner (`pp_regconfig_provision_v6`) or Priv's ARM64 provisioner (`venice_efs_provision_arm64`) onto another model**: `/pdp_profiles/profile4` is `ims` on Passport, `/Data_Profiles/Profile3` is `ims` on Priv, while other phones may use those slots for MMS or mobile data. `cli/volte_ctl.py` enforces `devices/*/profile.json` hardware guards — **never bypass that guard without completing the 4-Gate read-only audit first**.
- **Never call `QMI_IMSS 0x0053` on Priv (`MPSS.BO.2.6`)**: It corrupts `qp_ims_config[3]` to `0x0d` (`dm_volte_disabled=1`).
- **Never copy foreign carrier P-CSCF IPs, IMSIs, ICCIDs, or another unit's `modemst1`/`modemst2` partition**: Always use `qp_ims_reg_config` `mode=0` (USIM-derived) and preserve per-unit original EFS backups.
- **Never lower SELinux (`setenforce 0`) or wipe user data without explicit user consent**.
- **Never place phone calls via `adb` on the user's behalf**: Always ask the user to test outgoing/incoming calls and confirm two-way audio.
- **Redact PII**: Never paste raw 11–20 digit IMEI / IMSI / ICCID / phone numbers into public files or commits.

---

## Step 1: Identify the Device & Select the Exact Route

Always start by running the read-only helper script [`ai_device_helper.py`](../../../.agents/skills/qcom-volte/scripts/ai_device_helper.py):

```bash
# 1A. If a phone is plugged into USB (100% read-only ADB/Fastboot auto-detection):
python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py inspect

# 1B. If the user is asking about a phone model before plugging it in (e.g. Priv / S5 / Mi 4 / LG G3 / OnePlus 1):
python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py catalog --query "<model_or_codename>"
```

Follow the `decision.route` field returned by `inspect`:

---

## Step 2: Execute the Matched Workflow

### Route A — `ALREADY_ACTIVE_HEALTHY` (or `ROM_BUNDLED_IMS_CONFLICT_GUARD`)
The phone matches a verified profile (`blackberry-passport-wolverine` or `blackberry-priv-venice`) and VoLTE is already registered (`mImsRegistered=true`, `reg_status=2`, `voip=2`), OR the ROM already bundles an active fork such as `com.passport.volte`.
- **Never run default standalone `deploy` / `upgrade-apk` alongside an active ROM-bundled IMS package**.
- For read-only diagnostics: `python3 cli/volte_ctl.py status`
- If ROM-bundled `com.passport.volte` is active and modem EFS has not been provisioned yet (Mode A — EFS-Only, reuses built-in IMS, works on `release-keys` too): `python3 cli/volte_ctl.py deploy --efs-only`
- If the user explicitly wants to replace active `com.passport.volte` with official `org.octolab.qcom32ims` (Mode B — requires `test-keys`, non-destructive & reversible via `rollback`):
  - Full EFS + official APK replacement: `python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims`
  - Zero-EFS APK-only replacement (when EFS is already provisioned): `python3 cli/volte_ctl.py upgrade-apk --replace-rom-bundled-ims --reboot`
  - Zero-EFS switch back to paused ROM built-in IMS (keeps modem VoLTE intact): `python3 cli/volte_ctl.py restore-rom-ims`
- For zero-EFS Android-side APK upgrade (Passport or Priv): `python3 cli/volte_ctl.py upgrade-apk --reboot`
- To install the on-device status app (works without `su`/Magisk and reads both official & ROM-bundled status providers): `python3 cli/volte_ctl.py install-manager`

### Route B — `VERIFIED_PROFILE_READY` (or `NEEDS_SIM_OR_LTE` / `NEEDS_ROOTED_DEBUGGING`)
The phone matches `blackberry-passport-wolverine` (32-bit Android 11/12) OR `blackberry-priv-venice` (64-bit Android 11):
1. Ensure an active 4G USIM is inserted (`gsm.sim.state=LOADED`, camped on `LTE`) and the phone has **Settings -> System -> Developer options -> USB debugging + Rooted debugging** enabled.
2. Independently back up EFS off-device, run offline self-tests, then execute guarded deployment + reboot verification (`volte_ctl.py` automatically selects ARM32 Stage 6A for Passport or ARM64 WDS+DSD+Standalone DCM for Priv):
   ```bash
   python3 cli/volte_ctl.py self-test
   python3 cli/volte_ctl.py deploy
   python3 cli/volte_ctl.py install-manager
   ```
3. Verify JSON output shows `"volte_stack_healthy": true`, `"qmi_imsa": {"pdp_connected": 1, "reg_status": 2, "voip": 2, "voip_rat": 1}`, and `"framework_ims_registered": ["true"]`.
4. Tell the user they can now **turn off Rooted debugging**, unplug USB, and make an outgoing + incoming test call to confirm bidirectional AMR-WB HD voice, Caller ID, and LTE retention.

### Experimental Passport & Offline-Audited Priv Basebands — `EXPERIMENTAL_UNVERIFIED_EDITION` / `EXPERIMENTAL_PRIV_BASEBAND_OFFLINE_AUDITED`
Unlocked in `v2.0.5-r1` across GUI, Manager `v2.0.5-r1`, and CLI behind typed risk confirmation (`I UNDERSTAND UNVERIFIED BASEBAND WRITE`) AND mandatory SHA-256-verified raw EFS partition backup (`modemst1`/`modemst2`/`fsg`[+`fsc`]) before any modem write.
- Experimental Passport (`oslo`, `wichita`, `keian`, `wseries`, `windermere`): `python3 cli/volte_ctl.py deploy --experimental-unverified-edition` (for `oslo` on `lineage-18.1-20251205-UNOFFICIAL-wseries` with legacy vendor `imsqmidaemon`, run `prepare-oslo-rom` first).
- Offline-audited Priv `MPSS.BO.2.6.2.C2` basebands (`AAV985`, `AAW068`, `AAQ280`, `AAQ281`, no downgrade to `AAQ289` required): `python3 cli/volte_ctl.py deploy --experimental-priv-baseband`.
- Standalone off-device raw EFS backup anytime: `python3 cli/volte_ctl.py backup-efs`. Rollback remains available.

### Route C — `NEEDS_ANDROID11_ROM_FIRST` / `IN_FASTBOOT_BOOTLOADER_MODE`
The phone is not yet running a verified Android 11 / 12 build:
1. Read [`SUPPORTED_DEVICES_MATRIX.md`](../../../.agents/skills/qcom-volte/references/SUPPORTED_DEVICES_MATRIX.md) to check sub-model blockers first:
   - **Stock BlackBerry 10 (`QNX 10.3.3`)**: Direct the user to sister project `Octo-o-o-o/bb10-volte` (`https://bb10-volte.octoooo.com/`).
   - **Hard Hardware Blockers**: Immediately warn the user if the unit is a 3G-only Xiaomi Mi 4 (`MI 4W` / `pisces`), Exynos Galaxy S5 (`SM-G900H` / `k3gxx`), permanently locked AT&T/Verizon bootloader (`SM-G900A`, `SM-G900V` CID 11), or stock Nexus 5 (`hammerhead`, modem lacks `qipcall`).
2. Guide the user through physical button entry (Fastboot / Heimdall-Odin Download Mode / Recovery), remind them to **back up `EFS` (`modemst1`/`modemst2`/`fsg`) in TWRP** before flashing LineageOS 18.1, then re-run `ai_device_helper.py inspect` once booted into Android 11.

### Route D — `CANDIDATE_MSM8974_PORTING` (Unverified Legacy Qualcomm Model on Android 11 / 12)
The phone is a compatible 32-bit Qualcomm device on Android 11 / 12 (API 30–32, such as Galaxy S5 `klte`, Xiaomi Mi 4 LTE `cancro`, LG G3 `d855`/`f400`, OnePlus One `bacon`, Xperia Z2/Z3 `sirius`/`leo`, HTC One M8 `m8`, Moto X 2014 `victara`, or Nexus 6 `shamu`) without a verified profile yet.

Read and follow **every step** in [`PORTING_AND_EFS_SAFETY.md`](../../../.agents/skills/qcom-volte/references/PORTING_AND_EFS_SAFETY.md):
1. **Gate 1 (Modem IMS Symbols)**: Confirm `gates.modem_has_ims_symbols == true` (`qp_ims_reg_config` + `qipcall` present in `/firmware/image/modem*`).
2. **Gate 2 (Read-Only PDP Profile Audit)**: Back up `EFS` in TWRP, read all `/pdp_profiles/profile*` in read-only mode, and decode each 789B blob with:
   ```bash
   python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py decode-pdp <profileN.bin>
   ```
   Never overwrite a `NON_IMS_DATA_OR_MMS_DO_NOT_OVERWRITE` slot!
3. **Gate 3 (`rild_ims0` & ROM `platform` Certificate)**: Confirm `gates.rild_ims0_socket_present == true`. Check `decision.rom_signature.prebuilt_apk_compatible`: if `false` (`release-keys` official LineageOS), either re-sign with `--sign-key`/`--sign-cert`, integrate via [`rom-integration/README.md`](../../../rom-integration/README.md), or re-sign the ROM ZIP consistently.
4. **Gate 4 (Provisioner + Audio HAL + Profile Validation)**: Verify `Voice-MMode1` / `voice-ims` in `mixer_paths.xml`, adapt the target PDP slot in `src/modem-efs-provisioner/`, scaffold and validate `devices/<id>/profile.json` (`status: "experimental"` first):
   ```bash
   python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py scaffold-profile ...
   python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py validate-profile
   python3 cli/build_all.py --host-tests-only
   python3 cli/volte_ctl.py self-test
   ```
   Only change `"status"` to `"verified"` after full rollback verification AND user-confirmed live MO/MT voice calls.

### Route E — `POST_DEPLOY_RADIO_LOSS_NEEDS_ROLLBACK` / `PASSPORT_RADIO_STARTUP_UNAVAILABLE` / `NEEDS_ROM_UPGRADE_LEGACY_IMS_DAEMON` / `NEEDS_COMPATIBLE_BASEBAND` / Rollback
Deployment requires:
- **Passport**: no conflicting legacy IMS daemon, `DI.4.0.1` + `AAAAANAZM` baseband, and firmware `build_id:AAB982`.
- **Priv**: `BO.2.6` or `M8994FAAAANAZM` baseband and firmware `build_id:AAQ289` (or offline-audited `AAV985`/`AAW068`/`AAQ280`/`AAQ281` with `--experimental-priv-baseband` + mandatory raw EFS backup).

```bash
python3 cli/volte_ctl.py rollback
```

---

## Quick Diagnostic Reference

| Symptom / Error | Root Cause & Fix |
| --- | --- |
| Installed `v2.0.4-r1` (`QcomVolteIms v2.14`) and phone stays permanently `"IMS 未注册"` / `radio_off_10` | `v2.14` compared `UNSOL_RADIO_STATE_CHANGED (213)` against `2` instead of Qualcomm QCRIL's real `RADIO_STATE_ON = 10`, pausing registration polling forever. Upgrade immediately with zero EFS writes: `python3 cli/volte_ctl.py upgrade-apk --reboot` to **`v2.0.5-r1` (`QcomVolteIms v2.15`)**. |
| Priv `venice_qmi_ctl_arm64` or `libimsa_probe_arm64.so` exits with `SIGSEGV (139)` | `v2.0.0-r1`–`v2.0.3-r1` stripped `PT_INTERP` from ARM64 PIE binaries. Upgrade to `v2.0.5-r1` (verifies `PT_INTERP=/system/bin/linker64` at build time). |
| Priv `qp_ims_config` fails with `dm_volte_disabled=1` / `Volte disabled by user` | Someone called `QMI_IMSS 0x0053` on `MPSS.BO.2.6`, setting `qp_ims_config[3]=0x0d`. Re-run `venice_efs_provision_arm64 --provision-venice-volte` (writes `qp_ims_config[3]=0x00`) and reboot. |
| Priv `SetHoSysPref` rejects IMS APN (`Comparing APN Name ims against 3gwap`) | Missing `QMI_DSD_SET_APN_INFO (0x0032)` or `/data/ps_sys_data_configurations.txt`. Run `venice_qmi_ctl_arm64 --dsd-set-ims-apn` and verify `venice_efs_provision_arm64 --provision-venice-volte`. |
| Passport no signal after reboot (`"sim_state": ""`, `"network_type": "Unknown"`) | Legacy 32-bit vendor `imsqmidaemon` on older `Permissive` ROMs fighting `rild` once `IMS_enable=01`, OR non-`AAB982` (`DI.2.0.1` / `AAA596`) baseband container. Run `python3 cli/volte_ctl.py rollback` and verify ROM + `AAB982` baseband. |
| `INSTALL_FAILED_SHARED_USER_INCOMPATIBLE` | Target ROM's `com.android.phone` is signed with private `release-keys` instead of AOSP `test-keys`. Re-sign `Qcom32VolteIms.apk` with the ROM's `platform` key (`cli/build_all.py --sign-key ... --sign-cert ...`) or build in-tree via `rom-integration/`. |
| `QMI_IMSS` returns `INVALID_SERVICE_TYPE (31)` | Normal behavior while `IMS_enable == 00` before provisioning + reboot. |
| Registered (`voip=2`) & call rings, **no audio** | Device `mixer_paths.xml` / `audio_platform_info.xml` is missing `Voice-MMode1` (`vsid=0x10c02000`) or `volte-call` routing. Inspect with Gate 4 in [`PORTING_AND_EFS_SAFETY.md`](../../../.agents/skills/qcom-volte/references/PORTING_AND_EFS_SAFETY.md). |
| Passport China Telecom (`46003`/`46011`) drops LTE every 3s | Legacy `libril.so` `fallback_thread` oscillation on `EPS-only` (`voice_rat=0`) cards. `Qcom32VolteIms` v2.5+ handles `wolverine` automatically (`fallbackmode=9`). |
