# 阶段一验收记录

日期：2026-10-16。基线：`416037b` / v0.8.0。范围：全量风险规划及 F-70、F-75；后续阶段不在本轮实现范围。

## 修正结果

- **F-70**：配置凭据只通过 HTTP 请求头换取短期 WS ticket。HTTP/网络/JSON/工单格式失败均不创建 WebSocket，不把长期 token 降级放进 URL；错误消息不引用原始异常或响应正文。请求超时为 10 秒，重试间隔为 3 秒；断开和新连接会取消并作废旧请求。无凭据配置保持原有直接连接契约，由后端决定是否接受。
- **F-75**：Trace 在入 store 前对已知 access/admin 凭据、URL 编码变体、敏感字段和常见自由文本密钥模式脱敏，然后才截断。递归深度、每层条目、节点和文本预算有上限，循环引用不会导致崩溃。主窗口、复制和分离窗口都消费脱敏结果。
- 真实分离窗口检查发现 Vue 响应式对象触发 IPC `An object could not be cloned`。现改为通过 `windowPayload()` 发送脱敏后的普通 JSON 快照，并补独立快照单测；未提前核销 F-73 的 sender 校验和载荷边界工作。
- 47 个有效 F 编号已全部排序并分配阶段。F-03 的已有锁、F-50 的非持久化契约、F-45 的 Python 全局名解析与 F-81 的 UTF-8 忽略规则等已单独澄清，没有直接照搬原报告结论。

## 失败用例与回归

| 检查 | 结果 / 证据 |
| --- | --- |
| 首批 AgentClient/Trace 新用例先运行旧实现 | 21 失败、6 通过，复现长期 token 回退、迟到请求和自由文本泄漏；日志 `output/remediation-phase1-red.log` |
| 凭据首尾空白及大小写百分号编码补充用例 | 修正前 2 失败、8 通过；日志 `output/remediation-phase1-encoding-red.log`；修正后进入全套回归 |
| `npm test`（frontend） | 8 文件、56 测试全部通过，含鉴权失败、异常响应、超时/重试、断连/替换、脱敏与递归边界 |
| `npm run lint` | 通过，零 warning |
| `npm run build:renderer` | `vue-tsc --noEmit` 与 Vite 构建通过；保留原有第三方非 module script 构建提示 |
| `npm run test:credentials:electron` | 通过：真实 HTTP 凭据请求头、仅 ticket 的真实 WS 握手、403 后不降级且按间隔重试、恢复连接、脱敏展示/复制/分离窗口 |
| `npm run test:launcher:electron` | 通过：开发/本地启动、渲染器 HMR、Python 重载、重启、取消启动与关闭端口释放 |
| `npm run test:electron` | 通过：现有日常窗口及工作台烟测 |
| 本轮新增/修改的 TS 文件定向 Prettier 检查 | 通过；不对既有无关文件进行整体格式化 |
| `openspec validate remediate-risk-register --strict` | 通过 |
| 原报告与修正清单编号检查 | 有效 47 项，编号集合一致，无遗漏或重复 |
| `git diff --check` | 通过 |

最终脱敏正则调整后，重新执行前端 56 项测试、lint、类型检查/构建与凭据 Electron 集成检查，全部通过。业务测试没有使用真实密钥、联网模型或实际键鼠注入；Electron 的 HTTP/WS 服务及凭据均为本地测试夹具，复制检查使用测试页剪贴板替身。界面证据位于忽略目录 `output/remediation-phase1/trace-redacted.png`。

## 边界与后续

- 这是客户端凭据出口修正；没有删除后端供旧客户端使用的兼容鉴权路径。旧服务若缺少工单端点，配置凭据的新客户端将保持断开并重试，需升级后端。
- 脱敏覆盖当前及有限历史配置凭据和常见模式，不是任意秘密识别器；不会改写正常聊天或工具参数。
- 本轮未修改后端运行时。并发摘要、WS 阻塞、采集来源、输入执行、IPC sender 等后续项目保持未完成；F-83 仅完成本阶段证据。
- 下一阶段先补运行时/记忆规范及受控并发失败用例，先修 F-03，再做 F-01，避免将已有摘要竞争扩大。
- 未提交 Git、创建标签或升级版本；整个 OpenSpec 变更仍在进行中，不归档。
