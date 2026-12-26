# CHAT-01 V1.5.2 · 授权范围与脱敏交接（scope-redaction）

- **包号**：A2 · CHAT-01 真实回答卡片与证据权限（P0 · 第 1 批）
- **分支 / 基线**：`feat/v152-a2` / `origin/main` = `31f910ee`
- **协议版本**：`chat01-card/v2`（旧消息 / 旧样本缺省为 `chat01-card/v1`）
- **交接对象**：A3（CHAT-02 下钻/收藏/报告）、A5（INT-03 融合评测）、D3（OPS-01 反馈与重放）
- **关联夹具**：`deliverables/card-fixtures.json`

## 1. 授权范围口径（唯一事实源 = 服务端 DB 身份）

| 规则 | 实现 | 证据 |
|---|---|---|
| 授权组织**只从 DB 身份派生**（`users` / `user_organizations`），不信任 `X-User-*` 请求头、**不信任客户端 `orgs`/`suppliers` 参数** | `backend/app/services/answer_scope.py::resolveAuthorizedOrganizations`（复用 `ai_application_resolution.resolveIdentity`） | 集成测试 `test_tampered_org_filter_cannot_expand_scope` / `test_server_derived_scope_grants_all_authorized_orgs_by_default` |
| 用户筛选与授权范围**求交**：请求的组织必须**全部**在授权组织内 | `intersectRequestedOrganizations`（样本端点与真实查询引擎共用） | 单元 `test_scope_intersection_*`；集成 403 负例；既有 `test_v14_p108_runtime.py` 越权 403 |
| 越界请求 ⇒ **403 `ORGANIZATION_OUT_OF_SCOPE`**（与 INT-04 真实查询引擎同码），响应不含行 / 合计 / 图表 | `answer_scope.py` + 领域异常处理器 | 集成 `test_tampered_org_filter_cannot_expand_scope`（检查 `PO01` / `140` / `80` 均不出现） |
| 未传组织筛选 ⇒ 使用**全部授权组织**（不是默认组织 `A`） | `intersectRequestedOrganizations` 空请求分支 | 集成 `test_server_derived_scope_grants_all_authorized_orgs_by_default`（A+B 身份 ⇒ 140） |
| 无授权组织 ⇒ **200 EMPTY / `NO_AUTHORIZED_SCOPE`**（无指标、无行、无图）；**不回落默认组织** | `answer_sample_service._emptyScopeProcurementCard` | 集成 `test_no_authorized_org_returns_empty_without_leak`；单元 `test_empty_owned_scope_returns_empty_card_without_falling_back_to_org_a` |
| 供应商筛选只是**用户筛选**（只能收窄，不能扩大组织范围）；空白/重复/超长/超量被清洗或 422 | `normalizeListFilter`（上限 20 个 / 每个 64 字符） | 集成 `test_supplier_filter_only_narrows_within_derived_scope`；单元 `test_supplier_filter_is_cleaned_and_bounded` |
| 真实查询引擎同一口径（`_resolveOrganizations` 改调 `intersectRequestedOrganizations`） | `backend/app/services/ai_application_query.py` | 既有 `test_v14_p108_runtime.py` 越权 403（回归） |

### 1.1 测试身份矩阵（隔离库）

| 身份（`X-User-Id`） | 角色 | DB 组织 | 预期范围 |
|---|---|---|---|
| `orch-admin`（既有 `ADMIN_HEADERS`） | admin | A | A = 2 行 60 件 |
| `chat01-ab` | analyst | A, B | A+B = 3 行 140 件 |
| `chat01-a` | analyst | A | A = 60 件；请求 B / A,B ⇒ 403 |
| `chat01-none` | viewer | 无 | EMPTY `NO_AUTHORIZED_SCOPE`（空卡、无指标） |

> 角色只影响授权应用的角色策略；**组织范围始终按 DB 组织**，`admin` 不绕过组织范围。

## 2. 样本面与真实面隔离

| 面 | 端点 / 字段 | 开关 | 授权输入 | 说明 |
|---|---|---|---|---|
| 样本（演练） | `GET /api/v1/answer-samples/{capabilities,procurement,production}` | `ENABLE_ANSWER_SAMPLES` 默认 **false** ⇒ 数据端点 404 | 仍走服务端 DB 身份派生（见 §1） | 合成数据（D1–D7 / 生产双行），**不得替代真实应用**；不是已核定业务口径 |
| 真实（消费契约） | 聊天响应 / SSE done 的 `answerCard` 或 `applicationRun`（`chat01-card/v2`）；历史回放同名字段 | 不新增开关 | `applicationRun.result.organizationCodes`（服务端有效范围） | 前端 `utils/answerRunCard.ts` / `utils/answerCardMessage.ts` 归一化；缺字段/越界显式降级或拒绝 |

- **样本抽屉**：#305 的「默认收起的抽屉」原样保留（`AnswerSamplePanel` 入口按钮 + Drawer `forceRender`），未重写交互；新增测试断言默认关闭、点击才展开。
- **关闭样本仍可展示真实消息**：`ENABLE_ANSWER_SAMPLES=false` 时 `AnswerSamplePanel` 返回 `null`，`MessageItem` 仍按 `answerCard` / `applicationRun` / 旧字段渲染回答卡片；组件测试 `样本面板关闭时，真实消息仍展示回答卡片`。
- **真实运行字段（A1 → A2 消费）**：
  - 首选 `answerCard`：服务端组装好的 `chat01-card/v2` 卡片载荷（见 `card-fixtures.json.canonicalCard`）；
  - 备选 `applicationRun`：INT-04 `AiApplicationRun` 读模型（`runId` / `executionId` / `status` / `result`），前端按 `result.kind` 映射（`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`）；
  - 历史回放：需 A1 把同字段落库并在 `GET /api/v1/sessions/{sessionId}/messages` 返回（当前 `chatStore.toChatMessage` 已兼容透传）；未返回 ⇒ 旧消息降级路径（见 §3）。

## 3. 脱敏与降级规则（无泄露）

| 情形 | 判定 | 呈现 / 响应 | 测试 |
|---|---|---|---|
| 行含授权范围外组织（`row.orgCode ∉ organizationCodes`）或 `filters.organizationCodes` 越界 | `SCOPE_VIOLATION` | 卡片 `UNAVAILABLE`；**行 / 合计 / 图表 / 引用全部清空**（不泄露任何数量或原文） | `answerRunCard.test.ts` · `真实运行越界范围…`；集成越权 403 |
| 服务端未给 `organizationCodes` | `SCOPE_MISSING` | 卡片 `UNAVAILABLE`；不展示数据 | `answerRunCard.test.ts` |
| 服务端授权组织为空（且无行） | `NO_AUTHORIZED_SCOPE` | 卡片 `EMPTY`；空指标 / 空行 | 单元 + 集成 |
| 运行未成功（`status !== SUCCEEDED`） | `RUN_<STATUS>` | 卡片 `UNAVAILABLE`；不展示结果 | `answerRunCard.test.ts` |
| 运行结果缺失 / 格式不识别 | `RUN_RESULT_MISSING` / `UNSUPPORTED_RESULT_KIND` | 卡片 `UNAVAILABLE`；渲染层不伪造成功 | `answerRunCard.test.ts` |
| 缺核心指标（`overdueLines`/`overdueQty`/`numerator`/`denominator`/`value`） | `METRICS_MISSING` | 卡片 `UNAVAILABLE`，不把未知写成 0 | `answerRunCard.test.ts` |
| 行集缺失但指标存在 | 保留服务端 `total` / 指标 + `degraded` | `degradationReasons` 含 `ROWS_MISSING`；不由行重算总量 | `answerRunCard.test.ts` · `总量来自服务端字段…` |
| 服务端降级原因 / 模型不可用 | `degraded=true` | 保留服务端数据，顶层显示显式降级横幅（原因码原样） | 组件测试 `真实运行降级…`；`degradedLlm` 夹具 |
| 旧消息（有引用 / 执行号 / KPI，但缺真实运行字段） | `REAL_RUN_FIELDS_MISSING` | 卡片仍可读，**显式降级标记**；不冒充完整回答 | `answerRunCard.test.ts` · `旧字段消息…` |
| 旧纯文本（无任何可展示内容） | 返回 `null` | 原文本照常渲染，**不套空卡** | 既有组件测试 + `answerRunCard.test.ts` |
| 引用失权（重新打开返回 403） | `evidenceState` 呈现 forbidden | 只显示「该引用已失权…」，**不出现正文/摘要**；获准的答案正文保留 | 组件测试 `引用失权后点击：保留已获准的正文…` |
| 附件不可用（超时/失败） | 403/401 ⇒ forbidden；408/504 ⇒ timeout；其它 ⇒ error | 分类提示，不展示引用内容；答案文本保留 | 既有 `AnswerEvidencePanel.classifyEvidenceError` + 新增正文保留断言 |
| 反馈关联 | `executionId` 非空才显示入口；服务端落库 `answer_feedback`，`actor` 服务端派生，客户端自报 ⇒ 422 | 反馈挂原执行，不复制回答正文 | 既有后端集成 4 例 + 前端反馈测试 |
| 重试去重 / 旧流隔离 | `retryMessage` 移除失败轮次后原位重发一次；`streamGen` 代次锁丢弃旧流迟到帧 | 一次重试只出现一张卡片；不重复用户问题；旧流不覆盖新卡片 | 组件测试 `错误后重试一次…`；既有 `旧流后到的结果不覆盖新卡片` |

### 3.1 前端归一化顺序（系统边界）

`answerCardFromChatMessage(message)`：
1. `message.answerCard` → `normalizeAnswerCard`（协议字段默认：`protocolVersion=chat01-card/v1`、`degraded=false`、`runId=null`）；
2. `message.applicationRun` → `answerCardFromApplicationRun`（`chat01-card/v2`，仅信 `result.organizationCodes`）；
3. 旧字段合成（KPI / 引用 / 查询计划 / 执行号）⇒ `state=READY` 但 `degraded=true` + `REAL_RUN_FIELDS_MISSING`；
4. 无内容 ⇒ `null`。

**卡片不自行重算**：所有数字逐字取服务端字段；`total` 取 `overdueLines`/`total`，`completionRate` 取 `value`，不由 `rows` 求和或平均。必填缺失 ⇒ `UNAVAILABLE`（不当成功）。

## 4. 拒绝样例与回执

| 编号 | 场景 | 预期 | 可复跑入口 |
|---|---|---|---|
| R1 | 仅授权 A 的账号请求 `orgs=A,B` / `orgs=B`（样本端点） | 403 `ORGANIZATION_OUT_OF_SCOPE`，无 `PO01`/`140`/`80` | `backend/app/tests/integration/test_v15_chat_01_answer_samples.py::test_tampered_org_filter_cannot_expand_scope` |
| R2 | 仅授权 A 的账号传 `suppliers=甲` | 只返回 A 范围 1 行 30 件，不含 B 的 80 | 同文件 `test_supplier_filter_only_narrows_within_derived_scope` |
| R3 | 无授权组织账号 | 200 `EMPTY` / `NO_AUTHORIZED_SCOPE`，无指标/行 | 同文件 `test_no_authorized_org_returns_empty_without_leak` |
| R4 | 真实运行结果含范围外行 | 卡片 `UNAVAILABLE` / `SCOPE_VIOLATION`，行/合计/图/引用全空 | `frontend/src/tests/answerRunCard.test.ts` + `v15_chat_01.test.tsx` |
| R5 | 真实运行缺授权范围 | 卡片 `UNAVAILABLE` / `SCOPE_MISSING` | `frontend/src/tests/answerRunCard.test.ts` |
| R6 | 引用重新鉴权 403 | 只显示已失权，不显示摘要；正文保留 | `frontend/src/pages/__tests__/v15_chat_01.test.tsx` |
| R7 | 错误后重试 + 旧流迟到 | 只 1 张卡、1 个助手消息；旧流不覆盖 | 同文件 C06 新增用例 |

### 4.1 下游接收与回执状态

| 接收方 | 交付物 | 消费要点 | 回执 |
|---|---|---|---|
| **A3 · CHAT-02**（下钻/收藏/报告） | `card-fixtures.json`、本文件 | 用 `scope.organizationCodes` / `filters` / `rows` / `total` / `runId` / `executionId` 对齐下钻与历史重开；`runId`/`executionId` 作为跨系统追踪键；拒绝样例 R1/R4 作为收藏/报告复算前的范围负例；缺 `analysisTarget` 仍按 CHAT-02 自身诊断 | **待接收**（A3 第 2 批；协作方未就绪，先完成本包独立验证） |
| **A5 · INT-03**（融合评测/退化裁决） | `card-fixtures.json`、本文件 | `degraded` + `degradationReasons`（含 `LLM_UNAVAILABLE` / `SOURCE_STALE` / `REAL_RUN_FIELDS_MISSING`）是评测退化判据；失败/降级不得计为成功；`runId`/`executionId` 关联同题运行；R6 引用撤权作为 J04 负例之一 | **待接收**（A5 第 3 批；先交 J04） |
| **D3 · OPS-01**（运营统计/反馈/重放） | `card-fixtures.json`、本文件 | 反馈键 = `executionId`（服务端落库 `answer_feedback.execution_id`）；`runId` 作运行映射；`degraded`/`degradationReasons` 作为显式降级原因（替代仅凭缺发布号推断）；R1/R4/R6 作为权限/脱敏回归样例 | **待接收**（D3 第 2 批；协作方未就绪） |

## 5. 当前可用范围与待验（不降级验收标准）

| 能力 | 当前状态 | 复跑条件 / 责任方 |
|---|---|---|
| 样本端点服务端派生授权 + 求交 + 拒绝/空卡 | **已实现并验证（隔离库）** | 本包集成/单元测试 |
| 真实运行消费契约（`answerCard` / `applicationRun` 归一化 + 降级 + 范围校验） | **已实现并验证（前端契约测试 + 夹具）** | A1 交付 `run-contract.json` 并在聊天响应 / 历史回放提供字段后联调 |
| 真实路径（A1 数据、D1 撤权身份、C1 文档版本）端到端 | **待验** | A1 字段 + D1 撤权身份 + C1 版本契约到位后，以同一 `runId`/`executionId` 重跑 C05/C09 |
| 浏览器走查（/chat 普通→采购→打开证据→撤权→刷新回看、窄屏/键盘） | **待验** | 起前后端隔离环境后按任务书 T05 手工/浏览器执行 |
| 生产业务口径（超产/零计划/返工/单位/时区） | **unknown**（未核定） | 生产负责人签署；不得拿演练样本代签 |

> 本文件不对 G1–G5 代签；数值未知一律写 `unknown`。
