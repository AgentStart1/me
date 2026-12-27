# 独立 Alpine Docker 后端

只有测试需要此后端时才选择本流程。复用合适的已有 Docker 端点；普通 Linux 宿主机直接使用 Docker。工作客户机不要求 Alpine，仅 Docker 测试也不要求工作客户机。

## 前提条件

在 Linux Bash 或 Windows Git Bash/MSYS2 中运行脚本。启停控制器需要 Python 3.10+，另需以下工具。

- QEMU（`qemu-system-x86_64` 和 `qemu-img`）。
- 可选 Linux `/dev/kvm` 访问或 Windows Hypervisor Platform；TCG 均不需要。
- `xorriso`。
- OpenSSH 客户端和密钥生成器。
- `curl`、`tar` 和 `sha256sum`。
- 首次安装 Go 和下载依赖时，需要运行中的 Alpine VM 且可访问软件仓库。

Windows 上，已知 MSYS2 工具目录和 Windows OpenSSH 作为回退追加到 `PATH`。已有命令优先，包括启动脚本所用 Bash runtime。这样可使用 MSYS2 `xorriso`，同时不替换 Git Bash 工具。

## 安装与运行

以下命令仅用于请求范围内的新后端：

```bash
bash "${QEMU_PLUGIN_ROOT:?}/scripts/setup.sh"
bash "${QEMU_PLUGIN_ROOT:?}/scripts/create-vm.sh" /absolute/path/to/backend.profile
```

`setup.sh` 使用随包 `profiles/dev.profile` 下载并验证官方 Alpine virt ISO。`create-vm.sh` 构建无人值守 ISO，选择配置的加速器，直接启动内核以实现确定性自动化，选择并保存可用软件源，配置 Docker 使用 gvproxy DNS，启动磁盘一次，验证 DNS、Docker 和所选仓库，再写入持久 ready marker。只在准备新磁盘时选择镜像源。已有磁盘但缺少 ready marker 时，脚本停止并保留磁盘供检查，不静默重建。

已有后端优先复用。还需协调客户机 Appium 时，使用[测试执行](test-execution.md)中的配置式流程。只有用户要求且归属允许时才停止后端，不能仅因测试结束就停止复用服务。

以下示例假设已经选择同一配置，`profile` 是该文件的绝对路径。仅在后端未运行时启动。代理首次构建或源码更新时运行第二条命令。宿主测试命令替换为项目实际入口。

```bash
bash "${QEMU_PLUGIN_ROOT:?}/scripts/start-vm.sh" "${profile:?}"
bash "${QEMU_PLUGIN_ROOT:?}/scripts/build-docker-proxy.sh" --profile "$profile"
bash "${QEMU_PLUGIN_ROOT:?}/scripts/run-test-env.sh" --profile "$profile" -- ./gradlew test
```

启动脚本在 SSH 和 Docker API 就绪后返回。测试包装器设置：

- `DOCKER_HOST=tcp://127.0.0.1:<DOCKER_DAEMON_PORT>`
- `TESTCONTAINERS_HOST_OVERRIDE=127.0.0.1`
- `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock`

它取消 TLS 变量和 `TESTCONTAINERS_RYUK_DISABLED`，保留测试命令退出码。`auto` 指标模式下，Windows 收集并报告资源均值和峰值；Linux 不运行 PowerShell 收集器，也不更新指标报告。

Windows 将配置传给原生测试进程，并在 JVM 测试前恢复可写的原生临时目录。

## CLI 代理

代理构建器是真实操作，不是离线检查：连接已有 Alpine 后端、传输源码、必要时在其中安装 Go、运行 Go 测试、为所选宿主目标交叉编译原生代理，再通过 SSH 下载。Windows 或与 QEMU 相同的外层 Linux 容器内调用构建器和宿主机测试。Go 及其缓存保留在持久 Alpine 磁盘；成功或失败后清理临时源码和二进制。此后端工具构建与 Windows、Ubuntu、macOS 工作客户机内编译不同。

所有 `build-docker-proxy.sh` 调用共享用户级锁 `~/.cache/me/locks/build-docker-proxy.lock`，与虚拟机、项目、插件检出目录及输出目录无关。上传、安装编译器、编译、下载和替换可执行文件前先等待锁。`QEMU_DOCKER_BUILD_LOCK_TIMEOUT` 设置等待秒数，默认 900。正常退出和已处理信号释放自有锁。强制终止后，陈旧锁会报错；确认没有编译或传输残留后，才能删除报告的锁目录。不删除其他运行中构建的锁。

默认代理目录为用户级 `~/.local/share/me/docker-proxy`。Windows 使用 `docker.exe`，Linux 容器使用 `docker`。同一环境同一用户的所有项目共用可执行文件；包装器提供本次虚拟机 SSH 设置。Linux 容器中该目录归容器用户所有，替换外层容器后需持久化此目录或重建工具；仅保留虚拟机磁盘不会保留该文件。

覆盖目录时，构建器和测试包装器一致设置 `QEMU_DOCKER_PROXY_DIR`。包装器将代理加入 PATH 并提供 SSH 设置；只有已有 Gradle daemon 保留过时可执行文件查找结果时才重启它。代理使用 Go SSH 传输，避免嵌套系统 SSH 的 stdin 和输出停滞。

代理使用 `CGO_ENABLED=0` 构建 Windows amd64 或 Linux amd64/arm64 可执行文件。无需在宿主安装 Go。

## 后端配置

修改配置、加速、端口范围、指标、镜像源、预加载镜像或恢复设置前，阅读[配置与恢复](configuration-and-recovery.md)。后端 `.profile` 不同于工作客户机 JSON 配置。

以下规则适用于 Alpine，尤其是它的 `auto` 加速器回退不适用于显式选择或受管的工作客户机运行时。

- 各加速模式均通过回环 TCP QEMU socket 使用 gvproxy v0.9.0，保留 MAC `5a:94:ef:e4:0c:ee`。
- 复用持久 qcow2 磁盘，让 Docker 镜像跨测试保留。
- Alpine 和 Docker 上游 DNS 通过 `192.168.127.1` 的 gvproxy 解析，支持 UDP 和 TCP DNS，不安装客户机 DNS 代理。
- 保持 Testcontainers Ryuk 启用。
- 将配置中延长的 Testcontainers 拉取静默与总超时传给宿主测试进程，因为 TCG 回退下大镜像解包可能长时间无输出。
- Docker 自动发布端口范围与 gvproxy 同端口转发范围一致。
- 不要只改宿主转发范围或重启其他会话的持久客户机。先核对[发布端口池](configuration-and-recovery.md#发布端口池)。
- 不悄悄删除未完成磁盘，不使用 `docker image prune -a`。
- TCP 2375 是等同 root 权限且未经认证的 API，不暴露到回环地址以外。

## Docker 文件与构建上下文

Docker 运行在远程客户机，宿主机或外层容器路径不能作为普通 bind mount。优先用 Docker 构建上下文、具名卷或通过 Docker API 复制的测试夹具。

代理通过 Docker 上游 `moby/patternmatcher` 过滤本地 `docker build` 上下文，包括有序例外和 Dockerfile 专属忽略文件。生成的 tar 经 SSH 流式传入客户机 `docker buildx build --load`。非构建命令通过 SSH 执行，不复制上下文；宿主路径 bind mount 和 `docker cp` 不转换。构建 secret、SSH mount 和具名宿主上下文需要明确传输支持，当前拒绝。通过 Docker 忽略规则排除机密。skill 不选择项目服务名称或 Docker 目标。

Docker 构建选项可位于上下文目录前或后。显式 `-f`、`--file` 从宿主工作目录解析，必须位于上下文内。`--iidfile` 在构建成功后将镜像 ID 写回指定宿主路径。相对输出路径以宿主工作目录解析，父目录必须存在。客户机使用私有临时文件，传输后或构建失败后清理。`--metadata-file` 和 `--output`/`-o` 仍不支持并明确拒绝。

Windows 代理遵循 Docker 的 Windows 归档权限：添加执行位，移除组和其他用户写权限，使脚本无需 Dockerfile 变通即可在 Linux 镜像运行。Linux 容器中保留源文件权限位，脚本必须已具备所需执行位。

项目文件必须存在于 Alpine 时，使用 `bash "${QEMU_PLUGIN_ROOT:?}/scripts/sync-workspace.sh" --remote-dir <guest-directory> <host-workspace>` 复制。脚本通过 SSH 将 tar 流发送到暂存目录，仅在传输成功后替换目标，旧副本保留为 `<destination>.previous`。默认排除 `.git`、`target`、`node_modules`、`dist` 和 `.env`，可通过 `--exclude <pattern>` 添加项目专用排除项。它有意不构建或测试项目。 复制工作区不授权在工作客户机编译。

以下命令按需单独使用，示例针对默认配置。

```bash
"${QEMU_PLUGIN_ROOT:?}/scripts/run-docker.sh" -- ps
bash "${QEMU_PLUGIN_ROOT:?}/scripts/sync-workspace.sh" --remote-dir /root/my-project /path/to/project
"${QEMU_PLUGIN_ROOT:?}/scripts/connect-vm.sh"               # interactive SSH session
"${QEMU_PLUGIN_ROOT:?}/scripts/connect-vm.sh" --sftp        # SFTP session
```

## Linux 容器宿主环境

非 root 运行镜像、持久存储和完整命令见 [container/README.md](../../../qemu-guests/container/README.md)。普通容器可通过 TCG 运行 QEMU。兼容 Linux 宿主上添加 `--device=/dev/kvm` 和设备组即可启用 KVM；两种模式都不需要 `--privileged`、宿主 Docker socket 或 host-network bridge。

运行镜像规范化 shell、profile 和模板换行，因此 Windows CRLF 检出也可在 Linux 容器构建运行。

测试进程和状态 MCP 服务与 QEMU 在同一外层容器运行，回环转发留在该网络命名空间。Guest Docker daemon 使用自身 Linux 内核创建容器，其权限不要求外层容器具备特权。Guest 架构仍为 x86-64，KVM 要求宿主和 guest 架构兼容。

## 生命周期与恢复

使用 Python 3.10+ 运行 `scripts/start-vm.py` 或 `scripts/stop-vm.py`，接受相同可选配置参数。`.sh` 命令选择解释器，通过 `QEMU_BASH_BINARY` 保留启动 Bash 运行时；原生调用者可显式设置此变量。明确解释器通过 `QEMU_STATE_PYTHON` 指定。Python 启动和停止控制器负责就绪、取消和失败清理。发送信号仍通过共享进程身份实现核对原生可执行文件与创建时间。平台和客户机适配器规划加速与网络并执行 SSH，不管理生命周期锁。Python 在取消和退出过程中管理原生辅助控制器子进程。

安装仍由 `create-vm.sh` 的 Shell 编排，使用同一 Python 状态控制器管理操作租约、全局预留、进程注册及状态清理。客户机模板和简单命令转发仍使用 Shell。进程探测未知、guard 中断或清理失败时，保留归属供检查。遵循共同取消规则，手动恢复前检查遗留操作租约。

后端锁同一时间只允许一个 Alpine 后端，并预留其转发范围。工作 VM 拥有独立锁，可并发运行。后端锁状态通过原子 guard 变更，防止启动器相互覆盖。QEMU 和 gvproxy 归属记录在终止前核实原生可执行文件和创建时间。已有 VM 只有转发规则及 guest 就绪与 profile 匹配时才被接受。Windows 环境准备和旧 shell PID 转换使用启动 Bash runtime 的工具，普通启动直接保留原生 PID。

普通启动由 Python 直接创建 QEMU，在就绪前记录原生进程身份。启动完成后，将归属转交持久 VM 状态，使 VM 持续运行。发布中断或未经核实会保留预留和网络供检查；旧 shell 启动记录仍可恢复。

gvproxy 退出后，停止 VM 再启动。上游 v0.9.0 每进程只接受一个 QEMU 连接，因此恢复会重启两个进程、重新注册全部转发，并等待 SSH 与 Docker 应用响应，不自动重连仍在运行的 QEMU。端口冲突使启动失败，并移除所属进程。不要重启其他会话使用的 VM。API 可暴露端口，必须保持回环监听。 不通过反复连接或 SSH 网络桥接掩盖应用失败。停机前先确认授权、身份和租约，用 `bash "${QEMU_PLUGIN_ROOT:?}/scripts/stop-vm.sh" <profile>` 停机，再以同一配置启动。

## 真实后端验收

Alpine guest 安装 `docker`、`docker-cli-compose` 和 `openssh`，用于 Docker API/CLI、Compose 命令、SSH/SFTP 和代理编译传输。OpenRC 提供 `cgroups` 服务，环境准备通过 `rc-update add cgroups default` 启用，不要添加非 Alpine 的 `cgroupfs-mount` 包。只在构建 Docker CLI 代理时安装 Go。外层 Linux runtime 从 `/proc` 读取进程身份，无需 `procps`。Guest 安装器明确将受监督 Docker wrapper 加入 Alpine `lbu` 归档，确保可执行文件和 OpenRC 配置在系统安装后保留。

真实验收应准备全新隔离 VM，独立使用 `QEMU_ALPINE_BASE_DIR`、profile 端口、磁盘、密钥和代理输出目录。启动并构建代理后，从原工作目录运行：

```bash
bash "${QEMU_PLUGIN_ROOT:?}/scripts/run-test-env.sh" --profile /path/to/isolated.profile -- \
  uv run --script "${QEMU_PLUGIN_ROOT:?}/tests/validate-guest-testcontainers.py" --pool-start 28000 --pool-end 28015
```

使用该隔离 profile 的发布池边界。此显式启用检查拉取 BusyBox、Alpine 和 Ryuk 镜像，测试 HTTP 转发和 CPU／内存 cgroup 限制，在受限容器内触发 OOM，并检查 workload 清理。保持 Ryuk 启用，验证后只停止隔离 VM。
