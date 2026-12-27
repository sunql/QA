# R14 · 反馈页回链与质量问题双向导航 · Design

## 1. 目标与边界

1. **D3 主责反馈消费**：反馈追溯弹窗消费 B4 已交付的 `trace.navigation.backLink`（`gov01-quality-link/v1`），经站内导航打开质量问题台账；问题侧可带 `caseId` 返回原反馈并自动打开对应追踪。
2. **B4 负责质量契约**：保留既有 `CONFIRMED`（显式证据执行号 / 案件号）与 `POSSIBLE`（仅同对象键）及 `versionMatch` 判定；按审计补单补**最小**人工确认整改关联写面（admin、可核才写、无迁移）。
3. **D1/D2 访问边界**：只读核对、不改权限模型；回链过滤仍走 `visibility.py` 的 owner-based ACL；反馈 trace 保持 admin-only。
4. **不重写**：复用既有扫描 / 反馈闭环 / 路由 / 授权 / 分页模板；不新增 `api/*.ts` 导出函数、不新增前端测试文件、不改 `baseline.csv`。

## 2. 后端契约（B4 侧最小补齐）

### 2.1 既有自动判定（不改语义）

`backend/app/services/gov_quality/linkage.py`：

- `CONFIRMED`：问题 `evidence.executionId` 命中当前执行号，或 `evidence.feedbackCaseId` 命中当前案件号；
- `POSSIBLE`：仅对象键相同（`answer:<executionId>`）或仅版本相同；
- `versionMatch`：`issue.version_key ∈ {exec:<executionId>, <executionId>}`；
- 禁止按标题 / 数字匹配。

### 2.2 新增 · 人工确认整改关联（`POST /api/v1/governance/quality/issues/{issueId}/confirm-link`）

- **权限**：`requireAdmin`（非 admin 403）；已登记进 `test_governance_write_route_auth.py::_WRITE_ROUTES`。
- **参数**：`caseId`（必填，Query `ge=1`）、`executionId`（可选，max_length=64）。
- **可核条件（任一不满足 ⇒ 不写证据）**：
  1. 问题存在，否则 404 `NotFoundError`；
  2. 反馈案件 `OpsFeedbackCase` 存在，否则 404；
  3. 显式传入 `executionId` 与案件 `execution_id` 一致，否则 422 `LINK_EXECUTION_MISMATCH`；
  4. 问题证据已有显式执行号必须与案件执行一致，否则 422 `LINK_EXECUTION_MISMATCH`；
  5. 问题对象键为 `answer:<case.execution_id>`，或问题显式执行号命中案件执行，否则 422 `LINK_OBJECT_MISMATCH`；
  6. 问题版本键等于 `exec:<case.execution_id>`（或旧口径 `<executionId>`），否则 422 `LINK_VERSION_MISMATCH`。
- **写入**：
  - `issue.evidence` 以**新 dict 副本**赋值（不原地改）：追加 `executionId` / `feedbackCaseId` / `linkConfirmedBy` / `linkConfirmedAt`；
  - 追加 `gov_quality_issue_event`：`event_type=REVIEWED`（复用既有 CHECK 值，**无迁移**），`detail={"linkConfirm": {caseId, executionId, versionKey, versionMatch: true}}`；`lastRecheckForIssue` 只识别 `detail.recheck ∈ {NOT_RUN, ERROR}` ⇒ 不会污染复检结论；
  - **不改问题状态**（状态机仍归 B4：OPEN / IN_PROGRESS / RESOLVED / CLOSED）；
  - **重复确认幂等**：已有显式执行号 + 案件号时不重复写事件；
  - 响应为 `GovQualityIssueRead`（含详情上下文 `feedbackLinks` / `backLink`）。

### 2.3 判定效果

确认后两端自动一致：

- `classifyIssueLink` 的 `matchedBy` 同时含 `evidence.executionId`、`evidence.feedbackCaseId`、`objectKey` ⇒ `relation=CONFIRMED`、`versionMatch=true`；
- 同对象另一版本仍 `POSSIBLE / versionMatch=false`（不会被误挂）；
- D3 前端只消费字段，**不调用**确认接口（写面只属 B4 / admin）。

## 3. 前端（D3 消费侧）

### 3.1 类型映射保留授权回链

`frontend/src/types/opsFeedback.ts`：

- `OpsFeedbackTrace.navigation.backLink?: GovBackLink | null`（来自 `types/governanceQuality.ts`）；
- `linkedIssues[]` 追加 `relation?: "CONFIRMED" | "POSSIBLE" | string`、`versionMatch?: boolean`、`matchedBy?: string[]`（可选字段向后兼容）。

### 3.2 回链安全校验（`frontend/src/utils/governanceQualityLink.ts`，新非测试源文件）

- `buildSafeQualityLink(rawPath)`：只接受 `/data-quality?tab=governanceQuality` + 契约参数白名单 `objectKey / versionKey / executionId / caseId / issueId`：
  - 拒绝：外域 / 其它协议、协议相对 `//`、反斜杠、控制字符 / 空白、`#` 片段、路径百分号编码（`%2e%2e` / `%2f%2f` 等）、重复键、未知键、键编码、值内 `%` / `//`；
  - `objectKey` 必须 `<kind>:<code>` 且 kind ∈ {class, object, property, join, relation, inheritance, binding, document, metric, answer}；`caseId` / `issueId` 仅正整数；长度上限与后端 Query 对齐（200/64/64/18/18）；
  - 非法 / 缺失 ⇒ `null`（**不推测 URL**）。
- `buildIssueDetailLink(backLink, issueId)`：仅在**已校验**回链上追加 `issueId`；无授权回链返回 `null`。
- `buildFeedbackReturnPath(caseId)`：正整数 ⇒ `/retrieval-evals?caseId=N`；否则 `null`。
- `parseCaseIdParam(raw)`、`sanitizeQualityBackLinkParams(searchParams)`（任一非法 / 未知键 ⇒ 整组作废 `rejected`）、`isConfirmedFeedbackLink(link)`（仅 `CONFIRMED && versionMatch === true`）。
- 静态安全退路：`QUALITY_FALLBACK_PATH="/data-quality?tab=governanceQuality"`（不带任何回链参数）。

### 3.3 双向导航链路

```
/retrieval-evals（OpsFeedbackPanel 追溯弹窗）
  └─ trace.navigation.backLink.path ──(buildSafeQualityLink)──▶ /data-quality?tab=governanceQuality&objectKey&versionKey&executionId&caseId
                                                                      │
                                                                      ├─ 列表按 objectKey/versionKey 精确过滤（先可见性）
                                                                      ├─ issueId（若有）直接打开详情（后端重新鉴权，无权 404）
                                                                      ├─ admin 横幅显示来源反馈案件 + 「去反馈页」
                                                                      └─ 关联问题条可带当前回链 + issueId 打开问题详情
  ◀── GovernanceQualityIssueDetail 「去反馈页」 / 横幅「去反馈页」 ── /retrieval-evals?caseId=N
  ◀── 深链 / 刷新：RetrievalEvalPage 的 OpsFeedbackPanel 读 ?caseId=N 自动 openTrace(N)
```

- 站内导航使用 React Router `Link` / `navigate`（SPA，保留浏览器历史：后退可返回原筛选 / 原页面位置）。
- 回链参数保留在质量页 URL 中（刷新 / 后退 / 深链准确）；筛选变化时 `useTablePagination().setPage(1)`，分页仍走统一模板。
- 返回反馈页携带 `caseId` ⇒ 深链 / 刷新自动打开对应反馈追踪；非法 `caseId` 被忽略不请求。

### 3.4 展示规则（《界面可用性与可理解性规范》）

| 状态 | 展示 | 规则 |
|---|---|---|
| `CONFIRMED` + `versionMatch=true` | 经确认的整改关联（绿色） | 唯一允许称「已确认」的组合 |
| `CONFIRMED` + `versionMatch=false` | 有确认证据但版本不一致（不视为已确认） | 不得称已确认 |
| `POSSIBLE` + `versionMatch=true` | 可能相关（未经确认） | 不得称已确认 |
| `POSSIBLE` + `versionMatch=false` | 可能相关（版本不一致，未经确认） | 不得称已确认 |
| 缺省 relation（旧响应） | 按「可能相关（未经确认）」保守展示 | 绝不默认已确认 |

其他：问题状态（待处理 / 整改中 / 已整改待复检 / 已关闭）、严重度、扫描状态、事件类型、反馈案件状态全部中文（未知值回退原值）；页面顶部加中文说明（干什么 / 流程 / 副作用边界）；表头列 tooltip；动作按钮 `title` 一句话说明；错误中文可操作 + 重试按钮。`GovernanceQualityPanel` 的说明文案不含「隐藏问题 / 全库问题 / 全部问题」字样（既有反差分用例保持）。

### 3.5 隔离与撤权清理

- **切换记录 / 迟到响应**：`OpsFeedbackPanel` 用 `traceSeq` 序号守卫，`openTrace` 起始即清空 `trace`；切换 / 关闭 / 重试均递增序号；`GovernanceQualityPanel` 详情沿用 `detailSeq`，回链 `issueId` 变化时清旧详情并重拉，关闭后迟到响应丢弃。
- **撤权（401/403）**：
  - `OpsFeedbackPanel`：加载失败清空案件 / 分母 / 追溯；追溯 403 清空旧 trace 并只显示中文错误 + 重试；
  - `GovernanceQualityPanel`：清空汇总 / 列表 / 趋势 / 批次 / 流水，关闭详情；详情 403 只给中文提示 + 重试，不显示标题 / 版本 / 链接 / 反馈案件；
  - `OpsMetricsPanel`（/ops-dashboard 与 /usage）：加载或导出 403 清空旧指标 / 明细并收起导出入口。
- **后台二次鉴权**：质量读先过 `visibility.py`（owner ACL），不可见 404；反馈 trace 保留 admin-only 403；直接访问深链亦无受限内容。

## 4. 改动文件清单

### 后端

| 文件 | 改动 |
|---|---|
| `backend/app/services/gov_quality/scanner.py` | 新增 `confirmIssueLink`（可核校验 + 新 dict 证据 + `REVIEWED` 审计事件 + 幂等）；导入排序 |
| `backend/app/api/v1/gov_quality.py` | 新增 `POST /issues/{issueId}/confirm-link`（`requireAdmin`）；文档头补充端点 |
| `backend/app/tests/integration/test_v15_gov_01_quality_linkage.py` | 新增 2 个集成用例（人工确认写面 / 两条反馈重放交叉与同键异组织）；超时恢复用例补充「恢复≠已修复」断言 |
| `backend/app/tests/integration/test_governance_write_route_auth.py` | `_WRITE_ROUTES` 登记 `confirm-link`（admin 门禁守卫） |

### 前端

| 文件 | 改动 |
|---|---|
| `frontend/src/utils/governanceQualityLink.ts`（新） | 回链白名单校验 / 安全退路 / 返回路径 / 关联确认判定 |
| `frontend/src/types/opsFeedback.ts` | 保留 `navigation.backLink`、`linkedIssues` 关联字段 |
| `frontend/src/components/ops/OpsFeedbackPanel.tsx` | 消费授权回链；中文化关联强度 / 状态；深链 `caseId` 自动打开；切换清空 / 迟到响应；403 清数据 + 重试；顶部说明 / 列提示 / 动作说明 |
| `frontend/src/pages/quality/GovernanceQualityPanel.tsx` | 回链参数白名单清洗；非法参数安全退路；详情切换 / 关闭清理；403 清数据；去反馈页带 caseId；中文化枚举 / 提示 / 列说明（面板 694 行 ≤ 800） |
| `frontend/src/pages/quality/qualityIssueColumns.tsx`（新） | 从面板拆出的问题 / 批次 / 事件列定义（列中文提示、动作说明、枚举中文；保持组件文件 ≤ 800 行） |
| `frontend/src/pages/quality/GovernanceQualityIssueDetail.tsx` | 关联强度按 `CONFIRMED && versionMatch` 判定；版本一致标签；反馈状态中文；去反馈页带 caseId；详情重试 |
| `frontend/src/components/ops/OpsMetricsPanel.tsx` | 403 撤权清空旧指标 / 明细并收起导出入口；导出动作说明 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 新增双语文案（键一一对应） |
| 既有前端测试文件 | `GovernanceQualityPanel.test.tsx` / `governanceQualityPanelInteractions.test.tsx` / `v15_ops_01.test.tsx` / `RetrievalEval.test.tsx`（补 Router 包裹，保持同节点数） |

**未改**：alembic 迁移（head `0233`）；`linkage.py` 自动判定语义；权限模型；`api/*.ts` 导出函数集合；`baseline.csv`；生产 / 共享环境。

## 5. 回退与兼容

- `confirm-link` 为**新增**端点：回退代码后不影响既有问题 / 事件（`REVIEWED` 事件与 evidence 字段保留，`linkage.py` 仍将其视为 `CONFIRMED`）；
- 前端回链消费为纯消费层：回退前端文件即可恢复旧展示，原反馈案件、trace、治理历史、问题台账均不删除；
- 无迁移 / 无新表 / 无唯一约束变更 ⇒ 零数据风险。
