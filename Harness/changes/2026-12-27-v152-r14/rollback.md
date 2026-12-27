# R14 · 回退与移交

## 1. 代码层回退（撤回消费端差异，保留历史）

- **迁移**：无（head 保持 `0233`）⇒ 无库结构回退。
- **新增开关**：无；沿用 `ENABLE_GOV_QUALITY_SCAN`（质量扫描，默认关）与 `ENABLE_OPS_METRICS`（反馈闭环，默认关）。
- **代码提交**（本地分支 `feat/v152-r14`，未 push / 未开 PR / 未合并）：
  - 代码提交：`d532cc05` `feat(r14): V1.5.2 R14 反馈回链消费与人工确认整改关联契约`
  - 归档提交：`docs(r14): …`
- **撤回消费端差异**（D3 前端消费层）：

  ```bash
  git revert d532cc05
  ```

  回退后：`OpsFeedbackPanel` 恢复使用 `trace.navigation.qualityPath`（裸质量页路由）；`GovernanceQualityIssueDetail`「去反馈页」恢复 `/retrieval-evals`；质量页不再校验回链 query 白名单；`OpsMetricsPanel` / 反馈面板撤权清理随之回退。**原反馈案件、trace、`ops_feedback_case` / `answer_feedback`、质量问题台账与事件流水均不删除、不改写**。

- **B4 人工确认接口**（新增端点 `POST /api/v1/governance/quality/issues/{issueId}/confirm-link`）：

  - 该端口为新增；回退代码后该路由不再存在（404），既有 `gov_quality_issue` 行与 `gov_quality_issue_event` 流水**保留**；
  - 若已有确认记录：`evidence.executionId` / `feedbackCaseId` 与 `REVIEWED` 事件保留在库中；既有 `linkage.py`（B4 已合入）仍会将其判定为 `CONFIRMED`（语义不变、零数据风险）；
  - 无需数据回滚；不得删除审计事件或历史问题。

- **后端自动判定语义**：`linkage.py` 未改动（`CONFIRMED` / `POSSIBLE` / `versionMatch` / `matchedBy`），回退不影响 `trace.py` 既有字段。

## 2. 门禁 / 开关级回退（若发现越权或异常）

1. **立即停止相关路径**：停止扫描（`ENABLE_GOV_QUALITY_SCAN=false`，停新增扫描但历史 / 原报告保留）；停止反馈闭环面（`ENABLE_OPS_METRICS=false` ⇒ 反馈端点 404，原调用明细与审批历史保留）；
2. **不回退数据库、不删历史**：事件流水为追加写，问题台账 / 反馈案件 / 反馈原始行保留原样；
3. **保全证据**：保存拒绝响应（403 / 404 无标题 / 版本 / 链接）、请求方法 + 路径、角色别名、隔离环境与时间；
4. **复查权限与独立应用**：恢复前复查当前账号权限、组织范围与独立应用版本；确认无越权 / 无错误发布后再恢复路径；
5. **回退验证（隔离）**：
   - `test_c08_扫描开关关闭时暂停新增扫描且历史保留`（停扫 404、读端点与历史保留）；
   - 回退前端后重跑既有基线：`GovernanceQualityPanel.test.tsx` / `governanceQualityApi.test.ts` / `governanceQualityPanelInteractions.test.tsx` / `v15_ops_01.test.tsx` / `RetrievalEval.test.tsx`（按回退后版本）；
   - `git diff <base>..HEAD --stat` 核对仅涉及本单文件。

## 3. 移交清单

| 接收方 | 移交内容 | 文件 / 证据 |
|---|---|---|
| **B4 · GOV-01（质量契约）** | `gov01-quality-link/v1` 自动判定基线不变；新增 `confirm-link` 最小写面契约（admin / 可核条件 / 错误语义 / 幂等 / 不改状态）；拒绝样例 403/404/422 | `design.md` §2；`artifacts/confirm-link-sample.json`；`verification.md` |
| **A5 · INT-03（答案裁决）** | R14 只呈现 trace / 回链 / 状态；复检留痕与复发证据已备；**答案真值裁决与真实重放由 A5 执行**（L3.04 / L3.05） | `tasks.md` T06；`access-denial-recurrence.md` §2；待验表 |
| **R18 · L3 联合验收** | 反馈 → 问题 → 复权 / 复检 → 复发证据；真实浏览器待验项与复跑条件；J07/J08 保守隔离说明 | `baseline.md`、`verification.md`、`feedback-links.csv`、`J07-J08.md` |
| **B5 · CI 基线** | 测试节点变更：integration +2（既有文件）+ route auth +1；frontend +25（既有文件，无新增测试文件）；新增非测试源文件 1 个；`baseline.csv` 未改 | `tasks.md` §3 |

## 4. 未触碰纪律

- 未 push / 未开 PR / 未合并；未操作生产 / 共享环境；未联网外发；未伪造回执；未代签 G1–G5；
- 未新增 / 修改 alembic 迁移；未新增功能开关；未改权限模型 / 扫描规则 / OPS-01 导出语义（仅前端撤权清理与中文展示）；未删历史。
