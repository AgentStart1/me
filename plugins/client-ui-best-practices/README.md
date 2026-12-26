# 客户端 UI 最佳实践插件

本可移植插件提供客户端 UI 线程和状态驱动渲染指引。它定义独立于平台的 `Host` 边界，由 Host 管理可观察、可直接用于 UI 的状态和异步业务任务，让功能行为无需 UI 运行时也能测试。

实现或调查 UI 状态、异步更新、生命周期、渲染或响应性时，使用此 skill。Host 约定由 skill 内部应用，用户不必点名要求这种架构。

## 使用项目的独立性

应用本指引得到的是项目自身的 UI 架构，不依赖 AI 插件或其 agent。所需 UI 库、编译器插件和构建插件仍是正常项目依赖。

## 设计与验证

- [Host 约定](skills/client-ui-best-practices/SKILL.md#host-约定)说明功能状态、一次性副作用与订阅。业务任务统一由 Host 启动和管理。轻量协调可复用主线程或事件循环。
- [刷新与取消](skills/client-ui-best-practices/SKILL.md#刷新与取消)区分当前请求取消、后续请求接管与 Host 关闭。示例涵盖 [Android 协程](skills/client-ui-best-practices/references/android-kotlin.md)、[Swift actor](skills/client-ui-best-practices/references/ios-swift.md) 和 [React 订阅](skills/client-ui-best-practices/references/react.md)。[桌面参考](skills/client-ui-best-practices/references/desktop.md)说明事件循环、窗口归属与无障碍验证。
- [验证指引](skills/client-ui-best-practices/SKILL.md#验证)区分 Host 单元测试、框架原生进程内 UI 测试和真实系统交互。

## 审查与实现

Codex 加载可移植 skill。生成的 Claude 包将该 skill 路由给 `client-ui-architecture-reviewer`。父 agent 在编辑或回复前等待最终报告。实现任务由父 agent 根据报告继续完成，明确委派编辑时由审查 agent 在授权范围内执行。

## 安装与开发

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。
