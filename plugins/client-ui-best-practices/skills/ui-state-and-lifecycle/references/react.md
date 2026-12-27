# React Host

Host 不依赖 React 组件和 hook。组件订阅 Host 的不可变快照并分发操作，不管理功能业务逻辑。

这里的 `host` 由上层拥有。示例使用客户端渲染，省略副作用订阅。Host 在内部启动和跟踪请求，关闭时中止在途工作，将预期的业务失败归约为状态。项目的 `handleRefreshRejection` 区分取消与意外失败，处理后不再抛错。

```tsx
import { useCallback, useSyncExternalStore } from "react"

interface ProfileHost {
  getSnapshot(): ProfileState
  subscribe(listener: () => void): () => void
  refresh(): Promise<void>
  close(): void
}

function ProfileScreen({ host }: { host: ProfileHost }) {
  const subscribe = useCallback(
    (listener: () => void) => host.subscribe(listener),
    [host],
  )
  const state = useSyncExternalStore(subscribe, () => host.getSnapshot())
  return <ProfileView state={state} onRefresh={() => void host.refresh().catch(handleRefreshRejection)} />
}
```

- 使用 [`useSyncExternalStore`](https://react.dev/reference/react/useSyncExternalStore) 或项目等效适配层。状态未变化时复用同一个不可变快照，保持订阅函数稳定，切换 Host 时重新订阅。
- 副作用使用独立的可消费通道，不将临时事件编码为持久渲染状态。
- 可在 JavaScript 事件循环上协调轻量更新。耗时计算交给 worker 等后台机制，避免 Host 同步阻塞渲染。
- 组件卸载时解除订阅。组件拥有的 Host 随组件生命周期结束而关闭，由上层传入并管理的 Host 由其所有者关闭。
- 单个 JavaScript 事件循环不会让完整异步请求串行化。通过中止信号和／或请求标识，防止已被取代的完成结果覆盖当前快照；不要将取消发布为错误。
