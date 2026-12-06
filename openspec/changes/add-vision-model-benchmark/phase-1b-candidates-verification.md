# 阶段一 B / 2.2：KV-Ground 与 UI-TARS — 2026-10-19

状态（2026-10-21 r2 更新）：2.2、2.3 已完成，总体 **9/22**。KV BF16 和 UI-TARS 独立 NF4 变体均完成源校验、离线加载与 9/9 合成定位；UI BF16 在两次加载中发生原生进程崩溃，单独保留失败，未冒充 CUDA OOM 或 BF16 成功。完整同输入/显存测量见 [2.3 记录](phase-1b-timing-verification.md)。下列 processor 预检结果与真实模型结果分开记录。

## 固定身份与协议

| 项目 | KV-Ground | UI-TARS |
| --- | --- | --- |
| checkpoint | vocaela/KV-Ground-4B-BaseQw3vl | ByteDance-Seed/UI-TARS-1.5-7B |
| revision | 94664747018792962d0922577e08f203a19add97 | 683d002dd99d8f95104d31e70391a39348857f4e |
| 权重目录 | D:/develop/model/KV-Ground-4B-BaseQw3vl | D:/develop/model/UI-TARS-1.5-7B |
| 配置 | vision_benchmark/deployment.kv.example.json | vision_benchmark/deployment.uitars.example.json |
| 提示词官方提交 | 04cf5309cadb311882edf52d2c7a1fa75611583f | 582f3a7ea5d285ee8ed9e2e84048d1ab01453c49 |
| 消息结构 | system → user(image, instruction) | user(官方任务模板) → user(image) |
| 输出 | 单个 computer_use / left_click tool-call | Thought / 单个 click(start_box=...) 建议 |
| 坐标 | 相对 1000；round(size*x/1000) | 实际 processor 图像绝对像素；floor(x/processed_width*original_width) |
| 最大输出 | 128 token | 512 token，包含 Thought |

两组均为独立 Torch 2.9.1+cu128 / Transformers 4.57.6、BF16、SDPA、greedy、seed 0、batch 1、4096 上下文，无量化、无 CPU offload，图像像素预算 65536–1048576。输出预算和协议不同，本轮不做模型排名。GUI-Owl 和 KV zoom-in 未启用。

来源：[KV 官方 utils.py](https://github.com/vocaela/kv-ground/blob/04cf5309cadb311882edf52d2c7a1fa75611583f/utils.py)、[UI-TARS 1.5 官方单图请求](https://github.com/bytedance/UI-TARS/blob/582f3a7ea5d285ee8ed9e2e84048d1ab01453c49/data/test_messages_single_image.json)、[UI-TARS 坐标教程](https://github.com/bytedance/UI-TARS/blob/582f3a7ea5d285ee8ed9e2e84048d1ab01453c49/README_coordinates.md)。固定提示词和许可证保留在 vision_benchmark/prompts/。

运行时保存提示词、官方提交、adapter/message-builder 代码哈希和组合协议哈希，admit 在发图前核对服务端加载证据。KV 的 round 与 Qwen 的 floor 分开实现；UI 不使用 grid1000，不猜预处理尺寸，不夹紧越界点。仅解析单个点击建议；多动作、非点击、重复 JSON 字段、非法数值和可执行表达式均拒绝，不调用 eval，不派发原生输入。

## 真实输入预检

单独下载固定 revision 的安全 metadata/tokenizer 文件，逐一核对官方 LFS SHA256 或 Git blob SHA1；未加载模型权重，未使用 CUDA 推理。使用同一张内置 640×480 合成 TARGET 图片：

| 模型 | Processor | input tokens | image_grid_thw | 实际预处理尺寸 |
| --- | --- | --- | --- | --- |
| KV | Qwen3VLProcessor | 650 | [1,30,40]，patch 16 | 640×480 |
| UI-TARS | Qwen2_5_VLProcessor | 684 | [1,34,46]，patch 14 | 644×476 |

UI 官方示例第一条 user content 是字符串。Transformers 4.57.6 在扫描各条消息的视觉内容时会对字符串迭代并报 TypeError。适配器将它包装成单个 text 内容项，保持两条 user 消息的顺序。真实集成测试验证其渲染文本与固定官方 chat_template 下的原字符串表示完全一致，然后完成带图片的 tokenize；不是替换成另一套强制 JSON 提示词。

本地证据（忽略目录）：`output/vision-benchmark/{kv,uitars}-processor-preflight.json`、`processor-preflight-r2.log`、`processor-integration.log`。

## 下载与运行控制

- 只在显式 download 命令中联网；serve 继续先校验 manifest/所有源文件，再离线加载，不读取业务 .env。
- 增加可选 Hugging Face Xet 传输，版本 huggingface-hub 0.36.2 / hf-xet 1.7.0，只安装在 D:/develop/model/echo-vision/runtime，缓存也在指定根目录；token=False，禁用隐式 token 和 telemetry，仍执行源哈希校验。
- 本次先尝试 Xet。UI Xet 吞吐长时间停滞，诊断记录连接自适应并发降到 1；KV 在较慢进展后也近乎停滞，两者均已回退 HTTP 8 MiB 分块。复用旧 HTTP 128 MiB 分块中已有的前缀，旧分块和 Xet incomplete 文件均保留；不能把可能含随机写入空洞的 Xet incomplete 直接当连续前缀复用。下载传输问题不记为模型部署失败或 OOM。
- scripts/run-vision-admission.ps1 逐个启动模型，检查端口空闲、拒绝覆盖旧报告，保存加载/图片请求记录，finally 只关闭本脚本创建的完整进程树。一次只占用一个模型的 GPU 环境。
- 加载失败保存 typed native_model_load_failure；仅真实 torch.cuda.OutOfMemoryError 才标记 cuda_out_of_memory。图片请求 OOM、服务错误、格式错误、timeout、miss 和 abstain 分开计数，不因失败删除样本。首个请求排除出 warm 成功延迟，warm 同时列 trial/failure 数。
- KV/UI 本轮不运行通用描述探测，记为 N/A；图片请求返回与定位命中分别记录。全部输入是内置合成图，native_input_dispatches 始终为 0。

下载和顺序验收已启动，详细日志位于 `output/vision-benchmark/`。只有各模型完整下载、源哈希校验以及实际加载/图片请求（或明确加载失败）报告齐备后，才能勾选 2.2。

## 验证命令与结果

```powershell
$env:PYTHONPYCACHEPREFIX="$PWD/output/pycache"
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -q
# 56 tests passed

$env:ECHO_VISION_PROCESSOR_TEST='1'
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_processor_integration.py' -v
# 1 real offline processor integration test passed (2 model subtests)
```

普通测试环境默认跳过 processor 集成测试，不强制安装推理栈；显式集成测试不联网补文件。另已通过两份 PowerShell 脚本 AST 语法检查、pip check、OpenSpec strict validate 和 git diff --check。依赖 freeze 保存为 `output/vision-benchmark/inference-runtime-stage-2-2.freeze.txt`。

## 2.2 验收清单

- [x] KV 全部权重源校验、离线加载和三位置真实图片请求。
- [x] UI-TARS 全部权重源校验；BF16 真实加载失败与独立 NF4 加载/图片请求分别记录。
- [x] 汇总真实报告后完成 2.2；随后进入 2.3 的同输入冷热/切换与 16GB 预算实测。

本记录包含下列 KV 合成调试结果，没有正式 L1/L2 结果、P95 排名或真机点击验收结论。

## 2026-10-21 续作与 KV 真实验收

复核发现上次后台下载/等待进程均已结束，两个模型都没有完整下载报告或 GPU 验收报告。无法据此前“后台继续”声明判定完成。本轮保留原分块续传，先完成 KV，再继续 UI；当前报告/进程状态才是实际进度依据。

KV 下载报告：12 个源文件合计 8,887,284,064 字节；两份 safetensors 合计 8,875,719,328 字节。所有源哈希匹配，manifest SHA256 为 `2309710f61376c1fc6e924c0095c6d631bf3059cbf141dd144c2208cfab97f20`。启动时再次校验本地文件，离线加载、BF16/SDPA、无量化/无 offload；沿用上表的固定配置和原生协议。

实际结果：

- 3 个位置 × 3 次，共 **9/9 有效区域命中**，0 失败、0 超时、0 原生输入派发。
- 原生响应为单个 `<tool_call>` 的 `computer_use/left_click`；例如中心 `[499,499]` 按官方 round 协议还原为原图 `[319,240]`。三个位置均为 650 输入 / 35 输出 token。
- 排除首次请求后的 8 个成功请求，中位 **15,699.772 ms**，最大 **18,168.735 ms**。三个位置混合，不用于同输入冷热加速比或正式 P95。
- 本地权重 hash 校验/导入/加载合计 **20.363 s**；其中模型加载 **7.665 s**。
- Torch 峰值分配 **8775.70 MiB**，峰值保留 **8830.00 MiB**；不把分配器峰值当成全系统连续峰值。
- 验收脚本正常退出，端口 8397 已释放，整个自有进程树已停止。停止后 nvidia-smi 显存回到约 3043 MiB（其他桌面应用占用仍存在）。

结果只说明这一部署的图片请求/定位协议在内置调试图上工作。约 15.70 秒的热请求明显高于 5 秒候选目标，尚未通过该性能目标；不能据此与使用不同提示词/token 预算的模型排名。

证据在忽略目录：`kv-download.json`、`kv-20261021-load.json`、`kv-20261021-admission.json`、`kv-admission-20261021-orchestration.log`。复跑使用 `scripts/run-vision-admission.ps1 -Deployment vision_benchmark/deployment.kv.example.json -ReportPrefix <新名字> -Repeats 3`，不得覆盖既有证据。

## 2026-10-21 下载恢复与环境复核（r2）

上一轮 UI 下载在约 20.4 GiB 中断，尚无完整 manifest，不能加载。旧进程栈显示共享连接池等待；Range 请求现各自拥有并关闭 HTTP client，已有 8 MiB 分块保持复用。此前重试还出现 ConnectError，不能仅凭连接池修改就宣告网络故障已解决。

本轮两次小范围诊断均发现：沿用系统代理设置可以获得正确的 HTTP 206 / Content-Range 和完整 1 MiB；`trust_env=False` 则连接超时。没有读取或记录代理凭据，也没有更改系统代理。诊断证据是 `output/vision-benchmark/network-diagnostic-20261021-r2.jsonl`，只保存结果、公开 CDN 主机名和异常类型链，不保存请求 URL、响应正文或代理配置值。按既有配置续传后已有持续进展；期间的连接失败与重试继续保留在 `uitars-resume-20261021-r2.log`，完整性仍以最终源哈希为准。

本轮重新执行的检查：73 项 benchmark 单元测试通过；1 项真实离线 processor 集成测试通过（KV/UI 两组）；1 项固定 bitsandbytes 0.50.2 的真实 NF4 CUDA 内核测试通过；独立环境 `pip check` 通过，验收脚本 PowerShell AST 无错误。后两项不等于 UI 整模型已部署或通过准入。日志分别为 `processor-integration-20261021-r2.log`、`nf4-kernel-20261021-r2.log`。OpenSpec 1.6.0 临时工具放在忽略的 `output/vision-benchmark/tools`，strict validate 通过，没有加入业务依赖。

续传最终正常退出，17 个源文件合计 **33,184,686,686 字节**，7 份 safetensors 合计 **33,168,747,240 字节**，每个文件均通过原来的 LFS SHA256 / Git blob 校验。UI manifest SHA256 为 `4438b1bf71cd15f332b70c48877887b53248559cc72b60b4c3646e63a2c2e93a`；下载报告为 `output/vision-benchmark/uitars-download.json`。原固定 checkpoint/revision 不变，全部权重仍在 `D:/develop/model/UI-TARS-1.5-7B`，NF4 变体复用这些源权重。该结果仅确认下载完整；GPU 加载和图片请求分别验收。

## UI-TARS BF16 首次加载失败

`uitars-20261021-r2` 在读取第一份权重时退出，未返回 ready，也未生成 Python 层的加载 evidence。Windows Application 事件 1000/1001 在同一时间记录 `python.exe` / `torch_cpu.dll` / **0xC0000005**。这是实际原生访问冲突，根因尚未确定；不能因接近显存容量就将其标成 CUDA OOM，也不能判为模型定位失败。没有图片 trial，没有 BF16 模型成绩。

证据：`uitars-admission-20261021-r2-orchestration.log`、`uitars-20261021-r2-server.stderr.log`、经过字段筛选的 `uitars-bf16-native-events-20261021-r2.json`。保留原部署配置和固定推理版本，未以升级依赖或修改精度覆盖该失败。计时工具现能保存受控子进程的实际退出码；新的完整序列会另存重试结果。

## UI-TARS 独立 NF4 变体真实验收

使用 `deployment.uitars-nf4.example.json`，同一份已校验源权重；served_model 为 `ui-tars-1.5-7b-nf4`。实际检查所有模型参数位于 cuda:0，**358 个 Linear4bit**，uint8 存储、NF4、double quant、BF16 compute 全部符合声明，无 CPU offload。不是仅依据配置文件宣告量化成功。

- 3 个位置 × 3 次，**9/9 有效区域命中，0 失败、0 超时、0 原生输入派发**。
- 每次 684 输入 / 65 输出 token；实际 processor 为 644×476。中心输出 `click(start_box='(322,238)')`，按官方比例/floor 还原为原图 `[320,240]`；左上 `[139,103]` → `[138,103]`，右下 `[510,381]` → `[506,384]`，均落入各自有效区域。
- 首次请求 **3416.533 ms**；其余 8 个成功请求混合三个位置，中位 **2558.5005 ms**，最大 **2854.910 ms**。不能用混合位置样本计算同输入冷热加速比，亦不代表正式 P95 或真实桌面质量。
- 源校验/导入/加载合计 **57.317 s**；其中加载 **30.611 s**，源文件校验 **20.055 s**。
- 加载峰值分配 **7592.18 MiB（约 7.41 GiB）**、保留 **8050 MiB**；图片请求峰值分配 **5924.99 MiB**、保留 **8110 MiB**。分配器峰值不等于全设备连续峰值，2.3 另存设备采样。
- 验收脚本正常退出并清理自己的服务进程树。证据为 `uitars-nf4-20261021-r2-load.json`、`uitars-nf4-20261021-r2-admission.json` 及 `uitars-nf4-admission-20261021-r2-orchestration.log`。

BF16 与 NF4 不混算；NF4 目前只是在这一固定部署/合成图上显示可运行的候选结果。补充原生退出、加载/推理中取消和计划分母回归后，benchmark 单元测试为 **77 项通过**，日志 `unit-tests-20261021-r2.log`；真实 processor 和 NF4 CUDA 内核测试仍各 1 项通过。当前依赖清单在 `runtime-packages-20261021-r2.json`。
