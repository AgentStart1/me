# 状态与屏幕

查看虚拟机状态、服务健康或容器时，调用 `qemu_docker_status`，在支持 MCP Apps 的宿主应用中打开 **VM & Containers**。面板只在 `openai/ui` 注册全局侧栏入口，状态工具无需参数。刷新在面板内完成。

面板显示：

- VM 名、已核实 QEMU 进程状态和 PID、磁盘是否存在、环境准备标记、可读时的实际进程加速器，以及 profile 配置的 CPU／内存限制。
- QEMU 宿主系统、已核实 QEMU 进程和 Alpine guest 的实时 CPU 与内存。宿主／QEMU CPU 按所有宿主逻辑 CPU 计算，guest 按所有 guest CPU 计算。QEMU 内存为相对宿主 RAM 的 resident memory。外层 Linux 容器内，宿主系统指标来自内核系统视图，而非外层容器 cgroup 配额。
- 本地 SSH banner 可达性和 Docker API ping/version，不测试 SSH 认证或 guest DNS。
- 所有运行和停止的 Docker 容器、镜像、状态（含 Docker health 文本）和发布端口，支持名称和镜像筛选。运行容器含 CPU、内存指标；CPU 每核 100%，可超过 100%。内存尽可能扣除 inactive file cache，并相对 Docker 报告的 limit 显示。
- 观察时间、探测失败，以及本地服务响应但没有已核实 QEMU 进程时的警告。

使用 **Refresh** 获取新快照。可选自动刷新在面板可见期间每十秒运行。刷新失败保留上次快照并标为过时。无法获取容器列表与成功查得空列表明确区分。

工作客户机默认在 `~/.qemu-guests/registry` 注册状态元数据，`QEMU_GUESTS_REGISTRY_DIR` 可指定注册目录。停止的虚拟机仍保留。面板只读取按路径排序的前 64 个 JSON 文件，跳过不可读、JSON 解析失败、ID 与文件名不符或状态目录路径不是绝对路径的记录。空列表不能证明没有注册工作机，也不能作为新建或清理资源的依据。

面板区分启动中、就绪、暂停（`paused`）、停止中、已停止、未知、需要恢复和运行时状态不确定（`runtime-uncertain`）。孤儿进程不报告就绪。遇到 `runtime-uncertain` 时保留实例和租约，按[运行包与修复](test-execution.md#运行包与修复)核查，不自动关机或重试安装。

首次打开面板或状态快照显示当前工作机不再可预览时，面板自动选择第一台可预览的工作机并立即请求首帧。可用 **View screen** 切换客户机，面板可见时约每两秒刷新。捕获失败保留上一帧并明确显示错误，普通状态快照不含截图。运行时捕获文件临时使用，每次请求后删除。屏幕工具只接受已注册客户机 ID，并验证进程身份和回环 QMP 监听器归属。

屏幕只供观察。`qemu_guest_screen` 仅供面板使用，手动交互需要独立控制台。图形和 QMP 支持须在准备客户机时配置，不因状态请求调整。

## 解释快照

不根据 ready 标记编造运行状态。未知探测、不可用清单和陈旧 PID 文件应如实报告。SSH 健康只表示收到 banner，不代表认证成功。资源数量和加速器策略是配置值，不是实测利用率。单独的加速器字段在可用时从运行进程读取。

顶层 `resources` 和各运行容器的 `resources` 是刷新时的快照，独立于测试包装器的指标报告。Alpine 采样仅通过回环 SSH、已有密钥和固定只读 `/proc` 命令完成。MCP 运行时包含 psutil，普通 Python 环境需具备该依赖才能采集宿主机和进程数据。每次最多采样 32 个运行容器，使用 8 个 worker。

容器采样失败不隐藏容器列表，超出采样上限的容器资源显示为不可用。权限不足或缺少 CPU 基线时，不把缺失值当作零。

## 本地 MCP 运行时

在 Linux/Windows 宿主，或运行 VM 的 Linux 容器中安装 [uv](https://docs.astral.sh/uv/)。兼容清单注册 `.mcp.json`，宿主启动带固定依赖的 Python stdio server。它必须与 QEMU 在同一进程和网络命名空间，因为探测只访问 `127.0.0.1`，忽略 HTTP 代理设置。打开面板不启停 VM、不准备磁盘、不安装工具、不修改状态文件或容器。没有 settings extension。

Alpine 默认使用 `profiles/dev.profile` 和 `~/.qemu-alpine-docker`。工作客户机的注册目录与 Alpine 存储分开。自定义已有 VM 时，将 `QEMU_STATUS_PROFILE` 指向其 profile，必要时使用现有 `QEMU_ALPINE_BASE_DIR` 覆盖。路径使用 Python runtime 的原生绝对路径；Windows 通过 `cygpath` 转换 Git Bash/MSYS 路径。Profile 按数据解析，不作为 shell 执行。存在其他活动 VM 锁时，给出 profile 选择警告。

```bash
uv run --script "${QEMU_PLUGIN_ROOT:?}/scripts/status-server.py"
# 无面板时单独运行以下命令取得 JSON 快照
python "${QEMU_PLUGIN_ROOT:?}/scripts/status.py"
```

面板使用官方 MCP Apps JavaScript SDK。HTML 内含完整打包脚本，无外部 UI 依赖，也不从浏览器直接调用 Docker。原生渲染依赖宿主支持。此包是本地 stdio 集成，不部署或注册远程 ChatGPT 服务。硬件加速取决于宿主，模拟 capability 测试不能证明硬件可用。
