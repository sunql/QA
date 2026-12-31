# Q4-D03 · baseline ｜ L2 真实建模与规则联验准备

**任务**：Q4-D03（W0 ｜ D线 ｜ 准备与核对 ｜ 下游 Q4-D05）
**日期**：2026-12-31 ｜ **候选**：`84167252`（= main，第四批 W0 Wave 1 已合入）
**分支**：`feat/q4-d03-l2-modeling-prep`（worktree `.worktrees/q4-d03`，基点 `84167252`）
**性质**：**只读核对 + 准备**。不改生产代码、不改 CI、不写共享库、不代签、不发布。

---

## 1　代码与分支基线

| 项 | 值 | 取证 |
|---|---|---|
| `git rev-parse HEAD` | `84167252972da724d04ee12684adc4aa5e906a82` | `git rev-parse HEAD` |
| `git log -1` | `84167252 docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）` | `git log -1` |
| `git status --short` | 空（clean） | `git status --short` |
| 分支 | `feat/q4-d03-l2-modeling-prep` | `git branch --show-current` |
| main push CI | run `52864739358` 9/9 success | **引用 D01/派单方口径，本包未复核 run 详情** |

**复用边界**：Q4-D01 已完成的授权与规则盘点**直接复用，不重做**。
交接件：`Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/handoff-d03-approval-rules.md`。
本包对其中**关键项逐条自复核**（见 §3），复核结论与 D01 一致；**不一致处已在 §3 显式标出**。

## 2　环境基线

| 项 | 值 |
|---|---|
| 共享库（dev/prod 同库） | `localhost:5433 / qa_metadata` —— **本包只做 SELECT**，不写 |
| 本包隔离库 | `localhost:5434 / qa_metadata_test_q4d03`（本包专用） |
| Neo4j | `localhost:7688` |
| Python | `backend/.venv/bin/python`（`.venv` 是软链到主仓库 ⇒ **不用 `uv run`**） |
| 共享库 alembic | `0235` ｜ 193 张 public 表 |
| 隔离库 alembic | `0235` ｜ 187 张 public 表（**空库**，无种子数据） |

## 3　事实基线（本包自复核，逐条带来源）

### 3.1 规则链（D01 §1 的复核结果：一致）

| 载体 | 行数 | 有无批准人字段 | 复核结论 |
|---|---:|---|---|
| `business_rule_set`（平台业务规则登记表） | **0** | **有**：`approved_by` / `published_by` / `approved_at` / `published_digest` / `effective_from` / `effective_to`（19 列） | 表结构齐、**无行** ⇒ 既无规则、也无批准 |
| `approved-rules.json`（R13 评测消费口径） | `rules: []` | 文件内 `pending` 明写 `businessApproval=absent` / `independentApprover=not available` | **未批准**（空表） |
| `semantic_release`（对象语义发布） | **9**（3 ACTIVE / 2 DRAFT / 1 VALIDATED / 3 ARCHIVED） | **无** `approved_by` / `published_by` / `approved_at`（13 列，仅 `created_by` + `status` + `activated_time`） | **仅存在 ≠ 已批准** |
| `approval_task` | **24**，`subject_type` 全为 `workflow_instance`（1 种） | 有 `approver_user` / `decided_at` | **工作流审批，不是业务规则审批** ⇒ 不可当规则批准证据 |

来源：`artifacts/db-facts-probe.json#business_rule_set_rows / #semantic_release / #approval_task_subject_types`。

> **与 D01 的一处细化（不是冲突）**：D01 写「四眼在平台无落点」。本包复核后**更精确**：
> 四眼的**技术约束已存在** —— `backend/app/services/business_rule/rule_catalog_service.py:296`
> 强制「审批人不得与创建人相同（四眼原则）」；5433 admin 角色绑定 **6 个**可登录账号
> ⇒ **四眼在技术上可满足**（需 ≥2 个 admin 账号）。
> **真正缺的是**：① 业务侧「批准人 / 发布人」身份**从未书面指定**；
> ② 任务书要求的**「审批人 ≠ 发布人」**这一新增分离约束**代码不校验**（同一人可先批后发）⇒ 该约束当前**无技术落点**。
> 详见 `deliverables/rule-chain-gap.csv` R2 / R3。

### 3.2 身份与授权（D01 §2/§4 的复核结果：一致）

| 事实 | 值 | 来源 |
|---|---|---|
| `roles` | **2 行**：`admin`(id=1) / `user`(id=36) ⇒ **无业务签核角色码** | `#roles` |
| admin 角色账号 | **6 个**：admin / adminuser / smoke4a_admin / smoke4a_reviewer / smoke_v12 / sunql | `#user_roles` |
| user 角色账号 | **5 个**：CG004 / demo_data / demo_finance / demo_procurement / demo_quality | `#user_roles` |
| `l3_acl` | **0 行** | `#l3_acl_rows` |
| `users.restricted_access` | **15 个账号全 false** | `#restricted_access_users` |
| ⇒ 普通用户 clearance | **[L0/L1]**（`document_clearance.py:83-86`）⇒ **L2 打不开** | `backend/app/services/document_clearance.py` |
| ⇒ admin clearance | **[L0/L1/L2/L3]**（admin 必须全密级） | 同上 `:70-72` |

### 3.3 建模（D01 §4 的复核结果：一致，且补齐了 scope 全表）

| 事实 | 值 | 来源 |
|---|---|---|
| `modeling_run` | **1 行**（id=1，status=SUCCEEDED，created_by=admin，2026-12-26，model_version=`deepseek-chat`，**prompt_version=`ont08-modeling-v2`**，scope 20 表，source_ids=[1]） | `#modeling_run` |
| R18 原合同要求的提示版本 | **`ont08-modeling-v4`** ⇒ **run#1 的 v2 ≠ v4，不能顶替** | R18 L2 第 1 行 expected |
| `modeling_candidate` | **16 行，全 PROPOSED**，draft_ref 全 NULL | `#modeling_candidate_status` / `#modeling_candidates` |
| RULE 候选 | **仅 1 条**：#16 `rule:UNIT_MISMATCH_CHECK`，**payload 有 definition** | `#modeling_candidates` |
| ⇒ L2 第 5 行（缺定义 422） | **5433 无可用素材**（唯一 RULE 候选有 definition）⇒ 需真实建模重跑产出；**禁止合成候选冒充**（R18 第 7 行） | R18 L2 第 5/7 行 |
| 快照 | `metadata_snapshot` id=7，source_id=1，schema_hash=`08d8c881…`，captured 2026-12-25 | `#metadata_snapshot_7` |
| 建模 scope 20 表 | ADS_COST_REDUCE_MONTHLY / ADS_PO_COMPLETE_RATE_PROD / CUSTOMER_STORE_FACTORY / DIM_DATE / DIM_FACILITY / DIM_IMATERIAL / DIM_SUPPLIER / DWD_AP_INVOICE_DTL / DWD_ARRIVAL_NOTICE / DWD_ARRIVAL_NOTICE_LINE / DWD_ARRIVAL_ORDER_DTL / DWD_BOM / DWD_BOM_DETAIL / DWD_BUSINESS_PARTNER / DWD_CARRIER / DWD_COST_REDUCE_DTL / DWD_COST_REDUCE_INV_DTL / DWD_COST_REDUCE_RCV_DTL / DWD_CUSTOMER / DWD_GOODS_RECEIPT | `#scope_tables` |
| scope 中**未授权给 role=user** 的 6 张 | **DIM_DATE / DWD_ARRIVAL_NOTICE_LINE / DWD_CARRIER / DWD_COST_REDUCE_INV_DTL / DWD_COST_REDUCE_RCV_DTL / DWD_CUSTOMER**（14/20 已授权） | `#scope_grants` |
| 16 候选引用的 10 张表 | 其中 **3 张**（DIM_DATE / DWD_ARRIVAL_NOTICE_LINE / DWD_COST_REDUCE_INV_DTL）**只有 admin 可见** | `#scope_grants`（与 D01 `B03-CAND-VIS` 一致） |

### 3.4 发布语义与其它（D01/B02 口径复核：一致）

| 事实 | 值 | 来源 |
|---|---|---|
| `business_object` | **10 行**，`published_release_id` **全为 NULL** | `#business_object` |
| `business_object_release_publication`（0235 关系表） | **0 行** | `#business_object_release_publication_rows` |
| ⇒ 10 个对象的 `publishStatus` | 全部「**未知**」（null **不回落成「已发布」**）⇒ 0235 的修复**要等下一次发布激活**才可观测，**不是「已修好」** | 已签决定书方案甲（2/2，孙启琳 2026-12-30） |
| 决定书**授权范围** | **仅** `business_object.publishStatus` 多作用域派生口径 + 迁移 0235 关系表；**不覆盖**业务规则（A-12）、发布流程其它约束、C01 其它字段、生产发布 | `Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/decision-publish-semantics.md` |
| `knowledge_draft_change` | **0 行** ⇒ **无任何真实草稿键** | `#knowledge_draft_change_rows` |
| `ai_application` | 7 行（app_key 001~007），`active_version_id` **全 NULL**；`ai_application_grant` **0 行** ⇒ **无可绑定的隔离应用** | `#ai_application` / `#ai_application_grant_rows` |
| `document_catalog` 密级分布 | L1=49 / L2=15 / L3=11（75 行）；DOC-EVAL-002 = 博远机械采购合同（id=288，L2，ACTIVE） | `#document_catalog_levels` / `#document_catalog_l2_l3` |

### 3.5 合同事实题（013~020）

| 题号 | 原文 | 题库记录 | 判定 |
|---|---|---|---|
| FUSION-013 | 第六条 6.1：每逾期一日按合同总金额的 **0.3%**（比例 **0.003**） | `value=0.3`，unit=比例，`breakdown.per_day=0.003` | **同值异义 · 待裁定** |
| FUSION-014 | 第三条：支付合同总金额的 **30%** 作为预付款（比例 **0.3**） | `value=0.3`，unit=比例 | **同值异义 · 待裁定** |
| FUSION-015~020 | `contract_002.pdf` 共 7 条，无「总监」「3000」，无第九/十一条 | 6 题锚点全为 `#clause-N`（`golden.json` 全文无 `clause-`） | **锚点不可核 · 只登记缺什么** |

来源：`backend/scripts/eval/corpus/contract_001.pdf` / `contract_002.pdf`（原文抽取见
`Harness/changes/2026-12-31-q4-d01-authorization-continuation/evidence/01-corpus-pdf-facts.log`，本包复核一致）、
`backend/scripts/eval/fixtures/fusion/cases.jsonl`、`Harness/changes/2026-12-27-v152-r17/anchors.csv`。
详见 `deliverables/contract-013-014-pending-ruling.md` 与 `deliverables/contract-015-020-missing.md`。

## 4　R18 原台账结构核对

用**原校验器**核对（不修改原台账）：

```
python3 Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py \
    --archive Harness/changes/2026-12-27-v152-r18
→ R18 台账校验通过（EXIT=0）
```

日志：`evidence/01-r18-ledger-validator.log`。
⇒ **原台账结构有效**；本包**不写原台账**，17 行 `result` 全部保持「待验」。

## 5　本包**没有**做（边界）

- ❌ 没有改任何生产代码、测试代码、CI 配置（`.github/workflows/` 未动）；
- ❌ 没有写 5433（只 SELECT）；
- ❌ 没有代签、没有合并、没有 push、没有开 PR；
- ❌ 没有触发任何规则发布 / 投影 / 激活 / 回滚；
- ❌ 没有把 `semantic_release` 的 ACTIVE 当「已获业务批准」；
- ❌ 没有用 admin 顶替业务签核；
- ❌ 没有把「待裁定」写成「已裁定」；
- ❌ 没有改 R18 原台账（L1/L2/L3/chain-index/evidence-index 全部原样）。

## 6　与既有产物的关系

| 产物 | 关系 |
|---|---|
| Q4-D01 交接件（`handoff-d03-approval-rules.md`） | **直接消费**，不重做；本包 §3 逐条复核 |
| Q4-D01 `approval-checklist.csv`（26 条） | **直接消费**；本包把与 L2 相关的 4 条（D03-RULES / D03-SEP / D03-MODEL / D03-SOURCE / B03-L2 / B03-CAND-VIS / A01-013-014 / A01-015-020）落到 L2 用例集与身份清单 |
| Q4-D01 `r18-hooks-readiness-q4d01.csv`（54 行） | **直接消费**（envStatus / businessStatus 两列口径） |
| Q4-B02（0235 多作用域发布状态验证） | **引用**其 5433 只读核对结论；本包独立复核一致 |
| R18 原台账（L1/L2/L3 + 校验器） | **只读引用**；校验器已跑，EXIT=0 |
| R13 `approved-rules.json` | **只读引用**；本包补全「规则六字段 + 有效期 + 读回链路」的现状图 |
