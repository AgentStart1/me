# Android 与 Kotlin Host

Host 必须在私有 `hostScope` 中启动和管理业务协程，不得借用调用方作用域执行刷新。注入的 `dispatcher.coordination` 可使用 `Dispatchers.Main` 处理轻量状态更新，也可使用独立串行调度器。测试时换用可控的测试调度器。阻塞 I/O 和密集计算交给适合的工作调度器。

使用项目的 `ProfileState` 和纯函数 `reduce` 处理成功与普通失败。

```kotlin
class ProfileHost(
    private val repository: ProfileRepository,
    private val dispatcher: AppDispatcher,
) {
    private val hostScope = CoroutineScope(SupervisorJob() + dispatcher.coordination)
    private val _state = MutableStateFlow(ProfileState())
    val state = _state.asStateFlow()
    private val _effects = MutableSharedFlow<ProfileEffect>()
    val effects = _effects.asSharedFlow()
    private var refreshGeneration = 0L // 仅由 hostScope 的协调流程修改。

    fun refresh() = hostScope.launch {
        val generation = ++refreshGeneration
        _state.update { it.copy(isLoading = true) }
        try {
            val result = try {
                Result.success(withContext(dispatcher.io) { repository.loadProfile() })
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                Result.failure(failure)
            }
            ensureActive()
            if (generation == refreshGeneration) {
                _state.update { it.reduce(result).copy(isLoading = false) }
            }
        } catch (cancelled: CancellationException) {
            if (hostScope.isActive && generation == refreshGeneration) {
                _state.update { it.copy(isLoading = false) }
            }
            throw cancelled
        }
    }

    fun close() = hostScope.cancel()
}
```

调用方取消当前 `Job` 时，协程自身已经失效，仍须检查 **Host 作用域** 是否有效以及当前代次是否匹配。新刷新已接管或检查时 Host 已关闭，就跳过更新。所有者在生命周期结束时调用 `close()`，后续启动得到已取消的任务。协程取消是协作式的，已通过检查的代码可以完成无害的内部收尾。若仍有订阅者能收到状态更新，须防止失效更新影响它们。

- Compose 中所有驱动渲染的状态都必须转为 Compose `State`。收集 Flow 时使用 `collectAsStateWithLifecycle()` 等感知生命周期的 API。View 系统中使用 `repeatOnLifecycle` 等方式收集渲染状态。
- 在 UI 管理者启动、感知生命周期的协程中收集一次性副作用。
- CPU 密集的 Flow 操作符放在 `flowOn(dispatcher.default)` 上游。
- 诊断主线程工作时，使用 `StrictMode`、显式 Looper 断言和性能分析器。
