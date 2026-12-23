# TypeScript 与 JavaScript

## 原生机制与执行上下文

- 使用 promise 和 `async`/`await`。
- 阻塞 I/O、忙等待和重计算不能占用事件循环。使用异步 I/O，昂贵计算交给 worker 或适当的执行池。

## 任务归属与取消

- 明确由请求、组件或服务管理任务。promise 本身不是结构化任务作用域。`Promise.all` 拒绝时，既不会取消同级操作，也不会等待其清理；必须明确定义这些行为。
- 向支持的 API 传递 `AbortSignal`。中止是协作式的，不会取消任意 promise 或回滚副作用。
- 取消后，不要将所有拒绝都归为失败。遵循 API 的中止约定和管理者的信号；中止原因并不总是名为 `AbortError` 的 `Error`。清理计时器、订阅和事件监听器。

只服务于当前请求时，用 `await readText(url, request.signal)` 将请求方的取消信号传给 `fetch`。读取函数无需保存实例字段，可以写成 TypeScript 顶层函数。

多个调用方共享一次读取时，用 `new ResourceReader(signal => readText(url, signal))` 让读取器控制取消。

参见[资源读取与异步关闭示例](#资源读取与异步关闭示例)。

## 回调与监听器适配

优先使用原生 promise API。只在集成边界将单次回调封装为 promise；只结算一次，并显式释放监听器和资源。promise 已结算并不会阻止迟到的回调产生副作用。支持时接入 `AbortSignal`，包括信号已中止的情况，并在完成时移除中止和事件监听器。重复事件使用异步可迭代对象或现有流抽象，限定缓冲容量或定义溢出策略，并在提前退出迭代时清理。DOM 和框架处理函数保留为入口，调用连贯的异步流程。

## 不可变值与状态模型

优先使用 `const`、`readonly` 字段或集合，以及不可变更新方式。`const` 只固定绑定；TypeScript 的 `readonly` 是编译期限制，浅复制或浅冻结也不构成深度不可变。

```typescript
type LoadState<T> =
  | { readonly kind: "idle" }
  | { readonly kind: "loading" }
  | { readonly kind: "success"; readonly value: T }
  | { readonly kind: "failure"; readonly cause: unknown };
```

TypeScript 使用可辨识联合类型和穷尽的 `switch`/`never` 检查。JavaScript 使用带标签的对象，并在边界验证必需字段；JSDoc 可以描述变体，但不会在运行时强制执行。通过已有 store、reducer 或管理者发布完整快照。

若新请求会取代旧请求，可为 `loading` 变体添加 `readonly requestId: number`，或由 store 保存标识。

## 并发安全

发布结果时，即使支持中止，也要检查操作是否仍属于当前请求。

## 接口文档与验证

用 JSDoc/TSDoc 记录取消和订阅约定。使用受控 promise 和模拟计时器验证，包括释放后才完成以及请求乱序的情况。

## 资源读取与异步关闭示例

```typescript
async function readText(url: URL, signal: AbortSignal): Promise<string> {
  const response = await fetch(url, { signal });
  if (!response.ok) {
    await response.body?.cancel();
    throw new Error(`HTTP ${response.status}`);
  }
  return response.text();
}
```

以下 JavaScript 示例用 JSDoc 标明类型，需要支持 `Promise.withResolvers()` 的环境。

```javascript
class ResourceReader {
  #stop = new AbortController();
  #settled;
  #closing = Promise.withResolvers();

  /** @param {(signal: AbortSignal) => Promise<string>} read */
  constructor(read) {
    this.#settled = Promise.allSettled([read(this.#stop.signal)]);
  }

  async resolve() {
    this.#stop.signal.throwIfAborted();
    const [result] = await this.#settled;
    if (result.status === "rejected") throw result.reason;
    this.#stop.signal.throwIfAborted();
    return result.value;
  }

  close() {
    if (this.#stop.signal.aborted) return;
    this.#stop.abort();
    this.#closing.resolve();
  }

  async waitClosed() {
    await this.#closing.promise;
    const [result] = await this.#settled;
    return result;
  }
}
```

构造时就用 [`allSettled`](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Promise/allSettled) 记录读取结果，避免首个等待者到来前发生未处理的拒绝。同步回调直接调用 `reader.close()`。中止信号立即生效，重复调用不会重复触发中止。底层操作须响应信号，在自己的 `finally` 中完成必要清理后再结束。

`resolve()` 在成功交付前再次检查中止信号。提前等待关闭时，即使读取已有结果，也要等到发起关闭。

需要确认结束时，再调用 `await reader.waitClosed()`，检查返回的 `status` 和失败时的 `reason`。返回值供所有者检查读取和清理的结果。需要报告失败时由所有者检查拒绝原因，放弃等待或等待超时不会影响清理。事件循环必须继续运行，不能依赖页面卸载后仍有机会执行异步代码。

## 官方参考

[AbortController](https://developer.mozilla.org/en-US/docs/Web/API/AbortController)、[TypeScript 可辨识联合类型](https://www.typescriptlang.org/docs/handbook/2/narrowing.html#discriminated-unions)。
