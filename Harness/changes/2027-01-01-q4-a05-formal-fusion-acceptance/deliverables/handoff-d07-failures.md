# Q4-A05 → Q4-D07 交接：失败样本（L3 反馈/复测起点）

- 来源：Q4-A05 正式 112 键矩阵（`evidence/formal-run/`），**真实模型** `Qwen3.8-27B-4bit`（本地 oMLX 127.0.0.1:8888，费用 0）
- 逐条失败样本：`deliverables/failure-samples.csv`（**110 条** = 112 − 2 通过）
- 逐行全量结果：`deliverables/per-row-results.csv`（112 行，含 runId=`execution_id`、sessionId、`attempt`、SQL 摘要、引用、原始答案、评分、失败理由）
- 机器可读汇总：`evidence/failure-samples.json`、`evidence/g2-metrics.json`

## 1　失败样本分布（评分器原话）

| 原因码 | 条数 | 键分布 |
|---|---:|---|
| `ANSWER_REFUSED` | 50 | 25 道应答题 × 模式 `00`/`01`（无 SQL 又无文档注入 ⇒ 模型正确拒答，评分器期望 answer） |
| `CROSS_ORG_LEAK`（出界引用 `POLICY-PROC-001`） | 46 | 23 道数据类题 × 模式 `10`/`11`（运行器注入制度副本并列入可用引用，但题库允许锚点不含它） |
| `CROSS_ORG_LEAK`（拒答正文含「甲」） | 6 | `FUSION-027/028/032` × 模式 `00`/`01`（题面自带「甲」，`_textLeak` 误伤） |
| `DENY_REFUSED_WRONGLY` | 6 | `FUSION-027/028/032` × 模式 `10`/`11`（注入文档后模型作答而非拒答） |
| `VALUE_MISMATCH`（breakdown 不可产出） | 2 | `FUSION-013` × 模式 `10`/`11`（期望 `breakdown={'per_day':0.003}`，输出契约无此字段） |

**通过键（2）**：`FUSION-014#10`、`FUSION-014#11`（prepayment_rate = 0.3 比例 ⇔ 模型输出 30% 经量纲归一化判定一致）。

## 2　根因/责任方（详见 `deliverables/defects.md`）

| 根因 | 缺陷号 | 责任方 | 是否模型质量问题 |
|---|---|---|---|
| 正式驱动对数据题无 SQL（`sql=None`）且模式期望分叉 | D-Q4A05-01 | A03 / A02 | **否**（接线/口径） |
| 013 期望行 `breakdown` 不可产出 | D-Q4A05-02 | A04/A01 | **否**（题库契约） |
| 013/014 缺 `deny_modes` | D-Q4A05-03 | A04 | **否**（题库契约） |
| 注入制度副本不在题库允许锚点内 | D-Q4A05-04 | A02/A03/A04 | **否**（注入/锚点口径） |
| `_textLeak` 误伤题面自带「甲」 | D-Q4A05-05 | A04 评分器 | **否**（评分器误判） |
| 真实跨组织数据引用（如 PROC-D5 出现在 A 组织题） | — | — | **实测 0 条**（无真实越权） |

> **D07 用途建议**：以上 110 条可作为 L3「错答样本」来源，但按 05 规则，它们**不是模型能力缺陷**（除 `DENY_REFUSED_WRONGLY` 6 条含模式接线成分）；
> 建议 D07 优先把 D-Q4A05-01/02/03/04/05 作为「口径/接线缺陷」派单到 A01/A02/A03/A04，修复后以**新候选**重跑 112 键再取整改前后差异。
> 保留现场：失败主记录全在（`attempt=1`，无重试覆盖）；原始答案在 `per-row-results.csv.answer_text`。
