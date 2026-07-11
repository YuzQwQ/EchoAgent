## Context

Echo 是 Python 应用，Agent 通过自研 `ToolRegistry` 将 canonical 工具 schema 交给 OpenAI-compatible tool-call loop。现有文件工具只允许访问 `config.WORKSPACE_ROOT` 下的 `.txt`，而用户的 Obsidian Vault 位于同机 `D:\develop\ObsidianAgentVault`，当前约 71 个 Markdown 文件、1.7 MB。Vault 包含公开知识目录，也包含 diary、ChatSlices、`.raw` 和 Agent 运行目录等不应由 Echo 默认读取的内容。

本变更需要跨越配置、只读文件访问、Markdown 搜索、工具注册和 Agent 测试，并且路径安全边界必须独立于模型提示词成立。

## Goals / Non-Goals

**Goals:**

- 提供不依赖服务、MCP、数据库或第三方解析库的只读 VaultAdapter。
- 对允许目录中的 Markdown 提供快速、可解释、带来源的关键词搜索。
- 安全读取搜索候选页面，并明确报告截断状态。
- 通过现有标准 tool-call loop 暴露 `search_vault` 和 `read_vault_page`。
- 对中文路径、空格、Markdown 标题和 Windows 路径进行可靠处理。

**Non-Goals:**

- 不写入、移动、删除或重命名 Vault 内容。
- 不读取 diary、ChatSlices、`.raw`、`.agent*`、`.git` 或 `.obsidian`。
- 不建立持久化索引、文件监听、向量检索或语义检索。
- 不部署 HTTP/MCP 服务，不跨机器访问。
- 不在每轮聊天中自动注入 `get_context()` 内容。
- 不实现强制的“页面路径必须来自上一轮搜索结果”会话状态。

## Decisions

### 1. 使用 `core/vault/` 作为适配层边界

`core/vault/adapter.py` 负责配置加载、路径授权、Markdown 解析、搜索和页面读取；`core/tools/vault_tools.py` 只负责 canonical schema 与结果序列化。这样未来增加缓存、HTTP 或 MCP 包装时，核心访问逻辑不需要重写。

备选方案是直接把逻辑写入 `system_tools.py`。该文件已经包含多类本地工具，继续加入搜索和安全策略会增加耦合，因此不采用。

### 2. 配置使用 JSON 和标准库

项目当前没有 PyYAML 依赖，MVP 使用 `config/vault.json`。默认路径可由 `ECHO_VAULT_CONFIG_FILE` 覆盖，Vault 根目录可由 `ECHO_VAULT_ROOT` 覆盖。配置区分 `readable_dirs` 与 `readable_files`，以便允许根目录的 `index.md`，同时不开放其他根文件。

Launcher 构建必须通过 `extraResources` 将该 JSON 复制到打包后端的 `config/vault.json`；否则源码 registry 虽然包含工具，exe 后端仍会因缺少 Vault root 配置而无法执行。

### 3. 授权策略采用“拒绝优先、明确允许”

所有输入必须是 `.md` 相对路径。路径先规范化并 `resolve()`，再验证其仍位于 Vault 根目录。任意路径段命中 `denied` 时直接拒绝，之后才检查首级目录或根文件允许列表。搜索和读取共用同一授权函数，避免策略漂移。

符号链接或 Windows 目录联接解析到 Vault 外部时会被根目录包含检查拒绝。

### 4. 搜索采用无索引、可解释的封顶评分

每次搜索扫描授权范围内的 Markdown。文本使用 Unicode NFKC 和 `casefold()` 规范化，查询同时保留完整短语并按空白拆分关键词。评分考虑文件名、页面标题、Markdown 标题、完整短语和不同关键词命中，各项设上限，避免长文件因重复次数获得不合理优势。

每个结果返回相对路径、页面标题、最相关 heading、该命中附近的单行 snippet 和整数 score。相同分数按路径稳定排序。

### 5. 页面读取显式表达截断

`read_page()` 最多返回 `max_page_chars`，但同时返回 `truncated` 和 `total_chars`，不静默丢失信息。`modified_at` 使用带时区 ISO 8601 字符串。

### 6. 工具返回 JSON 字符串

现有 Agent executor 接受任意返回值，但统一包装时会将结果转为字符串。两个 Vault 工具直接返回 `ensure_ascii=False` 的 JSON 字符串，便于模型稳定解析候选列表和页面字段，同时不修改现有 Agent Core。

`read_vault_page` 的 schema 明确要求路径来自 `search_vault` 结果。MVP 不维护搜索结果 token；这是一条模型行为约束，不是安全边界。即使模型构造路径，适配层也只能读取明确授权的 Markdown。

## Risks / Trade-offs

- [逐文件扫描未来可能变慢] → 当前规模仅约 1.7 MB；后续以性能数据决定是否增加内存缓存或文件变更检测。
- [关键词表达不同导致漏检] → MVP 优先可解释性；确认价值后再增加语义检索，不在本轮混入 embedding 依赖。
- [模型跳过搜索直接构造路径] → 工具描述要求先搜后读，适配层仍执行完整授权；如未来需要强制来源，可改用短期 result id。
- [Markdown 方言复杂] → MVP 仅识别 YAML frontmatter 的简单 `title` 和 ATX 标题，不解析完整 Obsidian 语法。
- [配置错误导致授权过宽] → 默认配置只开放四个明确目录和 `index.md`，拒绝列表优先且不可被 scope 绕过。

## Migration Plan

1. 添加配置、适配层、工具和测试。
2. 在 EchoAgent 注册两个新工具，不改变现有工具名称和执行链路。
3. 将 Vault 配置加入 launcher `extraResources`，验证打包后端能注册并执行工具。
4. 使用真实 Vault 运行 TCP 三次握手、补码、空结果和页面读取验收。
5. 如需回滚，仅移除两个工具注册；现有聊天和本地工具不受影响。

## Open Questions

- `get_context()` 何时刷新和注入 Agent 会在后续版本单独设计。
- 是否在工作台显示 Vault 搜索/读取专用工具卡片留待后续 trace UI 增强。
- 何时增加缓存或语义检索由真实查询质量和耗时决定。
