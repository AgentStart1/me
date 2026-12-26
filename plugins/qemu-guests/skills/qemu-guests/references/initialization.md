# 桌面初始化与兼容性

## 自动桌面运行时初始化

工作机配置决定是否安装 Appium。Ubuntu（含 VirGL）、Windows、Intel macOS 和自定义工作机都可省略整个 `appium` 对象。账户、SSH 和所选桌面照常初始化。需要服务时提供运行包路径、摘要和独立的宿主端口。已安装工作机和模板保留原模式，删除配置字段不会卸载服务。自定义系统继续使用自己的无人值守安装和验收入口。

Ubuntu 和 Windows 通过 `--requirements` 选择桌面尺寸和平台依赖。以下示例使用原生桌面，无需 Java 或 Appium。

```json
{
  "version": 1,
  "desktop": {"width": 1280, "height": 800},
  "platforms": {
    "Linux": {"packages": ["python3-tk", "libfaketime"]},
    "Windows": {}
  }
}
```

- Ubuntu 的 VirGL 初始化需要桌面需求文件，尺寸须匹配实际显示器的 xrandr 模式。普通图形工作机按需提供。
- Windows 使用默认桌面时可省略需求文件。需要指定尺寸时，在 Windows 准备机运行 `python "$QemuPluginRoot/scripts/windows_desktop.py" /private/desktop-helper.dll`，将输出的 `desktop_helper` 对象加入私有 VM 配置。若已使用带显示程序集的 Appium 运行包，仍可沿用包内程序集。
- 在 `platforms` 中显式声明的 `appium` 版本及驱动、插件约束需要匹配的服务。现有的归档环境变量、预构建 classpath 和初始化钩子由运行包提供。缺少运行包时会拒绝这些要求。
- macOS 使用[专用安装包](macos.md#安装与介质)。Mac2 的桌面资格验证仍需要 Appium。

正常 Appium 扩展源码、依赖和运行需求归项目管理；预构建包与平台连接归操作者管理。

通过 `python "${QEMU_PLUGIN_ROOT:?}/scripts/prepare-appium-runtime.py" --base <offline-runtime.zip> --output <new-runtime.zip> --extension <prepared-extension-directory>` 叠加目标兼容的本地扩展，不在客户机执行 npm 或安装钩子。`--windows-desktop` 在 Windows 宿主编译显示工具。`--assets <private-assets.json>` 打包预构建目录、文件和服务环境值（`${RUNTIME}` 展开为已安装运行时）。`files` 条目含 `source` 和相对 `destination`；可选 `classpath` 将 Maven 坐标映射到随包 `assets/...` JAR。资源路径、产物缓存及环境值留在项目外。提供目标兼容、已准备依赖，不将宿主原生依赖树复制到不同客户机 OS。

准备运行时传 `--requirements <project-requirements.json> --platform windows|ubuntu`，运行声明的宿主准备钩子并检查完成包。再通过 `python "${QEMU_PLUGIN_ROOT:?}/scripts/guest-vm.py" install <private-guest.json> --requirements <project-requirements.json>` 安装。虚拟机配置描述硬件、介质、WHPX/KVM 和连接；桌面依赖来自项目需求。运行时元数据必须匹配客户机系统及 x64 架构（Windows win32、Ubuntu linux、Intel macOS darwin）。平台或架构缺失、不匹配均在创建磁盘前失败，包括无项目需求的安装。旧包缺架构元数据时，新准备或安装必须在宿主重建；普通运行、测试不会因此重新验证、重写或停止已安装虚拟机。带需求的宿主准备在执行钩子前拒绝异平台基础运行时。扩展、版本、原生产物或必需环境值缺失也在磁盘创建前失败。已有磁盘不重置，空盘验收用独立状态目录。

Ubuntu seed 只携带小型 cloud-init 文本，从只读 seed 介质解包离线载荷。运行包以发行版二进制安装。未指定桌面需求时不创建专用测试桌面。指定后，普通模式使用隔离的 Xvfb/Openbox 会话，状态面板显示的控制台与测试显示分开。VirGL 使用 LightDM 自动登录的 Xorg/XFCE 控制台。两种测试桌面均准备 D-Bus/AT-SPI 会话，临时解锁原生密钥环，按配置启动 Appium。

Windows 使用持久自动登录账户，设置 100% DPI，在所选加速器下热重启，通过宿主构建程序集设置显示模式，按需在交互会话启动 Appium。不在客户机编译显示工具。

新受管客户机先验证 SSH 转发监听器属于本轮 QEMU，再将 SSH 主机密钥固定在状态目录 `known_hosts`。后续传输和 Appium 连接使用该固定值。就绪轮询 cloud-init 状态不使用 `--wait`，遗弃 SSH 探测不能留下占内存的 cloud-init 等待者。Java、运行时检查及真实项目 E2E 与 Appium 服务就绪分别判断。

Linux JVM 测试须另行准备并验证 Java。按需声明 `platforms.Linux.java` 主版本并提供相应运行包。统一宿主入口默认使用 `/usr/bin/java`，并读取客户机运行包中的 classpath 补充项。设置 `TEST_ENV_LINUX_RUNTIME` 后改用私有清单中的 Java 路径和补充项。统一宿主入口在测试前，将初始化指纹与项目需求核对。

## 初始化兼容性

- 注册标识跟随 `state_dir`，改名、旧任务编号和历史创建者不限制复用。操作者可在状态目录放置 `dedicated.json` 限定作用域。工作客户机在下次操作时[核实并回收中断的租约](work-guests.md#持锁进程退出后)，活动租约和归属不明的资源继续保留。
- 默认 SSH 验收按回环地址和端口固定主机密钥。更换已注册端口前，先核实同一客户机密钥并在私有 `known_hosts` 中为新端口配置记录。缺少记录时恢复原端口，不删除已有密钥。
- `run --requirements` 和 Appium 测试入口使用同一份初始化比较逻辑。旧磁盘保留原记录，检查 OS、介质和图形后端。新记录还绑定 x86_64 架构、图形模式及 Appium 归档摘要。Appium、Java、初始化桌面尺寸、环境依赖、classpath 或客户机钩子不兼容时使用独立状态目录。宿主准备命令、其他平台声明和测试参数可独立变化。
- 只改变 Ubuntu 运行包时，锁内检查实际安装状态，按[运行包规则](test-execution.md#运行包与修复)补齐可信缺项。也可在 `run` 或原生测试入口重复指定 `--package`。不卸载多余包，不重写原始初始化记录。新增包成功后仍须验证应用实际能力。
- 新快照保留有序客户机脚本摘要。缺少分项摘要的旧钩子记录仅在完整 v2 指纹一致时复用。无法确认脚本内容时保留原盘，使用独立初始环境。

## 项目配置钩子

无法声明式表达的依赖，可在各平台需求中使用 `hooks.host_prepare` 和 `hooks.guest_setup`。宿主条目包含 `command`（字面 argv 数组）、`cwd`（相对需求文件）和 `timeout_seconds`。客户机条目包含相对需求文件的自包含 `script` 路径、`interpreter`（`bash`、`powershell` 或预装 `python3`）、字面 `arguments` 和 `timeout_seconds`（1–3600）。宿主钩子在运行时准备期间、测试之前执行。客户机脚本复制到私有 seed 介质，在运行时解包后、Appium 启动前执行。Linux 配置以安装管理员运行，Windows 以安装测试管理员运行。客户机钩子收到 `TEST_DESKTOP_USER`、`TEST_RUNTIME_ASSETS` 作为不透明运行上下文；使用它们，不硬编码提供方用户名或安装路径。脚本必须前台运行并等待自己的工具，不支持脱离的安装器。

例如，Linux 平台条目可添加项目自有钩子（路径相对需求文件解析）：

```json
{
  "hooks": {
    "host_prepare": [
      {"command": ["python3", "scripts/prepare-runtime.py"], "cwd": ".", "timeout_seconds": 600}
    ],
    "guest_setup": [
      {"script": "scripts/configure-runtime.sh", "interpreter": "bash", "arguments": ["--mode", "test"], "timeout_seconds": 120}
    ]
  }
}
```

客户机钩子授权运行配置和预构建依赖安装，不授权客户机内编译。编译器和构建任务留在宿主钩子。执行前审查项目脚本，原始钩子日志私有保留，非零退出或超时即停止初始化。项目需求和客户机脚本只读取一次，形成不可变初始化快照。即使安装期间源文件被修改或删除，预检、seed 生成和记录的指纹都使用该快照；变更在下一次捕获生效。客户机脚本指纹包含有序文件标识及各自内容摘要；在脚本之间移动内容也会使初始化失效。指纹 v2 之前记录的客户机钩子环境，需要新的隔离初始化。已有 v2 输入不变时仍兼容；无客户机钩子的配置保留原指纹。已有虚拟机状态不自动重写。通用引擎不得含使用插件的项目包名、路径或测试命令。
