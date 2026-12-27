# 开发指南

## 本地起步

在源仓库根目录使用 Python 3.10+ 和 Bash。Windows 的 Shell 验证使用 Git Bash，可用 `BASH_TEST_BINARY` 指定可执行文件。用以下命令安装包验证依赖。

```bash
python -m pip install -r scripts/requirements-validation.txt
```

根据改动选择构建与验证。改技能、agent、清单、发行模板或打包脚本时，生成并检查两个客户端发行包。

## 构建与验证发行包

使用 Bash 在源码树以外创建隔离输出。打包器要求输出目录分别命名为 `me.codex` 和 `me.claude`。

```bash
package_output="$(mktemp -d)"
bash scripts/build-codex-plugin-package.sh --all --output-dir "$package_output/me.codex"
bash scripts/build-claude-plugin-package.sh --all --output-dir "$package_output/me.claude"
python scripts/validate-plugin-packages.py --client codex "$package_output/me.codex"
python scripts/validate-plugin-packages.py --client claude "$package_output/me.claude"
```

省略 `--output-dir` 时使用源码目录相邻的检出目录。打包会替换其中的 `plugins/`、市场目录和 README，执行前检查现有内容。用隔离输出验证时，可保留相邻检出目录供其他工作使用。

打包脚本改动另运行 `python tests/test-build-plugin-cli.py` 和 `python tests/test-plugin-packages.py`。CLI 套件覆盖帮助、参数与分派，包套件覆盖资源、路由、重新生成、清理和路径保护。纯提示词改动的检查覆盖可移植源码、生成包与相对链接，模型行为需要单独验证。

## 按模块查阅

| 改动范围 | 验证与约定 |
| --- | --- |
| 报告生成、差异站点、快照及分享控制器 | [报告分享开发](docs/report-sharing.md) |
| CI、Shell、跨平台测试夹具和设备控制器 | [验证与持续集成](docs/testing.md) |
| QEMU 测试环境、端口池、VM 生命周期及原生验收 | [QEMU 开发指南](plugins/test-environments/qemu-guests/DEVELOPMENT.md) |
| 文档与 AI 工作规则 | [项目文档与规则](plugins/general-coding-practices/skills/project-docs-and-rules/SKILL.md) · [仓库维护规则](AGENTS.md) |
| 跨语言代码设计与 Kotlin 参考 | [代码设计指引](plugins/general-coding-practices/skills/code-design-rules/SKILL.md) |

## Shell 边界回归测试

运行前提、命令和回归覆盖见 [Shell 边界回归测试](docs/testing.md#shell-边界回归测试)。

## 虚拟机生命周期与状态控制器

阶段转换、进程归属与验收命令见 [QEMU 状态控制器](plugins/test-environments/qemu-guests/DEVELOPMENT.md#虚拟机生命周期与状态控制器)。

## 可移植源码与客户端生成

`plugins/*/plugin.json` 是插件身份和版本的权威来源，遵循 Agent Plugins 1.0.0。客户端元数据写在相应的 `extensions` 节点。Claude 路由在生成时注入 skill frontmatter，Codex skill 原样复制。可移植 agent 提示词放在所属插件的 `agents/` 目录。按 [仓库维护规则](AGENTS.md) 核对客户端字段、版本和生成边界。

编辑客户端用户安装或更新说明时，维护 [Codex README 模板](scripts/templates/codex-readme.md.template) 或 [Claude README 模板](scripts/templates/claude-readme.md.template)。生成脚本负责复制模板。

## 发行同步

[发行同步工作流](.github/workflows/sync-client-distributions.yml) 在源仓库 `main` 变更或手动触发后，为 Codex 和 Claude 发行仓库分别创建或更新同步 PR。`UPSTREAM_GITHUB_TOKEN` 需要对两个目标仓库有写入和 PR 权限。目标 PR 合入后，用户可按相应发行 README 更新插件。Codex 更新后需要开启新对话加载新版 skill。

`scripts/render-sync-pr.py` 使用 `scripts/templates/sync-pr.md.template` 渲染源提交主题、插件版本变化、生成差异、已完成检查及源码和运行链接。渲染发生在生成同步提交之后，以该提交的父版本为比较基准。

## 使用项目的集成规则

共享边界见 [项目协作规则](plugins/general-coding-practices/skills/project-collaboration-rules/SKILL.md)。使用者的项目继续声明实际运行依赖。面向项目的 skill 应自包含其领域边界，相关 agent 遵循同一份规则。
