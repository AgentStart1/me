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

示例为纯占位哨兵保留 `Long.MIN_VALUE`。业务行 ID 必须稳定、互不重复，并避开保留值和 `RecyclerView.NO_ID`。若业务允许这些值，先在 UI 层稳定地映射到无冲突的 ID，做不到时不要套用此例。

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

为哨兵和业务行分配不同的 `getItemViewType` 返回值，分别绑定。

- 纯占位行可用间隔，高度稳定、无动态内容，不响应点击、不接收焦点、不干扰无障碍浏览。`0dp` 可用于差异计算，若依赖可见性或动画，须在目标布局验证。
- 已有真实页眉或顶部操作入口可作为稳定首行。保留独立的标识、交互、焦点和无障碍语义，操作交给页眉自己的回调，不套用占位行的点击过滤。验证高度和锚定行为。

只有哨兵时 `itemCount` 仍为 1，[`PREVENT_WHEN_EMPTY`](https://developer.android.com/reference/androidx/recyclerview/widget/RecyclerView.Adapter.StateRestorationPolicy) 不会等到业务行出现。需要等待时显式控制恢复时机，或让独立的内容 adapter 控制恢复。

## Adapter 位置与业务下标

以下转换仅适用于同一 adapter 内恰好一个首行哨兵、其余全是业务行的情况。`businessCount` 取自同一快照，不含哨兵。组合 adapter 时区分全局位置和绑定 adapter 的局部位置，页眉独立时不要从内容局部位置再减一次。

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

选中或点击业务行时忽略 `NO_POSITION`、哨兵和越界位置。按业务下标查找条目（`findViewHolderForAdapterPosition`）或执行用户请求的定位（`scrollToPosition`、`smoothScrollToPosition`）前，先转换为 adapter 位置。结果为空时跳过操作。

## Paging 说明

- 优先用 Paging 内置行为。只有在分页流外管理顶部行时才使用哨兵，用 `ConcatAdapter` 将单行 adapter 放在分页 adapter 前，不向数据库分页源注入哨兵。
- 在分页流内添加真实页眉，先映射到共享行模型再调用 [`insertHeaderItem`](https://developer.android.com/reference/kotlin/androidx/paging/PagingData)。仅映射条目不会添加页眉。向前加载（`PREPEND`）到达起点时才插入页眉，首页被丢弃时页眉也会移除，不能依赖它常驻。
- 不要给 `PagingDataAdapter` 设置稳定 ID。

## 验证

- 覆盖空列表、仅有哨兵、首末业务行、无效位置和保留 ID。分别断言 adapter 位置与业务下标。
- 分别在列表初始加载后和用户自行回到起点停下后前插，确认新行无需主动滚动即可见。停在起点以外时，按稳定 ID 核对前插前后同一可见条目的偏移不变。
- 测试用户在提交列表后、差异生效前开始拖动，以及前插发生在惯性滚动中的情况。确认更新不会中断滚动或事后把用户拉回起点。
- 在实际 LayoutManager 下检查插入动画，覆盖哨兵滚出屏幕、反向布局、不同条目高度和真实数据到达前后的状态恢复。
