# Intel macOS 准备与恢复

本流程面向 Intel macOS，不涵盖 Apple Silicon IPSW 或任意未来版本。遵循[测试授权范围](../SKILL.md#测试授权范围)，准确报告缺失的前提。

## 安装与介质

Apple 通过[官方说明渠道](https://support.apple.com/102662)提供安装下载。开源 [OpenCore macrecovery 工具](https://github.com/acidanthera/OpenCorePkg/tree/master/Utilities/macrecovery)也可在 Windows 从 Apple 下载 Recovery，验证 chunklist 和签名，无需已有 Mac。单独 Recovery 镜像不含本适配器要求的完整安装应用和私有 bootstrap product package，不能与下方准备好的安装 ISO 互换。示例显式选择 WHPX，不回退 TCG；尝试前补齐对应 macOS 版本的 CPU 参数及固件、OpenCore。已测试 WHPX 运行时是[实验 CPUID 缓存变体](../../../qemu-guests/DEVELOPMENT.md#whpx-上的实验性-macos-recovery)，不意味着原版 QEMU 兼容。Linux 宿主必须显式选择 KVM。

使用 GPT 安装磁盘（准备工具中的 GPTSPUD），以只读 USB 挂载；不能把分区 Apple 镜像当作 ISO9660 光盘。配置 OpenCore 自动引导安装器或目标，并隐藏自身 EFI 条目。解析 startosinstall 的实际 Recovery 挂载路径及明确为空的目标盘；优先使用配置的 QEMU 磁盘序列号，因为 BSD 磁盘号可能随启动改变。宿主机 OCR 使用固定版本 Pillow 放大帧，再严格匹配提示。Windows 生成的 Shell seed 必须保留 LF。

1. 在 macOS 准备机器上准备完整英文、兼容 Intel 的安装应用。运行 `bash "${QEMU_PLUGIN_ROOT:?}/scripts/create-macos-media.sh" /path/to/Install-macOS.app /absolute/installer.iso`，使用 Apple 工具和新建专用磁盘镜像。记录并验证介质校验和。
2. 补全 `profiles/macos-adapter.json`：兼容私有固件和 OpenCore、`/Volumes/` 下实际安装应用路径、明确目标序列号（如 `serial:work-target`，匹配磁盘设备 `serial=work-target`，比不稳定 BSD 磁盘号更推荐）、可选的 Appium 运行时、访问密钥、介质校验和及宿主 Tesseract。`hardware_args` 提供 USB 控制器和键盘；GPT 安装镜像以只读 USB 盘挂载，让 OpenCore 识别 HFS+ 分区。配置 OpenCore 超时，用 `.contentVisibility` 隐藏自身 EFI 项以免自启动循环。固件设置属于启动配置，不属于面板。
3. 通过 `python "${QEMU_PLUGIN_ROOT:?}/scripts/prepare-macos-payload.py" /path/to/macos.json /private/payload.zip` 导出私有首次启动载荷。在已安装 Node.js 的准备 Mac 上运行 `bash "${QEMU_PLUGIN_ROOT:?}/scripts/build-macos-bootstrap.sh" /private/payload.zip /private/bootstrap.pkg` 构建，将包复制到配置 `macos.bootstrap_package` 路径。两文件含生成账户密码，保持私有。
4. 与其他客户机一样运行 `guest-vm.py install`。控制器有限 OCR 等待 Recovery，通过快捷键打开 Terminal，交接给挂载 seed 的固定安装脚本。脚本拒绝已分区目标，只格式化明确配置的空客户机磁盘（指定时按序列号匹配），通过 bootstrap product package 执行 `startosinstall`。不点击 Setup Assistant，不在崩溃后悄悄重试破坏性交接。

安装包提供首次启动 LaunchDaemon，创建客户机账户、启用 SSH、按配置将 Appium 安装为用户级 LaunchAgent、完成初始配置并重启。首次启动清除安装器一次性登录标志，为专用账户设置仅 root 可读的持久 loginwindow 自动登录凭据，将标准 QEMU USB 键盘预设 ANSI、保持桌面唤醒并删除临时密码文件。其他键盘设备和布局需要各自匹配偏好。未选择工具链时，Appium 启动避免原 Git shim 的开发工具安装对话；保留明确配置工具链，不安装构建工具。FileVault 必须关闭；不满足时停止安装，不得禁用加密。最终验收要求已认证 SSH 和预期控制台用户。仅在启用 Appium 时检查用户会话 LaunchAgent 及回环服务。仅 OCR 和键盘交接完成不等于安装成功。

bootstrap product package 安装到运行目标时显式加载首次启动服务，不在准备或 Recovery 宿主加载。首次启动将配置用户加入已有受限 SSH 访问组，在最后重启前标记用户设置页面完成。

明确升级系统时，用现有测试账户凭据和 SSH 授权准备新私有 bootstrap 包，交给 `startosinstall --installpackage`，同时指定 `--agreetolicense --nointeraction`。在运行目标安装此包会重新启用首次启动。保留原盘，采用升级前先在独立副本验证。

准备需要 Apple 工具 `createinstallmedia`、`pkgbuild`、`productbuild`、`hdiutil`。Windows、Linux 运行时可使用生成的 ISO 和包，不能用替代工具构建。安装器版本、固件和启动布局必须匹配；交接中断后保留未完成磁盘，检查 `macos-install.json`。不自动擦除部分安装客户机。随包渲染及控制测试不能代替所选 macOS 版本安装测试。

Sequoia 中，即使存在 `.AppleSetupDone` 和持久自动登录，遗留的 `/var/db/.AppleSetupTermsOfService` cookie 仍可能强制打开条款页。首次启动模板对已使用 `--agreetolicense` 的安装清除此独立 cookie。不以点击条款页替代在独立空磁盘上验证修正后的 bootstrap。

### Linux KVM 上的 Intel macOS

使用 [macos-kvm.json](../../../qemu-guests/profiles/macos-kvm.json) 准备 Linux/KVM 配置。它显式选择系统 QEMU、KVM 和用于 Sonoma 的 `Haswell-noTSX` 虚拟 CPU，设置 `stepping=3`，并关闭模型中可能不受 AMD KVM 宿主支持的 PCID。[XNU 拒绝早于 C0 的 Haswell 步进](https://github.com/apple-oss-distributions/xnu/blob/xnu-10063.141.1/osfmk/i386/machine_check.c#L86)：省略该步进可能在内核串口输出建立前反复重启。这里的 Intel 指客户机的 x86-64 平台；AMD 宿主也需要按实际虚拟 CPU 和 macOS 版本验证，不能直接套用 AMD 裸机的内核补丁要求。上游 [OSX-KVM 的 Sonoma 记录](https://github.com/kholia/OSX-KVM/blob/master/notes.md#macos-sonoma-support)也记录了 AMD 宿主使用该 CPU 模型的路径。

将示例复制到仓库外，提供已校验的 Apple 安装介质、bootstrap 包及运行包，填写操作者持有的 SMC 参数、匹配的 OVMF code 和已准备的 raw OpenCore 镜像路径。该配置提供 Q35、AHCI `sata` 控制器、USB 键盘与指针、快照 OpenCore 引导盘、VMware SVGA 显示和回环 SSH 转发。首次安装前，在私有 `state_dir` 放入独立可写的 `vars.fd` 固件变量副本；已有环境继续复用其变量和系统盘。固件、OpenCore、账户及 SSH 材料保留在操作者私有目录。

先验证选定虚拟 CPU，依据串口和宿主 KVM 诊断定位实际失败；不自动修改共享宿主 MSR 策略。保留原始固件与系统盘，使用独立副本验证桌面及预构建 WDA 的原生输入。

确认 `/dev/kvm` 访问权限和实际加速器后再安装。

历史 Sonoma、CPUID 缓存和 Mac2 探测记录在[开发证据](../../../qemu-guests/DEVELOPMENT.md#whpx-上的实验性-macos-recovery)中。它们不能证明其他版本兼容，也不能证明源码适配器完整无人值守运行。不用实验二进制替换受管运行时，不悄悄回退 TCG，不将 Recovery 下载报告为安装完成。

## Appium 与显示前提

Mac2 UI 会话需要兼容的完整 Xcode、已准备的 WebDriverAgentMac 构建，以及为构建出的 runner 和 Xcode Helper 授予的辅助功能权限。只有 Command Line Tools 不够。验证 Xcode 的 Apple 签名、开发目录、许可和首次启动初始化。重建 runner 后重新检查授权。见 [Mac2 配置文档](https://appium.github.io/appium-mac2-driver/v4/getting-started/)。允许 Mac2 调用 xcodebuild 前，必须获得明确的客户机内构建授权；否则使用指定构建环境及预构建 WDA 端点。真实原生会话、source、截图和点击须与服务就绪分别验证。macOS 未选择开发工具链时，保留启动器的缺失工具处理，避免可选 Git 修订探测打开开发工具安装器。不能仅为此探测安装构建工具。

基础 macOS 帧缓冲可能只暴露启动时选定模式；必要时修改私有 OpenCore `UEFI -> Output -> Resolution`（如支持时的 `1920x1080`），保留原配置，重启并验证实际模式。macOS 可能在内核关闭前断开 SSH；不能仅凭断开证明关机完成，应等待客户机关机，仅在确有必要且归属与授权均已核实时才强制退出自有 QEMU。

## Windows 上的 macOS GPU 运行时

对于 Windows 11 x64 上已验证的 Intel macOS 15.8.1（24H32）实验，以 `profiles/macos-reims-whpx.json` 为私有配置起点。其 `qemu_runtime: "reims-whpx"` 构建并验证专用 WHPX-only QEMU、Windows Reims Vulkan 库及 option ROM。插件包含三项外部依赖补丁，并固定公开源码提交，不需要相邻开发检出目录。已有 Windows 客户机配置继续使用独立 `whpx-reset`。

要求原生 Windows Vulkan 驱动兼容 `VK_EXT_external_memory_host`。这不是 WSL/Dozen 路径，也不是通用 GPU 直通；每台宿主仍需原生 GPU 检查。

安装 GNU Rust 工具链（`rustup toolchain install stable-x86_64-pc-windows-gnu`）及 MSYS2 UCRT64 开发工具：GCC 工具链、Git、Clang/LLVM/LLD、CMake、Make、Ninja、Python、pkgconf、GLib、pixman 和 libslirp。MSYS2 位于非标准路径时使用 `QEMU_MSYS2_ROOT`。显式准备运行时：

```powershell
python "$QemuPluginRoot/scripts/reims_runtime.py"
```

干净源码验证使用 GNU Rust 1.99.1 和 UCRT64 Clang/LLVM 23.1.3；新编译器或图形驱动版本需要重新进行原生验证。

首次构建下载固定源码及 Cargo、QEMU 构建依赖，在 `~/.cache/me/reims-whpx` 保留日志和失败工作区；后续启动复用已验证运行时。不移除忙碌构建锁。QEMU 构建系统拒绝带空格源码路径。默认缓存路径含空格时，将 `QEMU_REIMS_CACHE` 设为无空格私有路径，例如 `C:/qemu-cache`；受管配置启动也会使用它。独立构建可用 `--cache-dir` 覆盖。

可执行文件、依赖 DLL、固件、许可证文本和补丁配方一同打包并校验。已验证 Windows 呈现路径为无头 QMP 捕获，启动器为此运行时选择 `REIMS_VGPU_WINDOW=0`；原生 SDL 呈现未验证。此栈加速 Metal 渲染，不添加 VideoToolbox 硬件视频解码。

冷启动验证时在 macOS 内正常关机，确认记录的原生 QEMU 已退出后再启动。不要让 ACPI 电源按钮与第二个 SSH 关机请求竞争。睡眠恢复仍未验证，停滞实例保留供检查。

此配置还需要随包时序驱动。选入私有硬件配置前，准备操作者自有 OpenCore 镜像的新副本：

```powershell
uv run "$QemuPluginRoot/scripts/prepare-macos-gpu-boot.py" --opencore C:/private/OpenCore.raw --output C:/private/OpenCore-gpu.raw --guest-build 24H32
```

工具验证并安装随包 PvgTimingFix 和固定 Lilu 1.7.2，校验和、写入及最终回执都使用捕获字节。输出镜像及其 `.json` 回执必须都是新路径，不能替换源。失败尝试保留新建部分输出供检查。准备器保留其他 kext，禁用交互启动选择器，不触碰源镜像和系统卷。源 OpenCore 配置必须已有恰好一个启用的 `Lilu.kext` 条目。假定 FAT 分区位于字节 1048576；其他已知布局通过 `--fat-offset` 指定。绝不覆盖已有输出。未知客户机构建在创建镜像前失败，系统更新需要重新审查。

兼容 Apple 安装介质、私有 OpenCore/OVMF 硬件配置、bootstrap 凭据及已准备桌面资源仍由操作者提供。硬件配置必须提供 Q35、Apple SMC、USB、SATA 设备、OVMF 和新准备的 OpenCore 镜像；示例选择 `apple-gfx-pci`，因此不再加其他显示设备。不分发 Apple OS 镜像或私有固件、凭据载荷。

安装后完成下方已准备桌面恢复流程，确认实际 GPU 输出，再运行未经修改的项目测试。运行时缓存、启动镜像和私有配置留在使用插件的项目外。

不要修改运行中的启动镜像或覆盖固件。不得绕过驱动哈希或系统构建保护。详见[驱动构建说明](../../../qemu-guests/DEVELOPMENT.md#随包-windows-macos-gpu-依赖)。

## 已准备桌面的恢复

无人值守安装或明确选择的升级后，使用 `python "${QEMU_PLUGIN_ROOT:?}/scripts/macos-desktop.py" reconcile /private/guest.json --plan /private/desktop.json`。以 `profiles/macos-desktop.json` 为私有清单起点，固定已测试 OS 构建、应用 bundle 标识和 CDHash，保留私有 bootstrap 载荷 ZIP 作为凭据来源。未知构建和签名会失败。使用已安装 Pillow 的 Python 3.10+，以及客户机配置选定的宿主 Tesseract。

提供 Apple 签名 Xcode 和指定准备环境中已构建的 WebDriverAgentMac。WDA 作为独立用户 LaunchAgent 运行 `xcodebuild test-without-building`，模板为 `macos-wda.plist.tpl`。控制器要求该服务，使用 `webDriverAgentMacUrl`。绝不回退客户机编译，也不借用 Appium 管理的 WDA，因为其他驱动会话占用服务时可能停止它。

离线 Appium 还必须包含与客户机 CPU 兼容的 Mac2 驱动及依赖。只有服务的归档可以显示就绪，却没有驱动。原生验证在创建会话前导入准备好的 Mac2 入口，让缺失或不兼容依赖尽早失败。

可选清单 `files` 包含 `source`、安全暂存 `name` 和 `sha256`。可选 `setup_script` 安装预构建产物并配置运行时，以 root 运行，第一个参数为测试账户，可从 stdin 读取一行凭据以恢复该账户自动登录。必须幂等，不能悄悄编译依赖。文件暂存于账户 `.qemu-guests-desktop-inputs`。脚本、归档、凭据及生命周期、升级编排留在项目外。

准备会关闭专用测试账户的空闲屏保，密码和系统安全策略保持不变。原生验证也检查实际控制台锁定状态，因为 SSH、Appium 可以在锁屏后继续就绪。`reconcile` 只在验证控制台身份、系统 loginwindow 安全输入进程和可见密码框后，才可用私有配置凭据对专用账户认证一次。登录成功后由 OS 自行清除锁状态，不删除锁定 cookie。`verify` 不输入登录密码，仍锁定时失败。自动登录识别仅验证英文 Sequoia 1920x1080 控制台，其他锁定布局在输入凭据前失败。

特权工具链初始化使用 root 家目录，安装到测试账户家目录的文件恢复其归属。用户 LaunchAgent 为之后自动登录安装，不从 root SSH 会话加载。已准备桌面顺序为 `prepare`、冷启动、`reconcile`，再冷启动和 `verify`。

恢复先重启已审查 WDA runner，测试实际桌面访问。可用权限保持启用。缺失访问只通过 System Settings 原生辅助功能行和控件修复已审查应用。核对输入的 bundle 路径与启用开关，再重启 WDA 确认访问。只有已识别系统认证对话才能接收私有账户凭据。不编辑 TCC 数据库，不禁用系统安全策略。UI 适配器当前要求英文 macOS 和 ASCII 测试账户键盘布局。

权限授权还要求恰好一个已识别密码字段，安全输入必须由测试账户下经审查的 System Settings 或 SecurityAgent 进程持有。输入前再次核对提示和进程身份，只输入一次凭据。不得仅凭 OCR 文字判断，也不得在字段缺失或含糊时向当前焦点输入。OCR 授权识别已验证范围为 Sequoia 1920x1080 控制台。

`prepare` 只暂存提供的运行时和会话配置，发布 `prepared` 节点。计划冷启动前使用；之后 `reconcile` 复用同一不可变准备清单，不重复传同样归档。配置脚本字节和捕获凭据参与准备指纹，任一变化使该节点失效。需要重新准备时，私有客户机暂存目录中匹配的归档校验和可避免重复传输。替换文件必须通过客户机校验和检查后才能继续配置。

`verify` 不安装内容，也不改变权限。原生验证检查控制台账户、Appium GUI 服务、新 Finder 窗口中的文本输入和读回、两个准确窗口尺寸及 PNG 截图。只关闭新窗口和自有会话。可选具名 `checks` 使用显式客户机参数数组执行附加验证，例如用户提供的 GPU 探测。Finder 验收本身不证明 GPU 渲染或业务套件通过。通过稳定系统窗口编号跟踪新窗口；已有 Finder 窗口及几何保持不变。

随包透明 `java-argfile` 启动中继目前支持 Windows 和 Ubuntu。macOS 业务测试需要另行准备 Appium 启动适配器；GPU 运行时和已准备桌面控制器不提供该中继。

只有验证成功且确认清理完成，才将 `state_dir/macos-desktop/state.json` 发布为 `ready`。会话身份丢失或删除未确认，保留客户机测试租约供检查。冷启动后验证，再运行未经修改的项目业务套件。终态回执在资源和 worker 清理后、仍持有客户机预留时发布。保留预留始终需要检查，即使旧回执写着 `ready`。

已准备介质、固件及兼容清单仍是前提；此命令不选择或下载任意未来 macOS 版本。配置所提供固件自动启动已安装卷；桌面权限控制器无法恢复停在交互启动选择器的虚拟机。

检查已保留的租约，禁止批量删除会话或抢占预留。
