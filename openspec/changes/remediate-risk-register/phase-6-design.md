# 阶段六设计与核查范围（2026-10-18）

本轮处理 8.1–8.4，不提交 Git、不发布版本。保持既有确认/owner/租约与 kill switch 语义，3B 未验硬件组合单独保留。

## 工具注册与 schema

F-40 确认存在：同名 register 会覆盖元数据与实例。默认冲突抛错，显式 `replace=True` 才允许替换，失败时保留原实例及注册顺序；确认恢复仍验证冻结实例，显式替换不承接旧权限。

F-43 具体为六个继承通用 action/content schema 的旧工具：VisionModule、TTSModule、MemorySystem、SystemSelfAwareness、ProjectHistory、GetCurrentTime。它们不需要输入，改为显式空参数 schema，execute 保留 **kwargs 以接收旧调用。BaseTool 不再提供猜测参数表；注册时验证 schema 名称、对象参数、required/property 关系、公开参数与 execute 签名，禁止以 **kwargs 掩盖缺失 schema。所有已注册工具在 chat/observer/background、视觉/学习开关组合下做静态清单核查，不执行键鼠或外部调用。

F-44 保留既有 canonical 名称及顺序，不在安全修复中改名。现行规范明确 unknown tool 不做别名猜测；snake_case 统一属于兼容性增强，本轮记录延期，需要独立迁移/别名/弃用规范后再做。

## 配置优先级和保存

F-60 确认存在，改为明确项目根目录 `.env`，不随 cwd 选择，也不覆盖已有进程同名变量。启动时每个键：进程环境 > 项目 .env > 代码默认。工作区保留原契约：有效 ECHO_WORKSPACE_ROOT（进程或 .env）> 本地 runtime JSON 的 workspace_root > ECHO_DEFAULT_WORKSPACE_ROOT > 项目默认目录。PRIMARY_* 与旧 LLM_* 的主键优先关系保留，来源优先级针对同名键。

模型设置经授权 API 覆盖当前进程实例及 os.environ，不写 .env 或服务端 runtime JSON。复核发现当前桌面设置页没有模型参数控件，README 不能继续声称有该表单或会本地保存模型参数；客户端 localStorage 只沿用连接/凭据/观察偏好。工作区选择写入 runtime JSON，再刷新资源。启动器继续把其已选运行时/工作区环境传给子进程，新 dotenv 行为应保证这些显式值不被 .env 反向覆盖。

F-45 需实证：模块函数在调用时解析单例，不因声明行号靠前就异常。用隔离新 Python 进程复制配置源码、合成 .env/runtime JSON、导入后默认保存并重新加载证明；不改用延迟 import，不读取用户真实配置或输出凭据。

## 路径、文档和规范

F-74 已改为 __dirname 绝对路径，本轮通过从临时 cwd 启动实际 Electron、打开动效窗口、点击固定测试动作验收。只使用专用测试配置和窗口。

F-80 修正 README 的 desktop-app 目录、安装/构建/浏览器地址，说明 /ui 需要先构建以及 Streamlit 是遗留可选入口，不声称它不存在或与桌面鉴权等价。用当前 CLI 帮助和本地 HTTP 静态路由核查文档命令。

F-76 只替换五个基础规范 Purpose 占位，不改 requirements；严格验证相关基础规范和本变更。F-81 核对原始 UTF-8 字节、忽略规则及 git check-ignore，不因终端显示推断文件损坏。

F-07 已有 runtime、service_errors、context_assembly、observer 与工具/桌面控制模块边界。进一步拆 EchoAgent 属于独立架构工作，本阶段选择不实施大规模搬迁。记录剩余耦合和将来拆分前必须锁定的生命周期、确认续跑与注册顺序等契约，以现有协议/行为回归作为维持证据。

最后逐项更新 47 项清单：已修复、复核关闭、增强延期及 F-34 硬件 pending 区别标注；完成本轮四项并不等于所有增强已实现或未测硬件已通过。
