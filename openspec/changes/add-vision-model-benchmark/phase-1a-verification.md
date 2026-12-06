# 阶段一 A 验收 — 2026-10-19

## 本轮交付

- `docs/vision-model-benchmark-plan.md`：完整 v1.1 实施顺序、阶段门槛、候选身份、A′ 对照、指标和数据约束。
- `vision_benchmark/`：独立配置、环境库存、坐标变换、合成样本、烟测、本地图片请求连通性探测。
- `tests/test_vision_benchmark.py`：26 项测试，覆盖 CLI、配置、几何、样本哈希及假 HTTP 服务协议。

## 实际命令及结果

项目根目录，使用 `.venv/Scripts/python.exe`：

| 命令 | 结果 |
| --- | --- |
| `-m vision_benchmark doctor --config vision_benchmark/config.example.json --output output/vision-benchmark/doctor.json` | 库存采集完成，deployment_gate 为 blocked |
| `-m vision_benchmark fixtures --output output/vision-benchmark/dev-fixtures` | 生成 10 图、manifest 和 2 个序列；已有路径不覆盖 |
| `-m vision_benchmark smoke --dataset output/vision-benchmark/dev-fixtures --output output/vision-benchmark/smoke.json` | 10/10 案例通过，2 个序列干跑通过，模型调用/原生输入均为 0 |
| `-m unittest discover -s tests -p 'test_vision_benchmark*.py' -v` | 26 项通过 |
| `-m unittest discover -s tests -p 'test_visual*.py' -q` | 60 项通过 |
| `-m unittest discover -s tests -p 'test_native_input_boundaries.py' -q` | 11 项通过，仅模拟边界 |
| `openspec validate add-vision-model-benchmark --strict` | 通过 |
| `git diff --check` | 通过 |

GPU 库存：Windows、RTX 5070 Ti、16303 MiB 总显存、驱动 610.88、Python 3.12.14。检查时可用显存约 13.3 GiB，仅为瞬时值，不代表峰值预算。当前项目虚拟环境无 Torch/Transformers/vLLM。

合成数据集 SHA256：`2125b69bcc0cf890766a91900449a796193fc2e28e81851e1ad4b969319c55d6`。产物位于已忽略的 `output/vision-benchmark/`；确认 doctor、smoke 和 manifest 均被 Git 忽略。

## 验证边界

探测测试使用本机临时假 HTTP 服务，验证 synthetic PNG 请求、代理禁用、重定向不跟随、错误/大响应/超时处理及正文不落盘。未连接真实 VLM。配置未固定真实 revision 时拒绝网络请求；模型名字匹配也不等于权重身份验证。

几何测试验证当前 `pixel_center_endpoints` 约定与 Echo ClientBounds 的物理映射一致。真实模型的坐标协议、half-pixel 预处理、实际混合 DPI/跨屏点击和窗口引用的执行验证仍须阶段一 B 验收；本轮无截图采集或桌面输入。

本次结果仅表示工具基础通过，不是模型质量、GPU 部署或整套计划完成。后续按 tasks.md 从 2.1 开始，先做单 Qwen 部署，再逐个接入 KV/UI-TARS 并测显存和延迟。65 个冻结静态样本、完整观察流、动态任务及架构对照尚未执行。
