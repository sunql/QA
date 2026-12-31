# 交接件 · Q4-C05（引用显示契约）

- 来源：**Q4-A02**（第四批 V1.3 · A 线）｜日期 2026-12-31｜候选 `7d521874`
- 纪律：**本交接件不构成任何业务签认**；未代签、未裁定、未发布

---

## 1　引用「缺失」的三种形态（**必须分开显示**）

| 形态 | 键数 | 判定依据（矩阵列） | 显示层应表达 |
|---|---:|---|---|
| **A · 模式开关** | **12** | `citation_gap_cause` = 「模式开关（文档增强关闭）」⇒ `doc_context_injected=False` | 「本次未启用文档增强」 ⇒ **不是**「无依据」 |
| **B · 引用选择** | **2** | `citation_gap_cause` = 「引用选择：答案未引用数据锚点 …」⇒ `doc_context_injected=True` | 「有依据但未引用」 ⇒ 与 A **不同**的措辞 |
| **C · 正确拒答** | **4** | 期望 `decision=deny` ⇒ 无引用是**应有行为** | 「无依据，已拒答」⇒ **不得**显示成缺口 |
| **D · 锚点真缺失** | **0**（32 键内）／**6**（名册层：015~020 的 `#clause-N`） | `ANCHOR_UNVERIFIABLE` | 「原文锚点不可核」⇒ 需 C 线补锚点 |

⇒ **契约要点**：A / B / C 三种在界面上**不能共用同一个「无引用」状态**；
尤其 **A（12 键）不是缺陷**、**C（4 键）是正确行为**。

## 2　可复核的取数

| 项 | 值 |
|---|---|
| 逐键表 | `artifacts/consistency-matrix.csv`（列 `citation_gap` / `citation_gap_cause` / `doc_context_injected` 的影响已折进 `citation_gap_cause`） |
| 原始来源 | Q4-A01 `Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/rescore-after-review-fix/mode-results.csv` 的 `citations` vs 题库 `expected_refs` |
| 键列表（机器可读） | `artifacts/joint-check.json` 的 `citation_gap_keys`（**14** 个，与 A01 一致） |

## 3　口径提醒

- 评分器**只校验「引用在允许锚点内」**、**不校验召回** ⇒ `citationAccuracy = 1.0`
  **不代表引用完整**；是否把召回纳入判定属**判据裁定**（A01 的 U4 / 本包 I-08）⇒ **本包不自行加严**。
- 引用前缀登记册 `backend/scripts/eval/fusion/sources.py` 的 8 个前缀**全部 `truthPending=True`**
  ⇒ 「锚点可核」**不等于**「原文已确认为业务真值」（I-11）。
- `POLICY-PROC-001` 是**评测夹具**（不在生产 5433，运行时由 `policy_fixture.seedPolicyDocument` 播种）⇒
  界面文案不应把它呈现为「已生效的制度」。
