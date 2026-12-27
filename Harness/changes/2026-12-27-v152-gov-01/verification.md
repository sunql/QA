# B4 · GOV-01（V1.5.2）· Verification

- **代码 SHA**：`7aaf5be5`（基线 `e3729816`；分支 `feat/v152-b4`）
- **环境**：隔离 PG 5434 `qa_metadata_test_v152_b4`（不触碰 5433）、Neo4j `bolt://localhost:7688`、迁移头 `0233`
- **开关**：`ENABLE_GOV_QUALITY_SCAN=true`（测试夹具）· `ENABLE_OPS_METRICS=true`（联验夹具）
- **日期**：2026-12-27
- **说明**：接口 / 组件测试**不替代**真实部署与业务身份走查 ⇒ 未执行项见 §5 与 `L3-exceptions.md`

## 1. 命令与退出码

```bash
# 独立测试库
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_b4;" -c "CREATE DATABASE qa_metadata_test_v152_b4 OWNER qa_user;"'

cd <worktree>/backend
export TEST_NEO4J_URI='bolt://localhost:7688'
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_b4'
```

| 命令 | 退出码 | 结果 |
|---|---|---|
| `.venv/bin/python -m pytest app/tests/integration/test_v15_gov_01_quality_linkage.py -q` | **0** | **19 passed**, 1 warning, 24.28s（最终次 22.66s；均为同一代码） |
| `.venv/bin/python -m pytest app/tests/integration/test_v15_ops_01_ai_ops.py -q -k "显式降级 or 导出同权限 or 重复提交同一反馈 or 反馈追踪标识 or R11 or 多次模型调用 or 批准后进入正式分母 or 关闭入口"` | **0** | **8 passed, 19 deselected**, 32.91s |
| `.venv/bin/python -m pytest app/tests/integration/test_v15_ops_02_health_api.py -q -k "snapshot_marks_stale or notification_gate"` | **0** | **2 passed, 23 deselected**, 7.97s |
| `.venv/bin/python -m pytest app/tests/integration/test_governance_write_route_auth.py -q` | **0** | **120 passed**, 66.53s |
| `cd frontend && npx vitest run src/tests/GovernanceQualityPanel.test.tsx src/tests/governanceQualityApi.test.ts src/tests/governanceQualityPanelInteractions.test.tsx` | **0** | **3 files / 29 tests passed**（改动前同三文件 23 tests） |
| `cd frontend && npx vitest run --coverage` | **0** | **363 files / 3640 tests passed**；`All files` Stmts **88.98%** / Branch **82.69%** / Funcs **82.43%** / Lines **88.98%**；摘要**无 `Errors` 行** |
| `cd frontend && npx vitest run src/tests/ProcurementPendingDeliveryPage.test.tsx` | **0** | **5 passed**（已知既有 flaky 单独重跑确认；未改它） |
| `cd frontend && npx tsc --noEmit -p tsconfig.json` | **0** | 无类型错误 |
| `cd frontend && npm run build` | **0** | `tsc -b && vite build` 成功（✓ built in 4.61s） |
| `cd backend && .venv/bin/python -m ruff check <改动文件>` | **0** | All checks passed |
| `git diff --check` | **0** | 无空白错误 |
| `DATABASE_URL=<测试库> .venv/bin/alembic heads` | **0** | `0233 (head)`（单头；本包未新增 / 未修改迁移） |

> 测试环境备注：worktree 的 `frontend/node_modules` 符号链接原指向不存在的 `baseline-13/frontend/node_modules` ⇒
> 已按同批其它 worktree 做法改指主仓 `qa-system/frontend/node_modules`（未跟踪、未提交）。

## 2. 真实请求 / 响应样例（脱敏）

- 文件：`deliverables/quality-link-trace-sample.json`（由集成测试在隔离库真实请求生成）
- 关键映射：`caseId=1 → identifiers.feedbackId=1 / executionId=ce08ef7e-… / runId=run-ce08ef7e4608 / answerObjectKey=answer:ce08ef7e-… → linkedIssues`
- 关联判定实际值：
  - 问题 #1（`versionKey=exec:<executionId>`，`evidence.executionId=<executionId>`）⇒ `relation=CONFIRMED`, `versionMatch=true`, `matchedBy=["evidence.executionId","objectKey"]`
  - 问题 #2（同对象 `answer:<executionId>`，`versionKey=exec:<另一执行号>`，无显式证据）⇒ `relation=POSSIBLE`, `versionMatch=false`, `matchedBy=["objectKey"]`
- 回链参数：`navigation.backLink = {protocolVersion:"gov01-quality-link/v1", objectKey:"answer:<exec>", versionKey:"exec:<exec>", executionId, caseId:1, path:"/data-quality?tab=governanceQuality&objectKey=…&versionKey=…&executionId=…&caseId=1"}`
- 拒绝样例：非 admin `GET /ops-feedback/cases/1/trace` → **403**；不存在案件 `…/99999999/trace` → **404**
- 去重：同一执行重复提交反馈 2 次 → 导入后该执行案件数 **1**

## 3. 场景证据（预期 vs 实际）

| 场景 | 预期 | 实际 | 结论 | 证据（用例） |
|---|---|---|---|---|
| 同一对象同规则同版本扫描两次（C01） | 一个未解决问题，不重复派发 | 单行、同 id、`occurrence_count` 增长 | 通过（隔离） | `test_c01_…` |
| 无责任人 / 孤立对象 / 失效映射（C02） | 按类展示 + `maintenancePath` 前端路由 | `ONTOLOGY_ORPHAN` category/title/maintenancePath=`/ontology`；`OWNER_MISSING` 原因/责任人可见 | 通过（隔离+组件） | `test_c02_…`、`test_回链_问题详情…`、前端「去维护」用例 |
| 向量缺生效模型 / 扫描超时（C03） | `NOT_RUN` / `ERROR`，不记零不关单 | `VECTOR_VERSION=NOT_RUN`；`ASSET_OWNER=ERROR` + `status=PARTIAL`；原 OPEN 问题保持 OPEN、无关闭证据 | 通过（隔离） | `test_c03_*`（2 例）、`test_扫描与复检超时…` |
| 监控快照过期（L3.03 配合） | `unknown/isStale`，不显示正常 | OPS-02 过期用例通过 | 通过（引用） | `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct` |
| 跨部门 / 撤权看统计与详情（C04/L3.06） | 无隐藏对象计数 / 标题 / 版本 / 链接 / 下载 | `reader-b` 列表空集、`totalVisible=0`、详情 404 无标题/版本/backLink；真实 Bearer 撤权后 401/403；导出取件前撤权拒绝 | 通过（隔离） | `test_c04_*`（2 例）、`test_回链_回链参数…`、`test_回链_真实会话撤权…`、OPS-01 导出用例 |
| 修复 → 复检 → 复发（C05/L3.04） | 关闭有证明；复发保留前序历史；仍错保持开放 | `closeEvidence.recheck=NOT_HIT`、`RECHECK_CLOSED` 事件；复发 `REOPENED` 且 `DETECTED`/前序事件仍在；`RESOLVED` 复检仍命中 ⇒ `IN_PROGRESS`；复检超时 `ERROR` 不改状态 | 通过（隔离）；A5 真值待验 | `test_c05_*`（2 例）、`test_回链_问题详情…` |
| 七类正反样本（C06） | ≥14 条预期/实际对照，无重复派发 | 10 正 + 7 负逐条对照通过；`refreshed` 不新建 | 通过（隔离真栈） | `test_c06_七类…` |
| 权限不足 / 依赖不可用（C07） | 拒绝或待验，不扩权，未知≠成功 | 4 个写端点非 admin 403；`test_governance_write_route_auth.py` 120 passed；timeout 类别 ERROR | 通过（隔离） | `test_c07_…`、路由鉴权守卫 |
| 暂停新增扫描 / 不改业务数据（C08） | 停扫保留历史与原报告；不批量改业务数据 | 开关关 ⇒ `POST /scan` 404、读端点照常且条数/首批次不变；扫描后业务表字段零改写 | 通过（隔离）；独立窗口演练待验 | `test_c08_*`（2 例） |
| 连续两次扫描 + 修订后再扫（C09） | 不重复创建；复发可追溯 | 同 id 保持；修订后 CLOSED；再犯重开同一条并保留两类事件 | 通过（隔离） | `test_c06_复发重开且不新建问题` |
| 反馈 trace 映射 / 同对象异版本（L3.02） | `caseId→feedbackId→executionId→runId→issue`；异版本仅列为相关 | 见 §2 实际值：`CONFIRMED` vs `POSSIBLE` + `versionMatch`；`backLink` 齐备 | 通过（隔离）；D3 反馈页消费与真实走查待验 | `test_回链_反馈trace映射与同对象异版本仅列为相关` |
| 问题详情上下文（B4 主责） | 原运行 / 版本 / 责任人 / 原因 / 复检结果；admin 回链 | `sourceRun={executionId,runId,appKey,versionNo,sessionId}`；`remediation`；`responsibleUser` 派单后显示；`lastRecheck` 三态；admin `feedbackLinks=[case]`、普通用户 `[]` | 通过（隔离 + 组件） | `test_回链_问题详情…`、`GovernanceQualityPanel.test.tsx` |
| 回链过滤先过可见性 / 同对象异版本（C04/C09 回链） | `versionKey` 精确；无权空集 | `v1` 只回 v1、`v2` 只回 v2；`reader-b` 空集、404 无泄露 | 通过（隔离） | `test_回链_回链参数…` |
| D3/D4 协核：两次模型调用 / 重试反馈 / 重放 / 旧未知 / 导出（L3.05 配合） | 问答量与模型量分列；旧未知不误报；导出同权 + 撤权拒绝 | ops-01 定向 8 passed（含 `显式降级口径_历史未知单列`、`导出同权限…`、`重复提交同一反馈…`、`R11…`、`多次模型调用…`、`批准后进入正式分母…`、`关闭入口后数据保留…`、`反馈追踪标识…`） | 通过（隔离） | `/tmp/b4-pytest-ops01.log` 摘要；既有 `deliverables`（ops-01 归档） |

## 4. 前端覆盖与构建

- `vitest run --coverage`：**363 files / 3640 tests passed**，退出码 **0**，`All files` Funcs **82.43%**（≥80%），摘要**无 `Errors` 行**。
- 改动相关用例：`GovernanceQualityPanel.test.tsx` 11 passed、`governanceQualityApi.test.ts` 13 passed、`governanceQualityPanelInteractions.test.tsx` 5 passed。
- `npm run build` 退出码 0（`tsc -b && vite build`）。
- 已知既有 flaky `ProcurementPendingDeliveryPage.test.tsx` 已单独重跑：5 passed，退出码 0；**未改它**。

## 5. 待验 / 未执行（不代签）

| 项 | 状态 | 责任人 | 复跑条件 |
|---|---|---|---|
| 真实部署 + 浏览器走查（/data-quality 菜单 / 刷新 / 窄屏 / 键盘；/ops-dashboard → /usage → trace → 质量页） | 待验 | 前端 / 发布负责人 / 业务治理 | 有真实部署与浏览器环境后按 `tasks.md` T05 执行并留截图/网络响应 |
| D3 反馈页消费 `navigation.backLink.path` | 待验（本包未改反馈页） | D3 | D3 改 `OpsFeedbackPanel.tsx` 后，按 `L3-trace.csv` 复跑 L3.02/L3.05 |
| A5 原题 / 回放差异与业务真值 | 待验 | A5 / 业务 | A5 返回可复测原题、复测运行号与差异；B4 据复检证据更新状态并保留复发历史 |
| J07 无主内容 / J08 依赖未知回放与治理角色裁定 | 待验（保守隔离） | D1 / D2 / A5 / 治理负责人 | 裁定后按当前权限复验，不自动认领 / 不扩权 |
| 外部告警凭据与真实外发回执 | 待验（外发恒 0） | 运维 / 安全 | 签署 + 凭据后配置通道并回执（见 OPS-02 `alert-receipts.md`） |
| 独立窗口恢复演练（C08）/ 故障演练 | 待验（仅隔离） | 发布负责人 / 运维 | 授权窗口按 `rollback.md` 执行并记录前后版本 / 权限 / 业务 / 审计 |
| 生产真实数据规模与扫描耗时 | unknown | 运维 / 治理负责人 | 授权窗口在生产只读规模上测量；不得以隔离库数字外推 |
| G1–G5 签署 | **不代签** | 总控 / 业务 | — |
