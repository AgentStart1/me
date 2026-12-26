# 仓库维护规则

本仓库是 `me` 插件集合及其可移植 agent 提示词的权威来源。构建入口、专题和验证命令见 [开发指南](DEVELOPMENT.md)。

## 可移植源码与生成包

- 插件身份与版本只在 `plugins/*/plugin.json` 维护，遵循 Agent Plugins 1.0.0。客户端元数据放在 `extensions.com.openai.codex` 与 `extensions.com.anthropic.claude`。
- 保持源 skill frontmatter 可移植。Claude 路由写入 `extensions.com.anthropic.claude.skillFrontmatter`，仅在生成 Claude skill 时注入。Codex skill 保持源文件原样。
- 可复用 agent 提示词放在插件根目录的 `agents/*.md`。Claude agent frontmatter 仅用 `name`、`description`、`model`、`effort`，避免把安装插件描述成自动安装 agent。
- 源码变更后按 [发行包验证](DEVELOPMENT.md#构建与验证发行包)检查可移植源码和两个客户端生成包。检查相关 skill 副本、清单、市场和安装行为，Codex 专用检查仅在生成的 Codex 包运行。生成前确认输出位置，保留无关内容。
- 只有 [发行同步工作流](.github/workflows/sync-client-distributions.yml) 可以向 `me.codex` 和 `me.claude` 提交、推送及发起生成变更 PR。同步发布后，告知用户更新方式及何时开启新的 Codex 对话。

## 文档与版本

- 插件 `README.md` 面向使用者，只介绍各项 skill 的用途、适用场景和入口。安装与迁移说明归客户端发行文档，构建和维护步骤归开发文档。
- skill 的 `description` 只写适用任务、触发条件和必要的排除条件。具体实现、执行策略、安全约束和操作步骤放在正文或参考文档中。省略不影响触发判断的工具、框架和示例场景。
- `SKILL.md` 写适用条件、判断规则、操作与验证要求。参数表、平台细节、示例和排障步骤按需放到该 skill 的 `references/`，从使用位置链接。
- `agents/*.md` 写委派范围、权限边界、需要核对的风险和交付结果。保留关键约束，不要求再次加载 skill，也不复制整套操作手册。
- agent 直接完成受委派的修改和验证，包括授权范围内的文档和规则文件维护。仅要求审查时不修改文件。向父 agent 报告结果、未完成事项和需要决策的分歧，不在子 agent 提示词中规定父 agent 的调度、等待或回复时机。
- 每个 skill 必须能独立使用。`SKILL.md`、配套参考和关联 agent 提示词不得点名、链接或要求使用其他 skill，即使它们同属一个插件。
- 按只启用当前 skill 的情形检查规则和示例。不得假定项目采用其他 skill 特有的架构，也不得依赖仅在其他 skill 中定义的术语或示例对象。在当前 skill 或其自有参考中说明必要的判断条件、职责和示例输入。
- 修改 skill 或 agent 时，核对其 `SKILL.md`、插件 README 和适用的引用。已有说明仍准确时无需更新入口。按需提取专题，参阅 [项目文档与规则](plugins/general-coding-practices/skills/project-docs-and-rules/SKILL.md)。
- 插件版本格式为 `MAJOR.MINOR.PATCH-YYYYMMDDHHMMSS`。生成清单版本与源清单一致。每个 PR 的语义版本最多升级一次，后续修改可刷新时间后缀。

## 使用项目的独立性与隐私

- 每个操作用户项目的 skill 都自行说明适用的独立性边界，agent 提示词与 skill 一致。项目文档保留标准命令、端点及 Gradle、Appium 等实际依赖。AI 插件的实现与编排留在插件仓库，用户明确要求的集成按授权范围记录。
- 提示词和示例保持通用，避免将原始账户对话、机密或个人标识复制到本仓库。
