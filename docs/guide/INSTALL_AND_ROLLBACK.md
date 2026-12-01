# 安装、检查与回滚

已真机实测的两款双架构机型：
- **BlackBerry Passport（`wolverine` / SQW100-1，32 位 `MSM8974`）**：一台真机在社区 LineageOS 18.1 `wseries`（Android 11，联通 `46001`）完成主被叫、双向 AMR-WB、来显、通话中 LTE 数据、拔线重启及四种交付方式验收；同一台真机在社区 LineageOS 19.1（Android 12，API 32，`Permissive`，内置 `com.passport.volte` v2.10）上完成联通 `46001` 双向通话与免 Root 状态实测（无内置 IMS 的纯净 Android 12 独立部署/回滚与 `SELinux=Enforcing` Android 12 尚未实机验证）。
- **BlackBerry Priv（`venice` / STV100，64 位 `MSM8992`，`v2.0.0-r1` 新增）**：一台真机在 LineageOS 18.1（Android 11，`AAQ289` `MPSS.BO.2.6`）完成 Multi-ABI Fat APK 冷重启注册、5.1 秒飞行模式自恢复及**中国联通 `46001` 与中国电信 `46003`/`46011` 主被叫通话实测**；中国移动 `46000` IMS 配置已就绪，待实卡复核。

> ⚠️ 紧急呼叫不支持、未认证；请保留另一部手机。在 2G/3G 关闭的 LTE-only 网络上，本机可能无法拨通 110/112/119/120/911。
>
> **先独立备份本机基带 EFS 并存到手机之外。** 工具自动保存的只是检查日志和哈希，不是可完整回灌的原始备份。写入有风险，使用者自行承担；固定/对称回滚不保证恢复任意设备的每字节原值。
>
> `v1.2.4-r1` 及更早版本不含本次机型门禁，仍允许未经验证的版本一键写入；`v1.2.4-r1` 与 `v1.2.5-r1` 还会误判拦截 `wolverine` 真机运行时基带串 `.DI.4.0.1-00158-M8974AAAAANAZM-1`；`v2.0.0-r1`–`v2.0.3-r1` 的 Priv ARM64 PIE 二进制缺少 `PT_INTERP`。请升级至 `v2.0.4-r1`（Passport ARM32 二进制零变动；Priv ARM64 C 与 IMS `v2.14` 硬化已通过离线 ELF/单测核验，待真机复核），勿用旧版在未验证机型上写入。

Passport 电信 `46003`/`46011` 验证 LTE 与 IMS（另有一台 `46011` 免提双向通话、听筒无声仍在排查；EPS-only 防掉线观察 149 秒无掉线）；Passport 移动未测（机身无 TDD B38–41）。IMS 短信未实现；VoWiFi、视频、紧急呼叫、补充业务及非中国运营商不支持或未测试。

## 机型门禁与系统内置 VoLTE 友好模式

`wolverine`（Passport 32 位，Android 11 / 12，API 30–32）与 `venice`（Priv 64 位，Android 11，API 30）支持一键开启、平滑升级与回滚。
- **Android 12 系统内置 VoLTE（改名版或原生官方版）**：工具自动识别 `com.passport.volte` 以及系统分区原生集成的 `org.octolab.qcom32ims`。若已正常通话直接提示无需重复操作；否则提供安全选项：`deploy --efs-only`（只开启基带，复用系统内置，兼容 `release-keys`）、`deploy --replace-rom-bundled-ims` / 零 EFS `upgrade-apk --replace-rom-bundled-ims --reboot`（暂停内置并切换官方 `org.octolab.qcom32ims` v2.14，需 `test-keys`），以及零 EFS 一键切回 `restore-rom-ims`（卸载官方版并恢复系统内置版，保留已开启的基带）。
- **Passport 未验证版本**：`oslo`、`wichita`、`keian`、`wseries`、`windermere` 默认只读，桌面 GUI 和 Android 管理端不提供开启；CLI 实验写入须双重显式确认；回滚保持可用。
- **基带预检**：Passport 拦截遗留 `imsqmidaemon` 并要求 `DI.4.0.1` + `AAAAANAZM` 与固件 `build_id:AAB982`；Priv 要求 `MPSS.BO.2.6` / `M8994FAAAANAZM` 与固件 `build_id:AAQ289`（全链路绝不发送 `QMI_IMSS 0x0053`，保持 `qp_ims_config[3]=00`）。

## 基本操作

确认独立备份与恢复路径、SIM 和 LTE 状态、空闲通话状态及供电后，在 Android 11 / 12 开启 USB 调试和 Root 调试：

```bash
python3 cli/volte_ctl.py self-test
python3 cli/volte_ctl.py status
python3 cli/volte_ctl.py inspect-device
python3 cli/volte_ctl.py deploy                           # 自动选择 Passport ARM32 或 Priv ARM64
python3 cli/volte_ctl.py deploy --efs-only                # 系统已自带 VoLTE：只开启基带
python3 cli/volte_ctl.py deploy --replace-rom-bundled-ims # 系统已自带 VoLTE：开启基带并切换官方 v2.14
python3 cli/volte_ctl.py upgrade-apk --reboot             # 零基带写入：原位升级至官方 v2.14 并重启验证
python3 cli/volte_ctl.py restore-rom-ims                  # 零基带写入：切回系统内置 VoLTE
python3 cli/volte_ctl.py install-manager
```

GUI 用 `python3 cli/gui.py`；Windows 发行 EXE 双击打开 GUI。CLI 发行版的回滚形式是 `<EXE> --cli rollback`。注册成功只说明检测到 IMS 状态，须由用户自行验证普通主被叫、双向声音和 LTE 数据；不要用紧急号码测试。

## 激活成功后可以卸载什么

| 组件 | 保留 VoLTE 时的处理 |
| --- | --- |
| 手机端状态 App `QcomVolteManager-2.0.4-r1.apk`（`org.octolab.qcom32volte`，应用名 **Qcom VoLTE**） | 可在 Android 设置的应用列表中卸载。需要查看状态或用手机管理时可以重装。 |
| Windows EXE、便携工具、手机上的安装包文件 | 可删除。电脑可以断开，USB 调试和 Root 调试可以关闭。 |
| 双架构 IMS 服务 `QcomVolteIms-2.14-r1-platform.apk`（`org.octolab.qcom32ims`，应用名 **Qcom VoLTE IMS**） | 保留并保持启用。Android 拨号器通过它与基带交换 VoLTE 注册和来去电状态。ROM 集成时同样保留内置的 IMS 服务和配套探针。 |

如果只想卸载伴侣，请用系统的应用卸载入口。工具内的「回滚」会执行基带清理并移除 VoLTE 配置。

## Passport Silver Edition（`oslo`）的已实测 ROM 准备流程

一台银色版在联通 46001、AAB982、`18.1-20251205-UNOFFICIAL-wseries` 上完成了 Android IMS 和基带 LTE 语音注册，用户确认主叫、被叫正常。该结果适用于这台真机及其测试配置，实验机型门禁仍适用。

先从 Android 开机状态检查这两个 ROM 配置。命令识别 `ORIGINAL` 与 `PREPARED`，其他配置哈希会拒绝处理。独立备份本机 EFS，确认现有 Recovery 能读取四个基带分区并接收备份。

```bash
python3 cli/volte_ctl.py --serial <adb-serial> prepare-oslo-rom
python3 cli/volte_ctl.py --serial <adb-serial> prepare-oslo-rom --apply
python3 cli/volte_ctl.py --serial <adb-serial> deploy --experimental-unverified-edition
```

`--apply` 使用现有的 root ADB Recovery 自动备份两份 init 文件，移除四个旧 IMS 服务及其触发段，再检查启动后的 LTE、RIL IMS socket 和冲突状态。已经准备好的设备会直接返回。恢复原 ROM 配置前应先用本机 EFS 备份恢复激活前状态，并卸载项目 IMS 应用。随后可从 Android 或已进入的 Recovery 执行 `prepare-oslo-rom --restore <rom-backup-directory>`，并指定同一个序列号。

## 无信号与硬件故障

Windows 体检与 `inspect-device` 会把「SIM 已加载、飞行模式关闭、语音和数据均无服务、运行时基带版本为空」分流到基带启动诊断。先核对本机基带来源及运行模式。工厂测试模式是已实测的一个原因，需要单独诊断和同机可恢复备份；工具不会更改该模式。

如果普通本地音频和 VoLTE 都只有免提有声，按听筒输出链路排查。触控控制器的幽灵触点需要单独作输入诊断。标准安装程序没有触屏过滤器、听筒配置写入或工厂模式修复。

## 固定 / 对称基带回滚

```bash
python3 cli/volte_ctl.py rollback
```

GUI 点击「卸载并清理基带设置」，Android 管理端也提供回滚。Passport 的 `--rollback-all` 将指定项目写成 `00`、删除指定 EFS 项并同步；Priv 先执行 `venice_qmi_ctl_arm64 --delete-ims-profile` 清理 IMS WDS 配置槽，再运行 `venice_efs_provision_arm64 --rollback-venice-volte` 清理基带 EFS 并由 `EFS_SYNC` 统一落盘（不覆写用户普通上网配置），随后清理应用／配置并重启。回滚不是从检查日志恢复原始字节，也不保证任意设备的出厂状态，请提前核对独立备份及实际恢复工具。

源码可见（PolyForm Noncommercial 1.0.0 + 商业授权）；详见 [许可](../../LICENSE) 和 [商业授权](../../COMMERCIAL-LICENSE.md)。
