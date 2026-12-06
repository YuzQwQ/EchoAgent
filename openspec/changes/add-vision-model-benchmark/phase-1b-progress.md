# 阶段一 B 进行记录 — 2026-10-19

2026-10-23 原生控件采集更新：按用户选择已实际采得65当前画面和6配对before，原生Windows控件、71PNG、13个相关来源组；最终r4通过独立机器视觉QA、22项新单测、完整169项基准测试和1项真实Win32集成。人工复核0/65，尚未冻结，3.1/3.4保持未完成，总体仍11/22；详见 [原生采集记录](phase-2-native-corpus-verification.md)。

2026-10-23 回放更新：3.3 离线逻辑时钟和指标工具已完成，总体 **11/22**；720时间槽合成流的纯视觉/授权窗口对照、35项新测试和完整147项回归通过，两个最终报告精确复现。没有真实模型调用、桌面采集或输入；2.4、3.1、3.4缺口保留，详见 [回放工具验收](phase-2-observation-replay-verification.md)。

2026-10-21 阶段二工具更新：已交付静态采集模板、标注校验/内容寻址冻结、请求计划及 L1/L2 离线审计；3.2 工具项完成，总体 **10/22**。新增 26 项、完整 112 项基准测试通过，五个 CLI 的实际文件流程通过。当前正式样本仍为 0/65；2.4 跨屏/混合 DPI/负物理原点缺口保留，没有运行正式模型成绩。详见 [静态准备验收](phase-2-static-preparation-verification.md)。以下记录保留其当时进度。

2.4 单屏更新：用户选择“先完成单屏，记录覆盖缺口”。已完成真实 96 DPI 专用窗口测试：几何 10/10、原始几何序列 2/2；KV 定位 10/10、模型序列 2/2，UI NF4 定位 7/10、模型序列 1/2。越界建议未派发，小目标 miss 保留；真实帧/授权/输入消息和失败分母见 [2.4 单屏记录](phase-1b-desktop-verification.md)。86 项基准测试、1 项显式 Win32 回归通过，相关桌面回归 79 通过、1 跳过。测试窗口/进程均已关闭。当前只有一台显示器，跨屏/混合 DPI/负原点未实测，**2.4 保持未勾选，总体仍为 9/22**。

2026-10-21 r2 更新：**2.1、2.2、2.3 已完成，总体 9/22**，下一项为 2.4 专用窗口/跨屏/混合 DPI。KV BF16 与 UI-TARS NF4 均为三位置 9/9 合成定位；UI BF16 两次原生访问冲突（0xC0000005），失败单列，没有被改记为 CUDA OOM。完整串行序列中各成功周期 1 首次 + 3 热请求，NF4 热请求中位 2.510 秒，Qwen/KV 约 14.598/15.458 秒；协议、精度及 token 数不同，不据此做正式能力排名。实际分组、显存预算和 77 项单元/2 项真实集成检查见 [候选模型记录](phase-1b-candidates-verification.md) 与 [计时记录](phase-1b-timing-verification.md)。以下保留 10 月 19 日历史过程。

## 配置和代码

- 选择 Windows 原生 Torch/Transformers，WSL 未安装。独立环境不会修改 Echo `.venv`。
- 用户指定权重/环境/下载缓存放 `D:\develop\model`；配置、安装脚本和已有数据已按此调整。
- Qwen revision：`ebb281ec70b05090aa6165b016eac8ec08e71b17`；官方下载列表包含两份 safetensors，总权重 8,875,719,344 字节。
- Torch 2.9.1+cu128、torchvision 0.24.1+cu128、Transformers 4.57.6，BF16/SDPA，单模型、无 CPU offload；仍是待验证的部署配置。
- 增加显式 download/serve/admit、公开来源哈希校验、有界 Range 续传、离线加载、loopback-only PNG 接口、Qwen 原生坐标 adapter 和安装脚本。

## 已验证

- `.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -q`：41 项通过，包含续传范围校验、manifest/权重篡改、官方坐标协议、假 engine 的本机 HTTP 请求和合成图验收。超时和格式失败保留在分母，身份不符则不发送图片。
- `scripts/setup-vision-inference.ps1` PowerShell AST 语法检查通过。
- CLI help 显示 download/serve；普通工具路径不导入 Torch。
- 模型分片续传/安装包下载中的已有数据已迁到指定 D 盘目录，未丢弃重下。

## 已解决的安装阻塞

原现象是 Python 在 `D:\develop\model\echo-vision\runtime\Include` 创建目录及在 `echo-vision` 创建文件返回 WinError 5/PermissionError；用户从普通 PowerShell 执行也失败。之前归因于 Codex 会话未获得目录写入权限不准确。

根因证据：项目 `.venv/Scripts/python.exe` 文件继承 `Mandatory Label\\Low Mandatory Level`，进程 token 的完整性 SID 为 `S-1-16-4096`。PowerShell 和 `pyvenv.cfg` 对应基础 Python 均为 Medium（`S-1-16-8192`），目标目录也是普通 Medium 目录。Defender 受控文件夹访问关闭，未发现 Python audit hook 拒绝对应事件。Windows MIC 会按调用者与可执行文件较低的完整性等级创建进程，Low 进程无法写 Medium 目录，普通 DACL 允许写入也不改变该结果。

修正：安装器使用基础 Python 创建新的独立 venv，支持 `-PythonExecutable`、`-BootstrapOnly`；保留所有目录 ACL，不调整完整性标签。同时修正 Windows PowerShell 5.1 的 `-c` 引号兼容，并显式向 pip 传入已下载的 Torch wheel，避免同版本索引候选导致重新下载。

实际验证：`scripts/setup-vision-inference.ps1 -BootstrapOnly` 成功创建指定目录的环境，独立 Python 写入/删除测试文件通过。`ECHO_VISION_BOOTSTRAP_TEST=1` 下的集成回归先重现旧启动器 WinError 5，再以修正安装器创建新 venv 并验证可写，1 项通过。该测试使用基础 Python 运行，临时目录清理限于 `D:\develop\model\echo-vision\bootstrap-regression-*`。

依据：[Windows Mandatory Integrity Control](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control)。

本次复测确认 Torch 2.9.1+cu128 的 2,862,033,275 字节安装包已下载并通过官方下载索引 SHA256 校验，保存在 `D:\develop\model\echo-vision\wheels`。模型分片已保留约 4490 MiB；此数字包含未合并的分段，不表示完整权重已可用。

后续实测已完成 2.1 并勾选：独立环境安装、固定权重校验、真实图片请求和三位置定位调试均已通过。9/9 调试定位命中，热请求中位 13.56 秒；显存与时延的完整口径见 [Qwen 验证记录](phase-1b-qwen-verification.md)。总体进度 7/22，未把此结果算作整个阶段一 B 或正式模型评测完成。

## 后续顺序

2026-10-19 的 2.2 已开始执行：KV/UI 的固定配置、官方提示词、独立坐标 adapter、真实 processor 预检及运行/失败报告控制已实现；56 项单测和 1 项双模型 processor 集成测试通过。完整下载与 GPU 图片验收仍进行中，2.2 尚未勾选，详见 [候选模型验收记录](phase-1b-candidates-verification.md)。

1. 以本次固定 Qwen 配置作为可复现基线，保留实际运行的依赖 freeze、权重 manifest 和 JSON 报告。
2. 继续 2.2：逐个接入 KV/UI-TARS 的官方协议及权重，GUI-Owl 保持可选。
3. 继续 2.3：同输入/同预算的冷热对照和切换成本；本次首次描述与后续定位的输入/输出 token 不同，不能计算冷热加速比。
4. 继续 2.4：专用窗口的真实授权输入与跨屏/DPI 验证，之后才能进入正式静态集与观察回放阶段。
