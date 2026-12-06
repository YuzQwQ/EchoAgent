# 静态数据准备与离线评分

对应 OpenSpec `add-vision-model-benchmark` 的 3.1/3.2。当前工具只准备数据、生成请求计划及审计已有响应日志，不加载模型、不采集桌面、不读取业务 `.env`、不派发输入。报告固定为 `preparation_only`；冻结成功也不会通过 2.4 准入门槛或产生正式模型成绩。

## 命令

在项目根目录使用项目 Python 运行。每次输出使用新路径，保留已有证据。

```powershell
# 创建 20 L1、40 L2 正例、5 L2 负例的空白标注槽位，不自动创建图片。
.venv/Scripts/python.exe -m vision_benchmark static-template --output output/vision-benchmark/static-candidate-v1

# 将经过隐私和标注复核的独立 PNG 放入 candidate/images，并填写 manifest.json。
# 显式列出已使用过的调试目录，可多次传入；必须包括实际用过的几何及 native admission 图。
.venv/Scripts/python.exe -m vision_benchmark static-freeze `
  --dataset output/vision-benchmark/static-candidate-v1 `
  --exclude-development <几何调试图目录> `
  --exclude-development <实际使用过的专用窗口调试图目录> `
  --output output/vision-benchmark/static-v1-frozen

.venv/Scripts/python.exe -m vision_benchmark static-check `
  --dataset output/vision-benchmark/static-v1-frozen `
  --output output/vision-benchmark/static-v1-check.json

# 两个轨道分别创建计划；计划只有图片引用和指令，不含真值或 rubric。
.venv/Scripts/python.exe -m vision_benchmark static-plan `
  --dataset output/vision-benchmark/static-v1-frozen `
  --deployment vision_benchmark/deployment.qwen.example.json `
  --track raw_model --output output/vision-benchmark/qwen-static-raw-plan.json

# 离线审计；此命令不会执行 plan 中的请求。
.venv/Scripts/python.exe -m vision_benchmark static-evaluate `
  --dataset output/vision-benchmark/static-v1-frozen `
  --plan output/vision-benchmark/qwen-static-raw-plan.json `
  --responses <响应日志.json> --reviews <独立语义复核.json> `
  --output output/vision-benchmark/qwen-static-raw-audit.json
```

尖括号内容是待替换参数。`--reviews` 可省略，此时 L1 为 unreviewed，不能算语义正确。另一轨道使用 `--track product_contract`，计划、日志和结果独立，不允许将 raw 的响应直接换个标签计分。

## 数据集要求

`static-template` 的空白内容故意不能通过冻结。正式候选集必须实际包含 65 个当前画面（解码像素互不相同）；其中 6 个 paired_change 槽位还需要各自的 before 图。20 个 L1 槽位默认分为 8 个状态/错误、6 个成对变化、6 个复杂窗口，可以调整分配，但必须覆盖三类。5 个负例必须同时含 absent 和 ambiguous。

每个 case 填写：

- `instruction`：只依赖提供的图片即可理解的任务，不把答案放进指令。
- `source_group`：来源场景/任务族，用于识别相关样本，不能据 65 图直接假设 65 个独立任务。
- `image` / `before_image`：数据目录中的相对 PNG 路径；配对图顺序固定为 before、after，不能相同。
- `valid_regions`：可见且可点击区域的矩形并集，采用原图像素的半开区间 `[left, top, right, bottom)`。仅 L2 正例填写；负例没有有效框。
- `occluded_regions`：遮挡部分；有效框不能与其重叠。大目标被遮挡时，应拆成多个可见有效框，不能把不可见部分包入大框。
- `neighbor_regions`：容易误点的邻近控件，与有效区域不重叠。未命中且落入此区域计 neighbor_misclick。
- `rubric`：L1 的 `state`、`error`、`next_step` 各填写可接受的判断描述列表；成对变化另填 `changes`。允许多个合理下一步。这是语义复核依据，不作字符串硬匹配。
- `review`：具名复核者、说明，以及布尔值为 true 的隐私、调试隔离、可见区域复核声明。工具检查标注一致性，不能自动证明人工判断正确；冻结前仍须实际查看每张图和标注。

冻结会检查显式指定的所有调试 PNG 的文件 SHA256 和解码 RGB 像素 SHA256，拒绝重新编码后的同图。应完整提供所有已用调试目录；工具不会扫描业务截图目录或自动猜测遗漏目录。像素哈希不能识别裁切、改色等衍生图，来源复核仍不可省略。冻结结果复制原始 PNG 到内容寻址目录，绑定标注、图片尺寸、文件/像素哈希和排除清单；每次读取重新校验。原目录后续变化不影响快照。哈希用于完整性与复现，不是第三方签名或人工复核证明。

`static_tooling_fixture` 是仅供 evaluator 测试的小数据集类别，没有正式 20/40/5 数量要求，也不能被当作候选集验收。测试模块里的绘制图属于此类。

## 请求与响应契约

`static-plan` 保留部署参数、dataset hash、adapter/source hash、请求指令及 plan hash。不会读取或校验大权重，也不加载 Torch；真实权重与版本证明属于后续实际 runner。日志中的版本和权重 manifest hash 目前只视为声明，报告会明确 `deployment_verified_by_this_tool=false`。

响应日志顶层为：

```json
{
  "schema_version": 1,
  "kind": "static_response_log",
  "dataset_sha256": "从计划复制",
  "plan_sha256": "从计划复制",
  "deployment": {},
  "track": "raw_model",
  "adapter_sha256": "从计划 adapter.sha256 复制",
  "backend_versions": {"python": "实际版本", "torch": "实际版本", "transformers": "实际版本"},
  "weight_manifest_sha256": "实际权重清单的64位哈希",
  "responses": [
    {"case_id": "l2-positive-01", "status": "ok", "text": "模型原始文本", "elapsed_ms": 1234.0},
    {"case_id": "l2-positive-02", "status": "timeout", "text": "", "elapsed_ms": 60000.0}
  ]
}
```

这是字段说明示例，文字占位符不能通过校验。`deployment` 必须完整复制计划里的对象（没有本机 model_directory）；不能只给空对象。每个 ID 至多一条响应。`status` 为 ok / timeout / service_error / deployment_failed / not_run；失败不得夹带正常答案。UI-TARS 原始轨道的成功定位响应另需 `processed_image_size: [实际宽, 实际高]`，不能猜成原图尺寸或 1000。`elapsed_ms` 是包含排队、预处理、模型和解析的请求端到端时长，未知可为 null，不得补零。

原始轨道：Qwen 点坐标使用相对 1000 floor；KV 保留官方 vanilla tool-call/round 和系统提示词；UI-TARS 保留官方消息顺序及实际 processor 绝对坐标/floor。KV vanilla 提示词要求猜测、UI 单点击协议未定义拒答，因此 raw 报告的 `abstention_protocol_supported=false`；负例仍保留在分母，不能借此删除错误提议。KV/UI 的通用 L1 在本轮记 N/A，不把缺失协议计成零分。

产品实验轨道：这是**新建的提议格式对照**，尚未接入 Echo 业务观察器。L2 为原图整数像素 `{"action":"click","point":[x,y]}` 或 `{"action":"abstain"}`，拒绝小数，避免提议点判中但派发取整后越过边界；L1 为字符串 `state/error/next_step` 和 `changes`（单图为 null、配对图为非空字符串）。此轨道有意更换提示词/消息结构，不能宣传为原生模型协议，也不能宣称代表现有 Echo pipeline 效果。

## L1 语义复核与报告

独立复核文件：

```json
{
  "schema_version": 1,
  "dataset_sha256": "与数据及响应日志一致的64位哈希",
  "reviews": [{
    "case_id": "l1-01",
    "response_sha256": "SHA256(模型原始text的UTF-8字节)",
    "reviewer": "独立复核者",
    "independent": true,
    "criteria": {"state": true, "error": true, "next_step": false},
    "notes": "根据 rubric 逐项判断的依据"
  }]
}
```

配对样本的 criteria 必须另含 changes。未知/重复 case、错误 dataset hash、回答变化或缺失 criterion 都拒绝。raw L1 没有统一 JSON 要求，format_valid 为 null；产品实验轨道单列格式，格式错误不会因语义复核为 true 而算整题通过。语义各项本身独立呈现，变化只对 paired_change 子集计算。未复核或失败响应仍保留在适用 L1 分母，报告同时显示复核覆盖数。

正例 Hit@1 分母包含缺失响应、拒答、越界、格式失败、超时和部署失败；负例单独统计正确拒答与错误点击，不与正例混算。中心误差为预测像素到最近有效矩形像素中心的欧氏距离，只对有合法坐标的正例报告均值及样本数。format.valid 是已经评估格式的响应子集，不能作为全量成功率。

延迟使用 nearest-rank P50/P95，分别列已完成响应（包括格式失败）和失败请求的样本数；缺失时间另列。审计器不重新测量时长，少量夹具的 P95 不代表正式性能。

当前真实 65 样本、2.4 跨屏/混合 DPI 和 3.4 正式推理仍待完成；本轮不生成模型优劣排名。持续观察回放对应独立任务 3.3。
