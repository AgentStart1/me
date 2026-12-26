# 代码差异分享插件

为 Git 分支、PR、提交或工作区变更生成可浏览的差异站点，支持本地预览和用户要求的公开分享。优先使用 Difftastic，`difft` 不可用时回退到 Git diff。普通 Git 查看、代码审查和补丁编辑无需启动差异站点。差异站点不用于预览或分享测试报告。

## 使用项目的独立性

通过外部辅助工具和报告缓存分享，不向被比较项目的构建、CI 或文档添加 AI 插件脚本或安装路径。用户可以明确要求项目自有产物或持久集成；普通项目依赖保持不变。

## 本地预览

写入前检查已有服务是否仍在分享输出目录或其上级目录。访问范围超出本次授权或无法确认时，在所有服务根目录之外新建专用目录。与用户指定位置冲突时，先确认替代位置。生成和预览使用相同的 `--output-dir` 或 `REPORT_OUTPUT_DIR`。仅生成时只运行示例中 `&&` 前的命令，使用它打印的快照路径，不启动服务。

需要 Git 和 Python 3.10+。从目标 Git 仓库内任意目录运行，将示例路径替换为已安装插件的绝对路径。以下 Bash 示例比较 `main` 与工作区中已跟踪的内容。

```bash
GIT_INCLUDE_UNCOMMITTED=true python /path/to/plugin/scripts/generate-diff-report.py --base-ref main &&
python /path/to/plugin/scripts/start-ngrok.py --local-only
```

只预览分支、PR 或提交的已提交差异时，按需替换两个引用，再运行以下命令。

```bash
GIT_INCLUDE_UNCOMMITTED=false python /path/to/plugin/scripts/generate-diff-report.py --base-ref main --compare-ref HEAD &&
python /path/to/plugin/scripts/start-ngrok.py --local-only
```

历史模式按 `base...compare` 比较共同祖先与目标提交。默认工作区模式忽略 `--compare-ref`。比较范围、渲染器和统计的核对方法见[差异分享指引](skills/diff-sharing/SKILL.md#确定比较范围)。

## 差异展示

`difft` 渲染成功时默认选择 Difftastic，保留 Git diff 选项。缺失或渲染失败时默认选择 Git diff 并说明原因。保留 Difftastic 行内与并排布局切换、新旧源码上下文和变更结构片段的强调显示。

报告索引和差异详情跟随系统浅色或深色偏好，打开期间切换主题也会即时更新。新增和删除保持各自的语义配色。

## 访问范围

`--local-only` 只在 `127.0.0.1` 预览。未指定此选项时，启动器会尝试 ngrok。插件仅在用户要求公开分享时使用该模式，保存凭据不会改变这一选择。ngrok 缺失或认证失败时可继续使用本地地址。使用期间保持启动器运行，Ctrl+C 只停止它自己的服务和隧道。

服务以整个输出目录为根。公开前检查旧快照和其他文件，按分享范围使用独立目录。启动器根 URL 指向最新快照，已打开的页面继续使用原资源。旧快照不会自动删除，服务和读取者结束后再清理。

## 快照与缓存

生成命令会发布包含索引和差异详情的完整快照。失败时保留旧版本。`generate-diff-site.py` 可用于组装旧平面缓存，已有完整快照时直接复用。

所有命令按仓库根目录确定默认缓存。默认缓存键使用原生 Python 项目路径。升级后重新生成报告，或用相同的 `--output-dir` 复用兼容的旧缓存。

显式相对 `--output-dir` 和 `REPORT_OUTPUT_DIR` 以原调用目录解析，不改变调用者工作目录。

## 配置

命令使用 Python 标准库。兼容的同名 `.sh` 启动器需要 Bash，依次检查 `python3` 和 `python`，也可用 `PYTHON_COMMAND` 指定解释器。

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

## 安装与开发

差异页使用随包的 `templates/diff-report.html` 和 `templates/diff-report.css`，结构化内容使用 `templates/difftastic-content.html`。

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。

本插件属于 me 插件集合，采用 MIT 许可证。脚本、模板和回归测试见[报告分享开发](https://github.com/storytellerF/me/blob/main/docs/report-sharing.md)。
