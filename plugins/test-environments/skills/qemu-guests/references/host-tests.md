# 宿主机驱动的测试

## 统一测试环境入口

`bash "${QEMU_PLUGIN_ROOT:?}/scripts/run-test-env.sh" --config /path/to/test-env.json -- <host command>` 组合 Docker、Testcontainers 配置与透明客户机 Appium 传输。旧 `run-testcontainers.sh` 保留为轻量兼容入口；`--profile <alpine.profile>` 保留原纯 Docker 行为、操作租约、CLI 代理、Ryuk、指标和命令退出码。

测试环境 JSON 与虚拟机安装 JSON 分开。使用 `version: 1`，通过 `docker` 和 `appium` 选择服务。`environment` 中的值必须是字符串。配置示例见 `profiles/test-env-windows.json`。

- 相对路径的基准由字段决定。`workspace`（默认 `.`）和 `requirements` 相对于配置文件所在目录解析。`docker.profile`、`appium.guest` 和 `appium.cleanup_roots` 相对于工作区解析。清理目录必须严格位于工作区内。路径支持 `${VARIABLE}` 展开，变量未设置时在测试前失败。
- 省略整个 `docker` 对象时才读取 `TEST_ENV_DOCKER_PROFILE`。两者都未提供时保持 Docker 现状。显式声明 `docker` 时必须提供 `profile`，空对象无效。
- 仅在已声明 `appium` 且省略 `guest` 时，才用 `TEST_ENV_GUEST_PROFILE` 补全连接配置。`launch` 和 `cleanup_roots` 仍须显式提供。

不在插件内写项目专用代码。项目文档应描述端点要求和普通测试命令，不写 AI 插件安装路径或提供方专用设置。

Windows 传输通过 SSH stdin 发送带 UTF-8/base64 帧的 PowerShell 脚本，使完整套件的远程命令参数保持有界。PowerShell 和原生命令失败保留退出状态。转发通道使用不启动远程 Shell 的 SSH，避免重复测试残留空闲客户机进程。新会话返回客户端前若输出收集失败，代理删除自有会话；清理不确定时保留客户机租约。

透明 Appium 适配器通过带引号 Java 参数文件支持 Windows 宿主到 Windows 客户机，以及 Windows、Linux 宿主到 Linux 客户机的 JVM 启动。编译完成后，在会话创建时传输更新的宿主构建 classpath 和 Java agent 产物。Windows 还暂存宿主 Java 运行时。Linux 使用已准备目标 JDK 和操作者运行时清单中显式预构建的原生 classpath 补充项，绝不把 Windows JDK 复制到 Linux。配置中的具名 JVM 属性声明私有输入、输出文件、必要目录、额外构建 `artifacts`（如诊断 agent JAR）和 HTTP、WebSocket 服务 URL。代理镜像这些文件，为回环服务创建已认证反向转发，并返回原 WebDriver 响应。会话创建返回前收集 PID 和输出文件；请求 page source 和会话关闭时也收集日志。私有客户机状态跨应用重启保留，只在宿主命令结束时于明确声明的逐用例清理根目录中移除。绝不运行客户机编译器，也不在传输失败时改用本地桌面。

运行器向宿主测试提供 `APPIUM_DESKTOP_SERVER_URL`。原生诊断位于 Appium 服务侧，经 Appium 返回结果；不在宿主机附加客户机 PID。客户端特定 Java 属性名只放在其项目配置。已有 Appium 窗口兼容扩展仍是项目前提。未实现对应适配器的其他宿主、客户机组合和启动格式明确失败。仅运行包装器不启动或创建虚拟机。

已准备或自定义 Linux 环境可将 `TEST_ENV_LINUX_RUNTIME` 指向私有 JSON，含绝对 POSIX `root`（专用产物镜像目录）、`java`（已有客户机 Java）、`classpath`（宿主预构建 Linux 原生及运行时 JAR 路径），以及可选 `appium_port`（默认 4723）。例如：

```json
{
  "root": "/home/tester/.local/share/test-environments/runtime",
  "java": "/usr/lib/jvm/java-21-openjdk-amd64/bin/java",
  "classpath": ["/operator/prebuilt/linux-native-runtime.jar"],
  "appium_port": 4727
}
```

按[桌面初始化](initialization.md)准备隔离图形 Appium 会话。已有准备或自定义运行时，操作者在调用统一入口前提供所需 Linux 驱动、D-Bus、AT-SPI 和已解锁测试密钥环。中继将宿主路径及 JVM classpath 分隔符映射到专用 POSIX 镜像，转发声明的宿主服务，将输出收回原宿主路径。Windows 和 Linux 测试环境 JSON 使用同一 `java-argfile` schema，由客户机配置选择传输。项目只声明正常平台、产物和服务要求，不向使用插件的项目添加操作者清单路径或环境提供方指引。

透明 `java-argfile` 传输不支持 macOS。遇到不支持的启动适配器时停止并说明限制，不猜测启动参数。

## 取消与清理

配置式本地、纯 Docker 和客户机 Appium 运行遵循同一清理、取消行为。信号记录第一次取消请求，执行在显式检查点响应，不在任意指令中被打断。命令和 SSH 等待短间隔检查请求，启动 HTTP 就绪仍受 10 秒超时限制。清理开始后，后续信号不能中断清理或替换结果。已接受取消即使清理失败也保留信号退出码；干净执行保留宿主命令退出码，普通清理失败返回 1。不为发布结果重启命令或清理。即使 HTTP 将异常转换为错误响应，或后续重试成功，worker 清理失败仍保留。

主线程确认资源 worker 完成并收集报告后，才决定是否释放测试租约。CLI 只报告固定清理类别和数量，不含异常文本、参数、路径或凭据。客户机清理不确定时保留桌面测试租约并输出手动恢复提示；本地和纯 Docker 不获取客户机桌面租约。完全确认清理后释放租约，不输出清理警告。

## Appium 创建结果不确定

会话创建响应丢失、损坏或缺少有效会话 ID 时，中继阻止继续创建，并将客户机测试租约保留为 `cleanup-uncertain`。应用可能仍在运行，因此保留私有测试输入。环境管理者在每个资源清理失败边界持久记录保留要求，再清理其他资源。后续传输或临时目录错误不能释放该租约或掩盖保留状态。普通测试失败在全部自有资源成功关闭后仍释放租约。

SSH 传输即使某个停止失败，也尝试停止每条自有隧道，随后聚合报告并保留租约。清理失败时，取消仍是最终结果：环境管理者清理所有注册资源，重新抛出原取消，并附收集的清理错误。完全确认清理的取消正常释放租约。teardown 期间，将已处理取消信号推迟至全部清理结果和租约决定已提交；重复信号不能打断失败记录或锁保留，确认干净的 teardown 仍先释放租约再传播取消。关闭后的中继在迟到请求启动新工作前拒绝它们。创建请求在途时被中断也适用。

不要自动删除租约后重试：检查该客户机 Appium 会话、进程和私有测试诊断，确认相关应用、会话已停止，再按[指定租约恢复](test-execution.md#指定租约恢复)处理该次运行。绝不批量删除无关 Appium 会话。已确认协议拒绝及远程请求前失败可普通清理。默认回归套件不启动 QEMU；原生多虚拟机冒烟要求显式 `QEMU_TEST_ACCEL` 启用，并另行运行。
