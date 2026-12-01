# Qcom VoLTE：高通双架构（32 位 + 64 位）Android 11 / 12 原生通话栈

**源码可见（PolyForm Noncommercial 1.0.0 + 商业授权）** · [English](README.en.md) · [设备范围](devices/README.md) · [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) · [官网源码](website/)

**Qcom VoLTE**（由 `qcom32-volte` 在 `v2.0.0-r1` 平滑升级为双架构通用栈）包含多架构（`armeabi-v7a` + `arm64-v8a`）Android 11 / 12（API 30–32）原生 IMS 服务和按设备隔离的基带 EFS / QMI 配置工具：

- **BlackBerry Passport（`wolverine` / SQW100-1，32 位 `MSM8974`）**：一台真机在社区 LineageOS 18.1（Android 11，`AAB982` `DI.4.0.1 M8974AAAAANAZM`，中国联通 `46001`）完成全部主被叫与四种交付方式验收；同一真机在社区 LineageOS 19.1（Android 12，API 32，`Permissive`，内置 `com.passport.volte` v2.10）完成联通 `46001` 双向通话与免 Root 状态验证。
- **BlackBerry Priv（`venice` / STV100，64 位 `MSM8992`，`v2.0.0-r1` 新增）**：一台真机在 LineageOS 18.1（Android 11，`AAQ289` `MPSS.BO.2.6`）完成 Multi-ABI Fat APK 免人工冷重启注册、5.1 秒飞行模式自恢复及**中国联通 `46001` 与中国电信 `46003`/`46011` 主被叫通话实测**；中国移动 `46000` IMS 配置已就绪，待实卡复核。

> ⚠️ **紧急呼叫不受支持，也未获认证。请备另一部手机。** 在 2G/3G 已关闭的 LTE-only 网络中，本机可能无法拨通 110、112、119、120 或 911。
>
> **基带写入有风险。** 修改前独立备份本机 modem EFS（如 `modemst1`、`modemst2`、`fsg`），将备份保存在手机之外，风险自负。当前工具自动保存的是 EFS 检查日志和哈希，**不是可完整回灌的原始备份**；回滚执行固定/对称清理，不保证恢复每机原值。请核实自己的恢复方案。
>
> **v1.2.4-r1 及更早版本缺少未验证机型门禁**（仍允许对未经验证的版本一键写入），且 **v1.2.4-r1 / v1.2.5-r1 会误判拦截真机 `.DI.4.0.1` 运行时基带串与非 Root 只读体检**；请升级至 `v2.0.3-r1`，勿用旧版在未验证机型上写入。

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
3. 如果您的 Android 12 社区系统已经自带了 VoLTE（内置 `com.passport.volte` 或原生集成官方 `org.octolab.qcom32ims`），软件会自动识别当前版本与是否已经正常通话：已正常则提示无需重复操作，还没开基带可一键选 **「方式 A：只开启基带」**，想体验官方最新版 v2.13 也可随时 **零基带写入平滑升级或一键切回系统内置版**。

默认仅对已验证的 **Passport `wolverine`**（Android 11 / 12，API 30–32）与 **Priv `venice`**（Android 11，API 30）开放一键开启；其他 Passport 代号（`oslo`、`wichita`、`keian`、`wseries`、`windermere`）默认只读保护（保留回滚与 CLI 双确认实验入口），其他高通老旗舰提供 100% 只读体检与 `.agents/skills/qcom-volte/` AI 适配向导。

```bash
python3 cli/volte_ctl.py status                           # 只读检查当前手机与 VoLTE 状态
python3 cli/volte_ctl.py inspect-device                   # 100% 只读机型体检
python3 cli/volte_ctl.py deploy                           # 自动匹配 Passport / Priv 开启 VoLTE（需先独立备份）
python3 cli/volte_ctl.py deploy --efs-only                # 系统已自带 VoLTE：只开启基带，复用系统内置版
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # 系统已自带 VoLTE：开启基带并切换官方 v2.13
python3 cli/volte_ctl.py restore-rom-ims                  # 零基带写入：卸载官方版并一键切回系统内置版
python3 cli/volte_ctl.py rollback                         # 卸载并按机型执行固定 / 对称基带清理
python3 cli/gui.py                                        # 启动图形界面
```

开启成功后可卸载手机端状态 App **Qcom VoLTE**（`org.octolab.qcom32volte`）并关闭 Root 调试；请保留后台服务 **Qcom VoLTE IMS**（`org.octolab.qcom32ims`）。完整说明见 [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md)。

## v2.0.3-r1：全链路通话生命周期硬化与挂断/拒接卡死防线（`QcomVolteIms` v2.13）

- **延续并全面加固 `v2.12` 拒接来电修复**：在 `v2.12` 将拒接来电改为按 AOSP/CAF 契约上报 `callSessionTerminated(143, LOCAL_CALL_DECLINE)` 的基础上，`v2.13` 针对整个 IMS 通话生命周期与 AOSP 框架竞态完成 7 项深度加固：
  1. **关闭 AOSP `ImsManager.takeCall()` 早断竞态窗口**：来电在 `setListener()` 刚绑定、但 `ImsPhoneCallTracker.addConnection()` 尚未挂载前的 ~2ms 窗口内，若远端提前挂断不再 0ms 立即丢弃终止回调，而是延迟 250ms 安全投递（本机主动拒接/挂断仍 0ms 立即完成）；
  2. **挂断看门狗重试与兜底终止**：全部通话超时改用单调时钟（免疫 NTP/基带对时跳变）；已发起挂断/拒接的通话 2.5 秒未结束时自动重试一次 `REQ_HANGUP`，6 秒仍滞留或 `GET_CURRENT_CALLS` 报错时强制终止清理，防止 `DISCONNECTING` 无按钮界面永久锁死；
  3. **在途快照防复活与同 `callIndex` 复用隔离**：屏蔽已发起本地挂断/拒接后的过期 `ALERTING`/`ACTIVE` 快照避免界面复活；基带跨方向或跨呼叫复用同一 `callIndex` 时自动结束旧会话、隔离新会话；取消的未绑定去电在 10 秒内若冒出孤儿呼出则自动挂断，且多通保持场景下未绑定去电超时不再受 `calls.isEmpty()` 误阻；
  4. **RIL 挂起请求超时回收与即时唤醒**：所有 RIL 请求增加截止时间回收（`REQ_HANGUP`/`REQ_LAST_CALL_FAIL_CAUSE` ≤6s，其余 ≤10s），丢包永不卡死 `callSyncInFlight` / `regPollInFlight`；全部通话控制指令即时唤醒读线程（零待机额外唤醒）；
  5. **基带异常与 `EINTR` 防护**：监听 `UNSOL_RADIO_STATE_CHANGED`（非 `ON` 如 modem SSR / 飞行模式）与服务 `onDestroy()` 主动清理在途通话；`LocalSocketTransport` 对 `Os.poll` `EINTR` 重试而非断链掉线；
  6. **全链路拒接原因与 Binder 异常隔离**：补齐 `SIP_BUSY`/`LOW_BATTERY`/`BLACKLISTED_CALL_ID` 拒接码映射，阻止已终止会话误发 `hold`/`resume`/`DTMF`，包裹 `notifyIncomingCall` 与所有回调 Binder 调用防止主线程崩溃。
- **验证边界说明**：`v2.12` / `v2.13` 全部通话生命周期修复已通过反编译真机 `telephony-common.jar` / `ImsCall` / `ImsManager`、历史实机 logcat 复盘及完整离线主机回归单测验证，**待受影响用户真机实测确认**；全部 6 个基带原生二进制与签名证书零变动，已激活用户（含银色版 `oslo`）可直接零基带写入安装 `QcomVolteIms-2.13-r1-platform.apk` 并重启一次生效。

## v2.0.3-r1 下载

每个文件均提供独立的 `.sha256` 校验文件。

| 文件 | R2 镜像 (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [下载](https://qcom-downloads.octoooo.com/v2.0.3-r1/qcom-volte-2.0.3-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.3-r1/qcom-volte-2.0.3-r1-windows-x64.exe.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/qcom-volte-2.0.3-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/qcom-volte-2.0.3-r1-windows-x64.exe.sha256) |
| Manager APK | [下载](https://qcom-downloads.octoooo.com/v2.0.3-r1/QcomVolteManager-2.0.3-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.3-r1/QcomVolteManager-2.0.3-r1.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/QcomVolteManager-2.0.3-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/QcomVolteManager-2.0.3-r1.apk.sha256) |
| Multi-ABI IMS APK 2.13 | [下载](https://qcom-downloads.octoooo.com/v2.0.3-r1/QcomVolteIms-2.13-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.3-r1/QcomVolteIms-2.13-r1-platform.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/QcomVolteIms-2.13-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/QcomVolteIms-2.13-r1-platform.apk.sha256) |
| 便携包 | [下载](https://qcom-downloads.octoooo.com/v2.0.3-r1/qcom-volte-2.0.3-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.3-r1/qcom-volte-2.0.3-r1-portable.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/qcom-volte-2.0.3-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/qcom-volte-2.0.3-r1-portable.zip.sha256) |
| 源码包 | [下载](https://qcom-downloads.octoooo.com/v2.0.3-r1/qcom-volte-2.0.3-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.3-r1/qcom-volte-2.0.3-r1-source.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/qcom-volte-2.0.3-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/qcom-volte-2.0.3-r1-source.zip.sha256) |
| 全部校验和 | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.3-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.3-r1/SHA256SUMS.txt) |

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
