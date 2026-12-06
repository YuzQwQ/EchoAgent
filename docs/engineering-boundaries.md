# 工具契约与架构核查（2026-10-18）

## 注册与参数契约

`ToolRegistry.register(tool)` 现在拒绝重复 canonical 名称；只有显式 `register(tool, replace=True)` 才允许替换。验证失败保留原实例、元数据和注册顺序。替换不会继承旧工具的 pending 确认，恢复仍重新检查冻结实例和当前权限。

每个工具必须声明实际 schema；注册时核对名称、object 参数、properties/required 和 execute 签名，不执行工具。`BaseTool.to_dict()` 不再猜测 action/content。六个旧工具 VisionModule、TTSModule、MemorySystem、SystemSelfAwareness、ProjectHistory、GetCurrentTime 使用显式无参数 schema；execute 仍接受旧的多余关键字，以保持已有调用兼容。其余有参数工具的公开 schema 和 canonical 名称保持不变。

测试同时覆盖 chat、observer、background，以及受治理学习、视觉技能学习和单步/连续视觉控制的开启组合。可选服务由无副作用对象替代，仅核查注册与 schema，不开启真实键鼠或供应商调用。新增工具应先运行 `test_tool_registration_integrity.py`；遗漏/错配 schema 会在开发时失败。

## F-44：保留名称，延期统一

混合命名是既有兼容契约，当前保留 GetCurrentTime、ProjectHistory 等旧名。未注册的 get_current_time 仍返回 unknown tool，不根据模型输入猜别名。没有本轮新增别名或弃用提示。

统一命名属于增强，另一个变更至少需要规定唯一模型可见名称、受控别名范围、旧调用/发现缓存/确认引用如何迁移，以及移除旧名的版本边界。不能把一次命名重构当作安全漏洞修复。

## F-07：评估后不做大规模搬迁

现有职责已有独立模块：core/runtime.py 处理串行执行/取消与异步桥接，core/service_errors.py 处理错误分类和服务生命周期，core/context_assembly.py 处理预算与组装，core/observer.py 处理观察 pipeline；工具策略/确认数据结构和 desktop_control 也各自独立。

EchoAgent 仍承担注册、回忆、对话和工具续跑的编排，确有维护成本。当前阶段不移动这些生命周期相关方法：owner、冻结确认、取消、服务刷新和发现缓存相互耦合，纯搬迁没有已复现的产品故障收益。本轮 F-07 处置为维护建议延期，不声称完成了服务拆分。

后续若实施，先单独提案并锁定：所有 runtime mode 的工具清单与顺序、chat/image/observer 消息顺序、确认恢复原参数与单次执行、取消/断连无晚到提交、工作区刷新和服务关闭、Trace/HTTP/WS 协议。再逐块抽取、不同时改协议或存储。当前行为回归用于证明本阶段修正保留这些契约，不代表未来拆分已经验收。

## 文档、路径与编码

README 使用实际 frontend 目录与 npm scripts；浏览器须先构建，使用 `/ui/renderer/index.html`。后端首页跳转构建入口，静态目录锚定项目根。Electron 的主页面/动效页已使用源码绝对路径，本阶段从外部 cwd 验证实际动效窗口与消息往返。

五处基础规范只补充 Purpose，不改已有 requirements。`.gitignore` 的 `开发日志.docx` 规则在原始 UTF-8 字节中正常，git check-ignore 实际命中；F-81 按未复现乱码关闭。报告中的 V/R 是原始审查标签，不覆盖本次证据。

完整处置仍见 [47 项清单](remediation-checklist-2026-10-16.md)。阶段 3B 未验的混合 DPI、多屏和负坐标实机组合继续 pending；增强建议延期与未测硬件均不算已经实现或验证。
