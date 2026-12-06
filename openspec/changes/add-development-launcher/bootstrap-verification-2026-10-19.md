# 双击入口反馈与就绪验收（2026-10-19）

用户报告：Start-Echo.cmd 打开空命令行，看不到启动器。检查现有 CMD→PowerShell→Node→Electron 链路后，分别以配置终端 PATH、资源管理器原始 PATH、默认启动器配置进行实际测试，当时均能打开窗口，未稳定复现原始卡死。确认的缺陷是入口没有阶段提示，并在窗口打开后持续保留空命令行；原测试还提前注入 Node 路径，未覆盖原始 PATH。

## 修正

- CMD/PowerShell/Node 显示启动阶段，错误仍保留可读命令行并返回非零状态。
- 双击路径使用 Node IPC 等待可信控制 Renderer 完成初始状态渲染，最多等待 30 秒。窗口先完成初始化，再显示并聚焦；收到就绪确认后父入口退出，控制进程独立运行。
- 提前退出、spawn 错误、初始化失败或超时不会被视为窗口已就绪；只清理本次新建的未就绪进程树，清理失败同时保留原错误。
- 重复双击显式复用单实例并激活现有窗口，不清理现有实例。npm run dev:launcher 的前台诊断模式保留。
- 原始 PATH 场景不依赖测试预先设置 ECHO_NODE/ECHO_PYTHON/ECHO_NPM_CLI。

## 验收

| 检查 | 结果 |
| --- | --- |
| 定向失败先验 | 六项最初因没有 waitForWindow/launchDetached 行为而失败；实现后通过，另加无 PID spawn 错误和清理错误保留检查，共八项通过。 |
| Node 生命周期与策略 | launcher-controller、launcher-bootstrap、window-policy 合计 30 项通过，无跳过。 |
| 真实 CMD 入口 | launcher-entry.mjs 在配置 PATH 和 --explorer-env 原始 PATH 两种环境均通过。确认 CMD 进程退出码 0、控制窗口仍可操作、再次启动复用、关闭后测试端口释放。 |
| 显示与截图 | 已查看 output/launcher-smoke/entry.png，控制界面及运行模式、服务卡片、工具和日志区域正常显示。 |
| 完整集成 | launcher-electron.mjs 通过：开发与本地模式、preload/WS、Vite 热更新、Python 重载、服务重启、启动取消、窗口关闭后全部自有端口释放。summary.json 为本次生成。 |
| 正常用户入口 | 最后通过原 Start-Echo.cmd 打开默认配置的启动器，输出 Control window ready，入口返回 0，保留正常控制窗口供用户使用。未自动启动业务会话。 |
| 静态检查 | 修改的 JS/CJS/MJS 定向 Prettier 检查、Node 语法检查、git diff --check 与本变更严格 OpenSpec 校验通过。 |

两项测试细节已修正：独立 GUI 的原生子进程可能继承输出句柄，测试原来等待 close/EOF 导致父进程已退出（exitCode=0）却误报超时；现在以 CMD 的 exit 事件判断入口生命周期。完整集成第一次在第三次收集控制窗截图时超时，现明确显示并激活专用测试控制窗后重跑完整流程通过。

本轮不将未复现的原始卡死归因于 Node 缺失或固定的 GPU 故障，也未关闭 Chromium 沙箱或 GPU。修复针对已确认的启动反馈、就绪判断与入口进程生存期。保留已有未提交工作，未修改 .env、安装依赖或创建提交/标签。
