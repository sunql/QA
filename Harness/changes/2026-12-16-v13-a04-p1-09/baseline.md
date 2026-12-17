# A04 · P1-09 采购评测题审核与评分器 — 基线（V1.3 批次 3 / A 线）

```
工作包   A04 · P1-09（采购评测题审核与评分器）
分支     feat/v13-a04-p1-09（基于 origin/main 8291a2a9）
工作区   .worktrees/v13-a04
任务书   docs/1211/1214/QA_Harness_Special_Batch3_V1.3/A_统一问答与融合评测/A04_P1-09_采购评测题审核与评分器_Harness_V1.3.md
执行日期 2026-12-17（任务书归档目录日期 2026-12-16）
```

## 1. 复用的既有资产（**不改写**）

| 资产 | 路径 | 复用方式 |
|---|---|---|
| 40 题候选 | `backend/scripts/eval/fixtures/fusion/cases.jsonl`（40 行） | 只读；本包**不代签、不改写**期望值 |
| 300 题名册 | `backend/scripts/eval/fixtures/fusion/roster.jsonl`（300 行） | 只读；260 候选题据此列待补字段与责任 |
| 160 条计划 | `backend/scripts/eval/fixtures/fusion/plans.jsonl`（160 行 = 40 题 × 4 模式） | 只读；模式清单由此派生 |
| 离线校验器 | `backend/scripts/eval/validate_cases.py` + `backend/scripts/eval/fusion/schema.py` | 直接复用其结构校验与原因码 |
| 题库生成器 | `backend/scripts/eval/build_fusion_cases.py` | 只读复用 `buildCases()` / `buildRoster()` |
| 采购夹具 | `backend/scripts/eval/fusion/procurement_fixture.py`（D1～D7） | 只读；跨组织可见范围判定用 |
| 审批册 | `Harness/changes/2026-12-15-p1-09-batch1/approval-dossier.md`（§5 的 12 项口径、§7 签核区） | 逐题争议与责任人来源 |
| 审批名册 | `Harness/changes/2026-12-15-p1-09-batch1/approval-roster.csv`（40 行） | 对照用；本包另出机器可读缺件表 |
| 前序交接 | `Harness/changes/2026-12-15-p1-09-batch1/handoff-p0-05-ont-06.json` | 三个源文件 SHA-256 前 16 位与本包实测一致（见 §3） |

## 2. 基线事实（进入本包时已成立，**本包未改变**）

| 事实 | 实测 | 证据 |
|---|---|---|
| 40 题**全部** `review_status=candidate` | `{'candidate': 40}` | `precheck` 输出 |
| `reviewer_ref` **全部为空** | 40/40 空 | `cases.jsonl` |
| **业务已批准题数 = 0** | `approvedCount=0` | `approved-manifest.json` |
| 300 题名册去重（含首批 40，不累计为 340） | 300 行 / 题号唯一 | `test_x07_*`（P1-09 基线套件） |
| 160 条唯一计划行，四模式各 40 | `len(plans)==160` | `test_x03_*` |
| 夹具聚合：A 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件 | 全绿 | `test_x06_*` |

⚠️ **「结构有效 40」≠「已批准 40」**：结构有效只说明必填字段齐、无重复、无负例带真值；
业务批准另需 `review_status=approved` **且** `reviewer_ref` 非空。

## 3. 源文件指纹核对（**与前序交接一致 ⇒ 题库未被改动**）

| 文件 | SHA-256 前 16 位 | 前序交接值 | 一致 |
|---|---|---|---|
| `cases.jsonl` | `0e4dcf1cee537973` | `0e4dcf1cee537973` | ✅ |
| `roster.jsonl` | `287282b80175bf5a` | `287282b80175bf5a` | ✅ |
| `plans.jsonl` | `f49d308d5f9e2c76` | `f49d308d5f9e2c76` | ✅ |

全量 SHA-256 见 `approved-manifest.json` 的 `sourceFiles`。

## 4. 未复用 / 不在本包范围

- **真实评分运行**（A05 独占）：本包只交**评分器与清单**，不跑 160 条计划；
- **业务签核**：不由本包产生（本包只登记缺件）；
- **题库扩建**：不提前扩到 500 题（任务书 A04.04 明写）；
- **迁移 / API / 前端**：本包**无**迁移、**无** API 变更、**无**前端改动；
- **D5 的处置**：B 组织样本 D5 不进入 A 组织的答案/引用/统计（仅在明确跨组织的
  003/004/005 与口径题里出现，且必带 `CROSS_ORG_SCOPE` 缺件标记）。
