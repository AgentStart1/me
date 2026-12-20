---
name: test-report-sharing
description: 将已有测试报告收集为可浏览站点、预览报告或分享报告 URL 时使用。支持 Gradle、Maven 等工具的 JUnit XML 和 HTML 输出。不因运行测试或分析失败就触发。
---

# 测试报告分享

报告请求使用已有测试输出。除非用户同时要求，否则运行测试、诊断失败或修改报告生成流程属于独立任务。

## 使用项目的独立性

读取项目已有 JUnit、XML 和 HTML 输出，不让构建或测试调用本 AI 插件的收集、查看或隧道脚本。辅助工具路径、凭据、分享配置和服务状态留在项目外，默认使用报告缓存。标准测试报告或覆盖率 Gradle 插件仍是正常项目依赖。保留用户指定的输出位置；添加项目自有报告生成或持久分享集成必须在请求范围内。

## 必需行为

- 收集、站点组装和服务命令均接受 `--project-dir DIR`，默认调用目录。报告搜索和相对自定义报告目录以该项目解析，并据此确定缓存标识。
- 搜索和复制的报告目录树排除已注册子模块，包括显式指定的根目录。
- 从标准项目位置收集报告，例如 build/reports 和测试输出目录。
- 将收集的产物组装成静态 HTML 报告站点。
- 本地预览或未明确受众时使用 `--local-only`；用户要求公开分享时使用 ngrok。仅有已保存凭据不能决定公开分享。
- 返回实际公开或本地 URL 和报告数量；未收集到报告不代表测试通过。
- 从已安装插件根目录定位脚本，在目标项目中通过绝对路径运行；快速示例的相对路径用于源码检出目录。

## 运行时

全部控制逻辑使用 Python 3.10+ 标准库。已有 `.sh` 是轻量启动入口，每个都有同名 `.py` 供原生直接执行。全流程使用相同 `--project-dir`。显式相对输出路径以原调用目录解析，不改变调用者工作目录。运行时不依赖 GNU 文本工具或 jq。

## 快速开始

手动执行可使用随包脚本：

```bash
# 收集报告
plugins/test-report-sharing/scripts/collect-test-results.sh

# 生成完整报告站点
plugins/test-report-sharing/scripts/generate-report-site.sh

# 启动本地预览
plugins/test-report-sharing/scripts/start-ngrok.sh --local-only
```

## 配置

- `--project-dir DIR`：每个命令的项目目录，默认当前目录。
- `REPORT_OUTPUT_DIR`：生成报告目录，默认 `~/.cache/test-reports/<project-hash>`。
- `TEST_RESULT_DIRS`：兼容旧版的冒号分隔扫描目录；`REPORT_DIRS` 仍是别名。Windows 盘符路径优先使用重复的 `--test-dir DIR`。
- `NGROK_AUTHTOKEN`：令牌覆盖值，也支持已认证的保存配置。
- `NGROK_PORT`：对外提供的本地端口，默认 8080。
- `PYTHON_COMMAND`：每个命令使用的明确可用 Python 3.10+ 可执行文件；否则依次尝试 `python3`、`python`。
- `start-ngrok.sh --local-only`：回环地址预览，不尝试公开隧道。

## 支持的输入格式

### 报告

- JUnit XML 报告（`*-tests.xml`、`TEST-*.xml`）。
- HTML 测试报告（测试输出目录中的 `*.html`）。
- Gradle、Maven 测试输出目录（`build/reports/`）。

## 随包资源

- `scripts/collect-test-results.sh`：从标准位置收集报告。
- `scripts/generate-report-site.sh`：组装静态 HTML 报告站点。
- `scripts/start-ngrok.sh`：提供本地预览或启动公开 ngrok 隧道。
- `templates/report-site.html`：基于占位符的报告索引模板。
- `templates/style.css`：报告索引样式表。

## 失败处理

- 未找到报告时，生成说明未收集到结果的报告。
- ngrok 未安装或未配置时，回退到本地 HTTP 服务。
- 公开隧道需要来自环境变量或已保存配置的有效凭据，不声称支持匿名免费访问。URL 使用期间保持回环服务启动器运行，结束后只停止其子进程，保留已有报告服务。
- 在有限扫描范围内支持嵌套 JUnit XML，对重叠报告根目录去重，为不同路径下的同名 XML 分配不同输出名。复制失败不能计入已收集数量。输出应位于被复制报告之外，避免递归收集自身。

## 快照发布

每次收集发布包含站点的完整替换快照。重复收集不会让当前视图重复报告；源报告删除后，下一快照不再包含它。收集失败保留旧版本。启动器 URL 打开最新快照，已打开页面保留原资源。旧代次继续保留，因此只有服务和读取者结束后，才移除专用报告缓存。

链接资源在发布时复制并物化到每个快照，后续源变化不改变已打开报告。目录循环会使收集失败，复制失败保留上次发布；不保留指向源的实时链接。
