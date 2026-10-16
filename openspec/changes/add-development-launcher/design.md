## Context

现有 `main_launcher.js` 同时负责启动后端和业务桌面；Electron 固定加载 `renderer/`，Vite 已存在。Python 虚拟环境位于 `.venv`；本机 Node.js 可从 PATH 或已安装的缓存运行时定位。动机见 proposal.md。

## Goals / Non-Goals

- 控制窗口与业务桌面使用独立 Electron 进程。业务崩溃时控制窗口和日志仍保留。
- 第一版面向 Windows，本地监听 `127.0.0.1`，默认 API 18000、Vite 5173。
- 不实现发布更新、版本管理、自动下载运行时或业务权限调整；不改写模型配置。

## Decisions

1. 使用无需构建的原生 HTML/CSS/JS 控制窗口和 Electron preload 白名单 IPC，复用现有依赖。相较引入另一套 GUI 框架，环境成本较低，修改控制器也只需重启。
2. 将纯 Node 进程管理器从窗口代码拆开。状态事件驱动 UI；服务命令使用参数数组及固定执行文件，避免任意命令入口。串行变更状态，停止可以取消当前启动。
3. 开发后端通过 `.venv` Python 运行 Uvicorn reload；只监听业务 Python 目录，避免日志和依赖目录变化引发重载。Vite 使用固定端口并严格占用检查；Electron 仅允许回环 HTTP 开发页，沿用现有 preload。
4. 本地模式先类型检查并构建 renderer，再运行普通后端和现有桌面入口。启动器不使用会再次创建后端的旧 launcher 入口。既有发布流程保持可用。
5. 就绪检测验证 Echo 健康响应及服务身份，外部后端只连接、不归属。Windows 对已记录的子进程 PID 清理进程树；不通过端口反查并杀死进程。
6. 开发 Origin 仅在启动器显式设置且地址为回环 HTTP 时加入后端许可列表。开发桌面显式绑定启动器地址，避免旧 localStorage 指向其他服务。
7. 日志先脱敏再写入有界文件/内存；加载 `.env` 中的敏感值用于过滤，不把值暴露给窗口。每次启动/重启刷新过滤值。
8. 提供环境检查和显式依赖同步，不在每次启动时安装。使用 `pip install -r requirements.txt` 和 `npm ci`，同步期间允许取消。
9. 控制窗口使用首次启动时复制到 `%LOCALAPPDATA%/EchoDevelopmentLauncher/runtime/<version>` 的运行时，避免 Windows 锁定 `node_modules/electron` 导致 `npm ci` 无法同步。副本按 Electron 版本复用，不包含业务代码，也不属于发布打包。本机验证发现工作区内的运行时副本在 Windows 沙箱初始化时退出，放在用户应用缓存目录可正常启动；保持 Chromium 沙箱启用。

## Risks / Trade-offs

- Windows reload/Electron 会创建孙进程 → 对仍由管理器持有的进程树清理，集成测试检查端口释放。
- 外部服务的模式和环境不能由启动器保证 → 显示外部状态并禁止后端重启，提示停止原服务后重新启动。
- 热更新不覆盖 Electron main/preload 和 `.env` → 明确提供重启桌面、重启后端。
- 本机缓存运行时路径可能变化 → 优先 PATH 和显式运行时配置，缺失时报告；不自动修改系统 PATH。
- 日志可能包含分块敏感输出 → 按行缓冲再脱敏，限制行长度、总行数和文件大小。

## Migration Plan

新增入口与文档，保留旧启动脚本对应的直接运行命令。先完成控制器单元测试，再进行两模式真实后端和 Electron 验证。回退时使用既有 `launcher:start`，删除新增入口即可；用户配置和数据无需迁移。
