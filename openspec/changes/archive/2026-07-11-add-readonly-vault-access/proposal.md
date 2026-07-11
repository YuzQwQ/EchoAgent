## Why

Echo 目前只能访问工作区文本文件，无法在用户已有的 Obsidian 知识库中查找长期计划、项目资料和学习笔记。先增加一个同机、只读、可审计的 Vault 访问层，可以验证本地知识检索是否真正提升对话质量，同时避免过早引入独立服务、MCP、索引数据库或向量检索。

## What Changes

- 新增只读 `VaultAdapter`，公开 `get_context()`、`search()` 和 `read_page()` 三个方法。
- 新增独立 Vault 配置，明确根目录、上下文文件、允许目录、允许根文件、拒绝目录及结果长度上限。
- 新增 canonical Echo 工具 `search_vault` 和 `read_vault_page`，复用现有标准 tool-call loop。
- 为 Markdown 文件提供可解释的关键词评分、标题识别、命中标题和来源片段。
- 对绝对路径、路径逃逸、非 Markdown 文件、私有目录和符号链接逃逸实施拒绝策略。
- 搜索无结果时返回空列表；页面过长时显式返回截断状态和原始字符数。
- `get_context()` 仅作为程序控制接口提供，本版本不自动注入每轮聊天。

## Capabilities

### New Capabilities

- `vault-knowledge-access`: Echo 在配置的 Obsidian Vault 允许范围内搜索 Markdown、读取指定页面并返回可追溯来源的只读能力。

### Modified Capabilities

无。

## Impact

- 新增 `core/vault/` 适配层和数据模型。
- 新增 `core/tools/vault_tools.py`，并在 `core/agent.py` 注册两个工具。
- 新增 Vault 配置文件及环境变量覆盖入口。
- 新增适配器、工具和 Agent tool-call 链路测试。
- 不修改现有文本工具 executor、自然语言触发规则、前端协议或 Agent Core 的标准 tool-call 行为。
- MVP 使用 Python 标准库，不新增运行时依赖；Vault 保持只读。
