# Q4-A04 · baseline ｜ 退化评估与 500 题名册准备（含 500 题扩容）

**任务**：Q4-A04（第四批 V1.3 ｜ A 线 ｜ W1 ｜ 准备与核对 ｜ 来源 G3/G5 样本治理）
**日期**：2027-01-01（扩容器落盘 2027-01-02）｜ **候选**：分支 `feat/q4-a04-regression-500-roster`，基点/main `e3047a57`（本包合并 main 后提交）
**分支**：`feat/q4-a04-regression-500-roster`（worktree `.worktrees/q4-a04`）
**性质**：**准备与核对 + D-10 授权扩容内容**（新题为 `candidate`，**不代签**；不改产品代码/旧题库/旧名册/金标/判据；不写 5433；不合并/不推 main/不开 PR）

---

## 1　执行前核对（`evidence/06-env-baseline.log`）

| 项 | 实测 |
|---|---|
| 分支 | `feat/q4-a04-regression-500-roster` |
| 基点/main | `e3047a57`（已 merge main 进本分支：承接 A05 28×4 / B06 / 签核与裁定） |
| 本包专用库 | `localhost:5434 / qa_metadata_test_q4a04`，`alembic_version = 0235`（只读版本；本包不写库） |
| 5433（dev/prod 同库） | **未连接、未写入** |
| 运行环境 | `backend/.venv/bin/python`（Python 3.12.16） |

---

## 2　输入基线（只读；SHA-256 见 `artifacts/roster-500-summary.json#inputs`）

| 输入 | 路径 | 行数 | SHA-256（前 16） | 说明 |
|---|---|---:|---|---|
| 40 题题库（旧版，只读） | `backend/scripts/eval/fixtures/fusion/cases.jsonl` | 40 | `cf85693623476f9e` | 28 approved / 12 rejected |
| 60 题扩容融合题（新） | `backend/scripts/eval/fixtures/fusion/cases-expansion.jsonl` | 60 | `1e092bb964c6d142` | `FUSION-041`～`FUSION-100`；全部 `candidate`；answer 56 / deny 4 |
| 300 题旧名册（只读） | `backend/scripts/eval/fixtures/fusion/roster.jsonl` | 300 | `6c13662887020a68` | 保留不改 |
| **500 题新名册（D-10 版）** | `backend/scripts/eval/fixtures/fusion/roster-500.jsonl` | 500 | `7c0ef32ec65e22f3` | 旧 300 逐行照录 + 新 200；版本 `expansion-2027-01-01` |
| 160 行旧计划（只读） | `backend/scripts/eval/fixtures/fusion/plans.jsonl` | 160 | `147945fb004a081f` | 40 题 × 4 模式 |
| **400 行新计划** | `backend/scripts/eval/fixtures/fusion/plans-500.jsonl` | 400 | `28ddb1bff58cd158` | 100 道融合题 × 4 模式 |
| A05 正式基线 | `Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/deliverables/per-row-results.csv` | 112 | `ebb7f99ff6f0ef7b` | 28 题 × 4；G2 不通过（2/112） |
| A01 32 键诊断基线 | `Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/rescore-after-review-fix/mode-results.csv` | 32 | `35c81adbd1911f02` | 评分器 30 pass / 2 fail |
| B06 300 题语义集 | `Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/deliverables/semantic-accuracy-300-unknown.csv` | 9 | — | 全 unknown（exit 3） |

---

## 3　上游事实（2027-01-01 签核 / 裁定后）

| 事实 | 值 | 来源 |
|---|---|---|
| 40 题签核 | **28 approved / 12 rejected**（`reviewer_ref = sunql 孙启琳`，凭据齐备） | `Harness/changes/2027-01-01-q4-signing-and-rulings/summary.md` |
| 12 项口径争议 | **全部裁定**（Q1～Q12，`DISPUTE_RESOLUTIONS`） | `scripts/eval/fusion/disputes.py` |
| 驳回题 | 12 题（D-11 / D-17），从正式题集剔除，**未替换** | D-11 / D-17 |
| 正式分母 | 40 − 12 = **28 题**（28 × 4 = 112 键） | A05 formal28 |
| A05 正式成绩 | **G2 不通过**：通过 2/112（1.79%）、引用 4.00% | A05 summary |
| B06 300 题语义集 | **unknown**（空集） | B06 summary |
| D-10 扩容授权 | 孙启琳 2027-01-01：补 200 题 + 融合题补 60（40 → 100） | `decision-authorization-batch.md#D-10` |
| 5433 | 本包未连接；仅引用只读快照 | — |

---

## 4　本包核心基线数字

| 项 | 值 | 证据 |
|---|---|---|
| 500 题名册 | **500 唯一行**（旧 300 + 新 200）；题号重复 0；语义键重复 0 | `roster-500-summary.json#counts/#dedupe` |
| 五维去重（题号/语义/角色/口径版本/快照） | 五键齐全 **240**（旧 40 + 新 60 融合 + 新 140 题干）；缺 260（旧候选题干）；重复 0 | 同上 |
| 五类 | **已批 28 / 待批 60 / 冲突 12 / 过期 0 / 缺依据 400** = 500 | `roster-500-categories.csv` |
| 五分层 | 采购 180 · 生产 100 · 规则冲突 90 · 历史引用 65 · 越权拒答 65 | `roster-500-strata.csv` |
| 新 200 配额（D-10） | 生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12（**全部落位，gap=0**） | 同上 |
| 融合题 | **100**（旧 40 + 新 60）；其中已批 28 / 驳回 12 / 待批 60；非驳回 **88**（距 100 缺 12）；有证据引用 93（7 道 deny 按契约无引用） | `roster-500-summary.json#counts/#gaps` |
| 可执行性 | 候选预跑 100；正式可执行 28；缺业务批准 94；缺真实素材 406 | `roster-500-summary.json#executability` |
| 退化基线 | 可评估 3 条：B-A01-32-CURRENT / B-A01-32-RAW（32 键诊断）、**B-A05-28x4（112 键，正式基线，G2 不通过）**；不可评估：B-A05-40x4（计划）、B-300（unknown）、B-500（未正式回放） | `degradation-baselines.csv` |
| 小样本负例 | **11 / 11 通过** | `small-sample-negative.json` |

---

## 5　本包**不做**什么（边界）

- 不代签：60 道新融合题全部保持 `review_status=candidate`、`reviewer_ref=null`；
- 不修改旧题库/旧名册/旧计划（历史名册只读，新版另出新文件）；不改已签核 28 题签核数据；
- 不编造真值：新 60 融合题真值全部由既有夹具 / golden.json 推导（可复算）；
- 不写 5433、不写共享库；不执行正式 500 题回放；
- 不合并、不推 main、不开 PR；不改 `frontend/src/i18n/*.ts`。

---

## 6　产物清单

```
Harness/changes/2027-01-01-q4-a04-degradation-500-roster/
├── baseline.md / design.md / tasks.md / verification.md / rollback.md / summary.md
├── tools/
│   ├── q4a04_roster_prepare.py / q4a04_roster_core.py
│   ├── q4a04_degradation_judge.py / q4a04_degradation_common.py / q4a04_small_sample.py
├── artifacts/
│   ├── roster-500-candidate.csv（500 行）/ roster-500-summary.json
│   ├── roster-500-categories.csv / roster-500-strata.csv
│   ├── fusion-evidence-map.csv（14 前缀，100 融合题）/ signoff-role-tally.csv
│   ├── degradation-baselines.csv / degradation-review.csv / degradation-review-28x4.csv / degradation-review-40x4.csv
│   ├── degradation-criteria.json / degradation-inputs.json
│   └── small-sample-negative.json
├── deliverables/
│   ├── handoff-a06-frozen-roster.md
│   ├── handoff-d01-signoff-checklist.csv
│   └── approval-version-record.md（扩容审批与版本记录）
├── logs/commands.log
└── evidence/
    ├── 01-roster-prepare.log / 02-degradation-review.log / 03-small-sample.log
    ├── 04-existing-cli-gates.log / 05-judge-selftest.{json,csv,log} / 05-judge-selftest-candidate.csv
    ├── 07-a05-judge-selftest.{json,csv,log} / 07-a05-judge-selftest-candidate.csv
    ├── approved-manifest.json / official-set.json / score-empty.json
    └── 06-env-baseline.log
```
