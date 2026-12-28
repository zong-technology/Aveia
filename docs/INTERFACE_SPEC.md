# Aveia × DeskBox 统一通信协议开发规范 V1.0

本文件是 Aveia 的第三套开发规范，与[通用规范](DEVELOPMENT_RULES.md)及[Aveia 专属规范](ECO_SPEC.md)一并执行。V1.0 指本文档版本。协议传输、字段编码、状态转换表及实现细节仍待双方确认。本文中的草案可用于内部设计讨论，双方兼容性尚未验证。

## 实体接口的适用范围

`GET /api/device/v1/display` 是 Aveia 环回只读接口。实验串口 E1/F1 仅用于电子眼显示。[设备通信草案](embodiment/DEVICE_ARCHITECTURE.md)独立版本管理，不扩展 DeskBox 信任范围。双方共享契约未变，真实兼容仍待共同验证。

## 1. 最终目标

Aveia 负责需求理解、记忆、决策及任务调度。DeskBox 负责专业工作、工程辅助及实际任务执行。两个系统各自独立运行，通过标准化通信协议协同工作。

## 2. 强制架构原则

- 双方独立开发、部署、运行及升级。各自管理数据，禁止直接访问或修改对方数据库。
- 双方仅依赖公开的版本化接口及明确的数据契约，禁止依赖对方的内部类和私有实现。
- 支持双向通信和事件通知，保持合理的向后兼容性，并为第三方应用和硬件终端预留扩展能力。

## 3. 接口能力

| 能力 | 责任及约束 |
| --- | --- |
| 服务发现与健康检查 | 识别服务可用性及支持的协议版本 |
| 能力注册与查询 | 能力提供方发布支持的能力及输入要求，调用方查询可用能力 |
| 数据查询 | 仅提供调用方获准访问的数据 |
| 任务创建与执行 | Aveia 申请执行，DeskBox 校验请求后接收任务并返回可追踪的任务标识 |
| 任务取消 | 接受取消请求，返回实际状态，区分收到请求和取消完成 |
| 任务状态与进度 | 通过任务标识查询状态、进度及已知错误 |
| 执行结果反馈 | DeskBox 返回结果或错误，Aveia 验证结果并更新任务状态 |
| 异常与错误 | 提供可处理的错误码和安全的错误描述 |
| 事件订阅与通知 | 授权的订阅方接收关联到任务的状态、进度或结果事件 |
| 身份认证与权限校验 | 服务端独立验证调用方身份及其对能力、资源和操作的权限 |
| 操作审计 | 记录可追踪的请求、审批、权限决策及结果，保护敏感内容 |

## 4. 数据契约

- 为请求、响应、任务、事件及错误定义机器可验证的 Schema。协议至少覆盖协议版本、请求唯一标识、调用方标识、任务标识、能力标识、时间戳、请求参数、任务状态、执行结果、错误码及错误描述。各消息所需字段按其语义定义。
- 支持超时、重试、重复请求处理及任务恢复。超时后应可查明最新任务状态，重复提交或重试不得造成重复执行。恢复时应能查询已受理任务并关联先前结果。
- **草案，待双方确认**。评估把请求追踪标识与幂等标识分开，限定幂等作用域及有效期，同一幂等标识对应不同参数时返回冲突。具体字段名、类型、必填规则、版本协商和错误码目录在协议设计阶段确定。

## 5. 任务状态

统一支持以下状态，明确合法转换与进入条件。表中的转换是**草案，待双方确认**。

| 状态 | 含义 | 可转入状态（草案） |
| --- | --- | --- |
| `pending` | 等待执行 | `running`、`awaiting_approval`、`failed`、`cancelled` |
| `running` | 正在执行 | `awaiting_approval`、`succeeded`、`failed`、`cancelled` |
| `awaiting_approval` | 等待授权 | `pending`、`running`、`failed`、`cancelled` |
| `succeeded` | 执行成功 | 终态 |
| `failed` | 执行失败 | 终态 |
| `cancelled` | 已取消 | 终态 |

仅在实际执行完成且有可验证结果时标记为 `succeeded`。已接收、已排队或仅完成需求分析均不得标记为执行成功。等待授权时须暂停相关操作，授权通过后才可恢复。取消与完成并发、等待授权失败、恢复时重复执行等场景的裁决规则待双方确认。

## 6. 安全与权限

- 对通信对端进行身份认证，并按能力、资源和操作施行最小权限授权。DeskBox 必须独立校验 Aveia 的请求权限，禁止仅凭来源为 Aveia 自动信任。
- 敏感操作须经过审批，权限可撤销，未经授权的远程操作一律拒绝。工业生产系统默认只读。
- 对请求、权限决策及结果进行审计。保护敏感数据，按授权限制传输和访问，审计记录避免泄露密钥和不必要的业务数据。

## 7. 通信技术

优先评估 HTTP/JSON、OpenAPI、JSON Schema 及事件通信机制。根据两个项目实际技术栈与部署约束选择实现方式。传输、认证机制、事件投递语义和端点路径均待双方确认。不得单方面锁定不兼容的技术或修改共享契约。

## 8. 共享规范管理

- 以本文记录约束和当前设计，规划统一的机器可读协议定义、请求与事件示例、契约测试及兼容性说明。双方最终从同一个版本化协议来源获取这些产物。
- 条件成熟时，可共同选择独立的 `ECO-DeskBox-Protocol` 仓库作为协议来源。协议变更须经双方确认，同步更新版本、文档、测试和兼容性说明。

## 9. 当前阶段与接口预留

优先完成接口抽象、数据契约、模拟服务及契约测试。Aveia 和 DeskBox 各自通过独立正式版验收后，再进行真实联合测试。

- **P0 至 P4**。确定 Aveia 运行时及服务边界。本地任务决策通过适配边界委托外部执行。模型、记忆、语音和工具注册仍按 Aveia 自身阶段落地，保持内部接口和共享协议独立演进。
- **P5**。与 DeskBox 共同评审传输和安全边界，定义初版共享 Schema、示例和版本策略；实现模拟服务与适配器，执行契约测试。覆盖成功与失败、非法状态转换、未授权及撤销、数据保护、超时、重复请求、恢复、取消与完成竞态、事件重复和兼容性。
- **P6 至 P7**。P6 分别准备独立正式版验收。双方通过各自验收后，在 P7 验证真实连接、任务和事件链路、权限与恢复行为。

### Aveia 内部接口预留

| 接口 | 契约要求 | 阶段 |
| --- | --- | --- |
| 模型供应商适配 | 接受模型与参数配置，返回推理结果、用量和错误，凭证由安全存储提供 | P1 |
| 记忆管理与检索 | 支持检索、查看、修改、删除和导出，记录来源、时间及可信度 | P2 |
| 语音供应商适配 | 支持实时输入输出、打断及恢复，交互层可切换到文字。Alpha 提供浏览器本机朗读、语音草稿和交替语音对话 | P3 |
| 工具注册与调用 | 描述能力、输入输出及错误，执行前检查授权和必要确认。Alpha 本机已接入新增待办的提议与审批 | P4 |

## 10. 已有接口与协议差异

Aveia Alpha 采用 Python 3.12、FastAPI 与 SQLite。本机 UI 使用 Aveia 自身的 HTTP API 及 NDJSON 流。Alpha 未暴露 DeskBox 端点，不绑定共享协议传输和认证方式。

本机待办使用 `GET/POST /api/tasks`、`PUT/DELETE /api/tasks/{id}` 和 `PATCH /api/tasks/{id}/status`。其中完成时间记录用户的手动标记，DeskBox 任务仍遵循本协议的状态与结果约定。

### Aveia 本机待办提醒

| 接口 | 行为 |
| --- | --- |
| `POST /api/tasks`、`PUT /api/tasks/{id}` | 可设置 `reminder_repeat` 为 `daily` 或 `weekly`，并提供带时区的 `remind_at` 和 IANA `reminder_timezone`。`reminder_repeat: null` 表示单次。旧格式编辑保留相同的开始时间时，现有周期规则保留 |
| `GET /api/tasks` | 提供周期规则、`reminder_paused` 和下一次未来的 `next_reminder_at`。已暂停、已完成或没有下一期时，`next_reminder_at` 为 `null` |
| `GET /api/tasks/reminders`、`GET /api/tasks/reminders/events` | 到期项和 SSE 事件包含实际期次的 `occurrence_at` 和 `occurrence_id`。`remind_at` 仍为设置的开始时间 |
| `PATCH /api/tasks/{id}/reminder` | 接收 `{"action":"pause"}`、`{"action":"resume"}` 或 `{"action":"cancel"}`。取消清除提醒并保留待办。重复相同操作返回当前状态 |
| `POST /api/tasks/{id}/reminder/ack` | 周期提醒须提供当前 `occurrence_id`。确认过期的标识返回 `409`。单次提醒兼容原无请求体用法 |

### Aveia 本机对话工具

以下接口供 Aveia 同源界面使用。共享协议仍按双方评审流程确定。

| 接口 | 行为 |
| --- | --- |
| `GET /api/tools/task-proposals/permission` | 查询 `enabled` 和 `pending_count`。权限默认关闭 |
| `PUT /api/tools/task-proposals/permission` | 接收 `{"enabled":true}` 或 `{"enabled":false}`，返回当前设置、待审批数量及本次 `revoked_count`。关闭时在同一事务撤销全部待审批提议 |
| `POST /api/conversations/{id}/chat` | 可选的 `propose_task: true` 仅对新消息生效。权限关闭时返回 `403`。通过校验并保存后，NDJSON 产生 `task_proposed` 事件，含 `proposal_id` 和 `awaiting_approval` 状态 |
| `GET /api/conversations/{id}/messages` | 相关消息带 `task_proposal`，含 `id`、`details`、`status`、`task_id`、`decided_at`、`revoked`、`expired` 和 `verified`。`details` 使用本机待办输入结构。批量撤销产生 `cancelled` 和 `revoked: true` |
| `GET /api/conversations/{id}/task-proposals/{proposal_id}` | 按会话读回单条提议。待审批满 24 小时后，在读取、决定或权限检查时标记为 `cancelled` 和 `expired: true`。成功回执的 `verified: true` 表示提交前已核对，历史数据不追补核验标记 |
| `PUT /api/conversations/{id}/task-proposals/{proposal_id}` | 请求体为 `{"action":"approve"}` 或 `{"action":"reject"}`。权限开启时可确认，创建后返回 `succeeded` 和待办标识，拒绝后返回 `cancelled`。重复决定返回原结果，反向决定返回 `409` 及当前提议，找不到会话对应的提议返回 `404`。写入或核对失败返回 `503`。断线或 `503` 后先查询回执，仍待审批时可手动重试 |
| `GET /api/status` | 最近 20 条本机审计包括事件、时间和可空的 `proposal_id`。批量撤销产生逐条 `tool.task_revoked` 及汇总 `tool.task_proposals_revoked` |

### Aveia 本机核验计划

供本机同源界面使用，沿用环回检查和 `X-ECO-Request: 1`。权限独立于待办。普通聊天、模型工具和 DeskBox 共享契约不变。

| 接口 | 行为 |
| --- | --- |
| `GET /api/tools/local-plans/permission` | 返回 `enabled`、本次开启的 `revision`（关闭时为 null）、专用目录 `directory` 和 `pending_count` |
| `PUT /api/tools/local-plans/permission` | 接收 `{"enabled":true}` 或 `{"enabled":false}`。关闭后全部待确认项失效，重新开启产生新的修订号 |
| `POST /api/conversations/{id}/local-plans` | 接收 `text` 和当前 `revision`。成功返回 201、`plan_id`、`awaiting_confirmation`、`steps` 和 `expires_in` 秒。此时 `verified` 为 false，尚未读取目标文件 |
| `PUT /api/conversations/{id}/local-plans/{plan_id}` | 拒绝使用 `{"action":"reject"}`。确认按预览顺序提交全部步骤名，例如 `{"action":"approve","steps":["step1","step2"]}`。仅 `state=delivered` 且 `verified=true` 时返回逐步 `evidence`，`results` 始终为空对象 |

语法不匹配、队列已满或另一计划正在执行返回 400。忙时保留原待确认项。修订号失效、预览命中凭证、授权列表不匹配返回 403，授权列表不匹配会消耗计划。未知会话、跨会话、已决定或过期计划返回 404。请求字段不合规返回 422，审计失败返回 503。文件读取、条件核对等执行失败通过回执状态表示，后续步骤标为 `skipped`。确认断线后查看本机审计，禁止依赖自动重放。

### Aveia 本机连续语音

`POST /api/conversations/{id}/chat` 可使用 `voice_turn: true` 标记自动发送的新消息。请求只包含转写文字及常规模型选择。该标记不能与 `propose_task: true` 或 `retry_id` 一起使用。服务端验证模型授权，阻止常见私密线索和已配置模型凭证外发。语音轮次沿用聊天 NDJSON 响应及现有上下文隐私开关，跳过自动记忆动作。

### DeskBox 现状

DeskBox 静态核对基于 `main` 的 `bc9f0ed`。桌面端使用 C# WinForms 和 .NET Framework 4.8，另有 TypeScript Cloudflare Worker。

| 已有实现 | 与统一协议的差异和预留 |
| --- | --- |
| 桌面本地同步提供健康检查、设备配对和记录上拉下推 | 面向设备同步，Aveia 对接需要独立的服务发现、能力契约及调用权限 |
| Worker 的同步与 AI 交换用于已有客户端和云端流程 | 尚未发现可供 Aveia 采用的共享 Schema、统一任务生命周期和取消语义、事件契约或兼容性证据 |
| 桌面端内部工具注册和工作流执行逻辑 | 可由 DeskBox 自己在公开接口后封装。共享客户端只依赖公开能力标识和输入输出契约 |

静态核对用于识别边界。Aveia Alpha 有初步模拟契约测试，完整共享模拟服务与真实兼容性验证尚待实施。[DeskBox 源码基准](https://github.com/zong-technology/DeskBox/tree/bc9f0ed77f87540fbaa51218b59851b0f5f15e1a)

## Alpha Aveia 侧适配预留（草案）

`eco/integrations.py` 提供 Pydantic 请求、任务和事件类型，可导出 JSON Schema 供设计评审。任务合同涵盖提交、查询和取消。DeskBox 适配约定还涵盖发现、身份验证、能力与数据查询、结果、事件读取、授权和审计。类型及操作名为 Aveia 侧内部设计，双方仍需确认传输和线格式。

`tests/test_eco.py` 使用隔离的模拟适配器验证草案模型的状态转换、有效结果、鉴权拒绝、幂等和事件序列化。测试未连接真实 DeskBox。完整模拟服务与契约用例仍按 P5 路线推进。
