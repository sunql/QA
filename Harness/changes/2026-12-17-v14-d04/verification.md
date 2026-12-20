# V1.4 D04 · 验证记录（verification）

- 日期：2026-12-19　｜　分支：`feat/v14-d04`　｜　代码基线 `5f6e6e99`（归档前代码提交末：`bcfe876f`；随后归档提交见 git log）
- 环境别名：`v14-d04`（见 `baseline.md §0`）；所有 pytest 经 `python3 /tmp/qa_pytest_lock.py` 串行；
- 未跑全量 unit（仓库纪律：本地/AI 执行体全量 unit 会挂起，不作门禁）。

## 1. 实测命令与退出码

| # | 命令（backend 目录，除注明外） | 退出码 | 结果 |
|---|---|---|---|
| 1 | 起始单元 7 套件（改动前） | 0 | 107 passed in 68.97s |
| 2 | 起始集成 2 套件（改动前） | 0 | 11 passed in 18.06s |
| 3 | **最终 D04 套件**（起始 9 套件 + `test_v14_d04_usage_gap.py` + `test_v14_d04_model_defaults.py` + `test_v14_d04_gaps.py`） | 0 | **152 passed in 70.38s** |
| 4 | 前端受影响测试（`vitest run ModelConfigPage.test.tsx api.test.ts App.test.tsx`，frontend 目录） | 0 | 3 files / **43 passed** |
| 5 | `npm run build`（frontend 目录） | 0 | tsc -b + vite build 成功 |
| 6 | `git diff --check` | 0 | 无空白错误 |
| 7 | 研究单元（model_selection / agent_execution / agent_ports / run_state） | 0 | 42 passed in 13.34s |
| 8 | `test_v14_d04_model_defaults.py` 单跑 | 0 | 6 passed in 4.15s |
| 9 | `test_v14_d04_usage_gap.py` + `test_v13_d04_usage_reconcile.py` | 0 | 18 passed in 7.70s |
| 10 | `test_v14_d04_gaps.py`（含研究/特征/DQ/导入/Embedding/Agent/亲和/并发） | 0 | 全部通过（并入 #3 的 152） |
| 11 | 既有受影响回归：`test_feature_rule_llm_parse.py`、`test_dq_rule_generate_llm_api.py`、`test_import_llm_enhancer.py`、`test_local_import_service.py`(unit/services) | 3 failed / 52 passed | 3 条既有失败见 §5（与本次改动无关） |
| 12 | 既有 wiki/rag 单元：`test_knowledge_rag_route.py`、`test_wiki_vector_service.py` | 0 | 22 passed |

复跑命令（#3）：

```bash
cd backend
PW=$(grep '^DATABASE_URL' .env | sed -E 's#.*://[^:]+:([^@]+)@.*#\1#')
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PW}@localhost:5434/qa_metadata_test_v14d04"
export DATABASE_URL="$TEST_DATABASE_URL" TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14d04" MILVUS_DB_NAME="qa_v14d04" LLM_TRUST_ENV=false
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_model_router.py app/tests/unit/test_embedding_service.py \
  app/tests/unit/test_llm_retry_policy.py app/tests/integration/test_v13_d04_route_policy.py \
  app/tests/integration/test_v13_d04_usage_reconcile.py app/tests/unit/test_v13_d04_concurrency_quota.py \
  app/tests/unit/test_v13_d04_retry_budget.py app/tests/unit/test_v13_d04_route_authorization.py \
  app/tests/unit/test_v13_d04_usage_reconcile.py \
  app/tests/unit/test_v14_d04_usage_gap.py \
  app/tests/integration/test_v14_d04_model_defaults.py \
  app/tests/integration/test_v14_d04_gaps.py
# 152 passed（exit 0）
```

## 2. 验收矩阵（D04-C01 – C05）

| 用例 | 条件与动作 | 判定依据 | 实测 |
|---|---|---|---|
| **D04-C01** | 空白新建 | 权重 10、阈值 0.05，显式值不覆盖 | ✅ **PASS**：`GET /models/defaults` 返回 10/0.05/8000（`test_get_defaults_returns_backend_single_source`）；空白 POST 落库 10/0.05（`test_blank_create_applies_weight_10_and_threshold_005`）；显式 7/0.25 不被覆盖（`test_explicit_values_are_not_overridden`）；历史 3/0.9 部分更新保留（`test_partial_update_keeps_existing_weight_and_threshold`）；前端新建读后端默认并显示 10/0.05（`ModelConfigPage.test.tsx` 新增 2 条） |
| **D04-C02** | 重试/降级 | 无重复计量且不扩大模型许可 | ✅ **PASS**：V1.3 R11–R27 回归通过（152 passed）；新增：研究 SQL 两阶段 2 次调用 1 行计量（`test_two_stage_calls_accumulate_into_single_usage_row`）；部分成功超时仍 1 行（`test_partial_success_timeout_still_recorded_once`）；研究受控空名单拒绝且 provider 0 次 + 显式模型同样拒绝（`TestResearchAuthorizationGate`）；Agent 直跑受控拒绝且 handler 0 次（`test_direct_run_denies_unauthorized_external_model`）；嵌入 `embedWithUsage` 不带 purpose 不双计（`test_embed_without_purpose_does_not_double_count`）；重试总预算/超时（`test_timeout_is_transient_and_retried_bounded`） |
| **D04-C03** | 一轮四次调用 | 并列展示轮数与四次调用费用 | ✅ **PASS**：`test_one_round_four_provider_calls_but_turn_count_counts_rows`：qaRound=1、4 次 provider 调用（plan/sql/chart_label/answer）、每次 0.00002 USD、合计 0.00008 USD、账本 3 行合计 0.00008 USD、tokenDelta=0；`round-vs-calls.csv` 并列列出轮数/调用/费用/行数/窗口状态；`v38-affinity-decision.md` 交 V38，**未改路由** |
| **D04-C04** | 未计量与无费用分开 | 每个差异有原因、责任人及复验方式 | ✅ **PASS**：`classifyUsageGap` 将 UNMETERED / COST_UNKNOWN / NO_COST_ZERO_PRICE / TOKEN_MISMATCH / MATCH 分开（`test_v14_d04_usage_gap.py`）；`unmetered-vs-no-cost.csv` 列每项原因/责任人/复验方式；特征规则未知模型 cost=0 且 `cost_source=unknown`（`test_unpriced_model_is_unknown_not_free`）；Embedding 行 cost=0/unknown；**真实供应商账单＝UNKNOWN 不写 0**（`provider-reconciliation.csv`、`reconcileProviderSummary` 缺字段不写 0 测试） |
| **D04-C05** | 并发超额 | 受限请求不调用外部模型 | ✅ **PASS**：`TestConcurrencyHardLimit::test_over_limit_waiter_cancelled_never_calls_provider`（limit=1 超额等待被取消 ⇒ provider 调用 0 次）；V1.3 R21/R22 并发不超发/取消不泄漏回归通过；R01 空名单 provider 0 次回归通过 |

## 3. 补测 / 回归清单

- 新增集成（真实 PG + 完整 API）：`test_v14_d04_model_defaults.py`（6 用例）、`test_v14_d04_gaps.py`（研究 SQL、研究许可、特征/DQ/导入、Embedding 门面、Agent 直跑、亲和四调用、并发上限等）。
- 新增单元（纯函数）：`test_v14_d04_usage_gap.py`（差异分类 + 供应商 unknown 对账）。
- 修改既有测试：`test_v13_d04_retry_budget.py` 增超时瞬态重试 1 条。
- 前端：`ModelConfigPage.test.tsx` 新增 2 条（后端默认值、编辑保留历史值）；`App.test.tsx` mock 补 `getModelDefaults`。

## 4. ⚠️ CI 基线动作项

**需重算 CI 基线**：本包新增 **2 个 integration 测试文件**（`app/tests/integration/test_v14_d04_model_defaults.py`、`app/tests/integration/test_v14_d04_gaps.py`）。按 `Harness/rules/测试规范.md`「目录分片稳定性」第 ④ 条，CI integration 分片按排序后下标 mod 4 切分 ⇒ 其后文件归属轮转一位 ⇒ 合并后须重算 `baseline.csv`。
（归档台账此前已累计待重算 +4；本包 +2 ⇒ 合计 +6，按纪律批次末统一重算一次。）

## 5. 未执行 / 环境限制 / 既有失败（不填本轮通过）

| 项 | 原因 | 复跑命令 |
|---|---|---|
| 全量 unit 套件 | 仓库纪律：本地/AI 全量会挂起，不作门禁 | CI 分片跑 `backend-unit` |
| 3 条 `test_local_import_service.py` 失败 | 既有替身 `PoisoningOntologyService.createProperty()` 不接受 `sync_embedding` 参数（本次未改该替身/执行导入路径，diff 未触及）；与 D04 无关 | `cd backend && .venv/bin/python -m pytest -q app/tests/services/test_local_import_service.py`（由既有维护方修替身） |
| `test_b03_wiki_vector_delete.py`（Milvus 套件） | 模块级守卫拒绝本地非独占端口 19530（既有环境约束） | 独占 Milvus 端口/实例后运行 |
| 真实供应商账单对账 | 无账单凭据；不得主动产生付费调用 | 导出脱敏汇总后调 `reconcileProviderSummary(rows, providerSummary=...)` |
| 生产灰度真实 provider 计数 | 不部署生产、不外发 | 发布负责人 / D07 清单 |
| 受控许可外部待验入口（doc_qa/报表/发现/合同/文档关系/DQ/特征/导入注入） | 入口无 datasourceId 或非表级 ACL 口径 | 产品口径确定后按 `test_v13_d04_route_policy.py` 模板补测 |
| 并发硬配额（编排 run 级） | A02/D05 域（V1.3 摘要 P2） | 与编排相关用例同跑 |

## 6. 下游接收

- A02 / B01 / D07：`call-inventory.csv`、`route-policy.csv`、`usage-diff.csv`、`reject-tests.md`；
- D10：`summary.md §6`（V30 实际行为、源码定位、回归结果）；
- V38 决策人：`v38-affinity-decision.md` + `round-vs-calls.csv`。

## CI 修复（2026-12-20，PR #258 七个作业红）

**根因**：D04.02 给 `EmbeddingService.generateEmbedding` / `embedWithUsage` 加了
`purpose`（及 `sessionId`）关键字参数，而**既有测试替身**（约 40+ 处，分布 39 个文件）
只接收 `text` ⇒ `TypeError: ... got an unexpected keyword argument 'purpose'`
⇒ 级联出 `worker failed` / `upload 422` / `kpi 'none'` 等大量 AssertionError。

**修法（只动测试，不动生产）**：
1. 给 40+ 个替身定义补 `**_kw`（`generateEmbedding` / `fakeGenerateEmbedding` /
   `fake_embed` / `fakeEmbed` / `_fakeGenerateEmbedding` / `_embedding` 命名变体），
   共 51 处 / 39 文件；
2. `test_rag_service.py:53` 的精确断言改为
   `assert_called_once_with("测试查询", purpose="document_rag_query")`（新调用形状）；
3. 未改任何生产代码、未改断言所依赖的行为。

**复跑**：6 个单测文件 **79 passed**；4 个集成文件 **71 passed**；
`test_document_type_dictionary` + `test_knowledge_rag_route` **18 passed**；
其余 28 个集成文件 **328 passed / 3 failed**（3 failed 均为 `_fakeGenerateEmbedding`
命名变体，已补）→ 复跑 `test_research_adapters` + 相关 **36 passed**。
