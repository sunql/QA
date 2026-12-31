# Q4-A02 · 语义、规则和文档证据联合校验 · baseline

- 任务：**Q4-A02**（第四批 V1.3 · A 线 · W1）｜日期 2026-12-31
- 候选 SHA：`7d521874`（= main，第四批 W0 全部已合入）｜分支 `feat/q4-a02-semantic-rule-doc-check`
- 产物目录：`Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/`（本包独占）
- 纪律：**未代签、未改产品代码、未改题库 / 金标、未写 5433、未写 5434 以外库、未合并 / 未推 main / 未发版 / 未开 PR**

---

## 1　工作区与命令前置

| 项 | 值 |
|---|---|
| worktree | `.worktrees/q4-a02` |
| 基点 | `7d521874`（= main；A01 已合入）｜上游 B03 `6fb6b3ee` 为祖先（`git merge-base --is-ancestor` 成立） |
| Python | `backend/.venv/bin/python`（软链到主仓库 venv）——**不用 `uv run`** |
| 测试库 | `localhost:5434/qa_metadata_test_q4a02`（本包专用，alembic **0235**） |
| 生产元库 | `localhost:5433/qa_metadata`（**只读 SELECT**，工具内置 `_readOnly` 守卫） |
| Neo4j | `localhost:7688`（本包未用） |
| CI 测试面 | **零变化**（本包未新增 / 未修改 `backend/app/tests/**`、未改 `.github/**`、未改 CI 基线文件） |

## 2　上游输入（本包的唯一外部输入）

| 上游 | 位置 | 本包取用 |
|---|---|---|
| **Q4-A01** | `Harness/changes/2026-12-31-q4-a01-fusion-measure/` | `artifacts/rescore-after-review-fix/mode-results.csv`（**32 键**四模式结果表，**按列名解析**，适配新增的 `exec_status` / `a04_status` / `retry_attempts` 三列） |
| **Q4-B03** | `Harness/changes/2026-12-31-q4-b03-authz-denominator/` | 授权矩阵结论（726 格 / 185 无法判定）与**三套检索分母**口径 ⇒ 本包按「分母先定身份」纪律，不混用 |
| **Q4-D01** | `Harness/changes/2026-12-31-q4-d01-authorization-continuation/` | 26 条分批审批清单（`deliverables/approval-checklist.csv`）⇒ 本包每条不一致项挂到对应审批项 |
| **Q4-D03** | `Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/` | 013/014「同值异义 · 待裁定」登记；规则链 7 环节断点 |

## 3　事实基线（5433 只读 SELECT 实测，2026-12-31）

### 3.1 规则层

| 表 / 载体 | 读数 | 含义 |
|---|---|---|
| `business_rule_set` | **0 行**（19 列齐备：`approved_by` / `published_by` / `approved_at` / `effective_from` / `effective_to` / `approved_digest`） | **无任何获准业务规则**（D03 R1/R3） |
| `Harness/changes/2026-12-27-v152-r13/approved-rules.json` | `rules: []`，`authorization.businessApproval = "absent"` | 正式口径的规则登记为空 ⇒ 规则相关变化恒记 `UNTRACEABLE` |
| `feature_rule` / `data_layer_rule` / `data_quality_rule` | 4 / 7 / 6 行 | **另一套规则系统**（特征风险 / 分层命名 / 数据质量），与 `business_rule_set` 无 FK、代码也不互调 ⇒ 与本题无关 |
| `app/services/business_rule/procurement_rules.py` | 代码级决策表 `PROCUREMENT_RULE_TEMPLATE`（6 行：逾期 / 临界交期 / 缺日期 / 已关闭 / 收齐 / 正常未交） | **唯一覆盖「逾期分类」的口径载体**，但**未获准**、无种子脚本、`business_rule_set` 里没有对应行 |

### 3.2 语义层

| 表 | 读数 | 关键事实 |
|---|---|---|
| `ontology_metric` | 12 行 | **无 `unit` 列**；11 行 `status=DRAFT`、`owner=system-backfill`；1 行 `PUBLISHED`（`KPI_COST_SAVING`，owner=孙启琳）；`target_class_id` **全 NULL** |
| `kpi_catalog` | 12 行 | **有 `unit` / `denominator` / `grain` / `data_source` / `owner`（业务部门）**；**12/12 `PUBLISHED`**；`metric_id` 12/12 非空 ⇒ 与 `ontology_metric` 一一对应 |
| `semantic_release` | 9 行（3 ACTIVE / 2 DRAFT / 1 VALIDATED / 3 ARCHIVED） | **13 列无批准人字段** ⇒ 「仅存在 ≠ 已批准」；PROCUREMENT 域唯一 ACTIVE 版本 = `v-m2p2-defect-rate-1`（note 写明其余 KPI 按 G1 裁决 skip-blocked） |
| `ontology_property` | 10405 行，其中 **`unit` 非空仅 2 行** | 单位在语义层几乎无处登记 |
| `data_domain` | 5 行 | `PROCUREMENT.primary_org_id=2`；`ASSET` / `LOGISTICS` 的 `primary_org_id` 为 NULL |
| `business_object` | 10 行 | `published_release_id` **全 NULL** ⇒ `publishStatus` 全「未知」；`PR.header_class_id` 为 NULL |
| `roles` / `users` / `l3_acl` | 2 / 15 / **0** | 只有 `admin` / `user`；`users.restricted_access=true` **0 行** |

### 3.3 文档层

| 载体 | 读数 |
|---|---|
| `document_catalog` | 75 行（L1 49 / L2 15 / L3 11，全 ACTIVE）；**`DOC-EVAL-001` = L1**（中远供应链采购合同，ACTIVE，`ai_context_enabled=true`）；**`DOC-EVAL-002` = L2**（博远机械采购合同） |
| `POLICY-PROC-001` | **不在 5433** ⇒ 它是**评测夹具**（`policy_fixture.seedPolicyDocument` 运行时播种），非业务真值 |
| `backend/scripts/eval/golden.json` | `documents[].penaltyRate`：**`DOC-EVAL-001` = `"0.3%"`**；`cases[]` 的 `locatorAnchors` **不含任何 `clause-` 形态** ⇒ FUSION-015~020 的 `#clause-N` 锚点不可核 |
| `backend/scripts/eval/corpus/contract_*.pdf` | 14 份；**每日扣款比例各不相同**：`0.3%` × 10、`0.5%` × 3、`1%` × 1；累计上限一律 `20%` |
| `backend/scripts/eval/fusion/sources.py` | 8 个引用前缀**全部 `truthPending=True`** ⇒ 「可核」≠「已确认为业务真值」 |

### 3.4 题库 / 真值层

| 项 | 读数 |
|---|---|
| `backend/scripts/eval/fixtures/fusion/cases.jsonl` | 40 题；**`review_status` 40/40 = `candidate`**，`reviewer_ref` 40/40 = null |
| `scripts/eval/fusion/truth_status.py` | `RECONFIRM_CASE_IDS` = 013 / 014 / 015；`PLACEHOLDER_CASE_IDS` = 016~021 / 025 / 029~031 / 033；`PENDING_CASE_IDS` = 023 |
| `scripts/eval/fusion/disputes.py` | 12 项口径争议（Q1~Q12）**全部未裁定**，各有责任人与影响面 |

## 4　本包**没有**做（边界声明）

❌ 未改产品代码 / 测试代码 / CI / 迁移；❌ 未改题库（`cases.jsonl`）与金标（`golden.json`）；
❌ 未改判据（`scoring.py` / `value_compare.py` / `unit_convention.py`）；❌ 未写 5433（只 SELECT，工具内置守卫）；
❌ 未写 5433 以外的共享库（写入只发生在本包专用库 5434）；❌ 未写 Milvus / MinIO；
❌ **未代签**：量纲裁定、规则批准、密级授权、审批清单一律**只登记**不裁定；
❌ 未把「记录存在」写成「已批准」；❌ 未把「待裁定」写成「已裁定」；
❌ 未合并 / 未推 main / 未发版 / 未开 PR。
