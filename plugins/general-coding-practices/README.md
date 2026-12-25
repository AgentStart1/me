# 通用编码实践插件

本插件提供项目协作、代码设计和文档维护规则。三个 skill 可以分别启用。下表按任务列出各项指引，使用时以已启用的 skill 为准。

## 使用项目的独立性

使用插件的项目应能在未安装本助手插件时运行标准项目命令。Gradle 插件、Appium 驱动或扩展及所需库仍属于普通项目依赖。助手安装路径、编排信息及私有配置留在操作者环境。用户明确要求集成时，仅在获准范围内记录。

## 按任务选择指引

| 任务 | 从这里开始 |
| --- | --- |
| 实现、调试、审查和维护 | [项目协作规则](skills/project-collaboration-rules/SKILL.md)涵盖隐私、内容生成、依赖、命名、兼容性和注释。排查缺陷时[先找根因，再修复](skills/project-collaboration-rules/SKILL.md#先找根因再修复)，按[诊断日志](skills/project-collaboration-rules/references/logging.md)记录必要信息。 |
| 设计接口、资源生命周期、异步任务和状态模型 | 从[代码设计指引](#代码设计指引)进入通用规则及对应平台参考。 |
| 编写、迁移、审查测试或验证变更 | [按行为选择测试层级](skills/project-collaboration-rules/references/testing-and-verification.md#按行为选择测试层级)，核对名称、断言和用例职责。迁移时保留输入矩阵、失败路径和平台覆盖。按[执行与报告](skills/project-collaboration-rules/references/testing-and-verification.md#执行与报告)运行相关测试、格式化、lint、静态分析和构建检查。 |
| 维护文档、AI 工作指引或已记录的行为和流程 | 按[项目文档与规则](skills/project-docs-and-rules/SKILL.md)核对受影响的入口与专题。整理重复指引或迁移旧指令时，查阅[文档结构参考](skills/project-docs-and-rules/references/documentation-structure.md)。 |

仅调整内部实现且现有说明仍准确时，无需修改文档。文档语言遵循用户明确要求。没有明确要求时，已有文档沿用主要语言和多语言分工，新文档默认使用当前对话语言。采用自然、准确的技术表达。

源码提供可移植的[文档维护 agent 提示词](https://github.com/storytellerF/me/blob/main/plugins/general-coding-practices/agents/documentation-and-rules-maintainer.md)。Claude 发行包将 `project-docs-and-rules` 路由到该 agent。Codex 发行包直接使用源 skill。发生委派时，父 agent 必须等到所需的最终报告后，才能执行依赖工作或给出最终回复。

## 代码设计指引

[代码设计规则](skills/code-design-rules/SKILL.md) 说明何时用顶层函数、何时用类封装字段，以及如何由对象管理资源并决定何时接受请求。设计异步接口时，先确定[谁负责终止任务](skills/code-design-rules/SKILL.md#任务归属与结构化并发)。

优先通过平台原生机制管理资源。需要从同步回调触发异步收尾时，各平台的资源读取示例展示了如何[分开发起关闭与等待完成](skills/code-design-rules/SKILL.md#发起关闭与等待完成)。按项目查阅对应的示例、状态类型、文档规范和验证实践。

[Kotlin / Android](skills/code-design-rules/references/kotlin.md#任务归属与取消) · [Swift](skills/code-design-rules/references/swift.md#任务归属与取消) · [TypeScript / JavaScript](skills/code-design-rules/references/typescript-javascript.md#任务归属与取消) · [Python / asyncio](skills/code-design-rules/references/python.md#任务归属与取消) · [Rust / Tokio](skills/code-design-rules/references/rust.md#任务归属与取消) · [C# / .NET](skills/code-design-rules/references/csharp.md#任务归属与取消)

此插件取代 `kotlin-coding-practices` 及其 `kotlin-project-rules` skill。更新插件市场后，安装或更新 `general-coding-practices`，并通过客户端插件管理器移除已停用的 Kotlin 插件。显式 skill 引用改为 `code-design-rules`。Kotlin 协程、密封状态和 KDoc 指引保留在 Kotlin 参考中。安装同步后的更新后，开启新的 Codex 对话。

## 安装与开发

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。
