# 模拟器状态与连接排查

以下脚本路径相对于已安装插件内的 `android-emulator-profile/` 目录。

## 状态与屏幕预览

在支持 MCP Apps 的宿主应用全局侧栏打开 **Android Emulators**，或调用 `android_emulator_status`。只读面板列出已配置 AVD 和已连接模拟器，包括启动就绪状态、序列号、Android 和 API 版本、ABI、配置内存及分辨率。支持过滤、手动刷新，以及可见时每十秒自动刷新。探测失败保持未知或不可用。面板显示断开连接仅表示未观察到 ADB 连接，不能据此判断进程已停止。

已启动的模拟器可使用 **Capture screen**。每次点击以明确序列号调用仅供应用使用的 `android_emulator_screenshot`，通过 `adb exec-out screencap -p` 捕获一张 PNG。刷新不会截屏，不在设备保存截图，也拒绝真实手机。关闭预览即丢弃显示图像。面板不会启动、停止、重置或解锁模拟器。

## 本地运行环境

安装 Node.js 22.18+，让 ADB 在 MCP 服务所在环境可用。兼容宿主应用会根据清单自动注册本地 stdio 服务。手动排查时按需选择一条命令。

```bash
# 手动启动本地 MCP 服务
node ../android-tools.mjs android-emulator-profile serve

# 宿主应用无法呈现 MCP Apps 时直接读取 JSON
node ../android-tools.mjs android-emulator-profile status
```

ADB 查找依次考虑 `ANDROID_ADB_COMMAND`、PATH、`ANDROID_HOME`、`ANDROID_SDK_ROOT` 和 `~/android-sdk`。常用 ADB 服务环境变量仍可用。调用 ADB 可能启动本地服务。AVD 清单优先使用 `ANDROID_AVD_HOME` 或 `ANDROID_USER_HOME`，回退到 `~/.android/avd`。只读取已有 `.ini`，不执行配置文件或重写配置。

TCP 连接的模拟器通过 Android QEMU 属性识别。离线 TCP 设备无法确认为模拟器，不参与以下判断。对未匹配到运行实例的本地 AVD，若 ADB 不可用、设备枚举有警告或已识别的模拟器缺少 AVD 名称，则显示 `unknown`，否则显示 `disconnected`。

## 从虚拟机访问宿主模拟器

宿主 ADB 服务通常使用 5037。每个模拟器有自己的控制台、ADB 端口对，常见为 5554/5555。使用所选模拟器的实测端点，不假定所有设备都是 5555。

gvproxy 客户机宿主别名 `192.168.127.254` 可访问宿主回环，添加 Windows 代理前先检查现有路由。其他隔离虚拟网络可能需要限定范围的代理或防火墙规则。只有确认需要端口代理时，才在宿主使用适用地址和端口。以下示例假定所选 ADB 端点为 5555，虚拟机子网为 `192.168.80.0/24`，宿主接口为 `192.168.80.1`。

```powershell
netsh interface portproxy add v4tov4 listenaddress=192.168.80.1 listenport=5555 connectaddress=127.0.0.1 connectport=5555
netsh advfirewall firewall add rule name="Android Emulator ADB 5555" dir=in action=allow protocol=TCP localport=5555 remoteip=192.168.80.0/24
```

检查端口代理条目。

```shell
netsh interface portproxy show all
```

检查宿主机是否正在监听。

```shell
netstat -ano | findstr "192.168.80.1:5555"
```

未监听时，检查接口地址、端口归属、代理条目和 IP Helper 服务状态。重启该服务会中断其他端口代理，应使用已安排的维护窗口，不采用一概停止、重启的变通处理。
