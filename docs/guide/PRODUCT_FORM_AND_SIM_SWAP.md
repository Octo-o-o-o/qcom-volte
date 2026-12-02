# 交付形态与换卡边界

本源码可见项目（PolyForm Noncommercial 1.0.0 + 商业授权）提供 Windows 桌面工具、Android 管理端、便携 CLI/GUI 和 ROM 集成。四种方式的真实端到端验证仅在一台 Passport SQW100-1 `wolverine`（联通 46001）完成；另有一台 BlackBerry Priv STV100 `venice`（64 位 `MSM8992`，Android 11 / `AAQ289`）完成联通 `46001` 与电信 `46003`/`46011` 主被叫通话、冷重启与飞行模式自恢复实测（移动 `46000` 待实卡复核）。其他设备不能据此推断。

基带 `mode=0` 和 Android `CarrierConfigBootstrapReceiver` 设计用于动态发现与换卡后的配置更新，但不同运营商、SIM、网络和硬件仍需分别验证。Passport 电信 46003/46011 仅验证 LTE 驻留及 IMS 注册，通话未测；EPS-only 防掉线观察 149 秒无掉线。Passport 移动未测：FDD B3/B8 是理论可能，机身无 TDD B38–41。非中国运营商未测；不得承诺通话、回落或移动数据在所有情况下可用。

IMS 短信未实现；紧急呼叫不支持且未获认证。VoWiFi、视频通话与呼叫转移、USSD、UT 等补充业务不支持或未测试。不要使用紧急号码验收，且应保留另一部手机用于紧急呼叫。

本工具常规保存 EFS 检查日志和哈希，不保存可完整恢复的原始备份（`v2.0.5-r1` 新增独立 `backup-efs` 命令并在实验性 Passport 代号与 Priv 离线审计基带写前强制拉取原始 `modemst1`/`modemst2`/`fsg` 分区）；写入前请确认独立机外备份。固定/对称回滚动作不保证恢复每台手机的原值。机型门禁、Android 12 与 ROM 内置 IMS 防冲突说明见 [安装和回滚](INSTALL_AND_ROLLBACK.md)。`v1.2.4-r1` 及更早版本尚无未验证机型默认只读门禁，`v1.2.4-r1`/`v1.2.5-r1` 会误判拦截真机 `.DI.4.0.1` 基带属性，`v2.0.0-r1`–`v2.0.3-r1` 的 Priv ARM64 PIE 二进制缺少 `PT_INTERP`，**`v2.0.4-r1`（`QcomVolteIms v2.14`）存在 P0 `RADIO_STATE_ON` 回归导致实机持续显示 IMS 未注册**；请升级至 **`v2.0.5-r1`（`v2.15`）**。
