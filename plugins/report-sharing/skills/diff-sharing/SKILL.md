---
name: diff-sharing
description: 用户要求为 Git 分支、PR、提交或工作区变更生成可浏览的 HTML 差异报告，或需要预览、分享这些代码差异的 URL 时使用。仅查看 Git 记录、审查代码或编辑补丁时不触发。
---

# 代码差异分享

只处理用户请求的 Git 代码差异站点。用户仅要求预览或分享测试报告时，不生成差异报告，也不启动差异站点服务。

## 使用项目的独立性

通过外部定位的辅助工具和插件报告缓存渲染、提供差异。不能仅为分享差异就修改项目构建、CI、依赖或文档，内置辅助工具，或添加 AI 插件命令。隧道凭据和进程状态留在项目外。用户明确要求时，可以添加项目自有文档、报告产物或持久集成；正常 Git 和构建插件依赖不受影响。

## 确定比较范围

从目标仓库检查用户指定的基准、目标和是否包含未提交变更。基准默认 `main`。从子目录运行时，比较、统计和默认缓存标识均使用 Git 仓库根目录。

- 比较**工作区**时默认使用 `GIT_INCLUDE_UNCOMMITTED=true`，比较基准与当前工作区，包含已暂存和未暂存的差异，未跟踪的新文件不自动纳入。此模式忽略 `--compare-ref` 和 `GIT_COMPARE_REF`。
- 只比较分支、PR 或提交的**已提交历史**时，显式设置 `GIT_INCLUDE_UNCOMMITTED=false`。将基准与目标解析为本地可用的 Git 引用，按 `base...compare` 生成从共同祖先到目标的差异。目标默认 `HEAD`。若用户需要的范围与三点比较不同，明确说明限制，不将三点比较当作两个端点的直接比较。
- Git 或所需引用不可用时报告失败，不改用其他历史。统计、Git 补丁与 Difftastic 都排除子模块变更，删除侧保持为空，不用工作区同名文件填补。

## 生成与核对

每次生成自动创建独立快照。生成、预览和分享使用同一输出根目录（`--output-dir` 或 `REPORT_OUTPUT_DIR`）。确保旧版服务或其他服务无法直接公开输出根目录及其同级暂存目录。更换用户指定位置前先确认。

从目标仓库用绝对路径调用已安装插件的脚本。`DIFF_PLUGIN_ROOT` 仅在本会话中指向插件根目录。

```bash
GIT_INCLUDE_UNCOMMITTED=false "${DIFF_PLUGIN_ROOT:?}/diff-sharing/scripts/generate-diff-report.sh" \
  --base-ref main --compare-ref HEAD
```

- 生成命令一次发布完整站点。失败时不启动服务，也不把保留的旧快照当作本次结果。
- 按命令打印的快照路径检查 `diff/stats.json`，核对基准、目标、变更文件数和增删行数。历史比较不得混入工作区内容。
- `difftastic_status` 为 `ready` 时默认用 Difftastic，保留 Git diff 选项。缺少 `difft` 或渲染失败时回退到 Git diff，说明原因，不自动安装。修改渲染时保留[页面布局和上下文](references/report-runtime.md#差异展示)。
- 返回本次快照的 `diff/index.html` 路径、比较范围、默认渲染器、差异统计和警告。

## 预览与公开分享

仅生成时不启动服务。用户需要预览或分享时，先核对本次快照。本地预览或受众不明确时必须传 `--local-only`，只在 `127.0.0.1` 提供站点。

```bash
"${DIFF_PLUGIN_ROOT:?}/diff-sharing/scripts/start-ngrok.sh" --local-only
```

- 本地预览在每次生成成功后自动切换。旧平面缓存先用 `generate-diff-site.sh` 生成快照。
- 只有用户明确要求公开时，核对本次快照的全部内容及授权范围，再将上例的 `--local-only` 换成 `--generation <id>`。从本次命令打印的 `generations/<id>/` 路径取 ID。保存凭据不构成授权。
- 已有公开分享时，从同一输出目录运行上例命令，将 `--local-only` 换成 `--session <session> --switch-to <id>`。使用启动器打印的 `Share session`，仅在新快照完成、核对并获准公开后切换。仅本地生成时不切换公开分享。
- 若提示 `Snapshot switch unconfirmed`，指针已写入，先重新访问分享根地址，核对重定向的快照 ID。无法核实时报告切换结果未确认，不假定仍是旧版，也不自动回滚。
- 公开隧道需要通过 `NGROK_AUTHTOKEN` 或已保存的配置提供有效凭据。ngrok 缺失、无法启动或认证失败时，说明原因并确认回环服务仍可用。不自动安装 ngrok，不声称支持匿名免费访问。
- 核实页面对应本次快照后返回服务根 URL，回退时返回本地地址。使用期间保持启动器运行。停止时只清理本次启动的服务和隧道，保留已有服务。只有服务和读取者都已结束，才能清理专用报告缓存。

## 运行时与配置

查看当前版本时，按输出目录中 `current.json` 的 `generation` 定位 `generations/<id>/`。`generate-diff-site.sh` 可单独组装旧平面缓存或复用完整站点，无需重复执行。

各 Bash 入口均可换用同名 `.py`。Python 3.10+ 脚本使用标准库，无需 GNU 文本工具或 jq。相对 `--output-dir` 和 `REPORT_OUTPUT_DIR` 均以原调用目录解析，不改变工作目录。解释器、端口和缓存默认值见[运行配置](references/report-runtime.md#配置)。
