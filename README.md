# Qcom VoLTE：高通双架构（32 位 + 64 位）Android 11 / 12 原生通话栈

**源码可见（PolyForm Noncommercial 1.0.0 + 商业授权）** · [English](README.en.md) · [设备范围](devices/README.md) · [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) · [官网源码](website/)

**Qcom VoLTE**（由 `qcom32-volte` 在 `v2.0.0-r1` 平滑升级为双架构通用栈）包含多架构（`armeabi-v7a` + `arm64-v8a`）Android 11 / 12（API 30–32）原生 IMS 服务和按设备隔离的基带 EFS / QMI 配置工具：

- **BlackBerry Passport（`wolverine` / SQW100-1，32 位 `MSM8974`）**：一台真机在社区 LineageOS 18.1（Android 11，`AAB982` `DI.4.0.1 M8974AAAAANAZM`，中国联通 `46001`）完成全部主被叫与四种交付方式验收；同一真机在社区 LineageOS 19.1（Android 12，API 32，`Permissive`，内置 `com.passport.volte` v2.10）完成联通 `46001` 双向通话与免 Root 状态验证。
- **BlackBerry Priv（`venice` / STV100，64 位 `MSM8992`，`v2.0.0-r1` 新增）**：一台真机在 LineageOS 18.1（Android 11，`AAQ289` `MPSS.BO.2.6`）完成 Multi-ABI Fat APK 免人工冷重启注册、5.1 秒飞行模式自恢复及**中国联通 `46001` 与中国电信 `46003`/`46011` 主被叫通话实测**；中国移动 `46000` IMS 配置已就绪，待实卡复核。

> ⚠️ **紧急呼叫不受支持，也未获认证。请备另一部手机。** 在 2G/3G 已关闭的 LTE-only 网络中，本机可能无法拨通 110、112、119、120 或 911。
>
> **基带写入有风险。** 修改前独立备份本机 modem EFS（如 `modemst1`、`modemst2`、`fsg`），将备份保存在手机之外，风险自负。当前工具自动保存的是 EFS 检查日志和哈希，**不是可完整回灌的原始备份**；回滚执行固定/对称清理，不保证恢复每机原值。请核实自己的恢复方案。
>
> **v1.2.4-r1 及更早版本缺少未验证机型门禁**（仍允许对未经验证的版本一键写入），**v1.2.4-r1 / v1.2.5-r1 会误判拦截真机 `.DI.4.0.1` 运行时基带串与非 Root 只读体检**，且 **v2.0.0-r1–v2.0.3-r1 的 Priv ARM64 PIE 二进制缺少 `PT_INTERP`**；请升级至 `v2.0.4-r1`，勿用旧版在未验证机型上写入。

## 验证范围

| 项目 | 结果 |
| --- | --- |
| Passport `wolverine`（32 位，Android 11 / LineageOS 18.1，联通 `46001`） | 已实测主叫、被叫、双向 AMR-WB、来电显示、通话中 LTE 数据保持、拔线重启恢复和四种交付方式。 |
| Passport `wolverine`（32 位，Android 12 / 社区 LineageOS 19.1，联通 `46001`） | 已在社区 `Permissive` ROM（内置 `com.passport.volte` v2.10）与 `AAB982` 上完成联通 `46001` 双向通话、`--efs-only`、`--replace-rom-bundled-ims`（官方 `2.11`）、零 EFS `restore-rom-ims` 切回、对称回滚与 8 小时+ 驻留实测。无内置 IMS 的纯净 Android 12 独立部署/回滚与 `SELinux=Enforcing` Android 12 尚未真机验证。 |
| Passport Silver Edition（`oslo`） | 一台在定向修复的 LineageOS 18.1 `20251205` 和 `AAB982` 上完成联通 `46001` 实验主被叫通话。仍默认只读、须走 CLI 实验入口。[安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) |
| Passport 电信 `46003` / `46011` 与移动 | 电信已验证 LTE 与 IMS 注册（另有一台 `46011` 免提双向有声、听筒无声仍在排查；EPS-only `fallbackmode=9` 观察 149 秒无掉线）。Passport 移动**未测试**（机身无 TDD B38–41）。 |
| **Priv `venice`（64 位 `MSM8992`，Android 11 / LineageOS 18.1，`AAQ289`）** | 一台 STV100 已实测联通 `46001`（`SIP/2.0 200 OK`、冷重启、5.1 秒飞行模式自恢复、主被叫通话）与电信 `46003`/`46011`（主被叫通话）。中国移动 `46000` IMS 配置已就绪，**待实卡复核**。 |
| IMS 短信 | **未实现**；服务不声明 `CAPABILITY_TYPE_SMS`。 |
| 紧急呼叫、VoWiFi、视频通话、呼叫转移/USSD/UT 等补充业务 | 不支持或未测试，不能依赖。 |
| 非中国运营商、其他 Passport 版本及其他未建档设备 | 未测试；兼容性未知。 |

## 三步上手与常用命令

1. 插入已开通 VoLTE 的手机卡，在手机「设置 → 系统 → 开发者选项」中打开 **USB 调试** 和 **Root 调试**；
2. 提前在手机外做好独立基带备份，再连电脑打开 Windows 一键版（或命令行），先点 **「1. 检查状态」** 再点 **「2. 一键开启 VoLTE」**；
3. 如果您的 Android 12 社区系统已经自带了 VoLTE（内置 `com.passport.volte` 或原生集成官方 `org.octolab.qcom32ims`），软件会自动识别当前版本与是否已经正常通话：已正常则提示无需重复操作，还没开基带可一键选 **「方式 A：只开启基带」**，想体验官方最新版 v2.14 也可随时 **零基带写入平滑升级或一键切回系统内置版**。

默认仅对已验证的 **Passport `wolverine`**（Android 11 / 12，API 30–32）与 **Priv `venice`**（Android 11，API 30）开放一键开启；其他 Passport 代号（`oslo`、`wichita`、`keian`、`wseries`、`windermere`）默认只读保护（保留回滚与 CLI 双确认实验入口），其他高通老旗舰提供 100% 只读体检与 `.agents/skills/qcom-volte/` AI 适配向导。

```bash
python3 cli/volte_ctl.py status                           # 只读检查当前手机与 VoLTE 状态
python3 cli/volte_ctl.py inspect-device                   # 100% 只读机型体检
python3 cli/volte_ctl.py deploy                           # 自动匹配 Passport / Priv 开启 VoLTE（需先独立备份）
python3 cli/volte_ctl.py deploy --efs-only                # 系统已自带 VoLTE：只开启基带，复用系统内置版
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # 系统已自带 VoLTE：开启基带并切换官方 v2.14
python3 cli/volte_ctl.py upgrade-apk --reboot             # 零基带写入：原位升级官方 v2.14 并重启验证
python3 cli/volte_ctl.py restore-rom-ims                  # 零基带写入：卸载官方版并一键切回系统内置版
python3 cli/volte_ctl.py rollback                         # 卸载并按机型执行固定 / 对称基带清理
python3 cli/gui.py                                        # 启动图形界面
```

开启成功后可卸载手机端状态 App **Qcom VoLTE**（`org.octolab.qcom32volte`）并关闭 Root 调试；请保留后台服务 **Qcom VoLTE IMS**（`org.octolab.qcom32ims`）。完整说明见 [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md)。

## v2.0.4-r1：全仓深度审计修复、Priv ARM64 `PT_INTERP` 根治与 `QcomVolteIms` v2.14 安全硬化

- **根治 Priv ARM64 关键缺陷与基带回滚安全加固**（Passport 32 位 `pp_regconfig_provision_v6` 与 `libimsa_probe.so` 零改动、SHA-256 100% 字节一致）：
  1. **修复 ARM64 PIE 缺少 `PT_INTERP`（`v2.0.0-r1`–`v2.0.3-r1` 必现 `SIGSEGV 139`）**：修正 `cli/build_all.py` 链接符号 `-Wl,-u,priv_arm64_interpreter` 并新增构建期 ELF `PT_INTERP` 与 Multi-ABI APK 双架构核验；
  2. **修复只读探针 `imsa_probe_arm64_main.c --probe-pdc-wds` 误发写消息 ID**：`WDS_CREATE_PROFILE (0x0027)` / `PDC_SET_SELECTED_CONFIG (0x0023)` 修正为纯只读 `0x002A` / `0x0022` / `0x0024`，并改为三态原子 RX 环形缓冲；
  3. **Priv 回滚安全化**：移除回滚误写 `/data/ps_sys_data_configurations.txt`（`cmnet`），在失败分支自动触发回滚，新增 `--delete-ims-profile` 并在 `--rollback-venice-volte` 之前执行（由 `EFS_SYNC` 统一落盘），禁用危险 `--imss-enable-volte` (`0x0053`)，修复 DIAG F3 同读包误报坏 CRC；
- **Android `QcomVolteIms` `v2.14`、`QcomVolteManager` `v2.0.4-r1`、桌面 CLI/GUI 与 AI 技能全栈加固**：
  4. **权限与通话状态机防线**：为 `VolteStatusProvider` 新增调用方白名单（`UID 0/1000/1001/2000` 及官方包），修复 `VolteAdminReceiver` 未知 `op` 越权并迁出主线程，修复去电复拨同 `callIndex` 复用、空闲会话误发 `REQ_8`、未实现 `merge()`/`update()` 锁死 `ImsCall`、MO `+CSSI` 误报远端保持、`STATE_LOCK` 持有 14 秒 QMI 阻塞及 `redactPii()` 破坏基带串等问题；
  5. **Manager App 与桌面端跨架构防误推**：修复手机端在 Priv 上误执行 32 位探针及误报 `imsqmidaemon` 冲突；桌面 CLI/GUI 改为按实机动态解析并硬拦截跨架构二进制推送；
  6. **技能、文档与官网全量修正**：修正 `ai_device_helper.py` Priv SDK 路由/预检顺序/Windows `cp1252` 编码、`rom-integration` overlay 归属包、`MSM8974_PORTING_GUIDE` 路径与官网语言切换循环/CSP/对比度问题。
- **验证边界说明**：Passport 32 位原生二进制与签名证书零变动；Priv 64 位原生 C 修复、`QcomVolteIms` `v2.14`、`QcomVolteManager` `v2.0.4-r1` 及桌面/网站更新已通过全量宿主机单测（C 629 项 + IMS 257 项 + Manager 169 项 + CLI/Skill/官网全绿）与 ELF 字节核验，**待实机硬件复核确认**。

## v2.0.4-r1 下载

每个文件均提供独立的 `.sha256` 校验文件。

| 文件 | R2 镜像 (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [下载](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-windows-x64.exe.sha256) |
| Manager APK | [下载](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteManager-2.0.4-r1.apk.sha256) |
| Multi-ABI IMS APK 2.14 | [下载](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/QcomVolteIms-2.14-r1-platform.apk.sha256) |
| 便携包 | [下载](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-portable.zip.sha256) |
| 源码包 | [下载](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/qcom-volte-2.0.4-r1-source.zip.sha256) |
| 全部校验和 | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.4-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.4-r1/SHA256SUMS.txt) |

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
