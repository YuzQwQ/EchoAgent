## Context

阶段一至四已经建立 capability metadata、按需工具发现、上下文预算和一次性高风险确认，但 `EchoAgent.chat()` 仍由聊天 WebSocket 同步消费。任何较长的搜索或资料整理都会占住当前对话，且主 Agent 的 messages、Memory 和工具循环不适合作为后台任务的共享可变状态。

5A 只验证任务运行时本身：用户从工作台明确创建一个任务，后端在受限 worker 中运行独立 Agent，前端观察状态并取得结果。它不是模型自主委托，也不是持久调度系统。

## Goals / Non-Goals

**Goals:**

- 建立有界、线程安全、可测试的一次性任务状态机。
- 每项任务使用独立内存 messages 和独立上下文预算，不污染主聊天历史或长期记忆。
- 仅向后台 Agent 注册 metadata 明确允许 `background` 的 canonical 只读工具。
- 支持协作取消、失败可见、结果截断、待确认暂停和精确恢复。
- 通过受访问控制的 REST API 和工作台任务面板完成创建、观察、取消、确认和结果阅读。

**Non-Goals:**

- 不增加 `delegate_task` 模型工具，不允许 Echo 自主创建任务。
- 不实现定时、周期、重试、优先级、依赖图、任务持久化或跨重启恢复。
- 不允许后台文件写入、剪贴板写入、窗口截图、观察或系统控制。
- 不承诺强制中断正在进行的单次 LLM/HTTP 调用，不把 Python 线程当作进程沙箱。
- 不把任务 prompt、结果或 trace 自动写入主 Agent Memory、governed learning 或 Vault。

## Decisions

### 1. TaskManager 使用内存记录与有界 ThreadPoolExecutor

`TaskManager` 维护不可外泄内部引用的 `TaskRecord`，状态为 `queued`、`running`、`waiting_confirmation`、`completed`、`failed`、`cancelled`。默认一个 worker，可通过受限配置调整；记录总量、prompt、result 和 activity 均有上限。终态任务按更新时间淘汰，运行任务不被淘汰。

使用 `asyncio.create_task` 会把同步 LLM SDK 继续放在 API 事件循环里；为每个任务创建进程则超出 MVP 的部署复杂度，因此第一版使用线程池。后续执行不可信代码时必须另立进程隔离方案。

### 2. 后台 Agent 使用 InMemoryMemoryManager

新增 `InMemoryMemoryManager`，复用 MemoryManager 的数据形状和检索行为，但任何 flush/force save 都不触碰磁盘。`EchoAgent` 接受可选 memory/runtime mode/context budget 依赖；普通聊天默认行为不变，任务 Agent 使用 `RuntimeMode.BACKGROUND` 和任务预算。

任务可以读取用户明确批准的 Memory/Skill 来源和只读 Vault，但不会加载主会话 messages，也不会把任务对话写回主 Memory。任务最终结果只保留在 TaskManager 记录中。

### 3. 工具在注册时按 runtime mode 过滤

`EchoAgent._register_core_tools()` 仍按原顺序构造 canonical 工具，但仅注册 metadata 包含当前 runtime mode 的实例。聊天模式的 schema 顺序与数量保持不变。5A 为以下工具增加 `background`：当前时间、读取文本、读取剪贴板（仍需确认）、列举窗口、Vault 搜索/读取、Web 搜索/抓取、工具发现和 approved learning 搜索。

后台 Agent 不注册写入、控制、截图、观察、学习候选或主会话历史检索工具。Tool Search 因使用过滤后的 registry，自然无法发现未授权能力，不依赖工具名黑名单。

### 4. 任务确认复用阶段四 continuation

任务 owner 使用 `task:<task_id>`，event sink 捕获 `tool_confirmation_required` 后将任务置为 `waiting_confirmation`。管理员通过任务确认 endpoint 提交 task id、confirmation id 和布尔决定，TaskManager 再调用原任务 Agent 的 `resolve_tool_confirmation()`；批准仍只执行冻结调用一次。

任务确认不通过聊天 WebSocket 根层模态显示，而是在任务面板对应条目中处理。取消等待中的任务会删除 owner 的 pending confirmation。

### 5. REST 轮询优先于第二条实时通道

API 提供：

- `POST /tasks`
- `GET /tasks`
- `GET /tasks/{id}`
- `POST /tasks/{id}/cancel`
- `POST /tasks/{id}/confirmation`

读取使用 read access，创建/取消/确认使用 admin/write access。工作台以约 1.5 秒有界轮询同步；组件卸载或应用离线时停止。与在后台线程回调中直接写聊天 WebSocket 相比，该设计避免跨事件循环并发发送和第二份连接状态。

### 6. 取消是显式的协作取消

queued 任务尽可能取消 future；running 任务立刻标记 `cancelled` 并设置 cancellation event。worker 会在 LLM/tool loop 返回或产出 chunk 时检查，丢弃后续结果；5A 仅允许只读工具，因此无法强杀期间不会产生写副作用。waiting_confirmation 取消会移除 pending token。

## Risks / Trade-offs

- [运行中的网络请求不能立即停止] → UI 明确显示取消已受理；只开放只读工具，worker 返回后不发布结果。
- [进程重启丢失任务] → 5A 明确为运行期任务；持久队列和恢复放到 5C。
- [共享底层模型配置存在并发限额] → 默认单 worker并限制最大并发；错误进入 failed 而不自动重试。
- [任务结果可能包含敏感资料] → API 受访问控制，结果有界，Trace 不复制完整 prompt/result。
- [后台工具 metadata 配错导致能力扩大] → 表驱动测试核对精确工具集合，并验证 Tool Search 无法发现 chat-only 工具。
- [工作区切换时已有任务仍在运行] → 已运行任务保持其当前过程，新任务使用最新配置；第一版不迁移任务。

## Migration Plan

1. 增加配置、InMemoryMemoryManager、Agent runtime-mode 注入和只读 metadata，先证明普通聊天工具 schema 无回归。
2. 实现 TaskManager 状态机、隔离 Agent factory、取消与确认恢复测试。
3. 接入受控 REST API，再实现前端 task service/store/view。
4. 跑 Python 全量、前端 typecheck/test/build、Electron smoke 与 OpenSpec strict validation。
5. 发生生产问题时通过 `ECHO_TASKS_ENABLED=false` 隐藏并拒绝新任务，不影响主聊天链路。

## Open Questions

- 5B 是否让主 Agent 通过 `delegate_task` 创建任务，还是继续要求用户确认后创建。
- 5C 持久化采用 SQLite 还是工作区 JSON journal；5A 不提前锁定。

