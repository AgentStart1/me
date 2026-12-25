# RecyclerView 最佳实践插件

本可移植插件提供 Android RecyclerView 指引，用于创建、审查和重构列表 UI 代码。

## 选择指引

两项 skill 可以分别启用，按当前任务选择即可。

- [RecyclerView 列表](skills/android-recyclerview-best-practice/SKILL.md)涵盖 adapter 选择、差异更新、回收、分页和行状态。功能状态与副作用由独立于框架的 Host 管理，Android ViewModel 可将 Host 适配到视图生命周期。
- [前插与哨兵行](skills/recyclerview-sentinel-viewholder/SKILL.md)用于诊断前插可见性、滚动锚定或插入动画问题，或处理明确的哨兵请求。先确认问题和布局条件。首行哨兵会改变插入位置，不能保证新条目可见。检查滚动和状态恢复，区分纯占位行与可交互的真实页眉。

## 使用项目的独立性

adapter 和哨兵实现归使用插件的项目所有，使用正常 AndroidX 依赖。两个 skill 均不让项目依赖本 AI 插件安装；所需 Android、Gradle 和编译器插件仍为普通依赖。

## 安装与开发

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。
