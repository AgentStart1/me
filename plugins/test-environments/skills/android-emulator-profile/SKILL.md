---
name: android-emulator-profile
description: 准备、配置或启动 Android 模拟器，安装模拟器所需的 SDK 和系统镜像，查看模拟器状态与屏幕预览，配置虚拟机访问宿主模拟器，或更新 Android 模拟器配置工具时使用。
---

# Android 模拟器配置

只查看设备或截屏时，直接使用[只读状态与屏幕预览](#只读状态与屏幕预览)。仅编辑 Android 代码不需要创建或启动模拟器。需要运行或测试时，根据目标 API、设备类型和当前环境选择设备，用户无需指定配置文件和脚本。

## 使用项目的独立性

在操作者环境中准备 SDK、AVD 并定位本 AI 插件的辅助工具。不能仅为准备模拟器，就将其安装路径、私有配置或启动命令写入项目构建、CI 或文档。项目可以声明标准 SDK、AVD 要求并使用普通 adb 和测试命令；Android Gradle 插件和必需测试库仍是正常依赖。明确要求集成 AI 插件时，只处理用户指定的范围。

## 获取和更新工具

将 `EMULATOR_PLUGIN_ROOT` 设为插件内 `android-emulator-profile/` 目录的绝对路径。入口需要 Node.js 22.18+，首次使用时下载并校验上游 Rust 工具，之后复用本机缓存。用户要求更新时，在当前启动会话结束后按[更新与验证](references/profile-controller.md#更新与验证)选择版本。仅更新工具时无需操作设备或安装 SDK。

## 只读状态与屏幕预览

调用 `android_emulator_status`，从全局侧栏打开 **Android Emulators** 面板。它读取已配置 AVD、ADB 连接和启动就绪状态，不启动或重置设备。MCP Apps 不可用时，运行 `node "$EMULATOR_PLUGIN_ROOT/../android-tools.mjs" android-emulator-profile status`，概述 JSON 快照。

截屏由面板显式操作触发，使用仅供应用调用的 `android_emulator_screenshot` 工具。不要添加自动截屏轮询。缺少 ADB 连接表示不可用或未知，不能证明全部 AVD 已停止。其他清单目录通过 `ANDROID_AVD_HOME` 指定，明确的 ADB 可执行文件通过 `ANDROID_ADB_COMMAND` 指定；查找和连接判定见[状态面板说明](references/status-and-network.md#本地运行环境)。

## 运行与测试

1. 核对设备类型、API 级别、目标序列号和启动就绪状态，优先**复用运行中的模拟器**。仅缺少 ADB 连接时，先查清已有实例状态，避免重复启动。
2. 没有合适的运行中实例时，核对已有 AVD 的名称、镜像、配置和锁。配置匹配时[启动已有 AVD](#启动已有-avd)。
3. 确需新 AVD 时，先检查现有工具，仅在缺少工具或需要更新时[准备 SDK](#按需安装与创建)，再按需创建 AVD 并启动。已有同名 AVD 不保证符合目标 API 或设备要求。
4. 复核选定模拟器的序列号和启动状态，再执行**项目原有的运行或测试命令**。

从本 skill 位置定位已安装插件内的 `android-emulator-profile/` 目录，使用脚本和配置文件的绝对路径。保持目标项目工作目录不变。下载 SDK 或镜像、接受 SDK 许可、变更配置、启动模拟器或擦除数据前，核对用户请求和既有授权。只有缺少相应授权时才询问，已授权操作不重复申请。

### 启动已有 AVD

在当前会话中将 `EMULATOR_PLUGIN_ROOT` 设为已安装插件内的 `android-emulator-profile/` 目录，`AVD_PROFILE` 设为已核对的配置文件绝对路径。启动前检查[配置映射](references/profile-controller.md#工具与参数)，确认以下条件。

- 指定 `AVDMANAGER_VALUE_path` 时，确认它与当前环境下 `AVD_NAME` 注册的目录一致。启动器按路径加锁和更新配置，按名称启动模拟器。目录不符或无法确认时停止。
- 调整已有或自定义 userdata 大小（`EMULATOR_ALLOW_DATA_WIPE`）和直接请求擦除（`EMULATOR_FLAG_wipe_data`）都需要该 AVD 的明确擦除授权。未经授权不得用任何受支持的真值启用任一选项。分区初始设置和触发条件见[数据保护](references/profile-controller.md#数据保护)。
- 启动 guard 或原生锁有冲突、归属不明时不得启动。保留中断的 guard，不删除原生锁。按[启动保护与恢复](references/profile-controller.md#启动保护与恢复)核对占用，只停止自有模拟器进程。

```bash
"${EMULATOR_PLUGIN_ROOT:?}/scripts/start-avd.sh" "${AVD_PROFILE:?}"
```

启动器会等待模拟器进程退出。保持启动会话运行，在另一会话核实就绪。

### 按需安装与创建

以下安装与创建命令按需分别执行，两者都会接受 SDK 许可。创建入口会先检查并按需安装系统镜像，再按精确名称判断是否创建 AVD。

```bash
ANDROID_HOME="${ANDROID_HOME:-$HOME/android-sdk}" "${EMULATOR_PLUGIN_ROOT:?}/scripts/install-sdk.sh"
```

```bash
"${EMULATOR_PLUGIN_ROOT:?}/scripts/create-avd.sh" "${AVD_PROFILE:?}"
```

安装与创建应指向同一 SDK，创建与启动使用同一配置。创建前核对[系统镜像与 ABI 约束](references/profile-controller.md#配置文件与架构)。

日常管理可用 Android CLI，显式配置文件流程使用随包脚本。按实际启动器及其版本核对[命令行选项](https://developer.android.com/studio/run/emulator-commandline)。

## 虚拟机访问宿主模拟器

区分宿主机 ADB 服务（5037）与所选模拟器的 ADB 端点（通常为 5555，但以其控制台和 ADB 端口对为准）。先核对虚拟机路由；gvproxy 的宿主机别名可以访问宿主机回环地址。仅在网络确有需要时添加限定范围的端口代理或防火墙规则，不盲目重启共享代理服务。具体检查步骤见[虚拟机网络说明](references/status-and-network.md#从虚拟机访问宿主模拟器)。
