# Alpine 后端配置与恢复

本参考适用于 Alpine `.profile`，不适用于工作客户机 JSON 配置。遵循 SKILL.md 中共同资源归属规则。

## 配置文件与宿主机控制项

`profiles/dev.profile` 是开发配置。`VM_NAME`、`VM_MEMORY`、`VM_CPUS` 和 `VM_DISK_SIZE` 是建机必填项，分别指定名称、内存、处理器和磁盘容量。随包配置使用 `alpine-docker`、4096 MiB、4 个 vCPU、20G。每次加载替换此前的配置。

虚拟机设置直接从所选配置文件读取。不通过环境变量设置虚拟机配置、生命周期超时、`FORCE`、`VERIFY_EXISTING`、端口或安装选项；继承值会被忽略。文件缺失必需值时失败，可选值使用内置默认。配置值是不导出的 Shell 配置；只有明确的工具或测试约定才接收派生设置。未知键被拒绝。配置不能改写 PATH、HOME 或选择控制器。

宿主机单独设置 `QEMU_ALPINE_BASE_DIR`、`QEMU_STATUS_PROFILE`、`QEMU_STATE_PYTHON`、`QEMU_BASH_BINARY`、`GVPROXY_BINARY` 和代理工具路径。后端沿用 `~/.qemu-alpine-docker` 存放磁盘和密钥，插件更名不会迁移或重建它们。`GVPROXY_BINARY` 只能指向已核实的辅助程序。

## 配置与端口

配置为字面 `KEY=value` 文件，不得含 Shell 展开。必需网络设置：

- `SSH_PORT`
- `DOCKER_DAEMON_PORT`
- `TESTCONTAINERS_PORT_START`
- `TESTCONTAINERS_PORT_END`

生命周期选项只从选定配置文件读取，不继承进程环境。缺失可选值使用下列默认值。`BOOT_TIMEOUT` 为 SSH 就绪超时秒数，默认 300。`FORCE=true` 跳过平滑关机，默认 `false`；`TIMEOUT` 限制平滑关机等待秒数，默认 30。

控制端口 `GVPROXY_QEMU_PORT`（19200）、`GVPROXY_API_PORT`（19201）仅监听回环，不与转发重叠。恢复需要协调停止、启动 QEMU 与 gvproxy，规则从配置重新生成。

结束值 `auto` 在两个平台都从所配起始端口选择 128 个端口，默认 20000–20127。自动端口池超过 65535 会被拒绝；显式数字范围不设数量上限。客户机内核要求端口池位于 1024–65535，插件还要求保留出站端口空间。即使宿主映射端口不同，端口池也必须排除客户机 Docker API 2375。gvproxy 后端通过服务 API 注册 SSH、Docker API、完整 TCP 范围及自定义 `PORT_FORWARD=host:guest,...` 映射。映射必须唯一且不能与保留端口重叠。

## 发布端口池

gvproxy 管理转发 listener，QEMU 管理一条 TCP transport 连接。启动前通过同一条 HTTP 连接注册整个池，绑定或请求失败时中止并清理自有辅助进程和部分规则，不重试连接。

Linux helper 为 listener 继承足够文件描述符，另留 256 个用于连接。硬上限较低时，需提高宿主或容器 `nofile` 限制，或选择更小池。宿主端口可用性、内存、描述符和并发连接仍决定实际容量。Ryuk 保持启用并共享此池。插件转发目前全部使用 TCP，脚本不暴露 UDP/SCTP 发布端口。listener 绑定不证明应用响应或负载容量。

新 guest 使用 Docker 启动 wrapper：每次 daemon 执行前设置所选池，初始化缓存 allocator，再将出站内核范围恢复为 `32768–60999`（自定义池重叠时，选择该区间中更大的不相交部分）。池覆盖整个区间时，从 `1024–65535` 选择更大的不相交部分；没有剩余出站端口的池在启动前拒绝。

新 guest 从 guest 文件导入临时 BusyBox 镜像，发布一次验证分配后移除，不拉取 registry。恢复的已发布容器也会初始化 allocator，让完全占满的池仍能重启。启动等待 allocator 初始化和出站范围恢复，再报告成功；缺少 wrapper 的 guest 失败并给出维护说明。Docker 首次使用时缓存发布范围；若将发布范围一直作为出站范围，guest 出站连接会与其竞争。Daemon 失败保留退出状态，OpenRC 监督保持开启。

已有持久 guest 不自动迁移。能安全更新 guest 前，保留其明确 profile 范围。只改宿主 profile 不会改变 Docker 缓存范围，启动会拒绝持久池不匹配。在计划维护窗口，更新 `/etc/sysctl.d/99-testcontainers-ports.conf`，安装新渲染的 wrapper 和 `/etc/conf.d/docker` 配置，使用相同数字池，再重启 Docker 和 QEMU。更新时保留自定义 Docker 服务设置。重启 Docker 会中断容器，先确认归属。运行中 VM 绝不会为应用默认值而重启。

## 加速与安装

`VM_ACCELERATOR=auto` 在 Linux 探测 KVM、Windows 探测 WHPX，否则选择 TCG。设置 `kvm` 或 `whpx` 强制使用对应加速器；不可用时失败，不回退。KVM 和 WHPX 使用 `host`，TCG 使用 `max`。KVM 需要兼容 x86-64 宿主机及 `/dev/kvm` 访问权限；Linux 容器映射该设备并将其组授予容器用户，无需特权模式。示例见[容器部署](../../../qemu-guests/container/README.md)。

TCG 使用多线程模拟。硬件加速使用宿主机可用的 CPU 特性。已有后端在获准的正常重启后应用 CPU 变化，无需重建磁盘。

`ALPINE_BRANCH` 指定安装和验收时使用的 Alpine 软件源分支，默认 `v3.24`。`ALPINE_MIRROR_BASE=auto` 在首次安装从官方列表选择最快镜像，要求自动选择的镜像支持 HTTPS，失败时回退官方 HTTPS CDN。显式 HTTP(S) 基 URL 会关闭自动选择。

`PRELOAD_IMAGES` 可在安装期间拉取逗号分隔镜像列表。支持 registry 路径、tag、digest、点、短横线和下划线。否则 Testcontainers 首次拉取，后续由 Docker 从持久磁盘复用镜像层。

`TESTCONTAINERS_PULL_PAUSE_TIMEOUT` 和 `TESTCONTAINERS_PULL_TIMEOUT` 单位为秒；内置 profile 为 TCG 回退下的大镜像解压提高两者。

## 指标

`TESTCONTAINERS_RESOURCE_METRICS=auto` 默认在 Windows 每秒采样，在 Linux 跳过 Windows 收集器。显式 `true` 要求 Windows PowerShell。使用 `false` 可禁用。通过 `TESTCONTAINERS_RESOURCE_METRICS_INTERVAL=1` 调整间隔（1–60 秒）。采集器启动时选用 PATH 中第一个 `ssh.exe`，向 Windows 和 Git OpenSSH 传递使用正斜杠的绝对路径，将主机记录保存在虚拟机基目录下的 `metrics/known_hosts`。短命令结束后仍会尝试完成首次采样，计算客户机 CPU 差值至少需要两个有效样本。最新 JSON 报告位于虚拟机基目录下 `metrics/latest.json`，记录耗时及聚合资源值，不记录测试命令或工作目录路径。

Windows 采集器原子替换报告，单次采样无法计算的 CPU 差值为 `null`。Linux 的自动模式不写此报告。面板的[实时采样](status.md#解释快照)与测试指标分开。

## 限制与恢复

安装、生命周期和客户端脚本共享操作租约。竞争调用在修改虚拟机前失败。确认自有控制器退出后，正常退出和已处理信号释放租约；无法等待结束的原生控制器保留租约，阻止迟到发布。强制终止或控制器取消失败后，检查全部插件进程，再移除中断的 `run/vm-operation.lock`、`vm-state.guard` 或辅助工具 `.control.lock` 目录。只要自有 QEMU、gvproxy 任一进程仍活着，就不能丢弃其身份记录。

即使单虚拟机 PID 文件缺失，有归属的停止操作也能通过待发布 PID 或原生身份恢复部分发布的 QEMU 启动。身份检查失败、活进程无法识别、PID 指针冲突或启动 PID 从未完成发布时，保留网络与虚拟机预留供检查。不因缺少 PID 文件就移除预留。

QEMU 创建前的明确失败（包括日志访问和进程创建错误）自动清理本次启动。启动在就绪前被取消时，停止已验证进程及辅助进程；已提交就绪的虚拟机保持运行。停止被取消时，保留剩余归属供下一次停止完成。已有辅助进程归属要求显式停止，启动不接管。恢复时，将原子 `run/active-vm.lock/lifecycle.json` 阶段、进程证据和原生身份一起检查；不编辑阶段或删除记录来绕过未知启动。[生命周期转换](../../../qemu-guests/DEVELOPMENT.md#虚拟机生命周期与状态控制器)记录了各阶段的恢复证据。

初始 guard 元数据写入失败只回滚本次创建的 guard。Shell 客户端等待租约或 guard 创建完成后再处理取消，仅释放本次请求的资源。令牌交付失败可以重试，不手删锁。辅助进程退出无法确认时保留操作租约和恢复证据。

安装留下磁盘却没有就绪标记时，检查安装和验证控制台日志。已确认安装完成、仅验证失败时，在恢复配置中设置 `VERIFY_EXISTING=true`，运行 `bash "${QEMU_PLUGIN_ROOT:?}/scripts/create-vm.sh" <recovery-profile>` 继续验证。除非用户明确选择重建，否则不删除虚拟机目录。
