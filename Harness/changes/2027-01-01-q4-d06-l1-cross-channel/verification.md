# Q4-D06 · verification ｜ 命令、退出码与实测读数

## 1　环境与命令

环境：`worktree .worktrees/q4-d06`（分支 `feat/q4-d06-l1-cross-channel`，基点 `c04a78ac`）；
隔离库 `localhost:5434/qa_metadata_test_q4d06`（`pg_restore` 5433 只读 dump 后 `tools/setup_world.py` 种入）；
运行解释器：`backend/.venv/bin/python`（软链主仓库）。

| 步骤 | 命令（在 `Harness/changes/2027-01-01-q4-d06-l1-cross-channel/tools`） | 退出码 | 结果 |
|---|---|---|---|
| 重置隔离库 | `psql ...5434 -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"` + `pg_restore ... /tmp/q4d06/qa_metadata_5433_clone.dump` | 0 | 克隆 23 users / 1 rule / 249 class / 9 semrel / 10 bobject / 7 llm / 7 app |
| 世界准备 | `python setup_world.py` → `logs/setup_world.log` | 0 | 待到货 422 探针；身份/数据集/下钻替身；`evidence/setup_world.json` |
| 两应用 + 第 1 行 | `python provision_apps.py` → `logs/provision_apps.log` | 0 | 采购 v1 绑规则；生产 v1 无规则；试运行 60/2、110/150=73.33、零计划无数据 |
| 第 2–3 行 | `python run_rows_admin.py` → `logs/run_rows_admin.log` | 0 | 通过 2 行 |
| 第 4–9 行 | `python run_rows_proc.py` → `logs/run_rows_proc.log` | 0 | 通过 6 行 |
| 第 10–18 行 | `python run_rows_receipts.py` → `logs/run_rows_receipts.log` | 0 | 通过 9 行；6 份回执 |
| 第 19–22 行 | `python run_rows_close.py` → `logs/run_rows_close.log` | 0 | 19 通过；20/21/22 失败（缺陷） |
| 第 23 行 | `python row_23_handoff.py` → `logs/row_23_handoff.log` | 0 | 脱敏交接件；扫描 0 命中 |
| 汇总 | `python build_report.py` → `logs/build_report.log` | 0 | 通过 20 / 失败 3 / 待验 0 / BLOCKED 0 |
| 前端契约 | `cd frontend && ./node_modules/.bin/vitest run src/pages/__tests__/v152_app02_entry.test.tsx src/tests/aiAppChatStore.test.tsx` → `logs/vitest_app02_entry.log` | 0 | 2 files / **36 tests passed** |
| 仓库自检 | `git diff --check` | 0 | 无空白错误 |

请求/响应原始记录（脱敏，无 Authorization 值）：`logs/requests.jsonl`（**269 次请求**；ASGI 进程内，无外部 HTTP）。

## 2　23 行实测结果（详见 `deliverables/l1-d06-actual-table.csv`）

| 行 | L1 | 结果 | 关键真实 ID / 读数 |
|---|---|---|---|
| 1 | L1.01 | 通过 | 采购 v1 `manifestDigest=d0887c73…`、试运行 runId `d4020159…`、60 件/2 行、规则 `PROCUREMENT_LINE_JUDGEMENT@1`；生产 v1 `manifestDigest=3f5f2386…`、runId `200a4ab1…`、110/150=73.33%、零计划 `NO_DATA`/无数据；非法字段/非法更新/草稿规则预检均 422 |
| 2 | L1.02 | 通过 | 并发发布状态 `[200,409]`，winner v2 / loser v3（仍 VALIDATED），修订 +1，audit +1，旧修订重发 409；改规则后旧评测 `EVAL_REPORT_CANDIDATE_MISMATCH`（校验 valid=false、发布 409）；坏版本/过期规则草稿写入 422 且版本数不变；旧修订 PUT 409 |
| 3 | L1.02 | 通过 | 灰度候选 v3（`GRAY`）命中甲；乙 v1 `STABLE`；丙 resolve/query 403、目录 total=0；旧灰度会话/查询/运行钉住 v3；撤灰后新会话/乙回 v1 |
| 4 | L1.03 | 通过 | `/me/ai-applications` total=1（procurement-readonly v1）；resolve 两次摘要一致；resolve→sessions→query 60/2；同会话再查会话 total 不变 |
| 5 | L1.03 | 通过 | 选择器同应用；`datasourceId` 伪造 422；禁用默认数据源（`data_source#1.is_active=false`）时应用仍 200/60 不伪造，而 chat-analysis 下钻 `UNAVAILABLE`（`BINDING_UNAVAILABLE`，total=null、rows=[]）；恢复后 60 |
| 6 | L1.04 | 通过 | A 2 行 60（`A:PO01:10`、`A:PO04:10` 各 30）；D2 `DUE_TODAY`、D3 `SETTLED`、D4 `MISSING_DATE`（anomaliesNoDate）、D7 `CLOSED_EXCLUDED`；D5 不出现；规则摘要 `d51192c9…`；引用 2 条 |
| 7 | L1.04 | 通过 | 甲 ⇒ 1 行 30（`A:PO01:10`）；越权 B ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`；无 D5 |
| 8 | L1.04 | 通过 | 重置 60；AB ⇒ 3 行 140（`A:PO01:10`+`A:PO04:10`+`B:PO01:10`）；规则 `factsDigest` 变、`ruleDigest` 不变；A 仍 60 且请求 B 403 |
| 9 | L1.04 | 通过 | runId 下钻 `READY` 2 行 60；改 object/metric/filter ⇒ 409 `ANALYSIS_TARGET_*`；收藏仅定义（无 rows/total/result）重开 2 行 60；report 导出/重登后下载/历史下钻均成功 |
| 10–12 | L1.05 | 通过 | 采购三端 6 个独立 ID（UI `c2d643ab…` / REST `1febe11…` / MCP `da5a6799…` 等）；事实 `A:PO01:10=30 件`、`A:PO04:10=30 件`；版本 v1；未授权 403 `APPLICATION_NOT_AUTHORIZED` 三端一致；REST/MCP 越权 `SCOPE_INSUFFICIENT`、缺参 `INVALID_ARGUMENT` |
| 13–15 | L1.05 | 通过 | 生产三端独立 ID（UI `4fe88a8e…` / REST `e48f9912…` / MCP `692fda2c…` 等）；`aggregate:line1,line2=73.33 %`；零计划运行 `NO_DATA`/无数据（开放面 value=null）；未授权/错误码同采购 |
| 16 | L1.05 | 通过 | 采购延迟 1.2s：生产先完成 73.33/110/150；迟到采购 60/2 不覆盖生产；runId/executionId 不串；跨应用证据 404；前端 store 用例通过 |
| 17 | L1.05 | 通过 | 110/150=73.33%；行比例平均 70.00% ≠ 73.33%；零计划 `NO_DATA`+「无数据」+value null；跨期 `line-cross-period` 仅在 2026-11 出现；他单位 `line-other-unit` 100%/1000 独立；缺维度 422 |
| 18 | L1.05 | 通过 | 关 ⇒ 无 `unifiedQuery` + `UNIFIED_QUERY_NOT_BOUND` 显式降级；开 `ai_application` ⇒ 有 `unifiedQuery`（source/queryHash/orgs/asOfDate）且无该原因；factsDigest 一致；恢复后一致 |
| 19 | L1.06 | 通过 | 登出 204、旧 Bearer 401；真实口令登录 200（mustChangePassword=false）；恢复会话/运行/证据只读成功；会话/运行计数不变；版本/角色/组织一致 |
| 20 | L1.06 | **失败** | 撤 B 后新查询/旧会话/下钻/收藏/报告/复制均 2 行 60；**`GET /runs/{preRunId}` 200 仍返回 `overdueQty=140`（含 `B:PO01:10`）⇒ D-Q4D06-01** |
| 21 | L1.06 | **失败** | 撤应用授权后 resolve/query/sessions/run/evidence 全 403/404、目录 total=0；**chat-analysis 下钻/收藏重开/报告下载/复制仍 200 返回 2 行 ⇒ D-Q4D06-02**；行末恢复授权成功 |
| 22 | L1.06 | **失败** | 发布待定 v3（60/2）→ 生产仍 73.33/110/150；回退 v1 成功；版本数不变、v1+v3 均 PUBLISHED、history 含 `published`/`rolled_back`、授权行未变、AB 仍 A 仅 60/2；**旧运行详情仍 200 返回 140 ⇒ D-Q4D06-01** |
| 23 | L1.06 | 通过 | `deliverables/d07-l3-handoff-identifiers.json/.md`；脱敏扫描 0 命中（Bearer/eyJ/sk-/连接串/口令/人名/邮箱/测试口令） |

## 3　六份独立回执（`deliverables/six-receipts.csv` + `deliverables/receipts/`）

| 回执 | 应用 | 端 | 身份 | runId（前 8） | executionId（前 8） | 版本 | 事实摘要 |
|---|---|---|---|---|---|---|---|
| proc-ui | procurement-readonly | UI | d06-proc-a | c2d643ab | cfeb72ff | v1 | A:PO01:10=30 件；A:PO04:10=30 件 |
| proc-rest | procurement-readonly | REST | d06-proc-a | 1dfebe11 | 882c1d42 | v1 | 同上 |
| proc-mcp | procurement-readonly | MCP | d06-proc-a | da5a6799 | afe33249 | v1 | 同上 |
| prod-ui | production-plan-attainment | UI | d06-prod | 4fe88a8e | 71f72170 | v1 | aggregate:line1,line2=73.33 % |
| prod-rest | production-plan-attainment | REST | d06-prod | e48f9912 | 4e4b2f44 | v1 | 同上 |
| prod-mcp | production-plan-attainment | MCP | d06-prod | 692fda2c | e8daba05 | v1 | 同上 |

三端事实元组相等、runId/executionId 两两不同、DB 运行快照（app/version/digest/principal/roles/orgScope）一致。

## 4　审计/零写入/共享 5433

- 委派审计（`audit_outbox` `open_api_delegation_created`）：共 24 行（ALLOW 18 / DENY 6，DENY 原因 `APPLICATION_NOT_AUTHORIZED`），无 `Bearer ` / `sk-` 明文（`deliverables/audit-evidence.json`）；
- 采购业务表（`procurement_chase_draft/line`、`procurement_rfq_draft`、`workflow_instance`、`business_command`、`approval_task`）：5434 与 5433 逐表相等，逐表增量 0（克隆基线本身有存量业务行，不是全 0）；
- 共享 5433 前后关键表一致（users 23 / ai_application 7 / version 1 / grant 0 / session 0 / run 0 / dataset_row 0 / rule 1 / class 249 / semrel 9 / bobject 10 / llm 7）⇒ `sharedUnchanged=true`；
- 零外发：LLM 为进程内替身；未连 Oracle/MySQL/Neo4j/Milvus；无外部 HTTP。

## 5　自检与待办

- 无产品代码改动；未改 i18n/题签/争议/真值数据；`git diff --check` exit 0；
- 失败 3 行（20/21/22）均因已复现缺陷（D-Q4D06-01 / D-Q4D06-02），复验条件见 `deliverables/defects-d06.md` 与 `deliverables/handoff-d07-d08.md`；
- 观察项：错误码粒度（O-Q4D06-01）、开放面零计划 fact 仅 value=null（O-Q4D06-02）、待到货 422 缺口（G-Q4D06-01）。
