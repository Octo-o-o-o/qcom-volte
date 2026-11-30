# Device profiles

The source-available stack (PolyForm Noncommercial 1.0.0; commercial license available) separates Android IMS code from modem EFS profiles. Other devices require independent porting and verification; shared hardware or ROM names do not prove compatibility.

| Identity | Evidence and default action |
| --- | --- |
| One Passport SQW100-1, `wolverine`, LineageOS 18.1 wseries, China Unicom 46001 | Outgoing/incoming calls, two-way AMR-WB, caller ID, LTE data during calls, unplugged reboot recovery and all four delivery methods verified on this unit. Source permits deploy, upgrade and rollback. |
| One Passport SQW100-1, `wolverine`, community LineageOS 19.1 (Android 12, API 32, Permissive), China Unicom 46001 | Live-verified with ROM-bundled `com.passport.volte` (two-way calls), `--efs-only` provisioning, non-destructive `--replace-rom-bundled-ims` to official `org.octolab.qcom32ims` v2.11 (+ 65 s soak), in-place `upgrade-apk`, and symmetric `rollback` (manual voice calls on replaced official IMS 2.11 pending). Standalone `deploy`/`rollback` on clean Android 12 ROMs without bundled IMS and `SELinux=Enforcing` Android 12 are not yet live-verified. Bare `deploy`/`upgrade-apk` stays blocked when `com.passport.volte` is active. |
| `oslo` (SQW100-4 Silver Edition), `wichita` (SQW100-2 AT&T), `keian` (Porsche), `wseries`, `windermere` | Experimental, not verified on real hardware. Read-only by default. CLI baseband write requires `--experimental-unverified-edition` and a separate typed confirmation, or `--i-understand-unverified-baseband-write` for non-interactive use. GUI/Android manager do not offer activation. Rollback remains available. |
| Non-Passport | No Passport EFS writes or rollback; read-only readiness inspection and independent porting only. |

China Telecom 46003/46011: LTE attach and IMS registration only; calls not tested; EPS-only fallback fix observed 149 seconds without drops. China Mobile is untested (FDD B3/B8 theoretical only, no TDD B38–41). Non-Chinese carriers, emergency calls, VoWiFi, video and supplementary services are unsupported or untested. SMS over IMS is not implemented.

**Published v1.2.4-r1 and earlier artifacts predate the edition gate**, and v1.2.4-r1 / v1.2.5-r1 falsely reject `.DI.4.0.1` runtime basebands; upgrade to v1.2.10-r1 and do not run legacy write operations on unverified editions.

Back up the device's original EFS independently and keep it off-device before writing. The tool's automatic inspection log contains hashes, not a restorable full backup. Fixed `rollback` actions do not guarantee recovery of original bytes. See [installation and rollback](../docs/guide/INSTALL_AND_ROLLBACK.md) and [porting guidance](../docs/guide/MSM8974_PORTING_GUIDE.md).
