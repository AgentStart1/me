# 工作客户机安装与连接

新装前先[检查复用条件](work-guests.md#优先复用)。配置工作机使用独立 JSON，不能用 Alpine 后端的 `.profile` 代替。

每台工作虚拟机有独立 `state_dir`、qcow2 磁盘、独立控制通道和宿主 SSH 端口，可同时运行多台。分配不同宿主 SSH 端口，并与 Alpine 宿主转发不重叠。工作客户机不要求 Alpine，也不接收 Docker 代理、后端凭据或容器端口隧道。

## 选择介质

| 客户机 | 无人值守安装 | 要求 |
| --- | --- | --- |
| Ubuntu | 官方 cloud 镜像、NoCloud seed、SSH 和可选 Appium bootstrap | 已校验 amd64 cloud-init qcow2 镜像 |
| Windows | 随包 Autounattend.xml 和 PowerShell bootstrap | 英文 amd64、兼容 BIOS 的 ISO，匹配镜像版本，可用 Windows OpenSSH 可选功能 |
| macOS | Recovery 终端自动化、`startosinstall`、首次启动 product package 和可选的 Appium LaunchAgent | 已准备英文 Intel macOS 安装 ISO、匹配固件和 OpenCore 硬件、宿主 Tesseract，以及在 macOS 构建的 bootstrap product package |
| 其他 | 自定义 seed 和 QEMU 安装参数 | 对应系统的无人值守安装器和 bootstrap |

Windows 模板使用 BIOS/MBR、IDE 存储和 e1000 网卡，面向兼容的 Windows 10、Server 介质；不包含原版 Windows 11 TPM/UEFI 或 arm64 安装器。其他固件、驱动或安装需求使用自定义适配器。内置 macOS 流程面向支持 `startosinstall --volume --installpackage` 的 Intel Recovery 安装器；Apple Silicon IPSW 恢复属于独立流程。

Windows Server 无人值守安装在首次登录前设置计算机策略，阻止 Server Manager 在登录时自动打开。仍可从开始菜单手动打开 Server Manager。

Windows 运行时与 Ubuntu 图形加速见[工作客户机准备](work-guests.md#windows-受管运行时)。Intel macOS 在规划或安装前先读[专用流程](macos.md)。[桌面初始化](initialization.md)说明需求文件、运行包与钩子。

## 安装与运行

1. 安装介质制作支持：`python -m pip install -r "${QEMU_PLUGIN_ROOT:?}/scripts/requirements-guests.txt"`。
2. 需要新密钥时选用未占用的私有路径，不覆盖现有密钥。例如：`ssh-keygen -t ed25519 -f ~/.ssh/qemu-work`。
3. 需要 Appium 时，在与目标客户机相同 OS、CPU 架构的环境准备离线运行时。先使用独立官方 Node.js 发行及受支持 npm；链接私有外部库的发行版、Homebrew 可执行文件不是可移植客户机运行时。构建器固定 Appium 3.2.2，不在准备桌面启动应用。Windows 桌面测试示例：

   ```bash
   python "${QEMU_PLUGIN_ROOT:?}/scripts/build-appium-runtime.py" /private/appium-windows.zip --driver appium-desktop-driver@2.8.0
   ```

   项目驱动重复指定 `--driver <pinned-npm-package>`，Appium 插件重复指定 `--plugin <pinned-npm-package>`（根据运行时元数据激活）；不需要驱动的 Appium 服务可省略。驱动前提、SDK、JDK 和应用产物归项目管理。Linux 本地驱动、macOS Xcode 和辅助功能权限需相应平台准备；仅装服务不能证明 UI 自动化可用。
4. 将示例 JSON 配置复制到检出目录外，提供厂商介质及已验证 SHA-256、客户机密钥。使用 Appium 时另提供构建器生成的 `appium.runtime_archive`、`appium.sha256`。`appium.host_port` 为 SSH 隧道选择唯一宿主回环端口。路径相对配置解析，`~` 展开为宿主家目录。设置准确 Windows 镜像版本。seed 生成私有账户凭据。
5. 核对计划输出，确认使用独立的新磁盘、状态目录和端口后再安装。

   ```bash
   python "${QEMU_PLUGIN_ROOT:?}/scripts/guest-vm.py" plan /path/to/ubuntu.json
   python "${QEMU_PLUGIN_ROOT:?}/scripts/guest-vm.py" install /path/to/ubuntu.json
   ```

   `install` 和 `run` 在前台完成启动、必要的安装重启和验收。默认检查认证 SSH、首次 Ubuntu cloud-init 和适用的 Appium 服务。原生 Ubuntu 检查架构与 Python。出现 `Guest ready` 后命令释放启动锁并返回，日志位于 `state_dir`。无需保留终端、后台任务或监督会话。
6. 以下命令按需分别使用。自动停机示例的 `launch` 必须来自本轮启动结果，借用的实例保持运行，确认退出后才可重新启动。

   ```bash
   python "${QEMU_PLUGIN_ROOT:?}/scripts/guest-vm.py" status /path/to/ubuntu.json
   python "${QEMU_PLUGIN_ROOT:?}/scripts/guest-vm.py" stop /path/to/ubuntu.json --if-launch "${launch:?}" --wait
   python "${QEMU_PLUGIN_ROOT:?}/scripts/guest-vm.py" run /path/to/ubuntu.json
   ```

   `run` 与 `install` 验收成功后最后一行 JSON 返回本次 `launch`。自动清理必须使用 `stop <profile> --if-launch <原标识> --wait`。只有明确停止当前客户机才省略标识。借用时验证当前运行时、显式加速器和最低 CPU、内存配置，不能用仅磁盘相容的实例代替。

   `stop` 会禁止新借用并通过私有 QMP 通道发送 ACPI 关机请求。用 `status` 确认是否已停机，或加 `--wait` 等待原 QEMU 进程退出和 SSH、QMP 端口释放，再回收本轮记录。两项等待共用 60 秒，超时返回失败并保留记录。客户机仍处于 `stopping` 时，核实可强制停机再使用 `stop --force`。两者都要核对专用范围、本轮 QEMU 身份和测试租约。启动阶段出现 `runtime-uncertain` 时会保留虚拟机和测试租约，先按[运行包恢复步骤](test-execution.md#运行包与修复)检查，再显式停机。

   若提示 `Guest exited but cleanup is pending`，进程已经退出，记录仍待回收。端口冲突信息包含用途、端口号、系统错误码和可查到的监听进程号。确认冲突已解除后，重试原来的 `stop <profile> --if-launch <原标识> --wait`。原进程已退出时只核验并回收该次启动的记录。不要根据报错中的进程号终止其他程序。

启动进程意外退出且未验收时禁止借用。按[持锁进程退出后的处理](work-guests.md#持锁进程退出后)核对运行状态。升级时保留旧会话管理权，在下一次正常启动切换。

## 连接 Appium

从独立终端连接宿主测试与客户机服务。隧道、macOS 桌面准备和测试运行器都要求客户机就绪、专用范围匹配且无待处理的停止请求。隧道独占测试租约，先结束客户端会话，再用 Ctrl+C 关闭隧道并释放租约。

```bash
python "${QEMU_PLUGIN_ROOT:?}/scripts/connect-appium.py" /path/to/windows.json
# Point your project's Appium client at http://127.0.0.1:<appium.host_port>
```

已开放的隧道异常断开后，远端 Appium 会话仍可能存活。脚本保留租约和 SSH 退出码，核实客户端会话已结束并完成清理后再恢复。端点尚未开放时连接失败，若确认本地资源清理完成则释放租约。

Appium 只监听客户机回环 4723。OpenSSH 认证并固定客户机主机密钥；首次连接从客户机控制台或其他可信通道验证指纹。隧道仅绑定宿主回环，拒绝占用端口，随管理进程结束。状态面板显示的配置端点需要此隧道。各客户机使用独立隧道和宿主端口。

Windows Appium 以专用测试用户在交互客户机会话运行，绝不在 SSH Session 0。该账户重启后自动登录。不要在可丢弃测试环境使用个人凭据。人工测试可使用独立配置的客户机控制台或远程桌面，状态屏幕仍只读。测试自行在客户机暂存应用和文件，并安排访问宿主、后端服务。只改 Appium URL 不会转换本地路径或回环 URL。插件不包含项目路径、应用或测试选择。

应用产物暂存和后端连通性由项目自身测试工具安排。不得将项目路径、应用包、测试命令、凭据或特定项目 SDK 固化到本插件中。

## 配置与凭据

有意拒绝含 `backend`、`proxy_binary` 的旧工作配置：移除这些键，使用 Appium 时添加 `appium`。已有磁盘绝不替换。Windows 将新渲染载荷复制到 `C:/ProgramData/qemu-guests`，运行 bootstrap 替换插件管理的 Docker 任务、环境和凭据。迁移旧盘时，使用已有账户刷新私有客户机自动登录密码。Ubuntu、macOS 操作者应用新 Appium bootstrap 前，移除旧插件管理的 Docker 隧道或服务、环境条目及后端密钥。创建新私有状态目录是完整无人值守路径。

seed 含生成的客户机账户凭据和 SSH 授权。包括 Windows 在内，状态目录保持私有，位于仓库及共享文件夹外。绝不发布 seed、应答文件或载荷归档。安装拒绝替换已有磁盘和 seed。初始化回执完整但尚未通过启动验收时可用 `run` 继续，介质保留挂载直到验收成功；通过验收的客户机不带安装介质启动。

## 图形系统与屏幕

所有工作客户机通过本机私有 Unix 域套接字管理。Windows 和 Linux 都要求 QEMU 支持该通道。默认套接字放在 `state_dir/.qmp`，路径过长时使用 `~/.qemu-guests/qmp`。无桌面 Ubuntu 无需增加端口。`graphical` 设置为 JSON 布尔值，Ubuntu 默认 `false`，Windows 和 macOS 默认 `true`。图形客户机和 macOS 另设唯一的 `qmp_port`，只绑定 `127.0.0.1`，与 SSH、后端及其他客户机端口分开。面板仅提供截图。

```json
{ "graphical": true, "qmp_port": 2241 }
```

图形 Ubuntu 安装 XFCE、Xorg 和 LightDM，无头 Ubuntu 省略。账户使用 SSH 密钥；需要桌面密码时，通过已认证客户机管理会话设置。Windows 根据安装 WIM、ESD 元数据选镜像：`graphical` 选择匹配 Server 桌面或 Core 变体。使用介质实际版本名，不同发行命名不同。Windows 客户端版没有 Server Core 变体。macOS 即使无头运行也保留原生图形组件；`graphical: false` 禁用面板屏幕共享，Recovery 自动化仍使用私有 QMP。

按所选 DPI 下套件最大窗口设置桌面尺寸。macOS 另见[显示前提](macos.md#appium-与显示前提)。

Windows 需要桌面时选择 Desktop Experience，不能用 Server Core 替代。查看[屏幕与状态](status.md)时不修改运行中的客户机。

## 自定义无人值守适配器

`os: custom` 接受用户提供的其他系统无人值守安装器。macOS 使用内置流程。

- `seed_dir` 包含平铺自动化文件。自定义自动化负责配置 SSH、安装系统并验收。选择 Appium 时，工具额外提供 `payload.zip`，适配器负责部署相应运行时。
- `hardware_args` 可替换默认磁盘和网卡参数，占位符为 `{disk}`、`{state}`、`{ssh_port}`。提供回环 SSH 转发，保留用户网络网关或相应调整 bootstrap。默认 x86-64 IDE/e1000。
- `qemu_args` 每次启动均生效，包括加速和固件。受管 Windows 与随包 Ubuntu 示例显式选择 WHPX；Linux 用系统运行时及显式 KVM。自定义系统运行时必须指定加速器，不假定 QEMU 默认硬件加速。自动加速探测仍只属于后端。启动命令管理进程、标准输入和 QMP。自定义参数不得注入 `-daemonize`、`-monitor`、`-mon`、`-qmp` 或 `-qmp-pretty`。
- `install_args` 首次验收前生效，支持 `{state}`、`{seed}`。必须启动可无人值守使用 seed 的自动化。通用介质用 IDE CD-ROM 挂载，适配器须提供兼容控制器。
- `acceptance` 是可选宿主参数数组，无隐式 Shell 展开，支持 `{state}`、`{ssh_port}`；自定义客户机必须提供。仅在安装、访问和所需 Appium、测试服务可用后返回零。探测可重复、只读，限时 15 秒。不能用成功的空操作作为安装验收。
- `timeout` 限制就绪秒数，默认 3600。失败保留安装磁盘和 seed。OS 或介质变化要求新状态目录。创建磁盘前检查 `media_sha256`。

厂商格式参考：[Ubuntu NoCloud](https://canonical-cloud-init.readthedocs-hosted.com/en/latest/reference/datasources/nocloud.html)、[Windows 无人值守安装](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/automate-windows-setup)。Apple 的 [Virtualization framework 安装器](https://developer.apple.com/documentation/virtualization/installing-macos-on-a-virtual-machine)是独立平台流程，不是此处随包提供的 QEMU 安装器。
