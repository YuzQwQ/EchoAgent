# 阶段四验收记录

日期：2026-10-17。范围：6.1–6.4，F-04/F-62/F-23/F-22/F-61/F-65/F-63/F-20/F-21/F-64/F-24/F-25，延续 F-83。基线为 v0.8.0 加前序工作区变更，本轮未改 `.env`、升级依赖/版本、调用真实供应商或提交 Git。

## 验收证据

| 检查 | 结果 |
| --- | --- |
| 服务错误先失败 | 新增首批 9 项对旧实现：7 失败、2 错误，复现工具失败静默降级、部分流/视觉错误变文本、内部 TypeError 重复调用、上一帧缺失及坏图继续；`output/phase4-red.log` |
| 前端协议先失败 | warning 未识别、来源标识缺失两个新增用例先失败，再修复；`output/phase4-frontend-red.log` |
| 排队旧帧先失败 | 在模型阻塞时再排一帧并发送 reset，旧队列帧仍被处理，先失败再增加 epoch 作废；`output/phase4-reset-queue-red.log` |
| 慢 TTS 先失败 | 模型结束仍等待 TTS，读取 done 超时；改为独立语音任务与有界队列；`output/phase4-slow-tts-red.log` |
| 模型错误与重试 | 真实 LLMService 加假 SDK：瞬时错误三次内恢复/耗尽、401/403/400 不重试、408/429/503 分类、SDK max_retries=0；首文本前重试，已输出后不重放，stream close、无助手提交；工具请求失败无第二个补全 |
| 视觉错误 | 真实服务异常固定消息，观察和手动图片成功描述可含 error/失败/API Key；内部 TypeError 只调用一次；旧工具成功封装内错误文字不影响结果；视觉失败不加图片记忆 |
| TTS | 同供应商超时至多三次、鉴权一次、未调用备用供应商；一次故障后本轮跳过其余合成；慢 TTS 不延迟文字 done/控制消息，新手动请求取消旧语音；40 段文字在合成阻塞、队列积压时仍完成且仅一次告警 |
| 能力与生命周期 | HTTP health 报告可选知识为空、未探测配置与禁用自动回退；可选 vision/RAG 初始化异常不阻止聊天；shutdown 关闭自有客户端；后台任务 failed 保留服务错误类型 |
| 两帧/owner/source | 实际本地双 WS：首帧不二次过滤，A/B 的 previous_context 隔离，第二帧继承自己上一描述，换源/reset/断连重连清空；reset 在模型阻塞时即时生效，在途与排队帧均不写入 |
| HTTP 契约澄清 | 当前不存在 /observe，POST 实测 404；不按旧报告新增端点。WS 采用前端过滤，独立 Python detector 可 opt-in |
| 真实 PNG | 160×90 同黑帧/单像素微变不触发，整白帧剧变触发；坏图/空图与缺 cv2 明确错误，不调用视觉；共享阈值 JSON，General/无上下文模板相等 |
| 完整后端 | `python -m unittest discover -s tests -q`：300 项，297 通过、3 跳过；`output/phase4-backend.log`。跳过为既有可选项、Windows symlink 权限和默认 opt-in 原生输入，未新增实际键鼠注入 |
| 前端/Node | Vitest 9 文件、67 项通过；窗口策略 7 项通过；`output/phase4-frontend.log`。lint、vue-tsc 与 renderer 构建通过，保留既有第三方 script 非 module 提示 |
| 真实 Electron 错误 UI | loopback WS 注入 warning/error，真实 UI 显示可关闭语音提示、保持文字 streaming，done 后结束；部分模型错误保留部分、停止 caret，无额外成功 done；凭据 headers/ticket-only、鉴权恢复、显示/复制/分离窗脱敏仍通过；`output/phase4-electron-errors.log` |
| 真实 Electron 采集回归 | 窗口桥隔离、恶意 sender、trace 载荷、动作窗及媒体拒绝、选择红/蓝测试窗口实际像素、换源/停止/撤销通过；告警边界不覆盖来源/停止指示；`output/phase4-electron-windows.log` |
| OpenSpec / 差异 | `openspec validate remediate-risk-register --strict` 与 `git diff --check` 通过，任务完成 25/34，剩余第 7–8 组 |

## 产品决策与限制

协议与使用说明见 `docs/service-errors-and-observation.md`。TTS 保持所选供应商，不自动回退；Edge 库内部的 403 握手恢复保持原行为，三次上限指应用层尝试。done 表示文字完成，后续仍可能收到音频或语音告警；新助手轮重置播放器序号。

ServiceError 不替代业务工具的具体授权和窗口输入检查。失败助手文本不写记忆；已接收用户输入、真实成功图像描述与已执行工具副作用不回滚。未知异常默认不自动重试。供应商故障用可控夹具验证，未宣称实际远端供应商可用或所有网络故障已实测。

观察上一帧与预算按连接隔离，主聊天与 L0/L1 仍遵循单用户共享契约，不提供租户隔离。没有 source_id/reset 的旧客户端需要自行明确生命周期。shared/observer-policy.json 需要随后端源码部署；两侧像素算法不宣称等价。3B 多屏/混合 DPI 硬件 pending 保留，不在本阶段核销。

本轮完成阶段四，下一阶段为上下文与能力边界。第 7–8 组保持未勾选，不归档、不自动发布。
