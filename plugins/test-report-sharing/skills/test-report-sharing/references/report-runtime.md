# 运行配置与站点维护

## 配置

兼容的 `.sh` 入口需要 Bash。从 Git 仓库收集时需要 Git 识别已注册子模块，非 Git 项目不要求 Git。

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `REPORT_OUTPUT_DIR` | 收集报告的输出目录 | `~/.cache/test-reports/<project-hash>` |
| `TEST_RESULT_DIRS` | 兼容旧版的冒号分隔报告目录，`REPORT_DIRS` 为别名；Windows 盘符路径使用重复的 `--test-dir DIR` | 自动检测 HTML/JUnit 位置 |
| `NGROK_AUTHTOKEN` | ngrok 令牌覆盖值 | 未设置时使用保存凭据 |
| `NGROK_PORT` | 回环服务端口，可用 `--port` 覆盖 | `8080` |
| `PYTHON_COMMAND` | Shell 启动器使用的 Python 3.10+ 可执行文件 | 先 `python3`，后 `python` |

## 快照与缓存

默认缓存键根据项目目录的原生 Python 路径计算。升级后重新收集，或用相同的 `--output-dir` 复用兼容的旧缓存。

每次生成使用独立目录。服务只提供所选快照，根地址在切换后保持不变。旧页面的资源地址失效时，从根地址重新打开。旧快照不会自动删除。Ctrl+C 只停止当前启动器管理的服务与隧道。

## 报告展示

站点索引使用随包的 `templates/report-site.html` 和 `templates/style.css`。索引随系统主题实时切换，收集的第三方报告保留原始样式。
