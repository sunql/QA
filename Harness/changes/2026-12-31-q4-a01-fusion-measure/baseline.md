# Q4-A01 · 融合量纲、拆分与证据复测 · baseline

- 任务号：**Q4-A01**（第四批 V1.3 · A 线）｜日期 2026-12-31｜分支 `feat/q4-a01-fusion-measure`
- 基点 SHA：`84167252`（= main，W0 Wave 1 四包已合入）｜工作区：`.worktrees/q4-a01`
- 纪律：**不代签、不自动发布、不合并、不推 main、不开 PR**；不写 5433（只读）；不改 CI 基线文件；不改写已落盘 artifacts。
- 本包专用库：`qa_metadata_test_q4a01@localhost:5434`（alembic 0235）；Neo4j `localhost:7688`（本包未使用）。

## 1　接手时的状态（**前一个代理 429 中断后的抢救态**）

| 项 | 实测 | 来源 |
|---|---|---|
| 已有提交 | `8957132f docs(q4-a01): 抢救提交 —— 429 中断前的取证产物（32 键逐行比对诊断运行）` | `git log` |
| 已落盘取证 | `artifacts/` 共 10 个文件（`plan-rows.jsonl` / `plan-keys.jsonl` / `diagnostic8-cases.jsonl` / `run-diagnostic8/{score.json,results.jsonl,runs.jsonl,mode-results.csv,mode-results.summary.json,formal-run-summary.json,run-steps.jsonl}`） | `find artifacts -type f` |
| 六件套 | **缺失**（`baseline/design/tasks/verification/rollback/summary.md` 全部未写） | 接手时 `ls` |
| 工具 | **缺失**（无 `tools/`，无法复算） | 同上 |

⇒ **本包的第一原则：归档必须基于已落盘 artifacts，不重跑、不编造。**

## 2　上游交接（**已核实，不重做**）

| 来源 | 位置 | 本包采信的内容 |
|---|---|---|
| Q4-D01 授权盘点 | `Harness/changes/2026-12-31-q4-d01-authorization-continuation/`（含 `deliverables/handoff-a01-measure-facts.md`） | ① 013/014 的**四段单位事实**（源值/存储单位/计算值/展示单位）；② 「同值异义 ⇒ 两题不能共用一个量纲字段」；③ **未裁定项** `B1/A01-013-014`（题库存「比例」还是「百分数」待 A04/QA 评测负责人签） |
| Q4-D03 规则链盘点 | `Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/` | 四眼技术约束已存在（`rule_catalog_service.py:296/:344-348/:513`）；`business_rule_set` 19 列载体已备、**值全空** |
| 本仓既有事实 | `backend/scripts/eval/fusion/contract_fixture.py`、`generation.py`、`build_fusion_cases.py` | 见 §3 |

## 3　**本包自行核实**的三条仓内事实（不依赖转述）

### 3.1 提示词契约与金标**互相矛盾**

`backend/scripts/eval/fusion/generation.py:105-115`（`EVAL_OUTPUT_FORMAT_DOC`）明文要求：

> 「按文档原文记载的数值与单位填写（原文写「30%」就填 30，单位 %；原文写「0.3%」就填 0.3，单位 %）」

而金标 `backend/scripts/eval/fusion/contract_fixture.py`（`CONTRACT_CLAUSES`）写的是 `value=0.3, unit="比例"`（= 30%）。
⇒ **模型按提示词作答必然被判不符**：这是「契约冲突」，不是模型能力问题。

### 3.2 语料原文（逐字取自 `backend/scripts/eval/corpus/contract_001.pdf` 第 1 页）

| 条款 | 原文（`contract_fixture.py` 常量） | 百分数 | 比例刻度 |
|---|---|---|---|
| 第六条 6.1 | 「每逾期一日，按合同总金额的 **0.3%** 向买方支付逾期交货扣款」 | `0.3%` | `0.003` |
| 第三条 | 「支付合同总金额的 **30%** 作为预付款；…60%；余款 10%」 | `30%` | `0.3` |

### 3.3 **题库自身矛盾 100 倍**（本次新发现，最硬的证据）

`backend/scripts/eval/fixtures/fusion/cases.jsonl` 的 `FUSION-013` 同时写了三样东西：

| 字段 | 值 | 读作 |
|---|---|---|
| `notes` | 「复用 A5 检索金标 DOC-EVAL-001 的条款事实（**0.3%/天**）」 | 0.3% ⇒ 0.003 |
| `expected_rows[0].breakdown` | `{"per_day": 0.003}` | 0.003 |
| `expected_rows[0].value` + `unit` | `0.3` + `"比例"` | **0.3（=30%）** ❌ |

⇒ **期望值与同一行自述的事实、与 breakdown，差 100 倍。**
⇒ 该行**不是「量纲表达不同」**，而是**期望值写错了**（真值缺陷），且它**不需要外部转述**即可自证。

## 4　既有实现的判定口径（修复前的行为）

| 位置 | 行为 | 后果 |
|---|---|---|
| `scoring.py:_valuesMatch` | `unit` **字面等值**比较；`value` **裸数值**比较 | 「30 %」vs「0.3 比例」判 `VALUE_MISMATCH`（**量纲误判**） |
| `v15_runner_judge.py:valueProblems` | 只比数值、不看单位 | 运行器状态与评分器判定**不同源** |
| `v152_mode_results.py:_rowFor` | 行 `status` 取**执行状态**；`value_match` 在 `status=='PASS'` 时直接写 `'yes'` | **假绿**：判定 fail 的行仍记 PASS（见 `verification.md` §4） |

## 5　本包不做的事（硬边界）

1. **不改金标**（`FUSION-013` 期望值）——等裁定 `B1/A01-013-014`；
2. **不放宽容差**——归一化只换刻度，容差仍在期望口径下生效；
3. **不签任何审批**、不发布、不合并、不推 main；
4. **不改** `.github/workflows/`、`.github/ci-core-test-set.json`、CI 基线文件；
5. **不写 5433**；不改写 `artifacts/run-diagnostic8/`（原始证据）。
