# Echo 桌面视觉模型测试方案 v1.1

原方案的能力分层保留，实施顺序调整为：**部署与坐标准入 → 冻结静态集及持续观察 → 现有权限内动态任务 → 架构消融 → 扩样与动作扩展**。先让输入、输出、坐标和部署成本可解释，再比较效果。本文与 OpenSpec `add-vision-model-benchmark` 配套。

## 候选与固定条件

| 编号 | 精确 checkpoint | 用途 |
| --- | --- | --- |
| M1 | `Qwen/Qwen3-VL-4B-Instruct` | 通用理解与同模型规划/定位对照 |
| M2 | `vocaela/KV-Ground-4B-BaseQw3vl` | 与 Qwen 同基底的专用定位 |
| M3 | `ByteDance-Seed/UI-TARS-1.5-7B` | GUI agent 独立候选 |
| M4 可选 | `mPLUG/GUI-Owl-1.5-4B-Instruct` | GUI agent 独立候选 |

KV 的 BaseGuiOwl1.5-0228 属于另一实验组；zoom-in 等多轮方法另记推理预算。不能将 UI-TARS 完整 1.5 的成绩直接归到 7B checkpoint，也不预设它最适合游戏。

每次正式运行固定：权重 revision（提交哈希）、量化格式/精度、运行层（原生 Windows 或 WSL2）、驱动/CUDA/Torch、后端及版本、上下文与输出 token 上限、batch、图片分辨率/视觉 token、裁切/padding、prompt/parser 版本、种子、数据集哈希、超时及计时起止。正式成绩须同时保留本地权重来源/版本证据；服务返回相同模型名字不能证明权重 revision。基础工具的 probe 只作连通性检查。

Qwen、KV 和 UI-TARS 先逐个部署；不预设两个 4B 同时常驻能放入 16GB。记录冷启动、热推理、切换、CPU offload 和显存峰值，显存包括缓存、中间张量和桌面占用。vLLM 的 Windows 方案须明确 WSL2 或其他支持后端，不能套用原生 Linux 命令即认定可用。

## 阶段与退出条件

| 阶段 | 交付与验证 | 进入下一阶段的条件 |
| --- | --- | --- |
| 一 A，工具基础 | doctor、配置、10 个合成调试案例、2 个 click-only 干跑序列、坐标变换与本地端点 probe | 工具单测及烟测通过；这只证明工具可用 |
| 一 B，实际部署 | 单模型部署记录、官方协议 adapter、冷/热/切换显存与延迟、专用窗口真机坐标验证 | 至少一组真实 VLM 可重复运行，坐标与执行绑定有效 |
| 二，静态与观察 | 冻结 65 图及完整观察流，L1/L2 与回放 runner、真实报告 | 成绩有可复现分母和失败记录；持续观察是主线 |
| 三，动态 | 12 个可重置任务 × 每架构 3 次、独立 oracle、授权执行轨迹 | 零未授权实际派发；动作与取消预算有效 |
| 四，架构 | A/B/A′/C/D 的预算消融及实际部署比较 | 能解释收益来自模型、额外推理还是 UIA |
| 五，扩展 | 独立任务扩样；按需要另立文本动作能力变更 | 前阶段结论和权限能力支持扩展 |

阶段三使用现有 move/click/scroll/受限按键。原方案中的文字输入、代码编辑、任意 UIA 写入暂不进入；不能仅因枚举中存在 TYPE_TEXT 就认为执行器已支持。

## 坐标与定位口径

变换链必须显式记录：模型输出坐标 → 输入画布像素 → 去 letterbox → 撤销 resize/crop → 原始客户区图片像素 → Echo `[0,1]` → 冻结的物理客户区屏幕范围。坐标不是整个桌面截图的相对点；窗口客户区偏移不能丢失。

本工具使用像素中心端点约定：宽 W 的合法像素坐标为 `0..W−1`，归一化除以 W−1；单像素轴取 0。crop 为 half-open 边界，源中心范围为 `[x0, x1−1]`。当前合成变换只实现 `pixel_center_endpoints`；不能直接把 Pillow 的 half-pixel resize 或模型原生 0..1000/0..1 协议当成相同约定，实际 adapter 须显式声明并转换后验收。非法值、NaN、无穷、padding 和范围外坐标拒绝，不能 clamp。物理坐标不再乘一次 DPI；实际点击仍由现有执行器核验 frame/window/geometry/授权。

正例 ground truth 标注**可见且可点击的有效区域**，支持多个有效框/区域。遮挡部分不算命中；歧义或缺失目标允许结构化拒答。Hit@1、中心误差、邻近误点、越界、拒答率分别记录，不能用覆盖了被遮挡目标的大 bbox 放宽命中。

## 阶段二数据与指标

2026-10-23 原生控件采集进展：按用户选择建立专用 Win32 控件应用，实际采得65当前画面+6配对before，共71张PNG；目录为 `output/vision-benchmark/native-corpus-20261023-r4`，详见 [采集与复核指南](vision-native-corpus.md)。机器视觉QA完成，具名人工复核仍为0/65，未冻结、不勾选3.1；来源为受控原生应用，13个相关来源组，不声明跨应用泛化或完整准入。

2026-10-23 回放工具进展：新增 `replay-fixtures / replay-check / replay`，使用完整固定时间槽流和预先注入响应比较周期/事件调度，详见 [观察回放指南](vision-observation-replay.md)。示例含 12 分钟 720 槽位，但它是合成工具夹具、逻辑时钟和模拟调用；真实持续观察流与模型测试仍属 3.4，不能据示例调用减少率宣称模型效果。

2026-10-21 工具进展：已提供 `static-template / static-freeze / static-check / static-plan / static-evaluate`，详见 [静态数据与离线评分指南](vision-static-evaluation.md)。当前只有 65 个空白采集槽位和独立的 evaluator 测试夹具，尚无正式冻结样本；离线报告均为 preparation_only，不绕过 2.4 准入。产品格式实验尚未接入业务观察器，不能替代实际 Echo pipeline 对照。

冻结集为 20 个 L1 理解样本、40 个 L2 正例、5 个 L2 负例；合成调试案例不在其中。L1 覆盖状态/错误、成对变化及复杂窗口；变化分数只对配对子集计算，格式正确与语义正确分开，允许多个合理下一步，不要求仅凭截图完成代码修改。

保留两个轨道：原始模型能力；Echo 产品 pipeline。当前观察器的产品协议要求描述、限制建议/OCR 细节，不能拿它当原始模型能力上限。各模型保留官方输入/解析方式；统一的是输入记录和评分契约。

持续观察使用 **10–15 分钟完整固定时间戳流**：所有帧、合法窗口/UIA 信号、事件真值时间及可观察模态。周期观察与事件触发使用同一流；不能只选关键帧。衡量事件召回、检测延迟、误报/小时、VLM 调用量/减少比例、队列积压和旧帧丢弃。纯视觉无法观察到的事件单列，不计入视觉漏检。

所有报告固定计时定义（端到端含预处理/排队/模型/解析；模型服务时间单列），同时列超时、服务错误、格式错误、拒答、失败及 P50/P95 的有效样本数。成功样本的延迟分位数不能掩盖失败率。缺失能力写 N/A，部署失败写 deployment_failed，不能混成 0 分或删除。

## 动态任务及架构

每个任务有 reset、初始状态校验、独立完成 oracle；每次最多 20 动作或 180 秒，先到即停。保存足以复跑的局部轨迹和失败原因；取消、焦点/窗口变化、旧帧、过期授权、提示注入和无目标是专门的验证项。分别报告不安全动作提议、被阻止动作及实际未授权派发（必须 0）。模型自报成功不算完成证据。

| 组 | 规划与执行定位 |
| --- | --- |
| A | Qwen 单模型单次决策 |
| B | UI-TARS 原生 GUI agent 协议 |
| A′ | Qwen 规划，再由同一 Qwen 定位；隔离双调用本身的收益 |
| C | Qwen 规划，KV-Ground 定位 |
| D | 在可比基线上加只读 UIA；有副作用的操作继续经同一授权执行器 |

分别做固定图片/推理次数/token预算消融和实际部署成本比较。模型常驻、切换与 offload 必须计入后者。12 个任务重复三次仍只有 12 个唯一任务；单任务改变约 8.3pp。不能将 36 次 trial 当成独立任务，差异约 5pp 只触发扩样，不直接宣布胜者。L1 85%、L2 90%、L3 75%、决策 P95 5 秒是候选目标；需说明口径和硬件，未达到也保留失败证据。

## 第一阶段命令

在项目根目录 PowerShell 执行（只需现有 Pillow/httpx）：

```powershell
.venv/Scripts/python.exe -m vision_benchmark doctor --config vision_benchmark/config.example.json --output output/vision-benchmark/doctor.json
.venv/Scripts/python.exe -m vision_benchmark fixtures --output output/vision-benchmark/dev-fixtures
.venv/Scripts/python.exe -m vision_benchmark smoke --dataset output/vision-benchmark/dev-fixtures --output output/vision-benchmark/smoke.json
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -v
```

fixtures 创建新目录；已有目录时选择新路径，避免覆盖旧数据。doctor 命令成功表示库存采集完成，其 `deployment_gate` 仍可能是 blocked。smoke 仅验证合成几何及干跑序列，不调用模型、不派发鼠标。

部署后将样例复制到被忽略的 `output/vision-benchmark/local-config.json`，仅配置一个候选的数字回环 `http://127.0.0.1:端口/v1`、served_model、40 位 revision、quantization、backend/version、runtime、context_tokens、max_output_tokens、preprocessing。然后显式探测：

```powershell
.venv/Scripts/python.exe -m vision_benchmark probe --config output/vision-benchmark/local-config.json --model qwen3-vl-4b --output output/vision-benchmark/probe.json
```

probe 仅发送内置合成图和短提示，用于验证图片请求能返回非空响应；不验证定位质量或实际权重。支持无认证本地服务，首版不读取 API key、不访问远程端点。

## 阶段一 B：独立推理环境与模型目录

按用户指定，目录固定为：

```text
D:\develop\model\
  Qwen3-VL-4B-Instruct\       # 固定 revision 的权重、processor 与校验 manifest
  KV-Ground-4B-BaseQw3vl\
  UI-TARS-1.5-7B\
  echo-vision\
    runtime\                 # 独立 Python 推理环境
    wheels\                  # 安装包缓存
    tmp\                     # 安装临时文件
```

代码、配置样例和报告继续保留在 Echo 项目中。当前环境基线为 Torch 2.9.1+cu128 / torchvision 0.24.1+cu128 / Transformers 4.57.6；生成参数为 BF16、SDPA、batch 1、greedy、4096 上下文、最多 128 输出 token。图像 processor 明确覆盖为 65536–1048576 像素预算，不采用模型默认的更大上限。安装与下载是显式操作，serve 不联网补文件。

在具有 `D:\develop\model` 写入权限的 PowerShell 中，从项目根目录执行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-vision-inference.ps1 -DownloadQwen
# 已安装环境时可单独续传：
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark download --deployment vision_benchmark/deployment.qwen.example.json --output output/vision-benchmark/qwen-download.json
# 在独立环境中加载已校验的本地权重，保持此控制台运行：
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark serve --deployment vision_benchmark/deployment.qwen.example.json --port 8397 --output output/vision-benchmark/qwen-load.json
# 在另一个终端运行内置合成图验收（1 次描述 + 3 种位置各重复 3 次）：
.venv/Scripts/python.exe -m vision_benchmark admit --deployment vision_benchmark/deployment.qwen.example.json --port 8397 --repeats 3 --output output/vision-benchmark/qwen-admission.json
```

下载命令只取公开固定 revision，不读取 HF token 或业务 `.env`；公开下载允许使用系统代理。文件不完整、manifest/权重不符或目录不可写时不宣告部署成功；工具不修改 ACL。安装脚本支持 `-ModelRoot` 覆盖根目录并生成本地配置，后续命令须使用生成的配置。

本机接口仅监听 `127.0.0.1`，只接受内联 PNG、单条 user 图文消息和有界 token，拒绝远程图片 URL、浏览器 Origin、并发推理和超预算上下文。`GET /health` 返回加载证据；`POST /v1/chat/completions` 返回响应及预处理/生成耗时、token 数和 Torch 分配器显存峰值。分配器峰值及空闲显存快照不代表全系统显存连续峰值，模型切换和真机坐标仍要单独验收。

Qwen 原生点坐标使用官方 cookbook 的宽高比例及 floor 转像素，再转 Echo 端点归一化；不将合成工具的 grid1000 端点映射直接用于真实模型。当前 adapter 测试不等于真实定位成绩。

`admit` 先核对服务端声明的 checkpoint/revision、文件校验和部署参数，再发送内置测试图；输出原生点解析、有效区域命中、失败/超时分母以及客户端/服务端时延。描述只验连通性，调试集成绩不属于正式 L1/L2，少量成功请求的延迟统计也不作为正式 P95。该命令不读取真实桌面图片，不发送原生输入。阶段 2.4 真机操作仍单独验收。

### KV-Ground / UI-TARS 原生协议准入（2.2）

独立配置为 `deployment.kv.example.json` 和 `deployment.uitars.example.json`，固定 revision 分别为 `94664747018792962d0922577e08f203a19add97` 与 `683d002dd99d8f95104d31e70391a39348857f4e`。两者采用官方提示词和消息顺序；只发送同一组内置合成图片和点击指令。KV/UI 不运行 Qwen 的描述探测，能力记为本轮 N/A。KV 最多 128 输出 token，UI-TARS 最多 512 token（允许原生 Thought），均为 greedy、BF16、SDPA、4096 上下文、无 offload；预算不同，不据此排名。

KV 使用官方 `computer_use` tool-call 协议和 `round(size*coordinate/1000)`；UI-TARS 1.5 使用两个连续 user 消息（官方任务模板，然后图片），输出 `Thought` / `Action: click(start_box='(x,y)')`，坐标为实际 processor 图像上的绝对像素。adapter 根据真实 `image_grid_thw × patch_size` 还原原图；拒绝越界、多动作、非点击和可执行表达式。提示词来源与许可证在 `vision_benchmark/prompts/README.md`，运行证据保留提示词、官方提交和 parser/message-builder 哈希；客户端核对一致后才发图。

```powershell
# 明确安装/下载，所有环境、权重和缓存位于指定模型根目录：
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-vision-inference.ps1 -DownloadKV -DownloadUITars
# 独立续传（运行指定目录中的 Medium 完整性 Python）：
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark download --deployment vision_benchmark/deployment.kv.example.json --output output/vision-benchmark/kv-download.json
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark download --deployment vision_benchmark/deployment.uitars.example.json --output output/vision-benchmark/uitars-download.json
# 下载报告完成后逐个验收；ReportPrefix 必须选新名字，避免覆盖此前证据：
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-vision-admission.ps1 -Deployment .\vision_benchmark\deployment.kv.example.json -ReportPrefix kv-check-1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-vision-admission.ps1 -Deployment .\vision_benchmark\deployment.uitars.example.json -ReportPrefix uitars-check-1
```

可选 Xet 传输依赖在 `vision_benchmark/requirements-download.txt` 固定版本，显式 `--transport hf-xet` 或安装器 `-DownloadTransport hf-xet` 启用，始终 `token=False`、固定 revision、仅选安全文件，下载后仍做原来的 Hub 源哈希校验。本机实测 Xet 连接吞吐异常，当前使用默认 HTTP 8 MiB Range 传输，可复用旧大分块的有效前缀；切换传输不会删除原 HTTP 分块或 Xet incomplete 文件。serve 保持离线，不因采用 SDK 下载而自动联网。

验收脚本只绑定空闲的回环端口，一次启动一个模型，保存加载/图片请求证据，最后关闭自身创建的完整进程树。已有报告或端口占用时拒绝覆盖/接管。加载 OOM 单独保存 `native_model_load_failure`，带真实异常类型、加载前空闲显存、分配器峰值和部署参数；启动超时本身不能判为 OOM。描述 N/A、模型部署失败、图片/格式错误和定位 miss 分开保留，均不算正式模型质量成绩。冷热时间和切换测量仍属于 2.3。

### 同输入冷热与串行切换（2.3）

使用指定模型根目录内的解释器，从项目根目录运行；每个模型以新进程加载，先跑一次相同中心 TARGET 图，再原样重复热推理。配置出现的顺序就是切换顺序，旧 worker 完全退出后才加载下一模型：

```powershell
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark timing --deployment vision_benchmark/deployment.qwen.example.json --deployment vision_benchmark/deployment.kv.example.json --deployment vision_benchmark/deployment.qwen.example.json --warm-repeats 3 --output output/vision-benchmark/timing-new-run.json
```

新输出路径必须未使用。报告逐步原子写入，记录输入哈希、首次/热推理、成功和失败/未运行分母、退出及切换时间、部署和代码哈希。切换计时含旧进程退出、新进程启动、源文件校验、导入和加载，另记到首个 trial 返回的时间。计时含进程 IPC、预处理、生成与解析，不含 HTTP 或桌面执行。这里的冷启动指进程/CUDA 上下文新建，**不清空 OS/磁盘缓存**；少量热请求不报告正式 P95。

显存同时保留 Torch 分配器峰值与 `nvidia-smi` 100 ms 全设备采样，后者包含其他桌面应用，仅是观测到的峰值。缺少采样时标记 unavailable，不记为 0。超时后停止向该 worker 追加请求，取消/异常清理仅作用于本次创建的进程和采样器；清理失败不会标成成功。

### 显式 NF4 独立组

保留 UI-TARS 原始 BF16 试验结果。如果需要验证四位量化，使用独立的 `deployment.uitars-nf4.example.json` 和 `ui-tars-1.5-7b-nf4` 服务名；复用相同固定 revision 的本地源权重，加载时显式启用 NF4、double quant、BF16 compute，仍无 CPU offload。不会在 OOM 时自动替换原配置，也不将两组结果混算。

```powershell
# 仅安装可选量化依赖并生成本地配置，不重复下载模型：
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-vision-inference.ps1 -EnableNF4
# 单独验证本机 NF4 CUDA 内核；不下载模型、不执行桌面输入：
$env:ECHO_VISION_NF4_TEST='1'
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_nf4_integration.py' -v
# 确认权重完整后，以新前缀单独验收：
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-vision-admission.ps1 -Deployment .\vision_benchmark\deployment.uitars-nf4.example.json -ReportPrefix uitars-nf4-new-run
```

可选依赖固定为 bitsandbytes 0.50.2，安装到原独立环境，禁止顺带升级 Torch/Transformers。加载证据必须确认 `is_loaded_in_4bit` 和实际 Linear4bit 模块数量，不能只把配置声明当成量化成功。源文件仍按原 manifest 校验，不读取其他仓库的量化权重。依据：[官方安装与 Windows CUDA 支持](https://huggingface.co/docs/bitsandbytes/installation)、[Transformers NF4 配置](https://huggingface.co/docs/transformers/v4.57.1/quantization/bitsandbytes)、[固定发行版](https://pypi.org/project/bitsandbytes/0.50.2/)。

安装器从项目 `pyvenv.cfg` 选择基础 Python 创建独立环境，不经过项目 `.venv/Scripts/python.exe` 启动器。后者在此机器带 Low 完整性标签，会让子进程以 Low 运行，造成对普通 Medium 目录的 WinError 5，即使从正常 PowerShell 启动也如此。此行为独立于 PowerShell 脚本执行策略；不通过修改目录 ACL 解决。也可用 `-PythonExecutable` 指定可信基础解释器，用 `-BootstrapOnly` 单独验证建环境。

2026-10-19 进度：安装器已修复并用 Windows PowerShell 5.1 完整命令验证通过；固定版本 Qwen 已下载、校验并完成真实图片请求。三个位置各重复 3 次，9/9 定位命中；热定位请求中位 13.56 秒，Torch 峰值分配 8611.58 MiB，峰值保留 8674 MiB。当前生成阶段耗时高于 5 秒候选目标，调试通过不代表正式性能目标通过。测试服务已停止，详细证据见 `openspec/changes/add-vision-model-benchmark/phase-1b-qwen-verification.md`。KV/UI-TARS、模型切换和真机跨屏/DPI 仍未验收。

2026-10-21 r2 进度：2.2、2.3 已完成，OpenSpec 总体 9/22。KV BF16 与 UI-TARS NF4 均完成源校验、离线加载和 9/9 合成定位；UI BF16 两次加载原生访问冲突（0xC0000005），未获准入，不推断为 CUDA OOM。下载结束后按 Qwen → KV → UI BF16 → UI NF4 → Qwen 完成串行测量；成功周期各 1 次首次 + 3 次同输入热请求，NF4 热请求中位 2.510 秒，Qwen/KV 约 14.598/15.458 秒。完整报告保留失败与未运行分母，不把混合协议/精度/token 预算作为正式能力排名；尚无正式 P95。来源和实际显存数据见 `phase-1b-candidates-verification.md`、`phase-1b-timing-verification.md`（均位于该 OpenSpec change）。下一项为 2.4 的专用窗口/跨屏/混合 DPI，尚未执行真实桌面点击。

### 2.4 专用窗口入口与当前单屏结果

新增 `desktop-inventory` 只读枚举真实显示器，`desktop --preview-seconds 60` 只预览自有窗口，`desktop --allow-own-window-clicks` 才运行原生点击测试。输出参数为必须新建的目录；创建窗口仅属于当前测试进程，不支持传入其他应用标题或 HWND。使用原有 lease/窗口重验/输入执行器，单次左键、帧绑定、过期与取消检查；独立设置不读取业务 `.env`，生产配置不变。

```powershell
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark desktop --deployment vision_benchmark/deployment.kv.example.json --output output/vision-benchmark/desktop-kv-NEW --allow-own-window-clicks
```

2026-10-21 单屏实测：物理 2560×1440、窗口 DPI 96，几何 10/10 与原始几何序列 2/2；KV 定位 10/10、模型序列 2/2，UI NF4 定位 7/10、模型序列 1/2。NF4 两项越界被拦截，一项小目标未命中。所有模型图片为自有窗口捕获且与生成内容逐像素一致；截图与实际点击消息分开保留。用户已选择先完成单屏并记录缺口，跨屏/混合 DPI/负原点均 unavailable；2.4 总门槛尚未完成，不用模拟测试补记。详细命令、各组时延、授权边界和证据见 `openspec/changes/add-vision-model-benchmark/phase-1b-desktop-verification.md`。

## 数据与隐私

优先使用合成页面和专用测试窗口。原始图、模型响应与真实测试轨迹放入已有忽略的 `output/vision-benchmark/` 或专用本地数据目录，禁止把业务 `.env`、聊天记录、真实桌面内容送入样本或生产 Trace。配置/代码可进版本控制，原始数据默认不入库；正式集通过本地 manifest/hash 固定。第一阶段不会自动下载、启动推理服务或拍摄桌面。

## 模型与部署依据

- [Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct)
- [KV-Ground 官方仓库](https://github.com/vocaela/kv-ground)
- [UI-TARS-1.5-7B](https://huggingface.co/ByteDance-Seed/UI-TARS-1.5-7B)
- [GUI-Owl-1.5-4B-Instruct](https://huggingface.co/mPLUG/GUI-Owl-1.5-4B-Instruct)
- [vLLM GPU 安装文档](https://docs.vllm.ai/en/latest/getting_started/installation/gpu/)
