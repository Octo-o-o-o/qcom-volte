package org.octolab.qcom32volte;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

public final class VolteManagerLogicTest {
    private static int passed = 0;

    private static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError("FAILED: " + msg);
        }
        passed++;
    }

    private static int runShellGuard(String script, String device, String baseband, String firmware, String daemon) throws Exception {
        return runShellGuard(script, device, baseband, firmware, daemon, "");
    }

    private static int runShellGuard(String script, String device, String baseband, String firmware, String daemon, String romBundledPkg) throws Exception {
        return runShellGuard(script, device, baseband, firmware, daemon, romBundledPkg, "", "test-keys");
    }

    private static int runShellGuard(String script, String device, String baseband, String firmware, String daemon, String romBundledPkg, String disabledPkg, String buildTags) throws Exception {
        Path dir = Files.createTempDirectory("qcom32-guard-test-");
        Path getprop = dir.resolve("getprop");
        Path cat = dir.resolve("cat");
        Path pm = dir.resolve("pm");
        try {
            Files.write(getprop, ("#!/bin/sh\ncase \"$1\" in\n"
                    + "ro.product.device) printf '%s' \"$TEST_DEVICE\" ;;\n"
                    + "ro.build.tags) printf '%s' \"$TEST_BUILD_TAGS\" ;;\n"
                    + "gsm.sim.state) printf LOADED ;;\n"
                    + "gsm.version.baseband) printf '%s' \"$TEST_BASEBAND\" ;;\n"
                    + "init.svc.imsqmidaemon) printf '%s' \"$TEST_DAEMON\" ;;\n"
                    + "esac\n").getBytes(StandardCharsets.UTF_8));
            Files.write(cat, "#!/bin/sh\nprintf '%s\\n' \"$TEST_FIRMWARE\"\n".getBytes(StandardCharsets.UTF_8));
            Files.write(pm, ("#!/bin/sh\n"
                    + "if [ \"$1\" = \"list\" ] && [ \"$2\" = \"packages\" ] && [ \"$3\" = \"-d\" ]; then\n"
                    + "  if [ -n \"$TEST_DISABLED_PKG\" ]; then echo \"package:$TEST_DISABLED_PKG\"; fi\n"
                    + "  exit 0\n"
                    + "fi\n"
                    + "if [ \"$1\" = \"path\" ] && [ -n \"$TEST_ROM_BUNDLED_PKG\" ] && [ \"$2\" = \"$TEST_ROM_BUNDLED_PKG\" ]; then\n"
                    + "  echo \"package:/system_ext/priv-app/Volte/Volte.apk\"\n"
                    + "  exit 0\n"
                    + "fi\nexit 1\n").getBytes(StandardCharsets.UTF_8));
            if (!getprop.toFile().setExecutable(true) || !cat.toFile().setExecutable(true) || !pm.toFile().setExecutable(true)) {
                throw new IllegalStateException("Cannot make fake commands executable");
            }
            int cutIdx = script.indexOf("TMP_PROV=");
            if (cutIdx < 0) {
                cutIdx = script.indexOf("TMP_APK=");
            }
            String preflight = script.substring(0, cutIdx);
            ProcessBuilder builder = new ProcessBuilder("/bin/sh", "-c", preflight).redirectErrorStream(true);
            builder.environment().put("PATH", dir + ":" + System.getenv("PATH"));
            builder.environment().put("TEST_DEVICE", device);
            builder.environment().put("TEST_BUILD_TAGS", buildTags);
            builder.environment().put("TEST_BASEBAND", baseband);
            builder.environment().put("TEST_FIRMWARE", firmware);
            builder.environment().put("TEST_DAEMON", daemon);
            builder.environment().put("TEST_ROM_BUNDLED_PKG", romBundledPkg);
            builder.environment().put("TEST_DISABLED_PKG", disabledPkg);
            Process process = builder.start();
            try (java.io.InputStream input = process.getInputStream()) {
                byte[] buf = new byte[512];
                while (input.read(buf) != -1) { /* Drain the small, simulated error output. */ }
            }
            return process.waitFor();
        } finally {
            Files.deleteIfExists(getprop);
            Files.deleteIfExists(cat);
            Files.deleteIfExists(pm);
            Files.deleteIfExists(dir);
        }
    }

    public static void main(String[] args) throws Exception {
        // 1. Only wolverine is enabled for on-device deploy; all Passport editions retain rollback.
        check(VolteManagerLogic.verifyPassportIdentity("Passport", "wolverine", 30), "Passport wolverine API 30 verified");
        check(VolteManagerLogic.verifyPassportIdentity("BlackBerry Passport", "wolverine", 30), "BlackBerry Passport variant verified");
        check(VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", "wolverine", 30), "wolverine deploy allowed");
        for (String dev : new String[]{"oslo", "wichita", "keian", "wseries", "windermere"}) {
            check(!VolteManagerLogic.verifyPassportIdentity("Passport", dev, 30), dev + " unverified");
            check(!VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", dev, 30), dev + " deploy blocked");
            check(!VolteManagerLogic.isRootOperationAllowed("upgrade", "Passport", dev, 30), dev + " upgrade blocked");
            check(VolteManagerLogic.isRootOperationAllowed("rollback", "Passport", dev, 30), dev + " rollback allowed");
        }
        check(VolteManagerLogic.isRootOperationAllowed("rollback", "Passport", "wolverine", 30), "wolverine rollback allowed");
        check("blackberry-passport-wolverine".equals(
                VolteManagerLogic.matchVerifiedDeviceProfile("Passport", "wolverine", 30)), "Profile ID exact");
        check(VolteManagerLogic.matchVerifiedDeviceProfile("Passport Silver Edition", "oslo", 30) == null, "Silver Edition not verified");
        check(!VolteManagerLogic.verifyPassportIdentity("OnePlus One", "bacon", 30), "Unverified profile gated from EFS write");
        check(!VolteManagerLogic.isRootOperationAllowed("rollback", "OnePlus One", "bacon", 30), "non-Passport rollback blocked");
        check(!VolteManagerLogic.verifyPassportIdentity("Passport", "wolverine", 29), "SDK 29 rejected");
        check(!VolteManagerLogic.verifyPassportIdentity("Passport Silver Edition", "oslo", 29), "Silver Edition SDK 29 rejected");
        check(!VolteManagerLogic.verifyPassportIdentity("Passport", "wolverine", 33), "SDK 33 rejected");

        // 1b. Android 12 (API 31/32), upgrade gate fix, and ROM-bundled IMS guard
        for (int sdk12 : new int[]{31, 32}) {
            check(VolteManagerLogic.verifyPassportIdentity("Passport", "wolverine", sdk12), "wolverine SDK " + sdk12 + " verified");
            check(VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", "wolverine", sdk12), "wolverine deploy allowed SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("upgrade", "Passport", "wolverine", sdk12), "wolverine upgrade allowed SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("rollback", "Passport", "wolverine", sdk12), "wolverine rollback allowed SDK " + sdk12);
            check(!VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", "wolverine", sdk12, true),
                    "ROM-bundled IMS blocks standalone deploy on SDK " + sdk12);
            check(!VolteManagerLogic.isRootOperationAllowed("upgrade", "Passport", "wolverine", sdk12, true),
                    "ROM-bundled IMS blocks standalone upgrade on SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("deploy_efs_only", "Passport", "wolverine", sdk12, true),
                    "ROM-bundled IMS allows explicit deploy_efs_only on SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("deploy_replace", "Passport", "wolverine", sdk12, true),
                    "ROM-bundled IMS allows explicit deploy_replace on SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("upgrade_replace", "Passport", "wolverine", sdk12, true),
                    "ROM-bundled IMS allows explicit upgrade_replace on SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("rollback", "Passport", "wolverine", sdk12, true),
                    "ROM-bundled IMS still preserves rollback on SDK " + sdk12);
            check(!VolteManagerLogic.isRootOperationAllowed("deploy_efs_only", "Passport", "oslo", sdk12, true),
                    "oslo deploy_efs_only remains blocked on SDK " + sdk12);
            check(!VolteManagerLogic.isRootOperationAllowed("deploy_replace", "Passport", "oslo", sdk12, true),
                    "oslo deploy_replace remains blocked on SDK " + sdk12);
            check(!VolteManagerLogic.isRootOperationAllowed("upgrade_replace", "Passport", "oslo", sdk12, true),
                    "oslo upgrade_replace remains blocked on SDK " + sdk12);
            check(VolteManagerLogic.isExperimentalPassportEdition("Passport Silver Edition", "oslo", sdk12),
                    "oslo remains experimental on SDK " + sdk12);
            check(!VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", "oslo", sdk12),
                    "oslo deploy blocked on SDK " + sdk12);
            check(VolteManagerLogic.isRootOperationAllowed("rollback", "Passport", "oslo", sdk12),
                    "oslo rollback allowed on SDK " + sdk12);
        }
        check(!VolteManagerLogic.isRootOperationAllowed("upgrade", "OnePlus One", "bacon", 30),
                "upgrade gate blocks non-Passport devices");
        check(!VolteManagerLogic.isRootOperationAllowed("upgrade", "Passport", "wolverine", 29),
                "upgrade gate blocks unsupported SDK 29");
        check(!VolteManagerLogic.isRootOperationAllowed("upgrade", "Passport", "wolverine", 33),
                "upgrade gate blocks unsupported SDK 33");

        VolteManagerLogic.StatusSnapshot snapRomBundled = VolteManagerLogic.parseStatusSummary(
                "Passport",
                "wolverine",
                32,
                false,
                "QCOM32_VOLTE_IMS_V1\npackage=com.passport.volte\nimsOrigin=rom_bundled\nversion=2.10-qcom32-volte\nrilConnected=true\npublishedFrameworkReg=1",
                "pdp_connected=1 reg_status=2 legacy_reg=1 voip=2 voip_rat=1 test_mode=0",
                "mImsRegistered=true",
                "46001",
                "LTE");
        check(snapRomBundled.volteHealthy && snapRomBundled.romBundledIms, "ROM-bundled com.passport.volte healthy on SDK 32");
        check("com.passport.volte".equals(snapRomBundled.imsPackageName), "ROM-bundled package parsed");
        check(snapRomBundled.headlineZh.contains("com.passport.volte") && snapRomBundled.headlineEn.contains("com.passport.volte"),
                "ROM-bundled headline names package");

        VolteManagerLogic.DeviceCatalogMatch wolv12Cat = VolteManagerLogic.identifyDeviceCatalog(
                "BlackBerry", "Passport", "wolverine", "msm8974", "armeabi-v7a", 32, "test-keys");
        check("VERIFIED_PASSPORT_READY".equals(wolv12Cat.route) && wolv12Cat.detailZh.contains("Android 12"),
                "wolverine SDK 32 catalog route ready with Android 12 scope");
        VolteManagerLogic.DeviceCatalogMatch klte12Cat = VolteManagerLogic.identifyDeviceCatalog(
                "samsung", "SM-G900F", "klte", "msm8974", "armeabi-v7a", 32, "test-keys");
        check("CANDIDATE_MSM8974_PORTING".equals(klte12Cat.route), "Galaxy S5 klte SDK 32 candidate");

        String pp12BundledReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "BlackBerry", "Passport", "wolverine", "msm8974", "armeabi-v7a", 32, "test-keys",
                "Permissive", false, false, false, true, null, false,
                ".DI.4.0.1-00158-M8974AAAAANAZM-1", "", "", "com.passport.volte");
        check(pp12BundledReport.contains("Android 12.1 SDK 32") && pp12BundledReport.contains("com.passport.volte"),
                "SDK 32 report passes Gate 1 and reports ROM-bundled com.passport.volte");

        // 2. SHA-256 check
        String abcHash = VolteManagerLogic.sha256Hex("abc".getBytes(StandardCharsets.UTF_8));
        check("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad".equals(abcHash), "SHA-256 NIST vector");

        // 3. PII redaction
        String sample = "IMSI=4600112" + "34567890 num=18612" + "345678 short=46001";
        String redacted = VolteManagerLogic.redactSensitiveDigits(sample);
        check(!redacted.contains("4600112" + "34567890"), "IMSI redacted");
        check(!redacted.contains("18612" + "345678"), "11-digit phone number redacted");
        check(redacted.contains("short=46001"), "PLMN 46001 preserved");

        // 4. Healthy China Unicom status snapshot (JSON QMI + no local su via VolteStatusProvider)
        VolteManagerLogic.StatusSnapshot snapProviderNoSu = VolteManagerLogic.parseStatusSummary(
                "Passport",
                "wolverine",
                30,
                false,
                "QCOM32_VOLTE_IMS_V1\nversion=2.5-qcom32-volte\nrilConnected=true\npublishedFrameworkReg=1",
                "{\"event\":\"imsa_pdp\",\"pdp_connected\":1}\n{\"event\":\"imsa_reg\",\"reg_status\":2,\"legacy_reg\":1}\n{\"event\":\"imsa_svc\",\"voip\":2,\"voip_rat\":1}",
                "",
                "46006",
                "LTE");
        check(snapProviderNoSu.telemetryAvailable, "VolteStatusProvider telemetry works without su");
        check(snapProviderNoSu.volteHealthy, "Healthy snapshot detected without su");
        check("2.5-qcom32-volte".equals(snapProviderNoSu.imsServiceVersion), "Service version 2.5-qcom32-volte parsed");
        check("China Unicom (46006) · LTE".equals(snapProviderNoSu.carrierSummary), "China Unicom 46006 label exact");

        VolteManagerLogic.StatusSnapshot snapUnreg = VolteManagerLogic.parseStatusSummary(
                "Passport",
                "wolverine",
                30,
                false,
                "QCOM32_VOLTE_IMS_V1\nversion=2.5-qcom32-volte\nrilConnected=true\npublishedFrameworkReg=2",
                "pdp_connected=1 reg_status=1 voip=0 voip_rat=-1",
                "",
                "46011",
                "LTE");
        check(!snapUnreg.frameworkRegistered && !snapUnreg.volteHealthy,
                "publishedFrameworkReg=2 (NOT_REGISTERED) is reported as frameworkRegistered=false");

        // 5. Four-carrier label checks (Mobile, Telecom & Broadnet 46015/46020)
        check("China Mobile (46000) · LTE".equals(VolteManagerLogic.formatCarrierLabel("46000,", "LTE,")), "China Mobile 46000 label");
        check("China Telecom (46011) · LTE".equals(VolteManagerLogic.formatCarrierLabel("46011", "LTE")), "China Telecom 46011 label");
        check("China Broadnet (46020) · LTE".equals(VolteManagerLogic.formatCarrierLabel("46020", "LTE")), "China Broadnet 46020 label");

        // 6. Generic 32-bit Qualcomm read-only telemetry on non-wolverine ROM integration
        VolteManagerLogic.StatusSnapshot snapGenericRom = VolteManagerLogic.parseStatusSummary(
                "A0001",
                "bacon",
                30,
                false,
                "QCOM32_VOLTE_IMS_V1\nversion=2.4-qcom32-volte\nrilConnected=true\npublishedFrameworkReg=1",
                "pdp_connected=1 reg_status=2 voip=2 voip_rat=1",
                "",
                "46001",
                "LTE");
        check(!snapGenericRom.isVerifiedEfsProfile && "generic-qcom32-readonly".equals(snapGenericRom.matchedProfileId),
                "Generic MSM8974 device stays gated from EFS write");
        check(snapGenericRom.volteHealthy, "Generic MSM8974 ROM integration reports healthy when registered");

        // 7. Guarded shell scripts & legacy org.passport.volteims migration cleanup
        String deploySh = VolteManagerLogic.buildRootDeployScript(
                "/data/user/0/org.octolab.qcom32volte/files/staged",
                "/data/user/0/org.octolab.qcom32volte/files/bk");
        check(deploySh.contains("--inspect-state"), "Deploy captures inspect-state backup first");
        check(deploySh.contains("--provision-stage6a"), "Deploy invokes stage6a");
        check(deploySh.contains("Qcom32VolteIms.apk"), "Deploy installs Qcom32VolteIms.apk");
        check(deploySh.contains("org.octolab.qcom32ims/.VolteAdminReceiver"), "Deploy invokes new admin receiver");
        check(deploySh.contains("--ez reboot_required true"), "Deploy marks reboot_required notification");
        check(deploySh.contains("pm uninstall org.passport.volteims"), "Deploy migrates legacy package cleanly");
        check(deploySh.contains("  wolverine) ;;") && !deploySh.contains("wolverine|oslo"), "Deploy shell enforces wolverine guard");
        check(deploySh.indexOf("ERR_SIM_NOT_LOADED") < deploySh.indexOf("--provision-stage6a"),
                "Deploy checks SIM LOADED before touching EFS");
        check(deploySh.indexOf("ERR_LEGACY_IMS_DAEMON_CONFLICT") < deploySh.indexOf("--provision-stage6a"),
                "Deploy blocks conflicting imsqmidaemon before touching EFS");
        check(deploySh.indexOf("ERR_INCOMPATIBLE_PASSPORT_BASEBAND") < deploySh.indexOf("--provision-stage6a"),
                "Deploy blocks incompatible baseband before touching EFS");
        check(deploySh.indexOf("ERR_LEGACY_AAA_BASEBAND") < deploySh.indexOf("--provision-stage6a"),
                "Deploy blocks older AAA* engineering baseband before touching EFS");
        check(deploySh.contains("ERR_UNVERIFIED_FIRMWARE_BUILD_ID")
                        && deploySh.indexOf("ERR_UNVERIFIED_FIRMWARE_BUILD_ID") < deploySh.indexOf("--provision-stage6a"),
                "Deploy requires AAB982 build_id before touching EFS");

        String rollbackSh = VolteManagerLogic.buildRootRollbackScript("/data/user/0/org.octolab.qcom32volte/files/staged");
        check(rollbackSh.contains("wolverine|oslo|wichita|keian|wseries|windermere)"), "Rollback enforces Passport wseries EFS guard");
        check(!rollbackSh.contains("ERR_UNVERIFIED_FIRMWARE_BUILD_ID")
                && !rollbackSh.contains("ERR_LEGACY_IMS_DAEMON_CONFLICT"), "Rollback bypasses deploy preflight gates");
        check(deploySh.contains("ERR_ROM_BUNDLED_IMS_PRESENT")
                        && deploySh.indexOf("ERR_ROM_BUNDLED_IMS_PRESENT") < deploySh.indexOf("--provision-stage6a"),
                "Deploy blocks ROM-bundled IMS package before touching EFS");
        String upgradeSh = VolteManagerLogic.buildRootUpgradeApkScript("/data/user/0/org.octolab.qcom32volte/files/staged");
        check(upgradeSh.contains("ERR_ROM_BUNDLED_IMS_PRESENT"), "Upgrade blocks ROM-bundled IMS package");
        String deployEfsOnlySh = VolteManagerLogic.buildRootDeployEfsOnlyScript(
                "/data/user/0/org.octolab.qcom32volte/files/staged",
                "/data/user/0/org.octolab.qcom32volte/files/bk");
        check(deployEfsOnlySh.contains("--provision-stage6a") && !deployEfsOnlySh.contains("pm install")
                && !deployEfsOnlySh.contains("ERR_ROM_BUNDLED_IMS_PRESENT") && deployEfsOnlySh.contains("DEPLOY_STAGE6A_EFS_ONLY_OK"),
                "EFS-only deploy script provisions EFS without installing APK or blocking ROM-bundled IMS");
        String deployReplaceSh = VolteManagerLogic.buildRootDeployReplaceRomImsScript(
                "/data/user/0/org.octolab.qcom32volte/files/staged",
                "/data/user/0/org.octolab.qcom32volte/files/bk");
        check(deployReplaceSh.contains("ERR_RELEASE_KEYS_INCOMPATIBLE")
                && deployReplaceSh.contains(VolteManagerLogic.ROM_IMS_SUPERVISOR_DISABLE_FLAG)
                && deployReplaceSh.contains("pm disable-user --user 0")
                && deployReplaceSh.contains("restore_bundled")
                && deployReplaceSh.indexOf("pm install -r") < deployReplaceSh.indexOf("--provision-stage6a"),
                "Replace deploy script enforces test-keys, disables supervisor & bundled IMS, installs official APK before EFS, and restores on failure");
        String upgradeReplaceSh = VolteManagerLogic.buildRootUpgradeReplaceRomImsScript(
                "/data/user/0/org.octolab.qcom32volte/files/staged");
        check(upgradeReplaceSh.contains("ERR_RELEASE_KEYS_INCOMPATIBLE")
                && upgradeReplaceSh.contains("pm disable-user --user 0")
                && upgradeReplaceSh.contains("restore_bundled")
                && !upgradeReplaceSh.contains("--provision-stage6a"),
                "Zero-EFS upgrade-replace script disables bundled IMS safely without touching EFS");
        check(rollbackSh.contains("pm enable") && rollbackSh.contains(VolteManagerLogic.ROM_IMS_SUPERVISOR_DISABLE_FLAG),
                "Rollback script re-enables disabled ROM-bundled IMS and cleans managed supervisor flag");
        if (Files.isExecutable(Paths.get("/bin/sh"))) {
            String liveBaseband = ".DI.4.0.1-00158-M8974AAAAANAZM-1";
            String goodBaseband = "MPSS.DI.4.0.1-00158-M8974AAAAANAZM-1";
            check(runShellGuard(deploySh, "wolverine", liveBaseband, "build_id:AAB982", "") == 0,
                    "Deploy shell accepts live wolverine .DI.4.0.1 runtime baseband and AAB982");
            check(runShellGuard(deploySh, "wolverine", goodBaseband, "build_id:AAB982", "") == 0,
                    "Deploy shell accepts MPSS.DI.4.0.1 baseband and AAB982");
            check(runShellGuard(deploySh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte") == 26,
                    "Deploy shell exits 26 when active ROM-bundled com.passport.volte is installed");
            check(runShellGuard(deploySh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte", "com.passport.volte", "test-keys") == 0,
                    "Deploy shell passes when ROM-bundled com.passport.volte is already disabled");
            check(runShellGuard(upgradeSh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte") == 26,
                    "Upgrade shell exits 26 when active ROM-bundled com.passport.volte is installed");
            check(runShellGuard(upgradeSh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte", "com.passport.volte", "test-keys") == 0,
                    "Upgrade shell passes when ROM-bundled com.passport.volte is already disabled");
            check(runShellGuard(deployEfsOnlySh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte", "", "release-keys") == 0,
                    "EFS-only shell accepts active ROM-bundled IMS even on release-keys");
            check(runShellGuard(deployReplaceSh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte", "", "test-keys") == 0,
                    "Replace deploy shell passes preflight on test-keys");
            check(runShellGuard(deployReplaceSh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte", "", "release-keys") == 27,
                    "Replace deploy shell exits 27 on release-keys");
            check(runShellGuard(upgradeReplaceSh, "wolverine", liveBaseband, "build_id:AAB982", "", "com.passport.volte", "", "release-keys") == 27,
                    "Zero-EFS upgrade-replace shell exits 27 on release-keys");
            check(runShellGuard(deploySh, "wolverine", liveBaseband, "", "") == 25,
                    "Deploy shell rejects unknown firmware");
            check(runShellGuard(deploySh, "wolverine", liveBaseband, "build_id:AAB982", "running") == 23,
                    "Deploy shell rejects running legacy daemon");
            check(runShellGuard(deploySh, "wolverine", "MPSS.DI.2.0.1-AAAAANPZM", "build_id:AAB982", "") == 24,
                    "Deploy shell rejects bad baseband");
            check(runShellGuard(deploySh, "oslo", liveBaseband, "build_id:AAB982", "") == 21,
                    "Manager shell rejects unverified edition");
            check(runShellGuard(rollbackSh, "oslo", "bad", "build_id:AAA596", "running") == 0,
                    "Rollback shell allows experimental edition even with bad firmware and daemon");
            check(runShellGuard(rollbackSh, "bacon", liveBaseband, "build_id:AAB982", "") == 21,
                    "Rollback shell rejects non-Passport");
        }
        check(rollbackSh.indexOf("imsqmidaemon") < rollbackSh.indexOf("--rollback-all"),
                "Rollback stops conflicting legacy imsqmidaemon before EFS rollback");
        check(rollbackSh.contains("*override*.xml"), "Rollback deletes persistent CarrierConfig override XMLs directly");
        check(rollbackSh.contains("clear_override"), "Rollback clears CarrierConfig override");
        check(rollbackSh.contains("setprop persist.radio.fallbackmode ''"), "Rollback clears fallbackmode property");
        check(rollbackSh.contains("--rollback-all"), "Rollback invokes fixed EFS cleanup");
        check("'/data/local/tmp/probe'".equals(VolteManagerLogic.quoteSh("/data/local/tmp/probe")), "quoteSh public helper");

        // 7b. Baseband & legacy daemon compatibility helpers + post-reboot radio loss headline
        check(VolteManagerLogic.isPassportBasebandPropCompatible(".DI.4.0.1-00158-M8974AAAAANAZM-1"),
                "Live wolverine .DI.4.0.1 baseband prop accepted");
        check(VolteManagerLogic.isPassportBasebandCompatible(
                ".DI.4.0.1-00158-M8974AAAAANAZM-1", "build_id:AAB982\nMP_QC_Release:MPSS.DI.4.0.1-00158"),
                "Live wolverine .DI.4.0.1 + AAB982 baseband accepted");
        check(VolteManagerLogic.isPassportBasebandCompatible(
                "MPSS.DI.4.0.1-00158-M8974AAAAANAZM-1", "build_id:AAB982\nMP_QC_Release:MPSS.DI.4.0.1-00158"),
                "AAB982 MPSS.DI.4.0.1-00158 baseband accepted");
        check(!VolteManagerLogic.isPassportBasebandCompatible(".DI.4.0.1-00158-M8974AAAAANAZM-1", ""),
                "Missing CONTENTS.TXT is rejected");
        check(!VolteManagerLogic.isPassportBasebandCompatible(".DI.4.0.1-AAAAANPZM", "build_id:AAB982"),
                "Partial or conflicting baseband tokens are rejected");
        check(!VolteManagerLogic.isPassportBasebandCompatible("MPSS.DI.2.0.1.c1.16-00029-M8974AAAAANPZM-1", ""),
                "BB10 DI.2.0.1 ANPZM baseband rejected");
        check(!VolteManagerLogic.isPassportBasebandCompatible("", ""), "Empty baseband rejected");
        check(!VolteManagerLogic.isPassportBasebandCompatible(
                ".DI.4.0.1-00158-M8974AAAAANAZM-1", "build_id:AAA596\nMP_QC_Release:MPSS.DI.4.0.1-00158"),
                "Older engineering AAA596 modem rejected");

        check(VolteManagerLogic.hasConflictingLegacyImsDaemon("imsqmidaemon=running, imsdatadaemon=stopped"),
                "Running imsqmidaemon flagged as conflict");
        check(VolteManagerLogic.hasConflictingLegacyImsDaemon("sys.ims.QMI_DAEMON_STATUS=1"),
                "Active QMI_DAEMON_STATUS=1 flagged as conflict");
        check(!VolteManagerLogic.hasConflictingLegacyImsDaemon("imsdatadaemon=stopped")
                && !VolteManagerLogic.hasConflictingLegacyImsDaemon(""),
                "Stopped or absent legacy services do not false-positive");

        VolteManagerLogic.StatusSnapshot snapNoSignal = VolteManagerLogic.parseStatusSummary(
                "Passport", "wolverine", 30, true,
                "package=org.octolab.qcom32ims\nversion=2.8-qcom32-volte", "", "", "", "UNKNOWN", "", false);
        check(snapNoSignal.radioUnavailable && snapNoSignal.headlineZh.contains("无信号"),
                "Post-reboot empty sim_state flags radioUnavailable rollback guidance");
        VolteManagerLogic.StatusSnapshot snapExperimentalNoSignal = VolteManagerLogic.parseStatusSummary(
                "Passport", "oslo", 30, true,
                "package=org.octolab.qcom32ims\nversion=2.8-qcom32-volte", "", "", "", "UNKNOWN", "", false);
        check(snapExperimentalNoSignal.radioUnavailable && snapExperimentalNoSignal.headlineZh.contains("无信号"),
                "Experimental edition also displays radio loss recovery guidance");

        VolteManagerLogic.StatusSnapshot snapAirplane = VolteManagerLogic.parseStatusSummary(
                "Passport", "wolverine", 30, true,
                "package=org.octolab.qcom32ims\nversion=2.8-qcom32-volte", "", "", "", "UNKNOWN", "", true);
        check(!snapAirplane.radioUnavailable, "Airplane mode does not false-positive radioUnavailable");

        String ppConflictReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "blackberry", "Passport", "wolverine", "msm8974", "armeabi-v7a", 30, "test-keys",
                "Permissive", true, true, true, true, Boolean.TRUE, false,
                ".DI.4.0.1-00158-M8974AAAAANAZM-1", "build_id:AAA596", "imsqmidaemon=running");
        check(ppConflictReport.contains("冲突拦截") && ppConflictReport.contains("不兼容") && ppConflictReport.contains("AAB982"),
                "Passport read-only report flags imsqmidaemon conflict and non-AAB982 modem");

        String ppRootGoodReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "blackberry", "Passport", "wolverine", "msm8974", "armeabi-v7a", 30, "test-keys",
                "Enforcing", true, true, true, true, Boolean.TRUE, false,
                ".DI.4.0.1-00158-M8974AAAAANAZM-1", "build_id:AAB982", "imsqmidaemon=stopped");
        check(ppRootGoodReport.contains("基带版本通过") && !ppRootGoodReport.contains("不兼容"),
                "Healthy rooted wolverine with .DI.4.0.1 + AAB982 passes read-only report");

        String ppUnrootGoodReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "blackberry", "Passport", "wolverine", "msm8974", "armeabi-v7a", 30, "test-keys",
                "Enforcing", false, false, false, true, null, false,
                ".DI.4.0.1-00158-M8974AAAAANAZM-1", "", "imsqmidaemon=stopped");
        check(ppUnrootGoodReport.contains("基带属性匹配") && !ppUnrootGoodReport.contains("不兼容"),
                "Healthy unrooted wolverine without su is not falsely marked incompatible");

        String ppUnrootBadReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "blackberry", "Passport", "wolverine", "msm8974", "armeabi-v7a", 30, "test-keys",
                "Enforcing", false, false, false, true, null, false,
                "MPSS.DI.2.0.1-AAAAANPZM", "", "");
        check(ppUnrootBadReport.contains("不兼容"),
                "Unrooted wolverine with BB10 DI.2.0.1 baseband is still flagged incompatible");

        // 8. 32-Bit Qualcomm catalog identification & read-only AI/GitHub porting report
        VolteManagerLogic.DeviceCatalogMatch osloCat = VolteManagerLogic.identifyDeviceCatalog(
                "blackberry", "Passport Silver Edition", "oslo", "msm8974", "armeabi-v7a", 30, "test-keys");
        check("EXPERIMENTAL_UNVERIFIED_EDITION".equals(osloCat.route) && osloCat.prebuiltApkCompatible,
                "Silver Edition oslo catalog route experimental");

        VolteManagerLogic.DeviceCatalogMatch s5Cat = VolteManagerLogic.identifyDeviceCatalog(
                "samsung", "SM-G900F", "klte", "msm8974", "armeabi-v7a", 30, "release-keys");
        check("CANDIDATE_MSM8974_PORTING".equals(s5Cat.route)
                && "samsung-galaxy-s5-klte".equals(s5Cat.familyId)
                && !s5Cat.prebuiltApkCompatible,
                "Galaxy S5 klte release-keys identified as candidate MSM8974");

        VolteManagerLogic.DeviceCatalogMatch mi4LteCat = VolteManagerLogic.identifyDeviceCatalog(
                "Xiaomi", "MI 4LTE", "cancro", "msm8974", "armeabi-v7a", 30, "test-keys");
        check("CANDIDATE_MSM8974_PORTING".equals(mi4LteCat.route) && "xiaomi-mi4-cancro".equals(mi4LteCat.familyId),
                "Mi 4LTE cancro identified as candidate MSM8974");

        VolteManagerLogic.DeviceCatalogMatch mi4wCat = VolteManagerLogic.identifyDeviceCatalog(
                "Xiaomi", "MI 4W", "cancro", "msm8974", "armeabi-v7a", 30, "test-keys");
        check("UNSUPPORTED_HARDWARE_VARIANT".equals(mi4wCat.route), "Mi 4W 3G hardware blocker detected");

        VolteManagerLogic.DeviceCatalogMatch exynosCat = VolteManagerLogic.identifyDeviceCatalog(
                "samsung", "SM-G900H", "k3gxx", "universal5422", "armeabi-v7a", 30, "test-keys");
        check("UNSUPPORTED_NON_QUALCOMM".equals(exynosCat.route), "Exynos SM-G900H blocker detected");

        VolteManagerLogic.DeviceCatalogMatch n5Cat = VolteManagerLogic.identifyDeviceCatalog(
                "google", "Nexus 5", "hammerhead", "msm8974", "armeabi-v7a", 30, "test-keys");
        check("MODEM_LACKS_IMS_ENGINE".equals(n5Cat.route), "Nexus 5 hammerhead modem blocker detected");

        VolteManagerLogic.DeviceCatalogMatch arm64Cat = VolteManagerLogic.identifyDeviceCatalog(
                "oneplus", "ONEPLUS A3000", "oneplus3", "msm8996", "arm64-v8a", 30, "test-keys");
        check("UNSUPPORTED_64BIT_PLATFORM".equals(arm64Cat.route), "Unverified 64-bit ABI blocker preserved");

        // 9. BlackBerry Priv (venice / MSM8992 / ARM64) verified profile & guarded scripts
        check(VolteManagerLogic.isPrivVeniceIdentity("Priv", "venice", 30), "Priv venice SDK 30 recognized");
        check(VolteManagerLogic.isPrivVeniceIdentity("STV100-1", "venice", 30), "Priv STV100-1 SDK 30 recognized");
        check(!VolteManagerLogic.isPrivVeniceIdentity("Priv", "venice", 31), "Priv venice SDK 31 remains unverified");
        check(VolteManagerLogic.PROFILE_VENICE_ID.equals(VolteManagerLogic.matchVerifiedDeviceProfile("Priv", "venice", 30)),
                "Priv venice matches blackberry-priv-venice profile");
        check(VolteManagerLogic.isRootOperationAllowed("deploy", "Priv", "venice", 30, false),
                "Priv venice allows deploy");
        check(VolteManagerLogic.isRootOperationAllowed("upgrade", "Priv", "venice", 30, false),
                "Priv venice allows upgrade");
        check(VolteManagerLogic.isRootOperationAllowed("rollback", "Priv", "venice", 30, false),
                "Priv venice allows rollback");
        check(!VolteManagerLogic.isRootOperationAllowed("restore_rom_ims", "Priv", "venice", 30, false),
                "Priv venice rejects Passport-only restore_rom_ims");
        check("libimsa_probe_arm64.so".equals(VolteManagerLogic.selectProbeAssetName("Priv", "venice", 30, "arm64-v8a")),
                "Priv venice selects 64-bit libimsa_probe_arm64.so");
        check("libimsa_probe.so".equals(VolteManagerLogic.selectProbeAssetName("Passport", "wolverine", 30, "armeabi-v7a")),
                "Passport wolverine selects 32-bit libimsa_probe.so");
        check(VolteManagerLogic.isPrivBasebandCompatible("6.2.c2-00007-M8994FAAAANAZM-1.57690.1.60878.1", "build_id:AAQ289"),
                "Priv AAQ289 baseband validated");
        check(!VolteManagerLogic.isPrivBasebandCompatible("6.2.c2-00007-M8994FAAAANAZM-1", "build_id:OLD123"),
                "Priv non-AAQ289 baseband rejected");
        String privReadinessReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "blackberry", "Priv", "venice", "msm8992", "arm64-v8a", 30, "test-keys",
                "Enforcing", true, true, true, true, Boolean.TRUE, true,
                "6.2.c2-00007-M8994FAAAANAZM-1.57690.1.60878.1", "build_id:AAQ289",
                "init.svc.imsqmidaemon=running", "");
        check(privReadinessReport.contains("AAQ289") && !privReadinessReport.contains("Legacy vendor imsqmidaemon active"),
                "Priv readiness report passes with stock imsqmidaemon and AAQ289 baseband");
        String privBadBbReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "blackberry", "Priv", "venice", "msm8992", "arm64-v8a", 30, "test-keys",
                "Enforcing", true, true, true, true, Boolean.TRUE, true,
                "OLD-BASEBAND", "build_id:OLD000", "", "");
        check(privBadBbReport.contains("FAIL (Incompatible Priv modem"),
                "Priv readiness report flags incompatible Priv modem");
        check(!VolteManagerLogic.isRootOperationAllowed("deploy", "ONEPLUS A3000", "oneplus3", 30, false),
                "Unverified 64-bit device still denied deploy");
        VolteManagerLogic.DeviceCatalogMatch privCat = VolteManagerLogic.identifyDeviceCatalog(
                "blackberry", "Priv", "venice", "msm8992", "arm64-v8a", 30, "test-keys");
        check("VERIFIED_PRIV_READY".equals(privCat.route)
                && VolteManagerLogic.PROFILE_VENICE_ID.equals(privCat.familyId)
                && privCat.prebuiltApkCompatible,
                "Priv venice ARM64 identified as VERIFIED_PRIV_READY");
        String privDeploySh = VolteManagerLogic.buildVeniceRootDeployScript(
                "/data/user/0/org.octolab.qcom32volte/files/staged",
                "/data/user/0/org.octolab.qcom32volte/files/bk");
        check(privDeploySh.contains("venice_qmi_ctl_arm64")
                && privDeploySh.contains("--create-ims-profile")
                && privDeploySh.contains("--dsd-set-ims-apn")
                && privDeploySh.contains("--provision-venice-volte")
                && !privDeploySh.contains("--imss-enable-volte")
                && privDeploySh.contains("AAQ289"),
                "Priv deploy script uses WDS+DSD+Standalone DCM EFS, checks AAQ289, and never sends QMI_IMSS 0x0053");
        String privRbSh = VolteManagerLogic.buildVeniceRootRollbackScript(
                "/data/user/0/org.octolab.qcom32volte/files/staged");
        check(privRbSh.contains("--rollback-venice-volte")
                && privRbSh.contains("--delete-ims-profile")
                && privRbSh.indexOf("--delete-ims-profile") < privRbSh.indexOf("--rollback-venice-volte")
                && privRbSh.contains("--es op clear_override")
                && !privRbSh.contains("method clear_override")
                && privRbSh.contains("pm uninstall org.octolab.qcom32ims"),
                "Priv rollback script clears override via VolteAdminReceiver, deletes IMS profile BEFORE EFS rollback+SYNC, and uninstalls APK");
        check("2.16".equals(VolteManagerLogic.formatShortImsVersion(VolteManagerLogic.TARGET_IMS_VERSION)),
                "Target IMS version formats cleanly (2.16)");

        // 9c. v2.0.5-r1: experimental Passport editions + offline-audited Priv basebands + mandatory raw EFS backup
        check(VolteManagerLogic.isExperimentalConfirmationValid("I UNDERSTAND UNVERIFIED BASEBAND WRITE"),
                "Exact experimental confirmation accepted");
        check(!VolteManagerLogic.isExperimentalConfirmationValid("yes"),
                "Weak experimental confirmation rejected");
        for (String fw : new String[]{"AAV985", "AAW068", "AAQ280", "AAQ281"}) {
            check(fw.equals(VolteManagerLogic.extractPrivFirmwareBuildId("build_id:" + fw)),
                    "Priv firmware build_id extracted: " + fw);
            check(VolteManagerLogic.isPrivExperimentalBasebandCompatible("6.2.c2-00011-M8994FAAAANAZM-1", "build_id:" + fw),
                    "Offline-audited Priv baseband recognized as experimental: " + fw);
            check(!VolteManagerLogic.isPrivBasebandCompatible("6.2.c2-00011-M8994FAAAANAZM-1", "build_id:" + fw),
                    "Offline-audited Priv baseband stays separate from verified AAQ289: " + fw);
        }
        check(!VolteManagerLogic.isPrivExperimentalBasebandCompatible("6.2.c2-00011-M8994FAAAANAZM-1", "build_id:AAA111"),
                "Unaudited Priv firmware AAA111 rejected even for experimental route");
        for (String expDev : new String[]{"oslo", "wichita", "keian", "wseries", "windermere"}) {
            check(!VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", expDev, 30, false, false),
                    "Experimental Passport deploy stays fail-closed without opt-in: " + expDev);
            check(VolteManagerLogic.isRootOperationAllowed("deploy", "Passport", expDev, 30, false, true),
                    "Experimental Passport deploy allowed with explicit opt-in: " + expDev);
            check(VolteManagerLogic.isRootOperationAllowed("upgrade", "Passport", expDev, 32, false, true),
                    "Experimental Passport zero-EFS upgrade allowed on API 32: " + expDev);
        }
        check(!VolteManagerLogic.isRootOperationAllowed("deploy", "OnePlus", "bacon", 30, false, true),
                "Non-Passport device stays hard-blocked even with experimental opt-in");
        String expPassportSh = VolteManagerLogic.buildRootDeployScript("/tmp/st", "/tmp/bk", true);
        check(expPassportSh.contains("oslo|wichita|keian|wseries|windermere")
                && expPassportSh.contains("modemst1 modemst2 fsg")
                && expPassportSh.contains("RAW_EFS_BACKUP_OK")
                && expPassportSh.indexOf("RAW_EFS_BACKUP_OK") < expPassportSh.indexOf("--provision-stage6a"),
                "Experimental Passport deploy script takes raw EFS backup BEFORE provisioning");
        check(privDeploySh.contains("ERR_EXPERIMENTAL_PRIV_FIRMWARE_BUILD_ID"),
                "Default Priv deploy script distinguishes offline-audited experimental firmware IDs");
        String expPrivSh = VolteManagerLogic.buildVeniceRootDeployScript("/tmp/st", "/tmp/bk", true);
        check(expPrivSh.contains("AAQ289|AAV985|AAW068|AAQ280|AAQ281")
                && expPrivSh.contains("modemst1 modemst2 fsg fsc")
                && expPrivSh.contains("RAW_EFS_BACKUP_OK")
                && expPrivSh.indexOf("RAW_EFS_BACKUP_OK") < expPrivSh.indexOf("--create-ims-profile"),
                "Experimental Priv deploy script takes raw EFS backup BEFORE WDS/EFS provisioning");

        // 9b. v2.0.1-r1 helpers: system-preinstalled detection, short version label, zero-EFS restore-rom-ims script
        check(VolteManagerLogic.isSystemPreinstalledPackagePath("/system_ext/priv-app/Qcom32VolteIms/Qcom32VolteIms.apk"),
                "System-ext APK path recognized as preinstalled");
        check(!VolteManagerLogic.isSystemPreinstalledPackagePath("/data/app/org.octolab.qcom32ims/base.apk"),
                "Data APK path not flagged as system preinstalled");
        check("2.11".equals(VolteManagerLogic.formatShortImsVersion("2.11-qcom32-volte")),
                "Short IMS version parsed cleanly (2.11)");
        check("2.12".equals(VolteManagerLogic.formatShortImsVersion("2.12-qcom32-volte")),
                "Short IMS version parsed cleanly (2.12)");
        check("2.13".equals(VolteManagerLogic.formatShortImsVersion("2.13-qcom32-volte")),
                "Short IMS version parsed cleanly (2.13)");
        check(VolteManagerLogic.isRootOperationAllowed("restore_rom_ims", "Passport", "wolverine", 32, false),
                "wolverine allows zero-EFS restore_rom_ims");
        String restoreRomSh = VolteManagerLogic.buildRootRestoreRomImsScript();
        check(restoreRomSh.contains("pm uninstall org.octolab.qcom32ims")
                && restoreRomSh.contains(VolteManagerLogic.ROM_BUNDLED_IMS_PKG)
                && restoreRomSh.contains("pm enable --user 0")
                && restoreRomSh.contains("package-restrictions.xml")
                && restoreRomSh.contains(VolteManagerLogic.ROM_IMS_SUPERVISOR_DISABLE_FLAG)
                && restoreRomSh.contains("RESTORE_ROM_IMS_OK")
                && !restoreRomSh.contains("--provision-stage6a")
                && !restoreRomSh.contains("--rollback-all"),
                "restore-rom-ims script restores built-in ROM IMS with zero EFS writes");

        String zhReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "samsung", "SM-G900F", "klte", "msm8974", "armeabi-v7a", 30, "test-keys",
                "Enforcing", true, true, true, true, Boolean.TRUE, false);
        check(zhReport.contains(VolteManagerLogic.GITHUB_REPO_URL), "ZH porting report links GitHub repo");
        check(zhReport.contains(".agents/skills/qcom-volte/"), "ZH porting report cites built-in AI Skill");
        check(zhReport.contains("samsung-galaxy-s5-klte"), "ZH porting report includes matched family");

        String enReport = VolteManagerLogic.buildReadOnlyPortingReport(
                "OnePlus", "A0001", "bacon", "msm8974", "armeabi-v7a", 30, "test-keys",
                "Enforcing", false, false, false, true, null, true);
        check(enReport.contains(VolteManagerLogic.GITHUB_REPO_URL), "EN porting report links GitHub repo");
        check(enReport.contains("oneplus-one-bacon"), "EN porting report includes matched family");

        boolean rejectedBadQuote = false;
        try {
            VolteManagerLogic.buildRootUpgradeApkScript("/tmp/bad'quote");
        } catch (IllegalArgumentException expected) {
            rejectedBadQuote = true;
        }
        check(rejectedBadQuote, "Unsafe shell quote rejected");

        // 10. I18nCatalog + structured headlineKey / catalog keys
        Path mgrI18n = Paths.get("src/android-volte-manager/assets/i18n");
        String enJson = new String(Files.readAllBytes(mgrI18n.resolve("en.json")), StandardCharsets.UTF_8);
        String zhJson = new String(Files.readAllBytes(mgrI18n.resolve("zh.json")), StandardCharsets.UTF_8);
        I18nCatalog i18n = new I18nCatalog();
        i18n.addPackJson(enJson);
        i18n.addPackJson(zhJson);
        i18n.addPackJson("{\"_meta\":{\"code\":\"vi\",\"name\":\"Vietnamese\",\"native_name\":\"Ti\u1ebfng Vi\u1ec7t\",\"direction\":\"ltr\"},\"strings\":{\"app_title\":\"Tro ly Qcom VoLTE\"}}");

        java.util.List<I18nCatalog.LangOption> opts = i18n.availableLanguages("en");
        check(opts.size() == 4 && "auto".equals(opts.get(0).code) && "en".equals(opts.get(1).code)
                && "zh".equals(opts.get(2).code) && "vi".equals(opts.get(3).code), "Manager picker order auto->en->zh->vi");
        check("Tro ly Qcom VoLTE".equals(i18n.tr("vi", "app_title")), "vi translated key");
        check(i18n.tr("en", "btn_rollback").equals(i18n.tr("vi", "btn_rollback")), "missing vi key falls back to en");
        check("Switch Smoothly to Official A {0} B (No Modem Changes)".equals(
                i18n.trf("en", "btn_upgrade_switch", "A {0} B")), "single-pass placeholder substitution");
        check(!snapRomBundled.headlineKey.isEmpty() && !i18n.tr("en", snapRomBundled.headlineKey).equals(snapRomBundled.headlineKey),
                "headlineKey exists in en.json");
        check(!wolv12Cat.displayNameKey.isEmpty() && !i18n.tr("en", wolv12Cat.displayNameKey).equals(wolv12Cat.displayNameKey),
                "displayNameKey exists in en.json");
        check(!wolv12Cat.detailKey.isEmpty() && !i18n.tr("en", wolv12Cat.detailKey).equals(wolv12Cat.detailKey),
                "detailKey exists in en.json");

        System.out.println("PASS VolteManagerLogicTest assertions=" + passed);
    }
}
