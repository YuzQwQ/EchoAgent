# 桌面观察来源与窗口权限

在日常模式点击“观察模式”，选择一个窗口或显示器，再点击“开始观察”。列表默认不选中任何来源；取消不会采集。枚举不生成缩略图，来源名称和选择只留在本次进程，不写入设置或日志。

画面会发送给已配置的视觉服务。观察只提供图像，不授予键鼠控制权限；后端单步动作确认、控制租约和紧急停止继续独立生效。

观察期间，日常模式和工作台都持续显示来源名称、类型、“更换来源”和“停止观察”。切换界面保留观察状态；更换来源先停旧来源，再重新选择。停止、连接断开、页面重载、来源结束或开始失败时，会停止轨道、取消定时器并作废尚未完成的开始操作。来源消失会拒绝启动，不回退主显示器。

主进程只把当前选定来源交给可信主页面的 `getDisplayMedia` 请求，每次选择仅供一次请求使用，且不请求系统音频。Windows 的 Electron 39 同时对桌面视频进行 media 权限检查；该许可限于已有选择的主窗口，最终显示媒体来源由主进程 handler 绑定。系统录屏权限或某些窗口的系统限制仍可能导致采集失败，此时需重新选择。

| 窗口 | preload 能力 | 媒体权限 |
| --- | --- | --- |
| 主窗口 | 设置/布局、观察来源、日志转发、动作列表、视觉执行焦点协调 | 保留麦克风；观察须先选择来源 |
| 日志窗口 | 接收日志、通知就绪、请求清空 | 拒绝 |
| 动作窗口 | 接收动作列表、发送列表内 group/index | 拒绝 |

三个窗口均启用 sandbox 和 context isolation。辅助窗口使用独立的非持久化浏览器 session。所有业务 IPC 同时核对窗口对象、main frame 和精确页面路径；复制 preload 的其他窗口、子 frame、导航后的页面都不能借用权限。外部导航和新窗口被拒绝。这是客户端 IPC/媒体边界，后端 HTTP/WS 鉴权规则保持原样。

日志在入 store 时按已知凭据和常见模式脱敏。发送到分离窗的快照只保留最近 512 KiB；主进程校验事件结构、层级、条目、JSON 类型和数量，再做敏感字段/常见文本模式脱敏，总体限制为 1 MiB、最多 1000 条。被拒载荷不覆盖上次有效结果。分离窗清空在主窗口不显示日志页时仍生效。

验证命令（`frontend/` 目录）：

```powershell
npm test
npm run test:window-policy
npm run lint
npm run build:renderer
npm run test:windows:electron
```

Electron 回归只枚举测试创建的红/蓝纯色窗口，检查实际帧颜色、切换、撤销、IPC 拒绝和日志清空，不采集用户显示器或真实窗口，不调用视觉模型、不注入桌面输入。真实多显示器/DPI、其他操作系统和受保护窗口不在本次实机结论内。

API 依据：[Electron desktopCapturer](https://www.electronjs.org/docs/latest/api/desktop-capturer)、[session 媒体与权限处理](https://www.electronjs.org/docs/latest/api/session)、[IPC sender 校验](https://www.electronjs.org/docs/latest/tutorial/security#17-validate-the-sender-of-all-ipc-messages)。实现以项目 Electron 39 类型及受控实际测试为准。
