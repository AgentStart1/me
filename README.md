# me

`me` 是一套可移植的 [Agent Plugins](https://agent-plugins.org) 插件，帮助你准备 Android 和 QEMU 测试环境、维护客户端代码与文档，以及查看和分享测试报告或代码差异。

## 安装与更新

从与你使用的客户端对应的发行仓库安装。已有安装的更新与迁移步骤也在那里。

- Codex · [me.codex](https://github.com/storytellerF/me.codex)
- Claude Code · [me.claude](https://github.com/storytellerF/me.claude)

## 选择插件

| 需求 | 插件 |
| --- | --- |
| 准备 Android SDK 和模拟器，查看状态或屏幕 | [Android 模拟器配置](plugins/android-emulator-profile/README.md) |
| 在共享 Android 设备上串行运行测试，查看租约 | [Android 设备锁](plugins/android-device-lock/README.md) |
| 运行桌面或跨环境测试、准备 Docker 后端，查看虚拟机状态和屏幕 | [QEMU 客户机](plugins/qemu-guests/README.md) |
| 实现 Android 列表状态、回收与分页 | [RecyclerView 指引](plugins/recyclerview-best-practice/README.md) |
| 管理客户端 UI 状态、异步行为和生命周期 | [客户端 UI 指引](plugins/client-ui-best-practices/README.md) |
| 查阅代码设计、协作和项目文档规则 | [通用编码实践](plugins/general-coding-practices/README.md) |
| 从已有测试结果生成浏览报告 | [测试报告分享](plugins/report-sharing/README.md) |
| 查看工作区、分支或提交的代码差异 | [代码差异分享](plugins/report-sharing/README.md) |

报告分享插件的两个入口支持本地浏览和可选的 ngrok 分享。QEMU 支持 Linux KVM、Windows WHPX 和 TCG。普通 Linux 主机可直接使用 Docker。虚拟机访问宿主 Android 模拟器时，见[模拟器网络说明](plugins/android-emulator-profile/skills/android-emulator-profile/references/status-and-network.md#从虚拟机访问宿主模拟器)。

旧 Kotlin 插件的迁移步骤见 [Codex 安装说明](https://github.com/storytellerF/me.codex#从-kotlin-编码实践迁移)或 [Claude Code 安装说明](https://github.com/storytellerF/me.claude#从-kotlin-编码实践迁移)。

## 反馈与贡献

可在 [Issues](https://github.com/storytellerF/me/issues) 反馈插件问题，附插件版本及可脱敏复现的步骤。源码构建、验证和发布流程见 [开发指南](DEVELOPMENT.md)。
