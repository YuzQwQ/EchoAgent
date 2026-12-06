# 阶段一 B / 2.4：专用窗口单屏实测 — 2026-10-21

状态：按用户回复“先完成单屏，记录覆盖缺口”完成本机单屏部分。**完整 2.4 仍未勾选，总进度 9/22**：本机只有一台实际显示器，跨屏、不同 DPI 和负屏幕原点均 unavailable。KV 在本轮单屏调试通过；UI-TARS NF4 存在真实定位失败，没有据此通过该组窗口定位门槛。没有执行其他应用的操作，也没有改变系统缩放设置。

## 实际环境与输入来源

- 显示器物理范围 `[0,0,2560,1440]`，工作区 `[0,0,2560,1392]`；专用窗口实际 DPI **96 / 1.0**，物理客户区 `[left=20,top=20,width=640,height=480]`。
- 运行、权重和缓存继续使用 `D:/develop/model`；新增可选依赖 pywin32 **312**，安装到该根目录的独立 runtime，未改 Echo `.venv`。`requirements-desktop.txt` 与安装器 `-EnableDesktop` 提供复跑入口。
- 只创建当前进程拥有、随机标题为 `Echo vision acceptance <nonce>` 的可丢弃 Win32 窗口。图像由本地代码生成；捕获后逐像素核对与渲染内容完全一致，才允许送入离线模型。没有抓取完整桌面、业务窗口、聊天记录或 `.env`。
- 测试窗口保留实际收到的 WM_LBUTTONDOWN / WM_LBUTTONUP。完整 runner 的输入事件带随机 dwExtraInfo 标记，必须收到成对标记消息且实际客户区落点与映射点误差不超过 1 像素，才能记为已送达。模型命中另要求原建议和实际点击都落入有效区域。
- 客户区截图、原始合成模型响应、frame/window 引用、输入结果与源码哈希均写入忽略的 `output/vision-benchmark/`。Computer Use 仅观察自有窗口外观，不代替 Echo 输入执行器。

## 授权和配置边界

原桌面包初始化会间接导入业务 config/dotenv。现将轻量导出改为惰性加载、RuntimeMode 提到无配置 I/O 的共享模块；input/leases 支持显式 ControlSettings。未传独立设置的生产调用继续使用实时业务 config，包括原总开关，已有公开导入仍兼容。

基准必须显式 `--allow-own-window-clicks`，才会创建可派发输入的测试。此 CLI 授权仅针对自建窗口，使用既有 **ControlLeaseStore / WindowsDesktopInputAdapter / SendInput**：owner、PID、HWND、随机标题、前景、物理几何、DPI、帧 SHA256 均绑定，单个 lease 只允许一次左键 click，30 秒有效，禁止文本输入和键盘动作。每次派发前再次核验帧、窗口和落点遮挡；用户失焦或取消后停止测试，不重新夺回焦点继续下一项。强制释放已持有鼠标键不依赖旧帧仍有效，避免取消或部分派发时无法释放。

报告保存 lease_scope、请求动作、物理落点和实际窗口消息。r1/r2 的旧格式部分字段较少，KV 本轮完整格式含上述字段；各文件保留运行时源码哈希，不覆盖旧记录。实际两种模型 runner 和当前代码的真实 Win32 集成测试均确认未导入 production config/dotenv。

## 测试分组和结果

1. 几何组沿用原来的 **10 个夹具**：首/末像素、小点、resize、crop、letterbox、相对坐标、grid1000、padding、无目标。8 项实际点击均由窗口消息确认；padding 拒绝、无目标不派发，二者符合预期。变换使用原来声明的像素中心端点约定，不把夹具预测算成模型输出；`negative-monitor` 夹具本次映射到真实正原点窗口，不能据其名称声称负原点已覆盖。
2. KV 同时执行 manifest 中原始的 **edge-pair / crop-and-monitor** 两个两步几何序列，全部实际派发并收到消息。单屏上的第二个序列仍只证明单屏流程，不能算跨屏成功。
3. 模型组另生成 **10 个窗口画面**，含中心、四角、边缘及 24×24 小目标，不属于冻结静态集。KV 和 NF4 的这 10 张实际捕获图 SHA256 逐项一致。只有模型自行返回建议后才进入授权执行；模型不能取得 oracle 坐标。
4. 两个额外模型 click-only 序列各计划两步：每步重新呈现目标、捕获、推理、授权和验证窗口消息。失败不补算成功；模型越界无输入，后续步骤仍保留在计划分母。

| 部署 | 几何案例 | 原始几何序列 | 模型定位 | 额外模型序列 | runner 结果 |
| --- | --- | --- | --- | --- | --- |
| UI-TARS NF4 r2 | 10/10（8 派发、2 预期不派发） | r2 未包含，后由 KV 验证 | **7/10** | **1/2** | debug_failed |
| KV-Ground BF16 | 10/10（8 派发、2 预期不派发） | **2/2** | **10/10** | **2/2** | coverage_incomplete |

NF4 失败的具体证据：右上模型输出 `(653,32)`、右下 `(650,445)`，实际 processor 为 **644×476**，两项均按既定绝对坐标协议拒绝，未做 clamp/换坐标系；24×24 小目标建议还原为约 `(320,266)`，实际派发准确到该点但落在目标之外，记 miss。其余 7 项命中。右下越界也导致第一个模型序列第二步失败，第二个序列两步完成。小目标没有 TARGET 文字标签，作为这一调试布局的失败保留，不将其单独推广为正式小目标能力结论。

UI 首次 r1 未在解析失败前保留原始输出；已修正为先保留合成响应/metrics，再做解析，回归验证先红后绿。r2 以相同画面独立复跑，仍为 7/10、1/2，原始 r1 报告保留，没有回填或删除失败。核对 [固定官方坐标教程](https://github.com/bytedance/UI-TARS/blob/582f3a7ea5d285ee8ed9e2e84048d1ab01453c49/README_coordinates.md) 后沿用 processor 图像绝对坐标映射，没有为提高命中率猜测另一套坐标语义。

KV 计数为 8 个几何点击 + 4 个几何序列点击 + 10 个模型点击 + 4 个模型序列点击：**26 次 SendInput 批次，78 个成功插入事件**（每批 move/down/up），均有对应的自有窗口消息。UI r2 为 **19 次 / 57 个事件**：8 几何 + 8 有效坐标的模型点击（其中 1 miss）+ 3 模型序列点击；两次定位越界和一次序列越界未派发。次数与命中率分别统计。

### 本轮时延与限制

10 个定位请求的 model `inference_total_ms`，保留所有返回请求，包括解析越界和 miss：

| 部署 | 10 请求中位 | 最小 / 最大 |
| --- | ---: | ---: |
| UI NF4 r2 | 3962.589 ms | 3667.303 / 4830.024 ms |
| KV BF16 | 26167.6435 ms | 25165.003 / 28001.987 ms |

这里不是同一输入的 warm 测量，也不是正式 P95；不与 2.3 的中心调试图耗时混算。图文布局、原生提示词、token 数、精度不同，背景应用没有固定；KV 运行中 GPU 空闲快照一度约 406 MiB，未据此推断 OOM 或 CPU offload。该表只反映本次实际部署运行，不确定最终架构排名。NF4 的快不能抵消这里的定位失败，KV 的命中也不能抵消当前时延成本。Qwen 本轮未运行真实窗口组，不能用先前连通性或合成图成绩补记。

## 回归与复跑

- **86 项 benchmark 单元测试通过**，含独立配置无 dotenv 导入、帧变更/失焦/几何/过期/取消、foreign window、lease 重放、不同 DPI 的覆盖口径、无授权不创建输出、用户失焦后不移动/激活窗口和非法模型输出证据保留。
- 相关桌面回归运行 **80 项，79 通过、1 跳过**，覆盖单步/连续控制、原生边界与执行授权；没有把跳过的可选环境项计为真机验证。
- 当前代码的显式 Win32 集成回归 **1 项通过**：自有窗口真实 click 消息、同帧重放拒绝、画面变更拒绝、取消后无新增输入，最终窗口关闭；不加载模型、不读取业务配置。
- 独立 runtime `pip check` 通过，安装脚本 AST 无错误。源码、依赖、窗口和报告边界分别检查；正式静态集仍未生成。

```powershell
# 按需补可选依赖，安装到 D:/develop/model 的独立环境：
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/setup-vision-inference.ps1 -EnableDesktop
# 只读显示器枚举，不创建窗口/捕获图像/派发输入：
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark desktop-inventory --output output/vision-benchmark/desktop-inventory-NEW.json
# 仅预览自建窗口，最多 120 秒；不会加载模型或点击：
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark desktop --deployment vision_benchmark/deployment.kv.example.json --output output/vision-benchmark/desktop-preview-NEW --preview-seconds 60
# 完整窗口测试，目录必须选新名字；不会接管其他窗口：
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark desktop --deployment vision_benchmark/deployment.kv.example.json --output output/vision-benchmark/desktop-kv-NEW --allow-own-window-clicks
# 真实 Win32 回归，只有显式开关才执行：
$env:ECHO_VISION_DESKTOP_TEST='1'
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_desktop_integration.py' -v
```

单屏完整 runner 返回 exit=1：KV 是覆盖缺口，UI 是实际 debug_failed，不能为了让命令变绿而隐藏失败。关闭窗口或按 Esc 可取消；失焦也会停止后续测试。新测试始终写新目录，不覆盖此前 evidence。

证据根目录：`output/vision-benchmark/desktop-single-20261021-r1/`、`desktop-single-20261021-r2/`、`desktop-kv-single-20261021-r1/`，每个含 report.json 与自己的 PNG。另有 `desktop-inventory-20261021.json`、`desktop-unit-20261021.log`、`desktop-regression-20261021.log`、`desktop-native-integration-20261021.log`。收尾重新核对 UI r2 的 **43 张**与 KV 的 **54 张**截图，全部匹配报告 SHA256；19 + 26 次实际点击均有成对窗口消息证据。CIM 无残留 benchmark Python 进程，Computer Use 枚举无残留专用测试窗口；OpenSpec strict validate 和 git diff --check 均通过。后续接入第二台不同 DPI 显示器后需真实补测，现有模拟测试不能替代。
