# OPS-01 验证（verification）

> 每条 C 编号对应**真实测试节点**（文件 + 用例名）、命令、退出码、实际结果。
> **未跑 / 跳过 / 依赖不齐的项单列在 §4**，不静默通过。

## 1. 环境

| 项 | 值 |
|---|---|
| 分支 / 基线 | `feat/v15-ops01` @ `05bd638d`（`origin/main`） |
| worktree | `.worktrees/v153-e` |
| 后端 | `backend/.venv/bin/python`（Python 3.12） |
| PostgreSQL | `localhost:5433` / `qa_metadata_test_v153e`（⚠️ 见 §4 端口偏差） |
| Neo4j | `bolt://localhost:7688`（容器 `qa-neo4j-test`） |
| Milvus | `http://127.0.0.1:19530`（容器 `qa-milvus`） |
| alembic head | `0232 (head)`（**单一 head**，见 §2） |
| 开关 | `ENABLE_OPS_METRICS`（默认关；用例内按需开/关） |

## 2. 迁移

```
$ cd backend && DATABASE_URL=... alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0229 -> 0232, 0232：反馈闭环案件与事件表（OPS-01 · V1.5.1 D 线）。

$ alembic heads
0232 (head)
```

- **单一 head**：`0232`（`down_revision = "0229"`）；
- ⚠️ 主线合入 ONT-08（0230）/ GOV-01（0231）后需改 `down_revision`（见 `tasks.md` §4）；
- 存量行**零改写**：本迁移只建两张新表，不 UPDATE / DELETE 任何既有行；
- downgrade 会删表 ⇒ 回退前须导出（见 `rollback.md` §3）。

## 3. 后端测试

命令（串行，带仓内 pytest 锁）：

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_v153e"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v153e"
export MILVUS_URI="http://127.0.0.1:19530"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_ops_01_metrics.py \
  app/tests/integration/test_v15_ops_01_ai_ops.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_v14_d04_model_defaults.py \
  app/tests/unit/test_v14_a04_recompute.py \
  app/tests/unit/test_v14_d04_usage_gap.py
```

**结果**：**199 passed**，退出码 **0**（耗时 148.24s）。

### 3.1 分组结果

| 分组 | 文件 | 用例数 | 结果 |
|---|---|---|---|
| 运营指标单测 | `app/tests/unit/test_v15_ops_01_metrics.py` | 19 | **passed** |
| 反馈闭环 + 端点集成 | `app/tests/integration/test_v15_ops_01_ai_ops.py` | 22 | **passed** |
| 开关两态表（回归） | `app/tests/unit/test_feature_flags_two_state.py` | 28 | **passed** |
| 治理路由鉴权守卫（回归） | `app/tests/integration/test_governance_write_route_auth.py` | 95 | **passed** |
| 相邻能力回归 · 模型默认值 | `app/tests/integration/test_v14_d04_model_defaults.py` | 6 | **passed** |
| 相邻能力回归 · 评分器重算 | `app/tests/unit/test_v14_a04_recompute.py` | 21 | **passed** |
| 相邻能力回归 · 用量缺口 | `app/tests/unit/test_v14_d04_usage_gap.py` | 8 | **passed** |
| **合计** | — | **199** | **199 passed / 0 failed**，exit 0 |

## 4. 前端测试

```bash
cd frontend
npm ci
npx tsc -b                # exit 0
npm run build             # exit 0
npm test                  # exit 0
```

| 项 | 结果 |
|---|---|
| `npx tsc -b` | **exit 0** |
| `npm run build` | **exit 0** |
| `npm test`（全量） | **335 files / 3283 tests passed**，exit 0 |
| 本包新增 · API 层（真实现 + mock httpClient） | `src/api/__tests__/opsMetrics.test.ts` — **7 passed** |
| 本包新增 · 组件级 | `src/pages/__tests__/v15_ops_01.test.tsx` — **6 passed** |
| 既有回归 · `src/tests/UsagePage.test.tsx` | **8 passed**（因用量页新增运营面板，测试补了 API mock 并把「刷新」按钮查询改为 `getAllByRole(...)[0]`，见 `summary.md` §4） |
| 既有守卫 · `src/tests/listPaginationTemplate.test.ts` | **passed**（本包两个新组件改走 `useTablePagination()` 通用模板） |

## 5. 关键断言明细（证据）

### 5.1 执行量与用量对账（C01）

用例：`test_v15_ops_01_ai_ops.py::test_多次模型调用只计一次问答量且取消独立统计`

| 落库事实 | 期望 | 实际 |
|---|---|---|
| 执行 A（3 次模型调用，各 100 token） | 问答量 1、模型调用 3 | ✅ |
| 执行 B（1 次模型调用，`interrupted=true`） | 取消独立计 1、不计入已回答 | ✅ |
| 合计 | questionCount=2、modelCallCount=4、totalTokens=400、cancelledCount=1、answeredCount=1、retriedExecutionCount=1 | ✅ |

⇒ **实际调用不漏计**（4 次调用全部计量）、**问答量去重**（2 次问答）、
**取消独立统计**。

### 5.2 零分母（C02）

用例：`test_空期间零分母显示无数据`、`test_拒绝与无答案分类并可复算`

- 空窗口 ⇒ `state = NO_DATA`，`reason = NO_EXECUTION_IN_SCOPE`；
- `retrievalHitRate` / `sqlSuccessRate` / `responseTimeP50Ms` 三项
  `value = null` 且 `state = NO_DATA` ⇒ **不显示 0%**；
- 分类明细：`REJECTED`（有调用无回答）与 `NO_ANSWER`（有行无正文）各 1，
  与汇总里的 `rejectedCount` / `noAnswerCount` 一致 ⇒ **明细可复算**。

### 5.3 重复导入与重放不重复入题（C04 / C09）

用例：`test_重复导入不重复建案且未批准不进正式分母`、
`test_批准后进入正式分母且重放不重复入题`、`test_正式分母按唯一题数而非案件数`

| 断言 | 实际 |
|---|---|
| 二次导入 `created` / `scanned` | 0 / 0（已导入的不再进批次） |
| 案件总数 | 1（**不重复建案**） |
| 未批准时 `officialSampleCount` | 0（**未批样本不进正式得分**） |
| 未审批时登记正式重放 | **409** `CASE_NOT_APPROVED` |
| 批准后 `officialSampleCount` | 1 |
| 重放后 `officialSampleCount` | **仍为 1**（重放**不重复入题**） |
| 重放案件 `sampleKey` / `replayOfCaseId` | 与原案件同 `sampleKey`、指向原案件 |
| 误操作：两个案件都批准 | `approvedCaseCount = 2` 但 `officialSampleCount = 1` |

### 5.4 首个失败保留与可追溯（C05）

用例：`test_批准后进入正式分母且重放不重复入题`

- 归因写入 `ownerPackage = "B-语义线"`、`firstFailureNote = "首个失败：达成率算成行比例平均"`；
- 重放登记后，原案件的 `firstFailureNote` **仍在**（不被覆盖）、`ownerPackage` 仍在、
  `replayExecutionId` 已登记；
- 事件流含 `ATTRIBUTED` / `APPROVED` / `REPLAY_REGISTERED` ⇒ **审批与重跑历史可查**。

### 5.4b 版本对比（重放前后，C05 / C09）

用例：`test_版本对比给出重放前后逐字段差异`

- 原执行：3 次调用 / 300 token / 200ms / 模型 `m-1`；重放执行：1 次调用 /
  100 token / 50ms / 模型 `m-2`；
- `GET /ops-feedback/cases/{id}/comparison` 返回
  `delta.modelCallCount = -2`、`delta.latencyMs = -150`、
  `delta.totalTokens = -200`，且 `before` / `after` 的模型名分别命中
  ⇒ **新旧结果可对比**。

### 5.5 权限与脱敏（C06 / C07）

用例：`test_受限运营账号看不到跨组织明细`、`test_反馈闭环写入口拒绝非管理员`、
`test_反馈闭环读入口拒绝非管理员`、`test_执行明细不含正文`、
`test_反馈案件不含用户备注原文`

- 非 admin 汇总只含自己的 1 条执行，明细 `userId` 集合 = 自己；admin 看到的更多
  ⇒ **受限账号被收窄**；
- 反馈闭环读写端点对非 admin 均 **403**；
- 明细行**没有** `content` / `question` / `comment` 字段；案件负载里
  「敏感内容」字符串不出现 ⇒ **默认脱敏在服务端闭合**。

### 5.6 回退与恢复（C08）

用例：`test_ops_endpoints_404_when_disabled`、`test_关闭入口后数据与审批历史保留`

- 关开关 ⇒ summary / cases 均 **404**；
- 重新开开关 ⇒ 案件仍在、`state = APPROVED`、`officialSampleCount = 1`
  ⇒ **回退不删数据**（审批历史保留）。

## 6. 未执行 / 跳过项（**单列，不静默通过**）

| 项 | 状态 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|---|
| **Playwright E2E**（`e2e/v15_ops_01.spec.ts`） | **未写、未跑** | 本环境无浏览器；前端证据为组件级渲染 + `tsc` + `build` + vitest | 前端负责人 | 有浏览器环境时补 spec 并跑 `npm run test:e2e` |
| **生产环境验证** | **未跑** | 本包不触碰生产 | 发布负责人 | 灰度窗口 |
| **导出端点（导出沿用同等权限）** | **未实现** | 配额紧张期不扩大攻击面；导出必须复用 `OpsScope.forUser` | 本包 / 主控 | 端点落地后补同权限用例 |
| **模型默认值不被覆盖（C03 的一部分）** | **引用既有证据** | 属模型配置面（A 线 / V14-D04），本包未改模型创建路径 | A 线 | 引用 `test_v14_d04_model_defaults.py` |
| **CI 基线重算** | **未做（本包不改 `baseline.csv`）** | 新增 2 个后端测试文件 ⇒ CI 预期报 `CI_SURFACE_CHANGED`（exit 6） | INT-08 | 按 P0-06 流程重算分片与基线 |
| **降级（DEGRADED）精确判定** | **代理口径** | 仓库无逐执行降级标记列 | A 线（接口需求） | A 线落显式标记后改判定并重跑 C02/C05 |
| **数据库端口 5434** | **偏差，已按实际执行** | 本机 5434 **无监听**，PostgreSQL 实际在 **5433**（`qa-postgres` 容器） | 平台管理员 | 若环境改为 5434，按 `baseline.md` §1 的 URL 复跑 |
| **真实浏览器截图 / 深链 / 窄屏 / 中英文** | **未跑** | 同 Playwright 项 | 前端负责人 | 同上 |

## 7. 提交与环境对照

| 项 | 值 |
|---|---|
| 提交（内核） | `01fff81d` feat(v15-ops01): 运营指标聚合内核 |
| 提交（闭环 + 端点） | `327e26b0` feat(v15-ops01): 反馈闭环 + 运营端点 |
| 提交（前端） | `d484aa2e` feat(v15-ops01): 前端运营与反馈面板 |
| 提交（归档） | 见 `summary.md` §6 |
| 迁移 | `0232`（`down_revision = "0229"`） |
| 新增开关 | `ENABLE_OPS_METRICS`（**默认关**） |
| push / PR / 合并 | **均未做**（由主控处理） |
