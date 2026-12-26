---
name: recyclerview-sentinel-viewholder
description: 在聊天、时间线、信息流或顶部刷新列表中，用户尚未滚动 RecyclerView 却看不到前插的新行，或用户明确要求哨兵行时使用。不得因前插自动滚动或打断用户操作。
---

# RecyclerView 哨兵 ViewHolder

## 使用项目的独立性

用项目自身的 UI 数据、adapter 和 AndroidX 依赖实现。渲染、测试和项目指引不得依赖本 AI 插件的名称、文件或安装。必需的构建插件、编译器插件和库照常声明。

## 核心方法

先复现用户尚未滚动列表却看不到前插新行的问题，核对差异计算和滚动偏移。仅在目标布局中验证哨兵能解决该问题后才添加，否则保留原有差异计算。

例如前插 X 时，`[哨兵, A, B]` 变为 `[哨兵, X, A, B]`。哨兵仍在位置 0，X 插入到位置 1。

按前插生效时的状态判断。不得因前插自动回到起点或滚向新行，包括在列表提交回调中。

- **停在起点**（尚未滚动或用户自行回到起点）时，新行应自然可见。
- **停在起点以外**时，保留当前阅读位置。新行留在屏幕外是正常的。
- **正在拖动或惯性滚动**时，让滚动自然继续，不打断用户操作。

## 数据模型

示例为纯占位哨兵保留 `Long.MIN_VALUE`。业务行 ID 必须稳定、互不重复，并避开保留值和 `RecyclerView.NO_ID`。若业务允许这些值，先在 UI 层稳定地映射到无冲突的 ID，做不到时不要套用此例。`withSentinel` 只用于完整列表快照。

```kotlin
sealed interface RowUiModel {
    val stableId: Long

    data object Sentinel : RowUiModel {
        override val stableId = Long.MIN_VALUE
    }

    data class Item(override val stableId: Long, val title: String) : RowUiModel {
        init {
            require(stableId != Sentinel.stableId && stableId != RecyclerView.NO_ID)
        }
    }
}

fun List<RowUiModel.Item>.withSentinel(): List<RowUiModel> =
    listOf(RowUiModel.Sentinel) + this
```

## 差异计算约定

- `areItemsTheSame` 比较行类型和稳定 ID，确保哨兵只与自己匹配。`areContentsTheSame` 比较渲染内容，本例的 Kotlin 模型可用 `==`。
- 启用稳定 ID 时，`getItemId(position)` 必须返回当前行的稳定 ID，且跨行类型唯一。本例若用 `ListAdapter`，可返回 `getItem(position).stableId`。

## ViewHolder 结构

为哨兵和业务行分配不同的 `getItemViewType` 返回值，分别绑定。无论使用占位行还是真实页眉，哨兵高度都必须保持稳定。

- 纯占位行可用间隔，无动态内容，不响应点击、不接收焦点、不干扰无障碍浏览。`0dp` 可用于差异计算，若依赖可见性或动画，须在目标布局验证。
- 已有真实页眉或顶部操作入口可作为稳定首行。保留独立的标识、交互、焦点和无障碍语义，操作交给页眉自己的回调，不套用占位行的点击过滤。验证高度和锚定行为。

只有哨兵时 `itemCount` 仍为 1，[`PREVENT_WHEN_EMPTY`](https://developer.android.com/reference/androidx/recyclerview/widget/RecyclerView.Adapter.StateRestorationPolicy) 不会等到业务行出现。需要等待时显式控制恢复时机。

## Adapter 位置与业务下标

以下换算只适用于同一 adapter 内恰好一个首行哨兵、其余全是业务行的情况。`businessCount` 取自同一快照，不含哨兵。若还有分页占位符或其他行类型，须按实际行结构换算。

```kotlin
private const val SENTINEL_COUNT = 1

fun adapterPositionToItemIndex(position: Int, businessCount: Int): Int? {
    if (position < SENTINEL_COUNT) return null
    return (position - SENTINEL_COUNT).takeIf { it in 0 until businessCount }
}

fun itemIndexToAdapterPosition(index: Int, businessCount: Int): Int? {
    if (index !in 0 until businessCount) return null
    return index + SENTINEL_COUNT
}
```

选中或点击业务行时用 `bindingAdapterPosition` 取局部位置，忽略 `NO_POSITION`、哨兵和越界位置。用 `findViewHolderForAdapterPosition` 查找条目或按用户请求调用 `scrollToPosition`、`smoothScrollToPosition` 时，先将业务下标换算为局部位置，结果为空时跳过操作。全局位置等于局部位置加前置 `LoadStateAdapter` 的当前 `itemCount`，未配置时加 0。

## Paging 说明

- 需要哨兵时，必须在分页流中插入真实的页眉行，与业务行交给同一个 `PagingDataAdapter`。首次展示业务行时，页眉（如 `RowUiModel.Sentinel`）就必须位于该 adapter 的位置 0，后续新行插在它之后。不要向数据库分页源注入哨兵。
- 从中间页刷新或启用前置占位符时也要满足这一条件。若无法保证，先调整分页 UI 行的构造方式，不能等加载到起点再补哨兵。
- 禁止用 [`insertHeaderItem`](https://developer.android.com/reference/kotlin/androidx/paging/PagingData) 实现哨兵。它要等向前加载（`PREPEND`）到达起点才插入页眉，起始页被丢弃时页眉也会移除。若业务行已经显示，RecyclerView 可能保留原来的可见条目，让后补的页眉和新行一起落在屏幕外。
- 禁止直接使用或自行封装 `ConcatAdapter`。只允许用 `withLoadStateHeader`、`withLoadStateFooter`、`withLoadStateHeaderAndFooter` 挂接首尾加载状态，把返回值直接交给 RecyclerView。加载状态行不能充当哨兵。
- `PagingDataAdapter` 不支持 `setHasStableIds`。用差异回调匹配页眉的行类型和稳定标识。

## 验证

- 覆盖空列表、仅有哨兵、首末业务行、无效位置和保留 ID。断言业务下标和局部位置，分别检查前置加载行滚出屏幕后和移除后的全局位置。
- 分别在列表初始加载后和用户自行回到起点停下后前插，确认新行无需主动滚动即可见。停在起点以外时，按稳定 ID 核对前插前后同一可见条目的偏移不变。
- 测试用户在提交列表后、差异生效前开始拖动，以及前插发生在惯性滚动中的情况。确认更新不会中断滚动或事后把用户拉回起点。
- 分页时检查首次展示、刷新和重新加载起始页的行顺序，确认首行哨兵始终唯一且身份不变。
- 在实际 LayoutManager 下检查插入动画和业务行偏移，覆盖哨兵部分可见、完全滚出、反向布局、不同条目高度和真实数据到达前后的状态恢复。
