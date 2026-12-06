## Why

风险报告记录了 47 项缺陷、增强及待核实结论，但基线早于当前 v0.8.0，部分结论与现有规范或代码不符。需要一份可追踪、按损失和依赖排序的修正计划，并以小阶段验证后交付，首先封住已复核的前端凭据泄露出口。

## What Changes

- 新增覆盖全部 47 个有效 F 编号的修正清单，区分风险级别、证据、阶段、验收以及不成立/增强类条目。
- 第一小阶段修复 F-70：长期凭据仅通过 HTTP 请求头换取一次性 WS ticket；失败明确通知并安全重试，禁止退回长期 token URL。
- 第一小阶段修复 F-75：Trace 对自由文本中的凭据先脱敏再截断，覆盖存储、显示、复制及转发出口，并保持结构与数量有界。
- 第二阶段修复 F-03/F-01/F-02/F-06，并核查 F-52/F-51/F-05：摘要串行且成功后原子提交；同步 Agent 调用离开事件循环；连接断开与取消有检查点；确认和发现缓存有全局上限及单调时钟 TTL。
- 阶段 3A 修复 F-71/F-72/F-73：观察须明确选择窗口/显示器，持续显示来源并可撤销；拆分三个业务窗口 preload，校验所有 IPC sender/frame/页面及载荷，日志转发保留脱敏与大小边界。
- 阶段 3B 修复 F-41/F-30/F-42/F-35/F-36，并处理 F-34 的坐标域风险：恢复确认重检当前权限，显式最小 scope，统一文件写入确认及限额，有界租约、清理后替换、trace 故障停止，线程 DPI 上下文与逐动作 SendInput。真实多屏/混合 DPI 的未验组合单独记录。
- 阶段四处理 F-04/F-62/F-23/F-22/F-61/F-65/F-63/F-20/F-21/F-64/F-24/F-25：结构化服务错误与有限重试、TTS 可见降级/独立完成、能力状态、owner/source 上一帧、单一 WS 去抖职责和真实小图回归。
- 阶段五处理 F-13/F-12/F-14/F-10/F-11/F-50：压缩完整较早工具组，注入有界近期观察，显式批量知识索引及失败保留旧快照，兼容旧历史；基准后保留本地词法和进程内任务契约。
- 阶段六处理 F-40/F-43/F-60/F-74/F-80/F-76/F-45/F-81：工具注册与 schema fail-fast、明确配置优先级/保存范围、外部 cwd 实际验收、编译浏览器入口和文档规范修正；评估 F-07/F-44 后将架构搬迁和命名统一列为独立增强。
- 分阶段跟踪运行时/记忆、采集/IPC、执行边界、错误/观察、上下文/能力、工程/澄清；后续阶段须先补对应 delta/设计和失败测试，再修改实现。
- 保留当前无凭据本地连接、确认/租约、工作区、任务非持久化及 kill switch 的既有契约。

## Capabilities

### New Capabilities

- `agent-runtime-concurrency`: 定义共享 Agent 串行执行、非阻塞 WS、取消检查点和有限退出等待。
- `desktop-observation-consent`: 定义观察来源选择、有限媒体授权、指示及撤销；与后端窗口控制授权分离。
- `electron-window-capabilities`: 定义各窗口 preload、IPC 身份、媒体权限和转发数据边界。
- `execution-authorization-boundaries`: 定义确认恢复、文件与输入 scope、租约清理和原生坐标/输入边界。
- `service-errors-and-observation`: 定义服务错误/重试、语音降级、可选能力状态和观察状态归属。
- `knowledge-capability-boundaries`: 明确可选知识索引、显式上传构建及旧记忆兼容字段。
- `tool-registration-integrity`: 明确重复注册、显式替换与 schema/执行签名验证。
- `runtime-configuration-precedence`: 定义项目 .env、进程环境、工作区持久化与运行时模型设置的生存期。
- `built-frontend-serving`: 定义浏览器编译入口、静态目录及实际启动命令。

### Modified Capabilities

- `typed-frontend-runtime`: 明确长期凭据不进入 WS URL，工单失败可观察且无不安全回退；扩展 Trace 自由文本脱敏和递归边界验收。
- `conversation-retrieval`: 摘要成功后校验历史快照，原子更新摘要和归档。
- `tool-execution-confirmation`: 确认 TTL 清理、容量、owner 隔离与不可重用。
- `demand-driven-tool-discovery`: owner 缓存总量、TTL 与断连回收。
- `one-shot-task-runtime`: 取消在模型返回后和下一工具执行前生效。
- `agent-context-assembly`: 计入工具参数并压缩完整早期工具组，保留最新工具轮与待确认，提供有界近期观察。
- `agent-capability-policy`: 保留 canonical 名称/顺序和有参数工具契约，六个旧无输入工具改为准确空参数表。

各阶段实证与产品取舍记录在对应 phase 验收文件。任务完成包含误报复核与增强延期的明确决策，不宣称已实现所有建议或已完成未测硬件组合。

## Impact

- 新增 `docs/remediation-checklist-2026-10-16.md` 与本变更规划/验收记录。
- 阶段一代码限定在 AgentClient、Trace 脱敏及对应测试/说明，不更改后端鉴权 API 或业务副作用。
- 阶段二涉及 MemoryManager、EchoAgent、WS 工作线程桥、任务取消和对应测试；保持共享主会话与后台任务隔离，不迁移存储格式。
- 阶段 3B 涉及确认、文件工具及 desktop_control；新增默认跳过的受控原生输入验收，仅显式启用时操作本进程测试窗口。未验证硬件组合不宣称通过。
- 阶段四涉及 LLM/Vision/TTS/Observer、Agent/任务及 WS/health 协议；前端显示可关闭的服务告警，保留失败部分并独立完成文字。新增 shared/observer-policy.json 随源码部署；没有新增 /observe HTTP 端点。
- 阶段五涉及上下文、观察窗口与 RAG 事务索引，不自动向 embedding 服务上传聊天历史；L3/L4 数据原样兼容。
- 阶段六涉及 ToolRegistry、六项无输入 schema、dotenv 来源、编译静态入口和文档。旧 executor 关键字保留兼容；模型 API 更新只在当前后端进程生效；没有大规模服务拆分或 canonical 名称迁移。
- 无新依赖，无真实供应商调用，无密钥/截图落盘；不改 `.env`，不自动创建版本、提交或标签。
