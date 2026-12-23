---
name: recyclerview-sentinel-viewholder
description: 诊断或修复聊天、时间线、信息流及顶部刷新列表中 RecyclerView 前插可见性、滚动锚定或插入动画问题，或用户明确要求哨兵行时使用。先判断是否适合，不为每个 RecyclerView 都添加哨兵。
---

# RecyclerView 哨兵 ViewHolder

## 使用项目的独立性

哨兵作为项目自身的 UI 数据和 adapter 代码实现，使用正常 AndroidX 依赖。不要让渲染、测试或项目指引依赖本 AI 插件的名称、文件或安装。必需构建插件、编译器插件和库仍为普通项目依赖，可正常声明。

## 核心方法

先检查已有差异计算与滚动锚定行为。只有稳定起始行能解决已证实的前插问题时，才在 adapter 数据开头添加哨兵；否则保留正常差异计算。

没有哨兵时：

```text
old: 1 2
new: 0 1 2
diff: insert item 0 at adapter position 0
```

RecyclerView 和 `LinearLayoutManager` 可能将其解释为在当前锚点之前插入。某些前插流程中，新行的表现像是出现在可见区域之外。

有哨兵时：

```text
old: sentinel 1 2
new: sentinel 0 1 2
diff: insert item 0 at adapter position 1
```

哨兵始终作为稳定首行，将差异插入下标变为 1。但这本身不保证可见性或滚动行为：屏幕外的哨兵仍在可见锚点之前。应结合实际 LayoutManager、滚动位置、反向布局和条目高度，验证预期布局与锚定行为。

## 数据模型

本例保留 `Long.MIN_VALUE` 作为纯占位哨兵 ID，业务行 ID 必须稳定、互不重复，不能占用这个值或 `RecyclerView.NO_ID`。如果业务允许这些值，先在 UI 层进行稳定且无冲突的映射，无法保留独立标识时不要直接套用此例。

```kotlin
sealed interface RowUiModel {
    val stableId: Long

    data object Sentinel : RowUiModel {
        override val stableId: Long = Long.MIN_VALUE
    }

    data class Item(
        val id: Long,
        val title: String
    ) : RowUiModel {
        init {
            require(id != Sentinel.stableId && id != RecyclerView.NO_ID)
        }

        override val stableId: Long = id
    }
}
```

构造提交列表时将哨兵放在首位：

```kotlin
fun List<ItemUiModel>.withSentinel(): List<RowUiModel> {
    return listOf(RowUiModel.Sentinel) + map {
        RowUiModel.Item(id = it.id, title = it.title)
    }
}
```

## 差异计算约定

哨兵必须始终被识别为同一条目。

```kotlin
object RowDiff : DiffUtil.ItemCallback<RowUiModel>() {
    override fun areItemsTheSame(oldItem: RowUiModel, newItem: RowUiModel): Boolean {
        return oldItem::class == newItem::class &&
            oldItem.stableId == newItem.stableId
    }

    override fun areContentsTheSame(oldItem: RowUiModel, newItem: RowUiModel): Boolean {
        return oldItem == newItem
    }
}
```

- 差异回调比较行类型和稳定标识，保证哨兵始终与自己匹配，不与普通行匹配。
- 启用稳定 ID 的 adapter 必须让 `getItemId(position)` 返回 `getItem(position).stableId`。行类型不参与这个返回值，仍须单独保证 ID 唯一。

## ViewHolder 结构

纯占位哨兵的行为应确定、不可交互，并有明确的布局目的。以下常量和方法放在使用 `RowUiModel` 的 `ListAdapter` 中。

```kotlin
private companion object {
    const val VIEW_TYPE_SENTINEL = 0
    const val VIEW_TYPE_ITEM = 1
}

override fun getItemViewType(position: Int): Int {
    return when (getItem(position)) {
        RowUiModel.Sentinel -> VIEW_TYPE_SENTINEL
        is RowUiModel.Item -> VIEW_TYPE_ITEM
    }
}
```

- 纯占位行可用小型间隔，不接收点击或焦点，避免无障碍噪声和动态内容。多次绑定之间保持高度稳定。
- 若产品已有真实页眉或顶部操作入口，可用它作为稳定首行。为它定义独立的行类型、标识、交互、焦点和无障碍语义，不能套用占位行的点击过滤。仍要验证高度和锚定行为。
- 谨慎使用 `0dp` 高度。它可作为纯差异锚点，但若体验依赖可见性或动画，需要在目标布局中测试。
- 哨兵使无内容时的 `itemCount` 也非零，因此 `PREVENT_WHEN_EMPTY` 不会等真实行到达才恢复状态。必要时采用显式恢复策略，或分别管理页眉和内容 adapter。

## Adapter 位置与业务下标

以下转换只适用于恰好一个首行哨兵且其余行全为业务条目的 adapter。使用同一列表快照的业务条目数 `businessCount`，不含哨兵。组合 adapter 时先区分全局位置与绑定 adapter 内的局部位置，不能重复扣除页眉。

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

- 选中或点击时忽略 `NO_POSITION`、哨兵和越界位置。真实页眉的操作通过它自己的回调处理。
- 调用 `scrollToPosition`、`smoothScrollToPosition` 或 `findViewHolderForAdapterPosition` 前，转换条目下标。转换结果为空时不要滚动或查找。

## Paging 说明

优先使用 Paging 内置行为。只有在分页流之外管理顶部行时才使用哨兵，用 `ConcatAdapter` 在分页 adapter 前放一个单行 adapter。

若项目已经在分页管线内构造真实页眉，可先映射到共享行模型再调用 `insertHeaderItem`。仅映射条目不会添加页眉。不要给 `PagingDataAdapter` 设置稳定 ID。

不要向数据库分页源注入哨兵。它属于 UI 结构，不是领域数据。

## 验证

- 验证纯哨兵、首末业务行、空列表、无效位置和保留 ID，分别断言 adapter 位置和用户可见条目下标。
- 在目标布局验证前插前后的可见行和偏移、插入动画、哨兵滚出屏幕、反向布局及真实数据到达前后的状态恢复。
