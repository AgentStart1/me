# Python 与 asyncio

## 原生机制与执行上下文

- asyncio 代码优先使用 `async`/`await`；项目 Python 版本支持时（3.11+），使用 `asyncio.TaskGroup`。
- 事件循环线程上避免 `time.sleep` 和阻塞 I/O。使用 `asyncio.sleep` 和异步客户端。适合的阻塞 I/O 可使用 `asyncio.to_thread`；CPU 密集型工作应根据解释器和负载选择进程或其他适当执行器。取消 await 不会强制停止工作线程。
- `asyncio.run` 应位于同步入口边界，不应放入已经运行的事件循环。

## 任务归属与取消

- 独立创建的任务应保留管理者或引用、观察异常，并在关闭时取消并等待其结束。
- 在 `finally` 或范围明确的处理函数中完成清理后，继续传播 `asyncio.CancelledError`。吞掉该异常可能破坏任务组和超时行为。不要仅为将失败转换成应用状态而捕获 `BaseException`。

只服务于当前请求时，直接用 `await source.read(key)`，让读取协程随调用方一起取消。多个调用方共享一次读取时，在运行中的事件循环里用 `ResourceReader(source.read(key))` 创建读取器，由它启动并持有任务。

参见[资源读取与异步关闭示例](#资源读取与异步关闭示例)。

## 回调与监听器适配

优先使用协程 API。单次回调用事件循环管理的 future 桥接，并等待其结果。其他线程发起的回调通过 `loop.call_soon_threadsafe` 调度；在 future 所属事件循环上检查和结算，避免取消或重复完成导致无效状态错误。清理时注销回调。重复事件使用异步迭代器或有明确管理者的 `asyncio.Queue`，定义容量、溢出约定和关闭路径。不要在运行中的事件循环回调内调用 `asyncio.run` 来强行实现顺序行为。

## 不可变值与状态模型

合适时优先使用冻结 dataclass、元组和不可变快照。冻结 dataclass 仅是浅层限制，其可变成员仍需明确管理责任。

将状态建模为独立 dataclass 的联合，例如 `Idle`、`Loading`、`Success(value)` 和 `Failure(cause)`。必需数据通过构造函数传入，只有缺失合法时才使用 `None`，并验证外部输入。Python 类型注解和 `match` 本身不保证运行时类型有效或分支穷尽；使用项目的类型检查器，并显式处理不支持的事件。

## 并发安全

事件循环线程上避免使用线程锁，使用 asyncio 同步原语。

## 接口文档与验证

在 docstring 中说明管理责任、取消、产出的值和清理。异步测试使用项目已有的异步测试集成。通过受控 future 或 event 验证任务清理、异常传播和过时结果，避免依赖实际时间的休眠。

## 资源读取与异步关闭示例

```python
import asyncio
from collections.abc import Coroutine
from threading import Lock
from typing import Any


class ResourceReader:
    _pending: set[asyncio.Task[str]] = set()

    def __init__(self, read: Coroutine[Any, Any, str]) -> None:
        self._loop = asyncio.get_running_loop()
        self._gate = Lock()
        self._closing = False
        self._task = self._loop.create_task(read)
        self._pending.add(self._task)
        self._task.add_done_callback(self._pending.discard)

    def resolve(self) -> asyncio.Future[str]:
        with self._gate:
            if self._closing:
                raise RuntimeError("Reader closed")
        return asyncio.shield(self._task)

    def close(self) -> None:
        with self._gate:
            if self._closing:
                return
            self._closing = True
        self._loop.call_soon_threadsafe(self._task.cancel)

    async def wait_closed(self) -> None:
        await asyncio.wait({self._task})
        if not self._task.cancelled():
            self._task.result()
```

创建、读取和等待使用同一个事件循环。`reader.close()` 也可从没有事件循环的线程调用，它立即拒绝新请求，通过 [`call_soon_threadsafe`](https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.call_soon_threadsafe) 只投递一次取消。原循环必须继续运行。`_pending` 保留任务的强引用，直到读取协程执行完自己的 `finally`，即使调用方已丢弃读取器。

[`shield`](https://docs.python.org/3/library/asyncio-task.html#shielding-from-cancellation) 隔离读取等待者的取消。关闭后可选用 `await reader.wait_closed()` 确认结束。`asyncio.wait` 让等待者能独立取消，`result()` 传播读取失败。需要报告的错误应在任务或完成回调中处理，避免依赖有人等待。

## 官方参考

[asyncio 协程与任务](https://docs.python.org/3/library/asyncio-task.html)。
