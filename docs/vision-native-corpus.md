# 专用原生控件数据采集与复核

用户选择：**专用测试应用的真实控件画面**。本轮使用独立 Win32 应用的 STATIC、BUTTON、只读 EDIT，采集20个L1、40个L2正例和5个负例。按钮不是PIL绘制图，画面由Windows实际渲染并通过PrintWindow仅捕获自有窗口客户区；PIL仅用于PNG解码、校验和QA拼图。

当前正式候选草稿位于项目根目录下的以下路径。

```text
output/vision-benchmark/native-corpus-20261023-r4/
```

包含 **65个当前画面＋6张配对before＝71张PNG**。65个当前画面像素互不相同，包含工具栏、表单、按行操作、确认面板、导航、小按钮、多个有效按钮、真实遮挡、缺失/禁用目标和对象歧义。数据明确标为 `controlled_native_application`；13个来源组共享控件/布局，不能将65案例视作65独立工作流，不能代表跨应用泛化。

## 查看与复核

推荐先打开同目录 **`review-workbench.html` 交互审核工作台**（本机会话地址 `http://127.0.0.1:8846/review-workbench.html`）。它支持中文任务提示、逐例查看/筛选、原图放大、检查项、说明、通过/需修改/待确认、浏览器自动保存、进度备份与最终JSON导出，详见 [人工复核清单](vision-native-corpus-review-checklist.md)。下列步骤是保留的旧静态页/手动JSON方式；使用新工作台不必手工编辑JSON。

1. 用浏览器打开 `review.html`，逐例查看指令、原图、成对before/current、rubric及框。绿色是有效目标区域，红色是遮挡，蓝色是邻近按钮。
2. 复制 `review-template.json` 到新的 `review-completed.json`，填写具名 `reviewer`；对每个实际检查过的case，填写具体 `notes` 并将 `approved` 改为布尔 true。不要改动hash字段，也不要未经逐例检查批量批准。
3. 检查目标语义、可见有效区域、负例/歧义和多个可接受下一步，确认没有个人数据或旧调试样本复用。所有项批准后才执行 `corpus-review` 导出新候选目录，再用已有 `static-freeze` 冻结。

本轮机器视觉QA已覆盖全部当前画面及6对前后图，并修正了l1-13对待处理数量变化的过度推断。机器QA不代替人工批准；当前 `reviewed_case_count=0`，所有原始 `review` 标记仍为false。遇到错误标注应修正为**新版本**并重新生成绑定hash的复核模板，不能绕过校验手工修改旧证据。

复核文件同时绑定 collection hash、每例完整原始标注hash、当前和before图片hash；更换图片、指令、框或rubric后旧复核失效。`corpus-review` 要求65项齐全、无重复、全部批准且说明非空，输出目录必须是源目录以外的新路径。它不会自动冻结，也不会通过模型准入。

## 命令

在项目根目录运行。采集命令使用安装了 pywin32 的独立推理环境，下例沿用本机模型目录 `D:\develop\model`。校验和复核直接使用项目 `.venv`。

```powershell
# 重新采集必须选择新目录；窗口仅首次激活，失焦后停止，不抢回焦点。
D:/develop/model/echo-vision/runtime/Scripts/python.exe -m vision_benchmark corpus-capture `
  --allow-own-window-capture --output output/vision-benchmark/native-corpus-new

.venv/Scripts/python.exe -m vision_benchmark corpus-check `
  --collection output/vision-benchmark/native-corpus-20261023-r4 `
  --output output/vision-benchmark/native-corpus-20261023-r4/check-new.json

# 完成逐例人工复核后运行；占位的空白模板会被拒绝。
.venv/Scripts/python.exe -m vision_benchmark corpus-review `
  --collection output/vision-benchmark/native-corpus-20261023-r4 `
  --review output/vision-benchmark/native-corpus-20261023-r4/review-completed.json `
  --output output/vision-benchmark/native-corpus-reviewed-v1

# 冻结时显式列出实际使用过的所有模型调试图片目录，可重复传入排除目录。
.venv/Scripts/python.exe -m vision_benchmark static-freeze `
  --dataset output/vision-benchmark/native-corpus-reviewed-v1 `
  --exclude-development output/vision-benchmark/dev-fixtures `
  --exclude-development output/vision-benchmark/desktop-single-20261021-r1 `
  --exclude-development output/vision-benchmark/desktop-single-20261021-r2 `
  --exclude-development output/vision-benchmark/desktop-kv-single-20261021-r1 `
  --output output/vision-benchmark/native-corpus-frozen-v1
```

排除清单只是本机已知示例，必须补全实际使用过的其他调试目录。r1/r2采集中断证据和r3旧标注版本保留，未覆盖；它们是本次采集过程的历史，不冒充已用于训练/调参的模型调试集。

## 捕获边界与证据

窗口为本进程、随机nonce绑定、900×620无边框客户区，控件使用16物理像素Segoe UI。采用无边框窗口使客户区与整窗原点一致，避免现有共享PrintWindow路径的非客户区裁剪差异。采集前后检查PID、HWND、窗口类/标题、前景、客户区、DPI以及所有子控件状态；按GetWindowRect＋ScreenToClient实测坐标产生草稿框，不把请求layout直接当实际结果。

真实遮挡通过子STATIC覆盖按钮，几何标注对目标框减去遮挡区域。原生控件存在和框正确并不证明实际点击成功，本轮不发送任何键鼠输入、不使用执行授权、不测试业务文件操作。用户失焦、Esc、关闭、几何改变或UI线程异常都停止；只清理自有窗口、字体和子控件，不能接着捕获其他应用。

`collection.json` 绑定全部PNG文件/像素hash、逐帧窗口/控件实测记录、单调时钟采集起止、DPI/平台、场景定义及代码hash、捕获/复核计数。`capture-progress.json` 是原子检查点，中断和清理失败不会变成完整采集。`check.json`、`verification.json` 和 `machine-qa.json` 记录当前校验与机器QA；hash用于复现与完整性，不是人工批准或真实性签名。

3.1仍待逐例人工复核及冻结；3.4仍待真实完整10–15分钟观察流和模型运行。2.4跨屏、混合DPI和负物理原点缺口保留。本轮 `model_calls=0`、`native_input_dispatches=0`、`formal_run_allowed=false`，不生成正式模型分数。
