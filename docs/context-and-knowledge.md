# 上下文、回忆与知识能力

## 长会话与观察

默认 trim 模式按完整的较早用户轮省略内容，也允许省略同一用户请求内较早完成的工具组，调用与结果必须配对处理。工具参数计入字符预算。系统策略、当前用户输入、最新工具轮、未配对或有歧义的工具组保持完整，工具决策和确认恢复后的每次模型请求均重新计量。省略提示提醒旧工具可能已执行，必要时核实状态，避免重复副作用。保护内容本身超限时 Trace 报告 `over_budget=true`，不会截断待确认参数。字符预算是近似量，不保证等于供应商 token 限额。

允许 L0 注入时，按时间顺序提供最近三条有效观察，每条描述最多 400 字符，感知块最多 1800 字符；旧画面和最新画面明确区分，观察可能过时，不具有“最高事实优先级”。忽略或空观察不注入。L1 每批聚合较早四条并保留最近三条 L0。显式历史回忆保留三轮冷却，避免重复注入已经出现在感知块中的观察。记忆仍是可选上下文，整体预算不足时可以被省略。

基准：在项目根目录执行 `.venv/Scripts/python.exe scripts/benchmark_context_recall.py`。合成的编辑器→终端→浏览器序列比较 N=1/2/3 的证据覆盖，另报告实际本地历史搜索的词法命中和改述缺口。它不测量模型回答正确率，不能代表真实用户数据的效果。

## 本地会话检索与 embedding 决策

`search_conversation_history` 继续使用有界的本地词法搜索，包括活动对话、归档和摘要。embedding 未配置、断网或供应商失败均不影响该路径。`EMBEDDING_*` 配置只供可选知识适配器使用，不代表授权将聊天历史上传。

F-11 在本阶段归为增强建议，未启用混排。离线基准的四个原词查询可命中；四个无词面交集的改述暴露语义缺口。当前选择不为这组小型合成用例引入远端历史索引。调用次数与上传字符为零，不填入未经实测的供应商价格或语义收益。

后续混排需单独设计并满足：明确 opt-in 与工作区范围、上传预览和敏感内容规则、可撤销和删除索引、不上传全部历史作为默认行为；配对真实评测的 Recall@k/误召回、索引及查询上传量/延迟/账单；缺凭据、失败、维度或版本不兼容时自动回到本地词法。混排候选未运行，因此没有宣称混排效果或回退实现已验收。

## 可选知识适配器

目前保留 Terraria 专用入口，由关键词触发，**不是通用知识层**，仓库不附带语料。没有可用本地索引时 `/health` 的 knowledge 为 unavailable/empty_index，聊天仍可用。ready 代表本地索引可读，不代表已联网验证 embedding 配置；构建或查询失败会显示固定原因，并在旧索引可用时标记 degraded。异常正文不进入 health。

目录固定为项目根目录下 `data/knowledge_base/terraria/`，与启动时 cwd 无关。用户自行准备 `raw_data.json`，格式例如：

```json
[{"title":"页面标题","url":"来源地址","sections":[{"heading":"段落标题","content":"正文"}]}]
```

启动只加载 `knowledge_index.pkl`，**不会自动构建或上传语料**。明确决定使用已配置 embedding 服务后，在项目根目录执行：

```powershell
.venv/Scripts/python.exe -c "from core.rag_service import RAGService; r=RAGService(); ok=r.build_index(); print('ready' if ok else r.last_error); raise SystemExit(0 if ok else 1)"
```

这一步会将语料分段发送给 `EMBEDDING_BASE_URL` 对应的服务，可能产生费用；后续知识查询也会发送查询文本。不会发送会话历史。默认正文每块最多 2000 字符，每批最多 32 条且输入合计最多 12000 字符；实际 token 和账单依供应商而定。响应按 index 恢复顺序，校验数量、维度和有限非零向量；全部批次成功并原子替换文件后才发布内存索引。任一批或写盘失败保留旧快照，可以重试，但此前成功的远端请求不保证免费或可回滚。

旧本地 pickle 索引仍可读取，仅接受自己生成且可信的本地文件；不要导入不可信索引。损坏索引报告 invalid_index，可从可信原始语料显式重建。运行中的 Agent 不自动热加载另一个进程写入的索引，重建后重启后端以加载。`scripts/update_knowledge_fandom.py` 作为显式更新操作也会重建，但不先删除旧索引。

## 记忆兼容字段

已实现的分层记忆为 L0/L1/L2。`L3_knowledge` 和 `L4_profile` 只是旧 JSON 的兼容字段，没有自动知识学习、画像提取或对应运行时检索。加载/写回保留旧值及未知字段，补齐缺失层；不把 RAG/Vault 内容自动写入画像，也不删除旧字段。

## 后台任务的保存范围

任务记录、执行状态和结果仅保存在当前后端进程内。重启后清空，不恢复等待确认或执行中的任务，不自动续跑。需要保存的结果请复制到文件；如需重做，应由用户重新创建任务。持久化和恢复属于后续产品变更，必须另行定义迁移和副作用边界。

## Obsidian 库目录适配

`search_vault` / `read_vault_page` 的库根目录由 `config/vault.json` 决定，代码里不写死机器专属的绝对路径：

- `root` 支持绝对路径、`~`、`${ENV_VAR}` / `%ENV_VAR%` 占位符、相对项目根的路径（当前为 `../EchoWarehouse`）以及 `auto` 自动探测。相对路径按项目根解析，与进程的 cwd 无关。
- 覆盖顺序：`ECHO_VAULT_ROOT` 环境变量 > `ECHO_VAULT_CONFIG_FILE` 指定的配置文件 > 默认 `config/vault.json`；`ECHO_VAULT_AUTO_DISCOVER=0` 可临时关闭目录自适应。
- `"auto_discover": true` 时，每次加载配置都会扫描库的顶层结构并重建授权清单：只收含 Markdown 的顶层目录与根级 `.md` 文件，隐藏目录、`denied` 名单中的目录和符号链接一律排除。工具每次调用都会重新加载配置，因此库中新建目录后不需要改代码。
- 库目录不存在时明确报错，不会悄悄指向另一个库；只有当工作区附近存在同名目录（`EchoWarehouse`）且带 `.obsidian` 时才允许自动改址。上下文页面缺失时 `get_context()` 返回 `missing` 说明原因，不会中断。

换机、移动工作区或更换库之后：

```powershell
.venv/Scripts/python.exe scripts/adapt_vault.py --check
.venv/Scripts/python.exe scripts/adapt_vault.py --root "..\EchoWarehouse"
.venv/Scripts/python.exe scripts/adapt_vault.py --no-auto
```

`--check` 只诊断不写入；默认执行会把库根写成相对项目根的形式、重建显式 `readable_dirs` / `readable_files` / `context_files`，并保留 `denied`、`max_results` 和 `max_page_chars`。`--no-auto` 用于固化当前清单、关闭运行时自动发现。打包版没有源码工作区，请用 `ECHO_VAULT_ROOT` 指定库目录。版本收尾生成的 dev-log 也跟随同一个库根，可用 `ECHO_DEV_LOG_DIR` 单独覆盖。
