# Rust 与异步运行时

## 原生机制与执行上下文

- 复用项目的异步运行时。
- Tokio 中使用异步 I/O、计时器和 channel。通过 `spawn_blocking` 或适当执行池隔离阻塞工作；已经开始的阻塞任务通常无法中止，因此较长的任务应按需提供协作式停止协议。

## 任务归属与取消

- 管理派生任务并观察其结果；丢弃 Tokio `JoinHandle` 会让任务脱离管理，而非取消任务。适当使用任务集合和项目的关闭机制。
- 取消通常通过丢弃 future 实现；验证 `select!` 或超时中使用的操作是否具备取消安全性。Drop 不会回滚外部副作用，也不提供异步清理。需要异步清理的资源应有显式的关闭与确认路径。

只服务于当前请求时，直接在调用方执行 `source.read(key).await`。共享读取需要异步释放资源时，让同一个 Tokio 任务负责读取和收尾。

参见[资源读取与异步关闭示例](#资源读取与异步关闭示例)。

## 回调与监听器适配

优先使用原生 future API。通过运行时的 oneshot channel 桥接单次回调，等待其接收端；转交或保护发送端，确保只有一个回调能完成它。定义接收端或 future 被丢弃时的清理，并释放迟到回调交付的资源。重复事件使用 stream 或有明确管理者的 channel，定义容量、背压策略和退订或关闭行为。不要阻塞运行时工作线程等待回调，以模拟异步返回值。

## 不可变值与状态模型

优先使用不可变绑定和携带各状态专属数据的枚举。

```rust
enum LoadState<T, E> {
    Idle,
    Loading,
    Success(T),
    Failure(E),
}
```

使用穷尽的 `match`。仅当缺失值合法时，才在 `Success` 内使用 `Option<T>`；不要靠 `unwrap` 补救无效的状态模型。

若多个请求会相互取代，可用 `Loading(u64)` 保存请求代次，或由状态管理者持有代次。

## 并发安全

- 优先使用所有权和消息传递。不含 `.await` 的短临界区可以使用标准 mutex；只有设计需要时才使用异步 mutex。不要持有阻塞 mutex 的 guard 跨越挂起点。
- 借用检查无法消除逻辑上的过时结果竞态；发布结果时验证操作标识。内部可变性和共享所有权仍需明确约定。

## 接口文档与验证

使用 rustdoc（`///`）说明所有权、取消安全性、panic 和错误行为，以及运行时要求。使用运行时支持的测试控制机制，验证关闭、future 被丢弃时的行为、所管理任务的完成和被取代的结果。

## 资源读取与异步关闭示例

示例在启用 `rt`、`macros` 和 `sync` 的运行时中创建读取器。`read` 必须能安全地被丢弃，`release` 在被轮询时才开始释放资源。

```rust
use std::{future::Future, io};
use tokio::{
    sync::{oneshot, watch},
    task::{JoinError, JoinHandle},
};

struct ResourceReader {
    stop: Option<oneshot::Sender<()>>,
    worker: JoinHandle<io::Result<()>>,
    result: watch::Receiver<Option<io::Result<String>>>,
}

impl ResourceReader {
    fn new(
        read: impl Future<Output = io::Result<String>> + Send + 'static,
        release: impl Future<Output = io::Result<()>> + Send + 'static,
    ) -> Self {
        let (stop, mut stopping) = oneshot::channel();
        let (tx, result) = watch::channel(None);
        let worker = tokio::spawn(async move {
            tokio::select! {
                biased;
                _ = &mut stopping => {}
                value = read => {
                    if matches!(stopping.try_recv(), Err(oneshot::error::TryRecvError::Empty)) {
                        tx.send_replace(Some(value));
                        let _ = stopping.await;
                    }
                }
            }
            drop(tx);
            release.await
        });
        Self {
            stop: Some(stop),
            worker,
            result,
        }
    }

    fn subscribe(&self) -> Option<watch::Receiver<Option<io::Result<String>>>> {
        self.stop.as_ref().map(|_| self.result.clone())
    }

    fn close(&mut self) {
        if let Some(stop) = self.stop.take() {
            let _ = stop.send(());
        }
    }

    fn wait_closed(self) -> impl Future<Output = Result<io::Result<()>, JoinError>> {
        self.worker
    }
}
```

同步代码可以直接调用 `reader.close()`，无需进入运行时。首次调用取走发送端，此后 `subscribe()` 返回 `None`。读取中收到信号时，[`select!`](https://docs.rs/tokio/latest/tokio/macro.select.html) 丢弃读取 future，再执行 `release`。

`biased` 只规定轮询顺序。读取完成后再用 `try_recv()` 检查关闭信号。以观察到通道仍为空的时刻提交结果，之后即使与关闭并发，已有订阅者仍可收到该结果。丢弃读取器也会关闭发送端。

接收端用 `rx.wait_for(Option::is_some).await` 等待读取结果，不跨 `.await` 持有返回的借用。通道关闭只表示不会再发布结果。

先调用 `close()`，需要确认释放完成时再调用 `reader.wait_closed().await`，检查任务和释放结果。`wait_closed(self)` 消耗读取器，直接交出可等待的 [`JoinHandle`](https://docs.rs/tokio/latest/tokio/task/struct.JoinHandle.html)，避免等待时仍持有关闭信号的发送端。

只有一个调用方能取得句柄。取消等待会丢弃句柄，无法再次等待或取得释放错误，收尾任务仍由运行时驱动。

保持运行时运转至收尾结束，不要对收尾任务调用 `abort()`。读取和释放应以 `Result` 报告失败。读取 panic 可能跳过 `release`，任务被强制中止或运行时提前退出时也无法保证异步释放。需要观察释放失败时由所有者保留句柄并等待。

## 官方参考

[Tokio 平滑关闭](https://tokio.rs/tokio/topics/shutdown)。
