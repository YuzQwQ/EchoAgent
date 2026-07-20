## Context

阶段一为每个 canonical tool 增加了不可变 capability metadata，并用 `CompatibilityToolPolicy` 在 executor 前发出审计事件；阶段三又让 tool loop 能动态发现工具并恢复多轮上下文。当前 `write_text_file`、`read_clipboard`、`screenshot_window` 和 `observe_window` 已声明 `requires_confirmation=True`，但仍会直接执行，因此 metadata 还不是安全边界。

Echo 的聊天入口是同步 Python generator，FastAPI WebSocket 负责消费 generator 并把 chunk/Trace 转发到共享 Vue renderer。确认交互需要跨越一次前后端往返，同时保留原始 assistant tool-call message、未执行参数、动态工具暴露集合和后续 tool loop，不能通过重新解析用户文本或重新请求模型来近似恢复。

## Goals / Non-Goals

**Goals:**

- 在任何受保护 executor 运行前暂停 tool loop，并向发起该对话的 WebSocket 会话发送脱敏确认请求。
- 让批准精确绑定原始 tool call、参数、连接和单次消费；拒绝及异常路径保证零执行。
- 在批准或拒绝后从原 tool loop 位置继续，让模型基于结构化工具结果生成自然回复。
- 日常模式与工作台共用同一个根层确认界面和 AgentClient。
- 提供默认强制、显式兼容回滚和完整的自动化测试。

**Non-Goals:**

- 不根据自然语言判断是否危险，不增加工具别名或 DSML 解析。
- 不修改现有工具 schema、executor、文件沙箱、Vault 只读边界或工具发现算法。
- 不实现永久授权、按目录授权、批量“全部允许”、后台无人值守确认或操作系统级权限提升。
- 不在确认界面展示完整文件内容、剪贴板内容、图像、凭据或原始 JSON 参数。

## Decisions

### 1. 使用可恢复 tool-loop 状态，而不是重新提交用户消息

Agent 将当前 messages、动态暴露工具集合、round、同批剩余 tool calls、已执行结果和 post-tool prompt 状态保存为内部 continuation。遇到确认点时 `_run_tool_loop` 返回 pending 状态，不向该 call 追加 `role=tool`，`chat()` 也不写 assistant memory。批准或拒绝后由 `resume_tool_confirmation()` 从同一 call 恢复。

重新执行 `chat(user_input)` 会重复写 memory，并允许模型生成不同参数；把确认当作普通用户文本又会恢复关键词式隐式控制，因此不采用。

### 2. 确认令牌随机、单次、限时并绑定连接

每个 pending confirmation 使用不可预测 id，内部保存 owner id、tool call id、冻结 kwargs、创建时间和 continuation。解析确认时先原子移除记录，再校验 owner 与超时；重复、跨连接或过期请求均不能执行。WebSocket 断开时清理该 owner 的 pending records。

第一版每个连接同一时刻只处理一个聊天请求；同一 assistant response 含多个受保护 calls 时按原顺序逐个确认，后续 call 在前一个决定前不执行。

### 3. 强制策略只依赖 metadata 和 runtime mode

新增 `EnforcingToolPolicy`：未声明当前 runtime mode 时拒绝；声明 `requires_confirmation` 时返回 `confirmation_required`；其他工具允许。`config.TOOL_POLICY_MODE=enforce` 为默认，`compatibility` 保留一个发布周期作为回滚路径。策略不查看工具名或自然语言，也不修复参数。

参数 JSON 无效时沿用原错误链路，不弹确认，因为没有可冻结的合法调用。确认发生在 canonical name、发现可见性和参数解析成功之后、executor 之前。

### 4. 拒绝是结构化工具结果，不是伪造成功

用户拒绝、确认过期或模式不支持时，后端向原 tool call 追加 `ok=false` 的 JSON tool result，分别使用 `confirmation_denied`、`confirmation_expired` 或 `runtime_mode_denied`。模型随后必须自然说明结果，不得把原始 JSON 直接展示给用户。

### 5. WebSocket 使用专用确认事件

服务端发送 `tool_confirmation_required`，字段限定为 `confirmation_id`、`tool`、`action`、`risk_level`、`access`、`target`、`message` 和 `expires_at`。`target` 只允许来自白名单标量字段并截断；`content`、剪贴板值、base64、headers 和完整 arguments 永不发送。

客户端回应 `tool_confirmation`，只包含 `confirmation_id` 与 `approved`。处理结果继续复用现有 `chunk/done/error/trace_event`，不创建第二条 WebSocket。

### 6. 根层模态覆盖两种 UI 模式

Pinia `confirmation` store 维护单个当前请求。`App.vue` 监听 AgentClient 事件并渲染根层 `ToolConfirmationDialog`，因此 daily/workbench 切换不会丢失确认。对话框只提供“允许一次”和“拒绝”，带明确工具、目标、访问类型和超时提示；键盘 Escape 等价于拒绝，不提供模糊关闭。

## Risks / Trade-offs

- [同步 generator 被暂停后进程重启会丢失 continuation] → pending 仅驻留内存，重启视为拒绝；第一版明确不持久化未执行操作。
- [模型一次请求多个受保护工具导致连续弹窗] → 严格串行并逐项确认，不提供危险的批量授权；通过 UI 显示具体工具和目标。
- [旧客户端不认识确认事件而看似无回复] → launcher 与 renderer 同步发布；服务端仍发 Trace，且 compatibility 配置可临时回滚。
- [确认期间连接断开] → owner 清理确保 executor 不运行；重连后用户需要重新发起任务。
- [批准后 executor 执行成功但连接随即断开] → 仍保留现有工具真实执行语义，Trace 和模型消息可能无法送达；本阶段不引入事务回滚。
- [全局 Agent 被多个连接共享] → confirmation id 同时绑定 owner，跨连接无法批准；长期多会话隔离留给阶段五或独立会话改造。

## Migration Plan

1. 先引入 policy 与 continuation 数据结构，默认测试使用强制模式，保留 compatibility 类和配置。
2. 接入 WebSocket owner、确认事件和恢复入口，再接入 Vue 根层对话框。
3. 用 FakeLLM/FakeTool 验证批准前零执行、单次执行、拒绝/过期/跨连接零执行以及 messages 顺序。
4. 运行后端全量测试、前端 typecheck/test/build 和 OpenSpec strict validation。
5. 发布异常时将 `ECHO_TOOL_POLICY_MODE=compatibility` 回滚为审计直通，不回滚工具 metadata 或协议代码。

## Open Questions

- 是否在下一版本增加“本会话对同一工具与目标临时授权”；本阶段坚持逐次确认。
- 是否需要将确认卡片同步到独立 Trace 窗口；第一版只在主 renderer 根层交互，Trace 仍可观察。

