# Q4-A04 · baseline ｜ 退化评估与 500 题名册准备

**任务**：Q4-A04（第四批 V1.3 ｜ A 线 ｜ W1 ｜ 准备与核对 ｜ 来源 G3/G5 样本治理）
**日期**：2026-12-31 ｜ **候选**：`430080a773c2ac21b1ff8854958c957dfb823460`（= main = origin/main）
**分支**：`feat/q4-a04-regression-500-roster`（worktree `.worktrees/q4-a04`，基点 `430080a7`）
**性质**：**准备与核对**（名册准备 ≠ 正式跑；不代签、不裁定、不改产品代码/题库/金标、不写 5433、不合并/不推 main/不开 PR）

---

## 1　执行前核对（命令与原始输出见 `evidence/06-env-baseline.log`）

| 项 | 实测 | 命令 |
|---|---|---|
| `git status --short` | 仅 `?? Harness/changes/2026-12-31-q4-a04-regression-500-roster/`（本包产物目录） | `git status --short` |
| `git rev-parse HEAD` | `430080a773c2ac21b1ff8854958c957dfb823460` | `git rev-parse HEAD` |
| `git log -1` | `430080a7 feat(q4-w1): 第四批 W1 三包 —— A02 联合校验 + A03 计量漏记修复 + C02 共用样式/表单/工作台` | `git log -1 --oneline` |
| `origin/main` | `430080a773c2ac21b1ff8854958c957dfb823460`（= HEAD） | `git rev-parse origin/main` |
| 在途 PR | `gh pr list --state open` 返回空（无在途） | `gh pr list --state open` |
| 分支 | `feat/q4-a04-regression-500-roster` | `git branch --show-current` |
| 本包专用库 | `localhost:5434 / qa_metadata_test_q4a04`，`alembic_version = 0235`（仅查询版本；本包不写库） | SQL `select version_num from alembic_version` |
| 运行环境 | `backend/.venv/bin/python`（Python 3.12.16；`.venv` 软链主仓库，**不用 `uv run`**） | `.venv/bin/python -V` |
| 5433（dev/prod 同库） | **本包未连接、未写入**；授权/规则事实引用 D01 2026-12-31 只读快照 | — |
| Neo4j | 本轮未使用 | — |

---

## 2　输入基线（只读；SHA-256 见 `artifacts/roster-500-summary.json#inputs`）

| 输入 | 路径 | 行数 | SHA-256 | 说明 |
|---|---|---:|---|---|
| 40 题题库（金标候选） | `backend/scripts/eval/fixtures/fusion/cases.jsonl` | 40 | `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649` | `review_status` 40/40 = `candidate`；`reviewer_ref` 全空；`expected_decision` answer 37 / deny 3 |
| 300 题名册 | `backend/scripts/eval/fixtures/fusion/roster.jsonl` | 300 | `287282b80175bf5a96e21ea4916425c1573b27d13c49799030b5ed0ebb4ae593` | 40 `batch1-gold` + 260 `CAND-*`；全部 `candidate`/`pending` |
| 四模式计划 | `backend/scripts/eval/fixtures/fusion/plans.jsonl` | 160 | `f49d308d5f9e2c76b4b3b33c1f9ae67648faaebaeb5a5fc5278f25ac0ccdfce8` | 40 题 × 4 模式；**不是 160 道新题** |
| A02 名册三层矩阵 | `Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/artifacts/roster-matrix.csv` | 40 | `543d8361c4684b4a391f913713fb97f394d9e2a93040ea54aa51c135e351440c` | 三层齐备度来源（6 证据链齐备未获准 / 34 不齐备） |
| R17 待签表 | `Harness/changes/2026-12-27-v152-r17/pending-signatures.csv` | 40 | `a3e27daf67341d4b2e433fe0351983a1d8e7ed1c5eca9cef97507a5e204d336d` | 五类签核角色、占位/锚点标记 |
| A01 32 键当前读数 | `Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/rescore-after-review-fix/mode-results.csv` | 32 | `35c81adbd1911f02537037fd4bcbbc65073ac7dd57a3b110031bad4e1d7fca9d` | 评分器 30 pass / 2 fail；结果表 28 PASS / 4 FAIL |
| A01 原始答案 | `Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/run-diagnostic8/results.jsonl` | 32 | `9cc4e076ae0ca22d44f15b6a7bb7b66eb94ca74060c6458d79f96b66900df5a3` | **保留原始答案**（32 条 attempt=1） |

> 所有输入**只读**：本包未修改 `cases.jsonl` / `roster.jsonl` / `plans.jsonl` / 任何 A01/A02/D01 产物。

---

## 3　上游事实基线（直接复用，不重做；逐条标注来源）

| 事实 | 值 | 来源 |
|---|---|---|
| 40 题签核 | **0 / 40**（全 `candidate`、`reviewer_ref` 全空） | `pending-signatures.csv`；D01 `approval-status-a01-a15.csv` A-01（一致） |
| 12 项口径争议 | **0 / 12** 已裁定（`status=未裁定`、`ruling` 空） | `Harness/changes/2026-12-27-v152-r17/disputes.csv`；D01 A-02 |
| 11 道占位题 | **0 / 11** 给真值或驳回（016~021、025、029~031、033） | `Harness/changes/2026-12-27-v152-r17/pending-signatures.csv`；D01 A-03 |
| 8 条锚点 | 2 已核待真值（013/014）+ 6 不可核（015~020 `#clause-N`） | `Harness/changes/2026-12-27-v152-r17/anchors.csv`；A02 I-07 |
| 三层齐备（40 题，A02 口径） | 严格 `COMPLETE_STRICT` **0 / 40**；证据链齐备但未获准 **6 / 40（15%）**；不齐备 **34 / 40（85%）** | A02 `artifacts/roster-matrix.csv`（本包复核计数：`EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED=6`、`INCOMPLETE=34`） |
| 300 题语义集 | `unknown`（空集，不是 0 也不是通过） | `Harness/changes/2026-12-27-v152-r19/semantic-accuracy.csv`；D01 A-07 |
| 500 题名册 | **未具备**（仓库内**无 500 题名册文件**；现有最大名册 = 300 行 `roster.jsonl`） | D01 A-08；`G1-G5.md`；本包全仓检索 |
| 规则获准 | `approved-rules.json` `rules=[]`；`business_rule_set` 0 行；`semantic_release` 9 行**无批准人字段**（仅存在 ≠ 已批准） | D01 §2.3；A02 I-05 / I-12 |
| 真实角色 | `roles` 仅 `admin` / `user`（无五类业务签核角色码）；`l3_acl` 0 行 | D01 `artifacts/real-roles.csv`（本包不重查 5433） |
| 量纲 4 条 | 013/014 同值异义（013 真值侧差 100 倍）；**待裁定** | A01 / A02 I-01~I-03；D01 B1/A01-013-014 |

---

## 4　本包自复核的核心基线数字（本包工具产出）

| 项 | 值 | 证据 |
|---|---|---|
| 40 与 300 交集 | 40 ⊂ 300（`roster_rows_with_cases=40`、`cases_not_in_roster=[]`）；并集唯一题号 **300**（不累计为 340） | `artifacts/roster-500-summary.json#counts` |
| 300 题名册 | 40 结构化（`batch1-gold`）+ 260 候选题干（`CAND-0001`~`CAND-0260`） | 同上 |
| 去重 | 题号唯一 300 / 语义键唯一 300 / 重复 = **0**；五键齐全 40（260 缺 role/snapshot/口径版本字段） | `roster-500-summary.json#dedupe` |
| 模式不计新增题 | `plans.jsonl` 160 行 = 40 题 × 4 模式（`plans_unique_case_ids=40`） | 同上 |
| 有效唯一数 | **300**（距 500 缺 **200**） | `roster-500-summary.json#gaps` |
| 五类审批状态 | 已批 0 / 待批 0 / 冲突 38 / 过期 0 / 缺依据 262 | `artifacts/roster-500-categories.csv` |
| 五分层 | 采购 144 · **生产 0** · 规则冲突 78 · 历史引用 38 · 越权拒答 40 | `artifacts/roster-500-strata.csv` |
| 融合题 | 结构化 **40**（≥100 缺 **60**）；其中 37 有 `evidence_refs`、3 为 deny 无引用（契约正确） | `artifacts/fusion-evidence-map.csv` |
| 已批 | **0 / 300** | `roster-500-summary.json#counts.approved_count` |
| 当前可评估的退化基线 | 仅 **B-A01-32**（32 键，`official=false` 诊断基线）；A05 40×4（160 键）/ 300 / 500 **不可评估** | `artifacts/degradation-baselines.csv` |

---

## 5　本包**不做**什么（边界）

- 不改产品代码、测试代码、CI、迁移、题库/金标/判据（未发现需修代码的明确缺陷；`degradation.py` 的 `stale_citation → CROSS_ORG_LEAK` 为已登记口径并由既有单测钉死，见 `verification.md` §4）；
- 不新增/编造 200 道缺题，不预填题号/真值；不把「记录存在」写成「已批准」；
- 不代签、不裁定 12 项争议、不代建业务签核角色（不用 admin 顶替）；
- 不写 5433、不写共享库；不执行正式 40×4 / 500 回放；
- 不合并、不推 main、不开 PR。

---

## 6　产物清单

```
Harness/changes/2026-12-31-q4-a04-regression-500-roster/
├── baseline.md / design.md / tasks.md / verification.md / rollback.md / summary.md
├── tools/
│   ├── q4a04_roster_prepare.py / q4a04_roster_core.py
│   ├── q4a04_degradation_judge.py / q4a04_degradation_common.py / q4a04_small_sample.py
├── artifacts/
│   ├── roster-500-candidate.csv / roster-500-summary.json
│   ├── roster-500-categories.csv / roster-500-strata.csv
│   ├── fusion-evidence-map.csv / signoff-role-tally.csv
│   ├── degradation-baselines.csv / degradation-review.csv / degradation-review-40x4.csv
│   ├── degradation-criteria.json / degradation-inputs.json
│   └── small-sample-negative.json
├── deliverables/
│   ├── handoff-a06-frozen-roster.md
│   └── handoff-d01-signoff-checklist.csv
└── evidence/
    ├── 01-roster-prepare.log / 02-degradation-review.log / 03-small-sample.log
    ├── 04-existing-cli-gates.log / 05-judge-selftest.{json,csv,log} / 05-judge-selftest-candidate.csv
    ├── approved-manifest.json / official-set.json / score-empty.json
    └── 06-env-baseline.log
```
