# 阶段二：持续观察回放工具验收

日期：2026-10-23。对应 3.3 的调度和指标工具，真实模型与持续观察录制验收仍在 3.4。2.4 跨屏/混合 DPI/负物理原点缺口、3.1 真实独立静态样本 0/65 保留。本轮没有安装依赖、下载或加载模型、采集桌面、读取业务 `.env` 或派发原生输入。

**3.3 已完成，总体 11/22**。新增32项流/调度/评分测试与3项CLI测试，完整 **147项基准回归通过**。两个最终报告重新运行可逐字段精确复现，包括输入及代码hash。结果日志：`output/vision-benchmark/replay-regression-20261023.log`。

## 实现范围

`vision_benchmark/replay.py` 提供严格时间轴、图片与元数据哈希校验、注入 observer、逻辑时钟调度和事后评分；`__main__.py` 提供 `replay-fixtures`、`replay-check`、`replay`。使用方法、协议和指标详见 `docs/vision-observation-replay.md`。

完整流检查首帧0、固定 cadence 的全部时间槽、统一尺寸和相对 PNG 引用，静态帧可复用文件而不删除时间槽。候选录制流需10–15分钟和具名来源/隐私/完整性声明，synthetic 来源不能当作候选录制验收；声明本身仍需人工复核。

两种策略使用同一 stream/script/config；真值只在回放完成后评分。周期按 tick 取已到达的最新帧，事件按当前像素变化和已授权信号触发。单活动请求 + 单 pending、latest-wins；同刻完成后先摄入新帧再派发；排队帧过期、完成结果过旧分开计数。流结束不延长统计时间，尾部未完成请求计 cutoff。

告警按类型、可见证据时间和模态做确定性一对一匹配，多个候选按 deadline/start/id 排序。迟到、重复和错误模态提议不算正确；未匹配已发出告警/完整流小时数为误报率。延迟从事件起点到告警完成；漏检不补零。纯视觉无法观察的 window-only 真值单列 N/A，视觉+窗口组才纳入分母。

注入脚本通过 `stream_sha256` 绑定，按 frame ID 提供答案，不从真值生成回答。窗口分支只能基于本次已传入的授权信号，未满足分支条件另计数；未来真实模型不应借此静默过滤无证据提议。所有延迟均为逻辑时钟注入值，实际模型调用固定0，报告固定 preparation_only。

## 实际 CLI 验证

最终产物：`output/vision-benchmark/replay-tooling-20261023-r2/`。

- `stream.json`、6个合成 PNG：720个一秒时间槽，完整12分钟；不是真实桌面录制。
- `observer.json`、`config-vision.json`、`config-window.json`：共享预置答案及两组模态配置。
- `check.json`、`report-vision.json`、`report-window.json`、`verification.json`：实际执行三个 CLI 后保存的报告与摘要，已有路径拒绝覆盖。
- 流 hash：`9598f2bc02a16be382acc4bfe4ebab10ed1c20c7e5457c9f00d087b2a996e34c`。

| 注入测试组 | 周期模拟请求 | 事件模拟请求 | 周期/事件适用事件分母 | 每组摄入帧 |
| --- | ---: | ---: | ---: | ---: |
| 纯视觉 | 133 | 15 | 4 | 720 |
| 视觉 + 已授权窗口信号 | 133 | 16 | 5 | 720 |

这些是**调度测试输入驱动的预期结果，不是任何模型成绩**。两种策略均记录 stale_result、timeout、service_error、format_failure 和 missing_response；事件策略另有流尾 cutoff。周期组丢弃1个过期待处理帧，事件组丢弃3个；每组丢弃1个过旧结果，其幻觉告警未实际发出。重复告警保留并计误报，不做静默去重。两组均有3条未匹配告警，完整12分钟归一化为15条/小时，不能当成真实误报率。

`actual_model_calls=0`、`native_input_dispatches=0`、`screenshots_captured=0`、`model_quality_evaluated=false`、`formal_run_allowed=false`。最初无r2目录保留早期工具演示，不覆盖。

## 检查命令

```powershell
$env:PYTHONPYCACHEPREFIX="$PWD/output/pycache"
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark_replay*.py' -q
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -q
$env:OPENSPEC_TELEMETRY='0'
output/vision-benchmark/tools/node_modules/.bin/openspec.cmd validate add-vision-model-benchmark --strict
git -c core.safecrlf=false diff --check
```

独立审查复现并修正一个时序问题：显式 timeout/missing_response 与短 latency 组合曾立即释放请求，导致背压和调用量偏差；现按 request_timeout_ms 持有请求。对应3000 ms流、1000 ms周期、5000 ms deadline的回归，从错误的3次立即完成改为1次调用并在流尾 cutoff。零服务时长仅对真正已返回回复立即完成。

新鲜子进程的 CLI 测试禁止导入业务config/dotenv/core、Torch/Transformers、Win32 GUI，并禁止socket连接；完整 replay 仍可运行。没有修改 Echo 业务观察器或授权链。本轮不需要再次触发真实点击或 GPU 推理。

测试还覆盖：缺槽/错序/重复帧、末尾不完整采样区间、图片/manifest独立篡改、目录越界/尺寸变化、候选时长与人工复核、脚本错流/未知frame、失败答案夹带告警拒绝；无未来帧、同刻完成/新帧、latest-wins、冷却、旧帧/旧结果、零延迟、服务/格式失败、截止截断、排队/服务时间分离；授权信号类别/时效/不重复消费、窗口专属事件N/A、一对一匹配/半开可见窗/deadline等号、重复/迟到/无匹配告警、完整小时分母和空事件集。更改事件真值不改变任何调度调用/队列轨迹，避免oracle泄漏。

## 后续验收

3.4 仍需独立真实静态集和完整真实录制流、模型回复/告警协议、权重/版本证明及实际时钟测量，并遵守未完成的准入条件。合成流、脚本输出、逻辑 P95 或调用减少量均不能替代这些证据。
