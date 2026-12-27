# R14 · V1.5.2 第三批增补 — 反馈页回链与质量问题双向导航 · 基线

- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/D线/R14_反馈页回链与质量问题双向导航.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md`
- **补单对照**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md`（GOV-01 无人工确认整改关联写接口）
- **分支 / worktree**：`feat/v152-r14` / `.worktrees/v152-r14`
- **基线 HEAD**：`fe2fe77e`（`origin/main`；V1.5.2 全部 20 包合并 + 第 15 次 CI 基线重算）
- **起始差异**：`git status` 干净、与基线同 SHA（无本地差异）
- **迁移**：未新增 / 未修改；head 保持单一 `0233`
- **关联开放 PR**：本 worktree 未联网查询；基线已含 #329/#330/#331/#332 等本批前置合并，无本单在途 PR

## 1. 环境与口径（隔离）

| 项 | 值 |
|---|---|
| 平台 | macOS Darwin 27.4.0 |
| 后端测试 | `backend/.venv/bin/python -m pytest`（经 `~/.qa-tools/qa_pytest_lock.py` 串行锁） |
| 测试库 | PostgreSQL `localhost:5434/qa_metadata_test_v152_r14`（`TEST_DATABASE_URL` 显式导出；绝不触碰 5433 `qa_metadata`） |
| 图库 | Neo4j `TEST_NEO4J_URI=bolt://localhost:7688` |
| 前端 | `frontend/node_modules`（符号链接）；Vitest 2.1.9 + `npm run build` |
| 开关（测试内） | `ENABLE_GOV_QUALITY_SCAN=true`、`ENABLE_OPS_METRICS=true`（生产默认关；本包未新增开关） |
| 角色别名 | `ADMIN`=`X-User-Roles: admin`；`READER_A`=user/dept-a；`READER_B`=user/dept-b；撤权用例用真实 Bearer 会话 `seedUserWithSession` + `revokeAllSessions` |
| 对象 / 样本版本 | `gov01-quality-link/v1`、`ops01-feedback-trace/v1`；隔离样本为 uuid 执行号 + 占位标题 / 占位问题，无正文 / 令牌 / 连接串 |

## 2. 复用（零改动或仅引用）

- B4 既有：`backend/app/services/gov_quality/linkage.py`（`CONFIRMED`/`POSSIBLE`/`versionMatch`/`matchedBy`、`buildBackLink`）、`context.py`（原运行 / 复检结果 / 反馈回链）、`trace.py`（`navigation.backLink`）、`GovernanceQualityPanel.tsx` / `GovernanceQualityIssueDetail.tsx`。
- OPS-01 既有：`OpsFeedbackPanel.tsx` 追溯弹窗、`api/opsFeedback.ts`、`types/opsFeedback.ts`、`OpsMetricsPanel.tsx`。
- 既有测试与守卫：`test_v15_gov_01_quality_linkage.py`（19 用例）、`test_v15_ops_01_ai_ops.py`、`test_v15_ops_02_health_api.py`、`test_governance_write_route_auth.py`、前端 `GovernanceQualityPanel.test.tsx` 等。
- 既有前端分页模板 `useTablePagination()`；未新增 `api/*.ts` 导出函数；未新增测试文件。

## 3. 基线命令与结果（改造前）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest app/tests/integration/test_v15_gov_01_quality_linkage.py -q -p no:randomly` | 0 | 19 passed |
| `npm run test -- src/tests/GovernanceQualityPanel.test.tsx src/tests/governanceQualityApi.test.ts src/tests/governanceQualityPanelInteractions.test.tsx src/pages/__tests__/v15_ops_01.test.tsx` | 0 | 4 files / 36 passed |

## 4. 复现的第一处与预期不符（先复现后改）

| # | 位置 | 现状（基线） | 与预期不符 |
|---|---|---|---|
| M1 | `frontend/src/types/opsFeedback.ts` | `OpsFeedbackTrace.linkedIssues[]` 只有 `id/ruleKey/status/title/versionKey/owner`；`navigation` 无 `backLink` | 后端 trace 已返回 `relation / versionMatch / matchedBy` 与 `navigation.backLink`（B4 契约），前端类型映射丢失 ⇒ 授权回链被丢弃 |
| M2 | `frontend/src/components/ops/OpsFeedbackPanel.tsx` | 「打开质量问题台账」用裸 `trace.navigation.qualityPath`（无 objectKey/versionKey/executionId/caseId） | 反馈 → 质量问题无法定位到原反馈 / 原执行 / 版本 |
| M3 | `frontend/src/pages/quality/GovernanceQualityIssueDetail.tsx` | 关联强度只判 `relation === "CONFIRMED"` 即显示「经确认的整改关联」，不校验 `versionMatch`；`link.state` 直接显示 `APPROVED` 等英文 | 未过 `versionMatch` 的 CONFIRMED 也被展示为已确认；状态码未中文 |
| M4 | `frontend/src/pages/quality/GovernanceQualityPanel.tsx` | 回链 query 读取未做白名单 / 值校验；`caseId` / `issueId` 原样展示 / 判断；无失效清除入口 | 任意查询串可被带入页面逻辑；缺安全退路 |
| M5 | `frontend/src/pages/quality/GovernanceQualityPanel.tsx` | 「去反馈页」固定 `navigate("/retrieval-evals")` | 问题 → 反馈丢失 caseId，无法回到原反馈详情 |
| M6 | `frontend/src/components/ops/OpsFeedbackPanel.tsx` | `openTrace` 无请求序号 / 切换清空；trace 弹窗关联问题不区分 CONFIRMED/POSSIBLE；状态裸英文 `OPEN` | 迟到响应可覆盖新选中记录；POSSIBLE 与 CONFIRMED 展示不可区分 |
| M7 | `frontend/src/components/ops/OpsFeedbackPanel.tsx` / `GovernanceQualityPanel.tsx` / `OpsMetricsPanel.tsx` | 加载 / 追溯 / 导出遇到 401/403 后保留旧列表 / 旧追溯 / 旧指标与导出入口 | 撤权后残留旧证据 / 导出入口 |
| M8 | `backend/app/api/v1/gov_quality.py` | 只有 `scan / acknowledge / resolve / recheck` 写接口；无「人工确认整改关联」写面 | 审计补单要求 B4 最小补齐人工确认契约与测试；`CONFIRMED` 仅来自问题证据里的显式执行号 / 案件号 |

## 5. 实际组件定位（按现状，不重写）

- **反馈详情 / 追溯弹窗**：`frontend/src/components/ops/OpsFeedbackPanel.tsx`，挂载于 `RetrievalEvalPage`（路由 `/retrieval-evals`）。
- **`/ops-dashboard` 与 `/usage`**：挂载 `OpsMetricsPanel.tsx`（运营指标 + 执行明细 + 导出 CSV），不含反馈详情；本包只在撤权时补清旧指标 / 明细与导出入口，未把反馈弹窗搬到这两页。
- **质量联查**：`GovernanceQualityPanel.tsx`（`/data-quality?tab=governanceQuality`）+ `GovernanceQualityIssueDetail.tsx`。

## 6. 前置回执与依赖

- B4 归档：`Harness/changes/2026-12-27-v152-gov-01/`（`linkage.py` / `context.py` / trace 扩展；19 passed）。
- OPS-01 归档：`Harness/changes/2026-12-27-v152-ops-01/`（trace 协议、导出撤权）。
- 本单不等待 A5 真实回放 / 真实部署 / 浏览器环境即可完成隔离与组件级验证；缺项见 `tasks.md` / `J07-J08.md`。
