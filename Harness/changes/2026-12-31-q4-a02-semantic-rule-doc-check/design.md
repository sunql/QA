# Q4-A02 · 语义、规则和文档证据联合校验 · design

- 任务：**Q4-A02**（第四批 V1.3 · A 线 · W1）｜日期 2026-12-31｜候选 `7d521874`
- 性质：**联合校验（只读证据包）** —— 不改判据、不改真值、不代签

---

## 1　为什么需要「联合」校验（问题定义）

上游三个包各说一半，**任何单看一个都得出不了正确结论**：

| 上游 | 说了什么 | 单看的盲区 |
|---|---|---|
| **A01** | 32 键里 4 个失败键全是**量纲**问题；其中 2 个是**真值侧差 100 倍** | 只看「期望 vs 实测」，看不到**期望本身**是否与原文 / 语义登记对得上 |
| **B03** | 726 格授权矩阵 185 格无法判定；**检索分母有三套口径** | 只看「能不能看到」，看不到「看到了以后**有没有依据支撑**」 |
| **D01 / D03** | 规则审批**零批准**；013/014「同值异义 · 待裁定」；四眼技术约束已在、**「审批人 ≠ 发布人」无落点** | 只看「谁批」，看不到「**批下来的规则**能不能解释**这 4 个键**」 |

⇒ **本包要回答的一个问题**：
> **语义层、规则层、文档层三者是否互相印证？**
> 哪个语义键有规则支撑？哪个语义键有文档锚点？三层是否齐备？哪两层冲突、缺什么、谁能解、影响哪个下游？

## 2　三层的**可操作定义**（避免各说各话）

> ⚠️ 三层判据**全部取自仓内已有的 SSOT**，本包不新立口径。

### 2.1 语义层（口径登记）

| 判定 | 定义 | 证据来源 |
|---|---|---|
| `BOUND_EXACT` | 该键的 metric 在语义登记表里有**同名**登记 | `ontology_metric.metric_alias` / `kpi_catalog.kpi_code` |
| `BOUND_DIVERGENT` | 只有**语义等价**登记，但**单位 / 粒度 / 数据源**与题库期望不同源 | 同上（`unit` / `grain` / `data_source`） |
| `UNBOUND` | **无任何**登记 | 同上 |

**关键**：题库 metric（`overdue_rows` / `overdue_units` / `anomaly_rows` /
`late_delivery_deduction_rate` / `prepayment_rate`）在 PG 元库里**一个都没有**
（`late_delivery_deduction_rate` 与 `overdue_rows` 只存在于 `scripts/eval/fusion/` 评测层）。

### 2.2 规则层（获准支撑）

| 判定 | 定义 | 证据来源 |
|---|---|---|
| `APPROVED` | 有**获准**规则（已批准 + 已发布）支撑该判定 | `business_rule_set`（`status=PUBLISHED`）+ R13 `approved-rules.json` `rules[]` |
| `CODE_ONLY_UNAPPROVED` | **只有代码级规则模板**覆盖该口径，**未获准** | `app/services/business_rule/procurement_rules.py` 的 `PROCUREMENT_RULE_TEMPLATE`（分类口径） |
| `NONE` | 既无获准规则，也无代码级模板 | — |

⚠️ `feature_rule` / `data_layer_rule` / `data_quality_rule` **不计入**本层：
它们是**另一套规则系统**（特征风险 / 分层命名 / 数据质量），与 `business_rule_set`
既无 FK、代码也不互调，且其指标与本题的 metric 无关。

### 2.3 文档层（锚点可核 + 载体可达）

| 判定 | 定义 | 证据来源 |
|---|---|---|
| `ANCHOR_VERIFIED_REACHABLE` | 锚点可核 + 载体是**真实文档**且密级 ≤ 普通身份 clearance | `sources.py` `anchorVerifiable` + `document_catalog.security_level`（普通身份 clearance = `[L0,L1]`，因 `l3_acl=0` 且 `restricted_access` 全 false） |
| `ANCHOR_VERIFIED_FIXTURE` | 锚点可核，但载体是**评测夹具**（非业务真值） | `document_catalog` 无该行 ⇒ 运行时播种的夹具（`PROC-D*` / `POLICY-PROC-001`） |
| `ANCHOR_VERIFIED_UNREACHABLE` | 锚点可核，但密级（L2/L3）超出普通身份 clearance | `document_catalog.security_level` |
| `ANCHOR_UNVERIFIABLE` | **锚点本身**在来源产物里不存在 | `sources.py` `anchorVerifiable=False`（`DOC-EVAL-002` 的 `#clause-N`） |
| `NOT_APPLICABLE` | 拒答题（`evidence_refs` 为空）⇒ 文档层不适用 | `cases.jsonl` |

### 2.4 三层齐备（两套口径都要报）

| 判定 | 条件 |
|---|---|
| `COMPLETE_STRICT` | 语义 `BOUND_EXACT` **且** 规则 `APPROVED` **且** 文档层可核可达 |
| `EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED` | 规则 ∈ {`APPROVED`, `CODE_ONLY_UNAPPROVED`} **且** 文档层可核（`NOT_APPLICABLE` 视为通过）⇒ **证据链齐备但未获准** |
| `INCOMPLETE` | 其余 |

## 3　工具设计（三个可复现脚本）

| 工具 | 作用 | 输入 | 只读 / 写入 |
|---|---|---|---|
| `tools/q4a02_joint_check.py` | 产出一致性矩阵 + 不一致清单 | A01 `mode-results.csv`（**按列名**）、`cases.jsonl`、`sources.py`、`truth_status.py`、`disputes.py`、`golden.json`、5433 只读 | 5433 **只 SELECT**（`_readOnly` 守卫拒非 SELECT/WITH 与写关键字） |
| `tools/q4a02_dimension_cross_check.py` | 量纲联合校验（题库 ⇄ 金标 ⇄ **原文 PDF**） | `cases.jsonl` / `golden.json` / `corpus/contract_*.pdf`（**逐页抽正文**） | 纯本地只读 |
| `tools/q4a02_rule_api_probe.py` | 规则层**真实 API 链路**探针 | 专用库 5434 + FastAPI `AsyncClient`/`ASGITransport` | 只写**本包专用库**；**不落在 `app/tests/` 下 ⇒ CI 测试面不变** |

### 3.1 只读守卫

```python
_ALLOWED_PREFIXES = ("select", "with")
_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|merge|copy|call|vacuum|comment|refresh|reindex)\b", re.IGNORECASE)
```
语句首不是 `SELECT`/`WITH` 或命中写关键字 ⇒ **抛错**，不执行。

### 3.2 A01 结果表的**列名解析**（A01 新增 3 列的适配）

A01 在四模式结果表里新增了 `exec_status` / `a04_status` / `retry_attempts` 三列
⇒ **按列名解析**（`csv.DictReader`），**不按列序** ⇒ 本包脚本与 A01 的表格演进解耦。

## 4　量纲 4 条的联合结论设计（**不代签**）

三层证据摆在一起：

| 层 | FUSION-013 | FUSION-014 |
|---|---|---|
| 题库 / 真值层 | `value=0.3` `unit=比例`（=30%）**+ `breakdown.per_day=0.003`** **+ notes「0.3%/天」** ⇒ **同一行内部就指向两个刻度** | `value=0.3` `unit=比例`（=30%），无 breakdown |
| 金标层 | `documents[DOC-EVAL-001].penaltyRate = "0.3%"`；`cases[c-001].locatorAnchors = ["0.3%"]` | `cases[c-002].locatorAnchors = ["30%作为预付款"]` |
| 原文层（PDF 回读） | 第 1 页第六条 6.1：「每逾期一日，按合同总金额的 **0.3%**」；6.2：「累计不超过合同总金额的 **20%**」 | 第 1 页第三条：「支付合同总金额的 **30%** 作为预付款」（30 + 60 + 10 = 100%） |

联合计算（脚本产出）：`scale_factor = 期望百分数 / 锚点百分数`
⇒ 013 = **100.0**（真值侧差 100 倍）；014 = **1.0**（语义相同，仅刻度不同）。

**文档层内部自洽性**（只有联合才有价值的一条）：
按 30%/日 读 ⇒ **单日即越过 6.2 的 20% 上限** ⇒ 与合同自身条款矛盾；
按 0.3%/日 读 ⇒ **67 天**才触顶（与 6.2「逾期超过 30 日可解约」并存）。

⚠️ 以上是**证据**，**不是裁定**。量纲裁定权在 **法务 / 合同负责人（争议 Q9）**
＋ **A04 / QA 评测（审批项 `B1/A01-013-014`）** ⇒ **本包不代签**。

## 5　引用召回缺口 14 键：与「文档层锚点缺失」的**关系**设计

要把两件事**分开**，否则会把「模式开关」误报成「文档层缺陷」：

| 缺口形态 | 键 | 成因 | 与锚点缺失的关系 |
|---|---|---|---|
| 期望引制度、实测没引 | **12 键**（6 个 V15 题的 `00` / `01` 模式） | **模式开关**：文档增强关闭 ⇒ 制度原文**根本没进 prompt** | **无关** —— 这 14 键的期望引用锚点**全部可核**（`PROC-D*` 与 `POLICY-PROC-001` 均 `anchorVerifiable=True`） |
| 只引制度、丢了数据引用 | **2 键**（`V15-CROSS-ORG#10`、`V15-REVOKED-B#10`） | **引用选择**：答案里只留了制度锚点 | **无关** —— 数据锚点 `PROC-D1`/`PROC-D5`/`PROC-D6` 同样可核 |
| 锚点真的缺失 | **0 键**（32 键内） | — | 真正锚点缺失在**名册层**（FUSION-015~020 的 `#clause-N`，6 题） |

⇒ 结论：**14 键 = 判据/口径问题（召回是否计入判定），不是文档层缺陷**。
「是否把期望引用召回纳入判定口径」属**判据裁定** ⇒ 本包只出证据，**不自行加严**。

## 6　下游交接设计

| 消费包 | 交付物 | 位置 |
|---|---|---|
| **A05**（40 题四组正式评分） | 逐键三层证据索引 + 14 条不一致项 + 「正式计分集为空」的实测口径 | `artifacts/consistency-matrix.csv` / `artifacts/inconsistency-list.csv` / `deliverables/handoff-a05-evidence-index.md` |
| **D05**（L2 建模、规则与发布实测） | 规则层「状态空 vs 能力坏」的实测结论 + 规则链断点 + 013/014 待裁定的事实基础 | `artifacts/rule-layer-api-probe.json` / `artifacts/dimension-cross-check.json` / `deliverables/handoff-d05-rules-and-dimension.md` |
| **C05**（引用显示契约） | 引用召回缺口的形态与成因（供显示层区分「无依据」与「有依据未引」） | `artifacts/consistency-matrix.csv` 的 `citation_gap_cause` 列 |
