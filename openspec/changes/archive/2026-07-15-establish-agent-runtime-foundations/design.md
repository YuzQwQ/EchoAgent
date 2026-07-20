## Context

Echo 目前由 `EchoAgent` 同时负责会话写入、分层记忆提示、规则提示、可选 RAG、工具 schema 装配、工具循环、Trace 和最终回复。`ToolRegistry` 只维护 canonical name 到 executor 的映射，工具自身缺少统一的能力域、风险和运行模式元数据。这个结构在工具数量较少时直接有效，但会阻碍后续的渐进式工具发现、统一审批、受控学习和任务委托。

当前系统已经具备必须保持的行为边界：只接受标准 tool call、工具名不做别名猜测、参数和 executor 错误返回模型修正、工具结果经模型转写为自然回复、路径沙箱和只读 Vault 边界、结构化 Trace。第一阶段必须先建立架构接缝，同时对这些行为保持兼容。

## Goals / Non-Goals

**Goals:**

- 建立可扩展、可测试的工具能力目录和策略评估接口。
- 明确 Session、Memory、Knowledge、Skill、Tool 的职责，避免长期信息继续混入同一层。
- 将上下文组装从 Agent 控制流中抽离，并提供来源和预算诊断。
- 采用兼容/审计式部署，让第一阶段不改变现有工具选择和执行行为。
- 给后续阶段留下稳定接口，而不是提前实现完整 Hermes 风格运行时。

**Non-Goals:**

- 不部署或嵌入 Hermes Agent。
- 不实现 Tool Search、动态 schema 延迟加载或工具推荐模型。
- 不允许 Agent 自动创建、更新或删除 Skill/Memory。
- 不实现历史会话全文检索、上下文有损压缩、子 Agent、Cron 或后台任务。
- 不实现高风险操作确认 UI、文件检查点或回滚。
- 不改变工具 executor、安全沙箱、WebSocket 协议和前端交互。

## Decisions

### 1. 总路线按五个阶段推进

```text
阶段一：运行时地基（本 OpenSpec）
  能力元数据 + 审计策略 + 上下文组装 + 信息分层契约
        ↓
阶段二：受控学习
  Memory/Skill 候选生成 + 人工审核 + 工作台管理
        ↓
阶段三：按需发现与检索
  Tool Search + 会话检索 + 上下文预算/压缩
        ↓
阶段四：高风险执行安全
  统一确认 + 权限策略强制 + 检查点/回滚
        ↓
阶段五：任务委托与后台运行
  子 Agent + 独立上下文 + 定时/后台任务 + 结果回传
```

每一阶段建立独立 OpenSpec 变更并拥有自己的回归门槛。后续阶段不得因为路线图存在而自动进入实现。

### 2. 使用显式、不可变的工具元数据

`BaseTool` 提供结构化 metadata，至少包含：

- `toolset`：如 `core`、`local-files`、`clipboard`、`windows`、`observer`、`vault`、`web`。
- `risk_level`：`low`、`medium`、`high`。
- `access`：一个或多个 `read`、`write`、`external`、`control`。
- `allowed_modes`：如 `chat`、`observer`、`background`。
- `requires_confirmation`：表达未来强制审批意图。

元数据使用受限枚举/数据对象，不使用散落的字符串字典。canonical name 仍然由现有 registry 唯一决定，metadata 不建立别名。

备选方案是继续根据工具名推断分类；该方案会重新引入关键词式隐式行为，因此拒绝。

### 3. 策略评估与执行分离，第一阶段只审计

新增策略评估器，输入工具 metadata 和运行上下文，输出结构化 decision：`allowed`、`requires_confirmation`、`reason`、`mode`。工具循环负责调用评估器和发出 Trace，但第一阶段的 compatibility policy 对所有已注册工具保持允许；即使 metadata 表示未来需要确认，也只产生审计信息，不中断执行。

这样可以先验证分类和事件是否准确，再在阶段四切换到强制模式。未知工具、坏 JSON 和缺失参数仍走现有工具错误链路，不由策略层猜测修正。

### 4. ContextAssembler 只负责装配，不负责推断用户意图

新增独立上下文组装组件，接受已经确定的数据源并返回：

- 按现有顺序排列的 LLM messages。
- 仅包含计数、字符数、来源标签和预算估计的 diagnostics。

它不调用 LLM、不执行工具、不搜索 Vault、不根据自然语言关键词触发工具，也不写入 Memory。第一阶段保留现有 RAG 是否启用的外部判断，仅把已得到的 RAG 内容作为 `knowledge` source 交给组装器。

组件内部明确来源：

```text
session     当前消息与近期历史
memory      已批准的长期事实、偏好和行为层
knowledge   Vault、RAG、网页等外部资料
skill       可复用流程说明；第一阶段为空
policy      守则、工具选择和工具后回复规则
```

### 5. 预算诊断先观测，不压缩

第一阶段记录每类 source 的消息数、字符数和粗略 token 估计，并通过测试或 debug Trace 可见；不得输出完整敏感内容。超过配置预算时只标记 `over_budget=true`，不删除、摘要或重排消息。

备选方案是同步实现自动压缩；这会同时改变长对话语义和模型行为，无法与结构重构分开验证，因此推迟到阶段三。

### 6. 信息分层是契约，不立即迁移存储

现有 `MemoryManager` 数据继续原样读取和写入。第一阶段通过类型、接口和文档明确：

- Session 是本次运行的对话事实。
- Memory 是经过批准、跨会话保留的稳定事实和偏好。
- Knowledge 是有来源的外部资料，不自动复制进 Memory。
- Skill 是可复用流程，必须经过审核后生效。
- Tool 是具有安全边界的执行能力。

阶段二再设计候选队列和审核 UI。本阶段不得把模型输出直接写成 Skill，也不做不可逆数据迁移。

### 7. 新基础设施沿用现有 Trace

策略评估和上下文诊断通过现有 `event_sink` 发送脱敏事件，例如 `capability_policy` 和 `context_assembled`。默认 info 事件保持简洁，详细 source 计数可以使用 debug level。Trace 不包含完整用户输入、Memory、Vault 正文、工具参数或密钥。

## Phase 1 Deployment Plan

### Wave 0：建立基线

- 为当前工具 schema 顺序、工具循环结果、上下文 message 顺序和 Trace 关键事件增加特征测试。
- 运行现有全部单元测试并保存测试数量与结果。
- 此阶段不改生产路径；任一已有失败必须先区分历史问题和本阶段问题。

### Wave 1：部署能力目录

- 新增 metadata 类型、枚举和 registry 查询 API。
- 为每个现有 canonical 工具声明显式 metadata。
- `get_all_tools()` 和生成给模型的 schema 保持现有顺序与内容。
- 添加 registry 和 metadata 测试后再进入下一波。

### Wave 2：接入审计策略

- 在工具执行前调用 compatibility policy。
- 发出脱敏策略 Trace，但不阻止任何已注册工具。
- 验证创建、读取、追加、Vault、Firecrawl 和窗口工具的成功/失败行为不变。
- 若出现误判，只回退策略调用点，不回退 metadata。

### Wave 3：部署 ContextAssembler

- 先用单元测试比较旧装配路径与新组件输出的角色、内容和顺序。
- 通过内部配置开关选择新旧装配路径；初始默认旧路径。
- 完成普通聊天、单轮工具、多轮工具、观察模式和长历史手动验收后，将新路径设为默认。
- 保留旧路径作为一个发布周期内的回退入口，不在本阶段删除。

### Wave 4：启用诊断并稳定接口

- 开启脱敏的 `context_assembled` 和 `capability_policy` Trace。
- 验证工作台日志不会显示完整用户输入、Vault 正文或密钥。
- 运行静态检查、完整后端测试和 launcher 手动验收。
- 只有所有门槛通过后，第一阶段才可标记完成；不自动进入阶段二。

### Rollback

- ContextAssembler 通过配置切回旧装配路径。
- 策略层切回 compatibility no-op，metadata 可以安全保留。
- 不进行历史数据迁移，因此回滚无需转换用户数据。
- 不通过 Git reset 等方式回滚用户工作区；按具体变更逐项恢复。

## Risks / Trade-offs

- [元数据分类错误但暂时不影响执行] → 第一阶段只审计，并用每个工具的表驱动测试核对分类。
- [抽离上下文导致提示顺序变化] → 建立精确的角色、内容和顺序特征测试，并提供一个发布周期的旧路径开关。
- [双路径短期增加维护成本] → 明确只保留一个发布周期，阶段三前移除旧路径。
- [粗略 token 估计与供应商计数不一致] → 第一阶段只用于诊断，不据此截断；未来优先使用 API 返回的真实 usage。
- [过早设计 Skill 接口造成无用抽象] → 本阶段只定义来源类型和空扩展点，不建立 Skill 存储或执行框架。
- [Trace 泄露上下文] → 只发送 source 类型、数量、大小和布尔状态，复用已有脱敏函数并补充测试。

## Open Questions

- 阶段二的审核入口采用工作台面板还是先采用本地候选文件，需要在下一份 OpenSpec 中决定。
- Tool Search 的启用阈值应基于 schema token 占比还是工具数量，需要阶段三通过真实模型请求数据确定。
- 高风险确认是否允许按工具、路径或会话临时授权，需要阶段四结合前端交互设计。
