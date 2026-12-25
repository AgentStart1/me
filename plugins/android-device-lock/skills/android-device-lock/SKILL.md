---
name: android-device-lock
description: 在共享 Android 真机或模拟器上运行测试、准备测试会话，或检查设备占用与租约归属时使用。适用于不同测试框架。仅在宿主机运行的 JVM 测试不触发。只查看模拟器清单或预览屏幕时也不触发。
---

# Android 设备锁

对共享真机或模拟器执行 UI、instrumentation、端到端和 adb 驱动测试前，先确定需要访问的设备。只在宿主机运行的 JVM 测试无需租约。

## 独立于项目执行

在项目外管理设备访问。从目标项目原工作目录执行现有测试命令，保留正常的 adb、Gradle、Android 插件和测试框架依赖。

- 从本文件 `<plugin-root>/skills/android-device-lock/SKILL.md` 定位已安装插件根目录，用绝对路径调用随包工具。不要假定项目含有 `plugins/` 目录。
- 不将锁辅助工具复制、内置、生成或重新实现在目标项目中。不要仅为使用插件就添加锁依赖、测试包装器、构建修改、CI 配置或项目文档。项目集成需要用户另行明确要求。
- 归属令牌文件和临时编排放在项目外的系统临时目录。`project_dir` 和 `test_name` 只标识租约归属，不配置项目，也不选择独立的锁。
- 使用同一 adb 设备的所有项目，必须使用相同的设备端锁路径。使用随包默认路径。已有非默认路径必须由所有参与者和状态收集器共同使用，不能每个项目各选一条。
- 找不到已安装辅助工具时，报告插件资源不可用，不向项目复制或自行替代实现。

## 选择操作方式

- 只查设备占用或归属时，直接[读取租约状态](#只读租约状态)，不要获取、续租或释放租约。
- 仅查看模拟器清单或预览屏幕时，不进入设备测试流程，不操作租约。设备测试期间的日志收集和故障截图仍须在有效租约内完成。
- 准备或启动设备测试会话、安装或运行应用、修改设备状态之前，先获取该设备的锁。逐台加锁，明确指定 `--serial`，确保测试命令只访问已锁定的设备。
- 一个命令可覆盖全部操作且运行时间有上界时用 `run`。它不自动续租，`--max-timeout-seconds` 必须长于命令和清理所需的最长时间。
- 操作跨多个命令或需要续租时，按[手动锁生命周期](references/manual-lock-lifecycle.md)在项目外管理。获取失败不执行设备工作，无法确认续租或归属时，在到期前停止设备工作。

## 获取与维护设备租约

- 锁保存在设备上。所有参与者使用相同版本和路径的工具，默认锁路径为 `/data/local/tmp/android-device-test.lock.d`。已有自定义路径须位于 `/data/local/tmp` 下，不能含父目录跳转。
- 工具先确认 adb 可访问设备，再用设备端原子租约目录和 `<lock-path>.guard` 串行化修改。遇到有效租约时轮询等待，只有确认过期才在 guard 内接管。元数据通过重命名发布。续租、释放必须在同一 guard 内核对归属令牌，禁止先检查令牌再无保护地删除。
- 锁元数据至少包含 `project_dir`、`test_name`、`requested_at_utc`、`acquired_at_utc`、`max_timeout_seconds`、`expires_at_epoch`、`host`、`pid` 和 `owner_token`。
- 元数据缺失、损坏或类型错误时，归属未知。不能通过文本匹配提取令牌或到期时间，也不能根据目录 mtime 推断过期。保留中断的 guard，恢复前确认修改操作均已停止。

## 执行设备测试

在目标项目目录运行。将 `DEVICE_LOCK_PLUGIN_ROOT` 设为本次会话解析出的插件绝对路径，`ANDROID_SERIAL` 指向目标设备，`--test-name` 标明具体套件或任务。示例假设测试只使用所选设备，且能在 1800 秒内完成并清理。

```bash
"${DEVICE_LOCK_PLUGIN_ROOT:?}/scripts/adb-device-lock.sh" run \
  --serial "${ANDROID_SERIAL:?}" \
  --project-dir "$PWD" \
  --test-name "android-device-suite" \
  --max-timeout-seconds 1800 \
  --wait-timeout-seconds 3600 \
  -- ./gradlew connectedAndroidTest
```

## 取消、清理与恢复

- 在 `finally` 或退出 trap 中进入清理流程。先停止自有设备工作，再凭匹配的令牌释放。无法确认进程树已停止时，保留租约和令牌供恢复。令牌不匹配时不得删除其他任务的锁。
- `run` 即使命令根进程先退出也会停止剩余后代。Windows 使用 Job Object。Unix 设备 worker 必须留在自有进程组，不得 daemonize 或创建脱离会话。
- Windows 使用 Ctrl+C 或原生 Ctrl+Break 平滑取消。原生等待期间可处理信号。Git Bash 的 `kill -TERM` 会强制终止原生 Python，无法执行清理，恢复前检查令牌、残留进程和设备 guard。
- 远程租约删除失败时，`release` 返回非零状态并保留归属令牌供恢复。命令成功但清理失败时，`run` 也返回非零；已有命令失败或信号退出状态保持不变。核对设备连接与归属后，使用保留的令牌重试释放。

## 只读租约状态

查看设备占用、当前归属、任务或到期时间时，调用 `android_device_lock_status`，从全局侧栏或对话旁打开 **Device Leases**。观察无需获取或释放锁。MCP Apps 不可用时，用 Python 3 运行 `scripts/lock_status.py`，概述 JSON 快照。

工具结果和 UI 不得泄露归属令牌。过期元数据表示陈旧租约仍在，不代表面板已经释放设备。离线设备和不可读元数据必须保持未知或不可用。工具没有持久等待队列，不得编造等待任务。自定义锁路径时，`ANDROID_DEVICE_LOCK_PATH` 应与 `--lock-path` 相同。

## 工具与运行环境

- `scripts/adb-device-lock.py` 是 Python 3.10+ 控制器，Windows 和 Unix 均可直接调用。兼容入口 `scripts/adb-device-lock.sh` 依次尝试 `python3` 和 `python`，也可用 `ANDROID_DEVICE_LOCK_PYTHON` 显式选择。两者均支持 `run`、`acquire`、`renew` 和 `release`，参数相同。
- Git Bash 启动器保留设备端 Android 路径，Python 控制器使用原生临时文件路径上传元数据。Windows 上带 shebang 的命令由 Git Bash 按原参数执行，声明的解释器须在其环境中可用。
- 租约元数据由 `scripts/lock-metadata.py` 使用 JSON 编码的占位值，从随包 `scripts/lock.json.template` 渲染。这两项资源必须与已安装辅助工具一同保留；字段提取和渲染保持严格 JSON 验证。
