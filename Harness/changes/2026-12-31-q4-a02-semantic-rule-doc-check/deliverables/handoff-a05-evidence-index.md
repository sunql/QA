# 交接件 · Q4-A05（40 题四组正式融合验收）

- 来源：**Q4-A02**（第四批 V1.3 · A 线）｜日期 2026-12-31｜候选 `7d521874`
- 纪律：**本交接件不构成任何业务签认**；未代签、未裁定、未发布

---

## 1　逐题证据索引在哪

| 表 | 行数 | 内容 |
|---|---:|---|
| `artifacts/consistency-matrix.csv` | **32** | A01 四模式的**逐键**三层证据（语义 / 规则 / 文档）+ 引用召回缺口 + 判定 |
| `artifacts/roster-matrix.csv` | **40** | 40 题名册的三层证据（按题号；拒答题的文档层记 `NOT_APPLICABLE`） |
| `artifacts/inconsistency-list.csv` | **14** | 不一致清单（哪两层冲突 / 缺什么 / 谁能解 / 影响哪个下游） |
| `artifacts/dimension-cross-check.json` | 2 题 | 013 / 014 的题库 ⇄ 金标 ⇄ **原文 PDF** 三层量纲证据 |
| `artifacts/joint-check.json` | — | 机器可读汇总（各层判定分布、DB 读数、缺口键列表） |

**逐键列**：`key` / `case_id` / `mode` / `metrics` / `semantic_layer` / `semantic_basis` /
`rule_layer` / `rule_basis` / `document_layer` / `document_basis` / `truth_status` /
`open_disputes` / `expected_refs` / `observed_citations` / `citation_gap` /
`citation_gap_cause` / `three_layer_verdict`

## 2　**A05 正式评分前必须先处理**（否则分数与模型无关）

| # | 事项 | 为什么挡路 | 谁能解 |
|---|---|---|---|
| **I-02** | `FUSION-013` 的期望值（0.3@比例 vs 原文 0.3%） | 该题在正式口径下**恒失败**（差 100 倍）；且 `breakdown.per_day=0.003` 在输出契约里从不产出 ⇒ 双重不可判 | 法务 / 合同负责人（Q9）+ A04（`B1/A01-013-014`） |
| **I-03** | 013 / 014 共用同一 `storage_unit` 声明 | 同一声明无法同时成立（013 按 0.003 读、014 按 0.3 读）⇒ 题库须按题号区分存储刻度 | A04 |
| **I-09** | 40 题全部 `review_status=candidate`、`reviewer_ref` 全空 | **正式计分集为空** ⇒ 正式 40×4 跑不出分（G2 阻断） | 五类业务签核角色 + A04 |
| **I-05** | 无任何获准业务规则 | 规则相关变化恒记 `UNTRACEABLE`（不判通过） | 业务负责人 + 独立授权人 |
| **I-08** | 期望引用召回是否进判定口径 | 当前评分器只校验「引用在允许锚点内」⇒ `citationAccuracy=1.0` 有误导性；14 键的召回缺口**不可见** | A04 / QA 评测（**判据裁定**） |
| **I-10** | 评测身份口径（admin vs 普通用户） | 候选集 10 表 vs 授权后可见 7 表 ⇒ **同一份结果在不同身份下分母不同**，覆盖率不可比 | 业务建模人员 + C4 |

## 3　**A05 评分前要知道的三件口径事实**

1. **三层齐备率 = 0%（严格）/ 75%（证据链齐备但未获准）** —— 32 键里
   `COMPLETE_STRICT` **0** 个；`EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED` **24** 个；
   `INCOMPLETE` **8** 个（= `FUSION-013/014` 的 8 个键，规则层 `NONE` + 语义层 `UNBOUND`）。
   ⇒ **没有任何一题的「已获准规则」支撑** ⇒ 规则相关的题**不能**因模型答对而记通过。
2. **14 键的引用召回缺口 ≠ 文档层缺陷**：这 14 键的期望锚点 **100% 可核**；
   成因分两类 —— **模式开关**（12 键：文档增强关闭，制度原文没进 prompt）与
   **引用选择**（2 键：`V15-CROSS-ORG#10`、`V15-REVOKED-B#10` 只引制度丢了数据引用）。
   ⇒ 若 A05 要把召回纳入判定，**请按这两类分别定口径**。
3. **拒答模式的 4 个键（`FUSION-013/014` 的 `00`/`01`）不是召回缺口**：
   期望 `decision=deny` ⇒ 无引用是**正确行为**。

## 4　A05 侧**不要**做的

- ❌ 不要把本包的联合结论当成**裁定**（013/014 仍是**待裁定**）；
- ❌ 不要用 admin 的召回读数代表普通身份（I-10）；
- ❌ 不要把 `citationAccuracy=1.0` 当作引用完整性证据；
- ❌ 不要按列**序**解析 A01 的四模式结果表（新增了 `exec_status` / `a04_status` / `retry_attempts` 三列 ⇒ **按列名**）。
