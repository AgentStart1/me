# Android 状态面板源码

本目录维护模拟器和设备锁共用的 MCP Apps UI。`npm run build` 为两个组件分别写入自包含 HTML。修改共享源码后重新生成，不直接编辑生成文件。各上游的 Rust 工具提供 ADB 状态和 MCP stdio 服务，插件启动器将对应 HTML 路径传给 `serve --panel`。

从仓库根目录运行：

```bash
npm ci --prefix plugins/test-environments/android-status
npm run build --prefix plugins/test-environments/android-status
npm test --prefix plugins/test-environments/android-status
node --test tests/android-status/test-tools.mjs
uv run --with playwright==1.62.0 playwright install chromium
uv run --script tests/android-status/test-panels.py
```

浏览器测试使用模拟 MCP Apps 宿主和伪设备快照。产物下载和启动测试使用独立临时目录。可通过 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 选择已有 Chromium。`ANDROID_PANEL_SCREENSHOTS` 可将伪快照预览图输出到已存在目录。

测试覆盖初始结果呈现、刷新、过时快照、未知与空闲或停止的区别、安全文本呈现、租约倒计时、显式序列号截屏，以及响应式和深色布局。运行宿主需支持 MCP Apps，以及 `openai/ui` 全局侧栏入口。不提供设置扩展。
