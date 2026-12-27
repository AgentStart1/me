# me

`me` 是一套可移植的 [Agent Plugins](https://agent-plugins.org) 插件，帮助你准备 Android 和 QEMU 测试环境、维护客户端代码与文档，以及查看和分享测试报告或代码差异。

## 安装与更新

从与你使用的客户端对应的发行仓库安装。已有安装的更新与迁移步骤也在那里。

- Codex · [me.codex](https://github.com/storytellerF/me.codex)
- Claude Code · [me.claude](https://github.com/storytellerF/me.claude)

## 选择插件

| 插件 | 适用场景 |
| --- | --- |
| [测试环境](plugins/test-environments/README.md) | 准备 Android SDK 和模拟器、管理设备租约、运行 QEMU 或 Docker 测试，查看设备和虚拟机状态 |
| [客户端 UI 最佳实践](plugins/client-ui-best-practices/README.md) | 管理 UI 状态、异步行为与生命周期，处理 RecyclerView 绑定、回收、分页和前插 |
| [通用编码实践](plugins/general-coding-practices/README.md) | 查阅代码设计、协作和项目文档规则 |
| [报告分享](plugins/report-sharing/README.md) | 浏览已有测试结果，查看工作区、分支或提交的代码差异 |

报告分享插件的两个入口支持本地浏览和可选的 ngrok 分享。QEMU 支持 Linux KVM、Windows WHPX 和 TCG。普通 Linux 主机可直接使用 Docker。虚拟机访问宿主 Android 模拟器时，见[模拟器网络说明](plugins/test-environments/skills/android-emulator-profile/references/status-and-network.md#从虚拟机访问宿主模拟器)。

旧 Kotlin 插件的迁移步骤见 [Codex 安装说明](https://github.com/storytellerF/me.codex#从-kotlin-编码实践迁移)或 [Claude Code 安装说明](https://github.com/storytellerF/me.claude#从-kotlin-编码实践迁移)。

## 反馈与贡献

可在 [Issues](https://github.com/storytellerF/me/issues) 反馈插件问题，附插件版本及可脱敏复现的步骤。源码构建、验证和发布流程见 [开发指南](DEVELOPMENT.md)。
