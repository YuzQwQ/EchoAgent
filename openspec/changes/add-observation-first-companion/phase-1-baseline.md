# 首阶段桌面观察基线

2026-12-06 在 Windows 上以 `50b754e` 为基线。Electron 39.2.7 使用已有的本地 renderer 构建，未重新构建。Node 24.22.3、Vitest 4.1.10、Python 3.12.14。以下结果记录改动前的行为。

## 权限与数据流

| 入口 | 基线权限、处理位置及数据流 | 首版接入要求 |
| --- | --- | --- |
| 本机 Electron 窗口 | 主窗口提供来源选择，枚举关闭缩略图和图标。主进程校验窗口、主 frame、页面和用户手势；重查并一次性交付所选媒体源，仅视频。渲染端帧差触发 JPEG，经当前连接的 `/ws/chat` 交给后端视觉服务。 | 清单刷新只读本机元数据。单窗授权关联同一窗口实例、当前连接和目的地。 |
| Bridge 窗口 | `main_bridge.js` 与本机版共用 `bootEchoShell`、preload 和采集控制器。采集发生在客户端机器，图片随客户端 WebSocket 前往配置的 Bridge 后端，再由该后端调用视觉服务。 | 复用本机授权，授权前展示后端和视觉接收方。 |
| 旧整屏来源 | 现有选择器由同一控制器提供 `window` 和 `screen`，用户可显式选显示器；整屏与窗口帧走同一观察包。旧 `auto_observe` 和 `image + mode=observer` 都能收已编码的图片。WS 连接有既有鉴权，`source_id` 由调用端提供，服务端未校验窗口授权。 | 默认观察入口排除显示器及旧观察包旁路；外发前关联已授权窗口。 |
| 旧按标题截图 | 后端 Agent 的 `screenshot_window` 按标题子串取第一扇可见窗口，用 Win32 `PrintWindow` 保存到工作区 `screenshots/`。`observe_window` 调用该截图工具，随后读取 PNG 并请求视觉服务。二者标记需要工具确认，走 chat/observer 工具路径，使用后端机器的桌面。 | 将按标题工具与新版自动观察隔离。窗口控制继续走独立权限入口。 |
| 手动图像附件 | Vue 文件选择器经 `FileReader` 发普通 `image` 包，服务端默认 mode 为 `manual`，走 `agent.process_image`。旧 Streamlit 页由用户选文件后显式点击发送。 | 保留用户主动发送及普通聊天的独立路径。 |

主进程的 Trace 和动效窗口使用隔离的 session；媒体处理只授予受信主窗口，桌面视频绑定所选来源。现有前端在断连、设置重连、用户停止或轨道结束时停止媒体并重置，停止时发送 `observer_reset`。来源与前一帧上下文按连接和来源区分；服务失败发 `observer_error` 与结构化视觉告警。观察结果仍可出现在 Trace、触发普通聊天，或经 `add_observation_to_context` 写 L0。当前无单设的 HTTP `/observe` 路由。

源码入口见 [桌面模式](../../../frontend/main.js)、[Bridge 模式](../../../frontend/main_bridge.js)、[主进程权限](../../../frontend/electron-shell.js)、[采集控制器](../../../frontend/capture-controller.cjs)、[ScreenObserver](../../../frontend/src/services/screenObserver.ts)、[观察与附件 WS](../../../api_server.py)、[按标题截图工具](../../../core/tools/system_tools.py)、[Vue 附件](../../../frontend/src/components/shared/ComposerBox.vue)和 [Streamlit 附件](../../../app.py)。

## 基线结果

| 从 `frontend/` 执行 | 结果 |
| --- | --- |
| `node.exe --test tests/window-policy.test.cjs` | 7/7，通过发送端、来源单次发放、无回退及撤销。 |
| `node.exe ./node_modules/vitest/vitest.mjs run src/services/screenObserver.test.ts` | 8/8，通过授权、获取流、播放过程中停止、轨道结束及迟到媒体释放。 |
| `node.exe tests/window-boundaries-electron.mjs` | 通过 IPC 与 Trace、辅助窗口媒体隔离、受控蓝窗切红窗的真实帧颜色检查。撤销后帧数未增加。脚本使用现有构建，枚举只保留两扇测试窗口，连接发帧被替换为本地记录。 |

从仓库根目录执行以下命令，两项均通过。它们覆盖两个 WS owner 同名来源隔离、换源、reset、重连，以及模型阻塞期间 reset 能丢弃队列和旧模型输出。

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v tests.test_error_observation_protocol.ErrorObservationProtocolTests.test_ws_first_frame_two_owners_reset_and_source_switch tests.test_error_observation_protocol.ErrorObservationProtocolTests.test_reset_received_during_model_call_discards_late_observation
```

此处 Electron 验收覆盖已有本地运行入口。开发渲染热加载、实际 Bridge 链路、同名及遮挡、最小化、锁屏和多屏 DPI 属后续验收。当前 shell 无 npm 命令，已用本机 Node 和装好的依赖直接执行。

## 撤销后仍写入旧帧

上面的在途模型测试覆盖 reset **先于**视觉模型返回。本次另外以本地 WebSocket、纯黑合成 PNG、替身视觉服务和内存断言复现两个旧入口的结果提交竞态。顺序为模型返回 NOTICE、阻塞首个 `observer_result` 发送、确认接收循环已执行 reset、确认目前零笔 L0、放行发送。两条路径均再发 `observer_result` 和 `observer_record`，并各向内存替身写一笔旧描述。未调用真实视觉服务或写用户记忆。

阶段 C 的防回归验收将检查撤销后旧结果是否进入提醒、上下文或记忆。测试使用受控内容和替身视觉服务。

## 首版 A 验收

主进程通过 Electron 来源 ID 与本机 Windows 窗口句柄关联。同一窗口清单可由日常模式或工作台打开，并在面板显示时刷新。Windows 元数据读取失败时，可用的 Electron 来源显示为「状态未知」。仅 Windows 识别出的窗口显示为不可观察或已最小化。

| 从 `frontend/` 执行 | 结果 |
| --- | --- |
| `node.exe tests/window-boundaries-electron.mjs` | 本地模式及构建后的 Renderer 通过。 |
| `node.exe tests/window-boundaries-electron.mjs --bridge --dev` | Bridge 入口及 Vite 开发 Renderer 通过。后端地址为本机测试地址，实际观察发送由内存夹具接管。 |
| `node.exe --test tests/window-policy.test.cjs` | 10/10，通过窗口精确关联、不可采集来源及本机元数据降级检查。 |
| `node.exe node_modules/vitest/vitest.mjs run` | 73/73，包含 6 项新增的窗口面板回归。 |

两次 Electron 测试都验证了同名窗口分列、窗口新开和关闭、过期选择清除、前台与最小化状态，以及未授权时零媒体请求、零网络发送。蓝窗观察期间用红窗覆盖，收到的帧继续显示蓝窗；打开、刷新及取消待选清单保留当前观察。两个真实帧来源均为测试自建窗口。锁屏、系统受保护窗口、真实远端后端和混合 DPI 仍需专项验收。

## 首版 B 验收

窗口权限绑定到通过 Win32 核对的实例，实例标识随桌面应用运行生成。主进程在确认授权、取流及预览期间复核窗口。实测发现 Electron 来源 ID 的第三段可能为 `2`。解析已兼容该整数段，授权继续要求完整来源 ID 与原生实例同时匹配。

| 检查 | 结果 |
| --- | --- |
| Windows Electron 本地构建和 Bridge 开发渲染 | 两组均通过。各自验证禁止与解除禁止、刷新保留有效窗口、前台切换、真实窗口最小化与关闭、同名重建、模拟锁屏与解锁，以及非可信窗口对授权 IPC 的访问被拒绝。 |
| 画面与发送 | 在内存中验证受控红蓝窗口的真实帧。两个模式都保持零观察帧发送。渲染端单测确认该预览路径不编码或排队观察帧。 |
| 自动化 | 80 项前端单测、13 项 Node 窗口策略测试、2 项 WebSocket 观察基线及类型检查、lint 和构建均通过。 |

锁屏使用 Electron 系统事件替身验证。真实后端的画面传输协商、端到端撤销及旧观察旁路的关闭仍由首版 C 验收。

## 首版 C 验收

Electron 同时只允许一个经确认的窗口实例采集。WebSocket 使用 v1 观察协议，将同一条已鉴权连接、窗口授权生成的会话 ID 和视觉配置版本绑定。获得后端确认后才编码并发送画面。后端只保留当前会话最新的待处理帧，视觉请求绑定已确认的接收方，禁用重定向。回复直接展示在观察状态旁，停用时清除。

撤销时客户端立即停止采集和发送，清除已有提示。服务端在派发前及获取 WebSocket 发送锁后核对会话。撤销已经交给视觉服务的请求时，服务仍可能读取已接收的画面，Echo 会丢弃迟到结果。旧自动观察消息与默认的服务端桌面读取工具已关闭。

| 检查 | 结果 |
| --- | --- |
| 本地构建和 Bridge 开发渲染 | 两条真实 Electron 路径通过。回环后端及替身视觉服务仅收到用户已允许的红窗画面，即使禁止的蓝窗覆盖红窗并成为前台。红窗最小化后，后端确认停止，随后放行的模型结果未出现在界面。 |
| 前端屏障 | 86 项 Vitest 测试和 13 项 Node 窗口策略测试通过。验证了待授权、待取流、待播放、待确认开始的撤销，以及旧后端、过期回复、接收方变化、锁屏事件、来源失效与同名重开。TypeScript、ESLint 和 Vite 构建通过。 |
| 后端屏障 | Python 共运行 551 项，542 项通过、9 项跳过。新增会话协议回归覆盖鉴权、连接隔离、排队等 Agent 锁、模型在途、模型返回后尚未提交、断连和接收方变化，并验证聊天、手动附件、任务和记忆边界。此前的两项旧协议用新会话协议覆盖。 |
| Windows 打包资源 | Launcher 和 Bridge 解包目录的 ASAR 均包含采集控制器、Win32 窗口清单、preload 和 Renderer。Launcher 含新版后端模块及共享观察策略，Bridge 连接配置的后端。Bridge 验收时临时关闭可执行文件签名和资源编辑，当前环境缺少签名辅助工具解压所需的符号链接权限。 |

双窗测试使用本机 Win32 窗口、回环 WebSocket 和替身视觉服务。锁屏使用模拟事件。实际远程后端、真实系统锁屏、混合 DPI、受保护窗口及签名安装包留待专项验证。
