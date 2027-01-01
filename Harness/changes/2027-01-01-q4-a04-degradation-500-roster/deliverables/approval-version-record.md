# 样本扩容审批与版本记录（D-10）

| 项 | 值 |
|---|---|
| 变更 | Q4-A04 · 500 题扩容（补 200 题 + 融合题补 60 → 100） |
| 授权决定 | **D-10**：接受 A04 扩容建议——补 200 题（生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12）；融合题补 60（40 → 100） |
| 签认人 | **孙启琳**（`sunql 孙启琳`，五类业务签核角色兼任 / 业务负责人） |
| 签认日期 | **2027-01-01** |
| 决定记录 | `Harness/changes/2026-12-31-q4-authz-decisions/decision-authorization-batch.md#D-10` |
| 版本号 | **`expansion-2027-01-01`** |

## 1　版本清单（SHA-256）

| 文件 | 行数 | SHA-256 |
|---|---:|---|
| `backend/scripts/eval/fixtures/fusion/cases-expansion.jsonl` | 60 | `1e092bb964c6d142d4292be3ef8d09beb806e68814296d49a460cb9bccf868d5` |
| `backend/scripts/eval/fixtures/fusion/roster-500.jsonl` | 500 | `7c0ef32ec65e22f3033c73b075dfc8eec4a79d408fa41e1441000a811d3ba0a7` |
| `backend/scripts/eval/fixtures/fusion/plans-500.jsonl` | 400 | `28ddb1bff58cd158a52e4e392fb221ff327fecdcdd210dc1de17c6d73024d7f3` |

历史版本（**只读，未修改**）：
- `backend/scripts/eval/fixtures/fusion/cases.jsonl`（40 行，SHA `cf85693623476f9e…`）
- `backend/scripts/eval/fixtures/fusion/roster.jsonl`（300 行，SHA `6c13662887020a68…`）
- `backend/scripts/eval/fixtures/fusion/plans.jsonl`（160 行，SHA `147945fb004a081f…`）

## 2　本次扩容内容（按 D-10 配额，全部落位）

| 分层 | 新增题 | 其中融合题 | 其中候选题干 |
|---|---:|---:|---:|
| 生产 | 100 | 20 | 80 |
| 采购 | 36 | 20 | 16 |
| 历史引用 | 27 | 6 | 21 |
| 越权拒答 | 25 | 4 | 21 |
| 规则冲突 | 12 | 10 | 2 |
| **合计** | **200** | **60** | **140** |

- 新融合题：`FUSION-041`～`FUSION-100`，全部 `review_status=candidate`、`reviewer_ref=null`（**不代签**），真值由既有夹具 / `golden.json` 推导（可复算）。
- 新候选题干：`CAND-0261`～`CAND-0400`，`pending`，无真值/证据（缺依据）。
- 硬约束核验：语义键唯一 500；四模式计划 400 行 = 100 题 × 4（**不计新增题**）；未拆分同题、未复制四模式凑数。
- 口径声明：**融合题 = 旧 40 + 新 60 = 100**（D-10 原文）；旧 40 中 12 道驳回题（D-11/D-17）**另账**、未扣减。

## 3　不代签声明

业务签认仅覆盖**样本扩容（题量与配额）**；60 道新融合题的**逐题真值签核**与**模型绑定**未发生，仍为 `candidate`，由后续业务签核流程处理（见 `handoff-d01-signoff-checklist.csv`）。
