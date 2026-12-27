# me.codex

从 [storytellerF/me](https://github.com/storytellerF/me) 生成的 Codex 插件。请编辑源仓库；同步 PR 只由其 GitHub Actions 工作流生成。

## 安装

将生成的 Codex 仓库添加为插件市场：

```bash
codex plugin marketplace add https://github.com/storytellerF/me.codex.git
```

从市场安装插件：

```bash
codex plugin add test-environments@me
codex plugin add general-coding-practices@me
codex plugin add client-ui-best-practices@me
codex plugin add report-sharing@me
```

安装后开启新的 Codex 对话，以加载插件 skill 和 MCP 工具。

所有插件列于 `.agents/plugins/marketplace.json`。源 skill 从可移植仓库原样复制；Codex 包不包含 Claude agent 提示词和路由。

## 客户端 UI 最佳实践迁移

安装或更新 `client-ui-best-practices`，移除旧插件 `recyclerview-best-practice`。将显式 skill 引用 `client-ui-best-practices` 改为 `ui-state-and-lifecycle`，`android-recyclerview-best-practice` 改为 `android-recyclerview`。`recyclerview-sentinel-viewholder` 名称不变。

## 更新已安装的插件

先用 `codex plugin marketplace list --json` 查看 `me` 的来源。若仍指向未同步的 fork 或旧源仓库，先按下文迁移。来源是 `storytellerF/me.codex` 时，刷新市场并查看已安装的插件。

```bash
codex plugin marketplace upgrade me
codex plugin list --marketplace me --json
```

更新后开启新的 Codex 对话，以加载新版 skill 和 MCP 工具。

## 迁移旧市场来源

移除旧市场：

```bash
codex plugin marketplace remove me
```

再按上方安装步骤添加 `storytellerF/me.codex`，重新安装所用插件。市场名称仍为 `me`。

## 报告分享迁移

安装 `report-sharing`，移除旧插件 `diff-sharing` 和 `test-report-sharing`。两个 skill 名称保持不变。直接调用脚本时，在新插件根目录下进入对应的 `diff-sharing/` 或 `test-report-sharing/` 子目录。

## 从 Kotlin 编码实践迁移

`kotlin-coding-practices` 已并入 `general-coding-practices`。安装或更新后者，通过客户端插件管理器移除旧 Kotlin 插件。将显式 `kotlin-project-rules` 引用改为 `code-design-rules`；Kotlin 指引保留在其平台参考中。

## 测试环境迁移

待进行中的测试结束并释放设备租约后，移除旧插件 `android-emulator-profile`、`android-device-lock` 和 `qemu-guests`，安装 `test-environments`。三个 skill 和各自的 MCP 服务保留原名。直接调用脚本时，将原插件根目录改为新插件下的同名子目录。

## 更新 Android 工具

`test-environments` 0.2.0 起，两个 Android 组件使用上游 Rust 可执行文件。需要 Node.js 22.18+。首次使用时下载稳定版并校验 SHA-256，后续使用用户缓存。没有稳定版时需要已登录的 GitHub CLI 获取 `main` 构建。已有 Shell 入口仍可用，直接调用 Python 控制器的脚本请改用以下入口并追加原参数。QEMU 服务仍使用 uv。

```bash
# 从已安装的 test-environments 插件根目录执行
node android-tools.mjs android-device-lock --help
node android-tools.mjs android-emulator-profile start-avd --help
```

更新二进制前先结束相关任务。将子命令换为 `update` 获取稳定版、`update --tag <标签>` 选择版本，或 `update --main` 使用主分支产物。重新连接已启动的 MCP 服务后生效。

## 从 Android 设备锁的 `run` 迁移

`android-device-lock` 从 0.6.0 起移除 `run`。将原来的 `run … -- 测试命令` 改为先 `acquire`，成功后自行执行测试并按需 `renew`，确认设备工作停止后 `release`。`acquire` 和 `renew` 的租期最短为 60 秒，默认 1800 秒。为 `acquire` 指定尚不存在的私有 `--token-file` 路径，续租和释放时沿用该路径。三个命令默认在清理 guard 后执行设备端全局 `sync`。仅在接受持久化风险时显式传入 `--no-sync`。参见[租约生命周期和清理示例](plugins/test-environments/skills/android-device-lock/references/lock-lifecycle.md)。
