## Why

Vault MVP 已证明 Echo 能完成“搜索候选 → 读取页面 → 自然回复”，但整页读取对长 Markdown 可能在命中章节之前截断，最终回答也没有稳定标注来源或区分笔记原文与模型补充。需要在不引入语义检索和后端自动触发的前提下，提高知识库回答的可核查性与原文忠实度。

## What Changes

- 搜索结果增加命中标题的层级、起始行和实际命中行，提供稳定的章节定位信息。
- `read_page()` 与 `read_vault_page` 支持可选 `heading` 和 `line_start`，只返回目标 Markdown 标题控制的章节。
- 章节范围从目标 ATX heading 开始，到下一个同级或更高级 heading 之前结束。
- 章节读取继续遵守 `max_page_chars`，并报告章节级 `line_start`、`line_end`、`truncated` 和 `total_chars`。
- Vault 搜索结果明确标记为候选内容，具体回答前必须按需读取原文。
- 系统提示和工具描述要求最终回复标注 Vault 相对路径与章节标题，并区分“笔记明确内容”“基于笔记的推导”“通用知识补充”。
- 保持只接受标准 tool calls；不增加关键词触发、后端自动工具调用或自然语言兜底。

## Capabilities

### New Capabilities

- `vault-grounded-reading`: Echo 精确读取 Vault 命中章节、保留来源定位，并在最终回答中区分原文事实与推理补充的能力。

### Modified Capabilities

无。首个 `vault-knowledge-access` change 尚未归档，本 change 以独立的回答归因能力增量描述后续行为。

## Impact

- 修改 `core/vault/models.py` 和 `core/vault/adapter.py` 的搜索及页面读取结果。
- 修改 `core/tools/vault_tools.py` 的 schemas、结果字段和工具说明。
- 补强 `core/agent.py` 的 Vault 工具选择与工具后回复规则。
- 增加章节边界、重复标题、长页面、来源定位和多轮 search/read tool-call 测试。
- 重新构建 launcher，确保打包后端包含增强后的适配器和工具。
