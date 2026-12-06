# 阶段二：静态数据工具与 evaluator 验收

日期：2026-10-21。变更 `add-vision-model-benchmark`，本轮完成 **3.2 工具实现**，总体 **10/22**。3.1 完成采集模板及冻结能力，真实独立样本尚为 **0/65**，保持未勾选。2.4 的跨屏、混合 DPI 和负物理原点仍未实测；本轮不加载模型、不截图、不派发输入，不产生正式模型质量结论。

## 已交付

- `vision_benchmark/dataset.py`：65 槽位空白采集模板；严格 L1/L2 标注；人工复核声明；半开有效区域、遮挡和邻近框校验；配对图校验；调试图文件及解码像素哈希排除；内容寻址的新目录快照；读取时复验。
- `vision_benchmark/evaluation.py`：独立请求计划、原生 Qwen/KV/UI adapter 与实验产品契约；响应/计划/部署/adapter 绑定；缺失响应、超时、服务/部署失败、拒答、越界、格式和邻近误点的完整分母；L1 格式/独立语义复核分离；变化指标仅配对子集；延迟有效样本与失败计数。
- 五个静态 CLI：`static-template`、`static-freeze`、`static-check`、`static-plan`、`static-evaluate`。仅显式读取给定数据目录，输出路径必须不存在。
- `docs/vision-static-evaluation.md`：采集/标注规则、命令、请求响应和语义复核契约、统计口径及限制。

产品轨道名称为 `product_contract`，是新的提议格式实验，不是已经接入 Echo 业务观察器的 pipeline。原生轨道保留各模型协议；KV/UI 通用 L1 本轮 N/A，原生 vanilla/单点击协议缺少拒答能力也会明确显示，负例不因此从分母消失。版本及权重 hash 在离线日志中只视为声明，不伪称本轮校验过大权重。

## 验证结果

```powershell
$env:PYTHONPYCACHEPREFIX="$PWD/output/pycache"
.venv/Scripts/python.exe -m unittest tests.test_vision_benchmark_static -q
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -q
$env:OPENSPEC_TELEMETRY='0'
output/vision-benchmark/tools/node_modules/.bin/openspec.cmd validate add-vision-model-benchmark --strict
git -c core.safecrlf=false diff --check
```

新增 **26 项**、完整基准 **112 项**均通过。测试覆盖：

- 65 槽位模板为空且不能冻结；完整 20/40/5 schema 的接收与重复图片拒绝。这里用于验证完整 schema 的图片也只是临时生成测试图，不是交付的正式集。
- 路径越界、重复 ID、错误数量、缺少 rubric/配对图、非真实布尔复核标记、可见框覆盖遮挡/邻近区域、文件和 manifest 篡改拒绝；重新编码的调试图仍按像素哈希拒绝。
- 所有正例（含超时、服务/部署失败和缺失响应）保留在 Hit@1 分母；负例拒答/错误提议独立；有效框边界、多个有效框、中心误差样本数、邻近误点及遮挡处 miss。
- 语义复核绑定回答 UTF-8 SHA256、case 和数据集；未复核不算正确，合法语义判断不能覆盖产品格式失败；changes 只评配对子集，允许多个可接受下一步的 rubric。
- 原生三模型坐标解析、UI 缺失实际 processor 尺寸失败、通用 L1 N/A；原始/产品轨道不混用；未知/重复响应、修改请求、错误协议/计划哈希均拒绝。
- latency 的完成响应/失败请求/缺失计时分开；空响应日志不是满分或 0 ms。
- 新鲜子进程设置 import guard，完整 static-evaluate 不导入业务 `config`、dotenv、core、Torch、Transformers 或 Win32 GUI；报告不会覆盖。

发现并修复两个边界，均观察到新增用例先失败、修复后通过：`Literal[True]` 曾接受整数 1，改为严格布尔再核对 true；产品小数坐标可能在实际取整后跨过命中边缘，契约改为整数像素并明确拒绝小数。原生协议内部整数像素经归一化产生的浮点尾差，在评分前恢复其整数索引，不改变官方坐标换算。

本轮没有修改业务控制器，无需重新触发真实窗口输入或 GPU 推理。没有安装依赖、下载模型、调整 D 盘权限或创建 Git 提交。

## 实际文件流程与产物

当前最终契约的产物位于 `output/vision-benchmark/static-preparation-20261021-r2/`：

- `candidate/manifest.json`：**20/40/5 共 65 个待采集槽位**，当前无图片、无人工复核，不可冻结。
- `tooling/source/`、`tooling/development/`、`tooling/cli-frozen/`：15 个纯工具测试案例，显式标为 `static_tooling_fixture_frozen`，不计正式样本。
- `tooling/cli-plan.json`、`tooling/responses.json`、`tooling/reviews.json`、`tooling/check.json`、`tooling/audit.json`：实际运行五个 CLI 的输入和结果。
- `verification.json`：零模型调用、零原生输入、尚未完成项及工具演示摘要。

工具测试集 hash：`f4f0f49bcae942985e28057a5749e135d1ed5ccbdfcb3d857ca98d5636c2849a`。注入结果故意只有 2/10 正例命中、包含两条缺失响应以及超时/错误，验证完整分母；这些是测试预置结果，**不是 Qwen 或其他模型的分数**。所有审计报告 `model_quality_evaluated=false`、`formal_run_allowed=false`、`deployment_verified_by_this_tool=false`。

相同日期无 r2 的目录保存早期契约演示，未覆盖；后续使用上述 r2 及其 adapter hash。

## 尚未完成

3.1 需要独立采集并逐图复核实际 65 样本后冻结；工具只能检查结构和哈希，不能证明人工复核判断正确，也无法按像素哈希自动识别裁切/改色衍生图。所有已用调试目录必须显式完整列入排除清单，不能只排除一部分。

3.3 持续观察流/回放 runner 仍待实施；3.4 真实模型冻结集与 10–15 分钟回放尚未运行。保持用户选择的“先完成单屏、记录缺口”，不以本轮离线工具补记跨屏验收或正式成绩。
