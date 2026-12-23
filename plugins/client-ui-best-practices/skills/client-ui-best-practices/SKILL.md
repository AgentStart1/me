---
name: client-ui-best-practices
description: 在移动端、Web 和桌面框架中实现、测试、调试、审查或重构客户端 UI 状态、异步行为、生命周期、渲染及 UI 线程性能时使用。
---

# 客户端 UI 最佳实践

在 UI 线程完成渲染，将功能行为放入独立于 UI 框架的 `Host`。UI 观察不可变状态、渲染状态并调用 Host 操作。

## 使用项目的独立性

在项目自身代码和现有架构中实现 Host 与状态边界。不要在项目构建、运行时或文档中加入对本 AI 插件、助手专用包或参数的依赖，也不要要求调用其 agent。实现所需的 UI 框架、编译器或 Gradle 插件和测试库仍属于正常依赖。

## UI 边界

- UI 或事件循环线程可处理短回调、轻量状态协调，以及框架要求的渲染或视图修改。
- 网络、磁盘、数据库、解析、加密、图像处理、排序、分组等非轻量工作移出 UI 线程。
- 渲染和具有 UI 线程约束的 API 调用留在 UI 线程。后台任务不得直接更新 UI 对象。
- 通过感知生命周期的订阅观察状态和副作用，避免视图与收集任务的生命周期失配。

## Host 约定

每个功能 Host 都必须遵循以下约定。

- 管理功能状态、一次性副作用、操作和异步协调。
- 不依赖 UI 控件、视图控制器、composable、组件等框架专用渲染类型。
- 暴露不可变状态、单独的副作用流，以及公开的用户或生命周期操作。
- 按框架选择串行协调方式。轻量协调可用主线程、事件循环或 actor，也可使用注入的独立串行调度器。
- 将 Host 状态修改和副作用发送限制在同一协调上下文内。除非明确需要并发访问状态，否则不要添加锁或并行修改。
- 只把阻塞或 CPU 密集的部分切换到适当的工作执行器，修改状态前先恢复 Host 协调上下文。
- 注入会影响行为的调度器、时钟和异步依赖，让测试能够控制它们。
- 提供明确的取消机制，由 Host 的所有者在生命周期结束时取消其工作。窗口关闭时，解除该窗口的订阅并取消它拥有的 Host。需要跨窗口存活的 Host 应归更长生命周期的组件所有，窗口只订阅和调用它。

## 刷新与取消

将取消保留为控制流。串行执行器和 actor 允许任务在挂起点交错。通过取消、完整操作串行化或请求标识，防止旧任务发布已被取代的状态或副作用。

- 当前请求单独取消且 Host 仍有效时，结束本次加载，保留可用内容或按业务约定恢复状态，继续传播取消。
- 新请求已接管时，旧请求无权提交成功、失败或清除新请求的加载标志。
- Host 生命周期结束时，停止受理新工作，取消自有任务并阻止失效更新。随调用结束的请求由调用方负责取消。

下面用请求代次说明刷新流程。开始刷新、检查代次和提交都在 Host 的协调上下文中执行。

```text
Host(dependencies, dispatchers):
    state  = observable immutable initialState
    effects = observable oneTimeEvents
    scope  = serialScope(dispatchers.coordination)
    generation = 0

    action Refresh:
        scope.launch:
            generation += 1
            request = generation
            state = state.with(loading = true)
            try:
                result = dispatchers.io.run { repository.loadResult() }  # 普通失败返回结果，取消继续抛出
                ensureActive()
                if scope.active and request == generation:
                    state = reduce(state, result).with(loading = false)
            on cancellation:
                if scope.active and request == generation:
                    state = state.with(loading = false)
                rethrow

    close:
        scope.cancel()
```

## 状态、副作用与工作

- 将需要持续渲染的数据发布为不可变状态快照。不要向 UI 直接暴露可变集合或领域对象。
- 导航、临时消息、权限请求和外部操作通过独立的一次性副作用通道发布。接收方生命周期结束后，允许丢弃未消费的事件，无需持久化或向新页面重放。
- 非轻量的可观察数据转换，应在值到达 UI 订阅者之前完成，并调度到适当的工作执行器。
- UI 需要持续跟随数据库变化时，优先订阅可观察查询，按生命周期解除订阅。仅需快照、按需查询或显式刷新时，使用单次读取。阻塞写入通过 Host 命令边界或现有应用写入器执行。
- 保持事件处理函数轻量：将框架事件转换成 Host 操作，不从渲染代码启动业务任务。

## 平台参考

只阅读目标平台对应的参考：

- Android Views 或 Compose 与 Kotlin：[`references/android-kotlin.md`](references/android-kotlin.md)
- iOS 与 Swift：[`references/ios-swift.md`](references/ios-swift.md)
- React：[`references/react.md`](references/react.md)
- 其他桌面或事件循环框架：[`references/desktop.md`](references/desktop.md)

## 验证

- 在单元测试中控制依赖完成顺序，无需启动 UI 即可验证 Host 的状态转换、副作用、错误、取消、过时结果和调度。用受控的未完成请求检查加载状态，随后放行请求并检查结果。
- 分别取消当前请求、被取代的请求和整个 Host，检查加载状态及后续发布。
- 优先用框架原生的进程内 UI 测试驱动交互，检查事件绑定、实际渲染、生命周期和无障碍树中的角色、名称、状态及操作。迁移既有用例时保留业务断言和平台差异。
- 仅在验证真实输入、窗口焦点、系统无障碍桥接等系统行为时保留相应的端到端测试。桌面验证优先选用满足目标条件的隔离 QEMU 客户机。
- 验证短暂的 UI 变化时，优先在触发前订阅原生事件，按来源和顺序核对，限时等待并在结束时退订。若事件被合并，用受控请求保持中间状态，避免从最终结果推断中间画面已显示。稳定结果可等待明确条件。
- 确认昂贵工作不占用 UI 线程，后台工作不直接修改 UI 对象。
- 调查 UI 停顿时，使用平台诊断或性能分析证据。
