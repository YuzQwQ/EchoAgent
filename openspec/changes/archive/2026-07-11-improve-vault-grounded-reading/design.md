## Context

当前 `VaultAdapter.search()` 返回路径、页面标题、最佳 heading、snippet 和 score，`read_page()` 只接受 path 并从文件开头返回最多 `max_page_chars`。这在短页面上有效，但真实 Vault 中存在整章级 Markdown；当命中位于文件后半部分时，整页截断可能遗漏目标章节。最终自然语言回复也只依赖模型临场判断是否标注来源、是否区分原文和补充知识。

本轮继续遵守原有边界：模型必须显式生成标准 tool call，后端不解析用户自然语言、不自动替模型调用工具、不增加写权限。

## Goals / Non-Goals

**Goals:**

- 让搜索结果携带足以稳定重定位命中章节的 1-based 行号信息。
- 支持按 Markdown ATX heading 精确读取章节，并保留完整来源元数据。
- 在长文档中优先返回相关章节，而不是文件开头。
- 让模型在使用 Vault 后稳定引用相对路径和章节，并明确知识来源边界。
- 保持现有 `read_vault_page(path)` 调用兼容。

**Non-Goals:**

- 不解析 Setext heading、块级嵌入、Obsidian block id 或完整 Markdown AST。
- 不实现向量检索、同义词模型、重排序模型或持久化索引。
- 不由后端自动把 `search_vault` 改写成 `read_vault_page`。
- 不阻止模型在不需要知识库时使用自身通用知识。
- 不强制使用搜索结果 token 或维护跨轮候选白名单。

## Decisions

### 1. 搜索结果使用 1-based 定位字段

`VaultSearchResult` 增加：

- `heading_level`：命中章节的 ATX 层级，未找到 heading 时为 `0`。
- `line_start`：章节 heading 所在行；无 heading 时为最相关命中行。
- `match_line`：snippet 实际来源行。

1-based 行号与编辑器和 Obsidian 显示习惯一致。保留 heading 文本使模型和用户无需只看数字。

### 2. `line_start` 优先，`heading` 交叉校验

`read_page(path, heading=None, line_start=None)` 保持旧调用有效。选择规则：

1. 提供 `line_start` 时，该行必须是 ATX heading；若同时提供 heading，规范化后必须一致。
2. 只提供 heading 时，按 Unicode NFKC + casefold 精确匹配第一个同名 ATX heading。
3. 两者都不提供时读取整页，行为与当前版本一致。

单独使用 heading 对重复标题存在歧义，因此工具描述要求优先原样传递搜索结果中的 `heading + line_start`。

### 3. 章节边界遵循 Markdown heading 层级

目标章节从 heading 行开始，到下一个层级小于或等于目标 heading 的标题前结束。目标标题下的子标题属于该章节。返回的 `line_start` 和 `line_end` 均为包含边界的 1-based 行号。

章节文本再应用 `max_page_chars`。`total_chars` 表示截断前章节字符数，而不是整页字符数；同时增加 `selection="section" | "page"`，使模型知道读取范围。

### 4. 工具结果显式携带可引用来源

`read_vault_page` schema 增加可选 `heading` 和 `line_start`。成功结果顶层保留 `path`，并在 page 内返回 heading、heading_level、line_start、line_end、selection。`search_vault` 每个候选增加定位字段和 `requires_read=true`，提示候选摘要不能替代原文。

### 5. Grounding 通过模型规则实现，不新增后端意图判断

工具选择提示增加 Vault 规则：搜索结果只是候选；回答具体内容前读取相关页面；不得把 snippet 当完整原文。工具后回复提示增加：

- 使用 Vault 后在回复末尾列出相对路径和 heading。
- 明确区分笔记明确陈述、基于笔记的推导和通用知识补充。
- 页面读取失败或被截断时说明核实边界。

这是模型行为约束。后端仍只执行模型显式返回的 canonical tool calls，以保持现有架构原则。

## Risks / Trade-offs

- [文件编辑后旧行号可能失效] → search 和 read 通常发生在同一 tool loop；同时用 heading 交叉校验，失效时返回明确错误而不是读错章节。
- [重复 heading 只传文本时有歧义] → schema 和工具描述要求优先同时传递 line_start；heading-only 保留为便捷回退。
- [非 ATX 标题无法章节读取] → 返回 heading not found，调用方仍可不带定位参数读取整页；完整 Markdown 方言支持留待后续。
- [提示规则无法绝对保证模型引用] → 通过 FakeLLM 上下文测试确保规则已注入；不为强制引用恢复后端自然语言解析。
- [章节本身仍可能超长] → 保留截断字段和字符数，模型必须说明未读取完整章节。

## Migration Plan

1. 扩展 result models 和 adapter 的标题定位与章节切片。
2. 扩展两个 Vault 工具的 schema、结果和描述。
3. 补强 Agent 的工具选择与工具后自然回复提示。
4. 更新现有测试并增加章节边界、多轮 search/read 和 grounding 规则测试。
5. 重建 launcher，验证打包后端的 schema 和真实 Vault 章节读取。

## Open Questions

- 是否支持按 Obsidian block id 或 wiki link fragment 读取留待真实使用反馈。
- 是否把来源渲染成工作台可点击链接留待前端工具卡片阶段。
- 同义词与语义检索仍由后续查询失败样本决定，不在本轮提前引入。
