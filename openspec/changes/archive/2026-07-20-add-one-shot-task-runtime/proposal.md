## Why

Echo 当前所有工作都占用主聊天请求，长时间的 Vault/Web 检索会阻塞对话，也没有可观察、可取消的任务生命周期。阶段 5A 先建立用户显式发起的一次性任务运行时，为后续受限子 Agent 和调度能力提供隔离且可测试的基础。

## What Changes

- 新增内存态 `TaskManager` 与 `queued/running/waiting_confirmation/completed/failed/cancelled` 状态机。
- 每个任务使用独立 `EchoAgent` 和内存会话，不读取或写入主聊天 messages，不把任务结果自动写入长期记忆。
- 第一版只允许 metadata 明确声明 `background` 的只读工具；不提供文件写入、剪贴板控制、窗口截图或观察能力。
- 受保护后台工具若未来被允许，可复用阶段四的一次性确认状态并由任务 REST API 恢复；取消或进程结束不得隐式执行。
- 新增受访问控制的任务 REST API：创建、列表、详情、取消和确认；工作台使用有界轮询，不建立第二条聊天 WebSocket。
- 工作台新增“任务”视图，用于手动创建任务、查看状态与结果、取消运行和处理待确认操作。
- 增加并发数、任务数量、输入长度、结果长度和任务上下文预算配置；默认单 worker，避免无界后台负载。

## Capabilities

### New Capabilities

- `one-shot-task-runtime`: 定义一次性任务生命周期、独立上下文、后台执行、协作取消、结果回传、REST 控制和运行期保留边界。

### Modified Capabilities

- `agent-capability-policy`: 明确后台 Agent 只注册和暴露 metadata 允许 `background` 的 canonical 工具，并默认限制为只读能力。
- `tool-execution-confirmation`: 将一次性确认的 owner 扩展到后台任务，并定义任务等待确认和通过受控 API 恢复的行为。
- `dual-mode-desktop-ui`: 在工作台增加共享运行时任务面板，日常模式和主聊天逻辑保持不变。

## Impact

- 后端新增任务运行时模块和内存记忆实现，调整 `EchoAgent` 依赖注入、runtime mode 工具注册及后台提示边界。
- `api_server.py` 新增任务 REST models/endpoints；不改变现有聊天 WebSocket 消息语义。
- 前端新增 task service、Pinia store、类型和 Workbench 任务视图。
- 更新少量只读工具 metadata 以允许 `background`；canonical name、schema 和 executor 保持不变。
- 不新增第三方依赖，不提交 Git，不实现定时任务、任务持久化、自动重试或模型自主委托。
