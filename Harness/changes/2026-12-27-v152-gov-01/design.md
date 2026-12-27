# B4 · GOV-01（V1.5.2）· Design / 契约与最小改动

## 1. 目标与原则

1. **复用**既有七类扫描、去重、复检、可见性裁剪与扫描开关（#303），**不重写**。
2. 补上 **反馈 ↔ 质量台账**的受权回链：D3 交追踪协议，B4 交回链参数与问题详情，**两端共用一把尺子**。
3. 同对象命中 ≠ 因果：区分**经确认的整改关联**与**可能相关**；同对象**不同版本**不得误挂。
4. 无权对象**不返回标题、数量、版本或链接**；管理员专属操作不开放给普通用户。
5. 不新增迁移 / 唯一约束 / 持久化；复用现有对象键、版本键、证据与 `ai_application_run` / `ops_feedback_case`。

## 2. 对 D3（#327）交付协议的核对结论

- 实际合入：`a5ec2506`（#327 已合 main；候选 `fb8d0723` 仅为 PR 内归档提交）。
- 端点：`GET /api/v1/ops-feedback/cases/{caseId}/trace`（`ops01-feedback-trace/v1`，**admin-only**）。
- 真实响应映射（见 `deliverables/quality-link-trace-sample.json`，隔离库真实请求）：
  `caseId → identifiers.feedbackId / executionId / runId / answerObjectKey → linkedIssues[].id`。
- **核对发现**：候选实现 `_linkedIssues` 仅按 `gov_quality_issue.object_key == answer:<executionId>` 查询，
  把同对象所有版本 / 无显式依据的问题都放进 `linkedIssues` ⇒ **同对象命中被默认当作关联**。
- **处置（不新增持久化）**：在 GOV-01 侧新增共享模块 `services/gov_quality/linkage.py`，D3 `trace.py`
  复用它的判定；`linkedIssues[]` **追加** `relation / versionMatch / matchedBy` 三个字段（向后兼容，不删旧字段）。

### 2.1 关联强度判定（`classifyIssueLink`）

| 字段 | 取值 | 含义 |
|---|---|---|
| `relation` | `CONFIRMED` | 问题证据**显式**写了本次执行号（`evidence.executionId` / `evidence.execution_id`）或本次案件号（`evidence.feedbackCaseId` / `feedback_case_id`） |
| `relation` | `POSSIBLE` | 仅对象键相同（`answer:<executionId>`）或仅版本相同，**未经确认不算根因** |
| `versionMatch` | `true/false` | 问题 `version_key` 是否等于当前执行的答案版本 `exec:<executionId>` |
| `matchedBy` | 数组 | 命中依据：`evidence.executionId` / `evidence.feedbackCaseId` / `objectKey` |

- **禁止**按标题或数字（issue id）匹配。
- 同对象**另一版本**（`version_key` ≠ `exec:<executionId>`）⇒ `versionMatch=false`，且无显式证据时 `relation=POSSIBLE`
  ⇒ 与当前版本各归各，不会误挂为已确认整改关联。
- 若未来上游要建立「已确认关联」：只需在问题证据里写入标识级 `executionId`（或 `feedbackCaseId`）；
  **无需迁移、无新唯一约束**；历史存量问题因无该字段 ⇒ 一律 `POSSIBLE`（向后兼容）。

## 3. 回链参数协议 `gov01-quality-link/v1`（B4 交付，两端共用）

```
{
  "protocolVersion": "gov01-quality-link/v1",
  "objectKey": "answer:<executionId>",
  "versionKey": "exec:<executionId>",
  "executionId": "<executionId>",
  "caseId": <caseId | null>,
  "issueId": <issueId | null>,
  "path": "/data-quality?tab=governanceQuality&objectKey=...&versionKey=...&executionId=...&caseId=..."
}
```

- 来源：`trace.navigation.backLink`（新增字段；旧 `navigation.qualityPath` 保留不变，兼容既有调用与测试）。
- 质量页（`/data-quality?tab=governanceQuality`）支持的查询参数：
  - `objectKey` / `versionKey`：**精确**过滤（后端 `GET /issues?objectKey=&versionKey=`，可见性先于过滤）；
  - `issueId`：直接打开问题详情（不可见 ⇒ 后端 404 ⇒ 前端只给通用错误文案）；
  - `caseId`：**仅 admin** 展示「来源反馈案件 #caseId」与去反馈页按钮；普通用户不显示案件号 / 链接。
- **D3 待接入**：反馈页（`OpsFeedbackPanel.tsx`）一键跳转改读 `trace.navigation.backLink.path`
  —— 本包按分工**未修改反馈页 UI**。

## 4. 后端改动（最小 diff）

| 文件 | 改动 |
|---|---|
| `app/services/gov_quality/linkage.py`（新） | `gov01-quality-link/v1`：`classifyIssueLink` / `buildBackLink` / `issueBackLink` / `answerExecutionId` / `explicitExecutionId` / `explicitCaseId` / `executionVersionKey` |
| `app/services/gov_quality/context.py`（新） | 问题详情上下文：`sourceRun`（显式执行号 → `ai_application_run`；或 `answer:<code>` 且运行行确实存在，查不到为 `None`）、`lastRecheck`（事件流水最新复检结论 `NOT_HIT/STILL_HIT/NOT_RUN/ERROR`）、`feedbackLinks`（**仅 admin**，按执行号精确查 `ops_feedback_case`） |
| `app/services/gov_quality/visibility.py` / `queries.py` | `visibleIssues` / `listIssues` 增加 `objectKey` / `versionKey` 精确过滤（与 owner 可见性同一条 SQL，先过滤后分页） |
| `app/services/gov_quality/scanner.py` | `recheckIssue` stillHit 且状态 `RESOLVED` ⇒ 退回 `IN_PROGRESS`（「仍错保持开放」）并写 `IN_PROGRESS` 事件 |
| `app/domain/gov_quality_schemas.py` | `GovQualityIssueRead` 追加 `remediation / sourceRun / lastRecheck / feedbackLinks / backLink`；新增 4 个只读 DTO |
| `app/api/v1/gov_quality.py` | 列表接受 `objectKey/versionKey` 查询参数；`GET /issues/{id}` 填详情上下文（先可见性，不可见 404）；`acknowledge` 查询参数同时接受 `responsibleUser`（camelCase，与前端契约一致）并兼容旧 `responsible_user` |
| `app/services/ops_feedback/trace.py` | `linkedIssues[]` 追加 `relation / versionMatch / matchedBy`；`navigation.backLink` 追加（旧字段全保留） |

**未改**：七类规则检查逻辑、去重键、扫描批次语义、开关、迁移、`ops_metrics` 导出、监控探针。

## 5. 前端改动（最小 diff）

| 文件 | 改动 |
|---|---|
| `types/governanceQuality.ts` | 新增 `GovSourceRun / GovRecheckResult / GovFeedbackLink / GovBackLink`；`GovQualityIssue` 追加可选字段；`GovQualityIssueParams` 追加 `objectKey/versionKey` |
| `pages/quality/GovernanceQualityIssueDetail.tsx`（新） | 详情抽屉：原运行（执行号/运行号/应用/版本/会话，无则明示未关联）、版本、责任人、原因（规则标题 + 处置建议 + 标识级证据）、复检结果（四态如实显示）、反馈回链（仅 admin）；admin 才渲染管理员操作与跳转按钮 |
| `pages/quality/GovernanceQualityPanel.tsx` | 读 `useSearchParams` 回链参数：过滤 / 直开详情 / admin 回链横幅；操作列新增「详情」按钮（所有人可见，仅对可见问题）；详情抽屉动作复用既有 acknowledge/resolve/recheck |
| `i18n/zh-CN.ts` / `en-US.ts` | 新增详情与回链双语文案（key 一一对应） |

**未改**：`api/governanceQuality.ts` 导出函数集合（复用既有 `getIssue` / `listIssues` / `recheckIssue`）；
未新增硬编码分页列表（沿用 `useTablePagination`）；未新增前端测试文件。

## 6. 授权与不泄露口径

| 面 | 口径 |
|---|---|
| 质量读（列表 / 详情 / 汇总 / 趋势 / 事件） | 登录即可，但 **owner-based ACL**：非 admin 仅可见 `owner ∈ departments`；无归属仅 admin；不可见 404 且 body 无对象键 / 标题 / 版本 / 链接 |
| 回链参数过滤 | `objectKey/versionKey` 与可见性在**同一条查询**里；无权 ⇒ 空集（不泄露存在性） |
| 详情 `sourceRun` | 只在问题可见时返回；标识级（不含提问正文 / 答案正文）；原运行无法确认 ⇒ `None`，不猜 |
| 详情 `feedbackLinks` | **仅 admin**；普通用户即使可见问题也为 `[]` |
| 详情 `backLink` | 仅随可见问题 DTO 返回；含对象键 / 版本键 / 执行号 / 问题号；无权 404 无该字段 |
| 写动作（scan / acknowledge / resolve / recheck / batches） | 后端 `requireAdmin`（403）；前端仅 admin 渲染按钮 / 抽屉管理员操作 |
| 反馈 trace | 既有 admin-only；非 admin 403、案件不存在 404（并回证） |

## 7. 回退与兼容

- DTO / trace 均为**追加字段**，旧消费方忽略新字段即可；`navigation.qualityPath` 原值未变。
- 无迁移、无新表 / 索引 / 唯一约束 ⇒ 代码回退零数据风险；回滚步骤见 `rollback.md`。
- 新 `RESOLVED → IN_PROGRESS` 行为只在复检仍命中时触发；原有 `OPEN→IN_PROGRESS→RESOLVED→CLOSED` 与复发路径不变。
