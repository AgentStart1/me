# Swift 与 Apple 平台

## 原生机制与执行上下文

- 对有明确管理者的并发任务，优先使用 `async`/`await`、`async let` 和任务组。
- 协作式执行器上避免 `Thread.sleep`、信号量等待和阻塞队列桥接。使用异步 API 和 `Task.sleep`；不可避免的阻塞互操作应隔离到合适的有界执行器，不要假定 `Task` 会自动将其转移到别处执行。

## 任务归属与取消

- 非结构化 `Task` 需要明确的管理责任和取消机制；不要把 `Task.detached` 当作会继承生命周期或 actor 隔离的子任务。
- 取消是协作式的。传播 `CancellationError`，适时使用 `Task.checkCancellation()`，并处理通过其他错误类型表示取消的 API。不要把管理者的取消转换为普通错误状态。

只服务于当前请求时，用 `try await source.read(key)` 让读取在调用方的任务中响应取消。多个调用方共享一次读取时，由读取器保留[非结构化任务](https://github.com/swiftlang/swift-evolution/blob/main/proposals/0304-structured-concurrency.md#unstructured-tasks)的句柄。

参见[资源读取与异步关闭示例](#资源读取与异步关闭示例)。

## 回调与委托适配

优先使用原生异步 API。将单次完成处理函数封装为 checked continuation，成功或失败时恰好恢复一次。checked continuation 不会自动传播任务取消；应由能安全处理竞态的管理者协调注册、取消和完成，包括注册前已取消的情况。重复的委托或监听器事件使用 `AsyncStream` 或 `AsyncThrowingStream`，明确缓冲策略并在终止时清理。保留必需的委托作为适配层，不要将流程逻辑分散其中。

## 不可变值与状态模型

优先使用 `let`、值类型和带关联值的枚举。`let` 不会冻结可变类的实例。

```swift
enum LoadState<Value> {
    case idle
    case loading
    case success(Value)
    case failure(any Error)
}
```

使用穷尽的 `switch`。仅当缺失值合法时，成功状态才使用 `Value?`。

若新请求会取代旧请求，可用 `case loading(requestID: Int)` 或由 actor 保存标识。

## 并发安全

- 共享状态使用 actor 或已有的隔离管理者。`@MainActor` 用于与 UI 绑定的状态，不应覆盖全部计算。操作挂起期间，actor 可以处理其他任务；提交结果前重新检查请求标识。
- 按隔离约定使用 `Sendable`；没有可验证的边界时，不要通过未经检查的协议遵循来压制违规提示。

## 接口文档与验证

在文档注释中说明管理责任、隔离、取消和错误（使用 `///`，按需补充 Parameters/Returns/Throws）。通过受控异步测试验证取消、actor 重入、被新请求取代的完成结果和任务清理。

## 资源读取与异步关闭示例

下面使用 Swift 6 和支持 `Synchronization.Mutex` 的运行环境，让普通同步回调也能直接发起关闭。

```swift
import Synchronization

final class ResourceReader: Sendable {
    enum ReadError: Error { case closed }
    private let task: Task<String, Error>
    private let waiters = Mutex<[CheckedContinuation<Void, Never>]?>([])

    private var isClosing: Bool { waiters.withLock { $0 == nil } }

    init(read: @escaping @Sendable () async throws -> String) {
        task = Task {
            try Task.checkCancellation()
            return try await read()
        }
    }

    func resolve() async throws -> String {
        guard !isClosing else { throw ReadError.closed }
        try Task.checkCancellation()
        let value = try await task.value
        try Task.checkCancellation()
        guard !isClosing else { throw ReadError.closed }
        return value
    }

    func close() {
        let pending = waiters.withLock { list in
            defer { list = nil }
            return list
        }
        guard let pending else { return }
        task.cancel()
        for waiter in pending { waiter.resume() }
    }

    func waitUntilClosed() async -> Result<String, Error> {
        await withCheckedContinuation { (waiter: CheckedContinuation<Void, Never>) in
            let alreadyClosing = waiters.withLock { list in
                guard list != nil else { return true }
                list?.append(waiter)
                return false
            }
            if alreadyClosing { waiter.resume() }
        }
        return await task.result
    }
}
```

`reader.close()` 先拒绝新请求，在锁外调用可重复执行的 `cancel()`，避免取消处理器重入时死锁。读取必须协作响应取消，在返回或抛错前完成清理。同步释放可用 `defer`。执行器需要运行到任务结束。

空数组表示尚无等待者，`nil` 表示关闭已发起。注册和取走列表使用同一把锁，锁外恢复等待者。提前等待会保留续体，所有者必须调用 `close()`。

需要确认结束时，检查 `await reader.waitUntilClosed()` 返回的 `Result`。取消等待者不会取消清理，也不保证等待立即返回。读取期间可能发生关闭，因此以返回成功值前的最后一次状态检查为交付时点。关闭等待返回的读取结果供所有者检查取消和失败。

## 官方参考

[Swift 并发](https://docs.swift.org/swift-book/documentation/the-swift-programming-language/concurrency/)。
