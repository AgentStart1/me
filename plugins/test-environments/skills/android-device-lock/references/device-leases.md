# Device Leases 状态面板

在支持 MCP Apps 的宿主应用全局侧栏打开 **Device Leases**，或调用 `android_device_lock_status`。只读面板显示各 ADB 设备的连接、租约状态、任务、项目目录名、归属宿主机、获取租约时的控制器 PID 和剩余租期。获取命令结束后租约仍可有效，不能用该 PID 判断测试是否仍在运行。面板不提供等待队列。可按设备、序列号、任务或归属过滤，手动刷新，或在可见时启用每十秒自动刷新。

面板根据到期时间展示观测结果，未校验全部租约字段。确认归属、接管和释放仍须由租约控制器校验。

- **Free** 表示观察时设备可访问，且不存在锁目录。面板不检查同名 `.guard`，获取超时时仍需[只读排查](lock-lifecycle.md#只读排查与恢复)。
- **Held** 表示记录中的到期时间尚未到达。
- **Expired** 表示已到记录中的到期时间，锁目录仍存在。面板不会删除它。
- **Unknown/unavailable** 表示无法读取元数据、解析到期时间、访问路径或查询设备。应视为归属未知，不能视为空闲。

倒计时根据服务端报告的剩余时长及面板经过时间计算。归零时请求刷新状态，不会自动释放设备。到期判断采用观察宿主机的时钟，与工具时间戳基准一致。

收集器只输出允许展示的字段，省略 `owner_token`、原始元数据和完整项目路径。观察面板不会获取、续租、释放或清理租约，也不会启动设备测试会话。

## 本地运行环境

在支持 MCP Apps 和 OpenAI 全局侧栏的宿主应用中，`.mcp.json` 注册本地 stdio 服务。安装 Node.js 22.18+ 并让 adb 在该服务的环境中可用。排查时从插件内的 `android-device-lock/` 目录按需选择一条命令。

```bash
node ../android-tools.mjs android-device-lock serve
# 直接读取 JSON 快照
node ../android-tools.mjs android-device-lock status
```

ADB 查找依次考虑 `ANDROID_ADB_COMMAND`、PATH、`ANDROID_HOME`、`ANDROID_SDK_ROOT` 和 `~/android-sdk`。ADB 常用服务环境变量仍然可用。查询可能启动本地 ADB 服务。所有设备读取都显式指定序列号。
