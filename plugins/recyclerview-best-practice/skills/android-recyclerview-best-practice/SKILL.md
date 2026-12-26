---
name: android-recyclerview-best-practice
description: 实现、调试、审查或重构 Android RecyclerView 列表时使用，涵盖 adapter 更新、行状态、回收、分页、生命周期和性能。
---

# Android RecyclerView 最佳实践

## 使用项目的独立性

使用项目自身的 adapter、状态代码和 AndroidX 依赖。不要把本 AI 插件作为构建或运行前提，不向项目复制安装路径或写入调用要求。Android Gradle 插件、编译器插件及必需库照常声明。

## 选择 Adapter

沿用项目架构、包结构、命名、绑定方式和依赖版本，不要仅为改进列表引入新的架构框架。重构先保持行为等价。目标模块用 Java 时沿用 Java，否则示例优先用 Kotlin。

除非已有成熟抽象难以兼容，否则始终选择内置差异计算的 adapter。保持接口精简，通过提交方法接收数据，通过回调报告条目事件。

1. 分页、无限加载或已有 `Flow<PagingData<T>>` 时，用 `PagingDataAdapter` 和 `submitData`。
2. 完整列表快照用 `ListAdapter` 和 `submitList`。
3. 需要自定义 adapter 基类时，列表差异交给 `AsyncListDiffer`。
4. 只有以上三种方案都无法表达更新时，才手动调用 `DiffUtil.calculateDiff`。
5. 避免 `notifyDataSetChanged()`。只有命令式、范围很小且与列表数据无关的状态变化才手动发精确通知，局部绑定优先用 payload。

禁止直接使用 `ConcatAdapter`，包括声明、构造、增删子 adapter 或自行封装。仅允许通过 Paging 的首尾加载状态便捷方法间接使用。

## 行模型与稳定标识

- 使用不可变 UI 模型，异构行优先用密封类型。所有参与差异计算的列表和条目都必须是不可变快照，提交后不得修改。
- `areItemsTheSame` 比较行类型与稳定标识（数据库、服务端或本地生成的 ID）。除非列表完全静态，绝不用位置、下标或对象引用标识条目。
- 启用 `setHasStableIds(true)` 时，`getItemId` 必须唯一且与差异回调的身份判断一致。[`PagingDataAdapter`](https://developer.android.com/reference/androidx/paging/PagingDataAdapter) 不支持此开关，仍须通过差异回调识别条目。

## 差异计算与局部更新

每个列表都要明确差异约定。`areContentsTheSame` 比较全部渲染字段，包含派生值。只有模型相等性覆盖这些字段时，才直接比较模型值（Kotlin 用 `==`，Java 用 `Objects.equals`）。`getChangePayload` 描述局部变化，无法局部更新时返回 `null`。

[`onBindViewHolder`](https://developer.android.com/reference/androidx/recyclerview/widget/RecyclerView.Adapter) 可能收到合并的 payload，也可能收不到。以下是项目 `ListAdapter` 的三参数重载。两参数重载完整绑定当前行。`ItemPayload` 是项目支持的变化类型，`ItemViewHolder.bindPayload` 合并全部已知变化，从最新行取值，并更新点击时读取的条目。

```kotlin
override fun onBindViewHolder(
    holder: ItemViewHolder, position: Int, payloads: MutableList<Any>
) {
    if (payloads.isEmpty()) return onBindViewHolder(holder, position)
    val changes = payloads.filterIsInstance<ItemPayload>()
    if (changes.size != payloads.size) return onBindViewHolder(holder, position)
    holder.bindPayload(getItem(position), changes)
}
```

## ViewHolder 绑定与回收

- 每种 ViewHolder 保持小巧、职责单一，绑定传入的条目，不缓存位置。尽量在构造时注册一次点击监听器，点击时读当前绑定条目，或检查 `bindingAdapterPosition` 非 `NO_POSITION` 后取条目。
- 完整绑定必须能从任意旧状态重建整行。重置勾选、选中、启用、透明度、进度、图片占位和依赖条目标识的监听器。
- 重绑时取消或替换旧图片请求和协程，优先用感知生命周期的图片加载器。ViewHolder 不持有 Fragment、Activity、ViewModel 或长生命周期作用域。
- 在绑定外完成格式化和昂贵计算，预计算到 UI 模型或缓存格式化器。

## 列表状态与生命周期

- 在 adapter 外管理加载、空、内容、错误、离线和刷新状态。按稳定 ID 记录选中、展开、滑动状态和待执行操作。状态更新和行模型映射独立于 Android 框架。
- 页面将 adapter 上报的事件转交给相应的处理逻辑。例如点击展开时，按 ID 更新状态并提交新的不可变行模型，不只修改当前控件。导航等一次性请求由处理逻辑单独发出，视图执行，重绑不得重复触发。
- 沿用项目的状态管理方式。已有 ViewModel 时可用它在视图重建期间保留状态。每个视图生命周期只创建一次 adapter。
- Fragment 通常在 `onViewCreated` 创建 adapter，用 `viewLifecycleOwner.repeatOnLifecycle` 收集列表 Flow，在 `onDestroyView` 清除 binding。
- 若 `ListAdapter` 非空就表示布局可以恢复，可用 [`PREVENT_WHEN_EMPTY`](https://developer.android.com/reference/androidx/recyclerview/widget/RecyclerView.Adapter.StateRestorationPolicy)。它只判断条目数。

## Paging 与分区组合

在 Fragment 的 `onViewCreated` 中，将项目提供的 `pages: Flow<PagingData<ItemUiModel>>` 逐代提交给同一行类型的 `pagingAdapter`（`PagingDataAdapter`）。

```kotlin
viewLifecycleOwner.lifecycleScope.launch {
    viewLifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
        pages.collectLatest(pagingAdapter::submitData)
    }
}
```

- 业务页眉、分区、内容、空行和页脚由同一个 adapter 用不同视图类型呈现。分页时在分页流中组织这些行，不在 adapter 内混用 Paging 快照与手动维护的可变列表。
- 用 `withLoadStateHeader`、`withLoadStateFooter` 或 `withLoadStateHeaderAndFooter` 挂接首尾的 [`LoadStateAdapter`](https://developer.android.com/reference/kotlin/androidx/paging/LoadStateAdapter)，将返回值直接交给 RecyclerView。默认只展示加载进度和错误，可在错误行提供重试。若需显示分页结束，重写 `displayLoadStateAsItem`，让 `NotLoading` 且 `endOfPaginationReached` 为真时也显示对应行。
- 观察 `pagingAdapter.loadStateFlow` 处理页面加载和错误。显示空状态前还要确认刷新成功且当前没有业务行。

## 布局、滚动与性能

- 按布局选择 LayoutManager，自定义实现须经过测试。网格加载页脚用 `SpanSizeLookup` 跨全部列。
- 仅在条目内容不影响 RecyclerView 尺寸时用 `setHasFixedSize(true)`。只有变化动画引起视觉异常且 payload 无法解决时，才禁用变化动画。
- 复合页面优先用一个 RecyclerView 承载多个区段，避免滚动冲突。嵌套时共享 `RecycledViewPool`，保持子 adapter 稳定，按测量结果设置预取。
- 前插后，若列表停在起点却看不到新行，或出现锚点跳动、动画异常，先核对差异计算得到的插入位置。按稳定 ID 比较同一可见条目前后的偏移，检查布局方向、滚动位置和条目高度。

## 验证

- 单测自定义 `DiffUtil.ItemCallback` 的身份、内容和 payload。payload 为空或含任一未知类型时应完整绑定，多个已知变化合并后应与完整绑定结果一致。
- 分开测试行模型映射与绑定。重排后展开状态仍跟随同一 ID，回收重绑显示正确且不重复导航。
- Paging 测试 `PagingData` 转换和加载状态处理。只有变更影响行布局、选中、空、错误或加载状态呈现时，才添加 UI 或截图测试。
