# 变更：2026-12-27-v152-r14（V1.5.2 第三批增补 · R14 反馈页回链与质量问题双向导航）

- **日期**：2026-12-27
- **作者**：Claude（D3 主责反馈消费 · B4 负责质量契约 · D1/D2 访问边界只读复核）
- **Phase**：V1.5.2 第三批联合收口 · R14
- **状态**：done（本地分支 `feat/v152-r14`，未 push / 未开 PR / 未合并；隔离与组件级通过，真实浏览器 / 真实部署 / A5 / J07-J08 待验）
- **关联变更**：
  - [B4 · GOV-01](../2026-12-27-v152-gov-01/summary.md)（`gov01-quality-link/v1` 回链契约 / 问题详情基线）
  - [OPS-01](../2026-12-27-v152-ops-01/summary.md)（`ops01-feedback-trace/v1` 追溯协议 / 导出撤权）
  - [INT-03](../2026-12-27-v152-int-03/summary.md)（L3 业务真值 / A5 回放）
- **迁移版本**：无（head 保持 `0233`；未新增 / 未修改迁移）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v152-r14-feedback-links.md`
- **提交**：
  - 代码提交 `d532cc05` `feat(r14): V1.5.2 R14 反馈回链消费与人工确认整改关联契约`（17 files；含定向测试）
  - 归档提交：`docs(r14): V1.5.2 R14 归档与交接件`（本文件所在提交）
- **结论**：**DONE_WITH_CONCERNS** — 隔离 / 组件级通过；真实浏览器与真实部署走查、A5 真值裁决、J07/J08、外部告警 / 恢复窗口待验（不代签 G1–G5）。

## 1. 需求

- **背景**：B4 已交付质量问题详情、复检与 `gov01-quality-link/v1` 回链参数；OPS-01 已交付反馈 trace（`ops01-feedback-trace/v1`）。但反馈页组件未消费授权 `backLink`（类型映射丢失）、问题侧「去反馈页」丢 `caseId`、关联强度未区分 POSSIBLE / 未过 `versionMatch`、撤权后旧数据残留；审计补单另指出 GOV-01 无「人工确认整改关联」写接口。
- **验收标准（任务书 §4 C01–C09）**：
  - C01 基线可复核；C02 固定关联（同一 issueId/caseId/原 runId/版本可核，无关联不误配，POSSIBLE 与 CONFIRMED 可区分，人工确认写面契约补齐或交 B4）；
  - C03 消费回链（反馈↔问题往返、刷新 / 后退 / 深链准确、切换记录无旧链接）；
  - C04 限制跳转（仅站内质量路由 + 契约参数，拒外域 / 协议相对 / 编码绕过 / 伪造对象，缺链接安全退路，详情端重新鉴权）；
  - C05 隔离同名对象（跨域不串单，复制 / 导出 / 历史导航无旧证据，J07/J08 保守隔离）；
  - C06 复检留痕（旧运行保留、复测另编号、扫描不重复增单、恢复服务不自动证明业务已修复）；
  - C07 实机移交（桌面 / 窄屏 / 键盘 / 长文本 / 无数据 / 失败重试；外部告警或恢复窗口单列待验）；
  - C08 回退（撤回消费端差异，保留原反馈与治理历史，交 B4/A5/R18）；C09 交付物齐全、下游可定位、未实测项单列并指定复跑人。

## 2. 设计评审

| 候选 | 方案 | 取舍 |
|---|---|---|
| A（选定） | 回链消费集中在 `utils/governanceQualityLink.ts` 白名单校验 + React Router 站内导航；返回反馈用 `?caseId=` 深链自动 `openTrace`；人工确认写面按「可核才写」最小新增端点（无迁移，复用 `REVIEWED` 事件与 evidence JSON） | 复用既有协议 / 表 / 状态机；拒绝外域与编码绕过可测；无需改权限模型 / 迁移；返回定位由 URL 承载（刷新 / 后退 / 深链准确） |
| B | 前端直接信任后端 `backLink.path` 并 `<a href>` 整页跳转 | 无法防外域 / 协议相对 / 编码绕过（后端若被注入即变开放跳转）；丢失 SPA 历史与返回位置；不采用 |
| C | 人工确认新建关联表 / 新事件类型 | 需迁移与 CHECK 约束变更，超出「最小补契约」授权；审计补单只要求可核确认写面；不采用（追加 evidence + 既有 `REVIEWED` 事件即可，`linkage.py` 自动判 CONFIRMED） |

- **最终决定**：A；面板列定义拆至 `qualityIssueColumns.tsx` 保持组件文件 ≤ 800 行（694 行）；未新增 `api/*.ts` 导出函数 / 未新增测试文件 / 未改 `baseline.csv`。

## 3. 数据模型变更

- **无**：未新增 / 修改 / 删除表、列、索引、CheckConstraint；未新增 alembic 迁移（head 仍 `0233`）。
- 复用既有表：`gov_quality_issue`（仅写 `evidence` JSON 新 dict 副本）、`gov_quality_issue_event`（追加 `REVIEWED` 事件，既有 CHECK 允许）。

## 4. 接口契约变更

- **新增**：`POST /api/v1/governance/quality/issues/{issueId}/confirm-link`（admin）
  - Query：`caseId`（必填，`ge=1`）、`executionId`（可选，max_length=64）；
  - 可核条件：案件存在；显式 / 证据执行号一致；对象键或显式执行号命中案件执行；版本键 = `exec:<executionId>`（`versionMatch`）；不满足 404/422（`LINK_EXECUTION_MISMATCH` / `LINK_OBJECT_MISMATCH` / `LINK_VERSION_MISMATCH`）；
  - 写入：`evidence.executionId / feedbackCaseId / linkConfirmedBy / linkConfirmedAt` + `REVIEWED` 事件 `detail.linkConfirm`；幂等；**不改问题状态**；
  - 返回 `GovQualityIssueRead`（含详情上下文 `feedbackLinks` / `backLink`）。
- **无变更**：`gov01-quality-link/v1` 自动判定（`linkage.py`）、`ops01-feedback-trace/v1` 字段（既有 `relation/versionMatch/matchedBy`、`navigation.backLink` 已被前端类型补全）、质量读接口（`objectKey/versionKey` 过滤既有）、`GET /issues/{id}` 可见性 / admin-only trace。
- **前端投影契约新增**：`OpsFeedbackTrace.navigation.backLink`、`linkedIssues.relation/versionMatch/matchedBy`；`?caseId=` 反馈深链自动打开 trace。

## 5. 实现要点

- **安全回链**：`frontend/src/utils/governanceQualityLink.ts`（白名单 / 拒绝列表 / 安全退路 / `issueId` 附加 / `caseId` 返回路径 / `sanitizeQualityBackLinkParams` / `isConfirmedFeedbackLink`）。
- **反馈消费**：`OpsFeedbackPanel.tsx`（trace 弹窗消费 backLink、四态关联中文展示、`caseId` 深链自动打开、`traceSeq` 防迟到、403 清数据 + 重试、`title` 说明 / 列 tooltip / 顶部说明）。
- **质量联查**：`GovernanceQualityPanel.tsx`（query 清洗 + 安全退路 + 清除定位、详情切换 / 关闭清旧、403 清数据、去反馈带 caseId、403/404 可重试、中文枚举）；`GovernanceQualityIssueDetail.tsx`（仅 `CONFIRMED && versionMatch` 称已确认、版本一致标签、反馈状态中文、去反馈带 caseId）；`qualityIssueColumns.tsx`（列定义拆分）。
- **撤权清理**：`OpsMetricsPanel.tsx`（/ops-dashboard 与 /usage 的导出入口在 403 时收起并清旧指标 / 明细）。
- **后端**：`scanner.confirmIssueLink` + `gov_quality.py` 路由 + `_WRITE_ROUTES` 登记 + 集成用例。
- **依赖注入点**：无新增依赖 / 开关；沿用 `requireAdmin` / `getCurrentUser` / `visibility.py` / `getDb`；测试沿用 `client` + `dbSession` 真实 PG + 完整 API 链路。

## 6. 测试

- **后端（隔离 PG 5434 `qa_metadata_test_v152_r14` + Neo4j 7688 + 完整 API）**：
  - `test_v15_gov_01_quality_linkage.py` 19 → **21 passed**（新增：人工确认整改关联 / 两条反馈重放交叉与同键异组织；超时恢复追加断言）；
  - 组合回归（gov01 + ops01 + ops02 + `test_governance_write_route_auth.py`）：**194 passed**，退出码 0；
  - 路由门禁 `test_governance_write_route_auth.py`：120 → **121**（`confirm-link` admin 门禁）；
  - `ruff check` 改动后端文件退出码 0；`git diff --check` 干净；无迁移改动。
- **前端（Vitest）**：
  - 定向 5 文件：**68 passed**（GovernanceQualityPanel 27 / Interactions 5 / API 13 / v15_ops_01 16 / RetrievalEval 7），退出码 0；
  - 相关回归 6 文件：**58 passed**，退出码 0；
  - 全量 `npm run test:coverage -- --minWorkers=1 --maxWorkers=2`：**368 files / 3717 tests passed**，退出码 0；`All files` Stmts 89.24% / Branch 82.79% / **Funcs 82.94%** / Lines 89.24%；摘要无 `Errors` 行；
  - `npm run build` 退出码 0；已知 flaky `ProcurementPendingDeliveryPage.test.tsx` 单独重跑 5 passed。
- **新增测试节点（交 B5，`baseline.csv` 未改）**：backend integration +2（既有文件）+ route auth +1；frontend +25（GovernanceQualityPanel 11→27，v15_ops_01 7→16；其余仅夹具/断言维护）；新增非测试源文件 2 个（`governanceQualityLink.ts`、`qualityIssueColumns.tsx`）；无新增测试文件。
- **C01–C09**：C01 通过（隔离）；C02 通过（隔离）/ 真部署待验；C03 通过（组件）/ 真浏览器待验；C04 通过（隔离+组件）/ 真部署待验；C05 通过（隔离+组件）/ J07-J08 保守隔离；C06 通过（隔离）/ A5 待验；C07 **待验**（组件级通过）；C08 通过（方案+隔离）/ 独立窗口待验；C09 通过（隔离归档）。

## 7. 安全审查

- **自审 + 自动化守卫**（未发现 CRITICAL / HIGH；**未代签 security-reviewer 外部审查**）：
  - 回链白名单拒绝外域 / 协议相对 / 其它协议 / 反斜杠 / 控制字符 / `#` / 路径编码 / 重复键 / 未知键 / 编码值 / 伪造对象键 / 非正整数 id；不转发任意查询串；缺回链静态安全退路；
  - 后端 `confirm-link` admin-only（路由门禁守卫参数化节点）；只接受可核关联（案件存在 + 执行号 / 对象 / 版本一致），不写越权 / 不误配；仅写自有 `gov_quality_*` 表，不改业务数据；事件只追加；
  - 质量读沿用 owner-based ACL（不可见 404 无标题 / 版本 / 链接）；trace 保持 admin-only；详情端重新鉴权；真实 Bearer 撤权后 401/403 无旧数据；前端 401/403 清详情 / 列表 / 追溯 / 指标 / 导出入口；
  - 无硬编码密钥 / 令牌 / 连接串；样例已脱敏（uuid + 占位标题）。
- 遗留安全相关待验：真实部署撤权账号旧链接 / 复制 / 导出全链路（安全 / 发布负责人）；J07/J08 裁定（D1/D2/A5）。

## 8. 部署验证

- **未执行生产部署**（本单禁止操作生产 / 推送 / 合并）；未运行 docker compose 冒烟；无真实数据验证脚本需求（无迁移 / 无真实业务源写入）；
- **隔离验证**：见 §6 与 `verification.md`；测试库 `qa_metadata_test_v152_r14`、Neo4j 7688；未触碰 5433 `qa_metadata` 生产库；
- **真实浏览器 / 真实部署走查（C07）**：**待验**（原因：无隔离前后端联调栈与真实浏览器账号；责任人：前端 / 发布负责人；复跑条件见 `verification.md` §5）；外部告警 / 恢复窗口 **待验（单列）**，未触发真实通知；
- **回退**：`rollback.md`（撤回消费端差异；`confirm-link` 新增端点回退零数据风险；保留原反馈 / trace / 治理历史 / 事件流水）。

## 9. 关联

- 设计 / 契约：`design.md`、`baseline.md`、`tasks.md`、`verification.md`、`rollback.md`、`feedback-links.csv`、`access-denial-recurrence.md`、`J07-J08.md`、`artifacts/{confirm-link-sample.json,quality-link-trace-sample.json}`；
- 前序：[B4 GOV-01](../2026-12-27-v152-gov-01/summary.md)、[OPS-01](../2026-12-27-v152-ops-01/summary.md)、[INT-03](../2026-12-27-v152-int-03/summary.md)；
- 规则：`Harness/rules/测试规范.md`、`Harness/rules/界面可用性与可理解性规范.md`、`Harness/rules/变更记录强制规范.md`；
- 任务书：`docs/1220/QA_Harness_V1.5.2_R12-R18/D线/R14_反馈页回链与质量问题双向导航.md`；
- MEMORY：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v152-r14-feedback-links.md`。
