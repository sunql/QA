# OPS-01 设计（design）· V1.5.2 第 2 批

## 0. 目标与边界

**目标**（按任务书 Δ / T02–T03）：

1. **显式降级口径**：读取执行侧显式降级原因（A1 `runContract.degradation`），替换
   `semantic_release_id IS NULL` 代理口径；历史无法判断的执行**单列**、**不误报降级**；
2. **同权限导出**：新增 `/api/v1/ops-metrics/export`，复用 `OpsScope`，**下载时重验**身份与范围；
3. **反馈标识与回链**：先发脱敏标识给 B4（`feedback-trace.json`，协议 `ops01-feedback-trace/v1`），
   新增追踪端点（反馈 → 问题 → 原题），反馈处理时按执行号去重（重复提交不重复入队 / 不重复累计）；
4. 保持既有指标去重、零分母、正式分母、开关回退、脱敏与 admin 边界不变。

**不做**：不新增/修改迁移（head 0233 不变）；不新增开关；不改模型配置面（A 线）；不改
GOV-01 表/端点（B4 第 3 批）；不触碰生产 / 业务源 / 外发。

## 1. 显式降级口径（Δ / C02 / C07）

### 1.1 事实来源与字段

`services/ops_metrics/facts.py` 读取 `ai_application_run.result`（只读，新增一列 select）：

```
result.runContract.degradation = { degraded: bool, reasons: string[], known: bool }
```

- `ExplicitDegradation` 解析函数 `explicitDegradation(result)` 返回 `(known, degraded, reasons)`：
  - 缺 `runContract` / `runContract.unknown=true` / `degradation.known != true` ⇒
    `(False, False, ())` = **历史未知**；
  - `known=true` ⇒ `degraded` 与 `reasons` 逐字取自执行侧。
- `ExecutionFact` 新增不可变字段：`degradation_known / degradation_degraded / degradation_reasons`。

### 1.2 分类与指标

- `classifyExecution` 的 `DEGRADED` **只认** `degradation_known and degradation_degraded`
  （优先级仍为 CANCELLED → NO_ANSWER → REJECTED → DEGRADED → ANSWERED → UNKNOWN）。
- 新增指标（写入 `vocabulary.py` SSOT 与 `/dictionary` 下发）：
  - `degradationKnownCount`：有显式降级契约的执行数；
  - `degradationUnknownCount`：缺显式契约的执行数（历史运行 / 非应用执行）——**单列**。
- 执行明细 / 对比快照新增 `degraded`（未知为 `null`）、`degradationKnown`、`degradationReasons`；
  明细与聚合同源，可复算。
- 字典说明更新：不再声称「代理口径会高估」，改为显式口径 + 历史未知单列。

### 1.3 新旧口径差异（`metric-diff.csv`，实测样本）

| 样本 | 旧代理口径 | 新显式口径 |
|---|---|---|
| 应用运行显式 `known=true, degraded=true, reasons=[UNIFIED_QUERY_NOT_BOUND]` | DEGRADED | DEGRADED |
| 应用运行显式 `known=true, degraded=false` | DEGRADED（误报，因缺发布号） | ANSWERED |
| 历史应用运行（无 `runContract`）+ SQL + 缺发布号 | DEGRADED（误报） | ANSWERED + 未知单列 |
| 非应用（chat）执行 + SQL + 缺发布号 | DEGRADED（误报） | ANSWERED + 未知单列 |
| **degradedCount** | **4** | **1**（delta -3） |
| **degradationKnownCount / UnknownCount** | 旧口径无 | **2 / 2** |
| **answeredCount** | 4 | 4 |

## 2. 同权限导出（Δ / C06 / T03 / T04）

- 端点：`GET /api/v1/ops-metrics/export`（与 summary/executions 同组，开关关闭 ⇒ 404）。
- **权限**：`OpsScope.forUser(user)`，与页面同源；admin 全量、非 admin 仅本人；未知身份 fail-closed。
- **下载时重验**：handler 每次调用都从 `getCurrentUser` 重新解析（Bearer 路径查
  `user_sessions` 未吊销 + DB 用户启用 + DB 角色）并重建 `OpsScope`，不缓存页面范围；
  查询参数只能收窄（期间 / 应用 / 版本 / 模型），无扩大用户范围参数。
- **内容**：`buildExecutionCsv(facts)` 与 `executionDetail` 同源（脱敏、含显式降级列），
  `text/csv; charset=utf-8`、`Content-Disposition: attachment`、`Cache-Control: no-store`；
  CSV 行尾 `\n`（避免 CRLF 触发 `git diff --check`）。
- **撤权表现**：admin 撤角色后同一 Bearer 导出范围收窄为本人（`scope,self`）；
  受限用户吊销会话后返回 401 且不交付旧字节。

## 3. 反馈标识与 B4 回链（Δ / T02 / T03 / T07）

### 3.1 追踪端点

`GET /api/v1/ops-feedback/cases/{caseId}/trace`（admin-only，开关关闭 404）：

```jsonc
{
  "protocolVersion": "ops01-feedback-trace/v1",
  "caseId": 1, "state": "ATTRIBUTED",
  "identifiers": {
    "sampleKey": "<题目键=首次反馈执行号>",
    "questionKey": "<同上别名>",
    "feedbackId": 1,
    "executionId": "<执行号>",
    "sessionId": "<会话>", "runId": "<ai_application_run.run_id|null>",
    "answerObjectKey": "answer:<executionId>",   // 与 GOV-01 object_key 同格式
    "replayOfCaseId": "<重放案件指向原案件|null>",
    "replayExecutionId": "<原案件登记的重放执行号|null>"
  },
  "attribution": { "attribution", "ownerPackage", "firstFailureNote" },
  "degradation": { "known", "degraded", "reasons" },       // 来自 A1 显式契约
  "linkedIssues": [{ "id", "ruleKey", "status", "title", "versionKey", "owner" }],
  "navigation": { "feedbackPath": "/retrieval-evals", "qualityPath": "/data-quality?tab=governanceQuality", "originalExecutionId" }
}
```

- **回链方式**：B4 以 `identifiers.answerObjectKey`（`answer:<executionId>`）建立/查询质量问题；
  OPS-01 侧按同一键回查 `gov_quality_issue` 得到 `linkedIssues[].id`（问题号）；
  问题证据中的执行号 / 题目键指向原题，页面导航形成「反馈 → 问题 → 原题」。
- **脱敏闭合**：只返回标识级字段，不含正文 / 用户备注原文。
- **协议版本**：`ops01-feedback-trace/v1`；上游反馈键协议 `chat01-card/v2`、`int04-run-contract-v1`。
- **拒绝样例**：非 admin ⇒ 403；不存在案件 ⇒ 404；开关关闭 ⇒ 404（见 `feedback-trace.json`）。

### 3.2 反馈导入去重差异修复（T03「先写暴露差异的断言，再最小修复」）

- **复现差异**：同一执行被重复提交两条 `answer_feedback` 时，原导入只按 `feedback_id` 排除已导入；
  第二条反馈未成为案件（(sample_key, execution_id) 唯一）却永远留在批次里 ⇒ 每轮导入重复扫描
  （`scanned=1, created=0, skipped=1` 无限循环）。
- **最小修复**：导入查询同时排除「执行号已有案件」的反馈（`~AnswerFeedback.execution_id.in_(select(OpsFeedbackCase.execution_id))`）；
  保留 `feedback_id` 排除与既有唯一约束兜底。
- **去重分离**：反馈按执行号 / 反馈行去重；用量（问答量 / Token）按 `session_token_usage` 与
  `execution_id` 计 ⇒ 重复反馈不改动用量的任何数字。断言：`first ingested created=1/skipped=1`、
  `second scanned=0`、案件总数 1、`questionCount=1`、`totalTokens=200` 前后一致。

## 4. 前端（T03 / T05）

- `OpsMetricsPanel`：新增「导出 CSV」按钮（`fetchOpsMetricsExport` → blob 下载）；指标头
  追加 `degradedCount` 与 `degradationUnknownCount`（历史未知可见，不冒充 0 降级）。
- `OpsFeedbackPanel`：新增「追溯」列 + 弹窗，展示题目键 / 执行号 / 应用运行号 / 反馈号 /
  回答对象键 / 已关联问题号，以及「打开质量问题台账」「回到原题（评测页）」链接。
- `api/opsMetrics.ts`、`api/opsFeedback.ts` 各新增 1 个导出函数并由已有
  `src/api/__tests__/opsMetrics.test.ts`（直接 import 真实现 + 只 mock `httpClient`）覆盖；
  i18n 中英同步；未新增分页列表、未新增硬编码分页。

## 5. 权限与回退

| 面 | 权限 | 说明 |
|---|---|---|
| `/ops-metrics/{summary,executions,export}` | 登录即可 | 非 admin 仅本人；下载时重验 |
| `/ops-metrics/dictionary` | 登录即可 | 口径 SSOT 只读 |
| `/ops-feedback/**`（含 `/trace`） | admin-only | 跨组织治理面；写入仅 admin |
| 开关 | `ENABLE_OPS_METRICS` 默认关 | 关闭 ⇒ 整组 404；数据与审批历史保留 |

## 6. 下游交接字段

| 接收方 | 使用字段 / 契约 | 文件 |
|---|---|---|
| B4 · GOV-01 | `answerObjectKey`、`sampleKey/questionKey`、`feedbackId`、`runId`、`replayOfCaseId/replayExecutionId`、`linkedIssues[].id`、协议 `ops01-feedback-trace/v1` | `deliverables/feedback-trace.json` |
| A5 · INT-03 | `degraded/degradationKnown/degradationUnknownCount` 口径与 4 样本 diff；正式分母仍为 `DISTINCT sample_key` 仅 APPROVED | `deliverables/metric-diff.csv`、`tasks.md` §2 |
| D1 · INT-07 | 同权限导出 + 撤角色 / 吊销会话即时生效证据；权限矩阵行（受限 / admin / 撤权） | `deliverables/export-auth.md`、`export-auth-evidence.json` |
| A6 · APP-02 / A3 / D2（R11） | 事件字段规范：`appKey / versionNo / sessionId / runId / executionId` + `degradation{degraded,reasons,known}`；去重键与边界；拒绝样例 | `deliverables/app-event-fields.json` |

## 7. R11 应用运营（APP-02 增补，P1）

### 7.1 事件字段规范（先交下游）

协议 `ops01-app-event-fields/v1`（`deliverables/app-event-fields.json`）：

| 字段 | 来源 | D3 用途 |
|---|---|---|
| `appKey` | `ai_application_run.app_key` / APP-02 `RunRead.appKey` | 应用维度（`dimension=application`） |
| `versionNo` | `ai_application_run.version_no` / `RunRead.versionNo` | 版本维度（`dimension=version`） |
| `sessionId` | `session_message.session_id` / `ai_application_run.session_id` | 会话归属（受限范围收敛） |
| `runId` | `ai_application_run.run_id` / `RunRead.runId` | 明细 / 导出 / 对比 / 追踪的跨系统关联键 |
| `executionId` | `RunRead.executionId` / `session_message.execution_id` / `session_token_usage.execution_id` | **问答量去重键**（`DISTINCT execution_id`） |
| `degradation` | A1/A3 `runContract.degradation`（`degraded / reasons / known`） | `DEGRADED` 与历史未知单列 |

- **去重规则**：问答量按 `execution_id`；Token / 成本按 `session_token_usage` 每次真实调用逐次累加；
  反馈按 `execution_id` 去重（重复提交不重复建案 / 不再重复扫描）；正式分母 `DISTINCT sample_key`（仅 APPROVED）。
- **重复渲染 / 恢复不增计运行**：OPS-01 读侧只读聚合，不写运行 / 用量；重复 GET（summary/executions/export）
  结果一致，`ai_application_run` 行数不变（R11 用例断言）。
- **重放保留新旧关联**：原案件登记 `replay_execution_id`，重放案件 `replay_of_case_id` 指向原案件、
  `sample_key` 相同；trace 双向暴露；对比端点给出 before/after `runId` 与 delta。
- **边界遵守**：**未**在首页重复采集用量、**未**建设应用会话存储（APP-02 负责应用会话；
  OPS-01 只读既有 `ai_application_run` / `session_message` / `session_token_usage`）。
- **P1 单列**：R11 真实真值接 A3 R1/R2，权限接 D2 R5，质量状态等 B4 返回；缺失不阻塞 P0 独立开发。
