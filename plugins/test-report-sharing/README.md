# 测试报告分享插件

将已有测试报告收集成可浏览站点，用于本地预览或用户要求的公开分享。此 skill 用于报告收集、预览和分享；仅运行测试或诊断失败，不代表要求生成报告站点或再次运行测试。

## 使用项目的独立性

收集器读取已有报告，不让项目测试依赖本 AI 插件的收集、查看或隧道脚本。普通测试报告和覆盖率插件仍为有效依赖；项目自有报告或持久集成属于另行要求的变更。

## 本地预览

写入前检查已有服务是否仍在分享输出目录或其上级目录。访问范围超出本次授权或无法确认时，在所有服务根目录之外新建专用目录。与用户指定位置冲突时，先确认替代位置。收集和预览使用相同的 `--output-dir` 或 `REPORT_OUTPUT_DIR`。仅收集时只运行示例中 `&&` 前的命令，使用它打印的快照路径，不启动服务。

需要 Python 3.10+，无需第三方 Python 包。将下方插件目录和项目路径替换为实际绝对路径。以下示例收集已有报告并本地预览。

```bash
python /path/to/plugin/scripts/collect-test-results.py --project-dir /path/to/project &&
python /path/to/plugin/scripts/start-ngrok.py --project-dir /path/to/project --local-only
```

HTML 报告以 `index.html` 所在目录为单位，单独的任意 HTML 文件不会成为入口。独立 XML 按 `TEST-*.xml` 或 `*-tests.xml` 发现。额外目录可在收集时重复传 `--test-dir DIR`。详见[报告发现与收集范围](skills/test-report-sharing/SKILL.md#报告发现与收集范围)。

Claude agent 路由可用时，`test-report-operator` 协调同一流程。

独立报告页面默认跟随系统浅色或深色偏好，打开期间切换系统主题也会即时更新。收集的第三方测试报告保留原始样式。

## 访问范围

`--local-only` 只在 `127.0.0.1` 预览。未指定此选项时，启动器会尝试 ngrok。插件仅在用户要求公开分享时使用该模式，保存凭据不会改变这一选择。ngrok 缺失或认证失败时可继续使用本地地址。使用期间保持启动器运行，Ctrl+C 只停止它自己的服务和隧道。

服务以整个输出目录为根。公开前检查旧快照和其他文件，按分享范围使用独立目录。启动器根 URL 指向最新快照，已打开的页面继续使用原资源。旧快照不会自动删除，服务和读取者结束后再清理。

## 快照与缓存

每次收集发布包含站点的完整替换快照。重复收集不会重复计数，已删除的源报告不再进入下一快照。链接资源复制到快照，不保留实时链接。目录循环或复制失败时整次收集中止，保留旧快照，不发布部分结果。`generate-report-site.py` 可单独组装旧平面缓存，已有完整快照时直接复用。

所有命令使用相同的 `--project-dir`，默认当前目录。项目目录决定搜索范围、相对输入路径和默认缓存键，显式相对输出路径按原调用目录解析。输出必须位于被复制的报告之外。

默认缓存键使用原生 Python 项目路径。升级后重新收集，或通过相同的 `--output-dir` 复用兼容的旧缓存。若旧缓存可能含子模块报告，改用全新输出目录。从 Git 仓库收集时需要 Git 识别已注册子模块，非 Git 项目不要求 Git。

## 配置

兼容的同名 `.sh` 启动器需要 Bash，依次检查 `python3` 和 `python`，也可用 `PYTHON_COMMAND` 指定解释器。

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `REPORT_OUTPUT_DIR` | 收集报告的输出目录 | `~/.cache/test-reports/<project-hash>` |
| `TEST_RESULT_DIRS` | 兼容旧版的冒号分隔报告目录，`REPORT_DIRS` 为别名；Windows 盘符路径使用重复的 `--test-dir DIR` | 自动检测 HTML/JUnit 位置 |
| `NGROK_AUTHTOKEN` | ngrok 令牌覆盖值 | 未设置时使用保存凭据 |
| `NGROK_PORT` | 回环服务端口，可用 `--port` 覆盖 | `8080` |
| `PYTHON_COMMAND` | Shell 启动器使用的 Python 3.10+ 可执行文件 | 先 `python3`，后 `python` |

## 安装与开发

站点索引使用随包的 `templates/report-site.html` 和 `templates/style.css`。

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。

本插件属于 me 插件集合，采用 MIT 许可证。脚本、模板和回归测试见[报告分享开发](https://github.com/storytellerF/me/blob/main/docs/report-sharing.md)。
