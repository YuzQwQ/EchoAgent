## Why

Echo 的工具、记忆、知识来源和运行模式正在持续增加，但当前工具注册、上下文组装和权限判断仍主要集中在 Agent 内部，缺少稳定的能力分类和统一边界。现在先建立不改变现有用户行为的运行时基础，可以避免未来加入工具搜索、受控学习、子 Agent 和高风险工具时继续扩大 `EchoAgent` 的职责。

## What Changes

- 为 canonical 工具增加结构化能力元数据，包括 toolset、风险等级、读写属性、可用运行模式和是否需要确认。
- 新增统一的能力目录与策略评估接口；第一阶段采用兼容/审计模式，不改变现有工具可见性和执行结果。
- 从 `EchoAgent` 中抽离上下文组装职责，明确 system/personality、session、memory、knowledge 和 skill 的来源边界。
- 增加上下文预算与组装诊断信息，但第一阶段不启用有损压缩或动态工具检索。
- 建立 Session、Memory、Knowledge、Skill、Tool 的正式术语和扩展接口；不迁移现有记忆数据，不允许 Agent 自主创建或修改 Skill。
- 补充行为特征测试，确保标准 tool call、安全校验、自然回复、Trace、Vault 和 Firecrawl 链路保持兼容。
- 记录后续阶段路线：受控学习候选、渐进式工具发现与会话检索、安全审批与检查点、子 Agent 与后台任务。

## Capabilities

### New Capabilities

- `agent-capability-policy`: 定义工具能力元数据、toolset 分类、风险等级、运行模式约束和兼容模式下的策略评估。
- `agent-context-assembly`: 定义可测试的上下文组装边界、信息来源分类、预算诊断和现有行为兼容要求。

### Modified Capabilities


## Impact

- 主要影响 `core/tools/base.py`、`core/agent.py`、`core/memory.py` 及其单元测试。
- 可能新增独立的能力策略和上下文组装模块，但不改变现有 WebSocket、前端、工具 schema 或 executor 公共行为。
- 第一阶段不新增第三方依赖，不修改 `.env`，不迁移用户历史，不引入 Hermes Agent 运行时。
- 后续阶段会基于本阶段接口新增功能，但必须分别建立 OpenSpec 变更并独立验收。
