## Why

Echo 当前前端由单页 HTML、全局 `window.*` 模块和不断叠加的 CSS 状态组成，日常模式、工作台、Trace、设置与 Electron IPC 已产生明显耦合，导致窗口尺寸、状态同步和交互一致性反复回归。现在需要在保持 Agent Core 与现有 WebSocket 行为稳定的前提下重建前端边界，为后续工具卡片、知识库来源和观察任务提供可持续的用户界面。

## What Changes

- 使用 Vue 3、TypeScript、Vite 和 Pinia 建立新的 Renderer 应用与类型化状态层。
- 保留“轻量日常模式 + 专业工作台模式”，重新设计信息架构、交互层级与统一视觉系统。
- 将文本、图片等用户操作收敛到单一会话服务，日常模式和工作台共享同一个 WebSocket、会话状态和流式回复。
- 将聊天消息、运行 Trace、连接状态、窗口模式和设置拆分为职责清晰的 stores/services。
- 重做工作台会话视图、多行输入、工具事件展示、运行日志和辅助操作。
- 重做日常模式的 Live2D 舞台、字幕、快捷输入和低频操作入口，保持角色为第一视觉焦点。
- 建立安全的 Electron preload bridge，逐步移除 Renderer 对 `require('electron')` 和 Node API 的直接访问。
- 建立 CSS design tokens、统一组件状态和克制的动效规则，逐步移除 Bootstrap 及历史全局样式。
- 添加类型检查、Store/Service 单元测试和关键 Electron UI 流程测试。
- 采用分阶段迁移，在新界面达到功能等价并完成验收前保留旧实现作为开发期回退，不修改 Agent Core、工具 executor 或标准 tool-call 链路。

## Capabilities

### New Capabilities

- `dual-mode-desktop-ui`: Echo 日常模式与工作台模式共享会话、稳定切换并提供一致交互反馈的桌面界面能力。
- `typed-frontend-runtime`: 通过类型化 AgentClient、集中状态和受限 Electron Bridge 管理前端运行过程的能力。
- `frontend-design-system`: 统一视觉 token、组件状态、响应式约束、可访问性和动效规则的界面基础能力。

### Modified Capabilities

无。现有 OpenSpec 能力均属于 Vault 访问与 grounded reading，本变更不改变其后端行为要求。

## Impact

- 新增 Vue/TypeScript/Vite 构建入口、Pinia stores、services、组件与前端测试配置。
- 重构 `frontend/index.html`、Renderer 脚本、样式和 Electron preload/IPC 边界。
- 调整 Electron Builder 的前端构建产物打包方式，但保持 launcher 启动后端的现有职责。
- 保持现有 WebSocket 消息类型兼容；如工具卡片只能从现有 `trace_event` 推导，则不新增后端协议。
- 不修改 `core/agent.py`、工具注册表、工具 executor、自然语言触发边界或后端 memory 语义。
