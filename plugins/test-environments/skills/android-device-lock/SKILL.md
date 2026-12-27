---
name: android-device-lock
description: 在共享 Android 真机或模拟器上准备测试会话、安装或运行应用、执行测试、修改设备状态，检查设备占用与租约归属，或更新 Android 设备锁工具时使用。仅运行宿主机 JVM 测试、查看模拟器清单或预览屏幕时不触发。
---

# Android 设备锁

## 独立于项目执行

从本文件 `<plugin-root>/skills/android-device-lock/SKILL.md` 定位已安装插件内的 `android-device-lock/` 目录，用绝对路径调用[工具入口](references/lock-lifecycle.md#工具与运行环境)。

从目标项目原工作目录执行现有测试，保留项目的 adb、Gradle、Android 插件和测试框架依赖。令牌和临时编排放在项目外的系统临时目录。未经明确授权，不在项目中复制或实现锁工具，也不为加锁修改依赖、构建、CI、测试入口或项目文档。

## 获取和更新工具

将 `DEVICE_LOCK_PLUGIN_ROOT` 设为插件内 `android-device-lock/` 目录的绝对路径。入口需要 Node.js 22.18+，首次使用时下载并校验上游 Rust 工具，之后复用本机缓存。用户要求更新时，在租约和设备工作结束后按[更新与验证](references/lock-lifecycle.md#更新与验证)选择版本。仅更新工具时无需操作设备或安装 SDK。

## 判断是否需要租约

- 只查设备占用或归属时，[读取租约状态](#只读租约状态)，不修改租约。仅查看模拟器清单或预览屏幕无需加锁。
- 准备测试会话、安装或运行应用、修改设备状态前，逐台获取租约。确保测试只访问已锁定的设备。测试期间的日志收集和故障截图也须在有效租期内完成。

## 获取、执行与续租

1. 同一设备的调用方和状态收集器须使用相同的设备端锁路径和兼容的租约格式。为每次租约选用尚不存在的私有令牌文件路径，私下记录设备序列号、锁路径和令牌文件绝对路径。各次调用使用[同一组参数](references/lock-lifecycle.md#参数与锁路径)。
2. 在目标项目目录执行 `acquire`，用 `--test-name` 标明任务。等待命令成功退出后才能操作设备。获取失败时停止，保留恢复证据。
3. 调用方管理测试进程。若任务可能超过租期，按[剩余租期](references/lock-lifecycle.md#租期与续租)提前 `renew`。续租失败或归属不明时，不启动新工作，立即着手停止已有设备工作。若续租可能已生效，按原到期时间和本次请求的预计到期时间中较早者安排停止。

## 清理与恢复

- 按[退出清理示例](references/lock-lifecycle.md#获取和退出清理)处理所有退出路径。确认自有设备工作和续租器均已停止后才执行 `release`。无法确认时保留租约和令牌。清理失败单独报告，保留已有的失败或取消状态，否则返回非零。
- 三个命令默认执行[设备端同步](references/lock-lifecycle.md#设备端同步)。仅在明确接受持久化风险时对单次调用使用 `--no-sync`。
- [关机或停止模拟器](references/lock-lifecycle.md#释放与关机)前，须等待 `release` 成功退出，并确认自己有权独立控制实例启停且不会影响其他调用方。
- 中断、超时或清理失败时，按[只读排查与恢复](references/lock-lifecycle.md#只读排查与恢复)核对现场。不得擅自删除 guard 或其他任务的租约，不输出令牌或原始元数据。

## 只读租约状态

调用 `android_device_lock_status` 或从全局侧栏打开 **Device Leases**。MCP Apps 不可用时，运行 `node "$DEVICE_LOCK_PLUGIN_ROOT/../android-tools.mjs" android-device-lock status`，概述 JSON 快照。[面板和快照](references/device-leases.md)仅供观察，不能据此确认归属、接管或释放租约。
