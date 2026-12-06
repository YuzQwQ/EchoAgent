# 阶段二：专用原生控件采集与待复核数据

日期：2026-10-23。用户明确选择“专用测试应用的真实控件画面”。本轮推进3.1的实际采集和复核工作台，**总体仍11/22**：数据已采集，尚待逐例具名人工复核与冻结，不勾选3.1或3.4。

## 结果与来源

最终目录：`output/vision-benchmark/native-corpus-20261023-r4/`。

- 实际65个当前PNG：20 L1、40 L2正例、5负例；6张配对before，共71张PNG。全部当前图像素不同。
- 原生控件由Windows绘制：STATIC、BUTTON、只读EDIT；专用自有900×620客户区窗口，96 DPI，本机单屏。没有使用PIL按钮绘制图冒充原生控件。
- 13个来源组：状态/错误、配对状态、多面板、8类定位布局、缺失和歧义。来源为 `controlled_native_application`；六复杂场景使用不同工作项/故障文本，但共用布局，不能当作65个独立应用或独立工作流。
- 保存PNG文件/像素hash、场景定义/代码hash、逐帧窗口/控件实测几何、DPI、平台和单调时钟起止。集合hash为 `08253d03dbcdcf14cb9c397ad6f420811bdada2c303cf5e4b6ea36df269c7221`。
- `review.html` 展示所有原图、before/current、指令、rubric与框；`review-template.json` 初始全部未批准，绑定集合/完整标注/当前与before图片hash。

原生应用没有网络或真实文件操作处理器，场景由自身内部状态更新；整个采集过程 **0模型调用、0输入派发**。退出后自有窗口和资源已关闭。没有更改业务捕获器、模型部署、Windows权限或Git提交。

## 代码与边界

`corpus_catalog.py` 为独立场景目录；`native_corpus_window.py` 为真实Win32应用；`corpus.py` 为采集、实测几何标注、完整性检查和显式复核导出。CLI增加 `corpus-capture / corpus-check / corpus-review`。命令和复核步骤见 `docs/vision-native-corpus.md`。

仅首次激活自有nonce窗口，失焦后永久取消；捕获前后核对本进程PID、窗口类/标题、前景、客户区/DPI和控件状态。坐标来自GetWindowRect＋ScreenToClient实测，遮挡从有效区域扣除。使用无边框窗口，使共享PrintWindow路径的整窗与客户区坐标一致。子控件存在与几何正确不代表已经实测点击，本轮没有调用输入执行器。

所有原始case的review仍为false。复核导出必须65项齐全、无重复、全部批准、说明与具名reviewer非空，并核对集合、标注、当前和before图片hash；成功导出也只得到未冻结候选，不能解除模型准入。原始模板提交复核以及原始草稿直接冻结均已实际测试拒绝，未生成输出目录。

## 验证

新增 **22项单测**、完整 **169项基准测试通过**：场景数/配对数、实测框而非layout、多遮挡精确像素集合、隐藏/禁用/非按钮目标拒绝、无显式采集flag不落盘、复核hash绑定、未批准/空说明/重复case、图片和标注篡改、输出不覆盖、HTML转义等。绘制的单测假数据明确标注UNIT TEST FIXTURE，与71张实际原生PNG隔离。

另有 **1项显式真实Win32集成通过**：原生child HWND/类、客户区尺寸与像素非空、实测按钮边界、真实遮挡、禁用状态、关闭后HWND消失；新鲜子进程禁止业务config/dotenv和模型导入，未发送输入。普通 `corpus-check` 也以独立进程禁止core/Win32/模型导入和socket连接验证通过。

```powershell
$env:PYTHONPYCACHEPREFIX="$PWD/output/pycache"
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -q
$env:ECHO_VISION_CORPUS_TEST='1'
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m unittest tests.test_vision_corpus_integration -v
```

日志：`output/vision-benchmark/corpus-regression-20261023.log`、`corpus-native-integration-20261023.log`。最终图片、标注、场景定义和源代码hash已重新核对；`window_closed=true`。

## 视觉QA与修正记录

独立代理查看r3全部65个当前画面的contact sheets和6对before/current原图，并放大检查复杂布局、小按钮、遮挡及负例。实际遮挡、有效框和缺失/禁用/歧义负例符合预期，但发现l1-13 rubric把pending 3→1推断为“两项任务已处理”，超出了画面证据。

修正为只陈述待处理数量减少；同时将l1-15..20原先高度重复的故障内容改为六种实际不同工作项/故障文本，重新真实采集r4。对全部PNG重算r3/r4差异，仅六张复杂场景图片改变，其余65PNG完全相同。独立代理逐张检查最终六张原图和对应rubric，确认可读且相符；新集合hash重新绑定，r3原文件未修改。机器视觉QA不代替人工批准，状态仍 **采集65/65，人工复核0/65，冻结0/65**。

早期r1因pywin32 CreateFontIndirect要求LOGFONT对象而中断，已改为实际LOGFONT并真实复测。r2在首例预览后中断（记录RuntimeError），已清理且未继续采集，不据错误类型推断更具体原因；r3与r4快速采集完整成功。中断进度和旧版本保留，未覆盖；最终使用r4。

## 仍需完成

逐例人工复核后才能导出并冻结候选集；不能将机器QA或自动框视为人工批准。3.4真实模型成绩和真实10–15分钟持续观察流尚未执行；2.4跨屏/混合DPI/负物理原点覆盖缺口保留。本轮没有新增依赖或把权重/推理环境写到指定 `D:\develop\model` 以外的位置。
