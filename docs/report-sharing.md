# 报告分享开发

`diff-sharing` 和 `test-report-sharing` 使用 Python 3.10+ 标准库控制器。同名 `.py` 入口负责参数解析、报告生成与收集、回环服务和隧道生命周期；`.sh` 只选择解释器并转发参数。公开隧道仍需要 ngrok 和凭据。

两个插件在源码树中直接加载 `scripts/report-sharing/report_runtime.py`。构建 Codex 和 Claude 发行包时，打包器将该文件复制到各插件的 `scripts/` 目录，安装后各自独立运行。按[发行包验证](../DEVELOPMENT.md#构建与验证发行包)核对随包文件。维护的页面主体放在各插件 `templates/` 目录。

运行两个插件的轻量 Shell 兼容套件，以及 `python tests/test-report-python.py`、`python tests/test-report-snapshots.py`、`python tests/test-report-launchers.py` 和 `python tests/test-validation-workflow.py`。通过 `uv run --with playwright==1.62.0 playwright install --with-deps chromium` 安装浏览器，再运行 `uv run --script tests/test-report-browser.py`。Windows 将 Git Bash 加入 PATH，或通过 `BASH_TEST_BINARY` 指定其绝对可执行路径，以验证 Shell 分派约定（Windows CI 也这样避免 WSL `bash.exe` shim）。`PLAYWRIGHT_CHROMIUM_EXECUTABLE` 可选择已安装 Chromium。

浏览器测试使用生成的本地快照和确定性的 Difftastic CLI 夹具，不使用真实 Difftastic 安装或公开隧道。每项浏览器约定有独立 unittest 结果。不使用共享设备或已有报告服务。

报告测试覆盖分工：

| 约定 | 套件 |
| --- | --- |
| JSON 摘要、有限扫描、重复 XML 内容、HTML 去重、目录别名、空报告、URL 编码和标签转义 | `tests/test-report-python.py`（含 `report_contracts.py`） |
| Difftastic 配置与载荷、不可用或失败状态、Git 统计、提交和工作区模式、子模块排除 | `tests/test-report-python.py` |
| 实际渲染片段与上下文、安全特殊字符、渲染器和布局切换、Git 回退、系统主题首次加载/动态切换/重载与文字对比度 | `tests/test-report-browser.py` |
| 原子发布失败、重叠快照和不可变链接资源 | `tests/test-report-snapshots.py` |
| 回环服务与隧道生命周期、取消 | `tests/test-report-launchers.py` |
| Shell 目标脚本、准确参数边界、退出状态传播 | `tests/test-report-python.py`（`ShellContracts`，使用记录解释器夹具） |
| Shell 帮助、无效参数、解释器选择 | 插件 `tests/test-*.sh` 套件 |

原生和浏览器套件共享 `tests/report_test_support.py` 夹具。源码字符串断言只用于明确的模板归属约束；交互断言在 Chromium 执行。覆盖检查器发现所有 `tests/test-report-*.py` 入口，并要求接入 CI。新约定保持独立命名，不在同一测试累加无关操作。

原生测试覆盖有限扫描、自定义项目目录、重叠根目录、递归输出拒绝、URL 和 HTML 转义、二进制 Git 统计、提交比较及无效输入。参数解析返回显式项目和输出路径，不改变全局 cwd。Git 查询指定仓库 cwd，报告扫描以 `--project-dir`（默认调用者 cwd）解析根目录，缓存标识使用该项目。

全部 Git 差异查询通过一个共享命令边界排除子模块。收集在发现和复制目录时排除注册 gitlink 及 `.gitmodules` 路径，非 Git 项目不要求 Git。回归覆盖提交内新增、更新、删除，变化或脏子模块，从根目录和子目录执行的两种 `diff.relative` 设置，以及全仓库范围和缓存站点复用。无需再渲染 gitlink 内容，也无需逐查询修补根相对路径。显式工作区比较模式和删除侧为空仍是必要约定。

将 `REPORT_TEST_PLUGINS` 指向生成客户端的绝对 `plugins/` 目录，可测试随包入口。回环测试从子目录启动，验证默认缓存选择、`--project-dir`、取消、ngrok 失败及模拟运行中隧道。Windows 使用新进程组和 Ctrl+Break 验证平滑取消；操作系统强制终止无法运行清理。这些测试不验证真实 ngrok 认证。

可直接通过 `python /path/to/plugin/scripts/<command>.py` 运行报告。跨平台自定义根目录使用重复 `--test-dir DIR`；`--test-dirs`、`TEST_RESULT_DIRS` 和 `REPORT_DIRS` 保留旧冒号分隔方式。旧缓存可能包含子模块报告时，换用新的输出根目录重新收集。

## 快照发布与清理

两个报告插件均在私有相邻暂存目录构建完整站点，重命名为 `generations/<id>`，再原子替换 `current.json`。指针是发布边界。替换前失败保留旧站点；中断发布可能留下未引用的完整代次或相邻 `.building-*` 目录。手动移除前确认生成器已停止。站点组装复用完整不可变站点；旧平面缓存只物化发布一次。链接的资源文件和目录物化到快照；目录循环会中止构建，不替换旧版。不编辑或自动删除已发布代次。旧平面缓存需先生成快照才能提供 HTTP 访问。差异报告使用 `generate-diff-site.sh`，测试报告使用 `generate-report-site.sh`。

本地预览跟随 `current.json`。公开启动器用 `--generation <id>` 选择已核对的快照，每个会话独立维护 `.share-<session>.json`。从同一缓存运行 `start-ngrok.sh --session <session> --switch-to <id>` 可原子切换该会话。HTTP 根重定向到所选快照，只提供该目录的文件。切换后旧页面需从根地址重新打开，旧资源地址不会返回新版内容。

切换前确认失败或指针写入失败时，本次操作未发布新快照。写入后的回环确认失败时，命令返回非零并提示 `Snapshot switch unconfirmed`。此时需重新访问分享根地址，按重定向的快照 ID 确认实际版本，不能假定仍是旧版或自动回滚。

自动使用者读取报告前先解析 `current.json`；摘要报告路径相对于其代次。服务和读取者停止后才清理专用缓存，没有自动保留策略。

更新此流程后运行 `python tests/test-report-snapshots.py`、`python tests/test-report-python.py` 和 `python tests/test-report-launchers.py`。共享进程树约定详见 [验证指南](testing.md#作用域命令管理)。
