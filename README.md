# Qcom VoLTE：高通双架构（32 位 + 64 位）Android 11 / 12 原生通话栈

**源码可见（PolyForm Noncommercial 1.0.0 + 商业授权）** · [English](README.en.md) · [多语言贡献 / Translating](TRANSLATING.md) · [设备范围](devices/README.md) · [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) · [官网源码](website/)

**Qcom VoLTE**（由 `qcom32-volte` 在 `v2.0.0-r1` 平滑升级为双架构通用栈）包含多架构（`armeabi-v7a` + `arm64-v8a`）Android 11 / 12（API 30–32）原生 IMS 服务和按设备隔离的基带 EFS / QMI 配置工具：

- **BlackBerry Passport（`wolverine` / SQW100-1 与其他 Passport 代号，32 位 `MSM8974`）**：一台 SQW100-1 `wolverine` 在社区 LineageOS 18.1（Android 11，`AAB982` `DI.4.0.1 M8974AAAAANAZM`，中国联通 `46001`）完成全部主被叫与四种交付方式验收，并在社区 LineageOS 19.1（Android 12，API 32，`Permissive`，内置 `com.passport.volte` v2.10）完成联通 `46001` 双向通话与免 Root 状态验证；`v2.0.5-r1` 在桌面 GUI、手机管理端与 CLI 中同步开放银色版 `oslo` 及 `wichita`、`keian`、`wseries`、`windermere` 实验性一键激活（须输入风险确认口令并先自动完成带 SHA-256 校验的原始 `modemst1`/`modemst2`/`fsg` 分区机外备份，外部用户已在银色版 `oslo` 电信 `46011` 反馈通过）。
- **BlackBerry Priv（`venice` / STV100，64 位 `MSM8992`）**：一台真机在 LineageOS 18.1（Android 11，`AAQ289` `MPSS.BO.2.6`）完成 Multi-ABI Fat APK 免人工冷重启注册、5.1 秒飞行模式自恢复及**中国联通 `46001` 与中国电信 `46003`/`46011` 主被叫通话实测**；`v2.0.5-r1` 基于 5 份原厂 `NON-HLOS` 镜像离线二进制审计，同步开放同源 `MPSS.BO.2.6.2.C2` 基带（`AAV985`、`AAW068`、`AAQ280`、`AAQ281`，无需降级刷回 `AAQ289`，写前强制口令确认与原始 EFS 分区机外备份，外部用户已在 `AAW068` 电信 `46011` 反馈通过）；中国移动 `46000` IMS 配置已就绪，待实卡复核。

> ⚠️ **紧急呼叫不受支持，也未获认证。请备另一部手机。** 在 2G/3G 已关闭的 LTE-only 网络中，本机可能无法拨通 110、112、119、120 或 911。
>
> **基带写入有风险。** 修改前务必持有并妥善保存在手机之外的原始基带分区备份（`modemst1`、`modemst2`、`fsg`），风险自负。`v2.0.5-r1` 新增 `backup-efs` 命令并在实验性机型/基带写入前强制自动拉取原始 EFS 分区；常规检查日志和哈希仍**不是可完整回灌的原始备份**，固定/对称回滚也不保证恢复每机每字节原值。
>
> **多语言支持（`v2.0.6-r1` / `QcomVolteIms v2.16`）**：已为 `QcomVolteIms`、`QcomVolteManager` 与桌面 GUI/CLI 全面接入社区可扩展 JSON 多语言架构（`Follow System` / `English` / `简体中文` + 英文回退，支持越南语 `vi.json` 等社区语言零代码提交扩充，详见 [TRANSLATING.md](TRANSLATING.md)）。
>
> **重要升级提示（请立即升级至 `v2.0.6-r1`）**：**`v2.0.4-r1`（`QcomVolteIms v2.14`）存在 P0 级 `RADIO_STATE_ON` 常量回归缺陷**（将高通真实无线电就绪态 `10` 误判为 `2`，导致 Passport 与 Priv 实机持续显示「IMS 未注册」），已由 **`v2.0.5-r1` 及最新的 `v2.0.6-r1`（`QcomVolteIms v2.16`）彻底修复**（支持零基带写入原位升级）。此外，`v1.2.4-r1` 及更早版本缺少未验证机型门禁，`v1.2.4-r1` / `v1.2.5-r1` 会误判拦截 `.DI.4.0.1` 运行时基带串，`v2.0.0-r1`–`v2.0.3-r1` 的 Priv ARM64 PIE 二进制缺少 `PT_INTERP`。请统一升级至 **`v2.0.6-r1`**。

## 验证范围

| 项目 | 结果 |
| --- | --- |
| Passport `wolverine`（32 位，Android 11 / LineageOS 18.1，联通 `46001`） | 已实测主叫、被叫、双向 AMR-WB、来电显示、通话中 LTE 数据保持、拔线重启恢复和四种交付方式。 |
| Passport `wolverine`（32 位，Android 12 / 社区 LineageOS 19.1，联通 `46001`） | 已在社区 `Permissive` ROM（内置 `com.passport.volte` v2.10）与 `AAB982` 上完成联通 `46001` 双向通话、`--efs-only`、`--replace-rom-bundled-ims`（官方 `2.11`）、零 EFS `restore-rom-ims` 切回、对称回滚与 8 小时+ 驻留实测。无内置 IMS 的纯净 Android 12 独立部署/回滚与 `SELinux=Enforcing` Android 12 尚未真机验证。 |
| Passport Silver Edition（`oslo`）与其他 Passport 代号（`wichita`/`keian`/`wseries`/`windermere`） | `oslo` 已在定向修复的 LineageOS 18.1 `20251205` + `AAB982` 完成联通 `46001` 实验主被叫通话，另有外部用户使用 `v2.0.5-r1`（`v2.15`）反馈银色版 `oslo` 电信 `46011` 工作正常。`v2.0.5-r1` 起在桌面 GUI、手机管理端与 CLI 中均开放实验性激活，写前强制二次风险口令确认与自动原始 EFS 分区备份。[安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md) |
| Passport 电信 `46003` / `46011` 与移动 | 电信已验证 LTE 与 IMS 注册（另有一台 `46011` 免提双向有声、听筒无声仍在排查；EPS-only `fallbackmode=9` 观察 149 秒无掉线；外部用户反馈 `oslo` 电信 `46011` 在 `v2.0.5-r1` 下可用）。Passport 移动**未测试**（机身无 TDD B38–41）。 |
| **Priv `venice`（64 位 `MSM8992`，Android 11 / LineageOS 18.1，`AAQ289` 及离线审计 `AAV985`/`AAW068`/`AAQ280`/`AAQ281`）** | 一台 STV100（`AAQ289`）已实测联通 `46001`（`SIP/2.0 200 OK`、冷重启、5.1 秒飞行模式自恢复、主被叫通话）与电信 `46003`/`46011`（主被叫通话）；`AAV985`/`AAW068`/`AAQ280`/`AAQ281` 经 5 镜像离线二进制审计开放（写前强制口令确认与原始 EFS 分区备份，外部用户已在 `AAW068` 电信 `46011` 反馈 `v2.0.5-r1` 可用）。中国移动 `46000` IMS 配置已就绪，**待实卡复核**。 |
| IMS 短信 | **未实现**；服务不声明 `CAPABILITY_TYPE_SMS`。 |
| 紧急呼叫、VoWiFi、视频通话、呼叫转移/USSD/UT 等补充业务 | 不支持或未测试，不能依赖。 |
| 非中国运营商及其他未建档设备 | 未测试；非 Passport / 非 Priv 机型严禁写入基带，仅提供只读体检与 AI 移植引导。 |

## 三步上手与常用命令

1. 插入已开通 VoLTE 的手机卡，在手机「设置 → 系统 → 开发者选项」中打开 **USB 调试** 和 **Root 调试**；
2. 连电脑打开 Windows 一键版（或命令行），先点 **「1. 检查状态」**，再点 **「2. 一键开启 VoLTE」**（已验证的 Passport `wolverine` 与 Priv `AAQ289` 可直接开启；其他 Passport 版本与 Priv 离线审计基带 `AAV985`/`AAW068`/`AAQ280`/`AAQ281` 在输入风险确认口令并自动完成原始 EFS 分区备份后同样可一键开启）；
3. 如果您的 Android 12 社区系统已经自带了 VoLTE（内置 `com.passport.volte` 或原生集成官方 `org.octolab.qcom32ims`），软件会自动识别当前版本与是否已经正常通话：已正常则提示无需重复操作，还没开基带可一键选 **「方式 A：只开启基带」**，想体验官方最新版 `v2.15` 也可随时 **零基带写入平滑升级或一键切回系统内置版**。

Passport 各硬件版本（`wolverine`、`oslo`、`wichita`、`keian`、`wseries`、`windermere`，Android 11 / 12，API 30–32）与 Priv `venice`（`AAQ289` 及离线审计 `AAV985`/`AAW068`/`AAQ280`/`AAQ281`，Android 11，API 30）均已在桌面 GUI、手机管理端与 CLI 全面支持开启、升级与回滚；其他高通老旗舰继续保持 100% 只读锁写，并提供只读体检与 `.agents/skills/qcom-volte/` AI 适配向导。

```bash
python3 cli/volte_ctl.py status                           # 只读检查当前手机与 VoLTE 状态
python3 cli/volte_ctl.py inspect-device                   # 100% 只读机型体检
python3 cli/volte_ctl.py backup-efs                       # 独立备份原始 modemst1/modemst2/fsg 分区至电脑（含 SHA-256）
python3 cli/volte_ctl.py deploy                           # 自动匹配 Passport / Priv 开启 VoLTE（已验证主型号）
python3 cli/volte_ctl.py deploy --experimental-unverified-edition   # 实验性 Passport 代号（oslo 等）自动先备份 EFS 再激活
python3 cli/volte_ctl.py deploy --experimental-priv-baseband        # Priv 离线审计基带（AAV985/AAW068/AAQ280/AAQ281）自动先备份 EFS 再激活
python3 cli/volte_ctl.py deploy --efs-only                # 系统已自带 VoLTE：只开启基带，复用系统内置版
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # 系统已自带 VoLTE：开启基带并切换官方 v2.15
python3 cli/volte_ctl.py upgrade-apk --reboot             # 零基带写入：从 v2.14 等旧版原位升级官方 v2.15 并重启验证
python3 cli/volte_ctl.py restore-rom-ims                  # 零基带写入：卸载官方版并一键切回系统内置版
python3 cli/volte_ctl.py rollback                         # 卸载并按机型执行固定 / 对称基带清理
python3 cli/gui.py                                        # 启动图形界面
```

开启成功后可卸载手机端状态 App **Qcom VoLTE**（`org.octolab.qcom32volte`）并关闭 Root 调试；请保留后台服务 **Qcom VoLTE IMS**（`org.octolab.qcom32ims`）。完整说明见 [安装与回滚](docs/guide/INSTALL_AND_ROLLBACK.md)。

## v2.0.5-r1：紧急根治 `v2.14` 实机 IMS 未注册回归（`QcomVolteIms v2.15`）、全面放开 Passport 各版与 Priv 5 版原厂基带及强制原始 EFS 备份

- **P0 级紧急修复：`QcomVolteIms` 升级至 `2.15-qcom32-volte`（`versionCode=16`）**：
  1. **修复 `RADIO_STATE_ON` 协议常量错配（根治 `v2.0.4-r1` / `v2.14` 在所有实机上永久「IMS 未注册」）**：经反编译真机 `libril-qc-qmi-1.so` 与历史日志实证，Passport（32 位）与 Priv（64 位）高通 RIL 在连接 `rild_ims0` 时下发 `UNSOL_RADIO_STATE_CHANGED (213)` 的无线电开启值为 **`10`**（`RADIO_STATE_ON = 10`），而此前代码误写为 `2`；`v2.14` 新增的「无线电非 ON 暂停轮询」逻辑因此把所有真机永久锁死在 `radio_off_10`。`v2.15` 修正 `RADIO_STATE_ON = 10`、兼容 `2`、并新增 `UNSOL 204 REGISTERED` 兜底放行与 `dumpsys` 无线电状态字段；**所有已安装 `v2.0.4-r1`（`v2.14`）的用户请立即点击「升级 VoLTE 服务 v2.15（不动基带）」或执行 `upgrade-apk --reboot`**。
- **全面开放 Passport 各版本与 Priv 同源 `MPSS.BO.2.6.2.C2` 基带（全端支持 + 写前强制原始 EFS 备份）**：
  2. **Priv 5 份原厂 `NON-HLOS` 镜像离线二进制审计开放**：离线核对 `AAQ289`、`AAV985`、`AAW068`、`AAQ280`、`AAQ281` 确认 `SW_DEFAULT`/`HW_DEFAULT` MCFG 块 100% 逐字节一致且核心 IMS/DCM/OMA-DM 子系统一致；在桌面 GUI、手机端 `QcomVolteManager v2.0.5-r1` 与 CLI 全部放开，**无需降级刷回 `AAQ289`**。
  3. **解锁 Passport 各版一键激活按钮**：桌面 GUI 与手机管理端不再将银色版 `oslo` 及 `wichita`、`keian`、`wseries`、`windermere` 按钮置灰，改为弹出清晰双语风险确认框，输入 `I UNDERSTAND UNVERIFIED BASEBAND WRITE` 后**强制自动拉取带 SHA-256 校验的原始 `modemst1`/`modemst2`/`fsg`（含 `fsc`）分区备份至电脑或手机 `/sdcard/Download/QcomVolte-EFS-Backup-*`**，备份通过后才允许写入基带；同时新增独立 `backup-efs` 命令并将 `adb install -r` 超时从 35 秒提升至 120 秒。
- **外部真机实测与离线测试**：
  4. 外部用户已使用 `v2.0.5-r1`（`QcomVolteIms v2.15`）在 **BlackBerry Passport 银色版（`oslo`）** 与 **BlackBerry Priv（`AAW068`）** 中国电信 `46011` 双机实测确认恢复正常；全部 Passport ARM32 原生二进制与签名证书零变动（支持零 EFS 原位升级），宿主机全栈单测（C **629** + IMS **266** + Manager **203** + CLI **335** + AI Skill **79** + 官网单测全绿）与独立导出 CI 全部通过。

## v2.0.5-r1 下载

每个文件均提供独立的 `.sha256` 校验文件。

| 文件 | R2 镜像 (`qcom-downloads.octoooo.com`) | GitHub Release |
| --- | --- | --- |
| Windows EXE | [下载](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-windows-x64.exe.sha256) |
| Manager APK | [下载](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteManager-2.0.5-r1.apk.sha256) |
| Multi-ABI IMS APK 2.15 | [下载](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/QcomVolteIms-2.15-r1-platform.apk.sha256) |
| 便携包 | [下载](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-portable.zip.sha256) |
| 源码包 | [下载](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip) · [SHA-256](https://qcom-downloads.octoooo.com/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip.sha256) | [下载](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip) · [SHA-256](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/qcom-volte-2.0.5-r1-source.zip.sha256) |
| 全部校验和 | [SHA256SUMS.txt](https://qcom-downloads.octoooo.com/v2.0.5-r1/SHA256SUMS.txt) | [SHA256SUMS.txt](https://github.com/Octo-o-o-o/qcom-volte/releases/download/v2.0.5-r1/SHA256SUMS.txt) |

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
