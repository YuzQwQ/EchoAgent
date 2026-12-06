# 开发启动器第一版验收

日期：2026-10-16（Asia/Shanghai）。实现前已创建 proposal、design、development-launcher delta spec 和任务清单，初始严格 OpenSpec 校验通过。

## 交付与操作入口

- 根目录 `Start-Echo.cmd` → PowerShell 环境定位 → Node 引导 → 独立 Electron 控制窗口。
- 开发模式：Vite 热更新、受限 Python 源码自动重载；本地模式：类型检查、构建后加载本地 renderer。
- 启停、后端/桌面独立重启、状态与 PID、外部后端识别、来源日志、开发者工具、API 文档、环境文件入口、显式环境检查和依赖同步。
- 运行时副本位于用户 LocalAppData，控制窗口与业务桌面进程分离；退出时清理本会话拥有的进程树，保留外部后端。
- 使用说明：`docs/development-launcher.md`。

## 验证证据

| 验证 | 结果 |
| --- | --- |
| `npm run test:launcher` | 15/15 通过：重复进程、孙进程端口释放、外部后端保留、端口冲突、异常退出、启动取消、同步互斥/取消、环境缺失、脱敏/分块输出/容量与轮换、缓存恢复、Vite 响应大小边界 |
| 前端 `npm run test:launcher:entry` | 真实执行 cmd → PowerShell → Node → Electron；从系统临时目录启动，项目定位正确，窗口隔离且正常退出 |
| 前端 `npm run test:launcher:electron` | 开发/本地两模式通过；业务 renderer、preload、WebSocket 正常；开发 trace 窗口正常加载 |
| Vite 热更新 | 临时修改 DailyView 模板，出现测试节点，renderer 内存标记保持；finally 恢复文件原文，git 无该文件差异 |
| Python reload | 临时变更根目录 config.py 时间戳，观察到重载日志，随后恢复原时间戳 |
| 后端/桌面重启 | 对应 PID 改变；健康接口及桌面恢复运行 |
| 停止/关闭清理 | 启动期间可取消；活动会话关闭后 API/Vite 监听端口均释放 |
| 实际依赖同步 | 设置 `ECHO_LAUNCHER_TEST_SYNC=1` 运行集成验证；控制窗口保持运行时 pip install 与 npm ci 成功，锁文件原文完全一致 |
| 前端 `npm run test:electron` | 原有桌面冒烟测试通过，日常 380×570、工作台 960×720；业务配置使用测试 profile 隔离 |
| 前端 `npm test` | 7 个文件、28 项测试通过，包括启动器地址优先级及原有配置兼容测试 |
| Python `unittest discover -s tests -p test_*.py -q` | 运行 227 项，226 通过、1 项跳过；包含新增开发 Origin 和 reload 范围测试 |
| 前端 `npm run lint` | 通过 |
| 前端 `npm run build:renderer` | 类型检查和 Vite 生产构建通过；第三方非模块脚本保留既有构建提示 |
| Python 编译 | api_server.py、run_backend.py、新增 Python 测试通过；缓存写入 output/pycache，避免本机旧 __pycache__ 权限影响 |
| 本次新增及修改的 TS/控制器/入口/测试格式检查 | 通过 |
| `git diff --check` | 通过 |
| `openspec validate add-development-launcher --strict` | 最终严格校验通过；apply 状态为 all_done，9/9 项任务完成 |

截图及集成结果位于忽略目录 `output/launcher-smoke/`：idle.png、development.png、local.png、entry.png、summary.json。无 API 密钥或模型配置副本写入规范文档。

## 已知限制与环境问题

- 全量 `npm run format:check` 未通过：50 个未修改的既有前端文件存在格式告警。本次未进行无关的全仓格式化；本次改动的定向检查通过。
- 现有第三方 Live2D/Pixi 库的缺失 source map 会在开发工具开启时产生 Vite 提示，不影响本次已验证的桌面渲染、热更新和连接。
- 本机工作区中复制的 Electron 在 Windows 沙箱初始化时退出；用户 LocalAppData 下的相同运行时通过。实现保持 Chromium 沙箱启用，使用应用缓存目录。
- 自动审批拒绝递归删除调试期间创建的运行时副本，返回 `blocked by policy`。副本留在已忽略的 `.venv/launcher-electron`、`output/launcher-runtime`、`output/launcher-native`；实际启动器使用 LocalAppData 中的运行时。
- 第一版面向 Windows；主进程/preload 和 `.env` 变更使用相应重启按钮。运行时首次安装仍由开发者完成，启动器不自动下载 Python/Node.js。

实现阶段未修改 `.env`，未创建提交或标签，也未归档或改动其他活跃 OpenSpec 变更。随后按用户要求准备 v0.8.0 本地提交与版本标签，版本说明记录于根目录 CHANGELOG.md。

## 2026-10-19 双击入口补充

已增加启动阶段提示、Renderer 就绪握手和双击命令行自动结束；实际原始 PATH、单实例复用及完整开发/本地模式通过。新增 8 项就绪测试，生命周期/策略共 30 项通过，详见 [双击入口验收](bootstrap-verification-2026-10-19.md)。本次没有提交或版本升级。
