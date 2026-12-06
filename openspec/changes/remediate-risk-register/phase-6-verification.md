# 阶段六验收（2026-10-18）

范围为任务 8.1–8.4。先写 phase-6-design.md 与对应 delta，故障注入再修复。保留之前未提交的阶段一至五变更；本阶段没有提交、标签、版本升级或自动归档。

## 逐项结果

| 编号 | 处置与证据 |
| --- | --- |
| F-40 | 已修复。默认拒绝同名注册，显式 replace=True 才替换；失败保留原实例与顺序。既有冻结确认在替换后拒绝执行的回归通过。 |
| F-43 | 已修复。确认六个旧无输入工具用了通用 action/content 表，改成显式空对象 schema；旧 execute 关键字兼容。BaseTool 缺 schema 直接失败，注册核对名称、object、required/properties 和执行签名。chat/observer/background 与视觉、学习开启组合均核查。 |
| F-60 | 已修复。只读项目根 .env，override=False，明确同名进程变量优先。隔离新进程验证进程/.env 冲突、外部 cwd、主键/旧别名，以及工作区 JSON/默认路径。 |
| F-45 | 复核关闭。导入完成后用默认 config 单例保存与再次读取成功，未知 JSON 字段保留；函数定义位置本身不会导致 NameError，没有增加无用的延迟 import。 |
| F-74 | 前阶段已修正路径，本阶段实际复验通过。从专用临时 cwd 启动 Electron，断言 process.cwd 未切回源码目录，主页面和动效页仍加载正确绝对路径；辅助页无主桥，动作选择正确往返。 |
| F-80 | 已修正。README 使用 frontend 结构、实际安装/启动/构建命令、编译浏览器入口和可选 Streamlit。额外确认原首页指向 raw TypeScript，现跳转 /ui/renderer/index.html，静态挂载锚定项目根。当前设置页没有模型参数表单，文档改为 .env 或授权 API，并解释保存范围。 |
| F-76 | 已修正五处 Purpose。严格比较 HEAD 与当前 Requirements 部分完全一致，不改既有安全语义；全量 OpenSpec 严格验证通过。 |
| F-81 | 复核关闭。真实 .gitignore 为无 BOM 的有效 UTF-8，开发日志.docx 字面量正确且 git check-ignore 命中；未照搬终端乱码结论或无证据改编码。 |
| F-07 | 评估后延期。已有 runtime、错误、上下文、观察、工具/桌面控制边界；本轮不大规模搬迁 EchoAgent，剩余耦合与后续提案前置契约写入 docs/engineering-boundaries.md。未声称实施了服务拆分。 |
| F-44 | 增强延期。保留 canonical 混合命名和顺序；未注册的 snake_case 替代名仍无效。没有引入别名猜测，后续统一需独立兼容/弃用迁移规范。 |

## 测试和命令

| 检查 | 实际结果 |
| --- | --- |
| 修正前定向失败 | output/phase6-registry-red.log：重复注册不抛错、缺失/错配 schema 被接收、六个无输入工具表错误；output/phase6-config-red.log 复现 override 和外部 cwd 配置问题。最终夹具创建空 .env，防止旧 find_dotenv 向父目录搜索。 |
| 后端整体 | `.venv/Scripts/python.exe -m unittest discover -s tests -q`：338 项，335 通过、3 项既有跳过。output/phase6-backend.log。缺前端构建产物时新增浏览器产物检查可明确跳过，本次已构建并实际通过。 |
| 新定向测试 | test_tool_registration_integrity.py 6 项；test_configuration_precedence.py 5 项（多次新进程）；test_runtime_config_contract.py 3 项（授权拒绝/成功、模型不持久化、工作区保存、编译入口及每个本地脚本 HTTP 200）。 |
| 既有夹具适配 | 两个旧测试工具补明确 schema；替换实例回归改用 replace=True；六项 schema 特征快照更新，canonical 名称/顺序和其余参数表不变。 |
| 前端 | 9 文件、67 项通过；npm run lint 与 npm run build:renderer 通过。既有 Live2D 非 module 脚本提示保留，不影响产物资源 HTTP 检查。 |
| Node 启动器/窗口策略 | `node --test --test-timeout=60000 tests/window-policy.test.cjs tests/launcher-controller.test.cjs`：22 项全部通过，无跳过。 |
| 实际 Electron | `node frontend/tests/external-cwd-electron.mjs` 通过；截图 output/remediation-phase6/external-cwd-motion.png 已查看，测试控件显示正常，只包含合成动作。 |
| README 入口帮助 | scripts/run_backend.py --help 接受 --port/--reload；streamlit run --help 确认 --server.address。未重新安装依赖或启动真实模型。 |
| 规范与完整性 | `openspec validate --all --strict --no-interactive`：18 项通过。五个 Purpose 之外 Requirements 不变；47 个风险编号无遗漏/重复；git diff --check 通过。 |

执行环境限制单独处理：受限沙箱最初无法加载 Python _ssl DLL，Git 子进程也被 DLL 限制阻断；启动器的子进程生命周期测试在沙箱失败并挂起，已停止该测试。获准在沙箱外重跑后，以上相同测试通过；没有把沙箱失败计作产品回归或以跳过替代。前端单测、lint/构建和 OpenSpec 在沙箱内完成。

## 最终范围与限制

OpenSpec 的 34 项执行任务已完成；47 项清单逐项有处置依据。F-11 embedding 混排、F-07 服务拆分、F-44 名称统一属于已评估延期增强；F-34 的混合 DPI、多屏、负坐标实机组合仍 pending，不计入实机全通过。其余阶段的单用户共享记忆、协作取消、已执行副作用不回滚和可信本地索引等限制仍沿用。

使用与取舍见 docs/runtime-configuration.md、docs/engineering-boundaries.md 和 docs/remediation-checklist-2026-10-16.md。本阶段完成可进入归档前复核，但没有自动归档其他活跃变更或宣告完整版本发布。
