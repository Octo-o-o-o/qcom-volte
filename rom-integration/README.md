# LineageOS 18.1 / 19.1（Android 11 / 12）ROM 源码树原生集成指南 (`rom-integration/`)

如果您是高通遗留平台（**32 位骁龙 800 / 801 `MSM8974`**、**骁龙 805 `APQ8084`**，以及 **64 位骁龙 808 `MSM8992` / 810 `MSM8994`**，如 BlackBerry Passport `wseries`、BlackBerry Priv `venice`、OnePlus One `bacon`、Xiaomi Mi 4 `cancro`、Sony Xperia Z2/Z3 `sirius`/`leo`、Samsung Galaxy S5 `klte`）的 Android 11 / 12（LineageOS 18.1 / 19.1，API 30–32）ROM 维护者，可以直接将本项目的通用双架构通话栈 `Qcom32VolteIms`（`org.octolab.qcom32ims`，`Android.bp` 已支持 `arm` + `arm64`）与 `libimsa_probe` 合入您的 ROM 源码树随系统编译。

> [!IMPORTANT]
> **请保持官方包名 `org.octolab.qcom32ims` 与状态接口 `org.octolab.qcom32ims.status` 不变！** 保持原包名后，我们的桌面助手、手机端管理 App 与 CLI 会自动识别「系统已原生集成官方 VoLTE」并显示当前版本（即使 ROM 使用作者自己的 `release-keys` 签名，用户也可直接用 `--efs-only` 一键开启基带，无需替换安装包）。若改写为其他包名（例如早期社区包常见的 `com.passport.volte`），则容易造成双 IMS 冲突。
>
> **双架构与版本说明**：
> - **BlackBerry Priv (`venice` / `MSM8992`, 64-bit `arm64-v8a`)**：`Qcom32VolteIms` Multi-ABI Fat APK（`v2.11` 实测通过；`v2.15` 修正 `v2.14` `RADIO_STATE_ON=10` 回归并保留全套通话生命周期与 Caller Allowlist 硬化，外部用户已在 Priv `AAW068` 与 Passport `oslo` 电信 `46011` 实测通过）已在 LineageOS 18.1（Android 11, API 30, `AAQ289` 及离线审计 `AAV985`/`AAW068`/`AAQ280`/`AAQ281`）上实测联通 46001 与电信 46003/46011；`Android.bp` 的 `arch: { arm64: { enabled: true, srcs: [...] } }` 会自动编译 64 位 `libimsa_probe.so`。
> - **Android 12（LineageOS 19.1）说明**：`Qcom32VolteIms`（`v2.11` 实测通过，`v2.15` 修正 `v2.14` 回归并经外部实机及全套主机单测通过；**请勿集成存在 `RADIO_STATE_ON` 缺陷的 `v2.14`**）已在社区 LineageOS 19.1（API 32，`SELinux=Permissive`）的一台 `wolverine` 联通 46001 上实测通过（包含 Android 12 持久化 `CarrierConfig` XML 回退，避免 `TeleService` 崩溃）；**严禁改动 `AndroidManifest.xml` 中零 `<uses-permission>` 约束，并保留所有含 `<intent-filter>` 组件的 `android:exported="true"` 与 `PendingIntent.FLAG_IMMUTABLE`（已内置）**。在 `SELinux=Enforcing` 的 Android 12 ROM 上请自行补齐并验证 `sepolicy` 规则；若您的设备启用了 Treble VNDK linker-namespace 隔离，请核实 `/system_ext/bin/libimsa_probe.so` 可按 `ro.baseband=msm` 加载 `/vendor/lib(64)/libqmi_client_qmux.so`。

## 一、合入 ROM 源码树的优势

1. **天然匹配 `platform` 签名**：无需关心用户刷入的是官方 `testkey` 还是您私有密钥签名的自编译包，`Soong` / `Make` 会自动使用当前构建树的 `certificate: "platform"` 为 `Qcom32VolteIms` 签名，安全运行于 `android.uid.phone` (`UID 1001`)。
2. **零 `<uses-permission>` 回归保障**：随系统构建放入 `/system_ext/priv-app/Qcom32VolteIms/`，不会触发 `sharedUserId` 权限重置。
3. **通用 `rild_ims0` 协议层与机型基带供给解耦**：`Qcom32VolteIms` 直接对接高通 QCRIL `/dev/socket/qmux_radio/rild_ims0` Protobuf 接口（32 位与 64 位同协议兼容）；而基带 EFS2 是持久存储在手机 `modemst1/modemst2` 分区中的非易失数据（已验证机型 Profile 见 [`devices/blackberry-passport-wolverine/`](../devices/blackberry-passport-wolverine/profile.json) 与 [`devices/blackberry-priv-venice/`](../devices/blackberry-priv-venice/profile.json)）。

## 二、集成步骤（3 步完成）

1. 在您的 Android 11 / 12 源码树新建目录 `packages/services/Qcom32VolteIms/`，将本仓库的以下文件/目录拷入：
   - `src/android-ims-service/AndroidManifest.xml` -> `packages/services/Qcom32VolteIms/AndroidManifest.xml`
   - `src/android-ims-service/res/` -> `packages/services/Qcom32VolteIms/res/`
   - `src/android-ims-service/src/` -> `packages/services/Qcom32VolteIms/src/`
   - `src/qmi-imsa-probe/{imsa_probe_v3.h,imsa_probe_v3.c,imsa_probe_v3_main.c,imsa_probe_arm64_main.c}` -> `packages/services/Qcom32VolteIms/jni/`（或整目录 `cp -r src/qmi-imsa-probe packages/services/Qcom32VolteIms/jni`，`Android.bp` 仅编译上述 3 个 `.c` 源文件）
   - `rom-integration/Android.bp` -> `packages/services/Qcom32VolteIms/Android.bp`
   - `rom-integration/device-qcom32-volte.mk` -> `packages/services/Qcom32VolteIms/device-qcom32-volte.mk`
2. 在您的设备仓库（如 `device/blackberry/wseries/device.mk` 或 `device/blackberry/venice/device.mk`）末尾引入 [`device-qcom32-volte.mk`](device-qcom32-volte.mk)：
   ```makefile
   $(call inherit-product, packages/services/Qcom32VolteIms/device-qcom32-volte.mk)
   ```
3. 在设备 overlay 中按归属包拆开设置默认绑定（可选；**注意 `config_ims_mmtel_package` 属于 `TeleService`，不可写入 `framework-res` 否则会触发 AAPT2 编译失败**）：
   - `overlay/frameworks/base/core/res/res/values/config.xml`：
     ```xml
     <bool name="config_device_volte_available">true</bool>
     <bool name="config_dynamic_bind_ims">true</bool>
     ```
   - `overlay/packages/services/Telephony/res/values/config.xml`：
     ```xml
     <string name="config_ims_mmtel_package">org.octolab.qcom32ims</string>
     ```

各 `MSM8974` / `MSM8992` 机型基带 PDP Profile 与音频路由适配详见 [`docs/guide/MSM8974_PORTING_GUIDE.md`](../docs/guide/MSM8974_PORTING_GUIDE.md) 与 [`devices/README.md`](../devices/README.md)。

## 三、社区公益 ROM 与商业授权边界

- **100% 免费纯公益社区 ROM 允许免费合入**：遵循 [`LICENSE`](../LICENSE) 中的 **PolyForm Noncommercial License 1.0.0**，完全免费向公众开放、无付费群/打赏门槛的第三方非商业社区 ROM 可直接集成，分发时须在源码与发布说明中保留原作者署名、`LICENSE`、`COMMERCIAL-LICENSE.md` 及 `Required Notice:` 非商用声明。
- **收费 ROM 与预刷售机须取得商业授权**：将本组件合入收费刷机包、会员/赞助解锁包，或预装于对外销售的二手机/翻新机整机中，均属于商业用途，须事先联系 **OctoLab**（`octoooo@octoooo.com`）获取书面付费授权（详见 [`COMMERCIAL-LICENSE.md`](../COMMERCIAL-LICENSE.md)）。
