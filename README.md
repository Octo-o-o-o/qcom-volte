# Qcom32 VoLTE：高通 32 位 Android 11 / 12 通话栈

**源码可见（PolyForm Noncommercial 1.0.0 + 商业授权）** · [English](README.en.md) · [设备范围](devices/README.md) · [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) · [官网源码](website/)

Qcom32 VoLTE 包含高通 32 位 Android 11 / 12（API 30–32）原生 IMS 服务和按设备隔离的基带 EFS 配置工具。唯一端到端完整实测设备为 BlackBerry Passport **SQW100-1 / `wolverine`**，社区 LineageOS 18.1 `wseries`（Android 11），基带 DI.4.0.1 M8974AAAAANAZM，中国联通 46001；同一台真机升级社区 LineageOS 19.1（Android 12，API 32，`Permissive`，内置 `com.passport.volte` v2.10）后已完成联通 46001 双向通话与 `Qcom32VolteManager` 只读状态实测。原厂 Passport 需要先进行 eMMC 硬件改造并安装社区 Android ROM。

> ⚠️ **紧急呼叫不受支持，也未获认证。请备另一部手机。** 在 2G/3G 已关闭的 LTE-only 网络中，本机可能无法拨通 110、112、119、120 或 911。
>
> **基带写入有风险。** 修改前独立备份本机 modem EFS（如 `modemst1`、`modemst2`、`fsg`），将备份保存在手机之外，风险自负。当前工具自动保存的是 EFS 检查日志和哈希，**不是可完整回灌的原始备份**；回滚执行固定值写入和条目删除，不保证恢复本机原值。请核实自己的恢复方案。
>
> **v1.2.4-r1 及更早版本缺少未验证机型门禁**（仍允许对未经验证的版本一键写入），且 **v1.2.4-r1 / v1.2.5-r1 会误判拦截真机 `.DI.4.0.1` 运行时基带串与非 Root 只读体检**；请升级至 v1.2.9-r1，勿用旧版在未验证机型上写入。

## 验证范围

| 项目 | 结果 |
| --- | --- |
| 联通 46001，一台 `wolverine`（Android 11 / LineageOS 18.1） | 已实测主叫、被叫、双向 AMR-WB、来电显示、通话中 LTE 数据保持、拔线重启恢复和四种交付方式。 |
| 联通 46001，一台 `wolverine`（Android 12 / 社区 LineageOS 19.1） | 已在社区 `Permissive` ROM（内置基于 IMS 2.10 的 `com.passport.volte`）与 AAB982 上实测 LTE 驻留、IMS 注册、主被叫双向通话及 `Qcom32VolteManager` 只读状态。无内置 IMS 的纯净 Android 12 独立部署/回滚与 `SELinux=Enforcing` Android 12 尚未真机验证。 |
| 联通 46001，一台 Passport Silver Edition（`oslo`） | 已在定向修复的 LineageOS 18.1 `20251205` 和 AAB982 上完成 IMS 注册，用户实测主叫、被叫正常。须先完成 ROM 准备和本机 EFS 恢复检查，仍走 CLI 实验入口。[安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) |
| 电信 46003 / 46011 | 已验证 LTE 与 IMS 注册；另有一台 46011 在免提下完成双向通话，顶部听筒无声仍在排查。EPS-only `fallbackmode=9` 防掉线曾观察 149 秒无掉线。 |
| 中国移动 | **未测试**；FDD B3/B8 仅为理论可能，Passport 不支持 TDD B38–41。 |
| IMS 短信 | **未实现**；服务不声明 `CAPABILITY_TYPE_SMS`。 |
| 紧急呼叫、VoWiFi、视频通话、呼叫转移/USSD/UT 等补充业务 | 不支持或未测试，不能依赖。 |
| 非中国运营商、其他 Passport 版本及其他设备 | 未测试；兼容性未知。 |

## 使用与回滚

本仓库源码默认只允许 `wolverine`（Android 11 / 12，API 30–32）进行部署；`oslo`（银色版）、`wichita`（AT&T）、`keian`（保时捷）及通用 `wseries` / `windermere` 默认只读。若社区 Android 12 ROM 已内置 `com.passport.volte` 等衍生 IMS 包，CLI、桌面 GUI 与手机管理端会自动识别其实时只读状态，并**自动锁定独立 `deploy` / `upgrade-apk`** 以防双 IMS 争抢 `rild_ims0`（仍保留只读状态检查、安装管理 App 与固定回滚）。实验性 CLI 写入必须同时提供 `--experimental-unverified-edition` 与交互式强确认；非交互时还需 `--i-understand-unverified-baseband-write`。银色版已实测的构建可用 `prepare-oslo-rom` 检查或修复旧 IMS 冲突。桌面 GUI 和手机管理端不提供这些机型的一键激活。所有识别出的 Passport 版本保留回滚入口，非 Passport 基带写入拒绝。

部署还必须通过旧 IMS 守护进程检查及基带预检：要求 `DI.4.0.1`、`AAAAANAZM`（真机运行时属性为 `.DI.4.0.1-00158-M8974AAAAANAZM-1`）和固件 `build_id:AAB982`；缺失或冲突时拒绝写入。重启后满足无信号条件时桌面端尝试固定回滚；仅 IMS 注册超时且 SIM 仍就绪时不会自动清理。回滚不受机型实验授权或 ROM/基带部署门禁阻断，也不保证原值或信号恢复。这些 v1.2.4 防护仅经离线／模拟验证，未在故障真机上验证。

```bash
python3 cli/volte_ctl.py status
python3 cli/volte_ctl.py inspect-device
python3 cli/volte_ctl.py deploy                  # wolverine；需先准备独立备份
python3 cli/volte_ctl.py rollback                # 固定清理操作，非原值备份恢复
python3 cli/gui.py                               # 图形界面
```

Windows EXE 图形界面可点击“执行固定基带清理并卸载”，命令行形式为 `<EXE> --cli rollback`；Android 管理端可点击回滚。各入口的回滚均有上述原值限制。完整步骤见 [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md)。请以手机实际通话验证为准，IMS 注册不等于通话成功。

四种交付形态包括 Windows 桌面 EXE、Android 管理端、跨平台 CLI/GUI 和 ROM 源码集成；四种方式仅在上述一台联通设备上完成端到端验证。

激活后可卸载手机伴侣 **Qcom32 VoLTE**，并断开电脑。请保留 **Qcom32 VoLTE IMS** 服务以继续使用原生 VoLTE。 [激活后的组件说明](docs/guide/INSTALL_AND_ROLLBACK.md#激活成功后可以卸载什么)

## v1.2.9-r1：Android 12（API 31/32）支持与 ROM 内置 IMS 防冲突保护

- **Android 12（LineageOS 19.1 / API 31–32）支持**：全栈（CLI、`device_readiness.py`、桌面 GUI/EXE、手机伴侣 `Qcom32VolteManager` v1.2.9-r1 与内置 AI Skill）将兼容 API 范围从固定 `SDK 30` 扩展至 `SDK 30–32`（Android 11 / 12），并保留 IMS 2.10 核心（已在一台社区 LineageOS 19.1 `wolverine` 联通 46001 上实测双向 VoLTE 通话与免 Root 状态读取；无内置 IMS 的纯净 Android 12 独立部署与 `SELinux=Enforcing` Android 12 尚未实机验证）。
- **ROM 内置 IMS 识别与双 IMS 冲突防护**：自动检测社区 Android 12 ROM 内置的 `com.passport.volte`（读取 `content://com.passport.volte.status` 显示真实状态，并在 CLI、桌面端、手机端与 Root 脚本 exit 26 自动阻断叠加安装 `org.octolab.qcom32ims`，保留状态检查、伴侣 App 安装与回滚）。
- **修复手机管理端 `upgrade` 按钮门禁缺陷**：修复旧版 `VolteManagerLogic.isRootOperationAllowed("upgrade", ...)` 在非 Passport 或不匹配 SDK 上误放行按钮的问题；同步更新桌面端与官网滞后的 `v2.8` 文案。

## v1.2.9-r1 下载

每个文件均提供独立的 `.sha256` 校验文件。

| 文件 | R2 镜像 | GitHub Release |
| --- | --- | --- |
| Windows EXE | [下载](https://qcom32-downloads.octoooo.com/v1.2.9-r1/qcom32-volte-1.2.9-r1-windows-x64.exe) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.9-r1/qcom32-volte-1.2.9-r1-windows-x64.exe.sha256) | [下载](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/qcom32-volte-1.2.9-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/qcom32-volte-1.2.9-r1-windows-x64.exe.sha256) |
| Manager APK | [下载](https://qcom32-downloads.octoooo.com/v1.2.9-r1/Qcom32VolteManager-1.2.9-r1.apk) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.9-r1/Qcom32VolteManager-1.2.9-r1.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/Qcom32VolteManager-1.2.9-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/Qcom32VolteManager-1.2.9-r1.apk.sha256) |
| IMS APK 2.10 | [下载](https://qcom32-downloads.octoooo.com/v1.2.9-r1/Qcom32VolteIms-2.10-r1-platform.apk) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.9-r1/Qcom32VolteIms-2.10-r1-platform.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/Qcom32VolteIms-2.10-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/Qcom32VolteIms-2.10-r1-platform.apk.sha256) |
| 便携包 | [下载](https://qcom32-downloads.octoooo.com/v1.2.9-r1/qcom32-volte-1.2.9-r1-portable.zip) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.9-r1/qcom32-volte-1.2.9-r1-portable.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/qcom32-volte-1.2.9-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/qcom32-volte-1.2.9-r1-portable.zip.sha256) |
| 源码包 | [下载](https://qcom32-downloads.octoooo.com/v1.2.9-r1/qcom32-volte-1.2.9-r1-source.zip) · [SHA-256](https://qcom32-downloads.octoooo.com/v1.2.9-r1/qcom32-volte-1.2.9-r1-source.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/qcom32-volte-1.2.9-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/qcom32-volte-1.2.9-r1-source.zip.sha256) |
| 全部校验和 | [SHA256SUMS.txt](https://qcom32-downloads.octoooo.com/v1.2.9-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom32-volte/releases/download/v1.2.9-r1/SHA256SUMS.txt) |

## 本地验证

```bash
python3 cli/build_all.py --host-tests-only
python3 cli/volte_ctl.py self-test
python3 .agents/skills/qcom32-volte/scripts/ai_device_helper.py self-test
cd website && npm test
```

## 致谢

感谢 [balika011](https://balika011.hu) 提供 LineageOS 18.1 `wseries` 移植和转换工具（[设备源码](https://github.com/BBAndroids/android_device_blackberry_wseries)）；感谢 guizmox 对 Passport LineageOS 的稳定化与社区贡献；感谢 [ikimi615](https://github.com/ikimi615/qualcomm-volte-enabler) 早期 `/dev/diag` 思路。

## 许可

源码可见：适用 [PolyForm Noncommercial 1.0.0](LICENSE)，商业授权另行提供，详见 [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md)。

## v1.2.6-r1 (2026-11-15)

- 修复 `v1.2.4-r1` / `v1.2.5-r1` 基带门禁误判：已验证 `wolverine` 真机在 Android 11 运行时上报 `gsm.version.baseband=.DI.4.0.1-00158-M8974AAAAANAZM-1`（不含 `MPSS.` 前缀），CLI、GUI/EXE、Manager APK 与 AI 辅助工具现统一校验 `DI.4.0.1` + `AAAAANAZM`，并在 Root 部署时继续强制校验 `/firmware/image/contents.txt` 的 `build_id:AAB982`（拦截 `DI.2.0.1`、`AAA*` 与缺失容器标识）。
- 修复非 Root 只读体检假阴性：未开启 ADB Root 或无本机 `su` 时，若运行时基带属性已匹配 `DI.4.0.1` / `AAAAANAZM`，只读体检提示开启 Root 后核验 `AAB982` 容器，不再误报基带不兼容；补充 `/dev/diag` 回滚超时/不可达时的 `AAB982` `NON-HLOS.bin` 与手机外 EFS 备份恢复指引。
- 延续 `v1.2.5-r1` 默认只读门禁与验证口径：`oslo`、`wichita`、`keian`、`wseries`、`windermere` 默认只读（保留回滚）；仅一台联通 46001 `wolverine` 完成通话实测，电信仅验证 LTE 与 IMS 注册（通话未测），移动未测，IMS 短信未实现，紧急呼叫不支持；固定回滚不保证恢复原值，`v1.2.4-r1` 及更早版本仍允许未验证版本一键写入，请升级至 `v1.2.6-r1`。
