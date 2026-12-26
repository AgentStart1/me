# 运行配置与站点维护

## 配置

兼容的 `.sh` 入口需要 Bash。从 Git 仓库内运行。

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `REPORT_OUTPUT_DIR` | 生成产物目录 | `~/.cache/diff-reports/<project-hash>` |
| `NGROK_AUTHTOKEN` | ngrok 令牌覆盖值 | 未设置时使用保存凭据 |
| `NGROK_PORT` | 回环服务端口，可用 `--port` 覆盖 | `8080` |
| `PYTHON_COMMAND` | Shell 启动器使用的 Python 3.10+ 可执行文件 | 先 `python3`，后 `python` |
| `GIT_BASE_REF` | Git 基准引用 | `main` |
| `GIT_COMPARE_REF` | 排除未提交变更时的比较引用 | `HEAD` |
| `GIT_INCLUDE_UNCOMMITTED` | 使用工作区模式，设为 `false` 才比较提交 | `true` |
| `DIFFTASTIC_COMMAND` | Difftastic 可执行文件名或路径 | `difft` |
| `DIFFTASTIC_WIDTH` | 捕获 Difftastic 输出的宽度 | `160` |
| `DIFFTASTIC_SKIP_UNCHANGED` | 省略未变更文件 | `true` |
| `DIFFTASTIC_PARSE_ERROR_LIMIT` | 文本回退前的解析错误数 | `100` |

## 快照与缓存

默认缓存键根据 Git 仓库根目录的原生 Python 路径计算。升级后重新生成，或用相同的 `--output-dir` 复用兼容的旧缓存。

每次生成使用独立目录。服务只提供所选快照，根地址在切换后保持不变。旧页面的资源地址失效时，从根地址重新打开。旧快照不会自动删除。Ctrl+C 只停止当前启动器管理的服务与隧道。

## 差异展示

保留 Difftastic 的行内与并排布局切换、新旧源码上下文以及变更结构片段的强调显示。索引和详情随系统主题实时切换，新增与删除保留各自的语义配色。

差异页使用随包的 `templates/diff-report.html` 和 `templates/diff-report.css`，结构化内容使用 `templates/difftastic-content.html`。
