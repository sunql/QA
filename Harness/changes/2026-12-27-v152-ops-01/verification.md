# OPS-01 验证（verification）· V1.5.2 第 2 批

> 每条证据含 SHA / 环境 / 角色 / 开关 / 输入摘要 / 预期 / 实际 / 退出码 / 重试记录。
> **未执行 / 待验**单列在 §5，不静默通过、不降级验收标准。

## 1. 环境与基线

| 项 | 值 |
|---|---|
| 分支 / HEAD | `feat/v152-d3` @ `a625768c`（`origin/main`，含 A1/A2/D1 第 1 批合并） |
| worktree | `.worktrees/v152-d3` |
| 后端 | `backend/.venv/bin/python`（Python 3.12） |
| PostgreSQL | `localhost:5434` / `qa_metadata_test_v152_d3`（`qa-pg-a1`，专用可销毁库；**未碰 5433**） |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`） |
| 迁移 | `0233 (head)` 单一 head（`alembic heads` 实测）；本包**零迁移** |
| 开关 | `ENABLE_OPS_METRICS`（默认关；用例内按需开/关） |
| 串行 | `/tmp/qa_pytest_lock.py`（同机单 pytest） |
| 前端 | worktree `frontend`，独立 Vite（e2e 用 5174，不碰 5173 共享容器） |

## 2. 后端验证

### 2.1 命令

```bash
# 单元 + 开关两态
cd backend
APP_ENV=test python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_ops_01_metrics.py \
  app/tests/unit/test_feature_flags_two_state.py
# 结果：55 passed，exit 0（56.69s；unit 23 + feature_flags 32）

# 集成（真实 PG + 完整 API 链路）+ 相邻回归
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_d3' \
OPS01_V152_EVIDENCE_DIR='<worktree>/Harness/changes/2026-12-27-v152-ops-01/deliverables' \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_ops_01_metrics.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_v15_ops_01_ai_ops.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_v14_d04_model_defaults.py \
  app/tests/unit/test_v14_a04_recompute.py \
  app/tests/unit/test_v14_d04_usage_gap.py
```

### 2.2 结果（含重试记录）

| 轮次 | 命令 / 范围 | 结果 | 备注 |
|---|---|---|---|
| R0 | 集成文件首轮（26 例） | **25 passed, 1 failed**，exit 1 | 失败：`test_重复提交同一反馈不重复建案且用量不重复累计`，第二轮回 `scanned=1`（重复提交的反馈行未被执行号级排除，每轮重复扫描） |
| 修复 | `services/ops_feedback/service.py::ingestFeedback` 增加执行号排除 | — | 先暴露差异的断言 → 最小修复 |
| R1 | 失败用例 + 既有重复导入用例定向复跑 | **2 passed**，exit 0（4.01s） | 修复确认 |
| R2 | 全量组合（上 §2.1 七文件，含 R11） | **232 passed**，exit 0（164.96s） | 日志 `/tmp/v152_d3_backend.log`；分组见 §2.3 |
| R3 | 定向前端 3 文件 | **24 passed**，exit 0（3.50s） | `opsMetrics.test.ts` / `v15_ops_01.test.tsx` / `UsagePage.test.tsx` |
| R4 | 前端构建 `npm run build` | exit 0 | `tsc -b` + `vite build`（4557 modules） |
| R5 | 前端全量覆盖 `npx vitest run --coverage` | **350 files / 3456 tests passed**，exit 0 | 摘要 **Funcs 81.82% / Stmts 88.04% / Branch 82.64% / Lines 88.04%**，摘要**无 `Errors` 行**；日志 `/tmp/v152_d3_cov.log`、最终复跑 `/tmp/v152_d3_cov3.log`（均 exit 0）。重试记录：中间一次并发重负载复跑出现 4 条无关既有用例 `Test timed out in 15000ms`（`AdminWikiPagesPage` / `DataQualityRuleParamsPage` / `OntologyPage` ×2，非本包改动面），空闲后同命令复跑全绿 |
| R6 | 浏览器用例（Playwright，隔离 Vite 5174 + 浏览器层 mock） | **3 passed**，exit 0（16.6s） | `frontend/e2e/v152-ops-01.spec.ts`；证据 `deliverables/v152-ops-01-e2e-evidence.json` + `v152-ops-01-trace.png` |

### 2.3 R2 分组（最终）

| 文件 | 用例数 | 结果 |
|---|---:|---|
| `unit/test_v15_ops_01_metrics.py` | 23 | passed |
| `unit/test_feature_flags_two_state.py` | 32 | passed |
| `integration/test_v15_ops_01_ai_ops.py`（含 R11 新例） | 27 | passed |
| `integration/test_governance_write_route_auth.py`（含 export/trace 登记） | 115 | passed |
| `integration/test_v14_d04_model_defaults.py` | 6 | passed |
| `unit/test_v14_a04_recompute.py` | 21 | passed |
| `unit/test_v14_d04_usage_gap.py` | 8 | passed |
| **合计** | **232** | **232 passed / 0 failed**，exit 0 |

## 3. 关键断言明细（证据）

### 3.1 显式降级口径（C02 / 退出条件「历史未知不误报降级」）

用例：`test_v15_ops_01_ai_ops.py::test_显式降级口径_历史未知单列_不误报降级`
（真实 PG；`_seedExecution` 落 assistant 行 + token 流水；`_seedAppRun` 落 `ai_application_run.result.runContract.degradation`）

| 样本 | 实际分类 | degraded / known / reasons |
|---|---|---|
| 显式降级（`known=true, degraded=true, reasons=[UNIFIED_QUERY_NOT_BOUND]`） | `DEGRADED` | `true / true / [UNIFIED_QUERY_NOT_BOUND]` |
| 显式未降级（`known=true, degraded=false`） | `ANSWERED` | `false / true / []` |
| 历史运行（无 `runContract`）+ SQL + 缺发布号 | `ANSWERED`（旧代理误报 DEGRADED） | `null / false / []` |
| chat 执行 + SQL + 缺发布号 | `ANSWERED`（旧代理误报 DEGRADED） | `null / false / []` |

汇总断言：`degradedCount=1`、`degradationKnownCount=2`、`degradationUnknownCount=2`、`answeredCount=4`；
指标字典含 `degradationKnownCount / degradationUnknownCount` 且说明改为显式契约；
`deliverables/metric-diff.csv` 由该用例按**真实响应**落盘（旧代理 `degradedCount=4` → 新 `1`，delta `-3`）。

单测：`test_产出SQL但未绑定发布不再推断为降级而是历史未知`、`test_显式降级契约才记为降级`、
`test_显式未降级不计入降级`、`test_explicitDegradation读取显式契约并区分历史未知`、`test_导出CSV与明细同源同口径且不含正文`。

### 3.2 同权限导出与下载时重验（C06 / C07 / T04）

用例：`test_v15_ops_01_ai_ops.py::test_导出同权限_受限仅本人_管理员全量_取件前撤权`

| 步骤 | 身份 | 预期 | 实际 |
|---|---|---|---|
| 受限账号导出 | stub `analyst` | 仅本人执行；无跨组织行 / 无正文 | 200，`scope,self`，含本人 exec、不含他人 exec、不含「敏感正文」 |
| 管理员导出 | stub `admin` | 全量 | 200，`scope,admin`，含两名用户 exec |
| 真实 Bearer admin（撤角色前） | DB `admin` | 全量 | 200，`scope,admin`，含受限用户 exec |
| 真实 Bearer admin（撤角色后，同一 Bearer） | DB 角色已删 | 下载时重验 ⇒ 归为本人（无行） | 200，`scope,self`，不再含受限用户 exec |
| 真实 Bearer 受限（撤会话前） | DB `analyst` | 仅本人 | 200，`scope,self`，含本人 exec、不含他人 exec |
| 真实 Bearer 受限（吊销 `user_sessions` 后，同一 Bearer） | 会话已吊销 | 拒绝且不交付旧字节 | **401**，响应体不含 exec |

开关关闭（`test_ops_endpoints_404_when_disabled`、`test_关闭入口后数据与审批历史保留`）：
`/summary`、`/export`、`/ops-feedback/ingest`、`/ops-feedback/cases` 均 **404**；重开后案件仍
`APPROVED`、`officialSampleCount=1`、`/export` 与 `/summary` 200（回退不删数据、无新增业务副作用）。

### 3.3 重复反馈与用量分离去重（C04 / C09）

用例：`test_v15_ops_01_ai_ops.py::test_重复提交同一反馈不重复建案且用量不重复累计`

- 同一执行（2 次真实模型调用 / 200 tokens）经 **A2 真实入口 `POST /api/v1/answer-feedback`** 提交两条反馈（均 201）；
- 首轮导入：`created=1`、`skipped=1`；再导入：`scanned=0`、`created=0`；案件总数 **1**；
- 用量前后不变：`questionCount=1`、`totalTokens=200`（反馈去重与执行用量去重**分开**）；
- 重试记录：R0 首轮失败（`scanned=1`）⇒ 修复后 R1 通过（见 §2.2）。

### 3.4 反馈追踪标识与问题号回链（T02 / T03 / T07 / C05）

用例：`test_v15_ops_01_ai_ops.py::test_反馈追踪标识与问题号回链`

- 真实 PG 造数：执行 + A1 应用运行（`runId` / 显式降级 `STATIC_DATASET_NO_REFRESH`）+ 反馈 + 归因
  （`ownerPackage=B-数据线` / `firstFailureNote`）+ GOV-01 问题（`object_key=answer:<executionId>`）；
- `GET /ops-feedback/cases/{id}/trace` 200：`protocolVersion=ops01-feedback-trace/v1`；
  `identifiers` 含 `sampleKey/questionKey/feedbackId/executionId/runId/answerObjectKey`；
  `degradation{known=true,degraded=true,reasons=[STATIC_DATASET_NO_REFRESH]}`；
  `linkedIssues[0].id` = 问题号、`ruleKey=ANSWER_EVIDENCE_MISSING`；
  `navigation.qualityPath=/data-quality?tab=governanceQuality`、`originalExecutionId` = 原执行；
- 拒绝样例：非 admin ⇒ **403**；不存在案件 ⇒ **404**；
- 落盘 `deliverables/feedback-trace.json`（协议 / 字段 / 成功样例 / 拒绝样例 / 当前可用范围）。

### 3.5 既有回归（C01 / C02 / C03 / C07 / C08）

| 编号 | 节点 | 结果 |
|---|---|---|
| C01 | `test_多次模型调用只计一次问答量且取消独立统计`（questionCount=2、modelCallCount=4、totalTokens=400、cancelledCount=1、answeredCount=1） | passed |
| C02 | `test_空期间零分母显示无数据`（state=NO_DATA；比率 value=null）、`test_拒绝与无答案分类并可复算`（REJECTED=1/NO_ANSWER=1，明细可复算） | passed |
| C03 | `integration/test_v14_d04_model_defaults.py`（模型默认值不被覆盖，A 线契约，6 passed）、`unit/test_v14_d04_usage_gap.py`（8 passed）、`unit/test_v14_a04_recompute.py`（21 passed）、`test_多次模型调用...`（Token/Cost 逐次一致） | passed |
| C04/C05/C09 | `test_重复导入不重复建案且未批准不进正式分母`、`test_批准后进入正式分母且重放不重复入题`、`test_未审批时尝试正式回放被拒绝`（409）、`test_正式分母按唯一题数而非案件数`、`test_版本对比给出重放前后逐字段差异`（m-1→m-2） | passed |
| C06 | `test_受限运营账号看不到跨组织明细`、`test_执行明细不含正文`、`test_反馈案件不含用户备注原文`、新增导出用例 | passed |
| C07 | `test_反馈闭环写入口拒绝非管理员`（403）、`test_反馈闭环读入口拒绝非管理员`（403）、trace 403/404、开关 404 | passed |
| C08 | `test_关闭入口后数据与审批历史保留`（扩展 `/export` 404/恢复 200） | passed |

### 3.6 R11 应用运营（APP-02 增补 · P1 单列）

用例：`test_v15_ops_01_ai_ops.py::test_R11_应用事件字段与重复读取不增计_重放保留新旧关联`

| 项 | 输入 / 操作 | 预期 | 实际 |
|---|---|---|---|
| 事件字段 | APP-02 `appKey/versionNo/sessionId/runId/executionId` + A3 显式降级 | 明细 / 导出 / 对比 / trace 均带 `runId`，应用/版本/会话键齐全 | 明细 `runId=originalRunId/replayRunId`、`appKey=deg-…`、`versionNo=1`、`sessionId=s-r11-1`；导出 CSV 表头含 `runId` |
| 同一回答 2 次调用 | 原执行 2 次模型调用（100 token × 2） | `questionCount` 按执行去重；`modelCallCount=2`、`totalTokens=200` | ✅（与重放合计见下） |
| 反馈重试 | 走 A2 真实入口提交同一执行反馈 2 次；缺 `executionId` | 缺 `executionId` ⇒ 422；重复提交 ⇒ `created=1, skipped=1`，再导入 `scanned=0`，案件 1 | ✅ |
| 一次重放 | 批准后登记重放（新模型 `m-2`，1 次调用）并批准重放案件 | 原案 `replayExecutionId`、重放案 `replayOfCaseId`、同 `sampleKey`；正式分母 `officialSampleCount=1`、`approvedCaseCount=2` | ✅；对比 `delta.modelCallCount=-1`、`totalTokens=-100`、before/after `runId` 正确 |
| 重复渲染 / 恢复 | 连续两次 GET `/summary`、`/executions`、`/export` | 结果一致；`executionCount=2`、`questionCount=2`、`modelCallCount=3`、`totalTokens=300`；`ai_application_run` 行数 2→2（不增） | ✅ |
| 撤权后重放 / 导出 | 非 admin 调 `/replay`、`/comparison`；真实 Bearer 撤角色 / 吊销会话 | 403 / 401；不暴露旧行；导出与页面范围集合一致 | ✅（`test_导出同权限_...` 新增 `/executions` 集合 == 导出集合 + 撤角色后 feedback 读面 403） |
| 边界 | 检查首页 / 会话存储 / 用量采集 | 未改首页、未建应用会话存储、未重复采集 | ✅ 零改动（无 HomeDashboard / 新存储文件） |
| 真值接 A3 R1/R2 / 权限接 D2 R5 / 质量等 B4 | 上游未合并 / 未启动 | 单列待联，不阻塞 P0 | ⏳ 待联 |

落盘：`deliverables/app-event-fields.json`（协议 `ops01-app-event-fields/v1`，字段 / 去重 / 边界 /
成功与重放样例 / 拒绝样例 / 重复读取观测）；`deliverables/feedback-trace.json` 含 `replaySample`。

## 4. 前端验证

| 项 | 结果 |
|---|---|
| `npx vitest run src/api/__tests__/opsMetrics.test.ts src/pages/__tests__/v15_ops_01.test.tsx src/tests/UsagePage.test.tsx` | **24 passed**，exit 0 |
| `npm run build` | exit 0（`tsc -b` + `vite build`） |
| `npx vitest run --coverage`（全量） | **350 files / 3456 tests passed**，exit 0；Funcs **81.82%** / Stmts 88.04% / Branch 82.64% / Lines 88.04%；摘要无 `Errors` 行 |
| `npx playwright test e2e/v152-ops-01.spec.ts --config .playwright.tmp.config.ts`（隔离 Vite 5174） | **3 passed**，exit 0 |

新增断言：
- `src/api/__tests__/opsMetrics.test.ts`：`fetchOpsMetricsExport`（blob / params 透传）、
  `fetchOpsFeedbackTrace`（真实现 + 只 mock `httpClient`）；
- `src/pages/__tests__/v15_ops_01.test.tsx`：追溯弹窗展示标识 / 已关联问题号 /
  「打开质量问题台账」`href=/data-quality?tab=governanceQuality` /「回到原题（评测页）」`href=/retrieval-evals`；
- `e2e/v152-ops-01.spec.ts`（浏览器层 mock）：
  1. 管理员：`/ops-dashboard` 看到 `exec-own` + `exec-other`、「降级状态未知」、导出 200 `scope,admin`；
  2. 受限 `analyst`：`/ops-dashboard` 只看到 `exec-own`（`exec-other` 计数 0），导出 200 `scope,self` 且 CSV 不含 `exec-other`；
  3. 反馈追溯弹窗：反馈 → 问题 `#42` → 原题 `answer:exec-own`，两个链接 href 正确；`page.reload()` 后可复现。

> 上述 e2e **是浏览器层 mock**（不连接真实后端/DB；图表与列表由内置响应提供）。
> 真实后端权限 / 撤权证据是 §3.2 的真实 PG 集成用例；真实全栈浏览器走查仍列 §5 待验。

## 5. 未执行 / 待验（单列，不静默通过）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| **真实全栈浏览器走查**（/ops-dashboard、/usage、/retrieval-evals 从**菜单**进入、窄屏、键盘、真实身份） | `localhost:5173` 为共享既有容器（非本 worktree 构建）；不触碰生产/共享环境 | 本包 / 前端负责人 / 发布负责人 | 起隔离前后端栈 + 真实身份；按 `e2e/v152-ops-01.spec.ts` 用例真实化后执行 |
| **B4 整改回链联调**（问题号自动回填 / 列表联动） | B4 · GOV-01 属第 3 批未启动 | B4 | B4 启动后按 `feedback-trace.json` 协议消费 `answerObjectKey` / `linkedIssues` 并回执 |
| **A5 正式评分消费 `degradation*`** | A5 第 3 批未启动；本包已交口径与样本 | A5 | A5 接收 `metric-diff.csv` 并回执 |
| **生产环境验证 / 灰度** | 本包不触碰生产 | 发布负责人 | 灰度窗口 + 开关审批 |
| **模型配置面改动验证**（若 A 线本轮改模型创建） | 本包未改模型配置面 | A 线 | 若模型面有改动，复跑 `test_v14_d04_model_defaults.py` |
| **R11 真值接 A3 R1/R2** | A3 第二批未合并；已交 `app-event-fields.json` 与统计口径 | A3 · CHAT-02 | A3 交 `query-trace.json` / R1/R2 回执后按同运行号对账（P1 不阻塞 P0） |
| **R11 权限接 D2 R5** | D2 R5 未合入；已用 D1 真实 Bearer 撤角色 / 吊销会话前置验证 | D2 · INT-05 | D2 交 `permission-replay.csv` 回执后复跑 |
| **R11 质量状态等 B4** | `feedback-trace.json`（含重放样例）已交；B4 未返回状态 | B4 · GOV-01 | B4 返回问题状态后回填；不等 B4 整包 |
| **CI 基线节点数重算** | 本包仅扩展既有测试（无新增后端 integration 文件），但节点数增加 | B5 · INT-08 | 合并后按 P0-06 流程重算；本包未改 `baseline.csv` |
| **测试跳过** | 本包指定后端/前端套件 skipped = 0 | — | — |

## 6. 提交与环境对照

| 项 | 值 |
|---|---|
| 代码提交 | `23a8562e` `feat(ops01): V1.5.2 显式降级口径、同权限导出、反馈追踪与 R11 应用运营` |
| 归档提交 | `docs(ops01): V1.5.2 归档与交付（metric-diff / feedback-trace / export-auth / app-event-fields）` |
| 迁移 | 无（head 仍 `0233`） |
| 新开关 | 无 |
| push / PR / 合并 / 生产 | **均未做**（由主控处理） |
