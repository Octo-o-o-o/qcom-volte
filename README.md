# Qcom VoLTE：高通双架构（32 位 + 64 位）Android 11 / 12 原生通话栈

**源码可见（PolyForm Noncommercial 1.0.0 + 商业授权）** · [English](README.en.md) · [设备范围](devices/README.md) · [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) · [官网源码](website/)

**Qcom VoLTE**（由 `qcom32-volte` 在 `v2.0.0-r1` 平滑升级为双架构通用栈）包含多架构（`armeabi-v7a` + `arm64-v8a`）Android 11 / 12（API 30–32）原生 IMS 服务和按设备隔离的基带 EFS / QMI 配置工具：

- **BlackBerry Passport（`wolverine` / SQW100-1，32 位 `MSM8974`）**：一台真机在社区 LineageOS 18.1（Android 11，`AAB982` `DI.4.0.1 M8974AAAAANAZM`，中国联通 `46001`）完成全部主被叫与四种交付方式验收；同一真机在社区 LineageOS 19.1（Android 12，API 32，`Permissive`，内置 `com.passport.volte` v2.10）完成联通 `46001` 双向通话与免 Root 状态验证。
- **BlackBerry Priv（`venice` / STV100，64 位 `MSM8992`，`v2.0.0-r1` 新增）**：一台真机在 LineageOS 18.1（Android 11，`AAQ289` `MPSS.BO.2.6`）完成 Multi-ABI Fat APK 免人工冷重启注册、5.1 秒飞行模式自恢复及**中国联通 `46001` 与中国电信 `46003`/`46011` 主被叫通话实测**；中国移动 `46000` IMS 配置已就绪，待实卡复核。

> ⚠️ **紧急呼叫不受支持，也未获认证。请备另一部手机。** 在 2G/3G 已关闭的 LTE-only 网络中，本机可能无法拨通 110、112、119、120 或 911。
>
> **基带写入有风险。** 修改前独立备份本机 modem EFS（如 `modemst1`、`modemst2`、`fsg`），将备份保存在手机之外，风险自负。当前工具自动保存的是 EFS 检查日志和哈希，**不是可完整回灌的原始备份**；回滚执行固定/对称清理，不保证恢复每机原值。请核实自己的恢复方案。
>
> **v1.2.4-r1 及更早版本缺少未验证机型门禁**（仍允许对未经验证的版本一键写入），且 **v1.2.4-r1 / v1.2.5-r1 会误判拦截真机 `.DI.4.0.1` 运行时基带串与非 Root 只读体检**；请升级至 `v2.0.0-r1`，勿用旧版在未验证机型上写入。

## 验证范围

| 项目 | 结果 |
| --- | --- |
| Passport `wolverine`（32 位，Android 11 / LineageOS 18.1，联通 `46001`） | 已实测主叫、被叫、双向 AMR-WB、来电显示、通话中 LTE 数据保持、拔线重启恢复和四种交付方式。 |
| Passport `wolverine`（32 位，Android 12 / 社区 LineageOS 19.1，联通 `46001`） | 已在社区 `Permissive` ROM（内置基于 IMS 2.10 的 `com.passport.volte`）与 `AAB982` 上实测 LTE 驻留、IMS 注册、主被叫双向通话及免 Root 状态；`v2.0.0-r1` 提供显式 `--efs-only` 与 `--replace-rom-bundled-ims` 双模式。无内置 IMS 的纯净 Android 12 独立部署/回滚与 `SELinux=Enforcing` Android 12 尚未真机验证。 |
| Passport Silver Edition（`oslo`） | 一台在定向修复的 LineageOS 18.1 `20251205` 和 `AAB982` 上完成联通 `46001` 实验主被叫通话。仍默认只读、须走 CLI 实验入口。[安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) |
| Passport 电信 `46003` / `46011` 与移动 | 电信已验证 LTE 与 IMS 注册（另有一台 `46011` 免提双向有声、听筒无声仍在排查；EPS-only `fallbackmode=9` 观察 149 秒无掉线）。Passport 移动**未测试**（机身无 TDD B38–41）。 |
| **Priv `venice`（64 位 `MSM8992`，Android 11 / LineageOS 18.1，`AAQ289`）** | 一台 STV100 已实测联通 `46001`（`SIP/2.0 200 OK`、冷重启、5.1 秒飞行模式自恢复、主被叫通话）与电信 `46003`/`46011`（主被叫通话）。中国移动 `46000` IMS 配置已就绪，**待实卡复核**。 |
| IMS 短信 | **未实现**；服务不声明 `CAPABILITY_TYPE_SMS`。 |
| 紧急呼叫、VoWiFi、视频通话、呼叫转移/USSD/UT 等补充业务 | 不支持或未测试，不能依赖。 |
| 非中国运营商、其他 Passport 版本及其他未建档设备 | 未测试；兼容性未知。 |

## 使用与回滚

默认仅允许已验证的 **Passport `wolverine`**（Android 11 / 12，API 30–32）与 **Priv `venice`**（Android 11，API 30）一键激活；Passport 其他代号（`oslo`、`wichita`、`keian`、`wseries`、`windermere`）默认只读（保留回滚与 CLI 双确认实验入口），其他未建档 32/64 位机型保持只读并内置 4-Gate 体检与 `.agents/skills/qcom-volte/` AI 自助适配技能。

- **Passport 预检**：检查旧 IMS 守护进程（`imsqmidaemon` 等）、`DI.4.0.1` + `AAAAANAZM` 基带和固件 `build_id:AAB982`。若社区 Android 12 ROM 内置 `com.passport.volte`，默认阻断叠加安装，并提供显式安全二选一：`deploy --efs-only`（仅写基带 EFS 复用内置 IMS）或 `deploy --replace-rom-bundled-ims` / `upgrade-apk --replace-rom-bundled-ims --reboot`（无损停用内置并替换官方 `org.octolab.qcom32ims`，需 `test-keys`，回滚可复原）。
- **Priv 预检**：检查 `MPSS.BO.2.6` / `M8994FAAAANAZM` 基带与固件 `build_id:AAQ289`；自动调用 `venice_qmi_ctl_arm64`（WDS `Profile3` + `QMI_DSD` APN 注册，**严禁发 `QMI_IMSS 0x0053`**）与 `venice_efs_provision_arm64 --provision-venice-volte`（53 项 Standalone Hexagon DCM，保持 `qp_ims_config[3]=00`），并支持对称回滚 `--rollback-venice-volte`。

```bash
python3 cli/volte_ctl.py status
python3 cli/volte_ctl.py inspect-device
python3 cli/volte_ctl.py deploy                           # 自动匹配 Passport ARM32 或 Priv ARM64；需先独立备份
python3 cli/volte_ctl.py deploy --efs-only                # Android 12 内置 com.passport.volte 模式 A
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # Android 12 内置 com.passport.volte 模式 B（可回滚）
python3 cli/volte_ctl.py rollback                         # 按机型执行固定 / 对称基带清理并卸载
python3 cli/gui.py                                        # 图形界面
```

激活后可卸载手机伴侣 **Qcom VoLTE**（`org.octolab.qcom32volte`）并关闭 Root 调试；请保留 **Qcom VoLTE IMS**（`org.octolab.qcom32ims`，保留技术包名以兼容 v1.x 无缝升级）。完整步骤见 [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md)。

## v2.0.0-r1：品牌升级 `qcom-volte`、黑莓 Priv 64 位完整支持与 Android 12 双模式

- **平滑品牌升级至 `qcom-volte`**：公开仓迁移至 [`Octo-o-o-o/qcom-volte`](https://github.com/Octo-o-o-o/qcom-volte)（旧仓 `qcom32-volte` 保留 GitHub 301 重定向），官网迁移至 [`qcom-volte.octoooo.com`](https://qcom-volte.octoooo.com/)（旧域名 `qcom32-volte.octoooo.com` 与 `passport-volte.octoooo.com` 均 301 跳转），保留全部历史 `v1.0.0-r1`–`v1.2.9-r1` 不可变发行资产与技术包名无缝升级。
- **黑莓 Priv（`venice` / `MSM8992` / 64 位 `arm64-v8a`）完整落地**：新增 `src/modem-efs-provisioner-msm8992/`（64 位 Linux 3.10 `/dev/diag`、`QMI_WDS`/`QMI_DSD` 工具与 53 项 Standalone DCM 供给/对称回滚）、ARM64 `libimsa_probe.so` 与单包 Multi-ABI Fat `QcomVolteIms` APK（同时嵌入 `armeabi-v7a` + `arm64-v8a`）；`Passport` ARM32 产物与 `v1.2.9-r1` 逐字节一致。
- **Android 12 ROM 内置 IMS 双安全模式**：针对社区 LineageOS 19.1 内置 `com.passport.volte`，在默认防冲突阻断基础上新增 `--efs-only`（复用内置，兼容 `release-keys`）与无损 `--replace-rom-bundled-ims`（不动 `/system_ext`、失败零 EFS 写入自动复原、回滚可恢复内置包），并修复慢启动 `wait_after_reboot` 超时重试。

## v2.0.0-r1 下载

每个文件均提供独立的 `.sha256` 校验文件。

| 文件 | R2 镜像 (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [下载](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-windows-x64.exe.sha256) |
| Manager APK | [下载](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteManager-2.0.0-r1.apk.sha256) |
| Multi-ABI IMS APK 2.10 | [下载](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/QcomVolteIms-2.11-r1-platform.apk.sha256) |
| 便携包 | [下载](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-portable.zip.sha256) |
| 源码包 | [下载](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/qcom-volte-2.0.0-r1-source.zip.sha256) |
| 全部校验和 | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.0-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.0-r1/SHA256SUMS.txt) |

## 本地验证

```bash
python3 cli/build_all.py --host-tests-only
python3 cli/volte_ctl.py self-test
python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py self-test
python3 .agents/skills/qcom-volte/scripts/ai_device_helper.py validate-profile
cd website && npm test
```

## 致谢

感谢 [balika011](https://balika011.hu) 提供 LineageOS 18.1 `wseries` 与 `venice` 移植和转换工具（[Passport 设备源码](https://github.com/BBAndroids/android_device_blackberry_wseries)）；感谢 guizmox 对 Passport LineageOS 的稳定化与社区贡献；感谢 [ikimi615](https://github.com/ikimi615/qualcomm-volte-enabler) 早期 `/dev/diag` 思路。

## 许可

源码可见：适用 [PolyForm Noncommercial 1.0.0](LICENSE)，商业授权另行提供，详见 [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md)。

## v1.2.6-r1 (2026-11-15)

- 修复 `v1.2.4-r1` / `v1.2.5-r1` 基带门禁误判：已验证 `wolverine` 真机在 Android 11 运行时上报 `gsm.version.baseband=.DI.4.0.1-00158-M8974AAAAANAZM-1`（不含 `MPSS.` 前缀），CLI、GUI/EXE、Manager APK 与 AI 辅助工具现统一校验 `DI.4.0.1` + `AAAAANAZM`，并在 Root 部署时继续强制校验 `/firmware/image/contents.txt` 的 `build_id:AAB982`（拦截 `DI.2.0.1`、`AAA*` 与缺失容器标识）。
- 修复非 Root 只读体检假阴性：未开启 ADB Root 或无本机 `su` 时，若运行时基带属性已匹配 `DI.4.0.1` / `AAAAANAZM`，只读体检提示开启 Root 后核验 `AAB982` 容器，不再误报基带不兼容；补充 `/dev/diag` 回滚超时/不可达时的 `AAB982` `NON-HLOS.bin` 与手机外 EFS 备份恢复指引。
- 延续 `v1.2.5-r1` 默认只读门禁与验证口径：`oslo`、`wichita`、`keian`、`wseries`、`windermere` 默认只读（保留回滚）；仅一台联通 46001 `wolverine` 完成通话实测，电信仅验证 LTE 与 IMS 注册（通话未测），移动未测，IMS 短信未实现，紧急呼叫不支持；固定回滚不保证恢复原值，`v1.2.4-r1` 及更早版本仍允许未验证版本一键写入，请升级至 `v1.2.6-r1`。
