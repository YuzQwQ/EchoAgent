## Why

Echo 已经能用结构化 metadata 标识需要确认的工具，但当前 compatibility policy 仍会直接执行这些调用。随着本地写入、剪贴板读取、窗口截图和视觉外发能力增多，阶段四需要把审计信息升级成真正的执行门禁，让用户在副作用或敏感读取发生前拥有明确决定权。

## What Changes

- 新增一次性工具确认协议：模型请求受保护工具后暂停 tool loop，通过 WebSocket 向当前桌面会话发送脱敏确认请求。
- 用户可以允许一次或拒绝；允许只对被冻结的 canonical tool call 和原始参数生效，拒绝则不运行 executor，并将结构化结果交给模型自然说明。
- 增加确认超时、连接归属、单次消费和断线清理，防止旧确认、跨连接确认或重复点击触发执行。
- 将 capability policy 从默认审计模式切换为强制模式，同时保留显式 compatibility 回滚开关。
- 在日常模式和工作台模式共用的前端根层加入确认对话框，不建立第二套聊天或工具执行逻辑。
- 增加确认请求、处理结果和拒绝/过期的结构化 Trace，所有前端字段保持脱敏和有界。

## Capabilities

### New Capabilities

- `tool-execution-confirmation`: 定义受保护工具的暂停、用户确认、精确恢复、超时/断线处理、WebSocket 协议和双模式确认界面。

### Modified Capabilities

- `agent-capability-policy`: 将声明 `requires_confirmation` 的 canonical 工具从审计后直通改为强制确认，并对未声明 runtime mode 的调用实施拒绝。

## Impact

- 后端：`core/tools/policy.py`、`core/agent.py`、`config.py` 与 `api_server.py`。
- 前端：Agent WebSocket client、消息类型、Pinia 确认状态以及 App 根层确认组件。
- 测试：策略决策、executor 零执行保证、批准/拒绝/超时/跨连接、协议解析和前端状态测试。
- 不新增第三方后端依赖，不修改工具 schema、canonical name、executor、安全沙箱或自然语言触发规则。
