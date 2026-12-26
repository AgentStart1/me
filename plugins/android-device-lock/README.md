# Android 设备锁

对同一台 Android 真机或模拟器的设备测试和准备工作实行跨项目互斥。支持不同的测试框架。仅在宿主机运行的 JVM 测试无需租约。只读面板显示 adb 设备的占用情况和租约归属，不读取 AVD 配置清单，也不提供屏幕预览。

## 独立于项目使用

agent 通过绝对路径调用已安装插件的锁工具，从项目目录执行原有测试命令，再释放租约。无需向项目添加插件脚本、锁依赖、测试包装器、CI 修改或配置。正常 Android、Gradle 和测试框架依赖不受影响。项目集成属于需要明确提出的独立任务。

## 运行设备测试

宿主机需要 Python 3.10+ 和可访问目标设备的 adb。使用安装目录中 `scripts/adb-device-lock.py` 或 Bash 入口 `scripts/adb-device-lock.sh` 的绝对路径。所有参与者必须使用相同版本的工具和同一设备端锁路径，项目名和测试名只标识归属。

- 有明确时间上界的单条命令用 [`run`](skills/android-device-lock/SKILL.md#执行设备测试)，固定租约须覆盖执行与清理。
- 多步操作或需要续租时，使用[手动锁生命周期](skills/android-device-lock/references/manual-lock-lifecycle.md)。令牌文件保存在项目外。
- 中断后按[取消、清理与恢复](skills/android-device-lock/SKILL.md#取消清理与恢复)检查归属和残留进程。无法确认工作已停止时保留租约，不能仅凭目录存在时长删除锁。

## Device Leases 状态面板

在支持 MCP Apps 的宿主应用全局侧栏或对话标签页打开 **Device Leases**，或调用 `android_device_lock_status`。只读面板显示各 ADB 设备的连接、租约状态、任务、项目目录名、归属宿主机和 PID，以及剩余租约时长。可按设备、序列号、任务或归属过滤，手动刷新，或在可见时启用每十秒自动刷新。

面板根据到期时间展示观测结果，未校验全部租约字段。确认归属、接管和释放仍须由租约控制器校验。

- **Free** 表示观察时设备可访问，且不存在锁目录。
- **Held** 表示记录中的到期时间尚未到达。
- **Expired** 表示已到记录中的到期时间，锁目录仍存在。面板不会删除它。
- **Unknown/unavailable** 表示无法读取元数据、解析到期时间、访问路径或查询设备。应视为归属未知，不能视为空闲。

倒计时根据服务端报告的剩余时长及面板经过时间计算。归零时请求刷新状态，绝不自动释放设备。现有工具不持久保存等待队列，面板也不编造队列。到期判断采用观察宿主机的时钟，与工具时间戳基准一致。

收集器只输出允许展示的字段，省略 `owner_token`、原始元数据和完整项目路径。观察面板不会获取、续租、释放或清理租约，也不会启动设备测试会话。

## 本地 MCP 运行时

安装 [uv](https://docs.astral.sh/uv/)，并让 ADB 在本地 stdio MCP 服务所在环境可用。兼容清单注册 `.mcp.json`：

```bash
uv run --script scripts/status-server.py
# JSON 备用方式：
python3 scripts/lock_status.py
```

ADB 查找依次考虑 `ANDROID_ADB_COMMAND`、PATH、`ANDROID_HOME`、`ANDROID_SDK_ROOT` 和 `~/android-sdk`。ADB 常用服务环境变量仍然可用；查询可能启动本地 ADB 服务。所有设备读取都显式指定序列号。

从旧版迁移时，用 `android-device-lock` 替换旧安装。切换默认路径前先结束已有测试。默认观察路径为 `/data/local/tmp/android-device-test.lock.d`。所有运行器和收集器须使用同一路径，自定义 `--lock-path` 时将 `ANDROID_DEVICE_LOCK_PATH` 设为同一绝对 Android 路径。传参时保留空格和特殊字符，不将路径当作代码执行。

面板要求宿主应用支持 MCP Apps 和 OpenAI 侧栏或对话入口，服务仅在本地运行。

## 安装与开发

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。

开发时参阅[设备租约控制器与离线测试](https://github.com/storytellerF/me/blob/main/docs/testing.md#设备租约控制器)和[共享状态面板](https://github.com/storytellerF/me/blob/main/scripts/android-status/README.md)。
