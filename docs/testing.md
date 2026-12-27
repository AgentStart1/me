# 验证与持续集成

从源仓库根目录运行下方命令。两个验证工作流在每个 PR、推送到 `main` 及手动触发时运行。[validate-client-packages.yml](../.github/workflows/validate-client-packages.yml)（Validate client packages）验证全部可移植源码和 Codex、Claude 发行包；[test-plugins.yml](../.github/workflows/test-plugins.yml)（Test plugins）检查每个运行时套件已接入 CI，并按变更范围运行套件。二者使用不同并发组，共同覆盖：

- 全部可移植插件和两个客户端发行包，包括纯提示词插件、skill frontmatter、agent 路由、资源完整性、重新生成、CLI 行为及生成 Codex skill 检查。
- `diff-sharing`、`test-report-sharing` 在独立矩阵作业运行的 Shell 套件。
- Android 状态 UI、后端、浏览器检查和模拟器启动回归。
- QEMU 状态 UI、后端、浏览器检查和虚拟机 Shell 回归。
- Windows Git Bash 配合独立 MSYS2、xorriso，检查备用 PATH 顺序和代理环境向子 Bash 传递。
- Docker 代理 Go 竞态检测测试。
- 非特权 QEMU 容器运行时冒烟。

Python、npm、uv、Go、Playwright Chromium 和 Docker 构建层使用 Actions 缓存。即使 Chromium 已缓存，全新 runner 仍安装浏览器系统依赖。包检查独立于运行时作业只运行一次。新可执行插件必须在 [test-plugins.yml](../.github/workflows/test-plugins.yml) 添加运行时套件；所有插件清单和可移植提示词自动纳入包验证。提示词检查验证打包和结构，不验证模型行为。

PR 按相对合并基点的全部改动判断，推送到 `main` 时比较推送前后。仅修改规则或文档（可附带插件版本号变化）时，跳过插件运行时套件，保留 CI 覆盖检查和双客户端发行包验证。其他清单字段、实现、测试或工作流有变化时运行完整套件。手动触发或无法确认变更范围时也运行完整套件。

在 Test plugins 工作流中，同一 PR 的新运行会取消旧运行。每次推送到 `main` 和每次手动运行都使用独立并发组，避免后续纯文档推送取消仍在执行的完整测试。

CI 变化时运行 `python tests/test-validation-workflow.py` 检查并发配置与运行时套件覆盖，运行 `python tests/test-runtime-changes.py` 验证变更范围判断。

Shell 套件通过 `bash plugins/<plugin>/<component>/tests/test-*.sh` 逐文件运行；UI 套件在 UI 目录运行 `npm ci`、`npm run build` 和 `npm test`；浏览器及后端通过 `uv run --script <test.py>`。代理在 `plugins/test-environments/qemu-guests/scripts/docker-proxy` 运行 `go test -race ./...`。容器作业需要 Docker 和 Linux 运行时，构建与执行命令见工作流步骤。

## Shell 边界回归测试

复杂 Shell 回归驱动现使用 Python `unittest`。从 `me` 源码检出目录运行，需要 Python 3.10+ 和 PATH 中的 Bash（Windows 使用 Git Bash）。`BASH_TEST_BINARY` 可指定 Bash 可执行文件。包套件还需 `python -m pip install -r scripts/requirements-validation.txt`。例如 `python plugins/test-environments/qemu-guests/tests/test-port-ranges.py -v` 运行一个套件；追加类名或测试名可选择单项约定。这些开发测试依赖仓库级辅助工具，不是独立安装后的插件命令。

`tests/shell_test_support.py` 管理私有临时目录、可执行命令夹具和有限子进程等待。复用仓库 `scripts/process-runtime/command_tree.py`，在成功和失败后停止夹具后代进程：Unix 使用进程组，Windows 使用 Job Object。选择当前运行的 Python 解释器，不使用 Windows `python3` 应用别名。各插件 `tests/fixtures/` 模拟外部命令，不实现生产控制器或复制客户机模板。夹具通过原生控制器传递 Bash 命令时，传所选 Shell 的绝对 `$BASH` 路径。即使外层夹具运行在 Git Bash，裸 `bash` 仍可能解析到 Windows 系统 WSL 启动器。

| 已迁移套件（通过 `python` 运行） | 保留的约定 |
| --- | --- |
| `plugins/test-environments/android-emulator-profile/tests/test-install-sdk.py` | 项目归档保留、不使用 sudo、复用更新工具、升级备份 |
| `plugins/test-environments/android-emulator-profile/tests/test-start-avd-docker.py` | 真实配置、创建和启动 Shell 桥接，精确 AVD 名称，拒绝锁冲突和未授权擦除，配置与 argv 传递，首次启动和调整大小幂等性，Unix 取消 |
| `plugins/test-environments/android-device-lock/tests/test-device-lock.py` | 通过模拟 adb 执行真实 CLI 和远程模板：过期租约竞态、错误归属、续租、无效 JSON 或类型、发布失败、控制字符、超时诊断、guard 清理与恢复令牌 |
| `plugins/test-environments/qemu-guests/tests/test-apk-mirror-selection.py` | 自动和手动选择、HTTPS 验证、回退及无效输入 |
| `plugins/test-environments/qemu-guests/tests/test-port-ranges.py` | 平台、默认与显式边界，冲突，出站分离，渲染客户机监督器启动和恢复失败，seed 清理和信号清理 |
| `plugins/test-environments/qemu-guests/tests/test-sync-workspace.py` | 真实归档过滤和暂存传输，拒绝不安全目标和缺失源 |
| `plugins/test-environments/qemu-guests/tests/test-build-docker-proxy.py` | bootstrap 与交叉编译，失败构建或下载保留，暂存清理，跨虚拟机及输出根目录全局串行化，默认存储，超时、取消和拒绝陈旧归属 |
| `plugins/test-environments/qemu-guests/tests/test-vm-utils.py` | 模板渲染，Shell 配置、工具及加速边界，回调 guard，锁竞态，停止保护和 SSH 密钥恢复；已有源码接线检查仍单独标记 |
| `tests/test-build-plugin-cli.py` | 两客户端启动器的帮助、无效参数、默认分派和输出覆盖 |
| `tests/test-plugin-packages.py` | 独立报告的完整性、重新生成、不安全路径、无效路由和开发产物排除 |
| `tests/test-report-launchers.py` | 六个独立插件及模式场景，保留各服务的启动、发布和取消生命周期；可选插件名过滤仍可用 |

原生 `test-controller.py`、`test-profile-controller.py`、`test-vm-state.py`、`test-vm-transitions.py` 和 `test-vm-shell-handoff.py` 继续负责直接控制器及状态机测试。迁移套件测试真实 Shell 入口和远程模板，不再添加仅 mock 的算法副本。反向虚拟机端口范围断言由端口边界矩阵覆盖，不在工具套件重复。参数输入使用 `subTest`；独立操作使用独立测试方法。清理失败后用令牌恢复等有依赖流程保留在一起。

Linux CI 保留这些运行时入口，Windows CI 也运行八个插件 Shell 边界套件。Git Bash 不能向原生 Windows Python 发送平滑信号，因此 AVD Unix 信号场景在 Windows 跳过，由已有原生配置套件验证 Ctrl+Break。`test-msys2-path.sh`、`test-linux-testcontainers.sh`、`test-container-runtime.sh`、报告插件小型 Shell 兼容检查及 Go、Node 测试保留各自平台和运行时约定。迁移 Shell 套件不需要真机、真实虚拟机或外部网络；启动器集成绑定私有回环端口并模拟 ngrok。

## 设备租约控制器

Linux 和 Windows CI 都运行以下测试，覆盖[租约生命周期](../plugins/test-environments/skills/android-device-lock/references/lock-lifecycle.md)，无需真实设备。

- `python plugins/test-environments/android-device-lock/tests/test-controller.py` 检查参数、等待原因变化、取消回滚、令牌文件创建冲突、本地清理失败、同步后的到期检查和成功消息顺序。
- `python plugins/test-environments/android-device-lock/tests/test-device-lock.py` 通过模拟 adb 验证 CLI、并发抢占、归属校验和故障恢复。检查三个命令的默认同步与 `--no-sync`，以及等待期间不触发同步。同时注入元数据上传和远端回滚失败，检查两项诊断和令牌保留情况。注入 guard 清理或同步失败，确认返回非零、保留恢复令牌且不提前报告成功。重复释放时验证可再次同步且保留无法核对的令牌文件。模拟测试不覆盖真实设备断电后的持久化。

## 模拟器配置控制器

`profile_controller.py` 负责字面配置解码、工具查找、参数映射和原子 INI 替换。配置保留在字典或 Shell 关联映射中，与继承进程环境分离。只向工具转发明确的 Android 路径和显示约定。`start-avd.py` 管理单 AVD guard 和模拟器进程。Shell 安装编排只使用内部 `profile`、`tool`、`args` 桥接模式，不使用 eval。AVD 路径解析和 INI 读写由原生启动控制器直接调用。Windows 原生等待有限，让 Ctrl+Break 能进入清理；只终止自有进程树。

运行已有模拟 SDK、模拟器 Python Shell 边界套件及 `python plugins/test-environments/android-emulator-profile/tests/test-profile-controller.py`。原生测试覆盖空格和 Unicode 路径、CRLF、拒绝展开、参数、重复键、原生锁、竞争、失败和取消，以及忽略继承配置与擦除权限、拒绝批处理末尾反斜杠。Windows 和 Unix 均运行原生套件。Git Bash 冒烟的 Windows 信号覆盖交由该原生测试。

## 作用域命令管理

作用域命令运行时权威源码在 `scripts/process-runtime/`。修改后运行 `python scripts/sync-process-runtime.py`；`--check` 验证模拟器、QEMU 和报告分享插件中的随包副本。CLI 主线程创建交接推迟取消，直到句柄已归属。Windows 使用带启动门的 worker，在用户代码运行前加入关闭即终止的 Job Object；停止等待活动进程数为零。Unix 在根进程退出后仍清理整个进程组；命令不得 daemonize 或将 worker 脱离。持久 QEMU 服务使用已有阶段、代次和身份管理者，不使用作用域退出即终止抽象。

`AvdSession` 管理配置串行化及命令作用域，清理失败保留 guard。QEMU 普通启动直接从 Shell 计划生成原生 argv，持久化带类型的原生启动证据，就绪前注册已验证进程。原生启动变体和结构化待定 PID 记录区分原生与旧 Shell PID，无需旁路标志文件。旧 Shell PID 保留转换路径；未知启动或身份失败仍阻止接管，并保留恢复信息。

进程树改动通过模拟器 `test-command-tree.py` 与 `test-profile-controller.py`、报告 [快照和启动器套件](report-sharing.md) 以及 QEMU [生命周期套件](../plugins/test-environments/qemu-guests/DEVELOPMENT.md#虚拟机生命周期与状态控制器) 验证。Windows Android 工具路径回归见下方的平台说明。

## Windows 文本与路径

Windows Android 工具环境在应用配置覆盖后，规范化三个 Android 目录变量。原生回归将含空格和 Unicode 的 Git Bash 路径直接传给 Python 子进程，覆盖继承值、配置覆盖、原生路径及空值。

Windows CI 也验证默认 ANSI 的 Python 文本 I/O。Git Bash 路径转换和生成 UTF-8 报告产物必须显式指定编码；不依赖宿主 locale，也不靠启用 UTF-8 模式掩盖缺失边界。原生路径回归在转换真实 Unicode 路径时模拟 CP1252。

测试环境协议 CI 矩阵在 Linux、Windows 运行安装、不可变快照、传输清理、取消和 worker 归属回归。夹具使用模拟进程，不启动已有虚拟机；Node 测试还验证客户机 Appium 启动器和 macOS 自动登录工具。

## 既有插件规则审计

这次审计将规则、agent 提示词、示例及 README 声明与当时的运行时、清单和客户端生成逻辑比较。更新约定时核对现在的实现和对应插件文档。可配置默认值或有限只读探测不自动等于过时技术限制。保留真实归属、协议和资源约束。

| 插件 | 已确认发现与结果行为 |
| --- | --- |
| qemu-guests | 两平台默认均为 128 端口（20000–20127）。显式更大端口池仍受支持，无数量上限。批量注册、实际 bind 和 nofile 失败、Docker 缓存预设、不重叠出站端口和生命周期租约仍然必要。授权措辞遵循已有请求。 |
| android-emulator-profile | 移除全局 AVD 锁删除、无条件 ADB 关闭和强制 DISPLAY 回退。单 AVD 启动 guard 保护配置；原生锁需检查。已有或自定义 userdata 调整需要明确擦除许可；新 AVD 在首次数据创建前设置大小。配置不再使用 eval。AVD 名称精确匹配，arm64 作为架构别名。SDK 下载使用临时存储、保留替换工具并遵循已有归属。 |
| android-device-lock | 单靠原子 mkdir 无法串行化过期接管或令牌读取与删除竞态。设备 guard 现覆盖全部修改和原子元数据发布。随包 JSON 模板通过共享元数据工具渲染明确 JSON 编码的占位值。严格 JSON、类型检查拒绝损坏、不完整、重复键或非有限记录；引号和控制字符经 Python 3 完整往返。未知元数据和中断 guard 保留，超时报告最后一次失败原因，不输出令牌。所有参与者使用相同版本的工具。 |
| diff-sharing | ngrok 缺失或认证失败时，文档所述本地回退现可执行。验证 Python 3 别名，显式绑定回环，支持仅本地预览，取消只清理自有子进程。修正 agent 错误的站点生成器文件名。 |
| test-report-sharing | 同样修正服务、认证和生命周期；文档中的目录别名现可用。XML 复制创建目标、保留不同路径的同名文件，只统计成功复制。先处理父 HTML 根目录，避免重复复制；输出不能递归收集自身。站点链接嵌套 XML。 |
| client-ui-best-practices（状态与生命周期） | Kotlin、Swift 示例保留取消并拒绝被取代的完成结果。串行执行器、actor 不会让跨挂起点的整个请求串行化，React 有相同异步顺序要求。明确可移植与客户端路由措辞。 |
| client-ui-best-practices（RecyclerView） | 在 adapter 外按稳定 ID 管理行状态，分别验证行模型映射与绑定行为。导航等一次性操作由视图执行，重绑不重复触发。使用哨兵时，列表停在起点应能自然看到前插的新行，停在其他位置应保留阅读位置。不因前插自动滚动或打断用户操作。Paging 哨兵须在分页流中作为真实页眉行随首批内容展示，禁止用 `insertHeaderItem` 实现哨兵。禁止直接使用 `ConcatAdapter`，只允许经 Paging 的首尾加载状态便捷方法间接使用。 |
| kotlin-coding-practices（现已并入 general-coding-practices） | 协程失败转换时显式重新抛出 CancellationException。结构化并发、不可变快照、密封状态变体及小型平台互操作边界仍适用。 |
| general-coding-practices | 核对通用实践 skill 与文档 agent。README、DEVELOPMENT、AGENTS 权威分工、根因诊断、聚焦验证及隐私规则仍有效，无需为形式删除规则。 |

集成指引已区分 ADB 服务与模拟器具体端点，在添加 Windows 端口代理前检查 gvproxy 已有宿主路由，不再一概要求重启共享 IP Helper。引用当前 [Android 命令行指引](https://developer.android.com/studio/run/emulator-commandline)，但不自动取代显式配置流程。SDK、镜像和包固定版本是环境选择，不是容量上限，也不声称每个已安装版本接受相同参数。状态限制仍是有限只读 I/O 和显示预算。Claude 路由仍从扩展生成，Codex skill 仍原样复制可移植源码。

聚焦审计回归：

```bash
python plugins/test-environments/qemu-guests/tests/test-port-ranges.py
python plugins/test-environments/android-device-lock/tests/test-device-lock.py
python plugins/test-environments/android-emulator-profile/tests/test-start-avd-docker.py
python plugins/test-environments/android-emulator-profile/tests/test-install-sdk.py
bash plugins/report-sharing/test-report-sharing/tests/test-collect-test-results.sh
python3 tests/test-report-launchers.py
python3 tests/test-validation-workflow.py
```

设备和 SDK、模拟器夹具使用模拟命令及私有临时文件，不能证明真实设备行为、原生 SDK 安装、macOS 或 arm64 执行，以及公开 ngrok 认证。启动器测试使用真实回环 HTTP、模拟 ngrok 失败及运行中隧道，检查响应和自有进程清理。纯提示词变更检查源码与包完整性，并按 API 语义审查，不声称验证模型行为或 Kotlin、Swift 编译应用结果。共享真机、虚拟机磁盘或镜像及已有报告服务不在这些夹具范围。
