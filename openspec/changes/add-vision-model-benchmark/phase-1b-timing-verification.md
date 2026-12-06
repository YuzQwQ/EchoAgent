# 阶段一 B / 2.3：同输入计时与切换 — 2026-10-21

状态（2026-10-21 r2 更新）：2.3 的受控完整序列已完成，根 tasks.md 已勾选，总体 9/22。Qwen/KV BF16 与 UI-TARS NF4 均取得同输入首次/热请求和显存结果；UI BF16 复现原生崩溃，保留失败与未运行分母。完成测量不表示所有候选准入成功。前两节保留早先在 HTTP 续传期间的初测，r2 受控结果另列于文末，不覆盖旧证据。

## 方法

- `python -m vision_benchmark timing` 按重复的 `--deployment` 参数顺序创建独立 worker，一次仅驻留一个模型。切换必须先退出上一 worker，再创建/加载下一 worker；最后退出整条测量链。
- 同一部署用完全相同的中心绿色 TARGET 合成图、原生提示词和 token 预算测首次及热请求，验证输入哈希一致。Qwen 和 KV 保留各自原生协议，跨模型提示词/输出长度不同，不作为同预算模型排名。
- 记录进程/CUDA 上下文冷启动；OS/磁盘缓存未清空。到 ready 的时间包含进程启动、源文件校验、框架导入和模型加载；切换还包含旧进程退出。另记到首次 trial 返回的时间。
- trial 时间含 IPC、预处理、生成、解析，排除 HTTP 和桌面执行。端到端产品时延需在后续授权桌面任务中另测。
- 全部使用固定 source revision、Torch 2.9.1+cu128、Transformers 4.57.6、BF16/SDPA、seed 0、greedy、无 offload。新报告保存配置、输入、运行代码和原生协议哈希。失败/未运行样本保留在计划分母；超时不再向该 worker 发请求。
- Torch 分配器峰值和 100 ms nvidia-smi 全设备采样分开记录。全设备采样包含其他桌面应用，只是观测到的峰值；没有采样时为 unavailable，不能记 0。少量样本不报告正式 P95。
- 输出逐步原子写入；取消和清理失败分别标记 interrupted / cleanup_failed，不能把未完成测量误写为成功。只关闭本次创建的 worker 和采样器。

## Qwen 同输入初测

证据：`output/vision-benchmark/qwen-timing-20261021.json` 及对应 `-gpu-samples.json`。使用中心 TARGET 图片，358 输入 / 30 输出 token，每次完全一致：

| 项目 | 实测 |
| --- | --- |
| 启动到 ready | 39.169 s |
| 首次推理 | 16,154.005 ms |
| 热请求 1 / 2 / 3 | 15,439.715 / 15,079.125 / 14,888.619 ms |
| 热请求中位 | 15,079.125 ms（3 个有效样本） |
| 定位命中 | 4/4，0 失败 |
| Torch 峰值分配 | 8611.58 MiB |
| 全设备观测峰值 | 12066 MiB，1009 个样本 |
| 最后 worker 退出 | 0.845 s |

该输入已支持同输入首次/热推理比较，避免用此前首次“描述图形”与后续“定位按钮”的不同任务计算加速比。这里的样本数不足正式 P95；中位约 15.08 秒，尚未达到 5 秒候选目标。

## Qwen → KV → Qwen 切换烟测

证据：`output/vision-benchmark/switch-smoke-20261021.json` 及对应 `-gpu-samples.json`。每个加载周期 1 次首次 + 1 次热请求，共 6 次，全部定位命中，0 失败，0 原生输入派发。

| 顺序 | 到 ready（含必要切换） | 首次请求 | 唯一热请求 |
| --- | --- | --- | --- |
| Qwen 初次加载 | 15.351 s | 15,208.698 ms | 14,887.925 ms |
| Qwen 退出 → KV 就绪 | 16.094 s | 15,518.511 ms | 15,314.112 ms |
| KV 退出 → Qwen 就绪 | 16.039 s | 15,487.162 ms | 14,709.631 ms |

全设备观测峰值 12139 MiB，共 1385 个采样点，包含其他桌面应用。该运行验证了进程清理、重复加载、相同输入与序列控制，未验证双模型常驻，也不把单个热样本当成稳定分位数。

## 后续收尾

- [x] UI-TARS 完整源校验及 BF16 实际部署结果；失败保留类型/显存证据。
- [x] NF4 先通过固定 bitsandbytes 的 CUDA 内核测试，确认实际四位模块及参数，单列部署/时延/显存结果，没有覆盖 BF16 失败。
- [x] 下载结束后运行完整序列，每个成功加载周期各 1 次首次 + 3 次热请求，失败组保留计划分母，补齐 16GB 预算和失败/N/A 说明。

默认测试环境不安装或导入 Torch。量化可选依赖、模型权重和运行缓存全部放在用户指定的 D:/develop/model，代码与本地报告留在项目中。

## r2 报告完整性回归

准备完整序列时发现，旧实现仅在图片循环正常返回后计算 warm 分母；加载失败提前 continue，导致该轮只有空 trials 和加载错误，缺少显式计划分母。新增回归先复现 KeyError，再把每轮汇总移到 finally：加载/控制失败和取消均保留计划总数、没有结果的请求数、warm 失败或未运行数及观测时长，成功耗时样本仍为 null/空而非 0。`run_observed_seconds` 是该轮从上一 worker 退出开始到本轮 finally 汇总的墙钟时间，不是失败模型的 ready 时间，也不包含最后一个仍存活 worker 的最终退出。

取消中的请求单独记 interrupted，已完成 trial 保留，后续未运行样本留在分母；加载中取消也记 interrupted，不能误记模型加载失败。普通加载失败不会制造图片 trial；真实 OOM 仍只能来自实际 CUDA 异常。相关测试先红后绿，包含 timeout、加载失败、身份不符、加载/推理中取消、清理失败和缺失显存采样；此分母修正完成时为 75 项通过。本次修正不会改写旧测量文件；后续新序列记录新的 timing.py 代码哈希。

UI BF16 首次发生原生进程访问冲突，旧 EOF 路径只会记通用 ValueError。新增回归先重现退出码丢失，再引入 WorkerExitedError：加载和图片请求两条路径都保留 returncode 与 32 位十六进制表示，不暴露异常正文，也不将本地访问冲突推断为 CUDA OOM。补充两项回归后完整 benchmark 单元测试 **77 项通过**。此后的受控序列使用新实现和独立新文件，不回填旧报告。

## r2 下载结束后的完整序列

所有权重下载进程先正常退出；之后一次仅存在一个自有模型 worker。没有终止其他桌面应用，也没有固定其他应用的 GPU 占用；全设备采样包含它们的变化。各成功周期为同一中心图片、同一原生提示词、1 次首次 + 3 次热请求；每周期内 input_sha256 完全相同。Qwen/KV/NF4 输出分别为 30/35/65 token，原生协议与量化不同，以下是实际部署测量，不是控制提示词与精度的能力消融排名。

| 顺序/部署 | 到 ready（含必要切换） | 首次请求 | 热请求中位（3 次） | 结果 |
| --- | ---: | ---: | ---: | --- |
| Qwen BF16 初次 | 15.277 s | 15131.324 ms | 14597.678 ms | 4/4 命中 |
| Qwen → KV BF16 | 15.839 s | 15466.052 ms | 15458.252 ms | 4/4 命中 |
| KV → UI BF16 | N/A | N/A | N/A | 40.083 s 后进程原生退出，4 个计划请求无结果 |
| UI BF16 失败清理后 → UI NF4 | 56.781 s | 3367.200 ms | 2510.186 ms | 4/4 命中 |
| UI NF4 → Qwen BF16 | 15.838 s | 15382.729 ms | 14731.724 ms | 4/4 命中 |

UI BF16 的实际 returncode 为 **3221225477 / 0xC0000005**，与首次系统事件相符。没有 ready、没有有效图片请求，也没有 Python CUDA OOM evidence；其热请求计划数 3、尝试数 0、失败或未运行数 3，成功时延为 null。不能以此推断硬件完全无法运行其他 BF16 后端；当前固定推理栈下该组未准入。未修改原 checkpoint、依赖或配置掩盖失败。

整个报告 `status=failed`、CLI exit=1 **是预期的真实实验结果**：5 个加载周期共计划 20 个图片请求，4 个成功周期的 16 个请求全部命中，原始 BF16 失败组 4 个未运行。不能把失败组删去后把整个序列改为成功，也不能将 16 个成功样本当成 20/20。

### 显存与预算

| 部署周期 | Torch 加载峰值分配 | Torch 图片峰值分配 | 全设备观测峰值 | 采样数 |
| --- | ---: | ---: | ---: | ---: |
| Qwen 初次 | 8464.48 MiB | 8611.58 MiB | 10745 MiB | 737 |
| KV | 8464.48 MiB | 8775.70 MiB | 10904 MiB | 770 |
| UI BF16 失败 | unavailable | N/A | 15626 MiB | 398 |
| UI NF4 | 7592.18 MiB | 5924.99 MiB | 10117 MiB | 672 |
| Qwen 返回 | 8464.48 MiB | 8611.58 MiB | 10682 MiB | 750 |

设备总显存约 **16303 MiB**；全序列 3333 个 100 ms 名义间隔采样，观测峰值 **15626 MiB**，来自失败的 UI BF16 加载，不代表 BF16 运行成功或 CUDA OOM。采样存在间隙，不保证连续峰值；硬崩溃没有返回 Torch 分配器数据，明确记 unavailable，不填 0。Qwen、KV 和 NF4 三种成功部署在此次单模型测试中均低于设备总量；未验证双模型常驻、驱动共享显存策略或后续大图/长上下文预算。

NF4 的成功热请求约 2.51 秒，是值得进入下一步专用窗口验证的候选；Qwen/KV 的热请求约 14.6/15.5 秒，高于 5 秒候选目标。每组仅 3 个热样本，正式 P95 均保持 null，真实桌面、冻结静态集和架构结论仍未验收。

证据：`output/vision-benchmark/serial-controlled-20261021-r2.json`、`serial-controlled-20261021-r2-gpu-samples.json` 和各 `-N-worker.stderr.log`，包含源码/输入/配置/协议哈希及量化实测证据。最终 worker 退出 **0.654 s**；本轮自有 worker、采样器均已结束，8397 无监听。复跑命令如下，须改用新输出名：

```powershell
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark timing `
  --deployment vision_benchmark/deployment.qwen.example.json `
  --deployment vision_benchmark/deployment.kv.example.json `
  --deployment vision_benchmark/deployment.uitars.example.json `
  --deployment vision_benchmark/deployment.uitars-nf4.example.json `
  --deployment vision_benchmark/deployment.qwen.example.json `
  --warm-repeats 3 --output output/vision-benchmark/serial-controlled-NEW.json
```
