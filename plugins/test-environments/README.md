# 测试环境

- [Android 模拟器指引](skills/android-emulator-profile/SKILL.md)用于准备 SDK、选择或创建 AVD、启动模拟器和检查就绪状态。支持在本地及 Docker 环境中运行，也能查看模拟器清单与屏幕预览、更新模拟器配置工具。

- [虚拟机连接排查](skills/android-emulator-profile/references/status-and-network.md#从虚拟机访问宿主模拟器)涵盖 ADB 端点、宿主路由和端口转发。

- [Android 设备锁](skills/android-device-lock/SKILL.md)协调多个项目和测试框架对同一台 Android 真机或模拟器的访问，避免测试相互干扰，也能更新租约工具。使用 [Device Leases 面板](skills/android-device-lock/references/device-leases.md)查看设备占用、当前任务和剩余租期。

- [QEMU 客户机管理与测试](skills/qemu-guests/SKILL.md)用于在 Ubuntu、Windows 或 Intel macOS 客户机中运行桌面和跨环境测试。支持复用、克隆和安装工作虚拟机，执行 Ubuntu 原生测试或连接 Appium，也可为 Docker 和 Testcontainers 测试准备独立的 Alpine 后端。

  VM & Containers 面板可查看虚拟机、容器和资源状态，以及支持图形捕获的客户机实时只读屏幕。
