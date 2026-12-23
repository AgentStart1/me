---
name: test-report-sharing
description: 将已有测试报告收集为可浏览站点、预览报告或分享报告 URL 时使用。支持 Gradle、Maven 等工具的 JUnit XML 和 HTML 输出。不因运行测试或分析失败就触发。
---

# 测试报告分享

报告请求使用已有测试输出。除非用户同时要求，否则运行测试、诊断失败或修改报告生成流程属于独立任务。

## 使用项目的独立性

读取项目已有 JUnit XML 和 HTML 输出，不让构建或测试调用本 AI 插件的收集、查看或隧道脚本。辅助工具路径、凭据、分享配置和服务状态留在项目外，默认使用报告缓存。标准测试报告或覆盖率 Gradle 插件仍是正常项目依赖。保留用户指定的输出位置；添加项目自有报告生成或持久分享集成必须在请求范围内。

## 报告发现与收集范围

- 所有命令接受 `--project-dir DIR`，默认当前目录。以该目录解析相对输入目录和默认缓存标识。收集、站点组装和服务使用同一项目与输出目录。
- 默认检查 Gradle 的 `build/reports`、`build/test-results` 等位置，以及 Maven 的 `target/surefire-reports` 和 `target/failsafe-reports` 等目录。用重复的 `--test-dir DIR` 增加搜索根，尤其是 Windows 盘符路径。旧式冒号分隔列表按 `--test-dirs`、`TEST_RESULT_DIRS`、`REPORT_DIRS` 的优先级选用。
- 从每个搜索根向下查找至多四层路径，文件名计一层。发现阶段不跟随子目录符号链接。搜索和复制都排除已注册子模块，即使显式指定了子模块根目录。从 Git 仓库收集时需要 Git。旧缓存可能含子模块时使用新输出目录。
- 收集 **HTML 报告**时，以 `index.html` 的父目录为报告根，嵌套的报告根只收集最外层。复制该目录及其资源，输出目录必须在被复制的报告之外。
- 收集 **JUnit XML** 时按 `*-tests.xml` 和 `TEST-*.xml` 发现，重叠搜索根下的同一文件只计一次，不同路径的同名文件分别保留并链接。

## 收集与核对

从目标项目运行，`REPORT_PLUGIN_ROOT` 为会话内解析出的插件绝对路径。

```bash
"${REPORT_PLUGIN_ROOT:?}/scripts/collect-test-results.sh" --project-dir "$PWD" &&
"${REPORT_PLUGIN_ROOT:?}/scripts/start-ngrok.sh" --project-dir "$PWD" --local-only
```

- 收集命令一次发布包含静态站点的完整快照。`generate-report-site.sh` 用于单独组装旧平面缓存或复用完整站点，无需每次重复执行。
- 核对收集输出或本次快照的 `reports/summary.json`。分别报告 HTML 目录数和独立 XML 文件数、实际可用的公开或本地 URL 和警告。无匹配时站点会说明未收集到结果，不能据此认定测试通过。
- 目录循环或复制失败时，不能把失败项目计入结果，也不能把保留的旧快照作为本次结果。

## 预览与公开分享

- 从已安装插件根目录定位脚本，在目标项目中用绝对路径调用。预览或受众不明确时必须传 `--local-only`，只在 `127.0.0.1` 提供站点。
- 只有用户要求公开分享时才省略 `--local-only` 并使用 ngrok。仅有已保存凭据不构成授权。公开前检查专用输出目录中的所有内容，包括旧快照。如果混有未获准分享的内容，改用干净的专用输出目录重新生成。
- 公开隧道需要通过 `NGROK_AUTHTOKEN` 或已保存的配置提供有效凭据。ngrok 缺失、无法启动或认证失败时，确认回环服务仍可用，说明原因并返回实际本地 URL。不自动安装 ngrok，不声称支持匿名免费访问。
- URL 使用期间保持启动器运行。停止时只清理本次启动的服务和隧道，保留已有服务。只有服务和读取者都已结束，才能清理专用报告缓存。

## 运行时与配置

按生成命令打印的路径核对本次快照。读取当前发布版本时，用输出目录下 `current.json` 的 `generation` 定位 `generations/<id>/`。

所有入口使用 Python 3.10+ 标准库，无需 GNU 文本工具或 jq。每个 Bash 入口都有同名 `.py`，可直接通过 Python 调用。显式相对 `--output-dir` 和 `REPORT_OUTPUT_DIR` 均以原调用目录解析，不改变调用者工作目录。解释器、端口和缓存默认值见 [README 配置表](../../README.md#配置)。

索引使用随包的 `templates/report-site.html` 与 `templates/style.css`。
