# 交接件 · Q4-A06（500 题正式回放与退化裁决）

- 来源：**Q4-A04**（第四批 V1.3 · A 线 · W1 · 准备与核对）｜日期 2027-01-01
- 纪律：**不代签、不裁定、未执行正式回放**；本交接件是「准备件 + D-10 扩容名册」，不是 G5 正式成绩。
- 上游：D01（授权/审批）、Q4-A05（正式 28×4 基线，G2 不通过）、Q4-B06（300 题语义 unknown）、Q4-A01（32 键诊断基线）、D-10（扩容授权）。

---

## 1　冻结候选名册（D-10 扩容版，版本 `expansion-2027-01-01`）

| 项 | 值 |
|---|---|
| 名册文件 | `backend/scripts/eval/fixtures/fusion/roster-500.jsonl` |
| SHA-256 | `7c0ef32ec65e22f3033c73b075dfc8eec4a79d408fa41e1441000a811d3ba0a7` |
| 名册 CSV（逐题 32 列） | `artifacts/roster-500-candidate.csv`（SHA `184871122f37a540…`） |
| 行数 | **500** = 旧 300（40 结构化 + 260 题干，逐行照录）+ 新 200（60 新融合题 + 140 新题干） |
| 唯一题 | **500**（题号重复 0 / 语义键重复 0 / 五维重复 0） |
| 融合题 | **100**（旧 40 + 新 60）；新 60 为 `FUSION-041`～`FUSION-100`，全部 `candidate`；旧 40 中 28 已批 / 12 驳回 |
| 有效（非驳回）融合题 | **88**（28 已批 + 60 待批）⇒ 距「≥100 融合题」缺 12（若按非驳回口径） |
| 五类 | **已批 28 / 待批 60 / 冲突 12 / 过期 0 / 缺依据 400** |
| 五分层 | 采购 180 · 生产 100 · 规则冲突 90 · 历史引用 65 · 越权拒答 65 |
| 已批 | **28 / 500**（仅旧 40 中的 28 题；新 60 待签、新 140 与旧 260 缺依据） |
| 状态 | **不满足 G5 入参** ⇒ A06 **不得**当正式 G5 名册直接回放（阻断项见 §4） |

配套文件：
- `backend/scripts/eval/fixtures/fusion/cases-expansion.jsonl`（60 新融合题，SHA `1e092bb964c6d142…`）
- `backend/scripts/eval/fixtures/fusion/plans-500.jsonl`（400 计划行 = 100 融合题 × 4 模式，未执行）
- `artifacts/roster-500-summary.json`（去重/五类/分层/缺口/G5 阻断）
- `artifacts/roster-500-categories.csv`、`artifacts/roster-500-strata.csv`、`artifacts/fusion-evidence-map.csv`

### 1.1 逐题字段（32 列）
`roster_id` / `case_id` / `source` / `domain` / `stratum` / `question` / `semantic_key` / `metric_key` / `role` / `org` / `as_of` / `caliber_version` / `snapshot` / `expected_decision` / `expected_value` / `evidence_refs` / `evidence_prefixes` / `criteria` / `three_layer_readiness` / `approval_category` / `approval_flags` / `executability_primary` / `prerun_executable` / `formal_executable` / `gap_codes` / `gap_detail` / `resolver` / `owner` / `dedupe_key` / `dedupe_key_complete` / `duplicate_of` / `approved`

---

## 2　退化判定脚本（交 A06）

| 文件 | 用途 |
|---|---|
| `tools/q4a04_degradation_judge.py` | 子命令 `review` / `judge` / `small-sample` |
| `tools/q4a04_degradation_common.py` | 判据 `q4a04-degradation-v2` + 基线清单 + 公共读写 |
| `tools/q4a04_small_sample.py` | 小样本负例验证（11 项，真实函数非 mock） |

用法（从仓库根）：

```bash
P=Harness/changes/2027-01-01-q4-a04-degradation-500-roster
# 1) 复核退化审查表 / 判据 / 输入摘要（只读）
backend/.venv/bin/python $P/tools/q4a04_degradation_judge.py review
# 2) A06 正式对比（基线 vs 候选，同为 graded mode-results / per-row-results CSV 口径）
backend/.venv/bin/python $P/tools/q4a04_degradation_judge.py judge \
  --baseline Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/deliverables/per-row-results.csv \
  --candidate <A06候选结果.csv> \
  --out <degradation-verdict.json> --out-csv <degradation-verdict.csv>
#   退出码：0 无退化 / 1 有退化 / 2 输入不可读
# 3) 小样本负例验证
backend/.venv/bin/python $P/tools/q4a04_degradation_judge.py small-sample
```

判据要点：对比键 `case_id#mode`（只取 `attempt==1` 主记录；重试另存、不挑最高分）；同配置要求 `fixture_sha256 / snapshot / model_ref / prompt_version`；退化类型 `correct_to_wrong` / `stale_citation` / `over_privilege_leak` / `wrong_refusal` / `latency_cost`；基线只读、判定前后比对 sha256。

---

## 3　输入摘要（交 A06）

| 输入 | 路径 | SHA-256（前 16） | 说明 |
|---|---|---|---|
| 基线（正式） | `Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/deliverables/per-row-results.csv` | `ebb7f99ff6f0ef7b` | 28×4=112 键；G2 不通过（2/112=1.79%） |
| 诊断基线 | `Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/rescore-after-review-fix/mode-results.csv` | `35c81adbd1911f02` | 32 键；30 pass / 2 fail |
| 诊断原始答案 | `.../run-diagnostic8/results.jsonl` | `9cc4e076ae0ca22d` | 32 条 attempt=1 |
| 新融合题 | `backend/scripts/eval/fixtures/fusion/cases-expansion.jsonl` | `1e092bb964c6d142` | 60 题（candidate） |
| 500 名册 | `backend/scripts/eval/fixtures/fusion/roster-500.jsonl` | `7c0ef32ec65e22f3` | 500 行 |
| 400 计划 | `backend/scripts/eval/fixtures/fusion/plans-500.jsonl` | `28ddb1bff58cd158` | 100 融合题 × 4 |
| 输入摘要 JSON | `artifacts/degradation-inputs.json` | `b6995d929c614356` | 基线/夹具/名册/签认记录 |
| 判据 | `artifacts/degradation-criteria.json` | `f7f402a62cd1eb04` | `q4a04-degradation-v2` |

---

## 4　A06 运行计划（前置未满足时不得开跑）

**阻断清单（G5）**：
1. 400 行候选题干缺期望真值/证据（旧 260 + 新 140）⇒ 不可进正式计分；
2. 60 道新融合题为 `candidate`（待业务签核 + `model_ref` 绑定）；
3. 12 道驳回题（D-11/D-17）未替换 ⇒ 非驳回融合题 88 < 100（缺 12）；
4. A05 正式基线 G2 不通过（2/112=1.79%，引用 4.00%）⇒ 需 A05 修复后按新候选重锁重跑；
5. B06 300 题语义集 unknown（G3）。
6. 五类业务签核角色平台身份（B03-ROLE）、获准模型端点（D03-MODEL）、评测身份（B03-CAND-VIS）未就绪。

**前置满足后的 A06 顺序**：
1. 取证：`validate_cases`（100 融合题）→ `p1_09_review precheck`（28 已批）→ 锁定 500 题冻结名册 SHA；
2. 执行：按 `plans-500.jsonl` 的 100 融合题 × 4 模式（400 键）跑候选（official=false 预跑），正式成绩只对已批且凭据有效的题计分；重试另存、不覆盖主记录；
3. 判定：`q4a04_degradation_judge.py judge --baseline <A05 新基线> --candidate <A06 结果>` ⇒ `degradation-verdict.{json,csv}`；
4. 对 `correct_to_wrong / stale_citation / over_privilege_leak` 逐项归因；保留原始答案（基线只读、sha256 前后一致）；
5. 若 500 题正式回放的分母口径仍非 500（缺 400 真值），必须如实标 unknown/阻塞，**不得以部分集合签 G5**。

---

## 5　边界

- 本包不改旧 `cases.jsonl` / `roster.jsonl` / `plans.jsonl`；不改已签核 28 题签核数据；
- 新 60 融合题全部 `candidate`、`reviewer_ref=null`（**不代签**）；
- 未执行正式 500 题回放；未写 5433；未合并/推 main/开 PR。
