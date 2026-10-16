# Echo 开发启动器

双击项目根目录的 `Start-Echo.cmd`，或运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\develop\Echo\EchoAgent\scripts\start-local.ps1
```

入口根据自身位置定位项目，可从其他目录或桌面快捷方式启动，无需制作安装包。控制窗口与 Echo 桌面分别运行；窗口关闭会停止本次启动器创建的进程树。旧的直接启动方式仍可使用 `scripts/start-local.ps1 -Direct`。

## 运行模式

| 模式 | 前端 | 后端 | 使用场景 |
| --- | --- | --- | --- |
| 开发调试 | Vite，默认 127.0.0.1:5173，热更新 | 127.0.0.1:18000，Python 源码自动重载 | 日常开发 |
| 本地运行 | 先执行类型检查、构建，再加载本地 renderer 文件 | 普通运行，不自动重载 | 自用与完整流程验证 |

修改 Vue、CSS、前端 TypeScript 会热更新。根目录 Python、`core/` 和 `config/` 中 Python 文件修改会触发后端重载；不会扫描 `.venv`、前端依赖或输出目录。`.env` 修改后点击“重启后端”；Electron 主进程或 preload 修改后点击“重启桌面”。控制器自身修改后重新打开启动器。

一键启动按环境检查 → 本地模式构建 → 后端健康检查 → 开发模式 Vite 就绪 → 桌面加载的顺序进行。启动失败会记录原因并清理本次会话，启动中也可点击“全部停止”。

## 工具和日志

- “检查环境”：检查运行时、Python 导入依赖和前端依赖，不自动安装。
- “同步依赖”：停止会话后显式执行虚拟环境中的 `pip install -r requirements.txt` 和前端 `npm ci`。前端遵循锁文件。首次缺失运行时或虚拟环境时需要先安装/创建它们。
- “开发者工具”：打开业务桌面的开发者工具；后端日志和异常在“后端”日志中查看。
- “API 文档”：打开本地 `/docs`。后端未运行时该地址不可用。
- “打开 .env”：使用系统关联编辑器打开项目环境文件，启动器不保存另一份密钥。
- 日志按来源筛选，保留最近 1000 条；文件在 `output/launcher/`，约每 1 MiB 轮换，最多保留当前和上一份。配置密钥、凭证字段在显示和写盘前脱敏。

后端使用项目 `.env` 和项目根目录的 `.echo_runtime_config.json`；启动器不读取旧打包程序的 AppData 配置。业务桌面显式连接本次会话的本地地址，避免旧的已保存远程地址影响调试。

## 进程归属和端口

检测到端口上的健康 Echo 后端时会标记“外部运行”，仅连接；停止启动器不会关闭它，也不能用“重启后端”重启它。要改变它的模式或环境，请先关闭原后端，再由启动器启动。其他程序占用 API 端口或 Vite 端口时会报错，不按端口杀进程。

默认端口可通过 `ECHO_LAUNCHER_API_PORT` 和 `ECHO_LAUNCHER_VITE_PORT` 覆盖；只在本机回环地址监听。开发 Origin 仅在启动器启动的开发后端中显式允许。

## 运行环境

优先使用 `.venv/Scripts/python.exe` 和 PATH 中的 Node.js/npm；当前机器也支持已有的 Codex 缓存 Node.js 和项目本地 npm。入口只调整当前进程的环境，不修改系统 PATH。

可使用 `ECHO_PYTHON`、`ECHO_NODE`、`ECHO_NPM_CLI` 指定运行时；`ECHO_NPM_CLI` 是 `npm-cli.js` 的完整路径。推荐 Node.js 22.12+ 或 24+。首次安装需可用的网络连接。

首次打开会按 Electron 版本在 `%LOCALAPPDATA%/EchoDevelopmentLauncher/runtime/` 准备一份控制窗口运行时，后续复用。它让“同步依赖”可以更新前端 Electron 文件，不会被正在运行的控制窗口锁住；业务源码始终直接读取项目文件。

如果依赖同步被中断，已准备的运行时仍可用于重新打开控制窗口并再次同步依赖。

从已配置好运行时的终端还可执行 `npm run dev:launcher`。生命周期测试执行 `npm run test:launcher`；真实 Electron 验证执行前端目录中的 `npm run test:launcher:electron`。
