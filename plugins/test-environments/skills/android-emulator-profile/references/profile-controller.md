# AVD 配置与控制器

路径均相对于已安装插件内的 `android-emulator-profile/` 目录。运行命令前按[主流程](../SKILL.md#运行与测试)核对设备、配置和操作授权。

## 配置文件与架构

随包示例位于 `profiles/`，包括 `mobile.profile`、`tablet.profile`、`desktop.profile`、`tv.profile`、`watch.profile`。它们是候选配置，先核对 `AVD_NAME`、目标镜像、显示参数和分区设置。

- 使用非默认配置时，将配置路径作为第一个参数。
- 未传配置路径时，`create-avd.sh` 和 `start-avd.sh` 使用 `${ANDROID_PROFILE:-${ANDROID_PROFILE_DIR:-$HOME/android-profiles}/mobile.profile}`。默认路径通常不指向随包的 `profiles/`。
- 启动和创建均要求非空的 `AVD_NAME`。创建还要求 `SYS_IMG_PKG` 为不含 ABI 后缀的系统镜像包前缀。
- 脚本按运行架构追加 ABI：`x86_64` 使用 `x86_64`，`aarch64`/`arm64` 使用 `arm64-v8a`；不支持的架构在创建前失败。
- 配置文件不得定义 `ARCH`、`ABI`、`AVD_ARCH`、`AVD_ABI`、`AVDMANAGER_ABI`、`AVDMANAGER_ARCH`、`EMULATOR_ABI` 或 `EMULATOR_ARCH`。
- 配置文件是字面数据，可带匹配的外层引号，不能作为 Shell 程序执行。

## 更新与验证

```bash
launcher="$EMULATOR_PLUGIN_ROOT/../android-tools.mjs"
node "$launcher" android-emulator-profile update
node "$launcher" android-emulator-profile --version
```

- `update` 获取[上游稳定版](https://github.com/storytellerF/android-emulator-profile/releases)。指定版本时用 `update --tag "$TAG"`。用户要求主分支构建时用 `update --main`，需要已登录的 GitHub CLI。尚无稳定版时，首次使用和默认更新会尝试下载最近成功的 `main` 推送产物。
- 核对更新输出的标签或提交及 SHA-256，再用 `--version` 确认程序能执行。`path` 可定位已校验的程序。正在运行的面板在重新连接 MCP 服务后使用新版。
- 支持 Linux、macOS、Windows 的 x64 和 ARM64。产物按平台缓存在用户目录，校验失败时不切换。若上游尚无可用构建、平台不支持或下载失败，报告具体原因，不在目标项目中临时实现工具。

## 工具与参数

- 安装和创建由 Rust 工具执行。创建 AVD 需要 Android SDK 命令行工具 `sdkmanager` 和 `avdmanager`。将 SDK 和系统临时目录设在项目外。安装器用 curl 或 wget 在临时目录下载，遵循已有 SDK 归属，被替换的工具保存在 `cmdline-tools/previous.*/latest`。工具内置的版本是安装基线，不保证为最新上游版本。已安装的更新版本会被复用。安装器还会补齐缺失的 `platform-tools` 和 `emulator`。
- 启动已有 AVD 需要 Android Emulator。无 Bash 时，通过 `node "$EMULATOR_PLUGIN_ROOT/../android-tools.mjs" android-emulator-profile` 追加 `install-sdk`、`accept-sdk-licenses`、`create-avd` 或 `start-avd`，后两者可再传配置路径。先查 PATH，再查 SDK 对应目录。
- 配置按 UTF-8 读取并保留大小写。AVD 名称、自定义路径、模拟器选项、INI 覆盖值和擦除权限只从文件读取。配置不会整体导出。PATH、HOME 和配置文件选择仍可使用环境变量。
- 向 Android 工具显式转发配置中的 `ANDROID_HOME`、`ANDROID_AVD_HOME`、`ANDROID_USER_HOME`。启动时仅在配置文件中的 `EMULATOR_DISPLAY` 非空时覆盖 `DISPLAY`，否则保留原值。Windows 原生启动控制器通过可用的 `cygpath` 转换继承或配置的三个 Android 路径，按 UTF-8 读取结果，空值保持为空。
- `AVDMANAGER_FLAG_*` 和 `AVDMANAGER_VALUE_*` 映射到创建选项，名称与系统镜像包由 `AVD_NAME` 和带 ABI 的镜像包决定。`EMULATOR_FLAG_*` 和 `EMULATOR_VALUE_*` 映射到启动选项。只有真值标志和非空值参数会被转发。选项名中的下划线转换为连字符。`EMULATOR_CONFIG_*` 覆盖 `config.ini`，双下划线转为点，单下划线保留。
- 原生启动控制器向可执行工具传递参数列表。Windows 批处理工具拒绝命令元字符和无法安全转发的尾部反斜杠参数。带 shebang 的脚本由 Git Bash 使用声明的解释器执行。

## 数据保护

两个擦除选项都只把 `true`、`TRUE`、`yes`、`YES`、`1`、`on`、`ON` 识别为真值，按所列大小写精确匹配。

- 新 AVD 尚无 userdata 且使用默认数据路径时，允许首次设置分区大小。保留 SDK 默认的 `disk.dataPartition.path=<temp>`。
- 已有 userdata 镜像、使用自定义数据分区路径或设置了 `EMULATOR_VALUE_data` 时，改变分区大小需要在配置文件中显式启用 `EMULATOR_ALLOW_DATA_WIPE`。控制器在此时追加 `-wipe-data`，缺少许可就拒绝变更。
- 即使分区大小不变，启用 `EMULATOR_FLAG_wipe_data` 也会直接请求擦除。两种方式都需要对该 AVD 的明确擦除授权，均不得设为日常默认值。

## 启动保护与恢复

- 启动器在更新配置前获取单个 AVD 的启动 guard，检查原生锁并原子替换配置。正常关机后 `multiinstance.lock` 可以继续存在。Windows 检查文件共享限制和 `hardware-qemu.ini.lock/pid` 的写入占用，Unix 检查 `flock` 和硬件锁文件的进程号。锁被占用、类型未知或无法确认时拒绝启动，不删除原生锁。
- 使用 Ctrl+C 或 Windows 原生 Ctrl+Break 平滑取消。Git Bash 的 `kill -TERM` 会强制终止原生 Windows 程序，无法完成进程清理。只停止自有模拟器进程。
- 即使根进程先退出，控制器也要等整棵自有命令进程树停止后才移除 guard。清理失败时保留 guard，恢复前检查进程归属。Unix 工作进程必须留在原进程组，脱离的会话不在启动器管理范围内。
