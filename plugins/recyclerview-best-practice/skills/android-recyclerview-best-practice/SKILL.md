---
name: android-recyclerview-best-practice
description: 实现、调试、审查或重构 Android RecyclerView 列表时使用，涵盖 adapter 更新、行状态、回收、分页、生命周期和性能。
---

# Android RecyclerView 最佳实践

## 使用项目的独立性

使用项目自身的 adapter、状态代码及正常 AndroidX RecyclerView、Paging 依赖。不要将本 AI 插件作为构建或运行前提，不向项目复制其安装路径，也不在项目文档中要求调用其 skill。Android Gradle、编译器插件和其他必需库仍是合法项目依赖。

## 选择 Adapter

除非代码库已有难以兼容的成熟抽象，否则始终选择内置差异计算的 adapter。

1. 数据分页、无限加载、从远端逐页加载，或已经以 `Flow<PagingData<T>>` 暴露时，使用 `PagingDataAdapter<T, VH>`。
2. UI 接收完整不可变列表快照时，使用 `ListAdapter<T, VH>`。
3. 需要自定义 adapter 基类，但数据仍是列表时，使用 `RecyclerView.Adapter<VH>` 配合 `AsyncListDiffer<T>`。
4. 只有更新操作无法适配 `ListAdapter`、`PagingDataAdapter` 或 `AsyncListDiffer` 时，才手动使用 `DiffUtil.calculateDiff`。
5. 避免 `notifyDataSetChanged()`。只有确属命令式、规模很小且不涉及列表的数据状态变更，才使用精确 adapter 通知；局部绑定优先使用 payload。

- 遵循应用已有架构、包结构、命名、绑定技术和依赖版本。
- 除非目标模块使用 Java，否则优先使用 Kotlin 示例。
- adapter API 保持小型：通过 `submitList` 或 `submitData` 输入数据，通过回调输出事件。
- 不要仅为改进 RecyclerView 就引入新架构框架。
- 重构先保持行为等价，再改进差异计算、状态和生命周期安全。

## 行模型与稳定标识

- 使用不可变 UI 模型，让相等判断有意义。
- 提交不可变列表；传给 `submitList` 后不再修改。
- `areItemsTheSame` 检查稳定标识，通常为数据库 ID、服务端 ID 或生成的本地 ID。
- 除非列表确实静态，否则绝不使用 adapter 位置、对象引用或列表下标作为标识。
- 异构行优先使用密封 UI 模型。
- 通过稳定 ID 加行类型判断差异；不把不同类型的行视为同一条目。
- 通过 `setHasStableIds(true)` 启用稳定 ID 时，`getItemId()` 必须与 `areItemsTheSame` 使用的标识一致。
- 行的业务标识与 adapter 的稳定 ID 开关是两个概念。[`PagingDataAdapter`](https://developer.android.com/reference/androidx/paging/PagingDataAdapter) 不支持 `setHasStableIds`，仍须通过差异回调判断条目身份。

## 差异计算与局部更新

每个列表型 adapter 都必须有清楚的差异计算约定。下面的例子只有一种行类型，假定 `ItemUiModel` 的相等性包含全部渲染字段。

```kotlin
object ItemDiff : DiffUtil.ItemCallback<ItemUiModel>() {
    override fun areItemsTheSame(oldItem: ItemUiModel, newItem: ItemUiModel): Boolean {
        return oldItem.id == newItem.id
    }

    override fun areContentsTheSame(oldItem: ItemUiModel, newItem: ItemUiModel): Boolean {
        return oldItem == newItem
    }

    override fun getChangePayload(oldItem: ItemUiModel, newItem: ItemUiModel): Any? {
        return ItemPayload.from(oldItem, newItem).takeIf { it.hasChanges }
    }
}
```

- `areContentsTheSame` 检查渲染内容；UI 字段有派生值时，不能只比较原始实体。
- `getChangePayload` 返回局部变化。[`onBindViewHolder`](https://developer.android.com/reference/androidx/recyclerview/widget/RecyclerView.Adapter) 可能收到合并的 payload，也可能收不到。绑定器必须能完整重建行状态。

以下 `ListAdapter` 使用项目的 `ItemViewHolder`。收到无法处理的 payload 时回退到完整绑定，`bindPayload` 负责合并已知变化并更新当前绑定条目。

```kotlin
class ItemAdapter(
    private val onItemClick: (ItemUiModel) -> Unit
) : ListAdapter<ItemUiModel, ItemViewHolder>(ItemDiff) {
    init {
        stateRestorationPolicy = StateRestorationPolicy.PREVENT_WHEN_EMPTY
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ItemViewHolder {
        return ItemViewHolder.create(parent, onItemClick)
    }

    override fun onBindViewHolder(holder: ItemViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    override fun onBindViewHolder(
        holder: ItemViewHolder,
        position: Int,
        payloads: MutableList<Any>
    ) {
        if (payloads.isEmpty() || payloads.any { it !is ItemPayload }) {
            onBindViewHolder(holder, position)
        } else {
            holder.bindPayload(getItem(position), payloads)
        }
    }
}
```

## ViewHolder 绑定与回收

- 每种 ViewHolder 保持小型、专一。
- 使用传给 `bind` 的条目绑定，不依赖保存的 adapter 位置。
- 尽可能在 `ViewHolder` 构造函数中一次注册点击监听器，点击时读取 `bindingAdapterPosition` 并检查 `NO_POSITION`，或从 `bind` 传递当前绑定条目。
- 每次完整绑定都清除或重置临时视图状态：复选框、启用状态、透明度、进度、选中状态、图片占位，以及依赖条目标识的监听器。
- 不让回收视图携带旧视觉状态。同一条目每次绑定都应得到相同行表现。
- 视图重新绑定时，取消或替换异步图片或协程工作。优先使用感知生命周期的图片加载器。
- 格式化和昂贵计算放在 `onBindViewHolder` 外；在 UI 模型中预计算或使用缓存格式化器。
- `ViewHolder` 不持有 `Fragment`、`Activity`、`ViewModel` 或长生命周期作用域的引用。

## 列表状态与生命周期

- 在 adapter 外管理加载、空、内容、错误、离线和刷新等页面状态。沿用项目已有的状态管理方式，保持状态更新和行模型映射独立于 Android 框架。
- 用稳定 ID 记录选中、展开、滑动状态和待执行操作，不用位置。将行状态映射为不可变的 UI 模型，再提交给 adapter。
- adapter 通过回调报告条目事件，由页面转交给相应的处理逻辑。例如，用户点击展开按钮时，按条目 ID 更新展开状态，再提交新的行模型。不要只修改当前 ViewHolder 中的控件。
- 将导航等一次性请求与可重复渲染的列表状态分开传递。由处理逻辑发出请求，视图负责执行。重新绑定条目时不能重复触发这些操作。
- 按项目已有的生命周期管理列表状态。页面已使用 `ViewModel` 时，可通过它在视图重建期间保留状态。
- 每个视图生命周期只创建一次 adapter，通常在 `onViewCreated`。
- 在 `onDestroyView` 清除 binding 引用。
- 通过 `viewLifecycleOwner.repeatOnLifecycle` 收集 flow。

## Paging 与分区组合

在 Fragment 的 `onViewCreated` 中启动收集，将每代分页数据提交给 adapter。示例中的 `pages` 是项目提供的 `Flow<PagingData<ItemUiModel>>`，`pagingAdapter` 是接收该行类型的 `PagingDataAdapter`。

```kotlin
viewLifecycleOwner.lifecycleScope.launch {
    viewLifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
        pages.collectLatest(pagingAdapter::submitData)
    }
}
```

- 前置和后置加载的页眉、页脚、重试及分页结束 UI 使用 `LoadStateAdapter`。
- 页面级加载、空状态和错误状态观察 `pagingAdapter.loadStateFlow`。
- 不在 adapter 内混用 Paging 快照与手动可变列表。
- 各区段的管理责任、加载状态或更新节奏独立时，页眉、内容、空行和页脚使用 `ConcatAdapter`。

## 布局、滚动与性能

- 选择合适的 `LayoutManager`：`LinearLayoutManager`、`GridLayoutManager`、`StaggeredGridLayoutManager` 或经过测试的自定义管理器。
- 网格有加载页脚时，配置 `SpanSizeLookup`，让全宽行跨越全部列。
- 只有 RecyclerView 尺寸不随条目内容变化时，才使用 `setHasFixedSize(true)`。
- 只有变化动画导致视觉异常且 payload 无法解决时，才禁用变化动画。
- 嵌套 RecyclerView 使用共享 `RecycledViewPool`、稳定的子 adapter，以及经测量确定的预取设置。
- 避免嵌套滚动冲突；复合页面优先用单个多视图类型 RecyclerView 或 `ConcatAdapter`。
- 前插后新行不可见、滚动锚点跳动或插入动画异常时，先核对差异计算得到的插入位置。按稳定标识跟踪同一可见条目，比较插入前后的偏移，并检查 `LayoutManager` 的布局方向、滚动位置和条目高度。
- 不要默认插入哨兵。只有在目标布局中验证稳定首行能解决已复现的问题时，才添加哨兵。仅把插入下标从 0 变为 1，不能保证新行可见。

## 验证

- 单元测试自定义 `DiffUtil.ItemCallback` 的标识、内容相等和 payload 行为。
- 分别测试列表状态到行模型的映射和 adapter 的绑定行为。例如，重排后检查展开状态是否仍属于同一条目，再检查回收重绑是否正确显示该状态且未重复触发导航。
- Paging 测试 `PagingData` 转换和加载状态处理。
- 只有变更影响行布局、选中、空或错误状态、加载状态呈现时，才添加 UI 或截图测试。
