# RecyclerView 最佳实践插件

本可移植插件提供 Android RecyclerView 指引，用于创建、审查和重构列表 UI 代码。

## 选择指引

两项 skill 可分别启用。

- [RecyclerView 列表](skills/android-recyclerview-best-practice/SKILL.md)用于选择 adapter、设计差异更新与绑定，处理行状态、生命周期、分页和性能问题。
- [前插与哨兵行](skills/recyclerview-sentinel-viewholder/SKILL.md)用于解决用户尚未滚动列表却看不到前插新行的问题。保留用户的阅读位置，不因前插自动滚动或打断操作。

## 使用项目的独立性

adapter 和哨兵实现归使用插件的项目所有，使用正常 AndroidX 依赖。两个 skill 均不让项目依赖本 AI 插件安装；所需 Android、Gradle 和编译器插件仍为普通依赖。

## 安装与开发

从 [Codex 发行仓库](https://github.com/storytellerF/me.codex) 或 [Claude 发行仓库](https://github.com/storytellerF/me.claude) 安装。维护插件时参阅[源码与打包约定](https://github.com/storytellerF/me/blob/main/DEVELOPMENT.md#可移植源码与客户端生成)。
