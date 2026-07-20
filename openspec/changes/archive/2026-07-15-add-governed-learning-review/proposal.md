## Why

Echo 已经具备工具能力目录和上下文来源分层，但还没有安全地沉淀长期事实与可复用流程的正式入口。第二阶段需要建立“模型只能提出、用户决定是否生效”的审核闭环，避免把模型推断、临时信息或敏感内容直接写入长期行为。

## What Changes

- 新增 canonical `propose_learning_candidate` 工具，只创建待审核的 Memory 或 Skill 候选，不直接修改长期记忆或活动 Skill。
- 在当前工作目录的 Echo 私有数据区持久化候选，使用原子写入、内容长度限制、敏感信息拦截和状态机约束。
- 新增受现有访问控制保护的候选查询、批准和拒绝 API；只有管理员权限可以执行审核写操作。
- 批准后的 Memory 和 Skill 以独立来源进入 `ContextAssembler`；pending/rejected 内容不得进入模型上下文。
- 工作台新增“学习审核”视图，展示候选类型、标题、理由、内容预览和状态，并提供批准、拒绝、刷新操作。
- 新增候选创建、审核和上下文启用 Trace，禁止 Trace 暴露完整候选内容或凭据。
- 保持标准 tool call 唯一入口，不增加关键词触发、后端自然语言解析、工具别名或自动批准。

## Capabilities

### New Capabilities

- `governed-learning`: 定义候选生成、持久化、安全校验、人工审核、批准后上下文启用和审核 API。
- `workbench-learning-review`: 定义工作台中的候选浏览、状态筛选、批准拒绝和错误反馈体验。

### Modified Capabilities


## Impact

- 后端将新增学习候选领域模块和工具，并修改 `core/agent.py`、`core/tools/base.py`、`api_server.py`、`config.py`。
- 前端将新增学习审核 service/store/view，并扩展工作台导航。
- 当前工具目录从 19 个 canonical 工具增加到 20 个；原有工具 schema、执行器和安全边界不变。
- 不新增第三方依赖，不迁移现有 conversation/memory 文件，不读取或修改 Obsidian Vault。
- 本变更不提交 Git、不归档第一阶段，也不开始 Tool Search、自动上下文压缩或子 Agent。
