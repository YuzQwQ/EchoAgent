# 阶段 3A 验收记录

日期：2026-10-17。范围：任务 4.1–4.4，F-71/F-72/F-73。基线为 v0.8.0 加前两阶段工作区变更。本轮未提交 Git、创建标签或升级版本。

## 交付

- 观察须从窗口/显示器列表明确选择，没有默认项。枚举禁用缩略图；主进程保存短暂的一次性来源选择，getDisplayMedia handler 校验主窗口、主 frame、可信 URL、用户手势及选择代次，只授予所选对象，无首屏回退，不请求系统音频。
- 持续来源条显示类型与名称，日常/工作台共享，提供更换与停止。停止、断连、导航、来源结束及媒体/播放失败会撤销、停止轨道并作废迟到结果。更换先停止旧来源，必须重新选择。状态不写 localStorage，不产生输入授权。
- 主/日志/动作各自使用 preload；日志仅收日志/请求清空，动作仅收列表/选择有效 group/index。辅助窗独立非持久化 session、拒绝媒体，三个窗口显式 sandbox/contextIsolation。业务 IPC 校验 webContents 身份、mainFrame、精确页面，拒绝外链导航和新窗。
- Trace 结构、事件类型/level、JSON 类型、深度、条目、节点和字节受限。前端最近快照不超过 512 KiB，主进程最多接受 1 MiB/1000 条，并再次脱敏常见模式。畸形载荷不覆盖有效日志。动作列表/索引和 shell mode 同样校验。
- 为可信页面路径，动作窗改用源码绝对路径；F-74 外部 cwd 专项仍待阶段六。真实清空回归发现主日志页未挂载时分离窗不刷新，现由 App 立即转发清空后的快照。

## 先失败与验收

| 检查 | 结果 |
| --- | --- |
| 观察生命周期对旧实现 | 新增 8 项全部失败，复现未选择自动获取、取消/播放失败清理缺失等；`output/remediation-phase3a-observer-red.log` |
| 真实辅助窗对旧实现 | 日志窗仍暴露完整主桥，失败；`output/remediation-phase3a-windows-red.log` |
| 分离窗清空先测 | 离开日志页时清空后快照不更新，先失败再修正；`output/remediation-phase3a-clear-red.log` |
| 前端完整单测 | 9 文件、65 项全部通过（新增 8 项观察与 1 项快照字节上限） |
| `npm run test:window-policy` | 7 项全部通过：窗口/frame/URL 身份、Trace 结构/循环/字节/脱敏、动作范围、来源精确选择/一次使用/失效/异步撤销 |
| lint / renderer 构建 | 通过，构建包含 vue-tsc；保留原有第三方非 module script 提示 |
| `npm run test:windows:electron` | 通过：真实 IPC、伪造同页面主桥窗口拒绝、日志再次脱敏/超限丢弃、动作合法/越界、辅助媒体拒绝、未选/取消/切换/停止、分离窗清空 |
| 实际媒体范围 | 仅枚举测试创建的红/蓝纯色窗口，用原生窗口 source id 采集；JPEG 中心像素确认蓝→红随选择变化；切换工作台保留指示，停止后所有轨道 ended 且帧数不再增加 |
| 凭据 Electron 集成 | ticket-only WS、失败重试与恢复、日志显示/复制/分离窗脱敏通过 |
| 原有 Electron 烟测 | 日常 380×570、工作台 960×720、焦点让出/恢复通过 |
| 启动器 Electron 集成 | 开发/本地、渲染器/preload/WS、HMR、Python 重载、重启/取消及端口释放通过 |
| 完整后端回归 | 246 项，245 通过、1 跳过；`output/remediation-phase3a-backend.log` |
| OpenSpec 严格校验 / diff 空白检查 | 通过 |

UI 截图已检查：`output/remediation-phase3a/source-selector.png` 与 `observation-indicator.png`，来源条在工作台独立占行，不覆盖导航或标题。脚本仅返回测试窗口列表，无真实显示器/用户窗口帧，无真实视觉/TTS 调用，无系统键鼠注入。窗口像素仅供测试内存断言，不写入业务 Trace。唯一后端跳过仍是既有 Windows 符号链接权限不足（WinError 1314）。

## 适用边界

- 实际采集验收限于当前 Windows/Electron 39 的受控窗口。显示器分支有来源控制器测试；没有采集用户显示器，也不宣称验证了真实多屏/DPI、受保护窗口或其他系统。
- Electron 39 对桌面视频也检查 media/video；直接拒绝主窗全部 video 会使合法观察失败。最终方案限定可信主窗口及已有选择，再由 display-media handler 绑定精确来源；辅助窗口媒体始终拒绝。麦克风保留原策略，本轮未读取真实麦克风。
- 主窗口仍是应用可信控制界面；本轮隔离业务 IPC/辅助媒体能力，不改变后端鉴权、冻结动作、租约或 kill switch。观察来源选择不授予输入权限。
- F-83 仅核销本阶段证据。下一阶段 3B 处理执行授权与输入边界，剩余任务保持未完成，整个 OpenSpec 不归档。
