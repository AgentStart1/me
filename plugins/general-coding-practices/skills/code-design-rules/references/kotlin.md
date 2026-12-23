# Kotlin 与 Android

## 原生机制与执行上下文

- 优先使用 `coroutineScope`、`supervisorScope`、`withContext`、`Flow`、`Channel`、`Mutex`、`Semaphore`、`StateFlow` 和 `SharedFlow` 等协程 API。
- 新设计避免围绕原始 `Thread`、`thread`、`Runnable`、`HandlerThread`、`Executor`、`ExecutorService`、`Future` 或直接管理 Java 线程池展开。隔离必要的 Java 互操作，明确取消和关闭行为。
- 使用 `delay`，而非 `Thread.sleep`。无法避免的阻塞 I/O 放到适当的调度器；计算任务使用适合 CPU 工作的调度器。
- 仅切换调度器并不能让任意阻塞调用支持取消。
- 将 `runBlocking` 限制在小型同步边界，例如 CLI 入口、旧系统集成或无法使用协程测试 API 的测试。说明为什么难以使用挂起接口。

## 任务归属与取消

- 复用生命周期匹配的应用或组件作用域，根据失败隔离需求选择监督机制。
- 映射失败时重新抛出 `CancellationException`，`runCatching` 也会捕获它。
- 在任务的 `finally` 中释放本次操作取得的资源。确需挂起清理时，将 `withContext(NonCancellable)` 限制在必要的清理步骤内，并保证调度器仍可用。

直接调用挂起成员函数或 `suspend () -> T` 类型的属性时，代码从调用方的协程上下文开始执行。把它声明为类成员不会自动绑定对象的作用域。

- 由调用方管理的一次性操作，优先提供 `suspend fun`。
- 需要随对象关闭而停止的操作，避免将挂起函数作为属性交给外部直接执行。优先提供普通函数，在对象的私有作用域中启动任务，内部仍可调用挂起函数。用 `launch` 返回 `Job`，用 `async` 返回带结果的 `Deferred<T>`。只向调用方暴露本次请求的句柄。

参见[资源读取与异步关闭示例](#资源读取与异步关闭示例)。

## 回调与监听器适配

优先使用已有挂起 API。单次回调 API 使用 `suspendCancellableCoroutine`，配合取消清理和能安全处理竞态、最多恢复一次的协议；单独检查 `isActive` 与恢复操作并不构成原子操作。取消时注销回调，释放取消后才交付的资源。重复监听事件使用 `callbackFlow` 和 `awaitClose`，按事件约定选择缓冲方式并处理 `trySend` 失败。适配层放在 API 边界，让调用流程保持顺序式挂起代码的形式。

## 不可变值与状态模型

优先使用 `val` 和 `val x = if (a) b else c` 这样的表达式。只读集合接口和 `val` 不保证深度不可变。

使用携带不可变变体的密封接口或类，以及穷尽的 `when`：

```kotlin
sealed interface LoadState<out T> {
    data object Idle : LoadState<Nothing>
    data object Loading : LoadState<Nothing>
    data class Success<T>(val value: T) : LoadState<T>
    data class Failure(val cause: Throwable) : LoadState<Nothing>
}
```

结果必须非空时使用 `Success<Result>`；仅当不存在结果也是合法成功时，才使用 `Success<Result?>`。通过已有状态管理者（例如 `StateFlow`）发布快照，不修改已发布快照背后的对象。

若多个请求会相互取代，可让 `Loading` 携带请求标识，或在状态管理者中保存标识。更新 `StateFlow` 前先核对标识。

## 并发安全

- 协程路径中避免 `synchronized`、监视器锁、`wait`/`notify`/`notifyAll` 和 `ReentrantLock`。优先采用明确的状态归属、actor、不可变快照、`Mutex.withLock` 或 channel。状态更新锁内避免执行可挂起的 I/O。
- 生命周期作用域限定任务存活时间，但不能阻止旧请求在新请求之后发布结果。在状态管理者提交结果时检查请求标识或代次。

## 接口文档与验证

只有能补充签名未表达的约定时，才使用 KDoc 链接以及 `@param`、`@return` 或 `@throws`。按需说明作用域和调度器的管理责任，以及 Flow 的收集语义。协程测试优先使用 `runTest`。使用协程测试调度器和适当的单元或集成测试验证；Android 生命周期变更也可能需要 Android 测试。

## 资源读取与异步关闭示例

例如，读取器只初始化一次，成功后才接受读取请求。示例使用 `kotlinx-coroutines-core`，父作用域须包含 `Job`。外部管理的 `source` 支持并发读取和协作式取消。

```kotlin
import kotlinx.coroutines.*

interface ResourceSource {
    suspend fun prepare()
    suspend fun read(key: String): String
}

class ResourceReader(
    parent: CoroutineScope,
    private val source: ResourceSource,
    private val reportFailure: (Throwable) -> Unit
) {
    private val lifetime = SupervisorJob(parent.coroutineContext.job)
    private val scope = CoroutineScope(parent.coroutineContext + lifetime)
    private fun <T> Deferred<T>.observeFailure(): Deferred<T> = apply {
        invokeOnCompletion { cause ->
            if (cause != null && cause !is CancellationException) reportFailure(cause)
        }
    }

    private val setup = scope.async(start = CoroutineStart.LAZY) {
        source.prepare()
    }.observeFailure()

    fun initialize(): Deferred<Unit> {
        check(lifetime.isActive) { "Reader closed" }
        return scope.async { setup.await() }
    }

    fun isReady(): Boolean = setup.isCompleted && !setup.isCancelled && lifetime.isActive

    fun resolve(key: String): Deferred<String> {
        check(isReady()) { "Reader is not ready" }
        return scope.async {
            val value = source.read(key)
            ensureActive()
            value
        }.observeFailure()
    }

    fun close() = lifetime.cancel()

    suspend fun awaitClosed() = lifetime.join()
}
```

- 调用 `reader.initialize().await()` 确认初始化成功。各次调用共享 `setup`，分别取得等待句柄，取消一个句柄不会中断已开始的共享初始化。失败后再次初始化仍得到同一失败，需重试时可重新创建读取器。
- `isCompleted` 包含失败和取消，判断就绪时还要排除 `isCancelled`。未就绪时 `resolve()` 直接抛出 `IllegalStateException`。
- 检查通过后若关闭与启动并发，调用方可能取得已取消的句柄。读取任务成功完成即提交结果，已完成的句柄在关闭后仍可取值。读取开始后，取消等待者不会自动停止读取，调用方可以通过返回句柄的 `cancel()` 取消该次读取。
- 即使从未初始化或初始化失败，也要在使用结束时调用 `reader.close()`。它可以重复调用，只取消读取器自己的任务。父作用域仍可运行，父作用域取消也会向下传播。
- Android 中，若读取器归 Activity 所有，可在 [`Activity.onDestroy()`](https://developer.android.com/reference/android/app/Activity#onDestroy()) 直接调用 `reader.close()`，无需启动协程或阻塞主线程。需要确认清理结束时，再从读取器作用域外的有效协程调用 `reader.awaitClosed()`。
- 即使没有人调用 [`join()`](https://kotlinlang.org/api/kotlinx.coroutines/kotlinx-coroutines-core/kotlinx.coroutines/-job/join.html) 或等待者被取消，子任务仍会完成清理。`source` 由外部管理。

由所有者提供线程安全、快速且不抛异常的 `reportFailure`。共享初始化和每次读取各自报告非取消失败，包括清理失败，无需有人等待。初始化等待句柄不重复报告。

本例用 `SupervisorJob` 隔离各次请求的失败，调用方用 `Deferred.await()` 获取结果或观察异常。任务被取消或等待者自身被取消时，`await()` 抛出 `CancellationException`。`Job.join()` 只等待结束，不会转抛目标任务的失败或取消。

## 官方参考

[CoroutineScope](https://kotlinlang.org/api/kotlinx.coroutines/kotlinx-coroutines-core/kotlinx.coroutines/-coroutine-scope/)、[launch](https://kotlinlang.org/api/kotlinx.coroutines/kotlinx-coroutines-core/kotlinx.coroutines/launch.html)、[async](https://kotlinlang.org/api/kotlinx.coroutines/kotlinx-coroutines-core/kotlinx.coroutines/async.html) 和 [Kotlin 取消与超时](https://kotlinlang.org/docs/cancellation-and-timeouts.html)。
