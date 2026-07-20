## Context

第一阶段已经为工具增加显式 metadata，并将上下文分成 session、memory、knowledge、skill、policy 来源，但 skill 仍为空，Memory 仍由原有自动行为层管理。第二阶段需要增加长期学习入口，同时保持 Echo 已确立的原则：后端不解析自然语言、不猜工具名、只接受标准 tool call，任何会改变长期行为的内容必须经过用户审核。

## Goals / Non-Goals

**Goals:**

- 让模型能够提出结构化 Memory/Skill 候选，但不能直接使其生效。
- 为候选提供本地、原子、可验证的状态存储。
- 让用户在工作台查看完整候选并明确批准或拒绝。
- 让已批准内容以受限、可诊断的来源进入上下文。
- 沿用现有 HTTP 权限、工具安全、Trace 脱敏和工作目录切换机制。

**Non-Goals:**

- 不基于关键词或句式自动创建候选。
- 不在每轮对话后额外调用 LLM 做自动反思。
- 不自动批准、修改或删除已有 Memory/Skill。
- 不实现语义 Skill 检索、Tool Search、多会话同步或云端学习。
- 不写入 Obsidian Vault，也不迁移现有 conversation.json。

## Decisions

### 1. 候选生成只通过 canonical tool call

新增 `propose_learning_candidate(kind, title, content, reason)`。模型只有返回标准 tool call 时才能创建候选；普通文本、DSML、别名和后端关键词规则均不能触发。工具结果必须明确状态为 `pending`，最终回复不得声称已经记住或已经启用。

选择工具入口而不是每轮后台反思，是为了避免固定的额外模型成本，并让候选创建进入现有 tool loop、Trace 和错误处理链路。

### 2. 使用独立 LearningStore

候选保存到当前 `WORKSPACE_ROOT/.echo/learning/candidates.json`，不混入 conversation.json。文件结构带 schema version，写入使用同目录临时文件加 `os.replace`，进程内使用锁。

候选字段：

- `id`
- `kind`: `memory` 或 `skill`
- `title`
- `content`
- `reason`
- `status`: `pending`、`approved`、`rejected`
- `created_at`
- `reviewed_at`
- `review_note`

完全相同的 kind/title/content 若已经 pending 或 approved，则返回已有候选，避免重复堆积。

### 3. 内容先校验再落盘

标题、正文、理由和审核备注使用固定长度上限。候选内容若匹配 API key、Authorization、私钥或明显凭据赋值模式，则拒绝创建，不做“部分脱敏后继续保存”，避免用户误以为原始敏感值已安全保存。

候选不得包含路径或可执行附件。Skill 只保存 Markdown 风格的过程文本，不保存脚本、二进制或外部引用抓取结果。

### 4. 审核 API 复用现有权限

- `GET /learning-candidates?status=...` 使用 read access。
- `POST /learning-candidates/{id}/review` 使用 admin/write access。
- review body 只允许 `approve` 或 `reject` 及可选 note。

状态只允许从 pending 转为 approved/rejected；重复同一决定保持幂等，冲突决定返回明确错误。API 返回结构化、无正文的 review Trace，前端写入现有 TraceStore。

### 5. 只有 approved 内容进入上下文

每轮 chat 在工具决策前读取已批准候选：

- approved memory 聚合成一个 memory system message。
- approved skill 聚合成一个 skill system message。
- pending/rejected 不参与上下文。

上下文使用总字符预算和条目上限，优先保留最近批准内容；预算只约束学习来源，不改变普通对话消息。Memory 被明确标记为用户批准的事实/偏好数据，不得当作工具调用指令；Skill 被明确标记为用户批准的过程说明，只在任务相关时采用。

### 6. 工作目录切换同步 LearningStore

`EchoAgent.refresh_runtime_resources()` 与现有工作目录保存流程一起重建 LearningStore 和候选工具，避免新旧工作目录共享候选。现有历史文件不迁移。

### 7. 工作台使用独立审核视图

侧边栏新增“学习审核”。视图提供状态筛选、刷新、内容预览、批准和拒绝。批准/拒绝按钮只在 pending 显示；加载和审核失败必须留在当前视图并显示可读错误，不擅自改变本地状态。

候选正文默认完整可读但使用受限高度滚动，不显示 raw JSON。界面不新增第二条 WebSocket，审核走现有 HTTP 服务。

## Migration Plan

1. 先实现 LearningStore、安全校验和领域测试，不接入 Agent。
2. 注册候选工具并更新 20 工具 schema/metadata 特征测试。
3. 接入批准内容的 context source 和脱敏 Trace。
4. 部署受保护 API 并完成状态机/权限测试。
5. 部署工作台审核视图，运行 frontend test/typecheck/build。
6. 运行完整后端测试和 API 启动烟测，再进行候选创建、批准、下一轮生效、拒绝不生效的端到端验收。

### Rollback

- 设置 `ECHO_GOVERNED_LEARNING_ENABLED=false` 时不注册提议工具、不注入批准内容，但保留候选文件。
- 删除 UI 入口不会改变候选状态；审核 API 仍受 admin 权限保护。
- 回滚不删除候选文件，不修改 conversation.json，不自动撤销用户已经批准的记录。

## Risks / Trade-offs

- [模型频繁提出低价值候选] → 候选不自动生效，做重复检测、数量上限，并在工具提示中限定稳定事实/可复用流程。
- [用户批准了恶意或错误内容] → 批准操作需要 admin 权限，界面展示正文和理由；Memory 与 Skill 使用不同安全包装。
- [所有 approved Skill 注入导致上下文增长] → 第二阶段使用严格条数和字符预算，语义检索留到第三阶段。
- [工作目录切换造成用户误以为候选消失] → UI 显示当前工作目录作用域，切换后重新加载。
- [凭据扫描误报] → 只拦截明显秘密模式并返回具体 error_type，不静默修改内容。

## Open Questions

- 第三阶段是否让 approved Skill 通过 Skill Search 按需加载，而不是当前的有界注入。
- 后续是否增加 approved 内容的停用/修订流程；第二阶段只支持 pending 审核。
