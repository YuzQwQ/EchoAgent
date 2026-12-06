# Qwen 实际部署与安装器修复验收 — 2026-10-19

## 结论

完成任务 2.1。Qwen 的固定 BF16 权重已在指定 D 盘目录完成下载和校验，独立环境通过 CUDA/BF16 运算与真实图片请求，三个定位位置各重复三次均命中。当前原生 Transformers 的热定位请求中位 13.56 秒，高于方案的 5 秒候选目标，需要后续优化及正式评测。整个阶段一 B 尚未完成。

## 部署身份和环境

| 项目 | 固定值 / 实测值 |
| --- | --- |
| 权重目录 | `D:\develop\model\Qwen3-VL-4B-Instruct` |
| 环境目录 | `D:\develop\model\echo-vision\runtime` |
| 运行缓存 | `D:\develop\model\echo-vision\cache` |
| checkpoint | `Qwen/Qwen3-VL-4B-Instruct` |
| revision | `ebb281ec70b05090aa6165b016eac8ec08e71b17` |
| manifest SHA256 | `63deb0a846569da9607e2adf36814fb321064a89c2d986098fc6f6b274c7aace` |
| 模型文件 | 12 个，共 8,887,284,080 字节；两份权重合计 8,875,719,344 字节 |
| Python / GPU / 驱动 | 3.12.14 / RTX 5070 Ti（compute capability 12.0）/ 610.88 |
| Torch / torchvision | 2.9.1+cu128 / 0.24.1+cu128 |
| Transformers / Accelerate | 4.57.6 / 1.12.0 |
| Pillow / safetensors | 12.3.0 / 0.8.0 |
| 运行参数 | CUDA 12.8、BF16、SDPA、batch 1、greedy、seed 0、无量化和 CPU offload |
| 输入/输出预算 | 4096 context，最多 128 输出 token；processor 像素预算 65536–1048576 |

下载阶段核对 Hub 固定 revision 的 LFS SHA256 与 Git blob；加载阶段重新验证本地全部文件，启用 local_files_only、禁用 remote code 并强制 offline。HF、Torch、CUDA 的进程缓存均指向 D 盘。完整依赖记录位于忽略产物 `output/vision-benchmark/inference-runtime.freeze.txt`。

## 实测

| 指标 | 结果 |
| --- | --- |
| 文件重新校验 | 5.971 秒 |
| 权重加载（不含校验及 imports） | 4.143 秒 |
| 进程启动、校验、imports、加载合计 | 15.211 秒 |
| 首次描述请求 | 3.545 秒，88 输入 token / 9 输出 token；正确返回 red square |
| 定位调试 | 中央、左上、右下，每位置 3 次，共 9/9 命中 |
| 定位热请求中位 / 最大 | 13.560 / 13.989 秒，9 个成功样本 |
| 定位 token | 每次 358 输入 / 30 输出 token |
| 失败 / 超时 | 0 / 0（10 个图片请求，包括首次描述） |
| Torch 峰值 allocated / reserved | 8611.58 / 8674 MiB，约 8.41 / 8.47 GiB |
| 原生输入派发 | 0 |

定位延迟主要在生成阶段（代表样本约 13.4–13.6 秒），预处理约 4–8 毫秒。客户端计时包含本机 HTTP、服务预处理、生成与解码，不包含客户端 PNG 编码。首次描述与后续定位的任务和 token 预算不同，不能用这两个数字推导冷热加速比；OS 文件缓存没有清空。少量合成样本不生成正式 P95，也不作为 L1/L2 模型排名。

Torch 显存峰值是当前进程分配器口径，不能代替全系统连续峰值。验证仅说明该配置下单模型和这些输入可运行，不证明双 4B 常驻或更长上下文可放入 16GB。

测试结束仅关闭本次启动的模型进程树，端口 8397 已释放；随后 GPU 空闲约 13597 MiB。没有截取用户桌面、发送鼠标键盘动作或更改业务 `.env`。

## 安装器根因与回归

原安装器用项目 `.venv/Scripts/python.exe` 创建新环境，而该启动器带 Low 完整性标签。实测进程 SID 为 `S-1-16-4096`；PowerShell 和基础 Python 为 Medium（`S-1-16-8192`）。Windows MIC 阻止其写入普通 Medium 目录，因此用户在正常 PowerShell 执行也出现 Include 的 WinError 5。

修正为从 `pyvenv.cfg` 选择基础解释器创建独立 venv，支持显式 `-PythonExecutable` 和 `-BootstrapOnly`。未修改目录 ACL 或文件完整性标签。另修正 Windows PowerShell 5.1 的内联 Python 引号，并将缓存 wheel 直接传给 pip，避免重新下载相同版本。

验证证据：

- 实际 Windows 集成回归先重现旧启动器 WinError 5，再用修正脚本建 venv 并写入成功：1 项通过。
- 视觉评测工具单测：41 项通过；独立环境 `pip check` 通过。
- 用用户原命令 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\develop\Echo\EchoAgent\scripts\setup-vision-inference.ps1" -DownloadQwen` 完整重跑，退出码 0。
- OpenSpec strict 验证及 Git diff whitespace 检查通过。

Windows 机制依据：[Mandatory Integrity Control](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control)。

## 复跑与后续

按 `docs/vision-model-benchmark-plan.md` 的 serve/admit 命令复跑。原始 JSON 报告及运行日志位于已忽略的 `output/vision-benchmark/`：`qwen-download.json`、`qwen-load.json`、`qwen-admission.json`、`bootstrap-regression.log`、`setup-windows-powershell-verification.log`。

继续任务 2.2 的 KV/UI-TARS 接入，以及 2.3 的同输入冷热与模型切换测量。真机窗口、混合 DPI/跨屏点击、正式 65 图、持续观察和架构比较均未以本次合成结果代替。
