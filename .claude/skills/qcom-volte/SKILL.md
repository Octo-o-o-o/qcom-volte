---
name: qcom-volte
description: >-
  Identifies connected or user-named phones, checks compatibility, deploys or rolls back native
  4G VoLTE on verified BlackBerry Passport `wolverine` (32-bit MSM8974, Android 11 / 12, API 30-32)
  and BlackBerry Priv `venice` (64-bit MSM8992, Android 11, API 30, AAQ289 MPSS.BO.2.6), detects
  ROM-bundled IMS forks (`com.passport.volte`) to prevent dual-IMS conflicts, and guides read-only
  inspection of unverified Passport editions (`oslo`, `wichita`, `keian`, `wseries`, `windermere`)
  and safe 4-gate VoLTE porting and LineageOS 18.1 / 19.1 preparation for candidate MSM8974/APQ8084
  devices (Samsung Galaxy S5 `klte`, Xiaomi Mi 4 `cancro`, LG G3 `d855`, OnePlus One `bacon`, Sony
  Xperia Z1/Z2/Z3, HTC One M8, Moto X 2014, Nexus 6). Use whenever the user asks to check device
  support, flash/enable/debug/upgrade/rollback VoLTE, or adapt a legacy 32-bit/64-bit Qualcomm phone
  （识别手机型号、刷机与激活高通32位/64位老旗舰安卓11/12 VoLTE、移植新机型或回滚基带配置）.
---

# Qcom VoLTE — Claude Code Skill Entrypoint

**Verified Scope**:
- **BlackBerry Passport (`wolverine` / `SQW100-1`, 32-bit `MSM8974`)**: Only one SQW100-1 `wolverine` on China Unicom `46001` has complete call verification on Android 11 (LineageOS 18.1); on Android 12 (LineageOS 19.1, API 31/32), live LTE attach, IMS registration, and two-way calls were verified on one `wolverine` unit with China Unicom `46001` using a community Permissive ROM that bundles `com.passport.volte` (standalone deploy/rollback on clean Android 12 ROMs without bundled IMS is not yet live-verified). Passport China Telecom `46003`/`46011` has LTE attach and IMS registration only (EPS-only fix: 149 s without a drop); Passport China Mobile is untested (lacks TDD B38–41).
- **BlackBerry Priv (`venice` / `STV100`, 64-bit `MSM8992`, LineageOS 18.1 Android 11, `AAQ289` / `MPSS.BO.2.6`)**: One `venice` unit live-verified with China Unicom `46001` and China Telecom `46003`/`46011` MO/MT voice calls, unattended cold reboot, and 5.1 s airplane-mode recovery; China Mobile `46000` config is ready and pending live SIM check. NEVER send `QMI_IMSS 0x0053` on Priv (`qp_ims_config[3]` must stay `0x00`).
- **Limits**: IMS SMS is not implemented. Emergency calls are not supported or certified; keep another phone. VoWiFi, video, supplementary services and non-Chinese carriers are unsupported or untested.

EXPERIMENTAL — NOT VERIFIED ON REAL HARDWARE / 实验性，未经真机验证: `oslo`, `wichita`, `keian`, `wseries` and `windermere` default to read-only; CLI EFS writes require `--experimental-unverified-edition` plus typed confirmation or `--i-understand-unverified-baseband-write`. GUI/on-device activation is blocked; rollback remains available for Passport. Non-verified baseband writes are blocked. Active ROM-bundled IMS forks (such as `com.passport.volte`) and ROM-integrated `release-keys` `org.octolab.qcom32ims` stay protected against unsafe overlays; `v2.0.1-r1` provides explicit `--efs-only` (reuse built-in IMS), non-destructive `--replace-rom-bundled-ims` (`test-keys`), and zero-EFS `restore-rom-ims` (switch back to ROM built-in IMS without touching modem EFS). `v1.2.4-r1` and earlier lack this gate and still allow one-click writes on unverified editions, and `v1.2.4-r1`/`v1.2.5-r1` falsely reject the runtime `.DI.4.0.1-00158-M8974AAAAANAZM-1` baseband string; upgrade to `v2.0.1-r1`.

Back up EFS independently and keep the backup off-device before writing. The automatic inspection log is not a restorable full backup, and fixed rollback does not guarantee the original bytes. This project is source-available (PolyForm Noncommercial 1.0.0; commercial license available).

This repository ships a unified multi-agent skill under `.agents/skills/qcom-volte/`.

1. **Read the complete workflow & safety rules first**:
   - Main runbook: [`../../../.agents/skills/qcom-volte/SKILL.md`](../../../.agents/skills/qcom-volte/SKILL.md)
   - Device & sub-model blocker matrix: [`../../../.agents/skills/qcom-volte/references/SUPPORTED_DEVICES_MATRIX.md`](../../../.agents/skills/qcom-volte/references/SUPPORTED_DEVICES_MATRIX.md)
   - 4-Gate new-device porting & EFS safety guide: [`../../../.agents/skills/qcom-volte/references/PORTING_AND_EFS_SAFETY.md`](../../../.agents/skills/qcom-volte/references/PORTING_AND_EFS_SAFETY.md)
2. **Always run the read-only device inspector / catalog before acting**:
   ```bash
   python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py inspect
   python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py catalog --query "<model_or_codename>"
   ```
3. **Core Guardrail**: Never run Passport's `pp_regconfig_provision_v6` or Priv's `venice_efs_provision_arm64` EFS write commands on unverified models without completing the 4-Gate read-only `/pdp_profiles/*` audit and registering a verified `devices/<id>/profile.json`.
