# Android 模拟器配置插件

本插件在本地及适合 Docker 的环境中，通过配置文件创建 Android Virtual Device 并启动模拟器。

可以直接要求为 Android 运行或测试准备、启动模拟器，或查看状态和屏幕，无需指定配置文件或安装脚本。skill 检查设备和 API 要求，优先复用合适的模拟器或 AVD，再考虑新建。仅编辑 Android 代码不需要准备模拟器，状态查询保持只读。

## 使用项目的独立性

SDK 和 AVD 准备留在操作者环境。使用插件的项目保留标准 Android 工具要求和测试命令，不依赖 AI 插件安装或私有配置；正常 Android 构建插件仍受支持。

## 选择入口

从已安装插件根目录定位以下脚本。具体顺序见[环境选择与运行流程](skills/android-emulator-profile/SKILL.md#运行与测试)。

| 任务 | 随包入口 | 运行条件 |
| --- | --- | --- |
| 查看状态 | `android_emulator_status` 或 `scripts/emulator_status.py` | MCP Apps 面板或 Python 3 命令行，设备探测需要 adb |
| 查看屏幕 | Android Emulators 面板的 **Capture screen** | 支持 MCP Apps 的宿主应用和已连接模拟器 |
| 启动已有 AVD | `scripts/start-avd.py` 或 `scripts/start-avd.sh` | Python 3.10+ 和 Android Emulator，Shell 入口另需 Bash |
| 创建 AVD | `scripts/create-avd.sh` | Bash 4.3+、GNU 兼容工具、Python 3.10+ 和 Android SDK 命令行工具 |
| 准备 SDK | `scripts/install-sdk.sh` | Bash 4.3+、GNU 兼容工具、Python 3.10+，下载时使用 curl 或 wget |

创建和安装入口会调用 `scripts/accept-sdk-licenses.sh` 接受 SDK 许可，创建时可能下载系统镜像。不要用它们查询状态。手机、平板、桌面、TV 和手表的随包配置见[配置与控制器](skills/android-emulator-profile/references/profile-controller.md)。

启动器可能更新 AVD 的 `config.ini`。使用自定义路径时，先[核对名称与目录](skills/android-emulator-profile/SKILL.md#启动已有-avd)。调整已有或自定义 userdata 大小需要显式擦除许可，不能作为默认操作。启动冲突或中断时，先[检查锁与进程归属](skills/android-emulator-profile/references/profile-controller.md#启动保护与恢复)，不要删除原生锁。

普通设备管理请参考当前 [Android CLI 指引](https://developer.android.com/studio/run/emulator-commandline)。随包脚本继续用于配置文件流程；核对已安装模拟器的参数，不假定每个 SDK 版本都支持相同选项。

## Android Emulators 状态面板

在支持 MCP Apps 的宿主应用全局侧栏或对话标签页打开 **Android Emulators**，或调用 `android_emulator_status`。只读面板列出已配置 AVD 和已连接模拟器，包括启动就绪状态、序列号、Android 和 API 版本、ABI、配置内存及分辨率。支持过滤、手动刷新，以及可见时每十秒自动刷新。探测失败保持未知或不可用。未观察到 ADB 连接的已配置 AVD 标记为断开连接，不代表其进程已停止。

已启动的模拟器可使用 **Capture screen**。每次点击以明确序列号调用仅供应用使用的 `android_emulator_screenshot`，通过 `adb exec-out screencap -p` 捕获一张 PNG。刷新不会截屏，不在设备保存截图，也拒绝真实手机。关闭预览即丢弃显示图像。面板不会启动、停止、重置或解锁模拟器。

安装 [uv](https://docs.astral.sh/uv/)，让 ADB 在 MCP 服务所在环境可用。兼容宿主应用会根据清单自动注册本地 stdio 服务。手动排查时按需选择一条命令。

```bash
# 手动启动本地 MCP 服务
uv run --script scripts/status-server.py

# 宿主应用无法呈现 MCP Apps 时直接读取 JSON
python3 scripts/emulator_status.py
```

ADB 查找依次考虑 `ANDROID_ADB_COMMAND`、PATH、`ANDROID_HOME`、`ANDROID_SDK_ROOT` 和 `~/android-sdk`。常用 ADB 服务环境变量仍可用；调用 ADB 可能启动本地服务。AVD 清单优先使用 `ANDROID_AVD_HOME` 或 `ANDROID_USER_HOME`，回退到 `~/.android/avd`。只读取已有 `.ini`，不执行配置文件或重写配置。TCP 连接的模拟器通过 Android QEMU 属性识别；离线 TCP 设备无法确认为模拟器。未匹配或离线的模拟器实例会阻止将未知本地 AVD 报告为断开连接。

原生呈现要求支持 MCP Apps 和 OpenAI 对话入口。这是本地 MCP 服务，不是已部署的远程 ChatGPT 应用。共享 UI 构建与验证见[状态面板开发说明](https://github.com/storytellerF/me/blob/main/scripts/android-status/README.md)。

## 从虚拟机访问宿主模拟器

先选择路由和目标。宿主 ADB 服务通常使用 5037；每个模拟器有自己的控制台、ADB 端口对，常见为 5554/5555。使用所选模拟器的实测端点，不假定所有设备都是 5555。gvproxy 客户机宿主别名 `192.168.127.254` 可访问宿主回环，添加 Windows 代理前先检查现有路由。其他隔离虚拟网络可能需要限定范围的代理或防火墙规则。只有确认需要端口代理时，才在宿主使用适用地址和端口。以下示例假定所选 ADB 端点为 5555，虚拟机子网为 `192.168.80.0/24`，宿主接口为 `192.168.80.1`：

```powershell
netsh interface portproxy add v4tov4 listenaddress=192.168.80.1 listenport=5555 connectaddress=127.0.0.1 connectport=5555
netsh advfirewall firewall add rule name="Android Emulator ADB 5555" dir=in action=allow protocol=TCP localport=5555 remoteip=192.168.80.0/24
```

确认端口代理条目存在：

```shell
netsh interface portproxy show all
```

确认宿主机正在监听：

```shell
netstat -ano | findstr "192.168.80.1:5555"
```

未监听时，检查接口地址、端口归属、代理条目和 IP Helper 服务状态。重启该服务会中断其他端口代理，应使用已安排的维护窗口，不采用一概停止、重启的变通处理。

## 安装与开发

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。

从 `me` 源码检出目录运行以下离线回归测试。测试依赖仓库辅助工具，其中 `test-start-avd-docker.py` 使用模拟的 `emulator` 和 `adb` 命令，不启动 Docker 或真实模拟器。

```bash
python plugins/android-emulator-profile/tests/test-install-sdk.py
python plugins/android-emulator-profile/tests/test-start-avd-docker.py
python plugins/android-emulator-profile/tests/test-profile-controller.py
python plugins/android-emulator-profile/tests/test-command-tree.py
```

运行前提和覆盖范围见[模拟器配置控制器](https://github.com/storytellerF/me/blob/main/docs/testing.md#模拟器配置控制器)。
