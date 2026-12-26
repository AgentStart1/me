---
name: test-report-sharing
description: 将已有测试报告收集为可浏览站点、预览报告或分享报告 URL 时使用。支持 Gradle、Maven 等工具的 JUnit XML 和 HTML 输出。不因运行测试或分析失败就触发。
---

# 测试报告分享

报告请求使用已有测试输出。除非用户同时要求，否则运行测试、诊断失败或修改报告生成流程属于独立任务。

## 使用项目的独立性

读取项目已有 JUnit XML 和 HTML 输出，不让构建或测试调用本 AI 插件的收集、查看或隧道脚本。辅助工具路径、凭据、分享配置和服务状态留在项目外，默认使用报告缓存。标准测试报告或覆盖率 Gradle 插件仍是正常项目依赖。保留用户指定的输出位置；添加项目自有报告生成或持久分享集成必须在请求范围内。

## 报告发现与收集范围

- 所有命令接受 `--project-dir DIR`，默认当前目录。以该目录解析相对输入目录和默认缓存标识。收集、站点组装和服务使用同一项目与输出目录（`--output-dir` 或 `REPORT_OUTPUT_DIR`）。
- 默认检查 Gradle 的 `build/reports`、`build/test-results` 等位置，以及 Maven 的 `target/surefire-reports` 和 `target/failsafe-reports` 等目录。用重复的 `--test-dir DIR` 增加搜索根，尤其是 Windows 盘符路径。旧式冒号分隔列表按 `--test-dirs`、`TEST_RESULT_DIRS`、`REPORT_DIRS` 的优先级选用。
- 从每个搜索根向下查找至多四层路径，文件名计一层。发现阶段不跟随子目录符号链接。搜索和复制都排除已注册子模块，即使显式指定了子模块根目录。从 Git 仓库收集时需要 Git。旧缓存可能含子模块时使用新输出目录。
- 收集 **HTML 报告**时，以 `index.html` 的父目录为报告根，嵌套的报告根只收集最外层。复制该目录及其资源，输出目录必须在被复制的报告之外。
- 收集 **JUnit XML** 时按 `*-tests.xml` 和 `TEST-*.xml` 发现，重叠搜索根下的同一文件只计一次，不同路径的同名文件分别保留并链接。

## 收集与核对

写入前检查输出目录与上级目录。若旧版服务或其他服务器能直接访问新文件、共享范围超出本次授权或无法确认，在所有服务根目录之外新建专用目录。更换用户指定位置前先确认。

从目标项目用绝对路径调用已安装插件的脚本。`REPORT_PLUGIN_ROOT` 仅在本会话中指向插件根目录。

```bash
"${REPORT_PLUGIN_ROOT:?}/scripts/collect-test-results.sh" --project-dir "$PWD"
```

- 目录循环或复制失败会中止整次收集，不发布部分结果。收集失败时不启动服务，也不把保留的旧快照当作本次结果。
- 按命令打印的快照路径核对 `reports/summary.json`，返回本次快照的 `index.html` 路径、HTML 目录数、独立 XML 文件数和警告。无匹配时站点会说明未收集到结果，不能据此认定测试通过。

## 预览与公开分享

仅收集时不启动服务。用户需要预览或分享时，先核对本次快照。本地预览或受众不明确时必须传 `--local-only`，只在 `127.0.0.1` 提供站点。

```bash
"${REPORT_PLUGIN_ROOT:?}/scripts/start-ngrok.sh" --project-dir "$PWD" --local-only
```

- 本地预览在每次生成成功后自动切换。旧平面缓存先用 `generate-report-site.sh` 生成快照。
- 只有用户明确要求公开时，核对本次快照的全部内容及授权范围，再将上例的 `--local-only` 换成 `--generation <id>`。从本次命令打印的 `generations/<id>/` 路径取 ID。保存凭据不构成授权。
- 已有公开分享时，从同一输出目录运行上例命令，将 `--local-only` 换成 `--session <session> --switch-to <id>`。使用启动器打印的 `Share session`，仅在新快照完成、核对并获准公开后切换。仅本地生成时不切换公开分享。
- 若提示 `Snapshot switch unconfirmed`，指针已写入，先重新访问分享根地址，核对重定向的快照 ID。无法核实时报告切换结果未确认，不假定仍是旧版，也不自动回滚。
- 公开隧道需要通过 `NGROK_AUTHTOKEN` 或已保存的配置提供有效凭据。ngrok 缺失、无法启动或认证失败时，说明原因并确认回环服务仍可用。不自动安装 ngrok，不声称支持匿名免费访问。
- 核实页面对应本次快照后返回服务根 URL，回退时返回本地地址。使用期间保持启动器运行。停止时只清理本次启动的服务和隧道，保留已有服务。只有服务和读取者都已结束，才能清理专用报告缓存。

## 运行时与配置

每次成功收集都以完整快照替换当前版本，不累加计数。删除的报告不再进入下一快照，链接资源复制为快照内的文件。查看当前版本时，按输出目录中 `current.json` 的 `generation` 定位 `generations/<id>/`。`generate-report-site.sh` 可单独组装旧平面缓存或复用完整站点，无需重复执行。

各 Bash 入口均可换用同名 `.py`。Python 3.10+ 脚本使用标准库，无需 GNU 文本工具或 jq。相对 `--output-dir` 和 `REPORT_OUTPUT_DIR` 均以原调用目录解析，不改变工作目录。解释器、端口和缓存默认值见[运行配置](references/report-runtime.md#配置)。
