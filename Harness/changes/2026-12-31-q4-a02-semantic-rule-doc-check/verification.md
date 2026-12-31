# Q4-A02 · 语义、规则和文档证据联合校验 · verification

- 任务：**Q4-A02**（第四批 V1.3 · A 线 · W1）｜日期 2026-12-31｜候选 `7d521874`
- 复核工具：`tools/q4a02_joint_check.py`、`tools/q4a02_dimension_cross_check.py`、`tools/q4a02_rule_api_probe.py`
- 原始 stdout：`evidence/01-joint-check-run.log`、`evidence/02-rule-layer-api-probe.log`、`evidence/03-dimension-cross-check.log`

---

## 1　一句话结论

**32 个语义键里，三层齐备（严格口径：语义有同口径登记 + 规则已获准 + 文档锚点可核可达）的 = 0 个；
证据链齐备但**未获准**的 = 24 个（75%）；连证据链都不齐的 = 8 个（25%，即 FUSION-013/014 的 8 个键）。**
40 题名册更差：严格齐备 0、证据链齐备未获准 6（15%）、不齐备 34（85%）。
⇒ **本包没有发现「模型能力问题」，也没有发现「可直接修的产品代码缺陷」**；
全部 14 条不一致都是**口径 / 契约 / 真值 / 审批链**问题，其中**量纲 4 条已闭环到「文档层内部自洽性」这一层**。

---

## 2　一致性矩阵（**核心交付**）

> 文件：`artifacts/consistency-matrix.csv`（32 键，19 列）｜`artifacts/roster-matrix.csv`（40 题名册，同结构）
> 键 = `case_id#mode`（A01 的四模式口径）；三层判据见 `design.md` §2。
> 列：`key` / `case_id` / `mode` / `metrics` / `semantic_layer` / `semantic_basis` /
> `rule_layer` / `rule_basis` / `document_layer` / `document_basis` /
> **`a01_status`** / **`a01_root_cause`** / `truth_status` / `open_disputes` /
> `expected_refs` / `observed_citations` / `citation_gap` / `citation_gap_cause` / `three_layer_verdict`

### 2.1　32 键的三层分布

| 层 | 判定 | 键数 | 占 32 键 |
|---|---|---:|---:|
| **语义层** | `BOUND_DIVERGENT`（有语义等价登记但口径不同源） | **20** | 62.5% |
| | `UNBOUND`（无任何登记） | **12** | 37.5% |
| | `BOUND_EXACT` | **0** | 0% |
| **规则层** | `CODE_ONLY_UNAPPROVED`（只有代码级模板，未获准） | **24** | 75% |
| | `NONE`（连代码级模板都没有） | **8** | 25% |
| | `APPROVED` | **0** | 0% |
| **文档层** | `ANCHOR_VERIFIED_FIXTURE`（锚点可核，载体是评测夹具） | **24** | 75% |
| | `ANCHOR_VERIFIED_REACHABLE`（锚点可核，真实文档且密级可达） | **8** | 25% |
| | `ANCHOR_UNVERIFIABLE` / `UNREACHABLE` | **0** | 0% |
| **三层齐备** | `COMPLETE_STRICT` | **0** | **0%** |
| | `EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED` | **24** | **75%** |
| | `INCOMPLETE` | **8** | **25%** |
| **真值状态** | `reconfirm`（013 / 014） | 8 | 25% |
| | `none`（其余 V15 样本无登记条目） | 24 | 75% |

**读法**：
- **8 个 `INCOMPLETE` 键 = FUSION-013/014 的 8 个键**（4 模式 × 2 题）⇒
  规则层 `NONE`（合同条款比例既无获准规则、也无代码级模板）＋ 语义层 `UNBOUND`。
- **24 个 V15 键的「不齐备」全部来自规则层**（`CODE_ONLY_UNAPPROVED`）：分类口径**有代码**，
  但**没有获准规则**；语义层是 `BOUND_DIVERGENT`（KPI 口径 ≠ 评测口径）；文档层锚点可核但载体是夹具。
- **`COMPLETE_STRICT = 0`** 的直接原因：**没有任何一条获准规则**（`business_rule_set` 0 行）。

### 2.2　40 题名册的三层分布

| 层 | 判定 | 题数 |
|---|---|---:|
| 语义层 | `BOUND_DIVERGENT` / `UNBOUND` | **5 / 35** |
| 规则层 | `CODE_ONLY_UNAPPROVED` / `NONE` | **6 / 34** |
| 文档层 | `ANCHOR_VERIFIED_FIXTURE` | 28 |
| | `ANCHOR_VERIFIED_REACHABLE` | 3 |
| | `ANCHOR_UNVERIFIABLE`（015~020 的 `#clause-N`） | **6** |
| | `NOT_APPLICABLE`（027 / 028 / 032 拒答题） | 3 |
| 三层齐备 | `COMPLETE_STRICT` / 证据链齐备未获准 / `INCOMPLETE` | **0 / 6 / 34** |

### 2.3　两层之间的**具体断点**（逐层证据）

| 层 | 事实（5433 只读 / 仓内 SSOT） | 后果 |
|---|---|---|
| 语义层 | `ontology_metric` 12 行**无 `unit` 列**；`ontology_property` 10405 行里 `unit` 非空仅 **2** 行；12 条 KPI 里**没有** `late_delivery_deduction_rate` / `prepayment_rate`；题库 metric 在 PG 元库**一个都没有** | **量纲在语义层无处登记**（I-01）⇒ 013/014 的刻度冲突**不能靠平台语义层消歧** |
| 语义层 | `kpi_catalog` 12 行**有** `unit` / `denominator` / `grain` / `data_source` / `owner`（业务部门），`status` 全 `PUBLISHED`；`ontology_metric` 同 12 条**11 条 DRAFT**、`owner=system-backfill`、1 条 PUBLISHED；两表按 `metric_id` 12/12 一一对应 | **「已发布」有两套判据**（I-06）：取决于查哪张表（运行时匹配缓存只取 `kpi_catalog` 的 PUBLISHED 行） |
| 语义层 | `kpi_catalog.KPI_SUPPLIER_OVERDUE_RATIO`：`unit=%`、`grain=供应商+工厂+月`、`source=DWD_PURCHASE_ORDER + DWD_GOODS_RECEIPT`、`status=PUBLISHED`；而评测期望是「行/件 × 组织/供应商/全局」且取数自 `PROC-D1..D7` 模拟夹具 | **语义层无法为 24 个 V15 键背书**（I-04）⇒ 评测口径不在平台的语义登记表里 |
| 规则层 | `business_rule_set` **0 行**；`approved-rules.json` `rules: []` + `businessApproval: "absent"` | **无任何获准规则**（I-05）⇒ 正式口径下规则相关变化恒记 `UNTRACEABLE` |
| 规则层 | 唯一覆盖「逾期分类」的载体是 `procurement_rules.py` 的**代码级**决策表（6 行结论）；无种子脚本；`business_rule_set` 无对应行 | 24 键 `CODE_ONLY_UNAPPROVED` ⇒ **有口径、没批准** |
| 规则层 | `publish()` 校验「已审批 + 摘要未变」，**不校验 `approved_by ≠ actor`**；`approve()` 校验 `created_by ≠ actor` | **「审批人 ≠ 发布人」无技术落点**（I-13，代码 + 真实 API 链路双重证据，见 §5） |
| 文档层 | `DOC-EVAL-001` L1 / ACTIVE / `ai_context_enabled=true` ⇒ 普通身份可达；`DOC-EVAL-002` **L2** 而普通身份 clearance 仅 `[L0,L1]`（`l3_acl` 0 行、`restricted_access` 全 false） | 015~020 的载体**打不开**（I-07） |
| 文档层 | `golden.json` 的 `locatorAnchors` **不含任何 `clause-` 形态** | 015~020 的 `#clause-N` 锚点**不可核**（I-07，与 D03 一致） |
| 文档层 | `EVIDENCE_SOURCES` 8 个前缀**全部 `truthPending=True`**；`PROC-D*` 是模拟夹具、`POLICY-PROC-001` 是评测用制度副本（**不在 5433**，运行时播种） | 「可核」≠「已确认为业务真值」（I-11） |
| 真值层 | 题库 40/40 行 `review_status=candidate`、`reviewer_ref` 全 null；`disputes.py` 12 项争议全未裁定 | **语义层真值零签核**（I-09）⇒ 正式计分集为空 |

### 2.4　A01 判定的**两套读数**（矩阵已带 `a01_status` / `a01_root_cause` 两列）

| 口径 | FAIL | PASS / 其他 | root_cause 分布 |
|---|---:|---|---|
| **评分器口径**（A01 `score.json`） | **2** | 30 pass（accuracy 0.9375） | — |
| **结果表口径**（`rescore-after-review-fix/mode-results.csv` 的 `status` 列） | **4** | 28 PASS | `none` 28 / `value_dimension` 2 / `runner_judge_divergence` 2 |
| 原始运行表口径（`run-diagnostic8/mode-results.csv`，184 行 / 46 题） | 2 | 30 PASS / 152 `NOT_RUN` | `none` 30 / `value_dimension` 2 / `not_evaluated` 152 |

⇒ **差异的 2 个 FAIL 是 `FUSION-014#10/#11`**：执行态 FAIL 而**评分器判 pass**
⇒ A01 的「**只降不升**」规则保留执行状态并记 `runner_judge_divergence`（不是质量问题）。
⇒ **引用 A01 结论时必须写明是评分器口径还是结果表口径** —— 本包的矩阵两列都带。

⚠️ **归因标签口径**：A01 新增 `unit_dimension` / `runner_judge_divergence` 两个标签；
本包的 `artifacts/joint-check.json` 用 `a01_root_cause_labels_to_include` 显式列出这两个标签，
任何按 `byRootCause` 统计的脚本**必须纳入**它们（否则会漏掉 2 个 `runner_judge_divergence` 键）。

---

## 3　不一致清单（**14 条**，每条含「哪两层冲突 / 缺什么 / 谁能解 / 影响哪个下游」）

> 文件：`artifacts/inconsistency-list.csv`（8 列：id / conflict_layers / affected_keys / what_is_missing / who_can_resolve / affected_downstream / evidence）

| id | 冲突层 | 影响键 | 缺什么 | 谁能解 | 影响下游 |
|---|---|---|---|---|---|
| **I-01** | 语义层 ⇄ 文档层 | `FUSION-013#10/#11` | `ontology_metric` 无 `unit` 列；12 条 KPI 里无 `late_delivery_deduction_rate` / `prepayment_rate` ⇒ **量纲在语义层无处登记** | A04（语义建模）+ 法务 | A05、D05 |
| **I-02** | 题库/真值 ⇄ 文档层 | `FUSION-013#10/#11` | 题库 `value=0.3@比例`（=30%）与原文 6.1「0.3%」（=0.003）**差 100 倍**；同一行的 `notes` 与 `breakdown.per_day` 都指向 0.003 ⇒ **真值侧缺陷** | 法务 / 合同负责人（Q9）+ A04 | A05（该题恒失败）、D05 |
| **I-03** | 题库/真值 ⇄ 文档层 | `FUSION-014#10/#11` | 题库 0.3@比例 与原文「30%」**语义相同**（刻度不同）；但 013/014 **共用同一 storage_unit 声明** ⇒ 无法同时成立 | 法务 + A04（按题号区分存储刻度） | A05（U9 来源分裂）、D05 |
| **I-04** | 语义层 ⇄ 评测口径 | 24 个 V15 键 | `KPI_SUPPLIER_OVERDUE_RATIO`（`unit=%`、grain 供应商+工厂+月、source DW 表）**与**评测期望（行/件 × 组织/供应商/全局、取数自模拟夹具）不同源 ⇒ 无同源登记可背书 | 业务建模人员 + C4 | A05（覆盖率不可比）、D05 |
| **I-05** | 规则层 ⇄ 语义层 | 全部 32 键 / 40 题 | `business_rule_set` 0 行 + `approved-rules.json` `rules[]` 空 + `ontology_metric` 11/12 DRAFT ⇒ **无任何获准规则** | 业务负责人 + 独立授权人（**不是**平台管理员）；安全负责人（四眼落点） | D05（规则链 7 环节全断）、A05 |
| **I-06** | 语义层内部 | 全部 40 题 | 两表按 `metric_id` 12/12 对应，但「已发布」判据不同（`kpi_catalog` 12/12 PUBLISHED + 业务 owner ⟷ `ontology_metric` 11/12 DRAFT + `system-backfill`） | A04 / 语义建模 + 业务负责人 | A05、D05、A02 语义层判定 |
| **I-07** | 文档层内部 | `FUSION-015`~`020`（6 题） | ① `#clause-N` 锚点在 `golden.json` 不存在；② `DOC-EVAL-002` 为 L2，普通身份 clearance 仅 `[L0,L1]` ⇒ **锚点不可核 + 原文打不开（双重阻断）** | C 线（锚点）+ 平台管理员 / 法务（≥L2 身份） | A05（6 题不可签）、D05 |
| **I-08** | 文档层（召回 ⇄ 锚点） | 14 键 | 引用召回缺口**与**锚点缺失**不是同一件事**：14 键的期望锚点**全部可核** | A04 / QA 评测（召回是否进判定口径） | A05（`citationAccuracy=1.0` 的误导性） |
| **I-09** | 语义层（真值） ⇄ 规则层 | 40 题 + 12 项争议 | 题库 40/40 `candidate`、`reviewer_ref` 全空；Q1~Q12 全未裁定 | 五类业务签核角色 + 各争议 owner | A05 / A06、G2 / G3 / G5 |
| **I-10** | 语义层 ⇄ 授权层 | 全部 32 键 / 40 题 | 评测身份未定（候选集 10 表 vs 授权后可见 7 表，3 张仅 admin 可见）；五类签核角色在平台**无角色码** | 业务建模人员 + C4；平台管理员 / 安全负责人 | A05、D05、D06 |
| **I-11** | 文档层（真值） ⇄ 语义层 | 40 题 | 8 个引用前缀**全部 `truthPending=True`** ⇒ 可核 ≠ 业务真值 | 采购 / 法务 + A04 | A05（正式计分集为空）、D05 |
| **I-12** | 语义层 ⇄ 审批层 | 全部 40 题 | `semantic_release` 9 行 / 3 条 ACTIVE，但**表结构无批准人字段** ⇒ **仅存在 ≠ 已批准** | 业务负责人 + 独立授权人 | D05、A05 |
| **I-13** | 规则层内部（审批 ⇄ 发布） | 全部 32 键 / 40 题 | 代码只校验「审批人 ≠ 创建人」；`publish()` **不校验 `approved_by ≠ actor`** ⇒ 该约束**无技术落点**（D03 C7 复现） | 安全负责人 + 业务负责人（书面约束）或后续代码闸门 | D05（R2/R3）、A05 |
| **I-14** | 规则层（状态 ⇄ 能力） | 全部 32 键 / 40 题 | API 链路实测：建草稿→审批→发布→`/approved` **全链路可用** ⇒ 生产 0 行是**状态空**（没人批），**不是机制坏** | 业务负责人 + 独立授权人（补审批，不是补代码） | D05、A05、A06 |

---

## 4　量纲 4 条的**联合结论**（闭环到「文档层内部自洽性」）

> 工具：`tools/q4a02_dimension_cross_check.py`｜产物：`artifacts/dimension-cross-check.json`
> **本节只给证据与联合结论，不代签裁定。**

### 4.1　三层证据摆在一起

| 层 | FUSION-013 | FUSION-014 |
|---|---|---|
| 题库 / 真值层 | `value=0.3` `unit=比例`（**30%**）**＋ `breakdown.per_day=0.003` ＋ notes「0.3%/天」** ⇒ **同一行内部就指向两个刻度** | `value=0.3` `unit=比例`（30%），无 breakdown |
| 金标层 | `documents[DOC-EVAL-001].penaltyRate = "0.3%"`；`cases[c-001].locatorAnchors = ["0.3%"]` | `cases[c-002].locatorAnchors = ["30%作为预付款"]` |
| 原文层（**PDF 逐页回读**） | 第 1 页第六条 6.1：「每逾期一日，按合同总金额的 **0.3%**」；6.2：「累计不超过合同总金额的 **20%**」 | 第 1 页第三条：「支付合同总金额的 **30%** 作为预付款」（30+60+10 = 100%） |
| **联合计算** | `scale_factor = 30 / 0.3 =` **100.0** ⇒ **真值侧差 100 倍** | `scale_factor = 30 / 30 =` **1.0** ⇒ **语义相同** |

### 4.2　联合结论（6 条）

| # | 结论 |
|---|---|
| **D-01** | **FUSION-013 = 真值侧缺陷**（不是模型问题，也不是判据问题）：题库期望与合同原文差 **100 倍**，且**题库同一行的 `notes` 与 `breakdown` 都指向 0.003** ⇒ 期望行的 `value` 与自己的备注互相矛盾 |
| **D-02** | **FUSION-014 = 判据层问题（已修）**：期望 0.3@比例 与原文 30% **语义相同**（`scale_factor = 1`）⇒ A01 的量纲归一化已把它由 fail 转 pass；真值侧仍属 `reconfirm`（**待裁定**），**不是已裁定** |
| **D-03** | **013 与 014 是同一件事的两面**：两条期望行都记 `value=0.3` 且共用同一 `unit` 声明 ⇒ **同一 `storage_unit` 无法同时成立**（013 需按 0.003 读、014 需按 0.3 读）⇒ 题库必须**按题号区分存储刻度**（A01 的 U9 在题库内的具体形态） |
| **D-04** | **文档层内部自洽性（只有联合才有价值的一条）**：同一份合同 6.2 写「累计不超过合同总金额的 **20%**」，按 **30%/日** 读则**单日即越过该上限** ⇒ 该读法与合同自身条款**矛盾**；按 **0.3%/日** 读则 **67 天**才触顶（与 6.2「逾期超过 30 日可解约」并存）⇒ 这是给裁定的**证据**，**不是裁定本身** |
| **D-05** | **跨合同分布**：14 份语料合同的每日扣款比例**各不相同**（`0.3%` × 10、`0.5%` × 3、`1%` × 1；累计上限一律 20%）⇒ 「0.3%/日」是**逐合同**事实、**不是平台常量** ⇒ 把 DOC-EVAL-001 的期望值当常量用会污染其它合同题 |
| **D-06** | **语义层对量纲没有发言权**：`ontology_metric` 无 `unit` 列、12 条 KPI 里无这两条 metric ⇒ 量纲冲突**只能**落在「文档原文 + 业务裁定」，**不能**靠平台语义层消歧 |

### 4.3　与 D03 的关系（**不冲突，是细化**）

| D03 的表述 | 本包的实测 | 关系 |
|---|---|---|
| 「013/014 同值异义 · 待裁定」 | **同值、异刻度**：013 需 0.003、014 需 0.3 ⇒ 同一条 `storage_unit` 声明无法同时成立 | **细化**（D-03） |
| 「013/014 已登记待裁定，未裁定」 | 原文 6.1/6.2 自洽性 + 跨合同分布两条新证据 | **补充证据**，状态不变（**待裁定**） |
| 「现行判分口径按期望行 `tolerance` 判定 ⇒ FUSION-013 判失败是应有读数；本包不改判据」 | 一致 | **一致** |

⚠️ **本包不代签**：量纲裁定权在 **法务 / 合同负责人（争议 Q9）** ＋ **A04 / QA 评测（审批项 `B1/A01-013-014`）**。

---

## 5　规则层：真实 API 链路实测（**状态空 ≠ 能力坏**）

> 工具：`tools/q4a02_rule_api_probe.py`｜产物：`artifacts/rule-layer-api-probe.json`｜日志：`evidence/02-rule-layer-api-probe.log`
> 环境：**专用库 5434 `qa_metadata_test_q4a02`** + FastAPI `AsyncClient` + `ASGITransport`（**完整 HTTP 入口 → 路由 → 鉴权 → service → 真实 PG**）

| 步骤 | 请求 | 状态码 | 实测 | 结论 |
|---|---|---|---|---|
| P0 | `GET /api/v1/business-rules/approved` | 200 | **`[]`** | 与生产读数一致（5433 `business_rule_set` 0 行 ⇒ 线上同样返空） |
| P1 | `POST /api/v1/business-rules`（创建人 A） | **201** | `status=DRAFT` | 规则层**能建草稿** |
| P2 | `POST /{code}/approve`（审批人 **B ≠ A**） | **200** | `status=APPROVED`，`created_by=q4a02_creator`、`approved_by=q4a02_approver` | **四眼（审批人 ≠ 创建人）已生效** |
| P3 | `POST /{code}/publish`（**发布人 = B = 审批人**） | **200** | `status=PUBLISHED`，`published_by=q4a02_approver` | ⇒ **「审批人 ≠ 发布人」无技术落点**（缺口复现，I-13） |
| P4 | `GET /api/v1/business-rules/approved` | 200 | **1 条 PUBLISHED** | 规则层**全链路可用** ⇒ 生产的 0 行是**状态空**（I-14） |
| P5b | `POST /{code2}/approve`（**创建人自己审批**） | **409** | 「审批人不得与创建人相同（四眼原则）」 | 对照组：证明 P3 **不是**闸门失效，而是**约束缺失** |

⚠️ 本探针里的审批 / 发布是**机制探针**，**不构成任何业务批准**；
脚本**不落在 `app/tests/` 下** ⇒ **CI 测试面零变化**。

---

## 6　引用召回 14 键：与「文档层锚点缺失」的**关系**（**不是同一件事**）

> 矩阵列：`citation_gap`（缺什么）+ `citation_gap_cause`（成因）｜`artifacts/consistency-matrix.csv`

| 形态 | 键数 | 键 | 成因 | 锚点是否可核 |
|---|---:|---|---|---|
| 期望引制度、实测没引 | **12** | 6 个 V15 题的 `00` / `01` 模式 | **模式开关**：`doc_context_injected=False` ⇒ 制度原文**根本没进 prompt** | **可核**（`POLICY-PROC-001` / `PROC-D*` 均 `anchorVerifiable=True`） |
| 只引制度、丢了数据引用 | **2** | `V15-CROSS-ORG#10`、`V15-REVOKED-B#10` | **引用选择**：答案只留了制度锚点 | **可核**（`PROC-D1` / `PROC-D5` / `PROC-D6`） |
| （不计入）拒答模式无引用 | 4 | `FUSION-013/014` 的 `00` / `01` | 期望 `decision=deny` ⇒ **正确行为**，不计缺口 | — |

⇒ **结论**：
1. **14 键的期望引用锚点 100% 可核** ⇒ 引用召回缺口**不是**文档层缺陷；
2. 真正的锚点缺失在**名册层**（`FUSION-015`~`020` 的 `#clause-N`，6 题，I-07），**不在**这 14 键里；
3. 缺口成因分两类：**模式开关**（12 键）与**引用选择**（2 键）⇒ 修法不同；
4. 评分器**只校验「引用在允许锚点内」**、不校验召回 ⇒ `citationAccuracy = 1.0` 有误导性；
   「期望引用召回是否进判定口径」属**判据裁定**（A01 的 U4）⇒ **本包不自行加严**。

---

## 7　本包自验

| 项 | 结果 |
|---|---|
| 一致性矩阵（32 键） | ✅ `artifacts/consistency-matrix.csv`（17 列 × 32 行） |
| 名册矩阵（40 题） | ✅ `artifacts/roster-matrix.csv` |
| 不一致清单 | ✅ `artifacts/inconsistency-list.csv`（**14 条** × 7 列） |
| 量纲联合校验 | ✅ `artifacts/dimension-cross-check.json`（2 题 × 3 层 + 6 条结论 + 14 份合同分布） |
| 规则层 API 链路 | ✅ `artifacts/rule-layer-api-probe.json`（6 步，含 409 对照组） |
| A01 结果表列演进适配 | ✅ **按列名解析**（`exec_status` / `a04_status` / `retry_attempts` 三列新增不影响本包） |
| 5433 只读 | ✅ 工具内置 `_readOnly` 守卫（非 SELECT/WITH 或含写关键字即抛错） |
| 写入隔离 | ✅ 只写本包专用库 5434；未写 5433 / Milvus / MinIO |
| CI 测试面 | ✅ **零变化**（未新增 / 未改 `backend/app/tests/**`、`.github/**`、CI 基线文件） |
| 是否发现**产品代码缺陷** | ❌ **未发现可在本包修的代码缺陷**：14 条不一致全部是口径 / 契约 / 真值 / 审批链问题；唯一的技术缺口（I-13「审批人 ≠ 发布人」）是**已登记的 D03 `D03-SEP`**，按任务书「发现新缺陷单独登记」⇒ **只复现不修** |
| 敏感信息 | ✅ 产物中无口令 / token / api_key（探针日志里的库名与口令已脱敏） |
| 原始证据未被改写 | ✅ A01 的 `artifacts/` 原样引用，未触碰 |

### 7.1　**失败与不确定项（如实留痕）**

| # | 项 | 状态 |
|---|---|---|
| E1 | **未跑 pytest** | 本包**未改** `backend/app/tests/**` ⇒ 无新增单测可跑；且并行纪律禁止跑全量 |
| E2 | **未重跑 A01 的 32 键（LLM 生成）** | 上游已产出同数据快照的落盘结果；本包做的是三层证据校验，重跑只会产生同一批键的第二份读数。⇒ **本包结论不是新的融合读数** |
| E3 | **正式 40×4 得分** | **待验** —— 正式计分集为空（`review_status` 40/40 = `candidate`） |
| E4 | 015~020 的**条款级锚点**与 **≥L2 身份** | **待验** —— 锚点不可核 + `DOC-EVAL-002` 为 L2 |
| E5 | 013/014 的**量纲裁定** | **待裁定** —— 本包只出证据 |
| E6 | **撤权后重放不取回旧证据**的端到端实测 | **待验** —— B03 F3：授权写路径从未被调用 |
| E7 | 语义层「已发布」以哪张表为准 | **待验** —— 本包只登记两表判据分歧（I-06），不裁定 |

### 7.2　**假红记录**：无

本包未跑 pytest（未改测试面）⇒ 无同机并行假红风险；三支工具均单进程前台执行、退出码 0。

---

## 8　给下游的**一句话**

> **三层里，文档层最实（锚点可核）、语义层最虚（量纲与单位无处登记）、规则层是空的（但机制是好的）。**
> **量纲 4 条已经闭环到「合同原文自身 6.1/6.2 互证」这一层** ⇒ 证据齐了，**裁没裁是法务的事**。
> **A05 正式评分前请先处理 I-02 / I-03 / I-09**：否则 FUSION-013 只会输出与模型无关的失败，
> 且 40 题的正式计分集**根本为空**。
> **D05 请按 I-14 派单**：规则层要补的是**审批**，不是代码。
