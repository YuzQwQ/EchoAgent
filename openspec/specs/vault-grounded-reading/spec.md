# vault-grounded-reading Specification

## Purpose
Define source-grounded Vault reading with stable section references, bounded Markdown extraction and explicit evidence for model answers.
## Requirements
### Requirement: Search candidates expose stable section locations
Vault 搜索结果 SHALL 为每个候选返回 `heading`、`heading_level`、`line_start` 和 `match_line`，行号 MUST 使用 1-based 表示，并 SHALL 标记候选需要进一步读取原文。

#### Scenario: Match inside a Markdown section
- **WHEN** 查询命中某个 ATX heading 下的正文
- **THEN** 结果的 `line_start` 指向该章节 heading，`match_line` 指向 snippet 来源行，`heading_level` 对应井号层级

#### Scenario: Match has no preceding heading
- **WHEN** 最相关命中位于页面第一个 heading 之前或页面没有 heading
- **THEN** `heading` 为空、`heading_level=0`，且 `line_start` 指向实际命中行

### Requirement: Vault pages support section-level reads
`read_page()` 和 `read_vault_page` SHALL 接受可选 `heading` 与 `line_start`，并 MUST 在定位到 ATX heading 后只返回该 heading 控制的章节内容。

#### Scenario: Exact search location is read
- **WHEN** 调用方把搜索结果的 path、heading 和 line_start 原样传给读取工具
- **THEN** 返回内容从该 heading 开始，到下一个同级或更高级 heading 之前结束

#### Scenario: Child headings remain in the section
- **WHEN** 目标 heading 下包含更低级的子 heading
- **THEN** 子 heading 及其正文包含在返回章节内

#### Scenario: Duplicate heading is disambiguated by line number
- **WHEN** 页面包含两个相同 heading 且调用方提供第二个 heading 的 line_start
- **THEN** 系统读取第二个章节而不是第一个章节

#### Scenario: Heading and line number disagree
- **WHEN** `line_start` 指向的 heading 与参数 `heading` 不一致
- **THEN** 系统返回 `invalid_section` 错误且不返回其他章节内容

#### Scenario: Backward-compatible whole page read
- **WHEN** 调用方只提供 path
- **THEN** 系统继续按原有规则读取整页并返回 `selection=page`

### Requirement: Section metadata and truncation are explicit
章节读取结果 MUST 返回 path、page title、selected heading、heading level、line_start、line_end、selection、modified_at、truncated 和 total_chars。

#### Scenario: Selected section fits the limit
- **WHEN** 章节长度不超过 `max_page_chars`
- **THEN** 返回完整章节、`selection=section` 且 `truncated=false`

#### Scenario: Selected section exceeds the limit
- **WHEN** 章节长度超过 `max_page_chars`
- **THEN** 系统截断章节内容，返回截断前章节字符数并设置 `truncated=true`

### Requirement: Search results are candidates rather than evidence
Echo MUST 将 `search_vault` 结果视为候选定位信息，并 SHALL 在依据 Vault 的具体内容回答前显式调用 `read_vault_page` 读取相关原文。

#### Scenario: Search followed by section read
- **WHEN** search_vault 返回与用户问题相关的候选页面
- **THEN** 模型使用候选的 path、heading 和 line_start 调用 read_vault_page，再生成最终回答

#### Scenario: Search has no candidates
- **WHEN** search_vault 返回空结果
- **THEN** Echo 明确说明知识库中未找到相关记录，不编造 Vault 来源

### Requirement: Vault-grounded answers disclose source boundaries
Echo 使用 Vault 页面生成最终回答时 SHALL 引用相对 path 和 selected heading，并 MUST 区分笔记明确内容、基于笔记的推导和通用知识补充。

#### Scenario: Note and inference are both used
- **WHEN** Vault 页面提供过程事实但未直接给出用户问题的结论
- **THEN** Echo 先说明笔记明确记录的事实，再明确标注自身推导或通用知识补充，并在末尾列出来源 path 与 heading

#### Scenario: Read is truncated
- **WHEN** read_vault_page 返回 `truncated=true`
- **THEN** Echo 告知用户只核实了部分章节，不声称已读取完整原文

#### Scenario: Read fails
- **WHEN** read_vault_page 返回路径、章节或权限错误
- **THEN** Echo 自然说明无法核实的原因和下一步，不把搜索 snippet 冒充已读取原文

### Requirement: Grounding preserves the standard tool-call boundary
系统 SHALL 只执行模型返回的 canonical `search_vault` 和 `read_vault_page` tool calls，并 MUST 不通过关键词、别名或后端自然语言解析自动补发读取调用。

#### Scenario: Ordinary knowledge discussion without tool call
- **WHEN** 模型对普通讨论返回文本且没有标准 tool_calls
- **THEN** 后端直接返回模型文本且不访问 Vault

#### Scenario: Unknown Vault tool alias
- **WHEN** 模型返回未注册的 Vault 工具别名
- **THEN** 后端返回 unknown_tool 错误，不猜测 canonical 工具名称

