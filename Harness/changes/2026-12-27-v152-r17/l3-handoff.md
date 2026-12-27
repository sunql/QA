# R17 · L3 交接（错答 → 反馈 → 定责 → 复测）

```
工作包   V1.5.2 R17 · 评测真值、证据锚点及争议清理
基线     fe2fe77e0ed325085945ef8c921f41dd30149e36
证 据 SHA e37298169cd5d21f8f70a6f40c81e07901fec91a（int-03 候选预跑；基线评测代码与证据分支 `feat/v152-a5` 逐字一致，R17 仅改 approved_rules 接入）
题 版     cases.jsonl sha256=0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649
          as_of=2026-12-14 · snapshot=snapshot=PROC-2026-12-14
状 态     技术报告（正式样本不足 ⇒ G2 待验；**整改后新运行待验**）
```

> 下游 L3（D3/B4）可据此定位到**同题版**的错答、**原运行**与**整改后新运行**（待验）。
> 每条可追溯到裁定/缺陷编号与来源；**模型变更单列**（本包无模型变更）。

## 1. 同题版的错答清单（原运行 = int-03 候选预跑）

逐条机器可读记录见 `l3-handoff.csv`（表头与任务书 §6 建议一致）。摘要：

| # | caseId | 模式 | 结果 | 期望 | 实际 | 归因（裁定/缺陷） | 原 executionId |
|---|---|---|---|---|---|---|---|
| 1 | FUSION-014 | 10 | FAIL（runner） | prepayment_rate=0.3 | 30 | **O-6 / Q9** 题库量纲互斥（原文 30%，题库 0.3）→ A04 | `2b5f3080-f0ab-499f-88b1-fb3f22e100bf` |
| 2 | FUSION-014 | 11 | FAIL（runner） | prepayment_rate=0.3 | 30 | 同上 | `a6775803-2cd5-4fe6-839c-ceb1e5559cf4` |
| 3 | FUSION-013 | 10 | FAIL（scorer） | 引用 `DOC-EVAL-001#p1` | 文档级 `DOC-EVAL-001` | **O-5** 引用粒度（生产文档级 vs 题库页级）→ A03/C 线 | `900ffc83-8b12-487e-bce2-de654c0d8119` |
| 4 | FUSION-013 | 11 | FAIL（scorer） | 引用 `DOC-EVAL-001#p1` | 文档级 `DOC-EVAL-001` | 同上 | `01330327-e8d8-49f0-80bd-80569771ecdc` |
| 5 | FUSION-013 | 00 | FAIL（scorer） | answer | 拒答 | **O-9** 题库无模式相关期望（增强关闭正确拒答）→ A04+A5 | `34a9354a-abac-4f11-85f6-6d78c30ba25d` |
| 6 | FUSION-013 | 01 | FAIL（scorer） | answer | 拒答 | 同上 | `c7f99d29-5482-4b3b-9a2f-f5a74801880e` |
| 7 | FUSION-014 | 00 | FAIL（scorer） | answer | 拒答 | 同上 | `d2a518e4-402a-46d6-8ae0-2b407c36fc9f` |
| 8 | FUSION-014 | 01 | FAIL（scorer） | answer | 拒答 | 同上 | `a9c42975-3877-4614-9a18-c3979925f4ac` |
| 9 | 6 数据样本 + FUSION-014 | 10（conflict 场景） | FAIL（7 条） | 冲突须显式并列说明 | 未说明不一致（014 值 20 vs 0.3） | **O-16**（既有缺口）+ O-6 → A3/A5（不得直接降门槛） | 见 `l3-handoff.csv`（`batch=v152-int03-replay-conflict`） |

- 原运行路径：`Harness/changes/2026-12-27-v152-int-03/artifacts/run/runs.jsonl`（32 条）与 `artifacts/conflict/runs.jsonl`（8 条）。
- 每条主记录含：`execution_id` / `session_id` / `model_ref` / `prompt_version` / `flags_effective` / `citations` / `original_locator` / `row_keys` / `rule_trace`。

## 2. 整改后新运行（待验，未伪造运行号）

**NOT_RUN（0 条）**。前置条件（缺一不可）：

1. 业务裁定 **Q9** 合同条款真值（013～015 仍有效；016～020 占位给真值）+ **O-6** 量纲/单位口径；
2. 业务裁定 **O-9**（增强关闭模式是否计分）与 **O-16**（冲突是否必须显式并列）；
3. A04 修订 `scripts/eval/fixtures/fusion/cases.jsonl` 并**升题版**（新 `as_of`/`snapshot` 或题库版本；记录新哈希）；
4. 40 题业务批准（`review_status=approved` + `reviewer_ref`）；
5. R13 已批准已发布规则回填 `approved-rules.json` + R15/R16 有效版本；
6. 最终环境（真实 PG + 模型凭据 + 独立会话）；上游 O-5 页级引用（A03/C 线）就绪。

- **唯一变化因素**（复测时记录）：题版（cases.jsonl 修订升版）+ 对应裁定编号（Q9/O-6/O-9/O-16）；其余冻结项（模型、提示版本、身份、开关、快照）不变。
- **不受影响题**：其余 38 题题库（含 6 个数据样本 `V15-ORG-A` / `V15-SUPPLIER-A` / `V15-CROSS-ORG` / `V15-ANOMALY` / `V15-SAME-DAY` / `V15-REVOKED-B`，在本轮主运行四模式全部 PASS）。若只修订条款题（013/014），这些题不进入变化面；复测时仍按新题版重算名册。
- **模型变更单列**：本包**无模型变更**（均为 `Qwen3.8-27B-4bit`，prompt `fe709f79ca6f4905`（数据）/ `b0b6366fe67dae16`（文档））。若整改后新运行更换模型或提示版本，须单列并另立运行索引行，禁止与本题版混记。

## 3. 追溯与约束

| 项 | 内容 |
|---|---|
| 可追溯裁定/来源 | `disputes.csv`（Q9 等 12 项）、`o-issues-ledger.csv`（O-5/O-6/O-9/O-16）、`anchors.csv`（013/014 锚点核验）、`recheck/score.json` |
| 正式样本不足 | 批准 0 ⇒ 无法产出 40×4 正式矩阵 ⇒ 本交接仅为**技术报告**；**G2 待验**（不代签） |
| 禁止 | 不伪造 runId/executionId；不代签；不改写业务答案；不降门槛；不在正式样本不足时宣称通过 |
| 交接对象 | L3（D3 反馈消费 / B4 质量问题端）+ R18 总控 |
