## Context

当前 Renderer 在 `index.html` 中顺序加载约二十余个普通脚本，各模块通过 `window.*` 暴露和查找依赖。`workbench.js` 同时处理聊天、Trace、模式切换、窗口 IPC、输入、复制和日志分离；日常输入与工作台输入又各自实现发送流程。UI 状态分散在 Store、局部变量、DOM style 和 body class 中，Electron 主窗口仍使用 `nodeIntegration=true`、`contextIsolation=false` 和 Renderer 直接 `require('electron')`。

后端已经拥有稳定的流式聊天与结构化 Trace 事件。重写应把这一协议视为兼容边界，而不是重新设计 Agent。新旧 Renderer 需要在迁移期间可独立启动和验收，避免一次替换所有 Live2D、音频、Observer 和设置能力。

## Goals / Non-Goals

**Goals:**

- 建立 Vue 3 + TypeScript 的组件和状态架构，消除脚本加载顺序与非必要全局变量依赖。
- 让日常模式与工作台共享单一 AgentClient、SessionStore 和当前运行期会话。
- 重建高频交互：发送、流式回复、滚动、长文本输入、连接反馈、模式切换和错误恢复。
- 让工作台清晰呈现会话、工具事件和 Trace，同时让日常模式保持轻量、角色中心。
- 使用受限 preload API 隔离 Renderer 与 Electron/Node 权限。
- 在迁移结束前保持现有后端协议、Agent Core 和本地工具行为不变。

**Non-Goals:**

- 不实现多会话、跨启动聊天持久化、账号系统或云同步。
- 不修改模型 tool-call 决策、工具 loop、工具 executor 或后端 memory。
- 不在本次重写中增加自然语言关键词触发或工具别名。
- 不重做 Live2D 模型资产、TTS/STT 算法或 Observer 分析算法。
- 不为了框架统一把 Trace 独立窗口改成第二条 WebSocket 或第二个 AgentSession。
- 不要求首个迁移提交立即删除旧 Renderer；删除发生在功能等价验证后。

## Decisions

### 1. 使用 Vue 3、TypeScript、Vite 和 Pinia

Vue 单文件组件适合从现有 HTML/CSS 渐进迁移，Composition API 可把 Live2D、音频和 IPC 适配为 composables。TypeScript为 WebSocket、Trace、消息和 IPC payload 建立显式契约。Pinia 只承载跨组件运行状态，不把局部 hover、展开和输入高度等短生命周期状态集中化。

第一版不引入 Vue Router。日常模式、工作台与设置属于同一个运行上下文，由 RuntimeStore 的 shell mode 与组件条件渲染控制。

### 2. AgentClient 是唯一聊天传输入口

`AgentClient` 负责连接、重连、发送和把原始 WebSocket payload 解析为类型化事件。`SessionStore.sendText()`、`sendImage()` 等 action 是 UI 的统一命令入口；日常输入与工作台输入不得直接操作 WebSocket。

服务端返回的 `user_input` 继续用于 STT 回显。前端主动发送的文本先写入带 client id 的本地消息，并对可能的服务端回显去重。流式 assistant 消息以稳定 message id 增量更新，`done` 后再完成状态转换。

### 3. 状态按所有权拆分

- `SessionStore`: user/assistant/system 消息、当前流式消息、发送和生成状态。
- `TraceStore`: Trace 事件、级别过滤、清空、复制摘要与独立窗口快照。
- `RuntimeStore`: 连接状态、daily/workbench mode、TTS、Observer 和运行错误。
- `SettingsStore`: 服务地址、工作目录、令牌显示状态和持久化设置。

Store 不查询 DOM。视觉组件通过 props、events 和 Store actions 通信；Electron 主进程状态只通过 bridge 返回或推送。

### 4. 双模式使用同一 Renderer 应用

主窗口只挂载一个 Vue App、一个 AgentClient 和一组 Stores。模式切换改变布局并调用 `setShellMode()`，不重新加载页面、不重新连接 WebSocket、不复制消息数组。Electron 在进入工作台前保存 daily bounds，并在退出时恢复实际 bounds 与置顶状态。

Trace 独立窗口是同一 TraceStore 的只读外部视图。分离期间主工作台隐藏内嵌 Trace；关闭独立窗口后恢复。独立窗口不持有 AgentClient。

### 5. 工作台采用任务导向的信息架构

工作台使用稳定的标题/导航、会话主区和 Composer。聊天消息提供清晰的 user/assistant 层级；可从 `trace_event` 可靠关联的信息以紧凑工具状态卡展示，完整工程日志放入 Trace 视图或独立窗口。原始 JSON 默认不直接铺开。

Composer 支持 1 至 8 行自适应、Enter 发送、Shift+Enter 换行、粘贴多行、发送后恢复高度，并为断线、发送中和生成中提供明确状态。聊天与 Trace 各自维护滚动语义，不因整体重绘丢失文本选择或用户正在查看的位置。

### 6. 日常模式保持角色中心

Live2D 舞台占据主要视觉空间，字幕、快捷输入和少量高频控制叠加其上。低频功能进入统一菜单或设置，不让控制栏持续堆叠。切换到工作台不会通过容器缩放永久改变模型 scale；Live2D 布局使用独立、可复现的 daily/workbench 尺寸约束。

### 7. 建立轻量设计系统，不继续依赖 Bootstrap

使用原生 CSS variables 定义颜色、间距、圆角、阴影、层级和动效时长。Vue 组件使用 scoped styles 或明确的 component layer。Lucide Vue Next 提供图标。

日常模式允许有限透明材质；工作台使用雾白/中性实体表面、炭黑文字、冷灰边框和暖珊瑚品牌强调色。成功、警告、错误使用独立语义色。避免全局重玻璃、紫蓝 AI 渐变、嵌套卡片和持续装饰动画。

### 8. Electron API 通过 preload 白名单暴露

定义 `window.echoDesktop` 类型接口，只暴露窗口模式、目录选择、关闭应用、Trace 窗口和必要事件订阅。迁移全部调用并验证后，将 Renderer 改为 `nodeIntegration=false`、`contextIsolation=true`，移除 `window.require` 和 `webSecurity=false` 的非必要使用。

所有事件订阅 API 必须返回 unsubscribe，避免热重载和组件重挂载造成重复监听。

### 9. 渐进迁移而非原地大爆炸重写

迁移顺序为：构建基础 → 类型与 services/stores → 工作台 → 日常模式 → 设置与辅助能力 → Electron 安全收口 → 删除旧实现。开发期通过独立 Vite entry 或显式开关选择新 Renderer；每阶段达到功能等价后再迁移下一块。

## Risks / Trade-offs

- [双实现迁移期增加维护成本] → 限制迁移周期，建立功能矩阵，每个阶段完成后立即停止修改对应旧模块。
- [Vite 构建改变 Electron 打包路径] → 先在开发模式和 unpacked launcher 验证，再调整 builder files；保留可回退的旧入口直到打包验收完成。
- [前端主动消息与 STT 回显重复] → 为客户端发送消息分配 id，并保留内容/时间窗口去重作为兼容回退。
- [Trace 无法完整表达聊天中的工具卡片] → 只展示可由结构化事件证明的状态；不猜测工具结果，不因此修改 Agent Core。
- [关闭 Node 权限影响现有 Live2D 或录音] → 先盘点真实依赖并迁移 IPC；浏览器标准 API 保持在 Renderer，系统能力进入 preload。
- [透明窗口在不同 DPI 下布局波动] → 对 daily/workbench 定义稳定 bounds、min/max constraints，并使用 Electron/Playwright 多尺寸截图验收。

## Migration Plan

1. 建立 Vite/Vue/TypeScript、design tokens、类型声明和新 Renderer 开发入口。
2. 实现 AgentClient、ElectronBridge、四个 Stores，并为协议解析和流式消息增加单元测试。
3. 重写工作台会话、Composer、工具状态和 Trace，连接现有后端做功能等价验收。
4. 迁移 Live2D 舞台、字幕、快捷输入、TTS/STT 和 Observer 到日常模式组件。
5. 迁移设置、近期历史、Motion 与 Trace 独立窗口，统一通知和键盘交互。
6. 切换 preload 安全边界，关闭 Node integration，验证目录选择、窗口模式和辅助窗口。
7. 删除 Bootstrap、旧全局脚本和失效 CSS，更新 Electron Builder 并重新导出 launcher。

每一步均保持后端可独立运行。若新 Renderer 阻断核心聊天，可暂时回到旧入口，而不是回退后端或工具能力。

## Open Questions

- 工具卡片第一版是否仅显示当前 Trace 能稳定提供的字段，还是后续另立变更扩展 WebSocket 工具事件关联 id。
- 工作台左侧导航在第一版是否只包含“会话 / 运行日志 / 设置”，待功能增长后再引入可折叠结构。
- 日常窗口的最终默认尺寸与 Live2D 构图需要通过视觉原型和多 DPI 实机截图确定。
