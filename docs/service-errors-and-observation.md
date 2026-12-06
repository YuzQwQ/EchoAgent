# 服务错误与观察状态

阶段四，2026-10-17；覆盖任务 6.1–6.4。

## 错误协议与重试

LLM/Vision/TTS 失败抛出 ServiceError，成功仍返回原有文本或音频。错误仅携带固定公开文案，不透传供应商正文、请求内容或凭据。例如 WS：

```json
{"type":"error","service":"llm","error_type":"timeout","message":"服务请求超时，请稍后重试。","content":"服务请求超时，请稍后重试。","retryable":false,"partial":true,"attempts":1}
```

`retryable` 表示该错误可恢复性，不能理解为整轮可以自动重放；已输出部分文本时始终为 false。`attempts` 是应用层尝试数，最多 3。连接/超时、408、429、5xx 可退避重试，间隔 0.25/0.5 秒；鉴权、参数、无效响应及未知异常不重试。LLM/Vision 的 OpenAI SDK 显式 `max_retries=0`，避免嵌套重试。流式创建及首文本前的迭代错误可重试，输出后不重试。工具执行不会随模型请求重试而重放，视觉 grounding 的纯模型请求也沿用有限重试。

失败通过 error/trace 传输，无成功 done，不写入完整或部分助手回复；前端保留已显示部分、结束生成状态并增加系统错误说明。真实用户输入、成功识别的图片描述，以及已经执行的工具副作用不回滚。后台任务变成 failed，保留服务错误类型；摘要保留原有失败不提交契约。

视觉描述里的 `error`、`失败`、`API Key` 都是合法内容。观察通过异常/ObservationResult 判断失败，文件/窗口等旧文本工具只认明确的开头失败封装，不再扫描整段结果。TypeError 不触发第二次视觉调用；旧测试/内部适配器缺 previous_context 参数时预先检查签名，避免重放。

## 语音降级

TTS 只使用配置的 edge 或 gpt-sovits，不自动切换供应商。失败发送 `warning` 与 `tts_error`，界面显示可关闭提示并记录系统消息；文字继续。一次语音失败后跳过本轮其余合成，下一轮可重试。应用层同供应商最多尝试三次，仅瞬时错误可重试；Edge 库内部的 403 握手恢复逻辑保留，不把应用层次数宣称为精确网络连接次数。

文字生成结束后立即发送 done，语音可继续完成。新手动请求和断连会取消旧语音任务，新助手轮重置音频序号。队列最多 32 项并预留结束哨兵；积压时一次告警，省略后续语音，保留此前连续序号，文字不等待合成。告警不遮挡观察来源与停止按钮。合成失败不阻止文字；已开始播放的音频或已执行动作不提供事务回滚。

## 健康信息与客户端生命周期

`GET /health` 的 status 仍表示服务器可响应，新增 capabilities：chat/vision/knowledge/tts 分别报告 configured、ready、unavailable 或 degraded 及固定 reason。configured 只表示本地已配置，没有探测供应商连通性。知识 chunks/embeddings 缺失报告 empty_index；初始化异常报告 initialization_failed，可用聊天仍启动。可选视觉初始化失败也有降级状态。TTS 报告所选 provider 与 automatic_fallback=false；最近服务失败可报告 degraded。

WS 与 Agent 工具共享 Agent 的无会话视觉客户端；配置重建前及 Agent shutdown 尽力关闭旧客户端。独立创建的窗口观察工具在调用结束关闭自有客户端，不关闭注入的共享实例。网络中的线程仍按已有协作取消契约处理，关闭不保证强制终止供应商计算。

## 观察 owner、来源及去抖

每条 WS 连接拥有独立 ObserverState，隔离预算、上一成功描述和活动上下文。同 owner/source 的下一帧传入最多 1000 字符的上一成功描述；失败、坏 JSON 或过时帧不更新。来源标识、场景名或视觉客户端改变时重置上下文；预算仍属于连接，换源/停止不绕过发言额度。主动交互只重置本连接的预算。

前端每次启动生成来源/代次标识，停止或撤销发送 observer_reset。独立 reader 即时处理 reset，清除上下文、使在途结果失效，并通过队列 epoch 丢弃已排队旧帧；断连也清理。没有 source_id 的旧客户端按类型/标题/场景区分，若希望停止后重新启动同一来源不保留旧上下文，应发送 observer_reset。主聊天与 L0/L1 仍是原有单用户共享记忆，不提供租户隔离；上一帧不从共享 L0 提取。

当前源码没有 `/observe` HTTP 路由，本阶段不新增它，HTTP 回归验证 404。WS 只使用前端去抖，后端不再次过滤已选帧；独立 Python 调用可显式开启 ObserverChangeDetector。公共尺寸、阈值与时间量集中于 shared/observer-policy.json，部署后端时保留该文件。前端稀疏色彩采样和后端灰度/模糊算法各自保留，不承诺逐像素等价。

独立 detector 的坏图/空图抛 invalid_image，缺 OpenCV 则 decoder_unavailable，均不触发模型。真实 160×90 PNG 测试覆盖同帧、单像素微变、整帧剧变和坏图。General 与无游戏上下文使用同一模板；Terraria 保留 HP/Boss/事件规则，其他游戏复用通用模板加游戏约束。
