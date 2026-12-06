# 交互人工审核工作台验收

日期：2026-11-14。用户要求更清晰的人工审核页面。新增 `review_workbench.py`、自包含 `review_workbench.html` 模板与 `corpus-workbench` CLI，生成原集合目录下的新页 `review-workbench.html`，未覆盖原静态页或任何复核决定。

功能：中文分类任务/检查要点、原始英文指令和rubric、65案例侧栏/关键词/类型/状态筛选、单例与配对截图、标注开关和原图放大、四项检查与审核说明、通过/需修改/待确认、逐集合hash隔离的浏览器自动保存、进度导入/备份、符合原corpus-review契约的最终JSON导出。复核者/说明/检查项不全或任意案例未通过时，最终导出按钮禁用；修改已通过案例的说明或检查项会要求重新提交通过。

导入需校验集合及逐图/标注hash，先整体验证再替换，失败不改当前进度。页面不调用模型或派发输入，不自动批准或批量勾选，浏览器存储失败时提示备份。下载保存到浏览器指定位置，不直接覆盖磁盘上的复核文件。自包含页面无需外部网络依赖；本次本机服务仅绑定127.0.0.1:8846，目录限定为该集合目录。

验证：完整 **177项Python基准测试通过**，新增 **6项隔离DOM交互测试通过**，OpenSpec strict validate与diff检查通过。新增Python测试验证输出不覆盖、源决定保留、坏绑定/额外契约字段拒绝和脚本闭合注入转义。DOM测试只使用临时生成的UNIT TEST集合与内存存储，覆盖未审批默认、通过门槛、编辑后重新审核、自动保存/恢复、待修改/待确认、进度备份绑定、完整最终导出、错集合拒绝、空复核者时禁止最终导出但保留已有进度。

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_vision_benchmark*.py' -q
node --test tests/test_review_workbench.cjs
```

实际浏览器已显示新版工作台，并查看l1-09的前后画面对照；没有替用户勾选或通过案例。截图：`output/vision-benchmark/review-workbench-20261114.png`。基准日志：`output/vision-benchmark/review-workbench-tests-20261114.log`。

最终重新核对原集合hash仍为 `08253d03dbcdcf14cb9c397ad6f420811bdada2c303cf5e4b6ea36df269c7221`，原 `review-completed.json` 仍0/65批准。3.1及正式准入条件未改变，总体仍11/22。使用说明已更新至 `docs/vision-native-corpus-review-checklist.md` 和 `docs/vision-native-corpus.md`。
