# 执行授权边界

阶段 3B，2026-10-17；对应 F-41/F-30/F-42/F-35/F-34/F-36。

## 确认与文件工具

确认绑定 owner、冻结参数、工具对象和元数据，使用单调时钟到期、一次消费。批准时重新读取 Agent 当前运行模式及策略，仅可豁免当前明确的 `confirmation_required`；明确拒绝、工具替换或元数据变化使原确认失效，返回 `confirmation_authority_changed`。未知或不再暴露的工具继续拒绝。配置重载沿用已有的 pending 清空逻辑。

创建、覆盖、追加 `.txt` 均声明 medium/write/需确认，默认 enforce 策略强制执行。显式 compatibility 仍按原契约审计普通工具，因此需要确认边界时应保持 enforce；后台模式没有可用的用户确认通道。工具直接 Python 调用是内部可信边界，不替代 Agent 策略检查。

单次 UTF-8 内容最多 64 KiB，结果文件最多 1 MiB；追加的分隔换行也计入总量，覆盖可缩减已有文件。拒绝非字符串内容、绝对/父路径、非 `.txt`、ADS、设备名、尾点/空格、目录链接/重解析点和多重硬链接文件。路径与大小拒绝先于创建父目录，不改变已有内容。扩展名限制本来已存在，原报告“无扩展名限制”不成立。共享写锁串行化本进程的覆盖和追加，最终打开后检查硬链接数。该方案不提供对同机恶意进程竞态替换父目录的系统级沙箱，也没有全工作区磁盘配额或独立写入频率限制。

## 窗口 scope 与生命周期

`propose_window_action` 必须显式给出 `allowed_actions`；点击另需 `allowed_buttons`，键盘另需 `allowed_keys`，键数不得超过租约显示上限。无关 scope 不保留权限，缺参在截图之前拒绝。模型产生的动作继续受冻结窗口、scope、数量/时长、确认及全局 kill switch 约束。scope 约束动作类型/键/按钮，授权窗口内的坐标点击仍由视觉模型决定；没有元素级按钮授权。

租约总数不超过 128，终态在原到期时间后 300 秒剪枝，容量压力可提前回收终态；有效租约不被驱逐，满额明确拒绝。清理在访问和新增时触发。pending 租约请求同样最多 128，每 owner 仅保留最新一条，重试不会恢复旧 ID，错误 owner 不消费合法请求。

新会话须等待旧工作线程退出，包括释放输入和发送终态事件。所有正常/异常退出均撤销租约；旧 session 对象再次派发被拒绝。提供 emitter 后第一次投递异常就记录 `delivery_failures=1`、固定 `control_event_delivery_failed`，取消并撤销权限，状态接口可见；不重复尝试故障 emitter，不记录原始异常文本。没有配置 emitter 的内部调用保留原行为。

## 物理坐标与原生输入

窗口快照、截图和 SendInput 在可恢复的线程级 per-monitor-v2 DPI 上下文工作；不改变整个进程 DPI。客户区两端经 ClientToScreen 换成物理屏幕坐标，截图前后复核窗口身份/位置/DPI，变化则丢弃帧。归一化点映射到冻结客户区，再映射到整个虚拟桌面的绝对坐标，支持负坐标，无额外 DPI 倍乘。

移动使用绝对 MOVE/VIRTUALDESK；一次点击将移动、按下、释放组合发送，重复点击逐次检查取消与窗口。滚轮先定位请求坐标，缺省为客户区中心。短按成对发送，长按允许中途取消；方向/导航键使用 extended 标志。每动作检查前台、身份、边界、DPI、kill switch 和用户已按住的系统修饰键；不与用户正在按住的目标键/鼠标按钮争抢。

SendInput 返回的插入数必须完整；部分插入明确失败，随后尝试释放所有可能已按下的键/按钮。一项释放失败仍尝试其他项，保留失败项以便后续重试；未成功释放前不得派发新动作。进程输入锁在错误路径也归还。成功插入事件不代表 UI 效果成功，原有截图回验继续生效。整个 burst 可取消，不是原子 UI 事务；Windows 焦点/窗口变化与事件入队之间仍存在外部竞争，无法提供严格的 OS 事务隔离。

实现依据：[SendInput 返回值与输入队列语义](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput)、[MOUSEINPUT 虚拟桌面绝对坐标](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-mouseinput)、[线程 DPI 上下文与恢复](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setthreaddpiawarenesscontext)。API 在旧 Windows 不可用或无法建立 DPI 上下文时明确拒绝。

## 验收矩阵

| 组合 | 自动仿真 | 受控实机 |
| --- | --- | --- |
| 100%，主屏、客户区中心及边缘 | 通过 | 通过：单屏 2560×1440，96 DPI；实机落点 10%/50%/90%，误差至多 1 像素 |
| 125%/150%/200% | 通过：API 虚拟化与物理坐标，位置及边缘矩阵 | 待验证，当前显示环境不具备 |
| 左上负坐标、副屏正坐标、跨虚拟桌面 | 通过 | 待验证，当前只有一台显示器 |
| 已冻结窗口移动、DPI 变化、失焦 | 全部拒绝、无输入 | 窗口移动拒绝通过；跨屏 DPI/外部应用焦点变化未实测 |
| 五种动作、长按取消、按键释放 | 通过 | 本进程白色测试窗口收到点击/滚轮/键按下及释放，取消 C 后无残留按下 |
| 部分插入、释放失败、trace 异常 | 故障注入通过 | 无强行制造 OS/UIPI 故障；不宣称全屏独占或远程桌面兼容 |

常规测试不操作键鼠。显式执行 `.venv/Scripts/python.exe -m unittest tests.test_native_input_integration -v` 且设置 `ECHO_NATIVE_INPUT_TEST=1` 才运行实机验收。用例创建自己的窗口，核对 PID/标题与前台，结束销毁；仅在测试窗仍持有焦点时恢复原焦点/光标。截图只存在内存，不保存桌面画面。完整记录见 OpenSpec 的 `phase-3b-verification.md`。
