---
name: diff-sharing
description: 用户需要可浏览的 HTML 代码差异报告，或预览、分享分支、PR、提交及工作区变更的 URL 时使用。没有报告、预览或分享请求的普通 Git 查看、代码审查和补丁编辑不触发。
---

# 代码差异分享

预览或分享测试报告时，若可用，使用 `test-report-sharing`。本 skill 生成差异站点；普通代码查看或审查无需启动报告服务。

## 使用项目的独立性

通过外部定位的辅助工具和插件报告缓存渲染、提供差异。不能仅为分享差异就修改项目构建、CI、依赖或文档，内置辅助工具，或添加 AI 插件命令。隧道凭据和进程状态留在项目外。用户明确要求时，可以添加项目自有文档、报告产物或持久集成；正常 Git 和构建插件依赖不受影响。

## 确定比较范围

从目标仓库检查用户指定的基准、目标和是否包含未提交变更。基准默认 `main`。从子目录运行时，比较、统计和默认缓存标识均使用 Git 仓库根目录。

- 比较**工作区**时默认使用 `GIT_INCLUDE_UNCOMMITTED=true`，比较基准与当前工作区，包含已暂存和未暂存的差异，未跟踪的新文件不自动纳入。此模式忽略 `--compare-ref` 和 `GIT_COMPARE_REF`。
- 只比较分支、PR 或提交的**已提交历史**时，显式设置 `GIT_INCLUDE_UNCOMMITTED=false`。将基准与目标解析为本地可用的 Git 引用，按 `base...compare` 生成从共同祖先到目标的差异。目标默认 `HEAD`。若用户需要的范围与三点比较不同，明确说明限制，不将三点比较当作两个端点的直接比较。
- Git 或所需引用不可用时报告失败，不改用其他历史。统计、Git 补丁与 Difftastic 都排除子模块变更，删除侧保持为空，不用工作区同名文件填补。

## 生成与核对

示例从目标仓库运行。`DIFF_PLUGIN_ROOT` 为会话内解析出的插件绝对路径。以下示例只比较已提交历史，按实际需要选择模式和引用。

```bash
GIT_INCLUDE_UNCOMMITTED=false "${DIFF_PLUGIN_ROOT:?}/scripts/generate-diff-report.sh" \
  --base-ref main --compare-ref HEAD &&
"${DIFF_PLUGIN_ROOT:?}/scripts/start-ngrok.sh" --local-only
```

- 生成命令已经组装并发布完整静态站点。失败时保留旧快照，不能把旧报告当成本次结果。`generate-diff-site.sh` 用于单独组装旧平面缓存或复用完整站点，无需每次重复执行。
- 检查本次快照的 `diff/stats.json`，核对基准、比较目标、变更文件数和增删行数。历史比较不得混入工作区内容。
- `difftastic_status` 为 `ready` 时默认使用 Difftastic，保留 Git diff 选项。缺少 `difft` 或渲染失败时默认使用 Git diff，明确说明原因，不自动安装。
- 保留 Difftastic 的行内和并排布局切换、新旧源码上下文及变更结构片段的强调显示。
- 返回实际可用的公开或本地 URL、比较范围、默认渲染器、差异统计和警告。

## 预览与公开分享

- 从已安装插件根目录定位脚本，在目标项目中用绝对路径调用。预览或受众不明确时必须传 `--local-only`，只在 `127.0.0.1` 提供站点。
- 只有用户要求公开分享时才省略 `--local-only` 并使用 ngrok。仅有已保存凭据不构成授权。公开前检查专用输出目录中的所有内容，包括旧快照。如果混有未获准分享的内容，改用干净的专用输出目录重新生成。
- 公开隧道需要通过 `NGROK_AUTHTOKEN` 或已保存的配置提供有效凭据。ngrok 缺失、无法启动或认证失败时，确认回环服务仍可用，说明原因并返回实际本地 URL。不自动安装 ngrok，不声称支持匿名免费访问。
- URL 使用期间保持启动器运行。停止时只清理本次启动的服务和隧道，保留已有服务。只有服务和读取者都已结束，才能清理专用报告缓存。

## 运行时与配置

按生成命令打印的路径核对本次快照。读取当前发布版本时，用输出目录下 `current.json` 的 `generation` 定位 `generations/<id>/`。

所有入口使用 Python 3.10+ 标准库，无需 GNU 文本工具或 jq。每个 Bash 入口都有同名 `.py`，可直接通过 Python 调用。显式相对 `--output-dir` 和 `REPORT_OUTPUT_DIR` 均以原调用目录解析，不改变调用者工作目录。解释器、端口和缓存默认值见 [README 配置表](../../README.md#配置)。

差异页和结构化内容使用随包的 `templates/diff-report.html`、`templates/diff-report.css` 和 `templates/difftastic-content.html`。
