# iOS 与 Swift Host

Host 不依赖 `UIView`、`UIViewController` 和 SwiftUI `View` 类型。使用 actor 或注入的串行执行器协调 Host，轻量状态更新可在 `MainActor` 上完成。通过项目观察机制分别发布不可变状态和一次性副作用。

Host 持有私有刷新任务，关闭后拒绝新请求。假设项目提供符合 `Sendable` 的 `ProfileRepository` 协议、`Profile` 和不可变 `ProfileState`。仓库将表示取消的底层错误归一为 `CancellationError`。`reducing` 处理成功或普通失败并结束加载，`endingRefresh` 仅结束加载。示例省略状态订阅和副作用通道。

```swift
actor ProfileHost {
    private let repository: any ProfileRepository
    private(set) var state = ProfileState()
    private var refreshGeneration = 0
    private var closed = false
    private var refreshTask: Task<Void, Never>?

    init(repository: any ProfileRepository) {
        self.repository = repository
    }

    @discardableResult
    func refresh() -> Task<Void, Never>? {
        guard !closed else { return nil }
        refreshTask?.cancel()
        refreshGeneration += 1
        let generation = refreshGeneration
        state = state.loading()
        let task = Task { await self.loadProfile(generation) }
        refreshTask = task
        return task
    }

    private func loadProfile(_ generation: Int) async {
        guard !closed, generation == refreshGeneration else { return }
        defer {
            if generation == refreshGeneration { refreshTask = nil }
        }
        do {
            let result: Result<Profile, Error>
            do {
                try Task.checkCancellation()
                result = .success(try await repository.loadProfile())
            } catch let cancelled as CancellationError {
                throw cancelled
            } catch {
                result = .failure(error)
            }
            try Task.checkCancellation()
            guard !closed, generation == refreshGeneration else { return }
            state = state.reducing(result)
        } catch {
            if !closed, generation == refreshGeneration {
                state = state.endingRefresh()
            }
        }
    }

    func close() {
        closed = true
        refreshTask?.cancel()
    }
}
```

`await host.refresh()` 只等待 actor 受理操作。刷新任务在 Host 内处理取消，结束当前加载且不发布普通失败。所有者退出时解除订阅并调用 `await host.close()`。Host 请求取消并拒绝迟到结果，底层工作须配合取消。

- UIKit 和 SwiftUI 渲染保留在 `MainActor`，同时不让独立于框架的 Host 依赖 UI 类型。
- 阻塞或 CPU 密集工作通过注入的工作依赖执行，不在 `MainActor` 执行。
- 临时导航和呈现请求与持久状态分别建模。
- actor 在跨越 `await` 时可重入。应用异步结果前，拒绝被取代的请求、取消先前工作，或串行执行完整操作。
