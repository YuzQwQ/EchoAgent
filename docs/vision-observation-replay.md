# 持续观察流与离线回放

对应 OpenSpec `add-vision-model-benchmark` 的 3.3。工具用逻辑毫秒时钟和**预先提供的注入响应**，验证观察调度、背压与评分。它不会等待真实 12 分钟，也不加载模型、采集桌面、读取 `.env`、调用 UIA 或派发输入。所有报告为 `preparation_only`，实际模型调用数为 0；不能用模拟调用减少率或逻辑延迟宣传真实模型效果。

## 运行

在项目根目录使用项目 Python 运行。每次输出使用新路径，保留已有证据。

```powershell
# 创建12分钟、1Hz、720个完整时间槽的合成工具测试流及注入脚本。
.venv/Scripts/python.exe -m vision_benchmark replay-fixtures --output output/vision-benchmark/replay-demo

.venv/Scripts/python.exe -m vision_benchmark replay-check `
  --stream output/vision-benchmark/replay-demo `
  --output output/vision-benchmark/replay-demo/check.json

# 纯视觉：同一流、同一注入脚本分别运行 periodic 与 event。
.venv/Scripts/python.exe -m vision_benchmark replay `
  --stream output/vision-benchmark/replay-demo `
  --observer-script output/vision-benchmark/replay-demo/observer.json `
  --config output/vision-benchmark/replay-demo/config-vision.json `
  --output output/vision-benchmark/replay-demo/report-vision.json

# 视觉+已授权窗口信号对照，仍不读取真实窗口。
.venv/Scripts/python.exe -m vision_benchmark replay `
  --stream output/vision-benchmark/replay-demo `
  --observer-script output/vision-benchmark/replay-demo/observer.json `
  --config output/vision-benchmark/replay-demo/config-window.json `
  --output output/vision-benchmark/replay-demo/report-window.json
```

示例包含短暂提示、快速变化、窗口专属事件、未授权信号、重复告警、过旧结果、超时、服务/格式失败、无响应和尾部未完成请求。示例答案是显式人工注入，并非任何 VLM 输出。

## 完整流契约

目录包含 `stream.json` 和显式引用的 PNG。帧字段为 `id`、`t_ms`、`image`；流声明 `duration_ms` 与 `capture_interval_ms`，要求第 i 帧恰为 `i * capture_interval_ms`，从 0 开始，直到所有 `< duration_ms` 的时间槽均存在。帧数必须等于 `ceil(duration/capture_interval)`。两组策略都摄入所有时间槽，不允许只交关键帧。静态时间槽可重复引用同一个 PNG，不能省去时间戳。

`assets` 将每个相对 PNG 路径绑定到 `file_sha256`、`pixel_sha256`、`size`，沿用静态集的 RGB 像素哈希定义。所有图片尺寸一致；引用必须完整，路径不能越界。读取时重新验证所有 PNG。元数据、帧、信号、真值和人工复核一并绑定 `stream_sha256`（对不含该字段的完整对象调用 `canonical_hash`）。哈希只证明内容一致，不证明真实采集或人工判断正确。

两种流类别：

- `observation_tooling_stream`：合成/短流等工具测试，不作真实模型质量评估。
- `observation_candidate_stream`：必须是 600000–900000 ms 的录制流，具有具名 `review`、`origin=recorded_test_window` 或 `recorded_opt_in_application`、布尔 `privacy_checked=true` 与 `capture_complete=true`、说明；不能将 synthetic 来源改名为正式记录。它仍需后续实际人工检查和准入，不会因 replay-check 成功自动获准正式跑分。

结构检查保证**相对于声明 cadence 的时间槽完整**，无法检测谎报 cadence、合成冒充真实或采集器根本未捕获的画面；正式采集证据须在 3.4 单独交付。当前没有真实 10–15 分钟流，只有工具夹具。

信号字段为 `id/t_ms/kind/authorized`，kind 为 window_changed / uia_changed；未授权信号只计数，不触发或传给 observer。这是对已录制授权证据的声明，不是新授予任何系统权限。纯视觉组不使用窗口信号；vision_window 组只传递截至请求开始已到达、未在前次请求消费、且未超过 `max_signal_age_ms` 的授权信号。

## 事件真值与注入 observer

真值事件为 `id/event_type/start_ms/end_ms/deadline_ms/modality`。要求 `start < end <= deadline <= duration`；可见时间为半开区间 `[start,end)`。modality=vision / window / both；both 表示**任选一种模态可见**，不表示必须联合两者。纯视觉组将 window-only 事件记 N/A，vision_window 组对所有事件保留分母。

`observer.json` 的 kind 为 `scripted_observer_test_double`，绑定 stream hash，包含 `default` 与按 frame ID 覆盖的 `by_frame`。回复为：

```json
{
  "latency_ms": 800,
  "status": "ok",
  "alerts": [{"event_type": "toast", "modality": "vision"}]
}
```

状态支持 ok / timeout / service_error / format_failure / missing_response。失败回复不能含告警。显式 timeout 或 missing_response 占满 `request_timeout_ms`，其 latency_ms 不会提前释放请求；其他回复晚于 deadline 也记 timeout。没有按某个 frame 覆盖时使用 default，不能在运行过程中从真值派生答案。

窗口条件告警例如 `{"event_type":"window","modality":"window","required_signal":"window_changed"}`。测试 observer 只在本次实际输入含相应授权信号时生成该告警，否则增加 `script_alert_conditions_not_met`。这是一条**预先声明的脚本分支**；未来真实模型凭空提议窗口告警时不得套用此分支静默删除误报。视觉告警的证据时间由输入 frame.t_ms 产生；窗口告警由本次相应信号的最新 t_ms 产生；脚本不能自报未来证据时间或真值 ID。

## 调度口径

配置字段与默认值：

| 字段 | 默认毫秒 | 用途 |
| --- | ---: | --- |
| periodic_interval_ms | 5000 | 周期 tick，从0开始，每次使用已到达的最近帧 |
| min_trigger_interval_ms | 1000 | 事件触发最小间隔 |
| max_frame_age_ms | 2000 | 派发时 frame 的最大年龄 |
| max_result_age_ms | 5000 | 完成时 frame 的最大年龄 |
| max_signal_age_ms | 5000 | 请求可见窗口信号的最大年龄 |
| request_timeout_ms | 30000 | 请求截止时间 |

`modality` 为 vision 或 vision_window。事件触发只看当前 RGB 像素哈希相对上一捕获帧的变化，以及已授权窗口信号；不读事件真值。首帧触发一次。冷却期内变化计 `cooldown_suppressed`，不会在冷却结束自动补触发；这是简单可复现基线，不是生产去抖算法，也不是“变化即语义事件”的假设。

每组最多 1 个活动请求 + 1 个 pending；新触发替换旧 pending，保留替换记录。同一时刻先完成活动请求、摄入新帧与信号、处理触发，再启动 pending，避免在新帧到达的同刻先派发旧帧。派发过期帧计 `stale_frames_dropped`；完成时结果过旧计 `stale_results_dropped`，其中告警进入 `suppressed_alerts` 而不作为已发出告警。阈值相等仍有效，严格超过才丢弃。

完整流结束时，不继续排空请求以拉长评分时间。完成时刻恰等于 duration 的请求可以返回；更晚的活动请求记 cutoff，pending 记 stream_ended，未看到的适用事件仍是漏检。零服务时长允许，仍遵循同刻事件顺序。最多100000个周期 tick，过大的配置拒绝，避免意外生成无界报告。

## 报告与解释

- `runs.periodic/event`：输入帧和信号计数、触发、替换、冷却、过期帧/结果、条件未满足、完整 calls/queue_events 和失败状态。
- `simulated_vlm_calls`：开始的注入请求，包含失败和 cutoff。`actual_model_calls` 固定0。减少率为 `(periodic-event)/periodic`，负值表示事件策略反而更多，不宣称保证节省。
- 召回按适用唯一事件，一对一匹配 event_type、合法模态、实际输入证据时间、完成截止；多个候选按 deadline/start/id 稳定排序。失败、背压和流尾导致的漏检都保留在分母。空事件集 recall=null。
- `detection_delay`：匹配事件的告警完成时刻减事件起点，包含等待观察、排队与服务；只对命中事件报告样本数和 nearest-rank P50/P95，漏检不补0。
- 未匹配已发出告警计误报，重复/迟到另列；早于事件的或错误模态的告警也不匹配。误报/小时 = 未匹配数 × 3600000 / **完整流 duration_ms**，不使用最后一次响应的时间。
- `logical_request_latency` 是派发到完成的注入时长，含已结束的成功/失败，排除 queue 和 cutoff；`logical_end_to_end_latency` 从触发入队到完成；`queue_delay` 单列。各类失败计数见 call_outcomes。这些都不是实机延迟。
- stream/script/config/code hash 固定本轮输入和实现。`model_quality_evaluated=false`、`formal_run_allowed=false`，不替代 3.4 的真实权重、环境、官方协议、实际时钟和隐私复核证据。

本轮继续保留 2.4 的跨屏/混合 DPI 缺口，以及 3.1 的真实65样本缺口。后续正式 runner 必须重新审查模型回复与告警协议；当前脚本分支和合成流不代表现有 Echo 业务观察器的表现。
