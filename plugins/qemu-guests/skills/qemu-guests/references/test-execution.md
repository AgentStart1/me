# 测试执行与结果回收

先按项目已有的测试命令选择流程。在 Ubuntu 直接运行程序、Python 测试或平台无障碍工具时，参照 [Ubuntu 原生测试](#ubuntu-原生测试)。宿主测试需要透明 Appium 传输或 Docker 服务时，参照[统一入口](../../../README.md#统一测试环境入口)。两条路径均遵循[测试授权范围](../SKILL.md#测试授权范围)和[资源生命周期](../SKILL.md#资源生命周期)。

## 运行包与修复

1. 先看项目实际入口、目标架构、可执行文件和运行环境。在 Ubuntu 内检查 `dpkg-query`、程序版本、Python 导入、动态库解析和字体匹配。普通测试授权允许在匹配的受管工作机补齐必要的可信预编译运行包。保留其他项目已安装的依赖。
2. 运行前查看来源与依赖计划。Ubuntu 的 `--package` 可重复，支持 `python3-tk`、`libfaketime`、`xclip`、`fonts-noto-cjk`、pytest 和无障碍组件等，见[运行包清单](../../../scripts/guest_packages.py)。首次初始化和增量安装共用允许直接安装的包名清单。复用时已安装的包仍可按实际状态核验。增量安装先模拟 APT 计划，拒绝移除、升级和构建工具，再通过 APT v3 钩子在 dpkg 写入前核对实际包和版本。安装后检查 `dpkg --audit` 和所需包状态。索引、来源、权限或计划有问题时保留首败，不做全系统升级或随意添加软件源。
3. 其他依赖先检查可信预编译包及其传递依赖。Python 使用与目标解释器、ABI 和平台匹配的 wheel，在隔离环境中用 `python -m pip install --no-index --find-links <wheelhouse> --only-binary=:all: --require-hashes -r <locked-requirements>` 安装。缺 wheel 时在构建环境出件，禁止回退 sdist 或运行未经审查的构建钩子。
4. 缺库、自己暂存文件的执行位或本轮隔离服务异常时，保留首次日志，定位并做一次范围明确的修复，再用原命令和新输出目录复验。不要改共享目录权限、关闭别人的桌面、跳过校验或反复重跑产品用例。修复无效时报告剩余缺口，区分环境失败、产品失败和清理未确认。

如果安装中断或无法确认结果，保留测试租约。启动阶段出现 `runtime-uncertain` 时监督器继续运行，不重试安装或自动关机。通过已固定密钥的管理连接核对原会话、APT 和 dpkg 进程、包管理日志、`dpkg --audit` 及所需包状态。先确认写入结束、包状态正常且无其他占用，再按租约恢复流程处理本次预留。不要删除包管理器锁、直接关机或盲目重试。

## Ubuntu 原生测试

在宿主机或指定构建环境编译程序，传输产物和已审查的测试脚本，在客户机内通过平台官方自动化或无障碍接口执行项目测试。无需为运行测试引入 Appium、Java、Docker、私有 RPC 或插件分支。按[工作客户机准备](work-guests.md#优先复用)核对并启动环境。已有 Appium 客户机保留启动验收，原生测试不连接 Appium。

`scripts/run-native-test.py` 面向有 systemd 用户会话、支持 `systemd-run --expand-environment=no` 的 Ubuntu amd64。宿主使用 Python 3.11+、SSH 和 SCP。一次调用获取测试租约，核对受监督进程、SSH 端口及固定密钥，在新私有目录校验传输摘要，以普通用户在有时限的临时服务运行前台命令。工具只负责传递产物和执行已审查的测试命令，不提供不受信任代码的沙箱。

- 用 `--input` 传单个预构建文件，`--executable` 另为本次副本添加执行位。可重复指定，文件名忽略大小写后须互不重名，不能带尾点或使用 Windows 设备名。用 `--report` 声明工作目录内要取回的普通文件名。每次使用私有父目录下尚不存在的 `--output-dir`。创建客户机目录前即保存 `recovery.json`，因此其中的路径只是预定目标，清理前须确认目录确由本轮创建。
- X11 用例可按[示例](../../../README.md#ubuntu-原生测试)启动独立 Xvfb 与 D-Bus。确认屏幕、AT-SPI 可见性与真实输入反馈。要求 GPU、Wayland 或实体桌面的测试保留目标会话，不以 Xvfb 代替。模拟时间只传给被测进程。
- 检查 `exit-code.txt`、`stdout.log`、`stderr.log` 和声明的报告，包括跳过数、应用状态及失败证据。测试失败仍收集现有报告，零退出但缺报告也失败。确认本轮用户服务退出后回收临时目录与租约。传输中断、报告校验失败或无法确认清理时，保留租约和现场。先检查本轮私有输出中的 `recovery.json`，核对客户机、目录和用户服务归属，取回证据并确认清理后再恢复。虚拟机正常关机由本轮启动者单独执行。

## Appium 运行需求与初始化

可移植依赖需求留在项目中：Java 和 Appium 版本、正常驱动或插件依赖、系统运行库、预构建原生 classpath 坐标及桌面尺寸。虚拟机硬件、介质、SSH、加速器设置、预构建包位置和操作者启动命令留在项目外。通过 `scripts/prepare-appium-runtime.py` 打包已准备的本地扩展、预构建产物及 Windows 宿主机编译的显示辅助工具。`--requirements` 配合 `--platform` 还会执行项目声明的宿主机准备钩子。使用 `scripts/guest-vm.py install <private-profile> --requirements <project-requirements>` 自动配置桌面。新初始化 Linux 客户机提供已准备的 JDK 和原生元数据，无需私有 Linux 传输覆盖。

项目 `hooks.host_prepare` 可在宿主机构建、下载或暂存。`hooks.guest_setup` 可在离线运行时解包后执行自包含初始化脚本，使用显式参数和有限超时。运行前审查脚本。客户机钩子遵循共同构建位置规则，配置运行状态和安装预构建依赖。不得将项目脚本或命令编码到本插件。钩子失败或超时时终止并保留私有日志，不跳过失败初始化。运行 E2E 前准备完全部共享宿主机产物，UI 测试运行期间保持不可变。

大型归档不放进 cloud-init YAML，改为从只读介质解包 seed 载荷。轮询 cloud-init 状态，不创建长期等待进程。通过受监督、归 QEMU 管理的监听器验证 SSH 主机密钥固定值，保留每台虚拟机的指纹供后续连接。隔离 Linux 测试显示与面板中的控制台帧缓冲不同。

## 执行与收集结果

已配置的宿主机测试使用 `bash scripts/run-test-env.sh --config <project-environment.json> -- <host test command>`，连接 Docker 和／或客户机 Appium 传输。连接通过操作者管理的 `TEST_ENV_DOCKER_PROFILE`、`TEST_ENV_GUEST_PROFILE` 提供；项目 JSON 声明可移植工作区、属性、文件或目录、清理与启动角色，包括可选预构建 `artifacts`。旧 `run-testcontainers.sh` 为兼容性转发到此入口。

代理适配器支持带引号的 JVM 参数文件，覆盖 Windows 宿主机到 Windows 客户机，以及 Windows、Linux 宿主机到 Linux 客户机。宿主机编译后暂存 classpath、JDK 和 agent 产物，镜像私有输入和输出，转发声明的回环服务端口，保留应用重启之间的客户机状态，并将输出收回原宿主机路径。绝不将宿主机 Windows JDK 发到 Linux。不支持的适配器应失败，不猜测。透明 `java-argfile` 中继不支持 macOS；该目标使用操作者管理的预备 Appium 启动适配器。

已准备或自定义 Linux 环境可使用操作者管理的 `TEST_ENV_LINUX_RUNTIME` 覆盖，包含专用 POSIX 镜像根目录、已有客户机 Java 可执行文件、预构建宿主机原生 classpath 补充项，以及可选 Appium 端口。在项目外准备隔离的图形 Appium 会话、D-Bus、AT-SPI 和已解锁测试密钥环。映射声明角色和 classpath，将启动 capabilities 发给客户机 Java 运行时。原生诊断通过应用机器上的 Appium 执行，不让客户端在本地附加客户机 PID。

## 失败与清理

先收集测试报告、退出码和首败证据，再按[资源生命周期](../SKILL.md#资源生命周期)清理。缺少运行依赖或本轮临时服务异常时按[运行包与修复](#运行包与修复)主动处理。涉及租约冲突、校验异常或加速器不符时停止受影响操作，保留证据，不绕过检查。

需要端口转发时，使用不启动远程 Shell 的 SSH 转发通道，确认每项转发应答。不要让远程 Shell 持续等待 stdin。Windows SSH 脚本保留在有界 stdin 传输上，不把越来越长的产物列表内联到编码命令行参数。输出交接失败时回滚新建 Appium 会话，删除结果不确定时保留管理责任。

Appium 创建响应丢失、损坏或中断时，保留清理不确定的租约和私有输入，直到操作者确认远程清理。不得批量删除会话或自动清除租约。保留私有失败日志，分别报告原测试结果和未确认清理。

修改代理、传输、初始化快照或取消代码前，阅读[维护与验证](implementation-maintenance.md)。
