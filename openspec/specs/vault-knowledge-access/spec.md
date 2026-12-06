# vault-knowledge-access Specification

## Purpose
Define bounded read-only access to explicitly configured Vault paths, with workspace isolation, safe Markdown search and source-aware retrieval.
## Requirements
### Requirement: Vault configuration defines an explicit read boundary
系统 MUST 从配置中获取 Vault 根目录、允许目录、允许根文件、拒绝目录、上下文文件和结果限制，并 SHALL 默认只开放 `wiki`、`plans`、`reviews`、`ideas` 及根文件 `index.md`。

#### Scenario: Default allowed page
- **WHEN** 调用方读取 `wiki/408/计算机网络/index.md`
- **THEN** 系统允许访问该 Markdown 页面

#### Scenario: Root context file
- **WHEN** `index.md` 同时存在于 `readable_files` 和 `context_files`
- **THEN** `get_context()` 返回该根目录页面

#### Scenario: Packaged launcher includes Vault configuration
- **WHEN** 构建 Echo launcher 的打包后端
- **THEN** 构建产物包含 `config/vault.json`，且打包后的 Vault 工具能加载相同的默认授权边界

### Requirement: Vault access is read-only and path-safe
系统 SHALL 仅读取授权范围内的普通 `.md` 文件，并 MUST 拒绝绝对路径、父目录逃逸、非 Markdown 后缀、拒绝目录及解析到 Vault 根目录之外的链接路径。

#### Scenario: Parent traversal is rejected
- **WHEN** 调用方请求读取 `../../other.md`
- **THEN** 系统返回明确的路径错误且不读取 Vault 外部内容

#### Scenario: Private directory is rejected
- **WHEN** 调用方请求读取 `.raw/private.md`、`diary/private.md` 或 `ChatSlices/private.md`
- **THEN** 系统返回访问被拒绝错误

#### Scenario: Unsupported extension is rejected
- **WHEN** 调用方请求读取 `wiki/image.png`
- **THEN** 系统返回仅支持 Markdown 的错误

#### Scenario: Link escape is rejected
- **WHEN** Vault 内路径通过符号链接或目录联接解析到 Vault 根目录之外
- **THEN** 系统拒绝访问解析后的目标

### Requirement: Search returns ranked and attributable candidates
系统 SHALL 在授权 Markdown 范围内搜索规范化后的完整短语和关键词，并 MUST 为每个结果返回 `path`、`title`、`heading`、`snippet` 和整数 `score`，按分数降序稳定排列。

#### Scenario: Chinese phrase finds a relevant page
- **WHEN** 查询为 `TCP 三次握手` 且 scope 为 `wiki/408`
- **THEN** 搜索结果包含传输层页面及三次握手附近的标题或片段

#### Scenario: Chinese concept finds computer architecture notes
- **WHEN** 查询为 `补码`
- **THEN** 搜索结果包含计算机组成原理的相关页面并带来源路径

#### Scenario: No match returns an empty list
- **WHEN** 查询在授权 Markdown 中没有任何命中
- **THEN** 搜索返回空列表且不构造候选页面

#### Scenario: Scope cannot widen authorization
- **WHEN** scopes 包含拒绝目录或允许列表之外的目录
- **THEN** 系统拒绝非法 scope 或仅在授权 scope 中搜索，且不会扫描私有内容

#### Scenario: Result count is clamped
- **WHEN** 调用方请求的 limit 超过配置的 `max_results`
- **THEN** 返回结果数量不超过配置上限

### Requirement: Page reads preserve source metadata and disclose truncation
系统 SHALL 返回页面相对路径、标题、内容、修改时间、截断状态和原始字符数，并 MUST 在页面超过 `max_page_chars` 时截断内容且设置 `truncated=true`。

#### Scenario: Chinese path and spaces are readable
- **WHEN** 调用方读取授权范围内包含中文和空格的 Markdown 路径
- **THEN** 系统以 UTF-8 返回正确内容和来源元数据

#### Scenario: Oversized page is explicitly truncated
- **WHEN** 页面内容长度超过 `max_page_chars`
- **THEN** 返回内容不超过上限，同时返回 `truncated=true` 和正确的 `total_chars`

### Requirement: Echo exposes canonical Vault tools
Echo SHALL 注册 canonical 工具 `search_vault` 和 `read_vault_page`，并 SHALL 仅通过模型标准 `tool_calls` 执行它们。

#### Scenario: Search tool returns structured candidates
- **WHEN** 模型显式调用 `search_vault` 并提供非空 query
- **THEN** executor 返回 JSON 搜索结果，且 Agent 的现有 tool loop 生成最终自然语言回复

#### Scenario: Read tool returns a selected page
- **WHEN** 模型显式调用 `read_vault_page` 并提供搜索结果中的 path
- **THEN** executor 返回页面 JSON，供模型基于原文回答并说明来源

#### Scenario: Invalid arguments do not access the Vault
- **WHEN** 工具缺少必需参数或参数类型非法
- **THEN** executor 返回明确错误且不读取任何页面

### Requirement: Context retrieval remains program-controlled
`get_context()` SHALL 只读取配置中的 `context_files`，并 MUST 不因本能力启用而自动注入每一轮 Echo 对话。

#### Scenario: Context files are read on demand
- **WHEN** Echo 程序显式调用 `get_context()`
- **THEN** 返回通过相同授权策略校验后的上下文文档列表

#### Scenario: Ordinary chat does not preload Vault context
- **WHEN** 用户进行不需要 Vault 的普通聊天
- **THEN** Agent 不自动调用 `get_context()` 或将 Vault 页面加入消息上下文

### Requirement: Vault directory follows the workspace
系统 SHALL 允许 Vault 根目录使用相对项目根的路径、环境变量、环境变量占位符或 `auto` 自动探测，并 SHALL 在显式开启 `auto_discover` 时从当前库结构重建授权清单；MUST 继续应用 `denied` 名单、隐藏目录与符号链接排除，且 MUST 不因进程 cwd 变化而静默切换到另一个库。

#### Scenario: Workspace is moved to another machine
- **WHEN** 配置为 `../EchoWarehouse` 且整个工作区被移动到另一台主机或盘符
- **THEN** 系统解析到新位置下的同名库，无需修改机器专属的绝对路径

#### Scenario: Vault root is missing
- **WHEN** 配置的库目录不存在且工作区附近没有同名候选
- **THEN** 系统返回明确的 `VaultRootError` 并提示设置环境变量或运行适配脚本，不回退到任意其它库

#### Scenario: New folder appears with auto discovery enabled
- **WHEN** `auto_discover=true` 且库中新增包含 Markdown 的顶层目录
- **THEN** 配置重载后该目录进入可读清单；隐藏目录、`denied` 名单中的目录与符号链接仍被排除

#### Scenario: Context page is absent
- **WHEN** 配置中的上下文页面在新库中不存在
- **THEN** `get_context()` 返回 `missing` 说明原因，且不因该文件缺失而中断

