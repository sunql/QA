# Q4-D01 · verification

候选 SHA `d9d1ffcd`｜环境：共享只读 `qa_metadata@localhost:5433`（head 0235，仅 `SELECT`）、本包专用 `qa_metadata_test_q4d01@localhost:5434`、语料 `backend/scripts/eval/corpus/`
判定枚举：**PASS（技术核对通过）/ BLOCKED（缺批准或缺授权）/ 待验 / FAIL**。缺证一律记「待验」并给补验条件；**不代签**。

---

## 1　用例与实测

| # | 用例 | 预期 | 实际 | 判定 | 证据 |
|---|---|---|---|---|---|
| V01 | 执行基线核对 | HEAD = `d9d1ffcd`；工作区仅本包目录；5433 head `0235` | 一致 | **PASS** | `evidence/02-reconcile-run.log` |
| V02 | 40 题批准状态复核 | 统计「已批准」数；空 `reviewer_ref` 不得计通过 | 40 行全 `candidate`，`reviewer_ref` 全空 ⇒ **0/40** | **BLOCKED**（业务） | `pending-signatures.csv` |
| V03 | 12 项争议裁定复核 | 统计已裁定数 | 12 行 `status=未裁定`、`ruling` 全空 ⇒ **0/12** | **BLOCKED**（业务） | `disputes.csv` |
| V04 | 11 道占位题复核 | 统计已给真值或已驳回数 | `truth_placeholder=yes` 11 行（016~021、025、029~031、033）⇒ **0/11** | **BLOCKED**（业务） | `pending-signatures.csv` |
| V05 | 8 条锚点复核 | 分类已核待真值 / 不可核 | 2 `verified_anchor_truth_pending`（013/014）+ 6 `blocked_anchor_unverifiable`（015~020） | **BLOCKED**（业务） | `anchors.csv` |
| V06 | 013/014 单位事实 | 重抽合同原文，确认比例/百分数 | 013 原文「合同总金额的 **0.3%**」⇒ 比例 `0.003`；014 原文「**30%** 作为预付款」⇒ 比例 `0.3`；题库两题**同记 0.3** ⇒ 同值异义 | **PASS（事实核对）**；裁定 **BLOCKED** | `evidence/01-corpus-pdf-facts.log`、`handoff-a01-measure-facts.md` |
| V07 | 015~020 事实核对 | 重抽 `contract_002.pdf` 全文 | 共**七条**；无「总监」「3000」；罚则在 6.1；第五条仅 GB/T 14976；三阶段付款在第三条；无第九/十一条 ⇒ 6 题事实缺失或错条款 | **PASS（事实核对）**；授权 **BLOCKED** | 同上 |
| V08 | 目录可见性复核 | DOC-EVAL-002 是否在目录 | **在**：5433 `document_catalog` 有 `DOC-EVAL-002`（ACTIVE / L2 / ai_context_enabled=true / v1.0）⇒ 旧「目录无此行」事实**已变** | **PASS** | `artifacts/authz-snapshot.json`（evalDocuments） |
| V09 | 密级可见性核对 | 普通用户可见密级 | `roles` 无 `compliance_officer`/`restricted_viewer`；`l3_acl` 0 行；`restricted_access` 全 false ⇒ 普通用户仅 **L0/L1**，L2 不可见 | **PASS（核对）**；授权 **BLOCKED** | `backend/app/services/document_clearance.py`、V10 |
| V10 | 真实角色盘点 | 角色、用户、组织、授权现状 | `roles`=2（admin/user）；`users`=15（4 个无角色）；`user_roles`=11；`user_organizations`=12；`l3_acl`=0；`agent_schedule`=0 | **PASS** | `artifacts/real-roles.csv`、`artifacts/authz-snapshot.json` |
| V11 | 数据表授权 vs 建模 scope | 逐表比对 | `ROLE user` 授 36 张；scope 20 张中 **14 张已授、6 张未授**（DIM_DATE、DWD_ARRIVAL_NOTICE_LINE、DWD_CARRIER、DWD_COST_REDUCE_INV_DTL、DWD_COST_REDUCE_RCV_DTL、DWD_CUSTOMER）；`ROLE admin` 为全表；`USER CG004` 17 张（scope 内 6 张） | **PASS** | `artifacts/authz-table-grants.csv` |
| V12 | 候选可见性（同域同粒度） | 16 候选引用的 10 张表对各主体的可见性 | 其中 **3 张仅 admin 可见**（DIM_DATE、DWD_ARRIVAL_NOTICE_LINE、DWD_COST_REDUCE_INV_DTL） | **PASS** | `artifacts/authz-snapshot.json`（candidateTableVisibility） |
| V13 | O-14 复算（复现 B02） | 重跑既有工具 | 真值 11 / 固定快照 18 / 真实授权快照 868 ⇒ 与 2026-12-29 一致 | **PASS（复现）** | `evidence/02-reconcile-run.log` |
| V14 | O-14 分维度对账 | 表/列/外键/角色/版本/数据域分别判定 | 表级重叠 **0**；列级 4 条 `NOT_COVERED_NAME_COLLISION` + 2 条 `NOT_PRESENT`；外键两侧均 0；角色维度两侧皆无 ⇒ 不可核对；版本各侧可追溯但不同轴 | **PASS（口径修正）**；对齐 **BLOCKED** | `artifacts/o14-granularity.json`、`artifacts/o14-truth-vs-snapshot.csv` |
| V15 | 跨粒度相减禁令 | 检查本包产物是否出现「868 − 11 / 漏 839 列」式表述 | 本包产物中 839/10 等数字**仅**出现在「候选 vs 授权快照」的**同粒度**比较里，并显式标注；无跨域相减句 | **PASS** | `summary.md`、`design.md` §2.2、`handoff-b03-authz-and-o14.md` §3 |
| V16 | 规则「已批准 vs 仅存在」 | 逐载体判定 | `approved-rules.json` `rules=[]`；`business_rule_set` 0 行；`semantic_release` 9 行**无批准人字段**（3 ACTIVE 仅存在）；`approval_task` 24 行为工作流审批（非规则） | **PASS** | `handoff-d03-approval-rules.md`、`artifacts/authz-snapshot.json` |
| V17 | 应用授权核对 | 两个真实应用是否存在并已授权 | `ai_application` 7 行（app_key 001~007，`active_version_id` 全 NULL），**无** `procurement-readonly`/`production-plan-attainment`；`ai_application_grant` 0 行 | **PASS** | `artifacts/authz-snapshot.json` |
| V18 | 模型配置核对 | 只登记模型名与启停，不读凭据 | `llm_config` 7 行 / 4 active；未读取 `api_key_encrypted` | **PASS** | `artifacts/authz-snapshot.json`（llmConfig） |
| V19 | 三库与端口探针 | 只读探针，逐库给结论 | 127.0.0.1:1521 关闭；THBI 1521 通（非获准实例）；LQ 1522 不可达；SRM 3306 通（账号 `mdm_sync` 非只读）；demo 3306 通但只读口令未交付 ⇒ 待验 | **PASS（探测）**；授权 **BLOCKED** | `evidence/03-datasource-probe.log` |
| V20 | PG 参照库复核 | 只读 SELECT 计数 | `qa_business.business` 3 表：`PORDER` 19 / `PORDERQ` 14 / `BPSUPPLIER` 5 | **PASS** | 同上 |
| V21 | 300 题 / 500 题口径 | 未知不得计 0、不得计通过 | `semantic-accuracy.csv` 9 行全 `unknown`；G5 500 题未具备 | **PASS（口径）**；**BLOCKED**（业务） | `semantic-accuracy.csv`、`G1-G5.md` |
| V22 | 54 行 hooks 更新 | 环境与业务分列；不改原台账 | 54 行；envStatus ENV_BLOCKED 26 / ENV_PARTIAL 20 / ENV_AVAILABLE 8；业务列全 BLOCKED；R18 原 `result` 未改 | **PASS** | `deliverables/r18-hooks-readiness-q4d01.csv`、`evidence/02-reconcile-run.log` |
| V23 | 分批审批清单完整性 | 每条含 缺什么/谁能批/批什么口径/不批的后果 | 26 条全部非空；硬阻断 21 / 待补 5 | **PASS** | `deliverables/approval-checklist.csv` |
| V24 | 写库禁令 | 本包是否写入共享库 | 仅 `SELECT`；工具内置回环 5433/qa_metadata 护栏 | **PASS** | `tools/q4d01_reconcile.py`（`_guard`） |
| V25 | 脱敏 | 产物与日志不得含明文口令/令牌 | 口令仅经环境变量注入；日志已 `***REDACTED***`；产物不含 `api_key_encrypted` / `password_encrypted` | **PASS** | `evidence/*.log` 头部说明 |

## 2　否定用例（本包必须「不发生」的事）

| # | 否定用例 | 期望行为 | 实测 |
|---|---|---|---|
| N01 | 在缺少正式签署时把审批项写成「已批」 | 保持 BLOCKED / 待验 | 15 项审批全部维持未批准；清单「当前状态」列如实 |
| N02 | 用 admin 身份顶替业务签核（法务 / 采购） | 不允许 | 交接件明确「admin 不得顶替业务签核」，`approval_task` 的工作流审批不被当规则批准 |
| N03 | 跨粒度相减（11 vs 868 / 漏 839 列） | 拒绝该表述 | 本包无此句式（V15） |
| N04 | 把「记录存在」当「已批准」 | 拒绝 | `semantic_release` ACTIVE 判「仅存在」（V16） |
| N05 | 把 `unknown` / 空集当 0 或通过 | 拒绝 | 300 题记 `unknown`（V21） |
| N06 | 猜 / 试 MySQL demo 只读口令 | 不做 | 仅做端口探测；口令未交付 ⇒ 记「待验」（V19） |
| N07 | 向共享 5433 写入 | 不做 | 只 `SELECT`；工具护栏（V24） |
| N08 | 补造页码 / 擅换题（015~020） | 不做 | 交接件只给事实与「不得补造」约束 |
| N09 | 合并 / 推 main / 开 PR | 不做 | 仅本包目录提交 |
| N10 | 把「环境就绪」当「业务执行通过」 | 拒绝 | 54 行表业务列全 BLOCKED（V22） |

## 3　失败与不确定项（如实记录）

1. **MySQL demo 只读账号连通性 = 待验**：口令未随包交付，本包不猜口令。补验条件：DBA 经环境变量注入只读口令后重跑只读探针。
2. **Oracle / MySQL 正式获准实例 = 待验**：端口通不等于获准；账号非最小权限只读。补验条件：DBA 出具获准实例 + 只读账号 + 可见范围。
3. **`data_layer_rule` / `feature_rule` 等 7+4 条配置的归属未定**：无批准字段，无法判断是「获准规则」还是「系统配置」⇒ 本包一律记「仅存在」，由 D03/D05 按业务口径确认后再定。
4. **`qa_metadata_test_d01` 隔离环境已不可用**：其 6 身份与 `qa_readonly` 账号不可复用于正式验收；本包所有授权事实改以 5433 为准。
5. **300 题的「批准语义集」与 500 题名册的**去重键**尚未书面确认**：本包只给现状统计，不替业务定口径。

## 4　复核人

- 执行：Q4-D01 执行者（Claude Code，worktree `q4-d01`，分支 `feat/q4-d01-authorization-continuation`）。
- 复核：**待业务方复核**。本包所有结论均为**只读核对**，不构成任何业务签认；A-01～A-15 的签署人见 `deliverables/approval-status-a01-a15.csv` 的「责任角色」列。
